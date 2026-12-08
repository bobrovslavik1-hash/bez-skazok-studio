// Проверка кода узлов «К8-Р · YouTube: CTR, удержание, трафик» (этап 3, 08.12): node n8n/tests/k8r_check.js
// Узлы берутся из копии процесса n8n/К8Р_YouTube_CTR_удержание.json; $input, $(…) и память процесса подменены.
const fs = require('fs'), path = require('path');
const g = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'К8Р_YouTube_CTR_удержание.json'), 'utf8'));
const node = n => g.nodes.find(x => x.name === n).parameters.jsCode;
let fails = 0;
const ok = (c, m) => { console.log((c ? 'ОК  ' : 'ОШИБКА ') + m); if (!c) fails++; };
const SD = {};
const run = (name, input, refs = {}) => {
  const $input = { all: () => input.map(j => ({ json: j })), first: () => ({ json: input[0] }) };
  const $ = n => ({ all: () => (refs[n] || []).map(j => ({ json: j })), first: () => ({ json: (refs[n] || [])[0] }) });
  const $getWorkflowStaticData = () => SD;
  return new Function('$', '$input', '$getWorkflowStaticData', node(name))($, $input, $getWorkflowStaticData).map(i => i.json);
};
const day = ms => new Date(ms).toISOString().slice(0, 10);
const now = Date.now();
const rows = [
  { episode_id: 'e1', video_id: 'V1', yt_cred: '', duration: 1059, created_at: new Date(now - 3 * 86400000).toISOString() },
  { episode_id: 'e2', video_id: 'V2', yt_cred: 'Ayp26tMcBVjCtBBM', duration: 900, created_at: new Date(now - 1 * 86400000).toISOString() },   // меньше 2 дней
  { episode_id: 'e3', video_id: 'V3', yt_cred: 'RrI6NYu65WD1L8nw', duration: 600, created_at: new Date(now - 5 * 86400000).toISOString() },
  { episode_id: 'e4', video_id: 'V4', yt_cred: '', duration: 600, created_at: new Date(now - 40 * 86400000).toISOString() },   // старше 31 дня
];
// 1. план: только свои ролики 2–31 дня, по 2 запроса (удержание, трафик); второй раз за день — ничего
let p = run('План: удержание и трафик', rows);
ok(p.length === 2 && p.every(x => x.video_id === 'V1') && p.map(x => x.kind).join() === 'retention,traffic', 'план «Без сказок»: V1, удержание и трафик');
ok(p[0].since === day(new Date(rows[0].created_at).getTime() - 86400000) && p[0].until === day(now - 86400000), 'окно: с дня до записи по вчера');
let pa = run('План: удержание и трафик (Автоматизация)', rows);
ok(pa.length === 2 && pa[0].video_id === 'V3', 'план «Автоматизации»: только её ролик');
// 2. ответы аналитики → Студия
const ret = { columnHeaders: [{ name: 'elapsedVideoTimeRatio' }, { name: 'audienceWatchRatio' }, { name: 'relativeRetentionPerformance' }],
  rows: [[0.01, 1.1, 0.5], [0.5, 0.3, 0.4], [1, 0.05, 0.3]] };
const trf = { columnHeaders: [{ name: 'insightTrafficSourceType' }, { name: 'views' }, { name: 'estimatedMinutesWatched' }],
  rows: [['SUBSCRIBER', 30, 100.5], ['RELATED_VIDEO', 50, 150]] };
let f = run('Удержание и трафик → Студия', [ret, trf], { 'План: удержание и трафик': p })[0].items;
ok(f.length === 3 && f[0].kind === 'retention' && f[0].curve.length === 3 && f[0].curve[1][1] === 0.3 && f[0].duration === 1059,
  'удержание: кривая и длина ролика');
