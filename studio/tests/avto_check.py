"""«Автоматизация» (02.01.2027, задача 102; studio/app/avto.py) — на Postgres; сервер монтажа, Claude и площадки подменены.
Проверяем весь путь: файл в папке → съёмка → тема по словам или план Claude → монтаж → превью → публикация; второй ракурс, клип без голоса, запись без речи;
сервер монтажа занят, упал, забыл задачу; «собрать заново», «убрать», тексты, «Хотят такую же»; новостные помощники (обложка, тексты, голос) эти ролики не берут.
И сами данные: сценарии, база вставок, экраны, тексты для Threads. Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/avto_check.py"""
import datetime as dt
import json
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, os.path.join(HERE, '..'))
os.environ.setdefault('MEDIA_DIR', tempfile.mkdtemp())
from app import config, db  # noqa: E402

config.MEDIA_DIR = os.environ['MEDIA_DIR']
config.MEDIA_PUBLIC_BASE, config.WORKER_KEY = 'https://media.example/m/KEY', 'x'
config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'), os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from app import alerts, avto as A, comments, cover, live, meta, prompter, services, shortsout, telegram, tidy, vault, voice  # noqa: E402

fails, notes = 0, []
db.notify = lambda text, *a, **k: notes.append(text)
Q = lambda s, *a: db.q1(s, a)  # noqa: E731


def check(cond, msg, extra=None):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + ('  ' + str(extra)[:900] if extra is not None and not cond else ''))
    fails += 0 if cond else 1


def ep(eid):
    return Q('SELECT * FROM k_episodes WHERE id = %s', eid)


def last():
    return Q("SELECT * FROM k_episodes WHERE mode = 'arec' ORDER BY created_at DESC, id DESC LIMIT 1")


# ---------- данные: сценарии, вставки, экраны, тексты ----------
T, B = A._data('topics'), A.base()
bad = {t['id']: A.problems(t) for t in T['items'] if A.problems(t)}
check(not bad and len(T['items']) >= 20 and len({t['id'] for t in T['items']}) == len(T['items']), 'сценарии: метки, вставки и слова сходятся, номера разные', bad)
check(all(t['group'] in {g['id'] for g in T['groups']} for t in T['items']), 'у каждой темы своя группа')
with open(os.path.join(ROOT, 'worker', 'avto', 'ekrany', 'ekrany.json'), encoding='utf-8') as f:
    SC = json.load(f)
with open(os.path.join(ROOT, 'worker', 'avto', 'stage.js'), encoding='utf-8') as f:
    JS = f.read()
kinds = set(re.findall(r'SC\.(\w+) = ', JS))
miss = [x['id'] for x in B if x['scene'] not in kinds or not os.path.exists(os.path.join(ROOT, 'studio', 'web', 'avto', x['id'] + '.webp'))]
check(not miss and set(A._data('base')['scenes']) | set(A._data('base')['more']) <= kinds, 'у каждой вставки есть вид в stage.js и картинка для Студии', miss or kinds)
need = []
for x in [y for y in B if y['scene'] == 'ekran'] + [dict(i, id=t['id']) for t in T['items'] for i in t['inserts'] if i.get('scene') == 'ekran']:
    for fr in ('phone', 'pc'):
        cur, shots = 0, x['d']['shots']
        for a in x['d'].get('acts') or []:
            for k in ('click', 'zoom', 'hl', 'scroll'):
                if isinstance(a.get(k), str) and a[k] not in (SC.get(fr + '_' + shots[cur]) or {'box': {}})['box']:
                    need.append('%s: %s_%s.%s' % (x['id'], fr, shots[cur], a[k]))
            cur = int(a['to']) if a.get('to') is not None else cur
check(not need and all(os.path.exists(os.path.join(ROOT, 'worker', 'avto', 'ekrany', k + '.webp')) for k in SC), 'экраны для вставок сняты, кнопки и списки на них найдены', need)
texts = [t['pub'] for t in T['items']]
check(all(len(p['threads']) <= 480 and p['title'] and len(p['title']) <= 95 and not re.search(r'https?://|www\.', json.dumps(p, ensure_ascii=False)) for p in texts), 'тексты роликов: заголовок, длина Threads, без ссылок')
P = A._data('posts')
check(all(len(p['text']) <= 500 and 'http' not in p['text'] and p['k'] in ('under', 'own', 'answer') for p in P['items']), 'готовые тексты для Threads: до 500 знаков, без ссылок', [p['when'] for p in P['items'] if len(p['text']) > 500])
p0 = A.pub(T['items'][0]['pub'], T['items'][0]['cta'])
check(len(p0['instagram']['hashtags']) <= 5 and len(p0['youtube']['hashtags']) <= 3 and len(p0['facebook']['hashtags']) <= 3 and '#' not in p0['threads'][0] + p0['telegram']['text'] and p0['threads_tag'] and '#' not in p0['threads_tag'],
      'хэштеги: Instagram до 5, YouTube до 3, в Threads — одна метка, в Telegram — ни одного', p0)

