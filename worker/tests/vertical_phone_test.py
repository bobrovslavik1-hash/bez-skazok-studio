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
print('ИТОГ:', 'всё хорошо' if not fails else f'ошибок: {fails}')
sys.exit(1 if fails else 0)
