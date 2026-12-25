"""Подпись выкладки (25.12, задача 84): Студия подписывает (studio/app/release.py), сервер проверяет (deploy/signed.py), update.sh берёт только подписанное.
А) Студия на подставном GitHub: тесты идут — ждёт и подписывает сама; красные — отказ и сообщение; документы поверх проверенного кода; без тестов — только force,
   и об этом сообщение; откат — только на то, что уже подписывали; неподписанный код в main дольше 15 минут — одно сообщение.
Б) НАСТОЯЩИЙ deploy/update.sh на настоящих репозиториях git и настоящей Postgres (вместо Docker — подставная команда): неподписанный код не берётся и не
   исполняется, даже если в нём новый update.sh; подписанный берётся; поддельная подпись, чужой STUDIO_SECRET, подмена номера — нет; поверх подписанного
   лежит чужой — берётся подписанный; документы — без подписи; откат; запасной ход .deploy-allow; Студии уходит, что ждёт подписи.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=ci_release_check python3 studio/tests/release_check.py"""
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.realpath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, os.path.join(HERE, '..'))
SECRET = 'секрет-студии-для-теста-1234567890'
os.environ['STUDIO_SECRET'] = SECRET
from app import config, db, release  # noqa: E402

fails = 0


def check(cond, msg):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg)
    fails += 0 if cond else 1


def says(fn, text):
    try:
        fn()
    except release.ReleaseError as e:
        return text in str(e) or print('   сказал:', e)
    return False


PG = dict(host=os.environ.get('PGHOST', '/tmp'), port=os.environ.get('PGPORT', '54329'), user=os.environ.get('PGUSER', 'postgres'), db=os.environ.get('PGDATABASE', 'ci_release_check'))
config.DB_DSN = 'host=%s port=%s user=%s dbname=%s' % (PG['host'], PG['port'], PG['user'], PG['db'])
db.init()


def clean():
    db.x("DELETE FROM studio_settings WHERE key LIKE 'deploy:%%'")
    db.x('DELETE FROM studio_outbox')


def outbox():
    return [r['text'] for r in db.q('SELECT text FROM studio_outbox ORDER BY id')]


# ---------- А) Студия ----------
clean()
C = {}       # номер → {subject, checks: [(имя, status, conclusion)], tree, parent}
MAIN = ['']


def commit(ch, subject, checks=(), tree='t1'):
    sha = ch * 40
    C[sha] = {'subject': subject, 'checks': list(checks), 'tree': tree, 'parent': MAIN[0]}
    MAIN[0] = sha
    return sha


def gh(path):
    def one(sha):
        return {'sha': sha, 'commit': {'message': C[sha]['subject'] + '\n\nподробности', 'author': {'name': 'Claude'}, 'committer': {'date': '2026-12-25T08:00:00Z'}}}
    m = re.match(r'/commits/([0-9a-f]+|main)$', path)
    if m:
        full = [s for s in C if s.startswith(m.group(1))] if m.group(1) != 'main' else [MAIN[0]]
        if not full:
            raise release.ReleaseError('на GitHub нет такого коммита')
        return one(full[0])
    m = re.match(r'/compare/([0-9a-f]+)\.\.\.main$', path)
    if m:
        s = MAIN[0]
        while s and s != m.group(1):
            s = C[s]['parent']
        return {'status': 'identical' if m.group(1) == MAIN[0] else 'ahead' if s else 'diverged'}
    m = re.match(r'/commits/([0-9a-f]+)/check-runs', path)
    if m:
        return {'check_runs': [{'name': n, 'status': st, 'conclusion': co, 'started_at': f'2026-12-25T08:0{i}:00Z'} for i, (n, st, co) in enumerate(C[m.group(1)]['checks'])]}
    m = re.match(r'/git/trees/([0-9a-f]+)$', path)
    if m:
        return {'tree': [{'path': d, 'sha': d + C[m.group(1)]['tree']} for d in ('studio', 'worker', 'deploy', 'docs')]}
    m = re.match(r'/commits\?sha=([0-9a-f]+)', path)
    out, s = [], m.group(1)
    while s:
        out.append(one(s))
        s = C[s]['parent']
    return out[:7]


