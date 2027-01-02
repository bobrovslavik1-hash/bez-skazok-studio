// 29.12 (задача 100): «Сразу первая новость» (fx_open_fast) и «Заголовок — из трёх первых новостей» (fx_title_first) в К3, без n8n и без Claude:  node n8n/tests/open_fast_check.js
// 1) «Промпт сценария»: оба выключены — просьба к Claude байт в байт как у живого процесса; включены — правила на месте, перечисления тем и поля cold_open_end в просьбе больше нет;
// 2) «Разбор сценария» на настоящем сценарии 18.12: поле конца вступления убрано, первый шортс — с первого слова выпуска, мнение первого сюжета (в нём «Дальше: …») в шортсы не идёт.
const fs = require('fs'), path = require('path'), zlib = require('zlib');
const DIR = path.join(__dirname, '..');
const cur = f => fs.readFileSync(path.join(DIR, f), 'utf8');
const exec = (code, nodes, input) => {
  const wrap = a => (a || []).map(j => ({ json: j }));
  const $ = n => { if (!(n in nodes)) throw new Error('нет узла ' + n); const it = wrap(nodes[n]); return { first: () => it[0], all: () => it }; };
  return new Function('$', '$input', 'Buffer', code)($, { all: () => wrap(input), first: () => wrap(input)[0] }, Buffer).map(x => x.json);
};
const T0 = Date.now(); Date.now = () => T0;      // 01.01: в просьбе есть число и час — сравниваем при одном и том же времени
let fails = 0;
const ok = (cond, msg, extra) => { console.log((cond ? 'ОК  ' : 'ОШИБКА ') + msg + (cond || extra === undefined ? '' : '  ' + JSON.stringify(extra).slice(0, 600))); if (!cond) fails++; };

// ---------- 1. Промпт ----------
const conf = { direction_id: 'news', direction_name: 'Без сказок — новости', mode: 'sources', minutes: 30, words: 3900, stories: 12, delivery: 'opinion', style: 'новости', language: 'ru', shorts: 3,
  kinds: ['screenshot', 'source_media', 'quote', 'card', 'number', 'map', 'post', 'callout'], episode_id: 'news-t', chat_id: '1', topic: '' };
const D = over => [Object.assign({ id: 'news', name: 'Без сказок — новости', fx_own_opinion: 'TRUE', fx_cold_open: 'TRUE', fx_smart_inserts: 'TRUE', fx_memory: 'TRUE', fx_day_thought: 'TRUE', memory: [] }, over)];
const M = { materials: 'МАТЕРИАЛ', sources: {}, plan: { mem: true, n_full: 12, n_brief: 2, rubrics: ['brief'] } };
const code = cur('К3_Промпт_сценария.js');
const P = (cf, d, src) => exec(src || code, { 'Конфиг': [Object.assign({}, conf, cf)], 'Старт': [{}], 'Направления': d }, [M])[0];
const live = fs.readdirSync(path.join(DIR, 'живые')).filter(f => f.endsWith('.json')).map(f => JSON.parse(cur('живые/' + f))).find(g => g.id === '3EI9DdyKU9o7XyfK');
const liveCode = live.nodes.find(n => n.name === 'Промпт сценария').parameters.jsCode;
const sets = [{}, { fx_open_event: 'TRUE' }, { fx_no_repeat: 'TRUE', fx_open_event: 'TRUE' }, { fx_cold_open: 'FALSE' }, { fx_day_thought: 'FALSE' }, { fx_own_opinion: 'FALSE' }];
ok(sets.every(s => [{}, { len_variant: 'short', minutes: 15, words: 1950 }, { mode: 'topic', topic: 'тема' }].every(cf => P(cf, D(s)).body.system === P(cf, D(s), liveCode).body.system)),
  'оба выключены — просьба к Claude байт в байт как у живого процесса, во всех ' + sets.length * 3 + ' сочетаниях');
