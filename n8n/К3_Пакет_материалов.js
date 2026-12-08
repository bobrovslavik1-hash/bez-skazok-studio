// Текст статей → пакет материалов для сценария (режим «источники»)
// 08.12: у сюжета — пометка памяти выпусков (РАЗВИТИЕ → «Коротко о вчерашнем», ПОВТОР, «не первым»), рубрики второго эшелона
// (Z-каналы с дословной цитатой, резонанс Украины, обещали — проверили, фейк дня) и лог для бота «что и почему ушло в повтор».
const clean = (html) => {
  const h = String(html || '');
  const meta = (h.match(/<meta[^>]+(?:property|name)="(?:og:description|description)"[^>]+content="([^"]*)"/i) || [])[1] || '';
  const body = h.replace(/<(script|style|nav|header|footer|aside|form|noscript)[\s\S]*?<\/\1>/gi, ' ');
  const paras = [...body.matchAll(/<p[^>]*>([\s\S]*?)<\/p>/gi)].map(x => x[1].replace(/<[^>]+>/g, ' ').replace(/&nbsp;/g, ' ').replace(/&quot;/g, '"').replace(/&amp;/g, '&').replace(/\s+/g, ' ').trim()).filter(p => p.length > 60);
  return (meta + '\n' + paras.join('\n')).trim().slice(0, 3500);
};
// из длинной расшифровки берём куски, где говорят о теме сюжета, а не только первые минуты
const STOP = new Set(['котор', 'чтобы', 'этого', 'может', 'будет', 'также', 'после', 'более', 'всего', 'сейча', 'очень', 'почем', 'важно', 'сюжет', 'новос', 'сегод', 'говор', 'котор', 'этому', 'потом', 'тольк', 'когда']);
const relevant = (txt, about, limit) => {
  txt = String(txt || '');
  if (txt.length <= limit) return txt;
  const lines = txt.split('\n').filter(Boolean);
  const stems = [...new Set((String(about || '').toLowerCase().match(/[a-zа-яёіїєґ0-9]{4,}/g) || []).map(w => w.slice(0, 5)))].filter(w => !STOP.has(w));
  const hits = stems.length ? lines.map((l, i) => { const t = l.toLowerCase(); return { i, s: stems.reduce((n, w) => n + (t.includes(w) ? 1 : 0), 0) }; })
    .filter(x => x.s > 0).sort((x, y) => y.s - x.s || x.i - y.i) : [];
  if (!hits.length) return txt.slice(0, limit);
  const keep = new Set(); let size = 0;
  outer: for (const h of hits) {
    for (const j of [h.i - 1, h.i, h.i + 1]) {
      if (j < 0 || j >= lines.length || keep.has(j)) continue;
      if (size + lines[j].length + 1 > limit) break outer;
      keep.add(j); size += lines[j].length + 1;
    }
  }
  // осталось место — добавляем начало видео: там ведущий обычно перечисляет, о чём выпуск
  for (let j = 0; j < lines.length; j++) {
    if (keep.has(j)) continue;
    if (size + lines[j].length + 1 > limit) break;
    keep.add(j); size += lines[j].length + 1;
  }
  let out = '', prev = -2;
  for (const j of [...keep].sort((x, y) => x - y)) { out += (out ? (j === prev + 1 ? '\n' : '\n…\n') : '') + lines[j]; prev = j; }
  return out;
};
// главное фото статьи (og:image / twitter:image) — настоящая картинка источника для вставки; логотипы и заглушки не берём
const ogImage = (html) => {
  const h = String(html || '').slice(0, 200000);
  const m = h.match(/<meta[^>]+(?:property|name)=["'](?:og:image(?::secure_url)?|twitter:image(?::src)?)["'][^>]*content=["']([^"']+)["']/i)
    || h.match(/<meta[^>]+content=["']([^"']+)["'][^>]*(?:property|name)=["'](?:og:image|twitter:image)["']/i);
  const u = m ? m[1].replace(/&amp;/g, '&').trim() : '';
  return /^https?:\/\//i.test(u) && !/logo|favicon|placeholder|default[-_]?(?:og|share|image)|sprite|blank\.(?:gif|png)/i.test(u) ? u : '';
};
// 04.12: «есть видео» — пост Telegram с видео (RSSHub ставит 🎬 в начало заголовка) или видеофайл в ленте; только при «Больше живых кадров»
const LIVEV = (() => { try { const cf = $('Конфиг').first().json; return $('Направления').all().some(i => String(i.json.id) === String(cf.direction_id) && String(i.json.fx_live_media).toUpperCase() === 'TRUE'); } catch (e) { return false; } })();
const VID = a => LIVEV && (/\.(mp4|webm|mov)(\?|$)/i.test(String(a.media_url || '')) || (a.source_type === 'telegram' && /^\s*(🎬|📹|🎥|🎞)/u.test(String(a.title || ''))));
const ROLE_NOTE = { official: ' (первоисточник)', signal: ' (ТОЛЬКО СИГНАЛ: не факт)', opinion: ' (мнение, не факт)',
  propaganda: ' (ПРОПАГАНДА ДЛЯ РАЗБОРА: не факт и не подтверждение — только цитата)', resonance: ' (СОЦСЕТИ УКРАИНЫ: только сигнал, факт — по подтверждению)' };
const groups = {}; const sources = {};
let plan = null;
$input.all().forEach((it, i) => {
  const a = $('Статьи для чтения').itemMatching(i).json;
  if (!plan && a.plan) plan = a.plan;
  const raw = typeof it.json.data === 'string' ? it.json.data : (typeof it.json === 'string' ? it.json : '');
  // текст, который Студия уже достала (статья, пост, расшифровка видео), надёжнее страницы, скачанной сейчас
  const own = String(a.content || '');
  // Google Новости отдают только заголовок и страницу-переадресацию: её «текст» — мусор
  const gn = /^https?:\/\/news\.google\.com\//.test(String(a.url || ''));
  const text = a.rubric === 'z' ? String(a.post_text || own) : (own.length >= 300 ? (a.content_kind === 'transcript' ? relevant(own, a.story_title + ' ' + a.why + ' ' + a.title, 8000) : own.slice(0, 4000)) : '') || (gn ? '' : clean(raw)) || a.summary || '';
  const img = a.media_url || (gn ? '' : ogImage(raw));
  const g = (groups[a.story] = groups[a.story] || { title: a.story_title, why: a.why, memo: a.memo || '', cls: a.cls || '', rubric: a.rubric || '', quote: a.quote || '', promise: a.promise || '', promise_date: a.promise_date || '', parts: [] });
  g.parts.push('[' + a.sid + '] ' + a.source_name + (ROLE_NOTE[a.source_role] || '') + ' | ' + a.url + ' | ' + String(a.published_at || '').slice(0, 16) + (VID(a) ? ' | есть видео' : a.media_url ? ' | есть медиа' : (img ? ' | есть фото статьи' : ''))
    + (a.rubric === 'z' && a.views ? ' | просмотров ' + a.views + (a.views_ratio >= 1.5 ? ' (в ' + a.views_ratio + ' раза больше обычного для канала)' : '') : '')
    + (a.rubric === 'fake' ? (a.fake_role === 'claim' ? ' | ЧТО УТВЕРЖДАЮТ (фейк, не факт)' : ' | ОПРОВЕРЖЕНИЕ') : '')
    + '\nЗаголовок: ' + a.title + '\n' + (a.rubric === 'z' ? 'Текст поста (дословно, копия у нас): ' : a.content_kind === 'transcript' ? 'Расшифровка видео: ' : gn ? 'Есть только заголовок (полный текст закрыт): ' : 'Текст: ') + text);
  sources[a.sid] = { url: a.url, source_name: a.source_name, title: a.title, date: String(a.published_at || '').slice(0, 16), media_url: img, source_type: a.source_type, source_role: a.source_role || '', fetched_at: new Date().toISOString(), excerpt: String(text).slice(0, 700) };
  if (a.rubric) sources[a.sid].rubric = a.rubric;
  if (a.rubric === 'z') Object.assign(sources[a.sid], { quote: a.quote || '', post_text: String(text).slice(0, 2500), views: a.views || 0 });
});
// порядок: сюжеты по номерам, потом рубрики: резонанс, обещали — проверили, фейк дня, Z-каналы (цитата → факт)
const RUB = ['R1', 'P1', 'F1', 'Z1', 'Z1f', 'Z2', 'Z2f', 'Z3', 'Z3f'];
const keys = Object.keys(groups).sort((x, y) => {
  const nx = /^\d+$/.test(x), ny = /^\d+$/.test(y);
  if (nx && ny) return x - y;
  if (nx !== ny) return nx ? -1 : 1;
  return RUB.indexOf(x) - RUB.indexOf(y);
});
const head = (k, g) => {
  if (/^\d+$/.test(k)) return 'СЮЖЕТ ' + k + (g.cls === 'dev' ? ' [РАЗВИТИЕ → «Коротко о вчерашнем»]' : '') + (g.rubric === 'resonance' ? ' [РУБРИКА «Резонанс Украины»]' : '') + ': ' + g.title + ' (почему важно: ' + g.why + ')' + (g.memo ? '\nПАМЯТЬ: ' + g.memo : '');
  if (k === 'R1') return 'РУБРИКА «Резонанс Украины» (один сюжет, ' + g.why + ')';
  if (k === 'P1') return 'РУБРИКА «Обещали — проверили»: ' + g.why + ' → что известно сейчас — по материалам ниже';
  if (k === 'F1') return 'РУБРИКА «Фейк дня»: первый материал — что утверждают (не факт), дальше — опровержение надёжными источниками';
  if (/^Z\d+f$/.test(k)) return 'ФАКТ К ЦИТАТЕ ' + k.slice(1, -1) + ' (из надёжных источников)';
  if (/^Z\d+$/.test(k)) return 'РУБРИКА «Что сегодня несут в Z-каналах», цитата ' + k.slice(1) + '. ЦИТАТА (читать дословно, слово в слово): «' + g.quote + '»';
  return 'СЮЖЕТ ' + k + ': ' + g.title;
};
const materials = keys.map(k => head(k, groups[k]) + '\n' + groups[k].parts.join('\n\n')).join('\n\n==========\n\n');
if (plan) {   // сколько полноценных сюжетов и сколько коротких — «Промпт сценария» делит по ним объём
  plan.n_brief = keys.filter(k => /^\d+$/.test(k) && groups[k].cls === 'dev').length;
  plan.n_full = keys.filter(k => (/^\d+$/.test(k) && groups[k].cls !== 'dev') || k === 'R1').length;
}
// --- лог памяти для бота (первую неделю Алекс смотрит, что и почему ушло в повтор) ---
let memory_text = '';
try {
  const PO = $('Промпт отбора').first().json || {};
  const M = PO.memory;
  if (M && M.on && plan) {
    const esc = t => String(t || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    const when = s => { const d = new Date(s); return isNaN(d) ? '' : d.toLocaleString('ru-RU', { timeZone: 'Europe/Sofia', day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }); };
    const C = M.counts || {};
    const L = ['🧠 <b>Память выпусков</b>' + (M.hours ? ' · окно ~' + M.hours + ' ч (с ' + esc(when(M.since)) + ')' : '')];
    L.push(M.passports && M.passports.length ? 'Сравнил с выпусками: ' + M.passports.map(p => p.date).join(', ') : '⚠️ ' + esc(M.note || 'паспортов прошлых выпусков пока нет'));
    L.push('Склейки материалов: новых ' + (C.new || 0) + ' · развитие ' + (C.dev || 0) + ' · большое развитие ' + (C.devp || 0) + ' · повторов ' + (C.rep || 0) + (C.hold ? ' · держим ' + C.hold : ''));
    (M.fatigue || []).forEach(t => L.push('⛔ Устала тема «' + esc(t) + '» — 2 выпуска подряд в главных: не первой и не на обложку'));
    if ((M.holds || []).length) L.push('📌 Держим: ' + M.holds.map(esc).join(', '));
    const seen = new Set(), st = [];
    $('Статьи для чтения').all().forEach(i => { const j = i.json; if (/^\d+$/.test(String(j.story)) && !seen.has(j.story)) { seen.add(j.story); st.push(j); } });
    const ico = { new: '✅', hold: '📌', devp: '↻+', dev: '↻', rep: '⟲' };
    L.push('', '<b>В сценарий</b> (свежих ' + (plan.fresh || 0) + (plan.dev ? ', коротко о вчерашнем ' + plan.dev : '') + '):');
    st.forEach(j => L.push((ico[j.cls] || '✅') + ' ' + j.story + '. ' + esc(String(j.story_title).slice(0, 80)) + (j.past ? ' <i>(было ' + esc(j.past.date) + (j.cls === 'dev' ? ' → коротко' : '') + ')</i>' : '') + (j.fat ? ' ⛔' : '')));
    if ((plan.dropped || []).length) {
      L.push('', '<b>Не взял</b>:');
      plan.dropped.forEach(d => L.push((d.cls === 'rep' ? '⟲ ' : '· ') + esc(d.t) + (d.past ? ' <i>(было ' + esc(d.past.date) + ' «' + esc(String(d.past.title).slice(0, 50)) + '»)</i>' : ' <i>(не влез)</i>')));
    }
    const RN = { z: 'Z-каналы', resonance: 'Резонанс Украины', promise: 'Обещали — проверили', fake: 'Фейк дня', number: 'Цифра дня' };
    if ((plan.rubrics || []).length) L.push('', '🧩 Второй эшелон: ' + plan.rubrics.map(r => RN[r] || r).join(' · '));
    else if (plan.ech) L.push('', '🧩 Второй эшелон не понадобился' + (plan.fresh >= plan.threshold ? ' — свежего хватает' : ''));
    L.push('', 'Не согласен — <code>/держи Саров</code> (тема остаётся главной 3 дня), <code>/отпусти Саров</code>.');
    memory_text = L.join('\n');
    while (memory_text.length > 3900 && L.length > 6) { L.splice(L.length - 3, 1); memory_text = L.join('\n'); }   // длинный лог — убираем строки с конца списков, теги не режем
  }
} catch (e) { memory_text = ''; }
return [{ json: { materials, sources, plan, memory_text } }];
