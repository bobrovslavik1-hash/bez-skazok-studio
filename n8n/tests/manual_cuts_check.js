// Ручные вырезы (14.12, задача 46): К5 «Монтажный план» берёт отрезки записи из ep.manual_cuts и вырезает их.
// node n8n/tests/manual_cuts_check.js n8n/К5_Монтажный_план.js n8n/tests/data_2026-12-10.json.gz
// Проверяет: без вырезов план тот же; вырез посреди речи исчезает из keep и укорачивает ролик; формы [от, до], {from_ms, to_ms}
// и строка JSON понимаются; мусор (до < от, не числа) пропускается.
const fs = require('fs'), zlib = require('zlib');
const [codeFile, dataFile] = process.argv.slice(2);
const D = JSON.parse(zlib.gunzipSync(fs.readFileSync(dataFile)).toString('utf8'));
const code = fs.readFileSync(codeFile, 'utf8');
function run(manual) {
  const ep = { id: 'replay', direction_id: 'news', script: D.script };
  if (manual !== undefined) ep.manual_cuts = manual;
  const nodes = { 'Загрузить эпизод': [{ json: ep }], 'Расшифровка готова': [{ json: { words: D.words.map(([s, e, t]) => ({ text: t, start: s, end: e })) } }],
    'Звук для расшифровки': [{ json: { screen_share: 0.08 } }], 'Направления': [{ json: { id: 'news', name: 'Без сказок' } }] };
  const $ = (n) => ({ first: () => nodes[n][0], all: () => nodes[n] });
  const ins = D.script.inserts.map(i => ({ json: { marker: String(i.marker), kind: i.kind, path: '/x/ins_' + i.marker, status: 'ok', note: '', spec: {} } }));
  return new Function('$', '$input', 'Buffer', code)($, { all: () => ins }, Buffer)[0].json;
}
let bad = 0;
const ok = (cond, msg) => { console.log((cond ? 'ок  ' : 'ОШИБКА ') + msg); if (!cond) bad++; };
const base = run(), none = run([]);
ok(JSON.stringify(base.edl.keep) === JSON.stringify(none.edl.keep) && none.stats.manual_cuts === 0, 'пустой список — план тот же, вырезов 0');
// вырез 3 с посреди самого длинного куска речи
const k = base.edl.keep.slice().sort((x, y) => (y.out_ms - y.in_ms) - (x.out_ms - x.in_ms))[0];
const a = Math.round((k.in_ms + k.out_ms) / 2) - 1500, b = a + 3000;
const forms = { 'массив': [[a, b]], 'объект': [{ from_ms: a, to_ms: b }], 'строка JSON': JSON.stringify([[a, b]]),
  'с мусором': [[a, b], [b + 5000, b + 4000], ['x', 'y'], null] };
for (const [name, m] of Object.entries(forms)) {
  const o = run(m);
  const inside = o.edl.keep.some(r => r.in_ms < b - 50 && r.out_ms > a + 50);
  const shorter = base.edl.duration_ms - o.edl.duration_ms;
  ok(!inside && shorter >= 2500 && shorter <= 3500 && o.stats.manual_cuts === 1,
    name + ': отрезок ' + a + '–' + b + ' вырезан, ролик короче на ' + (shorter / 1000).toFixed(1) + ' с, вырезов ' + o.stats.manual_cuts);
}
process.exit(bad ? 1 : 0);
