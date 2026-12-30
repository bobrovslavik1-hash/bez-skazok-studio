"""Фото обложки — из своей новости (29.12, задача 100; studio/app/coverphoto.py) — на Postgres и настоящем сценарии 8.12; Claude, лента и сервер монтажа подставные.
Проверяем: сюжет строки — номер от Claude, а у правки человека — по словам; к строке идут снимки только её сюжета; снимков мало или они не подошли — другие фото той
же новости, лента и Викисклад; архив помечен; Claude видит кадры и строку; два вида обложки с двумя снимками и три с одним; «Другие фото» — из того же сюжета;
второй раз не ищем и не платим; Claude не ответил — снимки сюжета без просмотра; ничего нет — обложка как раньше; выключено — просьба и обложка прежние.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/cover_story_check.py"""
import copy, gzip, json, os, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
os.environ.setdefault('MEDIA_DIR', tempfile.mkdtemp())
from app import config, db  # noqa: E402

config.MEDIA_DIR = os.environ['MEDIA_DIR']
config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from psycopg.types.json import Jsonb  # noqa: E402
from app import cover, coverphoto as C, media, pubtexts  # noqa: E402

fails, ws = 0, config.WORKSPACE


def check(cond, msg, extra=None):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + ('  ' + str(extra)[:900] if extra is not None and not cond else ''))
    fails += 0 if cond else 1


# ---------- включено у новостей один раз; человек выключил — само не вернётся ----------
F = lambda: db.q1("SELECT fx_cover_story AS a, fx_open_event AS b, fx_short_main AS c FROM studio_directions WHERE id = 'news'")  # noqa: E731
if not F():
    db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES ('main', 'news', 'Без сказок — новости')")
db.x("DELETE FROM studio_settings WHERE key IN ('mig:news_cover_story_2912', 'mig:news_open_event_2912', 'mig:news_short_main_2912')")
db.init()
check(F() == {'a': 'TRUE', 'b': 'TRUE', 'c': 'TRUE'}, 'три переключателя 29.12 включены у новостей', F())
db.x("UPDATE studio_directions SET fx_cover_story = 'FALSE', fx_open_event = 'FALSE', fx_short_main = 'FALSE' WHERE id = 'news'")
db.init()
check(F() == {'a': 'FALSE', 'b': 'FALSE', 'c': 'FALSE'}, 'выключил человек — после перезапуска остаются выключены', F())

# ---------- выпуск 8.12: сценарий, вставки, лента ----------
SC = json.loads(gzip.open(os.path.join(HERE, 'fixtures', 'memory_scripts_0708.json.gz')).read())['scripts'][1]['script']
P, DID = 'cstory-', 'cstory'
for t, k in (('k_episodes', 'id'), ('k_inserts', 'episode_id')):
    db.x(f'DELETE FROM {t} WHERE {k} LIKE %s', (P + '%',))
db.x('DELETE FROM studio_directions WHERE id = %s', (DID,))
db.x("INSERT INTO studio_directions (workspace_id, id, name, mode, accent_color, fx_cover, fx_cover_pick, fx_cover_rotation, fx_cover_v2, fx_cover_mix, fx_cover_story, host_on_camera) "
     "VALUES ('main', %s, 'Без сказок — новости', 'sources', '#E53935', 'TRUE', 'TRUE', 'TRUE', 'TRUE', 'TRUE', 'TRUE', 'TRUE')", (DID,))
root = os.path.join(config.MEDIA_DIR, P + 's1')
os.makedirs(root, exist_ok=True)


def file(name):
    f = os.path.join(root, name)
    open(f, 'wb').write(b'x')
    return f


