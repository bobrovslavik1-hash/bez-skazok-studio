"""Проверка «Памяти выпусков» в Студии (studio/app/memory.py, 08.12) на настоящей Postgres и настоящих сценариях 7–8.12:
паспорт после монтажа (сюжеты, начало, обложка по строке, секунды по главам, ключи без названий изданий, числа без меток вставок
и дат, обещания, ссылки источников), один паспорт на сценарий (из пересборок — вышедшая), повторный проход ничего не меняет,
отменённая запись — паспорт «dead», «держать тему», просмотры постов t.me/s.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/memory_check.py
(база с таблицами worker/schema.sql; миграции Студии проверка применяет сама)"""
import gzip, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db, memory, sources  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from psycopg.types.json import Jsonb  # noqa: E402

fails = 0


def check(cond, msg):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg)
    fails += 0 if cond else 1


fx = json.loads(gzip.open(os.path.join(HERE, 'fixtures', 'memory_scripts_0708.json.gz')).read())
P = 'mtest-'
db.x("DELETE FROM k_episodes WHERE id LIKE %s", (P + '%',))
db.x("DELETE FROM studio_passports WHERE script_id LIKE %s", (P + '%',))
for s in fx['scripts']:
    db.x("""INSERT INTO k_episodes (id, direction_id, mode, minutes, status, script, meta, created_at, updated_at)
            VALUES (%s, 'mtest', 'sources', 30, 'used', %s, '{}'::jsonb, %s, %s)""", (P + s['id'], Jsonb(s['script']), s['created_at'], s['updated_at']))
for r in fx['recs']:
    meta = {'script_id': P + r['script_id'], 'chapters_text': r['chapters_text'], 'stats': r['stats'], 'cover': r['cover'], 'timeline': r['timeline'],
            'pub': {'cover': r['pub_cover']}}
    db.x("""INSERT INTO k_episodes (id, direction_id, mode, status, meta, created_at, updated_at, drive_file_id)
            VALUES (%s, 'mtest', 'rec', %s, %s, %s, %s, %s)""", (P + r['id'], r['status'], Jsonb(meta), r['created_at'], r['updated_at'], r['drive_file_id']))
# пересборка той же записи — заменена (не должна давать второй паспорт)
db.x("""INSERT INTO k_episodes (id, direction_id, mode, status, meta, created_at, updated_at)
        SELECT id || '-old', direction_id, mode, 'superseded', meta, created_at - interval '1 hour', updated_at FROM k_episodes WHERE id = %s""",
     (P + 'news-20261207-1632-rq4d',))
