// КН1 · «Разбор коротких» — ответ Claude → сценарий коротких новостей для суфлёра и монтажа (18.12, задача 68, шаг 6).
// Проверяем: JSON, 3–6 сюжетов, метки только из длинных (чужие — убираем), шаблоны кадра (по умолчанию — по виду вставки),
// «вставка + голос» не чаще раза на сюжет, объём текста к цели. Ошибка — ok:false и причина (процесс шлёт её в бот).
// Сценарий — в k_episodes: direction_id вертикального направления, mode 'sources' (это сценарий), status 'script_ready',
// script.v — данные для монтажа коротких (КН3): откуда (from), шаблоны меток, сюжеты, цель по словам.
const P = $('Промпт коротких').first().json;
const LONG = $('Сценарий длинных за сегодня').first().json;
const Ls = typeof LONG.script === 'string' ? JSON.parse(LONG.script) : (LONG.script || {});
const res = $input.first().json || {};
const LAYS = ['split', 'window', 'voice', 'card'];
const STUDIO = 'https://studio.194.146.12.84.sslip.io';
const esc = s => String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const fail = (why) => [{ json: { ok: false, error: why, text: '⚠️ Короткие новости: сценарий не получился — ' + esc(why) + '\nДлинные — как обычно. Ещё одна попытка — через 10 минут (всего их 2).' } }];

const txt = ((res.content || []).find(b => b && b.type === 'text') || {}).text || '';
if (!txt) return fail('Claude не ответил' + (res.error ? ': ' + String(res.error.message || res.error).slice(0, 200) : ''));
if (res.stop_reason === 'max_tokens') return fail('ответ оборвался (max_tokens)');
let J;
try {
  const m = txt.replace(/^```(?:json)?\s*/m, '').replace(/```\s*$/m, '');
  J = JSON.parse(m.slice(m.indexOf('{'), m.lastIndexOf('}') + 1));
} catch (e) { return fail('ответ не JSON: ' + String(e.message).slice(0, 120)); }
const stories = Array.isArray(J.stories) ? J.stories.filter(s => s && String(s.text || '').trim()) : [];
if (stories.length < 3) return fail('сюжетов ' + stories.length + ' — нужно 4–5');

const known = new Map((P.markers || []).map(m => [String(m.marker), m]));
const warn = [];
const used = [];
const layouts = {};
const clean = (text, lay, where) => String(text || '').replace(/\[(\d+)\]/g, (all, n) => {
  if (!known.has(n)) { warn.push(where + ': метки [' + n + '] нет у длинных — убрал'); return ''; }
  used.push(n);
  const want = String((lay || {})[n] || '').toLowerCase();
  layouts[n] = LAYS.includes(want) ? want : known.get(n).def;
  return '[' + n + ']';
}).replace(/\s{2,}/g, ' ').replace(/\s+([.,!?])/g, '$1').trim();
const words = s => String(s || '').replace(/\[\d+\]/g, ' ').split(/\s+/).filter(w => /[\p{L}\p{N}]/u.test(w)).length;

const hook = clean(J.hook, J.layouts_hook || {}, 'крючок');
const segs = [{ heading: 'Крючок', text: hook, opinion: [], rubric: 'hook' }];
const vstories = [];
stories.slice(0, 6).forEach((s, i) => {
  const text = clean(s.text, s.layouts || {}, 'сюжет ' + (i + 1));
  const mk = (text.match(/\[(\d+)\]/g) || []).map(x => x.slice(1, -1));
  // «вставка + голос» и карточка — не чаще раза на сюжет: лицо ведущего ≥ половины ролика
  for (const lay of ['voice', 'card']) {
    const ms = mk.filter(n => layouts[n] === lay);
    ms.slice(1).forEach(n => { layouts[n] = known.get(n).def === lay ? 'split' : known.get(n).def; warn.push('сюжет ' + (i + 1) + ': второй «' + lay + '» → ' + layouts[n]); });
  }
  if (!mk.length) warn.push('сюжет ' + (i + 1) + ': без вставок — весь на ведущем');
  const op = (Array.isArray(s.opinion) ? s.opinion : [s.opinion]).map(x => String(x || '').trim()).filter(Boolean).slice(0, 3);
  if (!op.length) warn.push('сюжет ' + (i + 1) + ': нет тезисов мнения');
  segs.push({ heading: String(s.heading || ('Сюжет ' + (i + 1))).slice(0, 60), text, opinion: op, rubric: '' });
  vstories.push({ n: i + 1, from: Number(s.from) || null, heading: String(s.heading || '').slice(0, 60), markers: mk });
});
segs.push({ heading: 'Концовка', text: clean(J.outro, {}, 'концовка'), opinion: [], rubric: 'outro' });
if (!segs[0].text) warn.push('нет крючка');
if (!segs[segs.length - 1].text) warn.push('нет концовки');
const W = segs.reduce((a, s) => a + words(s.text), 0);
const T = Number(P.target_words) || 280;
if (W < T * 0.88 || W > T * 1.12) warn.push('слов ' + W + ' при цели ' + T + ' — длина может уйти от 2:50');
const nOp = segs.reduce((a, s) => a + s.opinion.length, 0);
const estS = Math.round(W * 60 / (Number(P.wpm) || 150) + vstories.length * 10);

