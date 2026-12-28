"""spec.py — шаблоны, которым мало одной цифры: опрос, хроника, сравнение, схема, несколько точек, погода, энергетика, граница, график, наука
(28.12.2026, задача 94; слово Алекса: «чтобы все эти 27 шаблонов работали с новым выпуском»).

Заказ сцены — поле scene у вставки сценария: {"t": имя, …}. Пишет его сценарист, Claude руками — или auto() сам находит в словах: «Дачич — 8,51 %»,
«Харьковская и Одесская области без света», «в Киеве минус 12, во Львове минус 7», «50 → 465», «взрывы в Киеве, Одессе и Харькове».
Проверка строгая (clean): лишнее, длинное, без чисел, незнакомое место — None, и вставка остаётся прежней карточкой. Ничего сверх сказанного.
Моменты — на слова: событие хроники загорается, когда ведущий называет дату, столбик опроса — на его проценте.

clean(q) → заказ с проверенными полями или None;  scene(q, said, kick) → (сцена, секунды, рисовать, моменты, с какой секунды) — как у sceny.scene."""
import re

NAMES = {'poll': 'percent', 'compare': 'compare', 'time': 'time', 'steps': 'steps', 'points': 'map', 'weather': 'map', 'energy': 'map', 'border': 'map', 'growth': 'growth',
         'scale': 'scale', 'orbit': 'orbit', 'atom': 'atom', 'cut': 'cut', 'person': 'person', 'doc': 'doc', 'before': 'ba'}
PICS = {'person': ('photo',), 'doc': ('photo',), 'before': ('a', 'b')}      # чьи картинки нужны сцене: метки вставок этого же выпуска (файлы подставит sceny, готовит pics.py)
PLANETS = {'луна': 0, 'земля': 1, 'нептун': 2, 'юпитер': 3}


def line(t, n, need=True):
    """Строка не длиннее n; длиннее или пустая — ошибка (ValueError): обрезанная подпись хуже карточки."""
    t = re.sub(r'\s+', ' ', str(t if t is not None else '')).strip(' .,;:—–')
    if len(t) > n or need and not t:
        raise ValueError('подпись: %s' % (t[:40] or 'пусто'))
    return t or None


def num(v, lo=None, hi=None):
    x = float(re.sub(r'[\s\u00a0%°+]', '', str(v)).replace('−', '-').replace(',', '.'))
    if lo is not None and x < lo or hi is not None and x > hi:
        raise ValueError('число %s' % v)
    return x


def dec(v):
    m = re.search(r'[.,](\d+)', str(v).strip())
    return min(2, len(m.group(1).rstrip('0'))) if m else 0


def town(name):
    """Город или страна по имени: (как написать, долгота, широта, страна) — из того же справочника, что у «Перелёта»."""
    import places
    C = [x for x in places.scan(str(name)) if x[1] in ('city', 'country', 'region')]
    if len(C) != 1:
        raise ValueError('место: %s' % name)
    t = C[0]
    return str(name).strip(), float(t[3]), float(t[4]), t[5]


def regions(a2='UA'):
    from lib import data
    return [r['n'] for r in data('admin1') if r['a2'] == a2]


def region(name, a2='UA'):
    k = re.sub(r'\s*обл.*$', '', str(name).strip(), flags=re.I).lower().replace('ё', 'е')
    R = [r for r in regions(a2) if r.lower().replace('ё', 'е')[:max(5, len(k) - 2)] == k[:max(5, len(k) - 2)]]
    if len(k) < 4 or len(R) != 1:
        raise ValueError('область: %s' % name)
    return R[0]


def mark(v):
    m = re.fullmatch(r'\[?(\d{1,4})\]?', str(v if v is not None else '').strip())
    if not m:
        raise ValueError('метка: %s' % v)
    return m.group(1)


def pairs(q, lo, hi, key='items'):
    I = [tuple(x) for x in q.get(key) or [] if isinstance(x, (list, tuple)) and len(x) >= 2]
    if not lo <= len(I) <= hi or len(I) != len(q.get(key) or []):
        raise ValueError('строк: %d' % len(I))
    return I


