// Проверка кода К8-К на образцах ответа YouTube (без n8n): node n8n/tests/k8k_check.js
const fs = require('fs'), path = require('path');
const dir = path.join(__dirname, '..');
const g = JSON.parse(fs.readFileSync(path.join(dir, 'К8К_комментарии_YouTube.json'), 'utf8'));
let fails = 0;
const ok = (c, m) => { console.log((c ? 'ОК  ' : 'ОШИБКА ') + m); if (!c) fails++; };
const node = n => g.nodes.find(x => x.name === n);
const run = (code, input, named) => new Function('$input', '$', code)({ all: () => input.map(j => ({ json: j })) }, n => ({ all: () => (named[n] || []).map(j => ({ json: j })) }));
const rows = [{ episode_id: 'news-1', youtube_id: 'V1', yt_cred: '' }, { episode_id: 'news-2', youtube_id: 'V2', yt_cred: 'Ayp26tMcBVjCtBBM' },
  { episode_id: 'auto-1', youtube_id: 'A1', yt_cred: 'RrI6NYu65WD1L8nw' }, { episode_id: 'x', youtube_id: '', yt_cred: '' }];
const ids0 = run(node('Собрать id').parameters.jsCode, rows, {}).map(i => i.json);
const ids1 = run(node('Собрать id (Автоматизация)').parameters.jsCode, rows, {}).map(i => i.json);
ok(ids0.length === 2 && ids0[1].video_id === 'V2' && ids1.length === 1 && ids1[0].episode_id === 'auto-1', 'ролики по каналам');
const resp = [{ items: [{ id: 'T1', snippet: { channelId: 'UCME', totalReplyCount: 1, topLevelComment: { id: 'C1', snippet: { authorDisplayName: 'Иван',
    authorChannelId: { value: 'UCX' }, textOriginal: 'Спасибо за выпуск', publishedAt: '2026-12-10T10:00:00Z', likeCount: 3 } } },
  replies: { comments: [{ id: 'C1.r', snippet: { authorDisplayName: 'Без сказок', authorChannelId: { value: 'UCME' }, textOriginal: 'Спасибо!', publishedAt: '2026-12-10T11:00:00Z', likeCount: 0 } }] } }] },
  { error: { message: 'The video identified by the videoId parameter has disabled comments.' } }];
const out = run(node('В формат Студии').parameters.jsCode, resp, { 'Собрать id': ids0 });
const items = out[0].json.items;
ok(items.length === 1 && items[0].episode_id === 'news-1' && items[0].items.length === 2, 'комментарий и ответ; выключенные комментарии — не ошибка');
ok(items[0].items[0].replies === 1 && items[0].items[0].own === false && items[0].items[1].own === true && items[0].items[1].parent === 'C1', 'свой ответ канала помечен own');
const bad = run(node('В формат Студии').parameters.jsCode, [{ error: { message: 'quotaExceeded' } }], { 'Собрать id': ids0 });
ok(bad[0].json.items[0].error === 'quotaExceeded', 'ошибка квоты → error в Студию');
ok(run(node('В формат Студии').parameters.jsCode, [], { 'Собрать id': [] }).length === 0, 'нет роликов — тихо');
console.log(fails ? `ОШИБОК: ${fails}` : 'ВСЁ ОК'); process.exit(fails ? 1 : 0);
