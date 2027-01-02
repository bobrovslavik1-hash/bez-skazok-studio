"""Режиссёр сцен (28.12, задача 94; app/scenedir.py): предложения Claude проверяются по тексту сюжета, проба — на сервере монтажа, метки в текст без изменения слов.
Нужен Postgres (PG*). Claude и сервер монтажа — подставные; проба сцен — ещё и настоящая (worker/sceny.rehearse), если рядом есть программы сцен."""
import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..'), HERE]
from app import config, db, factory, scenedir as S  # noqa: E402

config.WORKER_KEY = 'x'
db.init()
ok = True
NOTES = []
db.notify = lambda text, kind='info', ws=None: NOTES.append((text, kind))


def check(cond, what, extra=''):
    global ok
    print(('OK  ' if cond else 'FAIL ') + what + (('  ' + str(extra)[:900]) if not cond else ''))
    ok = ok and bool(cond)


T0 = ('197 ударных дронов запустила Россия этой ночью — и снова есть погибшие [1]. За сутки по Украине — не меньше 10 погибших и 66 раненых. Дальше в выпуске: Минэкономики предлагает бронь для 100% работников, если '
      'компания сама отдаёт людей в армию. Лавров отказался от постоянного прекращения огня. И украинские ракеты по заводу, который делает ракеты для ударов по нам. Разберу, кого это коснётся. Начинаем с ночной атаки. '
      'Сбиты или подавлены 165 [3]. Но попадания зафиксированы на 15 локациях, обломки упали ещё на 14. В 8 утра до 10 дронов всё ещё были в воздухе и летели к области. В Запорожье россияне целились в Днепровский район, там погибли люди [4].')
T1 = ('Минэкономики предлагает новую схему брони, пишет УНИАН [11]. Её озвучил министр экономики Александр Кравченко, и суть такая. Предприятие каждый месяц передаёт в армию 1% от числа своих военнообязанных работников. '
      'За год это 12%. Взамен компания получает право забронировать 100% [12]. Пока это идея министра, а не закон.')
T2 = ('В Киеве умер 44-летний Владимир Ерещенко [30]. 24-го на проспекте Гонгадзе он гулял с собаками, его едва не сбил Jeep. Водитель несколько раз ударил Владимира в голову, и тот потерял сознание. '
      '27-го полиция объявила водителю подозрение — до 8 лет. Суд отправил его под стражу на 60 суток с правом залога.')
SC = {'title': 'Ночь', 'segments': [{'heading': 'Ночь: 197 дронов', 'text': T0}, {'heading': 'Бронь 100%', 'text': T1}, {'heading': 'Киев: умер мужчина', 'text': T2}], 'inserts': [
    {'marker': '1', 'kind': 'source_media', 'label': '', 'sub': '', 'anchor': 'погибшие', 'source': 'S1-1', 'seconds': 5, 'strike': False, 'diagram': [], 'quote': '', 'number': '', 'place': ''},
    {'marker': '3', 'kind': 'callout', 'label': '165 из 197', 'sub': 'сбиты или подавлены', 'source': 'S1-1', 'seconds': 3},
    {'marker': '4', 'kind': 'source_media', 'source': 'S1-2'}, {'marker': '11', 'kind': 'source_media', 'source': 'S2-1'},
    {'marker': '12', 'kind': 'callout', 'label': '1% в месяц', 'sub': 'за бронь 100%', 'source': 'S2-1', 'seconds': 3}, {'marker': '30', 'kind': 'screenshot', 'source': 'S3-1'}]}
