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
check(all(d[k] for k in ('fx_v_script', 'fx_v_inserts', 'fx_v_montage', 'fx_v_publish')), 'процессы КН1–КН4 включены (Алекс 19.12: «включай»)')
check(d['publish_youtube'] and d['publish_facebook'] and d['publish_telegram'] and not d['publish_threads'], 'публикация: YouTube, Facebook, Telegram; Threads — никогда')
check(d['fx_comments'] and d['fx_retention_plus'] and d['fx_month_stats'], 'статистика как у длинных: комментарии, удержание подробно, месяц и эксперименты')
check('провокация' in d['style_prompt'] and 'самоирони' in d['style_prompt'], 'стиль коротких: мнение с провокацией и самоиронией (Алекс 19.12)')
check(d['fx_v_word_hl'] and d['fx_v_plates'] and d['fx_v_len_check'], 'оформление по умолчанию включено')
check(d.get('fx_early_stats') is True and d.get('fx_yt_deep') is True, 'статистика коротких: просмотры первых суток и YouTube подробно — включены (только сбор чисел)')
check(d['hashtags'] == '#БезСказок #ГлавноеЗаДень #новости', 'хэштеги коротких: + #ГлавноеЗаДень (19.12)', d['hashtags'])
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
bad['layouts']['host']['subs']['y'] = 1700   # v2 (19.12): низ безопасной зоны — 1520
bad['layouts']['split']['insert']['h'] = 1000
bad['layouts']['split']['insert']['y'] = 600
bad['layouts']['window']['window']['y'] = 100
del bad['layouts']['card']
errs = shorts.validate(bad)
check(any('host.subs.y' in e for e in errs), 'субтитры ниже 1520 (подписи площадок) — ошибка', errs)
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
# 22.12 (задача 74): страница выпуска и «Опубликовать везде» у короткого вели в К6 — путь длинных (publish_requested). Теперь — в КН4
from app import meta as metamod, pubtexts, services, telegram as tgmod  # noqa: E402
def _again(st='preview_ready', meta='{"final_url": "https://x/final.mp4"}'):  # noqa: E302
    db.x('UPDATE k_episodes SET status = %s, meta = %s::jsonb, youtube_id = NULL WHERE id = %s', (st, meta, 'sd-rec-1'))
def _st():  # noqa: E302
    return db.q1("SELECT status FROM k_episodes WHERE id = 'sd-rec-1'")['status']
_again()
check(services.is_vertical('sd-rec-1') and not services.is_vertical('news-rec-1') and not services.is_vertical('нет-такого'), 'короткий узнаём по формату направления')
e9 = services.episode_action('sd-rec-1', 'publish', 'alex')
check(_st() == 'v_publish', '«Опубликовать» на странице выпуска: короткий — в очередь КН4, а не К6', _st())
check(bool(db.q1("SELECT 1 AS x FROM k_episodes WHERE id = 'sd-rec-1' AND meta ? 'vpub'")), 'и тексты зафиксированы (meta.vpub), как кнопкой в «Коротких новостях»')
_again()
r9 = metamod.publish_all('sd-rec-1', actor='alex')
check(r9['ok'] and _st() == 'v_publish', '«Опубликовать везде» у короткого — тоже КН4', (r9, _st()))
_again('partial', '{"final_url": "https://x/final.mp4"}')
db.x("UPDATE k_episodes SET youtube_id = 'ShortVid1' WHERE id = 'sd-rec-1'")
metamod.publish_all('sd-rec-1', actor='alex')
check(_st() == 'v_publish', 'вышел не везде (YouTube есть) — «Опубликовать» догружает остальное через КН4', _st())
_again()
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, meta) VALUES ('news-rec-2', 'news', 'rec', 'preview_ready', '{\"final_url\": \"https://x/f.mp4\"}'::jsonb) "
     "ON CONFLICT (id) DO UPDATE SET status = 'preview_ready', meta = EXCLUDED.meta")
due9 = {x['id'] for x in pubtexts.due()}
check('news-rec-2' in due9 and 'sd-rec-1' not in due9, 'тексты площадок Claude сам пишет только длинным: короткому их уже написал КН1', due9)
services.episode_action('news-rec-2', 'publish', 'alex')
check(db.q1("SELECT status FROM k_episodes WHERE id = 'news-rec-2'")['status'] == 'publish_requested', 'длинный — как раньше, через К6')
db.x("UPDATE k_episodes SET status = 'published', meta = '{\"final_url\": \"https://x/final.mp4\"}'::jsonb WHERE id = 'sd-rec-1'")
check(services._social_todo({'id': 'sd-rec-1', 'mode': 'vrec', 'status': 'published', 'meta': {}}, {'final_url': 'x'}) == [], 'кнопок «В Facebook», «В Telegram» от длинных у короткого нет')
e9 = services.episode('sd-rec-1')
check(e9['format'] == 'vertical' and e9['inserts_redo'] is None, 'страница короткого: формат есть, «не получились вставки» не пугает (файлы — от длинного)', (e9['format'], e9['inserts_redo']))
try:
    services.redo_inserts('sd-rec-1', 'alex')
    check(False, 'фабрику длинных для короткого не запускаем')
except ValueError as e:
    check('длинного' in str(e), 'фабрику длинных для короткого не запускаем — отказ словами', e)
# Facebook: обложка 1280×720 первой секундой — только у длинных (в ролике 9:16 она вышла бы полосой с чёрными полями)
_keep = (metamod.conn, metamod.vault.unseal, metamod._final_path, metamod._fb_version, metamod._fb_chunked, tgmod._out)
seen9 = []
metamod.conn = lambda kind, did, ws=None: {'pages': [{'id': 'p1', 'enc': 'x'}], 'page_id': 'p1'}
metamod.vault.unseal = lambda x: 'token'
metamod._final_path = lambda eid: '/x/final.mp4'
metamod._fb_version = lambda eid: seen9.append(('intro', eid)) or '/x/final_fb.mp4'
metamod._fb_chunked = lambda page, token, path, title, descr, thumb: seen9.append((path, thumb)) or 'v1'
tgmod._out = lambda eid, name: '/x/' + name
metamod._fb_publish('sd-rec-1', 'Т', 'о', 'main', did='news')
check(seen9 == [('/x/final.mp4', '')], 'короткий на Facebook — готовый ролик 9:16 без приклеенной обложки 16:9', seen9)
seen9.clear()
metamod._fb_publish('news-rec-2', 'Т', 'о', 'main', did='news')
check(seen9 == [('intro', 'news-rec-2'), ('/x/final_fb.mp4', '/x/cover.jpg')], 'длинный на Facebook — как раньше: обложка первой секундой', seen9)
metamod.conn, metamod.vault.unseal, metamod._final_path, metamod._fb_version, metamod._fb_chunked, tgmod._out = _keep
db.x("DELETE FROM k_episodes WHERE id = 'news-rec-2'")
_again(meta='{}')
shorts.request_publish('sd-rec-1', 'alex')   # дальше тест ждёт выпуск в очереди с зафиксированными текстами
check(shorts._long_link({'v': {'from': 'news-scr-1'}}) == 'https://youtu.be/LongVid1', 'ссылка «полный выпуск» — длинный выпуск дня на YouTube')
check(shorts.pub_dir('short_day', 'facebook') == 'news' and shorts.pub_dir('short_day', 'telegram') == 'news', 'своих подключений нет — страница и канал длинных (news)')
db.x("UPDATE studio_directions SET publish_facebook = 'FALSE', publish_telegram = 'TRUE', publish_threads = 'TRUE' WHERE id = 'short_day'")
out = shorts.publish_social('sd-rec-1')
check('threads' not in out['social'] and 'facebook' not in out['social'], 'Threads — никогда, Facebook выключен — не публикуем', list(out['social']))
check(out['social'].get('telegram', {}).get('ok') is False and out['social']['telegram'].get('error'), 'Telegram без канала — ошибка словами, а не падение', out['social'].get('telegram'))
m = db.q1("SELECT meta FROM k_episodes WHERE id = 'sd-rec-1'")['meta']
check((m.get('social') or {}).get('telegram', {}).get('ok') is False, 'итог площадок — в meta.social выпуска')
db.x("UPDATE studio_directions SET publish_telegram = 'FALSE', publish_threads = 'FALSE' WHERE id = 'short_day'")

