"""Статистика · «Главное» (25.12, задача 85; Главный план 9.3 — «8 метрик вместо всего подряд»).

Первый экран «Статистики» и верх «Месяца»: восемь чисел направления за 7 или 30 дней (или за месяц) против такого же отрезка до них, лучшие и худшие
выпуски, до трёх выводов словами. Длинные и короткие — на одном экране, переключаются кнопкой; у коротких свои восемь чисел. Остальные вкладки
(площадки, YouTube подробно, речь, Telegram, конкуренты) — как были.

Считает код, $0. Правила — те же, что у месячного пакета (monthpack.RULES): медианы, одинаковый возраст (7-й день; для 7 дней — первые сутки),
меньше MIN_N выпусков в любом из двух отрезков — число есть, сравнения нет. Нет данных — так и написано, ноль не подставляем."""
import datetime as dt
import logging
import math
import random
import time

from . import config, db, monthpack
from .monthpack import _med

log = logging.getLogger('studio.mainstats')
MIN_N = 3
SURE, MAYBE = .05, .2            # как часто такая разница выходит случайно: реже — говорим прямо; до 0,2 — «похоже»; чаще — молчим
WINDOWS = (7, 30)
CACHE_S = 600
EVENING = monthpack.EVENING       # «днём» — до 18:00, «вечером» — после
_CACHE: dict = {}
VIEW_PL = {'youtube': 'YouTube', 'facebook': 'Facebook', 'threads': 'Threads', 'telegram': 'Telegram', 'instagram': 'Instagram'}


def _fmt(n) -> str:
    """1234 → «1,2 тыс.», 961 → «961»."""
    if n is None:
        return '—'
    n = float(n)
    if n >= 10000:
        return f'{n / 1000:.0f} тыс.'
    if n >= 1000:
        return f'{n / 1000:.1f} тыс.'.replace('.', ',', 1)
    return str(int(round(n)))


def _ru(x, nd=0) -> str:
    return f'{x:.{nd}f}'.replace('.', ',')


def _times(x) -> str:
    """Во сколько раз: 3.14 → «3,1 раза», 2 → «2 раза», 5 → «5 раз»."""
    s = _ru(x, 1 if x < 10 and round(x, 1) % 1 else 0)
    whole = ',' not in s
    return f"в {s} {'раз' if whole and int(s) % 10 not in (2, 3, 4) or whole and int(s) % 100 in (12, 13, 14) else 'раза'}"


def _plural(n: int, one: str, few: str, many: str) -> str:
    n = abs(int(n))
    return one if n % 10 == 1 and n % 100 != 11 else few if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else many


def is_vertical(did: str, ws: str = config.WORKSPACE) -> bool:
    r = db.q1("SELECT to_jsonb(studio_directions)->>'format' AS f FROM studio_directions WHERE workspace_id = %s AND id = %s", (ws, did))
    return (r or {}).get('f') == 'vertical'


