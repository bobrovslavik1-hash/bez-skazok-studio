"""Сценарий в коде Студии (23.12, задача 79; studio/app/scriptwork.py, jsnode.py, claude.py) — на Postgres; Claude и сайты подставные.
- файлы узлов в Студии = файлы репозитория = живой процесс К3 (кроме одной строки «готовое от Студии — насквозь»);
- весь ход на настоящих материалах 8.12 и настоящем сценарии 18.12: каждый узел в движке Студии даёт ТО ЖЕ, что в Node (как в n8n);
- мало сюжетов — один повтор; Opus оборвался или не ответил — запасной Sonnet; статья не открылась — не беда;
- выключено, выпуск по теме, проба отбора, пустые источники, любая ошибка — «пишет n8n»;
- правки живого К3 (n8n/К3_правки_23.12.json) ложатся на снимок: Студия → «Пишет n8n?» → прежний ход или сразу доставка;
- Claude: ключ в Студии — напрямую и расход записан; ключа нет — через n8n.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/scriptwork_check.py"""
import copy
import datetime as dt
import gzip
import json
import os
import pathlib
import subprocess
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
from app import claude, jsnode, n8nedit, scriptwork as S, vault  # noqa: E402

fails, ws = 0, config.WORKSPACE


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)[:900]) if extra and not cond else ''))
    fails += 0 if cond else 1


# ---------- файлы узлов ----------
k3 = json.loads(next((ROOT / 'n8n' / 'живые').glob('*3EI9DdyKU9o7XyfK.json')).read_text('utf-8'))
live = {n['name']: n for n in k3['nodes']}
JS = ['Конфиг', 'Промпт отбора', 'Проверка отбора', 'Повтор отбора', 'Статьи для чтения', 'Пакет материалов', 'Промпт сценария', 'Разбор сценария']
repo = {n: (ROOT / 'n8n' / ('К3_' + n.replace(' ', '_') + '.js')).read_text('utf-8') for n in JS}
SQLS = ['Материалы за сутки', 'Направления']
check(all(S.node(n) == repo[n] for n in JS), 'узлы в Студии = файлы репозитория', [n for n in JS if S.node(n) != repo[n]])
E3 = json.loads((ROOT / 'n8n' / 'К3_правки_23.12.json').read_text('utf-8'))['К3']['edits']
fix = E3[-1]
TG = [e for e in json.loads((ROOT / 'n8n' / 'Сообщения_правки_26.12.json').read_text('utf-8'))['К3']['edits'] if e['field'] == 'parameters.jsCode']      # «Лист фактов» целыми пунктами (задача 87)


NEW = [json.loads((ROOT / 'n8n' / f).read_text('utf-8'))['К3']['edits'] for f in ('К3_правки_29.12.json', 'К3_правки_30.12.json', 'К3_правки_30.12_начало.json', 'К3_правки_30.12_слова.json', 'К3_правки_30.12_вопрос.json', 'К3_правки_04.01.json')]      # «Первая нарезка — главная новость» (задача 100), начало по образцу (101)


def dressed(name, code):
    """Код живого узла со всеми правками из файлов; уже внесённая в n8n — второй раз не накладывается."""
    for e in [fix] + TG if name == 'Разбор сценария' else []:
        code = code if e['new'] in code else code.replace(e['old'], e['new'])
    for pack in NEW:      # пачка, которая уже внесена в n8n целиком, второй раз не накладывается: следующая могла поменять её же строки
        mine = [e for e in pack if e['node'] == name]
        if mine and all(e['old'] in code for e in mine) and not all(e['new'] in code for e in mine):
            for e in mine:
                code = code.replace(e['old'], e['new'])
    return code


check(all(dressed(n, live[n]['parameters']['jsCode']).strip() == repo[n].strip() for n in JS), 'узлы репозитория = живой процесс К3 (с правками из файлов)',
      [n for n in JS if dressed(n, live[n]['parameters']['jsCode']).strip() != repo[n].strip()])