def clean(q):
    """Заказ с проверенными полями — или None."""
    try:
        t = str((q or {}).get('t') or '')
        r = {'t': t, 'title': line(q.get('title'), 46, False), 'kick': line(q.get('kick'), 22, False)}
        if t == 'poll':
            I = [(line(a, 22), num(b, 0, 100), dec(b)) for a, b, *_ in pairs(q, 1, 4)]
            if sum(b for _, b, _ in I) > 100.6 and len(I) > 1 or not I[0][1]:
                return None
            return dict(r, items=[(a, b) for a, b, _ in I], dec=max(d for *_, d in I), cap=line(q.get('cap'), 40, False) or I[0][0], main=bool(q.get('main', True)))
        if t == 'compare':
            a, b = num(q.get('a'), 0), num(q.get('b'), 0)
            if not a or not b or max(a, b) / min(a, b) > 400:
                return None
            w = line(q.get('word'), 8, False) or ratio(a, b)
            return dict(r, a=a, b=b, an=line(q.get('an') or 'было', 22), bn=line(q.get('bn') or 'стало', 22), word=w, note=line(q.get('note') or 'разница', 24), dec=max(dec(q.get('a')), dec(q.get('b'))))
        if t == 'time':
            return dict(r, items=[(line(a, 10), line(b, 64)) for a, b, *_ in pairs(q, 2, 5)])
        if t == 'steps':
            return dict(r, items=[(line(a, 26), line(b, 56)) for a, b, *_ in pairs(q, 3, 5)])
        if t == 'points':
            I = [(*town(a), line(b, 26, False)) for a, b, *_ in pairs(q, 2, 6)]
            c = {x[3] for x in I}
            return dict(r, items=[(n, lo, la, s) for n, lo, la, _, s in I], cc=c.pop() if len(c) == 1 else None, title=r['title'] or line('На карте', 46))
        if t == 'weather':
            I = [(*town(a)[:3], int(round(num(b, -60, 60)))) for a, b, *_ in pairs(q, 2, 6)]
            return dict(r, items=I, title=r['title'] or 'Погода', sub=line(q.get('sub'), 40, False), wind=(num(q.get('wind', -155), -360, 360), num(q.get('force', .5), 0, 1)))
        if t == 'energy':
            off, part = [region(x) for x in q.get('off') or []], [region(x) for x in q.get('part') or []]
            if not 1 <= len(off) + len(part) <= 9 or set(off) & set(part):
                return None
            return dict(r, states={**{x: 'off' for x in off}, **{x: 'part' for x in part}}, title=r['title'] or 'Без света', sub=line(q.get('sub'), 40, False))
        if t == 'border':
            import maps
            a, b = str(q.get('a') or '').upper(), str(q.get('b') or '').upper()
            maps.shared(a, b)                            # нет общей границы — ошибка
            return dict(r, a=a, b=b, km=int(num(q['km'], 1, 9000)) if q.get('km') else None, cap=line(q.get('cap'), 40))
        if t == 'growth':
            I = [(line(a, 10), num(b)) for a, b, *_ in pairs(q, 4, 30)]
            Y = [b for _, b in I]
            if max(Y) <= min(Y):
                return None
            return dict(r, items=I, unit=line(q.get('unit'), 8, False) or '', base=num(q.get('base', 0 if min(Y) >= 0 and min(Y) < .6 * max(Y) else min(Y) - .15 * (max(Y) - min(Y)))), dec=max(dec(b) for _, b, *_ in q['items']))
        if t == 'scale':
            return dict(r, items=[(line(a, 14), num(b, 1), line(c, 30), PLANETS[str(a).strip().lower()]) for a, b, c, *_ in pairs(q, 2, 4)])
        if t == 'orbit':
            return dict(r, items=[(line(a, 14), line(b, 24)) for a, b, *_ in pairs(q, 1, 3)], h=num(q.get('km', 410), 100, 40000))
        if t == 'atom':
            sh = tuple(int(num(x, 1, 32)) for x in q.get('shells') or [])
            p, n = int(num(q.get('p'), 1, 118)), int(num(q.get('n'), 0, 180))
            return dict(r, name=line(q.get('name'), 14), p=p, n=n, shells=sh) if sum(sh) == p and len(sh) <= 7 else None
        if t == 'cut':
            return dict(r, items=[(line(a, 22), line(b, 26)) for a, b, *_ in pairs(q, 2, 4)])
        if t == 'person':
            I = [line(x, 44) for x in q.get('items') or []]
            return dict(r, photo=mark(q.get('photo')), name=line(q.get('name'), 30), role=line(q.get('role'), 64), items=I) if len(I) <= 3 else None
        if t == 'doc':
            return dict(r, photo=mark(q.get('photo')), cap=line(q.get('cap'), 40, False))
        if t == 'before':
            return dict(r, a=mark(q.get('a')), b=mark(q.get('b')), la=line(q.get('la') or 'Было', 12), lb=line(q.get('lb') or 'Стало', 12), la2=line(q.get('la2'), 26), lb2=line(q.get('lb2'), 26)) if mark(q.get('a')) != mark(q.get('b')) else None
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, StopIteration):
        pass
    return None


