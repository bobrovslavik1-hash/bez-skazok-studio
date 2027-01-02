#!/usr/bin/env python3
"""Что сервер видит на GitHub (02.01.2027, задача 103, Алекс: «закрой код, чтобы никто не видел»). Запускает update.sh раз в 2 минуты, печатает JSON →
Студии, настройка deploy:repo.

Пока репозиторий был открытым, Студия сама спрашивала GitHub без ключа: что лежит в main и зелёные ли тесты. У закрытого для этого нужен ключ доступа
со сроком — лишний секрет и лишняя забота. Поэтому всё берётся из самого репозитория: сервер и так забирает его по своему ключу «только чтение».
  • последние коммиты main: номер, заголовок, автор, время, отпечатки папок studio, worker и deploy;
  • итоги проверок — метки, которые GitHub Actions кладёт в конце: refs/ci/ok|bad/<коммит> — Студия и n8n (tests.yml),
    refs/ci/montazh-ok|montazh-bad/<отпечаток папки worker> — сервер монтажа (worker.yml);
  • каким путём сервер забрал код, принял ли GitHub его ключ, открыт ли код всем.
Закрытой половины ключа здесь нет и быть не может: читаем только файл .pub. Только стандартная библиотека Python 3; на сервере ничего не меняет."""
import argparse
import json
import subprocess
import sys

CODE = ('studio', 'worker', 'deploy')      # те же папки, что в update.sh (same_code) и release.py
MAIN = 'refs/remotes/origin/main'


def git(src: str, *a, inp: str | None = None) -> str:
    r = subprocess.run(['git', '-C', src, *a], input=inp, capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise RuntimeError(f'git {a[0]}: {r.stderr.strip()[-200:]}')
    return r.stdout


def trees(src: str, shas: list) -> dict:
    """Отпечатки папок с кодом у каждого коммита; папки нет — None."""
    ask = [f'{s}:{d}' for s in shas for d in CODE]
    got = git(src, 'cat-file', '--batch-check=%(objectname)', inp='\n'.join(ask) + '\n').splitlines() if ask else []
    got = [None if x.endswith('missing') else x.strip() for x in got]
    return {s: got[i * len(CODE):(i + 1) * len(CODE)] for i, s in enumerate(shas)}


def marks(src: str) -> dict:
    """Итоги проверок: {'ok': {коммиты}, 'bad': {…}, 'montazh-ok': {отпечатки}, 'montazh-bad': {…}}."""
    out = {k: set() for k in ('ok', 'bad', 'montazh-ok', 'montazh-bad')}
    for ref in git(src, 'for-each-ref', '--format=%(refname)', 'refs/ci/').splitlines():
        _, _, kind, what = (ref.split('/', 3) + [''] * 4)[:4]
        if kind in out:
            out[kind].add(what)
    return out


def state(src: str, n: int = 30) -> dict:
    rows = [x.split('\x1f', 3) for x in git(src, 'log', f'-{n}', '--format=%H%x1f%an%x1f%cI%x1f%s', MAIN).splitlines()]
    head = git(src, 'rev-parse', 'HEAD').strip()
    t, m = trees(src, [r[0] for r in rows] + [head]), marks(src)
    pick = lambda what, ok, bad: 'ok' if what in m[ok] else 'bad' if what in m[bad] else None  # noqa: E731
    return {'head': {'sha': head, 'code': t[head]},
            'commits': [{'sha': s, 'author': a[:80], 'at': at, 'subject': subj[:200], 'code': t[s], 'ci': pick(s, 'ok', 'bad'), 'worker': pick(t[s][1], 'montazh-ok', 'montazh-bad')}
                        for s, a, at, subj in rows]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', required=True)
    ap.add_argument('--way', default='')
    ap.add_argument('--open', default='', help='1 — код читает любой, 0 — закрыт, пусто — не узнали')
    ap.add_argument('--key', default='')
    a = ap.parse_args()
    try:
        with open(a.key, encoding='utf-8') as f:
            pub = f.read().strip()
    except OSError:
        pub = ''
    if not pub.startswith('ssh-'):      # сюда мог попасть только файл .pub; что угодно другое наружу не отдаём
        pub = ''
    print(json.dumps({'way': a.way, 'open': {'1': True, '0': False}.get(a.open), 'key': pub, 'key_ok': a.way.startswith('ssh'), **state(a.src)}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (RuntimeError, OSError, subprocess.SubprocessError, ValueError) as e:
        print(e, file=sys.stderr)
        sys.exit(1)
