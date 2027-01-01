// 10.12: повтор «стенограммы Макрона». Сценарий 10.12 открылся Калининградом и снова пересказал фейк (Medium, японский текст, Песков),
// хотя он был 3, 4 и 5.12: память сравнивала только с тремя последними выпусками (7–9.12). Проверка на паспортах 3–9.12 и
// сегодняшних материалах о Калининграде (поверх материалов 8.12 — для настоящих весов слов):  node n8n/tests/memory_1012_check.js
const fs = require('fs'), zlib = require('zlib'), path = require('path');
const DIR = path.join(__dirname, '..');
const old = JSON.parse(zlib.gunzipSync(fs.readFileSync(path.join(__dirname, 'memory_0812.json.gz'))));
const fx = JSON.parse(zlib.gunzipSync(fs.readFileSync(path.join(__dirname, 'memory_1012.json.gz'))));
const T = new Date(fx.now).getTime(); Date.now = () => T;
const run = (code, nodes, input) => {
  const wrap = a => (a || []).map(j => ({ json: j }));
  const $ = n => { const it = wrap(nodes[n]); return { first: () => it[0], all: () => it }; };
  const $input = { all: () => wrap(input), first: () => wrap(input)[0] };
  return new Function('$', '$input', 'Buffer', code)($, $input, Buffer).map(x => x.json);
};
let fails = 0;
const ok = (c, m) => { console.log((c ? 'ОК  ' : 'ОШИБКА ') + m); if (!c) fails++; };
const today = [
  { id: '900001', source_name: 'The Insider', source_role: 'ru_inside', url: 'https://theins.ru/news/300486', published_at: '2026-12-10T11:40:00Z',
    title: 'Путин анонсировал размещение новых вооружений у границ ЕС, оправдав это фейковым разговором Макрона и Бёрнема о блокаде Калининграда',
    summary: 'Владимир Путин заявил, что поручил усилить военную оборону Калининградской области и разместить там дополнительные вооружения. Свое решение он объяснил якобы обсуждавшимися Макроном и Бёрнемом планами блокады региона. Этот разговор в действительности фейк: стенограмма появилась на Medium.' },
  { id: '900002', source_name: 'Politico Europe', source_role: 'world', url: 'https://www.politico.eu/article/putin-kaliningrad-fake-macron-burnham-call', published_at: '2026-12-10T11:34:00Z',
    title: 'Putin to bolster Kaliningrad defense on the back of fake Macron-Burnham call',
    summary: 'Russian President Vladimir Putin ordered a strengthening of defenses in the Kaliningrad enclave — using a fake call between the leaders of France and the U.K. to justify the move. The transcript, which both countries dismissed as fake, was widely discussed by Russian media.' },
  { id: '900003', source_name: 'DeepState', source_role: 'front', url: 'https://t.me/DeepStateUA/24182', published_at: '2026-12-10T11:09:00Z',
    title: 'Путін оголосив про посилення військової присутності рф у Калінінграді',
    summary: 'За словами путіна, росія розгортає додаткові сили в ексклаві між Польщею, Литвою та Балтійським морем, щоб стримати ймовірні «плани анексії» після «стенограми» Макрона і Бернема.' },
];
const items = old.items.concat(today).map(i => Object.assign({ weight: 1, content: '', content_kind: 'article', source_type: 'rss' }, i, { win_since: '2026-12-09T10:17:00Z' }));
const conf = { direction_id: 'news', direction_name: 'Без сказок — новости', stories: 12, mode: 'sources', minutes: 30, words: 3900 };
const dirs = [{ id: 'news', fx_smart_sources: 'TRUE', fx_memory: 'TRUE', fx_echelon: 'FALSE', memory: fx.passports, memory_holds: [] }];
const kal = out => ['900001', '900002', '900003'].some(id => (out.memo || {})[id]);
// до правки (копия узла из n8n до 10.12): только три выпуска — Калининград новый
const before = path.join('/tmp', 'otb_before.js');
if (fs.existsSync(before)) {
  const b = run(fs.readFileSync(before, 'utf8'), { 'Конфиг': [conf], 'Направления': dirs }, items)[0];
  ok(b.memory.passports.length === 3 && !kal(b), 'до правки: сравнение с 3 выпусками (' + b.memory.passports.map(p => p.date).join(', ') + '), Калининград — новое');
}
const a = run(fs.readFileSync(path.join(DIR, 'К3_Промпт_отбора.js'), 'utf8'), { 'Конфиг': [conf], 'Направления': dirs }, items)[0];
ok(a.memory.passports.length === 6, 'после: сравнение со всеми паспортами за 10 дней (' + a.memory.passports.map(p => p.date).join(', ') + ')');
// лог для бота держит 40 самых больших склеек — сюжет ищем по пометкам (memo) у сегодняшних материалов
const mid = ['900001', '900002', '900003'].find(id => a.memo[id]);
const m = mid && a.memo[mid];
ok(m && m.cls !== 'new', 'Калининград и фейк — не «новое»: ' + (m ? m.cls + ', было ' + JSON.stringify(m.past && m.past.dates) + ' «' + (m.past && m.past.title) + '», новое: ' + m.f.join(', ') : 'нет пометки'));
ok(m && m.told.some(t => /Medium/.test(t)) && m.told.length >= 3, 'в «уже рассказали» — факты прошлых сюжетов с датами: ' + (m ? m.told.slice(0, 3).join(' | ') : ''));
const P = a.body.messages[0].content;
ok(/Фейковая «стенограмма»/.test(P.split('МАТЕРИАЛЫ:')[0]), 'Haiku: стенограмма 3–5.12 — в «Уже рассказали»');
ok(P.split('\n').some(l => /#900001/.test(l) && /РАЗВИТИЕ|ПОВТОР/.test(l) && /0[345]\.12/.test(l)), 'Haiku: строка Калининграда с пометкой и датами прошлых выпусков');
// 30.12 (Алекс: «про министра Кима мы уже рассказывали»): сюжет шёл седьмым девять дней назад, а отбор видел из старых выпусков только три главных. Теперь — все, заголовками
const told = P.split('МАТЕРИАЛЫ:')[0], past = fx.passports.flatMap(p => p.stories.map(x => [p.date, String(x.title)])).filter(x => x[1] && !/^\s*итог/i.test(x[1]));
const more = told.split('\n').filter(l => /^- \d\d\.\d\d, ещё рассказали: /.test(l));
ok(more.length >= 3 && new Set(more.map(l => l.slice(2, 7))).size === more.length, 'остальные сюжеты прошлых выпусков — строка на выпуск: ' + more.map(l => l.slice(2, 7) + ' (' + l.split('; ').length + ')').join(', '));
const lost = past.filter(x => !told.includes(x[1].slice(0, 80)));
ok(!lost.length, 'в «Уже рассказали» — каждый сюжет прошлых выпусков (' + past.length + '), а не только главные: ' + JSON.stringify(lost.slice(0, 3)));
ok(more.join('\n').length < 9000, 'эта добавка — ' + more.join('\n').length + ' знаков: запрос почти не дороже');
ok(/Формальный следующий шаг по теме, о которой уже рассказали/.test(told), 'следующий шаг без новой сути — повтор');
console.log(fails ? '\nОШИБОК: ' + fails : '\nИТОГ: всё ОК'); process.exit(fails ? 1 : 0);
