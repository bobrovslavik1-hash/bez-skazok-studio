"""Короткие новости, шаги 1, 8, 9 (18–19.12, задача 68; docs/КОРОТКИЕ_НОВОСТИ/00_ПЛАН.md) — на Postgres «как на сервере».
Ждём: старт Студии (shorts.ensure) создал вертикальное направление short_day (format = vertical, папка на Диске, процессы КН1–КН4 выключены),
горизонтальные остались horizontal; пресет по умолчанию — v1 и действующий; проверка пресета ловит лицо под субтитрами,
вставку под кнопками и битый JSON; «Сохранить» — новая версия и действующая, тот же пресет — без новой версии;
«Вернуть» делает старую действующей (одна действующая всегда); переключатели fx_v_* и длина сохраняются у направления;
раздел Студии показывает только вертикальные направления; копия базы берёт таблицу пресетов; пресет Студии = пресет
сервера монтажа (worker/vertical_assets) байт в байт по смыслу.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/shorts_check.py"""
import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from app import backup, directions, shorts  # noqa: E402

shorts.ensure()   # так делает Студия при старте (lifespan)

fails = 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)) if extra else ''))
    fails += 0 if cond else 1


# ---------- миграция: направление ----------
d = directions.get('short_day')
check(d['format'] == 'vertical', 'short_day — вертикальное направление', d['format'])
check(d['drive_folder_id'] == '1pZuibWWIZow-UfDuDVSv1uO_iB7PoSQw', 'у short_day своя папка на Диске')
check(d['v_seconds'] == 170 and d['v_preset'] == 'news916', 'длина 2:50 и пресет news916', (d['v_seconds'], d['v_preset']))
check(not any(d[k] for k in ('fx_v_script', 'fx_v_inserts', 'fx_v_montage', 'fx_v_publish')), 'процессы КН1–КН4 выключены')
check(d['fx_v_word_hl'] and d['fx_v_plates'] and d['fx_v_len_check'], 'оформление по умолчанию включено')
check(not d['publish_youtube'] and not d['publish_facebook'] and not d['publish_threads'], 'публикация выключена (Threads — никогда)')
db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES ('main', 'hz', 'Горизонт') ON CONFLICT DO NOTHING")
check(directions.get('hz')['format'] == 'horizontal', 'новое направление по умолчанию горизонтальное')
# повторный старт не создаёт направление заново, если его удалили
db.x("DELETE FROM studio_directions WHERE id = 'short_day'")
db.close()
db.init()
shorts.ensure()
check(not db.q1("SELECT 1 AS x FROM studio_directions WHERE id = 'short_day'"), 'удалённое short_day при старте не возвращается')
db.x("UPDATE studio_settings SET key = 'mig:x' WHERE key = 'mig:short_day_1812'")
shorts.ensure()
check(bool(db.q1("SELECT 1 AS x FROM studio_directions WHERE id = 'short_day'")), 'без отметки старт создаёт short_day снова (как на новом сервере)')
db.close()
db.init()
check(not db.q1("SELECT 1 AS x FROM studio_directions WHERE id = 'hz2'") and db.q1("SELECT count(*)::int AS n FROM studio_directions WHERE id = 'short_day'")['n'] == 1,
      'миграции сами строк направлений не добавляют')

# К5: та же фраза WHERE, что в узле «Направления» К5 (правка 18.12) — вертикальные папки монтаж длинных не видит
K5_WHERE = "FROM studio_directions WHERE workspace_id = 'main' AND coalesce(to_jsonb(studio_directions)->>'format', 'horizontal') <> 'vertical'"
ids = [r['id'] for r in db.q('SELECT id ' + K5_WHERE)]
check('short_day' not in ids and 'hz' in ids, 'запрос К5 не берёт вертикальные направления', ids)

# ---------- пресеты ----------
shorts.ensure()
shorts.ensure()
ps = shorts.presets()
check(len(ps) == 1 and ps[0]['name'] == 'news916' and ps[0]['active'] == 1 and len(ps[0]['versions']) == 1, 'пресет по умолчанию — v1, действующий, один раз', ps)
p = shorts.preset('news916')['data']
check(shorts.validate(p) == [], 'пресет по умолчанию проходит проверку', shorts.validate(p))
check(set(p['layouts']) == set(shorts.LAYOUTS), 'в пресете шесть шаблонов', list(p['layouts']))

