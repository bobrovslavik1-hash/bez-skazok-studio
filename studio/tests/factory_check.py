"""Фабрика вставок в коде (23.12, задача 79; studio/app/factory.py) — на Postgres; сервер монтажа подставной.
- задания фабрики = узел n8n К4 «Список вставок» из живого снимка: настоящие сценарии, 250 случайных наборов переключателей и поломок сценария (нужен node);
- одна вставка: скрин, видео из поста, карточка вместо фото, вторая попытка графики, архивное фото, причина сбоя; строка в базе — как у n8n;
- весь сценарий: по 4 сразу, только названные метки; выключено, сток, нет сценария — «делает n8n»;
- правки живого К4 (n8n/К4_правки_23.12.json) ложатся на снимок: Студия → «Делает n8n?» → прежний ход или одна строка на выходе.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/factory_check.py"""
import copy
import glob
import gzip
import json
import os
import pathlib
import random
import shutil
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = pathlib.Path(HERE).parents[1]
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from psycopg.types.json import Jsonb  # noqa: E402
from app import factory, n8nedit  # noqa: E402

fails, ws = 0, config.WORKSPACE


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)[:900]) if extra and not cond else ''))
    fails += 0 if cond else 1


# ---------- 1. задания = узел n8n
LIVE = json.loads(pathlib.Path(glob.glob(str(ROOT / 'n8n' / 'живые' / '*5x8UJwEEGoi4E19a.json'))[0]).read_text('utf-8'))
NODE = next(n for n in LIVE['nodes'] if n['name'] == 'Список вставок')['parameters']['jsCode']
scripts = []
for f in sorted(glob.glob(str(ROOT / 'n8n' / 'tests' / 'data_*.json.gz'))):
    with gzip.open(f, 'rt', encoding='utf-8') as h:
        scripts.append(json.load(h)['script'])
NEWS = {'id': 'news', 'name': 'Без сказок — новости', 'inserts': 'screenshot,source_media,card,quote,number,map,wikimedia,post,callout,lower', 'ai_images': 'FALSE', 'brand_color': '#111111',
        'accent_color': '#E53935', 'logo_url': '', 'stock_sources': '', 'fx_clean_shots': 'TRUE', 'fx_locator_map': 'TRUE', 'fx_smart_inserts': 'TRUE', 'fx_map_route': 'TRUE', 'fx_live_media': 'TRUE'}
rnd, cases = random.Random(2312), []
for s in scripts:
    cases.append(({'id': 'news-20261222-1429-w6b', 'direction_id': 'news', 'script': s}, NEWS, {}))
KINDS = ['screenshot', 'source_media', 'card', 'quote', 'number', 'map', 'wikimedia', 'post', 'callout', 'lower', 'chapter', 'icon', 'steps', 'stock', 'ai_image', '', None, 'неведомое']
for n in range(250):
    s = copy.deepcopy(rnd.choice(scripts))
    d = dict(NEWS, id=rnd.choice(['news', 'auto', 'science']), name=rnd.choice(['Канал', '', 'Наука просто']), inserts=rnd.choice([NEWS['inserts'], 'card,quote,number', 'stock,card,ai_image', '', 'screenshot, map']),
             ai_images=rnd.choice(['TRUE', 'FALSE']), stock_sources=rnd.choice(['', 'Pixabay', 'coverr,nasa']), logo_url=rnd.choice(['', 'https://x.example/l.png']), brand_color=rnd.choice(['#111111', '']))
    for k in ('fx_clean_shots', 'fx_locator_map', 'fx_smart_inserts', 'fx_map_route', 'fx_live_media'):
        d[k] = rnd.choice(['TRUE', 'FALSE', 'true', ''])
    for it in s.get('inserts') or []:
        if rnd.random() < .5:
            it['kind'] = rnd.choice(KINDS)
        for k, v in (('source_url', ['', None, 'https://www.site.example/a?b=1', 'https://t.me/kanal/5', 'http://m.x.example:80/']), ('media_url', ['', 'https://cdn.example/v.mp4']), ('quote', ['', 'Слова 🙂 ' * 40]),
                     ('number', ['', 0, 12, '1 млн']), ('icon', ['', 'bulb']), ('person', ['', 'Имя ' * 30]), ('seconds', ['', 0, 7, '8', 'много', 4.5]), ('strike', [True, 'true', 'TRUE', False, '']),
                     ('lat', ['', None, '49.5', 50, 'x', 0]), ('queries', [None, ['а', '', 'б', 'а', 'в', 'г'], 'строка']), ('fallback', [None, {'icon': 'star', 'label': 'Надпись'}, 'x']), ('query', ['', 'запрос']),
                     ('label', ['', 'Подпись']), ('anchor', ['', 'фраза']), ('marker', [it.get('marker')] * 6 + [str(it.get('marker'))]), ('source_name', ['', 'Издание']), ('context', ['', 'к ' * 200]), ('diagram', [None, [], ['а: 1', 'б: 2']])):
            if rnd.random() < .25:
                it[k] = rnd.choice(v)
    start = rnd.choice([{}, {}, {}, {'only_markers': ['2', 5, '11']}, {'only_markers': '2|7'}, {'only_markers': ''}, {'only_markers': None}])
    cases.append(({'id': rnd.choice(['news-1', 'авто-2', 'x' * 30]), 'direction_id': d['id'], 'script': s}, d, start))