# ---------- тексты под площадки (22.12, задача 69) ----------
vp = db.q1("SELECT meta->'vpub' AS v FROM k_episodes WHERE id = 'sd-rec-1'")['v']
check(vp and vp['youtube']['title'] == 'Главное за день' and vp['by'] == 'old' and '#БезСказок' in vp['youtube']['description'],
      'старый сценарий (без script.pub): «Опубликовать» всё равно фиксирует тексты в meta.vpub', vp)
PUB = {'v': 1, 'question': 'Чинить мост или нет?', 'topics': ['Крымский мост: 20+ попаданий', 'Запорожье: 782 удара'], 'tags': ['#КрымскийМост', '#Запорожье'],
       'youtube': {'title': 'Крымский мост: поездов нет', 'description': 'Поезда объявили — и тихо стёрли.\n\nЗа 3 минуты:\n— Крымский мост: 20+ попаданий\n— Запорожье: 782 удара\n\nЧинить мост или нет?\n\n#БезСказок #КрымскийМост'},
       'facebook': {'text': 'Мост: больше 20 попаданий.\n\nЧинить мост или нет?\n\n#БезСказок #КрымскийМост'}, 'telegram': {'text': '— Крымский мост: 20+ попаданий\n— Запорожье: 782 удара'}, 'pin': 'Чинить мост или нет?'}
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, script, meta) VALUES ('sd-rec-2', 'short_day', 'vrec', 'preview_ready', %s, %s)",
     (json.dumps({'title': 'Мост', 'yt_title': 'старый заголовок', 'yt_description': 'старое', 'v': {'from': 'news-scr-1'}, 'pub': PUB}, ensure_ascii=False),
      json.dumps({'v_result': {'duration': 170, 'intro': {'style': 'stamp', 'seconds': 1.2}}})))
plan_now = shorts._plan_now
shorts._plan_now = lambda eid, ws: ({'stories': [{'title': 'Крымский мост: 20+ попаданий', 't0': 3.1}, {'title': 'Запорожье: 782 удара', 't0': 64.9}]}, None)
t = shorts.texts_view('sd-rec-2')
check(t['by'] == 'kn1' and t['can_edit'] and t['youtube']['title'] == 'Крымский мост: поездов нет', 'тексты пишет КН1 — Студия показывает их, а не старое описание', t['youtube'])
check('0:04 Крымский мост: 20+ попаданий' in t['youtube']['description'] and '1:06 Запорожье: 782 удара' in t['youtube']['description'],
      'после монтажа у тем стоит время (со сдвигом на заставку)', t['youtube']['description'])
check(len(t['tags']) <= 5 and t['tags'][0] == '#БезСказок' and '#КрымскийМост' in t['tags'], 'хэштеги: не больше 5, канал первым', t['tags'])
r = shorts.texts_save('sd-rec-2', {'youtube': {'title': 'Мост: поезда отменили', 'description': t['youtube']['description'] + '\nhttps://youtu.be/X'}, 'facebook': {'text': 'Коротко. https://a.b #1 #2 #3 #4 #5 #6'}, 'pin': 'А вы как думаете?'}, 'alex')
raw = db.q1("SELECT script FROM k_episodes WHERE id = 'sd-rec-2'")['script']
check(raw['pub']['youtube']['title'] == raw['yt_title'] == 'Мост: поезда отменили' and '— Крымский мост: 20+ попаданий' in raw['pub']['youtube']['description']
      and '0:04' not in raw['pub']['youtube']['description'], 'правка сохраняется, время тем не «впекается» (после пересборки оно другое)', raw['pub']['youtube'])
check(raw['title'] == 'Мост' and raw['v'] == {'from': 'news-scr-1'} and raw['pub']['telegram']['text'].startswith('— Крымский'), 'остальной сценарий и непоправленные тексты — как были')
check(len(r['warn']) == 3 and r['pin'] == 'А вы как думаете?', 'ссылки и лишние хэштеги — подсказкой, не запретом', r['warn'])
try:
    shorts.texts_save('sd-rec-2', {'youtube': {'title': '  '}})
    check(False, 'пустой заголовок — ошибка')
except ValueError:
    check(True, 'пустой заголовок — ошибка')
shorts.texts_save('sd-rec-2', {'facebook': {'text': PUB['facebook']['text']}, 'youtube': {'title': 'Мост: поезда отменили', 'description': PUB['youtube']['description']}}, 'alex')
shorts.request_publish('sd-rec-2', 'alex')
vp = db.q1("SELECT meta->'vpub' AS v FROM k_episodes WHERE id = 'sd-rec-2'")['v']
check(vp['youtube']['title'] == 'Мост: поезда отменили' and '0:04 Крымский мост' in vp['youtube']['description'] and vp['pin'] == 'А вы как думаете?', '«Опубликовать» — в КН4 уходит ровно поправленное', vp['youtube'])
try:
    shorts.texts_save('sd-rec-2', {'pin': 'поздно'})
    check(False, 'в очереди на публикацию тексты не меняются')
except ValueError:
    check(True, 'в очереди на публикацию тексты не меняются')
from app import meta as _meta  # noqa: E402
sent, fb_publish, tg_video = {}, _meta._fb_publish, shorts._tg_video
_meta._fb_publish = lambda eid, title, text, ws, did='': sent.update(fb=(title, text)) or {'ok': True, 'id': 'FB1', 'url': 'https://fb/1'}
shorts._tg_video = lambda eid, ws, did, title, body, link, tags: sent.update(tg=(title, body, link, tags)) or {'ok': True, 'id': 5, 'url': 'https://t.me/x/5'}
db.x("UPDATE studio_directions SET publish_facebook = 'TRUE', publish_telegram = 'TRUE' WHERE id = 'short_day'")
out = shorts.publish_social('sd-rec-2')
_meta._fb_publish, shorts._tg_video, shorts._plan_now = fb_publish, tg_video, plan_now
check(out['ok'] and sent['fb'][1] == PUB['facebook']['text'] and 'http' not in sent['fb'][1], 'Facebook — свой текст, без ссылки', sent.get('fb'))
check(sent['tg'][2].endswith('LongVid1') and '0:04 Крымский мост' in sent['tg'][1], 'Telegram — темы со временем и ссылка на длинный (там она нажимается)', sent.get('tg'))
try:
    shorts.texts_view('news-rec-1')
    check(False, 'тексты длинного выпуска здесь не показываем')
