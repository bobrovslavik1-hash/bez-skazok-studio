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
print('n8nedit ok')
