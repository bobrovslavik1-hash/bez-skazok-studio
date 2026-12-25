"""Проверка правки узлов n8n через Студию без сервера: n8n и база подменены."""
import copy, os, sys, types
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))   # из любой папки (CI — из корня)
from app import n8n, db, n8nedit

WF = {'id': 'w1', 'name': 'К9 · тест', 'active': True, 'versionId': 'a', 'activeVersionId': 'a', 'settings': {'executionOrder': 'v1', 'binaryMode': 'x'},
      'nodes': [{'name': 'Код', 'type': 'n8n-nodes-base.code', 'parameters': {'jsCode': 'return 1;\n// конец', 'options': {}}}], 'connections': {}}
state = {'w': copy.deepcopy(WF), 'puts': [], 'posts': []}
n8n.workflows = lambda force=False: {'w1': {'name': 'К9 · тест', 'active': True}}
n8n.workflow = lambda wid: copy.deepcopy(state['w'])
def send(m, path, body=None):
    if m == 'PUT':
        state['puts'].append(body); state['w'].update(body); state['w']['versionId'] = 'b'
    else:
        state['posts'].append(path); state['w']['activeVersionId'] = state['w']['versionId']
    return {}
n8n._send = send
bk = []
db.x = lambda sql, p=None: bk.append(p) or 1
db.audit = lambda *a, **k: None

r = n8nedit.edit_node('К9', 'Код', 'parameters.jsCode', 'return 2;', 'return 1;')
assert r['ok'] and r['live_is_saved'] is True, r
assert state['w']['nodes'][0]['parameters']['jsCode'] == 'return 2;\n// конец'
assert 'binaryMode' not in state['puts'][-1]['settings'] and state['posts'] == ['/workflows/w1/activate']
assert len(bk) == 1
r = n8nedit.edit_node('w1', 'Код', 'parameters.options.timeout', '30')
assert state['w']['nodes'][0]['parameters']['options']['timeout'] == 30
try:
    n8nedit.edit_node('w1', 'Код', 'parameters.jsCode', 'x', 'нет такого')
    raise SystemExit('ожидалась ошибка')
except n8nedit.EditError:
    pass
# 15.12 (задача 50): новый узел в существующую связь
state['w']['nodes'].append({'name': 'Дальше', 'type': 'n8n-nodes-base.code', 'parameters': {}, 'position': [400, 0]})
state['w']['nodes'][0]['position'] = [0, 0]
state['w']['connections'] = {'Код': {'main': [[{'node': 'Дальше', 'type': 'main', 'index': 0}], [{'node': 'Дальше', 'type': 'main', 'index': 0}]]}}
spec = '{"node": {"name": "Новый", "type": "n8n-nodes-base.httpRequest", "typeVersion": 4.4, "onError": "continueRegularOutput", "parameters": {"url": "http://x"}}, "before": "Дальше", "output": 0}'
r = n8nedit.edit_node('w1', 'Код', '__insert__', spec)
c = state['w']['connections']
assert r['ok'] and c['Код']['main'][0][0]['node'] == 'Новый' and c['Новый']['main'][0][0]['node'] == 'Дальше', c
assert c['Код']['main'][1][0]['node'] == 'Дальше', 'другой выход не тронут'
nn = [n for n in state['w']['nodes'] if n['name'] == 'Новый'][0]
assert nn['position'] == [200, 160] and nn['id'] and nn['onError'] == 'continueRegularOutput'
for bad_spec in ('{"node": {"name": "Новый", "type": "x"}, "before": "Дальше"}',          # уже есть
                 '{"node": {"name": "Ещё", "type": "x"}, "before": "Код"}',               # нет связи Код → Код
                 'не json'):
    try:
        n8nedit.edit_node('w1', 'Код', '__insert__', bad_spec)
        raise SystemExit('ожидалась ошибка: ' + bad_spec)
    except n8nedit.EditError:
        pass
# 22.12 (задача 70): новый узел последним на свободный выход (запасной ход на выход ошибки)
# 23.12 (задача 79): связь к узлу, который уже есть
keep = copy.deepcopy(state['w'])
n8nedit.edit_node('w1', 'Новый', '__link__', '{"to": "Код", "output": 1}')
assert state['w']['connections']['Новый']['main'][1] == [{'node': 'Код', 'type': 'main', 'index': 0}], state['w']['connections']['Новый']
for bad_link in ('{"to": "Код", "output": 1}', '{"to": "Нет такого"}', 'не json'):
    try:
        n8nedit.edit_node('w1', 'Новый', '__link__', bad_link)
        raise SystemExit('ожидалась ошибка: ' + bad_link)
    except n8nedit.EditError:
        pass