release._gh = gh
JOB = release.MUST
a = commit('a', 'первый код', [(JOB, 'completed', 'success'), ('Сервер монтажа', 'completed', 'success')])
r = release.ask(by='claude')
check(r['state'] == 'signed' and release.status()['permit']['sha'] == a, 'тесты зелёные — подписан сразу')
check('sig' not in json.dumps(release.status(), default=str), 'сама подпись наружу не выходит')
check(release.ask(by='claude')['text'].endswith('уже подписан'), 'повторная просьба — «уже подписан»')
b = commit('b', 'второй код', [(JOB, 'in_progress', None), ('Сервер монтажа', 'queued', None)], 't2')
r = release.ask(by='claude', note='проверка')
check(r['state'] == 'waiting' and release.status()['permit']['sha'] == a, 'тесты идут — ждём, подписан по-прежнему прошлый')
check(release.tick() == 'waiting', 'тесты ещё идут — ничего не подписываем')
C[b]['checks'] = [(JOB, 'completed', 'success'), ('Сервер монтажа', 'in_progress', None)]
check(release.tick() == 'waiting', 'одна проверка из двух — тоже ждём')
C[b]['checks'] = [(JOB, 'completed', 'success'), ('Сервер монтажа', 'completed', 'success')]
check(release.tick() == 'signed' and release.status()['permit']['sha'] == b and not release.status()['asked'], 'позеленели — подписал сам')
c = commit('c', 'третий код', [(JOB, 'completed', 'failure')], 't3')
check(says(lambda: release.ask(by='claude'), 'не прошли'), 'тесты красные — отказ')
C[MAIN[0]]['checks'] = [(JOB, 'completed', 'success'), ('Репетиция восстановления', 'completed', 'failure'), ('Сторож снаружи', 'completed', 'failure')]
check(release.ci(MAIN[0])['state'] == 'ok', 'красный сторож или репетиция подписать не мешают: сервер лежит — починку выложить можно')
C[MAIN[0]]['checks'] = [(JOB, 'completed', 'failure')]
wf = os.path.join(ROOT, '.github', 'workflows')
timed = [t for t in (open(os.path.join(wf, f), encoding='utf-8').read() for f in sorted(os.listdir(wf))) if '\n  schedule:' in t]
jobs = [n for t in timed for n in re.findall(r'^    name: (.+)$', t.split('\njobs:')[1], re.M)]
check(timed and len(jobs) == len(timed) and set(jobs) <= release.ASIDE, f'проверки по расписанию не решают судьбу выкладки: {", ".join(jobs)}')
C[c]['checks'] = [(JOB, 'queued', None)]
release.ask(by='claude')
C[c]['checks'] = [(JOB, 'completed', 'failure')]
check(release.tick() == 'refused' and any('на сервер не пошёл' in t for t in outbox()) and release.status()['permit']['sha'] == b, 'ждали, а они упали — не подписал и сказал')
C[c]['checks'] = [(JOB, 'completed', 'failure'), (JOB, 'completed', 'success')]
check(release.ci(c)['state'] == 'ok', 'одну и ту же проверку перезапустили, теперь зелёная — считается последняя')
d = commit('d', 'документы поверх', [], 't3')
r = release.ask(by='claude')
check(r['state'] == 'signed' and 'код тот же' in r['ci'], 'на документах тестов нет — берём итог коммита с тем же кодом')
e = commit('e', 'код без тестов', [], 't4')
check(release.ask(by='claude')['state'] == 'waiting', 'код поменялся, а тестов нет — ждём')
late = release._now() + dt.timedelta(minutes=release.WAIT_MIN + 1)
check(release.tick(now=late) == 'refused', f'за {release.WAIT_MIN} минут тесты не появились — просьба снята')
n0 = len(outbox())
check(release.ask(by='claude', note='Actions лежит', force=True)['state'] == 'signed' and 'без проверки тестами' in outbox()[n0], 'force подписывает, но Алексу уходит сообщение')
check(says(lambda: release.ask('1234567', 'claude'), 'нет такого коммита') and says(lambda: release.ask('main; rm -rf', 'claude'), 'номер коммита'), 'чужой номер и мусор вместо номера не проходят')
r = release.rollback(by='alex')
check(r['sha'] == d and r['mode'] == 'rollback' and any('Возвращаю прошлый код' in t for t in outbox()), 'откат — на предыдущий подписанный')
check(says(lambda: release.rollback('f' * 7), 'нет среди подписанных'), 'откат на то, что не подписывали, — отказ')
# тревога о неподписанном
f = commit('f', 'совсем чужой код', [(JOB, 'completed', 'success')], 't9')
since = release._now() - dt.timedelta(minutes=20)
db.set_setting(release.HOST, {'head': d, 'main': f, 'waiting': True, 'since': since.isoformat(), 'subject': 'совсем чужой код', 'author': 'кто-то'})
n0 = len(outbox())
check(release.status()['waiting'] and release.tick() == 'alerted' and 'без подписи' in outbox()[n0] and release.tick() is None, 'неподписанный код 20 минут — одно сообщение, не каждую минуту')
db.set_setting(release.HOST, {'head': d, 'main': e, 'waiting': True, 'since': since.isoformat()})
check(not release.status()['waiting'] and release.tick() is None, 'после отката main новее сервера, но подписан — тревоги нет')