SEG = {str(m): n for n, g in enumerate(SC['segments'], 1) for m in __import__('re').findall(r'\[(\d+)\]', g['text'])}
for it in SC['inserts']:
    m, k = str(it.get('marker')), it.get('kind')
    if k in ('source_media', 'screenshot', 'map', 'wikimedia'):
        f = file(f"ins_{m}.{'mp4' if k == 'map' or m == '11' else 'jpg'}")      # 11-я — видео источника о Виннице
        db.x("INSERT INTO k_inserts (episode_id, marker, kind, spec, path, status) VALUES (%s, %s, %s, %s, %s, 'ok')", (P + 's1', m, k, Jsonb(it), f))
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, script, created_at) VALUES (%s, %s, 'sources', 'used', %s, now() - interval '3 hours')", (P + 's1', DID, Jsonb(SC)))
CV = {'lines': ['Удар по Виннице', 'КНДР: ещё 50 тысяч'], 'photos': ['10', '25'], 'stories': [2, 5], 'variants': [
    {'template': 'two_photos', 'marker': '', 'lines': ['Удар по Виннице', 'КНДР: ещё 50 тысяч'], 'photos': ['10', '25']},
    {'template': 'main', 'marker': '', 'lines': ['Винница: новый удар', '50 тысяч из КНДР'], 'photos': ['10']},
    {'template': 'number', 'marker': '19', 'lines': ['1200', 'объектов под ударом'], 'photos': []}]}


def episode(eid, cv=CV, script=None):
    db.x('DELETE FROM k_episodes WHERE id = %s', (P + eid,))
    db.x("INSERT INTO k_episodes (id, direction_id, mode, status, script, meta, created_at) VALUES (%s, %s, 'rec', 'preview_ready', %s, %s, now() - interval '1 hour')",
         (P + eid, DID, Jsonb(script) if script else None, Jsonb({'script_id': P + 's1', 'final_url': 'https://x/final.mp4', 'pub': {'youtube': {'title': 'т'}, 'cover': cv}})))
    return P + eid


segs = SC['segments']
check(C.story_of('Удар по Виннице', segs) == 2 and C.story_of('Взрыв в Сарове', segs) == 4 and C.story_of('КНДР: ещё 50 тысяч', segs) == 5 and C.story_of('Котики и мемы', segs) is None,
      'сюжет строки по словам: Винница — 2-й, Саров — 4-й, КНДР — 5-й, о чём-то другом — не угадываем', [C.story_of(x, segs) for x in ('Удар по Виннице', 'Взрыв в Сарове', 'КНДР: ещё 50 тысяч')])
check(C.line_story('удар по виннице.', 0, CV, segs) == 2 and C.line_story('Взрыв в Сарове', 0, CV, segs) == 4 and C.line_story('Совсем новое', 1, CV, segs) == 5,
      'строка Claude — его номер; поправил человек — по словам; слов нет — сюжет, что стоял на этом месте')
check(C.line_story('Удар по Виннице', 0, dict(CV, stories=[99, 'x']), segs) == 2, 'номер, которого нет, — не верим')

# ---------- подставные сервер монтажа, лента и Claude ----------
SIG, CALLS, ASK = {}, [], []


def sig(path):
    return SIG.setdefault(path, '%016x' % (0x9E3779B97F4A7C15 * (len(SIG) + 1) % 2 ** 64))


def work(path, body, timeout=0):
    CALLS.append((path, body))
    if path in ('/media', '/download'):
        if 'dead' in body['url']:
            raise RuntimeError('не скачалось')
        return {'path': file(body['name'] + '.jpg')}
    if path == '/insert_frames':
        return {'frames': [{'marker': body['items'][0]['marker'], 'video': True, 't': t, 'b64': 'QUJD'} for t in (1.5, 6.0)]}
    if path == '/save':
        return {'path': file(body['name'] + '.jpg')}
    if path == '/live/photos':
        return {'photos': [{'id': i['id'], 'sig': sig(i['path']), 'w': 500 if 'small' in i['path'] else 1600, 'h': 400 if 'small' in i['path'] else 900, 'b64': 'QUJD'} for i in body['items']]}
    raise AssertionError(path)


WANT = {}


def ask(purpose, eid, model, system, content, effort=''):
    ASK.append((purpose, model, system, content))
    if WANT.get('fail') == purpose:
        raise RuntimeError('Claude не ответил')
    return WANT[purpose](content) if callable(WANT[purpose]) else WANT[purpose]


real_ask, C._ask, media._worker = C._ask, ask, work      # их зовёт и сама обложка (cover.render → prepare)


def texts(content):
    return [c['text'] for c in content if c['type'] == 'text']


