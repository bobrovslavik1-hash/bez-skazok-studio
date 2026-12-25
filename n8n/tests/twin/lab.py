"""Свой n8n 2.49.5 для сверки: поднять, залить процессы и входы, запустить, забрать запуск по узлам. Всё на 127.0.0.1.

Один раз поставить (папка N8N_LAB): npm i n8n@2.49.5 --ignore-scripts && npm i node-linux-x64@24
У узла YouTube адрес Google зашит — patch() в ЭТОЙ копии меняет его на подставной (LAB_GOOGLE); рабочий сервер не трогаем."""
import atexit, http.server, json, os, re, shutil, signal, subprocess, sys, tempfile, threading, time, urllib.parse
import httpx
LAB = os.environ.get('N8N_LAB') or '/home/claude/n8nlab'
NODE = LAB + '/node_modules/node-linux-x64/bin/node'
BIN = LAB + '/node_modules/n8n/bin/n8n'
PG = dict(host=os.environ.get('PGHOST', '/tmp'), port=os.environ.get('PGPORT', '54329'), user=os.environ.get('PGUSER', 'postgres'))
PORT = int(os.environ.get('LAB_PORT') or 5679); MOCK_PORT = int(os.environ.get('LAB_MOCK') or 9009)
MOCK = f'http://127.0.0.1:{MOCK_PORT}'


def sh(cmd, **k):
    r = subprocess.run(cmd, capture_output=True, text=True, **k)
    if r.returncode:
        raise SystemExit('%s\n%s%s' % (' '.join(cmd)[:300], r.stdout[-2500:], r.stderr[-2500:]))
    return r.stdout


def psql(db_, *c):
    return sh(['psql', '-h', PG['host'], '-p', PG['port'], '-U', PG['user'], '-d', db_, '-qAt', '-v', 'ON_ERROR_STOP=1', '-f', '-'], input=';\n'.join(c) + ';\n')


def patch():
    p = LAB + '/node_modules/n8n-nodes-base/dist/nodes/Google/YouTube/GenericFunctions.js'
    s = open(p, encoding='utf-8').read()
    if 'LAB_GOOGLE' not in s:
        a, new = '`https://www.googleapis.com${resource}`', "(process.env.LAB_GOOGLE || 'https://www.googleapis.com') + resource"
        assert a in s, 'узел YouTube изменился: адрес Google не нашёлся'
        tag = '(0, n8n_workflow_1.requestUrl) ' + a      # 25.12: в 2.49.5 и 2.50 адрес собирает своя функция n8n — без неё, иначе «A request URL must start with…»
        open(p, 'w', encoding='utf-8').write(s.replace(tag if tag in s else a, new))


