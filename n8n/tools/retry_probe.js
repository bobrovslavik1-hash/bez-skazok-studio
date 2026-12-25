// Повторяет ли n8n узел, у которого стоит и «Retry On Fail», и «On Error → Continue» (26.12, задача 87). От этого зависит, не пропадёт ли молча сообщение бота.
// Настоящий движок n8n, узел с двумя сбоями связи подряд. Прогнать после смены версии n8n (deploy/stack.py), в пустой папке:
//   npm init -y && npm install n8n-core@ВЕРСИЯ --ignore-scripts && NODE_PATH=node_modules node …/n8n/tools/retry_probe.js
// ВЕРСИЯ — npm view n8n@2.50.20 dependencies.n8n-core. Ожидаем: без повтора — 1 вызов и {error}; с повтором — 3 вызова и ответ.
require('reflect-metadata');
const core = require('n8n-core'), { Workflow } = require('n8n-workflow');
const d = (name, group, inputs) => ({ displayName: name, name, group: [group], version: 1, description: '', defaults: { name }, inputs, outputs: ['main'], properties: [] });
let calls = 0;
const T = {
  start: { description: d('start', 'trigger', []), async execute() { return [[{ json: { a: 1 } }]]; } },
  flaky: { description: d('flaky', 'transform', ['main']),
    async execute() {
      if (++calls >= 3) return [[{ json: { ok: true } }]];
      if (this.continueOnFail()) return [[{ json: { error: 'The connection to the server was closed unexpectedly' }, pairedItem: { item: 0 } }]];   // так отвечает узел Telegram
      throw new Error('сбой связи');
    } },
};
const nodeTypes = { getByName: (t) => T[t], getByNameAndVersion: (t) => T[t], getKnownTypes: () => ({}) };
async function go(extra) {
  calls = 0;
  const nodes = [{ id: 'a', name: 'S', type: 'start', typeVersion: 1, position: [0, 0], parameters: {} }, { id: 'b', name: 'F', type: 'flaky', typeVersion: 1, position: [1, 0], parameters: {}, ...extra }];
  const wf = new Workflow({ id: '1', nodes, connections: { S: { main: [[{ node: 'F', type: 'main', index: 0 }]] } }, active: false, nodeTypes, settings: { executionOrder: 'v1' } });
  const ad = { hooks: new core.ExecutionLifecycleHooks('trigger', '1', {}), executionId: '1', restApiUrl: '', instanceBaseUrl: '', webhookBaseUrl: '', variables: {}, currentNodeExecutionIndex: 0, setExecutionStatus: () => {}, logAiEvent: () => {} };
  const res = await new core.WorkflowExecute(ad, 'trigger').run({ workflow: wf, startNode: wf.getNode('S') });
  const rd = res.data.resultData.runData.F;
  return { calls, out: rd && rd[0].data && rd[0].data.main && rd[0].data.main[0].map((i) => i.json) };
}
(async () => {
  const a = await go({ onError: 'continueRegularOutput' }), b = await go({ onError: 'continueRegularOutput', retryOnFail: true, maxTries: 3, waitBetweenTries: 50 });
  console.log('без повтора:', JSON.stringify(a), '\nс повтором: ', JSON.stringify(b));
  const ok = a.calls === 1 && a.out[0].error && b.calls === 3 && b.out[0].ok;
  console.log(ok ? 'ОК: повтор работает и вместе с «продолжать при сбое»' : 'ИНАЧЕ, ЧЕМ ЖДАЛИ: проверь повторы у узлов Telegram (studio/app/n8nlint.py)');
  process.exit(ok ? 0 : 1);
})();
