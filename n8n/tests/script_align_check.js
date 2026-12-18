// Дубли по сценарию (18.12, Главный план 5, fx_script_align): проверка К5 «Монтажный план» на подделках и на настоящих записях.
// node n8n/tests/script_align_check.js n8n/К5_Монтажный_план.js n8n/tests/data_2026-11-30.json.gz n8n/tests/data_2026-12-01.json.gz n8n/tests/data_2026-12-10.json.gz
// Подделки (только новый поиск, прежний выключен): заход с другого слова, обрыв посреди фразы, три попытки подряд, одинаково
// начинающиеся соседние фразы, мнение своими словами, заголовок вслух. Настоящие записи (новый вместе с прежним): все прежние вырезы
// на месте, новых немного и не длиннее 30 с, ни один новый вырез не задевает мнение; на 10.12 находится глава 105 (прежний поиск её терял).
const fs = require('fs'), zlib = require('zlib');
const [codeFile, ...dataFiles] = process.argv.slice(2);
const code = fs.readFileSync(codeFile, 'utf8');
let fails = 0;
const check = (cond, msg) => { console.log((cond ? 'ОК  ' : 'ОШИБКА ') + msg); if (!cond) fails++; };

function runK5(script, words, flags) {
  const dir = Object.assign({ id: 'news', fx_smart_anchors: 'TRUE', fx_hidden_pauses: 'TRUE', fx_align: 'TRUE', fx_review_reel: 'TRUE' }, flags);
  const nodes = { 'Загрузить эпизод': [{ json: { id: 't', direction_id: 'news', script } }], 'Расшифровка готова': [{ json: { words: words.map(([s, e, t]) => ({ text: t, start: s, end: e })) } }],
    'Звук для расшифровки': [{ json: { screen_share: 0.05 } }], 'Направления': [{ json: dir }] };
  const $ = (n) => ({ first: () => nodes[n][0], all: () => nodes[n] });
  const ins = (script.inserts || []).map(i => ({ json: { marker: String(i.marker), kind: i.kind, path: '/x/' + i.marker, status: 'ok', note: '', spec: {} } }));
  return new Function('$', '$input', 'Buffer', code)($, { all: () => ins }, Buffer)[0].json;
}
const keptText = (out, words) => words.filter(([s]) => out.edl.keep.some(k => s >= k.in_ms && s < k.out_ms)).map(w => w[2]).join(' ');

// ---------- подделки ----------
// речь: строка, «|» — пауза 900 мс; слово 320 мс + 80 мс
function speak(text) {
  const out = []; let t = 500;
  for (const part of text.split('|')) { for (const w of part.trim().split(/\s+/).filter(Boolean)) { out.push([t, t + 320, w]); t += 400; } t += 900; }
  return out;
}
const FILL = 'Это обычное предложение сценария для разгона, чтобы было с чем сравнивать. Дальше идёт ещё одна фраза про погоду и дороги в регионе.';
const TAIL = 'Последняя фраза сюжета говорит о планах на завтра и выходные. Спасибо, что смотрите этот выпуск до конца.';
const SA_ONLY = { fx_retake_window: 'FALSE', fx_script_align: 'TRUE' };
function synth(name, segText, spoken, wantKept, wantGone, extraSeg) {
  const segs = [{ heading: 'Первый сюжет дня', text: FILL + ' ' + segText + ' ' + TAIL }].concat(extraSeg || []);
  const script = { segments: segs, chapters: [], inserts: [] };
  const words = speak(FILL + ' | ' + spoken + ' | ' + TAIL + (extraSeg ? ' | ' + extraSeg.map(s => s.spoken).join(' | ') : ''));
  const out = runK5(script, words, SA_ONLY);
  const kept = keptText(out, words).toLowerCase().replace(/[^\p{L}\p{N}\s-]/gu, ' ').replace(/\s+-\s+|\s+/g, ' ').trim();
  const okK = wantKept.every(x => kept.includes(x.toLowerCase())), okG = wantGone.every(x => !kept.includes(x.toLowerCase()));
  check(okK && okG, name + (okK && okG ? '' : ' → осталось: «' + kept.slice(kept.indexOf('дороги в регионе'), kept.indexOf('последняя')).slice(0, 220) + '»'));
  return out;
}
synth('заход с другого слова: «Киев назвал мою цену… назвал свою цену» → первое слово остаётся',
  'Киев назвал свою цену за прекращение огня в регионе.', 'Киев назвал мою цену | назвал свою цену за прекращение огня в регионе.',
  ['киев назвал свою цену за прекращение огня'], ['мою цену']);
synth('обрыв посреди фразы и заход заново с начала',
  'Поисково-спасательная операция в торговом центре завершена сегодня утром.', 'Поисково-спасательная операция в торговом | Поисково-спасательная операция в торговом центре завершена сегодня утром.',
  ['поисково-спасательная операция в торговом центре завершена'], ['в торговом поисково']);
synth('три попытки подряд — остаётся последняя',
  'Министр финансов предложил поднять налог на прибыль банков до двадцати процентов.',
  'Министр финансов предложил поднять | Министр финансов предложил поднять налог на | Министр финансов предложил поднять налог на прибыль банков до двадцати процентов.',
  ['министр финансов предложил поднять налог на прибыль банков'], ['поднять министр', 'налог на министр']);