# ---------- включается один раз ----------
D = lambda: Q("SELECT fx_avto, fx_comments, publish_youtube, publish_facebook, publish_threads, publish_instagram, publish_telegram, youtube_privacy FROM studio_directions WHERE id = %s", A.DIR)  # noqa: E731
if not D():
    db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES ('main', %s, 'Автоматизация и уроки')", (A.DIR,))
db.x("DELETE FROM studio_settings WHERE key LIKE 'avto:%%' OR key = 'mig:avto_0201'")
db.x("DELETE FROM k_episodes WHERE mode = 'arec' OR id LIKE 'av-%%'")
db.init()
check(set(list(D().values())[:7]) == {'TRUE'} and D()['youtube_privacy'] == 'public' and A.on(), 'направление включено: папка, площадки, YouTube для всех', D())
db.x("UPDATE studio_directions SET fx_avto = 'FALSE', publish_threads = 'FALSE' WHERE id = %s", (A.DIR,))
db.init()
check(D()['fx_avto'] == 'FALSE' and D()['publish_threads'] == 'FALSE' and not A.on(), 'выключил человек — после перезапуска остаётся выключено', D())
db.x("UPDATE studio_directions SET fx_avto = 'TRUE', publish_threads = 'TRUE', yt_credential_id = 'cred' WHERE id = %s", (A.DIR,))
from app import directions  # noqa: E402
check('fx_avto' in directions.FLAGS, 'переключатель — в «Направлениях»')

# ---------- подставной сервер монтажа ----------
W = {'files': [], 'sub': [], 'calls': [], 'jobs': {}, 'n': 0, 'down': False}
tidy._features = lambda: {'avto'}


def fake_w(path, body=None, timeout=90):
    W['calls'].append((path, body))
    if W['down']:
        raise RuntimeError('сервер монтажа ответил 502')
    if path == '/drive/list':
        return {'files': W['sub'] if body['folder_id'] == 'podpapka' else W['files']}
    if path in ('/avto/take', '/avto/build'):
        W['n'] += 1
        jid = 'j%d' % W['n']
        W['jobs'][jid] = {'status': 'running'}
        return {'job_id': jid}
    if path.startswith('/jobs/'):
        return W['jobs'].get(path[6:]) or {'status': 'error', 'error': 'нет такой задачи'}
    if path == '/avto/tidy':
        return {'freed_mb': 12}
    return {}


A._w = fake_w
did = lambda p: [b for q, b in W['calls'] if q == p]  # noqa: E731
at = lambda s: (dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=s)).isoformat().replace('+00:00', 'Z')  # noqa: E731
vid = lambda i, n, s=200, size=9_000_000: {'id': i, 'name': n, 'mimeType': 'video/quicktime', 'size': str(size), 'createdTime': at(s)}  # noqa: E731
done = lambda eid, res: W['jobs'].update({ep(eid)['meta']['avto']['job']: {'status': 'done', 'result': res}})  # noqa: E731
BUILT = {'url': 'https://media.example/m/KEY/x/out/final.mp4', 'cover_url': 'https://media.example/m/KEY/x/out/cover.jpg', 'at': 1, 'duration': 41.2, 'format': 'vertical', 'phones': 2, 'inserts': [1, 2], 'notes': [], 'file_check': {'stop': []}, 'by': 'script'}

