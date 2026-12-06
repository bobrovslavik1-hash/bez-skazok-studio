"""Наезд по словам (06.12): «смотрите сюда» — камера едет туда, где движется курсор, а не в центр.
Синтетика: ровный экран, «курсор» (квадрат) ездит в правом верхнем углу на 7–12 с; слово «смотрите» на 10 с;
второе «смотрите» на 16 с — на экране ничего не движется, наезда нет.
Запуск: python3 worker/tests/word_zoom_test.py"""
import os, subprocess, sys, tempfile, types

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

tmp = tempfile.mkdtemp()
raw = os.path.join(tmp, 'raw.mp4')
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=0xf0f0f0:s=1920x1080:r=30:d=20',
                '-f', 'lavfi', '-i', 'color=c=black:s=24x24:r=30:d=20', '-filter_complex',
                "[0:v][1:v]overlay=x='1400+80*sin(t*3)':y='300+40*cos(t*3)':enable='between(t,7,12)'",
                '-c:v', 'libx264', '-preset', 'ultrafast', raw], check=True)
keep = [(0.0, 20.0, 1)]
words = [[10000, 10400, 'Смотрите,'], [10400, 10700, 'вот'], [10700, 11000, 'здесь'], [16000, 16400, 'смотрите']]
zs, n = app.word_zooms(raw, keep, words, [], 20.0, 0.0)
print('наезды:', zs)
assert n == 1 and len(zs) == 1, zs
S, E, z, cx, cy, T = zs[0]
assert 9.4 <= S <= 9.7 and 12.5 <= E <= 13.1 and z == 1.6, zs
assert abs(cx - 1412 / 1920.0) < 0.06 and abs(cy - 312 / 1080.0) < 0.08, (cx, cy)
# уже есть наезд рядом — второй не добавляем
zs2, n2 = app.word_zooms(raw, keep, words, [[9.0, 12.0, 1.4, .5, .5, .6]], 20.0, 0.0)
assert n2 == 0, zs2
print('ok: наезд по словам — туда, где курсор (%.2f, %.2f)' % (cx, cy))
