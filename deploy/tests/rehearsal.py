#!/usr/bin/env python3
"""Репетиция аварии на чистой машине (25.12, задача 84; Главный план 4.4): «сервер умер → восстановили из копий → всё работает».

Настоящее здесь всё, кроме ключей: Docker, Postgres, n8n, Студия, сервер монтажа, Caddy с HTTPS, systemd, sshd. Ключи и входы — выдуманные, поэтому
наружу ничего не публикуется. Раз в неделю её сам гоняет GitHub (.github/workflows/restore.yml) на новой виртуальной машине — бесплатно.

  1. Старый сервер: поднимаем студию из deploy/base, заливаем процессы n8n (n8n/живые), выпуски, владельцев, ключ копий.
  2. Копии: настоящий deploy/hostbackup.py → те же файлы, что ночью уходят на Google Диск и в B2.
  3. Авария: контейнеры, тома, /opt/n8n и сам Docker удалены. Остались только файлы копий и пароль.
  4. Восстановление: настоящий deploy/restore.sh, пароль вводится в окно age, как это сделает человек. Время — по шагам.
  5. Проверка: deploy/verify.sh + вход в Студию и n8n прежними паролями, коннектор Claude по прежнему токену, копия с нового сервера, автообновление берёт
     только подписанный код, SSH закрывается на ключ.
  6. Новые версии (deploy/stack.py): n8n «не поднялся» — сам вернулся на прежнюю с прежней базой; поднялся — процессы и вход на месте; Docker обновился.

    sudo REHEARSAL=1 python3 deploy/tests/rehearsal.py [--stand]     — только на одноразовой машине: стирает Docker и /opt/n8n
Итог — таблица в вывод и в сводку GitHub. Код выхода 1, если хоть одна проверка не прошла."""
import argparse
import io
import json
import os
import pty
import secrets
import select
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request

ROOT = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
D = '/opt/n8n'
COPIES = '/root/copies'
PW = 'кот ест суп вечером 2026'            # пароль ключа копий на репетиции — выдуманный
STUDIO_PW, N8N_PW, N8N_MAIL = 'пароль студии 2026', 'Vladelec-n8n-2026', 'alex@example.com'
# что стоит на рабочем сервере (25.12) — с этого репетиция начинает; до чего обновлять — берёт из deploy/docker-compose.override.tmpl, не записано — отсюда
OLD = {'n8n': 'docker.n8n.io/n8nio/n8n:2.49.5', 'caddy': 'caddy:2.11.9', 'postgres': 'postgres:16.16'}
NEW = {'n8n': 'docker.n8n.io/n8nio/n8n:2.50.20'}
OLD_ENGINE, NEW_ENGINE = '29.10.0', '29.10.2'
LIVE_IP, OLD_IP = '194.146.12.84', '192.0.2.10'      # адрес в процессах n8n из репозитория → адрес «старого сервера» (из диапазона для примеров, никому не принадлежит)
rows, notes = [], []
T0 = time.time()


def say(*a):
    print(f'[{time.time() - T0:6.0f} с]', *a, flush=True)


def sh(cmd, check=True, inp=None, timeout=1800, cwd=None, env=None, quiet=True):
    r = subprocess.run(cmd, shell=isinstance(cmd, str), executable='/bin/bash' if isinstance(cmd, str) else None, input=inp, capture_output=True, timeout=timeout, cwd=cwd,
                       env={**os.environ, **(env or {})})
    if check and r.returncode:
        raise SystemExit(f'СБОЙ: {cmd if isinstance(cmd, str) else " ".join(cmd)}\n{r.stdout.decode(errors="replace")[-3000:]}\n{r.stderr.decode(errors="replace")[-3000:]}')
    if not quiet:
        print(r.stdout.decode(errors='replace'), r.stderr.decode(errors='replace'))
    return r


def out(cmd, **k):
    return sh(cmd, **k).stdout.decode(errors='replace').strip()


def dc(*a, inp=None, check=True, timeout=1800):
    return sh(['docker', 'compose', *a], cwd=D, inp=inp, check=check, timeout=timeout)


