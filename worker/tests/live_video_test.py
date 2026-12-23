"""Живое видео для вставок (23.12, задача 76): worker/live.py и адреса /live/* на синтетическом «ролике из поста».
Ролик 30 с: 0–1,2 чёрное, 1,2–9 сцена А, 9–21 сцена Б, 21–23 чёрное, 23–30 сцена В. Проверяем: склейки и чёрное найдены; кадры — из
каждой живой сцены и не чёрные; тот же ролик в другом сжатии — тот же отпечаток, другой — другой; стоп-кадр и чёрный экран не проходят;
скачивание прямым файлом, а с протухшим адресом — через yt-dlp (подставной); кусок режется без звука, не на чёрном, не дольше 25 с, край
у склейки уходит на неё; вертикальное видео остаётся вертикальным; нарезка репетиции собирается; уборка. Плохой ролик — ответ с причиной,
а не ошибка сервера. Запуск: python3 worker/tests/live_video_test.py (нужен ffmpeg)."""
import base64
import functools
import http.server
import io
import os
import subprocess
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
MEDIA, WEB, BIN = tempfile.mkdtemp(), tempfile.mkdtemp(), tempfile.mkdtemp()
os.environ['MEDIA_DIR'] = MEDIA
os.environ.setdefault('STATE_DIR', tempfile.mkdtemp())
os.environ['PUBLIC_BASE'] = 'https://media.example/m/x'
os.environ['PATH'] = BIN + os.pathsep + os.environ['PATH']
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app  # noqa: E402
import live  # noqa: E402

app.MEDIA, app.KEY = MEDIA, ''
api = TestClient(app.app)
N = [0]


def check(ok, what):
    N[0] += 1
    print(('ok  ' if ok else 'FAIL') + ' ' + what, flush=True)
    if not ok:
        sys.exit(1)


def ff(*a):
    subprocess.run(['ffmpeg', '-y', '-v', 'error', *a], check=True)


def make(path, size='1280x720', sound=True, crf='24'):
    w, h = size.split('x')
    flt = ("color=c=black:s=%s:r=25:d=1.2[k0];mandelbrot=s=%s:r=25:start_scale=1.2:end_scale=0.2:end_pts=200[a0];[a0]trim=0:7.8,setpts=PTS-STARTPTS[a];"
           "testsrc2=s=%s:r=25:d=12[b];color=c=black:s=%s:r=25:d=2[k1];gradients=s=%s:r=25:d=7:speed=0.06:c0=orange:c1=navy:c2=white:n=3:seed=7[c];"
           "[k0][a][b][k1][c]concat=n=5:v=1:a=0,format=yuv420p[v]") % ((size,) * 5)
    ff('-f', 'lavfi', '-i', 'sine=f=440:d=30', '-filter_complex', flt, '-map', '[v]', *(['-map', '0:a'] if sound else []), '-t', '30',
       '-c:v', 'libx264', '-preset', 'veryfast', '-crf', crf, path)
    return path


def light_of(b64):
    return float(np.asarray(Image.open(io.BytesIO(base64.b64decode(b64))).convert('L')).mean())


def ham(a, b):
    return bin(int(a, 16) ^ int(b, 16)).count('1')


# ---------- подставные сайт и yt-dlp ----------
make(os.path.join(WEB, 'post.mp4'))
make(os.path.join(WEB, 'tall.mp4'), size='720x1280')
ff('-i', os.path.join(WEB, 'post.mp4'), '-vf', 'scale=640:360', '-crf', '34', '-an', os.path.join(WEB, 'copy.mp4'))
ff('-f', 'lavfi', '-i', 'testsrc=s=1280x720:r=25:d=1', '-frames:v', '1', os.path.join(WEB, 'pic.png'))
ff('-loop', '1', '-i', os.path.join(WEB, 'pic.png'), '-t', '8', '-pix_fmt', 'yuv420p', os.path.join(WEB, 'still.mp4'))
ff('-f', 'lavfi', '-i', 'color=c=black:s=640x360:r=25:d=6', '-pix_fmt', 'yuv420p', os.path.join(WEB, 'black.mp4'))
srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(type('Q', (http.server.SimpleHTTPRequestHandler,), {'log_message': lambda *a: None}), directory=WEB))
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = 'http://127.0.0.1:%d/' % srv.server_port
app.HOST_OK['127.0.0.1'] = True
app.HOST_OK['t.me'] = True
with open(os.path.join(BIN, 'yt-dlp'), 'w') as f:   # t.me/ok/1 — видео есть; t.me/ok/2 — в посте только фото
    f.write('#!/bin/sh\nout=""; prev=""; for a in "$@"; do [ "$prev" = "-o" ] && out="$a"; prev="$a"; done\n'
            'case "$prev" in *ok/1) cp "%s" "$(echo "$out" | sed "s/%%(ext)s/mp4/")";; *) echo "no video in post" >&2; exit 1;; esac\n' % os.path.join(WEB, 'post.mp4'))
os.chmod(os.path.join(BIN, 'yt-dlp'), 0o755)

