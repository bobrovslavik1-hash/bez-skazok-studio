"""Статистика · «20 выпусков» (29.12, задача 99): длинные выпуски двадцатками по порядку выхода — числа, сравнение с прошлой двадцаткой, выводы словами.
На выдуманных выпусках: каждое число сверяется с ручным подсчётом; мало выпусков — сравнения нет; нет данных — ноль не подставляем.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=ci_twenty python3 studio/tests/twenty_check.py"""
import datetime as dt
import json
import os
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from app import cuts, monthpack, twenty as tw  # noqa: E402
from psycopg.types.json import Jsonb  # noqa: E402

fails = 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + ('' if cond else f'  {str(extra)[:900]}'))
    fails += 0 if cond else 1


cuts.ensure()
for t in ('studio_stats_yt', 'studio_stats_daily', 'studio_stats_eps', 'studio_stats', 'studio_stats_cuts', 'studio_stats_cuts_daily', 'studio_passports', 'studio_costs', 'k_episodes'):
    db.x(f'TRUNCATE {t} CASCADE')
db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES ('main', 'news', 'Без сказок — новости') ON CONFLICT DO NOTHING")
TZ, T = monthpack.TZ, monthpack.today()

# ---------- пусто ----------
r = tw.page('news', fresh=True)
check(r['total'] == 0 and r['no'] == 1 and r['eps'] == [] and r['metrics'] == [] and r['text'] is None, 'выпусков нет — пустая первая двадцатка, без ошибок', r)

# ---------- 24 выпуска, по одному в день: первые 20 — полная двадцатка, ещё 4 — вторая ----------
EP = []


def add(i, yt1, yt7, yt, fb, at60, event=True, avg=200, subs=1, usd=1.0, young=False):
    """i — номер с единицы; просмотры YouTube за сутки, неделю и сейчас, Facebook, доля зрителей через минуту."""
    ago = 60 - i if not young else 24 - i
    pub = T - dt.timedelta(days=ago)
    at = dt.datetime(pub.year, pub.month, pub.day, 17, 5, tzinfo=TZ)
    eid, sid, dur = f'tw-{i:02d}', f'tw-s{i:02d}', 1200
    meta = {'stats': {'total_ms': dur * 1000}, 'fb_video_id': 'F' + eid, 'threads_post_id': 'T' + eid, 'script_id': sid, 'timeline': [{'s': 'published', 'at': at.isoformat()}],
            'yt_shorts': {'short_1': f'C{i}a', 'short_2': f'C{i}b'}, 'shorts': [{'name': 'short_1', 'title': 'Первая'}, {'name': 'short_2', 'title': 'Вторая'}]}
    db.x("INSERT INTO k_episodes (id, direction_id, mode, status, youtube_id, script, meta, created_at, updated_at) VALUES (%s, 'news', 'rec', 'published', %s, %s, %s, %s, %s)",
         (eid, 'Y' + eid, Jsonb({'yt_title': f'Выпуск {i}'}), Jsonb(meta), at - dt.timedelta(hours=1), at))
    db.x('UPDATE k_episodes SET meta = %s, updated_at = %s WHERE id = %s', (Jsonb(meta), at, eid))
    db.x("INSERT INTO studio_passports (script_id, workspace_id, direction_id, data) VALUES (%s, 'main', 'news', %s)",
         (sid, Jsonb({'stories': [{'rank': 1, 'title': 'Первый боевой удар украинской баллистики' if event else 'Сутки ударов: 12 погибших, 73 раненых'}]})))
    for p, v, ex, c in (('youtube', yt, {'avg_s': avg, 'subs': subs, 'watch_min': yt * 3}, 2), ('facebook', fb, {'watch_min': fb / 2}, 1), ('threads', 5000 + i, {}, 4)):
        db.x("INSERT INTO studio_stats (workspace_id, episode_id, platform, views, likes, comments, extra) VALUES ('main', %s, %s, %s, 0, %s, %s)", (eid, p, v, c, Jsonb(ex)))
    for age, y in ((1, yt1), (7, yt7)):
        if ago >= age:
            for p, v in (('youtube', y), ('facebook', fb)):
                db.x("INSERT INTO studio_stats_daily (workspace_id, day, episode_id, platform, views, extra) VALUES ('main', %s, %s, %s, %s, %s)", (pub + dt.timedelta(days=age), eid, p, v, Jsonb({'avg_s': 200 + age} if p == 'youtube' else {})))
    # кривая, как её отдаёт YouTube: 100 точек, точка — КОНЕЦ куска в 1 % ролика (12 с), а число — сколько дошло до его начала.
    # До начала шестого куска (60-я секунда) доходят ровно at60, дальше по прямой вниз до 5 %
    got = lambda k: round(1 - (1 - at60) * k / 5 if k <= 5 else max(.05, at60 - (k - 5) * .01), 4)      # noqa: E731
    curve = [[round(k / 100, 2), got(k - 1)] for k in range(1, 101)]
    db.x("INSERT INTO studio_stats_yt (workspace_id, video_id, kind, day, episode_id, data) VALUES ('main', %s, 'retention', %s, %s, %s)", ('Y' + eid, pub, eid, Jsonb({'curve': curve, 'duration': dur})))
    db.x("INSERT INTO studio_costs (execution_id, node, run_index, at, episode_id, model, usd) VALUES (%s, 'x', 0, %s, %s, 'm', %s)", (eid, at, sid, usd))
    for k, item, v, pr in ((0, 'short_1', 1000 + i, 'public'), (1, 'short_2', 3, 'private' if i <= 15 else 'public')):
        cuts.ingest({'video_id': f'C{i}{"ab"[k]}', 'episode_id': eid, 'item': item, 'views': v, 'likes': 1, 'comments': 1, 'privacy': pr, 'title': f'Нарезка {i}{"ab"[k]} #shorts #украина',
                     'extra': {'avg_pct': 60 + k, 'subs': 1, 'watch_min': 30}})
    EP.append({'i': i, 'yt1': yt1, 'yt7': yt7, 'yt': yt, 'fb': fb, 'at60': at60, 'event': event, 'avg': avg, 'subs': subs, 'usd': usd})


