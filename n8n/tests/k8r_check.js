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
// 1. план: только свои ролики 2–31 дня, по 4 запроса (удержание, начали/бросили, удержание без рекламы — шаг 4, трафик); второй раз за день — ничего
let p = run('План: удержание и трафик', rows);
ok(p.length === 4 && p.every(x => x.video_id === 'V1') && p.map(x => x.kind).join() === 'retention,retention_sw,retention_org,traffic',
  'план «Без сказок»: V1 — удержание, начали/бросили, удержание без рекламы, трафик');
ok(p[1].metrics === 'startedWatching,stoppedWatching' && p[2].filter_more === ';audienceType==ORGANIC' && !p[0].filter_more, '(шаг 4) доп. запросы удержания');
const flt = g.nodes.filter(x => x.name.startsWith('Analytics: удержание')).map(x => x.parameters.queryParameters.parameters.find(q => q.name === 'filters').value);
ok(flt.length === 2 && flt.every(v => v === "=video=={{ $json.video_id }}{{ $json.filter_more || '' }}"), 'фильтр запроса: ролик + доп. условие');
ok(p[0].since === day(new Date(rows[0].created_at).getTime() - 86400000) && p[0].until === day(now - 86400000), 'окно: с дня до записи по вчера');
let pa = run('План: удержание и трафик (Автоматизация)', rows);
ok(pa.length === 4 && pa[0].video_id === 'V3', 'план «Автоматизации»: только её ролик');
// 2. ответы аналитики → Студия
const ret = { columnHeaders: [{ name: 'elapsedVideoTimeRatio' }, { name: 'audienceWatchRatio' }, { name: 'relativeRetentionPerformance' }],
  rows: [[0.01, 1.1, 0.5], [0.5, 0.3, 0.4], [1, 0.05, 0.3]] };
const trf = { columnHeaders: [{ name: 'insightTrafficSourceType' }, { name: 'views' }, { name: 'estimatedMinutesWatched' }],
  rows: [['SUBSCRIBER', 30, 100.5], ['RELATED_VIDEO', 50, 150]] };
const sw = { columnHeaders: [{ name: 'elapsedVideoTimeRatio' }, { name: 'startedWatching' }, { name: 'stoppedWatching' }],
  rows: [[0.01, 0.9, 0.05], [0.5, 0.01, 0.02], [1, 0, 0.3]] };
const org = { columnHeaders: ret.columnHeaders, rows: [[0.01, 1.0, 0.55], [0.5, 0.32, 0.45], [1, 0.06, 0.3]] };
let f = run('Удержание и трафик → Студия', [ret, sw, org, trf], { 'План: удержание и трафик': p })[0].items;
const fr = f.find(x => x.kind === 'retention');
ok(f.length === 3 && fr.curve.length === 3 && fr.curve[1][1] === 0.3 && fr.duration === 1059, 'удержание: кривая и длина ролика');
ok(fr.curve[1].length === 5 && fr.curve[1][3] === 0.01 && fr.curve[2][4] === 0.3 && fr.curve[0][2] === 0.5, '(шаг 4) точка: доля, смотрят, относительно, начали, бросили');
ok(fr.organic && fr.organic.length === 3 && fr.organic[1][1] === 0.32, '(шаг 4) кривая без рекламы');
ok(f.find(x => x.kind === 'traffic').sources.RELATED_VIDEO[0] === 50, 'трафик: источники');
ok(f[2].kind === 'status' && f[2].ok && f[2].what === 'deep_news', 'статус: всё ответило');
SD.deep_news = '';
f = run('Удержание и трафик → Студия', [ret, { error: { message: 'Unknown identifier (startedWatching)' } }, { error: { message: 'bad filter' } }, trf], { 'План: удержание и трафик': p })[0].items;
const st0 = f[f.length - 1];
const fr0 = f.find(x => x.kind === 'retention');
ok(f.length === 3 && fr0.curve[0].length === 3 && !fr0.organic && st0.ok && /доп\.: retention_sw/.test(st0.error),
  '(шаг 4) доп. запросы не ответили → основная кривая есть, статус ok с пометкой');
