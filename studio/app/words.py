"""Слова и упаковка (11.12, «Аналитик», шаг 9; задание — docs/АНАЛИТИК/09_ТРИГГЕР_СЛОВА.md). Переключатель направления
«Слова и упаковка» (fx_words), вкл. у новостей. Выключено — разметки нет, в месячном пакете нет раздела.

1. Разметка (код, раз в час, выпуски за 70 дней) → meta.words у выпуска. Три места:
   - заголовок YouTube (meta.pub.youtube.title, запасной — заголовок сценария);
   - текст обложки (meta.cover.lines + цитата — то, что нарисовано);
   - начало выпуска: слова расшифровки (edl.words) до конца «крючка» — точки 3 кривой, 3 % ролика (у 30-минутного ≈ 54 с).
   Признаки: имя (Трамп, Путин, Зеленский…), цифра, вопрос, эмоция (грусть / страх / гнев / нейтрально), «что это значит /
   почему / что будет», срочность, цитата, длина, негативных слов (Robertson 2023: каждое негативное слово +2,3 % к кликам);
   у обложки — слов, цифра; у начала — главная новость (совпадает с сюжетом №1 паспорта), цифра, вопрос.
   Эмоцию раз в сутки размечает Claude Haiku через шлюз n8n К10 пачками (доли цента в месяц); кэш по тексту — studio_words_emo.
   Пока Haiku не ответил (или нет денег на балансе) — эмоция по словарю, с пометкой «словарь».
2. Анализ (месячный пакет, раздел words):
   - заголовок и обложка — CTR первой недели (клики ÷ показы, отчёт reach); первые секунды — доля зрителей на точках 2–3 кривой;
     описание не анализируем (почти не влияет);
   - сглаженный CTR группы = (клики группы + K × CTR канала за 60 дней) / (показы группы + K), K = 2000: группа из 3 выпусков почти
     не отходит от общего уровня, из 15 — насколько заслужила;
   - порог честности: «работает» / «вредит» — только если в группе ≥ 5 выпусков, отличие ≥ 15 % (CTR и остаток; доля на точках 2–3 —
     ≥ 5 %: там разброс меньше) и в прошлом месяце в ту же сторону (≥ 5 выпусков, хотя бы половина порога). Иначе — «пока непонятно»
     с причиной;
   - тема отдельно от упаковки: «ожидаемые просмотры» выпуска — медиана YouTube на 7-й день у похожих (та же сила новостного дня —
     терцили материалов фона дня — и тот же класс сюжетов «новое / развитие / повтор»; похожих < 3 — по одному признаку, потом все).
     Остаток = просмотры ÷ ожидаемые; группы слов сравниваются и по нему;
   - гипотезы из чужих выбросов (шаг 8): какие признаки заголовка чаще у роликов «3× медианы канала», чем у всех роликов тех же
     каналов за 60 дней. Это гипотезы для опытов, не доказательства: кнопка «В журнал» создаёт эксперимент «по меткам»
     (metric_key ctr_w1, переключатель words:<признак>) — метки «вариант / база» код ставит сам по заголовкам выпусков;
   - A/B-тесты YouTube (итог из формы шага 3) — отдельной таблицей: лучший способ отделить упаковку от темы.
Числа считает код; автоотчёт пишет про слова только по вердикту кода.
"""
import datetime as dt
import hashlib
import json
import logging
import re
import statistics
import threading
import time
from zoneinfo import ZoneInfo

import httpx

from . import config, db

log = logging.getLogger('studio.words')
TZ = ZoneInfo('Europe/Sofia')
VERSION = 1
CFG = {'model': 'claude-haiku-5-5', 'batch': 120, 'calls_per_day': 4, 'emo_hour': 4, 'label_days': 70,
       'k': 2000, 'ch_days': 60, 'min_n': 5, 'ctr_x': 0.15, 'res_x': 0.15, 'hook_x': 0.05, 'hook_share': 0.03, 'open_min_s': 30,
       'comp_days': 60, 'hyp_lift': 1.3, 'hyp_min_out': 5, 'hyp_min_share': 0.25}
EMOS = {'sad': 'грусть', 'fear': 'страх', 'anger': 'гнев', 'neutral': 'нейтрально'}
WEBHOOK = '/webhook/studio-analyst'
SCHEMA = """
CREATE TABLE IF NOT EXISTS studio_words_emo (
  workspace_id TEXT NOT NULL DEFAULT 'main', h TEXT NOT NULL, text TEXT NOT NULL DEFAULT '', emo TEXT NOT NULL, src TEXT NOT NULL DEFAULT 'haiku',
  at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY (workspace_id, h));
"""
_READY = False
_RUN = threading.Lock()

# ---------- словари ----------
# люди: каноническое имя → основа (нижний регистр, ё → е); основа ищется в начале слова
PERSONS = {
    'Трамп': r'трамп', 'Путин': r'путин', 'Зеленский': r'зеленск', 'Байден': r'байден', 'Вэнс': r'в[эе]нс', 'Рубио': r'рубио',
    'Уиткофф': r'уиткоф', 'Келлог': r'келлог', 'Сырский': r'сырск', 'Буданов': r'буданов', 'Залужный': r'залужн', 'Ермак': r'ермак',
    'Умеров': r'умеров', 'Свириденко': r'свириденк', 'Шмыгаль': r'шмыгал', 'Кличко': r'кличк', 'Лукашенко': r'лукашенк',
    'Макрон': r'макрон', 'Мерц': r'мерц', 'Стармер': r'стармер', 'Орбан': r'орбан', 'Фицо': r'фицо', 'Туск': r'туск', 'Навроцкий': r'навроцк',
    'Эрдоган': r'эрдоган', 'Нетаньяху': r'нетаньяху', 'Си Цзиньпин': r'цзиньпин', 'Ким Чен Ын': r'ким чен', 'Хаменеи': r'хаменеи',
    'Кадыров': r'кадыров', 'Шойгу': r'шойгу', 'Лавров': r'лавров', 'Песков': r'песков', 'Медведев': r'медведев', 'Герасимов': r'герасимов',
    'Белоусов': r'белоусов', 'Набиуллина': r'набиуллин', 'Пригожин': r'пригожин', 'Навальный': r'навальн', 'Маск': r'маск(?:а|у|ом|е)?\b|илон',
    'Патель': r'патель|пателя', 'Пашинян': r'пашинян', 'Алиев': r'алиев', 'Мадуро': r'мадуро', 'Рютте': r'рютте', 'Урсула фон дер Ляйен': r'ляйен',
    'Келлогг': r'келлогг',
}
PERSON_RE = {k: re.compile(r'(?<![а-яa-z])(?:' + v + ')') for k, v in PERSONS.items()}
# эмоции — запасной словарь (основы); главный разметчик — Claude Haiku
EMO_LEX = {
    'sad': ('погиб', 'гибел', 'смерт', 'умер', 'скончал', 'трагед', 'горе', 'траур', 'оплак', 'слез', 'сирот', 'похорон', 'потерял',
            'утрат', 'беда', 'отчаян', 'безнадеж', 'руин', 'опустел', 'прощан', 'жертв'),
    'fear': ('угроз', 'опасн', 'страх', 'боят', 'боит', 'паник', 'ядерн', 'катастроф', 'тревог', 'эскалац', 'ужас', 'кошмар', 'апокалип',
             'эвакуац', 'вторжен', 'угрож', 'мировая войн', 'третья мир', 'готовьтес', 'надвига', 'грозит', 'на грани'),
    'anger': ('возмущ', 'ярост', 'гнев', 'позор', 'предател', 'наглост', 'ненавист', 'бешен', 'взбес', 'скандал', 'униж', 'оскорб',
              'ложь', 'лжет', 'врет', 'вран', 'обман', 'цинич', 'издевател', 'плевок', 'хамств', 'подлост', 'наглец', 'возмутит'),
}
NEG_LEX = ('погиб', 'гибел', 'смерт', 'убит', 'убийств', 'ранен', 'удар', 'взрыв', 'атак', 'обстрел', 'разгром', 'провал', 'поражен', 'кризис',
           'крах', 'обвал', 'теракт', 'захват', 'потер', 'уничтож', 'разруш', 'катастроф', 'угроз', 'опасн', 'паник', 'позор', 'предател',
           'скандал', 'обман', 'ложь', 'трагед', 'жертв', 'арест', 'обвин', 'сбит', 'пожар', 'горит', 'горел', 'ужас', 'кошмар', 'беда',
           'отказ', 'отказал', 'неудач', 'сорвал', 'срыв', 'тупик', 'ультиматум', 'санкци')
