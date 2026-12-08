// Проверка «Памяти выпусков» и «Второго эшелона» в К3 (08.12) на настоящих материалах 08.12 и паспортах 03–07.12, без n8n и без Claude:
//   node n8n/tests/memory_check.js
// 1) «Промпт отбора» с выключенными переключателями — промпт Haiku без пометок памяти (как до 08.12);
// 2) с памятью: Саров (7.12 — главный, 5.12 — на обложке) — ПОВТОР и «устал»; Storm Shadow, разведка Германии — повтор;
//    свежая новость дня (WSJ: Хегсет и шатдаун) — новая; Haiku просят 15 сюжетов (12 + 3 про запас); /держи Саров — без штрафа;
// 3) «Статьи для чтения»: повторы выпадают, развитие — в «Коротко о вчерашнем», Z-цитата — только дословная;
// 4) «Пакет материалов»: лог для бота, пометки ПАМЯТЬ; 5) свежего мало — рубрики, Z-каналы последними.
const fs = require('fs'), zlib = require('zlib'), path = require('path');
const DIR = path.join(__dirname, '..');
const fx = JSON.parse(zlib.gunzipSync(fs.readFileSync(path.join(__dirname, 'memory_0812.json.gz'))));
const T = new Date(fx.now).getTime(); Date.now = () => T;
const run = (file, nodes, input) => {
  const wrap = a => (a || []).map(j => ({ json: j }));
  const $ = n => { if (!(n in nodes)) throw new Error('нет узла ' + n); const it = wrap(nodes[n]); return { first: () => it[0], all: () => it, itemMatching: i => it[i] || it[0] }; };
  const $input = { all: () => wrap(input), first: () => wrap(input)[0] };
  return new Function('$', '$input', 'Buffer', fs.readFileSync(path.join(DIR, file), 'utf8'))($, $input, Buffer).map(x => x.json);
};
let fails = 0;
const ok = (cond, msg) => { console.log((cond ? 'ОК  ' : 'ОШИБКА ') + msg); if (!cond) fails++; };
const items = fx.items.map(i => Object.assign({}, i, { win_since: fx.since }));
const conf = { direction_id: 'news', direction_name: 'Без сказок — новости', stories: 12, mode: 'sources', minutes: 30, words: 3900 };
const dirOf = (over) => [Object.assign({ id: 'news', fx_smart_sources: 'TRUE', fx_memory: 'TRUE', fx_echelon: 'FALSE', memory: fx.passports, memory_holds: [] }, over)];
// 1. выключено
const off = run('К3_Промпт_отбора.js', { 'Конфиг': [conf], 'Направления': dirOf({ fx_memory: 'FALSE' }) }, items)[0];
const offP = off.body.messages[0].content;
ok(!/ПАМЯТЬ ВЫПУСКОВ|ПОВТОР|РАЗВИТИЕ/.test(offP) && /выбери 12 главных/.test(offP) && !off.memory, 'выключено: промпт Haiku без памяти, 12 сюжетов');
// 2. включено
const on = run('К3_Промпт_отбора.js', { 'Конфиг': [conf], 'Направления': dirOf({}) }, items)[0];
const P = on.body.messages[0].content, M = on.memory;
ok(/выбери 15 главных/.test(P) && /ПАМЯТЬ ВЫПУСКОВ/.test(P) && /Уже рассказали:/.test(P), 'включено: «уже рассказали» и 15 сюжетов (12 + 3 про запас)');
const rowOf = re => M.rows.filter(r => re.test(r.t));
const sar = rowOf(/Сарове|Саров/i);
ok(sar.length >= 2 && sar.filter(r => r.cls === 'rep').length >= 2 && sar.some(r => r.fat), 'Саров: повтор и «тема устала» (' + sar.map(r => r.cls + (r.fat ? '⛔' : '')).join(', ') + ')');
ok((M.fatigue || []).some(t => /Саров/.test(t)) && M.fatigue.length === 1, 'устала только тема Сарова: ' + JSON.stringify(M.fatigue));
ok(rowOf(/Storm Shadow/i).every(r => ['rep', 'devp'].includes(r.cls)) && rowOf(/Storm Shadow/i).some(r => r.cls === 'rep'), 'Storm Shadow (было 7.12) — повтор');
ok(rowOf(/Разведка Германии/i).every(r => r.cls === 'rep'), 'Разведка Германии (было 7.12) — повтор');
ok(!M.rows.some(r => /WSJ: глава Пентагона/.test(r.t)), 'WSJ: Хегсет и шатдаун — новая (с прошлым не совпала)');
const repLine = P.split('\n').filter(l => /⟲ ПОВТОР/.test(l)), firstRep = P.split('МАТЕРИАЛЫ:\n')[1].split('\n').findIndex(l => /⟲ ПОВТОР/.test(l));
ok(repLine.length >= 3 && firstRep > P.split('МАТЕРИАЛЫ:\n')[1].split('\n').length - repLine.length - 1, 'повторы — в конце списка (' + repLine.length + ')');
const held = run('К3_Промпт_отбора.js', { 'Конфиг': [conf], 'Направления': dirOf({ memory_holds: [{ id: 1, words: 'Саров', until: '2026-12-11T00:00:00Z' }] }) }, items)[0];
ok(held.memory.rows.filter(r => /Саров/i.test(r.t)).every(r => r.cls === 'hold' && !r.fat), '/держи Саров — тема без штрафа');
// 3. второй эшелон: Рыбарь и Минобороны как «Пропаганда для разбора»
const itemsZ = items.map(i => ['Рыбарь', 'Минобороны РФ'].includes(i.source_name) ? Object.assign({}, i, { source_role: 'propaganda' }) : i);
const ech = run('К3_Промпт_отбора.js', { 'Конфиг': [conf], 'Направления': dirOf({ fx_echelon: 'TRUE' }) }, itemsZ)[0];
const EP = ech.body.messages[0].content;
ok(!EP.split('МАТЕРИАЛЫ:\n')[1].split('\n').some(l => / \| (Рыбарь|Минобороны РФ) /.test(l)) && /ПОСТЫ Z-КАНАЛОВ/.test(EP), 'пропаганда — не в общем списке, а в разделе для рубрики Z');
const byLead = {}; Object.entries(ech.clusters).forEach(([L, m]) => m.forEach(x => { byLead[x] = L; }));
const L = id => Number(byLead[id] || id);
const find = re => { const it = itemsZ.find(i => re.test(i.title + ' ' + i.summary)); if (!it) throw new Error('нет ' + re); return L(String(it.id)); };
const z0 = ech.echelon.z.find(z => z.fact) || ech.echelon.z[0], post = itemsZ.find(i => String(i.id) === z0.id), words = String(post.content || post.summary).split(/\s+/);
const R = ech.memory.rows, pick = (cls, re) => { const r = R.find(x => x.cls === cls && re.test(x.t)); if (!r) throw new Error('нет строки ' + cls + ' ' + re); return Number(r.id); };
const haiku = { stories: [
  { title: 'Хегсет и шатдаун', why: 'главное', ids: [find(/WSJ: глава Пентагона/)] },
  { title: 'Саров', why: 'ядерный центр', ids: [pick('rep', /Сарове/)] },
  { title: 'Самолёт Минюста снова в Москве', why: 'загадка', ids: [pick('dev', /Минюста/)] },
  { title: 'Storm Shadow', why: 'оружие', ids: [pick('rep', /Storm Shadow/)] },
  { title: 'Винница', why: 'жертвы', ids: [find(/Виннице/)] },
].concat(itemsZ.filter(i => ['ua_media', 'world'].includes(i.source_role)).slice(0, 8).map((i, k) => ({ title: 'Сюжет ' + k, why: 'x', ids: [Number(i.id)] }))),
  z: [{ id: Number(z0.id), quote: words.slice(5, 17).join(' ') }, { id: Number(ech.echelon.z.find(z => z !== z0).id), quote: 'этих слов нет в посте вообще никаких' }], resonance: 0, promise: null, fake: null };
