"""Двойник: один и тот же процесс на одних и тех же подставных сервисах — в настоящем n8n 2.49.5 и в движке Студии. Сравниваем:
что ушло наружу (запросы), что стало в базе, выход каждого узла. Процессы — из studio/app/flow/graphs, рабочий сервер не нужен.

    python3 n8n/tests/twin/t_montage.py [часть имени сценария]      # лог: «ок» или «РАЗНИЦА» с перечнем
Нужны n8n 2.49.5 (lab.py), Postgres (PGHOST/PGPORT/PGUSER), Node и зависимости Студии. В CI не гоняется: n8n весит гигабайт."""
import copy, json, os, re, sys, time, threading
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lab import *   # noqa
REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
DBN, DBS = 'twin_n8n', 'twin_studio'
os.environ.update(STUDIO_DB_DSN=f'host={PG["host"]} port={PG["port"]} user={PG["user"]} dbname={DBS}', STUDIO_SECRET='test-secret', WORKER_KEY='k', N8N_API_URL='http://127.0.0.1:9/api/v1', N8N_API_KEY='',
                  TELEGRAM_API=MOCK + '/tg', GOOGLE_API=MOCK + '/google', ANTHROPIC_API=MOCK + '/anthropic', FLOW_WAIT_SCALE='0.02', OWNER_CHAT_ID='6293812767', NO_PROXY='127.0.0.1,localhost', no_proxy='127.0.0.1,localhost')
sys.path.insert(0, REPO + '/studio')
GR = REPO + '/studio/app/flow/graphs/'
MEDIA = '/data/media'


def graph(fid):
    return json.load(open(GR + fid + '.json', encoding='utf-8'))


def rehome(g, wait=0.2):
    """Адреса сервисов — подставные; ожидания короче. Одинаково для обоих. Расписание не трогаем — запускаем сами."""
    t = json.dumps(g, ensure_ascii=False)
    for a, b in (('http://worker:8080', MOCK + '/worker'), ('http://studio:8000', MOCK + '/studio'), ('https://api.assemblyai.com', MOCK + '/aai'), ('https://api.anthropic.com', MOCK + '/anthropic'),
                 ('https://api.tavily.com', MOCK + '/tavily'), ('https://youtubeanalytics.googleapis.com', MOCK + '/yta'), ('https://youtubereporting.googleapis.com', MOCK + '/ytr'), ('https://www.googleapis.com', MOCK + '/google'),
                 ('https://commons.wikimedia.org', MOCK + '/wiki'), ('https://api.openai.com', MOCK + '/openai'), ('https://api.coverr.co', MOCK + '/coverr'), ('https://api.openverse.org', MOCK + '/openverse'),
                 ('https://images-api.nasa.gov', MOCK + '/nasa'), ('https://pixabay.com', MOCK + '/pixabay')):
        t = t.replace(a, b)
    g = json.loads(t)
    for n in g['nodes']:
        if n['type'].endswith('.wait'):
            n['parameters'] = {'amount': wait}
    return g


# --- n8n: процесс запускается вебхуком-обёрткой, сам граф не трогаем
def wrapper(fid, trig):
    """«Вебхук → под-процесс»: вход под-процесса — тело запроса. Для расписаний и вебхуков внутри копии процесса меняем только триггер."""
    return {'id': 'wrap' + fid[:12], 'name': 'обёртка ' + fid, 'settings': {'executionOrder': 'v1'}, 'nodes': [
        {'id': 'w', 'name': 'Вход', 'type': 'n8n-nodes-base.webhook', 'typeVersion': 2, 'position': [0, 0], 'webhookId': 'wrap-' + fid.lower(), 'parameters': {'path': 'wrap-' + fid, 'httpMethod': 'POST', 'responseMode': 'lastNode', 'options': {}}},
        {'id': 'c', 'name': 'Элементы', 'type': 'n8n-nodes-base.code', 'typeVersion': 2, 'position': [200, 0], 'parameters': {'jsCode': 'return $json.body.items.map(j => ({ json: j }));'.replace('$json', '$input.first().json')}},
        {'id': 'x', 'name': 'Процесс', 'type': 'n8n-nodes-base.executeWorkflow', 'typeVersion': 1.3, 'position': [400, 0], 'parameters': {'workflowId': {'__rl': True, 'mode': 'id', 'value': fid}, 'workflowInputs': {'mappingMode': 'defineBelow', 'value': {}, 'matchingColumns': [], 'schema': [], 'attemptToConvertTypes': False, 'convertFieldsToString': True}, 'options': {'waitForSubWorkflow': True}}},
        {'id': 'e', 'name': 'Готово', 'type': 'n8n-nodes-base.code', 'typeVersion': 2, 'position': [600, 0], 'parameters': {'jsCode': 'return [{ json: { ok: true } }];'}}],
        'connections': {'Вход': {'main': [[{'node': 'Элементы', 'type': 'main', 'index': 0}]]}, 'Элементы': {'main': [[{'node': 'Процесс', 'type': 'main', 'index': 0}]]}, 'Процесс': {'main': [[{'node': 'Готово', 'type': 'main', 'index': 0}]]}}}