for i in range(1, 21):      # чем больше осталось через минуту, тем больше просмотров; первые десять сильнее вторых
    a = .66 - i * .01
    add(i, 300 - i * 10, 2100 - i * 100, 4200 - i * 200, 300 + i, round(a, 2), event=i % 2 == 1, avg=260 - i * 5, subs=3 if i <= 5 else 1, usd=.8 if i <= 10 else 1.2)
one = [e for e in EP]
r = tw.page('news', fresh=True)
check((r['no'], r['a'], r['b'], r['n'], r['full'], r['total'], len(r['blocks'])) == (1, 1, 20, 20, True, 20, 1), 'ровно двадцать: одна полная двадцатка', {k: r[k] for k in ('no', 'a', 'b', 'n', 'full', 'total', 'blocks')})
M = {m['key']: m for m in r['metrics']}
sy, sf = sum(e['yt'] for e in one), sum(e['fb'] for e in one)
check(len(M) == 8 and M['views']['v'] == sy + sf and M['views']['chg'] is None, 'просмотры длинных: YouTube и Facebook, без Threads; прошлой двадцатки нет — сравнения нет', M['views'])
check(M['hours']['v'] == int((sy * 3 + sf / 2) / 60) and M['subs']['v'] == sum(e['subs'] for e in one) and 'на 1000' in M['subs']['sub'], 'часы и подписки', (M['hours'], M['subs']))
check(M['d1']['v'] == st.median([e['yt1'] for e in one]) and round(M['at60']['v'], 2) == round(st.median([e['at60'] for e in one]) * 100, 2) and M['at60']['pp'], 'медианы: первые сутки, через минуту', (M['d1'], M['at60']))
check(tw._left([[0, 1], [.05, .6], [1, .1]], 1200, 60) == .6 and tw._left([[.05, 1], [.1, .6], [1, .1]], 1200, 60) == .6 and tw._left([[.01, 1], [1, .1]], 80, 60) is None,
      'точка кривой — конец куска: сдвигаем один раз; ролик короче полутора минут — без «через минуту»')
