// Коробка для кода процессов: узлы Code и выражения «={{ … }}» исполняет Node — тот же язык и те же правила, что были в n8n
// (WorkflowDataProxy, порядок веток, парные элементы). Студия держит одну коробку на запуск процесса (box.py) и говорит с ней
// строками JSON: одна строка — один вопрос, одна строка — ответ. Ключей и сети здесь нет: только данные узлов и код из репозитория.
const readline = require('readline');

const R = { exec: {}, wf: {}, up: new Map(), known: new Set(), runs: new Map(), stat: {}, now: null, logs: [] };

class ExpressionError extends Error {
  constructor(message, description) { super(message); this.name = 'ExpressionError'; this.description = description || ''; }
}

// ---------- данные узлов ----------
// выход узла: [[элемент, …], …] — по веткам; элемент: { json, pairedItem?, binary? }; src — откуда пришёл вход: { node, output, run }
function branchTo(active, parent) {   // номер выхода parent, которым он соединён (хотя бы через другие узлы) с active
  const seen = new Set(), queue = [active];
  while (queue.length) {
    const cur = queue.shift();
    if (seen.has(cur)) continue;
    seen.add(cur);
    for (const c of R.up.get(cur) || []) {
      if (c.node === parent) return c.output;
      if (!seen.has(c.node)) queue.push(c.node);
    }
  }
  return undefined;
}

function dataOf(name, branch, run, active) {
  if (!R.known.has(name)) throw new ExpressionError(`Referenced node doesn't exist`, `Узла «${name}» в процессе нет`);
  const runs = R.runs.get(name);
  if (!runs || !runs.length) throw new ExpressionError(`Node '${name}' hasn't been executed`, `Узел «${name}» ещё не выполнялся`);
  const r = run === undefined || run === null || run === -1 ? runs.length - 1 : run;
  if (!runs[r]) throw new ExpressionError(`Run ${r} of node "${name}" not found`);
  const out = runs[r].out;
  if (!out || !out.length || out[0] === null) throw new ExpressionError('No data found from "main" input');
  const b = branch === undefined || branch === null ? (branchTo(active, name) ?? 0) : branch;
  if (out.length <= b) throw new ExpressionError(`Node "${name}" has no branch with index ${b}.`);
  return out[b] || [];
}

// элемент узла name, из которого получился i-й элемент входа активного узла (цепочка pairedItem, как в n8n)
function pairedOf(name, ctx, i) {
  if (!R.known.has(name)) throw new ExpressionError(`Referenced node doesn't exist`, `Узла «${name}» в процессе нет`);
  if (i === undefined || i === null || !ctx.items[i]) throw new ExpressionError(`Can’t get data for expression`, `Нет элемента с номером ${i}`);
  const walk = (src, idx, depth) => {
    if (!src || depth > 500) throw new ExpressionError(`Invalid expression`, `К узлу «${name}» от этого узла пути нет`);
    const run = (R.runs.get(src.node) || [])[src.run || 0];
    const list = (run && run.out && run.out[src.output || 0]) || [];
    if (idx >= list.length) throw new ExpressionError(`Can't get data for expression`, `У узла «${src.node}» нет элемента ${idx}`);
    if (src.node === name) return list[idx];
    const p = list[idx].pairedItem;
    if (p === undefined || p === null) throw new ExpressionError(`Can't get data for expression`, `У узла «${src.node}» не записано, из какого элемента получился этот`);
    const opts = Array.isArray(p) ? p : [p];
    let found, err;
    for (const o of opts) {
      const n = typeof o === 'number' ? o : o.item;
      try {
        const v = walk(run.src, n, depth + 1);
        if (found !== undefined && found !== v) throw new ExpressionError(`Multiple matching items for item [${idx}]`);
        found = v;
      } catch (e) { err = e; if (/^Multiple/.test(e.message)) throw e; }
    }
    if (found === undefined) throw err;
    return found;
  };
  return walk(ctx.src, i, 0);
}

