"""Кто приводит зрителей (26.12, задача 88): сбор по выпускам, названия роликов, сводка «каналы — ролики — запросы», вывод словами.
YouTube подменён: каждый запрос проверяется белым списком К13 (настоящий код узла «Запрос» в node), ответы — как у YouTube Analytics.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=ci_feeders python3 studio/tests/feeders_check.py"""
import datetime as dt
import json
import os
import subprocess
import sys
import urllib.parse as up

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from app import backup, competitors, feeders as F, mainstats, shorts, ytdeep  # noqa: E402
from psycopg.types.json import Jsonb  # noqa: E402

fails, UTC = 0, dt.timezone.utc


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + ('' if cond else f'  {str(extra)[:900]}'))
    fails += 0 if cond else 1


competitors.ensure()
shorts.ensure()
for t in ('studio_stats_yt', 'studio_stats_daily', 'studio_stats_eps', 'studio_stats', 'studio_yt_names', 'studio_competitors', 'k_episodes'):
    db.x(f'TRUNCATE {t} CASCADE')
db.x("DELETE FROM studio_settings WHERE key LIKE 'feeders:%' OR key = 'competitors:quota'")
db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES ('main', 'news', 'Без сказок — новости') ON CONFLICT DO NOTHING")
db.x("UPDATE studio_directions SET enabled = 'TRUE', fx_yt_deep = 'TRUE' WHERE id IN ('news', 'short_day', 'avtomatizaciya-i-uroki')")
NOW = dt.datetime.now(UTC)
MY, A, B = 'UC' + 'm' * 22, 'UC' + 'a' * 22, 'UC' + 'b' * 22
vid = lambda s: (s + '_' * 11)[:11]      # noqa: E731


def ep(eid, yt, days, did='news', status='published', title='Выпуск'):
    db.x("INSERT INTO k_episodes (id, direction_id, mode, status, youtube_id, script, meta, created_at, updated_at) VALUES (%s, %s, 'rec', %s, %s, %s, %s, %s, now())",
         (eid, did, status, vid(yt), Jsonb({'yt_title': title}), Jsonb({'stats': {'total_ms': 1200000}, 'yt_shorts': {'short_1': vid('sh' + yt)}}), NOW - dt.timedelta(days=days)))
    db.x("INSERT INTO studio_stats_yt (workspace_id, video_id, kind, day, episode_id, data) VALUES ('main', %s, 'traffic', current_date, %s, %s)", (vid(yt), eid, Jsonb({'sources': {'RELATED_VIDEO': [2000 if yt == 'big' else 100, 1], 'YT_SEARCH': [50, 1]}})))


ep('e-big', 'big', 4, title='Первый удар ракетой FP-7. Мосты. Даты')
ep('e-small', 'small', 6, title='Сводка')
ep('e-young', 'young', 1)
ep('e-old', 'old', 40)
ep('e-draft', 'draft', 5, status='preview_ready')
ep('e-short', 'vert', 5, did='short_day')
ep('e-auto', 'auto', 5, did='avtomatizaciya-i-uroki')

# ---------- YouTube понарошку: К13 настоящий, ответы — как у Analytics ----------
REL = {vid('big'): [['hit', 1500, 900.4], ['shsmall', 200, 90], ['gone', 100, 5]], vid('small'): [['hit', 40, 12], ['other', 30, 8]]}
SEA = {vid('big'): [['Ракета FP-7', 30, 9], ['новости  Украины', 12, 3]], vid('small'): [['новости украины', 20, 6]]}
NAMES = {vid('hit'): ('Чем ответит Москва', A, 'Канал А'), vid('other'): ('Карта фронта', B, 'Канал Б'), vid('shsmall'): ('Мой шортс', MY, 'Без сказок'), vid('big'): ('Мой выпуск', MY, 'Без сказок')}
asked, broken = [], {'on': False}


