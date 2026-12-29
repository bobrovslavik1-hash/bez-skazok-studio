"""Месячный отчёт сам (10.12, «Аналитик» шаг 3): проверка кодом (reportcheck.py) и весь путь analyst.py без настоящих Claude и n8n.
Заглушки подставляются по-русски; чужая цифра ловится, даты, порядковые и названия в «ёлочках» — нет; «уверенно» на <5 выпусках
и разница меньше разброса → «пока непонятно»; совет без метрики убирается, советов не больше 3. Весь путь: Opus → проверка → Sonnet →
один повтор → советы → HTML → PDF → Telegram (и запасной ход сообщением); «Принять» → эксперимент «в плане»; через месяц итог совета
кодом и раздел «Что советовали и что вышло»; расписание 3-го числа; A/B-тесты; миграция переключателя; API и MCP.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/reportcheck_check.py"""
import asyncio
import datetime as dt
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from app import analyst, monthpack, reportcheck as rc  # noqa: E402

fails = 0


def check(cond, msg):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg)
    fails += 0 if cond else 1


# ======================= 1. reportcheck: чистые функции =======================
check(rc.fmt(1242, 'просм.') == '1 242', 'число с пробелом в тысячах')
check(rc.fmt(5.234, '%') == '5,2 %', 'проценты с запятой и знаком')
check(rc.fmt(0.863, '$') == '$0,86', 'доллары')
check(rc.fmt(None) == 'нет данных', 'пусто — «нет данных»')
K = {'pl.youtube.d7_median': {'v': 996, 'unit': 'просм.', 'label': 'медиана', 'n': 7, 'spread': 300, 'metric': 'yt_d7_views'},
     'prev.pl.youtube.d7_median': {'v': 900, 'unit': 'просм.', 'label': 'медиана прошлого', 'n': 20, 'spread': 250, 'metric': 'yt_d7_views'},
     'grp.cover_template.quote.yt_d7_views': {'v': 1500, 'unit': 'просм.', 'label': 'цитата', 'n': 3, 'metric': 'yt_d7_views', 'spread': 100},
     'grp.cover_template.two_photos.yt_d7_views': {'v': 800, 'unit': 'просм.', 'label': 'два фото', 'n': 8, 'metric': 'yt_d7_views', 'spread': 100},
     'ep1.ctr_w1': {'v': 5.2, 'unit': '%', 'label': 'CTR'}, 'speech.month.fillers_per_min': {'v': 1.73, 'unit': 'в мин', 'n': 7}}
t, miss = rc.fill('Медиана {{pl.youtube.d7_median}} просмотров, CTR {{ ep1.ctr_w1 }}', K)
check(t == 'Медиана 996 просмотров, CTR 5,2 %' and not miss, 'заглушки подставлены')
check(rc.fill('{{нет.такого}}', K)[1] == ['нет.такого'] or rc.fill('{{x.y}}', K)[1] == ['x.y'], 'неизвестный ключ замечен')
al = rc.allowed_values(K)
check(rc.stray_numbers('Просмотры выросли на 37% за неделю', al) == ['37'], 'чужая цифра поймана')
check(rc.stray_numbers('Выпуск 03.12 «13 погибших в Киеве» на 7-й день, топ-3, 3 декабря, в 2026, к 06:00', al) == [],
      'даты, порядковые, названия в «ёлочках», год и время — не цифры')
check(rc.stray_numbers('медиана 996 просмотров', al) == [], 'число из пакета без заглушки — можно')
check(rc.stray_numbers('ровно 3 совета и меньше 5 выпусков', al) == [], 'числа из правил — можно')
check(rc.stray_numbers('рост на 1 500 просмотров', al) == [], 'число из пакета с пробелом в тысячах — можно')

