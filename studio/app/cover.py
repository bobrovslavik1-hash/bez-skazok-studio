"""Обложка выпуска для YouTube: фото из источников выпуска, две строки крупного текста и плашка канала с датой.

Текст (две строки, цитата сверху) и фото выбирает Claude вместе с текстами публикации — часть cover в pubtexts.
Нет такой части (тексты писались до обложки) — строки берём из названий сюжетов, фото — первые снимки из вставок.
Рисует сервер монтажа (POST /cover → out/cover.jpg, 1280×720): HTML-страница, шрифт Fira Sans Extra Condensed,
фото кадрируются по лицу (детектор YuNet), без лица — по самому «интересному» месту снимка.

На YouTube обложку ставит процесс n8n «Студия · 🖼 Обложка на YouTube» (вход в YouTube живёт в n8n):
сам — когда К6 загрузил выпуск (К6 в конце зовёт /internal/meta/publish, Студия заодно ставит обложку),
и по кнопке «Поставить на YouTube» на странице выпуска. Переключатель у направления — fx_cover («Обложка выпуска»):
выключен — обложку не рисуем и не ставим, YouTube берёт свой кадр, как раньше.
"""
import datetime as dt
import hashlib
import json
import logging
import os
import random
import re
import threading
import time
from zoneinfo import ZoneInfo

import httpx

from . import config, coverphoto, db, memory
from .flow import runs as flow   # процесс ведёт n8n или Студия — решает движок (23.12, задача 80)

log = logging.getLogger('studio.cover')

WEBHOOK = '/webhook/studio-cover'
SKIP_HEADS = ('заход', 'вступление', 'итог', 'итоги')
PHOTO_KINDS = ('source_media', 'screenshot')   # снимки из источников; скриншоты статей — только если фото нет
MONTHS = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря']
_lock = threading.Lock()


class CoverError(Exception):
    """Понятная причина, почему обложка не вышла."""


# ---------- 08.12, этап 2 плана: 8 шаблонов и ротация «не как вчера» (переключатель «Обложка: разные шаблоны», fx_cover_rotation) ----------
# Шаблон, цвет и данные выбирает Студия (код, бесплатно); сервер монтажа только рисует (worker /cover, gfx.cover_page).
# Claude в том же вызове, где пишет тексты публикации, предлагает 3 варианта под 3 разных шаблона (pubtexts); код проверяет
# каждый (цифра и цитата — только из сценария, фраза поста — только из поста) и берёт первый разрешённый:
#   шаблон — не как у 2 последних обложек, тема 1-й строки — не как у 2 последних, цвет — не как у последней, фото — не похожее;
#   «усталая» тема (память выпусков) на обложку не идёт. Среди разрешённых — случайный выбор с весами (у каждого выпуска свой,
#   при «Пересобрать» тот же); «Другой шаблон» — следующий по списку. Шаблон и цвет пишутся в meta.cover → паспорт выпуска →
#   этап 3 (CTR по шаблонам).
TEMPLATES = {
    'two_photos': {'name': 'Два фото со швом', 'colors': ['red', 'blue', 'violet', 'orange'],
                   'labels': ['Строка на цветной ленте', 'Вторая строка']},
    'main': {'name': 'Главное', 'colors': ['yellow', 'orange', 'red'], 'labels': ['Главная строка', 'Вторая строка — можно пусто']},
    'three': {'name': 'Три сюжета', 'colors': ['white', 'yellow', 'cyan'], 'labels': ['Слово 1', 'Слово 2', 'Слово 3']},
    'number': {'name': 'Крупная цифра', 'colors': ['orange', 'yellow', 'cyan'], 'labels': ['Цифра — только как в выпуске', 'Что это']},
    'quote': {'name': 'Цитата', 'colors': ['yellow', 'cyan', 'orange'], 'labels': ['Цитата — дословно из выпуска', 'Кто сказал и где']},
    'post': {'name': 'Скрин поста', 'colors': ['red', 'orange'], 'labels': ['Заголовок над постом', 'Фраза из поста — подсветится']},
    'map': {'name': 'Карта', 'colors': ['blue', 'red', 'violet'], 'labels': ['Надпись на ленте', 'Строка над лентой — можно пусто']},
    'face': {'name': 'Лицо ведущего', 'colors': ['yellow', 'cyan', 'orange'], 'labels': ['Крупно', 'Мельче']},
    # 29.12, «Обложки по очереди»: ещё три вида с живым фото
    'wide': {'name': 'Кадр на весь экран', 'colors': ['yellow', 'cyan', 'orange'], 'labels': ['Главная строка', 'Вторая строка — цветом']},
    'circle': {'name': 'Событие и лицо в круге', 'colors': ['red', 'yellow', 'blue'], 'labels': ['Строка о событии', 'Строка о человеке в круге']},
    'half': {'name': 'Цветная половина', 'colors': ['yellow', 'blue', 'red'], 'labels': ['Главная строка', 'Вторая строка']},
}
COLORS = {'red': ('#E53935', 'красный'), 'yellow': ('#FFD60A', 'жёлтый'), 'orange': ('#FF7A1A', 'оранжевый'), 'blue': ('#1E6FFF', 'синий'),
          'cyan': ('#00C2E0', 'бирюзовый'), 'violet': ('#8E44FF', 'фиолетовый'), 'white': ('#FFFFFF', 'белый')}
HIST_STATUS = ('recording', 'rendering', 'redo', 'preview_ready', 'partial', 'publish_requested', 'publishing', 'published')
TOPIC_STOP = {'украи', 'росси', 'сша', 'америк', 'европ', 'киев', 'киеве', 'москв', 'мира', 'войны', 'война'}   # страны — не тема

# ---------- 18.12 «Обложка v2» (переключатель fx_cover_v2, Алекс 17.12: «сегодняшняя заставка поломанная») ----------
# Данные 03–17.12: «два фото» с лицами ньюсмейкеров — медиана ≈450 просмотров за сутки; цитата, лицо ведущего, карта, цифра на тёмном
# фоне — 8–188. Ротация «не как вчера» выталкивала из лучшего шаблона (17.12: тема «погибших» совпала со вчерашней → «Цитата» без фото).
# v2: только шаблоны с фото — «два фото» → «главное» → «цифра» (с фото), без случайности и без запрета повторять шаблон и тему;
# лента — красная (у «главного» — жёлтая); сервер рисует крупнее и не заходит в правый нижний угол, где YouTube ставит длительность.
V2_TEMPLATES = ('two_photos', 'main', 'number')
V2_COLORS = {'two_photos': 'red', 'main': 'yellow', 'number': 'red'}


# ---------- 29.12 «Обложки по очереди» (переключатель fx_cover_mix, задача 97) ----------
# Алекс 29.12: «заставки на длинные видео … в одинаковом визуальном формате. Это мне … не нравится». Причина — правило v2 от 18.12: всегда «два
# фото» и всегда красная лента; все 7 обложек с 18.12 вышли одинаковыми, а первый день от этого не вырос (медиана 74 против 73 у других шаблонов).
# Теперь шесть видов идут по очереди: чаще — тот, которого давно не было, поровну и вперемешку (иначе вид прилип бы к дню недели и сравнение
# видов врало бы), не как у двух прошлых; цвет ленты — тоже не как у двух прошлых. От v2 остаётся: живое фото, две строки до 20 знаков,
# пустой правый нижний угол, плашка канала. Через 20 дней у каждого вида 3–4 выпуска — «Месяц» и отчёт показывают, какой кликают чаще.
MIX_TEMPLATES = ('two_photos', 'wide', 'circle', 'half', 'main', 'number')
MIX_COLORS = {'two_photos': ['red', 'blue', 'orange', 'yellow'], 'wide': ['yellow', 'cyan', 'orange'], 'circle': ['red', 'yellow', 'blue'],
              'half': ['yellow', 'blue', 'red'], 'main': ['yellow', 'orange', 'red'], 'number': ['orange', 'yellow', 'cyan', 'red']}


