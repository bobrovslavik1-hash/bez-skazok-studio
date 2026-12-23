"""Перенос входов из n8n в Студию (23.12, задача 80): deploy/logins_move.py и строки update.sh, которые его зовут. Docker подставной:
«в контейнере Студии» работает настоящая Студия на тестовой базе, «в контейнере n8n» — подставной n8n export (с LOGINS_REAL_N8N=1 — настоящий
n8n 2.49.5 из стенда n8n/tests/twin/lab.py). Главное: значения не попадают ни на диск, ни в вывод, ни в базу открытыми.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/logins_move_check.py"""
import datetime as dt
import glob
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, os.path.join(HERE, '..'))
os.environ.setdefault('STUDIO_SECRET', 'test-secret')
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'), os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from app.flow import logins, runs, store  # noqa: E402

store.ensure()
fails = 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)[:900]) if extra != '' and not cond else ''), flush=True)
    fails += 0 if cond else 1


T = tempfile.mkdtemp(prefix='logins_')
need = logins.needed(runs.flows())
SEC = {'anthropicApi': {'apiKey': 'TOPSEKRET-a'}, 'telegramApi': {'accessToken': '1:TOPSEKRET-t'}, 'openAiApi': {'apiKey': 'TOPSEKRET-o'}, 'httpHeaderAuth': {'name': 'Authorization', 'value': 'TOPSEKRET-h'}, 'httpQueryAuth': {'name': 'key', 'value': 'TOPSEKRET-q'}}
creds = [{'id': i, 'name': x['name'], 'type': x['type'], 'data': SEC.get(x['type']) or {'clientId': 'c', 'clientSecret': 'TOPSEKRET-s', 'oauthTokenData': {'refresh_token': 'TOPSEKRET-r', 'access_token': 'TOPSEKRET-x'}}} for i, x in need.items()]
creds.append({'id': 'lichnyi1', 'name': 'Личный бот', 'type': 'telegramApi', 'data': {'accessToken': 'TOPSEKRET-чужой'}})
real = os.environ.get('LOGINS_REAL_N8N')
lab = None
if real:
    sys.path.insert(0, os.path.join(ROOT, 'n8n', 'tests', 'twin'))
    import lab as L  # noqa: E402
    lab = L.N8n('lab_logins')
    L.sh([L.NODE, L.BIN, 'import:credentials', '--input=' + (lambda p: (json.dump(creds, open(p, 'w')), p)[1])(T + '/in.json')], env=lab.full(), cwd=lab.tmp)
    os.remove(T + '/in.json')
    raw = L.psql('lab_logins', 'SELECT string_agg(data, \' \') FROM credentials_entity')
    check('TOPSEKRET' not in raw and len(raw) > 500, 'в базе настоящего n8n входы зашифрованы')

os.makedirs(T + '/n8nbin')
os.makedirs(T + '/bin')


def script(path, body):
    with open(path, 'w', encoding='utf-8') as f:
        f.write(body)
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


if real:
    keep = {k: v for k, v in lab.env.items()}
    script(T + '/n8nbin/n8n', '#!/bin/bash\n' + ''.join(f'export {k}={json.dumps(v)}\n' for k, v in keep.items()) + f'cd {lab.tmp}\n[ -f {T}/broken ] && {{ echo "сломан TOPSEKRET"; exit 1; }}\nexec {L.NODE} {L.BIN} "$@"\n')
else:
    script(T + '/n8nbin/n8n', f'''#!{sys.executable}
import json, os, sys
a = sys.argv[1:]
if os.path.exists({T + '/broken'!r}):
    print('Error exporting credentials TOPSEKRET', file=sys.stderr); print('TOPSEKRET'); sys.exit(0 if os.path.getsize({T + '/broken'!r}) else 1)
assert a[0] == 'export:credentials' and '--all' in a and '--decrypted' in a, a
out = [x.split('=', 1)[1] for x in a if x.startswith('--output=')][0]
open(out, 'w', encoding='utf-8').write({json.dumps(creds, ensure_ascii=False)!r})
open({T + '/mode'!r}, 'w').write(oct(os.stat(out).st_mode & 0o777) + ' ' + out)
print('Successfully exported. TOPSEKRET в выводе n8n')
''')
script(T + '/bin/docker', f'''#!/bin/bash
# docker compose exec -T СЛУЖБА КОМАНДА…
[ "$1 $2 $3 $4" = "compose exec -T $4" ] || {{ echo "docker: $*" >> {T}/other; exit 0; }}
s=$4; shift 4
echo "$s $1 $2 $3 $4 $5" | head -c 80 | tr '\\n' ' ' >> {T}/calls; echo >> {T}/calls
case "$s" in
  n8n) PATH={T}/n8nbin:$PATH exec "$@";;
  studio) [ -f {T}/studio_down ] && exit 1; shift; cd {ROOT}/studio && STUDIO_DB_DSN={json.dumps(config.DB_DSN)} STUDIO_SECRET=test-secret exec {sys.executable} "$@";;
  postgres) exec psql {json.dumps(config.DB_DSN)} "$2";;   # $2 — -tA или -qtA, как в скрипте
esac
''')
env = dict(os.environ, PATH=T + '/bin:' + os.environ['PATH'])


