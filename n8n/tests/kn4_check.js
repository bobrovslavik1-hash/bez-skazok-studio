// Короткие новости, шаг 8 (19.12, задача 68): процесс КН4 «Публикация коротких новостей» — копия n8n/КН4_Публикация.json.
// Граф: берёт ОДИН выпуск из очереди (v_publish) только у вертикальных направлений с «Публикация одной кнопкой (КН4)», сразу помечает
// publishing (второй запуск его не возьмёт); YouTube — тем же входом, что длинные (канал «Без сказок»), повтор не грузит загруженное;
// Telegram — версия до 48 МБ с сервера монтажа; Facebook и Telegram — Студия; Threads нет нигде; сбой площадки не роняет остальные.
// Код: заголовок с #Shorts в пределах 100 знаков, хэштеги направления в описании без повторов, доступ — как у направления;
// итог: всё вышло — published, YouTube не принял или площадка не вышла — partial с причиной и подсказкой.
const fs = require('fs');
const path = require('path');
let fail = 0;
const ok = (cond, msg, extra) => { if (!cond) { fail++; console.log('❌ ' + msg + (extra !== undefined ? '  ' + JSON.stringify(extra).slice(0, 300) : '')); } else console.log('✅ ' + msg); };
const WF = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'КН4_Публикация.json'), 'utf8'));
const N = Object.fromEntries(WF.nodes.map(n => [n.name, n]));
const to = (a, out = 0) => (((WF.connections[a] || {}).main || [])[out] || []).map(x => x.node);
const q = N['Взять выпуск'].parameters.query;
ok(/status = 'v_publish'/.test(q) && /format = 'vertical'/.test(q) && /fx_v_publish = 'TRUE'/.test(q) && /LIMIT 1/.test(q) && /SKIP LOCKED/.test(q) && /'publishing'/.test(q),
  'очередь: один выпуск, только вертикаль с КН4, сразу publishing');
ok(N['YouTube: шортс'].credentials.youTubeOAuth2Api.id === 'Ayp26tMcBVjCtBBM' && N['YouTube: шортс'].onError === 'continueRegularOutput', 'YouTube — канал «Без сказок», сбой не роняет остальное');
ok(to('YouTube?', 0)[0] === 'Файл ролика' && to('YouTube?', 1)[0] === 'Версия для Telegram' && to('YouTube: шортс')[0] === 'Версия для Telegram'
  && to('Версия для Telegram')[0] === 'Facebook и Telegram' && to('Facebook и Telegram')[0] === 'Итог' && to('Итог')[0] === 'Сохранить итог', 'порядок: YouTube → Telegram-версия → Facebook и Telegram → итог');
ok(N['Facebook и Telegram'].parameters.url === 'http://studio:8000/internal/shorts/publish' && N['Версия для Telegram'].parameters.url === 'http://worker:8080/vertical/tg_version',
  'Facebook и Telegram — Студия, версия до 48 МБ — сервер монтажа');
ok(!JSON.stringify(WF).toLowerCase().includes('threads.net') && !/threads/i.test(N['Facebook и Telegram'].parameters.url), 'Threads — нигде');
ok(['Файл ролика', 'Версия для Telegram', 'Facebook и Telegram'].every(n => N[n].onError === 'continueRegularOutput'), 'сбой площадки не роняет остальные');

const run = (name, $input, $) => new Function('$input', '$', N[name].parameters.jsCode)($input, $);
const one = j => ({ first: () => ({ json: j }), all: () => [{ json: j }] });
const script = { yt_title: 'Удар по Крымскому мосту, бронь и 730 тысяч украинцев: главное за 18 декабря', yt_description: 'Пять новостей дня.\n\n#БезСказок #новости' };
const W = run('Что публикуем', one({ id: 'short_day-20261219-1500-vabc', direction_id: 'short_day', youtube_id: '', script: JSON.stringify(script),
  publish_youtube: 'TRUE', youtube_privacy: 'unlisted', hashtags: '#БезСказок #Украина' }), () => null)[0].json;
