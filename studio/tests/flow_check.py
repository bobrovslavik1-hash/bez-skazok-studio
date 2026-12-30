"""Движок процессов Студии (23.12, задача 80; studio/app/flow) — на Postgres и настоящем Node, сервисы подставные.
- графы в коде = снимок живых процессов n8n (кроме отличий, записанных в DIFF), все узлы и их настройки движок знает;
- ход: порядок веток, «первый элемент», память процесса, мягкие ошибки, под-процесс отдаёт все проходы, вебхук — последний;
- Студию убили посреди процесса (kill -9) — следующая продолжает с того же узла, сделанное второй раз не делается;
- загрузка на YouTube продолжается с того же байта, а не с начала; уже загруженное второй раз не грузится;
- расписание: пропущенные минуты догоняются один раз, пустые проверки в журнал не пишутся;
- перевод процесса с n8n на Студию и обратно: порядок «выключить там → включить здесь», любая неудача — всё как было;
- входы: лежат зашифрованными, наружу не выходят, без них перевести нельзя; бот — только с секретом Telegram;
- журнал, расходы и «Ход выпуска» видят запуски Студии вместе с запусками n8n.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/flow_check.py"""
import copy
import datetime as dt
import glob
import hashlib
import http.server
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, os.path.join(HERE, '..'))
CHILD = sys.argv[1] == '--child' if len(sys.argv) > 1 else False
PORT = int(os.environ.get('FLOW_TEST_PORT') or 0)
srv = None


# ---------- подставные сервисы ----------
class Mock(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    hits: list = []
    n8n: dict = {}
    up: dict = {}
    plan: dict = {}
    seen: dict = {}

    def _go(self):
        n = int(self.headers.get('Content-Length') or 0)
        u = urllib.parse.urlparse(self.path)
        q = dict(urllib.parse.parse_qsl(u.query))
        if '/google/up/' in u.path and Mock.plan.get('slow_upload'):        # загрузку оборвут посреди куска: считаем пришедшее
            got = b''
            while len(got) < n:
                b = self.rfile.read(min(65536, n - len(got)))
                if not b:
                    return
                got += b
                Mock.seen['bytes'] = Mock.seen.get('bytes', 0) + len(b)
                time.sleep(0.004)
            body = got
        else:
            body = self.rfile.read(n) if n else b''
        Mock.hits.append((self.command, u.path, q, dict(self.headers), body))
        code, out, head = self.answer(u.path, q, body)
        raw = out if isinstance(out, bytes) else json.dumps(out, ensure_ascii=False).encode()
        self.send_response(code)
        for k, v in dict({'Content-Type': 'application/json', 'Content-Length': str(len(raw))}, **(head or {})).items():
            self.send_header(k, v)
        try:
            self.end_headers()
            self.wfile.write(raw)
        except OSError:      # «Студию» убили, пока отвечали
            pass
    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = _go

    def log_message(self, *a):
        pass

    def answer(self, p, q, body):
        me = Mock
        if p.startswith('/n8n/'):
            x = p[len('/n8n/api/v1'):]
            if me.n8n.get('down'):
                return 503, {'message': 'down'}, None
            if x == '/workflows':
                return 200, {'data': [dict(w, id=i) for i, w in me.n8n['wf'].items()], 'nextCursor': None}, None
            m = re.fullmatch(r'/workflows/(\w+)(/activate|/deactivate)?', x)
            if m:
                w = me.n8n['wf'].get(m.group(1))
                if m.group(2):
                    if me.n8n.get('stuck'):
                        return 500, {'message': 'не вышло'}, None
                    w['active'] = m.group(2) == '/activate'
                return 200, dict(w, id=m.group(1)), None
            if x == '/executions':
                return 200, {'data': me.n8n.get('ex', []), 'nextCursor': None}, None
            if p.startswith('/n8n/webhook/'):
                return 200, {'by': 'n8n', 'got': json.loads(body or b'{}')}, None
            return 404, {}, None
        if p.startswith('/tg/bot'):
            if me.plan.get('tg_bad') and p.endswith('setWebhook'):
                return 400, {'ok': False, 'description': 'Bad Request: bad webhook'}, None
            if p.endswith('getWebhookInfo'):
                return 200, {'ok': True, 'result': {'url': me.plan.get('tg_url') or ''}}, None
            return 200, {'ok': True, 'result': {'message_id': 5}}, None
        if p == '/gtoken':
            return 200, {'access_token': 'gt', 'expires_in': 3599}, None
        if p == '/google/upload/youtube/v3/videos':
            i = str(len(me.up) + 1)
            me.up[i] = {'len': int(self.headers.get('X-Upload-Content-Length')), 'data': b'', 'meta': json.loads(body), 'done': False}
            return 200, b'', {'Location': f'http://127.0.0.1:{PORT}/google/up/{i}'}
        if p.startswith('/google/up/'):
            u = me.up[p.split('/')[-1]]
            r = self.headers.get('Content-Range') or ''
            if u['done']:
                return 200, {'id': 'vid' + p.split('/')[-1]}, None
            if r.startswith('bytes */'):
                return 308, b'', ({'Range': f'bytes=0-{len(u["data"]) - 1}'} if u['data'] else {})
            a, b = map(int, re.match(r'bytes (\d+)-(\d+)/', r).groups())
            assert a == len(u['data']), (a, len(u['data']))
            u['data'] += body
            if len(u['data']) >= u['len']:
                u['done'] = True
                return 200, {'id': 'vid' + p.split('/')[-1]}, None
            return 308, b'', {'Range': f'bytes=0-{len(u["data"]) - 1}'}
        if p == '/claude/v1/messages':
            time.sleep(me.plan.get('claude_s', 0))
            return 200, {'id': 'msg_' + str(len(me.hits)), 'model': 'claude-sonnet-5-6', 'content': [{'type': 'text', 'text': 'ок'}], 'usage': {'input_tokens': 1000, 'output_tokens': 500}}, None
        if p.startswith('/slow'):
            time.sleep(float(q.get('s') or 1))
            return 200, {'ok': True}, None
        if p.startswith('/err'):
            return 500, {'detail': 'сломано'}, None
        return 200, {'path': p, 'q': q}, None


if not CHILD:
    class S(http.server.ThreadingHTTPServer):
        daemon_threads = True
        allow_reuse_address = True
    srv = S(('127.0.0.1', 0), Mock)
    PORT = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
M = f'http://127.0.0.1:{PORT}'
os.environ.update(TELEGRAM_API=M + '/tg', GOOGLE_API=M + '/google', N8N_API_URL=M + '/n8n/api/v1', N8N_API_KEY='k', STUDIO_SECRET='test-secret', STUDIO_PUBLIC_URL='https://studio.example', WORKER_KEY='wk',
                  NO_PROXY='127.0.0.1', no_proxy='127.0.0.1', FLOW_CHUNK_MB=os.environ.get('FLOW_CHUNK_MB') or '1')

from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'), os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from app import backup, costs, logs, n8n  # noqa: E402
from app.flow import clock, engine, logins, nodes, plan, runs, store  # noqa: E402

store.ensure()
logins.TOKEN_URL = M + '/gtoken'
ws, fails = config.WORKSPACE, 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)[:900]) if extra != '' and not cond else ''), flush=True)
    fails += 0 if cond else 1


