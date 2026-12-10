// К8-Б · ранние просмотры (10.12, «Аналитик» шаг 2): ролики одного YouTube-канала, вышедшие меньше суток назад, — выпуск и его шортсы.
// CRED — вход YouTube канала («Без сказок» — пусто или Ayp26tMcBVjCtBBM; «Автоматизация» — RrI6NYu65WD1L8nw). Нет роликов — тихо стоп.
// map: id ролика -> {episode_id, platform: youtube | youtube_short, item: ключ шортса}. До 50 id — один запрос videos.list (1 единица квоты).
const CRED = ['', 'Ayp26tMcBVjCtBBM'];
const rows = $input.all().map(i => i.json).filter(r => r && r.youtube_id && CRED.includes(String(r.yt_cred || '')));
const map = {};
for (const r of rows) {
  map[String(r.youtube_id)] = { episode_id: r.episode_id, platform: 'youtube', item: '' };
  let sh = r.shorts;
  if (typeof sh === 'string') { try { sh = JSON.parse(sh); } catch (e) { sh = null; } }
  for (const [k, v] of Object.entries(sh || {})) if (v) map[String(v)] = { episode_id: r.episode_id, platform: 'youtube_short', item: String(k) };
}
const ids = Object.keys(map).slice(0, 50);
if (!ids.length) return [];
return [{ json: { ids: ids.join(','), map } }];