const base = { fx_open_event: 'TRUE', fx_short_main: 'TRUE' };
const off = P({}, D(base)), fast = P({}, D(Object.assign({ fx_open_fast: 'TRUE' }, base))), S = fast.body.system;
ok(!('open_fast' in off) && fast.open_fast === true && fast.short_main === true, 'знак для «Разбора сценария»');
ok(/- НАЧАЛО ВЫПУСКА — сразу первая новость, отдельного вступления НЕТ/.test(S) && /«дальше в выпуске», «сегодня ещё»/.test(S) && /БЕЗ НАЗВАНИЯ КАНАЛА/.test(S), 'правило начала на месте, название канала по-прежнему не звучит');
ok(!/cold_open_end/.test(S) && !/ВСТУПЛЕНИЕ/.test(S) && !/«меню»/.test(S) && !/фраз[аоы]-переход/.test(S), 'о вступлении, перечислении тем и фразе-переходе в просьбе ни слова', (S.match(/.{40}(cold_open_end|ВСТУПЛЕНИЕ|«меню»|фраз[аоы]-переход).{40}/g) || []));
ok(/- ТЕМЫ ВЫПУСКА назови один раз, когда первая новость закончена: последним тезисом opinion первого сюжета/.test(S) && /шортс из мнения первого сюжета \(opinion_of: 1\) не бери/.test(S), 'темы — одной фразой после первой новости, в мнении');
ok(/Звучит в text один раз — последней фразой итога\./.test(S) && !/Звучит в text дважды/.test(S), 'мысль дня — только в итоге');
ok(/кусок фактов из первого сюжета выпуска\. Лучше всего — с самой первой фразы text\. С первого предложения/.test(S), 'первый шортс можно брать с первой фразы');
ok(/ПОРЯДОК СЮЖЕТОВ — по важности/.test(S) && /Сводка ударов за сутки с погибшими и ранеными — второй/.test(S), 'правило порядка осталось');
const facts = P({ delivery: 'facts' }, D(Object.assign({ fx_open_fast: 'TRUE' }, base))).body.system;
ok(/последней фразой text первого сюжета/.test(facts) && !/шортс из мнения первого сюжета/.test(facts), 'подача «только новости» — темы в конце текста первого сюжета');
const short = P({ len_variant: 'short', minutes: 15, words: 1950 }, D(Object.assign({ fx_open_fast: 'TRUE' }, base))).body.system;
ok(/ФОРМАТ «КОРОТКИЙ ВЫПУСК»/.test(short) && !/«Сегодня ещё:»/.test(short) && /- НАЧАЛО ВЫПУСКА/.test(short), 'выпуск на 10–12 минут — тоже без перечисления');
ok([{ fx_cold_open: 'FALSE' }].every(x => !/НАЧАЛО ВЫПУСКА/.test(P({}, D(Object.assign({ fx_open_fast: 'TRUE' }, x))).body.system)) && !('open_fast' in P({ mode: 'topic', topic: 'т' }, D({ fx_open_fast: 'TRUE' }))), 'без холодного открытия и в ролике на тему — как раньше');
const top = P({}, D(Object.assign({ fx_title_first: 'TRUE' }, base))).body.system;
ok(/- ЗАГОЛОВОК = ТРИ ПЕРВЫХ СЮЖЕТА\./.test(top) && /Остальные части — только о втором и третьем сюжетах\./.test(top) && /ТРЕТИЙ сюжет — то, что касается самого зрителя/.test(top), 'заголовок — из трёх первых, третий про самого зрителя');
ok(top.replace(/- ЗАГОЛОВОК = ТРИ ПЕРВЫХ СЮЖЕТА\.[^\n]*\n/, '').replace(' Остальные части — только о втором и третьем сюжетах.', '') === off.body.system, 'кроме этих двух мест, просьба прежняя');

