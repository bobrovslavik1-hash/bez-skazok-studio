"""Память выпусков (08.12, этап 1 плана «новости без повторов»; переключатель направления «Память выпусков», fx_memory).

Беда была в том, что отбор новостей (К3) ничего не знал о прошлых выпусках: длинную историю (Саров) редакции пишут несколько
дней подряд, и она каждый день снова выигрывала и начало выпуска, и обложку.

Что делает этот модуль (код, без ИИ — бесплатно):
1. Паспорт выпуска (studio_passports): после монтажа — по каждому сюжету название, место в выпуске (первый? на обложке?),
   сколько секунд шёл, 25 ключевых основ слов (тем же способом, что склейка новостей в К3 «Промпт отбора»), имена, числа,
   цитаты, источники, короткие факты и обещания («ждут подписи», «до конца недели»). Раз в 5 минут; обновляется, когда у
   выпуска поменялись обложка, главы или статус. Один паспорт на сценарий: из пересборок берётся та, что вышла.
2. К3 перед сценарием читает паспорта узлом «Направления» и сам решает: новое / развитие / повтор, правило усталости, /держи.
3. «Держать тему» (/держи в боте, studio_memory_holds): тема остаётся главной, даже если код считает её повтором.
"""
import datetime as dt
import hashlib
import json
import logging
import math
import re
import time
from collections import Counter
from zoneinfo import ZoneInfo

from psycopg.types.json import Jsonb

from . import config, db

log = logging.getLogger('studio.memory')
EVERY_SEC = 300
KEEP_DAYS = 14                     # паспорта строим для выпусков за 2 недели (К3 берёт до 7 последних)
# выпуск записан и выходит: уже в монтаже (секунды глав появятся после него — паспорт обновится сам), готов, публикуется, вышел
AIRED = ('recording', 'rendering', 'redo', 'preview_ready', 'partial', 'publish_requested', 'publishing', 'published')
DEAD = ('superseded', 'cancelled', 'error')
SKIP_RE = re.compile(r'^(заход|вступлени|итог|коротко о вчерашнем)', re.I)   # не сюжеты: начало, итог, блок развития
VERSION = 1

# --- тот же разбор на слова, что в К3 «Промпт отбора» (склейка одинаковых новостей): основа — первые 5 букв, числа — '#число' ---
STOP = set(('котор также этого может будет после более всего сейча очень почем сегод говор этому потом тольк когда может между через '
            'своих свои своей сказа заяви завил заявл ранее около однак котрі також цього може після більш всьог сьогод через своїх '
            'свої своєї заяви раніш близь однак telegram канал подпи підпи читай читат новост новин видео відео фото источ джере '
            'передае повід сообщ about after their there would which while being from with this that have will were said says year '
            'years').split())
TOK_RE = re.compile(r'[a-zа-яіїєґ]{4,}|[0-9]{2,}')
YEAR_RE = re.compile(r'20[0-9][0-9]')
URL_RE = re.compile(r'https?://\S+')
MARK_RE = re.compile(r'\s*\[\d+\]')


def toks(text) -> list:
    """Основы слов с повторами (для частоты). Совпадает с toks() в К3: те же буквы, стоп-слова и правило для чисел."""
    t = URL_RE.sub(' ', str(text or '').lower().replace('ё', 'е'))
    out = []
    for w in TOK_RE.findall(t):
        if w.isdigit():
            if not YEAR_RE.fullmatch(w):
                out.append('#' + w)
            continue
        s = w[:5]
        if s not in STOP:
            out.append(s)
    return out


# --- имена, числа, цитаты ---
_CAP = 'A-ZА-ЯЁІЇЄҐ'
WORD_RE = re.compile(r"[\w][\w\-’'ʼ.]*", re.U)
SENT_RE = re.compile(r'(?<=[.!?…])\s+|\n+')
MONTHS = ('январ', 'феврал', 'март', 'апрел', 'мая', 'май', 'июн', 'июл', 'август', 'сентябр', 'октябр', 'ноябр', 'декабр',
          'січ', 'лют', 'берез', 'квіт', 'травн', 'червн', 'липн', 'серпн', 'вересн', 'жовтн', 'листопад', 'грудн',
          'jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec')
