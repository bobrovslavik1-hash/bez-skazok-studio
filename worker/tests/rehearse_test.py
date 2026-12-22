"""Репетиция коротких на сервере монтажа (22.12, задача 72, Главный план Л1): без сети и без Диска.
- план: из слов длинной записи (asr.json её папки) и сценария — сценарий коротких (как после «Разбор коротких») и куски записи, длина ≈ 2:50;
- запись: куски собираются в вертикальный файл, КН3 видит его в папке коротких рядом с настоящими файлами Диска; чужая папка — не видит;
- «скачивание»: файл забирают (в списке больше нет), лёгкая копия вертикальная, звук для расшифровки есть;
- битый вход — отказ словами.
Запуск: python3 worker/tests/rehearse_test.py"""
import gzip
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
os.environ['MEDIA_DIR'] = tempfile.mkdtemp(prefix='reh_')
import app  # noqa: E402
import rehearse as R  # noqa: E402

fails = 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)) if extra != '' else ''))
    fails += 0 if cond else 1


d = json.load(gzip.open(os.path.join(HERE, '..', '..', 'n8n', 'tests', 'data_2026-12-10.json.gz')))
LONG = 'news-20261210-1500-test'
with open(os.path.join(app.epdir(LONG), 'asr.json'), 'w', encoding='utf-8') as f:
    json.dump({'words': [{'start': w[0], 'end': w[1], 'text': w[2]} for w in d['words']]}, f, ensure_ascii=False)
p = app.do_rehearse_plan(LONG, {'script': d['script'], 'long_id': 'news-20261210-1300-abc', 'seconds': 170})
sc = p['script']
check(sc['v']['from'] == 'news-20261210-1300-abc' and sc['v']['rehearsal'] and 'РЕПЕТИЦИЯ' in sc['title'], 'сценарий помечен как репетиция, вставки — от длинного', sc['title'])
check(3 <= len(sc['v']['stories']) <= 5 and sc['segments'][0]['rubric'] == 'hook' and all(i.get('v_layout') for i in sc['inserts']), 'крючок, сюжеты, шаблоны вставок', len(sc['inserts']))
check(all(b > a >= 0 for a, b in p['pieces']) and 60 < p['total_s'] < 200, 'куски записи и длина', (len(p['pieces']), p['total_s']))
try:
    app.do_rehearse_plan('news-net', {'script': d['script']})
    check(False, 'нет слов записи — отказ')
except ValueError as e:
    check('слов записи нет' in str(e), 'нет слов записи — отказ словами', e)

# ---------- запись ----------
src = os.path.join(app.MEDIA, 'long.mp4')
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-t', '8', '-i', 'testsrc=s=640x360:r=30', '-f', 'lavfi', '-t', '8', '-i', 'sine=f=300:r=48000',
                '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', src], check=True)
real, asked = R.cut_vertical, []


def fake_cut(url, pieces, out, headers='', step=None, **kw):
    asked.append((url, headers))
    return real(src, pieces, out, cx=0.5, size=(270, 480), step=step)


R.cut_vertical = fake_cut
app.gtoken = lambda: 'TOKEN'
app._drive_children = lambda folder, token, fields='': [{'id': 'drv1', 'name': 'IMG_1.MOV', 'size': '500000000', 'mimeType': 'video/quicktime', 'createdTime': '2026-12-22T10:00:00Z'}]
r = app.do_vertical_rehearse('short-20261222-1800-reh', {'file_id': 'FILE1', 'folder_id': 'SHORTS', 'pieces': [[500, 3500], [4000, 7000]]})
check('drive/v3/files/FILE1' in asked[0][0] and 'Bearer TOKEN' in asked[0][1], 'куски берутся прямо с Диска')
check(abs(r['duration'] - 6.0) < 0.2 and r['bytes'] > 1000, 'вертикальная запись собрана', (r['duration'], r['bytes']))
L = app.do_drive_list('SHORTS')['files']
me = [f for f in L if f['id'].startswith('rehearse_')]
check(len(L) == 2 and me and me[0]['name'] == 'РЕПЕТИЦИЯ short-20261222-1800-reh.mov' and me[0]['mimeType'].startswith('video/') and int(me[0]['size']) > 0,
      'КН3 видит запись в папке коротких рядом с настоящими файлами', me)
check(all(not f['id'].startswith('rehearse_') for f in app.do_drive_list('NEWS')['files']), 'в папке длинных репетиции нет')
got = app.do_vertical_fetch('short_day-20261222-1802-vabc', me[0]['id'])
check(got['source']['h'] > got['source']['w'] and os.path.isfile(got['proxy']) and os.path.isfile(os.path.join(app.epdir('short_day-20261222-1802-vabc'), 'audio.mp3')),
      '«скачано»: кадр вертикальный, лёгкая копия и звук есть', got['source'])
check(not [f for f in app.do_drive_list('SHORTS')['files'] if f['id'].startswith('rehearse_')] and not os.listdir(os.path.join(app.MEDIA, '_rehearse')),
      'запись забрали — в папке её больше нет, следов не осталось')
for bad, why in (({'pieces': []}, 'куски'), ({'pieces': [[5, 1]], 'folder_id': 'x'}, 'куски'), ({'pieces': [[0, 500000]], 'folder_id': 'x'}, 'куски'), ({'pieces': [[0, 1000]]}, 'папки')):
    try:
        app.do_vertical_rehearse('short-x-reh', bad)
        check(False, 'битый вход — отказ', bad)
    except ValueError as e:
        check(why in str(e), 'битый вход — отказ словами', e)

print('ИТОГ:', 'всё хорошо' if not fails else f'ошибок: {fails}')
sys.exit(1 if fails else 0)
