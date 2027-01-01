// 29.12 (задача 100): «Первая нарезка — главная новость» (fx_short_main) в К3, без n8n и без Claude:  node n8n/tests/short_main_check.js
// 1) «Промпт сценария»: выключено — ответ узла байт в байт как без правила и без знака short_main; включено — правило есть, остальное не тронуто;
// 2) «Разбор сценария» на настоящем сценарии 18.12: модель дала кусок главной новости не первым — переставлен; дала только мнение главного сюжета —
//    оно первым; не дала или взяла вступление — кусок берёт код: после фразы-перехода, 30–60 секунд, конец — на конце предложения; мнение остаётся;
//    вступление отдельной главой, нет cold_open_end, пустой список, всё выключено.
const fs = require('fs'), path = require('path'), zlib = require('zlib');
const DIR = path.join(__dirname, '..');
const cur = f => fs.readFileSync(path.join(DIR, f), 'utf8');
const run = (f, nodes, input) => {
  const wrap = a => (a || []).map(j => ({ json: j }));
  const $ = n => { if (!(n in nodes)) throw new Error('нет узла ' + n); const it = wrap(nodes[n]); return { first: () => it[0], all: () => it }; };
  return new Function('$', '$input', 'Buffer', cur(f))($, { all: () => wrap(input), first: () => wrap(input)[0] }, Buffer).map(x => x.json);
};
const T0 = Date.now(); Date.now = () => T0;      // 01.01: в просьбе есть число и час — сравниваем при одном и том же времени
let fails = 0;
const ok = (cond, msg, extra) => { console.log((cond ? 'ОК  ' : 'ОШИБКА ') + msg + (cond || extra === undefined ? '' : '  ' + JSON.stringify(extra).slice(0, 600))); if (!cond) fails++; };

// ---------- 1. Промпт ----------
const conf = { direction_id: 'news', direction_name: 'Без сказок — новости', mode: 'sources', minutes: 30, words: 3900, stories: 12, delivery: 'opinion', style: 'новости', language: 'ru', shorts: 3,
  kinds: ['screenshot', 'source_media', 'quote', 'card', 'number', 'map', 'post', 'callout'], episode_id: 'news-t', chat_id: '1', topic: '' };
const D = over => [Object.assign({ id: 'news', name: 'Без сказок — новости', fx_own_opinion: 'TRUE', fx_cold_open: 'TRUE', fx_smart_inserts: 'TRUE', fx_memory: 'TRUE', fx_day_thought: 'TRUE', memory: [] }, over)];
const M = { materials: 'МАТЕРИАЛ', sources: {}, plan: { mem: true, n_full: 12, n_brief: 2, rubrics: ['brief'] } };
const P = (cf, d, m) => run('К3_Промпт_сценария.js', { 'Конфиг': [Object.assign({}, conf, cf)], 'Старт': [{}], 'Направления': d }, [m || M])[0];
const off = P({}, D({})), on = P({}, D({ fx_short_main: 'TRUE' }));
ok(!('short_main' in off) && !/ПЕРВЫЙ ШОРТС/.test(off.body.system) && JSON.stringify(off) === JSON.stringify(P({}, D({ fx_short_main: 'FALSE' }))), 'выключено — ни правила, ни знака');
ok(on.short_main === true && /- ПЕРВЫЙ ШОРТС \(первый в списке shorts\) — ВСЕГДА О ГЛАВНОЙ НОВОСТИ ДНЯ: кусок фактов из первого сюжета/.test(on.body.system) && /\(cold_open_end\)/.test(on.body.system.match(/- ПЕРВЫЙ ШОРТС[^\n]*/)[0])
  && /шортс из мнения — среди них/.test(on.body.system), 'включено — правило и знак для «Разбора сценария»');
