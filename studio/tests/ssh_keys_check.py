"""SSH только по ключу (deploy/ssh_keys.py, 25.12, задача 84).
1) Разбор файла ключей: ed25519, ecdsa, sk — да; короткий RSA, битый base64, чужой тип внутри, строки с command=… и закрытый ключ — нет.
2) Блок в authorized_keys: чужие строки целы, наш блок заменяется, а не копится; ключ убрали из файла — уходит и с сервера.
3) Журнал sshd: считается только вход ключом из нашего файла под root.
4) По-настоящему (root и sshd на машине, порт 22 свободен): сервер с паролем → ключ добавлен, пароль ещё работает → вошли ключом → пароль
   выключен, сервер предлагает только publickey, ключом входит по-прежнему → файл убрали руками → пароль открыт, скрипт его сам не закрывает.
Запуск: python3 studio/tests/ssh_keys_check.py (шаг 4 — от root на одноразовой машине)"""
import base64
import importlib.util
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.realpath(os.path.join(HERE, '..', '..'))
SK = os.path.join(ROOT, 'deploy', 'ssh_keys.py')
spec = importlib.util.spec_from_file_location('sk', SK)
sk = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sk)
fails = 0


def check(cond, msg):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg)
    fails += 0 if cond else 1


def blob(kind, body=b'\x00\x00\x00\x20' + b'k' * 32):
    return base64.b64encode(len(kind).to_bytes(4, 'big') + kind.encode() + body).decode()


ED = 'ssh-ed25519 ' + blob('ssh-ed25519')
ok = sk.parse('\n'.join([
    '# комментарий', '', ED + ' телефон Алекса', ED + ' тот же ключ ещё раз', 'ecdsa-sha2-nistp256 ' + blob('ecdsa-sha2-nistp256') + ' ноутбук',
    'sk-ssh-ed25519@openssh.com ' + blob('sk-ssh-ed25519@openssh.com'), 'ssh-rsa ' + blob('ssh-rsa', b'r' * 260) + ' короткий',
    'ssh-ed25519 НЕ_BASE64 x', 'ssh-ed25519 ' + blob('ssh-rsa') + ' чужой-тип', 'command="rm -rf /" ' + ED, 'ssh-dss ' + blob('ssh-dss'),
    '-----BEGIN ' + 'OPENSSH PRIVATE KEY-----']))
check([k['type'] for k in ok] == ['ssh-ed25519', 'ecdsa-sha2-nistp256', 'sk-ssh-ed25519@openssh.com'], f'приняты только годные ключи: {[k["name"] for k in ok]}')
check(ok[0]['name'] == 'телефон-Алекса' and ok[2]['name'] == 'без-имени', 'имя устройства — без пробелов, пустое — «без имени»')
check(sk.parse(open(os.path.join(ROOT, 'deploy/ssh/authorized_keys'), encoding='utf-8').read()) is not None, 'файл ключей в репозитории читается')

old = 'ssh-ed25519 AAAAsomeone чужой\n\n'
one = sk.with_block(old, ok[:1])
check(one.startswith('ssh-ed25519 AAAAsomeone чужой\n') and one.count('# >>> studio') == 1 and ED in one, 'чужая строка цела, наш блок добавлен')
two = sk.with_block(one, ok[1:2])
check(two.count('# >>> studio') == 1 and ED not in two and 'ноутбук' in two, 'блок заменяется: убрали ключ из файла — ушёл с сервера')
check(sk.with_block(two, []) == 'ssh-ed25519 AAAAsomeone чужой\n' and sk.with_block('', []) == '', 'ключей нет — блока нет')

fp = ok[0]['fp']
J = f"""1766650000.111111 vmi sshd[1]: Failed password for root from 1.2.3.4 port 5 ssh2
1766650001.111111 vmi sshd[1]: Accepted password for root from 1.2.3.4 port 5 ssh2
1766650002.111111 vmi sshd[1]: Accepted publickey for root from 1.2.3.4 port 5 ssh2: ED25519 SHA256:чужой
1766650003.111111 vmi sshd[1]: Accepted publickey for ubuntu from 1.2.3.4 port 5 ssh2: ED25519 {fp}
1766650004.111111 vmi sshd-session[9]: Accepted publickey for root from 5.6.7.8 port 5 ssh2: ED25519 {fp}
"""
check(sk.used(J, {fp}) == {fp: (1766650004, '5.6.7.8')}, 'засчитан только вход root нашим ключом')


def port_free():
    with socket.socket() as s:
        return s.connect_ex(('127.0.0.1', 22)) != 0


if os.geteuid() != 0 or not shutil.which('sshd') or not port_free() or os.path.exists('/opt/n8n/docker-compose.yml'):
    print('ПРОПУСК шага 4: нужен root, sshd и свободный порт 22')
