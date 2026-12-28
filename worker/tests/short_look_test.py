"""23.12 «Вставки в шортсах» (fx_short_inserts, задача 78): шортс из длинного выпуска со вставками 9:16 — без сети и базы.
- какие вставки длинного попали в шортс и на какой секунде (вырезанные паузы, вклейка «Радар»), запас — картинки того же сюжета
- план: первый кадр — ведущий, без дыр и мельканий, чужое видео не дольше 9 с, лицо — не меньше половины; шортс-мнение без вставок берёт картинки сюжета
- 400 случайных раскладов: план всегда проходит проверку движка
- монтаж: шортс собрался, вставка сверху, ведущий снизу; движок упал — шортс собирается как раньше
Запуск: python3 worker/tests/short_look_test.py (нужны ffmpeg и Pillow)."""
import os, random, subprocess, sys, tempfile, types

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
import app, vertical  # noqa: E401,E402
from PIL import Image  # noqa: E402

ok = True


def check(name, cond, extra=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra and not cond else ''))
    ok = ok and bool(cond)


tmp = tempfile.mkdtemp()


def touch(n):
    p = os.path.join(tmp, n)
    open(p, 'w').close()
    return p


# --- что попало в шортс. Запись: 0–100 с, вырезано 20–25; в ролике на 40-й секунде вклейка 2 с
keep, gaps = [[0.0, 20.0, 1], [25.0, 100.0, 1]], [(40.0, 2.0)]
ins = [dict(marker='c0', kind='chapter', path=touch('c0.mov'), at_ms=0, dur_ms=3000),
       dict(marker='1', kind='source_media', path=touch('old.jpg'), at_ms=4000, dur_ms=5000, badge='Источник: Старый сюжет'),
       dict(marker='c1', kind='chapter', path=touch('c1.mov'), at_ms=12000, dur_ms=3000),
       dict(marker='2', kind='source_media', path=touch('a.jpg'), at_ms=16000, dur_ms=5000, badge='Источник: А'),
       dict(marker='3', kind='source_media', path=touch('b.mp4'), at_ms=22000, dur_ms=8000, badge='Источник: Б'),
       dict(marker='4', kind='quote', path=touch('q.mp4'), at_ms=32000, dur_ms=9000, v={'quote': 'Слова'}),
       dict(marker='5', kind='lower', path=touch('l.mov'), at_ms=36000, dur_ms=5000),
       dict(marker='6', kind='map', path=touch('m.mp4'), at_ms=52000, dur_ms=8000)]
items, pool = app.short_items(ins, [(37.0, 60.0)], keep, gaps)   # запись 37–60 = ролик 32–57 (вклейка на 40-й)
check('в шортсе — цитата и карта, без плашки и старого сюжета', [i['marker'] for i in items] == ['4', '6'], items)
check('место в шортсе: цитата с нуля, карта — без вклейки', items and items[0]['t'] == 0 and abs(items[1]['t'] - 18.0) < .05, [(i['t'], i['d']) for i in items])
check('запас — картинки этого же сюжета, видео первым', [i['marker'] for i in pool] == ['3', '2'], pool)
items, pool = app.short_items(ins, [(18.0, 20.0), (25.0, 33.0)], keep, gaps)
check('шортс через вырезанную паузу: время без неё', items and [i['marker'] for i in items] == ['2', '3'] and items[0]['t'] == 0 and abs(items[1]['t'] - 4.0) < .05, [(i['marker'], i['t'], i['d']) for i in items])

# --- план
img, vid, tall = {'w': 1600, 'h': 900, 'duration': 0}, {'w': 1280, 'h': 720, 'duration': 12.0}, {'w': 720, 'h': 1280, 'duration': 12.0}


def words(total, rnd=None):
    out, t, n = [], .2, 0
    while t < total - .6:
        n += 1
        out.append([round(t, 3), round(t + .32, 3), 'слово' + ('.' if n % 9 == 0 else ',' if n % 5 == 0 else '')])
        t += .4 if rnd is None else rnd.uniform(.3, .6)
    return out


def it(t, d, kind='source_media', path='/x/a.jpg', info=img, **k):
    return dict(t=t, d=d, kind=kind, path=path, info=info, source='Источник: К', v={}, **k)


