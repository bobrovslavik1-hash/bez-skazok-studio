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
# 02.01.27: у выпуска 23.12 нарезку показали чаще, чем сам выпуск, и история статистики брала её обложку (10,6 % вместо 2,8 %) и «удержания нет»
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, youtube_id, meta, created_at) VALUES (%s, 'news', 'rec', 'published', 'VIDLONG2', %s, '2026-12-23 13:00+00')",
     (P + 'loud', Jsonb({'yt_shorts': {'short_1': 'VIDLOUD'}})))
ytdeep.ingest({'kind': 'reach', 'video_id': 'VIDLOUD', 'day': '2026-12-23', 'impressions': 9000, 'ctr': 0.106})
s2 = ytdeep.summary(P + 'loud')
check(s2.get('video_id') == 'VIDLONG2' and s2['reach'] is None and s2['retention'] is None and set(s2['other_videos']) == {'VIDLOUD'}, 'о самом выпуске данных нет — «нет данных», а не числа нарезки: %s' % s2.get('reach'))
ytdeep.ingest({'kind': 'reach', 'video_id': 'VIDLONG2', 'day': '2026-12-23', 'impressions': 4000, 'ctr': 0.028})
s2 = ytdeep.summary(P + 'loud')
check(s2['video_id'] == 'VIDLONG2' and s2['reach']['ctr'] == .028 and ytdeep.video_of(P + 'loud') == 'VIDLONG2' and ytdeep.video_of('такого-нет') == '', 'главный ролик — сам выпуск, даже если нарезку показали чаще: %s' % s2['reach'])
db.x('DELETE FROM k_episodes WHERE id = %s', (P + 'loud',))
db.x("DELETE FROM studio_stats_yt WHERE video_id IN ('VIDLOUD', 'VIDLONG2')")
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

# 6. (10.12, «Аналитик», шаг 4) удержание подробно: 5 значений в точке, секунды, горячие места, сюжеты, «голые» куски, речь, признаки
from app import monthpack, retplus  # noqa: E402
D2, eid2, sid2 = 'ytest-dir', P + 'r2', P + 's2'
db.x('DELETE FROM studio_directions WHERE id = %s', (D2,))
db.x("INSERT INTO studio_directions (workspace_id, id, name, fx_yt_deep, fx_retention_plus) VALUES ('main', %s, 'Тест удержания', 'TRUE', 'TRUE')", (D2,))
DUR = 1800   # 30 минут → точка каждые 18 с
crv = []
for i in range(1, 101):      # 30.12 (задача 101): число точки — сколько дошло до НАЧАЛА куска, а время у неё — конец куска, как отдаёт YouTube
    j = i - 1
    r = 1.0 - 0.004 * j - (0.12 if j >= 1 else 0) - (0.04 if j >= 2 else 0) - (0.06 if j >= 35 else 0) + (0.03 if j >= 70 else 0)
    st = 0.3 if i == 80 else 0.002
    sp = 0.05 if i == 55 else 0.004
    crv.append([round(i / 100, 2), round(r, 4), 0.62, st, sp])
crv[10][2] = None   # пустое «относительно» в середине — не ломает точку
org = [[x[0], round(x[1] + 0.01, 4), 0.6] for x in crv]
ytdeep.ingest({'kind': 'retention', 'video_id': 'VIDP', 'day': '2026-12-11', 'curve': crv, 'organic': org, 'duration': DUR, 'episode_id': eid2})
row = db.q1("SELECT data FROM studio_stats_yt WHERE video_id = 'VIDP' AND kind = 'retention'")
c0 = row['data']['curve']
check(len(c0) == 100 and len(c0[54]) == 5 and c0[54][4] == 0.05 and c0[10][2] is None and c0[10][3] == 0.002 and len(row['data']['organic']) == 100,
      'приём: 5 значений в точке, пустое в середине — None, кривая без рекламы')
ytdeep.ingest({'kind': 'retention', 'video_id': 'VIDOLD', 'day': '2026-12-11', 'curve': [[0.5, 0.4], [1, 0.1, None]], 'episode_id': 'x'})
check(db.q1("SELECT data FROM studio_stats_yt WHERE video_id = 'VIDOLD'")['data']['curve'] == [[0.5, 0.4], [1.0, 0.1]], 'старые точки [x, r] — как были')
db.x("DELETE FROM studio_stats_yt WHERE video_id = 'VIDOLD'")
# выпуск: вклейка «Радар» 4 с на 5:00 (её время — без вклеек; слова, вставки, паразиты — уже с вклейками, остановки К9 — без), главы, паспорт, речь
words, t = [], 0.0
hook = 'Шатдаун в США остановит помощь Украине через 4 дня почему так ?'.split()
k = 0
while t < 1790:
    w = hook[k] if k < len(hook) else ('слово' if k % 7 else 'ну')
    words.append([int(t * 1000), int((t + 0.35) * 1000), w])
    t += 0.4
    k += 1