const tags = (Array.isArray(J.hashtags) ? J.hashtags : []).map(t => '#' + String(t).replace(/^#/, '').replace(/\s+/g, '')).filter(t => t.length > 1).slice(0, 5);
if (!tags.some(t => t.toLowerCase() === '#безсказок')) tags.unshift('#БезСказок');
const usedSet = new Set(used);
const script = {
  title: String(J.title || J.yt_title || 'Короткие новости').slice(0, 120),
  yt_title: String(J.yt_title || J.title || '').slice(0, 100),
  yt_description: String(J.description || '').trim() + (tags.length ? '\n\n' + tags.join(' ') : ''),
  tags: tags.map(t => t.slice(1)),
  format: 'vertical',
  segments: segs,
  chapters: [],
  shorts: [],
  inserts: (Ls.inserts || []).filter(i => i && usedSet.has(String(i.marker))).map(i => Object.assign({}, i, { v_layout: layouts[String(i.marker)] })),
  claims: Ls.claims || [],
  sources: Ls.sources || {},
  v: { from: P.long_id, seconds: P.seconds, wpm: P.wpm, words: W, target_words: T, est_seconds: estS, theses: nOp,
       layouts, stories: vstories, warnings: warn.slice(0, 20),
       // строки обложки-заставки (19.12): до 2 строк по 22 знака; нет — монтаж возьмёт заголовок первого сюжета
       cover: (Array.isArray(J.cover) ? J.cover : []).map(x => String(x || '').replace(/\s+/g, ' ').trim()).filter(Boolean).slice(0, 2).map(x => x.slice(0, 28)) },
};
// время по Софии ГГГГММДДЧЧММСС (sv-SE даёт нули впереди; Intl с одной «minute» нуль не ставит: 12:07 → «127», 19.12)
const st = new Date().toLocaleString('sv-SE', { timeZone: 'Europe/Sofia' }).replace(/\D/g, '');
const stamp = st.slice(0, 8) + '-' + st.slice(8, 12);
const id = 'short-' + stamp + '-' + Math.random().toString(36).slice(2, 5);
const b64 = Buffer.from(JSON.stringify(script), 'utf8').toString('base64');
const mmss = s => Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
const text = '📱 <b>Короткие новости: сценарий готов</b>\n' + esc(script.yt_title || script.title) + '\n'
  + 'Сюжетов: ' + vstories.length + ' · слов: ' + W + ' (цель ' + T + ') · тезисов мнения: ' + nOp + ' · ≈ ' + mmss(estS) + '\n'
  + vstories.map(s => s.n + '. ' + esc(s.heading)).join('\n') + '\n'
  + '🎙 Суфлёр: ' + STUDIO + '/#/prompter/view?s=' + encodeURIComponent(id) + '\n'
  + 'Запись — вертикально, 4K 30 к/с → папка «📱 Короткие новости — записи».'
  + (warn.length ? '\n⚠️ ' + warn.slice(0, 5).map(esc).join('\n⚠️ ') : '');
return [{ json: { ok: true, episode_id: id, direction_id: P.direction_id, long_id: P.long_id, script_b64: b64, words: W, warnings: warn, text } }];
