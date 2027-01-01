"""Слова и упаковка (11.12, «Аналитик» шаг 9): разметка 20 заголовков сверена вручную, сглаженный CTR по формуле, порог честности,
остаток против ожидаемого на выдуманных выпусках, группы с прошлым месяцем, разметка выпусков в базе (meta.words), эмоция Haiku
(подменён), авто-метки опыта words:t_q, гипотеза → журнал, гипотезы из чужих выбросов, месячный пакет, CSV и ключи автоотчёта,
миграция переключателя. В сеть ничего не уходит.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/words_check.py
(база с таблицами worker/schema.sql; миграции Студии проверка применяет сама)"""
import datetime as dt, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from psycopg.types.json import Jsonb  # noqa: E402
from app import words as W, monthpack, analyst  # noqa: E402

fails = 0


def check(cond, msg):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg)
    fails += 0 if cond else 1


# ---------- 0. миграция ----------
for did, name in (('news', 'Без сказок'), ('avtomatizaciya-i-uroki', 'Автоматизация')):
    if not db.q1('SELECT 1 FROM studio_directions WHERE id = %s', (did,)):
        db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES ('main', %s, %s)", (did, name))
db.x("UPDATE studio_directions SET fx_words = NULL")
db.x("DELETE FROM studio_settings WHERE key = 'mig:words_1112'")
with db.pool.connection() as c:
    c.execute(db.MIGRATIONS)
on = {r['id']: r['fx_words'] for r in db.q('SELECT id, fx_words FROM studio_directions')}
check(on.get('news') == 'TRUE' and on.get('avtomatizaciya-i-uroki') == 'FALSE', 'миграция: «Слова и упаковка» вкл. только у новостей')
db.x("UPDATE studio_directions SET fx_words = 'FALSE' WHERE id = 'news'")
with db.pool.connection() as c:
    c.execute(db.MIGRATIONS)
check(db.q1("SELECT fx_words FROM studio_directions WHERE id = 'news'")['fx_words'] == 'FALSE', 'второй раз выключенное руками не включает')
check(db.table_exists('studio_words_emo'), 'таблица кэша эмоций есть')

# ---------- 1. 20 заголовков, размеченных вручную ----------
# (заголовок, имена, цифра, вопрос, объясняет, срочность, цитата, эмоция по словарю)
T = [
    ('Взрыв в центре Киева: погиб генерал? Ночная атака с Х-22, удар по маршрутке в Запорожье', [], True, True, False, False, False, 'sad'),
    ('Чернигов: 32 раненых, 7 детей. Путин и Coca-Cola, директор ФБР в Москве', ['Путин'], True, False, False, False, False, 'neutral'),
    ('Путин усиливает Калининград из-за фейка. Глава ФБР тайно в Москве. Рубио: Зеленский неблагодарен', ['Путин', 'Зеленский', 'Рубио'], False, False, False, False, True, 'neutral'),
    ('Трамп: «Путин меня разочаровал»', ['Трамп', 'Путин'], False, False, False, False, True, 'neutral'),
    ('Что значит удар по Энгельсу? Объясняю', [], False, True, True, False, False, 'neutral'),
    ('СРОЧНО: Россия начала наступление на Сумы', [], False, False, False, True, False, 'neutral'),
    ('Почему Зеленский уволил Залужного — разбор', ['Зеленский', 'Залужный'], False, False, True, False, False, 'neutral'),
    ('Позор Кремля: обмен пленными сорван', [], False, False, False, False, False, 'anger'),
    ('Ядерная угроза: чем грозит эскалация в Европе', [], False, False, True, False, False, 'fear'),
    ('Мерц и Макрон в Киеве: 90 млрд для Украины', ['Макрон', 'Мерц'], True, False, False, False, False, 'neutral'),
    ('Тихий день на фронте', [], False, False, False, False, False, 'neutral'),
    ('Что будет с рублём после санкций против Лукойла', [], False, False, True, False, False, 'neutral'),
    ('Трагедия в Днепре: десятки погибших', [], True, False, False, False, False, 'sad'),
    ('Кадыров угрожает Европе. Песков: “это не наша позиция”', ['Кадыров', 'Песков'], False, False, False, False, True, 'fear'),
    ('Маск против Пентагона', ['Маск'], False, False, False, False, False, 'neutral'),
    ('Наступление под Покровском: карта на 10 декабря', [], False, False, False, False, False, 'neutral'),
    ('Буданов предупредил о новой волне мобилизации в РФ', ['Буданов'], False, False, False, False, False, 'neutral'),
    ('Обвал рубля: доллар по 120', [], True, False, False, False, False, 'neutral'),
    ('Как Россия обманула Китай с газом', [], False, False, False, False, False, 'anger'),
    ('Удар по НПЗ в Ухте: только что', [], False, False, False, True, False, 'neutral'),
]
ok = 0
for t, who, num, q, ex, urg, quo, emo in T:
    x = W.label_text(t)
    got = (sorted(x['who']), x['num'], x['q'], x['explain'], x['urgent'], x['quote'], x['emo'])
    want = (sorted(who), num, q, ex, urg, quo, emo)
    if got == want:
        ok += 1
    else:
        print('   расхождение:', t, '\n     есть  ', got, '\n     нужно ', want)
