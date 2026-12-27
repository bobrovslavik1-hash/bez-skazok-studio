"""Готовит всё, из чего рисует reel.c: буквы, планету, огни городов, дороги, границы, цифры канала, текстуру кода."""
import json, struct, math, re, os
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage as ndi

W = '/home/claude/tishina/worker'
XC = W + '/fonts/FiraSansExtraCondensed-Black.ttf'
XB = W + '/fonts/FiraSansExtraCondensed-ExtraBold.ttf'
MB = W + '/fonts/Montserrat-ExtraBold.ttf'
FS = '/usr/share/fonts/truetype/google-fonts/ofl/firasans/FiraSans-%s.ttf'
rng = np.random.default_rng(7)
os.makedirs('bin', exist_ok=True)


# ---------- буквы ----------
def font(path, size, wght=None):
    f = ImageFont.truetype(path, size)
    if wght:
        f.set_variation_by_axes([wght])
    return f


def mask(text, f, track=0.0, pad=3):
    if track:
        w = int(sum(f.getlength(c) + track for c in text)) + 8
    else:
        w = int(f.getlength(text)) + 8
    asc, desc = f.getmetrics()
    im = Image.new('L', (w + 40, asc + desc + 40), 0)
    d = ImageDraw.Draw(im)
    if track:
        x = 20.0
        for c in text:
            d.text((x, 20), c, font=f, fill=255); x += f.getlength(c) + track
    else:
        d.text((20, 20), text, font=f, fill=255)
    a = np.asarray(im)
    ys, xs = np.nonzero(a > 2)
    x0, x1, y0, y1 = xs.min() - pad, xs.max() + pad + 1, ys.min() - pad, ys.max() + pad + 1
    a = a[max(0, y0):y1, max(0, x0):x1]
    return a, int(asc + 20 - max(0, y0))


def fit(text, path, width, **k):
    s = 100
    a, _ = mask(text, font(path, s), **k)
    s = int(s * width / a.shape[1])
    while mask(text, font(path, s), **k)[0].shape[1] > width:
        s -= 1
    return s


M = []


def add(name, a, base):
    M.append((name, np.ascontiguousarray(a, np.uint8), base))


def T(name, text, path, size, track=0.0, wght=None):
    a, b = mask(text, font(path, size, wght), track)
    add(name, a, b)


class Mono:
    """JetBrains Mono: латиница и кириллица лежат в двух файлах."""
    def __init__(s, size, w=600):
        s.l, s.c = font('jbm_lat.ttf', size, w), font('jbm_cyr.ttf', size, w)
        s.adv = s.l.getlength('0')

    def pick(s, ch):
        return s.c if 'А' <= ch <= 'я' or ch in 'ёЁ' else s.l

    def mask(s, text, pad=2):
        asc, desc = s.l.getmetrics()
        im = Image.new('L', (int(s.adv * len(text)) + 40, asc + desc + 40), 0)
        d = ImageDraw.Draw(im)
        for i, ch in enumerate(text):
            d.text((20 + i * s.adv, 20 + asc), ch, font=s.pick(ch), fill=255, anchor='ls')
        a = np.asarray(im); ys, xs = np.nonzero(a > 2)
        x0, x1, y0, y1 = xs.min() - pad, xs.max() + pad + 1, ys.min() - pad, ys.max() + pad + 1
        return a[y0:y1, x0:x1], int(asc + 20 - y0)


CW = 960
for n, t in (('NET', 'НЕТ'), ('KAMERY', 'КАМЕРЫ'), ('STOKOV', 'СТОКОВ'), ('AKTEROV', 'АКТЁРОВ'), ('TOLKO', 'ТОЛЬКО')):
    T(n, t, XC, fit('КАМЕРЫ', XC, CW) if n == 'NET' else fit(t, XC, CW))
s = fit('КОД', XC, CW * 3)
a, b = mask('КОД', font(XC, s)); add('KOD', a, b)
lab, n = ndi.label(a < 60)
edge = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])))
holes = [i for i in range(1, n + 1) if i not in edge]
cx = {i: ndi.center_of_mass(lab == i)[1] for i in holes}
o = min((i for i in holes if (lab == i).sum() > 5000), key=lambda i: cx[i])      # просвет буквы «О» (у «Д» — правее)
reg = ndi.binary_dilation(lab == o, iterations=8)
add('HOLE', np.where(reg, 255 - a, 0), b)
hy, hx = ndi.center_of_mass(lab == o)

