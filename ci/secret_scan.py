#!/usr/bin/env python3
"""Поиск ключей и паролей, случайно попавших в открытый репозиторий (18.12, задача 62). Свой сканер, без сторонних программ.

    python3 ci/secret_scan.py                                          # ДО выкладки: правки без коммита, новые файлы, коммиты впереди origin/main
    python3 ci/secret_scan.py --diff <старый коммит> <новый коммит>   # только добавленные строки пуша (GitHub, .github/workflows/secrets.yml)
    python3 ci/secret_scan.py --all                                    # вся история (проверка 18.12: 314 коммитов — чисто)
    python3 ci/secret_scan.py --selftest

Ищет: токены ботов Telegram, ключи Claude, OpenAI, Google, GitHub, AWS, n8n, Apify, закрытые ключи (PEM, age), JWT, «пароль=…».
Выдуманные ключи в тестах — в списке исключений (ALLOW, sha256 значения). Найденное печатается замазанным (первые 6 и последние 4 знака).
Код выхода 1 — найдено.

22.12 (задача 74): проверка после выкладки опоздала — репозиторий открытый, и снимок процессов n8n вынес наружу адрес приёма сообщений
бота. С тех пор без параметров проверяется то, что ещё не выложено, а git сам зовёт её перед каждым push (ci/hooks/pre-push; хук
ставит ci/run_tests.py) и не даёт выложить найденное."""
import argparse
import hashlib
import os
import re
import subprocess
import sys
import tempfile

PATTERNS = {
    'Telegram-бот': r'\b\d{8,10}:AA[A-Za-z0-9_-]{33}\b',
    'Claude (Anthropic)': r'sk-ant-[A-Za-z0-9_-]{20,}',
    'OpenAI': r'\bsk-(?:proj-)?[A-Za-z0-9]{32,}',
    'Google API': r'\bAIza[0-9A-Za-z_-]{35}\b',
    'закрытый ключ': r'-----BEGIN (?:RSA |EC |OPENSSH |DSA |)PRIVATE KEY-----',
    'GitHub': r'\bgh[pousr]_[A-Za-z0-9]{36}\b',
    'AWS': r'\bAKIA[0-9A-Z]{16}\b',
    'JWT': r'\beyJ[A-Za-z0-9_-]{15,}\.eyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{10,}',
    'n8n API': r'n8n_api_[A-Za-z0-9]{30,}',
    'Apify': r'apify_api_[A-Za-z0-9]{20,}',
    'ключ age': r'AGE-SECRET-KEY-1[0-9A-Z]{50,}',
    # у триггеров n8n (Telegram, формы, чат) webhookId — адрес, куда шлют команды: кто его знает, может притвориться ботом Telegram
    'адрес приёма n8n': r'"webhookId"\s*:\s*"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f-]{22,}"',
    'пароль в тексте': r'(?i)(?:password|passwd|secret|token|api_key|apikey)\s*[=:]\s*[\'"]?[A-Za-z0-9/+_-]{24,}',
}
# выдуманные ключи вне ALLOW_FILES (sha256 значения): дописывать сюда, если тест нарочно содержит похожий на ключ текст
ALLOW: set = {'cce83d7f63281f2c6d5ec763b964fdd10aeb48af204076eef5823207a8bc4938'}   # 22.12: заглушка стенда восстановления (коммит 84019f7), не ключ
BURNT = {'a95aae4', 'b25543a', '516e35d', 'f812833'}   # адреса n8n из этих коммитов уже не действуют (22.12: у бота сменили) или закрыты ключом — для --all
ALLOW_FILES = ('worker/tests/keyguard_test.py', 'studio/tests/conns_check.py', 'deploy/inventory.py', 'ci/secret_scan.py',
               'studio/tests/inventory_check.py', 'studio/tests/hostbackup_check.py', 'studio/tests/restore_dry_check.py')


def mask(v: str) -> str:
    return v[:6] + '…' + v[-4:] if len(v) > 12 else v[:3] + '…'


def scan_lines(lines):
    """lines: [(коммит, файл, строка)] → находки [(вид, коммит, файл, замазанное значение)]."""
    hits = []
    for commit, f, line in lines:
        if f in ALLOW_FILES:
            continue
        for kind, rx in PATTERNS.items():
            for m in re.finditer(rx, line):
                v = m.group(0)
                if hashlib.sha256(v.encode()).hexdigest() in ALLOW or kind == 'адрес приёма n8n' and commit in BURNT:
                    continue
                hits.append((kind, commit, f, mask(v)))
    return hits


def git(*args, cwd=None) -> str:
    return subprocess.run(['git', '-c', 'core.quotePath=false', *args], capture_output=True, text=True, errors='replace', cwd=cwd).stdout


