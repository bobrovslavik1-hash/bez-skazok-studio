"""Короткий быстрее, а ролик тот же (28.12, задача 96): кадры ведущего — прямо из лёгкой копии, лишние кадры записи 60 к/с не распаковываются, копия делается
во время скачивания, «Перелёт» нарисован до записи. Запуск: python3 worker/tests/fast_short_test.py"""
import http.server
import os
import re
import subprocess
import sys
import tempfile
import threading

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..'), os.path.join(HERE, '..', 'scenes'), HERE]
os.environ.setdefault('MEDIA_DIR', tempfile.mkdtemp(prefix='fast_'))
os.environ.setdefault('STATE_DIR', tempfile.mkdtemp(prefix='fast_s_'))
import app  # noqa: E402
import talker  # noqa: E402
import vertical as V  # noqa: E402
from talker import ff, talk  # noqa: E402

D = tempfile.mkdtemp(prefix='fast_t_')
J = lambda n: os.path.join(D, n)  # noqa: E731
fails = 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)[:900]) if (extra != '' and not cond) else ''), flush=True)
    fails += 0 if cond else 1


def gray(path, w=108, h=192):
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-map', '0:v:0', '-vf', f'scale={w}:{h},format=gray', '-fps_mode', 'passthrough', '-f', 'rawvideo', '-'], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w).astype(np.float32)


def psnr(a, b):
    n = min(len(a), len(b))
    return np.array([10 * np.log10(255 ** 2 / max(1e-3, ((x - y) ** 2).mean())) for x, y in zip(a[:n], b[:n])])


# ---------- 1. какие кадры копии стоят в склейке ----------
rng = np.random.default_rng(3)
keep, t = [], .213
for _ in range(40):
    b = t + rng.uniform(.4, 4.0)
    keep.append([round(t, 3), round(b, 3)])
    t = b + (0 if rng.random() < .2 else rng.uniform(.05, .9))
want = [k for a, b in keep for k in range(V.frames(a), V.frames(b))]
hm = V.host_map(keep)
got = [f + i for _at, f, n in hm for i in range(n)]
check(got == want and [at for at, _f, _n in hm] == list(np.cumsum([0] + [n for _a, _f, n in hm])[:-1]), 'карта склейки: те же кадры, что оставлял отбор', (len(got), len(want)))
ok = True
for _ in range(300):
    f0 = int(rng.integers(0, len(want) + 20))
    n = int(rng.integers(1, 200))
    p = V.host_pieces(hm, f0, n)
    ok = ok and [f + i for f, k in p for i in range(k)] == want[f0:f0 + n]
check(ok, 'любой план берёт из копии ровно свои кадры, в конце записи — сколько есть')

