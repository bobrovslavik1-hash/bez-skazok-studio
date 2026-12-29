"""Тексты публикации выпуска: YouTube (выпуск и каждый шортс), Facebook, Threads (цепочка постов), пост для Telegram,
подписи для TikTok.

Пишет их Claude — сам, как только готов монтаж, или по кнопке на странице выпуска. Запрос идёт через процесс n8n
«Студия · ✍️ Claude для Студии» (POST /webhook/studio-claude, ключ сервера монтажа): ключ Anthropic остаётся в n8n,
а расход Студия считает по запускам n8n, как у остальных шагов (costs.py).

Тексты лежат в k_episodes.meta.pub и правятся на странице выпуска. Публикуется ровно сохранённое:
YouTube — К6 (n8n), Facebook и Threads — Студия (meta.py), Telegram — Студия (telegram.py). Хэштеги канала — из «Направлений», плюс 2–3 по темам выпуска.
"""
import datetime as dt
import json
import logging
import os
import re
import threading
import time

import httpx

from . import config, db, directions
from .flow import runs as flow   # процесс ведёт n8n или Студия — решает движок (23.12, задача 80)

log = logging.getLogger('studio.pubtexts')

MODEL = 'claude-sonnet-5-5'      # n8n всё равно ставит свою модель и потолок токенов — это лишь пожелание
WEBHOOK = '/webhook/studio-claude'
PARTS = ('youtube', 'shorts', 'facebook', 'threads', 'telegram', 'cover')
# 18.12 «Обложка v2» (fx_cover_v2): правила обложки по данным 03–17.12 и исследованию 17.12 (лучше всего — два фото с лицами
# ньюсмейкеров и 2 короткие строки о темах №1–2; текст на тёмном фоне, цитата без субъекта, карта, лицо ведущего — в 3–30 раз хуже)
COVER_V2_RULE = (
    '- cover — обложка YouTube: её видят в ленте и рядом с чужими роликами, чаще с телефона. По ней за секунду понятно, что случилось. '
    '2 строки = 2 темы:\n'
    '  · 1-я строка — тема №1 выпуска по силе для нашего зрителя (украинцы дома и уехавшие, русскоязычные украинцы, россияне против войны), '
    '2-я — тема №2. Сила: гибель людей и удары по городам Украины → мобилизация, отсрочки, ТЦК, бронь → решения США и ЕС о помощи, оружии '
    'и переговорах → удары и кризисы в России (НПЗ, бензин, деньги). Тема ниже 3-го места по силе — нельзя. '
    'Обложка и заголовок — про одно: 1-я строка — о том же главном сюжете, с которого начинается заголовок YouTube и сам выпуск '
    '(18.12: заголовок про Крымский мост, а обложка «192 дрона за ночь» — так нельзя).\n'
    '  · Каждая строка — 2–4 слова и НЕ ДЛИННЕЕ 20 знаков с пробелами (лучше 12–18). В каждой — конкретика: кто или где + что или цифра: '
    '«12 погибших за сутки», «Отсрочки после 25 — всё», «Удар по Рязанскому НПЗ». Нельзя: оценки без субъекта («Это абсурд», '
    '«Новое торможение»), вопрос без факта, «шок», «срочно», кавычки, цитаты. Цифры — только люди, ракеты, дроны, км; без «до» и «млрд ₽».\n'
    '  · Честно: только то, что есть в выпуске. Обычным регистром, без точки в конце (заглавными сделает обложка).\n'
    '  · photos — 2 номера из списка СНИМКИ ДЛЯ ОБЛОЖКИ: 1-й — живой кадр события 1-й строки (огонь, разрушения, спасатели, люди, техника) '
    'или лицо того, о ком она; 2-й — лицо узнаваемого человека из 2-й темы (Зеленский, Трамп, Путин, министр, генерал…), если по фразе ведущего '
    'видно, что на снимке он, иначе живой кадр 2-й темы. Снимок — к своей строке (смотри фразу, к которой он стоит). Нельзя: скриншоты '
    'статей, картинки с текстом, флаги, логотипы, документы, карты.\n')
# 29.12 «Фото обложки — из своей новости» (fx_cover_story, задача 100): к каждой строке — номер её сюжета; снимки Студия берёт только из него (coverphoto.py)
COVER_STORY_RULE = (
    '  · stories — номера сюжетов из списка СЮЖЕТЫ: [о каком 1-я строка, о каком 2-я]. Снимок к строке будет только из этого сюжета, поэтому номер — точно того, о котором она. '
    'И photos — только снимки своего сюжета; живого в нём нет — вместо номера пустая строка: Студия найдёт фото этой новости сама.\n')
# 29.12 «Открывать событием» (fx_open_event): выпуск начинается с самой сильной новости дня — о ней и обложка
COVER_OPEN_RULE = '  · Выпуск открывает главная новость дня — сюжет №1. 1-я строка обложки — о нём, 2-я — о самой сильной теме из остальных.\n'
# 29.12 «Заголовок — из трёх первых новостей» (fx_title_first): заголовок и обложка обещают только то, что зритель услышит сразу. К3 так пишет сценарий, здесь — итоговый заголовок
TITLE_TOP3_RULE = (' Заголовок обещает только сюжеты 1, 2 и 3 из списка СЮЖЕТЫ: зритель нажимает из-за темы и ждёт её сразу, а тему, которая идёт четвёртой или позже, '
                   'дожидается каждый пятый. Первая часть — о сюжете 1. Яркая тема из середины выпуска — в описании, не в заголовке.')
COVER_TOP3_RULE = '  · Обложка — как и заголовок — только о сюжетах 1–3: 1-я строка о сюжете 1, 2-я — о сюжете 2 или 3, о том, который сильнее.\n'
LIM = {'yt_title': 100, 'yt_desc': 3000, 'short_title': 90, 'short_desc': 600, 'tiktok': 1500, 'fb': 3000,
       'th_post': 500, 'th_posts': 8, 'tags': 5, 'tg': 800, 'cover_line': 34, 'cover_quote': 70}   # tg — чтобы к подписи (до 1024) влезли заголовок, ссылка и хэштеги
TG_LINKS = ('auto', 'youtube', 'facebook', 'none')
SKIP_HEADS = ('заход', 'вступление', 'итог', 'итоги')
_locks: dict = {}
_locks_guard = threading.Lock()


