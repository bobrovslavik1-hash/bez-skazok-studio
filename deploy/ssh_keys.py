#!/usr/bin/env python3
"""Вход на сервер по SSH — только по ключу (25.12, задача 84, «да» Алекса). Запускает update.sh раз в 5 минут, от root.

  1. Открытые ключи берём из deploy/ssh/authorized_keys (код, который прошёл проверку подписи) и кладём в /root/.ssh/authorized_keys своим блоком.
     Чужих строк в этом файле не трогаем. Ключ, который добавили прямо на сервер (Termius → Export), тоже видим и засчитываем.
  2. Пароль НЕ выключаем, пока кто-то не вошёл одним из этих ключей: так нельзя остаться без доступа. Вход видно в журнале sshd по отпечатку ключа.
  3. Вошли — кладём /etc/ssh/sshd_config.d/00-studio-keys-only.conf (пароли выключены для всех, root — только ключом), проверяем sshd -t,
     перечитываем настройки и пробуем войти паролем сами: сервер обязан предлагать только ключ. Не вышло — убираем файл, всё как было.
  4. Вернуть вход по паролю (потеряли все ключи) — в веб-консоли провайдера, она работает без SSH:
         rm /etc/ssh/sshd_config.d/00-studio-keys-only.conf && systemctl restart ssh
     Сам скрипт после этого пароль снова не выключит — только скажет в Telegram, что вход по паролю открыт.

Печатает строки для update.sh: «LOG:…» — в журнал, «SAY:…» — в Telegram (\\n — перенос строки). Закрытых ключей здесь нет и быть не может.
    python3 -I ssh_keys.py --dir /opt/n8n --keys …/deploy/ssh/authorized_keys"""
import argparse
import base64
import binascii
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import time

TYPES = ('ssh-ed25519', 'sk-ssh-ed25519@openssh.com', 'ecdsa-sha2-nistp256', 'ecdsa-sha2-nistp384', 'ecdsa-sha2-nistp521',
         'sk-ecdsa-sha2-nistp256@openssh.com', 'ssh-rsa')
BEGIN, END = '# >>> studio: ключи из deploy/ssh/authorized_keys, руками не править', '# <<< studio'
CONF = ('# Студия «Без сказок» (25.12, задача 84): вход только по ключу. Вернуть пароль: rm этот файл && systemctl restart ssh\n'
        'PasswordAuthentication no\nKbdInteractiveAuthentication no\nPermitRootLogin prohibit-password\nPubkeyAuthentication yes\n')
RX_OK = re.compile(r'^(\d+)(?:\.\d+)?\s.*Accepted publickey for root from (\S+) port \d+ ssh2: \S+ (SHA256:[A-Za-z0-9+/]+)')


def parse(text: str) -> list:
    """Строки ключей без параметров. Битые и чужие форматы пропускаем: лучше меньше ключей, чем строка с command=…"""
    out, seen = [], set()
    for line in text.splitlines():
        p = line.split(None, 2)
        if len(p) < 2 or p[0] not in TYPES:
            continue
        try:
            raw = base64.b64decode(p[1], validate=True)
        except (binascii.Error, ValueError):
            continue
        n = int.from_bytes(raw[:4], 'big')
        if raw[4:4 + n].decode('ascii', 'replace') != p[0]:     # внутри ключа написан его тип — должен совпасть
            continue
        if p[0] == 'ssh-rsa' and len(raw) < 380:                # RSA короче 3072 бит не берём
            continue
        fp = 'SHA256:' + base64.b64encode(hashlib.sha256(raw).digest()).decode().rstrip('=')
        if fp in seen:
            continue
        seen.add(fp)
        name = re.sub(r'[^\w.@+-]+', '-', p[2].strip())[:40] if len(p) > 2 else ''
        out.append({'type': p[0], 'key': p[1], 'name': name or 'без-имени', 'fp': fp})
    return out


def with_block(old: str, keys: list) -> str:
    """Содержимое authorized_keys с нашим блоком; остальное — как было."""
    keep, skip = [], False
    for line in old.splitlines():
        if line.startswith('# >>> studio'):
            skip = True
        elif line.startswith('# <<< studio'):
            skip = False
        elif not skip:
            keep.append(line)
    while keep and not keep[-1].strip():
        keep.pop()
    block = [BEGIN, *(f"{k['type']} {k['key']} {k['name']}" for k in keys), END] if keys else []
    return '\n'.join(keep + block) + ('\n' if keep or block else '')


