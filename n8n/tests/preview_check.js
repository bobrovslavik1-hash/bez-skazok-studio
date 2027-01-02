// Сообщение «Готово превью» (К5, узел «Превью»): строка «👂» про слух (22.12, задача 71) — и без слуха всё как раньше.
// Запуск: node n8n/tests/preview_check.js
const fs = require('fs'), path = require('path');
const code = fs.readFileSync(path.join(__dirname, '..', 'К5_Превью.js'), 'utf8');
let bad = 0; const ok = (c, t) => { console.log((c ? '✓ ' : '✗ ') + t); if (!c) bad++; };
function run(stats, inserts = [], sc = {}, res = {}) {
  const st = Object.assign({ total_ms: 1500000, cut_ms: 180000, inserts_placed: 40, inserts_missed: [], low_conf: [], opinion: [],
    hidden_cuts: [{ at_ms: 61000, kind: 'второй заход' }, { at_ms: 122000, kind: 'повтор слова' }], local_asr: { status: 'ok', inserted: 0, retimed: 3 } }, stats);
  const D = {
    'Эпизод': [{ episode_id: 'news-t', script_id: 's1', has_script: true }],
    'Монтажный план': [{ stats: st, edl: { inserts }, chapters_text: '' }],
    'Рендер готов': [{ result: { final_url: 'https://x/final.mp4', shorts: [], review: { url: 'https://x/r.mp4', n: 3, duration_ms: 21000 }, ...res } }],
    'Итог проверки': [{ qc_ok: true, bad: [], pre: true }],
    'Сверка со сценарием': [{ coverage: 97 }],
    'Загрузить эпизод': [{ script: { title: 'Проверка', inserts: [], segments: [], ...sc }, direction_id: 'news' }],
    'Вставки эпизода': [], 'Направления': [{ id: 'news', fx_doubts: 'TRUE' }],
  };
  const $ = (n) => { if (!(n in D)) throw new Error('нет узла ' + n); const it = D[n].map(json => ({ json })); return { first: () => it[0], last: () => it[it.length - 1], all: () => it }; };
  return new Function('$', '$input', code)($, null)[0].json.text;
}
const a = run({});
ok(a.includes('✂️ Вырезал запинки — глянь стыки: 1:01 (второй заход), 2:02 (повтор)') && !a.includes('👂') && !a.includes('Слух'), 'без слуха — как раньше: строка «глянь стыки», про слух ни слова');
ok(run({ ear: null }) === a, 'ear: null — то же самое');
const b = run({ ear: { v: 'e1', joints: 25, clean: 22, cut: 2, restored: 1, log: [{ at_ms: 192000, kind: 'вырезал', text: 'должны рас' }, { at_ms: 460000, kind: 'вырезал', text: 'и и' }, { at_ms: 700000, kind: 'вернул', text: 'и Залужный' }, { at_ms: 800000, kind: 'проверь', text: 'неразборчиво' }] } });
ok(b.includes('👂 Склейки на слух: чистых 22 из 25; вырезал оговорок: 2 — 3:12, 7:40; вернул слова: 1 — 11:40\n'), 'слух сработал — сколько чистых, что вырезал и вернул, с временем');
ok(!b.includes('глянь стыки') && b.includes('Нарезка мест для проверки</a></b> — 3 места'), 'слух сработал — «глянь стыки» не зовёт, нарезка на месте');
const c = run({ ear: { v: 'e1', joints: 5, clean: 5, cut: 0, restored: 0, log: [] } });
ok(c.includes('👂 Склейки на слух: чистых 5 из 5\n'), 'всё чисто — короткая строка');
const d = run({ ear: { off: 'timeout', error: '' } });
ok(d.includes('ℹ️ Слух не сработал (timeout)') && d.includes('глянь стыки'), 'слух не сработал — сказано почему, прежняя строка на месте');
ok([a, b, c, d].every(t => t.length < 4000), 'сообщение влезает в Telegram');
// 23.12 (задача 76): живое видео
const e1 = run({ inserts_missed: [{ marker: '2', why: 'под живым видео' }, { marker: '9', why: 'фраза не найдена' }] }, [{ marker: '1', live: true, dur_ms: 18000 }, { marker: '3', live: true, dur_ms: 14000 }, { marker: '4', dur_ms: 8000 }]);
ok(e1.includes('🎬 Живое видео: 2 куска, всего 0:32\n'), 'живое видео — сколько кусков и секунд');
ok(e1.includes('Не встали 1 из 41') && !e1.includes('№2 '), 'фото под живым видео — не в списке «Не встали»');
ok(!a.includes('Живое видео'), 'без живого видео — строки нет');
// 25.12 (задача 86): сюжет не прочитан — одной строкой, его вставки — не в списке «Не встали»
const sk = { skipped: [{ n: 9, title: 'Россия изнутри: призыв 286 тысяч на 2027 год' }], inserts_missed: [{ marker: '39', why: 'сюжет не прочитан' }, { marker: '109', why: 'сюжет не прочитан' }, { marker: '9', why: 'фраза не найдена' }] };
const f1 = run(sk, [], { yt_description: 'Финляндия сбила ракету. Также: Путин подписал призыв, 286 тысяч человек.' });
ok(f1.includes('⏭ <b>Не прочитан сюжет:</b> «Россия изнутри: призыв 286 тысяч на 2027 год» — без его вставок, номера сюжетов идут подряд. В описании он упомянут — поправь перед публикацией.\n'), 'пропущенный сюжет назван, описание проверено');
ok(f1.includes('Не встали 1 из 41') && !f1.includes('№39') && !f1.includes('№109'), 'его вставки — не в списке «Не встали»');
ok(!run(sk, [], { yt_description: 'Финляндия сбила ракету.' }).includes('В описании') && !a.includes('Не прочитан'), 'в описании нет — не пишем; прочитано всё — строки нет');
// 25.12 (задача 86): длинное сообщение укорачиваем целыми строками — иначе Telegram не примет оборванный тег и превью с кнопками не придёт
const many = { inserts_missed: Array.from({ length: 30 }, (_, i) => ({ marker: String(i + 1), why: 'длинная причина, почему вставка номер ' + i + ' не встала на своё место в этом выпуске' })), low_conf: Array.from({ length: 90 }, (_, i) => ({ marker: String(i), at_ms: i * 30000 })) };
const longSc = { yt_title: 'Заголовок выпуска', yt_description: 'Описание. '.repeat(60) }, link = 'https://media.example/' + 'x'.repeat(260);
const g1 = run(many, [], longSc, { shorts: [1, 2, 3].map(i => ({ url: link + i })), srt_url: link + 's', final_url: link + 'f', review: { url: link + 'r', n: 9, duration_ms: 60000 }, file_check: { stop: ['чёрные кадры 12 с у 3:10'], warn: [] } });
const tags = (t) => [...t.matchAll(/<(\/?)([a-z]+)[^<>]*>/g)].every((m, i, a) => m[1] ? a.slice(0, i).filter(x => x[2] === m[2] && !x[1]).length >= a.slice(0, i + 1).filter(x => x[2] === m[2] && x[1]).length : true)
  && (t.match(/<[a-z]/g) || []).length === (t.match(/<\//g) || []).length && !/<[^>]*$/.test(t);
const vis = (t) => t.replace(/<[^>]+>/g, '').length;
const g2 = run({ ...many, low_conf: Array.from({ length: 500 }, (_, i) => ({ marker: String(i), at_ms: i * 3000 })) }, [], longSc, { shorts: [1, 2, 3].map(i => ({ url: link + i })), final_url: link + 'f', review: { url: link + 'r', n: 9, duration_ms: 60000 }, file_check: { stop: ['чёрные кадры 12 с у 3:10'], warn: [] } });
ok(g1.length > 4000 && vis(g1) <= 4000 && tags(g1), 'длинное из-за ссылок: ничего не пропало, теги закрыты (' + g1.length + ', видимых ' + vis(g1) + ')');
ok(vis(g2) <= 4000 && tags(g2) && !g2.includes('Проверь место вставок') && g2.includes('Не встали 30'), 'длиннее 4000 видимых: ушли целые строки, теги закрыты (' + vis(g2) + ')');
ok(['Файл с ошибкой', 'Смотреть выпуск', 'Нарезка мест для проверки', 'Шортс 3', '<b>Заголовок:</b>'].every(x => g1.includes(x) && g2.includes(x)), 'длинное: ссылки, заголовок и «файл с ошибкой» на месте');
ok([a, b, f1].every(tags), 'обычное: теги закрыты, строки не тронуты');
// 25.12 (задача 86): число прозвучало не так, как в сценарии
const m1 = run({}, [], {}, { misread: [{ at_ms: 263150, said: '436', script: '346' }] });
ok(m1.includes('🔢 <b>Число не как в сценарии:</b> 4:23 — «436», в сценарии «346». Послушай это место.\n'), 'оговорка в числе — где, что сказал и что в сценарии');
ok(run({}, [], {}, { misread: [] }) === a, 'оговорок нет — строки нет');
// 02.01.27 (задача 101): шортс пропал — в сообщении его номер, название и причина; номера остальных — из имён файлов
const sh = [{ name: 'short_1', url: 'https://x/s1.mp4' }, { name: 'short_3', url: 'https://x/s3.mp4' }];
const s1 = run({ shorts_missed: [{ n: 2, title: 'Бомба под <машиной>', why: 'его сюжет не прочитан' }], shorts_facts: [3] }, [], {}, { shorts: sh });
ok(s1.includes('s1.mp4">Шортс 1</a>\n') && s1.includes('s3.mp4">Шортс 3</a> — из фактов: мнения к этому сюжету в записи нет\n') && !s1.includes('Шортс 2</a>'), 'номер шортса — из имени файла, про замену сказано');
ok(s1.includes('⚠️ Шортс 2 «Бомба под &lt;машиной&gt;» не собрался: его сюжет не прочитан\n') && !run({}, [], {}, { shorts: sh }).includes('не собрался'), 'шортс не собрался — какой и почему');
if (bad) { console.log('ОШИБОК: ' + bad); process.exit(1); }
console.log('Всё сходится');
