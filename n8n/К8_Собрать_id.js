// Видео одного YouTube-канала: канал «Без сказок» (новости и направления без своего канала). Канал выпуска — вход YouTube его направления (Студия → Подключения).
// Все id видео в один список + карта id видео -> id выпуска. Нет выпусков — тихо останавливаемся (подписчиков тоже не берём).
// since/until — окно для YouTube Analytics: от самого раннего выпуска (минус 2 дня) до вчера (данные аналитики приходят с задержкой).
const rows = $input.all().map(i => i.json).filter(r => r && r.youtube_id).filter(r => { const c = String(r.yt_cred || ''); return c === '' || c === 'Ayp26tMcBVjCtBBM'; }).slice(0, 50);
if (!rows.length) return [];
const map = {};
let first = null;
for (const r of rows) {
  map[String(r.youtube_id)] = r.episode_id;
  const t = r.created_at ? new Date(r.created_at) : null;
  if (t && !isNaN(t) && (!first || t < first)) first = t;
}
const day = d => d.toISOString().slice(0, 10);
const now = Date.now();
const until = new Date(now - 86400000);
let since = new Date((first ? first.getTime() : now) - 2 * 86400000);
if (since > until) since = until;
return [{ json: { ids: Object.keys(map).join(','), map, since: day(since), until: day(until), direction_id: 'news' } }];