for i, (n, t) in enumerate((('C1', 'ТИТРЫ'), ('C2', '3D'), ('C3', 'КАРТЫ'), ('C4', 'ДАННЫЕ'), ('C5', 'СИМУЛЯЦИИ'))):
    T(n, t, XB, 176)
mn = Mono(40, 700)
for i in range(1, 6):
    a, b = mn.mask('%02d' % i); add('N%d' % i, a, b)

dig = font(XC, 250)
cell = int(max(dig.getlength(c) for c in '0123456789'))
for c in '0123456789':
    asc, desc = dig.getmetrics()
    im = Image.new('L', (cell + 8, asc + desc)); ImageDraw.Draw(im).text((4 + (cell - dig.getlength(c)) / 2, 0), c, font=dig, fill=255)
    add('D' + c, np.asarray(im), asc)
T('KM', 'км', XB, 120)
hud = Mono(27, 500)
for c in '0123456789':
    asc, desc = hud.l.getmetrics()
    im = Image.new('L', (int(math.ceil(hud.adv)) + 2, asc + desc)); ImageDraw.Draw(im).text((1, asc), c, font=hud.l, fill=255, anchor='ls')
    add('H' + c, np.asarray(im), asc)
a, b = hud.mask('БЕЗ СКАЗОК'); add('HUD', a, b)
a, b = hud.mask(':'); add('HC', a, b)

T('ROUTE', 'Киев → Брюссель', FS % 'Medium', 46)
CITY = [('KYIV', 'КИЕВ', 30.523, 50.450), ('LVIV', 'ЛЬВОВ', 24.03, 49.84), ('WARSAW', 'ВАРШАВА', 21.01, 52.23), ('PRAGUE', 'ПРАГА', 14.44, 50.08),
        ('BERLIN', 'БЕРЛИН', 13.40, 52.52), ('BRUSSELS', 'БРЮССЕЛЬ', 4.352, 50.847)]
for n, t, lo, la in CITY:
    T('L_' + n, t, FS % 'SemiBold', 46, track=2.5)

T('VIEWS', 'просмотров у 19 выпусков', FS % 'Medium', 50)
T('YT', 'YouTube, 30 ноября – 25 декабря', FS % 'Regular', 38)
T('TOP', '5 800', XC, 96)
T('TOPD', '22 дек', FS % 'Medium', 34)
T('DAY0', '30 ноя', FS % 'Medium', 32)
T('DAY1', '25 дек', FS % 'Medium', 32)

ms = fit('СКАЗОК', MB, 900)
T('BEZ', 'БЕЗ', MB, ms)
T('SKAZOK', 'СКАЗОК', MB, ms)

# ---------- планета ----------
def xyz(lon, lat):
    lon, lat = np.radians(lon), np.radians(lat)
    return np.stack([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)], -1).astype(np.float32)


C = json.load(open(W + '/data/countries.json', encoding='utf-8'))
HY = json.load(open(W + '/data/hydro.json', encoding='utf-8'))
TW = json.load(open(W + '/data/towns.json', encoding='utf-8'))
K = 20                                                              # точек растра на градус
land = Image.new('L', (360 * K, 180 * K), 0); ld = ImageDraw.Draw(land)
ua = Image.new('L', (360 * K, 180 * K), 0); ud = ImageDraw.Draw(ua)
px = lambda ring: [((x + 180) * K, (90 - y) * K) for x, y in ring]
for c in C:
    for r in c['p']:
        if len(r) > 2:
            ld.polygon(px(r), fill=255)
            if c['a2'] == 'UA':
                ud.polygon(px(r), fill=255)
for l in HY['lakes']:
    for r in l['p']:
        if len(r) > 2:
            ld.polygon(px(r), fill=0)
