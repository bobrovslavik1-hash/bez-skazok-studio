"""Режиссёр сцен (28.12, задача 94; переключатель «Режиссёр сцен», fx_scene_dir) — живые сцены к каждому выпуску предлагает и ставит Студия.

Алекс 28.12: «добавил бы 2–3 живые сцены… запиши это, чтобы ты предлагала это на будущее» и «чтобы все эти 27 шаблонов работали с новым выпуском».

Сценарист ставит вставки, а шаблоны (хроника, схема, сравнение, опрос, точки на карте…) сами встают только там, где для них хватает одной вставки. Здесь, раз в
минуту: свежий сценарий, вставки готовы, записи ещё нет → Claude читает его и называет места: слова, после которых сцена, и данные ИЗ ЭТОГО ЖЕ ТЕКСТА. Дальше — без Claude:
  1. проверка: слова есть в тексте один раз; каждое число сцены сказано в этом сюжете; имена — тоже; рядом нет чужого фото или видео; не больше CFG штук;
  2. проба на сервере монтажа (/scenes/check): сцена встаёт, её успевают прочитать, надписи не друг на друге и не под субтитрами;
  3. метка [201…] в текст (слова не меняются), вставка в сценарий, запасная карточка в файл; в длинном — ещё картинки будущих тем на «Дальше в выпуске».
Что-то не прошло — этой сцены нет, остальное на месте. Claude не ответил — сценарий прежний, вторая попытка через 5 минут, третьей нет;
сценарий за это время поправили — через минуту тот же ответ на новом тексте, Claude второй раз не зовём.
Итог — k_episodes.meta.scene_dir; убрать всё одним действием — undo(). Записи пришла — не трогаем."""
import copy
import datetime as dt
import json
import logging
import re
import threading
import time
import urllib.parse

from psycopg.types.json import Jsonb

from . import claude, config, db, factory

log = logging.getLogger('studio.scenedir')
EVERY_SEC = 60
CFG = {'model': 'claude-sonnet-5-6', 'max_tokens': 12000, 'hours': 5, 'long': 6, 'short': 3, 'tease': 3, 'tries': 2, 'gap': 9}      # gap — слов между сценой и чужой картинкой
FIRST = 201                      # 101–140 — заставки сюжетов длинного (chapter)
OWN = ('callout', 'number', 'map', 'quote', 'card', 'icon')                     # своя графика: на её месте может стоять сцена
PIC = ('source_media', 'screenshot', 'wikimedia', 'post', 'video')              # чужое: не трогаем и вплотную не ставим
DATA = ('steps', 'time', 'compare', 'poll', 'points', 'weather', 'energy', 'growth')
PICT = {'person': ('photo',), 'doc': (), 'before': ('a', 'b')}                  # сцены с настоящей картинкой этого же сюжета — только в длинном; в скобках — поля с номерами меток
NAME = {'steps': 'схема', 'time': 'хроника', 'compare': 'сравнение', 'percent': 'проценты', 'poll': 'опрос', 'points': 'точки на карте', 'weather': 'погода', 'energy': 'карта без света', 'growth': 'график',
        'number': 'число', 'count': 'счётчик', 'money': 'деньги', 'tally': 'сводка', 'strike': 'удар с расстоянием', 'flyto': 'полёт к месту', 'missiles': 'ракеты', 'route': 'маршрут', 'quote': 'цитата', 'border': 'граница',
        'person': 'персона', 'doc': 'документ', 'before': 'было — стало', 'ba': 'было — стало'}
