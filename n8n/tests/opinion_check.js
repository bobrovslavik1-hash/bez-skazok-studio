// Проверка «мнения своими словами» (03.12, план 10г) на настоящей записи 01.12 — без n8n и без сервера.
// node n8n/tests/opinion_check.js n8n/К5_Монтажный_план.js n8n/tests/data_2026-12-01.json.gz
// В сценарии 01.12 разбор шёл сплошным текстом с «Мой разбор…». Здесь он превращается в тезисы (segments[].opinion),
// шортсы, начинавшиеся в разборе, — в шортсы из мнения (opinion_of). Ведущий на записи говорил разбор как есть —
// это и есть «своими словами». Ждём: все блоки мнения найдены, вставок внутри нет, шортсы из мнения вырезаны целиком.
const fs = require('fs'), zlib = require('zlib');
const [codeFile, dataFile] = process.argv.slice(2);
const D = JSON.parse(zlib.gunzipSync(fs.readFileSync(dataFile)).toString('utf8'));
const script = JSON.parse(JSON.stringify(D.script)), opText = {};
script.segments.forEach((sg, i) => {
  const k = sg.text.indexOf('Мой разбор'); if (k < 0) return;
  opText[i] = sg.text.slice(k).replace(/\s*\[\d+\]/g, ''); sg.text = sg.text.slice(0, k).trimEnd();
  sg.opinion = opText[i].split(/(?<=[.!?…])\s+/).filter(x => x.split(/\s+/).length > 3).slice(0, 4).map(x => x.split(/\s+/).slice(0, 8).join(' '));
});
for (const sh of script.shorts) for (const [i, t] of Object.entries(opText)) if (t.includes(sh.start_anchor.slice(0, 25))) { sh.opinion_of = +i + 1; sh.start_anchor = sh.end_anchor = ''; break; }
const nodes = {
  'Загрузить эпизод': [{ json: { id: 'replay', direction_id: 'news', script } }],
  'Расшифровка готова': [{ json: { words: D.words.map(([s, e, t]) => ({ text: t, start: s, end: e })) } }],
  'Звук для расшифровки': [{ json: { screen_share: 0.08 } }], 'Направления': [{ json: { id: 'news', name: 'Без сказок' } }],
};
const $ = (n) => ({ first: () => nodes[n][0], all: () => nodes[n] });
const ins = script.inserts.map(i => ({ json: { marker: String(i.marker), kind: i.kind, path: '/x/ins_' + i.marker, status: 'ok', note: '', spec: {} } }));
const out = new Function('$', '$input', 'Buffer', fs.readFileSync(codeFile, 'utf8'))($, { all: () => ins }, Buffer)[0].json;
const st = out.stats, meta = JSON.parse(Buffer.from(out.meta_b64, 'base64').toString());
const mm = ms => Math.floor(ms / 60000) + ':' + String(Math.floor(ms % 60000 / 1000)).padStart(2, '0');
const W = (out.edl.words || []).map(([s, e, w]) => ({ s, w }));
let bad = 0;
console.log('блоков мнения в сценарии:', Object.keys(opText).length, '| найдено в записи:', (st.opinion || []).length, '| не найдено:', st.opinion_missed);
for (const r of st.opinion || []) {
  const inside = out.edl.inserts.filter(p => p.kind !== 'chapter' && p.at_ms < r.to_ms && p.at_ms + p.dur_ms > r.from_ms).length; bad += inside;
  const said = W.filter(w => w.s >= r.from_ms && w.s < r.to_ms).map(w => w.w);
  console.log(`  сюжет ${r.seg}: ${mm(r.from_ms)}–${mm(r.to_ms)} · вставок внутри: ${inside} · «${said.slice(0, 4).join(' ')} … ${said.slice(-4).join(' ')}»`);
}
for (const s of meta.shorts) {
  const e = out.edl.shorts.find(x => x.name === s.name), d = e.ranges.reduce((a, r) => a + r.out_ms - r.in_ms, 0);
  console.log(' ', s.name, s.opinion ? 'из мнения' : 'из текста', Math.round(d / 1000) + ' с');
}
console.log(bad || st.opinion_missed ? '✗ есть замечания' : '✓ мнение размечено, вставок в нём нет');
