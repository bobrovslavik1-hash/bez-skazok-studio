// Короткие новости, шаг 6 (18.12, задача 68): КН1 — сценарий коротких 2:50 из сценария длинных того же дня.
// На настоящем сценарии длинных 18.12 (kn1_long_1812.json.gz) и примере ответа Claude (kn1_answer_1812.json) проверяем:
//  «Промпт коротких»: Sonnet 5.6, все сюжеты и метки длинных в материалах, без служебных вставок (главы), объём текста от длины и темпа,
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
// $input здесь — как в n8n: выход «Попытки», без сценария (22.12)
const prompt = r => run(read('КН1_Промпт.js'), { input: { first: () => ({ json: { key: 'kn1:tries:x' } }) }, $: n => ({ first: () => ({ json: n === 'Сценарий длинных за сегодня' ? r : {} }) }) })[0].json;
const P = prompt(row);
const sys = P.body.system, user = P.body.messages[0].content;
ok(P.body.model === 'claude-sonnet-5-6' && P.body.max_tokens >= 8000, 'промпт: Sonnet 5.6 (22.12, вдвое дешевле Opus), запас на размышления');
ok(/первый — тот, о котором крючок/.test(P.body.system) && /без стрелок/.test(P.body.system), 'первый сюжет отвечает на крючок; заголовок без стрелок');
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
const P120 = prompt(Object.assign({}, row, { v_seconds: 120, words_per_min: 130 }));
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
ok(/Суфлёр короткого: https:\/\/studio\.[^ ]+#\/prompter\/view\?s=short-/.test(R.text) && /Сюжетов: 5/.test(R.text), 'сообщение в бот: сюжеты, слова, ссылка на суфлёр');
ok(/^📱 <b>КОРОТКИЙ · снимай вертикально · 3 минуты<\/b>\n/.test(R.text), 'сообщение в бот: первой строкой — что это короткий и как снимать (22.12)', R.text.slice(0, 80));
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

// ---------- тексты под площадки (22.12, задача 69): тем же вызовом — YouTube, Facebook, Telegram, закреп, вопрос, хэштеги ----------
ok(/hook_line/.test(sys) && /fb_text/.test(sys) && /"question":/.test(sys) && /МОСТИК/.test(sys) && /вопрос зрителю из поля question/.test(sys), 'промпт просит тексты под площадки, мостик и вопрос в концовке');
const At = Object.assign(JSON.parse(answer), { yt_title: 'Крымский мост: поездов нет, а Аксёнов говорит обратное', hook_line: 'Два начальника. Два ответа. Один мост. https://t.me/x [3]',
  fb_text: 'Аксёнов: поезда идут. Москва в тот же день: мост не годен. По-моему, врать про мост уже незачем.', question: 'Мост чинить или уже нет смысла?',
  hashtags: ['#БезСказок', 'Крымский мост', '#Сумщина', '#новости', '#Бронирование', '#Германия'] });
delete At.description;
const rowT = Object.assign({}, row, { hashtags: '#БезСказок #ГлавноеЗаДень #новости' });
const $t = n => ({ first: () => ({ json: n === 'Сценарий длинных за сегодня' ? rowT : node[n] }) });
const Rt = run(parse, { input: { first: () => ({ json: { stop_reason: 'end_turn', content: [{ type: 'text', text: JSON.stringify(At) }] } }) }, $: $t })[0].json;
const Pb = JSON.parse(Buffer.from(Rt.script_b64, 'base64').toString('utf8')).pub;
ok(JSON.stringify(Pb.tags) === JSON.stringify(['#БезСказок', '#КрымскийМост', '#Сумщина', '#Бронирование', '#ГлавноеЗаДень']), 'хэштеги: канал первым, 3 темы слитно, рубрика — всего 5, без общих', Pb.tags);
const allT = [Pb.youtube.description, Pb.facebook.text, Pb.telegram.text, Pb.pin, Pb.youtube.title].join('\n');
ok(!/https?:|t\.me|ссылк|\[\d+\]/i.test(allT), 'в текстах нет ссылок, слова «ссылка» и меток вставок', allT.slice(0, 200));
ok(Pb.youtube.description.startsWith('Два начальника.') && /За 3 минуты:\n— /.test(Pb.youtube.description) && (Pb.youtube.description.match(/^— /gm) || []).length === 5
  && Pb.youtube.description.includes('Мост чинить или уже нет смысла?') && /за 18 декабря\./.test(Pb.youtube.description), 'YouTube: крючок → список сюжетов → вопрос → длинный выпуск с датой → хэштеги', Pb.youtube.description);
ok(Pb.facebook.text.startsWith('Аксёнов: поезда идут.') && (Pb.facebook.text.match(/#/g) || []).length === 5 && !/^— /m.test(Pb.facebook.text), 'Facebook: свой крючок, вопрос, до 5 хэштегов, без списка', Pb.facebook.text);
ok(!/#/.test(Pb.telegram.text) && Pb.telegram.text.includes('Мост чинить'), 'Telegram: без хэштегов и ссылки — их добавит Студия');
ok(/<pre>/.test(Rt.text) && /<code>Крымский мост: поездов нет/.test(Rt.text) && Rt.text.length < 4096 && (Rt.text.match(/<(pre|code|b)>/g) || []).length === (Rt.text.match(/<\/(pre|code|b)>/g) || []).length,
  'сообщение в бот: тексты блоками «нажал — скопировал», теги закрыты, влезает', Rt.text.length);
const longA = Object.assign({}, At, { stories: At.stories.map(x => Object.assign({}, x, { heading: 'Очень длинный заголовок сюжета ' + 'а'.repeat(28) })), title: 'т'.repeat(100), yt_title: 'з'.repeat(90),
  hook_line: 'к'.repeat(160), fb_text: 'ф '.repeat(400), question: 'в '.repeat(100) });
const Rl = run(parse, { input: { first: () => ({ json: { content: [{ type: 'text', text: JSON.stringify(longA) }] } }) }, $: $t })[0].json;
ok(Rl.ok && Rl.text.length <= 4096 && (Rl.text.match(/<pre>/g) || []).length === (Rl.text.match(/<\/pre>/g) || []).length, 'длинные тексты: сообщение не рвётся посередине HTML', Rl.text.length);
const old = JSON.parse(Buffer.from(R.script_b64, 'base64').toString('utf8'));
ok(old.pub && old.pub.tags[0] === '#БезСказок' && old.pub.tags.length <= 5 && R.warnings.some(w => /нет вопроса зрителю/.test(w)), 'старый ответ без новых полей не ломается, о вопросе — предупреждение', old.pub.tags);
ok(/d\.hashtags/.test((JSON.parse(read('КН1_Сценарий.json')).nodes.find(x => x.name === 'Сценарий длинных за сегодня') || { parameters: {} }).parameters.query), 'запрос отдаёт хэштеги направления');

// ---------- полная цепочка, как в n8n (22.12, задача 69) ----------
// 21.12 текста под короткий не было: «Промпт коротких» брал $input, а перед ним стоит «Попытка» (счётчик) — она отдаёт только {key}.
// Claude дважды получил пустой сценарий. Прежний тест подавал строку сразу в промпт и этого не видел. Здесь каждый узел получает
// ровно то, что отдал предыдущий по связям КН1_Сценарий.json: база, Claude и Telegram — заглушки, код узлов — настоящий.
const walk = (mocks) => {
  const got = {}, trail = [];
  let cur = 'Каждые 10 минут', data = {};
  for (let i = 0; i < 20 && cur; i++) {
    const n = wf.nodes.find(x => x.name === cur);
    trail.push(cur);
    let branch = 0;
    if (/\.code$/.test(n.type)) {
      const inp = data;
      const r = run(n.parameters.jsCode, { input: { first: () => ({ json: inp }), all: () => [{ json: inp }] }, $: x => ({ first: () => ({ json: got[x] }) }) });
      if (!r.length) break;
      data = r[0].json;
    } else if (/\.if$/.test(n.type)) branch = data.ok ? 0 : 1;
    else if (mocks[cur]) data = mocks[cur](data);
    got[cur] = data;
    const out = ((wf.connections[cur] || {}).main || [])[branch] || [];
    cur = out.length ? out[0].node : '';
  }
  return { got, trail };
};
const base = { 'Сценарий длинных за сегодня': () => row, 'Попытка': () => ({ key: 'kn1:tries:' + LONG.id }), 'Сохранить сценарий': () => ({ success: true }) };
let asked = 0;
const W1 = walk(Object.assign({}, base, { 'Opus: короткие': () => { asked++; return { stop_reason: 'end_turn', content: [{ type: 'text', text: answer }] }; } }));
const u1 = (((W1.got['Промпт коротких'] || {}).body || {}).messages || [{}])[0].content || '';
ok((LONG.script.segments || []).every((s, i) => u1.includes('Сюжет ' + (i + 1) + ': ' + s.heading)) && (W1.got['Промпт коротких'] || {}).long_id === LONG.id,
  'цепочка: после «Попытки» в промпт дошёл весь сценарий длинных (21.12 доходил пустой)', [u1.length, (W1.got['Промпт коротких'] || {}).long_id]);
ok(asked === 1 && W1.trail.includes('Сохранить сценарий') && W1.trail.at(-1) === 'Сообщить: готово', 'цепочка: Claude один раз → «Сохранить сценарий» → «Сообщить: готово»', W1.trail);
// пустой сценарий длинных — стоп ДО Claude (деньги), ошибкой: её видно в журнале и в боте
asked = 0;
let stopped = '';
try {
  walk(Object.assign({}, base, { 'Сценарий длинных за сегодня': () => ({ id: LONG.id, vdir: 'short_day', script: { segments: [] } }),
    'Opus: короткие': () => { asked++; return {}; } }));
} catch (e) { stopped = String(e.message); }
ok(asked === 0 && /без текста/.test(stopped) && stopped.includes(LONG.id), 'пустой сценарий длинных — ошибка до вызова Claude, с номером выпуска', stopped);

console.log(fail ? `ИТОГ: ошибок ${fail}` : 'ИТОГ: всё хорошо');
process.exit(fail ? 1 : 0);
