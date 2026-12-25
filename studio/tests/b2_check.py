"""Копия под замком в Backblaze B2 (studio/app/b2.py, 25.12, задача 84) — на подставном B2 с теми же адресами, ответами и правилами замка.
1) Ключ: чужой, на все корзины, без права записи, корзина без Object Lock (пробный файл удалился) — отказ с понятной причиной; ключ не сохранён.
2) Хороший ключ: замок проверен делом, в базе ключ только зашифрованным, в журнале, статусе и ответах его нет; строка key:b2 уходит в копию секретов.
3) Набор дня: те же файлы, что на Google Диске, + опись; у каждого замок compliance на 30 дней; SHA-1 и размер сверены; удалить нельзя.
4) Сбой загрузки: 503 и устаревший адрес — повтор с новым адресом; B2 сохранил не то — ошибка, набор не считается сделанным, повтор через час.
5) Ключ копий создали днём: набор собирается заново уже с секретами (и на Диске — gdrive.plan). «Сделать сейчас» — тоже заново.
6) Уборка: лишние наборы вне поколений убираются, то, что под замком, остаётся; правило алертов 16 видит, что копии давно нет.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=ci_b2_check python3 studio/tests/b2_check.py"""
import base64
import datetime as dt
import gzip
import hashlib
import http.server
import importlib.util
import json
import os
import sys
import threading
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
os.environ.setdefault('STUDIO_SECRET', 'тест-секрет-студии-1234567890')
KEYS = {'0041aaaaaaaaaaaa0000000001': {'secret': 'K004' + 'g' * 27, 'buckets': [{'id': 'lockb', 'name': 'bez-skazok-copies'}],
                                      'caps': ['writeFiles', 'readFiles', 'listFiles', 'deleteFiles', 'writeFileRetentions', 'readFileRetentions']},
        '0042aaaaaaaaaaaa0000000002': {'secret': 'K004' + 'n' * 27, 'buckets': [{'id': 'openb', 'name': 'no-lock'}],
                                      'caps': ['writeFiles', 'listFiles', 'deleteFiles', 'readFileRetentions']},
        '0043aaaaaaaaaaaa0000000003': {'secret': 'K004' + 'a' * 27, 'buckets': None, 'caps': ['writeFiles', 'deleteFiles', 'writeFileRetentions']},
        '0045aaaaaaaaaaaa0000000005': {'secret': 'K004' + 'o' * 27, 'buckets': [{'id': 'openb', 'name': 'no-lock'}],
                                      'caps': ['writeFiles', 'listFiles', 'deleteFiles', 'writeFileRetentions', 'readFileRetentions']},
        '0044aaaaaaaaaaaa0000000004': {'secret': 'K004' + 'r' * 27, 'buckets': [{'id': 'lockb', 'name': 'bez-skazok-copies'}], 'caps': ['readFiles', 'listFiles']}}
FILES, FAULTS, LOG, SEQ = {}, [], [], [0]     # FAULTS: очередь сбоев для загрузки