check((ROOT / 'studio' / 'app' / 'n8n_edits' / 'k3_2912.json').read_text('utf-8') == (ROOT / 'n8n' / 'К3_правки_29.12.json').read_text('utf-8'), 'файл правок 29.12 в Студии = файл в репозитории')
check(all((ROOT / 'studio' / 'app' / 'n8n_edits' / a).read_text('utf-8') == (ROOT / 'n8n' / b).read_text('utf-8') for a, b in (('k3_3012.json', 'К3_правки_30.12.json'), ('k5_3012.json', 'К5_правки_30.12.json'), ('k6_3012.json', 'К6_правки_30.12.json'), ('k8k_3012.json', 'К8К_правки_30.12.json'), ('k3_0401.json', 'К3_правки_04.01.json'))),
      'файлы правок 30.12 в Студии = файлы в репозитории')
sql = {n: (S.DIR / ('К3_' + n.replace(' ', '_') + '.sql')).read_text('utf-8').strip() for n in SQLS}
check(all(sql[n] == dressed(n, live[n]['parameters']['query']).strip() for n in SQLS), 'запросы к базе = живой процесс К3 (с правками из файлов)',
      [n for n in SQLS if sql[n] != dressed(n, live[n]['parameters']['query']).strip()])

# ---------- данные: материалы 8.12, паспорта прошлых выпусков, ответ модели — настоящий сценарий 18.12 ----------
FX = json.load(gzip.open(ROOT / 'n8n' / 'tests' / 'memory_0812.json.gz'))
LONG = json.load(gzip.open(ROOT / 'n8n' / 'tests' / 'kn1_long_1812.json.gz'))['script']
now = dt.datetime.now(dt.timezone.utc)
shift = now - dt.datetime.fromisoformat(FX['now'].replace('Z', '+00:00'))
db.x((ROOT / 'worker' / 'schema.sql').read_text('utf-8'))
db.init()
from app import content  # noqa: E402
content.ensure_columns()
db.x('DELETE FROM k_items')
db.x('DELETE FROM k_episodes')
db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES (%s, 'news', 'Без сказок — новости') ON CONFLICT DO NOTHING", (ws,))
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
    d['script_at'] = at.isoformat()
    d['date'] = at.date().isoformat()
    db.x("INSERT INTO studio_passports (script_id, workspace_id, direction_id, episode_id, status, aired_at, script_at, data) VALUES (%s, %s, 'news', %s, 'aired', %s, %s, %s) ON CONFLICT DO NOTHING",
         (d['script'], ws, d['episode'], at, at, Jsonb(d)))
db.x("UPDATE studio_directions SET fx_script_py = 'FALSE', fx_memory = 'TRUE', fx_echelon = 'TRUE', fx_smart_sources = 'TRUE', fx_own_opinion = 'TRUE', fx_smart_inserts = 'TRUE', "
     "fx_live_media = 'TRUE', fx_cold_open = 'TRUE', fx_day_thought = 'TRUE', mode = 'sources', sources_on = 'TRUE' WHERE workspace_id = %s AND id = 'news'", (ws,))
dirs = S.sql('Направления')
mats = S.sql('Материалы за сутки', 'news')
check(len(mats) > 100 and all(isinstance(m['id'], str) and str(m['published_at']).endswith('Z') and len(m['published_at']) == 24 for m in mats),
      'материалы из базы: номер — строкой, время — как у n8n (%d строк)' % len(mats), mats[:1])
nd = next(d for d in dirs if d['id'] == 'news')
check(len(nd['memory']) == len(FX['passports']) and nd['fx_echelon'] == 'TRUE' and isinstance(nd['row_number'], int), 'направления: паспорта прошлых выпусков и переключатели', list(nd)[:5])

