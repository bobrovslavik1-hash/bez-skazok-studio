"""Ключи и входы Студии в копии секретов — весь путь (23.12, задача 80): старый сервер → ночная копия → новый сервер.
Docker подставной, остальное настоящее: deploy/hostbackup.py целиком, Студия на тестовой базе, строки deploy/restore.sh и verify.sh.
1) Ночью: в архив секретов попадают все строки key:* (Facebook, Threads, Telegram, Apify, входы процессов) — только зашифрованными, недоделанный вход — нет.
2) Новый сервер: база из копии (в ней ключей нет) → ключи из архива → те же значения, Студия их открывает и снова ведёт свои процессы, n8n не спрашивали.
3) Пробный стенд: ключи только проверены, в базу не легли. Другой STUDIO_SECRET: понятный отказ, ничего не записано. Старая копия без ключей: предупреждение, входы — от n8n.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=ci_keys python3 studio/tests/keys_copy_check.py"""
import gzip
import io
import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import tarfile
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, os.path.join(HERE, '..'))
SECRET = 'проверка-ключей-студии'
os.environ['STUDIO_SECRET'] = SECRET
from app import backup, config, db, hostbackup as hb, vault  # noqa: E402

PG = {k: os.environ.get(e, d) for k, e, d in (('host', 'PGHOST', '/tmp'), ('port', 'PGPORT', '54329'), ('user', 'PGUSER', 'postgres'), ('dbname', 'PGDATABASE', 'ci_keys'))}
dsn = lambda name: ' '.join(f'{k}={v}' for k, v in dict(PG, dbname=name).items())  # noqa: E731
config.SECRET = SECRET
config.DB_DSN = dsn(PG['dbname'])
db.init()
from app.flow import logins, runs, store  # noqa: E402

store.ensure()
fails = 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)[:900]) if extra != '' and not cond else ''), flush=True)
    fails += 0 if cond else 1


T = tempfile.mkdtemp(prefix='keys_')
S = 'TOPSEKRET'
rows_of = lambda: {(r['workspace_id'], r['key']): r['value'] for r in db.q("SELECT workspace_id, key, value FROM studio_settings WHERE left(key, 4) = 'key:'")}  # noqa: E731