// ---------- 2. Разбор ----------
const S0 = JSON.parse(zlib.gunzipSync(fs.readFileSync(path.join(__dirname, 'kn1_long_1812.json.gz')))).script;
const plain = t => String(t || '').replace(/\s*\[\d+\]/g, '');
const nw = t => plain(t).toLowerCase().replace(/ё/g, 'е').replace(/[^\p{L}\p{N}\s]/gu, ' ').split(/\s+/).filter(Boolean);
const R = (shorts, sign, over) => {
  const s = Object.assign(JSON.parse(JSON.stringify(S0)), { shorts }, over || {});
  const out = exec(cur('К3_Разбор_сценария.js'), { 'Конфиг': [conf], 'Промпт сценария': [Object.assign({ sources: {} }, sign)], 'Промпт отбора': [{}], 'Статьи для чтения': [] }, [{ content: [{ type: 'text', text: JSON.stringify(s) }] }])[0];
  return JSON.parse(Buffer.from(out.script_b64, 'base64').toString('utf8'));
};
const first = nw(S0.segments[0].text), W = t => plain(t).split(/\s+/);
const cut = (n, a, len) => ({ title: 'Кусок ' + (n + 1), start_anchor: W(S0.segments[n].text).slice(a, a + 5).join(' '), end_anchor: plain(S0.segments[n].text).split(/(?<=[.!?…])\s+/).slice(0, len).pop().split(/\s+/).slice(-5).join(' ') });
const op = n => ({ title: 'Мнение ' + n, opinion_of: n, start_anchor: '', end_anchor: '' });
const ON = { short_main: true, open_fast: true };
let r = R([op(4), cut(4, 0, 5), cut(0, 0, 6)], ON);
ok(S0.cold_open_end && !('cold_open_end' in r), 'поля конца вступления в сценарии нет — монтаж не поставит заставку посреди первой новости');
ok(r.shorts[0].title === 'Кусок 1' && r.shorts[0].main && !r.shorts[0].main_auto, 'шортс с первой фразы выпуска — главный, встаёт первым', r.shorts.map(x => x.title));
r = R([op(1), op(4), cut(4, 0, 5)], ON);
ok(r.shorts[0].main_auto && nw(r.shorts[0].start_anchor).join() === first.slice(0, nw(r.shorts[0].start_anchor).length).join() && !r.shorts.some(x => Number(x.opinion_of) === 1) && r.shorts.length === 3,
  'мнение первого сюжета (в конце «Дальше: …») уступило место куску с первого слова выпуска', r.shorts.map(x => x.title));
r = R([cut(4, 0, 5)], { open_fast: true });
ok(!('cold_open_end' in r) && r.shorts.length === 1 && !r.shorts[0].main, 'только «Сразу первая новость», без правила о первом шортсе — шортсы как были');
r = R([cut(4, 0, 5)], {});
ok(r.cold_open_end === S0.cold_open_end, 'выключено — поле на месте');
// 02.01.27 (задача 101): первый абзац кончается обещанием — нарезка о главной новости заканчивается фразой раньше: в длинный из шортсов не переходят
const HEAD = 'Сегодня в 23:01 должна начаться тишина. [1] А в 2:55 ночи энергосистема страны ушла в аварию. Без света остаются больше 420 тысяч семей. Кривой Рог погас полностью, под землёй сотни горняков. [2] Так что это за пауза, перед которой выключают свет и воду?';
const open = (tail) => [Object.assign({}, S0.segments[0], { text: HEAD + ' ' + tail + '\n\nСистемная авария случилась в 2:55. Ночью Россия дважды ударила баллистикой по столице, взрывы были слышны в соседних областях. Света нет до сих пор.' }), ...S0.segments.slice(1)];
const mainOf = (tail, end, sign) => R([{ title: 'Главная', start_anchor: 'Сегодня в 23:01 должна', end_anchor: end }, cut(4, 0, 5), op(4)], sign || ON, { segments: open(tail) }).shorts.find(x => x.title === 'Главная');
for (const [tail, end] of [['Смотрим, куда пришёлся удар, что с водой и что ответил Киев. [3]', 'и что ответил Киев.'], ['Давайте разложу, что тут подтверждено, а что нет.', 'а что нет.'], ['А теперь разберём, кого это коснётся.', 'кого это коснётся.']]) {
  const x = mainOf(tail, end);
  ok(x.main && x.end_anchor.endsWith('выключают свет и воду?') && x.end_promise, 'обещание «' + tail.slice(0, 24) + '…» в нарезку не входит, конец — вопрос', x);
}
let q = mainOf('Мэр говорит, что воду обещают к вечеру.', 'обещают к вечеру.');
ok(q.end_anchor === 'обещают к вечеру.' && !q.end_promise, 'конец — факт: не трогаем', q);
q = mainOf('Смотрим, куда пришёлся удар.', 'Света нет до сих пор.');
ok(q.end_anchor === 'Света нет до сих пор.' && !q.end_promise, 'обещание в середине, дальше факты — не трогаем', q);
q = mainOf('Смотрим, куда пришёлся удар.', 'куда пришёлся удар.', { short_main: true });
ok(!q || !q.end_promise, 'без «Сразу первая новость» — как раньше', q);
console.log(fails ? `\nОШИБОК: ${fails}` : '\nВсё ОК');
process.exit(fails ? 1 : 0);