function nodeRef(name, ctx) {   // $('Имя узла')
  const all = (b, r) => dataOf(name, b, r, ctx.node);
  return {
    get isExecuted() { return !!(R.runs.get(name) || []).length; },
    first: (b, r) => all(b, r)[0],
    last: (b, r) => { const a = all(b, r); return a[a.length - 1]; },
    all: (b, r) => all(b, r),
    itemMatching: (i) => { if (i === undefined) throw new ExpressionError('Missing item index for .itemMatching()'); return pairedOf(name, ctx, i); },
    pairedItem: (i) => pairedOf(name, ctx, i === undefined ? ctx.index : i),
    get item() { return pairedOf(name, ctx, ctx.index); },
    get params() { return (R.wf.params || {})[name] || {}; },
  };
}

// $now — только то, чем пользуются процессы: setZone().toFormat(), toISO(), toMillis(). Незнакомое — честная ошибка, а не тишина
class Now {
  constructor(ms, zone) { this.ms = ms; this.zone = zone || 'Europe/Sofia'; }
  setZone(z) { return new Now(this.ms, z); }
  toMillis() { return this.ms; }
  toISO() { return new Date(this.ms).toISOString(); }
  toJSDate() { return new Date(this.ms); }
  toFormat(f) {
    const p = {};
    for (const x of new Intl.DateTimeFormat('en-GB', { timeZone: this.zone, hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit' }).formatToParts(new Date(this.ms))) p[x.type] = x.value;
    const map = { yyyy: p.year, yy: p.year.slice(2), MM: p.month, dd: p.day, HH: p.hour, mm: p.minute, ss: p.second };
    const rest = f.replace(/yyyy|yy|MM|dd|HH|mm|ss/g, '');
    if (/[A-Za-z]/.test(rest)) throw new Error('Формат даты «' + f + '» движок не знает');
    return f.replace(/yyyy|yy|MM|dd|HH|mm|ss/g, (t) => map[t]);
  }
  toString() { return this.toISO(); }
  toJSON() { return this.toISO(); }
}

const clone = (v) => (v === undefined ? undefined : structuredClone(v));

function context(q, index) {   // всё, что видит код узла: $, $input, $json, $runIndex …
  const ctx = { node: q.node, src: q.src || null, items: q.items, index };
  const $ = (name) => nodeRef(name, ctx);
  const cur = () => (index === undefined ? undefined : q.items[index]);
  const vars = {
    $,
    $node: new Proxy({}, { get: (_, n) => ({ get json() { return ((dataOf(String(n), undefined, undefined, q.node)[index || 0]) || {}).json; }, get binary() { return ((dataOf(String(n), undefined, undefined, q.node)[index || 0]) || {}).binary; } }) }),
    $input: { all: () => q.items, first: () => q.items[0], last: () => q.items[q.items.length - 1], get item() { return cur(); }, params: q.params || {}, context: {} },
    $json: cur() ? cur().json : undefined,
    $binary: cur() ? cur().binary || {} : undefined,
    $itemIndex: index, $position: index,
    $runIndex: q.run || 0,
    $execution: R.exec, $workflow: { id: R.wf.id, name: R.wf.name, active: true },
    $now: new Now(R.now || Date.now()), $today: new Now(R.now || Date.now()),
    $env: {}, $vars: {}, $parameter: q.params || {},
    $getWorkflowStaticData: (type) => { const k = type === 'node' ? 'node:' + q.node : 'global'; return (R.stat[k] = R.stat[k] || {}); },
    items: q.items, item: cur(),
  };
  return vars;
}

// ---------- узлы Code ----------
const compiled = new Map();
function fn(kind, src, names) {
  const key = kind + '\u0000' + src;
  let f = compiled.get(key);
  // код узла — в отдельной функции внутри: свои «const items = …» он вправе объявлять (в n8n эти имена — снаружи, а не параметры)
  if (!f) { f = new Function(...names, kind === 'code' ? 'return (async function () {\n' + src + '\n}).call(this)' : 'return (' + src + '\n)'); compiled.set(key, f); }
  return f;
}
const ITEM_KEYS = new Set(['json', 'binary', 'pairedItem', 'error', 'index', 'evaluationData', 'metadata', 'redaction']);
const isObj = (v) => v !== null && typeof v === 'object' && !Array.isArray(v) && !(v instanceof Date);

function normalize(res) {   // что вернул код → элементы { json, binary?, pairedItem? }; правила — как у узла Code в n8n
  if (res === null || res === undefined || typeof res !== 'object') throw new Error("Code doesn't return items properly");
  const list = Array.isArray(res) ? res : [res];
  if (list.some((x) => !isObj(x))) throw new Error("Code doesn't return items properly");
  if (list.some((x) => Object.keys(x).some((k) => k === 'json' || k === 'binary' || k === 'pairedItem' || k === 'error'))) {
    for (const x of list) for (const k of Object.keys(x)) if (!ITEM_KEYS.has(k)) throw new Error(`Unknown top-level item key: ${k}`);
  }
  const allJson = list.every((x) => isObj(x) && 'json' in x), some = list.some((x) => 'json' in x || 'binary' in x);
  if (!allJson && some && !list.every((x) => 'json' in x || 'binary' in x)) throw new Error('Inconsistent item format');
  const out = some ? list.map((x) => (x.json === undefined ? Object.assign({}, x, { json: {} }) : x)) : list.map((x) => ({ json: x }));
  for (const x of out) if (!isObj(x.json)) throw new Error("A 'json' property isn't an object");
  return out;
}

function brief(e) {
  const m = e && e.message !== undefined ? String(e.message) : String(e);
  const line = /<anonymous>:(\d+):\d+/.exec((e && e.stack) || '');
  return { message: m, name: (e && e.name) || 'Error', description: (e && e.description) || '', line: line ? Math.max(1, Number(line[1]) - 3) : null };
}

const lined = (e) => { const b = brief(e); return b.message + (b.line ? ` [line ${b.line}]` : ''); };

async function code(q) {
  const names = ['$', '$node', '$input', '$json', '$binary', '$itemIndex', '$position', '$runIndex', '$execution', '$workflow', '$now', '$today', '$env', '$vars', '$parameter', '$getWorkflowStaticData', 'items', 'item'];
  const f = fn('code', q.js, names);
  const items = clone(q.items);
  if (q.mode !== 'runOnceForEachItem') {
    const v = context(Object.assign({}, q, { items }), 0);   // «один раз на все»: $json, $('…').item — от первого элемента, как в n8n
    v.$input = Object.assign({}, v.$input, { all: () => items, first: () => items[0], last: () => items[items.length - 1] });
    try { const r = await f.apply({}, names.map((n) => v[n])); return r === null ? [] : normalize(r); } catch (e) { if (q.soft) return [{ json: { error: lined(e) } }]; throw e; }
  }
  const out = [];
  for (let i = 0; i < items.length; i++) {
    const v = context(Object.assign({}, q, { items }), i);
    let r;
    try { r = await f.apply({}, names.map((n) => v[n])); } catch (e) { if (!q.soft) throw e; out.push({ json: { error: lined(e) }, pairedItem: { item: i } }); continue; }
    if (r === undefined || r === null) continue;
    if (!isObj(r)) throw new Error("Code doesn't return a single object");
    const j = 'json' in r ? r.json : ('binary' in r ? {} : r);
    if (!isObj(j)) throw new Error("A 'json' property isn't an object");
    out.push(r.binary && 'json' in r ? { json: j, pairedItem: { item: i }, binary: r.binary } : { json: j, pairedItem: { item: i } });
  }
  return out;
}

// ---------- выражения ={{ … }} ----------
function split(s) {   // «текст {{ код }} текст» → [{t:'текст '},{c:' код '},{t:' текст'}]; закрывает первое }}, «\\{{» — просто текст (как в n8n)
  const out = [];
  let i = 0, buf = '', open = true;
  while (i < s.length) {
    const k = s.indexOf(open ? '{{' : '}}', i);
    if (k < 0) { buf += s.slice(i); if (open) out.push({ t: buf }); else out.push({ c: buf }); return out; }
    const part = s.slice(i, k), esc = (/\\*$/.exec(part)[0].length % 2) === 1;
    if (esc) { buf += s.slice(i, k + 2); i = k + 2; continue; }
    buf += part;
    if (open) { out.push({ t: buf.replace(/\\\\/g, '\\') }); } else { out.push({ c: buf.replace(/\\\}\}/g, '}}') }); }
    open = !open; buf = ''; i = k + 2;
  }
  return out;
}
const EXPR = ['$', '$node', '$input', '$json', '$binary', '$itemIndex', '$position', '$runIndex', '$execution', '$workflow', '$now', '$today', '$env', '$vars', '$parameter'];

function one(src, v) {
  let f;
  try { f = fn('expr', src.trim().replace(/;\s*$/, ''), EXPR); } catch (e) { throw new ExpressionError('invalid syntax', 'Выражение не разобралось: ' + src.slice(0, 120)); }
  try { return f.apply({}, EXPR.map((n) => v[n])); } catch (e) {
    if (e instanceof ExpressionError || (e && e.name === 'ExpressionError')) throw e;
    return undefined;   // n8n глотает TypeError и прочие ошибки внутри выражения: значение — «нет»
  }
}

function expr(s, v) {
  if (typeof s !== 'string' || s[0] !== '=') return s;
  const parts = split(s.slice(1));
  if (!parts.length) return '';
  if (parts.length === 2 && parts[0].t === '' && parts[1].c !== undefined) return one(parts[1].c, v);   // ровно «={{ … }}» — значение как есть
  return parts.map((p) => { if (p.t !== undefined) return p.t; const r = one(p.c, v); return r || r === 0 || r === false ? r : ''; }).join('');
}

function resolve(p, v) {
  if (typeof p === 'string') return expr(p, v);
  if (Array.isArray(p)) return p.map((x) => resolve(x, v));
  if (p !== null && typeof p === 'object') { const o = {}; for (const k of Object.keys(p)) o[k] = resolve(p[k], v); return o; }
  return p;
}

function params(q) {   // параметры узла на каждый элемент входа
  const n = Math.max(1, q.items.length);
  const out = [];
  for (let i = 0; i < (q.only === undefined ? n : 1); i++) {
    const v = context(q, q.only === undefined ? i : q.only);
    if (!q.each) { out.push(resolve(q.params, v)); continue; }
    try { out.push({ ok: resolve(q.params, v) }); } catch (e) { out.push({ err: brief(e) }); }   // узел с мягкой ошибкой: не посчиталось у одного элемента — остальные идут
  }
  return out;
}

// ---------- разговор со Студией ----------
const inputOf = (q) => {   // вход узла: по ссылке на выход прошлого узла (данные уже здесь) или прямо в вопросе
  let items = q.items;
  if (!items && q.src) items = (((R.runs.get(q.src.node) || [])[q.src.run || 0] || {}).out || [])[q.src.output || 0] || [];
  items = items || [];
  return q.once ? items.slice(0, 1) : items;
};

const OPS = {
  init(q) {
    R.exec = { id: String(q.exec.id || ''), mode: q.exec.mode || 'production', resumeUrl: '' };
    R.wf = { id: q.wf.id, name: q.wf.name, params: q.wf.params || {} };
    R.known = new Set(q.nodes); R.up = new Map(); R.stat = q.stat || {}; R.now = q.now || null;
    for (const [from, outs] of Object.entries(q.links || {})) outs.forEach((list, output) => (list || []).forEach((to) => { if (!R.up.has(to)) R.up.set(to, []); R.up.get(to).push({ node: from, output }); }));
    return true;
  },
  put(q) { if (!R.runs.has(q.node)) R.runs.set(q.node, []); R.runs.get(q.node)[q.run] = { out: q.out, src: q.src || null }; return true; },
  async code(q) { q.items = inputOf(q); const out = await code(q); return { out, stat: R.stat }; },
  params(q) { q.items = inputOf(q); return params(q); },
  stat() { return R.stat; },
};

console.log = (...a) => { if (R.logs.length < 200) R.logs.push(a.map((x) => (typeof x === 'string' ? x : JSON.stringify(x))).join(' ').slice(0, 500)); };
console.error = console.warn = console.info = console.log;

const write = (o) => process.stdout.write(JSON.stringify(o) + '\n');
let chain = Promise.resolve();
readline.createInterface({ input: process.stdin, crlfDelay: Infinity }).on('line', (line) => {
  chain = chain.then(async () => {
    let q;
    try { q = JSON.parse(line); } catch (e) { write({ ok: false, error: { message: 'box: не JSON' } }); return; }
    try { const r = await OPS[q.op](q); const logs = R.logs.splice(0); write(logs.length ? { ok: true, r, logs } : { ok: true, r }); } catch (e) { write({ ok: false, error: brief(e), logs: R.logs.splice(0) }); }
  });
}).on('close', () => { chain.then(() => process.exit(0)); });
