"""Обложка: 8 шаблонов и ротация «не как вчера» (08.12, этап 2 плана) — Студия, на настоящей Postgres и настоящем сценарии 8.12.
Сервер монтажа подменён: рисует «как будто» и отвечает 409 на «лицо ведущего» (записи нет) — Студия должна взять следующий шаблон.
Проверяем: вставки по видам; варианты Claude проверяются (цифра — как во вставке, цитата — дословно, подпись — с фамилией);
история 5 обложек; шаблон не как у 2 последних, цвет не как у последней, «усталая» тема — в самый конец; «Другой шаблон»;
«Варианты для теста»; правки строк по шаблону; без переключателя — прежняя обложка и прежняя просьба к Claude (слово в слово).
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/cover_rotation_check.py
(база с таблицами worker/schema.sql; миграции Студии проверка применяет сама)"""
import gzip, importlib.util, json, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, os.path.join(HERE, '..'))
os.environ.setdefault('MEDIA_DIR', tempfile.mkdtemp())
from app import config, db  # noqa: E402

config.MEDIA_DIR = os.environ['MEDIA_DIR']
config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from app import cover, pubtexts  # noqa: E402
from psycopg.types.json import Jsonb  # noqa: E402

fails = 0


def check(cond, msg):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg)
    fails += 0 if cond else 1


fx = json.loads(gzip.open(os.path.join(HERE, 'fixtures', 'memory_scripts_0708.json.gz')).read())
S7, S8 = fx['scripts']
P = 'ctest-'
for t in ('k_episodes', 'k_inserts'):
    db.x(f"DELETE FROM {t} WHERE {'id' if t == 'k_episodes' else 'episode_id'} LIKE %s", (P + '%',))
db.x("DELETE FROM studio_directions WHERE id = 'ctest'")
db.x("INSERT INTO studio_directions (workspace_id, id, name, mode, accent_color, fx_cover, fx_cover_pick, fx_cover_rotation, host_on_camera) "
     "VALUES ('main', 'ctest', 'Без сказок — новости', 'sources', '#E53935', 'TRUE', 'TRUE', 'TRUE', 'TRUE')")

# сценарий 8.12 и его вставки: живые фото и скриншоты — файлами на «общем томе», карты — готовыми роликами
sid, eid = P + 's0812', P + 'r0812'
script = S8['script']
media = os.path.join(config.MEDIA_DIR, sid)
os.makedirs(media, exist_ok=True)
for it in script['inserts']:
    m, k = str(it.get('marker')), it.get('kind')
    if k in ('source_media', 'screenshot', 'map', 'wikimedia'):
        f = os.path.join(media, f'ins_{m}.' + ('mp4' if k == 'map' else 'jpg'))
        open(f, 'wb').write(b'x')
        db.x("INSERT INTO k_inserts (episode_id, marker, kind, spec, path, status) VALUES (%s, %s, %s, %s, %s, 'ok')", (sid, m, k, Jsonb(it), f))
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, script, created_at) VALUES (%s, 'ctest', 'sources', 'used', %s, '2026-12-08 12:30+00')",
     (sid, Jsonb(script)))
photos = [str(i['marker']) for i in script['inserts'] if i.get('kind') == 'source_media']
pub = {'youtube': {'title': 'США могут остановить помощь Украине через 4 дня'}, 'cover': {'lines': ['Помощь Украине под угрозой', 'Взрыв в Сарове'], 'photos': photos[:2], 'quote': '',
                 'variants': [
                     {'template': 'quote', 'marker': '26', 'lines': ['Привлечь ещё пятьдесят тысяч', 'Зеленский о КНДР'], 'photos': []},
                     {'template': 'number', 'marker': '19', 'lines': ['200', 'ударов по энергетике'], 'photos': []},   # цифра не как во вставке
                     {'template': 'map', 'marker': '13', 'lines': ['Новая атака на Винницу'], 'photos': []},
                     {'template': 'post', 'marker': '99', 'lines': ['Даже Z-каналы', 'что-то'], 'photos': []},           # постов в выпуске нет
                 ]}}
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, meta, created_at) VALUES (%s, 'ctest', 'rec', 'preview_ready', %s, '2026-12-08 13:32+00')",
     (eid, Jsonb({'script_id': sid, 'final_url': 'https://x/final.mp4', 'pub': pub})))