check(M['usd']['v'] == '$1,00' and M['cuts']['v'] == sum(1000 + i + 3 for i in range(1, 21)) and M['cuts']['sub'] == 'открыто 25 из 40', 'цена выпуска и нарезки', (M['usd'], M['cuts']))
W = {x['key']: x for x in r['who']}
check(W['yt']['views'] == sy and W['yt']['per1000'] == round(1000 * W['yt']['subs'] / sy, 1) and W['fb']['per1000'] is None and W['cuts']['hours'] == 20 and W['cuts']['subs'] == 40, 'кто что принёс', r['who'])
g = r['minute']
top = sorted(one, key=lambda e: -e['at60'])
check(g and [x['n'] for x in g['rows']] == [6, 8, 6] and g['rows'][0]['v'] == st.median([e['yt7'] for e in top[:6]]) and (g['rows'][0]['lo'], g['rows'][0]['hi']) == (60, 65) and g['rho'] == 1 and g['level'] == 'уверенно',
      'первая минута: три группы, связь полная', g)
o = r['open']
check(o['event'] == st.median([e['yt7'] for e in one if e['event']]) and o['strike'] == st.median([e['yt7'] for e in one if not e['event']]) and o['n_event'] == 10, 'событие против сводки ударов', o)
Hv = {x['name']: x for x in r['halves']}
check(Hv['Первые сутки, YouTube']['a'] == st.median([e['yt1'] for e in one[:10]]) and Hv['Первые сутки, YouTube']['dir'] == -1 and Hv['Первые сутки, Facebook']['dir'] == 0, 'первые десять против вторых: упало — видно, разница 3 % — «так же»', r['halves'])
check(Hv['Смотрят в среднем'] == {'name': 'Смотрят в среднем', 'unit': 'sec', 'a': 207.0, 'b': 207.0, 'dir': 0}, 'средний просмотр — на 7-й день, а не сегодняшний (в нём старые выпуски впереди)', Hv.get('Смотрят в среднем'))
check(Hv['Открыто шортсов']['a'] == '10 из 20' and Hv['Открыто шортсов']['b'] == '15 из 20' and Hv['Цена выпуска, $'] == {'name': 'Цена выпуска, $', 'unit': 'usd', 'a': .8, 'b': 1.2, 'dir': None}, 'открытые шортсы по половинам; цена без оценки', r['halves'])
c = r['cuts']
check(c['open'] == 25 and c['median'] == int(st.median([1000 + i for i in range(1, 21)] + [3] * 5)) and c['best'][0]['v'] == 1020 and c['best'][0]['title'] == 'Нарезка 20a' and len(c['best']) == 5 and len(c['low']) == 3, 'шортсы: лучшие и слабые, заголовок без хэштегов', c)
check([e['no'] for e in r['eps']] == list(range(1, 21)) and r['eps'][0]['title'] == 'Выпуск 1' and r['eps'][4]['th'] == 5005 and r['eps'][0]['open'] == 'событие', 'все двадцать — по порядку выхода', r['eps'][:2])

same = tw._minute([{'at60': a, 'yt_d7': v} for a, v in zip([.62, .58, .553, .549, .547, .52, .50, .48, .44], range(900, 0, -100))])
check([(x['lo'], x['hi'], x['n']) for x in same['rows']] == [(55, 62, 5), (52, 52, 1), (44, 50, 3)], 'одинаковые на вид доли не делятся между группами', same)

# ---------- вторая двадцатка началась ----------
for i in range(21, 25):
    add(i, 500, 3000, 3000, 400, .7, young=True)
r = tw.page('news', fresh=True)
check(r['no'] == 1 and [(b['a'], b['n'], b['full']) for b in r['blocks']] == [(1, 20, True), (21, 4, False)], 'по умолчанию — последняя полная; вторая идёт', r['blocks'])
r2 = tw.page('news', 2, fresh=True)
M2 = {m['key']: m for m in r2['metrics']}
check(r2['n'] == 4 and [e['no'] for e in r2['eps']] == [21, 22, 23, 24] and M2['views']['chg'] is None and M2['d1']['chg'] == round((500 / st.median([e['yt1'] for e in one]) - 1) * 100), 'неполная: суммы не сравниваем, медианы — можно', (M2['views'], M2['d1']))
check(r2['minute'] is None and r2['halves'] == [] and r2['open'] is None and len(r2['cuts']['best']) == 8 and r2['cuts']['low'] == [], 'мало выпусков — ни групп, ни половин; нарезки — одним списком', (r2['minute'], r2['halves'], r2['cuts']))
for bad in (3, -1):
    try:
        tw.page('news', bad, fresh=True)
        check(False, f'двадцатки {bad} нет — понятная ошибка')
    except LookupError as e:
        check('ещё нет' in str(e), f'двадцатки {bad} нет — понятная ошибка')

