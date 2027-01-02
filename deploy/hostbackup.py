#!/usr/bin/env python3
"""Копия секретов и процессов n8n с сервера (Главный план 4.2, 18.12). Запускает update.sh: ночью раз в сутки (03:00–03:59
по времени сервера) и сразу после смены этого файла, если монтаж свободен. Только стандартная библиотека Python 3.

Что делает:
  1. n8n export:workflow --all и n8n export:credentials --all внутри контейнера n8n (входы остаются зашифрованы ключом n8n),
     файлы забирает `docker compose cp` во временную папку (права 700), в контейнере сразу стирает.
  2. Процессы — gzip → Студия (`python -m app.hostbackup put workflows`): хранится 3 дня, ночью уходит в Telegram.
  3. Архив секретов: .env, docker-compose.yml, override, Caddyfile, studio.env, .studio-state, install_konveyer.sh,
     konveyer-worker/worker.env, konveyer-secrets/*, crontab root, оба файла n8n, база n8n целиком без истории запусков (25.12: владелец и его
     пароль, ключ API, включённые процессы — на новом сервере встаёт как есть, без ручного входа), ключи и входы самой Студии (23.12: Facebook,
     Threads, Telegram-канал, Apify, входы процессов — в копии базы их нет; Студия отдаёт их зашифрованными, открывает STUDIO_SECRET
     из studio.env этого же архива), сертификаты Caddy (25.12: на том же адресе новые не нужны), ключ сервера к закрытому коду на GitHub (02.01.2027,
     только чтение) + manifest.json (размер и sha256 каждого
     файла, версия n8n, коммит, образы контейнеров с отпечатками, имя сервера) → проверка, что архив читается → Студия (`put secrets`)
     шифрует ключом копий. Ключа копий ещё нет — Студия отвечает «ключ не создан», это не сбой.
  4. Код студии целиком — `git archive` папки studio-src (секретов в репозитории нет) → Студия (`put code`) → ночью на Google Диск
     вместе с базой и процессами (22.12, задача 74, «да» Алекса). Не сделался — остальные копии от этого не зависят.
  5. Отчёт о запуске → Студия (`python -m app.hostbackup report`): MCP backup_check, Настройки, правило алертов 16.
Ничего на сервере не меняет и не удаляет, кроме своей временной папки. Секреты не печатает.

    python3 -I deploy/hostbackup.py --dir /opt/n8n
    python3 -I deploy/hostbackup.py --selftest      # без сервера: сборка и проверка архива на выдуманных файлах
"""
import argparse
import datetime as dt
import gzip
import hashlib
import io
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time

SECRET_FILES = ['.env', 'docker-compose.yml', 'docker-compose.override.yml', 'Caddyfile', 'studio.env', '.studio-state',
                'install_konveyer.sh', 'konveyer-worker/worker.env']
SECRET_DIRS = ['konveyer-secrets']
FORMAT = 'bez-skazok-secrets'


def sh(cmd, cwd, inp=None, timeout=300):
    return subprocess.run(cmd, cwd=cwd, input=inp, capture_output=True, timeout=timeout)


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def n8n_export(d: str, tmp: str, what: str) -> bytes:
    """what: workflow | credentials. Возвращает JSON-файл байтами (в контейнере файл сразу стирается)."""
    inside = f'/tmp/studio-export-{what}-{os.getpid()}.json'
    try:
        r = sh(['docker', 'compose', 'exec', '-T', 'n8n', 'n8n', f'export:{what}', '--all', f'--output={inside}'], d, timeout=420)
        if r.returncode:
            tail = (r.stderr or r.stdout).decode('utf-8', 'replace').strip().splitlines()[-1:] or ['']
            raise RuntimeError(f'n8n export:{what}: код {r.returncode} {tail[0][:160]}')
        out = os.path.join(tmp, f'{what}.json')
        r = sh(['docker', 'compose', 'cp', f'n8n:{inside}', out], d, timeout=120)
        if r.returncode:
            raise RuntimeError(f'docker compose cp {what}: код {r.returncode} {r.stderr.decode("utf-8", "replace")[-160:]}')
        with open(out, 'rb') as f:
            body = f.read()
        os.remove(out)
        if not isinstance(json.loads(body), list):
            raise RuntimeError(f'n8n export:{what}: не список')
        return body
    finally:
        sh(['docker', 'compose', 'exec', '-T', 'n8n', 'rm', '-f', inside], d, timeout=60)