def name_ru(t: str) -> str:
    """Вид обложки по-русски — для бота и отчётов («wide» → «Кадр на весь экран»)."""
    return (TEMPLATES.get(str(t or '')) or {}).get('name') or str(t or '')


FACE_SEEN = .008   # лицо занимает не меньше этой доли снимка (как RING_FACE у сервера монтажа)


def face_kind(cov: dict) -> str | None:
    """«с лицом» / «без лица» / «лицо ведущего» — для сравнения обложек (29.12). Сервер лиц не считал (обложки до 29.12) — None."""
    if (cov or {}).get('template') == 'face':
        return 'лицо ведущего'
    f = (cov or {}).get('faces')
    return None if not isinstance(f, list) else 'с лицом' if any(x >= FACE_SEEN for x in f) else 'без лица'


def v2_on(d: dict) -> bool:
    return str((d or {}).get('fx_cover_v2') or 'FALSE').upper() == 'TRUE'


def mix_on(d: dict) -> bool:
    """«Обложки по очереди» — поверх «Обложки v2» (без неё — ротация 08.12, она и так разная)."""
    return v2_on(d) and str((d or {}).get('fx_cover_mix') or 'FALSE').upper() == 'TRUE'


def _ep(eid: str) -> dict:
    r = db.q1('SELECT id, direction_id, mode, created_at, status, script, meta, youtube_id FROM k_episodes WHERE id = %s', (eid,))
    if not r:
        raise LookupError('Нет такого выпуска')
    return r


def _script(r: dict) -> dict:
    s = r.get('script') if isinstance(r.get('script'), dict) else None
    sid = (r.get('meta') or {}).get('script_id')
    if not s and sid:
        x = db.q1('SELECT script FROM k_episodes WHERE id = %s', (sid,))
        s = x['script'] if x and isinstance(x.get('script'), dict) else None
    return s or {}