NAME_SKIP = {'это', 'этот', 'эта', 'эти', 'там', 'тут', 'теперь', 'сегодня', 'вчера', 'завтра', 'итог', 'что', 'как', 'когда',
             'почему', 'зачем', 'смотрите', 'обратите', 'например', 'кстати', 'а', 'и', 'но', 'или', 'так', 'вот', 'ещё', 'еще',
             'понедельник', 'вторник', 'среда', 'среду', 'четверг', 'пятница', 'пятницу', 'суббота', 'субботу', 'воскресенье',
             'если', 'все', 'всё', 'мы', 'вы', 'он', 'она', 'они', 'даже', 'из-за', 'пока', 'после', 'перед', 'для', 'по', 'на', 'в', 'с',
             'его', 'её', 'их', 'тот', 'та', 'то', 'также', 'потом', 'нет', 'да', 'уже', 'ещё', 'при', 'без', 'над', 'под', 'от', 'до'}
NUM_RE = re.compile(r'(?<![\w.,])(\d{1,3}(?:[   ]\d{3})+|\d+(?:[.,]\d+)?)(?:\s?(%|процент\w*|тыс\w*|млн|млрд|км|литр\w*|'
                    r'человек|погиб\w*|ранен\w*|ракет\w*|дрон\w*|\$|долл\w*|евро|гривен|грн|руб\w*))?', re.I)
TIME_RE = re.compile(r'\b\d{1,2}:\d{2}\b')
QUOTE_RE = re.compile(r'[«“"]([^«»“”"]{6,240})[»”"]')
# издания: их называют в тексте («как пишет Медуза»), но участниками сюжета они не являются
OUTLET_ST = set(toks('Медуза Медузы Агентство Агентства Reuters Bloomberg Axios Politico Independent Insider Wall Street Journal Times '
                     'Guardian Telegraph Financial ТАСС РИА Новости Интерфакс Укрінформ Укринформ Суспільне Суспильне hromadske ASTRA Вёрстка '
                     'Верстка Медиазона Свобода Svoboda Radio Настоящее время DeepState Мілітарний Милитарный Defense Express РБК Українська правда '
                     'Украинская УНІАН УНИАН Kyiv NBC CNN Fox News WDR Moscow'))
PROMISE_RE = re.compile(r'обеща|пообеща|ждут|жд[её]т|задержива|отлож|пока не |до сих пор не|ожида|планиру|намерен|собира(?:ет|ются|ется)|подпиш|рассмотр|проголосу|вступ(?:ит|ят) в силу|'
                        r'до конца (?:недели|месяца|года)|в ближайш|на следующей неделе|к концу|до \d{1,2} (?:декабр|январ|феврал)|'
                        r'готов(?:ит|ят)ся|долж(?:ен|на|ны) (?:быть|будет|подписать|принять|решить)|обіця|очіку|планує|має намір', re.I)


def _norm_num(raw: str) -> str:
    s = re.sub(r'[   ]', '', raw).replace(',', '.')
    if '.' in s:
        s = s.rstrip('0').rstrip('.') or '0'
    return s


def numbers(text: str, limit: int = 20) -> list:
    """Числа текста без лет, дат и времени: «5 погибших», «50 литров», «24%» → ['5', '50', '24%']."""
    t = TIME_RE.sub(' ', MARK_RE.sub(' ', str(text or '')))   # [12] — метки вставок, а не числа
    out = []
    for m in NUM_RE.finditer(t):
        n = _norm_num(m.group(1))
        tail = t[m.end():m.end() + 14].lower()
        if YEAR_RE.fullmatch(n) or re.fullmatch(r'19\d\d', n):
            continue
        if any(tail.lstrip('  ').startswith(mo) for mo in MONTHS):   # «9 декабря» — дата, а не число новости
            continue
        try:
            if float(n) < 2 and '.' not in n:
                continue
        except ValueError:
            continue
        unit = (m.group(2) or '').lower()
        val = n + ('%' if unit.startswith(('%', 'процент')) else '')
        if val not in out:
            out.append(val)
        if len(out) >= limit:
            break
    return out