check(ok == len(T), f'разметка 20 заголовков совпала с ручной: {ok} из {len(T)}')
x = W.label_text(T[0][0])
check(x['emo_src'] == 'словарь' and x['len'] == len(T[0][0]) and x['neg'] >= 3, 'без Haiku — эмоция по словарю; длина и негативные слова считаются')
x = W.label_text('Тихий день', 'fear')
check(x['emo'] == 'fear' and x['emo_src'] == 'haiku', 'эмоция из кэша Haiku важнее словаря')
check(W.label_text('') == {}, 'пустой текст — без меток')

# ---------- 2. сглаженный CTR ----------
check(abs(W.smooth_ctr(30, 500, 0.05) - (30 + 2000 * 0.05) / 2500) < 1e-12, 'сглаженный CTR = (клики + 2000 × CTR канала) / (показы + 2000)')
check(abs(W.smooth_ctr(3, 30, 0.05) - 0.05) < 0.002, 'группа с 30 показами почти не отходит от канала')
check(abs(W.smooth_ctr(1500, 15000, 0.05) - 0.0941) < 0.001, 'группа с 15 тыс. показов — около своего CTR')
check(W.smooth_ctr(1, 1, None) is None, 'нет CTR канала — нет сглаженного')

# ---------- 3. порог честности ----------
check(W.verdict(4, 0.5, 9, 0.5, 0.15)[0] == 'unclear', '4 выпуска — пока непонятно, даже при +50 %')
check(W.verdict(8, 0.10, 9, 0.2, 0.15)[0] == 'unclear', '+10 % — меньше порога 15 %')
check(W.verdict(8, 0.20, 2, 0.2, 0.15) == ('unclear', 'пока один месяц: нужно, чтобы держалось и в прошлом'), 'в прошлом месяце мало выпусков — один месяц')
check(W.verdict(8, 0.20, 8, -0.2, 0.15)[0] == 'unclear', 'в прошлом месяце наоборот — непонятно')
check(W.verdict(8, 0.20, 8, 0.05, 0.15)[0] == 'unclear', 'в прошлом месяце слабее половины порога — непонятно')
check(W.verdict(8, 0.20, 8, 0.10, 0.15)[0] == 'works', '+20 % и в прошлом +10 % — работает')
check(W.verdict(8, -0.25, 6, -0.3, 0.15)[0] == 'hurts', '−25 % два месяца — вредит')

# ---------- 4. ожидаемые просмотры и остаток ----------
pool = []
for i in range(12):
    busy = i % 2 == 0
    pool.append({'id': f'e{i}', 'news_items': 300 if busy else 100 + i, 'memory': {'new': 6, 'dev': 2} if i % 3 else {'dev': 6, 'new': 1},
                 'yt_d7_views': (4000 if busy else 2000) + i * 10})
