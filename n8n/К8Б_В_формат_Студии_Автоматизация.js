// К8-Б: числа YouTube -> формат Студии (kind: early). Возраст считает Студия по publishedAt ролика (snippet).
// Лайки и комментарии могут быть скрыты — тогда null. Ответ без items (ошибка входа, квота) — тихо стоп: К8 раз в час всё равно соберёт.
const base = $('Собрать id (Автоматизация)').first().json || {};
const map = base.map || {};
const num = x => (x === undefined || x === null || x === '') ? null : Number(x);
const items = (($json && $json.items) || []).map(v => {
  const m = map[String(v.id)];
  if (!m) return null;
  const s = v.statistics || {};
  return { kind: 'early', episode_id: m.episode_id, platform: m.platform, item: m.item, video_id: String(v.id),
           published_at: (v.snippet || {}).publishedAt || null, views: num(s.viewCount), likes: num(s.likeCount), comments: num(s.commentCount) };
}).filter(Boolean);
if (!items.length) return [];
return [{ json: { items } }];
