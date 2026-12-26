#!/usr/bin/env python3
"""Сторож сервера (18.12, задача 62, «кибербезопасность без действий Алекса»). Запускает update.sh раз в 5 минут.
Только читает систему и пишет в Студию; в Telegram — только важное (через очередь Студии studio_outbox, бот конвейера).

Что смотрит:
  1. Входы по SSH (journalctl): удачный вход — сразу сообщение (кто, откуда, страна и провайдер). Неудачные попытки —
     счёт по адресам и именам, которые пробовали (root, admin, ubuntu…): это боты, они перебирают все сервера интернета.
  2. fail2ban: кого забанил, сколько всего.
  3. Целостность: системные файлы, которые трогают при взломе (пользователи, пароли, sudo, ключи SSH, настройки SSH,
     расписание cron, службы systemd, /usr/local/bin) — сравнение отпечатков sha256 с прошлым разом. Содержимое не читается
     и никуда не уходит. Свои правки (update.sh) заранее пишутся в .security-expected — по ним сообщения нет.
  4. Новые пользователи с входом и пользователи с правами root (UID 0).
  5. Новые открытые наружу порты.
  6. Контейнеры не из нашего compose (так часто прячут майнеры) и контейнеры студии, которые не работают 10+ минут.
  7. Нагрузка на полную 15+ минут, когда монтажа нет (признак чужого майнера) — с самыми прожорливыми процессами.
Страна и провайдер адреса — бесплатный ip-api.com (без ключа; кэш 30 дней). Раз в неделю (понедельник, 10:00 по Софии) —
короткая сводка. Одно и то же сообщение — не чаще раза в 6 часов. Отчёт целиком — studio_settings 'host:security_watch'
(MCP server_inventory section=watch).

    python3 -I deploy/security_watch.py --dir /opt/n8n
    python3 -I deploy/security_watch.py --selftest
"""
import argparse
import datetime as dt
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

STATE = '.security-watch.json'
EXPECTED = '.security-expected'
WATCH_FILES = ['/etc/passwd', '/etc/shadow', '/etc/group', '/etc/sudoers', '/etc/ssh/sshd_config', '/etc/crontab', '/etc/hosts',
               '/root/.ssh/authorized_keys', '/etc/ld.so.preload', '/etc/rc.local']
WATCH_GLOBS = ['/etc/sudoers.d/*', '/etc/ssh/sshd_config.d/*', '/etc/cron.d/*', '/etc/cron.hourly/*', '/etc/cron.daily/*',
               '/var/spool/cron/crontabs/*', '/home/*/.ssh/authorized_keys', '/etc/systemd/system/*.service', '/etc/systemd/system/*.timer',
               '/usr/local/bin/*', '/etc/profile.d/*']
REPEAT_S = 6 * 3600
GEO_DAYS = 30
OK_PORTS = {'22', '80', '443'}
RX_FAIL = re.compile(r'Failed (?:password|publickey|none|keyboard-interactive/pam) for (?:invalid user )?(\S+) from (\S+) port')
RX_INVALID = re.compile(r'(?:Invalid user|Connection closed by invalid user|Disconnected from invalid user) (\S*) ?(?:from )?(\d+\.\d+\.\d+\.\d+|[0-9a-f:]+:[0-9a-f:]+)')
RX_OK = re.compile(r'Accepted (\S+) for (\S+) from (\S+) port')


def run(cmd, timeout=30, cwd=None, inp=None):
    try:
        r = subprocess.run(cmd, cwd=cwd, input=inp, capture_output=True, timeout=timeout)
        return r.returncode, r.stdout.decode('utf-8', 'replace')
    except (OSError, subprocess.SubprocessError) as e:
        return -1, str(e)


def sha_file(p):
    try:
        with open(p, 'rb') as f:
            return hashlib.sha256(f.read()).hexdigest()[:20]
    except OSError:
        return None


def snapshot_files():
    paths = set(WATCH_FILES)
    for g in WATCH_GLOBS:
        paths.update(glob.glob(g))
    return {p: sha_file(p) for p in sorted(paths) if os.path.isfile(p)}