# ---------- маленькие процессы для проверок ----------
def N(name, kind, params=None, x=0, y=0, v=1, **k):
    return dict({'id': name, 'name': name, 'type': 'n8n-nodes-base.' + kind, 'typeVersion': v, 'position': [x, y], 'parameters': params or {}}, **k)


def G(fid, name, ns, links, **settings):
    con = {}
    for a, outs in links.items():
        outs = outs if isinstance(outs, list) and outs and isinstance(outs[0], list) else [outs if isinstance(outs, list) else [outs]]
        con[a] = {'main': [[{'node': b, 'type': 'main', 'index': 0} for b in o] for o in outs]}
    return {'id': fid, 'name': name, 'nodes': ns, 'connections': con, 'settings': dict({'timezone': 'Europe/Sofia'}, **settings)}


JS = lambda name, code, **k: N(name, 'code', {'jsCode': code}, v=2, **k)  # noqa: E731
HTTP = lambda name, url, **k: N(name, 'httpRequest', {'method': 'POST', 'url': url, 'sendBody': True, 'specifyBody': 'json', 'jsonBody': '={{ $json }}'}, v=4.4, **k)  # noqa: E731
SQL = lambda name, q, vals='', **k: N(name, 'postgres', {'operation': 'executeQuery', 'query': q, 'options': {'queryReplacement': vals} if vals else {}}, v=2.6, **k)  # noqa: E731
TR = N('Старт', 'webhook', {'path': 'test', 'httpMethod': 'POST', 'responseMode': 'lastNode'}, v=2)
SUB = N('Старт', 'executeWorkflowTrigger', {'inputSource': 'passthrough'}, v=1.2)
CALL = lambda name, wid, hold=True, **k: N(name, 'executeWorkflow', {'workflowId': {'__rl': True, 'mode': 'id', 'value': wid}, 'mode': 'once', 'options': {'waitForSubWorkflow': hold}}, v=1.3, **k)  # noqa: E731
T = {}
T['order'] = G('order', 'порядок', [TR, JS('А', "return [{json:{n:1}},{json:{n:2}}];", x=1), JS('Верх', 'return $input.all();', x=2, y=-5), JS('Низ', 'return $input.all();', x=2, y=5),
                                    JS('Конец', "return [{json:{first: $json.n, sel: $('А').item.json.n, run: $runIndex, items: $input.all().length}}];", x=3)], {'Старт': 'А', 'А': [['Низ', 'Верх']], 'Верх': 'Конец', 'Низ': 'Конец'})
T['shadow'] = G('shadow', 'имена', [TR, JS('А', "const items = $input.all(); const $x = 1; let item = 2; return [{json:{n: items.length + item}}];")], {'Старт': 'А'})
T['mem'] = G('mem', 'память', [TR, JS('А', "const s = $getWorkflowStaticData('global'); s.n = (s.n || 0) + 1; return [{json:{n: s.n}}];")], {'Старт': 'А'})
T['soft'] = G('soft', 'мягкие ошибки', [TR, JS('Два', "return [{json:{u:'/ok'}},{json:{u:'/err'}},{json:{}}];"), N('Сеть', 'httpRequest', {'url': '=' + M + "{{ $json.u.slice(0) }}", 'options': {}}, v=4.4, onError='continueErrorOutput'),
                                        JS('Хорошо', "return [{json:{good: $input.all().length}}];", y=-1), JS('Плохо', "return [{json:{bad: $input.all().map(i => i.json.error && (i.json.error.message || i.json.error))}}];", y=1)],
              {'Старт': 'Два', 'Два': 'Сеть', 'Сеть': [['Хорошо'], ['Плохо']]})
T['sub'] = G('sub', 'под-процесс', [SUB, N('Развилка', 'if', {'conditions': {'options': {'caseSensitive': True, 'leftValue': '', 'typeValidation': 'loose', 'version': 2}, 'combinator': 'and', 'conditions': [
    {'id': '1', 'leftValue': '={{ $json.n }}', 'rightValue': 2, 'operator': {'type': 'number', 'operation': 'gt'}}]}}, v=2.3), JS('Итог', "return $input.all().map(i => ({json:{n: i.json.n, run: $runIndex}}));")], {'Старт': 'Развилка', 'Развилка': [['Итог'], ['Итог']]})