class B2(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def out(self, code, body):
        b = json.dumps(body).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def err(self, code, name, text=''):
        self.out(code, {'status': code, 'code': name, 'message': text or name})

    def do_GET(self):
        if 'b2_download_file_by_id' in self.path:
            f = FILES.get(urllib.parse.parse_qs(self.path.split('?', 1)[1])['fileId'][0])
            b = f['_body'] if 'cut' not in FAULTS else f['_body'][:-1]
            self.send_response(200)
            self.send_header('Content-Length', str(len(b)))
            self.end_headers()
            return self.wfile.write(b)
        kid, _, sec = base64.b64decode(self.headers['Authorization'].split()[1]).decode().partition(':')
        k = KEYS.get(kid)
        if not k or k['secret'] != sec:
            return self.err(401, 'bad_auth_token')
        me = f'http://127.0.0.1:{self.server.server_port}'
        self.out(200, {'accountId': 'acc', 'authorizationToken': 'T-' + kid, 'applicationKeyExpirationTimestamp': None, 'apiInfo': {'storageApi': {
            'apiUrl': me, 'downloadUrl': me, 's3ApiUrl': me, 'recommendedPartSize': 1, 'absoluteMinimumPartSize': 1,
            'allowed': {'buckets': k['buckets'], 'capabilities': k['caps'], 'namePrefix': None}}}})

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        tok = self.headers['Authorization']
        if self.path.startswith('/upload/'):
            LOG.append('upload')
            fault = FAULTS.pop(0) if FAULTS else None
            if fault in (503, 401):
                return self.err(fault, 'service_unavailable' if fault == 503 else 'expired_auth_token')
            _, _, bid, kid, _n = self.path.split('/')
            mode, until = self.headers.get('X-Bz-File-Retention-Mode'), self.headers.get('X-Bz-File-Retention-Retain-Until-Timestamp')
            if mode and (bid != 'lockb' or 'writeFileRetentions' not in KEYS[kid]['caps']):
                return self.err(400, 'bad_request', 'bucket is not file lock enabled')
            sha1 = hashlib.sha1(body).hexdigest()
            assert self.headers['X-Bz-Content-Sha1'] == sha1
            SEQ[0] += 1
            f = {'action': 'upload', 'fileId': f'f{SEQ[0]}', 'fileName': urllib.parse.unquote(self.headers['X-Bz-File-Name']), 'contentLength': len(body) - (1 if fault == 'cut' else 0),
                 'contentSha1': sha1, 'uploadTimestamp': int(NOW[0].timestamp() * 1000), 'fileInfo': {'sha256': self.headers.get('X-Bz-Info-sha256')},
                 'fileRetention': {'isClientAuthorizedToRead': 'readFileRetentions' in KEYS[kid]['caps'],
                                   'value': {'mode': mode, 'retainUntilTimestamp': int(until) if until else None} if 'readFileRetentions' in KEYS[kid]['caps'] else None}}
            FILES[f['fileId']] = {**f, '_body': body, '_until': int(until) if until else 0}
            return self.out(200, f)
        k, b, op = KEYS[tok[2:]], json.loads(body or b'{}'), self.path.rsplit('/', 1)[-1]
        LOG.append(op)
        if op == 'b2_get_upload_url':
            if 'writeFiles' not in k['caps']:
                return self.err(401, 'unauthorized')
            SEQ[0] += 1
            return self.out(200, {'bucketId': b['bucketId'], 'uploadUrl': f'http://127.0.0.1:{self.server.server_port}/upload/{b["bucketId"]}/{tok[2:]}/{SEQ[0]}', 'authorizationToken': 'U'})
        if op == 'b2_list_file_versions':
            fs = sorted((f for f in FILES.values() if f['fileName'].startswith(b.get('prefix') or '')), key=lambda f: (f['fileName'], f['fileId']))
            i = next((n for n, f in enumerate(fs) if (f['fileName'], f['fileId']) >= (b.get('startFileName') or '', b.get('startFileId') or '')), len(fs))
            page = fs[i:i + 50]
            nxt = fs[i + 50] if len(fs) > i + 50 else None
            return self.out(200, {'files': [{x: v for x, v in f.items() if x[0] != '_'} for f in page], 'nextFileName': nxt and nxt['fileName'], 'nextFileId': nxt and nxt['fileId']})
        if op == 'b2_delete_file_version':
            f = FILES.get(b['fileId'])
            if 'deleteFiles' not in k['caps']:
                return self.err(401, 'unauthorized')
            if f['_until'] > NOW[0].timestamp() * 1000:
                return self.err(401, 'access_denied', 'Access Denied')
            del FILES[b['fileId']]
            return self.out(200, {'fileId': b['fileId'], 'fileName': b['fileName']})
        self.err(400, 'bad_request', op)


NOW = [dt.datetime(2026, 12, 25, 9, 0, tzinfo=dt.timezone.utc)]
srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), B2)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ['STUDIO_B2_URL'] = f'http://127.0.0.1:{srv.server_port}'

from app import alerts, b2, config, db, gdrive, hostbackup as hb, vault  # noqa: E402

fails = 0


def check(cond, msg):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg)
    fails += 0 if cond else 1


def says(fn, text):
    try:
        fn()
    except b2.B2Error as e:
        return text in str(e) or print('   сказал:', e)
    return False


