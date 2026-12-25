"""Восстановление, сухой прогон (deploy/restore.sh --dry, 18.12, Главный план 4.3) — без Docker и без сервера.
Копия секретов собирается так же, как на сервере (deploy/hostbackup.py build_archive), → restore.sh --plain --dry папка --ip новый:
файлы встают по своим путям, секретные — с правами 600; старый IP заменён новым в .env, Caddyfile, studio.env, worker.env и compose;
папки n8n/ и host/ на диск сервера не попадают; файл, не сходящийся с manifest, — отказ; повторно в ту же папку — отказ
(«не чистый сервер»). С программой age (если есть на машине) — то же из зашифрованной копии с паролем через терминал.
Запуск: python3 studio/tests/restore_dry_check.py"""
import base64
import hashlib
import http.server
import importlib.util
import io
import json
import os
import pty
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..')
sys.path.insert(0, os.path.join(HERE, '..'))
fails = 0


def check(cond, msg):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg)
    fails += 0 if cond else 1


spec = importlib.util.spec_from_file_location('hosthb', os.path.join(ROOT, 'deploy', 'hostbackup.py'))
host = importlib.util.module_from_spec(spec)
spec.loader.exec_module(host)

W = tempfile.mkdtemp(prefix='rdry-')
srv = os.path.join(W, 'old')
FILES = {'.env': 'DOMAIN=194.146.12.84.sslip.io\nN8N_ENCRYPTION_KEY=k\n', 'Caddyfile': '194.146.12.84.sslip.io {\n reverse_proxy n8n:5678\n}\nstudio.194.146.12.84.sslip.io {}\n',
         'studio.env': 'STUDIO_PUBLIC_URL=https://studio.194.146.12.84.sslip.io\nOWNER_CHAT_ID=6293812767\n',
         'konveyer-worker/worker.env': 'PUBLIC_BASE=https://media.194.146.12.84.sslip.io\nWORKER_KEY=w\n',
         'docker-compose.yml': 'services:\n  n8n:\n    image: docker.n8n.io/n8nio/n8n:latest\n', 'docker-compose.override.yml': 'services: {}\n',
         '.studio-state': 'PG_SERVICE=postgres\n', 'konveyer-secrets/sa.json': '{"type": "service_account"}'}
for rel, body in FILES.items():
    os.makedirs(os.path.dirname(os.path.join(srv, rel)) or srv, exist_ok=True)
    open(os.path.join(srv, rel), 'w').write(body)
raw, man = host.build_archive(srv, {'n8n/workflows.json': b'[{"id": "a", "active": true, "nodes": []}]', 'n8n/credentials.json': b'[]',
                                    'host/crontab-root.txt': b''}, {'created_at': 'test', 'n8n_version': '2.49.5'})
open(os.path.join(W, 's.tar.gz'), 'wb').write(raw)
SH = os.path.join(ROOT, 'deploy', 'restore.sh')


def run(*args, inp=None):
    return subprocess.run(['bash', SH, *args], capture_output=True, text=True, timeout=120, input=inp)


new = os.path.join(W, 'new')
r = run('--plain', '--secrets', os.path.join(W, 's.tar.gz'), '--dry', new, '--ip', '10.20.30.40', '--stand')
check(r.returncode == 0, 'сухой прогон прошёл' + ('' if r.returncode == 0 else ': ' + (r.stdout + r.stderr)[-400:]))
for rel in FILES:
    check(os.path.isfile(os.path.join(new, rel)), f'файл на месте: {rel}')
check(oct(os.stat(os.path.join(new, '.env')).st_mode & 0o777) == '0o600' and oct(os.stat(os.path.join(new, 'studio.env')).st_mode & 0o777) == '0o600',
      'секретные файлы — права 600')
txt = ''.join(open(os.path.join(new, f)).read() for f in ('.env', 'Caddyfile', 'studio.env', 'konveyer-worker/worker.env'))
check('194.146.12.84' not in txt and txt.count('10.20.30.40') == 5, 'старый IP заменён новым везде (5 мест)')
check('OWNER_CHAT_ID=\n' in open(os.path.join(new, 'studio.env')).read(), 'стенд: Студия не пишет в Telegram (OWNER_CHAT_ID пуст)')
check(not os.path.exists(os.path.join(new, 'n8n')) and not os.path.exists(os.path.join(new, 'host')) and not os.path.exists(os.path.join(new, 'manifest.json')),
      'n8n/, host/ и manifest.json на диск сервера не кладутся')
