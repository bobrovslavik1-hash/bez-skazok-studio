// Ответ Haiku → список статей, которые надо прочитать целиком
const resp = $input.first().json || {};
const c = $('Конфиг').first().json;
// у моделей 5.x первым идёт блок размышлений (thinking), поэтому берём именно текстовый блок
const txt = ((resp.content || []).find(b => b && b.type === 'text') || {}).text || '';
let stories = [];
const m = txt.match(/\{[\s\S]*\}/);
try { stories = JSON.parse(m ? m[0] : txt).stories || []; } catch (e) {
  // ответ оборвался на середине (stop_reason = max_tokens) — берём сюжеты, которые успели записаться целиком
  const re = /\{\s*"title"\s*:\s*"((?:[^"\\]|\\.)*)"\s*,\s*"why"\s*:\s*"((?:[^"\\]|\\.)*)"\s*,\s*"ids"\s*:\s*\[([\d\s,]*)\]\s*\}/g;
  let x;
  while ((x = re.exec(txt))) stories.push({ title: JSON.parse('"' + x[1] + '"'), why: JSON.parse('"' + x[2] + '"'), ids: x[3].split(',').map(s => Number(s.trim())).filter(Boolean) });
  if (!stories.length) throw new Error('Haiku не вернул список сюжетов (' + (resp.stop_reason || 'нет ответа') + '): ' + txt.slice(0, 200));
}
stories = stories.slice(0, Number(c.stories) || stories.length);
const byId = {}; for (const r of $('Материалы за сутки').all().map(i => i.json)) byId[String(r.id)] = r;
// склейки одинаковых новостей из «Промпта отбора» (переключатель «Умный отбор источников»): к выбранным Haiku номерам
// добавляем тексты других редакций из той же склейки — Haiku видел одну строку на всю склейку
let CL = {}; try { CL = $('Промпт отбора').first().json.clusters || {}; } catch (e) { CL = {}; }
const out = [];
stories.forEach((s, si) => {
  // сначала разные редакции (для независимой проверки), потом остальные
  const ids0 = (s.ids || []).map(String), more = [].concat(...ids0.map(id => CL[id] || []));
  const rows = (more.length ? [...new Set(ids0.concat(more))] : ids0).map(id => byId[id]).filter(Boolean);
  const seenSrc = new Set(); const pick = [];
  for (const r of rows) if (!seenSrc.has(r.source_name)) { seenSrc.add(r.source_name); pick.push(r); }
  for (const r of rows) if (!pick.includes(r)) pick.push(r);
  pick.slice(0, 3).forEach((r, k) => {
    out.push({ json: { story: si + 1, story_title: s.title || '', why: s.why || '', sid: 'S' + (si + 1) + '-' + (k + 1), url: r.url, source_name: r.source_name, source_type: r.source_type, title: r.title, summary: r.summary, media_url: r.media_url || '', published_at: r.published_at, content: r.content || '', content_kind: r.content_kind || '', source_role: r.source_role || '' } });
  });
});
if (!out.length) throw new Error('Не удалось выбрать сюжеты: в ответе нет известных номеров материалов');
return out;