# (22.12) записи теста — за 7–8.12, а паспорта строятся за KEEP_DAYS = 14 дней: с 21.12 тест краснел сам по себе. Даты сдвигать
# нельзя (по ним сверяются числа и сроки) — раздвигаем окно только здесь
memory.KEEP_DAYS = 36500
res = memory.run_once()
check(res.get('built', 0) >= 2, 'паспорта построены: %s' % res)
check(memory.run_once().get('built') == 0, 'второй проход ничего не перестраивает')
ps = {p['script_id']: p for p in memory.passports('mtest', 5, full=True)}
p7 = ps.get(P + 'news-20261207-1548-b81')
check(p7 and p7['status'] == 'aired' and p7['episode_id'] == P + 'news-20261207-1632-rq4d', 'один паспорт на сценарий — вышедшая запись, не заменённая')
st = {x['title']: x for x in p7['stories']}
sar = next(x for t, x in st.items() if 'Саров' in t)
check(sar['opening'] and sar['cover'] and sar['rank'] == 1, 'Саров 7.12: начало выпуска и 1-я строка обложки')
check(sar['sec'] == 138, 'секунды сюжета по главам: %s' % sar['sec'])
check('саров' in sar['keys'] and not {'wall', 'stree', 'journ', 'медуз'} & set(sar['keys']), 'ключи: есть «саров», нет названий изданий')
check('135' in sar['numbers'] and not any(n in sar['numbers'] for n in ('20', '21', '22', '23')), 'числа без меток вставок [20]: %s' % sar['numbers'][:8])
check(any(u.startswith('http') for u in sar['urls']), 'ссылки источников сюжета (для «тот же материал»)')
benz = next(x for t, x in st.items() if 'бензин' in t.lower())
check(benz.get('cover2'), 'лимиты на бензин 7.12 — 2-я строка обложки')
ex = next(x for t, x in st.items() if 'Обмен пленными' in t)
check(any('до конца недели' in pr for pr in ex['promises']), 'обещание «до конца недели» записано')
itog = [x for x in p7['stories'] if x['title'].lower().startswith('итог')]
check(all(x['rank'] == 0 for x in itog), 'итог выпуска — не сюжет (rank 0)')
# 25.12 (задача 86): сюжет не прочитан — в паспорте его нет, завтра он снова новый; начало выпуска — первый прочитанный
row = db.q1('SELECT id, direction_id, script, created_at FROM k_episodes WHERE id = %s', (P + 'news-20261207-1548-b81',))
rec = db.q1('SELECT id, meta FROM k_episodes WHERE id = %s', (P + 'news-20261207-1632-rq4d',))
whole = memory.build(row['script'], rec, row)['stories']
rec['meta']['stats'] = dict(rec['meta'].get('stats') or {}, skipped=[{'n': whole[0]['n'], 'title': whole[0]['title']}, {'n': whole[3]['n'], 'title': ''}, 'мусор', {'n': 'x'}])
part = memory.build(row['script'], rec, row)['stories']
check([x['n'] for x in part] == [x['n'] for i, x in enumerate(whole) if i not in (0, 3)] and part[0]['opening'] and part[0]['rank'] == 1, 'непрочитанных сюжетов в памяти выпусков нет: %s' % [x['n'] for x in part])
# отменили запись — паспорт «dead», в К3 не попадает
db.x("UPDATE k_episodes SET status = 'cancelled', updated_at = now() WHERE id = %s", (P + 'news-20261208-1532-r0uk',))
memory.run_once()
p8 = db.q1('SELECT status FROM studio_passports WHERE script_id = %s', (P + 'news-20261208-1425-nf0',))
check(p8 and p8['status'] == 'dead', 'отменённая запись → паспорт dead: %s' % p8)
# держать тему
h = memory.add_hold('mtest', 'Саров', 30, 'test')
check(h['days'] == 14 and memory.holds('mtest')[0]['words'] == 'Саров', 'держать тему: не больше 14 дней')
memory.del_hold(h['id'], 'test')
check(memory.holds('mtest') == [], 'отпустить тему')
try:
    memory.add_hold('mtest', ' ', 3)
    check(False, 'пустая тема — ошибка')
except ValueError:
    check(True, 'пустая тема — понятная ошибка')
# просмотры t.me/s
html = ('<div class="tgme_widget_message" data-post="rybar/1"><span class="tgme_widget_message_views">15.2K</span></div>'
        '<div class="tgme_widget_message" data-post="rybar/2"><div>нет счётчика</div></div>')
check(sources.tg_views(html) == {'rybar/1': 15200}, 'просмотры постов со страницы t.me/s')
# 01.01 (задача 101): К3 сравнивает с семью последними вышедшими выпусками — и после перерыва. Было «за 10 дней»: после паузы 29.12–01.01 осталось бы четыре
SQL = open(os.path.join(HERE, '..', '..', 'n8n', 'К3_Направления.sql'), encoding='utf-8').read()
db.x("INSERT INTO studio_directions (workspace_id, id, name, mode, fx_memory) VALUES ('main', 'mtest', 'Память', 'sources', 'TRUE') ON CONFLICT DO NOTHING")


def seen(ages):   # каких выпусков (сколько дней назад) видит сценарист
    db.x("DELETE FROM studio_passports WHERE direction_id = 'mtest'")
    for d in ages:
        db.x("INSERT INTO studio_passports (script_id, direction_id, status, aired_at, data) VALUES (%s, 'mtest', %s, now() - %s * interval '1 day', %s)",
             (f'{P}a{d}', 'dead' if d == 6 else 'aired', d, Jsonb({'n': d})))
    return [x['n'] for x in next(r for r in db.q(SQL) if r['id'] == 'mtest')['memory']]


check(seen([5, 6, 8, 9, 10.5, 11, 12, 15, 16]) == [5, 8, 9, 10.5, 11, 12, 15], 'после перерыва — семь последних вышедших, отменённые не в счёт: %s' % seen([5, 6, 8, 9, 10.5, 11, 12, 15, 16]))
check(seen([1, 2, 3, 4, 5, 7, 8, 9]) == [1, 2, 3, 4, 5, 7, 8], 'выпуски каждый день — те же семь, что и раньше')
check(seen([20, 22, 30]) == [20], 'старше трёх недель — уже не повтор')
db.x("DELETE FROM studio_directions WHERE id = 'mtest'")
db.x("DELETE FROM k_episodes WHERE id LIKE %s", (P + '%',))
db.x("DELETE FROM studio_passports WHERE script_id LIKE %s", (P + '%',))
print('\nОШИБОК: %d' % fails if fails else '\nВсё ОК')
os._exit(1 if fails else 0)
