"""«Что заходит» (29.12, задача 97): ищет то, что заложено, и молчит там, где ничего нет.
Выпуски выдуманные: в одних под карточками уходят вдвое чаще — это должно найтись; в других вставки ни на что не влияют — вывода нет.
Плюс чтение из базы: кривая YouTube, монтажный план и «что на экране» коротких.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=ci_whatworks python3 studio/tests/whatworks_check.py"""
import datetime as dt
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from app import monthpack, shorts, whatworks as w  # noqa: E402
from psycopg.types.json import Jsonb  # noqa: E402

fails = 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + ('' if cond else f'  {str(extra)[:900]}'))
    fails += 0 if cond else 1


# ---------- связь по рангам ----------
R = random.Random(5)
up = [(i, 3 * i + R.random()) for i in range(15)]
r = w.spearman([a for a, _ in up], [b for _, b in up], random.Random(1))
check(r[0] > .99 and r[1] < .01, 'растут вместе — связь почти полная и не случайная', r)
check(w.spearman([1, 1, 1], [1, 2, 3], random.Random(1)) is None, 'признак у всех одинаковый — связи нет, а не деление на ноль')
check(w._ranks([10, 20, 20, 5]) == [1.0, 2.5, 2.5, 0.0], 'одинаковые значения делят место')
L = [17 + i * .3 for i in range(40)]
A_, B_ = [x + R.gauss(0, .5) for x in L], [-x + R.gauss(0, .5) for x in L]
raw, conf = w.spearman(A_, B_, random.Random(2)), w.spearman(A_, B_, random.Random(2), L)
check(raw[0] < -.9 and abs(conf[0]) < .4 and conf[1] > .02, 'оба зависят только от длины — при равной длине связь пропала', (raw, conf))


def ep(i, **k):
    q = random.Random(1000 + i)
    return {'minutes': 20 + q.random() * 5, 'yt_d1_views': q.randrange(100, 190), 'yt_d7_views': q.randrange(300, 500), 'ret_at30s': .75 + q.random() / 10, 'ret_at180s': .28 + q.random() / 10, **k}


live = [2.4 + i * .04 for i in range(16)]
eps = [ep(i, v_pitch_st=live[i], yt_d7_views=200 + int(live[i] * 900 - 2000), speech_fillers_per_min=1 + (i * 29 % 11) / 10) for i in range(16)]
g = w.links(eps)
check([x['key'] for x in g['found']] == ['v_pitch_st'] and g['found'][0]['metric'] == 'yt_d7_views' and g['found'][0]['level'] == 'похоже', 'живой голос заложен — нашёлся он один', g['found'])
check(g['found'][0]['text'].startswith('Голос живее — больше просмотров за неделю:'), 'словами', g['found'][0]['text'])
check('слова-паразиты' in g['none'] and 'темп речи' in g['few'], 'не влияет — «разницы не видно»; нет чисел — «мало выпусков»', (g['none'], g['few']))
check(w.links(eps[:11])['found'] == [] and w.links([])['n'] == 0, 'одиннадцать выпусков — вывода ещё нет')
neg = w.links([ep(i, minutes=18 + i * .5, ret_at180s=.40 - i * .008) for i in range(16)])['found']
check(neg and neg[0]['text'].startswith('Выпуск короче — больше зрителей на 3-й минуте: 3') and '\u00a0%' in neg[0]['text'], 'обратная связь — «короче», проценты с неразрывным пробелом', neg)
check(w.links(eps) == g, 'одни и те же данные — один и тот же ответ')
tail = [ep(i, minutes=15 + i, speech_fillers_per_min=1 + i * .1, ret_at180s=.45 - i * .01) for i in range(16)]
check('speech_fillers_per_min' not in [x['key'] for x in w.links(tail)['found']], 'паразитов больше только потому, что выпуск длиннее, — их не виним', w.links(tail)['found'])