T['par'] = G('par', 'родитель', [TR, JS('Три', "return [1,2,3,4].map(n => ({json:{n}}));"), CALL('Зову', 'sub'), JS('Всё', "return [{json:{got: $input.all().map(i => i.json.n + ':' + i.json.run)}}];")], {'Старт': 'Три', 'Три': 'Зову', 'Зову': 'Всё'})
T['fail'] = G('fail', 'падает', [TR, JS('Бум', "throw new Error('бум')")], {'Старт': 'Бум'}, errorWorkflow='onerr')
T['onerr'] = G('onerr', 'обработчик', [N('Сбой', 'errorTrigger'), SQL('Записать', "INSERT INTO studio_outbox (text, kind) VALUES ($1, 'flow_test')", "={{ [ $json.workflow.name + ' · ' + $json.execution.error.node.name + ' · ' + $json.execution.error.message + ' · ' + $json.execution.url ] }}")], {'Сбой': 'Записать'})
# для «убили посреди»: каждый шаг оставляет след снаружи
T['kill'] = G('kill', 'живучий', [TR, HTTP('Шаг 1', M + '/step/1'), CALL('Дочерний', 'killsub'), HTTP('Шаг 3', M + '/step/3'), JS('Итог', "return [{json:{one: $('Шаг 1').first().json.path, sub: $('Дочерний').first().json.path, run: $execution.id}}];")],
              {'Старт': 'Шаг 1', 'Шаг 1': 'Дочерний', 'Дочерний': 'Шаг 3', 'Шаг 3': 'Итог'})
T['killsub'] = G('killsub', 'дочерний', [SUB, HTTP('Дитя 1', M + '/sub/1'), HTTP('Долго', M + '/slow?s=3'), HTTP('Дитя 2', M + '/sub/2')], {'Старт': 'Дитя 1', 'Дитя 1': 'Долго', 'Долго': 'Дитя 2'})
YTC = {'youTubeOAuth2Api': {'id': 'ytTEST', 'name': 'YouTube тест'}}
T['yt'] = G('yt', 'загрузка', [TR, N('Файл', 'readWriteFile', {'operation': 'read', 'fileSelector': '={{ $json.body.path }}'}), N('На YouTube', 'youTube', {
    'resource': 'video', 'operation': 'upload', 'title': 'Тест', 'regionCode': 'US', 'categoryId': '25', 'binaryProperty': 'data', 'options': {'privacyStatus': 'private', 'tags': 'а,б'}}, credentials=YTC), HTTP('После', M + '/after')],
              {'Старт': 'Файл', 'Файл': 'На YouTube', 'На YouTube': 'После'})
T['tick'] = G('tick', 'по часам', [N('Часы', 'scheduleTrigger', {'rule': {'interval': [{'field': 'cronExpression', 'expression': '*/2 * * * *'}]}}, v=1.3), SQL('Есть работа?', "SELECT count(*)::int AS n FROM studio_outbox WHERE kind = 'tick_job'"),
                                   N('Да', 'if', {'conditions': {'options': {'caseSensitive': True, 'leftValue': '', 'typeValidation': 'loose', 'version': 2}, 'combinator': 'and', 'conditions': [{'id': '1', 'leftValue': '={{ $json.n }}', 'rightValue': 0, 'operator': {'type': 'number', 'operation': 'gt'}}]}}, v=2.3),
                                   HTTP('Сделать', M + '/tick')], {'Часы': 'Есть работа?', 'Есть работа?': 'Да', 'Да': [['Сделать'], []]})
T['cl'] = G('cl', 'с Claude', [TR, N('Claude', 'httpRequest', {'method': 'POST', 'url': M + '/claude/v1/messages?for=api.anthropic.com', 'authentication': 'predefinedCredentialType', 'nodeCredentialType': 'anthropicApi', 'sendBody': True, 'specifyBody': 'json',
                                                               'jsonBody': "={{ { episode_id: $json.body.episode_id, model: 'x' } }}"}, v=4.4, credentials={'anthropicApi': {'id': 'clTEST', 'name': 'Claude тест'}}), HTTP('Дальше', M + '/next')], {'Старт': 'Claude', 'Claude': 'Дальше'})
runs.flows()
runs._flows.update({k: engine.Flow(copy.deepcopy(g)) for k, g in T.items()})


def turn(fid, on=True):
    store.set_state(fid, on, 'тест')
    runs._forget()


def go(fid, body=None, timeout=60):
    f = runs.flows()[fid]
    r = runs.launch(f, 'webhook', f.find('webhook')[0], [{'json': {'body': body or {}}}])
    r.thread.join(timeout)
    return r


def paths(prefix):
    return [h[1] for h in list(Mock.hits) if h[1].startswith(prefix)]


if CHILD:        # «Студия», которую убьют посреди процесса
    threading.Thread(target=runs._beat, daemon=True).start()
    go(sys.argv[2], json.loads(sys.argv[3]) if len(sys.argv) > 3 else {}, 120)
    sys.exit(0)

for t in ('studio_flow_runs', 'studio_flow_nodes', 'studio_flow_state', 'studio_outbox', 'studio_costs', 'studio_scan'):
    db.x(f'TRUNCATE {t} CASCADE')
db.x("DELETE FROM studio_settings WHERE key LIKE 'key:login:%%' OR key LIKE 'flow:%%'")

# ---------- 1. графы = живые процессы, всё в них движок знает ----------
DIFF = {'kp9CvIgXSqh4ADTH': 'ветка со старой Google-таблицей убрана: о молчащих источниках сообщает Студия (alerts.py)'}
EDITS = ['k2_2612.json', 'k4_2312.json', 'k3_2312.json', 'k5_2612.json', 'tg_2612.json', 'look_2812.json', 'topic_2812.json', 'k3_3012c.json', 'k3_3012d.json', 'k3_0401.json']   # правки файлом, внесённые в графы кода (n8n/tools/to_flow.py --edit), а не в n8n: задача 79. k5_2312, k5_2512 и k3_2512 внесены и в n8n 25.12, hop_2712 — 27.12, k3_2912, k3_3012, k3_3012b, k5_3012, k6_3012, k6_3012b и k8k_3012 — 30.12
# 30.12 снимки К3, К5 и К6 свежие: всё, что внесено в n8n с 25.12, в них уже есть. Поверх такого снимка кладём только то, чего в n8n нет
IN_LIVE = {'3EI9DdyKU9o7XyfK': ('k3_2312.json', 'k3_3012c.json', 'k3_3012d.json', 'k3_0401.json'), 'AZq1S2T4y61hvIFi': (), 'C8kXFSVvCkAlO0lt': ()}
live = {}
for p in glob.glob(os.path.join(ROOT, 'n8n', 'живые', '*.json')):
    g = json.loads(open(p, encoding='utf-8').read().replace(runs.OLD_HOME, config.PUBLIC_URL))      # 25.12: Студия сама ставит нынешний адрес вместо записанного в узлах
    live[g['id']] = g
