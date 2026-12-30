"""18.12 (задача 66) «Тест длины: 12–15 мин через выпуск» (fx_len_test) на Postgres:
- миграция: у новостей «Тест длины» и «Подача: мысль дня» включены, у других направлений — нет;
- запрос К3 «Направления» (n8n/К3_Направления.sql) отдаёт len_next: выключено — пусто; с 4 января (30.12, задача 101) понедельник и среда — short,
  остальные дни — long; день — по Софии, прошлые записи не влияют;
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


def len_next(when=None):
    """Вариант дня; when — «сейчас» по Софии вместо настоящего."""
    q = SQL if when is None else SQL.replace('now()', "(TIMESTAMP '%s' AT TIME ZONE 'Europe/Sofia')" % when)
    rows = [r for r in db.q(q) if r['id'] == D]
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
    check(news['fx_day_thought'] == 'TRUE' and news['fx_len_test'] == 'TRUE', 'миграции: у новостей «Мысль дня» включена, «Короче по понедельникам и средам» — тоже (Алекс 18.12 вечером)')
others = db.q("SELECT id, fx_len_test FROM studio_directions WHERE id <> 'news'")
check(all(r['fx_len_test'] != 'TRUE' for r in others), 'у остальных направлений «Тест длины» выключен')
db.x("INSERT INTO studio_directions (workspace_id, id, name, mode, fx_len_test) VALUES ('main', %s, 'Тест длины', 'sources', 'FALSE')", (D,))

# 2. запрос К3 «Направления»
check(len_next() == '', 'выключено — len_next пусто')
db.x("UPDATE studio_directions SET fx_len_test = 'TRUE' WHERE id = %s", (D,))
week = [len_next(d + ' 13:10') for d in ('2026-12-30', '2026-12-31', '2027-01-04', '2027-01-05', '2027-01-06', '2027-01-07', '2027-01-08', '2027-01-11')]
check(week == ['long', 'long', 'short', 'long', 'short', 'long', 'long', 'short'], 'с 4 января понедельник и среда короткие, до этого и в другие дни — обычный: %s' % week)
check(len_next('2027-01-04 00:05') == 'short' and len_next('2027-01-03 23:55') == 'long', 'день — по Софии')
rec(1, 3)
r2 = rec(2, 1, 'short')
rec(3, 0, 'long')
db.x("UPDATE k_episodes SET created_at = now() - interval '30 hours', status = 'superseded' WHERE id = %s", (f'{D}-r3',))
check(len_next('2027-01-06 13:10') == 'short', 'прошлые записи на вариант дня не влияют')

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
check('yt_d7_watch_min' in monthpack.METRICS, 'метрика «минуты просмотра на 7-й день» есть')

clean()
print('ИТОГ:', 'всё прошло' if not fails else 'ошибок %d' % fails)
sys.exit(1 if fails else 0)
