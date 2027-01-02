"""«Пульс» выпуска (18.12, Главный план 3, задача 59; alerts.py, правило 15) — на Postgres, выдуманные выпуски.
Ждём: сценарий есть, записи нет → одно напоминание в 16:00 и тишина в 17:00; запись монтируется меньше часа — норма, ждём;
дольше часа или ошибка — «стоит на шаге X»; превью готово, но не опубликовано к 17:00 — второе сообщение, опубликовано — тишина;
повтор за день не шлётся; нет ни сценария, ни записи, переключатель выключен или позже 22:00 — тишина; миграция включает у новостей.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/pulse_check.py"""
import datetime as dt
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from app import alerts  # noqa: E402

fails = 0
UTC = dt.timezone.utc
P = 'ptest-'


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)) if extra else ''))
    fails += 0 if cond else 1


def sofia(day, hh, mm=0):
    """Время по Софии (зимой UTC+2) → UTC."""
    return dt.datetime(2026, 12, day, hh - 2, mm, tzinfo=UTC)


def outbox():
    return [r['text'] for r in db.q("SELECT text FROM studio_outbox WHERE kind = 'alert' ORDER BY id")]


def clean():
    db.x("DELETE FROM studio_alerts")
    db.x("DELETE FROM studio_outbox WHERE kind = 'alert'")
    db.x('DELETE FROM k_episodes WHERE id LIKE %s', (P + '%',))


def ep(eid, mode, status, created, direction='news', meta=None, title=''):
    db.x("INSERT INTO k_episodes (id, direction_id, mode, status, script, meta, created_at, updated_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
         (P + eid, direction, mode, status, db.Jsonb({'title': title}) if title else None, db.Jsonb(meta or {}), created, created))
    # триггер учёта этапов дописал в timeline «сейчас» — ставим свою историю статусов (UPDATE без смены статуса его не будит)
    db.x('UPDATE k_episodes SET meta = %s WHERE id = %s', (db.Jsonb(meta or {}), P + eid))


def pulse(now):
    return alerts.rule_pulse({'news'}, now, alerts.cfg(), config.WORKSPACE)


clean()
db.x("DELETE FROM studio_directions WHERE id IN ('news', 'ptest')")
for did, name in (('news', 'Без сказок — новости'), ('ptest', 'Тест пульса')):
    db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES ('main', %s, %s)", (did, name))

# ---------- миграция ----------
db.x("DELETE FROM studio_settings WHERE key = 'mig:news_pulse_1812'")
db.x('UPDATE studio_directions SET fx_pulse = NULL')
db.init()
fl = {r['id']: r['fx_pulse'] for r in db.q("SELECT id, fx_pulse FROM studio_directions WHERE id IN ('news', 'ptest')")}
check(fl == {'news': 'TRUE', 'ptest': 'FALSE'}, 'миграция: «Пульс выпуска» включён у новостей, у остальных выключен', fl)
db.x("UPDATE studio_directions SET fx_pulse = 'FALSE' WHERE id = 'news'")
db.init()
check(db.q1("SELECT fx_pulse FROM studio_directions WHERE id = 'news'")['fx_pulse'] == 'FALSE', 'миграция второй раз не включает выключенное руками')
db.x("UPDATE studio_directions SET fx_pulse = 'TRUE', fx_alerts = 'TRUE' WHERE id = 'news'")
check(alerts.pulse_dirs() == {'news'}, 'pulse_dirs — только новости')

# ---------- нет ни сценария, ни записи ----------
check(pulse(sofia(18, 16, 5)) == 0 and outbox() == [], 'сегодня выпуска в планах нет — тишина')

# ---------- сценарий есть, записи нет ----------
ep('s18', 'sources', 'inserts_ready', sofia(18, 14, 10), title='Сценарий 18')
check(pulse(sofia(18, 15, 55)) == 0 and outbox() == [], 'до 16:00 — тишина')
check(pulse(sofia(18, 16, 5)) == 1 and len(outbox()) == 1 and 'записи пока нет' in outbox()[0] and '16:00' in outbox()[0],
      'в 16:00 сценарий есть, записи нет — одно напоминание', outbox())
check(pulse(sofia(18, 16, 10)) == 0 and len(outbox()) == 1, 'через 5 минут — не повторяет')
check(pulse(sofia(18, 17, 5)) == 0 and len(outbox()) == 1, 'в 17:00 записи всё ещё нет — второе напоминание не шлёт')
clean()