land, ua = np.asarray(land), np.asarray(ua)
hit = lambda im, lon, lat: im[np.clip(((90 - lat) * K).astype(int), 0, 180 * K - 1), np.clip(((lon + 180) * K).astype(int), 0, 360 * K - 1)] > 0

N = 420000
i = np.arange(N) + .5
lat = np.degrees(np.arcsin(1 - 2 * i / N)); lon = (np.degrees(np.pi * (1 + 5 ** .5) * i) + 180) % 360 - 180
k = hit(land, lon, lat)
lon, lat = lon[k], lat[k]
near = (lon > -9) & (lon < 44) & (lat > 36) & (lat < 61)
g = np.concatenate([xyz(lon, lat), near[:, None].astype(np.float32)], 1)             # w = 1: вблизи уступает место частой сетке
g.astype(np.float32).tofile('bin/land.f32')
pts = []
dl = .145
for r, la in enumerate(np.arange(36, 61, dl * .866)):
    st = dl / math.cos(math.radians(la))
    lo = np.arange(-9 + (r % 2) * st / 2, 44, st)
    pts.append(np.stack([lo, np.full_like(lo, la)], 1))
pts = np.concatenate(pts); pts = pts[hit(land, pts[:, 0], pts[:, 1])]
e = np.concatenate([xyz(pts[:, 0], pts[:, 1]), hit(ua, pts[:, 0], pts[:, 1])[:, None].astype(np.float32)], 1)
e.astype(np.float32).tofile('bin/near.f32')

L = []
for n, lo, la, pop, *_ in TW:
    lo, la, pop = float(lo), float(la), max(1000., float(pop or 0))
    k = int(np.clip(pop / 22000, 1, 150)); sg = (1.6 + 6.0 * (pop / 1e6) ** .42) / 111.
    d = rng.normal(0, 1, (k, 2)) * sg * np.sqrt(rng.random((k, 1)) + .15)
    L.append(np.stack([lo + d[:, 0] / max(.2, math.cos(math.radians(la))), la + d[:, 1], .35 + 1.25 * rng.random(k) ** 3], 1))
city_lights = sum(len(x) for x in L)
roads = []
for r in HY['roads']:
    for l in r['l']:
        l = np.array(l, float)
        for p, q in zip(l[:-1], l[1:]):
            m = max(1, int(np.hypot(*(q - p)) / .075)); u = rng.random(m)[:, None]
            roads.append(p + (q - p) * u)
roads = np.concatenate(roads)
L.append(np.concatenate([roads + rng.normal(0, .01, roads.shape), .05 + .34 * rng.random((len(roads), 1)) ** 4], 1))
L = np.concatenate(L).astype(np.float64)
np.concatenate([xyz(L[:, 0], L[:, 1]), L[:, 2:3].astype(np.float32)], 1).astype(np.float32).tofile('bin/lights.f32')

# линии: границы, реки, дороги
inbox = lambda l: ((l[:, 0] > -14) & (l[:, 0] < 48) & (l[:, 1] > 33) & (l[:, 1] < 66))
nl = 0
with open('bin/lines.bin', 'wb') as f:
    f.write(struct.pack('i', 0))
    def put(l, kind):
        global nl
        l = np.array(l, float)
        if len(l) < 2 or not inbox(l).any():
            return
        k = inbox(l); idx = np.nonzero(k)[0]
        for s in np.split(idx, np.nonzero(np.diff(idx) > 1)[0] + 1):
            if len(s) > 1:
                f.write(struct.pack('ii', len(s), kind)); f.write(xyz(l[s, 0], l[s, 1]).tobytes()); nl += 1
    for c in C:
        for r in c['p']:
            put(r + [r[0]], 1 if c['a2'] == 'UA' else 0)
    for r in HY['rivers']:
        for l in r['l']:
            put(l, 2)
    for r in HY['roads']:
        if r['s'] <= 4:
            for l in r['l']:
                put(l, 3)
    f.seek(0); f.write(struct.pack('i', nl))

# ---------- цифры канала (YouTube, 27.12.2026) ----------
V = [101, 3523, 265, 849, 1936, 2500, 1364, 372, 1619, 517, 283, 258, 75, 727, 399, 5800, 168, 161, 79]
assert len(V) == 19 and max(V) == 5800