ok(W.youtube && W.privacy === 'unlisted' && W.path === '/data/media/short_day-20261219-1500-vabc/out/final.mp4', 'грузим на YouTube, доступ как у направления, файл выпуска');
ok(W.title.length <= 100 && W.title.endsWith('#Shorts'), 'заголовок с #Shorts в пределах 100 знаков', W.title);
ok(W.description.includes('#Украина') && (W.description.match(/#БезСказок/g) || []).length === 1, 'хэштеги направления — без повторов', W.description);
const W2 = run('Что публикуем', one({ id: 'x', youtube_id: 'AbC', script: {}, publish_youtube: 'TRUE', youtube_privacy: 'weird' }), () => null)[0].json;
ok(!W2.youtube && W2.done_before === 'AbC' && W2.privacy === 'private', 'уже на YouTube — второй раз не грузим; непонятный доступ — закрытый');
// (19.12, авария: ≈285 сообщений «опубликованы · undefined») пустая очередь: Postgres на UPDATE … RETURNING без строк отдаёт {success:true} —
// процесс должен молча закончиться: ни публикации, ни сообщения в бот
ok(run('Что публикуем', one({ success: true }), () => null).length === 0, 'пустая очередь ({success:true}) — дальше не идём, сообщения нет');
ok(run('Итог', one({}), n => ({ 'Что публикуем': one({}) })[n]).length === 0, 'итог без выпуска — ничего не пишем в бот');
// (19.12) хэштеги шортса: тема в заголовке перед #Shorts, ссылка на длинный выпуск в описании, теги YouTube
const W3 = run('Что публикуем', one({ id: 'y', direction_id: 'short_day', youtube_id: '', publish_youtube: 'TRUE', hashtags: '#БезСказок #новости', long_yt: 'LongId1',
  script: { yt_title: 'Удар по мосту', yt_description: 'Пять новостей.\nПолный разбор — в длинном выпуске: ссылка\n#БезСказок #КрымскийМост #Бронирование', tags: ['Крымский мост'] } }), () => null)[0].json;
ok(/#КрымскийМост #Shorts$/.test(W3.title), 'тема — в заголовке перед #Shorts', W3.title);
ok(W3.description.includes('youtu.be/LongId1') && !/ссылка/.test(W3.description) && /^#БезСказок/m.test(W3.description.split('\n\n').pop()), 'ссылка на длинный, без слова-заглушки, #БезСказок первым', W3.description);
ok(W3.yt_tags.split(',').includes('Крымский мост') && W3.yt_tags.includes('Без сказок'), 'теги YouTube заполнены', W3.yt_tags);
// (22.12, задача 69) готовые тексты из Студии (meta.vpub): YouTube грузит ровно их, тема — в заголовке, ссылок нет, закреп — в сообщении
ok(/k\.meta->'vpub' AS vpub/.test(q), 'очередь отдаёт готовые тексты (meta.vpub)');
const vp = { youtube: { title: 'Крымский мост: поездов нет', description: 'Крючок.\n\n0:04 Крымский мост: 20+ попаданий\n\nЧинить или нет?\n\n#БезСказок #КрымскийМост #ГлавноеЗаДень' }, tags: ['#БезСказок', '#КрымскийМост', '#ГлавноеЗаДень'], pin: 'Чинить или нет?' };
for (const [v, how] of [[vp, 'объектом'], [JSON.stringify(vp), 'строкой']]) {
  const W4 = run('Что публикуем', one({ id: 'z', direction_id: 'short_day', youtube_id: '', publish_youtube: 'TRUE', youtube_privacy: 'private', hashtags: '#БезСказок #ГлавноеЗаДень #новости', long_yt: 'LongId1',
    script: { yt_title: 'старый', yt_description: 'старое', tags: ['Крымский мост'] }, vpub: v }), () => null)[0].json;
  ok(W4.title === 'Крымский мост: поездов нет #КрымскийМост #Shorts' && W4.description === vp.youtube.description && !/youtu/.test(W4.description) && W4.pin === vp.pin, 'готовые тексты Студии (' + how + ') — как есть, без ссылки', W4.title);
}
ok(run('Что публикуем', one({ id: 'z2', youtube_id: '', publish_youtube: 'TRUE', hashtags: '#БезСказок', vpub: 'битый', script: { yt_title: 'Старый', yt_description: 'Текст' } }), () => null)[0].json.title.startsWith('Старый'), 'vpub нет или битый — собираем, как раньше');
const I = (w, yt, soc) => run('Итог', one({}), n => ({ 'Что публикуем': one(w), 'YouTube: шортс': one(yt), 'Facebook и Telegram': one({ social: soc }) })[n])[0].json;
let R = I(W, { uploadId: 'Vid123' }, { facebook: { ok: true, url: 'fb' }, telegram: { ok: true, url: 'tg' } });
ok(/«Видео по теме»/.test(R.text) && !/📌/.test(R.text), 'сообщение: как поставить «Видео по теме»; нет закрепа — нет строки', R.text);
ok(/📌 Закрепи комментарий: Чинить/.test(I(Object.assign({}, W, { pin: 'Чинить или нет?', long_yt: 'L1' }), { uploadId: 'V' }, {}).text), 'сообщение: текст закреплённого комментария');
ok(R.status === 'published' && R.youtube_id === 'Vid123' && /shorts\/Vid123/.test(R.text) && /unlisted/.test(R.text), 'всё вышло — published, ссылка на Shorts', R.text);
R = I(W, { error: { message: 'quotaExceeded' } }, { telegram: { ok: false, error: 'канал не подключён' } });
ok(R.status === 'partial' && /quotaExceeded/.test(R.text) && /Telegram: канал не подключён/.test(R.text) && /ещё раз/.test(R.text), 'YouTube и Telegram не вышли — partial с причинами', R.text);
console.log(fail ? `ИТОГ: ошибок: ${fail}` : 'ИТОГ: всё хорошо');
process.exit(fail ? 1 : 0);
