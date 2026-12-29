"""Facebook и Threads подробно (11.12, «Аналитик» шаг 6): video_insights (средний просмотр, минуты, досмотры, удержание строкой),
Threads shares отдельным запросом (не отдали — остальное цело), пустое не затирает старое, снимки 7-го дня видят новые поля,
без переключателя — лишних запросов нет. Meta подменена.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/social_deep_check.py"""
import datetime as dt, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from app import meta, stats, ytdeep  # noqa: E402

fails = 0


def check(cond, msg):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg)
    fails += 0 if cond else 1


calls = []
mode = {'ins': 'ok', 'shares': 'ok'}


def fake_call(method, url, params=None, data=None, **kw):
    p = dict(params or {})
    calls.append((url, p))
    if url.endswith('/video_insights'):
        if mode['ins'] == 'err':
            raise meta.MetaError('Meta ответила ошибкой: (#200) requires read_insights')
        if mode['ins'].startswith('reels'):   # 29.12: видео страницы — Reels, по прежним именам пусто
            if 'post_video_avg_time_watched' not in p.get('metric', ''):
                return {'data': [] if mode['ins'] != 'reels_none' else [{'name': 'total_video_avg_time_watched', 'values': [{'value': None}]}]}
            if mode['ins'] == 'reels_bad':
                raise meta.MetaError('Meta ответила ошибкой: (#100) invalid metric')
            if mode['ins'] == 'reels_empty':
                return {'data': []}
            return {'data': [{'name': 'post_video_avg_time_watched', 'values': [{'value': 21400}]}, {'name': 'post_video_view_time', 'values': [{'value': 1_200_000}]},
                             {'name': 'post_video_retention_graph', 'values': [{'value': {str(i): 100 - i * 2 for i in range(40)}}]}]}
        return {'data': [{'name': 'total_video_avg_time_watched', 'values': [{'value': 48500}]},
                         {'name': 'total_video_view_total_time', 'values': [{'value': 3_600_000}]},
                         {'name': 'total_video_complete_views', 'values': [{'value': 7}]},
                         {'name': 'total_video_retention_graph', 'values': [{'value': {str(i): round(1 - i * 0.02, 3) for i in range(40)}}]},
                         {'name': 'total_video_impressions', 'values': [{'value': 999}]}]}
    if '/v1.0/' in url and url.endswith('/insights'):
        if p.get('metric') == 'shares':
            if mode['shares'] == 'err':
                raise meta.MetaError('Meta ответила ошибкой: metric shares is not supported')
            return {'data': [{'name': 'shares', 'values': [{'value': 4}]}]}
        return {'data': [{'name': n, 'values': [{'value': v}]} for n, v in (('views', 900), ('likes', 12), ('replies', 3), ('reposts', 2), ('quotes', 1))]}
    if url.endswith('/conversation'):
        return {'data': [{'id': 'r1', 'username': 'anna'}]}
    if 'fields' in p:   # поля видео/поста Facebook
        f = p['fields']
        if f == 'views':
            return {'views': 1234}
        if f.startswith('post_id'):
            return {'post_id': 'PAGE_POST', 'from': {'id': 'PAGE'}}
        if f == 'shares':
            return {'shares': {'count': 5}}
        return {'likes': {'summary': {'total_count': 10}}, 'reactions': {'summary': {'total_count': 12}}, 'comments': {'summary': {'total_count': 2}}}
    raise meta.MetaError('unexpected ' + url)


meta._call = fake_call

# 1. Facebook: без переключателя — как раньше, без video_insights
s = stats._fb_stats('FBV', 'tok')
check(not any(u.endswith('/video_insights') for u, _ in calls) and s['views'] == 1234 and s['likes'] == 12, 'без «подробно» — как раньше, insights не спрашиваем')
calls.clear()
s = stats._fb_stats('FBV', 'tok', True)
ex = s['extra']
check(ex['avg_s'] == 48.5 and ex['watch_min'] == 60.0 and ex['complete'] == 7, 'video_insights: средний просмотр 48,5 с, 60 мин, 7 досмотров')
check(ex['ret50'] == 0.6 and ex['ret_graph'].startswith('1,0.98,0.96') and len(ex['ret_graph']) <= 300, 'удержание: середина 0,6, кривая строкой ≤300 знаков')
check('impressions' not in str(ex) and 'total_video_impressions' not in [m for u, p in calls for m in [p.get('metric', '')] if 'impressions' in m],
      'total_video_impressions не берём (Meta его убирает)')