check('2.49.5' in r.stdout and 'адрес: 194.146.12.84.sslip.io → 10.20.30.40.sslip.io' in r.stdout, 'в выводе — версия n8n и смена адреса')
r2 = run('--plain', '--secrets', os.path.join(W, 's.tar.gz'), '--dry', new, '--ip', '10.20.30.40')
check(r2.returncode != 0 and 'не чистый сервер' in r2.stdout, 'в ту же папку второй раз — отказ («не чистый сервер»)')

# код из копии (22.12, задача 74): архив, как его делает сервер ночью, → та же папка studio-src с теми же номерами папок, что в репозитории
code = host.code_archive(ROOT)
open(os.path.join(W, 'code.tar.gz'), 'wb').write(code)
new5 = os.path.join(W, 'new5')
r5 = run('--plain', '--secrets', os.path.join(W, 's.tar.gz'), '--dry', new5, '--ip', '10.20.30.40', '--code', os.path.join(W, 'code.tar.gz'))
check(r5.returncode == 0 and os.path.isfile(os.path.join(new5, 'studio-src', 'deploy', 'verify.sh')), 'код из копии разложен'
      + ('' if r5.returncode == 0 else ': ' + (r5.stdout + r5.stderr)[-400:]))


def tree(repo, what):
    return subprocess.run(['git', '-C', repo, 'rev-parse', 'HEAD:' + what], capture_output=True, text=True).stdout.strip()


check(all(tree(ROOT, x) and tree(ROOT, x) == tree(os.path.join(new5, 'studio-src'), x) for x in ('studio', 'worker', 'n8n', 'deploy', 'docs')),
      'код из копии — тот же, что в репозитории (studio, worker, n8n, deploy, docs)')
r6 = run('--plain', '--secrets', os.path.join(W, 's.tar.gz'), '--dry', os.path.join(W, 'new6'), '--ip', '10.20.30.40', '--code', os.path.join(W, 's.tar.gz'))
check(r6.returncode != 0 and 'не копия кода' in r6.stdout, 'чужой архив вместо кода — отказ')

# испорченная копия: файл не сходится с manifest
buf = io.BytesIO()
with tarfile.open(fileobj=io.BytesIO(raw), mode='r:gz') as src, tarfile.open(fileobj=buf, mode='w:gz') as dst:
    for m in src.getmembers():
        body = src.extractfile(m).read()
        if m.name == '.env':
            body = body.replace(b'=k', b'=X')
        dst.addfile(m, io.BytesIO(body))
open(os.path.join(W, 'bad.tar.gz'), 'wb').write(buf.getvalue())
r3 = run('--plain', '--secrets', os.path.join(W, 'bad.tar.gz'), '--dry', os.path.join(W, 'new3'))
check(r3.returncode != 0 and 'не сходятся' in r3.stdout, 'испорченная копия не раскладывается')