b2.PAUSE = 0
config.DB_DSN = 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'), os.environ.get('PGUSER', 'postgres'),
                                                      os.environ.get('PGDATABASE', 'ci_b2_check'))
db.init()
hb.ensure()
db.x('DELETE FROM studio_host_backups')
db.x("DELETE FROM studio_settings WHERE key IN (%s, %s, %s, %s, %s, %s)", (b2.KEY, b2.STATE, hb.KEY, hb.RUN, gdrive.STATE, gdrive.PENDING))
G, S = '0041aaaaaaaaaaaa0000000001', KEYS['0041aaaaaaaaaaaa0000000001']['secret']

# 1) плохие ключи
check(says(lambda: b2.connect('коротко', 'x'), 'неполным'), 'обрезанный ключ — «скопируй целиком»')
check(says(lambda: b2.connect(G, 'K004' + 'z' * 27), 'не принял ключ'), 'чужой ключ — «Backblaze не принял»')
check(says(lambda: b2.connect('0043aaaaaaaaaaaa0000000003', KEYS['0043aaaaaaaaaaaa0000000003']['secret']), 'все корзины'), 'ключ на все корзины не принят')
check(says(lambda: b2.connect('0044aaaaaaaaaaaa0000000004', KEYS['0044aaaaaaaaaaaa0000000004']['secret']), 'права записи'), 'ключ без права записи не принят')
check(says(lambda: b2.connect('0042aaaaaaaaaaaa0000000002', KEYS['0042aaaaaaaaaaaa0000000002']['secret']), 'Object Lock'), 'корзина без замка: пробный файл удалился — ключ не принят')
check(says(lambda: b2.connect('0045aaaaaaaaaaaa0000000005', KEYS['0045aaaaaaaaaaaa0000000005']['secret']), 'не включён Object Lock'), 'корзина без замка, ключ умеет замки — та же понятная причина')
check(not b2.status()['set'] and not b2.due(NOW[0]), 'после отказов ключ не сохранён, копия не запускается')

# 2) хороший ключ
st = b2.connect(G, S, 'alex')
check(st['set'] and st['proof']['ok'] and 'отказал' in st['proof']['text'], 'ключ принят, замок проверен делом: ' + st['proof']['text'])
raw = json.dumps(db.get_setting(b2.KEY), ensure_ascii=False)
seen = json.dumps([st, db.q('SELECT action, detail FROM studio_audit')], ensure_ascii=False, default=str)
check(S not in raw and G not in raw and S not in seen and G not in seen, 'ключа нет открытым текстом: ни в базе, ни в журнале, ни в статусе')
check('key:b2' in [r['key'] for r in vault.dump()['rows']] and vault._title('key:b2', {}).startswith('Backblaze'), 'ключ B2 попадает в копию секретов')

# 3) набор дня
spec = importlib.util.spec_from_file_location('hosthb', os.path.join(HERE, '..', '..', 'deploy', 'hostbackup.py'))
host = importlib.util.module_from_spec(spec)
spec.loader.exec_module(host)
WF = json.dumps([{'name': 'К5', 'active': True, 'nodes': [{}]}]).encode()
hb.put('workflows', gzip.compress(WF))
hb.put('code', host.code_archive(os.path.join(HERE, '..', '..')))
db.x('UPDATE studio_host_backups SET created_at = %s', (NOW[0] - dt.timedelta(hours=5),))
r = b2.tick(NOW[0])
check(r and r['ok'] and [f['item'] for f in r['files']] == ['db', 'workflows', 'code', 'manifest'], f'первая копия легла: {[f["item"] for f in r["files"]] if r else r}')
check(any('секретов нет' in n for n in r['notes']), 'без ключа копий — заметка «секретов нет»')
mine = [f for f in FILES.values() if f['fileName'].startswith('copies/2026-12-25/')]
check(len(mine) == 4 and all(f['fileRetention']['value']['mode'] == 'compliance' and f['_until'] == int((NOW[0] + dt.timedelta(days=30)).timestamp() * 1000) for f in mine),
      'у каждого файла замок compliance ровно на 30 дней')