def names(text: str, limit: int = 30) -> list:
    """Имена, места, организации: слова с большой буквы не в начале предложения, аббревиатуры, «Название в кавычках»."""
    out, seen = [], set()

    def add(n):
        n = n.strip(' .,:;!?-—–«»"“”()')
        if len(n) < 2 or n.lower() in NAME_SKIP:
            return
        k = n.lower()
        if k not in seen:
            seen.add(k)
            out.append(n)

    text = MARK_RE.sub('', str(text or ''))
    for q in re.findall(r'«([^«»]{2,60})»', text):       # «Татнефть», «Кит» — название в кавычках, даже в начале фразы
        if q[:1].isupper() and len(q.split()) <= 4:
            add(q)
    for sent in SENT_RE.split(text):
        run = []
        for i, m in enumerate(WORD_RE.finditer(sent)):
            w = m.group(0).rstrip('.')
            cap = w[:1].isupper() or (w[:1].isdigit() and re.search(r'[A-Za-zА-Яа-я]', w))
            before = sent[:m.start()].rstrip()
            # начало фразы: первое слово, после двоеточия, тире или открытой кавычки («Мы не…» — не имя)
            first = i == 0 or before[-1:] in ':—–-«"“(' or w.lower() in NAME_SKIP
            abbr = len(w) >= 2 and w.isupper()
            if cap and (not first or abbr or (re.search(r'[A-Za-z]', w) and not w.istitle())) and w.lower() not in NAME_SKIP:
                if run and m.start() - run[-1][1] > 1:   # между словами запятая или другое — это уже другое имя
                    add(' '.join(x[0] for x in run))
                    run = []
                run.append((w, m.end()))
            else:
                if run:
                    add(' '.join(x[0] for x in run))
                run = []
        if run:
            add(' '.join(x[0] for x in run))
        if len(out) >= limit:
            break
    return out[:limit]


def quotes(text: str, limit: int = 6) -> list:
    out = []
    for q in QUOTE_RE.findall(MARK_RE.sub('', str(text or ''))):
        q = re.sub(r'\s+', ' ', q).strip()
        if len(q.split()) >= 3 and q not in out:
            out.append(q[:200])
        if len(out) >= limit:
            break
    return out


# --- главы → секунды ---
def _hhmmss(s: str) -> int | None:
    p = s.split(':')
    try:
        p = [int(x) for x in p]
    except ValueError:
        return None
    return p[0] * 60 + p[1] if len(p) == 2 else p[0] * 3600 + p[1] * 60 + p[2] if len(p) == 3 else None


def _nh(s: str) -> str:
    return re.sub(r'[^\w]+', ' ', str(s or '').lower().replace('ё', 'е')).strip()


def chapter_secs(chapters_text: str, headings: list, total_ms) -> dict:
    """«0:00 Заголовок\\n2:18 Другой…» (meta.chapters_text у записи) → {номер главы сценария: секунд}."""
    marks = []
    for line in str(chapters_text or '').splitlines():
        m = re.match(r'\s*(\d{1,2}:\d{2}(?::\d{2})?)\s+(.+)$', line)
        if m and _hhmmss(m.group(1)) is not None:
            marks.append((_hhmmss(m.group(1)), _nh(m.group(2))))
    if not marks:
        return {}
    total = int((total_ms or 0) / 1000) or (marks[-1][0] + 60)
    heads = [_nh(h) for h in headings]
    out = {}
    for k, (t, h) in enumerate(marks):
        end = marks[k + 1][0] if k + 1 < len(marks) else total
        j = heads.index(h) if h in heads else -1
        if j < 0:   # заголовок главы в описании чуть другой — по первым словам
            j = next((i for i, x in enumerate(heads) if x and (x.startswith(h[:18]) or h.startswith(x[:18]))), -1)
        if j >= 0 and j not in out:
            out[j] = max(0, end - t)
    return out


# --- паспорт ---
def _story_nums(sids) -> set:
    out = set()
    for s in sids or []:
        m = re.match(r'S(\d+)-', str(s or ''))
        if m:
            out.add(int(m.group(1)))
    return out


def _clean(s: str, n: int) -> str:
    return re.sub(r'\s+', ' ', MARK_RE.sub('', str(s or ''))).strip()[:n]