GOOD = {'scenes': [
    {'story': 0, 'after': 'попадания зафиксированы на 15 локациях', 'label': '15 локаций', 'sub': 'с попаданиями'},
    {'story': 1, 'marker': '12', 'scene': {'t': 'steps', 'title': 'Новая схема брони', 'items': [['1% в месяц', 'передаёт предприятие в армию'], ['12% за год', 'столько выходит'], ['Бронь 100%', 'право компании']]}},
    {'story': 2, 'after': 'объявила водителю подозрение — до 8 лет', 'label': '', 'sub': '', 'scene': {'t': 'time', 'kick': 'Хроника дела', 'items': [['24 дек', 'водитель ударил Владимира'], ['27 дек', 'подозрение — до 8 лет'], ['Суд', 'под стражу на 60 суток']]}},
    # дальше — всё, что ставить нельзя
    {'story': 0, 'after': 'не меньше 10 погибших и 66 раненых', 'label': '76 жертв', 'sub': 'за сутки'},
    {'story': 0, 'after': 'таких слов в тексте нет', 'label': '15 локаций', 'sub': 'с попаданиями'},
    {'story': 1, 'marker': '11', 'scene': {'t': 'steps', 'items': [['а', 'б'], ['в', 'г'], ['д', 'е']]}},
    {'story': 0, 'after': 'россияне целились в Днепровский район', 'label': '8 утра', 'sub': 'дроны в воздухе'},
    {'story': 2, 'after': 'отправил его под стражу на 60 суток', 'label': '60 суток', 'sub': 'решил судья Петров Иванович'},
    {'story': 9, 'after': 'раз два три', 'label': '15 локаций', 'sub': 'с попаданиями'}, 'мусор', {'scene': 'строка'}],
    'teaser': [{'after': 'бронь для 100% работников', 'marker': '11'}, {'after': 'Лавров отказался от постоянного прекращения огня', 'marker': '99'}]}

# ---------- 1. без базы ----------
t = 'Сбиты 165 [3]. Долг — 5 млрд грн [23]. Он сказал: «Мы не пойдём». Мы не пойдём туда. Бронь 100% за 1%.'
check(t[:S.spot(t, 'Долг — 5 млрд грн')].endswith('5 млрд грн') and t[:S.spot(t, 'Сбиты 165')].endswith('165') and t[:S.spot(t, 'Бронь 100%')].endswith('100%'), 'место — сразу за словами, знак % не отрывается')
check([S.spot(t, x) for x in ('Мы не пойдём', 'Мы не пой', 'нет такого', '', 'Долг')] == [-1] * 5, 'дважды, обрывок слова, нет в тексте, одно слово — места нет', [S.spot(t, x) for x in ('Мы не пойдём', 'Мы не пой', 'нет такого', '', 'Долг')])
check([S.brief('Новая схема брони', 16), S.brief('Хроника', 16), S.brief('Сверхдлинноеслово и хвост', 16)] == ['Новая схема', 'Хроника', 'Сверхдлинноеслов'] and S.order_of(dict(GOOD['scenes'][0], story='0'), SC, False, S.CFG)['si'] == 0, 'подпись запасной карточки — целыми словами')
check(S.said({'label': '15 локаций', 'sub': 'с попаданиями'}, T0) is None and S.said({'label': '1 500 домов'}, 'без света 1500 домов') is None and S.said({'scene': {'t': 'poll', 'items': [['Дачич', 8.51]]}}, 'Дачич — 8,51%') is None, 'числа из текста: пробелы и запятые не мешают')
check('76' in S.said({'label': '76 жертв'}, T0) and 'Петров' in S.said({'sub': 'решил Петров'}, T2) and S.said({'sub': 'удар по Владимиру'}, T2) is None, 'чужое число и чужое имя видны')
new, own, pics = S.build(SC, [S.order_of(o, SC, False, S.CFG) for o in GOOD['scenes'][:3]], [{'from': '11', 'pos': S.spot(T0, 'бронь для 100% работников'), 'anchor': 'бронь для 100% работников'}])
check(list(own) == ['201', '12', '202'] and pics == {'203': '11'} and '15 локациях [201],' in new['segments'][0]['text'] and '100% работников [203], если' in new['segments'][0]['text'] and 'до 8 лет [202].' in new['segments'][2]['text'],
      'метки 201+ стоят в тексте, слова те же', (list(own), pics, new['segments'][0]['text'][:400]))
i = S.by_marker(new)
check(i['12']['scene']['t'] == 'steps' and i['12']['label'] == '1% в месяц' and i['202']['scene']['t'] == 'time' and i['202']['label'] == 'Хроника дела' and i['201']['kind'] == 'callout' and i['201']['source'] == 'S1-1'
      and i['203']['kind'] == 'source_media' and i['203']['source'] == 'S2-1', 'вставки: заказ у своей карточки, новые — с источником сюжета, фото темы — копия', i)