const nodes = { 'Конфиг': [conf], 'Направления': dirOf({ fx_echelon: 'TRUE' }), 'Промпт отбора': [ech], 'Материалы за сутки': itemsZ };
const sd = run('К3_Статьи_для_чтения.js', nodes, [{ content: [{ type: 'text', text: JSON.stringify(haiku) }] }]);
const st = {}; sd.forEach(j => { st[j.story] = st[j.story] || j; });
ok(!Object.values(st).some(j => /^(Саров|Storm Shadow)$/.test(j.story_title)), 'повторы (Саров, Storm Shadow) выпали из сценария');
ok(Object.values(st).some(j => j.story_title === 'Самолёт Минюста снова в Москве' && j.cls === 'dev' && /Коротко о вчерашнем/.test(j.memo)), 'самолёт Минюста — развитие → «Коротко о вчерашнем»');
ok(st[1] && st[1].story_title === 'Хегсет и шатдаун', 'начало выпуска — свежая новость');
// свежего хватает (10 из 12, порог 8) — второй эшелон не нужен: Z-каналы — самый последний вариант (Алекс 08.12)
ok(sd[0].plan.rep_dropped >= 2 && !sd[0].plan.rubrics.length && !sd.some(j => j.rubric), 'свежего хватает: повторов убрано ' + sd[0].plan.rep_dropped + ', рубрик нет (свежих ' + sd[0].plan.fresh + ', порог ' + sd[0].plan.threshold + ')');
// 4. пакет материалов и лог
const pm = run('К3_Пакет_материалов.js', Object.assign({}, nodes, { 'Статьи для чтения': sd }), sd.map(() => ({})))[0];
ok(/Память выпусков/.test(pm.memory_text) && /Не взял/.test(pm.memory_text) && /⟲/.test(pm.memory_text) && /не понадобился/.test(pm.memory_text) && pm.memory_text.length < 4000, 'лог для бота: что взял, что ушло в повтор, эшелон не понадобился (' + pm.memory_text.length + ' знаков)');
ok(/ПАМЯТЬ: РАЗВИТИЕ/.test(pm.materials) && !/РУБРИКА/.test(pm.materials), 'материалы для Opus: пометка ПАМЯТЬ, без рубрик');
ok(pm.plan.n_brief === 1 && pm.plan.n_full >= 5, 'план: полноценных ' + pm.plan.n_full + ', коротких ' + pm.plan.n_brief);
// 5. свежего мало (4 из 12): рубрики по очереди, Z-каналы — последними; выдуманная цитата отброшена
const haiku2 = Object.assign({}, haiku, { stories: haiku.stories.slice(0, 7) });
const sd2 = run('К3_Статьи_для_чтения.js', nodes, [{ content: [{ type: 'text', text: JSON.stringify(haiku2) }] }]);
ok(sd2[0].plan.fresh < sd2[0].plan.threshold && sd2.filter(j => j.rubric === 'z').length === 1 && (!z0.fact || sd2.some(j => j.rubric === 'z_fact')), 'свежего мало (' + sd2[0].plan.fresh + '): рубрика Z — одна цитата (дословная), выдуманная отброшена' + (z0.fact ? '; есть факт к цитате' : ''));
ok(sd2[0].plan.rubrics.includes('z') && sd2[0].plan.rubrics.includes('number') && sd2[0].plan.rubrics.indexOf('z') < sd2[0].plan.rubrics.indexOf('number'), 'план: рубрики ' + sd2[0].plan.rubrics.join(', '));
const pm2 = run('К3_Пакет_материалов.js', Object.assign({}, nodes, { 'Статьи для чтения': sd2 }), sd2.map(() => ({})))[0];
ok(/РУБРИКА «Что сегодня несут в Z-каналах», цитата 1\. ЦИТАТА/.test(pm2.materials) && /Второй эшелон: .*Z-каналы/.test(pm2.memory_text), 'материалы для Opus: рубрика Z с цитатой; в логе — «Второй эшелон»');
console.log(fails ? `\nОШИБОК: ${fails}` : '\nВсё ОК');
process.exit(fails ? 1 : 0);