# ---------- строка на выпуск: только то, что нужно восьми числам ----------
def _rows(did: str, since: dt.date, ws: str) -> list:
    from . import stats, ytdeep
    items, arch = monthpack._all_episodes(did, ws)
    nums, out = stats._nums(ws), []
    for day, it in items:
        if day < since:
            continue
        r, dests = it['row'], it.get('dests') or {}
        eid, n, meta = r['id'], nums.get(r['id']) or {}, r.get('meta') or {}
        pub = monthpack._pub_at(r, arch.get(eid, {}))
        o = {'id': eid, 'title': stats._title(r), 'day': day, 'hour': pub.hour if pub else None, 'deleted': r.get('status') == 'deleted',
             'now': {p['platform']: p.get('views') for p in stats._ep_platforms(dests, n)}}
        try:
            s = ytdeep.summary(eid, ws, full=True, main_video=(dests.get('youtube') or {}).get('id') or r.get('youtube_id') or '')
        except Exception as e:   # noqa — один выпуск без глубоких чисел страницу не роняет
            log.warning('главное, %s: %s', eid, e)
            s = {}
        snaps, lab = s.get('snapshots') or {}, s.get('labels') or {}
        o['open'] = monthpack.open_kind(lab.get('opening'))
        o['d1'], o['d7'] = ({p: v.get('views') for p, v in (snaps.get(a) or {}).items()} for a in ('d1', 'd7'))
        yt = {**((n.get('youtube') or {}).get('extra') or {}), **{k: v for k, v in ((snaps.get('d7') or {}).get('youtube') or {}).items() if v is not None}}
        o.update(avg_s=yt.get('avg_s'), avg_pct=yt.get('avg_pct'), subs=yt.get('subs'))
        rt = s.get('retention') or {}
        curve, dur = rt.get('curve') or [], rt.get('duration') or 0
        o['dur'] = (meta.get('v_result') or {}).get('duration') or (lab.get('minutes') or 0) * 60 or dur or None
        o['at30'] = rt.get('at30s')
        o['at120'] = ytdeep.at_second(curve, dur, 120) if dur > 180 else None
        rc = (s.get('reach') or {}).get('week1') or {}
        o['ctr'] = rc.get('ctr') if rc.get('ctr') is not None else (s.get('reach') or {}).get('ctr')
        o['traffic'] = {x['name']: x['share'] for x in (s.get('traffic') or {}).get('list') or []}
        fb = (n.get('facebook') or {}).get('extra') or {}
        o['fb_pct'] = round(100.0 * fb['avg_s'] / o['dur'], 1) if isinstance(fb.get('avg_s'), (int, float)) and o['dur'] else None
        pl = [v for p, v in n.items() if p != 'threads' and p in dests]
        o['views_all'] = sum(v['views'] for v in pl if isinstance(v.get('views'), int))
        o['coms'] = sum(int(v.get('comments') or 0) for v in pl)
        o['react'] = o['coms'] + sum(int(v.get('likes') or 0) + int((v.get('extra') or {}).get('shares') or 0) for v in pl)
        out.append(o)
    return out


# ---------- числа ----------
def _metric(key: str, label: str, unit: str, cur: list, prev: list, sub: str = '', pp: bool = False, total: bool = False, v=None) -> dict:
    """unit: n — штуки, sec — секунды, pct — проценты, x1000 — на тысячу, text — готовая строка в v. pp — разница в процентных пунктах, иначе в процентах."""
    c, p = [x for x in cur if x is not None], [x for x in prev if x is not None]
    val = v if v is not None else (sum(c) if total and c else _med(c))
    was = sum(p) if total and p else _med(p)
    chg = None
    if v is None and len(c) >= MIN_N and len(p) >= MIN_N and val is not None and was is not None and (pp or was):
        chg = round(val - was, 1) if pp else round((val / was - 1) * 100)
    return {'key': key, 'label': label, 'unit': unit, 'v': val, 'was': was if chg is not None else None, 'chg': chg, 'pp': pp, 'n': len(c), 'sub': sub}


def _per1000(rows: list, k: str):
    v = sum(e['views_all'] for e in rows)
    return round(1000.0 * sum(e[k] for e in rows) / v, 1) if v else None


def _days(rows: list, d0: dt.date, d1: dt.date, what: str) -> dict:
    total, have = (d1 - d0).days + 1, len({e['day'] for e in rows})
    miss = total - have
    return {'key': 'days', 'label': 'Дни с выпуском' if what == 'long' else 'Дни с коротким', 'unit': 'text', 'v': f'{have} из {total}', 'chg': None, 'pp': False, 'was': None,
            'n': have, 'sub': 'без пропусков' if not miss else f"{_plural(miss, 'пропущен', 'пропущено', 'пропущено')} {miss}"}