p = vertical.short_plan(words(40), [it(0, 9), it(14, 10, path='/x/v.mp4', info=vid), it(30, 9, 'quote', '/x/q.mp4', img, card='/x/q.png')], 40)
s = p['segments']
check('первый кадр — ведущий, потом вставка', s[0]['layout'] == 'host' and s[0]['t1'] <= 2.0 and s[1]['layout'] == 'split', s[:2])
check('горизонтальное видео — сверху, цитата — своей карточкой', [x['layout'] for x in s if x.get('insert')] == ['split', 'split', 'card'], [x['layout'] for x in s])
check('план проходит проверку движка', p['check']['ok'], p['check'])
p = vertical.short_plan(words(30), [it(5, 9, path='/x/t.mp4', info=tall)], 30)
check('вертикальное видео — на весь экран, до 9 с', any(x['layout'] == 'voice' and x['t1'] - x['t0'] <= 9.05 for x in p['segments']), p['segments'])
p = vertical.short_plan(words(60), [], 60, pool=[it(0, 0, path='/x/v.mp4', info=vid), it(0, 0, path='/x/b.jpg'), it(0, 0, path='/x/c.jpg')])
u = [x for x in p['segments'] if x.get('insert')]
check('шортс-мнение без вставок: картинки сюжета, каждая один раз', 2 <= len(u) <= 4 and len({x['insert']['path'] for x in u}) == len(u) and u[0]['t0'] < 12, [(x['t0'], x['insert']['path']) for x in u])
p = vertical.short_plan(words(20), [], 20)
check('ни вставок, ни запаса — один ведущий, со сменой плана', p['check']['ok'] and {x['layout'] for x in p['segments']} <= {'host', 'close'}, p['segments'])
check('скрин, цифра без слов, карта — тоже сверху', [vertical._short_kind(it(0, 5, k))[0] for k in ('screenshot', 'number', 'map')] == ['split'] * 3 and vertical._short_kind(it(0, 5, 'chapter')) is None)
rnd, bad = random.Random(2312), []
for n in range(400):
    total = rnd.uniform(9, 150)
    its, t = [], rnd.uniform(0, 8)
    while t < total - 2:
        d = rnd.uniform(2, 12)
        k = rnd.choice(['source_media'] * 5 + ['quote', 'number', 'map', 'screenshot', 'post', 'steps'])
        inf = rnd.choice([img, vid, tall])
        its.append(it(round(t, 3), round(min(d, total - t), 3), k, '/x/%d.%s' % (rnd.randrange(30), 'mp4' if inf is not img or k == 'map' else 'jpg'), inf, card='/x/c.png' if rnd.random() < .7 else None))
        t += d * rnd.uniform(.6, 2.5)
    pl = [it(0, 0, path='/x/p%d.jpg' % j) for j in range(rnd.randrange(5))]
    try:
        p = vertical.short_plan(words(total, rnd), its, total, pool=pl)
    except Exception as e:  # noqa
        bad.append((n, 'упал: %r' % e))
        continue
    s = p['segments']
    if not p['check']['ok']:
        bad.append((n, p['check']['errors']))
    if s[0]['t0'] != 0 or abs(s[-1]['t1'] - total) > .01 or any(abs(a['t1'] - b['t0']) > 1e-3 for a, b in zip(s, s[1:])):
        bad.append((n, 'дыра'))
    if s[0]['layout'] not in ('host', 'close') or any(x['t1'] - x['t0'] < .7 for x in s):
        bad.append((n, 'мелькание', min(x['t1'] - x['t0'] for x in s)))
check('400 случайных раскладов — все годятся движку', not bad, bad[:4])

# --- субтитры не на лице: сплит при лице в середине кадра 16:9 (как у Алекса)
face = {'cx': .53, 'ey': .435, 'fh': .25, 'fw': .1, 'found': True}
sp = vertical.split_view(face, vertical.SHORT_LOOK['layouts']['split']['host']['face_y'], 908, 1920, 1080)
top = 908 - sp['crop_y']
low = top + (face['ey'] + .6 * face['fh']) * sp['h']
check('сплит: подбородок выше субтитров, картинки хватает до низа', low < vertical.SHORT_SUBS - 180 and sp['crop_y'] + sp['band'] <= sp['h'], (low, sp))
check('короткие новости: сплит как был', vertical.split_view(None, [990, 1240], 908) == {'w': 1080, 'h': 1920, 'x': 0, 'crop_y': vertical.split_view(None, [990, 1240], 908)['crop_y'], 'band': 1012, 'top': 908})
hv = vertical.host_view(face, 1.0, 640, 1920, 1080)
check('ведущий: широкий кадр закрывает экран, лицо по центру', hv['h'] == 1920 and abs(face['cx'] * hv['w'] - hv['x'] - 540) < 3, hv)

