"""Замазывание ключей (06.12): синтетический «экран» 1920×1200 (как у ноутбука 16:10) с текстом; на 5–12 с в «терминале»
появляется строка OPENAI_API_KEY=sk-proj-…; номер кабинета act_123456789 и ссылка — не ключи.
1) looks_secret: ключи узнаются, обычные слова, ссылки, номера кабинетов — нет;
2) scan(): одно место, время ≈ 5–12 с (± запас), прямоугольник там, где строка (в кадре ролика 1920×1080 с полями);
3) graph() в монтаже: на 8-й секунде Tesseract ключ больше не читает, на 2-й — текст вокруг читается.
Запуск: python3 worker/tests/keyguard_test.py (нужны ffmpeg и tesseract)."""
import os, subprocess, sys, tempfile

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import keyguard as kg  # noqa: E402

KEY = 'sk-proj-Q7vX2mTz9LkP4rWb8NcY3hJd6FgS1aEu0VoZ'
for w, want in ((KEY, 'openai'), ('ghp_' + 'a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8', 'github'), ('123456789:AAHk3j4kL5m6N7o8P9q0R1s2T3u4V5w6X7y', 'telegram'),
                ('act_123456789', None), ('https://example.com/very/long/path/abcdef', None), ('Автоматизация', None), ('configuration', None),
                ('Zx8Kp2Lm9Qw4Er7Ty1Ui6Op3As5Df0GhJk', 'generic')):
    assert kg.looks_secret(w) == want, (w, kg.looks_secret(w), want)
print('looks_secret: ok')

tmp = tempfile.mkdtemp()
font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf', 30)


def frame(with_key):
    im = Image.new('RGB', (1920, 1200), (250, 250, 250))
    d = ImageDraw.Draw(im)
    d.text((80, 80), 'Ad account: act_123456789   https://business.facebook.com/settings', fill=(20, 20, 20), font=font)
    d.text((80, 160), 'Workflow: publish to YouTube, Facebook, Threads, Telegram', fill=(20, 20, 20), font=font)
    d.rectangle((60, 600, 1860, 760), fill=(30, 30, 30))
    d.text((90, 630), '$ export PATH=/usr/local/bin:$PATH', fill=(230, 230, 230), font=font)
    if with_key:
        d.text((90, 690), 'OPENAI_API_KEY=' + KEY, fill=(230, 230, 230), font=font)
    return im


frame(False).save(os.path.join(tmp, 'a.png'))
frame(True).save(os.path.join(tmp, 'b.png'))
raw = os.path.join(tmp, 'raw.mp4')
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-loop', '1', '-t', '5', '-i', os.path.join(tmp, 'a.png'), '-loop', '1', '-t', '7', '-i',
                os.path.join(tmp, 'b.png'), '-loop', '1', '-t', '8', '-i', os.path.join(tmp, 'a.png'), '-filter_complex',
                '[0:v][1:v][2:v]concat=n=3:v=1:a=0,fps=30,format=yuv420p[v]', '-map', '[v]', '-c:v', 'libx264', '-preset', 'ultrafast', raw], check=True)
r = kg.scan(raw)
print('scan:', r)
assert r['hits'] and len(r['hits']) == 1, r
h = r['hits'][0]
assert h['kind'] in ('openai', 'generic') and 3.0 <= h['t0'] <= 5.0 and 12.0 <= h['t1'] <= 14.5, h
# строка ключа в записи: y≈690 из 1200 → в кадре ролика 1728×1080 с полями по 96 точек: y ≈ 621, x ≈ 96 + 90·0,9
x, y, w, hh = h['box']
assert 80 <= x <= 440 and 580 <= y <= 640 and x + w >= 1000, h['box']   # от начала строки/ключа до конца ключа
spans = kg.to_out(r['hits'], [(0.0, 20.0, 1)], lambda t: t)
fl = ["[0:v]fps=30,scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p[b]"]
lab = kg.graph(fl, spans, 'b', 0.0, 20.0)
out = os.path.join(tmp, 'out.mp4')
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', raw, '-filter_complex', ';'.join(fl), '-map', '[%s]' % lab, '-c:v', 'libx264',
                '-preset', 'ultrafast', out], check=True)
for t, must in ((8.0, False), (2.0, True)):
    png = os.path.join(tmp, 'o%d.png' % t)
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-ss', str(t), '-i', out, '-frames:v', '1', png], check=True)
    words = ' '.join(w[0] for w in kg.ocr_words(png))
    assert ('sk-proj' in words) is False, words
    assert ('Workflow' in words) == must or t == 8.0, words
    if t == 8.0:
        print('8 с:', words[:160])
print('ВСЁ OK', out)
