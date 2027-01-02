#!/usr/bin/env python3
"""Опись сервера (Главный план, пункт 4.1, 18.12): что стоит на сервере — только чтение, без секретов.

Запускает deploy/update.sh: раз в 6 часов и сразу после смены этого файла (копией в /tmp, от root, с ограничением
времени — сбой описи не мешает обновлениям). На сервере ничего не меняет: только смотрит (docker, systemctl, ss, sshd -T,
файлы в /opt/n8n) и пишет итог одной строкой в базу Студии — studio_settings 'host:inventory'.
Дальше: Студия → MCP server_inventory → docs/АРХИТЕКТУРА.md. Ночная копия базы уносит последнюю опись с собой,
поэтому, если сервер умрёт, в копии из Telegram будет видно, что на нём стояло.

Без секретов:
- у переменных окружения — только имена (значение — лишь у безопасного списка SAFE_VALUES: адреса, имена баз, режимы);
- из файлов (studio.env, worker.env, konveyer-secrets, Caddyfile) — имена, размеры, права и даты, а не содержимое;
- в строках cron, служб, команд контейнеров, Caddyfile и журнала обновлений всё похожее на пароль, ключ или токен
  заменяется на «<скрыто>» (scrub ниже), и так ещё раз — по всей описи перед записью.

Вручную на сервере (из /opt/n8n):  python3 studio-src/deploy/inventory.py --print   (только показать, в базу не писать)
Проверка без сервера:               python3 deploy/inventory.py --selftest
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import socket
import stat
import subprocess
import sys
import time
from urllib.parse import urlsplit

HIDE = '<скрыто>'
VERSION = 1
# значения, которые можно показывать: адреса, имена баз и пользователей, режимы и пути — не ключи и не пароли
SAFE_VALUES = {
    'DB_TYPE', 'DB_POSTGRESDB_HOST', 'DB_POSTGRESDB_PORT', 'DB_POSTGRESDB_DATABASE', 'DB_POSTGRESDB_SCHEMA', 'DB_POSTGRESDB_USER',
    'N8N_HOST', 'N8N_PORT', 'N8N_PROTOCOL', 'N8N_PATH', 'WEBHOOK_URL', 'N8N_EDITOR_BASE_URL', 'N8N_USER_FOLDER',
    'GENERIC_TIMEZONE', 'TZ', 'NODE_ENV', 'N8N_VERSION', 'N8N_RELEASE_TYPE', 'N8N_DEFAULT_BINARY_DATA_MODE', 'N8N_RESTRICT_FILE_ACCESS_TO',
    'EXECUTIONS_MODE', 'EXECUTIONS_DATA_PRUNE', 'EXECUTIONS_DATA_MAX_AGE', 'EXECUTIONS_DATA_PRUNE_MAX_COUNT',
    'EXECUTIONS_DATA_SAVE_ON_SUCCESS', 'EXECUTIONS_DATA_SAVE_ON_ERROR', 'EXECUTIONS_TIMEOUT', 'EXECUTIONS_TIMEOUT_MAX',
    'N8N_RUNNERS_ENABLED', 'N8N_RUNNERS_MODE', 'N8N_LOG_LEVEL', 'N8N_DIAGNOSTICS_ENABLED', 'N8N_PERSONALIZATION_ENABLED',
    'N8N_SECURE_COOKIE', 'N8N_BLOCK_ENV_ACCESS_IN_NODE', 'N8N_COMMUNITY_PACKAGES_ENABLED', 'N8N_ENFORCE_SETTINGS_FILE_PERMISSIONS',
    'N8N_PROXY_HOPS', 'N8N_PAYLOAD_SIZE_MAX', 'N8N_METRICS', 'N8N_PUBLIC_API_DISABLED', 'N8N_BASIC_AUTH_ACTIVE',
    'N8N_USER_MANAGEMENT_DISABLED', 'NODE_FUNCTION_ALLOW_BUILTIN', 'NODE_FUNCTION_ALLOW_EXTERNAL', 'QUEUE_BULL_REDIS_HOST',
    'PGHOST', 'PGPORT', 'PGDATABASE', 'PGUSER', 'POSTGRES_USER', 'POSTGRES_DB', 'N8N_API_URL', 'N8N_PUBLIC_URL', 'WORKER_URL',
    'STUDIO_PUBLIC_URL', 'MEDIA_DIR', 'CACHE_TYPE', 'PORT', 'HOST', 'LANG', 'LC_ALL', 'PYTHONUNBUFFERED', 'DOMAIN', 'SA_FILE',
    'PATH', 'HOME', 'PGDATA', 'PG_VERSION', 'PG_MAJOR', 'GOSU_VERSION', 'NODE_VERSION', 'YARN_VERSION', 'PYTHON_VERSION', 'CADDY_VERSION',
}  # MEDIA_PUBLIC_BASE / PUBLIC_BASE — нет: в адресе медиа токен доступа (/m/<токен>)
SSHD_KEYS = ('port', 'permitrootlogin', 'passwordauthentication', 'pubkeyauthentication', 'kbdinteractiveauthentication',
             'challengeresponseauthentication', 'permitemptypasswords', 'maxauthtries', 'x11forwarding', 'allowusers', 'allowgroups',
             'authenticationmethods', 'usepam')

# ---------- секреты: всё похожее на пароль, ключ или токен → <скрыто> ----------
_SECRET_WORD = r'(?:pass(?:word|wd|phrase)?|pwd|token|secret|api[_-]?key|apikey|private[_-]?key|access[_-]?key|auth[_-]?key|credentials?)'
_SUBS = [
    # пароль в адресе: postgres://user:pass@host → postgres://<скрыто>@host
    (re.compile(r'([a-z][a-z0-9+.-]*://)[^/\s:@]+:[^/\s@]*@', re.I), r'\1' + HIDE + '@'),
    # параметры адреса ?token=… &key=…
    (re.compile(r'([?&](?:token|key|secret|password|pass|sig|signature|access_token|api_key|apikey|auth)=)[^&\s"\']+', re.I), r'\1' + HIDE),
    # ИМЯ=значение, имя: значение, где в имени password / token / secret / api_key …
    (re.compile(r'([\w.-]*' + _SECRET_WORD + r'[\w.-]*)(\s*[=:]\s*)("[^"]*"|\'[^\']*\'|[^\s,;&\'"]+)', re.I), r'\1\2' + HIDE),
    # ключи командной строки: --password X, --api-key=X, --requirepass X
    (re.compile(r'(--?[\w-]*(?:pass(?:word)?|token|secret|key)[\w-]*)(\s+|=)(?!-)(\S+)', re.I), r'\1\2' + HIDE),
    # заголовки Authorization: Bearer … / Basic …
    (re.compile(r'\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}', re.I), r'\1 ' + HIDE),
    # хэши паролей bcrypt (basic_auth в Caddyfile)
    (re.compile(r'\$2[aby]?\$\d{2}\$[./A-Za-z0-9]{53}'), HIDE),
    # JWT
    (re.compile(r'eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}'), HIDE),
    # известные виды ключей: Anthropic, OpenAI, Google, GitHub, Slack, бот Telegram
    (re.compile(r'\b(?:sk-ant-[A-Za-z0-9_-]{10,}|sk-[A-Za-z0-9_-]{20,}|AIza[0-9A-Za-z_-]{30,}|gh[pousr]_[A-Za-z0-9]{30,}|xox[abprs]-[A-Za-z0-9-]{10,})'), HIDE),
    (re.compile(r'\b\d{8,10}:[A-Za-z0-9_-]{30,}\b'), HIDE),
    # любой длинный «случайный» кусок: 32+ знаков из букв и цифр вместе (hex-ключи, base64) — без «/», чтобы пути не трогать
    # (отпечаток образа sha256:… — не секрет: по нему восстановление берёт тот же образ, 25.12)
    (re.compile(r'(?<!sha256:)(?<![A-Za-z0-9_+/=-])(?=[A-Za-z0-9_+=-]*\d)(?=[A-Za-z0-9_+=-]*[A-Za-z])[A-Za-z0-9_+=-]{32,}(?![A-Za-z0-9_+/=-])'), HIDE),
]


def scrub(s, masks=()):
    """Строка без секретов: пароль, ключ, токен, хэш → <скрыто>; masks — известные значения секретов сервера. Не строка — как есть."""
    if not isinstance(s, str):
        return s
    s = s.replace('\x00', '')
    for m in masks:
        if m in s:
            s = s.replace(m, HIDE)
    for rx, rep in _SUBS:
        s = rx.sub(rep, s)
    return s


def scrub_all(obj, masks=(), depth=0):
    """Вся опись перед записью: каждая строка (и ключи словарей) — через scrub."""
    if depth > 30:
        return None
    if isinstance(obj, dict):
        return {scrub(str(k), masks): scrub_all(v, masks, depth + 1) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [scrub_all(v, masks, depth + 1) for v in obj]
    return scrub(obj, masks)


def known_secrets(env_items):
    """Значения переменных (кроме SAFE_VALUES) длиной от 8 знаков и случайные куски адресов в них (токен медиа /m/<токен>) —
    чтобы такое значение, встретившись в Caddyfile, cron или журнале, тоже стало <скрыто>. Сами значения в опись не пишутся."""
    out = set()
    for it in env_items:
        name, _, val = str(it).partition('=')
        val = val.strip().strip('"\'')
        if name.strip() in SAFE_VALUES or len(val) < 8:
            continue
        if '://' in val:   # адрес: имя сервера открытое, прячем пароль и случайные куски пути и параметров (токен медиа)
            try:
                u = urlsplit(val)
            except ValueError:
                out.add(val)
                continue
            if u.password:
                out.add(u.password)
            for part in re.split(r'[/?&=#;:@]', u.path + '?' + u.query):
                if len(part) >= 12 and re.search(r'\d', part) and re.search(r'[A-Za-z]', part):
                    out.add(part)
            continue
        if re.match(r'^/[\w./:-]*$', val) and not re.search(r'[A-Za-z0-9]{20,}', val):
            continue   # обычный путь (/data/state, PATH)
        if re.match(r'^\d+(\.\d+)+([-+~._][\w.+~-]*)?$', val):
            continue   # версия (16.16-1.pgdg120+1)
        out.add(val)
    return sorted(out, key=len, reverse=True)


def env_file_items(path):
    """NAME=value из файла переменных — только для known_secrets (маска), наружу не идут."""
    items = []
    for line in (_read(path) or '').splitlines():
        s = line.strip()
        if s and not s.startswith('#'):
            items.append(s[7:].lstrip() if s.startswith('export ') else s)
    return items


def env_pairs(items):
    """['NAME=value', …] → {'names': [...], 'values': {только SAFE_VALUES}} — значения остальных не берём."""
    names, values = [], {}
    for it in items or []:
        name, _, val = str(it).partition('=')
        name = name.strip()
        if not re.match(r'^[A-Za-z_][A-Za-z0-9_.-]*$', name):
            continue
        names.append(name)
        if name in SAFE_VALUES:
            values[name] = scrub(val)
    return {'names': sorted(set(names)), 'values': values}


def env_file(path):
    """Файл переменных (studio.env, worker.env, .env): имена, пустые (без значения), права, размер, дата. Значения не читаем наружу."""
    try:
        st = os.stat(path)
    except OSError:
        return {'path': path, 'exists': False}
    names, empty = [], []
    try:
        with open(path, errors='replace') as f:
            for line in f:
                s = line.strip()
                if not s or s.startswith('#'):
                    continue
                if s.startswith('export '):
                    s = s[7:].lstrip()
                m = re.match(r'([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$', s)
                if not m:
                    continue
                names.append(m.group(1))
                if not m.group(2).strip().strip('"\''):
                    empty.append(m.group(1))
    except OSError as e:
        return {'path': path, 'exists': True, 'error': e.__class__.__name__}
    return {'path': path, 'exists': True, 'mode': oct(stat.S_IMODE(st.st_mode))[2:], 'bytes': st.st_size,
            'mtime': _iso(st.st_mtime), 'names': names, 'empty': empty}


# ---------- запуск команд ----------
def run(cmd, timeout=30, cwd=None, inp=None):
    """(код, stdout). Нет команды — 127, не успела — 124. Никогда не бросает."""
    try:
        r = subprocess.run(cmd, cwd=cwd, input=inp, capture_output=True, text=True, timeout=timeout, errors='replace')
        return r.returncode, r.stdout
    except FileNotFoundError:
        return 127, ''
    except subprocess.TimeoutExpired:
        return 124, ''
    except OSError:
        return 126, ''


def _iso(ts):
    try:
        return dt.datetime.fromtimestamp(float(ts), dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    except (TypeError, ValueError, OSError):
        return None


def _read(path, limit=200000):
    try:
        with open(path, errors='replace') as f:
            return f.read(limit)
    except OSError:
        return None


def _lines(text, limit=200):
    return [ln for ln in (text or '').splitlines() if ln.strip()][:limit]


def _jsonl(text):
    out = []
    for ln in (text or '').splitlines():
        ln = ln.strip()
        if ln:
            try:
                out.append(json.loads(ln))
            except ValueError:
                pass
    return out


def _short(img_id):
    s = str(img_id or '')
    return s.split(':', 1)[-1][:12]


def _gb(b):
    try:
        return round(float(b) / 1073741824.0, 2)
    except (TypeError, ValueError):
        return None


# ---------- разделы описи ----------
def sec_host(a):
    out = {'hostname': socket.gethostname()}
    osr = _read('/etc/os-release') or ''
    m = re.search(r'^PRETTY_NAME="?([^"\n]*)', osr, re.M)
    out['os'] = m.group(1) if m else None
    u = os.uname()
    out['kernel'], out['arch'] = u.release, u.machine
    try:
        out['uptime_days'] = round(float((_read('/proc/uptime') or '0').split()[0]) / 86400.0, 1)
    except (ValueError, IndexError):
        pass
    out['cpus'] = os.cpu_count()
    m = re.search(r'^model name\s*:\s*(.+)$', _read('/proc/cpuinfo', 50000) or '', re.M)
    out['cpu_model'] = m.group(1).strip() if m else None
    mem = {}
    for ln in (_read('/proc/meminfo') or '').splitlines():
        k, _, v = ln.partition(':')
        if k in ('MemTotal', 'MemAvailable', 'SwapTotal', 'SwapFree'):
            try:
                mem[k] = int(v.split()[0]) * 1024
            except (ValueError, IndexError):
                pass
    out['mem_gb'] = {'total': _gb(mem.get('MemTotal')), 'available': _gb(mem.get('MemAvailable')),
                     'swap_total': _gb(mem.get('SwapTotal')), 'swap_free': _gb(mem.get('SwapFree'))}
    # подсказка, у кого арендован сервер (Hetzner, netcup, Contabo… пишут себя сюда)
    out['machine'] = {k: (_read('/sys/class/dmi/id/' + k) or '').strip() or None for k in ('sys_vendor', 'product_name', 'board_vendor', 'chassis_vendor')}
    rc, tz = run(['timedatectl', 'show', '-p', 'Timezone', '--value'], 10)
    out['timezone'] = tz.strip() if rc == 0 and tz.strip() else (_read('/etc/timezone') or '').strip() or None
    rc, ntp = run(['timedatectl', 'show', '-p', 'NTPSynchronized', '--value'], 10)
    out['ntp_synced'] = ntp.strip() if rc == 0 else None
    rc, df = run(['df', '-B1', '-T', '-x', 'tmpfs', '-x', 'devtmpfs', '-x', 'overlay', '-x', 'squashfs', '-x', 'efivarfs'], 20)
    disks = []
    for ln in _lines(df)[1:]:
        p = ln.split()
        if len(p) >= 7:
            disks.append({'mount': p[6], 'fs': p[1], 'device': p[0], 'size_gb': _gb(p[2]), 'used_gb': _gb(p[3]), 'free_gb': _gb(p[4])})
    out['disks'] = disks
    rc, ip = run(['ip', '-o', '-4', 'addr', 'show', 'scope', 'global'], 10)
    out['ipv4'] = [{'iface': p[1], 'addr': p[3]} for p in (ln.split() for ln in _lines(ip)) if len(p) > 3 and not p[1].startswith(('docker', 'br-', 'veth'))]
    return out


def _inspect_containers():
    rc, ids = run(['docker', 'ps', '-aq'], 20)
    ids = ids.split()
    if rc != 0 or not ids:
        return []
    rc, js = run(['docker', 'inspect'] + ids, 60)
    try:
        return json.loads(js) if rc == 0 else []
    except ValueError:
        return []


def sec_docker(a, ctx):
    out = {}
    rc, v = run(['docker', 'version', '--format', '{{.Server.Version}}'], 20)
    out['version'] = v.strip() if rc == 0 else None
    rc, v = run(['docker', 'compose', 'version', '--short'], 20)
    out['compose_version'] = v.strip() if rc == 0 else None
    rc, info = run(['docker', 'info', '--format', '{{.DockerRootDir}}|{{.Driver}}|{{.LoggingDriver}}|{{.CgroupVersion}}|{{.LiveRestoreEnabled}}'], 30)
    p = info.strip().split('|')
    if rc == 0 and len(p) == 5:
        out['root_dir'], out['storage_driver'], out['logging_driver'], out['cgroup'], out['live_restore'] = p
    dj = _read('/etc/docker/daemon.json')
    if dj is not None:
        try:
            out['daemon_json'] = json.loads(dj)
        except ValueError:
            out['daemon_json'] = 'не JSON'
    cons = []
    for c in ctx['containers']:
        cfg, hc, stt = c.get('Config') or {}, c.get('HostConfig') or {}, c.get('State') or {}
        labels = cfg.get('Labels') or {}
        ports = []
        for cport, binds in (hc.get('PortBindings') or {}).items():
            for b in binds or []:
                ports.append({'container': cport, 'host_ip': b.get('HostIp') or '0.0.0.0', 'host_port': b.get('HostPort')})
        cmd = ' '.join(str(x) for x in (cfg.get('Entrypoint') or []) + (cfg.get('Cmd') or []))
        cons.append({
            'name': str(c.get('Name') or '').lstrip('/'),
            'service': labels.get('com.docker.compose.service'),
            'project': labels.get('com.docker.compose.project'),
            'image': cfg.get('Image'), 'image_id': _short(c.get('Image')),
            'image_version': labels.get('org.opencontainers.image.version'),
            'state': stt.get('Status'), 'health': (stt.get('Health') or {}).get('Status'),
            'started_at': stt.get('StartedAt'), 'restarts': c.get('RestartCount'),
            'restart_policy': (hc.get('RestartPolicy') or {}).get('Name'),
            'mem_limit_gb': _gb(hc.get('Memory')) if hc.get('Memory') else None,
            'privileged': bool(hc.get('Privileged')), 'network_mode': hc.get('NetworkMode'), 'user': cfg.get('User') or None,
            'log_driver': (hc.get('LogConfig') or {}).get('Type'),
            'ports': ports,
            'mounts': [{'type': m.get('Type'), 'volume': m.get('Name'), 'source': m.get('Source') if m.get('Type') == 'bind' else None,
                        'target': m.get('Destination'), 'rw': m.get('RW')} for m in c.get('Mounts') or []],
            'networks': sorted(((c.get('NetworkSettings') or {}).get('Networks') or {}).keys()),
            'env': env_pairs(cfg.get('Env')),
            'command': scrub(cmd)[:300],
            'compose_files': labels.get('com.docker.compose.project.config_files'),
            'compose_dir': labels.get('com.docker.compose.project.working_dir'),
        })
    for x in cons:   # 25.12: отпечаток образа — закрепить версию и поднять ровно ту же
        rc, g = run(['docker', 'image', 'inspect', '-f', '{{range .RepoDigests}}{{.}} {{end}}', x['image']], 20) if x['image'] else (1, '')
        x['image_digest'] = (g.split() or [None])[0] if rc == 0 else None
    out['containers'] = sorted(cons, key=lambda x: x['name'])
    rc, im = run(['docker', 'images', '--format', '{{json .}}'], 30)
    imgs = [{'repo': i.get('Repository'), 'tag': i.get('Tag'), 'id': _short(i.get('ID')), 'created': i.get('CreatedAt'), 'size': i.get('Size')}
            for i in _jsonl(im)]
    used = {x['image_id'] for x in cons}
    for i in imgs:
        i['in_use'] = i['id'] in used
    out['images'] = imgs
    out['dangling_images'] = sum(1 for i in imgs if i['repo'] == '<none>')
    rc, vl = run(['docker', 'volume', 'ls', '-q'], 20)
    vols = []
    if rc == 0 and vl.split():
        rc, vj = run(['docker', 'volume', 'inspect'] + vl.split(), 30)
        try:
            vinfo = json.loads(vj) if rc == 0 else []
        except ValueError:
            vinfo = []
        users = {}
        for x in cons:
            for m in x['mounts']:
                if m.get('volume'):
                    users.setdefault(m['volume'], []).append('%s:%s%s' % (x['name'], m['target'], '' if m.get('rw') else ' (ro)'))
        for v in vinfo:
            lb = v.get('Labels') or {}
            vols.append({'name': v.get('Name'), 'driver': v.get('Driver'), 'mountpoint': v.get('Mountpoint'), 'created': v.get('CreatedAt'),
                         'compose_project': lb.get('com.docker.compose.project'), 'compose_volume': lb.get('com.docker.compose.volume'),
                         'used_by': users.get(v.get('Name'), [])})
    out['volumes'] = vols
    rc, nl = run(['docker', 'network', 'ls', '--format', '{{json .}}'], 20)
    nets = []
    for n in _jsonl(nl):
        item = {'name': n.get('Name'), 'driver': n.get('Driver'), 'scope': n.get('Scope')}
        if n.get('Name') not in ('bridge', 'host', 'none'):
            rc, nj = run(['docker', 'network', 'inspect', n.get('Name')], 15)
            try:
                d = (json.loads(nj) or [{}])[0] if rc == 0 else {}
            except ValueError:
                d = {}
            item['subnets'] = [c.get('Subnet') for c in ((d.get('IPAM') or {}).get('Config') or []) if c.get('Subnet')]
            item['containers'] = sorted(str(x.get('Name')) for x in (d.get('Containers') or {}).values())
        nets.append(item)
    out['networks'] = nets
    return out


def _svc_sanitize(name, s):
    """Сервис из `docker compose config` без значений переменных: образ, сборка, порты, тома, имена переменных, лимиты."""
    env = s.get('environment') or {}
    env_names = sorted(env.keys()) if isinstance(env, dict) else sorted(str(x).split('=', 1)[0] for x in env)
    build = s.get('build')
    if isinstance(build, dict):
        build = {'context': build.get('context'), 'dockerfile': build.get('dockerfile')}
    hc = s.get('healthcheck') or {}
    test = hc.get('test')
    if isinstance(test, list):
        test = ' '.join(str(x) for x in test)
    efs = s.get('env_file') or []
    if isinstance(efs, (str, dict)):
        efs = [efs]
    return {
        'image': s.get('image'), 'build': build, 'container_name': s.get('container_name'), 'restart': s.get('restart'),
        'ports': [p if isinstance(p, str) else {k: p.get(k) for k in ('target', 'published', 'protocol', 'host_ip', 'mode') if p.get(k) is not None}
                  for p in s.get('ports') or []],
        'expose': s.get('expose'),
        'volumes': [v if isinstance(v, str) else {k: v.get(k) for k in ('type', 'source', 'target', 'read_only') if v.get(k) is not None}
                    for v in s.get('volumes') or []],
        'env_names': env_names,
        'env_values': {k: scrub(str(env[k])) for k in env_names if k in SAFE_VALUES and isinstance(env, dict) and env.get(k) is not None},
        'env_files': [(e.get('path') if isinstance(e, dict) else e) for e in efs],
        'depends_on': sorted((s.get('depends_on') or {}).keys()) if isinstance(s.get('depends_on'), dict) else s.get('depends_on'),
        'healthcheck': scrub(test)[:200] if test else None,
        'mem_limit': s.get('mem_limit'), 'cpus': s.get('cpus'),
        'networks': sorted((s.get('networks') or {}).keys()) if isinstance(s.get('networks'), dict) else s.get('networks'),
        'network_mode': s.get('network_mode'), 'privileged': s.get('privileged'), 'user': s.get('user'), 'cap_add': s.get('cap_add'),
        'command': scrub(' '.join(s['command']) if isinstance(s.get('command'), list) else str(s.get('command') or ''))[:300] or None,
        'entrypoint': scrub(' '.join(s['entrypoint']) if isinstance(s.get('entrypoint'), list) else str(s.get('entrypoint') or ''))[:300] or None,
        'logging': (s.get('logging') or {}).get('driver'),
        'labels': sorted((s.get('labels') or {}).keys()) if isinstance(s.get('labels'), dict) else None,
    }


def sec_compose(a, ctx):
    out = {'dir': a.dir, 'base': a.compose_base, 'override': a.override}
    files = []
    for f in (a.compose_base, a.override, 'docker-compose.override.yml.bak', '.env'):
        p = os.path.join(a.dir, f)
        try:
            st = os.stat(p)
            files.append({'file': f, 'bytes': st.st_size, 'mode': oct(stat.S_IMODE(st.st_mode))[2:], 'mtime': _iso(st.st_mtime)})
        except OSError:
            files.append({'file': f, 'exists': False})
    out['files'] = files
    # файлы переменных: какие есть, имена переменных, пустые — без значений
    paths = {os.path.join(a.dir, 'studio.env'), os.path.join(a.dir, 'konveyer-worker', 'worker.env'), os.path.join(a.dir, '.env')}
    rc, cj = run(['docker', 'compose', '-f', a.compose_base, '-f', a.override, 'config', '--format', 'json'], 60, cwd=a.dir)
    try:
        cfg = json.loads(cj) if rc == 0 and cj.strip() else None
    except ValueError:
        cfg = None
    if cfg is None:
        out['error'] = 'docker compose config не отдал JSON (код %s)' % rc
    else:
        out['project'] = cfg.get('name')
        out['services'] = {k: _svc_sanitize(k, v or {}) for k, v in sorted((cfg.get('services') or {}).items())}
        out['volumes'] = {k: {'name': (v or {}).get('name'), 'external': bool((v or {}).get('external'))} for k, v in (cfg.get('volumes') or {}).items()}
        out['networks'] = {k: {'name': (v or {}).get('name'), 'external': bool((v or {}).get('external'))} for k, v in (cfg.get('networks') or {}).items()}
        out['secrets_names'] = sorted((cfg.get('secrets') or {}).keys())
        out['configs_names'] = sorted((cfg.get('configs') or {}).keys())
        for s in out['services'].values():
            for e in s.get('env_files') or []:
                if e:
                    paths.add(e if os.path.isabs(e) else os.path.join(a.dir, e))
    out['env_files'] = [env_file(p) for p in sorted(paths)]
    return out


def _container(ctx, service):
    for c in ctx['containers']:
        if ((c.get('Config') or {}).get('Labels') or {}).get('com.docker.compose.service') == service:
            return c
    return None


def _cexec(c, cmd, timeout=40):
    if not c:
        return 1, ''
    return run(['docker', 'exec', str(c.get('Name') or '').lstrip('/'), 'sh', '-c', cmd], timeout)


def _psql(a, sql, db=None, timeout=60):
    rc, out = run(['docker', 'compose', 'exec', '-T', a.pg, 'psql', '-X', '-q', '-At', '-F', '\t', '-U', a.pg_user, '-d', db or a.pg_db, '-c', sql],
                  timeout, cwd=a.dir)
    return rc, [ln.split('\t') for ln in (out or '').splitlines() if ln.strip()]


def n8n_usage(src, budget=45):
    """Чем занята база n8n (25.12, задача 84): только чтение файлов с хоста. Содержимое запусков не читаем — длины, счётчики и имена процессов."""
    import sqlite3
    p, t1 = os.path.join(src, 'database.sqlite'), time.time() + budget
    con = sqlite3.connect('file:%s?mode=ro' % p.replace('?', '%3f').replace('#', '%23'), uri=True, timeout=5)
    con.set_progress_handler(lambda: 1 if time.time() > t1 else 0, 200000)   # не дольше budget секунд
    q = lambda sql: con.execute(sql).fetchall()
    out = {}
    try:
        page = q('PRAGMA page_size')[0][0]
        out['file_mb'] = round(q('PRAGMA page_count')[0][0] * page / 1048576.0, 1)
        out['free_mb'] = round(q('PRAGMA freelist_count')[0][0] * page / 1048576.0, 1)      # пустое место внутри файла: вернёт VACUUM
        wal = p + '-wal'
        out['wal_mb'] = round(os.path.getsize(wal) / 1048576.0, 1) if os.path.exists(wal) else 0
        size = 'octet_length(d.data)' if sqlite3.sqlite_version_info >= (3, 43) else 'length(CAST(d.data AS BLOB))'
        rows = q("SELECT e.workflowId, max(w.name), count(*), sum(e.status = 'success'), sum(e.deletedAt IS NOT NULL), sum(%s), min(e.startedAt), max(e.startedAt) "
                 'FROM execution_entity e LEFT JOIN execution_data d ON d.executionId = e.id LEFT JOIN workflow_entity w ON w.id = e.workflowId '
                 'GROUP BY e.workflowId ORDER BY 6 DESC' % size)
        out['executions'] = {'total': sum(r[2] for r in rows), 'data_mb': round(sum(r[5] or 0 for r in rows) / 1048576.0, 1), 'marked_deleted': sum(r[4] or 0 for r in rows),
                             'oldest': min((str(r[6]) for r in rows if r[6]), default=None), 'newest': max((str(r[7]) for r in rows if r[7]), default=None)}
        out['by_workflow'] = [{'id': r[0], 'name': r[1], 'runs': r[2], 'ok': r[3], 'mb': round((r[5] or 0) / 1048576.0, 1), 'oldest': str(r[6])[:16]} for r in rows[:45]]
        try:
            out['tables_mb'] = {n: round(b / 1048576.0, 1) for n, b in q('SELECT name, sum(pgsize) FROM dbstat GROUP BY name ORDER BY 2 DESC LIMIT 14')}
        except sqlite3.Error as e:
            out['tables_note'] = str(e)[:80]
    except sqlite3.Error as e:
        out['error'] = str(e)[:160]
    finally:
        con.close()
    files = {}
    for root, _dirs, names in os.walk(os.path.join(src, 'storage')):
        rel = os.path.relpath(root, os.path.join(src, 'storage')).split(os.sep)
        k = '/'.join(rel[:2])
        for n in names:
            try:
                b = os.path.getsize(os.path.join(root, n))
            except OSError:
                continue
            x = files.setdefault(k, [0, 0])
            x[0] += 1
            x[1] += b
        if time.time() > t1 + 15:
            break
    out['storage'] = [{'path': k, 'files': v[0], 'mb': round(v[1] / 1048576.0, 1)} for k, v in sorted(files.items(), key=lambda i: -i[1][1])[:25]]
    return out


def sec_n8n(a, ctx):
    c = _container(ctx, 'n8n')
    if not c:
        return {'error': 'контейнер n8n не найден'}
    cfg = c.get('Config') or {}
    env = env_pairs(cfg.get('Env'))
    labels = cfg.get('Labels') or {}
    out = {'container': str(c.get('Name') or '').lstrip('/'), 'image': cfg.get('Image'), 'env': env}
    ver = env['values'].get('N8N_VERSION') or labels.get('org.opencontainers.image.version')
    if not ver:
        rc, v = _cexec(c, 'n8n --version 2>/dev/null | tail -n 1', 90)
        ver = v.strip() if rc == 0 else None
    out['version'] = ver
    home = (env['values'].get('N8N_USER_FOLDER') or '/home/node').rstrip('/') + '/.n8n'
    out['data_dir'] = home
    for m in c.get('Mounts') or []:
        if str(m.get('Destination') or '').rstrip('/') in (home, home.rsplit('/', 1)[0]):
            out['data_mount'] = {'type': m.get('Type'), 'volume': m.get('Name'), 'source': m.get('Source') if m.get('Type') == 'bind' else None,
                                 'target': m.get('Destination')}
    # ключ шифрования входов: в переменной окружения или в файле config внутри тома n8n (значение не читаем)
    if 'N8N_ENCRYPTION_KEY' in env['names']:
        out['encryption_key'] = 'переменная окружения N8N_ENCRYPTION_KEY (значение — в файле compose/.env, в опись не берём)'
    else:
        rc, n = _cexec(c, 'f=%s/config; [ -s "$f" ] && grep -c encryptionKey "$f" || echo 0' % home, 20)
        out['encryption_key'] = ('файл %s/config внутри тома n8n' % home) if rc == 0 and n.strip() not in ('', '0') else 'не найден (проверить вручную)'
    rc, ls = _cexec(c, 'du -sk %s 2>/dev/null; ls -1A %s 2>/dev/null' % (home, home), 60)
    lines = _lines(ls, 100)
    if lines and re.match(r'^\d+\s', lines[0]):
        out['data_mb'] = round(int(lines[0].split()[0]) / 1024.0, 1)
        lines = lines[1:]
    out['data_entries'] = lines
    rc, pj = _cexec(c, 'cat %s/nodes/package.json 2>/dev/null' % home, 20)
    try:
        deps = (json.loads(pj) or {}).get('dependencies') or {} if pj.strip() else {}
    except ValueError:
        deps = {}
    out['community_nodes'] = deps
    dbt = env['values'].get('DB_TYPE') or 'sqlite'
    out['db_type'] = dbt
    if dbt.startswith('postgres'):
        dbn = env['values'].get('DB_POSTGRESDB_DATABASE') or 'n8n'
        out['db'] = {'host': env['values'].get('DB_POSTGRESDB_HOST'), 'database': dbn, 'schema': env['values'].get('DB_POSTGRESDB_SCHEMA') or 'public'}
    else:
        rc, s = _cexec(c, 'ls -l %s/database.sqlite 2>/dev/null' % home, 20)
        p = s.split()
        out['db'] = {'file': home + '/database.sqlite', 'mb': round(int(p[4]) / 1048576.0, 1) if len(p) > 4 and p[4].isdigit() else None}
        src = next((m.get('Source') for m in c.get('Mounts') or [] if str(m.get('Destination') or '').rstrip('/') == home), None)
        if src and os.path.isfile(os.path.join(src, 'database.sqlite')):
            try:
                out['usage'] = n8n_usage(src)
            except Exception as e:   # noqa — подробности о месте не должны ронять опись
                out['usage'] = {'error': str(e)[:160]}
    return out


def sec_postgres(a, ctx):
    out = {'service': a.pg, 'user': a.pg_user, 'database': a.pg_db}
    rc, r = _psql(a, 'SHOW server_version')
    if rc != 0:
        return dict(out, error='psql не ответил (код %s)' % rc)
    out['version'] = r[0][0] if r else None
    rc, r = _psql(a, 'SELECT datname, pg_database_size(datname) FROM pg_database WHERE NOT datistemplate ORDER BY 2 DESC')
    out['databases'] = [{'name': x[0], 'gb': _gb(x[1])} for x in r if len(x) > 1]
    rc, r = _psql(a, "SELECT rolname, rolsuper, rolcanlogin FROM pg_roles WHERE rolname !~ '^pg_' ORDER BY 1")
    out['roles'] = [{'name': x[0], 'superuser': x[1] == 't', 'login': x[2] == 't'} for x in r if len(x) > 2]
    rc, r = _psql(a, "SELECT name, setting FROM pg_settings WHERE name IN ('max_connections','shared_buffers','wal_level','archive_mode','data_directory','TimeZone')")
    out['settings'] = {x[0]: x[1] for x in r if len(x) > 1}
    tables = {}
    for d in out['databases'][:8]:
        rc, r = _psql(a, """SELECT n.nspname, c.relname, pg_total_relation_size(c.oid), GREATEST(c.reltuples, 0)::bigint FROM pg_class c
                            JOIN pg_namespace n ON n.oid = c.relnamespace WHERE c.relkind IN ('r', 'p')
                            AND n.nspname NOT IN ('pg_catalog', 'information_schema') AND n.nspname NOT LIKE 'pg_toast%%'
                            ORDER BY 3 DESC LIMIT 400""".replace('%%', '%'), db=d['name'])
        if rc == 0:
            tables[d['name']] = [{'schema': x[0], 'table': x[1], 'mb': round(int(x[2]) / 1048576.0, 2), 'rows': int(x[3])} for x in r if len(x) > 3]
        rc, r = _psql(a, 'SELECT extname, extversion FROM pg_extension ORDER BY 1', db=d['name'])
        if rc == 0 and r:
            out.setdefault('extensions', {})[d['name']] = {x[0]: x[1] for x in r if len(x) > 1}
    out['tables'] = tables
    c = _container(ctx, a.pg)
    if c:
        out['image'] = (c.get('Config') or {}).get('Image')
        out['data_mounts'] = [{'type': m.get('Type'), 'volume': m.get('Name'), 'target': m.get('Destination')} for m in c.get('Mounts') or []]
    return out


def caddy_outline(text):
    """Caddyfile → адреса сайтов и что за ними (reverse_proxy, root…), плюс очищенный текст. Хэши паролей — <скрыто>."""
    sites, outline = [], []
    depth, cur = 0, None
    for raw in (text or '').splitlines():
        s = raw.split('#', 1)[0].strip() if not raw.strip().startswith('"') else raw.strip()
        if not s:
            continue
        if depth == 0 and s.endswith('{'):
            addr = s[:-1].strip()
            cur = {'address': addr or '(глобальные настройки)', 'proxy': [], 'directives': [], 'basic_auth': False}
            if addr.startswith('('):
                cur['address'] = 'сниппет ' + addr
            sites.append(cur)
        elif cur is not None and s != '}':
            tok = s.split()
            name = tok[0].rstrip('{').strip()
            if name in ('basicauth', 'basic_auth'):
                cur['basic_auth'] = True
            if name == 'reverse_proxy':
                cur['proxy'] += [t for t in tok[1:] if not t.startswith(('{', '/', '*', '@'))]
            if depth == 1 and name and name not in cur['directives']:
                cur['directives'].append(name)
        outline.append('  ' * min(depth, 6) + scrub(s))
        depth += s.count('{') - s.count('}')
        if depth <= 0:
            depth, cur = 0, (None if s == '}' or s.endswith('}') else cur)
    return {'sites': sites, 'outline': outline[:300]}


def sec_caddy(a, ctx):
    c = _container(ctx, 'caddy')
    out = {}
    if c:
        out['container'] = str(c.get('Name') or '').lstrip('/')
        out['image'] = (c.get('Config') or {}).get('Image')
        rc, v = _cexec(c, 'caddy version 2>/dev/null | head -n 1', 20)
        out['version'] = v.split()[0] if rc == 0 and v.strip() else None
    path = None
    for m in (c or {}).get('Mounts') or []:
        dst = str(m.get('Destination') or '')
        if dst == '/etc/caddy/Caddyfile' and m.get('Type') == 'bind':
            path = m.get('Source')
        elif dst == '/etc/caddy' and m.get('Type') == 'bind':
            path = os.path.join(m.get('Source') or '', 'Caddyfile')
        if dst == '/data':
            out['data_volume'] = m.get('Name') or m.get('Source')
    for p in (path, os.path.join(a.dir, 'Caddyfile'), os.path.join(a.dir, 'caddy', 'Caddyfile')):
        if p and os.path.isfile(p):
            path = p
            break
    out['caddyfile'] = path
    text = _read(path) if path else None
    if text is None:
        out['error'] = 'Caddyfile не найден'
        return out
    st = os.stat(path)
    out['caddyfile_mode'], out['caddyfile_mtime'] = oct(stat.S_IMODE(st.st_mode))[2:], _iso(st.st_mtime)
    out.update(caddy_outline(text))
    return out


def parse_ss(text, proto):
    """`ss -H -Xlnp` → [{proto, addr, port, scope, process}]. scope: all — слушает всех, local — только сам сервер."""
    out = []
    for ln in _lines(text, 300):
        p = ln.split()
        if len(p) < 5:
            continue
        local = p[3]
        addr, _, port = local.rpartition(':')
        addr = addr.split('%', 1)[0]
        procs = sorted(set(re.findall(r'\("([^"]+)"', ln)))
        if addr in ('0.0.0.0', '*', '[::]', '::', ''):
            scope = 'all'
        elif addr.startswith('127.') or addr in ('[::1]', '::1'):
            scope = 'local'
        else:
            scope = 'ip ' + addr
        out.append({'proto': proto, 'addr': addr, 'port': port, 'scope': scope, 'process': ','.join(procs) or None})
    return out


def sec_ports(a, ctx):
    rc, t = run(['ss', '-H', '-tlnp'], 15)
    rc2, u = run(['ss', '-H', '-ulnp'], 15)
    out = {'listening': parse_ss(t, 'tcp') + parse_ss(u, 'udp')}
    pub = []
    for c in ctx['containers']:
        for cport, binds in (((c.get('HostConfig') or {}).get('PortBindings')) or {}).items():
            for b in binds or []:
                pub.append({'container': str(c.get('Name') or '').lstrip('/'), 'port': cport, 'host_ip': b.get('HostIp') or '0.0.0.0', 'host_port': b.get('HostPort')})
    out['docker_published'] = pub
    rc, uf = run(['ufw', 'status', 'verbose'], 15)
    out['ufw'] = _lines(uf, 40) if rc == 0 else ('нет ufw' if rc == 127 else 'ufw не ответил (код %s)' % rc)
    rc, ipt = run(['iptables', '-S', 'INPUT'], 15)
    if rc == 0:
        ls = _lines(ipt, 500)
        out['iptables_input'] = {'policy': next((x.split()[-1] for x in ls if x.startswith('-P INPUT')), None), 'rules': sum(1 for x in ls if x.startswith('-A'))}
    rc, du = run(['iptables', '-S', 'DOCKER-USER'], 15)
    if rc == 0:
        out['iptables_docker_user_rules'] = sum(1 for x in _lines(du, 500) if x.startswith('-A'))
    return out


def _cron_lines(text):
    return [scrub(x.strip())[:300] for x in (text or '').splitlines() if x.strip() and not x.strip().startswith('#') and re.match(r'^\s*[@*0-9]', x)]


def sec_schedule(a, ctx):
    out = {}
    rc, ct = run(['crontab', '-l'], 10)
    out['root_crontab'] = _cron_lines(ct) if rc == 0 else []
    out['etc_crontab'] = _cron_lines(_read('/etc/crontab'))
    crond = {}
    try:
        for f in sorted(os.listdir('/etc/cron.d')):
            if not f.startswith('.'):
                crond[f] = _cron_lines(_read(os.path.join('/etc/cron.d', f)))
    except OSError:
        pass
    out['cron_d'] = crond
    out['cron_periodic'] = {}
    foreign = []   # (18.12, 4.5) скрипты расписания, которые не ставил ни один пакет: путь, размер, sha256, начало (секреты скрыты)
    for per in ('hourly', 'daily', 'weekly', 'monthly'):
        try:
            out['cron_periodic'][per] = sorted(x for x in os.listdir('/etc/cron.' + per) if not x.startswith('.'))
        except OSError:
            continue
        for x in out['cron_periodic'][per]:
            path = f'/etc/cron.{per}/{x}'
            if x == 'placeholder' or run(['dpkg', '-S', path], 10)[0] == 0:
                continue
            try:
                body = open(path, 'rb').read()
            except OSError:
                continue
            foreign.append({'path': path, 'bytes': len(body), 'sha256': hashlib.sha256(body).hexdigest()[:16],
                            'head': body[:600].decode('utf-8', 'replace').splitlines()[:12]})
    out['cron_foreign'] = foreign
    users = {}
    try:
        for f in sorted(os.listdir('/var/spool/cron/crontabs')):
            if f != 'root':
                users[f] = _cron_lines(_read(os.path.join('/var/spool/cron/crontabs', f)))
    except OSError:
        pass
    out['user_crontabs'] = users

    def col1(cmd):
        rc, t = run(cmd, 20)
        return [ln.split()[0] for ln in _lines(t, 400) if ln.split()] if rc == 0 else []
    out['timers'] = col1(['systemctl', 'list-units', '--type=timer', '--all', '--no-legend', '--plain', '--no-pager'])
    out['services_enabled'] = col1(['systemctl', 'list-unit-files', '--type=service', '--state=enabled', '--no-legend', '--no-pager'])
    out['services_running'] = col1(['systemctl', 'list-units', '--type=service', '--state=running', '--no-legend', '--plain', '--no-pager'])
    out['units_failed'] = col1(['systemctl', 'list-units', '--state=failed', '--no-legend', '--plain', '--no-pager'])
    custom = {}
    try:
        for f in sorted(os.listdir('/etc/systemd/system')):
            p = os.path.join('/etc/systemd/system', f)
            if f.endswith(('.service', '.timer')) and os.path.isfile(p) and not os.path.islink(p):
                keep = [scrub(x.strip())[:300] for x in (_read(p) or '').splitlines()
                        if re.match(r'^\s*(ExecStart|ExecStartPre|OnCalendar|OnBootSec|OnUnitActiveSec|User|Description|WorkingDirectory)\s*=', x)]
                custom[f] = keep
    except OSError:
        pass
    out['custom_units'] = custom
    try:
        out['usr_local_bin'] = sorted(os.listdir('/usr/local/bin'))[:100]
    except OSError:
        out['usr_local_bin'] = []
    return out


def sec_security(a, ctx):
    out = {}
    rc, t = run(['sshd', '-T'], 20)
    if rc != 0:
        rc, t = run(['/usr/sbin/sshd', '-T'], 20)
    if rc == 0:
        kv = {}
        for ln in t.splitlines():
            k, _, v = ln.partition(' ')
            if k in SSHD_KEYS:
                kv[k] = v.strip()
        out['sshd'] = kv
    else:
        out['sshd'] = 'sshd -T не ответил (код %s)' % rc
    keys = {}
    homes = [('root', '/root')]
    users = []
    for ln in (_read('/etc/passwd') or '').splitlines():
        p = ln.split(':')
        if len(p) >= 7 and (p[6].endswith(('/bash', '/sh', '/zsh', '/fish', '/dash'))):
            try:
                uid = int(p[2])
            except ValueError:
                continue
            if uid == 0 or uid >= 1000:
                users.append(p[0])
                if uid >= 1000:
                    homes.append((p[0], p[5]))
    out['login_users'] = users
    for user, home in homes:
        txt = _read(os.path.join(home, '.ssh', 'authorized_keys'))
        if txt is not None:
            types = [x.split()[0] for x in txt.splitlines() if x.strip() and not x.strip().startswith('#') and x.split()]
            keys[user] = {'count': len(types), 'types': sorted(set(t if t.startswith(('ssh-', 'ecdsa-', 'sk-')) else 'с опциями' for t in types))}
    out['authorized_keys'] = keys
    rc, g = run(['getent', 'group', 'docker'], 10)
    out['docker_group'] = [x for x in g.strip().split(':')[-1].split(',') if x] if rc == 0 else []
    out['deploy_key'] = os.path.exists('/root/.ssh/studio_deploy')
    rc, f2b = run(['systemctl', 'is-active', 'fail2ban'], 10)
    out['fail2ban'] = f2b.strip() or 'нет'
    if out['fail2ban'] == 'active':   # (18.12, 4.5) сколько неудачных входов по SSH увидел и сколько адресов забанил
        rc, st = run(['fail2ban-client', 'status', 'sshd'], 15)
        if rc == 0:
            num = lambda k: next((int(m) for m in re.findall(k + r':\s*(\d+)', st)), None)
            out['fail2ban_sshd'] = {'failed_now': num('Currently failed'), 'failed_total': num('Total failed'),
                                    'banned_now': num('Currently banned'), 'banned_total': num('Total banned')}
    rc, uu = run(['systemctl', 'is-enabled', 'unattended-upgrades'], 10)
    out['unattended_upgrades'] = uu.strip() or 'нет'
    out['auto_upgrades_conf'] = _lines(_read('/etc/apt/apt.conf.d/20auto-upgrades'), 10)
    rc, up = run(['apt', 'list', '--upgradable'], 90)
    if rc == 0:
        ls = [x for x in _lines(up, 2000) if '/' in x and not x.startswith('Listing')]
        out['upgradable'] = {'total': len(ls), 'security': sum(1 for x in ls if '-security' in x)}
    out['reboot_required'] = os.path.exists('/var/run/reboot-required')
    for p in ('/var/lib/apt/periodic/update-success-stamp', '/var/lib/apt/lists'):
        try:
            out['apt_updated_at'] = _iso(os.stat(p).st_mtime)
            break
        except OSError:
            pass
    return out


def _listing(path, limit=80):
    out = []
    try:
        names = sorted(os.listdir(path))
    except OSError:
        return None
    for n in names[:limit]:
        p = os.path.join(path, n)
        try:
            st = os.lstat(p)
        except OSError:
            continue
        kind = 'link' if stat.S_ISLNK(st.st_mode) else 'dir' if stat.S_ISDIR(st.st_mode) else 'file'
        item = {'name': n, 'type': kind, 'mode': oct(stat.S_IMODE(st.st_mode))[2:], 'mtime': _iso(st.st_mtime)}
        if kind == 'file':
            item['bytes'] = st.st_size
        out.append(item)
    return out


BACKUP_RX = re.compile(r'(backup|\.bak$|\.sql(\.gz)?$|\.dump$|\.tar(\.gz)?$|\.tgz$|\.zip$|\.json\.gz$)', re.I)


def sec_files(a, ctx):
    out = {'dir': a.dir, 'top': _listing(a.dir, 120)}
    rc, du = run(['du', '-x', '-B1', '--max-depth=1', a.dir], 120)
    sizes = {}
    for ln in _lines(du, 300):
        p = ln.split('\t', 1)
        if len(p) == 2 and p[0].isdigit():
            sizes[os.path.relpath(p[1], a.dir)] = _gb(p[0])
    out['dir_sizes_gb'] = sizes if rc == 0 else ('du не успел (код %s)' % rc)
    out['secrets_dir'] = _listing(os.path.join(a.dir, 'konveyer-secrets'))   # только имена, размеры и права
    out['worker_dir'] = _listing(os.path.join(a.dir, 'konveyer-worker'))
    bk = []
    for root, dirs, files in os.walk(a.dir):
        rel = os.path.relpath(root, a.dir)
        depth = 0 if rel == '.' else rel.count(os.sep) + 1
        if depth >= 2 or rel.startswith(('studio-src', '.git')):
            dirs[:] = []
        for n in dirs + files:
            if BACKUP_RX.search(n):
                p = os.path.join(root, n)
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                bk.append({'path': os.path.relpath(p, a.dir), 'type': 'dir' if os.path.isdir(p) else 'file',
                           'bytes': st.st_size if os.path.isfile(p) else None, 'mtime': _iso(st.st_mtime)})
        if len(bk) > 80:
            break
    out['backups_on_disk'] = bk[:80]
    src = os.path.join(a.dir, 'studio-src')
    rc, g = run(['git', '-C', src, 'log', '-1', '--format=%h|%cI|%s'], 15)
    rc2, url = run(['git', '-C', src, 'remote', 'get-url', 'origin'], 15)
    rc3, br = run(['git', '-C', src, 'rev-parse', '--abbrev-ref', 'HEAD'], 15)
    p = g.strip().split('|', 2)
    out['repo'] = {'path': src, 'commit': p[0] if p else None, 'date': p[1] if len(p) > 1 else None, 'subject': p[2][:160] if len(p) > 2 else None,
                   'remote': scrub(url.strip()) if rc2 == 0 else None, 'branch': br.strip() if rc3 == 0 else None,
                   # 02.01.2027 (код закрыт): версии библиотек для проверки «не устарели ли» (studio/app/freshness.py) — с GitHub без ключа их больше не прочитать
                   'locks': {w: dict(re.findall(r'^([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s\\]+)', _read(os.path.join(src, f)) or '', re.M))
                             for w, f in (('Студия', 'studio/requirements.lock'), ('сервер монтажа', 'worker/requirements.lock'))}}
    state = {}
    for ln in (_read(os.path.join(a.dir, '.studio-state')) or '').splitlines():
        k, _, v = ln.partition('=')
        if re.match(r'^[A-Z_]+$', k.strip()):
            state[k.strip()] = scrub(v.strip())
    out['studio_state'] = state
    log = os.path.join(a.dir, 'studio-update.log')
    try:
        out['update_log'] = {'bytes': os.path.getsize(log), 'tail': [scrub(x)[:240] for x in _lines(_read_tail(log), 400)[-15:]]}
    except OSError:
        out['update_log'] = None
    return out


def _read_tail(path, size=16000):
    try:
        with open(path, 'rb') as f:
            f.seek(0, 2)
            n = f.tell()
            f.seek(max(0, n - size))
            return f.read().decode('utf-8', 'replace')
    except OSError:
        return ''


SECTIONS = [('host', sec_host), ('docker', sec_docker), ('compose', sec_compose), ('n8n', sec_n8n), ('postgres', sec_postgres),
            ('caddy', sec_caddy), ('ports', sec_ports), ('schedule', sec_schedule), ('security', sec_security), ('files', sec_files)]


def collect(a):
    t0 = time.time()
    ctx = {'containers': _inspect_containers()}
    inv = {'version': VERSION, 'at': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), 'errors': {}, 'took_s': {}}
    for name, fn in SECTIONS:
        t = time.time()
        try:
            inv[name] = fn(a) if name == 'host' else fn(a, ctx)
        except Exception as e:  # один раздел упал — остальные пишутся
            inv[name] = None
            inv['errors'][name] = '%s: %s' % (e.__class__.__name__, str(e)[:200])
        inv['took_s'][name] = round(time.time() - t, 1)
    inv['took_s']['total'] = round(time.time() - t0, 1)
    env_items = []
    for c in ctx['containers']:
        env_items += (c.get('Config') or {}).get('Env') or []
    for p in ('studio.env', os.path.join('konveyer-worker', 'worker.env'), '.env'):
        env_items += env_file_items(os.path.join(a.dir, p))
    for ef in ((inv.get('compose') or {}).get('env_files') or []):
        if ef.get('exists') and ef.get('path'):
            env_items += env_file_items(ef['path'])
    return scrub_all(inv, known_secrets(env_items))


def to_sql(inv):
    j = json.dumps(inv, ensure_ascii=False, separators=(',', ':'))
    if len(j) > 1500000:   # слишком большая опись — без самых длинных списков (таблицы баз, текст Caddyfile)
        for sec, key in (('postgres', 'tables'), ('caddy', 'outline'), ('docker', 'images')):
            if isinstance(inv.get(sec), dict) and key in inv[sec]:
                inv[sec][key] = 'обрезано: опись больше 1,5 МБ'
        j = json.dumps(inv, ensure_ascii=False, separators=(',', ':'))
    return ("INSERT INTO studio_settings (workspace_id, key, value, updated_at) VALUES ('main', 'host:inventory', '%s'::jsonb, now()) "
            "ON CONFLICT (workspace_id, key) DO UPDATE SET value = EXCLUDED.value, updated_at = now();\n") % j.replace("'", "''"), len(j)


def save(a, inv):
    sql, size = to_sql(inv)
    rc, _ = run(['docker', 'compose', 'exec', '-T', a.pg, 'psql', '-X', '-q', '-v', 'ON_ERROR_STOP=1', '-U', a.pg_user, '-d', a.pg_db],
                60, cwd=a.dir, inp=sql)
    return rc, size


# ---------- самопроверка (CI и компьютер, без сервера) ----------
def selftest():
    bad = []

    def ok(name, cond):
        if not cond:
            bad.append(name)
    hexkey = 'a3f9' * 16
    samples = {
        'PGPASSWORD=Sup3r$ecretPass': 'Sup3r$ecretPass',
        'N8N_API_KEY=n8n_api_0123456789abcdefABCDEF0123456789': 'n8n_api_0123456789abcdefABCDEF0123456789',
        'curl -H "Authorization: Bearer abcDEF1234567890xyz" https://x': 'abcDEF1234567890xyz',
        'postgres://bot:hunter2pass@postgres:5432/bot_memory': 'hunter2pass',
        'https://api.example.com/v1?token=tok_live_123456&x=1': 'tok_live_123456',
        'redis-server --requirepass s3cr3tpass': 's3cr3tpass',
        'alex $2a$14$' + 'A' * 53: '$2a$14$' + 'A' * 53,
        'STUDIO_SECRET=' + hexkey: hexkey,
        'key: sk-ant-api03-AbCdEf0123456789_xyz': 'sk-ant-api03-AbCdEf0123456789_xyz',
        'bot 1234567890:AAH-abcdefghijklmnopqrstuvwxyz0123456': '1234567890:AAH-abcdefghijklmnopqrstuvwxyz0123456',
        'random ' + 'Zq8' * 12: 'Zq8' * 12,
    }
    for s, secret in samples.items():
        ok('scrub: ' + s[:30], secret not in scrub(s) and HIDE in scrub(s))
    for keep in ('diygod/rsshub@sha256:' + 'a3f9' * 16, '/var/lib/docker/volumes/konveyer_media/_data', 'docker-compose.override.yml', 'reverse_proxy studio:8000',
                 '*/2 * * * * /usr/local/bin/studio-update', 'AZq1S2T4y61hvIFi', 'backup-studio-20261205-101010'):
        ok('scrub keeps: ' + keep, scrub(keep) == keep)
    e = env_pairs(['N8N_ENCRYPTION_KEY=' + hexkey, 'DB_TYPE=postgresdb', 'DB_POSTGRESDB_PASSWORD=pw', 'GENERIC_TIMEZONE=Europe/Sofia'])
    ok('env names', e['names'] == ['DB_POSTGRESDB_PASSWORD', 'DB_TYPE', 'GENERIC_TIMEZONE', 'N8N_ENCRYPTION_KEY'])
    ok('env values safe only', e['values'] == {'DB_TYPE': 'postgresdb', 'GENERIC_TIMEZONE': 'Europe/Sofia'})
    cf = caddy_outline('{\n  email a@b.c\n}\nexample.sslip.io {\n  reverse_proxy n8n:5678\n}\nstudio.example.sslip.io {\n  encode gzip\n'
                       '  basic_auth {\n    alex $2a$14$' + 'B' * 53 + '\n  }\n  reverse_proxy studio:8000\n}\n')
    addrs = [x['address'] for x in cf['sites']]
    ok('caddy sites', addrs == ['(глобальные настройки)', 'example.sslip.io', 'studio.example.sslip.io'])
    ok('caddy proxy', cf['sites'][2]['proxy'] == ['studio:8000'] and cf['sites'][1]['proxy'] == ['n8n:5678'])
    ok('caddy basic_auth', cf['sites'][2]['basic_auth'] and not cf['sites'][1]['basic_auth'])
    ok('caddy hash hidden', not any('B' * 53 in x for x in cf['outline']))
    ss = parse_ss('LISTEN 0 4096 0.0.0.0:443 0.0.0.0:* users:(("docker-proxy",pid=1,fd=4))\n'
                  'LISTEN 0 128 127.0.0.53%lo:53 0.0.0.0:* users:(("systemd-resolve",pid=2,fd=13))\n'
                  'LISTEN 0 4096 [::]:22 [::]:* users:(("sshd",pid=3,fd=4))\n', 'tcp')
    ok('ss parse', [(x['port'], x['scope'], x['process']) for x in ss] == [('443', 'all', 'docker-proxy'), ('53', 'local', 'systemd-resolve'), ('22', 'all', 'sshd')])
    svc = _svc_sanitize('n8n', {'image': 'n8nio/n8n', 'environment': {'N8N_ENCRYPTION_KEY': hexkey, 'DB_TYPE': 'postgresdb', 'DB_POSTGRESDB_PASSWORD': 'pw'},
                                'ports': [{'target': 5678, 'published': '5678', 'host_ip': '127.0.0.1'}], 'command': ['start', '--token', 'abc123def456']})
    dumped = json.dumps(svc)
    ok('compose: no env values', hexkey not in dumped and '"pw"' not in dumped and 'abc123def456' not in dumped)
    ok('compose: names kept', svc['env_names'] == ['DB_POSTGRESDB_PASSWORD', 'DB_TYPE', 'N8N_ENCRYPTION_KEY'] and svc['env_values'] == {'DB_TYPE': 'postgresdb'})
    inv = scrub_all({'x': ['PGPASSWORD=abc', {'cmd': 'run --api-key=k123'}], 'nul': 'a\x00b'})
    ok('scrub_all', 'abc' not in json.dumps(inv) and 'k123' not in json.dumps(inv) and inv['nul'] == 'ab')
    masks = known_secrets(['MEDIA_PUBLIC_BASE=https://media.x.sslip.io/m/q7Rk2Lp9Xw3vN8bT', 'DB_TYPE=postgresdb', 'WORKER_KEY=wk_5551234abc',
                           'TZ=Europe/Sofia', 'SHORT=abc'])
    ok('masks: media token', 'q7Rk2Lp9Xw3vN8bT' in masks and 'wk_5551234abc' in masks and 'postgresdb' not in masks and 'abc' not in masks)
    ok('masks: applied', scrub('handle_path /m/q7Rk2Lp9Xw3vN8bT/* {', masks) == 'handle_path /m/' + HIDE + '/* {')
    m2 = known_secrets(['PUBLIC_BASE=https://media.1.2.3.4.sslip.io/m/q7Rk2Lp9Xw3vN8bT', 'STATE=/data/state', 'X_VER=16.16-1.pgdg120+1',
                        'DB=postgres://bot:Pw0rd1234@postgres/x', 'POSTGRES_PASSWORD=plainwordsecret'])
    ok('masks: host, path, version stay open', not any('sslip' in m or m == '/data/state' or 'pgdg' in m for m in m2))
    ok('masks: url password and plain secret', 'Pw0rd1234' in m2 and 'plainwordsecret' in m2 and 'q7Rk2Lp9Xw3vN8bT' in m2)
    sql, _ = to_sql({'t': "it's"})
    ok('sql quote', "it''s" in sql and sql.count("'main'") == 1)
    for b in bad:
        print('FAIL', b)
    print('inventory selftest:', 'ok' if not bad else '%d FAIL' % len(bad))
    return 0 if not bad else 1


def main():
    ap = argparse.ArgumentParser(description='Опись сервера «Без сказок» — только чтение, без секретов')
    ap.add_argument('--dir', default='/opt/n8n')
    ap.add_argument('--pg', default='postgres')
    ap.add_argument('--pg-user', default='bot')
    ap.add_argument('--pg-db', default='bot_memory')
    ap.add_argument('--compose-base', default='docker-compose.yml')
    ap.add_argument('--override', default='docker-compose.override.yml')
    ap.add_argument('--print', action='store_true', help='показать опись, в базу не писать')
    ap.add_argument('--selftest', action='store_true')
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    inv = collect(a)
    if a.print:
        print(json.dumps(inv, ensure_ascii=False, indent=1))
        return 0
    rc, size = save(a, inv)
    errs = ', '.join(sorted(inv.get('errors') or {})) or 'нет'
    print('%s опись сервера: %s (%d КБ, %.0f с; разделы с ошибкой: %s)' % (
        time.strftime('%F %T'), 'записана в Студию' if rc == 0 else 'НЕ записалась (psql код %s)' % rc, size // 1024,
        (inv.get('took_s') or {}).get('total') or 0, errs))
    return 0 if rc == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
