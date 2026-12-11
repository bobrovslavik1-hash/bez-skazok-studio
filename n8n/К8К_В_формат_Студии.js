// К8-К: ответ commentThreads.list -> формат Студии (kind: comments). Ответ ролика и запрос идут по порядку: i-й ответ — i-й ролик.
// Свои комментарии (автор — канал ролика) помечаем own: тон им не ставим. Ошибка ролика (комментарии выключены, квота) — {error} в статус.
const src = $('__IDS__').all().map(i => i.json);
const out = [];
$input.all().forEach((it, i) => {
  const s = src[i] || {};
  const j = it.json || {};
  if (!s.episode_id) return;
  if (j.error || !Array.isArray(j.items)) {
    const msg = (j.error && (j.error.message || j.error.description || JSON.stringify(j.error))) || 'нет items';
    if (/disabled comments|commentsDisabled|could not be found/i.test(String(msg))) return;   // комментарии выключены / ролик удалён или скрыт — не ошибка
    out.push({ kind: 'comments', platform: 'youtube', episode_id: s.episode_id, video_id: s.video_id, error: String(msg).slice(0, 300) });
    return;
  }
  const items = [];
  const one = (c, parent, ch) => {
    const sn = (c && c.snippet) || {};
    const own = !!(ch && sn.authorChannelId && sn.authorChannelId.value === ch);
    items.push({ id: c.id, parent: parent || '', author: sn.authorDisplayName || '', own, text: sn.textOriginal || sn.textDisplay || '',
                 at: sn.publishedAt || null, likes: sn.likeCount ?? null });
  };
  for (const t of j.items) {
    const ts = t.snippet || {};
    const top = ts.topLevelComment;
    if (!top) continue;
    one(top, '', ts.channelId);
    items[items.length - 1].replies = ts.totalReplyCount ?? null;
    for (const r of ((t.replies || {}).comments || [])) one(r, top.id, ts.channelId);
  }
  out.push({ kind: 'comments', platform: 'youtube', episode_id: s.episode_id, video_id: s.video_id, items });
});
if (!out.length) return [];
return [{ json: { items: out } }];
