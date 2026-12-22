"""Шаги выпуска (22.12, Главный план 10.2, задача 70): сбой повторяет один шаг, готовое не делается дважды.
1) worker/steps.py: отпечаток входа, готовый шаг берётся только с тем же входом и целыми файлами, счёт попыток;
2) задача шага: временный сбой — повтор сам, постоянный («нет видео или звука») — сразу ошибка; два одинаковых запроса — одна задача;
3) скачивание: связь рвётся дважды — докачивает с места обрыва, файл байт в байт; Диск не отдаёт с середины — заново; 403 — ошибка сразу;
4) настоящий сервер (uvicorn): сборка идёт, сервер убит (kill -9) — после запуска продолжает под тем же номером задачи с готовыми
   кусками; тот же /render ещё раз — готово сразу; вставка поменялась — собирает заново; звук и слова после сбоя — готовые.
Запуск: python3 worker/tests/steps_test.py (нужны ffmpeg, Pillow, numpy, fastapi, uvicorn)."""
import http.server
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
TMP = tempfile.mkdtemp()
os.environ.update(MEDIA_DIR=os.path.join(TMP, 'media'), STATE_DIR=os.path.join(TMP, 'state'), WORKER_KEY='k', LOCAL_ASR='0')
import app  # noqa: E402
import steps  # noqa: E402
import chunk_cuts_test as cc  # noqa: E402  — план и вставки для настоящей сборки

bad = 0


def check(cond, msg, extra=''):
    global bad
    print(('ок  ' if cond else 'ОШИБКА ') + msg + ('' if cond or extra == '' else ' — %s' % (extra,)), flush=True)
    bad += 0 if cond else 1


# ---------- 1) отметки шагов ----------
def t_marks():
    d = tempfile.mkdtemp()
    f = os.path.join(d, 'a.bin')
    open(f, 'wb').write(b'123')
    a = steps.fp('x', {'b': 1, 'a': [1, 2]})
    check(a == steps.fp('x', {'a': [1, 2], 'b': 1}) and a != steps.fp('x', {'a': [2, 1], 'b': 1}), 'отпечаток входа: порядок ключей не важен, данные важны')
    steps.begin(d, 'render', a)
    check(steps.ready(d, 'render', a) is None, 'шаг идёт — не готов')
    steps.fail(d, 'render', 'сигнал 9')
    steps.begin(d, 'render', a)
    steps.done(d, 'render', {'n': 5}, [f, os.path.join(d, 'нет.mp4')])
    b = steps.brief(d)['render']
    check(b['st'] == 'done' and b['try'] == 2 and b['fails'] == 1 and b['last_err'] == 'сигнал 9' and b['files'] == ['a.bin'], 'сводка: вторая попытка, один сбой', b)
    check(steps.ready(d, 'render', a) == {'n': 5} and steps.ready(d, 'render', 'другой') is None, 'готов с тем же входом, с другим — нет')
    open(f, 'ab').write(b'4')
    check(steps.ready(d, 'render', a) is None, 'файл итога поменялся — не готов')
    steps.begin(d, 'render', 'другой')
    check(steps.brief(d)['render']['try'] == 1, 'другой вход — счёт попыток заново')
    open(os.path.join(d, steps.FILE), 'w').write('{битый')
    check(steps.read(d) == {} and steps.brief(d) == {}, 'битый steps.json — как будто шагов не было')
    check(all(steps.permanent(x) for x in ('в файле нет видео или звука', '404 Client Error: Not Found for url', 'HttpError 403 insufficientFilePermissions'))
          and not any(steps.permanent(x) for x in ('Read timed out', 'ffmpeg убит сигналом 9', '503 Server Error', 'Connection reset by peer', 'кадр 4040')), 'что повторять бесполезно')


# ---------- 2) задача шага ----------
def wait(jid, limit=60):
    t = time.time()
    while time.time() - t < limit and app.JOBS[jid]['status'] in ('queued', 'running'):
        time.sleep(0.05)
    return app.JOBS[jid]


