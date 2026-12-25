#!/usr/bin/env python3
"""Закреплённые версии → на сервер (25.12, задача 84, «да» Алекса: «зафиксировать версии и обновиться»). Запускает update.sh от root.

Какая версия должна стоять, написано в deploy/docker-compose.override.tmpl (image: у n8n, Caddy, Postgres, RSSHub). Раньше стояло «latest»: после любого
пересоздания контейнера сервер мог сам уехать на новую версию (у n8n «latest» — это уже ветка 3). Теперь версия меняется только правкой этого файла —
то есть подписанным кодом. Этот скрипт замечает разницу между написанным и работающим и переводит сервис, по одному:

  • только когда сервер свободен: нет записи, монтажа и публикации, и не в часы съёмки (13:00–20:00 по Софии, пока выпуск дня не вышел);
  • сначала скачивает образ (простоя нет), потом останавливает сервис;
  • n8n: перед стартом новой версии — копия его базы рядом (на неделю) и сжатие; назад n8n без копии не умеет, поэтому откат — вместе с базой;
  • проверка делом: n8n — отвечает и включённых процессов столько же; Postgres — Студия его видит; Caddy — сайт открывается по HTTPS; RSSHub — отвечает;
  • не прошло — прежний образ (и база n8n) возвращаются сами, сообщение в Telegram; второй раз ту же версию не пробует, пока её не поменяют.

Сам Docker (движок, containerd, compose) — так же: нужная версия написана в deploy/docker-engine.txt. Установленная старее — обновляем, когда сервер
свободен; контейнеры при этом перезапускаются (≈ 1 минута). Новее написанной не трогаем.

Печатает «LOG:…», «SAY:…» и «STATE:…» (Студии) для update.sh. Состояние — /opt/n8n/.stack.json.
    python3 -I stack.py --dir /opt/n8n [--engine 29.10.2] [--stamp ОТМЕТКА] [--force]      --force — не ждать свободного часа (просьба Алекса, репетиция)"""
import argparse
import datetime as dt
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from zoneinfo import ZoneInfo

ORDER = ['rsshub', 'caddy', 'postgres', 'n8n']      # от безобидного к главному; Студия и сервер монтажа собираются из кода — ими занят update.sh
SOFIA = ZoneInfo('Europe/Sofia')
KEEP_DAYS = 7
LIMIT = int(os.environ.get('STUDIO_STACK_WAIT') or 420)      # сколько ждём ответа новой версии, секунд


def sh(cmd, cwd=None, inp=None, timeout=600):
    try:
        r = subprocess.run(cmd, cwd=cwd, input=inp, capture_output=True, timeout=timeout)
        return r.returncode, r.stdout.decode('utf-8', 'replace').strip(), r.stderr.decode('utf-8', 'replace').strip()
    except subprocess.TimeoutExpired:
        return -1, '', f'не ответил за {timeout} с'
    except OSError as e:
        return -1, '', str(e)


def log(text):
    print('LOG:' + text.replace('\n', ' '), flush=True)


def tell(text):
    print('SAY:' + text.replace('\n', '\\n'), flush=True)


