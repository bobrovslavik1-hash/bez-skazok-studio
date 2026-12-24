"""Длинные новости: звук в файле начинается позже картинки (наушники, внешний микрофон) — голос остаётся вместе с губами (24.12, задача 83).
Раньше пустота в начале пропадала: звук для расшифровки, лёгкая копия и сам монтаж сдвигались на неё, вырезы шли мимо слов. Запись: белый каждый
15-й кадр и сигнал на нём, звук — с 0,36 с. Проверяем каждый шаг: лёгкая копия, звук для расшифровки, звук монтажа — и обычную запись без сдвига.
Запуск: python3 worker/tests/long_late_sound_test.py"""
import os
import subprocess
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
os.environ.setdefault('MEDIA_DIR', tempfile.mkdtemp(prefix='late_'))
os.environ.setdefault('STATE_DIR', tempfile.mkdtemp(prefix='late_s_'))
import app  # noqa: E402

fails, SR, D = 0, 48000, 14


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)) if extra != '' else ''))
    fails += 0 if cond else 1


def record(path, late):
    """Запись D секунд; звук в файле начинается с late секунд (до этого — ничего, даже тишины)."""
    n, t = D * SR, np.arange(int(0.03 * SR)) / SR
    x = np.zeros(n, np.float32)
    for k in range(0, D * 30, 15):
        x[k * 1600:k * 1600 + len(t)] = 0.5 * np.sin(2 * np.pi * 1000 * t)
    wav = path + '.wav'
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'f32le', '-ar', str(SR), '-ac', '1', '-i', '-', wav], input=x[int(late * SR):].tobytes(), check=True)
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', f"color=c=0x202020:s=640x360:r=30:d={D},drawbox=c=white:t=fill:enable='eq(mod(n,15),0)'",
                    '-itsoffset', str(late), '-i', wav, '-map', '0:v', '-map', '1:a', '-c:v', 'libx264', '-preset', 'ultrafast', '-qp', '12', '-g', '30', '-pix_fmt', 'yuv420p',
                    '-c:a', 'aac', '-b:a', '192k', path], check=True)
    st = float(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'a:0', '-show_entries', 'stream=start_time', '-of', 'csv=p=0', path], capture_output=True, text=True).stdout or 0)
    return st


def ticks(cmd):
    """Где в звуке сигналы, с — по счёту отсчётов, как их видит расшифровка и монтаж."""
    y = np.abs(np.frombuffer(subprocess.run(cmd + ['-ac', '1', '-ar', str(SR), '-f', 's16le', '-'], capture_output=True, check=True).stdout, np.int16) / 32768.0)
    on = np.nonzero(y > 0.12 * y.max())[0]
    return np.array([i / SR for k, i in enumerate(on) if k == 0 or i - on[k - 1] > SR // 10]), len(y) / SR


def off(got, first, until):
    """Самый большой сдвиг сигнала от места, где он в записи."""
    want = [k / 2 for k in range(int(until * 2)) if k / 2 >= first + 0.05]
    return max(min(abs(g - w) for g in got) for w in want)


for name, late in (('звук с 0,36 с', 0.36), ('обычная запись', 0.0)):
    ep = 'late-%d' % int(late * 100)
    raw = os.path.join(app.epdir(ep), 'raw.mp4')
    st = record(raw, late)
    check(abs(st - late) < 0.03, f'{name}: в файле так и есть', f'начало звука {st:.2f} с')
    light = raw + '.light.mp4'
    app.sh(app.light_cmd(['-i', raw], app.probe(raw), light), timeout=300)
    t, _ = ticks(['ffmpeg', '-v', 'error', '-i', light])
    check(off(t, late, D - 1) < 0.035, f'{name}: лёгкая копия — сигнал вместе с белым кадром', f'мимо до {1000 * off(t, late, D - 1):.0f} мс')
    app._do_audio(ep)
    t, sec = ticks(['ffmpeg', '-v', 'error', '-i', os.path.join(app.epdir(ep), 'audio.mp3')])
    check(off(t, late, D - 1) < 0.06 and abs(sec - D) < 0.2, f'{name}: звук для расшифровки — время слов настоящее', f'мимо до {1000 * off(t, late, D - 1):.0f} мс, длина {sec:.2f} с')
    keep = [(0.0, 4.25, 1), (6.25, 12.25, 1)]           # после выреза сигналы стоят на 4,25 + (6,5 − 6,25) = 4,5 и дальше через 0,5
    t, sec = ticks(['ffmpeg', '-v', 'error', '-i', raw, '-af', app.cut_audio(app.sel_expr(keep), False, app.cut_bounds(keep))])
    check(off(t, late, 10) < 0.035 and abs(sec - 10.25) < 0.05, f'{name}: звук монтажа — после выреза голос на месте', f'мимо до {1000 * off(t, late, 10):.0f} мс, длина {sec:.2f} с')
srt = '1\n00:00:01,000 --> 00:00:02,500\nтекст 12:30\n\n2\n01:02:03,004 --> 01:02:04,000\nещё\n'
check(app.real_srt(srt, lambda q: q) == srt and '00:00:01,250 --> 00:00:02,750' in app.real_srt(srt, lambda q: q + 0.25) and '01:02:03,254' in app.real_srt(srt, lambda q: q + 0.25),
      'субтитры для YouTube переводятся в настоящее время ролика')
print('ИТОГ:', 'всё хорошо' if not fails else f'ошибок: {fails}')
sys.exit(1 if fails else 0)