# ---------- папка ----------
W['files'] = [vid('f1', 'IMG_1.mov', 20), vid('doc', 'план.pdf', 900) | {'mimeType': 'application/pdf'}, vid('tiny', 'x.mov', 900, 1000)]
A.tick()
check(not last() and not did('/avto/take'), 'файл только что появился — ждём: вдруг следом второй телефон')
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, updated_at) VALUES ('av-news', 'news', 'rec', 'rendering', now())")
W['files'][0]['createdTime'] = at(200)
A.tick()
check(not last(), 'собирается новость — её сервер не занимаем')
db.x("UPDATE k_episodes SET status = 'published' WHERE id = 'av-news'")
W['files'].append(vid('f2', 'IMG_2.mov', 190))
A.tick()
r = last()
b = did('/avto/take')[-1]
check(r and r['status'] == 'recording' and [f['id'] for f in b['files']] == ['f1', 'f2'] and b['episode_id'] == r['id'] and len(b['ids']) == 1, 'взяли оба файла одной съёмкой, документы и обрывки — нет', b)
A.tick()
check(len(did('/avto/take')) == 1, 'второй раз те же файлы не берём')
it = live._avto_item({**r, 'title': 'Проба', 'avto': ep(r['id'])['meta']['avto'], 'file_name': 'IMG_1'}, {'jobs': [{'jid': 'j1', 'ep': r['id'], 'kind': 'atake', 'status': 'running', 'label': 'Скачиваю', 'pct': 20, 'at': 0}], 'busy': {}}, dt.datetime.now().timestamp())
check(it['state'] == 'run' and [s['st'] for s in it['stages']][:3] == ['done', 'run', 'wait'], 'ход ролика виден: что сделано, что идёт', it)

# ---------- тема по словам → монтаж → превью ----------
t0 = T['items'][0]
said = A.spoken(t0)
fl = [{'id': 'f1', 'name': 'IMG_1.mov', 'path': '/m/a.mp4'}, {'id': 'f2', 'name': 'IMG_2.mov', 'path': '/m/b.mp4', 'sync': {'off': 3.4}}]
done(r['id'], {'takes': [{'ep': r['id'], 'files': fl, 'text': 'Раз, два. ' + said.replace('Threads', 'Тредс'), 'words': 90}], 'clips': [{'id': 'c1', 'name': 'расходы', 'path': '/m/c.mp4', 'dur': 5}], 'join': []})
A.tick()
check(ep(r['id'])['meta']['avto']['step'] == 'plan' and A.db.get_setting('avto:clips', [])[0]['name'] == 'расходы' and any('расходы' in x for x in notes), 'съёмка разобрана, клип без голоса лёг в свои вставки')
A.tick()
e = ep(r['id'])
check(e['status'] == 'rendering' and e['meta']['avto']['topic'] == t0['id'] and e['script']['hook'] == t0['hook'] and e['meta']['pub']['youtube']['title'] and A.topic(t0['id'])['status'] == 'shot', 'по словам узнали сценарий, тема отмечена снятой', e['meta'])
A.tick()
b = did('/avto/build')[-1]
check(b['job']['script']['segments'] == t0['segments'] and len(b['job']['files']) == 2 and b['job']['files'][1]['sync'] and len(b['job']['base']) == len(B) and b['job']['clips'] and b['job']['cta'] == t0['cta'], 'серверу ушло всё: сценарий, два телефона, база, клипы', {k: b['job'][k] for k in ('files', 'clips', 'cta')})
done(r['id'], BUILT)
A.tick()
e = ep(r['id'])
check(e['status'] == 'preview_ready' and e['preview_url'].endswith('final.mp4?v=1') and e['meta']['final_url'] == BUILT['url'] and any('ролик готов' in x for x in notes), 'превью готово, сообщение в бот', e['meta'].get('avto'))
v = A.view()
json.dumps(v, default=str)
row = next(x for x in v['episodes'] if x['id'] == r['id'])
check(row['phones'] == 2 and row['duration'] == 41.2 and len(v['topics']) == len(T['items']) and v['clips'] and all(x['secs'] > 15 for x in v['topics']), 'страница: ролик, темы, клипы', row)
check(services.nav_new('tester')['review_avto_new'] == 1 and services.nav_new('tester')['review_new'] == 0, 'счётчик — у «Автоматизации», а не у «Длинных новостей»', services.nav_new('tester'))

# ---------- новостные помощники эти ролики не берут ----------
check(not cover.enabled({**e, 'direction_id': A.DIR}) and cover.enabled({**e, 'direction_id': A.DIR, 'meta': {'avto': {'result': {'format': 'horizontal'}}}}), 'обложку новостей не рисуем; горизонтальному YouTube ставит его кадр')
check(r['id'] not in {x['id'] for x in voice.due()} and not [x for x in db.q("SELECT id FROM k_episodes WHERE meta ? 'final_url' AND NOT (meta ? 'pub') AND coalesce(mode, '') <> 'vrec'")], 'разбор голоса и тексты через Claude не запускаются')