class Stack:
    def __init__(self, d, pg='postgres', user='bot', name='bot_memory'):
        self.d, self.pg, self.user, self.name = d, pg, user, name

    def dc(self, *a, inp=None, timeout=600):
        return sh(['docker', 'compose', *a], self.d, inp, timeout)

    def sql(self, q):
        return self.dc('exec', '-T', self.pg, 'psql', '-tA', '-U', self.user, '-d', self.name, inp=(q + '\n').encode(), timeout=60)[1]

    def wanted(self) -> dict:
        rc, o, _ = self.dc('config', '--format', 'json', timeout=60)
        try:
            return {k: v['image'] for k, v in json.loads(o)['services'].items() if v.get('image') and not v.get('build') and k in ORDER} if rc == 0 else {}
        except (ValueError, KeyError):
            return {}

    def files(self) -> list:
        """-f … — файлы настроек, с которыми подняты контейнеры (нужны, только когда к ним добавляем ещё один)."""
        cid = self.dc('ps', '-a', '-q', 'postgres', timeout=60)[1].split()
        f = sh(['docker', 'inspect', '-f', '{{index .Config.Labels "com.docker.compose.project.config_files"}}', cid[0]])[1] if cid else ''
        f = [x for x in f.split(',') if x and os.path.isfile(x)] or [os.path.join(self.d, 'docker-compose.yml'), os.path.join(self.d, 'docker-compose.override.yml')]
        f += [x for x in [os.path.join(self.d, 'docker-compose.override.yml')] if x not in f and os.path.isfile(x)]
        return [y for x in f for y in ('-f', x)]

    def running(self, svc) -> dict:
        cid = self.dc('ps', '-a', '-q', svc, timeout=60)[1].split()
        if not cid:
            return {}
        rc, o, _ = sh(['docker', 'inspect', '-f', '{{.Config.Image}}|{{.Image}}|{{.State.Status}}', cid[0]])
        p = o.split('|')
        return {'image': p[0], 'id': p[1], 'state': p[2], 'cid': cid[0]} if rc == 0 and len(p) == 3 else {}

    def busy(self) -> str:
        """Почему сейчас нельзя: '' — можно. База не ответила — тоже нельзя."""
        n = self.sql("SELECT count(*) FROM k_episodes WHERE status IN ('recording', 'rendering', 'publishing', 'publish_requested', 'redo') AND updated_at > now() - interval '3 hours';")
        if n != '0':
            return 'идёт монтаж или публикация' if n.isdigit() else 'база не ответила'
        rc, j, _ = self.dc('exec', '-T', 'worker', 'python', '-c', "import json,urllib.request;print(json.load(urllib.request.urlopen('http://127.0.0.1:8080/health',timeout=5)).get('jobs_running',0))", timeout=40)
        if rc == 0 and j != '0':
            return 'сервер монтажа занят'
        h = dt.datetime.now(SOFIA).hour
        if 13 <= h < 20:
            out = self.sql("SELECT count(*) FROM k_episodes WHERE direction_id = 'news' AND coalesce(mode, '') = 'rec' AND status = 'published' AND "
                           "(updated_at AT TIME ZONE 'Europe/Sofia')::date = (now() AT TIME ZONE 'Europe/Sofia')::date;")
            if out in ('', '0'):
                return 'часы съёмки, выпуск дня ещё не вышел'
        return ''

    def http(self, svc, py):
        """Проверка изнутри контейнера Студии — она в той же сети."""
        return self.dc('exec', '-T', 'studio', 'python', '-c', py, timeout=40)

    # ---------- n8n: база рядом ----------
    def n8n_dir(self):
        cid = (self.running('n8n') or {}).get('cid')
        p = sh(['docker', 'inspect', '-f', '{{range .Mounts}}{{if eq .Destination "/home/node/.n8n"}}{{.Source}}{{end}}{{end}}', cid or 'нет'])[1]
        return p if p and os.path.isfile(os.path.join(p, 'database.sqlite')) else ''

    def n8n_active(self, p):
        try:
            con = sqlite3.connect('file:%s?mode=ro' % os.path.join(p, 'database.sqlite'), uri=True, timeout=20)
            n = con.execute('SELECT count(*) FROM workflow_entity WHERE active').fetchone()[0]
            con.close()
            return n
        except sqlite3.Error:
            return None

    def n8n_alive(self, want):
        """Отвечает и ведёт столько же процессов, сколько до обновления. Включённые спрашиваем у самого n8n его же ключом API из Студии."""
        rc, o, _ = self.http('n8n', "import json,os,urllib.request as u\n"
                             "u.urlopen('http://n8n:5678/healthz',timeout=5)\n"
                             "r=u.Request(os.environ.get('N8N_API_URL','http://n8n:5678/api/v1')+'/workflows?active=true&limit=250',headers={'X-N8N-API-KEY':os.environ.get('N8N_API_KEY','')})\n"
                             "print(len(json.load(u.urlopen(r,timeout=20))['data']))")
        return rc == 0 and o.isdigit() and (want is None or int(o.splitlines()[-1]) >= want)

    def alive(self, svc, want=None):
        if svc == 'n8n':
            return self.n8n_alive(want)
        if svc == 'postgres':
            return self.sql('SELECT 1;') == '1' and self.http(svc, "import urllib.request as u;u.urlopen('http://127.0.0.1:8000/api/health',timeout=5)")[0] == 0
        if svc == 'rsshub':
            return self.http(svc, "import urllib.request as u;u.urlopen('http://rsshub:1200/healthz',timeout=8)")[0] == 0
        if svc == 'caddy':
            try:
                host = next(m for m in re.findall(r'[a-z0-9.-]+\.sslip\.io', open(os.path.join(self.d, 'Caddyfile')).read()) if not m.startswith(('media.', 'studio.')))
            except (OSError, StopIteration):
                return False
            return sh(['curl', '-ksS', '-m', '15', '-o', '/dev/null', '-w', '%{http_code}', f'https://studio.{host}/api/health'])[1] == '200'
        return False

    def wait(self, svc, want=None, sec=LIMIT):
        t = time.time()
        while time.time() - t < sec:
            if os.environ.get('STUDIO_STACK_FAIL') != svc and self.alive(svc, want):
                return True
            if os.environ.get('STUDIO_STACK_FAIL') == svc and time.time() - t > 20:      # репетиция отката
                return False
            time.sleep(4)
        return False