# ---------- весь ход; каждый узел — ещё раз в Node ----------
CALLS = []
real_run = jsnode.Flow.run
FIXED = "const __D = Date; const __T = %d; Date = class extends __D { constructor(...a) { if (a.length) super(...a); else super(__T); } static now() { return __T; } };\n" % int(now.timestamp() * 1000)
jsnode.SHIM = FIXED + jsnode.SHIM


def spy(self, name, code, rows, run_index=0, timeout=90):
    c = {'name': name, 'code': code, 'out': copy.deepcopy(self.out), 'in': copy.deepcopy(jsnode._items(rows)), 'run': run_index}
    c['res'] = copy.deepcopy(real_run(self, name, code, rows, run_index, timeout))
    CALLS.append(c)
    return c['res']


jsnode.Flow.run = spy
cfg = {'episode_id': 'news-test-1', 'direction_id': 'news', 'direction_name': 'Без сказок — новости', 'mode': 'sources', 'topic': '', 'minutes': 30, 'words': 3900,
       'kinds': ['screenshot', 'source_media', 'quote', 'card', 'number', 'map', 'post'], 'style': 'новости', 'shorts': 3, 'language': 'ru', 'chat_id': '1', 'sources_on': True,
       'stories': 12, 'delivery': 'opinion'}
start = {'direction_id': 'news', 'mode': 'sources', 'chat_id': '1'}
asked, plan = [], {'few': True, 'cut': True}


def answer(obj, stop='end_turn', model='claude-opus-5-5'):
    return {'id': 'm', 'model': model, 'stop_reason': stop, 'usage': {'input_tokens': 10, 'output_tokens': 5},
            'content': [{'type': 'thinking', 'thinking': '…'}, {'type': 'text', 'text': obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False)}]}


def ask(body, purpose, eid, timeout=0, tries=1):
    asked.append({'purpose': purpose, 'model': body['model'], 'max': body['max_tokens'], 'eid': eid, 'body': body})
    if purpose == 'script-select':
        ids = [m['id'] for m in mats if m['source_role'] not in ('propaganda', 'signal')]
        n = 1 if plan['few'] and len([a for a in asked if a['purpose'] == purpose]) == 1 else 10
        z = next((m for m in mats if m['source_role'] == 'propaganda' and len((m['content'] or m['summary'] or '').split()) > 12), None)
        return answer({'stories': [{'title': 'Сюжет %d' % (i + 1), 'why': 'важно', 'ids': [int(x) for x in ids[i * 3:i * 3 + 3]]} for i in range(n)],
                       'z': [{'id': int(z['id']), 'quote': ' '.join((z['content'] or z['summary']).split()[:8])}] if z else [], 'resonance': 0, 'promise': None, 'fake': None})
    if plan['cut'] and body['model'].startswith('claude-opus'):
        return answer({'title': 'обрыв ' + 'слово ' * 60}, 'max_tokens')
    s = {k: copy.deepcopy(LONG.get(k)) for k in ('title', 'yt_title', 'yt_description', 'tags', 'segments', 'inserts', 'claims', 'shorts', 'chapters', 'cold_open_end') if LONG.get(k) is not None}
    return answer('```json\n' + json.dumps(s, ensure_ascii=False) + '\n```', model=body['model'])


def load(urls):
    return [{'error': 'Сайт не пускает (403)'} if i % 4 == 3 else
            {'data': '<html><head><meta property="og:image" content="https://x.example/%d.jpg"></head><body><p>%s</p><script>1</script></body></html>' % (i, 'Подробности события номер %d. ' % i * 6)}
            for i, _ in enumerate(urls)]


