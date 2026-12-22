"""Репетиция К5 целиком (22.12, задача 70): свой n8n, свой сервер монтажа, своя база — и подставные Диск, AssemblyAI, Claude, Telegram.
Живой К5 и обработчик сбоя берутся файлами (n8n_workflow full), правки из n8n/К5_правки_*.json вносит сама Студия (n8nedit.edit_many) —
так же, как потом на сервере. Дальше ломаем монтаж в разных местах и смотрим: повторяется один шаг, номер выпуска тот же.

Не в CI: нужны n8n (npm i n8n@2.49.5 --ignore-scripts), Node 24 (npm i node-linux-x64@24) и Postgres. Рабочий сервер не трогает — всё на 127.0.0.1.
    python3 n8n/tests/k5_resume_e2e.py --n8n ПАПКА_С_node_modules --k5 k5.json --err k5err.json --edits n8n/К5_правки_22.12.json [--only имя,имя]
Чужой код и ответы здесь не нужны: запись — тестовая картинка с тоном, слова — выдуманные."""
import argparse
import http.server
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse

import httpx

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
ap = argparse.ArgumentParser()
for a in ('n8n', 'k5', 'err', 'edits'):
    ap.add_argument('--' + a, required=True)
ap.add_argument('--only', default='')
ap.add_argument('--node', default='node', help='node нужной версии (n8n 2.49.5 — от 24)')
ap.add_argument('--keep', action='store_true', help='не удалять папку с журналами')
A = ap.parse_args()
TMP = tempfile.mkdtemp(prefix='k5e2e_')
PG = dict(host=os.environ.get('PGHOST', '/tmp'), port=os.environ.get('PGPORT', '54329'), user=os.environ.get('PGUSER', 'postgres'))
N8N_PORT, W_PORT, M_PORT = 5679, 8089, 9009
MOCK = 'http://127.0.0.1:%d' % M_PORT
ONLY = [x for x in A.only.split(',') if x]
bad = 0


def check(cond, msg, extra=''):
    global bad
    print(('  ок  ' if cond else '  ОШИБКА ') + msg + ('' if cond or extra == '' else ' — %s' % (extra,)), flush=True)
    bad += 0 if cond else 1


# ---------- запись, сценарий и слова ----------
SCRIPT = [('Привет, друзья. Это короткий выпуск для проверки монтажа, его никто не увидит. Сегодня говорим о трёх вещах подряд.', None),
          ('Первая новость простая и спокойная. [1] Город построил новый мост через широкую реку, и по нему уже поехали первые автобусы. Строили его ровно три года.', 1),
          ('Вторая новость про погоду на завтра. [2] Синоптики обещают снег в горах и сильный ветер на перевалах, поэтому берите тёплые вещи. Дороги обещают чистить с самого утра.', 2),
          ('И последнее на сегодня. [3] Библиотека открыла вечерний зал для студентов, там тихо и работает кофейня. Спасибо, что были с нами, до завтра.', 3)]


def make_words():
    w, t = [], 600
    for i, (txt, _) in enumerate(SCRIPT):
        for s in re.split(r'(?<=[.!?])\s+', re.sub(r'\s*\[\d+\]', '', txt)):
            for x in s.split():
                d = 180 + 38 * len(x)
                w.append({'text': x, 'start': t, 'end': t + d, 'confidence': 0.98})
                t += d + 60
            t += 420
        t += 500
    return w, t + 1500


WORDS, RAW_MS = make_words()


# ---------- подставные сервисы ----------
class S:   # что происходит снаружи
    drive, tg, hits, aai_fail, aai_wait, got = {}, [], [], 0, 1, {}


