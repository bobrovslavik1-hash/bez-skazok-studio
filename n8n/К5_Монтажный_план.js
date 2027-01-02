// K5 · Монтажный план: сверка записи со сценарием → что вырезать, где ставить вставки, шортсы, субтитры, главы
const ep = $('Загрузить эпизод').first().json;
const tr = $('Расшифровка готова').first().json;            // ответ AssemblyAI
// готовые вставки из базы; 22.12 — по имени узла: перед этим узлом теперь «План (Python)», на входе — его ответ
const ins = (() => { let a = null; try { a = $('Вставки эпизода').all(); } catch (e) { a = null; } return Array.isArray(a) ? a : $input.all(); })()
  .map(i => i.json).filter(r => r && r.marker && r.status === 'ok' && r.path);
const script = typeof ep.script === 'string' ? JSON.parse(ep.script || '{}') : (ep.script || {});
// настройки направления (колонки таблицы; пусто = по умолчанию)
const dir = $('Направления').all().map(i => i.json).find(d => String(d.id) === String(ep.direction_id)) || {};
const flag = (v, def) => (v === undefined || v === null || v === '') ? def : String(v).toUpperCase() === 'TRUE';
// 22.12 (Главный план 10.3): тот же план считает сервер монтажа (worker/plan.py, узел «План (Python)») — этот код перенесён туда один
// к одному. Включён «План монтажа в коде» (fx_plan_py) — берём его; выключен — считаем здесь и сверяем (stats.plan_py); ответа нет или
// ошибка — тоже считаем здесь. Правишь правила плана — правь оба файла: совпадение проверяет worker/tests/plan_parity_test.py
const PY = (() => { try { const r = $('План (Python)').first().json; return r && typeof r === 'object' ? r : null; } catch (e) { return null; } })();
const PY_OK = !!(PY && PY.ok && PY.plan && PY.plan.edl && Array.isArray(PY.plan.edl.keep) && PY.plan.edl.keep.length && PY.plan.stats && PY.plan.meta);
// сбой был на этом самом узле, и К5 продолжает тот же выпуск — план сервера берём и при выключенном переключателе (второй раз упало бы так же)
const PY_ON = flag(dir.fx_plan_py, false) || (() => { try { return ($('Эпизод').first().json.resume || {}).step === 'Монтажный план'; } catch (e) { return false; } })();
if (PY_OK && PY_ON) {
  const p = PY.plan, e64 = (o) => Buffer.from(JSON.stringify(o), 'utf8').toString('base64');
  p.stats.plan_by = 'python ' + PY.version; p.meta.stats = p.stats;
  return [{ json: { episode_id: ep.id, edl: p.edl, chapters_text: p.chapters_text, stats: p.stats, edl_b64: e64(p.edl), meta_b64: e64(p.meta) } }];
}
const CUT_PAUSES = flag(dir.cut_pauses, true), CUT_RETAKES = flag(dir.cut_retakes, true);
const HOST_CAM = flag(dir.host_on_camera, true);
const FX = (k) => flag(dir[k], true);   // эффекты монтажа — переключатели у направления в Студии (fx_*)
const FXN = (k) => flag(dir[k], false);  // переключатели монтажа новостей v2 (03.12): без значения — выключено
let SCREEN = null;   // запись экрана (> 0.25) или камера (< 0.08): меряет сервер монтажа, когда готовит звук для расшифровки
try { const au = $('Звук для расшифровки').first().json; if (au && au.screen_share !== undefined && au.screen_share !== null) SCREEN = Number(au.screen_share); } catch (err) { SCREEN = null; }
const SPEEDUP = FX('fx_speedup') && CUT_PAUSES && SCREEN !== null && SCREEN > 0.25;
const PAUSE_MS = Number(dir.pause_cut_ms) || 700, KEEP_MS = Number(dir.pause_keep_ms) || 150;
const W = (tr.words || []).map(w => ({ t: w.text, s: w.start, e: w.end })).filter(w => w.t);
if (!W.length) throw new Error('В расшифровке нет слов — проверь запись');
const norm0 = (s) => String(s || '').toLowerCase().replace(/ё/g, 'е').replace(/[^\p{L}\p{N}\s]/gu, ' ').split(/\s+/).filter(Boolean);
// числа: в сценарии их пишут словами («тридцать пять процентов»), в расшифровке — цифрами («35%»). Приводим к одному виду:
// числительные (и порядковые) → цифры, составные — в одно число («трёхсот пятидесяти» = 350, «двадцать третьего» = 23,
// «две тысячи двадцать третьем» = 2023); «процент…», дробную часть («17,1» → 17, «пять с половиной» → 5) убираем.
// Длина массива сохраняется: поглощённые слова становятся '' — номера слов расшифровки не сдвигаются
const NUMW = (() => {
  const m = {}; const put = (v, ...ws) => ws.forEach(w => { m[w] = v; });
  put(0, 'ноль', 'нуля', 'нулю', 'нулем'); put(1, 'один', 'одна', 'одно', 'одного', 'одной', 'одному', 'одним', 'одном', 'одну');
  put(2, 'два', 'две', 'двух', 'двум', 'двумя'); put(3, 'три', 'трех', 'трем', 'тремя'); put(4, 'четыре', 'четырех', 'четырем', 'четырьмя');
  put(5, 'пять', 'пяти', 'пятью'); put(6, 'шесть', 'шести', 'шестью'); put(7, 'семь', 'семи'); put(8, 'восемь', 'восьми', 'восемью', 'восьмью');
  put(9, 'девять', 'девяти', 'девятью'); put(40, 'сорок', 'сорока'); put(90, 'девяносто', 'девяноста'); put(100, 'сто', 'ста');
  const T = ['одиннадцат', 'двенадцат', 'тринадцат', 'четырнадцат', 'пятнадцат', 'шестнадцат', 'семнадцат', 'восемнадцат', 'девятнадцат'];
  T.forEach((s, i) => put(11 + i, s + 'ь', s + 'и', s + 'ью')); ['десят', 'двадцат', 'тридцат'].forEach((s, i) => put([10, 20, 30][i], s + 'ь', s + 'и', s + 'ью'));
  [['пять', 'пяти', 50], ['шесть', 'шести', 60], ['семь', 'семи', 70], ['восемь', 'восьми', 80]].forEach(([a, b, v]) => put(v, a + 'десят', b + 'десяти', a.replace(/ь$/, '') + 'ьюдесятью'));
  put(80, 'восьмьюдесятью');
  [['двести', 'двухсот', 'двумстам', 'двумястами', 'двухстах', 200], ['триста', 'трехсот', 'тремстам', 'тремястами', 'трехстах', 300],
    ['четыреста', 'четырехсот', 'четыремстам', 'четырьмястами', 'четырехстах', 400]].forEach(a => put(a.pop(), ...a));
  [['пят', 500], ['шест', 600], ['сем', 700], ['восьм', 800], ['девят', 900]].forEach(([s, v]) => put(v, s.replace('восьм', 'восем') + 'ьсот', s + 'исот', s + 'истам', s.replace('восьм', 'восем') + 'ьюстами', s + 'истах'));
  return m;
})();
const ORDW = [[/^перв/, 1], [/^втор/, 2], [/^трет/, 3], [/^четверт/, 4], [/^пят/, 5], [/^шест/, 6], [/^седьм/, 7], [/^восьм/, 8], [/^девят/, 9], [/^десят/, 10],
  [/^одиннадцат/, 11], [/^двенадцат/, 12], [/^тринадцат/, 13], [/^четырнадцат/, 14], [/^пятнадцат/, 15], [/^шестнадцат/, 16], [/^семнадцат/, 17], [/^восемнадцат/, 18],
  [/^девятнадцат/, 19], [/^двадцат/, 20], [/^тридцат/, 30], [/^сороков/, 40], [/^пятидесят/, 50], [/^шестидесят/, 60], [/^семидесят/, 70], [/^восьмидесят/, 80], [/^девяност/, 90], [/^сот/, 100]];
