"""Разбор видео по смыслу (11.12, «Аналитик» шаг 5): горячие места → окна кадров и контекст; ответ Gemini разбирается в JSON по схеме;
без ключа и при выключенном переключателе ничего не шлём; лимит денег; повтор без разрешения кадров; ошибка Gemini → «разбор не вышел»;
расходы в studio_costs и не в балансе Claude; страница и месячный пакет; месячное сравнение (ссылки YouTube → запасной ход текстом)
и раздел месячного отчёта. Gemini и сервер монтажа — подменены, в сеть ничего не уходит.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/video_review_check.py"""
import base64, datetime as dt, json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
config.SECRET = config.SECRET or 'test-secret-for-vault-0123456789'
db.init()
from app import analyst, costs, vault, video_review as vr, ytdeep  # noqa: E402
from psycopg.types.json import Jsonb  # noqa: E402

fails = 0


def check(cond, msg):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg)
    fails += 0 if cond else 1


JPEG = base64.b64encode(subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=red:size=64x36', '-frames:v', '1', '-f', 'image2',
                                        '-c:v', 'mjpeg', 'pipe:1'], capture_output=True, check=True).stdout).decode()
P, EID = 'vrtest-', 'vrtest-ep1'
vr.ensure()
for t, c in (('k_episodes', 'id'), ('studio_stats_yt', 'episode_id'), ('studio_review_frames', 'episode_id')):
    db.x(f'DELETE FROM {t} WHERE {c} LIKE %s', (P + '%',))
vr.ensure()
db.x("DELETE FROM studio_video_review WHERE episode_id LIKE %s OR month LIKE 'vrtest%%' OR month LIKE 'news:2099%%'", (P + '%',))
db.x("DELETE FROM studio_costs WHERE workflow_id = 'studio' AND node IN ('video_review', 'video_compare')")
db.x("DELETE FROM studio_settings WHERE key IN ('video_review:cfg', 'key:gemini')")

# 0. миграция: переключатель есть, у новостей включён (один раз — по метке mig:video_review_1112)
if not db.q1("SELECT 1 FROM studio_directions WHERE id = 'news'"):
    db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES ('main', 'news', 'Без сказок')")
db.x("UPDATE studio_directions SET fx_video_review = 'FALSE' WHERE id = 'news'")
db.x("DELETE FROM studio_settings WHERE key = 'mig:video_review_1112'")
with db.pool.connection() as cn:
    cn.execute(db.MIGRATIONS)
col = db.q1("SELECT fx_video_review FROM studio_directions WHERE id = 'news'")
check(col is not None and str(col['fx_video_review']).upper() == 'TRUE', 'миграция: «Разбор видео по смыслу» у новостей вкл.')
db.x("UPDATE studio_directions SET fx_video_review = 'FALSE' WHERE id = 'news'")
with db.pool.connection() as cn:
    cn.execute(db.MIGRATIONS)
check(str(db.q1("SELECT fx_video_review FROM studio_directions WHERE id = 'news'")['fx_video_review']).upper() == 'FALSE', 'миграция второй раз не включает выключенное')
db.x("UPDATE studio_directions SET fx_video_review = 'TRUE' WHERE id = 'news'")

# выпуск 10 минут: слова, вставки (фото на 2:00, видео на 5:00), главы; кривая с резким уходом на 3:00 и ростом на 7:00
words = [[i * 1000, i * 1000 + 600, f'слово{i}'] for i in range(0, 600)]
edl = {'words': words, 'inserts': [{'at_ms': 120000, 'dur_ms': 6000, 'kind': 'photo', 'label': 'Фото Киева'},
                                   {'at_ms': 300000, 'dur_ms': 8000, 'kind': 'video', 'label': 'Видео удара'}]}
meta = {'chapters_text': '0:00 Вступление\n2:30 Удар по Киеву\n6:00 Санкции', 'stats': {'total_ms': 600000}}
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, youtube_id, edl, meta, created_at) VALUES (%s, 'news', 'rec', 'published', 'VRVID1', %s, %s, now() - interval '2 days')",
     (EID, Jsonb(edl), Jsonb(meta)))
curve = []
r = 1.0
for i in range(1, 101):
    r -= 0.004
    if i == 30:
        r -= 0.08     # 3:00 — резкий уход
    if i == 70:
        r += 0.03     # 7:00 — пересматривают
    curve.append([round(i / 100, 2), round(r, 4), 0.5])
ytdeep.ingest({'kind': 'retention', 'video_id': 'VRVID1', 'day': dt.date.today().isoformat(), 'curve': curve, 'duration': 600})
det = ytdeep.detail(EID) or {}
check(bool((det.get('hotspots') or {}).get('drops')), 'шаг 4 даёт горячие места')