ins = [{'at_ms': 5000, 'dur_ms': 6000, 'kind': 'photo', 'label': 'Капитолий'}]
x = 20.0
while x < 1780:
    if not (380 <= x <= 470):   # «голый» кусок: 380–470 с без вклеек → на YouTube 384–474 с
        ins.append({'at_ms': int(x * 1000), 'dur_ms': 7000, 'kind': 'screenshot' if int(x) % 2 else 'photo', 'label': 'вставка %d' % int(x)})
    x += 15
ins.append({'at_ms': 40000, 'dur_ms': 3000, 'kind': 'chapter', 'heading': 'Шатдаун'})
edl = {'gaps': [{'at_ms': 300000, 'dur_ms': 4000}], 'inserts': ins, 'words': words, 'keep': [{'in_ms': 0, 'out_ms': 1790000}]}
chapters_text = '0:00 Вступление\n0:40 Шатдаун в США и помощь Украине\n5:00 Новая атака на Винницу\n12:00 Коротко о вчерашнем\n20:00 Итог'
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, youtube_id, edl, meta, created_at) VALUES (%s, %s, 'rec', 'published', 'VIDP', %s, %s, "
     "'2026-12-09 13:00+00')", (eid2, D2, Jsonb(edl), Jsonb({'script_id': sid2, 'chapters_text': chapters_text, 'stats': {'total_ms': 1790000},
                                                           'timeline': [{'s': 'published', 'at': '2026-12-09T14:00:00+00:00'}]})))
db.x("INSERT INTO studio_passports (script_id, workspace_id, direction_id, episode_id, status, data) VALUES (%s, 'main', %s, %s, 'aired', %s) "
     "ON CONFLICT (script_id) DO UPDATE SET data = EXCLUDED.data", (sid2, D2, eid2, Jsonb({'stories': [
         {'n': 1, 'title': 'Шатдаун в США и помощь Украине', 'rank': 1, 'memo': 'new'},
         {'n': 2, 'title': 'Новая атака на Винницу', 'rank': 2, 'memo': 'dev'},
         {'n': 3, 'title': 'Коротко о вчерашнем', 'rank': 3, 'memo': 'rep'}]})))
db.x("DELETE FROM studio_speech WHERE episode_id = %s", (eid2,))
db.x("INSERT INTO studio_speech (episode_id, direction_id, data) VALUES (%s, %s, %s)", (eid2, D2, Jsonb({
    'fillers': {'n': 2, 'at': [{'ms': 620000, 'w': 'ну'}, {'ms': 1500000, 'w': 'вот'}]},
    'stumbles': {'n': 1, 'at': [{'ms': 615000, 'text': 'пре президент'}]},
    'stops': {'n': 1, 'total_s': 6, 'long': 1, 'top': [{'ms': 614000, 's': 4.5, 'kind': 'cut', 'before': 'и вот', 'after': 'дальше'}]}})))
d = ytdeep.detail(eid2)
pts = d.get('points') or []
check(d.get('duration') == DUR and d.get('step_s') == 18 and len(pts) == 100 and pts[0]['sec'] == 0 and pts[1]['sec'] == 18 and pts[-1]['sec'] == 1782,
      'точки с секундами: 0:00, 0:18 … 29:42 (шаг %s с)' % d.get('step_s'))
check(pts[54].get('sp') == 0.05 and pts[79].get('st') == 0.3 and pts[0].get('org') and d['has'] == {'started': True, 'organic': True, 'rel': True},
      'в точке: начали, бросили, без рекламы')
check([h['t'] for h in d['hook']] == ['0:36', '0:54', '1:12'] or [h['t'] for h in d['hook']] == ['0:18', '0:36', '0:54'], 'крючок — точки 1–3: %s' % d['hook'])
hs = d.get('hotspots') or {}
dr = hs.get('drops') or []
check(dr and dr[0]['n'] == 35 and dr[0]['t'] == '10:30' and dr[0]['from_t'] == '10:12', 'резкое падение между 10:12 и 10:30: %s' % [(h['n'], h['t']) for h in dr])
check(dr[0].get('chapter') == 'Новая атака на Винницу' and dr[0]['speech'] == {'fillers': 1, 'stumbles': 1, 'pause_s': 4.5},
      'у падения: глава и речь (паразит, запинка, пауза 4,5 с — остановке К9 прибавлена вклейка): %s' % dr[0].get('speech'))
check(len(dr) <= 5 and 'phrase' in dr[0] and 'insert' in dr[0], 'падений не больше 5, есть фраза и что на экране')
check([h['n'] for h in hs.get('rises') or []][:1] == [70] and [h['n'] for h in hs.get('stopped') or []][:1] == [54]
      and [h['n'] for h in hs.get('started') or []][:1] == [79], 'рост (пересмотр) на 70-й, бросают на 55-й, перематывают на 80-ю')