const ORDEND = /(ый|ий|ой|ая|ья|ое|ье|ого|ьего|ому|ьему|ым|ьим|ом|ьем|ьей|ую|ью|ые|ьи|ых|ьих|ыми|ьими)$/;
const ordOf = (w) => { if (!ORDEND.test(w) || NUMW[w] !== undefined) return undefined; for (const [re, v] of ORDW) if (re.test(w)) { const rest = w.replace(re, ''); if (ORDEND.test(rest) && rest.replace(ORDEND, '').length <= 1) return v; } return undefined; };
const numOf = (w) => (NUMW[w] !== undefined ? { v: NUMW[w], ord: false } : (ordOf(w) !== undefined ? { v: ordOf(w), ord: true } : null));
const PCT = /^процент/;
function canonNums(toks) {
  const out = toks.slice();
  const small = (i) => { // число до тысячи из слов, начиная с i: [сотни] [десятки|11–19] [единицы]; порядковое — только последним
    let v = 0, j = i, last = Infinity;
    while (j < toks.length) {
      const n = numOf(toks[j]); if (!n) break;
      const cls = n.v >= 100 ? 100 : (n.v >= 20 ? 10 : (n.v >= 10 ? 5 : 1));
      if (n.v === 0 || cls >= last || (last === 5)) break;
      v += n.v; last = cls; j++;
      if (n.ord) break;
    }
    return j > i ? { v, j } : null;
  };
  for (let i = 0; i < toks.length; i++) {
    let r = small(i), isDigit = false;
    if (!r && /^\d+$/.test(toks[i])) { r = { v: Number(toks[i]), j: i + 1 }; isDigit = true; }
    if (!r) { if (PCT.test(toks[i])) out[i] = ''; continue; }
    let { v, j } = r;
    if (!isDigit && v < 10 && /^тысяч/.test(toks[j] || '')) { const r2 = small(j + 1); if (r2) { v = v * 1000 + r2.v; j = r2.j; } }   // «две тысячи двадцать третьем» = 2023
    if (toks[j] === 'целых') { j++; const r2 = small(j); if (r2) j = r2.j; if (/^(десят|сот|тысячн)/.test(toks[j] || '')) j++; }   // 17,1 → 17
    else if (toks[j] === 'с' && /^половин/.test(toks[j + 1] || '')) j += 2;   // «пять с половиной» → 5 (в расшифровке 5,5 → 5)
    out[i] = String(v); for (let k = i + 1; k < j; k++) out[k] = '';
    if (PCT.test(toks[j] || '')) { out[j] = ''; j++; }
    i = j - 1;
  }
  return out;
}
// переключатель у направления fx_smart_anchors («Вставки по смыслу речи»): выключен — как раньше (числа словами и цифрами — разные слова,
// надписи без найденной фразы пропускаются)
const SMART = FX('fx_smart_anchors');
const normN = (s) => canonNums(norm0(String(s || '').replace(/(\d)[.,]\d+/g, '$1'))).filter(Boolean);
const norm = SMART ? normN : norm0;
const WT0 = W.map(w => (norm0(w.t)[0] || ''));   // слова как есть — дубли ищем по ним, как раньше
const WT = SMART ? canonNums(W.map(w => (norm0(String(w.t).replace(/(\d)[.,]\d+/g, '$1'))[0] || ''))) : WT0;
// --- поиск фразы в расшифровке (по порядку слов, с допуском ошибок) ---
const lcs = (a, b) => { const m = a.length, n = b.length; const d = Array.from({ length: m + 1 }, () => new Array(n + 1).fill(0)); for (let i = 1; i <= m; i++) for (let j = 1; j <= n; j++) d[i][j] = a[i - 1] === b[j - 1] ? d[i - 1][j - 1] + 1 : Math.max(d[i - 1][j], d[i][j - 1]); return d[m][n]; };
function findAll(phrase, from, to, T = WT, nf = norm) {
  const A = nf(phrase).slice(-8); if (!A.length) return [];
  const thr = Math.max(Math.min(2, A.length), Math.ceil(A.length * 0.6));
  const res = []; const L = A.length + 2;
  for (let p = Math.max(0, from); p < Math.min(T.length, to); p++) {
    if (T[p] !== A[0] && T[p] !== A[1]) continue;
    const win = T.slice(p, p + L); const sc = lcs(A, win);
    if (sc >= thr) { let end = p; for (let k = 0; k < win.length; k++) if (A.includes(win[k])) end = p + k; res.push({ p, end, sc, len: A.length }); p = end; }
  }
  return res;
}
function findOne(phrase, from, look = 60, T = WT, nf = norm) {
  const all = findAll(phrase, from, T.length, T, nf); if (!all.length) return null;
  const first = all[0]; let pick = first;
  for (const m of all.slice(1)) { if (m.p - first.p <= look && m.sc >= first.sc) pick = m; else break; } // повтор фразы рядом = перезапись дубля, берём последний
  return { first, pick };
}
// нечёткий поиск (запасной): окончания слов и латиница ↔ кириллица («фронт» = «фронты», «ArcelorMittal» = «АрселорМиттал»)
const LAT = { a: 'а', b: 'б', c: 'к', d: 'д', e: 'е', f: 'ф', g: 'г', h: 'х', i: 'и', j: 'дж', k: 'к', l: 'л', m: 'м', n: 'н', o: 'о', p: 'п', q: 'к', r: 'р', s: 'с', t: 'т', u: 'у', v: 'в', w: 'в', x: 'кс', y: 'й', z: 'з' };
const lat2cyr = (w) => String(w).replace(/ee|ea/g, 'и').replace(/oo/g, 'у').replace(/sh/g, 'ш').replace(/ch/g, 'ч').replace(/th/g, 'т').replace(/ph/g, 'ф').replace(/c(?=[eiy])/g, 'с').replace(/[a-z]/g, c => LAT[c] || c);
const stem = (w) => lat2cyr(w).slice(0, 5);
const same = (a, b) => a === b || (a.length >= 4 && b.length >= 4 && (a.startsWith(b) || b.startsWith(a)));
const lcsF = (a, b) => { const m = a.length, n = b.length; const d = Array.from({ length: m + 1 }, () => new Array(n + 1).fill(0)); for (let i = 1; i <= m; i++) for (let j = 1; j <= n; j++) d[i][j] = same(a[i - 1], b[j - 1]) ? d[i - 1][j - 1] + 1 : Math.max(d[i - 1][j], d[i][j - 1]); return d[m][n]; };
const sameL = (a, b) => same(a, b) || (a.length >= 5 && b.length >= 5 && a.slice(0, 4) === b.slice(0, 4));   // «сходятся» ≈ «сходится»
const lcsL = (a, b) => { const m = a.length, n = b.length; const d = Array.from({ length: m + 1 }, () => new Array(n + 1).fill(0)); for (let i = 1; i <= m; i++) for (let j = 1; j <= n; j++) d[i][j] = sameL(a[i - 1], b[j - 1]) ? d[i - 1][j - 1] + 1 : Math.max(d[i - 1][j], d[i][j - 1]); return d[m][n]; };
const WS = WT.map(stem);
function findFuzzyAll(phrase, from, strictFirst, until) {
  const A = norm(phrase).slice(0, 8).map(stem); if (A.length < 2) return [];
  const thr = Math.max(2, Math.ceil(A.length * 0.6)); const L = A.length + 3; const res = [];
  for (let p = Math.max(0, from); p < Math.min(WS.length, until || WS.length); p++) {
    if (!same(WS[p], A[0]) && (strictFirst || !same(WS[p], A[1]))) continue;
    const win = WS.slice(p, p + L); const sc = lcsF(A, win);
    if (sc >= thr) { let end = p; for (let k = 0; k < win.length; k++) if (A.some(x => same(x, win[k]))) end = p + k; res.push({ p, end, sc, len: A.length }); p = end; }
  }
  return res;
}
const findFuzzy = (phrase, from, strictFirst, until) => findFuzzyAll(phrase, from, strictFirst, until)[0] || null;
// --- вырезаем: дубли (перечитанные фразы) и длинные паузы ---
const cuts = [], retakes = [], pauses = [];   // дубли и паузы отдельно: паузы на записи экрана можно ускорить
const segs = Array.isArray(script.segments) ? script.segments : [];
const sentences = [];
for (const sg of segs) for (const s of String(sg.text || '').replace(/\s*\[\d+\]/g, '').split(/(?<=[.!?…])\s+/)) if (norm0(s).length >= 3) sentences.push(s);
let cur = 0;
// 10.12 перечитка до 5 предложений назад (fx_retake_window, без значения — включено; выключено — как было ниже).
// Было: начало фразы (4 слова) сравнивалось буква в букву и только в 80 словах — «Kyiv Independent со ссылкой» (латиница)
// и «Киев Индепендентса. Ссылка…» не совпали, оба дубля остались. Теперь слова сравниваются по ключу (латиница → кириллица,
// гласные свёрнуты, первые 5 букв), окно — до 250 слов и 120 с. Повтор начала предложения считается дублем, только если
// дальше идёт то же предложение (продолжение похоже) и это не начало соседнего предложения сценария. Вырезается всё от первого
// прочтения до последнего (обрывки и посторонние слова между ними тоже), остаётся последний дубль.
const RETAKE_WIN = FX('fx_retake_window');
const rkey = (w) => { const x = lat2cyr(String(w || '')).replace(/[йиыеэяю]/g, 'и').replace(/[оа]/g, 'а').replace(/ь|ъ/g, ''); return x.length <= 3 ? x : x.slice(0, 5); };
const TK = WT.map(w => w ? rkey(w) : '');   // числа словами и цифрами — одно (как у вставок)
const sentKeys = sentences.map(s => norm(s).map(rkey).filter(Boolean));
// весь текст сценария ключами подряд: то, что повторяется в самом тексте («…по линии фронта. Линия фронта…»), — не дубль (22.12)
const SEQ = ' ' + segs.map(sg => norm(String(sg.text || '').replace(/\[\d+\]/g, ' ')).map(rkey).filter(Boolean).join(' ')).filter(Boolean).join(' ') + ' ';
const inScript = (keys, times = 1) => { const x = ' ' + keys.filter(Boolean).join(' ') + ' '; if (x.length <= 2) return false; let n = 0, at = SEQ.indexOf(x); while (at >= 0 && n < times) { n++; at = SEQ.indexOf(x, at + 1); } return n >= times; };
function startsOf(A, from, to) {   // где в записи начинается предложение (первые 6 ключей, 60% по порядку, 2+ слова не короче 3 букв)
  const a = A.slice(0, 6); if (a.length < 4) return [];
  const thr = Math.max(3, Math.ceil(a.length * 0.6)); const L = a.length + 2; const res = [];
  for (let p = Math.max(0, from); p < Math.min(TK.length, to); p++) {
    if (!TK[p] || (TK[p] !== a[0] && TK[p] !== a[1])) continue;
    const j0 = TK[p] === a[0] ? 1 : 2;   // начало привязано: следующее слово фразы — в ближайших 3 словах записи
    if (!TK.slice(p + 1, p + 4).some(x => x === a[j0] || x === a[j0 + 1])) continue;
    const win = TK.slice(p, p + L); const sc = lcs(a, win);
    if (sc < thr) continue;
    if (a.filter(k => k.length >= 3 && win.includes(k)).length < 2) continue;
    const last = res[res.length - 1];   // одно прочтение — одна находка: «то же начало со второго слова» не считаем
    if (last && (p - last.p <= 1 || (p - last.p <= 4 && TK[p] !== a[0]))) continue;   // заново — с первого слова, или не ближе 5 слов
    res.push({ p, sc });
  }
  return res;
}
const contSc = (A, p) => { const a = A.slice(0, 12); return a.length ? lcs(a, TK.slice(p, p + a.length + 3)) / a.length : 0; };   // насколько дальше то же предложение
// 18.12 ДУБЛИ ПО СЦЕНАРИЮ (Главный план 5, переключатель fx_script_align «Дубли по сценарию», без значения — выключено).
// Вся речь выстраивается напротив сценария слово в слово (Витерби), но ведущему можно ВЕРНУТЬСЯ назад (до 80 слов сценария) —
// это и есть дубль: начал фразу, сбился, прочитал заново. Решает сам текст сценария, а не похожесть начал предложений.
// Вырез — от начала брошенной попытки до начала новой («последний полный дубль»; обрывки — тоже в вырез). Возврат засчитывается,
// только если после него ведущий действительно читает сценарий (3+ слова из 5 совпали) и в брошенной попытке было слово того же
// места. Уверенно — вырез (в нарезку «вырезал дубль»); неуверенно — не режем, а кладём в нарезку «похоже на дубль». Мнение своими
// словами в сценарии текстом не записано — там возврату не за что зацепиться. Не вышло (слишком длинно, ошибка) — как раньше (fx_retake_window).
const SALIGN = FXN('fx_script_align');
const saFound = [], saDoubt = [];
const SA = (() => {
  if (!SALIGN) return null;
  try {
    // слова сценария по порядку: заголовок сюжета (ведущий часто читает его вслух — пропустить его почти бесплатно) и предложения
    const S = [], sOf = [], GSk = [], segAt = []; let si = 0;
    for (const sg of segs) {
      segAt.push(S.length);
      for (const k of norm(String(sg.heading || '')).map(rkey).filter(Boolean)) { S.push(k); sOf.push(-1); GSk.push(-0.15); }
      for (const st of String(sg.text || '').replace(/\s*\[\d+\]/g, '').split(/(?<=[.!?…])\s+/)) {
        if (norm0(st).length < 3) continue;
        for (const k of (sentKeys[si] || [])) { S.push(k); sOf.push(si); GSk.push(-1); }
        si++;
      }
    }
    const P = []; for (let p = 0; p < TK.length; p++) if (TK[p]) P.push(p);
    const n = S.length, m = P.length; if (n < 20 || !m || n * m > 30e6) return null;
    const BACK = 80, GJ = -6, GT = -0.6, W1 = n + 1;
    const sc = (j, i) => (S[j] === TK[P[i]] ? (S[j].length >= 3 ? 3 : 1) : -2);
    const bt = new Uint8Array((m + 1) * W1);   // 0 — слово речи = слово сценария, 1 — слово сценария пропущено, 2 — лишнее слово речи, 3+k — возврат на k слов
    let prev = new Float64Array(W1), row = new Float64Array(W1);
    const JV = new Float64Array(W1), JK = new Uint8Array(W1), dq = new Int32Array(W1 + 1);
    for (let j = 1; j <= n; j++) { prev[j] = prev[j - 1] + GSk[j - 1]; bt[j] = 1; }
    for (let i = 1; i <= m; i++) {
      // лучший «откуда вернуться» для каждого места j': максимум prev[j'+1 .. j'+BACK] (скользящее окно справа налево)
      let h = 0, t = 0;
      for (let j = n; j >= 0; j--) {
        const add = j + 1; if (add <= n) { while (t > h && prev[dq[t - 1]] <= prev[add]) t--; dq[t++] = add; }
        while (t > h && dq[h] > j + BACK) h++;
        if (t > h) { JV[j] = prev[dq[h]] + GJ; JK[j] = dq[h] - j; } else { JV[j] = -1e18; JK[j] = 0; }
      }
      const base = i * W1;
      row[0] = prev[0] + GT; bt[base] = 2;
      for (let j = 1; j <= n; j++) {
        const s1 = sc(j - 1, i - 1);
        let best = prev[j - 1] + s1, b = 0;
        const u = prev[j] + GT; if (u > best) { best = u; b = 2; }
        const l = row[j - 1] + GSk[j - 1]; if (l > best) { best = l; b = 1; }
        if (s1 > 0 && JK[j - 1]) { const jp = JV[j - 1] + s1; if (jp > best) { best = jp; b = 3 + JK[j - 1]; } }
        row[j] = best; bt[base + j] = b;
      }
      const tmp = prev; prev = row; row = tmp;
    }
    const tailS = new Float64Array(W1); for (let q = n - 1; q >= 0; q--) tailS[q] = tailS[q + 1] + GSk[q];
    let j = 0, bv = -1e18; for (let q = 0; q <= n; q++) { const v = prev[q] + tailS[q]; if (v > bv) { bv = v; j = q; } }
    const pos = new Int32Array(m).fill(-1), jumps = [];   // слово речи → слово сценария; возвраты: [номер слова речи, куда, откуда]
    const posAny = new Int32Array(m).fill(-1);   // то же, но и с несовпавшим словом на месте слова сценария (оговорка «мою / свою»)
    for (let i = m; i > 0 || j > 0;) {
      const b = i > 0 ? bt[i * W1 + j] : 1;
      if (i === 0) { j--; continue; }
      if (b === 0) { posAny[i - 1] = j - 1; if (sc(j - 1, i - 1) > 0) pos[i - 1] = j - 1; i--; j--; }
      else if (b === 1) j--;
      else if (b === 2) i--;
      else { pos[i - 1] = posAny[i - 1] = j - 1; jumps.push([i - 1, j - 1, j - 1 + (b - 3)]); i--; j += (b - 3) - 1; }
    }
    jumps.reverse();
    const lastAt = new Int32Array(n).fill(-1);   // слово сценария → где в записи оно прочитано последний раз (номер слова W)
    for (let q = 0; q < m; q++) if (pos[q] >= 0) lastAt[pos[q]] = P[q];
    const content = (i) => pos[i] >= 0 && S[pos[i]].length >= 3;
    const big = (i) => String(TK[P[i]]).length >= 3;   // значимое слово речи (не «и», «в», «на»)
    for (const [i, to] of jumps) {
      // начало брошенной попытки: идём назад по словам, совпавшим со сценарием не раньше места возврата; 5 значимых слов подряд
      // без совпадения (свои слова, мнение) или совпадение раньше места возврата — попытка началась после них
      let a = i, hit = 0, miss = 0;
      for (let q = i - 1; q >= 0; q--) {
        if (pos[q] >= 0 && pos[q] < to) break;
        if (content(q)) { a = q; hit++; miss = 0; } else if (big(q) && ++miss >= 5) break;
        if (W[P[i]].s - W[P[q]].s > 90000) break;
      }
      let bigN = 0, lo = 1e9, hi = -1, qa = -1, qb = -1; const cov = new Set();
      for (let q = a; q < i; q++) { if (big(q)) bigN++; if (posAny[q] >= to) { cov.add(posAny[q]); lo = Math.min(lo, posAny[q]); hi = Math.max(hi, posAny[q]); if (qa < 0) qa = q; qb = q; } }
      let swaps = 0; for (let q = qa + 1; q < qb; q++) if (posAny[q] < 0) swaps++;   // оговорка («мою» вместо «свою») — слово на месте слова, не пропуск
      // брошенная попытка идёт по сценарию подряд: «может закончиться, а может и НЕ закончиться» — это не дубль (в первом
      // заходе пропущены слова сценария), «Министр финансов предложил поднять… Министр финансов…» — дубль
      const gaps = hi >= lo ? Math.max(0, (hi - lo + 1) - cov.size - swaps) : 0;
      // повтор читается по сценарию ровно: «война может закончиться, а может И НЕ закончиться» (17.12, свои слова внутри повтора) —
      // не дубль; слово-паразит в длинном повторе допустимо
      let extra = 0; for (let q = i, k = 0; q < m && k < 40; q++, k++) { if (posAny[q] > hi) break; if (posAny[q] < 0) extra++; }
      let next = 0, seen = 0;   // после возврата ведущий читает сценарий: из 5 слов речи 3+ совпали (значимые)
      for (let q = i; q < m && seen < 5; q++) { seen++; if (content(q)) next++; }
      const from = W[P[a]].s, till = W[P[i]].s, sec = (till - from) / 1000;
      if (a >= i || sec <= 0.25 || sec > 60) continue;
      const dense = bigN ? hit / bigN : 0;   // брошенная попытка — это сценарий (а не свои слова, случайно совпавшие)
      const item = { from, till, p0: P[a], p1: P[i], si: sOf[to], conf: Math.min(1, (next / 5) * 0.5 + Math.min(1, dense) * 0.5) };
      (next >= 3 && hit >= 1 && dense >= 0.6 && sec <= 30 && gaps <= (hi - lo >= 10 ? 1 : 0) && extra <= (hi - to >= 5 ? 1 : 0) ? saFound : saDoubt).push(item);
    }
    // начало сюжета по выравниванию: самое раннее из последних прочтений первых 12 слов сюжета (заголовок или первая фраза)
    const segStart = segAt.map((a, k) => { const b = Math.min(k + 1 < segAt.length ? segAt[k + 1] : n, a + 12); let best = -1;
      for (let q = a; q < b; q++) if (lastAt[q] >= 0 && (best < 0 || lastAt[q] < best)) best = lastAt[q]; return best; });
    return { n, m, jumps: jumps.length, segStart };
  } catch (e) { return null; }
})();
// 22.12: брошенная попытка должна начинаться как само предложение. «…вышли бы Зеленский и Залужный. И вот тут не сходится» — общее только «и»:
// это конец прошлой фразы, а не дубль. С 10.12 так пропадали 2–3 конца фразы за выпуск («и Залужный», «в скандал», «на остановке»). Вырез
// начинается с первого места, которое похоже на настоящую попытку; нет такого — не режем (вернём место повтора). Не попытка:
//  • те же слова стоят в сценарии в конце прошлого предложения («…по линии фронта. Линия фронта не застыла»);
//  • первое значимое слово (не число — их распознаватель путает) — не из начала предложения («в Германии. В следующем году»);
//  • из первых четырёх значимых слов совпало мало: до 6 слов — больше половины, длиннее (внутри бывают чужие слова) — половина;
//    два первых подряд те же, что у предложения («Коротко о вчерашнем. Верхняя Салда. Коротко о вчерашнем…») — попытка в любом случае;
//  • начато со второго слова предложения, а повтор — с первого («Главное за сегодня»): только длинная попытка, совпавшая на 80%.
function tryStart(i, A, all, fp, pp, cur) {
  const num = (k) => /^[0-9]+$/.test(k), big = (k) => k.length >= 3 || num(k), lead = A.filter(big).slice(0, 2);
  for (const x of all) {
    let p = x.p;
    if (p < fp) continue;
    if (p >= pp) break;
    if (A.length > 1 && p > 0 && TK[p] === A[1] && TK[p - 1] === A[0]) {
      if (p <= cur) continue;   // это чтение прошлого предложения, оно начинается так же («По данным Генштаба, за сутки… По данным Генштаба, за неделю…»)
      p--;                      // оборвался так рано, что поиск взял второе слово
    }
    const R = TK.slice(p, pp).filter(Boolean), words = R.filter(big);
    if (!words.length) return p;   // одни предлоги: «В… в Харькове»
    if (R.length <= 6 && i > 0) { const tail = sentKeys[i - 1].slice(-(R.length + 1)); if (words.every(k => tail.includes(k))) continue; }
    if (lead.length === 2 && words.length >= 2 && words[0] === lead[0] && words[1] === lead[1]) return p;
    const w0 = words.find(k => !num(k));
    if (w0 !== undefined && !A.slice(0, 5).includes(w0)) continue;
    const head = words.slice(0, 4), zone = A.slice(0, Math.max(8, R.length + 4)), r = head.filter(k => zone.includes(k)).length / head.length;
    if (TK[p] !== A[0] && TK[pp] === A[0] && (R.length < 4 || r < 0.8)) continue;
    if (r > 0.5 || (R.length > 6 && r >= 0.5)) return p;
  }
  return pp;
}
if (RETAKE_WIN) {
  for (let i = 0; i < sentences.length; i++) {
    const A = sentKeys[i]; let all = startsOf(A, cur, cur + 400);   // сначала рядом (до 400 слов), дальше — только уверенное совпадение
    if (!all.length) { all = startsOf(A, cur + 400, TK.length); const f = all.findIndex(x => contSc(A, x.p) >= 0.7); all = f < 0 ? [] : all.slice(f); }
    if (!all.length) continue;
    let first = all[0]; let pick = first;
    for (const m of all.slice(1)) {
      if (m.p - first.p > 250 || W[m.p].s - W[first.p].s > 120000) break;
      if (m.sc < first.sc - 1 || contSc(A, m.p) < 0.6) continue;
      // не начало соседнего предложения сценария (одинаково начинающиеся фразы: «По данным Генштаба…»)
      let other = false;
      for (let k = i + 1; k <= Math.min(sentences.length - 1, i + 8); k++) if (contSc(sentKeys[k], m.p) > contSc(A, m.p) + 0.05) { other = true; break; }
      if (other) continue;
      // между дублями ведущий не ушёл дальше чем на 6 предложений вперёд (иначе это не перечитка)
      let far = false;
      for (let k = i + 7; k <= Math.min(sentences.length - 1, i + 14); k++) if (startsOf(sentKeys[k], first.p + 1, m.p).some(x => contSc(sentKeys[k], x.p) >= 0.7)) { far = true; break; }
      if (far) break;
      pick = m;
    }
    if (pick.p > first.p) first = { p: tryStart(i, A, all, first.p, pick.p, cur) };
    let cs = first.p;   // дубль начат не с первого слова («Киев назвал мою цену… назвал свою цену») — первое слово оставляем
    if (TK[pick.p] !== A[0]) for (let q = first.p; q < Math.min(pick.p, first.p + 4); q++) if (TK[q] === TK[pick.p]) { cs = q; break; }
    if (CUT_RETAKES && pick.p > cs) { cuts.push([cs > first.p ? Math.max(W[cs].s - 120, W[cs - 1].e) : W[cs].s - 120, W[pick.p].s - 120]); retakes.push(cuts[cuts.length - 1]); }
    cur = pick.p + 1;
  }
} else for (const s of sentences) {
  const startPhrase = norm0(s).slice(0, 4).join(' ');
  const r = findOne(startPhrase, cur, 80, WT0, norm0);
  if (!r) continue;
  if (CUT_RETAKES && r.pick.p > r.first.p) { cuts.push([W[r.first.p].s - 120, W[r.pick.p].s - 120]); retakes.push(cuts[cuts.length - 1]); }
  cur = r.pick.p + 1;
}
// дубли по сценарию дополняют прежние: всё, что нашёл прежний поиск, остаётся; новое — только там, где прежний ничего не вырезал
if (SA) {
  const hitOld = (a, b) => retakes.some(([x, y]) => x < b - 200 && y > a + 200);
  for (let k = saFound.length - 1; k >= 0; k--) if (hitOld(saFound[k].from, saFound[k].till)) saFound.splice(k, 1);
  for (let k = saDoubt.length - 1; k >= 0; k--) if (hitOld(saDoubt[k].from, saDoubt[k].till) || saFound.some(r => r.from < saDoubt[k].till && r.till > saDoubt[k].from)) saDoubt.splice(k, 1);
  if (CUT_RETAKES) for (const r of saFound) { const c = [Math.max(r.from - 120, r.p0 > 0 ? W[r.p0 - 1].e : 0), r.till - 120]; cuts.push(c); retakes.push(c); }
}
// --- повторы вне сценария (04.12, разбор выпуска Алексом): «перед этим наступлением, перед этим наступлением» и брошенное начало
// «И, знаете, люди… И знаете, люди…». Сверка со сценарием их не видит: оговорка внутри фразы, свои слова, мнение. Оставляем последнюю попытку.
// Переключатель — тот же «Резать дубли» (cut_retakes).
const repeats = [];
const HIDDEN = FXN('fx_hidden_pauses');   // 14.12: запинки внутри слова по звуку + повторы по ключам (ниже)
if (CUT_RETAKES) {
  const T = WT0, isWord = (x) => !!x && x.length >= 4;
  const startOk = (i) => i === 0 || /[.?!…,:;»"]$/.test(String(W[i - 1].t).trim()) || (W[i].s - W[i - 1].e) >= 250;
  for (let i = 0; i < T.length; i++) {   // 1) 2–6 слов подряд сказаны дважды (не «меньше и меньше»: нужно 2+ полных слова)
    for (let n = 6; n >= 2; n--) {
      if (i + 2 * n > T.length) continue;
      let ok = true; for (let k = 0; k < n; k++) if (!T[i + k] || (HIDDEN ? TK[i + k] !== TK[i + n + k] : T[i + k] !== T[i + n + k])) { ok = false; break; }   // 14.12: «говорит … / говорил …» — по ключам
      if (!ok || T.slice(i, i + n).filter(isWord).length < 2 || W[i + n].s - W[i].s > 8000) continue;
      if (inScript(TK.slice(i, i + 2 * n))) continue;
      const c = [W[i].s - 80, W[i + n].s - 80]; cuts.push(c); retakes.push(c);
      repeats.push({ at: W[i].s, kind: 'повтор', text: W.slice(i, i + 2 * n).map(w => w.t).join(' ') });
      i += n - 1; break;
    }
  }
  for (let i = 0; i < T.length - 3; i++) {   // 2) начал фразу заново: те же 3 первых слова через 4–30 слов, и попытки похожи (40%+ общих слов)
    if (!startOk(i) || !T[i] || !T[i + 1] || !T[i + 2] || ![T[i], T[i + 1], T[i + 2]].some(isWord)) continue;
    for (let j = i + 4; j <= Math.min(T.length - 3, i + 30); j++) {
      if (T[j] !== T[i] || T[j + 1] !== T[i + 1] || T[j + 2] !== T[i + 2] || !startOk(j)) continue;
      if (W[j].s - W[i].s <= 15000 && !inScript(TK.slice(i, i + 3), 2)) {
        const a = T.slice(i + 3, j), bs = new Set(T.slice(j + 3, j + 3 + Math.max(4, j - i - 3)));
        const share = a.length ? a.filter(x => bs.has(x)).length / a.length : 1;
        if (share >= 0.4) {
          const c = [W[i].s - 80, W[j].s - 80]; cuts.push(c); retakes.push(c);
          repeats.push({ at: W[i].s, kind: 'заново', text: W.slice(i, j + 3).map(w => w.t).join(' ') });
          i = j - 1;
        }
      }
      break;
    }
  }
}
// 14.12 запинки внутри слова (fx_hidden_pauses, задача 46). AssemblyAI не пишет запинку словами: растягивает одно слово на всё
// место («пригородной» 4,5 с, «Главное» 4,4 с), тишина и второй заход оказываются внутри слова — по словам их не видно.
// Сервер монтажа отдаёт карту тишины по самому звуку («Звук для расшифровки» → silences, мс записи). Слово дольше нормы
// (≥ 1 с и в 1,8 раза дольше, чем нужно на его буквы) с тишиной ≥ 0,5 с внутри:
//  • после тишины внутри слова речи хватает на само слово (≥ 70 % нормы) — слово сказано ещё раз (новые слова расшифровка
//    написала бы), это второй заход: вырез от начала первого (с начала фразы, если по темпу речи после тишины похоже, что
//    повторена вся фраза; не через конец предложения, не дальше 8 слов) до конца тишины; слово в конце предложения
//    («далее.») — не второй заход: после тишины там бывает шорох (порог тишины низкий) или начало следующей фразы;
//  • иначе — вырезается сама тишина (по 150 мс у краёв, не дальше конца слова и не ближе 150 мс к следующему — паузу
//    перед «Радаром» и начало следующего слова не трогаем; паузу между словами режет обычное правило).
// Плюс «X, [пауза ≥ 0,4 с] X» — повтор одного слова (не растянутого): остаётся второй. Нет карты тишины — только повтор слова.
const hidden = [];
if (HIDDEN && CUT_RETAKES) {
  let SIL = [];
  try { const au = $('Звук для расшифровки').first().json; if (au && Array.isArray(au.silences)) SIL = au.silences.map(x => [Number(x[0]), Number(x[1])]).filter(([a, b]) => Number.isFinite(a) && b > a); } catch (err) { SIL = []; }
  const letters = (t) => String(t || '').replace(/[^\p{L}\p{N}]/gu, '').length;
  const need = (t) => 75 * letters(t) + 120;
  const endS = (t) => /[.!?…][»"]?$/.test(String(t || '').trim());
  const stretched = (k) => { const d = W[k].e - W[k].s; return d >= 1000 && d >= 1.8 * need(W[k].t); };
  for (let i = 0; i < W.length; i++) {
    const w = W[i];
    if (!stretched(i)) continue;
    let best = null;   // самая длинная тишина внутри слова
    for (const [a, b] of SIL) { if (b <= w.s || a >= w.e) continue; const x = Math.max(a, w.s), y = Math.min(b, w.e); if (y - x >= 500 && (!best || y - x > best[1] - best[0])) best = [x, y]; }
    if (!best) continue;
    const [x, y] = best, post = w.e - y;   // речь после тишины внутри слова
    // «Главное, [тишина] главное практическое»: второе «главное» AssemblyAI ставит отдельным словом на 0,1 с — а звук его
    // внутри растянутого первого. Следующее слово с тем же ключом и короче нормы — тоже второй заход этого слова
    const twin = i + 1 < W.length && TK[i] && TK[i + 1] === TK[i] && (W[i + 1].e - W[i + 1].s) < 0.6 * need(W[i + 1].t);
    if (twin && x - w.s >= 150) {
      const c = [w.s - 80, y - 100]; cuts.push(c); retakes.push(c);
      hidden.push({ at: c[0], kind: 'второй заход', text: w.t + ' … ' + W[i + 1].t });
    } else if (post >= 0.7 * need(w.t) && x - w.s >= 150 && !endS(w.t)) {   // после тишины слово сказано ещё раз (новые слова расшифровка написала бы)
      // (слово в конце предложения — нет: после тишины там может быть шорох или начало следующей фразы — только тишину режем)
      // откуда второй заход: заново начинают с начала фразы (начало предложения, после запятой или паузы ≥ 0,25 с). Речь после
      // тишины = повтор слов от этого места + само слово, второй раз обычно быстрее: темп r = речь после / (первый заход от места
      // + норма слова) в 0,5…1,2 — место подходит; из подходящих — самое дальнее (не через конец предложения, ≤ 8 слов). 14.12:
      // «Днепр, удары по пригородн… [2,6 с] Днепр, удар по пригородной» — после тишины 1,7 с, второй заход быстрее первого
      let p = i, pick = i;
      const phraseStart = (k) => k === 0 || endS(W[k - 1].t) || /[,;:—–-]$/.test(String(W[k - 1].t).trim()) || W[k].s - W[k - 1].e >= 250;
      while (p > 0 && i - p < 8 && !endS(W[p - 1].t)) {
        p--; const acc = W[i].s - W[p].s, r = post / (acc + need(w.t));
        if (phraseStart(p) && r >= 0.5 && r <= 1.2) pick = p;
        if (r < 0.5) break;
      }
      const c = [W[pick].s - 80, y - 100]; cuts.push(c); retakes.push(c);
      hidden.push({ at: c[0], kind: 'второй заход', text: W.slice(pick, i + 1).map(v => v.t).join(' ') });
    } else {
      const nextS = i + 1 < W.length ? W[i + 1].s : w.e + KEEP_MS;   // не дальше конца слова и не в начало следующего
      const c = [x + KEEP_MS, Math.min(y >= w.e - 20 ? w.e : y - KEEP_MS, nextS - KEEP_MS)];
      if (c[1] - c[0] >= 200) { cuts.push(c); pauses.push(c); hidden.push({ at: c[0], kind: 'пауза в слове', text: w.t }); }
    }
  }
  for (let i = 0; i + 1 < W.length; i++) {   // «X, [пауза] X» — повтор одного слова
    const a = TK[i], b = TK[i + 1];
    if (!a || a !== b || String(WT0[i] || '').length < 4 || stretched(i) || stretched(i + 1) || W[i + 1].s - W[i].e < 400) continue;
    if (inScript([a, b])) continue;   // «…по инфраструктуре. Инфраструктуре нужен ремонт»
    const c = [W[i].s - 80, W[i + 1].s - 80]; cuts.push(c); retakes.push(c);
    hidden.push({ at: c[0], kind: 'повтор слова', text: W[i].t + ' ' + W[i + 1].t });
  }
}
// 14.12 ручные вырезы (задача 46): места, которые Алекс показал по таймкодам готового ролика, — отрезки ЗАПИСИ, мс
// ([от, до] или {from_ms, to_ms}; из времени ролика переводятся по его плану). Лежат у выпуска (meta.manual_cuts) и переходят
// на «Пересобрать» той же записи: «Загрузить эпизод» собирает их у всех номеров с тем же файлом на Диске. Нет — всё как раньше.
const MANUAL = (() => {
  try {
    let m = ep.manual_cuts; if (typeof m === 'string') m = JSON.parse(m || '[]');
    return (Array.isArray(m) ? m : []).map(c => Array.isArray(c) ? [Number(c[0]), Number(c[1])] : [Number(c && c.from_ms), Number(c && c.to_ms)])
      .filter(([a, b]) => Number.isFinite(a) && Number.isFinite(b) && b > a);
  } catch (e) { return []; }
})();
for (const c of MANUAL) { cuts.push(c); retakes.push(c); }
// 22.12 «слух» (fx_ear, worker/ear.py, задача 71): сервер монтажа прослушал склейки и спорные места — вот что ещё вырезать (cuts), что вернуть
// из вырезанного (back) и какие места остались человеку (review). Приходит с ответом «План (Python)». Нет его — всё как раньше.
const EAR = (() => { const e = tr.ear || (PY && PY.ear); return e && Array.isArray(e.cuts) && Array.isArray(e.back) && CUT_RETAKES ? e : null; })();
if (EAR) {
  for (const [x, y] of EAR.back) for (const c of retakes.slice()) {
    if (x >= c[1] || y <= c[0] || MANUAL.some(m => m[0] === c[0] && m[1] === c[1])) continue;   // твой вырез не отменяем
    if (x <= c[0]) c[0] = Math.min(y, c[1]);
    else if (y >= c[1]) c[1] = x;
    else { const n = [y, c[1]]; cuts.push(n); retakes.push(n); c[1] = x; }
  }
  for (const [a, b] of EAR.cuts) { const c = [a, b]; cuts.push(c); retakes.push(c); }
}
// 05.12 заставка «Радар» (fx_stinger): после холодного открытия (cold_open_end) и перед каждой следующей темой (якорь главы) —
// только там, где ты сам сделал паузу ≥ 2,3 с: из неё оставляем 2 с тишины, поверх — «Радар» 1,7 с. Паузы нет — «Радара» нет
// (речь не режем и не накрываем). В начале ролика — «Радар» вместо обычной заставки; помолчал после «запись» до 4 с — он на тишине.
const STING = FXN('fx_stinger');
// 29.12 «Картинка с первой секунды» (fx_first40, задача 101, «да» Алекса): за первые 13 секунд уходят 18 зрителей из 100, а первые 3,3–3,8 с из них — тишина под заставкой: К5 нарочно оставлял
// её перед первым словом. Включено — заставки в начале нет, голос звучит сразу, первая картинка стоит с нулевой секунды, а в первые 40 секунд ведущий один в кадре не дольше 10
const F40 = FXN('fx_first40');
const segPlain = segs.map(sg => norm(String(sg.text || '').replace(/\[\d+\]/g, ' ')).join(' '));
// сюжет по якорю — тот, что с него начинается (28.12: «The New York…» есть и внутри чужого сюжета), иначе — где эти слова есть
// 02.01.27 (задача 101): сначала самое длинное совпадение с началом сюжета, потом короче, до трёх слов. Итог начинается как первая новость («Сегодня в 23:01 по Киеву…» —
// «Сегодня в 23:01 должно начаться…»): по трём словам он принимался за первый сюжет, и шортс о главной новости пропадал
const segIdxOf = (anchor) => { const A = norm(anchor); if (!A.length) return -1;
  for (let n = A.length; n >= Math.min(3, A.length); n--) { const a = A.slice(0, n).join(' ') + ' ', i = segPlain.findIndex(x => (x + ' ').startsWith(a)); if (i >= 0) return i; }
  const a = A.slice(0, 3).join(' '); return segPlain.findIndex(x => x.includes(a)); };
const gone = (i) => cuts.some(([a, b]) => a <= W[i].s && W[i].s < b);   // слово записи вырезано (дубль, твой вырез)
// Тема начинается там, где ведущий начал читать вслух её заголовок (28.12, задача 96): «Фица в Кремле. Пятая встреча с Путиным. Премьер Словакии…».
// Поиск фразы ждёт первое слово, а его расшифровка и путает («Фицо» — «Фица», NYT — «Ньют», «Одесщина» — «отдащина»): переход с названием темы
// выходил на 2–5 с позже — когда заголовок уже прочитан. Ищем рядом, раньше найденного места p (до 26 оставленных слов): от 60 % слов заголовка по
// порядку; непохожие первые слова — вместе с ним. → номер слова, с которого начат заголовок; не читал — p. Близнец — Plan.headline в worker/plan.py.
const endsAt = (k) => /[.!?…]$/.test(String(W[k].t));
const headline = (si, p) => {
  const A = si >= 0 ? norm(String((segs[si] && segs[si].heading) || '')).slice(0, 12).map(stem) : [], n = A.length;
  if (!n || !(p > 0 && p < W.length)) return p;
  const K = []; for (let i = Math.max(0, p - 90); i < Math.min(W.length, p + n + 3); i++) if (i === p || !gone(i)) K.push(i);   // вырезанный дубль не считаем
  const z = K.indexOf(p), two = Math.min(2, n); let best = null;
  for (let y = Math.max(0, z - (n === 1 ? 3 : 26)); y < z; y++) {
    const w = WS[K[y]]; let h = -1;
    if (w.length >= 3 || /^[0-9]+$/.test(w)) for (let k = 0; k < Math.min(3, n); k++) if (sameL(w, A[k])) { h = k; break; }
    if (h < 0 || (n === 1 && W[p].s - W[K[y]].s > 4000)) continue;
    const win = K.slice(y, y + n + 3).map(k => WS[k]), got = lcsL(A.slice(h), win), own = lcsL(A.slice(h), win.slice(0, z - y));
    if (got >= Math.max(two, Math.ceil(n * 0.6)) && own >= (got * 5 >= n * 4 ? two : Math.max(two, Math.ceil(n * 0.4))) && (!best || got > best.got || (got === best.got && h < best.h))) best = { got, y, h };
  }
  if (!best) return p;
  let y = best.y, left = best.h;
  const back = (q, most) => { let j = q; while (j > 0 && q - j <= most && !endsAt(K[j - 1])) j--; return q - j <= most && (j === 0 || endsAt(K[j - 1])) ? j : -1; };   // начало предложения
  if (left) {
    let j = back(y, left);
    if (j >= 0) {
      left -= y - j; y = j;
      j = left && y > 0 ? back(y - 1, left) : -1;   // «Ньют. Украинское подразделение…» — первое слово отдельным предложением
      if (j >= 0 && (j === 0 || W[K[j]].s - W[K[j] - 1].e >= W[K[y]].s - W[K[y] - 1].e)) y = j;
    }
  }
  return K[y];
};
const stingAt = new Set();
// 05.12 «Радар» без паузы (fx_stinger_gap): паузы перед темой нет — на границе темы в ленту вклеивается 1,7 с (чёрное + тишина),
// поверх — «Радар». Речь не режется и не накрывается, ролик на 1,7 с длиннее на каждом переходе. Все времена ниже — с вклейками.
const STING_GAP = STING && FXN('fx_stinger_gap');
const GAP_MS = 1700;
const stingGap = new Set();   // номер слова, ПЕРЕД которым вклейка
if (STING) try {
  const gapAt = (p) => (p > 0 && p < W.length && !cuts.some(([a, b]) => a < W[p].s - 400 && b > W[p].s - 2050) ? W[p].s - W[p - 1].e : 0);   // 28.12: пауза ушла вместе с вырезанным дублем — считай, её нет
  // первый заход вырезан — места в нём не годятся; других нет — первое оставленное слово после выреза
  const leftOf = (c) => { const q = c.filter(x => !gone(x.p)); if (!q.length) for (const x of c) { let p = x.p; while (p < W.length && gone(p)) p++; if (p < W.length) q.push(Object.assign({}, x, { p })); } return q; };
  let from = 0;
  if (script.cold_open_end) {   // конец холодного открытия: последние слова фразы-обещания
    const a = String(script.cold_open_end), lim = Math.round(W.length * 0.25);
    const c0 = findAll(a, 0, lim, WT0, norm0).concat(findFuzzyAll(a, 0, false, lim)), c1 = c0.filter(x => !gone(x.end)), c = c1.length ? c1 : c0;
    const best = c.filter(x => gapAt(x.end + 1) >= 2300).sort((x, y) => x.p - y.p)[0];
    if (best) { stingAt.add(best.end); from = best.end + 1; }
    // 28.12: начало темы перечитал, первый заход вырезан — переход терялся вместе с ним
    else if (STING_GAP && c.length) { let q = c.sort((x, y) => x.p - y.p)[0].end + 1; while (q < W.length && gone(q)) q++; if (q < W.length) { stingGap.add(q); from = q; } }
  }
  // начало каждой следующей темы: якорь главы или её заголовок; из найденных — то место, перед которым ты помолчал ≥ 2,3 с
  (Array.isArray(script.chapters) ? script.chapters : []).forEach((ch, n) => {
    if (n === 0) return;
    const until = Math.min(W.length, from + 2500), si = segIdxOf(String(ch.anchor || ''));
    let c = findAll(String(ch.anchor || ''), from, until, WT0, norm0).concat(findFuzzyAll(String(ch.anchor || ''), from, false, until));
    if (si >= 0 && segs[si].heading) c.push(...findFuzzyAll(String(segs[si].heading), from, true, until).map(x => Object.assign({}, x, { h: 1 })));
    // 28.12 (задача 96): заголовок прочитан вслух — переход на нём (headline); место вырезано вместе с дублем — берём оставленное
    for (const x of c.slice()) { const q = headline(si, x.p); if (q !== x.p) c.push(Object.assign({}, x, { p: q, h: 1 })); }
    c = leftOf(c);
    // похожие слова бывают и в прошлой теме («…писала The New York Times ещё летом») — верим месту, где тема начинается по выравниванию речи
    const q = SA && si >= 0 ? SA.segStart[si] : -1;
    if (q >= from) { const c2 = c.filter(x => q - 4 <= x.p && x.p <= q + 25); if (c2.length) c = c2; }
    const ok = c.filter(x => gapAt(x.p) >= 2300).sort((x, y) => x.p - y.p);
    if (ok.length) { stingAt.add(ok[0].p - 1); from = ok[0].p + 1; }
    else if (c.length) {
      c.sort((x, y) => x.p - y.p); let f = c[0];
      // похожие на якорь слова в конце прошлой темы («Украину-то подогнать. Итак, МВФ…») — заголовок рядом точнее
      if (!f.h) { const f0 = f; f = c.find(x => x.h && f0.p < x.p && x.p <= f0.p + 12 && x.sc * f0.len > f0.sc * x.len) || f0; }
      if (STING_GAP && f.p > 0) stingGap.add(f.p); from = f.p + 1;
    }
  });
} catch (e) { stingAt.clear(); stingGap.clear(); }
if (CUT_PAUSES) for (let i = 0; i < W.length - 1; i++) { const gap = W[i + 1].s - W[i].e; if (gap > PAUSE_MS) { cuts.push(stingAt.has(i) ? [W[i].e + KEEP_MS, W[i + 1].s - 2100] : [W[i].e + KEEP_MS, W[i + 1].s - KEEP_MS]); pauses.push(cuts[cuts.length - 1]); } }
const full = [Math.max(0, W[0].s - (STING && !F40 ? 3800 : 250)), W[W.length - 1].e + 400];
cuts.sort((a, b) => a[0] - b[0]);
const merged = []; for (const c of cuts) { if (c[1] <= c[0]) continue; const l = merged[merged.length - 1]; if (l && c[0] <= l[1]) l[1] = Math.max(l[1], c[1]); else merged.push([c[0], c[1]]); }
let keep = []; let pos = full[0];
for (const [a, b] of merged) { if (a > pos) keep.push([pos, Math.min(a, full[1])]); pos = Math.max(pos, b); }
if (pos < full[1]) keep.push([pos, full[1]]);
keep = keep.filter(([a, b]) => b - a >= 200);
// ожидание на записи экрана: молчание дольше 2 с не вырезаем, а показываем в 3 раза быстрее (сервер монтажа ставит «×3»)
keep = keep.map(([a, b]) => [a, b, 1]);
const speedSegs = [];
if (SPEEDUP) for (const [pa, pb] of pauses) {
  if (pb - pa < 2000 || retakes.some(([ra, rb]) => ra < pb && rb > pa)) continue;
  const a = Math.ceil(pa / 100) * 100, b = Math.floor(pb / 100) * 100;   // кратно 100 мс (3 кадра): звук и картинка не разъезжаются
  if (b - a < 1500) continue;
  if (b - a > 24000) speedSegs.push([a, a + 12000, 3], [b - 12000, b, 3]); else speedSegs.push([a, b, 3]);
}
if (speedSegs.length) keep = keep.concat(speedSegs.filter(([a, b]) => !keep.some(([x, y]) => x < b && y > a))).sort((p, q) => p[0] - q[0]);
const toOutH = (t) => { let acc = 0; for (const [a, b, sp] of keep) { const s = sp || 1; if (t < a) return acc; if (t <= b) return acc + (t - a) / s; acc += (b - a) / s; } return acc; };
const inKeep = (t) => keep.some(([a, b, sp]) => (sp || 1) === 1 && t >= a && t <= b);
// вклейки под «Радар»: T — время в записи между последним словом прошлой темы и первым словом новой; h — где в ролике без вклеек
let GAPS = [];
try {
  GAPS = [...stingGap].filter(p => p > 0 && p < W.length && inKeep(W[p].s))
    .map(p => { const a = W[p - 1].e, b = W[p].s; return b - a > 240 ? b - 120 : (a + b) / 2; })
    .sort((x, y) => x - y).map(T => ({ T, h: toOutH(T) }))
    .filter((g, i, arr) => g.h > 5000 && (i === 0 || g.h - arr[i - 1].h > 20000));   // не в самом начале и не чаще раза в 20 с
} catch (e) { GAPS = []; }
const toOut = (t) => { let x = toOutH(t); for (const g of GAPS) if (t >= g.T) x += GAP_MS; return x; };
const total = keep.reduce((s, [a, b, sp]) => s + (b - a) / (sp || 1), 0) + GAPS.length * GAP_MS;
// --- вставки: появляются, когда ведущий начинает фразу-якорь (в оставленном дубле) ---
const plan = Array.isArray(script.inserts) ? script.inserts : [];
// длина вставки (30.11, по разбору выпусков Майкла Наки: фото ~6 с, скрин статьи и цитата — 8–15 с, пока ведущий о них говорит):
// источник держится до конца фразы, в которой стоит якорь, но в границах по виду вставки; соседние вставки и главы потом её подрежут.
// Выключатель — fx_long_inserts у направления: выключен — как раньше, сколько написал сценарий (seconds)
const LONG = FX('fx_long_inserts');
const HOLD = { source_media: [8, 12], screenshot: [9, 14], card: [9, 14], quote: [9, 15], map: [9, 14], number: [6, 9], post: [9, 15] };
// длина по времени чтения (03.12, fx_read_time): документ держится, пока текст на нём можно прочитать (≈2,5 слова в секунду + 2 с)
const READ = FXN('fx_read_time');
const READ_LIM = { screenshot: [10, 16], post: [10, 16], quote: [10, 16], card: [9, 15], source_media: [8, 12], wikimedia: [7, 10], map: [9, 12], number: [6, 9] };
const screenText = (kind, it) => kind === 'post' ? (it.post_text || '') : kind === 'quote' ? (it.quote || '')
  : kind === 'screenshot' ? (it.quote || it.anchor || '') : kind === 'card' ? [it.source_title, it.quote].filter(Boolean).join(' ') : '';
const phraseEnd = (p) => { for (let k = p; k < Math.min(W.length, p + 60); k++) if (/[.!?…]$/.test(W[k].t)) return k; return Math.min(W.length - 1, p + 25); };
const holdMs = (kind, it, endIdx, atMs) => {
  const base = Math.round((Number(it.seconds) || 6) * 1000), lim = (READ && READ_LIM[kind]) || HOLD[kind];
  if (!(LONG || READ) || !lim) return base;
  let want = Math.round(toOut(W[phraseEnd(endIdx)].e)) + 400 - atMs;   // до конца фразы и ещё чуть-чуть
  const q = kind === 'quote' ? norm(it.quote || '').length : 0;
  if (q) want = Math.max(want, Math.round(q / 2.6 * 1000) + 1500);     // цитату успеть прочитать глазами
  const rw = READ ? norm(screenText(kind, it)).length : 0;
  if (rw) want = Math.max(want, Math.round(rw / 2.5 * 1000) + 2000);
  return Math.max(lim[0] * 1000, Math.min(lim[1] * 1000, Math.max(want, base)));
};
// живое видео (23.12, задача 76, fx_live_video): кусок ролика вырезан заранее под этот сюжет (8–15 с, spec.live.ms) и держится целиком под голос
// ведущего. Фото, архив и сток, которые начались бы посреди него, уходят в запас — их берёт fx_max_host
const LIVE_MAX_MS = 15000, UNDER_LIVE = ['source_media', 'wikimedia', 'stock'];
const liveMs = (spec) => { const lv = spec && typeof spec === 'object' ? spec.live : null; const v = lv && typeof lv === 'object' && !Array.isArray(lv) ? Number(lv.ms) : 0; return v > 0 ? Math.min(LIVE_MAX_MS, Math.round(v)) : 0; };
// 23.12 (задача 78, fx_short_inserts) «Вставки в шортсах»: слова цитаты, цифры и поста едут вместе со вставкой — в шортсе из них своя карточка 9:16
const cardWords = (kind, it) => {
  if (!FXN('fx_short_inserts') || !['quote', 'number', 'post'].includes(kind)) return {};
  const v = {};
  for (const [k, f] of [['quote', 'quote'], ['label', 'label'], ['number', 'number'], ['post_text', 'post_text'], ['channel', 'channel'], ['lang', 'lang'], ['source', 'source_name'], ['date', 'source_date']]) {
    const s = String(it[f] || '').slice(0, 600);
    if (s) v[k] = s;
  }
  return { v };
};
const byMarker = {}; for (const r of ins) byMarker[String(r.marker)] = r;
const placed = []; const missed = []; const posOf = {};
const put = (it, file, r, confSet) => {
  const spec = typeof file.spec === 'string' ? JSON.parse(file.spec || '{}') : (file.spec || {});
  let badge = spec.badge || '';
  if (file.kind === 'screenshot' && FXN('fx_clean_shots')) badge = /^https?:\/\/(www\.)?t\.me\//i.test(String(spec.url || '')) ? '' : (spec.source ? 'Источник: ' + spec.source : '');   // чистые скрины: у поста Telegram подписи нет, у статьи — только источник
  else if (file.kind === 'screenshot' && spec.captured_at) { const d = new Date(spec.captured_at); if (!isNaN(d)) badge += ' · снято ' + d.toLocaleString('ru-RU', { timeZone: 'Europe/Sofia', day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }); }
  const conf = confSet !== undefined ? confSet : Math.round((r.pick.sc / Math.max(1, r.pick.len)) * 100) / 100; // доля слов якоря, найденных в речи
  const atMs = Math.max(0, Math.round(toOut(W[r.pick.p].s)) - 200);
  const live = file.kind === 'source_media' ? liveMs(spec) : 0;
  placed.push({ marker: String(it.marker), kind: file.kind, path: file.path, at_ms: atMs, dur_ms: live || holdMs(file.kind, it, r.pick.end, atMs), layout: (file.kind === 'source_media' || !HOST_CAM) ? 'full' : 'full_pip', badge, conf, ...(live ? { live: true } : {}), ...cardWords(file.kind, it) });
  posOf[String(it.marker)] = r.pick.p;
};
// вставки по месту в тексте (03.12, fx_anchor_order «Вставки по месту в тексте»): фразу ищем не дальше ~4 минут речи от прошлой
// найденной вставки, а из нескольких совпадений берём ближайшее к месту, где вставка стоит по тексту сценария (сколько слов от прошлой
// вставки). Раньше одна фраза, которую расшифровка записала иначе («The Moscow Times» → «Замосковтайм»), находилась на 13 минут дальше
// («Об этом пишет The Moscow Times» в другом сюжете) — и 30 следующих вставок пропускались, хотя в записи они были дословно (выпуск 03.12)
const ORDER = FXN('fx_anchor_order');
const AHEAD = 600;   // ≈ 4 минуты речи
const markW = {}; { let n = 0; for (const sg of segs) for (const part of String(sg.text || '').split(/(\[\d+\])/)) { const mm = part.match(/^\[(\d+)\]$/); if (mm) markW[mm[1]] = n; else n += norm(part).length; } }
const scriptW = Math.max(1, segs.reduce((x, sg) => x + norm(String(sg.text || '').replace(/\[\d+\]/g, ' ')).length + (Array.isArray(sg.opinion) ? sg.opinion.length * 37 : 0), 0));
const perW = WT.length / scriptW;   // слов записи на слово сценария (с мнением своими словами)
let lastMk = null;
const findNear = (it) => {
  const all = findAll(it.anchor || '', cur, Math.min(WT.length, cur + AHEAD)); if (!all.length) return null;
  const mk = String(it.marker);
  const exp = markW[mk] !== undefined ? cur + Math.max(0, markW[mk] - (lastMk !== null && markW[lastMk] !== undefined ? markW[lastMk] : 0)) * perW : cur;
  const best = all.reduce((a, b) => (Math.abs(b.p - exp) - b.sc * 3 < Math.abs(a.p - exp) - a.sc * 3 ? b : a));
  let pick = best;
  for (const m of all.filter(x => x.p > best.p)) { if (m.p - best.p <= 80 && m.sc >= best.sc) pick = m; else break; }   // повтор фразы рядом = дубль, берём последний
  return { first: best, pick };
};
// 05.12 СКВОЗНОЕ ВЫРАВНИВАНИЕ (переключатель fx_align «Вставки по сквозному выравниванию»): весь текст сценария и вся оставленная
// речь выстраиваются друг напротив друга слово в слово, строго по порядку (как молния). Место вставки — там, где в речи стоят слова
// сценария прямо перед её меткой; позицию задают соседи, а не похожесть фразы, поэтому «нашлось в другом месте» невозможно.
// Фраза не прочитана или сказана своими словами (цитата №28 04.12), а соседние предложения прочитаны — вставка встаёт между ними
// (по пропорции) с пометкой «проверь место»; не прочитан весь кусок вокруг (≈40 слов) — не ставим (кусок пропущен). Нет совпадения — старый поиск.
const ALIGN = FXN('fx_align');
const AL = (() => {
  if (!ALIGN) return null;
  const sw = [], mAt = {};   // слова сценария (без мнения: его ведущий говорит своими словами) и где стоит каждая метка
  for (const sg of segs) for (const part of String(sg.text || '').split(/(\[\d+\])/)) {
    const mm = part.match(/^\[(\d+)\]$/); if (mm) { mAt[mm[1]] = sw.length; continue; }
    for (const w of norm(part)) sw.push(w);
  }
  const ti = []; for (let p = 0; p < WT.length; p++) if (WT[p] && inKeep(W[p].s)) ti.push(p);   // только оставленная речь (без вырезанных дублей)
  const n = sw.length, m = ti.length; if (!n || !m || n * m > 40e6) return null;
  const A = sw.map(stem), B = ti.map(p => stem(WT[p]));
  const sc = (i, j) => (sw[i] === WT[ti[j]] ? 3 : same(A[i], B[j]) ? 2 : -2);
  const GS = -1, GT = -0.6;   // пропуск слова сценария (не прочитал) / лишнее слово речи (мнение, оговорки) — лишнее в речи дешевле
  const bt = new Uint8Array((n + 1) * (m + 1)); let prev = new Float64Array(m + 1), row = new Float64Array(m + 1);
  for (let j = 1; j <= m; j++) { prev[j] = j * GT; bt[j] = 2; }
  for (let i = 1; i <= n; i++) {
    row[0] = i * GS; bt[i * (m + 1)] = 1;
    for (let j = 1; j <= m; j++) {
      const d = prev[j - 1] + sc(i - 1, j - 1), u = prev[j] + GS, l = row[j - 1] + GT;
      if (d >= u && d >= l) { row[j] = d; bt[i * (m + 1) + j] = 0; } else if (u >= l) { row[j] = u; bt[i * (m + 1) + j] = 1; } else { row[j] = l; bt[i * (m + 1) + j] = 2; }
    }
    const tmp = prev; prev = row; row = tmp;
  }
  const at = new Int32Array(n).fill(-1); let ok = 0;   // слово сценария → номер слова записи (W), -1 — не прочитано
  for (let i = n, j = m; i > 0 || j > 0;) {
    const b = i > 0 && j > 0 ? bt[i * (m + 1) + j] : (i > 0 ? 1 : 2);
    if (b === 0) { if (sc(i - 1, j - 1) > 0) { at[i - 1] = ti[j - 1]; ok++; } i--; j--; } else if (b === 1) i--; else j--;
  }
  return { sw, mAt, at, ok, n };
})();
// 25.12 ПРОПУСТИЛ СЮЖЕТ (fx_skip_story «Пропустил сюжет — без его вставок», задача 86). 24 и 25.12 Алекс пропустил по сюжету целиком
// («Зимние 1000 гривен», «призыв 286 тысяч»), а их фото и цифры встали поверх чужих слов: выравнивание находит в любой речи отдельные «в»,
// «и», «на». Прочитанным считаем только плотный кусок: рядом (±6 слов сценария) не меньше четырёх совпавших слов, и в записи они тоже рядом.
// У прочитанных сюжетов так остаётся всё (80–99 % слов), у пропущенных — ноль. Пропущенный сюжет — без вставок, заставки и шортса.
const SKIP = FXN('fx_skip_story') && !!AL;
const UNREAD = new Set(), RETOLD = new Set(), segOfMark = {}, segFirst = [], segSpan = [];   // segFirst — слово записи, с которого сюжет начали читать (−1 — не читали); segSpan — его слова в сценарии
if (SKIP) {
  const was = AL.at, at = Int32Array.from(was);
  for (let i = 0; i < AL.n; i++) {
    if (was[i] < 0) continue;
    let c = 0;
    for (let j = Math.max(0, i - 6); j <= Math.min(AL.n - 1, i + 6); j++) if (was[j] >= 0 && Math.abs(was[j] - was[i]) <= 3 * Math.abs(j - i) + 3) c++;
    if (c < 4) at[i] = -1;
  }
  AL.at = at;
  const tri = new Set(); for (let p = 0; p + 2 < WT.length; p++) tri.add(WS[p] + ' ' + WS[p + 1] + ' ' + WS[p + 2]);
  let k = 0; const segLast = [], strong = [], maybe = [];
  segs.forEach((sg, si) => {
    const own = [], big = new Set();
    for (const part of String(sg.text || '').split(/(\[\d+\])/)) { const mm = part.match(/^\[(\d+)\]$/); if (mm) segOfMark[mm[1]] = si; else for (const w of norm(part)) { own.push(stem(w)); if (w.length >= 5 || /^\d+$/.test(w)) big.add(stem(w)); } }
    let read = 0, first = -1, last = -1; for (let i = k; i < k + own.length; i++) if (at[i] >= 0) { read++; if (first < 0) first = at[i]; last = Math.max(last, at[i]); }
    segSpan.push([k, k + own.length]); k += own.length; segFirst.push(first); segLast.push(last); strong.push(big);
    if (own.length < 30 || read >= 0.06 * own.length) return;
    let same3 = 0; for (let i = 0; i + 2 < own.length; i++) if (tri.has(own[i] + ' ' + own[i + 1] + ' ' + own[i + 2])) same3++;
    if (same3 < Math.max(4, 0.06 * own.length)) maybe.push(si);   // иначе сюжет прочитан, но в другом порядке — ищем вставки, как раньше
  });
  for (const si of maybe) {   // рассказал своими словами? В промежутке между соседними сюжетами звучат слова, которые есть только в этом
    const from = Math.max(-1, ...segLast.slice(0, si)) + 1, next = segFirst.slice(si + 1).filter(x => x >= 0), to = next.length ? Math.min(...next) : WS.length;
    const said = new Set(); for (let p = from; p < to; p++) said.add(WS[p]);
    let n = 0, hit = 0;
    for (const w of strong[si]) { if (strong.some((o, j) => j !== si && o.has(w))) continue; n++; if (said.has(w)) hit++; }
    if (hit >= Math.max(4, 0.15 * n)) { RETOLD.add(si); segFirst[si] = from; } else UNREAD.add(si);
  }
}
// рядом с меткой (≈40 слов своего сюжета) прочитано хоть что-то — вставка о том, о чём говорит ведущий: пригодится как картинка темы.
// «Коротко» — несколько новостей в одном сюжете: там рядом — это 10 слов
const nearRead = (mk) => { const k = AL.mAt[mk], si = segOfMark[mk]; if (k === undefined || si === undefined || RETOLD.has(si)) return true; const r = /^\s*коротко/i.test(String(segs[si].heading || '')) ? 10 : 40;
  for (let i = Math.max(segSpan[si][0], k - r); i < Math.min(segSpan[si][1], k + r); i++) if (AL.at[i] >= 0) return true; return false; };
// запасной поиск фразы — только внутри своего сюжета: дальше начинается чужой
const inStory = (mk, p) => { const si = segOfMark[mk]; if (si === undefined || segFirst[si] < 0) return true; const next = segFirst.slice(si + 1).filter(x => x >= 0); return p >= segFirst[si] && (!next.length || p < Math.min(...next)); };
const NOT_READ = ['сюжет не прочитан', 'кусок не прочитан'];
const alignFind = (it) => {
  if (!AL) return null;
  const k = AL.mAt[String(it.marker)]; if (k === undefined) return null;
  const aw = norm(it.anchor || '').length || 5;
  const s0 = Math.max(0, k - aw);
  const hit = []; for (let i = s0; i < k; i++) if (AL.at[i] >= 0) hit.push(i);
  if (hit.length) {   // слова якоря прочитаны: начало — первое из них в речи, конец — последнее
    const p = AL.at[hit[0]], end = AL.at[hit[hit.length - 1]];
    return { first: { p, end, sc: hit.length, len: k - s0 }, pick: { p, end, sc: hit.length, len: k - s0 }, conf: hit.length / Math.max(1, k - s0) };
  }
  let b = -1, a = -1;   // правило подстановки: ближайшие прочитанные слова до и после (в пределах ≈40 слов)
  for (let i = s0 - 1; i >= Math.max(0, s0 - 40); i--) if (AL.at[i] >= 0) { b = i; break; }
  for (let i = k; i < Math.min(AL.n, k + 40); i++) if (AL.at[i] >= 0) { a = i; break; }
  if (b < 0 || a < 0) return null;   // кусок вокруг не прочитан — вставку не ставим
  const pb = AL.at[b], pa = AL.at[a];
  const p = Math.min(pa, Math.max(pb + 1, Math.round(pb + (pa - pb) * (s0 - b) / Math.max(1, a - b))));
  return { first: { p, end: p, sc: 1, len: 2 }, pick: { p, end: p, sc: 1, len: 2 }, conf: 0.5 };
};
cur = 0;
for (const it of plan) {
  if (String(it.kind) === 'chapter') continue;   // заставки глав ставим отдельно, ниже
  const file = byMarker[String(it.marker)];
  if (!file) { missed.push({ marker: it.marker, why: 'нет файла вставки' }); continue; }
  if (SKIP && UNREAD.has(segOfMark[String(it.marker)])) { missed.push({ marker: it.marker, why: NOT_READ[0] }); continue; }
  const ra = alignFind(it);
  if (ra && inKeep(W[ra.pick.p].s)) { cur = Math.max(cur, ra.pick.end + 1); lastMk = String(it.marker); put(it, file, ra, Math.round(Math.min(1, ra.conf) * 100) / 100); continue; }
  if (SKIP && AL.mAt[String(it.marker)] !== undefined && !nearRead(String(it.marker))) { missed.push({ marker: it.marker, why: NOT_READ[1] }); continue; }
  let r = ORDER ? findNear(it) : findOne(it.anchor || '', cur, 80);
  if (!r) { const f = findFuzzy(it.anchor || '', cur, false, cur + 600); if (f) r = { first: f, pick: f }; }   // запасной: нечётко и недалеко вперёд
  if (!r || !inKeep(W[r.pick.p].s) || (SKIP && !inStory(String(it.marker), r.pick.p))) { missed.push({ marker: it.marker, why: 'фраза не найдена в записи' }); continue; }
  cur = r.pick.end + 1; lastMk = String(it.marker);
  put(it, file, r);
}
// начала глав: по порядку, каждую — после предыдущей. Кандидаты: фраза-якорь (точно и нечётко) и заголовок сюжета
// (ведущий часто читает его вслух вместо связки «Теперь…»). Берём ближайший к месту, где глава должна быть по тексту сценария.
const plainOf = (t) => norm(String(t || '').replace(/\[\d+\]/g, ' ')).join(' ');
const segWords = segs.map(sg => norm(String(sg.text || '').replace(/\[\d+\]/g, ' ')).length + norm(sg.heading || '').length
  + (Array.isArray(sg.opinion) ? sg.opinion.length * 37 : 0));   // мнение тезисами (03.12): ведущий говорит ≈17 с, ≈37 слов на тезис
const wordRatio = WT.length / Math.max(1, segWords.reduce((x, y) => x + y, 0));
const chapPos = new Map(), chapHow = new Map();
{
  let from = 0;
  for (const ch of (Array.isArray(script.chapters) ? script.chapters : [])) {
    const a = String(ch.anchor || ''); if (!a) continue;
    const until = from + 1500, si = segIdxOf(a);
    if (SKIP && UNREAD.has(si)) continue;
    const exp = si >= 0 ? Math.round(segWords.slice(0, si).reduce((x, y) => x + y, 0) * wordRatio) : from;
    const cand = [];
    const r = findOne(a, from, 80); if (r && r.pick.p < until) cand.push({ p: r.pick.p, how: 'якорь', bonus: 40 });
    // 14.12 (задача 47): «Итог. Если коротко. Итог. Если коротко.» — первый заход вырезан как повтор, а findOne взял его → «начало
    // главы не найдено в записи» (№113). Все точные вхождения — тоже кандидаты: из оставленных выберется ближайшее к ожидаемому.
    for (const m of findAll(a, from, until)) if (!r || m.p !== r.pick.p) cand.push({ p: m.p, how: 'якорь', bonus: 30 });
    for (const f of findFuzzyAll(a, from, false, until)) cand.push({ p: f.p, how: 'якорь нечётко', bonus: 0 });
    if (si >= 0 && segs[si].heading) for (const f of findFuzzyAll(segs[si].heading, from, true, until)) cand.push({ p: f.p, how: 'заголовок', bonus: 0 });
    // 18.12 (Главный план 5, fx_script_align): ничего не нашлось — место начала сюжета из выравнивания всей речи со сценарием
    if (SA && si >= 0 && SA.segStart[si] >= from && !cand.some(c => inKeep(W[c.p].s))) {
      let p = SA.segStart[si]; while (p < WT.length - 1 && !inKeep(W[p].s)) p++;
      if (p < until + 600) cand.push({ p, how: 'по сценарию', bonus: 0 });
    }
    // 28.12: якоря слово в слово нет — из похожих мест верим тому, что подтвердило выравнивание (01.12 глава стояла на 90 слов позже)
    if (SA && si >= 0 && SA.segStart[si] >= 0 && !cand.some(c => c.bonus >= 30)) for (const c of cand) if (Math.abs(c.p - SA.segStart[si]) <= 3) c.bonus = 100;
    const ok = cand.filter(c => inKeep(W[c.p].s)).sort((x, y) => (Math.abs(x.p - exp) - x.bonus) - (Math.abs(y.p - exp) - y.bonus));
    if (ok.length) { chapPos.set(a, ok[0].p); chapHow.set(a, ok[0].how); from = ok[0].p + 1; }
  }
}
const chapAt = (anchor) => { if (chapPos.has(anchor)) return chapPos.get(anchor); if (SKIP && UNREAD.has(segIdxOf(anchor))) return -1; const r = findOne(anchor, 0, 80); if (!r) return -1;
  if (inKeep(W[r.pick.p].s)) return r.pick.p;   // 14.12: взятый заход вырезан — ближайший оставленный после него (перезапись)
  const k = findAll(anchor, r.pick.p + 1, Math.min(WT.length, r.pick.p + 300)).find(m => inKeep(W[m.p].s)); return k ? k.p : r.pick.p; };
const headAt = (anchor, p) => { const q = headline(segIdxOf(anchor), p); return inKeep(W[q].s) ? q : p; };   // где тема начинается для зрителя: заголовок вслух или первая фраза
// мнение своими словами (03.12, план 10г; segments[].opinion — тезисы): ведущий говорит без текста — от конца фактов сюжета
// до начала следующего. Там вставок нет (ведущий в кадре), шортс из мнения режется по этим границам. Без мнения в сценарии — всё как раньше
const OPS = segs.map((sg, i) => (sg && Array.isArray(sg.opinion) && sg.opinion.length && !UNREAD.has(i) ? i : -1)).filter(i => i >= 0);
const OPR = [];   // {seg, a, b, a_ms, b_ms}: слова a..b-1 расшифровки; время — в готовом ролике
if (OPS.length) try {
  const sStart = new Map();   // сюжет → слово, где он начался (по найденным главам)
  for (const ch of (Array.isArray(script.chapters) ? script.chapters : [])) { const si = segIdxOf(String(ch.anchor || '')); const p = chapPos.get(String(ch.anchor || '')); if (si >= 0 && p !== undefined && !sStart.has(si)) sStart.set(si, p); }
  const sentsOf = (sg) => String((sg && sg.text) || '').replace(/\s*\[\d+\]/g, '').split(/(?<=[.!?…])\s+/).filter(s => norm(s).length >= 4);
  for (const si of OPS) {
    let from = 0; for (let k = si; k >= 0; k--) if (sStart.has(k)) { from = sStart.get(k); break; }
    for (const r of OPR) from = Math.max(from, r.b);
    let to = si + 1 < segs.length ? (sStart.has(si + 1) ? sStart.get(si + 1) : -1) : W.length;   // начало следующего сюжета — по главе
    const lim = to < 0 ? W.length : to;
    let a = -1;
    for (const s of sentsOf(segs[si]).slice(-2).reverse()) {   // конец фактов: последняя (или предпоследняя) фраза сюжета, последний дубль
      const hit = findAll(s, from, lim);
      if (hit.length) {
        let e = hit[hit.length - 1].end;
        // 23.12 (fx_short_inserts): окно поиска на два слова шире фразы — случайно совпавшее слово следующей («…именно мосты? Ну, так же») — уже мнение
        if (FXN('fx_short_inserts')) { const z = norm(s).slice(-1)[0]; for (let k = Math.max(hit[hit.length - 1].p, e - 2); k < e; k++) if (WT[k] === z && /[.!?…]$/.test(W[k].t)) { e = k; break; } }
        const pe = phraseEnd(e); a = (pe - e <= 4 ? pe : e) + 1; break;   // хвост фразы, сказанный чуть иначе, — ещё факты
      }
      const f = findFuzzyAll(s, from, true, lim);
      if (f.length) { a = phraseEnd(f[f.length - 1].end) + 1; break; }
    }
    if (a < 0 || a >= W.length) continue;
    if (to < 0) { const n1 = sentsOf(segs[si + 1])[0]; const r = n1 ? findOne(norm(n1).slice(0, 6).join(' '), a, 80) : null; to = r ? r.first.p : -1; }   // главы нет — по первым словам следующего сюжета
    if (to > a && String(segs[si + 1] && segs[si + 1].heading || '').trim()) {   // заголовок следующего сюжета, сказанный вслух, — уже не мнение
      const h = findAll(String(segs[si + 1].heading), Math.max(a, to - 25), to);
      if (h.length && norm(segs[si + 1].heading).length >= 2) to = h[0].p;
      if (to < W.length) to = Math.max(a + 1, headline(si + 1, to));   // 28.12: и с непохожим первым словом («Фица в Кремле…»)
    }
    if (to < 0 || to - a < 5) continue;
    const a_ms = toOut(W[a].s), b_ms = toOut(W[to - 1].e);
    if (b_ms - a_ms < 3000 || b_ms - a_ms > 360000) continue;
    OPR.push({ seg: si, a, b: to, a_ms, b_ms });
  }
} catch (e) { OPR.length = 0; }   // не разобрались — монтаж как без мнения
// заставки глав: на начало каждой главы (кроме самого начала ролика); обычные вставки с них сдвигаем
let skipCh = 0;   // сколько сюжетов до этой главы пропущено: номер на заставке — подряд (после «Сюжет 8» шёл «Сюжет 10»)
for (const it of plan.filter(x => String(x.kind) === 'chapter')) {
  const file = byMarker[String(it.marker)];
  if (SKIP && UNREAD.has(segIdxOf(String(it.anchor || '')))) { skipCh++; missed.push({ marker: it.marker, why: NOT_READ[0] }); continue; }
  if (!file) { missed.push({ marker: it.marker, why: 'нет заставки главы' }); continue; }
  let cp = chapAt(String(it.anchor || ''));
  if (cp < 0 || !inKeep(W[cp].s)) { missed.push({ marker: it.marker, why: 'начало главы не найдено в записи' }); continue; }
  cp = headAt(String(it.anchor || ''), cp);
  const at = Math.max(0, Math.round(toOut(W[cp].s)) - 300);
  if (at < 6000 || at > total - 4000 || placed.some(p => p.kind === 'chapter' && Math.abs(p.at_ms - at) < 3500)) continue;
  const ch = { marker: String(it.marker), kind: 'chapter', path: file.path, at_ms: at, dur_ms: 3000, layout: 'full', badge: '', conf: 1 };
  if (skipCh && Number(it.chapter_no) > skipCh) ch.redo = { label: String(it.label || ''), kicker: String(it.kicker || ''), chapter_no: Number(it.chapter_no) - skipCh };   // сервер монтажа перерисует заставку
  for (const p of placed) {   // обычная вставка не должна попадать на заставку
    if (p.kind === 'chapter') continue;
    const pe = p.at_ms + p.dur_ms;
    if (p.at_ms < ch.at_ms + ch.dur_ms + 300 && pe > ch.at_ms - 300) {
      if (p.at_ms < ch.at_ms) p.dur_ms = Math.max(0, ch.at_ms - 300 - p.at_ms);
      else { p.at_ms = ch.at_ms + ch.dur_ms + 300; p.dur_ms = Math.max(0, pe - p.at_ms); }
    }
  }
  placed.push(ch);
}
// запасной ход (01.12): ведущий сказал своими словами, и фразы-якоря в записи нет. Надпись (крупное слово, цифра, имя, место)
// ставим туда, где ведущий произносит её слова: в том же сюжете, до следующей найденной вставки, не поверх другой вставки,
// ближе всего к месту по тексту сценария. conf 0.5 — попадает в список «проверить». В выпуске 01.12 так терялись
// «Baltic Leader», «С 15 декабря», «5 погибших»…
if (SMART) {
  const done = new Set();
  try {   // страховка: если в запасном ходе что-то пойдёт не так, монтаж идёт как раньше, без него
  const LABEL_KINDS = ['callout', 'number', 'lower', 'quote', 'map'];
  const WTA = W.map(w => normN(w.t).map(stem));   // все части слова: «аш-16» → аш, 16
  const isStrong = (x) => /^\d+$/.test(x) || x.length >= 4;
  const segAt = new Map();   // сюжет → слово, с которого он начался (по найденным главам)
  for (const ch of (Array.isArray(script.chapters) ? script.chapters : [])) { const si = segIdxOf(String(ch.anchor || '')); const p = chapPos.get(String(ch.anchor || '')); if (si >= 0 && p !== undefined) segAt.set(si, p); }
  const markAt = {}; let nW = 0;   // где метка стоит в тексте сценария (номер слова)
  for (const sg of segs) for (const part of String(sg.text || '').split(/(\[\d+\])/)) { const mm = part.match(/^\[(\d+)\]$/); if (mm) markAt[mm[1]] = nW; else nW += norm(part).length; }
  const order = plan.filter(x => String(x.kind) !== 'chapter').map(x => String(x.marker));
  for (const ms of missed.filter(x => x.why === 'фраза не найдена в записи')) {
    const mk = String(ms.marker), it = plan.find(x => String(x.marker) === mk), file = byMarker[mk];
    if (!it || !file || !LABEL_KINDS.includes(String(file.kind))) continue;
    const L = [...new Set(norm(it.number || '').concat(norm(file.kind === 'map' ? (it.label || it.place) : it.label)).map(stem))].slice(0, 4);
    const S = L.map((x, n) => (isStrong(x) ? n : -1)).filter(n => n >= 0);
    if (!S.length) continue;   // одни предлоги — не ищем
    const needS = L.length <= 2 ? S.length : (S.length <= 2 ? S.length : S.length - 1);
    const k = order.indexOf(mk);
    let a = 0, b = WT.length, sa = 0, sb = nW;
    for (let q = k - 1; q >= 0; q--) if (posOf[order[q]] !== undefined) { a = posOf[order[q]] + 1; sa = markAt[order[q]] || 0; break; }
    for (let q = k + 1; q < order.length; q++) if (posOf[order[q]] !== undefined) { b = posOf[order[q]]; sb = markAt[order[q]] || nW; break; }
    const exp = markAt[mk] !== undefined && sb > sa ? a + (markAt[mk] - sa) / (sb - sa) * (b - a) : (a + b) / 2;
    const si = segs.findIndex(sg => String(sg.text || '').includes('[' + mk + ']'));
    let from = a;
    for (let q = si; q >= 0; q--) if (segAt.has(q)) { from = Math.min(a, segAt.get(q)); break; }   // слова надписи часто звучат раньше, в начале сюжета
    let best = null;
    for (let p = from; p < b; p++) {
      if (!WTA[p].some(t => L.some(x => same(x, t))) || !inKeep(W[p].s)) continue;
      const hit = new Set(); let end = p;
      for (let q = p; q < Math.min(b, p + L.length + 3); q++) L.forEach((x, n) => { if (WTA[q].some(t => same(x, t))) { hit.add(n); end = Math.max(end, q); } });
      if ((L.length <= 2 && hit.size < L.length) || S.filter(n => hit.has(n)).length < needS) continue;
      const at = Math.max(0, Math.round(toOut(W[p].s)) - 200), dur = holdMs(file.kind, it, end, at);
      if (placed.some(x => at < x.at_ms + x.dur_ms + 300 && at + dur > x.at_ms - 300)) continue;   // не поверх другой вставки
      if (!best || Math.abs(p - exp) < Math.abs(best.p - exp)) best = { p, end, sc: hit.size, len: L.length };
    }
    if (best) { put(it, file, { first: best, pick: best }, 0.5); done.add(mk); }
  }
  } catch (e) { /* запасной ход не сработал — остальной монтаж не трогаем */ }
  for (let q = missed.length - 1; q >= 0; q--) if (done.has(String(missed[q].marker))) missed.splice(q, 1);
}
let stN = 0;
for (const i of stingAt) {   // «Радар» на оставленной паузе: [начало следующей фразы − 2,05 с, … − 0,35 с]
  const B = W[i + 1].s;
  if (!inKeep(B - 2050) || !inKeep(B - 400)) continue;
  placed.push({ marker: 'R' + (++stN), kind: 'stinger', path: '/data/media/_brand/stinger.mp4', at_ms: Math.round(toOut(B - 2050)), dur_ms: 1700, layout: 'full', badge: '', conf: 1 });
}
// «Радар» на вклейке: вставка ровно на вклейке; что начиналось внутри вклейки — сдвигаем за неё
const gapWin = GAPS.map(g => { const s0 = Math.round(toOut(g.T) - GAP_MS); return [s0, s0 + GAP_MS]; });
for (const [g0, g1] of gapWin) {
  for (const p of placed) if (p.at_ms >= g0 && p.at_ms < g1) { const end = p.at_ms + p.dur_ms; p.at_ms = g1; p.dur_ms = Math.max(0, end - g1); }
  placed.push({ marker: 'R' + (++stN), kind: 'stinger', path: '/data/media/_brand/stinger.mp4', at_ms: g0, dur_ms: GAP_MS, layout: 'full', badge: '', conf: 1, gap: true });
}
placed.sort((a, b) => a.at_ms - b.at_ms);
const underLive = new Set();   // живое видео: картинки, которые начались бы посреди него, — в запас
placed.forEach((p, i) => {
  if (!p.live) return;
  for (const q of placed.slice(i + 1)) {
    if (q.at_ms >= p.at_ms + p.dur_ms - 300 || q.live || !UNDER_LIVE.includes(q.kind)) break;
    q.dur_ms = 0; q.why = 'под живым видео'; underLive.add(q);
  }
});
const row = placed.filter(p => !underLive.has(p));
for (let i = 0; i < row.length; i++) { const nx = row[i + 1]; if (nx && row[i].at_ms + row[i].dur_ms > nx.at_ms - 300) row[i].dur_ms = Math.max(0, nx.at_ms - 300 - row[i].at_ms); if (row[i].at_ms + row[i].dur_ms > total) row[i].dur_ms = Math.max(0, total - row[i].at_ms - 200); }
for (const p of placed) if (p.gap) p.dur_ms = GAP_MS;   // вклейка целиком под «Радаром» (соседи подрезаны выше)
// мнение своими словами: в блоке мнения ведущий в кадре — вставки туда не заходят (заставка главы стоит уже на следующем сюжете)
for (const r of OPR) for (const p of placed) {
  if (p.kind === 'chapter' || p.kind === 'stinger') continue;
  if (p.at_ms >= r.a_ms - 300 && p.at_ms < r.b_ms) { p.dur_ms = 0; p.why = 'в мнении — ведущий в кадре'; }
  else if (p.at_ms < r.a_ms && p.at_ms + p.dur_ms > r.a_ms - 300) { p.dur_ms = Math.max(0, Math.round(r.a_ms) - 300 - p.at_ms); if (p.dur_ms < 2000) p.why = 'в мнении — ведущий в кадре'; }
}
const inserts = placed.filter(p => p.dur_ms >= 2000 || (p.kind === 'stinger' && p.dur_ms >= 1200));
// 04.12 «Ведущий в окошке 60/40» (fx_pip_mix): по порядку в ролике 3 вставки из 5 — ведущий в окошке в углу поверх вставки,
// 2 из 5 — вставка на весь кадр (раньше — по типу: фото/видео с места всегда без окошка, остальное — с окошком)
if (FXN('fx_pip_mix') && HOST_CAM) {
  let n = 0;
  for (const p of inserts) { if (p.kind === 'chapter' || p.kind === 'lower' || p.kind === 'callout' || p.kind === 'stinger') continue; const k = n++ % 5; p.layout = (k === 2 || k === 4) ? 'full' : 'full_pip'; }
}
// 18.12 «Ведущий крупно, вставка в углу» (fx_corner, Алекс 17.12 по кадру Наки): каждое 2-е фото и скрин статьи (1-е, 3-е, 5-е…) —
// маленькой карточкой справа сверху, ведущий на весь кадр (сервер монтажа: layout 'corner'; старый сервер рисует как 'full_pip').
// Видео с места, карты и своя графика — как было: им нужен весь кадр
// 23.12 «Новый вид вставок» (fx_ins_look): скрин статьи в углу не прочитать — в угол только фото, скрин остаётся крупно
if (FXN('fx_corner') && HOST_CAM) {
  let n = 0;
  for (const p of inserts) {
    if (p.kind !== 'source_media' && (p.kind !== 'screenshot' || FXN('fx_ins_look'))) continue;
    if (/\.(mp4|mov|webm|mkv|m4v)$/i.test(String(p.path || ''))) continue;
    if (n++ % 2 === 0) p.layout = 'corner';
  }
}
for (const p of placed) if (p.dur_ms < 2000 && p.kind !== 'stinger') missed.push({ marker: p.marker, why: p.why || 'слишком близко к соседней вставке' });
// 05.12 «Не дольше 30 с одному в кадре» (fx_max_host, Алекс: «голым в кадре дольше 30 с не держать»): где ведущий без вставок дольше 30 с,
// ставим на 6 с картинку ЭТОЙ ЖЕ темы, ведущий — в окошке в углу (говорит дальше). Сначала — готовые фото/видео/карты темы, которые не
// встали (слишком близко к соседней, в мнении, фраза не найдена), потом — уже показанные фото/видео темы ещё раз (не больше 2 раз каждое).
// Цитаты, цифры, скрины и посты не берём: они про конкретную фразу. Картинок у темы нет — ведущий остаётся в кадре, ничего не выдумываем.
// Любая ошибка — монтаж как без этого правила.
const MAXH = FXN('fx_max_host');
const fills = [];
if ((MAXH || F40) && HOST_CAM) try {
  const LIMIT = 30000, FILL = 6000;
  const PICT = ['source_media', 'wikimedia', 'stock', 'map'];
  const segOfMk = {}; segs.forEach((sg, i) => { for (const mm of String(sg.text || '').matchAll(/\[(\d+)\]/g)) segOfMk[mm[1]] = i; });
  const starts = [];
  for (const ch of (Array.isArray(script.chapters) ? script.chapters : [])) { const si = segIdxOf(String(ch.anchor || '')); const p = chapPos.get(String(ch.anchor || '')); if (si >= 0 && p !== undefined && inKeep(W[p].s)) starts.push({ si, t: toOut(W[p].s) }); }
  starts.sort((a, b) => a.t - b.t);
  const segAtT = (tt) => { let si = starts.length ? starts[0].si : 0; for (const s of starts) if (s.t <= tt) si = s.si; return si; };
  const pool = {};
  const addC = (mk, file, pri) => { const si = segOfMk[String(mk)]; if (si === undefined || !file || !PICT.includes(String(file.kind)) || (pool[si] || []).some(x => x.mk === String(mk))) return; (pool[si] = pool[si] || []).push({ mk: String(mk), file, pri, used: 0 }); };
  for (const ms of missed) if (!NOT_READ.includes(ms.why)) addC(ms.marker, byMarker[String(ms.marker)], 0);   // о непрочитанном картинок не ставим
  for (const p of inserts) addC(p.marker, byMarker[String(p.marker)], 1);
  // 23.12 (задача 77, fx_media) свежие фото того же сюжета (script.spares, медиатека Студии) — раньше, чем второй показ уже виденного
  if (FXN('fx_media') && Array.isArray(script.spares)) script.spares.forEach((x, i) => { const si = x && typeof x.seg === 'number' ? x.seg : -1; if (Number.isInteger(si) && si >= 0 && x.path) (pool[si] = pool[si] || []).push({ mk: 'ф' + (i + 1), file: { kind: 'source_media', path: String(x.path), spec: { badge: String(x.badge || '') } }, pri: 0.5, used: 0 }); });
  const nextPic = (si) => { const c = (pool[si] || []).filter(x => (x.pri < 1 ? x.used < 1 : x.used < 2)).sort((x, y) => x.pri - y.pri || x.used - y.used)[0]; if (c) c.used++; return c; };
  const fillOf = (c, at, dur) => { const spec = typeof c.file.spec === 'string' ? JSON.parse(c.file.spec || '{}') : (c.file.spec || {});
    return { marker: c.pri < 1 ? c.mk : c.mk + 'п' + c.used, kind: c.file.kind, path: c.file.path, at_ms: Math.round(at), dur_ms: Math.round(dur), layout: 'full_pip', badge: spec.badge || '', conf: 1, fill: true }; };
  if (F40) {   // первые 40 секунд: картинка с нулевой, один в кадре — не дольше 10 с (готовые картинки этой же новости по 5 с)
    const H = 40000, ALONE = 10000, LEN = 5000, main = inserts.filter(p => !['chapter', 'stinger', 'lower', 'callout'].includes(p.kind)), f = main[0];
    const shut = inserts.filter(p => !['lower', 'callout'].includes(p.kind));   // заставка темы — тоже не «один в кадре»: поверх неё картинку не ставим
    if (f && f.at_ms <= 4000 && PICT.includes(f.kind)) { f.dur_ms = Math.min(f.dur_ms + f.at_ms, Math.max(f.dur_ms, 9000)); f.at_ms = 0; f.layout = 'full_pip'; }
    else if (!f || f.at_ms >= 2300) { const c = nextPic(segAtT(0)); if (c) fills.push(fillOf(c, 0, f ? Math.min(LEN, f.at_ms - 300) : LEN)); }
    const holes = []; let end = 0;
    for (const [a, b] of shut.concat(fills).map(p => [p.at_ms, p.at_ms + p.dur_ms]).sort((x, y) => x[0] - y[0])) { if (a - end > ALONE && end < H) holes.push([end, a]); end = Math.max(end, b); }
    if (end < H && total - end > ALONE) holes.push([end, total]);
    for (const [a, b] of holes) for (let t0 = a; t0 < H && b - t0 > ALONE;) {
      const at = t0 + Math.min(4000, (b - t0 - LEN) / 2);
      if (at + LEN > b - 1000 || at > total - 4000) break;
      const c = nextPic(segAtT(at)); if (!c) break;
      fills.push(fillOf(c, at, LEN)); t0 = at + LEN;
    }
  }
  const cover = inserts.concat(fills).map(p => [p.at_ms, p.at_ms + p.dur_ms]).sort((a, b) => a[0] - b[0]);
  const free = []; let last = 0;
  if (MAXH) { for (const [a, b] of cover) { if (a - last > LIMIT) free.push([last, a]); last = Math.max(last, b); } if (total - last > LIMIT) free.push([last, total]); }
  for (const [a, b] of free) {
    let t0 = a;
    while (b - t0 > LIMIT) {
      const at = t0 + Math.min(15000, (b - t0 - FILL) / 2);
      if (at + FILL > b - 1500 || at > total - 4000) break;
      const si = segAtT(at);
      const c = (pool[si] || []).filter(x => (x.pri < 1 ? x.used < 1 : x.used < 2)).sort((x, y) => x.pri - y.pri || x.used - y.used)[0];
      if (!c) break;
      c.used++;
      const spec = typeof c.file.spec === 'string' ? JSON.parse(c.file.spec || '{}') : (c.file.spec || {});
      fills.push({ marker: c.pri < 1 ? c.mk : c.mk + 'п' + c.used, kind: c.file.kind, path: c.file.path, at_ms: Math.round(at), dur_ms: FILL, layout: 'full_pip', badge: spec.badge || '', conf: 1, fill: true });
      t0 = at + FILL;
    }
  }
  for (const f of fills) inserts.push(f);
  inserts.sort((x, y) => x.at_ms - y.at_ms);
  const usedMk = new Set(fills.map(f => f.marker));
  for (let q = missed.length - 1; q >= 0; q--) if (usedMk.has(String(missed[q].marker))) missed.splice(q, 1);
} catch (e) { for (const f of fills) { const i = inserts.indexOf(f); if (i >= 0) inserts.splice(i, 1); } fills.length = 0; }
// --- слова в новом времени (для субтитров) ---
// 25.12 (задача 86, с «Субтитрами по сценарию»): слово, чей звук вырезан (дубль начинался ровно на склейке), на экране не показываем:
// в ролике 25.12 шло «говорит: настоящее «В настоящее время». Слышно меньше пятой части слова — нет и в субтитрах
const GHOST = FXN('fx_sub_fix'), heard = (d, w) => !GHOST || (w.e - w.s < 60 ? d > 0 : d >= 0.2 * (w.e - w.s));
const words = W.filter(w => inKeep(w.s) && heard(toOutH(w.e) - toOutH(w.s), w)).map(w => ({ w: w.t, s: Math.round(toOut(w.s)), e: Math.round(toOut(w.s) + toOutH(w.e) - toOutH(w.s)) }));   // конец слова — без вклейки посередине
const fmtSrt = (ms) => { const h = Math.floor(ms / 3600000), m = Math.floor(ms % 3600000 / 60000), s = Math.floor(ms % 60000 / 1000), x = ms % 1000; const p = (n, l = 2) => String(n).padStart(l, '0'); return p(h) + ':' + p(m) + ':' + p(s) + ',' + p(x, 3); };
const cues = []; let buf = [];
for (const w of words) { buf.push(w); const txt = buf.map(b => b.w).join(' '); if (txt.length > 38 || buf.length >= 7 || /[.!?…]$/.test(w.w) || (w.e - buf[0].s) > 3500) { cues.push(buf); buf = []; } }
if (buf.length) cues.push(buf);
const srt = cues.map((c, i) => (i + 1) + '\n' + fmtSrt(c[0].s) + ' --> ' + fmtSrt(c[c.length - 1].e) + '\n' + c.map(b => b.w).join(' ')).join('\n\n') + '\n';
// --- шортсы ---
const shorts = [];
cur = 0;
// Ведущий часто говорит мнение своими словами («Мой взгляд. Россия — нефтяная держава» → «Ну, знаете, Россия — это нефтяная держава»).
// Шортс ищем только внутри своего сюжета (начала сюжетов — по главам), якорь — точно, нечётко, нечётко с любого из первых трёх слов.
// Не нашлось начало (или конец) — отмеряем по длине этого куска в сценарии от найденного конца (или начала), по границе предложения.
function findFuzzyLoose(phrase, from, until) {
  const A = norm(phrase).slice(0, 8).map(stem); if (A.length < 3) return null;
  const thr = Math.max(3, Math.ceil(A.length * 0.5)); const L = A.length + 4;
  for (let p = Math.max(0, from); p < Math.min(WS.length, until || WS.length); p++) {
    if (!A.slice(0, 3).some(x => sameL(WS[p], x))) continue;
    const win = WS.slice(p, p + L); const sc = lcsL(A, win);
    if (sc >= thr) { let end = p; for (let k = 0; k < win.length; k++) if (A.some(x => sameL(x, win[k]))) end = p + k; return { p, end, sc, len: A.length }; }
  }
  return null;
}
const findAnchor = (phrase, from, until) => { const r = findOne(phrase, from, 80); if (r && r.pick.p < (until || WS.length)) return r.pick; return findFuzzy(phrase, from, false, until) || findFuzzyLoose(phrase, from, until); };
const segOfPhrase = (phrase) => { const a = norm(phrase).join(' '); return a ? segs.findIndex(sg => plainOf(sg.text).includes(a)) : -1; };
const segStart = new Map();   // сюжет → слово в расшифровке, где он начался (по найденным главам)
for (const ch of (Array.isArray(script.chapters) ? script.chapters : [])) { const si = segIdxOf(String(ch.anchor || '')); const p = chapPos.get(String(ch.anchor || '')); if (si >= 0 && p !== undefined) segStart.set(si, p); }
const regionOf = (phrase) => {
  const si = segOfPhrase(phrase); if (si < 0) return [0, WS.length];
  let a = 0, b = WS.length;
  for (let k = si; k >= 0; k--) if (segStart.has(k)) { a = segStart.get(k); break; }
  for (let k = si + 1; k < segs.length; k++) if (segStart.has(k)) { b = segStart.get(k); break; }
  return [Math.max(0, a - 20), Math.min(WS.length, b + 40)];
};
const SW = norm(segs.map(sg => String(sg.text || '').replace(/\[\d+\]/g, ' ')).join(' '));
const spanWords = (sa, ea) => {   // сколько слов в сценарии от начала до конца шортса
  const a = norm(sa).slice(0, 3), e = norm(ea).slice(-3); if (!a.length || !e.length) return 0;
  const at = (seq, from) => { for (let i = from; i <= SW.length - seq.length; i++) if (seq.every((x, k) => SW[i + k] === x)) return i; return -1; };
  const i0 = at(a, 0); if (i0 < 0) return 0; const i1 = at(e, i0); return i1 < 0 ? 0 : i1 + e.length - i0;
};
const sentEnd = (p) => { for (let k = p; k < Math.min(W.length, p + 14); k++) if (/[.!?…]$/.test(W[k].t)) return k; return p; };
const sentStart = (p) => { for (let k = p; k < Math.min(W.length, p + 14); k++) if (k > 0 && /[.!?…]$/.test(W[k - 1].t)) return k; return p; };
const opShorts = new Set();   // шортсы из мнения: в мета — сказанный текст (для текстов публикации)
// 02.01.27 (задача 101): за декабрь молча пропали 7 нарезок из 57, чаще всего — мнение, которого ведущий к этому сюжету не сказал. Теперь такая нарезка собирается
// из фактов того же сюжета (shorts_facts), а если не вышло совсем — номер и причина видны в «Превью» (shorts_missed)
let shortsMissed = []; const shortsFacts = [], again = [];
const putShort = (i, sh, a, bEnd, opr) => {   // слова a…bEnd → шортс; пусто — вышел, иначе почему нет
  const gapB = a > 0 ? W[a].s - W[a - 1].e : 1000, gapA = W[bEnd + 1] ? W[bEnd + 1].s - W[bEnd].e : 1000;   // запас тишины, не залезая в соседнее слово
  const s0 = W[a].s - Math.min(150, Math.max(0, gapB - 40)), s1 = W[bEnd].e + Math.min(350, Math.max(0, gapA - 40));
  const ranges = keep.filter(k => (k[2] || 1) === 1).map(([x, y]) => [Math.max(x, s0), Math.min(y, s1)]).filter(([x, y]) => y - x > 150);
  const dur = ranges.reduce((s, [x, y]) => s + (y - x), 0);
  if (dur < 8000 || dur > 180000) return dur < 8000 ? 'короче 8 секунд' : 'длиннее 3 минут';
  const loc = (t) => { let acc = 0; for (const [x, y] of ranges) { if (t < x) return acc; if (t <= y) return acc + (t - x); acc += y - x; } return acc; };
  const sw = W.filter(w => w.s >= s0 && w.e <= s1 && ranges.some(([x, y]) => w.s >= x && w.s <= y) && heard(loc(w.e) - loc(w.s), w)).map(w => ({ w: w.t, s: Math.round(loc(w.s)), e: Math.round(loc(w.e)) }));
  if (opr) opShorts.add('short_' + (i + 1));
  shorts.push({ name: 'short_' + (i + 1), title: sh.title || ('Шортс ' + (i + 1)), ranges: ranges.map(([x, y]) => ({ in_ms: Math.round(x), out_ms: Math.round(y) })), words: sw, dur_ms: dur });
  return '';
};
const shortFacts = (si) => {   // факты сюжета: от первых слов текста до мнения, следующей темы или конца фразы не позже 60-й секунды
  if (!segStart.has(si)) return null;
  const a = segStart.get(si), o = OPR.find(x => x.seg === si); let k = -1;
  for (let q = si + 1; q < segs.length; q++) if (segStart.has(q) && segStart.get(q) > a) { k = q; break; }
  let b = (o ? o.a : k >= 0 ? headline(k, segStart.get(k)) : W.length) - 1;
  while (b > a + 8 && !(/[.!?…]$/.test(W[b].t) && W[b].e - W[a].s <= 60000)) b--;
  if (b <= a + 8) return null;
  const both = shorts.reduce((z, x) => z + x.ranges.reduce((y, r) => y + Math.max(0, Math.min(W[b].e, r.out_ms) - Math.max(W[a].s, r.in_ms)), 0), 0);
  return both > (W[b].e - W[a].s) * 0.4 ? null : [a, b];   // это уже есть в другом шортсе
};
(Array.isArray(script.shorts) && !(dir.shorts !== undefined && dir.shorts !== null && dir.shorts !== '' && Number(dir.shorts) === 0) ? script.shorts : []).forEach((sh, i) => {   // 06.12: «Шортсов» = 0 у направления — шортсов нет
  // шортс из мнения (opinion_of — номер сюжета): весь блок мнения, от конца фактов до начала следующего сюжета;
  // хвост-связку к следующему сюжету отрезаем по концу фразы; длиннее ~3 мин — тоже по концу фразы
  const ok = Number(sh.opinion_of) >= 1 ? Math.round(Number(sh.opinion_of)) : 0;
  const lost = (why, si) => { shortsMissed.push({ n: i + 1, title: String(sh.title || ('Шортс ' + (i + 1))).slice(0, 120), why }); if (si >= 0) again.push([i, sh, si]); };   // si — сюжет, из фактов которого можно собрать вместо мнения
  if (SKIP && UNREAD.has(ok ? ok - 1 : segOfPhrase(sh.start_anchor || ''))) return lost('его сюжет не прочитан');   // шортс из пропущенного сюжета
  const opr = ok ? OPR.find(x => x.seg === ok - 1) : null;
  if (ok && !opr) return lost('мнения к этому сюжету в записи нет', ok - 1);
  let opEnd = -1;
  if (opr) {
    opEnd = opr.b - 1;
    for (let q = opr.b - 1; q > opr.a + 8; q--) if (/[.!?…]$/.test(W[q].t)) { opEnd = q; break; }
    while (opEnd > opr.a + 8 && W[opEnd].e - W[opr.a].s > 170000) { let q = opEnd - 1; while (q > opr.a + 8 && !/[.!?…]$/.test(W[q].t)) q--; opEnd = q; }
  }
  const n = opr ? 0 : Math.round(spanWords(sh.start_anchor || '', sh.end_anchor || '') * wordRatio);
  const [r0, r1] = regionOf(sh.start_anchor || '');
  let a = opr ? { p: opr.a } : findAnchor(sh.start_anchor || '', r0, r1);
  let b = opr ? { end: opEnd } : a ? findAnchor(sh.end_anchor || '', a.p, Math.min(WS.length, Math.max(r1, a.p + n * 2))) : findAnchor(sh.end_anchor || '', r0, r1);
  if (!a && b && n) a = { p: sentStart(Math.max(r0, b.end - n)) };
  if (a && !b && n) b = { end: Math.min(W.length - 1, a.p + n) };
  if (!a || !b || b.end <= a.p) return lost('его первых или последних слов в записи не нашлось');
  const bEnd = opr ? b.end : sentEnd(b.end);
  const why = putShort(i, sh, a.p, bEnd, opr);
  if (why) lost(why, opr && why.startsWith('короче') ? ok - 1 : -1);
});
for (const [i, sh, si] of again) {
  const f = shortFacts(si);
  if (f && !putShort(i, sh, f[0], f[1], null)) { shortsFacts.push(i + 1); shortsMissed = shortsMissed.filter(x => x.n !== i + 1); }
}
shorts.sort((x, y) => Number(x.name.slice(6)) - Number(y.name.slice(6)));
// --- главы для описания YouTube ---
const mmss = (ms) => { const t = Math.floor(ms / 1000); return Math.floor(t / 60) + ':' + String(t % 60).padStart(2, '0'); };
const chapters = [];
for (const ch of (Array.isArray(script.chapters) ? script.chapters : [])) {
  let cp = chapAt(String(ch.anchor || '')); if (cp < 0 || !inKeep(W[cp].s)) continue;
  cp = headAt(String(ch.anchor || ''), cp);
  const g = GAPS.find(x => cp > 0 && W[cp - 1].e <= x.T && x.T <= W[cp].s);   // 28.12: глава на YouTube — с перехода и заголовка темы, а не после них
  chapters.push({ t: g ? toOut(g.T) - GAP_MS : toOut(W[cp].s), h: ch.heading });
}
chapters.sort((a, b) => a.t - b.t); if (chapters.length) chapters[0].t = 0;
const chaptersText = chapters.length >= 3 ? chapters.map(c => mmss(c.t) + ' ' + c.h).join('\n') : '';
const cutMs = (full[1] - full[0]) - total;
const brand = { brand_color: dir.brand_color || '#111111', accent_color: dir.accent_color || '#E53935', logo_url: dir.logo_url || '', channel: dir.name || '', title: String(script.title || script.yt_title || '').slice(0, 90) };
// 14.12 (задача 47): места для проверки глазами — сервер монтажа собирает из них короткую нарезку (review.mp4, ~5–6 с на место),
// «Превью» даёт ссылку: Алекс смотрит 1–3 минуты вместо всего выпуска. prio: 1 — твой вырез, 2 — второй заход / повтор слова,
// 3 — вставка под вопросом, 5 — вырезанный дубль (мат добавляет сервер монтажа, prio 4). Мест больше 25 — сначала важные.
const REVIEW = [];
try {
  const say = (t) => String(t || '').replace(/\s+/g, ' ').trim().slice(0, 42);
  for (const c of MANUAL) REVIEW.push({ at_ms: Math.round(toOut(c[0])), why: 'твой вырез', prio: 1 });
  for (const h of hidden) if (h.kind !== 'пауза в слове') REVIEW.push({ at_ms: Math.round(toOut(h.at)), why: 'запинка (' + h.kind + '): «' + say(h.text) + '»', prio: 2 });
  for (const p of inserts) if (p.conf != null && p.conf < 0.8 && !['chapter', 'stinger'].includes(p.kind)) REVIEW.push({ at_ms: p.at_ms, why: 'вставка №' + p.marker + ' — место под вопросом', prio: 3 });
  const said = new Map(repeats.map(r => [Math.round(r.at / 1000), r]));
  for (const d of saDoubt) REVIEW.push({ at_ms: Math.round(toOut(d.from)), why: 'похоже на дубль (не вырезал): «' + say(W.filter(w => w.s >= d.from && w.s < d.till).map(w => w.t).join(' ')) + '»', prio: 4 });   // 18.12 дубли по сценарию: неуверенно — не режем, а показываем
  for (const c of retakes) { if (MANUAL.some(m => m[0] === c[0])) continue; const r = said.get(Math.round(c[0] / 1000)); REVIEW.push({ at_ms: Math.round(toOut(c[0])), why: 'вырезал дубль' + (r ? ': «' + say(r.text) + '»' : ''), prio: 5 }); }
} catch (e) { REVIEW.length = 0; }
if (EAR && Array.isArray(EAR.review)) REVIEW.splice(0, REVIEW.length, ...EAR.review);   // 22.12 «слух»: человеку остались только эти места
const edl = { episode_id: ep.id, source: 'raw.mp4', keep: keep.map(([a, b, sp]) => Object.assign({ in_ms: Math.round(a), out_ms: Math.round(b) }, (sp || 1) > 1 ? { speed: sp } : {})), inserts, shorts, srt, duration_ms: Math.round(total), brand,
  sfx: FX('fx_sfx'), bleep: FX('fx_bleep'), pip_docs: FXN('fx_pip_docs'), exit_fx: FXN('fx_exit'), zoom: FX('fx_zoom') ? 'auto' : 'off', denoise: FX('fx_denoise'), shorts_layout: FX('fx_shorts_fit') ? 'auto' : 'crop',
  pip_mix: FXN('fx_pip_mix'),   // ведущий в окошке 60/40 (04.12): окошко и сдвиг карточки — у всех вставок с окошком
  pip_look: FXN('fx_ins_look') ? 2 : 1,   // 23.12 «Новый вид вставок»: окошко ведущего со скруглением, лицо крупнее
  ...(FXN('fx_sub_fix') ? { say: segs.map(sg => ((sg.heading ? String(sg.heading) + '. ' : '') + String(sg.text || '')).slice(0, 20000)) } : {}),   // 23.12 «Субтитры по сценарию»: имена, названия и числа на экране — как в сценарии; 25.12 — и заголовки сюжетов: их читают вслух
  short_look: FXN('fx_short_inserts') ? 2 : 1,   // 23.12 «Вставки в шортсах»: шортс собирается со вставками длинного, шаблоны 9:16
  stinger_intro: STING && !F40, ...(F40 ? { no_intro: true } : {}),   // 05.12: заставка выпуска — «Радар» (сервер монтажа)
  gaps: GAPS.map(g => ({ at_ms: Math.round(g.h), dur_ms: GAP_MS })),   // 05.12: вклейки под «Радар» без паузы (сервер монтажа)
  soft_cuts: FX('fx_soft_cuts'),   // мягкие склейки (04.12): звук на стыке плавно уходит и возвращается за 15 мс
  file_check: FXN('fx_file_check'),   // проверка готового файла FFmpeg на сервере монтажа (03.12, 10д п. 3)
  audio_master: FXN('fx_audio_master'),   // 18.12 (Главный план 6.1): второй проход звука — −14 LUFS, пик ≤ −1 dBTP (сервер монтажа)
  keyguard: FXN('fx_keyguard'),   // 06.12 NODA: замазывать ключи и токены на записи экрана (сервер монтажа, Tesseract)
  chunk_cache: FXN('fx_fast_redo'),   // пересборка только изменённых кусков (03.12): после проверки кадров и с монтажного стола
  chunk_by_cuts: FX('fx_chunk_by_cuts'),   // 10.12: куски по склейкам записи — правка пересобирает свой кусок, «Пересобрать» берёт готовое у прошлого номера (сервер монтажа)
  ...(FX('fx_short_chunks') ? { chunk_s: 120 } : {}),   // 15.12: куски по 2 мин записи вместо 4 — правка на монтажном столе пересобирает кусок вдвое короче (сервер монтажа)
  ...(FX('fx_render_par') ? {} : { par: 0 }),   // 25.12 «Быстрая сборка» выключена: куски, звук и проверки — по очереди, как раньше (сервер монтажа)
  stinger_quiet: FX('fx_stinger_quiet'),   // 14.12: под «Радаром» и заставкой в начале — без микрофона ведущего (сервер монтажа)
  review_reel: FX('fx_review_reel'), review: REVIEW,   // 14.12: нарезка мест для проверки (сервер монтажа → «Превью»)
  words: words.map(w => [w.s, w.e, w.w]) };   // слова в новом времени: субтитры с подсветкой активного слова
const low_conf = inserts.filter(p => p.conf < 0.8).map(p => ({ marker: p.marker, at_ms: p.at_ms, conf: p.conf })); // неуверенные места → человеку на проверку
const stats = { total_ms: Math.round(total), cut_ms: Math.round(cutMs), cuts: merged.length, manual_cuts: MANUAL.length, hidden_cuts: hidden.map(h => ({ at_ms: Math.round(toOut(h.at)), kind: h.kind, text: String(h.text).slice(0, 80) })), inserts_placed: inserts.length, inserts_missed: missed, low_conf, shorts: shorts.length, settings: { cut_pauses: CUT_PAUSES, cut_retakes: CUT_RETAKES, pause_cut_ms: PAUSE_MS, pause_keep_ms: KEEP_MS }, speedups: speedSegs.length, screen_share: SCREEN };
stats.retakes = retakes.length;
if (SALIGN) stats.script_align = SA ? { jumps: SA.jumps, found: saFound.length, doubt: saDoubt.length, doubts: saDoubt.slice(0, 30).map(d => ({ from: d.from, till: d.till, conf: Math.round(d.conf * 100) / 100 })) } : { off: 'выравнивание не вышло — дубли как раньше' };   // 18.12 дубли по сценарию
// 15.12 (задача 50): точные слова — сверка AssemblyAI с GigaAM на сервере монтажа («Точные слова (GigaAM)» перед «Расшифровка готова»)
stats.local_asr = (() => { try { const l = tr.local_asr; if (!l) return null; return { status: l.status, model: l.model, asr_s: l.asr_s, waited_s: l.waited_s, speed_x: l.speed_x, retimed: l.retimed_n, inserted: l.inserted_n, suspect: l.suspect || null, error: l.error ? String(l.error).slice(0, 200) : null, inserted_at: (l.inserted || []).slice(0, 20).map(x => ({ at_ms: Math.round(toOut(x.at)), text: x.text, why: x.why })) }; } catch (e) { return null; } })();
if (EAR) stats.ear = EAR.stats || null;   // 22.12: сколько склеек чистых, что вырезано и возвращено по звуку
if (SKIP) stats.skipped = [...UNREAD].sort((a, b) => a - b).map(i => ({ n: i + 1, title: String(segs[i].heading || '').slice(0, 120) }));   // 25.12: сюжеты, которых в записи нет — для «Превью» и памяти выпусков
if (shortsMissed.length) stats.shorts_missed = shortsMissed;
if (shortsFacts.length) stats.shorts_facts = shortsFacts;
if (F40) stats.first40 = inserts.filter(p => p.at_ms < 40000 && !['chapter', 'stinger', 'lower', 'callout'].includes(p.kind)).length;   // 29.12: картинок в первые 40 секунд
stats.host_fills = fills.length;   // 05.12: сколько раз сработало «не дольше 30 с одному в кадре»
stats.stingers = inserts.filter(p => p.kind === 'stinger').length; stats.stinger_gaps = GAPS.length;   // 05.12: сколько «Радаров» встало между темами
stats.repeats = repeats.map(r => ({ at_ms: Math.round(toOut(r.at)), kind: r.kind, text: r.text.slice(0, 100) }));   // повторы вне сценария (04.12)   // дубли (перечитанные фразы) — для разбора речи
if (OPS.length) { stats.opinion = OPR.map(r => ({ seg: r.seg + 1, from_ms: Math.round(r.a_ms), to_ms: Math.round(r.b_ms) })); stats.opinion_missed = OPS.length - OPR.length; }
const credits = [...new Set(ins.filter(r => inserts.some(p => p.marker === String(r.marker))).map(r => r.note).filter(Boolean))];
const meta = { stats, chapters_text: chaptersText, credits, shorts: shorts.map(x => Object.assign({ name: x.name, title: x.title },
  opShorts.has(x.name) ? { opinion: true, text: x.words.map(w => w.w).join(' ').slice(0, 1500) } : shortsFacts.includes(Number(x.name.slice(6))) ? { text: x.words.map(w => w.w).join(' ').slice(0, 1500) } : {})) };
if (PY) try {   // 22.12 сверка с планом на Python: stats.plan_py = {same, diff}; на монтаж не влияет
  const J = (o) => JSON.parse(JSON.stringify(o)), bad = [];
  const cmp = (a, b, at) => {
    if (bad.length >= 8) return;
    if (Array.isArray(a) && Array.isArray(b)) { if (a.length !== b.length) bad.push(at + ': ' + a.length + ' → ' + b.length); for (let i = 0; i < Math.min(a.length, b.length); i++) cmp(a[i], b[i], at + '[' + i + ']'); return; }
    if (a && b && typeof a === 'object' && typeof b === 'object' && !Array.isArray(a) && !Array.isArray(b)) { for (const k of new Set([...Object.keys(a), ...Object.keys(b)])) cmp(a[k], b[k], at ? at + '.' + k : k); return; }
    if (a !== b) bad.push(at + ': ' + String(JSON.stringify(a)).slice(0, 80) + ' → ' + String(JSON.stringify(b)).slice(0, 80));
  };
  if (PY_OK) cmp(J({ edl, chapters_text: chaptersText, stats, credits, shorts: meta.shorts }), { edl: PY.plan.edl, chapters_text: PY.plan.chapters_text, stats: PY.plan.stats, credits: PY.plan.meta.credits, shorts: PY.plan.meta.shorts }, '');
  const err = PY_OK ? null : String((PY.error && (PY.error.message || PY.error)) || 'ответа нет').slice(0, 300);
  stats.plan_py = { v: PY.version || null, ms: PY.ms || null, same: PY_OK && !bad.length, diff: bad, error: err };
} catch (e) { stats.plan_py = { same: false, diff: [], error: 'сверка не вышла: ' + String(e && e.message || e).slice(0, 200) }; }
const b64 = (o) => Buffer.from(JSON.stringify(o), 'utf8').toString('base64');
return [{ json: { episode_id: ep.id, edl, chapters_text: chaptersText, stats, edl_b64: b64(edl), meta_b64: b64(meta) } }];
