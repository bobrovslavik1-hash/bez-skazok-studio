"""maps.py — сцены с картой: полёт к месту, ракеты, удар с расстоянием, граница, маршрут, энергетика, погода, несколько точек."""
import math
import numpy as np
from PIL import Image, ImageDraw
from lib import *


def icon(kind, h=256):
    """Свои силуэты: ракета, дрон, самолёт, дом, человек — рисуются кодом."""
    k = h / 256; S = 4; im = Image.new('L', (int(256 * k * S), int(256 * k * S)), 0); d = ImageDraw.Draw(im); q = lambda pts: [(x * k * S, y * k * S) for x, y in pts]; e = lambda a, b, c, g: d.ellipse([v * k * S for v in (a, b, c, g)], fill=255)
    if kind == 'missile':
        d.polygon(q([(128, 6), (143, 34), (149, 62), (149, 196), (107, 196), (107, 62), (113, 34)]), fill=255); d.polygon(q([(107, 150), (72, 204), (72, 222), (107, 204)]), fill=255); d.polygon(q([(149, 150), (184, 204), (184, 222), (149, 204)]), fill=255); d.polygon(q([(112, 200), (144, 200), (138, 218), (118, 218)]), fill=255); d.polygon(q([(120, 222), (136, 222), (128, 252)]), fill=150)
    elif kind == 'drone':
        d.polygon(q([(128, 18), (142, 40), (152, 96), (236, 186), (236, 204), (160, 196), (146, 222), (110, 222), (96, 196), (20, 204), (20, 186), (104, 96), (114, 40)]), fill=255); d.rectangle(q([(122, 222), (134, 238)])[0] + q([(122, 222), (134, 238)])[1], fill=255); d.rectangle(q([(92, 236), (164, 243)])[0] + q([(92, 236), (164, 243)])[1], fill=255)
    elif kind == 'plane':
        d.polygon(q([(128, 8), (140, 40), (144, 92), (240, 150), (240, 168), (146, 146), (142, 200), (172, 226), (172, 238), (128, 228), (84, 238), (84, 226), (114, 200), (110, 146), (16, 168), (16, 150), (112, 92), (116, 40)]), fill=255)
    elif kind == 'house':
        d.polygon(q([(128, 24), (232, 116), (208, 116), (208, 228), (48, 228), (48, 116), (24, 116)]), fill=255); d.rectangle(q([(108, 160), (148, 228)])[0] + q([(108, 160), (148, 228)])[1], fill=0); [d.rectangle(q([(x, 130), (x + 28, 158)])[0] + q([(x, 130), (x + 28, 158)])[1], fill=0) for x in (66, 162)]
    elif kind == 'man':
        e(98, 14, 158, 78); d.rounded_rectangle([v * k * S for v in (78, 88, 178, 180)], radius=30 * k * S, fill=255); d.rounded_rectangle([v * k * S for v in (92, 150, 126, 246)], radius=14 * k * S, fill=255); d.rounded_rectangle([v * k * S for v in (130, 150, 164, 246)], radius=14 * k * S, fill=255)
    elif kind == 'dot': e(78, 78, 178, 178)
    return trim(np.asarray(im.resize((int(256 * k), int(256 * k)), Image.LANCZOS)), 0, 2)[0]


def near(j, lon, lat, rkm, step, name='loc', rgb=(.42, .55, .66), L=.42, r=.00006, hi=None, towns=True, t0=0.):
    """Подробная местность вокруг точки: частая сетка суши, огни посёлков."""
    p, _ = lattice(lon, lat, rkm, step); C = [c for c in data('countries') if any(abs(x[0] - lon) < 9 and abs(x[1] - lat) < 7 for q in c['p'] for x in q[::7])]
    ok = np.zeros(len(p), bool)
    for c in C: ok |= inside(c['p'], p[:, 0], p[:, 1])
    p = p[ok]; j.cloud(name, p, np.zeros(len(p)), .4); j.xc(name, rgb, L, r, t0, .6, 0)
    if towns:
        T = [(float(t[1]), float(t[2]), max(1500., float(t[3] or 0))) for t in data('towns') if km((lon, lat), (float(t[1]), float(t[2]))) < rkm]; rng = np.random.default_rng(5)
        if T: l = light([(a, b) for a, b, _ in T], [c for *_, c in T], rng, 2600, 260); j.cloud(name + 'l', l[:, :2], l[:, 2], .4); j.xc(name + 'l', (1, .62, .26), .55, .00001, t0, .6, 1)