# ---------- тексты ----------
t = A.texts(r['id'])
t2 = A.save_texts(r['id'], {**t, 'title': 'Новый заголовок', 'instagram_tags': '#а #б, #в #г #д #е #а', 'threads': 'x' * 600})
check(t2['title'] == 'Новый заголовок' and len(t2['instagram_tags'].split()) == 5 and len(t2['threads']) == 500, 'тексты правятся, хэштегов не больше пяти', t2)
try:
    A.save_texts(r['id'], {**t, 'title': ' '})
    check(False, 'пустой заголовок не принимаем')
except ValueError:
    check(True, 'пустой заголовок не принимаем')
A.save_texts(r['id'], {**t2, 'threads': 'Короткий текст?'})

# ---------- публикация ----------
sent, broken = [], {'threads'}


def plat(k, out):
    def f(eid, *a, **kw):
        sent.append(k)
        if k in broken:
            raise meta.MetaError('площадка не ответила access_token=SECRET')
        return out
    return f


meta.status = lambda ws='main', did=None: {k: {'connected': True} for k in ('facebook', 'threads', 'instagram')}
telegram.status = lambda ws='main', did=None: {'connected': True}
os.makedirs(os.path.join(config.MEDIA_DIR, r['id'], 'out'), exist_ok=True)
open(os.path.join(config.MEDIA_DIR, r['id'], 'out', 'final.mp4'), 'wb').write(b'x' * 1000)
real = A._fb, A._th, A._ig, A._tg
A._fb, A._th, A._ig, A._tg = plat('facebook', {'id': 'fb1', 'url': 'https://fb/1'}), plat('threads', {'id': 'th1', 'url': 'https://th/1'}), plat('instagram', {'id': 'ig1', 'url': 'https://ig/1'}), plat('telegram', {'id': '77', 'url': 'https://t.me/x/77'})
q = A.go(r['id'])
check(q['youtube'] == 'загружается' and ep(r['id'])['status'] == 'publish_requested' and set(q['targets']) == {'facebook', 'threads', 'instagram', 'telegram'}, '«Опубликовать везде»: YouTube — процессу публикации, остальные — в очередь', q)
db.x("UPDATE k_episodes SET status = 'published', youtube_id = 'abcdefghijk' WHERE id = %s", (r['id'],))
meta.request_publish(r['id'])
out = meta.publish(r['id'])
m = ep(r['id'])['meta']
check(out['facebook']['ok'] and out['instagram']['ok'] and out['telegram']['ok'] and not out['threads']['ok'] and m['social']['threads']['error'] and 'SECRET' not in json.dumps(m['social']), 'одна площадка не вышла — остальные вышли, ключей в ответе нет', out)
check([k for k in meta.SOCIAL if meta._done(k, m)] == [k for k in meta.SOCIAL if k != 'threads'] and m['ig_reels']['final']['id'] == 'ig1', 'сторож публикации видит, что вышло, а что нет', [(k, meta._done(k, m)) for k in meta.SOCIAL])
broken.clear()
sent.clear()
meta.publish(r['id'])
m = ep(r['id'])['meta']
check(sent == ['threads'] and all(meta._done(k, m) for k in meta.SOCIAL) and m['threads_post_id'] == 'th1', 'повторное нажатие досылает только то, что не вышло', sent)
row = next(x for x in A.view()['episodes'] if x['id'] == r['id'])
check([x['k'] for x in row['links']] == ['youtube', 'facebook', 'threads', 'instagram', 'telegram'] and all(x['ok'] for x in row['links']), 'на странице — пять галочек со ссылками', row['links'])
db.x("UPDATE k_episodes SET meta = meta || '{\"publish_all\": {\"at\": \"%s\", \"targets\": [\"facebook\", \"threads\", \"instagram\", \"telegram\"]}}' WHERE id = '%s'" % (at(7200), r['id']))
check(alerts.rule_not_published({A.DIR}, dt.datetime.now(dt.timezone.utc), {**alerts.cfg(), 'pub_wait_min': 30, 'pub_max_h': 24}, 'main') == 0, 'ложной тревоги «не опубликовалось» нет')
# настоящие отправители: что уходит площадкам
A._fb, A._th, A._ig, A._tg = real
got = {}
shortsout._facebook = lambda eid, path, t, d, ws: got.update(fb=(path, t, d)) or {'id': 'x', 'url': ''}
shortsout._threads = lambda eid, name, t, d, ws: got.update(th=(name, t, d)) or {'id': 'x', 'url': ''}
p = ep(r['id'])['meta']['pub']
A._fb(r['id'], p, 'main')
A._th(r['id'], p, 'main')
check(got['fb'][0].endswith('final.mp4') and '#' in got['fb'][1]['facebook'] and got['fb'][2] == A.DIR and got['th'][1]['threads'] == 'Короткий текст?' and got['th'][1]['tag'], 'Facebook получает файл и текст с хэштегами, Threads — видео, текст и метку темы', got)