check(S.without(new, ['201', '12', '202', '203']) == dict(copy.deepcopy(SC)), 'убрать всё — сценарий прежний')
p = S.prompt(SC, False, S.CFG, {'11': 'Бронь 100%'})
check('[1] чужое' in p and 'Число на своей карточке и так оживает само' in p and '[12] своя карточка: 1% в месяц · за бронь 100%' in p and 'ФОТО: [11]' in p and '{n}' not in p and '{first}' not in p and 'TEASER' not in p and 'не больше 6' in p and 'teaser' in p and 'teaser' not in S.prompt(SC, True, S.CFG), 'запрос: что стоит, чужое не трогать, фото тем — только длинному')

# сцены с настоящей картинкой: персона, документ, было — стало (28.12)
PT = ('Сергей Лавров дал интервью ТАСС [6]. На постоянное прекращение огня Москва не пойдёт, пишет Киев индепендент [7]. Это пересказывает и РБК-Украина [9]. Он говорит о «прочном» мире, и на это ссылаются все [10]. '
      'Слова министра прозвучали за сутки до встречи в Женеве, а сам он туда не поедет и отправит заместителя, об этом объявили вечером в Москве.')
PS = {'title': 'Лавров', 'segments': [{'heading': 'Лавров', 'text': PT}], 'inserts': [
    {'marker': '6', 'kind': 'lower', 'label': 'Сергей Лавров', 'sub': 'глава МИД России'}, {'marker': '7', 'kind': 'screenshot', 'source_title': 'Лавров сказал'},
    {'marker': '9', 'kind': 'source_media', 'source_title': 'Росія не піде, - Лавров', 'media_url': 'https://www.rbc.ua/static/img/_/l/_lavrov_gettyimages_2193343020_1300x820.jpg?w=1'},
    {'marker': '10', 'kind': 'source_media', 'source_title': 'Лавров и мир', 'media_url': 'https://cdn4.telesco.pe/file/WGYelEj8LIUky.jpg'}]}
WHO = {'story': 0, 'after': 'прозвучали за сутки до встречи в Женеве', 'scene': {'t': 'person', 'photo': '[9]', 'name': 'Сергей Лавров', 'role': 'министр', 'items': ['в Женеву не поедет', 'отправит заместителя']}}


def why(o, vert=False):
    try:
        S.order_of(o, PS, vert, S.CFG)
    except S.SceneError as x:
        return str(x)
    return ''


who = lambda **k: dict(WHO, scene=dict(WHO['scene'], **k))  # noqa: E731
o = S.order_of(WHO, PS, False, S.CFG)
check(o['scene']['photo'] == '9' and o['scene']['role'] == 'глава МИД России' and (o['label'], o['sub']) == ('Сергей Лавров', 'глава МИД России'), 'персона: должность — из надписи сюжета, запасная карточка — имя и должность', o)
check('не подписано' in why(who(photo='10')) and 'не подписано' in why(who(name='Иван Петров')) and 'нет такого фото' in why(who(photo='7')) and 'не сказано' in why(who(items=['родился в Тбилиси, окончил институт'])) and 'нет шаблона' in why(WHO, True),
      'чужое фото, чужое имя, выдуманный факт, короткий — нет', [why(who(photo='10')), why(who(name='Иван Петров')), why(who(photo='7')), why(who(items=['родился в Тбилиси, окончил институт'])), why(WHO, True)])
check([S.named(n, {'media_url': u}) for n, u in (('Дональд Трамп', 'https://x.org/a/donald-trump-2.jpg'), ('Роберт Фицо', 'https://x.org/Robert_Fico_2024.jpg?x=1'), ('Владимир Зеленский', 'https://x.org/zelenskyy.webp'), ('Ангела Меркель', 'https://x.org/merz.jpg'), ('Ким', 'https://x.org/kim.jpg'))]
      == [True, True, True, False, False], 'фамилия в адресе снимка: латиницей и как принято писать')