def _plat_sub(rows: list, age: str, skip: str = 'youtube') -> str:
    out = []
    for p in ('youtube', 'facebook', 'threads', 'telegram', 'instagram'):
        m = _med([e[age].get(p) for e in rows]) if p != skip else None
        if m and m >= 5:
            out.append(f'{VIEW_PL[p]} {_fmt(m)}')
    return ' · '.join(out[:3])


def _long(cur: list, prev: list, d0: dt.date, d1: dt.date, age: str) -> list:
    yt = lambda rows: [e[age].get('youtube') for e in rows]      # noqa: E731
    a120, ap = _med([e['at120'] for e in cur]), _med([e['avg_pct'] for e in cur])
    out = [_metric('views', 'Просмотры за первую неделю' if age == 'd7' else 'Просмотры за первые сутки', 'n', yt(cur), yt(prev),
                   'YouTube, обычный выпуск' + (' · ' + _plat_sub(cur, age) if _plat_sub(cur, age) else '')),
           _metric('watch', 'Смотрят в среднем', 'sec', [e['avg_s'] for e in cur], [e['avg_s'] for e in prev], f'{_ru(ap)} % выпуска' if ap is not None else ''),
           _metric('at30', 'Остались через 30 секунд', 'pct', [e['at30'] and e['at30'] * 100 for e in cur], [e['at30'] and e['at30'] * 100 for e in prev],
                   f'через 2 минуты — {_ru(a120 * 100)} %' if a120 is not None else '', pp=True)]
    ctr = _metric('ctr', 'Нажимают на обложку', 'pct', [e['ctr'] and e['ctr'] * 100 for e in cur], [e['ctr'] and e['ctr'] * 100 for e in prev], 'из тех, кому YouTube её показал', pp=True)
    if ctr['v'] is None:
        ctr['sub'] = 'нужен вход Google'
    out.append(ctr)
    vy = sum(e['now'].get('youtube') or 0 for e in cur if e['subs'] is not None)
    subs = _metric('subs', 'Подписались с выпусков', 'n', [e['subs'] for e in cur], [e['subs'] for e in prev], total=True)
    subs['sub'] = f"{_ru(1000.0 * subs['v'] / vy, 1)} на 1000 просмотров" if subs['v'] is not None and vy else ''
    out.append(subs)
    names = {k for e in cur for k in e['traffic']}
    src = sorted(((_med([e['traffic'].get(k, 0) for e in cur if e['traffic']]) or 0, k) for k in names), reverse=True)
    top = src[0] if src and src[0][0] else None
    out.append(_metric('traffic', 'Откуда приходят', 'text', [1 for e in cur if e['traffic']], [], ' · '.join(f'{k} {_ru(v * 100)} %' for v, k in src[1:3] if v >= .01),
                       v=f'{top[1]} {_ru(top[0] * 100)} %' if top else None))
    k = _open(cur + prev, age)     # 25.12: чем открыт выпуск; мало данных — время выхода, как раньше
    if k:
        out.append(_metric('open', 'С чего начинать выпуск', 'text', [1] * k['n'], [], k['sub'], v=k['v']))
    else:
        t = _time(cur + prev, age)
        out.append(_metric('time', 'Когда выходить', 'text', [1] * (t['n'] if t else 0), [], t['sub'] if t else 'мало выпусков, чтобы сравнить время', v=t['v'] if t else None))
    return out + [_days(cur, d0, d1, 'long')]