def users():
    out = []
    try:
        for line in open('/etc/passwd', encoding='utf-8', errors='replace'):
            f = line.strip().split(':')
            if len(f) >= 7 and (f[2] == '0' or not re.search(r'(nologin|false|sync|shutdown|halt)$', f[6])):
                out.append({'user': f[0], 'uid': f[2], 'shell': f[6]})
    except OSError:
        pass
    return out


def own_client(p):
    """26.12 (задача 90): часы и сеть самой системы спрашивают время и адреса с каждый раз нового номера UDP — это не открытый порт. Дважды за два дня пришла ложная тревога."""
    proto, _, proc = p.partition(' ')
    return proto.startswith('udp/') and proc in ('systemd-timesyn', 'systemd-resolve', 'systemd-network', 'chronyd', 'ntpd', 'dhclient')


def ports():
    rc, out = run(['ss', '-H', '-ltnup'], 15)
    res = set()
    for line in out.splitlines() if rc == 0 else []:
        parts = line.split()
        if len(parts) < 5:
            continue
        local = parts[4]
        addr, _, port = local.rpartition(':')
        if addr.strip('[]').startswith(('127.', '::1')) or addr.startswith('[::ffff:127.'):
            continue
        proc = re.search(r'"([^"]+)"', line)
        res.add('%s/%s %s' % (parts[0], port, proc.group(1) if proc else '?'))
    return sorted(res)


def parse_ssh(text):
    """Строки journalctl -o short-unix → удачные входы и неудачные попытки по адресам (с именами)."""
    ok, fails = [], {}
    for line in text.splitlines():
        ts = line.split(' ', 1)[0]
        try:
            t = float(ts)
        except ValueError:
            t = time.time()
        m = RX_OK.search(line)
        if m:
            ok.append({'at': int(t), 'method': m.group(1), 'user': m.group(2), 'ip': m.group(3)})
            continue
        m = RX_FAIL.search(line)
        if m:
            d = fails.setdefault(m.group(2), {'n': 0, 'users': {}})
            d['n'] += 1
            d['users'][m.group(1)] = d['users'].get(m.group(1), 0) + 1
            continue
        m = RX_INVALID.search(line)
        if m:
            d = fails.setdefault(m.group(2), {'n': 0, 'users': {}})
            if m.group(1):
                d['users'][m.group(1)] = d['users'].get(m.group(1), 0)
            if line.find('Connection closed by invalid user') >= 0 or line.find('Disconnected from invalid user') >= 0:
                d['n'] += 0   # тот же заход уже посчитан по «Failed …» или будет посчитан
    return ok, fails


def f2b():
    out = {}
    for jail in ('sshd', 'recidive'):
        rc, st = run(['fail2ban-client', 'status', jail], 15)
        if rc != 0:
            continue
        num = lambda k: next((int(x) for x in re.findall(k + r':\s*(\d+)', st)), None)
        ips = re.search(r'Banned IP list:\s*(.*)', st)
        out[jail] = {'failed_total': num('Total failed'), 'banned_now': num('Currently banned'), 'banned_total': num('Total banned'),
                     'banned': (ips.group(1).split() if ips else [])[:200]}
    return out


def geo(ips, cache):
    """Страна и провайдер для адресов (кэш 30 дней). ip-api.com: до 100 адресов за запрос, без ключа."""
    now = time.time()
    need = [ip for ip in dict.fromkeys(ips) if ip and (ip not in cache or now - cache[ip].get('t', 0) > GEO_DAYS * 86400)][:100]
    if need:
        try:
            req = urllib.request.Request('http://ip-api.com/batch?fields=status,query,country,countryCode,city,isp,org,as',
                                         data=json.dumps(need).encode(), headers={'Content-Type': 'application/json'})
            for r in json.load(urllib.request.urlopen(req, timeout=8)):
                if r.get('status') == 'success':
                    cache[r['query']] = {'cc': r.get('countryCode'), 'country': r.get('country'), 'city': r.get('city'),
                                         'isp': r.get('isp') or r.get('org'), 'as': (r.get('as') or '')[:60], 't': now}
        except Exception:   # noqa — без страны тоже работаем
            pass
    return {ip: cache.get(ip) for ip in ips}


def where(g):
    if not g:
        return 'страна неизвестна'
    return ', '.join(x for x in (g.get('country'), g.get('city'), g.get('isp')) if x)