# ---------- разбор ----------
g = live.gray(os.path.join(WEB, 'post.mp4'))
sc = live.scenes(g)
marks = [s['a'] for s in sc]
check(all(min(abs(m - x) for m in marks) <= 0.3 for x in (1.2, 9.0, 21.0, 23.0)), 'склейки найдены: %s' % marks)
check([s['dark'] for s in sc if s['a'] < 1 or 20.9 < s['a'] < 21.5] == [True, True], 'чёрные куски помечены')
check(not any(s['dark'] or s['flat'] for s in sc if 1 < s['a'] < 20.5 or s['a'] > 22.5), 'живые сцены — не чёрные')
ts = live.pick_times(sc, 30, 6)
check(len(ts) == 6 and all(not (t < 1.2 or 21 <= t < 23) for t in ts) and any(t > 23 for t in ts) and any(9 < t < 21 for t in ts), 'кадры — из каждой живой сцены: %s' % ts)

r = api.post('/live/probe', json={'episode_id': 'ep1', 'id': 'v1', 'media_url': URL + 'post.mp4?token=abc', 'post_url': 'https://t.me/ok/2'}).json()
check(r['ok'] and r['w'] == 1280 and 29 < r['dur'] <= 30.1 and len(r['frames']) == 6, 'probe: скачал, 6 кадров')
check(min(light_of(f['b64']) for f in r['frames']) > 20, 'среди кадров нет чёрных')
check(os.path.isfile(os.path.join(MEDIA, 'ep1', 'live', 'v1.mp4')), 'исходник лежит в live/')
r2 = api.post('/live/probe', json={'episode_id': 'ep1', 'id': 'v2', 'media_url': URL + 'copy.mp4'}).json()
near = sum(min(ham(a, b) for b in r['sig']) <= 10 for a in r2['sig'])
check(r2['ok'] and near >= len(r2['sig']) * 0.6, 'тот же ролик в другом сжатии — отпечатки близкие (%d из %d)' % (near, len(r2['sig'])))
other = os.path.join(WEB, 'other.mp4')
ff('-f', 'lavfi', '-i', 'life=s=640x360:mold=10:r=25:ratio=0.3:death_color=#C83232:life_color=#00ff00,trim=0:8', '-pix_fmt', 'yuv420p', other)
r3 = api.post('/live/probe', json={'episode_id': 'ep1', 'id': 'v3', 'media_url': URL + 'other.mp4'}).json()
check(r3['ok'] and sum(min(ham(a, b) for b in r['sig']) <= 10 for a in r3['sig']) <= len(r3['sig']) * 0.34, 'другой ролик — другие отпечатки')
for name, word in (('still.mp4', 'стоп-кадр'), ('black.mp4', 'чёрный')):
    x = api.post('/live/probe', json={'episode_id': 'ep1', 'id': 'bad', 'media_url': URL + name})
    check(x.status_code == 200 and x.json()['ok'] is False and word in x.json()['why'], '%s не проходит: %s' % (name, x.json()['why']))
check(not os.path.exists(os.path.join(MEDIA, 'ep1', 'live', 'bad.mp4')), 'неподходящий ролик на диске не остаётся')
x = api.post('/live/probe', json={'episode_id': 'ep1', 'id': 'v4', 'media_url': URL + 'gone.mp4?token=old', 'post_url': 'https://t.me/ok/1'}).json()
check(x['ok'] and x['w'] == 1280, 'адрес протух — взял со страницы поста')
x = api.post('/live/probe', json={'episode_id': 'ep1', 'id': 'v5', 'media_url': '', 'post_url': 'https://t.me/ok/2'}).json()
check(not x['ok'] and x['why'], 'в посте только фото — причина, не ошибка: ' + x['why'][:60])
app.HOST_OK['10.0.0.5'] = False
x = api.post('/live/probe', json={'episode_id': 'ep1', 'id': 'v6', 'media_url': 'http://10.0.0.5/a.mp4'}).json()
check(not x['ok'] and 'запрещён' in x['why'], 'внутренние адреса закрыты')