db.x('DELETE FROM k_items WHERE direction_id = %s', (DID,))
U = 'https://cdn.example/'
for k, (t, url) in enumerate([('Винница: спасатели на месте удара, Вінниця', U + 'vin.jpg'), ('Винница, дом после атаки', U + 'dead.jpg'), ('Погода на завтра', U + 'sun.jpg'),
                              ('Военные КНДР в России, 50 тысяч', U + 'kndr.jpg')], 1):
    db.x("INSERT INTO k_items (direction_id, source_name, source_type, url, title, summary, media_url, published_at) VALUES (%s, %s, 'telegram', %s, %s, 'подробности атаки', %s, now() - interval '40 minutes')",
         (DID, f'Канал {k}', f'https://t.me/c/{k}', t, url))
real_commons, C.commons = C.commons, lambda q, k: [{'media': U + f'arch{i}.jpg', 'url': 'https://commons.wikimedia.org/x', 'name': 'Викисклад', 'arch': True, 'text': str(q), 'credit': f'Фото на обложке: Автор {i} / Wikimedia Commons, CC BY-SA 4.0 — https://commons.wikimedia.org/x'} for i in (1, 2)] if q else []

# ---------- 1. снимки есть: смотрит только свои ----------
e = episode('a')
R = lambda x: cover._ep(x)  # noqa: E731
C.CFG['enough'] = 1
WANT = {'cover_look': {'lines': [{'n': 2, 'photos': [{'id': 'v11k2', 'what': 'пожар в Виннице'}, {'id': 'v10'}, {'id': 'v25', 'what': 'чужой'}]}, {'n': 5, 'photos': [{'id': 'v28', 'what': 'солдаты КНДР'}, 'v25']},
                                {'n': 9, 'photos': [{'id': 'v45'}]}]}}
got = C.prepare(e, ws, ask, work)
T = texts(ASK[0][3])
shown = {t.split(' ')[1]: int(t.split('к строке ')[1].split(' ')[0]) for t in T if t.startswith('Снимок')}
check([a[0] for a in ASK] == ['cover_look'] and ASK[0][1] == 'claude-sonnet-5-6', 'снимков в сюжетах хватает — лента и архив не нужны, один взгляд Claude', [a[0] for a in ASK])
check(shown and all(SEG[k[1:].split('k')[0]] == n for k, n in shown.items()) and {'v10', 'v11k1', 'v11k2', 'v14'} <= set(shown), 'к строке показаны только снимки её сюжета, у видео — два кадра', shown)
check(any(t.startswith('СТРОКА 2: «Удар по Виннице»') for t in T) and any(t.startswith('СТРОКА 5: «КНДР: ещё 50 тысяч»') for t in T) and sum(c['type'] == 'image' for c in ASK[0][3]) == len(shown), 'Claude видит строку, новость и сами кадры')
check([p['id'] for p in got['2']['photos']] == ['v11k2', 'v10'] and [p['id'] for p in got['5']['photos']] == ['v28', 'v25'] and '9' not in got, 'чужой снимок и чужая строка в ответе не проходят', got)
C.prepare(e, ws, ask, work)
check(len(ASK) == 1, 'второй раз за те же сюжеты не платим')

# ---------- 2. в шаблонах ----------
SENT = []


def srv(body):
    SENT.append(copy.deepcopy(body))
    ps = body.get('slots') and [x[0] for x in body['slots'] if x] or body.get('photos') or []
    return 200, {'path': '/x/out/cover.jpg', 'template': body['template'], 'used': ps, 'hashes': [], 'faces': [.02] * len(ps), 'bytes': 9, 'small': 'AAAA'}


