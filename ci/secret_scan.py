#!/usr/bin/env python3
"""Поиск ключей и паролей, случайно попавших в открытый репозиторий (18.12, задача 62). Свой сканер, без сторонних программ.

    python3 ci/secret_scan.py --diff <старый коммит> <новый коммит>   # только добавленные строки пуша (GitHub, .github/workflows/secrets.yml)
    python3 ci/secret_scan.py --all                                    # вся история (проверка 18.12: 314 коммитов — чисто)
    python3 ci/secret_scan.py --selftest

Ищет: токены ботов Telegram, ключи Claude, OpenAI, Google, GitHub, AWS, n8n, Apify, закрытые ключи (PEM, age), JWT, «пароль=…».
Выдуманные ключи в тестах — в списке исключений (ALLOW, sha256 значения). Найденное печатается замазанным (первые 6 и последние 4 знака).
Код выхода 1 — найдено."""
import argparse
import hashlib
import re
import subprocess
import sys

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
    'пароль в тексте': r'(?i)(?:password|passwd|secret|token|api_key|apikey)\s*[=:]\s*[\'"]?[A-Za-z0-9/+_-]{24,}',
}
# выдуманные ключи вне ALLOW_FILES (sha256 значения): дописывать сюда, если тест нарочно содержит похожий на ключ текст
ALLOW: set = set()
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
                if hashlib.sha256(v.encode()).hexdigest() in ALLOW:
                    continue
                hits.append((kind, commit, f, mask(v)))
    return hits


def diff_lines(args):
    out = subprocess.run(['git', 'log', '-p', '--no-color', '-U0', '--format=commit %H'] + args, capture_output=True, text=True,
                         errors='replace').stdout
    res, commit, f = [], '', ''
    for line in out.splitlines():
        if line.startswith('commit '):
            commit = line.split()[1][:7]
        elif line.startswith('+++ '):
            f = line[6:].strip() if line.startswith('+++ b/') else line[4:].strip()
        elif line.startswith('+') and not line.startswith('+++'):
            res.append((commit, f, line[1:]))
    return res


def selftest() -> int:
    fake_tok = '1234567' + '890:AA' + 'x' * 33   # собирается по частям, чтобы сам файл не попадался
    lines = [('abc1234', 'studio/app/x.py', 'TOKEN = "' + fake_tok + '"'),
             ('abc1234', 'worker/tests/keyguard_test.py', 'KEY = "sk-proj-' + 'A' * 40 + '"'),
             ('abc1234', 'docs/x.md', 'обычный текст без ключей, адрес 194.146.12.84')]
    hits = scan_lines(lines)
    assert len(hits) == 1 and hits[0][0] == 'Telegram-бот' and hits[0][2] == 'studio/app/x.py' and '…' in hits[0][3], hits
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
        rng = [new] if set(old) == {'0'} else [f'{old}..{new}']
    else:
        rng = ['--all']
    hits = scan_lines(diff_lines(rng))
    for kind, commit, f, v in hits:
        print(f'НАЙДЕНО: {kind} — коммит {commit}, файл {f}: {v}')
    print('чисто' if not hits else f'находок: {len(hits)}')
    return 1 if hits else 0


if __name__ == '__main__':
    sys.exit(main())