f = run('Удержание и трафик → Студия', [{ error: { message: 'Forbidden' } }, sw, org, trf], { 'План: удержание и трафик': p })[0].items;
ok(f.length === 2 && !f.some(x => x.kind === 'retention') && !f[1].ok, 'основная кривая не пришла → без удержания, статус с ошибкой');
f = run('Удержание и трафик → Студия', [ret, sw, org, trf], { 'План: удержание и трафик': p })[0].items;
ok(f[2].kind === 'status' && f[2].ok && f[2].what === 'deep_news', 'статус: всё ответило');
ok(run('План: удержание и трафик', rows).length === 0, 'второй раз за день — не берём');
f = run('Удержание и трафик → Студия (Автоматизация)', [{ error: { message: 'Forbidden' } }, { rows: [] }, { rows: [] }, { rows: [] }], { 'План: удержание и трафик (Автоматизация)': pa })[0].items;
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
// 5. (09.12) входы: CTR — «Google OAuth2 API» (право yt-analytics.readonly); у «Автоматизации» — своя ветка своим входом (когда вход есть)
const hasAuto = g.nodes.some(x => x.name === 'CTR: задания (Автоматизация)');
const http = g.nodes.filter(x => x.name.startsWith('CTR: ') && x.type === 'n8n-nodes-base.httpRequest');
ok(http.length === (hasAuto ? 8 : 4) && http.every(x => x.parameters.nodeCredentialType === 'googleOAuth2Api' && (x.credentials || {}).googleOAuth2Api),
  `CTR: ${http.length} запроса(ов) к YouTube — все входом «Google OAuth2 API»`);
if (hasAuto) {
  const cid = n => g.nodes.find(x => x.name === n).credentials.googleOAuth2Api.id;
  ok(cid('CTR: задания') !== cid('CTR: задания (Автоматизация)') && cid('CTR: скачать') === cid('CTR: задания'), 'у каждого канала свой вход');
  ok((g.connections['Каждый час (:20)'].main[0] || []).some(c => c.node === 'CTR: задания (Автоматизация)'), 'ветка «Автоматизации» запускается по расписанию');
  st = run('CTR: статус (Автоматизация)', [{ action: 'create' }])[0].items[0];
  ok(st.what === 'reach_auto' && st.ok, 'статус «Автоматизации» — reach_auto');
  ok(/noda reach/.test(g.nodes.find(x => x.name === 'CTR: создать задание (Автоматизация)').parameters.jsonBody), 'своё имя задания отчётов');
  const repsA = { reports: [{ id: 'R1', downloadUrl: 'u1', createTime: '2026-12-09T01:00:00Z', startTime: '2026-12-07T08:00:00Z' }] };
  nr = run('CTR: новые отчёты (Автоматизация)', [repsA]);
  ok(nr.length === 1, 'память отчётов у «Автоматизации» своя: R1 новостей не мешает');
  cv = run('CTR: CSV → Студия (Автоматизация)', [{ data: csv1 }], { 'CTR: новые отчёты (Автоматизация)': nr })[0].items;
  ok(cv[cv.length - 1].what === 'reach_auto' && cv[cv.length - 1].reports === 1 && SD.reach_done_auto && SD.reach_done_auto.R1 && SD.reach_done_news.R1,
    'CSV «Автоматизации» → статус reach_auto, отчёт помечен в её памяти');
  // вход вошёл не в тот канал: у канала задание отчётов с именем другого канала — ошибка в статус, ничего не создаём и не качаем
  w = run('CTR: что делать (Автоматизация)', [{ jobs: [{ id: 'JN', reportTypeId: 'channel_reach_basic_a1', name: 'bez-skazok reach' }] }]);
  ok(w[0].action === 'error' && /не в тот канал/.test(w[0].error), 'вход «Автоматизации» вошёл в канал новостей → ошибка «не в тот канал»');
  w = run('CTR: что делать (Автоматизация)', [{ jobs: [{ id: 'JA', reportTypeId: 'channel_reach_basic_a1', name: 'noda reach' }] }]);
  ok(w[0].action === 'reports' && w[0].job_id === 'JA', 'своё задание «Автоматизации» → отчёты');
} else console.log('—   ветки CTR «Автоматизации» в копии нет (ждёт свой вход) — её проверки пропущены');
w = run('CTR: что делать', [{ jobs: [{ id: 'JA', reportTypeId: 'channel_reach_basic_a1', name: 'noda reach' }] }]);
ok(w[0].action === 'error' && /не в тот канал/.test(w[0].error), 'вход новостей вошёл в канал «Автоматизации» → ошибка «не в тот канал»');
console.log(fails ? `\nОШИБОК: ${fails}` : '\nВСЁ ОК');
process.exit(fails ? 1 : 0);
