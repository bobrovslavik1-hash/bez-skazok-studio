"""Снимок процессов n8n в открытом репозитории (22.12, задача 74): в нём нет адресов триггеров, а собрать из него рабочие процессы можно.

    python3 n8n/tests/snapshot_check.py"""
import copy
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'n8n', 'tools'))
import snapshot as sn  # noqa: E402

UUID = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')
bad = []


def ok(cond, text):
    print(('✅ ' if cond else '❌ ') + text)
    if not cond:
        bad.append(text)


files = sorted(f for f in os.listdir(sn.OUT) if f.endswith('.json'))
ws = [w for f in files for w in sn.load(os.path.join(sn.OUT, f))]
ok(len(ws) >= 30, f'процессов в снимке: {len(ws)}')
leak = [f"{w['name']} → {n['name']}" for w in ws for n in w['nodes'] if UUID.match(str(n.get('webhookId') or ''))]
ok(not leak, 'адресов приёма (webhookId) в снимке нет' + (': ' + '; '.join(leak[:5]) if leak else ''))
trig = [n for w in ws for n in w['nodes'] if 'trigger' in n['type'].lower() and 'webhookId' in n]
ok(trig and all(n['webhookId'] == n['id'] == sn.NEW for n in trig), f'у триггеров с адресом — «{sn.NEW}» вместо адреса и номера узла: {len(trig)}')
ok(all(sn.file_name(w) == f for f, w in zip(files, ws)), 'имя файла = процесс и его номер')
ok(not [w['name'] for w in ws if sn.PERSONAL.search(w['name'])], 'личных и временных процессов нет')

lost = []
for w in ws:
    names = [n['name'] for n in w['nodes']]
    if len(set(names)) != len(names):
        lost.append(w['name'] + ': два узла с одним именем')
    for src, outs in w['connections'].items():
        lost += [f"{w['name']}: {src}" for x in [src] if x not in names]
        lost += [f"{w['name']}: {src} → {c['node']}" for kind in outs.values() for o in kind for c in (o or []) if c['node'] not in names]
ok(not lost, 'все связи ведут к существующим узлам' + (': ' + '; '.join(lost[:5]) if lost else ''))

fresh, again = sn.assemble(), sn.assemble()
ids = [n['webhookId'] for w in fresh for n in w['nodes'] if 'trigger' in n['type'].lower() and 'webhookId' in n]
ok(ids and all(UUID.match(x) for x in ids) and len(set(ids)) == len(ids), 'сборка: у каждого триггера свой новый адрес')
ok(ids != [n['webhookId'] for w in again for n in w['nodes'] if 'trigger' in n['type'].lower() and 'webhookId' in n], 'каждая сборка — другие адреса')
ok(sn.NEW not in [n.get(k) for w in fresh for n in w['nodes'] for k in ('id', 'webhookId')], f'пометок «{sn.NEW}» после сборки не осталось')
hooks = [n for w in fresh for n in w['nodes'] if n['type'] == 'n8n-nodes-base.webhook']
ok(hooks and all(n['webhookId'] == n['parameters']['path'] for n in hooks), f'узлы Webhook: путь прежний, как в коде Студии ({len(hooks)})')
ok(all(n['parameters'].get('authentication') == 'headerAuth' for n in hooks), 'узлы Webhook закрыты ключом')

live = {'nodes': [{'id': '1', 'name': 'бот', 'type': 'n8n-nodes-base.telegramTrigger', 'webhookId': 'x', 'parameters': {}},
                  {'id': '2', 'name': 'сообщить', 'type': 'n8n-nodes-base.telegram', 'webhookId': 'y', 'parameters': {}},
                  {'id': '3', 'name': 'ждём', 'type': 'n8n-nodes-base.wait', 'webhookId': 'z', 'parameters': {}},
                  {'id': '4', 'name': 'вход', 'type': 'n8n-nodes-base.webhook', 'webhookId': 'w', 'parameters': {'path': 'студия'}}]}
got = [(n['id'], n.get('webhookId')) for n in sn.clean(copy.deepcopy(live))['nodes']]
ok(got == [(sn.NEW, sn.NEW), ('2', None), ('3', None), ('4', 'студия')], 'очистка: ' + json.dumps(got, ensure_ascii=False))
print('ИТОГ:', 'всё прошло' if not bad else f'ошибок {len(bad)}')
sys.exit(1 if bad else 0)
