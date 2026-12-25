"""Закреплённые версии (deploy/stack.py, 25.12, задача 84) на подставном docker: ждёт свободного часа; переводит по одному; n8n — копия базы, проверка,
откат вместе с базой; не вышло — второй раз ту же версию не пробует; старее не ставит; старые копии убирает. С настоящим Docker — deploy/tests/rehearsal.py.
База не нужна."""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.realpath(os.path.join(HERE, '..', '..'))
BAD = []


def check(cond, text, extra=''):
    print(('  ок  ' if cond else '  НЕТ ') + text + ('' if cond else f'   {str(extra)[:900]}'))
    if not cond:
        BAD.append(text)


T = tempfile.mkdtemp(prefix='stack_')
D, N, BIN = T + '/n8n', T + '/vol', T + '/bin'
for x in (D, N, BIN):
    os.makedirs(x)
S = T + '/state.json'
FAKE = r'''#!/usr/bin/env python3
import json, os, re, sqlite3, sys
S = %(S)r; N = %(N)r
st = json.load(open(S)); a = sys.argv[1:]; st['log'].append(' '.join(a)[:200])
def out(x='', rc=0):
    json.dump(st, open(S, 'w'))
    print(x) if x != '' else None
    sys.exit(rc)
files = []
if a[0] == 'compose':
    a = a[1:]
    while a and a[0] == '-f':
        files.append(a[1]); a = a[2:]
    c = a[0]
    if c == 'config':
        out(json.dumps({'services': {**{k: {'image': v} for k, v in st['want'].items()}, 'studio': {'build': {}}}}))
    if c == 'ps':
        out('cid-' + a[-1] if a[-1] in st['run'] else '')
    if c == 'pull':
        out('нет такого образа' if st.get('nopull') == st['want'][a[-1]] else '', 1 if st.get('nopull') == st['want'][a[-1]] else 0)
    if c in ('stop', 'start'):
        if a[-1] in st['run']: st['up'][a[-1]] = c == 'start'
        out()
    if c == 'up':
        svc = a[-1]; img = st['want'][svc]
        for f in files:
            if f.endswith('studio-stack-back.yml'): img = json.load(open(f))['services'][svc]['image']
        if svc == 'n8n' and img not in (st['run'][svc], 'n8n:latest'):      # новая версия переделывает базу под себя, как настоящая
            con = sqlite3.connect(N + '/database.sqlite'); con.execute('CREATE TABLE IF NOT EXISTS "m_%%s" (x)' %% re.sub(r'\W', '_', img)); con.commit(); con.close()
        st['run'][svc] = img; st['up'][svc] = True; out()
    if c == 'exec':
        svc, cmd = a[2], a[3:]
        if svc == 'postgres':
            q = sys.stdin.read()
            out('1' if q.strip() == 'SELECT 1;' else str(st['busy']) if "'rendering'" in q else str(st['published']))
        if svc == 'worker': out(str(st['jobs']))
        if svc == 'n8n': out((st['run']['n8n'].split(':')[1] if ':2' in st['run']['n8n'] else '2.49.5'))
        if 'workflows?active' in cmd[-1]:
            con = sqlite3.connect('file:' + N + '/database.sqlite?mode=ro', uri=True); n = con.execute('SELECT count(*) FROM workflow_entity WHERE active').fetchone()[0]
            tabs = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE name LIKE 'm_%%'")]; con.close()
            alive = st['up'].get('n8n') and st['run']['n8n'] not in st['broken'] and (tabs == [] or st['run']['n8n'] != 'n8n:latest')      # старая на переделанной базе не встаёт
            out(str(n) if alive else 'не отвечает', 0 if alive else 1)
        dead = 'rsshub' in cmd[-1] and st['run']['rsshub'] in st['broken']
        out('', 1 if dead else 0)
if a[0] == 'inspect':
    f, svc = a[2], a[3].replace('cid-', '')
    if 'Mounts' in f: out(N)
    if 'Labels' in f: out(','.join([%(D)r + '/docker-compose.yml', %(D)r + '/docker-compose.override.yml']))
    out('%%s|sha256:%%s|running' %% (st['run'][svc], st['run'][svc].replace(':', '_')))
if a[0] == 'version': out(st['engine'])
out()
''' % {'S': S, 'N': N, 'D': D}
open(BIN + '/docker', 'w').write(FAKE)
open(BIN + '/curl', 'w').write('#!/bin/sh\nprintf 200\n')
for f in ('docker', 'curl'):
    os.chmod(f'{BIN}/{f}', 0o755)
