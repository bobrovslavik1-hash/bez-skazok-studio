"""Короткие новости (24.12, задача 83): файл с телефона — какую звуковую дорожку брать.
iPhone 16 и новее со «Пространственным аудио» пишет две: обычную AAC и apac, которую ffmpeg не читает. «-map 0:a» на таком файле падал:
снятая горизонтально запись коротких не проходила даже подготовку. Берём первую дорожку, которую ffmpeg умеет читать, где бы она ни стояла.
Запуск: python3 worker/tests/vertical_phone_test.py"""
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import vertical as v  # noqa: E402

fails = 0
tmp = tempfile.mkdtemp(prefix='vph_')


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)) if extra else ''))
    fails += 0 if cond else 1


def phone(path, w, h, apac='last', dflt=(True, False)):
    """apac: last — вторая дорожка, first — первая, '' — одна обычная, only — читаемого звука нет, none — звука нет совсем."""
    cmd = ['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', f'testsrc2=s={w}x{h}:r=30:d=2', '-f', 'lavfi', '-i', 'sine=f=300:r=48000:d=2',
           '-f', 'lavfi', '-i', 'sine=f=900:r=48000:d=2', '-map', '0:v']
    n = 0 if apac == 'none' else 1 if apac in ('', 'only') else 2
    good = 1 if apac == 'first' else 0
    for i in range(n):
        cmd += ['-map', '1:a' if i == good or n == 1 else '2:a', '-disposition:a:%d' % i, 'default' if dflt[0 if i == good else 1] else '0']
    subprocess.run(cmd + ['-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-f', 'mov', path], check=True)
    if apac in ('last', 'first', 'only'):
        with open(path, 'rb') as f:
            b = f.read()
        at = []
        i = b.find(b'stsd', b.rfind(b'moov'))
        while i >= 0:
            at.append(i)
            i = b.find(b'stsd', i + 4)
        k = {'last': 2, 'first': 1, 'only': 1}[apac]            # 0 — видео, дальше звук по порядку
        a, z = at[k], at[k + 1] if k + 1 < len(at) else len(b)
        b = b[:a] + b[a:z].replace(b'mp4a', b'apac').replace(b'esds', b'xxxx') + b[z:]
        with open(path, 'wb') as f:
            f.write(b)
    return path


def tone(path):
    """Какой звук в файле: 300 Гц (обычная дорожка) или 900 Гц."""
    lv = {}
    for hz in (300, 900):
        r = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-i', path, '-map', '0:a:0', '-af', f'bandpass=f={hz}:width_type=h:w=80,volumedetect', '-f', 'null', '-'],
                           capture_output=True, text=True).stderr
        lv[hz] = float(r.split('mean_volume:')[1].split('dB')[0])
    return max(lv, key=lv.get)


for name, w, h, apac, dflt in (('вертикально, вторая дорожка — apac', 270, 480, 'last', (True, False)),
                               ('вертикально, обе дорожки «главные»', 270, 480, 'last', (True, True)),
                               ('вертикально, apac стоит первой', 270, 480, 'first', (True, False)),
                               ('горизонтально, вторая дорожка — apac', 480, 270, 'last', (True, False)),
                               ('обычный файл с одной дорожкой', 270, 480, '', (True, True))):
    p = phone(os.path.join(tmp, f'{w}_{apac}_{int(dflt[1])}.mov'), w, h, apac, dflt)
    try:
        r = v.prepare(p, os.path.join(tmp, 'prep'), '')
        i = v.probe(r['proxy'])
        check(i['audio'] and (i['w'], i['h']) == (v.PROXY_W, v.PROXY_H) and tone(r['proxy']) == 300, name + ': подготовлена, звук тот', (i['w'], i['h']))
    except Exception as e:  # noqa
        check(False, name, str(e)[-200:])
check(v.audio_map(phone(os.path.join(tmp, 'only.mov'), 270, 480, 'only')) == [], 'читаемого звука нет — пусто, а не чужая дорожка')
check(v.audio_map(phone(os.path.join(tmp, 'none.mov'), 270, 480, 'none')) == [], 'звука нет — пусто')

# ---------- запись набок: кадр 9:16 вырезаем вокруг лица (24.12) ----------
from PIL import Image  # noqa: E402
from skimage import data  # noqa: E402