def ok(cond, text, extra=''):
    rows.append((bool(cond), text))
    say(('✅ ' if cond else '❌ ') + text + ('' if cond or not extra else f'\n      {str(extra)[-1500:]}'))
    return bool(cond)


def studio(code, inp=None):
    """Кусок Python внутри контейнера Студии → последняя строка вывода."""
    r = dc('exec', '-T', 'studio', 'python', '-c', 'from app import db; db.init()\n' + code, inp=inp)
    return r.stdout.decode().strip().splitlines()[-1] if r.stdout.strip() else ''


def wait(fn, sec, what):
    t = time.time()
    while time.time() - t < sec:
        try:
            if fn():
                return True
        except Exception:  # noqa
            pass
        time.sleep(3)
    raise SystemExit(f'СБОЙ: не дождался — {what}')


def http(url, body=None, headers=None, ca=None, method=None):
    """→ (код, тело, заголовки). Без проверки сертификата, если ca не дан."""
    import ssl
    ctx = ssl.create_default_context(cafile=ca) if ca else ssl._create_unverified_context()
    h = {'Content-Type': 'application/json', **(headers or {})}
    req = urllib.request.Request(url, None if body is None else json.dumps(body).encode(), h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30, context=ctx) as r:
            return r.status, r.read().decode(errors='replace'), r.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors='replace'), e.headers


def write(path, text, mode=0o600):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)
    os.chmod(path, mode)


def pins(text, images=None):
    """Образы, закреплённые в docker-compose.override.tmpl: прочитать (images=None) или поставить → новый текст."""
    lines, svc, found = text.split('\n'), '', {}
    out_ = []
    for ln in lines:
        if ln.startswith('  ') and not ln.startswith('   ') and ln.rstrip().endswith(':'):
            svc = ln.strip()[:-1]
            out_.append(ln)
            if images and svc in images:
                out_.append(f'    image: {images[svc]}')
            continue
        if ln.startswith('    image: '):
            found[svc] = ln.split('image: ', 1)[1].split(' #')[0].strip()
            if images and svc in images:
                continue
        out_.append(ln)
    return found if images is None else '\n'.join(out_)


def push(dev, title, sign=True):
    """Правка в «GitHub» репетиции → номер коммита; sign — Студия подписывает его, как после зелёных тестов."""
    sh(f'git -c user.name=r -c user.email=r@r commit -qam "{title}" && git push -q origin HEAD:main', cwd=dev)
    new = out(['git', '-C', dev, 'rev-parse', 'HEAD'])
    if sign:
        studio(f"from app import release, config\nrelease._permit({new!r}, 'forward', 'репетиция', '', 'все зелёные', 'репетиция', config.WORKSPACE)\nprint('ok')")
    return new


def update(env=None):
    """Один проход автообновления — тот же, что запускает таймер."""
    sh('systemctl stop studio-update.timer', check=False)
    wait(lambda: out('systemctl is-active studio-update.service', check=False) in ('inactive', 'failed'), 900, 'автообновление закончилось')
    r = sh('/usr/local/bin/studio-update', check=False, timeout=1800, env=env)
    return r.returncode, out(['git', '-C', D + '/studio-src', 'rev-parse', 'HEAD'])


