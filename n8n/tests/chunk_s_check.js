// Куски по 2 минуты (15.12, задача 52, правка 3): К5 «Монтажный план» кладёт edl.chunk_s = 120 для сервера монтажа.
// node n8n/tests/chunk_s_check.js n8n/К5_Монтажный_план.js n8n/tests/data_2026-12-10.json.gz
// Проверяет: без значения переключателя — 120; включён — 120; выключен — chunk_s нет (сервер монтажа берёт 240, как раньше);
// вырезы, вставки и главы от переключателя не меняются.
const fs = require('fs'), zlib = require('zlib');
const [codeFile, dataFile] = process.argv.slice(2);
const D = JSON.parse(zlib.gunzipSync(fs.readFileSync(dataFile)).toString('utf8'));
const code = fs.readFileSync(codeFile, 'utf8');
function run(dirExtra) {
  const ep = { id: 'replay', direction_id: 'news', script: D.script };
  const dir = Object.assign({ id: 'news', name: 'Без сказок', fx_stinger: 'TRUE', fx_stinger_gap: 'TRUE', fx_align: 'TRUE', fx_smart_anchors: 'TRUE', fx_fast_redo: 'TRUE' }, dirExtra || {});
  const nodes = { 'Загрузить эпизод': [{ json: ep }], 'Расшифровка готова': [{ json: { words: D.words.map(([s, e, t]) => ({ text: t, start: s, end: e })) } }],
    'Звук для расшифровки': [{ json: { screen_share: 0.08 } }], 'Направления': [{ json: dir }] };
  const $ = (n) => ({ first: () => nodes[n][0], all: () => nodes[n] });
  const ins = D.script.inserts.map(i => ({ json: { marker: String(i.marker), kind: i.kind, path: '/x/ins_' + i.marker, status: 'ok', note: '', spec: {} } }));
  return new Function('$', '$input', 'Buffer', code)($, { all: () => ins }, Buffer)[0].json;
}
let bad = 0;
const ok = (cond, msg) => { console.log((cond ? 'ок  ' : 'ОШИБКА ') + msg); if (!cond) bad++; };
const base = run();
ok(base.edl.chunk_s === 120 && base.edl.chunk_cache === true && base.edl.chunk_by_cuts === true, 'без значения переключателя — куски по 120 с записи (кэш и куски по склейкам включены)');
ok(run({ fx_short_chunks: 'TRUE' }).edl.chunk_s === 120, 'включён — 120');
const off = run({ fx_short_chunks: 'FALSE' });
ok(!('chunk_s' in off.edl), 'выключен — chunk_s нет (сервер монтажа берёт 240, как раньше)');
ok(JSON.stringify(off.edl.keep) === JSON.stringify(base.edl.keep) && JSON.stringify(off.edl.inserts) === JSON.stringify(base.edl.inserts) && off.chapters_text === base.chapters_text,
  'вырезы, вставки и главы от переключателя не меняются');
process.exit(bad ? 1 : 0);