EXPLAIN_RE = re.compile(r'что (?:это |же |теперь |всё это )?(?:значит|означает)|что (?:будет|дальше|стоит за|скрыва)|почему|зачем|чем (?:грозит|обернется|закончится)|'
                        r'к чему (?:это|приведет)|как так|в чем (?:смысл|причина)|разбор|объясня', re.I)
URGENT_RE = re.compile(r'срочн|только что|экстренн|прямо сейчас|молни[яи]|внезапн|в эти минуты|уже сейчас|час назад|началось|breaking|'
                       r'последние новости|сию минуту|прямо сегодня', re.I)
NUMWORD_RE = re.compile(r'(?<![а-я])(тысяч|миллион|миллиард|млн|млрд|процент|сотн|десятк|дважды|трижды|вдвое|втрое|полмиллион)', re.I)
QUOTE_RE = re.compile(r'[«“"]([^«»“”"]{3,200})[»”"]')
SPEAKER_RE = re.compile(r'^\s*([A-ZА-ЯЁІЇЄҐ][\w\-’\'. ]{1,40}?)\s*:\s+\S')

# место → (подпись места, признаки)
PLACES = {'t': 'Заголовок', 'c': 'Обложка', 'o': 'Начало (первые ≈54 с)'}


def _norm(s) -> str:
    return ' '.join(str(s or '').replace('ё', 'е').replace('Ё', 'Е').split())


def thash(text: str) -> str:
    return hashlib.sha1(_norm(text).lower().encode()).hexdigest()[:20]


def ensure() -> None:
    global _READY
    if not _READY:
        if not db.table_exists('studio_words_emo'):
            db.x(SCHEMA)
        _READY = True


def cfg(ws: str = config.WORKSPACE) -> dict:
    c = db.get_setting('words:cfg', None, ws)
    return {**CFG, **(c if isinstance(c, dict) else {})}