# прошлые обложки: 7.12 и 5.12 — прежний шаблон «два фото», красный, Саров и ракеты
for i, (day, ln) in enumerate([('2026-12-07 14:32+00', 'Взрыв в Сарове'), ('2026-12-05 15:24+00', '25 ракет за ночь')]):
    db.x("INSERT INTO k_episodes (id, direction_id, mode, status, meta, created_at) VALUES (%s, 'ctest', 'rec', 'published', %s, %s)",
         (P + 'old%d' % i, Jsonb({'script_id': P + 'olds%d' % i, 'cover': {'at': day, 'lines': [ln, 'x'], 'photos': []}}), day))

calls = []


def fake_worker(body):
    calls.append(body)
    if body['template'] == 'face':
        return 409, {'error': 'no_face', 'message': 'нет записи с лицом ведущего'}
    used = (body.get('photos') or [])[:2] + [s[0] for s in (body.get('slots') or []) if s]
    return 200, {'path': '/x/out/' + ('cover_%s.jpg' % body['preview'] if body.get('preview') else 'cover.jpg'), 'template': body['template'],
                 'faces': [0.0, .05][:len(used)], 'used': used, 'hashes': ['%016x' % (len(calls) * 7919)], 'bytes': 1000, 'small': 'AAAA' if body.get('small') else None}


cover._post_worker = fake_worker
HAS = {'cover_templates', 'cover_mix'}
cover.worker_templates = lambda name='cover_templates': name in HAS   # сервер монтажа «новый»
r = cover._ep(eid)
d = cover._dir(r, 'main')

# 1. вставки по видам
ins = cover.inserts(r)
check(len(ins['number']) == 5 and len(ins['quote']) == 4 and len(ins['map']) == 3, 'вставки: цифр %d, цитат %d, карт %d' % (len(ins['number']), len(ins['quote']), len(ins['map'])))
check(ins['quote'][0]['source'] == 'Медуза' and ins['number'][0]['story'], 'у вставки — источник и сюжет: %s / %s' % (ins['quote'][0]['source'], ins['number'][0]['story']))

# 2. проверка вариантов Claude
cands = cover.candidates(r)
check_v = cover._checker(ins, cands, True)
q = check_v({'template': 'quote', 'marker': '26', 'lines': ['Привлечь ещё пятьдесят тысяч', 'Зеленский о КНДР']})
check(q and q['lines'][0] == 'Привлечь ещё пятьдесят тысяч' and 'Зеленский о КНДР' in q['lines'][1], 'цитата дословно → берём: %s' % (q and q['lines']))
check(check_v({'template': 'quote', 'marker': '26', 'lines': ['Привлекут сто тысяч', 'Зеленский']}) is None, 'цитата не дословно → не берём')
q2 = check_v({'template': 'quote', 'marker': '7', 'lines': ['Разве не иронично', 'Байден о деньгах']})
check(q2 and q2['lines'][1].startswith('Дональд Трамп'), 'подпись без фамилии сказавшего → берём из вставки: %s' % (q2 and q2['lines'][1]))
n = check_v({'template': 'number', 'marker': '19', 'lines': ['200', 'ударов по энергетике']})
check(n and n['lines'][0] == '≈150', 'цифра не как во вставке → цифра из вставки: %s' % (n and n['lines']))
check(check_v({'template': 'number', 'marker': '7', 'lines': ['1', 'x']}) is None, 'маркер не цифры → не берём')
check(check_v({'template': 'face', 'lines': ['a']}) and cover._checker(ins, cands, False)({'template': 'face', 'lines': ['a']}) is None,
      '«лицо ведущего» — только если ведущий в кадре')
check(check_v({'template': 'three', 'lines': ['Винница', 'КНДР']}) is None, '«три сюжета» без трёх слов → не берём')
check(cover.verbatim('ничего. Ноль', 'Что получила Украина? Ничего. Ноль.') and cover.exact_part('ударных дронов', 'дефицит Ударных  дронов!') == 'Ударных  дронов',
      'дословность и точный кусок поста')
check(cover.same_topic('Взрыв в Сарове', 'Пять погибших в Сарове') and not cover.same_topic('Помощь Украине под угрозой', 'Удары по Украине'),
      'одна тема / разные темы')

# 3. история и порядок
hist = cover.history(r)
check([h['template'] for h in hist] == ['two_photos', 'two_photos'] and hist[0]['color'] == 'red' and hist[0]['topic'] == 'Взрыв в Сарове',
      'история: 2 прошлые обложки, «два фото», красные')