cover._post_worker = srv
cover.worker_templates = lambda name='cover_templates': True
N = lambda p: os.path.basename(p).split('.')[0]  # noqa: E731
r, d = R(e), cover._dir(R(e), ws)
ch = cover.choose(r, d)
by = {c['template']: c for c in ch['order']}
check(set(by) == {'two_photos', 'wide', 'circle', 'half', 'main', 'number'}, 'все шесть видов на месте', sorted(by))
check([[N(p) for p in x] for x in by['two_photos']['pair']] == [['cov2_v11_k2', 'ins_10'], ['ins_28', 'ins_25']], '«два фото»: слева — к первой строке, справа — ко второй', by['two_photos']['pair'])
check([[N(p) for p in x] for x in by['circle']['slots']] == [['cov2_v11_k2', 'ins_10'], ['ins_28', 'ins_25']], '«событие и круг»: событие первой строки, человек второй')
check(all([N(p) for p in by[t]['slots'][0]] == ['cov2_v11_k2', 'ins_10'] for t in ('wide', 'half', 'main')), 'виды с одним снимком — к первой строке, и у «Главного» с другими словами тоже', {t: by[t]['slots'] for t in ('wide', 'half', 'main')})
check({SEG[N(p).split('_')[1]] for p in by['number']['slots'][0]} == {3}, '«цифра» — снимки сюжета этой цифры', by['number']['slots'])
SENT.clear()
cv = cover.render(e, ws, 'test', 0, False, next(i for i, c in enumerate(ch['order']) if c['template'] == 'two_photos'))
b = SENT[-1]
check(b['template'] == 'two_photos' and [N(x) for x in b['photos']] == ['cov2_v11_k2', 'ins_28'] and [N(x[0]) for x in b['slots']] == ['cov2_v11_k2', 'ins_28'] and 'pool' not in b and b['seen'] is True,
      'серверу уходят снимки по местам, без общего списка на замену', b)
check(cv['stories'] == [2, 5] and [(x['story'], x['id'], x['what']) for x in cv['shots']] == [(2, 'v11k2', 'пожар в Виннице'), (5, 'v28', 'солдаты КНДР')], 'у обложки записано, о каких сюжетах строки и что на снимках', cv)
cover.render(e, ws, 'test', 1)
check([N(x) for x in SENT[-1]['photos']] == ['ins_10', 'ins_25'], '«Другие фото» — следующие из тех же сюжетов', SENT[-1]['photos'])
cover.worker_templates = lambda name='cover_templates': name != 'cover_story'
cover.render(e, ws, 'test', 0)
check('slots' not in SENT[-1] and [N(x) for x in SENT[-1]['photos']] == ['cov2_v11_k2', 'ins_28'] and 'pool' not in SENT[-1], 'сервер монтажа ещё старый — те же снимки прежним способом')
cover.worker_templates = lambda name='cover_templates': True

# ---------- 3. человек поправил строки ----------
ASK.clear()
WANT = {'cover_look': {'lines': [{'n': 4, 'photos': [{'id': 'v22', 'what': 'Саров'}]}]}}
db.x("UPDATE k_episodes SET meta = jsonb_set(meta, '{pub,cover,edits}', %s) WHERE id = %s", (Jsonb({'two_photos': ['Взрыв в Сарове', 'Винница снова под ударом']}), e))
got = C.prepare(e, ws, ask, work)
check(len(ASK) == 1 and set(got) == {'2', '4', '5'}, 'новая строка — ищем только для её сюжета, Винница уже есть', sorted(got))
by = {c['template']: c for c in cover.choose(R(e), d)['order']}
check([[N(p) for p in x] for x in by['two_photos']['pair']] == [['ins_22'], ['cov2_v11_k2', 'ins_10']] and [N(p) for p in by['wide']['slots'][0]] == ['ins_22'], 'снимки переехали вслед за строками', by['two_photos']['pair'])

# ---------- 4. снимков мало: источники, лента, архив ----------
ASK.clear(), CALLS.clear()
C.CFG['enough'] = 3
WANT = {'cover_find': lambda c: {'lines': [{'n': 2, 'ids': [k for k, t in ((ln.split(' | ')[0], ln) for ln in texts(c)[0].split('\n') if ' | ' in ln) if 'Винница' in t], 'archive': 'Vinnytsia fire'},
                                           {'n': 5, 'ids': ['p99'], 'archive': 'Korean soldiers'}]},
        'cover_look': lambda c: {'lines': [{'n': 2, 'photos': [{'id': next(t.split(' ')[1] for t in texts(c) if t.startswith('Снимок p')), 'what': 'спасатели'}]}, {'n': 5, 'photos': [{'id': 'w5-1', 'what': 'военные'}]}]}}