# ---------- Б) настоящий update.sh ----------
if os.geteuid() != 0:
    print('ПРОПУСК update.sh: нужен root (в CI — sudo)')
W = tempfile.mkdtemp(prefix='rel-')
DIR, HUB, DEV, BIN = (os.path.join(W, x) for x in ('opt', 'hub.git', 'dev', 'bin'))
os.makedirs(DIR), os.makedirs(BIN)
ENV = {**os.environ, 'GIT_CONFIG_GLOBAL': os.path.join(W, 'gitconfig'), 'GIT_CONFIG_SYSTEM': '/dev/null', 'PATH': BIN + ':' + os.environ['PATH'], 'LC_ALL': 'C.UTF-8'}
open(ENV['GIT_CONFIG_GLOBAL'], 'w').write('[user]\nname = Claude\nemail = c@x\n[init]\ndefaultBranch = main\n[safe]\ndirectory = *\n[core]\nhooksPath = /dev/null\n')


def git(where, *a):
    r = subprocess.run(['git', '-C', where, *a], capture_output=True, text=True, env=ENV)
    assert r.returncode == 0, (a, r.stderr)
    return r.stdout.strip()


PSQL = f"psql -X -h {PG['host']} -p {PG['port']} -U {PG['user']} -d {PG['db']}"
open(os.path.join(BIN, 'docker'), 'w').write(f'''#!/usr/bin/env bash
echo "docker $*" >> {W}/docker.log
[ "$1" = inspect ] && {{ case "$*" in *Health*) echo healthy ;; *) echo sha256:old ;; esac; exit 0; }}
[ "$1" = compose ] || exit 0
shift; [ "$1" = -f ] && exit 0
case "$1" in
  ps) echo c1 ;;
  exec) shift; [ "$1" = -T ] && shift
    if [ "$1" = postgres ]; then [ -f {W}/nodb ] && exit 1; shift 2; a=(); while [ $# -gt 0 ]; do case "$1" in -U|-d) shift 2 ;; *) a+=("$1"); shift ;; esac; done; exec {PSQL} "${{a[@]}}"; fi
    echo 0 ;;
esac
exit 0
''')
for name in ('systemctl', 'apt-get', 'ufw', 'fail2ban-client', 'journalctl', 'crontab', 'reboot'):
    open(os.path.join(BIN, name), 'w').write('#!/bin/sh\nexit 0\n')
for name in os.listdir(BIN):
    os.chmod(os.path.join(BIN, name), 0o755)
subprocess.run(['git', 'init', '-q', '--bare', HUB], env=ENV, check=True)
subprocess.run(['git', 'init', '-q', DEV], env=ENV, check=True)
for rel, body in (('studio/app/main.py', 'v1'), ('studio/app/version.txt', ''), ('worker/app.py', 'v1'), ('docs/a.md', 'раз')):
    os.makedirs(os.path.dirname(os.path.join(DEV, rel)), exist_ok=True)
    open(os.path.join(DEV, rel), 'w').write(body)
os.makedirs(os.path.join(DEV, 'deploy'))
for f_ in ('update.sh', 'signed.py', 'docker-compose.override.tmpl'):
    shutil.copy(os.path.join(ROOT, 'deploy', f_), os.path.join(DEV, 'deploy', f_))
git(DEV, 'remote', 'add', 'origin', HUB)


