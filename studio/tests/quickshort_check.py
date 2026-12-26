"""«news 3»: короткий без длинного (26.12, задача 89; studio/app/quickshort.py) — на Postgres; Claude и сервер монтажа подставные, материалы 8.12,
сценарий и ответ «короткого» 18.12 — настоящие.
- весь путь: новости → основа (без рубрик, модель подешевле) → короткий → вставки только нужные → проверка фото → ремонт; порядок и статусы;
- в коротком и в промпте нет отсылки к длинному выпуску дня; уже снятое в коротких не повторяется;
- настоящие запросы КН2 (n8n и Студия) и КН1 на той же базе: КН2 берёт короткий с его основой, КН1 основу за длинный не считает;
- основу не видно в списках и счётчиках, цена основы — у короткого, окно материалов следующего длинного не сдвигается;
- двойной запуск, «уже есть», «собрать другой», сбой Claude, перезапуск Студии, слова в боте, кнопка (API), уборка папки.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/quickshort_check.py"""
import copy
import datetime as dt
import gzip
import json
import os
import pathlib
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = pathlib.Path(HERE).parents[1]
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from psycopg.types.json import Jsonb  # noqa: E402
from app import claude, content, costs, factory, insfix, quickshort as Q, scriptwork, services, shorts, tidy  # noqa: E402

fails, ws = 0, config.WORKSPACE


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)[:1200]) if extra and not cond else ''))
    fails += 0 if cond else 1


# ---------- те же файлы, что у процесса КН1 ----------
kn1 = json.loads(next((ROOT / 'n8n' / 'живые').glob('*Y0CwZKivyJHb7Q3m.json')).read_text('utf-8'))
live = {n['name']: n['parameters'] for n in kn1['nodes']}
for short, name in (('Промпт', 'Промпт коротких'), ('Разбор', 'Разбор коротких')):
    f = (ROOT / 'n8n' / f'КН1_{short}.js').read_text('utf-8')
    check(Q.node(short) == f, f'app/kn1/КН1_{short}.js = n8n/КН1_{short}.js')
    check(live[name]['jsCode'].strip() == f.strip(), f'n8n/КН1_{short}.js = живой узел «{name}»')

# ---------- база: материалы 8.12, паспорта, направления ----------
FX = json.load(gzip.open(ROOT / 'n8n' / 'tests' / 'memory_0812.json.gz'))
LONG = json.load(gzip.open(ROOT / 'n8n' / 'tests' / 'kn1_long_1812.json.gz'))['script']
SHORT = json.loads((ROOT / 'n8n' / 'tests' / 'kn1_answer_1812.json').read_text('utf-8'))
SHORT['outro'] = 'Личный пример министра — или красивый уход? Полный разбор — в длинном выпуске.'      # модель забылась: в сценарий это попасть не должно
now = dt.datetime.now(dt.timezone.utc)
shift = now - dt.datetime.fromisoformat(FX['now'].replace('Z', '+00:00'))
db.x((ROOT / 'worker' / 'schema.sql').read_text('utf-8'))
db.init()
content.ensure_columns()
shorts.ensure()
for t in ('k_items', 'k_episodes', 'k_inserts', 'studio_outbox', 'studio_costs'):
    db.x('DELETE FROM ' + t)
db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES (%s, 'news', 'Без сказок — новости') ON CONFLICT DO NOTHING", (ws,))
db.x("UPDATE studio_directions SET enabled = 'TRUE', mode = 'sources', sources_on = 'TRUE', inserts = 'screenshot,source_media,card,quote,number,map,wikimedia,stock', delivery = 'opinion', fx_factory_py = 'FALSE', "
     "fx_script_py = 'FALSE', fx_memory = 'TRUE', fx_echelon = 'TRUE', fx_smart_sources = 'TRUE', fx_own_opinion = 'TRUE', fx_smart_inserts = 'TRUE', fx_live_media = 'TRUE', fx_cold_open = 'TRUE', "
     "fx_day_thought = 'TRUE' WHERE workspace_id = %s AND id = 'news'", (ws,))
