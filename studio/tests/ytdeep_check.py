"""Глубокая статистика YouTube (08.12, этап 3): приём от n8n (CTR по дням, удержание, трафик), привязка видео к выпуску
(сам выпуск и шортс), сводка (CTR всего и за первую неделю, точки удержания, доли трафика), снимки на 1/7/30 день из истории
по дням, метки выпуска (обложка, время записи, сюжеты, рубрики, память, откуда сюжеты).
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/ytdeep_check.py"""
import datetime as dt, gzip, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from app import stats, ytdeep  # noqa: E402
from psycopg.types.json import Jsonb  # noqa: E402

fails = 0


def check(cond, msg):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg)
    fails += 0 if cond else 1


P = 'ytest-'
for t, c in (('k_episodes', 'id'), ('studio_stats_yt', 'episode_id'), ('studio_stats_daily', 'episode_id'), ('studio_stats_eps', 'episode_id')):
    db.x(f'DELETE FROM {t} WHERE {c} LIKE %s', (P + '%',))
db.x("DELETE FROM studio_stats_yt WHERE video_id LIKE 'VID%'")
fx = json.loads(gzip.open(os.path.join(HERE, 'fixtures', 'memory_scripts_0708.json.gz')).read())
S8 = fx['scripts'][1]
sid, eid = P + 's', P + 'r'
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, script, created_at) VALUES (%s, 'news', 'sources', 'used', %s, '2026-12-08 12:30+00')",
     (sid, Jsonb(S8['script'])))
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, youtube_id, meta, created_at) VALUES (%s, 'news', 'rec', 'published', 'VIDMAIN', %s, "
     "'2026-12-08 13:32+00')", (eid, Jsonb({'script_id': sid, 'yt_shorts': {'short_1': 'VIDSHORT'}, 'stats': {'total_ms': 1059000},
                                            'cover': {'at': '2026-12-08T14:00:00Z', 'template': 'quote', 'color': 'yellow', 'src': 'claude', 'level': 0},
                                            'shorts': [{'name': 'short_1'}], 'timeline': [{'s': 'published', 'at': '2026-12-08T14:48:00+00:00'}]})))
db.x("INSERT INTO studio_passports (script_id, workspace_id, direction_id, episode_id, status, data) VALUES (%s, 'main', 'news', %s, 'aired', %s) "
     "ON CONFLICT (script_id) DO UPDATE SET data = EXCLUDED.data", (sid, eid, Jsonb({'stories': [
         {'n': 1, 'title': 'Шатдаун в США и помощь Украине', 'rank': 1, 'memo': 'new', 'rubric': ''},
         {'n': 2, 'title': 'Новая атака на Винницу', 'rank': 2, 'memo': 'new', 'rubric': ''},
         {'n': 3, 'title': 'Коротко о вчерашнем', 'rank': 3, 'memo': 'dev', 'rubric': 'brief'}, {'n': 4, 'title': 'Итог', 'rank': 0}]})))

# 1. приём: CTR по дням (в том числе «процентом» и повтором дня), удержание, трафик; привязка шортса к выпуску
for day, imp, ctr in (('2026-12-08', 800, 0.05), ('2026-12-09', 1200, 6.0), ('2026-12-10', 400, 0.03), ('2026-12-20', 100, 0.02)):
    ytdeep.ingest({'kind': 'reach', 'video_id': 'VIDMAIN', 'day': day, 'impressions': imp, 'ctr': ctr, 'src': 'test'})
ytdeep.ingest({'kind': 'reach', 'video_id': 'VIDMAIN', 'day': '2026-12-10', 'impressions': 500, 'ctr': 0.04, 'src': 'fix'})   # исправленный отчёт
ytdeep.ingest({'kind': 'reach', 'video_id': 'VIDSHORT', 'day': '2026-12-09', 'impressions': 300, 'ctr': 0.1})
curve = [[round(i / 100, 2), round(1.0 - 0.006 * i - (0.15 if i > 30 else 0), 3), 0.5] for i in range(1, 101)]
ytdeep.ingest({'kind': 'retention', 'video_id': 'VIDMAIN', 'day': '2026-12-11', 'curve': curve, 'duration': 1059})
ytdeep.ingest({'kind': 'traffic', 'video_id': 'VIDMAIN', 'day': '2026-12-11',
               'sources': {'SUBSCRIBER': [30, 100.5], 'RELATED_VIDEO': [50, 150], 'EXT_URL': [20, 10]}})