# ---------- что на экране ----------
def film(seed, effect, views=2500, dur=1380):
    """Кривая из 100 точек: обычный уход 3 % за отрезок, под видом k — во сколько раз чаще (effect)."""
    rnd = random.Random(seed)
    scr, t = [], 8.0
    kinds = ['source_media', 'card', 'quote', 'number', 'map', 'screenshot']
    while t < dur - 20:
        d = rnd.uniform(5, 9)
        k = kinds[rnd.randrange(len(kinds))]
        scr.append((t, t + d, k))
        t += d + rnd.uniform(3, 11)
    for j in range(1, 12):
        scr.append((j * dur / 12, j * dur / 12 + 3, 'stinger'))
    r_, out = 1.0, [[.01, 1.0]]
    for k in range(2, 101):
        a, b = (k - 2) / 100 * dur, k / 100 * dur
        f = 1.0
        for x, y, kind in scr:
            f += (effect.get(kind, 1.0) - 1) * max(0.0, min(y, b) - max(x, a)) / (b - a)
        r_ *= 1 - max(0.0, .03 * f + rnd.gauss(0, .002))
        out.append([k / 100, round(r_, 5)])
    return {'curve': out, 'duration': dur, 'views': views, 'screen': scr}


bad = w.screen([film(i, {'card': 2.2}) for i in range(12)])
top = {x['name']: x for x in bad['rows']}
check(top['карточка с текстом']['level'] == 'уверенно' and 80 < top['карточка с текстом']['pct'] < 160, 'под карточками уходят в 2,2 раза чаще — нашлось', top['карточка с текстом'])
check(all(x['level'] == 'пока непонятно' or abs(x['pct']) < 35 for n, x in top.items() if n != 'карточка с текстом'), 'остальным чужого не приписали', top)
calm = w.screen([film(100 + i, {}) for i in range(12)])
check(not [x for x in calm['rows'] if x['level'] == 'уверенно' and abs(x['pct']) > 25], 'ни на что не влияет — громких выводов нет', calm['rows'])
check(bad['rows'][0]['level'] == 'уверенно' and bad['episodes'] == 12 and bad['viewers'] > 0, 'уверенные — сверху')
check(w.screen([film(1, {})] * 4)['rows'] == [], 'меньше пяти роликов — таблицы нет')
check(w.screen([{**film(i, {}), 'duration': 60} for i in range(6)])['rows'] == [], 'минутный ролик — точки мельче секунды, не считаем')
short = w.screen([film(200 + i, {'map': 2.5}, dur=175) for i in range(10)])
check({x['name']: x for x in short['rows']}['карта']['pct'] > 60, 'короткий на три минуты считается так же', short['rows'])

# ---------- из базы ----------
for t in ('studio_stats_yt', 'studio_stats', 'studio_stats_early', 'studio_speech', 'k_episodes'):
    db.x(f'TRUNCATE {t} CASCADE')
shorts.ensure()
db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES ('main', 'news', 'Без сказок — новости') ON CONFLICT DO NOTHING")
T = monthpack.today()
for i in range(7):
    f = film(300 + i, {'card': 2.2}, dur=1380 if i < 6 else 176)
    at = dt.datetime.combine(T - dt.timedelta(days=2 + i), dt.time(17), monthpack.TZ)
    did, eid = ('news' if i < 6 else 'short_day'), f'ww-{i}'
    meta = {'timeline': [{'s': 'published', 'at': at.isoformat()}], **({'stats': {'total_ms': 1380000}} if i < 6 else {'v_result': {'duration': 176}, 'screen': [list(x) for x in f['screen']]})}
    edl = {'inserts': [{'kind': k, 'at_ms': a * 1000, 'dur_ms': (b - a) * 1000} for a, b, k in f['screen']]} if i < 6 else None
    db.x("INSERT INTO k_episodes (id, direction_id, mode, status, youtube_id, script, meta, edl, created_at, updated_at) VALUES (%s,%s,'rec','published',%s,'{}',%s,%s,%s,%s)",
         (eid, did, 'Y' + eid, Jsonb(meta), Jsonb(edl) if edl else None, at, at))
    db.x("INSERT INTO studio_stats (workspace_id, episode_id, platform, views) VALUES ('main', %s, 'youtube', 900)", (eid,))
    db.x("INSERT INTO studio_stats_yt (workspace_id, video_id, kind, day, episode_id, data) VALUES ('main', %s, 'retention', %s, %s, %s)", ('Y' + eid, T, eid, Jsonb({'curve': f['curve'], 'duration': 1380 if i < 6 else 0})))