draft = {
    'summary': [{'text': 'YouTube: медиана {{pl.youtube.d7_median}} против {{prev.pl.youtube.d7_median}}', 'evidence': [], 'confidence': 'уверенно'},
                {'text': 'Просмотры выросли на 37%', 'evidence': ['pl.youtube.d7_median'], 'confidence': 'похоже'},
                {'text': 'Нет ключа {{pl.tiktok.d7_median}}', 'evidence': [], 'confidence': 'похоже'}],
    'sections': [{'id': 'packaging', 'claims': [
        {'text': 'Цитата {{grp.cover_template.quote.yt_d7_views}} — лучше двух фото {{grp.cover_template.two_photos.yt_d7_views}}',
         'evidence': ['grp.cover_template.quote.yt_d7_views', 'grp.cover_template.two_photos.yt_d7_views'], 'confidence': 'уверенно'}]},
                 {'id': 'speech', 'claims': [{'text': 'Паразитов {{speech.month.fillers_per_min}} в минуту — в норме', 'evidence': [], 'confidence': 'уверенно'}]},
                 {'id': 'чужой', 'claims': [{'text': 'x', 'evidence': [], 'confidence': 'похоже'}]}],
    'speech_tips': [{'text': 'Убрать «вот» в начале фраз', 'evidence': [], 'confidence': 'похоже'}],
    'recs': [{'area': 'упаковка', 'kind': 'experiment', 'title': 'Обложка «цитата» через день', 'text': 'Цитата {{grp.cover_template.quote.yt_d7_views}}',
              'change': 'шаблон', 'metric_key': 'ctr_w1', 'expect': 'up', 'threshold': 'выше базы', 'days': 14, 'rollback': 'вернуть ротацию', 'evidence': []},
             {'area': 'содержание', 'kind': 'tweak', 'title': 'Без метрики', 'text': 'x', 'change': '', 'metric_key': 'лайки', 'expect': 'up', 'threshold': '', 'days': 14,
              'rollback': '', 'evidence': []},
             {'area': 'площадки и время', 'kind': 'tweak', 'title': 'Б', 'text': 'y', 'change': '', 'metric_key': 'yt_d1_views', 'expect': 'up', 'threshold': '',
              'days': 3, 'rollback': '', 'evidence': []},
             {'area': 'содержание', 'kind': 'tweak', 'title': 'В', 'text': 'z', 'change': '', 'metric_key': 'ret_avg', 'expect': 'up', 'threshold': '', 'days': 14,
              'rollback': '', 'evidence': []},
             {'area': 'содержание', 'kind': 'tweak', 'title': 'Г', 'text': 'w', 'change': '', 'metric_key': 'ret_avg', 'expect': 'up', 'threshold': '', 'days': 14,
              'rollback': '', 'evidence': []}]}
c = rc.check(draft, K, monthpack.METRICS)
s0, s1, s2 = c['report']['summary']
check(s0['text'].startswith('YouTube: медиана 996 против 900') and set(s0['evidence']) == {'pl.youtube.d7_median', 'prev.pl.youtube.d7_median'},
      'ключи из заглушек попадают в доказательства')
check(s0['confidence'] == 'пока непонятно', 'разница меньше разброса (996 против 900 при ±300) — «пока непонятно»')
check(s1.get('struck') and s2.get('struck'), 'цифра не из пакета и неизвестный ключ — утверждение вычеркнуто')
pk = next(s for s in c['report']['sections'] if s['id'] == 'packaging')['claims'][0]
check(pk['confidence'] == 'пока непонятно', '«уверенно» на группе из 3 выпусков — «пока непонятно»')
sp = next(s for s in c['report']['sections'] if s['id'] == 'speech')['claims'][0]
check(sp['confidence'] == 'уверенно', '«уверенно» на 7 выпусках без сравнения — остаётся')
check([s['id'] for s in c['report']['sections']] == [s for s, _ in rc.SECTIONS if s != 'summary'], 'разделы по порядку, чужой раздел отброшен')
check([r['title'] for r in c['report']['recs']] == ['Обложка «цитата» через день', 'Б', 'В'], 'совет без метрики убран, советов не больше 3')
check(c['report']['recs'][1]['days'] == 7, 'срок совета не меньше 7 дней')
kinds = {x['kind'] for x in c['issues']}
check(c['hard'] == 3 and {'stray_number', 'unknown_key', 'no_metric', 'small_n', 'within_spread', 'tips_count', 'too_many_recs', 'missing_section'} <= kinds,
      f'замечания: 3 жёстких (повод для повтора) и мягкие ({c["hard"]}, {sorted(kinds)})')
check('37' in rc.issues_text(c['issues']), 'замечания строками для повтора')

# ======================= 2. база: миграция и переключатель =======================
D, D2 = 'rtest', 'rtest-off'
for t in ('studio_reports', 'studio_strategy_recs', 'studio_ab_tests'):
    db.x(f'DELETE FROM {t} WHERE direction_id IN (%s, %s)', (D, D2))
db.x("DELETE FROM studio_experiments WHERE direction_id IN (%s, %s)", (D, D2))
db.x("DELETE FROM studio_outbox WHERE kind IN ('report', 'alert') AND text LIKE %s", ('%Тест отчёта%',))
db.x("DELETE FROM studio_directions WHERE id IN (%s, %s, 'news', 'avtomatizaciya-i-uroki')", (D, D2))
for did, name in (('news', 'Без сказок — новости'), ('avtomatizaciya-i-uroki', 'Автоматизация и уроки'), (D, 'Тест отчёта'), (D2, 'Тест отчёта выкл')):
    db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES ('main', %s, %s)", (did, name))
