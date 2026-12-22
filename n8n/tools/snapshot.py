#!/usr/bin/env python3
"""Снимок процессов n8n в репозиторий: n8n/живые/<процесс>__<id>.json — как они стоят на сервере (22.12, задача 74).

    python3 n8n/tools/snapshot.py bez-skazok-n8n_ДАТА.json.gz [свежий.json ...]
    python3 n8n/tools/snapshot.py --check        # какие копии кода узлов (n8n/*.js, *.sql) разошлись со снимком
    python3 n8n/tools/snapshot.py --assemble все.json   # снимок → один файл для n8n import:workflow, с новыми адресами триггеров

Первый файл — ночная копия (Google Диск, папка «Без сказок — копии сервера», или Telegram, бот конвейера): все процессы сразу.
Дальше — ответы MCP n8n_workflow (full) по процессам, которые меняли после этой ночи: они заменяют копию.
Личные процессы Алекса (МЕНТОР, Марио, WF-*) не берём: репозиторий открытый. Они есть в ночной копии.
Не попадают и служебные поля n8n (staticData, versionId, shared, теги). Ключей в процессах нет — только имена и номера входов;
перед коммитом всё равно: python3 ci/secret_scan.py.

Адрес приёма у триггеров (webhookId) и номер их узла — тоже секрет: n8n строит из них адрес бота и проверочное слово Telegram, по ним
посторонний мог бы послать боту команду. 22.12 первый снимок вынес их в открытый репозиторий — адрес бота сменили в тот же час. Теперь
вместо них в снимке «НОВЫЙ», а --assemble ставит случайные.
"""
import gzip
import json
import os
import re
import sys
import uuid

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'живые')
PERSONAL = re.compile(r'МЕНТОР|Марио|^WF-|web_search|ВРЕМЕННО')
KEYS = ('id', 'name', 'active', 'nodes', 'connections', 'settings')


NEW = 'НОВЫЙ'


def clean(w: dict) -> dict:
    """Процесс без адресов триггеров. У узла Webhook адрес — его путь (он и так в коде Студии и закрыт ключом), номер ставим словом."""
    for n in w['nodes']:
        if n['type'] == 'n8n-nodes-base.webhook':
            n['webhookId'] = n['parameters'].get('path') or NEW
        elif 'webhookId' in n and 'trigger' in n['type'].lower():
            n['webhookId'] = n['id'] = NEW
        else:
            n.pop('webhookId', None)
    return w


def assemble() -> list:
    ws = [w for f in sorted(os.listdir(OUT)) if f.endswith('.json') for w in load(os.path.join(OUT, f))]
    for w in ws:
        for n in w['nodes']:
            for k in ('id', 'webhookId'):
                if n.get(k) == NEW:
                    n[k] = str(uuid.uuid4())
    return ws


def file_name(w: dict) -> str:
    t = re.sub(r'[^\w-]+', '_', w['name'], flags=re.U).strip('_')
    return f"{t[:60].strip('_')}__{w['id']}.json"


def load(path: str) -> list:
    raw = open(path, 'rb').read()
    d = json.loads(gzip.decompress(raw) if raw[:2] == b'\x1f\x8b' else raw)
    return d if isinstance(d, list) else [d]


def check() -> int:
    """n8n/*.js и *.sql — копии кода узлов. Совпадают со снимком байт в байт или нет; у шаблонов (__CRED__, __IDS__) — всегда «разошлась»."""
    codes = {}
    for f in os.listdir(OUT):
        if f.endswith('.json'):
            for w in load(os.path.join(OUT, f)):
                for n in w['nodes']:
                    for k in ('jsCode', 'query'):
                        if n['parameters'].get(k):
                            codes[n['parameters'][k].strip()] = f"{w['name']} → «{n['name']}»"
    root, bad = os.path.join(OUT, '..'), 0
    for f in sorted(x for x in os.listdir(root) if x.endswith(('.js', '.sql'))):
        with open(os.path.join(root, f), encoding='utf-8') as h:
            s = h.read().strip()
        if s in codes:
            continue
        mine = set(s.split('\n'))
        near = max(codes, key=lambda c: len(mine & set(c.split('\n'))))
        bad += 1
        print(f"разошлась: {f} · ближе всего {codes[near]} · строк только в копии {len(mine - set(near.split(chr(10))))}, только на сервере {len(set(near.split(chr(10))) - mine)}")
    print('все копии кода совпадают со снимком' if not bad else f'разошлись: {bad}')
    return 0


def main(argv: list) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 1
    if argv[1] == '--check':
        return check()
    if argv[1] == '--assemble':
        ws = assemble()
        with open(argv[2], 'w', encoding='utf-8') as f:
            json.dump(ws, f, ensure_ascii=False)
        print(f'{argv[2]}: процессов {len(ws)}. Файл с новыми адресами в репозиторий не класть.')
        return 0
    ws = {}
    for p in argv[1:]:
        for w in load(p):
            if 'nodes' in w and w.get('id'):
                ws[w['id']] = w
    keep = [clean(w) for w in ws.values() if not PERSONAL.search(w['name'])]
    os.makedirs(OUT, exist_ok=True)
    names = set()
    for w in keep:
        n = file_name(w)
        names.add(n)
        with open(os.path.join(OUT, n), 'w', encoding='utf-8') as f:
            json.dump({k: w[k] for k in KEYS if k in w}, f, ensure_ascii=False, indent=1, sort_keys=False)
            f.write('\n')
    for old in os.listdir(OUT):
        if old.endswith('.json') and old not in names:
            os.remove(os.path.join(OUT, old))
    print(f'записано {len(names)} процессов, узлов {sum(len(w["nodes"]) for w in keep)}; личных пропущено {len(ws) - len(keep)}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
