// КН1 · «Разбор коротких» — ответ Claude → сценарий коротких новостей для суфлёра и монтажа (18.12, задача 68, шаг 6).
// Проверяем: JSON, 3–6 сюжетов, метки только из длинных (чужие — убираем), шаблоны кадра (по умолчанию — по виду вставки),
// «вставка + голос» не чаще раза на сюжет, объём текста к цели. Ошибка — ok:false и причина (процесс шлёт её в бот).
// Сценарий — в k_episodes: direction_id вертикального направления, mode 'sources' (это сценарий), status 'script_ready',
// script.v — данные для монтажа коротких (КН3): откуда (from), шаблоны меток, сюжеты, цель по словам.
// script.pub (22.12, задача 69) — готовые тексты под площадки: YouTube, Facebook, Telegram, закреплённый комментарий, вопрос зрителю.
const P = $('Промпт коротких').first().json;
const LONG = $('Сценарий длинных за сегодня').first().json;
const Ls = typeof LONG.script === 'string' ? JSON.parse(LONG.script) : (LONG.script || {});
const res = $input.first().json || {};
const LAYS = ['split', 'window', 'voice', 'card'];
const STUDIO = 'https://studio.194.146.12.84.sslip.io';
const esc = s => String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const fail = (why) => [{ json: { ok: false, error: why, text: '⚠️ Короткие новости: сценарий не получился — ' + esc(why) + '\nДлинные — как обычно. Попыток на один сценарий — 2, между ними 10 минут. Не вышло дважды — напиши Claude: «Короткие новости, восстановление».' } }];

const txt = ((res.content || []).find(b => b && b.type === 'text') || {}).text || '';
if (!txt) return fail('Claude не ответил' + (res.error ? ': ' + String(res.error.message || res.error).slice(0, 200) : ''));
if (res.stop_reason === 'max_tokens') return fail('ответ оборвался (max_tokens)');
let J;
try {
  const m = txt.replace(/^```(?:json)?\s*/m, '').replace(/```\s*$/m, '');
  J = JSON.parse(m.slice(m.indexOf('{'), m.lastIndexOf('}') + 1));
} catch (e) { return fail('ответ не JSON: ' + String(e.message).slice(0, 120)); }
const stories = Array.isArray(J.stories) ? J.stories.filter(s => s && String(s.text || '').trim()) : [];
if (stories.length < 3) return fail('сюжетов ' + stories.length + ' — нужно 4–5' + (J.error ? '. Claude ответил: ' + String(J.error).slice(0, 200) : ''));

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

// ---------- тексты под площадки (22.12, задача 69) ----------
// Одним вызовом со сценарием: заголовок, описание YouTube, Facebook, Telegram, закреплённый комментарий. Их видно в боте (нажал — скопировал)
// и в Студии («📋 Тексты»), их же публикует КН4. Правила: ссылки в описании Shorts не нажимаются (справка YouTube) — в текстах их нет;
// Facebook — без ссылок и капса, до 5 хэштегов (Meta); время сюжетов («0:38 …») подставит Студия, когда ролик смонтирован.
const cut = (x, n) => { const t = String(x || '').replace(/\s+/g, ' ').trim(); if (t.length <= n) return t;
  const h = t.slice(0, n - 1), k = h.lastIndexOf(' '); return (k > n * 0.6 ? h.slice(0, k) : h).replace(/[\s,;:–—-]+$/, '') + '…'; };