# что в копию базы n8n не берём: история запусков и расписание ближайших минут (n8n сам составит его заново, когда поднимется)
N8N_SKIP = ('execution_', 'scheduled_', 'binary_data', 'test_case_execution', 'insights_raw')


def n8n_db(src: str, tmp: str) -> tuple:
    """База n8n без истории запусков → (gzip SQLite, сводка). src — папка .n8n на хосте. Рабочую базу только читаем, одним снимком.
    Экспорта процессов и входов мало: в нём нет владельца, ключа API и списка «что включено», а с n8n 2.5x — и ключей, которыми зашифрованы входы."""
    big, small = os.path.join(tmp, 'n8n-full.sqlite'), os.path.join(tmp, 'n8n-lite.sqlite')
    try:
        ro = sqlite3.connect('file:%s?mode=ro' % os.path.join(src, 'database.sqlite'), uri=True, timeout=30)
        con = sqlite3.connect(big, isolation_level=None)
        con.execute('PRAGMA journal_mode = OFF')
        con.execute('PRAGMA synchronous = OFF')
        ro.backup(con)
        ro.close()
        con.execute('PRAGMA foreign_keys = OFF')
        names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        for t in names:
            if t.startswith(N8N_SKIP):
                con.execute(f'DELETE FROM "{t}"')
        if {'workflow_history', 'workflow_published_version'} <= set(names):   # старые версии процессов: нужны только текущая и включённая
            con.execute('DELETE FROM workflow_history WHERE versionId NOT IN (SELECT versionId FROM workflow_entity WHERE versionId IS NOT NULL UNION '
                        'SELECT activeVersionId FROM workflow_entity WHERE activeVersionId IS NOT NULL UNION '
                        'SELECT publishedVersionId FROM workflow_published_version WHERE publishedVersionId IS NOT NULL)')
        for t, rowid, *_ in con.execute('PRAGMA foreign_key_check').fetchall():   # строки, которые ссылались на убранное
            if rowid is not None:
                con.execute(f'DELETE FROM "{t}" WHERE rowid = ?', (rowid,))
        con.execute('VACUUM INTO ?', (small,))
        con.close()
        con = sqlite3.connect(small)
        if con.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise RuntimeError('копия базы n8n повреждена')
        n = {k: con.execute(q).fetchone()[0] for k, q in (('workflows', 'SELECT count(*) FROM workflow_entity'), ('active', 'SELECT count(*) FROM workflow_entity WHERE active'),
                                                          ('credentials', 'SELECT count(*) FROM credentials_entity'), ('users', 'SELECT count(*) FROM user WHERE email IS NOT NULL'))}
        con.close()
        if not n['workflows']:
            raise RuntimeError('в копии базы n8n нет процессов')
        with open(small, 'rb') as f:
            return gzip.compress(f.read(), 6), n
    finally:
        for p in (big, small):
            if os.path.exists(p):
                os.remove(p)


def n8n_dir(d: str) -> str:
    """Папка .n8n на хосте (том контейнера n8n)."""
    cid = sh(['docker', 'compose', 'ps', '-a', '-q', 'n8n'], d, timeout=30).stdout.decode().split()
    r = sh(['docker', 'inspect', '-f', '{{range .Mounts}}{{if eq .Destination "/home/node/.n8n"}}{{.Source}}{{end}}{{end}}', *cid[:1]], d, timeout=30)
    p = r.stdout.decode().strip()
    if not p or not os.path.isfile(os.path.join(p, 'database.sqlite')):
        raise RuntimeError('база n8n не нашлась (том .n8n)')
    return p


def studio_keys(d: str) -> tuple:
    """Ключи и входы Студии (настройки key:*) — как лежат в её базе, зашифрованными. → (байты JSON, сколько)."""
    r = sh(['docker', 'compose', 'exec', '-T', 'studio', 'python', '-m', 'app.vault', 'export'], d, timeout=120)
    try:
        body = r.stdout.decode().strip().splitlines()[-1]
        return body.encode(), len(json.loads(body)['rows'])
    except (ValueError, IndexError, KeyError, TypeError):
        raise RuntimeError(f'Студия не отдала свои ключи (код {r.returncode})')