db.x("DELETE FROM studio_settings WHERE key = 'mig:auto_report_1012'")
db.x('UPDATE studio_directions SET fx_auto_report = NULL')
db.init()
fl = {r['id']: r['fx_auto_report'] for r in db.q('SELECT id, fx_auto_report FROM studio_directions')}
check(fl.get('news') == 'TRUE' and fl.get('avtomatizaciya-i-uroki') == 'TRUE' and fl.get(D) == 'FALSE', 'миграция: «Месячный отчёт сам» вкл. у новостей и «Автоматизации»')
db.x("UPDATE studio_directions SET fx_auto_report = 'FALSE' WHERE id = 'news'")
db.init()
check(db.q1("SELECT fx_auto_report FROM studio_directions WHERE id = 'news'")['fx_auto_report'] == 'FALSE', 'миграция второй раз не включает обратно')
db.x("UPDATE studio_directions SET fx_auto_report = 'FALSE' WHERE id IN ('news', 'avtomatizaciya-i-uroki')")
db.x("UPDATE studio_directions SET fx_auto_report = 'TRUE' WHERE id = %s", (D,))
check(analyst.flag_on(D) and not analyst.flag_on(D2), 'flag_on')


# ======================= 3. пакет (выдуманный, в форме monthpack.build) =======================
def ep(i, day, yt7, yt1, tpl, ctr=None, fpm=1.5):
    return {'id': f'{D}-{day:%m%d}', 'title': f'Выпуск {i}: 13 погибших', 'published': day.isoformat(), 'weekday': day.isoweekday(), 'pub_hour': 17,
            'recorded_hour': 15, 'minutes': 22, 'stories': 9, 'cover_template': tpl, 'cover_color': 'red', 'rubrics': [], 'opening': 'Заход',
            'yt_d1_views': yt1, 'yt_d7_views': yt7, 'ctr_w1': ctr, 'impressions_w1': 1500 if ctr else None, 'ret_avg': 0.12, 'ret_at30s': 0.55,
            'fb_d7_views': 300, 'th_d7_views': 5000, 'speech_fillers_per_min': fpm, 'speech_wpm': 128, 'cost_usd': 0.86, 'rec_to_pub_min': 57,
            'news_items': 2000, 'news_day': 'обычный'}


def make_pack(month, eps, exps=None):
    m, d0, d1 = monthpack.month_range(month)
    groups = {'cover_template': monthpack._group(eps, lambda e: e.get('cover_template'), 'шаблон'),
              'length': monthpack._group(eps, lambda e: monthpack._band(e.get('minutes'), (15, 20, 25), ('до 15 мин', '15–20 мин', '20–25 мин', '25+ мин')), 'длина')}
    med = monthpack._med
    return {'v': 1, 'direction': {'id': D, 'name': 'Тест отчёта', 'flag_on': True}, 'month': m,
            'period': {'from': d0.isoformat(), 'to': d1.isoformat(), 'counted_to': d1.isoformat()}, 'rules': monthpack.RULES, 'metrics': monthpack.METRICS,
            'completeness': {'days': 30, 'days_with_episode': len(eps), 'days_without_episode': [], 'episodes': len(eps), 'young_episodes': [],
                             'coverage': {'ctr_w1': {'label': 'CTR 1-й недели', 'have': sum(1 for e in eps if e.get('ctr_w1') is not None), 'of': len(eps)}},
                             'notes': ['Тестовая пометка полноты.']},
            'followers': {'youtube': {'start': 32, 'start_day': d0.isoformat(), 'end': 47, 'end_day': d1.isoformat(), 'delta': 15, 'days': 30, 'partial': False}},
            'platforms': {'youtube': {'episodes_d7': len(eps), 'views_d7_sum': sum(e['yt_d7_views'] for e in eps), 'views_d7_median': med(e['yt_d7_views'] for e in eps),
                                      'views_d1_median': med(e['yt_d1_views'] for e in eps), 'episodes_d1': len(eps), 'likes_d7_median': 6, 'spikes': []}},
            'top': {'top3': [], 'bottom3': [], 'top3_d1': [], 'bottom3_d1': []}, 'groups': groups,
            'speech': {'weeks': [{'week': '2026-W49', 'n': 3, 'fillers_per_min': 1.73, 'wpm': 127}, {'week': '2026-W50', 'n': 4, 'fillers_per_min': 0.8, 'wpm': 130}],
                       'fillers_top10': [{'w': 'вот', 'n': 40}]},
            'production': {'published': len(eps), 'rec_to_pub_min_median': 57, 'cost_usd_month': 7.56, 'cost_usd_per_episode_median': 0.863,
                           'inserts_placed_share_median': 0.9508, 'recordings_by_status': {'published': len(eps)}},
            'experiments': exps or [], 'news_bg': [{'day': d0.isoformat(), 'items': 2000}], 'episodes': eps, 'errors': {}}


NOV = [ep(i, dt.date(2026, 11, i), 1000 + 10 * i, 300, 'two_photos' if i % 2 else 'quote', ctr=0.05) for i in range(1, 31)]
DEC = [ep(i, dt.date(2026, 12, i), (2000 if i >= 5 else 1000) + 10 * i, 400, 'two_photos', ctr=0.06 if i >= 5 else 0.05) for i in range(1, 21)]
PACKS = {'2026-10': make_pack('2026-10', []), '2026-11': make_pack('2026-11', NOV), '2026-12': make_pack('2026-12', DEC)}
monthpack_build = monthpack.build
monthpack.build = lambda did, month='', detail=False, ws='main': json.loads(json.dumps(PACKS[monthpack.month_range(month)[0]]))
monthpack.today = lambda: dt.date(2026, 12, 28)