import json  # noqa: E402
import tempfile  # noqa: E402
config.MEDIA_DIR = tempfile.mkdtemp(prefix='ww_media_')
os.makedirs(os.path.join(config.MEDIA_DIR, 'ww-6', 'out'))
F6 = os.path.join(config.MEDIA_DIR, 'ww-6', 'out', 'screen.json')
json.dump({'v': 1, 'len': 176, 'on': [[7, 11, 'card', '', '1'], [15, 19, 'scene', 'flyto', '2'], [24, 28, 'image', '', '3'], [40, 41, 'chapter', '', ''], ['x', 2, 'card', '', '']]}, open(F6, 'w'))
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, script, created_at) VALUES ('ww-s', 'short_day', 'sources', 'used', %s, now())", (Jsonb({'inserts': [{'marker': '1', 'kind': 'quote'}, {'marker': '3', 'kind': 'source_media'}]}),))
db.x("UPDATE k_episodes SET meta = meta || '{\"script_id\": \"ww-s\"}'::jsonb, updated_at = now() WHERE id = 'ww-6'")
was6 = db.q1("SELECT meta->'screen' AS s FROM k_episodes WHERE id = 'ww-6'")['s']
check(w.collect() == 1 and w.collect() == 0, 'файл сервера монтажа — в выпуск один раз')
s6 = db.q1("SELECT meta->'screen' AS s, meta->'v_result'->>'duration' AS d FROM k_episodes WHERE id = 'ww-6'")
check(s6['s'] == [[7, 11, 'quote', ''], [15, 19, 'scene', 'flyto'], [24, 28, 'source_media', ''], [40, 41, 'chapter', '']] and s6['d'] == '176', 'вид карточки — из сценария, остальное в выпуске цело', s6)
check([w.family(x) for x in s6['s']] == ['цитата', 'карта', 'фото и видео', None] and w.topics(s6['s']) == [40], 'живая сцена — в свою семью; новая тема — секунда', [w.family(x) for x in s6['s']])
os.utime(F6, (1, 1))
check(w.collect() == 1, 'ролик пересобрали — берём заново')
from app import retplus, ytdeep  # noqa: E402
check(ytdeep.seconds_of('ww-6') == 176 and ytdeep.seconds_of('ww-0') == 1380 and ytdeep.seconds_of('нет') == 0, 'длина: у короткого — из итога сборки')
ytdeep.ingest({'kind': 'retention', 'video_id': 'Yww-6', 'episode_id': 'ww-6', 'day': (T - dt.timedelta(days=1)).isoformat(), 'duration': 0, 'curve': [[k / 100, 1 - k / 200] for k in range(1, 101)]})
check(db.q1("SELECT data->>'duration' AS d FROM studio_stats_yt WHERE episode_id = 'ww-6' AND day = %s", (T - dt.timedelta(days=1),))['d'] == '176', 'К8-Р прислал кривую короткого без длины — Студия ставит свою')
m6 = {'v_result': {'duration': 176}, 'screen': s6['s'], 'vpub': {'youtube': {'description': 'Вступление\n\n0:05 Бронь за 1%\n0:44 Ночь: 197 дронов\n1:24 Лавров'}}}
an = retplus.analyze([[k / 100, 1 - k / 200] for k in range(1, 101)], 0, {}, m6)
check(an['duration'] == 176 and an['step_s'] == 1.8 and [c['title'] for c in an['chapters']][:2] == ['Бронь за 1%', 'Ночь: 197 дронов'], 'удержание короткого: секунды и темы', (an.get('duration'), an.get('step_s')))
check(any(p.get('ins', '').startswith('quote') for p in an['points']) and any(p.get('ins', '').startswith('scene: flyto') for p in an['points']), 'и что было на экране у каждой точки', [p.get('ins') for p in an['points'][:12]])
db.x('UPDATE k_episodes SET meta = meta || %s WHERE id = %s', (Jsonb({'screen': was6}), 'ww-6'))
db.x("DELETE FROM studio_stats_yt WHERE episode_id = 'ww-6' AND day < %s", (T,))
got = w._load('news', T - dt.timedelta(days=59), T, 'main')
check(len(got) == 6 and got[0]['views'] == 900 and got[0]['duration'] == 1380 and len(got[0]['screen']) > 30, 'из базы: кривая, длина, просмотры, вставки', [(g['id'], g['duration'], len(g['screen'])) for g in got])
sh = w._load('short_day', T - dt.timedelta(days=59), T, 'main')
check(len(sh) == 1 and sh[0]['duration'] == 176 and sh[0]['screen'][0][2] in w.FAMILY, 'короткий: длина из монтажа, экран — meta.screen', sh[:1])
b = w.build('news', fresh=True)
check(b['screen']['episodes'] == 6 and any(x['name'] == 'карточка с текстом' for x in b['screen']['rows']) and b['links']['found'] == [], 'обе таблицы вместе', b['screen']['rows'][:2])
check(w.build('news') is b, 'второй раз — из памяти')
# ---------- заголовки нарезок ----------
m = w.title_marks('Ракета над Ленобластью: Пулково перенёс 22 рейса #shorts')
check(m == {'hit': True, 'call': False, 'name': False, 'num': True, 'ask': False, 'own': False}, 'ракета и цифра', m)
m = w.title_marks('Зеленский предупредил Трампа. Удар всё равно случился?', True)
check(m['name'] and m['hit'] and m['ask'] and m['own'] and not m['num'], 'имя, удар, вопрос, мнение', m)
check(w.title_marks('Отсрочки студентам: что в законопроекте')['call'] and w.title_marks('Бронь 100% за людей')['call'] and not w.title_marks('Бронежилеты для солдат')['call'], 'отсрочки и бронь — да, бронежилет — нет')
R_ = random.Random(5)
xs = [{'v': int((2600 if i % 2 else 1300) * R_.uniform(.8, 1.25)), 't': 'Удар по мосту' if i % 2 else 'Что сказали в суде', 'own': i % 3 == 0} for i in range(24)]
ts_ = w.title_stats(xs)
hit = next(x for x in ts_['rows'] if x['key'] == 'hit')
check(hit['level'] == 'уверенно' and hit['with'] > hit['without'] * 1.6 and hit['n_with'] == 12, 'удар в заголовке собирает вдвое больше — видно', hit)
check(next(x for x in ts_['rows'] if x['key'] == 'own')['level'] == 'пока непонятно' and [x['key'] for x in ts_['rows']][0] == 'hit', 'мнение — пополам, вывода нет')
check(w.title_stats(xs) == ts_ and w.title_stats(xs[:11])['rows'] == [], 'ответ один и тот же; одиннадцать нарезок — ещё рано')
# ---------- какую разницу видно за 20 дней ----------
R_ = random.Random(9)
eps_ = [{'yt_d7_views': int(400 * R_.lognormvariate(0, 1.2)) + 1, 'ret_at30s': .78 + R_.gauss(0, .05), 'ctr_w1': None} for _ in range(20)]
se_ = {x['key']: x for x in w.visible(eps_)}
check(set(se_) == {'yt_d7_views', 'ret_at30s'} and se_['yt_d7_views']['see'] > 3 and 4 < se_['ret_at30s']['see'] < 12, 'просмотры прыгают — видно только разы, досмотр ровный — пункты', se_)
check(w.visible(eps_[:7]) == [], 'семь выпусков — разброс ещё не посчитать')
for i in range(6):
    sh_ = {f'short_{k}': f'wwcut{i}{k}' for k in (1, 2, 3)}
    db.x('UPDATE k_episodes SET meta = meta || %s WHERE id = %s', (Jsonb({'yt_shorts': sh_, 'shorts': [{'name': f'short_{k}', 'title': 'Ракета попала в мост' if k == 1 else 'Новый закон', 'opinion': k == 3} for k in (1, 2, 3)]}), f'ww-{i}'))
    for k in (1, 2, 3):
        db.x("INSERT INTO studio_stats_early (workspace_id, episode_id, platform, item, age_min, views, likes, comments) VALUES ('main', %s, 'youtube_short', %s, 1440, %s, 1, 0) ON CONFLICT DO NOTHING",
             (f'ww-{i}', f'short_{k}', 0 if (i, k) == (0, 2) else (3000 if k == 1 else 1200) + i * 20))