def ratio(a, b):
    """«×9», «+30%», «−12%» — во сколько раз или на сколько: простая арифметика двух сказанных чисел."""
    k = max(a, b) / min(a, b)
    if k >= 1.95:
        return '×' + (('%.1f' % k).rstrip('0').rstrip('.') if k < 10 else '%d' % round(k)).replace('.', ',')
    p = (b - a) / a * 100
    return ('+' if p > 0 else '−') + ('%d' % round(abs(p)) if abs(p) >= 1.5 else ('%.1f' % abs(p)).replace('.', ',')) + '%'


# ---------- заказ из самих слов ----------
PCT = re.compile(r'(?:[«"]([^»"]{2,22})[»"]|((?:[А-ЯЁ][а-яё]+[ -]){0,2}[А-ЯЁ][а-яё]+)|\b(за|против|не знают|не определились|воздержались))\s*[—–-]?\s*(\d{1,2}(?:[.,]\d+)?)\s?(?:%|процент)')
DARK = re.compile(r'без света|без электр|обесточ|отключен|блэкаут|свет\w* (?:нет|пропал)', re.I)
COLD = re.compile(r'градус|мороз|°|температур|потеплен|похолода|жар[аыу]', re.I)
PAIR = re.compile(r'^(?:с |было )?\D{0,2}?(\d[\d ]*(?:[.,]\d+)?)\s*(?:→|->|—>|=>|против|до|стало)\s*\D{0,2}?(\d[\d ]*(?:[.,]\d+)?)\s*([^\d]*)$')


def versus(x):
    """Выноска «50 → 465», «280 → 300 грн» — сравнение двух чисел; подпись выноски — заголовок."""
    m = PAIR.match(re.sub(r'[\u00a0\u202f]', ' ', str(x.get('label') or '')).strip())
    if not m or not x.get('sub'):
        return None
    u = m.group(3).strip()
    return {'t': 'compare', 'a': m.group(1), 'b': m.group(2), 'an': ('было, ' + u if u else 'было')[:22], 'bn': ('стало, ' + u if u else 'стало')[:22], 'title': x['sub']}


def auto(f, after='', story=''):
    """Что сказано вокруг метки → заказ (его ещё проверит clean) или None. f — данные вставки (sceny.facts), after — слова сразу после метки."""
    import places
    ph, now = str(f.get('phrase') or ''), ' '.join(str(f.get(k) or '') for k in ('before', 'phrase'))
    if f.get('kind') == 'number':
        m = re.search(r'(\d{1,2}(?:[.,]\d+)?)\s?%', str(f.get('number') or ''))
        if m:                                             # «у него 84,75%. Дачич — 8,51%, Карич — 4,19%»
            P = [((a or b or c).split()[-1] if b else (a or c), v) for a, b, c, v in PCT.findall(' '.join(re.split(r'(?<=[.!?])\s', after)[:2]))]
            lab = str(f.get('label') or '')
            if P and len(P) <= 3 and num(m.group(1)) + sum(num(v) for _, v in P) <= 100.6 and len({a for a, _ in P}) == len(P):
                return {'t': 'poll', 'items': [[lab[:22].strip(), m.group(1)]] + [[a, v] for a, v in P], 'cap': lab, 'main': False, 'kick': f.get('kicker') or ('Выборы' if re.search(r'выбор|голос|бюллет|тур', now, re.I) else 'Опрос' if re.search(r'опрос|опрош', now, re.I) else 'Проценты')}
    if f.get('kind') in ('number', 'map') and DARK.search(ph):
        R = [r for r in regions() if re.search(r'\b' + r.replace(' область', '')[:-2] + r'(?:ая|ой|ую|ом|ие|их)\b', ph, re.I)]
        if len(R) >= 2:
            return {'t': 'energy', 'off': R, 'title': 'Без света', 'sub': '%d област%s' % (len(R), 'и' if len(R) < 5 else 'ей')}
    C = [x for x in places.scan(ph) if x[1] == 'city'] if f.get('kind') in ('number', 'map') else []
    if len({x[2] for x in C}) >= 2 and COLD.search(now):  # «в Киеве минус 12, во Львове минус 7»
        T = []
        for i, x in enumerate(C):
            m = re.search(r'(минус|мороз\w*|[−–-])?\s*(\d{1,2})(?!\d|[.,:]\d|\s*(?:янв|фев|мар|апр|ма[йя]|июн|июл|авг|сен|окт|ноя|дек|%|км))', ph[x[0]:C[i + 1][0] if i + 1 < len(C) else len(ph)], re.I)
            if m:
                T.append([x[2].capitalize(), -int(m.group(2)) if m.group(1) or re.search(r'мороз', now, re.I) else int(m.group(2))])
        if len(T) >= 2 and len(T) == len({x[2] for x in C}):
            lo = min(v for _, v in T)
            return {'t': 'weather', 'items': T, 'title': 'Мороз до −%d°' % -lo if lo <= -5 else 'Погода'}
    if f.get('kind') == 'map' and len({x[2] for x in C}) >= 3 and len({x[5] for x in C}) == 1 and len(C) <= 6:
        return {'t': 'points', 'items': [[x[2].capitalize(), ''] for x in C], 'title': 'Удары по городам' if f.get('strike') else 'На карте'}
    return None


