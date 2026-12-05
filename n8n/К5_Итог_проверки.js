// Итог проверки: плохие вставки убираем и пересобираем (один раз).
// Сбой проверки ≠ «всё хорошо»: если ответ не разобрать — помечаем qc_ok = false, превью предупредит.
// 04.12: Claude иногда пишет два JSON подряд («…Уточнение… Итоговый ответ: {"bad":[]}») — берём ПОСЛЕДНИЙ целый JSON с полем bad.
// Раньше брали всё от первой «{» до последней «}» — такой текст не разбирался, и проверка молча не срабатывала.
const plan = $('Монтажный план').first().json;
const resp = $input.first().json || {};
const txt = ((resp.content || []).find(b => b.type === 'text') || {}).text || '';
function lastJsonWithBad(s) {
  let found = null;
  for (let i = s.indexOf('{'); i >= 0; i = s.indexOf('{', i + 1)) {
    let depth = 0, inStr = false, esc = false;
    for (let j = i; j < s.length; j++) {
      const ch = s[j];
      if (inStr) { if (esc) esc = false; else if (ch === '\\') esc = true; else if (ch === '"') inStr = false; continue; }
      if (ch === '"') inStr = true;
      else if (ch === '{') depth++;
      else if (ch === '}') { depth--; if (depth === 0) { try { const j2 = JSON.parse(s.slice(i, j + 1)); if (j2 && Array.isArray(j2.bad)) found = j2; } catch (e) { /* не JSON — дальше */ } break; } }
    }
  }
  return found;
}
let bad = []; let qc_ok = false;
const parsed = lastJsonWithBad(txt);
if (parsed) { bad = parsed.bad; qc_ok = true; }
// проверка иногда называет «Кадр N» вместо номера вставки — переводим в номер вставки по списку кадров
let frames = [];
try { frames = $('Кадры для проверки').last().json.frames || []; } catch (e) { frames = []; }
const toMarker = (m) => { const s = String(m == null ? '' : m); const k = s.match(/кадр\D*(\d+)/i); if (k && frames[Number(k[1]) - 1]) return String(frames[Number(k[1]) - 1].marker); const v = s.match(/вставк\D*(\d+)/i); return v ? v[1] : s.trim(); };
const badSet = new Set(bad.map(b => toMarker(b.marker)));
// 05.12: вставки уже проверены ДО записи (процесс «К4 · ✅ Проверка вставок до записи», переключатель fx_precheck) —
// ролик сам не пересобираем (было +24 мин): сомнительное остаётся в ролике, превью пишет «проверь».
let pre = false;
try {
  const ep0 = $('Загрузить эпизод').first().json;
  const dir = $('Направления').all().map(i => i.json).find(d => String(d.id) === String(ep0.direction_id)) || {};
  const pcs = $('Вставки эпизода').all().map(i => ((i.json || {}).spec || {}).precheck).filter(Boolean);
  pre = String(dir.fx_precheck || '').toUpperCase() === 'TRUE' && pcs.some(v => v === 'ok' || v === 'bad');
} catch (e) { pre = false; }
const edl = pre ? plan.edl : Object.assign({}, plan.edl, { inserts: plan.edl.inserts.filter(x => x.kind === 'chapter' || !badSet.has(String(x.marker))) });
const qc_error = qc_ok ? '' : String((resp.error && (resp.error.message || resp.error)) || 'ответ проверки не разобрать').slice(0, 200);
const removed = plan.edl.inserts.length - edl.inserts.length;   // пересобираем, только если что-то действительно убрали
const badOut = bad.map(b => Object.assign({}, b, { marker: toMarker(b.marker) }));
const fix = qc_ok && removed > 0;
// 04.12: о второй сборке — сообщение ДО неё (раньше Алекс не знал, почему монтаж идёт так долго)
const escH = s => String(s || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const note = fix ? ('🔁 <b>Пересобираю выпуск</b> · ' + escH(plan.episode_id) + '\nПроверка кадров убрала ' + removed + ' вставк' + (removed === 1 ? 'у' : (removed < 5 ? 'и' : 'ок')) + ':\n'
  + badOut.slice(0, 8).map(b => '• №' + escH(b.marker) + ' — ' + escH(String(b.why || '').slice(0, 160))).join('\n')
  + (badOut.length > 8 ? '\n…ещё ' + (badOut.length - 8) : '')
  + '\nСобираю заново только изменённые куски ролика. Превью придёт следом.') : '';
return [{ json: { episode_id: plan.episode_id, bad: badOut, fix, edl, qc_ok, qc_error, note, pre } }];
