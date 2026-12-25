#!/usr/bin/env python3
"""Достать набор копий из Backblaze B2 на новый сервер (25.12, задача 84). Вызывает restore.sh --b2; можно и отдельно:
    python3 -I b2_get.py --out /root/kopii [--day 2026-12-25]
Спросит keyID и applicationKey (из менеджера паролей; на экране не видны) и скачает самый свежий день, где есть база, секреты и ключ копий.
Каждый файл сверяется с SHA-1, который посчитал B2, и с SHA-256, записанным при загрузке. Ставить ничего не нужно: только Python.
В конце печатает строки KEY=…, SECRETS=…, DB=…, CODE=… — их читает restore.sh. Старые дни под замком лежат 30 дней: день можно выбрать."""
import argparse
import base64
import getpass
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

API = os.environ.get('STUDIO_B2_URL', 'https://api.backblazeb2.com').rstrip('/')      # другой адрес — только для тестов
PREFIX = 'copies/'
KINDS = {'KEY': r'bez-skazok-backup-key_.*\.age$', 'SECRETS': r'bez-skazok-secrets_.*\.age$', 'DB': r'bez-skazok-db_.*\.json\.gz$', 'CODE': r'bez-skazok-code_.*\.tar\.gz$'}


def fail(text):
    print('❌ ' + text, file=sys.stderr)
    sys.exit(1)


def ask(url, head, body=None):
    req = urllib.request.Request(url, None if body is None else json.dumps(body).encode(), head)
    for n in range(4):
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                return r.read(), r.headers
        except urllib.error.HTTPError as e:
            if e.code == 401:
                fail('Backblaze не принял ключ: проверь keyID и applicationKey — целиком и не наоборот')
            if e.code not in (408, 429, 500, 502, 503, 504) or n == 3:
                fail(f'Backblaze ответил {e.code}: {e.read().decode(errors="replace")[:200]}')
        except OSError as e:
            if n == 3:
                fail(f'Backblaze не отвечает: {e}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default='/root/kopii')
    ap.add_argument('--day', default='')
    a = ap.parse_args()
    kid = os.environ.get('B2_KEY_ID') or getpass.getpass('keyID Backblaze: ', sys.stderr)
    sec = os.environ.get('B2_APP_KEY') or getpass.getpass('applicationKey Backblaze: ', sys.stderr)
    raw, _ = ask(API + '/b2api/v4/b2_authorize_account', {'Authorization': 'Basic ' + base64.b64encode(f'{kid.strip()}:{sec.strip()}'.encode()).decode()})
    d = json.loads(raw)
    st, tok = d['apiInfo']['storageApi'], {'Authorization': d['authorizationToken']}
    buckets = [b for b in (st.get('allowed') or {}).get('buckets') or [] if b and b.get('id')]
    if len(buckets) != 1:
        fail('этот ключ открывает не одну корзину — нужен ключ от корзины с копиями')
    days, more = {}, {}
    while True:
        r = json.loads(ask(st['apiUrl'].rstrip('/') + '/b2api/v4/b2_list_file_versions', tok, {'bucketId': buckets[0]['id'], 'prefix': PREFIX, 'maxFileCount': 1000, **more})[0])
        for f in r.get('files') or []:
            m = re.match(PREFIX + r'(\d{4}-\d{2}-\d{2})/([^/]+)$', f['fileName'])
            if f.get('action') == 'upload' and m:
                was = days.setdefault(m.group(1), {}).get(m.group(2))
                if not was or was['uploadTimestamp'] < f['uploadTimestamp']:
                    days[m.group(1)][m.group(2)] = f
        if not r.get('nextFileName'):
            break
        more = {'startFileName': r['nextFileName'], 'startFileId': r.get('nextFileId')}

    def pick(names):
        return {k: max((n for n in names if re.match(rx, n)), key=lambda n: names[n]['uploadTimestamp'], default=None) for k, rx in KINDS.items()}
    whole = [x for x in sorted(days, reverse=True) if all(pick(days[x])[k] for k in ('KEY', 'SECRETS', 'DB'))]
    day = a.day or (whole or [''])[0]
    if day not in whole:
        fail(f'нет полного набора за {day}' if day else 'в корзине нет ни одного полного набора (база + секреты + ключ копий)')
    print(f'   набор за {day} (есть дней: {len(whole)}, самый старый — {whole[-1]})', file=sys.stderr)
    os.makedirs(a.out, mode=0o700, exist_ok=True)
    for k, name in pick(days[day]).items():
        if not name:
            continue
        f = days[day][name]
        data, head = ask(st['downloadUrl'].rstrip('/') + '/b2api/v4/b2_download_file_by_id?fileId=' + urllib.parse.quote(f['fileId'], safe=''), tok)
        sha1, sha256 = str(f.get('contentSha1') or '').replace('unverified:', ''), (f.get('fileInfo') or {}).get('sha256') or ''
        if len(data) != f['contentLength'] or (len(sha1) == 40 and hashlib.sha1(data).hexdigest() != sha1) or (sha256 and hashlib.sha256(data).hexdigest() != sha256):
            fail(f'{name}: скачался не тот, что клали')
        p = os.path.join(a.out, name)
        with os.fdopen(os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'wb') as out:
            out.write(data)
        print(f'   {name} — {len(data) / 1048576:.1f} МБ, сверен', file=sys.stderr)
        print(f'{k}={p}')


if __name__ == '__main__':
    main()