ok(on.body.system.replace(/- ПЕРВЫЙ ШОРТС[^\n]*\n/, '') === off.body.system && JSON.stringify(on.plan) === JSON.stringify(off.plan), 'кроме одной строки, просьба к Claude прежняя: две другие нарезки он выбирает как раньше');
ok(!/ПЕРВЫЙ ШОРТС/.test(P({ mode: 'topic', topic: 'тема' }, D({ fx_short_main: 'TRUE' })).body.system), 'ролик на тему — как раньше');
const facts = P({ delivery: 'facts' }, D({ fx_short_main: 'TRUE' })).body.system.match(/- ПЕРВЫЙ ШОРТС[^\n]*/)[0];
ok(!/мнени/.test(facts), 'подача «только новости» — о мнении ни слова');
ok(!/cold_open_end/.test(P({}, D({ fx_short_main: 'TRUE', fx_cold_open: 'FALSE' })).body.system.match(/- ПЕРВЫЙ ШОРТС[^\n]*/)[0]), 'без холодного открытия — без ссылки на его поле');
ok(!('plan' in P({}, D({}), { materials: 'М', sources: {} })), 'без памяти выпусков поля plan по-прежнему нет');

// ---------- 2. Разбор ----------
const S0 = JSON.parse(zlib.gunzipSync(fs.readFileSync(path.join(__dirname, 'kn1_long_1812.json.gz')))).script;
const plain = t => String(t || '').replace(/\s*\[\d+\]/g, '');
const nw = t => plain(t).toLowerCase().replace(/ё/g, 'е').replace(/[^\p{L}\p{N}\s]/gu, ' ').split(/\s+/).filter(Boolean);
const R = (shorts, over, flag) => {
  const s = Object.assign(JSON.parse(JSON.stringify(S0)), { shorts }, over || {});
  const out = run('К3_Разбор_сценария.js', { 'Конфиг': [conf], 'Промпт сценария': [flag === false ? { sources: {} } : { sources: {}, short_main: true }], 'Промпт отбора': [{}], 'Статьи для чтения': [] },
    [{ content: [{ type: 'text', text: JSON.stringify(s) }] }])[0];
  return { s: JSON.parse(Buffer.from(out.script_b64, 'base64').toString('utf8')), sum: out.summary };
};
const main = { title: 'Крымский мост', start_anchor: 'Мониторинговый канал «Крымский ветер» сообщает: взрывы', end_anchor: 'в обе стороны.' };
const bron = { title: 'Бронь', start_anchor: S0.segments[4].text.replace(/\s*\[\d+\]/g, '').split(/\s+/).slice(0, 5).join(' '), end_anchor: '' };
bron.end_anchor = plain(S0.segments[4].text).split(/(?<=[.!?…])\s+/).slice(0, 5).pop().split(/\s+/).slice(-5).join(' ');
const op = n => ({ title: 'Мнение ' + n, opinion_of: n, start_anchor: '', end_anchor: '' });
const titles = r => r.s.shorts.map(x => x.title + (x.main ? '*' : '') + (x.main_auto ? '+' : ''));

let r = R([bron, op(4), main]);
ok(titles(r).join() === 'Крымский мост*,Бронь,Мнение 4' && /Первый шортс — о главной новости дня\. Тест/.test(r.sum), 'главная новость стояла третьей — теперь первая, порядок остальных прежний', titles(r));
r = R([main, bron, op(4)]);
ok(titles(r).join() === 'Крымский мост*,Бронь,Мнение 4', 'стояла первой — ничего не меняется', titles(r));
r = R([bron, op(1), op(4)]);
ok(titles(r).join() === 'Мнение 1*,Бронь,Мнение 4', 'о главной новости — только мнение: оно и становится первым', titles(r));
r = R([op(1), bron, main]);
ok(titles(r).join() === 'Крымский мост*,Мнение 1,Бронь', 'есть и факты, и мнение — первыми факты', titles(r));