else:
    W = tempfile.mkdtemp(prefix='sshk-')
    D, BIN = os.path.join(W, 'd'), os.path.join(W, 'bin')
    os.makedirs(D), os.makedirs(BIN)
    os.makedirs('/run/sshd', exist_ok=True)
    LOG, AUTH, CONF = os.path.join(W, 'sshd.log'), '/root/.ssh/authorized_keys', '/etc/ssh/sshd_config.d/00-studio-keys-only.conf'
    saved = open(AUTH).read() if os.path.exists(AUTH) else None
    main_conf = open('/etc/ssh/sshd_config').read()
    os.path.exists(CONF) and os.remove(CONF)
    open('/etc/ssh/sshd_config.d/50-test-cloud.conf', 'w').write('PasswordAuthentication yes\nPermitRootLogin yes\n')     # как ставит провайдер
    subprocess.run(['ssh-keygen', '-A'], capture_output=True)
    P = subprocess.Popen([shutil.which('sshd'), '-D', '-E', LOG])
    # вместо systemd: reload — HUP процессу; журнал — файл sshd со временем впереди
    open(os.path.join(BIN, 'systemctl'), 'w').write(f'#!/bin/sh\n[ "$2" = ssh ] && kill -HUP {P.pid}\nexit 0\n')
    open(os.path.join(BIN, 'journalctl'), 'w').write(f'#!/bin/sh\nsed "s/^/$(date +%s).000000 vmi sshd[1]: /" {LOG}\n')
    for n in os.listdir(BIN):
        os.chmod(os.path.join(BIN, n), 0o755)
    env = {**os.environ, 'PATH': BIN + ':' + os.environ['PATH']}
    keys = os.path.join(W, 'authorized_keys')
    subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-f', W + '/id'], check=True)

    def step(text=None):
        if text is not None:
            open(keys, 'w').write(text)
        r = subprocess.run([sys.executable, '-I', SK, '--dir', D, '--keys', keys], capture_output=True, text=True, env=env, timeout=120)
        if r.returncode:
            print(r.stderr)
        return r.stdout

    def login():
        r = subprocess.run(['ssh', '-F', '/dev/null', '-i', W + '/id', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=no', '-o', 'UserKnownHostsFile=/dev/null',
                            'root@127.0.0.1', 'echo вошёл'], capture_output=True, text=True, timeout=30)
        return 'вошёл' in r.stdout
    try:
        time.sleep(1)
        check(step('# пусто\n') == '' and not os.path.exists(CONF), 'ключей нет — ничего не делает')
        check(sk.offers() == 'publickey,password', f'сначала сервер предлагает и пароль ({sk.offers()})')
        out = step(open(W + '/id.pub').read())
        check('SAY:🔑' in out and 'Войди им один раз' in out and not os.path.exists(CONF), 'ключ добавлен, пароль пока не тронут')
        check(oct(os.stat(AUTH).st_mode & 0o777) == '0o600', 'права authorized_keys 600')
        check('/root/.ssh/' in open(D + '/.security-expected').read(), 'сторож предупреждён: это своя правка')
        check(step() == '' and sk.offers() == 'publickey,password', 'никто ключом не вошёл — пароль всё ещё работает')
        check(login(), 'вход ключом')
        time.sleep(1)
        out = step()
        check('SAY:🔐' in out and os.path.exists(CONF), 'после входа ключом пароль выключен: ' + out.splitlines()[0] if out else 'нет вывода')
        check(sk.offers() == 'publickey', f'сервер предлагает только ключ ({sk.offers()})')
        check(login(), 'ключом по-прежнему входит')
        out = step()
        check('SAY:' not in out and 'LOG:' not in out, 'дальше молчит')
        os.remove(CONF)
        subprocess.run([os.path.join(BIN, 'systemctl'), 'reload', 'ssh'])
        time.sleep(1)
        out = step()
        check('снова открыт' in out and not os.path.exists(CONF) and sk.offers() == 'publickey,password', 'файл убрали в консоли — пароль открыт, скрипт об этом сказал и не спорит')
        check('снова открыт' not in step(), 'и сказал один раз')
        # ключ добавили прямо на сервер (Termius → Export to host), в репозитории ключей нет; зашли им раньше, чем скрипт его увидел
        os.remove(D + '/.ssh-keys.json')
        open(AUTH, 'w').write('ssh-ed25519 AAAAмусор битый\n' + open(W + '/id.pub').read().strip() + '-телефон\n')
        os.utime(AUTH, (time.time() - 60,) * 2)
        open(LOG, 'w').close()
        check(login(), 'вошёл ключом, который добавил сам')
        time.sleep(1)
        out = step('# пусто\n')
        check('На сервере новый ключ' in out and 'SAY:🔐' in out and os.path.exists(CONF), 'ключ, добавленный прямо на сервер, засчитан: пароль выключен', )
        check('телефон' in open(AUTH).read() and '# >>> studio' not in open(AUTH).read(), 'сам файл ключей при этом не тронут')
        out = step()
        check('SAY:' not in out and 'LOG:' not in out, 'и дальше молчит')
        os.remove(CONF)
        os.remove(AUTH)
        subprocess.run([os.path.join(BIN, 'systemctl'), 'reload', 'ssh'])
        time.sleep(1)
        # настройку перебивает другой файл — всё вернуть
        os.remove(D + '/.ssh-keys.json')
        open('/etc/ssh/sshd_config.d/00-aaa.conf', 'w').write('PasswordAuthentication yes\n')
        step(open(W + '/id.pub').read())
        login()
        time.sleep(1)
        out = step()
        check('выключить не вышло' in out and not os.path.exists(CONF), 'настройку перебивает другой файл — откатил и записал почему')
        st = json.load(open(D + '/.ssh-keys.json'))
        check(st['tries']['n'] >= 1 and not st.get('only_at'), 'считает попытки, не объявляет «готово»')
    finally:
        P.terminate()
        for f in (CONF, '/etc/ssh/sshd_config.d/50-test-cloud.conf', '/etc/ssh/sshd_config.d/00-aaa.conf'):
            os.path.exists(f) and os.remove(f)
        open('/etc/ssh/sshd_config', 'w').write(main_conf)
        if saved is None:
            os.path.exists(AUTH) and os.remove(AUTH)
        else:
            open(AUTH, 'w').write(saved)
        shutil.rmtree(W, ignore_errors=True)
print('\nИТОГ:', 'всё прошло' if not fails else f'ошибок {fails}')
sys.exit(1 if fails else 0)