keys = analyst.keyed(PACKS['2026-11'], PACKS['2026-10'], [], [])
check(keys['pl.youtube.d7_median']['n'] == 30 and keys['pl.youtube.d7_median'].get('spread') is not None and keys['pl.youtube.d7_median']['metric'] == 'yt_d7_views',
      'ключ площадки: n, разброс и метрика')
check(keys['ep1.ctr_w1']['v'] == 5.0 and keys['ep1.ctr_w1']['unit'] == '%', 'доли (CTR, досмотр) — в процентах')
check(keys['prod.inserts_placed_share']['v'] == 95.08, 'доля вставок — в процентах')
ln_ = [x for x in analyst.user_prompt(PACKS['2026-11'], keys, [], [], [], []).split('\n') if x.startswith('ep1.')]
check(len(ln_) > 5 and not any('выпуск 01.11' in x for x in ln_) and 'выпуск 01.11' in keys[ln_[0].split(' = ')[0]]['label'],
      'в запросе к Claude у ключей epN.* нет повтора даты и заголовка, в самих ключах они есть')
check('grp.cover_template.two_photos.n' in keys and keys['grp.cover_template.two_photos.yt_d7_views']['n'] == 15, 'группы: n у медианы')
check(any(k.startswith('grp.length.') for k in keys) and all(' ' not in k for k in keys), 'русские названия групп — латиницей в ключах')
check('ab.n' in keys and keys['ab.n']['v'] == 0, 'A/B: ключ есть и без тестов')
check(not any(k.startswith('prev.') for k in keys), 'пустой прошлый месяц — без prev.*')
k2 = analyst.keyed(PACKS['2026-12'], PACKS['2026-11'], [], None)
check(k2['prev.pl.youtube.d7_median']['metric'] == k2['pl.youtube.d7_median']['metric'], 'прошлый месяц — та же метрика для сравнения')
up = analyst.user_prompt(PACKS['2026-11'], keys, [], [], [], [])
check('pl.youtube.d7_median = ' in up and 'это первый автоотчёт' in up and 'Тестовая пометка полноты' in up, 'просьба к Opus: пакет, память советов, полнота')
check(len(up) < 120000, f'просьба к Opus не раздута ({len(up)} знаков)')
sysp = analyst.system_prompt(PACKS['2026-11'])
check('{{pl.youtube.d7_median}}' in sysp and 'Pexels' in sysp, 'система: заглушки и список отказов')


# ======================= 4. весь путь: Opus → проверка → Sonnet → повтор → советы → HTML → PDF =======================
CALLS = []


def good_draft(month):
    return {'summary': [{'text': 'Медиана YouTube на 7-й день — {{pl.youtube.d7_median}} просмотров', 'evidence': ['pl.youtube.d7_median'], 'confidence': 'уверенно'},
                        {'text': 'Подписчиков YouTube прибавилось: {{fol.youtube.delta}}', 'evidence': ['fol.youtube.delta'], 'confidence': 'уверенно'}],
            'sections': [{'id': 'past', 'claims': [{'text': 'Совет про обложки — смотри таблицу выше', 'evidence': [], 'confidence': 'похоже'}]}] + [
                         {'id': sid, 'claims': [{'text': f'Раздел {sid}: медиана {{{{pl.youtube.d1_median}}}} за сутки', 'evidence': [], 'confidence': 'похоже'}]}
                         for sid in ('platforms', 'episodes', 'packaging', 'content', 'speech', 'production', 'experiments')],
            'speech_tips': [{'text': t, 'evidence': [], 'confidence': 'похоже'} for t in ('Убрать «вот»', 'Короче паузы после заголовка', 'Медленнее в мнении')],
            'recs': [{'area': 'упаковка', 'kind': 'experiment', 'title': 'Обложка «цитата» через день', 'text': 'Цитата набирает больше', 'change': 'шаблон через день',
                      'metric_key': 'yt_d7_views', 'expect': 'up', 'threshold': 'выше базы', 'days': 14, 'rollback': 'вернуть ротацию', 'evidence': []},
                     {'area': 'площадки и время', 'kind': 'tweak', 'title': 'Публиковать до 17:00', 'text': 'Раньше вечер', 'change': 'время',
                      'metric_key': 'yt_d1_views', 'expect': 'up', 'threshold': 'выше', 'days': 14, 'rollback': 'как было', 'evidence': []}]}


def fake_claude(model, system, user, tool, purpose, tag, max_tokens):
    CALLS.append((model, tool['name'], purpose))
    if tool['name'] == 'remarks':
        n = sum(1 for c_ in CALLS if c_[1] == 'remarks')
        return {'remarks': [{'where': 'summary[0]', 'problem': 'причинность не доказана', 'fix': 'смягчить'}] if n == 1 else []}
    d = good_draft('')
    if purpose == 'month_report':   # первый черновик — с цифрой не из пакета: повод для повтора
        d['summary'].append({'text': 'Выросли на 37%', 'evidence': [], 'confidence': 'похоже'})
    else:
        check('цифры не из пакета: 37' in user and 'причинность не доказана' in user, 'повтор у Opus получает замечания кода и Sonnet')
    return d