def for_n8n(g):
    """Триггер расписания/вебхука/Telegram/ошибки → «вызван другим процессом» с тем же именем: запуск даём сами, с тем же входом, что и движку."""
    g = copy.deepcopy(g)
    done = False
    for n in g['nodes']:
        if n['type'].split('.')[-1] in ('scheduleTrigger', 'webhook', 'telegramTrigger', 'errorTrigger', 'executeWorkflowTrigger'):
            if n['type'].split('.')[-1] in ('executeWorkflowTrigger', 'errorTrigger'):
                done = True
                continue
            n.pop('webhookId', None); n.pop('credentials', None)
            if done:
                n['disabled'] = True
                continue
            n.update(type='n8n-nodes-base.executeWorkflowTrigger', typeVersion=1.1, parameters={'inputSource': 'passthrough'})
            done = True
    g['settings'] = {k: v for k, v in (g.get('settings') or {}).items() if k in ('executionOrder', 'timezone', 'binaryMode', 'errorWorkflow')}
    return g


CRED = {'postgres': {'host': PG['host'], 'port': int(PG['port']), 'database': DBN, 'user': PG['user'], 'password': '', 'ssl': 'disable'}, 'anthropicApi': {'apiKey': 'claude-key'}, 'openAiApi': {'apiKey': 'openai-key', 'url': MOCK + '/openai/v1'},
        'telegramApi': {'accessToken': '1:tok', 'baseUrl': MOCK + '/tg'}, 'httpQueryAuth': {'name': 'key', 'value': 'stock'}, 'n8nApi': {'apiKey': 'x', 'baseUrl': MOCK + '/n8napi'}}
OAUTH = {'clientId': 'cid', 'clientSecret': 'sec', 'oauthTokenData': {'access_token': 'gtoken', 'refresh_token': 'long', 'token_type': 'Bearer', 'expires_in': 3599}}


def creds_of(gs):
    out = {}
    for g in gs:
        for n in g['nodes']:
            for kind, c in (n.get('credentials') or {}).items():
                if kind == 'httpHeaderAuth':
                    d = {'name': 'X-Worker-Key', 'value': 'k'} if 'сервера монтажа' in c['name'] else {'name': 'Authorization', 'value': 'svc-key'}
                else:
                    d = OAUTH if 'OAuth2' in kind else CRED[kind]
                out[c['id']] = {'id': c['id'], 'name': c['name'], 'type': kind, 'data': d}
    return list(out.values())


# ---------- база ----------
def make_dbs():
    import subprocess
    psql('postgres', *[f'DROP DATABASE IF EXISTS {d} WITH (FORCE)' for d in (DBN, DBS, 'twin_base')], 'CREATE DATABASE twin_base')
    sh(['psql', '-h', PG['host'], '-p', PG['port'], '-U', PG['user'], '-d', 'twin_base', '-q', '-f', REPO + '/worker/schema.sql'])
    sh([sys.executable, '-c', 'import sys; sys.path.insert(0, %r)\nfrom app import db\ndb.init()\nfrom app.flow import store\nstore.ensure()\nfrom app import content, analyst, alerts, comments, competitors, funnel, monthpack, peers, sources, tgdeep, video_review, words\nfor m in (analyst, alerts, comments, competitors, funnel, monthpack, peers, tgdeep, video_review, words):\n    m.ensure()\nsources.ensure_k_items()\ncontent.ensure_columns()\ndb.close()' % (REPO + '/studio')], env=dict(os.environ, STUDIO_DB_DSN=f'host={PG["host"]} port={PG["port"]} user={PG["user"]} dbname=twin_base'))
    for d in (DBN, DBS):
        psql('postgres', f'CREATE DATABASE {d} TEMPLATE twin_base')


KEEP = ('studio_workspaces',)