ch = cover.choose(r, d)
od = [c['template'] for c in ch['order']]
check(od and od[0] != 'two_photos' and 'post' not in od, 'порядок: %s — первым не «два фото», поста нет' % od)
check(ch['order'][-1]['level'] >= 2 or 'two_photos' == ch['order'][-1]['template'], '«два фото» (как у 2 прошлых) — в конце')
check(cover.choose(r, d)['order'][0]['template'] == ch['order'][0]['template'], 'выбор у выпуска один и тот же при пересборке')
tired = cover.order(r, [dict(c) for c in ch['order']], hist, ['Новая атака на Винницу'])
check(tired[-1]['template'] == 'map' and tired[-1]['level'] == 4, '«усталая» тема (Винница) — в самый конец')
check(all(cover.pick_color(r, t, hist) != 'red' for t in ('two_photos', 'map', 'post')), 'цвет не как у прошлой обложки (красный)')

# 4. обложка: «лицо» без записи → следующий шаблон; сохраняются шаблон, цвет, номер в ротации
calls.clear()
cv = cover.render(eid, 'main', 'test')
m = cover._ep(eid)['meta']['cover']
first = [c['template'] for c in calls]
check(m['template'] == calls[-1]['template'] and m['template'] != 'two_photos' and m['color'] != 'red',
      'обложка: %s, %s (пробовали: %s)' % (m['template'], m['color'], first))
fi = od.index('face')
calls.clear()
cover.render(eid, 'main', 'test', None, False, fi)
mf = cover._ep(eid)['meta']['cover']
check(calls[0]['template'] == 'face' and mf['template'] != 'face' and mf['step'] == (fi + 1) % len(od) and 'Лицо ведущего' in mf['skipped'][0],
      '«лицо» без записи (409) → следующий шаблон %s; пропуск записан: %s' % (mf['template'], mf['skipped']))
cover.render(eid, 'main', 'test', None, False, 0)
check(calls[-1]['color'].startswith('#') and calls[-1]['date_short'] == '8.12' and calls[-1]['label'] == 'Без сказок', 'серверу — цвет, дата, плашка')
st = m['step']
cover.render(eid, 'main', 'test', None, False, st + 1)
m2 = cover._ep(eid)['meta']['cover']
check(m2['template'] != m['template'] and m2['step'] != st, '«Другой шаблон»: %s → %s' % (m['template'], m2['template']))
cover.render(eid, 'main', 'test')
check(cover._ep(eid)['meta']['cover']['template'] == m2['template'], '«Пересобрать» — тот же шаблон')

# обложка до ротации («два фото», без шаблона в meta): правка строк / «Пересобрать» — остаётся «два фото»
db.x("UPDATE k_episodes SET meta = jsonb_set(meta, '{cover}', %s::jsonb) WHERE id = %s",
     (json.dumps({'at': '2026-12-08T15:00:00+00:00', 'lines': ['Старая', 'обложка'], 'photos': []}), eid))
cover.render(eid, 'main', 'test')
check(cover._ep(eid)['meta']['cover']['template'] == 'two_photos', 'обложка до ротации: «Пересобрать» — те же «два фото»')
cover.render(eid, 'main', 'test', None, False, st + 1)

# сервер монтажа «упал» на всех шаблонах — выпуск всё равно с обложкой: прежняя «два фото», причина записана
class Resp500:
    status_code = 200

    def json(self):
        return {'path': '/x/out/cover.jpg', 'used': [], 'bytes': 10}


def broken(body):
    return 500, {}


_pw, _post = cover._post_worker, cover.httpx.post
cover._post_worker = broken
cover.httpx.post = lambda url, json=None, headers=None, timeout=None: Resp500()
cover.render(eid, 'main', 'test')
mb = cover._ep(eid)['meta']['cover']
check(mb['template'] == 'two_photos' and mb.get('rot_error'), 'шаблоны не вышли → прежняя обложка, причина: %s' % mb.get('rot_error'))
cover._post_worker, cover.httpx.post = _pw, _post
cover.render(eid, 'main', 'test', None, False, st + 1)

# 5. варианты для теста — 2 других шаблона отдельными картинками
m2 = cover._ep(eid)['meta']['cover']
alts = cover.alternatives(eid, 'main', 'test')
check(len(alts) == 2 and all(a['template'] != m2['template'] for a in alts) and alts[0]['file'] == 'cover_alt1.jpg',
      'варианты для теста: %s' % [a['template'] for a in alts])
