// 18.12 (задача 66): «Тест длины: ≈ 12 мин через выпуск» (fx_len_test) и «Подача: мысль дня и заголовок-формула» (fx_day_thought) в К3,
// без n8n и без Claude:  node n8n/tests/len_test_check.js
// 1) «Конфиг»: короткий — заказ 15 мин (≈ 12 мин ролика), обычный — как заказано, выключено / «тема» — поля len_variant нет;
// 2) «Промпт сценария»: выключено — промпт байт в байт как в HEAD; мысль дня — правила и поле day_thought; короткий — 5–6 глав
//    + «Коротко», объём на 6 сюжетов, а не на 12; обычный вариант — без правил короткого;
// 3) «Разбор сценария»: вариант пишется в сценарий (script.len_variant), строки 🧪 и 💡 в «Сценарий готов».
const fs = require('fs'), path = require('path'), { execSync } = require('child_process');
const DIR = path.join(__dirname, '..');
const runSrc = (src, nodes, input) => {
  const wrap = a => (a || []).map(j => ({ json: j }));
  const $ = n => { if (!(n in nodes)) throw new Error('нет узла ' + n); const it = wrap(nodes[n]); return { first: () => it[0], all: () => it }; };
  const $input = { all: () => wrap(input), first: () => wrap(input)[0] };
  return new Function('$', '$input', 'Buffer', src)($, $input, Buffer).map(x => x.json);
};
const cur = f => fs.readFileSync(path.join(DIR, f), 'utf8');
const head = f => { try { return execSync('git show HEAD:n8n/' + f, { cwd: DIR, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }); } catch (e) { return null; } };
const run = (f, nodes, input) => runSrc(cur(f), nodes, input);
const T0 = Date.now(); Date.now = () => T0;      // 01.01: в просьбе есть число и час — сравниваем при одном и том же времени
let fails = 0;
const ok = (cond, msg) => { console.log((cond ? 'ОК  ' : 'ОШИБКА ') + msg); if (!cond) fails++; };

// ---------- 1. Конфиг ----------
const dir = over => Object.assign({ id: 'news', name: 'Без сказок — новости', mode: 'sources', minutes: 30, words_per_min: 130, inserts: 'card,quote', shorts: 3,
  language: 'ru', delivery: 'opinion', sources_on: 'TRUE', fx_len_test: 'FALSE', len_next: '' }, over);
const konf = (over, req) => run('К3_Конфиг.js', { 'Старт': [Object.assign({ direction_id: 'news', minutes: 30, mode: 'sources' }, req)] }, [dir(over)])[0];
let k = konf({ fx_len_test: 'TRUE', len_next: 'short' });
ok(k.len_variant === 'short' && k.minutes === 15 && k.words === 15 * 130 && k.stories === 6, 'короткий: заказ 15 мин, 1950 слов, 6 сюжетов (' + k.minutes + ', ' + k.words + ', ' + k.stories + ')');
k = konf({ fx_len_test: 'TRUE', len_next: 'long' });
ok(k.len_variant === 'long' && k.minutes === 30 && k.words === 3900, 'обычный: как заказано — 30 мин');
k = konf({ fx_len_test: 'TRUE', len_next: '' });
ok(k.len_variant === 'short', 'нет прошлого варианта — первый короткий');
k = konf({ fx_len_test: 'TRUE', len_next: 'short' }, { minutes: 12 });
ok(k.minutes === 12, 'заказ короче 15 мин (12) — не удлиняем');
k = konf({});
ok(!('len_variant' in k) && k.minutes === 30, 'выключено — поля len_variant нет, 30 мин');
k = konf({ fx_len_test: 'TRUE', len_next: 'short' }, { mode: 'topic', topic: 'что-то' });
ok(!('len_variant' in k) && k.minutes === 30, 'ролик на тему — теста длины нет');
const hk = head('К3_Конфиг.js');
if (hk) {
  const strip = o => { const x = Object.assign({}, o); delete x.episode_id; return JSON.stringify(x); };
  const nodes = { 'Старт': [{ direction_id: 'news', minutes: 30, mode: 'sources' }] };
  ok(strip(runSrc(hk, nodes, [dir({})])[0]) === strip(run('К3_Конфиг.js', nodes, [dir({})])[0]), '«Конфиг» без теста — как в HEAD (кроме номера выпуска)');
}

