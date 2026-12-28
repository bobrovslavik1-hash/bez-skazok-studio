"""lib.py — помощники сцен: надписи, картинки, география. Сцена = задание (папка job) для программы scene."""
import json, math, os, re, struct
import numpy as np
from PIL import Image, ImageDraw, ImageFont

import make

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
DATA, FN = ROOT + '/data', next((d for d in (ROOT + '/fonts', '/usr/share/fonts/truetype/bez') if os.path.isfile(d + '/FiraSans-Bold.ttf')), ROOT + '/fonts')      # в образе шрифты лежат в системной папке
XC, XB, MB = FN + '/FiraSansExtraCondensed-Black.ttf', FN + '/FiraSansExtraCondensed-ExtraBold.ttf', FN + '/Montserrat-ExtraBold.ttf'
FS = lambda w='Medium': '%s/FiraSans-%s.ttf' % (FN, w)
META = json.load(open(make.ready() + '/countries_meta.json', encoding='utf-8'))
_c = {}


def data(n):
    if n not in _c: _c[n] = json.load(open('%s/%s.json' % (DATA, n), encoding='utf-8'))
    return _c[n]


def font(path, size):
    if not os.path.isfile(path): raise FileNotFoundError('нет шрифта %s — положить в worker/fonts' % os.path.basename(path))      # Pillow молча нашёл бы его в системе, а на сервере его нет (27.12)
    return ImageFont.truetype(path, int(size))


def mask(text, f, track=0.0, pad=3):
    asc, desc = f.getmetrics(); w = int(sum(f.getlength(c) + track for c in text) if track else f.getlength(text)) + 60
    im = Image.new('L', (w, asc + desc + 40), 0); d = ImageDraw.Draw(im)
    if track:
        x = 20.0
        for c in text: d.text((x, 20), c, font=f, fill=255); x += f.getlength(c) + track
    else: d.text((20, 20), text, font=f, fill=255)
    return trim(np.asarray(im), asc + 20, pad)


def trim(a, base=0, pad=3):
    ys, xs = np.nonzero(a > 2)
    if not len(ys): return a[:4, :4], 0
    x0, x1, y0, y1 = max(0, xs.min() - pad), xs.max() + pad + 1, max(0, ys.min() - pad), ys.max() + pad + 1
    return a[y0:y1, x0:x1], int(base - y0)


HANG = re.compile(r'(^|\s)(и|в|на|с|от|к|по|из|за|о|не|без|до|под|над|для|при|про|или|но|а|что|как|\d+)$', re.I)


def wrap(text, path, width, sizes, nmax=3):
    """Строки заголовка — самым крупным кеглем, поровну. Предлог или число не остаются в конце строки: ради этого кегль может быть до 18% мельче."""
    ws, best = text.split(), None
    for s in sizes:
        if best and s < best[2] * .82: break
        f = font(path, s)
        def go(i, k):
            if k == 1:
                l = ' '.join(ws[i:]); return [[l]] if i < len(ws) and f.getlength(l) <= width else []
            out = []
            for j in range(i + 1, len(ws) - k + 2):
                l = ' '.join(ws[i:j])
                if f.getlength(l) > width: break
                out += [[l] + r for r in go(j, k - 1)]
            return out
        for n in range(1, nmax + 1):
            c = go(0, n)
            if not c: continue
            q = min(c, key=lambda q: (sum(1 for l in q[:-1] if HANG.search(l)), max(map(f.getlength, q)) - min(map(f.getlength, q)))); bad = sum(1 for l in q[:-1] if HANG.search(l))
            if best is None or bad < best[0]: best = (bad, q, s)
            break
        if best and not best[0]: break
    return (best[1], best[2]) if best else tight(text, path, width, sizes[-1], nmax)


