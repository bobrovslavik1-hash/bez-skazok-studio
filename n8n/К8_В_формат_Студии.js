// Числа YouTube (канал «Без сказок» (новости и направления без своего канала)) -> формат Студии. Лайки/комментарии могут быть скрыты — тогда null (Студия оставит старое число).
// Аналитика (YouTube Analytics API): средний просмотр, % досмотра, время просмотра, подписки, репосты — в extra.
// Показы обложки и CTR — отдельным запросом (если YouTube их не отдаёт по API, просто нет чисел; причина — imp_err).
// Не ответила (API не включён, ошибка) — причина в extra.an_err, старые числа аналитики в Студии остаются.
// (07.12) + подписчики канала: {platform: 'youtube', direction_id, followers} — Студия пишет их в «Подписчики».
const base = $('Собрать id').first().json || {};
const map = base.map || {};
const num = x => (x === undefined || x === null || x === '') ? null : Number(x);
const vid = $('YouTube: статистика').first().json || {};
const errOf = r => { const e = (r && r.error) || {}; return String(e.description || e.message || 'нет ответа').slice(0, 300); };
const rowsOf = r => {
  const out = {};
  if (!r || r.error || !Array.isArray(r.columnHeaders)) return null;
  const cols = r.columnHeaders.map(c => c.name);
  for (const row of (r.rows || [])) {
    const o = {};
    cols.forEach((c, i) => { o[c] = row[i]; });
    if (o.video) out[String(o.video)] = o;
  }
  return out;
};
const anR = $('YouTube Analytics').first().json || {};
const imR = $('YouTube Analytics: показы').first().json || {};
const chR = $json || {};
const A = rowsOf(anR), M = rowsOf(imR);
const anErr = A ? null : errOf(anR);
const impErr = M ? null : errOf(imR);
const now = new Date().toISOString();
const items = (vid.items || []).map(v => {
  const s = v.statistics || {};
  const extra = { an_err: anErr, imp_err: impErr };
  const a = A && A[String(v.id)];
  if (a) Object.assign(extra, {
    an_views: num(a.views), watch_min: num(a.estimatedMinutesWatched), avg_s: num(a.averageViewDuration),
    avg_pct: num(a.averageViewPercentage), subs: num(a.subscribersGained), shares: num(a.shares), an_at: now
  });
  const m = M && M[String(v.id)];
  if (m) Object.assign(extra, { impr: num(m.videoThumbnailImpressions), ctr: num(m.videoThumbnailImpressionsClickRate), imp_at: now });
  return { episode_id: map[String(v.id)], platform: 'youtube', views: num(s.viewCount), likes: num(s.likeCount), comments: num(s.commentCount), extra };
}).filter(o => o.episode_id);
// подписчики канала (скрыты на канале — числа нет, старое остаётся)
const chs = ((chR.items || [])[0] || {}).statistics || {};
if (!chs.hiddenSubscriberCount && chs.subscriberCount !== undefined) items.push({ platform: 'youtube', direction_id: base.direction_id, followers: num(chs.subscriberCount) });
if (!items.length) return [];
return [{ json: { items } }];