doc = {'marker': '7', 'scene': {'t': 'doc', 'title': 'Москва не пойдёт'}}
check(S.order_of(doc, PS, False, S.CFG)['marker'] == '7' and 'только на скрин' in why({'story': 0, 'after': WHO['after'], 'scene': {'t': 'doc'}}) and 'не поставить' in why(dict(doc, marker='9')) and 'нет шаблона' in why(doc, True), 'документ — только на своём скрине', why(dict(doc, marker='9')))
two = {'story': 0, 'after': WHO['after'], 'scene': {'t': 'before', 'a': '9', 'b': '10', 'la2': 'вчера', 'lb2': 'сегодня', 'title': 'Москва'}}
check(S.order_of(two, PS, False, S.CFG)['scene']['b'] == '10' and 'нет такого фото' in why(dict(two, scene=dict(two['scene'], a='7'))), 'было — стало: два фото этого сюжета')
new, own, _ = S.build(PS, [S.order_of(doc, PS, False, S.CFG), S.order_of(WHO, PS, False, S.CFG)], [])
check(S.by_marker(new)['7']['scene']['t'] == 'doc' and S.by_marker(new)['7']['kind'] == 'screenshot' and own['201']['scene']['t'] == 'person' and S.without(new, list(own)) == PS, 'скрин остаётся скрином, убрать — как было', own)
p, q = S.prompt(PS, False, S.CFG), S.prompt(PS, True, S.CFG)
check('[7] чужое, скрин: «Лавров сказал»' in p and '[9] чужое, фото: «Росія' in p and '[6] надпись: Сергей Лавров — глава МИД России' in p and '"t":"person"' in p and '"t":"person"' not in q and '{pict}' not in p + q and '[9] чужое, фото;' in q, 'подсказка: что на каждой чужой метке', p[-900:])

# ---------- 2. с базой ----------
db.x("DELETE FROM k_inserts WHERE episode_id LIKE 'sd-%'")
db.x("DELETE FROM k_episodes WHERE id LIKE 'sd-%'")
db.x("INSERT INTO studio_directions (workspace_id, id, name, format) VALUES ('main', 'news', 'Новости', 'horizontal') ON CONFLICT DO NOTHING")
db.x("UPDATE studio_directions SET fx_scenes = 'TRUE', fx_scene_dir = 'TRUE', format = 'horizontal', inserts = 'card,quote,number,screenshot,source_media' WHERE id = 'news'")
J = S.Jsonb


def put(eid, status='inserts_ready', sc=SC, ago='1 minute'):
    db.x('DELETE FROM k_episodes WHERE id = %s', (eid,))
    db.x("INSERT INTO k_episodes (id, direction_id, mode, status, script, meta, created_at) VALUES (%s, 'news', 'sources', %s, %s, '{}', now() - %s::interval)", (eid, status, J(sc), ago))
    db.x('DELETE FROM k_inserts WHERE episode_id = %s', (eid,))
    for x in sc['inserts']:
        db.x("INSERT INTO k_inserts (episode_id, marker, kind, path, status, note, spec) VALUES (%s, %s, %s, %s, 'ok', '', '{}')", (eid, x['marker'], x['kind'], f"/x/ins_{x['marker']}.jpg"))


CALLS, W, bad = [], [], {}


def ask(body, purpose, eid, timeout=0, tries=1):
    CALLS.append((body, purpose, eid))
    return {'content': [{'type': 'thinking', 'thinking': '{…}'}, {'type': 'text', 'text': 'Вот:\n' + json.dumps(GOOD, ensure_ascii=False)}]}


def server(body):
    W.append(body)
    return {'markers': {m: bad.get(m) or {'ok': True, 'scene': 'number', 'secs': 3.0} for m in body['markers']}}


def draw(path, body, timeout):
    return {'path': '/x/%s.mov' % body['name'], 'kind': body['kind']}


