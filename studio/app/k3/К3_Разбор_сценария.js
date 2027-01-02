// Разбор сценария: проверка, файл для суфлёра, запись в базу
// 23.12 (задача 79): сценарий уже написала и разобрала Студия («Сценарий пишет Студия», fx_script_py) — отдаём её выход как есть, дальше только доставка
const ST = $input.first().json || {}; if (ST.ok === true && ST.item && ST.item.json) return [ST.item];
const c = $('Конфиг').first().json;
const sources = $('Промпт сценария').first().json.sources || {};
const txt = (($input.first().json.content || []).find(b => b.type === 'text') || {}).text || '';
const m = txt.replace(/^```(?:json)?/m, '').replace(/```\s*$/m, '').match(/\{[\s\S]*\}/);
let s; try { s = JSON.parse(m ? m[0] : txt); } catch (e) { throw new Error('Сценарий пришёл не в JSON: ' + txt.slice(0, 300)); }
const segs = Array.isArray(s.segments) ? s.segments : [];
if (!segs.length) throw new Error('В сценарии нет текста');
// мнение своими словами (03.12, fx_own_opinion): тезисы — список строк в segments[].opinion, без меток вставок
for (const x of segs) {
  if (!x || typeof x !== 'object' || x.opinion === undefined) continue;
  const raw = Array.isArray(x.opinion) ? x.opinion : String(x.opinion || '').split(/\n+/);
  const op = raw.map(t => String(t || '').replace(/\s*\[\d+\]/g, '').replace(/^\s*(?:[•\-–—]|\d{1,2}[.)])\s*/, '').trim()).filter(t => t.length >= 3).slice(0, 6);
  if (op.length) x.opinion = op; else delete x.opinion;
}
// 29.12 «Начало по образцу А / Б» (fx_open_ab) и «Вопрос зрителю» (fx_ask), задача 101. Образец — в сценарий: по нему «Направления» считают, чья очередь, а Студия сравнивает.
// Первая картинка — с первого слова выпуска: метку, которая встала дальше 20-го слова, переносим к концу первой фразы. Вопрос проверяем и, если модель забыла тезис, дописываем сами
const PJ = $('Промпт сценария').first().json || {};
let openNote = '', askNote = '';
if (PJ.open_style === 'a' || PJ.open_style === 'b') {
  s.open_style = PJ.open_style;
  const k = (Number(PJ.open_n) || 0) % 5 + 1, name = PJ.open_style === 'a' ? '🅰️ Начало А: факт, который не сходится' : '🅱️ Начало Б: вопрос, который задаёт зритель';
  openNote = (k === 1 && Number(PJ.open_n) > 0 ? '🔁 Пять выпусков позади — сегодня пробуем другое начало.\n' : '') + name + ' — выпуск ' + k + ' из 5. Читай сразу с первой фразы: названия первой новости в суфлёре нет, так и надо.\n';
  try {
    const g = segs[0], t = String(g.text || ''), m1 = t.match(/\s*\[(\d+)\]/), list = Array.isArray(s.inserts) ? s.inserts : [];
    const it = m1 && list.find(x => x && String(x.marker) === m1[1]);
    if (it) {
      const n = w => String(w).split(/\s+/).filter(Boolean).length, end = (t.replace(/\s*\[\d+\]/g, '').match(/^[\s\S]*?[.!?…]["»”)]*(?=\s|$)/) || [''])[0];
      if (n(t.slice(0, m1.index)) > 20 && end && n(end) <= 20 && ['source_media', 'wikimedia'].includes(String(it.kind))) g.text = end + ' [' + m1[1] + ']' + (t.slice(0, m1.index) + t.slice(m1.index + m1[0].length)).slice(end.length);
      const head = String(g.text).split(/\s*\[\d+\]/)[0].trim();
      if (n(head) <= 20) it.anchor = head;   // картинка стоит, пока звучит вся первая фраза
    }
  } catch (e) { /* осталось, как написала модель */ }
}
if (PJ.ask === true && s.viewer_question) {
  const q = typeof s.viewer_question === 'object' ? s.viewer_question : { text: s.viewer_question };
  const text = String(q.text || '').replace(/\s*\[\d+\]/g, '').replace(/^\s*спроси(те)? зрителя:?\s*/i, '').replace(/\s+/g, ' ').trim(), n = Math.round(Number(q.story));
  if (text.length >= 8 && text.length <= 160 && /\?$/.test(text)) {
    const si = n >= 1 && n <= segs.length ? n - 1 : Math.min(2, segs.length - 1), key = t => String(t || '').toLowerCase().replace(/ё/g, 'е').replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
    if (Array.isArray(segs[si].opinion)) {      // вопрос — последним тезисом; в первом сюжете последним остаётся «Дальше: …»
      const op = segs[si].opinion.some(t => key(t).includes(key(text))) ? segs[si].opinion.slice() : segs[si].opinion.slice(0, 5).concat(['Спроси зрителя: ' + text]);
      const next = op.findIndex(t => /^дальше\s*[:—-]/i.test(String(t || ''))), at = op.findIndex(t => key(t).includes(key(text)));
      if (next >= 0 && at > next) op.splice(next, 0, op.splice(at, 1)[0]);
      segs[si].opinion = op;
    }
    s.viewer_question = { text, story: si + 1 };
    askNote = '❓ Вопрос зрителю в сюжете ' + (si + 1) + ': ' + text + ' Студия напишет его первым комментарием.\n';
  } else delete s.viewer_question;
} else delete s.viewer_question;
const opN = segs.reduce((n, x) => n + (x && Array.isArray(x.opinion) ? x.opinion.length : 0), 0);
const full = segs.map(x => String(x.text || '')).join('\n');
const used = new Set([...full.matchAll(/\[(\d+)\]/g)].map(x => x[1]));
// 22.12 (задача 69): пустые поля модель не пишет (COMPACT в «Промпте сценария») — подставляем сами: фабрика вставок и монтаж видят вставку как раньше
const EMPTY = { source: '', source_url: '', quote: '', label: '', sub: '', kicker: '', number: '', place: '', diagram: [], query: '', seconds: 6, role: '', person: '', channel: '',
  post_text: '', lang: '', lat: '', lon: '', region: '', country: '', cc: '', place_type: '', strike: false, from_place: '', from_gen: '', from_lat: '', from_lon: '' };
const inserts = (Array.isArray(s.inserts) ? s.inserts : []).filter(it => used.has(String(it.marker))).map(it => {
  const src = sources[it.source] || {};
  return Object.assign({}, EMPTY, { diagram: [] }, it, { marker: String(it.marker), source_url: it.source_url || src.url || '', source_name: src.source_name || '', source_date: src.date || '', source_title: src.title || '', media_url: src.media_url || '' });
});
// заголовок сюжета: заставка в фирменном дизайне на начало каждого сюжета («Сюжет 2» + название). Метки 101, 102… — монтаж ставит их по началу главы
const kicker = c.mode === 'topic' ? 'Часть' : 'Сюжет';
(Array.isArray(s.chapters) ? s.chapters : []).forEach((ch, i) => {
  if (!ch || !ch.anchor || !String(ch.heading || '').trim()) return;
  inserts.push({ marker: String(101 + i), kind: 'chapter', anchor: String(ch.anchor), label: String(ch.heading).replace(/[«»"“”:]/g, '').trim().slice(0, 60), chapter_no: i + 1, kicker, seconds: 3 });
});
// --- проверка фактов: не верим модели на слово, считаем независимые сайты сами ---
// издание по ссылке. URL в песочнице n8n недоступен (из-за этого до 27.11 все факты падали в «один источник») — разбираем строку сами.
// Где на одной площадке пишет много редакций (Telegram, Bluesky, YouTube, Google Новости), независимость считаем по каналу. То же правило — в Студии (prompter.outlet).
const host = (u, name) => {
  const m = String(u || '').match(/^https?:\/\/(?:www\.|m\.)?([^\/?#:]+)(?::\d+)?([^?#]*)/i);
  if (!m) return '';
  const h = m[1].toLowerCase(), p = m[2].split('/').filter(Boolean);
  if (h === 't.me' || h === 'telegram.me') return 't.me/' + String((p[0] === 's' ? p[1] : p[0]) || '').toLowerCase();
  if (h === 'bsky.app') return 'bsky.app/' + String(p[1] || '').toLowerCase();
  if (/(^|\.)youtube\.com$/.test(h) || h === 'youtu.be' || h === 'news.google.com') return h + '/' + String(name || p.join('/')).toLowerCase();
  return h;
};
const esc = (t) => String(t || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const claims = (Array.isArray(s.claims) ? s.claims : []).map((cl, i) => {
  const ids = (Array.isArray(cl.sources) ? cl.sources : []).map(String).filter(id => sources[id]);
  const domains = [...new Set(ids.map(id => host(sources[id].url, sources[id].source_name)).filter(Boolean))];
  let status = ['confirmed', 'single', 'unconfirmed'].includes(cl.status) ? cl.status : 'single';
  let note = String(cl.note || '');
  let downgraded = false;
  if (!ids.length) { downgraded = status === 'confirmed'; status = 'unconfirmed'; note = 'нет ссылки на материал'; }
  else if (status === 'confirmed' && domains.length < 2 && !cl.official) { status = 'single'; downgraded = true; note = 'подтверждает только ' + (domains[0] || 'один сайт'); }
  return { id: String(cl.id || ('C' + (i + 1))), text: String(cl.text || ''), sources: ids, domains, status, official: !!cl.official, note, downgraded };
});
s.claims = claims;
const cnt = { confirmed: 0, single: 0, unconfirmed: 0 }; claims.forEach(c => cnt[c.status]++);
const risky = claims.filter(c => c.status !== 'confirmed');
let facts = '🔎 <b>Лист фактов</b> · ' + esc(c.episode_id) + '\n✅ подтверждено: ' + cnt.confirmed + ' · 🟡 один источник: ' + cnt.single + ' · 🔴 не подтверждено: ' + cnt.unconfirmed;
if (!claims.length) facts += '\n⚠️ Модель не вернула список фактов — проверь цифры и даты в сценарии сам.';
else if (!risky.length) facts += '\nВсе факты держатся на двух и более независимых источниках (или на официальном первоисточнике).';
else {
  facts += '\n\nПроверь перед записью:';
  for (const c of risky.slice(0, 25)) {
    const link = c.sources[0] ? ' — <a href="' + esc(sources[c.sources[0]].url) + '">' + esc(c.domains[0] || sources[c.sources[0]].source_name) + '</a>' : '';
    facts += '\n' + (c.status === 'single' ? '🟡 ' : '🔴 ') + esc(c.id) + '. ' + esc(c.text).slice(0, 220) + link + (c.note ? ' <i>(' + esc(c.note) + ')</i>' : '') + (c.downgraded ? '\n    ⚠️ в тексте подано как факт — при чтении скажи «по данным …» или пропусти' : '');
  }
  if (risky.length > 25) facts += '\n…и ещё ' + (risky.length - 25);
}
// 26.12 (задача 87): Telegram берёт до 4096 видимых знаков; обрыв посередине ссылки — и «Лист фактов» не приходит совсем. Длинный режем целыми пунктами
const factsFit = (max) => {
  const seen = (t) => t.replace(/<[^>]+>/g, '').replace(/&(amp|lt|gt|quot);/g, '.').length;
  if (seen(facts) <= max) return facts;
  const [head, ...items] = facts.split(/\n(?=🟡 |🔴 )/), keep = [];
  for (const x of items) { if (seen([head, ...keep, x].join('\n')) > max - 20) break; keep.push(x); }
  return [head, ...keep].join('\n') + '\n…и ещё ' + (risky.length - keep.length);
};
// --- шортсы: начало и конец должны дословно стоять в тексте, иначе монтаж их не найдёт ---
// Выбор модели не трогаем, пока шортс не длиннее ~2,5 мин (YouTube принимает до 3 мин, монтаж — до 180 с).
// Конец, которого нет в тексте (или слишком длинный шортс), ставим сами: последний конец предложения в пределах сюжета, до ~1 мин.
let shortsNote = '';
try {
  const nw = (t) => String(t || '').toLowerCase().replace(/ё/g, 'е').replace(/[^\p{L}\p{N}\s]/gu, ' ').split(/\s+/).filter(Boolean);
  const toks = [], tSeg = [], flat = [], wTok = [];
  segs.forEach((x, si) => String(x.text || '').replace(/\s*\[\d+\]/g, '').split(/\s+/).filter(Boolean).forEach(t => { toks.push(t); tSeg.push(si); nw(t).forEach(w => { flat.push(w); wTok.push(toks.length - 1); }); }));
  const seek = (A, from) => { if (!A.length) return -1; for (let p = Math.max(0, from); p + A.length <= flat.length; p++) { let k = 0; while (k < A.length && flat[p + k] === A[k]) k++; if (k === A.length) return p; } return -1; };
  const verb = (w0, w1) => toks.slice(wTok[w0], wTok[w1] + 1).join(' ');
  const isEnd = (w) => /[.!?…]["»”)]*$/.test(toks[wTok[w]]) && (w + 1 >= flat.length || wTok[w + 1] !== wTok[w]);
  const sec = (n) => Math.round(n / 130 * 60);
  const fixed = [];
  s.shorts = (Array.isArray(s.shorts) ? s.shorts : []).map((sh, i) => {
    // шортс из мнения (opinion_of — номер сюжета): дословного текста нет, монтаж режет по границам блока мнения
    const ok = sh && Number(sh.opinion_of) >= 1 ? Math.round(Number(sh.opinion_of)) : 0;
    if (ok) {
      if (segs[ok - 1] && Array.isArray(segs[ok - 1].opinion)) return { title: String(sh.title || ''), opinion_of: ok, start_anchor: '', end_anchor: '' };
      fixed.push((i + 1) + ' — мнения в сюжете ' + ok + ' нет, ищу по словам');
    }
    if (sh && 'opinion_of' in sh) { sh = Object.assign({}, sh); delete sh.opinion_of; }
    const A = nw(sh.start_anchor), B = nw(sh.end_anchor);
    let a = -1, la = 0;
    for (const v of [A, A.slice(0, 4), A.slice(0, 3)]) { if (v.length && (a = seek(v, 0)) >= 0) { la = v.length; break; } }
    if (a < 0) { fixed.push((i + 1) + ' — не нашёл начало в тексте, монтаж его пропустит'); return sh; }
    const out = Object.assign({}, sh);
    if (la < A.length) { out.start_anchor_model = sh.start_anchor; out.start_anchor = verb(a, Math.min(flat.length - 1, a + Math.max(4, Math.min(8, A.length)) - 1)); }
    let b = -1, whole = false;  // короткие куски конца (4 и 3 слова) принимаем только рядом с началом — иначе это случайное совпадение
    [B, B.slice(-4), B.slice(-3)].some((v, k) => { if (!v.length) return false; const p = seek(v, a + la); if (p < 0 || (k > 0 && p + v.length - 1 - a > 330)) return false; b = p + v.length - 1; whole = k === 0; return true; });
    if (b >= 0 && b - a <= 330) { if (seek(B, a + la) < 0) { out.end_anchor_model = sh.end_anchor; out.end_anchor = verb(Math.max(a, b - 5), b); } return out; }
    let segLast = a; while (segLast + 1 < flat.length && tSeg[wTok[segLast + 1]] === tSeg[wTok[a]]) segLast++;
    let e = -1;
    for (let w = Math.min(a + 140, segLast); w >= a + 60; w--) if (isEnd(w)) { e = w; break; }
    if (e < 0) for (let w = Math.min(a + 200, segLast); w >= a + 30; w--) if (isEnd(w)) { e = w; break; }
    if (e < 0) e = Math.min(a + 110, segLast);
    out.end_anchor_model = sh.end_anchor; out.end_anchor = verb(Math.max(a, e - 5), e); out.end_auto = true;
    fixed.push((i + 1) + (whole ? ' — был длиннее 2,5 мин, укоротил до ~' + sec(e - a + 1) + ' с' : ' — конца нет в тексте, поставил сам (~' + sec(e - a + 1) + ' с)'));
    return out;
  });
  if (fixed.length) shortsNote = '\n✂️ Шортс ' + fixed.join('; ');
  // 29.12 «Первая нарезка — главная новость» (fx_short_main, задача 100, тест на 20 выпусков): shorts[0] — из первого сюжета, после вступления. Модель поставила такой не первым —
  // переставляем; не дала или залезла во вступление — берём начало сюжета сами, место уступает последний шортс из текста (мнение среди остальных остаётся). Сбой — шортсы как были
  const fast = $('Промпт сценария').first().json.open_fast === true;   // 29.12 «Сразу первая новость» (fx_open_fast): вступления нет
  if (fast) delete s.cold_open_end;   // написала по привычке — заставка встала бы посреди первой новости
  if ($('Промпт сценария').first().json.short_main === true) {
    const was = s.shorts, noteWas = shortsNote;
    try {
      const last = (w) => { let k = w; while (k + 1 < flat.length && tSeg[wTok[k + 1]] === tSeg[wTok[w]]) k++; return k; };
      const co = nw(s.cold_open_end), cp = seek(co, 0);
      let from = cp >= 0 && cp < 260 ? cp + co.length : 0;
      if (!from && !fast) for (let w = 50; w < Math.min(130, flat.length); w++) if (isEnd(w)) { from = w + 1; break; }   // конца вступления модель не назвала — первый конец фразы после ≈50 слов
      if (from < flat.length && last(from) - from < 40) from = last(from) + 1;   // вступление — отдельной главой: главный сюжет — следующий
      if (from < flat.length) {
        const mi = tSeg[wTok[from]], end = last(from);
        const at = (sh) => { const p = seek(nw(sh && sh.start_anchor), 0); return p >= from && p <= end; };
        let k = s.shorts.findIndex(sh => sh && !(Number(sh.opinion_of) >= 1) && at(sh));
        if (k < 0 && !fast) k = s.shorts.findIndex(sh => sh && Number(sh.opinion_of) === mi + 1);   // без вступления мнение главного сюжета кончается фразой «Дальше: …» — на шортс не годится
        if (k >= 0) s.shorts = [Object.assign({}, s.shorts[k], { main: true }), ...s.shorts.filter((_, i) => i !== k)];
        else {
          let e = -1;
          for (let w = Math.min(from + 140, end); w >= from + 60; w--) if (isEnd(w)) { e = w; break; }
          if (e < 0) for (let w = Math.min(from + 200, end); w >= from + 30; w--) if (isEnd(w)) { e = w; break; }
          if (e < 0) e = Math.min(from + 110, end);
          const own = { title: String((segs[mi] && segs[mi].heading) || s.title || '').trim().slice(0, 90), start_anchor: verb(from, Math.min(e, from + 5)), end_anchor: verb(Math.max(from, e - 5), e), main: true, main_auto: true };
          const rest = s.shorts.slice(), max = Math.max(1, Number(c.shorts) || 3);
          const text = (sh) => !(sh && Number(sh.opinion_of) >= 1);
          while (rest.length >= max) {
            const weak = rest.findIndex(sh => text(sh) ? seek(nw(sh && sh.start_anchor), 0) < from : fast && Number(sh.opinion_of) === mi + 1);   // на вылет первым: начала нет в тексте (-1) или шортс из вступления — в нём «меню» выпуска
            const tail = rest.map(text).lastIndexOf(true);
            rest.splice(weak >= 0 ? weak : tail >= 0 ? tail : rest.length - 1, 1);
          }
          s.shorts = [own, ...rest];
        }
        shortsNote += '\n✂️ Первый шортс — о главной новости дня' + (s.shorts[0].main_auto ? ' (кусок выбрал сам: в сценарии его не было)' : '') + '. Тест на 20 выпусков';
      }
      // 02.01.27 (задача 101): первый абзац нового начала кончается обещанием («Смотрим, куда пришёлся удар и что ответил Киев»), и нарезка о главной новости обрывалась на нём. Из шортсов
      // в длинный не переходят (переходов ноль) — обещанного зритель не увидит. Заканчиваем фразой раньше: там обычно вопрос
      const sh = s.shorts[0], a = fast && sh && sh.main && !(Number(sh.opinion_of) >= 1) ? seek(nw(sh.start_anchor), 0) : -1, B = a >= 0 ? nw(sh.end_anchor) : [], p = B.length ? seek(B, a) : -1;
      if (p >= 0) {
        const e = p + B.length - 1; let st = e; while (st > a && !isEnd(st - 1)) st--;
        const say = flat.slice(st, st + 4).join(' ').replace(/^((а|и|ну|сейчас|теперь|поэтому) )+/, '');
        if (st - a >= 28 && /^(смотрим|посмотрим|разберем|разбираем|разложу|разложим|давайте|расскажу|покажу|объясню|дальше)/.test(say)) { sh.end_anchor = verb(Math.max(a, st - 6), st - 1); sh.end_promise = true; }
      }
    } catch (e) { s.shorts = was; shortsNote = noteWas; }
  }
} catch (e) { shortsNote = ''; }
// 08.12 «Память выпусков» / «Второй эшелон»: что решил отбор — в сценарий (Студия: паспорт выпуска, карточка, подсказка обложке)
let memNote = '';
try {
  const PO = $('Промпт отбора').first().json || {};
  const PL = $('Промпт сценария').first().json.plan || null;
  if ((PO.memory && PO.memory.on) || (PL && PL.ech)) {
    const st = [], seen = new Set();
    $('Статьи для чтения').all().forEach(i => { const j = i.json; if (/^\d+$/.test(String(j.story)) && !seen.has(j.story)) { seen.add(j.story); st.push({ n: Number(j.story), title: String(j.story_title || '').slice(0, 120), cls: j.cls || 'new', d: j.delta ?? null, fat: !!j.fat, past: j.past || null, rubric: j.rubric || '' }); } });
    const M = PO.memory || {};
    s.memory = { v: 1, at: new Date().toISOString(), since: M.since || '', hours: M.hours || null, passports: M.passports || [], counts: M.counts || {}, fatigue: M.fatigue || [], holds: M.holds || [], stories: st,
      plan: PL ? { fresh: PL.fresh, dev: PL.dev, rep_dropped: PL.rep_dropped, threshold: PL.threshold, rubrics: PL.rubrics || [], dropped: PL.dropped || [] } : null };
    // цитаты Z-каналов: ведущий читает дословно — проверяем, что в тексте стоит ровно цитата из поста
    const norm = t => String(t || '').toLowerCase().replace(/ё/g, 'е').replace(/\s+/g, ' ').replace(/[«»“”„"]/g, '"').replace(/[—–]/g, '-').trim();
    const full = norm(segs.map(x => String(x.text || '').replace(/\s*\[\d+\]/g, '')).join(' '));
    const zq = Object.keys(sources).filter(k => sources[k] && sources[k].rubric === 'z' && sources[k].quote);
    const used = zq.filter(k => inserts.some(it => String(it.source) === k) || full.includes(norm(sources[k].quote).slice(0, 40)));
    const exact = used.filter(k => full.includes(norm(sources[k].quote)));
    if (used.length) memNote = '\n🗣 Цитаты Z-каналов: дословно ' + exact.length + ' из ' + used.length + (exact.length < used.length ? ' — сверь при чтении с постом (копия в Студии)' : '');
    s.memory.z_quotes = { used: used.length, exact: exact.length };
  }
} catch (e) { memNote = ''; }
// источники для описания YouTube: те, на которых держатся факты
const usedIds = [...new Set(claims.flatMap(c => c.sources))];
s.source_list = usedIds.map(id => ({ sid: id, title: sources[id].title || '', source_name: sources[id].source_name || '', url: sources[id].url })).filter(x => x.url);
s.inserts = inserts; s.sources = sources;
// 18.12 «Тест длины» (fx_len_test, задача 66): вариант — в сценарий: по нему «Направления» чередуют выпуски, а Студия ставит метки эксперимента
if (c.len_variant) s.len_variant = c.len_variant;
const lenNote = c.len_variant === 'short' ? '🧪 Тест длины: длинный, но покороче — готовый ролик ≈ 12 мин (5–6 глав + «Коротко»). Читай бодро, без длинных отступлений.\n'
  : c.len_variant === 'long' ? '🧪 Тест длины: обычный выпуск — для сравнения с коротким.\n' : '';
const dayNote = s.day_thought ? '💡 Мысль дня: ' + String(s.day_thought).slice(0, 200) + '\n' : '';   // 18.12 fx_day_thought
const plainTxt = segs.map((x, i) => (x.heading && !(i === 0 && s.open_style) ? '— ' + String(x.heading).toUpperCase() + ' —\n\n' : '') + String(x.text || '').replace(/\s*\[\d+\]/g, ''));
const prompter = segs.map((x, i) => plainTxt[i] + (x && Array.isArray(x.opinion) ? '\n\n💬 СВОИМИ СЛОВАМИ:\n' + x.opinion.map(t => '• ' + t).join('\n') : '')).join('\n\n\n');
const words = plainTxt.join(' ').split(/\s+/).filter(Boolean).length;   // мнение тезисами в слова не входит
const estMin = Math.round(words / 130 + opN * 17 / 60);  // тезис мнения ведущий раскрывает примерно за 15–20 с
// 18.12 (Алекс): сценарий из 1 сюжета ушёл молча — теперь предупреждение первой строкой в «Сценарий готов»
const storyN = segs.filter(x => !/^\s*итог/i.test(String((x && x.heading) || ''))).length;
let leanOn = false; try { leanOn = $('Направления').all().some(x => String((x.json || {}).id) === String(c.direction_id) && String((x.json || {}).fx_no_repeat).toUpperCase() === 'TRUE'); } catch (e) { /* узла нет — как раньше */ }
const thin = c.mode === 'sources' && (storyN < 4 || (Number(c.words) > 0 && words < Number(c.words) * (leanOn ? 0.25 : 0.4)));   // 30.12: с «Без повторов и воды» 1200 слов — норма, а не сбой отбора
const thinNote = thin ? '⚠️ МАЛО: ' + storyN + ' сюж. и ~' + estMin + ' мин при заказанных ' + c.minutes + ' — отбор новостей сработал плохо. Пересобрать: отправь боту /news ' + c.minutes + ' ещё раз или напиши Claude.\n\n' : '';
const b64 = (t) => Buffer.from(t, 'utf8').toString('base64');
return [{
  json: {
    episode_id: c.episode_id, direction_id: c.direction_id, mode: c.mode, minutes: c.minutes, topic: c.topic, chat_id: c.chat_id,
    title: s.title || '', words, facts_text: factsFit(4000 - memNote.length) + memNote, claims_total: claims.length, claims_risky: risky.length, est_min: estMin, inserts_count: inserts.length, shorts_count: (s.shorts || []).length,
    script_b64: b64(JSON.stringify(s, (k, v) => typeof v === 'string' ? v.replace(/[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/g, '') : v)),   // 07.12: половинка эмодзи (обрезанный заголовок источника) ломала запись в базу — убираем
    thin, story_n: storyN,
    summary: '🎬 ДЛИННЫЙ · снимай горизонтально\n' + thinNote + lenNote + openNote + '📝 Сценарий готов: ' + (s.title || c.episode_id) + '\n' + dayNote + askNote + '⏱ ~' + estMin + ' мин (' + words + ' слов' + (opN ? ' + ' + opN + ' тезисов мнения' : '') + ') · вставок: ' + inserts.length + ' · шортсов: ' + (s.shorts || []).length + shortsNote + '\n🆔 ' + c.episode_id + '\n\nФайл для суфлёра — ниже. Вставки уже готовлю. Как запишешь — кинь видео в папку направления на Google Диске.'
  },
  binary: { data: { data: b64(prompter), mimeType: 'text/plain', fileName: 'ДЛИННЫЙ_суфлёр_' + c.episode_id + '.txt' } }
}];

