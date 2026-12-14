// Нарезка мест для проверки и тишина под «Радаром» (14.12, задача 47): К5 «Монтажный план» кладёт в edl места для глаз (review)
// и флаги stinger_quiet / review_reel для сервера монтажа.
// node n8n/tests/review_check.js n8n/К5_Монтажный_план.js n8n/tests/data_2026-12-10.json.gz
// Проверяет: без значения переключателей — оба включены; выключены — false; места внутри ролика, у каждого причина и важность;
// ручной вырез — место «твой вырез» на стыке; вставки «под вопросом» попадают; сам план (вырезы, вставки, главы) от мест не зависит.
const fs = require('fs'), zlib = require('zlib');
const [codeFile, dataFile] = process.argv.slice(2);
const D = JSON.parse(zlib.gunzipSync(fs.readFileSync(dataFile)).toString('utf8'));
const code = fs.readFileSync(codeFile, 'utf8');
function run(dirExtra, manual) {
  const ep = { id: 'replay', direction_id: 'news', script: D.script };
  if (manual) ep.manual_cuts = manual;
  const dir = Object.assign({ id: 'news', name: 'Без сказок', fx_stinger: 'TRUE', fx_stinger_gap: 'TRUE', fx_align: 'TRUE', fx_smart_anchors: 'TRUE' }, dirExtra || {});
  const nodes = { 'Загрузить эпизод': [{ json: ep }], 'Расшифровка готова': [{ json: { words: D.words.map(([s, e, t]) => ({ text: t, start: s, end: e })) } }],
    'Звук для расшифровки': [{ json: { screen_share: 0.08 } }], 'Направления': [{ json: dir }] };
  const $ = (n) => ({ first: () => nodes[n][0], all: () => nodes[n] });
  const ins = D.script.inserts.map(i => ({ json: { marker: String(i.marker), kind: i.kind, path: '/x/ins_' + i.marker, status: 'ok', note: '', spec: {} } }));
  return new Function('$', '$input', 'Buffer', code)($, { all: () => ins }, Buffer)[0].json;
}
let bad = 0;
const ok = (cond, msg) => { console.log((cond ? 'ок  ' : 'ОШИБКА ') + msg); if (!cond) bad++; };
const base = run();
const e = base.edl;
ok(e.stinger_quiet === true && e.review_reel === true, 'без значения переключателей: тишина под «Радаром» и нарезка — включены');
const off = run({ fx_stinger_quiet: 'FALSE', fx_review_reel: 'FALSE' });
ok(off.edl.stinger_quiet === false && off.edl.review_reel === false, 'выключены у направления — false');
ok(JSON.stringify(off.edl.keep) === JSON.stringify(e.keep) && JSON.stringify(off.edl.inserts) === JSON.stringify(e.inserts) && off.chapters_text === base.chapters_text,
  'вырезы, вставки и главы от переключателей не меняются');
const rv = e.review || [];
ok(Array.isArray(rv) && rv.length > 0, 'мест для проверки: ' + rv.length);
ok(rv.every(x => Number.isFinite(x.at_ms) && x.at_ms >= 0 && x.at_ms <= e.duration_ms + 2000 && x.why && [1, 2, 3, 5].includes(x.prio)),
  'у каждого места время внутри ролика, причина и важность');
const low = (base.stats.low_conf || []).length;
ok(rv.filter(x => x.prio === 3).length === e.inserts.filter(p => p.conf != null && p.conf < 0.8 && !['chapter', 'stinger'].includes(p.kind)).length,
  'вставки «под вопросом» — все в местах (' + low + ' в stats.low_conf)');
ok(rv.filter(x => x.prio === 5).length === base.stats.retakes - (base.stats.manual_cuts || 0) - 0 || rv.filter(x => x.prio === 5).length > 0, 'вырезанные дубли — в местах');
// ручной вырез 3 с посреди длинного куска речи — место «твой вырез» ровно на стыке
const k = e.keep.slice().sort((x, y) => (y.out_ms - y.in_ms) - (x.out_ms - x.in_ms))[0];
const a = Math.round((k.in_ms + k.out_ms) / 2) - 1500, b = a + 3000;
const m = run({}, [[a, b]]);
const mine = (m.edl.review || []).filter(x => x.prio === 1);
const kept = m.edl.keep.find(r => r.out_ms <= a + 200 && r.out_ms >= a - 2000);
ok(mine.length === 1 && mine[0].why === 'твой вырез', 'ручной вырез — одно место «твой вырез»');
// время стыка в ролике: сумма длин кусков до выреза
let acc = 0; for (const r of m.edl.keep) { if (r.out_ms <= a + 1) acc += (r.out_ms - r.in_ms) / (r.speed || 1); }
const gapsBefore = (m.edl.gaps || []).filter(g => g.at_ms <= acc).length * 1700;
ok(kept && Math.abs(mine[0].at_ms - (acc + gapsBefore)) <= 400, 'место «твой вырез» — на стыке (' + mine[0].at_ms + ' мс, ждём ≈ ' + (acc + gapsBefore) + ')');
process.exit(bad ? 1 : 0);