except (ValueError, LookupError):
    check(True, 'тексты длинного выпуска здесь не показываем')
db.x("UPDATE studio_directions SET publish_facebook = 'FALSE', publish_telegram = 'FALSE' WHERE id = 'short_day'")
db.x("DELETE FROM k_episodes WHERE id IN ('sd-rec-1', 'sd-rec-2', 'news-rec-1')")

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
                             ('news-20261215-1500-rx', 'youtube_short', 's2', [(60, 50), (180, 150), (360, 300)]),
                             ('news-20261215-1500-rx', 'youtube_short', 's3', [(60, 0), (180, 1), (360, 1)])):   # закрытый — не ровесник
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
check([s_ for s_ in shorts.STEPS if s_[0] == 10][0][3] == 'done', 'шаг 10: заставка выбрана — сделан')

# ---------- длинные и короткие рядом (19.12) ----------
pd = (now - _dt.timedelta(days=3))   # не 2: «Короткие B» вышли 26 часов назад, и с полуночи до двух ночи по Софии это тот же день — тест падал сам по себе
for eid, did, mode, vr in (('news-20261217-1500-pl', 'news', 'rec', {}), ('short_day-20261217-1900-ps', 'short_day', 'vrec', {'duration': 170.0})):
    db.x("INSERT INTO k_episodes (id, direction_id, mode, status, youtube_id, script, meta, updated_at) VALUES (%s, %s, %s, 'published', %s, %s, %s, %s) "
         "ON CONFLICT (id) DO NOTHING", (eid, did, mode, 'Y' + eid[-2:], json.dumps({'yt_title': eid}),
                                         json.dumps({'timeline': [{'s': 'published', 'at': pd.isoformat()}], 'fb_video_id': 'F' + eid[-2:], 'v_result': vr,
                                                     'stats': {'total_ms': 1200000} if mode == 'rec' else {}}), pd))
for eid, plat, v, lk, cm, ex in (('news-20261217-1500-pl', 'youtube', 1000, 10, 2, {'avg_pct': 31.0}), ('news-20261217-1500-pl', 'facebook', 2000, 20, 4, {'shares': 6, 'avg_s': 120}),
                                 ('short_day-20261217-1900-ps', 'youtube', 3000, 60, 15, {'avg_pct': 66.0}), ('short_day-20261217-1900-ps', 'facebook', 1000, 30, 12, {'shares': 3, 'avg_s': 85})):
    db.x("INSERT INTO studio_stats (workspace_id, episode_id, platform, views, likes, comments, extra, checked_at) VALUES ('main', %s, %s, %s, %s, %s, %s, now()) "
         "ON CONFLICT (workspace_id, episode_id, platform) DO UPDATE SET views = EXCLUDED.views, likes = EXCLUDED.likes, comments = EXCLUDED.comments, extra = EXCLUDED.extra",
         (eid, plat, v, lk, cm, json.dumps(ex)))
cmpd = shorts.compare(30)
day = pd.astimezone(__import__('zoneinfo').ZoneInfo('Europe/Sofia')).date().isoformat()
row = next((x for x in cmpd['days'] if x['day'] == day), None)
check(row and row['long'] and row['long']['id'] == 'news-20261217-1500-pl' and row['short'] and row['short']['id'] == 'short_day-20261217-1900-ps',
      'сравнение: длинный и короткий одного дня — одной строкой', row and (row['long'] or {}).get('id'))
fbl, fbs = row['long']['plats']['facebook'], row['short']['plats']['facebook']
check(fbl['react_1000'] == 15.0 and fbs['react_1000'] == 45.0 and fbs['com_1000'] == 12.0 and fbl['com_1000'] == 2.0,
      'Facebook: реакции и комментарии на 1000 просмотров (длинный 15 и 2, короткий 45 и 12)', (fbl, fbs))
check(fbl['pct'] == 10.0 and fbs['pct'] == 50.0 and row['short']['plats']['youtube']['pct'] == 66.0, '% досмотра: Facebook — средний просмотр / длина, YouTube — Analytics')
fbsum = next(r for r in cmpd['summary'] if r['platform'] == 'facebook')
check(fbsum['long']['n'] >= 1 and fbsum['short']['n'] >= 1 and fbsum.get('react_x') is not None, 'итог по площадке: медианы и «короткие / длинные»', fbsum)
check(cmpd['both_days'] >= 1 and cmpd['hints'], 'есть подсказки, что улучшать', cmpd['hints'][:1])
sd = {g['id']: g for g in stats.directions()['directions']}
check(sd.get('short_day', {}).get('format') == 'vertical' and sd.get('news', {}).get('format') == 'horizontal', 'статистика: у направления виден формат (вкладка «Новости · короткие» рядом с длинными)')

# ---------- монтажный стол коротких (19.12) ----------
import tempfile  # noqa: E402
from app import montage  # noqa: E402
_cfg.MEDIA_DIR = tempfile.mkdtemp(prefix='vdesk_')
DE = 'short_day-20261219-1900-vd'
for sub in ('v', 'v_work/inserts', 'v_inserts'):
    os.makedirs(os.path.join(_cfg.MEDIA_DIR, DE, sub), exist_ok=True)
for f in ('v/proxy.mp4', 'v_work/inserts/card_3.png', 'v_inserts/x.mp4'):
    open(os.path.join(_cfg.MEDIA_DIR, DE, f), 'wb').write(b'0')
M = '/data/media/' + DE
PLAN = {'segments': [{'t0': 0, 't1': 3.0, 'layout': 'host'},
                     {'t0': 3.0, 't1': 6.5, 'layout': 'split', 'insert': {'path': M + '/v_work/inserts/card_3.png', 'kind': 'card', 'marker': '3'}},
                     {'t0': 6.5, 't1': 10.0, 'layout': 'close'},
                     {'t0': 10.0, 't1': 13.0, 'layout': 'voice', 'insert': {'path': M + '/v_inserts/x.mp4', 'kind': 'video', 'source': 'Труха', 'marker': '8'}}],
        'words': [[0.1, 0.4, 'Главное'], [0.5, 0.9, 'за'], [1.0, 1.4, 'день.'], [3.2, 3.6, 'Крымский'], [3.7, 4.1, 'мост,'], [10.2, 10.6, 'мост']],
        'stories': [{'t0': 3.0, 'title': 'Удар по мосту'}], 'keep': [[0, 13]], 'prepared': {'proxy': M + '/v/proxy.mp4'}, 'preset': {'name': 'news916'}}