v = cover.view(cover._ep(eid), 'main')
check(v['rotation'] and v['template'] == m2['template'] and v['labels'] and len(v['alts']) == 2, 'страница выпуска: шаблон, подписи полей, варианты')

# 6. правка строк человеком — в этом же шаблоне
tpl = v['template']
pubtexts.save(eid, {'cover': {'template': tpl, 'lines': ['Моя строка', 'Вторая моя'] if tpl != 'three' else ['Раз', 'Два', 'Три']}}, 'test')
m3 = cover._ep(eid)['meta']
check(m3['cover']['template'] == tpl and m3['cover']['lines'][0] in ('Моя строка', 'Раз'), 'правка строк: шаблон тот же, строки человека')
check(m3['pub']['cover'].get('variants') and m3['pub']['cover']['edits'].get(tpl), 'варианты Claude и правки сохранены')

# 7. превью для MCP
pv = cover.preview(eid)
check(pv['info']['order'] and pv['info']['history'], 'превью без шаблона — что есть для обложки')
pv = cover.preview(eid, 'number', ['−24%', 'Бензин в России'], '19')
check(pv['small'] == 'AAAA' and calls[-1]['number'] == '≈150' and calls[-1]['preview'] == 'pv_number', 'превью «цифры» со своим вариантом')

# 8. без переключателя — прежняя обложка и прежняя просьба к Claude
db.x("UPDATE studio_directions SET fx_cover_rotation = 'FALSE' WHERE id = 'ctest'")
calls.clear()


class Resp:
    status_code = 200

    def json(self):
        return {'path': '/x/out/cover.jpg', 'used': [], 'bytes': 10}


cover.httpx.post = lambda url, json=None, headers=None, timeout=None: (calls.append(json), Resp())[1]
cover.render(eid, 'main', 'test')
check(calls and 'template' not in calls[-1] and set(calls[-1]) >= {'photos', 'lines', 'quote', 'label', 'date', 'brand'},
      'выключено: серверу — прежний вызов без шаблона')
head = subprocess.run(['git', '-C', ROOT, 'show', 'HEAD:studio/app/pubtexts.py'], capture_output=True, text=True).stdout
spec = importlib.util.spec_from_loader('app.pubtexts_head', loader=None)
old = importlib.util.module_from_spec(spec)
old.__package__ = 'app'
exec(compile(head, 'pubtexts_head.py', 'exec'), old.__dict__)
rr, meta, scr, dd = pubtexts._ctx(eid, 'main')
check(pubtexts._prompt(rr, meta, scr, dd, []) == old._prompt(rr, meta, scr, dd, []), 'выключено: просьба к Claude — слово в слово как раньше')
db.x("UPDATE studio_directions SET fx_cover_rotation = 'TRUE' WHERE id = 'ctest'")
rr, meta, scr, dd = pubtexts._ctx(eid, 'main')
sysp, user = pubtexts._prompt(rr, meta, scr, dd, [])
check('cover.variants' in sysp and '"variants"' in sysp and 'ЦИФРЫ' in user and 'ЦИТАТЫ' in user and 'КАРТЫ' in user and 'ПОСТЫ' not in user,
      'включено: просьба 3 вариантов, списки цифр, цитат, карт (постов нет — нет и списка)')
check('Недавние обложки' in sysp and '«Взрыв в Сарове»' in sysp, 'включено: Claude знает 2 прошлые обложки')
norm = pubtexts._norm({'cover': {'lines': ['a'], 'variants': [{'template': 'map', 'marker': '13', 'lines': ['x']}, {'x': 1}],
                                 'edits': {'map': ['y']}}}, [])
check(norm['cover']['variants'] == [{'template': 'map', 'marker': '13', 'lines': ['x'], 'photos': []}] and norm['cover']['edits'] == {'map': ['y']},
      'тексты: варианты и правки обложки не теряются')