# --- монтаж целиком: 12 с, фото красное сверху, ведущий синий
ep = 'short-look'
d, insd = app.epdir(ep), app.epdir(ep, 'inserts')
raw = os.path.join(d, 'raw.mp4')
Image.new('RGB', (1920, 1080), (40, 70, 200)).save(tmp + '/h.png')
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-loop', '1', '-i', tmp + '/h.png', '-f', 'lavfi', '-i', 'sine=f=220:d=12', '-t', '12', '-r', '30', '-c:v', 'libx264',
                '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', raw], check=True)
ph = os.path.join(insd, 'p.jpg')
Image.new('RGB', (1600, 900), (210, 40, 40)).save(ph, quality=95)
ws = [[300 + 500 * i, 650 + 500 * i, 'слово'] for i in range(22)]
edl = {'keep': [{'in_ms': 0, 'out_ms': 12000}], 'words': ws, 'bumpers': False, 'cta': False, 'sfx': False, 'zoom': 'off', 'chunk_s': 40, 'srt': '', 'denoise': False,
       'pip_docs': True, 'short_look': 2, 'shorts_layout': 'crop',
       'inserts': [{'marker': '1', 'kind': 'source_media', 'path': ph, 'at_ms': 3000, 'dur_ms': 5000, 'layout': 'full_pip', 'badge': 'Источник: К'}],
       'shorts': [{'name': 'short_1', 'title': 'x', 'ranges': [{'in_ms': 0, 'out_ms': 12000}], 'words': [{'s': a, 'e': b, 'w': w} for a, b, w in ws], 'dur_ms': 12000}]}


def px(t, x, y):
    f = os.path.join(tmp, 'f.png')
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-ss', '%.2f' % t, '-i', os.path.join(d, 'out', 'short_1.mp4'), '-frames:v', '1', f], check=True)
    return Image.open(f).convert('RGB').getpixel((x, y))


r = app.do_render_safe(ep, dict(edl))
sh = (r.get('shorts') or [{}])[0]
check('шортс собрался со вставкой', not r.get('safe_mode') and sh.get('inserts') == 1, r.get('shorts'))
pr = app.probe(os.path.join(d, 'out', 'short_1.mp4'))
check('шортс 1080×1920, 12 с, со звуком', (pr['width'], pr['height']) == (1080, 1920) and abs(pr['duration'] - 12) < .2 and pr['audio'], pr)
a, b, c = px(5.0, 900, 800), px(5.0, 100, 1700), px(1.0, 540, 800)
check('вставка сверху, ведущий снизу; в начале — ведущий на весь экран', a[0] > 150 and a[2] < 90 and b[2] > 140 and c[2] > 140 and c[0] < 90, (a, b, c))
check('рабочие файлы убраны', not [x for x in os.listdir(os.path.join(d, 'out')) if x.startswith('short_1_')], os.listdir(os.path.join(d, 'out')))
# 23.12: субтитры под карточку на весь экран — тёмные на светлой, на красной звучащее слово жёлтым
cap, real = {}, vertical.render
ph2 = os.path.join(insd, 'p2.jpg')
Image.new('RGB', (1600, 900), (40, 160, 40)).save(ph2, quality=95)


def spy(plan, *a, **k):
    cap.update(segs=plan['segments'], ass={t: open(f, encoding='utf-8').read() for t, f in plan['ass_by'].items()})
    return real(plan, *a, **k)


vertical.render = spy
try:
    q = dict(edl, inserts=[dict(edl['inserts'][0], kind='quote', at_ms=1800, dur_ms=3200, v={'quote': 'Слова человека', 'label': 'Кто-то'}),
                           dict(edl['inserts'][0], path=ph2, marker='2', kind='number', at_ms=6800, dur_ms=3200, v={'number': '700', 'label': 'пленных'})])
    r = app.do_render_safe(ep, q)
finally:
    vertical.render = real
tn = [x.get('tone') for x in cap['segs'] if x['layout'] == 'card']
check('карточки шортса: у цитаты светлый тон, у цифры красный', tn == ['light', 'red'] and set(cap['ass']) == {'light', 'red'}, (tn, r.get('shorts')))
check('на светлой — тёмные буквы без обводки, на красной — слово жёлтым; строк столько же', ',SubL,' in cap['ass']['light'] and 'Style: SubL,' in cap['ass']['light'] and ',Main,' not in cap['ass']['light']
      and '&H4FD5FF&' in cap['ass']['red'] and 'Style: SubR,' in cap['ass']['red'] and cap['ass']['light'].count('Dialogue') == len(ws), cap['ass']['light'][:900])