db.x("DELETE FROM k_inserts WHERE episode_id = %s AND marker IN ('10', '11', '28', '30')", (P + 's1',))
e2 = episode('b')
got = C.prepare(e2, ws, ask, work)
rows = texts(ASK[0][3])[0]
check([a[0] for a in ASK] == ['cover_find', 'cover_look'] and ASK[0][1] == 'claude-haiku-5-5' and 'Винница: спасатели' in rows and 'Погода' not in rows, 'снимков мало — ищем в ленте только похожие записи', [a[0] for a in ASK])
look_t = [t for t in texts(ASK[1][3]) if t.startswith('Снимок')]
names = [b['name'] for p, b in CALLS if p in ('/media', '/download')]
check(all(x.startswith(('cov2_', 'cov5_')) for x in names) and len(set(names)) == len(names), 'имя файла — с номером сюжета: снимки двух строк друг друга не затирают', names)
check(any('к строке 2 — фото' in t and 'спасатели на месте' in t for t in look_t) and any('к строке 5 — АРХИВ, Викисклад' in t for t in look_t) and not any('dead' in t for t in look_t),
      'лента — с подписью, архив — с пометкой, не скачалось — пропустили', look_t)
db.x("UPDATE k_inserts SET status = 'fail' WHERE episode_id = %s", (P + 's1',))
kinds = {c['template'] for c in cover.choose(R(e2), d)['order']}
db.x("UPDATE k_inserts SET status = 'ok' WHERE episode_id = %s", (P + 's1',))
check({'two_photos', 'wide', 'circle', 'half', 'main'} <= kinds, 'снимков в выпуске нет, нашлись только в ленте и архиве — виды обложки все на месте', kinds)
check(got['2']['photos'][0]['id'].startswith('p') and got['2']['photos'][0]['name'] == 'Канал 1' and got['5']['photos'][0]['arch'] is True, 'у снимка записано, откуда он', got)
check({b.get('episode_id') for p, b in CALLS if p in ('/media', '/download')} == {P + 's1'} and {p for p, b in CALLS if 'arch' in b.get('url', '')} == {'/download'}, 'файлы — в папку сценария: её уберёт обычная уборка')

SENT.clear()
k2 = [c['template'] for c in cover.choose(R(e2), d)['order']].index('two_photos')
for _ in range(2):
    cover.render(e2, ws, 'test', 0, False, k2)
cr = R(e2)['meta'].get('credits')
check(cr == ['Фото на обложке: Автор 1 / Wikimedia Commons, CC BY-SA 4.0 — https://commons.wikimedia.org/x'], 'автор архивного снимка — в описание выпуска, один раз', cr)

# ---------- 5. в сюжете снимки есть, но все не годятся ----------
ASK.clear()
C.CFG['enough'] = 1
turn = []
WANT['cover_look'] = lambda c: (turn.append(1), {'lines': [{'n': 2, 'photos': [], 'why': 'картинка с текстом'}, {'n': 5, 'photos': [{'id': 'v25', 'what': 'КНДР'}]}]} if len(turn) == 1
                                else {'lines': [{'n': 2, 'photos': [{'id': 'w2-1', 'what': 'Винница'}]}]})[1]
got = C.prepare(episode('c'), ws, ask, work)
check([a[0] for a in ASK] == ['cover_look', 'cover_find', 'cover_look'] and [p['id'] for p in got['2']['photos']] == ['w2-1'] and [p['id'] for p in got['5']['photos']] == ['v25'], 'не подошёл ни один — второй заход, только за этой новостью', got)
check(all('СТРОКА 5' not in t for t in texts(ASK[2][3])), 'о второй строке второй раз не спрашиваем')
WANT['cover_look'] = {'lines': [{'n': 2, 'photos': [], 'why': 'картинки с текстом'}, {'n': 5, 'photos': [{'id': 'v25', 'what': 'КНДР'}]}]}
e3 = episode('c1')
C.prepare(e3, ws, ask, work)
by = {c['template']: c for c in cover.choose(R(e3), d)['order']}
check([[N(p) for p in x] for x in by['two_photos']['pair']] == [['ins_25']] and not by['two_photos']['blind'] and 'circle' not in by and [N(p) for p in by['wide']['slots'][0]] == ['ins_25'],
      'Claude смотрел и ничего не взял — забракованное не ставим: одно фото, к другой строке', by.get('two_photos'))