# ---------- полная вторая: суммы сравниваются ----------
db.x("DELETE FROM k_episodes WHERE id = ANY(%s)", ([f'tw-{i:02d}' for i in range(21, 25)],))
db.x("DELETE FROM studio_stats_eps WHERE episode_id = ANY(%s)", ([f'tw-{i:02d}' for i in range(21, 25)],))
for t in ('studio_stats', 'studio_stats_daily', 'studio_stats_yt', 'studio_stats_cuts'):
    db.x(f'DELETE FROM {t} WHERE episode_id = ANY(%s)', ([f'tw-{i:02d}' for i in range(21, 25)],))
db.x("DELETE FROM studio_passports WHERE script_id = ANY(%s)", ([f'tw-s{i:02d}' for i in range(21, 25)],))
db.x("DELETE FROM studio_costs WHERE episode_id = ANY(%s)", ([f'tw-s{i:02d}' for i in range(21, 25)],))
EP[:] = one
for i in range(21, 41):
    add(i, 500, 3000, 6000, 400, .7)
r2 = tw.page('news', fresh=True)
M2 = {m['key']: m for m in r2['metrics']}
check(r2['no'] == 2 and r2['full'] and M2['views']['chg'] == round((20 * 6400 / (sy + sf) - 1) * 100) and M2['at60']['chg'] == round(70 - st.median([e['at60'] for e in one]) * 100, 1), 'вторая полная — открывается сама и сравнивается с первой', (r2['no'], M2['views'], M2['at60']))

# ---------- выводы словами ----------
T1 = {'title': 'Первые 20', 'at': '2026-12-29', 'items': [{'fact': 'Через минуту остаются 58 из 100', 'means': 'Это слабее обычного', 'do': 'Начинать с события', 'level': 'уверенно'}, {'fact': 'Час выхода\nне важен'}],
      'now': [{'text': 'Назвать страницу', 'who': 'ты'}, 'Ударения'], 'test': ['Открывать событием'], 'unknown': 'Нажатия на обложки'}
check(tw.save('news', 1, json.dumps(T1, ensure_ascii=False)) == {'ok': True, 'direction': 'news', 'no': 1, 'items': 2}, 'выводы записаны')
x = tw.page('news', 1)['text']
check(x['items'][0]['do'] == 'Начинать с события' and x['items'][1] == {'fact': 'Час выхода не важен', 'means': '', 'do': '', 'level': ''} and x['now'] == [{'text': 'Назвать страницу', 'who': 'ты'}, {'text': 'Ударения', 'who': ''}] and x['test'] == ['Открывать событием'],
      'выводы видны сразу, без кэша; лишние переносы убраны', x)
check(tw.page('news', 2)['text'] is None, 'у второй двадцатки своих выводов ещё нет')
for bad, word in (('не json', 'JSON'), ({'items': [{'means': 'без факта'}]}, 'fact'), ({'items': [{'fact': 'a', 'level': 'точно'}]}, 'level'), ([1], 'объект')):
    try:
        tw.save('news', 1, bad)
        check(False, f'плохие выводы — отказ: {word}')
    except ValueError as e:
        check(word in str(e), f'плохие выводы — отказ: {word}', e)
check(tw.page('news', 1)['text']['items'][0]['fact'].startswith('Через минуту'), 'отказ прежние выводы не стёр')
tw.save('news', 1, {'items': []})
check(tw.page('news', 1)['text'] is None, 'пустой список — выводы убраны')
from app import main, mcp_server  # noqa: E402
check(any(getattr(x, 'path', '') == '/api/twenty' for x in getattr(main.app, 'inner', main.app).routes) and hasattr(mcp_server, 'twenty_tool'), 'адрес в Студии и инструмент коннектора')
db.close()
print('ИТОГ:', 'всё прошло' if not fails else f'ошибок {fails}')
sys.exit(1 if fails else 0)
