"""Статистика · «20 выпусков» (29.12, задача 99). Алекс: «Я хочу каждый 20-й выпуск… обычным языком, чтобы я понимал».

Длинные выпуски направления по порядку выхода режутся на двадцатки: 1–20, 21–40… Экран показывает одну: кто что принёс (длинные на YouTube и
Facebook, шортсы из них), сколько зрителей остаётся через минуту и дальше, первая минута против просмотров, чем открыт выпуск, первые десять против
вторых, шортсы и все двадцать одной таблицей. Следующая полная двадцатка сама сравнивается с прошлой.

Числа считает код, $0. Правила — как у месячного пакета: медианы, одинаковый возраст (сутки, неделя), мало выпусков — сравнения нет, нет данных —
так и сказано. Выводы словами пишет Claude после разбора и кладёт через коннектор (twenty_tool, action='save') в studio_settings
'twenty:<направление>:<номер>': репозиторий открытый, тексту разбора в нём не место."""
import json
import logging
import random
import time

from . import config, cuts, db, mainstats, monthpack, stats, whatworks, ytdeep
from .monthpack import _med

log = logging.getLogger('studio.twenty')
SIZE = 20
MIN_N = 3                 # меньше трёх выпусков с любой стороны — не сравниваем
CACHE_S = 600
LEVELS = ('уверенно', 'похоже', 'пока непонятно')
_CACHE: dict = {}


def _items(did: str, ws: str) -> list:
    """Вышедшие длинные выпуски направления от первого к последнему: (когда вышел, запись)."""
    items, arch = monthpack._all_episodes(did, ws)
    return sorted(((monthpack._pub_at(it['row'], arch.get(it['row']['id'], {})), it) for _day, it in items), key=lambda x: (x[0], x[1]['row']['id']))


def _key(did: str, no: int) -> str:
    return f'twenty:{did}:{int(no)}'


def _text(did: str, no: int, ws: str) -> dict | None:
    t = db.get_setting(_key(did, no), None, ws)
    return t if isinstance(t, dict) and t.get('items') else None


# ---------- один выпуск ----------
def _left(curve: list, dur, sec: float) -> float | None:
    """Доля зрителей, дошедших до секунды sec. Точка кривой YouTube — КОНЕЦ куска (справка YouTube Analytics: exclusive end of the interval), а засчитан
    в кусок каждый, кто его застал: число точки — сколько дошло до НАЧАЛА куска. Поэтому кривая ставится на кусок раньше, иначе «через минуту» завышено
    на 13 секунд. Кривую, которая уже начинается с нуля, второй раз не двигаем."""
    if not curve or not dur or dur <= sec * 1.5:
        return None
    if len(curve) > 1 and curve[0][0] > 0:
        step = curve[1][0] - curve[0][0]
        curve = [[round(p[0] - step, 6), p[1]] for p in curve]
    return ytdeep.at_second(curve, dur, sec)


def _one(no: int, pub, it: dict, nums: dict, ws: str) -> dict:
    r, dests = it['row'], it.get('dests') or {}
    eid, n, meta = r['id'], nums.get(r['id']) or {}, r.get('meta') or {}
    try:
        s = ytdeep.summary(eid, ws, full=True, main_video=(dests.get('youtube') or {}).get('id') or r.get('youtube_id') or '')
    except Exception as e:   # noqa — один выпуск без глубоких чисел страницу не роняет
        log.warning('двадцатка, %s: %s', eid, e)
        s = {}
    snaps, lab, rt = s.get('snapshots') or {}, s.get('labels') or {}, s.get('retention') or {}
    curve, dur = rt.get('curve') or [], rt.get('duration') or 0
    now = {p['platform']: p.get('views') for p in stats._ep_platforms(dests, n)}
    ex = lambda p: (n.get(p) or {}).get('extra') or {}      # noqa: E731
    age = lambda a, p, k='views': ((snaps.get(a) or {}).get(p) or {}).get(k)      # noqa: E731
    return {'no': no, 'id': eid, 'title': stats._title(r), 'day': pub.date().isoformat(), 'deleted': r.get('status') == 'deleted', 'script_id': meta.get('script_id'),
            'yt': now.get('youtube'), 'fb': now.get('facebook'), 'th': now.get('threads'), 'yt_d1': age('d1', 'youtube'), 'yt_d7': age('d7', 'youtube'), 'fb_d1': age('d1', 'facebook'),
            'at60': _left(curve, dur, 60), 'at180': _left(curve, dur, 180), 'at600': _left(curve, dur, 600), 'avg_d7': age('d7', 'youtube', 'avg_s'), 'subs': ex('youtube').get('subs'), 'yt_min': ex('youtube').get('watch_min'),
            'fb_min': ex('facebook').get('watch_min'), 'coms_yt': (n.get('youtube') or {}).get('comments'), 'coms_fb': (n.get('facebook') or {}).get('comments'),
            'open': monthpack.open_kind(lab.get('opening'))}