json.dump(PLAN, open(os.path.join(_cfg.MEDIA_DIR, DE, 'v_work', 'v_plan.json'), 'w'), ensure_ascii=False)
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, preview_url, script, meta) VALUES (%s, 'short_day', 'vrec', 'preview_ready', 'https://m/x.mp4', %s, %s) "
     "ON CONFLICT (id) DO NOTHING", (DE, json.dumps({'yt_title': 'Короткие стол'}), json.dumps({'v_result': {'duration': 13.0, 'check': {'warnings': ['w1']}}})))
calls = []


def fake_worker(method, path, timeout=60, **kw):
    calls.append((method, path, kw.get('json')))
    if path == '/vertical/check':
        segs = kw['json']['plan']['segments']
        bad = [f'план {i + 1}: шаблону «{s["layout"]}» нужна вставка' for i, s in enumerate(segs) if s['layout'] in ('split', 'window', 'voice', 'card') and not s.get('insert')]
        return {'ok': not bad, 'errors': bad, 'warnings': ['длина 13.0 с — норма 170 ± 5 с'], 'stats': {'host_share': 0.6}}
    if path == '/vertical/render':
        return {'job_id': 'J1'}
    if path.startswith('/jobs/'):
        return JOBS_NOW
    raise AssertionError(path)


montage._worker = fake_worker
dv = shorts.desk_view(DE)
check(dv['can_edit'] and len(dv['segments']) == 4 and dv['segments'][1]['insert']['marker'] == '3', 'стол: план из файла КН3, планы и вставки видны', dv['reason'])
check(dv['segments'][1]['options'] == list(shorts.WITH_INSERT) and dv['segments'][0]['options'] == list(shorts.NO_INSERT), 'у вставки — 4 шаблона, без вставки — ведущий/крупно')
check(dv['segments'][1]['insert']['asset'].startswith('/api/shorts/asset?p=') and dv['segments'][3]['insert']['video'], 'миниатюры вставок — через Студию, видео отмечено')
check(dv['segments'][1]['text'] == 'Крымский мост,', 'что звучит на плане — слова плана', dv['segments'][1]['text'])
check(shorts.asset_path(DE + '/v_inserts/x.mp4').endswith('x.mp4'), 'файл вставки KN2 открывается')
for bad in ('../../etc/passwd', DE + '/v/proxy.mp4', DE + '/v_work/v_plan.json'):
    try:
        shorts.asset_path(bad)
        check(False, 'чужой файл не отдаётся: ' + bad)
    except LookupError:
        check(True, 'чужой файл не отдаётся: ' + bad)
new, n = shorts.desk_build(PLAN, {'segments': [{'i': 1, 'layout': 'window'}, {'i': 3, 'remove': True}, {'i': 2, 'layout': 'host'}],
                                  'stories': [{'i': 0, 'title': 'Мост снова горит'}], 'words': [{'from': 'мост', 'to': 'Мост'}]})
check(n == 6 and new['segments'][1]['layout'] == 'window' and 'insert' not in new['segments'][3] and new['segments'][3]['layout'] == 'host',
      'правки: шаблон, убрать вставку (там ведущий), плашка, слово во всех местах', n)
check(new['words'][4][2] == 'Мост,' and new['words'][5][2] == 'Мост' and new['stories'][0]['title'] == 'Мост снова горит' and PLAN['segments'][3].get('insert'),
      'слово меняется с сохранением знаков; исходный план не тронут')
for bad, why in (({'segments': [{'i': 0, 'layout': 'split'}]}, 'без вставки «сплит» нельзя'), ({'segments': [{'i': 9, 'layout': 'host'}]}, 'нет такого плана'),
                 ({'segments': [{'i': 0, 'remove': True}]}, 'убрать вставку там, где её нет'), ({'words': [{'from': 'Кремль', 'to': 'Х'}]}, 'слова нет в субтитрах'),
                 ({'stories': [{'i': 0, 'title': ''}]}, 'пустой заголовок плашки')):
    try:
        shorts.desk_build(PLAN, bad)
        check(False, 'отказ: ' + why)
    except shorts.DeskError as e:
        check(True, 'отказ словами: ' + why, e)
# (19.12) вид этого ролика вручную: плашки и заставка — для теста на настоящем ролике
nl, k1 = shorts.desk_build(PLAN, {'look': {'plates': 'red', 'intro': 'brand'}})
check(k1 == 1 and nl['look'] == {'plates': 'red', 'intro': 'brand'} and 'look' not in PLAN, 'стол: вид ролика вручную — одна правка, исходный план не тронут', nl.get('look'))
nl2, k2 = shorts.desk_build(nl, {'look': {'plates': '', 'intro': 'brand'}})
check(k2 == 1 and nl2['look'] == {'intro': 'brand'}, 'стол: «по дням» убирает выбор плашек', nl2.get('look'))
nl3, k3 = shorts.desk_build(nl2, {'look': {'plates': '', 'intro': ''}})
check(k3 == 1 and 'look' not in nl3 and shorts.desk_build(nl3, {'look': {'plates': ''}})[1] == 0, 'стол: всё «по дням» — как в пресете; без изменений — 0 правок')
try:
    shorts.desk_build(PLAN, {'look': {'plates': 'green'}})
    check(False, 'стол: незнакомый вид — отказ')
except shorts.DeskError as e:
    check(True, 'стол: незнакомый вид — отказ словами', e)
r = shorts.desk_apply(DE, {'segments': [{'i': 1, 'layout': 'card'}], 'check_only': True})
check(r['ok'] and r['changes'] == 1 and not any(c[1] == '/vertical/render' for c in calls), '«Проверить» — правила без сборки')
try:
    shorts.desk_apply(DE, {})
    check(False, 'без правок — отказ')
except shorts.DeskError:
    check(True, 'без правок пересобирать нечего')
r = shorts.desk_apply(DE, {'segments': [{'i': 1, 'layout': 'window'}], 'stories': [{'i': 0, 'title': 'Мост снова горит'}]}, 'alex')
st = db.q1('SELECT status FROM k_episodes WHERE id = %s', (DE,))['status']
v = db.get_setting('vdesk:' + DE)
check(r['ok'] and st == 'rendering' and v['job']['status'] == 'running' and v['next']['segments'][1]['layout'] == 'window' and v['auto']['segments'][1]['layout'] == 'split',
      'пересборка: задача на сервере монтажа, выпуск «монтируется», первый план запомнен', (st, v['job']))
check(calls[-1][1] == '/vertical/render' and calls[-1][2]['episode_id'] == DE, 'сервер монтажа получил новый план')
check(not shorts.desk_view(DE)['can_edit'], 'пока собирается — править нельзя')
JOBS_NOW = {'status': 'running'}
check(shorts.desk_poll_once() == 0, 'задача ещё идёт — ждём')
JOBS_NOW = {'status': 'done', 'result': {'duration': 13.1, 'len_ok': False, 'segments': 4, 'check': {'warnings': ['w2'], 'stats': {'host_share': .55}},
                                         'file_check': {'stop': ['губы мимо голоса: картинка раньше голоса на 0,4 с (0:05)'], 'warn': [], 'lips': {'ok': 6}}}}
