"""Месячная статистика (10.12, этап 4): месячный пакет (итоги считает код), журнал экспериментов, фон дня, таблица CSV, API и MCP.
На выдуманных выпусках за ноябрь 2026: суммы и медианы сверяются с ручным подсчётом, пустые дни и недостающие цифры помечены,
блок с ошибкой не роняет пакет, переключатель выключен — фон дня не снимается.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/monthpack_check.py"""
import asyncio, csv, datetime as dt, io, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from app import monthpack  # noqa: E402
from psycopg.types.json import Jsonb  # noqa: E402

fails = 0


def check(cond, msg):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg)
    fails += 0 if cond else 1


TZ = monthpack.TZ
P = 'mtest-'
# ---------- чистим следы прошлого прогона ----------
for t, c in (('k_episodes', 'id'), ('studio_stats_yt', 'episode_id'), ('studio_stats_daily', 'episode_id'), ('studio_stats_eps', 'episode_id'),
             ('studio_speech', 'episode_id'), ('studio_costs', 'episode_id'), ('studio_passports', 'script_id'), ('studio_experiment_marks', 'episode_id')):
    db.x(f'DELETE FROM {t} WHERE {c} LIKE %s', (P + '%',))
db.x("DELETE FROM studio_stats_yt WHERE video_id LIKE 'MV%'")
db.x("DELETE FROM studio_experiments WHERE title LIKE 'ТЕСТ%'")
db.x("DELETE FROM studio_followers WHERE direction_id = 'mtest'")
db.x("DELETE FROM studio_daybook WHERE direction_id IN ('mtest', 'mtest-off')")
db.x("DELETE FROM k_items WHERE direction_id = 'mtest'")
db.x("DELETE FROM studio_sources WHERE direction_id = 'mtest'")
db.x("DELETE FROM studio_directions WHERE id IN ('mtest', 'mtest-off', 'news', 'avtomatizaciya-i-uroki')")

# ---------- 1. миграция: повторный запуск без ошибок, переключатель включается один раз у новостей и «Автоматизации» ----------
for did, name in (('news', 'Без сказок — новости'), ('avtomatizaciya-i-uroki', 'Автоматизация и уроки'), ('mtest', 'Тест месяца'),
                  ('mtest-off', 'Тест выкл')):
    db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES ('main', %s, %s)", (did, name))
db.x("DELETE FROM studio_settings WHERE key = 'mig:month_stats_1012'")
db.x('UPDATE studio_directions SET fx_month_stats = NULL')
db.init()
fl = {r['id']: r['fx_month_stats'] for r in db.q("SELECT id, fx_month_stats FROM studio_directions")}
check(fl.get('news') == 'TRUE' and fl.get('avtomatizaciya-i-uroki') == 'TRUE' and fl.get('mtest') == 'FALSE',
      'миграция: «Месячная статистика» включена у новостей и «Автоматизации», у остальных выключена')
db.x("UPDATE studio_directions SET fx_month_stats = 'FALSE' WHERE id = 'news'")
db.init()
check(db.q1("SELECT fx_month_stats FROM studio_directions WHERE id = 'news'")['fx_month_stats'] == 'FALSE',
      'миграция второй раз не включает обратно то, что выключили руками')
db.x("UPDATE studio_directions SET fx_month_stats = 'TRUE' WHERE id IN ('news', 'mtest')")

# ---------- 2. выдуманные выпуски: ноябрь 2026, 7 опубликованных (6 живых + 1 удалённый из Студии), 1 октябрьский — база ----------
D = 'mtest'
NOV = [3, 4, 5, 7, 8, 9]                       # 6 ноября выпуска не было
YT1 = {3: 1000, 4: 1500, 5: 800, 7: 1200, 8: 3000, 9: 900}      # YouTube за сутки
YT7 = {3: 2000, 4: 2600, 5: 1500, 7: 2400, 8: 9000, 9: 1700}    # YouTube на 7-й день
FB7 = {3: 300, 4: 18000, 5: 250, 7: 320, 8: 400, 9: 310}        # 4.11 — всплеск Facebook
TPL = {3: 'two_photos', 4: 'quote', 5: 'two_photos', 7: 'number', 8: 'quote', 9: 'two_photos'}
CTR = {3: 0.05, 4: 0.07, 5: 0.04, 7: 0.06, 8: 0.09, 9: 0.045}