# ---------- запись монтируется: меньше часа — норма, дольше — «стоит на шаге» ----------
ep('s19', 'sources', 'used', sofia(19, 14, 0), title='Сценарий 19')
ep('r19', 'rec', 'rendering', sofia(19, 15, 30), meta={'script_id': P + 's19'})
check(pulse(sofia(19, 16, 5)) == 0 and outbox() == [], 'запись монтируется 35 минут без ошибки — норма, «пульс» ждёт')
n = pulse(sofia(19, 16, 35))
ob = outbox()
check(n == 1 and len(ob) == 1 and 'стоит на шаге' in ob[0] and 'Сценарий 19' in ob[0] and 'запись пришла в 15:30' in ob[0] and '1 ч 05 мин' in ob[0],
      'монтаж дольше часа — «стоит на шаге X», название из сценария, время записи', ob)
check(pulse(sofia(19, 17, 5)) == 0 or len(outbox()) == 2, 'в 17:00 при всё ещё идущем монтаже — не больше одного второго сообщения')
clean()

# ---------- монтаж упал — сразу, с причиной ----------
ep('s20', 'sources', 'used', sofia(20, 14, 0), title='Сценарий 20')
ep('r20', 'rec', 'error', sofia(20, 15, 40), meta={'script_id': P + 's20', 'fail': 'AssemblyAI: 503 Service Unavailable'})
check(pulse(sofia(20, 16, 1)) == 1 and 'монтаж упал: AssemblyAI: 503' in outbox()[0], 'ошибка монтажа — сразу в 16:00, с причиной', outbox())
clean()

# ---------- превью готово, не опубликовано к 17:00 ----------
ep('s21', 'sources', 'used', sofia(21, 13, 0), title='Сценарий 21')
ep('r21', 'rec', 'preview_ready', sofia(21, 15, 0), meta={'script_id': P + 's21', 'timeline': [
    {'s': 'recording', 'at': sofia(21, 15, 0).isoformat()}, {'s': 'preview_ready', 'at': sofia(21, 15, 52).isoformat()}]})
check(pulse(sofia(21, 16, 5)) == 0 and outbox() == [], 'в 16:00 превью уже есть — тишина')
check(pulse(sofia(21, 17, 3)) == 1 and 'не опубликован' in outbox()[0] and 'готово с 15:52' in outbox()[0] and 'Опубликовать везде' in outbox()[0],
      'в 17:00 превью есть, а выпуск не опубликован — второе сообщение со временем превью', outbox())
check(pulse(sofia(21, 17, 30)) == 0 and len(outbox()) == 1, 'и только один раз')
clean()

# ---------- 28.12 превью стало готово в 17:19, а «не опубликован» пришло в 17:20: человек его ещё не посмотрел ----------
ep('s28', 'sources', 'used', sofia(28, 13, 0), title='Сценарий 28')
ep('r28', 'rec', 'preview_ready', sofia(28, 16, 34), meta={'script_id': P + 's28', 'timeline': [{'s': 'preview_ready', 'at': sofia(28, 17, 19).isoformat()}]})
check(pulse(sofia(28, 17, 20)) == 0 and pulse(sofia(28, 18, 0)) == 0 and outbox() == [], 'превью только что готово — не торопим')
check(pulse(sofia(28, 18, 5)) == 1 and 'готово с 17:19' in outbox()[0], 'через 45 минут всё ещё не опубликовано — одно напоминание', outbox())
clean()

# ---------- опубликовано до 17:00 — тишина ----------
ep('s22', 'sources', 'used', sofia(22, 13, 0))
ep('r22', 'rec', 'published', sofia(22, 15, 0), meta={'script_id': P + 's22'})
check(pulse(sofia(22, 17, 5)) == 0 and outbox() == [], 'опубликовано — в 17:00 тишина')
clean()

# ---------- переключатель выключен, позже 22:00 ----------
ep('s23', 'sources', 'inserts_ready', sofia(23, 13, 0), direction='ptest')
check(pulse(sofia(23, 16, 5)) == 0 and outbox() == [], 'у направления «пульс» выключен — тишина')
ep('s23n', 'sources', 'inserts_ready', sofia(23, 13, 0))
check(pulse(sofia(23, 22, 30)) == 0 and outbox() == [], 'позже 22:00 — не шлёт')
db.x("UPDATE studio_directions SET fx_pulse = 'FALSE' WHERE id = 'news'")
check(pulse(sofia(23, 16, 5)) == 0 and outbox() == [], 'выключили у новостей — молчит')
db.x("UPDATE studio_directions SET fx_pulse = 'TRUE' WHERE id = 'news'")
clean()

# ---------- через run_once (как раз в 5 минут) ----------
ep('s24', 'sources', 'inserts_ready', sofia(24, 13, 0), title='Сценарий 24')
r = alerts.run_once(sofia(24, 16, 7))
check(r.get('15 пульс выпуска') == 1 and len(outbox()) == 1, 'run_once: правило 15 в общем списке, одно сообщение', r)
clean()
db.x("DELETE FROM studio_directions WHERE id = 'ptest'")
print('\nИТОГ: ' + ('всё ОК' if not fails else 'ошибок %d' % fails))
sys.exit(1 if fails else 0)