pool.append({'id': 'mid', 'news_items': 200, 'memory': {'new': 5}, 'yt_d7_views': 3000})
ex = W.expected(pool)
check(ex['e2'][1] == 'день + сюжеты' and 3900 < ex['e2'][0] < 4200, f'ожидаемое для насыщенного дня — по похожим насыщенным: {ex["e2"]}')
check(ex['e0'][1] == 'новостной день', 'похожих «день + сюжеты» меньше 3 — только по новостному дню')
check(1900 < ex['e1'][0] < 2200, f'ожидаемое для тихого дня — по тихим: {round(ex["e1"][0])}')
check('e0' in ex and ex['e0'][2] >= 3, 'похожих не меньше 3, сам выпуск не считается')
few = [{'id': 'a', 'yt_d7_views': 100}, {'id': 'b', 'yt_d7_views': 200}]
check(W.expected(few) == {}, 'меньше 3 похожих совсем — ожидаемого нет')

# ---------- 5. группы с прошлым месяцем ----------
def row(i, q, ctr, resid, month):
    return {'id': f'{month}{i}', 'w_t_len': 60, 'w_t_q': q, 'w_t_name': i % 2 == 0, 'w_t_num': False, 'w_t_emo': 'neutral', 'w_t_neg': 0,
            'ctr_w1': ctr, 'impressions_w1': 4000, 'w_resid': resid, 'ret_hook2': 0.8, 'ret_hook3': 0.7}
cur = [row(i, i < 6, 0.08 if i < 6 else 0.06, 1.3 if i < 6 else 1.0, 'c') for i in range(12)]
prev = [row(i, i < 5, 0.075 if i < 5 else 0.06, 1.2 if i < 5 else 1.0, 'p') for i in range(10)]
gs = W.analyze(cur, prev, {'ctr': 0.06}, {'ctr': 0.06})
g = next(x for x in gs if x['label'] == 'Заголовок: вопрос')
check(g['n'] == 6 and g['verdict'] == 'works', f'«вопрос» с CTR выше канала два месяца — работает ({g["verdict"]}, {g["why"]})')
exp_sm = (6 * 4000 * 0.08 + 2000 * 0.06) / (6 * 4000 + 2000)
check(abs(g['ctr_smooth'] - exp_sm) < 1e-4, 'сглаженный CTR группы по формуле')
g2 = next(x for x in gs if x['label'] == 'Заголовок: утверждение')
check(g2['verdict'] == 'unclear', f'«утверждение» (CTR как у канала) — пока непонятно ({g2["why"]})')
g3 = next(x for x in gs if x['label'] == 'Заголовок: с именем')
check(g3['n'] == 6 and g3['prev']['n'] == 5, 'группа «с именем»: 6 выпусков, в прошлом месяце 5')
cur2 = [dict(r, w_resid=0.7 if r['w_t_q'] else 1.0) for r in cur]
g4 = next(x for x in W.analyze(cur2, prev, {'ctr': 0.06}, {'ctr': 0.06}) if x['label'] == 'Заголовок: вопрос')
check(g4['verdict'] == 'unclear' and g4['why'] == 'остаток против', 'CTR выше, а остаток ниже ожидаемого — непонятно («остаток против»)')
small = W.analyze(cur[:3], prev, {'ctr': 0.06}, {'ctr': 0.06})
check(all(x['verdict'] == 'unclear' for x in small), '3 выпуска — ни одного вывода')

# ---------- 6. выпуски в базе: разметка, эмоция Haiku (подменена), авто-метки, гипотеза → журнал ----------
D = 'wtest'
P = 'wtest-'
for t, c in (('k_episodes', 'id'), ('studio_stats_yt', 'episode_id'), ('studio_stats_daily', 'episode_id'), ('studio_passports', 'script_id'),
             ('studio_experiment_marks', 'episode_id')):
    db.x(f'DELETE FROM {t} WHERE {c} LIKE %s', (P + '%',))