def _short(cur: list, prev: list, d0: dt.date, d1: dt.date, age: str, long_rows: list, clicks: dict, go_on: bool) -> list:
    tot = lambda e, a: (sum(v for p, v in e[a].items() if p != 'threads' and v) or None) if e[a] else None      # noqa: E731
    fb = _med([e['fb_pct'] for e in cur])
    r1000 = lambda k, rows: [_per1000([e], k) for e in rows]      # noqa: E731
    lr, lc = _med(r1000('react', long_rows)), _med(r1000('coms', long_rows))
    people = sum((clicks.get(e['id']) or {}).get('people', 0) for e in cur)
    va = sum(e['views_all'] for e in cur)
    subs = _metric('subs', 'Подписались с роликов', 'n', [e['subs'] for e in cur], [e['subs'] for e in prev], total=True)
    subs['sub'] = f"{_ru(1000.0 * subs['v'] / va, 1)} на 1000 просмотров" if subs['v'] is not None and va else ''
    out = [_metric('views', 'Просмотры за первую неделю' if age == 'd7' else 'Просмотры за первые сутки', 'n', [tot(e, age) for e in cur], [tot(e, age) for e in prev],
                   _plat_sub(cur, age, '') or 'все площадки, обычный ролик'),
           _metric('pct', 'Досматривают', 'pct', [e['avg_pct'] for e in cur], [e['avg_pct'] for e in prev], 'YouTube' + (f' · Facebook {_ru(fb)} %' if fb is not None else ''), pp=True),
           _metric('react', 'Реакций на 1000 просмотров', 'x1000', r1000('react', cur), r1000('react', prev), f'у длинных {_ru(lr, 1)}' if lr is not None else ''),
           _metric('coms', 'Комментариев на 1000', 'x1000', r1000('coms', cur), r1000('coms', prev), f'у длинных {_ru(lc, 1)}' if lc is not None else ''),
           subs,
           _metric('clicks', 'Перешли в длинный', 'n', [], [], (f'{_ru(1000.0 * people / va, 1)} на 1000 просмотров' if va else '') if go_on else 'счёт переходов выключен', v=people if go_on else None),
           _metric('d1', 'Просмотры за первые сутки' if age == 'd7' else 'Просмотры за первую неделю', 'n', [tot(e, 'd1' if age == 'd7' else 'd7') for e in cur], [], 'все площадки, кроме Threads')]
    return out + [_days(cur, d0, d1, 'short')]


def _chance(groups: list, n: int = 2000) -> tuple:
    """Две стороны внутри каждой группы (groups — [(значения одной стороны, значения другой)]) → (во сколько раз первая больше второй, как часто такая же
    разница выходит случайно, когда стороны раздают наугад внутри той же группы). «Во сколько раз» — по медианам; случайность — по местам (1-й, 2-й…):
    просмотры прыгают в десятки раз, и один выстреливший выпуск не должен решать за всех."""
    from .whatworks import _ranks
    G, lx, ly = [], [], []
    for x, y in groups:
        mid = _med([math.log(max(1, v)) for v in (*x, *y)])
        lx += [math.log(max(1, v)) - mid for v in x]
        ly += [math.log(max(1, v)) - mid for v in y]
        G.append((_ranks([*x, *y]), len(x)))
    diff = lambda q: sum(sum(r[:k]) - k * (len(r) - 1) / 2 for r, k in q)      # noqa: E731 — места считаются с нуля
    real, rnd, hit = diff(G), random.Random('chance|%d' % len(lx + ly)), 0
    for _ in range(n):
        q = []
        for r, k in G:
            z = list(r)
            rnd.shuffle(z)
            q.append((z, k))
        hit += abs(diff(q)) >= abs(real) - 1e-9
    return math.exp(_med(lx) - _med(ly)), (hit + 1) / (n + 1)