class PubError(Exception):
    """Понятная человеку причина, почему тексты не получились."""


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _lock(eid: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(eid, threading.Lock())


# ---------- что за выпуск ----------
def _ctx(eid: str, ws: str) -> tuple:
    r = db.q1('SELECT id, direction_id, mode, status, script, meta, youtube_id FROM k_episodes WHERE id = %s', (eid,))
    if not r:
        raise LookupError('Нет такого выпуска')
    meta = r.get('meta') or {}
    script = r.get('script') if isinstance(r.get('script'), dict) else None
    sid = meta.get('script_id')
    if not script and sid:
        s = db.q1('SELECT script FROM k_episodes WHERE id = %s', (sid,))
        script = s['script'] if s and isinstance(s.get('script'), dict) else None
    d = db.q1('SELECT name, style_prompt, hashtags, fx_cover_rotation, host_on_camera, '
              "COALESCE(to_jsonb(studio_directions)->>'fx_cover_v2', 'FALSE') AS fx_cover_v2, "
              "COALESCE(to_jsonb(studio_directions)->>'fx_threads_hook', 'FALSE') AS fx_threads_hook, "
              "COALESCE(to_jsonb(studio_directions)->>'fx_cover_story', 'FALSE') AS fx_cover_story, COALESCE(to_jsonb(studio_directions)->>'fx_open_event', 'FALSE') AS fx_open_event, "
              "COALESCE(to_jsonb(studio_directions)->>'fx_title_first', 'FALSE') AS fx_title_first FROM studio_directions WHERE workspace_id = %s AND id = %s",
              (ws, r['direction_id'])) or {}
    return r, meta, script or {}, d


def _words(t) -> list:
    return re.sub(r'[^\w\s]', ' ', str(t or '').lower().replace('ё', 'е')).split()


def _plain(script: dict) -> list:
    """Части сценария без меток вставок [1], [2]…"""
    return [{'heading': str(s.get('heading') or ''), 'text': re.sub(r'\s*\[\d+\]', '', str(s.get('text') or '')), 'opinion': opinion(s)}
            for s in (script.get('segments') or []) if isinstance(s, dict)]


def opinion(seg: dict) -> list:
    """Тезисы мнения ведущего (мнение своими словами, К3 с fx_own_opinion): список строк, пусто — нет."""
    op = seg.get('opinion') if isinstance(seg, dict) else None
    return [str(x).strip() for x in op if str(x or '').strip()][:6] if isinstance(op, list) else []


def _between(script: dict, sh: dict) -> str:
    """Текст шортса: от первых слов до последних (их сценарист копирует из текста дословно).
    Шортс из мнения (opinion_of — номер сюжета) — тезисы мнения: дословного текста у него нет, ведущий говорит своими словами."""
    if sh.get('opinion_of'):
        try:
            seg = _plain(script)[int(sh['opinion_of']) - 1]
        except (ValueError, TypeError, IndexError):
            seg = {}
        return ('Мнение ведущего (своими словами), тезисы: ' + '; '.join(seg.get('opinion') or []))[:1500] if seg.get('opinion') else ''
    toks = ' '.join(p['text'] for p in _plain(script)).split()
    flat, idx = [], []
    for i, t in enumerate(toks):
        for w in _words(t):
            flat.append(w)
            idx.append(i)

    def seek(ws_: list, frm: int = 0) -> int:
        n = len(ws_)
        if not n:
            return -1
        for p in range(max(0, frm), len(flat) - n + 1):
            if flat[p:p + n] == ws_:
                return p
        return -1
    a_w = _words(sh.get('start_anchor'))
    a = seek(a_w) if a_w else -1
    if a < 0 and len(a_w) > 3:
        a = seek(a_w[:3])
    if a < 0:
        return ''
    b_w = _words(sh.get('end_anchor'))
    b = seek(b_w, a) if b_w else -1
    end = b + len(b_w) - 1 if b >= 0 and b - a < 400 else min(len(flat) - 1, a + 120)
    return ' '.join(toks[idx[a]: idx[end] + 1])[:1500]


def shorts(meta: dict, script: dict) -> list:
    """Шортсы выпуска: после монтажа — по файлам (meta.shorts: short_1, short_2…), до монтажа — по сценарию."""
    sc = [x for x in (script.get('shorts') or []) if isinstance(x, dict)]
    made = [x for x in (meta.get('shorts') or []) if isinstance(x, dict) and x.get('name')]
    out = []
    if made:
        for i, x in enumerate(made):
            m = next((s for s in sc if s.get('title') and s.get('title') == x.get('title')), None)
            if m is None:
                n = re.search(r'(\d+)$', str(x['name']))
                k = int(n.group(1)) - 1 if n else i
                m = sc[k] if 0 <= k < len(sc) else {}
            out.append({'name': str(x['name']), 'title': str(x.get('title') or m.get('title') or ''),
                        'text': str(x.get('text') or '') or _between(script, m), 'main': bool(m.get('main'))})   # main — о главной новости дня (29.12, fx_short_main)
    else:
        for i, s in enumerate(sc):
            out.append({'name': f'short_{i + 1}', 'title': str(s.get('title') or ''), 'text': _between(script, s), 'main': bool(s.get('main'))})
    return out


def _srt_text(eid: str) -> str:
    """Расшифровка своего видео (без сценария): субтитры, которые сделал монтаж."""
    if not re.fullmatch(r'[A-Za-z0-9._-]{3,120}', eid or ''):
        return ''
    p = os.path.join(config.MEDIA_DIR, eid, 'out', 'subs.srt')
    try:
        with open(p, encoding='utf-8') as f:
            raw = f.read()
    except OSError:
        return ''
    lines = [ln.strip() for ln in raw.splitlines()]
    return ' '.join(ln for ln in lines if ln and not ln.isdigit() and '-->' not in ln)


def channel_tags(d: dict) -> list:
    return directions.tags(d.get('hashtags') or '')


# ---------- просьба к Claude ----------
def hook_on(d: dict) -> bool:
    """18.12 (задача 63/64, Алекс): «Threads: цепляющая цепочка» — переключатель направления fx_threads_hook."""
    return str((d or {}).get('fx_threads_hook') or 'FALSE').upper() == 'TRUE'


def _n_threads(script: dict, hook: bool = False) -> int:
    heads = [h for h in (str(c.get('heading') or '').strip() for c in (script.get('chapters') or []) if isinstance(c, dict))
             if h and h.lower() not in SKIP_HEADS]
    if hook:   # крючок + «главное за день» + сюжеты + итог
        return max(4, min(7, len(heads) + 2))
    return max(3, min(6, len(heads) + 2))


# 18.12 (Алекс: «в Threads читают — нужна триггер-движуха… правда, но с хуком, подъёбом, зацепом»).
# Почему так: в Threads охват дают ответы и разговор, приманки («напиши ДА») режутся, ссылки собирают мало реакций;
# в новостях сильнее всего цепляют угроза и потеря, личная ставка, незакрытый вопрос, противоречие и конкретика.
# Выключено — просьба для threads прежняя, слово в слово.
def threads_hook_rule(n: int) -> str:
    return (
        f'- threads — цепочка из {n} постов для Threads, каждый до 450 знаков. В Threads читают и спорят: охват дают ответы людей, '
        'поэтому цепочка должна цеплять и вызывать спор — но только правдой из выпуска.\n'
        '  · 1-й пост — крючок под картинкой-обложкой выпуска: 1–3 короткие строки, до 220 знаков. Первая строка — главное событие дня '
        'коротко и конкретно, как подпись к фото (пример: «Крымский мост. Железная дорога.»). Дальше — то, что задевает лично, или '
        'противоречие (пример: «Аксёнов признал удар. Минобороны РФ — ни слова.») и обещание продолжения в ветке. Без ссылки и без хэштегов.\n'
        '  · 2-й пост — «Главное за день»: 3–5 строк через тире, каждая — один факт с цифрой, местом или именем.\n'
        '  · Дальше — по посту на самые цепляющие сюжеты, в таком порядке важности: угроза жизни и удары → мобилизация, ТЦК, бронь, '
        'отсрочки → деньги, цены, свет → статус украинцев за границей → США, ЕС, переговоры → Россия изнутри. В каждом: 1-я строка — '
        'крючок (контраст, цифра или «это касается тех, у кого…»), потом факт из выпуска, потом позиция ведущего прямо, от первого лица '
        '(«я считаю…», «по-моему…»). В 1–2 постах цепочки — живой вопрос, на который у людей правда разные ответы (пример: «Бронь по квотам — '
        'это честно или новая лазейка?»), а не просьба «пишите в комментариях».\n'
        '  · Последний пост — итог одной фразой и что весь разбор в выпуске (ссылку Студия добавит сама).\n'
        '  Как цеплять (честно): угроза и потеря цепляют сильнее хороших новостей; личная ставка («касается тебя, мужа, твоей брони»); '
        'незакрытый вопрос (ответ — в следующем посте); противоречие и несправедливость (одни признали, другие молчат; правила для одних '
        'и для других); конкретика (числа, места, имена) сильнее общих слов; ясная позиция вызывает спор, нейтральный пересказ — нет.\n'
        '  Нельзя: выдумывать и преувеличивать, обещать то, чего нет в выпуске, «ШОК», «СРОЧНО», капслок, оскорблять людей и группы, '
        'натравливать одних на других, приманки вроде «поставь лайк» или «напиши ДА», радоваться чьей-то гибели.\n')


def _prompt(r: dict, meta: dict, script: dict, d: dict, sh: list) -> tuple:
    name = d.get('name') or 'Без сказок'
    ctags = ' '.join(channel_tags(d)) or '—'
    hook = hook_on(d)
    n = _n_threads(script, hook)
    # память выпусков (08.12, fx_memory, правило усталости): тема два выпуска подряд в главных — не первой строкой обложки;
    # короткие продолжения прошлых тем («Коротко о вчерашнем») и повторы — не для обложки
    mem = script.get('memory') if isinstance(script.get('memory'), dict) else {}
    mst = [x for x in (mem.get('stories') or []) if isinstance(x, dict) and x.get('title')]
    tired = list(dict.fromkeys([str(t) for t in (mem.get('fatigue') or []) if t] + [str(x['title']) for x in mst if x.get('fat')]))[:4]
    small = [str(x['title']) for x in mst if x.get('cls') in ('dev', 'rep')][:4]
    mem_rule = (('- Память выпусков: 1-я строка обложки — НЕ о темах, которые уже два выпуска подряд были главными: «' + '», «'.join(tired) + '». ' if tired else '- ')
                + ('Короткие продолжения прошлых тем — не для обложки: «' + '», «'.join(small) + '».' if small else '')).rstrip() + '\n' if (tired or small) else ''
    # 08.12, этап 2: «Обложка: разные шаблоны» (fx_cover_rotation) — Claude предлагает 3 варианта под 3 разных шаблона,
    # код Студии проверяет и выбирает (cover.py). Выключено — просьба к Claude прежняя, слово в слово
    from . import cover
    rot = cover.rotation_on(d)
    v2 = rot and cover.v2_on(d)   # 18.12 «Обложка v2» — поверх ротации (без неё — прежняя просьба, слово в слово)
    from . import coverphoto
    story = v2 and coverphoto.on(d) and bool(script.get('segments'))   # 29.12: выключено — просьба прежняя, слово в слово
    first = v2 and str(d.get('fx_open_event') or 'FALSE').upper() == 'TRUE'
    top3 = str(d.get('fx_title_first') or 'FALSE').upper() == 'TRUE' and len(script.get('segments') or []) > 3
    rot_rule, rot_parts, rot_json = '', [], ''
    if rot:
        ins = cover.inserts(r)
        hist = cover.history(r)
        host = str(d.get('host_on_camera')).upper() in ('TRUE', '1') if d.get('host_on_camera') is not None else True
        avail = {'number': bool(ins['number']), 'quote': bool(ins['quote']), 'post': bool(ins['post']), 'map': bool(ins['map']), 'face': host}
        tpl_help = [
            ('two_photos', '«Два фото со швом»: lines — 2 строки по 2–4 слова; photos — 2 снимка (к 1-й и ко 2-й строке)'),
            ('main', '«Главное» — одна резкая новость дня: lines — 1 строка до 4 слов (можно 2-ю до 5 слов); photos — 1 снимок героя или места этой новости'),
            ('three', '«Три сюжета» — день без одной главной темы: lines — 3 слова, по одному на сюжет (до 10 букв: «Саров», «Зонтик», «Бензин»); '
                      'photos — по снимку к каждому слову, в том же порядке'),
            ('number', '«Крупная цифра»: marker — номер из списка ЦИФРЫ; lines — [цифра как во вставке, что это — 2–4 слова]; photos — 1 снимок к этой теме'),
            ('quote', '«Цитата» — с подписью, кто сказал, поэтому здесь цитата уместна: marker — номер из списка ЦИТАТЫ; lines — [2–5 слов ДОСЛОВНО из этой цитаты, кто сказал и о чём — коротко]; '
                      'photos — снимок ТОГО, КТО СКАЗАЛ, только если в СНИМКАХ ДЛЯ ОБЛОЖКИ видно по фразе, что это он; иначе пусто'),
            ('post', '«Скрин поста» — громкое заявление в Telegram (особенно Z-каналов): marker — номер из списка ПОСТЫ; '
                     'lines — [заголовок 2–3 слова, фраза из поста ДОСЛОВНО до 12 слов — её подчеркнём]'),
            ('map', '«Карта» — истории «где и откуда»: marker — номер из списка КАРТЫ; lines — [2–4 слова: что и где]'),
            ('face', '«Лицо ведущего» — кадр ведущего, когда главное — его реакция: lines — [2–3 слова крупно, 2–4 слова мельче]; снимки не нужны'),
        ]
        recent = ('Недавние обложки (не повторяй их шаблоны и темы 1-й строки): ' + '; '.join(
            f"{cover.TEMPLATES[h['template']]['name']} — «{h['topic']}»" for h in hist[:2]) + '.\n') if hist else ''
        rot_rule = ('- cover.variants — 3 варианта обложки под 3 РАЗНЫХ шаблона, самый сильный — первым. Каждый: template, lines, photos '
                    '(номера из СНИМКОВ ДЛЯ ОБЛОЖКИ), marker (номер вставки — где сказано). Шаблоны:\n'
                    + ''.join(f'  · {t} {h}\n' for t, h in tpl_help if avail.get(t, True))
                    + '  Те же правила, что для cover.lines: честно, только из выпуска, «усталые» темы — не первой строкой. ' + recent)
        lst = [('ЦИФРЫ (номер — цифра — что это — сюжет)', [f"- {x['marker']} — {x['number']} — {x['label']} — {x['story']}" for x in ins['number'][:12]]),
               ('ЦИТАТЫ (номер — цитата — кто — сюжет)', [f"- {x['marker']} — «{x['quote']}» — {x['who']} — {x['story']}" for x in ins['quote'][:10]]),
               ('ПОСТЫ (номер — канал — текст — сюжет)', [f"- {x['marker']} — {x['channel']} — «{x['text'][:400]}» — {x['story']}" for x in ins['post'][:8]]),
               ('КАРТЫ (номер — место — сюжет)', [f"- {x['marker']} — {x['place']} — {x['story']}" for x in ins['map'][:8]])]
        rot_parts = [h + ':\n' + '\n'.join(v) for h, v in lst if v]
        rot_json = ',"variants":[{"template":"","marker":"","lines":[""],"photos":["номер"]}]'
        if v2:   # 18.12 «Обложка v2»: только шаблоны с фото, без «не повторяй недавние»; из списков — только цифры
            rot_rule = ('- cover.variants — 3 варианта, лучший первым:\n'
                        '  1) template "two_photos" — те же 2 строки и 2 снимка, что в cover;\n'
                        '  2) template "main" — lines: [тема №1 до 20 знаков, тема №2 до 20 знаков], photos: 1 снимок — живой кадр или лицо из темы №1;\n'
                        '  3) template "number" — только если в списке ЦИФРЫ есть число погибших, раненых, ракет, дронов или км из темы №1–2: '
                        'marker — номер из ЦИФРЫ, lines: [число как во вставке, что это — до 20 знаков], photos: 1 живой кадр этой темы. '
                        'Нет такой цифры — третий вариант не пиши.\n'
                        '  Другие шаблоны не предлагай.\n')
            rot_parts = [h + ':\n' + '\n'.join(v) for h, v in lst[:1] if v]
    system = (
        f'Ты — редактор соцсетей канала «{name}». Видео уже записано; ты пишешь тексты, с которыми оно выйдет на площадках.\n'
        + (f'Стиль канала: {d.get("style_prompt")}\n' if d.get('style_prompt') else '')
        + 'Правила:\n'
        '- Только то, что есть в МАТЕРИАЛАХ. Ничего не выдумывай: ни фактов, ни цифр, ни цитат.\n'
        '- Факт с пометкой «ОДИН ИСТОЧНИК» — только со ссылкой на источник («по данным …»). «НЕ ПОДТВЕРЖДЕНО» как факт не используй.\n'
        '- Заголовки цепляют, но честно: не обещают того, чего нет в видео. Без капслока, без «ШОК» и «СРОЧНО».\n'
        '- Живой разговорный русский, коротко. Без эмодзи. Без ссылок и адресов сайтов — ссылки Студия добавит сама.\n'
        f'- Хэштеги: 2–3 по главным темам выпуска, на русском, одно слово или слитно (#ВоенныйБюджет), с решёткой. '
        f'Хэштеги канала ({ctags}) не повторяй — Студия добавит их сама.\n'
        'Что написать:\n'
        '- youtube.title — заголовок до 95 знаков; youtube.description — 3–6 строк: о чём выпуск и почему его смотреть '
        '(главы, источники и ссылки Студия добавит сама); youtube.hashtags.' + (TITLE_TOP3_RULE if top3 else '') + '\n'
        '- shorts — для КАЖДОГО шортса из списка, с тем же name: title — до 80 знаков, цепляет с первых слов; '
        'description — 1–2 строки; tiktok — подпись для TikTok: 1–2 живых предложения, можно вопрос к зрителю; hashtags — 2–3.\n'
        '- facebook.text — 2–4 строки над видео на странице.\n'
        '- telegram.text — пост в Telegram-канал под обложкой выпуска: 2–5 коротких строк — главное в выпуске и почему его стоит '
        'посмотреть; можно перечислить 2–3 сюжета, каждый с новой строки через тире. Заголовок, ссылку и хэштеги Студия добавит сама.\n'
        + (threads_hook_rule(n) if hook else
           f'- threads — цепочка из {n} постов, каждый до 450 знаков. 1-й — заход: главное за день и зачем читать дальше '
           '(к нему прикрепится ссылка на видео). Дальше — по посту на сюжет: факт из выпуска и короткий вывод ведущего '
           '(«на мой взгляд…»). Последний — короткий итог и приглашение посмотреть выпуск.\n')
        + (COVER_V2_RULE + (COVER_STORY_RULE if story else '') + (COVER_TOP3_RULE if top3 else COVER_OPEN_RULE if first else '') if v2 else
           '- cover — обложка YouTube, крупный текст поверх фото: lines — 2 строки по 2–4 слова (до 26 знаков каждая): '
           '1-я — главная тема выпуска, 2-я — вторая по силе. Цепко, как заголовок на первой полосе, но честно: только то, что есть в выпуске. '
           'Обычным регистром, без кавычек и точки в конце (заглавными их сделает обложка). photos — номера 1–2 снимков из списка '
           'СНИМКИ ДЛЯ ОБЛОЖКИ: первый — к 1-й строке, второй — ко 2-й. Снимок должен подходить к своей строке: смотри фразу, к которой он стоит, — '
           'если строка о Киеве, не бери снимок к словам Кремля, и наоборот. Лучше снимки людей и мест, чем скриншоты и картинки с текстом. '
           'Цитату на обложку не пиши: рядом с фото она приписалась бы тому, кто на снимке (её может добавить ведущий сам).\n')
        + mem_rule + rot_rule +
        'Ответь ТОЛЬКО JSON без markdown:\n'
        '{"youtube":{"title":"","description":"","hashtags":["#…"]},'
        '"shorts":[{"name":"short_1","title":"","description":"","tiktok":"","hashtags":["#…"]}],'
        '"facebook":{"text":""},"telegram":{"text":""},"threads":["…"],'
        '"cover":{"lines":["",""],"photos":["номер"]' + (',"stories":[1,2]' if story else '') + rot_json + '}}')
    parts = ['НАЗВАНИЕ ВЫПУСКА: ' + str(script.get('yt_title') or script.get('title') or r['id'])]
    if script.get('yt_description'):
        parts.append('ЧЕРНОВИК ОПИСАНИЯ ОТ СЦЕНАРИСТА:\n' + str(script['yt_description']))
    heads = [str(c.get('heading') or '') for c in (script.get('chapters') or []) if isinstance(c, dict) and c.get('heading')]
    if story or top3:
        parts.append('СЮЖЕТЫ (номер — о чём):\n' + '\n'.join(f"{i}. {str(g.get('heading') or 'без заголовка')}" for i, g in enumerate(script['segments'], 1) if isinstance(g, dict)))
    elif heads:
        parts.append('СЮЖЕТЫ:\n' + '\n'.join('- ' + h for h in heads))
    segs = _plain(script)
    if segs:
        body = '\n\n'.join(('## ' + p['heading'] + '\n' if p['heading'] else '') + p['text'] +
                           ('\nМнение ведущего (тезисы, говорит своими словами): ' + '; '.join(p['opinion']) if p.get('opinion') else '')
                           for p in segs)
        parts.append('ТЕКСТ ВЫПУСКА (что говорит ведущий):\n' + body[:26000])
    else:
        tr = _srt_text(r['id'])
        if not tr:
            raise PubError('Нет ни сценария, ни расшифровки — писать не из чего. Тексты появятся после монтажа.')
        parts.append('РАСШИФРОВКА ВИДЕО:\n' + tr[:26000])
    lab = {'confirmed': 'ПОДТВЕРЖДЕНО', 'single': 'ОДИН ИСТОЧНИК', 'unconfirmed': 'НЕ ПОДТВЕРЖДЕНО'}
    claims = [c for c in (script.get('claims') or []) if isinstance(c, dict) and c.get('text')]
    if claims:
        parts.append('ФАКТЫ ВЫПУСКА С ПРОВЕРКОЙ:\n' + '\n'.join(
            f"- [{lab.get(c.get('status'), 'ОДИН ИСТОЧНИК')}] {c['text']}"
            + (f" (источник: {', '.join(c.get('domains') or [])})" if c.get('status') == 'single' and c.get('domains') else '')
            for c in claims[:60]))
    if sh:
        parts.append('ШОРТСЫ (отдельные короткие ролики из выпуска):\n' + '\n\n'.join(
            f"{s['name']} — «{s['title']}»\n{s['text'] or '(текста нет — ориентируйся на название)'}" for s in sh))
    parts += rot_parts
    cands = cover.candidates(r)[:30]
    if cands:
        parts.append('СНИМКИ ДЛЯ ОБЛОЖКИ (номер — что это — источник — сюжет — фраза ведущего, к которой стоит снимок; по ней понятно, '
                     'кто или что на снимке):\n' + '\n'.join(
            f"- {c['marker']} — {'скриншот статьи' if c['kind'] != 'source_media' else 'картинка из Telegram-поста (бывает с текстом)' if c.get('telegram') else 'фото/видео'}"
            f" — {c['source'] or '?'} — {c['story'] or '—'} — «{c.get('said') or c['about']}»" for c in cands))
    return system, '\n\n'.join(parts)


def _claude(system: str, user: str, eid: str) -> str:
    body = {'episode_id': eid, 'purpose': 'pub_texts',
            'body': {'model': MODEL, 'max_tokens': 12000, 'system': system, 'messages': [{'role': 'user', 'content': user}]}}
    try:
        r = flow.post(WEBHOOK, body, 600)
    except httpx.HTTPError as e:
        raise PubError(f'n8n не ответил: {e.__class__.__name__}')
    if r.status_code == 404:
        raise PubError('В n8n нет включённого процесса «Студия · ✍️ Claude для Студии»')
    if r.status_code != 200:
        raise PubError(f'n8n ответил {r.status_code}')
    try:
        j = r.json()
    except ValueError:
        raise PubError('n8n вернул не JSON')
    if isinstance(j, list):
        j = j[0] if j else {}
    if j.get('error'):
        e = j['error']
        raise PubError('Claude: ' + str(e.get('message') if isinstance(e, dict) else e)[:300])
    txt = next((b.get('text') for b in (j.get('content') or []) if isinstance(b, dict) and b.get('type') == 'text'), '')
    if not txt:
        raise PubError('Claude ничего не написал' + (' (кончились токены)' if j.get('stop_reason') == 'max_tokens' else ''))
    return txt


def _parse(txt: str) -> dict:
    m = re.search(r'\{[\s\S]*\}', re.sub(r'^```(?:json)?|```\s*$', '', txt.strip(), flags=re.M))
    try:
        j = json.loads(m.group(0) if m else txt)
    except (ValueError, AttributeError):
        raise PubError('Claude ответил не в JSON — нажми «Переписать» ещё раз')
    if not isinstance(j, dict):
        raise PubError('Claude ответил не тем — нажми «Переписать» ещё раз')
    return j


def _s(v, n: int) -> str:
    return re.sub(r'[ \t]+', ' ', str(v or '')).strip()[:n]


def _norm(raw: dict, sh: list) -> dict:
    """Ответ Claude или правка человека → один вид хранения, с потолками длины."""
    yt = raw.get('youtube') if isinstance(raw.get('youtube'), dict) else {}
    out = {'youtube': {'title': _s(yt.get('title'), LIM['yt_title']), 'description': str(yt.get('description') or '').strip()[:LIM['yt_desc']],
                       'hashtags': directions.tags(yt.get('hashtags'), LIM['tags'])}}
    rs = raw.get('shorts')
    by_name = {}
    if isinstance(rs, dict):
        by_name = {str(k): v for k, v in rs.items() if isinstance(v, dict)}
    elif isinstance(rs, list):
        lst = [x for x in rs if isinstance(x, dict)]
        by_name = {str(x.get('name')): x for x in lst if x.get('name')}
        for i, s in enumerate(sh):  # модель могла перепутать имена — тогда по порядку
            if s['name'] not in by_name and i < len(lst):
                by_name[s['name']] = lst[i]
    out['shorts'] = {}
    for s in sh:
        x = by_name.get(s['name']) or {}
        out['shorts'][s['name']] = {'title': _s(x.get('title'), LIM['short_title']), 'description': str(x.get('description') or '').strip()[:LIM['short_desc']],
                                    'tiktok': str(x.get('tiktok') or '').strip()[:LIM['tiktok']], 'hashtags': directions.tags(x.get('hashtags'), LIM['tags'])}
    fb = raw.get('facebook') if isinstance(raw.get('facebook'), dict) else {}
    out['facebook'] = {'text': str(fb.get('text') or '').strip()[:LIM['fb']]}
    th = raw.get('threads')
    posts = [str(p or '').strip() for p in (th if isinstance(th, list) else [])]
    out['threads'] = [p for p in posts if p][:LIM['th_posts']]
    tg = raw.get('telegram') if isinstance(raw.get('telegram'), dict) else {}
    out['telegram'] = {'text': str(tg.get('text') or '').strip()[:LIM['tg']], 'link': tg.get('link') if tg.get('link') in TG_LINKS else 'auto'}
    cv = raw.get('cover') if isinstance(raw.get('cover'), dict) else {}
    out['cover'] = {'lines': [x for x in (_s(v, LIM['cover_line']).strip('«»"., ') for v in (cv.get('lines') or [])[:2]) if x],
                    'quote': _s(cv.get('quote'), LIM['cover_quote']).strip('«»" '),
                    'photos': [str(m).strip() for m in (cv.get('photos') or []) if str(m).strip()][:2]}
    st = [int(x) if str(x).strip().isdigit() else 0 for x in (cv.get('stories') if isinstance(cv.get('stories'), list) else [])[:2]]
    if any(st):   # 29.12: о каких сюжетах строки (coverphoto.py)
        out['cover']['stories'] = st
    # 08.12, ротация шаблонов: варианты Claude под разные шаблоны (проверяет и выбирает cover.py) и правки человека по шаблонам
    vs = []
    for v in (cv.get('variants') if isinstance(cv.get('variants'), list) else [])[:4]:
        if isinstance(v, dict) and str(v.get('template') or '').strip():
            vs.append({'template': _s(v.get('template'), 20), 'marker': _s(v.get('marker'), 8),
                       'lines': [_s(x, 120) for x in (v.get('lines') if isinstance(v.get('lines'), list) else [])[:3]],
                       'photos': [_s(m, 8) for m in (v.get('photos') if isinstance(v.get('photos'), list) else [])[:3] if _s(m, 8)]})
    if vs:
        out['cover']['variants'] = vs
    ed = cv.get('edits') if isinstance(cv.get('edits'), dict) else {}
    ed = {_s(k, 20): [_s(x, 120) for x in v[:3]] for k, v in ed.items() if isinstance(v, list)}
    if ed:
        out['cover']['edits'] = ed
    return out


def _store(eid: str, pub: dict) -> None:
    db.x("UPDATE k_episodes SET meta = COALESCE(meta, '{}'::jsonb) || jsonb_build_object('pub', %s::jsonb), updated_at = now() WHERE id = %s",
         (json.dumps(pub, ensure_ascii=False), eid))


# ---------- что видит и делает Студия ----------
def generate(eid: str, actor: str = 'owner', part: str | None = None, ws: str = config.WORKSPACE) -> dict:
    """Claude пишет тексты. part — переписать только одну часть (youtube | shorts | facebook | threads), остальное не трогаем."""
    if part and part not in PARTS:
        raise ValueError('Неизвестная часть текстов')
    lk = _lock(eid)
    if not lk.acquire(blocking=False):
        raise PubError('Тексты этого выпуска уже пишутся — подожди минуту')
    try:
        r, meta, script, d = _ctx(eid, ws)
        sh = shorts(meta, script)
        system, user = _prompt(r, meta, script, d, sh)
        new = _norm(_parse(_claude(system, user, eid)), sh)
        old = meta.get('pub') if isinstance(meta.get('pub'), dict) else None
        if part and old:
            pub = dict(old)
            pub[part] = new[part]
        else:
            pub = new
        if old and isinstance(old.get('telegram'), dict) and old['telegram'].get('link') in TG_LINKS:
            pub['telegram'] = dict(pub.get('telegram') or {}, link=old['telegram']['link'])
        pub.update(generated_at=_now(), model=MODEL, generated_by=actor)
        _store(eid, pub)
        db.audit(actor, 'pub_generate', {'id': eid, 'part': part or 'all'}, ws)
        if part in (None, 'cover') and meta.get('final_url'):  # новые строки обложки — сразу новая картинка
            from . import cover
            try:
                if cover.enabled(r, ws):
                    # новые варианты Claude — ротация с начала (лучший разрешённый шаблон), фото с начала
                    cover.render(eid, ws, actor, 0, False, 0) if cover.rotation_on(d) else cover.render(eid, ws, actor)
            except (cover.CoverError, LookupError) as e:
                log.warning('обложка %s: %s', eid, e)
        return view(eid, ws)
    finally:
        lk.release()


def save(eid: str, data: dict, actor: str = 'owner', ws: str = config.WORKSPACE) -> dict:
    """Правка человека: сохраняем как есть (с потолками длины). Пустой заголовок YouTube не даём."""
    r, meta, script, d = _ctx(eid, ws)
    sh = shorts(meta, script)
    old = meta.get('pub') if isinstance(meta.get('pub'), dict) else {}
    merged = {k: data.get(k, old.get(k)) for k in PARTS}
    ocv = old.get('cover') if isinstance(old.get('cover'), dict) else {}
    if isinstance(data.get('cover'), dict) and data['cover'].get('template'):
        # 08.12, ротация шаблонов: человек правит строки того шаблона, что сейчас на обложке. Его строки хранятся отдельно
        # (cover.edits[шаблон]) и главнее вариантов Claude; у «двух фото» — заодно прежние строки обложки
        t = str(data['cover']['template'])[:20]
        lines = [str(x or '')[:120] for x in (data['cover'].get('lines') or [])][:3]
        merged['cover'] = dict(ocv, edits=dict(ocv.get('edits') if isinstance(ocv.get('edits'), dict) else {}, **{t: lines}))
        if t == 'two_photos':
            merged['cover'].update(lines=lines[:2], quote=str(data['cover'].get('quote', ocv.get('quote')) or ''))
    elif isinstance(data.get('cover'), dict) and 'photos' not in data['cover']:
        merged['cover'] = dict(data['cover'], photos=ocv.get('photos') or [], variants=ocv.get('variants') or [],
                               edits=ocv.get('edits') or {}, stories=ocv.get('stories') or [])
    tgx = merged.get('telegram') if isinstance(merged.get('telegram'), dict) else {}
    if len(str(tgx.get('text') or '').strip()) > LIM['tg']:
        raise ValueError(f'Telegram: текст длиннее {LIM["tg"]} знаков — к нему ещё добавятся заголовок, ссылка и хэштеги')
    pub = _norm(merged, sh)
    if not pub['youtube']['title']:
        raise ValueError('Нужен заголовок YouTube')
    long_posts = [i + 1 for i, p in enumerate(pub['threads']) if len(p) > LIM['th_post']]
    if long_posts:
        raise ValueError('Threads: пост ' + ', '.join(map(str, long_posts)) + f' длиннее {LIM["th_post"]} знаков')
    for k in ('generated_at', 'model', 'generated_by'):
        if old.get(k):
            pub[k] = old[k]
    pub.update(edited_at=_now(), edited_by=actor)
    _store(eid, pub)
    db.audit(actor, 'pub_edit', {'id': eid, 'parts': [k for k in PARTS if k in data]}, ws)
    if pub.get('cover') != old.get('cover') and meta.get('final_url'):  # строки обложки поправили — перерисовать
        from . import cover
        try:
            if cover.enabled(r, ws):
                cover.render(eid, ws, actor)
        except (cover.CoverError, LookupError) as e:
            log.warning('обложка %s: %s', eid, e)
    return view(eid, ws)


def view(eid: str, ws: str = config.WORKSPACE) -> dict:
    """Для страницы выпуска: тексты, шортсы (с файлами), хэштеги канала и что уже опубликовано."""
    r, meta, script, d = _ctx(eid, ws)
    sh = shorts(meta, script)
    pub = meta.get('pub') if isinstance(meta.get('pub'), dict) else None
    files = {x['name']: x for x in (meta.get('shorts') or []) if isinstance(x, dict) and x.get('name')}
    from . import telegram
    tg = telegram.status(ws, r.get('direction_id'))  # канал направления выпуска (04.12)
    lk = telegram.links(r, _privacy(r, ws))
    return {
        'texts': pub, 'channel_tags': channel_tags(d), 'limits': LIM,
        'telegram': {'connected': tg.get('connected', False), 'can_post': tg.get('can_post', False),
                     'chat': (tg.get('chat') or {}).get('title') or (tg.get('chat') or {}).get('username') or '',
                     'links': {'youtube': bool(lk['youtube']), 'youtube_open': lk['youtube_open'], 'facebook': bool(lk['facebook'])},
                     'auto': 'youtube' if lk['youtube'] and lk['youtube_open'] else 'facebook' if lk['facebook'] else 'none'},
        'shorts': [{'name': s['name'], 'title': s['title'], 'file': s['name'] in files, 'main': s.get('main', False)} for s in sh],
        'cover': _cover_view(r, ws),
        'all': _all_view(r, ws),   # кнопка «Опубликовать везде» под видео (04.12)
        'can_write': bool(script.get('segments') or meta.get('final_url')),
        'video_ready': bool(meta.get('final_url')),
        'published': {
            'youtube': {'id': r.get('youtube_id') or '', 'url': ('https://youtu.be/' + r['youtube_id']) if r.get('youtube_id') else '',
                        'shorts': {k: 'https://youtube.com/shorts/' + v for k, v in (meta.get('yt_shorts') or {}).items() if v}},
            'facebook': {'id': meta.get('fb_video_id') or '', 'url': meta.get('fb_url') or ''},
            'threads': {'id': meta.get('threads_post_id') or '', 'url': meta.get('threads_url') or '',
                        'posted': len(meta.get('threads_chain') or ([meta['threads_post_id']] if meta.get('threads_post_id') else []))},
            'telegram': {'url': (meta.get('tg_post') or {}).get('url') or '', 'at': (meta.get('tg_post') or {}).get('at') or '',
                         'shorts': {k: v.get('url') or '' for k, v in (meta.get('tg_shorts') or {}).items() if isinstance(v, dict)}},
        },
    }


def _all_view(r: dict, ws: str) -> dict:
    from . import meta as metamod
    try:
        return metamod.all_view(r, ws)
    except Exception as e:  # кнопка не должна ломать страницу выпуска
        log.warning('«Опубликовать везде» %s: %s', r.get('id'), e)
        return {'targets': [], 'left': [], 'busy': False}


def _cover_view(r: dict, ws: str) -> dict:
    from . import cover
    try:
        return cover.view(r, ws)
    except Exception as e:  # обложка не должна ломать страницу выпуска
        log.warning('обложка %s: %s', r.get('id'), e)
        return {'enabled': False}


def _privacy(r: dict, ws: str) -> str:
    d = db.q1('SELECT youtube_privacy FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, r.get('direction_id'))) or {}
    return d.get('youtube_privacy') or 'private'


def tags_line(pub: dict, extra: list, d_tags: list) -> str:
    return ' '.join(directions.tags(list(d_tags) + list(extra or []), 8))


def for_publish(ep: dict, ws: str = config.WORKSPACE) -> dict | None:
    """Готовые тексты для Facebook и Threads (meta.py). None — текстов ещё нет, публикуем по-старому из сценария."""
    meta = ep.get('meta') or {}
    pub = meta.get('pub') if isinstance(meta.get('pub'), dict) else None
    if not pub:
        return None
    d = db.q1('SELECT hashtags FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, ep.get('direction_id'))) or {}
    ct = channel_tags(d)
    yt = pub.get('youtube') or {}
    return {'title': yt.get('title') or '', 'fb_text': (pub.get('facebook') or {}).get('text') or '',
            'fb_tags': tags_line(pub, yt.get('hashtags') or [], ct),
            'threads': [p for p in (pub.get('threads') or []) if p]}


def for_telegram(ep: dict, ws: str = config.WORKSPACE) -> dict:
    """Пост в Telegram: заголовок, текст (свой для Telegram; нет — как у Facebook, иначе черновик описания), хэштеги, ссылка."""
    r, meta, script, d = _ctx(ep['id'], ws)
    pub = meta.get('pub') if isinstance(meta.get('pub'), dict) else {}
    yt, tg = pub.get('youtube') or {}, pub.get('telegram') or {}
    text = tg.get('text') or (pub.get('facebook') or {}).get('text') or str(script.get('yt_description') or '')
    return {'title': yt.get('title') or script.get('yt_title') or script.get('title') or ep['id'], 'text': text,
            'tags': tags_line(pub, yt.get('hashtags') or [], channel_tags(d)), 'link': tg.get('link') if tg.get('link') in TG_LINKS else 'auto',
            'privacy': _privacy(r, ws)}


def for_telegram_short(ep: dict, name: str, ws: str = config.WORKSPACE) -> dict:
    """Подпись к шортсу в Telegram: его заголовок и описание, хэштеги, ссылка на весь выпуск."""
    r, meta, script, d = _ctx(ep['id'], ws)
    pub = meta.get('pub') if isinstance(meta.get('pub'), dict) else {}
    x = (pub.get('shorts') or {}).get(name) or {}
    made = next((s for s in (meta.get('shorts') or []) if isinstance(s, dict) and s.get('name') == name), {})
    tg = pub.get('telegram') or {}
    return {'title': x.get('title') or made.get('title') or name, 'text': x.get('description') or '',
            'tags': tags_line(pub, x.get('hashtags') or [], channel_tags(d)), 'link': tg.get('link') if tg.get('link') in TG_LINKS else 'auto',
            'privacy': _privacy(r, ws)}


# ---------- сами, после монтажа ----------
def _copy_from_script(eid: str, meta: dict, script_id: str) -> bool:
    """Запись по сценарию: если тексты уже написаны (и, может, поправлены) у сценария — берём их, шортсы по порядку."""
    s = db.q1('SELECT meta FROM k_episodes WHERE id = %s', (script_id,))
    sp = ((s or {}).get('meta') or {}).get('pub')
    if not isinstance(sp, dict):
        return False
    made = [x['name'] for x in (meta.get('shorts') or []) if isinstance(x, dict) and x.get('name')]
    by_name = sp.get('shorts') or {}
    old = list(by_name.values())
    pub = dict(sp)
    # монтаж называет шортсы так же (short_1, short_2…) — сначала по имени, иначе по порядку
    pub['shorts'] = {n: by_name.get(n) or old[i] for i, n in enumerate(made) if n in by_name or i < len(old)}
    pub['copied_from'] = script_id
    _store(eid, pub)
    return True


def due() -> list:
    """Выпуски, которым пора написать тексты. Короткие (mode vrec) — нет: их тексты уже написал КН1 вместе со сценарием (script.pub), лежат в
    «Короткие новости» → «📋 Тексты» (22.12, задача 74: на репетиции Claude писал второй набор за $0,03 — с Threads, куда короткие не идут)."""
    return db.q("SELECT id, meta FROM k_episodes WHERE meta ? 'final_url' AND NOT (meta ? 'pub') AND coalesce(mode, '') <> 'vrec' "
                "AND status IN ('preview_ready', 'partial', 'published', 'publish_requested') "
                "AND COALESCE((meta->>'pub_tries')::int, 0) < 2 ORDER BY updated_at DESC LIMIT 3")


def loop() -> None:
    """Готов монтаж, а текстов нет — пишем сами (до 2 попыток на выпуск; не вышло — сообщение в Telegram)."""
    time.sleep(45)
    while True:
        try:
            if db.table_exists('k_episodes'):
                for r in due():
                    m = r.get('meta') or {}
                    n = int(m.get('pub_tries') or 0) + 1
                    db.x("UPDATE k_episodes SET meta = meta || jsonb_build_object('pub_tries', %s::int) WHERE id = %s", (n, r['id']))
                    try:
                        if m.get('script_id') and _copy_from_script(r['id'], m, m['script_id']):
                            continue
                        generate(r['id'], 'auto')
                    except (PubError, LookupError, ValueError) as e:
                        log.warning('тексты %s: %s', r['id'], e)
                        if n >= 2:
                            db.notify(f'⚠️ Тексты публикации для {r["id"]} не получились: {str(e)[:200]}. '
                                      'Открой выпуск в Студии и нажми «Написать тексты».', 'pub')
        except Exception as e:  # одна поломка не останавливает цикл
            log.warning('тексты публикации: %s', e)
        time.sleep(60)
