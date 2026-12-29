// 18.12 (задача 63): отбор сюжетов К3 вернул 1 сюжет из 15 — выпуск на 13 минут, и никто не заметил.
// Проверяем три защиты:
//  1) «Проверка отбора»: меньше 5 сюжетов в первом ответе → _few = true (повтор), во втором — нет (без петли);
//  2) «Повтор отбора»: тот же промпт + напоминание «верни от 8 до 15»;
//  3) «Разбор сценария»: ⚠️ МАЛО первой строкой в «Сценарий готов», если сюжетов < 4 или слов < 40 % заказа.
const fs = require('fs');
const path = require('path');
const dir = path.join(__dirname, '..');
const read = f => fs.readFileSync(path.join(dir, f), 'utf8');
let fail = 0;
const ok = (cond, msg) => { if (!cond) { fail++; console.log('❌ ' + msg); } else console.log('✅ ' + msg); };

const check = read('К3_Проверка_отбора.js');
const retry = read('К3_Повтор_отбора.js');
const run = (code, ctx) => new Function('$input', '$', '$runIndex', '$json', code)(ctx.input, ctx.$, ctx.ri, ctx.json);
const resp = n => ({ stop_reason: 'end_turn', content: [{ type: 'text', text: JSON.stringify({ stories: Array.from({ length: n }, (_, i) => ({ title: 't' + i, ids: [i] })) }) }] });
const $ = name => ({ first: () => ({ json: name === 'Конфиг' ? { stories: 12 } : { body: { model: 'm', max_tokens: 10, messages: [{ role: 'user', content: 'ПРОМПТ' }] } } }) });

for (const [n, ri, want] of [[1, 0, true], [4, 0, true], [5, 0, false], [12, 0, false], [1, 1, false]]) {
  const o = run(check, { input: { first: () => ({ json: resp(n) }) }, $, ri })[0].json;
  ok(o._few === want, `сюжетов ${n}, попытка ${ri + 1}: повтор = ${want}`);
  ok(Array.isArray(o.content) && o.stop_reason === 'end_turn', `сюжетов ${n}: ответ модели передан дальше без изменений`);
}
const bad = run(check, { input: { first: () => ({ json: { content: [{ type: 'text', text: 'не JSON' }] } }) }, $, ri: 0 })[0].json;
ok(bad._few === false && bad._sel_n === -1, 'непонятный ответ — без повтора (дальше «Статьи для чтения» сама скажет об ошибке)');
ok(/const RETRY_ON = true;/.test(check), 'переключатель RETRY_ON на месте (запасной ход: false)');

const r = run(retry, { $, json: { _sel_n: 1, _sel_want: 5 } })[0].json;
ok(r.body.model === 'm' && r.body.max_tokens === 10, 'повтор: тот же запрос (модель, лимит)');
ok(r.body.messages[0].content.startsWith('ПРОМПТ') && /вернул только 1 сюжет/.test(r.body.messages[0].content) && /от 8 до 15/.test(r.body.messages[0].content), 'повтор: промпт + напоминание «от 8 до 15»');
const orig = $('Промпт отбора').first().json.body.messages[0].content;
ok(orig === 'ПРОМПТ', 'повтор не портит исходный промпт');

const sel = read('К3_Промпт_отбора.js');
ok(/ОБЯЗАТЕЛЬНО верни не меньше/.test(sel), 'промпт отбора: «не меньше 8 сюжетов»');

const parse = read('К3_Разбор_сценария.js');
ok(/summary: '🎬 ДЛИННЫЙ · снимай горизонтально\\n' \+ thinNote \+ (lenNote \+ )?(openNote \+ )?'📝 Сценарий готов: '/.test(parse), 'разбор: первая строка — «ДЛИННЫЙ» (22.12), сразу за ней — ⚠️ МАЛО');
const m = parse.match(/const storyN[\s\S]*?const thinNote[^\n]*\n/);
ok(!!m, 'разбор: расчёт «мало» найден');
if (m) {
  const f = new Function('segs', 'c', 'words', 'estMin', m[0] + 'return { thin, storyN, thinNote };');
  const segs = n => Array.from({ length: n }, (_, i) => ({ heading: 'Сюжет ' + i })).concat([{ heading: 'Итог' }]);
  const c = { mode: 'sources', words: 3900, minutes: 30 };
  let o = f(segs(1), c, 1457, 13);
  ok(o.thin && o.storyN === 1 && /МАЛО: 1 сюж/.test(o.thinNote) && /\/news 30/.test(o.thinNote), '18.12: 1 сюжет, 1457 слов → предупреждение с командой /news 30');
  o = f(segs(12), c, 3300, 27);
  ok(!o.thin && o.thinNote === '', '12 сюжетов, 3300 слов → без предупреждения');
  o = f(segs(12), c, 1200, 10);
  ok(o.thin, '12 сюжетов, но 1200 слов из 3900 → предупреждение');
  o = f(segs(1), Object.assign({}, c, { mode: 'topic' }), 900, 7);
  ok(!o.thin, 'режим «тема» (один сюжет — норма) → без предупреждения');
}

if (fail) { console.log(`\n${fail} проверок не прошло`); process.exit(1); }
console.log('\nВсе проверки отбора К3 прошли');