analyst._claude = fake_claude
analyst.to_pdf = lambda page: b'%PDF-1.4 test ' + str(len(page)).encode()
out = analyst.run(D, '2026-11', send=False, actor='test')
check([c_[1] + ':' + c_[2] for c_ in CALLS] == ['report:month_report', 'remarks:month_review', 'report:month_report_fix', 'remarks:month_review'],
      'порядок: Opus → Sonnet → Opus (один повтор) → Sonnet')
check(CALLS[0][0] == 'claude-opus-5-5' and CALLS[1][0] == 'claude-sonnet-5-5', 'модели из настроек: Opus пишет, Sonnet проверяет')
row = db.q1('SELECT * FROM studio_reports WHERE id = %s', (out['id'],))
check(row['status'] == 'ready' and row['retried'] and bytes(row['pdf']).startswith(b'%PDF'), 'отчёт готов, с PDF, был повтор')
check(not any(c_.get('struck') for c_ in row['report']['summary']) and row['report']['summary'][0]['text'].endswith('1 155 просмотров'),
      'в итоговом отчёте числа подставлены, вычеркнутого нет')
check(row['remarks'] == [], 'после повтора замечаний Sonnet нет')
h = row['html']
check('Что советовали и что вышло' in h and 'первый автоотчёт' not in h and 'Совет про обложки' in h, 'HTML: начинается с «Что советовали и что вышло»')
check(h.index('Что советовали') < h.index('Итог месяца') < h.index('Площадки') < h.index('Что делаем дальше'), 'HTML: порядок разделов')
# 25.12 (задача 85): первая страница — восемь чисел, что изменилось, один вывод, один эксперимент; подробности — дальше
p1 = h[:h.index('<div class="pb"></div>')]
check('Вывод' in p1 and 'Один эксперимент в декабре' in p1 and 'Обложка «цитата» через день' in p1 and 'Что изменилось' in p1 and p1.count('<li>') <= 3 and 'Площадки' not in p1,
      'первая страница: что изменилось, вывод, один эксперимент — и всё')
F = {'metrics': [{'key': 'views', 'label': 'Просмотры', 'unit': 'n', 'v': 1472, 'chg': 21, 'pp': False, 'sub': 'YouTube'}, {'key': 'watch', 'label': 'Смотрят', 'unit': 'sec', 'v': 203, 'chg': -8, 'pp': False, 'sub': ''},
                 {'key': 'ctr', 'label': 'Обложка', 'unit': 'pct', 'v': None, 'chg': None, 'pp': True, 'sub': 'нужен вход Google'}, {'key': 'time', 'label': 'Когда', 'unit': 'text', 'v': 'До 18:00', 'chg': None, 'pp': False, 'sub': ''}]}
R0 = {'month': '2026-12', 'direction_id': 'x', 'mini': {'name': 'Тест', 'first': F}, 'report': {'main': {'text': 'Дневные выпуски набирают больше'}, 'summary': [
    {'text': 'Просмотры выросли', 'confidence': 'похоже'}, {'text': 'Выросли на 37%', 'struck': True}]}}
P1 = analyst.first_page(R0, [{'title': 'Отклонённый', 'kind': 'experiment', 'status': 'rejected'}, {'title': 'Правка', 'kind': 'tweak'}, {'title': 'Публиковать до 18', 'kind': 'experiment', 'threshold': '+15%', 'days': 14}]).replace('\u00a0', ' ').replace('\u202f', ' ')
check('1 472' in P1 and '▲ 21 %' in P1 and '3:23' in P1 and '▼ 8 %' in P1 and '—' in P1 and 'нужен вход Google' in P1, 'восемь чисел: штуки, минуты, стрелки, прочерк с причиной')
check('Дневные выпуски' in P1 and '37%' not in P1 and 'Один эксперимент в январе' in P1 and 'Публиковать до 18' in P1 and 'Отклонённый' not in P1 and 'Правка' not in P1, 'вычеркнутое и отклонённое на первую страницу не попадают')
old = {'summary': [{'text': 'Просмотры выросли'}, {'text': 'Главный вывод: выпуски днём сильнее.'}]}
check(analyst.main_claim(old) == 'Выпуски днём сильнее.' and analyst.main_claim({}) == '' and analyst.main_rec([]) is None, 'отчёт до 25.12 без поля main — вывод берётся из итога')
check('Выпуски днём сильнее' in analyst.first_page({'month': '2026-12', 'direction_id': 'x', 'report': old}, []) and analyst.first_page({'month': '2026-12', 'direction_id': 'x', 'report': old}, []).count('<li>') == 1, 'вывод не повторяется в «Что изменилось»')
check('<svg' in h and '3 совета по речи' in h and 'Обложка «цитата» через день' in h and 'Тестовая пометка полноты' in h, 'HTML: графики, советы по речи, советы, полнота')
recs = analyst.recs_list(D, ['2026-11'])
check(len(recs) == 2 and {r['status'] for r in recs} == {'proposed'} and recs[0]['metric_key'] == 'yt_d7_views', 'советы в памяти стратегии: «предложен»')