def _sum(xs) -> float:
    return sum(x for x in xs if isinstance(x, (int, float)))


def _rows(part: list, first: int, nums: dict, ws: str) -> tuple:
    """Строки выпусков и их нарезки."""
    eps = [_one(first + i, pub, it, nums, ws) for i, (pub, it) in enumerate(part)]
    cost = monthpack._costs(eps)
    for e in eps:
        e['usd'] = cost.get(e['id'])
    cs = []
    try:
        by = cuts.for_episodes([it['row'] for _pub, it in part], ws)
        cs = [{**c, 'ep': e['no']} for e in eps for c in by.get(e['id']) or []]
    except Exception as e:   # noqa — без нарезок остальное всё равно показываем
        log.warning('двадцатка, нарезки: %s', e)
    return eps, cs


# ---------- числа ----------
def _who(eps: list, cs: list) -> list:
    """Кто что принёс: просмотры, часы, подписки на 1000 просмотров."""
    row = lambda key, name, n, views, minutes, subs, coms: {      # noqa: E731
        'key': key, 'name': name, 'n': n, 'views': int(views), 'hours': round(minutes / 60.0) if minutes else None, 'subs': int(subs) if subs is not None else None,
        'per1000': round(1000.0 * subs / views, 1) if subs is not None and views else None, 'coms': int(coms)}
    out = [row('yt', 'Длинные на YouTube', sum(e['yt'] is not None for e in eps), _sum(e['yt'] for e in eps), _sum(e['yt_min'] for e in eps), _sum(e['subs'] for e in eps),
               _sum(e['coms_yt'] for e in eps)),
           row('fb', 'Длинные на Facebook', sum(e['fb'] is not None for e in eps), _sum(e['fb'] for e in eps), _sum(e['fb_min'] for e in eps), None, _sum(e['coms_fb'] for e in eps)),
           row('cuts', 'Шортсы', len(cs), _sum(c['views'] for c in cs), _sum(c.get('watch_min') for c in cs), _sum(c.get('subs') for c in cs), _sum(c['comments'] for c in cs))]
    return [x for x in out if x['n']]