def push(changes, msg, up='origin'):
    for rel, body in changes.items():
        os.makedirs(os.path.dirname(os.path.join(DEV, rel)), exist_ok=True)
        open(os.path.join(DEV, rel), 'w').write(body)
    git(DEV, 'add', '-A')
    git(DEV, 'commit', '-q', '-m', msg)
    git(DEV, 'push', '-q', up, 'HEAD:main')
    return git(DEV, 'rev-parse', 'HEAD')


first = push({}, 'начало')
SRC = os.path.join(DIR, 'studio-src')
subprocess.run(['git', 'clone', '-q', '-b', 'main', HUB, SRC], env=ENV, check=True)
open(os.path.join(DIR, 'studio.env'), 'w').write(f'PGHOST=postgres\nSTUDIO_SECRET={SECRET}\nN8N_API_KEY=x\n')
open(os.path.join(DIR, '.env'), 'w').write('N8N_ENCRYPTION_KEY=k\n')
os.chmod(os.path.join(DIR, '.env'), 0o644)
open(os.path.join(DIR, 'docker-compose.yml'), 'w').write('services: {}\n')
open(os.path.join(DIR, '.studio-state'), 'w').write('WORKER_FROM_GIT=1\nPG_SERVICE=postgres\nPG_USER=bot\nPG_DB=bot_memory\n')
for flag in ('.host-security-v1', '.host-security-v2', '.host-firewall-v1', '.builder-prune-at', '.host-storage-at'):
    open(os.path.join(DIR, flag), 'w').write('')
clean()


def update():
    """Как /usr/local/bin/studio-update: скрипт берётся из того, что сейчас стоит на сервере. Меняем только папку /opt/n8n и временные имена."""
    body = open(os.path.join(SRC, 'deploy', 'update.sh'), encoding='utf-8').read()
    body = body.replace('DIR=/opt/n8n\n', f'DIR={DIR}\n').replace('/tmp/studio-', W + '/studio-')
    sh = os.path.join(W, 'run.sh')
    open(sh, 'w', encoding='utf-8').write(body)
    r = subprocess.run(['bash', sh], capture_output=True, text=True, env=ENV, timeout=300)
    return r, git(SRC, 'rev-parse', 'HEAD')


def sign(sha, mode='forward', secret=None, tamper=None):
    old = config.SECRET
    config.SECRET = secret or old
    release._permit(sha, mode, 'тест', '', 'тест', '', config.WORKSPACE)
    config.SECRET = old
    if tamper:
        db.set_setting(release.PERMIT, {**db.get_setting(release.PERMIT), **tamper})


