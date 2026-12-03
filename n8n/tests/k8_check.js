// Проверка кода К8 «Статистика YouTube» на подставных ответах YouTube (без n8n):
// node n8n/tests/k8_check.js — из корня репозитория.
const fs = require('fs');
const path = require('path');
const D = path.join(__dirname, '..');
const run = (file, $, $input, $json) => new Function('$', '$input', '$json', fs.readFileSync(path.join(D, file), 'utf8'))($, $input, $json);
const rows = [{ episode_id: 'news-20261130-2050-rs2n', youtube_id: 'GMg3hZg2xss', created_at: '2026-11-30T18:50:00.835Z' },
              { episode_id: 'news-x', youtube_id: 'AAA', created_at: '2026-12-02T10:00:00Z' }];
const ids = run('К8_Собрать_id.js', null, { all: () => rows.map(json => ({ json })) })[0].json;
console.log('ids', JSON.stringify(ids));
const data = { items: [{ id: 'GMg3hZg2xss', statistics: { viewCount: '30', likeCount: '1', commentCount: '0' } }, { id: 'AAA', statistics: { viewCount: '5' } }] };
const nodes = { 'Собрать id': ids, 'YouTube: статистика': data };
const $ = n => ({ first: () => ({ json: nodes[n] }) });
// 1) аналитика выключена
const err = { error: { message: 'Forbidden - perhaps check your credentials?', description: 'YouTube Analytics API has not been used in project 1 before or it is disabled.' } };
console.log('off', JSON.stringify(run('К8_В_формат_Студии.js', $, null, err)[0].json.items));
// 2) аналитика ответила
const ok = { kind: 'youtubeAnalytics#resultTable', columnHeaders: ['video', 'views', 'estimatedMinutesWatched', 'averageViewDuration', 'averageViewPercentage', 'subscribersGained', 'shares'].map(name => ({ name })),
  rows: [['GMg3hZg2xss', 28, 61, 131, 8.2, 2, 1]] };
console.log('on', JSON.stringify(run('К8_В_формат_Студии.js', $, null, ok)[0].json.items));
// 3) нет выпусков
console.log('empty', JSON.stringify(run('К8_Собрать_id.js', null, { all: () => [] })));