mine = {k: f for k, f in runs.flows().items() if k not in T}
from app import n8nedit  # noqa: E402
want = copy.deepcopy(live)
for fn in EDITS:
    for x in json.load(open(os.path.join(HERE, '..', 'app', 'n8n_edits', fn), encoding='utf-8')).values():
        for e in (x.get('edits') or []) if isinstance(x, dict) and fn in IN_LIVE.get(x.get('id'), EDITS) else []:
            n8nedit._apply(want[x['id']], e['node'], e['field'], e['new'] if isinstance(e.get('new'), str) else json.dumps(e.get('new'), ensure_ascii=False), e.get('old') or '')
check(set(live) - set(mine) == set(plan.LEFT) and not set(mine) - set(live), 'все процессы студии есть в коде, кроме ненужных движку (%d)' % len(mine), (set(live) ^ set(mine)))
bad = [f.name for k, f in mine.items() if k not in DIFF and runs._norm(f.raw) != runs._norm(want[k])]
check(not bad, 'графы в коде = снимок живых процессов n8n/живые + правки файлом', bad)
txt = json.dumps([f.raw for f in mine.values()], ensure_ascii=False)
check(runs.OLD_HOME not in txt and txt.count(config.PUBLIC_URL) >= 3, 'переехали на другой адрес — ссылки на Студию в сообщениях бота новые')
a, b = runs._norm(mine['kp9CvIgXSqh4ADTH'].raw), runs._norm(want['kp9CvIgXSqh4ADTH'])
check(all(a['nodes'][x] == b['nodes'][x] for x in a['nodes']) and set(b['nodes']) - set(a['nodes']) == {'Направления', 'Источники', 'Последние материалы', 'Молчащие ленты', 'Есть молчащие?', 'Сообщить: ленты'}, 'Уборка: убрана только ветка с Google-таблицей')
check(runs.origin() == {k: runs.print_of(live[k]) for k in mine}, 'origin.json: отпечатки — от снимка n8n/живые (python3 n8n/tools/to_flow.py --origin)', [k for k in mine if runs.origin().get(k) != runs.print_of(live[k])])
check(set(plan.META) | set(plan.SUBS) == set(mine) and not set(plan.META) & set(plan.SUBS), 'в списке для людей — каждый процесс, ровно один раз', set(mine) ^ (set(plan.META) | set(plan.SUBS)))
unknown = [(f.name, n['name'], n['type']) for f in mine.values() for n in f.nodes.values() if n['type'].split('.')[-1] not in nodes.TYPES and n['type'].split('.')[-1] not in nodes.TRIGGERS]
check(not unknown, 'все виды узлов движок умеет', unknown)
KNOWN = {   # настройки узлов, которые движок учитывает (или на работу не влияют). Появилась новая — сначала научить движок, потом дописать сюда
    'httpRequest': r'authentication|nodeCredentialType|genericAuthType|method|url|send(Body|Query|Headers)|specifyBody|jsonBody|contentType|inputDataFieldName|(query|header)Parameters\.parameters\[\]\.(name|value)|'
                   r'options\.(timeout|batching\.batch\.(batchSize|batchInterval)|redirect\.redirect\.(followRedirects|maxRedirects)|response\.response\.(fullResponse|neverError|responseFormat|outputPropertyName))',
    'code': r'jsCode|mode', 'postgres': r'operation|query|options\.queryReplacement', 'wait': r'amount|unit', 'stopAndError': r'errorMessage',
    'if': r'conditions\..*', 'filter': r'conditions\..*', 'switch': r'rules\.values\[\]\.(conditions\..*|outputKey|renameOutput)|options\.(fallbackOutput|renameFallbackOutput|allMatchingOutputs)',
    'set': r'mode|assignments\.assignments\[\]\.(id|name|type|value)', 'executeWorkflow': r'mode|workflowId\..*|workflowInputs\..*|options\.waitForSubWorkflow',
    'telegram': r'resource|operation|chatId|text|fileId|queryId|binaryData|binaryPropertyName|replyMarkup|inlineKeyboard\..*|additionalFields\.(appendAttribution|caption|disable_notification|disable_web_page_preview|fileName|parse_mode|reply_to_message_id|text)',
    'youTube': r'resource|operation|title|regionCode|categoryId|binaryProperty|options\.(defaultLanguage|description|privacyStatus|selfDeclaredMadeForKids|tags)', 'openAi': r'resource|operation|options\.language',
    'readWriteFile': r'operation|fileSelector', 'convertToFile': r'operation|mode|sourceProperty|binaryPropertyName|options\.(fileName|format)', 'n8n': r'resource|operation|returnAll',
    'scheduleTrigger': r'rule\.interval\[\]\.(field|expression|minutesInterval)', 'webhook': r'path|httpMethod|authentication|responseMode', 'telegramTrigger': r'updates\[\]', 'executeWorkflowTrigger': r'inputSource'}


