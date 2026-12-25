// 22.12 (задача 69, цена выпуска): ответ сценария без пустых полей (COMPACT в «Промпте сценария») — без n8n и без Claude:
//   node n8n/tests/k3_compact_check.js
// На настоящем сценарии 18.12 (kn1_long_1812.json.gz) собираем два ответа модели: «как раньше» — у каждой вставки все поля схемы,
// и сжатый — только заполненные, без source_url, если это адрес самого материала. «Разбор сценария» обязан отдать ОДИН И ТОТ ЖЕ
// сценарий: фабрика вставок (К4), монтаж и Студия разницы не видят. Промпт: правило есть; COMPACT = false — запасной ход, правила нет.
const fs = require('fs'), path = require('path'), zlib = require('zlib');
const DIR = path.join(__dirname, '..');
const cur = f => fs.readFileSync(path.join(DIR, f), 'utf8');
const runSrc = (src, nodes, input) => {
  const wrap = a => (a || []).map(j => ({ json: j }));
  const $ = n => { if (!(n in nodes)) throw new Error('нет узла ' + n); const it = wrap(nodes[n]); return { first: () => it[0], all: () => it }; };
  return new Function('$', '$input', 'Buffer', src)($, { all: () => wrap(input), first: () => wrap(input)[0] }, Buffer).map(x => x.json);
};
let fails = 0;
const ok = (c, m, x) => { console.log((c ? 'ОК  ' : 'ОШИБКА ') + m + (c || x === undefined ? '' : '  ' + JSON.stringify(x).slice(0, 400))); if (!c) fails++; };

// ---------- промпт ----------
const conf = { direction_id: 'news', direction_name: 'Без сказок — новости', mode: 'sources', minutes: 30, words: 3900, stories: 12, delivery: 'opinion', style: 'новости', language: 'ru', shorts: 3,
  kinds: ['screenshot', 'source_media', 'quote', 'card', 'number', 'map', 'post'], episode_id: 'news-test', chat_id: '1', topic: '' };
