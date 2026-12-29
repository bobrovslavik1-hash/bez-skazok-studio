"""29.12 (задача 101) «Ровная громкость начала»: 10, 22 и 24.12 первые полминуты были вдвое тише остального выпуска. На синтетике, без сети:
- пауза перед первым словом (первые 3 с тише −70 LUFS) больше не заставляет loudnorm разгоняться полминуты (cut_audio, measured_thresh);
- начало тише остального по любой другой причине — audio_master поднимает его тем же проходом, середину не трогает; ровный ролик не меняется;
- одна тихая фраза посреди минуты — это подача: не правим.
Запуск: python3 worker/tests/head_level_test.py (нужен ffmpeg)."""
import math, os, random, struct, subprocess, sys, tempfile, types, wave

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ.setdefault('MEDIA_DIR', tempfile.mkdtemp())
os.environ.setdefault('STATE_DIR', tempfile.mkdtemp())
try:
    import fastapi  # noqa: F401
except ImportError:
    class _App:
        def __init__(self, *a, **k):
            pass

        def _dec(self, *a, **k):
            return lambda f: f
        get = post = put = delete = middleware = _dec
    fa = types.ModuleType('fastapi')
    fa.FastAPI, fa.Request = _App, object
    fr = types.ModuleType('fastapi.responses')
    fr.JSONResponse = dict
    sys.modules['fastapi'], sys.modules['fastapi.responses'] = fa, fr
import app  # noqa: E402

fails, T, SR = 0, tempfile.mkdtemp(), 48000


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + ('' if cond else '  ' + str(extra)[:300]), flush=True)
    fails += 0 if cond else 1


def speech(name, secs, level):
    """«Речь»: шум со слогами и паузами; level(t) — громкость в дБ."""
    random.seed(7)
    out, y = bytearray(), 0.0
    for i in range(int(secs * SR)):
        t = i / SR
        y = .92 * y + .08 * random.uniform(-1, 1)
        v = y * 7 * (.5 + .5 * math.sin(2 * math.pi * 4.1 * t)) * (1 if t % 3.2 < 2.7 else .02) * 10 ** (level(t) / 20)
        out += struct.pack('<h', int(max(-1, min(1, v)) * 32000))
    p = os.path.join(T, name + '.wav')
    with wave.open(p, 'wb') as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(SR), w.writeframes(bytes(out))
    return p


def lev(p, a, b):
    cur = []
    app._loudness(p, curve=cur)
    v = [10 ** (m / 10) for t, m in cur if a <= t < b and m > -45]
    return 10 * math.log10(sum(v) / len(v)) if v else -99


# ---------- 1. пауза перед первым словом ----------
src, dst = speech('pause', 100, lambda t: -78 if t < 3.3 else -20), os.path.join(T, 'cut.wav')
flt = app.cut_audio('between(t,0,100)')
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', src, '-af', flt, dst], check=True)
new = lev(dst, 60, 95) - lev(dst, 4, 10)
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', src, '-af', flt.replace(':measured_thresh=-99', ''), dst], check=True)
old = lev(dst, 60, 95) - lev(dst, 4, 10)
check(old > 5 and abs(new) < 1.5, 'пауза в начале: раньше первые секунды были тише на %.1f дБ, теперь — на %.1f' % (old, new))

# ---------- 2. audio_master поднимает тихое начало ----------
base = -9
slow, flat, dip = (speech(n, 200, f) for n, f in (('slow', lambda t: base - max(0, 9 - .4 * t)), ('flat', lambda t: base), ('dip', lambda t: base - (7 if 15 < t < 20 else 0))))
for p in (slow, flat, dip):
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=gray:s=160x90:r=10:d=200', '-i', p, '-shortest', '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', p + '.mp4'], check=True)
r = app.audio_master(slow + '.mp4', slow + '.out.mp4')
a, b, mid, was = lev(slow + '.out.mp4', 0, 8), lev(slow + '.out.mp4', 100, 190), lev(slow + '.out.mp4', 60, 100), lev(slow + '.mp4', 100, 190) - lev(slow + '.mp4', 0, 8)
check(was > 5 and abs(b - a) < 2 and abs(b - mid) < 1 and r.get('head_up') and r['head_db'] > 2, 'тихое начало (было на %.1f дБ тише) поднято: разница %.1f дБ, середина не тронута' % (was, b - a), r)
check(abs(r['i_out'] + 14) <= 1.2 and r['tp_out'] <= -0.9, 'общая громкость и пик — как прежде: %s LUFS, %s dBTP' % (r['i_out'], r['tp_out']), r)
r = app.audio_master(flat + '.mp4', flat + '.out.mp4')
check('head_up' not in r and abs(r['head_db']) < 1.5, 'ровный ролик не правим', r)
r = app.audio_master(dip + '.mp4', dip + '.out.mp4')
check('head_up' not in r, 'одна тихая фраза на 15-й секунде — не правим', r)
check(app.head_level([]) == (None, []) and app.head_filter([]) == '', 'мерить нечего — ничего не делаем')
print('\nОШИБОК: %d' % fails if fails else '\nВсё ОК')
sys.exit(1 if fails else 0)
