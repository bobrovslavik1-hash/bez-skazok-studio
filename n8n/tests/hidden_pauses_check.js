// Запинки внутри слова (14.12, задача 46, fx_hidden_pauses): К5 «Монтажный план» на записи 10.12 с подделанными местами,
// как их отдаёт AssemblyAI: (1) пауза 2,5 с спрятана внутри слова; (2) второй заход «A B C … A B C» спрятан внутри растянутого C;
// (3) «Главное, [тишина] главное» — второе слово на 0,1 с, а звук его внутри растянутого первого; (4) «говорит … / говорил …».
// node n8n/tests/hidden_pauses_check.js n8n/К5_Монтажный_план.js n8n/tests/data_2026-12-10.json.gz
const fs = require('fs'), zlib = require('zlib');
const [codeFile, dataFile] = process.argv.slice(2);
const D = JSON.parse(zlib.gunzipSync(fs.readFileSync(dataFile)).toString('utf8'));
const code = fs.readFileSync(codeFile, 'utf8');
let bad = 0;
const ok = (cond, msg) => { console.log((cond ? 'ок  ' : 'ОШИБКА ') + msg); if (!cond) bad++; };
// слова: [нач, кон, текст]; сдвиг всех слов после k на d мс
const W0 = D.words.map(w => w.slice());
const shiftFrom = (W, k, d) => { for (let i = k; i < W.length; i++) { W[i][0] += d; W[i][1] += d; } };
const isEnd = (t) => /[.!?…][»"]?$/.test(String(t).trim());
// ищем предложение из 5+ слов подряд без больших пауз (обычные слова, не растянутые) — место для подделки
function spot(from) {
  for (let i = from; i < W0.length - 8; i++) {
    if (!isEnd(W0[i - 1][2])) continue;
    const ws = W0.slice(i, i + 6);
    if (ws.some((w, j) => j < 5 && (isEnd(w[2]) || w[1] - w[0] > 700 || w[2].replace(/[^\p{L}]/gu, '').length < 3))) continue;
    if (ws.slice(1).some((w, j) => w[0] - ws[j][1] > 200)) continue;
    return i;
  }
  return -1;
}
const W = W0.map(w => w.slice()), SIL = [];
// (1) пауза внутри слова: слово p1+2 растягиваем на 2,5 с тишины после его звука
const p1 = spot(300); const a1 = W[p1 + 2][1];
W[p1 + 2][1] += 2500; shiftFrom(W, p1 + 3, 2500); SIL.push([a1 + 60, a1 + 2440]);
// (2) второй заход: после слова p2+2 — тишина 1,2 с и повтор p2..p2+2 (его длительность), всё внутри растянутого p2+2
const p2 = spot(p1 + 400); const rep = W[p2 + 2][1] - W[p2][0], a2 = W[p2 + 2][1];
W[p2 + 2][1] += 1200 + rep; shiftFrom(W, p2 + 3, 1200 + rep); SIL.push([a2 + 50, a2 + 1150]);
// (3) «Главное, [тишина] главное»: слово p3 растянуто на 2 с тишины + само слово ещё раз, следом то же слово на 0,1 с
const p3 = spot(p2 + 400); const d3 = W[p3][1] - W[p3][0], a3 = W[p3][1];
W[p3][1] += 2000 + d3; shiftFrom(W, p3 + 1, 2000 + d3 + 100);
W.splice(p3 + 1, 0, [W[p3][1], W[p3][1] + 100, W[p3][2].replace(/[,.]$/, '').toLowerCase()]); SIL.push([a3 + 50, a3 + 1950]);
// (4) «говорит ещё в сентябре, говорил ещё в сентябре»: 4 слова с другими окончаниями сразу следом
const p4 = spot(p3 + 400); const t4 = W.slice(p4, p4 + 4).map(w => w[2]), d4 = W[p4 + 4][0] - W[p4][0];
shiftFrom(W, p4 + 4, d4);
W.splice(p4 + 4, 0, ...t4.map((t, j) => [W[p4 + j][0] + d4, W[p4 + j][1] + d4, t.replace(/([а-яё])([,.]?)$/i, (m, c, p) => (c === 'а' ? 'ы' : 'а') + p)]));
function run(on, words, sil) {
  const dir = { id: 'news', name: 'Без сказок', fx_hidden_pauses: on ? 'TRUE' : 'FALSE' };
  const nodes = { 'Загрузить эпизод': [{ json: { id: 'replay', direction_id: 'news', script: D.script } }],
    'Расшифровка готова': [{ json: { words: words.map(([s, e, t]) => ({ text: t, start: s, end: e })) } }],
    'Звук для расшифровки': [{ json: Object.assign({ screen_share: 0.08 }, sil ? { silences: sil } : {}) }], 'Направления': [{ json: dir }] };
  const $ = (n) => ({ first: () => nodes[n][0], all: () => nodes[n] });
  const ins = D.script.inserts.map(i => ({ json: { marker: String(i.marker), kind: i.kind, path: '/x/ins_' + i.marker, status: 'ok', note: '', spec: {} } }));
  return new Function('$', '$input', 'Buffer', code)($, { all: () => ins }, Buffer)[0].json;
}
const kept = (o, a, b) => o.edl.keep.some(r => r.in_ms < b && r.out_ms > a);   // что-то из [a, b] осталось
const base0 = run(false, W0), base1 = run(true, W0);
ok(JSON.stringify(base0.edl.keep) === JSON.stringify(run(false, W0, SIL).edl.keep), 'выкл.: карта тишины ничего не меняет');
ok((base1.stats.hidden_cuts || []).length === 0 || base1.stats.hidden_cuts.every(h => h.kind !== 'второй заход'), 'вкл. без карты тишины: вторых заходов нет');
const off = run(false, W, SIL), on = run(true, W, SIL);
console.log('    вкл.: ' + (on.stats.hidden_cuts || []).map(h => h.kind + ' «' + h.text + '»').join('; '));
ok(kept(off, SIL[0][0] + 300, SIL[0][1] - 300) && !kept(on, SIL[0][0] + 300, SIL[0][1] - 300), '(1) пауза 2,5 с внутри слова: выкл. — осталась, вкл. — вырезана');
ok(kept(on, W[p1 + 2][0], W[p1 + 2][0] + 300), '(1) звук самого слова остался');
ok(!kept(on, W[p2][0] + 50, a2 + 1000) && kept(on, a2 + 1200, a2 + 1200 + rep), '(2) второй заход: первый заход и тишина вырезаны, второй остался');
ok(on.stats.hidden_cuts.some(h => h.kind === 'второй заход' && h.text.startsWith(W[p2][2])), '(2) в списке «второй заход» с начала фразы');
ok(!kept(on, W[p3][0] + 50, a3 + 1800) && kept(on, a3 + 2000, a3 + 2000 + d3), '(3) «X, [тишина] x»: первое слово и тишина вырезаны, второе осталось');
ok(!kept(on, W[p4][0] + 50, W[p4 + 4][0] - 100) && kept(on, W[p4 + 4][0], W[p4 + 7][1]), '(4) повтор с другими окончаниями: первый вырезан (вкл.)');
ok(kept(off, W[p4][0] + 50, W[p4 + 4][0] - 100), '(4) выкл.: повтор с другими окончаниями остаётся, как было');
process.exit(bad ? 1 : 0);
