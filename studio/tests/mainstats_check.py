"""Статистика · «Главное» (25.12, задача 85): восемь чисел за 7 / 30 дней против такого же отрезка, выводы, лучшие и худшие; короткие — свои восемь.
На выдуманных выпусках: медианы сверяются с ручным подсчётом; мало выпусков — сравнения нет; нет данных — так и сказано, ноль не подставляем.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=ci_mainstats python3 studio/tests/mainstats_check.py"""
import datetime as dt
import os
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from app import mainstats as ms, monthpack, shorts  # noqa: E402
from psycopg.types.json import Jsonb  # noqa: E402

fails = 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + ('' if cond else f'  {str(extra)[:900]}'))
    fails += 0 if cond else 1


from app import cuts as _cuts, peers as _peers  # noqa: E402
_cuts.ensure()
_peers.ensure()
for t in ('studio_stats_yt', 'studio_stats_daily', 'studio_stats_eps', 'studio_stats', 'studio_stats_early', 'studio_stats_cuts', 'studio_stats_cuts_daily', 'k_episodes'):
    db.x(f'TRUNCATE {t} CASCADE')
shorts.ensure()
db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES ('main', 'news', 'Без сказок — новости') ON CONFLICT DO NOTHING")
db.x("UPDATE studio_directions SET enabled = 'TRUE' WHERE id IN ('news', 'short_day')")
TZ, T = monthpack.TZ, monthpack.today()