# ---------- вырезать ----------
c = api.post('/live/cut', json={'episode_id': 'ep1', 'id': 'v1', 'name': 'ins_8_live', 'a': 9.2, 'b': 20.9, 'scenes': r['scenes']}).json()
p = app.probe(c['path'])
check(c['path'].endswith('ep1/inserts/ins_8_live.mp4') and not p['audio'] and abs(c['ms'] / 1000 - (c['b'] - c['a'])) < 0.2, 'кусок вырезан, без звука: %s–%s' % (c['a'], c['b']))
check((p['width'], p['height']) == (1280, 720) and 9.0 <= c['a'] <= 9.3 and c['b'] <= 21.1, 'размер ролика как был, край у склейки — на ней')
c = api.post('/live/cut', json={'episode_id': 'ep1', 'id': 'v1', 'name': 'x', 'a': 18, 'b': 27, 'scenes': r['scenes'], 'dry': True}).json()
check('/live/x.mp4' in c['path'] and not (c['a'] < 21 and c['b'] > 23), 'через чёрное не режет: %s–%s, репетиция — в папку live' % (c['a'], c['b']))
fr = live.frame(c['path'], 0.05)
check(light_of(fr) > 20, 'первый кадр вставки не чёрный')
check(live.tidy_window([], 0, 3, 60, want=10) == (0.0, 10.0), 'короткий выбор дотянут до 10 с')
check(live.tidy_window([], 5, 55, 60, max_len=25) == (5.0, 30.0), 'не дольше 25 с')
check(live.tidy_window([], 4, 9, 9.0, want=10) == (0.0, 9.0), 'ролик короче 10 с — весь')
t = api.post('/live/probe', json={'episode_id': 'ep1', 'id': 'tall', 'media_url': URL + 'tall.mp4'}).json()
c2 = api.post('/live/cut', json={'episode_id': 'ep1', 'id': 'tall', 'name': 'ins_9_live', 'a': 9.2, 'b': 20, 'scenes': t['scenes']}).json()
check(t['h'] > t['w'] and (c2['w'], c2['h']) == (t['w'], t['h']), 'вертикальное видео остаётся вертикальным, без уменьшения: %dx%d' % (c2['w'], c2['h']))
x = api.post('/live/cut', json={'episode_id': 'ep1', 'id': 'нет', 'name': 'z', 'a': 0, 'b': 5})
check(x.status_code == 500 and 'не скачан' in x.json()['error'], 'нет исходника — понятная ошибка')

# ---------- нарезка репетиции и уборка ----------
x = api.post('/live/reel', json={'episode_id': 'ep1', 'each': 3, 'items': [{'path': c['path'], 'label': "№8 · Жмеринка: пожар · ДСНС України — 'кавычки', 100 %"}, {'path': c2['path'], 'label': '№9 · Запорожье'},
                                                                         {'path': '/etc/passwd', 'label': 'чужое'}]}).json()
check(x['n'] == 2 and 5.5 < x['s'] < 6.6 and x['url'].startswith('https://media.example/m/x/ep1/live/reel.mp4'), 'нарезка: 2 вставки, %s с; чужие файлы не берёт' % x['s'])
check(api.post('/live/чтото', json={}).status_code == 404 and 'live_video' in app.features(), 'неизвестное действие — 404; метка live_video в /health')
check(app._store_cat('live/v1.mp4') == 'inserts', '«Хранилище» считает live среди вставок')
x = api.post('/live/clean', json={'episode_id': 'ep1', 'keep_reel': True}).json()
check(x['freed_mb'] > 0 and os.listdir(os.path.join(MEDIA, 'ep1', 'live')) == ['reel.mp4'], 'после репетиции остаётся только нарезка')
x = api.post('/live/clean', json={'episode_id': 'ep1'}).json()
check(x['ok'] and not os.path.exists(os.path.join(MEDIA, 'ep1', 'live')) and os.path.isfile(os.path.join(MEDIA, 'ep1', 'inserts', 'ins_8_live.mp4')), 'уборка: исходники ушли, вставка осталась')
# ---------- чёрные поля, впечатанные в ролик (задача 78)
def vf(name, flt, src='testsrc2=s=1280x720:r=25:d=6'):
    q = os.path.join(WEB, name)
    ff('-f', 'lavfi', '-i', src, '-vf', flt, '-pix_fmt', 'yuv420p', q)
    return q


PILL = vf('pill.mp4', 'crop=405:720,pad=1280:720:(ow-iw)/2:0:black')
k = app.mlive.bars(PILL, 0, 5)
check(k and abs(k[0] - 405 / 1280) < .03 and k[1] == 1.0 and abs(k[2] - .342) < .03, 'вертикальное видео в кадре 16:9: поля по бокам найдены')
out = os.path.join(WEB, 'pill_cut.mp4')
app.mlive.cut(PILL, 0, 5, out, app.sh)
pr = app.probe(out)
check(abs(pr['width'] / pr['height'] - 405 / 720) < .04, 'вырезано без полей — снова вертикальное')
k = app.mlive.bars(vf('box.mp4', 'crop=1280:536,pad=1280:720:0:(oh-ih)/2:black'), 0, 5)
check(k and k[0] == 1.0 and abs(k[1] - 536 / 720) < .04, 'кино в рамке: поля сверху и снизу')
check(app.mlive.bars(vf('plain.mp4', 'null'), 0, 5) is None, 'обычный ролик не режем')
check(app.mlive.bars(vf('one.mp4', 'crop=900:720,pad=1280:720:0:0:black'), 0, 5) is None, 'поле только с одной стороны — это не рамка')
night = vf('night.mp4', "drawbox=x=0:y=0:w=iw:h=ih:color=black:t=fill,drawbox=x=560:y=300:w=160:h=120:color=white:t=fill:enable='gt(t,2)',gblur=sigma=30")
check(app.mlive.bars(night, 0, 5) is None, 'ночь и вспышка в середине — не поля')

print('\nЖивое видео на сервере монтажа: %d проверок, все прошли' % N[0])