def tight(text, path, width, size, nmax):
    """Не поместилось ни одним кеглем: мельче, пока все строки не войдут в ширину. Раньше такой текст шёл одной строкой и уходил за край кадра (28.12)."""
    for z in range(int(size), 21, -2):
        f = font(path, z); L = [[]]
        for w in text.split():
            if L[-1] and f.getlength(' '.join(L[-1] + [w])) > width: L.append([])
            L[-1].append(w)
        L = [' '.join(l) for l in L]
        if len(L) <= nmax and max(map(f.getlength, L)) <= width: return L, z
    L = L[:nmax]; L[-1] = L[-1].rstrip(' ,.;:—–-') + '…'
    while max(map(f.getlength, L)) > width: L = [l if f.getlength(l) <= width else l[:-2].rstrip('…') + '…' for l in L]
    return L, z


def flow(text, f, width):
    """Строки длинного текста: справа ровно, предлоги и числа не висят в конце, одно слово в строке — только если длинное."""
    ws = text.split(); n = len(ws); best = [(0., None)] + [(1e9, None)] * n
    for i in range(n):
        for j in range(i + 1, n + 1):
            l = ' '.join(ws[i:j]); q = f.getlength(l) / width
            if q > 1 and j > i + 1: break
            c = best[i][0] + (max(0., 1 - q) ** 2 * (1 if j < n else .25)) + (.10 if j < n and re.search(HANG.pattern[:-1] + r',?$', l, re.I) else 0) + (.12 if j == i + 1 and q < .5 else 0) + (3 * (q - 1) if q > 1 else 0) - (.05 if j < n and re.search(r'[.!?…:;]$', l) else .02 if j < n and re.search(r'[,—]$', l) else 0)
            if c < best[j][0]: best[j] = (c, i)
    L, j = [], n
    while j: i = best[j][1]; L.insert(0, ' '.join(ws[i:j])); j = i
    return L, best[n][0] / max(1, len(L))


def para(text, path, size, width, nmax=3, lh=1.18, small=.68, mid=False):
    """Подпись в несколько строк одной маской → (маска, базовая линия первой строки, на сколько ниже неё последняя)."""
    L, z = wrap(text, path, width, range(int(size), int(size * small), -2), nmax); Q = [mask(l, font(path, z)) for l in L]; st = int(z * lh); up = max(b for _, b in Q); dn = max(a.shape[0] - b for a, b in Q)
    out = np.zeros((up + (len(Q) - 1) * st + dn, max(a.shape[1] for a, _ in Q)), np.uint8)
    for i, (a, b) in enumerate(Q): y, x = up + i * st - b, (out.shape[1] - a.shape[1]) // 2 if mid else 0; out[y:y + a.shape[0], x:x + a.shape[1]] = np.maximum(out[y:y + a.shape[0], x:x + a.shape[1]], a)
    return out, up, (len(Q) - 1) * st


def xyz(lon, lat):
    lon, lat = np.radians(np.asarray(lon, float)), np.radians(np.asarray(lat, float)); return np.stack([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)], -1).astype(np.float32)


def km(a, b):
    a, b = np.radians(a), np.radians(b); h = math.sin((b[1] - a[1]) / 2) ** 2 + math.cos(a[1]) * math.cos(b[1]) * math.sin((b[0] - a[0]) / 2) ** 2; return 2 * 6371 * math.asin(math.sqrt(h))


def region(a2, name): return next(r for r in data('admin1') if r['a2'] == a2 and r['n'].lower().startswith(name.lower()))
def country(a2): return next(c for c in data('countries') if c['a2'] == a2)


def inside(polys, lon, lat):
    """Точки внутри многоугольников (растром — быстро и достаточно точно)."""
    P = [np.array(p, float) for p in polys if len(p) > 2]; x0 = min(p[:, 0].min() for p in P); x1 = max(p[:, 0].max() for p in P); y0 = min(p[:, 1].min() for p in P); y1 = max(p[:, 1].max() for p in P)
    k = min(2400 / max(x1 - x0, 1e-6), 2400 / max(y1 - y0, 1e-6)); im = Image.new('L', (int((x1 - x0) * k) + 3, int((y1 - y0) * k) + 3), 0); d = ImageDraw.Draw(im)
    for p in P: d.polygon([((x - x0) * k + 1, (y1 - y) * k + 1) for x, y in p], fill=1)
    a = np.asarray(im); i = ((np.asarray(lon) - x0) * k + 1).astype(int); j = ((y1 - np.asarray(lat)) * k + 1).astype(int); ok = (i >= 0) & (j >= 0) & (i < a.shape[1]) & (j < a.shape[0]); r = np.zeros(len(i), bool); r[ok] = a[j[ok], i[ok]] > 0; return r