check(shorts.desk_poll_once() == 1, 'задача закончилась — стол это видит')
e2 = db.q1('SELECT status, meta FROM k_episodes WHERE id = %s', (DE,))
v = db.get_setting('vdesk:' + DE)
check(e2['status'] == 'preview_ready' and e2['meta']['v_result']['duration'] == 13.1 and e2['meta']['v_result']['check']['warnings'] == ['w2'],
      'готово: прежний статус, новые длина и проверка', e2['meta']['v_result'])
check(e2['meta']['file_check']['stop'] and 'губы мимо голоса' in (db.q1("SELECT text FROM studio_outbox WHERE text LIKE '%%Стол коротких%%' ORDER BY id DESC LIMIT 1") or {}).get('text', ''),
      'сервер нашёл брак в новой сборке — в карточке и в сообщении', e2['meta'].get('file_check'))
check([e['stop'] for e in shorts.overview()['episodes'] if e['id'] == DE] == [['губы мимо голоса: картинка раньше голоса на 0,4 с (0:05)']], 'и на экране «Короткие новости»: вместо «Готов к проверке» — причина')
check(v['cur']['segments'][1]['layout'] == 'window' and v['next'] is None and v['job']['status'] == 'done', 'новый план — действующий')
dv2 = shorts.desk_view(DE)
check(dv2['edited'] and dv2['segments'][1]['layout'] == 'window' and dv2['stories'][0]['title'] == 'Мост снова горит', 'стол показывает план с правками и «с правками»')
check(db.q1("SELECT count(*)::int AS n FROM studio_outbox WHERE text LIKE '%%Стол коротких%%пересобран%%'")['n'] == 1, 'в бот — «пересобран с правками»')
r = shorts.desk_apply(DE, {'revert': True}, 'alex')
check(calls[-1][2]['plan']['segments'][1]['layout'] == 'split', '«Вернуть как было» — первый план КН3')
JOBS_NOW = {'status': 'error', 'error': 'нет файла вставки'}
shorts.desk_poll_once()
e3 = db.q1('SELECT status FROM k_episodes WHERE id = %s', (DE,))['status']
v = db.get_setting('vdesk:' + DE)
check(e3 == 'preview_ready' and v['cur']['segments'][1]['layout'] == 'window' and v['job']['status'] == 'error', 'не собралось — прежний ролик и план, ошибка видна', v['job'])
db.x("UPDATE k_episodes SET status = 'published' WHERE id = %s", (DE,))
check(not shorts.desk_view(DE)['can_edit'] and 'до публикации' in shorts.desk_view(DE)['reason'], 'опубликованный — только смотреть')
db.x("UPDATE k_episodes SET status = 'preview_ready' WHERE id = %s", (DE,))
os.remove(os.path.join(_cfg.MEDIA_DIR, DE, 'v', 'proxy.mp4'))
check('Лёгкой копии' in shorts.desk_view(DE)['reason'], 'лёгкой копии нет (папка убрана) — пересобрать нельзя, причина словами')
try:
    shorts.desk_view('news-rec-1')
    check(False, 'длинный выпуск — не на стол коротких')
except (ValueError, LookupError):
    check(True, 'длинный выпуск — не на стол коротких')

# КН2 в «Обзоре»: у сценария коротких видно, сколько вставок 9:16 готово
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, script) VALUES ('short_day-scr-kn2', 'short_day', 'sources', 'script_ready', %s) ON CONFLICT (id) DO NOTHING",
     (json.dumps({'title': 'Сценарий', 'v': {'kn2': {'ready_n': 11, 'total': 12, 'maps': 1}}}),))
ov = {e['id']: e for e in shorts.overview()['episodes']}
check((ov.get('short_day-scr-kn2') or {}).get('kn2', {}).get('ready_n') == 11, 'обзор: у сценария коротких — итог КН2 (11 из 12)')

# ---------- пресет v2 на живой базе (19.12): первая версия не правлена руками → новая версия из файла, заставка включена ----------
db.x("DELETE FROM studio_layout_presets WHERE name = 'news916'")
old_p = shorts.default_preset()
old_p['safe']['bottom'] = 672
for k in ('host', 'close', 'window', 'voice', 'card'):
    old_p['layouts'][k]['subs'].pop('x', None)
    old_p['layouts'][k]['subs']['y'] = 1236
db.x("INSERT INTO studio_layout_presets (workspace_id, name, version, data, active, note, created_by) VALUES ('main', 'news916', 1, %s, TRUE, 'v1', 'claude')",
     (json.dumps(old_p, ensure_ascii=False),))
db.x("UPDATE studio_directions SET fx_v_intro = 'FALSE' WHERE id = 'short_day'")
db.x("DELETE FROM studio_settings WHERE key = 'mig:preset_v2_1912'")
shorts.ensure()
act = shorts.preset('news916')
check(act['version'] == 2 and act['data']['layouts']['host']['subs']['y'] == shorts.default_preset()['layouts']['host']['subs']['y'] and act['data']['intro']['style'] == 'cover',
      'живая база: v1 → новая версия из файла (субтитры внизу, заставка-обложка), v1 можно вернуть', (act['version'], act['note']))
check(directions.get('short_day')['fx_v_intro'] is True, 'заставка у коротких включена')
shorts.ensure()
check(shorts.preset('news916')['version'] == 2, 'повторный старт новую версию не делает')

# ---------- пресет v3 (19.12, скрины Shorts / Reels / Facebook): живой v2 из файла → v3 ----------
db.x("DELETE FROM studio_layout_presets WHERE name = 'news916'")
v2 = shorts.default_preset()
v2['safe'] = {'top': 288, 'bottom': 400, 'right': 150}
for k in ('host', 'close', 'window', 'voice', 'card'):
    v2['layouts'][k]['subs']['y'] = 1500
v2['layouts']['window']['window']['x'] = 40
for k in ('cards',):
    v2.pop(k, None)
v2['plates'].pop('style', None); v2['plates'].pop('rotate', None)
for k in ('variant', 'rotate', 'badge'):
    v2['intro'].pop(k, None)
check(not shorts.validate(v2), 'пресет v2 (без новых ключей) по-прежнему годится', shorts.validate(v2))
db.x("INSERT INTO studio_layout_presets (workspace_id, name, version, data, active, note, created_by) VALUES ('main', 'news916', 2, %s, TRUE, 'v2', 'claude')",
     (json.dumps(v2, ensure_ascii=False),))
db.x("DELETE FROM studio_settings WHERE key = 'mig:preset_v3_1912'")
shorts.ensure()
act = shorts.preset('news916')
d3 = act['data']
check(act['version'] == 3 and d3['safe'].get('side') == 70 and d3['layouts']['host']['subs']['y'] == 1590 and d3['layouts']['window']['window']['x'] == 70,
      'живая база: v2 → v3 (субтитры 1590 над подписью Instagram, поля 70 px — телефоны режут края)', (act['version'], d3['safe']))