db.x("DELETE FROM studio_experiments WHERE direction_id = %s", (D,))
db.x("DELETE FROM studio_words_emo")
db.x("DELETE FROM studio_settings WHERE key LIKE 'words:%%'")
db.x("DELETE FROM studio_directions WHERE id = %s", (D,))
db.x("INSERT INTO studio_directions (workspace_id, id, name, fx_words, fx_month_stats) VALUES ('main', %s, 'Тест слов', 'TRUE', 'TRUE')", (D,))
db.x("UPDATE studio_directions SET fx_words = 'FALSE' WHERE id <> %s", (D,))
TZ = W.TZ
today = monthpack.today()
if today.day < 10:      # (01.01) в первые дни месяца «в этом месяце» ещё нет трёх выпусков, и тест краснел сам по себе: считаем, что сегодня — последний день прошлого
    today = today.replace(day=1) - dt.timedelta(days=1)
    monthpack.today = lambda: today
m0 = today.replace(day=1)
pm0 = (m0 - dt.timedelta(days=1)).replace(day=1)
TITLES = ['Почему Путин молчит? Разбор', 'Трамп и Зеленский: 20 млрд помощи', 'Что будет с Харьковом?', 'Удар по Одессе: 5 погибших',
          'Кто сорвал переговоры?', 'Мерц в Киеве']
days = []
d = pm0 + dt.timedelta(days=2)
while d < today - dt.timedelta(days=1) and len(days) < 22:
    days.append(d)
    d += dt.timedelta(days=2)
for i, day in enumerate(days):
    eid, sid = f'{P}{i:02d}', f'{P}{i:02d}-s'
    title = TITLES[i % len(TITLES)]
    q = '?' in title
    db.x("INSERT INTO k_episodes (id, direction_id, mode, status, script, created_at) VALUES (%s, %s, 'sources', 'used', %s, %s)",
         (sid, D, Jsonb({'title': 'Сценарий'}), dt.datetime.combine(day, dt.time(11), TZ)))
    meta = {'script_id': sid, 'stats': {'total_ms': 30 * 60000}, 'pub': {'youtube': {'title': title}, 'cover': {'lines': ['ЗАПАС']}},
            'cover': {'at': dt.datetime.combine(day, dt.time(15), TZ).isoformat(), 'template': 'number' if i % 2 else 'two_photos', 'lines': ['20 МЛРД', 'ДЛЯ УКРАИНЫ'] if i % 2 else ['ПУТИН МОЛЧИТ']},
            'timeline': [{'s': 'published', 'at': dt.datetime.combine(day, dt.time(16), TZ).isoformat()}]}
    edl = {'words': [[k * 600, k * 600 + 500, w] for k, w in enumerate(('Главный', 'сюжет', 'сегодня', 'Харьков', 'удар', 'по', 'Харькову', 'пять', 'тысяч', 'человек', 'без', 'света',
                                                                          'почему', 'так?') * 10)]}
    db.x("INSERT INTO k_episodes (id, direction_id, mode, status, youtube_id, meta, edl, created_at, updated_at) VALUES (%s, %s, 'rec', 'published', %s, %s, %s, %s, now())",
         (eid, D, f'WV{i:03d}', Jsonb(meta), Jsonb(edl), dt.datetime.combine(day, dt.time(15), TZ)))
    db.x('UPDATE k_episodes SET meta = %s WHERE id = %s', (Jsonb(meta), eid))
    db.x("INSERT INTO studio_passports (script_id, workspace_id, direction_id, episode_id, status, data) VALUES (%s, 'main', %s, %s, 'aired', %s)",
         (sid, D, eid, Jsonb({'stories': [{'n': 1, 'title': 'Удар по Харькову: тысячи без света', 'rank': 1, 'memo': 'new' if i % 3 else 'dev'}]})))
    ctr = 0.075 if q else 0.05
    for k, imp in enumerate((2500, 1000, 500)):
        db.x("INSERT INTO studio_stats_yt (workspace_id, video_id, kind, day, episode_id, data) VALUES ('main', %s, 'reach', %s, %s, %s)",
             (f'WV{i:03d}', day + dt.timedelta(days=k), eid, Jsonb({'impressions': imp, 'ctr': ctr})))
    if day + dt.timedelta(days=7) <= today:
        db.x("INSERT INTO studio_stats_daily (workspace_id, day, episode_id, platform, views, likes, comments, extra) VALUES ('main', %s, %s, 'youtube', %s, 1, 1, '{}')",
             (day + dt.timedelta(days=7), eid, 3000 if q else 2000))