def script(name, body):
    p = os.path.join(T, name)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8') as f:
        f.write(body)
    os.chmod(p, os.stat(p).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


# --- старый сервер: ключи всех видов, два процесса у Студии, ключ копий
db.x("DELETE FROM studio_settings WHERE left(key, 4) = 'key:' OR key IN (%s, %s)", (hb.KEY, hb.RUN))
db.x('DELETE FROM studio_flow_state')
vault.put('apify', S + '-apify-0001', 'тест')
db.set_setting('key:meta_fb', {'user': 'А', 'page_id': '1', 'pages': [{'id': '1', 'name': 'Без сказок', 'enc': vault.seal(S + '-fb')}], 'user_enc': vault.seal(S + '-fb-user')})
db.set_setting('key:meta_threads@avto', {'username': 'x', 'enc': vault.seal(S + '-threads')})
db.set_setting('key:telegram', {'bot': 'b', 'enc': vault.seal(S + '-tg')})
db.set_setting('key:tgsession', {'api_id': 1, 'hash': vault.seal(S + '-hash'), 'session': vault.seal(S + '-sess')})
db.set_setting('key:tgsession_pending', {'step': 'code', 'hash': vault.seal(S + '-pending')})
need = logins.needed(runs.flows())
for cid, x in need.items():
    logins.put(cid, x['name'], x['type'], {'apiKey': S, 'accessToken': '1:' + S, 'name': 'k', 'value': S, 'clientId': 'c', 'clientSecret': S, 'oauthTokenData': {'refresh_token': S}}, 'тест')
MINE = {'ebYyKz1YbyYeV4ir', 'kp9CvIgXSqh4ADTH'}
for f in MINE:
    store.set_state(f, True, 'тест')
PW = 'три слова и ещё одно'
hb.create_key(PW, 'тест')
from app import auth  # noqa: E402
auth.set_password('alex', 'пароль студии 2026')
old = {k: v for k, v in rows_of().items() if k[1] != 'key:tgsession_pending'}
check(len(old) == 5 + len(need), f'на старом сервере ключей и входов: {len(old)}')

for rel, body in (('.env', 'N8N_ENCRYPTION_KEY=k\n'), ('studio.env', f'STUDIO_SECRET={SECRET}\n'), ('docker-compose.yml', 'services: {}\n'), ('Caddyfile', 'x.sslip.io {}\n')):
    with open(os.path.join(T, rel), 'w', encoding='utf-8') as f:
        f.write(body)
os.symlink(ROOT, os.path.join(T, 'studio-src'))
creds = [{'id': i, 'name': x['name'], 'type': x['type'], 'data': {'apiKey': S + '-из-n8n', 'accessToken': '1:' + S, 'value': S, 'oauthTokenData': {'refresh_token': S}}} for i, x in need.items()]
script('n8nbin/n8n', f'''#!{sys.executable}
import json, sys
a = sys.argv[1:]
if a == ['--version']:
    print('2.49.5'); sys.exit()
out = [x.split('=', 1)[1] for x in a if x.startswith('--output=')][0]
open(out, 'w', encoding='utf-8').write({json.dumps(creds, ensure_ascii=False)!r} if a[0] == 'export:credentials' and '--decrypted' in a
    else {json.dumps([dict(c, data='зашифровано n8n') for c in creds], ensure_ascii=False)!r} if a[0] == 'export:credentials' else '[{{"id": "a", "name": "К5", "active": true, "nodes": []}}]')
''')
script('bin/docker', f'''#!/bin/bash
[ "$1" = compose ] && shift
case "$1" in cp) cp "${{2#*:}}" "${{3#*:}}"; exit;; exec) shift;; ps) echo c1; exit;; inspect) case "$3" in *Mounts*) echo {T}/n8nhome;; esac; exit;; *) exit 0;; esac
[ "$1" = -T ] && shift
s=$1; shift
echo "$s $1 $2 $3 $4" | head -c 90 | tr '\\n' ' ' >> {T}/calls; echo >> {T}/calls
case "$s" in
  n8n) PATH={T}/n8nbin:$PATH exec "$@";;
  studio) shift; cd {ROOT}/studio && STUDIO_DB_DSN="$(cat {T}/dsn)" STUDIO_SECRET="$(cat {T}/secret)" exec {sys.executable} "$@";;
  postgres) while [ "${{1:0:1}}" != - ]; do shift; done; exec psql "$(cat {T}/dsn)" "$1";;
esac
''')
os.makedirs(T + '/n8nhome')
con = sqlite3.connect(T + '/n8nhome/database.sqlite')
con.executescript('''PRAGMA journal_mode = WAL;
CREATE TABLE workflow_history (versionId TEXT PRIMARY KEY, workflowId TEXT, nodes TEXT);
CREATE TABLE workflow_entity (id TEXT PRIMARY KEY, name TEXT, active INT, versionId TEXT REFERENCES workflow_history(versionId), activeVersionId TEXT REFERENCES workflow_history(versionId));
CREATE TABLE workflow_published_version (workflowId TEXT, publishedVersionId TEXT REFERENCES workflow_history(versionId));
CREATE TABLE workflow_publish_history (id INTEGER PRIMARY KEY, versionId TEXT REFERENCES workflow_history(versionId));
CREATE TABLE credentials_entity (id TEXT, data TEXT);
CREATE TABLE user (id TEXT, email TEXT, password TEXT);
CREATE TABLE deployment_key (id TEXT, type TEXT, value TEXT);
CREATE TABLE execution_entity (id INTEGER PRIMARY KEY, workflowId TEXT);
CREATE TABLE execution_data (executionId INT REFERENCES execution_entity(id), data TEXT);
CREATE TABLE scheduled_task (id INTEGER PRIMARY KEY);
INSERT INTO workflow_history VALUES ('старая', 'a', 'x'), ('включённая', 'a', 'x'), ('черновик', 'a', 'x');
INSERT INTO workflow_entity VALUES ('a', 'К5', 1, 'черновик', 'включённая');
INSERT INTO workflow_published_version VALUES ('a', 'включённая');
INSERT INTO workflow_publish_history VALUES (1, 'старая'), (2, 'включённая');
INSERT INTO credentials_entity VALUES ('c', 'U2FsdGVk');
INSERT INTO user VALUES ('u', 'alex@example.com', '$2a$10$x');
INSERT INTO deployment_key VALUES ('k', 'data_encryption', 'z');
INSERT INTO execution_entity VALUES (1, 'a');
INSERT INTO scheduled_task VALUES (1);''')
con.execute('INSERT INTO execution_data VALUES (1, ?)', ('история' * 100000,))
con.commit()          # соединение не закрываем: как у живого n8n, свежие строки лежат в журнале WAL
env = dict(os.environ, PATH=T + '/bin:' + os.environ['PATH'])


def server(name, secret=SECRET):
    with open(T + '/dsn', 'w') as f:
        f.write(dsn(name))
    with open(T + '/secret', 'w') as f:
        f.write(secret)
    open(T + '/calls', 'w').close()


# --- 1. ночь: настоящий deploy/hostbackup.py
server(PG['dbname'])
r = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'deploy', 'hostbackup.py'), '--dir', T], capture_output=True, text=True, env=env, timeout=600)
run = db.get_setting(hb.RUN) or {}
check(r.returncode == 0 and run.get('ok') and (run['steps'].get('keys') or {}).get('keys') == len(old), 'ночная копия сделана, ключи Студии в ней', (r.stdout, r.stderr, run))
last = (hb.status()['last'] or {}).get('secrets') or {}
check(last.get('studio_keys') == len(old) and last.get('credentials') == len(need), 'в отчёте видно, сколько ключей Студии и входов n8n', last)
cap = [i['caption'] for i in hb.plan()['items'] if i['kind'] == 'secrets']
check(cap and f'ключи и входы Студии ({len(old)})' in cap[0], 'подпись в Telegram — с ключами Студии', cap)
arch = hb.decrypt(bytes(db.q1("SELECT data FROM studio_host_backups WHERE kind = 'secrets' ORDER BY id DESC LIMIT 1")['data']), hb.open_identity(db.get_setting(hb.KEY), PW))
with tarfile.open(fileobj=io.BytesIO(arch), mode='r:gz') as tf:
    keys = tf.extractfile('host/studio-keys.json').read()
    lite = tf.extractfile('n8n/database.sqlite.gz').read()