def outside(old: str) -> str:
    """Что в authorized_keys лежит вне нашего блока."""
    return re.sub(r'(?ms)^# >>> studio.*?^# <<< studio[^\n]*\n?', '', old)


def used(journal: str, fps: set) -> dict:
    """Кто входил нашими ключами: отпечаток → (время, адрес) последнего входа."""
    out = {}
    for line in journal.splitlines():
        m = RX_OK.match(line)
        if m and m.group(3) in fps:
            out[m.group(3)] = (int(m.group(1)), m.group(2))
    return out


def sh(cmd, timeout=30):
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr).decode('utf-8', 'replace')
    except (OSError, subprocess.SubprocessError) as e:
        return -1, str(e)


def write(path: str, text: str, mode: int) -> None:
    tmp = path + '.studio-tmp'
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def offers() -> str:
    """Что sshd предлагает тому, кто пришёл без ключа: «publickey» или «publickey,password». Пусто — проверить не вышло."""
    _, out = sh(['ssh', '-F', '/dev/null', '-o', 'BatchMode=yes', '-o', 'PubkeyAuthentication=no', '-o', 'PreferredAuthentications=password,keyboard-interactive',
                 '-o', 'StrictHostKeyChecking=no', '-o', 'UserKnownHostsFile=/dev/null', '-o', 'ConnectTimeout=8', 'root@127.0.0.1', 'true'], 20)
    m = re.search(r'Permission denied \(([^)]*)\)', out)
    return m.group(1) if m else ''


def setting(name: str) -> str:
    rc, out = sh(['sshd', '-T'])
    return next((ln.split(None, 1)[1].strip() for ln in out.splitlines() if ln.lower().startswith(name + ' ')), '') if rc == 0 else ''


def keys_only(conf: str) -> str:
    """Выключить пароли. '' — получилось; иначе — почему нет (и всё возвращено)."""
    write(conf, CONF, 0o644)

    def back(why):
        os.remove(conf)
        reload_()
        return why
    os.makedirs('/run/sshd', 0o755, exist_ok=True)      # Ubuntu 24.04 создаёт её, только когда кто-то подключён; без неё sshd -t падает
    rc, out = sh(['sshd', '-t'])
    if rc != 0:
        return back('sshd не принял настройку: ' + out.strip()[-160:])
    reload_()
    time.sleep(2)
    if setting('passwordauthentication') != 'no' or setting('pubkeyauthentication') != 'yes':
        return back('настройка не подействовала (её перебивает другой файл)')
    o = offers()
    if o and o != 'publickey':
        return back(f'сервер всё ещё предлагает: {o}')
    return ''


