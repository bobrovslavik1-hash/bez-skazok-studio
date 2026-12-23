"""Узлы n8n на JavaScript — внутри Студии, без n8n (23.12, задача 79).

Логика сценария (отбор сюжетов, память выпусков, промпт, разбор ответа) — восемь узлов «Code» процесса К3, больше ста тысяч знаков проверенного
текста. Переписывать их на Python — значит держать два двойника и каждый раз сверять. Поэтому Студия исполняет ТОТ ЖЕ файл узла в V8 (движок
Chrome и n8n, пакет mini-racer): поведение то же до буквы, правка — в одном файле, `n8n/К3_*.js` = `studio/app/k3/*.js` (сверяет тест).

`Flow` хранит выход узлов под их именами, чтобы в тексте узла работали `$('Конфиг').first().json`, `$input.all()`, `$json`, `$runIndex`,
`.itemMatching(i)`, `Buffer.from(…).toString('base64')` — и ничего больше: сети, файлов и ключей у узла нет."""
import json

SHIM = r'''
const $ = (n) => {
  if (!Object.prototype.hasOwnProperty.call(__OUT, n)) throw new Error('Узел «' + n + '» ещё не выполнялся');
  const it = __OUT[n];
  return { first: () => it[0], last: () => it[it.length - 1], all: () => it, itemMatching: (i) => it[i], item: it[0] };
};
const $input = { first: () => __IN[0], last: () => __IN[__IN.length - 1], all: () => __IN, item: __IN[0] };
const $json = (__IN[0] || {}).json;
const $runIndex = __RUN;
const __utf8 = (s) => {   // пара суррогатов → 4 байта; одинокая половинка → EF BF BD, как у Buffer
  const b = [];
  for (const ch of String(s)) {
    let c = ch.codePointAt(0);
    if (c >= 0xD800 && c <= 0xDFFF) c = 0xFFFD;
    if (c < 0x80) b.push(c);
    else if (c < 0x800) b.push(0xC0 | (c >> 6), 0x80 | (c & 63));
    else if (c < 0x10000) b.push(0xE0 | (c >> 12), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
    else b.push(0xF0 | (c >> 18), 0x80 | ((c >> 12) & 63), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
  }
  return b;
};
const Buffer = { from: (t, enc) => ({ toString: (to) => {
  if (enc && enc !== 'utf8' && enc !== 'utf-8') throw new Error('Buffer: в Студии есть только utf8 → base64');
  if (to !== 'base64') return String(t);
  const A = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/', b = __utf8(t), out = [];
  for (let i = 0; i < b.length; i += 3) {
    const x = (b[i] << 16) | ((b[i + 1] || 0) << 8) | (b[i + 2] || 0);
    out.push(A[x >> 18], A[(x >> 12) & 63], i + 1 < b.length ? A[(x >> 6) & 63] : '=', i + 2 < b.length ? A[x & 63] : '=');
  }
  return out.join('');
} }) };
'''


class JsError(Exception):
    """Узел бросил ошибку — текст тот же, что показал бы n8n."""


def _items(rows) -> list:
    return [r if isinstance(r, dict) and set(r) <= {'json', 'binary'} and 'json' in r else {'json': r} for r in rows or []]


class Flow:
    """Один проход процесса: выходы узлов по именам и запуск узла."""

    def __init__(self):
        self.out: dict = {}

    def put(self, name: str, rows) -> list:
        self.out[name] = _items(rows)
        return self.out[name]

    def json(self, name: str) -> dict:
        return ((self.out.get(name) or [{}])[0] or {}).get('json') or {}

    def run(self, name: str, code: str, rows, run_index: int = 0, timeout: float = 90) -> list:
        """Выполнить узел `name` на входе `rows`. Выход — список {json, binary?}; он же запоминается под именем узла."""
        from py_mini_racer import MiniRacer
        ctx = MiniRacer()
        try:
            text = ctx.eval('(() => {\nconst __OUT = %s;\nconst __IN = %s;\nconst __RUN = %d;\n%s\n'
                            'try { const __r = (() => {\n%s\n})(); return JSON.stringify({ ok: __r === undefined ? [] : __r }); }\n'
                            "catch (e) { return JSON.stringify({ error: String((e && e.message) || e) }); }\n})()"
                            % (_js(self.out), _js(_items(rows)), int(run_index), SHIM, code), timeout_sec=timeout)
        finally:
            ctx.close()
        r = json.loads(text)
        if 'error' in r:
            raise JsError(r['error'])
        got = r['ok'] if isinstance(r['ok'], list) else [r['ok']]
        self.out[name] = _items(got)
        return self.out[name]


def _js(v) -> str:
    """JSON, который можно вставить в текст программы: U+2028/2029 в старых движках — перевод строки."""
    return json.dumps(v, ensure_ascii=False, default=str).replace('\u2028', '\\u2028').replace('\u2029', '\\u2029')