r = S.write(start, cfg, ask=ask, load=load)
names = [c['name'] for c in CALLS]
check(names == ['Промпт отбора', 'Проверка отбора', 'Повтор отбора', 'Проверка отбора', 'Статьи для чтения', 'Пакет материалов', 'Промпт сценария', 'Разбор сценария'], 'порядок узлов: мало сюжетов — один повтор', names)
check([a['purpose'] + ' ' + a['model'] for a in asked] == ['script-select claude-opus-5-5'] * 2 + ['script-write claude-opus-5-5', 'script-write claude-sonnet-5-5'] and asked[-1]['max'] == 64000
      and asked[-1]['body']['system'] == asked[-2]['body']['system'], 'оборванный ответ Opus — тот же запрос Sonnet, 64 000', [(a['purpose'], a['model']) for a in asked])
it = r['item']
j = it['json']
check(j['episode_id'] == 'news-test-1' and j['inserts_count'] > 20 and j['words'] > 1500 and '📝 Сценарий готов' in j['summary'] and it['binary']['data']['fileName'].startswith('ДЛИННЫЙ_суфлёр_'), 'готовый сценарий: вставки, слова, суфлёр',
      {k: j.get(k) for k in ('inserts_count', 'words', 'summary')})
import base64  # noqa: E402
saved = json.loads(base64.b64decode(j['script_b64']).decode('utf-8'))
check(saved['memory']['plan'] and len(saved['memory']['passports']) >= 3 and saved['segments'][0]['text'] == LONG['segments'][0]['text'], 'в сценарии — память выпусков и план отбора', list(saved)[:12])
check('Память выпусков' in r['memory_text'], 'лог памяти — для бота', r['memory_text'][:80])
st = {x['name']: x for x in r['trace']['steps']}
check(st['отбор сюжетов']['n'] == 1 and st['повтор отбора']['n'] == 10 and st['статьи']['bad'] >= 1 and st['сценарий']['stop'] == 'max_tokens' and st['разбор']['words'] == j['words'], 'след: что вернул каждый шаг', r['trace'])

NODE = r'''
const fs = require('fs'); const calls = JSON.parse(fs.readFileSync(process.argv[2], 'utf8')); const T = calls.now;
const D0 = Date; globalThis.Date = class extends D0 { constructor(...a) { if (a.length) super(...a); else super(T); } static now() { return T; } };
const out = calls.list.map(c => {
  const $ = n => { if (!(n in c.out)) throw new Error('нет узла ' + n); const it = c.out[n]; return { first: () => it[0], last: () => it[it.length - 1], all: () => it, itemMatching: i => it[i] }; };
  const $input = { all: () => c.in, first: () => c.in[0], last: () => c.in[c.in.length - 1] };
  const r = new Function('$', '$input', '$json', '$runIndex', 'Buffer', c.code)($, $input, (c.in[0] || {}).json, c.run, Buffer);
  return JSON.parse(JSON.stringify(r));
});
fs.writeFileSync(process.argv[3], JSON.stringify(out));
'''
with tempfile.TemporaryDirectory() as t:
    open(t + '/n.js', 'w', encoding='utf-8').write(NODE)
    json.dump({'now': int(now.timestamp() * 1000), 'list': [{k: c[k] for k in ('name', 'code', 'out', 'in', 'run')} for c in CALLS]}, open(t + '/i.json', 'w'), ensure_ascii=False)
    subprocess.run(['node', t + '/n.js', t + '/i.json', t + '/o.json'], check=True, timeout=120)
    ref = json.load(open(t + '/o.json'))
diff = [c['name'] for c, x in zip(CALLS, ref) if c['res'] != x]
check(not diff and len(ref) == 8, 'каждый узел в движке Студии = тот же узел в Node: 8 из 8, суфлёр байт в байт', diff)
jsnode.Flow.run = real_run