def flyto(j, lon, lat, city, a2='UA', reg=None, land=None, side=0, small=None):
    """1. Полёт к месту: планета → страна → область → город. Камера не прерывается. Моменты для слов: j.beats — land, reg, city.
    Область (или страна — small) стоит под именем города до конца: раньше она мелькала на 0,4 с в полёте — не прочитать (28.12)."""
    m = META[a2]; c = m['c'] if a2 not in ('RU', 'US', 'CN', 'CA') else (lon, lat); Dc = min(1.0, max(.30, 4.6 * m['r'])) * (.92 if j.v else 1)
    j.kf(0, lon - 34, lat - 18, 2.5, 0, -.25, .5, .5); j.kf(1.75, c[0], c[1], Dc, .30, -.05, .5 if j.v else .60, .50); j.kf(3.55, lon, lat, .100, .82, .10, .5 if j.v else .60, .58); j.f('drift', .035, .012); j.f('ap', 6)
    j.hi(a2, lon, lat, 1.05, .75); j.lab(c, (land or country(a2)['n']).upper(), None, 2, 1.25, 2.55, 1.0, 58)
    if reg:
        R = region(a2, reg); [j.pol(p + [p[0]], 1, 2.45, .75) for p in R['p'] if len(p) > 20]; q, _ = lattice(lon, lat, 420, 9); q = q[inside(R['p'], q[:, 0], q[:, 1])]; j.cloud('reg', q, np.zeros(len(q)), .5); j.xc('reg', (1, .72, .46), 1.0, .00013, 2.7, .7, 0); j.f('hifade', 2.5, .8, .32); small = small or R['n']
    near(j, lon, lat, 520, 8.5, L=.24, r=.00012, t0=2.6); j.mark((lon, lat), 3.35, 1.25, 1); z = min(92, int(92 * (400 if side == 0 else 900) / max(1, font(FS('ExtraBold'), 92).getlength(city.upper())))) if j.v else 92
    q = min(48, int(48 * 900 / max(1, font(FS('Medium'), 48).getlength(small)))) if small else 0; small and j.f('labw', 1)      # под именем — светлым и на тени: красное на кольцах не читалось
    if j.v and side == 0 and (z < 64 or small and font(FS('Medium'), q).getlength(small) > 430): side, z = 2, min(92, int(z * 2.25))      # длинное имя — над точкой, а не за краем кадра
    if not j.v and side == 0 and font(FS('ExtraBold'), z).getlength(city.upper()) > 640: side = 2
    j.lab((lon, lat), city.upper(), small, side, 3.4, 99, 1.0, z, 'ExtraBold', q); j.beats = {'land': 1.25, **({'reg': 2.6} if reg else {}), 'city': 3.35}
    j.sound(0, 'whoosh', d=1.9, a=300, b=900, p=.6, g=.5); j.sound(1.1, 'boom', g=.35); j.sound(1.8, 'whoosh', d=1.8, a=900, b=260, p=.55, g=.55); j.sound(2.5, 'tick', g=.2); j.sound(3.35, 'boom', g=.7); j.sound(3.35, 'bell', n=81, g=.26)