def t_jobs():
    log, gate = [], threading.Event()
    keep = dict(app.STEP_FN), dict(steps.PAUSES)
    steps.PAUSES['fetch'] = (0.2, 0.2)

    def fn(ep, a, j):
        log.append(a['id'])
        gate.wait(10)
        if a['id'] == 'битый':
            raise RuntimeError('в файле нет видео или звука')
        if log.count(a['id']) <= a.get('fail', 0):
            raise RuntimeError('Read timed out')
        f = os.path.join(app.epdir(ep), 'raw.mp4')
        open(f, 'wb').write(b'x' * 10)
        return {'path': f}, [f]
    app.STEP_FN['fetch'] = fn
    a = app.submit_step('fetch', 'ep-1', {'id': 'A', 'fail': 2}, 'fpA')
    b = app.submit_step('fetch', 'ep-1', {'id': 'A', 'fail': 2}, 'fpA')
    check(a['job_id'] == b['job_id'] and b.get('same'), 'та же работа уже идёт — вторую не ставим')
    gate.set()
    j = wait(a['job_id'])
    check(j['status'] == 'done' and log == ['A', 'A', 'A'], 'два временных сбоя — третья попытка сама, задача та же', (j['status'], log))
    check(any('повторяю только этот шаг, попытка 3 из 3' in x for x in j['progress']['warn']), 'в «Ходе выпуска» видно, что повторяется шаг', j['progress'])
    check(steps.brief(app.epdir('ep-1'))['fetch']['fails'] == 2, 'сбои записаны в шагах')
    c = app.submit_step('fetch', 'ep-1', {'id': 'A'}, 'fpA')
    check(c['ready'] and app.JOBS[c['job_id']]['status'] == 'done' and app.JOBS[c['job_id']]['result']['step_reused'] and len(log) == 3, 'готовый шаг второй раз не делаем')
    x = wait(app.submit_step('fetch', 'ep-2', {'id': 'битый'}, 'fpB')['job_id'])
    check(x['status'] == 'error' and log.count('битый') == 1, 'в файле нет звука — повторять бесполезно, сразу ошибка', x)
    y = wait(app.submit_step('fetch', 'ep-3', {'id': 'C', 'fail': 9}, 'fpC')['job_id'])
    check(y['status'] == 'error' and log.count('C') == 3 and 'timed out' in y['error'], 'три раза не вышло — ошибка, дальше решает К5', y)
    # перезапуск: шаг, который шёл, продолжается; дошёл до предела или вход не сохранён — ошибка
    log.clear()
    app.JOBS.update(r1={'status': 'running', 'created': 1, 'ep': 'ep-4', 'kind': 'fetch', 'args': {'id': 'D'}, 'fp': 'fpD', 'starts': 1, 'progress': None},
                    r2={'status': 'queued', 'created': 2, 'ep': 'ep-5', 'kind': 'fetch', 'args': {'id': 'E'}, 'fp': 'fpE', 'starts': 3, 'progress': None},
                    r3={'status': 'running', 'created': 3, 'ep': 'ep-6', 'kind': 'vauto', 'progress': None})
    app.epdir('ep-4'), app.epdir('ep-5')
    app.resume_jobs()
    check(wait('r1')['status'] == 'done' and log == ['D'] and app.JOBS['r1']['starts'] == 2, 'после перезапуска шаг продолжен под тем же номером')
    check(app.JOBS['r2']['status'] == 'error' and 'памяти' in app.JOBS['r2']['error'] and app.JOBS['r3']['status'] == 'error', 'предел перезапусков и задачи без сохранённого входа — ошибка, как раньше')
    app.STEP_FN.clear()
    app.STEP_FN.update(keep[0])
    steps.PAUSES.update(keep[1])


# ---------- 3) скачивание с обрывами ----------
DATA = os.urandom(9 << 20)


class Drive(http.server.BaseHTTPRequestHandler):
    """Отдаёт DATA; /drop — первые два раза рвёт связь на середине; /norange — не умеет с середины; /deny — 403."""
    hits = []

    def do_GET(self):
        rng = self.headers.get('Range')
        Drive.hits.append((self.path, rng))
        if self.path == '/deny':
            self.send_response(403)
            self.end_headers()
            return
        a = int(re.match(r'bytes=(\d+)-', rng).group(1)) if (rng and self.path != '/norange') else 0
        if a >= len(DATA):
            self.send_response(416)
            self.end_headers()
            return
        self.send_response(206 if a else 200)
        self.send_header('Content-Length', str(len(DATA) - a))
        self.end_headers()
        n = sum(1 for p, _ in Drive.hits if p == self.path)
        end = min(len(DATA), a + (4 << 20) + 12345) if n <= (2 if self.path == '/drop' else 1 if self.path == '/norange' else 0) else len(DATA)
        self.wfile.write(DATA[a:end])

    def log_message(self, *a):
        pass