state['w'] = keep
r = n8nedit.edit_node('w1', 'Дальше', '__insert__', '{"node": {"name": "Запасной", "type": "n8n-nodes-base.postgres"}, "output": 1}')
c = state['w']['connections']
assert r['ok'] and c['Дальше']['main'] == [[], [{'node': 'Запасной', 'type': 'main', 'index': 0}]] and [n for n in state['w']['nodes'] if n['name'] == 'Запасной'][0]['position'] == [660, 180], c
try:
    n8nedit.edit_node('w1', 'Код', '__insert__', '{"node": {"name": "Пятый", "type": "x"}, "output": 0}')
    raise SystemExit('ожидалась ошибка: выход занят')
except n8nedit.EditError:
    pass
# 22.12: много правок одной записью: всё или ничего
puts, n_bk = len(state['puts']), len(bk)
state['w']['nodes'][0]['parameters']['jsCode'] = 'const a = 1;'
E = [{'node': 'Код', 'field': 'parameters.jsCode', 'old': 'a = 1', 'new': 'a = 2'}, {'node': 'Код', 'field': '__merge__', 'new': '{"retryOnFail": true}'},
     {'node': 'Дальше', 'field': '__insert__', 'new': {'node': {'name': 'Третий', 'type': 'x'}, 'output': 2}}]
r = n8nedit.edit_many('w1', __import__('json').dumps({'about': 'x', 'К5': {'id': 'w1', 'edits': E}, 'другой': {'id': 'w9', 'edits': []}}), dry=True)
assert r['dry'] and r['edits'] == 3 and len(state['puts']) == puts, 'проверка ничего не пишет'
r = n8nedit.edit_many('w1', E)
assert r['ok'] and r['edits'] == 3 and len(state['puts']) == puts + 1 and len(bk) == n_bk + 1, 'одна запись и одна копия на все правки'
assert state['w']['nodes'][0]['parameters']['jsCode'] == 'const a = 2;' and state['w']['nodes'][0]['retryOnFail'] is True and state['w']['connections']['Дальше']['main'][2][0]['node'] == 'Третий'
for bad_edits in (E, [{'node': 'Код', 'field': 'parameters.jsCode', 'old': 'a = 2', 'new': 'a = 3'}, {'node': 'Нет такого', 'field': 'disabled', 'new': 'true'}], [], 'не json', {'К5': {'id': 'w9', 'edits': E}}):
    try:
        n8nedit.edit_many('w1', bad_edits)
        raise SystemExit('ожидалась ошибка: %r' % (bad_edits,))
    except n8nedit.EditError:
        pass
assert len(state['puts']) == puts + 1 and state['w']['nodes'][0]['parameters']['jsCode'] == 'const a = 2;', 'одна правка не подошла — не записано ничего'
# 22.12: та же пачка — файлом, который выложен вместе со Студией
import json, pathlib, tempfile
ROOT = pathlib.Path(__file__).resolve().parents[2]
assert (n8nedit.EDITS_DIR / 'k5_2212.json').read_bytes() == (ROOT / 'n8n' / 'К5_правки_22.12.json').read_bytes(), 'файл в Студии = файл, который проверяла репетиция К5'
assert (n8nedit.EDITS_DIR / 'k5_2312.json').read_bytes() == (ROOT / 'n8n' / 'К5_правки_23.12.json').read_bytes(), 'файл в Студии = файл, который проверен (23.12)'
real, n8nedit.EDITS_DIR = n8nedit.EDITS_DIR, pathlib.Path(tempfile.mkdtemp())
(n8nedit.EDITS_DIR / 'x.json').write_text(json.dumps({'К9': {'id': 'w1', 'edits': [{'node': 'Код', 'field': 'parameters.jsCode', 'old': 'a = 2', 'new': 'a = 7'}]}}), 'utf-8')
n_put = len(state['puts'])
r = n8nedit.edit_node('w1', '*', '__file__', 'x.json', 'dry')
assert r['dry'] and r['file'] == 'x.json' and len(state['puts']) == n_put, r
r = n8nedit.edit_node('w1', '*', '__file__', 'x.json')
assert r['ok'] and r['edits'] == 1 and len(state['puts']) == n_put + 1 and state['w']['nodes'][0]['parameters']['jsCode'] == 'const a = 7;', r
for bad_name in ('нет.json', '../n8nedit.py', ''):
    try:
        n8nedit.edit_node('w1', '*', '__file__', bad_name)
        raise SystemExit('ожидалась ошибка: ' + bad_name)
    except n8nedit.EditError:
        pass
n8nedit.EDITS_DIR = real
state['w']['nodes'][0]['parameters']['jsCode'] = 'const a = 2;'
# 18.12 (Главный план 3): поля узла пачкой и настройка процесса
r = n8nedit.edit_node('w1', 'Дальше', '__merge__', '{"retryOnFail": true, "maxTries": 3, "waitBetweenTries": 5000, "onError": null}')
dn = [n for n in state['w']['nodes'] if n['name'] == 'Дальше'][0]
assert r['ok'] and dn['retryOnFail'] is True and dn['maxTries'] == 3 and dn['waitBetweenTries'] == 5000 and 'onError' not in dn, dn
for bad in ('{"parameters": {}}', '{}', '[1]', 'не json', '{"type": "x"}'):
    try:
        n8nedit.edit_node('w1', 'Дальше', '__merge__', bad)
        raise SystemExit('ожидалась ошибка: ' + bad)
    except n8nedit.EditError:
        pass
