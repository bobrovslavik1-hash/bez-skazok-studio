"""18.12 «Ведущий крупно, вставка в углу» (fx_corner, Алекс 17.12 по кадру Наки): монтаж целиком на синтетике, без сети и браузера.
Ведущий — неподвижная картинка (шахматка), вставки — фото чистого цвета:
- layout 'corner' (2–6 с): фото маленькой карточкой справа сверху, ведущий на весь кадр — слева внизу кадр такой же, как без вставки;
- layout 'full' (7–10 с): прежняя большая карточка по центру поверх размытой записи — слева внизу кадр размыт (не как без вставки);
- геометрия угла: ширина карточки ~34 % кадра, отступ 48 px, у вертикального фото высота — не больше половины кадра.
Запуск: python3 worker/tests/corner_layout_test.py (нужны ffmpeg и Pillow)."""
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
from PIL import Image  # noqa: E402

ok = True


def check(name, cond, extra=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
    ok = ok and bool(cond)


def frame(path, t, out):
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-ss', '%.2f' % t, '-i', path, '-frames:v', '1', out], check=True)
    return Image.open(out).convert('RGB')


def mean(img, box):
    px = list(img.crop(box).getdata())
    return tuple(sum(p[i] for p in px) / len(px) for i in range(3))


def diff(a, b, box):
    pa, pb = list(a.crop(box).getdata()), list(b.crop(box).getdata())
    return sum(abs(x[i] - y[i]) for x, y in zip(pa, pb) for i in range(3)) / (3.0 * len(pa))


# геометрия
cw, ch, cx, cy = app.corner_geom(1600, 900)
check('угол: горизонтальное фото — ширина ~34 % кадра', abs(cw - int(app.W * app.CORNER_W) // 2 * 2) <= 2, (cw, ch))
check('угол: справа сверху с отступом 48 px', cy == app.CORNER_PAD and abs(app.W - cx - cw - app.CORNER_PAD) <= 2, (cx, cy))
vw, vh, _, _ = app.corner_geom(900, 1600)
check('угол: вертикальное фото — не выше половины кадра', vh <= app.H // 2 and vw < cw, (vw, vh))

# синтетический выпуск: 12 с, ведущий — шахматка, звук — тон
ep = 'corner-test'
d = app.epdir(ep)
ins = app.epdir(ep, 'inserts')
tmp = tempfile.mkdtemp()
host_png = os.path.join(tmp, 'host.png')
im = Image.new('RGB', (1920, 1080))
px = im.load()
for y in range(1080):
    for x in range(1920):
        px[x, y] = (235, 235, 235) if ((x // 60) + (y // 60)) % 2 else (40, 40, 40)
im.save(host_png)
raw = os.path.join(d, 'raw.mp4')
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-loop', '1', '-i', host_png, '-f', 'lavfi', '-i', 'sine=f=220:d=12', '-t', '12', '-r', '30',
                '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', raw], check=True)
green, blue = os.path.join(ins, 'green.jpg'), os.path.join(ins, 'blue.jpg')
Image.new('RGB', (1600, 900), (20, 200, 40)).save(green, quality=95)
Image.new('RGB', (1600, 900), (30, 60, 220)).save(blue, quality=95)
words = [[300 + 600 * i, 700 + 600 * i, 'слово'] for i in range(18)]
edl = {'keep': [{'in_ms': 0, 'out_ms': 12000}], 'words': words, 'bumpers': False, 'cta': False, 'sfx': False, 'zoom': 'off',
       'chunk_s': 40, 'srt': '', 'denoise': False, 'pip_docs': True, 'exit_fx': False,
       'inserts': [{'marker': '1', 'kind': 'source_media', 'path': green, 'at_ms': 2000, 'dur_ms': 4000, 'layout': 'corner', 'badge': ''},
                   {'marker': '2', 'kind': 'source_media', 'path': blue, 'at_ms': 7000, 'dur_ms': 3000, 'layout': 'full', 'badge': ''}]}
r = app.do_render_safe(ep, dict(edl))
check('монтаж прошёл без запасного режима', not r.get('safe_mode') and not r.get('error'), {k: r.get(k) for k in ('safe_mode', 'error')})
fin = os.path.join(d, 'out', 'final.mp4')
f0 = frame(fin, 1.0, os.path.join(tmp, 'f0.png'))
f1 = frame(fin, 4.0, os.path.join(tmp, 'f1.png'))
f2 = frame(fin, 8.5, os.path.join(tmp, 'f2.png'))
W, H = f1.size
sx, sy = W / 1920.0, H / 1080.0
card = tuple(int(v) for v in (cx * sx + 60, cy * sy + 60, (cx + cw) * sx - 60, (cy + ch) * sy - 60))
g = mean(f1, card)
check('угол: зелёная карточка справа сверху', g[1] > 150 and g[0] < 90 and g[2] < 110, g)
low_left = (int(80 * sx), int(700 * sy), int(700 * sx), int(1000 * sy))
check('угол: ведущий на весь кадр, не размыт (слева внизу как без вставки)', diff(f0, f1, low_left) < 6, round(diff(f0, f1, low_left), 2))
mid = (int(860 * sx), int(440 * sy), int(1060 * sx), int(640 * sy))
check('угол: середина кадра — ведущий (карточки там нет)', diff(f0, f1, mid) < 6, round(diff(f0, f1, mid), 2))
b = mean(f2, mid)
check('большая карточка: синее фото по центру', b[2] > 150 and b[1] < 120, b)
check('большая карточка: фон — размытая запись (слева внизу не как без вставки)', diff(f0, f2, low_left) > 15, round(diff(f0, f2, low_left), 2))

# 28.12: карточка в углу не закрывает лицо — лицо «находит» подставной поиск
import numpy as np  # noqa: E402
import cv2  # noqa: E402
face = [0, 0, 0, 0]                 # x, y, ширина, высота в кадре 640×360
det = types.SimpleNamespace(detect=lambda im: (1, np.array([face], np.float32) if face[2] else None))
real = cv2.FaceDetectorYN
cv2.FaceDetectorYN = types.SimpleNamespace(create=lambda *a, **k: det)
keep_, isfile = [(0.0, 12.0, 1)], os.path.isfile
os.path.isfile = lambda p: True if p == app.FACE_MODEL else isfile(p)
for what, f, res, where in (('лицо по центру — карточка на месте', [280, 60, 80, 110], [], ('corner', None)), ('лица не видно — на месте', [0, 0, 0, 0], [], ('corner', None)),
                            ('лицо под карточкой — карточка слева', [430, 20, 120, 160], [['1', 'слева']], ('corner', app.CORNER_PAD)), ('лицо во весь кадр — с ведущим в окошке', [120, 10, 400, 330], [['1', 'с окошком']], ('full_pip', None))):
    face[:] = f
    I = [dict(i) for i in edl['inserts']]
    got = app.corner_faces(raw, I, keep_, [])
    check('угол: ' + what, got == res and (I[0]['layout'], I[0].get('corner_x')) == where and I[1]['layout'] == 'full', (got, I[0]))
face[:] = [430, 20, 120, 160]
I = [dict(edl['inserts'][0], marker=m) for m in 'аб']
check('угол: сторона одна на выпуск', app.corner_faces(raw, I, keep_, []) == [['а', 'слева'], ['б', 'слева']] and all(i['corner_x'] == app.CORNER_PAD for i in I), I)
face[:] = [321, 95, 80, 110]          # волосы у самой карточки: меньше 2,5 % — не трогаем
check('угол: чуть задела волосы — на месте', app.corner_faces(raw, [dict(edl['inserts'][0])], keep_, []) == [], 0)
face[:] = [430, 20, 120, 160]
r = app.do_render_safe(ep, dict(edl))
f3 = frame(fin, 4.0, os.path.join(tmp, 'f3.png'))
left = tuple(int(v) for v in (app.CORNER_PAD * sx + 60, cy * sy + 60, (app.CORNER_PAD + cw) * sx - 60, (cy + ch) * sy - 60))
g = mean(f3, left)
check('угол: карточка слева сверху, справа — ведущий', g[1] > 150 and g[0] < 90 and diff(f0, f3, card) < 6 and r.get('corner') == [['1', 'слева']], (g, r.get('corner')))
cv2.FaceDetectorYN, os.path.isfile = real, isfile
print('кадры:', tmp)
print('ВСЁ OK' if ok else 'ЕСТЬ ОШИБКИ')
sys.exit(0 if ok else 1)