// ---------- 2. Промпт сценария ----------
const conf = { direction_id: 'news', direction_name: 'Без сказок — новости', mode: 'sources', minutes: 30, words: 3900, stories: 12, delivery: 'opinion',
  style: 'новости', language: 'ru', shorts: 3, kinds: ['screenshot', 'source_media', 'quote', 'card', 'number', 'map', 'post', 'callout'] };
const D = over => [Object.assign({ id: 'news', name: 'Без сказок — новости', fx_own_opinion: 'TRUE', fx_cold_open: 'TRUE', fx_smart_inserts: 'TRUE',
  fx_memory: 'FALSE', fx_day_thought: 'FALSE', fx_len_test: 'FALSE', memory: [] }, over)];
const M = { materials: 'МАТЕРИАЛ', sources: {} };
const MP = { materials: 'МАТЕРИАЛ', sources: {}, plan: { mem: true, n_full: 12, n_brief: 2, rubrics: ['brief'] } };
const P = (cf, dirs, m) => run('К3_Промпт_сценария.js', { 'Конфиг': [Object.assign({}, conf, cf)], 'Старт': [{}], 'Направления': dirs }, [m || M])[0].body.system;
const off = P({}, D({}));
ok(!/МЫСЛЬ ДНЯ|КОРОТКИЙ ВЫПУСК|day_thought/.test(off), 'выключено: ни мысли дня, ни короткого формата');
const hs = head('К3_Промпт_сценария.js');
if (hs) {
  const nodes = { 'Конфиг': [conf], 'Старт': [{}], 'Направления': D({}) };
  ok(JSON.stringify(runSrc(hs, nodes, [M])) === JSON.stringify(run('К3_Промпт_сценария.js', nodes, [M])), 'выключено — промпт байт в байт как в HEAD');
  const nodesP = { 'Конфиг': [conf], 'Старт': [{}], 'Направления': D({}) };
  ok(JSON.stringify(runSrc(hs, nodesP, [MP])) === JSON.stringify(run('К3_Промпт_сценария.js', nodesP, [MP])), 'выключено, с памятью выпусков — байт в байт как в HEAD');
}
const day = P({}, D({ fx_day_thought: 'TRUE' }));
ok(/- МЫСЛЬ ДНЯ \(поле day_thought\)/.test(day) && /"day_thought":"…"/.test(day) && /МНЕНИЕ ГЛАВНЫХ СЮЖЕТОВ/.test(day) && /ЗАГОЛОВОК YouTube \(yt_title\) по формуле/.test(day)
  && /«Мобилизация и законы: …»/.test(day) && /главой «Коротко» перед итогом/.test(day), 'мысль дня: правила, поле day_thought, мнение главных, заголовок-формула, рубрики');
ok(!/КОРОТКИЙ ВЫПУСК/.test(day), 'мысль дня без теста длины — без правил короткого');
const facts = P({ delivery: 'facts' }, D({ fx_day_thought: 'TRUE' }));
ok(/МЫСЛЬ ДНЯ/.test(facts) && !/МНЕНИЕ ГЛАВНЫХ СЮЖЕТОВ/.test(facts), 'подача «только новости» — мысль дня есть, правила мнения нет');
const sh = P({ len_variant: 'short', minutes: 15, words: 1950, stories: 6 }, D({ fx_day_thought: 'TRUE', fx_len_test: 'TRUE', fx_memory: 'TRUE' }), MP);
ok(/ФОРМАТ «КОРОТКИЙ ВЫПУСК»/.test(sh) && /возьми 5–6 самых свежих/.test(sh) && /СВЕЖЕСТЬ/.test(sh) && /15–25 секунд \(40–60 слов\)/.test(sh) && / → мысль дня → /.test(sh)
  && /около 12 минут/.test(sh) && /так же, как в обычном/.test(sh) && !/2–3 тезиса/.test(sh) && /3-4 тезиса/.test(sh),
  'короткий: ≈ 12 мин, 5–6 глав + «Коротко», свежее за сутки, вступление 15–25 с с мыслью дня, мнение — как в обычном (3–4 тезиса)');
