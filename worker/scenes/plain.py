"""plain.py — сцены без карты: числа, цитата, документ, хроника, схема, персона, было/стало, финал и наука."""
import math
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from lib import *
from maps import icon

INK, RD = (242, 240, 234), (229, 57, 53)


def count(j, n, ic, cap, kick, title=None, unit=None, per=1, per_t=None, src=None, pre=None):
    """2. Счётчик: каждый предмет — одна штука (или per штук), число растёт вместе с ними."""
    j.m('icon', icon(ic, 256), 0); j.f('n', n, per); j.title(kick, title, src=src); j.para('cap', cap); pre and j.text('pre', pre, FS('SemiBold'), 58)
    if unit: j.text('unit', unit, XB, 120)
    if per > 1: j.text('per', per_t or '1 знак = %d' % per, FS('Medium'), 40)
    nn = -(-n // per); TT = min(2.4, .5 + nn * .16)
    for i in range(min(nn, 40)): u = (i + .5) / min(nn, 40); j.sound(.45 + TT * u ** .85, 'tick', f=1200 + 1500 * u, g=.20 if nn <= 12 else .12); (nn <= 12) and j.sound(.45 + TT * u ** .85, 'thud', g=.20)
    j.sound(.45 + TT, 'boom', g=.75); j.sound(.45 + TT, 'bell', n=81, g=.24)


def number(j, v, label, kick=None, pre=None, unit=None, suf='', dec=0, src=None):
    """26. Большое число: огни расходятся волной, пока оно растёт. suf — знак вплотную (% или +), unit — слово под числом, pre — «почти», «около»."""
    TT = 1.0 if v < 20 else 1.5; j.f('v', v, dec, TT); suf and j.f('suf', ord(suf)); pre and j.text('pre', pre, FS('SemiBold'), 58); unit and j.text('unit', unit, XB, 104 if j.v else 100)
    [j.text('l%d' % i, l, FS('SemiBold'), 52) for i, l in enumerate(wrap(label, FS('SemiBold'), 900 if j.v else 1200, [52], 3)[0])] if label else None; j.title(kick, None, src=src); j.sound(.45, 'rise', d=TT, f0=150, f1=560, g=.26); j.sound(.35, 'whoosh', d=TT + .3, a=260, b=1500, p=.8, g=.34)
    for i in range(18): j.sound(.45 + TT * (1 - (1 - i / 18) ** .6), 'tick', f=1300 + 70 * i, g=.10)
    j.sound(.45 + TT, 'boom', g=.75); j.sound(.45 + TT, 'bell', n=81, g=.24)


def tally(j, rows, kick=None, src=None, top=None):
    """27. Сводка: чего и сколько — строка за строкой. rows = [(секунда, число, подпись, значок, «почти» или None, сбили?)], до четырёх."""
    n = len(rows); st, z = ({1: (400, .95), 2: (400, .88), 3: (320, .74)}.get(n, (252, .56)) if j.v else {1: (300, .95), 2: (330, .82), 3: (240, .60)}.get(n, (186, .47))); y0 = max((top or 300) + 150, 800 - st * (n - 1) / 2 - 40) if j.v else 585 - st * (n - 1) / 2 - 20 * z; x0, xi = (320, 178) if j.v else (760, 600); j.f('ty', y0, st, z, xi, x0)
    j.f('tt', *[r[0] for r in rows]); j.f('tv', *[r[1] for r in rows]); j.f('tk', *[1 if r[5] else 0 for r in rows]); j.f('tx', *[j.para('tl%d' % i, r[2], None, 50, 640 if j.v else 1050, 2) for i, r in enumerate(rows)]); ids = {k: icon(k, 256) for k in {r[3] for r in rows}}; j.f('ts', *[(.70 if n < 4 else .55) * (1.0 if r[3] == 'missile' else .85) for r in rows])
    for i, r in enumerate(rows): j.m('ic%d' % i, ids[r[3]], 0); r[4] and j.text('tp%d' % i, r[4], FS('SemiBold'), 52)
    j.title(kick, None, src=src)
    for i, r in enumerate(rows): j.sound(max(0, r[0] - .18), 'whoosh', d=.42, a=1600, b=320, p=.7, g=.4); j.sound(r[0] + .16, 'pop' if r[5] else 'boom', g=.45 if r[5] else .55); [j.sound(r[0] + .06 * k, 'tick', f=1100 + 90 * k, g=.08) for k in range(9)]


def compare(j, a, b, na, nb, ratio, rcap, kick, title, dec=0, src=None):
    """8. Сравнение двух чисел: столбцы в одном масштабе."""
    j.f('a', a, dec); j.f('b', b); j.text('n0', na, FS('SemiBold'), 46); j.text('n1', nb, FS('SemiBold'), 46); j.text('ratio', ratio, XC, 170 if not j.v else 160); j.text('rcap', rcap, FS('SemiBold'), 50); j.title(kick, title, src=src, width=None if j.v else 760)
    j.sound(.5, 'rise', d=1.1, f0=200, f1=200 + 500 * a / max(a, b), g=.22); j.sound(1.35, 'rise', d=1.4, f0=200, f1=200 + 700 * b / max(a, b), g=.28); j.sound(2.75, 'boom', g=.6); j.sound(3.05, 'boom', g=.5); j.sound(3.05, 'bell', n=81, g=.26)


def money(j, v, cur, unit, cap, conv=(), dec=1, kick='Деньги', before=True, src=None, pre=None):
    """12. Деньги: монеты ложатся в стопки, сумма и во что она переводится."""
    j.f('v', v, dec, ord({'$': '$', '€': 'e', '₴': 'h'}[cur]) if cur else 0, 1 if before else 0); unit and j.text('unit', unit, XB, 120); j.para('cap', cap, None, 52); pre and j.text('pre', pre, FS('SemiBold'), 58); [j.text('c%d' % i, c, FS('Medium'), 46) for i, c in enumerate(conv)]; j.title(kick, None, src=src); j.f('acc', 1, .42, .08, 1, .78, .42); rng = np.random.default_rng(3)
    for i in range(26): j.sound(.35 + .2 + 2.1 * i / 26, 'coin', g=float(rng.uniform(.10, .20)), pan=float(rng.uniform(-.6, .6)), f=float(rng.uniform(.9, 1.25)))
    j.sound(2.55, 'boom', g=.6); j.sound(2.55, 'bell', n=79, g=.24)


def percent(j, p, cap, opts, kick, title, src=None, dec=0):
    """17. Процент или опрос: сто делений, горит столько, сколько есть; рядом остальные ответы."""
    j.f('p', p, dec); opts or title or j.v or j.f('cx', .5); far = font(FS('SemiBold'), 44).getlength(cap) > (330 if j.v and opts else 470); j.para('cap', cap, None, 48, 860 if j.v else 760, 3 if j.v else 2, True) if far else j.text('cap', cap, FS('SemiBold'), 44); far and j.f('capy', 420 if j.v else 352); j.f('ov', *[v for _, v in opts]); [j.text('o%d' % i, n, FS('Medium'), 44) for i, (n, _) in enumerate(opts)]; j.title(kick, title, src=src, width=None if j.v else 700); j.sound(.45, 'rise', d=1.85, f0=160, f1=620, g=.22)
    for i in range(24): j.sound(.45 + 1.85 * (1 - (1 - i / 24) ** .5), 'tick', f=1500 + 60 * i, g=.10)
    j.sound(2.28, 'boom', g=.7); j.sound(2.28, 'bell', n=81, g=.24)


def growth(j, xs, ys, unit, kick, title, base=0, dec=0, src=None):
    """23. График с ростом: камера идёт за линией, потом показывает всё."""
    j.f('y', *ys); j.f('base', base, dec); step = max(1, math.ceil(len(xs) / (5 if j.v else 8))); [j.text('x%d' % i, x, FS('Medium'), 40) for i, x in enumerate(xs) if (i % step == 0 and len(xs) - 1 - i >= step * .8) or i == len(xs) - 1]; j.text('unit', unit, XB, 100); j.title(kick, title, src=src); lo, hi = min(ys), max(ys)
    for i, y in enumerate(ys[1:]): u = (i + 1) / (len(ys) - 1); j.sound(.45 + 2.45 * (u ** .75), 'bell', n=int(62 + 26 * (y - lo) / max(1e-6, hi - lo)), g=.14)
    j.sound(2.9, 'boom', g=.7); j.sound(2.3, 'whoosh', d=1.3, a=700, b=300, p=.5, g=.35)


def quote(j, text, key, who, role, kick='Цитата', src=None, speed=None, top=None):
    """5. Цитата: слова появляются по одному (в монтаже — ровно по голосу), главная фраза — под маркером. top — короткие: автор сверху и сразу, слова ниже,
    справа место под кнопки площадки. Моменты слов — j.beats['w']: [(когда слово встало, слово)]."""
    w = (950 if top is None else 850) if j.v else 1560; f0 = lambda t, z, m: min(z, int(z * m / max(1, font(FS('Bold'), z).getlength(t)))); rh = 0
    if top is not None: j.text('who', who, FS('Bold'), max(34, f0(who, 56, 560))); rh = (j.para('role', role, FS('Medium'), 42, 820, 2) + 56) if role else 0
    hmax = j.H * (.52 if j.v else .50) if top is None else 1395 - (top + 60 + rh + 60)
    best = None
    for z in range(104 if j.v else 112, 40, -3):
        L, bad = (wrap('«%s»' % text, FS('Bold'), w, [z], 9 if j.v else 6)[0], 0) if top is None else flow('«%s»' % text, font(FS('Bold'), z), w); lh = int(z * 1.24)
        if max(font(FS('Bold'), z).getlength(l) for l in L) <= w * 1.02 and len(L) * lh <= hmax:
            if top is None: break
            if best is None or z / 100 - 2.2 * bad > best[0]: best = (z / 100 - 2.2 * bad, z, L)      # чуть мельче, зато строки ровные
            if z < best[1] * .8: break
    if best: z, L = best[1:]; lh = int(z * 1.24)
    f = font(FS('Bold'), z); x, y = [], []; ks = key.split(); flat = [q for l in L for q in l.split()]; cl = lambda s: re.sub(r'[«».,!?:;—]', '', s).lower(); kw = [cl(k) for k in ks]; st = next((i for i in range(len(flat)) if [cl(q) for q in flat[i:i + len(kw)]] == kw), -1); n = 0; hl, boxes = [], []
    for r, l in enumerate(L):
        cx_ = 0.; hx = None
        for q in l.split():
            a, b = mask(q, f); j.m('w%d' % n, a, b, q); x.append(cx_ - 3); y.append(r * lh); on = st >= 0 and st <= n < st + len(kw); hl.append(1 if on else 0)
            if on: hx = (hx[0] if hx else cx_, cx_ + f.getlength(q))
            cx_ += f.getlength(q + ' '); n += 1
        if hx: boxes += [hx[0] - 14, r * lh - z * .86, hx[1] - hx[0] + 28, z * 1.12]
    TT = speed or (max(1.5, len(text) / 16) if top is None else max(1.5, min(3.2, n * .15))); hgt = len(L) * lh; oy = (j.H * (.45 if j.v else .475)) - hgt / 2 + z * .8 if top is None else top + 60 + rh + 60 + min(120, (hmax - hgt) * .4) + z * .8; j.f('nw', n, TT); [j.f(k, *v) for k, v in (('wx', x), ('wy', y), ('wh', hl))]; boxes and j.f('hb', *boxes); j.f('org', (64 if top is None else j.x0) if j.v else 150, oy, hgt + 46); j.beats = {'w': [(.45 + TT * i / n + .14, q) for i, q in enumerate(flat)]}
    if top is None: j.text('who', who, FS('Bold'), 54); j.text('role', role, FS('Medium'), 40)
    else: j.f('whoy', top + 46, .05, 48 + rh if rh else 56); j.f('sung', .17)
    j.m('qm', *mask('“', font(XC, 420))); j.title(kick, None, src=src)
    for i in range(n): j.sound(.45 + TT * i / n, 'tick', f=900, g=.05)
    j.sound(.45 + TT + .22, 'swipe', g=.35); j.sound(.45 + TT + .45, 'boom', g=.5)


def page(title, lines, hl, note='ПРИМЕР ДОКУМЕНТА', w=1500):
    """Лист для сцены «документ»: настоящий текст, номера строк hl — под маркер. Можно подать и фото документа."""
    h = int(w * 1.414); im = Image.new('RGB', (w, h), (236, 233, 225)); d = ImageDraw.Draw(im); f = font(FS('Regular'), 40); fb = font(FS('Bold'), 58); fs = font(FS('Medium'), 34); d.text((130, 120), note, font=fs, fill=(150, 60, 55)); d.line((130, 178, w - 130, 178), fill=(120, 118, 112), width=3); y = 230
    for l in wrap(title, FS('Bold'), w - 260, [58], 3)[0]: d.text((130, y), l, font=fb, fill=(28, 28, 30)); y += 74
    y += 40; box = []
    for i, t in enumerate(lines):
        for l in wrap(t, FS('Regular'), w - 260, [40], 6)[0]:
            if i in hl: box += [124 / w, (y - 6) / h, (142 + f.getlength(l)) / w, (y + 52) / h]
            d.text((130, y), l, font=f, fill=(34, 34, 36)); y += 60
        y += 22
    a = np.asarray(im).astype(np.float32); rng = np.random.default_rng(2); n = np.asarray(Image.fromarray((rng.random((h // 6, w // 6)) * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC), np.float32) / 255 - .5; a += n[..., None] * 9; return Image.fromarray(a.clip(0, 255).astype(np.uint8)), box


def doc(j, im, box, kick, title, cap=None, src=None):
    """6. Документ: лист в пространстве, камера находит строку, маркер её отмечает."""
    j.img('page', im); j.f('hl', *box); j.title(kick, title, src=src, width=None if j.v else 560); cap and j.text('cap', cap, FS('SemiBold'), 50 if not j.v else 46); j.sound(.1, 'paper', g=.35); j.sound(.55, 'whoosh', d=1.7, a=300, b=800, p=.55, g=.4); [j.sound(2.15 + i * .35, 'swipe', g=.4) for i in range(len(box) // 4)]; j.sound(2.75, 'boom', g=.45)


def timeline(j, ev, kick, src=None):
    """7. Хроника: события на светящейся нити, камера идёт от одного к другому."""
    n = len(ev); j.f('n', n)
    for i, (tm, tx) in enumerate(ev):
        j.text('tm%d' % i, tm, XC, 210 if j.v else 230)
        for k, l in enumerate(wrap(tx, FS('Medium'), 760 if j.v else 1000, [48], 3)[0]): j.text('e%d_%d' % (i, k), l, FS('Medium'), 48)
    j.title(kick, None, src=src); st = (j.dur - 1.3) / n
    for i in range(n): t = .55 + i * st; j.sound(t - .3, 'whoosh', d=.6, a=500, b=1300, p=.6, g=.28); j.sound(t, 'boom', g=.5); j.sound(t, 'bell', n=(74, 77, 81, 84, 86, 89)[i % 6], g=.24)


def card(n, title, note, w=1080, h=605):
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(im); d.rectangle((0, 0, w, h), fill=(30, 34, 41, 255)); a = np.asarray(im).copy(); g = np.linspace(1.25, .80, h)[:, None]; a[..., :3] = (a[..., :3] * g[..., None]).clip(0, 255); im = Image.fromarray(a); d = ImageDraw.Draw(im); d.text((64, 26), str(n), font=font(XC, 190), fill=RD); L, z = wrap(title.upper(), XC, w - 130, range(124, 60, -4), 2); y = 252 if len(L) == 2 else 300
    for l in L: d.text((64, y), l, font=font(XC, z), fill=INK); y += int(z * .98)
    y += 26
    for l in wrap(note, FS('Medium'), w - 130, [46, 42, 38], 2)[0]: d.text((66, y), l, font=font(FS('Medium'), 44), fill=(170, 173, 176)); y += 54
    return im


def steps(j, st, kick, title, src=None):
    """15. Схема процесса: 3–5 шагов, между карточками бежит свет."""
    n = len(st); j.f('n', n, 605 / 1080); [j.img('c%d' % i, card(i + 1, a, b), a + ' ' + b) for i, (a, b) in enumerate(st)]; j.title(kick, title, src=src, width=None if j.v else 1500, size=112 if j.v else 96, nmax=2); q = (j.dur - 2.1) / n
    for i in range(n): t = .5 + i * q; j.sound(t, 'boom', g=.45); j.sound(t, 'bell', n=(74, 77, 79, 81, 84)[i % 5], g=.22); i and j.sound(t - .34, 'zip', d=.4, g=.25)
    j.sound(j.dur - 1.6, 'whoosh', d=1.0, a=900, b=300, p=.5, g=.35)


def silhouette(w=900, h=1120):
    """Условный портрет для пробы. В выпуске — только настоящее фото из источника."""
    y, x = np.mgrid[0:h, 0:w]; g = np.exp(-(((x / w - .30) * 1.9) ** 2 + ((y / h - .26) * 1.6) ** 2)); a = np.stack([44 + 120 * g, 46 + 92 * g, 54 + 74 * g], -1); s = Image.new('L', (w, h), 0); d = ImageDraw.Draw(s); d.ellipse((w * .32, h * .17, w * .68, h * .55), fill=255); d.rounded_rectangle((w * .42, h * .48, w * .58, h * .68), 40, fill=255); d.polygon([(w * .42, h * .62), (w * .16, h * .74), (w * .06, h * .90), (w * .03, h), (w * .97, h), (w * .94, h * .90), (w * .84, h * .74), (w * .58, h * .62)], fill=255); s = s.filter(ImageFilter.GaussianBlur(12)).point(lambda v: 255 if v > 128 else 0).filter(ImageFilter.GaussianBlur(1.5)); m = np.asarray(s, np.float32) / 255; e = m * (1 - np.asarray(s.filter(ImageFilter.GaussianBlur(22)), np.float32) / 255) * (1 - np.clip((x / w - .35) / .3, 0, 1)); b = np.stack([24 + 230 * e, 25 + 170 * e, 30 + 130 * e], -1); a = a * (1 - m[..., None]) + b * m[..., None]; return Image.fromarray(a.clip(0, 255).astype(np.uint8))


def person(j, photo, name, role, facts, kick='Кто это', src=None):
    """16. Персона: фото из источника, имя, должность, 2–3 факта."""
    j.img('ph', photo); L, z = wrap(name.upper(), XC, 950 if j.v else 960, range(170, 90, -4), 2); [j.text('nm%d' % i, l, XC, z) for i, l in enumerate(L)]; [j.text('rl%d' % i, l, FS('SemiBold'), 48) for i, l in enumerate(wrap(role, FS('SemiBold'), 940, [48], 2)[0])]; [j.text('ft%d' % i, l, FS('Medium'), 44) for i, l in enumerate(facts)]; j.title(kick, None, src=src); j.sound(0, 'whoosh', d=1.0, a=400, b=1200, p=.5, g=.4); j.sound(.45, 'boom', g=.65); [j.sound(1.3 + i * .28, 'tick', f=1500 + 200 * i, g=.2) for i in range(len(facts))]


def city(W, H, on, seed=4):
    """Рисованный город для пробы «было — стало»: с огнями и без."""
    rng = np.random.default_rng(seed); y = np.linspace(0, 1, H)[:, None]; a = np.zeros((H, W, 3), np.float32); top, bot = ((16, 22, 44), (92, 74, 84)) if on else ((7, 10, 20), (24, 29, 42)); a[:] = np.array(top) * (1 - y[..., None]) + np.array(bot) * y[..., None]; im = Image.fromarray(a.clip(0, 255).astype(np.uint8)); d = ImageDraw.Draw(im); k = H / 1080 if W > H else W / 1080 * 1.1
    for _ in range(420 if not on else 90): x, yy, c = rng.integers(0, W), rng.integers(0, int(H * .6)), int(rng.integers(70, 210)); d.point((int(x), int(yy)), fill=(c, c, c))
    for l in range(3):
        x = -60.; base = int(H * (.52 + .10 * l)); col = [(34, 36, 50), (24, 26, 36), (15, 16, 22)][l] if on else [(17, 20, 29), (12, 14, 20), (7, 8, 12)][l]
        while x < W:
            w = float(rng.uniform(90, 230)) * k * (.8 + .35 * l); h = float(rng.uniform(.10, .34 if l < 2 else .24)) * H; t = base - h; d.rectangle((x, t, x + w, H), fill=col); s = 15 * k * (.8 + .35 * l); nx = int((w - s) / (s * 1.7)); ny = int((H - t) / (s * 2.1))
            if rng.random() < .3: d.rectangle((x + w * .45, t - 46 * k, x + w * .47, t), fill=col)
            for i in range(nx):
                for q in range(ny):
                    r = rng.random(); wx = x + s * .8 + i * s * 1.7; wy = t + s * 1.1 + q * s * 2.1; lit = r < (.46 if on else .012)
                    if lit: c = [(255, 206, 128), (255, 188, 96), (246, 226, 188), (190, 212, 255)][int(rng.integers(0, 4))]; f = float(rng.uniform(.55, 1)); d.rectangle((wx, wy, wx + s * .85, wy + s * 1.15), fill=tuple(int(v * f) for v in c))
                    elif r > .5: d.rectangle((wx, wy, wx + s * .85, wy + s * 1.15), fill=tuple(int(v * 1.35) for v in col))
            x += w + float(rng.uniform(4, 40)) * k
    b = np.asarray(im, np.float32); g = np.asarray(im.filter(ImageFilter.GaussianBlur(16 * k)), np.float32); return Image.fromarray((b + g * (.55 if on else .12)).clip(0, 255).astype(np.uint8))


def before(j, A, B, la, la2, lb, lb2, kick, title, src=None):
    """9. Было — стало: шторка света между двумя снимками одного места."""
    j.img('A', A); j.img('B', B); j.text('la', la, XC, 130); j.text('la2', la2, FS('Medium'), 42); j.text('lb', lb, XC, 130); j.text('lb2', lb2, FS('Medium'), 42); j.title(kick, title, src=src, width=None if j.v else 1500, size=112 if j.v else 96, nmax=2); j.sound(.9, 'zip', d=1.4, g=.35); j.sound(2.3, 'boom', g=.6); j.sound(2.7, 'zip', d=.9, g=.25)


def outro(j, lines, btn, nxt=None):
    """20. Финал: планета, название, что дальше; в горизонтальном — места под следующие видео YouTube."""
    j.f('geo', 1); [j.text('lg%d' % i, t, MB, (168 if j.v else 122)) for i, t in enumerate(('БЕЗ', 'СКАЗОК') if j.v else ('БЕЗ СКАЗОК',))]; [j.text('ln%d' % i, l, FS('SemiBold' if i == 0 else 'Medium'), 52 if i == 0 else 42) for i, l in enumerate(lines)]; btn and j.text('btn', btn, FS('Bold'), 50); nxt and not j.v and (j.text('nx', nxt[0], FS('Medium'), 38), j.text('nx2', nxt[1], FS('Medium'), 38))
    for i, m in enumerate((74, 81, 86)): j.sound(.55 + .13 * i, 'bell', n=m, g=.34); j.sound(.55 + .13 * i, 'bell', n=m - 12, g=.18)
    j.sound(.1, 'boom', g=.7); [j.sound(.62 + .22 * i + .9, 'bell', n=(86, 89, 91, 93, 96, 98)[i], g=.08) for i in range(6)]


def atom(j, name, p, n, shells, kick='Из чего это', src=None):
    """22. Атом: ядро и электроны по оболочкам."""
    j.f('atom', p, n); j.f('shell', *shells); w = lambda k, a, b, c: a if k % 10 == 1 and k % 100 != 11 else b if k % 10 in (2, 3, 4) and k % 100 not in (12, 13, 14) else c; e = sum(shells); [j.text('ft%d' % i, t, FS('SemiBold'), 48) for i, t in enumerate(('%d %s' % (p, w(p, 'протон', 'протона', 'протонов')), '%d %s' % (n, w(n, 'нейтрон', 'нейтрона', 'нейтронов')), '%d %s' % (e, w(e, 'электрон', 'электрона', 'электронов'))))]; j.title(kick, name, src=src); j.sound(0, 'whoosh', d=1.4, a=1200, b=300, p=.4, g=.35); j.sound(.1, 'hum', d=j.dur, g=.16); [j.sound(1.2 + .3 * i, 'bell', n=(74, 79, 86)[i], g=.2) for i in range(3)]


def scale(j, items, kick, title, src=None):
    """25. Масштаб: предметы по-настоящему в одном масштабе, камера отъезжает."""
    j.f('dia', *[d for _, d, _, _ in items]); j.f('kind', *[k for *_, k in items]); [(j.text('n%d' % i, n.upper(), XC, 150 if j.v else 132), j.text('k%d' % i, s, FS('SemiBold'), 48 if j.v else 44)) for i, (n, _, s, _) in enumerate(items)]; j.title(kick, title, src=src); st = (j.dur - 1.2) / len(items); [(j.sound(.2 + i * st - .3, 'whoosh', d=.9, a=900, b=260, p=.6, g=.4), j.sound(.2 + i * st + .3, 'boom', g=.35 + .12 * i, f=110 - 14 * i)) for i in range(1, len(items))]; j.sound(.2, 'boom', g=.4)


def cutaway(j, lay, kick, title, src=None):
    """24. Разрез: что внутри, по слоям."""
    [(j.text('n%d' % i, a, FS('Bold'), 46), j.text('k%d' % i, b, FS('Medium'), 38)) for i, (a, b) in enumerate(lay)]; j.title(kick, title, src=src, width=None if j.v else 640); j.sound(.5, 'rumble', d=1.6, g=.5); j.sound(1.85, 'boom', g=.7); [j.sound(1.8 + .32 * i, 'bell', n=(81, 77, 74, 69)[i], g=.2) for i in range(len(lay))]


def orbit(j, facts, kick, title, r=1.064, way=(2, -14, 74, 44), src=None):
    """21. Орбита: спутник, высота, виток."""
    im = Image.new('L', (520, 260), 0); d = ImageDraw.Draw(im); [d.rectangle(b, fill=v) for b, v in (((20, 70, 190, 190), 150), ((330, 70, 500, 190), 150), ((205, 118, 315, 142), 255), ((232, 84, 288, 176), 255))]; [d.line((x, 70, x, 190), fill=40, width=5) for x in list(range(62, 190, 43)) + list(range(372, 500, 43))]; [d.line((x, 130, x + 170, 130), fill=40, width=5) for x in (20, 330)]; j.m('sat', *trim(np.asarray(im.resize((260, 130), Image.LANCZOS)), 0, 2)); j.f('geo', 1); j.f('orb', r, *way); [(j.text('fv%d' % i, a, XC, 92), j.text('ft%d' % i, b, FS('Medium'), 42)) for i, (a, b) in enumerate(facts)]; j.title(kick, title, src=src, width=None if j.v else 640); j.sound(0, 'whoosh', d=2.4, a=260, b=900, p=.5, g=.4); [j.sound(1.0 + .4 * i, 'bell', n=(79, 84, 88)[i], g=.2) for i in range(len(facts))]
