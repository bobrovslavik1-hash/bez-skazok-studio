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

# ---------- свежие фото сюжета вместо второго показа того же (script.spares)
db.x('CREATE TABLE IF NOT EXISTS k_items (id bigserial PRIMARY KEY, direction_id text, source_id bigint, source_name text, source_type text, url text, title text, summary text, media_url text, published_at timestamptz)')
db.x("DELETE FROM k_items WHERE direction_id = 'news'")
prop = db.q1("INSERT INTO studio_sources (workspace_id, direction_id, type, url, name, role) VALUES (%s, 'news', 'telegram', 'https://t.me/zzz', 'Рупор', 'propaganda') RETURNING id", (ws,))['id']
U = 'https://cdn.example/'
for k, (name, media_url, src_id, hours) in enumerate([('Канал А', U + 'mist.jpg?t=1', None, 2), ('Рупор', U + 'z.jpg', prop, 2), ('Канал Б', U + 'v.mp4', None, 2), ('Канал В', U + 'text.jpg', None, 3),
                                                       ('Канал Г', U + 'same.jpg', None, 3), ('Канал Д', U + 'small.jpg', None, 4), ('Канал Е', U + 'dead.jpg', None, 4), ('Канал Ж', U + 'old.jpg', None, 60),
                                                       ('Сайт', U + 'used.jpg', None, 1), ('Канал И', U + 'later.jpg', None, -1),
                                                       ('Канал К', U + 'photos/2020_03/arch.jpg', None, 2), ('Канал Л', U + 'thumbs/630_360_x.jpg', None, 2), ('Погода', U + 'sun.jpg', None, 1)], 1):
    db.x("INSERT INTO k_items (direction_id, source_id, source_name, source_type, url, title, summary, media_url, published_at) VALUES ('news', %s, %s, 'telegram', %s, %s, 'долгий рассказ', %s, now() - make_interval(hours => %s))",
         (src_id, name, 'https://t.me/c/%d' % k, 'Завтра солнце' if name == 'Погода' else 'Міст розбитий, мост разбит %d' % k, media_url, hours))
SRC = {'S1-1': {'media_url': U + 'used.jpg?token=2', 'title': 'первый', 'source_name': 'Сайт', 'url': 'https://site.example/1', 'date': '2026-12-22T09:01'},
       'S1-2': {'media_url': U + 'own.jpg', 'title': 'второй снимок того же', 'source_name': 'Агентство', 'url': 'https://ag.example/2', 'date': '2026-12-22T09:05'},
       'S2-1': {'media_url': '', 'title': 'без фото', 'source_name': 'Сайт'}, 'S3-1': {'media_url': U + 'own3.jpg', 'title': 'сюжет не вошёл', 'source_name': 'Сайт'}}
SCR = {'segments': [{'heading': 'Открытие', 'text': 'Второй сюжет отбора идёт первым [2]. Мнение.'}, {'heading': 'Мосты', 'text': 'Мост разбит [1]. Долгий разбор.'}], 'sources': SRC,
       'inserts': [{'marker': '1', 'kind': 'source_media', 'source': 'S1-1', 'media_url': U + 'used.jpg?token=1'}, {'marker': '2', 'kind': 'screenshot', 'source': 'S2-1'}]}
db.x("INSERT INTO k_episodes (id, direction_id, status, script) VALUES ('sp', 'news', 'inserts_ready', %s)", (Jsonb(SCR),))
FILES['/m/sp_1.jpg'] = SIG['a']
db.x("INSERT INTO k_inserts VALUES ('sp', '1', 'source_media', '{}', '/m/sp_1.jpg', 'ok', '')")
SIGS = {'own.jpg': '1234123412341234', 'mist.jpg?t=1': '5678567856785678', 'text.jpg': '9abc9abc9abc9abc', 'same.jpg': SIG['a'], 'small.jpg': 'def0def0def0def0'}
got_list, looked, small = [], [], set()


def worker2(path, body, timeout=0):
    if path == '/media':
        f = body['url'].split('/')[-1]
        if f not in SIGS:
            raise RuntimeError('не скачалось')
        FILES['/m/' + body['name'] + '.jpg'] = SIGS[f]
        if f == 'small.jpg':
            small.add('/m/' + body['name'] + '.jpg')
        return {'path': '/m/' + body['name'] + '.jpg'}
    r = worker(path, body)
    for x, i in zip(r.get('photos') or [], body.get('items') or []):
        if i['path'] in small:
            x.update(w=400, h=300)
    return r


def ask2(purpose, eid, model, system, content, effort=''):
    if purpose == 'media_spare':
        got_list.append(content[0]['text'])
        ids = [ln.split(' | ')[0] for ln in content[0]['text'].split('ЗАПИСИ С ФОТО')[1].strip().split('\n')]
        return {'stories': [{'n': 2, 'ids': ids + ['p99']}, {'n': 7, 'ids': ids[:1]}, 'мусор']}
    looked.append([c['text'] for c in content if c['type'] == 'text'])
    return {'cards': [{'id': t.split('.')[0].split(' ')[1], 'what': 'мост', 'people': ['Юхим Гучний'] if 'Канал А' in t else [], 'kind': 'photo', 'graphic': False, 'fit': 'Канал В' not in t} for t in looked[-1]]}


media._worker = worker2
db.set_setting('media:cfg', {'spare_try': 9}, ws)
r = media.spares('sp', ask2, ws)
sp = db.q1("SELECT script->'spares' AS s FROM k_episodes WHERE id = 'sp'")['s']
check(sorted(x.split(' | ')[1] for x in got_list[0].split('ЗАПИСИ С ФОТО')[1].strip().split('\n')) == ['Канал А', 'Канал В', 'Канал Г', 'Канал Д', 'Канал Е'],
      'в подбор идут свежие записи с фото: без пропаганды, видео, старых, вышедших позже, миниатюр, архивных, не про сюжеты выпуска и уже стоящих', got_list[0][-300:])
check([(x['seg'], x['badge']) for x in sp] == [(1, 'Источник: Агентство'), (1, 'Ефим Громкий — пропагандист, санкции ЕС · Источник: Канал А')] and r['kept'] == 2,
      'к сюжету: снимок из его же источника и из ленты; текст картинкой, повтор, мелкое и нескачанное — нет; у пропагандиста метка', (sp, r))
check(len(looked) == 1 and len(looked[0]) == 3 and all(x['media_id'] and x['path'].startswith('/m/spare_z2_') for x in sp), 'Claude смотрит только новые снимки, паспорта записаны', looked)
n = media.spares('new', lambda *a, **k: {'stories': []}, ws)
check(n == {'tried': 0, 'kept': 0}, 'ничего нового — всё как раньше', n)


def boom(*a, **k):
    raise RuntimeError('Claude не ответил')


db.x("UPDATE k_episodes SET meta = '{}', script = script - 'spares' WHERE id = 'sp'")
check(media.prep('sp', boom, {}, ws) in ('done', 'error') and not (db.q1("SELECT script->'spares' AS s FROM k_episodes WHERE id = 'sp'")['s']), 'сбой подбора — выпуск идёт без свежих фото')
db.close()
print('ИТОГ:', 'всё хорошо' if not fails else f'ошибок {fails}')
sys.exit(1 if fails else 0)
