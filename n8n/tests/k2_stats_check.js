// Проверка статистики в боте (К2 «Разбор команды», 11.12, «Аналитик» шаг 10): node n8n/tests/k2_stats_check.js
// Команды статистики и свободный текст → action stats (с прежней помощью help на случай «выключено»), остальное — как раньше.
const fs = require('fs'), path = require('path');
const code = fs.readFileSync(path.join(__dirname, '..', 'К2_Разбор_команды.js'), 'utf8');
const dirs = [{ id: 'news', enabled: 'TRUE', name: 'Без сказок', mode: 'sources', sources_on: 'TRUE', memory_holds: [] }];
const run = (t, chat = 6293812767) => {
  const $ = () => ({ first: () => ({ json: { message: { chat: { id: chat }, text: t } } }) });
  const $input = { all: () => dirs.map(d => ({ json: d })) };
  return new Function('$', '$input', code)($, $input)[0].json;
};
let fails = 0;
const ok = (c, m) => { console.log((c ? 'ОК  ' : 'ОШИБКА ') + m); if (!c) fails++; };
for (const c of ['/вчера', '/сегодня', '/неделя', '/месяц ноябрь', '/сравни 12.12 15.12', '/обложки', '/опыты', '/уходы 10.12', '/конкуренты', '/здоровье', '/расходы', '/noda', '/стат', '/Вчера@Automatic_video_kyc_bot']) {
  const r = run(c);
  ok(r.action === 'stats' && r.text === c && /\/news 30/.test(r.help), `${c} → stats (текст как есть, help с собой)`);
}
let r = run('как вчерашний выпуск?');
ok(r.action === 'stats' && r.text === 'как вчерашний выпуск?', 'свободный текст → stats (Студия решит, про статистику ли)');
r = run('/news 30');
ok(r.action === 'script' && r.minutes === 30, '/news 30 — как раньше');
// 26.12 (задача 89): короткий без длинного — в Студию; длинный выпуск — как раньше
for (const c of ['news 3', '/news 3', 'News 3', 'news3', 'новости 5', 'news 3 мин', 'news 3 @news', '/короткий', 'короткий', 'Короткий заново', '/short']) {
  r = run(c);
  ok(r.action === 'stats' && r.text === c.replace(/^\//, '') && /\/news 3 — короткий/.test(r.help), `${c} → Студия соберёт короткий`);
}
for (const [c, m] of [['news 30', 30], ['/news', 15], ['news 10', 10], ['выпуск 25', 25], ['news 6', 6]]) {
  r = run(c);
  ok(r.action === 'script' && r.mode === 'sources' && r.minutes === m, `${c} — длинный на ${m} минут, как раньше`);
}
r = run('/status');
ok(r.action === 'status', '/status — как раньше');
r = run('/держи Саров');
ok(r.action === 'hold', '/держи — как раньше');
r = run('/неизвестная');
ok(r.action === 'reply' && /\/стат — статистика/.test(r.text), 'неизвестная /команда → помощь, в ней /стат');
r = run('/вчерашний');
ok(r.action === 'reply', '/вчерашний — не команда /вчера (граница слова)');
r = run('/вчера', 111);
ok(r.action === 'ignore', 'чужой чат — молчим');
console.log(fails ? `\nОШИБОК: ${fails}` : '\nВсё ОК');
process.exit(fails ? 1 : 0);