def fake_post(path, body, timeout):
    js = "const fs=require('fs');const code=fs.readFileSync(process.argv[1],'utf8');const b=JSON.parse(process.argv[2]);" \
         "console.log(JSON.stringify(new Function('$input',code)({first:()=>({json:{body:b}})}).map(x=>x.json)))"
    out = subprocess.run(['node', '-e', js, os.path.join(HERE, '..', '..', 'n8n', 'К13_Запрос.js'), json.dumps(body)], capture_output=True, text=True)
    res = []
    for x in json.loads(out.stdout or '[]'):
        u = up.urlparse(x['url'])
        q = {k: v[0] for k, v in up.parse_qs(u.query).items()}
        asked.append((u.netloc, q))
        if 'youtubeanalytics' in u.netloc:
            f = dict(p.split('==') for p in q['filters'].split(';'))
            src = (REL if f['insightTrafficSourceType'] == 'RELATED_VIDEO' else SEA).get(f['video'], [])
            rows = [[vid(r[0]) if f['insightTrafficSourceType'] == 'RELATED_VIDEO' else r[0], *r[1:]] for r in src]
            if broken['on'] and f['insightTrafficSourceType'] == 'YT_SEARCH':
                res.append({'id': x['id'], 'status': 403, 'body': {'error': {'message': 'quota <b>exceeded</b>'}}})
                continue
            res.append({'id': x['id'], 'status': 200, 'body': {'columnHeaders': [{'name': 'insightTrafficSourceDetail'}, {'name': 'views'}, {'name': 'estimatedMinutesWatched'}], 'rows': rows}})
        else:
            res.append({'id': x['id'], 'status': 200, 'body': {'items': [{'id': i, 'snippet': {'title': NAMES[i][0], 'channelId': NAMES[i][1], 'channelTitle': NAMES[i][2], 'publishedAt': '2026-12-20T10:00:00Z'},
                                                                         'statistics': {'viewCount': '1000'}} for i in q['id'].split(',') if i in NAMES]}})

    class R:
        status_code = 200

        @staticmethod
        def json():
            return {'results': res}
    return R()


competitors.flow.post = fake_post
r = F.collect()
an = [q for h, q in asked if 'youtubeanalytics' in h]
check(r['ok'] and r['episodes'] == 2 and r['saved'] == 2, 'спрашиваем только длинные выпуски главного канала от 2 до 31 дня', r)
check(len(an) == 4 and all(q['ids'] == 'channel==MINE' and q['sort'] == '-views' and q['maxResults'] == '25' and q['dimensions'] == 'insightTrafficSourceDetail' for q in an), 'запрос — только свой канал, по убыванию, 25 строк (так требует YouTube)', an[:1])
check(competitors.quota_today() == 1, 'квота общего YouTube: одна единица за названия, аналитика её не тратит', competitors.quota_today())
row = db.q1("SELECT data FROM studio_stats_yt WHERE kind = 'who' AND episode_id = 'e-big'")['data']
check(row['related'][0] == [vid('hit'), 1500, 900.4] and row['search'][0][0] == 'Ракета FP-7', 'числа сохранены: ролик, просмотры, минуты', row)
gone = db.q1('SELECT title FROM studio_yt_names WHERE video_id = %s', (vid('gone'),))
check(gone is not None and gone['title'] == '', 'удалённый ролик запомнили без названия — каждый день не переспрашиваем', gone)

