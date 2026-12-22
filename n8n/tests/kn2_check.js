// Короткие новости, шаг 5 (19.12, задача 68): процесс КН2 «Вставки 9:16 для коротких новостей» — копия n8n/КН2_Вставки_9x16.json.
// Граф: только вертикальные направления с «Вставки 9:16 (КН2)», один сценарий коротких за раз, ждёт фабрику вставок длинных (или 3 ч),
//   не больше 2 попыток (попытка — до сервера монтажа), цикл ожидания с выходом по ошибке и по времени, готовое — в script.v.ready,
//   сообщение — через очередь Студии, никакой публикации; обработчик ошибок — общий «Алерт об ошибках» (выпуск не помечается «Ошибка»).
// Код: задание для /vertical/inserts (spec вставок длинных — строкой или объектом), итог (ready, kn2, текст в бот).
const fs = require('fs');
const path = require('path');
let fail = 0;
const ok = (cond, msg, extra) => { if (!cond) { fail++; console.log('❌ ' + msg + (extra !== undefined ? '  ' + JSON.stringify(extra).slice(0, 300) : '')); } else console.log('✅ ' + msg); };
const WF = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'КН2_Вставки_9x16.json'), 'utf8'));
const N = Object.fromEntries(WF.nodes.map(n => [n.name, n]));
const next = (a, out = 0) => ((WF.connections[a] || {}).main || [])[out] || [];
const to = (a, out = 0) => next(a, out).map(x => x.node);