VD = db.q1("SELECT id FROM studio_directions WHERE workspace_id = %s AND format = 'vertical' ORDER BY sort, id LIMIT 1", (ws,))['id']
STYLE = 'Главное за день за 2:50. Концовка: полный разбор — в длинном выпуске.'
db.x("UPDATE studio_directions SET enabled = 'TRUE', style_prompt = %s, fx_v_inserts = 'TRUE', fx_v_script = 'TRUE' WHERE workspace_id = %s AND id = %s", (STYLE, ws, VD))
sid = {}
for i in FX['items']:
    k = (i['source_name'], i.get('source_role') or '')
    if k not in sid:
        sid[k] = db.q1("INSERT INTO studio_sources (workspace_id, direction_id, type, url, name, role, enabled) VALUES (%s, 'news', %s, %s, %s, %s, TRUE) RETURNING id",
                       (ws, i['source_type'], 'https://t.example/' + str(len(sid)), i['source_name'], k[1] or None))['id']
    at = dt.datetime.fromisoformat(i['published_at'].replace('Z', '+00:00')) + shift
    db.x('INSERT INTO k_items (id, direction_id, source_id, source_name, source_type, url, title, summary, published_at, collected_at, weight, content, content_kind) '
         "VALUES (%s, 'news', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
         (int(i['id']), sid[k], i['source_name'], i['source_type'], i['url'], i['title'], i['summary'], at, at, i['weight'], i['content'], i['content_kind']))
for p in FX['passports']:
    d = copy.deepcopy(p)
    at = dt.datetime.fromisoformat(d['script_at'].replace('Z', '+00:00')) + shift
    d['script_at'], d['date'] = at.isoformat(), at.date().isoformat()
    db.x("INSERT INTO studio_passports (script_id, workspace_id, direction_id, episode_id, status, aired_at, script_at, data) VALUES (%s, %s, 'news', %s, 'aired', %s, %s, %s) ON CONFLICT DO NOTHING",
         (d['script'], ws, d['episode'], at, at, Jsonb(d)))
# вчерашний короткий снят, позавчерашний сценарий так и ждёт записи
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, script, created_at) VALUES ('short-y', %s, 'sources', 'used', %s, now() - interval '26 hours'), ('short-old', %s, 'sources', 'script_ready', '{}', now() - interval '30 hours')",
     (VD, Jsonb({'v': {'stories': [{'n': 1, 'heading': 'Мост: 40 вагонов стоят'}, {'n': 2, 'heading': 'Отсрочки: новые правила'}]}}), VD))
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, meta, created_at) VALUES ('rec-y', %s, 'vrec', 'published', '{\"script_id\": \"short-y\"}', now() - interval '25 hours')", (VD,))
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, script, created_at) VALUES ('news-long-y', 'news', 'sources', 'used', '{}', now() - interval '30 hours')")
since = scriptwork.sql('Материалы за сутки', 'news')[0]['win_since']

# ---------- подставные Claude, сайты и сервер монтажа ----------
asked, made, seen = [], [], []
SEL = [m['id'] for m in scriptwork.sql('Материалы за сутки', 'news') if m['source_role'] not in ('propaganda', 'signal')]
FAIL = {'at': ''}


def say(obj):
    return {'id': 'm', 'model': 'claude-sonnet-5-6', 'stop_reason': 'end_turn', 'usage': {'input_tokens': 10, 'output_tokens': 5},
            'content': [{'type': 'thinking', 'thinking': '…'}, {'type': 'text', 'text': obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False)}]}


def call(body, purpose, eid, timeout=0, tries=1):
    asked.append({'p': purpose, 'eid': eid, 'body': body})
    if FAIL['at'] == purpose:
        raise claude.ClaudeError('Claude: перегружен')
    if purpose == 'script-select':
        return say({'stories': [{'title': 'Сюжет %d' % (i + 1), 'why': 'важно', 'ids': [int(x) for x in SEL[i * 3:i * 3 + 3]]} for i in range(9)]})
    if purpose == 'script-write':
        s = {k: copy.deepcopy(LONG.get(k)) for k in ('title', 'yt_title', 'yt_description', 'tags', 'segments', 'inserts', 'claims', 'shorts', 'chapters') if LONG.get(k) is not None}
        s['segments'] = s['segments'][:7]
        return say(s)
    if purpose == 'short-write':
        return say(SHORT)
    if purpose == 'short-look':
        return say({'bad': [{'marker': 'вставка ' + PHOTO[0], 'why': 'на фото другой человек'}, {'marker': '999', 'why': 'нет такой'}]})
    raise AssertionError(purpose)


def load(urls):
    return [{'data': '<html><body><p>%s</p></body></html>' % ('Подробности события номер %d. ' % i * 6)} for i, _ in enumerate(urls)]


PHOTO = []


