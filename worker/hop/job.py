"""job.py — задание для hop: темы выпуска, их места, заголовки. python3 job.py проба|верт"""
import json, os, struct, sys, re
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

V = len(sys.argv) > 1 and sys.argv[1] == 'vert'
W, H = (1080, 1920) if V else (1920, 1080)
J = 'job_v' if V else 'job'; os.makedirs(J, exist_ok=True)
F = '/home/claude/tishina/worker/fonts/'
XC, MB = F + 'FiraSansExtraCondensed-Black.ttf', F + 'Montserrat-ExtraBold.ttf'
FS = '/usr/share/fonts/truetype/google-fonts/ofl/firasans/FiraSans-%s.ttf'
META = json.load(open('bin/countries_meta.json', encoding='utf-8'))
M = []


def mask(text, font, track=0.0, pad=3):
    asc, desc = font.getmetrics(); w = int(sum(font.getlength(c) + track for c in text)) + 60
    im = Image.new('L', (w, asc + desc + 40), 0); d = ImageDraw.Draw(im)
    if track:
        x = 20.0
        for c in text: d.text((x, 20), c, font=font, fill=255); x += font.getlength(c) + track
    else: d.text((20, 20), text, font=font, fill=255)
    a = np.asarray(im); ys, xs = np.nonzero(a > 2); x0, x1, y0, y1 = max(0, xs.min() - pad), xs.max() + pad + 1, max(0, ys.min() - pad), ys.max() + pad + 1
    return a[y0:y1, x0:x1], int(asc + 20 - y0)


def add(text, path, size, track=0.0):
    M.append(mask(text, ImageFont.truetype(path, size), track)); return len(M) - 1


def wrap(text, path, width, sizes, nmax=3):
    """Заголовок — самым крупным кеглем, каким он ложится не больше чем в nmax строк; строки — поровну."""
    ws = text.split()
    for s in sizes:
        f = ImageFont.truetype(path, s); best = None
        for n in range(1, nmax + 1):
            def go(i, k):
                if k == 1:
                    l = ' '.join(ws[i:]); return [[l]] if i < len(ws) and f.getlength(l) <= width else []
                out = []
                for j in range(i + 1, len(ws) - k + 2):
                    l = ' '.join(ws[i:j])
                    if f.getlength(l) > width: break
                    out += [[l] + r for r in go(j, k - 1)]
                return out
            c = go(0, n)
            if c:
                best = min(c, key=lambda q: (sum(1 for l in q[:-1] if re.search(r'(^|\s)(и|в|на|с|от|к|по|из|за|о|\d+)$', l, re.I)), max(f.getlength(l) for l in q) - min(f.getlength(l) for l in q))); break
        if best: return best, s
    return [text], sizes[-1]


# --- темы выпуска 25.12.2026 (заголовки — главы сценария), место каждой
TOP = [('Финляндия сбила российскую Х-101', 'ФИНЛЯНДИЯ', 25.98, 63.68, 'FI', .62), ('Второй день перемирия: 101 атака', 'ПОКРОВСК', 37.18, 48.28, 'UA', .56), ('Киев: 2100 домов без тепла', 'КИЕВ', 30.523, 50.45, 'UA', .56),
       ('Путин хочет 4 области целиком', 'МОСКВА', 37.614, 55.754, 'RU', .62), ('Бельгия: 10 F-16', 'БРЮССЕЛЬ', 4.352, 50.847, 'BE', .26), ('Китай и реактивные микродвигатели', 'ПЕКИН', 116.386, 39.931, 'CN', .95),
       ('Маск и Starlink', 'США', -97.74, 30.27, 'US', .95), ('Коррупция: «Крепость» и «Карфаген»', 'КИЕВ', 30.523, 50.45, 'UA', .50)]
out = []
ls = 46
for t, lab, lo, la, cc, D in TOP:
    out.append('topic %.4f %.4f %d %d %.3f %.4f' % (lo, la, META[cc]['id'], add(lab, FS % 'Bold', ls, 3), D * (.80 if V else 1), min(.55, META[cc]['r'])))
tw = W - 128 if V else 830
def heading(t):
    l, s = wrap(t.upper(), XC, tw, range(172, 96, -4)); return [add(x, XC, s) for x in l]
num = lambda s: add(s, FS % 'SemiBold', 42, 1.5)
def shot(t0, typ, a, b, n, t):
    l = heading(t); out.append('shot %.3f %d %d %d %d %d %s' % (t0, typ, a, b, num(n), len(l), ' '.join(map(str, l))))
if V:
    f = ImageFont.truetype(MB, 100); s = int(100 * 900 / f.getlength('СКАЗОК')); a, b = add('БЕЗ', MB, s), add('СКАЗОК', MB, s); out.append('logo 2 %d 86 %d %d 86 %d' % (a, 830, b, 830 + int(s * 1.0)))
else:
    a = add('БЕЗ СКАЗОК', MB, 196); out.append('logo 1 %d %.1f %d' % (a, (W - M[a][0].shape[1]) / 2, 560))