r = n8nedit.edit_node('w1', '-', '__settings__.errorWorkflow', 'neIAc6S8GoHNipQs')
assert r['ok'] and state['puts'][-1]['settings']['errorWorkflow'] == 'neIAc6S8GoHNipQs' and r['settings'] == {'errorWorkflow': 'neIAc6S8GoHNipQs'}, r
assert state['puts'][-1]['settings'].get('executionOrder') == 'v1', 'прочие настройки не потерялись'
r = n8nedit.edit_node('w1', '-', '__settings__.errorWorkflow', '')
assert 'errorWorkflow' not in state['puts'][-1]['settings']
try:
    n8nedit.edit_node('w1', '-', '__settings__.binaryMode', 'x')
    raise SystemExit('ожидалась ошибка: чужая настройка')
except n8nedit.EditError:
    pass
# n8n молча не сохранил настройку — ошибка, а не «готово»
_send_ok = n8n._send
def send_drop(m, path, body=None):
    if m == 'PUT' and body and 'settings' in body:
        body = dict(body, settings={k: v for k, v in body['settings'].items() if k != 'errorWorkflow'})
    return _send_ok(m, path, body)
n8n._send = send_drop
try:
    n8nedit.edit_node('w1', '-', '__settings__.errorWorkflow', 'abc')
    raise SystemExit('ожидалась ошибка: настройка не сохранилась')
except n8nedit.EditError as e:
    assert 'не сохранил' in str(e)
n8n._send = _send_ok
# 18.12 (правило Алекса): удаляются только временные и выключенные, с копией
n8n.workflows = lambda force=False: {'w1': {'name': 'К9 · тест', 'active': True}, 't1': {'name': 'Студия · ВРЕМЕННО · проверка', 'active': False},
                                     't2': {'name': 'Временно · включённый', 'active': True}}
TMP = {'t1': {'id': 't1', 'name': 'Студия · ВРЕМЕННО · проверка', 'active': False, 'nodes': [{'name': 'A'}], 'connections': {}},
       't2': {'id': 't2', 'name': 'Временно · включённый', 'active': True, 'nodes': [], 'connections': {}}}
n8n.workflow = lambda wid: copy.deepcopy(TMP.get(wid) or state['w'])
dels = []
n8n._send = lambda m, path, body=None: dels.append((m, path)) or {}
bk.clear()
for ref, why in (('w1', 'не временный'), ('t2', 'включён')):
    try:
        n8nedit.delete_temp(ref)
        raise SystemExit('ожидалась ошибка: ' + ref)
    except n8nedit.EditError as e:
        assert why in str(e), e
assert dels == [] and bk == [], (dels, bk)
r = n8nedit.delete_temp('t1')
assert r['ok'] and dels == [('DELETE', '/workflows/t1')] and len(bk) == 1 and 'удалён' in bk[0][4], (r, dels, bk)
# 22.12 (задача 69): расходы временного процесса записываются ДО удаления (n8n стирает запуски вместе с ним); сбой учёта удалению не мешает
from app import costs  # noqa: E402
order = []
n8n.enabled = lambda: True
n8n._send = lambda m, path, body=None: order.append(m) or {}
costs.scan_workflow = lambda wid, name, *a: order.append('расходы ' + wid) or 2
n8nedit.delete_temp('t1')
assert order == ['расходы t1', 'DELETE'], order
order.clear()


def broken(*a):
    raise RuntimeError('n8n не отвечает')


costs.scan_workflow = broken
assert n8nedit.delete_temp('t1')['ok'] and order == ['DELETE'], order
# 22.12 (задача 74): процесс из снимка репозитория — вместо «НОВЫЙ» случайные адрес и номер узла триггера, остальное как есть
snap = {'nodes': [{'id': 'НОВЫЙ', 'webhookId': 'НОВЫЙ', 'name': 'бот', 'type': 'n8n-nodes-base.telegramTrigger', 'parameters': {}},
                  {'id': 'к1', 'webhookId': 'studio-claude', 'name': 'вход', 'type': 'n8n-nodes-base.webhook', 'parameters': {'path': 'studio-claude'}}], 'connections': {}}
got = [n8nedit._body({'name': 'x', **copy.deepcopy(snap)})['nodes'] for _ in range(2)]
a, b = got[0][0], got[1][0]
assert len(a['id']) == len(a['webhookId']) == 36 and len({a['id'], a['webhookId'], b['id'], b['webhookId']}) == 4, got
assert got[0][1]['id'] == 'к1' and got[0][1]['webhookId'] == 'studio-claude'
print('n8nedit ok')