def version(name):
    m = re.search(r':(\d+(?:\.\d+)*)', name.split('@')[0])
    return tuple(int(x) for x in m.group(1).split('.')) if m else ()


def short(name):
    return name.rsplit('/', 1)[-1].replace('@sha256:', ' …')[:28]


def move(s: Stack, svc: str, cur: dict, want: str) -> str:
    """Перевести один сервис. '' — получилось, иначе — почему нет (и всё возвращено)."""
    rc, _, e = s.dc('pull', '-q', svc, timeout=1500)
    if rc:
        return 'образ не скачался: ' + (e.splitlines() or ['?'])[-1][:160]
    t0, p, saved, n = time.time(), '', '', None
    old_ver = ''
    if svc == 'n8n':
        old_ver = s.dc('exec', '-T', 'n8n', 'n8n', '--version', timeout=60)[1].splitlines()[-1:]
        old_ver = old_ver[0].strip() if old_ver else ''
        if version(want) and version(':' + old_ver) and version(want) < version(':' + old_ver):
            return f'сейчас {old_ver}, а написано старее: назад n8n без копии базы не умеет'
        p = s.n8n_dir()
        n = s.n8n_active(p) if p else None
        if not p or n is None:
            return 'не нашёл базу n8n — без копии не обновляю'
        s.dc('stop', '-t', '90', 'n8n', timeout=200)
        saved = os.path.join(s.d, f'backup-n8n-{old_ver or "старая"}-{dt.datetime.now():%Y%m%d-%H%M}')
        os.makedirs(saved, mode=0o700, exist_ok=True)
        rc, _, e = sh(['cp', '-a', '--reflink=auto', *[os.path.join(p, f) for f in os.listdir(p) if f.startswith('database.sqlite') or f == 'config'], saved], timeout=900)
        if rc:
            s.dc('start', 'n8n')
            shutil.rmtree(saved, ignore_errors=True)
            return 'копия базы n8n не сделалась: ' + e[-160:]
        log(f'n8n: копия базы {old_ver} — {saved}')
        squeeze(p)
    rc, _, e = s.dc('up', '-d', '--no-deps', '--no-build', svc, timeout=600)
    good = rc == 0 and s.wait(svc, n)
    down = int(time.time() - t0)
    if good:
        log(f'{svc}: {short(cur["image"])} → {short(want)}, простой {down} с' + (f', включено процессов {n}' if n is not None else ''))
        if svc == 'n8n':
            new_ver = (s.dc('exec', '-T', 'n8n', 'n8n', '--version', timeout=60)[1].splitlines() or ['?'])[-1]
            if new_ver != old_ver:
                tell(f'✅ n8n обновлён: {old_ver} → {new_ver}. Процессов включено {n}, как было; не работал {down} с. Прежняя база лежит рядом {KEEP_DAYS} дней.')
        return ''
    why = (e.splitlines() or ['не ответил после запуска'])[-1][:160] if rc else 'не ответил после запуска'
    log(f'{svc}: {short(want)} не поднялся ({why}) — возвращаю {short(cur["image"])}')
    if saved:
        for f in os.listdir(p):
            if f.startswith('database.sqlite'):
                os.remove(os.path.join(p, f))
        sh(['cp', '-a', *[os.path.join(saved, f) for f in os.listdir(saved)], p], timeout=900)
    # прежний образ — дополнительным файлом настроек: основные файлы не трогаем, а в описи и копиях видно, что работает на самом деле
    with open('/tmp/studio-stack-back.yml', 'w', encoding='utf-8') as f:
        json.dump({'services': {svc: {'image': cur['image']}}}, f)
    s.dc(*s.files(), '-f', '/tmp/studio-stack-back.yml', 'up', '-d', '--no-deps', '--no-build', '--force-recreate', svc, timeout=600)
    os.environ.pop('STUDIO_STACK_FAIL', None)
    back = s.wait(svc, n)
    return why + ('; прежняя версия вернулась' if back else '; ПРЕЖНЯЯ ТОЖЕ НЕ ОТВЕЧАЕТ')