rows = db.q("SELECT video_id, kind, day, episode_id, data FROM studio_stats_yt WHERE video_id LIKE 'VID%' ORDER BY day")
check(len(rows) == 7 and all(r['episode_id'] == eid for r in rows), 'записи: 7, все привязаны к выпуску (и шортс)')
d9 = next(r for r in rows if r['kind'] == 'reach' and r['day'] == dt.date(2026, 12, 9) and r['video_id'] == 'VIDMAIN')
check(d9['data']['ctr'] == 0.06, 'CTR «процентом» (6.0) → доля 0.06')
for bad in ({'kind': 'x', 'video_id': 'V'}, {'kind': 'status'}, {'kind': 'reach', 'video_id': ''}, {'kind': 'reach', 'video_id': 'VIDMAIN'},
            {'kind': 'retention', 'video_id': 'VIDMAIN', 'curve': []}):
    try:
        ytdeep.ingest(bad)
        check(False, 'кривая запись не должна приниматься: %s' % bad)
    except ValueError:
        pass
check(True, 'кривые записи отклоняются')

ytdeep.ingest({'kind': 'status', 'what': 'reach_test', 'ok': False, 'error': 'insufficient scopes', 'action': 'error'})
check(ytdeep.status().get('runs', {}).get('reach_test', {}).get('error') == 'insufficient scopes', 'статус сбора виден в deep_status')
db.x("DELETE FROM studio_settings WHERE key = 'ytdeep:reach_test'")

# 2. история по дням → снимки на 1/7/30 день
db.x("INSERT INTO studio_stats_eps (workspace_id, episode_id, direction_id, title, dests, created_at, published_at) VALUES "
     "('main', %s, 'news', 't', '{}'::jsonb, '2026-12-08 13:32+00', '2026-12-08 14:48+00')", (eid,))
for day, v in (('2026-12-09', 100), ('2026-12-10', 150), ('2026-12-15', 300), ('2026-12-16', 320)):
    db.x("INSERT INTO studio_stats_daily (workspace_id, day, episode_id, platform, views, likes, comments, extra) VALUES "
         "('main', %s, %s, 'youtube', %s, 1, 0, %s)", (day, eid, v, Jsonb({'avg_pct': 9.5, 'avg_s': 120, 'an_err': None})))
sn = ytdeep.snapshots(eid, dt.date(2026, 12, 8))
check(sn.get('d1', {}).get('youtube', {}).get('views') == 100 and sn['d7']['youtube']['views'] == 300 and 'd30' not in sn,
      'снимки: сутки 100, 7 дней 300, до 30 дней не дожил: %s' % {k: v['youtube']['views'] for k, v in sn.items()})
check(sn['d1']['youtube'].get('avg_pct') == 9.5 and 'an_err' not in sn['d1']['youtube'], 'в снимке — % досмотра, без служебных полей')

# 3. сводка
sm = ytdeep.summary(eid)
r = sm.get('reach') or {}
check(sm.get('video_id') == 'VIDMAIN' and r.get('impressions') == 2600 and r.get('days') == 4, 'CTR: главный ролик, показов 2600 за 4 дня: %s' % r)
check(abs(r['ctr'] - (800 * .05 + 1200 * .06 + 500 * .04 + 100 * .02) / 2600) < 1e-4, 'CTR — взвешенный по показам: %s' % r['ctr'])
check(r.get('week1', {}).get('impressions') == 2500, 'первая неделя — без 20.12: %s' % r.get('week1'))
rt = sm.get('retention') or {}
check(rt.get('at10') and rt['at10'] > rt['at50'] > rt['at90'] and abs(rt['steepest_at'] - 0.3) < 0.02 and rt.get('steepest_min'),
      'удержание: убывает, сильнее всего уходят на 30 %% (≈ %s мин)' % rt.get('steepest_min'))
check(sm.get('traffic', {}).get('share', {}).get('RELATED_VIDEO') == 0.5, 'трафик: доли источников')
check(set(sm.get('other_videos') or {}) == {'VIDSHORT'}, 'шортс — отдельно')
lb = sm.get('labels') or {}
check(lb.get('cover_template') == 'quote' and lb.get('cover_color') == 'yellow' and lb.get('recorded_hour') == 15 and lb.get('minutes') == 17.6,
      'метки: обложка, час записи, длина: %s' % {k: lb.get(k) for k in ('cover_template', 'cover_color', 'recorded_hour', 'minutes')})
check(lb.get('stories') == 3 and lb.get('memory') == {'new': 2, 'dev': 1} and lb.get('rubrics') == ['brief'] and lb.get('sources_mix'),
      'метки: сюжеты, память, рубрики, откуда сюжеты: %s' % lb.get('sources_mix'))

