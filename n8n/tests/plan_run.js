// Прогон узла К5 «Монтажный план» на списке случаев (22.12, Главный план 10.3) — для сверки с worker/plan.py.
// node n8n/tests/plan_run.js <код узла .js> <случаи.json> <итоги.json>
// случай: {ep, tr, ins, dirs, au}; итог: {out: {episode_id, edl, chapters_text, stats, meta}} или {err}. Зовёт worker/tests/plan_parity_test.py.
const fs = require('fs');
const [codeFile, casesFile, outFile] = process.argv.slice(2);
const node = new Function('$', '$input', 'Buffer', fs.readFileSync(codeFile, 'utf8'));
const cases = JSON.parse(fs.readFileSync(casesFile, 'utf8'));
const t0 = Date.now();
const res = cases.map((c) => {
  const nodes = { 'Загрузить эпизод': [{ json: c.ep }], 'Расшифровка готова': [{ json: c.tr }], 'Направления': (c.dirs || []).map(json => ({ json })) };
  if (c.au) nodes['Звук для расшифровки'] = [{ json: c.au }];   // нет — как в n8n: узел не выполнялся, обращение к нему падает
  const $ = (n) => { if (!nodes[n]) throw new Error('узел не выполнялся: ' + n); return { first: () => nodes[n][0], all: () => nodes[n] }; };
  try {
    const o = node($, { all: () => (c.ins || []).map(json => ({ json })) }, Buffer)[0].json;
    return { out: { episode_id: o.episode_id, edl: o.edl, chapters_text: o.chapters_text, stats: o.stats, meta: JSON.parse(Buffer.from(o.meta_b64, 'base64').toString('utf8')) } };
  } catch (e) { return { err: String(e && e.message || e) }; }
});
fs.writeFileSync(outFile, JSON.stringify(res));
console.log('JS: случаев ' + cases.length + ', ' + (Date.now() - t0) + ' мс');