def _open(rows: list, age: str) -> dict | None:
    """Чем открыт выпуск (25.12): событие с последствиями против сводки ударов и погибших. Медианы YouTube, по MIN_N выпусков с каждой стороны.
    02.01.27: рядом — насколько верить (p): разница в 2,5 раза на семи выпусках против одиннадцати бывает и случайной."""
    st, ev = ([e[age].get('youtube') for e in rows if e.get('open') == k and e[age].get('youtube') is not None] for k in monthpack.OPEN_KINDS)
    if len(st) < MIN_N or len(ev) < MIN_N:
        return None
    a, b = _med(ev), _med(st)
    best, x = (True, a / b if b else 0) if a >= b else (False, b / a if a else 0)
    p = _chance([(ev, st)])[1]
    what = 'с события' if best else 'со сводки ударов'
    return {'event': a, 'strike': b, 'x': x, 'p': round(p, 3), 'best_event': best, 'n': len(st) + len(ev),
            'v': 'Без разницы' if x < 1.3 else what[:1].upper() + what[1:] if p <= SURE else 'Похоже, ' + what if p <= MAYBE else 'Пока непонятно',
            'sub': f'событие — {_fmt(a)}, сводка ударов — {_fmt(b)}'}


def _time(rows: list, age: str) -> dict | None:
    """Днём (до 18:00) против вечера. 02.01.27 (задача 101): сравниваем только внутри одного вида выпуска (событие с событиями, сводка со сводками) и только
    там, где по MIN_N выпусков с каждой стороны. Раньше проверялось, что такой вид есть, а сравнивалось всё подряд — и экран писал «до 18:00 набирают в
    3,1 раза больше»: днём выходили события, вечером сводки. Внутри сводок вечер был даже сильнее (428 против 219). Случайная разница — «пока непонятно»."""
    have = [(e.get('open') or '', e['hour'] < EVENING, e[age].get('youtube')) for e in rows if e['hour'] is not None and e[age].get('youtube') is not None]
    side = lambda b, k=None: [v for o, d, v in have if d == b and (k is None or o == k)]      # noqa: E731
    day, eve = side(True), side(False)
    if len(day) < MIN_N or len(eve) < MIN_N:
        return None
    fair = [k for k in sorted({o for o, _d, _v in have}) if min(len(side(True, k)), len(side(False, k))) >= MIN_N]
    out = {'day': _med(day), 'eve': _med(eve), 'n': len(have), 'x': 0, 'p': 1, 'best_day': _med(day) >= _med(eve), 'v': 'Пока непонятно'}
    if not fair:
        return dict(out, sub=f"{_fmt(out['day'])} днём, {_fmt(out['eve'])} вечером, но темы в это время были разные")
    r, p = _chance([(side(True, k), side(False, k)) for k in fair])
    d, v = (_med([x for k in fair for x in side(b, k)]) for b in (True, False))
    best, x = r >= 1, max(r, 1 / r)
    only = f'{fair[0]}: ' if len(fair) == 1 and fair[0] else ''
    out.update(day=d, eve=v, p=round(p, 3), best_day=best, sub=f'{only}{_fmt(d)} днём, {_fmt(v)} вечером')
    if x < 1.3:
        return dict(out, v='Без разницы')
    if p > SURE:
        return dict(out, sub=out['sub'] + ' — может быть случайность')
    return dict(out, x=x, v=f"{'До' if best else 'После'} {EVENING}:00")


