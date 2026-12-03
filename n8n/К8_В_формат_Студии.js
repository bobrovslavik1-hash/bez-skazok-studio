// Числа YouTube -> формат Студии. Лайки/комментарии могут быть скрыты — тогда null (Студия оставит старое число).
// Аналитика (YouTube Analytics API): средний просмотр, % досмотра, время просмотра, подписки, репосты — в extra.
// Не ответила (API не включён, ошибка) — причина в extra.an_err, старые числа аналитики в Студии остаются.
const base = $('Собрать id').first().json || {};
const map = base.map || {};
const num = x => (x === undefined || x === null || x === '') ? null : Number(x);
const vid = $('YouTube: статистика').first().json || {};
const an = $json || {};
const A = {};
let anErr = null;
if (an.error || !Array.isArray(an.columnHeaders)) {
  const e = an.error || {};
  anErr = String(e.description || e.message || 'аналитика не ответила').slice(0, 300);
} else {
  const cols = an.columnHeaders.map(c => c.name);
  for (const row of (an.rows || [])) {
    const o = {};
    cols.forEach((c, i) => { o[c] = row[i]; });
    if (o.video) A[String(o.video)] = o;
  }
}
const items = (vid.items || []).map(v => {
  const s = v.statistics || {};
  const a = A[String(v.id)];
  const extra = { an_err: anErr };
  if (a) Object.assign(extra, {
    an_views: num(a.views), watch_min: num(a.estimatedMinutesWatched), avg_s: num(a.averageViewDuration),
    avg_pct: num(a.averageViewPercentage), subs: num(a.subscribersGained), shares: num(a.shares), an_at: new Date().toISOString()
  });
  return { episode_id: map[String(v.id)], platform: 'youtube', views: num(s.viewCount), likes: num(s.likeCount), comments: num(s.commentCount), extra };
}).filter(o => o.episode_id);
if (!items.length) return [];
return [{ json: { items } }];
