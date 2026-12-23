"""Расходы и «пустые» запуски (22.12, задача 69): цена Fable 5.2 и длинных запросов Haiku, разовая поправка записанной Fable,
запуски КН1 короче 5 с с вызовом Claude не считаются пустыми (21.12 их не было ни в расходах, ни в журнале). Postgres.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/costs_check.py"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from app import costs, logs, n8n  # noqa: E402

fails = 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (f' — {extra}' if extra and not cond else ''))
    fails += 0 if cond else 1


# ---------- цены ----------
M = 1_000_000
check(costs.usd('claude-fable-5-2', 10_000, 10_000) == 0.48, 'Fable 5.2: $8 / $40 за миллион', costs.usd('claude-fable-5-2', 10_000, 10_000))
check(costs.usd('claude-opus-5-5', 50_000, 40_000) == 1.0 and costs.usd('claude-opus-5-6', 50_000, 40_000) == 1.0, 'Opus 5.5 и 5.6: $4 / $20')
check(costs.usd('claude-sonnet-5-6', 15_889, 4_544) == 0.07722, 'Sonnet 5.6: $2 / $10 (сценарий коротких ≈ $0,08)', costs.usd('claude-sonnet-5-6', 15_889, 4_544))
check(costs.usd('claude-haiku-5-5', 100_000, 1_000) == 0.0105 and costs.usd('claude-haiku-5-5', 100_001, 1_000) == 0.0525, 'Haiku 5.5: длиннее 100 тыс. токенов — $0,50 / $2,50')

# ---------- Fable, записанная по цене Sonnet, поправляется один раз ----------
db.x("DELETE FROM studio_costs WHERE execution_id LIKE 'cc-%%'")
db.x("DELETE FROM studio_settings WHERE key = 'mig:fable_price_2212'")
for x, model, i, o, usd in (('cc-1', 'claude-fable-5-2', 60_000, 35_000, 0.47), ('cc-2', 'claude-opus-5-5', 60_000, 35_000, 0.94)):
    db.x('INSERT INTO studio_costs (execution_id, node, model, input_tokens, output_tokens, usd, at) VALUES (%s, %s, %s, %s, %s, %s, now())', (x, 'n', model, i, o, usd))
db.close()
db.init()
got = {r['execution_id']: float(r['usd']) for r in db.q("SELECT execution_id, usd FROM studio_costs WHERE execution_id LIKE 'cc-%%'")}
check(got == {'cc-1': 1.88, 'cc-2': 0.94}, 'старая запись Fable: $0,47 → $1,88, остальные не тронуты', got)
db.x("UPDATE studio_costs SET usd = 5 WHERE execution_id = 'cc-1'")
db.close()
db.init()
check(float(db.q1("SELECT usd FROM studio_costs WHERE execution_id = 'cc-1'")['usd']) == 5, 'второй раз не пересчитывает')
db.x("DELETE FROM studio_costs WHERE execution_id LIKE 'cc-%%'")

# ---------- «пустые» запуски ----------
names, orig = {'a': 'КН1 · Сценарий коротких', 'b': 'К3 · Сценарий', 'c': 'КН2 · Вставки'}, n8n.workflow_name
n8n.workflow_name = lambda wid: names.get(wid, '')


def run(wid, sec, mode='trigger', status='success'):
    return {'status': status, 'mode': mode, 'workflowId': wid, 'startedAt': '2026-12-21T12:00:00.000Z', 'stoppedAt': f'2026-12-21T12:00:{sec:06.3f}Z'}


check(not logs.is_quiet(run('a', 3.4)) and logs.is_quiet(run('a', 0.1)), 'КН1: 3,4 с — был вызов Claude, 0,1 с — делать было нечего')
check(logs.is_quiet(run('b', 3.4)) and logs.is_quiet(run('c', 3.4)) and not logs.is_quiet(run('b', 6)), 'остальные процессы — как раньше, 5 с')
check(not logs.is_quiet(run('a', 0.1, status='error')) and not logs.is_quiet(run('b', 1, mode='manual')), 'ошибка и ручной запуск — никогда не «пусто»')

# ---------- запись расходов одного процесса: КН1 на 3,7 с — в учёте, пустые проверки — нет, второй раз не считает ----------
runs = [{'id': str(i), 'status': st, 'mode': 'trigger', 'workflowId': 'a', 'startedAt': '2026-12-21T12:00:00.000Z', 'stoppedAt': f'2026-12-21T12:00:{sec:06.3f}Z'}
        for i, st, sec in ((9000003, 'success', 0.1), (9000002, 'success', 3.7), (9000001, 'success', 50))]
usage = {'id': 'msg_1', 'model': 'claude-sonnet-5-6', 'usage': {'input_tokens': 15_889, 'output_tokens': 4_544}, 'episode_id': 'short_day-x'}
n8n.executions = lambda limit=50, status=None, workflow_id=None, cursor=None, own=None: {'data': runs, 'nextCursor': None}
n8n.execution = lambda eid, with_data=True: {'data': {'resultData': {'runData': {'Claude': [{'data': {'main': [[{'json': dict(usage, id='msg_' + str(eid))}]]}}]}}}}
db.x("DELETE FROM studio_scan WHERE workflow_id = 'cc-a'")
n1, n2 = costs.scan_workflow('cc-a', 'КН1 · Сценарий коротких'), costs.scan_workflow('cc-a', 'КН1 · Сценарий коротких')
got = db.q("SELECT execution_id, usd, episode_id FROM studio_costs WHERE workflow_id = 'cc-a' ORDER BY execution_id")
check((n1, n2) == (2, 0) and [r['execution_id'] for r in got] == ['9000001', '9000002'] and float(got[0]['usd']) == 0.07722 and got[0]['episode_id'] == 'short_day-x',
      'запуски с Claude (50 с и 3,7 с) записаны один раз, пустая проверка — нет', (n1, n2, got))
db.x("DELETE FROM studio_costs WHERE workflow_id = 'cc-a'")
db.x("DELETE FROM studio_scan WHERE workflow_id = 'cc-a'")
n8n.workflow_name = orig

print('ИТОГ:', 'всё ОК' if not fails else f'ошибок: {fails}')
sys.exit(1 if fails else 0)