def add(ago, hour, yt1, yt7, fb7=300, did='news', avg_s=200, pct=16.0, at30=.8, subs=1, ctr=None, react=3, com=1, dur=1300):
    pub = T - dt.timedelta(days=ago)
    at = dt.datetime(pub.year, pub.month, pub.day, hour, 10, tzinfo=TZ)
    eid, vert = f'ms-{did[:2]}-{ago:03d}', did == 'short_day'
    meta = {'stats': {'total_ms': dur * 1000}, 'fb_video_id': 'F' + eid, 'timeline': [{'s': 'published', 'at': at.isoformat()}], **({'v_result': {'duration': dur}} if vert else {})}
    db.x("INSERT INTO k_episodes (id, direction_id, mode, status, youtube_id, script, meta, created_at, updated_at) VALUES (%s, %s, %s, 'published', %s, %s, %s, %s, %s)",
         (eid, did, 'vrec' if vert else 'rec', 'Y' + eid, Jsonb({'yt_title': f'Выпуск {ago} дней назад'}), Jsonb(meta), at - dt.timedelta(hours=1), at))
    db.x('UPDATE k_episodes SET meta = %s, updated_at = %s WHERE id = %s', (Jsonb(meta), at, eid))
    for p, v, ex in (('youtube', yt7 or yt1, {'avg_s': avg_s, 'avg_pct': pct, 'subs': subs}), ('facebook', fb7, {'avg_s': dur / 2})):
        db.x("INSERT INTO studio_stats (workspace_id, episode_id, platform, views, likes, comments, extra) VALUES ('main', %s, %s, %s, %s, %s, %s) "
             "ON CONFLICT DO NOTHING", (eid, p, v, react if p == 'facebook' else 0, com if p == 'facebook' else 0, Jsonb(ex)))
    for age, y, f in ((1, yt1, fb7 // 2), (7, yt7, fb7)):
        if ago >= age and y is not None:
            for p, v, ex in (('youtube', y, {'avg_s': avg_s, 'avg_pct': pct, 'subs': subs} if age == 7 else {}), ('facebook', f, {})):
                db.x("INSERT INTO studio_stats_daily (workspace_id, day, episode_id, platform, views, extra) VALUES ('main', %s, %s, %s, %s, %s)", (pub + dt.timedelta(days=age), eid, p, v, Jsonb(ex)))
    if at30:
        curve = [[round(i / 100, 2), round(max(at30 - .03 * i, .05), 4)] for i in range(0, 101)]
        db.x("INSERT INTO studio_stats_yt (workspace_id, video_id, kind, day, episode_id, data) VALUES ('main', %s, 'retention', %s, %s, %s), ('main', %s, 'traffic', %s, %s, %s)",
             ('Y' + eid, pub, eid, Jsonb({'curve': curve, 'duration': dur}), 'Y' + eid, pub, eid, Jsonb({'sources': {'RELATED_VIDEO': [80, 1], 'YT_SEARCH': [15, 1], 'EXT_URL': [5, 1]}})))
    if ctr:
        db.x("INSERT INTO studio_stats_yt (workspace_id, video_id, kind, day, episode_id, data) VALUES ('main', %s, 'reach', %s, %s, %s)", ('Y' + eid, pub, eid, Jsonb({'impressions': 1000, 'ctr': ctr})))


# ---------- пусто ----------
r = ms.page('news', 30, fresh=True)
check(r['episodes'] == 0 and r['say'] == [] and all(m['v'] in (None, '0 из 30') for m in r['metrics']), 'выпусков нет — ни нулей, ни выводов', r)
check([d['id'] for d in r['dirs']][:2] == ['news', 'short_day'], 'кнопки: длинные, сразу за ними короткие', r['dirs'])

# ---------- длинные: 8 за последние 30 дней (днём сильнее, вечером слабее), 4 — за 30 дней до них ----------
CUR = {2: (16, 100, None), 5: (17, 90, None), 8: (16, 200, 900), 10: (20, 30, 300), 13: (16, 220, 1000), 16: (21, 20, 280), 20: (15, 260, 1100), 25: (19, 40, 320)}
PREV = {33: (16, 80, 400), 38: (17, 90, 500), 44: (20, 10, 200), 50: (16, 70, 450)}
for a, (h, y1, y7) in CUR.items():
    add(a, h, y1, y7, avg_s=200 + a, subs=2)
for a, (h, y1, y7) in PREV.items():
    add(a, h, y1, y7, avg_s=150, at30=.7)
r = ms.page('news', 30, fresh=True)
by = {m['key']: m for m in r['metrics']}
check(len(r['metrics']) == 8 and r['episodes'] == 8 and r['before'] == 4, 'восемь чисел; 8 выпусков против 4', (len(r['metrics']), r['episodes'], r['before']))
want, was = st.median([v[2] for v in CUR.values() if v[2]]), st.median([v[2] for v in PREV.values()])
check(by['views']['v'] == want and by['views']['n'] == 6 and by['views']['chg'] == round((want / was - 1) * 100), 'просмотры на 7-й день: медиана, без выпусков моложе недели, рост против прошлых 30 дней', by['views'])
check(by['watch']['v'] == st.median([200 + a for a in CUR]) and by['watch']['unit'] == 'sec' and '16 % выпуска' in by['watch']['sub'], 'сколько смотрят — секундами', by['watch'])
check(by['at30']['pp'] and by['at30']['chg'] == 10.0 and 'через 2 минуты' in by['at30']['sub'], 'удержание: разница в процентных пунктах', by['at30'])
check(by['ctr']['v'] is None and 'вход Google' in by['ctr']['sub'], 'CTR нет — сказано, что сделать', by['ctr'])
check(by['subs']['v'] == 16 and 'на 1000' in by['subs']['sub'], 'подписки — сумма за период', by['subs'])
check(by['traffic']['v'] == 'Похожие видео 80 %' and 'Поиск YouTube 15 %' in by['traffic']['sub'], 'откуда приходят', by['traffic'])
check(by['time']['v'] == 'До 18:00' and 'днём' in by['time']['sub'], 'время: днём лучше', by['time'])
check(by['days']['v'] == '8 из 30' and by['days']['sub'] == 'пропущено 22', 'дни с выпуском', by['days'])
check(len(r['say']) == 3 and r['say'][0].startswith('Просмотры выросли в ') and any('до 18:00' in x for x in r['say']) and any('2-й минуте' in x for x in r['say']), 'три вывода: рост, время, где уходят', (r['say'], by['at30']))
check([x['v'] for x in r['best']] == [1100, 1000, 900] and [x['v'] for x in r['worst']] == [280, 300, 320] and r['best'][0]['x'] == round(1100 / want, 1), 'лучшие и худшие, во сколько раз от обычного', (r['best'], r['worst']))
r7 = ms.page('news', 7, fresh=True)
b7 = {m['key']: m for m in r7['metrics']}
check(r7['age'] == 'd1' and b7['views']['label'] == 'Просмотры за первые сутки' and b7['views']['v'] == 95 and b7['views']['chg'] is None, '7 дней: по первым суткам; два выпуска — сравнения нет', b7['views'])
check([x['v'] for x in r7['all']] == [100, 90] and not r7['best'], 'мало выпусков — просто список', r7['all'])
add(3, 16, 110, None, ctr=.05)
check({m['key']: m for m in ms.page('news', 7, fresh=True)['metrics']}['ctr']['v'] == 5.0, 'CTR пришёл — виден')
check(ms.page('news', 7)['episodes'] == 3 and ms.page('news', 99)['window'] == 30, 'кэш; чужое число дней — 30')

# ---------- короткие ----------
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, script) VALUES ('short-reh', 'short_day', 'sources', 'script_ready', %s), ('short-new', 'short_day', 'sources', 'script_ready', %s)",
     (Jsonb({'title': 'Репетиция', 'v': {'rehearsal': True}}), Jsonb({'title': 'Сегодняшний короткий'})))