if shutil.which('node'):
    tmp = tempfile.mkdtemp()
    json.dump({'code': NODE, 'cases': [{'ep': e, 'd': d, 'start': st} for e, d, st in cases]}, open(tmp + '/c.json', 'w'), ensure_ascii=False)
    open(tmp + '/r.js', 'w').write("""const fs=require('fs');const j=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));const f=new Function('$','$input',j.code);
const out=j.cases.map(c=>{const N={'Загрузить эпизод':[{json:c.ep}],'Старт':[{json:c.start}]};const $=n=>({first:()=>N[n][0],all:()=>N[n]});
try{return f($,{all:()=>[{json:c.d}]}).map(x=>x.json)}catch(e){return {err:String(e)}}});fs.writeFileSync(process.argv[3],JSON.stringify(out));""")
    subprocess.run(['node', tmp + '/r.js', tmp + '/c.json', tmp + '/o.json'], check=True)
    js, bad = json.load(open(tmp + '/o.json')), []
    for n, ((e, d, st), a) in enumerate(zip(cases, js)):
        only = None
        if 'only_markers' in st:
            o = st['only_markers']
            only = o if isinstance(o, list) else [x for x in str(o or '').replace(',', '|').split('|') if x.strip()]
        b = json.loads(json.dumps(factory.rows(e, d, only)))
        if a != b:
            i = next((k for k, (x, y) in enumerate(zip(a, b)) if x != y), -1)
            bad.append((n, len(a), len(b), {k: (a[i].get(k), b[i].get(k)) for k in a[i] if a[i].get(k) != b[i].get(k)} if i >= 0 else ''))
    check(not bad and all(isinstance(x, list) for x in js) and sum(map(len, js)) > 5000, f'задания совпали с узлом n8n: {len(cases)} сценариев, {sum(len(x) for x in js)} вставок', bad[:3])
else:
    print('ПРОПУСК  нет node — сверка с узлом n8n не шла')

# ---------- 2. одна вставка
J = {x['kind']: x for x in factory.rows({'id': 'e', 'script': {'inserts': [
    {'marker': 1, 'kind': 'screenshot', 'source_url': 'https://www.site.example/a', 'source_name': 'Сайт', 'anchor': 'фраза', 'post_text': 'п'}, {'marker': 2, 'kind': 'source_media', 'source_url': 'https://t.me/kanal/5', 'media_url': 'https://cdn.example/v.mp4', 'source_name': 'Канал', 'seconds': 6, 'quote': 'ц'},
    {'marker': 3, 'kind': 'number', 'number': '5', 'label': 'л'}, {'marker': 4, 'kind': 'wikimedia', 'person': 'Имя Фамилия', 'query': 'Имя Фамилия', 'source_url': 'https://x.example'}]}}, NEWS)}
CALLS = []


def worker(path, body, timeout, fail=()):
    CALLS.append((path, body))
    if path in fail or (path + ':' + str(body.get('kind'))) in fail:
        raise factory.FactoryError('не вышло: ' + path)
    return {'path': f"/m/{body['name']}.x", 'credit': 'Подпись', 'captured_at': 'сейчас', 'kind': body.get('kind', '')}