# ---------- вход для К3 ----------
check(S.run(start, cfg)['why'] == 'выключено', 'выключено — пишет n8n')
db.x("UPDATE studio_directions SET fx_script_py = 'TRUE' WHERE workspace_id = %s AND id = 'news'", (ws,))
check(S.run(start, {**cfg, 'mode': 'topic'})['ok'] is False and S.run({**start, 'dry_run': True}, cfg)['ok'] is False and S.run(start, {})['ok'] is False, 'по теме, проба отбора, пустой вход — пишет n8n')
plan.update(few=False, cut=False)
asked.clear()
ok = S.run(start, {**cfg, 'episode_id': 'news-test-2'}, ask=ask, load=load)
check(ok['ok'] is True and ok['item']['json']['episode_id'] == 'news-test-2' and [a['purpose'] for a in asked] == ['script-select', 'script-write'], 'обычный ход: два запроса к Claude — отбор и сценарий', [a['purpose'] for a in asked])
a = db.q1("SELECT detail FROM studio_audit WHERE action = 'script' ORDER BY id DESC LIMIT 1")['detail']
check(a['ok'] is True and [x['name'] for x in a['steps']] == ['материалы', 'промпт отбора', 'отбор сюжетов', 'статьи', 'промпт сценария', 'сценарий', 'разбор'], 'аудит: шаги с временем', a)


# ---------- проба сценария: видно, что напишут новые правила, а выпусков и сообщений нет ----------
asked.clear()
before = db.q1('SELECT count(*) AS n FROM k_episodes')['n']
was_f = db.q1("SELECT fx_open_fast AS f FROM studio_directions WHERE workspace_id = %s AND id = 'news'", (ws,))['f']
t = S.try_start('news', 'fx_open_fast, fx_title_first DROP;', ws, wait=True, ask=ask, load=load)
sys_w = asked[-1]['body']['system']
check(t['state'] == 'done' and t['with'] == ['fx_open_fast', 'fx_title_first'] and t['cold_open_end'] is None and t['stories'][0]['heading'] == LONG['segments'][0]['heading'] and len(t['stories'][0]['text']) > 600
      and isinstance(t['stories'][0]['opinion'], list) and '[' not in t['stories'][0]['text'] and t['yt_title'] == LONG['yt_title'], 'проба: заголовок, порядок и начало целиком', {k: v for k, v in t.items() if k not in ('stories', 'trace')})
check('НАЧАЛО ВЫПУСКА — сразу первая новость' in sys_w and 'ЗАГОЛОВОК = ТРИ ПЕРВЫХ СЮЖЕТА' in sys_w and asked[-1]['eid'].startswith('try-'), 'переключатели — только на эту пробу')
check(db.q1('SELECT count(*) AS n FROM k_episodes')['n'] == before and db.q1("SELECT fx_open_fast AS f FROM studio_directions WHERE workspace_id = %s AND id = 'news'", (ws,))['f'] == was_f, 'выпусков не прибавилось, у направления переключатель прежний')
db.set_setting(S.TRY, {'state': 'running', 'at': now.isoformat()}, ws)
check('error' in S.try_start('news', '', ws, ask=ask, load=load), 'вторую пробу одновременно не запускаем')
db.set_setting(S.TRY, None, ws)


def boom(*x, **k):
    raise claude.ClaudeError('Claude: перегружен')


bad = S.run(start, {**cfg, 'episode_id': 'news-test-3'}, ask=boom, load=load)
check(bad['ok'] is False and 'перегружен' in bad['why'] and not S._running, 'Claude не ответил — пишет n8n, причина видна', bad)
db.x('DELETE FROM k_items')
check(S.run(start, {**cfg, 'episode_id': 'news-test-4'}, ask=boom)['why'] == 'в источниках ничего нет', 'пустые источники — скажет n8n')
try:
    jsnode.Flow().run('x', "throw new Error('Haiku не вернул список сюжетов')", [{}])
    check(False, 'ошибка узла')
except jsnode.JsError as e:
    check(str(e) == 'Haiku не вернул список сюжетов', 'ошибка узла — тем же текстом')

# ---------- Claude: напрямую или через n8n ----------
sent = []


class R:
    def __init__(self, code, j):
        self.status_code, self._j = code, j

    def json(self):
        return self._j


def post(url, **k):
    sent.append((url, k))
    return seq.pop(0)