check(d3['plates'].get('style') == 'rotate' and d3['cards'].get('theme') == 'mix' and d3['intro'].get('badge') == 'pill' and d3['intro'].get('variant') == 'rotate',
      'v3: плашки и заставка по дням для теста, карточки mix, плашка «● БЕЗ СКАЗОК» с датой')
shorts.ensure()
check(shorts.preset('news916')['version'] == 3, 'v3: повторный старт новую версию не делает')
for key, bad, why in ((('plates',), {'style': 'green'}, 'plates.style'), (('cards',), {'theme': 'pink'}, 'cards.theme'),
                      (('plates',), {'style': 'rotate', 'rotate': ['red', 'blue']}, 'plates.rotate'), (('safe',), {'top': 288, 'bottom': 330, 'side': 400}, 'safe')):
    q = copy.deepcopy(d3)
    q[key[0]] = dict(q.get(key[0]) or {}, **bad)
    check(any(why in e for e in shorts.validate(q)), 'v3: неправильное ' + why + ' не пройдёт', shorts.validate(q))
q = copy.deepcopy(d3)
q['intro']['badge'] = 'star'
check(any('intro.badge' in e for e in shorts.validate(q)), 'v3: неправильная плашка заставки не пройдёт')

# ---------- заставка в пресете (19.12) ----------
pi = shorts.default_preset()
check(pi.get('intro', {}).get('style') == 'cover' and not shorts.validate(pi), 'в пресете заставка-обложка (как у длинных), пресет годится')
for bad, why in (({'style': 'radar', 'title': 'x'}, 'style'), ({'style': 'stamp', 'title': ''}, 'title'), ({'style': 'stamp', 'title': 'x', 'stamp_s': 3}, 'stamp_s')):
    q = copy.deepcopy(pi)
    q['intro'] = bad
    check(any(why in e for e in shorts.validate(q)), 'заставка: неправильное ' + why + ' не пройдёт', shorts.validate(q))
q = copy.deepcopy(pi)
q.pop('intro')
check(not shorts.validate(q), 'пресет без заставки (v1 в базе) тоже годится — сервер монтажа возьмёт свою')

# по виду (KN-PL, KN-IN): ролики с look из итога монтажа
bl = shorts.by_look([{'look': {'plates': 'red', 'intro': 'photo'}, 'views': 1000, 'yt_pct': 60.0, 'react': 30, 'coms': 10},
                     {'look': {'plates': 'red', 'intro': 'brand'}, 'views': 3000, 'yt_pct': 70.0, 'react': 30, 'coms': 2},
                     {'look': {'plates': 'white', 'intro': 'photo'}, 'views': 500, 'yt_pct': None, 'react': 5, 'coms': 0},
                     {'look': None, 'views': 9999, 'yt_pct': 1.0, 'react': 0, 'coms': 0}])
rd = next(x for x in bl if x['value'] == 'red')
check(rd['n'] == 2 and rd['yt_pct_med'] == 65.0 and rd['react_1000'] == 15.0 and rd['com_1000'] == 3.0 and not any(x['value'] == 'dark' for x in bl)
      and next(x for x in bl if x['value'] == 'photo')['n'] == 2, 'по виду: медианы и реакции на 1000 по плашкам и заставкам, ролики без look — мимо', bl)
check('by_look' in shorts.stats_page(), 'по виду — в статистике коротких')

# ---------- вид коротких (19.12, «🎨 Вид»): по дням из действующего пресета и превью на фото последнего длинного ----------
import datetime as _dt2  # noqa: E402
from zoneinfo import ZoneInfo as _ZI  # noqa: E402
cal = shorts.looks_calendar(7)
t0 = _dt2.datetime.now(_ZI('Europe/Sofia')).date()
check(len(cal['days']) == 7 and cal['days'][0]['day'] == t0.isoformat() and cal['preset']['version'] == 3, 'вид: 7 дней от сегодня по Софии, пресет v3', cal['preset'])
check(cal['days'][0]['plates'] == ['red', 'white', 'dark'][t0.toordinal() % 3] and cal['days'][0]['intro'] == ['photo', 'brand'][t0.toordinal() % 2],
      'вид: тот же круг, что у сервера монтажа (номер дня % длина списка)', cal['days'][0])
check(len({x['plates'] for x in cal['days'][:3]}) == 3 and all(x['cards'] == 'mix' for x in cal['days']), 'вид: за 3 дня — все три плашки, карточки mix')
LK = 'news-20261219-1400-lk'
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, script, created_at) VALUES (%s, 'news', 'sources', 'used', %s, now() + interval '1 hour') ON CONFLICT (id) DO NOTHING",
     (LK, json.dumps({'title': 'Удар по мосту, Германия', 'segments': [{'heading': 'Крымский мост: удар', 'text': 'Ночью снова удар [7].'}],
                      'inserts': [{'marker': '7', 'kind': 'source_media'}]})))
os.makedirs(os.path.join(_cfg.MEDIA_DIR, LK, 'inserts'), exist_ok=True)
phf = os.path.join(_cfg.MEDIA_DIR, LK, 'inserts', '7.jpg')
open(phf, 'wb').write(b'x')
db.x("INSERT INTO k_inserts (episode_id, marker, kind, spec, path, status) VALUES (%s, '7', 'source_media', '{}', %s, 'ok')", (LK, phf))
os.makedirs(os.path.join(_cfg.MEDIA_DIR, 'vlooks', 'v_inserts'), exist_ok=True)
sheet = os.path.join(_cfg.MEDIA_DIR, 'vlooks', 'v_inserts', 'looks_sheet.png')
open(sheet, 'wb').write(b'png')
lcalls = []


def fake_looks(method, path, timeout=60, **kw):
    lcalls.append((path, kw.get('json')))
    return {'sheet': sheet, 'photo': True}


montage._worker = fake_looks
pv = shorts.looks_preview()
lb = lcalls[-1][1]
check(lcalls[-1][0] == '/vertical/looks' and lb['photo'] == phf and lb['title'] == 'Крымский мост' and lb['preset']['safe']['side'] == 70,
      'превью вида: фото вставки последнего длинного, сюжет — заголовок до двоеточия, действующий пресет', {k: lb[k] for k in ('photo', 'title', 'lines')})
check(pv['url'].startswith('/api/shorts/asset?p=vlooks') and shorts.asset_path('vlooks/v_inserts/looks_sheet.png') == os.path.realpath(sheet),
      'превью вида: лист — через Студию (папка vlooks)', pv['url'])
check(shorts.looks_calendar(7)['last']['episode'] == LK, 'последнее превью видно во вкладке')

# ---------- репетиция (22.12, задача 72, Л1) ----------
rcalls = []


def fake_reh(method, path, timeout=60, **kw):
    rcalls.append((method, path, kw.get('json')))
    if path == '/vertical/rehearse_plan':
        return {'script': {'title': 'РЕПЕТИЦИЯ — не публиковать', 'segments': [{'heading': 'Крючок', 'text': 'Раз [1]'}], 'inserts': [{'marker': '1'}],
                           'v': {'from': 'news-reh-script', 'rehearsal': True, 'layouts': {'1': 'split'}}}, 'pieces': [[1000, 5000], [9000, 20000]], 'raw_s': 15, 'total_s': 170, 'stories': []}
    if path == '/vertical/rehearse':
        return {'job_id': 'jreh'}
    return {'status': 'done', 'result': {'duration': 15}}