r = factory.make(J['screenshot'], worker)
check(r['status'] == 'ok' and r['kind'] == 'screenshot' and r['spec'] == {'route': 'screenshot', 'url': 'https://www.site.example/a', 'query': 'фраза', 'credit': 'Подпись', 'badge': 'Скриншот · Сайт', 'source': 'Сайт', 'captured_at': 'сейчас'}
      and CALLS[-1][1] == {'episode_id': 'e', 'name': 'ins_01', 'url': 'https://www.site.example/a', 'highlight': 'фраза', 'tidy': True, 'post_text': 'п', 'channel': 'Сайт'}, 'скрин статьи', (r, CALLS[-1]))
r = factory.make(J['source_media'], worker)
check(CALLS[-1][0] == '/media' and CALLS[-1][1]['max_seconds'] == 8 and CALLS[-1][1]['post_url'] == 'https://t.me/kanal/5' and CALLS[-1][1]['try_video'] is True and r['kind'] == 'source_media' and r['spec']['badge'] == 'Источник: Канал', 'видео из поста', CALLS[-1])
r = factory.make(J['source_media'], lambda *a: worker(*a, fail=('/media',)))
check(r['status'] == 'ok' and r['kind'] == 'card' and r['spec']['badge'] == '' and CALLS[-1][1]['kind'] == 'card' and CALLS[-1][1]['data']['quote'] == '', 'поста нет — карточка источника без подписи', r)
n = len(CALLS)
once = []
r = factory.make(J['number'], lambda p, b, t: (once.append(1), worker(p, b, t, fail=('/graphic',) if len(once) == 1 else ()))[1])
check(r['status'] == 'ok' and len(CALLS) == n + 2 and CALLS[-1][1]['index'] == '3' and CALLS[-1][1]['theme'] in factory.THEMES, 'графика: вторая попытка', r)
r = factory.make(J['wikimedia'], worker)
check(CALLS[-1] == ('/download', {'episode_id': 'e', 'name': 'ins_04', 'url': '', 'wm_query': 'Имя Фамилия'}) and r['spec']['badge'] == 'Архивное фото · Имя Фамилия', 'архивное фото', (CALLS[-1], r))
r = factory.make(J['source_media'], lambda *a: worker(*a, fail=('/media', '/graphic')))
check(r['status'] == 'fail' and r['path'] == '' and '/media' in r['note'] and '/graphic' in r['note'] and r['spec']['badge'] == 'Источник: Канал', 'не вышло совсем — причина в заметке', r)

# ---------- 3. весь сценарий
for t in ('k_inserts', 'k_episodes'):
    db.x(f'DROP TABLE IF EXISTS {t} CASCADE')
db.x('CREATE TABLE k_episodes (id text PRIMARY KEY, direction_id text, status text, script jsonb)')
db.x('CREATE TABLE k_inserts (episode_id text, marker text, kind text, path text, status text, note text, spec jsonb, PRIMARY KEY (episode_id, marker))')
db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES (%s, 'news', 'Канал') ON CONFLICT DO NOTHING", (ws,))
db.x("UPDATE studio_directions SET inserts = %s, fx_factory_py = 'FALSE' WHERE workspace_id = %s AND id = 'news'", (NEWS['inserts'], ws))
S = scripts[0]
db.x("INSERT INTO k_episodes VALUES ('e1', 'news', 'script_ready', %s)", (Jsonb(S),))
check(factory.run('e1', None, ws, worker) == {'ok': False, 'why': 'выключено'} and not factory.run('нет', None, ws, worker)['ok'], 'выключено или нет сценария — делает n8n')
db.x("UPDATE studio_directions SET fx_factory_py = 'TRUE' WHERE workspace_id = %s AND id = 'news'", (ws,))
now, top, lk = [0], [0], threading.Lock()


def slow(p, b, t):
    with lk:
        now[0] += 1
        top[0] = max(top[0], now[0])
    time.sleep(.01)
    with lk:
        now[0] -= 1
    return worker(p, b, t, fail=('/screenshot',))