r = ms.page('short_day', 30, fresh=True)
check(r['vertical'] and r['episodes'] == 0 and r['next']['id'] == 'short-new', 'коротких ещё не было — показан сегодняшний сценарий, не репетиция', r.get('next'))
for a in (3, 9, 11, 15):
    add(a, 17, 50 * a, 100 * a if a >= 7 else None, fb7=1000, did='short_day', pct=60 + a, dur=170, react=20, com=8)
r = ms.page('short_day', 30, fresh=True)
by = {m['key']: m for m in r['metrics']}
check(len(r['metrics']) == 8 and [m['key'] for m in r['metrics']] == ['views', 'pct', 'react', 'coms', 'subs', 'clicks', 'd1', 'days'], 'у коротких свои восемь чисел', list(by))
check(by['views']['v'] == st.median([1900, 2100, 2500]) and 'Facebook 1,0 тыс.' in by['views']['sub'], 'просмотры коротких — все площадки, кроме Threads', by['views'])
check(by['pct']['v'] == st.median([63, 69, 71, 75]) and 'Facebook 50 %' in by['pct']['sub'], 'досмотр: YouTube и Facebook', by['pct'])
check(by['coms']['v'] and 'у длинных' in by['coms']['sub'] and by['clicks']['v'] is None and 'выключен' in by['clicks']['sub'], 'комментарии против длинных; переходы не считаются — сказано', (by['coms'], by['clicks']))
check(any('Досматривают' in x for x in r['say']) and any('Без короткого' in x for x in r['say']), 'выводы коротких', r['say'])

# ---------- длинные, короткие и нарезки вместе (29.12, cuts.py) ----------
from app import cuts, stats  # noqa: E402
D0, D1 = T - dt.timedelta(days=29), T
LONG = [e for e in db.q("SELECT id, meta FROM k_episodes WHERE direction_id = 'news' ORDER BY created_at DESC") if e['id'] in {x['id'] for x in ms._rows('news', D0, 'main')}]
r0 = ms.together(D0, D1)
nl, ns = (db.q1("SELECT count(*) AS n, coalesce(sum(s.views), 0)::int AS v, coalesce(sum(s.comments), 0)::int AS c FROM k_episodes e JOIN studio_stats s ON s.episode_id = e.id "
                "WHERE e.direction_id = %s AND e.id = ANY(%s)", (d, [x['id'] for x in ms._rows(d, D0, 'main')])) for d in ('news', 'short_day'))
R = {x['key']: x for x in r0['rows']}
check(R['long']['views'] == nl['v'] and R['short']['views'] == ns['v'] and R['all']['views'] == nl['v'] + ns['v'] and R['all']['comments'] == nl['c'] + ns['c'], 'вместе: длинные плюс короткие, YouTube и Facebook',
      (R['long'], nl, R['short'], ns))
check(R['cuts']['n'] == 0 and r0['closed'] == 0 and r0['cut_median'] is None and len(r0['days']) == len({x['day'] for d in ('news', 'short_day') for x in ms._rows(d, D0, 'main')}), 'нарезок ещё нет — нули, дни — по выпускам', r0['days'][:1])
a, b = LONG[0], LONG[1]
for e, sh in ((a, {'short_1': 'CutA1', 'short_2': 'CutA2', 'short_3': 'CutA3'}), (b, {'short_1': 'CutB1'})):
    m_ = dict(e['meta'], yt_shorts=sh, shorts=[{'name': 'short_1', 'title': 'Первая'}, {'name': 'short_2', 'title': 'Мнение', 'opinion': True}, {'name': 'short_3', 'title': 'Третья'}], threads_post_id='T1')
    db.x('UPDATE k_episodes SET meta = %s WHERE id = %s', (Jsonb(m_), e['id']))