# ---------- моменты на словах ----------
def heard(said, key, frm=0):
    """Где это сказано, не раньше слова frm: число, если оно в подписи есть, иначе первое длинное слово. → (секунда, номер следующего слова) или None."""
    m = re.search(r'\d+(?:[.,]\d+)?', str(key).replace(' ', ''))
    if m:
        k = said.num(m.group(0).replace('.', ','), frm) or said.num(m.group(0).split('.')[0].split(',')[0], frm)
        if k:
            return said.W[k[0]][0], k[1] + 1
    for w in re.findall(r'[A-Za-zА-Яа-яЁё-]{4,}', str(key)):
        i = said.name(w)
        if i is not None and i >= frm:
            return said.W[i][0], i + 1
    return None


def on(said, keys, at, lead=.12, move=None):
    """Моменты at[i] — на слова keys[i], по порядку; не сказано — момент остаётся своим ходом. move = (до, после) — сколько секунд камера переходит
    к строке: переход идёт с обычной скоростью, а ждёт следующего слова сцена, когда уже стоит."""
    P, frm = [], 0
    for k, a in zip(keys, at):
        h = heard(said, k, frm)
        if h:
            b = max(.3, h[0] - lead)
            P += [(a, b)] if not move else [(x, y) for x, y in ((a - move[0], b - move[0]), (a, b), (a + move[1], b + move[1])) if y > .05 and x > .05]
            frm = h[1]
    return P


def keys(q):
    """Что ведущий называет по порядку — подписи, на словах которых загораются строки заказа."""
    t, I = q['t'], q.get('items') or []
    if t == 'poll':
        return [str(v).replace('.', ',') for _, v in I]
    if t == 'compare':
        return [('%.*f' % (q['dec'], v)).replace('.', ',') for v in (q['a'], q['b'])]
    if t == 'time':
        return [a if re.search(r'\d', a) else b for a, b in I]
    if t == 'person':
        return I
    return list(q['states']) if t == 'energy' else [str(q['km'])] if t == 'border' and q['km'] else [x[0] for x in I] if t in ('steps', 'points', 'weather') else []


def span(q, W):
    """Слова выпуска вокруг метки → (секунда первого названного, конец последнего) — или None, если названо меньше двух строк."""
    import sceny
    if not W or q['t'] in PICS:
        return None
    said, frm, T = sceny.Said(W, W[0][0], W[-1][1]), 0, []
    for k in keys(q):
        h = heard(said, k, frm)
        if h:
            T.append((h[0], said.W[h[1] - 1][1]))
            frm = h[1]
    if len(T) < 2:
        return None
    a, b = W[0][0] + T[0][0], W[0][0] + T[-1][1]
    if q['t'] in ('time', 'steps', 'points'):        # подпись последней строки — до конца её фразы
        b = min([w[1] for w in W if b - .05 <= w[1] <= b + 4 and re.search(r'[.!?…]["»”]?$', str(w[2]))] or [b + 1.2])
    return a, b