# ---------- 1. старый сервер ----------
def old_server(ip):
    host = f'{ip}.sslip.io'
    env = {k: secrets.token_hex(16) for k in ('WORKER_KEY', 'MEDIA_TOKEN', 'PG', 'N8N')} | {'SECRET': secrets.token_hex(32), 'MCP': secrets.token_hex(24)}
    say('старый сервер: файлы, база, n8n, Студия')
    base = os.path.join(ROOT, 'deploy', 'base')
    write(D + '/docker-compose.yml', open(base + '/docker-compose.yml').read(), 0o644)
    write(D + '/.env', f'DOMAIN={host}\nN8N_ENCRYPTION_KEY={env["N8N"]}\nPOSTGRES_PASSWORD={env["PG"]}\n', 0o644)
    write(D + '/Caddyfile', open(base + '/Caddyfile').read().replace('__DOMAIN__', host).replace('__MEDIA_TOKEN__', env['MEDIA_TOKEN']), 0o644)
    write(D + '/konveyer-worker/worker.env', f'WORKER_KEY={env["WORKER_KEY"]}\nMEDIA_TOKEN={env["MEDIA_TOKEN"]}\nPUBLIC_BASE=https://media.{host}/m/{env["MEDIA_TOKEN"]}\nSA_FILE=/secrets/sa.json\n')
    write(D + '/konveyer-secrets/sa.json', json.dumps({'type': 'service_account', 'client_email': 'rehearsal@example.com', 'private_key': 'выдуманный'}), 0o644)
    write(D + '/.studio-state', 'WORKER_FROM_GIT=1\nPG_SERVICE=postgres\nPG_USER=bot\nPG_DB=bot_memory\nCOMPOSE_BASE=docker-compose.yml\nOVR=docker-compose.override.yml\n', 0o644)

    def studio_env(key):
        write(D + '/studio.env', f'PGHOST=postgres\nPGPORT=5432\nPGDATABASE=bot_memory\nPGUSER=bot\nPGPASSWORD={env["PG"]}\nN8N_API_URL=http://n8n:5678/api/v1\nN8N_API_KEY={key}\n'
              f'N8N_PUBLIC_URL=https://{host}\nWORKER_URL=http://worker:8080\nWORKER_KEY={env["WORKER_KEY"]}\nSTUDIO_SECRET={env["SECRET"]}\nSTUDIO_MCP_TOKEN={env["MCP"]}\n'
              f'STUDIO_PUBLIC_URL=https://studio.{host}\nMEDIA_PUBLIC_BASE=https://media.{host}/m/{env["MEDIA_TOKEN"]}\nMEDIA_DIR=/data/media\nOWNER_CHAT_ID=\nSETTINGS_SHEET_URL=\n')
    studio_env('пока-нет')
    sh(['git', 'clone', '-q', '/root/hub.git', D + '/studio-src'])
    write(D + '/docker-compose.override.yml', open(D + '/studio-src/deploy/docker-compose.override.tmpl').read().replace('__WORKER_CTX__', './studio-src/worker'), 0o644)
    dc('up', '-d', 'postgres')
    wait(lambda: dc('exec', '-T', 'postgres', 'pg_isready', '-U', 'bot', check=False).returncode == 0, 90, 'Postgres')
    time.sleep(3)
    dc('exec', '-T', 'postgres', 'psql', '-q', '-U', 'bot', '-d', 'bot_memory', inp=open(ROOT + '/worker/schema.sql', 'rb').read())
    dc('build', '-q', 'studio')
    dc('up', '-d', 'studio', 'n8n')
    wait(lambda: 'healthy' in out("docker inspect -f '{{.State.Health.Status}}' $(docker compose ps -q studio)", cwd=D), 150, 'Студия')
    # n8n: входы и процессы из репозитория, владелец, ключ API, включить те же, что включены на сервере
    sh([sys.executable, ROOT + '/n8n/tools/snapshot.py', '--assemble', '/root/w.json'])
    ws, creds = json.loads(open('/root/w.json', encoding='utf-8').read().replace(LIVE_IP, OLD_IP)), {}
    write('/root/w.json', json.dumps(ws, ensure_ascii=False), 0o644)
    for w in ws:
        for n in w['nodes']:
            for t, v in (n.get('credentials') or {}).items():
                if v.get('id'):
                    creds[v['id']] = {'id': v['id'], 'name': v.get('name') or 'вход', 'type': t, 'data': {'репетиция': '1', 'accessToken': '1:x', 'host': 'postgres'}}
    json.dump(list(creds.values()), open('/root/c.json', 'w'), ensure_ascii=False)
    nip = out("docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' $(docker compose ps -q n8n)", cwd=D)
    n8n = f'http://{nip}:5678'
    wait(lambda: http(n8n + '/healthz')[0] == 200 and http(n8n + '/rest/settings')[0] == 200, 240, 'n8n')
    for f, cmd in (('/root/c.json', 'import:credentials'), ('/root/w.json', 'import:workflow')):
        dc('cp', f, 'n8n:/tmp/x.json')
        dc('exec', '-T', '--user', 'root', 'n8n', 'chown', 'node', '/tmp/x.json')
        dc('exec', '-T', 'n8n', 'n8n', cmd, '--input=/tmp/x.json')
    todo = [w['id'] for w in ws if w.get('active')]
    want = len(todo)
    for _ in range(4):
        left = []
        for i in todo:
            t = dc('exec', '-T', 'n8n', 'timeout', '120', 'n8n', 'publish:workflow', f'--id={i}', check=False)
            t = (t.stdout + t.stderr).decode(errors='replace').lower()
            if any(x in t for x in ('failed', 'cannot publish', 'not found', 'no longer exists')):
                left.append(i)
        if not left or left == todo:
            break
        todo = left
    code, body, h = http(n8n + '/rest/owner/setup', {'email': N8N_MAIL, 'firstName': 'Алекс', 'lastName': 'Б', 'password': N8N_PW}, {'browser-id': 'b'})
    cookie = '; '.join(c.split(';')[0] for c in h.get_all('Set-Cookie') or [])
    scopes = ['workflow:create', 'workflow:read', 'workflow:update', 'workflow:list', 'workflow:activate', 'workflow:deactivate', 'credential:list', 'execution:read', 'execution:list']
    code, body, _ = http(n8n + '/rest/api-keys', {'label': 'Студия', 'expiresAt': None, 'scopes': scopes}, {'browser-id': 'b', 'Cookie': cookie})
    try:
        key = json.loads(body)['data']['rawApiKey']
    except (ValueError, KeyError, TypeError):
        raise SystemExit(f'СБОЙ: n8n не дал ключ API ({code}) {body[:300]}')
    studio_env(key)
    dc('up', '-d', 'studio')
    dc('restart', 'n8n')
    wait(lambda: 'healthy' in out("docker inspect -f '{{.State.Health.Status}}' $(docker compose ps -q studio)", cwd=D), 150, 'Студия')
    head = out(['git', '-C', D + '/studio-src', 'rev-parse', 'HEAD'])
    studio('from app import auth, hostbackup, vault, release, config\n'
           f"auth.set_password('alex', {STUDIO_PW!r})\nhostbackup.create_key({PW!r}, 'alex')\nvault.put('apify', 'apify_api_repeticiya_0001', 'alex')\n"
           f"release._permit({head!r}, 'forward', 'репетиция', '', 'все зелёные', 'репетиция', config.WORKSPACE)\n"
           "for i in range(25):\n    db.x(\"INSERT INTO k_episodes (id, mode, direction_id, topic, status) VALUES (%s, 'rec', 'news', %s, 'published')\", (f'news-r{i}', f'Выпуск {i}'))\n"
           "print('ok')")
    facts = {'host': host, 'mcp': env['MCP'], 'workflows': len(ws), 'active': want, 'creds': len(creds), 'head': head,
             'settings': int(studio("print(db.q1(\"SELECT count(*) AS n FROM studio_settings WHERE left(key, 4) <> 'key:'\")['n'])"))}
    say('старый сервер готов:', {k: v for k, v in facts.items() if k != 'mcp'})
    return facts