def make(eid, only, ws_, force=False):
    """Фабрика: настоящий разбор меток (factory.rows через factory.run), файлы — подставные."""
    def worker(path, body, timeout):
        made.append((path, body))
        if body.get('name') == 'ins_' + FAIL.get('ins', 'нет'):
            raise factory.FactoryError('сайт не открылся')
        return {'path': '/media/%s/inserts/%s.jpg' % (body['episode_id'], body['name'])}
    r = factory.run(eid, only, ws_, worker, force=force)
    PHOTO[:] = [x['marker'] for x in db.q("SELECT marker FROM k_inserts WHERE episode_id = %s AND NOT (kind = ANY(%s)) AND status = 'ok' ORDER BY length(marker), marker", (eid, list(Q.NO_PHOTO)))]
    return r


def frames(path, body, timeout=0):
    seen.append((path, body))
    return {'frames': [{'marker': i['marker'], 'video': False, 't': None, 'b64': 'AAAA'} for i in body['items']], 'missing': []}


insfix._worker = lambda path, body, timeout=150: seen.append((path, body)) or {'path': '/media/%s/inserts/%s.png' % (body['episode_id'], body['name'])}
kw = {'call': call, 'load': load, 'make': make, 'worker': frames}

# ---------- весь путь ----------
r = Q.start('alex', wait=True, **kw)
st = r['state']
check(r['ok'] and not st['error'] and not st['run'] and set(st['secs']) == {k for k, _ in Q.STEPS}, 'собрался, все 5 шагов пройдены', st)
base = db.q1('SELECT * FROM k_episodes WHERE id = %s', (st['base'],))
sh = db.q1('SELECT * FROM k_episodes WHERE id = %s', (st['short'],))
check(base['mode'] == 'base' and base['direction_id'] == 'news' and base['status'] == 'used' and re.fullmatch(r'base-\d{8}-\d{4}-[0-9a-f]{4}', base['id']), 'основа: скрытая строка, вставки готовы', dict(base, script=''))
check(sh['mode'] == 'sources' and sh['direction_id'] == VD and sh['status'] == 'script_ready' and sh['meta']['quick'] and sh['meta']['short_of'] == base['id'] and sh['script']['v']['from'] == base['id']
      and sh['script']['format'] == 'vertical' and len(sh['script']['segments']) == 7, 'короткий: сценарий готов, ссылается на основу', dict(sh, script=list(sh['script'])))
check(db.q1("SELECT status FROM k_episodes WHERE id = 'short-old'")['status'] == 'superseded' and db.q1("SELECT status FROM k_episodes WHERE id = 'short-y'")['status'] == 'used', 'старый неснятый — «Заменён новым», снятый не тронут')

ps = [a['p'] for a in asked]
check(ps == ['script-select', 'script-write', 'short-write', 'short-look'] and all(a['eid'] == base['id'] and a['body']['model'] == 'claude-sonnet-5-6' for a in asked), 'четыре обращения к Claude, все — модель подешевле', ps)
sel = asked[0]['body']['messages'][-1]['content']
check('УЖЕ БЫЛО В КОРОТКИХ' in sel and 'Мост: 40 вагонов стоят' in sel and sel.rstrip().endswith('Отсрочки: новые правила'), 'к отбору — что уже снято в коротких', sel[-300:])
check('ВТОРОЙ ЭШЕЛОН' not in sel and 'выбери 9 главных' in sel, 'отбор: 6 сюжетов и 3 про запас, без рубрик', re.findall(r'выбери \d+ главных', sel))
w = asked[1]['body']
check(w['max_tokens'] == 32000 and 'МЫСЛЬ ДНЯ' not in w['system'] and 'ВСТУПЛЕНИЕ (холодное' not in w['system'] and '- stock:' not in w['system'] and 'Объём текста (без тезисов мнения): 910 слов' in w['system'], 'основа: 910 слов, без холодного открытия, мысли дня и стока',
      [w['max_tokens'], re.findall(r'Объём[^.]{0,80}', w['system'])])
ss = asked[2]['body']['system']
when = Q.next_long()
check('полный разбор' not in ss.lower() and f'большой выпуск — {when}' in ss and 'ДЛИННОГО ВЫПУСКА СЕГОДНЯ НЕТ' in ss, 'промпт короткого: длинного сегодня нет', [m for m in re.findall(r'.{30}разбор.{40}', ss)])
txt = json.dumps(sh['script'], ensure_ascii=False)
check('длинном выпуске' not in txt and f'Большой выпуск — {when}' in txt and sh['script']['segments'][-1]['text'].endswith(f'Большой выпуск — {when}.') and f'Большой выпуск — {when}.' in sh['script']['pub']['youtube']['description']
      and f'Большой выпуск — {when}.' in sh['script']['pub']['pin'], 'в тексте, описании и закрепе — «большой выпуск — …»', re.findall(r'.{40}выпуск.{30}', txt)[:6])