def missiles(j, target, name, n, down=0, a2='UA', word='ракет', cap=None, origins=None, kick='Удар', ic='missile', src=None, seq=False, pre=None, fly=2.1, py=.66):
    """3. Ракеты и дроны: N траекторий к точке, счётчик растёт на каждом пуске. Откуда — только если источник назвал место.
    seq — по порядку речи: сначала все пуски, потом сбитые, потом попадания (моменты — в j.beats, их ставит на слова j.pin)."""
    lon, lat = target; rng = np.random.default_rng(n * 7 + 1); I = j.add(icon(ic, 200), 0); t1 = 1.15; gap = min(.24, 2.0 / max(1, n)); fl = 1.35
    if seq: gap, fl = .9 / max(1, n - 1), fly
    j.kf(0, lon - 5, lat - 3, .95, .30, -.18); j.kf(1.5, lon + (0 if j.v else 0), lat, .40, .92, .02, .5 if j.v else .66, py if j.v else .64); j.f('drift', .045, .010); j.f('ap', 5); j.hi(a2, lon, lat, .35, .8); st = []
    for i in range(n):
        t0 = t1 + i * gap + rng.uniform(-.03, .03)
        if origins: o = origins[i % len(origins)]; o = (o[0] + rng.normal(0, .5), o[1] + rng.normal(0, .35)); h, s = .055 + .30 * km(o, target) / 6371, 0
        else: an = i * 2.399 + .5; R = rng.uniform(5.0, 8.0); o = (lon + R * math.cos(an) * 1.5, lat + R * math.sin(an) * .8); h, s = rng.uniform(.20, .28), 2
        cut = 0
        if i in rng.permutation(n)[:0]: pass
        j.arc(o, (lon + rng.normal(0, .10), lat + rng.normal(0, .06)), h, t0, fl, s, I, cut); st.append(t0); j.sound(t0, 'launch', g=.16, pan=float(np.clip((o[0] - lon) / 9, -.8, .8)))
    dn = list(range(down)) if seq else sorted(np.random.default_rng(3).permutation(n)[:down].tolist()); c2 = []; hits = []
    k = 0; L = []
    for l in j.L:
        if l.startswith('arc '):
            if k in dn: cut = .60 + .16 * k / max(1, down) if seq else .62 + .22 * ((k * 37) % 10) / 10; l = l.rsplit(' ', 1)[0] + ' %.3f' % cut; te = st[k] + fl * cut; c2.append(te); j.sound(te, 'pop', g=.18)
            else: hits.append(st[k] + fl); j.sound(st[k] + fl, 'boom', g=.42 if n <= 12 else .26)
            k += 1
        L.append(l)
    j.L = L; j.beats = {'launch': min(st), 'all': max(st), **({'down': min(c2), 'downed': max(c2)} if c2 else {}), **({'hit': min(hits), 'hits': max(hits)} if hits else {})}; j.f('steps', *sorted(st)); j.f('cnt', 0, n, t1 - .1, 0, 0, 0, 1.0, 0); j.f('caph', j.para('cap', cap or word)); pre and j.text('pre', pre, FS('SemiBold'), 58)
    if down: j.f('cnt2', *sorted(c2)); j.text('cap2', 'сбили', FS('SemiBold'), 50)
    j.title(kick, None, src=src); j.mark((lon, lat), .75, 1.1, 1); j.lab((lon, lat), name.upper(), None, 0, .8, 99, 1, 58)


def gap(a, other='RU'):
    """Ближайшая точка границы страны other и сколько до неё километров."""
    R = max(country(other)['p'], key=len); P = np.array(R, float); q = []
    for p0, p1 in zip(P[:-1], P[1:]):
        if abs(p0[0] - a[0]) < 9 and abs(p0[1] - a[1]) < 6:
            for u in np.linspace(0, 1, 12): q.append(p0 + (p1 - p0) * u)
    if not q: return None, 1e9
    b = tuple(min(q, key=lambda p: km(p, a)))
    return b, km(a, b)