# 9. 18.12 «Обложка v2» (задача 57): только шаблоны с фото, без «не как вчера», «два фото» первым (хотя 2 прошлые — тоже «два фото»),
# цвет один, серверу — v2; просьба к Claude — новые правила (темы №1–2, до 20 знаков, без «не повторяй недавние», без цитат)
db.x("UPDATE studio_directions SET fx_cover_v2 = 'TRUE' WHERE id = 'ctest'")
r2 = cover._ep(eid)
d2 = cover._dir(r2, 'main')
ch2 = cover.choose(r2, d2)
od2 = [c['template'] for c in ch2['order']]
check(od2 and od2[0] == 'two_photos' and set(od2) <= set(cover.V2_TEMPLATES), 'v2: порядок %s — «два фото» первым, только шаблоны с фото' % od2)
check(all(c.get('level', 0) == 0 for c in ch2['order']), 'v2: без «не как вчера» — прошлые «два фото» не отодвигают')
check(cover.pick_color(r2, 'two_photos', ch2['hist'], True) == 'red' and cover.pick_color(r2, 'main', ch2['hist'], True) == 'yellow', 'v2: цвет один')
check(cover.choose(r2, d2)['order'][0]['template'] == 'two_photos', 'v2: выбор тот же при пересборке')
db.x("UPDATE k_episodes SET meta = meta - 'cover' WHERE id = %s", (eid,))   # как новый выпуск: обложки ещё не было
calls.clear()
cover.render(eid, 'main', 'test')
mv = cover._ep(eid)['meta']['cover']
check(mv['template'] == 'two_photos' and mv['color'] == 'red' and calls and calls[-1].get('v2') is True and len(calls) == 1,
      'v2: обложка «два фото», красная, серверу — v2: %s, %s' % (mv['template'], mv['color']))
rr, meta, scr, dd = pubtexts._ctx(eid, 'main')
sysp2, user2 = pubtexts._prompt(rr, meta, scr, dd, [])
check('НЕ ДЛИННЕЕ 20 знаков' in sysp2 and '«Это абсурд»' in sysp2 and '"two_photos"' in sysp2 and 'Недавние обложки' not in sysp2,
      'v2: просьба к Claude — правила обложки v2, без «не повторяй недавние»')
check('ЦИФРЫ' in user2 and 'ЦИТАТЫ' not in user2 and 'КАРТЫ' not in user2, 'v2: из списков — только цифры')

# 10. 29.12 «Обложки по очереди» (задача 97): шесть видов с фото по кругу, каждый — раз за круг, не как у двух прошлых; цвет — тоже
db.x("UPDATE studio_directions SET fx_cover_mix = 'TRUE' WHERE id = 'ctest'")
d3 = cover._dir(cover._ep(eid), 'main')
ch3 = cover.choose(cover._ep(eid), d3)
od3 = [c['template'] for c in ch3['order']]
check(ch3['mix'] and {'wide', 'circle', 'half', 'main', 'two_photos'} <= set(od3) <= set(cover.MIX_TEMPLATES) and od3[-1] == 'two_photos',
      'по очереди: %s — «два фото» (были вчера) последними' % od3)
two = next(c for c in ch3['order'] if c['template'] == 'two_photos')
check(all(c['lines'][:2] == two['lines'][:2] and all(c['slots']) for c in ch3['order'] if c['template'] in ('wide', 'half', 'circle')),
      'по очереди: строки те же, что у «двух фото», снимки нашлись')
check([c['template'] for c in cover.choose(cover._ep(eid), d3)['order']] == od3, 'по очереди: при пересборке порядок тот же')
HAS.discard('cover_mix')
check(cover.choose(cover._ep(eid), d3)['order'][0]['template'] == 'two_photos', 'сервер монтажа старый — обложка как была (v2), новых видов не просим')
HAS.add('cover_mix')
no_ring = {'on': True}


def worker_ring(body):   # лица для круга нет — 409, Студия берёт следующий вид
    if body['template'] == 'circle' and no_ring['on']:
        calls.append(body)
        return 409, {'error': 'no_face', 'message': 'нет фото с лицом для круга'}
    return fake_worker(body)


