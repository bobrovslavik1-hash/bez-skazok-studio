// 29.12 (задача 101): «Начало по образцу А / Б» (fx_open_ab), «Дробные числа — круглыми» (fx_say_round), «Вопрос зрителю» (fx_ask) в К3, без n8n и без Claude:  node n8n/tests/open_ab_check.js
// 1) «Промпт сценария»: всё выключено — просьба к Claude байт в байт как после правок 29.12 (задача 100); пять выпусков А, пять Б и по кругу; правило начала, картинок, чисел и вопроса — только своё
// 2) «Разбор сценария» на настоящем сценарии 18.12: образец записан, заголовка первой новости в файле суфлёра нет, первая картинка — с первого слова, вопрос — последним тезисом
const fs = require('fs'), path = require('path'), zlib = require('zlib');
const DIR = path.join(__dirname, '..');
const cur = f => fs.readFileSync(path.join(DIR, f), 'utf8');
const exec = (code, nodes, input) => {
  const wrap = a => (a || []).map(j => ({ json: j }));
  const $ = n => { if (!(n in nodes)) throw new Error('нет узла ' + n); const it = wrap(nodes[n]); return { first: () => it[0], all: () => it }; };
  return new Function('$', '$input', 'Buffer', code)($, { all: () => wrap(input), first: () => wrap(input)[0] }, Buffer);
};
const T0 = Date.now(); Date.now = () => T0;      // 01.01: в просьбе есть число и час — сравниваем при одном и том же времени
let fails = 0;
const ok = (cond, msg, extra) => { console.log((cond ? 'ОК  ' : 'ОШИБКА ') + msg + (cond || extra === undefined ? '' : '  ' + JSON.stringify(extra).slice(0, 700))); if (!cond) fails++; };

// ---------- 1. Промпт ----------
const conf = { direction_id: 'news', direction_name: 'Без сказок — новости', mode: 'sources', minutes: 30, words: 3900, stories: 12, delivery: 'opinion', style: 'новости', language: 'ru', shorts: 3,
  kinds: ['screenshot', 'source_media', 'quote', 'card', 'number', 'map', 'post', 'callout'], episode_id: 'news-t', chat_id: '1', topic: '' };
const D = over => [Object.assign({ id: 'news', name: 'Без сказок — новости', fx_own_opinion: 'TRUE', fx_cold_open: 'TRUE', fx_smart_inserts: 'TRUE', fx_memory: 'TRUE', fx_day_thought: 'TRUE', fx_live_media: 'TRUE',
  fx_open_event: 'TRUE', fx_short_main: 'TRUE', fx_open_fast: 'TRUE', fx_title_first: 'TRUE', memory: [] }, over)];
