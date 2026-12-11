// К13 · YouTube для Студии (11.12, «Аналитик» шаг 8): Студия (competitors.py) присылает {calls: [{id, ep, q}]} — n8n выполняет только
// запросы ЧТЕНИЯ YouTube Data API: channels, playlistItems, videos (по 1 единице квоты). Остальное не пропускаем: ни поиска (100 единиц),
// ни записи. Параметры — из белого списка, part — только snippet/statistics/contentDetails/liveStreamingDetails, maxResults ≤ 50, не больше 60 запросов.
const b = $input.first().json.body || {};
const calls = Array.isArray(b.calls) ? b.calls.slice(0, 60) : [];
const EP = { channels: ['part', 'id', 'forHandle', 'maxResults'], playlistItems: ['part', 'playlistId', 'maxResults', 'pageToken'], videos: ['part', 'id', 'maxResults'] };
const PARTS = ['snippet', 'statistics', 'contentDetails', 'liveStreamingDetails'];
const out = [];
for (const c of calls) {
  if (!c || !EP[c.ep]) continue;
  const q = c.q || {}, qs = [];
  for (const k of EP[c.ep]) {
    if (q[k] == null || q[k] === '') continue;
    let v = String(q[k]).slice(0, 2000);
    if (k === 'part') v = v.split(',').filter(p => PARTS.includes(p)).join(',') || 'snippet';
    if (k === 'maxResults') v = String(Math.min(50, Math.max(1, Number(v) || 50)));
    qs.push(encodeURIComponent(k) + '=' + encodeURIComponent(v));
  }
  out.push({ json: { id: String(c.id || '').slice(0, 40), url: `https://www.googleapis.com/youtube/v3/${c.ep}?` + qs.join('&') } });
}
if (!out.length) throw new Error('Пустой запрос: нужны calls с ep channels, playlistItems или videos');
return out;
