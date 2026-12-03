// Сообщение с превью и кнопками: всё, что надо проверить перед «Опубликовать»
const e = $('Эпизод').first().json;
const plan = $('Монтажный план').first().json;
const r = $('Рендер готов').last().json.result || {};
let qcRan = false, qcOk = false, qc = [];
try { const q = $('Итог проверки').last().json; qcRan = true; qcOk = !!q.qc_ok; qc = q.bad || []; } catch (x) { qcRan = false; }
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
else if (fc && !(fc.stop || []).length) msg += '✅ Файл в порядке' + (fc.info && fc.info.lufs != null ? ' (громкость ' + fc.info.lufs + ' LUFS)' : '') + '\n';
if (chk.mismatch) msg += 'ℹ️ Запись не совпала со сценарием ' + esc(e.script_id) + ' (' + chk.coverage + '%) — смонтировано как ролик без сценария.\n';
else if (e.has_script) msg += '📝 По сценарию ' + esc(e.script_id) + ' (совпало ' + chk.coverage + '% предложений).\n';
if (st.inserts_missed.length) msg += '⚠️ Не встали: ' + st.inserts_missed.map(x => x.marker + ' (' + esc(x.why) + ')').join('; ') + '\n';
if ((st.low_conf || []).length) msg += '🎯 Проверь место вставок: ' + st.low_conf.map(x => x.marker + ' на ' + mm(x.at_ms)).join(', ') + '\n';
if ((st.opinion || []).length) msg += '💬 Мнение своими словами: ' + st.opinion.length + ' бл., ' + mm(st.opinion.reduce((s, x) => s + (x.to_ms - x.from_ms), 0)) + ' — там ты в кадре, без вставок' + (st.opinion_missed ? '; у ' + st.opinion_missed + ' бл. границы не нашлись' : '') + '\n';
else if (st.opinion_missed) msg += '💬 Мнение своими словами: границы в записи не нашлись — вставки стоят как без него\n';
if (!qcRan) msg += '⚠️ Кадры для автопроверки не получены — посмотри вставки сам.\n';
else if (!qcOk) msg += '⚠️ Автопроверка кадров не сработала — посмотри вставки внимательно.\n';
else if (qc.length) msg += '🧐 Убрал после проверки: ' + qc.map(x => x.marker + ' (' + esc(x.why) + ')').join('; ') + '\n';
else msg += '✅ Автопроверка кадров: замечаний нет.\n';
msg += '\n▶️ <a href="' + esc(r.final_url) + '">Смотреть выпуск</a>';
(r.shorts || []).forEach((s, i) => { msg += '\n📱 <a href="' + esc(s.url) + '">Шортс ' + (i + 1) + '</a>'; });
if (r.srt_url) msg += '\n💬 <a href="' + esc(r.srt_url) + '">Субтитры (SRT)</a>';
msg += '\n\n<b>Заголовок:</b> ' + esc(script.yt_title || script.title || '');
if (script.yt_description) msg += '\n<b>Описание:</b> ' + esc(String(script.yt_description).slice(0, 400));
if ((script.source_list || []).length) msg += '\n<b>Источников в описании:</b> ' + script.source_list.length;
if (plan.chapters_text) msg += '\n<b>Главы:</b>\n' + esc(plan.chapters_text);
return [{ json: { text: msg.slice(0, 4000), episode_id: e.episode_id } }];