def scene(q, said, kick=None):
    """Проверенный заказ → сцена. kick — рубрика вставки, если у заказа своей нет."""
    import maps as M
    import plain as P
    t, n, k = q['t'], len(q.get('items') or []), q.get('kick') or kick
    if t == 'poll':
        I = q['items']
        T = [2.7 + .55 * i for i in range(n)]
        opts = I if q['main'] else I[1:]
        T = T if q['main'] else T[1:]
        return 'percent', max(5.0, (T[-1] if T else 2.3) + 2.0), lambda j: (P.percent(j, I[0][1], q['cap'], opts, k or 'Опрос', q['title'], dec=q['dec']), T and j.f('ot', *T)), \
            lambda j: on(said, keys(q), [2.28] + [x + .1 for x in (T[1:] if q['main'] else T)], move=(.05, .5)), 0.
    if t == 'compare':
        return 'compare', 4.8, lambda j: P.compare(j, q['a'], q['b'], q['an'], q['bn'], q['word'], q['note'], k or 'Сравнение', q['title'], dec=q['dec']), lambda j: on(said, keys(q), [1.6, 2.75]), 0.
    if t == 'time':
        d = 1.3 + n * 1.7
        return 'time', d, lambda j: P.timeline(j, q['items'], k or 'Хроника'), lambda j: on(said, keys(q), [.55 + i * (d - 1.3) / n for i in range(n)], move=(.36, .26)), 0.
    if t == 'steps':
        d = 2.1 + n * 1.6
        return 'steps', d, lambda j: P.steps(j, q['items'], k, q['title']), lambda j: on(said, keys(q), [.5 + i * (d - 2.1) / n for i in range(n)], move=(.36, .28)), 0.
    if t == 'points':
        lon, lat = sum(x[1] for x in q['items']) / n, sum(x[2] for x in q['items']) / n
        return 'points', 1.1 + .55 * n + 2.0, lambda j: M.points(j, q['items'], q['title'], None, k or 'На карте', q['cc'] or 'UA', c=(lon, lat), low=True), lambda j: on(said, keys(q), [1.1 + .55 * i for i in range(n)], move=(.05, .45)), 0.
    if t == 'weather':
        lon, lat = sum(x[1] for x in q['items']) / n, sum(x[2] for x in q['items']) / n
        return 'weather', 5.0, lambda j: M.weather(j, (lon, lat), q['items'], q['wind'], q['title'], q['sub'], k or 'Погода'), lambda j: on(said, keys(q)[:1], [1.35]), 0.
    if t == 'energy':
        n = len(q['states'])
        return 'energy', 1.5 + .32 * n + 2.4, lambda j: M.energy(j, 'UA', q['states'], q['title'], q['sub'], k or 'Энергетика'), lambda j: on(said, keys(q), [1.55 + .32 * i for i in range(n)]), 0.
    if t == 'border':
        return 'border', 5.8, lambda j: M.border(j, M.shared(q['a'], q['b']), q['cap'], None, k or 'Граница', q['a'], km_=q['km']), lambda j: on(said, keys(q), [3.25]), 0.
    if t == 'growth':
        return 'growth', 5.2, lambda j: P.growth(j, [a for a, _ in q['items']], [b for _, b in q['items']], q['unit'], k, q['title'], base=q['base'], dec=q['dec']), lambda j: [], 0.
    if t == 'scale':
        return 'scale', 1.2 + 1.5 * n, lambda j: P.scale(j, [(a, b, c, i) for a, b, c, i in q['items']], k or 'Наука', q['title']), lambda j: [], 0.
    if t == 'orbit':
        return 'orbit', 6.0, lambda j: P.orbit(j, q['items'], k or 'Космос', q['title'], r=1 + min(.35, max(.05, q['h'] / 6371))), lambda j: [], 0.
    if t == 'atom':
        return 'atom', 5.5, lambda j: P.atom(j, q['name'], q['p'], q['n'], q['shells'], k or 'Из чего это'), lambda j: [], 0.
    if t in PICS:
        import pics
        F = [(q.get('files') or {}).get(q[x]) for x in PICS[t]]
        if t == 'person':
            ph = pics.portrait(F[0])
            return 'person', 2.6 + .28 * n + 1.4, lambda j: P.person(j, ph, q['name'], q['role'], q['items'], k or 'Кто это'), lambda j: on(said, keys(q), [1.35 + .28 * i for i in range(n)]), 0.
        if t == 'doc':
            im, box, letters = pics.sheet(F[0])
            return 'doc', 2.7 + max(1.6, letters / 15), lambda j: (P.doc(j, im, box, k or 'Документ', q['title'], q['cap']), setattr(j, 'more', letters)), lambda j: [], 0.
        return 'ba', 5.4, lambda j: P.before(j, pics.wide(F[0], j.W, j.H), pics.wide(F[1], j.W, j.H), q['la'], q['la2'], q['lb'], q['lb2'], k or 'Было и стало', q['title']), lambda j: [], 0.
    return 'cut', 5.5, lambda j: P.cutaway(j, q['items'], k or 'Что внутри', q['title']), lambda j: [], 0.