def build(script: dict, rec: dict | None, script_row: dict) -> dict:
    """Паспорт выпуска из сценария (k_episodes.script) и записи (k_episodes.meta: главы, обложка, длина). Чистая функция."""
    script = script if isinstance(script, dict) else {}
    segs = [s for s in (script.get('segments') or []) if isinstance(s, dict)]
    chapters = [c for c in (script.get('chapters') or []) if isinstance(c, dict)]
    sources = script.get('sources') if isinstance(script.get('sources'), dict) else {}
    ins_by_m = {str(i.get('marker')): i for i in (script.get('inserts') or []) if isinstance(i, dict)}
    claims = [c for c in (script.get('claims') or []) if isinstance(c, dict) and c.get('text')]
    mem = script.get('memory') if isinstance(script.get('memory'), dict) else {}
    mem_st = {int(x.get('n')): x for x in (mem.get('stories') or []) if isinstance(x, dict) and str(x.get('n', '')).isdigit()}
    meta = (rec or {}).get('meta') or {}
    # 1. сюжеты: заголовок, текст, вставки и номера сюжетов отбора (S3-1 → 3)
    raw = []
    for i, s in enumerate(segs):
        text = str(s.get('text') or '')
        marks = re.findall(r'\[(\d+)\]', text)
        ins = [ins_by_m[m] for m in marks if m in ins_by_m]
        head = str(s.get('heading') or (chapters[i].get('heading') if i < len(chapters) else '') or '').strip()
        raw.append({'i': i, 'head': head, 'text': text, 'op': [str(x) for x in (s.get('opinion') or []) if x],
                    'ins': ins, 'nums': _story_nums([x.get('source') for x in ins]), 'rubric': str(s.get('rubric') or '')})
    # 2. факты сценария → сюжет: по номерам сюжетов источников, иначе по словам
    seg_claims = {r['i']: [] for r in raw}
    for c in claims:
        cn = _story_nums(c.get('sources'))
        hit = [r['i'] for r in raw if cn & r['nums']]
        if not hit:
            ct = set(toks(c.get('text')))
            best = max(raw, key=lambda r: len(ct & set(toks(r['head'] + ' ' + r['text']))), default=None)
            hit = [best['i']] if best and len(ct & set(toks(best['head'] + ' ' + best['text']))) >= 3 else []
        if hit:
            seg_claims[hit[0]].append(c)
    # 3. ключевые основы: частота в сюжете × редкость среди сюжетов выпуска (заголовок и имена весят больше)
    docs = {}
    for r in raw:
        nm = names(r['text'] + '\n' + '\n'.join(r['op']))
        # имена из вставок: плашка с именем (lower), кто сказал цитату (quote), человек, место, канал; подпись цифры — не имя
        lab = [str(x.get(k) or '') for x in r['ins'] for k in ('label', 'person', 'place', 'channel')
               if x.get(k) and (k != 'label' or x.get('kind') in ('lower', 'quote'))]
        tf = Counter(toks(r['text'])) + Counter(toks(' '.join(r['op'])))
        for _ in range(3):
            tf.update(toks(r['head']))
        for _ in range(2):
            tf.update(toks(' '.join(nm + lab)))
        r['names'] = nm
        r['labels'] = lab
        docs[r['i']] = tf
    outlet_st = set(OUTLET_ST)
    for sm in sources.values():
        if isinstance(sm, dict):
            outlet_st |= set(toks(sm.get('source_name') or ''))
    n_docs = max(1, len(docs))
    df = Counter(w for tf in docs.values() for w in set(tf))
    stories, rank = [], 0
    cover = meta.get('pub', {}).get('cover') if isinstance(meta.get('pub'), dict) and isinstance(meta['pub'].get('cover'), dict) else {}
    cv2 = meta.get('cover') if isinstance(meta.get('cover'), dict) else {}
    cover_lines = [str(x) for x in (cv2.get('lines') or cover.get('lines') or []) if str(x or '').strip()][:2]
    secs = chapter_secs(meta.get('chapters_text'), [c.get('heading') for c in chapters] or [r['head'] for r in raw],
                        (meta.get('stats') or {}).get('total_ms') if isinstance(meta.get('stats'), dict) else None)
    # 25.12 (задача 86, fx_skip_story): сюжет, который ведущий не прочитал, зритель не слышал — завтра он снова новый, а не «как мы рассказывали»
    stats = meta.get('stats') if isinstance(meta.get('stats'), dict) else {}
    unread = {int(x['n']) - 1 for x in stats.get('skipped') or [] if isinstance(x, dict) and str(x.get('n', '')).isdigit()}
    for r in raw:
        if r['i'] in unread:
            continue
        tf = docs[r['i']]
        # названия изданий («как писала The Wall Street Journal») — не тема сюжета: в ключи не берём
        score = {w: c * math.log((n_docs + 1) / (df[w] + 0.5)) for w, c in tf.items() if w not in outlet_st}
        keys = [w for w, v in sorted(score.items(), key=lambda kv: -kv[1]) if v > 0][:25]
        is_story = not SKIP_RE.match(r['head'].strip(' .«»')) and r['rubric'] not in ('brief',)
        if is_story:
            rank += 1
        cl = seg_claims.get(r['i']) or []
        body = r['text'] + '\n' + '\n'.join(r['op'])
        nums = []
        for src in [x.get('text') for x in cl] + [' '.join(str(x.get(k) or '') for k in ('number', 'label')) for x in r['ins']
                                                   if x.get('kind') in ('number', 'callout')] + [body]:
            for v in numbers(src):
                if v not in nums:
                    nums.append(v)
        qs = []
        for x in r['ins']:
            q = x.get('quote') if x.get('kind') == 'quote' else x.get('post_text') if x.get('kind') == 'post' else ''
            if q and len(str(q).split()) >= 3:
                qs.append(_clean(q, 200))
        for q in quotes(body):
            if q not in qs:
                qs.append(q)
        src_names, official, urls = [], [], []
        for sid in [x.get('source') for x in r['ins']] + [s for c in cl for s in (c.get('sources') or [])]:
            sm = sources.get(str(sid or '')) or {}
            nm = str(sm.get('source_name') or '').strip()
            u = str(sm.get('url') or '').strip()
            if u.startswith('http') and u not in urls:   # тот же материал снова в выборке (запас 2 ч на стыке окон) — точно повтор
                urls.append(u)
            if nm and nm not in src_names:
                src_names.append(nm)
            if nm and sm.get('source_role') == 'official' and nm not in official:
                official.append(nm)
        promises = [_clean(c.get('text'), 220) for c in cl if PROMISE_RE.search(str(c.get('text') or ''))][:3]
        nm_all = []
        for n in r['names'] + r['labels']:
            # издания и каналы — не участники сюжета («Медуза», «Агентство», The Wall Street Journal): по ним темы не сравниваем
            if n and n not in nm_all and not (set(toks(n)) & outlet_st):
                nm_all.append(n)
        memo = [mem_st[k] for k in sorted(r['nums']) if k in mem_st]
        stories.append({
            'n': r['i'] + 1, 'title': _clean(r['head'], 120), 'rank': rank if is_story else 0, 'opening': is_story and rank == 1,
            'sec': secs.get(r['i']), 'rubric': r['rubric'] or (memo[0].get('rubric') if memo and memo[0].get('rubric') else ''),
            'memo': memo[0].get('cls') if memo else '', 'keys': keys, 'names': nm_all[:20], 'numbers': nums[:20], 'quotes': qs[:6],
            'sources': src_names[:8], 'official': official[:4], 'urls': urls[:12], 'stories': sorted(r['nums']),
            'claims': [_clean(c.get('text'), 200) for c in cl[:4]], 'promises': promises,
        })
    # 4. обложка: строка → сюжет с самым большим совпадением слов
    cover_out = {'lines': cover_lines}
    for k, line in enumerate(cover_lines):
        lt = set(toks(line))
        best, bs = None, 0
        for st in stories:
            if not st['rank']:
                continue
            s = len(lt & (set(st['keys']) | set(toks(st['title'])) | set(toks(' '.join(st['names'])))))
            if s > bs:
                best, bs = st, s
        if best:
            best['cover' if k == 0 else 'cover2'] = True
            cover_out['story' if k == 0 else 'story2'] = best['n']
    tpl = (cv2.get('template') or meta.get('cover_template') or 'two_photos') if cover_lines else ''
    cover_out.update({'template': tpl, 'color': cv2.get('color') or cv2.get('accent') or ''})
    ts = script_row.get('created_at')
    return {
        'v': VERSION, 'script': script_row.get('id'), 'episode': (rec or {}).get('id') or '', 'direction': script_row.get('direction_id') or '',
        'date': (ts.astimezone(ZoneInfo('Europe/Sofia')).date().isoformat() if isinstance(ts, dt.datetime) else str(ts or '')[:10]),
        'script_at': ts.isoformat() if isinstance(ts, dt.datetime) else str(ts or ''),
        'title': _clean(script.get('yt_title') or script.get('title'), 160), 'cover': cover_out,
        'duration_s': int(((meta.get('stats') or {}).get('total_ms') or 0) / 1000) if isinstance(meta.get('stats'), dict) else None,
        'memory_on': bool(mem), 'stories': stories,
    }