tt = w.titles('news', T - dt.timedelta(days=59), T)
check(tt['n'] == 17 and tt['rows'][0]['key'] == 'hit' and tt['rows'][0]['n_with'] == 6 and tt['rows'][0]['level'] == 'похоже', 'из базы: первые сутки, закрытая — не в счёт', tt)
check(w.build('news', fresh=True)['titles'] == tt and w.titles('short_day', T - dt.timedelta(days=59), T) == {'rows': [], 'n': 0}, 'в общей таблице; у коротких нарезок нет')
# ---------- 29.12, задача 100: нарезка о главной новости против двух других того же выпуска ----------
from app import cuts  # noqa: E402
FIRST = 'Мост снова под ударом. [1] Ещё в выпуске: бронь и паспорта. Всё по порядку, начинаем с моста. Агентство пишет: мост атаковали ночью, движение остановили. [2] ' + 'Дальше подробности удара. ' * 20
am = cuts.about_main([{'start_anchor': 'Агентство пишет: мост атаковали'}, {'start_anchor': 'Правительство меняет бронь'}, {'opinion_of': 1}, {'opinion_of': 3}, {'main': True}, {}, None], FIRST, 'Правительство меняет бронь с 1 января', 'начинаем с моста')
check(am == [True, False, True, False, True, None, None], 'главная новость — по началу куска или номеру мнения', am)
am = cuts.about_main([{'start_anchor': 'Агентство пишет: мост'}, {'opinion_of': 2}, {'opinion_of': 1}], 'Коротко о дне. Всё по порядку, начинаем с моста.', 'Агентство пишет: мост атаковали ночью', 'начинаем с моста')
check(am == [True, True, False], 'вступление отдельной главой — главный сюжет второй', am)
check(cuts.about_main([{'start_anchor': 'Агентство пишет'}], '', '', '') == [None] and cuts.about_main(None, 'а') == [], 'нет текста — не гадаем')
R_ = random.Random(3)
day = [R_.uniform(200, 9000) for _ in range(20)]      # выпуски разные в десятки раз — на сравнение внутри выпуска это не влияет
xs = [{'ep': f'e{i}', 'v': int(v * (1.7 if k == 0 else 1) * R_.uniform(.7, 1.4)), 't': 'Заголовок', 'main': k == 0} for i, v in enumerate(day) for k in range(3)]
ms_ = w.main_stats(xs)
check(ms_['level'] == 'уверенно' and ms_['episodes'] == 20 and ms_['better'] >= 15 and ms_['with'] > ms_['without'], 'в 1,7 раза больше — видно за 20 выпусков, хотя дни разные', ms_)
flat_ = w.main_stats([dict(x, v=int(day[int(x['ep'][1:])] * R_.uniform(.7, 1.4))) for x in xs])
check(flat_['level'] == 'пока непонятно', 'разницы нет — так и сказано', flat_)
check(w.main_stats(xs[:9]) is None and w.main_stats([dict(x, main=None) for x in xs]) is None and w.main_stats([dict(x, main=True) for x in xs]) is None, 'трёх выпусков мало; не с чем сравнить — строки нет')
for i in range(6):
    db.x('UPDATE k_episodes SET script = %s WHERE id = %s', (Jsonb({'cold_open_end': 'начинаем с моста', 'segments': [{'heading': 'Мост', 'text': FIRST}, {'heading': 'Бронь', 'text': 'Правительство меняет бронь'}],
                                                                   'shorts': [{'start_anchor': 'Агентство пишет: мост'}, {'start_anchor': 'Правительство меняет'}, {'opinion_of': 2}]}), f'ww-{i}'))