# повторный запуск того же месяца заменяет только «предложенные»
CALLS.clear()
analyst.run(D, '2026-11', send=False, actor='test')
check(len(analyst.recs_list(D, ['2026-11'])) == 2, 'повторный отчёт месяца не плодит советы')
recs = analyst.recs_list(D, ['2026-11'])

# ======================= 5. советы: принять → журнал экспериментов; отклонить; изменить =======================
r_ok = analyst.rec_action(recs[0]['id'], 'accept', actor='test')
ex = [x for x in monthpack.exp_list(D) if x['id'] == r_ok['experiment_id']]
check(r_ok['status'] == 'accepted' and ex and ex[0]['status'] == 'planned' and ex[0]['metric_key'] == 'yt_d7_views', '«Принять» — эксперимент «в плане» с метрикой совета')
check(analyst.rec_action(recs[0]['id'], 'accept', actor='test')['experiment_id'] == r_ok['experiment_id'], 'второе «Принять» не плодит эксперимент')
r_no = analyst.rec_action(recs[1]['id'], 'edit', {'title': 'Публиковать до 16:30', 'threshold': '+15% за сутки'}, actor='test')
check(r_no['title'] == 'Публиковать до 16:30' and r_no['threshold'] == '+15% за сутки', '«Изменить» правит текст и порог')
check(analyst.rec_action(recs[1]['id'], 'reject', actor='test')['status'] == 'rejected', '«Отклонить»')
analyst.rec_action(recs[0]['id'], 'edit', {'title': 'Обложка «цитата» через день (правка)'}, actor='test')
check([x for x in monthpack.exp_list(D) if x['id'] == r_ok['experiment_id']][0]['title'] == 'Обложка «цитата» через день (правка)', 'правка принятого совета — и в журнале')
try:
    analyst.rec_action(recs[0]['id'], 'взорвать')
    check(False, 'неизвестное действие — ошибка словами')
except ValueError:
    check(True, 'неизвестное действие — ошибка словами')
monthpack.exp_save({'id': r_ok['experiment_id'], 'status': 'running', 'started': '2026-12-05'}, 'test')   # Алекс начал эксперимент 05.12

# ======================= 6. A/B-тесты обложек =======================
for bad, why in (({'direction_id': D, 'variants': ''}, 'без вариантов'), ({'direction_id': D, 'variants': 'а против б', 'result': 'winner'}, 'победитель без имени'),
                 ({'direction_id': D, 'variants': 'а против б', 'result': 'взлёт'}, 'неизвестный итог')):
    try:
        analyst.ab_save(bad)
        check(False, f'A/B: {why} — ошибка')
    except ValueError:
        check(True, f'A/B: {why} — ошибка словами')
analyst.ab_save({'direction_id': D, 'episode_id': f'{D}-1210', 'day': '2026-12-10', 'variants': '«лицо» против «карта»', 'result': 'winner', 'winner': 'лицо'}, 'test')
analyst.ab_save({'direction_id': D, 'variants': 'жёлтый против красного', 'day': '2026-12-12', 'result': 'same'}, 'test')
ab = analyst.ab_list(D, '2026-12')
check(len(ab) == 2 and ab[0]['winner'] == 'лицо' and analyst.ab_list(D, '2026-11') == [], 'A/B: записаны и разложены по месяцам')

# ======================= 7. следующий месяц: «Что советовали и что вышло» с итогом кодом =======================
CALLS.clear()
out2 = analyst.run(D, '2026-12', send=False, actor='test')
row2 = db.q1('SELECT * FROM studio_reports WHERE id = %s', (out2['id'],))
past = {p['id']: p for p in row2['past']}
p_ok, p_no = past.get(recs[0]['id']), past.get(recs[1]['id'])
check(p_ok and p_ok['verdict'] == 'сработало' and (p_ok['main'] or {}).get('change_pct', 0) > 5, f'итог принятого совета кодом: сработало ({p_ok and p_ok.get("main")})')
check(p_no and p_no['status'] == 'rejected' and not p_no['verdict'], 'отклонённый совет — в таблице без итога')
up2 = [c_ for c_ in CALLS if c_[2] == 'month_report']
check(up2, 'декабрьский отчёт написан')
check(f'rec{recs[0]["id"]}.change_pct' in analyst.keyed(PACKS['2026-12'], PACKS['2026-11'], analyst.evaluate(analyst.recs_list(D, ['2026-11']),
      DEC + NOV, {x['id']: x for x in monthpack.exp_list(D)}), ab), 'итог совета — ключами в пакете для Opus')