def _hash(*parts) -> str:
    return hashlib.sha1(json.dumps(parts, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()[:16]


def run_once() -> dict:
    """Построить или обновить паспорта выпусков за 2 недели. Один паспорт на сценарий: из записей берётся вышедшая."""
    if not (db.table_exists('k_episodes') and db.table_exists('studio_passports')):
        return {'skipped': 'нет таблиц'}
    rows = db.q("""SELECT r.id, r.direction_id, r.status, r.created_at, r.updated_at,
            r.meta - 'pub' - 'insert_log' - 'credits' - 'threads_chain' - 'social' AS meta, r.meta->'pub'->'cover' AS pub_cover,
            s.id AS script_id, s.created_at AS script_at, s.updated_at AS script_upd
        FROM k_episodes r JOIN k_episodes s ON s.id = r.meta->>'script_id'
        WHERE r.mode NOT IN ('sources', 'topic') AND r.created_at > now() - make_interval(days => %s)
        ORDER BY r.created_at""", (KEEP_DAYS,))
    by_script = {}
    for r in rows:
        by_script.setdefault(r['script_id'], []).append(r)
    have = {p['script_id']: p for p in db.q('SELECT script_id, status, data->>\'src\' AS src FROM studio_passports')}
    done = {'built': 0, 'same': 0, 'dropped': 0}
    for sid, recs in by_script.items():
        aired = [r for r in recs if r['status'] in AIRED]
        best = (sorted(aired, key=lambda r: (r['status'] != 'published', -r['created_at'].timestamp()))[0] if aired else
                sorted(recs, key=lambda r: -r['created_at'].timestamp())[0])
        status = 'aired' if best['status'] in AIRED else 'dead' if all(r['status'] in DEAD for r in recs) else 'pending'
        meta = dict(best.get('meta') or {})
        if best.get('pub_cover'):
            meta['pub'] = {'cover': best['pub_cover']}
        src = _hash(best['id'], best['status'], meta.get('chapters_text'), meta.get('cover'), best.get('pub_cover'),
                    (meta.get('stats') or {}).get('total_ms') if isinstance(meta.get('stats'), dict) else None, str(best['script_upd']), VERSION)
        old = have.get(sid)
        if old and old['src'] == src and old['status'] == status:
            done['same'] += 1
            continue
        if status != 'aired' and not old:
            continue
        srow = db.q1('SELECT id, direction_id, created_at, script FROM k_episodes WHERE id = %s', (sid,))
        if not srow or not isinstance(srow.get('script'), dict):
            continue
        try:
            data = build(srow['script'], {'id': best['id'], 'meta': meta}, srow)
        except Exception:  # один кривой сценарий не должен останавливать остальные
            log.exception('паспорт %s', sid)
            continue
        data['src'] = src
        data['status'] = status
        aired_at = next((t.get('at') for t in reversed(meta.get('timeline') or []) if isinstance(t, dict) and t.get('s') == 'published'), None) \
            or best['created_at']
        db.x("""INSERT INTO studio_passports (script_id, workspace_id, direction_id, episode_id, status, aired_at, script_at, data)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (script_id) DO UPDATE SET episode_id = EXCLUDED.episode_id, status = EXCLUDED.status, aired_at = EXCLUDED.aired_at,
                  script_at = EXCLUDED.script_at, data = EXCLUDED.data, updated_at = now()""",
             (sid, config.WORKSPACE, srow['direction_id'] or best['direction_id'], best['id'], status, aired_at, srow['created_at'], Jsonb(data)))
        done['built' if status == 'aired' else 'dropped'] += 1
    return done


def loop() -> None:
    time.sleep(90)
    while True:
        try:
            res = run_once()
            if res.get('built') or res.get('dropped'):
                log.info('память выпусков: %s', res)
        except Exception:  # фоновая задача не должна падать навсегда
            log.exception('память выпусков')
        time.sleep(EVERY_SEC)


# --- «Держать тему» (/держи в боте или Студия) ---
def holds(direction_id: str = 'news', ws: str = config.WORKSPACE) -> list:
    if not db.table_exists('studio_memory_holds'):
        return []
    rows = db.q("""SELECT id, direction_id, words, until, created_by, created_at FROM studio_memory_holds
                   WHERE workspace_id = %s AND direction_id = %s AND until > now() ORDER BY created_at DESC""", (ws, direction_id))
    for r in rows:
        r['until'] = r['until'].isoformat()
        r['created_at'] = r['created_at'].isoformat()
    return rows


def add_hold(direction_id: str, words: str, days: int = 3, actor: str = '?', ws: str = config.WORKSPACE) -> dict:
    words = re.sub(r'\s+', ' ', str(words or '')).strip()[:80]
    if len(words) < 3:
        raise ValueError('Напиши, какую тему держать: например «Саров»')
    days = max(1, min(14, int(days or 3)))
    r = db.q1("""INSERT INTO studio_memory_holds (workspace_id, direction_id, words, until, created_by)
                 VALUES (%s, %s, %s, now() + make_interval(days => %s), %s) RETURNING id, until""", (ws, direction_id, words, days, actor))
    db.audit(actor, 'memory_hold', {'direction': direction_id, 'words': words, 'days': days}, ws)
    return {'id': r['id'], 'words': words, 'until': r['until'].isoformat(), 'days': days}


def del_hold(hold_id: int, actor: str = '?', ws: str = config.WORKSPACE) -> dict:
    n = db.x('DELETE FROM studio_memory_holds WHERE workspace_id = %s AND id = %s', (ws, int(hold_id)))
    db.audit(actor, 'memory_release', {'id': int(hold_id)}, ws)
    return {'deleted': n}


# --- показ в Студии и для Claude ---
def _brief(p: dict, full: bool = False) -> dict:
    d = p.get('data') or {}
    st = []
    for s in d.get('stories') or []:
        x = {k: s.get(k) for k in ('n', 'title', 'rank', 'opening', 'cover', 'cover2', 'sec', 'memo', 'rubric')}
        if full:
            x.update({k: s.get(k) for k in ('keys', 'names', 'numbers', 'quotes', 'sources', 'promises', 'urls', 'claims')})
        else:
            x.update({'keys': (s.get('keys') or [])[:8], 'numbers': (s.get('numbers') or [])[:6], 'names': (s.get('names') or [])[:6]})
        st.append(x)
    return {'script_id': p['script_id'], 'episode_id': p.get('episode_id'), 'status': p.get('status'), 'date': d.get('date'),
            'aired_at': p['aired_at'].isoformat() if p.get('aired_at') else None, 'title': d.get('title'),
            'cover': d.get('cover'), 'duration_s': d.get('duration_s'), 'memory_on': d.get('memory_on'), 'stories': st}


def passports(direction_id: str = 'news', limit: int = 5, full: bool = False) -> list:
    if not db.table_exists('studio_passports'):
        return []
    rows = db.q("""SELECT script_id, episode_id, status, aired_at, data FROM studio_passports
                   WHERE direction_id = %s ORDER BY aired_at DESC NULLS LAST LIMIT %s""", (direction_id, max(1, min(20, int(limit)))))
    return [_brief(r, full) for r in rows]


def for_episode(r: dict, script: dict | None) -> dict | None:
    """Карточка выпуска: у сценария — что решила память при отборе (script.memory), у записи — её паспорт."""
    out = {}
    sc = script if isinstance(script, dict) else {}
    if isinstance(sc.get('memory'), dict):
        out['decision'] = sc['memory']
    sid = (r.get('meta') or {}).get('script_id') or (r['id'] if r.get('mode') in ('sources', 'topic') else None)
    if sid and db.table_exists('studio_passports'):
        p = db.q1('SELECT script_id, episode_id, status, aired_at, data FROM studio_passports WHERE script_id = %s', (sid,))
        if p:
            out['passport'] = _brief(p, full=False)
    return out or None