# ---------- говорил своими словами ----------
W['files'].append(vid('f3', 'IMG_3.mov'))
A.tick()
r3 = last()
free = 'Сегодня расскажу как я настроил таргет на канал и сколько стоит подписчик потом покажу воронку и бота который собирает заявки пишите вопросы'
done(r3['id'], {'takes': [{'ep': r3['id'], 'files': [{'id': 'f3', 'name': 'IMG_3.mov', 'path': '/m/d.mp4'}], 'text': free, 'words': 21}], 'clips': [], 'join': []})
A.tick()
asked = []
PLAN = {'title': 'Сколько стоит подписчик', 'hook': ['Сколько стоит', 'подписчик'], 'cta': 'Сколько платишь ты?', 'inserts': [{'from': 'покажу воронку', 'to': 'собирает заявки', 'base': 'voronka-tg'}, {'from': 'настроил таргет', 'base': 'нет-такой'},
                                                                                                                                       {'from': 'сколько стоит', 'scene': 'chislo', 'd': {'value': 1}}, {'base': 'voronka-tg'}],
        'fix': {'таргет': 'таргет'}, 'post': 'Рассказал про цену подписчика.', 'threads': 'Сколько стоит подписчик?', 'tags': ['таргет', 'telegram', 'реклама', 'трафик', 'бизнес', 'лишний']}


def claude_ok(body, *a, **k):
    asked.append(body)
    return {'content': [{'type': 'text', 'text': '```json\n' + json.dumps(PLAN, ensure_ascii=False) + '\n```'}], 'usage': {}}


A.tick(call=claude_ok)
e = ep(r3['id'])
check(e['status'] == 'rendering' and [x.get('base') or x.get('scene') for x in e['meta']['avto']['plan']] == ['voronka-tg', 'chislo'] and e['script']['hook'] and e['meta']['pub']['instagram']['hashtags'] == ['#таргет', '#telegram', '#реклама', '#трафик', '#бизнес'],
      'без сценария вставки выбирает Claude; выдуманных вставок не берём', e['meta'].get('avto'))
check(free in asked[0]['messages'][0]['content'] and 'voronka-tg' in asked[0]['messages'][0]['content'] and len(asked) == 1, 'Claude видит расшифровку и список вставок, спрашиваем один раз')
A.tick()
done(r3['id'], BUILT | {'phones': 1, 'format': 'horizontal', 'chapters': [[0, 'Начало'], [62, 'Воронка'], [130, 'Бот']]})
A.tick()
check('1:02 Воронка' in ep(r3['id'])['meta']['chapters_text'] and cover.enabled(ep(r3['id'])), 'горизонтальный: главы и обложка для YouTube', ep(r3['id'])['meta'].get('chapters_text'))

# ---------- второй ракурс пришёл вечером ----------
W['files'].append(vid('f4', 'IMG_4.mov'))
A.tick()
r4 = last()
b = did('/avto/take')[-1]
check({x['ep'] for x in b['near']} == {r3['id']}, 'серверу сказали, к каким роликам может подойти второй ракурс', b['near'])
done(r4['id'], {'takes': [], 'clips': [], 'join': [{'ep': r3['id'], 'file': {'id': 'f4', 'name': 'IMG_4.mov', 'path': '/m/e.mp4', 'sync': {'off': -1.2}}}]})
A.tick()
check(ep(r4['id'])['status'] == 'superseded' and ep(r3['id'])['status'] == 'rendering' and len(ep(r3['id'])['meta']['avto']['files']) == 2, 'второй ракурс: прошлый ролик пересобирается с двух телефонов, лишней записи нет')
A.tick()
done(r3['id'], BUILT)
A.tick()