# ---------- 2. копии ----------
def copies(facts):
    r = sh([sys.executable, '-I', ROOT + '/deploy/hostbackup.py', '--dir', D, '--manual'], check=False)
    rep = json.loads(studio("import json; print(json.dumps(db.get_setting('host:backup_run'), ensure_ascii=False, default=str))"))
    ok(r.returncode == 0 and rep.get('ok'), 'ночная копия на старом сервере сделана без ошибок', rep.get('errors') or r.stdout.decode()[-500:] + r.stderr.decode()[-500:])
    n = rep['steps'].get('n8n_db') or {}
    ok(n.get('workflows') == facts['workflows'] and n.get('active') == facts['active'] and n.get('users') == 1, f'база n8n целиком в копии: процессов {n.get("workflows")}, включено {n.get("active")}, владелец', n)
    tar = dc('exec', '-T', 'studio', 'python', '-c', '''
import datetime as dt, io, sys, tarfile
from app import db, gdrive
db.init()
now = dt.datetime.now(dt.timezone.utc); day = gdrive.day_of(now)
items, notes = gdrive.items_for(day, now)
buf = io.BytesIO()
with tarfile.open(fileobj=buf, mode='w') as tf:
    for it in items:
        b = gdrive.item_bytes(it); ti = tarfile.TarInfo(it['item'] + '__' + it['name']); ti.size = len(b); tf.addfile(ti, io.BytesIO(b))
sys.stdout.buffer.write(buf.getvalue())''').stdout
    shutil.rmtree(COPIES, ignore_errors=True)
    os.makedirs(COPIES)
    f = {}
    with tarfile.open(fileobj=io.BytesIO(tar)) as tf:
        for m in tf.getmembers():
            kind, name = m.name.split('__', 1)
            f[kind] = os.path.join(COPIES, name)
            open(f[kind], 'wb').write(tf.extractfile(m).read())
    ok({'db', 'secrets', 'key', 'code', 'workflows'} <= set(f), 'набор копий как на Google Диске: ' + ', '.join(f'{k} {os.path.getsize(p) // 1024} КБ' for k, p in f.items()))
    s = open(f['secrets'], 'rb').read()
    ok(s.startswith(b'age-encryption.org/v1') and b'STUDIO_SECRET' not in s, 'секреты в наборе зашифрованы')
    return f


