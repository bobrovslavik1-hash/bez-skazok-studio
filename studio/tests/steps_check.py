"""Шаги выпуска (22.12, Главный план 10.2–10.3, задача 70; studio/app/steps.py) — на Postgres, выдуманные выпуски.
Сверка планов: 5 РАЗНЫХ записей подряд без отличий → «План монтажа в коде» включается сам, одно сообщение; «Пересобрать» той же записи —
одна запись; отличие или другая версия — счёт заново, одно сообщение на выпуск; выключил владелец — сами больше не включаем.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/steps_check.py"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from app import steps  # noqa: E402

fails, N = 0, 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)) if extra else ''))
    fails += 0 if cond else 1


def ep(plan_py, file=None, mode='rec', direction='news'):
    global N
    N += 1
    db.x("INSERT INTO k_episodes (id, direction_id, mode, status, drive_file_id, meta, created_at) VALUES (%s, %s, %s, 'preview_ready', %s, %s, now() - interval '10 days' + %s * interval '1 hour')",
         ('st-%d' % N, direction, mode, file or 'file-%d' % N, db.Jsonb({'stats': dict({'cuts': 1}, **({'plan_py': plan_py} if plan_py else {}))}), N))
    return 'st-%d' % N


def flag(did='news'):
    return db.q1("SELECT fx_plan_py FROM studio_directions WHERE id = %s", (did,))['fx_plan_py']


def out():
    r = [x['text'] for x in db.q("SELECT text FROM studio_outbox ORDER BY id")]
    db.x('DELETE FROM studio_outbox')
    return r


OK, BAD = {'v': 'p1', 'same': True, 'diff': [], 'error': None}, {'v': 'p1', 'same': False, 'diff': ['edl.inserts[3].at_ms: 100 → 140'], 'error': None}
db.x("DELETE FROM studio_directions WHERE id = 'news'")
db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES ('main', 'news', 'Без сказок — новости')")
db.init()   # второй запуск миграций — без ошибок, значение по умолчанию
check(flag() == 'FALSE', 'по умолчанию выключено')
out()
check(steps.plan_check() == [] and steps.plan_state('news')['run'] == 0, 'выпусков со сверкой нет — тишина')
ep(None)
for _ in range(3):
    ep(OK)
for _ in range(3):
    ep(OK, file='same-file')   # «Пересобрать» три раза — одна запись
check(steps.plan_state('news')['run'] == 4 and steps.plan_check() == [] and flag() == 'FALSE', '3 записи и три пересборки одной — это 4 записи, ждём')
b = ep(BAD)
check(steps.plan_state('news')['run'] == 0 and steps.plan_check() == [('news', 'diff')], 'планы разошлись — счёт заново')
m = out()
check(len(m) == 1 and b in m[0] and 'at_ms' in m[0] and 'по плану n8n' in m[0], 'одно сообщение: выпуск и что отличается', m)
check(steps.plan_check() == [] and out() == [], 'второй раз о том же выпуске не пишем')
e = ep({'v': None, 'same': False, 'diff': [], 'error': 'connect ECONNREFUSED'})
check(steps.plan_check() == [('news', 'diff')] and 'не посчитал' in out()[0], 'сервер не ответил — так и говорим', e)
ep(OK, mode='sources')
for _ in range(4):
    ep(OK)
check(steps.plan_state('news')['run'] == 4 and steps.plan_check() == [], '4 подряд после отличия — рано')
ep(OK)
check(steps.plan_check() == [('news', 'on')] and flag() == 'TRUE', '5 подряд — включилось само')
m = out()
check(len(m) == 1 and '5 записей подряд' in m[0], 'одно сообщение', m)
check(steps.plan_check() == [] and out() == [], 'включено — больше не трогаем')
db.x("UPDATE studio_directions SET fx_plan_py = 'FALSE' WHERE id = 'news'")
ep(OK)
check(steps.plan_check() == [] and flag() == 'FALSE' and out() == [], 'выключил владелец — сами не включаем')
db.x("DELETE FROM studio_settings WHERE key = 'plan_check:news'")
ep(dict(OK, v='p2'))
check(steps.plan_state('news')['run'] == 1 and steps.plan_check() == [], 'новая версия плана — счёт заново')
db.close()
print('ИТОГ:', 'всё прошло' if not fails else 'ошибок %d' % fails)
sys.exit(1 if fails else 0)