# ---------- Claude не ответил; записи без речи; две съёмки сразу, одна — в подпапке ----------
W['files'] += [{'id': 'podpapka', 'name': 'Вечер', 'mimeType': 'application/vnd.google-apps.folder', 'createdTime': at(500)}, {'id': 'x', 'name': '_тест', 'mimeType': 'application/vnd.google-apps.folder', 'createdTime': at(500)}, vid('f5', 'IMG_5.mov', 400)]
W['sub'] = [vid('f6', 'IMG_6.mov', 300)]
A.tick()
r5 = last()
two = did('/avto/take')[-1]['ids'][0]
done(r5['id'], {'takes': [{'ep': r5['id'], 'files': [{'id': 'f5', 'name': 'IMG_5.mov', 'path': '/m/5.mp4'}], 'text': free, 'words': 21}, {'ep': two, 'files': [{'id': 'f6', 'name': 'IMG_6.mov', 'path': '/m/6.mp4'}], 'text': '', 'words': 0}], 'clips': [], 'join': []})


def claude_bad(*a, **k):
    raise RuntimeError('лимит')


A.tick()
A.tick(call=claude_bad)
e = ep(r5['id'])
check(e['status'] == 'rendering' and e['meta']['avto']['plan'] is None and 'готовые по словам' in e['meta']['avto']['plan_note'] and e['meta']['pub']['youtube']['title'], 'Claude не ответил — ролик всё равно собирается, вставки по словам', e['meta']['avto'])
check(ep(two)['status'] == 'error' and 'не слышно речи' in ep(two)['meta']['fail'] and any('не слышно речи' in x for x in notes), 'запись без речи: понятная причина', ep(two)['meta'])

# ---------- сервер монтажа упал, забыл задачу ----------
W['down'] = True
A.tick()
check(ep(r5['id'])['status'] == 'rendering', 'сервер монтажа не ответил — ждём, а не бросаем')
W['down'] = False
n0 = len(did('/avto/build'))
for _ in range(12):
    W['jobs'].clear()
    A.tick()
check(len(did('/avto/build')) - n0 == 3 and ep(r5['id'])['meta']['avto']['again'] == 2, 'сервер забыл задачу — шаг начинается заново, но не больше двух раз', (len(did('/avto/build')) - n0, ep(r5['id'])['meta']['avto']))
check(ep(r5['id'])['status'] == 'error' and 'перезапускался' in ep(r5['id'])['meta']['fail'], 'третий раз подряд — говорим Алексу, а не крутимся вечно', ep(r5['id'])['meta'].get('fail'))
it = live._avto_item({**ep(r5['id']), 'title': 'x', 'avto': ep(r5['id'])['meta']['avto'], 'fail': ep(r5['id'])['meta']['fail']}, None, 0)
check(it['state'] == 'err' and it['err']['hint'] and 'hide' in it['acts'], 'сбой виден на табло, с подсказкой', it)

# ---------- собрать заново, убрать ----------
A.redo(r5['id'], tid=T['items'][1]['id'])
A.tick()
check(ep(r5['id'])['meta']['avto']['topic'] == T['items'][1]['id'] and ep(r5['id'])['status'] == 'rendering', '«Собрать заново» по другой теме')
A.tick()
done(r5['id'], BUILT)
A.tick()
A.redo(r5['id'], one=True)
A.tick()
check(all('sync' not in f for f in did('/avto/build')[-1]['job']['files']) and len(did('/avto/build')[-1]['job']['files']) == 1, '«С одного телефона» — второй ракурс не уходит')
done(r5['id'], BUILT)
A.tick()
services.episode_action(r5['id'], 'cancel', 'tester')
check(ep(r5['id'])['status'] == 'cancelled' and A.topic(T['items'][1]['id'])['status'] == 'new', 'убрал ролик — тема снова в списке')
for bad_call in (lambda: A.redo(r['id']), lambda: A.cancel(r['id']), lambda: A.redo('auto-нет'), lambda: A.set_topic('нет', 'skip'), lambda: A.set_topic(t0['id'], 'удалить')):
    try:
        bad_call()
        check(False, 'нельзя трогать вышедшее и несуществующее')
    except (ValueError, LookupError):
        pass
check(True, 'вышедший ролик не пересобрать и не убрать')