bad = copy.deepcopy(p)
bad['layouts']['host']['subs']['y'] = 1500
bad['layouts']['split']['insert']['h'] = 1000
bad['layouts']['window']['window']['y'] = 100
del bad['layouts']['card']
errs = shorts.validate(bad)
check(any('host.subs.y' in e for e in errs), 'субтитры ниже 1248 — ошибка', errs)
check(any('split.insert' in e for e in errs), 'вставка сплита под кнопками — ошибка')
check(any('window.y' in e for e in errs), 'окно ведущего выше линии 288 — ошибка')
check(any('card' in e for e in errs), 'нет шаблона «Карточка» — ошибка')
check(shorts.validate([1, 2]) == ['пресет — объект JSON {…}'], 'не объект — ошибка')
try:
    shorts.save('news916', '{нет', 'битый')
    check(False, 'битый JSON не сохраняется')
except shorts.PresetError as e:
    check('JSON' in str(e), 'битый JSON не сохраняется', e)
try:
    shorts.save('news916', bad, 'плохой')
    check(False, 'плохой пресет не сохраняется')
except shorts.PresetError:
    check(len(shorts.presets()[0]['versions']) == 1, 'плохой пресет не сохраняется — версий по-прежнему одна')

p2 = copy.deepcopy(p)
p2['layouts']['split']['host']['face_y'] = [1000, 1240]
r = shorts.save('news916', p2, 'лицо в сплите выше', 'alex')
check(r['version'] == 2 and r['active'], 'сохранить — новая версия 2 и действующая', r['version'])
r = shorts.save('news916', json.dumps(p2, ensure_ascii=False), 'то же самое')
check(r.get('same') and r['version'] == 2, 'тот же пресет — без новой версии')
r = shorts.activate('news916', 1)
check(r['version'] == 1 and r['data']['layouts']['split']['host']['face_y'] == p['layouts']['split']['host']['face_y'], '«Вернуть» v1 — действующая v1')
n_act = db.q1("SELECT count(*)::int AS n FROM studio_layout_presets WHERE name = 'news916' AND active")['n']
check(n_act == 1, 'действующая версия всегда одна', n_act)
try:
    shorts.activate('news916', 9)
    check(False, 'нет версии 9 — ошибка')
except LookupError:
    check(True, 'нет версии 9 — ошибка')
check(db.q1("SELECT count(*)::int AS n FROM studio_audit WHERE action LIKE 'layout_preset_%%'")['n'] >= 2, 'сохранение и возврат — в журнале действий')

# ---------- направление: переключатели коротких ----------
d = directions.save('short_day', {'fx_v_script': True, 'v_seconds': 175, 'v_preset': 'news916'}, 'alex')
check(d['fx_v_script'] and d['v_seconds'] == 175, 'переключатель КН1 и длина сохраняются', (d['fx_v_script'], d['v_seconds']))
for bad_v, what in ((5, 'длина 5 с'), (900, 'длина 900 с')):
    try:
        directions.save('short_day', {'v_seconds': bad_v})
        check(False, what + ' — ошибка')
    except ValueError:
        check(True, what + ' — ошибка')
try:
    directions.save('short_day', {'format': 'square'})
    check(False, 'формат square — ошибка')
except ValueError:
    check(True, 'формат square — ошибка')

# ---------- раздел Студии ----------
ov = shorts.overview()
check([x['id'] for x in ov['directions']] == ['short_day'], 'раздел показывает только вертикальные направления', [x['id'] for x in ov['directions']])
check(len(ov['steps']) == 10 and ov['steps'][0]['status'] == 'done', 'шаги плана: 10, первый сделан')
check(set(ov['layouts']) == set(shorts.LAYOUTS), 'подписи шести шаблонов')

# ---------- копия и сервер монтажа ----------
check('studio_layout_presets' in [t for t, _, _ in backup.TABLES], 'копия базы берёт пресеты')
wp = os.path.join(ROOT, 'worker', 'vertical_assets', 'preset_news916.json')
if os.path.exists(wp):
    check(json.load(open(wp, encoding='utf-8')) == shorts.default_preset(), 'пресет Студии = пресет сервера монтажа')
else:
    check(False, 'нет worker/vertical_assets/preset_news916.json')