// ---------- граф ----------
const q = N['Сценарий коротких без вставок'].parameters.query;
ok(/format = 'vertical'/.test(q) && /fx_v_inserts = 'TRUE'/.test(q) && /enabled = 'TRUE'/.test(q), 'только вертикальные, включённые, с «Вставки 9:16 (КН2)»');
ok(/kn2' IS NULL/.test(q) && /kn2_tries/.test(q) && /< 2/.test(q) && /LIMIT 1/.test(q), 'один сценарий за раз, ещё не готовился, не больше 2 попыток');
ok(/'inserts_ready'/.test(q) && /3 hours/.test(q) && /script->'v'->>'from'/.test(q), 'ждёт фабрику вставок длинных (К4), через 3 ч — без неё');
ok(/interval '36 hours'/.test(q) && /mode = 'sources'/.test(q), 'только свежие сценарии коротких (36 ч)');
ok(to('Каждые 5 минут')[0] === 'Сценарий коротких без вставок' && to('Сценарий коротких без вставок')[0] === 'Попытка'
  && to('Попытка')[0] === 'Вставки длинных' && to('Вставки длинных')[0] === 'Задание КН2', 'попытка отмечается до сервера монтажа');
ok(/kn2_tries/.test(N['Попытка'].parameters.query) && /'kn2_at', now\(\)/.test(N['Попытка'].parameters.query) && /kn2_at.*interval '21 minutes'/.test(q),
  'попытка — счётчик и время в meta; вторая — не раньше чем через 21 минуту');
ok(to('Ждём КН2')[0] === 'Статус КН2' && to('Статус КН2')[0] === 'Готово КН2?' && to('Готово КН2?', 0)[0] === 'Итог КН2' && to('Готово КН2?', 1)[0] === 'Сбой КН2?'
  && to('Сбой КН2?', 0)[0] === 'Ошибка КН2' && to('Сбой КН2?', 1)[0] === 'Ждём КН2' && N['Ошибка КН2'].type === 'n8n-nodes-base.stopAndError'
  && /\$runIndex/.test(JSON.stringify(N['Сбой КН2?'].parameters)), 'цикл ожидания: готово → итог, сбой или долго → ошибка, иначе ждём');
ok(N['Вставки 9:16'].parameters.url === 'http://worker:8080/vertical/inserts' && /job_id/.test(N['Статус КН2'].parameters.url), 'сервер монтажа: /vertical/inserts → /jobs');
ok(WF.nodes.filter(n => n.type === 'n8n-nodes-base.httpRequest').every(n => n.credentials.httpHeaderAuth.id === 'iIalyrDIP0hwQiM2'), 'вызовы сервера монтажа — с ключом конвейера');
const sv = N['Сохранить готовое'].parameters.query;
ok(/'\{v,ready\}'/.test(sv) && /'\{v,kn2\}'/.test(sv) && /studio_outbox/.test(sv) && !/status =/.test(sv), 'готовое — в script.v.ready, итог — script.v.kn2, статус сценария не меняется, сообщение — через очередь');
ok(!WF.nodes.some(n => /telegram|youtube|facebook/i.test(n.type)), 'никакой публикации');
ok(WF.settings.errorWorkflow === 'neIAc6S8GoHNipQs', 'ошибка — общий «Алерт об ошибках» (сценарий не помечается «Ошибка»: монтаж сделает вставки сам)');
const pg = WF.nodes.filter(n => n.type === 'n8n-nodes-base.postgres');
ok(pg.every(n => n.credentials.postgres.id === 'MCI2CqUz3TyG0shK'), 'база — та же, что у К3–К5');

// ---------- код ----------
const run = (name, $input, $) => new Function('$input', '$', N[name].parameters.jsCode)($input, $);
const items = a => ({ all: () => a.map(j => ({ json: j })), first: () => ({ json: a[0] }), last: () => ({ json: a[a.length - 1] }) });
const script = { title: 'Главное', inserts: [{ marker: '1', kind: 'source_media' }, { marker: '3', kind: 'quote' }, { marker: '12', kind: 'map', place: 'Белополье' }], v: { from: 'news-1' } };
const ep = { id: 'short_day-scr-1', script: JSON.stringify(script), long_id: 'news-1', preset: JSON.stringify({ name: 'news916' }) };
const rows = [{ marker: '1', kind: 'source_media', path: '/data/media/news-1/inserts/1.mp4', status: 'ok', note: null, spec: '{"url":"x"}' },
  { marker: '12', kind: 'map', path: '/data/media/news-1/inserts/12.mp4', status: 'ok', spec: { place: 'Белополье', lat: 51.15, lon: 34.31 } }, {}];
const J = run('Задание КН2', items([]), n => ({ 'Сценарий коротких без вставок': items([ep]), 'Вставки длинных': items(rows) })[n])[0].json;
ok(J.body.episode_id === 'short_day-scr-1' && J.body.script.v.from === 'news-1' && J.body.preset.name === 'news916' && J.body.maps === true,
  'задание: сценарий и пресет — объектами, карты 9:16 — да', J.body);
ok(J.body.long_inserts.length === 2 && J.body.long_inserts[0].spec.url === 'x' && J.body.long_inserts[1].spec.lat === 51.15 && J.marks === 3,
  'вставки длинных: пустая строка выкинута, spec — объект (строкой из базы тоже)', J.body.long_inserts);
const res = { status: 'done', result: { total: 3, maps: 1, ready: { 1: { path: '/a/1.mp4', kind: 'video' }, 3: { path: '/a/c3.png', kind: 'card' }, 12: { path: '/a/m12.mp4', kind: 'video', map916: true } },
  fails: [], map_fails: [] } };
const T = run('Итог КН2', items([]), n => ({ 'Сценарий коротких без вставок': items([ep]), 'Статус КН2': items([res]) })[n])[0].json;
ok(T.id === 'short_day-scr-1' && JSON.parse(T.ready)['12'].map916 && JSON.parse(T.kn2).ready_n === 3 && JSON.parse(T.kn2).maps === 1, 'итог: ready и kn2 — строками JSON для базы', T.kn2);
ok(T.text === '' && /SELECT \$4::text, 'episode' WHERE coalesce\(\$4::text, ''\) <> ''/.test(N['Сохранить готовое'].parameters.query), 'всё готово — в бот не пишем (22.12)', T.text);
const res2 = { status: 'done', result: { total: 3, maps: 0, ready: { 3: { path: '/a/c3.png', kind: 'card' } },
  fails: [{ marker: '1', why: 'у длинных вставка error' }], map_fails: [{ marker: '12', why: 'карта 9:16: место не нашлось' }] } };
const T2 = run('Итог КН2', items([]), n => ({ 'Сценарий коротких без вставок': items([ep]), 'Статус КН2': items([res2]) })[n])[0].json;
ok(/1 из 3/.test(T2.text) && /\[1\] у длинных вставка error/.test(T2.text) && /Карта 9:16 не нарисовалась/.test(T2.text) && JSON.parse(T2.kn2).fails.length === 2,
  'не встали и карта не нарисовалась — видно в боте и в kn2', T2.text);

console.log(fail ? `\nОШИБОК: ${fail}` : '\nИТОГ: всё хорошо');
process.exit(fail ? 1 : 0);
