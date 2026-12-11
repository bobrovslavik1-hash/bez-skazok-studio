"""Тембр и подача голоса (11.12, «Аналитик» шаг 10, часть 0): /voice на синтетическом звуке.
Минута 0: «голос» 120 Гц почти ровно (монотонно); минута 1: высота гуляет 95–190 Гц (живо), на 6 дБ громче; 10 с тишины в середине.
Проверяем: высота ≈ 120–140 Гц, разброс минуты 1 > минуты 0 в 3+ раза, громкость минуты 1 выше, тишина — не голос,
через ffmpeg из out/final.mp4 — то же; нет final.mp4 — ответ с причиной; 30 минут считаются быстрее 60 с.
Запуск: python3 worker/tests/voice_test.py (нужен ffmpeg; сервер монтажа не нужен)."""
import os, subprocess, sys, tempfile, time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
MEDIA = tempfile.mkdtemp()
os.environ['MEDIA_DIR'] = MEDIA
import app  # noqa: E402

app.MEDIA = MEDIA
SR = 16000
ok = True


def check(name, cond, extra=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
    ok = ok and bool(cond)


def voice_like(f0_fn, sec, amp):
    """Гармоники с огибающей слогов (4 Гц) — грубое подобие голоса."""
    t = np.arange(int(sec * SR)) / SR
    f0 = f0_fn(t)
    ph = 2 * np.pi * np.cumsum(f0) / SR
    x = sum(np.sin(k * ph) / k for k in range(1, 8))
    env = 0.55 + 0.45 * np.sin(2 * np.pi * 4 * t) ** 2
    return (amp * env * x / 3).astype(np.float32)


rng = np.random.default_rng(1)
m0 = voice_like(lambda t: 120 + 2 * np.sin(2 * np.pi * 0.5 * t), 60, 0.1)
m1 = voice_like(lambda t: 135 + 40 * np.sin(2 * np.pi * 0.35 * t) + 15 * np.sin(2 * np.pi * 1.3 * t), 60, 0.2)
m1[20 * SR:30 * SR] = 0   # тишина
x = np.concatenate([m0, m1]) + rng.normal(0, 0.0005, 120 * SR).astype(np.float32)

r = app.voice_analyze(x)
check('сводка есть', r.get('pitch_hz') is not None, {k: r.get(k) for k in ('pitch_hz', 'pitch_st', 'loud_db', 'loud_range_db', 'speech_s')})
check('высота ≈ 115–145 Гц', 115 <= (r.get('pitch_hz') or 0) <= 145, r.get('pitch_hz'))
mm = r.get('minutes') or []
check('две минуты', len(mm) == 2, mm)
if len(mm) == 2 and mm[0].get('pitch_st') and mm[1].get('pitch_st'):
    check('минута 1 живее минуты 0 в 3+ раза', mm[1]['pitch_st'] > 3 * mm[0]['pitch_st'], (mm[0]['pitch_st'], mm[1]['pitch_st']))
    check('минута 0 — монотонно (< 1 полутона)', mm[0]['pitch_st'] < 1.0, mm[0]['pitch_st'])
    check('минута 1 громче на 4+ дБ', mm[1]['loud_db'] - mm[0]['loud_db'] >= 4, (mm[0]['loud_db'], mm[1]['loud_db']))
sil = r['seconds'][82:88]
check('тишина — не голос', all(s[0] == 0 and s[2] < 0.3 for s in sil), sil)
check('секунд ≈ 120', 119 <= len(r['seconds']) <= 121, len(r['seconds']))

# через файл: out/final.mp4
d = os.path.join(MEDIA, 'ep1', 'out')
os.makedirs(d)
wav = os.path.join(MEDIA, 'a.wav')
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'f32le', '-ar', str(SR), '-ac', '1', '-i', 'pipe:0', wav], input=x.tobytes(), check=True)
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=blue:s=160x90:d=120', '-i', wav, '-shortest',
                '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', '-b:a', '96k', os.path.join(d, 'final.mp4')], check=True)
r2 = app.do_voice('ep1')
check('из final.mp4: высота та же (±5 Гц)', abs((r2.get('pitch_hz') or 0) - (r.get('pitch_hz') or 0)) <= 5, (r2.get('pitch_hz'), r2.get('error')))
check('нет final.mp4 — причина', app.do_voice('nope').get('missing') == 'final')

t0 = time.time()
big = np.tile(x, 15)   # 30 минут
r3 = app.voice_analyze(big)
dt = time.time() - t0
check('30 минут быстрее 60 с', dt < 60, round(dt, 1))
check('30 минут — 30 строк по минутам', len(r3.get('minutes') or []) == 30)
print('ВСЁ ОК' if ok else 'ЕСТЬ ОШИБКИ')
sys.exit(0 if ok else 1)
