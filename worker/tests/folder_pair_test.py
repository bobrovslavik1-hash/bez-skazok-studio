"""Перепутал папку (24.12, задача 83): длинная запись в папке коротких и короткая в папке длинных попадают тому процессу, чьи они.
Без сети и без Диска: список папок и «взгляд» на файл подменены, разбор ffprobe — на настоящих файлах (лёжа, стоя, повёрнут меткой, как с iPhone).
Запуск: python3 worker/tests/folder_pair_test.py"""
import asyncio
import datetime
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
TMP = tempfile.mkdtemp(prefix='pair_')
os.environ['MEDIA_DIR'], os.environ['STATE_DIR'] = os.path.join(TMP, 'media'), os.path.join(TMP, 'state')
import app  # noqa: E402

fails = 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)) if extra != '' else ''))
    fails += 0 if cond else 1


# ---------- чей файл ----------
T = [((1920, 1080, 1400), 'long', 'лёжа, 23 минуты'), ((3840, 2160, 601), 'long', 'лёжа, 10 минут'), ((1920, 1080, 200), '', 'лёжа, 3 минуты — решает папка'),
     ((2160, 3840, 190), 'short', 'стоя, 3 минуты'), ((1080, 1920, 14 * 60), 'short', 'стоя, 14 минут (перечитывал)'), ((1080, 1920, 1300), '', 'стоя, 22 минуты — решает папка'),
     ((1080, 1080, 900), '', 'квадрат'), ((0, 0, 0), '', 'не прочитали')]
bad = [t[2] for t in T if app.file_kind(*t[0]) != t[1]]
check(not bad, 'длинный или короткий — по повороту и длине', bad or len(T))

# ---------- взгляд на файл: настоящий ffprobe, вместо Диска — файл рядом ----------
real_run = subprocess.run
flat, turned = os.path.join(TMP, 'flat.mov'), os.path.join(TMP, 'turned.mov')
real_run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-t', '3', '-i', 'testsrc=s=320x180:r=30', '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', flat], check=True)
real_run(['ffmpeg', '-y', '-v', 'error', '-display_rotation:v:0', '-90', '-i', flat, '-c', 'copy', turned], check=True)
asked = []


def fake_run(cmd, **kw):
    if cmd[0] == 'ffprobe' and 'googleapis.com' in cmd[-1]:
        asked.append(cmd)
        i = cmd.index('-headers')
        name = cmd[-1].split('/files/')[1].split('?')[0]
        return real_run(cmd[:i] + cmd[i + 2:-1] + [{'FLAT': flat, 'TURNED': turned}.get(name, os.path.join(TMP, 'net.mov'))], **kw)
    return real_run(cmd, **kw)


app.subprocess.run = fake_run
a, b, c = app._drive_look('FLAT', 'TOKEN'), app._drive_look('TURNED', 'TOKEN'), app._drive_look('NONE', 'TOKEN')
app.subprocess.run = real_run
check(a[:2] == (320, 180) and abs(a[2] - 3) < 0.1, 'лежачий файл: ширина, высота, длина', a)
check(b[:2] == (180, 320), 'повёрнут меткой, как с iPhone, — стоячий', b)
check(c == (0, 0, 0.0) and 'Bearer TOKEN' in ' '.join(asked[0]), 'файла нет — пусто, без падения; ключ Диска — в заголовке', c)

# ---------- папки ----------
now = datetime.datetime.now(datetime.timezone.utc)
iso = lambda h: (now - datetime.timedelta(hours=h)).isoformat().replace('+00:00', 'Z')  # noqa: E731
vid = lambda i, name, h=1: {'id': i, 'name': name, 'size': '900000000', 'mimeType': 'video/quicktime', 'createdTime': iso(h)}  # noqa: E731
LOOK = {'L1': (3840, 2160, 1400.0), 'L2': (3840, 2160, 1300.0), 'S1': (2160, 3840, 185.0), 'S2': (2160, 3840, 260.0), 'M': (1920, 1080, 180.0), 'OLD': (3840, 2160, 1400.0), 'A': (2160, 3840, 100.0)}
BOX, looks, broken = {}, [], set()


def children(folder, token, fields=''):
    if folder in broken:
        raise RuntimeError('Диск не ответил')
    return [dict(f) for f in BOX.get(folder, [])]


def look(fid, token, timeout=15.0):
    looks.append(fid)
    if fid in broken:
        raise subprocess.TimeoutExpired('ffprobe', timeout)
    return LOOK.get(fid, (0, 0, 0.0))