# 4. в истории для MCP
h = stats.history('news', 30)
check('deep' in h['episodes'].get(eid, {}) and h.get('deep_status', {}).get('reach', {}).get('videos', 0) >= 2, 'stats_history отдаёт «deep» и что собрано')

# 5. (09.12) страница «YouTube подробно»: кривая целиком, 30 секунд, сравнение с похожими, трафик по-русски, обложка, CTR по шаблонам
pg = ytdeep.page('news')
ep = next((e for e in pg.get('episodes') or [] if e['id'] == eid), {})
rt = ep.get('retention') or {}
check(ep.get('youtube_id') == 'VIDMAIN' and len(rt.get('curve') or []) == 100 and rt.get('duration') == 1059, 'страница: выпуск, кривая целиком (100 точек), длина ролика')
check(rt.get('at30s') is not None and rt['at30s'] > rt['at50'] and rt.get('rel_median') == 0.5, 'страница: «через 30 с» и сравнение с похожими по длине: %s' % rt.get('at30s'))
tl = (ep.get('traffic') or {}).get('list') or []
check([x['name'] for x in tl] == ['Похожие видео', 'Главная и подписки', 'Внешние сайты и соцсети'] and tl[0]['share'] == 0.5, 'страница: трафик по-русски, по убыванию')
lb = ep.get('labels') or {}
check(lb.get('cover_name') == 'Цитата' and lb.get('cover_hex') == '#FFD60A' and lb.get('cover_color_name') == 'жёлтый', 'страница: обложка — имя шаблона и цвет')
bt = pg.get('by_template') or []
check(len(bt) == 1 and bt[0]['template'] == 'quote' and bt[0]['impressions'] == 2500 and abs(bt[0]['ctr'] - 0.0528) < 1e-4,
      'CTR по шаблонам — за первую неделю у выпуска (как в таблице): %s' % bt)
check('curve' not in (ytdeep.summary(eid).get('retention') or {}), 'MCP-сводка без кривой целиком (коротко)')
# как идёт сбор: у направления без отчётов — по статусу n8n; есть отчёты — «приходят»
db.x("DELETE FROM studio_settings WHERE key IN ('ytdeep:reach_news', 'ytdeep:deep_news')")
check(ytdeep.collect_state('ytest-none')['ctr']['state'] == 'off', 'сбор: статуса нет — «не подключён»')
ytdeep.ingest({'kind': 'status', 'what': 'reach_news', 'ok': False, 'error': 'Request had insufficient authentication scopes.', 'action': 'error'})
check(ytdeep.collect_state('ytest-none')['ctr']['state'] == 'need_cred', 'сбор: «insufficient scopes» — ждёт вход')
ytdeep.ingest({'kind': 'status', 'what': 'reach_news', 'ok': True, 'action': 'create'})
s1 = ytdeep.status()['runs']['reach_news']
ytdeep.ingest({'kind': 'status', 'what': 'reach_news', 'ok': True, 'action': 'reports', 'job_id': 'J1'})
s2 = ytdeep.status()['runs']['reach_news']
cs = ytdeep.collect_state('ytest-none')['ctr']
check(cs['state'] == 'waiting' and s1.get('first_ok') and s2.get('first_ok') == s1['first_ok'], 'сбор: задание создано — «ждём отчёты», время первого успеха держится')
ytdeep.ingest({'kind': 'status', 'what': 'reach_news', 'ok': False, 'error': 'boom', 'action': 'error'})
check(ytdeep.status()['runs']['reach_news'].get('first_ok') == s1['first_ok'], 'сбор: ошибка потом — время первого успеха не теряется')
check(ytdeep.collect_state('news')['ctr']['state'] == 'ok', 'сбор: у новостей отчёты есть — «приходят»')
check(ytdeep.collect_state('news')['deep']['state'] == 'off', 'сбор удержания: статуса нет — «ещё не собирали»')
db.x("DELETE FROM studio_settings WHERE key IN ('ytdeep:reach_news', 'ytdeep:deep_news')")

for t, c in (('k_episodes', 'id'), ('studio_stats_yt', 'episode_id'), ('studio_stats_daily', 'episode_id'), ('studio_stats_eps', 'episode_id')):
    db.x(f'DELETE FROM {t} WHERE {c} LIKE %s', (P + '%',))
db.x("DELETE FROM studio_passports WHERE script_id = %s", (sid,))
db.pool.close()
print('\nИТОГ:', 'всё ок' if not fails else f'ошибок: {fails}')
sys.exit(1 if fails else 0)
