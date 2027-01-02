"""25.12 (задача 85) меню и суфлёр: каждый день два текста — длинный и короткий; короткие на проверке считаются у «Коротких новостей», длинные — у «Длинных».
Запуск: python3 ci/run_tests.py studio --only menu_check"""
import datetime as dt
import os
import pathlib
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from psycopg.types.json import Jsonb  # noqa: E402
from app import content, prompter, services, shorts  # noqa: E402

fails = 0


def check(cond, msg, got=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg, '' if cond else got)
    fails += 0 if cond else 1


db.x((pathlib.Path(HERE).parents[1] / 'worker' / 'schema.sql').read_text('utf-8'))
db.init()
content.ensure_columns()
shorts.ensure()
db.x('DELETE FROM k_episodes')
db.x("DELETE FROM studio_settings WHERE key LIKE 'nav_seen:%%'")
db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES ('main', 'news', 'Без сказок — новости') ON CONFLICT DO NOTHING")
now = dt.datetime.now(dt.timezone.utc)


def ep(eid, did, mode, status, h=1, text=True):
    db.x('INSERT INTO k_episodes (id, direction_id, mode, status, script, minutes, created_at, updated_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)',
         (eid, did, mode, status, Jsonb({'title': 'Выпуск ' + eid, 'segments': [{'text': 'Первое слово и второе. [1]'}] if text else []}), 3 if did == 'short_day' else 30,
          now - dt.timedelta(hours=h), now - dt.timedelta(hours=h)))


ep('long-s', 'news', 'sources', 'inserts_ready', 1)
ep('short-s', 'short_day', 'sources', 'script_ready', 1)
ep('long-r', 'news', 'rec', 'preview_ready', 2)
ep('short-r', 'short_day', 'vrec', 'preview_ready', 2)
ep('empty', 'short_day', 'sources', 'script_ready', 3, text=False)

L = prompter.listing()['scripts']
by = {s['id']: s for s in L}
check(set(by) == {'long-s', 'short-s'}, 'в суфлёре — сценарии обоих, без записей и пустых', list(by))
check(by['short-s']['format'] == 'vertical' and by['long-s']['format'] == 'horizontal' and by['long-s']['direction'] == 'news', 'у каждого — длинный он или короткий', by)

n = services.nav_new('alex')
check(n['review_new'] == 1 and n['review_short_new'] == 1 and n['script_new'] == 3, 'новое в меню: длинный на проверке — у длинных, короткий — у коротких, сценарии — у суфлёра', n)
n = services.nav_seen('alex', 'review')
check(n['review_new'] == 0 and n['review_short_new'] == 1, 'открыл «Длинные» — цифра у «Коротких» осталась', n)
n = services.nav_seen('alex', 'review_short', 'short-r')
check(n['review_short_new'] == 0 and n['script_new'] == 3, 'открыл короткий — погасла только его', n)
try:
    services.nav_seen('alex', 'чужое')
    check(False, 'неизвестный раздел — ошибка')
except ValueError:
    check(True, 'неизвестный раздел — ошибка словами')
d = {x['id']: x for x in services.episode_directions()}
check(d['news']['format'] == 'horizontal' and d['short_day']['format'] == 'vertical', 'у направлений — формат: «Длинные новости» показывают только горизонтальные', d)
o = {e['id']: e for e in shorts.overview()['episodes']}
check(o['short-s']['rehearsal'] is False and o['short-r']['views'] is None and 'pct' in o['short-r'], '«Короткие новости»: сегодняшний сценарий есть, чисел ещё нет — пусто, не ноль', o)
app_js = (pathlib.Path(HERE).parent / 'web' / 'app.js').read_text('utf-8')
check("const MAIN = ['#/', '#/episodes', '#/prompter', '#/shorts', '#/avto', '#/stats', '#/month', '#/hub'];" in app_js and "['#/episodes', 'Длинные новости'" in app_js, 'меню: Пульт, Длинные, Суфлёр, Короткие, Автоматизация, Статистика, Месяц, Настройки')
db.x('DELETE FROM k_episodes')
print('ИТОГ:', 'ошибок %d' % fails if fails else 'всё ок')
sys.exit(1 if fails else 0)