def _metrics(eps: list, cs: list, prev: list, pcs: list) -> list:
    """Восемь чисел двадцатки (шортсы — ролики, которые Студия режет из длинного: в коде — нарезки, cuts). Суммы сравниваются, только если выпусков поровну; медианы — от трёх с каждой стороны."""
    same = len(prev) == len(eps)
    M, fmt, ru = mainstats._metric, mainstats._fmt, mainstats._ru
    tot = lambda key, label, now, was, sub: {'key': key, 'label': label, 'unit': 'n', 'v': int(now), 'pp': False, 'n': len(eps), 'sub': sub,      # noqa: E731
                                             'was': int(was) if same and was else None, 'chg': round((now / was - 1) * 100) if same and was else None}
    views = lambda q: _sum(e['yt'] for e in q) + _sum(e['fb'] for e in q)      # noqa: E731
    hours = lambda q: (_sum(e['yt_min'] for e in q) + _sum(e['fb_min'] for e in q)) / 60.0      # noqa: E731
    pct = lambda q, k: [e[k] * 100 if e[k] is not None else None for e in q]      # noqa: E731
    yt, op = _sum(e['yt'] for e in eps), [c for c in cs if not c.get('closed')]
    subs, csub, cv = _sum(e['subs'] for e in eps), _sum(c.get('subs') for c in cs), _sum(c['views'] for c in cs)
    usd = _med(e['usd'] for e in eps)
    return [tot('views', 'Просмотры длинных', views(eps), views(prev), f'YouTube {fmt(yt)} · Facebook {fmt(_sum(e["fb"] for e in eps))}'),
            tot('hours', 'Часов длинные смотрели', hours(eps), hours(prev), f'YouTube {fmt(_sum(e["yt_min"] for e in eps) / 60)} · Facebook {fmt(_sum(e["fb_min"] for e in eps) / 60)}'),
            tot('cuts', 'Просмотры шортсов', cv, _sum(c['views'] for c in pcs), f'открыто {len(op)} из {len(cs)}' if cs else 'шортсов ещё нет'),
            tot('subs', 'Подписались с длинных', subs, _sum(e['subs'] for e in prev), (f'{ru(1000.0 * subs / yt, 1)} на 1000 просмотров' if yt else '') + (f', с шортсов {ru(1000.0 * csub / cv, 1)}' if cv else '')),
            M('d1', 'За первые сутки, YouTube', 'n', [e['yt_d1'] for e in eps], [e['yt_d1'] for e in prev], f'обычный выпуск · Facebook {fmt(_med(e["fb_d1"] for e in eps))}'),
            M('at60', 'Остались через минуту', 'pct', pct(eps, 'at60'), pct(prev, 'at60'), 'зрители YouTube', pp=True),
            M('at180', 'Остались через 3 минуты', 'pct', pct(eps, 'at180'), pct(prev, 'at180'), (lambda a: f'через 10 минут — {ru(a * 100)}\u00a0%' if a is not None else '')(_med(e['at600'] for e in eps)), pp=True),
            {'key': 'usd', 'label': 'Цена выпуска', 'unit': 'text', 'v': '$' + ru(usd, 2) if usd is not None else None, 'chg': None, 'was': None, 'pp': False, 'n': sum(e['usd'] is not None for e in eps),
             'sub': 'Claude, обычный выпуск'}]


def _minute(eps: list) -> dict | None:
    """Первая минута против просмотров за неделю: три группы по доле оставшихся и связь рангов."""
    have = sorted(((e['at60'], e['yt_d7']) for e in eps if e['at60'] is not None and e['yt_d7'] is not None), key=lambda x: -x[0])
    n = len(have)
    if n < 9:
        return None
    pc = lambda v: int(round(v * 100))      # noqa: E731
    k, m = n // 3, n - n // 3
    while k < m and pc(have[k][0]) == pc(have[k - 1][0]):      # одинаковые на вид доли — в одной группе, иначе «55–62» и «51–55»
        k += 1
    while m > k and pc(have[m][0]) == pc(have[m - 1][0]):
        m -= 1
    rows = [{'hi': pc(g[0][0]), 'lo': pc(g[-1][0]), 'n': len(g), 'v': int(_med(v for _a, v in g))} for g in (have[:k], have[k:m], have[m:]) if g]
    r = whatworks.spearman([a for a, _v in have], [v for _a, v in have], random.Random(f'twenty|{n}'), n=2000)
    rho, p = r or (0, 1)
    return {'rows': rows, 'n': n, 'rho': round(rho, 2), 'p': round(p, 4), 'level': LEVELS[0] if p <= .01 and n >= 12 and abs(rho) >= .6 else LEVELS[1] if p <= .05 else LEVELS[2]}


def _open(eps: list) -> dict | None:
    """Чем открыт выпуск: просмотры YouTube за неделю, от трёх с каждой стороны."""
    a, b = ([e['yt_d7'] for e in eps if e['open'] == k and e['yt_d7'] is not None] for k in (monthpack.OPEN_KINDS[1], monthpack.OPEN_KINDS[0]))
    if min(len(a), len(b)) < MIN_N:
        return None
    return {'event': int(_med(a)), 'strike': int(_med(b)), 'n_event': len(a), 'n_strike': len(b)}