app.gtoken, app._drive_children, app._drive_look = (lambda: 'TOKEN'), children, look
names = lambda folder: [f['name'] for f in app.do_drive_list(folder)['files']]  # noqa: E731
BOX.update(LONG=[vid('L1', 'IMG_1.MOV'), vid('S1', 'IMG_2.MOV')], SHORT=[vid('S2', 'IMG_3.MOV'), vid('L2', 'IMG_4.MOV')], AUTO=[vid('A', 'IMG_9.MOV')])
check(names('LONG') == ['IMG_1.MOV', 'IMG_2.MOV'] and not looks, 'Студия пару не назвала — всё как раньше, файлы не смотрим')


class Req:
    def __init__(self, b):
        self.b = b

    async def json(self):
        return self.b


pair = lambda **k: asyncio.run(app.drive_pair(Req(k)))  # noqa: E731
r = pair(on=True, long='LONG', short='SHORT')
check(r['ok'] and json.load(open(app.PAIR_FILE)) == {'on': True, 'long': 'LONG', 'short': 'SHORT'}, 'пара папок запомнена на диске сервера', r)
check(names('LONG') == ['IMG_1.MOV', 'IMG_4.MOV (лежала в папке коротких)'], 'длинные: своя + длинная из папки коротких, короткой здесь нет', names('LONG'))
check(names('SHORT') == ['IMG_3.MOV', 'IMG_2.MOV (лежала в папке длинных)'], 'короткие: своя + короткая из папки длинных', names('SHORT'))
n = len(looks)
check(sorted(set(looks)) == ['L1', 'L2', 'S1', 'S2'] and n == 4 and names('LONG') and len(looks) == n, 'каждый файл смотрим один раз', looks)
ids = {f['id'] for f in app.do_drive_list('LONG')['files']} & {f['id'] for f in app.do_drive_list('SHORT')['files']}
check(not ids, 'один файл двум процессам не достаётся', ids)
check(names('AUTO') == ['IMG_9.MOV'] and 'A' not in looks, 'папка другого направления — не наше дело')

BOX.update(LONG=[vid('M', 'IMG_5.MOV'), vid('OLD', 'IMG_6.MOV', 80)], SHORT=[vid('OLD', 'IMG_7.MOV', 80)])
check(names('LONG') == ['IMG_5.MOV', 'IMG_6.MOV'] and names('SHORT') == ['IMG_7.MOV'] and 'OLD' not in looks, 'спорная запись и старые файлы — как лежат')

BOX.update(LONG=[vid('S9', 'IMG_8.MOV'), vid('S1', 'IMG_2.MOV')], SHORT=[vid('L2', 'IMG_4.MOV')])
broken.add('S9')
check(names('LONG') == ['IMG_8.MOV', 'IMG_4.MOV (лежала в папке коротких)'], 'один файл не открылся — он как лежит, остальные разобраны', names('LONG'))
broken.discard('S9')
LOOK['S9'] = (2160, 3840, 200.0)
check('IMG_8.MOV' not in ' '.join(names('LONG')) and 'IMG_8.MOV (лежала в папке длинных)' in names('SHORT'), 'в следующий раз посмотрели снова — разобрались')
broken.add('SHORT')
check(names('LONG') == [], 'соседняя папка не ответила — чужую всё равно не берём', names('LONG'))
broken.clear()
app.KIND_WAIT_S, LOOK['N1'] = 0.0, (3840, 2160, 1400.0)
BOX['SHORT'] = [vid('N1', 'IMG_10.MOV')]
check(names('SHORT') == ['IMG_10.MOV', 'IMG_8.MOV (лежала в папке длинных)', 'IMG_2.MOV (лежала в папке длинных)'], 'время на просмотр вышло — новый файл как лежит', names('SHORT'))
app.KIND_WAIT_S = 35.0
os.makedirs(os.path.join(app.MEDIA, '_rehearse'), exist_ok=True)
open(os.path.join(app.MEDIA, '_rehearse', 'r1.mov'), 'wb').write(b'0' * 2000000)
json.dump({'id': 'r1', 'folder_id': 'SHORT', 'name': 'РЕПЕТИЦИЯ.mov'}, open(os.path.join(app.MEDIA, '_rehearse', 'r1.json'), 'w'), ensure_ascii=False)
check('РЕПЕТИЦИЯ.mov' in names('SHORT') and 'РЕПЕТИЦИЯ.mov' not in ' '.join(names('LONG')), 'репетиция — на месте')
pair(on=False, long='LONG', short='SHORT')
check(names('LONG') == ['IMG_8.MOV', 'IMG_2.MOV'], 'выключено — всё как раньше', names('LONG'))
check(pair(on=True, long='', short='')['long'] == '' and names('LONG') == ['IMG_8.MOV', 'IMG_2.MOV'], 'папки не названы — всё как раньше')
open(app.PAIR_FILE, 'w').write('{не json')
check(names('LONG') == ['IMG_8.MOV', 'IMG_2.MOV'], 'файл пары испорчен — всё как раньше')
print('ИТОГ:', 'всё хорошо' if not fails else f'ошибок: {fails}')
sys.exit(1 if fails else 0)