const plain = x => String(x || '').replace(/https?:\/\/\S+/gi, '').replace(/#[^\s#]+/g, '').replace(/\[\d+\]/g, '').replace(/[ \t]{2,}/g, ' ').trim();
const slug = t => { const w = String(t || '').replace(/#/g, '').replace(/[^\p{L}\p{N}\s_-]/gu, ' ').trim().split(/[\s_-]+/).filter(Boolean);
  return w.length ? '#' + (w.length > 1 ? w.map(x => x.charAt(0).toUpperCase() + x.slice(1)).join('') : w[0]) : ''; };
const uniqTags = (a, n) => { const seen = new Set(), out = []; for (const t of a) { const h = slug(t); if (h && !seen.has(h.toLowerCase())) { seen.add(h.toLowerCase()); out.push(h); } } return out.slice(0, n); };
const dirTags = String(LONG.hashtags || '').split(/\s+/).filter(t => t.startsWith('#'));
const chan = dirTags[0] || '#БезСказок';
const common = new Set([...dirTags, '#БезСказок', '#новости', '#ГлавноеЗаДень', '#Shorts'].map(t => t.toLowerCase()));
const topics = uniqTags((Array.isArray(J.hashtags) ? J.hashtags : []).filter(t => !common.has(slug(t).toLowerCase())), 3);
const tags = uniqTags([chan, ...topics, '#ГлавноеЗаДень', ...dirTags.slice(1)], 5);   // канал, 3 темы, рубрика — всего 5
const MON = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'];
const dm = String(P.long_id || '').match(/-(\d{4})(\d{2})(\d{2})-/);
const day = dm && MON[Number(dm[2]) - 1] ? Number(dm[3]) + ' ' + MON[Number(dm[2]) - 1] : '';
const mins = Math.max(1, Math.round((Number(P.seconds) || 170) / 60));
const minsRu = mins === 1 ? 'минуту' : mins < 5 ? mins + ' минуты' : mins + ' минут';
const heads = vstories.map(s => s.heading).filter(Boolean);
const question = cut(plain(J.question), 140);
const hookLine = cut(plain(J.hook_line || J.description), 160);
const fbText = cut(plain(J.fb_text || J.hook_line || J.description), 400);
const full = 'Полный разбор — в длинном выпуске «Без сказок»' + (day ? ' за ' + day : '') + '.';
const list = heads.length ? 'За ' + minsRu + ':\n' + heads.map(h => '— ' + h).join('\n') : '';
const ytTitle = cut(plain(J.yt_title || J.title), 90);
const join = a => a.filter(Boolean).join('\n\n');
if (!question) warn.push('нет вопроса зрителю — в описании его не будет');
if (!topics.length) warn.push('нет хэштегов по темам');
const pub = { v: 1, question, topics: heads, tags,
  youtube: { title: ytTitle, description: join([hookLine, list, question, full, tags.join(' ')]) },
  facebook: { text: join([fbText, question, full, tags.join(' ')]) },
  telegram: { text: join([hookLine, list, question]) },
  pin: [question, 'Полный разбор — в длинном выпуске на канале.'].filter(Boolean).join(' ') };
const usedSet = new Set(used);
const script = {
  title: String(J.title || J.yt_title || 'Короткие новости').slice(0, 120),
  yt_title: ytTitle,
  yt_description: pub.youtube.description,
  tags: tags.map(t => t.slice(1)),
  pub,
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
const base = '📱 <b>КОРОТКИЙ · снимай вертикально · ' + minsRu + '</b>\nСценарий готов: ' + esc(script.yt_title || script.title) + '\n'
  + 'Сюжетов: ' + vstories.length + ' · слов: ' + W + ' (цель ' + T + ') · тезисов мнения: ' + nOp + ' · ≈ ' + mmss(estS) + '\n'
  + vstories.map(s => s.n + '. ' + esc(s.heading)).join('\n') + '\n'
  + '🎙 Суфлёр короткого: ' + STUDIO + '/#/prompter/view?s=' + encodeURIComponent(id) + '\n'
  + 'Запись — вертикально, 4K 30 к/с → папка «📱 Короткие новости — записи». Вставки готовятся сами.'
  + (warn.length ? '\n⚠️ ' + warn.slice(0, 5).map(esc).join('\n⚠️ ') : '');
const block = '\n\n📋 <b>Тексты для площадок</b> (нажми на текст — скопируется; поправить — Студия → «Короткие новости» → «📋 Тексты»)\n'
  + '▶️ YouTube, заголовок:\n<code>' + esc(ytTitle) + '</code>\n▶️ YouTube, описание:\n<pre>' + esc(pub.youtube.description) + '</pre>\n'
  + '📘 Facebook:\n<pre>' + esc(pub.facebook.text) + '</pre>\n📌 Закреплённый комментарий:\n<code>' + esc(pub.pin) + '</code>';
// сообщение Telegram — до 4096 знаков; резать HTML посередине нельзя (не разберётся и не уйдёт) — тогда тексты только в Студии
const text = base + (base.length + block.length <= 3900 ? block : '\n\n📋 Тексты для площадок — в Студии: «Короткие новости» → «📋 Тексты»');
return [{ json: { ok: true, episode_id: id, direction_id: P.direction_id, long_id: P.long_id, script_b64: b64, words: W, warnings: warn, text, pub } }];
