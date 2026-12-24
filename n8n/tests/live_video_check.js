// Процесс n8n «Студия · 🎬 Claude смотрит видео» (23.12, задача 76): граф и код узла «Запрос» — потолки ставит он, а не тот, кто прислал.
//   node n8n/tests/live_video_check.js
const fs = require('fs'), path = require('path');
const w = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'Студия_Claude_смотрит_видео.json'), 'utf8'));
let bad = 0;
const ok = (c, t) => { console.log((c ? '✅ ' : '❌ ') + t); if (!c) bad++; };
const by = Object.fromEntries(w.nodes.map(n => [n.name, n]));
const hook = by['Студия просит'], http = by['Claude'];
ok(hook.parameters.authentication === 'headerAuth' && hook.parameters.path === 'studio-live-video' && hook.webhookId === 'studio-live-video', 'вход закрыт ключом, адрес — как в claude.py');
const claudePy = fs.readFileSync(path.join(__dirname, '..', '..', 'studio', 'app', 'claude.py'), 'utf8');
ok(claudePy.includes("WEBHOOK = '/webhook/studio-live-video'"), 'Студия зовёт этот же адрес');
ok(w.connections['Студия просит'].main[0][0].node === 'Запрос' && w.connections['Запрос'].main[0][0].node === 'Claude' && hook.parameters.responseMode === 'lastNode', 'связи: вход → Запрос → Claude → ответ');
ok(http.onError === 'continueRegularOutput' && http.retryOnFail && http.credentials.anthropicApi && w.settings.saveDataSuccessExecution === 'all', 'ошибка Claude вернётся ответом, запуски сохраняются для расходов');
const run = (body) => new Function('$input', by['Запрос'].parameters.jsCode)({ first: () => ({ json: { body } }) })[0].json;
const img = (n, type = 'image/jpeg') => ({ type: 'image', source: { type: 'base64', media_type: type, data: 'A'.repeat(n) } });
const r = run({ episode_id: 'news-1', purpose: 'live_look', body: { model: 'claude-sonnet-5-6', effort: 'medium', max_tokens: 999999, system: 'режиссёр', messages: [{ role: 'user', content: [{ type: 'text', text: 'кадр' }, img(100)] }] } });
ok(r.body.model === 'claude-sonnet-5-6' && r.body.max_tokens === 16000 && r.body.output_config.effort === 'medium' && r.body.messages[0].content.length === 2 && r.episode_id === 'news-1' && r.images === 1, 'обычный запрос: текст и кадры доходят, потолок свой');
ok(run({ body: { model: 'claude-opus-5-6', system: 's', messages: [{ content: 'x' }] } }).body.model === 'claude-sonnet-5-6', 'чужая модель — Sonnet');
const h = run({ body: { model: 'claude-haiku-5-5', effort: 'high', system: 's', messages: [{ content: 'x' }] } });
ok(h.body.model === 'claude-haiku-5-5' && !h.body.output_config, 'Haiku — без параметра effort');
const many = run({ body: { system: 's', messages: [{ content: [...Array(150)].map(() => img(10)).concat([img(10, 'image/svg+xml'), { type: 'image', source: { type: 'url', url: 'http://x' } }, img(500000), { type: 'document' }, null]) }, { content: 'второе письмо' }] } });
ok(many.body.messages.length === 1 && many.body.messages[0].content.length === 100, 'больше 100 кадров, чужие форматы, адреса и огромные картинки — отрезаны');
ok(run({ body: { system: 's', messages: [{ content: 'я'.repeat(500000) }] } }).body.messages[0].content[0].text.length === 220000, 'длинный текст обрезан');
// сценарий и отбор (задача 79): модели и потолки процесса К3
const sc = run({ episode_id: 'news-1', purpose: 'script-write', body: { model: 'claude-opus-5-5', max_tokens: 64000, output_config: { effort: 'low' }, system: 'п'.repeat(50000), messages: [{ role: 'user', content: 'м'.repeat(400000) }] } });
ok(sc.body.model === 'claude-opus-5-5' && sc.body.max_tokens === 64000 && sc.body.output_config.effort === 'low' && sc.body.system.length === 50000 && sc.body.messages[0].content[0].text.length === 400000, 'сценарий: Opus, 64 000, длинный промпт целиком');
const se = run({ purpose: 'script-select', body: { model: 'claude-opus-5-5', max_tokens: 24000, messages: [{ role: 'user', content: 'материалы' }] } });
ok(se.body.max_tokens === 24000 && !('system' in se.body), 'отбор: без system, свой потолок');
const list = (name) => (claudePy.match(new RegExp('^' + name + ' = \\(([^)]*)\\)', 'm')) || [])[1].match(/claude-[\w-]+/g).join();
const allowed = by['Запрос'].parameters.jsCode.match(/SCRIPT \? (\[[^\]]*\]) : (\[[^\]]*\])/);
ok(allowed && allowed[1].match(/claude-[\w-]+/g).join() === list('SCRIPT_MODELS') && allowed[2].match(/claude-[\w-]+/g).join() === list('MODELS'), 'модели в процессе = модели в claude.py');
for (const x of [{}, { body: { system: 's' } }, { body: { messages: [{ content: 'x' }] } }]) { let e = ''; try { run(x); } catch (err) { e = err.message; } ok(/Пустой запрос/.test(e), 'пустой запрос — понятная ошибка'); }
console.log('ИТОГ:', bad ? 'ошибок ' + bad : 'всё прошло');
process.exit(bad ? 1 : 0);