ok(/на каждый из 6 полноценных сюжетов/.test(sh) && !/на каждый из 12 полноценных/.test(sh), 'короткий: объём на 6 сюжетов, а не на 12 из отбора');
const lg = P({ len_variant: 'long' }, D({ fx_len_test: 'TRUE', fx_memory: 'TRUE' }), MP);
ok(!/КОРОТКИЙ ВЫПУСК/.test(lg) && /на каждый из 12 полноценных сюжетов/.test(lg), 'обычный вариант теста — без правил короткого, объём на 12');
const tp = P({ len_variant: 'short', mode: 'topic', topic: 'тема' }, D({ fx_day_thought: 'TRUE' }));
ok(!/КОРОТКИЙ ВЫПУСК|МЫСЛЬ ДНЯ/.test(tp), 'ролик на тему — ни короткого, ни мысли дня');

// ---------- 3. Разбор сценария ----------
const claude = s => [{ content: [{ type: 'text', text: JSON.stringify(s) }], stop_reason: 'end_turn' }];
const scr = { title: 'Тест', yt_title: 'Удар по мосту. Бронь. Паспорт', day_thought: 'Война всё сильнее бьёт по тылу — и по нашим документам',
  segments: [1, 2, 3, 4, 5].map(i => ({ heading: 'Сюжет ' + i, text: Array.from({ length: 220 }, (_, j) => 'факт' + i + '_' + j).join(' ') + '.', opinion: ['тезис раз', 'тезис два'] }))
    .concat([{ heading: 'Коротко', text: 'Коротко о разном. '.repeat(10) }, { heading: 'Итог', text: 'Итог дня. '.repeat(6) }]),
  claims: [], inserts: [], shorts: [], chapters: [] };
const parse = cf => run('К3_Разбор_сценария.js', { 'Конфиг': [Object.assign({ episode_id: 'news-test', chat_id: '1', topic: '' }, conf, cf)], 'Промпт сценария': [{ sources: {} }],
  'Промпт отбора': [{}], 'Статьи для чтения': [{}] }, claude(scr))[0];
let r = parse({ len_variant: 'short', minutes: 15, words: 1950 });
let saved = JSON.parse(Buffer.from(r.script_b64, 'base64').toString('utf8'));
ok(saved.len_variant === 'short' && /^🎬 ДЛИННЫЙ · снимай горизонтально\n🧪 Тест длины: длинный, но покороче/.test(r.summary) && /💡 Мысль дня: Война всё сильнее/.test(r.summary) && !r.thin,
  'разбор: len_variant в сценарии, 🧪 и 💡 в «Сценарий готов», короткий — не «мало»');
r = parse({ len_variant: 'long' });
ok(JSON.parse(Buffer.from(r.script_b64, 'base64').toString('utf8')).len_variant === 'long' && /🧪 Тест длины: обычный выпуск/.test(r.summary), 'разбор: обычный вариант помечен');
r = parse({});
saved = JSON.parse(Buffer.from(r.script_b64, 'base64').toString('utf8'));
ok(!('len_variant' in saved) && !/🧪/.test(r.summary) && /^📝 Сценарий готов/.test(r.summary.replace(/^🎬[^\n]*\n/, '').replace(/^⚠️[^\n]*\n\n/, '')), 'разбор без теста — без варианта и без строки 🧪');

console.log(fails ? `\nОШИБОК: ${fails}` : '\nВсё ОК');
process.exit(fails ? 1 : 0);
