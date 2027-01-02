// К10 «Запрос» (02.01.27, задача 101): что уходит в Claude. Haiku 5.5 размышляет по умолчанию, размышления входят в max_tokens — разметка
// эмоций каждую ночь оставалась без ответа. У Haiku размышления выключены, у писателя и проверяющего отчёта — как было.
// Запуск: node n8n/tests/k10_request_check.js
const fs = require('fs'), path = require('path');
const code = fs.readFileSync(path.join(__dirname, '..', 'К10_Запрос.js'), 'utf8');
let bad = 0; const ok = (c, t, x) => { console.log((c ? '✓ ' : '✗ ') + t + (c || x === undefined ? '' : '  ' + JSON.stringify(x).slice(0, 400))); if (!c) bad++; };
const ask = (body, more = {}) => new Function('$input', code)({ first: () => ({ json: { body: { episode_id: 'e', purpose: 'p', body, ...more } } }) })[0].json;
const tool = (name) => ({ name, description: 'd', input_schema: { type: 'object', properties: {} } });
const req = (model, name, max_tokens = 8000) => ({ model, max_tokens, system: 'Правила', messages: [{ role: 'user', content: 'Тексты' }], tools: [tool(name)] });
for (const name of ['emotions', 'tones', 'intent']) {
  const r = ask(req('claude-haiku-5-5', name)).body;
  ok(r.model === 'claude-haiku-5-5' && r.thinking && r.thinking.type === 'disabled' && r.tools[0].name === name && r.tool_choice.type === 'auto' && r.max_tokens === 8000, 'Haiku, ' + name + ': без размышлений, инструмент на месте', r);
}
for (const m of ['claude-opus-5-5', 'claude-sonnet-5-5']) {
  const r = ask(req(m, 'report', 90000)).body;
  ok(r.model === m && !('thinking' in r) && r.max_tokens === 16000, m + ': как было, потолок 16000', r);
}
ok(ask(req('чужая-модель', 'report')).body.model === 'claude-sonnet-5-5', 'незнакомая модель — Sonnet');
let err = ''; try { ask({ model: 'claude-haiku-5-5', messages: [] }); } catch (e) { err = e.message; }
ok(/Пустой запрос/.test(err), 'пустой запрос не уходит', err);
if (bad) { console.log('ОШИБОК: ' + bad); process.exit(1); }
console.log('Всё сходится');
