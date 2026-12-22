// Проверка текста «🚨 Алерт об ошибках» без n8n: node n8n/tests/error_alert_check.js
const fs = require('fs'), path = require('path');
const code = fs.readFileSync(path.join(__dirname, '..', 'Сбой_процесса_текст.js'), 'utf8');
const run = (json) => new Function('$input', code)({ first: () => ({ json }) })[0].json;
let fails = 0;
const ok = (c, m) => { console.log((c ? 'ОК  ' : 'ОШИБКА ') + m); if (!c) fails++; };
const a = run({ workflow: { id: 'w3', name: 'К3 · 📝 Сценарий (под-процесс)' },
  execution: { id: '123', url: 'https://n8n.example/workflow/w3/executions/123', lastNodeExecuted: 'Opus: сценарий',
               error: { message: 'Request failed\n with status code 529 (overloaded)' } } });
const lines = a.text.split('\n');
ok(a.route === 'queue', 'процесс конвейера — через очередь Студии');
ok(lines[0] === '🚨 Сбой: К3 · 📝 Сценарий (под-процесс) · узел «Opus: сценарий»', 'первая строка: процесс и узел (ключ «без повторов 3 ч»)');
ok(lines[1] === 'Ошибка: Request failed with status code 529 (overloaded)', 'вторая строка: ошибка одной строкой (ключ «та же ошибка 10 мин»)');
ok(/^Когда: \d\d\.\d\d, \d\d:\d\d · запуск 123$/.test(lines[2]) && lines[3] === 'https://n8n.example/workflow/w3/executions/123', 'время по Софии, номер запуска и ссылка');
ok(lines[4].includes('разбери сбой'), 'что делать');
const b = run({ workflow: { name: 'Студия · 📮 Уведомления (очередь → Telegram)' }, execution: { lastNodeExecuted: 'Отправить в Telegram', error: { message: 'ETIMEDOUT' } } });
ok(b.route === 'direct' && !b.text.includes('запуск'), 'сбой самой рассылки — прямо ботом конвейера; без номера запуска строка не ломается');
const c = run({ workflow: { name: 'WF-9 · Напоминания и дедлайны 09:00' }, trigger: { error: { message: 'x'.repeat(500), node: { name: 'Расписание' } } } });
ok(c.route === 'mario' && c.node === 'Расписание' && c.error.length === 301, 'личный процесс Mario — как раньше; сбой триггера; длинная ошибка обрезана');
const d = run({});
ok(d.route === 'mario' && d.text.startsWith('🚨 Сбой: — · узел «—»') && d.text.includes('без текста'), 'пустые данные — не падает');
ok(run({ workflow: { name: '💾 Бэкап: база' }, execution: {} }).route === 'queue' && run({ workflow: { name: 'К10 · 🧮 Аналитик' } }).route === 'queue', 'Бэкап и К10 — конвейер');
ok(run({ workflow: { name: 'КН1 · 📱 Сценарий коротких новостей' } }).route === 'queue' && run({ workflow: { name: 'КН4 · 📱 Публикация' } }).route === 'queue', 'короткие новости (КН1–КН4) — конвейер, а не бот Mario (22.12)');
console.log(fails ? `\nИТОГ: ошибок ${fails}` : '\nИТОГ: всё ОК'); process.exit(fails ? 1 : 0);