ASK.clear(), turn.clear()
C.CFG['budget_s'] = -1
got = C.prepare(episode('c2'), ws, ask, work)
check([a[0] for a in ASK] == ['cover_look'] and got['2']['photos'] == [] and got['5']['photos'], 'время вышло — чужие сайты не ждём, выбираем из того, что стоит в сюжете', [a[0] for a in ASK])
C.CFG['budget_s'] = 150

# ---------- 6. запасные ходы ----------
ASK.clear()
WANT['fail'] = 'cover_look'
e4 = episode('d')
got = C.prepare(e4, ws, ask, work)
by = {c['template']: c for c in cover.choose(R(e4), d)['order']}
check(got['2']['photos'] == [] and got['2']['tries'] == 1 and by['two_photos']['blind'] and [{SEG[N(p).split('_')[1]] for p in x} for x in by['two_photos']['pair']] == [{2}, {5}], 'Claude не ответил — снимки тех же сюжетов без просмотра', by['two_photos'])
SENT.clear()
cover.render(e4, ws, 'test', 0, False, [c['template'] for c in cover.choose(R(e4), d)['order']].index('two_photos'))
check([{SEG[N(p).split('_')[1]] for p in x} for x in SENT[-1]['slots']] == [{2}, {5}] and 'seen' not in SENT[-1], '…и картинку с текстом сервер меняет только внутри своего сюжета', SENT[-1])
C.prepare(e4, ws, ask, work)
n = len(ASK)
C.prepare(e4, ws, ask, work)
check(len(ASK) == n, 'две неудачи — больше не пробуем')
WANT.pop('fail')
C.commons, keep = (lambda q, k: []), C.commons
db.x("UPDATE k_inserts SET status = 'fail' WHERE episode_id = %s", (P + 's1',))
db.x('DELETE FROM k_items WHERE direction_id = %s', (DID,))
e5 = episode('e')
WANT['cover_find'] = {'lines': []}
got = C.prepare(e5, ws, ask, work)
ch5 = cover.choose(R(e5), d)
check(got['2']['why'] == 'снимков нет' and ch5['order'] and not any(c.get('stories') for c in ch5['order']), 'снимков нет нигде — обложка собирается как раньше', got)
check(C.prepare(P + 'нет такого', ws, ask, work) is None, 'нет выпуска — шаг молча пропущен')
db.x("UPDATE k_inserts SET status = 'ok' WHERE episode_id = %s", (P + 's1',))
C.commons = keep
same = {'lines': ['Удар по Виннице', 'Винница: снова удар'], 'photos': [], 'stories': [2, 2]}
WANT['cover_look'] = {'lines': [{'n': 2, 'photos': [{'id': 'v14'}, {'id': 'w2-1'}]}]}
WANT['cover_find'] = {'lines': [{'n': 2, 'ids': [], 'archive': 'Vinnytsia'}]}
C.CFG['enough'] = 3
e6 = episode('f', same)
C.prepare(e6, ws, ask, work)
two = next(c for c in cover.choose(R(e6), d)['order'] if c['template'] == 'two_photos')
check([[N(p) for p in x] for x in two['pair']] == [['ins_14'], ['cov2_w2_1']], 'обе строки об одном сюжете — два разных снимка', two['pair'])

# ---------- 6а. репетиция через коннектор: ничего не меняет ----------
C.CFG['enough'] = 1
WANT['cover_look'] = {'lines': [{'n': 4, 'photos': [{'id': 'v22', 'what': 'Саров'}]}, {'n': 2, 'photos': [{'id': 'v14', 'what': 'Винница'}]}]}
was = db.q1('SELECT meta, updated_at FROM k_episodes WHERE id = %s', (e6,))
SENT.clear()
pv = cover.preview(e6, 'story', ['Взрыв в Сарове', 'Удар по Виннице'])
check(pv['small'] == 'AAAA' and [(x['n'], x['photos'][0]['what']) for x in pv['stories']] == [(4, 'Саров'), (2, 'Винница')] and 'path' not in json.dumps(pv, ensure_ascii=False), 'свои строки — свои снимки, без путей к файлам', pv)
check(SENT[-1]['preview'] == 'pv_story' and [N(x) for x in SENT[-1]['photos']] == ['ins_22', 'ins_14'] and db.q1('SELECT meta, updated_at FROM k_episodes WHERE id = %s', (e6,)) == was, 'картинка — отдельным файлом, выпуск не тронут')
try:
    cover.preview(e6, 'story', ['Котики', 'Мемы'])
    check(False, 'строка ни о чём из выпуска — понятный отказ')