def _halves(eps: list, cs: list) -> list:
    """Первые десять против остальных. Просмотры и среднее время — на одинаковый возраст: у старых выпусков набежало больше. dir: 1 — выросло, -1 — упало, 0 — так же (меньше 8 % или 2 пунктов), None — не оцениваем."""
    a, b = eps[:SIZE // 2], eps[SIZE // 2:]
    if len(b) < 5:
        return []
    side = lambda q: {e['no'] for e in q}      # noqa: E731
    ca, cb = ([c for c in cs if c['ep'] in side(q)] for q in (a, b))
    out = []

    def add(name, unit, x, y, judge=True):
        if x is None or y is None:
            return
        d = None if not judge else 0 if (abs(y - x) < 2 if unit == 'pct' else abs(y - x) < .08 * max(x, y, 1e-9)) else 1 if y > x else -1
        out.append({'name': name, 'unit': unit, 'a': int(x) if unit == 'n' else x, 'b': int(y) if unit == 'n' else y, 'dir': d})
    m = lambda q, k, f=1: (lambda v: round(v * f, 1) if v is not None else None)(_med(e[k] for e in q))      # noqa: E731
    for name, unit, k, f in (('Первые сутки, YouTube', 'n', 'yt_d1', 1), ('Первые сутки, Facebook', 'n', 'fb_d1', 1), ('Остались через минуту', 'pct', 'at60', 100),
                             ('Остались через 3 минуты', 'pct', 'at180', 100), ('Остались через 10 минут', 'pct', 'at600', 100), ('Смотрят в среднем', 'sec', 'avg_d7', 1)):
        add(name, unit, m(a, k, f), m(b, k, f))
    if cs:
        o = lambda q: sum(not c.get('closed') for c in q)      # noqa: E731
        out.append({'name': 'Открыто шортсов', 'unit': 'text', 'a': f'{o(ca)} из {len(ca)}', 'b': f'{o(cb)} из {len(cb)}', 'dir': None})
        add('Просмотры шортсов', 'n', int(_sum(c['views'] for c in ca)), int(_sum(c['views'] for c in cb)))
    add('Цена выпуска, $', 'usd', m(a, 'usd'), m(b, 'usd'), judge=False)
    for x in out:
        if x['unit'] == 'usd':      # цена — с копейками
            x['a'], x['b'] = (round(_med(e['usd'] for e in q), 2) for q in (a, b))
    return out


def _cut_card(cs: list) -> dict | None:
    op = sorted((c for c in cs if not c.get('closed') and c.get('views') is not None), key=lambda c: -c['views'])
    if not op:
        return None
    row = lambda c: {'title': _no_tags(c['title']) or c['item'], 'v': c['views'], 'ep': c['ep'], 'video_id': c.get('video_id') or ''}      # noqa: E731
    few = len(op) < 10
    return {'open': len(op), 'n': len(cs), 'median': int(_med(c['views'] for c in op)), 'pct': _med(c.get('avg_pct') for c in op),
            'best': [row(c) for c in (op if few else op[:5])], 'low': [] if few else [row(c) for c in op[-3:]]}


def _no_tags(t: str) -> str:
    return ' '.join(w for w in str(t or '').split() if not w.startswith('#'))


# ---------- экран ----------
def build(did: str = 'news', no: int = 0, ws: str = config.WORKSPACE) -> dict:
    """Двадцатка номер no (с единицы). 0 — последняя полная; полной ещё нет — та, что идёт."""
    did = str(did or 'news').strip()
    items = _items(did, ws)
    total = len(items)
    n_blocks = max(1, (total + SIZE - 1) // SIZE)
    blocks = []
    for i in range(n_blocks):
        part = items[i * SIZE:(i + 1) * SIZE]
        blocks.append({'no': i + 1, 'a': i * SIZE + 1, 'b': (i + 1) * SIZE, 'n': len(part), 'full': len(part) == SIZE,
                       'from': part[0][0].date().isoformat() if part else None, 'to': part[-1][0].date().isoformat() if part else None})
    no = int(no or 0)
    if no < 0 or no > n_blocks:
        raise LookupError(f'Двадцатки {no} ещё нет: выпусков {total}')
    no = no or max((b['no'] for b in blocks if b['full']), default=n_blocks)
    out = {'direction': did, 'size': SIZE, 'total': total, 'blocks': blocks, 'no': no, **{k: v for k, v in blocks[no - 1].items() if k != 'no'}}
    part = items[(no - 1) * SIZE:no * SIZE]
    if not part:
        return {**out, 'metrics': [], 'who': [], 'minute': None, 'open': None, 'halves': [], 'cuts': None, 'eps': []}
    nums = stats._nums(ws)
    eps, cs = _rows(part, (no - 1) * SIZE + 1, nums, ws)
    prev, pcs = _rows(items[(no - 2) * SIZE:(no - 1) * SIZE], (no - 2) * SIZE + 1, nums, ws) if no > 1 else ([], [])
    keep = ('no', 'id', 'title', 'day', 'deleted', 'yt', 'fb', 'th', 'at60', 'open')
    return {**out, 'metrics': _metrics(eps, cs, prev, pcs), 'who': _who(eps, cs), 'minute': _minute(eps), 'open': _open(eps), 'halves': _halves(eps, cs), 'cuts': _cut_card(cs),
            'eps': [{k: e[k] for k in keep} for e in eps]}


def page(did: str = 'news', no: int = 0, ws: str = config.WORKSPACE, fresh: bool = False) -> dict:
    """Экран «20 выпусков»: числа — кэш 10 минут, выводы словами — всегда свежие."""
    k, now = (ws, did, int(no or 0)), time.monotonic()
    if fresh or k not in _CACHE or now - _CACHE[k][0] >= CACHE_S:
        _CACHE[k] = (now, build(did, no, ws))
    d = _CACHE[k][1]
    return {**d, 'text': _text(d['direction'], d['no'], ws)}


# ---------- выводы словами ----------
def _clean(t, n: int) -> str:
    return ' '.join(str(t or '').split())[:n]


def save(did: str, no: int, text, actor: str = 'claude', ws: str = config.WORKSPACE) -> dict:
    """Выводы двадцатки: {title, at, items: [{fact, means, do, level}], now: [{text, who}], test: [строка], unknown}. Пустые items — убрать."""
    did, no = str(did or 'news').strip(), int(no or 0)
    if no < 1:
        raise ValueError('Номер двадцатки — с единицы')
    if isinstance(text, str):
        try:
            text = json.loads(text)
        except ValueError:
            raise ValueError('Выводы — в виде JSON: {"items": [{"fact", "means", "do", "level"}], "now", "test", "unknown"}')
    if not isinstance(text, dict):
        raise ValueError('Выводы — объект с полем items')
    items = []
    for x in (text.get('items') or [])[:30]:
        if not isinstance(x, dict) or not _clean(x.get('fact'), 200):
            raise ValueError('У каждого вывода нужна цифра словами: поле fact')
        lv = _clean(x.get('level'), 20).lower()
        if lv and lv not in LEVELS:
            raise ValueError('level — одно из: ' + ', '.join(LEVELS))
        items.append({'fact': _clean(x['fact'], 200), 'means': _clean(x.get('means'), 900), 'do': _clean(x.get('do'), 700), 'level': lv})
    out = {'title': _clean(text.get('title'), 120), 'at': _clean(text.get('at'), 10) or monthpack.today().isoformat(), 'items': items,
           'now': [{'text': _clean(x.get('text') if isinstance(x, dict) else x, 300), 'who': _clean(x.get('who') if isinstance(x, dict) else '', 40)} for x in (text.get('now') or [])[:12]],
           'test': [_clean(x, 300) for x in (text.get('test') or [])[:8]], 'unknown': _clean(text.get('unknown'), 900)}
    db.set_setting(_key(did, no), out if items else None, ws)
    db.audit(actor, 'twenty.save', {'direction': did, 'no': no, 'items': len(items)}, ws)
    return {'ok': True, 'direction': did, 'no': no, 'items': len(items)}