synth('«может закончиться, а может и не закончиться» (живая фраза, 17.12) — не дубль',
  'Война может и не закончиться весной, если давят только на одну сторону.',
  'Война может закончиться, а может и не закончиться весной, если давят только на одну сторону.',
  ['может закончиться а может и не закончиться весной'], []);
synth('настоящий текст 17.12: в сценарии «…война может закончиться.», сказано «…может закончиться, а может и не закончиться» — не дубль',
  'От того, чью версию примет Белый дом, зависят условия, на которых война может закончиться. Если давят только на одну сторону, договорённость будет за её счёт.',
  'От того, чью версию примет Белый дом, зависят условия, на которых война может закончиться, а может и не закончиться. Если давят только на одну сторону, договорённость будет за её счёт.',
  ['война может закончиться а может и не закончиться если давят'], []);
synth('одинаково начинающиеся соседние фразы — не дубль',
  'По данным Генштаба, за сутки сбито сорок дронов. По данным Генштаба, ракет было семь.',
  'По данным Генштаба, за сутки сбито сорок дронов. | По данным Генштаба, ракет было семь.',
  ['сбито сорок дронов по данным генштаба ракет было семь'], []);
synth('заголовок сюжета вслух перед текстом — не дубль',
  'Эстония закрыла все пункты пропуска на границе с Россией до весны.',
  'Эстония закрыла границу | Эстония закрыла все пункты пропуска на границе с Россией до весны.',
  ['все пункты пропуска на границе'], [], null);
{
  const op = { heading: 'Мнение', text: 'Короткий факт про выборы в парламент страны прошёл вчера.', opinion: ['что думаю о выборах'],
    spoken: 'Короткий факт про выборы в парламент страны прошёл вчера. | Знаете, я думаю, выборы в парламент — это всегда про деньги, и страны вокруг смотрят, что вчера было, и делают выводы.' };
  const out = synth('мнение своими словами (слова из сценария вперемешку) — не режется', 'Обычная фраза без повторов про экономику страны.',
    'Обычная фраза без повторов про экономику страны.', ['знаете я думаю выборы в парламент это всегда про деньги'], [], [op]);
  check((out.stats.script_align || {}).found === 0, 'в мнении уверенных дублей нет: ' + JSON.stringify(out.stats.script_align));
}
{
  const script = { segments: [{ heading: 'Тест', text: FILL + ' ' + TAIL }], chapters: [], inserts: [] };
  const out = runK5(script, speak(FILL + ' | ' + TAIL), { fx_script_align: 'FALSE' });
  check(out.stats.script_align === undefined, 'переключатель выключен — выравнивания нет (как раньше)');
}

// ---------- настоящие записи: новое вместе с прежним ----------
for (const f of dataFiles) {
  const D = JSON.parse(zlib.gunzipSync(fs.readFileSync(f)).toString('utf8'));
  const name = f.split('/').pop();
  const A = runK5(D.script, D.words, {}), B = runK5(D.script, D.words, { fx_script_align: 'TRUE' });
  const cuts = (o) => { const k = o.edl.keep, c = []; for (let i = 1; i < k.length; i++) c.push([k[i - 1].out_ms, k[i].in_ms]); return c; };
  const ca = cuts(A), cb = cuts(B);
  const inside = (x, ys) => ys.some(y => y[0] <= x[0] + 50 && y[1] >= x[1] - 50);
  const lost = ca.filter(c => c[1] - c[0] > 300 && !inside(c, cb));
  check(!lost.length, `${name}: все прежние вырезы на месте` + (lost.length ? ' — пропали: ' + lost.map(c => (c[0] / 1000).toFixed(1)).join(', ') : ''));
  const sa = B.stats.script_align || {};
  check(!sa.off && sa.jumps >= 0, `${name}: выравнивание прошло (возвратов ${sa.jumps}, уверенных ${sa.found}, под вопросом ${sa.doubt})`);
  const added = cb.filter(c => !ca.some(x => x[0] < c[1] && x[1] > c[0]));
  check(added.length <= 4 && added.every(c => c[1] - c[0] <= 30500), `${name}: новых вырезов немного и короткие (${added.map(c => ((c[1] - c[0]) / 1000).toFixed(1) + ' с').join(', ') || 'нет'})`);
  const ops = (B.stats.opinion || []).filter(o => o.from_ms != null);
  check(!ops.length || added.every(c => !ops.some(o => c[0] < o.to_ms && c[1] > o.from_ms)), `${name}: новые вырезы не в мнении`);
  check((B.stats.inserts_placed || 0) >= (A.stats.inserts_placed || 0), `${name}: вставок не меньше (${A.stats.inserts_placed} → ${B.stats.inserts_placed})`);
  const chA = (A.edl.inserts || []).filter(x => x.kind === 'chapter').length, chB = (B.edl.inserts || []).filter(x => x.kind === 'chapter').length;
  check(chB >= chA, `${name}: глав встало не меньше (${chA} → ${chB})`);
  if (/2026-12-10/.test(name)) check(chB === chA + 1 && !(B.stats.inserts_missed || []).some(m => String(m.marker) === '105'), `${name}: глава 105 нашлась по сценарию`);
}
console.log(fails ? `ОШИБОК: ${fails}` : 'script_align ok');
process.exit(fails ? 1 : 0);