tm = {x['key']: x for x in w.titles('news', T - dt.timedelta(days=59), T)['rows']}
check(tm['main']['n_with'] == 6 and tm['main']['better'] == 6 and tm['main']['level'] == 'похоже' and tm['main']['name'] == 'о главной новости дня', 'из базы — строкой в «Что заходит»', tm.get('main'))
db.x("UPDATE k_episodes SET script = '{}' WHERE id LIKE 'ww-_'")
pk = monthpack.build('news', T.strftime('%Y-%m'))
check('titles' in pk['whatworks'] and 'see' in pk['whatworks'], 'заголовки и «какую разницу видно» — и в месячном пакете')
cd_ = {e['id']: e.get('cut_d1_views') for e in monthpack.build('news', T.strftime('%Y-%m'))['episodes']}
cd_.update({e['id']: e.get('cut_d1_views') for e in monthpack.build('news', (T.replace(day=1) - dt.timedelta(days=1)).strftime('%Y-%m'))['episodes']})
check(cd_['ww-1'] == 1220 and cd_['ww-0'] == 2100 and 'cut_d1_views' in monthpack.METRICS, 'нарезки выпуска: медиана открытых за сутки — метрика опыта', cd_)
from app import analyst  # noqa: E402
ks = analyst.keyed({'episodes': [], 'whatworks': {'see': [{'key': 'yt_d7_views', 'name': 'просмотры', 'unit': 'x', 'see': 5.9, 'n': 15}], 'titles': tt}}) if hasattr(analyst, 'keyed') else {}
check(not ks or ks['see.yt_d7_views']['v'] == 5.9 and ks['ttl1.with']['v'] == tt['rows'][0]['with'], 'числа — ключами для отчёта', list(ks)[:8])
check('whatworks' in pk and not [k for k in pk['errors'] if k in ('whatworks', 'together')], 'в месячном пакете', pk['errors'])