except cover.CoverError as ex:
    check('о каких сюжетах' in str(ex), 'строка ни о чём из выпуска — понятный отказ')

# ---------- 7. просьба к Claude ----------
r = R(e)
sc, meta = cover._script(r), r['meta']
on_s, on_u = pubtexts._prompt(r, meta, sc, d, [])
off = dict(d, fx_cover_story='FALSE')
off_s, off_u = pubtexts._prompt(r, meta, sc, off, [])
check('stories — номера сюжетов' in on_s and '"stories":[1,2]' in on_s and '2. Новая атака на Винницу' in on_u and 'сюжет №1' not in on_s, 'включено — Claude называет сюжет каждой строки')
check(on_s.replace(pubtexts.COVER_STORY_RULE, '').replace(',"stories":[1,2]', '') == off_s and 'stories' not in off_s and '- Новая атака на Винницу' in off_u, 'выключено — просьба прежняя, слово в слово')
op_s, _ = pubtexts._prompt(r, meta, sc, dict(off, fx_open_event='TRUE'), [])
check(op_s.replace(pubtexts.COVER_OPEN_RULE, '') == off_s and pubtexts.COVER_OPEN_RULE in op_s, '«Открывать событием» — первая строка обложки о первом сюжете')
# 29.12, вечер: «Заголовок — из трёх первых новостей» — итоговый заголовок и обложка обещают только сюжеты 1–3
t3_s, t3_u = pubtexts._prompt(r, meta, sc, dict(off, fx_title_first='TRUE', fx_open_event='TRUE'), [])
check(t3_s.replace(pubtexts.TITLE_TOP3_RULE, '').replace(pubtexts.COVER_TOP3_RULE, '') == off_s and pubtexts.COVER_OPEN_RULE not in t3_s and 'СЮЖЕТЫ (номер — о чём)' in t3_u, 'заголовок и обложка — только о первых трёх сюжетах, сюжеты с номерами')
check(pubtexts._prompt(r, meta, dict(sc, segments=sc['segments'][:3]), dict(off, fx_title_first='TRUE'), [])[0].count(pubtexts.TITLE_TOP3_RULE) == 0, 'сюжетов всего три — правило не нужно')
# …и переключатели до этой просьбы доходят: раньше запрос брал не все столбцы, и правила обложки в деле не включались бы
db.x("UPDATE studio_directions SET fx_cover_rotation = 'TRUE', fx_cover_v2 = 'TRUE', fx_cover_story = 'TRUE', fx_open_event = 'TRUE', fx_title_first = 'TRUE' WHERE workspace_id = %s AND id = %s", (ws, DID))
ctx = pubtexts._ctx(e, ws)
real_s = pubtexts._prompt(*ctx, [])[0]
check(all(x in real_s for x in (pubtexts.COVER_STORY_RULE, pubtexts.COVER_TOP3_RULE, pubtexts.TITLE_TOP3_RULE)), 'настоящий ход: включено в «Направлениях» — правила есть в просьбе к Claude', {k: v for k, v in ctx[3].items() if k.startswith('fx_')})
nm = pubtexts._norm({'cover': {'lines': ['а', 'б'], 'photos': ['1', ''], 'stories': ['2', 5, 7]}}, [])['cover']
check(nm['stories'] == [2, 5] and nm['photos'] == ['1'] and 'stories' not in pubtexts._norm({'cover': {'lines': ['а'], 'stories': 'x'}}, [])['cover'], 'номера сюжетов хранятся, мусор — нет', nm)
C.prepare = lambda *a, **k: None
SENT.clear()
db.x("UPDATE studio_directions SET fx_cover_story = 'FALSE' WHERE id = %s", (DID,))
order = cover.choose(R(e), cover._dir(R(e), ws))['order']
check(not any('stories' in c or 'pair' in c for c in order), 'выключено — снимки и порядок прежние')