# ---------- публикация (шаг 8, КН4) ----------
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, script, meta) VALUES ('sd-rec-1', 'short_day', 'vrec', 'preview_ready', %s, '{}'::jsonb) "
     "ON CONFLICT (id) DO UPDATE SET status = 'preview_ready', meta = '{}'::jsonb",
     (json.dumps({'yt_title': 'Главное за день', 'yt_description': 'Пять новостей.\n\n#БезСказок', 'v': {'from': 'news-scr-1'}}, ensure_ascii=False),))
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, youtube_id, meta) VALUES ('news-rec-1', 'news', 'rec', 'published', 'LongVid1', "
     "'{\"script_id\": \"news-scr-1\"}'::jsonb) ON CONFLICT (id) DO NOTHING")
db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES ('main', 'news', 'Новости') ON CONFLICT DO NOTHING")
directions.save('short_day', {'fx_v_publish': False}, 'alex')
try:
    shorts.request_publish('sd-rec-1')
    check(False, 'без «Публикация одной кнопкой (КН4)» — отказ')
except ValueError as e:
    check('КН4' in str(e), 'без «Публикация одной кнопкой (КН4)» — отказ словами', e)
try:
    shorts.request_publish('news-rec-1')
    check(False, 'длинный выпуск этой кнопкой не публикуется')
except ValueError:
    check(True, 'длинный выпуск этой кнопкой не публикуется')
directions.save('short_day', {'fx_v_publish': True}, 'alex')
r = shorts.request_publish('sd-rec-1', 'alex')
st = db.q1("SELECT status FROM k_episodes WHERE id = 'sd-rec-1'")['status']
check(r['ok'] and st == 'v_publish', '«Опубликовать» — в очередь КН4 (v_publish)', st)
try:
    shorts.request_publish('sd-rec-1')
    check(False, 'второй раз из очереди — отказ')
except ValueError:
    check(True, 'второй раз, пока в очереди, — отказ')
check(shorts._long_link({'v': {'from': 'news-scr-1'}}) == 'https://youtu.be/LongVid1', 'ссылка «полный выпуск» — длинный выпуск дня на YouTube')
check(shorts.pub_dir('short_day', 'facebook') == 'news' and shorts.pub_dir('short_day', 'telegram') == 'news', 'своих подключений нет — страница и канал длинных (news)')
db.x("UPDATE studio_directions SET publish_facebook = 'FALSE', publish_telegram = 'TRUE', publish_threads = 'TRUE' WHERE id = 'short_day'")
out = shorts.publish_social('sd-rec-1')
check('threads' not in out['social'] and 'facebook' not in out['social'], 'Threads — никогда, Facebook выключен — не публикуем', list(out['social']))
check(out['social'].get('telegram', {}).get('ok') is False and out['social']['telegram'].get('error'), 'Telegram без канала — ошибка словами, а не падение', out['social'].get('telegram'))
m = db.q1("SELECT meta FROM k_episodes WHERE id = 'sd-rec-1'")['meta']
check((m.get('social') or {}).get('telegram', {}).get('ok') is False, 'итог площадок — в meta.social выпуска')
db.x("UPDATE studio_directions SET publish_telegram = 'FALSE', publish_threads = 'FALSE' WHERE id = 'short_day'")
db.x("DELETE FROM k_episodes WHERE id IN ('sd-rec-1', 'news-rec-1')")

# ---------- статистика коротких (шаг 9, 19.12) ----------
import datetime as _dt  # noqa: E402
from app import config as _cfg, funnel, peers, stats  # noqa: E402
now = _dt.datetime.now(_dt.timezone.utc)
pub8 = (now - _dt.timedelta(days=8)).isoformat()
pub1 = (now - _dt.timedelta(hours=26)).isoformat()
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, youtube_id, script, meta, created_at, updated_at) VALUES "
     "('short_day-20261210-1900-va', 'short_day', 'vrec', 'published', 'ShortA', %s, %s, now() - interval '8 days', now() - interval '8 days'), "
     "('short_day-20261218-1900-vb', 'short_day', 'vrec', 'published', 'ShortB', %s, %s, now() - interval '26 hours', now() - interval '26 hours') "
     "ON CONFLICT (id) DO NOTHING",
     (json.dumps({'yt_title': 'Короткие A'}), json.dumps({'timeline': [{'s': 'published', 'at': pub8}], 'fb_video_id': 'FbA',
                                                          'tg_video': {'message_id': 77, 'url': 'https://t.me/bezskazok/77'},
                                                          'v_result': {'duration': 170.0}}),
      json.dumps({'yt_title': 'Короткие B'}), json.dumps({'timeline': [{'s': 'published', 'at': pub1}], 'v_result': {'duration': 168.0}})))