# зашифрованная копия через программу age (если она есть), пароль — через терминал
if shutil.which('age'):
    try:
        from app import hostbackup as hb
        PW = 'пароль для теста 2026'
        k = hb.make_key(PW)
        open(os.path.join(W, 'k.age'), 'wb').write(base64.b64decode(k['identity_age_b64']))
        open(os.path.join(W, 's.age'), 'wb').write(hb.encrypt(raw, k['recipient']))
        pid, fd = pty.fork()
        if pid == 0:
            os.execvp('bash', ['bash', SH, '--key', os.path.join(W, 'k.age'), '--secrets', os.path.join(W, 's.age'), '--dry', os.path.join(W, 'new4'),
                               '--ip', '10.0.0.9'])
        out, sent, t = b'', False, time.time()
        while time.time() - t < 60:
            try:
                d = os.read(fd, 1024)
            except OSError:
                break
            if not d:
                break
            out += d
            if not sent and b'passphrase' in out.lower():
                os.write(fd, (PW + '\n').encode())
                sent = True
        _, st = os.waitpid(pid, 0)
        check(os.WEXITSTATUS(st) == 0 and os.path.isfile(os.path.join(W, 'new4', 'studio.env')), 'зашифрованная копия: age спросил пароль, файлы разложены')
        # то же, но файлы скрипт достаёт из Backblaze B2 сам (25.12): спрашивает keyID, applicationKey и пароль; больше человеку ничего не нужно
        IDS, KID, SEC = {}, '0041aaaaaaaaaaaa0000000001', 'K004' + 'g' * 27
        for n, (day, name, f) in enumerate([('2026-12-24', 'bez-skazok-db_2026-12-24.json.gz', None), ('2026-12-25', 'bez-skazok-backup-key_2026-12-25.age', 'k.age'),
                                            ('2026-12-25', 'bez-skazok-secrets_2026-12-25.tar.gz.age', 's.age'), ('2026-12-25', 'bez-skazok-db_2026-12-25.json.gz', 's.tar.gz')]):
            b = open(os.path.join(W, f), 'rb').read() if f else b'x'
            IDS[f'f{n}'] = ({'action': 'upload', 'fileId': f'f{n}', 'fileName': f'copies/{day}/{name}', 'contentLength': len(b), 'contentSha1': hashlib.sha1(b).hexdigest(),
                             'uploadTimestamp': n, 'fileInfo': {'sha256': hashlib.sha256(b).hexdigest()}}, b)

        class B2(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                me = f'http://127.0.0.1:{self.server.server_port}'
                if 'fileId=' in self.path:
                    return self.out(200, IDS[self.path.split('fileId=')[1]][1])
                good = self.headers['Authorization'] == 'Basic ' + base64.b64encode(f'{KID}:{SEC}'.encode()).decode()
                self.out(200 if good else 401, json.dumps({'authorizationToken': 'T', 'apiInfo': {'storageApi': {'apiUrl': me, 'downloadUrl': me, 'allowed': {'buckets': [{'id': 'b', 'name': 'x'}]}}}}).encode())

            def do_POST(self):
                self.rfile.read(int(self.headers.get('Content-Length') or 0))
                self.out(200, json.dumps({'files': [f for f, _ in IDS.values()], 'nextFileName': None}).encode())

            def out(self, code, b):
                self.send_response(code)
                self.send_header('Content-Length', str(len(b)))
                self.end_headers()
                self.wfile.write(b)
        web = http.server.ThreadingHTTPServer(('127.0.0.1', 0), B2)
        threading.Thread(target=web.serve_forever, daemon=True).start()
        pid, fd = pty.fork()
        if pid == 0:
            os.environ.update(STUDIO_B2_URL=f'http://127.0.0.1:{web.server_port}', no_proxy='127.0.0.1', NO_PROXY='127.0.0.1')
            os.execvp('bash', ['bash', SH, '--b2', '--dry', os.path.join(W, 'new7'), '--ip', '10.0.0.9'])
        out, asks, t = b'', [(b'keyid backblaze', KID), (b'applicationkey backblaze', SEC), (b'passphrase', PW)], time.time()
        while time.time() - t < 60:
            try:
                d = os.read(fd, 1024)
            except OSError:
                break
            if not d:
                break
            out += d
            if asks and asks[0][0] in out.lower():
                time.sleep(0.3)
                os.write(fd, (asks.pop(0)[1] + '\n').encode())
        _, st = os.waitpid(pid, 0)
        check(os.WEXITSTATUS(st) == 0 and not asks and os.path.isfile(os.path.join(W, 'new7', 'studio.env')) and SEC.encode() not in out and PW.encode() not in out,
              'из Backblaze B2: спросил два ключа и пароль, взял последний полный день, разложил; ключей на экране нет' + ('' if os.WEXITSTATUS(st) == 0 else ': ' + out.decode(errors='replace')[-600:]))
        web.shutdown()
    except ImportError:
        print('пропуск: нет pyrage')
else:
    print('пропуск: нет программы age (проверка с паролем)')

shutil.rmtree(W, ignore_errors=True)
print('Итог:', 'всё в порядке' if not fails else f'ошибок {fails}')
sys.exit(1 if fails else 0)