// не дала — берём сами
const flat = nw(S0.segments[0].text), ce = nw(S0.cold_open_end);
const from = flat.findIndex((_, i) => ce.every((w, k) => flat[i + k] === w)) + ce.length;
const auto = (r, seg, start) => {
  const x = r.s.shorts[0], F = nw(S0.segments[seg].text), a = nw(x.start_anchor), b = nw(x.end_anchor);
  const i = F.findIndex((_, k) => a.every((w, j) => F[k + j] === w)), j = F.findIndex((_, k) => k >= i && b.every((w, q) => F[k + q] === w)) + b.length;
  return { ok: x.main && x.main_auto && i === start && j - i >= 61 && j - i <= 141 && /[.!?…]["»”)]*$/.test(x.end_anchor), i, n: j - i, x };
};
r = R([bron, op(4), { title: 'Германия', start_anchor: plain(S0.segments[8].text).split(/\s+/).slice(0, 5).join(' '), end_anchor: plain(S0.segments[8].text).split(/(?<=[.!?…])\s+/).slice(0, 5).pop().split(/\s+/).slice(-5).join(' ') }]);
let a = auto(r, 0, from);
ok(a.ok && /^Politico пишет со ссылкой/.test(a.x.start_anchor) && r.s.shorts.length === 3, 'не дала — берём начало сюжета сразу после вступления: ' + a.n + ' слов, конец на точке', a);
ok(titles(r).slice(1).join() === 'Бронь,Мнение 4' && /кусок выбрал сам/.test(r.sum), 'место уступил последний шортс из текста, мнение осталось', titles(r));
r = R([{ title: 'Из вступления', start_anchor: 'Крымский мост снова под ударом:', end_anchor: 'начинаем с Крыма.' }, op(4), bron]);
ok(auto(r, 0, from).ok && titles(r).slice(1).join() === 'Мнение 4,Бронь', 'залезла во вступление с «меню» — вместо него кусок сюжета', titles(r));
r = R([bron, op(4), { title: 'Нет такого', start_anchor: 'этих слов в тексте нет', end_anchor: 'и этих нет' }]);
ok(auto(r, 0, from).ok && titles(r).slice(1).join() === 'Бронь,Мнение 4', 'на вылет — шортс, которого нет в тексте', titles(r));
r = R([op(4), op(5), op(6)]);
ok(auto(r, 0, from).ok && titles(r).slice(1).join() === 'Мнение 4,Мнение 5', 'все три — мнения: главная новость и два первых', titles(r));
r = R([]);
ok(auto(r, 0, from).ok && r.s.shorts.length === 1, 'список пустой — хотя бы главная новость есть');
r = R([bron], { cold_open_end: 'слова которых нет' });
a = r.s.shorts[0];
ok(a.main_auto && r.s.shorts.length === 2 && nw(a.start_anchor).length >= 4, 'конца вступления модель не назвала — начинаем с целого предложения после ≈50 слов', a);
// вступление отдельной главой
const cut = S0.segments[0].text.indexOf('Politico пишет'), two = JSON.parse(JSON.stringify(S0.segments));
two.splice(0, 1, { heading: 'Вступление', text: S0.segments[0].text.slice(0, cut).trim() }, { heading: 'Крымский мост', text: S0.segments[0].text.slice(cut), opinion: ['раз', 'два'] });
r = R([bron, op(5)], { segments: two });
ok(r.s.shorts[0].main_auto && /^Politico пишет/.test(r.s.shorts[0].start_anchor) && r.s.shorts[0].title === 'Крымский мост', 'вступление отдельной главой — главный сюжет второй по счёту', r.s.shorts[0]);
r = R([bron, op(2)], { segments: two });
ok(r.s.shorts[0].opinion_of === 2 && r.s.shorts[0].main, '…и мнение считаем от него же', titles(r));

// выключено — шортсы как раньше
r = R([bron, op(4), main], {}, false);
ok(titles(r).join() === 'Бронь,Мнение 4,Крымский мост' && !/Первый шортс/.test(r.sum), 'выключено — порядок и сообщение прежние', titles(r));
console.log(fails ? `\nОШИБОК: ${fails}` : '\nВсё ОК');
process.exit(fails ? 1 : 0);
