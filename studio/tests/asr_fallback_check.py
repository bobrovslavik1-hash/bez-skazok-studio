"""AssemblyAI не ответил — монтаж не встаёт (28.12, задача 96): настоящие узлы К5 и КН3 на движке Студии, AssemblyAI и сервер монтажа подставные.
Три беды: не принимает запись, отвечает ошибкой, думает вечно — слова приходят от своего распознавателя; не справился и он — понятная ошибка;
всё хорошо — как раньше, слова AssemblyAI. И предел оборотов у циклов ожидания — в минутах, а не в опросах. Нужен Postgres (PG*)."""
import copy
import http.server
import json
import os
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
AAI, HITS = {'mode': 'ok'}, []


class Mock(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def _go(self):
        n = int(self.headers.get('Content-Length') or 0)
        body = json.loads(self.rfile.read(n) or b'{}') if n else {}
        HITS.append((self.command, self.path, body))
        m, code, out = AAI['mode'], 200, {}
        if self.path == '/worker/asr_local':
            if m == 'both':
                code, out = 500, {'detail': 'запись не расшифрована: AssemblyAI — 503; свой распознаватель — модели нет'}
            elif (body.get('transcript') or {}).get('words'):
                out = dict(body['transcript'], words=[dict(w, end=w['end'] + 7) for w in body['transcript']['words']], local_asr={'status': 'ok'})      # «сверено»
            else:
                out = {'status': 'completed', 'language_code': 'ru', 'words': [{'text': 'свои', 'start': 0, 'end': 300}, {'text': 'слова', 'start': 320, 'end': 700}],
                       'local_asr': {'status': 'alone', 'why': str((body.get('transcript') or {}).get('error'))[:200]}}
        elif self.command == 'POST':
            code, out = (503, {'error': 'Service Unavailable'}) if m in ('down', 'both') else (200, {'id': 't1', 'status': 'queued'})
        else:
            out = {'status': 'error', 'error': 'Internal error', 'id': 't1'} if m == 'error' else {'status': 'processing', 'id': 't1'} if m == 'slow' else \
                {'status': 'completed', 'id': 't1', 'words': [{'text': 'слово', 'start': 0, 'end': 400}]}
            if m == 'lost':
                code, out = 502, {'error': 'Bad Gateway'}
        raw = json.dumps(out, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)
    do_GET = do_POST = do_DELETE = _go

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Mock)
threading.Thread(target=srv.serve_forever, daemon=True).start()
M = 'http://127.0.0.1:%d' % srv.server_address[1]
os.environ.update(STUDIO_SECRET='test-secret', NO_PROXY='127.0.0.1', no_proxy='127.0.0.1')
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'), os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from app.flow import engine, runs, store  # noqa: E402

store.ensure()
fails = 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)[:900]) if extra != '' and not cond else ''), flush=True)
    fails += 0 if cond else 1


GR = {k: runs.flows()[k].raw for k in ('AZq1S2T4y61hvIFi', '76NV4wTnBHieZwh9', '74cAgRYoBgtdcdnj')}