def parse(out: str, commit: str = ''):
    res, f = [], ''
    for line in out.splitlines():
        if line.startswith('commit '):
            commit = line.split()[1][:7]
        elif line.startswith('+++ '):
            f = line[6:].strip() if line.startswith('+++ b/') else line[4:].strip()
        elif line.startswith('+') and not line.startswith('+++'):
            res.append((commit, f, line[1:]))
    return res


def diff_lines(args, cwd=None):
    return parse(git('log', '-p', '--no-color', '-U0', '--format=commit %H', *args, cwd=cwd))


def new_lines(cwd=None):
    """Всё, что ещё не на GitHub: коммиты впереди origin/main, правки без коммита, новые файлы (кроме .gitignore)."""
    top = git('rev-parse', '--show-toplevel', cwd=cwd).strip() or '.'
    ahead = ['origin/main..HEAD'] if git('rev-parse', '--verify', '-q', 'origin/main', cwd=top).strip() else ['HEAD']
    res = diff_lines(ahead, cwd=top) + parse(git('diff', 'HEAD', '--no-color', '-U0', cwd=top), 'без коммита')
    for f in git('ls-files', '--others', '--exclude-standard', '-z', cwd=top).split('\0'):
        if f:
            with open(os.path.join(top, f), 'rb') as h:
                res += [('новый файл', f, x) for x in h.read(20_000_000).decode('utf-8', 'replace').splitlines()]
    return res


def selftest() -> int:
    fake_tok = '1234567' + '890:AA' + 'x' * 33   # собирается по частям, чтобы сам файл не попадался
    lines = [('abc1234', 'studio/app/x.py', 'TOKEN = "' + fake_tok + '"'),
             ('abc1234', 'worker/tests/keyguard_test.py', 'KEY = "sk-proj-' + 'A' * 40 + '"'),
             ('abc1234', 'docs/x.md', 'обычный текст без ключей, адрес 194.146.12.84')]
    hits = scan_lines(lines)
    assert len(hits) == 1 and hits[0][0] == 'Telegram-бот' and hits[0][2] == 'studio/app/x.py' and '…' in hits[0][3], hits
    addr = '"webhook' + 'Id": "' + '12345678-1234-1234-1234-1234567890ab"'
    assert [h[0] for h in scan_lines([('abc1234', 'n8n/x.json', addr)])] == ['адрес приёма n8n'], addr
    assert not scan_lines([('abc1234', 'n8n/x.json', '"webhook' + 'Id": "НОВЫЙ"'), ('a95aae4', 'n8n/x.json', addr)])
    # до выкладки: видны и правка без коммита, и новый файл, и коммит, которого ещё нет на GitHub; выложенное раньше — нет
    with tempfile.TemporaryDirectory() as d:
        def put(name, text):
            with open(os.path.join(d, name), 'w', encoding='utf-8') as h:
                h.write(text + '\n')
        g = lambda *a: git('-c', 'user.name=t', '-c', 'user.email=t@t', '-c', 'commit.gpgsign=false', *a, cwd=d)
        g('init', '-q')
        put('старый.py', 'A = "' + fake_tok + '"')
        put('б.txt', 'раз')
        g('add', '-A'), g('commit', '-qm', '1'), g('update-ref', 'refs/remotes/origin/main', 'HEAD')
        assert not scan_lines(new_lines(d)), 'выложенное раньше не должно мешать'
        put('коммит.json', addr)
        g('add', '-A'), g('commit', '-qm', '2')
        put('б.txt', 'T = "' + fake_tok + '"')
        put('новый.md', fake_tok)
        got = sorted(h[2] for h in scan_lines(new_lines(d)))
        assert got == ['б.txt', 'коммит.json', 'новый.md'], got
    print('selftest ok')
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--diff', nargs=2)
    ap.add_argument('--all', action='store_true')
    ap.add_argument('--selftest', action='store_true')
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if a.diff:
        old, new = a.diff
        lines, what = diff_lines([new] if set(old) == {'0'} else [f'{old}..{new}']), 'push'
    elif a.all:
        lines, what = diff_lines(['--all']), 'вся история'
    else:
        lines, what = new_lines(), 'ещё не выложенное'
    hits = scan_lines(lines)
    for kind, commit, f, v in hits:
        print(f'НАЙДЕНО: {kind} — коммит {commit}, файл {f}: {v}')
    print(f'чисто ({what}: строк {len(lines)})' if not hits else f'находок: {len(hits)}')
    return 1 if hits else 0


if __name__ == '__main__':
    sys.exit(main())