def lattice(lon, lat, rkm, step):
    """Частая сетка точек вокруг места: радиус и шаг в километрах."""
    dl = step / 111.2; n = int(rkm / step) + 1; out = []
    for r in range(-int(n / .866) - 1, int(n / .866) + 2):
        la = lat + r * dl * .866; st = dl / math.cos(math.radians(la)); lo = lon + (np.arange(-n - 1, n + 2) + (r % 2) * .5) * st; out.append(np.stack([lo, np.full_like(lo, la)], 1))
    p = np.concatenate(out); d = np.hypot((p[:, 0] - lon) * math.cos(math.radians(lat)), p[:, 1] - lat) * 111.2; return p[d < rkm], d[d < rkm]


def light(lonlat, pop, rng, k0=22000, kmax=150):
    L = []
    for (lo, la), pp in zip(lonlat, pop):
        k = int(np.clip(pp / k0, 1, kmax)); sg = (1.6 + 6.0 * (pp / 1e6) ** .42) / 111.; q = rng.normal(0, 1, (k, 2)) * sg * np.sqrt(rng.random((k, 1)) + .15); L.append(np.stack([lo + q[:, 0] / max(.2, math.cos(math.radians(la))), la + q[:, 1], .35 + 1.25 * rng.random(k) ** 3], 1))
    return np.concatenate(L)


GLY = {'m': '−', 'x': '×', 'e': '€', 'h': '₴', 'd': '°'}


