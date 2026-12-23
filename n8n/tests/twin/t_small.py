"""Мелкие правила хода, которых нет в живых процессах явно: два выхода в один узел, пустые ветки, под-процесс с двумя проходами."""
import sys
sys.argv = sys.argv[:1] + ['--none']
import os
os.environ['FLOW_TEST_IMPORT'] = '1'
from scen import *
import twin
C2 = {'options': {'caseSensitive': True, 'leftValue': '', 'typeValidation': 'loose', 'version': 2}, 'combinator': 'and'}
def N(name, kind, params=None, x=0, y=0, v=1, **k): return dict({'id': 'n' + str(abs(hash(name)) % 10**8), 'name': name, 'type': 'n8n-nodes-base.' + kind, 'typeVersion': v, 'position': [x, y], 'parameters': params or {}}, **k)
def JS(name, code, **k): return N(name, 'code', {'jsCode': code}, v=2, **k)
def G(fid, name, ns, links): return {'id': fid, 'name': name, 'nodes': ns, 'settings': {'executionOrder': 'v1', 'timezone': 'Europe/Sofia'}, 'connections': {a: {'main': [[{'node': b, 'type': 'main', 'index': 0} for b in o] for o in outs]} for a, outs in links.items()}}
SUB = lambda: N('Старт', 'executeWorkflowTrigger', {'inputSource': 'passthrough'}, v=1.2)
IF = lambda name, left, right, **k: N(name, 'if', {'conditions': dict(C2, conditions=[{'id': '1', 'leftValue': left, 'rightValue': right, 'operator': {'type': 'number', 'operation': 'gt'}}])}, v=2.3, **k)
g = {
    'smallsub00000001': G('smallsub00000001', 'под', [SUB(), IF('Развилка', '={{ $json.n }}', 2), JS('Итог', 'return $input.all().map(i => ({json:{n: i.json.n, run: $runIndex}}));')], {'Старт': [['Развилка']], 'Развилка': [['Итог'], ['Итог']]}),
    'smallpar00000001': G('smallpar00000001', 'родитель', [SUB(), JS('Три', 'return [1,2,3,4].map(n => ({json:{n}}));', x=1), N('Зову', 'executeWorkflow', {'workflowId': {'__rl': True, 'mode': 'id', 'value': 'smallsub00000001'}, 'mode': 'once', 'workflowInputs': {'mappingMode': 'defineBelow', 'value': {}, 'matchingColumns': [], 'schema': []}, 'options': {'waitForSubWorkflow': True}}, v=1.3, x=2),
        JS('Все', 'return [{json:{got: $input.all().map(i => i.json.n + ":" + i.json.run), pair: $input.all().map(i => JSON.stringify(i.pairedItem ?? null))}}];', x=3), JS('Пусто', 'return [];', x=3, y=9), JS('После пустого', 'return [{json:{bad: 1}}];', x=4, y=9)], {'Старт': [['Три']], 'Три': [['Зову']], 'Зову': [['Все', 'Пусто']], 'Пусто': [['После пустого']]}),
    'smallord00000001': G('smallord00000001', 'порядок', [SUB(), JS('А', 'return [{json:{n:1}},{json:{n:2}}];', x=1), JS('Верх', 'return $input.all();', x=2, y=-50), JS('Низ', 'return $input.all();', x=2, y=50), JS('Левый', 'return $input.all();', x=1, y=50), JS('Конец', "return [{json:{first: $json.n, i: $itemIndex, sel: $('А').item.json.n, run: $runIndex, n: $input.all().length, prev: $input.first().pairedItem ?? null}}];", x=3)],
        {'Старт': [['А']], 'А': [['Низ', 'Верх', 'Левый']], 'Верх': [['Конец']], 'Низ': [['Конец']], 'Левый': [['Конец']]}),
}
_g = twin.graph
twin.graph = lambda f: g.get(f) or _g(f)
T = Twin(list(g))
for f in ('smallpar00000001', 'smallord00000001'):
    T.case(g[f]['name'], f, [{'a': 1}], [])
print('итог', T.good, T.bad); T.n.stop(); os._exit(0)
