// Проверка команд /держи и /отпусти в боте (К2 «Разбор команды», 08.12, «Память выпусков»): node n8n/tests/k2_hold_check.js
const fs = require('fs'), path = require('path');
const code = fs.readFileSync(path.join(__dirname, '..', 'К2_Разбор_команды.js'), 'utf8');
const dirs = [{ id: 'news', enabled: 'TRUE', name: 'Без сказок', mode: 'sources', sources_on: 'TRUE', memory_holds: [{ id: 2, words: 'Татнефть бензин', until: '2026-12-15T15:41:14Z' }] }];
const run = (t) => {
  const $ = () => ({ first: () => ({ json: { message: { chat: { id: 6293812767 }, text: t } } }) });
  const $input = { all: () => dirs.map(d => ({ json: d })) };
  return new Function('$', '$input', code)($, $input)[0].json;
};
let fails = 0;
const ok = (c, m) => { console.log((c ? 'ОК  ' : 'ОШИБКА ') + m); if (!c) fails++; };
let r = run('/держи Саров');
ok(r.action === 'hold' && r.op === 'add' && r.words === 'Саров' && r.days === 3 && r.direction_id === 'news', '/держи Саров → держать 3 дня');
r = run('/держи «ВНИИЭФ» 20 дней');
ok(r.action === 'hold' && r.words === 'ВНИИЭФ' && r.days === 14, '/держи «ВНИИЭФ» 20 дней → не больше 14 дней, без кавычек');
r = run('/держи');
ok(r.action === 'reply' && /Татнефть бензин — до/.test(r.text), '/держи без темы → список');
r = run('/отпусти татнефть');
ok(r.action === 'hold' && r.op === 'del' && /Татнефть бензин/.test(r.text), '/отпусти татнефть → отпустить');
r = run('/отпусти Саров');
ok(r.action === 'reply' && /не держу/.test(r.text), '/отпусти тему, которую не держим → ответ без записи');
r = run('/держи <b>x</b> тест');
ok(!/<b>/.test(r.text), 'имя темы экранируется для HTML в ответе бота');
r = run('/news 30');
ok(r.action === 'script' && r.minutes === 30, '/news 30 — как раньше');
console.log(fails ? `\nОШИБОК: ${fails}` : '\nВсё ОК');
process.exit(fails ? 1 : 0);