montage._worker = fake_reh
db.x("UPDATE studio_directions SET fx_v_montage = 'TRUE', enabled = 'TRUE' WHERE id = 'short_day'")
db.x("DELETE FROM k_episodes WHERE id = 'news-reh-long'")
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, drive_file_id, script, meta) VALUES ('news-reh-long', 'news', 'rec', 'rendering', 'DRV9', '{\"segments\": []}', "
     "'{\"script_id\": \"news-reh-script\"}')")
try:
    shorts.rehearse('news-reh-long')
    check(False, 'идёт монтаж — репетиция отказывает')
except ValueError as e:
    check('Идёт монтаж' in str(e), 'идёт монтаж — репетиция отказывает словами', str(e))
db.x("UPDATE k_episodes SET status = 'cancelled' WHERE status IN ('recording', 'rendering') AND id <> 'news-reh-long'")
db.x("UPDATE k_episodes SET status = 'published' WHERE id = 'news-reh-long'")
rh = shorts.rehearse('news-reh-long')
row = db.q1('SELECT direction_id, mode, status, script, meta FROM k_episodes WHERE id = %s', (rh['id'],))
check(row and row['mode'] == 'sources' and row['status'] == 'script_ready' and row['meta'].get('rehearsal') is True and row['script']['v']['rehearsal'],
      'репетиция: сценарий коротких в базе, с пометкой', rh['id'])
check(rcalls[0][2]['long_id'] == 'news-reh-script' and rcalls[1][2] == {'id': rh['id'], 'file_id': 'DRV9', 'pieces': [[1000, 5000], [9000, 20000]],
      'folder_id': db.q1("SELECT drive_folder_id AS f FROM studio_directions WHERE id = 'short_day'")['f']}, 'репетиция: серверу монтажа — запись с Диска, куски и папка коротких')
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, script, meta) VALUES ('short_day-reh-v1', 'short_day', 'vrec', 'preview_ready', %s::jsonb, %s::jsonb)",
     (json.dumps(row['script']), json.dumps({'script_id': rh['id']})))
stt = shorts.rehearse_status()
check(stt['montage']['id'] == 'short_day-reh-v1' and stt['recording_job']['status'] == 'done', 'репетиция: ход и готовое превью видны')
db.x("UPDATE studio_directions SET fx_v_publish = 'TRUE' WHERE id = 'short_day'")
try:
    shorts.request_publish('short_day-reh-v1')
    check(False, 'репетиция не публикуется')
except ValueError as e:
    check('репетиция' in str(e), 'репетиция не публикуется', str(e))
check('try' not in row['script']['v'], 'репетиция: без просьбы ничего выключенного не включает')
try:
    shorts.rehearse('news-reh-long', with_='fx_v_publish')
    check(False, 'репетиция: публикацию так не включить')
except ValueError as e:
    check('fx_scenes' in str(e), 'репетиция: публикацию так не включить', str(e))
rt = shorts.rehearse('news-reh-long', with_='fx_scenes')
check(db.q1("SELECT script->'v'->'try' AS t FROM k_episodes WHERE id = %s", (rt['id'],))['t'] == ['fx_scenes'] or rt['id'] == rh['id'], 'репетиция со «Сценами по словам»: только в её сценарии')
check(str((db.q1("SELECT fx_scenes FROM studio_directions WHERE id = 'short_day'") or {}).get('fx_scenes')).upper() == 'FALSE', '«Сцены по словам» у коротких выключены, пока Алекс не включит')
db.x("UPDATE k_episodes SET status = 'cancelled' WHERE id = %s AND id <> %s", (rt['id'], rh['id']))
db.set_setting(shorts.REH, dict(db.get_setting(shorts.REH, None, 'main'), id=rh['id']), 'main')
dn = shorts.rehearse_done()
check(dn['cancelled'] == 2 and db.q1('SELECT status FROM k_episodes WHERE id = %s', (rh['id'],))['status'] == 'cancelled', 'репетицию убрали: сценарий и монтаж «Отменён»', dn)
from app import mcp_server as _mcp  # noqa: E402
check(_mcp._rehearsal('rehearse_status')['rehearsal']['id'] == rh['id'], 'коннектор: ход репетиции')

# ---------- «Д» и «К» (22.12, задача 73): длинный и короткий не перепутать ----------
from app import prompter, services  # noqa: E402
db.x("UPDATE k_episodes SET status = 'superseded' WHERE status IN ('script_ready', 'inserts_ready')")
SEG = '{"yt_title": "%s", "segments": [{"heading": "Крючок", "text": "Раз два три"}], "inserts": []}'
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, minutes, script, created_at) VALUES ('news-dk', 'news', 'sources', 'inserts_ready', 30, %s::jsonb, now() - interval '20 minutes'), "
     "('short-dk', 'short_day', 'sources', 'script_ready', 3, %s::jsonb, now() - interval '10 minutes')", (SEG % 'Длинный дня', SEG % 'Короткий дня'))
ls = {x['id']: x['format'] for x in prompter.listing()['scripts']}
check(ls.get('news-dk') == 'horizontal' and ls.get('short-dk') == 'vertical', 'суфлёр: у каждого сценария — формат', {k: ls.get(k) for k in ('news-dk', 'short-dk')})
pk, pl = prompter.script('short-dk'), prompter.script('news-dk')
check(pk['format'] == 'vertical' and pk['long_waiting'] == {'id': 'news-dk', 'title': 'Длинный дня'} and 'drive.google.com' in pk['folder'],
      'короткий: видно, что длинный ещё не записан, и папка коротких', pk['long_waiting'])
check(pl['format'] == 'horizontal' and pl['long_waiting'] is None, 'длинный — без вопросов')
db.x("UPDATE k_episodes SET status = 'used' WHERE id = 'news-dk'")
check(prompter.script('short-dk')['long_waiting'] is None, 'длинный записан — короткий открывается сразу')
fe = {x['id']: x['format'] for x in services.episodes(limit=50)}
check(fe.get('short-dk') == 'vertical' and fe.get('news-dk') == 'horizontal', 'список выпусков: формат есть')

# ---------- КН2: вторая попытка не начинается, пока первая ждёт свободный сервер (репетиция 22.12: две попытки шли рядом) ----------
KN2 = {n['name']: n['parameters'].get('query') for n in json.load(open(os.path.join(HERE, '..', '..', 'n8n', 'КН2_Вставки_9x16.json'), encoding='utf-8'))['nodes']}
db.x("UPDATE studio_directions SET enabled = 'TRUE', fx_v_inserts = 'TRUE' WHERE id = 'short_day'")
db.x("UPDATE k_episodes SET script = script || '{\"v\": {\"from\": \"news-dk\"}}'::jsonb, meta = '{}'::jsonb WHERE id = 'short-dk'")


def kn2_next():
    return [r['id'] for r in db.q(KN2['Сценарий коротких без вставок'])]