r = factory.run('e1', None, ws, slow)
R = db.q("SELECT * FROM k_inserts WHERE episode_id = 'e1'")
shots = [x for x in factory.rows({'id': 'e1', 'script': S}, dict(NEWS, **{k: '' for k in NEWS if k.startswith('fx_')})) if x['route'] == 'screenshot']
check(r['ok'] and r['n'] == len(R) == len(S['inserts']) and r['fail'] == len(shots) == sum(1 for x in R if x['status'] == 'fail') and 2 <= top[0] <= factory.AT_ONCE, 'все вставки записаны, сбои видны, не больше 4 сразу', (r, top))
r = factory.run('e1', [str(S['inserts'][0]['marker'])], ws, worker)
check(r['ok'] and r['n'] == 1 and factory.run('e1', [], ws, worker)['n'] == 0, 'только названные метки; пустой список — ничего')
db.x("UPDATE k_episodes SET script = %s WHERE id = 'e1'", (Jsonb({'inserts': [{'marker': 1, 'kind': 'stock', 'query': 'город'}]}),))
db.x("UPDATE studio_directions SET inserts = 'stock,card' WHERE workspace_id = %s AND id = 'news'", (ws,))
check('n8n' in factory.run('e1', None, ws, worker)['why'], 'сток — делает n8n')

# ---------- вставки коротких 9:16
config.WORKER_KEY = 'x'
db.x('ALTER TABLE k_episodes ADD COLUMN mode text, ADD COLUMN meta jsonb DEFAULT \'{}\'::jsonb, ADD COLUMN created_at timestamptz DEFAULT now(), ADD COLUMN updated_at timestamptz DEFAULT now()')
db.x('DELETE FROM k_episodes')
db.x('DELETE FROM k_inserts')
db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES (%s, 'short_day', 'Короткие') ON CONFLICT DO NOTHING", (ws,))
db.x("UPDATE studio_directions SET format = 'vertical', enabled = 'TRUE', fx_v_inserts = 'TRUE', fx_factory_py = 'FALSE' WHERE workspace_id = %s AND id = 'short_day'", (ws,))
db.x("UPDATE studio_directions SET fx_live_video = 'TRUE' WHERE workspace_id = %s AND id = 'news'", (ws,))
db.x("INSERT INTO k_episodes (id, direction_id, status, mode, script) VALUES ('long', 'news', 'script_ready', 'sources', '{}')")
db.x("INSERT INTO k_episodes (id, direction_id, status, mode, script) VALUES ('sh', 'short_day', 'script_ready', 'sources', %s)", (Jsonb({'v': {'from': 'long'}, 'inserts': [{'marker': '1', 'kind': 'map'}]}),))
db.x("INSERT INTO k_inserts (episode_id, marker, kind, path, status, note, spec) VALUES ('long', '1', 'map', '/m/1.mp4', 'ok', NULL, '{\"a\": 1}')")
GOT, ANS = [], {'ready': {'1': {'path': '/m/v.mp4', 'kind': 'video', 'map916': True}}, 'fails': [], 'map_fails': [], 'maps': 1, 'total': 1}
job = lambda p, b: (GOT.append((p, b)), ANS)[1]  # noqa: E731
sh = lambda: db.q1("SELECT script->'v' AS v, meta->'kn2_studio' AS st FROM k_episodes WHERE id = 'sh'")  # noqa: E731
check(factory.short_tick(ws, job) is None, 'короткие: выключено — делает КН2')
db.x("UPDATE studio_directions SET fx_factory_py = 'TRUE' WHERE workspace_id = %s AND id = 'short_day'", (ws,))
check(factory.short_tick(ws, job) is None, 'короткие: вставки длинного ещё не готовы — ждём')
db.x("UPDATE k_episodes SET status = 'inserts_ready' WHERE id = 'long'")
check(factory.short_tick(ws, job) is None, 'короткие: длинному подбирают живое видео — ждём')
db.x("UPDATE k_episodes SET meta = '{\"live_video\": {}}' WHERE id = 'long'")
r = factory.short_tick(ws, lambda p, b: 1 / 0)
check(r and not r['ok'] and sh()['st']['tries'] == 1 and sh()['st']['state'] == 'fail', 'короткие: сбой — попытка посчитана', (r, sh()))
r = factory.short_tick(ws, job)
check(r and r['ok'] and GOT[-1][0] == '/vertical/inserts' and GOT[-1][1]['long_inserts'] == [{'marker': '1', 'kind': 'map', 'path': '/m/1.mp4', 'status': 'ok', 'note': '', 'spec': {'a': 1}}] and GOT[-1][1]['maps'] is True, 'короткие: задание серверу монтажа как у КН2', GOT)
v = sh()['v']
check(v['ready'] == ANS['ready'] and v['kn2']['ready_n'] == 1 and v['kn2']['total'] == 1 and v['from'] == 'long' and factory.short_tick(ws, job) is None, 'короткие: готовое — в сценарии, второй раз не делаем', v)
t = factory.short_text('sh', dict(ANS, fails=[{'marker': '2', 'why': 'нет файла'}], total=2))
check(factory.short_text('sh', ANS) == '' and 'готовы не все' in t and '[2] нет файла' in t and 'карта 9:16 1' in t, 'короткие: сообщение — только если что-то не встало', t)

