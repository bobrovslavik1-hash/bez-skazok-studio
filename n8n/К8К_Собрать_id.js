// К8-К · комментарии YouTube (11.12, «Аналитик» шаг 6): выпуски одного YouTube-канала за 14 дней у направлений с «Комментарии, Facebook
// и Threads подробно» (fx_comments). CRED — вход YouTube канала («Без сказок» — пусто или Ayp26tMcBVjCtBBM; «Автоматизация» — RrI6NYu65WD1L8nw).
// Один item на ролик: commentThreads.list — 1 единица квоты за 100 веток. Нет роликов — тихо стоп.
const CRED = __CRED__;
const rows = $input.all().map(i => i.json).filter(r => r && r.youtube_id && CRED.includes(String(r.yt_cred || '')));
return rows.slice(0, 30).map(r => ({ json: { episode_id: r.episode_id, video_id: String(r.youtube_id) } }));
