// Дубли по сценарию (18.12, Главный план 5): К5 «Монтажный план» на записи — как сейчас (fx_retake_window) и с fx_script_align.
// Какие вырезы новые, какие пропали, и что сказано вокруг. Отчёт, а не проверка (проверка — script_align_check.js).
// node n8n/tests/script_align_report.js n8n/К5_Монтажный_план.js n8n/tests/data_2026-12-10.json.gz [--all]
const fs = require('fs'), zlib = require('zlib');
const [codeFile, dataFile] = process.argv.slice(2).filter(a => !a.startsWith('--'));
const ALL = process.argv.includes('--all');
const D = JSON.parse(zlib.gunzipSync(fs.readFileSync(dataFile)).toString('utf8'));
const W = D.words.map(([s, e, t]) => ({ s, e, t }));
const txt = (a, b) => W.filter(w => w.s >= a && w.s < b).map(w => w.t).join(' ');
const code = fs.readFileSync(codeFile, 'utf8');
const BASE = { fx_smart_anchors: 'TRUE', fx_hidden_pauses: 'TRUE', fx_align: 'TRUE', fx_review_reel: 'TRUE' };
function run(extra) {
  const dir = Object.assign({ id: 'news', name: 'Без сказок' }, BASE, extra);
  const nodes = { 'Загрузить эпизод': [{ json: { id: 'replay', direction_id: 'news', script: D.script } }], 'Расшифровка готова': [{ json: { words: D.words.map(([s, e, t]) => ({ text: t, start: s, end: e })) } }],
    'Звук для расшифровки': [{ json: { screen_share: 0.05 } }], 'Направления': [{ json: dir }] };
  const $ = (n) => ({ first: () => nodes[n][0], all: () => nodes[n] });
  const ins = D.script.inserts.map(i => ({ json: { marker: String(i.marker), kind: i.kind, path: '/x/ins_' + i.marker, status: 'ok', note: '', spec: {} } }));
  const t0 = Date.now(); const out = new Function('$', '$input', 'Buffer', code)($, { all: () => ins }, Buffer)[0].json;
  return { out, ms: Date.now() - t0 };
}
const fmt = (ms) => { const s = ms / 1000; return Math.floor(s / 60) + ':' + String(Math.floor(s % 60)).padStart(2, '0'); };
const a = run({}), b = run({ fx_script_align: 'TRUE' });
const cutsOf = (o) => { const k = o.out.edl.keep; const c = []; for (let i = 1; i < k.length; i++) c.push([k[i - 1].out_ms, k[i].in_ms]); return c; };
const A = cutsOf(a), B = cutsOf(b);
const ov = (x, ys) => ys.some(y => y[0] < x[1] - 300 && y[1] > x[0] + 300);
const sa = b.out.stats.script_align || {};
console.log(`${dataFile.split('/').pop()}: длина ${fmt(W[W.length - 1].e)} | сейчас: дублей ${a.out.stats.retakes}, вырезано ${(a.out.stats.cut_ms / 1000).toFixed(1)} с | ` +
  `по сценарию: дублей ${b.out.stats.retakes}, вырезано ${(b.out.stats.cut_ms / 1000).toFixed(1)} с, возвратов ${sa.jumps}, уверенных ${sa.found}, под вопросом ${sa.doubt} | ` +
  `вставок ${a.out.stats.inserts_placed} → ${b.out.stats.inserts_placed} | мест в нарезке ${(a.out.edl.review || []).length} → ${(b.out.edl.review || []).length} | ${a.ms} → ${b.ms} мс`);
for (const c of B) if ((ALL || !ov(c, A)) && c[1] - c[0] > 700) console.log('+ новый вырез', fmt(c[0]), `(${((c[1] - c[0]) / 1000).toFixed(1)} с):`, '«' + txt(c[0], c[1]).slice(0, 220) + '»', '‖ дальше: «' + txt(c[1], c[1] + 5000).slice(0, 110) + '»');
for (const c of A) if (!ov(c, B) && c[1] - c[0] > 700) console.log('− пропал вырез', fmt(c[0]), `(${((c[1] - c[0]) / 1000).toFixed(1)} с):`, '«' + txt(c[0], c[1]).slice(0, 220) + '»', '‖ дальше: «' + txt(c[1], c[1] + 5000).slice(0, 110) + '»');
for (const d of sa.doubts || []) console.log('? под вопросом', fmt(d.from), '«' + txt(d.from, d.till).slice(0, 160) + '»', '‖ дальше: «' + txt(d.till, d.till + 4000).slice(0, 100) + '»');
