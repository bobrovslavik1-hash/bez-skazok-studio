"""Статистика в боте (11.12, «Аналитик» шаг 10, часть А): разбор команд кодом (даты, /сравни, /уходы), свободный текст — Haiku
(подменён) и запасной ход словами, все 13 ответов на выдуманных выпусках ноября (данные monthpack_check с MONTHPACK_KEEP=1),
переключатель выключен — прежняя помощь, ответ ≤ 3900 знаков, HTML без поломанных тегов, ни одного числа «от ИИ».
Запуск: MONTHPACK_KEEP=1 python3 studio/tests/monthpack_check.py && python3 studio/tests/botstats_check.py
(PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio)"""
import datetime as dt, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
with db.pool.connection() as c:
    c.execute(db.MIGRATIONS)
from app import botstats as B  # noqa: E402

fails = 0


def check(cond, msg):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg)
    fails += 0 if cond else 1


# ---------- 0. миграция ----------
for did, name in (('news', 'Без сказок'), ('avtomatizaciya-i-uroki', 'Автоматизация')):
    if not db.q1('SELECT 1 FROM studio_directions WHERE id = %s', (did,)):
        db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES ('main', %s, %s)", (did, name))
db.x('UPDATE studio_directions SET fx_bot_stats = NULL')
db.x("DELETE FROM studio_settings WHERE key = 'mig:bot_stats_1112'")
with db.pool.connection() as c:
    c.execute(db.MIGRATIONS)
fl = {r['id']: r['fx_bot_stats'] for r in db.q('SELECT id, fx_bot_stats FROM studio_directions')}
check(fl.get('news') == 'TRUE' and fl.get('avtomatizaciya-i-uroki') == 'FALSE', 'миграция: «Статистика в боте» вкл. только у новостей')

# ---------- 1. разбор кодом ----------
base = dt.date(2026, 11, 10)
B.today = lambda: base
check(B.parse('/сравни 3.11 8.11') == ('compare', [dt.date(2026, 11, 3), dt.date(2026, 11, 8)], '3.11 8.11'), '/сравни 3.11 8.11 → две даты')
check(B.parse('/уходы вчера')[0:2] == ('drops', [dt.date(2026, 11, 9)]), '/уходы вчера → 09.11')
check(B.parse('/вчера')[0] == 'yesterday' and B.parse('/Вчера@prod_bot')[0] == 'yesterday', '/вчера, /Вчера@бот')
check(B.parse('/noda')[0] == 'noda' and B.parse('/опыты')[0] == 'experiments' and B.parse('/стат')[0] == 'stats', '/noda, /опыты, /стат')
check(B.parse('/news 30')[0] is None, '/news 30 — не статистика')
check(B.parse_dates('28.12', dt.date(2027, 1, 3)) == [dt.date(2026, 12, 28)], '«28.12» в январе — прошлый год')
check(B.parse_dates('позавчера', base) == [dt.date(2026, 11, 8)], 'позавчера')
check(B.guess('как вчерашний выпуск зашёл?') == 'yesterday' and B.guess('где сливались зрители') == 'drops' and B.guess('где уходили люди') == 'drops'
      and B.guess('сколько прожёг денег') == 'costs' and B.guess('чё по обложкам') == 'covers', 'запасной ход: ключевые слова')

# ---------- 2. свободный текст: Haiku подменён ----------
calls = []


def fake_haiku(text):
    calls.append(text)
    if 'сливались' in text:
        return {'cmd': 'drops', 'dates': ['2026-11-09']}
    if 'сценарий' in text:
        return {'cmd': 'none', 'dates': []}
    raise RuntimeError('нет связи')


B._haiku_intent = fake_haiku
check(B.understand('а где вчера сливались люди') == ('drops', [dt.date(2026, 11, 9)], 'haiku'), 'Haiku: «где вчера сливались люди» → /уходы 09.11')
check(B.understand('напиши сценарий')[0] is None, 'Haiku: не про статистику → ничего')
check(B.understand('как вчерашний?') == ('yesterday', [dt.date(2026, 11, 9)], 'code'), 'Haiku молчит → ключевые слова кодом')
body = B.INTENT_SYSTEM
check(len(body) > 1500 and 'чисел не придумывай' in body, 'инструкция Haiku: только выбор команды, без чисел')

# ---------- 3. ответы на выдуманных выпусках (направление mtest из monthpack_check) ----------
have = db.q1("SELECT count(*)::int AS n FROM k_episodes WHERE direction_id = 'mtest' AND status = 'published'")['n']
if not have:
    print('ОШИБКА нет данных mtest: сначала MONTHPACK_KEEP=1 python3 studio/tests/monthpack_check.py')
    sys.exit(1)
db.x("UPDATE studio_directions SET fx_bot_stats = 'TRUE' WHERE id = 'mtest'")
TAG = re.compile(r'</?([a-z]+)[^>]*>')


def html_ok(t):
    st = []
    for m in TAG.finditer(t):
        tag = m.group(1)
        if m.group(0).startswith('</'):
            if not st or st[-1] != tag:
                return False
            st.pop()
        else:
            st.append(tag)
    return not st and all(x in ('b', 'a', 'i') for x in [m.group(1) for m in TAG.finditer(t)])