def flag_on(did: str, ws: str = config.WORKSPACE) -> bool:
    try:
        r = db.q1('SELECT fx_words FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, did or 'news')) or {}
    except Exception:   # noqa — старая база без колонки
        return False
    return str(r.get('fx_words') or 'FALSE').upper() == 'TRUE'


def _dirs_on(ws: str) -> list:
    try:
        return [r['id'] for r in db.q("SELECT id FROM studio_directions WHERE workspace_id = %s AND upper(coalesce(fx_words, 'FALSE')) = 'TRUE'", (ws,))]
    except Exception:   # noqa
        return []


# ---------- разметка текста (код) ----------
def persons(text: str) -> list:
    t = _norm(text).lower()
    return [k for k, rx in PERSON_RE.items() if rx.search(t)]


def has_number(text: str) -> bool:
    from . import memory
    t = _norm(text)
    return bool(memory.numbers(t)) or bool(NUMWORD_RE.search(t.lower()))


def has_quote(text: str) -> bool:
    t = _norm(text)
    for q in QUOTE_RE.findall(t):
        if len(q.split()) >= 2:   # «Coca-Cola» — название, не цитата; «Зеленский неблагодарен» — цитата
            return True
    for part in re.split(r'(?<=[.!?])\s+', t):   # «Рубио: Зеленский неблагодарен» — в любом предложении заголовка
        m = SPEAKER_RE.match(part)
        if m and len(m.group(1).split()) <= 2 and persons(m.group(1)):   # «Мерц и Макрон в Киеве: …» — не цитата
            return True
    return False


def emo_lex(text: str) -> str:
    t = _norm(text).lower()
    hits = {k: sum(1 for w in ws if w in t) for k, ws in EMO_LEX.items()}
    best = max(hits, key=lambda k: (hits[k], ('anger', 'fear', 'sad').index(k) * -1))
    return best if hits[best] else 'neutral'


def neg_count(text: str) -> int:
    t = _norm(text).lower()
    n = 0
    for w in re.findall(r'[а-яa-z]+', t):
        if any(w.startswith(s) for s in NEG_LEX):
            n += 1
    return n


def label_text(text: str, emo: str | None = None, emo_src: str = '') -> dict:
    """Признаки одного текста (заголовок, обложка или начало). emo — из кэша Haiku; нет — словарь."""
    t = _norm(text)
    if not t:
        return {}
    who = persons(t)
    e, src = (emo, emo_src or 'haiku') if emo in EMOS else (emo_lex(t), 'словарь')
    return {'name': bool(who), 'who': who[:4], 'num': has_number(t), 'q': '?' in t, 'emo': e, 'emo_src': src,
            'explain': bool(EXPLAIN_RE.search(t.lower())), 'urgent': bool(URGENT_RE.search(t.lower())), 'quote': has_quote(t),
            'len': len(t), 'words': len(t.split()), 'neg': neg_count(t)}


def _emo_cache(texts: list, ws: str) -> dict:
    hs = [thash(t) for t in texts if _norm(t)]
    if not hs or not db.table_exists('studio_words_emo'):
        return {}
    return {r['h']: r['emo'] for r in db.q('SELECT h, emo FROM studio_words_emo WHERE workspace_id = %s AND h = ANY(%s)', (ws, hs))}


# ---------- тексты выпуска ----------
def _f(v):
    try:
        return float(v) if v is not None and str(v).strip() != '' else None
    except (TypeError, ValueError):
        return None


def texts_of(row: dict, ws: str = config.WORKSPACE) -> dict:
    """{title, cover, open, open_s, lead} — что зритель видит и слышит первым."""
    from . import retplus, stats
    meta = row.get('meta') if isinstance(row.get('meta'), dict) else {}
    pub = meta.get('pub') if isinstance(meta.get('pub'), dict) else {}
    title = ((pub.get('youtube') or {}).get('title') if isinstance(pub.get('youtube'), dict) else '') or ''
    if not title:
        title = stats._title(row) if row.get('id') else ''
        if title == row.get('id'):
            title = ''
    cv = meta.get('cover') if isinstance(meta.get('cover'), dict) else {}
    lines = [str(x) for x in (cv.get('lines') or []) if str(x or '').strip()]
    if not lines:   # обложку ещё не нарисовали — строки из текстов публикации
        pc = pub.get('cover') if isinstance(pub.get('cover'), dict) else {}
        lines = [str(x) for x in (pc.get('lines') or []) if str(x or '').strip()]
        quote = str(pc.get('quote') or '')
    else:
        quote = str(cv.get('quote') or '')
    cover = ' '.join(lines + ([f'«{quote}»'] if quote.strip() else []))
    st = meta.get('stats') if isinstance(meta.get('stats'), dict) else {}
    dur = (_f(st.get('total_ms')) or 0) / 1000.0
    c = CFG
    end = max(float(c['open_min_s']), dur * float(c['hook_share'])) if dur else 54.0
    edl = row.get('edl') if isinstance(row.get('edl'), dict) else {}
    words = [w for a, b, w in retplus._words(edl) if a < end]
    lead = ''
    sid = meta.get('script_id')
    if sid and db.table_exists('studio_passports'):
        p = db.q1('SELECT data FROM studio_passports WHERE script_id = %s', (sid,))
        sts = [s for s in ((p or {}).get('data') or {}).get('stories') or [] if isinstance(s, dict)]
        ld = next((s for s in sts if s.get('rank') == 1), None) or next((s for s in sts if s.get('opening')), None)
        lead = str((ld or {}).get('title') or '')
    return {'title': _norm(title), 'cover': _norm(cover), 'open': _norm(' '.join(words))[:1200], 'open_s': int(round(end)), 'lead': _norm(lead)}


def _tok(s: str) -> set:
    return {w[:5] for w in re.findall(r'[а-яa-z0-9]{4,}', _norm(s).lower())}


def label_episode(row: dict, ws: str = config.WORKSPACE) -> dict:
    """meta.words: признаки заголовка (t), обложки (c), начала (o)."""
    tx = texts_of(row, ws)
    cache = _emo_cache([tx['title'], tx['cover'], tx['open'][:400]], ws)
    em = lambda s: cache.get(thash(s))   # noqa: E731
    out = {'v': VERSION, 'texts': {k: tx[k] for k in ('title', 'cover')} | {'open': tx['open'][:300], 'open_s': tx['open_s']}}
    if tx['title']:
        out['t'] = label_text(tx['title'], em(tx['title']))
    if tx['cover']:
        out['c'] = label_text(tx['cover'], em(tx['cover']))
    if tx['open']:
        o = label_text(tx['open'][:400], em(tx['open'][:400]))
        o['main'] = bool(tx['lead']) and len(_tok(tx['lead']) & _tok(tx['open'])) >= 2
        o['q'] = '?' in tx['open']
        o['num'] = has_number(tx['open'])
        o['who'] = persons(tx['open'])[:4]
        o['name'] = bool(o['who'])
        out['o'] = o
    return out


def _brief(w: dict) -> dict:
    """Метки словами для экрана (у выпуска в «YouTube подробно»)."""
    out = []
    for p in ('t', 'c', 'o'):
        x = w.get(p) or {}
        if not x:
            continue
        bits = []
        if x.get('who'):
            bits.append('имя: ' + ', '.join(x['who']))
        if p == 'o' and x.get('main'):
            bits.append('главная новость')
        for k, lab in (('num', 'цифра'), ('q', 'вопрос'), ('explain', 'объясняет'), ('urgent', 'срочность'), ('quote', 'цитата')):
            if x.get(k) and not (p == 'o' and k in ('explain', 'quote')):
                bits.append(lab)
        if x.get('emo'):
            bits.append(EMOS.get(x['emo'], x['emo']) + (' (словарь)' if x.get('emo_src') == 'словарь' else ''))
        if p == 't':
            bits.append(f'{x.get("len")} знаков')
            if x.get('neg'):
                bits.append(f'негативных слов: {x["neg"]}')
        if p == 'c':
            bits.append(f'слов: {x.get("words")}')
        out.append({'place': PLACES[p], 'bits': bits})
    return {'labels': out, 'texts': w.get('texts') or {}, 'at': w.get('at')}


def for_episode(eid: str, ws: str = config.WORKSPACE) -> dict | None:
    r = db.q1('SELECT id, direction_id, meta FROM k_episodes WHERE id = %s', (eid,)) if db.table_exists('k_episodes') else None
    if not r or not flag_on(r.get('direction_id') or 'news', ws):
        return None
    w = (r.get('meta') or {}).get('words')
    return _brief(w) if isinstance(w, dict) and w.get('v') else None


def flat(w: dict) -> dict:
    """Метки одной строкой для пакета и CSV: w_t_*, w_c_*, w_o_*."""
    o = {}
    if not isinstance(w, dict):
        return o
    for p, keys in (('t', ('name', 'num', 'q', 'emo', 'explain', 'urgent', 'quote', 'len', 'words', 'neg')), ('c', ('name', 'num', 'q', 'emo', 'quote', 'words')),
                    ('o', ('main', 'name', 'num', 'q', 'emo'))):
        x = w.get(p) or {}
        if not x:
            continue
        for k in keys:
            if x.get(k) is not None:
                o[f'w_{p}_{k}'] = x[k]
        if x.get('who'):
            o[f'w_{p}_who'] = list(x['who'])
    return o


# ---------- разметка выпусков (раз в час) ----------
def _recent(ws: str, days: int) -> list:
    if not db.table_exists('k_episodes'):
        return []
    dirs = _dirs_on(ws)
    if not dirs:
        return []
    return db.q("""SELECT id, direction_id, meta, edl, script FROM k_episodes WHERE coalesce(direction_id, 'news') = ANY(%s) AND coalesce(mode, '') NOT IN ('sources', 'topic')
                   AND status IN ('published', 'partial', 'publishing', 'publish_requested', 'preview_ready') AND created_at > now() - %s::interval""",
                (dirs, f'{int(days)} days'))


def label_all(ws: str = config.WORKSPACE, force: bool = False) -> dict:
    """Пересчитать метки выпусков за label_days; пишет только изменившиеся."""
    ensure()
    c = cfg(ws)
    n, changed = 0, 0
    for r in _recent(ws, int(c['label_days'])):
        n += 1
        try:
            w = label_episode(r, ws)
        except Exception as e:   # noqa — один выпуск не мешает остальным
            log.warning('слова %s: %s', r['id'], e)
            continue
        old = (r.get('meta') or {}).get('words')
        oc = {k: v for k, v in (old or {}).items() if k != 'at'} if isinstance(old, dict) else None
        if force or oc != json.loads(json.dumps(w)):
            w['at'] = dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')
            db.x("UPDATE k_episodes SET meta = COALESCE(meta, '{}'::jsonb) || jsonb_build_object('words', %s::jsonb) WHERE id = %s", (db.Jsonb(w), r['id']))
            changed += 1
    marks = auto_marks(ws)
    db.set_setting('words:label_run', {'at': dt.datetime.now(dt.timezone.utc).isoformat(), 'episodes': n, 'changed': changed, 'marks': marks}, ws)
    return {'episodes': n, 'changed': changed, 'marks': marks}


# ---------- эмоция: Claude Haiku через К10, раз в сутки ----------
EMO_TOOL = {'name': 'emotions', 'description': 'Эмоция каждого текста.', 'input_schema': {
    'type': 'object', 'properties': {'items': {'type': 'array', 'items': {'type': 'object', 'properties': {
        'n': {'type': 'integer'}, 'emo': {'type': 'string', 'enum': list(EMOS)}}, 'required': ['n', 'emo']}}}, 'required': ['items']}}
EMO_SYSTEM = """Ты размечаешь эмоцию коротких текстов русскоязычного новостного YouTube-канала о войне в Украине, России и мировой политике:
заголовки роликов, надписи на обложках и первые секунды речи ведущего. Для каждого текста (номер n) выбери одну эмоцию, которую текст вызывает у читателя:
- sad — грусть: гибель, потери, горе, утрата, разрушенные судьбы;
- fear — страх: угроза, опасность, неизвестность, «что будет», эскалация, ядерное оружие;
- anger — гнев: возмущение, обвинение, «позор», предательство, ложь, наглость;
- neutral — нейтрально: сообщение факта без эмоционального нажима.
Сам по себе удар или атака — не обязательно страх: смотри, на что давит текст. Отвечай только инструментом emotions, по одному пункту на каждый n."""


def _n8n_base() -> str:
    return config.N8N_API_URL.rsplit('/api/', 1)[0]


def _haiku(model: str, texts: list) -> list:
    user = 'Тексты:\n' + '\n'.join(f'{i}. {t}' for i, t in enumerate(texts, 1))
    body = {'episode_id': 'words-emotion', 'purpose': 'words_emotion',
            'body': {'model': model, 'max_tokens': 4000, 'system': EMO_SYSTEM, 'messages': [{'role': 'user', 'content': user}],
                     'tools': [EMO_TOOL], 'tool_choice': {'type': 'auto'}}}
    r = httpx.post(_n8n_base() + WEBHOOK, headers={'X-Worker-Key': config.WORKER_KEY}, json=body, timeout=300)
    if r.status_code != 200:
        raise RuntimeError(f'n8n К10 ответил {r.status_code}')
    j = r.json()
    j = (j[0] if j else {}) if isinstance(j, list) else j
    if j.get('error'):
        e = j['error']
        raise RuntimeError('Claude: ' + str(e.get('message') if isinstance(e, dict) else e)[:300])
    blk = next((b for b in j.get('content') or [] if isinstance(b, dict) and b.get('type') == 'tool_use' and b.get('name') == 'emotions'), None)
    if blk and isinstance((blk.get('input') or {}).get('items'), list):
        return blk['input']['items']
    txt = '\n'.join(b.get('text') or '' for b in j.get('content') or [] if isinstance(b, dict) and b.get('type') == 'text')
    m = re.search(r'\{[\s\S]*\}', txt)
    if m:
        try:
            x = json.loads(m.group(0))
            if isinstance(x.get('items'), list):
                return x['items']
        except ValueError:
            pass
    raise RuntimeError('Claude не вернул разметку')


def pending_texts(ws: str = config.WORKSPACE, limit: int = 2000) -> list:
    """Тексты без эмоции от Haiku: свои заголовки, обложки, начала (70 дней) и заголовки чужих роликов (60 дней)."""
    ensure()
    c = cfg(ws)
    seen, out = set(), []

    def add(t):
        t = _norm(t)
        if len(t) < 6:
            return
        h = thash(t)
        if h not in seen:
            seen.add(h)
            out.append((h, t[:400]))
    for r in _recent(ws, int(c['label_days'])):
        tx = texts_of(r, ws)
        for k in ('title', 'cover'):
            add(tx[k])
        add(tx['open'][:400])
    if db.table_exists('studio_comp_videos') and db.table_exists('studio_competitors'):
        dirs = _dirs_on(ws)
        for v in db.q("""SELECT v.title FROM studio_comp_videos v JOIN studio_competitors c ON c.workspace_id = v.workspace_id AND c.channel_id = v.channel_id
                         WHERE v.workspace_id = %s AND c.direction_id = ANY(%s) AND v.kind = 'long' AND v.published_at > now() - %s::interval""",
                      (ws, dirs, f'{int(c["comp_days"])} days')):
            add(v['title'])
    if not out:
        return []
    have = {r['h'] for r in db.q('SELECT h FROM studio_words_emo WHERE workspace_id = %s AND h = ANY(%s)', (ws, [h for h, _ in out]))}
    return [x for x in out if x[0] not in have][:limit]


def emotions(ws: str = config.WORKSPACE, limit_calls: int | None = None) -> dict:
    """Неразмеченные тексты → эмоция пачками (Claude Haiku). Потом метки выпусков пересчитываются."""
    ensure()
    c = cfg(ws)
    todo = pending_texts(ws)
    done, calls, err = 0, 0, ''
    b = int(c['batch'])
    while todo and calls < int(limit_calls if limit_calls is not None else c['calls_per_day']):
        part, todo = todo[:b], todo[b:]
        calls += 1
        try:
            res = _haiku(c['model'], [t for _, t in part])
        except Exception as e:   # noqa — завтра ещё раз; до тех пор — словарь
            err = str(e)[:300]
            log.warning('эмоции слов: %s', err)
            break
        got = 0
        for a in res:
            try:
                k = int(a.get('n')) - 1
            except (TypeError, ValueError):
                continue
            if 0 <= k < len(part) and a.get('emo') in EMOS:
                db.x("INSERT INTO studio_words_emo (workspace_id, h, text, emo, src, at) VALUES (%s, %s, %s, %s, 'haiku', now()) "
                     "ON CONFLICT (workspace_id, h) DO UPDATE SET emo = EXCLUDED.emo, src = 'haiku', at = now()", (ws, part[k][0], part[k][1][:400], a['emo']))
                got += 1
        done += got
        if not got:
            err = 'Claude ответил без разметки'
            break
    left = len(pending_texts(ws))
    db.set_setting('words:emo_run', {'at': dt.datetime.now(dt.timezone.utc).isoformat(), 'done': done, 'calls': calls, 'left': left, 'err': err}, ws)
    return {'done': done, 'calls': calls, 'left': left, 'err': err}


# ---------- опыты «по меткам»: вариант — у кого признак в заголовке ----------
FEATS = {'t_name': 'имя в заголовке', 't_num': 'цифра в заголовке', 't_q': 'вопрос в заголовке', 't_explain': '«что это значит / почему / что будет»',
         't_urgent': 'срочность в заголовке', 't_quote': 'цитата в заголовке', 't_neg': 'негативные слова в заголовке',
         'c_num': 'цифра на обложке', 'c_name': 'имя на обложке', 'c_q': 'вопрос на обложке',
         'o_main': 'главная новость в первые секунды', 'o_num': 'цифра в первые секунды', 'o_q': 'вопрос в первые секунды'}
FEAT_RE = re.compile(r'words:([tco])_([a-z]+)(?:=([a-z]+))?$')


def feat_has(w: dict, flag: str) -> bool | None:
    """flag «words:t_q» / «words:t_emo=fear» → есть ли признак у выпуска; нет меток — None."""
    m = FEAT_RE.match(str(flag or ''))
    if not m or not isinstance(w, dict) or not w.get(m.group(1)):
        return None
    v = (w.get(m.group(1)) or {}).get(m.group(2))
    if m.group(3):
        return v == m.group(3)
    return bool(v) if not isinstance(v, (int, float)) or isinstance(v, bool) else v > 0


def auto_marks(ws: str = config.WORKSPACE) -> int:
    """Идущие эксперименты «по меткам» с переключателем words:<признак>: код сам ставит «вариант / база» выпускам по признаку.
    Метку, поставленную человеком, не трогает."""
    from . import monthpack
    if not db.table_exists('studio_experiments'):
        return 0
    n = 0
    for x in db.q("SELECT * FROM studio_experiments WHERE workspace_id = %s AND mode = 'marks' AND status = 'running' AND flag LIKE 'words:%%'", (ws,)):
        s = monthpack._date(x.get('started'))
        if not s:
            continue
        end = min([d for d in (monthpack._date(x.get('stopped')), monthpack._date(x.get('ends'))) if d] or [monthpack.today()])
        manual = {r['episode_id'] for r in db.q("SELECT episode_id FROM studio_experiment_marks WHERE experiment_id = %s AND coalesce(created_by, '') <> 'words'", (x['id'],))}
        have = {r['episode_id']: r['arm'] for r in db.q('SELECT episode_id, arm FROM studio_experiment_marks WHERE experiment_id = %s', (x['id'],))}
        for r in db.q("""SELECT id, meta, created_at FROM k_episodes WHERE coalesce(direction_id, 'news') = %s AND coalesce(mode, '') NOT IN ('sources', 'topic')
                         AND status IN ('published', 'partial') AND (created_at AT TIME ZONE 'Europe/Sofia')::date BETWEEN %s AND %s""",
                      (x['direction_id'], s, end)):
            if r['id'] in manual:
                continue
            f = feat_has((r.get('meta') or {}).get('words'), x['flag'])
            if f is None:
                continue
            arm = 'test' if f else 'base'
            if have.get(r['id']) != arm:
                db.x('INSERT INTO studio_experiment_marks (experiment_id, episode_id, arm, created_by) VALUES (%s, %s, %s, %s) '
                     'ON CONFLICT (experiment_id, episode_id) DO UPDATE SET arm = EXCLUDED.arm, created_by = EXCLUDED.created_by, at = now()',
                     (x['id'], r['id'], arm, 'words'))
                n += 1
    return n


def hypothesis_to_experiment(did: str, flag: str, title: str = '', hypothesis: str = '', actor: str = 'owner', ws: str = config.WORKSPACE) -> dict:
    """Гипотеза → эксперимент «по меткам» в журнал (статус «в плане»; начинает Алекс). Метки код ставит сам по заголовкам."""
    from . import monthpack
    m = FEAT_RE.match(str(flag or ''))
    if not m:
        raise ValueError('flag — признак вида words:t_q (вопрос в заголовке), words:t_emo=fear')
    key = f'{m.group(1)}_{m.group(2)}'
    lab = FEATS.get(key) or (f'эмоция «{EMOS.get(m.group(3), m.group(3))}» в {PLACES[m.group(1)].lower()}' if m.group(3) else key)
    return monthpack.exp_save({
        'direction_id': did or 'news', 'code': 'W', 'title': (title or f'Слова: {lab}')[:160],
        'hypothesis': hypothesis or f'У выбросов чужих каналов чаще «{lab}» — проверить у себя (гипотеза, не доказательство).',
        'change': f'Через день: в чётные дни — {lab}, в нечётные — как обычно. Метки «вариант / база» Студия ставит сама по заголовку.',
        'metric_key': 'ctr_w1', 'metric': monthpack.METRICS['ctr_w1'], 'threshold': '+15 % CTR, по 8–10 выпусков в варианте и базе',
        'flag': f'words:{key}' + (f'={m.group(3)}' if m.group(3) else ''), 'mode': 'marks', 'status': 'planned',
        'rollback': 'Отменить эксперимент — заголовки как раньше'}, actor, ws)


# ---------- анализ ----------
def channel_ctr(did: str, end: dt.date, days: int, ws: str = config.WORKSPACE) -> dict:
    """CTR канала за days дней до end: клики ÷ показы по отчётам reach всех роликов направления."""
    if not db.table_exists('studio_stats_yt'):
        return {}
    has_ep = db.table_exists('k_episodes')
    r = db.q1(f"""SELECT sum((y.data->>'impressions')::numeric) AS imp,
                         sum((y.data->>'impressions')::numeric * coalesce((y.data->>'ctr')::numeric, 0)) AS clk, count(DISTINCT y.video_id) AS vids
                  FROM studio_stats_yt y {"LEFT JOIN k_episodes e ON e.id = y.episode_id" if has_ep else ""}
                  WHERE y.workspace_id = %s AND y.kind = 'reach' AND y.day > %s AND y.day <= %s
                  {"AND coalesce(e.direction_id, 'news') = %s" if has_ep else ""}""",
              (ws, end - dt.timedelta(days=days), end) + ((did,) if has_ep else ())) or {}
    imp, clk = float(r.get('imp') or 0), float(r.get('clk') or 0)
    return {'ctr': round(clk / imp, 5) if imp else None, 'impressions': int(imp), 'clicks': round(clk), 'videos': int(r.get('vids') or 0),
            'from': (end - dt.timedelta(days=days - 1)).isoformat(), 'to': end.isoformat()}


def smooth_ctr(clicks: float, imp: float, ch_ctr: float, k: float = 2000) -> float | None:
    if ch_ctr is None:
        return None
    return (clicks + k * ch_ctr) / (imp + k)


def verdict(n: int, diff, prev_n: int, prev_diff, thr: float, min_n: int = 5) -> tuple:
    """Порог честности → (works | hurts | unclear, причина)."""
    if n < min_n:
        return 'unclear', f'мало выпусков: {n} из {min_n}'
    if diff is None:
        return 'unclear', 'нет чисел'
    if abs(diff) < thr:
        return 'unclear', f'разница меньше {round(thr * 100)} %'
    if prev_n < min_n or prev_diff is None:
        return 'unclear', 'пока один месяц: нужно, чтобы держалось и в прошлом'
    if (prev_diff > 0) != (diff > 0) or abs(prev_diff) < thr / 2:
        return 'unclear', 'в прошлом месяце было не так'
    return ('works' if diff > 0 else 'hurts'), 'держится два месяца'


VERDICT_RU = {'works': 'работает', 'hurts': 'вредит', 'unclear': 'пока непонятно'}


def _len_band(n):
    return None if n is None else 'до 50 знаков' if n <= 50 else '51–70 знаков' if n <= 70 else '71–90 знаков' if n <= 90 else 'больше 90 знаков'


def _cw_band(n):
    return None if n is None else '1–3 слова' if n <= 3 else '4–6 слов' if n <= 6 else '7+ слов'


def _neg_band(n):
    return None if n is None else 'нет негативных слов' if n == 0 else '1 негативное слово' if n == 1 else '2+ негативных слов'


def group_keys(e: dict) -> list:
    """Строка пакета (w_*) → [(место, признак, значение-подпись)] — в каких группах выпуск."""
    out = []
    yn = lambda v, a, b: a if v else b   # noqa: E731
    if e.get('w_t_len') is not None:
        out += [('t', 'name', yn(e.get('w_t_name'), 'с именем', 'без имени')), ('t', 'num', yn(e.get('w_t_num'), 'с цифрой', 'без цифры')),
                ('t', 'q', yn(e.get('w_t_q'), 'вопрос', 'утверждение')), ('t', 'emo', EMOS.get(e.get('w_t_emo'), e.get('w_t_emo'))),
                ('t', 'explain', yn(e.get('w_t_explain'), '«что значит / почему / что будет»', 'без объяснения')),
                ('t', 'urgent', yn(e.get('w_t_urgent'), 'срочность', 'без срочности')), ('t', 'quote', yn(e.get('w_t_quote'), 'цитата', 'без цитаты')),
                ('t', 'len', _len_band(e.get('w_t_len'))), ('t', 'neg', _neg_band(e.get('w_t_neg')))]
        out += [('t', 'who', 'имя: ' + p) for p in e.get('w_t_who') or []]
    if e.get('w_c_words') is not None:
        out += [('c', 'words', _cw_band(e.get('w_c_words'))), ('c', 'num', yn(e.get('w_c_num'), 'цифра на обложке', 'без цифры')),
                ('c', 'name', yn(e.get('w_c_name'), 'имя на обложке', 'без имени')), ('c', 'emo', EMOS.get(e.get('w_c_emo'), e.get('w_c_emo')))]
    if e.get('w_o_main') is not None:
        out += [('o', 'main', yn(e.get('w_o_main'), 'главная новость', 'не главная новость')), ('o', 'num', yn(e.get('w_o_num'), 'цифра', 'без цифры')),
                ('o', 'q', yn(e.get('w_o_q'), 'вопрос', 'без вопроса')), ('o', 'name', yn(e.get('w_o_name'), 'имя', 'без имени')),
                ('o', 'emo', EMOS.get(e.get('w_o_emo'), e.get('w_o_emo')))]
    return [x for x in out if x[2]]


def _hook(e: dict):
    xs = [v for v in (_f(e.get('ret_hook2')), _f(e.get('ret_hook3'))) if v is not None]
    return sum(xs) / len(xs) if xs else None


def _cls(e: dict) -> str | None:
    mem = e.get('memory') or {}
    if not isinstance(mem, dict) or not sum(mem.values() or [0]):
        return None
    sc = {'новое': mem.get('new', 0), 'развитие': mem.get('dev', 0) + mem.get('devp', 0), 'повтор': mem.get('rep', 0) + mem.get('hold', 0)}
    return max(sc, key=sc.get)


def expected(pool: list, metric: str = 'yt_d7_views') -> dict:
    """Ожидаемые просмотры по похожим (сила новостного дня + класс сюжетов), без самого выпуска. → {id: (ожидаемо, по чему, n)}."""
    items = sorted(e['news_items'] for e in pool if e.get('news_items') is not None)
    lo, hi = (items[len(items) // 3], items[(2 * len(items)) // 3]) if len(items) >= 3 else (None, None)
    day = lambda e: (None if e.get('news_items') is None or lo is None else   # noqa: E731
                     'тихий' if e['news_items'] < lo else 'насыщенный' if e['news_items'] > hi else 'обычный')
    have = [e for e in pool if _f(e.get(metric))]
    out = {}
    for e in pool:
        d, c = day(e), _cls(e)
        for how, fn in (('день + сюжеты', lambda x: day(x) == d and _cls(x) == c and d and c), ('новостной день', lambda x: day(x) == d and d),
                        ('класс сюжетов', lambda x: _cls(x) == c and c), ('все выпуски', lambda x: True)):
            sim = [_f(x[metric]) for x in have if x['id'] != e['id'] and fn(x)]
            if len(sim) >= 3:
                out[e['id']] = (statistics.median(sim), how, len(sim))
                break
    return out


def _stats(xs: list, ch: dict, c: dict) -> dict:
    """Числа группы: сглаженный CTR, остаток, доля на точках 2–3."""
    imp = sum(_f(e.get('impressions_w1')) or 0 for e in xs if _f(e.get('ctr_w1')) is not None)
    clk = sum((_f(e.get('impressions_w1')) or 0) * _f(e.get('ctr_w1')) for e in xs if _f(e.get('ctr_w1')) is not None)
    n_ctr = sum(1 for e in xs if _f(e.get('ctr_w1')) is not None and _f(e.get('impressions_w1')))
    sm = smooth_ctr(clk, imp, ch.get('ctr'), float(c['k'])) if n_ctr else None
    res = [e['w_resid'] for e in xs if e.get('w_resid') is not None]
    hk = [h for h in (_hook(e) for e in xs) if h is not None]
    return {'n': len(xs), 'n_ctr': n_ctr, 'impressions': int(imp), 'clicks': round(clk, 1), 'ctr_raw': round(clk / imp, 5) if imp else None,
            'ctr_smooth': round(sm, 5) if sm is not None else None,
            'ctr_diff': round(sm / ch['ctr'] - 1, 4) if sm is not None and ch.get('ctr') else None,
            'resid': round(statistics.median(res), 3) if res else None, 'n_resid': len(res),
            'resid_diff': round(statistics.median(res) - 1, 4) if res else None,
            'hook': round(statistics.median(hk), 4) if hk else None, 'n_hook': len(hk)}


def analyze(cur: list, prev: list, ch: dict, ch_prev: dict, c: dict | None = None) -> list:
    """Группы признаков за месяц с прошлым месяцем для проверки «держится». cur/prev — строки с w_*, ctr_w1, impressions_w1,
    w_resid, ret_hook2/3. → список групп с вердиктом."""
    c = c or CFG
    hk_all = [h for h in (_hook(e) for e in cur) if h is not None]
    hk_prev = [h for h in (_hook(e) for e in prev) if h is not None]
    base_hook = statistics.median(hk_all) if hk_all else None
    base_hook_prev = statistics.median(hk_prev) if hk_prev else None

    def bucket(eps):
        g = {}
        for e in eps:
            for k in group_keys(e):
                g.setdefault(k, []).append(e)
        return g
    gc, gp = bucket(cur), bucket(prev)
    out = []
    min_n = int(c['min_n'])
    for key, xs in sorted(gc.items(), key=lambda kv: (list(PLACES).index(kv[0][0]), -len(kv[1]))):
        p, feat, val = key
        s = _stats(xs, ch, c)
        ps = _stats(gp.get(key, []), ch_prev or ch, c)
        g = {'place': p, 'place_ru': PLACES[p], 'feature': feat, 'key': val, 'label': f'{PLACES[p]}: {val}', 'ids': [e['id'] for e in xs], **s,
             'prev': {k: ps[k] for k in ('n', 'ctr_smooth', 'ctr_diff', 'resid', 'resid_diff', 'hook')}}
        if p in ('t', 'c'):
            v1, r1 = verdict(s['n_ctr'], s['ctr_diff'], ps['n_ctr'], ps['ctr_diff'], float(c['ctr_x']), min_n)
            g['verdict_ctr'], g['why_ctr'] = v1, r1
        else:
            hd = (s['hook'] / base_hook - 1) if s['hook'] is not None and base_hook else None
            hdp = (ps['hook'] / base_hook_prev - 1) if ps['hook'] is not None and base_hook_prev else None
            g['hook_diff'] = round(hd, 4) if hd is not None else None
            g['prev']['hook_diff'] = round(hdp, 4) if hdp is not None else None
            v1, r1 = verdict(s['n_hook'], hd, ps['n_hook'], hdp, float(c['hook_x']), min_n)
            g['verdict_hook'], g['why_hook'] = v1, r1
        v2, r2 = verdict(s['n_resid'], s['resid_diff'], ps['n_resid'], ps['resid_diff'], float(c['res_x']), min_n)
        g['verdict_resid'], g['why_resid'] = v2, r2
        main = g.get('verdict_ctr') or g.get('verdict_hook')
        # итог: работает / вредит — если главный показатель места так говорит, а остаток в этом месяце не против
        # (просмотры ниже ожидаемых при CTR выше — значит, вытянула тема, а не упаковка; и наоборот)
        rd = s['resid_diff']
        against = main in ('works', 'hurts') and s['n_resid'] >= min_n and rd is not None and abs(rd) >= float(c['res_x']) and (rd > 0) != (main == 'works')
        g['verdict'] = 'unclear' if main == 'unclear' or against else main
        g['why'] = 'остаток против' if against else r1
        g['verdict_ru'] = VERDICT_RU[g['verdict']]
        out.append(g)
    return out


def comp_hypotheses(did: str, end: dt.date, ws: str = config.WORKSPACE, c: dict | None = None) -> dict:
    """Чужие ролики за comp_days: какие признаки заголовка чаще у выбросов (3× медианы канала), чем у всех."""
    c = c or cfg(ws)
    if not (db.table_exists('studio_comp_videos') and db.table_exists('studio_competitors')):
        return {}
    t1 = dt.datetime.combine(end + dt.timedelta(days=1), dt.time(), TZ)
    rows = db.q("""SELECT v.video_id, v.title, v.outlier, v.ratio_max FROM studio_comp_videos v JOIN studio_competitors c
                   ON c.workspace_id = v.workspace_id AND c.channel_id = v.channel_id
                   WHERE v.workspace_id = %s AND c.direction_id = %s AND v.kind = 'long' AND v.published_at >= %s AND v.published_at < %s""",
                (ws, did, t1 - dt.timedelta(days=int(c['comp_days'])), t1))
    if not rows:
        return {}
    cache = _emo_cache([r['title'] for r in rows], ws)
    lab = [(r, label_text(r['title'], cache.get(thash(r['title'])))) for r in rows if _norm(r['title'])]
    outs = [x for r, x in lab if r['outlier']]
    feats = [('num', 'цифра в заголовке'), ('q', 'вопрос в заголовке'), ('name', 'имя в заголовке'), ('explain', '«что значит / почему / что будет»'),
             ('urgent', 'срочность'), ('quote', 'цитата'), ('neg', 'негативные слова')] + [(f'emo={k}', f'эмоция «{v}»') for k, v in EMOS.items() if k != 'neutral']

    def has(x, f):
        if f.startswith('emo='):
            return x.get('emo') == f[4:]
        v = x.get(f)
        return bool(v) if isinstance(v, bool) else bool(v and v > 0)
    hyp = []
    for f, label in feats:
        sa = sum(1 for _, x in lab if has(x, f)) / len(lab)
        so = sum(1 for x in outs if has(x, f)) / len(outs) if outs else None
        lift = (so / sa) if so is not None and sa else None
        row = {'flag': 'words:t_' + f.replace('emo=', 'emo='), 'label': label, 'share_out': round(so, 3) if so is not None else None,
               'share_all': round(sa, 3), 'lift': round(lift, 2) if lift else None}
        row['hypothesis'] = bool(len(outs) >= int(c['hyp_min_out']) and lift and lift >= float(c['hyp_lift']) and so >= float(c['hyp_min_share']))
        hyp.append(row)
    hyp.sort(key=lambda h: -(h['lift'] or 0))
    emo_src = {'haiku': sum(1 for _, x in lab if x.get('emo_src') == 'haiku'), 'словарь': sum(1 for _, x in lab if x.get('emo_src') == 'словарь')}
    return {'videos': len(lab), 'outliers': len(outs), 'days': int(c['comp_days']), 'features': hyp, 'emo_src': emo_src,
            'note': f'нужно ≥ {c["hyp_min_out"]} выбросов, чтобы считать гипотезы' if len(outs) < int(c['hyp_min_out']) else ''}


def ab_block(did: str, d0: dt.date, d1: dt.date, ws: str = config.WORKSPACE) -> dict:
    if not db.table_exists('studio_ab_tests'):
        return {}
    rows = db.q('SELECT * FROM studio_ab_tests WHERE workspace_id = %s AND direction_id = %s AND day BETWEEN %s AND %s ORDER BY day, id', (ws, did, d0, d1))
    res = {'winner': 0, 'same': 0, 'unclear': 0}
    wins = {}
    tests = []
    for r in rows:
        res[r['result']] = res.get(r['result'], 0) + 1
        if r['result'] == 'winner' and r.get('winner'):
            w = r['winner'].strip().strip('«»"').lower()
            wins[w] = wins.get(w, 0) + 1
        tests.append({'day': r['day'].isoformat() if r.get('day') else None, 'episode_id': r.get('episode_id'), 'variants': r.get('variants'),
                      'result': r['result'], 'winner': r.get('winner'), 'note': r.get('note')})
    return {'n': len(rows), 'results': res, 'winners': dict(sorted(wins.items(), key=lambda kv: -kv[1])), 'tests': tests,
            'how': 'итог — по доле времени просмотра (так решает YouTube Studio), вносится формой на «Месяц · отчёт»'} if rows else {'n': 0}


def light_rows(did: str, d0: dt.date, d1: dt.date, ws: str = config.WORKSPACE) -> list:
    """Строки выпусков месяца без всего лишнего (для прошлого месяца): CTR 1-й недели, YouTube на 7-й день, точки 2–3, фон дня,
    класс сюжетов, метки слов."""
    from . import monthpack, retplus, ytdeep
    allep, arch = monthpack._all_episodes(did, ws)
    bg = {}
    if db.table_exists('studio_daybook'):
        bg = {r['day']: r['data'] for r in db.q("SELECT day, data FROM studio_daybook WHERE workspace_id = %s AND direction_id = %s AND kind = 'news_bg' "
                                                 "AND day BETWEEN %s AND %s", (ws, did, d0, d1))}
    out = []
    for day, it in allep:
        if not d0 <= day <= d1:
            continue
        r, dests = it['row'], it.get('dests') or {}
        eid = r['id']
        yt_id = (dests.get('youtube') or {}).get('id') or r.get('youtube_id') or ''
        s = ytdeep.summary(eid, ws, main_video=yt_id)
        w1 = (s.get('reach') or {}).get('week1') or {}
        o = {'id': eid, 'published': day.isoformat(), 'ctr_w1': w1.get('ctr'), 'impressions_w1': w1.get('impressions'),
             'yt_d7_views': ((s.get('snapshots') or {}).get('d7') or {}).get('youtube', {}).get('views'),
             'memory': (s.get('labels') or {}).get('memory') or {}, 'news_items': (bg.get(day) or {}).get('items')}
        if retplus.on(r.get('direction_id') or 'news', ws):
            try:
                f = (ytdeep.detail(eid, ws, main_video=yt_id) or {}).get('features') or {}
                o.update(ret_hook2=f.get('hook2'), ret_hook3=f.get('hook3'))
            except Exception as e:   # noqa
                log.warning('слова: крючок %s: %s', eid, e)
        w = (r.get('meta') or {}).get('words')
        if not isinstance(w, dict) or not w.get('v'):
            try:
                full = db.q1('SELECT id, meta, edl, script FROM k_episodes WHERE id = %s', (eid,)) if db.table_exists('k_episodes') else None
                w = label_episode(full or r, ws)
            except Exception:   # noqa — удалённый из Студии — без меток
                w = {}
        o.update(flat(w))
        out.append(o)
    return out


_PREV: dict = {}


def section(did: str, d0: dt.date, d1: dt.date, cur: list, ws: str = config.WORKSPACE) -> dict:
    """Раздел «Слова и упаковка» месячного пакета. cur — строки выпусков пакета (w_* уже в них); дописывает w_resid, w_expected."""
    from . import monthpack
    c = cfg(ws)
    t = monthpack.today()
    last = min(d1, t)
    ch = channel_ctr(did, last, int(c['ch_days']), ws)
    p1 = d0 - dt.timedelta(days=1)
    p0 = p1.replace(day=1)
    ck = (ws, did, p0.isoformat(), t.isoformat())
    prev = _PREV.get(ck)
    if prev is None:
        prev = light_rows(did, p0, p1, ws)
        _PREV.clear()
        _PREV[ck] = prev
    ch_prev = channel_ctr(did, p1, int(c['ch_days']), ws)
    exp = expected(cur + prev)
    for e in cur + prev:
        x = exp.get(e['id'])
        v = _f(e.get('yt_d7_views'))
        if x and v is not None and x[0]:
            e['w_expected'], e['w_expected_by'], e['w_resid'] = round(x[0]), x[1], round(v / x[0], 3)
    groups = analyze(cur, prev, ch, ch_prev, c)
    lab = [e for e in cur if e.get('w_t_len') is not None or e.get('w_c_words') is not None]
    emo_run = db.get_setting('words:emo_run', {}, ws) or {}
    return {'v': VERSION, 'cfg': {k: c[k] for k in ('k', 'ch_days', 'min_n', 'ctr_x', 'res_x', 'hook_x')},
            'channel': ch, 'channel_prev': ch_prev, 'labeled': len(lab), 'of': len(cur), 'prev_month': {'from': p0.isoformat(), 'to': p1.isoformat(), 'episodes': len(prev)},
            'groups': groups, 'works': [g['label'] for g in groups if g['verdict'] == 'works'], 'hurts': [g['label'] for g in groups if g['verdict'] == 'hurts'],
            'residuals': [{'id': e['id'], 'published': e.get('published'), 'title': e.get('title'), 'views': e.get('yt_d7_views'), 'expected': e.get('w_expected'),
                           'by': e.get('w_expected_by'), 'resid': e.get('w_resid')} for e in cur if e.get('w_resid') is not None],
            'hypotheses': comp_hypotheses(did, last, ws, c), 'ab': ab_block(did, d0, d1, ws), 'emo_run': emo_run,
            'rules': [f'Сглаженный CTR группы = (клики + {c["k"]} × CTR канала за {c["ch_days"]} дней) ÷ (показы + {c["k"]}).',
                      f'«Работает / вредит» — только если в группе ≥ {c["min_n"]} выпусков, разница ≥ {round(c["ctr_x"] * 100)} % '
                      f'(доля на точках 2–3 — ≥ {round(c["hook_x"] * 100)} %) и в прошлом месяце в ту же сторону; иначе — «пока непонятно».',
                      'Остаток — просмотры на 7-й день ÷ ожидаемые по похожим выпускам (сила новостного дня и класс сюжетов): тема отдельно от упаковки.',
                      'Гипотезы из чужих выбросов — для опытов, не доказательства.']}


def page(did: str = 'news', month: str = '', ws: str = config.WORKSPACE) -> dict:
    """Раздел для экрана и MCP без всего пакета: строки месяца — лёгкие."""
    from . import monthpack
    m, d0, d1 = monthpack.month_range(month)
    cur = light_rows(did, d0, min(d1, monthpack.today()), ws)
    return {'month': m, 'direction': did, 'flag_on': flag_on(did, ws), **section(did, d0, d1, cur, ws)}


# ---------- расписание ----------
def _ts(v):
    try:
        t = dt.datetime.fromisoformat(str(v).replace('Z', '+00:00'))
        return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)
    except (TypeError, ValueError):
        return dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc)


def tick(now: dt.datetime | None = None, ws: str = config.WORKSPACE) -> dict:
    ensure()
    c = cfg(ws)
    now = now or dt.datetime.now(dt.timezone.utc)
    out = {}
    if not _RUN.acquire(blocking=False):
        return {'busy': True}
    try:
        run = db.get_setting('words:emo_run', {}, ws) or {}
        loc = now.astimezone(TZ)
        new_day = not run.get('at') or _ts(run['at']).astimezone(TZ).date() < loc.date()
        retry = bool(run.get('err')) and run.get('at') and (now - _ts(run['at'])).total_seconds() >= 3 * 3600   # не ответил — ещё раз через 3 ч
        if loc.hour >= int(c['emo_hour']) and (new_day or retry):
            out['emotions'] = emotions(ws)
        out['label'] = label_all(ws)
    finally:
        _RUN.release()
    return out


def loop() -> None:
    time.sleep(420)
    while True:
        try:
            if _dirs_on(config.WORKSPACE):
                tick()
        except Exception as e:   # noqa — разметка слов не должна ронять Студию
            log.warning('слова: %s', e)
        time.sleep(3600)


def state(ws: str = config.WORKSPACE) -> dict:
    ensure()
    n = db.q1("SELECT count(*)::int AS n, count(*) FILTER (WHERE src = 'haiku')::int AS h FROM studio_words_emo WHERE workspace_id = %s", (ws,))
    lab = db.q1("SELECT count(*)::int AS n FROM k_episodes WHERE meta ? 'words'") if db.table_exists('k_episodes') else {'n': 0}
    return {'directions_on': _dirs_on(ws), 'labeled_episodes': lab['n'], 'emo_cache': n['n'], 'emo_haiku': n['h'],
            'label_run': db.get_setting('words:label_run', {}, ws) or {}, 'emo_run': db.get_setting('words:emo_run', {}, ws) or {}}