const M = { materials: 'МАТЕРИАЛ', sources: {}, plan: { mem: true, n_full: 12, n_brief: 2, rubrics: ['brief'] } };
const code = cur('К3_Промпт_сценария.js');
const P = (cf, d, src) => exec(src || code, { 'Конфиг': [Object.assign({}, conf, cf)], 'Старт': [{}], 'Направления': d }, [M])[0].json;
// код живого узла с правками 29.12: уже внесены — второй раз не накладываем
const live = fs.readdirSync(path.join(DIR, 'живые')).filter(f => f.endsWith('.json')).map(f => JSON.parse(cur('живые/' + f))).find(g => g.id === '3EI9DdyKU9o7XyfK');
let prev = live.nodes.find(n => n.name === 'Промпт сценария').parameters.jsCode;
if (!/fx_open_fast/.test(prev)) for (const e of JSON.parse(cur('К3_правки_29.12.json'))['К3'].edits) if (e.node === 'Промпт сценария') prev = prev.replace(e.old, () => e.new);
if (!/fx_open_ab/.test(prev)) {
  const sets = [{}, { fx_open_fast: 'FALSE' }, { fx_no_repeat: 'TRUE' }, { fx_cold_open: 'FALSE' }, { fx_day_thought: 'FALSE' }, { fx_own_opinion: 'FALSE' }, { fx_open_fast: 'FALSE', fx_short_main: 'FALSE', fx_title_first: 'FALSE' }];
  ok(sets.every(s => [{}, { len_variant: 'short', minutes: 15, words: 1950 }, { mode: 'topic', topic: 'тема' }].every(cf => JSON.stringify(P(cf, D(s))) === JSON.stringify(P(cf, D(s), prev)))),
    'всё выключено — просьба к Claude байт в байт как после задачи 100, во всех ' + sets.length * 3 + ' сочетаниях');
}
const off = P({}, D({})), on = (n, x) => P({}, D(Object.assign({ fx_open_ab: 'TRUE', open_n: n }, x))), A = on(0).body.system, B = on(5).body.system;
ok([0, 1, 4, 5, 9, 10, 14, 15, 19].map(n => on(n).open_style).join('') === 'aaabbaabb' && P({}, D({ fx_open_ab: 'TRUE' })).open_style === 'a', 'пять выпусков А, пять Б и по кругу; счёта нет — А', [0, 1, 4, 5, 9, 10, 14, 15, 19].map(n => on(n).open_style));
ok(/ПО ОБРАЗЦУ «ФАКТ, КОТОРЫЙ НЕ СХОДИТСЯ»/.test(A) && !/ПО ОБРАЗЦУ «ВОПРОС/.test(A) && /ПО ОБРАЗЦУ «ВОПРОС, КОТОРЫЙ ЗАДАЁТ ЗРИТЕЛЬ»/.test(B) && !/ФАКТ, КОТОРЫЙ НЕ СХОДИТСЯ/.test(B), 'в просьбе — только свой образец');
ok([A, B].every(S => /Heading первого сюжета ведущий вслух НЕ читает/.test(S) && !/Ведущий читает вслух heading/.test(S) && /повтор названия — потерянное время/.test(S)), 'название вслух не повторяется');
ok([A, B].every(S => /Темы выпуска в начале НЕ перечисляй/.test(S) && !/ничего не обещай: «дальше/.test(S) && /БЕЗ НАЗВАНИЯ КАНАЛА/.test(S) && /- ТЕМЫ ВЫПУСКА назови один раз/.test(S)), 'темы — по-прежнему после первой новости');
ok([A, B].every(S => /- КАРТИНКИ ПЕРВОГО АБЗАЦА — 5 меток/.test(S) && /картинка встанет с первой секунды/.test(S) && /ровно ОДНА карта, цифра или цитата/.test(S)), 'картинки первых 40 секунд');
ok([A, B].every(S => S.split('\n').every(l => l.length < 4200) && !/undefined|NaN|\$\{/.test(S)), 'в просьбе нет мусора', A.split('\n').map(l => l.length).sort((x, y) => y - x).slice(0, 3));
ok(!('open_style' in P({}, D({ fx_open_ab: 'TRUE', fx_open_fast: 'FALSE' }))) && !('open_style' in P({ mode: 'topic', topic: 'т' }, D({ fx_open_ab: 'TRUE' }))) && !('open_style' in P({}, D({ fx_open_ab: 'TRUE', fx_cold_open: 'FALSE' }))), 'без «Сразу первая новость» и в ролике на тему образца нет');
const cut = (S, re) => S.split('\n').filter(l => !re.test(l)).join('\n');
const round = P({}, D({ fx_say_round: 'TRUE' })), ask = P({}, D({ fx_ask: 'TRUE' }));
ok(cut(round.body.system, /^- ДРОБНЫЕ ЧИСЛА ВСЛУХ НЕ ЧИТАЕМ\./) === off.body.system && /«127,2 %» → «больше 127 процентов»/.test(round.body.system), 'дробные числа — одна строка, остальное то же');
ok(cut(ask.body.system, /^- ВОПРОС ЗРИТЕЛЮ/).replace('"viewer_question":{"text":"…","story":3},', '') === off.body.system && ask.ask === true && /последний тезис opinion этого сюжета, дословно/.test(ask.body.system), 'вопрос зрителю — одна строка и одно поле, остальное то же');
ok(/к одному из ПЕРВЫХ ПЯТИ сюжетов/.test(ask.body.system) && /Узкий не годится/.test(ask.body.system), 'вопрос — рано и такой, на который ответит почти каждый');
ok(/Он же — последняя фраза text этого сюжета/.test(P({ delivery: 'facts' }, D({ fx_ask: 'TRUE' })).body.system) && !('ask' in P({ mode: 'topic', topic: 'т' }, D({ fx_ask: 'TRUE' }))), 'подача «только новости» — вопрос в тексте; в ролике на тему вопроса нет');

// ---------- 2. Разбор ----------
const S0 = JSON.parse(zlib.gunzipSync(fs.readFileSync(path.join(__dirname, 'kn1_long_1812.json.gz')))).script;
const R = (sign, over, dirs) => {
  const s = Object.assign(JSON.parse(JSON.stringify(S0)), over || {});
  const out = exec(cur('К3_Разбор_сценария.js'), { 'Конфиг': [conf], 'Промпт сценария': [Object.assign({ sources: {} }, sign)], 'Промпт отбора': [{}], 'Статьи для чтения': [], ...(dirs ? { 'Направления': dirs } : {}) }, [{ content: [{ type: 'text', text: JSON.stringify(s) }] }])[0];
  return { s: JSON.parse(Buffer.from(out.json.script_b64, 'base64').toString('utf8')), sum: out.json.summary, file: Buffer.from(out.binary.data.data, 'base64').toString('utf8') };
};
const seg = (text, heading) => Object.assign({}, S0.segments[0], { text, heading: heading || 'Краматорск: город без света' });
const rest = S0.segments.slice(1), mk = (S0.segments[0].text.match(/\[(\d+)\]/) || [])[1];
const T1 = 'Тишина началась вчера в 23:01. [' + mk + '] А сегодня днём Россия ударила по Краматорску. ' + S0.segments[0].text.replace('[' + mk + ']', '');
let r = R({ open_style: 'a', open_n: 0, open_fast: true }, { segments: [seg(T1), ...rest] });
ok(r.s.open_style === 'a' && /🅰️ Начало А: факт, который не сходится — выпуск 1 из 5/.test(r.sum) && !/Пять выпусков позади/.test(r.sum), 'образец записан, в «Сценарий готов» — какой по счёту', r.sum.slice(0, 300));
ok(!/КРАМАТОРСК: ГОРОД БЕЗ СВЕТА/.test(r.file) && r.file.startsWith('Тишина началась вчера в 23:01.') && r.file.includes('— ' + rest[0].heading.toUpperCase() + ' —'), 'в файле суфлёра первая новость — сразу с первой фразы, остальные — с заголовком', r.file.slice(0, 120));
ok(r.s.inserts.find(x => x.marker === mk).anchor === 'Тишина началась вчера в 23:01.', 'первая картинка держится за первую фразу');
const long = 'Тишина началась вчера в 23:01. А сегодня днём Россия ударила по Краматорску, и глава города написал об этом три очень короткие фразы, от которых не по себе, одну за другой. [' + mk + '] Дальше.';
const ins = S0.inserts.map(x => String(x.marker) === mk ? Object.assign({}, x, { kind: 'source_media' }) : x);
r = R({ open_style: 'a', open_n: 2 }, { segments: [seg(long), ...rest], inserts: ins });
ok(r.s.segments[0].text.startsWith('Тишина началась вчера в 23:01. [' + mk + '] А сегодня') && (r.s.segments[0].text.match(/\[\d+\]/g) || []).length === 1, 'метка стояла далеко — переехала к концу первой фразы', r.s.segments[0].text.slice(0, 120));
r = R({ open_style: 'b', open_n: 5 }, { segments: [seg(T1), ...rest] });
ok(r.s.open_style === 'b' && /🔁 Пять выпусков позади — сегодня пробуем другое начало\./.test(r.sum) && /🅱️ Начало Б: вопрос, который задаёт зритель — выпуск 1 из 5/.test(r.sum), 'на смене образца — напоминание', r.sum.slice(0, 260));
const op = rest.map((x, i) => i === 1 ? Object.assign({}, x, { opinion: ['Первый тезис мысли', 'Второй тезис мысли'] }) : x);
r = R({ ask: true }, { segments: [S0.segments[0], ...op], viewer_question: { text: 'Спроси зрителя: Вам уже приходило такое письмо?', story: 3 } });
ok(r.s.viewer_question.text === 'Вам уже приходило такое письмо?' && r.s.viewer_question.story === 3 && r.s.segments[2].opinion.slice(-1)[0] === 'Спроси зрителя: Вам уже приходило такое письмо?' && /❓ Вопрос зрителю в сюжете 3/.test(r.sum), 'вопрос — последним тезисом, даже если модель его туда не поставила', r.s.segments[2].opinion);
r = R({ ask: true }, { segments: [S0.segments[0], ...rest.map((x, i) => i === 1 ? Object.assign({}, x, { opinion: ['Тезис мысли', 'Спроси зрителя: Вам уже приходило такое письмо?'] }) : x)], viewer_question: { text: 'Вам уже приходило такое письмо?', story: 3 } });
ok(r.s.segments[2].opinion.length === 2, 'уже стоит — второй раз не пишем');
const Q1 = 'У вас сейчас есть свет?', first = op => R({ ask: true }, { segments: [Object.assign({}, S0.segments[0], { opinion: op }), ...rest], viewer_question: { text: Q1, story: 1 } }).s.segments[0].opinion;
ok([['Тезис мысли', 'Дальше: одно, другое и третье.'], ['Тезис мысли', 'Дальше: одно, другое и третье.', 'Спроси зрителя: ' + Q1], ['Тезис мысли', 'Спроси зрителя: ' + Q1, 'Дальше: одно, другое и третье.']]
  .every(op => JSON.stringify(first(op)) === JSON.stringify(['Тезис мысли', 'Спроси зрителя: ' + Q1, 'Дальше: одно, другое и третье.'])), 'вопрос в первом сюжете — перед «Дальше: …», где бы его ни поставила модель');
ok(!('viewer_question' in R({ ask: true }, { viewer_question: { text: 'Подписывайтесь на канал', story: 2 } }).s) && !('viewer_question' in R({}, { viewer_question: { text: 'Вам уже приходило письмо?', story: 2 } }).s), 'не вопрос или переключатель выключен — поля нет');
// 30.12: «Без повторов и воды» пишет ≈ 1200 слов — это норма, а не «⚠️ МАЛО: отбор сработал плохо» (порог 0,25 от заказанных 3900 вместо 0,4)
const trim = n => { let left = n; return { segments: S0.segments.map(x => { const w = String(x.text || '').split(/\s+/).filter(Boolean), k = Math.max(4, Math.min(w.length, Math.ceil(n / S0.segments.length), left)); left -= k; return Object.assign({}, x, { text: w.slice(0, k).join(' ') }); }) }; };
const few = (n, d) => /⚠️ МАЛО/.test(R({}, trim(n), d).sum), lean = D({ fx_no_repeat: 'TRUE' });
ok(few(1200, D({})) && few(1200) && !few(1200, lean), '1200 слов: с «Без повторов и воды» — порядок, без неё (и если узла «Направления» нет) — «МАЛО», как раньше', [few(1200, D({})), few(1200), few(1200, lean)]);
ok(few(600, lean) && few(600, D({})), '600 слов — «МАЛО» в любом случае');
r = R({}, {});
ok(!('open_style' in r.s) && r.file.startsWith('— ' + S0.segments[0].heading.toUpperCase()) && !/Начало [АБ]:/.test(r.sum), 'выключено — файл суфлёра и сообщение прежние');
console.log(fails ? `\nОШИБОК: ${fails}` : '\nВсё ОК');
process.exit(fails ? 1 : 0);
