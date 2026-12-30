"""Открытый шортс — ещё на Facebook и в Threads (30.12, задача 101; studio/app/shortsout.py) — на Postgres, Meta подменена.
Проверяем: уходит только открытый на YouTube шортс свежего выпуска с включённым переключателем; закрытый, старый и вышедший — нет; ссылок в тексте нет;
между шортсами на площадке два часа, ночью ждём; Threads получает видео и ждёт обработку; не вышло три раза — одно сообщение и тишина; один сбой другую площадку не держит.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/shortsout_check.py"""
import json, os, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
os.environ.setdefault('MEDIA_DIR', tempfile.mkdtemp())
from app import config, db  # noqa: E402

config.MEDIA_DIR = os.environ['MEDIA_DIR']
config.MEDIA_PUBLIC_BASE = 'https://media.example/m/KEY'
config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from app import cuts, meta, shortsout as S, vault  # noqa: E402

fails, ws = 0, config.WORKSPACE


def check(cond, msg, extra=None):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + ('  ' + str(extra)[:900] if extra is not None and not cond else ''))
    fails += 0 if cond else 1


# ---------- включены у новостей один раз; человек выключил — само не вернётся ----------
NEW = ('fx_open_ab', 'fx_say_round', 'fx_ask', 'fx_first40', 'fx_shorts_out')
F = lambda: db.q1('SELECT ' + ', '.join(NEW) + " FROM studio_directions WHERE id = 'news'")  # noqa: E731
if not F():
    db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES ('main', 'news', 'Без сказок — новости')")
db.x("DELETE FROM studio_settings WHERE key = 'mig:news_second20_2912'")
db.init()
check(set(F().values()) == {'TRUE'}, 'пять переключателей второй двадцатки включены у новостей', F())
db.x("UPDATE studio_directions SET fx_shorts_out = 'FALSE', fx_open_ab = 'FALSE' WHERE id = 'news'")
db.init()
check(F()['fx_shorts_out'] == 'FALSE' and F()['fx_open_ab'] == 'FALSE' and F()['fx_ask'] == 'TRUE', 'выключил человек — после перезапуска остаётся выключен', F())
from app import directions, versions  # noqa: E402
check(all(k in directions.FLAGS and k in versions.FLAG_NAMES for k in NEW) if hasattr(versions, 'FLAG_NAMES') else all(k in directions.FLAGS for k in NEW), 'переключатели — в «Направлениях»')

# ---------- выпуски и шортсы ----------
DID, P = 'shout', 'shout-'
cuts.ensure()
db.x('DELETE FROM studio_stats_cuts WHERE episode_id LIKE %s', (P + '%',))
db.x('DELETE FROM k_episodes WHERE id LIKE %s', (P + '%',))
db.x('DELETE FROM studio_directions WHERE id = %s', (DID,))
db.x("INSERT INTO studio_directions (workspace_id, id, name, publish_facebook, publish_threads, fx_shorts_out, hashtags) VALUES ('main', %s, 'Проба', 'TRUE', 'TRUE', 'TRUE', '#БезСказок')", (DID,))
S.SINCE = '2000-01-01'


def ep(eid, days=0):
    pub = {'shorts': {f'short_{i}': {'title': f'Шортс {i} #Shorts', 'description': f'О чём шортс {i}. Полный выпуск: https://youtu.be/abc', 'hashtags': ['#новости']} for i in (1, 2, 3)}}
    db.x("INSERT INTO k_episodes (id, direction_id, mode, status, meta, created_at) VALUES (%s, %s, 'rec', 'published', %s::jsonb, now() - make_interval(days => %s))",
         (eid, DID, json.dumps({'pub': pub, 'shorts': [{'name': f'short_{i}', 'title': f'Шортс {i}'} for i in (1, 2, 3)]}, ensure_ascii=False), days))
    os.makedirs(os.path.join(config.MEDIA_DIR, eid, 'out'), exist_ok=True)
    for i in (1, 2, 3):
        open(os.path.join(config.MEDIA_DIR, eid, 'out', f'short_{i}.mp4'), 'wb').write(b'x' * 100)


def cut(eid, i, privacy, hours=1):
    db.x("""INSERT INTO studio_stats_cuts (workspace_id, video_id, episode_id, item, title, privacy, published_at) VALUES ('main', %s, %s, %s, %s, %s, now() - make_interval(hours => %s))
            ON CONFLICT (workspace_id, video_id) DO UPDATE SET privacy = EXCLUDED.privacy""", (f'{eid[-6:]}{i}', eid, f'short_{i}', f'Шортс {i}', privacy, hours))


ep(P + 'new')
ep(P + 'old', 5)
for i, pr in ((1, 'public'), (2, 'private'), (3, 'public')):
    cut(P + 'new', i, pr, 4 - i)