def caddy_data(d: str) -> bytes:
    """Сертификаты и учётка Let's Encrypt из тома Caddy (≈ 20 КБ). Сервер подняли на том же адресе — сайты открываются сразу, без новых
    сертификатов (у sslip.io на всех один недельный лимит). Адрес другой — не нужны, Caddy получит свои."""
    r = sh(['docker', 'compose', 'exec', '-T', 'caddy', 'tar', '-C', '/data', '-cf', '-', 'caddy'], d, timeout=60)
    if r.returncode or not r.stdout:
        raise RuntimeError(f'сертификаты Caddy: код {r.returncode} {r.stderr.decode("utf-8", "replace").strip()[-120:]}')
    with tarfile.open(fileobj=io.BytesIO(r.stdout)) as tf:
        if not any(m.name.endswith('.crt') for m in tf.getmembers()):
            raise RuntimeError('сертификаты Caddy: в томе нет ни одного сертификата')
    return r.stdout


def images(d: str) -> dict:
    """Какие образы работают сейчас: сервис → имя и отпечаток (sha256). По отпечатку restore.sh скачает ровно тот же образ."""
    out = {}
    r = sh(['docker', 'compose', 'ps', '-a', '-q'], d, timeout=60)
    for cid in r.stdout.decode().split():
        i = sh(['docker', 'inspect', '-f', '{{index .Config.Labels "com.docker.compose.service"}}|{{.Config.Image}}|{{.Image}}', cid], d, timeout=30)
        svc, _, rest = i.stdout.decode().strip().partition('|')
        name, _, img = rest.partition('|')
        if not svc or not img:
            continue
        g = sh(['docker', 'image', 'inspect', '-f', '{{range .RepoDigests}}{{.}} {{end}}', img], d, timeout=30)
        out[svc] = {'image': name, 'digest': (g.stdout.decode().split() or [None])[0]}
    return out


def code_archive(src: str) -> bytes:
    """Код как на GitHub: tar.gz всех файлов последнего коммита (без .git), номер коммита — в заголовке архива."""
    r = sh(['git', '-C', src, 'archive', '--format=tar.gz', '-9', 'HEAD'], src, timeout=300)
    if r.returncode or not r.stdout:
        raise RuntimeError(f'git archive: код {r.returncode} {r.stderr.decode("utf-8", "replace")[-160:]}')
    with tarfile.open(fileobj=io.BytesIO(r.stdout), mode='r:gz') as tf:
        if not any(m.name == 'deploy/restore.sh' for m in tf.getmembers()):
            raise RuntimeError('git archive: в архиве нет deploy/restore.sh')
    return r.stdout


def build_archive(d: str, extra: dict, meta: dict) -> tuple:
    """Архив секретов tar.gz в памяти: файлы с сервера + extra {путь в архиве: байты} + manifest.json.
    Возвращает (байты, manifest)."""
    files, missing = {}, []
    for rel in SECRET_FILES:
        p = os.path.join(d, rel)
        if os.path.isfile(p):
            with open(p, 'rb') as f:
                files[rel] = f.read()
        else:
            missing.append(rel)
    for rel in SECRET_DIRS:
        p = os.path.join(d, rel)
        if not os.path.isdir(p):
            missing.append(rel + '/')
            continue
        for name in sorted(os.listdir(p)):
            fp = os.path.join(p, name)
            if os.path.isfile(fp):
                with open(fp, 'rb') as f:
                    files[f'{rel}/{name}'] = f.read()
    files.update(extra)
    man = {'format': FORMAT, 'version': 1, **meta, 'missing': missing,
           'files': [{'path': k, 'bytes': len(v), 'sha256': sha(v)} for k, v in sorted(files.items())]}
    buf = io.BytesIO()
    now = int(time.time())
    with tarfile.open(fileobj=buf, mode='w:gz') as tf:
        for k, v in [('manifest.json', json.dumps(man, ensure_ascii=False, indent=1).encode())] + sorted(files.items()):
            ti = tarfile.TarInfo(k)
            ti.size, ti.mtime, ti.mode = len(v), now, 0o600
            tf.addfile(ti, io.BytesIO(v))
    return buf.getvalue(), man