used = {i['marker'] for i in map(lambda x: dict(x, marker=str(x['marker'])), sh['script']['inserts'])}
rows = db.q('SELECT marker, kind, status, path, note, spec FROM k_inserts WHERE episode_id = %s', (base['id'],))
check(rows and {x['marker'] for x in rows} == used and len(rows) < len(base['script']['inserts']) and st['inserts']['n'] == len(rows), 'вставки — только те, что взял короткий (%d из %d)' % (len(rows), len(base['script']['inserts'])), [used, st['inserts']])
fr = [b for p, b in seen if p == '/insert_frames']
check(len(fr) == 1 and {i['marker'] for i in fr[0]['items']} == set(PHOTO) and PHOTO and not set(PHOTO) & {x['marker'] for x in rows if x['kind'] in Q.NO_PHOTO}, 'на проверку — только фото и скрины', [fr and fr[0]['items'], PHOTO])
bad = next(x for x in rows if x['marker'] == PHOTO[0])
check(st['inserts']['bad'] == [{'marker': PHOTO[0], 'why': 'на фото другой человек'}] and bad['status'] == 'ok' and bad['spec']['fix']['ok'] and st['inserts']['fixed'] == [PHOTO[0]] and bad['path'].endswith('_fix.png'),
      'чужое лицо — вместо фото скрин статьи', [st['inserts'], bad])
out = db.q("SELECT text FROM studio_outbox ORDER BY id")
check(len([o for o in out if o['text'].startswith('📱 КОРОТКИЙ')]) == 1 and '<' not in out[0]['text'] and 'prompter/view?s=' + sh['id'] in out[0]['text'] and '📋 Тексты для площадок — Студия' in out[0]['text'], 'в бот — сценарий простым текстом со ссылкой на суфлёр', out)

# ---------- КН2, КН1 и следующий длинный: настоящие запросы на этой базе ----------
kn2 = json.loads(next((ROOT / 'n8n' / 'живые').glob('*74cAgRYoBgtdcdnj.json')).read_text('utf-8'))
q = next(n for n in kn2['nodes'] if n['name'] == 'Сценарий коротких без вставок')['parameters']['query']
got = db.q(q.replace('%', '%%'), ())
check(len(got) == 1 and got[0]['id'] == sh['id'] and got[0]['long_id'] == base['id'], 'КН2 берёт короткий с его основой сразу', [dict(g, script='', preset='') for g in got])
db.x("UPDATE k_episodes SET status = 'writing' WHERE id = %s", (base['id'],))
check(not db.q(q.replace('%', '%%'), ()), 'вставки ещё готовятся — КН2 ждёт')
db.x("UPDATE k_episodes SET status = 'used' WHERE id = %s", (base['id'],))
db.x("UPDATE studio_directions SET fx_factory_py = 'TRUE' WHERE workspace_id = %s AND id = %s", (ws, VD))
got = db.q(factory.SHORT_SQL, (ws,))
check(len(got) == 1 and got[0]['id'] == sh['id'], 'и двойник КН2 в Студии — тоже', len(got))
db.x("UPDATE studio_directions SET fx_factory_py = 'FALSE' WHERE workspace_id = %s AND id = %s", (ws, VD))
q1 = next(n for n in kn1['nodes'] if n['name'] == 'Сценарий длинных за сегодня')['parameters']['query']
check(not db.q(q1.replace('%', '%%'), ()), 'КН1 основу за длинный выпуск не принимает')
check(scriptwork.sql('Материалы за сутки', 'news')[0]['win_since'] == since, 'окно новостей следующего длинного не сдвинулось')