def strike(j, a, name, a2='UA', b=None, bname='граница', other='RU', what=None, kick='Удар рядом с границей', src=None, cap='до границы с Россией', say=None):
    """4. Карта удара с расстоянием: место, волна, линейка до границы или города."""
    if b is None:
        b = gap(a, other)[0]
    d = km(a, b); D = max(.020, d / 6371 * 5.2); mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    j.kf(0, a[0] - 1, a[1] - 1, .75, .15, -.2, .5, .5); j.kf(1.45, a[0], a[1], D * 1.35, .72, -.06, .5 if j.v else .66, .55); j.kf(3.0, mid[0], mid[1], D * 1.12, .80, .07, .5 if j.v else .66, .55); j.f('drift', .03, .012); j.f('ap', 6); j.f('wo', 1, 0, 1, 1, 4, 3)
    near(j, a[0], a[1], max(130, d * 7), max(1.5, d * .052), L=.75, r=.000026 * max(1, d / 30), t0=.95); O = country(other)
    for c, s in ((O, 1),):
        for p in c['p']:
            P = np.array(p, float); m = np.hypot((P[:, 0] - a[0]) * .64, P[:, 1] - a[1]) < max(2.2, d / 30)
            for g in np.split(np.nonzero(m)[0], np.nonzero(np.diff(np.nonzero(m)[0]) > 1)[0] + 1):
                if len(g) > 2: j.pol(P[g], 1, .8, 1.0)
    j.mark(a, 1.15, 1.35, 1); j.lab(a, name.upper(), what, None, 1.3, 99, 1, 62); u = np.linspace(0, 1, 40)[:, None]; j.pol(np.array(a) + (np.array(b) - np.array(a)) * u, 0, 2.05, .8); j.mark(b, 2.75, .9, 2); j.lab(b, bname, None, None, 2.8, 99, 1, 42, 'SemiBold')
    T = sorted((t for t in data('towns') if 8 < km(a, (float(t[1]), float(t[2]))) < d * 3.4), key=lambda t: -float(t[3] or 0))[:4]
    j.ctx = {t[0] for t in T}                        # города вокруг — для ориентира: читать их зритель не обязан (28.12)
    for t in T: j.mark((float(t[1]), float(t[2])), 1.7, .5, 2); j.lab((float(t[1]), float(t[2])), t[0], None, None, 1.8, 99, .8, 40, 'Regular')
    j.f('cnt', 0, say or round(d), 2.05, 2.85, 1, 0, 1, 0); j.text('unit', 'км', XB, 130); j.text('cap', cap, FS('SemiBold'), 50); j.tw, j.hb = 520, 500
    j.title(kick, None, src=src); j.sound(0, 'whoosh', d=1.4, a=900, b=260, p=.6, g=.5); j.sound(1.15, 'boom', g=.9); j.sound(2.05, 'zip', d=.8, g=.3); j.sound(2.8, 'bell', n=79, g=.24)


def shared(a, b):
    """Общая граница двух стран: вершины одной, лежащие на другой."""
    A = np.array(max(country(a)['p'], key=len), float); s = {(round(x, 2), round(y, 2)) for p in country(b)['p'] for x, y in p}; k = np.array([(round(x, 2), round(y, 2)) in s for x, y in A]); k = np.convolve(k, np.ones(5), 'same') > 0; i = np.nonzero(k)[0]; g = np.split(i, np.nonzero(np.diff(i) > 6)[0] + 1); g = max(g, key=len); return A[g[0]:g[-1] + 1]


def border(j, pts, label, sub, kick, a2='UA', src=None, km_=None):
    """10. Граница или линия: загорается по всей длине, камера идёт вдоль. Ничего сверх источника не утверждает."""
    P = np.array(pts, float); L = np.r_[0, np.cumsum([km(p, q) for p, q in zip(P[:-1], P[1:])])]; at = lambda u: (float(np.interp(u * L[-1], L, P[:, 0])), float(np.interp(u * L[-1], L, P[:, 1]))); q = [at(u) for u in np.linspace(0, 1, 260)]
    a, m, b = at(.12), at(.5), at(.86); D = min(.6, L[-1] / 6371 * 1.15); j.kf(0, a[0], a[1] - 1, D * 1.7, .30, -.2, .5, .52); j.kf(1.0, a[0], a[1], D * .62, 1.02, .16, .5 if j.v else .58, .60); j.kf(3.2, b[0], b[1], D * .62, 1.02, -.12, .5 if j.v else .58, .60); j.kf(4.4, m[0], m[1] - .4, D * 1.35, .62, 0, .5 if j.v else .62, .60); j.f('drift', 0, .008); j.f('ap', 6)
    j.hi(a2, a[0], a[1], .2, .9); j.pol(q, 0, .85, 2.3); j.f('cnt', 0, km_ or round(L[-1]), .95, 3.25, 1, 0, .92, 0); j.text('unit', 'км', XB, 120); j.text('cap', label, FS('SemiBold'), 52); j.title(kick, None, src=src)
    j.sound(0, 'whoosh', d=1.1, a=700, b=260, p=.6, g=.4); j.sound(.85, 'zip', d=2.3, g=.3); j.sound(3.2, 'boom', g=.7); j.sound(3.2, 'bell', n=74, g=.24)


