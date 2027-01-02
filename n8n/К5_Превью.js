// Сообщение с превью и кнопками: всё, что надо проверить перед «Опубликовать»
const e = $('Эпизод').first().json;
const plan = $('Монтажный план').first().json;
const r = $('Рендер готов').last().json.result || {};
let qcRan = false, qcOk = false, qc = [];
try { const q = $('Итог проверки').last().json; qcRan = true; qcOk = !!q.qc_ok; qc = q.bad || []; } catch (x) { qcRan = false; }
// первая проверка: что убрала и была ли из-за неё вторая сборка (для журнала вставок)
let qc0 = null; try { qc0 = $('Итог проверки').first().json; } catch (x) { qc0 = null; }
let chk = {}; try { chk = $('Сверка со сценарием').first().json || {}; } catch (x) { chk = {}; }
const ep = $('Загрузить эпизод').first().json;
const script = typeof ep.script === 'string' ? JSON.parse(ep.script || '{}') : (ep.script || {});
const mm = ms => Math.floor(ms / 60000) + ':' + String(Math.floor(ms % 60000 / 1000)).padStart(2, '0');
const st = plan.stats;
const esc = s => String(s || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const fc = r.file_check;   // проверка готового файла (переключатель «Проверка файла»): stop — серьёзное, warn — «проверь»
let msg = (fc && (fc.stop || []).length ? '⛔ <b>Файл с ошибкой — не публикуй, пока не посмотришь:</b> ' + esc(fc.stop.join('; ')) + '\n'
  + 'По расписанию этот выпуск не уйдёт. В порядке — «Опубликовать»; нет — «Пересобрать».\n\n' : '')
  + '🎬 <b>Готово превью</b> · ' + esc(e.episode_id) + '\n'
  + '⏱ ' + mm(st.total_ms) + ' (вырезано ' + mm(st.cut_ms) + ': паузы и дубли) · вставок: ' + st.inserts_placed + '\n';
if (fc && fc.error) msg += '⚠️ Проверка файла не сработала — посмотри ролик сам.\n';
else if (fc && (fc.warn || []).length) msg += '🔎 Проверь файл: ' + esc(fc.warn.join('; ')) + '\n';
else if (fc && !(fc.stop || []).length) msg += '✅ Файл в порядке' + (fc.info && fc.info.lufs != null ? ' (громкость ' + fc.info.lufs + ' LUFS)' : '') + (((fc.look || {}).lips || {}).ok >= 3 ? ', губы с голосом сошлись' : '') + '\n';
if (chk.mismatch) msg += 'ℹ️ Запись не совпала со сценарием ' + esc(e.script_id) + ' (' + chk.coverage + '%) — смонтировано как ролик без сценария.\n';
else if (e.has_script) msg += '📝 По сценарию ' + esc(e.script_id) + ' (совпало ' + chk.coverage + '% предложений).\n';
// 04.12: понятный список «не встали N из M»: номер (№), вид вставки, о чём она и почему. Раньше «Не встали: 28 (…); 44 (…)» читалось как «28 штук».
const KIND = { source_media: 'фото/видео источника', screenshot: 'скрин', card: 'карточка', quote: 'цитата', post: 'пост', number: 'цифра', map: 'карта', diagram: 'схема', stock: 'сток', wikimedia: 'архивное фото', ai_image: 'картинка', lower: 'плашка', callout: 'надпись', chapter: 'заставка главы' };
const sIns = {}; (script.inserts || []).forEach(x => { sIns[String(x.marker)] = x; });
const segOf = {}; (script.segments || []).forEach((sg, i) => { for (const m of String(sg.text || '').matchAll(/\[(\d+)\]/g)) segOf[m[1]] = i; });
const what = (m) => { const x = sIns[String(m)] || {}; const t = String(x.label || x.quote || x.number || x.place || x.person || x.query || x.anchor || '').replace(/\s+/g, ' ').trim(); return (KIND[x.kind] || x.kind || 'вставка') + (t ? ' «' + (t.length > 40 ? t.slice(0, 40) + '…' : t) + '»' : ''); };
// 23.12 (задача 76): живое видео по сюжетам — сколько встало и на сколько секунд; фото, которые закрыло видео, — не потеря, в «Не встали» не идут
// 25.12 (задача 86, fx_skip_story): сюжет, которого нет в записи, — одной строкой, а не списком «не встали». В описании остался — скажем
const unread = (st.skipped || []).map(x => String(x.title || ''));
if (unread.length) {
  const ds = String(script.yt_description || '').toLowerCase();
  const inDesc = unread.filter(t => (t.toLowerCase().match(/[\p{L}\d]{4,}/gu) || []).filter(w => ds.includes(w.slice(0, Math.max(4, w.length - 2)))).length >= 2);
  msg += '⏭ <b>Не прочитан' + (unread.length === 1 ? ' сюжет' : 'ы сюжеты') + ':</b> ' + unread.map(t => '«' + esc(t.slice(0, 60)) + '»').join(', ') + ' — без ' + (unread.length === 1 ? 'его' : 'их') + ' вставок, номера сюжетов идут подряд.'
    + (inDesc.length ? ' В описании ' + (inDesc.length === 1 ? 'он упомянут' : 'они упомянуты') + ' — поправь перед публикацией.' : '') + '\n';
}
// 25.12 (задача 86): число прозвучало не так, как в сценарии («насчитало 436 нарушений», в сценарии 346) — на экране то, что сказано, а здесь и в нарезке — место
const mr = r.misread || [];
if (mr.length) msg += '🔢 <b>Число не как в сценарии:</b> ' + mr.map(x => mm(x.at_ms) + ' — «' + esc(x.said) + '», в сценарии «' + esc(x.script) + '»').join('; ') + '. Послушай ' + (mr.length === 1 ? 'это место' : 'эти места') + '.\n';
const missedAll = (st.inserts_missed || []).filter(x => x.why !== 'под живым видео'), missed = missedAll.filter(x => x.why !== 'сюжет не прочитан');
const lv = ((plan.edl || {}).inserts || []).filter(x => x.live);
if (lv.length) msg += '🎬 Живое видео: ' + lv.length + ' ' + (lv.length % 10 === 1 && lv.length % 100 !== 11 ? 'кусок' : (lv.length % 10 >= 2 && lv.length % 10 <= 4 && (lv.length % 100 < 12 || lv.length % 100 > 14) ? 'куска' : 'кусков')) + ', всего ' + mm(lv.reduce((s, x) => s + x.dur_ms, 0)) + '\n';
const missBySeg = {}; missed.forEach(x => { const g = segOf[String(x.marker)]; if (g !== undefined) missBySeg[g] = (missBySeg[g] || 0) + 1; });
const whyOf = (x) => { const g = segOf[String(x.marker)]; if (/не найдена/.test(x.why || '') && g !== undefined && missBySeg[g] >= 2) return 'кусок сюжета «' + String((script.segments[g] || {}).heading || '').slice(0, 40) + '», похоже, не прочитан'; if (/не найдена/.test(x.why || '')) return 'фразу сказал по-другому или пропустил'; return x.why || ''; };
if (missed.length) msg += '⚠️ <b>Не встали ' + missed.length + ' из ' + (st.inserts_placed + missed.length) + ':</b>\n' + missed.slice(0, 8).map(x => '• №' + esc(x.marker) + ' ' + esc(what(x.marker)) + ' — ' + esc(whyOf(x))).join('\n') + (missed.length > 8 ? '\n…ещё ' + (missed.length - 8) : '') + '\n';
if ((st.low_conf || []).length) msg += '🎯 Проверь место вставок: ' + st.low_conf.map(x => x.marker + ' на ' + mm(x.at_ms)).join(', ') + '\n';
// 14.12 (задача 46): где монтаж сам вырезал запинки (тишина и второй заход внутри растянутого слова, повтор) и сколько вырезано
// по твоим таймкодам — глянуть только эти стыки, а не весь ролик
// 22.12 (задача 71, Л2) «слух» (fx_ear, worker/ear.py): сервер сам прослушал склейки и сверил со сценарием — стыки «глянь» уже проверены,
// сомнительные остались в нарезке. Не сработал — прежняя строка про запинки и пометка почему
const er = st.ear && st.ear.joints != null ? st.ear : null;
if (er) {
  const erAt = (k) => (er.log || []).filter(x => x.kind === k).slice(0, 8).map(x => mm(x.at_ms)).join(', ');
  msg += '👂 Склейки на слух: чистых ' + er.clean + ' из ' + er.joints + (er.cut ? '; вырезал оговорок: ' + er.cut + ' — ' + erAt('вырезал') : '')
    + (er.restored ? '; вернул слова: ' + er.restored + ' — ' + erAt('вернул') : '') + '\n';
} else if (st.ear && st.ear.off) msg += 'ℹ️ Слух не сработал (' + esc(st.ear.off) + ') — места для проверки по тексту, как раньше.\n';
if (!er && (st.hidden_cuts || []).length) msg += '✂️ Вырезал запинки — глянь стыки: ' + st.hidden_cuts.slice(0, 12).map(x => mm(x.at_ms) + (x.kind === 'второй заход' ? ' (второй заход)' : (x.kind === 'повтор слова' ? ' (повтор)' : ''))).join(', ') + (st.hidden_cuts.length > 12 ? ' …ещё ' + (st.hidden_cuts.length - 12) : '') + '\n';
if (st.manual_cuts) msg += '✂️ По твоим таймкодам вырезано кусков: ' + st.manual_cuts + '\n';
// 15.12 (задача 50): точные слова — второй распознаватель GigaAM на сервере монтажа рядом с AssemblyAI
const la = st.local_asr;
if (la && la.status === 'alone') msg += '📝 AssemblyAI не ответил — слова распознал сам, глянь субтитры (и баланс AssemblyAI).\n';
if (la && la.status === 'ok') msg += '🎯 Точные слова (GigaAM): ' + (la.inserted ? 'нашёл скрытых слов: ' + la.inserted + ' (второй заход, обрыв, повтор) — ' + (la.inserted_at || []).slice(0, 8).map(x => mm(x.at_ms)).join(', ') : 'скрытых заходов нет') + (la.retimed ? '; время уточнено у ' + la.retimed + ' сл.' : '') + (la.waited_s > 20 ? ' · ждал ' + Math.round(la.waited_s) + ' с' : '') + '\n';
else if (la && la.status && la.status !== 'off') msg += 'ℹ️ Точные слова не сработали (' + esc(la.status === 'suspect' ? 'не сошлись: ' + (la.suspect || '') : la.status) + ') — монтаж по словам AssemblyAI, как раньше.\n';
if ((st.opinion || []).length) msg += '💬 Мнение своими словами: ' + st.opinion.length + ' бл., ' + mm(st.opinion.reduce((s, x) => s + (x.to_ms - x.from_ms), 0)) + ' — там ты в кадре, без вставок' + (st.opinion_missed ? '; у ' + st.opinion_missed + ' бл. границы не нашлись' : '') + '\n';
else if (st.opinion_missed) msg += '💬 Мнение своими словами: границы в записи не нашлись — вставки стоят как без него\n';
if (!qcRan) msg += '⚠️ Кадры для автопроверки не получены — посмотри вставки сам.\n';
else if (!qcOk) msg += '⚠️ Автопроверка кадров не сработала — посмотри вставки внимательно.\n';
else if (qc.length) msg += (qc0 && qc0.pre ? '🧐 Проверь — эти вставки остались в ролике (до записи были в порядке, после сборки есть сомнение): ' : '🧐 Убрал после проверки: ') + qc.map(x => x.marker + ' (' + esc(x.why) + ')').join('; ') + '\n';
else msg += '✅ Автопроверка кадров: замечаний нет.\n';
// 05.12: что убрала проверка ДО записи (у вставки status 'bad') — эти места без вставки
let preBad = [];
try { preBad = $('Вставки эпизода').all().map(i => i.json || {}).filter(v => v.status === 'bad' && (v.spec || {}).precheck === 'bad'); } catch (x) { preBad = []; }
if (preBad.length) msg += '🧹 Убрано проверкой до записи: ' + preBad.map(v => '№' + v.marker + ' (' + esc(String((v.spec || {}).precheck_why || '').slice(0, 80)) + ')').join('; ') + '\n';
const preBadSet = new Set(preBad.map(v => String(v.marker)));
// 05.12: экран сомнительных вставок (переключатель fx_doubts) — ссылка в Студию, где только места «посмотри глазами»:
// место под вопросом (conf < 0.8) и сомнение проверки кадров, оставшееся в ролике. Сбой — строки просто нет.
const qcPre = new Set(qc0 && qc0.pre ? qc.map(x => String(x.marker)) : []);
try {
  const dd = $('Направления').all().map(i => i.json).find(d => String(d.id) === String(ep.direction_id)) || {};
  const dbtSet = new Set(((plan.edl || {}).inserts || []).filter(x => x && !['chapter', 'stinger'].includes(x.kind) && ((x.conf != null && x.conf < 0.8) || qcPre.has(String(x.marker)))).map(x => String(x.marker)));
  if (String(dd.fx_doubts || '').toUpperCase() === 'TRUE' && dbtSet.size) msg += '🔎 <b>Посмотри глазами только ' + dbtSet.size + ' ' + (dbtSet.size % 10 === 1 && dbtSet.size % 100 !== 11 ? 'вставку' : [2, 3, 4].includes(dbtSet.size % 10) && ![12, 13, 14].includes(dbtSet.size % 100) ? 'вставки' : 'вставок') + '</b> (№ ' + esc([...dbtSet].join(', ')) + ') — <a href="https://studio.194.146.12.84.sslip.io/#/episodes?ep=' + encodeURIComponent(e.episode_id) + '&check=1">экран сомнительных</a>\n';
} catch (x) { /* без строки */ }
// 14.12 (задача 47): нарезка мест для проверки (сервер монтажа review.mp4): только стыки вырезов, вставки под вопросом и мат —
// 1–3 минуты вместо всего выпуска. Нет нарезки (выключена, мест нет, не собралась) — строки нет.
if (r.review && r.review.url) msg += '\n🎞 <b><a href="' + esc(r.review.url) + '">Нарезка мест для проверки</a></b> — ' + r.review.n + ' ' + (r.review.n % 10 === 1 && r.review.n % 100 !== 11 ? 'место' : [2, 3, 4].includes(r.review.n % 10) && ![12, 13, 14].includes(r.review.n % 100) ? 'места' : 'мест') + ', ' + mm(r.review.duration_ms || 0) + ' вместо всего выпуска';
msg += '\n▶️ <a href="' + esc(r.final_url) + '">Смотреть выпуск</a>';
// 02.01.27: номер — из имени файла (пропал второй — третий остаётся третьим); собран из фактов вместо мнения или не собрался — так и сказано
(r.shorts || []).forEach((s, i) => { const n = Number((/(\d+)$/.exec(String(s.name || '')) || [])[1]) || i + 1;
  msg += '\n📱 <a href="' + esc(s.url) + '">Шортс ' + n + '</a>' + ((st.shorts_facts || []).includes(n) ? ' — из фактов: мнения к этому сюжету в записи нет' : ''); });
(st.shorts_missed || []).forEach(x => { msg += '\n⚠️ Шортс ' + x.n + ' «' + esc(x.title) + '» не собрался: ' + esc(x.why); });
if (r.srt_url) msg += '\n💬 <a href="' + esc(r.srt_url) + '">Субтитры (SRT)</a>';
msg += '\n\n<b>Заголовок:</b> ' + esc(script.yt_title || script.title || '');
if (script.yt_description) msg += '\n<b>Описание:</b> ' + esc(String(script.yt_description).slice(0, 400));
if ((script.source_list || []).length) msg += '\n<b>Источников в описании:</b> ' + script.source_list.length;
if (plan.chapters_text) msg += '\n<b>Главы:</b>\n' + esc(plan.chapters_text);
// 04.12: журнал вставок выпуска (лёгкий JSON в meta.insert_log): где встала каждая вставка, какие не встали и почему,
// что убрала проверка кадров, была ли вторая сборка. Из таких журналов — статистика «монтаж с первого раза» и частые причины.
const removedSet = new Set(((qc0 && qc0.fix) ? (qc0.bad || []) : []).map(b => String(b.marker)));
const placed = {}; ((plan.edl || {}).inserts || []).forEach(x => { placed[String(x.marker)] = x; });
const lowSet = new Set((st.low_conf || []).map(x => String(x.marker)));
const missWhy = {}; missedAll.forEach(x => { missWhy[String(x.marker)] = whyOf(x); });
const items = (script.inserts || []).filter(x => x && x.marker != null).map(x => {
  const m = String(x.marker), p = placed[m];
  const row = { m, k: x.kind || '' };
  if (removedSet.has(m)) { row.st = 'убрана проверкой'; row.why = String(((qc0.bad || []).find(b => String(b.marker) === m) || {}).why || '').slice(0, 200); }
  else if (preBadSet.has(m)) { row.st = 'убрана до записи'; }
  else if (p) { row.st = lowSet.has(m) ? 'проверь место' : 'встала'; row.at = mm(p.at_ms); if (p.conf != null && p.conf < 1) row.conf = p.conf; }
  else if (missWhy[m] !== undefined) { row.st = 'не встала'; row.why = missWhy[m]; }
  else if (x.kind === 'chapter') { row.st = 'не поставлена'; }   // первая глава совпадает с началом — её закрывает интро
  else { row.st = 'нет файла'; }
  if (p && qcPre.has(m)) row.qc = String(((qc || []).find(b => String(b.marker) === m) || {}).why || 'есть сомнение').slice(0, 200);   // сомнение проверки кадров, вставка осталась в ролике → экран сомнительных в Студии
  return row;
});
const cnt = (v) => items.filter(r => r.st === v).length;
const insert_log = { v: 1, at: new Date().toISOString(), total: items.length, placed: cnt('встала') + cnt('проверь место'), missed: cnt('не встала'), no_file: cnt('нет файла'),
  removed_by_check: cnt('убрана проверкой'), removed_before_rec: cnt('убрана до записи'), prechecked: !!(qc0 && qc0.pre), low_conf: cnt('проверь место'), rebuilt: !!(qc0 && qc0.fix), qc_ok: qcOk, items };
// 25.12 (задача 86): Telegram берёт до 4096 видимых знаков (без тегов и адресов ссылок). Обрыв посередине тега — и сообщение с кнопками не приходит совсем.
// Слишком длинное укорачиваем целыми строками с конца (главы, описание, списки); ссылки, заголовок и «файл с ошибкой» остаются
const seen = (t) => t.replace(/<[^>]+>/g, '').replace(/&(amp|lt|gt|quot);/g, '.').length;
const fit = (t, max) => {
  const L = t.split('\n'), must = (x) => /Готово превью|Файл с ошибкой|По расписанию этот выпуск|Не прочитан|Число не как|Смотреть выпуск|Нарезка мест|Шортс \d|Заголовок:/.test(x);
  for (let i = L.length - 1; i > 0 && seen(L.join('\n')) > max; i--) if (!must(L[i])) L.splice(i, 1);
  return L.join('\n');
};
return [{ json: { text: fit(msg, 4000), episode_id: e.episode_id, insert_log } }];