def seed(sql: list):
    """Обе базы — в одно и то же начальное состояние."""
    ts = psql(DBN, "SELECT string_agg(format('%I', tablename), ',') FROM pg_tables WHERE schemaname = 'public' AND tablename NOT IN ('studio_workspaces')").strip()
    for d in (DBN, DBS):
        psql(d, f'TRUNCATE {ts} RESTART IDENTITY CASCADE', *sql, 'ANALYZE')   # ANALYZE — чтобы Postgres отдавал строки без ORDER BY в одном порядке обеим сторонам


VOL = re.compile(r'(_at|^at|last|since|seen_at|updated|created|until|day)$')


W = {'studio_settings': "WHERE key NOT LIKE 'key:%' AND key NOT LIKE 'flow:%'"}   # входы и отметки самого движка — не часть процесса


def dump(d, tables):
    out = {}
    for t in tables:
        cols = json.loads(psql(d, f"SELECT coalesce(json_agg(column_name ORDER BY ordinal_position), '[]') FROM information_schema.columns WHERE table_name = '{t}'").strip() or '[]')
        cols = [c for c in cols if not VOL.search(c)]
        rows = psql(d, f"SELECT coalesce(json_agg(x), '[]') FROM (SELECT {', '.join(chr(34) + c + chr(34) for c in cols)} FROM {t} {W.get(t, '')} ORDER BY 1, 2) x").strip()
        out[t] = json.loads(rows or '[]')
    return out


def lits(v):
    return "'" + (v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)).replace("'", "''") + "'"


def row(table, **k):
    return f"INSERT INTO {table} ({', '.join(k)}) VALUES ({', '.join('NULL' if v is None else ('TRUE' if v is True else 'FALSE' if v is False else str(v) if isinstance(v, (int, float)) else lits(v)) for v in k.values())})"


# ---------- сравнение ----------
SKIP_H = {'host', 'connection', 'accept-encoding', 'user-agent', 'content-length', 'transfer-encoding', 'accept', 'date', 'server', 'keep-alive'}


def show_hit(h, norm):
    b = h['body']
    ct = h['headers'].get('content-type', '')
    if ct.startswith('application/json') or (b[:1] in (b'{', b'[') and 'multipart' not in ct):
        try:
            b = json.loads(b)
        except ValueError:
            b = b.decode('utf-8', 'replace')
    elif 'multipart/form-data' in ct:
        parts = {}
        bd = b.split(b'\r\n', 1)[0]
        for x in b.split(bd)[1:-1]:
            head, _, val = x.strip(b'\r\n').partition(b'\r\n\r\n')
            nm = re.search(rb'name="([^"]+)"', head).group(1).decode()
            fn = re.search(r'filename="([^"]*)"', head.decode('utf-8', 'replace'))
            parts[nm] = {'file': fn.group(1), 'len': len(val)} if fn else val.decode('utf-8', 'replace')
        b, ct = parts, 'multipart/form-data'
    else:
        b = {'bytes': len(b)} if len(b) > 300 else b.decode('utf-8', 'replace')
    hs = {k: v for k, v in h['headers'].items() if k not in SKIP_H and k != 'content-type'}
    return norm({'m': h['method'], 'p': h['path'], 'q': h['query'], 'h': hs, 'ct': ct.split(';')[0], 'b': b})


def normal(extra=None):
    def f(v):
        if isinstance(v, dict):
            return {k: f(x) for k, x in v.items() if k not in ('timestamp', 'stack')}
        if isinstance(v, list):
            return [f(x) for x in v]
        if isinstance(v, float) and v.is_integer():
            return int(v)
        if isinstance(v, str):
            for a, b in (extra or []):
                v = re.sub(a, b, v)
            if len(v) > 40 and re.fullmatch(r'[A-Za-z0-9+/=]+', v) and len(v) % 4 == 0:   # base64 с JSON внутри — по содержимому
                try:
                    import base64
                    return f(json.loads(base64.b64decode(v)))
                except ValueError:
                    pass
            if v[:1] in '{[' and len(v) > 2:
                try:
                    return f(json.loads(v))
                except ValueError:
                    pass
        return v
    return f


def diff(a, b, path='', out=None, lim=14):
    out = [] if out is None else out
    if len(out) >= lim:
        return out
    if isinstance(a, dict) and isinstance(b, dict):
        for k in list(a) + [k for k in b if k not in a]:
            if k not in a:
                out.append(f'{path}.{k}: нет в n8n, у Студии {str(b[k])[:200]}')
            elif k not in b:
                out.append(f'{path}.{k}: n8n {str(a[k])[:200]}, у Студии нет')
            else:
                diff(a[k], b[k], f'{path}.{k}', out, lim)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            out.append(f'{path}: длина n8n {len(a)}, Студия {len(b)} | n8n {str(a)[:260]} | Студия {str(b)[:260]}')
        for i, (x, y) in enumerate(zip(a, b)):
            diff(x, y, f'{path}[{i}]', out, lim)
    elif a != b:
        out.append(f'{path}: n8n {a!r:.300} ≠ Студия {b!r:.300}')
    return out[:lim]