# ---------- суфлёр ----------
d = prompter.script('avto:' + t0['id'])
flat = json.dumps(d['blocks'], ensure_ascii=False)
check(d['kind'] == 'script' and d['words'] > 40 and not re.search(r'\[/?\d\]', flat + d['plain']) and d['format'] == 'vertical', 'сценарий темы открывается в суфлёре, меток вставок на экране нет', d)
big = prompter.script('avto:bolshoy-pokaz')
check(big['format'] == 'horizontal' and sum(x['type'] == 'section' for x in big['blocks']) >= 6, 'большой показ — горизонтально, по частям')

# ---------- новые темы ----------
new = {'title': 'Тема от Claude', 'why': 'проба', 'shoot': 'стоя', 'hook': ['Раз', 'Два'], 'cta': 'А у тебя?', 'text': 'Начало. ' + 'слово ' * 60 + '[1]вот моя одна кнопка на экране[/1] ' + 'ещё слово ' * 20 + 'Конец?', 'inserts': [{'marker': '1', 'base': 'odna-knopka'}, {'marker': '2', 'base': 'odna-knopka'}, {'marker': '1', 'base': 'нет'}], 'post': 'п', 'threads': 'т?', 'tags': ['а']}
n = A.more(5, call=lambda *a, **k: {'content': [{'type': 'text', 'text': json.dumps({'items': [new, {'title': 'Пусто', 'text': 'мало'}]}, ensure_ascii=False)}]})
own = A.topics()[0]
check(n['n'] == 1 and own['title'] == 'Тема от Claude' and len(own['inserts']) == 1 and not A.problems(own), '«Придумать ещё»: пригодная тема — первой в списке, пустые и чужие вставки — нет', own)
res = A.add_topics([dict(T['items'][2], id='iz-chata'), dict(T['items'][2], id='krivaya', inserts=[])])
check(res['added'] == ['iz-chata'] and 'krivaya' in res['bad'], 'тема из чата с Claude проверяется перед записью', res)

# ---------- «Хотят такую же» ----------
comments.ensure() if hasattr(comments, 'ensure') else None
db.x("DELETE FROM studio_comments WHERE id LIKE 'av-%%'")
for i, (pl, text, own_, tone) in enumerate([('threads', 'Мне тоже такое сделаете?', False, 'positive'), ('facebook', 'Сколько стоит такая штука', False, 'neutral'), ('youtube', 'Как ты это сделал', False, 'neutral'), ('threads', 'Круто', False, 'positive'), ('threads', 'Хочу такую', True, None), ('threads', 'хочу купить подписчиков', False, 'spam')]):
    db.x('INSERT INTO studio_comments (workspace_id, platform, id, episode_id, author, text, at, own, tone, created_at) VALUES (%s, %s, %s, %s, %s, %s, now(), %s, %s, now())', ('main', pl, 'av-%d' % i, r['id'], 'Человек', text, own_, tone))
h = A.hot()
check({x['key'] for x in h['items']} == {'threads:av-0', 'facebook:av-1', 'youtube:av-2'} and next(x for x in h['items'] if x['key'] == 'facebook:av-1')['answer'] == A.ANSWERS['price'], 'просят, спрашивают цену или «как» — в списке; похвала, свои и спам — нет', h)
posted = []
meta.conn = lambda k, d=None, ws='main': {'enc': 'x', 'user_id': '1'}
vault.unseal = lambda x: 'token'
meta._threads_post = lambda th, token, text, reply_to=None, **k: posted.append((text, reply_to)) or 'new1'
A.reply('threads:av-0', 'Могу. Чем занимаешься?')
A.done_with('facebook:av-1')
check(posted == [('Могу. Чем занимаешься?', 'av-0')] and [x['key'] for x in A.hot()['items']] == ['youtube:av-2'], 'ответ уходит под тот же комментарий, отвеченное и убранное исчезают', (posted, A.hot()))

