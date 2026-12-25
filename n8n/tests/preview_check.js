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
// 25.12 (задача 86): число прозвучало не так, как в сценарии
const m1 = run({}, [], {}, { misread: [{ at_ms: 263150, said: '436', script: '346' }] });
ok(m1.includes('🔢 <b>Число не как в сценарии:</b> 4:23 — «436», в сценарии «346». Послушай это место.\n'), 'оговорка в числе — где, что сказал и что в сценарии');
ok(run({}, [], {}, { misread: [] }) === a, 'оговорок нет — строки нет');
if (bad) { console.log('ОШИБОК: ' + bad); process.exit(1); }
console.log('Всё сходится');
