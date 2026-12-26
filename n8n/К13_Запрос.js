// К13 · YouTube для Студии (11.12, «Аналитик» шаг 8): Студия (competitors.py) присылает {calls: [{id, ep, q}]} — n8n выполняет только
// запросы ЧТЕНИЯ YouTube Data API: channels, playlistItems, videos (по 1 единице квоты). Остальное не пропускаем: ни поиска (100 единиц),
// ни записи. Параметры — из белого списка, part — только snippet/statistics/contentDetails/liveStreamingDetails, maxResults ≤ 50, не больше 60 запросов.
const b = $input.first().json.body || {};
const calls = Array.isArray(b.calls) ? b.calls.slice(0, 60) : [];
const EP = { channels: ['part', 'id', 'forHandle', 'maxResults'], playlistItems: ['part', 'playlistId', 'maxResults', 'pageToken'], videos: ['part', 'id', 'maxResults'] };
const PARTS = ['snippet', 'statistics', 'contentDetails', 'liveStreamingDetails'];
// 26.12 (задача 88): ep reports — аналитика СВОЕГО канала (YouTube Analytics API, только чтение, квота отдельная): откуда приходят зрители.
// Канал — всегда свой (ids = channel==MINE), столбцы и фильтры — из белого списка, строк не больше 200. Денег и чужих каналов здесь нет.
const AN = { metrics: ['views', 'estimatedMinutesWatched', 'averageViewDuration', 'averageViewPercentage', 'subscribersGained'],
  dimensions: ['insightTrafficSourceDetail', 'insightTrafficSourceType', 'video', 'day', 'subscribedStatus'],
  filter: /^(video==[\w-]{11}(,[\w-]{11}){0,49}|insightTrafficSourceType==[A-Z_]{3,30}|subscribedStatus==(UN)?SUBSCRIBED)$/, sort: /^-?(views|estimatedMinutesWatched|day)$/ };
const report = (q) => {
  const list = (v, ok) => String(v || '').split(',').filter(x => ok.includes(x)).join(','), day = (v) => /^\d{4}-\d\d-\d\d$/.test(String(v || '')) ? String(v) : '';
  if (!day(q.startDate) || !day(q.endDate)) return '';
  const p = { ids: 'channel==MINE', startDate: day(q.startDate), endDate: day(q.endDate), metrics: list(q.metrics, AN.metrics) || 'views', dimensions: list(q.dimensions, AN.dimensions),
    filters: String(q.filters || '').split(';').filter(x => AN.filter.test(x)).join(';'), sort: AN.sort.test(String(q.sort || '')) ? String(q.sort) : '',
    maxResults: q.maxResults ? String(Math.min(200, Math.max(1, Number(q.maxResults) || 25))) : '' };
  return 'https://youtubeanalytics.googleapis.com/v2/reports?' + Object.entries(p).filter(([, v]) => v).map(([k, v]) => k + '=' + encodeURIComponent(v)).join('&');
};
const out = [];
for (const c of calls) {
  if (c && c.ep === 'reports') {
    const url = report(c.q || {});
    if (url) out.push({ json: { id: String(c.id || '').slice(0, 40), url } });
    continue;
  }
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
if (!out.length) throw new Error('Пустой запрос: нужны calls с ep channels, playlistItems, videos или reports');
return out;
