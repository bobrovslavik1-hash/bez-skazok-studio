"""Карточка «кто это» (23.12, задача 78; studio/app/whois.py) — на Postgres; Claude, Викиданные и сервер монтажа — подставные, люди выдуманы.
Проверяем: место у слова, где ведущий один (соседние вставки не трогаем); метка и вставка — по месту в тексте; однофамилец и умерший не проходят;
число не из фактов — строки нет; известных за 10 дней не повторяем; плашка сценариста получает фото и строку; метка пропагандиста; репетиция ничего
не меняет; сценарий успели изменить — те же карточки встают в новый, успели записать — ничего не трогаем; переключатель выключен — не запускается; ошибка — выпуск как был.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/whois_check.py"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from psycopg.types.json import Jsonb  # noqa: E402
from app import livevideo as lv, people, whois  # noqa: E402

fails = 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)) if extra and not cond else ''))
    fails += 0 if cond else 1


pad = lambda n: ' '.join(['слово'] * n)  # noqa: E731
SCRIPT = {'title': 'Т', 'segments': [
    {'heading': 'Мосты', 'text': f'Мост разбит. [1] Об этом сообщил мэр Виталий Гоголь. [2] {pad(30)}. Сам Гоголь говорит: движение остановлено. {pad(20)}. [3] {pad(20)}.'},
    {'heading': 'Банк', 'text': f'{pad(12)}. Рада уволила главу банка Андрея Чехова. {pad(9)}. [4] {pad(8)}. Обязанности исполняет Дмитрий Носов. [5] {pad(40)}. Диктор Пётр Громкий сказал своё. {pad(30)}.'}],
    'inserts': [{'marker': 1, 'kind': 'map', 'anchor': 'Мост разбит.'}, {'marker': 2, 'kind': 'source_media', 'anchor': 'мэр Виталий Гоголь.'}, {'marker': 3, 'kind': 'source_media', 'anchor': 'слово.'},
                {'marker': 4, 'kind': 'number', 'anchor': 'слово.'}, {'marker': 5, 'kind': 'lower', 'label': 'Дмитрий Носов', 'sub': 'первый заместитель главы банка', 'kicker': 'Человек', 'anchor': 'Дмитрий Носов.'}]}

# ---------- место
lay = whois.layout(SCRIPT)
wi = whois.spot(lay[0], 'Гоголь')
check(wi > 0 and lay[0]['words'][wi] == 'Гоголь' and lay[0]['words'][wi - 1] == 'Сам', 'место — там, где ведущий один, а не под фото', (wi, lay[0]['words'][max(0, wi - 1):wi + 1]))
check(whois.spot(lay[1], 'Чехов') == -1, 'через 4 секунды следующая вставка — места нет', whois.spot(lay[1], 'Чехов'))
check(whois.spot(lay[1], 'Громкий') > 0 and whois.spot(lay[1], 'Нетакой') == -1, 'падежи и отсутствующая фамилия')
s2 = json.loads(json.dumps(SCRIPT))
mk = whois.add_marker(s2, 0, wi, {'kind': 'lower', 'label': 'Г'})
check(mk == '6' and 'Сам Гоголь [6] говорит:' in s2['segments'][0]['text'], 'метка — сразу после фамилии', s2['segments'][0]['text'][-260:-150])
check([str(i['marker']) for i in s2['inserts']] == ['1', '2', '6', '3', '4', '5'], 'вставка — в списке по месту в тексте', [i['marker'] for i in s2['inserts']])
check(whois.good_bio('До мэрии работал врачом', 'врач') and not whois.good_bio('В политике с 2015 года', 'с 2016 года') and whois.good_bio('В политике с 2016 года', 'с 2016 года'), 'число не из фактов — строки нет')

# ---------- Викиданные (подставные ответы той же формы)
hum = lambda q, ru, desc, **k: {'labels': {'ru': {'value': ru}}, 'aliases': {}, 'descriptions': {'ru': {'value': desc}}, 'sitelinks': {'ruwiki': {'title': ru}} if k.get('page', True) else {},  # noqa: E731
                                'claims': dict({'P31': [{'mainsnak': {'datavalue': {'value': {'id': k.get('cls', 'Q5')}}}}]},
                                               **({'P18': [{'mainsnak': {'datavalue': {'value': k['photo']}}}]} if k.get('photo') else {}),
                                               **({'P570': [{'mainsnak': {'datavalue': {'value': {'time': '1990'}}}}]} if k.get('dead') else {}))}
ENT = {'Q1': hum('Q1', 'Гоголь, Виталий Иванович', 'мэр', photo='Vitaly G.jpg'), 'Q2': hum('Q2', 'Виталий Гоголь', 'писатель XIX века', dead=True), 'Q3': hum('Q3', 'улица Виталия Гоголя', 'улица', cls='Q79007'),
       'Q4': hum('Q4', 'Виталий Гоголь', 'хоккеист'), 'Q5': hum('Q5', 'Дмитрий Носов', 'банкир, заместитель главы банка', photo='Nosov.png', page=False)}
CALLS = []


def fake_get(url, params):
    CALLS.append(url)
    if params.get('action') == 'wbsearchentities':
        return {'search': [{'id': q} for q in (('Q1', 'Q2', 'Q3', 'Q4') if 'Гогол' in params['search'] else ('Q5',) if 'Носов' in params['search'] else ())]}
    if params.get('action') == 'wbgetentities':
        return {'entities': {q: ENT[q] for q in params['ids'].split('|')}}
    return {'extract': 'Мэр с 2014 года. До этого — врач.'}


whois._get = fake_get
w = whois.wiki({'name': 'Виталий Гоголь', 'uk': 'Віталій Гоголь', 'en': ''})
check([x['id'] for x in w] == ['Q1', 'Q4'], 'умерший и улица — не кандидаты, имя с отчеством подходит', [x['id'] for x in w])
check(w and w[0]['photo'].endswith('Vitaly_G.jpg?width=640') and w[0]['text'].startswith('Мэр с 2014'), 'фото и текст — из записи человека', w[:1])

# ---------- весь путь
for t in ('k_inserts', 'k_episodes'):
    db.x(f'DROP TABLE IF EXISTS {t} CASCADE')
db.x("CREATE TABLE k_episodes (id text PRIMARY KEY, direction_id text, status text, topic text, script jsonb, meta jsonb DEFAULT '{}'::jsonb, created_at timestamptz DEFAULT now(), updated_at timestamptz DEFAULT now())")
db.x('CREATE TABLE k_inserts (episode_id text, marker text, kind text, spec jsonb, path text, status text, note text, PRIMARY KEY (episode_id, marker))')
ws = config.WORKSPACE
db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES (%s, 'news', 'Канал') ON CONFLICT DO NOTHING", (ws,))
db.set_setting('whois:shown', {}, ws)
db.x('DELETE FROM studio_people WHERE workspace_id = %s', (ws,))


def fresh(eid):
    db.x("INSERT INTO k_episodes (id, direction_id, status, script) VALUES (%s, 'news', 'inserts_ready', %s) ON CONFLICT (id) DO UPDATE SET script = EXCLUDED.script, meta = '{}'::jsonb, status = 'inserts_ready'", (eid, Jsonb(SCRIPT)))
    db.x('DELETE FROM k_inserts WHERE episode_id = %s', (eid,))
    for i in SCRIPT['inserts']:
        db.x("INSERT INTO k_inserts VALUES (%s, %s, %s, '{}', %s, 'ok', '')", (eid, str(i['marker']), i['kind'], f"/m/{i['marker']}.x"))


PEOPLE = [{'name': 'Виталий Гоголь', 'uk': 'Віталій Гоголь', 'en': 'Vitaliy Hohol', 'story': 1, 'role': 'мэр'}, {'name': 'Андрей Чехов', 'story': 2, 'role': 'глава банка'},
          {'name': 'Дмитрий Носов', 'story': 2, 'role': 'заместитель'}, {'name': 'Пётр Громкий', 'story': 2, 'role': 'ведущий ТВ'}]
CARDS = [{'name': 'Виталий Гоголь', 'match': 'Q1', 'role': 'мэр города', 'bio': 'Мэр с 2014 года, до этого — врач'}, {'name': 'Дмитрий Носов', 'match': 'Q5', 'role': 'исполняет обязанности главы банка', 'bio': 'В правлении с 1999 года'},
         {'name': 'Пётр Громкий', 'match': '', 'role': 'ведущий ТВ', 'bio': ''}]
ASKED, DREW = [], []


def ask(purpose, eid, model, system, content, effort=''):
    ASKED.append((purpose, content[0]['text']))
    return {'people': PEOPLE} if purpose == 'who_pick' else {'cards': CARDS}


def worker(path, body, timeout=0):
    DREW.append(body)
    return {'path': f"/m/{body['name']}.mov", 'photo': bool(body['data'].get('photo_url'))}


fresh('e1')
r = whois.run('e1', ask, worker, None, True)
check([c['name'] for c in r['cards']] == ['Виталий Гоголь', 'Дмитрий Носов'] or {c['name'] for c in r['cards']} == {'Виталий Гоголь', 'Дмитрий Носов'}, 'двое: мэр и тот, кого отметил сценарист; без места и без фактов — нет', r)
check(db.q1("SELECT script = %s AS same, meta FROM k_episodes WHERE id = 'e1'", (Jsonb(SCRIPT),)) == {'same': True, 'meta': {}} and db.q1("SELECT count(*) AS n FROM k_inserts WHERE episode_id = 'e1'")['n'] == 5, 'репетиция ничего не меняет')
check('СЮЖЕТ 1' in ASKED[0][1] and '[1]' not in ASKED[0][1] and 'Запись Q1' in ASKED[1][1] and 'Q2' not in ASKED[1][1], 'Claude видит текст без меток и только живых кандидатов')
r = whois.run('e1', ask, worker, None)
sc = db.q1("SELECT script, meta->'whois' AS w FROM k_episodes WHERE id = 'e1'")
row = db.q1("SELECT * FROM k_inserts WHERE episode_id = 'e1' AND marker = '6'") or {}
check('Сам Гоголь [6] говорит:' in sc['script']['segments'][0]['text'] and row.get('kind') == 'lower' and row.get('status') == 'ok' and row['spec']['who']['name'] == 'Виталий Гоголь', 'новая карточка стоит в сценарии и во вставках', row)
i6 = next((i for i in sc['script']['inserts'] if str(i['marker']) == '6'), {})
check(i6.get('anchor', '').endswith('Сам Гоголь') and i6.get('seconds') == 6.0, 'фраза для монтажа — точные слова текста', i6)
row5 = db.q1("SELECT kind, path, spec FROM k_inserts WHERE episode_id = 'e1' AND marker = '5'")
check(row5['path'].startswith('/m/who_') and row5['spec']['credit'] == 'Фото: Wikimedia Commons', 'плашка сценариста стала карточкой с фото', row5)
b = next(x for x in DREW if x['data']['label'] == 'Дмитрий Носов')
check(b['data']['bio'] == '' and b['data']['sub'] == 'исполняет обязанности главы банка', 'год не из фактов — строки нет, должность — из выпуска', b['data'])
check(sc['w']['state'] == 'done' and people.norm('Виталий Гоголь') in whois.shown(), 'отметка в выпуске и память показов')
fresh('e2')
r = whois.run('e2', ask, worker, None)
check([c['name'] for c in r['cards']] == ['Дмитрий Носов'], 'за последние 10 дней уже показывали — второй раз не ставим', r)

# ---------- карточка источника с английским заголовком
FS = {'segments': [{'text': 'Начало. [1] Киев Индепендент со ссылкой на сводки: за сутки атаки убили 7 человек и ранили 71 по всей стране. [2] Дальше.'}],
      'inserts': [{'marker': 1, 'kind': 'card', 'source_title': 'Заголовок по-русски'}, {'marker': 2, 'kind': 'card', 'source_title': '⚡️ Attacks kill 7, injure 71 across the country over past day', 'source_name': 'Kyiv Independent'}]}
check(whois.said_title(FS, '2') == 'За сутки атаки убили 7 человек и ранили 71 по всей стране.' and whois.said_title(FS, '1') == '', 'русский заголовок — словами ведущего, без названия издания', whois.said_title(FS, '2'))
db.x("INSERT INTO k_episodes (id, direction_id, status, script) VALUES ('f1', 'news', 'inserts_ready', %s)", (Jsonb(FS),))
for m in ('1', '2'):
    db.x("INSERT INTO k_inserts VALUES ('f1', %s, 'card', '{}', %s, 'ok', '')", (m, f'/m/{m}.mp4'))
r = whois.run('f1', lambda *a: {'people': []}, worker, None)
row = db.q1("SELECT path, spec FROM k_inserts WHERE episode_id = 'f1' AND marker = '2'")
check([x['marker'] for x in r['ru']] == ['2'] and row['path'] == '/m/ins_2_ru.mov' and DREW[-1]['data']['orig'].startswith('Attacks kill 7') and DREW[-1]['kind'] == 'card', 'английский заголовок — карточка по-русски, свой заголовок издания ниже', (r, row))
check(whois.run('f1', lambda *a: {'people': []}, worker, None)['ru'] == [] and db.q1("SELECT path FROM k_inserts WHERE episode_id = 'f1' AND marker = '1'")['path'] == '/m/1.mp4', 'второй раз не переделываем, русскую не трогаем')
db.x("DELETE FROM k_episodes WHERE id = 'f1'")
db.x("DELETE FROM k_inserts WHERE episode_id = 'f1'")

# ---------- метка, изменённый сценарий, ошибки, переключатель
people.upsert({'name': 'Пётр Громкий', 'role': 'ведущий', 'label': 'propaganda', 'label_text': 'пропагандист, санкции ЕС', 'label_src': 'https://eur-lex.europa.eu/x'})
CARDS[2].update(bio='Ведёт вечернюю программу')
fresh('e3')
r = whois.run('e3', ask, worker, None)
check(any(c['name'] == 'Пётр Громкий' and c['tag'] == 'пропагандист, санкции ЕС' for c in r['cards']), 'у человека из реестра — метка', r)
db.set_setting('whois:shown', {}, ws)
fresh('e4')


def slow(path, body, timeout=0):
    db.x("UPDATE k_episodes SET script = jsonb_set(script, '{title}', '\"Другой\"') WHERE id = 'e4'")
    return worker(path, body)


n_ask = len(ASKED)
r = whois.run('e4', ask, slow, None)
sc4 = db.q1("SELECT script FROM k_episodes WHERE id = 'e4'")['script']
check([c['name'] for c in r['cards']][:1] == ['Виталий Гоголь'] and sc4['title'] == 'Другой' and re.search(r'Сам Гоголь \[\d+\] говорит:', sc4['segments'][0]['text']) and len(ASKED) - n_ask == 2,
      'сценарий успели изменить (02.01) — те же карточки встали в новый, Claude второй раз не спрашивали', (r, len(ASKED) - n_ask))
db.set_setting('whois:shown', {}, ws)
fresh('e4')


def director(path, body, timeout=0):   # «Режиссёр сцен» за это время поставил сцену на место карточки и заменил плашку
    e4 = db.q1("SELECT script FROM k_episodes WHERE id = 'e4'")['script']
    if '[201]' not in e4['segments'][0]['text']:
        e4['segments'][0]['text'] = e4['segments'][0]['text'].replace('Сам Гоголь говорит: движение', 'Сам Гоголь говорит: [201] движение')
        e4['inserts'] = [dict(i, kind='scene') if str(i['marker']) == '5' else i for i in e4['inserts']] + [{'marker': '201', 'kind': 'scene'}]
        db.x("UPDATE k_episodes SET script = %s WHERE id = 'e4'", (Jsonb(e4),))
    return worker(path, body)


r = whois.run('e4', ask, director, None)
sc4 = db.q1("SELECT script FROM k_episodes WHERE id = 'e4'")['script']
check(not any(c['name'] in ('Виталий Гоголь', 'Дмитрий Носов') for c in r['cards']) and '[201]' in sc4['segments'][0]['text'] and db.q1("SELECT path FROM k_inserts WHERE episode_id = 'e4' AND marker = '5'")['path'] == '/m/5.x',
      'место заняла сцена, плашку заменили — карточки поверх них не ставим', r)
db.set_setting('whois:shown', {}, ws)
fresh('e4')


def filmed(path, body, timeout=0):
    db.x("UPDATE k_episodes SET status = 'used' WHERE id = 'e4'")
    return worker(path, body)


r = whois.run('e4', ask, filmed, None)
check(r['cards'] == [] and 'записан' in r.get('why', '') and db.q1("SELECT count(*) AS n FROM k_inserts WHERE episode_id = 'e4'")['n'] == 5 and db.q1("SELECT script = %s AS s FROM k_episodes WHERE id = 'e4'", (Jsonb(SCRIPT),))['s'],
      'сценарий успели записать — ничего не трогаем', r)
fresh('e5')
r = whois.run('e5', lambda *a: (_ for _ in ()).throw(RuntimeError('нет связи')), worker, None)
check(r['state'] == 'error' and r['tries'] == 1 and db.q1("SELECT script = %s AS s FROM k_episodes WHERE id = 'e5'", (Jsonb(SCRIPT),))['s'], 'ошибка — выпуск как был, есть ещё попытка', r)
# 25.12: «Новый вид вставок», «Вставки в шортсах» и «Субтитры по сценарию» у новостей включаются один раз; выключил человек — сами не вернутся
db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES ('main', 'news', 'Без сказок — новости'), ('main', 'witest', 'Проба') ON CONFLICT DO NOTHING")
db.x("DELETE FROM studio_settings WHERE key = 'mig:news_ins_look_2512'")
LOOK = ('fx_ins_look', 'fx_short_inserts', 'fx_sub_fix')
db.x("UPDATE studio_directions SET fx_ins_look = 'FALSE', fx_short_inserts = 'FALSE', fx_sub_fix = 'FALSE' WHERE id IN ('news', 'witest')")
db.init()
on = {r['id']: [r[k] for k in LOOK] for r in db.q("SELECT id, fx_ins_look, fx_short_inserts, fx_sub_fix FROM studio_directions WHERE id IN ('news', 'witest')")}
check(on == {'news': ['TRUE'] * 3, 'witest': ['FALSE'] * 3}, 'три переключателя включены у новостей, у остальных — нет', on)
db.x("UPDATE studio_directions SET fx_ins_look = 'FALSE' WHERE id = 'news'")
db.init()
check(not whois.flag_on('news'), 'выключил человек — второй раз сами не включаются')
# «Пропустил сюжет — без его вставок» (задача 86) — так же: у новостей, один раз
skip = lambda: {r['id']: r['v'] for r in db.q("SELECT id, fx_skip_story AS v FROM studio_directions WHERE id IN ('news', 'witest')")}  # noqa: E731
db.x("DELETE FROM studio_settings WHERE key = 'mig:news_skip_story_2612'")
db.x("UPDATE studio_directions SET fx_skip_story = 'FALSE' WHERE id IN ('news', 'witest')")
db.init()
first = skip()
db.x("UPDATE studio_directions SET fx_skip_story = 'FALSE' WHERE id = 'news'")
db.init()
check(first == {'news': 'TRUE', 'witest': 'FALSE'} and skip()['news'] == 'FALSE', '«Пропустил сюжет» включён у новостей один раз; выключил человек — сам не вернулся', (first, skip()))
db.x("UPDATE studio_directions SET fx_ins_look = 'TRUE' WHERE workspace_id = %s AND id = 'news'", (ws,))
check(whois.flag_on('news'), 'переключатель включён')
db.x("DELETE FROM k_episodes WHERE id <> 'e5'")
db.x('DELETE FROM k_inserts WHERE episode_id <> %s', ('e5',))
config.WORKER_KEY = 'x'
lv.ask, lv._worker = ask, worker
db.set_setting('whois:shown', {}, ws)
done = lv.tick(ws)
check([d for d in done if d[1] == 'who' and d[2] == 3] and lv.tick(ws) == [], 'цикл Студии ставит карточки сам и один раз', done)
# 25.12: репетиция по ключу сервера монтажа — /internal/who (инструмента live_video_tool в чате может не быть)
try:
    from fastapi.testclient import TestClient
    from app import main
    cl = TestClient(main.app.inner if hasattr(main.app, 'inner') else main.app)
    db.set_setting('whois:shown', {}, ws)
    fresh('e6')
    look = lambda: db.q1("SELECT script, meta, status, (SELECT count(*) FROM k_inserts WHERE episode_id = 'e6') AS n FROM k_episodes WHERE id = 'e6'")  # noqa: E731
    was = look()
    r = cl.post('/internal/who', json={'episode_id': 'e6'}, headers={'x-worker-key': 'x'})
    check(cl.post('/internal/who', json={'episode_id': 'e6'}).status_code == 403 and cl.post('/internal/who', json={'episode_id': 'e6'}, headers={'x-worker-key': 'y'}).status_code == 403, 'репетиция — только с ключом')
    check(r.status_code == 200 and len(r.json()['cards']) == 3 and look() == was and whois.shown() == {}, 'репетиция показывает карточки и ничего не меняет', r.text[:300])
    check('error' in cl.post('/internal/who', json={'episode_id': 'нет'}, headers={'x-worker-key': 'x'}).json(), 'нет сценария — так и сказано')
except ImportError as e:
    print('пропуск проверки через приложение:', e)
db.close()
print('ИТОГ:', 'всё хорошо' if not fails else f'ошибок {fails}')
sys.exit(1 if fails else 0)