old = vertical.short_plan
vertical.short_plan = lambda *a, **k: 1 / 0
try:
    r = app.do_render_safe(ep, dict(edl))
finally:
    vertical.short_plan = old
sh = (r.get('shorts') or [{}])[0]
c = px(5.0, 900, 800)
check('движок упал — шортс собран как раньше, с предупреждением', sh.get('name') == 'short_1' and 'inserts' not in sh and c[2] > 140, (sh, c))
# --- 28.12: ведущий наклонился вбок — кадр этих планов по лицу; «лицо» — зелёный прямоугольник, поиск подставной
import numpy as np  # noqa: E402
import cv2  # noqa: E402


class Green:
    def detect(self, im):
        m = (im[:, :, 1] > 140) & (im[:, :, 0] < 110) & (im[:, :, 2] < 110)
        ys, xs = np.where(m)
        if len(xs) < 50:
            return 1, None
        x, y, w, h = xs.min(), ys.min(), np.ptp(xs) + 1, np.ptp(ys) + 1
        return 1, np.array([[x, y, w, h, x + w * .3, y + h * .4, x + w * .7, y + h * .4, x + w / 2, y + h / 2, 0, 0, 0, 0, .9]], np.float32)


real_det, isfile, exists = cv2.FaceDetectorYN, os.path.isfile, os.path.exists
cv2.FaceDetectorYN = types.SimpleNamespace(create=lambda *a, **k: Green())
os.path.exists = lambda p: True if p == vertical.FACE_MODEL else exists(p)
ep2 = 'short-lean'
d2, insd2 = app.epdir(ep2), app.epdir(ep2, 'inserts')
raw2 = os.path.join(d2, 'raw.mp4')
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=0x2846C8:size=1920x1080:rate=30:duration=20', '-f', 'lavfi', '-i', 'color=c=0x20D040:size=230x300:rate=30:duration=20',
                '-f', 'lavfi', '-i', 'sine=f=220:d=20', '-filter_complex', "[0:v][1:v]overlay=x='if(lt(t,13),845,1130)':y=320[v]", '-map', '[v]', '-map', '2:a', '-t', '20', '-c:v', 'libx264', '-preset', 'ultrafast',
                '-g', '30', '-pix_fmt', 'yuv420p', '-c:a', 'aac', raw2], check=True)
ph3 = os.path.join(insd2, 'p.jpg')
Image.new('RGB', (1600, 900), (210, 40, 40)).save(ph3, quality=95)
ws2 = [[300 + 500 * i, 650 + 500 * i, 'слово' + ('.' if i % 6 == 5 else '')] for i in range(38)]
e2 = dict(edl, keep=[{'in_ms': 0, 'out_ms': 20000}], words=ws2, inserts=[dict(edl['inserts'][0], path=ph3)],
          shorts=[{'name': 'short_1', 'title': 'x', 'ranges': [{'in_ms': 0, 'out_ms': 20000}], 'words': [{'s': a, 'e': b, 'w': w} for a, b, w in ws2], 'dur_ms': 20000}])


def green(path, t):      # где лицо в кадре шортса: левый и правый край
    f = os.path.join(tmp, 'g.png')
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-ss', '%.2f' % t, '-i', path, '-frames:v', '1', f], check=True)
    a = np.asarray(Image.open(f).convert('RGB')).astype(int)[300:1300]
    xs = np.where((a[:, :, 1] > 140) & (a[:, :, 0] < 110) & (a[:, :, 2] < 110))[1]
    return (int(xs.min()), int(xs.max())) if len(xs) else (0, 0)


try:
    r = app.do_render_safe(ep2, dict(e2))
finally:
    cv2.FaceDetectorYN, os.path.exists = real_det, exists
f2 = os.path.join(d2, 'out', 'short_1.mp4')
sh = (r.get('shorts') or [{}])[0]
g0, g1 = green(f2, 1.0), green(f2, 18.0)
check('ведущий на месте — кадр прежний, лицо по центру', abs(sum(g0) / 2 - 540) < 12, g0)
check('наклонился вбок — лицо целиком в кадре', sh.get('faces', 0) >= 1 and g1[0] > 25 and g1[1] < 1055, (sh, g1))
segs_ = [{'t0': 0., 't1': 4., 'layout': 'host'}, {'t0': 4., 't1': 8., 'layout': 'card'}]
check('лица нет на записи — ничего не меняем', vertical.seg_faces(segs_, f2, None, {}, (1920, 1080)) == 0 and not any('face' in x for x in segs_))
print('ВСЁ OK' if ok else 'ЕСТЬ ОШИБКИ')
sys.exit(0 if ok else 1)