SYSTEM = 'Ты — режиссёр монтажа новостного выпуска. Отвечаешь только одним объектом JSON, без пояснений.'
RULES = """Ведущий читает текст в камеру, поверх стоят вставки: метка [N] — место, где вставка начинается. Выбери места для ЖИВЫХ СЦЕН — анимации, которую программа рисует по данным из текста, а моменты ставит на слова ведущего.

ШАБЛОНЫ (поле scene):
- {"t":"steps","title":"до 28 знаков","items":[["шаг до 24 знаков","пояснение до 44"], …]} — схема, 3–4 шага: как устроены закон, правило, порядок действий.
- {"t":"time","kick":"до 20 знаков","items":[["24 дек","что случилось, до 56 знаков"], …]} — хроника, 2–4 события с датами или вехами («Суд», «Утром»).
- {"t":"compare","a":50,"b":465,"an":"артиллерия","bn":"дроны","title":"до 28 знаков"} — два числа одного смысла: было и стало, кто больше.
- {"t":"poll","cap":"у Иванова","items":[["у Иванова",61.5],["Петров",24]],"kick":"Выборы"} — доли в процентах: выборы, опрос.
- {"t":"points","title":"до 28 знаков","items":[["Киев","3 погибших"],["Одесса",""], …]} — 3–6 названных городов.
- {"t":"weather","title":"до 28 знаков","items":[["Киев",-12],["Львов",-7]]} — температура по городам. {"t":"energy","off":["Харьковская","Одесская"],"sub":"до 30 знаков"} — названные области без света.
- {"t":"growth","title":"до 28 знаков","unit":"грн","items":[["сен",41.2],["окт",41.5],["ноя",42.1],["дек",43]]} — ряд из четырёх и больше чисел по датам.
- без scene — одно сильное число: label — число с единицей до 14 знаков («15 локаций», «12%», «5 млрд грн», «165 из 197»), sub — подпись до 36 знаков («с попаданиями»).

{pict}
ПРАВИЛА:
1. Только то, что сказано в ЭТОМ ЖЕ сюжете. Ни одного числа, имени или факта от себя; считать и округлять нельзя.
2. after — от трёх до восьми слов подряд, дословно из текста (без меток), после которых сцена начинается: последнее слово — то, на котором показывать (само число, последний шаг, вторая дата). В тексте такое место должно быть одно.
3. Сцене нужно время: число — 3 с, хроника и схема — 8–10 с. Не ставь её вплотную к метке «чужое» (фото, видео, скрин): между ними не меньше девяти слов. На метку «своя карточка» сцену можно поставить вместо неё: тогда marker — её номер, after не нужен. Число на своей карточке и так оживает само: второй раз его не предлагай, marker без поля scene не нужен.
4. Сначала — самое сильное место ПЕРВОГО сюжета{first}, потом остальные. Всего — не больше {n}. Нет хороших мест — меньше, пустой список тоже годится. Не больше двух сцен одного шаблона.
5. Убитые и раненые — спокойно: число или хроника, без восклицаний. Подписи — по-русски, коротко, без точки в конце."""
PICTURES = """- {"t":"person","photo":"9","name":"Имя Фамилия","role":"должность, до 60 знаков","items":["факт до 40 знаков", …]} — «Кто это»: человек, о котором сюжет, и до трёх фактов о нём из текста; photo — номер чужой метки этого же сюжета, на которой его фото (видно по подписи).
- {"t":"doc","title":"до 28 знаков"} — «Документ»: скрин статьи оживает, камера сама находит в нём выделенную фразу. Ставится только на метку «скрин»: marker — её номер, after не нужен. Не больше двух — там, где важен сам текст документа.
- {"t":"before","a":"21","b":"22","la":"Было","la2":"24 декабря","lb":"Стало","lb2":"28 декабря","title":"до 28 знаков"} — два снимка одного места, до и после; a и b — номера чужих меток этого сюжета. Только если по подписям ясно, что место одно.
"""
TEASE = """
6. teaser: в первом сюжете есть перечисление «Дальше в выпуске…» — на каждую названную тему (до трёх) поставь картинку этой темы из списка ФОТО: after — слова этой темы в перечислении, marker — номер фото. Нет перечисления или подходящего фото — пустой список."""
FORM = '{"scenes":[{"story":0,"after":"…","marker":"","label":"…","sub":"…","scene":{…},"why":"до 8 слов"}]TEASER}'
_LOCK = threading.Lock()


class SceneError(Exception):
    """Понятная человеку причина."""


class Changed(SceneError):
    """Сценарий поправили, пока мы думали: тот же ответ Claude проверим на новом тексте, второй раз не спрашивая."""


def cfg(ws: str = config.WORKSPACE) -> dict:
    v = db.get_setting('scenedir:cfg', {}, ws) or {}
    return {**CFG, **{k: x for k, x in v.items() if k in CFG}}


# ---------- что показать Claude ----------
def by_marker(script: dict) -> dict:
    return {str(x.get('marker') or ''): x for x in script.get('inserts') or [] if isinstance(x, dict)}


def prompt(script: dict, vertical: bool, c: dict, photos: dict | None = None) -> str:
    """Правила, текст по сюжетам и что уже стоит. photos — {метка: подпись} готовых фото для «Дальше в выпуске» (только длинный)."""
    ins, L = by_marker(script), []
    n = c['short' if vertical else 'long']
    tease = TEASE if photos else ''
    L.append(RULES.replace('{n}', str(n)).replace('{first}', '' if vertical else ' (в нём — две, если есть где)').replace('{pict}', '' if vertical else PICTURES) + tease)
    if vertical:
        L.append('Ролик вертикальный, 2:50: сцена стоит не дольше 5 с — схема и хроника не подходят, лучше числа, проценты и сравнение.')
    for si, g in enumerate(script.get('segments') or []):
        t = str((g or {}).get('text') or '')
        L.append('\n=== СЮЖЕТ %d. %s\n%s' % (si, str((g or {}).get('heading') or '').strip(), t))
        has = []
        for m in re.findall(r'\[(\d+)\]', t):
            x = ins.get(m) or {}
            k = str(x.get('kind') or '')
            if k in OWN:
                has.append('[%s] своя карточка: %s' % (m, ' · '.join(str(x[q])[:70] for q in ('number', 'label', 'sub', 'place', 'quote') if x.get(q)) or k))
            elif k:
                cap = str(x.get('source_title') or x.get('anchor') or '').strip()[:90]
                has.append('[%s] чужое%s%s' % (m, ', скрин' if k == 'screenshot' else ', фото' if k in ('source_media', 'wikimedia') else '', ': «%s»' % cap if cap and not vertical else '') if k in PIC else
                           '[%s] надпись%s' % (m, ': %s — %s' % (x.get('label'), x.get('sub')) if x.get('label') and x.get('sub') and not vertical else ''))
        L.append('Стоит: ' + ('; '.join(has) or 'ничего'))
    if photos:
        L.append('\nФОТО: ' + '; '.join('[%s] сюжет «%s»' % (m, w) for m, w in photos.items()))
    L.append('\nОтветь ТОЛЬКО JSON: ' + FORM.replace('TEASER', ',"teaser":[{"after":"…","marker":"9"}]' if photos else ''))
    return '\n'.join(L)