def part(fid, wid, real, stubs, first, last, turns=3):
    """Кусок настоящего процесса: узлы real как есть (адреса — подставные, ждать не ждём), stubs — {имя: что отдаёт}; last — на чём остановиться."""
    g = copy.deepcopy(GR[wid])
    ns = [n for n in g['nodes'] if n['name'] in real]
    for n in ns:
        n.pop('credentials', None)
        p = n['parameters']
        if n['type'].endswith('httpRequest'):
            p['authentication'] = 'none'
            p['url'] = p['url'].replace('https://api.assemblyai.com/v2', M + '/aai').replace('http://worker:8080', M + '/worker')
            n.update(waitBetweenTries=20) if n.get('retryOnFail') else None
        if n['type'].endswith('wait'):
            p['amount'] = 0
        if n['name'].startswith('Сбой'):
            for c in p['conditions']['conditions']:
                if '$runIndex' in str(c['leftValue']):
                    c['rightValue'] = turns
    con = {a: {'main': [[c for c in b or [] if c['node'] in real or c['node'] in stubs] for b in o['main']]} for a, o in g['connections'].items() if a in real}
    names, x = list(stubs), 0
    ns.append({'id': 'st', 'name': 'Старт', 'type': 'n8n-nodes-base.webhook', 'typeVersion': 2, 'position': [-900, 0], 'parameters': {'path': fid, 'httpMethod': 'POST', 'responseMode': 'lastNode'}})
    chain = ['Старт'] + [s for s in names if s not in last] + [first]
    for s in names:
        x += 1
        ns.append({'id': 's%d' % x, 'name': s, 'type': 'n8n-nodes-base.code', 'typeVersion': 2, 'position': [-800 + 60 * x, 0], 'parameters': {'jsCode': 'return [{ json: %s }];' % json.dumps(stubs[s], ensure_ascii=False)}})
    for a, b in zip(chain, chain[1:]):
        con[a] = {'main': [[{'node': b, 'type': 'main', 'index': 0}]]}
    runs.flows()
    runs._flows[fid] = engine.Flow({'id': fid, 'name': fid, 'nodes': ns, 'connections': con, 'settings': {'timezone': 'Europe/Sofia'}})


def go(fid, mode):
    AAI['mode'] = mode
    HITS.clear()
    f = runs.flows()[fid]
    r = runs.launch(f, 'webhook', 'Старт', [{'json': {'body': {}}}])
    r.thread.join(60)
    return r


# ---------- К5 ----------
part('k5part', 'AZq1S2T4y61hvIFi', ['AssemblyAI: старт', 'Ждём расшифровку', 'AssemblyAI: статус', 'Расшифровано?', 'Сбой расшифровки?', 'Точные слова (GigaAM)', 'Расшифровка готова', 'AssemblyAI: удалить расшифровку'],
     {'Эпизод': {'episode_id': 'e1', 'language': 'ru'}, 'Новая запись': {'direction_id': 'news'}, 'Направления': {'id': 'news', 'mode': 'news'}, 'Найти сценарий': {'keyterms': []}, 'Звук для расшифровки': {'url': 'http://x/a.mp3'}},
     'AssemblyAI: старт', ())
# ---------- КН3 ----------
part('kn3part', '76NV4wTnBHieZwh9', ['AssemblyAI: старт', 'Ждём расшифровку', 'AssemblyAI: статус', 'Расшифровано?', 'Сбой расшифровки?', 'Слова: свой распознаватель', 'Задание монтажа', 'AssemblyAI: удалить расшифровку'],
     {'Эпизод': {'episode_id': 'v1', 'direction_id': 'short_day'}, 'Короткие: направления': {'id': 'short_day', 'fx': {'fx_local_asr': 'TRUE'}}, 'Сценарий коротких': {'script': {'segments': [{'text': 'а'}]}}, 'Статус: загрузка': {'result': {'audio_url': 'http://x/a.mp3'}},
      'Вставки длинных': {'marker': '1', 'status': 'ok'}}, 'AssemblyAI: старт', ('Вставки длинных',))
def also(fid, **links):      # что в процессе стоит между ними — не важно для проверки
    g = runs._flows[fid].raw
    runs._flows[fid] = engine.Flow(dict(g, connections=dict(g['connections'], **{a: {'main': [[{'node': b, 'type': 'main', 'index': 0}]]} for a, b in links.items()})))


also('k5part', **{'Расшифровка готова': 'AssemblyAI: удалить расшифровку'})
also('kn3part', **{'Вставки длинных': 'Задание монтажа', 'Задание монтажа': 'AssemblyAI: удалить расшифровку'})
END = {'k5part': 'Расшифровка готова', 'kn3part': 'Задание монтажа', 'kn3off': 'Задание монтажа'}


def result(r, fid):
    """(чем кончился запуск, данные узла END, ошибка)."""
    row = db.q1('SELECT status, error FROM studio_flow_runs WHERE id = %s', (r.id,)) or {}
    q = [x['out'] for x in r.out.get(END[fid]) or []]
    return row.get('status'), next((b for b in (q[-1] if q else []) if b), []), str(row.get('error') or '')