def _dir(r: dict, ws: str) -> dict:
    return db.q1('SELECT * FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, r.get('direction_id'))) or {}


def enabled(r: dict, ws: str = config.WORKSPACE) -> bool:
    if r.get('mode') == 'arec':      # «Автоматизация» (02.01): обложка — кадр самого ролика, её делает монтаж; у вертикальных YouTube свою обложку не берёт
        return (((r.get('meta') or {}).get('avto') or {}).get('result') or {}).get('format') == 'horizontal'
    d = _dir(r, ws)
    return str(d.get('fx_cover') if d.get('fx_cover') is not None else 'TRUE').upper() == 'TRUE'


def _in_media(p: str) -> bool:
    root = os.path.realpath(config.MEDIA_DIR)
    rp = os.path.realpath(str(p or ''))
    return rp.startswith(root + os.sep) and os.path.isfile(rp)


def candidates(r: dict) -> list:
    """Снимки выпуска, из которых можно собрать обложку: фото и видео из источников (сначала), потом скриншоты статей.
    О каждом: номер вставки, источник, фраза, к которой он стоит, и сюжет."""
    meta = r.get('meta') or {}
    sid = meta.get('script_id') or r['id']
    if not db.table_exists('k_inserts'):
        return []
    rows = db.q("SELECT marker, kind, path, note FROM k_inserts WHERE episode_id = %s AND status = 'ok' AND kind = ANY(%s) AND path IS NOT NULL",
                (sid, list(PHOTO_KINDS)))
    script = _script(r)
    plan = {str(i.get('marker')): i for i in (script.get('inserts') or []) if isinstance(i, dict)}
    segs = [s for s in (script.get('segments') or []) if isinstance(s, dict)]
    out = []
    for x in rows:
        if not _in_media(x['path']):
            continue
        m = str(x['marker'])
        it = plan.get(m, {})
        seg = next((s for s in segs if f'[{m}]' in str(s.get('text') or '')), {})
        # фраза сценария, к которой стоит снимок: по ней видно, о ком он (Claude самих фото не видит)
        said = next((re.sub(r'\s*\[\d+\]', '', p).strip() for p in re.split(r'(?<=[.!?…])\s+', str(seg.get('text') or '')) if f'[{m}]' in p), '')
        out.append({'marker': m, 'kind': x['kind'], 'path': x['path'], 'story': str(seg.get('heading') or ''),
                    'source': str(it.get('source_name') or it.get('source') or ''), 'about': str(it.get('anchor') or it.get('query') or '')[:90],
                    'said': said[:200], 'telegram': 'telesco.pe' in str(x.get('note') or '') or 't.me/' in str(it.get('source_url') or '')})
    order = {m: i for i, m in enumerate(plan)}
    out.sort(key=lambda c: (PHOTO_KINDS.index(c['kind']), order.get(c['marker'], 999)))
    return out


def _date(r: dict) -> str:
    t = r.get('created_at') or dt.datetime.now(dt.timezone.utc)
    if isinstance(t, str):
        t = dt.datetime.fromisoformat(t)
    t = t.astimezone(ZoneInfo('Europe/Sofia'))
    return f'{t.day} {MONTHS[t.month - 1]}'


def _label(d: dict) -> str:
    return re.split(r'\s+[—–-]\s+', str(d.get('name') or 'Без сказок'))[0].strip()[:24]


def _plan(r: dict, shift: int = 0) -> dict:
    """Что будет на обложке: строки и цитата — от Claude (pub.cover), иначе из названий сюжетов; фото — выбранные Claude,
    иначе по сюжетам строк; shift — «Другие фото»: берём следующие по списку снимки."""
    meta = r.get('meta') or {}
    pub = meta.get('pub') if isinstance(meta.get('pub'), dict) else {}
    cv = pub.get('cover') if isinstance(pub.get('cover'), dict) else {}
    script = _script(r)
    heads = [str(c.get('heading') or '').strip() for c in (script.get('chapters') or []) if isinstance(c, dict)]
    heads = [h for h in heads if h and h.lower() not in SKIP_HEADS]
    lines = [str(x).strip() for x in (cv.get('lines') or []) if str(x or '').strip()][:2] or heads[:2]
    cands = candidates(r)
    by_m = {c['marker']: c for c in cands}
    chosen = [by_m[str(m)] for m in (cv.get('photos') or []) if str(m) in by_m][:2]
    if not chosen:  # Claude фото не выбирал — по сюжетам строк, потом что есть
        for ln in lines:
            w = set(re.findall(r'\w{4,}', ln.lower()))
            hit = next((c for c in cands if c not in chosen and w & set(re.findall(r'\w{4,}', (c['story'] + ' ' + c['about']).lower()))), None)
            if hit:
                chosen.append(hit)
        for c in cands:
            if len(chosen) >= 2:
                break
            if c not in chosen and c['kind'] == 'source_media':
                chosen.append(c)
    if shift and cands:
        pool = [c for c in cands if c['kind'] == 'source_media'] or cands
        start = (shift * 2) % len(pool)
        chosen = (pool[start:] + pool[:start])[:2]
    # все снимки выпуска для «Обложка: лучшие фото» (fx_cover_pick): сначала из сюжетов строк обложки, потом остальные по порядку
    words = set(re.findall(r'\w{4,}', ' '.join(lines).lower()))
    pool = sorted(cands, key=lambda c: (0 if words & set(re.findall(r'\w{4,}', (c['story'] + ' ' + c['about']).lower())) else 1,
                                        PHOTO_KINDS.index(c['kind'])))
    return {'lines': lines, 'quote': str(cv.get('quote') or '').strip(), 'photos': chosen, 'pool': pool}


# ---------- ротация шаблонов (08.12) ----------
def rotation_on(d: dict) -> bool:
    return str(d.get('fx_cover_rotation') or 'FALSE').upper() == 'TRUE'


def _toks(text) -> set:
    return {w for w in memory.toks(text) if not w.startswith('#') and w not in TOPIC_STOP}


def same_topic(a, b) -> bool:
    """Одна тема? Общих основ слов (страны не в счёт) — не меньше половины у более короткой строки.
    «Взрыв в Сарове» и «Пять погибших в Сарове» — одна тема; «Помощь Украине» и «Удары по Украине» — разные."""
    A, B = _toks(a), _toks(b)
    return bool(A and B) and len(A & B) >= max(1, round(min(len(A), len(B)) / 2))


def history(r: dict, n: int = 5) -> list:
    """Последние обложки направления (до n, по одной на сценарий, сделанные раньше этого выпуска): шаблон, цвет, тема 1-й строки,
    отпечатки фото. Обложки до ротации — «два фото со швом» цвета канала."""
    if not db.table_exists('k_episodes'):
        return []
    sid = str((r.get('meta') or {}).get('script_id') or '')
    rows = db.q("""SELECT id, meta->'cover' AS cover, COALESCE(meta->>'script_id', id) AS sid FROM k_episodes
                   WHERE direction_id = %s AND id <> %s AND COALESCE(meta->>'script_id', '') <> %s AND meta ? 'cover'
                     AND status = ANY(%s) AND created_at < %s ORDER BY created_at DESC LIMIT 60""",
                (r.get('direction_id'), r['id'], sid or '—', list(HIST_STATUS), r.get('created_at') or dt.datetime.now(dt.timezone.utc)))
    out, seen = [], set()
    for x in rows:
        c = x.get('cover') if isinstance(x.get('cover'), dict) else {}
        if not c.get('at') or x['sid'] in seen:
            continue
        seen.add(x['sid'])
        tpl = c.get('template') if c.get('template') in TEMPLATES else 'two_photos'
        out.append({'id': x['id'], 'template': tpl,
                    'color': c.get('color') if c.get('color') in COLORS else ('red' if tpl == 'two_photos' else ''),
                    'topic': str(c.get('topic') or (c.get('lines') or [''])[0] or '')[:160],
                    'hashes': [h for h in (c.get('hashes') or []) if isinstance(h, str)][:3]})
        if len(out) >= n:
            break
    return out


def inserts(r: dict) -> dict:
    """Вставки выпуска для шаблонов (из сценария — что сказано, из k_inserts — что готово): цифры, цитаты, посты, карты (только
    нарисованные) и фото людей (wikimedia с именем — для «Цитаты»)."""
    meta = r.get('meta') or {}
    sid = meta.get('script_id') or r['id']
    script = _script(r)
    srcs = script.get('sources') if isinstance(script.get('sources'), dict) else {}
    segs = [g for g in (script.get('segments') or []) if isinstance(g, dict)]
    rows = db.q('SELECT marker, kind, path, status FROM k_inserts WHERE episode_id = %s', (sid,)) if db.table_exists('k_inserts') else []
    st = {str(x['marker']): x for x in rows}
    out = {'number': [], 'quote': [], 'post': [], 'map': [], 'person': []}
    for it in (script.get('inserts') or []):
        if not isinstance(it, dict):
            continue
        m, k = str(it.get('marker') or ''), str(it.get('kind') or '')
        x = st.get(m) or {}
        ready = x.get('status') == 'ok' and bool(x.get('path')) and _in_media(x.get('path'))
        seg = next((g for g in segs if f'[{m}]' in str(g.get('text') or '')), {})
        sm = srcs.get(str(it.get('source') or ''))
        sm = sm if isinstance(sm, dict) else {}
        base = {'marker': m, 'story': str(seg.get('heading') or '').strip(),
                'source': re.sub(r'\s+', ' ', str(sm.get('source_name') or it.get('source_name') or '')).strip()[:40]}
        if k == 'number' and str(it.get('number') or '').strip():
            out['number'].append(dict(base, number=str(it['number']).strip()[:16], label=str(it.get('label') or '').strip()[:60]))
        elif k == 'quote' and str(it.get('quote') or '').strip():
            out['quote'].append(dict(base, quote=str(it['quote']).strip()[:400], who=str(it.get('label') or '').strip()[:90]))
        elif k == 'post' and str(it.get('post_text') or '').strip():
            out['post'].append(dict(base, channel=str(it.get('channel') or base['source'] or 'Telegram').strip()[:48],
                                    text=str(it['post_text']).strip()[:1500]))
        elif k == 'map' and ready:
            out['map'].append(dict(base, place=str(it.get('place') or '').strip()[:60], path=x['path']))
        elif k == 'wikimedia' and ready and str(it.get('person') or '').strip():
            out['person'].append(dict(base, person=str(it['person']).strip()[:90], path=x['path']))
    return out


def _cl(v, n=90) -> str:
    return re.sub(r'\s+', ' ', str(v or '')).strip().strip('«»"„“”').strip()[:n]


def _words(t) -> list:
    return re.sub(r'[^\w\s]', ' ', str(t or '').lower().replace('ё', 'е')).split()


def verbatim(frag, text) -> bool:
    """Фрагмент есть в тексте дословно (слова подряд; знаки препинания и регистр не в счёт)."""
    f, t = _words(frag), _words(text)
    return bool(f) and any(t[i:i + len(f)] == f for i in range(len(t) - len(f) + 1))


def exact_part(frag, text) -> str:
    """Тот же кусок, но как он написан в тексте (для подчёркивания в карточке поста); нет — пусто."""
    w = _words(frag)
    if not w:
        return ''
    m = re.search(r'(?<!\w)' + r'\W+'.join(re.escape(x) for x in w) + r'(?!\w)', str(text or '').lower().replace('ё', 'е'))
    return str(text)[m.start():m.end()] if m else ''


def _names(who) -> set:
    """Основы имён из подписи («Владимир Зеленский, президент Украины» → зелен, влади): слова с заглавной."""
    return {w for w in _toks(' '.join(re.findall(r'[A-ZА-ЯЁІЇЄ][\w\-]{3,}', str(who or ''))))}


def _pool(cands, text, first=None, k=8) -> list:
    """Снимки к теме: сначала что выбрал Claude, дальше снимки, в подписях которых есть слова темы (живые фото раньше скриншотов)."""
    w = _toks(text)
    by_m = {c['marker']: c for c in cands}
    out = [by_m[m]['path'] for m in (first or []) if m in by_m]
    scored = sorted(((len(w & _toks(c['story'] + ' ' + c['about'] + ' ' + c['said'])), c) for c in cands),
                    key=lambda t: (-t[0], PHOTO_KINDS.index(t[1]['kind'])))
    out += [c['path'] for n, c in scored if n > 0 and c['path'] not in out]
    return out[:k]


def _speaker(who, cands, persons, first) -> list:
    """Фото того, кто сказал цитату: архивное фото с его именем или снимок, который выбрал Claude, если в его фразе есть фамилия.
    Не нашлось — пусто (шаблон без фото): чужое лицо рядом с цитатой приписало бы её другому."""
    nm = _names(who)
    if not nm:
        return []
    by_m = {c['marker']: c for c in cands}
    out = [p['path'] for p in persons if nm & _toks(p['person'])]
    out += [by_m[m]['path'] for m in (first or []) if m in by_m and nm & _toks(by_m[m]['said'] + ' ' + by_m[m]['about'])]
    return list(dict.fromkeys(out))[:6]


def _checker(ins, cands, host):
    """Проверка варианта обложки (от Claude или из правки человека) → кандидат или None. Цифра — только как во вставке-цифре,
    цитата — 1–7 слов дословно из вставки-цитаты, подчёркнутая фраза — дословно из поста, карта — только готовая."""
    by = {k: {x['marker']: x for x in ins[k]} for k in ('number', 'quote', 'post', 'map')}
    by_m = {c['marker']: c for c in cands}

    def check(v, human=False):
        t = str(v.get('template') or '')
        if t not in TEMPLATES:
            return None
        ln = [_cl(x) for x in (v.get('lines') or []) if _cl(x)]
        ph = [str(m).strip() for m in (v.get('photos') or []) if str(m).strip()]
        mk = str(v.get('marker') or '').strip()
        c = {'template': t}
        if t in ('two_photos', 'main', 'face'):
            if not ln or (t == 'face' and not host):
                return None
            c.update(lines=[x[:40] for x in ln[:2]], topic=ln[0])
            if t == 'two_photos':
                c['photos'] = [m for m in ph if m in by_m][:2]
            elif t == 'main':
                c['slots'] = [_pool(cands, ' '.join(ln[:2]), ph[:1])]
            return c
        if t in ('wide', 'half', 'circle'):   # 29.12: те же две строки; снимок — к первой, в круг — человек из второй
            if not ln:
                return None
            two = ln[1] if len(ln) > 1 else ln[0]
            slots = [_pool(cands, ln[0], ph[:1])]
            if t == 'circle':
                slots.append(list(dict.fromkeys(_pool(cands, two, ph[1:2]) + [x['path'] for x in ins.get('person') or [] if _names(x['person']) & _toks(two)])))
            return dict(c, lines=[x[:40] for x in ln[:2]], slots=slots, topic=ln[0])
        if t == 'three':
            if len(ln) < 3:
                return None
            ws = [x[:16] for x in ln[:3]]
            slots = [_pool(cands, w, ph[i:i + 1]) for i, w in enumerate(ws)]
            if not all(slots):
                return None
            return dict(c, lines=ws, slots=slots, topic=' '.join(ws))
        x = by[t].get(mk) if t in by else None
        if t == 'number':
            if not x:
                return None
            dig = re.sub(r'\D', '', ln[0]) if ln else ''
            n = ln[0] if (human and ln) or (dig and dig == re.sub(r'\D', '', x['number'])) else x['number']
            lab = ln[1] if len(ln) > 1 else x['label']
            if not lab:
                return None
            return dict(c, lines=[n[:16], lab[:44]], source=x['source'], slots=[_pool(cands, x['story'] + ' ' + lab, ph[:1])],
                        topic=x['story'] or lab, marker=mk)
        if t == 'quote':
            if not x or not ln or not (human or (len(_words(ln[0])) <= 7 and verbatim(ln[0], x['quote']))):
                return None
            who = ln[1] if len(ln) > 1 and (human or _names(x['who']) & _toks(ln[1])) else x['who']
            if x['source'] and x['source'].lower() not in who.lower():
                who = (who + ' · ' + x['source']) if who else x['source']
            sp = _speaker(x['who'] or who, cands, ins['person'], ph)
            return dict(c, lines=[ln[0][:60], who[:110]], slots=[sp] if sp else [], topic=x['story'] or ln[0], marker=mk)
        if t == 'post':
            if not x or not ln:
                return None
            hl = exact_part(ln[1], x['text']) if len(ln) > 1 else ''
            return dict(c, lines=[ln[0][:40], hl], post={'channel': x['channel'], 'text': x['text']}, topic=x['story'] or ln[0], marker=mk)
        if t == 'map':
            if not x or not ln:
                return None
            return dict(c, lines=ln[:2], map=x['path'], topic=x['story'] or ln[0], marker=mk)
        return None
    return check


def variants(r: dict, d: dict, p: dict, ins: dict, cands: list) -> list:
    """Кандидаты на обложку: варианты Claude (проверенные; первый весит больше) + запасные, которые код собирает сам из строк
    обложки и вставок; правки человека — поверх. Один кандидат на шаблон."""
    meta = r.get('meta') or {}
    pub = meta.get('pub') if isinstance(meta.get('pub'), dict) else {}
    cv = pub.get('cover') if isinstance(pub.get('cover'), dict) else {}
    host = str(d.get('host_on_camera')).upper() in ('TRUE', '1') if d.get('host_on_camera') is not None else True
    check = _checker(ins, cands, host)
    out = []
    for i, v in enumerate([x for x in (cv.get('variants') or []) if isinstance(x, dict)][:4]):
        c = check(v)
        if c:
            out.append(dict(c, w=(3.0, 2.2, 1.6, 1.2)[i], src='claude'))
    ln = p['lines']
    if ln:   # запасные — код сам, из строк обложки и вставок главного сюжета
        mk = [c['marker'] for c in p['photos']]
        out.append({'template': 'two_photos', 'lines': ln[:2], 'photos': mk[:2], 'topic': ln[0], 'w': 1.0, 'src': 'code'})
        out.append({'template': 'main', 'lines': ln[:1], 'slots': [_pool(cands, ln[0], mk[:1])], 'topic': ln[0], 'w': .8, 'src': 'code'})
        if host:
            out.append({'template': 'face', 'lines': ln[:2], 'topic': ln[0], 'w': .8, 'src': 'code'})
        top = _toks(ln[0])
        nb = next((x for x in ins['number'] if top & _toks(x['story']) and x['label'] and len(x['label']) <= 32), None)
        if nb:
            out.append({'template': 'number', 'lines': [nb['number'], nb['label']], 'source': nb['source'], 'marker': nb['marker'],
                        'slots': [_pool(cands, nb['story'])], 'topic': nb['story'] or nb['label'], 'w': .7, 'src': 'code'})
        mp = next((x for x in ins['map'] if top & _toks(x['story'])), None)
        if mp:
            out.append({'template': 'map', 'lines': ln[:1], 'map': mp['path'], 'marker': mp['marker'], 'topic': mp['story'] or ln[0],
                        'w': .7, 'src': 'code'})
    own = coverphoto.on(d)   # 29.12: снимки к строкам подберёт coverphoto.dress — вид обложки не выкидываем раньше времени
    if v2_on(d):   # v2: только шаблоны с фото; «главное» и «цифра» — только если к ним нашёлся снимок
        out = [c for c in out if c['template'] in V2_TEMPLATES and (own or c['template'] == 'two_photos' or any((c.get('slots') or [[]])[0]))]
    if mix_on(d):   # 29.12: ещё три вида — из тех же строк и снимков, что Claude выбрал для «двух фото»
        two = max((c for c in out if c['template'] == 'two_photos'), key=lambda c: c['w'], default=None)
        if two:
            for t in ('wide', 'circle', 'half'):
                c = check({'template': t, 'lines': two['lines'], 'photos': two.get('photos') or [x['marker'] for x in p['photos']]})
                if c and not c['slots'][0]:      # к первой строке снимок не нашёлся — любой живой снимок выпуска, первые — ближе к теме
                    c['slots'][0] = [x['path'] for x in p['pool'] if x['kind'] == 'source_media'][:8]
                if c and (own or all(c['slots'])):
                    out.append(dict(c, w=1.0, src=two['src']))
            out = [dict(c, lines=two['lines'][:2]) if c['template'] == 'main' and len(c.get('lines') or []) < 2 else c for c in out]
    best = {}
    for c in out:
        if c['template'] not in best or c['w'] > best[c['template']]['w']:
            best[c['template']] = c
    ed = cv.get('edits') if isinstance(cv.get('edits'), dict) else {}
    if mix_on(d) and ed:   # 29.12: строки у пяти видов одни и те же — правка на одном действует и на остальных («Другой шаблон» не вернёт ошибку)
        two = ('two_photos', 'wide', 'circle', 'half', 'main')
        cur = str((meta.get('cover') if isinstance(meta.get('cover'), dict) else {}).get('template') or '')
        base_ed = next((ed[t] for t in (cur, *two) if t in two and isinstance(ed.get(t), list) and any(_cl(x) for x in ed[t])), None)
        if base_ed:
            ed = dict({t: base_ed for t in two}, **ed)
    for t, e in ed.items():   # человек поправил строки шаблона — его слова главнее (проверки «дословно» для него нет)
        if t in best and isinstance(e, list) and any(_cl(x) for x in e):
            c = check(dict(best[t], lines=e, photos=best[t].get('photos') or []), human=True)
            if c:
                best[t] = dict(best[t], **c, edited=True)
    return list(best.values())


def order(r: dict, cand: list, hist: list, tired: list, v2: bool = False) -> list:
    """Порядок кандидатов: сначала разрешённые по всем правилам, потом с послаблениями (тема, затем шаблон не как у последней);
    внутри — случайно с весами (вес Claude; шаблон, которого не было в 5 последних, — ×1,6). Случай свой у каждого выпуска.
    v2 (18.12): без случайности и без «не как вчера» — «два фото» → «главное» → «цифра», внутри — вариант Claude раньше запасного;
    «усталая» тема (память выпусков) — по-прежнему в конец."""
    if v2:
        pri = {t: i for i, t in enumerate(V2_TEMPLATES)}
        for c in cand:
            c['level'] = 4 if any(same_topic(c['topic'], t) for t in tired) else 0
        return sorted(cand, key=lambda c: (c['level'], pri.get(c['template'], 9), -float(c.get('w') or 0)))
    rnd = random.Random(int(hashlib.sha1(str(r['id']).encode()).hexdigest()[:8], 16))
    last2 = [h['template'] for h in hist[:2]]
    recent = {h['template'] for h in hist}
    topics = [h['topic'] for h in hist[:2] if h['topic']]

    def level(c):
        if any(same_topic(c['topic'], t) for t in tired):
            return 4
        if c['template'] in last2[:1]:
            return 3
        if c['template'] in last2:
            return 2
        return 1 if any(same_topic(c['topic'], t) for t in topics) else 0
    groups = {}
    for c in cand:
        c['level'] = level(c)
        groups.setdefault(c['level'], []).append(c)
    out = []
    for lv in sorted(groups):
        xs = groups[lv]
        while xs:
            k = rnd.choices(range(len(xs)), weights=[c['w'] * (1.6 if c['template'] not in recent else 1.0) for c in xs])[0]
            out.append(xs.pop(k))
    return out


def mix_order(r: dict, cand: list, hist: list, tired: list) -> list:
    """«Обложки по очереди» (29.12): первым — вид, которого среди 12 последних обложек меньше всего (поровну — случайно, случай свой у выпуска:
    иначе вид прилип бы к дню недели), вчерашний и позавчерашний — последними. «Усталая» тема, как везде, в самый конец.
    level: 0 — можно, 2 и 3 — такой вид был позавчера и вчера, 4 — «усталая» тема."""
    seq = [h['template'] for h in hist]
    rnd = random.Random(int(hashlib.sha1((str(r['id']) + 'mix').encode()).hexdigest()[:8], 16))
    luck = {t: rnd.random() for t in MIX_TEMPLATES}

    def key(c):
        t = c['template']
        lv = 3 if t in seq[:1] else 2 if t in seq[:2] else 0
        c['level'] = 4 if any(same_topic(c['topic'], x) for x in tired) else lv
        return c['level'] == 4, lv, seq.count(t), luck.get(t, 1)
    return sorted(cand, key=key)


def pick_color(r: dict, tpl: str, hist: list, v2: bool = False, mix: bool = False) -> str:
    """Цвет шаблона: случайный из его палитры, но не как у последней обложки. v2 — всегда один (узнаваемость серии); mix (29.12) — не как у двух
    последних, из остальных — тот, которого не было дольше всех."""
    if mix and tpl in MIX_COLORS:
        last = [h['color'] for h in hist]
        ago = {c: last.index(c) if c in last else 99 for c in MIX_COLORS[tpl]}
        top = max(ago.values())
        opts = [c for c in MIX_COLORS[tpl] if ago[c] == top]
        return opts[random.Random(int(hashlib.sha1((str(r['id']) + tpl).encode()).hexdigest()[:8], 16)).randrange(len(opts))]
    if v2 and tpl in V2_COLORS:
        return V2_COLORS[tpl]
    rnd = random.Random(int(hashlib.sha1((str(r['id']) + tpl).encode()).hexdigest()[:8], 16))
    pal = TEMPLATES[tpl]['colors']
    last = hist[0]['color'] if hist else ''
    opts = [c for c in pal if c != last] or pal
    return opts[rnd.randrange(len(opts))]


def choose(r: dict, d: dict) -> dict:
    p = _plan(r, 0)
    cands = candidates(r)
    ins = inserts(r)
    mix = mix_on(d) and worker_templates('cover_mix')   # сервер монтажа обновляется, когда свободен: старый новых видов не знает
    if not mix and mix_on(d):
        d = dict(d, fx_cover_mix='FALSE')
    hist = history(r, 12 if mix else 5)
    mem = _script(r).get('memory')
    mem = mem if isinstance(mem, dict) else {}
    tired = [str(t) for t in (mem.get('fatigue') or []) if t] + \
        [str(x.get('title')) for x in (mem.get('stories') or []) if isinstance(x, dict) and x.get('fat') and x.get('title')]
    cand = variants(r, d, p, ins, cands)
    if coverphoto.on(d):   # 29.12: снимок к строке — только из её сюжета (fx_cover_story)
        cand = coverphoto.dress(cand, r, _script(r))
    return {'order': mix_order(r, cand, hist, tired) if mix else order(r, cand, hist, tired, v2_on(d)), 'hist': hist, 'plan': p, 'cands': cands,
            'ins': ins, 'v2': v2_on(d), 'mix': mix}


def _date_short(r: dict) -> str:
    t = r.get('created_at') or dt.datetime.now(dt.timezone.utc)
    if isinstance(t, str):
        t = dt.datetime.fromisoformat(t)
    t = t.astimezone(ZoneInfo('Europe/Sofia'))
    return f'{t.day}.{t.month:02d}'


def _body(r: dict, d: dict, c: dict, ch: dict, sh: int, b64: bool = False, preview: str = '') -> dict:
    """Что отправить серверу монтажа для кандидата c (шаблон, цвет, строки, фото по местам, карта, пост)."""
    tpl, ln = c['template'], list(c.get('lines') or [])
    by_m = {x['marker']: x for x in ch['cands']}
    body = {'episode_id': r['id'], 'label': _label(d), 'date': _date(r), 'date_short': _date_short(r), 'b64': b64,
            'brand': {'accent_color': d.get('accent_color') or '#E53935'}, 'template': tpl, 'color': COLORS[c['color']][0],
            'avoid': [h for x in ch['hist'][:3] for h in x['hashes']], 'shift': sh}
    if ch.get('v2'):   # 18.12: сервер рисует крупнее и оставляет пустым правый нижний угол (длительность ролика на YouTube)
        body['v2'] = True
    if c.get('stories'):   # 29.12, «Фото обложки — из своей новости»: own — снимки строк местами не менять; seen — их уже смотрел Claude, брать по порядку
        body.update(own=True, **({} if c.get('blind') else {'seen': True}))
    if tpl == 'two_photos' and c.get('pair'):     # слева — к первой строке, справа — ко второй; чужими сервер их не меняет
        ps = [x[sh % len(x):] + x[:sh % len(x)] for x in c['pair']]
        body.update(photos=[x[0] for x in ps], lines=ln[:2], quote=ch['plan']['quote'] if c.get('src') == 'code' else '')
        if worker_templates('cover_story'):       # сервер монтажа постарше мест у «двух фото» не знает — берёт первые снимки
            body['slots'] = ps
    elif tpl == 'two_photos':
        p = _plan(r, sh) if sh else ch['plan']
        ph = p['photos'] if sh else ([by_m[m] for m in (c.get('photos') or []) if m in by_m] or p['photos'])
        body.update(photos=[x['path'] for x in ph], lines=ln[:2], quote=ch['plan']['quote'] if c.get('src') == 'code' else '')
        if str(d.get('fx_cover_pick') if d.get('fx_cover_pick') is not None else 'FALSE').upper() == 'TRUE' and not sh:
            body['pool'] = [x['path'] for x in ch['plan']['pool']]
    elif tpl in ('main', 'number', 'quote', 'three', 'wide', 'circle', 'half'):
        slots = [list(x) for x in (c.get('slots') or [])]
        if sh:
            slots = [x[sh % len(x):] + x[:sh % len(x)] if x else x for x in slots]
        body['slots'] = slots
        if tpl == 'number':
            body.update(number=ln[0] if ln else '', lines=ln[1:2], source=('источник: ' + c['source']) if c.get('source') else '')
        elif tpl == 'quote':
            body.update(quote=ln[0] if ln else '', who=ln[1] if len(ln) > 1 else '', lines=[])
        else:
            body['lines'] = ln[:3 if tpl == 'three' else 2]
    elif tpl == 'post':
        body.update(lines=ln[:1], post=dict(c.get('post') or {}, highlight=ln[1] if len(ln) > 1 else ''))
    elif tpl == 'map':
        body.update(lines=ln[:2], map=c.get('map') or '')
    else:
        body['lines'] = ln[:2]
    if preview:
        body.update(preview=preview, small=True)
    return body


_FEAT = {'at': 0.0, 'has': []}


def worker_templates(name: str = 'cover_templates') -> bool:
    """Умеет ли сервер монтажа шаблоны обложки (features: cover_templates; cover_mix — три вида от 29.12). Сервер пересобирается, когда свободен, —
    до этого Студия рисует прежнюю обложку, а не просит у старого сервера то, чего он не знает. Ответ помним 5 минут."""
    now = time.time()
    if now - _FEAT['at'] > 300:
        try:
            h = httpx.get(config.WORKER_URL + '/health', headers={'X-Worker-Key': config.WORKER_KEY}, timeout=6).json()
            _FEAT['has'] = [str(x) for x in (h.get('features') or [])]
        except (httpx.HTTPError, ValueError, AttributeError):
            _FEAT['has'] = []
        _FEAT['at'] = now
    return name in _FEAT['has']


def _post_worker(body: dict) -> tuple:
    try:
        resp = httpx.post(config.WORKER_URL + '/cover', json=body, headers={'X-Worker-Key': config.WORKER_KEY}, timeout=240)
    except httpx.HTTPError as e:
        raise CoverError(f'сервер монтажа не ответил: {e.__class__.__name__}')
    try:
        res = resp.json()
    except ValueError:
        res = {}
    return resp.status_code, res if isinstance(res, dict) else {}


def _render_rot(r: dict, d: dict, old: dict, sh: int, step, actor: str, b64: bool, ws: str) -> dict:
    """Обложка с ротацией: кандидаты по порядку; шаблон, для которого у выпуска нет данных (409: нет кадра ведущего, карты,
    фото), пропускаем — берём следующий."""
    ch = choose(r, d)
    od = ch['order']
    if not od:
        raise CoverError('Нет текста для обложки — напиши строки на странице выпуска')
    if step is None:   # «Пересобрать», правка строк — тот же шаблон, что на обложке (обложка до ротации — «два фото»)
        want = old.get('template') or ('two_photos' if old.get('at') else '')
        k = next((i for i, c in enumerate(od) if c['template'] == want), int(old.get('step') or 0)) if want else int(old.get('step') or 0)
    else:
        k = int(step)
    errs = []
    for i in range(len(od)):
        j = (k + i) % len(od)
        c = od[j]
        c['color'] = pick_color(r, c['template'], ch['hist'], ch.get('v2', False), ch.get('mix', False))
        code, res = _post_worker(_body(r, d, c, ch, sh, b64))
        if code == 409:
            errs.append(f"{TEMPLATES[c['template']]['name']}: {res.get('message') or res.get('error') or 'нет данных'}")
            continue
        if code != 200 or not res.get('path'):
            raise CoverError(f'сервер монтажа не нарисовал обложку ({code})')
        tpl = res.get('template') or 'two_photos'   # старый сервер монтажа шаблонов не знает — нарисовал прежнюю
        by_path = {x['path']: x['marker'] for x in ch['cands']}
        cov = {'at': dt.datetime.now(dt.timezone.utc).isoformat(), 'by': actor, 'shift': sh, 'template': tpl,
               'color': c['color'] if tpl == c['template'] else 'red', 'step': j, 'n': len(od), 'level': c.get('level', 0),
               'src': c.get('src') or '', 'lines': c.get('lines') or [], 'topic': str(c.get('topic') or '')[:160],
               'quote': ch['plan']['quote'] if tpl == 'two_photos' and c.get('src') == 'code' else '',
               'photos': [by_path[x] for x in (res.get('used') or []) if x in by_path], 'hashes': res.get('hashes') or [],
               'bytes': res.get('bytes'), 'yt': old.get('yt') or {}, 'picked': bool(res.get('used')), 'skipped': errs[:6],
               'faces': [x for x in (res.get('faces') or []) if isinstance(x, (int, float))][:3] if isinstance(res.get('faces'), list) else None,
               'order': [x['template'] for x in od][:8], 'alts': []}
        if c.get('stories'):   # 29.12: о каких сюжетах строки и что на снимках — для страницы выпуска и разбора
            cov.update(stories=c['stories'], shots=coverphoto.used(r, res.get('used') or [x[sh % len(x)] for x in c.get('pair') or []]))
        db.x("UPDATE k_episodes SET meta = COALESCE(meta, '{}'::jsonb) || jsonb_build_object('cover', %s::jsonb), updated_at = now() WHERE id = %s",
             (json.dumps(cov, ensure_ascii=False), r['id']))
        coverphoto.sign(r['id'], cov.get('shots'))
        db.audit(actor, 'cover_render', {'id': r['id'], 'template': tpl, 'color': cov['color'], 'step': j, 'shift': sh}, ws)
        if b64:
            cov['b64'] = res.get('b64') or ''
        return cov
    raise CoverError('Ни один шаблон обложки не нарисовался: ' + '; '.join(errs)[:300])


def preview(eid: str, template: str = '', lines: list | None = None, marker: str = '', photos: list | None = None, color: str = '',
            ws: str = config.WORKSPACE) -> dict:
    """Для MCP и проверки: без template — что есть у выпуска для обложки (порядок шаблонов, вставки, снимки, прошлые обложки);
    с template — превью картинкой (out/cover_pv_<шаблон>.jpg), обложка выпуска не меняется. lines/marker/photos — свой вариант
    (проверяется так же, как вариант Claude); без них — кандидат этого шаблона из ротации."""
    r = _ep(eid)
    if not (r.get('meta') or {}).get('final_url'):
        raise CoverError('Обложка рисуется после монтажа')
    if template and not worker_templates():
        raise CoverError('Сервер монтажа ещё не обновился (нет cover_templates) — подожди, пока он освободится')
    d = _dir(r, ws)
    if template == 'story':   # 29.12: что нашлось к строкам — «Фото обложки — из своей новости», ничего не меняя
        return coverphoto.rehearse(r, d, lines, ws)
    ch = choose(r, d)
    info = {'order': [{'template': c['template'], 'name': TEMPLATES[c['template']]['name'], 'level': c.get('level'), 'src': c.get('src'),
                       'lines': c.get('lines'), 'topic': c.get('topic')} for c in ch['order']],
            'history': ch['hist'], 'inserts': {k: [{x2: y for x2, y in x.items() if x2 not in ('path', 'text')} for x in v][:12] for k, v in ch['ins'].items()},
            'photos': [{x2: c[x2] for x2 in ('marker', 'kind', 'story', 'said')} for c in ch['cands']][:30]}
    if not template:
        return {'info': info}
    if template not in TEMPLATES:
        raise CoverError('Нет такого шаблона: ' + ', '.join(TEMPLATES))
    if lines or marker or photos:
        host = str(d.get('host_on_camera')).upper() in ('TRUE', '1') if d.get('host_on_camera') is not None else True
        c = _checker(ch['ins'], ch['cands'], host)({'template': template, 'lines': lines or [], 'marker': marker, 'photos': photos or []})
        if not c:
            raise CoverError('Вариант не прошёл проверку (цифра/цитата/фраза должны быть из выпуска, маркер — нужного вида)')
        c.setdefault('topic', (c.get('lines') or [''])[0])
    else:
        c = next((x for x in ch['order'] if x['template'] == template), None)
        if not c:
            raise CoverError(f'У выпуска нет данных для шаблона «{TEMPLATES[template]["name"]}»')
    c['color'] = color if color in COLORS else pick_color(r, template, ch['hist'], ch.get('v2', False), ch.get('mix', False))
    code, res = _post_worker(_body(r, d, c, ch, 0, preview='pv_' + template))
    if code != 200:
        raise CoverError(res.get('message') or f'сервер монтажа ответил {code}')
    return {'template': template, 'name': TEMPLATES[template]['name'], 'color': c['color'], 'lines': c.get('lines'),
            'drawn': res.get('template'), 'small': res.get('small') or '', 'info': info}


def alternatives(eid: str, ws: str = config.WORKSPACE, actor: str = 'owner') -> list:
    """«Варианты для теста»: ещё 2 шаблона (следующие в ротации) отдельными картинками cover_alt1.jpg и cover_alt2.jpg —
    для «Проверки и сравнения» (Test & Compare) в YouTube Studio. Обложка выпуска не меняется."""
    with _lock:
        r = _ep(eid)
        meta = r.get('meta') or {}
        cov = meta.get('cover') if isinstance(meta.get('cover'), dict) else {}
        if not cov.get('at'):
            raise CoverError('Сначала обложка — «Пересобрать»')
        if not worker_templates():
            raise CoverError('Сервер монтажа ещё не обновился — варианты будут, когда он освободится')
        d = _dir(r, ws)
        ch = choose(r, d)
        files = []
        for c in [x for x in ch['order'] if x['template'] != cov.get('template')]:
            if len(files) >= 2:
                break
            c['color'] = pick_color(r, c['template'], ch['hist'], ch.get('v2', False), ch.get('mix', False))
            code, res = _post_worker(_body(r, d, c, ch, 0, preview='alt%d' % (len(files) + 1)))
            if code == 200 and res.get('template') == c['template']:
                files.append({'template': c['template'], 'name': TEMPLATES[c['template']]['name'], 'color': c['color'],
                              'file': 'cover_alt%d.jpg' % (len(files) + 1), 'at': dt.datetime.now(dt.timezone.utc).isoformat()})
        db.x("UPDATE k_episodes SET meta = jsonb_set(COALESCE(meta, '{}'::jsonb), '{cover,alts}', %s::jsonb, true) WHERE id = %s",
             (json.dumps(files, ensure_ascii=False), eid))
        db.audit(actor, 'cover_alts', {'id': eid, 'templates': [x['template'] for x in files]}, ws)
        return files


def render(eid: str, ws: str = config.WORKSPACE, actor: str = 'auto', shift: int | None = None, b64: bool = False, step: int | None = None) -> dict:
    """Нарисовать обложку (сервер монтажа). shift=None — как в прошлый раз (или 0); число — «Другие фото».
    step — «Другой шаблон» (номер в порядке ротации); None — как в прошлый раз. Ротация — если у направления включено
    «Обложка: разные шаблоны»; иначе как раньше: «два фото со швом» цвета канала."""
    coverphoto.prepare(eid, ws)   # 29.12: снимки к сюжетам строк (fx_cover_story); выключено или уже есть — сразу дальше
    with _lock:
        r = _ep(eid)
        meta = r.get('meta') or {}
        if not meta.get('final_url'):
            raise CoverError('Обложка рисуется после монтажа')
        old = meta.get('cover') if isinstance(meta.get('cover'), dict) else {}
        sh = int(old.get('shift') or 0) if shift is None else int(shift)
        if step is not None and step != int(old.get('step') or 0):
            sh = 0   # другой шаблон — фото с начала
        d0 = _dir(r, ws)
        rot_err = ''
        if rotation_on(d0) and worker_templates():
            try:
                return _render_rot(r, d0, old, sh, step, actor, b64, ws)
            except CoverError as e:   # ни один шаблон не вышел — выпуск не остаётся без обложки: прежняя «два фото»
                rot_err = str(e)[:300]
                log.warning('обложка %s: шаблоны не вышли (%s) — рисую прежнюю', eid, rot_err)
            except Exception as e:   # ошибка в коде ротации — тоже прежняя обложка
                log.exception('обложка %s: ротация', eid)
                rot_err = f'{e.__class__.__name__}: {e}'[:300]
        p = _plan(r, sh)
        if not p['lines']:
            raise CoverError('Нет текста для обложки — напиши строки на странице выпуска')
        d = _dir(r, ws)
        body = {'episode_id': eid, 'photos': [c['path'] for c in p['photos']], 'lines': p['lines'], 'quote': p['quote'],
                'label': _label(d), 'date': _date(r), 'brand': {'accent_color': d.get('accent_color') or '#E53935'}, 'b64': b64}
        # 04.12 «Обложка: лучшие фото»: Claude выбирает фото вслепую (видит только подписи) — 04.12 взял картинку-текст и флаг.
        # Сервер монтажа смотрит на сами снимки: картинки-текст и флаги меняет на живые фото, одно — с лицом. «Другие фото» — как раньше
        pick = str(d.get('fx_cover_pick') if d.get('fx_cover_pick') is not None else 'FALSE').upper() == 'TRUE'
        if pick and not sh:
            body['pool'] = [c['path'] for c in p['pool']]
        try:
            resp = httpx.post(config.WORKER_URL + '/cover', json=body, headers={'X-Worker-Key': config.WORKER_KEY}, timeout=120)
            res = resp.json() if resp.status_code == 200 else {}
        except (httpx.HTTPError, ValueError) as e:
            raise CoverError(f'сервер монтажа не ответил: {e.__class__.__name__}')
        if resp.status_code != 200 or not res.get('path'):
            raise CoverError(f'сервер монтажа не нарисовал обложку ({resp.status_code})')
        by_path = {c['path']: c['marker'] for c in p['pool']}
        used = [by_path[x] for x in (res.get('used') or []) if x in by_path] if body.get('pool') else []
        cov = {'at': dt.datetime.now(dt.timezone.utc).isoformat(), 'by': actor, 'shift': sh, 'lines': p['lines'], 'quote': p['quote'],
               'photos': used or [c['marker'] for c in p['photos']], 'bytes': res.get('bytes'), 'yt': old.get('yt') or {},
               'picked': bool(used)}
        if rot_err:   # ротация включена, но не вышла: шаблон и цвет — для паспорта и статистики, причина — для разбора
            cov.update(template='two_photos', color='red', rot_error=rot_err)
        db.x("UPDATE k_episodes SET meta = COALESCE(meta, '{}'::jsonb) || jsonb_build_object('cover', %s::jsonb), updated_at = now() WHERE id = %s",
             (json.dumps(cov, ensure_ascii=False), eid))
        db.audit(actor, 'cover_render', {'id': eid, 'photos': cov['photos'], 'shift': sh}, ws)
        if b64:
            cov['b64'] = res.get('b64') or ''
        return cov


def to_youtube(eid: str, ws: str = config.WORKSPACE, actor: str = 'auto') -> dict:
    """Поставить обложку выпуску на YouTube (thumbnails.set через n8n). Нужен канал, подтверждённый по телефону."""
    r = _ep(eid)
    meta = r.get('meta') or {}
    vid = r.get('youtube_id') or meta.get('yt_main') or ''
    cov = meta.get('cover') if isinstance(meta.get('cover'), dict) else {}
    if not vid:
        raise CoverError('Выпуска ещё нет на YouTube')
    if not cov.get('at'):
        raise CoverError('Обложки ещё нет — сначала «Пересобрать обложку»')
    try:
        resp = flow.post(WEBHOOK, {'episode_id': eid, 'youtube_id': vid}, 90)
        res = resp.json() if resp.status_code == 200 else {}
    except (httpx.HTTPError, ValueError) as e:
        res, resp = {'ok': False, 'error': f'n8n не ответил: {e.__class__.__name__}'}, None
    if resp is not None and resp.status_code == 404:
        res = {'ok': False, 'error': 'В n8n нет включённого процесса «Студия · 🖼 Обложка на YouTube»'}
    elif resp is not None and resp.status_code != 200:
        res = {'ok': False, 'error': f'n8n ответил {resp.status_code}'}
    if isinstance(res, list):
        res = res[0] if res else {}
    yt = {'at': dt.datetime.now(dt.timezone.utc).isoformat(), 'ok': bool(res.get('ok')), 'video': vid, 'cover_at': cov.get('at'),
          'error': str(res.get('error') or '')[:300]}
    db.x("UPDATE k_episodes SET meta = jsonb_set(COALESCE(meta, '{}'::jsonb), '{cover,yt}', %s::jsonb, true) WHERE id = %s",
         (json.dumps(yt, ensure_ascii=False), eid))
    db.audit(actor, 'cover_youtube', {'id': eid, 'ok': yt['ok'], 'error': yt['error'][:120]}, ws)
    return yt


def _ts(v):
    try:
        t = dt.datetime.fromisoformat(str(v).replace('Z', '+00:00'))
        return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None


def _when(meta: dict, status: str):
    """Когда выпуск последний раз переходил в status (по meta.timeline)."""
    for t in reversed(meta.get('timeline') or []):
        if isinstance(t, dict) and t.get('s') == status:
            return _ts(t.get('at'))
    return None


def after_youtube(eid: str, ws: str = config.WORKSPACE) -> None:
    """К6 загрузил выпуск — ставим обложку (в фоне, ошибки только в журнал: публикацию это не задерживает)."""
    def run():
        try:
            r = _ep(eid)
            meta = r.get('meta') or {}
            if not enabled(r, ws) or not (r.get('youtube_id') or meta.get('yt_main')):
                return
            cov = meta.get('cover') if isinstance(meta.get('cover'), dict) else {}
            if not cov.get('at'):
                render(eid, ws)
                cov = (_ep(eid).get('meta') or {}).get('cover') or {}
            else:
                req = _when(meta, 'publish_requested')
                if req and _ts(cov['at']) and _ts(cov['at']) > req:
                    return   # обложку перерисовали уже после публикации — на видео её ставит человек кнопкой
            yt = cov.get('yt') or {}
            if yt.get('ok') and yt.get('video') == (r.get('youtube_id') or meta.get('yt_main')) and yt.get('cover_at') == cov.get('at'):
                return   # эта же обложка этому видео уже стоит
            res = to_youtube(eid, ws)
            if not res['ok']:
                db.notify(f'🖼 Обложка на YouTube не встала: {res["error"] or "без ответа"}. Студия → выпуск → «Поставить на YouTube».', 'cover', ws)
        except Exception as e:  # обложка не должна ронять публикацию
            log.warning('обложка %s: %s', eid, e)
    threading.Thread(target=run, name='cover-yt', daemon=True).start()


def view(r: dict, ws: str = config.WORKSPACE) -> dict:
    """Для страницы выпуска: когда нарисована, что на ней, стоит ли на YouTube, из каких снимков можно выбрать.
    С ротацией (08.12) — ещё шаблон, цвет, строки и подписи полей этого шаблона, сколько шаблонов в запасе, варианты для теста."""
    meta = r.get('meta') or {}
    cov = meta.get('cover') if isinstance(meta.get('cover'), dict) else {}
    tpl = cov.get('template') if cov.get('template') in TEMPLATES else 'two_photos'
    return {'enabled': enabled(r, ws), 'at': cov.get('at') or '', 'photos': cov.get('photos') or [], 'error': cov.get('error') or '',
            'yt': cov.get('yt') or {}, 'candidates': len(candidates(r)) if meta.get('final_url') else 0,
            'rotation': rotation_on(_dir(r, ws)), 'template': tpl if cov.get('at') else '', 'template_name': TEMPLATES[tpl]['name'],
            'color': cov.get('color') or '', 'color_name': COLORS.get(cov.get('color') or '', ('', ''))[1], 'lines': cov.get('lines') or [],
            'labels': TEMPLATES[tpl]['labels'], 'n': int(cov.get('n') or 0), 'alts': cov.get('alts') or [],
            'shots': cov.get('shots') or [], 'uses_photos': tpl in ('two_photos', 'main', 'number', 'quote', 'three', 'face', 'wide', 'circle', 'half')}


def loop() -> None:
    """Готовы монтаж и тексты, а обложки нет — рисуем сами (до 2 попыток; только выпуски, ждущие решения)."""
    time.sleep(70)
    while True:
        try:
            if db.table_exists('k_episodes'):
                rows = db.q("SELECT id, meta FROM k_episodes WHERE meta ? 'final_url' AND meta ? 'pub' AND NOT (meta ? 'cover') "
                            "AND status = 'preview_ready' AND mode IS DISTINCT FROM 'arec' AND COALESCE((meta->>'cover_tries')::int, 0) < 2 ORDER BY updated_at DESC LIMIT 3")
                for x in rows:
                    n = int((x.get('meta') or {}).get('cover_tries') or 0) + 1
                    db.x("UPDATE k_episodes SET meta = meta || jsonb_build_object('cover_tries', %s::int) WHERE id = %s", (n, x['id']))
                    r = _ep(x['id'])
                    if not enabled(r):
                        continue
                    try:
                        render(x['id'])
                    except (CoverError, LookupError) as e:
                        log.warning('обложка %s: %s', x['id'], e)
                        if n >= 2:
                            db.notify(f'🖼 Обложка для {x["id"]} не получилась: {str(e)[:200]}. Студия → выпуск → «Пересобрать обложку».', 'cover')
        except Exception as e:
            log.warning('обложки: %s', e)
        time.sleep(60)