def answer(res: dict) -> dict:
    m = re.search(r'\{.*\}', claude.text(res), re.S)
    try:
        j = json.loads(m.group(0)) if m else None
    except ValueError:
        j = None
    if not isinstance(j, dict) or not isinstance(j.get('scenes'), list):
        raise SceneError('Claude ответил не по форме')
    return j


# ---------- проверка без Claude ----------
def spot(text: str, after: str) -> int:
    """Место в тексте сразу за словами after (метки не считаются) — или -1: нет такого места или их несколько."""
    P, at = [], []                                 # текст без меток: буква → её место в исходном
    for m in re.finditer(r'\s*\[\d+\]|\s+|\S', text):
        s = m.group(0)
        if re.fullmatch(r'\s*\[\d+\]', s):
            continue
        P.append(' ' if s.isspace() else s)
        at.append(m.end())
    plain = ''.join(P)
    w = re.sub(r'\s+', ' ', re.sub(r'\[\d+\]', '', str(after or ''))).strip(' .,;:!?…—–-«»"')
    if len(w.split()) < 2 or plain.count(w) != 1:
        return -1
    i = plain.index(w) + len(w) - 1
    if i + 1 < len(plain) and re.match(r'\w', plain[i + 1]):
        return -1                                  # оборвано посреди слова
    while i + 1 < len(plain) and plain[i + 1] in '»"%':
        i += 1
    return at[i]


def words_to(text: str, pos: int, ins: dict) -> tuple:
    """Сколько слов от места до ближайшей чужой картинки назад и вперёд."""
    def n(t):
        return len(re.findall(r'\w[\w,.%-]*', re.sub(r'\[\d+\]', '', t)))
    back = [m.end() for m in re.finditer(r'\[(\d+)\]', text[:pos]) if str((ins.get(m.group(1)) or {}).get('kind') or '') in PIC]
    fwd = [m.start() + pos for m in re.finditer(r'\[(\d+)\]', text[pos:]) if str((ins.get(m.group(1)) or {}).get('kind') or '') in PIC]
    return n(text[back[-1]:pos]) if back else 999, n(text[pos:fwd[0]]) if fwd else 999


def brief(t, n: int) -> str:
    """Не длиннее n — по целым словам."""
    t = re.sub(r'\s+', ' ', str(t or '')).strip(' .,;:—–-')
    return t if len(t) <= n else t[:n + 1].rsplit(' ', 1)[0].strip(' .,;:—–-') if ' ' in t[:n + 1] else t[:n]


def flat(v) -> list:
    if isinstance(v, dict):
        return [x for k, q in v.items() if k != 't' for x in flat(q)]
    if isinstance(v, (list, tuple)):
        return [x for q in v for x in flat(q)]
    return [v]


def nums(t) -> set:
    t = re.sub(r'(?<=\d)[ \u00a0\u202f](?=\d{3}(?!\d))', '', str(t))
    return {str(float(x.replace(',', '.'))) for x in re.findall(r'\d+(?:[.,]\d+)?', t)}