def t_download():
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Drive)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url, pause = 'http://127.0.0.1:%d' % srv.server_port, app.DL_PAUSE
    app.DL_PAUSE = (0.05,)
    dst = os.path.join(TMP, 'dl.mp4')
    app.drive_download(url + '/drop', 't', dst)
    h = [r for p, r in Drive.hits if p == '/drop']
    check(open(dst, 'rb').read() == DATA and len(h) == 3 and h[0] is None and h[1] and h[2], 'связь рвалась дважды — файл целый, докачан с места обрыва', h)
    check(not os.path.exists(dst + '.part') and not os.path.exists(dst + '.part.id'), 'временных файлов не осталось')
    app.drive_download(url + '/norange', 't', dst)
    check(open(dst, 'rb').read() == DATA, 'Диск не отдаёт с середины — скачан заново, файл целый')
    # обрывок остался после падения сервера: того же файла — докачиваем, другого — нет
    for name, mark, first in (('того же файла', url + '/ok', 'bytes=%d-' % (5 << 20)), ('другого файла', url + '/other', None)):
        Drive.hits.clear()
        open(dst + '.part', 'wb').write(DATA[:5 << 20])
        open(dst + '.part.id', 'w').write(mark)
        app.drive_download(url + '/ok', 't', dst)
        check(open(dst, 'rb').read() == DATA and Drive.hits[0][1] == first, 'обрывок %s: %s' % (name, 'докачан' if first else 'скачано заново'), Drive.hits)
    Drive.hits.clear()
    try:
        app.drive_download(url + '/deny', 't', dst)
        check(False, '403 — должна быть ошибка')
    except Exception as e:  # noqa
        check(steps.permanent(e) and len(Drive.hits) == 1, '403 — ошибка сразу, без повторов', (e, Drive.hits))
    app.DL_PAUSE = pause
    srv.shutdown()


# ---------- 4) настоящий сервер: убит посреди сборки ----------
class Server:
    def __init__(self, media, state):
        s = socket.socket()
        s.bind(('127.0.0.1', 0))
        self.port = s.getsockname()[1]
        s.close()
        tmp = os.path.join(TMP, 'srv_tmp')   # своя /tmp: убитый сервер оставляет там мелочь (*.ffprog) — другим тестам она мешает
        os.makedirs(tmp, exist_ok=True)
        self.env = dict(os.environ, MEDIA_DIR=media, STATE_DIR=state, WORKER_KEY='k', LOCAL_ASR='0', PYTHONUNBUFFERED='1', TMPDIR=tmp)
        self.log = open(os.path.join(TMP, 'server.log'), 'ab')
        self.p = None

    def start(self):
        self.p = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app:app', '--host', '127.0.0.1', '--port', str(self.port), '--log-level', 'warning'],
                                  cwd=os.path.dirname(HERE), env=self.env, stdout=self.log, stderr=subprocess.STDOUT, start_new_session=True)
        for _ in range(300):
            try:
                return self.get('/health')
            except Exception:  # noqa
                time.sleep(0.1)
        raise SystemExit('сервер не поднялся: ' + open(os.path.join(TMP, 'server.log')).read()[-2000:])

    def kill(self):   # как нехватка памяти или перезагрузка: сразу, вместе с ffmpeg
        os.killpg(self.p.pid, signal.SIGKILL)
        self.p.wait()

    def get(self, path, body=None):
        r = urllib.request.Request('http://127.0.0.1:%d%s' % (self.port, path), data=json.dumps(body).encode() if body is not None else None,
                                   headers={'x-worker-key': 'k', 'content-type': 'application/json'})
        with urllib.request.urlopen(r, timeout=300) as f:
            return json.load(f)

    def wait(self, jid, limit=400):
        t = time.time()
        while time.time() - t < limit:
            j = self.get('/jobs/' + jid)
            if j['status'] in ('done', 'error'):
                return j
            time.sleep(0.3)
        raise SystemExit('задача не закончилась: %s' % self.get('/jobs/' + jid))