class Studio:
    def __init__(self, a):
        self.a = a

    def psql(self, sql, **v):
        args = ['docker', 'compose', 'exec', '-T', self.a.pg, 'psql', '-X', '-q', '-At', '-v', 'ON_ERROR_STOP=1', '-U', self.a.pg_user, '-d', self.a.pg_db]
        for k, val in v.items():
            args += ['-v', '%s=%s' % (k, val)]
        return run(args, 60, cwd=self.a.dir, inp=sql.encode())

    def save(self, key, value):
        return self.psql("INSERT INTO studio_settings (workspace_id, key, value, updated_at) VALUES ('main', :'k', :'v'::jsonb, now()) "
                         "ON CONFLICT (workspace_id, key) DO UPDATE SET value = EXCLUDED.value, updated_at = now();\n",
                         k=key, v=json.dumps(value, ensure_ascii=False))[0]

    def notify(self, text):
        return self.psql("INSERT INTO studio_outbox (text, kind) VALUES (:'t', 'security');\n", t=text)[0]

    def busy(self):
        rc, out = self.psql("SELECT count(*) FROM k_episodes WHERE status IN ('recording', 'rendering', 'publishing', 'publish_requested', 'redo') "
                            "AND updated_at > now() - interval '3 hours';\n")
        return rc != 0 or out.strip() not in ('', '0')


def compose_state(a):
    rc, out = run(['docker', 'compose', 'ps', '-a', '--format', '{{.Service}}|{{.State}}'], 30, cwd=a.dir)
    return dict(l.split('|', 1) for l in out.splitlines() if '|' in l) if rc == 0 else {}


def strangers(a):
    project = os.path.basename(os.path.abspath(a.dir))
    rc, out = run(['docker', 'ps', '--format', '{{.Names}}|{{.Image}}|{{.Label "com.docker.compose.project"}}'], 30)
    res = []
    for l in out.splitlines() if rc == 0 else []:
        n, img, proj = (l.split('|') + ['', '', ''])[:3]
        if proj != project:
            res.append({'name': n, 'image': img, 'project': proj})
    return res


def top_cpu():
    rc, out = run(['ps', '-eo', 'pid,user,comm,%cpu', '--sort=-%cpu', '--no-headers'], 15)
    return [' '.join(l.split()) for l in out.splitlines()[:5]] if rc == 0 else []


def week_digest(st, geo_cache):
    days = sorted(st.get('days', {}).items())[-7:]
    agg = {}
    for _, d in days:
        for ip, v in d.items():
            x = agg.setdefault(ip, {'n': 0, 'users': {}})
            x['n'] += v['n']
            for u, c in v['users'].items():
                x['users'][u] = x['users'].get(u, 0) + c
    tries = sum(v['n'] for v in agg.values())
    by_cc = {}
    for ip, v in agg.items():
        c = (geo_cache.get(ip) or {}).get('country') or '?'
        by_cc[c] = by_cc.get(c, 0) + 1
    users_cnt = {}
    for v in agg.values():
        for u, c in v['users'].items():
            users_cnt[u] = users_cnt.get(u, 0) + max(1, c)
    top_cc = ', '.join('%s %d' % kv for kv in sorted(by_cc.items(), key=lambda kv: -kv[1])[:4] if kv[0] != '?') or '—'
    top_u = ', '.join(u for u, _ in sorted(users_cnt.items(), key=lambda kv: -kv[1])[:6]) or '—'
    ok = [x for x in st.get('accepted', []) if x['at'] > time.time() - 7 * 86400]
    f = st.get('f2b', {}).get('sshd', {})
    return (f'🛡 Неделя на сервере: попыток подобрать пароль SSH — {tries} с {len(agg)} адресов '
            f'(по странам, адресов: {top_cc}). Пробовали имена: {top_u}. fail2ban забанил всего {f.get("banned_total", "?")}, '
            f'сейчас в бане {f.get("banned_now", "?")}. Входов на сервер за неделю: {len(ok)}'
            + (' (' + '; '.join(f'{x["user"]} из {x["ip"]}' for x in ok[-3:]) + ')' if ok else '') + '. '
            f'Изменений системы без Claude: {st.get("changes_week", 0)}. Это боты, которые перебирают все сервера интернета; пароль не подобран.')