def ask(text):
    r = B.answer(text, 'ПОМОЩЬ', 'mtest', use_ai=False, send_pdf=False)
    t = r['text']
    ok = len(t) <= 3900 and html_ok(t) and 'Не вышло посчитать' not in t
    check(ok, f'{text} → {r["cmd"]}: ' + t.replace('\n', ' ⏎ ')[:230])
    return t


t = ask('/стат')
check('/сравни' in t and '/уходы' in t and '/noda' in t, '/стат — список команд')
t = ask('/вчера')
check('09.11' in t and 'CTR обложки' in t and '4,5%' in t and 'Крючок' in t, '/вчера: выпуск 09.11, CTR 4,5 %, крючок')
check('Главный уход' in t, '/вчера: главный уход по кривой')
t = ask('/вчера 6.11')
check('6.11' in t.replace('06.11', '6.11') and 'не было' in t and '05.11' in t, '/вчера 6.11 (выпуска не было) → последний, 05.11')
ask('/сегодня')
t = ask('/неделя')
check('выпусков' in t, '/неделя: число выпусков')
# 29.12: «суммарно записывай» — длинные, короткие и нарезки одной строкой; кроме длинных ничего не было — строки нет
from app import mainstats  # noqa: E402
zero = {'n': 0, 'views': 0, 'likes': 0, 'comments': 0}
_tg, sums = mainstats.together, {'long': dict(zero, n=1, views=1157, likes=4), 'short': dict(zero, n=1, views=1095, likes=4), 'cuts': dict(zero, n=3, views=4858, likes=17, comments=8)}
sums['all'] = {k: sum(x[k] for x in sums.values()) for k in zero}
mainstats.together = lambda d0, d1, ws='main': {'rows': [{'key': k, **v} for k, v in sums.items()], 'threads': 1707, 'closed': 1}
ln = B.together_lines('news', 'main', base, base)
check(len(ln) == 3 and 'роликов 5' in ln[0] and '7\u202f110' in ln[0] and 'нарезки 4\u202f858' in ln[0] and 'комментариев 8' in ln[0] and '1\u202f707' in ln[1] and 'нарезок: 1' in ln[2], 'всё вместе: %s' % ln)
check(B.together_lines('avtomatizaciya-i-uroki', 'main', base, base) == [], 'у «Автоматизации» своей суммы нет')
sums.update(short=dict(zero), cuts=dict(zero), all=dict(sums['long']))
check(B.together_lines('news', 'main', base, base) == [], 'вышел только длинный — складывать нечего')
mainstats.together = _tg
check(B.month_arg('ноябрь', base) == '2026-11' and B.month_arg('2026-10', base) == '2026-10' and B.month_arg('11.2026', base) == '2026-11' and B.month_arg('прошлый', base) == '2026-10', 'месяц: ноябрь, 2026-10, 11.2026, прошлый')
t = ask('/месяц ноябрь')
check('Месяц 2026-11' in t and 'YouTube на 7-й день' in t, '/месяц: ноябрь, YouTube на 7-й день')
t = ask('/сравни 3.11 8.11')
check('2\u202f000 | 9\u202f000' in t and '5,0% | 9,0%' in t, '/сравни 3.11 8.11: YouTube 2000 | 9000, CTR 5 % | 9 %')
t = ask('/сравни 6.11 8.11')
check('06.11 выпуска нет' in t, '/сравни с датой без выпуска — подсказка')
t = ask('/обложки')
check('Два фото со швом' in t and 'пока непонятно' in t, '/обложки: шаблоны и «пока непонятно» при < 5')
ask('/опыты')
t = ask('/уходы 8.11')
check('08.11' in t and ('−' in t), '/уходы 8.11: места ухода по кривой')
ask('/конкуренты')
ask('/расходы')
ask('/noda')
# здоровье: сервер и n8n подменены (в тесте их нет)
from app import services  # noqa: E402
services.overview = lambda: {'server': {'disk_free_gb': 40.2, 'disk_total_gb': 75, 'worker': True, 'n8n': True}, 'errors_24h': [{'workflow': 'К8'}],
                             'balance': {'known': True, 'estimate': 2.1, 'low': True}}
t = ask('/здоровье')
check('Ошибки n8n за сутки: <b>1</b>' in t and 'пора пополнить' in t, '/здоровье: ошибки и низкий баланс')

# свободный текст и выключатель
r = B.answer('привет', 'ПОМОЩЬ', 'mtest', use_ai=False)
check(r['text'] == 'ПОМОЩЬ' and r['cmd'] is None, 'не про статистику → прежняя помощь')
r = B.answer('/неизвестная', 'ПОМОЩЬ', 'mtest', use_ai=False)
check(r['text'] == 'ПОМОЩЬ', 'неизвестная /команда → прежняя помощь')
r = B.answer('как вчерашний выпуск?', 'ПОМОЩЬ', 'mtest', use_ai=False)
check(r['cmd'] == 'yesterday' and '09.11' in r['text'], 'словами «как вчерашний выпуск?» → /вчера')
db.x("UPDATE studio_directions SET fx_bot_stats = 'FALSE' WHERE id = 'mtest'")
r = B.answer('/вчера', 'ПОМОЩЬ', 'mtest', use_ai=False)
check(r['text'] == 'ПОМОЩЬ' and r['by'] == 'off', 'выключено → прежняя помощь')
check(len(B.cut('строка\n' * 1000)) <= 3900, 'длинный ответ обрезается по строке')
print('ИТОГ: всё ок' if not fails else f'ИТОГ: ошибок {fails}')
sys.exit(1 if fails else 0)