if os.geteuid() == 0:
    db.x('DELETE FROM studio_settings WHERE key = %s', (release.PERMIT,))
    MARK = os.path.join(DIR, '.deploy-signed')
    r, now = update()
    check(r.returncode == 0 and now == first, 'обычный запуск без новостей' + ('' if r.returncode == 0 else ': ' + (r.stdout + r.stderr)[-500:]))
    check(oct(os.stat(os.path.join(DIR, '.env')).st_mode & 0o777) == '0o600', 'права .env исправлены: читает только root')
    zero = push({'studio/app/main.py': 'v1а'}, 'до первой подписи')
    open(W + '/nodb', 'w').close()
    check(update()[1] == first, 'база не ответила — неподписанное не берём даже до первой подписи')
    os.remove(W + '/nodb')
    check(update()[1] == zero and not os.path.exists(MARK), 'подпись ещё ни разу не ставили — сервер берёт main, как раньше: первая выкладка не запрёт дверь')
    sign(zero, secret='другой-секрет-1234567890123456')
    update()
    check(not os.path.exists(MARK), 'чужая подпись её не включает')
    sign(zero)
    update()
    check(os.path.exists(MARK), 'первая настоящая подпись — и дальше только подписанное')
    db.x('DELETE FROM studio_settings WHERE key = %s', (release.PERMIT,))
    docs = push({'docs/a.md': 'два', 'README.md': 'текст'}, 'только документы')
    _, now = update()
    check(now == docs, 'документы пришли без подписи')
    evil = open(os.path.join(DEV, 'deploy', 'update.sh'), encoding='utf-8').read()
    c1 = push({'studio/app/main.py': 'v2', 'deploy/update.sh': f'#!/bin/sh\ntouch {W}/PWNED\n'}, 'код без подписи')
    _, now = update()
    _, now = update()
    h = db.get_setting(release.HOST)
    check(now == docs and not os.path.exists(W + '/PWNED'), 'неподписанный код не взят и не исполнился, даже новый update.sh')
    check(h['waiting'] and h['main'] == c1 and h['head'] == docs and h['subject'] == 'код без подписи', 'Студии ушло, что ждёт подписи')
    sign(c1, secret='другой-секрет-1234567890123456')
    check(update()[1] == docs, 'подпись чужим секретом не подходит')
    sign(docs, tamper={'sha': c1})
    check(update()[1] == docs, 'номер в подписи подменили — не подходит')
    sign(c1, tamper={'sig': '0' * 64})
    check(update()[1] == docs, 'поддельная подпись не подходит')
    c2 = push({'studio/app/main.py': 'v3', 'deploy/update.sh': evil}, 'хороший код')
    c3 = push({'worker/app.py': 'ЧУЖОЕ'}, 'чужой поверх')
    sign(c2)
    _, now = update()
    check(now == c2 and open(os.path.join(SRC, 'worker/app.py')).read() == 'v1', 'взят ровно подписанный коммит, чужой поверх него — нет')
    log_ = open(os.path.join(W, 'docker.log')).read()
    check('compose build -q studio' in log_, 'после подписанного кода Студия пересобралась')
    d2 = push({'docs/a.md': 'три'}, 'документы поверх чужого')
    check(update()[1] == c2, 'документы поверх неподписанного кода его не протаскивают')
    sign(d2)
    check(update()[1] == d2, 'следующий подписанный взят')
    sign(c2, 'forward')
    check(update()[1] == d2, 'старая подпись «вперёд» назад не возвращает')
    sign(c2, 'rollback')
    check(update()[1] == c2 and open(os.path.join(SRC, 'worker/app.py')).read() == 'v1', 'подписанный откат вернул прошлый код')
    check(update()[1] == c2, 'после отката сервер сам вперёд не уходит')
    open(os.path.join(DIR, '.deploy-allow'), 'w').write(d2 + '\n')
    check(update()[1] == d2 and not os.path.exists(os.path.join(DIR, '.deploy-allow')), 'запасной ход: номер в .deploy-allow от root — взят')
    check(update()[1] == d2, 'и прежняя подпись отката его назад не утаскивает')
    open(os.path.join(DIR, '.deploy-allow'), 'w').write('$(touch ' + W + '/PWNED2)\n')
    check(update()[1] == d2 and not os.path.exists(W + '/PWNED2') and not os.path.exists(os.path.join(DIR, '.deploy-allow')), 'мусор в .deploy-allow не исполняется и не берётся')
    c4 = push({'studio/app/main.py': 'v4'}, 'код после отката')
    sign(c2, 'rollback')
    check(update()[1] == c2, 'новый откат после запасного хода работает')
    d3 = push({'docs/a.md': 'четыре'}, 'документы')
    check(update()[1] == c2, 'на откате документы вперёд не тянут')
    sign(d3)
    check(update()[1] == d3, 'подписали новый код — откат кончился')
    # сервер подняли из копии кода (restore.sh --code, GitHub лежал): своего коммита в main нет
    git(SRC, 'checkout', '-q', '--orphan', 'из-копии')
    git(SRC, 'commit', '-q', '-m', 'Код из копии')
    git(SRC, 'branch', '-q', '-M', 'main')
    check(update()[1] == d3, 'код был из копии, GitHub ожил — сервер вернулся на последний подписанный коммит')
    # чужой переписал историю main (force push)
    git(DEV, 'checkout', '-q', '--orphan', 'другая')
    git(DEV, 'commit', '-q', '-m', 'переписал историю')
    git(DEV, 'push', '-q', '-f', 'origin', 'HEAD:main')
    check(update()[1] == d3, 'историю main переписали — сервер остаётся на своём коде')
    out = open(os.path.join(DIR, 'studio-update.log'), encoding='utf-8').read()
    check(SECRET not in out and 'sig' not in out, 'секрета и подписи в журнале обновлений нет')
shutil.rmtree(W, ignore_errors=True)
db.close()
print('\nИТОГ:', 'всё прошло' if not fails else f'ошибок {fails}')
sys.exit(1 if fails else 0)
