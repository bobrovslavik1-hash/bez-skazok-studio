"""board.py — раскадровка под телефон: пронумерованные кадры, чтобы можно было сказать «в кадре 6 поменяй…»."""
import subprocess
from PIL import Image, ImageDraw, ImageFont
V = 'out/Вместо Радара - Перелёт.mp4'; FS = '/usr/share/fonts/truetype/google-fonts/ofl/firasans/FiraSans-%s.ttf'; XC = '/home/claude/tishina/worker/fonts/FiraSansExtraCondensed-Black.ttf'
A = [('ЗАСТАВКА ВЫПУСКА — 4 СЕКУНДЫ', [(1.62, 'Твой кадр сворачивается…'), (1.80, '…и становится планетой'), (2.95, 'Загораются темы дня, у каждой своя нота'), (3.42, 'Огни городов срываются с планеты'), (3.66, 'Собираются в название'), (5.00, 'Название, дата, три ноты')]),
     ('СМЕНА ТЕМЫ — 2 СЕКУНДЫ БЕЗ ТЕБЯ', [(7.28, 'Тема закрывается в свою точку'), (7.80, 'Камера летит к следующей'), (8.95, 'Страна светится, номер и заголовок'), (9.48, 'Кольцо открывает тебя'), (10.30, 'Заголовок остаётся плашкой'), (22.35, 'Итог: все темы дня сразу')])]
W, P, G = 1080, 36, 24; cw = (W - 2 * P - G) // 2; ch = cw * 9 // 16; rh = ch + 104; H = P + sum(92 + 3 * rh for _ in A) + 6
im = Image.new('RGB', (W, H), (14, 16, 20)); d = ImageDraw.Draw(im); y = P; n = 1
for t, fr in A:
    d.rectangle((P, y + 8, P + 8, y + 56), fill=(229, 57, 53)); d.text((P + 26, y + 2), t, font=ImageFont.truetype(XC, 56), fill=(242, 240, 234)); y += 92
    for i, (s, c) in enumerate(fr):
        subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-ss', str(s), '-i', V, '-frames:v', '1', 'out/b.png'], check=True); x = P + (i % 2) * (cw + G); yy = y + (i // 2) * rh
        im.paste(Image.open('out/b.png').convert('RGB').resize((cw, ch), Image.LANCZOS), (x, yy)); d.rounded_rectangle((x + 10, yy + 10, x + 62, yy + 54), 8, fill=(14, 16, 20)); f = ImageFont.truetype(FS % 'Bold', 32); d.text((x + 36, yy + 32), str(n), font=f, fill=(242, 240, 234), anchor='mm'); n += 1
        f = ImageFont.truetype(FS % 'Medium', 28); ws = c.split(); l = ['']
        for w in ws:
            if f.getlength((l[-1] + ' ' + w).strip()) > cw - 4: l.append(w)
            else: l[-1] = (l[-1] + ' ' + w).strip()
        for k, q in enumerate(l[:2]): d.text((x + 2, yy + ch + 10 + k * 34), q, font=f, fill=(196, 198, 200))
    y += 3 * rh
im.save('out/Раскадровка.png'); print(im.size)
