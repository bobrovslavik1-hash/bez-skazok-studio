#!/usr/bin/env python3
"""Входы сервисов (Claude, YouTube, боты Telegram, расшифровка, сток) из n8n — в Студию (23.12, задача 80, уход от n8n).
Запускает update.sh, когда Алекс нажал в Студии «Процессы» → «Перенести входы из n8n» (отметка flow:logins_want). Только
стандартная библиотека Python 3.

Путь: n8n сам расшифровывает входы внутри своего контейнера в файл в памяти (/dev/shm, не диск, права 600, сразу стирается) →
труба → память этого скрипта → труба → Студия (python -m app.flow.logins take), она тут же шифрует их своим ключом и берёт только те,
что нужны её процессам. На диск, в журналы, в Telegram и в чат значения не попадают: печатаются количества и имена.
В n8n ничего не меняется — входы там остаются, вернуться можно в любой момент.

    python3 -I deploy/logins_move.py --dir /opt/n8n"""
import argparse
import datetime as dt
import json
import subprocess
import sys

INSIDE = r'''umask 077
grep -q ' /dev/shm tmpfs ' /proc/mounts || { echo "в контейнере n8n нет памяти /dev/shm" >&2; exit 3; }
f=/dev/shm/.studio-logins-$$
trap 'rm -f "$f"' EXIT INT TERM
n8n export:credentials --all --decrypted --output="$f" >/dev/null 2>&1 || { echo "n8n не выгрузил входы (код $?)" >&2; exit 4; }
[ -s "$f" ] || { echo "n8n не выгрузил ни одного входа" >&2; exit 5; }
cat "$f"
'''


class Fail(Exception):
    pass


def run(d: str, service: str, cmd: list, inp: bytes | None = None, timeout: int = 200):
    try:
        return subprocess.run(['docker', 'compose', 'exec', '-T', service, *cmd], cwd=d, input=inp, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise Fail(f'{service} не ответил за {timeout} с')
    except OSError as e:
        raise Fail(f'docker не запустился: {e.__class__.__name__}')


def tail(b: bytes) -> str:
    return (b.decode('utf-8', 'replace').strip().splitlines() or [''])[-1][:200]


def move(d: str) -> dict:
    r = run(d, 'n8n', ['sh', '-c', INSIDE])
    if r.returncode:
        raise Fail(tail(r.stderr) or f'n8n: код {r.returncode}')      # в stderr — только наши строки: вывод самого n8n заглушён
    try:
        items = json.loads(r.stdout)
    except ValueError:
        raise Fail('n8n отдал не JSON')
    if not isinstance(items, list) or not items:
        raise Fail('n8n отдал пустой список входов')
    body = json.dumps([{k: c.get(k) for k in ('id', 'name', 'type', 'data')} for c in items if isinstance(c, dict)], ensure_ascii=False).encode()
    r = run(d, 'studio', ['python', '-m', 'app.flow.logins', 'take'], body)
    try:
        rep = json.loads(r.stdout.decode().strip().splitlines()[-1])
        assert isinstance(rep.get('taken'), list)
    except (ValueError, IndexError, AssertionError, AttributeError):
        raise Fail(f'Студия не приняла входы (код {r.returncode})')
    return rep


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', default='/opt/n8n')
    a = ap.parse_args()
    at = f'{dt.datetime.now():%F %T}'
    try:
        rep = move(a.dir)
    except Fail as e:
        print(f'{at} входы сервисов: не перенеслись — {e}')
        try:
            run(a.dir, 'studio', ['python', '-m', 'app.flow.logins', 'fail', str(e)], timeout=90)     # снять отметку и показать причину на экране
        except Fail:
            pass
        return 1
    print(f"{at} входы сервисов: перенесено {len(rep['taken'])}" + (f", не нашлись: {', '.join(rep['missing'])}" if rep.get('missing') else '')
          + (f", n8n не расшифровал: {', '.join(rep['bad'])}" if rep.get('bad') else '')
          + (f", оставлены свои, они новее: {', '.join(rep['kept'])}" if rep.get('kept') else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