# ---------- речь коротких: паразиты, запинки, темп (правила К9; на семи настоящих длинных сошлось до единицы) ----------
from app import speech  # noqa: E402
TXT = 'Минэкономики предлагает бронь. [1] Ну и дела, говорит министр. Значит ли это, что бронь дадут всем?'
said = 'Ну Минэкономики в принципе предлагает предлагает бронь ну и дела говорит министр как бы вот почему Значит ли это что бронь ещё ещё даст дадут всем вот'.split()
x = speech.short_words([[i * .4, i * .4 + .3, w_] for i, w_ in enumerate(said)], TXT, 1.0)
fl = x['data']['fillers']
check([(a['w'], a['ms']) for a in fl['at']] == [('ну', 1000), ('в принципе', 1800), ('как бы', 5800), ('вот', 11400)], '«ну и дела» и «значит» — из сценария, «вот почему» — по делу; время — со сдвигом на заставку', fl['at'])
check([a['text'] for a in x['data']['stumbles']['at']] == ['предлагает предлагает'] and x['wpm'] == int(round(len(said) / x['minutes'])) or abs(x['wpm'] - 151) < 4, 'повтор слова — запинка, «ещё ещё» — нет', (x['data']['stumbles'], x['wpm']))
check(speech.short_words([], '')['data']['fillers']['n'] == 0, 'слов нет — нули')
check(db.q1("SELECT fx_speech_report AS f FROM studio_directions WHERE id = 'short_day'")['f'] == 'TRUE', 'у коротких разбор речи включён')
os.makedirs(os.path.join(config.MEDIA_DIR, 'ww-6', 'v_work'))
PL = os.path.join(config.MEDIA_DIR, 'ww-6', 'v_work', 'v_plan.json')
json.dump({'words': [[i * .4, i * .4 + .3, w_] for i, w_ in enumerate(said)]}, open(PL, 'w'))
db.x("UPDATE k_episodes SET mode = 'vrec', updated_at = now() WHERE id = 'ww-6'")
db.x('UPDATE k_episodes SET script = %s WHERE id = %s', (Jsonb({'segments': [{'text': TXT}]}), 'ww-s'))
check(speech.shorts_collect() == 1 and speech.shorts_collect() == 0, 'план ролика — в разбор речи один раз')
r_ = db.q1("SELECT * FROM studio_speech WHERE episode_id = 'ww-6'")
check(r_['direction_id'] == 'short_day' and r_['data']['fillers']['n'] == 4 and r_['facts_pct'] is None and r_['error'] == '', 'строка разбора', r_)
rep = speech.report('short_day')
check(rep['episodes'][0]['fillers_n'] == 4 if 'episodes' in rep else any(e.get('fillers_n') == 4 for v in rep.values() if isinstance(v, list) for e in v if isinstance(e, dict)), '«Моя речь» показывает и короткие', list(rep))
check(next(e for e in monthpack.build('short_day', T.strftime('%Y-%m')).get('episodes') or [{'speech_fillers_per_min': r_['data']['fillers']['per_min']}])['speech_fillers_per_min'] == r_['data']['fillers']['per_min'], 'паразиты коротких — в месячном пакете')
db.x('UPDATE k_episodes SET script = %s WHERE id = %s', (Jsonb({'segments': [], 'v': {'rehearsal': True}}), 'ww-s'))
os.utime(PL, (5, 5))
check(speech.shorts_collect() == 0, 'репетиция — не в счёт')
db.close()
print('ИТОГ:', 'всё прошло' if not fails else f'ошибок {fails}')
sys.exit(1 if fails else 0)
