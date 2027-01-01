"""18.12 (задача 66) «Тест длины: 12–15 мин через выпуск» (fx_len_test) на Postgres:
- миграция: у новостей «Тест длины» и «Подача: мысль дня» включены, у других направлений — нет;
- запрос К3 «Направления» (n8n/К3_Направления.sql) отдаёт len_next: выключено — пусто; записей нет — short; прошлая запись (до сегодня)
  короткая — long, обычная — short; сегодняшняя запись и «Заменён новым» не считаются (пересборка в тот же день — тот же вариант);
- журнал экспериментов: у эксперимента «len1215» (метки) Студия сама ставит метки по script.len_variant записи: short → вариант,
  long → база; запись без варианта и «Заменён новым» — без метки; ручную метку не перезаписывает.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/len_test_check.py"""
import datetime as dt
import zoneinfo
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from app import monthpack  # noqa: E402
from psycopg.types.json import Jsonb  # noqa: E402

fails = 0


def check(cond, msg):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg)
    fails += 0 if cond else 1


SQL = open(os.path.join(HERE, '..', '..', 'n8n', 'К3_Направления.sql'), encoding='utf-8').read()
D = 'lentest'
UTC = dt.timezone.utc
# (18.12, задача 68) не «сейчас», а 08:00 сегодняшнего дня по Софии: иначе после 22:00 по Софии запись «вчера + 2 ч»
# попадала в сегодня и тест краснел по времени суток, а не по коду
_TODAY = dt.datetime.now(zoneinfo.ZoneInfo('Europe/Sofia')).date()
NOW = dt.datetime(_TODAY.year, _TODAY.month, _TODAY.day, 8, 0, tzinfo=zoneinfo.ZoneInfo('Europe/Sofia')).astimezone(UTC)


def clean():
    db.x("DELETE FROM k_episodes WHERE direction_id = %s", (D,))
    db.x("DELETE FROM studio_experiment_marks WHERE episode_id LIKE %s", (D + '-%',))
    db.x("DELETE FROM studio_experiments WHERE direction_id = %s", (D,))
    db.x("DELETE FROM studio_directions WHERE id = %s", (D,))


def len_next():
    rows = [r for r in db.q(SQL) if r['id'] == D]
    return rows[0]['len_next'] if rows else None


def rec(n, days_ago, variant=None, status='published'):
    """Сценарий (с вариантом или без) и запись по нему days_ago дней назад."""
    t = NOW - dt.timedelta(days=days_ago)
    sid, rid = f'{D}-s{n}', f'{D}-r{n}'
    db.x("INSERT INTO k_episodes (id, direction_id, mode, status, script, created_at) VALUES (%s, %s, 'sources', 'used', %s, %s)",
         (sid, D, Jsonb({'title': 'с' + str(n), **({'len_variant': variant} if variant else {})}), t))
    db.x("INSERT INTO k_episodes (id, direction_id, mode, status, meta, created_at, updated_at) VALUES (%s, %s, 'rec', %s, %s, %s, now())",
         (rid, D, status, Jsonb({'script_id': sid}), t + dt.timedelta(hours=2)))
    return rid


clean()
# 1. миграция
news = db.q1("SELECT fx_day_thought, fx_len_test FROM studio_directions WHERE id = 'news'")
if news:
    check(news['fx_day_thought'] == 'TRUE' and news['fx_len_test'] == 'FALSE', 'миграции: у новостей «Мысль дня» включена, «Тест длины» выключен (Алекс 18.12 вечером)')
others = db.q("SELECT id, fx_len_test FROM studio_directions WHERE id <> 'news'")
check(all(r['fx_len_test'] != 'TRUE' for r in others), 'у остальных направлений «Тест длины» выключен')
db.x("INSERT INTO studio_directions (workspace_id, id, name, mode, fx_len_test) VALUES ('main', %s, 'Тест длины', 'sources', 'FALSE')", (D,))

# 2. запрос К3 «Направления»
check(len_next() == '', 'выключено — len_next пусто')
db.x("UPDATE studio_directions SET fx_len_test = 'TRUE' WHERE id = %s", (D,))
check(len_next() == 'short', 'включено, записей нет — первый короткий')
rec(1, 3)   # обычный выпуск до теста (без варианта)
check(len_next() == 'short', 'прошлая запись до теста (без варианта) — короткий')
r2 = rec(2, 1, 'short')
check(len_next() == 'long', 'вчера был короткий — сегодня обычный')
rec(3, 0, 'long')   # сегодняшняя запись (пересборка / второй заход того же дня)
check(len_next() == 'long', 'сегодняшняя запись не меняет вариант дня (пересборка — тот же)')
db.x("UPDATE k_episodes SET created_at = now() - interval '30 hours', status = 'superseded' WHERE id = %s", (f'{D}-r3',))
check(len_next() == 'long', '«Заменён новым» не считается')

# 3. метки эксперимента
exp = monthpack.exp_save({'title': 'Длина: 12–15 против 25–30', 'code': 'len1215', 'direction_id': D, 'mode': 'marks', 'status': 'running',
                          'started': (NOW - dt.timedelta(days=5)).date().isoformat(), 'flag': 'fx_len_test'}, 'test')
xid = exp.get('id') or (exp.get('experiment') or {}).get('id')
r4 = rec(4, 2, 'long')
monthpack.exp_mark(xid, r4, 'test', 'owner')   # ручная метка — не трогаем
lst = [x for x in monthpack.exp_list(D) if x['code'] == 'len1215'][0]
by = {m['episode_id']: m['arm'] for m in lst['marks']}
check(by.get(r2) == 'test', 'короткий → вариант (метка сама)')
check(by.get(r4) == 'test', 'ручная метка не перезаписана')
check(f'{D}-r1' not in by and f'{D}-r3' not in by, 'без варианта и «Заменён новым» — без метки')
n_again = monthpack.auto_marks([{'id': xid, 'code': 'len1215', 'mode': 'marks', 'direction_id': D}])
check(n_again == 0, 'повторный проход новых меток не ставит')
r5 = rec(5, 4, 'long')
monthpack.exp_list(D)
check({m['episode_id']: m['arm'] for m in [x for x in monthpack.exp_list(D) if x['code'] == 'len1215'][0]['marks']}.get(r5) == 'base', 'обычный → база')
# 01.01 (задача 101): начало по образцу А / Б — метки тоже ставит Студия, по script.open_style: сравнение 18.01 без ручной работы
exp2 = monthpack.exp_save({'title': 'Начало: А или Б', 'code': 'open-ab', 'direction_id': D, 'mode': 'marks', 'status': 'running', 'started': (NOW - dt.timedelta(days=9)).date().isoformat(), 'flag': 'fx_open_ab'}, 'test')
ra, rb, rn = rec(6, 6), rec(7, 7), rec(8, 8)
for sid, st in ((f'{D}-s6', 'a'), (f'{D}-s7', 'b')):
    db.x("UPDATE k_episodes SET script = script || %s WHERE id = %s", (Jsonb({'open_style': st}), sid))
got = {m['episode_id']: m['arm'] for m in next(x for x in monthpack.exp_list(D) if x['code'] == 'open-ab')['marks']}
check(got == {ra: 'base', rb: 'test'}, 'начало А → база, Б → вариант, выпуск без образца — без метки: %s' % got)
check('yt_d7_watch_min' in monthpack.METRICS, 'метрика «минуты просмотра на 7-й день» есть')

clean()
print('ИТОГ:', 'всё прошло' if not fails else 'ошибок %d' % fails)
sys.exit(1 if fails else 0)