# ---------- текстура: этот самый код ----------
src = open('reel.c', encoding='utf-8').read().split('\n') if os.path.exists('reel.c') else ['int main(){}'] * 60
lines_total = sum(len([x for x in open(p, encoding='utf-8').read().split('\n') if x.strip()]) for p in ('reel.c', 'assets.py', 'sound.py') if os.path.exists(p))
start = next((i for i, x in enumerate(src) if 'static void world(' in x), 0)
show = []
for x in src[start:]:                                               # длинные строки — с переносом, чтобы буквы были заполнены целиком
    x = x.strip()
    while len(x) > 96:
        q = x.rfind(' ', 60, 96); q = q if q > 0 else 96
        show.append(x[:q]); x = x[q:].strip()
    show.append(x)
show = [x for x in show if len(x) > 40][:120]
while len(show) < 120:
    show += show[:120 - len(show)]
cm = Mono(28, 600); LH = 40
tex = Image.new('RGB', (1700, LH * 120), (0, 0, 0)); td = ImageDraw.Draw(tex)
tok = re.compile(r'(//.*|/\*.*?\*/|"[^"]*"|\b\d[\w.]*\b|\b(?:float|int|for|if|else|return|static|void|const|double|struct|while)\b|\w+|\s+|.)')
for r, l in enumerate(show):
    x = 0
    for t in tok.findall(l):
        c = (120, 132, 128) if t.startswith(('//', '/*')) else (61, 190, 110) if t.startswith('"') else (242, 169, 59) if t[0].isdigit() else \
            (255, 110, 100) if t in ('float', 'int', 'for', 'if', 'else', 'return', 'static', 'void', 'const', 'double', 'struct', 'while') else (235, 235, 230)
        for ch in t:
            if ch != ' ':
                td.text((x, r * LH + 30), ch, font=cm.pick(ch), fill=c, anchor='ls')
            x += cm.adv
tex = np.asarray(tex)
tex.tofile('bin/code.rgb')

# подписи с настоящими числами
sp = lambda n: f'{n:,}'.replace(',', ' ')
T('S1', 'кинетический текст', FS % 'Medium', 42)
T('S2', f'{sp(len(g))} точек суши, {sp(len(L))} огней', FS % 'Medium', 42)
T('S3', 'границы, дороги, расстояния', FS % 'Medium', 42)
T('S4', 'настоящие цифры твоего канала', FS % 'Medium', 42)
T('S5', '160 000 частиц в потоке', FS % 'Medium', 42)
T('E1', 'Каждый кадр нарисован кодом', FS % 'SemiBold', 54)
T('E2', f'{lines_total} строк · 480 кадров · 0 камер', FS % 'Regular', 42)

with open('bin/masks.bin', 'wb') as f:
    f.write(struct.pack('i', len(M)))
    for n, a, b in M:
        f.write(struct.pack('iii', a.shape[1], a.shape[0], b)); f.write(a.tobytes())
km = 2 * 6371 * math.asin(math.sqrt(math.sin(math.radians(50.847 - 50.45) / 2) ** 2 + math.cos(math.radians(50.45)) * math.cos(math.radians(50.847)) * math.sin(math.radians(30.523 - 4.352) / 2) ** 2))
with open('assets.h', 'w', encoding='utf-8') as f:
    f.write('// собрано assets.py\nenum{' + ','.join('M_' + n for n, _, _ in M) + ',NMASK};\n')
    f.write(f'enum{{NLAND={len(g)},NNEAR={len(e)},NLIGHT={len(L)},CODEW={tex.shape[1]},CODEH={tex.shape[0]},DCELL={cell},NCOL={len(V)},VSUM={sum(V)}}};\n')
    f.write('static const float HOLEX=%.1ff,HOLEY=%.1ff,HADV=%.3ff,KMTOTAL=%.1ff;\n' % (hx, hy, hud.adv, km))
    f.write('static const int VIEWS[NCOL]={' + ','.join(map(str, V)) + '};\n')
print('масок', len(M), '| суша', len(g), 'рядом', len(e), 'огни', len(L), 'линий', nl, '| км', round(km), '| сумма', sum(V), '| строк', lines_total)
