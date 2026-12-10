// Проверка кода К8-Б без n8n: node n8n/tests/k8b_check.js
const fs = require('fs'), path = require('path');
const dir = path.join(__dirname, '..');
const run = (file, ctx) => new Function('$input', '$', '$json', fs.readFileSync(path.join(dir, file), 'utf8'))(ctx.input, ctx.$, ctx.json);
let fails = 0;
const ok = (c, m) => { console.log((c ? 'ОК  ' : 'ОШИБКА ') + m); if (!c) fails++; };
const rows = [
  { episode_id: 'news-1', youtube_id: 'VID1', yt_cred: '', shorts: JSON.stringify({ s1: 'SH1', s2: 'SH2', s3: '' }) },
  { episode_id: 'news-2', youtube_id: 'VID2', yt_cred: 'Ayp26tMcBVjCtBBM', shorts: null },
  { episode_id: 'auto-1', youtube_id: 'VIDA', yt_cred: 'RrI6NYu65WD1L8nw', shorts: { s1: 'SHA' } },
];
const input = { all: () => rows.map(json => ({ json })) };
const news = run('К8Б_Собрать_id.js', { input })[0].json;
ok(news.ids === 'VID1,SH1,SH2,VID2', 'новости: выпуски и шортсы одним списком, пустой шортс пропущен, чужой канал не взят');
ok(news.map.SH2.platform === 'youtube_short' && news.map.SH2.item === 's2' && news.map.VID1.platform === 'youtube', 'карта: шортс с ключом, выпуск — youtube');
const auto = run('К8Б_Собрать_id_Автоматизация.js', { input })[0].json;
ok(auto.ids === 'VIDA,SHA', '«Автоматизация»: только свой канал');
ok(run('К8Б_Собрать_id.js', { input: { all: () => [] } }).length === 0, 'нет роликов моложе суток — тихо стоп');
const yt = { items: [
  { id: 'VID1', snippet: { publishedAt: '2026-12-10T15:00:00Z' }, statistics: { viewCount: '120', likeCount: '7', commentCount: '2' } },
  { id: 'SH1', snippet: { publishedAt: '2026-12-10T15:05:00Z' }, statistics: { viewCount: '900' } },
  { id: 'ZZZ', statistics: { viewCount: '1' } }] };
const out = run('К8Б_В_формат_Студии.js', { $: (n) => n !== 'Собрать id' ? null : ({ first: () => ({ json: news }) }), json: yt })[0].json.items;
ok(out.length === 2 && out[0].kind === 'early' && out[0].views === 120 && out[0].published_at === '2026-12-10T15:00:00Z', 'выпуск: kind early, числа, время публикации ролика');
ok(out[1].platform === 'youtube_short' && out[1].item === 's1' && out[1].likes === null, 'шортс: площадка youtube_short, скрытые лайки — null; чужой id отброшен');
ok(run('К8Б_В_формат_Студии.js', { $: (n) => n !== 'Собрать id' ? null : ({ first: () => ({ json: news }) }), json: { error: { message: 'quota' } } }).length === 0, 'ошибка YouTube — тихо стоп');
console.log(fails ? `\nИТОГ: ошибок ${fails}` : '\nИТОГ: всё ОК'); process.exit(fails ? 1 : 0);