ok(f[1].kind === 'traffic' && f[1].sources.RELATED_VIDEO[0] === 50, 'трафик: источники');
ok(f[2].kind === 'status' && f[2].ok && f[2].what === 'deep_news', 'статус: всё ответило');
ok(run('План: удержание и трафик', rows).length === 0, 'второй раз за день — не берём');
f = run('Удержание и трафик → Студия (Автоматизация)', [{ error: { message: 'Forbidden' } }, { rows: [] }], { 'План: удержание и трафик (Автоматизация)': pa })[0].items;
ok(f.length === 1 && f[0].kind === 'status' && !f[0].ok && /Forbidden/.test(f[0].error), 'ошибка аналитики → только статус с причиной');
// 3. CTR: задания
let w = run('CTR: что делать', [{ error: { message: 'Request had insufficient authentication scopes.' } }]);
ok(w[0].action === 'error' && /insufficient/.test(w[0].error), 'нет права на отчёты → ошибка в статус');
w = run('CTR: что делать', [{ error: { message: 'Forbidden - perhaps check your credentials?', description: 'Request had insufficient authentication scopes.' } }]);
ok(/^Request had insufficient/.test(w[0].error) && /Forbidden/.test(w[0].error), 'причина — из description (как отвечает n8n), потом общее сообщение');
let st = run('CTR: статус', w)[0].items[0];
ok(st.kind === 'status' && st.what === 'reach_news' && !st.ok && st.action === 'error', 'статус CTR для Студии');
w = run('CTR: что делать', [{}]);
ok(w[0].action === 'create', 'заданий нет → создать');
ok(run('CTR: создать?', w).length === 1 && run('CTR: отчёты?', w).length === 0, 'создать → только ветка «создать»');
w = run('CTR: что делать', [{ jobs: [{ id: 'J1', reportTypeId: 'channel_basic_a3' }, { id: 'J2', reportTypeId: 'channel_reach_basic_a1' }] }]);
ok(w[0].action === 'reports' && w[0].job_id === 'J2', 'задание есть → его отчёты');
// 4. CTR: новые отчёты и CSV
const reps = { reports: [{ id: 'R2', downloadUrl: 'u2', createTime: '2026-12-10T01:00:00Z', startTime: '2026-12-08T08:00:00Z' },
  { id: 'R1', downloadUrl: 'u1', createTime: '2026-12-09T01:00:00Z', startTime: '2026-12-07T08:00:00Z' }] };
let nr = run('CTR: новые отчёты', [reps]);
ok(nr.length === 2 && nr[0].report_id === 'R1', 'новые отчёты: старые первыми');
const csv1 = 'date,channel_id,video_id,video_thumbnail_impressions,video_thumbnail_impressions_ctr\n20261207,UC1,V1,800,0.05\n20261207,UC1,V9,100,0.02\n';
const csv2 = 'date,channel_id,video_id,video_thumbnail_impressions_ctr,video_thumbnail_impressions\n20261208,UC1,V1,6.0,1200\n';   // другой порядок, проценты
let cv = run('CTR: CSV → Студия', [{ data: csv1 }, { data: csv2 }], { 'CTR: новые отчёты': nr })[0].items;
const v1 = cv.filter(x => x.kind === 'reach' && x.video_id === 'V1');
ok(v1.length === 2 && v1[0].day === '2026-12-07' && v1[0].impressions === 800 && v1[0].ctr === 0.05, 'CSV: день, показы, CTR-доля');
ok(v1[1].day === '2026-12-08' && v1[1].ctr === 0.06 && v1[1].impressions === 1200, 'CSV: колонки по заголовку, проценты → доля');
ok(cv[cv.length - 1].kind === 'status' && cv[cv.length - 1].reports === 2, 'статус: 2 отчёта');
ok(run('CTR: новые отчёты', [reps]).length === 0, 'взятые отчёты второй раз не скачиваются');
cv = run('CTR: CSV → Студия', [{ error: { message: 'Not Found' } }], { 'CTR: новые отчёты': [{ report_id: 'R3' }] })[0].items;
ok(cv.length === 1 && !cv[0].ok && /R3/.test(cv[0].error), 'файл не скачался → статус с причиной, отчёт не помечен');
console.log(fails ? `\nОШИБОК: ${fails}` : '\nВСЁ ОК');
process.exit(fails ? 1 : 0);
