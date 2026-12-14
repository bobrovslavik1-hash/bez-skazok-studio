# Просмотры Facebook/Threads/Instagram не падают (14.12): Meta отдала 0 при живых лайках — ноль не затирает настоящее число,
# держится прежний максимум (studio_stats и история по дням), сырое число — в extra.views_api. YouTube пишется как пришло.
# База целиком стирается!
#   STUDIO_TEST_DSN='postgresql://postgres@/test_vh?host=/tmp&port=54329' python studio/tests/views_hold_check.py
import datetime as dt
import os
import sys

dsn = os.environ.get('STUDIO_TEST_DSN', '')
if 'test' not in dsn:
    sys.exit('Нужна тестовая база: STUDIO_TEST_DSN со словом test в адресе (база будет стёрта)')
os.environ['STUDIO_DB_DSN'] = dsn
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import db, stats  # noqa: E402
import psycopg  # noqa: E402

with psycopg.connect(dsn, autocommit=True) as c:
    c.execute('DROP SCHEMA public CASCADE; CREATE SCHEMA public;')
    c.execute(open(os.path.join(HERE, '..', '..', 'worker', 'schema.sql')).read())
db.init()

fails = 0


def check(cond, msg):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg)
    fails += 0 if cond else 1


def row(ep, pl):
    return db.q1("SELECT views, likes, extra FROM studio_stats WHERE episode_id = %s AND platform = %s", (ep, pl))


def day_views(ep, pl, day):
    r = db.q1("SELECT views FROM studio_stats_daily WHERE episode_id = %s AND platform = %s AND day = %s", (ep, pl, day))
    return r and r['views']


today = stats.today()
yday = today - dt.timedelta(days=1)

# вчера: настоящие числа
stats.ingest('ep1', 'threads', {'views': 10067, 'likes': 3, 'extra': {'err': ''}})
db.x("UPDATE studio_stats_daily SET day = %s WHERE episode_id = 'ep1'", (yday,))
# как было утром 14.12: Meta отдала 0 и он уже записан поверх (основная строка и строка за сегодня)
db.x("UPDATE studio_stats SET views = 0 WHERE episode_id = 'ep1'")
db.x("INSERT INTO studio_stats_daily (workspace_id, day, episode_id, platform, views, likes, comments, extra) "
     "SELECT workspace_id, %s, episode_id, platform, 0, likes, comments, extra FROM studio_stats WHERE episode_id = 'ep1'", (today,))

# следующий сбор: Meta снова 0 → возвращается прежний максимум из истории
stats.ingest('ep1', 'threads', {'views': 0, 'likes': 3, 'extra': {'err': ''}})
r = row('ep1', 'threads')
check(r['views'] == 10067, f'Threads: 0 от Meta не затирает 10 067 (в базе {r["views"]})')
check(r['extra'].get('views_api') == 0, f'Threads: сырое число Meta в extra.views_api ({r["extra"].get("views_api")})')
check(day_views('ep1', 'threads', today) == 10067, f'Threads: история за сегодня исправлена ({day_views("ep1", "threads", today)})')
check(r['likes'] == 3, 'Threads: лайки на месте')

# Meta снова отдаёт нормальные числа → растут, views_api сброшен
stats.ingest('ep1', 'threads', {'views': 10100, 'likes': 4})
r = row('ep1', 'threads')
check(r['views'] == 10100 and r['extra'].get('views_api') is None, f'Threads: рост принимается ({r["views"]}, views_api {r["extra"].get("views_api")})')

# меньше прежнего, но не ноль — тоже держим максимум
stats.ingest('ep1', 'threads', {'views': 9000})
check(row('ep1', 'threads')['views'] == 10100, 'Threads: просмотры не уменьшаются')

# площадка не ответила (None) — как раньше, старое число остаётся
stats.ingest('ep1', 'threads', {'views': None, 'likes': None, 'extra': {'err': 'Meta не отвечает'}})
check(row('ep1', 'threads')['views'] == 10100, 'Threads: пустой ответ не трогает число')

# Facebook — то же
stats.ingest('ep2', 'facebook', {'views': 18083, 'likes': 184, 'comments': 12})
stats.ingest('ep2', 'facebook', {'views': 0, 'likes': 184, 'comments': 12})
r = row('ep2', 'facebook')
check(r['views'] == 18083 and r['extra'].get('views_api') == 0, f'Facebook: 0 не затирает 18 083 ({r["views"]})')

# новый выпуск без истории — число как пришло, в том числе 0
stats.ingest('ep3', 'threads', {'views': 0, 'likes': 0})
check(row('ep3', 'threads')['views'] == 0, 'Threads: новый пост с 0 записывается как есть')

# YouTube не трогаем: К8 присылает как есть
stats.ingest('ep1', 'youtube', {'views': 100})
stats.ingest('ep1', 'youtube', {'views': 90})
check(row('ep1', 'youtube')['views'] == 90, 'YouTube: число как пришло')

# (14.12) итог направления: Threads отдельной цифрой (в «Пульте» и «Статистике» — «остальные | Threads»)
db.x("INSERT INTO studio_directions (id, name, enabled) VALUES ('news', 'Новости', 'TRUE') ON CONFLICT DO NOTHING")
db.x("""INSERT INTO k_episodes (id, direction_id, mode, status, youtube_id, script, meta, created_at) VALUES
 ('ep1', 'news', 'rec', 'published', 'Y1', '{"yt_title": "Выпуск один"}', '{"fb_video_id": "F1", "threads_post_id": "T1"}', now())""")
stats.ingest('ep1', 'facebook', {'views': 300})
g = next(x for x in stats.directions()['directions'] if x['id'] == 'news')
check(g['views_threads'] == 10100 and g['views'] == 10100 + 300 + 90, f'Направление: всего {g["views"]}, из них Threads {g["views_threads"]}')

print('ИТОГ: ВСЁ ОК' if not fails else f'ИТОГ: ОШИБОК {fails}')
sys.exit(1 if fails else 0)