# ---------- выводы словами: не больше трёх, только из чисел выше ----------
def _say(vert: bool, cur: list, prev: list, ms: dict, age: str, miss: int, total: int) -> list:
    out = []
    v = ms['views']
    if v['chg'] is not None and abs(v['chg']) >= 25:
        r = (v['v'] / v['was']) if v['chg'] > 0 else (v['was'] / v['v'] if v['v'] else 0)
        if r:
            out.append(f"Просмотры {'выросли' if v['chg'] > 0 else 'упали'} {_times(r)}: {_fmt(v['v'])} против {_fmt(v['was'])}.")
    if not vert:
        k = _open(cur + prev, age)
        if k and k['x'] >= 1.5 and k['p'] <= MAYBE:
            out.append(('' if k['p'] <= SURE else 'Похоже, но пока не точно: ') + f"{'В' if k['p'] <= SURE else 'в'}ыпуски, которые открывает {'событие' if k['best_event'] else 'сводка ударов'}, "
                       f"набирают {_times(k['x'])} больше: {k['sub']}.")
        t = _time(cur + prev, age)
        if t and t['x'] >= 1.5:
            out.append(f"Выпуски, вышедшие {'до' if t['best_day'] else 'после'} {EVENING}:00, набирают {_times(t['x'])} больше: {t['sub']}.")
        a30, a120 = ms['at30']['v'], _med([e['at120'] for e in cur])
        if a30 is not None and a120 is not None and a120 < .6:
            out.append(f'К 30-й секунде уходит {_ru(100 - a30)} % зрителей, ко 2-й минуте — {_ru(100 - a120 * 100)} %.')
    else:
        p = ms['pct']['v']
        if p is not None and ms['pct']['n'] >= MIN_N:
            out.append(f'Досматривают {_ru(p)} %: ' + ('хорошо, можно пробовать длиннее.' if p >= 70 else 'ниже половины — сильнее первая секунда и крючок.' if p < 50 else 'в норме.'))
    if miss and miss * 3 >= total:
        out.append(f"Без {'короткого' if vert else 'выпуска'} {miss} {_plural(miss, 'день', 'дня', 'дней')} из {total}.")
    return out[:3]


def _best(cur: list, vert: bool, age: str) -> dict:
    val = (lambda e: sum(v for p, v in e[age].items() if p != 'threads' and v) or None) if vert else (lambda e: e[age].get('youtube'))
    have = sorted(((val(e), e) for e in cur if val(e) is not None), key=lambda x: -x[0])
    med = _med([v for v, _ in have])
    row = lambda v, e: {'id': e['id'], 'title': e['title'], 'day': e['day'].isoformat(), 'v': v, 'x': round(v / med, 1) if med else None, 'deleted': e['deleted']}      # noqa: E731
    if len(have) < 6:
        return {'all': [row(*x) for x in have], 'best': [], 'worst': []}
    return {'all': [], 'best': [row(*x) for x in have[:3]], 'worst': [row(*x) for x in have[-3:][::-1]]}


def _next_short(did: str, ws: str) -> dict | None:
    """Коротких ещё не было: сегодняшний сценарий, который можно снять прямо сейчас."""
    from . import shorts
    for r in db.q("SELECT id, status, script, created_at FROM k_episodes WHERE direction_id = %s AND mode <> 'vrec' AND status IN ('script_ready', 'inserts_ready') "
                  "AND created_at > now() - interval '36 hours' ORDER BY created_at DESC LIMIT 5", (did,)) if db.table_exists('k_episodes') else []:
        if not shorts.is_rehearsal(r.get('script')):
            return {'id': r['id'], 'title': (r.get('script') or {}).get('title') or r['id'], 'at': r['created_at'].isoformat()}
    return None


def build(did: str, d0: dt.date, d1: dt.date, ws: str = config.WORKSPACE, age: str = 'd7') -> dict:
    """Восемь чисел за d0…d1 против такого же отрезка до d0."""
    today = monthpack.today()
    d1 = min(d1, today)
    n = (d1 - d0).days + 1
    p0, vert = d0 - dt.timedelta(days=n), is_vertical(did, ws)
    rows = _rows(did, p0, ws)
    cur, prev = [e for e in rows if d0 <= e['day'] <= d1], [e for e in rows if p0 <= e['day'] < d0]
    if vert:
        from . import shorts
        d = db.q1("SELECT to_jsonb(studio_directions)->>'fx_v_go' AS go FROM studio_directions WHERE workspace_id = %s AND id = %s", (ws, did)) or {}
        long_rows = [e for e in _rows(shorts.PARENT, d0, ws) if e['day'] <= d1] if cur else []
        ms = _short(cur, prev, d0, d1, age, long_rows, shorts._clicks([e['id'] for e in cur], ws) if cur else {}, str(d.get('go')).lower() == 'true')
    else:
        ms = _long(cur, prev, d0, d1, age)
    by, have = {m['key']: m for m in ms}, len({e['day'] for e in cur})
    out = {'direction': did, 'vertical': vert, 'from': d0.isoformat(), 'to': d1.isoformat(), 'days': n, 'age': age, 'episodes': len(cur), 'before': len(prev),
           'metrics': ms, 'say': _say(vert, cur, prev, by, age, n - have, n) if cur else [], **_best(cur, vert, age)}
    if vert and not cur:
        out['next'] = _next_short(did, ws)
    from . import shorts as _sh
    if vert or did == _sh.PARENT:
        try:
            out['together'] = together(d0, d1, ws)
        except Exception as e:   # noqa — сумма — дополнение, восемь чисел важнее
            log.warning('длинные и короткие вместе: %s', e)
    return out


