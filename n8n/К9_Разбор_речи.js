// Разбор речи (03.12, план 10г, п. 4): сценарий против того, что ведущий сказал на самом деле (edl.words после монтажа). Без Claude — только код.
// Три показателя, без общей «оценки»: точность фактов (сколько слов фактов сказано по тексту), доля своих слов в мнении, дубли на минуту.
// Ещё: сверка цифр (сказал 35%, в сценарии 44% — флаг), темп, обороты, которые ведущий добавляет сам, и обороты сценария, которые он пропускает.
// Ошибка в одной записи не ломает остальные: строка сохраняется с error и больше не разбирается.
// VERSION: поменял разбор — подними номер (и в запросе «Записи без разбора»): записи за 30 дней пересчитаются сами.
// v3 (03.12, вечер): ещё слова-паразиты («в принципе», «ну», «вот», «как бы»… — только не из сценария), запинки («медуза медуза», оборванное слово)
// и остановки (где монтаж вырезал паузу или перечитанное: секунды и слова вокруг). Время — в готовом видео (как на YouTube).
const VERSION = 3;
function b64(o) { return Buffer.from(JSON.stringify(o), 'utf8').toString('base64'); }

function analyze(r) {
  const J = v => (typeof v === 'string' ? JSON.parse(v || '{}') : (v || {}));
  const script = J(r.script), edl = J(r.edl), meta = J(r.meta), st = meta.stats || {};
  const segs = Array.isArray(script.segments) ? script.segments.filter(s => s && typeof s === 'object') : [];
  const W = (edl.words || []).map(([s, e, w]) => ({ s, e, w: String(w || '') }));
  if (!segs.length || !W.length) throw new Error('нет сценария или слов записи');
  const opR = (Array.isArray(st.opinion) ? st.opinion : []).filter(x => x && x.to_ms > x.from_ms);
  const inOp = (ms) => opR.find(x => ms >= x.from_ms && ms < x.to_ms);
  const total = Number(st.total_ms) || (W.length ? W[W.length - 1].e : 0), cut = Number(st.cut_ms) || 0;
  const opMs = opR.reduce((a, x) => a + x.to_ms - x.from_ms, 0);

  // --- слова: как в К5 (числа словами и цифрами — одно и то же), у каждого токена — исходное слово и значение числа с дробью ---
  const Wf = W.filter(w => !inOp(w.s));
  const S = scriptTokens(segs), P = spokenTokens(Wf);
  const al = align(S.map(t => t.n), P.map(t => t.n));
  const matched = al.pairs.length;
  const facts_pct = S.length ? Math.round(matched / S.length * 1000) / 10 : null;

  // --- сверка цифр: число сценария, которое не совпало, и рядом в речи другое число — флаг; совпало, но дробь другая — тоже флаг ---
  const sMatch = new Int32Array(S.length).fill(-1), pMatch = new Int32Array(P.length).fill(-1);
  for (const [i, j] of al.pairs) { sMatch[i] = j; pMatch[j] = i; }
  const flags = []; let numsTotal = 0, numsOk = 0, numsUnknown = 0;
  const ctx = (i) => S.rawWords.slice(Math.max(0, S[i].ri - 6), S[i].ri + 6).join(' ');   // как в тексте сценария
  const shown = (T, t) => (t.cut ? T.rawWords.slice(t.ri, t.ri + 2).join(' ') : t.raw);   // «400 тысяч», «тридцать пять» — число целиком
  for (let i = 0; i < S.length; i++) {
    if (!/^\d+$/.test(S[i].n)) continue;
    numsTotal++;
    const j = sMatch[i];
    if (j >= 0) {
      const a = S[i].val, b = P[j].val;
      if (S[i].exact && P[j].exact && a !== b) {   // оба записаны цифрами и отличаются дробью (6,1 и 6,4); словами дробь не сверить
        flags.push({ script: shown(S, S[i]), said: shown(P, P[j]), context: ctx(i), at_ms: P[j].s });
      } else numsOk++;
      continue;
    }
    // промежуток в речи между соседними совпавшими словами
    let i0 = i - 1; while (i0 >= 0 && sMatch[i0] < 0) i0--;
    let i1 = i + 1; while (i1 < S.length && sMatch[i1] < 0) i1++;
    const j0 = i0 >= 0 ? sMatch[i0] + 1 : 0, j1 = i1 < S.length ? sMatch[i1] : P.length;
    const near = [];
    for (let j2 = j0; j2 < j1 && j2 < j0 + 12; j2++) if (pMatch[j2] < 0 && /^\d+$/.test(P[j2].n)) near.push(P[j2]);
    const year = (x, y) => x >= 1900 && x <= 2100 && y < 100 && x % 100 === y;   // «сорок третьего» = 1943
    const eq = p => p.n === S[i].n || year(+S[i].n, +p.n) || year(+p.n, +S[i].n);
    if (near.some(eq)) { numsOk++; continue; }   // то же число рядом, просто слова разошлись
    const other = near[0];
    if (other && j1 - j0 <= 5 && i1 - i0 <= 5) flags.push({ script: shown(S, S[i]), said: shown(P, other), context: ctx(i), at_ms: other.s });   // замена на месте, а не далёкое число
    else numsUnknown++;
  }

  // --- мнение: секунды и доля своих слов (слов не из тезисов; служебные слова короче 3 букв не в счёт) ---
  let opinion_own_pct = null, opWords = 0, opOwn = 0;
  if (opR.length) {
    for (const x of opR) {
      const th = new Set();
      for (const t of ((segs[x.seg - 1] || {}).opinion || [])) for (const w of words(String(t))) if (w.length >= 3) th.add(stem(w));
      for (const w of W) if (w.s >= x.from_ms && w.s < x.to_ms) for (const t of words(w.w)) if (t.length >= 3) { opWords++; if (!th.has(stem(t))) opOwn++; }
    }
    opinion_own_pct = opWords ? Math.round(opOwn / opWords * 1000) / 10 : null;
  }

  // --- обороты: что ведущий добавляет сам (вставки в речи вне текста, повторяются) и что из сценария всегда пропускает ---
  const runs = (flags_, toks) => { const res = []; let a = -1; for (let k = 0; k <= toks.length; k++) { const free = k < toks.length && flags_[k] < 0; if (free && a < 0) a = k; if (!free && a >= 0) { res.push([a, k]); a = -1; } } return res; };
  const PROPER = new Set();   // имена и названия: слова, которые в сценарии пишутся с большой буквы не в начале фразы
  for (const t of S) if (t.cap && !t.first) PROPER.add(stem(clean(t.raw)));
  const grams = (toks, a, b, cnt, script) => {
    const U = [];   // исходные слова промежутка, по порядку
    for (let k = a; k < b; k++) if (!U.length || U[U.length - 1].ri !== toks[k].ri) U.push(toks[k]);
    for (let n = 2; n <= 3; n++) for (let k = 0; k + n <= U.length; k++) {
      const g = U.slice(k, k + n), ws = g.map(t => clean(t.raw));
      if (ws.some(w => !w || /\d/.test(w)) || g.some(t => t.cut)) continue;
      if (script && g.some(t => t.cap && (!t.first || PROPER.has(stem(clean(t.raw)))))) continue;   // имена и названия — это факты, не обороты
      if (ws.some(w => SRC.test(w))) continue;   // «пишет», «сообщает», «по данным» — ссылки на источник, их не трогаем
      if (ws.some(w => HESIT.has(w))) continue;   // «прошу прощения», «не знаю» — заминка, а не оборот
      if (!ws.some(w => !STOP.has(w) && !FILL.has(w) && w.length >= 3)) continue;
      const p = ws.join(' '); cnt.set(p, (cnt.get(p) || 0) + 1);
    }
  };
  const addCnt = new Map(); for (const [a, b] of runs(pMatch, P)) if (b - a >= 2 && b - a <= 8) grams(P, a, b, addCnt, false);
  const skipCnt = new Map(); for (const [a, b] of runs(sMatch, S)) if (b - a >= 2 && b - a <= 10) grams(S, a, b, skipCnt, true);
  const allCnt = new Map(); grams(S, 0, S.length, allCnt, true);
  const top = (m, keep, lim) => [...m].filter(keep).sort((x, y) => y[1] - x[1] || x[0].localeCompare(y[0])).slice(0, lim).map(([p, n]) => ({ p, n }));
  const added = top(addCnt, ([, n]) => n >= 2, 40);
  const skipped = top(skipCnt, ([p, n]) => n === (allCnt.get(p) || 0), 80);   // «всегда пропускает»: в этой записи ни разу не сказал; в «не писать» — из 2+ записей

  // --- v3: слова-паразиты, запинки, остановки ---
  const inScript = new Set(); for (const [, j] of al.pairs) inScript.add(Wf[P[j].ri]);   // слово записи совпало со словом сценария — не паразит
  const cw = W.map(w => clean(w.w));
  const near = (k, a, b) => W.slice(Math.max(0, k - a), k + b).map(w => w.w).join(' ');
  const minutes = Math.max(.1, total / 60000);
  const fill = []; const fCnt = new Map();
  for (let k = 0; k < W.length; k++) {
    for (const f of FILLERS) {
      const n = f.length;
      if (k + n > W.length) continue;
      let ok = true; for (let q = 0; q < n; q++) if (cw[k + q] !== f[q] || inScript.has(W[k + q])) { ok = false; break; }
      if (!ok) continue;
      const key = f.join(' ');
      if (key === 'значит' && /^(что|это|ли)$/.test(cw[k + 1] || '')) continue;   // «это значит, что» — не паразит
      if (key === 'вот' && /^(так|такой|такая|такие|этот|эта|это|эти|почему|зачем|где|как|что|и)$/.test(cw[k + 1] || '')) continue;   // «вот так», «вот почему» — по делу
      fill.push({ ms: W[k].s, w: key, ctx: near(k, 4, n + 4) }); fCnt.set(key, (fCnt.get(key) || 0) + 1);
      k += n - 1; break;
    }
  }
  const stum = [];
  for (let k = 0; k + 1 < W.length; k++) {
    const a = cw[k], b = cw[k + 1];
    if (!a || !b) continue;
    const frag = /^\.\.\.|\.\.\.$|^…|…$/.test(W[k + 1].w.trim()) || /\.\.\.$|…$/.test(W[k].w.trim());   // «...тарного» — оборванное слово
    const rep = a === b && a.length >= 2 && !REPOK.has(a) && !(inScript.has(W[k]) && inScript.has(W[k + 1]));
    const pre = a.length >= 2 && b.length >= a.length + 2 && b.startsWith(a) && !inScript.has(W[k]);   // «пре президент»
    if (rep || pre || frag) { stum.push({ ms: W[k].s, text: W[k].w + ' ' + W[k + 1].w, ctx: near(k, 4, 6) }); k++; }
  }
  const K = (edl.keep || []).map(x => ({ a: Number(x.in_ms), b: Number(x.out_ms), sp: Number(x.speed) || 1 })).filter(x => x.b > x.a).sort((x, y) => x.a - y.a);
  const stops = []; let outPos = 0;
  const around = (ms) => {   // слова до и после места в готовом видео
    let k = 0; while (k < W.length && W[k].s < ms - 30) k++;
    return { before: W.slice(Math.max(0, k - 5), k).map(w => w.w).join(' '), after: W.slice(k, k + 4).map(w => w.w).join(' ') };
  };
  for (let k = 0; k < K.length; k++) {
    const g0 = K[k];
    if (g0.sp > 1 && g0.b - g0.a >= 1500) stops.push(Object.assign({ ms: Math.round(outPos), s: Math.round((g0.b - g0.a) / 100) / 10, kind: 'screen' }, around(outPos)));
    outPos += (g0.b - g0.a) / g0.sp;
    const nx = K[k + 1];
    if (nx && nx.a - g0.b >= 1200) stops.push(Object.assign({ ms: Math.round(outPos), s: Math.round((nx.a - g0.b + 300) / 100) / 10, kind: 'cut' }, around(outPos)));
  }
  const stopsTop = stops.slice().sort((x, y) => y.s - x.s).slice(0, 20).sort((x, y) => x.ms - y.ms);
  const speech = {
    fillers: { n: fill.length, per_min: Math.round(fill.length / minutes * 100) / 100, top: [...fCnt].sort((x, y) => y[1] - x[1]).slice(0, 12).map(([w, n]) => ({ w, n })), at: fill.slice(0, 60) },
    stumbles: { n: stum.length, per_min: Math.round(stum.length / minutes * 100) / 100, at: stum.slice(0, 40) },
    stops: { n: stops.length, total_s: Math.round(stops.reduce((x, y) => x + y.s, 0)), long: stops.filter(x => x.s >= 4).length, top: stopsTop }
  };

  const rawMin = (total + cut) / 60000;
  const factsMs = Math.max(1, total - opMs);
  return {
    minutes: Math.round(total / 600) / 100,
    facts_pct, facts_words: S.length, facts_said: matched,
    numbers_total: numsTotal, numbers_ok: numsOk, numbers_unknown: numsUnknown, numbers_flags: flags.length,
    opinion_blocks: opR.length, opinion_sec: Math.round(opMs / 1000), opinion_own_pct,
    retakes: st.retakes == null ? null : Number(st.retakes), retakes_per_min: st.retakes == null || rawMin <= 0 ? null : Math.round(Number(st.retakes) / rawMin * 100) / 100,
    wpm: Math.round(P.length / (factsMs / 60000)),
    has_opinion: segs.some(s => Array.isArray(s.opinion) && s.opinion.length),
    error: '',
    data: Object.assign({ flags: flags.slice(0, 40), added, skipped, own_words: opWords, own_new: opOwn, cut_ms: cut, version: VERSION }, speech)
  };
}