db.x("INSERT INTO studio_stats (workspace_id, episode_id, platform, views, likes) VALUES ('main', %s, 'threads', 5000, 7) ON CONFLICT DO NOTHING", (a['id'],))
for eid, item, age, v in ((a['id'], 'short_1', 600, 900), (a['id'], 'short_1', 1470, 1500), (a['id'], 'short_3', 1470, 1), (b['id'], 'short_1', 1440, 1700), (a['id'], 'short_2', 300, 40)):
    db.x("INSERT INTO studio_stats_early (workspace_id, episode_id, platform, item, age_min, views, likes, comments) VALUES ('main', %s, 'youtube_short', %s, %s, %s, 2, 1) ON CONFLICT DO NOTHING", (eid, item, age, v))
got = {c['item']: c for c in cuts.for_episodes([dict(id=a['id'], meta=dict(a['meta'], yt_shorts={'short_1': 'CutA1', 'short_2': 'CutA2', 'short_3': 'CutA3'}, shorts=[{'name': 'short_2', 'title': 'Мнение', 'opinion': True}]))])[a['id']]}
check(got['short_1']['views'] == 1500 and got['short_1']['closed'] is False and got['short_3']['closed'] is True and got['short_2']['closed'] is None and got['short_2']['opinion'], 'К8 ещё не прислал — берём последний замер первых суток; закрыта — видно', got)
r1 = ms.together(D0, D1)
R1 = {x['key']: x for x in r1['rows']}
check(R1['cuts'] | {} and (R1['cuts']['n'], R1['cuts']['views'], R1['cuts']['comments'], r1['closed']) == (4, 1500 + 1 + 1700 + 40, 4, 1), 'нарезки в сумме: четыре, одна закрыта', R1['cuts'])
check(R1['all']['views'] == R['all']['views'] + 3241 and r1['threads'] == 5000 and R1['long']['views'] == R['long']['views'], 'Threads — отдельно, в просмотры роликов не входит', (R1['all'], r1['threads']))
for vid, eid, item, v, pr in (('CutA1', a['id'], 'short_1', 2100, 'public'), ('CutA2', a['id'], 'short_2', 800, 'public'), ('CutA3', a['id'], 'short_3', 0, 'private'), ('CutB1', b['id'], 'short_1', 1650, 'unlisted')):
    cuts.ingest({'video_id': vid, 'episode_id': eid, 'item': item, 'views': v, 'likes': 10, 'comments': 3, 'privacy': pr, 'seconds': 'PT1M2S', 'title': 'Нарезка ' + vid, 'extra': {'avg_pct': 61.5, 'subs': 2}})
cuts.ingest({'video_id': 'CutA1', 'episode_id': a['id'], 'item': 'short_1', 'views': 0, 'likes': None, 'privacy': ''})      # закрыли на минуту: ноль и пустое прежнего не затирают
r2 = ms.together(D0, D1)
R2 = {x['key']: x for x in r2['rows']}
check((R2['cuts']['views'], R2['cuts']['likes'], R2['cuts']['comments'], R2['cuts']['subs'], r2['closed']) == (2100 + 800 + 0 + 1650, 40, 12, 8, 2), 'числа К8 главнее ранних; не «для всех» — закрыта', (R2['cuts'], r2['closed']))
c_ = db.q1("SELECT * FROM studio_stats_cuts WHERE video_id = 'CutA1'")
check(c_['views'] == 2100 and c_['seconds'] == 62 and c_['privacy'] == 'public' and c_['title'] == 'Нарезка CutA1' and db.q1("SELECT count(*) AS n FROM studio_stats_cuts_daily WHERE video_id = 'CutA1'")['n'] == 1, 'нарезка: длина, доступ, история по дням', c_)
check(cuts.first_day([a['id'], b['id']]) == [1500, 1700] and cuts.summary(cuts.for_episodes([dict(id=a['id'], meta={})])[a['id']])['median'] == 1450, 'первые сутки — только открытые; медиана открытых', cuts.first_day([a['id'], b['id']]))
d_ = next(x for x in r2['days'] if x['long']['n'] and x['cuts']['n'] == 3)
check(d_['all']['views'] == d_['long']['views'] + d_['short']['views'] + 2900, 'по дням: длинный, короткий, нарезки, вместе', d_)
check(any('Больше всего просмотров дают' in x for x in r2['say']), 'вывод словами', r2['say'])
pg = ms.page('news', 30, fresh=True)
check(pg['together']['rows'][3]['key'] == 'all' and ms.page('short_day', 30, fresh=True)['together']['rows'][3]['views'] == pg['together']['rows'][3]['views'], '«Вместе» — и на длинных, и на коротких')
try:
    cuts.ingest({'video_id': 'x'})
    check(False, 'нарезка без выпуска — отказ')
