// К8 · нарезки из длинных (29.12, задача 97): YouTube → Студия, {kind: 'cut'} на каждую нарезку. Складывает studio/app/cuts.py.
// privacy — открыта ли нарезка (public / private / unlisted). Аналитика не ответила — без неё, прежние числа в Студии остаются.
// platform: 'cut' — чтобы Студия без cuts.py такую запись просто отбросила, а не приписала просмотры нарезки самому выпуску.
const packs = $('Нарезки: пачки').all(), vids = $('YouTube: нарезки').all(), ans = $input.all();
const num = x => (x === undefined || x === null || x === '') ? null : Number(x);
const rowsOf = r => {
  if (!r || r.error || !Array.isArray(r.columnHeaders)) return {};
  const cols = r.columnHeaders.map(c => c.name), out = {};
  for (const row of (r.rows || [])) { const o = {}; cols.forEach((c, i) => { o[c] = row[i]; }); if (o.video) out[String(o.video)] = o; }
  return out;
};
const items = [];
packs.forEach((p, i) => {
  const map = (p.json || {}).map || {}, an = rowsOf((ans[i] || {}).json);
  for (const v of (((vids[i] || {}).json || {}).items || [])) {
    const m = map[String(v.id)];
    if (!m) continue;
    const s = v.statistics || {}, sn = v.snippet || {}, a = an[String(v.id)];
    items.push({ kind: 'cut', platform: 'cut', video_id: String(v.id), episode_id: m.episode_id, item: m.item, title: sn.title || '', published_at: sn.publishedAt || null,
      privacy: (v.status || {}).privacyStatus || '', seconds: (v.contentDetails || {}).duration || null, views: num(s.viewCount), likes: num(s.likeCount), comments: num(s.commentCount),
      extra: a ? { an_views: num(a.views), watch_min: num(a.estimatedMinutesWatched), avg_s: num(a.averageViewDuration), avg_pct: num(a.averageViewPercentage), subs: num(a.subscribersGained), shares: num(a.shares) } : {} });
  }
});
return items.length ? [{ json: { items } }] : [];
