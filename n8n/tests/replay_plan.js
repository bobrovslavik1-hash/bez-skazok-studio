// Прогон узла К5 «Монтажный план» на сохранённой записи — без n8n и без сервера.
// node n8n/tests/replay_plan.js <код узла .js> <данные .json.gz> [--off] [--failed=9,38,111]
//   --off     — переключатель «Вставки по смыслу речи» (fx_smart_anchors) выключен
//   --failed  — номера вставок, которых «нет» (не сделались в К4)
// Печатает, сколько вставок встало и какие пропущены; рядом пишет <код>.out.json — для сравнения версий.
const fs = require('fs'), zlib = require('zlib');
const [codeFile, dataFile] = process.argv.slice(2).filter(a => !a.startsWith('--'));
const off = process.argv.includes('--off');
const failed = ((process.argv.find(a => a.startsWith('--failed=')) || '').split('=')[1] || '').split(',').filter(Boolean);
const D = JSON.parse(zlib.gunzipSync(fs.readFileSync(dataFile)).toString('utf8'));
const script = D.script;
const ep = { id: 'replay', direction_id: 'news', script };
const tr = { words: D.words.map(([s, e, t]) => ({ text: t, start: s, end: e })) };
const ins = script.inserts.filter(i => !failed.includes(String(i.marker)))
  .map(i => ({ json: { marker: String(i.marker), kind: i.kind, path: '/x/ins_' + i.marker, status: 'ok', note: '', spec: {} } }));
const nodes = {
  'Загрузить эпизод': [{ json: ep }], 'Расшифровка готова': [{ json: tr }], 'Звук для расшифровки': [{ json: { screen_share: 0.08 } }],
  'Направления': [{ json: Object.assign({ id: 'news', name: 'Без сказок' }, off ? { fx_smart_anchors: 'FALSE' } : {},
    // --fx=fx_anchor_order,fx_align — включить переключатели монтажа (как у новостей в Студии)
    Object.fromEntries(((process.argv.find(a => a.startsWith('--fx=')) || '').split('=')[1] || '').split(',').filter(Boolean).map(k => [k, 'TRUE']))) }],
};
const $ = (n) => ({ first: () => nodes[n][0], all: () => nodes[n] });
const out = new Function('$', '$input', 'Buffer', fs.readFileSync(codeFile, 'utf8'))($, { all: () => ins }, Buffer)[0].json;
console.log('вставок встало:', out.stats.inserts_placed, '| пропущено:', out.stats.inserts_missed.map(m => m.marker + ' (' + m.why + ')').join(', ') || '—');
fs.writeFileSync(codeFile + '.out.json', JSON.stringify({ inserts: out.edl.inserts, keep: out.edl.keep, chapters: out.chapters_text, shorts: out.edl.shorts.map(s => s.ranges), srt: out.edl.srt }));
