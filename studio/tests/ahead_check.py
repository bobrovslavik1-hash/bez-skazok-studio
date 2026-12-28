"""Заранее, до записи (28.12, задача 96; app/ahead.py): переходы к темам просим у сервера монтажа один раз на сценарий, при правке темы — ещё раз,
во время монтажа и после записи — нет. Нужен Postgres (PG*), сервер монтажа подставной."""
import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..'), HERE]
from app import ahead as A, config, db  # noqa: E402

config.WORKER_KEY = 'x'
db.init()
ok = True


def check(cond, what, extra=''):
    global ok
    print(('OK  ' if cond else 'FAIL ') + what + (('  ' + str(extra)[:600]) if not cond else ''))
    ok = ok and bool(cond)


db.x("DELETE FROM k_episodes")
db.x("INSERT INTO studio_directions (workspace_id, id, name, format) VALUES ('main', 'news', 'Без сказок — новости', 'horizontal') ON CONFLICT DO NOTHING")
db.x("UPDATE studio_directions SET fx_hop = 'TRUE', format = 'horizontal', name = 'Без сказок — новости' WHERE id = 'news'")
db.x("INSERT INTO studio_directions (workspace_id, id, name, format, fx_hop) VALUES ('main', 'ah_v', 'Короткие', 'vertical', 'TRUE') ON CONFLICT (workspace_id, id) DO UPDATE SET fx_hop = 'TRUE'")
SC = {'title': 'День', 'chapters': [{'title': 'Удар', 'anchor': 'Ночью снова'}, {'title': 'Бронь', 'anchor': 'Минэкономики предлагает'}],
      'segments': [{'heading': 'Удар', 'text': 'Ночью снова удар [1].'}, {'heading': 'Бронь', 'text': 'Минэкономики предлагает бронь.'}],
      'inserts': [{'marker': '1', 'kind': 'map', 'place': 'Киев'}], 'claims': ['лишнее'] * 50}
SENT, broken = [], []


def put(eid, status='inserts_ready', sc=SC, d='news', ago='1 minute'):
    db.x('DELETE FROM k_episodes WHERE id = %s', (eid,))
    db.x("INSERT INTO k_episodes (id, direction_id, mode, status, script, meta, created_at) VALUES (%s, %s, 'sources', %s, %s, '{}', now() - %s::interval)", (eid, d, status, A.Jsonb(sc), ago))


def worker(method, path, timeout=0, json=None):
    if broken:
        raise RuntimeError('сервер монтажа не отвечает')
    SENT.append((path, json))
    return {'job_id': 'j%d' % len(SENT)}


put('ah-1')
r = A.run_once(worker=worker)
check(r and r['job'] == 'j1' and SENT[0][0] == '/hop/ahead' and SENT[0][1]['vertical'] is False and SENT[0][1]['name'] == 'Без сказок — новости', 'сценарий ждёт запись — переходы попросили', r)
check('claims' not in SENT[0][1]['script'] and len(SENT[0][1]['script']['chapters']) == 2, 'на сервер уходит только нужное')
check(A.run_once(worker=worker) is None and len(SENT) == 1, 'второй раз за тем же не ходим')
q = copy.deepcopy(SC)
q['chapters'][1]['title'] = 'Бронь 100%'
db.x("UPDATE k_episodes SET script = %s WHERE id = 'ah-1'", (A.Jsonb(q),))
check(A.run_once(worker=worker) and len(SENT) == 2 and A.run_once(worker=worker) is None, 'заголовок темы поправили — рисуем заново, один раз')
put('ah-2', status='script_ready')
check(A.run_once(worker=worker) is None, 'длинный: вставки ещё собираются — сервер занят ими, ждём')
v = {'title': 'К', 'segments': SC['segments'], 'inserts': [], 'v': {'stories': [{'n': 1, 'heading': 'Удар'}, {'n': 2, 'heading': 'Бронь'}], 'ready': {'1': 'x' * 99}}}
put('ah-3', status='script_ready', sc=v, d='ah_v')
r = A.run_once(worker=worker)
check(r and r['id'] == 'ah-3' and SENT[-1][1]['vertical'] is True and SENT[-1][1]['script']['v'] == {'stories': v['v']['stories']}, 'короткий — сразу, как готов сценарий', r)
put('ah-4')
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, script, meta, updated_at) VALUES ('ah-r', 'news', 'rec', 'rendering', '{}', '{\"script_id\": \"ah-1\"}', now())")
n = len(SENT)
check(A.run_once(worker=worker) is None and len(SENT) == n, 'идёт монтаж — не мешаем')
db.x("UPDATE k_episodes SET status = 'preview_ready', meta = '{\"script_id\": \"ah-4\"}' WHERE id = 'ah-r'")
check(A.run_once(worker=worker) is None, 'запись по сценарию уже есть — поздно')
db.x("DELETE FROM k_episodes WHERE id = 'ah-r'")
broken.append(1)
R = [A.run_once(worker=worker) for _ in range(5)]
check(sum(bool(x) for x in R) == A.TRIES and 'не отвечает' in R[0]['error'], 'сервер не ответил — три попытки, дальше нарисует монтаж', R)
broken.clear()
put('ah-5', ago='9 hours')
check(A.run_once(worker=worker) is None, 'вчерашний сценарий не трогаем')
db.x("UPDATE studio_directions SET fx_hop = 'FALSE' WHERE id = 'news'")
put('ah-6')
check(A.run_once(worker=worker) is None, '«Перелёт» выключен — рисовать нечего')
db.x("UPDATE studio_directions SET fx_hop = 'TRUE' WHERE id = 'news'")
db.x("DELETE FROM k_episodes WHERE id LIKE 'ah-%'")
db.x("DELETE FROM studio_directions WHERE id = 'ah_v'")
print('ИТОГ: ' + ('всё хорошо' if ok else 'есть ошибки'))
sys.exit(0 if ok else 1)
