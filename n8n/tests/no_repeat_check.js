// 25.12 (задача 85): «Без повторов и воды» (fx_no_repeat) в К3 «Промпт сценария», без n8n и без Claude:  node n8n/tests/no_repeat_check.js
// Выключено — ни слова нового (байт в байт с HEAD сверяет len_test_check.js). Включено — правила есть, а то, что им противоречило
// («не меньше 90 %», «не сокращай», «дай больше контекста», «почему это важно» в каждом сюжете, список связок), ушло.
// node n8n/tests/no_repeat_check.js print — показать промпт целиком
const fs = require('fs'), path = require('path');
const src = fs.readFileSync(path.join(__dirname, '..', 'К3_Промпт_сценария.js'), 'utf8');
const wrap = a => (a || []).map(j => ({ json: j }));
const conf = { direction_id: 'news', direction_name: 'Без сказок — новости', mode: 'sources', minutes: 30, words: 3900, stories: 12, delivery: 'opinion',
  style: 'новости', language: 'ru', shorts: 3, kinds: ['screenshot', 'source_media', 'quote', 'card', 'number', 'map', 'post', 'callout'] };
const dir = over => [Object.assign({ id: 'news', name: 'Без сказок — новости', fx_own_opinion: 'TRUE', fx_cold_open: 'TRUE', fx_smart_inserts: 'TRUE', fx_memory: 'TRUE',
  fx_day_thought: 'TRUE', fx_len_test: 'FALSE', fx_no_repeat: 'TRUE', memory: [] }, over)];
const M = { materials: 'МАТЕРИАЛ', sources: {}, plan: { mem: true, n_full: 12, n_brief: 2, rubrics: ['brief'] } };
const P = (cf, d) => { const nodes = { 'Конфиг': [Object.assign({}, conf, cf)], 'Старт': [{}], 'Направления': d };
  const $ = n => { const it = wrap(nodes[n]); return { first: () => it[0], all: () => it }; };
  return new Function('$', '$input', 'Buffer', src)($, { all: () => wrap([M]), first: () => wrap([M])[0] }, Buffer)[0].json.body.system; };
let fails = 0;
const ok = (c, m) => { console.log((c ? 'ОК  ' : 'ОШИБКА ') + m); if (!c) fails++; };
const on = P({}, dir()), off = P({}, dir({ fx_no_repeat: 'FALSE' }));
if (process.argv[2] === 'print') { console.log(on); process.exit(0); }
ok(!/БЕЗ ПОВТОРОВ|БЕЗ ВОДЫ|потолок, а не норма/.test(off) && /не меньше \d+ слов/.test(off), 'выключено — прежние правила');
ok(/- БЕЗ ПОВТОРОВ \(это правило важнее объёма\)/.test(on) && /Одно событие — одна глава/.test(on) && /- БЕЗ ВОДЫ\./.test(on), 'включено — правила есть');
ok(/от 1650 до 2000 слов/.test(on) && /потолок, а не норма/.test(on), 'объём: от 1650 до 2000 слов вместо «не меньше 2280»');
ok(1650 > 3900 * .4, 'нижняя граница выше порога «МАЛО» в «Разборе сценария» — ложной тревоги нет');
const ban = on.replace(/- БЕЗ ВОДЫ\.[^\n]*\n/, '').replace(/«Почему это важно\.»/g, '');
ok(!/не меньше \d+ слов|Не сокращай|дай больше контекста/.test(on), 'прежний объём не остался');
ok(!/почему это важно/i.test(ban), '«почему это важно» нигде не просим');
ok(!/Смотрите, что получается|что меня зацепило|вот тут не сходится/.test(ban), 'связки-пустышки больше не образец');
ok(/2-3 тезиса/.test(on) && !/3-4 тезиса/.test(on) && /Тезис не пересказывает text/.test(on), 'тезисы: 2–3 и не пересказ');
ok(/- ИТОГ выпуска — 25–45 слов/.test(on) && /ПЕРЕД ОТВЕТОМ пройди по тексту/.test(on) && /мысль дня/.test(on), 'итог короткий, с мыслью дня; проверка перед ответом');
ok(/по 3–6 слов на тему/.test(on), 'вступление: темы одной строкой');
const facts = P({ delivery: 'facts' }, dir());
ok(/БЕЗ ПОВТОРОВ/.test(facts) && !/тезис/i.test(facts.match(/- Объём[^\n]*/)[0]), 'подача «только новости» — без слов о тезисах');
ok(!/БЕЗ ПОВТОРОВ/.test(P({ mode: 'topic', topic: 'тема' }, dir())), 'ролик на тему — как раньше');
ok(!/БЕЗ ПОВТОРОВ/.test(P({ len_variant: 'short', minutes: 15, words: 1950, stories: 6 }, dir({ fx_len_test: 'TRUE' }))), 'короткий вариант теста длины — свои правила');
// 25.12 «Открывать событием» (fx_open_event): первым событие с последствиями, сводка ударов — второй; выключено — прежний порядок
const ev = P({}, dir({ fx_no_repeat: 'FALSE', fx_open_event: 'TRUE' }));
ok(/первым — событие, после которого что-то меняется/.test(ev) && /Сводка ударов за сутки с погибшими и ранеными — второй, целиком/.test(ev) && /Исключение: беда/.test(ev), 'открывать событием: правило есть, большая беда остаётся первой');
ok(!/первым — самый сильный \(погибшие/.test(ev) && /дальше по убыванию\. При равной силе: безопасность украинцев/.test(ev), 'остальной порядок — по важности для зрителя');
ok(/первым — самый сильный \(погибшие/.test(off) && !/после которого что-то меняется/.test(off) && ev.replace(/первым — событие, после.*?самый сильный сюжет/, '') === off.replace(/первым — самый сильный \(погибшие, масштаб, последствия для зрителя, новое и неожиданное\)/, ''), 'выключено — прежний порядок; больше в промпте ничего не меняется');
console.log(fails ? `\nОШИБОК: ${fails}` : '\nВсё ОК');
process.exit(fails ? 1 : 0);