def route(j, a, b, na, nb, label, kick='Маршрут', src=None, a2=None):
    """11. Маршрут со счётчиком километров: камера летит за линией."""
    d = km(a, b); w = d / 6371; u = lambda s: tuple(np.degrees([math.atan2(v[1], v[0]), math.asin(v[2])]) for v in [(lambda x, y, k: (np.sin((1 - k) * w) * x + np.sin(k * w) * y) / np.sin(w))(xyz(*a), xyz(*b), s)])[0]
    D = max(.10, min(.55, w * .62)); hd = math.atan2((b[0] - a[0]) * math.cos(math.radians(a[1])), b[1] - a[1]); hd = max(-.9, min(.9, hd)) * .75; j.kf(0, a[0], a[1], D * 1.9, .25, 0, .5, .52); j.kf(1.0, *u(.06), D, 1.0, hd, .5 if j.v else .56, .64); j.kf(3.3, *u(.94), D, 1.0, hd * .8, .5 if j.v else .56, .62); j.kf(4.6, *u(.5), max(D * 1.7, w * 1.65), .45, 0, .5 if j.v else .70, .58); j.f('ap', 6)
    j.arc(a, b, .010 + .05 * w, .95, 2.35, 1); j.mark(a, .45, 1, 0); j.mark(b, 3.2, 1.2, 1); j.tw, j.hb = 560, 480; j.lab(a, na.upper(), None, None, .5, 99, 1, 56); j.lab(b, nb.upper(), None, None, 2.7, 99, 1, 56); j.f('cnt', 0, round(d), .95, 3.3, 1, 0, .92, 0); j.text('unit', 'км', XB, 120); j.text('cap', label, FS('SemiBold'), 50); j.title(kick, None, src=src)
    if a2: j.hi(a2, a[0], a[1], .2, .8, a=.7)
    j.sound(0, 'whoosh', d=1.0, a=500, b=900, p=.6, g=.35); j.sound(.95, 'whoosh', d=2.4, a=300, b=700, p=.5, g=.45); [j.sound(.95 + 2.35 * k / 12, 'tick', g=.12, f=1400 + 120 * k) for k in range(12)]; j.sound(3.3, 'boom', g=.75); j.sound(3.3, 'bell', n=81, g=.26)


def energy(j, a2, states, title, sub, kick='Энергетика', src=None):
    """13. Энергетика: огни страны; в названных областях свет мигает и гаснет. states: область → 'off' | 'part'."""
    C = country(a2); m = META[a2]; c = m['c']; R = [r for r in data('admin1') if r['a2'] == a2]; idx = {r['n']: i + 1 for i, r in enumerate(R)}
    p, _ = lattice(c[0], c[1], m['r'] * 6371 * 1.35, 13.5); p = p[inside(C['p'], p[:, 0], p[:, 1])]; w = np.zeros(len(p))
    for r in R: w[inside(r['p'], p[:, 0], p[:, 1])] = idx[r['n']]
    j.cloud('ua', p, w, 1.); j.xc('ua', (.30, .44, .60), .42, .00050, .35, .7, 2); rng = np.random.default_rng(9); T = [(float(t[1]), float(t[2]), max(4000., float(t[3] or 0))) for t in data('towns') if abs(float(t[1]) - c[0]) < 17 and abs(float(t[2]) - c[1]) < 11]
    L = light([(a, b) for a, b, _ in T], [q for *_, q in T], rng, 9000, 260); ex = []                    # мелкие огни — вдоль дорог
    for r in data('hydro')['roads']:
        for l in r['l']:
            l = np.array(l, float)
            if abs(l[0, 0] - c[0]) > 17 or abs(l[0, 1] - c[1]) > 11: continue
            for a, b in zip(l[:-1], l[1:]): k = max(1, int(np.hypot(*(b - a)) / .035)); ex.append(a + (b - a) * rng.random(k)[:, None])
    ex = np.concatenate(ex); L = np.concatenate([L, np.concatenate([ex + rng.normal(0, .012, ex.shape), .08 + .45 * rng.random((len(ex), 1)) ** 4], 1)]); q = np.zeros(len(L)); inn = inside(C['p'], L[:, 0], L[:, 1])
    for r in R: q[inside(r['p'], L[:, 0], L[:, 1])] = idx[r['n']]
    q[~inn] = 0; I = np.clip(L[:, 2] / 2, .01, .98) * np.where(inn, 1, .45); j.cloud('li', L[:, :2], q + 0 + I * .999 + 0, 1.); j.L[-1] = j.L[-1]; j.xc('li', (1, .64, .28), 2.6, .00004, .15, .5, 3)
    j.kf(0, c[0], c[1] - 3, 1.05, .25, -.12, .5 if j.v else .62, .54); j.kf(2.4, c[0], c[1] - (.4 if j.v else .2), .40 if j.v else .37, .50, .03, .5 if j.v else .665, .60 if j.v else .55); j.f('drift', .015, .010); j.f('ap', 3); j.f('wo', 1, .45, 0, .8, 0, 1); j.pol(max(C['p'], key=len), 2, .3, .8); k = 0
    for n, s in states.items():
        r = next(x for x in R if x['n'].startswith(n)); t0 = 1.5 + k * .32; j.raw('reg', idx[r['n']], 2 if s == 'off' else 1, t0, *((1.0, .07, .05) if s == 'off' else (1.0, .42, .06))); [j.pol(p + [p[0]], 3 if s == 'off' else 4, t0 + .1, .3) for p in r['p'] if len(p) > 25]; j.lab((r['lx'], r['ly']), r['n'].replace(' область', ''), None, None, t0 + .25, 99, 1, 40, 'Bold'); j.sound(t0, 'off', g=.35); k += 1
    j.title(kick, title, sub, src); j.sound(0, 'whoosh', d=1.6, a=300, b=500, p=.6, g=.3)