def check(a, st, studio, now=None):
    now = now or time.time()
    alerts = []   # (ключ, текст)
    # 1. SSH
    since = st.get('journal_at') or (now - 600)
    rc, text = run(['journalctl', '_COMM=sshd', '_COMM=sshd-session', '--since', '@%d' % int(since), '-o', 'short-unix', '-q', '--no-pager'], 60)
    st['journal_at'] = now
    ok, fails = parse_ssh(text if rc == 0 else '')
    day = dt.datetime.fromtimestamp(now).strftime('%Y-%m-%d')
    days = st.setdefault('days', {})
    dd = days.setdefault(day, {})
    for ip, v in fails.items():
        x = dd.setdefault(ip, {'n': 0, 'users': {}})
        x['n'] += v['n']
        for u, c in v['users'].items():
            x['users'][u] = x['users'].get(u, 0) + c
        if len(x['users']) > 12:
            x['users'] = dict(sorted(x['users'].items(), key=lambda kv: -kv[1])[:12])
    for k in sorted(days)[:-8]:
        days.pop(k, None)
    gcache = st.setdefault('geo', {})
    if ok:
        g = geo([x['ip'] for x in ok], gcache)
        for x in ok:
            x['where'] = where(g.get(x['ip']))
            st.setdefault('accepted', []).append(x)
            t = dt.datetime.fromtimestamp(x['at']).strftime('%d.%m %H:%M')
            alerts.append((f'ssh-ok:{x["ip"]}:{x["user"]}', f'🔐 Вход на сервер по SSH: пользователь {x["user"]}, адрес {x["ip"]} ({x["where"]}), '
                           f'способ: {"пароль" if x["method"] == "password" else x["method"]}, {t} (время сервера). Если это не ты — срочно напиши Claude «чужой вход на сервер».'))
        st['accepted'] = st['accepted'][-30:]
    # 2. fail2ban
    st['f2b'] = f2b()
    # 3–4. файлы и пользователи
    files = snapshot_files()
    base = st.get('files')
    exp = set()
    try:
        with open(os.path.join(a.dir, EXPECTED)) as f:
            exp = {l.strip() for l in f if l.strip()}
        os.remove(os.path.join(a.dir, EXPECTED))
    except OSError:
        pass
    if base is not None:
        changed = sorted(p for p in set(base) | set(files) if base.get(p) != files.get(p))
        unexpected = [p for p in changed if not any(p == e or (e.endswith('/') and p.startswith(e)) for e in exp)]
        # обновление системы (unattended-upgrades) с прошлого раза: файлы пакетов и системные пользователи — не взлом
        try:
            pkg_ran = os.path.getmtime('/var/log/dpkg.log') > st.get('run_at', 0)
        except OSError:
            pkg_ran = False
        if pkg_ran:
            unexpected = [p for p in unexpected if p not in ('/etc/passwd', '/etc/group', '/etc/shadow', '/etc/gshadow')
                          and not (os.path.exists(p) and run(['dpkg', '-S', p], 10)[0] == 0)]
        if unexpected:
            st['changes_week'] = st.get('changes_week', 0) + 1
            st.setdefault('changes', []).append({'at': int(now), 'files': unexpected[:20]})
            st['changes'] = st['changes'][-20:]
            alerts.append(('files:' + hashlib.sha256('|'.join(unexpected).encode()).hexdigest()[:10],
                           '⚠️ На сервере изменились системные файлы: ' + ', '.join(unexpected[:8]) + (' и др.' if len(unexpected) > 8 else '') +
                           '. Сам Claude их сейчас не менял. Если это и не ты (и не обновление системы) — напиши Claude «проверь сервер».'))
    st['files'] = files
    st['run_at'] = now
    us = users()
    if st.get('users') is not None:
        old = {u['user'] for u in st['users']}
        new = [u for u in us if u['user'] not in old]
        if new:
            alerts.append(('users:' + ','.join(u['user'] for u in new), '⚠️ На сервере появился новый пользователь с входом: ' +
                           ', '.join(f'{u["user"]} (uid {u["uid"]})' for u in new) + '. Если это не ты — напиши Claude «проверь сервер».'))
    roots = [u['user'] for u in us if u['uid'] == '0' and u['user'] != 'root']
    if roots:
        alerts.append(('uid0:' + ','.join(roots), '🚨 На сервере есть второй root (права администратора): ' + ', '.join(roots) + '. Напиши Claude «проверь сервер».'))
    st['users'] = us
    # 5. порты
    ps = ports()
    if st.get('ports') is not None:
        new = [p for p in ps if p not in st['ports'] and p.split()[0].split('/')[-1] not in OK_PORTS and not own_client(p)]
        if new:
            alerts.append(('ports:' + ','.join(new), '⚠️ На сервере открылся новый порт для интернета: ' + ', '.join(new) + '. Если это не Claude — напиши «проверь сервер».'))
    st['ports'] = ps
    # 6. контейнеры
    strange = strangers(a)
    st['strangers'] = strange
    if strange:
        alerts.append(('cont:' + ','.join(x['name'] for x in strange), '⚠️ На сервере работает незнакомый контейнер: ' +
                       ', '.join(f'{x["name"]} ({x["image"]})' for x in strange[:5]) + '. Так прячут майнеры — напиши Claude «проверь сервер».'))
    cs = compose_state(a)
    streak = st.setdefault('down', {})
    for svc, state in cs.items():
        streak[svc] = streak.get(svc, 0) + 1 if state not in ('running', 'restarting') else 0
        if streak[svc] == 2:
            alerts.append((f'down:{svc}', f'⚠️ Не работает часть студии: {svc} (уже 10 минут, состояние «{state}»). Claude посмотрит.'))
    st['compose'] = cs
    # 7. нагрузка без монтажа
    l5 = os.getloadavg()[1]
    ncpu = os.cpu_count() or 1
    hot = l5 > ncpu * 1.5
    st['load'] = {'l5': round(l5, 2), 'cpus': ncpu}
    if hot and not studio.busy():
        st['hot'] = st.get('hot', 0) + 1
        if st['hot'] == 3:
            alerts.append(('hot', f'⚠️ Сервер загружен на полную {15} минут, а монтажа нет (нагрузка {l5:.1f} на {ncpu} ядра). Самые прожорливые: ' +
                           '; '.join(top_cpu()[:3]) + '. Так выглядит чужой майнер — напиши Claude «проверь нагрузку».'))
    else:
        st['hot'] = 0
    # атакующие: страны для свежих адресов (раз в час)
    if now - st.get('geo_at', 0) > 3600:
        st['geo_at'] = now
        recent = {}
        for d in list(days.values())[-2:]:
            for ip, v in d.items():
                recent[ip] = recent.get(ip, 0) + v['n']
        geo(sorted(recent, key=lambda i: -recent[i])[:60] + st['f2b'].get('sshd', {}).get('banned', [])[:40], gcache)
        for ip in [i for i, g in gcache.items() if now - g.get('t', 0) > GEO_DAYS * 86400]:
            gcache.pop(ip, None)
    # сводка раз в неделю: понедельник, 09:xx по времени сервера (10:xx по Софии)
    lt = dt.datetime.fromtimestamp(now)
    wk = lt.strftime('%G-%V')
    if lt.weekday() == 0 and lt.hour == 9 and st.get('weekly') != wk and st.get('files') is not None:
        st['weekly'] = wk
        alerts.append(('weekly:' + wk, week_digest(st, gcache)))
        st['changes_week'] = 0
    # отправка (одно и то же — не чаще раза в 6 часов)
    sent = st.setdefault('sent', {})
    out = []
    for key, txt in alerts:
        if now - sent.get(key, 0) < REPEAT_S:
            continue
        sent[key] = now
        out.append(txt)
    for k in [k for k, t in sent.items() if now - t > 7 * 86400]:
        sent.pop(k, None)
    return out


