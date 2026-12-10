// Дубли (10.12): прогон К5 «Монтажный план» на записи с переключателем fx_retake_window вкл. и выкл. — какие куски вырезаны как дубли.
// node n8n/tests/retake_check.js n8n/К5_Монтажный_план.js n8n/tests/data_2026-12-10.json.gz [--fx=fx_align,...]
const fs = require('fs'), zlib = require('zlib');
const [codeFile, dataFile] = process.argv.slice(2).filter(a => !a.startsWith('--'));
const fxOn = ((process.argv.find(a => a.startsWith('--fx=')) || '').split('=')[1] || '').split(',').filter(Boolean);
const D = JSON.parse(zlib.gunzipSync(fs.readFileSync(dataFile)).toString('utf8'));
const W = D.words.map(([s, e, t]) => ({ s, e, t }));
const txt = (a, b) => W.filter(w => w.s >= a && w.s < b).map(w => w.t).join(' ');
const code = fs.readFileSync(codeFile, 'utf8');
function run(on) {
  const dir = Object.assign({ id: 'news', name: 'Без сказок', fx_retake_window: on ? 'TRUE' : 'FALSE' }, Object.fromEntries(fxOn.map(k => [k, 'TRUE'])));
  const nodes = { 'Загрузить эпизод': [{ json: { id: 'replay', direction_id: 'news', script: D.script } }], 'Расшифровка готова': [{ json: { words: D.words.map(([s, e, t]) => ({ text: t, start: s, end: e })) } }],
    'Звук для расшифровки': [{ json: { screen_share: 0.08 } }], 'Направления': [{ json: dir }] };
  const $ = (n) => ({ first: () => nodes[n][0], all: () => nodes[n] });
  const ins = D.script.inserts.map(i => ({ json: { marker: String(i.marker), kind: i.kind, path: '/x/ins_' + i.marker, status: 'ok', note: '', spec: {} } }));
  const t0 = Date.now(); const out = new Function('$', '$input', 'Buffer', code)($, { all: () => ins }, Buffer)[0].json;
  return { out, ms: Date.now() - t0 };
}
const fmt = (ms) => (ms / 1000).toFixed(1);
const off = run(false), on = run(true);
const cutsOf = (o) => { const k = o.out.edl.keep; const c = []; for (let i = 1; i < k.length; i++) c.push([k[i - 1].out_ms, k[i].in_ms]); return c; };
const A = cutsOf(off), B = cutsOf(on);
const key = (c) => c[0] + '-' + c[1];
const sa = new Set(A.map(key)), sb = new Set(B.map(key));
console.log('выкл: дублей', off.out.stats.retakes, 'вырезано', fmt(off.out.stats.cut_ms), 'с | вкл: дублей', on.out.stats.retakes, 'вырезано', fmt(on.out.stats.cut_ms), 'с | время узла', off.ms, '→', on.ms, 'мс');
console.log('вставок встало: выкл', off.out.stats.inserts_placed, '| вкл', on.out.stats.inserts_placed);
for (const c of B.filter(c => !sa.has(key(c)))) if (c[1] - c[0] > 1500) console.log('+ НОВЫЙ вырез', fmt(c[0]), '→', fmt(c[1]), ':', txt(c[0], c[1]).slice(0, 300), '‖ дальше:', txt(c[1], c[1] + 6000).slice(0, 120));
for (const c of A.filter(c => !sb.has(key(c)))) if (c[1] - c[0] > 1500) console.log('− был вырез', fmt(c[0]), '→', fmt(c[1]), ':', txt(c[0], c[1]).slice(0, 200));