class Mock(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def out(self, code, body=b'', ctype='application/json', extra=None):
        if not isinstance(body, (bytes, bytearray)):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        for k, v in dict({'Content-Type': ctype, 'Content-Length': str(len(body))}, **(extra or {})).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_any(self):
        n = int(self.headers.get('Content-Length') or 0)
        body = self.rfile.read(n) if n else b''
        p = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(p.query)
        S.hits.append((self.command, p.path))
        if p.path == '/google/drive/v3/files':
            folder = re.search(r"'([^']+)' in parents", (q.get('q') or [''])[0])
            return self.out(200, {'files': [{'id': i, 'name': f['name'], 'size': str(os.path.getsize(f['path'])), 'mimeType': 'video/quicktime', 'createdTime': f['at']}
                                            for i, f in S.drive.items() if folder and folder.group(1) == 'folder1']})
        m = re.fullmatch(r'/google/drive/v3/files/([\w-]+)', p.path)
        if m:
            f = S.drive.get(m.group(1))
            if not f:
                return self.out(404, {'error': {'code': 404, 'message': 'File not found', 'errors': [{'reason': 'notFound'}]}})
            size = os.path.getsize(f['path'])
            if 'media' not in (q.get('alt') or []):
                return self.out(200, {'id': m.group(1), 'size': str(size), 'name': f['name'], 'mimeType': 'video/quicktime'})
            r = re.match(r'bytes=(\d+)-(\d*)', self.headers.get('Range') or '')
            a = int(r.group(1)) if r else 0
            b = int(r.group(2)) if r and r.group(2) else size - 1
            if a >= size:
                return self.out(416)
            with open(f['path'], 'rb') as fh:
                fh.seek(a)
                data = fh.read(b - a + 1)
            if 'python-requests' in str(self.headers.get('User-Agent')) and a == 0:   # ffmpeg читает ту же ссылку для лёгкой копии — не в счёт
                S.got[m.group(1)] = S.got.get(m.group(1), 0) + 1
            return self.out(206 if r else 200, data, 'video/quicktime', {'Content-Range': 'bytes %d-%d/%d' % (a, a + len(data) - 1, size)} if r else {})
        if p.path.startswith('/aai/'):
            if S.aai_fail > 0:
                S.aai_fail -= 1
                return self.out(500, {'error': 'Internal server error'})
            if self.command == 'POST':
                S.aai_wait = 1
                return self.out(200, {'id': 't-1', 'status': 'queued'})
            if self.command == 'DELETE':
                return self.out(200, {})
            if S.aai_wait > 0:
                S.aai_wait -= 1
                return self.out(200, {'id': 't-1', 'status': 'processing'})
            return self.out(200, {'id': 't-1', 'status': 'completed', 'language_code': 'ru', 'audio_duration': RAW_MS // 1000, 'text': ' '.join(w['text'] for w in WORDS), 'words': WORDS})
        if p.path.startswith('/anthropic/'):
            return self.out(200, {'content': [{'type': 'text', 'text': '{"bad":[]}'}], 'stop_reason': 'end_turn', 'usage': {'input_tokens': 1, 'output_tokens': 1}})
        if '/sendMessage' in p.path:
            d = json.loads(body or b'{}')
            S.tg.append(str(d.get('text') or ''))
            return self.out(200, {'ok': True, 'result': {'message_id': len(S.tg), 'chat': {'id': 1}, 'text': 'x'}})
        return self.out(404, {'error': 'нет такого'})

    do_GET = do_POST = do_DELETE = do_any

    def log_message(self, *a):
        pass


# ---------- процессы ----------
class Proc:
    def __init__(self, name, cmd, cwd, env, ready, limit=240):
        self.name, self.cmd, self.cwd, self.env, self.ready, self.limit, self.p = name, cmd, cwd, dict(os.environ, **env), ready, limit, None
        self.log = open(os.path.join(TMP, name + '.log'), 'ab')

    def start(self, wait=True):
        self.p = subprocess.Popen(self.cmd, cwd=self.cwd, env=self.env, stdout=self.log, stderr=subprocess.STDOUT, start_new_session=True)
        if wait:
            self.wait_ready()

    def wait_ready(self):
        t = time.time()
        while time.time() - t < self.limit:
            if self.p.poll() is not None:
                break
            try:
                if self.ready():
                    return
            except Exception:  # noqa
                pass
            time.sleep(0.5)
        raise SystemExit('%s не поднялся:\n%s' % (self.name, open(os.path.join(TMP, self.name + '.log'), errors='replace').read()[-3000:]))

    def kill(self):
        if self.p and self.p.poll() is None:
            os.killpg(self.p.pid, signal.SIGKILL)
            self.p.wait()


def sh(cmd, **k):
    r = subprocess.run(cmd, capture_output=True, text=True, **k)
    if r.returncode:
        raise SystemExit('%s\n%s%s' % (' '.join(cmd)[:300], r.stdout[-1500:], r.stderr[-1500:]))
    return r.stdout


def psql(db_, *c):
    return sh(['psql', '-h', PG['host'], '-p', PG['port'], '-U', PG['user'], '-d', db_, '-qAt', '-v', 'ON_ERROR_STOP=1'] + [x for q in c for x in ('-c', q)])


# --- база
for d in ('k5_e2e', 'k5_e2e_n8n'):
    psql('postgres', 'DROP DATABASE IF EXISTS %s WITH (FORCE)' % d, 'CREATE DATABASE %s' % d)
sh(['psql', '-h', PG['host'], '-p', PG['port'], '-U', PG['user'], '-d', 'k5_e2e', '-q', '-f', os.path.join(ROOT, 'worker', 'schema.sql')])
os.environ.update(STUDIO_DB_DSN='host=%(host)s port=%(port)s user=%(user)s dbname=k5_e2e' % PG, N8N_API_URL='http://127.0.0.1:%d/api/v1' % N8N_PORT, N8N_API_KEY='-', WORKER_URL='http://127.0.0.1:%d' % W_PORT, WORKER_KEY='k')
sys.path.insert(0, os.path.join(ROOT, 'studio'))
from app import config, db, n8n, n8nedit, steps  # noqa: E402

db.init()
db.x("DELETE FROM studio_directions")
db.x("INSERT INTO studio_directions (workspace_id, id, name, mode, enabled, drive_folder_id, sources_on, language) VALUES ('main', 'news', 'Проверка', 'sources', 'TRUE', 'folder1', 'TRUE', 'ru')")
db.init()

# --- сервер монтажа: копия с подставным Диском
WD = os.path.join(TMP, 'worker')
shutil.copytree(os.path.join(ROOT, 'worker'), WD, ignore=shutil.ignore_patterns('tests', '__pycache__'))
src = open(os.path.join(WD, 'app.py'), encoding='utf-8').read().replace('https://www.googleapis.com/drive/', MOCK + '/google/drive/')
assert src.count("def gtoken():\n") == 1
open(os.path.join(WD, 'app.py'), 'w', encoding='utf-8').write(src.replace("def gtoken():\n", "def gtoken():\n    return 'tok'\n\n\ndef _gtoken_live():\n"))
MEDIA = os.path.join(TMP, 'media')
os.makedirs(os.path.join(TMP, 'wtmp'))
worker = Proc('worker', [sys.executable, '-m', 'uvicorn', 'app:app', '--host', '127.0.0.1', '--port', str(W_PORT), '--log-level', 'warning'], WD,
              {'MEDIA_DIR': MEDIA, 'STATE_DIR': os.path.join(TMP, 'wstate'), 'WORKER_KEY': 'k', 'LOCAL_ASR': '0', 'PYTHONUNBUFFERED': '1', 'TMPDIR': os.path.join(TMP, 'wtmp')},
              lambda: httpx.get('http://127.0.0.1:%d/health' % W_PORT, headers={'X-Worker-Key': 'k'}, timeout=2).status_code == 200)

# --- n8n
N8N_ENV = {'DB_TYPE': 'postgresdb', 'DB_POSTGRESDB_HOST': PG['host'], 'DB_POSTGRESDB_PORT': PG['port'], 'DB_POSTGRESDB_USER': PG['user'], 'DB_POSTGRESDB_DATABASE': 'k5_e2e_n8n', 'DB_POSTGRESDB_PASSWORD': '',
           'N8N_ENCRYPTION_KEY': 'e2e-key', 'N8N_PORT': str(N8N_PORT), 'N8N_LISTEN_ADDRESS': '127.0.0.1', 'N8N_USER_FOLDER': os.path.join(TMP, 'n8nhome'), 'N8N_DIAGNOSTICS_ENABLED': 'false',
           'N8N_VERSION_NOTIFICATIONS_ENABLED': 'false', 'N8N_TEMPLATES_ENABLED': 'false', 'N8N_PERSONALIZATION_ENABLED': 'false', 'N8N_SECURE_COOKIE': 'false', 'GENERIC_TIMEZONE': 'Europe/Sofia',
           'N8N_RUNNERS_BROKER_PORT': '5689', 'EXECUTIONS_DATA_SAVE_ON_SUCCESS': 'all', 'N8N_LOG_LEVEL': 'info', 'NO_PROXY': '127.0.0.1,localhost', 'no_proxy': '127.0.0.1,localhost', 'N8N_ENFORCE_SETTINGS_FILE_PERMISSIONS': 'false'}
os.makedirs(N8N_ENV['N8N_USER_FOLDER'])
BIN = os.path.join(A.n8n, 'node_modules', 'n8n', 'bin', 'n8n')
nserver = Proc('n8n', [A.node, BIN, 'start'], TMP, N8N_ENV, lambda: httpx.get('http://127.0.0.1:%d/healthz/readiness' % N8N_PORT, timeout=2).status_code == 200)


def graph(path):
    g = json.load(open(path, encoding='utf-8'))
    return g.get('workflow', g)


def local(g):
    """Живой процесс → местный: адреса сервисов — подставные, ожидания короче. Остальное — как на сервере."""
    t = json.dumps(g, ensure_ascii=False)
    for a, b in (('http://worker:8080', 'http://127.0.0.1:%d' % W_PORT), ('https://api.assemblyai.com', MOCK + '/aai'), ('https://api.anthropic.com', MOCK + '/anthropic')):
        t = t.replace(a, b)
    g = json.loads(t)
    for n in g['nodes']:
        if n['type'].endswith('.wait'):
            n['parameters']['amount'] = 3
        if n['type'].endswith('.scheduleTrigger'):
            n['parameters'] = {'rule': {'interval': [{'field': 'seconds', 'secondsInterval': 10}]}}
    return {k: g[k] for k in ('id', 'name', 'nodes', 'connections', 'settings')}


def stub(i, name):
    return {'id': i, 'name': name, 'settings': {'executionOrder': 'v1'}, 'connections': {}, 'nodes': [{'id': 's1', 'name': 'Старт', 'type': 'n8n-nodes-base.executeWorkflowTrigger', 'typeVersion': 1.1,
            'position': [0, 0], 'parameters': {'inputSource': 'passthrough'}}]}


def setup_n8n():
    wf = os.path.join(TMP, 'wf')
    os.makedirs(wf)
    k5, er = local(graph(A.k5)), local(graph(A.err))
    for g in (er, stub('HP3PRZIcV21so7bH', 'К8'), stub('5x8UJwEEGoi4E19a', 'К4'), k5):
        json.dump(dict(g, active=False), open(os.path.join(wf, g['id'] + '.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    cr = os.path.join(TMP, 'cred.json')
    json.dump([{'id': 'MCI2CqUz3TyG0shK', 'name': 'pg', 'type': 'postgres', 'data': {'host': PG['host'], 'port': int(PG['port']), 'database': 'k5_e2e', 'user': PG['user'], 'password': '', 'ssl': 'disable'}},
               {'id': 'iIalyrDIP0hwQiM2', 'name': 'w', 'type': 'httpHeaderAuth', 'data': {'name': 'X-Worker-Key', 'value': 'k'}},
               {'id': 'xZlWQcnrPE01XPnx', 'name': 'a', 'type': 'httpHeaderAuth', 'data': {'name': 'Authorization', 'value': 'x'}},
               {'id': 'h8HyOj0gPyUxFIVO', 'name': 'c', 'type': 'anthropicApi', 'data': {'apiKey': 'x'}},
               {'id': 'j7YQP7bgNiiz4GXs', 'name': 't', 'type': 'telegramApi', 'data': {'accessToken': '1:x', 'baseUrl': MOCK}}], open(cr, 'w'))
    env = dict(os.environ, **N8N_ENV)
    sh([A.node, BIN, 'import:credentials', '--input=' + cr], env=env, cwd=TMP)
    sh([A.node, BIN, 'import:workflow', '--separate', '--input=' + wf], env=env, cwd=TMP)
    nserver.start()
    c = httpx.Client(base_url='http://127.0.0.1:%d' % N8N_PORT, timeout=60)
    r = c.post('/rest/owner/setup', json={'email': 'a@b.co', 'firstName': 'A', 'lastName': 'B', 'password': 'Passw0rd!e2e'})
    assert r.status_code == 200, r.text[:500]
    sc = c.get('/rest/api-keys/scopes').json().get('data')
    r = c.post('/rest/api-keys', json={'label': 'e2e', 'expiresAt': None, 'scopes': sc})
    assert r.status_code == 200, r.text[:500]
    config.N8N_API_KEY = r.json()['data']['rawApiKey']
    config.N8N_API_URL = os.environ['N8N_API_URL']


def loc_text(t):
    return t.replace('http://worker:8080', 'http://127.0.0.1:%d' % W_PORT)


def apply_edits():
    """Правки — той же рукой, что и на сервере: Студия, n8nedit.edit_many (копия, все правки одной записью, публикация)."""
    d = json.loads(loc_text(open(A.edits, encoding='utf-8').read()))
    n = 0
    for part in ('К5', 'К5 сбой'):
        r = n8nedit.edit_many(d[part]['id'], d)
        assert r.get('ok') and r['edits'] == len(d[part]['edits']), r
        n += r['edits']
    return n


# ---------- выпуск ----------
N = [0]


def new_rec(tag, script=True, audio=True):
    """Новая запись на «Диске» и сценарий к ней, как после К3 и К4."""
    N[0] += 1
    fid, sid, f = 'file%d' % N[0], 'news-script-%d' % N[0], os.path.join(TMP, 'rec%d.mov' % N[0])
    base = os.path.join(TMP, 'rec.mov')
    if not os.path.exists(base):
        sh(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=1280x720:rate=30:duration=%.1f' % (RAW_MS / 1000), '-f', 'lavfi', '-i', 'sine=frequency=220:duration=%.1f' % (RAW_MS / 1000),
            '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '30', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', '-movflags', '+faststart', base])
    if audio:
        shutil.copy(base, f)
        with open(f, 'ab') as h:   # каждая запись — другой файл
            h.write(b'\0' * (16 + N[0]))
    else:
        sh(['ffmpeg', '-y', '-v', 'error', '-i', base, '-an', '-c', 'copy', f])
    if script:
        ins = [{'marker': str(m), 'kind': 'card', 'label': 'Карточка %d' % m, 'anchor': re.sub(r'\s*\[\d+\]', '', t).split('.')[1].strip()[:40]} for t, m in SCRIPT if m]
        db.x("INSERT INTO k_episodes (id, direction_id, mode, status, script, meta) VALUES (%s, 'news', 'sources', 'inserts_ready', %s, '{}')",
             (sid, db.Jsonb({'title': tag, 'yt_title': tag, 'segments': [{'heading': 'Часть %d' % (i + 1), 'text': t} for i, (t, _) in enumerate(SCRIPT)], 'inserts': ins})))
        d = os.path.join(MEDIA, sid)
        os.makedirs(d, exist_ok=True)
        for x in ins:
            p = os.path.join(d, 'ins_%02d.png' % int(x['marker']))
            sh(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=%s:size=1280x720' % ['red', 'green', 'blue'][int(x['marker']) - 1], '-frames:v', '1', p])
            db.x("INSERT INTO k_inserts (episode_id, marker, kind, path, status, note, spec) VALUES (%s, %s, 'card', %s, 'ok', '', '{}')", (sid, x['marker'], p))
    S.tg.clear()
    S.drive[fid] = {'path': f, 'name': tag + '.mov', 'at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
    return fid


def eps(fid):
    return db.q("SELECT id, status, meta, edl IS NOT NULL AS has_edl, preview_url FROM k_episodes WHERE drive_file_id = %s ORDER BY created_at", (fid,))


def until(fn, limit, what):
    t = time.time()
    while time.time() - t < limit:
        v = fn()
        if v:
            return v
        time.sleep(0.4)
    print('  (не дождались за %d с: %s)' % (limit, what), flush=True)
    return None


def final(fid, limit=420, want=('preview_ready', 'error')):
    return until(lambda: next((e for e in eps(fid)[-1:] if e['status'] in want), None), limit, 'конец монтажа')


def job(ep, kind):
    try:
        r = httpx.get('http://127.0.0.1:%d/progress' % W_PORT, params={'episode_id': ep}, headers={'X-Worker-Key': 'k'}, timeout=5).json()
        return next((j for j in reversed(r.get('jobs') or []) if j.get('kind') == kind), None)
    except Exception:  # noqa
        return None


def wsteps(ep):
    return httpx.get('http://127.0.0.1:%d/steps' % W_PORT, params={'episode_id': ep}, headers={'X-Worker-Key': 'k'}, timeout=5).json()['steps'].get(ep) or {}


def outbox():
    r = [x['text'] for x in db.q('SELECT text FROM studio_outbox ORDER BY id')]
    db.x('DELETE FROM studio_outbox')
    return r


def rendering(fid):
    """Ждём, пока сервер начнёт собирать ролик."""
    e = until(lambda: next((x for x in eps(fid) if x['status'] == 'rendering'), None), 240, 'начало сборки')
    until(lambda: (job(e['id'], 'render') or {}).get('status') == 'running', 60, 'сборка на сервере')
    return e


def good(fid, e, n, name):
    """Один выпуск, превью пришло, запись скачана один раз."""
    all_ = eps(fid)
    check(e and e['status'] == 'preview_ready' and len(all_) == 1, '%s: превью готово, номер один и тот же' % name, [(x['id'], x['status'], (x['meta'] or {}).get('fail')) for x in all_])
    rz = ((e or {}).get('meta') or {}).get('resume') or {}
    check(int(rz.get('n') or 0) == n, 'продолжений: %d' % n, rz)
    check(S.got.get(fid) == 1, 'запись скачана с Диска один раз', S.got.get(fid))
    pv = [t for t in S.tg if '<b>' in t or 'Превью' in t or 'ревью' in t]
    check(bool(pv), 'превью ушло в Telegram', S.tg)
    return rz


# ---------- сценарии поломок ----------
def t_plain():
    fid = new_rec('Обычный')
    e = final(fid)
    good(fid, e, 0, 'без сбоев')
    st = ((e or {}).get('meta') or {}).get('stats') or {}
    check((st.get('plan_py') or {}).get('same') is True, 'план n8n и план сервера совпали', st.get('plan_py'))
    check(st.get('inserts_placed') == 3 and e['meta'].get('k5_exec'), 'вставки на месте, номер запуска записан', st.get('inserts_placed'))
    check(len([t for t in S.tg if 'Получил запись' in t]) == 1 and not outbox(), 'сообщения — как обычно', S.tg)


def t_db():
    """База не принимает план (Сохранить план) дольше, чем повторяет узел."""
    db.x("CREATE OR REPLACE FUNCTION e2e_boom() RETURNS trigger LANGUAGE plpgsql AS $f$ BEGIN RAISE EXCEPTION 'Connection terminated unexpectedly'; END $f$")
    db.x("CREATE TRIGGER e2e_boom BEFORE UPDATE ON k_episodes FOR EACH ROW WHEN (NEW.status = 'rendering') EXECUTE FUNCTION e2e_boom()")
    fid = new_rec('База')
    e = until(lambda: next((x for x in eps(fid) if (x['meta'].get('resume') or {}).get('state') == 'wait'), None), 240, 'сбой узла «Сохранить план»')
    db.x('DROP TRIGGER e2e_boom ON k_episodes')
    check(bool(e), 'сбой замечен, выпуск ждёт продолжения')
    aai = sum(1 for h in S.hits if h == ('POST', '/aai/v2/transcript'))
    e = final(fid)
    rz = good(fid, e, 1, 'база отвалилась на плане')
    check(rz.get('step') == 'Сохранить план', 'сбой — на своём шаге', rz.get('step'))
    check(sum(1 for h in S.hits if h == ('POST', '/aai/v2/transcript')) == aai, 'вторая расшифровка не заказана')
    check(len([t for t in S.tg if 'продолжаю с того же места' in t]) == 1 and len([t for t in S.tg if 'Получил запись' in t]) == 1 and not outbox(), 'одно сообщение о продолжении', S.tg)
    st = wsteps(e['id'])
    check(st['fetch']['reused'] >= 1 and st['audio']['reused'] >= 1 and st['render']['try'] == 1, 'запись и звук — готовые', {k: (v['st'], v['try'], v['reused']) for k, v in st.items()})


def t_worker_kill():
    """Сервер монтажа убит посреди сборки и поднялся через 6 секунд: К5 даже не падает."""
    fid = new_rec('Сервер')
    e = rendering(fid)
    worker.kill()
    time.sleep(6)
    worker.start()
    e = final(fid)
    good(fid, e, 0, 'сервер монтажа перезапустился')
    st = wsteps(e['id'])
    check(st['render']['try'] == 2 and st['fetch']['try'] == 1, 'повторилась только сборка', {k: (v['st'], v['try']) for k, v in st.items()})
    check(not outbox(), 'лишних сообщений нет')


def t_worker_down():
    """Сервер монтажа лежит дольше, чем К5 его ждёт."""
    fid = new_rec('Сервер надолго')
    e = rendering(fid)
    worker.kill()
    x = until(lambda: next((x for x in eps(fid) if (x['meta'].get('resume') or {}).get('state') == 'wait'), None), 120, 'К5 заметил, что сервер лежит')
    check(bool(x) and x['meta']['resume']['step'] == 'Статус: монтаж', 'К5 упал на вопросе о сборке — выпуск ждёт', x and x['meta'].get('resume'))
    worker.start()
    e = final(fid)
    good(fid, e, 1, 'сервер лежал минуту')
    st = wsteps(e['id'])
    check(st['render']['try'] == 2 and st['fetch']['try'] == 1, 'повторилась только сборка', {k: (v['st'], v['try']) for k, v in st.items()})


def t_n8n_kill():
    """n8n убит посреди сборки: после запуска он сам зовёт обработчик сбоя, а не позвал — подхватит сторож Студии."""
    fid = new_rec('n8n')
    e = rendering(fid)
    ex = e['meta'].get('k5_exec')
    nserver.kill()
    time.sleep(3)
    nserver.start()
    time.sleep(5)
    st = n8n.execution(ex, with_data=False).get('status')
    print('  запуск', ex, 'после перезапуска n8n:', st, flush=True)
    steps.QUIET_S = 1
    x = until(lambda: (steps.watch() or True) and next((x for x in eps(fid) if (x['meta'].get('resume') or {}).get('state') in ('wait', 'run')), None), 60, 'оборванный запуск замечен')
    check(bool(x) and 'n8n перезапускался' in x['meta']['resume']['why'], 'оборванный запуск замечен', x and x['meta'].get('resume'))
    e = final(fid)
    good(fid, e, 1, 'n8n перезапустился')
    s = wsteps(e['id'])
    check(s['render']['try'] == 1 and s['fetch']['try'] == 1, 'сервер монтажа работал дальше — ничего не переделано', {k: (v['st'], v['try']) for k, v in s.items()})
    check(steps.sync() > 0 and any(z['step'] == 'render' and z['seconds'] for z in steps.show(e['id'])[0]['steps']), 'время шагов — в базе')


def t_aai():
    """AssemblyAI отвечает 500 дольше, чем повторяет узел: повторяется только расшифровка."""
    fid = new_rec('Расшифровка')
    S.aai_fail = 3
    e = final(fid)
    rz = good(fid, e, 1, 'AssemblyAI лежал')
    check(str(rz.get('step') or '').startswith('AssemblyAI'), 'сбой — на расшифровке', rz.get('step'))


def t_node():
    """Ошибка в коде узла «Монтажный план»: продолжает план сервера."""
    wid = json.load(open(A.edits, encoding='utf-8'))['К5']['id']
    a = "// K5 · Монтажный план: сверка записи"
    n8nedit.edit_node(wid, 'Монтажный план', 'parameters.jsCode', "throw new TypeError('проверка: узел сломан');\n" + a, a)
    a, b = "throw new TypeError('проверка: узел сломан');\n" + a, a
    # узел падает раньше, чем читает план сервера, — убираем поломку после первого сбоя, но оставляем её для плана n8n
    fid = new_rec('Узел')
    until(lambda: any((x['meta'].get('resume') or {}).get('state') == 'wait' for x in eps(fid)), 240, 'узел упал')
    n8nedit.edit_node(wid, 'Монтажный план', 'parameters.jsCode', b, a)
    e = final(fid)
    good(fid, e, 1, 'узел «Монтажный план» сломался')
    check(((e['meta'].get('stats') or {}).get('plan_by')) == 'python p1', 'план взят у сервера', (e['meta'].get('stats') or {}).get('plan_by'))


def t_handler_db():
    """База легла и для обработчика сбоя: он ничего не портит, выпуск через пару минут подхватывает сторож Студии."""
    db.x("CREATE OR REPLACE FUNCTION k_montage_failed(p_msg TEXT, p_exec TEXT DEFAULT NULL, p_id TEXT DEFAULT NULL) RETURNS JSONB LANGUAGE plpgsql AS $f$ BEGIN RAISE EXCEPTION 'Connection terminated unexpectedly'; END $f$")
    fid = new_rec('Обработчик без базы')
    S.aai_fail = 3
    until(lambda: S.aai_fail == 0, 120, 'AssemblyAI ответил 500 три раза')
    time.sleep(6)
    e = eps(fid)[0]
    check(e['status'] == 'recording' and not e['meta'].get('resume') and not e['meta'].get('fail') and not outbox(), 'обработчик не достучался до базы — выпуск не помечен зря', (e['status'], e['meta'].get('fail')))
    with db.pool.connection() as c:
        c.execute(db.MIGRATIONS)
    steps.QUIET_S = 1
    r = until(steps.watch, 60, 'сторож')
    check(bool(r) and r[0]['act'] == 'resume', 'сторож Студии продолжил выпуск', r)
    good(fid, final(fid), 1, 'обработчик сбоя не сработал')


def t_handler_old():
    """Функции в базе нет (Студию откатили): обработчик работает, как до 22.12."""
    db.x('ALTER FUNCTION k_montage_failed(TEXT, TEXT, TEXT) RENAME TO k_montage_failed_off')
    fid = new_rec('Старая Студия')
    S.aai_fail = 3
    e = final(fid)
    m = outbox()
    db.x('ALTER FUNCTION k_montage_failed_off(TEXT, TEXT, TEXT) RENAME TO k_montage_failed')
    check(e and e['status'] == 'error' and len(m) == 1 and 'Монтаж упал' in m[0], 'запасной ход: «Ошибка» и сообщение, как раньше', (e and e['status'], m))


def t_silent():
    """В записи нет звука: повтор не поможет — сразу «Ошибка» и сообщение."""
    fid = new_rec('Без звука', audio=False)
    e = final(fid)
    m = outbox()
    check(e and e['status'] == 'error' and not e['meta'].get('resume') and len(m) == 1 and 'Монтаж упал' in m[0], 'без звука: сразу «Ошибка», одно сообщение', (e and e['status'], m))


def t_off():
    """Переключатель выключен — как раньше: одна пересборка под новым номером."""
    db.x("UPDATE studio_directions SET fx_resume = 'FALSE'")
    S.aai_fail = 3
    fid = new_rec('Выключено')
    e = until(lambda: len(eps(fid)) == 2 and eps(fid)[-1]['status'] == 'preview_ready' and eps(fid)[-1], 420, 'пересборка')
    m = outbox()
    db.x("UPDATE studio_directions SET fx_resume = 'TRUE'")
    check(bool(e) and eps(fid)[0]['status'] == 'redo' and len(m) == 1 and 'один раз' in m[0], 'выключено: пересборка под новым номером, как до 22.12', [(x['id'], x['status']) for x in eps(fid)])


ALL = [('plain', t_plain), ('db', t_db), ('worker_kill', t_worker_kill), ('worker_down', t_worker_down), ('n8n_kill', t_n8n_kill), ('aai', t_aai), ('node', t_node), ('handler_db', t_handler_db), ('handler_old', t_handler_old), ('silent', t_silent), ('off', t_off)]
srv = http.server.ThreadingHTTPServer(('127.0.0.1', M_PORT), Mock)
threading.Thread(target=srv.serve_forever, daemon=True).start()
try:
    t0 = time.time()
    setup_n8n()
    print('n8n поднялся за %d с' % (time.time() - t0), flush=True)
    worker.start()
    k = apply_edits()
    print('правок внесено Студией: %d' % k, flush=True)
    for w in ('HP3PRZIcV21so7bH', '5x8UJwEEGoi4E19a', 'P4dpsHFBCEFezCXj', 'AZq1S2T4y61hvIFi'):
        n8n._send('POST', '/workflows/%s/activate' % w)
    for name, fn in ALL:
        if ONLY and name not in ONLY:
            continue
        t0 = time.time()
        print('— ' + (fn.__doc__ or 'Обычный монтаж, ничего не ломаем.').strip().split('\n')[0], flush=True)
        outbox()
        fn()
        S.drive.clear()
        print('  %d с' % (time.time() - t0), flush=True)
finally:
    worker.kill()
    nserver.kill()
    srv.shutdown()
    db.close()
    if not A.keep and not bad:
        shutil.rmtree(TMP, ignore_errors=True)
print('ИТОГ:', 'всё прошло' if not bad else 'ошибок %d, журналы: %s' % (bad, TMP))
sys.exit(1 if bad else 0)