man = json.loads(next(f['_body'] for f in mine if f['fileName'].endswith('.json') and 'copies_' in f['fileName']))
check(all(hashlib.sha256(next(f['_body'] for f in mine if f['fileName'].endswith(x['name']))).hexdigest() == x['sha256'] for x in man['files']), 'SHA-256 в описи сходятся с тем, что лежит в B2')
a = b2.auth(G, S)
check(says(lambda: b2._call(a, 'b2_delete_file_version', {'fileName': mine[0]['fileName'], 'fileId': mine[0]['fileId']}), 'отказано'), 'нашим же ключом удалить копию нельзя')
check(b2.tick(NOW[0]) is None, 'второй раз за день не грузим')

# 4) сбои
NOW[0] += dt.timedelta(days=1)
FAULTS[:] = [503, 401]
r = b2.tick(NOW[0])
check(r['ok'], '503 и устаревший адрес загрузки — взял новый адрес и догрузил')
NOW[0] += dt.timedelta(days=1)
FAULTS[:] = ['cut']
r = b2.tick(NOW[0])
check(not r['ok'] and 'не то, что отправили' in r['errors'][0] and b2.status()['last_ok']['day'] == '2026-12-26', 'B2 сохранил не то — набор не засчитан')
check(b2.tick(NOW[0] + dt.timedelta(minutes=20)) is None, 'повтор — не раньше чем через час')
check(b2.tick(NOW[0] + dt.timedelta(minutes=61))['ok'], 'через час — получилось')

# 5) ключ копий создали днём
gdrive_day = NOW[0]
p = gdrive.plan(gdrive_day)
rep = {'day': p['day'], 'folder_id': 'F', 'uploaded': [{'item_id': i['id'], 'drive_id': 'd' + i['id']} for i in p['items']],
       'listing': [{'id': 'd' + i['id'], 'name': i['name'], 'size': str(i['bytes']), 'sha256Checksum': i['sha256'], 'appProperties': i['app']} for i in p['items']]}
check(gdrive.report(rep, gdrive_day)['ok'] and not gdrive.plan(gdrive_day)['todo'], 'Диск: набор дня без секретов сверен, больше не просит')
hb.create_key('кот ест суп 2026 вечером', 'test')
check((db.get_setting(hb.WANT) or {}).get('by') == 'test', 'создан ключ копий — серверу ушла просьба сделать копию сразу')
import tempfile  # noqa: E402
d = tempfile.mkdtemp()
open(os.path.join(d, '.env'), 'w').write('N8N_ENCRYPTION_KEY=секрет-n8n\n')
arch, _ = host.build_archive(d, {'n8n/workflows.json': WF, 'host/studio-keys.json': json.dumps(vault.dump(), default=str).encode()}, {'created_at': 'now'})
hb.put('secrets', arch)
later = NOW[0] + dt.timedelta(hours=2)
db.x("UPDATE studio_host_backups SET created_at = %s WHERE kind = 'secrets'", (later,))
p = gdrive.plan(later + dt.timedelta(minutes=5))
check(p['todo'] and {'secrets', 'key'} <= {i['item'] for i in p['items']}, 'Диск: набор собирается заново — с секретами и ключом')
NOW[0] = later + dt.timedelta(minutes=5)
r = b2.tick(NOW[0])
check(r and r['ok'] and {'secrets', 'key'} <= {f['item'] for f in r['files']}, 'B2: набор лёг заново — с секретами и ключом')
blob = b''.join(f['_body'] for f in FILES.values() if 'secrets' in f['fileName'])
check(blob.startswith(b'age-encryption.org/v1') and 'секрет-n8n'.encode() not in blob, 'секреты в B2 лежат только зашифрованными')
check(b2.tick(NOW[0]) is None and gdrive.late(b2.status()['last']) is None, 'после этого — снова тихо')
hb.report({'started_at': 'x', 'manual': True})
hb.put('secrets', arch)
db.x("UPDATE studio_host_backups SET created_at = %s WHERE id = (SELECT max(id) FROM studio_host_backups WHERE kind = 'secrets')", (NOW[0] + dt.timedelta(minutes=1),))
check(b2.due(NOW[0] + dt.timedelta(minutes=2)), '«Сделать копию сейчас» — набор пойдёт ещё раз')