# ---------- 3. авария ----------
def disaster():
    say('авария: стираю контейнеры, тома, /opt/n8n и Docker')
    sh('docker compose down -v --timeout 5', cwd=D, check=False)
    sh('docker ps -aq | xargs -r docker rm -f; docker system prune -af --volumes', check=False)
    sh("systemctl stop docker docker.socket containerd; apt-get purge -y -q 'docker*' 'containerd*' 'moby*' runc; apt-get autoremove -y -q", check=False, env={'DEBIAN_FRONTEND': 'noninteractive'})
    for p in (D, '/var/lib/docker', '/var/lib/containerd', '/etc/docker', '/root/w.json', '/root/c.json'):
        shutil.rmtree(p, ignore_errors=True) if os.path.isdir(p) else os.path.exists(p) and os.remove(p)
    sh('rm -f /etc/apt/sources.list.d/docker* /etc/apt/keyrings/docker*; hash -r', check=False)
    ok(not os.path.exists(D) and not shutil.which('docker'), 'машина чистая: ни Docker, ни /opt/n8n')


# ---------- 4. восстановление ----------
def restore(f, ip, extra):
    cmd = ['bash', ROOT + '/deploy/restore.sh', '--key', f['key'], '--secrets', f['secrets'], '--db', f['db'], '--ip', ip, '--tls', 'internal', *extra]
    say('восстановление: ' + ' '.join(os.path.basename(x) for x in cmd[1:]))
    t, log, asked = time.time(), b'', 0
    pid, fd = pty.fork()
    if pid == 0:
        os.environ.update(RESTORE_REPO='/root/hub.git', LC_ALL='C.UTF-8')
        os.execvp(cmd[0], cmd)
    while True:
        if fd in select.select([fd], [], [], 5)[0]:
            try:
                chunk = os.read(fd, 65536)
            except OSError:
                break
            if not chunk:
                break
            log += chunk
            sys.stdout.write(chunk.decode('utf-8', 'replace'))
            sys.stdout.flush()
            if b'passphrase' in log[-300:].lower() and asked == 0:
                time.sleep(0.5)
                os.write(fd, PW.encode() + b'\n')
                asked = 1
        if time.time() - t > 3000:
            os.kill(pid, 9)
            break
    rc = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
    spent = time.time() - t
    text = log.decode('utf-8', 'replace')
    ok(asked == 1 and PW not in text, 'пароль спросили один раз, на экране его нет')
    ok(rc == 0, f'restore.sh прошёл целиком, проверка вся зелёная — {spent / 60:.1f} мин', text[-2500:])
    try:
        notes.append(('Время восстановления по шагам', open(D + '/restore-report.txt').read()))
    except OSError:
        pass
    return text, spent


