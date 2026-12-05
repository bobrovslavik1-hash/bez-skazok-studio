// 05.12: мнение голосом (переключатель «Мнение голосом», fx_voice_opinion). Голосовое → Whisper → к какой теме:
// ответ на сообщение бота о теме — эта тема (замена); иначе первая по порядку тема с блоком мнения, где мнения ещё нет.
// Пишет в k_episodes.meta.voice_op[номер сюжета] = { text, raw, at, secs, voice_msg, msg }; суфлёр показывает text на месте тезисов.
const cmd = $('Разбор команды').first().json;
const row = $('Голос: сценарий').first().json || {};
let raw = '', werr = '';
try { const w = $('Голос: Whisper').first().json || {}; raw = String(w.text || ''); werr = w.error ? String(w.error.message || w.error) : ''; } catch (e) { raw = ''; }
const esc = s => String(s || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const out = (ok, text, extra = {}) => [{ json: Object.assign({ ok: ok ? '1' : '0', text, episode_id: row.id || '', si: '', entry: '{}' }, extra) }];
if (!row.id) return out(false, '🎙 Голосовое не к чему привязать: нет сценария новостей, который ждёт запись (или «Мнение голосом» выключено: Студия → Направления).');
const parse = (v, d) => { if (typeof v === 'string') { try { return JSON.parse(v); } catch (e) { return d; } } return v || d; };
const segs = parse(row.segs, []);
const vop = parse(row.voice_op, {});
const has = i => !!(vop[String(i)] && vop[String(i)].text);
const opIdx = (Array.isArray(segs) ? segs : []).map((s, i) => ({ s, i }))
  .filter(x => x.s && Array.isArray(x.s.opinion) && x.s.opinion.some(t => String(t || '').trim())).map(x => x.i);
if (!opIdx.length) return out(false, '🎙 В сценарии ' + esc(row.id) + ' нет блоков мнения — голосовое некуда поставить.');
// чистка кодом, без переписывания: «э», «эм», «мм», «ну,» и «короче,» в начале фразы или между запятыми
const clean = (s) => {
  let t = ' ' + String(s || '').replace(/\s+/g, ' ').trim() + ' ';
  t = t.replace(/(^|[\s,.!?…])(?:э+м*|м{2,})(?=[\s,.!?…])/gi, '$1');
  for (let k = 0; k < 3; k++) t = t.replace(/(^\s*|[.!?…]\s+)(?:ну|короче)\s*,?\s+/gi, '$1');   // «Ну, короче, …» — по очереди
  t = t.replace(/,\s*(?:ну|короче)\s*,/gi, ',');
  t = t.replace(/\s+([,.!?…])/g, '$1').replace(/,{2,}/g, ',').replace(/([.!?…])\s*,/g, '$1').replace(/^\s*[,.]\s*/, '').replace(/\s{2,}/g, ' ').trim();
  t = t.replace(/(^|[.!?…]\s+)([а-яёa-z])/g, (m, a, b) => a + b.toUpperCase());
  return t;
};
const text = String(raw || '').replace(/\s+/g, ' ').trim();   // 05.12: без чистки «ну/э» — как сказал (просьба Алекса); clean() не используется
if (!text) return out(false, '🎙 Не смог расшифровать голосовое' + (werr ? ' (' + esc(werr.slice(0, 150)) + ')' : '') + '. Отправь ещё раз.');
let si = null, replaced = false;
if (cmd.reply_to) for (const [k, v] of Object.entries(vop)) if (v && v.msg != null && String(v.msg) === String(cmd.reply_to)) { si = Number(k); replaced = true; }
if (si === null) { const f = opIdx.find(i => !has(i)); si = f === undefined ? null : f; }
if (si === null) return out(false, '🎙 Мнения ко всем темам уже записаны (' + opIdx.length + '). Заменить — ответь голосовым на моё сообщение о нужной теме.');
const n = opIdx.indexOf(si) + 1;
const head = i => String((segs[i] || {}).heading || ('тема ' + (opIdx.indexOf(i) + 1)));
const entry = { text, raw: raw.slice(0, 6000), at: new Date().toISOString(), secs: cmd.secs || 0, voice_msg: cmd.msg_id, msg: (vop[String(si)] || {}).msg || null };
const rest = opIdx.filter(i => i !== si && !has(i));
const words = text.split(/\s+/).filter(Boolean).length;
let msg = '🎙 <b>Мнение ' + (replaced ? 'заменено' : 'записано') + '</b> · тема ' + n + ' из ' + opIdx.length + ' «' + esc(head(si)) + '» · ' + words + ' сл.\n\n'
  + esc(text.slice(0, 3200)) + '\n\n'
  + (rest.length ? 'Дальше: тема ' + (opIdx.indexOf(rest[0]) + 1) + ' «' + esc(head(rest[0])) + '». Без мнения осталось: ' + rest.length + '.' : '✅ Мнения ко всем темам записаны.')
  + '\nЗаменить это мнение — ответь голосовым на это сообщение. В суфлёре обнови страницу.';
return out(true, msg, { si: String(si), entry: JSON.stringify(entry) });