# пустой ответ базы: n8n останавливает процесс, только если запрос — SELECT (правило узла Postgres 2.49.5; ответы n8n — в fixtures/flow_select.json)
sel = json.load(open(os.path.join(HERE, 'fixtures', 'flow_select.json'), encoding='utf-8'))
q = {f.id + '|' + n['name']: n['parameters']['query'].lstrip('=') for f in mine.values() for n in f.nodes.values() if n['type'].endswith('.postgres')}
bad = [k for k, v in q.items() if k in sel and nodes.select_only(v) != sel[k]]
check(not bad and len(set(q) & set(sel)) >= 60, 'пустой ответ базы — «дальше не идём» там же, где в n8n (запросов %d)' % len(set(q) & set(sel)), bad)
check([nodes.select_only(x) for x in ("-- а; б\nSELECT 1", "WITH a AS (INSERT INTO b VALUES (1) RETURNING *) SELECT * FROM a", "SELECT ';update'", "WITH a AS (SELECT 1) UPDATE b SET c = 1", "SELECT 1; DELETE FROM a", "SELECT $$ ; delete $$")]
      == [True, True, True, False, False, True], 'SELECT узнаём сквозь комментарии, строки и WITH')


def leaves(v, at=''):
    if isinstance(v, dict):
        return [x for k, y in v.items() for x in leaves(y, f'{at}.{k}' if at else k)]
    if isinstance(v, list):
        return [x for y in v for x in leaves(y, at + '[]')]
    return [at]


odd = sorted({(n['type'].split('.')[-1], p) for f in mine.values() for n in f.nodes.values() for p in leaves(n['parameters']) if not re.fullmatch(KNOWN.get(n['type'].split('.')[-1], ''), p)})
check(not odd, 'все настройки узлов движок знает', odd[:12])
conds = [v for f in mine.values() for n in f.nodes.values() for v in [n['parameters'].get('conditions')] + [r['conditions'] for r in (n['parameters'].get('rules') or {}).get('values') or []] if isinstance(v, dict)]
ops = {c['operator']['type'] + ':' + c['operator']['operation'] for v in conds for c in v['conditions']}
bad = []
for o in ops:
    k, op = o.split(':')
    try:
        nodes.passes({'combinator': 'and', 'options': {'version': 2, 'typeValidation': 'loose', 'caseSensitive': True}, 'conditions': [{'leftValue': 1 if k == 'number' else True if k == 'boolean' else 'a', 'rightValue': 1 if k == 'number' else 'a', 'operator': {'type': k, 'operation': op}}]})
    except Exception as e:  # noqa
        bad.append((o, repr(e)))
check(not bad and len(ops) > 5, 'все сравнения в условиях движок знает (%d)' % len(ops), bad)
bad = []
for f in mine.values():
    for t in f.find('scheduleTrigger'):
        try:
            assert [clock.human(e) for e in clock.crons(f.nodes[t])]
        except Exception as e:  # noqa
            bad.append((f.name, repr(e)))
check(not bad, 'все расписания движок понимает', bad)

# ---------- 2. ход ----------
logins.put('ytTEST', 'YouTube тест', 'youTubeOAuth2Api', {'clientId': 'c', 'clientSecret': 'TOPSEKRET-1', 'oauthTokenData': {'refresh_token': 'TOPSEKRET-2'}})
logins.put('clTEST', 'Claude тест', 'anthropicApi', {'apiKey': 'TOPSEKRET-3'})
r = go('order')
seq = [n['node'] for n in store.nodes_of(r.id)]
check(seq == ['Старт', 'А', 'Верх', 'Конец', 'Низ', 'Конец'], 'ветки — сверху вниз, каждая до конца', seq)
check(r.result[0][0]['json'] == {'first': 1, 'sel': 1, 'run': 1, 'items': 2}, '«один раз на все»: $json и .item — от первого элемента; вебхук отвечает последним проходом', r.result)
check(go('shadow').result[0][0]['json'] == {'n': 3}, 'код узла вправе объявлять свои items и item')
check([go('mem').result[0][0]['json']['n'] for _ in range(3)] == [1, 2, 3], 'память процесса между запусками')
r = go('soft')
x = {n['node']: n['out'] for n in store.nodes_of(r.id)}
check(x['Хорошо'][0][0]['json'] == {'good': 2} and len(x['Плохо'][0][0]['json']['bad']) == 1 and x['Плохо'][0][0]['json']['bad'][0].startswith('500 - '), 'ошибка одного элемента — отдельным выходом, остальные идут', x.get('Плохо'))
r = go('par')
check(r.result[0][0]['json']['got'] == ['1:0', '2:0', '3:1', '4:1'], 'под-процесс отдаёт родителю все проходы последнего узла', r.result)
r = go('fail')
time.sleep(0.8)
t = (db.q1("SELECT text FROM studio_outbox WHERE kind = 'flow_test'") or {}).get('text')
check(isinstance(r.failed, engine.NodeFail) and t == f'падает · Бум · бум [line 1] · https://studio.example/#/logs?run={r.id}', 'сбой → обработчик процесса, со ссылкой на запуск в Студии', t)
check(store.run_row(r.id)['status'] == 'error', 'запуск с ошибкой остаётся в журнале')

# ---------- 3. Студию убили посреди процесса ----------
runs.STALE_S = 0


def killed(fid, when, body=None, env=None):
    p = subprocess.Popen([sys.executable, os.path.abspath(__file__), '--child', fid, json.dumps(body or {})], env=dict(os.environ, FLOW_TEST_PORT=str(PORT), STUDIO_DB_DSN=config.DB_DSN, **(env or {})))
    t = time.time()
    while not when() and time.time() - t < 40:
        time.sleep(0.02)
    os.kill(p.pid, signal.SIGKILL)
    p.wait()
    return when()


def finish(fid, timeout=40):
    t = time.time()
    while time.time() - t < timeout:
        runs.adopt()
        r = db.q1('SELECT * FROM studio_flow_runs WHERE flow_id = %s AND parent_id IS NULL ORDER BY id DESC LIMIT 1', (fid,))
        if r['status'] != 'running':
            return r
        time.sleep(0.1)
    return r