def squeeze(p):
    """Сжать базу n8n, пока он остановлен: место от удалённых запусков возвращается диску. Не вышло — не страшно, копия уже есть."""
    f = os.path.join(p, 'database.sqlite')
    st, was = os.stat(f), os.path.getsize(f)
    if shutil.disk_usage(p).free < was * 2.2:
        return log('n8n: базу не сжимаю — мало места')
    try:
        con = sqlite3.connect(f, isolation_level=None, timeout=30)
        con.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        con.execute('VACUUM')
        good = con.execute('PRAGMA quick_check').fetchone()[0] == 'ok'
        con.close()
        log(f'n8n: база сжата, {was // 1048576} → {os.path.getsize(f) // 1048576} МБ' + ('' if good else ' — ПРОВЕРКА НЕ ПРОШЛА'))
    except sqlite3.Error as e:
        log(f'n8n: база не сжалась: {e}')
    for x in os.listdir(p):      # файлы, которых коснулся root, — обратно пользователю n8n
        if x.startswith('database.sqlite'):
            os.chown(os.path.join(p, x), st.st_uid, st.st_gid)


def engine_now() -> str:
    return sh(['docker', 'version', '--format', '{{.Server.Version}}'])[1]


def docker_engine(s: Stack, want: str) -> str:
    """Движок Docker до написанной версии. '' — получилось, иначе — почему нет."""
    os.environ.update({'DEBIAN_FRONTEND': 'noninteractive', 'NEEDRESTART_SUSPEND': '1', 'LC_ALL': 'C'})
    was, n = engine_now(), s.n8n_active(s.n8n_dir() or '/нет')
    rc, _, e = sh(['apt-get', '-q', '-o', 'DPkg::Lock::Timeout=300', 'update'], timeout=600)
    _, o, _ = sh(['apt-cache', 'madison', 'docker-ce'])
    full = next((m.group(1) for m in re.finditer(r'\|\s*(\S+)\s*\|', o) if re.sub(r'^\d+:', '', m.group(1)).split('-')[0] == want), '')
    if not full:
        return f'версии {want} нет в репозитории Docker' + (f' (apt: {e[-120:]})' if rc else '')
    more = [p for p in ('containerd.io', 'docker-buildx-plugin', 'docker-compose-plugin', 'docker-ce-rootless-extras') if sh(['dpkg', '-s', p])[0] == 0]
    opt = ['-y', '-q', '-o', 'DPkg::Lock::Timeout=300', '-o', 'Dpkg::Options::=--force-confold']
    pk = [f'docker-ce={full}', f'docker-ce-cli={full}', *more]
    rc, _, e = sh(['apt-get', 'install', *opt, '--download-only', *pk], timeout=1200)      # сначала скачать: простоя ещё нет
    if rc:
        return 'не скачался: ' + e[-160:]
    t0 = time.time()
    rc, _, e = sh(['apt-get', 'install', *opt, *pk], timeout=1200)
    for _ in range(45):
        if sh(['docker', 'info'])[0] == 0:
            break
        time.sleep(4)
    s.dc('start', timeout=300)      # обычно поднимаются сами (restart: unless-stopped)
    bad = [x for x in ('postgres', 'caddy', 'n8n') if not s.wait(x, n if x == 'n8n' else None, 300)]
    now = engine_now()
    log(f'Docker {was} → {now or "?"}, простой {int(time.time() - t0)} с' + (f'; НЕ ОТВЕЧАЮТ: {", ".join(bad)}' if bad else '; всё поднялось') + (f'; apt: {e[-160:]}' if rc else ''))
    if bad:
        return 'после обновления не отвечают: ' + ', '.join(bad)
    if now != want:
        return 'apt не поставил: ' + (e[-160:] or f'осталась {now}')
    tell(f'✅ Docker на сервере обновлён: {was} → {now}, всё поднялось.')
    return ''