check(d.get('drops_speech', {}).get('fillers', 0) >= 1, 'речь в местах резкого ухода посчитана')
ch = d.get('chapters') or []
check([c['title'] for c in ch] == ['Вступление', 'Шатдаун в США и помощь Украине', 'Новая атака на Винницу', 'Коротко о вчерашнем', 'Итог'],
      'сюжеты на кривой — по главам')
vin = ch[2]
check(vin['loss_pp_min'] > ch[3]['loss_pp_min'] and vin.get('memo') == 'dev' and vin.get('rank') == 2 and vin.get('wpm'),
      'у Винницы потеря в минуту больше (там падение), паспорт (развитие) и темп: %s/%s' % (vin['loss_pp_min'], ch[3]['loss_pp_min']))
check(vin.get('accel_t'), 'с какой минуты сюжета уход ускоряется: %s' % vin.get('accel_t'))
check(d.get('strongest') and d['strongest']['title'] != 'Новая атака на Винницу', 'сильнейший сюжет и что после него: %s' % d.get('strongest'))
br = d.get('bare') or []
check(any(370 <= b['sec'] <= 395 and b['len_s'] >= 90 for b in br), '«голый» кусок 6:12–8:05 найден: %s' % [(b['t'], b['len_s']) for b in br])
f = d.get('features') or {}
check(f.get('intro_s') == 40 and f.get('first_insert_s') == 5 and 3 < f.get('inserts_per_min', 0) < 5 and 0 < f.get('host_share', 0) < 0.6,
      'признаки: вступление 40 с, первая вставка 5 с, вставок в минуту, доля ведущего: %s' % {k: f.get(k) for k in ('intro_s', 'first_insert_s', 'inserts_per_min', 'host_share', 'avg_shot_s')})
check(f.get('story_med_s') and f.get('story_max_s') == 600 and f.get('wpm') and f.get('pauses_s') == 6 and f.get('hook3'),
      'признаки: сюжеты, слов в минуту, паузы, крючок')
check(set(f.get('hook_kind') or []) == {'главная новость', 'цифра', 'вопрос'}, 'что в крючке: %s' % f.get('hook_kind'))
check([h['sec'] for h in ytdeep.hotspots(eid2)] == sorted(h['sec'] for k in hs for h in hs[k]), 'hotspots() — все горячие места по порядку (для шага 5)')
pg = ytdeep.page(D2)
e2 = next((e for e in pg.get('episodes') or [] if e['id'] == eid2), {})
check(pg['direction'].get('plus') is True and len((e2.get('detail') or {}).get('points') or []) == 100, 'страница: «Удержание подробно» — все точки')
# пакет: признаки и группы
it = {'row': db.q1('SELECT * FROM k_episodes WHERE id = %s', (eid2,)), 'dests': {'youtube': {'id': 'VIDP'}}}
o = monthpack._one(it, {}, 'main', True)
check(o.get('f_intro_s') == 40 and o.get('ret_hook3') and o.get('f_mem_rep') == round(1 / 3, 2) and o.get('hook_kind') and o.get('drops_fillers') is not None
      and o.get('hotspots') and o.get('ret_chapters'), 'пакет: признаки выпуска, доли памяти, горячие места')
g = monthpack._group([o], lambda e: e.get('hook_kind'), 'крючок')
check({x['key'] for x in g} == {'главная новость', 'цифра', 'вопрос'} and 'ret_hook3' in g[0]['median'], 'группа «что в крючке» с медианой точки 3')
db.x("UPDATE studio_directions SET fx_retention_plus = 'FALSE' WHERE id = %s", (D2,))
o = monthpack._one(it, {}, 'main', False)
check('f_intro_s' not in o and 'detail' not in next((e for e in ytdeep.page(D2)['episodes'] if e['id'] == eid2), {}), 'выключено — без признаков и подробностей')
db.x('DELETE FROM studio_directions WHERE id = %s', (D2,))
db.x("DELETE FROM studio_speech WHERE episode_id = %s", (eid2,))
db.x("DELETE FROM studio_passports WHERE script_id = %s", (sid2,))
db.x("DELETE FROM studio_stats_yt WHERE video_id = 'VIDP'")
check(retplus.mmss(3725) == '1:02:05' and retplus.Timeline({'gaps': [{'at_ms': 10000, 'dur_ms': 2000}]}).raw(11) is None, 'время: часы, внутри вклейки')

for t, c in (('k_episodes', 'id'), ('studio_stats_yt', 'episode_id'), ('studio_stats_daily', 'episode_id'), ('studio_stats_eps', 'episode_id')):
    db.x(f'DELETE FROM {t} WHERE {c} LIKE %s', (P + '%',))
db.x("DELETE FROM studio_passports WHERE script_id = %s", (sid,))
db.pool.close()
print('\nИТОГ:', 'всё ок' if not fails else f'ошибок: {fails}')
sys.exit(1 if fails else 0)