# вопросы под ответами Алекса в чужих ветках Threads
now_, calls = '2099-01-01T10:00:00+0000', []
TH = {'me/threads': [{'id': 'root-moy', 'timestamp': now_}],
      'me/replies': [{'id': 'm1', 'text': 'Сделал себе студию', 'timestamp': now_, 'has_replies': True, 'root_post': {'id': 'chuzhoy'}, 'replied_to': {'id': 'chuzhoy'}},
                     {'id': 'm2', 'text': 'Вторая часть новости', 'timestamp': now_, 'has_replies': True, 'root_post': {'id': 'root-moy'}, 'replied_to': {'id': 'root-moy'}},
                     {'id': 'm3', 'text': 'Отвечаю', 'timestamp': now_, 'has_replies': False, 'root_post': {'id': 'chuzhoy'}, 'replied_to': {'id': 'q2'}},
                     {'id': 'm5', 'text': 'Это неправда, читай источники', 'timestamp': now_, 'has_replies': True, 'root_post': {'id': 'spor'}, 'replied_to': {'id': 'spor'}},
                     {'id': 'm4', 'text': 'Старый ответ', 'timestamp': '2020-01-01T10:00:00+0000', 'has_replies': True, 'root_post': {'id': 'chuzhoy'}, 'replied_to': {'id': 'chuzhoy'}}],
      'm1/replies': [{'id': 'q%d' % i, 'text': t_, 'username': u_, 'timestamp': now_, 'permalink': 'https://threads/q%d' % i} for i, (t_, u_) in enumerate([('Можно приобрести?', 'anna'), ('И для чего тебе он?', 'oleg'), ('Мне такое надо', 'otvechen'), ('Круто', 'ira'), ('Хочу', 'Gnosis')])],
      'm2/replies': [{'id': 'n1', 'text': 'Сколько стоит?', 'username': 'zritel', 'timestamp': now_}]}


def th_call(method, url, params=None, **k):
    calls.append(url.split('/v1.0/')[1])
    if TH.get('down'):
        raise meta.MetaError('Threads лежит')
    return {'data': TH[calls[-1]]}


meta._call = th_call
meta.conn = lambda k, d=None, ws='main': {'enc': 'x', 'user_id': '1', 'username': 'gnosis'}
told = lambda: [x for x in notes if 'под твоими ответами' in x]  # noqa: E731
A.asks()
h = {x['key']: x for x in A.hot()['items']}
check(set(h) == {'threads:q0', 'threads:q1', 'youtube:av-2'} and h['threads:q0']['answer'] == A.ANSWERS['price'] and h['threads:q0']['under'] == 'Сделал себе студию' and h['threads:q1']['answer'] == '' and h['threads:q0']['url'],
      'спрашивают под ответом Алекса в чужой ветке — в списке; отвеченный, похвала, свои и новости — нет', h)
check(calls.count('me/replies') == 1 and 'm2/replies' not in calls and 'm4/replies' not in calls and 'm5/replies' not in calls, 'один аккаунт — один проход; свои новости, старое и споры не о Студии не читаем', calls)
check(len(told()) == 1 and 'новых: 2' in told()[0] and '@anna' in told()[0], 'одно сообщение обо всех новых', told())
A.asks()
TH['down'] = True
A.asks()
check(len(told()) == 1 and {x['key'] for x in A.hot()['items']} == set(h) and 'gnosis: Threads лежит' in A.hot()['err'], 'второй раз не пишем; Threads не ответил — список остаётся')
try:
    A.reply('threads:q0', 'Могу')
    check(False, 'в чужую ветку Студия сама не пишет')
except A.AvtoError as e:
    check('Скопировать' in str(e) and len(posted) == 1, 'в чужую ветку Студия сама не пишет — говорит, как ответить')
A.done_with('threads:q0')
check({x['key'] for x in A.hot()['items']} == {'threads:q1', 'youtube:av-2'}, 'убранный вопрос из чужой ветки исчезает')
n_ = len(calls)
A._asks_due('main')
check(len(calls) == n_, 'чаще раза в полчаса Threads не спрашиваем')

# ---------- уборка ----------
db.x("UPDATE k_episodes SET updated_at = now() - interval '30 hours' WHERE id = ANY(%s)", ([r['id'], r5['id']],))
A._tidy('main')
check({b['episode_id'] for b in did('/avto/tidy')} == {r['id'], r5['id']} and ep(r['id'])['meta']['avto']['tidy']['mb'] == 12 and ep(r3['id'])['meta']['avto'].get('tidy') is None, 'записи вышедших и отменённых убираются через сутки, свежие — остаются')
A._tidy('main')
check(len(did('/avto/tidy')) == 2, 'второй раз не убираем')

db.x("DELETE FROM k_episodes WHERE id = 'av-news' OR mode = 'arec'")
db.x("DELETE FROM studio_comments WHERE id LIKE 'av-%%'")
db.x("DELETE FROM studio_settings WHERE key IN ('avto:asks', 'avto:hot')")
print('\n' + ('ВСЁ ОК' if not fails else 'ОШИБОК: %d' % fails))
db.close()
sys.exit(1 if fails else 0)
