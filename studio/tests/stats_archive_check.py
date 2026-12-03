# Проверка архива статистики (03.12): удалённый выпуск остаётся в «Статистике», числа дальше принимаются. База целиком стирается!
#   STUDIO_TEST_DSN='postgresql://postgres@/postgres?host=/tmp/pgtest&port=55432' python studio/tests/stats_archive_check.py
import os, sys
dsn = os.environ.get('STUDIO_TEST_DSN', '')
if 'test' not in dsn:
    sys.exit('Нужна тестовая база: STUDIO_TEST_DSN со словом test в адресе (база будет стёрта)')
os.environ['STUDIO_DB_DSN'] = dsn
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import db, stats, services
import psycopg
with psycopg.connect(dsn, autocommit=True) as c:
    c.execute('DROP SCHEMA public CASCADE; CREATE SCHEMA public;')
    c.execute(open(os.path.join(HERE, '..', '..', 'worker', 'schema.sql')).read())
db.init()
services.httpx.post = lambda *a, **k: None  # сервер монтажа подменён
db.x("INSERT INTO studio_directions (id, name, enabled) VALUES ('news', 'Новости', 'TRUE')")
db.x("""INSERT INTO k_episodes (id, direction_id, mode, status, youtube_id, script, meta, created_at) VALUES
 ('ep1', 'news', 'rec', 'published', 'Y1', '{"yt_title": "Выпуск один"}', '{"fb_video_id": "F1", "tg_post": {"message_id": 7, "url": "https://t.me/x/7"}}', now() - interval '2 day'),
 ('ep2', 'news', 'rec', 'published', 'Y2', '{"yt_title": "Выпуск два"}', '{}', now())""")
stats.ingest('ep1', 'youtube', {'views': 30, 'likes': 2}); stats.ingest('ep1', 'facebook', {'views': 290})
stats.remember(stats._live('main'))
before = stats.by_direction('news')
assert {e['title'] for e in before['episodes']} == {'Выпуск два', 'Выпуск один'}, before
r = services.delete_episode('ep1', 'test'); print('удалён:', r['title'])
assert not db.q1("SELECT 1 FROM k_episodes WHERE id = 'ep1'")
after = stats.by_direction('news')
e1 = next(e for e in after['episodes'] if e['title'] == 'Выпуск один')
yt = next(p for p in e1['platforms'] if p['platform'] == 'youtube')
assert yt['views'] == 30 and yt['url'] == 'https://youtu.be/Y1', yt
assert {p['platform'] for p in e1['platforms']} == {'youtube', 'facebook', 'telegram'}
d = stats.directions()['directions'][0]
assert d['episodes_n'] == 2 and d['views'] == 320, d
print('после удаления в статистике:', d['episodes_n'], 'выпуска,', d['views'], 'просмотров')
stats.ingest('ep1', 'youtube', {'views': 45})  # К8 продолжает присылать числа
assert next(p for p in next(e for e in stats.by_direction('news')['episodes'] if e['id'] == 'ep1')['platforms'] if p['platform'] == 'youtube')['views'] == 45
# удаление без предварительного архива (выпуск опубликован, но сбор ещё не шёл) — тоже запоминается
services.delete_episode('ep2', 'test')
assert len(stats.by_direction('news')['episodes']) == 2
# К8: список роликов для сбора включает удалённые
k8 = db.q(open(os.path.join(HERE, 'k8_query.sql')).read())
assert {r['youtube_id'] for r in k8} == {'Y1', 'Y2'}, k8
# живой выпуск важнее архива (без дублей)
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, youtube_id, script, created_at) VALUES ('ep2', 'news', 'rec', 'published', 'Y2', '{\"yt_title\": \"Выпуск два (новый)\"}', now())")
eps = stats.by_direction('news')['episodes']
assert len(eps) == 2 and any(e['title'] == 'Выпуск два (новый)' for e in eps), eps
print('ИТОГ: ВСЁ ОК')