Mock.hits.clear()
ok = killed('kill', lambda: '/slow' in ''.join(paths('/slow')))
row = db.q1("SELECT * FROM studio_flow_runs WHERE flow_id = 'kill'")
check(ok and row['status'] == 'running' and row['node'] == 'Дочерний', 'Студия убита, запуск остался незаконченным на своём узле', row and row['node'])
r = finish('kill')
seen = [p for p in paths('/') if p.startswith(('/step', '/sub'))]
check(r['status'] == 'success' and r['resumes'] == 1, 'новая Студия довела процесс до конца', r['status'])
check(seen == ['/step/1', '/sub/1', '/sub/2', '/step/3'], 'сделанное второй раз не сделано, дочерний продолжил со своего места', seen)
check(db.q1("SELECT count(*)::int AS n FROM studio_flow_runs WHERE flow_id = 'killsub'")['n'] == 1, 'дочерний запуск — тот же, а не новый')
last = store.nodes_of(r['id'])[-1]['out'][0][0]['json']
check(last == {'one': '/step/1', 'sub': '/sub/2', 'run': str(r['id'])}, 'после продолжения узлы видят данные прошлых шагов', last)

path = '/tmp/flow_check_video.mp4'
data = os.urandom(1024) * 1024 * 5         # 5 МБ, кусками по 1 МБ
with open(path, 'wb') as f:
    f.write(data)
