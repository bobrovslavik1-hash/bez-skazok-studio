// «Ведущий крупно, вставка в углу» (18.12, задача 57): К5 «Монтажный план» ставит layout 'corner' каждому 2-му фото и скрину статьи.
// node n8n/tests/corner_check.js n8n/К5_Монтажный_план.js n8n/tests/data_2026-12-10.json.gz
// Проверяет: выключен (или без значения) — 'corner' нет, план как раньше; включён — 'corner' есть, только у фото и скринов (не у видео),
// это 1-е, 3-е, 5-е… из них по порядку; время, длительность и состав вставок не меняются; без ведущего в кадре — 'corner' нет.
const fs = require('fs'), zlib = require('zlib');
const [codeFile, dataFile] = process.argv.slice(2);
const D = JSON.parse(zlib.gunzipSync(fs.readFileSync(dataFile)).toString('utf8'));
const code = fs.readFileSync(codeFile, 'utf8');
const VIDEO = /\.(mp4|mov|webm|mkv|m4v)$/i;
function run(dirExtra) {
  const ep = { id: 'replay', direction_id: 'news', script: D.script };
  const dir = Object.assign({ id: 'news', name: 'Без сказок', fx_stinger: 'TRUE', fx_stinger_gap: 'TRUE', fx_align: 'TRUE', fx_smart_anchors: 'TRUE',
    fx_fast_redo: 'TRUE', fx_pip_mix: 'TRUE', fx_pip_docs: 'TRUE' }, dirExtra || {});
  const nodes = { 'Загрузить эпизод': [{ json: ep }], 'Расшифровка готова': [{ json: { words: D.words.map(([s, e, t]) => ({ text: t, start: s, end: e })) } }],
    'Звук для расшифровки': [{ json: { screen_share: 0.08 } }], 'Направления': [{ json: dir }] };
  const $ = (n) => ({ first: () => nodes[n][0], all: () => nodes[n] });
  // вставки этого выпуска: у видео с места — .mp4, у фото и скринов — .jpg (как на сервере)
  const ins = D.script.inserts.map((i, n) => ({ json: { marker: String(i.marker), kind: i.kind,
    path: '/x/ins_' + i.marker + (i.kind === 'source_media' && n % 3 === 0 ? '.mp4' : '.jpg'), status: 'ok', note: '', spec: {} } }));
  return new Function('$', '$input', 'Buffer', code)($, { all: () => ins }, Buffer)[0].json;
}
let bad = 0;
const ok = (cond, msg) => { console.log((cond ? 'ок  ' : 'ОШИБКА ') + msg); if (!cond) bad++; };
const base = run();
const off = run({ fx_corner: 'FALSE' });
const on = run({ fx_corner: 'TRUE' });
const lay = (r) => r.edl.inserts.map(i => i.layout);
ok(!lay(base).includes('corner') && !lay(off).includes('corner'), 'без значения и выключен — layout «corner» нет');
ok(JSON.stringify(off.edl.inserts) === JSON.stringify(base.edl.inserts), 'выключен — вставки как раньше');
const corner = on.edl.inserts.filter(i => i.layout === 'corner');
ok(corner.length >= 2, 'включён — «corner» есть: ' + corner.length + ' из ' + on.edl.inserts.length);
ok(corner.every(i => (i.kind === 'screenshot' || i.kind === 'source_media') && !VIDEO.test(i.path)), 'только фото и скрины статей, не видео');
const pool = on.edl.inserts.filter(i => (i.kind === 'screenshot' || i.kind === 'source_media') && !VIDEO.test(i.path) && i.dur_ms >= 2000 && !i.fill);
ok(pool.every((i, n) => (n % 2 === 0) === (i.layout === 'corner')), 'по порядку: 1-е, 3-е, 5-е… — в углу, остальные — как были');
const strip = (r) => JSON.stringify(r.edl.inserts.map(i => [i.marker, i.at_ms, i.dur_ms, i.kind]));
ok(strip(on) === strip(off), 'время, длительность и состав вставок не меняются');
ok(!lay(run({ fx_corner: 'TRUE', host_on_camera: 'FALSE' })).includes('corner'), 'без ведущего в кадре — «corner» нет');
process.exit(bad ? 1 : 0);