except ValueError as e:
    check('episode_id' in str(e), 'нарезка без выпуска — отказ')
from app import meta as _meta  # noqa: E402
db.set_setting(_meta.ckey('facebook', 'news'), {'page_id': 'P', 'pages': [{'id': 'P', 'enc': 'x'}]})
check(stats._conn_dir('short_day', 'facebook') == 'news' and stats._conn_dir('news', 'facebook') == 'news', 'Facebook коротких забираем подключением новостей', stats._conn_dir('short_day', 'facebook'))
db.set_setting(_meta.ckey('facebook', 'short_day'), {'page_id': 'Q', 'pages': [{'id': 'Q', 'enc': 'x'}]})
check(stats._conn_dir('short_day', 'facebook') == 'short_day', 'своё подключение у коротких — главнее')
db.x("DELETE FROM studio_settings WHERE key IN (%s, %s)", (_meta.ckey('facebook', 'news'), _meta.ckey('facebook', 'short_day')))

# ---------- чем открыт выпуск (25.12): сводка ударов или событие; время — только когда темы днём и вечером одинаковые ----------
S, E = monthpack.OPEN_KINDS
REAL = {S: ['Киев: два дня ударов и день траура', 'Ночная атака: ракеты, баллистика, погибшие', 'Чернигов: удар по торговому центру', 'Днепропетровщина: дрон убил учительницу во время онлайн-урока',
            'Киев: баллистика по остановке, 7 погибших', 'Сутки ударов: 12 погибших, 73 раненых', 'Запорожье: 6 погибших и 782 удара за сутки', 'Киев: 2 погибших за сутки до перемирия'],
        E: ['Взрыв в ядерном центре в Сарове', 'Взрыв в Сарове и американский самолёт для поиска радиации', 'Шатдаун в США и помощь Украине', 'Герасимов: «до Запорожья меньше двух километров»',
            'Взрыв в центре Киева: теракт, среди погибших может быть генерал', 'Крупнейший обмен пленными начался', 'Крымский мост: поражена железнодорожная часть',
            'Первый боевой удар украинской баллистики FP-7', 'Финляндия сбила российскую крылатую ракету Х-101', 'Перемирие: Краматорск без света в первый же день']}
bad = [(t, monthpack.open_kind(t)) for k, xs in REAL.items() for t in xs if monthpack.open_kind(t) != k]
check(not bad and monthpack.open_kind('') is None and monthpack.open_kind(None) is None, 'чем открыт выпуск: 18 заголовков декабря', bad)
row = lambda kind, hour, v: {'open': kind, 'hour': hour, 'd7': {'youtube': v}, 'at120': None}      # noqa: E731
mix = [row(E, 16, v) for v in (1466, 2150, 961, 1271, 238, 676)] + [row(E, 19, 121), row(S, 16, 219)] + [row(S, 19, v) for v in (1068, 428, 185, 472, 68)]
o_, t_ = ms._open(mix, 'd7'), ms._time(mix, 'd7')
check(o_ and o_['v'] == 'Похоже, с события' and .05 < o_['p'] <= .2 and o_['event'] == 961 and o_['strike'] == 323.5 and 'сводка ударов' in o_['sub'], 'событие против сводки: медианы', o_)
check(t_ and t_['v'] == 'Пока непонятно' and 'темы' in t_['sub'] and t_['x'] == 0, 'днём события, вечером сводки — про время вывода нет', t_)
say = ms._say(False, mix, [], {'views': {'chg': None}, 'at30': {'v': None}}, 'd7', 0, 30)
check(len(say) == 1 and say[0].startswith('Похоже, но пока не точно: выпуски, которые открывает событие, набирают в 3 раза больше'), 'вывод словами — про начало, а не про час, и с оговоркой', say)
# 02.01.27: настоящие выпуски 03–25.12. Экран писал «до 18:00 набирают в 3,1 раза больше: 571 днём, 185 вечером» — а внутри одного вида вечер даже сильнее
dec = [row(S, h, v) for h, v in ((20, 1068), (18, 428), (20, 185), (18, 472), (16, 219), (19, 68), (15, 451), (16, 196))] + \
      [row(E, h, v) for h, v in ((19, 121), (17, 1466), (16, 2150), (16, 961), (16, 1271), (16, 238), (17, 691), (17, 6200), (17, 197), (15, 153))]
