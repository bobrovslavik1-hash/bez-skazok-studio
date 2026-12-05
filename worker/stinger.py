"""Своя заставка-переход «Радар» (05.12, выбор Алекса из трёх вариантов): луч радара засекает три точки цветов канала
(подтверждено · заявление · слух), потом «БЕЗ СКАЗОК — новости за день». Картинка рисуется кодом (PIL), звук — кодом
на сервере монтажа (sfx_bank: ping1..3, whoosh). Ничего чужого, расходов на Claude нет.
radar(path, dur, title) — ролик 1920×1080, 30 к/с, без звука. Готовый файл с теми же параметрами не перерисовывается."""
import os, math, hashlib, shutil, subprocess, tempfile
from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1920, 1080, 30
HERE = os.path.dirname(os.path.abspath(__file__))
FONT = os.path.join(HERE, 'fonts', 'Montserrat-ExtraBold.ttf')
BG = (14, 16, 20)
GREEN, AMBER, GRAY, WHITE = (61, 190, 110), (242, 169, 59), (154, 160, 168), (242, 240, 234)
VERSION = 'radar-2'
# точки, которые «засекает» луч: угол, доля радиуса, цвет, тон писка (для звука — те же моменты)
PINGS = [(math.radians(40), .62, GREEN, 1), (math.radians(160), .48, AMBER, 2), (math.radians(275), .7, GRAY, 3)]
SWEEP0, SWEEP_S = .15, .85   # луч: старт и время одного оборота, с


def _font(sz):
    try:
        return ImageFont.truetype(FONT, sz)
    except OSError:
        return ImageFont.load_default()


def ease_out(x):
    x = min(1, max(0, x)); return 1 - (1 - x) ** 3


def ease_in(x):
    x = min(1, max(0, x)); return x ** 3


def ping_times(speed=1.0):
    """Секунды от начала заставки, когда луч проходит точки (для звука). speed > 1 — заставка сжата по времени."""
    return [((SWEEP0 + SWEEP_S * ((a + math.pi / 2) % (2 * math.pi)) / (2 * math.pi)) / speed, k) for a, _, _, k in PINGS]


def _dots():
    import random
    rnd = random.Random(7)
    im = Image.new('RGB', (W, H), BG)
    d = ImageDraw.Draw(im)
    blobs = [(rnd.uniform(0, W), rnd.uniform(0, H), rnd.uniform(180, 450)) for _ in range(9)]
    for y in range(12, H, 24):
        for x in range(12, W, 24):
            k = max(math.exp(-((x - bx) ** 2 + (y - by) ** 2) / (2 * r * r)) for bx, by, r in blobs)
            c = int(34 + 40 * k)
            d.ellipse((x - 2.4, y - 2.4, x + 2.4, y + 2.4), fill=(c, c + 4, c + 10))
    return im


