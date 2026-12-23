"""Медиатека: паспорта фото, повторы, люди (23.12, задача 77; studio/app/media.py, people.py) — на Postgres; Claude и сервер монтажа — подставные, люди выдуманы.
Проверяем: новое фото — паспорт от Claude; знакомый снимок — паспорт готовый, Claude не зовём; стоял в вышедшем выпуске — вместо него скрин статьи, а в невышедшем —
нет; скрин не получился — фото остаётся; метка пропагандиста — в подписи и только с официальной ссылкой; живое видео не трогаем; второй проход ничего не меняет.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/media_check.py"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from psycopg.types.json import Jsonb  # noqa: E402
from app import media, people  # noqa: E402

fails, ws = 0, config.WORKSPACE


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)) if extra and not cond else ''))
    fails += 0 if cond else 1


for t in ('k_inserts', 'k_episodes'):
    db.x(f'DROP TABLE IF EXISTS {t} CASCADE')
db.x("CREATE TABLE k_episodes (id text PRIMARY KEY, direction_id text, status text, script jsonb, meta jsonb DEFAULT '{}'::jsonb, created_at timestamptz DEFAULT now(), updated_at timestamptz DEFAULT now())")
db.x('CREATE TABLE k_inserts (episode_id text, marker text, kind text, spec jsonb, path text, status text, note text, PRIMARY KEY (episode_id, marker))')
for t in ('studio_media', 'studio_people'):
    db.x(f'DELETE FROM {t} WHERE workspace_id = %s', (ws,))
db.set_setting('people:seed', '', ws)

# ---------- реестр: метки только с официальной ссылкой
n = people.seed(ws)
seeds = db.q("SELECT name, label, label_src FROM studio_people WHERE workspace_id = %s", (ws,))
check(n >= 20 and all(s['label_src'].startswith('https://') for s in seeds if s['label']), 'начальный список: у каждой метки ссылка на документ', n)
check(people.seed(ws) == 0, 'второй раз список не заливается')
people.upsert({'name': 'Ефим Громкий', 'uk': 'Юхим Гучний', 'role': 'ведущий ТВ', 'label': 'propaganda', 'label_text': 'пропагандист, санкции ЕС', 'label_src': 'https://eur-lex.europa.eu/x'})

# ---------- выпуски: вчерашний вышел, позавчерашний — только сценарий
SIG = {'a': '00000000000000ff', 'a2': '00000000000000fe', 'b': 'ffff000000000000', 'c': '0f0f0f0f0f0f0f0f', 'd': 'f0f0f0f0f0f0f0f0'}
FILES, ASKED, SHOTS = {}, [], []


def ep(eid, status, days, rows):
    ins = [{'marker': m, 'kind': 'source_media', 'anchor': f'фраза {m}', 'source_title': f'заголовок {m}', 'source_url': f'https://site.example/{eid}/{m}', 'source_name': 'Сайт'} for m, _ in rows]
    db.x("INSERT INTO k_episodes (id, direction_id, status, script, created_at) VALUES (%s, 'news', %s, %s, now() - make_interval(days => %s))",
         (eid, status, Jsonb({'segments': [{'text': 'Текст выпуска. ' * 20}], 'inserts': ins}), days))
    for m, s in rows:
        p = f'/m/{eid}_{m}.jpg'
        FILES[p] = SIG[s]
        db.x("INSERT INTO k_inserts VALUES (%s, %s, 'source_media', %s, %s, 'ok', '')", (eid, m, Jsonb({'url': f'https://site.example/{eid}/{m}', 'source': 'Сайт', 'badge': 'Источник: Сайт'}), p))


def worker(path, body, timeout=0):
    if path == '/live/photos':
        return {'photos': [{'id': i['id'], 'sig': FILES[i['path']], 'w': 1600, 'h': 900, 'b64': 'QUJD'} for i in body['items'] if i['path'] in FILES]}
    if path == '/live/keep':
        return {'files': [{'id': i['id'], 'file': '/m/_library/' + i['name'] + '.jpg'} for i in body['items']]}
    SHOTS.append(body)
    if 'нет' in body['url'] or body['url'].endswith('/3'):
        raise RuntimeError('страница не открылась')
    return {'path': f"/m/{body['name']}.png", 'credit': 'Скриншот: site.example', 'captured_at': '2026-12-23T10:00:00Z'}


def ask(purpose, eid, model, system, content, effort=''):
    ASKED.append((purpose, eid))
    if purpose == 'media_people':
        return {'people': [{'name': 'Анна Новая', 'role': 'мэр', 'country': 'ua'}]}
    ids = [c['text'].split('.')[0].split(' ')[1] for c in content if c['type'] == 'text']
    return {'cards': [{'id': i, 'what': f'кадр {i}', 'place': '', 'people': ['Юхим Гучний'] if i == '2' else [], 'kind': 'photo', 'graphic': False} for i in ids]}


media._worker = worker
ep('old', 'used', 1, [('1', 'a')])
ep('draft', 'cancelled', 2, [('1', 'c')])
for e in ('old', 'draft'):
    check(media.prep(e, ask, {}, ws) == 'done', f'паспорта выпуска {e}')
ASKED.clear()
ep('new', 'inserts_ready', 0, [('1', 'a2'), ('2', 'b'), ('3', 'a'), ('4', 'c'), ('5', 'd')])
db.x("UPDATE k_inserts SET spec = spec || '{\"live\": {\"ms\": 9000}}' WHERE episode_id = 'new' AND marker = '5'")
check(media.prep('new', ask, {}, ws) == 'done', 'новый выпуск — паспорта готовы')
R = {r['marker']: r for r in db.q("SELECT * FROM k_inserts WHERE episode_id = 'new'")}
m = db.q1("SELECT meta->'media' AS m FROM k_episodes WHERE id = 'new'")['m']
check(m['seen'] == 4 and m['new'] == 1 and [a for a in ASKED if a[0] == 'media_photo'] == [('media_photo', 'new')], 'Claude смотрит только новый снимок, живое видео не трогаем', m)
check(R['1']['kind'] == 'screenshot' and R['1']['path'].endswith('_new.png') and R['1']['spec']['swap_was']['path'] == '/m/new_1.jpg', 'снимок уже стоял вчера — вместо него скрин статьи, прежний путь сохранён', R['1'])
check(R['3']['kind'] == 'source_media' and R['3']['path'] == '/m/new_3.jpg' and R['3']['spec'].get('repeat'), 'скрин не вышел — фото остаётся', R['3'])
check(R['4']['kind'] == 'source_media' and not R['4']['spec'].get('repeat'), 'снимок из невышедшего сценария — не повтор', R['4'])
check(R['2']['spec']['badge'] == 'Ефим Громкий — пропагандист, санкции ЕС · Источник: Сайт', 'метка человека — в подписи', R['2']['spec'])
check(R['5']['spec'].get('media_id') is None and R['5']['spec']['badge'] == 'Источник: Сайт', 'живое видео как было')
x = db.q1("SELECT used, file, what FROM studio_media WHERE workspace_id = %s AND key = %s", (ws, 'ph:' + SIG['a']))
check({u['ep'] for u in x['used']} == {'old', 'new'} and x['file'] == '/m/_library/ph_' + SIG['a'] + '.jpg' and x['what'] == 'кадр 1', 'паспорт один на снимок: где стоял, файл, что на нём', x)
check(people.find('Анна Новая') and people.find('Анна Новая')['country'] == 'UA' and not people.find('Анна Новая')['label'], 'человек из текста — в реестре, без метки')
ASKED.clear()
before = json.dumps(db.q("SELECT * FROM k_inserts WHERE episode_id = 'new' ORDER BY marker"), default=str)
media.photo_pass('new', ask, ws)
check(not ASKED and json.dumps(db.q("SELECT * FROM k_inserts WHERE episode_id = 'new' ORDER BY marker"), default=str) == before, 'второй проход ничего не меняет', ASKED)
db.close()
print('ИТОГ:', 'всё хорошо' if not fails else f'ошибок {fails}')
sys.exit(1 if fails else 0)