// ---------- слова ----------
function words(s) { return String(s || '').toLowerCase().replace(/ё/g, 'е').replace(/[^\p{L}\p{N}\s]/gu, ' ').split(/\s+/).filter(Boolean); }
function stem(w) { return w.length > 5 ? w.slice(0, 5) : w; }
function clean(raw) { return String(raw || '').toLowerCase().replace(/ё/g, 'е').replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, '').replace(/[^\p{L}\p{N}-]/gu, ''); }
function numVal(raw) { const m = String(raw || '').match(/\d+(?:[.,]\d+)?/); return m ? Number(m[0].replace(',', '.')) : null; }
// токены: n — для сравнения (числа словами → цифры, как в К5), w — слово как есть (для оборотов), raw — исходное слово с пунктуацией
function tokenize(rawList) {
  const T = [];
  rawList.forEach((x, ri) => {
    const parts = String(x.raw).toLowerCase().replace(/ё/g, 'е').match(/\d+(?:[.,]\d+)?|[\p{L}\p{N}]+/gu) || [];   // «6,1» — одно число, «Ц-400» — «ц» и «400»
    parts.forEach((p, k) => {
      const dig = /^\d/.test(p);
      T.push(Object.assign({}, x, { w: p, ri, val: dig ? Number(p.replace(',', '.')) : null, exact: dig, first: x.first && k === 0 }));
    });
  });
  for (let k = 0; k + 1 < T.length; k++) {   // «400 000» в расшифровке — одно число: группы по три цифры отдельными словами
    const a = T[k], b = T[k + 1];
    if (a.exact && b.exact && a.ri !== b.ri && /^\d{3}$/.test(b.w) && /^\d{1,3}$/.test(a.w)) { a.val = a.val * 1000 + b.val; a.w = String(a.val); a.raw = a.raw + ' ' + b.raw; T.splice(k + 1, 1); k--; }
  }
  const canon = canonNums(T.map(t => (t.exact ? String(Math.trunc(t.val)) : t.w)));
  for (let k = 0; k + 1 < canon.length; k++) {   // «четыре тысячи», «4 тысячи» = 4000; «млн», «миллиона» — одно слово
    if (/^\d+$/.test(canon[k]) && /^тысяч/.test(canon[k + 1] || '')) { canon[k] = String(Number(canon[k]) * 1000); canon[k + 1] = ''; if (T[k].val != null) T[k].val *= 1000; }
  }
  const res = [];
  T.forEach((t, k) => {
    if (!canon[k]) { if (res.length) res[res.length - 1].cut = true; return; }   // слово вошло в число («тридцать пять» → 35)
    let n = canon[k];
    if (/^(млрд|миллиард)/.test(n)) n = 'млрд'; else if (/^(млн|миллион)/.test(n)) n = 'млн';
    if (/^\d+$/.test(n) && t.val == null) t.val = Number(n);
    res.push(Object.assign(t, { n }));
  });
  return res;
}
function scriptTokens(segs) {
  const raw = [];
  for (const sg of segs) {
    const text = String(sg.text || '').replace(/\s*\[\d+\]/g, '');
    let first = true;
    for (const x of text.split(/\s+/).filter(Boolean)) {
      raw.push({ raw: x, first, cap: /^[«"„(]*[A-ZА-ЯЁ]/.test(x) });
      first = /[.!?…]["»”)]*$/.test(x);
    }
  }
  const T = tokenize(raw); T.rawWords = raw.map(x => x.raw); return T;
}
function spokenTokens(ws) { const raw = ws.map(w => ({ raw: w.w, s: w.s, first: false, cap: false })); const T = tokenize(raw); T.rawWords = raw.map(x => x.raw); return T; }

// ---------- выравнивание: самая длинная общая подпоследовательность в полосе вокруг диагонали (память ~ n × полоса) ----------
function same(a, b) { return a === b || (a.length >= 5 && b.length >= 5 && a.slice(0, 5) === b.slice(0, 5) && !/\d/.test(a + b)); }
function align(A, B) {
  const n = A.length, m = B.length;
  if (!n || !m) return { pairs: [] };
  const BW = Math.max(400, Math.min(1500, Math.round(0.3 * Math.max(n, m)))), L = 2 * BW + 1;
  const c = (i) => Math.round(i * m / n);
  const dir = new Uint8Array((n + 1) * L);   // 1 — совпало, 2 — слово сценария пропущено, 3 — лишнее слово речи
  let prev = new Int32Array(L), cur = new Int32Array(L);
  const at = (row, i, j) => { const k = j - c(i) + BW; return k >= 0 && k < L ? row[k] : -1; };
  for (let k = 0; k < L; k++) { const j = k - BW; prev[k] = j >= 0 && j <= m ? 0 : -1; if (j > 0 && j <= m) dir[k] = 3; }
  for (let i = 1; i <= n; i++) {
    const ci = c(i);
    for (let k = 0; k < L; k++) {
      const j = ci - BW + k;
      if (j < 0 || j > m) { cur[k] = -1; continue; }
      let best = -1, d = 0;
      const up = at(prev, i - 1, j); if (up >= 0) { best = up; d = 2; }
      if (j > 0) {
        const left = k > 0 ? cur[k - 1] : -1; if (left > best) { best = left; d = 3; }
        const dg = at(prev, i - 1, j - 1); if (dg >= 0 && same(A[i - 1], B[j - 1]) && dg + 1 > best) { best = dg + 1; d = 1; }
      }
      if (best < 0) { best = 0; d = j > 0 ? 3 : 2; }
      cur[k] = best; dir[i * L + k] = d;
    }
    [prev, cur] = [cur, prev];
  }
  const pairs = [];
  let i = n, j = m;
  while (i > 0 && j > 0) {
    const k = j - c(i) + BW;
    if (k < 0 || k >= L) { if (k < 0) i--; else j--; continue; }   // вышли из полосы — идём к ней
    const d = dir[i * L + k];
    if (d === 1) { pairs.push([i - 1, j - 1]); i--; j--; } else if (d === 2) i--; else j--;
  }
  return { pairs: pairs.reverse() };
}

// ---------- числа словами → цифры (тот же разбор, что в К5 «Монтажный план») ----------
function canonNums(toks) {
  const out = toks.slice();
  const small = (i) => {
    let v = 0, j = i, last = Infinity;
    while (j < toks.length) {
      const nn = numOf(toks[j]); if (!nn) break;
      const cls = nn.v >= 100 ? 100 : (nn.v >= 20 ? 10 : (nn.v >= 10 ? 5 : 1));
      if (nn.v === 0 || cls >= last || (last === 5)) break;
      v += nn.v; last = cls; j++;
      if (nn.ord) break;
    }
    return j > i ? { v, j } : null;
  };
  for (let i = 0; i < toks.length; i++) {
    let rr = small(i), isDigit = false;
    if (!rr && /^\d+$/.test(toks[i])) { rr = { v: Number(toks[i]), j: i + 1 }; isDigit = true; }
    if (!rr) { if (PCT.test(toks[i])) out[i] = ''; continue; }
    let { v, j } = rr;
    if (!isDigit && v < 10 && /^тысяч/.test(toks[j] || '')) { const r2 = small(j + 1); if (r2) { v = v * 1000 + r2.v; j = r2.j; } }
    if (toks[j] === 'целых') { j++; const r2 = small(j); if (r2) j = r2.j; if (/^(десят|сот|тысячн)/.test(toks[j] || '')) j++; }
    else if (toks[j] === 'с' && /^половин/.test(toks[j + 1] || '')) j += 2;
    out[i] = String(v); for (let k = i + 1; k < j; k++) out[k] = '';
    if (PCT.test(toks[j] || '')) { out[j] = ''; j++; }
    i = j - 1;
  }
  return out;
}
function numOf(w) { return NUMW[w] !== undefined ? { v: NUMW[w], ord: false } : (ordOf(w) !== undefined ? { v: ordOf(w), ord: true } : null); }
function ordOf(w) { if (!ORDEND.test(w) || NUMW[w] !== undefined) return undefined; for (const [re, v] of ORDW) if (re.test(w)) { const rest = w.replace(re, ''); if (ORDEND.test(rest) && rest.replace(ORDEND, '').length <= 1) return v; } return undefined; }
var PCT = /^процент/;
var ORDEND = /(ый|ий|ой|ая|ья|ое|ье|ого|ьего|ому|ьему|ым|ьим|ом|ьем|ьей|ую|ью|ые|ьи|ых|ьих|ыми|ьими)$/;
var ORDW = [[/^перв/, 1], [/^втор/, 2], [/^трет/, 3], [/^четверт/, 4], [/^пят/, 5], [/^шест/, 6], [/^седьм/, 7], [/^восьм/, 8], [/^девят/, 9], [/^десят/, 10],
  [/^одиннадцат/, 11], [/^двенадцат/, 12], [/^тринадцат/, 13], [/^четырнадцат/, 14], [/^пятнадцат/, 15], [/^шестнадцат/, 16], [/^семнадцат/, 17], [/^восемнадцат/, 18],
  [/^девятнадцат/, 19], [/^двадцат/, 20], [/^тридцат/, 30], [/^сороков/, 40], [/^пятидесят/, 50], [/^шестидесят/, 60], [/^семидесят/, 70], [/^восьмидесят/, 80], [/^девяност/, 90], [/^сот/, 100]];
var NUMW = (() => {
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
// служебные слова и слова-паразиты: оборот из одних таких — не оборот
var STOP = new Set('и а но в во на с со к ко по о об от до из за у не ни же ли бы то это вот ну так как что он она оно они мы вы я его ее их там тут уже еще все да нет ведь просто тоже также этот эта эти тот та те был была были есть будет при для под над через про или чтобы если когда где кто чем мне нам вам им ему ей себя свой своя свои который которая которые'.split(' '));
var SRC = /^(пишет|пишут|сообщает|сообщают|сообщил|сообщила|сообщили|заявил|заявила|заявили|передает|данным|утверждает|отмечает|ссылкой|источник|источники)$/;
var HESIT = new Set('прощения простите извините извиняюсь оговорился оговорилась ошибся ошиблась повторю секунду секундочку знаю'.split(' '));
var FILL = new Set('знаете понимаете принципе общем целом значит короче типа собственно скажем говоря итак наверное как-бы вообще-то это-самое довольно-таки какой-либо какая-либо какие-либо каких-либо как-либо каким-либо какую-либо'.split(' '));

// слова-паразиты (v3): одно слово или оборот; считаются, только если этих слов нет в сценарии на этом месте. «Э-э» расшифровка не пишет
var FILLERS = [['на', 'самом', 'деле'], ['в', 'принципе'], ['в', 'общем'], ['как', 'бы'], ['так', 'сказать'], ['скажем', 'так'], ['это', 'самое'],
  ['то', 'есть'], ['как', 'говорится'], ['что', 'называется'], ['ну'], ['вот'], ['типа'], ['короче'], ['значит'], ['собственно'], ['блин'],
  ['э'], ['ээ'], ['эээ'], ['эм'], ['мм'], ['ммм']];
var REPOK = new Set('да нет очень ну вот так-так ещё еще все'.split(' '));   // «да-да», «очень-очень» — не запинка

// ---------- запуск: по записи за раз (справочники выше уже заданы) ----------
const out = [];
for (const item of $input.all()) {
  const r = item.json;
  const base = { episode_id: String(r.id), direction_id: String(r.direction_id || ''), script_id: String((r.meta && r.meta.script_id) || ''), recorded_at: r.created_at || null };
  let row;
  try { row = Object.assign(base, analyze(r)); }
  catch (e) { row = Object.assign(base, { error: String(e && e.message || e).slice(0, 300), data: { version: VERSION } }); }
  // в базу — одной строкой JSON (base64): так в запрос не попадают кавычки и пустые числа
  out.push({ json: { episode_id: row.episode_id, direction_id: row.direction_id, error: row.error, facts_pct: row.facts_pct, numbers_flags: row.numbers_flags, row_b64: b64(row) } });
}
return out;