# ---------- списки, счётчики, цена ----------
ids = [e['id'] for e in services.episodes(50)]
check(base['id'] not in ids and sh['id'] in ids and base['id'] not in [e['id'] for e in services.episodes(50, 'recording')], 'основы нет ни в «Выпусках», ни среди записей', ids)
check(services.nav_counts()['script'] == 1, 'в счётчике «Сценарий» — один короткий', services.nav_counts())
db.x("INSERT INTO studio_costs (execution_id, node, episode_id, usd, model, at) VALUES ('t1', 'n', %s, 0.21, 'claude-sonnet-5-6', now()), ('t2', 'n', %s, 0.02, 'claude-sonnet-5-6', now())", (base['id'], sh['id']))
check(abs(costs.episode_costs([sh['id'], 'short-y']).get(sh['id'], 0) - 0.23) < 1e-9 and 'short-y' not in costs.episode_costs(['short-y']), 'цена короткого — вместе с основой', costs.episode_costs([sh['id']]))
ov = shorts.overview(ws)
check(next(e for e in ov['episodes'] if e['id'] == sh['id'])['quick'] is True and next(e for e in ov['episodes'] if e['id'] == 'short-y')['quick'] is False and ov['quick']['short'] == sh['id'] and not ov['quick']['run'], 'экран: у короткого — пометка quick', ov['quick'])

# ---------- повторный запуск ----------
n = len(asked)
r = Q.start('alex', wait=True, **kw)
check(not r['ok'] and r['have']['id'] == sh['id'] and len(asked) == n, 'сегодняшний ещё не снят — второй не собираем', r)
r = Q.start('alex', again=True, wait=True, **kw)
check(r['ok'] and r['state']['short'] != sh['id'] and db.q1('SELECT status FROM k_episodes WHERE id = %s', (sh['id'],))['status'] == 'superseded', '«Собрать другой» — новый, прежний «Заменён новым»', r)
Q._ALIVE['on'] = True
db.set_setting(Q.KEY, {'run': True, 'at': now.isoformat(), 'step': 'base', 'secs': {'news': 1, 'select': 40}}, ws)
v = Q.view(ws)
check(Q.start('alex', again=True, **kw).get('busy') and v['run'] and [s['state'] for s in v['steps']] == ['done', 'done', 'now', 'wait', 'wait'], 'уже собирается — второй рядом не начинаем, шаги видно', v)
check('проверяю факты' in (Q.bot('news 3', ws) or ''), 'бот: «уже собирается: проверяю факты по статьям»', Q.bot('news 3', ws))
Q._ALIVE['on'] = False
v = Q.view(ws)
check(not v['run'] and 'перезапускалась' in v['error'], 'Студия перезапустилась — сборка прервана, можно нажать снова', v)

# ---------- сбои ----------
FAIL['at'] = 'script-select'
n0 = db.q1("SELECT count(*) AS n FROM k_episodes")['n']
st = Q.start('bot', again=True, wait=True, **kw)['state']
check('перегружен' in st['error'] and db.q1("SELECT count(*) AS n FROM k_episodes")['n'] == n0 and '⚠️ Короткий не собрался' in db.q1('SELECT text FROM studio_outbox ORDER BY id DESC LIMIT 1')['text'] and 'перегружен' in Q.view(ws)['error'],
      'Claude не ответил — причина в бот и на экран, пустых строк нет', st)
FAIL['at'] = 'short-write'
st = Q.start('bot', again=True, wait=True, **kw)['state']
check(st['error'] and db.q1('SELECT status FROM k_episodes WHERE id = %s', (st['base'],))['status'] == 'superseded', 'не написался короткий — основа закрыта', st)
FAIL['at'] = 'short-look'
lost = PHOTO[1]
FAIL['ins'] = lost.zfill(2)
st = Q.start('bot', again=True, wait=True, **kw)['state']
check(not st['error'] and 'перегружен' in st['inserts']['look_error'] and st['inserts']['fail'] == 1 and db.q1('SELECT status FROM k_episodes WHERE id = %s', (st['base'],))['status'] == 'used', 'проверка фото не ответила — короткий всё равно готов', st)
check(st['inserts']['fixed'] == [lost], 'не скачалось — вместо него скрин', [lost, st['inserts']])
FAIL.update(at='', ins='нет')
few = Q._fresh([{'published_at': (now - dt.timedelta(hours=h)).isoformat()} for h in (1, 25, 27, 40)] + [{'published_at': None}], 26)
check(len(few) == 3, 'старше 26 часов — не берём, без даты — берём', few)
st = Q.start('bot', again=True, wait=True, rows=few, **kw)['state']
check('материалов' in st['error'], 'источники пустые — понятная причина', st)