cover._post_worker = worker_ring
db.x("UPDATE k_episodes SET meta = meta - 'cover' WHERE id = %s", (eid,))
calls.clear()
cover.render(eid, 'main', 'test', None, False, od3.index('circle'))
mx = cover._ep(eid)['meta']['cover']
check(calls[0]['template'] == 'circle' and len(calls[0]['slots']) == 2 and mx['template'] != 'circle' and mx['skipped'], 'нет лица для круга → %s' % mx['template'])
no_ring['on'] = False
db.x("UPDATE k_episodes SET meta = meta - 'cover' WHERE id = %s", (eid,))
calls.clear()
cover.render(eid, 'main', 'test')
mx = cover._ep(eid)['meta']['cover']
check(mx['template'] == od3[0] and calls[-1]['v2'] is True and calls[-1]['lines'] == two['lines'][:2] or mx['template'] == 'number', 'обложка: %s, %s' % (mx['template'], mx['color']))
pubtexts.save(eid, {'cover': {'template': mx['template'], 'lines': ['197 дронов за ночь', 'Бронь за 1%']}}, 'test')
if mx['template'] != 'number':
    cover.render(eid, 'main', 'test', None, False, mx['step'] + 1)
    my = cover._ep(eid)['meta']['cover']
    check(my['template'] != mx['template'] and (my['template'] == 'number' or my['lines'][0] == '197 дронов за ночь'), '«Другой шаблон» помнит правку строк: %s %s' % (my['template'], my['lines']))
check(cover._ep(eid)['meta']['cover'].get('faces') is not None, 'лица на обложке записаны вместе с ней')
v3 = cover.view(cover._ep(eid), 'main')
check(v3['template_name'] and v3['labels'] and v3['uses_photos'], 'страница выпуска: вид назван по-русски')
# месяц вперёд: 60 выпусков подряд
H, days, cols = [], [], []
for i in range(60):
    rr0 = {'id': 'mix-%d' % i}
    cand = [{'template': t, 'topic': 'тема %d' % i, 'w': 1.0} for t in cover.MIX_TEMPLATES if t != 'number' or i % 3 == 0]
    c = cover.mix_order(rr0, cand, H, [])[0]
    col = cover.pick_color(rr0, c['template'], H, True, True)
    days.append(c['template'])
    cols.append(col)
    H.insert(0, {'template': c['template'], 'color': col, 'topic': 'x', 'hashes': []})
    H = H[:12]
check(all(days[i] not in days[max(0, i - 2):i] for i in range(1, 60)), 'два месяца: вид никогда не как у двух прошлых')
check(all(cols[i] not in cols[max(0, i - 2):i] for i in range(1, 60)), 'два месяца: цвет никогда не как у двух прошлых')
n5 = [days.count(t) for t in cover.MIX_TEMPLATES if t != 'number']
check(max(n5) - min(n5) <= 3 and min(n5) >= 8, 'два месяца: виды поровну: %s, цифра %d' % (n5, days.count('number')))
wd = {t: max(sum(1 for i in range(60) if days[i] == t and i % 6 == w) for w in range(6)) / days.count(t) for t in cover.MIX_TEMPLATES if t != 'number'}
check(max(wd.values()) <= .5, 'вид не прилипает к дню недели: самый частый день — не больше половины: %s' % {t: round(x, 2) for t, x in wd.items()})
check([cover.face_kind(x) for x in ({'faces': [0, .02]}, {'faces': [0.001]}, {'faces': []}, {}, {'template': 'face'})]
      == ['с лицом', 'без лица', 'без лица', None, 'лицо ведущего'], 'метка обложки: с лицом, без лица, раньше не считали')
tr = cover.mix_order({'id': 'z'}, [{'template': 'wide', 'topic': 'Винница', 'w': 1}, {'template': 'half', 'topic': 'Бензин в России', 'w': 1}], [], ['Винница'])
check(tr[-1]['template'] == 'wide' and tr[-1]['level'] == 4, '«усталая» тема — в самый конец')
db.x("UPDATE studio_directions SET fx_cover_mix = 'FALSE' WHERE id = 'ctest'")
check(cover.choose(cover._ep(eid), cover._dir(cover._ep(eid), 'main'))['order'][0]['template'] == 'two_photos', 'выключено — снова v2: «два фото»')
cover._post_worker = fake_worker

db.x("UPDATE studio_directions SET fx_cover_v2 = 'FALSE' WHERE id = 'ctest'")
check(cover.choose(cover._ep(eid), cover._dir(cover._ep(eid), 'main'))['order'][0].get('level') is not None, 'v2 выключено — снова ротация 08.12')

db.x("DELETE FROM k_episodes WHERE id LIKE %s", (P + '%',))
db.x("DELETE FROM k_inserts WHERE episode_id LIKE %s", (P + '%',))
db.x("DELETE FROM studio_directions WHERE id = 'ctest'")
db.pool.close()
print('\nИТОГ:', 'всё ок' if not fails else f'ошибок: {fails}')
sys.exit(1 if fails else 0)