def ts(day, h, m=0, month=11):
    return dt.datetime(2026, month, day, h, m, tzinfo=TZ)


def add_ep(eid, day, month=11, tpl='two_photos', ctr=None, yt1=None, yt7=None, fb7=None, rubric=''):
    sid = eid + '-s'
    db.x("INSERT INTO k_episodes (id, direction_id, mode, status, script, created_at) VALUES (%s, %s, 'sources', 'used', %s, %s)",
         (sid, D, Jsonb({'title': 'Сценарий ' + eid}), ts(day, 11, month=month)))
    meta = {'script_id': sid, 'stats': {'total_ms': (17 + day % 5) * 60000, 'cut_ms': 240000, 'retakes': 3},
            'insert_log': {'total': 60, 'placed': 57, 'missed': 3, 'low_conf': 2},
            'cover': {'at': ts(day, 15, month=month).isoformat(), 'template': tpl, 'color': 'red' if tpl == 'two_photos' else 'yellow', 'src': 'claude', 'level': 0},
            'chapters_text': '0:00 Заход\n2:10 Первый сюжет\n6:30 Второй сюжет\n12:00 Итог',
            'fb_video_id': 'FB' + eid, 'threads_post_id': 'TH' + eid,
            'timeline': [{'s': 'recording', 'at': ts(day, 14, month=month).isoformat()}, {'s': 'published', 'at': ts(day, 16, 30, month=month).isoformat()}]}
    db.x("INSERT INTO k_episodes (id, direction_id, mode, status, youtube_id, meta, created_at, updated_at) VALUES (%s, %s, 'rec', 'published', %s, %s, %s, now())",
         (eid, D, 'MV' + eid[-3:], Jsonb(meta), ts(day, 15, month=month)))
    db.x('UPDATE k_episodes SET meta = %s WHERE id = %s', (Jsonb(meta), eid))   # триггер учёта дописал «published» сейчас — ставим историю как в жизни
    db.x("INSERT INTO studio_passports (script_id, workspace_id, direction_id, episode_id, status, data) VALUES (%s, 'main', %s, %s, 'aired', %s)",
         (sid, D, eid, Jsonb({'stories': [{'n': 1, 'title': 'Главный сюжет ' + eid, 'rank': 1, 'memo': 'new', 'rubric': rubric, 'sec': 250},
                                          {'n': 2, 'title': 'Второй', 'rank': 2, 'memo': 'dev', 'rubric': '', 'sec': 200}]})))
    pub = dt.date(2026, month, day)
    for age, yv in ((1, yt1), (7, yt7)):
        if yv is not None:
            db.x("INSERT INTO studio_stats_daily (workspace_id, day, episode_id, platform, views, likes, comments, extra) VALUES ('main', %s, %s, 'youtube', %s, %s, 1, %s)",
                 (pub + dt.timedelta(days=age), eid, yv, yv // 50, Jsonb({'avg_pct': 30 + day, 'subs': day} if age == 7 else {})))
    if fb7 is not None:
        db.x("INSERT INTO studio_stats_daily (workspace_id, day, episode_id, platform, views, likes, comments) VALUES ('main', %s, %s, 'facebook', %s, 3, 0)",
             (pub + dt.timedelta(days=7), eid, fb7))
    if ctr is not None:
        for i, imp in enumerate((1000, 500, 200)):
            db.x("INSERT INTO studio_stats_yt (workspace_id, video_id, kind, day, episode_id, data) VALUES ('main', %s, 'reach', %s, %s, %s)",
                 ('MV' + eid[-3:], pub + dt.timedelta(days=i), eid, Jsonb({'impressions': imp, 'ctr': ctr})))
        curve = [[round(i / 100, 2), round(1.0 - 0.005 * i - (0.2 if i > 40 else 0), 3)] for i in range(1, 101)]
        db.x("INSERT INTO studio_stats_yt (workspace_id, video_id, kind, day, episode_id, data) VALUES ('main', %s, 'retention', %s, %s, %s)",
             ('MV' + eid[-3:], pub + dt.timedelta(days=3), eid, Jsonb({'curve': curve, 'duration': 1200})))


for d in NOV:
    add_ep(f'{P}{d:03d}', d, tpl=TPL[d], ctr=CTR[d], yt1=YT1[d], yt7=YT7[d], fb7=FB7[d], rubric='z' if d in (4, 8) else '')
add_ep(P + 'o28', 28, month=10, tpl='quote', ctr=0.05, yt1=700, yt7=1400, fb7=200)                 # октябрь: только база эксперимента
# удалённый из Студии (есть только в архиве статистики) — 12.11, без меток
db.x("INSERT INTO studio_stats_eps (workspace_id, episode_id, direction_id, title, dests, created_at, published_at) VALUES ('main', %s, %s, 'Удалённый', %s, %s, %s)",
     (P + 'del', D, Jsonb({'youtube': {'id': 'MVdel', 'url': 'https://youtu.be/MVdel'}}), ts(12, 15), ts(12, 17)))
db.x("INSERT INTO studio_stats_daily (workspace_id, day, episode_id, platform, views) VALUES ('main', '2026-11-13', %s, 'youtube', 600), "
     "('main', '2026-11-19', %s, 'youtube', 1100)", (P + 'del', P + 'del'))
# речь у трёх выпусков, расходы у всех живых (запись + сценарий)
for d, fpm, wpm in ((3, 4.0, 140), (4, 2.0, 150), (9, 5.0, 130)):
    db.x("INSERT INTO studio_speech (episode_id, direction_id, recorded_at, minutes, facts_pct, wpm, retakes_per_min, opinion_own_pct, data) "
         "VALUES (%s, %s, %s, 20, 90, %s, 0.5, 70, %s)",
         (f'{P}{d:03d}', D, ts(d, 15), wpm, Jsonb({'fillers': {'n': int(fpm * 20), 'per_min': fpm, 'top': [{'w': 'ну', 'n': 10}, {'w': 'вот', 'n': d}]},
                                                   'stumbles': {'n': 10}, 'stops': {'long': 2}})))
for d in NOV:
    db.x("INSERT INTO studio_costs (execution_id, node, run_index, workspace_id, episode_id, model, usd, at) VALUES (%s, 'x', 0, 'main', %s, 'opus', 0.5, %s), "
         "(%s, 'y', 0, 'main', %s, 'opus', 0.25, %s)", (f'mt{d}a', f'{P}{d:03d}', ts(d, 15), f'mt{d}b', f'{P}{d:03d}-s', ts(d, 11)))
# подписчики: 31.10 → 30.11
db.x("INSERT INTO studio_followers (workspace_id, day, direction_id, platform, followers) VALUES ('main', '2026-10-31', %s, 'telegram', 40), "
     "('main', '2026-11-15', %s, 'telegram', 55), ('main', '2026-11-30', %s, 'telegram', 70), ('main', '2026-11-10', %s, 'facebook', 500), "
     "('main', '2026-11-30', %s, 'facebook', 540)", (D,) * 5)
# фон дня: источники и материалы 3.11 (12 обычных, 3 сильных, 2 пропаганды — один «залетел»)
src = {}
for name, w, role in (('Обычный', 1, 'world'), ('Сильный', 3, 'front'), ('Пропаганда', 1, 'propaganda')):
    src[name] = db.q1("INSERT INTO studio_sources (direction_id, type, url, name, weight, role) VALUES (%s, 'telegram', %s, %s, %s, %s) RETURNING id",
                      (D, 'https://t.me/s/' + name, name, w, role))['id']
k = 0
def item(name, t, w=1, views=None):
    global k
    k += 1
    db.x("INSERT INTO k_items (direction_id, source_name, source_type, weight, url, title, published_at, collected_at, source_id, views) "
         "VALUES (%s, %s, 'telegram', %s, %s, 'x', %s, %s, %s, %s)", (D, name, w, f'https://t.me/x/{k}', t, t, src[name], views))
for i in range(12):
    item('Обычный', ts(3, 8 + i % 10, i))
for i in range(3):
    item('Сильный', ts(3, 9 + i), w=3)
for d, v in ((27, 1000), (28, 1100), (29, 900), (30, 1000)):    # обычные просмотры пропаганды в октябре
    item('Пропаганда', ts(d, 10, month=10), views=v)
item('Пропаганда', ts(3, 12), views=1000)
item('Пропаганда', ts(3, 13), views=2500)                          # «залетел»: в 2,5 раза выше обычного
for d, n in ((4, 30), (5, 6), (7, 20), (8, 25), (9, 18)):
    for i in range(n):
        item('Обычный', ts(d, 9, i % 60))

# ---------- 3. фон дня: снимок пишется только при включённом переключателе ----------
bg = monthpack.news_bg(D, dt.date(2026, 11, 3))
check(bg and bg['items'] == 15 and bg['strong'] == 3 and bg['propaganda'] == 2 and bg['viral'] == 1 and bg['sources'] == 2,
      f'фон дня 3.11: 15 материалов, 3 сильных, 2 пропаганды (1 «залетел»), 2 источника — {bg and {k: bg[k] for k in ("items", "strong", "viral", "sources")}}')
check(monthpack.news_bg(D, dt.date(2026, 10, 1)) is None, 'фон дня до первых материалов — «нет данных», а не «тихий день»')
monthpack.today = lambda: dt.date(2026, 11, 4)
monthpack.run_once()
have = {r['direction_id']: r['n'] for r in db.q("SELECT direction_id, count(*)::int AS n FROM studio_daybook WHERE direction_id IN ('mtest', 'mtest-off') GROUP BY 1")}
check(have.get('mtest') == 2 and 'mtest-off' not in have, f'снимок фона: у включённого — сегодня и вчера (2), у выключенного — ничего ({have})')

# ---------- 4. пакет за ноябрь ----------
monthpack.today = lambda: dt.date(2026, 12, 20)
pack = monthpack.build(D, '2026-11')
eps = pack['episodes']
ids = [e['id'] for e in eps]
check(len(eps) == 7 and P + 'o28' not in ids and P + 'del' in ids, f'выпуски ноября: 7 (6 живых + удалённый), октябрьский не попал — {len(eps)}')
check(ids[0] == P + '003' and eps[0]['published'] == '2026-11-03' and eps[0]['pub_hour'] == 16, 'порядок по дате публикации, час публикации — по Софии')
e3 = eps[0]
check(e3['yt_d1_views'] == 1000 and e3['yt_d7_views'] == 2000 and e3['fb_d7_views'] == 300 and e3['yt_d7_avg_pct'] == 33 and e3['yt_d7_subs'] == 3,
      'числа выпуска на 1-й и 7-й день (YouTube, Facebook, % просмотра, подписки)')
check(e3['ctr_w1'] == 0.05 and e3['impressions_w1'] == 1700, 'CTR 1-й недели (взвешенно по показам) и показы')
check(e3['ret_avg'] is not None and e3['ret_steepest_chapter'] == 'Второй сюжет', f'удержание: глава, где сильнее всего уходят — {e3.get("ret_steepest_chapter")}')
check(e3['cost_usd'] == 0.75 and e3['speech_fillers_per_min'] == 4.0 and e3['speech_stumbles_per_min'] == 0.5,
      'стоимость ИИ (запись + сценарий) и разбор речи')
check(e3['news_items'] == 15 and e3['rec_to_pub_min'] == 90, f'фон дня у выпуска и «от записи до публикации» 90 мин ({e3.get("rec_to_pub_min")})')
pl = pack['platforms']
med7 = sorted(list(YT7.values()) + [1100])          # + удалённый (1100 на 7-й день)
check(pl['youtube']['views_d7_median'] == med7[3] == 2000 and pl['youtube']['views_d7_sum'] == sum(YT7.values()) + 1100,
      f"YouTube 7-й день: медиана {pl['youtube']['views_d7_median']} (руками {med7[3]}), сумма {pl['youtube']['views_d7_sum']}")
check([s['id'] for s in pl['facebook']['spikes']] == [P + '004'], 'всплеск Facebook (18 тыс.) — отдельно, в spikes')
top = pack['top']
check([x['id'] for x in top['top3']] == [P + '008', P + '004', P + '007'] and [x['id'] for x in top['bottom3']] == [P + 'del', P + '005', P + '009'],
      'топ-3 и анти-топ-3 на 7-й день')
g = {x['key']: x for x in pack['groups']['cover_template']}
check(g['two_photos']['n'] == 3 and g['quote']['n'] == 2 and not g['two_photos']['enough'] and g['quote']['median']['yt_d7_views'] == 5800,
      'группы по шаблону обложки: число выпусков, медиана, enough=нет при <5')
check({x['key'] for x in pack['groups']['rubric']} >= {'z', 'без рубрик'}, 'группы по рубрикам')
nd = {x['key'] for x in pack['groups']['news_day']}
check(nd and nd <= {'тихий', 'обычный', 'насыщенный'}, f'новостной день: тихий / обычный / насыщенный ({nd})')
fo = pack['followers']
check(fo['telegram']['start'] == 40 and fo['telegram']['end'] == 70 and fo['telegram']['delta'] == 30 and fo['facebook']['partial'],
      'подписчики: начало (31.10) → конец (30.11); Facebook — с середины месяца (partial)')
cp = pack['completeness']
check(cp['days'] == 30 and len(cp['days_without_episode']) == 23 and '2026-11-06' in cp['days_without_episode'], 'полнота: 30 дней, 23 без выпуска (6.11 в списке)')
check(cp['coverage']['ctr_w1']['have'] == 6 and cp['coverage']['ctr_w1']['missing'] == [P + 'del'] and cp['coverage']['speech_fillers_per_min']['have'] == 3,
      'полнота: у кого нет CTR и разбора речи')
check(any('удалены из Студии' in n for n in cp['notes']), 'заметка про удалённый выпуск')
sw = pack['speech']['weeks']
check(sw and sw[0]['n'] >= 1 and pack['speech']['fillers_top10'][0] == {'w': 'ну', 'n': 30}, 'речь по неделям и топ слов-паразитов')
check(pack['production']['cost_usd_month'] == 4.5 and pack['production']['rec_to_pub_min_median'] == 90, 'производство: ИИ за месяц $4,5, запись → публикация 90 мин')
check(not pack['errors'], f'ошибок в блоках нет ({pack["errors"]})')

# ---------- 5. эксперименты ----------
try:
    monthpack.exp_save({'title': 'ТЕСТ плохой', 'direction_id': D, 'status': 'вперёд'})
    check(False, 'неверный статус не принят')
except ValueError:
    check(True, 'неверный статус не принят')
try:
    monthpack.exp_save({'title': 'ТЕСТ', 'direction_id': D, 'metric_key': 'просмотры'})
    check(False, 'неизвестная метрика не принята')
except ValueError:
    check(True, 'неизвестная метрика не принята')
a = monthpack.exp_save({'title': 'ТЕСТ обложка-цитата', 'code': 'C', 'direction_id': D, 'mode': 'period', 'started': '2026-11-07', 'ends': '2026-11-09',
                        'metric_key': 'ctr_w1', 'threshold': '+1 п.п.', 'flag': 'fx_cover_rotation', 'status': 'running'}, 'test')
b = monthpack.exp_save({'title': 'ТЕСТ чередование', 'code': 'B', 'direction_id': D, 'mode': 'marks', 'status': 'running', 'started': '2026-11-01'}, 'test')
for d, arm in ((3, 'test'), (5, 'base'), (7, 'test'), (8, 'base')):
    monthpack.exp_mark(b['id'], f'{P}{d:03d}', arm)
monthpack.exp_mark(b['id'], f'{P}008', '')     # снять метку
x = monthpack.exp_save({'id': a['id'], 'status': 'done', 'verdict': 'unclear', 'result': 'мало выпусков'}, 'test')
check(x['stopped'] == '2026-12-20' and x['verdict'] == 'unclear', 'эксперимент закрыт: дата конца — сегодня, итог записан')
pack = monthpack.build(D, '2026-11')
ex = {e['code']: e for e in pack['experiments']}
ac, bc = ex['C']['arms'], ex['B']['arms']
check(ac['test']['n'] == 3 and ac['base']['n'] == 2 and not ac['enough'] and 'пока непонятно' in ac['note'],
      f'период по плану (закрыли позже): вариант 7–9.11 (3), база — 4–6.11 (2), «пока непонятно» ({ac["test"]["n"]}/{ac["base"]["n"]})')
check(ac['main']['metric'] == 'ctr_w1' and ac['main']['test'] == 0.06 and ac['main']['base'] == 0.055, f'главная метрика эксперимента — медианы ({ac.get("main")})')
check(bc['test']['n'] == 2 and bc['base']['n'] == 1, 'по меткам: 2 варианта, 1 база (метку сняли)')
check(any('C:test' in e.get('experiments', []) for e in pack['episodes']), 'у выпусков — метка эксперимента (в таблице)')
# база эксперимента в октябре: период 1–3.11 → база 29–31.10 (октябрьский выпуск 28.10 — нет), 30.10–1.11…
c = monthpack.exp_save({'title': 'ТЕСТ с октябрём', 'code': 'O', 'direction_id': D, 'started': '2026-11-03', 'ends': '2026-11-09', 'status': 'running'}, 'test')
pack = monthpack.build(D, '2026-11')
oc = next(e for e in pack['experiments'] if e['code'] == 'O')['arms']
check(oc['test']['n'] == 6 and P + 'o28' in oc['base']['ids'], 'база эксперимента берёт выпуски прошлого месяца')

# ---------- 6. таблица CSV ----------
txt = monthpack.to_csv(pack)
rows = list(csv.reader(io.StringIO(txt.lstrip('\ufeff')), delimiter=';'))
check(txt.startswith('\ufeff') and len(rows) == 8 and rows[0][:3] == ['id', 'published', 'title'], 'CSV: BOM, «;», заголовок + 7 строк')
r3 = dict(zip(rows[0], rows[1]))
check(r3['ctr_w1'] == '0,05' and r3['yt_d7_views'] == '2000' and r3['cost_usd'] == '0,75', 'CSV: дроби с запятой (для Excel)')

# ---------- 7. блок с ошибкой не роняет пакет; полный пакет; сводка ----------
orig = monthpack._speech
monthpack._speech = lambda ids: (_ for _ in ()).throw(RuntimeError('сломалось'))
pk = monthpack.build(D, '2026-11')
monthpack._speech = orig
check(pk['errors'].get('speech') == 'сломалось' and len(pk['episodes']) == 7, 'речь упала — в errors, остальное собрано')
full = monthpack.build(D, '2026-11', detail=True)
f3 = full['episodes'][0]
check(f3.get('story_list') and f3['story_list'][0]['sec'] == 250 and f3.get('ret_points') and f3.get('chapters'), 'полный пакет: сюжеты с секундами, главы, точки кривой')
br = monthpack.brief(pk)
check('episodes' not in br and br['episodes_n'] == 7, 'сводка для экрана — без строк выпусков')
try:
    monthpack.build('нет-такого', '2026-11')
    check(False, 'нет направления — ошибка')
except LookupError:
    check(True, 'нет направления — понятная ошибка')
try:
    monthpack.build(D, '2026-13')
    check(False, 'месяц 2026-13 не принят')
except ValueError:
    check(True, 'месяц 2026-13 не принят')
monthpack.today = lambda: dt.date(2026, 12, 3)
check(monthpack.month_range('')[0] == '2026-11', 'без месяца в первую неделю — прошлый месяц')
monthpack.today = lambda: dt.date(2026, 12, 20)
check(monthpack.month_range('')[0] == '2026-12', 'без месяца в середине — текущий')
j = json.dumps(full, ensure_ascii=False, default=str)
check(len(j) < 200000, f'размер полного пакета {len(j) // 1024} КБ')

# ---------- 8. API и MCP ----------
from app import main, mcp_server  # noqa: E402
u = {'workspace_id': 'main', 'login': 'test'}
r = main.monthpack_get(direction=D, month='2026-11', fmt='csv', user=u)
check(r.media_type.startswith('text/csv') and 'month-mtest-2026-11.csv' in r.headers['content-disposition'], 'API: CSV файлом')
r = main.monthpack_get(direction=D, month='2026-11', fmt='json', user=u)
check(json.loads(r.body)['month'] == '2026-11' and 'attachment' in r.headers['content-disposition'], 'API: JSON файлом')
r = main.monthpack_get(direction=D, month='2026-11', fmt='brief', user=u)
check(r['episodes_n'] == 7, 'API: сводка')
lst = main.experiments_list(direction=D, user=u)
check(len(lst['experiments']) == 3 and lst['flag_on'] is True, 'API: журнал экспериментов и переключатель')
m = asyncio.run(mcp_server.month_pack(direction=D, month='2026-11', fmt='brief'))
check(m['episodes_n'] == 7, 'MCP month_pack (brief)')
m = asyncio.run(mcp_server.month_pack(direction=D, month='2026-11', fmt='csv'))
check(m['csv'].startswith('id;published'), 'MCP month_pack (csv)')
m = asyncio.run(mcp_server.experiment_save(direction=D, title='ТЕСТ через MCP', mode='неизвестно'))
check('error' in m, 'MCP experiment_save: ошибка словами, а не падение')
m = asyncio.run(mcp_server.experiment_save(direction=D, title='ТЕСТ через MCP', metric_key='th_d7_comments', status='planned'))
check(m.get('id') and m['status'] == 'planned', 'MCP experiment_save: записал')
m = asyncio.run(mcp_server.experiment_mark(experiment_id=m['id'], episode_id=P + '003', arm='base'))
check(m.get('ok'), 'MCP experiment_mark')
check(len(asyncio.run(mcp_server.experiments(direction=D))['experiments']) == 4, 'MCP experiments')

# ---------- убираем за собой ----------
if os.environ.get('MONTHPACK_KEEP'):   # оставить выдуманные выпуски (снять фикстуры для стенда ui_shots)
    print('\nИТОГ: ' + ('всё ок' if not fails else f'ошибок: {fails}') + ' (данные оставлены)')
    sys.exit(1 if fails else 0)
for t, c in (('k_episodes', 'id'), ('studio_stats_yt', 'episode_id'), ('studio_stats_daily', 'episode_id'), ('studio_stats_eps', 'episode_id'),
             ('studio_speech', 'episode_id'), ('studio_costs', 'episode_id'), ('studio_passports', 'script_id'), ('studio_experiment_marks', 'episode_id')):
    db.x(f'DELETE FROM {t} WHERE {c} LIKE %s', (P + '%',))
db.x("DELETE FROM studio_experiments WHERE title LIKE 'ТЕСТ%'")
db.x("DELETE FROM studio_followers WHERE direction_id = 'mtest'")
db.x("DELETE FROM studio_daybook WHERE direction_id IN ('mtest', 'mtest-off')")
db.x("DELETE FROM k_items WHERE direction_id = 'mtest'")
db.x("DELETE FROM studio_sources WHERE direction_id = 'mtest'")
print('\nИТОГ: ' + ('всё ок' if not fails else f'ошибок: {fails}'))
sys.exit(1 if fails else 0)