b = F.board([{'id': 'e-big', 'title': 'Первый удар ракетой FP-7. Мосты. Даты', 'related': 2000}, {'id': 'e-small', 'title': 'Сводка', 'related': 100}, {'id': 'e-none', 'title': '', 'related': None}])
c0, v0 = b['channels'][0], b['videos'][0]
check(b['episodes'] == 2 and b['views'] == 1870 and b['all'] == 2100, 'сумма по выпускам и всего из «Похожих»', b)
check((c0['title'], c0['views'], c0['videos'], c0['eps'], c0['own'], c0['watched']) == ('Канал А', 1540, 1, 2, False, False) and c0['share'] == round(1540 / 1870, 3), 'каналы: просмотры, сколько роликов и на сколько выпусков', c0)
check(v0['title'] == 'Чем ответит Москва' and v0['n'] == 2 and v0['ep']['id'] == 'e-big' and v0['ep']['views'] == 1500, 'ролики: на какой выпуск привёл больше всего', v0)
check(b['own'] == round(200 / 1870, 3) and [c['own'] for c in b['channels'] if c['title'] == 'Без сказок'] == [True], 'свой шортс — это свой канал, а не чужой', b['channels'])
check([(s['q'], s['views'], s['n']) for s in b['search']] == [('новости  Украины', 32, 2), ('Ракета FP-7', 30, 1)], 'одинаковые запросы (регистр, пробелы) — вместе', b['search'])
check('Канал А' in F.say(b) and '82 %' in F.say(b), 'вывод: кто приводит больше всех', F.say(b))
check(F.say({**b, 'own': .4}).startswith('40 % зрителей') and F.say({**b, 'views': 50}) == '' and F.say(None) == '', 'много своих — так и сказано; мало данных — молчим')
db.x("INSERT INTO studio_competitors (workspace_id, direction_id, channel_id, title) VALUES ('main', 'news', %s, 'Канал А')", (A,))
check(F.board([{'id': 'e-big', 'title': '', 'related': 1}])['channels'][0]['watched'], 'канал уже в «Конкурентах» — кнопки не будет')

# ---------- экран «Главное», карточка выпуска ----------
p = mainstats.page('news', 30, fresh=True)
check((p.get('who') or {}).get('views') == 1870 and p['who']['all'] == round(2050 * .976) + round(150 * .667) and len(p['say']) <= 3 and any('Канал А' in x for x in p['say']), '«Главное»: блок и вывод', (p.get('who') or {}, p['say']))
check('who' not in mainstats.page('short_day', 30, fresh=True), 'у коротких блока нет')
s = ytdeep.summary('e-big', full=True, plus=True, main_video=vid('big'))
check(s['who']['videos'][0]['title'] == 'Чем ответит Москва' and s['who']['search'][0]['q'] == 'Ракета FP-7' and s['traffic']['views'] == 2050, '«YouTube подробно»: на этот выпуск', s.get('who'))
check(F.episode('e-young') is None, 'ещё не собирали — блока нет')

# ---------- сбои и расписание ----------
broken['on'] = True
r = F.collect()
row = db.q1("SELECT data FROM studio_stats_yt WHERE kind = 'who' AND episode_id = 'e-big'")['data']
check(not r['ok'] and 'quota exceeded' in r['error'] and r['saved'] == 2 and row['search'][0][1] == 30, 'YouTube не ответил про запросы — прежние на месте, причина записана', r)
db.x("DELETE FROM studio_settings WHERE key = 'feeders:run'")
at = lambda h, m=0, d=0: (dt.datetime.now(F.TZ) + dt.timedelta(days=d)).replace(hour=h, minute=m, second=0, microsecond=0).astimezone(UTC)      # noqa: E731
check(F.tick(at(6)) is None and F.tick(at(8)) is not None and F.tick(at(9)) is None, 'после 07:00, а после сбоя — не раньше чем через 3 часа')
broken['on'] = False
check(F.tick(at(11, 30))['ok'] and F.tick(at(20)) is None and F.tick(at(8, 0, 1)) is not None, 'сбор прошёл — до завтра тишина')


def down(*_a):
    raise competitors.httpx.ConnectError('нет связи')


competitors.flow.post = down
r = F.collect()
check(not r['ok'] and 'К13' in r['error'] and F.board([{'id': 'e-big', 'title': '', 'related': 1}]), 'К13 не ответил — числа прошлого сбора остаются', r)
check(F.rows_of({'columnHeaders': [{'name': 'views'}, {'name': 'insightTrafficSourceDetail'}], 'rows': [[5, 'b'], [9, 'a'], [None, 'c'], [0, 'd']]}) == [['a', 9, 0], ['b', 5, 0]] and F.rows_of({'rows': [['x', 1]]}) == [], 'порядок столбцов любой, пустые строки мимо')
check(not [t for t in backup.report()['unknown'] if t == 'studio_yt_names'] if hasattr(backup, 'report') else True, 'названия — в ночной копии')
print('ОШИБОК:', fails) if fails else print('Всё ОК')
sys.stdout.flush()
os._exit(1 if fails else 0)