# 1. места: окна кадров, расшифровка ±30 с, вставки рядом
c = vr.cfg()
spots = vr.build_spots(EID, det, c)
drop = next((s for s in spots if s['kind'] == 'drop' and 170 <= s['sec'] <= 190), None)
check(drop is not None, 'резкий уход около 3:00 — среди мест')
if drop:
    fr = drop['frames']
    check(sum(1 for f in fr if f['marker'] == 'до') == 3 and sum(1 for f in fr if f['marker'] == 'после') == 3, '3 кадра до и 3 после')
    check(all(f['t_ms'] % 100 == 0 for f in fr) and fr == sorted(fr, key=lambda f: f['t_ms']), 'кадры по порядку, кратно 0,1 с')
    check('слово175' in drop['text'] and 'слово140' not in drop['text'], 'расшифровка ±30 с вокруг места')
    check(drop['chapter'] == 'Удар по Киеву', 'глава места')
    pr = vr.spot_prompt(drop)
    check('резкий уход' in pr and 'Удар по Киеву' in pr and 'Расшифровка' in pr, 'текст места для модели')
check(len(spots) <= c['max_spots'] and len({s['id'] for s in spots}) == len(spots), 'мест не больше лимита, id разные')
wt = vr.window_times({'from_sec': 100, 'sec': 118}, [(100.0, 106.0, 'photo', 'x'), (200.0, 206.0, 'map', '')], 6)
check(any(f['marker'] == 'вставка' and f['t_ms'] == 100400 for f in wt), 'начало вставки в окне — отдельный кадр')
wt2 = vr.window_times({'from_sec': 300, 'sec': 318}, [(100.0, 106.0, 'photo', ''), (500.0, 506.0, 'photo', '')], 6)
check(any(f['marker'] == 'ведущий' for f in wt2), 'ведущий без вставок дольше 60 с — кадр раз в 60 с')

# 2. разбор ответа
check(vr.parse_json('```json\n{"spots": []}\n```') == {'spots': []}, 'JSON в ```json``` разбирается')
check(vr.parse_json('вот ответ: {"spots": [{"id": "S1"}]} конец')['spots'][0]['id'] == 'S1', 'JSON внутри текста')
try:
    vr.parse_json('не json', 'MAX_TOKENS')
    check(False, 'мусор — ошибка')
except vr.ReviewError as e:
    check('кончились токены' in str(e), 'мусор — понятная ошибка (кончились токены)')
mg = vr.merge(spots[:2], {'spots': [{'id': 's1', 'cause': 'выдумка', 'confidence': 7, 'seen': 'x' * 900, 'why': 'потому'}]})
check(mg[0]['cause'] == 'other' and mg[0]['confidence'] == 1.0 and len(mg[0]['seen']) == 300, 'чужая причина → «другое», уверенность ≤1, обрезка')
check(mg[1]['cause'] is None and mg[1]['cause_ru'] is None, 'место без ответа — без причины')
check(vr.cost('gemini-3.1-flash-lite', 1_000_000, 1_000_000, c) == 1.75 and vr.cost('gemini-3.5-flash-001', 1_000_000, 0, c) == 1.5, 'цены по модели')

# подмены: сервер монтажа и Gemini
calls = {'frames': 0, 'post': []}


def fake_frames(eid, items, width):
    calls['frames'] += 1
    return {'frames': [{'t_ms': f['t_ms'], 'marker': f['marker'], 'b64': JPEG} for f in items], 'duration': 600}


class R:
    def __init__(self, code, j):
        self.status_code, self._j, self.text = code, j, json.dumps(j)

    def json(self):
        return self._j


answers = []


def fake_post(url, key, body):
    calls['post'].append((url, key, json.loads(json.dumps(body))))
    return answers.pop(0) if answers else R(500, {'error': {'message': 'нет ответа в тесте'}})


def ok_answer(ids, inp=20000, outp=900):
    sp = [{'id': i, 'cause': 'monologue' if k == 0 else 'topic_change', 'confidence': 0.7, 'seen': 'ведущий в кадре', 'why': 'долго без картинки'} for k, i in enumerate(ids)]
    return R(200, {'candidates': [{'content': {'parts': [{'text': 'думаю…', 'thought': True}, {'text': json.dumps({'spots': sp}, ensure_ascii=False)}]},
                                   'finishReason': 'STOP'}], 'usageMetadata': {'promptTokenCount': inp, 'candidatesTokenCount': outp, 'thoughtsTokenCount': 100}})


vr.fetch_frames, vr._post = fake_frames, fake_post

# 3. без ключа — ничего не шлём, статус «ждёт ключ»
out = vr.review(EID)
check(out['status'] == 'nokey' and calls['frames'] == 0 and not calls['post'], 'нет ключа — ни кадров, ни Gemini; статус nokey')
check(vr.due() == [], 'без ключа выпуск не в очереди')
vault.put('gemini', 'AIzaTESTKEY0123456789', 'test')
check(EID in vr.due(), 'с ключом — выпуск в очереди')