put('sd-1')
r = S.run_once(call=ask, worker=server, make=draw)
e = db.q1("SELECT script, meta, status FROM k_episodes WHERE id = 'sd-1'")
I = {x['marker']: x for x in db.q("SELECT marker, kind, path, status FROM k_inserts WHERE episode_id = 'sd-1'")}
check(r and r['n'] == 3 and set(r['own']) == {'201', '12', '202'} and r['pics'] == {'203': '11'} and e['status'] == 'inserts_ready', 'поставил три сцены и картинку темы', r)
check(len(r['no']) == 8, 'восемь негодных — с причиной', r['no'])
check(I['201']['path'].endswith('ins_201.mov') and I['202']['kind'] == 'callout' and I['203']['path'] == '/x/ins_11.jpg' and I['12']['path'] == '/x/ins_12.jpg', 'файлы: запасные карточки нарисованы, фото — то же', I)
check('[201]' in e['script']['segments'][0]['text'] and e['meta']['scene_dir']['own']['202'].startswith('число') and len(W) == 1 and W[0]['vertical'] is False and W[0]['files']['11'] == '/x/ins_11.jpg' and CALLS[0][1] == 'scene-dir', 'сценарий и итог записаны', e['meta'])
check(len(NOTES) == 1 and NOTES[0][0].startswith('🎬 Живые сцены в длинный') and 'картинки тем' in NOTES[0][0], 'одно сообщение', NOTES)
check(S.run_once(call=ask, worker=server, make=draw) is None and len(CALLS) == 1, 'второй раз тот же сценарий не трогает')
check(S.undo('sd-1')['removed'] and db.q1("SELECT script FROM k_episodes WHERE id = 'sd-1'")['script'] == SC and not db.q("SELECT 1 FROM k_inserts WHERE episode_id = 'sd-1' AND marker LIKE '20%%'"), 'undo: сценарий и список вставок прежние')
bad = {'202': {'ok': False, 'why': 'не успеть прочитать'}}
put('sd-2')
r = S.run_once(call=ask, worker=server, make=draw)
e = db.q1("SELECT script FROM k_episodes WHERE id = 'sd-2'")['script']
check(set(r['own']) == {'201', '12'} and '[202]' not in e['segments'][2]['text'] and '202' not in S.by_marker(e) and ['time', 'не успеть прочитать'] in r['no'], 'не прошла пробу — этой сцены нет, остальные стоят', r)
bad = {}


def late(body):
    db.x("UPDATE k_episodes SET script = jsonb_set(script, '{title}', '\"Правка\"') WHERE id = 'sd-3'")
    return server(body)


put('sd-3')
r = S.run_once(call=ask, worker=late, make=draw)
e = db.q1("SELECT script, meta FROM k_episodes WHERE id = 'sd-3'")
check('изменился' in r['error'] and e['script']['title'] == 'Правка' and '[201]' not in e['script']['segments'][0]['text'] and not db.q("SELECT 1 FROM k_inserts WHERE episode_id = 'sd-3' AND marker LIKE '20%%'"), 'сценарий правили в это время — чужую правку не затираем', r)
check(e['meta']['scene_dir'].get('retry') and S.run_once(call=ask, worker=server, make=draw) is None, 'вторая попытка — не сразу', e['meta'])
SOON = "UPDATE k_episodes SET meta = jsonb_set(meta, '{scene_dir,retry}', to_jsonb((now() - interval '1 minute')::text)) WHERE id = %s"
db.x(SOON, ('sd-3',))
n = len(CALLS)
r = S.run_once(call=ask, worker=server, make=draw)
e = db.q1("SELECT script, meta FROM k_episodes WHERE id = 'sd-3'")
check(r.get('n') == 3 and len(CALLS) == n and '[201]' in e['script']['segments'][0]['text'] and e['script']['title'] == 'Правка' and 'answer' not in e['meta']['scene_dir'], 'через минуту — тот же ответ на новом тексте, Claude второй раз не звали', r)
put('sd-3')
mute = lambda *a, **k: {'content': [{'type': 'text', 'text': 'не знаю'}]}  # noqa: E731
S.run_once(call=mute, worker=server, make=draw)
db.x(SOON, ('sd-3',))
r = S.run_once(call=mute, worker=server, make=draw)
e = db.q1("SELECT meta FROM k_episodes WHERE id = 'sd-3'")['meta']['scene_dir']
check('не по форме' in r['error'] and e['tries'] == 2 and not e.get('retry') and S.run_once(call=ask, worker=server, make=draw) is None, 'две неудачи — больше не пробует, сценарий прежний', e)
n = len(CALLS)
put('sd-4', status='script_ready')
put('sd-5', ago='9 hours')
put('sd-6')
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, script, meta) VALUES ('sd-r6', 'news', 'rec', 'recording', '{}', '{\"script_id\": \"sd-6\"}')")
check(S.run_once(call=ask, worker=server, make=draw) is None, 'длинный ждёт свои вставки; старый и уже записанный — не трогаем')
db.x("DELETE FROM k_episodes WHERE id = 'sd-r6'")
db.x("UPDATE studio_directions SET fx_scene_dir = 'FALSE' WHERE id = 'news'")
check(S.run_once(call=ask, worker=server, make=draw) is None and len(CALLS) == n, 'выключен — Claude не зовём')
db.x("INSERT INTO studio_directions (workspace_id, id, name, format, fx_scenes, fx_scene_dir) VALUES ('main', 'sd_v', 'Короткие', 'vertical', 'TRUE', 'TRUE') ON CONFLICT (workspace_id, id) DO UPDATE SET fx_scene_dir = 'TRUE', fx_scenes = 'TRUE'")
db.x("UPDATE k_episodes SET direction_id = 'sd_v' WHERE id = 'sd-4'")
made = []
r = S.run_once(call=ask, worker=server, make=lambda *a: made.append(a))
check(r and r['id'] == 'sd-4' and W[-1]['vertical'] is True and not made and not r['pics'] and r['n'] == 3 and 'короткий' in NOTES[-1][0], 'короткий: карточки 9:16 рисует монтаж, фото тем не ставим', r)