check('ab.winner' in analyst.keyed(PACKS['2026-12'], None, [], ab) and analyst.keyed(PACKS['2026-12'], None, [], ab)['ab.winner']['v'] == 1, 'A/B — ключами в пакете')
check('Обложка «цитата» через день (правка)' in row2['html'] and 'сработало' in row2['html'], 'HTML: таблица прошлых советов с итогом')
db.x('UPDATE studio_reports SET mini = mini WHERE id = %s', (out2['id'],))

# ======================= 8. отправка: PDF через К10, запасной ход — сообщение =======================
SENT = []


class R:
    def __init__(self, code):
        self.status_code = code


real_post = analyst.httpx.post
analyst.httpx.post = lambda url, **kw: (SENT.append((url, kw.get('json'))), R(200))[1]
res = analyst.send_report(out2['id'])
check(res['via'] == 'pdf' and SENT and SENT[0][0].endswith('/webhook/studio-analyst-pdf') and SENT[0][1]['pdf_b64'], 'PDF ушёл в К10 (sendDocument)')
check('Отчёт за декабрь 2026' in SENT[0][1]['caption'] and len(SENT[0][1]['caption']) <= 1000, 'подпись к PDF — до 1000 знаков')
check(db.q1('SELECT status FROM studio_reports WHERE id = %s', (out2['id'],))['status'] == 'sent', 'статус «отправлен»')
analyst.httpx.post = lambda url, **kw: R(500)
res = analyst.send_report(out2['id'])
ob = db.q1("SELECT text FROM studio_outbox WHERE kind = 'report' ORDER BY id DESC LIMIT 1")
check(res['via'] == 'text' and ob and 'PDF не ушёл' in ob['text'] and 'Тест отчёта' in ob['text'], 'К10 не принял — короткое сообщение в очередь уведомлений')
analyst.httpx.post = real_post

# ======================= 9. расписание: 3-го в 06:00, до 7-го догоняет, повторы ограничены =======================
c = analyst.cfg()
check(analyst.due(dt.datetime(2027, 1, 3, 5, 59, tzinfo=analyst.TZ), c) is None, 'до 06:00 3-го — рано')
check(analyst.due(dt.datetime(2027, 1, 3, 6, 0, tzinfo=analyst.TZ), c) == '2026-12', '3-го в 06:00 — отчёт за прошлый месяц')
check(analyst.due(dt.datetime(2027, 1, 7, 1, 0, tzinfo=analyst.TZ), c) == '2026-12' and analyst.due(dt.datetime(2027, 1, 8, 9, 0, tzinfo=analyst.TZ), c) is None,
      'догоняет до 7-го, 8-го уже нет')
RUNS = []
real_run = analyst.run
real_n = analyst.episodes_n
analyst.run = lambda did, m, send=False, actor='auto', ws='main': RUNS.append((did, m, send))
analyst.episodes_n = lambda did, m, ws='main': 2
db.x("DELETE FROM studio_reports WHERE direction_id = %s AND month = '2026-12'", (D,))
analyst.tick(dt.datetime(2027, 1, 3, 6, 5, tzinfo=analyst.TZ))
check(RUNS == [], 'два выпуска за месяц — отчёта нет, деньги целы')
analyst.episodes_n = lambda did, m, ws='main': 20
analyst.tick(dt.datetime(2027, 1, 3, 6, 5, tzinfo=analyst.TZ))
check(RUNS == [(D, '2026-12', True)], 'расписание: только направления с переключателем, сразу с отправкой')
# 29.12: 10.12 был пробный отчёт за декабрь, отправлен — и 3 января Студия решила бы, что декабрь уже закрыт
for st in ('sent', 'ready', 'error'):
    db.x("DELETE FROM studio_reports WHERE direction_id = %s AND month = '2026-12'", (D,))
    db.x("INSERT INTO studio_reports (workspace_id, direction_id, month, status, created_at) VALUES ('main', %s, '2026-12', %s, '2026-12-10 21:37+02')", (D, st))
    RUNS.clear()
    analyst.tick(dt.datetime(2027, 1, 3, 6, 5, tzinfo=analyst.TZ))
    check(RUNS == [(D, '2026-12', True)], f'пробный отчёт из середины месяца ({st}) итоговому не мешает')
db.x("DELETE FROM studio_reports WHERE direction_id = %s AND month = '2026-12'", (D,))
db.x("INSERT INTO studio_reports (workspace_id, direction_id, month, status, created_at) VALUES ('main', %s, '2026-12', 'sent', '2027-01-01 00:20+02')", (D,))
RUNS.clear()
analyst.tick(dt.datetime(2027, 1, 3, 9, 0, tzinfo=analyst.TZ))
check(RUNS == [], 'отправленный отчёт второй раз не пишется')
check(analyst.early({'created_at': dt.datetime(2026, 12, 31, 21, 59, tzinfo=dt.timezone.utc)}, '2026-12') and not analyst.early({'created_at': dt.datetime(2026, 12, 31, 22, 1, tzinfo=dt.timezone.utc)}, '2026-12')
      and not analyst.early({}, '2026-12'), 'месяц кончается в полночь по Софии')