def move():
    r = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'deploy', 'logins_move.py'), '--dir', T], capture_output=True, text=True, env=env, timeout=300)
    return r.returncode, r.stdout + r.stderr


def shm():
    return glob.glob('/dev/shm/.studio-logins-*')


db.x("DELETE FROM studio_settings WHERE key LIKE 'key:login:%%' OR key LIKE 'flow:logins%%'")
logins.want('тест')
check(logins.status()['wanted'] and logins.status()['missing'] == len(need), 'кнопка нажата: отметка есть, входов ещё нет')
rc, out = move()
st = logins.status()
check(rc == 0 and f'перенесено {len(need)}' in out and st['missing'] == 0 and st['wanted'] is None, 'все нужные входы в Студии, отметка снята', (rc, out, st['report']))
one = next(c for c in creds if c['type'] == 'anthropicApi')
yt = next(c for c in creds if c['type'] == 'youTubeOAuth2Api')
check(logins.get(one['id'], 'anthropicApi')['apiKey'] == 'TOPSEKRET-a' and logins.get(yt['id'], 'youTubeOAuth2Api')['oauthTokenData']['refresh_token'] == 'TOPSEKRET-r', 'Студия читает их для узлов')
raw = ''.join(str(r) for r in db.q('SELECT key, value::text FROM studio_settings')) + ''.join(str(r) for r in db.q('SELECT detail::text FROM studio_audit'))
check('TOPSEKRET' not in raw + out and 'lichnyi1' not in raw and 'Личный' not in raw + out, 'в базе — зашифрованы, в выводе и журнале значений нет, чужой вход не взят', out)
check(not shm(), 'в памяти контейнера ничего не осталось', shm())
if not real:
    m = open(T + '/mode').read()
    check(m.startswith('0o600 /dev/shm/'), 'файл — только в памяти и только для своего пользователя', m)
found = subprocess.run(['grep', '-rlE', 'TOPSEKRET', T], capture_output=True, text=True).stdout.split()
check(all(x.endswith('/n8nbin/n8n') for x in found), 'на диске значений нет', found)

# --- сбои: прежние входы целы, причина видна на экране, по кругу не гоняем
logins.want('тест')
open(T + '/broken', 'w').close()
rc, out = move()
st = logins.status()
check(rc == 1 and 'не перенеслись' in out and 'TOPSEKRET' not in out and st['missing'] == 0 and st['wanted'] is None and 'n8n не выгрузил' in st['report']['error'], 'n8n не выгрузил: причина на экране, прежние входы целы', (rc, out, st['report']))
if not real:
    open(T + '/broken', 'w').write('тихо')
    logins.want('тест')
    rc, out = move()
    check(rc == 1 and 'ни одного входа' in out and 'TOPSEKRET' not in out, 'n8n промолчал с кодом 0 — тоже сбой, а не «готово»', out)
os.remove(T + '/broken')
logins.want('тест')
open(T + '/studio_down', 'w').close()
rc, out = move()
check(rc == 1 and logins.status()['wanted'] and 'TOPSEKRET' not in out and not shm(), 'Студия перезапускается: отметка остаётся, попробуем через 2 минуты', out)
os.remove(T + '/studio_down')