with open(T + '/lite.sqlite', 'wb') as f:
    f.write(gzip.decompress(lite))
lc = sqlite3.connect(T + '/lite.sqlite')
n = lambda q: lc.execute(q).fetchone()[0]  # noqa: E731
check(run['steps']['n8n_db'] == {'workflows': 1, 'active': 1, 'credentials': 1, 'users': 1} and n('SELECT count(*) FROM deployment_key') == 1
      and n('SELECT password FROM user') == '$2a$10$x', 'база n8n целиком в архиве: процессы, владелец, входы и ключи шифрования', run['steps'].get('n8n_db'))
check(n('SELECT count(*) FROM execution_entity') + n('SELECT count(*) FROM execution_data') + n('SELECT count(*) FROM scheduled_task') == 0 and len(lite) < 20000,
      f'истории запусков в ней нет ({len(lite)} байт)')
check({r[0] for r in lc.execute('SELECT versionId FROM workflow_history')} == {'включённая', 'черновик'} and not lc.execute('PRAGMA foreign_key_check').fetchall(),
      'из версий процессов — только черновик и включённая, ссылки целы')
check(con.execute('SELECT count(*) FROM execution_data').fetchone()[0] == 1 and not [f for f in os.listdir('/tmp') if f.startswith('studio-hostbackup-')], 'рабочая база n8n не тронута, временных файлов не осталось')
check(S.encode() not in keys and SECRET.encode() not in keys and b'tgsession_pending' not in keys, 'в файле ключей — только зашифрованное, недоделанного входа нет')
check(hb.check_password(PW)['copy'].get('studio_keys') == len(old), '«Проверить пароль и копию» показывает ключи Студии')
gz, _ = backup.export_gz()
check(b'"key:' not in gzip.decompress(gz), 'в копии базы ключей по-прежнему нет')
db.close()

# --- 2. новый сервер: строки restore.sh и verify.sh как есть
src = open(os.path.join(ROOT, 'deploy', 'restore.sh'), encoding='utf-8').read()
a = re.search(r'\ndocker compose exec -T studio python -m app\.backup restore.*?# --- конец ключей Студии\n.*?\|\| true\)\n', src, re.S)
b = re.search(r'\n# --- процессы Студии \(23\.12\).*?# --- конец процессов Студии\n', src, re.S)
v = re.search(r'\nKEYS=\$\(.*?esac\n', open(os.path.join(ROOT, 'deploy', 'verify.sh'), encoding='utf-8').read(), re.S)
check(bool(a and b and v), 'в restore.sh и verify.sh есть строки про ключи Студии')
with open(T + '/base.json.gz', 'wb') as f:
    f.write(gz)
DBS = []


