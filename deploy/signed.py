#!/usr/bin/env python3
"""Подпись выкладки, половина сервера (25.12, задача 84). Запускает update.sh от root перед тем, как взять новый код с GitHub.

Студия (studio/app/release.py) подписывает номер коммита: HMAC-SHA256 ключом, выведенным из STUDIO_SECRET. Секрет есть только на этом сервере
(studio.env, права 600), в GitHub его нет: кто получил вход в GitHub, подписать не сможет, и его код сюда не попадёт.

    … запись подписи из базы … | python3 -I signed.py check --env /opt/n8n/studio.env
Подпись верна — печатает «<номер коммита> forward|rollback <когда>», код 0. Нет или чужая — пишет почему (stderr), код 1.
Этот файл берётся из кода, который уже проверен и работает, а не из нового. Только стандартная библиотека Python 3."""
import argparse
import hashlib
import hmac
import json
import re
import sys

SHA = re.compile(r'^[0-9a-f]{40}$')


def key(secret: str) -> bytes:
    return hashlib.sha256(b'bez-skazok-deploy:' + secret.encode()).digest()


def sign(secret: str, sha: str, mode: str, at: str) -> str:
    return hmac.new(key(secret), f'v1|{sha}|{mode}|{at}'.encode(), hashlib.sha256).hexdigest()


def env_value(path: str, name: str) -> str:
    with open(path, encoding='utf-8') as f:
        for line in f:
            k, _, v = line.strip().partition('=')
            if k == name:
                return v[1:-1] if len(v) > 1 and v[0] == v[-1] == "'" else v
    return ''


def check(permit: dict, secret: str) -> tuple:
    """→ (номер коммита, mode, когда) или ValueError с причиной."""
    if not isinstance(permit, dict) or not permit:
        raise ValueError('подписи нет')
    sha, mode, at = str(permit.get('sha') or ''), str(permit.get('mode') or ''), str(permit.get('at') or '')
    if not SHA.match(sha) or mode not in ('forward', 'rollback'):
        raise ValueError('запись подписи испорчена')
    if len(secret) < 16:
        raise ValueError('в studio.env нет STUDIO_SECRET')
    if not hmac.compare_digest(sign(secret, sha, mode, at), str(permit.get('sig') or '')):
        raise ValueError(f'подпись коммита {sha[:7]} не сходится')
    return sha, mode, at


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['check'])
    ap.add_argument('--env', required=True)
    a = ap.parse_args()
    try:
        raw = sys.stdin.read().strip()
        res = check(json.loads(raw) if raw else {}, env_value(a.env, 'STUDIO_SECRET'))
    except (ValueError, OSError) as e:
        print(e, file=sys.stderr)
        return 1
    print(*res)
    return 0


if __name__ == '__main__':
    sys.exit(main())