db.x("DELETE FROM studio_reports WHERE direction_id = %s AND month = '2026-12'", (D,))
for _ in range(2):
    db.x("INSERT INTO studio_reports (workspace_id, direction_id, month, status, created_at) VALUES ('main', %s, '2026-12', 'error', '2027-01-03 06:10+02')", (D,))
analyst.tick(dt.datetime(2027, 1, 3, 12, 0, tzinfo=analyst.TZ))
check(RUNS == [], 'после 2 неудач за день — ждёт следующего дня')
analyst.tick(dt.datetime(2027, 1, 4, 6, 30, tzinfo=analyst.TZ))
check(RUNS == [(D, '2026-12', True)], 'на следующий день — снова пробует')
analyst.run, analyst.episodes_n = real_run, real_n
check(analyst.episodes_n(D, '2026-12') == 0, 'выпуски месяца считаются по дате публикации')

# ошибка Claude — отчёт с причиной, а не тишина
analyst._claude = lambda *a, **k: (_ for _ in ()).throw(analyst.AnalystError('В n8n нет включённого процесса «К10 · 🧮 Аналитик»'))
try:
    analyst.run(D, '2026-11', actor='test')
    check(False, 'ошибка Claude — исключение')
except analyst.AnalystError:
    r = analyst.latest(D, '2026-11')
    check(r['status'] == 'error' and 'К10' in r['error'], 'ошибка Claude — отчёт со статусом «ошибка» и причиной')
analyst._claude = fake_claude

# ответ Claude: инструментом или (запасной ход) JSON текстом; ошибка Anthropic — с описанием
class J:
    status_code = 200

    def __init__(self, j):
        self.j = j

    def json(self):
        return self.j


import importlib  # noqa: E402
fresh = importlib.reload(analyst)
SEEN = []
fresh.httpx.post = lambda url, **kw: (SEEN.append(kw['json']), J({'content': [{'type': 'tool_use', 'name': 'report', 'input': {'summary': []}}]}))[1]
check(fresh._claude('claude-opus-5-5', 's', 'u', fresh.REPORT_TOOL, 'p', 't', 100) == {'summary': []} and SEEN[0]['body']['tool_choice'] == {'type': 'auto'},
      'ответ инструментом; tool_choice auto (Opus 5.5 не принимает tool/any)')
fresh.httpx.post = lambda url, **kw: J({'content': [{'type': 'text', 'text': '```json\n{"summary": [], "sections": []}\n```'}]})
check(fresh._claude('m', 's', 'u', fresh.REPORT_TOOL, 'p', 't', 100) == {'summary': [], 'sections': []}, 'запасной ход: JSON текстом')
fresh.httpx.post = lambda url, **kw: J({'error': {'message': 'Bad request', 'description': 'tool_choice: type "tool" is not supported'}})
try:
    fresh._claude('m', 's', 'u', fresh.REPORT_TOOL, 'p', 't', 100)
    check(False, 'ошибка Anthropic — исключение')
except fresh.AnalystError as e:
    check('not supported' in str(e), 'ошибка Anthropic — с описанием причины')
fresh.httpx.post = real_post
analyst = fresh
monthpack.build = lambda did, month='', detail=False, ws='main': json.loads(json.dumps(PACKS[monthpack.month_range(month)[0]]))

# ======================= 10. API и MCP =======================
from app import main, mcp_server  # noqa: E402
u = {'workspace_id': 'main', 'login': 'test', 'role': 'owner'}
v = main.analyst_view(direction=D, month='2026-11', user=u)
check(v['month'] == '2026-11' and v['flag_on'] and v['report']['status'] == 'error' and len(v['recs']) == 2 and v['cfg']['writer'] == 'claude-opus-5-5',
      'API: отчёт, советы, настройки')
f = main.analyst_file(direction=D, month='2026-11', kind='pdf', user=u)
check(f.media_type == 'application/pdf' and f.body.startswith(b'%PDF'), 'API: PDF файлом')
f = main.analyst_file(direction=D, month='2026-11', kind='html', inline=True, user=u)
check(f.media_type.startswith('text/html') and b'<h1>' in f.body and 'inline' in f.headers['content-disposition'], 'API: страница отчёта (последняя с HTML)')
m = asyncio.run(mcp_server.auto_report(direction=D, month='2026-12'))
check(m['report'] is not None and len(m['ab']) == 2, 'MCP auto_report (get)')
m = asyncio.run(mcp_server.auto_report(direction=D, month='2026-11'))
check(m['report']['status'] == 'error' and len(m['recs']) == 2, 'MCP auto_report: ноябрь')

monthpack.build = monthpack_build
print('\nИТОГ:', 'всё ок' if not fails else f'ошибок {fails}')
db.close()
sys.exit(1 if fails else 0)
