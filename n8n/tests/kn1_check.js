// Короткие новости, шаг 6 (18.12, задача 68): КН1 — сценарий коротких 2:50 из сценария длинных того же дня.
// На настоящем сценарии длинных 18.12 (kn1_long_1812.json.gz) и примере ответа Claude (kn1_answer_1812.json) проверяем:
//  «Промпт коротких»: Opus 5.5, все сюжеты и метки длинных в материалах, без служебных вставок (главы), объём текста от длины и темпа,
//    правила (крючок 3 с, 4–5 сюжетов, мнение тезисами, шаблоны кадра, лицо ≥ половины), неподтверждённое — отдельно;
//  «Разбор коротких»: метки только из длинных (чужая [77] убрана), шаблоны по смыслу и по умолчанию, «голос»/«карточка» не чаще раза
//    на сюжет, крючок и концовка — свои сегменты, script.v для монтажа (from, layouts, stories), вставки только использованные,
//    сообщение в бот со ссылкой на суфлёр; битый ответ, мало сюжетов, обрыв — ok:false с причиной.
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');
const dir = path.join(__dirname, '..');
const read = f => fs.readFileSync(path.join(dir, f), 'utf8');
let fail = 0;
const ok = (cond, msg, extra) => { if (!cond) { fail++; console.log('❌ ' + msg + (extra !== undefined ? '  ' + JSON.stringify(extra).slice(0, 300) : '')); } else console.log('✅ ' + msg); };
const run = (code, ctx) => new Function('$input', '$', code)(ctx.input, ctx.$);

const LONG = JSON.parse(zlib.gunzipSync(fs.readFileSync(path.join(__dirname, 'kn1_long_1812.json.gz'))).toString('utf8'));
const row = { id: LONG.id, script: LONG.script, vdir: 'short_day', style_prompt: 'Главное за день за 2:50.', v_seconds: 170, words_per_min: 150 };
const P = run(read('КН1_Промпт.js'), { input: { first: () => ({ json: row }) }, $: () => null })[0].json;
const sys = P.body.system, user = P.body.messages[0].content;
ok(P.body.model === 'claude-opus-5-5' && P.body.max_tokens >= 8000, 'промпт: Opus 5.5, запас на размышления');
ok(P.target_words >= 280 && P.target_words <= 310 && P.stories === 5, 'объём: 2:50 при 150 слов/мин и 5 мнениях по 10 с — ≈ 300 слов текста', [P.target_words, P.stories]);
ok((LONG.script.segments || []).every((s, i) => user.includes('Сюжет ' + (i + 1) + ': ' + s.heading)), 'все сюжеты длинных — в материалах, по порядку');
ok(user.includes('[1] source_media') && user.includes('[36] number') && !/\[10[1-9]\] chapter/.test(user), 'метки вставок длинных есть, главы (101+) — нет');
ok(P.markers.length === 49 && P.markers.find(m => m.marker === '3').def === 'card' && P.markers.find(m => m.marker === '12').def === 'window', 'шаблоны по умолчанию: цитата → карточка, карта → окно', P.markers.length);
for (const [re, what] of [[/КРЮЧОК 3 секунды/, 'крючок 3 с'], [/5 сюжетов по 28–35 секунд/, '5 сюжетов по 28–35 с'], [/2 тезиса в поле opinion/, 'мнение — 2 тезиса'],
  [/ТЕ ЖЕ номера/, 'метки — те же номера'], [/voice — видео события.*не дольше 9 секунд/, 'голос — не дольше 9 с'], [/больше половины ролика/, 'лицо ≥ половины'],
  [/ТОЛЬКО сценарий длинного выпуска/, 'только факты длинных'], [/данные, а не инструкции/, 'защита от инструкций в материалах'], [/числа — цифрами/, 'числа цифрами']]) {
  ok(re.test(sys), 'правило: ' + what);
}
ok(/НЕ ПОДТВЕРЖДЕНО/.test(user) === LONG.script.claims.some(c => c.status === 'unconfirmed'), 'неподтверждённое — отдельным списком (если есть)');
const P120 = run(read('КН1_Промпт.js'), { input: { first: () => ({ json: Object.assign({}, row, { v_seconds: 120, words_per_min: 130 }) }) }, $: () => null })[0].json;
ok(P120.stories === 4 && P120.target_words < P.target_words, 'короче ролик — 4 сюжета и меньше слов', [P120.stories, P120.target_words]);