# ---------- 4. правки живого К4
E = json.loads((ROOT / 'n8n' / 'К4_правки_23.12.json').read_text('utf-8'))
check((n8nedit.EDITS_DIR / 'k4_2312.json').read_bytes() == (ROOT / 'n8n' / 'К4_правки_23.12.json').read_bytes(), 'файл правок в Студии = файл в репозитории')
w = copy.deepcopy(LIVE)
for x in E['К4']['edits']:
    n8nedit._apply(w, x['node'], x['field'], json.dumps(x['new'], ensure_ascii=False), x.get('old') or '')
C = lambda n: [[c['node'] for c in b] for b in w['connections'].get(n, {}).get('main') or []]  # noqa: E731
check(C('Загрузить эпизод') == [['Студия: фабрика вставок']] and C('Студия: фабрика вставок') == [['Делает n8n?']] and C('Делает n8n?') == [['Направления'], ['Сделала Студия']] and C('Направления') == [['Список вставок']] and C('Сделала Студия') == [],
      'граф: Студия → развилка → прежний ход или конец с одной строкой', (C('Загрузить эпизод'), C('Студия: фабрика вставок'), C('Делает n8n?')))
nd = {n['name']: n for n in w['nodes']}
K2 = json.loads(pathlib.Path(glob.glob(str(ROOT / 'n8n' / 'живые' / '*74cAgRYoBgtdcdnj.json'))[0]).read_text('utf-8'))
for f in ('К5_правки_23.12.json', 'К4_правки_23.12.json'):      # обе правки КН2 ложатся друг за другом
    for x in json.loads((ROOT / 'n8n' / f).read_text('utf-8'))['КН2']['edits']:
        n8nedit._apply(K2, x['node'], x['field'], x['new'], x['old'])
Q = next(n for n in K2['nodes'] if n['name'] == 'Сценарий коротких без вставок')['parameters']['query']
db.x("UPDATE k_episodes SET script = script #- '{v,kn2}', meta = '{}'::jsonb WHERE id = 'sh'")
pick = lambda: [x['id'] for x in db.q(Q.replace("'main'", "'" + ws + "'"))]  # noqa: E731
a1 = pick()
db.x("UPDATE k_episodes SET meta = '{\"kn2_studio\": {\"state\": \"fail\", \"tries\": 2}}' WHERE id = 'sh'")
a2 = pick()
db.x("UPDATE studio_directions SET fx_factory_py = 'FALSE' WHERE workspace_id = %s AND id = 'short_day'", (ws,))
db.x("UPDATE k_episodes SET meta = '{}'::jsonb WHERE id = 'sh'")
check((a1, a2, pick()) == ([], ['sh'], ['sh']), 'КН2 берёт короткий, только если Студия выключена или дважды не смогла', (a1, a2))
check(nd['Студия: фабрика вставок']['onError'] == 'continueRegularOutput' and nd['Студия: фабрика вставок']['credentials'] == nd['Графика']['credentials'], 'Студия не ответила — прежний ход, ключ тот же')
db.close()
print('ИТОГ:', 'всё хорошо' if not fails else f'ошибок {fails}')
sys.exit(1 if fails else 0)
