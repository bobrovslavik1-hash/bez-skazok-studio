// Разбор речи К9 на настоящей записи 01.12 — без n8n и без сервера: монтаж К5 даёт edl.words и meta, К9 сравнивает с текстом.
// node n8n/tests/speech_check.js n8n/К9_Разбор_речи.js n8n/К5_Монтажный_план.js n8n/tests/data_2026-12-01.json.gz
// Два прогона: сценарий как был (мнение текстом) и он же с мнением тезисами (как пишет К3 с 03.12).
// Ждём: флаг «сказал девять, в сценарии десять» (настоящая оговорка на записи), «мой разбор» — в пропущенных.
const fs = require('fs'), zlib = require('zlib');
const [k9File, k5File, dataFile] = process.argv.slice(2);
const D = JSON.parse(zlib.gunzipSync(fs.readFileSync(dataFile)).toString('utf8'));
const plan = (script) => {
  const nodes = { 'Загрузить эпизод': [{ json: { id: 'r', direction_id: 'news', script } }], 'Расшифровка готова': [{ json: { words: D.words.map(([s, e, t]) => ({ text: t, start: s, end: e })) } }],
    'Звук для расшифровки': [{ json: { screen_share: 0.08 } }], 'Направления': [{ json: { id: 'news', name: 'Без сказок' } }] };
  const $ = (n) => ({ first: () => nodes[n][0], all: () => nodes[n] });
  const ins = script.inserts.map(i => ({ json: { marker: String(i.marker), kind: i.kind, path: '/x/' + i.marker, status: 'ok', note: '', spec: {} } }));
  const o = new Function('$', '$input', 'Buffer', fs.readFileSync(k5File, 'utf8'))($, { all: () => ins }, Buffer)[0].json;
  return { edl: o.edl, meta: Object.assign({ script_id: 's' }, JSON.parse(Buffer.from(o.meta_b64, 'base64').toString())) };
};
const S1 = JSON.parse(JSON.stringify(D.script));
S1.segments.forEach(sg => { const k = sg.text.indexOf('Мой разбор'); if (k < 0) return; const op = sg.text.slice(k).replace(/\s*\[\d+\]/g, ''); sg.text = sg.text.slice(0, k).trimEnd();
  sg.opinion = op.split(/(?<=[.!?…])\s+/).filter(x => x.split(/\s+/).length > 3).slice(0, 4).map(x => x.split(/\s+/).slice(0, 8).join(' ')); });
let ok = true;
for (const [name, script] of [['мнение текстом', D.script], ['мнение тезисами', S1]]) {
  const p = plan(script);
  const t0 = Date.now();
  const o = new Function('$input', 'Buffer', fs.readFileSync(k9File, 'utf8'))({ all: () => [{ json: { id: name, direction_id: 'news', script, edl: p.edl, meta: p.meta, created_at: '2026-12-01T15:22:00Z' } }] }, Buffer)[0].json;
  const r = JSON.parse(Buffer.from(o.row_b64, 'base64').toString());
  console.log(`\n== ${name} (${Date.now() - t0} мс)${r.error ? ' ОШИБКА: ' + r.error : ''}`);
  console.log(`точность фактов ${r.facts_pct}% · цифр ${r.numbers_total}: совпало ${r.numbers_ok}, флагов ${r.numbers_flags} · мнение ${r.opinion_sec} с, своих слов ${r.opinion_own_pct}% · дубли/мин ${r.retakes_per_min} · темп ${r.wpm}`);
  r.data.flags.forEach(f => console.log(`  ⚑ сказал «${f.said}», в сценарии «${f.script}»`));
  const F = r.data.fillers || {}, St = r.data.stumbles || {}, Sp = r.data.stops || {};
  console.log(`  паразиты: ${F.n} (${F.per_min}/мин) — ` + (F.top || []).slice(0, 6).map(x => x.w + ' ×' + x.n).join(' · '));
  console.log(`  запинки: ${St.n} — ` + (St.at || []).slice(0, 5).map(x => '«' + x.text + '»').join(' · '));
  console.log(`  остановки: ${Sp.n}, всего ${Sp.total_s} с, долгих (4+ с) ${Sp.long}; самые: ` + (Sp.top || []).slice().sort((a, b) => b.s - a.s).slice(0, 3).map(x => x.s + ' с перед «' + x.after + '»').join(' · '));
  if (!F.n || !(F.top || []).some(x => x.w === 'в принципе')) ok = false;   // на записи 01.12 «в принципе» — главный паразит
  if (r.data.version !== 3) ok = false;
  console.log('  добавляет сам:', r.data.added.slice(0, 8).map(x => x.p + ' ×' + x.n).join(' · ') || '—');
  console.log('  пропускает:', r.data.skipped.slice(0, 8).map(x => x.p + ' ×' + x.n).join(' · ') || '—');
  if (r.error || !r.data.flags.some(f => /девят/.test(f.said) && /десят/.test(f.script))) ok = false;
  if (name === 'мнение текстом' && !r.data.skipped.some(x => x.p === 'мой разбор')) ok = false;
}
console.log(ok ? '\n✓ оговорка «девять/десять» найдена, «мой разбор» — в пропущенных, паразиты и остановки посчитаны' : '\n✗ что-то не так');