# ---------- слова в боте ----------
real_start, starts = Q.start, []
Q.start = lambda by, again=False, ws=ws, **k: starts.append((by, again)) or {'ok': True, 'started': True}
yes = ['news 3', '/news 3', 'News 3', 'новости 5', 'короткий', 'Короткий!', 'собери короткий', '/short', 'news 3 мин', 'news 3 @news']
no = ['news 30', '/news 30', 'news', 'выпуск 15', 'короткий ролик вчера сколько собрал?', 'короткие вчера', 'как вчерашний выпуск?', '', 'topic 3']
check(all((Q.bot(t, ws) or '').startswith('📱 Собираю короткий') for t in yes) and not any(a for _, a in starts), 'бот: «news 3», «короткий» — собрать', [t for t in yes if not Q.bot(t, ws)])
k = len(starts)
check(all(Q.bot(t, ws) is None for t in no) and len(starts) == k, 'бот: длинный выпуск и вопросы о статистике — не сюда', [t for t in no if Q.bot(t, ws)])
Q.bot('короткий заново', ws)
check(starts[-1] == ('bot', True), 'бот: «короткий заново» — собрать другой', starts[-1])
Q.start = real_start
check('уже ждёт записи' in Q.bot('news 3', ws), 'бот: сегодняшний готов — говорит, где он', Q.bot('news 3', ws))

# ---------- кнопка: API ----------
from fastapi.testclient import TestClient  # noqa: E402
from app import auth, main  # noqa: E402
api = main.app.inner
api.dependency_overrides[auth.current_user] = lambda: {'login': 'alex', 'workspace_id': ws, 'role': 'owner'}
cl = TestClient(api)      # без запуска фоновых циклов
Q.start = lambda by, again=False, ws=ws, **k: starts.append((by, again)) or {'ok': True, 'started': True}
a = cl.post('/api/shorts/quick', json={'again': True}, headers={'x-studio': '1'})
check(a.status_code == 200 and starts[-1] == ('alex', True) and cl.get('/api/shorts/quick').json()['run'] is False, 'кнопка «Собрать короткий»', [a.status_code, a.text[:200]])
check(cl.post('/api/shorts/quick', json={}).status_code == 403, 'без заголовка Студии — отказ')
config.WORKER_KEY = 'k' * 16
b = cl.post('/internal/bot', json={'text': 'news 3'}, headers={'x-worker-key': 'k' * 16})
check(b.json()['cmd'] == 'short' and starts[-1] == ('bot', False), 'К2 «Пульт» → /internal/bot', b.text[:200])
Q.start = real_start
db.x("UPDATE studio_directions SET enabled = 'FALSE' WHERE workspace_id = %s AND id = %s", (ws, VD))
c = cl.post('/api/shorts/quick', json={}, headers={'x-studio': '1'})
check(c.status_code == 400 and 'выключено' in c.json()['detail'] and 'выключено' in Q.bot('news 3', ws), 'направление выключено — так и сказано', c.text)
db.x("UPDATE studio_directions SET enabled = 'TRUE' WHERE workspace_id = %s AND id = %s", (ws, VD))

# ---------- уборка ----------
last = db.q("SELECT id FROM k_episodes WHERE mode = 'base' ORDER BY created_at DESC")
check(Q.tidy(ws) == [], 'свежие основы не трогаем')
db.x("UPDATE k_episodes SET created_at = now() - interval '5 days' WHERE mode = 'base'")
keep = db.q1("SELECT s.id, s.script->'v'->>'from' AS b FROM k_episodes s WHERE s.meta ? 'quick' AND s.mode = 'sources' ORDER BY s.created_at DESC LIMIT 1")
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, meta) VALUES ('vr-1', %s, 'vrec', 'preview_ready', %s)", (VD, Jsonb({'script_id': keep['id']})))
with tempfile.TemporaryDirectory() as tmp:
    config.MEDIA_DIR = tmp
    os.makedirs(os.path.join(tmp, last[-1]['id'], 'inserts'))
    trimmed = []
    tidy._trim = lambda body: trimmed.append(body) or 12
    done = Q.tidy(ws)
    check(trimmed == [{'episode_id': last[-1]['id'], 'delete_all': True}] and len(done) == len(last) - 1 and keep['b'] not in [d['id'] for d in done], 'через 4 дня папка убрана; по этой ещё ждёт превью — остаётся', [trimmed, done])
    db.x("UPDATE k_episodes SET status = 'published' WHERE id = 'vr-1'")
    check([d['id'] for d in Q.tidy(ws)] == [keep['b']] and Q.tidy(ws) == [], 'опубликован — убрана и она, второй раз не трогаем')

print('\nИтог:', 'всё в порядке' if not fails else f'ошибок {fails}')
sys.exit(1 if fails else 0)