class Job:
    def __init__(s, scene, dur, vert=False, out='job', n=None, name=None):
        s.v, s.W, s.H = vert, *((1080, 1920) if vert else (1920, 1080)); s.out = out; os.makedirs(out, exist_ok=True); s.L = ['scene ' + scene, 'dur %.3f' % dur]; s.M = []; s.dur = dur; s.ev = []; s.lb = []; s.dr = (0, 0); s.tw = s.hb = 0; s.x0 = 64 if vert else 110; s.names = {}; s.beats = {}; s.txt = {}; s.gly = {}; s.ims = []; s.imt = {}
        s.glyphs()
        if name: s.text('tag', name, FS('Medium'), 34); s.text('tagn', '%02d' % n, FS('Bold'), 34)

    def add(s, a, base): s.M.append((np.ascontiguousarray(a, np.uint8), int(base))); return len(s.M) - 1
    def raw(s, *a): s.L.append(' '.join(str(round(x, 5)) if isinstance(x, (float, np.floating)) else str(x) for x in a))
    def f(s, name, *v):
        if name == 'drift': s.dr = v
        s.raw('f', name, len(v), *[float(x) for x in v])
    def m(s, name, a, base, t=None):
        i = s.add(a, base); s.names[name] = i; s.raw('s', name, i)
        if t: s.txt[i] = t              # что написано — для times.py: успеть прочитать, не вылезти за кадр
        return i
    def text(s, name, t, path=None, size=42, track=0.0): return s.m(name, *mask(t, font(path or FS(), size), track), t)

    def para(s, name, t, path=None, size=54, width=None, nmax=3, mid=False):
        a, b, h = para(t, path or FS('SemiBold'), size, width or (820 if s.v else 860), nmax, mid=mid); s.m(name, a, b, t); return h

    def glyphs(s, size=300):
        f = font(XC, size); asc, desc = f.getmetrics(); cell = max(f.getlength(c) for c in '0123456789')
        for c in "0123456789,.+%:/$mxehd-":
            g = GLY.get(c, c); w = cell if c.isdigit() else f.getlength(g); im = Image.new('L', (int(w) + 24, asc + desc)); ImageDraw.Draw(im).text((12 + (w - f.getlength(g)) / 2, 0), g, font=f, fill=255); i = s.add(np.asarray(im), asc); s.gly[i] = g; s.raw('g', ord(c), i, round(w + 2, 2))
        s.raw('g', 32, -1, cell * .30)

    def title(s, kick, title, sub=None, src=None, size=None, width=None, nmax=3):
        w = width or (950 if s.v else 860)
        if kick: s.text('kick', kick.upper(), FS('SemiBold'), 34 if not s.v else 38, 3)
        if title:
            l, z = wrap(title.upper(), XC, w, range(size or (138 if s.v else 128), 70, -3), nmax)
            for i, t in enumerate(l): s.text('t%d' % i, t, XC, z)
            s.tw = max(s.M[s.names['t%d' % i]][0].shape[1] for i in range(len(l))); s.hb = (250 if s.v else 132) + 40 + len(l) * int(z * .82) + (70 if sub else 0)
        if sub: s.text('sub', sub, FS('Medium'), 44 if s.v else 42)
        if src: s.text('src', src, FS('Regular'), 30)
        if s.L[0] == 'scene map' and (kick or title): s.f('darkL', .55)

    def img(s, name, im, t=None):
        if t: s.imt[name] = t
        a = np.asarray(im.convert('RGBA')).copy(); a[..., :3][a[..., 3] == 0] = 0; fn = name + '.rgba'; open(os.path.join(s.out, fn), 'wb').write(a.tobytes()); s.raw('i', name, im.width, im.height, fn); s.ims.append(name)

    def cloud(s, name, lonlat, w, step=1.5):
        P = xyz(lonlat[:, 0], lonlat[:, 1]); w = np.asarray(w, np.float32); kx = np.floor(lonlat[:, 0] / step).astype(int); ky = np.floor(lonlat[:, 1] / step).astype(int); key = (ky + 200) * 4000 + kx + 1000; o = np.argsort(key, kind='stable'); P, w, key = P[o], w[o], key[o]; a = np.nonzero(np.r_[True, np.diff(key) > 0])[0]; e = np.r_[a[1:], len(key)]
        with open(os.path.join(s.out, name + '.bin'), 'wb') as f:
            f.write(struct.pack('ii', len(P), len(a)))
            for i, j in zip(a, e): c = P[i:j].mean(0); c /= np.linalg.norm(c); f.write(struct.pack('ffffii', *c, math.acos(max(-1, min(1, float((P[i:j] @ c).min())))), i, j - i))
            f.write(np.concatenate([P, w[:, None]], 1).astype(np.float32).tobytes())
        s.raw('c', name, name + '.bin')

    # элементы карты
    def cam(s, t):
        """Та же камера, что в программе: где на экране окажется точка — чтобы подписи не наезжали друг на друга."""
        K = s.K; i = 0
        while i < len(K) - 2 and t > K[i + 1][0]: i += 1
        a, b = K[i], K[min(i + 1, len(K) - 1)]; u = max(0, min(1, (t - a[0]) / max(1e-6, b[0] - a[0]))); u = u * u * u * (u * (u * 6 - 15) + 10); la, lb = math.log(a[3]), math.log(b[3]); D = math.exp(la + (lb - la) * u); v = 1 - (D - b[3]) / (a[3] - b[3]) if abs(la - lb) > .6 else u
        A, B = xyz(a[1], a[2]).astype(float), xyz(b[1], b[2]).astype(float); T = A * (1 - v) + B * v; T /= np.linalg.norm(T); m = lambda q: a[q] + (b[q] - a[q]) * u; D *= math.exp(-s.dr[1] * t); ti, hd = m(4), m(5) + s.dr[0] * t; no = np.array([0, 0, 1.]) - T * T[2]; no /= np.linalg.norm(no); ea = np.cross(no, T); di = no * math.cos(hd) + ea * math.sin(hd); c = T + (T * math.cos(ti) - di * math.sin(ti)) * D; f = T - c; f /= np.linalg.norm(f); rr = np.cross(di, T); uu = np.cross(rr, f); F = 1500 if s.v else 1700
        def P(lon, lat): q = xyz(lon, lat).astype(float) - c; z = q @ f; return s.W * m(6) + (q @ rr) * F / z, s.H * m(7) - (q @ uu) * F / z
        return P

    def solve(s):
        """Стороны подписей: справа, слева, сверху или снизу — там, где не мешают соседям, заголовку и краю кадра."""
        L = [q for q in s.lb if q['t1'] > s.dur - .4 or q['side'] is None]
        if not L or not getattr(s, 'K', None): return
        P = s.cam(s.dur - .35); hd = [(0, 0, s.x0 + s.tw + 30, s.hb)] if s.hb else []; pts = [P(*q['p']) for q in L]; best = None; import itertools; ops = [[q['side']] if q['side'] is not None else [0, 1, 2, 3] for q in L]
        def box(q, p, sd):
            (a, _), g = s.M[q['a']], 40 * q['s']; w1, h1 = a.shape[1] * q['s'], a.shape[0] * q['s']; b = s.M[q['b']][0] if q['b'] >= 0 else None; w = max(w1, b.shape[1] * q['s'] if b is not None else 0); h = h1 + (b.shape[0] * q['s'] + 14 if b is not None else 0); x, y = p
            return (x + g, y - h / 2, x + g + w, y + h / 2) if sd == 0 else (x - g - w, y - h / 2, x - g, y + h / 2) if sd == 1 else (x - w / 2, y - g - h, x + w / 2, y - g) if sd == 2 else (x - w / 2, y + g, x + w / 2, y + g + h)
        ov = lambda a, b: max(0, min(a[2], b[2]) - max(a[0], b[0]) + 14) * max(0, min(a[3], b[3]) - max(a[1], b[1]) + 20)
        for c in itertools.product(*ops) if np.prod([len(o) for o in ops]) < 70000 else [tuple(o[0] for o in ops)]:
            B = [box(q, p, d) for q, p, d in zip(L, pts, c)]; z = 0
            for i, b in enumerate(B):
                z += sum(ov(b, x) for x in B[:i]) * 3 + sum(ov(b, x) for x in hd) * 4 + sum(ov(b, (p[0] - 26, p[1] - 26, p[0] + 26, p[1] + 26)) for k, p in enumerate(pts) if k != i) * 2 + (max(0, 24 - b[0]) + max(0, b[2] - s.W + 24) + max(0, b[3] - s.H * (.80 if s.v else .90)) + max(0, 60 - b[1])) * 400 + (0, 60, 90, 90)[c[i]]
            if best is None or z < best[0]: best = (z, c)
        for q, d in zip(L, best[1]): q['side'] = d

    def kf(s, t, lon, lat, D, tilt=.5, hd=0., px=None, py=None): s.K = getattr(s, 'K', []) + [(t, lon, lat, D, tilt, hd, px if px is not None else (.5 if s.v else .64), py if py is not None else (.55 if s.v else .54))]; s.raw('kf', float(t), float(lon), float(lat), float(D), float(tilt), float(hd), float(px if px is not None else (.5 if s.v else .64)), float(py if py is not None else (.55 if s.v else .54)))
    def hi(s, a2, lon, lat, t0, d=.8, R=None, a=1.): s.raw('hi', META[a2]['id'], float(lon), float(lat), float(R or 2.4 * META[a2]['r']), float(t0), float(d), float(a))
    def arc(s, a, b, h, t0, d, st=0, ic=-1, cut=0.): s.raw('arc', *map(float, (*a, *b, h, t0, d)), st, ic, float(cut))
    def mark(s, p, t0, size=1., kind=0): s.raw('mark', *map(float, (*p, t0, size)), kind)
    def lab(s, p, big, small=None, side=0, t0=0., t1=99., scale=1., size=50, wt='Bold', ss=None):
        i = s.add(*mask(big, font(FS(wt), size), 2)); j = s.add(*mask(small, font(FS('Medium'), ss or int(size * .76)))) if small else -1; s.txt[i] = big; small and s.txt.__setitem__(j, small); s.lb.append(dict(p=(float(p[0]), float(p[1])), a=i, b=j, side=side, t0=float(t0), t1=float(t1), s=float(scale)))
    def pol(s, pts, st, t0, d):
        p = np.array(pts, float); s.raw('pol', st, float(t0), float(d), len(p), *[round(float(x), 5) for x in p.ravel()])
    def xc(s, name, rgb, L, r, t0=0., d=.5, mode=0): s.raw('xc', name, *map(float, (*rgb, L, r, t0, d)), mode)
    def sound(s, t, kind, **k): s.ev.append(dict(t=round(float(t), 3), k=kind, **k))

    def beat(s):
        """Главный момент сцены: колокольчик (число досчитало, точка долетела), нет его — самый громкий удар, нет и его — середина."""
        b = [e['t'] for e in s.ev if e['k'] == 'bell'] or [e['t'] for e in sorted((e for e in s.ev if e['k'] == 'boom'), key=lambda e: -e.get('g', .3))]
        return b[0] if b else s.dur * .5

    def done(s):
        """Секунда сцены, когда камера встала на последний кадр: раньше сцену не обрываем."""
        return max(getattr(s, 'K', None) and s.K[-1][0] or 0., {'scene growth': 3.7, 'scene ba': 3.6, 'scene compare': 3.1, 'scene doc': 2.7}.get(s.L[0], 0.))

    def pin(s, out, pins=(), lo=.55, hi=1.7, start=0.):
        """Сцена длиной out секунд, её моменты — на словах: pins = [(секунда сцены, секунда ролика)]. Быстрее чем в hi раз и медленнее чем в lo не гоним:
        тогда момент встаёт как можно ближе к слову. После последнего момента сцена просто держится — сколько говорят. start — с какой секунды сцены начать."""
        P = [(float(start), 0.)]
        for a, b in sorted((float(a), float(b)) for a, b in pins):
            a0, b0 = P[-1]
            if a - a0 < .05: continue
            b = min(max(b, b0 + (a - a0) / hi), b0 + (a - a0) / lo)
            if b < out - .25: P.append((a, b))
        a0, b0 = P[-1]; end = s.dur if out - b0 >= (s.dur - a0) / hi else a0 + (out - b0) * hi
        P.append((end, float(out))); s.W_ = [(b, a) for a, b in P]; s.out_dur = float(out); s.raw('warp', len(P), *[float(x) for q in s.W_ for x in q])
        return s

    def at(s, t):
        """Секунда сцены → секунда ролика."""
        if not getattr(s, 'W_', None): return t
        return float(np.interp(t, [a for _, a in s.W_], [b for b, _ in s.W_]))

    def heard(s):
        """Звуки во времени ролика: момент и длина — по той же растяжке, что и картинка."""
        if not getattr(s, 'W_', None): return {'dur': s.dur, 'ev': s.ev}
        ev = []
        for e in s.ev:
            if e['t'] > s.W_[-1][1] + 1e-6 or e['t'] + e.get('d', 0) * .6 < s.W_[0][1] - .02: continue
            q = dict(e, t=round(s.at(e['t']), 3))
            if 'd' in e: q['d'] = round(max(.12, s.at(e['t'] + e['d']) - s.at(e['t'])), 3)
            ev.append(q)
        return {'dur': s.out_dur, 'ev': ev}

    def save(s):
        s.solve(); [s.raw('lab', q['p'][0], q['p'][1], q['a'], q['b'], q['side'] or 0, q['t0'], q['t1'], q['s']) for q in s.lb]
        open(s.out + '/job.txt', 'w').write('\n'.join(s.L) + '\n'); json.dump(s.heard(), open(s.out + '/snd.json', 'w'))
        with open(s.out + '/masks.bin', 'wb') as f:
            f.write(struct.pack('i', len(s.M)))
            for a, b in s.M: f.write(struct.pack('iii', a.shape[1], a.shape[0], b)); f.write(a.tobytes())
        return s