FACE = Image.fromarray(data.astronaut())      # 512×512, лицо: глаза ≈ (224, 112), высота ≈ 135 точек


def scene(path, w, h, cx, face=True, d=3):
    """Кадр w×h: серый фон, портрет во всю высоту, лицо в точке cx ширины."""
    im = Image.new('RGB', (w, h), (92, 98, 104))
    if face:
        k = h / 512
        f = FACE.resize((int(512 * k), h))
        im.paste(f, (int(cx * w - 224 * k), 0))
    png = path + '.png'
    im.save(png)
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-loop', '1', '-t', str(d), '-i', png, '-f', 'lavfi', '-t', str(d), '-i', 'sine=f=300:r=48000',
                    '-r', '30', '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', path], check=True)
    return path


for name, cx in (('лицо посередине', 0.5), ('лицо слева', 0.3), ('лицо у самого края', 0.08)):
    r = v.prepare(scene(os.path.join(tmp, f'turn_{cx}.mov'), 1280, 720, cx), os.path.join(tmp, 'turn'), '')
    f, b, i = r['face'] or {}, (r['source'] or {}).get('crop') or {}, v.probe(r['proxy'])
    ok = b and (i['w'], i['h']) == (v.PROXY_W, v.PROXY_H) and f and f['fh'] > 0.18 and 0 <= b['x'] <= 1280 - b['w'] and b['x'] % 2 == 0
    check(ok and (cx < 0.2 or abs(f['cx'] - 0.5) < 0.06), f'набок, {name}: ведущий на весь экран, а не в окошке', {'crop': b, 'cx': round(f.get('cx', 0), 2), 'fh': round(f.get('fh', 0), 2)})
r = v.prepare(scene(os.path.join(tmp, 'noface.mov'), 1280, 720, 0.5, face=False), os.path.join(tmp, 'turn'), '')
check(not (r['source'] or {}).get('crop') and v.probe(r['proxy'])['w'] == v.PROXY_W, 'набок и без лица — прежний вид на размытом фоне')
r = v.prepare(scene(os.path.join(tmp, 'vert.mov'), 720, 1280, 0.5), os.path.join(tmp, 'turn'), '')
check(not (r['source'] or {}).get('crop'), 'обычная вертикальная запись — ничего не вырезаем')
n = v.auto_notes({'w': 1280, 'h': 720, 'crop': {'w': 404}}, {'start': 'так поехали', 'end': 'всё я закончил ' * 9})
check(len(n) == 2 and 'набок' in n[0] and '«так поехали»' in n[1] and len(n[1]) < 160 and v.auto_notes({'w': 1080, 'h': 1920}, {}) == [], 'в сообщение с превью: что вырезано, и ничего лишнего', n)

# ---------- звук в файле начинается позже видео ----------
import numpy as np  # noqa: E402


def onset(path):
    """Когда в файле начинается звук, мс от начала файла."""
    r = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-map', '0:a:0', '-ac', '1', '-ar', '48000', '-f', 's16le', '-'], capture_output=True, check=True)
    x = np.abs(np.frombuffer(r.stdout, np.int16).astype(int))
    return int(np.nonzero(x > 1500)[0][0]) / 48


late = os.path.join(tmp, 'late.mov')
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=270x480:r=30:d=3', '-itsoffset', '0.25', '-f', 'lavfi', '-i', 'sine=f=300:r=48000:d=2.5',
                '-map', '0:v', '-map', '1:a', '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', late], check=True)
r = v.prepare(late, os.path.join(tmp, 'late'), '')
mp3 = os.path.join(tmp, 'late.mp3')          # как do_vertical_fetch: звук для расшифровки
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', late] + v.audio_map(late) + ['-vn', '-ac', '1', '-ar', '16000', '-b:a', '48k', mp3], check=True)
a, b = onset(r['proxy']), onset(mp3)
check(abs(a - 250) < 25 and abs(b - 250) < 60, 'звук начинается на 250 мс позже видео — и в лёгкой копии, и в расшифровке на своём месте', (round(a), round(b)))
even = phone(os.path.join(tmp, 'even.mov'), 270, 480, '', (True, True))
check(onset(v.prepare(even, os.path.join(tmp, 'even'), '')['proxy']) < 5, 'обычная запись — звук с самого начала, как и был')
print('ИТОГ:', 'всё хорошо' if not fails else f'ошибок: {fails}')
sys.exit(1 if fails else 0)