def said(order: dict, text: str) -> str | None:
    """Всё ли из этого сюжета: каждое число и каждое имя. → чего в тексте нет, или None."""
    have, low = nums(text), re.sub(r'ё', 'е', text.lower())
    for v in flat([order.get(k) for k in ('label', 'sub', 'scene')]):
        for x in nums(abs(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else v or ''):
            if x not in have:
                return 'число ' + x.rstrip('0').rstrip('.')
        for m in re.finditer(r'(?<=[^.!?…]\s)[А-ЯЁA-Z][а-яёa-z]{3,}', str(v or '')):
            w = m.group(0).lower().replace('ё', 'е')
            if w[:max(4, len(w) - 3)] not in low:
                return 'имя ' + m.group(0)
    return None


# как фамилия пишется в адресе снимка: где латиница не буква в букву
LATIN = {'трамп': 'trump', 'фицо': 'fico', 'макрон': 'macron', 'мерц': 'merz', 'байден': 'biden', 'вэнс': 'vance', 'рубио': 'rubio', 'маск': 'musk', 'рютте': 'rutte', 'вучич': 'vucic', 'туск': 'tusk', 'навроцкий': 'nawrock', 'ермак': 'yermak',
         'уиткофф': 'witkoff', 'виткофф': 'witkoff', 'келлог': 'kellogg', 'хегсет': 'hegseth', 'кушнер': 'kushner', 'нетаньяху': 'netanyahu', 'маккейн': 'mccain', 'фон дер ляйен': 'leyen', 'каллас': 'kallas', 'мелони': 'meloni', 'санчес': 'sanchez'}
ABC = dict(zip('абвгдежзийклмнопрстуфхцчшщъыьэюяіїєґ', 'a b v g d e zh z i i k l m n o p r s t u f kh ts ch sh shch _ y _ e yu ya i i e g'.replace('_', '').split(' ')))


def named(name: str, x: dict) -> bool:
    """Сам снимок подписан этой фамилией: она в адресе файла. Заголовка статьи мало — на фото в ней может быть кто угодно, а чужое лицо под именем хуже, чем никакого."""
    w = name.lower().replace('ё', 'е').split()[-1]
    lat = LATIN.get(w) or ''.join(ABC.get(q, q) for q in w)
    u = re.sub(r'[^a-zа-я]', '', urllib.parse.unquote(str(x.get('media_url') or '').rsplit('?', 1)[0].rsplit('/', 1)[-1]).lower())
    return any(len(q) >= 4 and q[:max(4, len(q) - 2)] in u for q in (lat, w))


def near_text(t: str, text: str) -> bool:
    """Подпись — своими словами, но о том же: больше половины длинных слов есть в сюжете."""
    low, W = text.lower().replace('ё', 'е'), re.findall(r'[а-яa-z]{5,}', t.lower().replace('ё', 'е'))
    return not W or sum(w[:5] in low for w in W) >= .55 * len(W)


def picture(sc: dict, si: int, S: list, ins: dict) -> dict:
    """Сцена с настоящим фото: снимки — из этого же сюжета, имя — как подписан сам снимок, должность — как в надписи сюжета."""
    t, here = str(S[si].get('text') or ''), re.findall(r'\[(\d+)\]', str(S[si].get('text') or ''))
    for k in PICT[sc['t']]:
        m = re.sub(r'\D', '', str(sc.get(k) or ''))
        if m not in here or str((ins.get(m) or {}).get('kind') or '') not in ('source_media', 'wikimedia'):
            raise SceneError('нет такого фото в сюжете: %s' % (m or '?'))
        sc = dict(sc, **{k: m})
    if sc['t'] == 'person':
        nm = str(sc.get('name') or '').strip()
        if len(nm.split()) < 2 or not named(nm, ins[sc['photo']]):
            raise SceneError('на снимке [%s] не подписано, что это %s' % (sc['photo'], nm[:30]))
        low = next((x for x in (ins.get(m) or {} for m in here) if x.get('kind') == 'lower' and x.get('sub') and str(x.get('label') or '').split()[-1:] == nm.split()[-1:]), None)
        sc = dict(sc, items=[str(q) for q in sc.get('items') or []][:3], **({'role': str(low['sub'])} if low else {}))
        for q in [sc.get('role') if not low else '', *sc['items']]:
            if not near_text(str(q or ''), t):
                raise SceneError('в сюжете не сказано: «%s»' % str(q)[:50])
    return sc


def order_of(o: dict, script: dict, vertical: bool, c: dict) -> dict:
    """Предложение Claude → {'si', 'pos' | 'marker', 'label', 'sub', 'scene'}; не годится — SceneError с причиной."""
    S, ins = script.get('segments') or [], by_marker(script)
    sc = o.get('scene') if isinstance(o.get('scene'), dict) and o['scene'].get('t') else None
    if sc and sc['t'] not in DATA and (vertical or sc['t'] not in PICT):
        raise SceneError('нет шаблона ' + str(sc['t'])[:20])
    lab, sub, mk = (re.sub(r'\s+', ' ', str(o.get(k) or '')).strip(' .') for k in ('label', 'sub', 'marker'))
    if sc and sc['t'] == 'doc' and not mk:
        raise SceneError('«Документ» ставится только на скрин')
    if mk:
        x = ins.get(re.sub(r'\D', '', mk)) or {}
        if str(x.get('kind') or '') not in (OWN if not sc or sc['t'] != 'doc' else ('screenshot',)) or not sc or sc['t'] in ('person', 'before'):
            raise SceneError('на метке %s сцену не поставить' % mk[:6])
        mk = str(x['marker'])
        si = next((i for i, g in enumerate(S) if '[%s]' % mk in str(g.get('text') or '')), None)
        if si is None or x.get('scene'):
            raise SceneError('метка %s занята' % mk)
        bad = said({'scene': sc}, str(S[si]['text']))
        if bad:
            raise SceneError('в сюжете не сказано: ' + bad)
        return {'si': si, 'marker': mk, 'scene': sc}
    si = int(o['story']) if str(o.get('story')).isdigit() else -1
    if not 0 <= si < len(S):
        raise SceneError('нет такого сюжета')
    t = str(S[si].get('text') or '')
    pos = spot(t, o.get('after'))
    if pos < 0:
        raise SceneError('слов «%s» в сюжете нет или они не одни' % str(o.get('after') or '')[:60])
    if not lab or len(lab) > 16 or len(sub) > 40 or not sub and not sc:
        if not sc:
            raise SceneError('подпись: «%s» — «%s»' % (lab[:24], sub[:44]))
        lab, sub = brief(sc.get('kick') or sc.get('title') or NAME[sc['t']], 16), ''
    if sc and sc['t'] in PICT:
        sc = picture(sc, si, S, ins)
        if sc['t'] == 'person':                    # запасная карточка — имя и должность
            lab, sub = sc['name'] if len(sc['name']) <= 16 else brief(sc['name'].split()[-1], 16), brief(sc['role'], 36)
    bad = said({'label': lab, 'sub': sub, 'scene': {k: v for k, v in (sc or {}).items() if k not in PICT.get((sc or {}).get('t'), ())}}, t + ' ' + ' '.join(str((ins.get(m) or {}).get('sub') or '') for m in re.findall(r'\[(\d+)\]', t)))
    if bad:
        raise SceneError('в сюжете не сказано: ' + bad)
    a, b = words_to(t, pos, ins)
    if min(a, b) < c['gap']:
        raise SceneError('рядом чужая картинка (%d слов)' % min(a, b))
    return {'si': si, 'pos': pos, 'label': lab, 'sub': sub, 'scene': sc, 'anchor': str(o.get('after') or '')[:120]}


def blank(script: dict) -> dict:
    """Пустая вставка с теми же полями, что пишет разбор сценария."""
    x = next((x for x in script.get('inserts') or [] if isinstance(x, dict)), {})
    return {k: [] if isinstance(v, list) else False if isinstance(v, bool) else 0 if isinstance(v, (int, float)) else '' for k, v in x.items() if k != 'scene' and not isinstance(v, dict)}


def build(script: dict, orders: list, tease: list) -> tuple:
    """Новый сценарий: метки в текст, вставки в список. → (сценарий, {метка: заказ}, {метка фото: откуда}). Слова не меняются — проверяется."""
    new = copy.deepcopy(script)
    used = {int(m) for g in new.get('segments') or [] for m in re.findall(r'\[(\d+)\]', str(g.get('text') or ''))} | {int(m) for m in by_marker(new) if m.isdigit()}
    free = (n for n in range(FIRST, FIRST + 400) if n not in used)
    put, own, pics, ins = {}, {}, {}, by_marker(new)
    for o in orders:
        if o.get('marker'):
            ins[o['marker']]['scene'] = o['scene']
            own[o['marker']] = o
            continue
        m = str(next(free))
        x = dict(blank(script), marker=m, kind='callout', label=o['label'], sub=o['sub'], anchor=o['anchor'], role='сцена', seconds=3)
        near = [ins[k] for k in re.findall(r'\[(\d+)\]', str(new['segments'][o['si']]['text'])) if k in ins and ins[k].get('source')]
        if near:
            x['source'] = near[0]['source']
        if o.get('scene'):
            x['scene'] = o['scene']
        new['inserts'].append(x)
        own[m] = o
        put.setdefault(o['si'], []).append((o['pos'], m))
    for o in tease:
        m = str(next(free))
        new['inserts'].append(dict({k: v for k, v in ins[o['from']].items() if k != 'scene'}, marker=m, anchor=o['anchor'], role='тема выпуска'))
        pics[m] = o['from']
        put.setdefault(0, []).append((o['pos'], m))
    for si, P in put.items():
        t = str(new['segments'][si]['text'])
        for pos, m in sorted(P, reverse=True):
            t = t[:pos] + ' [%s]' % m + t[pos:]
        new['segments'][si]['text'] = t
    plain = lambda s: [re.sub(r'\s*\[\d+\]', '', str(g.get('text') or '')) for g in s.get('segments') or []]  # noqa: E731
    if plain(new) != plain(script):
        raise SceneError('слова текста изменились')
    return new, own, pics


def without(script: dict, marks) -> dict:
    """Сценарий без этих меток: новые вставки — целиком, у своих карточек — только заказ."""
    new, marks = copy.deepcopy(script), {str(m) for m in marks}
    fresh = {m for m in marks if m.isdigit() and int(m) >= FIRST}
    for g in new.get('segments') or []:
        g['text'] = re.sub(r'\s*\[(\d+)\]', lambda m: '' if m.group(1) in fresh else m.group(0), str(g.get('text') or ''))
    new['inserts'] = [{k: v for k, v in x.items() if k != 'scene'} if str(x.get('marker')) in marks else x for x in new.get('inserts') or [] if str(x.get('marker')) not in fresh]
    return new


def photos(eid: str, script: dict) -> dict:
    """Готовые фото и видео из источников следующих сюжетов — для «Дальше в выпуске»: {метка: заголовок сюжета}; из сюжета — до двух."""
    S = script.get('segments') or []
    if not S or not re.search(r'дальше в (этом )?выпуске', str(S[0].get('text') or ''), re.I):
        return {}
    ok = {str(r['marker']) for r in db.q("SELECT marker FROM k_inserts WHERE episode_id = %s AND kind = 'source_media' AND status = 'ok' AND coalesce(path, '') <> ''", (eid,))}
    out = {}
    for g in S[1:]:
        for m in [m for m in re.findall(r'\[(\d+)\]', str(g.get('text') or '')) if m in ok][:2]:
            out[m] = str(g.get('heading') or '')[:70]
    return out


# ---------- всё вместе ----------
def suggest(eid: str, ws: str = config.WORKSPACE, call=None, worker=None, ready: dict | None = None) -> dict:
    """Предложить сцены, ничего не меняя → {script, own, pics, no: [[что, почему]], answer}. ready — ответ Claude с прошлого захода."""
    e = db.q1("""SELECT e.id, e.status, e.script, e.direction_id, (d.format = 'vertical') AS v FROM k_episodes e LEFT JOIN studio_directions d ON d.workspace_id = %s AND d.id = e.direction_id
                 WHERE e.id = %s""", (ws, eid))
    if not e or not isinstance(e.get('script'), dict) or not (e['script'].get('segments') and e['script'].get('inserts')):
        raise SceneError('нет сценария со вставками')
    c, script, v = cfg(ws), e['script'], bool(e['v'])
    ph = {} if v else photos(eid, script)
    res = None if ready else (call or claude.call)({'model': c['model'], 'max_tokens': c['max_tokens'], 'output_config': {'effort': 'medium'}, 'system': SYSTEM,
                                 'messages': [{'role': 'user', 'content': prompt(script, v, c, ph)}]}, 'scene-dir', eid, timeout=300, tries=2)
    j, no, orders, tease, kinds = ready or answer(res), [], [], [], {}
    for o in j['scenes'][:14]:
        if not isinstance(o, dict):
            continue
        what = str((o.get('scene') or {}).get('t') or o.get('label') or o.get('marker') or '')[:24] if isinstance(o.get('scene') or {}, dict) else ''
        try:
            if len(orders) >= c['short' if v else 'long']:
                raise SceneError('уже достаточно')
            x = order_of(o, script, v, c)
            t = (x.get('scene') or {}).get('t') or 'number'
            if kinds.get(t, 0) >= (3 if t == 'number' else 2):
                raise SceneError('таких уже две')
            if any(y['si'] == x['si'] and (x.get('marker') and x.get('marker') == y.get('marker') or x.get('pos') and y.get('pos') and abs(x['pos'] - y['pos']) < 90) for y in orders):
                raise SceneError('вплотную к другой сцене')
            kinds[t] = kinds.get(t, 0) + 1
            orders.append(x)
        except (SceneError, KeyError, TypeError, ValueError) as x:
            no.append([what, str(x)[:120]])
    t0 = str(script['segments'][0].get('text') or '')
    for o in (j.get('teaser') or [])[:c['tease']] if ph and isinstance(j.get('teaser'), list) else []:
        m, pos = re.sub(r'\D', '', str((o or {}).get('marker') or '')), spot(t0, (o or {}).get('after')) if isinstance(o, dict) else -1
        a, b = words_to(t0, pos, by_marker(script)) if pos >= 0 else (0, 0)
        if m not in ph or pos < 0 or min(a, b) < 4 or any(x['from'] == m or abs(x['pos'] - pos) < 25 for x in tease) or any(x['si'] == 0 and x.get('pos') and abs(x['pos'] - pos) < 25 for x in orders):
            no.append(['фото ' + m, 'места нет или фото уже взято'])
        else:
            tease.append({'from': m, 'pos': pos, 'anchor': str(o.get('after') or '')[:120]})
    new, own, pics = build(script, orders, tease)
    if own:                         # проба на сервере монтажа: встаёт ли, успевают ли прочитать, ровно ли надписи
        files = {} if v else {str(q['marker']): q['path'] for q in db.q("SELECT marker, path FROM k_inserts WHERE episode_id = %s AND status = 'ok' AND coalesce(path, '') <> ''", (eid,))}
        r = (worker or _check)({'script': new, 'markers': list(own), 'vertical': v, 'files': files}).get('markers') or {}
        bad = [m for m in own if not (r.get(m) or {}).get('ok')]
        for m in bad:
            no.append([str((own[m].get('scene') or {}).get('t') or own[m].get('label')), str((r.get(m) or {}).get('why') or 'сервер монтажа не проверил')[:120]])
        if bad:
            new = without(new, bad)
        own = {m: dict(o, name=r[m].get('scene'), secs=r[m].get('secs')) for m, o in own.items() if m not in bad}
    return {'id': eid, 'direction_id': e['direction_id'], 'vertical': v, 'was': script, 'script': new, 'own': own, 'pics': pics, 'no': no, 'answer': j}


def view(r: dict) -> dict:
    """Предложенное — коротко, для чата: что, где, сколько секунд стоит и что не прошло."""
    return {'scenes': [{'marker': m, 'what': title(o), 'story': o['si'], 'secs': o.get('secs'), 'label': o.get('label'), 'sub': o.get('sub'), 'scene': o.get('scene'), 'after': o.get('anchor')}
                       for m, o in r['own'].items()], 'pics': r['pics'], 'no': r['no']}


TRY = 'scene_dir:try'


def try_bg(eid: str = '', ws: str = config.WORKSPACE, call=None, worker=None, wait: bool = False) -> dict:
    """Проба в фоне: что режиссёр поставил бы в сценарий eid — ничего не меняя. Claude читает сценарий, сервер монтажа пробует каждую сцену:
    1–4 минуты, чат столько не ждёт. eid пусто — чем кончилась последняя проба."""
    if not eid:
        return db.get_setting(TRY, None, ws) or {'status': 'проб ещё не было'}
    st = {'id': eid, 'at': dt.datetime.now(dt.timezone.utc).isoformat(), 'status': 'running'}
    db.set_setting(TRY, st, ws)

    def go():
        try:
            out = dict(st, status='done', **view(suggest(eid, ws, call, worker)))
        except Exception as x:  # noqa — итог пробы, а не поломка
            out = dict(st, status='error', error=str(x)[:300])
        db.set_setting(TRY, out, ws)
    t = threading.Thread(target=go, name='scene-try-' + eid, daemon=True)
    t.start()
    if wait:
        t.join()
    return dict(st, note='идёт в фоне 1–4 минуты; итог — тот же вызов без episode_id')


def _check(body: dict) -> dict:
    from . import insfix
    return insfix._worker('/scenes/check', body, timeout=180)


def title(o: dict) -> str:
    sc = o.get('scene') or {}
    return '%s «%s»' % (NAME.get(o.get('name') or sc.get('t'), 'сцена'), str(sc.get('title') or sc.get('kick') or ' '.join(x for x in (o.get('label'), o.get('sub')) if x) or sc.get('cap') or '')[:44])


def apply(r: dict, ws: str = config.WORKSPACE, make=None) -> dict:
    """Поставить предложенное: сначала файлы запасных карточек, потом сценарий — одной записью и только если его за это время никто не менял."""
    eid, own, pics, new = r['id'], dict(r['own']), dict(r['pics']), r['script']
    fresh = [m for m in own if int(m) >= FIRST]
    if fresh and not r['vertical']:             # короткому карточку 9:16 рисует сам монтаж
        d = db.q1('SELECT * FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, r['direction_id'])) or {}
        for j in factory.rows({'id': eid, 'script': new}, d, only=fresh):
            row = factory.make(j, make)
            if row['status'] == 'ok':
                factory.save(row)
            else:
                new, r['no'] = without(new, [j['marker']]), r['no'] + [[j['marker'], 'карточка: ' + row['note'][:80]]]
                own.pop(j['marker'])
    for m, frm in pics.items():
        db.x("""INSERT INTO k_inserts (episode_id, marker, kind, path, status, note, spec)
                SELECT episode_id, %s, kind, path, status, note, spec FROM k_inserts WHERE episode_id = %s AND marker = %s ON CONFLICT (episode_id, marker) DO NOTHING""", (m, eid, frm))
    info = {'at': dt.datetime.now(dt.timezone.utc).isoformat(), 'n': len(own), 'own': {m: title(o) for m, o in own.items()}, 'pics': pics, 'no': r['no'][:20]}
    ok = db.x("""UPDATE k_episodes SET script = %s, meta = coalesce(meta, '{}'::jsonb) || jsonb_build_object('scene_dir', %s::jsonb)
                 WHERE id = %s AND script = %s AND status IN ('script_ready', 'inserts_ready')""", (Jsonb(new), Jsonb(info), eid, Jsonb(r['was']))) if own or pics else 0
    if not (own or pics):
        mark(eid, info)
    elif not ok:
        for m in [*fresh, *pics]:
            db.x('DELETE FROM k_inserts WHERE episode_id = %s AND marker = %s', (eid, m))
        raise Changed('сценарий за это время изменился')
    db.audit('auto', 'scene_dir', dict(info, id=eid), ws)
    return info


def mark(eid: str, info: dict) -> None:
    db.x("UPDATE k_episodes SET meta = coalesce(meta, '{}'::jsonb) || jsonb_build_object('scene_dir', %s::jsonb) WHERE id = %s", (Jsonb(info), eid))


def undo(eid: str, ws: str = config.WORKSPACE) -> dict:
    """Убрать всё, что поставил режиссёр: метки, вставки, файлы в списке."""
    e = db.q1("SELECT status, script, meta->'scene_dir' AS d FROM k_episodes WHERE id = %s", (eid,)) or {}
    d = e.get('d') or {}
    marks = [*(d.get('own') or {}), *(d.get('pics') or {})]
    if not marks:
        raise SceneError('режиссёр здесь ничего не ставил')
    if e['status'] not in ('script_ready', 'inserts_ready'):
        raise SceneError('сценарий уже записан')
    db.x('UPDATE k_episodes SET script = %s WHERE id = %s', (Jsonb(without(e['script'], marks)), eid))
    for m in marks:
        if int(m) >= FIRST:
            db.x('DELETE FROM k_inserts WHERE episode_id = %s AND marker = %s', (eid, m))
    mark(eid, dict(d, undone=True, own={}, pics={}, n=0))
    db.audit('auto', 'scene_dir_undo', {'id': eid, 'markers': marks}, ws)
    return {'ok': True, 'removed': marks}


NEW_SQL = """SELECT e.id, e.script->>'title' AS title, (d.format = 'vertical') AS v, coalesce(e.meta->>'rehearsal', '') = 'true' AS reh, coalesce((e.meta->'scene_dir'->>'tries')::int, 0) AS tries, e.meta->'scene_dir'->'answer' AS answer
FROM k_episodes e JOIN studio_directions d ON d.workspace_id = %s AND d.id = e.direction_id
WHERE upper(to_jsonb(d)->>'fx_scene_dir') = 'TRUE' AND upper(to_jsonb(d)->>'fx_scenes') = 'TRUE' AND e.mode IN ('sources', 'topic')
  AND e.status = ANY(CASE WHEN d.format = 'vertical' THEN ARRAY['script_ready', 'inserts_ready'] ELSE ARRAY['inserts_ready'] END)
  AND jsonb_typeof(e.script->'inserts') = 'array' AND e.created_at > now() - make_interval(hours => %s)
  AND (NOT (coalesce(e.meta, '{}'::jsonb) ? 'scene_dir') OR (e.meta->'scene_dir' ? 'retry' AND (e.meta->'scene_dir'->>'retry')::timestamptz < now()))
  AND NOT EXISTS (SELECT 1 FROM k_episodes r WHERE r.meta->>'script_id' = e.id)
ORDER BY e.created_at DESC LIMIT 1"""


def run_once(ws: str = config.WORKSPACE, call=None, worker=None, make=None) -> dict | None:
    """Один сценарий за проход: предложить, проверить, поставить, сказать одной строкой."""
    if not config.WORKER_KEY or not db.table_exists('k_inserts'):
        return None
    c = cfg(ws)
    e = db.q1(NEW_SQL, (ws, c['hours']))
    if not e or not _LOCK.acquire(blocking=False):
        return None
    r = {}
    try:
        r = suggest(e['id'], ws, call, worker, e.get('answer') or None)
        info = apply(r, ws, make)
    except Exception as x:   # noqa — сценарий остаётся прежним
        n = int(e['tries']) + 1
        later = {'retry': (dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=1 if isinstance(x, Changed) else 5)).isoformat(), **({'answer': r['answer']} if isinstance(x, Changed) else {})} if n < c['tries'] else {}
        mark(e['id'], {'at': dt.datetime.now(dt.timezone.utc).isoformat(), 'n': 0, 'tries': n, 'error': str(x)[:300], **later})
        log.warning('режиссёр сцен, %s: %s', e['id'], x)
        return {'id': e['id'], 'error': str(x)[:300]}
    finally:
        _LOCK.release()
    if (info['n'] or info['pics']) and not e['reh']:        # репетиция — для Claude, Алексу о ней не пишем
        L = list(info['own'].values()) + (['картинки тем на «Дальше в выпуске»: %d' % len(info['pics'])] if info['pics'] else [])
        db.notify('🎬 Живые сцены в %s: %s\nСлова текста те же. Не нравится — напиши Claude «убери сцены».' % ('короткий' if e['v'] else 'длинный', '; '.join(L)), 'episode')
    return dict(info, id=e['id'])


def loop() -> None:
    time.sleep(90)
    while True:
        try:
            run_once()
        except Exception as e:  # noqa — режиссёр не должен ронять Студию
            log.warning('режиссёр сцен: %s', e)
        time.sleep(EVERY_SEC)