def verify_archive(raw: bytes, man: dict) -> None:
    with tarfile.open(fileobj=io.BytesIO(raw), mode='r:gz') as tf:
        for f in man['files']:
            body = tf.extractfile(f['path']).read()
            if len(body) != f['bytes'] or sha(body) != f['sha256']:
                raise RuntimeError('архив не сходится с manifest: ' + f['path'])


def put(d: str, kind: str, raw: bytes, meta: dict) -> dict:
    r = sh(['docker', 'compose', 'exec', '-T', 'studio', 'python', '-m', 'app.hostbackup', 'put', kind, '--meta',
            json.dumps(meta, ensure_ascii=False)], d, inp=raw, timeout=300)
    try:
        return json.loads(r.stdout.decode().strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {'error': f'Студия не приняла копию (код {r.returncode}): {r.stderr.decode("utf-8", "replace")[-200:]}'}


def run(d: str, manual: bool = False) -> dict:
    t0 = time.time()
    rep = {'started_at': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'), 'host': socket.gethostname(), 'manual': manual, 'steps': {}}
    tmp = tempfile.mkdtemp(prefix='studio-hostbackup-')
    os.chmod(tmp, 0o700)
    try:
        meta = {'created_at': rep['started_at'], 'host': rep['host']}
        r = sh(['docker', 'compose', 'exec', '-T', 'n8n', 'n8n', '--version'], d, timeout=60)
        meta['n8n_version'] = r.stdout.decode().strip().splitlines()[-1] if r.returncode == 0 and r.stdout.strip() else None
        r = sh(['git', '-C', os.path.join(d, 'studio-src'), 'rev-parse', '--short', 'HEAD'], d, timeout=30)
        meta['repo_commit'] = r.stdout.decode().strip() or None
        r = sh(['git', '-C', os.path.join(d, 'studio-src'), 'rev-parse', 'HEAD'], d, timeout=30)
        meta['repo_head'] = r.stdout.decode().strip() or None      # целиком: restore.sh ставит ровно этот код, а не то, что сейчас в main
        try:
            meta['timezone'] = os.path.realpath('/etc/localtime').split('/zoneinfo/')[1]
        except (OSError, IndexError):
            meta['timezone'] = None
        try:
            meta['images'] = images(d)
        except Exception:   # noqa — справка для восстановления, копия важнее
            meta['images'] = {}
        extra = {}
        try:
            wf = n8n_export(d, tmp, 'workflow')
            extra['n8n/workflows.json'] = wf
            res = put(d, 'workflows', gzip.compress(wf, 9), meta)
            rep['steps']['workflows'] = res
        except Exception as e:   # noqa — один шаг с ошибкой не отменяет остальные
            rep['steps']['workflows'] = {'error': str(e)[:300]}
        try:
            extra['n8n/credentials.json'] = n8n_export(d, tmp, 'credentials')
        except Exception as e:   # noqa
            rep['steps']['credentials'] = {'error': str(e)[:300]}
        try:
            extra['n8n/database.sqlite.gz'], rep['steps']['n8n_db'] = n8n_db(n8n_dir(d), tmp)
        except Exception as e:   # noqa — есть ещё export процессов и входов: restore.sh умеет и из них
            rep['steps']['n8n_db'] = {'error': str(e)[:300]}
        try:   # папку host/ restore.sh на диск не кладёт, прежний — тоже
            extra['host/studio-keys.json'], n = studio_keys(d)
            rep['steps']['keys'] = {'keys': n}
        except Exception as e:   # noqa
            rep['steps']['keys'] = {'error': str(e)[:300]}
        try:
            extra['host/caddy-data.tar'] = caddy_data(d)
            rep['steps']['caddy'] = {'bytes': len(extra['host/caddy-data.tar'])}
        except Exception as e:   # noqa — без сертификатов восстановление работает, Caddy получит новые: не ошибка копии, а заметка
            rep['steps']['caddy'] = {'note': str(e)[:300]}
        try:
            r = sh(['crontab', '-l'], d, timeout=30)
            if r.returncode == 0:
                extra['host/crontab-root.txt'] = r.stdout
        except OSError:   # 23.12: на свежей Ubuntu cron не стоит — без этого после восстановления не делалась бы ни одна копия
            pass
        for name in ('studio_deploy', 'studio_deploy.pub'):   # 02.01.2027: код на GitHub закрыт, этот ключ его только читает — новый сервер заберёт код сам
            try:
                with open(os.path.join('/root/.ssh', name), 'rb') as f:
                    extra['host/' + name] = f.read()
            except OSError:
                pass
        try:
            raw, man = build_archive(d, extra, meta)
            verify_archive(raw, man)
            rep['steps']['secrets'] = put(d, 'secrets', raw, meta) | {'missing': man['missing']}
        except Exception as e:   # noqa
            rep['steps']['secrets'] = {'error': str(e)[:300]}
        try:
            rep['steps']['code'] = put(d, 'code', code_archive(os.path.join(d, 'studio-src')), meta)
        except Exception as e:   # noqa
            rep['steps']['code'] = {'error': str(e)[:300]}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    rep['seconds'] = round(time.time() - t0, 1)
    errs = [f'{k}: {v["error"]}' for k, v in rep['steps'].items() if isinstance(v, dict) and v.get('error')]
    no_key = [e for e in errs if 'ключ копий не создан' in e]
    rep['ok'] = not [e for e in errs if e not in no_key]
    rep['no_key'] = bool(no_key)
    rep['errors'] = errs
    sh(['docker', 'compose', 'exec', '-T', 'studio', 'python', '-m', 'app.hostbackup', 'report'], d,
       inp=json.dumps(rep, ensure_ascii=False).encode(), timeout=120)
    return rep


def selftest() -> int:
    d = tempfile.mkdtemp(prefix='hb-selftest-')
    try:
        for rel, body in (('.env', 'N8N_ENCRYPTION_KEY=test\n'), ('studio.env', 'STUDIO_SECRET=x\n'), ('Caddyfile', 'a.sslip.io {}\n'),
                          ('konveyer-worker/worker.env', 'WORKER_KEY=y\n'), ('konveyer-secrets/sa.json', '{"type": "service_account"}')):
            os.makedirs(os.path.dirname(os.path.join(d, rel)) or d, exist_ok=True)
            with open(os.path.join(d, rel), 'w') as f:
                f.write(body)
        extra = {'n8n/workflows.json': b'[{"name": "x", "nodes": []}]', 'n8n/credentials.json': b'[{"id": "1", "data": "enc"}]'}
        raw, man = build_archive(d, extra, {'created_at': 'now', 'host': 'test'})
        verify_archive(raw, man)
        paths = {f['path'] for f in man['files']}
        need = {'.env', 'studio.env', 'Caddyfile', 'konveyer-worker/worker.env', 'konveyer-secrets/sa.json', 'n8n/workflows.json',
                'n8n/credentials.json'}
        assert need <= paths, paths
        assert 'docker-compose.yml' in man['missing'] and 'install_konveyer.sh' in man['missing'], man['missing']
        bad = bytearray(raw)
        try:   # испорченный архив проверка не пропускает
            verify_archive(bytes(bad[:len(bad) // 2]), man)
            return 1
        except Exception:   # noqa
            pass
        print('selftest ok:', len(man['files']), 'файлов,', len(raw), 'байт')
        return 0
    finally:
        shutil.rmtree(d, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', default='/opt/n8n')
    ap.add_argument('--manual', action='store_true', help='копию попросили сделать сейчас (Студия, «Сделать копию сейчас»)')
    ap.add_argument('--selftest', action='store_true')
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    rep = run(a.dir, a.manual)
    w, s, c = rep['steps'].get('workflows') or {}, rep['steps'].get('secrets') or {}, rep['steps'].get('code') or {}
    print(f"{dt.datetime.now():%F %T} копии хоста: процессы — {'ошибка: ' + w['error'] if w.get('error') else str(w.get('workflows')) + ' шт.'}; "
          f"секреты — {'нет ключа копий' if rep['no_key'] else ('ошибка: ' + s['error']) if s.get('error') else str(s.get('files')) + ' файлов'}; "
          f"код — {'ошибка: ' + c['error'] if c.get('error') else str(c.get('files')) + ' файлов'}; {rep['seconds']} с")
    return 0 if rep['ok'] else 2


if __name__ == '__main__':
    sys.exit(main())