def _frame(s, dots, dur, title, R=510):
    """Кадр в момент s (с). Радар до ~1.2 с, потом заголовок; в длинной версии (заставка выпуска) заголовок держится дольше."""
    cx, cy = W / 2, H / 2
    im = dots.copy().convert('RGBA')
    ra = 1 - ease_in((s - 1.0) / .2)
    if s > .1 and ra > 0:
        L = 2 * R + 80
        lay = Image.new('RGBA', (L, L), (0, 0, 0, 0))
        lc = L / 2
        d = ImageDraw.Draw(lay)
        for k in range(1, 5):
            r = k * R / 4
            d.ellipse((lc - r, lc - r, lc + r, lc + r), outline=(61, 190, 110, int(55 * ra)), width=3)
        ang = (s - SWEEP0) / SWEEP_S * 2 * math.pi - math.pi / 2
        for j in range(24):   # след луча — клинья своей прозрачности
            w_ = Image.new('RGBA', (L, L), (0, 0, 0, 0))
            a0 = ang - math.radians(2.3 * (j + 1)); a1 = ang - math.radians(2.3 * j)
            ImageDraw.Draw(w_).pieslice((lc - R, lc - R, lc + R, lc + R), math.degrees(a0), math.degrees(a1),
                                        fill=(61, 190, 110, int(120 * (1 - j / 24) ** 2 * ra)))
            lay.alpha_composite(w_)
        d = ImageDraw.Draw(lay)
        d.line((lc, lc, lc + R * math.cos(ang), lc + R * math.sin(ang)), fill=(150, 255, 190, int(235 * ra)), width=4)
        for (a, rr, col, _), (hit, _) in zip(PINGS, ping_times()):
            if s >= hit:
                k = (s - hit) / .5
                px, py = lc + R * rr * math.cos(a), lc + R * rr * math.sin(a)
                d.ellipse((px - 13, py - 13, px + 13, py + 13), fill=col + (int(255 * ra),))
                if k < 1:
                    rp = 13 + 75 * ease_out(k)
                    d.ellipse((px - rp, py - rp, px + rp, py + rp), outline=col + (int(220 * (1 - k) * ra),), width=4)
        im.alpha_composite(lay, (int(cx - lc), int(cy - lc)))
    if s > 1.1:
        k = ease_out((s - 1.1) / .25)
        out_k = 1 - ease_in((s - (dur - .2)) / .2)   # последние 0,2 с — гаснет в тёмное (дальше резкий переход)
        a = int(255 * k * out_k)
        txt = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        dt = ImageDraw.Draw(txt)
        sh = int(20 * (1 - k))
        y0 = cy - 15 - (40 if title else 0)
        dt.text((cx + sh, y0), 'БЕЗ СКАЗОК', font=_font(176), fill=(229, 57, 53, int(160 * (1 - k) * out_k)), anchor='mm')
        dt.text((cx - sh, y0), 'БЕЗ СКАЗОК', font=_font(176), fill=(61, 190, 110, int(160 * (1 - k) * out_k)), anchor='mm')
        dt.text((cx, y0), 'БЕЗ СКАЗОК', font=_font(176), fill=WHITE + (a,), anchor='mm')
        dt.text((cx, y0 - 140), '— НОВОСТИ ЗА ДЕНЬ —', font=_font(38), fill=(170, 175, 182, a), anchor='mm')
        bw, gap = 105, 21
        x0 = cx - (3 * bw + 2 * gap) / 2
        for i, c in enumerate((GREEN, AMBER, GRAY)):
            p = min(1, max(0, ((s - 1.2) / .3) * 3 - i))
            if p > 0:
                dt.rounded_rectangle((x0 + i * (bw + gap), y0 + 95, x0 + i * (bw + gap) + bw * p, y0 + 113), radius=9, fill=c + (int(255 * out_k),))
        if title:   # название выпуска: в одну строку, длинное — в две по ближайшему к середине пробелу
            f = _font(42)
            lines = [title]
            if f.getlength(title) > W - 240 and ' ' in title:
                mid = len(title) // 2
                cut = min((i for i, ch in enumerate(title) if ch == ' '), key=lambda i: abs(i - mid))
                lines = [title[:cut], title[cut + 1:]]
            ta = int(255 * ease_out((s - 1.5) / .3) * out_k)
            for n_, ln in enumerate(lines[:2]):
                dt.text((cx, y0 + 180 + n_ * 56), ln, font=f, fill=(225, 225, 228, ta), anchor='mm')
        im.alpha_composite(txt)
    return im.convert('RGB')


def radar(path, dur=1.8, title='', speed=1.0):
    """Ролик «Радар» нужной длины. Уже есть с теми же параметрами — сразу путь. Ошибка — исключение (монтаж решает сам)."""
    dur, speed = max(1.0, float(dur)), max(1.0, float(speed))
    tag = hashlib.md5(('%s|%.2f|%s|%.3f' % (VERSION, dur, title, speed)).encode()).hexdigest()[:10]
    base, ext = os.path.splitext(path)
    final = '%s_%s%s' % (base, tag, ext or '.mp4')
    if os.path.isfile(final) and os.path.getsize(final) > 10000:
        return final
    os.makedirs(os.path.dirname(final), exist_ok=True)
    tmp = tempfile.mkdtemp(prefix='radar_', dir=os.path.dirname(final))
    try:
        dots = _dots()
        n = int(round(dur * FPS))
        for i in range(n):
            _frame(i / FPS * speed, dots, dur * speed, title).save(os.path.join(tmp, '%04d.png' % i), compress_level=1)
        part = final + '.part.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-framerate', str(FPS), '-i', os.path.join(tmp, '%04d.png'),
                        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '16', '-pix_fmt', 'yuv420p', '-r', str(FPS),
                        '-movflags', '+faststart', part], check=True, capture_output=True, timeout=600)
        os.replace(part, final)
        return final
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