# проба в фоне: ничего не меняет, итог — вторым вызовом; репетиция — без сообщения Алексу
put('sd-8')
r = S.try_bg('sd-8', call=ask, worker=server, wait=True)
t = S.try_bg()
check(r['status'] == 'running' and t['status'] == 'done' and t['id'] == 'sd-8' and {x['marker'] for x in t['scenes']} == {'201', '12', '202'} and len(t['no']) == 8, 'проба в фоне: сцены и отказы с причиной', t)
check(db.q1("SELECT script FROM k_episodes WHERE id = 'sd-8'")['script'] == SC, 'проба сценарий не трогает')
check('сценария' in S.try_bg('sd-нет', wait=True).get('note', 'сценария') + str(S.try_bg().get('error')), 'нет такого сценария — причина, а не сбой', S.try_bg())
db.x("DELETE FROM k_episodes WHERE id = 'sd-8'")
put('sd-9', status='script_ready')
db.x("UPDATE k_episodes SET direction_id = 'sd_v', meta = '{\"rehearsal\": true}' WHERE id = 'sd-9'")
n = len(NOTES)
r = S.run_once(call=ask, worker=server, make=draw)
check(r and r['id'] == 'sd-9' and r['n'] == 3 and len(NOTES) == n, 'репетиция: сцены ставятся, сообщения нет', (r, NOTES[n:]))

# ---------- 3. настоящая проба сцен ----------
W_ = os.path.join(HERE, '..', '..', 'worker')
try:
    sys.path[:0] = [W_, os.path.join(W_, 'scenes')]
    import make
    import sceny
    make.ready()
except Exception as x:  # noqa
    print('—   настоящая проба: здесь нет программ сцен (%s)' % str(x)[:80])
else:
    put('sd-7')
    db.x("UPDATE studio_directions SET fx_scene_dir = 'TRUE' WHERE id = 'news'")
    r = S.run_once(call=ask, worker=lambda b: {'markers': sceny.rehearse(b['script'], b['markers'], b['vertical'])}, make=draw)
    check(r and r['own'].get('12', '').startswith('схема') and r['own'].get('202', '').startswith('хроника') and '201' in r['own'], 'настоящая проба: число, схема и хроника встают', r)

db.x("DELETE FROM k_inserts WHERE episode_id LIKE 'sd-%'")
db.x("DELETE FROM k_episodes WHERE id LIKE 'sd-%'")
db.x("DELETE FROM studio_directions WHERE id = 'sd_v'")
print('ИТОГ: ' + ('всё хорошо' if ok else 'есть ошибки'))
sys.exit(0 if ok else 1)