# 4. выключенный переключатель
db.x("UPDATE studio_directions SET fx_video_review = 'FALSE' WHERE id = 'news'")
check(EID not in vr.due(), 'выключен переключатель — не в очереди')
try:
    vr.review(EID)
    check(False, 'выключен — ошибка')
except vr.ReviewError:
    check(not calls['post'], 'выключен — в Gemini ничего не ушло')
db.x("UPDATE studio_directions SET fx_video_review = 'TRUE' WHERE id = 'news'")

# 5. лимит денег
db.set_setting('video_review:cfg', {'max_usd_month': 0})
out = vr.review(EID)
check(out['status'] == 'limit' and not calls['post'], 'лимит $0 — статус limit, в Gemini ничего')
db.set_setting('video_review:cfg', {'max_usd_month': 3})

# 6. Gemini не принял разрешение кадров → повтор без него; ответ разобран; расходы; кадры сохранены
ids = [s['id'] for s in spots]
answers[:] = [R(400, {'error': {'message': 'Unknown name "mediaResolution" at generation_config'}}), ok_answer(ids)]
out = vr.review(EID, force=True)
check(out['status'] == 'ready' and len(out['spots']) == len(spots), 'разбор готов, все места')
check('mediaResolution' in calls['post'][0][2]['generationConfig'] and 'mediaResolution' not in calls['post'][1][2]['generationConfig'], 'повтор без разрешения кадров')
b1 = calls['post'][1][2]
imgs = [p for p in b1['contents'][0]['parts'] if 'inline_data' in p]
check(len(imgs) == sum(len(s['frames']) for s in spots) and calls['post'][1][1] == 'AIzaTESTKEY0123456789', 'все кадры ушли, ключ из «Ключей сервисов»')
check(b1['generationConfig']['responseSchema']['properties']['spots']['items']['properties']['cause']['enum'] == list(vr.CAUSES), 'ответ — по схеме с причинами')
s0 = out['spots'][0]
check(s0['cause'] == 'monologue' and s0['cause_ru'] == 'длинный монолог без вставок' and s0['seen'] == 'ведущий в кадре', 'причина по-русски, что видно')
cs = db.q1("SELECT model, input_tokens, output_tokens, usd FROM studio_costs WHERE node = 'video_review' AND episode_id = %s", (EID,))
check(cs and cs['model'] == 'gemini-3.1-flash-lite' and cs['output_tokens'] == 1000 and abs(float(cs['usd']) - (20000 * 0.25 + 1000 * 1.5) / 1e6) < 1e-6,
      'расход в studio_costs (размышления — в выходе)')
check(out['usd'] < 0.01, 'меньше цента за выпуск ($%.4f)' % out['usd'])
f0 = s0['frames'][0]['t_ms']
check(vr.frame(EID, f0) == base64.b64decode(JPEG), 'кадр лежит в базе и отдаётся')
db.x("INSERT INTO studio_balance (workspace_id, balance_usd, note) VALUES ('main', 10, 'тест')")
check(costs.balance()['spent_since'] == 0, 'Gemini не уменьшает баланс Claude')
db.x("DELETE FROM studio_balance WHERE note = 'тест'")
check(EID not in vr.due(), 'разобранный — второй раз не берём')
sm = ytdeep.summary(EID, full=True, plus=True)
check(((sm.get('detail') or {}).get('review') or {}).get('status') == 'ready', '«YouTube подробно»: разбор у выпуска')
bf = vr.brief(EID)
check(bf['status'] == 'ready' and bf['top_cause'] in vr.CAUSES.values() and 'frames' not in bf['spots'][0], 'пакет: причины без кадров, главная причина уходов')

# 7. ошибка Gemini → «разбор не вышел», остальное цело; повтор через N часов
answers[:] = [R(429, {'error': {'message': 'Resource has been exhausted'}})]
try:
    vr.review(EID, force=True)
    check(False, 'ошибка Gemini — исключение')
except vr.ReviewError as e:
    check('exhausted' in str(e), 'ошибка Gemini понятна')
pu = vr.public(EID)
check(pu['status'] == 'error' and 'exhausted' in pu['error'] and len(pu['spots']) == len(spots), 'статус error, места без причин остались')
check(EID not in vr.due(), 'упавший — не сразу (через retry_h)')
db.x("UPDATE studio_video_review SET updated_at = now() - interval '4 hours' WHERE episode_id = %s", (EID,))
check(EID in vr.due(), 'через 4 ч — снова в очереди')
db.x("UPDATE studio_video_review SET tries = 3 WHERE episode_id = %s", (EID,))
check(EID not in vr.due(), 'после 3 попыток — больше не берём')