const D = [{ id: 'news', name: conf.direction_name, fx_own_opinion: 'TRUE', fx_cold_open: 'TRUE', fx_smart_inserts: 'TRUE', fx_locator_map: 'TRUE', fx_map_route: 'TRUE', memory: [] }];
const src = cur('К3_Промпт_сценария.js');
const nodes = { 'Конфиг': [conf], 'Старт': [{}], 'Направления': D };
const sysOn = runSrc(src, nodes, [{ materials: 'М', sources: {} }])[0].body.system;
const off = src.replace('const COMPACT = true;', 'const COMPACT = false;');
const sysOff = runSrc(off, nodes, [{ materials: 'М', sources: {} }])[0].body.system;
const rule = (sysOn.split('\n').find(l => /ПУСТЫЕ ПОЛЯ НЕ ПИШИ/.test(l)) || '') + '\n';
ok(off !== src && rule.length > 100 && sysOn.replace(rule, '') === sysOff, 'промпт: правило «пустые поля не пиши»; COMPACT = false — ровно прежний промпт');
ok(/"inserts":\[\{"marker":"1"/.test(sysOn) && /"from_lon":""/.test(sysOn), 'схема со всеми полями на месте — модель знает, какие поля бывают');

// ---------- разбор: полный и сжатый ответ → один сценарий ----------
const L = JSON.parse(zlib.gunzipSync(fs.readFileSync(path.join(__dirname, 'kn1_long_1812.json.gz'))).toString('utf8')).script;
const F = { marker: '', kind: '', anchor: '', source: '', source_url: '', quote: '', label: '', sub: '', kicker: '', number: '', place: '', diagram: [], query: '', seconds: 6, role: '', person: '', channel: '',
  post_text: '', lang: '', lat: '', lon: '', region: '', country: '', cc: '', place_type: '', strike: false, from_place: '', from_gen: '', from_lat: '', from_lon: '' };
const sources = Object.assign({}, L.sources || {});
const full = L.inserts.filter(i => i.kind !== 'chapter').map(i => { const o = {}; for (const k of Object.keys(F)) o[k] = i[k] === undefined || i[k] === null ? F[k] : i[k]; return o; });
full.forEach(i => { if (i.source && !sources[i.source]) sources[i.source] = { url: i.source_url, source_name: 'x', title: 't' }; });
const empty = v => v === '' || v === null || v === false || (Array.isArray(v) && !v.length);
const compact = full.map(i => { const o = {}; for (const [k, v] of Object.entries(i)) if (!empty(v) && !(k === 'source_url' && v === (sources[i.source] || {}).url)) o[k] = v; return o; });
const pick = (ins, cl) => ({ title: L.title, yt_title: L.yt_title, yt_description: L.yt_description, tags: L.tags, cold_open_end: L.cold_open_end,
  segments: JSON.parse(JSON.stringify(L.segments)), inserts: ins, claims: cl, shorts: JSON.parse(JSON.stringify(L.shorts || [])), chapters: L.chapters });
const clFull = (L.claims || []).map(c => ({ id: c.id, text: c.text, sources: c.sources, status: c.status, official: !!c.official, note: c.note || '' }));
const clShort = clFull.map(c => { const o = Object.assign({}, c); if (!o.official) delete o.official; if (!o.note) delete o.note; return o; });
const parse = a => JSON.parse(Buffer.from(runSrc(cur('К3_Разбор_сценария.js'), { 'Конфиг': [conf], 'Промпт сценария': [{ sources }], 'Промпт отбора': [{}], 'Статьи для чтения': [{}] },
  [{ content: [{ type: 'text', text: JSON.stringify(a) }], stop_reason: 'end_turn' }])[0].script_b64, 'base64').toString('utf8'));
const A = parse(pick(full, clFull)), B = parse(pick(compact, clShort));
const norm = i => JSON.stringify(Object.keys(i).sort().map(k => [k, i[k]]));
ok(A.inserts.length === B.inserts.length && A.inserts.length > 40, 'вставок столько же', [A.inserts.length, B.inserts.length]);
const bad = A.inserts.map((x, n) => [x, B.inserts[n]]).filter(([x, y]) => norm(x) !== norm(y));
ok(!bad.length, 'каждая вставка — поле в поле та же, что при полном ответе', bad.slice(0, 1));
ok(JSON.stringify(A.claims) === JSON.stringify(B.claims), 'лист фактов — тот же');
const rest = x => { const o = Object.assign({}, x); delete o.inserts; delete o.claims; return JSON.stringify(o); };
ok(rest(A) === rest(B), 'остальной сценарий (текст, шортсы, главы, источники) — тот же');
const a = JSON.stringify(pick(full, clFull)).length, b = JSON.stringify(pick(compact, clShort)).length;
ok(b < a * 0.8, 'ответ короче на ' + Math.round((1 - b / a) * 100) + ' % (' + a + ' → ' + b + ' знаков)');
// ---------- «Лист фактов» в Telegram (26.12, задача 87): длинный режем целыми пунктами — оборванную ссылку Telegram не принимает ----------
const longSrc = { A1: { url: 'https://site.example/' + 'новость-'.repeat(20), source_name: 'Сайт', title: 't' } };
const factsOf = (n, len, code) => runSrc(code || cur('К3_Разбор_сценария.js'), { 'Конфиг': [conf], 'Промпт сценария': [{ sources: Object.assign({}, sources, longSrc) }], 'Промпт отбора': [{}], 'Статьи для чтения': [{}] },
  [{ content: [{ type: 'text', text: JSON.stringify(Object.assign(pick(full, []), { claims: Array.from({ length: n }, (_, i) => ({ id: 'C' + (i + 1), text: 'Факт номер ' + (i + 1) + ' ' + 'слово '.repeat(len), sources: ['A1'], status: i % 3 ? 'single' : 'confirmed', note: i % 3 ? 'подтверждает только один сайт' : '' })) })) }], stop_reason: 'end_turn' }])[0].facts_text;
const see = t => t.replace(/<[^>]+>/g, '').length, closed = t => (t.match(/<[abi][ >]/g) || []).length === (t.match(/<\/[abi]>/g) || []).length && !/<[^>]*$/.test(t);
const f1 = factsOf(12, 5), f2 = factsOf(40, 30), shown = (f2.match(/^[🟡🔴]/gmu) || []).length;
ok(see(f1) < 4000 && closed(f1) && !/и ещё/.test(f1) && (f1.match(/^[🟡🔴]/gmu) || []).length === 12, 'лист фактов: короткий — все пункты');
ok(f2.length > 4000 && see(f2) <= 4000 && closed(f2) && shown > 10 && f2.endsWith('\n…и ещё ' + (40 - shown)), 'лист фактов: длинный — целыми пунктами, ссылки закрыты, сказано, сколько ещё', [f2.length, see(f2), shown, f2.slice(-40)]);
console.log(fails ? `\nОШИБОК: ${fails}` : '\nВсё ОК');
process.exit(fails ? 1 : 0);