cur_n = sum(1 for d in days if d >= m0)
check(len(days) >= 8 and cur_n >= 3, f'выдуманные выпуски: {len(days)} (в этом месяце {cur_n})')

r = W.label_all()
check(r['episodes'] == len(days) and r['changed'] == len(days), f'разметка: {r}')
w = db.q1('SELECT meta FROM k_episodes WHERE id = %s', (P + '00',))['meta']['words']
check(w['t']['q'] and 'Путин' in w['t']['who'] and w['t']['explain'], 'заголовок: вопрос, имя, «почему»')
check(w['c']['words'] == 2 and w['texts']['cover'] == 'ПУТИН МОЛЧИТ', 'обложка — то, что нарисовано (meta.cover.lines), не запасные строки')
check(w['o']['main'] and w['o']['num'] and w['o']['q'] and w['texts']['open_s'] == 54, 'начало: главная новость, цифра, вопрос — первые 54 с у 30-минутного')
w1 = db.q1('SELECT meta FROM k_episodes WHERE id = %s', (P + '01',))['meta']['words']
check(w1['c']['num'] and w1['t']['num'] and sorted(w1['t']['who']) == ['Зеленский', 'Трамп'], 'цифра на обложке и в заголовке, два имени')
check(W.label_all()['changed'] == 0, 'второй проход — ничего не переписывает')
fe = W.for_episode(P + '00')
check(fe and fe['labels'][0]['place'] == 'Заголовок' and 'вопрос' in fe['labels'][0]['bits'], 'метки словами для экрана')

calls = []


def fake_haiku(model, texts):
    calls.append(len(texts))
    return [{'n': i, 'emo': 'fear' if '?' in t else 'sad'} for i, t in enumerate(texts, 1)]


W._haiku = fake_haiku
e = W.emotions()
check(e['done'] > 0 and e['left'] == 0 and not e['err'] and calls, f'эмоция Haiku: {e}')
check(db.q1("SELECT emo FROM studio_words_emo WHERE h = %s", (W.thash('Что будет с Харьковом?'),))['emo'] == 'fear', 'кэш эмоции по тексту')
r = W.label_all()
w = db.q1('SELECT meta FROM k_episodes WHERE id = %s', (P + '02',))['meta']['words']
check(r['changed'] > 0 and w['t']['emo'] == 'fear' and w['t']['emo_src'] == 'haiku', 'после Haiku метки пересчитаны: эмоция от Haiku')
check(W.emotions()['calls'] == 0, 'всё размечено — Haiku не зовём')


def bad_haiku(model, texts):
    raise RuntimeError('Claude: credit balance is too low')


db.x("DELETE FROM studio_words_emo WHERE text LIKE 'Мерц%%'")
W._haiku = bad_haiku
e = W.emotions()
check('balance' in e['err'] and e['left'] >= 1, 'нет денег на балансе — ошибка записана, разметка по словарю остаётся')
# (18.12, задача 68) время ошибки — 10:00 по Софии сегодня, а не «сейчас»: поздно вечером «+3 ч» уходило в ночь (до emo_hour)
# и повтор честно не шёл — тест краснел по времени суток
_d = dt.datetime.now(W.TZ).date()
t0 = dt.datetime(_d.year, _d.month, _d.day, 10, 0, tzinfo=W.TZ).astimezone(dt.timezone.utc)
db.set_setting('words:emo_run', {**(db.get_setting('words:emo_run', {}) or {}), 'at': t0.isoformat()})
check('emotions' not in W.tick(t0 + dt.timedelta(hours=1)), 'после ошибки Haiku через час не повторяет')
W._haiku = fake_haiku
check('emotions' in W.tick(t0 + dt.timedelta(hours=3, minutes=5)), 'после ошибки Haiku — повтор через 3 часа')