# ---------- длинные, короткие и нарезки вместе (29.12, Алекс: «суммарно записывай — и короткие по 3 минуты, и длинные по 20») ----------
TOGETHER = (('long', 'Длинные'), ('short', 'Короткие'), ('cuts', 'Нарезки из длинных'), ('all', 'Вместе'))
VIDEO_PL = ('youtube', 'facebook', 'instagram', 'telegram')      # просмотры ролика; Threads — просмотры постов, их считаем отдельно


def _zero() -> dict:
    return {'n': 0, 'views': 0, 'likes': 0, 'comments': 0, 'shares': 0, 'subs': 0, **{p: 0 for p in VIDEO_PL}}


def _plus(a: dict, b: dict) -> None:
    for k in _zero():
        a[k] += b.get(k) or 0


def together(d0: dt.date, d1: dt.date, ws: str = config.WORKSPACE) -> dict | None:
    """Всё, что вышло за d0…d1: длинные, короткие новости и нарезки из длинных — сколько роликов, просмотров, лайков, комментариев, подписок;
    сумма и по дням. Просмотры — набранные к этой минуте. Нарезок нет в «числах выпусков» площадок — их ведёт cuts.py."""
    from . import cuts, shorts, stats
    vert = [r['id'] for r in db.q("SELECT id FROM studio_directions WHERE workspace_id = %s AND to_jsonb(studio_directions)->>'format' = 'vertical'", (ws,))]
    nums, tot, days, closed, threads = stats._nums(ws), {k: _zero() for k, _ in TOGETHER}, {}, 0, 0
    main = []
    for did in [shorts.PARENT] + vert:
        kind = 'short' if did in vert else 'long'
        for day, it in monthpack._all_episodes(did, ws)[0]:
            if not d0 <= day <= d1:
                continue
            r, dests, n = it['row'], it.get('dests') or {}, nums.get(it['row']['id']) or {}
            x = _zero()
            x['n'] = 1
            for p in VIDEO_PL:
                v = n.get(p) or {}
                if p not in dests or not v:
                    continue
                x[p] = int(v.get('views') or 0)
                x['views'] += x[p]
                x['likes'] += int(v.get('likes') or 0)
                x['comments'] += int(v.get('comments') or 0)
                x['shares'] += int((v.get('extra') or {}).get('shares') or 0)
            x['subs'] = int((((n.get('youtube') or {}).get('extra')) or {}).get('subs') or 0)
            th = int((n.get('threads') or {}).get('views') or 0) if 'threads' in dests else 0
            threads += th
            row = days.setdefault(day, {k: _zero() for k, _ in TOGETHER})
            _plus(tot[kind], x)
            _plus(row[kind], x)
            if kind == 'long':
                main.append((day, r))
    try:
        by = cuts.for_episodes([r for _d, r in main], ws)
        for day, r in main:
            for c in by.get(r['id']) or []:
                x = {**_zero(), 'n': 1, 'views': c.get('views') or 0, 'youtube': c.get('views') or 0, 'likes': c.get('likes') or 0, 'comments': c.get('comments') or 0,
                     'shares': int(c.get('shares') or 0), 'subs': int(c.get('subs') or 0)}
                closed += 1 if c.get('closed') else 0
                _plus(tot['cuts'], x)
                _plus(days[day]['cuts'], x)
    except Exception as e:   # noqa — без нарезок остальное всё равно показываем
        log.warning('нарезки в сумме: %s', e)
    if not days:
        return None
    for t in [tot] + list(days.values()):
        for k in ('long', 'short', 'cuts'):
            _plus(t['all'], t[k])
    median = None
    try:
        fd = cuts.first_day([r['id'] for _d, r in main], ws)
        median = int(_med(fd)) if len(fd) >= MIN_N else None
    except Exception as e:   # noqa
        log.warning('медиана нарезок: %s', e)
    say, a = [], tot['all']
    if a['views']:
        top = max(('long', 'short', 'cuts'), key=lambda k: tot[k]['views'])
        nm = {'long': 'длинные', 'short': 'короткие', 'cuts': 'нарезки'}[top]
        say.append(f"Больше всего просмотров дают {nm}: {_fmt(tot[top]['views'])} из {_fmt(a['views'])}".rstrip('.') + '.')      # «49 тыс.» уже с точкой
    if closed and median:
        say.append(f'Закрытых нарезок: {closed}. Открытая набирает за сутки около {_fmt(median)}'.rstrip('.') + '.')
    return {'from': d0.isoformat(), 'to': d1.isoformat(), 'rows': [{'key': k, 'name': nm, **tot[k]} for k, nm in TOGETHER], 'threads': threads, 'closed': closed,
            'cut_median': median, 'say': say, 'days': [{'day': d.isoformat(), **days[d]} for d in sorted(days, reverse=True)]}