class Mock:
    """Подставные сервисы: route(метод, путь, запрос) → (код, тело, тип, заголовки). Всё, что пришло, — в hits."""
    def __init__(self, port=MOCK_PORT):
        self.hits, self.routes, self.lock = [], [], threading.Lock()
        me = self

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def any(self):
                n = int(self.headers.get('Content-Length') or 0)
                body = self.rfile.read(n) if n else b''
                if self.headers.get('Transfer-Encoding', '').lower() == 'chunked':
                    body = b''
                    while True:
                        ln = int(self.rfile.readline().strip() or b'0', 16)
                        if not ln:
                            self.rfile.readline(); break
                        body += self.rfile.read(ln); self.rfile.readline()
                p = urllib.parse.urlparse(self.path)
                q = {k: (v[0] if len(v) == 1 else v) for k, v in urllib.parse.parse_qs(p.query, keep_blank_values=True).items()}
                req = {'method': self.command, 'path': urllib.parse.unquote(p.path), 'query': q, 'headers': {k.lower(): v for k, v in self.headers.items()}, 'body': body}
                with me.lock:
                    me.hits.append(req)
                res = None
                for f in list(me.routes):
                    res = f(req)
                    if res is not None:
                        break
                code, out, ctype, extra = (list(res) + [None] * 4)[:4] if res is not None else (404, {'error': 'нет такого: ' + p.path}, None, None)
                if not isinstance(out, (bytes, bytearray)):
                    out = json.dumps(out, ensure_ascii=False).encode() if not isinstance(out, str) else out.encode()
                self.send_response(code)
                for k, v in dict({'Content-Type': ctype or 'application/json', 'Content-Length': str(len(out))}, **(extra or {})).items():
                    self.send_header(k, v)
                self.end_headers()
                try:
                    if self.command != 'HEAD':
                        self.wfile.write(out)
                except (BrokenPipeError, ConnectionResetError):
                    pass
            do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = any

            def log_message(self, *a):
                pass
        class S(http.server.ThreadingHTTPServer):
            daemon_threads = True; request_queue_size = 256; allow_reuse_address = True
        self.srv = S(('127.0.0.1', port), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()


class N8n:
    def __init__(self, dbname='lab_n8n', port=PORT, tz='Europe/Sofia'):
        patch()
        self.tmp = tempfile.mkdtemp(prefix='n8nlab_'); self.port = port
        psql('postgres', f'DROP DATABASE IF EXISTS {dbname} WITH (FORCE)', f'CREATE DATABASE {dbname}')
        self.env = {'DB_TYPE': 'postgresdb', 'DB_POSTGRESDB_HOST': PG['host'], 'DB_POSTGRESDB_PORT': PG['port'], 'DB_POSTGRESDB_USER': PG['user'], 'DB_POSTGRESDB_DATABASE': dbname,
                    'DB_POSTGRESDB_PASSWORD': '', 'N8N_ENCRYPTION_KEY': 'e2e-key', 'N8N_PORT': str(port), 'N8N_LISTEN_ADDRESS': '127.0.0.1', 'N8N_USER_FOLDER': self.tmp + '/home',
                    'N8N_DIAGNOSTICS_ENABLED': 'false', 'N8N_VERSION_NOTIFICATIONS_ENABLED': 'false', 'N8N_TEMPLATES_ENABLED': 'false', 'N8N_PERSONALIZATION_ENABLED': 'false', 'N8N_SECURE_COOKIE': 'false',
                    'GENERIC_TIMEZONE': tz, 'N8N_RUNNERS_BROKER_PORT': str(port + 10), 'EXECUTIONS_DATA_SAVE_ON_SUCCESS': 'all', 'EXECUTIONS_DATA_SAVE_ON_ERROR': 'all', 'N8N_LOG_LEVEL': 'info',
                    'NO_PROXY': '127.0.0.1,localhost', 'no_proxy': '127.0.0.1,localhost', 'N8N_ENFORCE_SETTINGS_FILE_PERMISSIONS': 'false', 'N8N_DEFAULT_BINARY_DATA_MODE': 'filesystem',
                    'N8N_RESTRICT_FILE_ACCESS_TO': '/tmp;/data/media', 'WEBHOOK_URL': f'http://127.0.0.1:{port}/', 'HTTP_PROXY': '', 'HTTPS_PROXY': '', 'http_proxy': '', 'https_proxy': ''}
        os.makedirs(self.tmp + '/home'); self.p = None; self.log = open(self.tmp + '/n8n.log', 'ab')

    def full(self):
        return dict(os.environ, **self.env)

    def load(self, workflows, creds):
        wf = self.tmp + '/wf'; shutil.rmtree(wf, ignore_errors=True); os.makedirs(wf)
        for g in workflows:
            json.dump(dict({k: g[k] for k in ('id', 'name', 'nodes', 'connections', 'settings') if k in g}, active=False), open(f"{wf}/{g['id']}.json", 'w', encoding='utf-8'), ensure_ascii=False)
        json.dump(creds, open(self.tmp + '/cred.json', 'w'))
        sh([NODE, BIN, 'import:credentials', '--input=' + self.tmp + '/cred.json'], env=self.full(), cwd=self.tmp)
        sh([NODE, BIN, 'import:workflow', '--separate', '--input=' + wf], env=self.full(), cwd=self.tmp)

    def start(self, limit=240):
        self.p = subprocess.Popen([NODE, BIN, 'start'], cwd=self.tmp, env=self.full(), stdout=self.log, stderr=subprocess.STDOUT, start_new_session=True)
        atexit.register(self.stop); t = time.time()
        while time.time() - t < limit:
            if self.p.poll() is not None:
                break
            try:
                if httpx.get(f'http://127.0.0.1:{self.port}/healthz/readiness', timeout=2).status_code == 200:
                    return self
            except httpx.HTTPError:
                pass
            time.sleep(0.5)
        raise SystemExit('n8n не поднялся:\n' + open(self.tmp + '/n8n.log', errors='replace').read()[-3000:])

    def setup(self):
        c = httpx.Client(base_url=f'http://127.0.0.1:{self.port}', timeout=60)
        r = c.post('/rest/owner/setup', json={'email': 'a@b.co', 'firstName': 'A', 'lastName': 'B', 'password': 'Passw0rd!e2e'}); assert r.status_code == 200, r.text[:400]
        for _ in range(20):
            sc = c.get('/rest/api-keys/scopes').json().get('data')
            r = c.post('/rest/api-keys', json={'label': 'e2e', 'expiresAt': None, 'scopes': sc})
            if r.status_code == 200:
                break
            time.sleep(1)
        assert r.status_code == 200, r.text[:400]
        self.key = r.json()['data']['rawApiKey']; self.c = c
        self.api = httpx.Client(base_url=f'http://127.0.0.1:{self.port}/api/v1', headers={'X-N8N-API-KEY': self.key}, timeout=60)
        return self

    def activate(self, wid, on=True):
        r = self.api.post(f'/workflows/{wid}/' + ('activate' if on else 'deactivate'), json={}); assert r.status_code == 200, r.text[:600]

    def execs(self, wid=None, limit=20):
        return self.api.get('/executions', params=dict({'limit': limit, 'includeData': 'false'}, **({'workflowId': wid} if wid else {}))).json()['data']

    def exec(self, eid):
        return self.api.get(f'/executions/{eid}', params={'includeData': 'true'}).json()

    def stop(self):
        if self.p and self.p.poll() is None:
            os.killpg(self.p.pid, signal.SIGKILL); self.p.wait()
