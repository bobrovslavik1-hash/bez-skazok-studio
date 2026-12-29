// К8 · нарезки из длинных (29.12, задача 97): ролики этого YouTube-канала за 45 дней пачками по 50 — столько отдаёт один запрос (1 единица квоты).
// Канал — «Без сказок» (вход пуст или Ayp26tMcBVjCtBBM). since / until — окно YouTube Analytics: от самой ранней нарезки пачки до вчера.
const CRED = ['', 'Ayp26tMcBVjCtBBM'];
const rows = $input.all().map(i => i.json).filter(r => r && r.video_id && CRED.includes(String(r.yt_cred || '')));
const day = d => d.toISOString().slice(0, 10);
const out = [];
for (let i = 0; i < rows.length; i += 50) {
  const part = rows.slice(i, i + 50), map = {};
  let first = Date.now();
  for (const r of part) {
    map[String(r.video_id)] = { episode_id: r.episode_id, item: r.item };
    const t = r.created_at ? new Date(r.created_at).getTime() : NaN;
    if (!isNaN(t) && t < first) first = t;
  }
  const until = Date.now() - 86400000;
  out.push({ json: { ids: part.map(r => String(r.video_id)).join(','), map, since: day(new Date(Math.min(first - 2 * 86400000, until))), until: day(new Date(until)) } });
}
return out;