# нарезки из длинных: шортсы выпуска news (К8-Б, youtube_short)
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, youtube_id, meta, updated_at) VALUES ('news-20261215-1500-rx', 'news', 'rec', 'published', 'LongX', %s, now() - interval '4 days') "
     "ON CONFLICT (id) DO NOTHING", (json.dumps({'timeline': [{'s': 'published', 'at': (now - _dt.timedelta(days=4)).isoformat()}], 'yt_shorts': {'s1': 'CutA', 's2': 'CutB'}}),))
st_rows = [('short_day-20261210-1900-va', 'youtube', 2400, {'avg_pct': 64.5, 'avg_s': 110, 'subs': 7}),
           ('short_day-20261210-1900-va', 'facebook', 900, {'avg_s': 85.0}),
           ('short_day-20261210-1900-va', 'threads', 5000, {}),
           ('short_day-20261218-1900-vb', 'youtube', 800, {'avg_pct': 58.0, 'subs': 2})]
for eid, plat, v, ex in st_rows:
    db.x("INSERT INTO studio_stats (workspace_id, episode_id, platform, views, likes, comments, extra, checked_at) VALUES ('main', %s, %s, %s, 1, 0, %s, now()) "
         "ON CONFLICT (workspace_id, episode_id, platform) DO UPDATE SET views = EXCLUDED.views, extra = EXCLUDED.extra", (eid, plat, v, json.dumps(ex)))
day7 = (now - _dt.timedelta(days=1)).date()
db.x("INSERT INTO studio_stats_daily (workspace_id, day, episode_id, platform, views) VALUES ('main', %s, 'short_day-20261210-1900-va', 'youtube', 2000), "
     "('main', %s, 'short_day-20261210-1900-va', 'facebook', 700), ('main', %s, 'short_day-20261210-1900-va', 'youtube', 2400) ON CONFLICT DO NOTHING",
     (day7, day7, now.date()))
peers.ensure()
for eid, plat, item, pts in (('short_day-20261210-1900-va', 'youtube', '', [(60, 300), (180, 900), (360, 1300), (1440, 2000)]),
                             ('short_day-20261218-1900-vb', 'youtube', '', [(60, 100), (180, 400), (360, 600)]),
                             ('news-20261215-1500-rx', 'youtube_short', 's1', [(60, 150), (180, 450), (360, 700)]),
                             ('news-20261215-1500-rx', 'youtube_short', 's2', [(60, 50), (180, 150), (360, 300)])):
    for a, v in pts:
        db.x("INSERT INTO studio_stats_early (workspace_id, episode_id, platform, item, age_min, views) VALUES ('main', %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
             (eid, plat, item, a, v))
# переходы по /go/ (включено «Считать переходы»): люди, а не превью ботов
_cfg.PUBLIC_URL = _cfg.PUBLIC_URL or 'https://studio.test'
directions.save('short_day', {'fx_v_go': True}, 'alex')
check(directions.get('short_day')['fx_v_go'] is True, 'переключатель «Считать переходы в длинный» сохраняется')
gl = shorts.go_link('short_day-20261210-1900-va', 'short_day', 'facebook', 'https://youtu.be/LongVid1')
check(gl.endswith('/go/fb-kn-20261210-1900-va'), 'ссылка «полный выпуск» через /go/ — своя на площадку', gl)
check(shorts.go_link('short_day-20261210-1900-va', 'short_day', 'facebook', 'https://youtu.be/LongVid1') == gl, 'второй раз — та же ссылка, не новая')
check(shorts.go_link('x', 'short_day', 'telegram', '') == '', 'нет длинного выпуска — ссылки нет (без /go/ в пустоту)')
db.x("UPDATE studio_directions SET fx_tg_stats = 'TRUE' WHERE id IN ('news', 'short_day')")
funnel.go('fb-kn-20261210-1900-va', 'Mozilla/5.0 (iPhone)', '1.1.1.1')
funnel.go('fb-kn-20261210-1900-va', 'Mozilla/5.0 (iPhone)', '1.1.1.1')
funnel.go('fb-kn-20261210-1900-va', 'Mozilla/5.0 (Android)', '2.2.2.2')
funnel.go('fb-kn-20261210-1900-va', 'facebookexternalhit/1.1', '3.3.3.3')
# YouTube-трафик длинного: «Ссылки из шортсов»
db.x("INSERT INTO studio_stats_yt (workspace_id, video_id, kind, day, episode_id, data) VALUES ('main', 'LongX', 'traffic', current_date, 'news-20261215-1500-rx', %s) "
     "ON CONFLICT DO NOTHING", (json.dumps({'sources': {'RELATED_VIDEO': [300, 900], 'SHORTS_CONTENT_LINKS': [100, 400], 'YT_SEARCH': [100, 200]}}),))