def weather(j, c, temps, wind, title, sub, kick='Погода', a2='UA', src=None):
    """14. Погода: поток ветра и снега по карте, температура на городах. wind = (куда дует, град; сила 0–1)."""
    j.kf(0, c[0], c[1] - 2, 1.0, .35, -.14, .5 if j.v else .62, .55); j.kf(1.9, c[0], c[1], .42 if j.v else .37, .72, .02, .5 if j.v else .66, .60 if j.v else .60); j.f('drift', .02, .010); j.f('ap', 4); j.hi(a2, c[0], c[1], .3, .8, a=.55); j.f('acc', .25, .62, 1, .75, .92, 1); j.f('wind', c[0], c[1], wind[0], .05 + .16 * wind[1], 8000, .3); j.f('wo', 1, .55, .7, .6, .4, 1)
    for i, (n, lo, la, t) in enumerate(temps): j.mark((lo, la), 1.2 + i * .16, .8, 2); j.lab((lo, la), ('−%d°' % -t if t < 0 else '+%d°' % t if t > 0 else '0°'), n, None, 1.25 + i * .16, 99, 1, 72, 'ExtraBold'); j.sound(1.25 + i * .16, 'bell', n=86 + i * 2, g=.10)
    j.title(kick, title, sub, src); j.sound(0, 'wind', d=j.dur, g=.45)


def points(j, items, title, sub=None, kick='На карте', a2='UA', src=None, c=None, D=None, low=False):
    """18. Несколько точек: города загораются по очереди, у каждого — число или слово. low — внизу субтитры: точки выше и теснее (28.12)."""
    P = np.array([(lo, la) for _, lo, la, _ in items]); c = c or tuple(P.mean(0)); sp = max(km(c, p) for p in P) / 6371; D = D or max(.10, sp * (5.4 if low else 4.3)); py = .60 if not low else .56 if j.v else .52
    j.kf(0, c[0] - 2, c[1] - 2, D * 2.2, .25, -.15, .5, .52); j.kf(1.3, c[0], c[1], D, .62, .02, .5 if j.v else .71, py); j.f('drift', .03, .012); j.f('ap', 5); j.hi(a2, c[0], c[1], .3, .8)
    for i, (n, lo, la, s) in enumerate(items): t = 1.1 + i * .55; j.mark((lo, la), t, 1.15, 0); j.lab((lo, la), n.upper(), s, None, t + .05, 99, 1, 48); j.sound(t, 'bell', n=(74, 77, 81, 84, 86)[i % 5], g=.24); j.sound(t, 'boom', g=.4)
    j.title(kick, title, sub, src); j.sound(0, 'whoosh', d=1.2, a=700, b=260, p=.6, g=.4)