# --- строки update.sh: нет отметки — ничего не запускается, есть — перенос
src = open(os.path.join(ROOT, 'deploy', 'update.sh'), encoding='utf-8').read()
m = re.search(r'\n# -+ входы сервисов: n8n → Студия.*?(?=\n# -{10} )', src, re.S)
check(bool(m), 'в update.sh есть перенос входов')
if m:
    part = 'set -uo pipefail\nDIR=%s\nSRC=%s\nLOG=%s/log\nPG_SERVICE=postgres PG_USER=x PG_DB=x\nlog() { echo "$*" >> "$LOG"; }\nexec 9>%s/lock\n' % (T, ROOT, T, T) + m.group(0)
    sh = lambda: subprocess.run(['bash', '-c', part], capture_output=True, text=True, env=env, timeout=300)  # noqa: E731
    open(T + '/calls', 'w').close()
    r = sh()
    check(logins.status()['wanted'] is None and 'перенесено' in open(T + '/log').read(), 'отметка есть — update.sh перенёс и записал в журнал обновлений', (r.stderr, open(T + '/log').read()))
    open(T + '/calls', 'w').close()
    sh()
    calls = open(T + '/calls').read()
    check('n8n' not in calls and 'studio' not in calls and calls.count('postgres') == 1, 'отметки нет — только один вопрос к базе', calls)
    check('TOPSEKRET' not in open(T + '/log').read(), 'в журнале обновлений значений нет')
# --- «не прерывать»: обновление Студии ждёт, пока движок ждёт Claude или грузит ролик
q = re.search(r"SOCIAL=\$\(printf \"(SELECT .*?)\\n\"", src)
check(bool(q), 'в update.sh есть вопрос «идёт публикация или ответ Claude»')
if q:
    ask = lambda: int(list(db.q1(q.group(1)).values())[0])  # noqa: E731
    db.x("DELETE FROM studio_settings WHERE key = 'flow:hold'")
    a = ask()
    db.set_setting('flow:hold', {'at': dt.datetime.now(dt.timezone.utc).isoformat(), 'what': ['К3: Claude']})
    b = ask()
    db.set_setting('flow:hold', {'at': (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=3)).isoformat(), 'what': ['К3: Claude']})
    check((a, b, ask()) == (0, 1, 0), 'свежая отметка — ждём, старая — обновляем', (a, b))
# --- восстановление на новом сервере: процессы Студии ждут входов, потом она ведёт их снова; на пробном стенде — нет
rs = open(os.path.join(ROOT, 'deploy', 'restore.sh'), encoding='utf-8').read()
a = re.search(r'\nFLOWS_ON=.*?\|\| true\)\n', rs, re.S)
b = re.search(r'\n# --- процессы Студии \(23\.12\).*?# --- конец процессов Студии\n', rs, re.S)
check(bool(a and b), 'в restore.sh есть пауза и возврат процессов Студии')
if a and b:
    on_ = lambda: {r['flow_id'] for r in db.q('SELECT flow_id FROM studio_flow_state WHERE on_studio')}  # noqa: E731
    os.makedirs(T + '/studio-src/deploy', exist_ok=True)
    shutil.copy(os.path.join(ROOT, 'deploy', 'logins_move.py'), T + '/studio-src/deploy/')
    for stand in ('', '1'):
        db.x('DELETE FROM studio_flow_state')
        db.x("DELETE FROM studio_settings WHERE key LIKE 'key:login:%%'")
        store.set_state('ebYyKz1YbyYeV4ir', True, 'тест')
        store.set_state('Cg95IoXRHtX0gl9w', True, 'тест')
        store.set_state('kp9CvIgXSqh4ADTH', False, 'тест')
        head = f'DIR={T}\nSTAND={stand}\nPG_SERVICE=postgres PG_USER=x PG_DB=x\ncd {T}\n'
        r1 = subprocess.run(['bash', '-c', head + a.group(0) + 'echo "N=$FLOWS_ON"'], capture_output=True, text=True, env=env)
        mid = on_()
        r2 = subprocess.run(['bash', '-c', head + 'FLOWS_ON=2\n' + b.group(0)], capture_output=True, text=True, env=env, timeout=300)
        ok = 'N=2' in r1.stdout and not mid and (not on_() if stand else on_() == {'ebYyKz1YbyYeV4ir', 'Cg95IoXRHtX0gl9w'} and logins.status()['missing'] == 0)
        check(ok, 'стенд: процессы Студии остались выключены' if stand else 'копия залита: пауза → входы → Студия снова ведёт свои два процесса', (r1.stdout, r1.stderr, mid, r2.stdout, r2.stderr, on_()))
shutil.rmtree(T, ignore_errors=True)
db.close()
print('итог: ошибок', fails)
sys.exit(1 if fails else 0)