x = monthpack.exp_save({'direction_id': D, 'title': 'ТЕСТ вопрос в заголовке', 'mode': 'marks', 'flag': 'words:t_q', 'metric_key': 'ctr_w1',
                        'status': 'running', 'started': pm0.isoformat()})
db.x('INSERT INTO studio_experiment_marks (experiment_id, episode_id, arm, created_by) VALUES (%s, %s, %s, %s)', (x['id'], P + '03', 'test', 'owner'))
n = W.auto_marks()
mk = {r['episode_id']: (r['arm'], r['created_by']) for r in db.q('SELECT * FROM studio_experiment_marks WHERE experiment_id = %s', (x['id'],))}
check(mk[P + '00'] == ('test', 'words') and mk[P + '05'][0] == 'base', 'авто-метки: вопрос в заголовке → вариант, без — база')
check(mk[P + '03'] == ('test', 'owner'), 'метку, поставленную человеком, не трогает')
check(W.auto_marks() == 0 and n >= len(days) - 1, 'второй проход — без изменений')
h = W.hypothesis_to_experiment(D, 'words:t_emo=fear', actor='test')
check(h['status'] == 'planned' and h['mode'] == 'marks' and h['flag'] == 'words:t_emo=fear' and h['metric_key'] == 'ctr_w1', 'гипотеза → эксперимент «в плане», по меткам, ctr_w1')
try:
    W.hypothesis_to_experiment(D, 'fx_cover')
    check(False, 'неверный признак должен не пройти')
except ValueError:
    check(True, 'неверный признак — понятная ошибка')
check(W.feat_has({'t': {'neg': 2}}, 'words:t_neg') and not W.feat_has({'t': {'neg': 0}}, 'words:t_neg') and W.feat_has({}, 'words:t_q') is None,
      'признак: число > 0; нет меток — None')

# ---------- 7. гипотезы из чужих выбросов ----------
for t in ('studio_comp_videos', 'studio_competitors'):
    if db.table_exists(t):
        db.x(f"DELETE FROM {t} WHERE workspace_id = 'main' AND channel_id LIKE 'UCwtest%%'")
from app import competitors as cp  # noqa: E402
cp.ensure()
db.x("INSERT INTO studio_competitors (workspace_id, direction_id, channel_id, title) VALUES ('main', %s, 'UCwtest1', 'Чужой')", (D,))
now = min(dt.datetime.now(dt.timezone.utc), dt.datetime.combine(today, dt.time(23, 59), TZ))
for i in range(30):
    out = i < 8
    title = (f'Почему Кремль молчит про {i}?' if out and i < 6 else f'Новости дня {i}') if out else (f'Новости дня {i}' if i % 4 else f'Что дальше {i}?')
    db.x("INSERT INTO studio_comp_videos (workspace_id, video_id, channel_id, title, published_at, kind, views, outlier) VALUES ('main', %s, 'UCwtest1', %s, %s, 'long', 100, %s)",
         (f'wv{i}', title, now - dt.timedelta(days=i), out))
hy = W.comp_hypotheses(D, today)
q = next(x for x in hy['features'] if x['label'] == 'вопрос в заголовке')
check(hy['videos'] == 30 and hy['outliers'] == 8, 'чужие ролики за 60 дней: всего и выбросов')
check(q['hypothesis'] and q['lift'] > 1.3 and q['flag'] == 'words:t_q', f'вопрос чаще у выбросов → гипотеза (×{q["lift"]})')
check(not next(x for x in hy['features'] if x['label'] == 'цитата')['hypothesis'], 'признак без перевеса — не гипотеза')