def report(st):
    days = sorted(st.get('days', {}).items())
    today = days[-1][1] if days else {}
    week = {}
    for _, d in days[-7:]:
        for ip, v in d.items():
            x = week.setdefault(ip, {'n': 0, 'users': {}})
            x['n'] += v['n']
            for u, c in v['users'].items():
                x['users'][u] = x['users'].get(u, 0) + c
    g = st.get('geo', {})
    top = sorted(week.items(), key=lambda kv: -kv[1]['n'])[:25]
    return {'at': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'),
            'ssh': {'accepted': st.get('accepted', [])[-10:], 'failed_today': sum(v['n'] for v in today.values()), 'ips_today': len(today),
                    'failed_7d': sum(v['n'] for v in week.values()), 'ips_7d': len(week),
                    'top_7d': [{'ip': ip, 'tries': v['n'], 'users': sorted(v['users'], key=lambda u: -v['users'][u])[:6],
                                'where': where(g.get(ip)), 'cc': (g.get(ip) or {}).get('cc')} for ip, v in top]},
            'fail2ban': {k: {x: y for x, y in v.items() if x != 'banned'} | {'banned_sample': v.get('banned', [])[:15]} for k, v in st.get('f2b', {}).items()},
            'integrity': {'files': len(st.get('files') or {}), 'changes': st.get('changes', [])[-5:]},
            'users': st.get('users'), 'ports': st.get('ports'), 'strangers': st.get('strangers'), 'compose': st.get('compose'),
            'load': st.get('load'), 'weekly_sent': st.get('weekly')}