t_, say = ms._time(dec, 'd7'), ms._say(False, dec, [], {'views': {'chg': None}, 'at30': {'v': None}}, 'd7', 0, 30)
check(t_['v'] == 'Пока непонятно' and t_['x'] == 0 and t_['p'] > .5 and t_['sub'] == 'сводка ударов: 219 днём, 428 вечером — может быть случайность' and not any('18:00' in x for x in say),
      'час выхода — только внутри одного вида выпуска и не на случайности', (t_, say))
strong = [row(E, 16, v) for v in (900, 1000, 1100, 1200, 950)] + [row(S, 19, v) for v in (100, 120, 90, 110, 130)]
check(ms._open(strong, 'd7')['v'] == 'С события' and ms._say(False, strong, [], {'views': {'chg': None}, 'at30': {'v': None}}, 'd7', 0, 30)[0].startswith('Выпуски, которые открывает событие, набирают'), 'разница не случайная — говорим прямо')
fair = [row(k, h, v) for k in (S, E) for h, v in ((16, 900), (16, 1000), (16, 1100), (19, 300), (19, 310), (19, 320))]
check(ms._time(fair, 'd7')['v'] == 'До 18:00' and ms._open(fair, 'd7')['v'] == 'Без разницы', 'темы одинаковые — сравнение времени честное', (ms._time(fair, 'd7'), ms._open(fair, 'd7')))
check(ms._open(mix[:7], 'd7') is None, 'сводок меньше трёх — сравнения нет')
from app import ytdeep  # noqa: E402
c = [[0.01, 1.0], [0.02, .8], [0.03, .7], [0.5, .2], [1.0, .1]]
check(ytdeep.starts(c)[:2] == [[0.0, 1.0], [0.01, .8]] and ytdeep.starts(ytdeep.starts(c)) == ytdeep.starts(c) and ytdeep.at_second(c, 1000, 15) == .75 and ytdeep.at_second(c, 1000, 20) == .7 and ytdeep.at_second(c, 1000, 5) == .9 and ytdeep.at_second(c, 1000, 1500) is None and ytdeep.at_second([], 1000, 5) is None,
      'удержание на секунде — между точками кривой; число точки — сколько дошло до начала куска', [ytdeep.at_second(c, 1000, x) for x in (15, 20, 5, 1500)])

# ---------- месяц и подключение ----------
m = T.strftime('%Y-%m')
r = ms.month('news', m)
check(r['from'] == m + '-01' and r['to'] == T.isoformat() and r['age'] == 'd7', 'месяц: до сегодняшнего дня', (r['from'], r['to']))
try:
    ms.month('news', '2026-13')
    check(False, 'плохой месяц — понятная ошибка')
except ValueError as e:
    check('Месяц' in str(e), 'плохой месяц — понятная ошибка')
check(ms._times(3.14) == 'в 3,1 раза' and ms._times(2) == 'в 2 раза' and ms._times(5) == 'в 5 раз' and ms._times(12.3) == 'в 12 раз' and ms._fmt(1234) == '1,2 тыс.', 'слова: «в 3,1 раза», «в 5 раз», «1,2 тыс.»',
      (ms._times(3.14), ms._times(2), ms._times(5), ms._times(12.3)))
from app import main, mcp_server  # noqa: E402
check(any(getattr(x, 'path', '') == '/api/mainstats' for x in getattr(main.app, 'inner', main.app).routes) and hasattr(mcp_server, 'stats_main'), 'адрес в Студии и инструмент коннектора')
db.close()
print('ИТОГ:', 'всё прошло' if not fails else f'ошибок {fails}')
sys.exit(1 if fails else 0)