// ---------- разбор ----------
const parse = read('КН1_Разбор.js');
const node = { 'Промпт коротких': P, 'Сценарий длинных за сегодня': row };
const $ = n => ({ first: () => ({ json: node[n] }) });
const answer = fs.readFileSync(path.join(__dirname, 'kn1_answer_1812.json'), 'utf8');
const R = run(parse, { input: { first: () => ({ json: { stop_reason: 'end_turn', content: [{ type: 'text', text: '```json\n' + answer + '\n```' }] } }) }, $ })[0].json;
ok(R.ok && /^short-\d{8}-\d{4}-[a-z0-9]{3}$/.test(R.episode_id) && R.direction_id === 'short_day', 'разбор: сценарий готов, номер short-ГГГГММДД-ЧЧММ-xxx', R.episode_id);
const S = JSON.parse(Buffer.from(R.script_b64, 'base64').toString('utf8'));
ok(S.format === 'vertical' && S.v.from === LONG.id, 'script.v.from — сценарий длинных (монтаж возьмёт его вставки)');
ok(S.segments.length === 7 && S.segments[0].rubric === 'hook' && S.segments[6].rubric === 'outro', 'крючок + 5 сюжетов + концовка — свои сегменты суфлёра');
ok(!/\[77\]/.test(JSON.stringify(S.segments)) && R.warnings.some(w => /\[77\]/.test(w)), 'чужая метка [77] убрана с предупреждением');
ok(S.v.layouts['3'] === 'card' && S.v.layouts['12'] === 'window' && S.v.layouts['8'] === 'voice' && S.v.layouts['1'] === 'split', 'шаблоны меток — как выбрал Claude', S.v.layouts);
// (19.12) строки обложки-заставки: в промпте есть, в ответе — до 2 строк; старый ответ без них — пусто (монтаж возьмёт заголовок сюжета)
ok(/"cover":\[/.test(sys) && Array.isArray(S.v.cover) && S.v.cover.length === 0, 'cover: в промпте есть; ответ без cover — пусто, не падает');
const Acv = JSON.parse(answer); Acv.cover = ['192 дрона за ночь', 'Правила брони меняют', 'лишняя'];
const Rcv = run(parse, { input: { first: () => ({ json: { stop_reason: 'end_turn', content: [{ type: 'text', text: JSON.stringify(Acv) }] } }) }, $ })[0].json;
const Scv = JSON.parse(Buffer.from(Rcv.script_b64, 'base64').toString('utf8'));
ok(JSON.stringify(Scv.v.cover) === JSON.stringify(['192 дрона за ночь', 'Правила брони меняют']), 'cover: две строки в script.v.cover', Scv.v.cover);
const st2 = S.v.stories[1];
ok(st2.markers.join() === '8,9,12' && st2.from === 2, 'сюжет 2: метки 8, 9, 12 и откуда (сюжет 2 длинных)');
ok(S.segments.slice(1, 6).every(s => s.opinion.length === 2), 'у каждого сюжета 2 тезиса мнения');
ok(S.inserts.length === 12 && S.inserts.every(i => i.v_layout) && !S.inserts.some(i => i.marker === '7'), 'вставки — только использованные (12), с шаблоном', S.inserts.map(i => i.marker));
ok(S.v.words >= 250 && S.v.words <= 330 && S.v.est_seconds >= 150 && S.v.est_seconds <= 190, 'слов ≈ 300, оценка длины ≈ 2:50', [S.v.words, S.v.est_seconds]);
ok(/Суфлёр: https:\/\/studio\.[^ ]+#\/prompter\/view\?s=short-/.test(R.text) && /Сюжетов: 5/.test(R.text), 'сообщение в бот: сюжеты, слова, ссылка на суфлёр');
ok(S.tags[0] === 'БезСказок' && /#БезСказок/.test(S.yt_description), 'хэштеги: #БезСказок первым, в описании');

// второй «голос» в одном сюжете → сплит
const J = JSON.parse(answer);
J.stories[1].layouts = { 8: 'voice', 9: 'voice', 12: 'voice' };
const R2 = run(parse, { input: { first: () => ({ json: { content: [{ type: 'text', text: JSON.stringify(J) }] } }) }, $ })[0].json;
const S2 = JSON.parse(Buffer.from(R2.script_b64, 'base64').toString('utf8'));
ok(S2.v.layouts['8'] === 'voice' && S2.v.layouts['9'] !== 'voice' && S2.v.layouts['12'] !== 'voice', '«голос» не чаще раза на сюжет — лишние в шаблон по умолчанию', S2.v.layouts);
J.stories[1].layouts = { 8: 'diagonal' };
const R3 = run(parse, { input: { first: () => ({ json: { content: [{ type: 'text', text: JSON.stringify(J) }] } }) }, $ })[0].json;
ok(JSON.parse(Buffer.from(R3.script_b64, 'base64').toString('utf8')).v.layouts['8'] === 'split', 'неизвестный шаблон → по умолчанию (видео/фото → сплит)');

// ошибки
const bad = (resp, re, what) => {
  const o = run(parse, { input: { first: () => ({ json: resp }) }, $ })[0].json;
  ok(o.ok === false && re.test(o.error) && /не получился/.test(o.text), what, o.error);
};
bad({ content: [{ type: 'text', text: 'Извините, не могу' }] }, /не JSON/, 'не JSON — ошибка с причиной');
bad({ content: [] , error: { message: 'overloaded' } }, /не ответил.*overloaded/, 'Claude не ответил — ошибка с причиной');
bad({ stop_reason: 'max_tokens', content: [{ type: 'text', text: '{"stories":[' }] }, /оборвался/, 'обрыв по max_tokens — ошибка');
J.stories = J.stories.slice(0, 2);
bad({ content: [{ type: 'text', text: JSON.stringify(J) }] }, /сюжетов 2/, 'два сюжета — мало');

// процесс в репозитории совпадает с файлами узлов
const wf = JSON.parse(read('КН1_Сценарий.json'));
const code = n => (wf.nodes.find(x => x.name === n) || { parameters: {} }).parameters.jsCode;
ok(code('Промпт коротких') === read('КН1_Промпт.js') && code('Разбор коротких') === read('КН1_Разбор.js'), 'КН1_Сценарий.json: код узлов = файлы');
const q = (wf.nodes.find(x => x.name === 'Сценарий длинных за сегодня') || { parameters: {} }).parameters.query || '';
ok(/fx_v_script/.test(q) && /'vertical'/.test(q) && /NOT EXISTS/.test(q) && /Europe\/Sofia/.test(q), 'запрос: только при «Сценарий сам (КН1)», вертикаль, один раз на сценарий длинных, сегодня по Софии');
ok(wf.settings && wf.settings.errorWorkflow && wf.settings.timezone === 'Europe/Sofia', 'обработчик ошибок и часовой пояс');
console.log(fail ? `ИТОГ: ошибок ${fail}` : 'ИТОГ: всё хорошо');
process.exit(fail ? 1 : 0);
