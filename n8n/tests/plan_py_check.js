// План на Python в К5 (22.12, Главный план 10.3): узел «Монтажный план» сверяет свой план с ответом «План (Python)» или берёт его.
// node n8n/tests/plan_py_check.js n8n/К5_Монтажный_план.js n8n/tests/data_2026-12-10.json.gz
// Проверяет: узла нет — как раньше (stats.plan_py нет); ответ есть, переключатель выключен — монтаж по плану n8n, сверка «совпало»;
// отличие — названо; сервер ответил ошибкой — монтаж по плану n8n и причина в stats; включён — берётся план сервера целиком,
// а без ответа — план n8n. Вставки берутся по имени узла: на входе теперь ответ сервера, а не строки вставок.
const fs = require('fs'), zlib = require('zlib');
const [codeFile, dataFile] = process.argv.slice(2);
const D = JSON.parse(zlib.gunzipSync(fs.readFileSync(dataFile)).toString('utf8'));
const code = fs.readFileSync(codeFile, 'utf8');
function run(py, flag, resume) {
  const dir = Object.assign({ id: 'news', name: 'Без сказок', fx_stinger: 'TRUE', fx_align: 'TRUE', fx_script_align: 'TRUE' }, flag ? { fx_plan_py: flag } : {});
  const ins = D.script.inserts.map(i => ({ json: { marker: String(i.marker), kind: i.kind, path: '/x/ins_' + i.marker + '.jpg', status: 'ok', note: 'n' + i.marker, spec: {} } }));
  const nodes = { 'Загрузить эпизод': [{ json: { id: 'replay', direction_id: 'news', script: D.script } }], 'Расшифровка готова': [{ json: { words: D.words.map(([s, e, t]) => ({ text: t, start: s, end: e })) } }],
    'Звук для расшифровки': [{ json: { screen_share: 0.08 } }], 'Направления': [{ json: dir }], 'Вставки эпизода': ins };
  if (py !== undefined) nodes['План (Python)'] = [{ json: py }];
  if (resume) nodes['Эпизод'] = [{ json: { episode_id: 'replay', resume } }];
  const $ = (n) => { if (!nodes[n]) throw new Error('узел не выполнялся: ' + n); return { first: () => nodes[n][0], all: () => nodes[n] }; };
  return new Function('$', '$input', 'Buffer', code)($, { all: () => (py !== undefined ? nodes['План (Python)'] : ins) }, Buffer)[0].json;
}
let bad = 0;
const ok = (cond, msg) => { console.log((cond ? 'ок  ' : 'ОШИБКА ') + msg); if (!cond) bad++; };
const J = (o) => JSON.parse(JSON.stringify(o)), un = (b) => JSON.parse(Buffer.from(b, 'base64').toString('utf8'));
const base = run();
ok(base.stats.plan_py === undefined && base.stats.inserts_placed > 10, 'узла «План (Python)» нет — как раньше: вставок ' + base.stats.inserts_placed);
const good = () => ({ ok: true, version: 'p1', ms: 1500, plan: { episode_id: 'replay', edl: J(base.edl), chapters_text: base.chapters_text, stats: J(base.stats), meta: J(un(base.meta_b64)) } });
const same = run(good());
ok(same.stats.plan_py && same.stats.plan_py.same === true && !same.stats.plan_py.diff.length && same.stats.plan_py.v === 'p1', 'выключен, планы равны — «совпало»');
ok(JSON.stringify(same.edl) === JSON.stringify(base.edl) && un(same.meta_b64).stats.plan_py.same === true, 'монтаж по плану n8n, итог сверки — в мете выпуска');
const g = good(); g.plan.edl.inserts[3].at_ms += 40; g.plan.edl.keep.pop();
const dif = run(g).stats.plan_py;
ok(dif.same === false && dif.diff.length === 2 && dif.diff.some(x => /^edl\.inserts\[3\]\.at_ms: \d+ → \d+$/.test(x)), 'отличия названы: ' + dif.diff.join('; '));
const e = run({ error: { message: 'connect ECONNREFUSED' } });
ok(e.stats.plan_py.same === false && /ECONNREFUSED/.test(e.stats.plan_py.error) && JSON.stringify(e.edl) === JSON.stringify(base.edl), 'сервер не ответил — план n8n, причина записана');
const p = good(); p.plan.edl.duration_ms = 777; p.plan.stats.cuts = 5;
const on = run(p, 'TRUE');
ok(on.edl.duration_ms === 777 && un(on.edl_b64).duration_ms === 777 && un(on.meta_b64).stats.cuts === 5 && on.stats.plan_by === 'python p1' && on.episode_id === 'replay', 'включён — план сервера целиком');
ok(['episode_id', 'edl', 'chapters_text', 'stats', 'edl_b64', 'meta_b64'].every(k => on[k] !== undefined), 'те же поля, что у плана n8n (их ждут следующие узлы)');
for (const [n, x] of [['ошибка', { error: 'timeout' }], ['пустой ответ', {}], ['план без кусков', { ok: true, plan: { edl: { keep: [] }, stats: {}, meta: {} } }], ['узла нет', undefined]]) {
  const r = run(x, 'TRUE');
  ok(JSON.stringify(r.edl) === JSON.stringify(base.edl) && r.stats.plan_by === undefined, 'включён, но ' + n + ' — запасной ход: план n8n');
}
const rs = good(); rs.plan.edl.duration_ms = 555;
ok(run(rs, 'FALSE', { n: 1, step: 'Монтажный план' }).edl.duration_ms === 555, 'К5 продолжает после сбоя на этом узле — план сервера, хотя переключатель выключен');
ok(JSON.stringify(run(rs, 'FALSE', { n: 1, step: 'Рендер' }).edl) === JSON.stringify(base.edl), 'сбой был на другом узле — план n8n, как обычно');
process.exit(bad ? 1 : 0);