def dirs(ws: str = config.WORKSPACE) -> list:
    """Кнопки направлений: у кого есть выпуски; короткие — всегда, рядом с новостями."""
    from . import stats
    have = {d['id']: d for d in stats.directions(ws)['directions']}
    out = []
    for r in db.q("SELECT id, name, to_jsonb(studio_directions)->>'format' AS f, to_jsonb(studio_directions)->>'enabled' AS en FROM studio_directions WHERE workspace_id = %s", (ws,)):
        v = r['f'] == 'vertical'
        if r['id'] in have or (v and str(r['en']).lower() in ('true', 'none')):
            out.append({'id': r['id'], 'name': r['name'], 'vertical': v, 'n': (have.get(r['id']) or {}).get('episodes_n', 0)})
    return sorted(out, key=lambda d: (d['id'] != 'news', not (d['vertical'] and d['id'] == 'short_day'), d['vertical'], d['name']))


def page(did: str = 'news', days: int = 30, ws: str = config.WORKSPACE, fresh: bool = False) -> dict:
    """Экран «Главное»: направление + кнопки. Кэш 10 минут — числа площадок всё равно обновляются раз в час."""
    days = days if days in WINDOWS else 30
    k, now = (ws, did, days), time.monotonic()
    if not fresh and k in _CACHE and now - _CACHE[k][0] < CACHE_S:
        return _CACHE[k][1]
    today = monthpack.today()
    out = {**build(did, today - dt.timedelta(days=days - 1), today, ws, 'd1' if days == 7 else 'd7'), 'dirs': dirs(ws), 'window': days, 'windows': list(WINDOWS)}
    _CACHE[k] = (now, out)
    return out


def month(did: str, m: str = '', ws: str = config.WORKSPACE) -> dict:
    """Те же восемь чисел за календарный месяц — верх экрана «Месяц»."""
    m, d0, d1 = monthpack.month_range(m)
    k, now = (ws, did, m), time.monotonic()
    if k in _CACHE and now - _CACHE[k][0] < CACHE_S:
        return _CACHE[k][1]
    out = build(did, d0, d1, ws)
    _CACHE[k] = (now, out)
    return out