cut(P + 'old', 1, 'public')
D = lambda: [(x['eid'][len(P):], x['name'], x['platform']) for x in S.due()]  # noqa: E731
check(D() == [('new', 'short_1', 'facebook'), ('new', 'short_1', 'threads'), ('new', 'short_3', 'facebook'), ('new', 'short_3', 'threads')], 'ждут только открытые шортсы свежего выпуска', D())
db.x("UPDATE studio_directions SET publish_threads = 'FALSE' WHERE id = %s", (DID,))
check({p for _, _, p in D()} == {'facebook'}, 'Threads у направления выключен — туда не несём', D())
db.x("UPDATE studio_directions SET publish_threads = 'TRUE', fx_shorts_out = 'FALSE' WHERE id = %s", (DID,))
check(D() == [], 'переключатель выключен — ничего не ждёт', D())
db.x("UPDATE studio_directions SET fx_shorts_out = 'TRUE' WHERE id = %s", (DID,))

t = S.text(P + 'new', 'short_1')
check(t['title'] == 'Шортс 1' and 'http' not in t['facebook'] + t['threads'] and '#БезСказок' in t['facebook'] and '#' not in t['threads'] and len(t['threads']) <= 480, 'подпись — без ссылок и без #Shorts', t)

# ---------- отправка ----------
calls, notes = [], []
db.notify = lambda text, kind='info', ws=None: notes.append(text)
meta.conn = lambda provider, did, ws=ws: {'pages': [{'id': '10', 'enc': 'e'}], 'page_id': '10'} if provider == 'facebook' else {'enc': 'e', 'user_id': '20'}
vault.unseal = lambda e: 'KEY'
meta._fb_chunked = lambda page, token, path, title, description, thumb='': calls.append(('fb', os.path.basename(path), title)) or 'v%d' % len(calls)
S.time = type('T', (), {'sleep': staticmethod(lambda s: None), 'time': staticmethod(__import__('time').time)})
state = ['IN_PROGRESS', 'FINISHED']


def fake(method, url, params=None, data=None, **kw):
    calls.append((method, url.split('/v1.0/')[-1], (data or {}).get('media_type') or (data or {}).get('creation_id') or (params or {}).get('fields'), (data or {}).get('video_url')))
    if url.endswith('/threads'):
        return {'id': 'c1'}
    if url.endswith('/threads_publish'):
        return {'id': 'p1'}
    return {'permalink': 'https://threads/p1'} if (params or {}).get('fields') == 'permalink' else {'status': state[0] if len(state) == 1 else state.pop(0)}


meta._call = fake
night, S._night = S._night, lambda: True
S._last[0] = 0.0
check(S.tick() == 0 and not calls, 'ночью ждём')
S._night = lambda: False
S._last[0] = 0.0
n = S.tick()
got = db.q1("SELECT meta->'out_shorts' AS m FROM k_episodes WHERE id = %s", (P + 'new',))['m']
check(n == 2 and got['short_1']['facebook']['id'] and got['short_1']['threads'] == {**got['short_1']['threads'], 'id': 'p1', 'url': 'https://threads/p1'} and 'short_3' not in got, 'первый открытый шортс вышел на обе площадки', got)
check(('POST', '20/threads', 'VIDEO', 'https://media.example/m/KEY/' + P + 'new/out/short_1.mp4') in calls and ('POST', '20/threads_publish', 'c1', None) in calls, 'Threads: видео по ссылке, публикация — когда обработано', calls)
check(len(notes) == 2 and all('Шортс 1' in x for x in notes) and any('Facebook' in x for x in notes) and any('Threads' in x for x in notes), 'о каждом выходе — короткое сообщение', notes)
S._last[0] = 0.0
check(S.tick() == 0 and len(D()) == 2, 'второй шортс ждёт два часа', D())
db.x("UPDATE k_episodes SET meta = jsonb_set(jsonb_set(meta, '{out_shorts,short_1,facebook,at}', to_jsonb((now() - interval '3 hours')::text)), '{out_shorts,short_1,threads,at}', to_jsonb((now() - interval '3 hours')::text)) WHERE id = %s", (P + 'new',))
notes.clear()


def boom(*a, **k):
    raise meta.MetaError('Meta не ответила')


meta._fb_chunked = boom
res = [S.tick(now=True) for _ in range(4)]
got = db.q1("SELECT meta->'out_shorts' AS m FROM k_episodes WHERE id = %s", (P + 'new',))['m']['short_3']
check(res == [1, 0, 0, 0] and got['threads'].get('id') == 'p1' and got['facebook']['tries'] == 3 and not got['facebook'].get('id'), 'Facebook не отвечает — Threads вышел, Facebook пробуем три раза', (res, got))
check(len([x for x in notes if x.startswith('⚠️')]) == 1 and D() == [], 'о неудаче — одно сообщение, дальше тишина', notes)
os.remove(os.path.join(config.MEDIA_DIR, P + 'new', 'out', 'short_2.mp4'))
cut(P + 'new', 2, 'public')
r = S.send({'eid': P + 'new', 'name': 'short_2', 'platform': 'threads', 'title': 'Шортс 2', 'tries': 0})
check(r['ok'] is False and 'файла шортса нет' in r['error'], 'файла уже нет — честная причина', r)
db.x('DELETE FROM studio_stats_cuts WHERE episode_id LIKE %s', (P + '%',))
db.x('DELETE FROM k_episodes WHERE id LIKE %s', (P + '%',))
db.x('DELETE FROM studio_directions WHERE id = %s', (DID,))
print('\nОШИБОК: %d' % fails if fails else '\nВсё ОК')
sys.exit(1 if fails else 0)
