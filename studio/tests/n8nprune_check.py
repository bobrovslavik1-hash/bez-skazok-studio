"""Пустые запуски n8n — вон (studio/app/n8nprune.py, 25.12, задача 84) — n8n подставной, 60 часов истории как на сервере.
Удаляются только пустые проверки старше 6 часов у процессов, которые ходят чаще раза в час, и успешные публикации старше 3 суток; ошибки, запуски с
работой, редкие и личные процессы и последние 5 запусков каждого — остаются. Много — за несколько проходов; нет права — ничего не удаляет и говорит почему.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=ci_n8nprune python3 studio/tests/n8nprune_check.py"""
import datetime as dt
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
os.environ.setdefault('STUDIO_SECRET', 'тест-секрет-студии-1234567890')
from app import config, db, inventory, n8n, n8nprune as pr  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'), os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
fails = 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + ('' if cond else f'  {str(extra)[:700]}'))
    fails += 0 if cond else 1


NOW = dt.datetime(2026, 12, 25, 9, 0, tzinfo=dt.timezone.utc)
RUNS = []


def add(wid, ago_min, took=0.4, status='success', mode='trigger'):
    a = NOW - dt.timedelta(minutes=ago_min)
    RUNS.append({'workflowId': wid, 'startedAt': a.isoformat().replace('+00:00', 'Z'), 'stoppedAt': (a + dt.timedelta(seconds=took)).isoformat().replace('+00:00', 'Z'), 'status': status, 'mode': mode})


for m in range(0, 60 * 60, 2):
    add('k5', m)                                   # пустая проверка папки каждые 2 минуты
for m in (300, 1500, 2900):
    add('k5', m + 1, took=1800)                    # настоящий монтаж
add('k5', 2001, status='error')
for d in range(12):
    add('lichnyj', 60 * 12 * d + 5)                # личный процесс два раза в сутки, тоже короткий
for m in range(0, 60 * 60, 360):
    add('redkij', m + 3)                           # раз в 6 часов
for h in (2, 50, 80, 100, 120, 140, 160, 180):
    add('C8kXFSVvCkAlO0lt', h * 60, took=200, mode='integrated')      # публикации: держат в истории ролики
add('C8kXFSVvCkAlO0lt', 170 * 60, took=5, status='error', mode='integrated')
RUNS.sort(key=lambda e: e['startedAt'])
for i, e in enumerate(RUNS):
    e['id'] = str(100 + i)
RUNS.reverse()
LIVE, CAN = {e['id']: e for e in RUNS}, {'ok': True}


def executions(limit=250, cursor=None, own=None, **k):
    rows = [e for e in RUNS if e['id'] in LIVE]
    a = int(cursor or 0)
    return {'data': rows[a:a + limit], 'nextCursor': str(a + limit) if len(rows) > a + limit else None}


def delete(eid):
    if not CAN['ok']:
        raise n8n.N8nError('n8n ответил 403: {"message":"Forbidden"}')
    if str(eid) not in LIVE:
        raise n8n.N8nError('n8n ответил 404: {"message":"Not Found"}')
    del LIVE[str(eid)]


n8n.executions, n8n.delete_execution, n8n.workflow_name = executions, delete, lambda w: str(w)
db.x("DELETE FROM studio_settings WHERE key = 'n8n:prune'")
of = lambda w: [e for e in LIVE.values() if e['workflowId'] == w]      # noqa: E731
CAN['ok'] = False
before = len(LIVE)
r = pr.run(NOW)
check(r['deleted'] == 0 and 'нет права' in r['error'] and len(LIVE) == before, 'у ключа нет права удалять — ничего не тронуто, причина записана', r)
CAN['ok'], pr.PER_PASS = True, 1000
r1 = pr.run(NOW)
r2 = pr.run(NOW)
r3 = pr.run(NOW)
check(r1['deleted'] == 1000 and r1['left'] > 0 and r2['left'] == 0 and r3['deleted'] == 0, 'много — за несколько проходов, потом делать нечего', (r1, r2, r3))
quiet = [e for e in of('k5') if e['stoppedAt'] and (dt.datetime.fromisoformat(e['stoppedAt'].replace('Z', '+00:00')) - dt.datetime.fromisoformat(e['startedAt'].replace('Z', '+00:00'))).total_seconds() < 5 and e['status'] == 'success']
check(180 <= len(quiet) <= 182, f'пустые проверки — только за последние 6 часов ({len(quiet)})')
check(len([e for e in of('k5') if e['status'] == 'error']) == 1 and len(of('k5')) == len(quiet) + 4, 'монтаж и ошибка на месте')
check(len(of('lichnyj')) == 12 and len(of('redkij')) == 10, 'личный и редкий процессы не тронуты', (len(of('lichnyj')), len(of('redkij'))))
check(len(of('C8kXFSVvCkAlO0lt')) == 3 and [e for e in of('C8kXFSVvCkAlO0lt') if e['status'] == 'error'], 'публикации старше суток убраны (ролики в истории n8n), последние две и ошибка — нет', len(of('C8kXFSVvCkAlO0lt')))
db.set_setting('host:inventory', {'at': NOW.isoformat(), 'n8n': {'version': '2.49.5'}})
check(r3['total'] == r1['deleted'] + r2['deleted'] and inventory.report('n8n').get('prune', {}).get('total') == r3['total'], 'счёт виден в server_inventory(section=n8n)', r3)
check(pr.victims([], NOW) == [] and pr.victims([{'id': '1', 'workflowId': 'x', 'status': 'running', 'startedAt': NOW.isoformat(), 'stoppedAt': None}], NOW) == [], 'пусто и идущий запуск — ничего')
db.close()
print('ИТОГ:', 'всё прошло' if not fails else f'ошибок {fails}')
sys.exit(1 if fails else 0)