out.append('sub %d' % add('НОВОСТИ ЗА ДЕНЬ  ·  25 ДЕКАБРЯ', FS % 'Medium', 40 if not V else 42, 4))
say = lambda a, b, t: out.append('say %.2f %.2f %d' % (a, b, add(t, FS % 'SemiBold', 46 if not V else 44)))
if V:
    say(0, 1.05, '…или уже нет?'); shot(1.0, 1, 0, 1, '2 / 9', TOP[1][0]); say(2.95, 4.3, 'Генштаб сообщает: даже в перемирие…'); shot(4.3, 1, 2, 3, '4 / 9', TOP[3][0]); say(6.25, 7.6, 'Вечером 24-го Владимир Путин…'); shot(7.6, 1, 4, 5, '6 / 9', TOP[5][0]); say(9.55, 11.2, 'Financial Times пишет: Китай…'); total = 11.2
else:
    say(0, 1.55, 'Начинаем с Финляндии и ракеты.'); out.append('shot 1.4 0 0 0 0 0'); say(5.45, 7.1, 'Это всё ещё «чужая война» — или уже нет?')
    shot(7.0, 1, 0, 1, '2 / 9', TOP[1][0]); say(9.65, 11.6, 'Генштаб ВСУ сообщает: даже в перемирие…')
    shot(11.5, 1, 2, 3, '4 / 9', TOP[3][0]); say(14.15, 16.1, 'Вечером 24-го Владимир Путин дал интервью.')
    shot(16.0, 1, 4, 5, '6 / 9', TOP[5][0]); say(18.65, 20.6, 'Financial Times пишет: Китай в декабре…')
    shot(20.5, 2, 5, 5, 'ИТОГ', 'Что из этого главное'); say(23.15, 25.0, 'Итак, что из всего этого важно.'); total = 25.0
out.insert(0, 'total %.2f' % total); out.insert(1, 'rgba 0'); out.insert(2, 'speed %.2f' % (1.4 if V else 1))
open(J + '/job.txt', 'w').write('\n'.join(out) + '\n')
with open(J + '/masks.bin', 'wb') as f:
    f.write(struct.pack('i', len(M)))
    for a, b in M: a = np.ascontiguousarray(a, np.uint8); f.write(struct.pack('iii', a.shape[1], a.shape[0], b)); f.write(a.tobytes())

# --- условный ведущий: силуэт, чтобы было видно, как переход ложится на твою запись
S = 2; im = Image.new('RGB', (W // S, H // S)); a = np.zeros((H // S, W // S, 3), np.float32); yy, xx = np.mgrid[0:H // S, 0:W // S]; xx = xx * S / W; yy = yy * S / H
g = np.exp(-(((xx - .24) * 2.1) ** 2 + ((yy - .30) * 1.7) ** 2)); g2 = np.exp(-(((xx - .86) * 2.6) ** 2 + ((yy - .55) * 1.8) ** 2)); a[..., 0] = 30 + 78 * g + 26 * g2; a[..., 1] = 33 + 60 * g + 34 * g2; a[..., 2] = 40 + 46 * g + 62 * g2
im = Image.fromarray(a.clip(0, 255).astype(np.uint8)).resize((W, H), Image.BICUBIC)
sil = Image.new('L', (W, H), 0); d = ImageDraw.Draw(sil); cx, k = W / 2, (H / 1080 if not V else 1.25); by = H
hy = H * .40 if not V else H * .42; r = 128 * k
d.ellipse((cx - r * .80, hy - r * 1.06, cx + r * .80, hy + r * 1.10), fill=255); d.rounded_rectangle((cx - r * .40, hy + r * .7, cx + r * .40, hy + r * 1.8), radius=int(r * .3), fill=255)
d.polygon([(cx - r * .42, hy + r * 1.42), (cx - r * 1.9, hy + r * 1.95), (cx - r * 2.5, hy + r * 2.7), (cx - r * 2.75, by + 10), (cx + r * 2.75, by + 10), (cx + r * 2.5, hy + r * 2.7), (cx + r * 1.9, hy + r * 1.95), (cx + r * .42, hy + r * 1.42)], fill=255)
sil = sil.filter(ImageFilter.GaussianBlur(9)).point(lambda v: 255 if v > 128 else 0).filter(ImageFilter.GaussianBlur(1.6))
rim = np.asarray(sil.filter(ImageFilter.GaussianBlur(16)), np.float32) / 255; s = np.asarray(sil, np.float32) / 255; b = np.asarray(im, np.float32)
edge = (s * (1 - rim)) ; left = 1 - np.clip((np.arange(W)[None, :] - cx + 260) / 520, 0, 1)
body = np.stack([22 + 210 * edge * left + 60 * edge, 24 + 160 * edge * left + 84 * edge, 29 + 120 * edge * left + 130 * edge], -1); b = b * (1 - s[..., None]) + body * s[..., None]
im = Image.fromarray(b.clip(0, 255).astype(np.uint8)); d = ImageDraw.Draw(im); f = ImageFont.truetype(FS % 'Medium', 34); t = 'здесь ты в кадре'; d.text(((W - f.getlength(t)) / 2, hy + r * 2.75), t, font=f, fill=(150, 154, 160))
open(J + '/host.rgb', 'wb').write(im.tobytes()); im.save(J + '/host.png'); print(open(J + '/job.txt').read())