def cleanup(s: Stack, st: dict) -> None:
    """Копии базы n8n старше недели и образы прежних версий."""
    for f in os.listdir(s.d):
        p = os.path.join(s.d, f)
        if re.match(r'^backup-n8n-.+-\d{8}-\d{4}$', f) and time.time() - os.path.getmtime(p) > KEEP_DAYS * 86400:
            shutil.rmtree(p, ignore_errors=True)
            log(f'убрал старую копию базы n8n: {f}')
    for img, at in list((st.get('old_images') or {}).items()):
        if time.time() - at > KEEP_DAYS * 86400:
            sh(['docker', 'image', 'rm', img])      # образ ещё нужен — docker сам откажет
            st['old_images'].pop(img)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', default='/opt/n8n')
    ap.add_argument('--pg', default='postgres')
    ap.add_argument('--pg-user', default='bot')
    ap.add_argument('--pg-db', default='bot_memory')
    ap.add_argument('--engine', default='', help='какая версия движка Docker должна стоять (пусто — не трогать)')
    ap.add_argument('--stamp', default='', help='отметка update.sh: записать в .stack-ok, когда всё как написано')
    ap.add_argument('--force', action='store_true')
    a = ap.parse_args()
    s, sp = Stack(a.dir, a.pg, a.pg_user, a.pg_db), os.path.join(a.dir, '.stack.json')
    try:
        st = json.load(open(sp, encoding='utf-8'))
    except (OSError, ValueError):
        st = {}
    was = json.dumps(st, sort_keys=True)
    want, failed = s.wanted(), st.setdefault('failed', {})
    if not want:
        return 0      # compose не ответил — в другой раз
    todo = []
    for svc in ORDER:
        cur = s.running(svc) if svc in want else {}
        if cur and cur['image'] != want[svc] and failed.get(svc) != want[svc]:
            todo.append((svc, cur))
    have = engine_now() if a.engine else ''
    eng = bool(have) and version(':' + have) < version(':' + a.engine) and failed.get('docker') != a.engine
    if todo or eng:
        plan = [f'{x} → {short(want[x])}' for x, _ in todo] + ([f'Docker → {a.engine}'] if eng else [])
        why = '' if a.force else s.busy()
        if why:
            if st.get('wait') != why:
                log(f'версии ждут свободного часа: {", ".join(plan)} ({why})')
            st['wait'] = why
        else:
            st.pop('wait', None)
            for svc, cur in todo:
                err = move(s, svc, cur, want[svc])
                if err:
                    failed[svc] = want[svc]
                    log(f'{svc}: остался {short(cur["image"])} — {err}')
                    tell(f'⚠️ {svc}: обновление до {short(want[svc])} не прошло ({err}). ' + ('Напиши Claude «сервер не отвечает».' if 'ТОЖЕ' in err else 'Claude посмотрит.'))
                else:
                    failed.pop(svc, None)
                    st.setdefault('old_images', {})[cur['id']] = time.time()
                    st.setdefault('history', []).insert(0, {'at': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'), 'service': svc, 'from': cur['image'], 'to': want[svc]})
            if eng:
                err = docker_engine(s, a.engine)
                if err:
                    failed['docker'] = a.engine
                    log(f'Docker: осталась {engine_now() or have} — {err}')
                    tell(f'{"🚨" if "не отвечают" in err else "⚠️"} Docker: обновление до {a.engine} не прошло ({err}). Claude посмотрит.')
                else:
                    failed.pop('docker', None)
                    st.setdefault('history', []).insert(0, {'at': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'), 'service': 'docker', 'from': have, 'to': a.engine})
            st['history'] = (st.get('history') or [])[:20]
    cleanup(s, st)
    if json.dumps(st, sort_keys=True) != was:
        with open(sp + '.tmp', 'w', encoding='utf-8') as f:
            json.dump(st, f, ensure_ascii=False, indent=1)
        os.replace(sp + '.tmp', sp)
        print('STATE:' + json.dumps({k: st.get(k) for k in ('wait', 'failed', 'history')} | {'want': want, 'engine': a.engine, 'at': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')},
                                    ensure_ascii=False), flush=True)
    if a.stamp and 'wait' not in st:      # ждать больше нечего: update.sh не зовёт, пока не поменяется список образов (и раз в сутки — убрать старые копии)
        with open(os.path.join(a.dir, '.stack-ok'), 'w') as f:
            f.write(a.stamp)
    return 0


if __name__ == '__main__':
    sys.exit(main())