def selftest():
    sample = '\n'.join([
        '1734520000.1 vmi sshd[1]: Invalid user admin from 45.1.2.3 port 5000',
        '1734520001.1 vmi sshd[1]: Failed password for invalid user admin from 45.1.2.3 port 5000 ssh2',
        '1734520002.1 vmi sshd[2]: Failed password for root from 45.1.2.3 port 5001 ssh2',
        '1734520003.1 vmi sshd[3]: Failed password for root from 2001:db8::7 port 5002 ssh2',
        '1734520004.1 vmi sshd[4]: Connection closed by invalid user oracle 61.2.3.4 port 6000 [preauth]',
        '1734520005.1 vmi sshd[5]: Accepted password for root from 85.1.1.1 port 7000 ssh2',
    ])
    ok, fails = parse_ssh(sample)
    assert ok == [{'at': 1734520005, 'method': 'password', 'user': 'root', 'ip': '85.1.1.1'}], ok
    assert fails['45.1.2.3']['n'] == 2 and set(fails['45.1.2.3']['users']) == {'admin', 'root'}, fails
    assert fails['2001:db8::7']['n'] == 1 and 'oracle' in fails['61.2.3.4']['users'], fails
    ok2, f2 = parse_ssh('1734520000.1 vmi sshd[1]: Invalid user test from 9.9.9.9 port 1')
    assert 'test' in f2['9.9.9.9']['users'] and f2['9.9.9.9']['n'] == 0, f2
    st = {'days': {'2026-12-14': {'1.1.1.1': {'n': 40, 'users': {'root': 30, 'admin': 10}}}, '2026-12-15': {'2.2.2.2': {'n': 5, 'users': {'ubuntu': 5}}}},
          'f2b': {'sshd': {'banned_total': 12, 'banned_now': 3}}, 'accepted': []}
    txt = week_digest(st, {'1.1.1.1': {'country': 'Китай'}, '2.2.2.2': {'country': 'США'}})
    assert '45 с 2 адресов' in txt and 'root' in txt and 'Китай 1' in txt, txt
    r = report(st | {'geo': {'1.1.1.1': {'country': 'Китай', 'isp': 'X'}}})
    assert r['ssh']['failed_7d'] == 45 and r['ssh']['top_7d'][0]['ip'] == '1.1.1.1' and 'Китай' in r['ssh']['top_7d'][0]['where'], r
    print('selftest ok')
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', default='/opt/n8n')
    ap.add_argument('--pg', default='postgres')
    ap.add_argument('--pg-user', default='bot')
    ap.add_argument('--pg-db', default='bot_memory')
    ap.add_argument('--selftest', action='store_true')
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    p = os.path.join(a.dir, STATE)
    try:
        st = json.load(open(p))
    except (OSError, ValueError):
        st = {}
    studio = Studio(a)
    first = 'files' not in st
    msgs = check(a, st, studio)
    if first:
        msgs = [m for m in msgs if m.startswith('🔐')]   # первый запуск — запоминаем, как есть; сообщаем только о входах
    tmp = p + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(st, f, ensure_ascii=False)
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)
    studio.save('host:security_watch', report(st))
    for m in msgs:
        studio.notify(m)
    if msgs or first:
        print(time.strftime('%F %T'), 'сторож: сообщений %d%s' % (len(msgs), ' (первый запуск — запомнил систему)' if first else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
