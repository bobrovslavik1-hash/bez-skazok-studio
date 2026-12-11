// Проверка кода К13 (node n8n/tests/k13_check.js): белый список запросов и сборка ответа.
const fs = require('fs'), path = require('path');
const dir = path.join(__dirname, '..');
const run = (file, input, nodes = {}) => new Function('$input', '$', fs.readFileSync(path.join(dir, file), 'utf8'))(
  { first: () => input[0], all: () => input }, n => ({ all: () => nodes[n] }));
let ok = 0; const t = (c, m) => { if (!c) { console.error('ПРОВАЛ:', m); process.exit(1); } ok++; };
const r = run('К13_Запрос.js', [{ json: { body: { calls: [
  { id: 'ch', ep: 'channels', q: { part: 'snippet,statistics,contentDetails,brandingSettings', forHandle: '@nakimaxim', maxResults: 1 } },
  { id: 'pl', ep: 'playlistItems', q: { part: 'contentDetails', playlistId: 'UUabc', maxResults: 500, pageToken: 'X', key: 'evil' } },
  { id: 'v', ep: 'videos', q: { part: 'snippet,statistics', id: 'a,b' } },
  { id: 's', ep: 'search', q: { q: 'x' } }, null] } } }]);
t(r.length === 3, 'search и пустое не пропускаем');
t(r[0].json.url.includes('forHandle=%40nakimaxim') && !r[0].json.url.includes('brandingSettings'), 'part из белого списка');
t(r[1].json.url.includes('maxResults=50') && !r[1].json.url.includes('key='), 'maxResults ≤ 50, чужие параметры отброшены');
t(r[2].json.url.startsWith('https://www.googleapis.com/youtube/v3/videos?') && r[2].json.url.includes('id=a%2Cb'), 'videos');
let threw = false; try { run('К13_Запрос.js', [{ json: { body: { calls: [{ ep: 'search' }] } } }]); } catch (e) { threw = true; }
t(threw, 'пустой запрос — ошибка');
const a = run('К13_Ответ.js', [{ json: { statusCode: 200, body: { items: [1] } } }, { json: { statusCode: 403, body: { error: { message: 'quota' } } } }],
  { 'Запрос': [{ json: { id: 'x' } }, { json: { id: 'y' } }] });
t(a[0].json.results.length === 2 && a[0].json.results[1].id === 'y' && a[0].json.results[1].status === 403, 'ответ по порядку с id');
console.log('К13: всё ок,', ok, 'проверок');