def t_server():
    media, state, d = os.path.join(TMP, 'm2'), os.path.join(TMP, 's2'), tempfile.mkdtemp()
    ep = 'steps-real'
    os.makedirs(os.path.join(media, ep))
    for c in ('red', 'blue', 'green', 'yellow'):
        cc.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=%s:size=640x480' % c, '-frames:v', '1', os.path.join(d, c + '.png')])
    cc.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'mandelbrot=size=1280x720:rate=30', '-t', '4', '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', os.path.join(d, 'clip.mp4')])
    cc.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=1280x720:rate=30:duration=%d' % cc.RAW_S, '-f', 'lavfi', '-i', 'sine=frequency=330:duration=%d' % cc.RAW_S,
            '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', os.path.join(media, ep, 'raw.mp4')])
    keep = [(0, 8300), (8900, 19200), (19500, 33100), (33600, 47000), (47400, 61200), (61900, 75000), (75600, 88800), (89100, 104300), (104800, 120000)]
    edl = cc.plan(keep, 61900, d)
    sv = Server(media, state)
    try:
        check('steps' in sv.start()['features'], 'сервер поднялся, шаги включены')
        a1 = sv.get('/audio', {'episode_id': ep, 'asr_reuse': True, 'local_asr': True})
        t = time.time()
        a2 = sv.get('/audio', {'episode_id': ep, 'asr_reuse': True, 'local_asr': True})
        check(a1['url'] == a2['url'] and a1.get('silences') == a2.get('silences') and 'asr_reuse' not in a2 and time.time() - t < 1.0, 'звук второй раз — готовый')
        tr = {'id': 'aai-1', 'status': 'completed', 'language_code': 'ru', 'audio_duration': 120, 'text': 'раз два.', 'words': [{'text': 'раз', 'start': 0, 'end': 300, 'confidence': 1}, {'text': 'два.', 'start': 400, 'end': 700, 'confidence': 1}]}
        sv.get('/asr_local', {'episode_id': ep, 'transcript': tr, 'wait_s': 1})
        r1 = sv.get('/audio', {'episode_id': ep, 'resume': True, 'local_asr': True}).get('asr_reuse') or {}
        check([w['text'] for w in r1.get('words') or []] == ['раз', 'два.'] and r1.get('text') == 'раз два.' and r1.get('local_asr'), 'после сбоя слова берутся свои — расшифровка не оплачивается второй раз', r1)
        check('asr_reuse' not in sv.get('/audio', {'episode_id': ep, 'asr_reuse': True}), 'без «продолжить» свои слова не подставляются')
        jid = sv.get('/render', {'episode_id': ep, 'edl': dict(edl, asr=tr)})['job_id']
        check(sv.get('/render', {'episode_id': ep, 'edl': edl})['job_id'] == jid, 'повторный запрос на ту же сборку — та же задача')
        t = time.time()
        while time.time() - t < 200:   # ждём третий кусок — и убиваем
            c = (sv.get('/jobs/' + jid).get('progress') or {}).get('chunk')
            if c and c[0] >= 3:
                break
            time.sleep(0.05)
        sv.kill()
        ready = len([f for f in os.listdir(os.path.join(media, ep, 'out', 'chunks')) if re.fullmatch(r'k_[0-9a-f]+\.mp4', f)])
        check(ready >= 2, 'сервер убит посреди сборки, готовых кусков на диске: %d' % ready)
        sv.start()
        j = sv.wait(jid)
        ch = (j.get('result') or {}).get('chunks') or {}
        check(j['status'] == 'done' and j['starts'] == 2 and ch.get('reused', 0) >= ready, 'после запуска та же задача доделана, готовые куски взяты: %s из %s' % (ch.get('reused'), ch.get('chunks')), j)
        check(any('перезапускался' in x for x in (j.get('progress') or {}).get('warn') or []), 'в «Ходе выпуска» — пометка о перезапуске')
        final = os.path.join(media, ep, 'out', 'final.mp4')
        dur, want = app.probe(final)['duration'], sum(b - a for a, b in keep) / 1000 + 1.7
        check(abs(dur - want) < 0.3, 'ролик целый: %.1f с (ждём %.1f)' % (dur, want))
        st = sv.get('/steps?episode_id=' + ep)['steps'][ep]
        check(st['render']['st'] == 'done' and st['render']['try'] == 2 and st['audio']['reused'] >= 1 and st['asr']['st'] == 'done', 'шаги: сборка — со второй попытки, звук взят готовым', st)
        m, t = os.path.getmtime(final), time.time()
        r = sv.get('/render', {'episode_id': ep, 'edl': edl})
        j2 = sv.get('/jobs/' + r['job_id'])
        check(r.get('ready') and j2['status'] == 'done' and j2['result']['final_url'] == j['result']['final_url'] and os.path.getmtime(final) == m and time.time() - t < 2, 'та же сборка ещё раз — готово сразу')
        shutil.copyfile(os.path.join(d, 'blue.png'), os.path.join(d, 'red.png'))   # вставку переделали: путь тот же, картинка другая
        os.utime(os.path.join(d, 'red.png'), (1, 1))
        r = sv.get('/render', {'episode_id': ep, 'edl': edl})
        j3 = sv.wait(r['job_id'])
        check(not r.get('ready') and j3['status'] == 'done' and 0 < len(j3['result']['chunks']['redo']) < j3['result']['chunks']['chunks'], 'вставку переделали — собран заново только её кусок', j3['result'].get('chunks'))
        fr = sv.get('/frames', {'episode_id': ep, 'items': [{'marker': '1', 't_ms': 15000}], 'width': 320})
        check(len(fr['frames']) == 1 and sv.get('/progress?episode_id=' + ep)['steps'][ep]['frames']['st'] == 'done', 'кадры для проверки — тоже шаг')
    finally:
        if sv.p and sv.p.poll() is None:
            sv.kill()


if __name__ == '__main__':
    t_marks()
    t_jobs()
    t_download()
    t_server()
    shutil.rmtree(TMP, ignore_errors=True)
    print('ИТОГ:', 'всё прошло' if not bad else 'ошибок %d' % bad)
    sys.exit(1 if bad else 0)