claude.httpx.post, config.WORKER_KEY = post, 'k'
config.N8N_API_URL = 'http://n8n:5678/api/v1'
seq = [R(200, [answer('да')])]
check(claude.text(claude.call({'model': 'claude-haiku-5-5'}, 'x', 'e')) == 'да' and sent[-1][0] == 'http://n8n:5678/webhook/studio-live-video' and sent[-1][1]['json']['purpose'] == 'x', 'ключа в Студии нет — через n8n')
config.SECRET = config.SECRET or 'test-secret'
vault.put('anthropic', 'sk-ant-test-0000000000', 'test', ws)
db.x("DELETE FROM studio_costs WHERE workflow_id = 'studio'")
seq = [R(529, {'error': {'message': 'Overloaded'}}), R(200, {**answer('напрямую'), 'id': 'msg_1', 'usage': {'input_tokens': 1000, 'output_tokens': 100}})]
got = claude.call({'model': 'claude-opus-5-5'}, 'script-write', 'news-test-2', tries=2, wait=0)
c = db.q1("SELECT * FROM studio_costs WHERE workflow_id = 'studio'")
check(claude.text(got) == 'напрямую' and sent[-1][0] == claude.URL and sent[-1][1]['headers']['x-api-key'].startswith('sk-ant-') and c and c['episode_id'] == 'news-test-2' and float(c['usd']) == 0.006,
      'ключ в Студии — напрямую, перегружен — ещё попытка, расход записан', c)
seq = [R(401, {'error': {'message': 'invalid x-api-key'}})]
try:
    claude.call({'model': 'claude-opus-5-5'}, 'x', tries=3, wait=0)
    check(False, 'плохой ключ')
except claude.ClaudeError as e:
    check('invalid x-api-key' in str(e) and not seq, 'плохой ключ — сразу понятная ошибка, без повторов')
check('sk-ant' not in json.dumps(vault.info('anthropic', ws)), 'наружу ключ не отдаём')
vault.remove('anthropic', 'test', ws)

# ---------- правки живого К3 ----------
check((ROOT / 'studio' / 'app' / 'n8n_edits' / 'k3_2312.json').read_text('utf-8') == (ROOT / 'n8n' / 'К3_правки_23.12.json').read_text('utf-8'), 'файл правок в Студии = файл в репозитории')
w = copy.deepcopy(k3)
for x in E3:
    n8nedit._apply(w, x['node'], x['field'], x['new'] if isinstance(x['new'], str) else json.dumps(x['new'], ensure_ascii=False), x.get('old') or '')
C = w['connections']


def to(n, o=0):
    m = C.get(n, {}).get('main') or []
    return [y['node'] for y in (m[o] if len(m) > o else []) or []]


check(sorted(to('Конфиг')) == ['Пишу сценарий', 'Студия: сценарий'] and to('Студия: сценарий') == ['Пишет n8n?'] and to('Пишет n8n?', 0) == ['Режим']
      and to('Пишет n8n?', 1) == ['Разбор сценария', 'Память: есть лог?'], 'граф: Студия → развилка → прежний ход или доставка', C.get('Пишет n8n?'))
same = {n: c for n, c in C.items() if n not in ('Конфиг', 'Студия: сценарий', 'Пишет n8n?')}
check(same == {n: c for n, c in k3['connections'].items() if n != 'Конфиг'}, 'остальные связи не тронуты')
code = next(n for n in w['nodes'] if n['name'] == 'Разбор сценария')['parameters']['jsCode']
fl = jsnode.Flow()
got = fl.run('Разбор сценария', code, [{'ok': True, 'item': ok['item'], 'memory_text': 'м'}])
check(got == [ok['item']], 'готовое от Студии «Разбор сценария» отдаёт как есть — суфлёр, факты и запись выпуска идут прежними узлами')

print('ИТОГ:', 'всё хорошо' if not fails else 'ошибок: %d' % fails)
sys.exit(1 if fails else 0)