for fid, what in (('k5part', 'длинный'), ('kn3part', 'короткий')):
    for mode, why in (('ok', 'AssemblyAI ответил — его слова'), ('down', 'не принимает запись'), ('error', 'ответил ошибкой'), ('slow', 'думает вечно'), ('lost', 'перестал отвечать')):
        r = go(fid, mode)
        s, out, err = result(r, fid)
        j = ((out or [{}])[0] or {}).get('json') or {}
        w = [x['text'] for x in ((j.get('body') or {}).get('words') or j.get('words') or [])]
        own = [h for h in HITS if h[1] == '/worker/asr_local' and not (h[2].get('transcript') or {}).get('words')]
        gone = [h[1] for h in HITS if h[0] == 'DELETE']
        if mode == 'ok':
            check(gone == ['/aai/transcript/t1'], '%s: расшифровка у AssemblyAI потом удаляется' % what, gone)
            e = [x['end'] for x in ((j.get('body') or {}).get('words') or j.get('words') or [])]
            check(s == 'success' and w == ['слово'] and e == [407] and not own, '%s: %s, время сверено со своим распознавателем' % (what, why), (s, err, w, e))
        else:
            check(s == 'success' and w == ['свои', 'слова'] and len(own) == 1, '%s: %s — слова распознал сам, монтаж идёт дальше' % (what, why), (s, err, w, HITS[-3:]))
            check((j.get('alone') is True) if fid == 'kn3part' else (j.get('local_asr') or {}).get('status') == 'alone', '%s: %s — в превью будет строка' % (what, why), j)
    r = go(fid, 'both')
    s, out, err = result(r, fid)
    check(s == 'error' and 'не расшифрован' in err, '%s: не справился и свой — встаёт с понятной причиной' % what, (s, err))

# «Точные слова» выключены у направления — слова AssemblyAI как есть
g = copy.deepcopy(runs._flows['kn3part'].raw)
for n in g['nodes']:
    if n['name'] == 'Короткие: направления':
        n['parameters']['jsCode'] = n['parameters']['jsCode'].replace('TRUE', 'FALSE')
runs._flows['kn3off'] = engine.Flow(dict(g, id='kn3off'))
s, out, err = result(go('kn3off', 'ok'), 'kn3off')
e = [x['end'] for x in ((((out or [{}])[0] or {}).get('json') or {}).get('body') or {}).get('words') or []]
check(s == 'success' and e == [400], 'короткий, «Точные слова» выключены: время слов — как у AssemblyAI', (s, err, e))

# ---------- циклы ожидания: предел — в минутах ----------
for wid, w, bad, lo, hi in (('AZq1S2T4y61hvIFi', 'Ждём: загрузка', 'Сбой: загрузка?', 120, 200), ('AZq1S2T4y61hvIFi', 'Ждём расшифровку', 'Сбой расшифровки?', 6, 35), ('AZq1S2T4y61hvIFi', 'Ждём: монтаж', 'Сбой: монтаж?', 120, 200),
                            ('76NV4wTnBHieZwh9', 'Ждём: загрузка', 'Сбой: загрузка?', 50, 90), ('76NV4wTnBHieZwh9', 'Ждём расшифровку', 'Сбой расшифровки?', 4, 35), ('76NV4wTnBHieZwh9', 'Ждём: монтаж', 'Сбой: монтаж?', 38, 70),
                            ('74cAgRYoBgtdcdnj', 'Ждём КН2', 'Сбой КН2?', 15, 40)):
    ns = {n['name']: n for n in GR[wid]['nodes']}
    n = next(c['rightValue'] for c in ns[bad]['parameters']['conditions']['conditions'] if '$runIndex' in str(c['leftValue']))
    m = n * ns[w]['parameters']['amount'] / 60
    check(lo <= m <= hi, '«%s»: ждём не меньше %d минут (сейчас %.0f)' % (w, lo, m), m)
db.close()
print('ИТОГ: ' + ('всё хорошо' if not fails else 'ошибок %d' % fails))
sys.exit(1 if fails else 0)