mode['ins'] = 'err'
s2 = stats._fb_stats('FBV', 'tok', True)
check(s2['views'] == 1234 and 'avg_s' not in s2['extra'] and 'read_insights' in s2['extra']['ins_err'], 'нет права read_insights — числа выпуска целы, причина в extra')
for m in ('reels', 'reels_none'):
    mode['ins'] = m
    x = stats._fb_stats('FBV', 'tok', True)['extra']
    check(x['avg_s'] == 21.4 and x['watch_min'] == 20.0 and 'complete' not in x and x['ins_err'] == '', 'Reels: по прежним именам пусто — берём их именами (%s)' % m, )
    check(x['ret50'] == 0.6 and x['ret_graph'].startswith('1,0.98'), 'Reels: удержание в процентах → доли (%s)' % m)
mode['ins'] = 'reels_bad'
x = stats._fb_stats('FBV', 'tok', True)
check(x['views'] == 1234 and x['extra']['ins_err'].startswith('Reels: ') and 'avg_s' not in x['extra'], 'Reels: отказ — числа выпуска целы, причина видна')
mode['ins'] = 'reels_empty'
check('пустой' in stats._fb_stats('FBV', 'tok', True)['extra']['ins_err'], 'Reels: пусто и так — так и пишем')
mode['ins'] = 'ok'

# 2. Threads: shares отдельно; не отдали — остальное цело
t = stats._threads_stats('THP', 'tok', ['THP'], 'bez', True)
check(t['views'] == 900 and t['extra']['reposts'] == 2 and t['extra']['quotes'] == 1 and t['extra']['shares'] == 4 and t['comments'] == 1, 'Threads: просмотры, репосты, цитаты, пересылки, ответы людей')
mode['shares'] = 'err'
t2 = stats._threads_stats('THP', 'tok', ['THP'], 'bez', True)
check(t2['views'] == 900 and 'shares' not in t2['extra'], 'shares не отдали — остальное цело, пустое не пишем')
calls.clear()
stats._threads_stats('THP', 'tok', ['THP'], 'bez', False)
check(not any(p.get('metric') == 'shares' for _, p in calls), 'без «подробно» — shares не спрашиваем')

# 3. пустое не затирает старое; снимок 7-го дня видит новые поля
E = 'sdtest-e1'
db.x('DELETE FROM studio_stats WHERE episode_id = %s', (E,))
db.x('DELETE FROM studio_stats_daily WHERE episode_id = %s', (E,))
stats.ingest(E, 'facebook', s, early=False)
stats.ingest(E, 'facebook', s2, early=False)   # второй раз insights не пришли
x = db.q1("SELECT extra FROM studio_stats WHERE episode_id = %s AND platform = 'facebook'", (E,))['extra']
check(x.get('avg_s') == 48.5 and x.get('complete') == 7, 'второй сбор без insights не затёр время просмотра')
stats.ingest(E, 'threads', t, early=False)
stats.ingest(E, 'threads', t2, early=False)
x = db.q1("SELECT extra FROM studio_stats WHERE episode_id = %s AND platform = 'threads'", (E,))['extra']
check(x.get('shares') == 4 and x.get('reposts') == 2, 'Threads: пересылки не затёрты пустым')
pub = dt.date.today() - dt.timedelta(days=7)
snap = ytdeep.snapshots(E, pub)
d7 = (snap.get('d7') or {})
check(d7.get('facebook', {}).get('avg_s') == 48.5 and d7.get('facebook', {}).get('ret50') == 0.6 and d7.get('threads', {}).get('quotes') == 1,
      'снимок 7-го дня: время Facebook, удержание, цитаты Threads')
db.x('DELETE FROM studio_stats WHERE episode_id = %s', (E,))
db.x('DELETE FROM studio_stats_daily WHERE episode_id = %s', (E,))
print('\nВСЁ ОК' if not fails else f'\nОШИБОК: {fails}')
sys.exit(1 if fails else 0)