check(stats._dests({'meta': {'tg_video': {'message_id': 77, 'url': 'https://t.me/bezskazok/77'}}}).get('telegram', {}).get('id') == '77',
      'видео коротких в Telegram (tg_video) попадает в сбор просмотров с t.me/s/')
sp = shorts.stats_page()
by = {e['id']: e for e in sp['episodes']}
a, b = by.get('short_day-20261210-1900-va'), by.get('short_day-20261218-1900-vb')
check(a and b and 'news-20261215-1500-rx' not in by, 'в статистике коротких — только вертикальные ролики', list(by))
check(a['views'] == 3300 and all(p['platform'] != 'threads' for p in a['platforms']), 'просмотры — YouTube + Facebook, Threads у коротких не считаем', a['views'])
check(a['views_d7'] == {'youtube': 2000, 'facebook': 700}, 'на 7-й день — снимок дня публикация + 7, не сегодняшний', a['views_d7'])
check(b['views_d7'] is None, 'ролику меньше 7 дней — «7-й день» пусто')
check(a['yt_pct'] == 64.5 and a['subs'] == 7 and a['fb_pct'] == 50.0, '% досмотра YouTube, подписки, % досмотра Facebook (85 с из 170)', (a['yt_pct'], a['subs'], a['fb_pct']))
check(a['clicks']['people'] == 2 and a['clicks']['n'] == 3, 'переходы: 2 человека, 3 нажатия, бот соцсети не считается', a['clicks'])
check(a['early']['h3'] == 900, 'ранние просмотры YouTube (3 ч)', a['early'])
S = sp['summary']
check(S['n'] == 2 and S['views'] == 4100 and S['subs'] == 9 and S['clicks'] == 2 and S['views_d7_med'] == 2700, 'итог: роликов, просмотров, подписок, переходов, медиана 7-го дня', S)
vs = {x['age']: x for x in sp['vs_cut']}
check(vs['h3']['short_med'] == 650 and vs['h3']['cut_med'] == 300 and vs['h3']['ratio'] == 2.17, 'против нарезок: медианы ровесников в 3 ч', vs['h3'])
lf = [x for x in sp['long_from_shorts'] if x['video_id'] == 'LongX']
check(lf and lf[0]['from_shorts'] == 100 and lf[0]['share'] == 0.2, 'длинный выпуск: 100 из 500 просмотров — по ссылкам из шортсов', lf)
r1 = shorts.exp_from_template('window_vs_split', 'short_day', 'alex')
r2 = shorts.exp_from_template('window_vs_split', 'short_day', 'alex')
check(r1.get('status') == 'planned' and r1.get('code') == 'KN-WS' and r2.get('same'), 'заготовка эксперимента: запланирован, второй раз не дублируется', (r1.get('status'), r2))
try:
    shorts.exp_from_template('fb_330', 'news')
    check(False, 'заготовка коротких — только вертикальному направлению')
except ValueError:
    check(True, 'заготовка коротких — только вертикальному направлению')
check(any(x['code'] == 'KN-WS' for x in shorts.stats_page()['experiments']), 'эксперимент виден в статистике коротких')
check([s_ for s_ in shorts.STEPS if s_[0] == 9][0][3] == 'done', 'шаг 9 отмечен в разделе Студии')

db.x("DELETE FROM studio_directions WHERE id = 'hz'")
print('ИТОГ:', 'всё хорошо' if not fails else f'ошибок: {fails}')
sys.exit(1 if fails else 0)