check(kn2_next() == ['short-dk'], 'КН2: новый сценарий коротких — в работу', kn2_next())
db.x(KN2['Попытка'].replace('$1', '%s'), ('short-dk',))
check(kn2_next() == [], 'КН2: первая попытка идёт — вторую рядом не начинает')
db.x("UPDATE k_episodes SET meta = meta || jsonb_build_object('kn2_at', now() - interval '22 minutes') WHERE id = 'short-dk'")
check(kn2_next() == ['short-dk'], 'КН2: первая не ответила за 21 минуту — вторая попытка')
db.x(KN2['Попытка'].replace('$1', '%s'), ('short-dk',))
db.x("UPDATE k_episodes SET meta = meta || jsonb_build_object('kn2_at', now() - interval '22 minutes') WHERE id = 'short-dk'")
check(kn2_next() == [], 'КН2: больше двух попыток не бывает')

# ---------- 22.12 (задача 74): в суфлёре ждёт записи только сегодняшний короткий ----------
def _node(f, name):  # noqa: E302
    j = json.load(open(os.path.join(HERE, '..', '..', 'n8n', f), encoding='utf-8'))
    return next(n for n in j['nodes'] if n['name'] == name)['parameters']


def _run(query, *vals):
    """Запрос узла так, как его шлёт n8n: значения подставлены текстом, несколько команд подряд."""
    for i, v in reversed(list(enumerate(vals, 1))):
        query = query.replace(f'${i}', "'" + str(v).replace("'", "''") + "'")
    for part in [x for x in query.split(';') if x.strip()]:
        db.x(part.replace('%', '%%'))


db.x("UPDATE k_episodes SET created_at = now() - interval '24 hours', status = 'script_ready' WHERE id = 'short-dk'")
import base64  # noqa: E402
_run(_node('КН1_Сценарий.json', 'Сохранить сценарий')['query'], 'short-new', 'short_day', base64.b64encode((SEG % 'Короткий новый').encode()).decode(), 'news-dk')
st9 = {r['id']: r['status'] for r in db.q("SELECT id, status FROM k_episodes WHERE id IN ('short-dk', 'short-new', 'news-dk')")}
check(st9 == {'short-dk': 'superseded', 'short-new': 'script_ready', 'news-dk': 'used'}, 'КН1: новый короткий снимает вчерашний незаписанный (было — только моложе 20 часов)', st9)
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, meta) VALUES ('short-rec', 'short_day', 'vrec', 'publishing', '{\"script_id\": \"short-new\"}'::jsonb)")
SAVE4 = _node('КН4_Публикация.json', 'Сохранить итог')['query']
_run(SAVE4, 'short-rec', 'partial', 'yt9', 'итог')
st9 = {r['id']: (r['status'], r['youtube_id']) for r in db.q("SELECT id, status, youtube_id FROM k_episodes WHERE id IN ('short-rec', 'short-new')")}
check(st9 == {'short-rec': ('partial', 'yt9'), 'short-new': ('used', None)}, 'КН4: короткий вышел — его сценарий «Записан», на Пульте больше не «ждёт записи»', st9)
# К5 и КН3 смотрят «свободен ли сервер» раз в 2 минуты; стартуя в одну секунду, оба видели «свободен» и начинали два монтажа сразу
cron3 = [n for n in json.load(open(os.path.join(HERE, '..', '..', 'n8n', 'КН3_Монтаж.json'), encoding='utf-8'))['nodes'] if n['type'].endswith('scheduleTrigger')][0]
check(cron3['parameters']['rule']['interval'][0]['expression'] == '1-59/2 * * * *', 'КН3 — по нечётным минутам, К5 — по чётным: длинный и короткий, положенные вместе, идут по очереди')
db.x("DELETE FROM k_episodes WHERE id IN ('short-rec', 'short-new')")

db.x("DELETE FROM studio_directions WHERE id = 'hz'")
# ---------- 24.12 (задача 83): перепутал папку ----------
told = []
montage._worker = lambda method, path, timeout=60, **kw: told.append((method, path, kw.get('json'))) or {'ok': True}
db.x("INSERT INTO studio_directions (workspace_id, id, name, enabled, drive_folder_id) VALUES ('main', 'news', 'Новости', 'TRUE', 'LONGF') "
     "ON CONFLICT (workspace_id, id) DO UPDATE SET enabled = 'TRUE', drive_folder_id = 'LONGF'")
db.x("UPDATE studio_directions SET enabled = 'TRUE', fx_v_montage = 'TRUE', fx_v_route = 'TRUE', drive_folder_id = 'SHORTF' WHERE id = 'short_day'")
check(directions.get('short_day')['fx_v_route'] is True and 'fx_v_route' in directions.FLAGS, 'переключатель «Перепутал папку» есть и включён')
check(shorts.folder_pair() == {'on': True, 'long': 'LONGF', 'short': 'SHORTF'}, 'пара папок: длинные и короткие', shorts.folder_pair())
shorts._PAIR.update(sent=None, at=0.0, looked=0.0)
check(shorts.push_pair_once(now=1000) and told == [('POST', '/drive/pair', {'on': True, 'long': 'LONGF', 'short': 'SHORTF'})], 'серверу монтажа сказали', told)
check(not shorts.push_pair_once(now=1030) and not shorts.push_pair_once(now=1100) and len(told) == 1, 'ничего не поменялось — не повторяем')
check(shorts.push_pair_once(now=1700) and len(told) == 2, 'раз в 10 минут — ещё раз (сервер могли пересобрать)')
for q, why in (("fx_v_route = 'FALSE'", 'выключили переключатель'), ("fx_v_montage = 'FALSE'", 'монтаж коротких выключен'), ("drive_folder_id = 'LONGF'", 'папка одна и та же'), ("drive_folder_id = ''", 'папки нет')):
    db.x("UPDATE studio_directions SET fx_v_montage = 'TRUE', fx_v_route = 'TRUE', drive_folder_id = 'SHORTF' WHERE id = 'short_day'")
    db.x("UPDATE studio_directions SET " + q + " WHERE id = 'short_day'")
    check(shorts.folder_pair()['on'] is False, 'не разбираем: ' + why)
db.x("UPDATE studio_directions SET fx_v_montage = 'TRUE', fx_v_route = 'FALSE', drive_folder_id = 'SHORTF' WHERE id = 'short_day'")
check(shorts.push_pair_once(now=1800) and told[-1][2]['on'] is False, 'перемену сервер узнаёт в течение минуты', told[-1])


def _down(*a, **k):
    raise montage.MontageError('сервер монтажа не ответил')


montage._worker = _down
db.x("UPDATE studio_directions SET fx_v_route = 'TRUE' WHERE id = 'short_day'")
try:
    shorts.push_pair_once(now=1900)
    check(False, 'сервер молчит — ошибка видна циклу')
except montage.MontageError:
    check(shorts._PAIR['sent']['on'] is False, 'сервер не ответил — через минуту скажем снова')
print('ИТОГ:', 'всё хорошо' if not fails else f'ошибок: {fails}')
sys.exit(1 if fails else 0)