# ---------- 5. проверка ----------
def after(facts, text, stand):
    ca = '/root/caddy-root.crt'
    open(ca, 'wb').write(dc('exec', '-T', 'caddy', 'cat', '/data/caddy/pki/authorities/local/root.crt').stdout)
    host = facts['host']
    ok('база n8n встала целиком' in text, 'n8n поднялся из своей базы целиком')
    ok('тот, что работал на старом сервере' in text and out(['git', '-C', D + '/studio-src', 'rev-parse', 'HEAD']) == facts['head'], 'код — ровно тот, что работал')
    code, body, _ = http(f'https://{host}/rest/login', {'emailOrLdapLoginId': N8N_MAIL, 'password': N8N_PW}, {'browser-id': 'b'}, ca)
    ok(code == 200 and N8N_MAIL in body, 'вход владельца в n8n — прежний пароль', (code, body[:200]))
    if not stand:
        a = studio(f"import json\nfrom app import n8n\nt = json.dumps(n8n._get('/workflows', {{'limit': 250}})['data'])\nprint(t.count({OLD_IP!r}), t.count({host!r}))")
        ok(a.startswith('0 ') and a != '0 0', f'старый адрес внутри процессов сменился на новый (старых и новых: {a})')
    n = studio("print(db.q1('SELECT count(*) AS n FROM k_episodes')['n'])")
    ok(n == '25', f'выпусков в базе: {n}')
    if stand:
        return
    code, body, _ = http(f'https://studio.{host}/api/login', {'login': 'alex', 'password': STUDIO_PW}, None, ca)
    ok(code == 200, 'вход в Студию — прежний логин и пароль', (code, body[:200]))
    code, body, _ = http(f'https://studio.{host}/mcp/{facts["mcp"]}', {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {}},
                         {'Accept': 'application/json, text/event-stream'}, ca)
    ok(code == 200 and 'deploy_tool' in body, 'коннектор Claude отвечает по прежнему токену', (code, body[:200]))
    # копия с нового сервера
    r = sh([sys.executable, '-I', D + '/studio-src/deploy/hostbackup.py', '--dir', D, '--manual'], check=False)
    ok(r.returncode == 0, 'новый сервер сам делает копии', r.stdout.decode()[-600:])
    chk = studio(f"from app import hostbackup; import json; print(json.dumps(hostbackup.check_password({PW!r}), ensure_ascii=False))")
    ok('"ok": true' in chk, 'копия с нового сервера открывается тем же паролем', chk)
    # автообновление: корень Caddy — в доверенные, иначе самопроверка файервола не откроет сайт
    shutil.copy(ca, '/usr/local/share/ca-certificates/rehearsal.crt')
    sh('update-ca-certificates')

    rc, _ = update()
    rc, _ = update()
    log = open(D + '/studio-update.log', encoding='utf-8').read()
    ok(rc == 0 and 'fail2ban v2' in log and os.path.exists('/etc/ssh/sshd_config.d/00-studio-hardening.conf'), 'защита сервера встала сама: fail2ban, SSH', log[-1500:])
    ok('файервол ufw включён' in log or 'самопроверка прошла' in log, 'файервол включён, самопроверка прошла', [ln for ln in log.splitlines() if 'файервол' in ln])
    # неподписанный код не берётся, подписанный — берётся и собирается
    dev = '/root/dev'
    with open(dev + '/studio/app/config.py', 'a', encoding='utf-8') as fh:
        fh.write('\nREHEARSAL = True\n')
    new = push(dev, 'код без подписи', sign=False)
    ok(update()[1] == facts['head'], 'код без подписи новый сервер не взял')
    studio(f"from app import release, config\nrelease._permit({new!r}, 'forward', 'репетиция', '', 'все зелёные', 'репетиция', config.WORKSPACE)\nprint('ok')")
    got = update()[1]
    wait(lambda: 'healthy' in out("docker inspect -f '{{.State.Health.Status}}' $(docker compose ps -q studio)", cwd=D), 150, 'Студия после обновления')
    ok(got == new and studio('from app import config; print(config.REHEARSAL)') == 'True', 'подписанный — взял, пересобрал Студию, она ответила')