# ---------- 8. Викисклад: берём настоящие фото подходящего размера ----------


class Resp:
    def json(self):
        pg = lambda i, w, h, mime, t: {'index': i, 'title': f'File:{t}.jpg', 'imageinfo': [{'width': w, 'height': h, 'mime': mime, 'thumburl': f'https://upload.wikimedia.org/{t}.jpg', 'descriptionurl': 'https://c/' + t,  # noqa: E731
                                                                                          'extmetadata': {'ImageDescription': {'value': '<b>Дрон</b> в небе'}, 'Artist': {'value': '<a>Иван</a>'}, 'LicenseShortName': {'value': 'CC0'}}}]}
        return {'query': {'pages': {'1': pg(3, 4000, 2600, 'image/jpeg', 'third'), '2': pg(1, 600, 400, 'image/jpeg', 'small'), '3': pg(2, 5000, 900, 'image/jpeg', 'strip'), '4': pg(4, 2000, 1500, 'image/svg+xml', 'svg'),
                                    '5': pg(5, 2000, 1500, 'image/png', 'fifth')}}}


asked = []
C.httpx.get = lambda url, **k: (asked.append(k['params']['gsrsearch']), Resp())[1]
w = real_commons('Shahed 136 drone!', 4)
check([x['url'] for x in w] == ['https://c/third', 'https://c/fifth'] and asked == ['Shahed 136 drone filetype:bitmap'] and w[0]['text'] == 'third. Дрон в небе' and w[0]['credit'] == 'Фото на обложке: Иван / Wikimedia Commons, CC0 — https://c/third' and real_commons('', 4) == [], 'мелкое, полоска и схема отсеяны, порядок — как у поиска', w)
# ---------- 9. вопрос к Claude уходит через общий вход, ждём не дольше предела ----------
from app import claude  # noqa: E402
got = []
claude.call = lambda body, purpose, eid='', timeout=600, **k: (got.append((body, purpose, eid, timeout)), {'content': [{'type': 'thinking', 'thinking': 'х'}, {'type': 'text', 'text': 'Вот: {"lines": [{"n": 1}]}'}]})[1]
check(real_ask('cover_look', 'e', 'claude-sonnet-5-6', 'S', [{'type': 'text', 'text': 'т'}], 'medium') == {'lines': [{'n': 1}]} and got[0][1:] == ('cover_look', 'e', 90) and got[0][0]['output_config'] == {'effort': 'medium'}
      and 'output_config' not in (real_ask('cover_find', 'e', 'claude-haiku-5-5', 'S', []), got[1][0])[1], 'запрос собран как у остальных, предел — 90 секунд', got)
# ---------- 10. 30.12 (задача 101): первый снимок сюжета стоит в выпуске с первой секунды — годится на обложку, значит он и на ней ----------
two = lambda *a: {'lines': [{'n': 1, 'photos': [{'id': 'v2'}, {'id': 'v1'}]}]}  # noqa: E731
pics = lambda *a: {'photos': [{'id': 'v1', 'sig': '0' * 16, 'w': 1600, 'h': 900, 'b64': 'QUJD'}, {'id': 'v2', 'sig': 'f' * 16, 'w': 1600, 'h': 900, 'b64': 'QUJD'}]}  # noqa: E731
sc1 = {'segments': [{'heading': 'Краматорск', 'text': 'Текст'}]}
pick = lambda sc: [x['id'] for x in C.look('e', sc, {1: ['КРАМАТОРСК БЕЗ СВЕТА']}, {1: [{'id': 'v1', 'path': '/a'}, {'id': 'v2', 'path': '/b'}]}, two, pics)[1]['photos']]  # noqa: E731
check(pick(dict(sc1, open_style='a')) == ['v1', 'v2'] and pick(sc1) == ['v2', 'v1'], 'обложка берёт первый кадр выпуска, если Claude счёл его подходящим', (pick(dict(sc1, open_style='a')), pick(sc1)))
print(f'\nОШИБОК: {fails}' if fails else '\nВсё ОК')
sys.exit(1 if fails else 0)