# ---------- 2. 60 кадров/с: лишние кадры пропускаем, только если правда лишние ----------
talker.start(D, 16)
talk(J('p60.mp4'), 540, 960, fps=60)
wav = os.path.join(D, 'v.wav')
ff('-i', J('p60.mp4'), '-i', wav, '-map', '0:v', '-map', '1:a', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-x264-params', 'bframes=1:b-adapt=0:b-pyramid=none:scenecut=0:weightp=0', '-c:a', 'aac', '-shortest', J('b60.mov'))
ff('-i', J('p60.mp4'), '-i', wav, '-map', '0:v', '-map', '1:a', '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '20', '-c:a', 'aac', '-shortest', J('p60a.mov'))
i60 = V.probe(J('b60.mov'))
sk = V.spare_frames(['-i', J('b60.mov')], i60['fps'], i60['duration'])
check(sk == ['-skip_frame', 'noref'], 'каждый второй кадр никому не нужен — не распаковываем', sk)
check(V.spare_frames(['-i', J('p60a.mov')], 60.0, i60['duration']) == [] and V.spare_frames(['-i', J('b60.mov')], 30.0, i60['duration']) == [], 'опорные все (или запись 30 к/с) — распаковываем всё')
os.makedirs(J('a'), exist_ok=True)
prep = V.prepare(J('b60.mov'), J('a'))
ff(*V.proxy_cmd(['-i', J('b60.mov')], i60, V.audio_map(J('b60.mov')), J('full.mp4'))[4:])
A, B = gray(prep['proxy']), gray(J('full.mp4'))
q = psnr(A, B)
check(prep['skip'] and len(A) == len(B) and np.median(q) > 38 and q.min() > 28, 'копия без лишних кадров — той же длины и та же картинка', (len(A), len(B), round(float(np.median(q)), 1), round(float(q.min()), 1)))

# ---------- 2а. рваная частота: телефон в темноте теряет кадры, звук или картинка начинаются не с нуля ----------
import lips as L  # noqa: E402
ff('-i', J('p60.mp4'), '-i', wav, '-map', '0:v', '-map', '1:a', '-vf', "select='gt(random(1),0.4)'", '-fps_mode', 'vfr', '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '20', '-c:a', 'aac', '-shortest', J('vfr.mov'))
ff('-ss', '1.3', '-itsoffset', '1.3', '-i', J('p60.mp4'), '-i', wav, '-map', '0:v', '-map', '1:a', '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '20', '-c:a', 'aac', '-shortest', J('lpic.mov'))
ff('-i', J('p60.mp4'), '-ss', '1.1', '-itsoffset', '1.1', '-i', wav, '-map', '0:v', '-map', '1:a', '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '20', '-c:a', 'aac', '-shortest', J('lsnd.mov'))
for f, what in (('vfr.mov', 'кадры с пропусками'), ('lpic.mov', 'картинка началась на 1,3 с позже звука'), ('lsnd.mov', 'звук начался на 1,1 с позже картинки')):
    os.makedirs(J(f[:-4]), exist_ok=True)
    pr = V.prepare(J(f), J(f[:-4]))
    r = L.copy_lag(pr['proxy'], J(f), (L.small(V.PROXY_W, V.PROXY_H), L.small(540, 960)), pr['source']['duration'], n=5)
    check(r['ok'] >= 3 and r['lag'] == 0, 'копия записи «%s»: губы на месте' % what, r)

# ---------- 3. кадры ведущего прямо из копии: ролик тот же ----------
keep = [[.4, 5.6], [6.1, 10.3], [10.9, 15.1]]
plan = {'segments': [{'t0': 0, 't1': 3.4, 'layout': 'host'}, {'t0': 3.4, 't1': 7.0, 'layout': 'close'}, {'t0': 7.0, 't1': 10.5, 'layout': 'host', 'trans': 'fade'}, {'t0': 10.5, 't1': 13.6, 'layout': 'close'}],
        'words': [[.2, .8, 'Слово'], [4.0, 4.6, 'другое'], [9.0, 9.5, 'третье']], 'keep': keep, 'prepared': prep, 'host': prep['proxy'], 'flags': {}, 'preset': {'intro': {'style': 'none'}, 'rules': {'min_total_s': 5}}}
F = []
for direct in (True, False):
    V.DIRECT = direct
    r = V.render(plan, J('w%d' % direct), J('o%d.mp4' % direct))
    F.append(gray(r['out']))
    check(abs(r['duration'] - 13.6) < .06 and os.path.isfile(os.path.join(J('w%d' % direct), 'host_cut.%s' % ('wav' if direct else 'mkv'))), 'ролик собран: %s' % ('кадры из копии, склеен только звук' if direct else 'как раньше, через склейку'), r['duration'])
V.DIRECT = True
q = psnr(*F)
check(len(F[0]) == len(F[1]) and np.median(q) > 36 and q.min() > 27, 'оба ролика — кадр в кадр', (len(F[0]), len(F[1]), round(float(np.median(q)), 1), round(float(q.min()), 1)))


# ---------- 4. копия во время скачивания ----------
class H(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    broken = False

    def log_message(self, *a):
        pass

    def do_HEAD(self):
        self.do_GET(True)

    def do_GET(self, head=False):
        n = os.path.getsize(J('b60.mov'))
        r = re.match(r'bytes=(\d+)-(\d*)', self.headers.get('Range') or '')
        ua = self.headers.get('User-Agent') or ''
        if self.headers.get('Authorization') != 'Bearer tok' or (H.broken and 'Lavf' in ua):
            self.send_response(403)
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        a = int(r.group(1)) if r else 0
        b = int(r.group(2)) if r and r.group(2) else n - 1
        self.send_response(206 if r else 200)
        self.send_header('Accept-Ranges', 'bytes')
        if r:
            self.send_header('Content-Range', 'bytes %d-%d/%d' % (a, b, n))
        self.send_header('Content-Length', str(b - a + 1))
        self.end_headers()
        if not head:
            with open(J('b60.mov'), 'rb') as f:
                f.seek(a)
                try:
                    self.wfile.write(f.read(b - a + 1))
                except (BrokenPipeError, ConnectionResetError):
                    pass


srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
url = 'http://127.0.0.1:%d/x.mov' % srv.server_port
made = app.vertical_stream('st-1', url, 'tok')
raw = os.path.join(app.epdir('st-1'), 'v_raw.mp4')
check(made and os.path.getsize(raw) == os.path.getsize(J('b60.mov')), 'запись скачана байт в байт, копия готова вместе с ней', made)
r = V.prepare(raw, app.epdir('st-1', 'v'), '', made)
C = gray(r['proxy'])
check(r.get('copy') == 'во время скачивания' and len(C) == len(A) and np.median(psnr(C, A)) > 38, 'копия по ссылке — та же, что из файла', (r.get('copy'), len(C), len(A)))
H.broken = True
made = app.vertical_stream('st-2', url, 'tok')
check(made is None and os.path.getsize(os.path.join(app.epdir('st-2'), 'v_raw.mp4')) == os.path.getsize(J('b60.mov')), 'по ссылке не читается — запись всё равно скачана, копию сделает prepare', made)

# ---------- 5. «Перелёт» заранее ----------
import hop  # noqa: E402
drawn = []


def clip(j, cache, note=0):
    k = j.key()
    p = os.path.join(cache, k + '.mov')
    if not os.path.isfile(p):
        drawn.append(k)
        open(p, 'w').close()
    return p, p


real, hop.clip = hop.clip, clip
SC = {'title': 'Новости', 'chapters': [{'title': 'Удар по Киеву', 'anchor': 'Ночью Россия снова'}, {'title': 'Бронь 100%', 'anchor': 'Минэкономики предлагает'}, {'title': 'Кредиты', 'anchor': 'Банки подняли ставки'}],
      'segments': [{'heading': 'Удар по Киеву', 'text': 'Ночью Россия снова ударила по Киеву, пострадали люди.'}, {'heading': 'Бронь', 'text': 'Минэкономики предлагает новые правила брони.'},
                   {'heading': 'Кредиты', 'text': 'Банки подняли ставки по кредитам.'}], 'inserts': [],
      'v': {'stories': [{'n': 1, 'heading': 'Удар по Киеву'}, {'n': 2, 'heading': 'Бронь 100%'}, {'n': 3, 'heading': 'Кредиты'}]}}
try:
    n = hop.ahead(SC, 'Без сказок', 'news-20261228-1', D, True)
    was = len(drawn)
    S = [{'t0': 4.2 + 31.7 * i, 'title': s['heading'], 'si': s['n']} for i, s in enumerate(SC['v']['stories'])]
    for s, g in zip(S, hop.short_places(SC, S)):
        s['geo'] = g
    m = len(hop.short_clips(S, D))
    check(n == m and was and len(drawn) == was, 'короткий: всё нарисовано до записи, монтаж берёт готовое', (n, m, was, len(drawn)))
    # длинный: выпуск с обещания («…Начинаем с Киева») — переход есть и у первой темы, готов и он
    LG = dict(SC, cold_open_end='Начинаем с Киева.', chapters=[dict(c, heading=c['title']) for c in SC['chapters']])
    n, was = hop.ahead(LG, 'Без сказок', 'news-20261228-1', D), len(drawn)
    ins, words, t = [], [[int(i * 400), int(i * 400) + 300, w] for i, w in enumerate('Сегодня много новостей, обо всём по порядку. Начинаем с Киева.'.split())], 7.3
    for g in LG['segments']:
        ins.append({'kind': 'stinger', 'gap': True, 'at_ms': int(t * 1000)})
        for w in g['text'].split():
            words.append([int((t + 1.9) * 1000), int((t + 2.2) * 1000), w])
            t += .43
        t += 21.0
    r = hop.long_clips({'inserts': ins, 'words': words}, LG, 'Без сказок', 'news-20261228-1', D)
    check(len(r['hops']) == 3 and n == 4 and len(drawn) == was, 'длинный: переходы и заставка готовы до записи, у первой темы — тоже', (n, len(r['hops']), was, len(drawn), [h['title'] for h in r['hops']]))
finally:
    hop.clip = real
print('ИТОГ: ' + ('всё хорошо' if not fails else 'ошибок %d' % fails))
sys.exit(1 if fails else 0)