# ---------- 6. новые версии ----------
def upgrade(facts):
    dev, ca, host = '/root/dev', '/root/caddy-root.crt', facts['host']
    tmpl = dev + '/deploy/docker-compose.override.tmpl'
    want = {**NEW, **pins(open(ROOT + '/deploy/docker-compose.override.tmpl').read())}
    write(tmpl, pins(open(tmpl).read(), want), 0o644)
    push(dev, 'новые версии: ' + ', '.join(want.values()))

    def state():
        code, body, _ = http(f'https://{host}/rest/login', {'emailOrLdapLoginId': N8N_MAIL, 'password': N8N_PW}, {'browser-id': 'b'}, ca)
        return (dc('exec', '-T', 'n8n', 'n8n', '--version').stdout.decode().split()[-1], code == 200,
                int(studio("from app import n8n\nprint(len(n8n._get('/workflows', {'active': 'true', 'limit': 250})['data']))")))

    def journal():
        return '\n'.join(ln for ln in open(D + '/studio-update.log', encoding='utf-8').read().splitlines() if any(x in ln for x in ('n8n', 'Docker', 'postgres', 'caddy', 'версии')))[-1800:]
    oldv, newv = OLD['n8n'].rsplit(':', 1)[1], want['n8n'].rsplit(':', 1)[1]
    before = state()
    ok(before == (oldv, True, facts['active']), f'до обновления: n8n {before[0]}, включено {before[2]}', before)
    update({'STUDIO_STACK_FAIL': 'n8n'})
    back = state()
    ok(back == before and 'возвращаю' in journal(), f'n8n {newv} «не поднялся» — сам вернулся на {back[0]}, база и процессы прежние', (back, journal()))
    update()
    ok(state() == before, 'и второй раз ту же версию сам не пробует', journal())
    for f in ('.stack.json', '.stack-ok'):
        if os.path.exists(f'{D}/{f}'):
            os.remove(f'{D}/{f}')
    update()
    now = state()
    ok(now == (newv, True, facts['active']), f'n8n обновлён сам: {before[0]} → {now[0]}, процессы включены, вход прежний', (now, journal()))
    run = json.loads(out('docker compose config --format json', cwd=D))['services']
    ok(all(run[k]['image'] == v for k, v in want.items()), 'в настройках — написанные версии', {k: run[k]['image'] for k in want})
    # движок Docker: ставим прежний, просим новый
    ver = {m.split('|')[1].strip().split('-')[0].split(':')[-1]: m.split('|')[1].strip() for m in out('apt-cache madison docker-ce').splitlines() if '|' in m}
    if OLD_ENGINE in ver and NEW_ENGINE in ver:
        sh(f'apt-get install -y -q --allow-downgrades docker-ce={ver[OLD_ENGINE]} docker-ce-cli={ver[OLD_ENGINE]}', env={'DEBIAN_FRONTEND': 'noninteractive'})
        wait(lambda: sh('docker info', check=False).returncode == 0, 120, 'Docker')
        dc('up', '-d', '--no-build', check=False)
        wait(lambda: 'healthy' in out("docker inspect -f '{{.State.Health.Status}}' $(docker compose ps -q studio)", cwd=D), 200, 'Студия после смены Docker')
        write(dev + '/deploy/docker-engine.txt', NEW_ENGINE + '\n', 0o644)
        push(dev, 'Docker ' + NEW_ENGINE)
        update()
        v = out("docker version --format '{{.Server.Version}}'")
        ok(v == NEW_ENGINE and state() == now, f'Docker обновлён сам: {OLD_ENGINE} → {v}, контейнеры поднялись', journal())
    else:
        say('движок Docker: таких версий в репозитории нет, пропускаю', list(ver)[:6])
    r = sh(['bash', D + '/studio-src/deploy/verify.sh', '--dir', D, '--tls', 'internal'], check=False)
    ok(r.returncode == 0, 'после всех обновлений проверка сервера — вся зелёная', r.stdout.decode()[-1800:])


