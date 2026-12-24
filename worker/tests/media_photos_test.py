"""Медиатека на сервере монтажа (23.12, задача 77): /live/photos — отпечаток и кадр, /live/keep — копия в _library, уборка её не трогает.
Запуск: python3 worker/tests/media_photos_test.py (нужны Pillow и numpy)."""
import base64, io, os, sys, tempfile, time, types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ['MEDIA_DIR'] = tempfile.mkdtemp()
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
from PIL import Image, ImageDraw  # noqa: E402

ok = True


def check(name, cond, extra=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra and not cond else ''))
    ok = ok and bool(cond)


ins = app.epdir('ep1', 'inserts')
im = Image.new('RGB', (1600, 1000), (90, 120, 160))
d = ImageDraw.Draw(im)
d.rectangle((100, 500, 700, 1000), fill=(30, 40, 50))
d.ellipse((1000, 100, 1300, 400), fill=(240, 220, 180))
a, b, c = (os.path.join(ins, n) for n in ('a.jpg', 'b.jpg', 'c.png'))
im.save(a, quality=92)
im.resize((800, 500)).save(b, quality=45)                       # тот же снимок: меньше и сильнее сжат
im.transpose(Image.FLIP_LEFT_RIGHT).save(c)
r = {x['id']: x for x in app.do_live_photos({'items': [{'id': '1', 'path': a}, {'id': '2', 'path': b}, {'id': '3', 'path': c}, {'id': '4', 'path': '/etc/passwd'}, {'id': '5', 'path': ins + '/no.jpg'}]})['photos']}
ham = lambda x, y: bin(int(x, 16) ^ int(y, 16)).count('1')  # noqa: E731
check('чужие и пропавшие файлы не открываем', sorted(r) == ['1', '2', '3'], sorted(r))
check('тот же снимок в другом размере — тот же отпечаток, другой — нет', ham(r['1']['sig'], r['2']['sig']) <= 5 < ham(r['1']['sig'], r['3']['sig']), (r['1']['sig'], r['2']['sig'], r['3']['sig']))
check('размеры и кадр для просмотра', (r['1']['w'], r['1']['h']) == (1600, 1000) and max(Image.open(io.BytesIO(base64.b64decode(r['1']['b64']))).size) == 512)
k = app.do_live_keep({'items': [{'id': '1', 'path': a, 'name': 'ph_1'}, {'id': '4', 'path': '/etc/passwd', 'name': 'x'}]})['files']
check('копия — в медиатеке', len(k) == 1 and k[0]['file'].endswith('/_library/ph_1.jpg') and os.path.isfile(k[0]['file']), k)
old = time.time() - 90 * 86400
for f in (k[0]['file'], a, b, c):
    os.utime(f, (old, old))
app.do_cleanup(7, 2)
check('уборка: старый выпуск убран, медиатека на месте', os.path.isfile(k[0]['file']) and not os.path.exists(a))
print('ВСЁ OK' if ok else 'ЕСТЬ ОШИБКИ')
sys.exit(0 if ok else 1)