def reload_():
    if sh(['systemctl', 'reload', 'ssh'])[0] != 0:
        sh(['systemctl', 'try-restart', 'ssh'])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', default='/opt/n8n')
    ap.add_argument('--keys', required=True)
    ap.add_argument('--home', default='/root/.ssh')
    ap.add_argument('--conf', default='/etc/ssh/sshd_config.d/00-studio-keys-only.conf')
    a = ap.parse_args()
    state_p, auth = os.path.join(a.dir, '.ssh-keys.json'), os.path.join(a.home, 'authorized_keys')
    try:
        st = json.load(open(state_p, encoding='utf-8'))
    except (OSError, ValueError):
        st = {}
    st0 = json.dumps(st, sort_keys=True)
    keys = parse(open(a.keys, encoding='utf-8').read()) if os.path.isfile(a.keys) else []
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')

    # 1) ключи — на место
    try:
        old = open(auth, encoding='utf-8').read()
    except OSError:
        old = ''
    new = with_block(old, keys)
    here = {k['fp'] for k in keys}
    direct = [k for k in parse(outside(old)) if k['fp'] not in here]      # добавлены прямо на сервер
    was = st.get('keys') or {}
    if new != old and (keys or BEGIN[:12] in old):
        with open(os.path.join(a.dir, '.security-expected'), 'a', encoding='utf-8') as f:
            f.write(a.home.rstrip('/') + '/\n')
        os.makedirs(a.home, mode=0o700, exist_ok=True)
        os.chmod(a.home, 0o700)
        write(auth, new, 0o600)
        added = [k for k in keys if k['fp'] not in (st.get('keys') or {})]
        print('LOG:SSH: ключей на сервере ' + str(len(keys)) + (' — ' + ', '.join(k['name'] for k in keys) if keys else ''))
        if added:
            print('SAY:🔑 Ключ для входа на сервер принят: ' + ', '.join(k['name'] for k in added) + '.\\nВойди им один раз — после этого сервер сам выключит вход по паролю.'
                  if not st.get('only_at') else 'SAY:🔑 Новый ключ для входа на сервер принят: ' + ', '.join(k['name'] for k in added) + '.')
    if not keys and not direct and not was:
        return 0
    fresh = [k['name'] for k in direct if k['fp'] not in was]
    if fresh:
        print('LOG:SSH: на сервер добавили ключ — ' + ', '.join(fresh))
        print('SAY:🔑 На сервере новый ключ для входа: ' + ', '.join(fresh) + '. Добавил ты — войди им один раз, и сервер сам выключит вход по паролю.\\nНе ты — напиши Claude «чужой ключ на сервере».')
    try:      # добавленным на сервере верим с той минуты, как поменялся файл: зайти ключом могли раньше, чем мы его увидели
        at = min(now, dt.datetime.fromtimestamp(os.stat(auth).st_mtime, dt.timezone.utc).isoformat(timespec='seconds'))
    except OSError:
        at = now
    st['keys'] = {k['fp']: {'name': k['name'], 'added_at': (was.get(k['fp']) or {}).get('added_at') or (now if k['fp'] in here else at),
                            **({'used_at': was[k['fp']]['used_at']} if (was.get(k['fp']) or {}).get('used_at') else {})} for k in keys + direct}

    # 2) кто уже входил ключом
    since = min((v['added_at'] for v in st['keys'].values()), default=None)
    if since:
        _, j = sh(['journalctl', '-t', 'sshd', '-t', 'sshd-session', '-o', 'short-unix', '--no-pager', '--since', since.replace('T', ' ')[:19] + ' UTC'], 60)
        for fp, (at, _ip) in used(j, set(st['keys'])).items():
            st['keys'][fp]['used_at'] = dt.datetime.fromtimestamp(at, dt.timezone.utc).isoformat(timespec='seconds')

    # 3) пароль — вон, когда ключ проверен делом
    on = os.path.exists(a.conf)
    if st.get('only_at') and not on:
        if not st.get('reopened_at'):
            st['reopened_at'] = now
            print('LOG:SSH: файл «только по ключу» убрали руками — вход по паролю открыт')
            print('SAY:⚠️ Вход на сервер по паролю снова открыт (настройку убрали в консоли). Если это ты — напиши Claude «закрой пароль SSH», когда ключ будет готов. Если не ты — «проверь сервер».')
    elif not on:
        ok = [v['name'] for v in st['keys'].values() if v.get('used_at')]
        tries = st.get('tries') or {}
        if ok and tries.get('n', 0) < 3:
            with open(os.path.join(a.dir, '.security-expected'), 'a', encoding='utf-8') as f:
                f.write(os.path.dirname(a.conf) + '/\n')
            why = keys_only(a.conf)
            if why:
                st['tries'] = {'n': tries.get('n', 0) + 1, 'why': why, 'at': now}
                print('LOG:SSH: пароль выключить не вышло — ' + why)
                if st['tries']['n'] == 3:
                    print('SAY:⚠️ Вход по паролю на сервер выключить не получилось: ' + why + '. Всё работает как раньше, Claude посмотрит.')
            else:
                st['only_at'] = now
                st.pop('tries', None)
                print('LOG:SSH: вход только по ключу (проверен ключ: ' + ', '.join(ok) + ')')
                print('SAY:🔐 Вход на сервер теперь только по ключу (' + ', '.join(ok) + '). Подобрать пароль больше нельзя: сервер его не спрашивает.')
    if json.dumps(st, sort_keys=True) != st0:
        write(state_p, json.dumps(st, ensure_ascii=False, indent=1), 0o600)
        print('STATE:' + json.dumps({'keys': [{'name': v['name'], 'tail': fp[-6:], 'added_at': v['added_at'], 'used_at': v.get('used_at')} for fp, v in st['keys'].items()],
                                     'only_at': st.get('only_at'), 'reopened_at': st.get('reopened_at'), 'at': now}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