def ssh_keys():
    """SSH только по ключу — на настоящем systemd и sshd Ubuntu 24.04 (там ssh.socket)."""
    sh('apt-get install -y -q openssh-server', env={'DEBIAN_FRONTEND': 'noninteractive'})
    sh('systemctl enable --now ssh.socket; systemctl start ssh', check=False)
    write('/etc/ssh/sshd_config.d/50-provider.conf', 'PasswordAuthentication yes\nPermitRootLogin yes\n', 0o644)     # как у провайдера
    sh('systemctl restart ssh')
    os.makedirs('/root/k', exist_ok=True)
    sh('rm -f /root/k/id*; ssh-keygen -q -t ed25519 -N "" -C телефон -f /root/k/id')
    shutil.copy('/root/k/id.pub', '/root/k/authorized_keys')
    probe = "ssh -F /dev/null -o BatchMode=yes -o PubkeyAuthentication=no -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null root@127.0.0.1 true 2>&1 | grep -o 'Permission denied (.*)'"
    run = lambda: out([sys.executable, '-I', ROOT + '/deploy/ssh_keys.py', '--dir', D, '--keys', '/root/k/authorized_keys'], check=False)  # noqa: E731
    before, a = out(probe, check=False), run()
    b = run()
    login = sh('ssh -F /dev/null -i /root/k/id -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null root@127.0.0.1 echo вошёл', check=False)
    time.sleep(2)
    c = run()
    later = out(probe, check=False)
    ok('password' in before and 'принят' in a and 'только по ключу' not in b, 'SSH: ключ добавлен, пароль ещё работает', (before, a, b))
    ok('вошёл' in login.stdout.decode() and 'только по ключу' in c and later == 'Permission denied (publickey)', 'SSH: вошли ключом — сервер сам закрыл пароль', (login.stderr.decode()[-300:], c, later))
    sh('systemctl restart ssh.socket ssh', check=False)
    again = sh('ssh -F /dev/null -i /root/k/id -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null root@127.0.0.1 echo вошёл', check=False)
    ok('вошёл' in again.stdout.decode() and out(probe, check=False) == 'Permission denied (publickey)', 'SSH: после перезапуска — то же')


def summary():
    bad = [t for good, t in rows if not good]
    lines = [f'### Репетиция восстановления: {"✅ всё прошло" if not bad else f"❌ не прошло {len(bad)} из {len(rows)}"} · {(time.time() - T0) / 60:.0f} мин', '', '| | Проверка |', '|---|---|',
             *(f'| {"✅" if g else "❌"} | {t} |' for g, t in rows)]
    for title, body in notes:
        lines += ['', f'**{title}**', '', '```', body.strip(), '```']
    text = '\n'.join(lines)
    print('\n' + text)
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as f:
            f.write(text + '\n')
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--stand', action='store_true', help='восстановить пробный стенд (процессы выключены)')
    a = ap.parse_args()
    if os.geteuid() != 0 or os.environ.get('REHEARSAL') != '1' or os.path.exists(D):
        raise SystemExit('Только на одноразовой машине: от root, REHEARSAL=1, без /opt/n8n. На рабочем сервере не запускать.')
    os.environ['HOME'] = '/root'
    ip = out('hostname -I').split()[0]
    # «GitHub» репетиции: main = тот код, что проверяем
    shutil.rmtree('/root/hub.git', ignore_errors=True)
    sh(['git', 'config', '--global', '--add', 'safe.directory', '*'])
    sh(f'git clone -q --bare {ROOT} /root/hub.git && git -C /root/hub.git update-ref refs/heads/main $(git -C {ROOT} rev-parse HEAD) && git -C /root/hub.git symbolic-ref HEAD refs/heads/main')
    dev = '/root/dev'      # отсюда репетиция «пушит на GitHub»; первым — версии, которые стоят на рабочем сервере
    shutil.rmtree(dev, ignore_errors=True)
    sh(['git', 'clone', '-q', '/root/hub.git', dev])
    write(dev + '/deploy/docker-compose.override.tmpl', pins(open(dev + '/deploy/docker-compose.override.tmpl').read(), OLD), 0o644)
    write(dev + '/deploy/docker-engine.txt', OLD_ENGINE + '\n', 0o644)
    push(dev, 'репетиция: версии рабочего сервера', sign=False)
    facts = old_server(OLD_IP)
    facts['host'] = f'{ip}.sslip.io'
    f = copies(facts)
    disaster()
    text, _ = restore(f, ip, ['--stand'] if a.stand else [])
    after(facts, text, a.stand)
    if not a.stand:
        upgrade(facts)
        ssh_keys()
    sys.exit(summary())


if __name__ == '__main__':
    try:
        main()
    except SystemExit as e:
        if isinstance(e.code, str):
            print(e.code)
            rows.append((False, e.code.splitlines()[0][:200]))
            sys.exit(summary() or 1)
        raise