open(D + '/docker-compose.yml', 'w').write('services: {}\n')
open(D + '/docker-compose.override.yml', 'w').write('services: {}\n')
open(D + '/Caddyfile', 'w').write('1.2.3.4.sslip.io {\n}\nstudio.1.2.3.4.sslip.io {\n}\n')
OLD = {'n8n': 'n8n:latest', 'postgres': 'postgres:16', 'caddy': 'caddy:2', 'rsshub': 'rsshub:latest'}


def n8n_base(active=32):
    for f in os.listdir(N):
        os.remove(f'{N}/{f}')
    con = sqlite3.connect(N + '/database.sqlite')
    con.execute('CREATE TABLE workflow_entity (id, active)')
    con.executemany('INSERT INTO workflow_entity VALUES (?, ?)', [(i, i < active) for i in range(33)])
    con.commit()
    con.close()


def tables():
    con = sqlite3.connect(N + '/database.sqlite')
    r = [x[0] for x in con.execute("SELECT name FROM sqlite_master WHERE name LIKE 'm\\_%' ESCAPE '\\'")]
    con.close()
    return r


def state(**k):
    st = json.load(open(S)) if os.path.exists(S) else {'run': dict(OLD), 'up': dict.fromkeys(OLD, True), 'want': dict(OLD), 'busy': 0, 'jobs': 0, 'published': 1, 'broken': [], 'engine': '29.10.0', 'log': []}
    st.update(k)
    json.dump(st, open(S, 'w'))
    return st


TOLD = []      # что ушло Студии


def run(*a, **env):
    r = subprocess.run([sys.executable, '-I', ROOT + '/deploy/stack.py', '--dir', D, *a], capture_output=True, text=True, timeout=300,
                       env={**os.environ, 'PATH': BIN + ':' + os.environ['PATH'], 'STUDIO_STACK_WAIT': '6', **env})
    st = json.load(open(S))
    log, st['log'] = st['log'], []
    json.dump(st, open(S, 'w'))
    lines = (r.stdout + r.stderr).splitlines()
    TOLD.extend(json.loads(x[6:]) for x in lines if x.startswith('STATE:'))
    return '\n'.join(x for x in lines if not x.startswith('STATE:')), st, log


def reset(*names):
    for f in names or ('.stack.json', '.stack-ok'):
        if os.path.exists(f'{D}/{f}'):
            os.remove(f'{D}/{f}')