Mock.plan['slow_upload'] = True
ok = killed('yt', lambda: bool(Mock.up) and len(Mock.up['1']['data']) >= 2 * 2 ** 20, {'path': path})
got = len(Mock.up['1']['data'])
Mock.plan.clear()
Mock.seen.clear()
r = finish('yt')
u = Mock.up['1']
check(ok and r['status'] == 'success' and len(Mock.up) == 1 and hashlib.md5(u['data']).digest() == hashlib.md5(data).digest(), 'YouTube: загрузка продолжена (%d из %d МБ уже было), файл целый, ролик один' % (got // 2 ** 20, len(data) // 2 ** 20), (r['status'], len(Mock.up)))
out = {n['node']: n['out'] for n in store.nodes_of(r['id'])}
check(out['На YouTube'][0][0]['json'] == {'uploadId': 'vid1'} and u['meta']['snippet']['tags'] == ['а', 'б'] and u['meta']['status']['privacyStatus'] == 'private', 'ответ и данные ролика — как у n8n', out['На YouTube'])
# ролик уже загружен, а записать это не успели — второй раз не грузим
rid = r['id']
db.x("DELETE FROM studio_flow_nodes WHERE run_id = %s AND node IN ('На YouTube', 'После')", (rid,))
db.x("UPDATE studio_flow_runs SET status = 'running', owner = 'старая', stack = %s WHERE id = %s", (json.dumps([['На YouTube', {'node': 'Файл', 'output': 0, 'run': 0}]]), rid))
r = finish('yt')
check(r['status'] == 'success' and len(Mock.up) == 1, 'ролик уже был на YouTube — второй раз не загружен', len(Mock.up))
db.x("UPDATE studio_flow_runs SET status = 'running', owner = 'старая', resumes = %s, stack = %s WHERE id = %s", (engine.MAX_RESUMES, json.dumps([['После', {'node': 'На YouTube', 'output': 0, 'run': 0}]]), rid))
r = finish('yt')
check(r['status'] == 'crashed', 'запуск, который роняет Студию раз за разом, не гоняем по кругу', r['status'])

# ---------- 4. расписание ----------
turn('tick')
Mock.hits.clear()
db.x("DELETE FROM studio_flow_runs WHERE flow_id = 'tick'")
base = dt.datetime(2026, 12, 23, 10, 0, tzinfo=dt.timezone.utc)


def quiet():
    t = time.time()
    while runs._live and time.time() - t < 20:
        time.sleep(0.02)


fired = [len(runs.tick(base + dt.timedelta(minutes=k))) for k in range(4)]
quiet()
check(fired == [1, 0, 1, 0], 'каждые 2 минуты — по часам', fired)
check(db.q1("SELECT count(*)::int AS n FROM studio_flow_runs WHERE flow_id = 'tick'")['n'] == 0 and store.state('tick')['ticks'] == 2, 'пустые проверки в журнал не пишутся, отметка «проверял» есть')
db.x("INSERT INTO studio_outbox (text, kind) VALUES ('x', 'tick_job')")
fired = runs.tick(base + dt.timedelta(minutes=9), 8)
quiet()
check(len(fired) == 1 and len(paths('/tick')) == 1, 'после простоя пропущенное догоняется один раз', fired)
check(db.q1("SELECT status FROM studio_flow_runs WHERE flow_id = 'tick'")['status'] == 'success', 'проверка, которая что-то сделала, в журнале есть')
turn('tick', False)
check(runs.tick(base) == [], 'процесс ведёт n8n — Студия его не запускает')

# ---------- 5. вопросы Студии: движок или n8n ----------
r = runs.post('/webhook/studio-claude', {'a': 1}, 10)
check(r.status_code == 200 and r.json() == {'by': 'n8n', 'got': {'a': 1}}, 'процесс ведёт n8n — вопрос уходит туда', r.text[:200])
turn('order')
runs._flows['order'].nodes['Старт']['parameters']['path'] = 'studio-order'
r = runs.post('/webhook/studio-order', {'a': 1}, 20)
check(r.status_code == 200 and r.json()['items'] == 2, 'процесс ведёт Студия — ответ последнего узла', r.text[:200])
turn('fail')
runs._flows['fail'].nodes['Старт']['parameters']['path'] = 'studio-fail'
check(runs.post('/webhook/studio-fail', {}, 20).status_code == 500, 'процесс упал — 500, как у n8n')
for f in ('order', 'fail'):
    turn(f, False)

# ---------- 6. перевод процесса ----------
NOTE, BOT = 'ebYyKz1YbyYeV4ir', 'Cg95IoXRHtX0gl9w'
Mock.n8n = {'wf': {k: dict(copy.deepcopy(g), active=True, staticData={'global': {'x': 7}} if k == NOTE else None) for k, g in live.items()}}


def refuse(fid, to=True):
    try:
        runs.switch(fid, to, 'тест')
    except ValueError as e:
        return str(e)
    return ''


e = refuse(NOTE)
check('нет входов: Telegram — Продюсер' in e and Mock.n8n['wf'][NOTE]['active'] and not runs.on(NOTE), 'без входов перевести нельзя, n8n не тронут', e)
need = logins.needed(mine)
check(not any('ключ сервера монтажа' in x['name'] or x['type'] in logins.OWN for x in need.values()) and len(need) >= 10, 'ключ сервера монтажа и база — свои, переносить не надо (входов: %d)' % len(need))
logins.want('тест')
FULL = {'anthropicApi': {'apiKey': 'TOPSEKRET-a'}, 'telegramApi': {'accessToken': '1:TOPSEKRET-t'}, 'openAiApi': {'apiKey': 'TOPSEKRET-o'}, 'httpHeaderAuth': {'name': 'Authorization', 'value': 'TOPSEKRET-h'}, 'httpQueryAuth': {'name': 'key', 'value': 'TOPSEKRET-q'}}
dump = [{'id': i, 'name': x['name'], 'type': x['type'], 'data': FULL.get(x['type']) or {'clientId': 'c', 'clientSecret': 'TOPSEKRET-s', 'oauthTokenData': {'refresh_token': 'TOPSEKRET-r'}}} for i, x in need.items()]
one = dump[0]
rep = logins.take([dict(one, data='U2FsdGVkX1…зашифровано')] + dump[1:] + [{'id': 'чужой', 'name': 'Mario', 'type': 'telegramApi', 'data': {'accessToken': 'TOPSEKRET-чужой'}}])
check(rep['bad'] == [one['name']] and rep['missing'] == [one['name']] and rep['other'] == 1 and len(rep['taken']) == len(need) - 1, 'взяты только нужные; нерасшифрованный — отказ с именем', rep)
rep = logins.take([one])
check(not rep['missing'] and db.get_setting(logins.WANT, None) is None, 'все входы на месте, отметка «перенести» снята')
raw = ''.join(str(r) for r in db.q("SELECT key, value::text FROM studio_settings")) + json.dumps(runs.listing(), ensure_ascii=False, default=str) + json.dumps(logins.status(), ensure_ascii=False, default=str) + \
    ''.join(str(r) for r in db.q('SELECT detail::text FROM studio_audit'))
check('TOPSEKRET' not in raw and 'чужой' not in raw, 'в базе — только зашифрованное, в ответах экрана и журнале — ничего')
with_logins = backup.export_gz()[0] if isinstance(backup.export_gz(), tuple) else backup.export_gz()
import gzip  # noqa: E402
txt = gzip.decompress(with_logins if isinstance(with_logins, bytes) else with_logins['gz']).decode()
check('key:login' not in txt and '"studio_flow_state"' in txt and '"studio_flow_nodes": [' not in txt, 'в копии базы входов нет, «кто ведёт» — есть')

c = runs.switch(NOTE, True, 'тест')
check(c['studio'] and runs.on(NOTE) and not Mock.n8n['wf'][NOTE]['active'] and store.stat_get(NOTE) == {'global': {'x': 7}}, 'переведён: n8n выключил, Студия ведёт, память процесса перенесена')
Mock.n8n['stuck'] = True
e = refuse(NOTE, False)
check('оставил у Студии' in e and runs.on(NOTE), 'n8n не включил — процесс остаётся у Студии', e)
Mock.n8n['stuck'] = False
runs.switch(NOTE, False, 'тест')
check(Mock.n8n['wf'][NOTE]['active'] and not runs.on(NOTE), 'вернул в n8n: там включён, здесь выключен')
Mock.n8n['wf'][NOTE]['nodes'][1]['parameters']['rule'] = {'interval': [{'field': 'minutes', 'minutesInterval': 7}]} if Mock.n8n['wf'][NOTE]['nodes'][1]['type'].endswith('scheduleTrigger') else {'новое': 1}
e = refuse(NOTE)
check('меняли после снимка' in e and Mock.n8n['wf'][NOTE]['active'], 'в n8n что-то поправили после снимка — не переводим, правка не потеряется', e)
Mock.n8n['wf'][NOTE] = dict(copy.deepcopy(live[NOTE]), active=True)
K7, VIEWS, EARLY = 'kp9CvIgXSqh4ADTH', 'Ap1dkyGC7V8tSNRu', 'DHw51MX7j19PgNND'
c = runs.switch(K7, True, 'тест')
check(c['studio'] and c['ahead'] and not runs.card(NOTE)['ahead'], 'граф поправили в коде, в n8n всё та же версия — перевести можно; экран знает, что в n8n старее', c)
Mock.n8n['wf'][VIEWS]['nodes'] = Mock.n8n['wf'][VIEWS]['nodes'][1:] + [dict(live[VIEWS]['nodes'][0], name='Новый узел', type='n8n-nodes-base.code')]
r = runs.switch_many([EARLY, VIEWS, 'нет такого'], True, 'тест')
check(len(r['done']) == 1 and [x['title'] for x in r['bad']] == ['Просмотры', 'нет такого'] and runs.on(EARLY) and not runs.on(VIEWS), '«Перевести все»: что можно — переведено, остальное — с причиной', r)
Mock.n8n['wf'][VIEWS] = dict(copy.deepcopy(live[VIEWS]), active=True)
r = runs.switch_many([K7, EARLY], False, 'тест')
check(len(r['done']) == 2 and not r['bad'] and not runs.any_on() and all(Mock.n8n['wf'][x]['active'] for x in (K7, EARLY)), '«Вернуть всё в n8n»', r)
Mock.plan['tg_bad'] = True
e = refuse(BOT)
check('Вернул в n8n' in e and Mock.n8n['wf'][BOT]['active'] and not runs.on(BOT), 'Telegram не принял адрес — бот вернулся в n8n', e)
Mock.plan.clear()
db.x("INSERT INTO k_episodes (id, direction_id, status, updated_at) VALUES ('flow-busy', 'news', 'rendering', now()) ON CONFLICT (id) DO UPDATE SET status = 'rendering', updated_at = now()")
e = refuse(BOT)
check('идёт выпуск flow-busy' in e, 'идёт монтаж — бота, публикацию и монтаж не переводим', e)
db.x("DELETE FROM k_episodes WHERE id = 'flow-busy'")
Mock.hits.clear()
runs.switch(BOT, True, 'тест')
h = next(json.loads(h[4]) for h in Mock.hits if h[1].endswith('/setWebhook'))
check(h['url'] == f'https://studio.example/tg/{BOT}' and h['secret_token'] == runs.tg_secret(BOT) and set(h['allowed_updates']) == {'message', 'callback_query'}, 'бот: Telegram шлёт в Студию, с секретом', h)

Mock.hits.clear()
Mock.plan['tg_url'] = f'https://studio.example/tg/{BOT}'
check(runs.tg_check() == [] and not any(h[1].endswith('/setWebhook') for h in Mock.hits), 'бот на месте — ничего не трогаем')
Mock.plan['tg_url'] = 'https://старый.адрес/tg/1'
check(len(runs.tg_check()) == 1 and json.loads(next(h[4] for h in Mock.hits if h[1].endswith('/setWebhook')))['url'] == f'https://studio.example/tg/{BOT}', 'Telegram шлёт не сюда (сменился адрес сервера) — Студия подключает бота заново')

# ---------- 7. бот: чужое — мимо ----------
msg = {'update_id': 71, 'message': {'message_id': 1, 'from': {'id': 5}, 'chat': {'id': 5, 'type': 'private'}, 'date': 1, 'text': '/news 30'}}
check(runs.tg_update(BOT, 'не тот', msg) is False and runs.tg_update('нет', runs.tg_secret(BOT), msg) is False, 'без секрета Telegram — отказ')
Mock.hits.clear()
check(runs.tg_update(BOT, runs.tg_secret(BOT), msg) is True, 'с секретом — принято')
runs.tg_update(BOT, runs.tg_secret(BOT), msg)
quiet()
n = db.q1("SELECT count(*)::int AS n FROM studio_flow_runs WHERE flow_id = %s", (BOT,))['n']
check(n == 1 and not paths('/tg/'), 'повтор того же сообщения не выполняется; чужому человеку бот не отвечает', n)
Mock.n8n['wf'][BOT]['active'] = True
g = runs.guard_twice()
check(g and not runs.on(BOT) and db.q1("SELECT 1 AS x FROM studio_outbox WHERE kind = 'flow'"), 'процесс включили в n8n руками — Студия уступает и сообщает', g)

# ---------- 8. расходы, журнал, «Ход выпуска» ----------
r = go('cl', {'episode_id': 'news-cost'})
n1, n2 = costs.scan_workflow('cl', 'с Claude', own=True), costs.scan_workflow('cl', 'с Claude', own=True)
c = db.q('SELECT * FROM studio_costs')
check((n1, n2) == (1, 0) and len(c) == 1 and c[0]['execution_id'] == str(r.id) and float(c[0]['usd']) == costs.usd('claude-sonnet-5-6', 1000, 500), 'расход Claude в запуске Студии посчитан один раз', c)
now = dt.datetime.now(dt.timezone.utc)
iso = lambda m: (now - dt.timedelta(minutes=m)).strftime('%Y-%m-%dT%H:%M:%S.000Z')  # noqa: E731
Mock.n8n['ex'] = [{'id': '900', 'status': 'success', 'mode': 'webhook', 'startedAt': iso(-1), 'stoppedAt': iso(-2), 'workflowId': NOTE}, {'id': '899', 'status': 'success', 'mode': 'webhook', 'startedAt': iso(600), 'stoppedAt': iso(599), 'workflowId': NOTE}]
L = logs.list_runs(limit=50, view='all')['runs']
check(L[0]['id'] == '900' and L[-1]['id'] == '899' and any(x.get('by') == 'studio' for x in L) and [x['started_at'] for x in L] == sorted([x['started_at'] for x in L], reverse=True), 'журнал: запуски n8n и Студии одним списком, новые сверху', [x['id'] for x in L][:5])
d = logs.run_details(str(r.id), samples=True)
check(d['workflow'] == 'с Claude' and d['by'] == 'studio' and 'n8n_link' not in d and [x['node'] for x in d['nodes']] == ['Старт', 'Claude', 'Дальше'], 'подробности запуска Студии — в том же виде', d)
Mock.n8n['down'] = True
try:
    n8n.executions()
    e = ''
except n8n.N8nError as x:
    e = str(x)
turn('order')
L = n8n.executions(limit=5)['data']
check('503' in e and L and all(x['by'] == 'studio' for x in L), 'n8n лежит: пока всё ведёт он — ошибка как раньше; часть у Студии — её запуски видны', e)
Mock.n8n['down'] = False
turn('order', False)
seen, cur = [], None
for _ in range(40):
    p = n8n.executions(limit=3, cursor=cur, own=True)
    seen += [x['id'] for x in p['data']]
    cur = p['nextCursor']
    if not cur:
        break
total = db.q1('SELECT count(*)::int AS n FROM studio_flow_runs')['n']
check(len(seen) == len(set(seen)) == total, 'журнал листается до конца без повторов', (len(seen), total))

# ---------- 9. выключение и «не прерывать» ----------
Mock.plan['claude_s'] = 2
f = runs.flows()['cl']
r = runs.launch(f, 'webhook', 'Старт', [{'json': {'body': {}}}])
time.sleep(0.7)
check(runs.holding() == ['с Claude: Claude'], 'пока ждём Claude — «не прерывать»', runs.holding())
runs.shutdown(wait=6)
row = store.run_row(r.id)
check(r.result is None and row['status'] == 'running', 'выключение: запуск не считается сбоем — продолжит следующая Студия', row['status'])
check([n['node'] for n in store.nodes_of(r.id)] == ['Старт', 'Claude'], 'узел, который вот-вот заканчивал, успел записать ответ — второй раз не заплатим')
print('итог: ошибок', fails)
os._exit(1 if fails else 0)