class Twin:
    def __init__(self, fids, wait=0.2):
        self.mock = Mock()
        self.gs = {f: rehome(graph(f), wait) for f in fids}
        make_dbs()
        ngs = [for_n8n(g) for g in self.gs.values()]
        self.n = N8n('lab_n8n')
        self.n.env['LAB_GOOGLE'] = MOCK + '/google'
        self.n.load(ngs + [wrapper(f, None) for f in fids], creds_of(self.gs.values()))
        self.n.start().setup()
        for f in fids:
            self.n.activate(f)
        for f in fids:
            self.n.activate('wrap' + f[:12])
        from app import db, vault  # noqa
        db.init()
        from app.flow import runs, logins, engine, store, nodes  # noqa
        self.runs, self.logins, self.engine, self.store, self.db = runs, logins, engine, store, db
        logins.TOKEN_URL = MOCK + '/gtoken'
        runs._flows.update({f: engine.Flow(g) for f, g in self.gs.items()})
        self.creds = creds_of(self.gs.values())
        self.bad = self.good = 0
        self.calm = 1
        d = time.strftime('%Y-%m-%d')
        self.times = [(d + r'T\d\d:\d\d:\d\d(\.\d+)?(Z|[+-]\d\d:\d\d)?', '<сейчас>'), (r'\w{3}, \d\d \w{3} \d{4} \d\d:\d\d:\d\d GMT', '<дата>'), (time.strftime('%d.%m') + r', \d\d:\d\d', '<время>'), (r'запуск \d+', 'запуск N')]

    def seed(self, sql):
        seed(sql)
        psql('lab_n8n', 'UPDATE workflow_entity SET "staticData" = NULL')
        for c in self.creds:
            self.logins.put(c['id'], c['name'], c['type'], c['data'])
        self.logins._tokens.clear()

    def run_n8n(self, fid, items, timeout=300):
        before = {e['id'] for e in self.n.execs(limit=100)}
        self.mock.hits.clear()
        for _ in range(40):
            r = httpx.post(f'http://127.0.0.1:{PORT}/webhook/wrap-{fid}', json={'items': items}, timeout=timeout)
            if r.status_code != 404:
                break
            time.sleep(0.5)
        t, calm, seen = time.time(), 0, -1
        while time.time() - t < timeout:
            ex = [e for e in self.n.execs(limit=100) if e['id'] not in before]
            if ex and all(e['status'] not in ('running', 'new', 'waiting') for e in ex) and len(ex) == seen:
                calm += 1
                if calm >= self.calm:
                    break
            else:
                calm, seen = 0, len(ex)
            time.sleep(0.25)
        out = {}
        for e in sorted(ex, key=lambda e: int(e['id'])):
            if not e['workflowId'].startswith('wrap'):
                out.setdefault(e['workflowId'], []).append(self.n.exec(e['id']))
        return out, list(self.mock.hits)

    def run_studio(self, fid, items, timeout=300):
        self.mock.hits.clear()
        self.db.x('DELETE FROM studio_flow_runs')
        f = self.runs.flows()[fid]
        trig = next(n for n in f.nodes if f.kind(n) in ('scheduleTrigger', 'webhook', 'telegramTrigger', 'errorTrigger', 'executeWorkflowTrigger'))
        r = self.engine.Run(f, 'webhook')
        r.begin(trig, [{'json': j} for j in items])
        try:
            self.runs._start(r, True)
        except Exception as e:  # noqa
            if not isinstance(e, self.engine.NodeFail):
                raise
        t = time.time()
        while self.runs._live and time.time() - t < timeout:
            time.sleep(0.05)
        out = {}
        for x in reversed(self.runs.executions(limit=100)):
            out.setdefault(x['workflowId'], []).append(self.runs.execution(x['id']))
        return out, list(self.mock.hits)

    def cover(self, es):
        """Что из процессов уже сверено: узлы, их выходы, «ничего не вернул», «ошибка» — копится в TWIN_COVER, итог — cover.py."""
        p = os.environ.get('TWIN_COVER')
        if not p:
            return
        c = json.load(open(p, encoding='utf-8')) if os.path.exists(p) else {}
        for wid, exs in es.items():
            for e in exs:
                for nn, rr in e['data']['resultData']['runData'].items():
                    for r in rr:
                        outs = [i for i, o in enumerate((r.get('data') or {}).get('main') or []) if o]
                        tags = c.setdefault(wid, {}).setdefault(nn, [])
                        for t in [f'выход {i}' for i in outs] or (['ошибка'] if r.get('error') else ['пусто']):
                            if t not in tags:
                                tags.append(t)
        json.dump(c, open(p, 'w', encoding='utf-8'), ensure_ascii=False)

    def case(self, name, fid, items, sql, tables=(), norm=(), order=True, skip_nodes=(), after=None, reset=None, hits=None, ignore=None):
        """Один сценарий: одинаковая база, одинаковый вход → сравнить запросы наружу, базу и выход каждого узла."""
        nf = normal(self.times + list(norm) + [(re.escape(MOCK), 'MOCK')])
        self.seed(sql)
        if reset:
            reset()
        t = time.time(); en, hn = self.run_n8n(fid, items); tn = time.time() - t
        if reset:
            reset()
        t = time.time(); es, hs = self.run_studio(fid, items); ts = time.time() - t
        if hits:
            hn, hs = hits(hn), hits(hs)
        a, b = [show_hit(h, nf) for h in hn], [show_hit(h, nf) for h in hs]
        a = [x for x in a if x['p'] != '/gtoken']; b = [x for x in b if x['p'] != '/gtoken']
        if not order:
            key = lambda x: json.dumps(x, ensure_ascii=False, sort_keys=True)  # noqa: E731
            a, b = sorted(a, key=key), sorted(b, key=key)
            ka, kb = [key(x) for x in a], [key(x) for x in b]
            for x in list(ka):                       # одинаковые запросы — долой, остаётся то, чем стороны отличаются
                if x in kb:
                    ka.remove(x); kb.remove(x)
            if len(ka) != len(kb):
                d = [f'запрос только в n8n: {x[:700]}' for x in ka[:6]] + [f'запрос только у Студии: {x[:700]}' for x in kb[:6]]
            else:
                d = diff([json.loads(x) for x in ka], [json.loads(x) for x in kb], 'запросы')
        else:
            d = diff(a, b, 'запросы')
        d += diff(nf(dump(DBN, tables)), nf(dump(DBS, tables)), 'база')
        nodes_n = 0
        for wid in set(en) | set(es):
            if len(en.get(wid, [])) != len(es.get(wid, [])):
                d.append(f'процесс {wid}: запусков n8n {len(en.get(wid, []))}, Студия {len(es.get(wid, []))}')
            for x, y in zip(en.get(wid, []), es.get(wid, [])):
                rx, ry = x['data']['resultData'], y['data']['resultData']
                if x['status'] != y['status']:
                    d.append(f'{wid}: статус n8n {x["status"]}, Студия {y["status"]}: {str((rx.get("error") or {}).get("message"))[:300]} | {str((ry.get("error") or {}).get("message"))[:300]}')
                if rx.get('lastNodeExecuted') != ry.get('lastNodeExecuted'):
                    d.append(f'{wid}: последний узел n8n {rx.get("lastNodeExecuted")}, Студия {ry.get("lastNodeExecuted")}')
                for nn in list(dict.fromkeys(list(rx['runData']) + list(ry['runData']))):
                    if nn in skip_nodes:
                        continue
                    p, q = rx['runData'].get(nn), ry['runData'].get(nn)
                    if p is None or q is None:
                        d.append(f'узел «{nn}»: ' + ('в n8n не выполнялся' if p is None else 'у Студии не выполнялся')); continue
                    nodes_n += len(p)
                    pj = [[[it.get('json') for it in (br or [])] for br in ((r.get('data') or {}).get('main') or [])] for r in p]
                    qj = [[[it.get('json') for it in (br or [])] for br in ((r.get('data') or {}).get('main') or [])] for r in q]
                    d += diff(nf(trim(pj)), nf(trim(qj)), f'узел «{nn}»', lim=5)
        if ignore:
            d = [x for x in d if not re.search(ignore, x)]
        self.cover(es)
        ok = not d
        self.good += ok; self.bad += not ok
        print(('  ок  ' if ok else '  РАЗНИЦА ') + f'{name}: запросов {len(a)}, узлов {nodes_n}, n8n {tn:.1f} с, Студия {ts:.1f} с', flush=True)
        for x in d[:18]:
            print('      ', x, flush=True)
        if after:
            after(en, es, a, b)
        return ok, en, es, a, b


def trim(v):   # пустые ветки в хвосте не считаются
    out = []
    for r in v:
        r = list(r)
        while r and not r[-1]:
            r.pop()
        out.append(r)
    return out