def restore(name, stand='', secret=SECRET, with_keys=True):
    """Чистая база → фрагменты restore.sh → что вышло."""
    subprocess.run(['psql', dsn('postgres'), '-qc', f'DROP DATABASE IF EXISTS {name} WITH (FORCE)', '-c', f'CREATE DATABASE {name}'], check=True, capture_output=True)
    DBS.append(name)
    subprocess.run(['psql', dsn(name), '-qf', os.path.join(ROOT, 'worker', 'schema.sql')], check=True, capture_output=True)
    server(name, secret)
    w = os.path.join(T, 'w_' + name)
    os.makedirs(w + '/s/host')
    if with_keys:
        with open(w + '/s/host/studio-keys.json', 'wb') as f:
            f.write(keys)
    head = f'set -uo pipefail\nDIR={T}\nW={w}\nSTAND={stand or 0}\nDBFILE={T}/base.json.gz\nPG_SERVICE=postgres PG_USER=x PG_DB=x\nfail() {{ echo "СБОЙ $*"; exit 1; }}\ncd {T}\n'
    r = subprocess.run(['bash', '-c', head + a.group(0) + b.group(0) + 'BAD=0\nok() { echo "+ $*"; }\nno() { echo "- $*"; BAD=1; }\n' + v.group(0)], capture_output=True, text=True, env=env, timeout=600)
    config.DB_DSN, config.SECRET = dsn(name), secret
    db.init()
    out = {'out': r.stdout + r.stderr, 'rows': rows_of(), 'on': {x['flow_id'] for x in db.q('SELECT flow_id FROM studio_flow_state WHERE on_studio')}, 'calls': open(T + '/calls').read(),
           'episodes': db.table_exists('k_episodes'), 'users': db.q('SELECT login, role, pass_hash FROM studio_users')}
    if secret == SECRET and with_keys and not stand:
        out['opens'] = vault.get('apify') == S + '-apify-0001' and logins.get(next(iter(need)), '')['clientSecret'] == S and logins.status()['missing'] == 0
    db.close()
    return out


if a and b and v:
    n = restore('ci_keys_new')
    check(n['rows'] == old, 'новый сервер: все ключи и входы на месте, значения те же', (len(n['rows']), n['out']))
    check(n.get('opens') and f'вернулись {len(old)}' in n['out'] and 'Facebook' in n['out'] and 'Threads (avto)' in n['out'], 'Студия их открывает, в выводе — имена', n['out'])
    check([u['login'] for u in n['users']] == ['alex'] and auth.check_password('пароль студии 2026', n['users'][0]['pass_hash']) and 'вход в Студию прежний: alex' in n['out'],
          'вход в Студию — прежний логин и пароль', (len(n['users']), n['out']))
    check(n['on'] == MINE and '\nn8n ' not in n['calls'], 'свои процессы Студия снова ведёт сама, n8n про входы не спрашивали', (n['on'], n['calls'], n['out']))
    check(f'+ ключи и входы Студии: {len(old)} шт., все открываются' in n['out'], 'verify.sh: ключи открываются', n['out'])
    check(S not in n['out'], 'значений в выводе нет')
    n = restore('ci_keys_stand', stand='1')
    check(not n['rows'] and not n['users'] and 'открываются' in n['out'] and 'вернулись' not in n['out'] and not n['on'], 'пробный стенд: ключи проверены, но не положены, процессы выключены', (n['rows'].keys(), n['on'], n['out']))
    n = restore('ci_keys_wrong', secret='другой-секрет')
    check(not n['rows'].get(('main', 'key:apify')) and 'STUDIO_SECRET' in n['out'] and 'подключить заново' in n['out'], 'другой STUDIO_SECRET: понятный отказ, в базу ничего не легло', (list(n['rows'])[:3], n['out']))
    n = restore('ci_keys_old', with_keys=False)
    check('нет ключей Студии' in n['out'] and '\nn8n sh -c' in n['calls'] and n['on'] == MINE and len(n['rows']) == len(need), 'старая копия без ключей: предупреждение, входы процессов — от n8n', (n['out'], n['calls'], len(n['rows'])))

subprocess.run(['psql', dsn('postgres'), '-q'] + [x for d in DBS for x in ('-c', f'DROP DATABASE IF EXISTS {d} WITH (FORCE)')], capture_output=True)
shutil.rmtree(T, ignore_errors=True)
print('итог: ошибок', fails)
sys.exit(1 if fails else 0)