NEW = {'n8n': 'n8n:2.50.20', 'postgres': 'postgres:16.16', 'caddy': 'caddy:2.11.9', 'rsshub': 'rsshub@sha256:' + 'a' * 64}
n8n_base()
state()
out, st, log = run('--stamp', 'aaa')
check(out == '' and st['run'] == OLD and open(D + '/.stack-ok').read() == 'aaa' and not any(' up ' in f' {x} ' or 'pull' in x for x in log), 'всё как написано — ничего не трогает, отметка стоит', (out, log))
state(want=NEW, busy=1)
out, st, log = run('--stamp', 'bbb')
check(TOLD[-1]['wait'].startswith('идёт монтаж') and TOLD[-1]['want']['n8n'] == 'n8n:2.50.20', 'Студия знает, чего ждём', TOLD[-1:])
check('версии ждут свободного часа' in out and 'идёт монтаж' in out and st['run'] == OLD and open(D + '/.stack-ok').read() == 'aaa', 'идёт монтаж — ждёт, отметку не ставит', out)
out2, *_ = run('--stamp', 'bbb')
check(out2 == '', 'и не пишет об этом в журнал каждые две минуты', out2)
state(busy=0, jobs=2)
check('сервер монтажа занят' in run('--stamp', 'bbb')[0], 'сервер монтажа занят — тоже ждёт')
state(jobs=0, broken=['n8n:2.50.20'])
out, st, log = run('--stamp', 'bbb')
check(st['run'] == {**NEW, 'n8n': 'n8n:latest'} and 'прежняя версия вернулась' in out, 'n8n не поднялся — вернулся прежний, остальные перешли', (out, st['run']))
check(tables() == [] and [x for x in os.listdir(D) if x.startswith('backup-n8n-2.49.5-')], 'база n8n — та, что была до обновления; копия лежит рядом', (tables(), os.listdir(D)))
check(TOLD[-1]['failed'] == {'n8n': 'n8n:2.50.20'}, 'Студия знает, что не вышло', TOLD[-1:])
check('SAY:⚠️ n8n: обновление до n8n:2.50.20 не прошло' in out and open(D + '/.stack-ok').read() == 'bbb', 'сказал в Telegram', out)
order = [x.split()[-1] for x in log if x.startswith('compose') and ' up ' in f' {x} ']
check(order[:4] == ['rsshub', 'caddy', 'postgres', 'n8n'], 'порядок: от безобидного к главному', order)
stop, copy_, up = [next(i for i, x in enumerate(log) if k in x) for k in ('stop -t 90 n8n', 'stop -t 90 n8n', 'up -d --no-deps --no-build n8n')]
pull = next(i for i, x in enumerate(log) if x == 'compose pull -q n8n')
check(pull < stop < up, 'сначала скачал, потом остановил', log)
out, st, log = run('--stamp', 'ccc')
check(st['run']['n8n'] == 'n8n:latest' and not any('stop' in x for x in log), 'ту же версию второй раз сам не пробует', (out, log))
reset()
state(broken=[])
out, st, log = run('--stamp', 'ddd')
check(st['run'] == NEW and 'SAY:✅ n8n обновлён: 2.49.5 → 2.50.20. Процессов включено 32' in out and tables() == ['m_n8n_2_50_20'], 'исправная версия встала, процессов столько же, сказал', (out, st['run'], tables()))
h = json.load(open(D + '/.stack.json'))['history']
check(h[0]['service'] == 'n8n' and h[0]['from'] == 'n8n:latest' and h[0]['to'] == 'n8n:2.50.20', 'в истории — с какой на какую', h)
state(want={**NEW, 'n8n': 'n8n:2.49.5'})
out, st, _ = run()
check(st['run']['n8n'] == 'n8n:2.50.20' and 'написано старее' in out, 'назад n8n сам не ставит: база уже новая', out)
state(want={**NEW, 'caddy': 'caddy:9'}, nopull='caddy:9')
out, st, log = run()
check(st['run']['caddy'] == NEW['caddy'] and 'образ не скачался' in out and not any('stop' in x for x in log), 'образ не скачался — сервис не останавливал', out)
state(want=NEW, nopull=None)
out, st, log = run('--engine', '29.9.9')
check(not any('apt' in x for x in log) and out == '', 'Docker новее написанного — не трогает', out)
old = D + '/backup-n8n-2.49.5-20261201-0300'
os.makedirs(old)
os.utime(old, (time.time() - 9 * 86400,) * 2)
fresh = [x for x in os.listdir(D) if x.startswith('backup-n8n-') and not x.endswith('20261201-0300')]
out, *_ = run()
check(not os.path.exists(old) and fresh and all(os.path.exists(f'{D}/{x}') for x in fresh), 'копия старше недели убрана, свежая на месте', os.listdir(D))
shutil.rmtree(T, ignore_errors=True)
print('ИТОГ:', 'всё прошло' if not BAD else 'НЕ ПРОШЛО: ' + '; '.join(BAD))
sys.exit(1 if BAD else 0)
