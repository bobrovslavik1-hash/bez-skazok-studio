// Проверка «Итог проверки» (К5): два JSON подряд, мусор, «Кадр N» → номер вставки. Запуск: node n8n/tests/qc_parse_check.js
const fs = require('fs'), path = require('path');
const code = fs.readFileSync(path.join(__dirname, '..', 'К5_Итог_проверки.js'), 'utf8');
function run(text, inserts) {
  const plan = { episode_id: 'ep', edl: { inserts } };
  const $ = (n) => ({ first: () => ({ json: plan }), last: () => ({ json: { frames: [{ marker: '7' }, { marker: '9' }] } }) });
  const $input = { first: () => ({ json: { content: [{ type: 'text', text }] } }) };
  return new Function('$', '$input', code)($, $input)[0].json;
}
const ins = [{ marker: '27', kind: 'source_media' }, { marker: '39', kind: 'source_media' }, { marker: '101', kind: 'chapter' }];
let ok = true; const check = (c, w) => { console.log((c ? '✓ ' : '✗ ') + w); ok = ok && c; };
let r = run('{"bad":[{"marker":"вставка 39","why":"x"}]}\n\nУточнение: брака нет. Итоговый ответ:\n\n{"bad":[]}', ins);
check(r.qc_ok && r.bad.length === 0 && !r.fix, 'два JSON подряд (как 04.12) — берётся последний: замечаний нет, без пересборки');
r = run('{"bad":[{"marker":"вставка 39","why":"реклама"}]}', ins);
check(r.qc_ok && r.fix && r.edl.inserts.length === 2 && /Пересобираю/.test(r.note), 'одна плохая — убрана, пересборка с сообщением');
r = run('не json', ins); check(!r.qc_ok && !r.fix, 'мусор — проверка не сработала, без пересборки');
r = run('{"bad":[{"marker":"Кадр 2","why":"x"}]}', ins); check(r.bad[0].marker === '9', '«Кадр 2» → вставка 9');
console.log(ok ? 'ИТОГ: ВСЁ ОК' : 'ИТОГ: ЕСТЬ ОШИБКИ'); process.exit(ok ? 0 : 1);
