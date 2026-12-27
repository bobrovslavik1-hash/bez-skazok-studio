"""geo.py — планета для «Перелёта» и сцен: точки суши с номером страны, огни городов, границы, дороги, реки. python3 geo.py папка
Считается один раз (make.py); потом программы берут готовые файлы. Данные — те же, что у карт студии (границы — с точки зрения Украины)."""
import json, math, os, struct, sys
import numpy as np
from PIL import Image, ImageDraw

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data')
OUT = sys.argv[1] if len(sys.argv) > 1 else 'bin'; os.makedirs(OUT, exist_ok=True)
K = 20                                                       # точек растра на градус
C = json.load(open(DATA + '/countries.json', encoding='utf-8'))
HY = json.load(open(DATA + '/hydro.json', encoding='utf-8'))
TW = json.load(open(DATA + '/towns.json', encoding='utf-8'))
rng = np.random.default_rng(7)


def xyz(lon, lat):
    lon, lat = np.radians(lon), np.radians(lat)
    return np.stack([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)], -1).astype(np.float32)


ras = Image.new('I', (360 * K, 180 * K), 0); d = ImageDraw.Draw(ras)
px = lambda ring: [((x + 180) * K, (90 - y) * K) for x, y in ring]
for i, c in enumerate(C):
    for r in c['p']:
        if len(r) > 2:
            d.polygon(px(r), fill=i + 1)
for l in HY['lakes']:
    for r in l['p']:
        if len(r) > 2:
            d.polygon(px(r), fill=0)
ras = np.asarray(ras).astype(np.int32)
cid = lambda lon, lat: ras[np.clip(((90 - lat) * K).astype(int), 0, 180 * K - 1), np.clip(((lon + 180) * K).astype(int), 0, 360 * K - 1)]


def cells(name, P, extra, step=8.0):
    """Точки раскладываются по клеткам неба: программа пропускает клетки, которых нет в кадре."""
    lat = np.degrees(np.arcsin(np.clip(P[:, 2], -1, 1))); lon = np.degrees(np.arctan2(P[:, 1], P[:, 0]))
    ky = np.floor((lat + 90) / step).astype(int); w = np.maximum(1, np.round(360 / step * np.cos(np.radians(ky * step - 90 + step / 2)))).astype(int)
    kx = np.floor((lon + 180) / 360 * w).astype(int).clip(0, w - 1); key = ky * 1000 + kx
    o = np.argsort(key, kind='stable'); P, extra, key = P[o], extra[o], key[o]
    s = np.nonzero(np.r_[True, np.diff(key) > 0])[0]; e = np.r_[s[1:], len(key)]
    with open(f'{OUT}/{name}.bin', 'wb') as f:
        f.write(struct.pack('ii', len(P), len(s)))
        for a, b in zip(s, e):
            c = P[a:b].mean(0); c /= np.linalg.norm(c); r = math.acos(max(-1, min(1, float((P[a:b] @ c).min()))))
            f.write(struct.pack('ffffii', *c, r, a, b - a))
        f.write(np.concatenate([P, extra[:, None].astype(np.float32)], 1).astype(np.float32).tobytes())
    print(name, len(P), 'точек,', len(s), 'клеток')


N = 420000                                                   # редкая сетка — вид издалека
i = np.arange(N) + .5
lat = np.degrees(np.arcsin(1 - 2 * i / N)); lon = (np.degrees(np.pi * (1 + 5 ** .5) * i) + 180) % 360 - 180
k = cid(lon, lat); m = k > 0
cells('coarse', xyz(lon[m], lat[m]), k[m])
P = []; dl = .165                                            # частая сетка — вид вблизи
for r, la in enumerate(np.arange(-56, 78, dl * .866)):
    st = dl / math.cos(math.radians(la)); lo = np.arange(-180 + (r % 2) * st / 2, 180, st)
    q = cid(lo, np.full_like(lo, la)); h = q > 0
    P.append(np.stack([lo[h], np.full(h.sum(), la), q[h]], 1))
P = np.concatenate(P); cells('fine', xyz(P[:, 0], P[:, 1]), P[:, 2])

L = []
for n, lo, la, pop, *_ in TW:
    lo, la, pop = float(lo), float(la), max(1000., float(pop or 0))
    k = int(np.clip(pop / 22000, 1, 150)); sg = (1.6 + 6.0 * (pop / 1e6) ** .42) / 111.
    q = rng.normal(0, 1, (k, 2)) * sg * np.sqrt(rng.random((k, 1)) + .15)
    L.append(np.stack([lo + q[:, 0] / max(.2, math.cos(math.radians(la))), la + q[:, 1], .35 + 1.25 * rng.random(k) ** 3], 1))
R = []
for r in HY['roads']:
    for l in r['l']:
        l = np.array(l, float)
        for p, q in zip(l[:-1], l[1:]):
            n = max(1, int(np.hypot(*(q - p)) / .075)); R.append(p + (q - p) * rng.random(n)[:, None])
R = np.concatenate(R); L.append(np.concatenate([R + rng.normal(0, .01, R.shape), .05 + .34 * rng.random((len(R), 1)) ** 4], 1))
L = np.concatenate(L); cells('lights', xyz(L[:, 0], L[:, 1]), L[:, 2])

seg = []                                                     # линии кусками до 40 вершин: (вид, страна, точки)
def put(l, kind, c):
    l = np.array(l, float)
    for a in range(0, len(l) - 1, 39):
        q = l[a:a + 40]
        if len(q) > 1:
            seg.append((kind, c, xyz(q[:, 0], q[:, 1])))
for i, c in enumerate(C):
    for r in c['p']:
        if len(r) > 3:
            put(r + [r[0]], 0, i + 1)
for r in HY['rivers']:
    for l in r['l']:
        put(l, 2, 0)
for r in HY['roads']:
    if r['s'] <= 4:
        for l in r['l']:
            put(l, 3, 0)
with open(f'{OUT}/lines.bin', 'wb') as f:
    f.write(struct.pack('i', len(seg)))
    for kind, c, p in seg:
        m = p.mean(0); m /= np.linalg.norm(m); r = math.acos(max(-1, min(1, float((p @ m).min()))))
        f.write(struct.pack('iiiffff', kind, c, len(p), *m, r)); f.write(p.tobytes())
print('линий', len(seg))

meta = {}                                                    # страна: номер и размер (радиус главного куска, рад) — чтобы камера сама выбрала высоту
for i, c in enumerate(C):
    big = max(c['p'], key=lambda r: abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(r, r[1:]))) * math.cos(math.radians(np.mean([q[1] for q in r]))))
    p = xyz(*np.array(big, float).T); m = p.mean(0); m /= np.linalg.norm(m)
    meta[c['a2']] = {'id': i + 1, 'n': c['n'], 'r': round(float(math.acos(max(-1, float((p @ m).min())))), 4), 'c': [round(float(np.degrees(np.arctan2(m[1], m[0]))), 3), round(float(np.degrees(np.arcsin(m[2]))), 3)]}
json.dump(meta, open(f'{OUT}/countries_meta.json', 'w', encoding='utf-8'), ensure_ascii=False)