# 8. нет готового ролика (уборка) — «пропущен», в Gemini ничего
vr.fetch_frames = lambda e, i, w: {'frames': [], 'missing': 'final', 'error': 'готового ролика на сервере уже нет'}
n_post = len(calls['post'])
out = vr.review(EID, force=True)
check(out['status'] == 'skipped' and len(calls['post']) == n_post, 'нет final.mp4 — пропущен без Gemini')
vr.fetch_frames = fake_frames

# 9. месячное сравнение: лучшие/худшие, ссылка YouTube не прошла → текстом; раздел отчёта
eps = [{'id': f'{P}m{k}', 'title': f'Выпуск {k}', 'published': f'2099-01-0{k}', 'ret_avg': v, 'minutes': 20, 'ret_hook3': 0.6, 'hook_kind': ['цифра']}
       for k, v in ((1, 0.31), (2, 0.42), (3, 0.25), (4, None), (5, 0.38))]
b, w = vr.pick_extremes(eps, 4)
check([e['id'] for e in b] == [f'{P}m2', f'{P}m5'] and [e['id'] for e in w] == [f'{P}m3', f'{P}m1'], 'лучшие и худшие по досмотру, без пустых')
check(vr.pick_extremes(eps[:1], 4) == ([], []), 'меньше двух — не сравниваем')
from app import monthpack  # noqa: E402
mb, ms = monthpack.build, ytdeep.summary
monthpack.build = lambda did, month, detail=False, ws='main': {'episodes': [dict(e) for e in eps]}
ytdeep.summary = lambda eid, ws='main', **k: {'video_id': 'YT' + eid[-1]}
deep = {'summary': 'В лучших главная новость в первые 20 с.', 'differences': [{'aspect': 'крючок', 'best': 'цифра сразу', 'worst': 'долгое вступление', 'takeaway': 'начинать с цифры'}],
        'advice': ['Начинать с цифры', 'Короче сюжеты', 'Вставка в первые 10 с', 'лишний']}
answers[:] = [R(400, {'error': {'message': 'Video is private'}}),
              R(200, {'candidates': [{'content': {'parts': [{'text': json.dumps(deep, ensure_ascii=False)}]}, 'finishReason': 'STOP'}],
                      'usageMetadata': {'promptTokenCount': 30000, 'candidatesTokenCount': 1500}})]
mc = vr.month_compare('news', '2099-01')
check(mc['status'] == 'ready' and mc['mode'] == 'text' and 'private' in mc['note'], 'ссылки YouTube не прошли → сравнение текстом, с пометкой')
first = calls['post'][-2][2]['contents'][0]['parts']
check(sum(1 for p in first if 'file_data' in p) == 4 and calls['post'][-2][0].endswith('gemini-3.5-flash:generateContent'), 'сначала — 4 ролика по ссылке в Gemini Flash')
check(not any('file_data' in p for p in calls['post'][-1][2]['contents'][0]['parts']), 'запасной ход — без роликов')
check(len(mc['advice']) == 3 and mc['differences'][0]['aspect'] == 'крючок', 'советов не больше 3')
n_post = len(calls['post'])
check(vr.month_compare('news', '2099-01')['status'] == 'ready' and len(calls['post']) == n_post, 'второй раз за месяц — из базы, без Gemini')
check(db.q1("SELECT count(*) AS n FROM studio_costs WHERE node = 'video_compare'")['n'] == 1, 'расход сравнения записан')
monthpack.build, ytdeep.summary = mb, ms
page = analyst.render_html({'month': '2099-01', 'direction_id': 'news', 'report': {}, 'mini': {'name': 'Без сказок', 'video_compare': mc}, 'past': []}, [])
check('Лучшие и худшие выпуски глазами' in page and 'начинать с цифры' in page and 'по расшифровкам' in page, 'раздел в месячном отчёте')
page2 = analyst.render_html({'month': '2099-01', 'direction_id': 'news', 'report': {}, 'mini': {'video_compare': {'status': 'error', 'error': 'x'}}, 'past': []}, [])
check('не вышло' in page2, 'ошибка сравнения — пометкой, отчёт цел')

# уборка
db.x("DELETE FROM studio_costs WHERE workflow_id = 'studio' AND node IN ('video_review', 'video_compare')")
db.x("DELETE FROM studio_video_review WHERE episode_id LIKE %s OR month LIKE 'news:2099%%'", (P + '%',))
for t, c_ in (('k_episodes', 'id'), ('studio_stats_yt', 'episode_id'), ('studio_review_frames', 'episode_id')):
    db.x(f'DELETE FROM {t} WHERE {c_} LIKE %s', (P + '%',))
db.x("DELETE FROM studio_settings WHERE key IN ('video_review:cfg', 'key:gemini')")
print('\nВСЁ ОК' if not fails else f'\nОШИБОК: {fails}')
sys.exit(1 if fails else 0)