# ---------- 8. месячный пакет, CSV, автоотчёт ----------
pack = monthpack.build(D, today.strftime('%Y-%m'))
wd = pack.get('words') or {}
check(not (pack.get('errors') or {}).get('words') and wd.get('groups'), f'раздел «Слова и упаковка» в пакете: групп {len(wd.get("groups") or [])}, ошибки {pack.get("errors")}')
ch = wd.get('channel') or {}
check(ch.get('ctr') and 0.05 < ch['ctr'] < 0.075, f'CTR канала за 60 дней по отчётам reach: {ch.get("ctr")}')
check(wd.get('prev_month', {}).get('episodes', 0) >= 3, f'прошлый месяц для «держится»: {wd.get("prev_month")}')
ep = next(e for e in pack['episodes'] if e['id'] == P + '00') if any(e['id'] == P + '00' for e in pack['episodes']) else pack['episodes'][0]
check('w_t_q' in ep and 'w_c_words' in ep and 'w_o_main' in ep, 'метки слов в строке выпуска пакета')
csv = monthpack.to_csv(pack)
check('w_t_q' in csv.splitlines()[0] and 'w_resid' in csv.splitlines()[0], 'колонки слов в CSV')
gq = next((g for g in wd['groups'] if g['label'] == 'Заголовок: вопрос'), None)
check(gq and gq['ctr_smooth'] > ch['ctr'] and gq['verdict'] in ('works', 'unclear'), f'«вопрос» выше канала: {gq and (gq["ctr_smooth"], gq["verdict"], gq["why"])}')
check(any(r.get('resid') for r in wd.get('residuals') or []) or cur_n < 3, 'остаток против ожидаемого у выпусков с 7-м днём')
check(wd.get('hypotheses', {}).get('outliers') == 8, 'гипотезы из чужих выбросов в пакете')
check(monthpack.brief(pack).get('words') is not None, 'раздел есть в короткой сводке для экрана')
K = analyst.keyed(pack)
check('words.ch_ctr' in K and 'words.g1.n' in K and K['words.g1.n']['label'].startswith(wd['groups'][0]['label']) and 'вердикт кода' in K['words.g1.n']['label'],
      'ключи автоотчёта words.* с вердиктом в подписи')
up = analyst.user_prompt(pack, K, [], [], [], [])
check('СЛОВА И УПАКОВКА' in up and 'words.hyp1' in up, 'в просьбе к Opus — раздел слов и гипотезы')
check('СЛОВА И УПАКОВКА' in analyst.system_prompt(pack), 'правило «только по вердикту кода» в системной подсказке')
pg = W.page(D, today.strftime('%Y-%m'))
check(pg['flag_on'] and pg['groups'], 'страница месяца без всего пакета')

# выключено — без раздела и без меток в пакете
db.x("UPDATE studio_directions SET fx_words = 'FALSE' WHERE id = %s", (D,))
p2 = monthpack.build(D, today.strftime('%Y-%m'))
check(p2.get('words') == {} and not any('w_t_q' in e for e in p2['episodes']), 'выключено — раздела и меток нет')
check(W.for_episode(P + '00') is None and W.label_all()['episodes'] == 0, 'выключено — экран пустой, разметка стоит')

# уборка
for t, c in (('k_episodes', 'id'), ('studio_stats_yt', 'episode_id'), ('studio_stats_daily', 'episode_id'), ('studio_passports', 'script_id')):
    db.x(f'DELETE FROM {t} WHERE {c} LIKE %s', (P + '%',))
db.x("DELETE FROM studio_experiment_marks WHERE experiment_id IN (SELECT id FROM studio_experiments WHERE direction_id = %s)", (D,))
db.x("DELETE FROM studio_experiments WHERE direction_id = %s", (D,))
db.x("DELETE FROM studio_comp_videos WHERE channel_id LIKE 'UCwtest%%'")
db.x("DELETE FROM studio_competitors WHERE channel_id LIKE 'UCwtest%%'")
db.x("DELETE FROM studio_directions WHERE id = %s", (D,))
db.x("UPDATE studio_directions SET fx_words = 'TRUE' WHERE id = 'news'")
print('\nИТОГ:', 'всё хорошо' if not fails else f'ошибок: {fails}')
db.close()
sys.exit(1 if fails else 0)