# 5а) новый сервер достаёт набор сам: restore.sh --b2 → deploy/b2_get.py
import subprocess, tempfile  # noqa: E402,E401
GET = os.path.join(HERE, '..', '..', 'deploy', 'b2_get.py')


def fetch(kid, *a, **env):
    out = tempfile.mkdtemp()
    r = subprocess.run([sys.executable, '-I', GET, '--out', out, *a], capture_output=True, text=True, timeout=120, env={**os.environ, 'B2_KEY_ID': kid, 'B2_APP_KEY': KEYS[kid]['secret'], **env})
    return r, dict(ln.split('=', 1) for ln in r.stdout.splitlines() if '=' in ln)


good, day = '0041aaaaaaaaaaaa0000000001', b2.status()['last']['day']
r, got = fetch(good)
check(r.returncode == 0 and {'KEY', 'SECRETS', 'DB'} <= set(got) and f'набор за {day}' in r.stderr, 'новый сервер скачал набор из B2 сам: ключ, секреты, база ' + ('' if r.returncode == 0 else r.stderr[-300:]))
newest = max((f for f in FILES.values() if 'secrets' in f['fileName']), key=lambda f: int(f['fileId'][1:]))
check(open(got['SECRETS'], 'rb').read() == newest['_body'] and oct(os.stat(got['SECRETS']).st_mode)[-3:] == '600', 'взята последняя копия секретов за день, файл видит только root')
check(KEYS[good]['secret'] not in r.stdout + r.stderr, 'ключ B2 на экран не выходит')
r, _ = fetch(good, '--day', '2020-01-01')
check(r.returncode == 1 and 'нет полного набора за 2020-01-01' in r.stderr, 'такого дня нет — говорит')
r, _ = fetch(good, B2_APP_KEY='K004' + 'x' * 27)
check(r.returncode == 1 and 'не принял ключ' in r.stderr, 'ключ неверный — говорит')
FAULTS.append('cut')
r, _ = fetch(good)
check(r.returncode == 1 and 'скачался не тот' in r.stderr, 'файл испортился по дороге — не берёт')
FAULTS.clear()

# 6) уборка и алерт
db.x("DELETE FROM studio_host_backups WHERE kind <> 'code'")
db.x("DELETE FROM studio_settings WHERE key IN (%s, %s)", (hb.KEY, hb.RUN))
start = dt.datetime(2026, 12, 28, 9, 0, tzinfo=dt.timezone.utc)
gdrive.items_for = lambda day, now, ws='main': ([], ['тест уборки'])     # набор из одной описи — быстрее
for n in range(130):
    NOW[0] = start + dt.timedelta(days=n)
    r = b2.tick(NOW[0])
    if not r or not r['ok']:
        print('   день', n, r)
        break
days = sorted({f['fileName'].split('/')[1] for f in FILES.values() if f['fileName'].startswith('copies/2')})
want = sorted(gdrive.keep_days(set(days), b2.KEEP))
check(days == want and len(days) < 60, f'через 130 дней — поколения 30/12/12: наборов {len(days)}')
check(not [f for f in FILES.values() if 'проверка-замка' in f['fileName']], 'пробные файлы замка убраны, когда замок кончился')
alerts.ensure()
said = []
alerts.fire, keep_fire = (lambda kind, key, text, *a, **k: said.append(text) or 'sent'), alerts.fire
alerts.rule_copies(set(), NOW[0] + dt.timedelta(hours=10), {'copies_stale_h': 30, 'copies_unsent_h': 6}, config.WORKSPACE)
quiet = not [t for t in said if 'B2' in t]
alerts.rule_copies(set(), NOW[0] + dt.timedelta(hours=31), {'copies_stale_h': 30, 'copies_unsent_h': 6}, config.WORKSPACE)
check(quiet and [t for t in said if 'B2' in t], 'копии под замком нет больше 30 ч — сообщение; раньше — молчит')
alerts.fire = keep_fire
b2.disconnect('alex')
check(not b2.status()['set'] and not b2.due(NOW[0]), 'ключ отключён — копия больше не запускается')
db.close()
print('\nИТОГ:', 'всё прошло' if not fails else f'ошибок {fails}')
sys.exit(1 if fails else 0)
