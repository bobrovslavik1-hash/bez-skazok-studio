// «🚨 Алерт об ошибках» (neIAc6S8GoHNipQs) → узел «Собрать текст». 18.12, Главный план 3 (задача 59): одно сообщение о сбое процесса.
// Процессы конвейера (К…, «Студия · …», «💾 Бэкап») — через очередь Студии ботом конвейера, без повторов: тот же процесс и узел —
// не чаще раза в 3 часа, та же ошибка из разных процессов (под-процесс и тот, кто его звал) — раз в 10 минут (это делает SQL в узле
// «В очередь Студии»). Сбой самой рассылки («Студия · 📮 Уведомления») — прямо ботом конвейера (route direct).
// Личные процессы Mario — как было до 18.12, ботом Mario (route mario). К5 сюда не подключён: у него свой «🚑 Сбой монтажа».
const e = $input.first().json || {};
const ex = e.execution || {};
const tr = e.trigger || {};
const err = ex.error || tr.error || {};
const wf = String((e.workflow && e.workflow.name) || '—');
const node = String(ex.lastNodeExecuted || (err.node && err.node.name) || '—');
let msg = String(err.message || err.description || 'без текста').replace(/\s+/g, ' ').trim();
if (msg.length > 300) msg = msg.slice(0, 300) + '…';
const when = new Date().toLocaleString('ru-RU', { timeZone: 'Europe/Sofia', day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
const pipe = /^\s*(КН?\d|Студия|💾|Бэкап)/i.test(wf);   // КН1–КН4 — короткие новости (22.12: раньше их сбои уходили боту Mario)
const route = !pipe ? 'mario' : /Уведомления/i.test(wf) ? 'direct' : 'queue';
const text = '🚨 Сбой: ' + wf + ' · узел «' + node + '»\n' +
  'Ошибка: ' + msg + '\n' +
  'Когда: ' + when + (ex.id ? ' · запуск ' + ex.id : '') + (ex.url ? '\n' + ex.url : '') + '\n' +
  'Если повторится — напиши Claude: «разбери сбой».';
return [{ json: { route, text, workflow: wf, node, error: msg } }];
