"""Узлы процессов на Python: запросы наружу, база, Telegram, YouTube, файлы, условия, ожидание, под-процессы.

Каждый узел отдаёт то же, что отдавал в n8n 2.49.5 (сверка — n8n/tests/flow_twin.py): вид ответа, вид ошибки при «продолжить при ошибке»
и связь элементов. Поэтому код процессов менять не пришлось. Узел: fn(ctx, node, items) → ветки → элементы {json, pairedItem, binary}."""
import base64
import concurrent.futures as cf
import datetime as dt
import decimal
import io
import json
import mimetypes
import os
import re
import tempfile
import threading
import time
import urllib.parse

import httpx
from psycopg.rows import tuple_row

from .. import db
from . import logins
from .engine import NodeFail

TG_API = os.environ.get('TELEGRAM_API', 'https://api.telegram.org').rstrip('/')
GOOGLE_API = os.environ.get('GOOGLE_API', 'https://www.googleapis.com').rstrip('/')
ANTHROPIC_API = os.environ.get('ANTHROPIC_API', '').rstrip('/')          # только для проверок: подставной Claude
YT_CHUNK = int(os.environ.get('FLOW_CHUNK_MB') or 32) * 1024 * 1024                  # кусок загрузки на YouTube (кратно 256 КБ); n8n слал по 256 КБ — тысячи запросов на выпуск
PARALLEL = 24                                # сколько запросов одного узла идут сразу (n8n слал все элементы сразу)
TMP = os.path.join(tempfile.gettempdir(), 'studio-flow')
_client = None
_guard = threading.Lock()


def client() -> httpx.Client:
    global _client
    with _guard:
        if _client is None:
            _client = httpx.Client(timeout=300, follow_redirects=False, limits=httpx.Limits(max_connections=80, max_keepalive_connections=20))
        return _client


# ---------- ошибки ответов: тексты и поля — как у n8n (их разбирает код процессов) ----------
STATUS = {400: 'Bad request - please check your parameters', 401: 'Authorization failed - please check your credentials',
          402: 'Payment required - perhaps check your payment details?', 403: 'Forbidden - perhaps check your credentials?',
          404: 'The resource you are requesting could not be found', 405: 'Method not allowed - please check you are using the right HTTP method',
          429: 'The service is receiving too many requests from you', 500: 'The service was not able to process your request',
          502: 'Bad gateway - the service failed to handle your request',
          503: 'Service unavailable - try again later or consider setting this node to retry automatically (in the node settings)',
          504: 'Gateway timed out - perhaps try again later?'}
NET = {'ECONNREFUSED': 'The service refused the connection - perhaps it is offline',
       'ECONNRESET': 'The connection to the server was closed unexpectedly, perhaps it is offline. You can retry the request immediately or wait and retry later.',
       'ENOTFOUND': 'The connection cannot be established, this usually occurs due to an incorrect host (domain) value',
       'ECONNABORTED': 'The connection was aborted, perhaps the server is offline'}
MSG_KEYS = ('cause', 'error', 'message', 'Message', 'msg', 'messages', 'description', 'reason', 'detail', 'details', 'errors', 'errorMessage', 'errorMessages',
            'ErrorMessage', 'error_message', '_error_message', 'errorDescription', 'error_description', 'error_summary', 'error_info', 'title', 'text', 'field', 'err', 'type')
NESTED = ('Error', 'error', 'err', 'response', 'body', 'data')


def _find(v, keys=MSG_KEYS):
    """Первое понятное сообщение в ответе сервиса — тем же обходом, что у n8n."""
    if not isinstance(v, dict):
        return None
    for k in keys:
        x = v.get(k)
        if not x:
            continue
        if isinstance(x, (str, int, float)) and not isinstance(x, bool):
            return str(x)
        if isinstance(x, list):
            parts = [str(p) if isinstance(p, (str, int, float)) else _find(p, keys) for p in x]
            parts = [p for p in parts if p]
            if parts:
                return ' | '.join(parts)
        if isinstance(x, dict):
            r = _find(x, keys)
            if r:
                return r
    for k in NESTED:
        if isinstance(v.get(k), dict):
            r = _find(v[k], keys)
            if r:
                return r
    return None


def _status_text(code: int) -> str:
    return STATUS.get(code) or ('Your request is invalid or could not be processed by the service' if 400 <= code < 500 else 'The service failed to process your request')


def http_fail(code: int, body: str, known_login: bool) -> NodeFail:
    """Ответ 4xx/5xx. known_login — вход сервиса (Google, Claude): n8n кладёт в json.error разобранную ошибку, иначе — «сырую»."""
    try:
        data = json.loads(body) if body else None
    except ValueError:
        data = None
    if isinstance(data, dict):
        inner = data.get('error')
        desc = data.get('message') or (inner.get('message') if isinstance(inner, dict) else None) or _find(data)
    else:
        desc = None
    raw = f'{code} - {json.dumps(body, ensure_ascii=False)}' if body else f'Request failed with status code {code}'
    if known_login:
        soft = {'message': _status_text(code), 'timestamp': int(time.time() * 1000), 'name': 'NodeApiError', 'description': desc or raw, 'context': {},
                'cause': {'name': 'AxiosError', 'message': raw}}
        if desc is None:
            soft['description'] = body or None
        return NodeFail(_status_text(code), str(desc or body or raw)[:2000], code, 'NodeApiError', soft)
    msg = "Try spacing your requests out using the batching settings under 'Options'" if code == 429 else raw
    return NodeFail(_status_text(code), str(desc or raw)[:2000], code, 'NodeApiError',
                    {'message': msg, 'name': 'AxiosError', 'code': 'ERR_BAD_REQUEST' if code < 500 else 'ERR_BAD_RESPONSE', 'status': code})


def net_fail(e: Exception, timeout: float, known_login: bool) -> NodeFail:
    """До сервиса не достучались или он молчит."""
    s = str(e)
    if isinstance(e, httpx.TimeoutException):
        code, raw = 'ECONNABORTED', f'timeout of {int(timeout * 1000)}ms exceeded'
    elif 'Name or service not known' in s or 'getaddrinfo' in s or 'nodename nor servname' in s or 'No address' in s or 'Temporary failure in name' in s:
        code, raw = 'ENOTFOUND', 'getaddrinfo ENOTFOUND'
    elif isinstance(e, httpx.ConnectError):
        code, raw = 'ECONNREFUSED', 'connect ECONNREFUSED'
    else:
        code, raw = 'ECONNRESET', 'socket hang up'
    if known_login:
        soft = {'message': NET[code], 'timestamp': int(time.time() * 1000), 'name': 'NodeApiError', 'description': None, 'context': {}, 'cause': {'name': 'Error', 'message': raw}}
    else:
        soft = {'message': raw, 'name': 'AxiosError' if code == 'ECONNABORTED' else 'Error', 'code': code}
    return NodeFail(NET[code], raw, None, 'NodeApiError', soft)


# ---------- запросы ----------
def _js_text(v) -> str:
    """Значение в строку, как String(v) в JS: true, 5, null."""
    if v is True:
        return 'true'
    if v is False:
        return 'false'
    if v is None:
        return ''
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False, separators=(',', ':'))
    return str(v)


def _pairs(block) -> list:
    """[{name, value}] → пары; value нет (undefined) — параметра нет, null — пустая строка."""
    out = []
    for p in (block or {}).get('parameters') or []:
        if p.get('name') and 'value' in p:
            out.append((p['name'], p['value']))
    return out


BINARY = ('image/', 'audio/', 'video/', 'application/octet-stream', 'application/gzip', 'application/zip', 'application/vnd.rar', 'application/epub+zip',
          'application/x-bzip', 'application/x-bzip2', 'application/x-cdf', 'application/vnd.amazon.ebook', 'application/msword', 'application/vnd.ms-fontobject',
          'application/vnd.oasis.opendocument', 'application/pdf', 'application/x-tar', 'application/x-7z-compressed', 'font/', 'application/vnd.openxmlformats')


def _tmp_file(ctx, name: str = '') -> str:
    d = os.path.join(TMP, str(ctx.run.id))
    os.makedirs(d, mode=0o700, exist_ok=True)
    fd, p = tempfile.mkstemp(prefix='f_', suffix=os.path.splitext(name)[1][:10], dir=d)
    os.close(fd)
    return p


def bin_open(b: dict):
    """Файл элемента: путь на диске или base64 внутри. Возвращает (открытый файл, размер)."""
    if b.get('path'):
        try:
            return open(b['path'], 'rb'), os.path.getsize(b['path'])
        except OSError:
            raise NodeFail('Файл пропал: ' + os.path.basename(b['path']) + (' (Студия перезапускалась)' if b['path'].startswith(TMP) else ''))
    raw = base64.b64decode(b.get('data') or '')
    return io.BytesIO(raw), len(raw)


def _bin_of(item: dict, prop: str) -> dict:
    b = (item.get('binary') or {}).get(prop)
    if not b:
        raise NodeFail(f"This operation expects the node's input data to contain a binary file '{prop}', but none was found [item 0]", 'На входе узла нет файла')
    return b


def _stream(fh, size: int = 1024 * 1024):
    while True:
        c = fh.read(size)
        if not c:
            return
        yield c


def _auth(ctx, p: dict, headers: dict, query: list) -> tuple:
    """Вход к запросу: заголовок, параметр адреса или доступ Google. Возвращает (вход сервиса?, id входа Google для обновления доступа)."""
    a = p.get('authentication') or 'none'
    if a == 'genericCredentialType':
        kind = p.get('genericAuthType')
        c = ctx.cred(kind)
        if kind == 'httpHeaderAuth':
            headers[c['name']] = c['value']
        elif kind == 'httpQueryAuth':
            query.append((c['name'], c['value']))
        else:
            raise NodeFail(f'Движок не знает вход «{kind}»')
        return False, None
    if a == 'predefinedCredentialType':
        kind = p.get('nodeCredentialType')
        c = ctx.cred(kind)
        if kind == 'anthropicApi':
            headers['x-api-key'] = c['apiKey']
        elif kind == 'openAiApi':
            headers['Authorization'] = 'Bearer ' + c['apiKey']
        elif kind in logins.GOOGLE:
            headers['Authorization'] = 'Bearer ' + logins.google(c)
            return True, c
        else:
            raise NodeFail(f'Движок не знает вход «{kind}»')
        return True, None
    return False, None


def _one_http(ctx, p: dict, item: dict) -> list:
    url = p.get('url')
    if not isinstance(url, str):
        raise NodeFail(f"URL parameter must be a string, got {'null' if 'url' in p and url is None else 'undefined' if url is None else type(url).__name__}")
    url = url.strip()
    if not url:
        raise NodeFail('URL parameter cannot be empty')
    if not url.startswith(('http://', 'https://')):
        raise NodeFail(f'Invalid URL: {url}. URL must start with "http" or "https".')
    if ANTHROPIC_API and url.startswith('https://api.anthropic.com'):
        url = ANTHROPIC_API + url[len('https://api.anthropic.com'):]
    if url.startswith('https://www.googleapis.com'):
        url = GOOGLE_API + url[len('https://www.googleapis.com'):]
    method, o = str(p.get('method') or 'GET').upper(), p.get('options') or {}
    resp = (o.get('response') or {}).get('response') or {}
    timeout = float(o.get('timeout') or 300000) / 1000
    headers = {'user-agent': 'n8n', 'accept': 'application/json,text/html,application/xhtml+xml,application/xml,text/*;q=0.9, image/*;q=0.8, */*;q=0.7'}
    query, body, fh = [], None, None
    if p.get('sendHeaders'):
        for k, v in _pairs(p.get('headerParameters')):
            headers[k.lower()] = _js_text(v)
    if p.get('sendQuery'):
        for k, v in _pairs(p.get('queryParameters')):
            query += [(k, _js_text(x)) for x in v] if isinstance(v, list) else [(k, _js_text(v))]
    if p.get('sendBody') and method not in ('GET', 'HEAD'):
        if p.get('contentType') == 'binaryData':
            b = _bin_of(item, p.get('inputDataFieldName') or 'data')
            fh, size = bin_open(b)
            headers['content-type'], headers['content-length'] = b.get('mimeType') or 'application/octet-stream', str(size)
        elif p.get('specifyBody') == 'json' or 'jsonBody' in p:
            j = p.get('jsonBody')
            if not isinstance(j, (dict, list)) and j is not None:
                try:
                    j = json.loads(str(j))
                except ValueError:
                    raise NodeFail('JSON parameter needs to be valid JSON', 'Тело запроса — не JSON')
            headers.setdefault('content-type', 'application/json')
            body = json.dumps(j, ensure_ascii=False, separators=(',', ':')).encode('utf-8', 'surrogatepass')
        else:
            raise NodeFail('Движок умеет тело запроса только JSON или файлом')
    known, google = _auth(ctx, p, headers, query)
    if query:
        url += ('&' if '?' in url else '?') + urllib.parse.urlencode(query, quote_via=urllib.parse.quote)
    red = (o.get('redirect') or {}).get('redirect')
    follow = red is None or bool(red.get('followRedirects'))
    as_file = resp.get('responseFormat') == 'file'
    for attempt in (0, 1):
        try:
            if fh is not None:
                fh.seek(0)
            req = client().build_request(method, url, headers=headers, content=_stream(fh) if fh is not None else body, timeout=timeout)
            r = client().send(req, stream=True, follow_redirects=follow)
        except httpx.HTTPError as e:
            raise net_fail(e, timeout, known)
        try:
            if r.status_code == 401 and google is not None and attempt == 0:
                r.read()
                headers['Authorization'] = 'Bearer ' + logins.google(google, force=True)
                continue
            if as_file and r.status_code < 400:
                return [_file_item(ctx, r, resp, item)]
            r.read()
            break
        except httpx.HTTPError as e:
            raise net_fail(e, timeout, known)
        finally:
            r.close()
    text = r.content.decode(r.encoding or 'utf-8', 'replace')
    if r.status_code >= 400 and not resp.get('neverError'):
        raise http_fail(r.status_code, text, known)
    return _shape(r, text, resp)


def _heads(r) -> dict:
    h = {}
    for k, v in r.headers.multi_items():
        k = k.lower()
        h[k] = (h[k] if isinstance(h[k], list) else [h[k]]) + [v] if k in h and k == 'set-cookie' else v
    return h


def _file_item(ctx, r, resp: dict, item: dict) -> dict:
    cd = r.headers.get('content-disposition') or ''
    m = re.search(r"filename\*=(?:UTF-8'')?\"?([^\";]+)", cd) or re.search(r'filename="?([^";]+)', cd)
    name = urllib.parse.unquote(m.group(1)) if m else (os.path.basename(urllib.parse.urlparse(str(r.request.url)).path) or 'file')
    p = _tmp_file(ctx, name)
    n = 0
    with open(p, 'wb') as f:
        for c in r.iter_bytes(1024 * 1024):
            f.write(c)
            n += len(c)
    b = {'path': p, 'fileName': name, 'mimeType': (r.headers.get('content-type') or '').split(';')[0].strip() or mimetypes.guess_type(name)[0] or 'application/octet-stream', 'bytes': n}
    j = {'headers': _heads(r), 'statusCode': r.status_code, 'statusMessage': r.reason_phrase} if resp.get('fullResponse') else (item.get('json') or {})   # без «полного ответа» поля входа идут дальше
    return {'json': j, 'binary': dict(item.get('binary') or {}, **{resp.get('outputPropertyName') or 'data': b})}


def _shape(r, text: str, resp: dict) -> list:
    fmt, ctype = resp.get('responseFormat') or 'autodetect', r.headers.get('content-type') or ''
    prop, full = resp.get('outputPropertyName') or 'data', bool(resp.get('fullResponse'))
    body = text
    if fmt == 'autodetect':
        if 'application/json' in ctype:
            fmt = 'json'
            if not text.strip():
                body = {}
            else:
                try:
                    body = json.loads(text)
                except ValueError:
                    if not resp.get('neverError'):
                        raise NodeFail('Invalid JSON in response body', 'Сервис ответил не JSON')
                    body = {}
        elif any(b in ctype for b in BINARY):
            raise NodeFail('Сервис ответил файлом, а узел ждёт текст или JSON: ' + ctype)
        else:
            fmt = 'text'
            body = text or None
    elif fmt == 'json':
        try:
            body = json.loads(text) if text.strip() else {}
        except ValueError:
            raise NodeFail('Response body is not valid JSON. Change "Response Format" to "Text"')
    elif 'application/json' in ctype:     # «текст» у JSON-ответа: n8n отдаёт его одной строкой без пробелов
        try:
            body = json.dumps(json.loads(text), ensure_ascii=False, separators=(',', ':'))
        except ValueError:
            pass
    if full:
        rest = {'headers': _heads(r), 'statusCode': r.status_code, 'statusMessage': r.reason_phrase}
        if fmt == 'text':
            return [{'json': dict({prop: body} if body is not None else {}, **rest)}]
        return [{'json': dict({'body': body}, **rest)}]
    if fmt == 'text':
        return [{'json': {prop: body} if body is not None else {}}]
    if isinstance(body, list):
        return [{'json': x} for x in body]
    return [{'json': body}]


def http_request(ctx, node, items):
    ps = ctx.params_each()
    batch = ((node['parameters'].get('options') or {}).get('batching') or {}).get('batch') or {}
    size, gap = max(1, int(batch.get('batchSize') or 1)), float(batch.get('batchInterval') or 0) / 1000
    t0 = time.monotonic()

    def go(i):
        if isinstance(ps[i], NodeFail):
            return NodeFail(ps[i].message, ps[i].description, name=ps[i].name, soft=ps[i].message)
        if gap and i >= size:
            wait = (i // size) * gap - (time.monotonic() - t0)
            if wait > 0:
                time.sleep(wait)
        try:
            return _one_http(ctx, ps[i], items[i] if i < len(items) else {'json': {}})
        except NodeFail as e:
            return e
    if len(ps) == 1:
        res = [go(0)]
    else:
        with cf.ThreadPoolExecutor(min(PARALLEL, len(ps))) as pool:
            res = list(pool.map(go, range(len(ps))))
    out = []
    for i, r in enumerate(res):
        if isinstance(r, NodeFail):
            if not ctx.soft:
                raise r
            out.append({'json': {'error': r.soft}, 'pairedItem': {'item': i}})
            continue
        for x in r:
            out.append(dict(x, pairedItem={'item': i}))
    return [out]


# ---------- база ----------
def lit(v) -> str:
    """Значение в текст запроса — как pg-promise, которым пользуется n8n."""
    if v is None:
        return 'null'
    if v is True or v is False:
        return 'true' if v else 'false'
    if isinstance(v, int):
        return f'({v})' if v < 0 else str(v)
    if isinstance(v, float):
        if v != v or v in (float('inf'), float('-inf')):
            return "'NaN'" if v != v else "'+Infinity'" if v > 0 else "'-Infinity'"
        s = str(int(v)) if v.is_integer() and abs(v) < 1e15 else repr(v)
        return f'({s})' if v < 0 else s
    if isinstance(v, (list, tuple)):
        return 'array[' + ','.join(lit(x) for x in v) + ']' if v else "'{}'"
    if isinstance(v, dict):
        v = json.dumps(v, ensure_ascii=False, separators=(',', ':'))
    return "'" + str(v).replace('\x00', '').replace("'", "''") + "'"


def _iso(v: dt.datetime) -> str:
    if v.tzinfo is None:
        import zoneinfo
        v = v.replace(tzinfo=zoneinfo.ZoneInfo('Europe/Sofia'))
    v = v.astimezone(dt.timezone.utc)
    return v.strftime('%Y-%m-%dT%H:%M:%S.') + f'{v.microsecond // 1000:03d}Z'


def cell(v, oid: int):
    """Значение столбца — в том виде, в каком его отдавал n8n: bigint и numeric — строкой, время — ISO с миллисекундами."""
    if v is None:
        return None
    if oid in (20, 1700):
        return str(v)
    if oid in (1016, 1231):
        return [None if x is None else str(x) for x in v]
    if isinstance(v, dt.datetime):
        return _iso(v)
    if isinstance(v, dt.date):
        return _iso(dt.datetime(v.year, v.month, v.day))
    if isinstance(v, dt.timedelta):
        s, out = int(v.total_seconds()), {}
        for k, n in (('days', 86400), ('hours', 3600), ('minutes', 60), ('seconds', 1)):
            if s // n:
                out[k] = s // n
            s %= n
        return out
    if isinstance(v, decimal.Decimal):
        return str(v)
    if isinstance(v, (bytes, memoryview)):
        return {'type': 'Buffer', 'data': list(bytes(v))}
    if isinstance(v, list):
        return [cell(x, 0) for x in v]
    if isinstance(v, (str, int, float, bool, dict)):
        return v
    return str(v)


# Запрос ничего не вернул: n8n отдаёт «пусто» (дальше процесс не идёт), только если каждая его команда — SELECT; иначе { success: true }.
# Правило — как в узле Postgres n8n (isSelectQuery): без строк и комментариев, WITH … SELECT — тоже SELECT, слова в скобках не в счёт
SQL_QUIET = re.compile(r"/\*.*?(?:\*/|\Z)|--[^\n]*|\$\$.*?(?:\$\$|\Z)|(\$[A-Za-z_][A-Za-z0-9_]*\$).*?(?:\1|\Z)|(?<![A-Za-z0-9_])[eE]'(?:\\.|''|[^'\\])*(?:'|\Z)|'(?:''|[^'])*(?:'|\Z)|\"(?:\\.|[^\"\\])*(?:\"|\Z)", re.S)
SQL_WORDS = re.compile(r'[()]|[A-Za-z_][A-Za-z0-9_]*')


def _command(sql: str) -> str:
    depth = 0
    for w in SQL_WORDS.findall(sql):
        if w in '()':
            depth = depth + 1 if w == '(' else max(0, depth - 1)
        elif not depth and w.upper() in ('SELECT', 'INSERT', 'UPDATE', 'DELETE', 'MERGE'):
            return w.upper()
    return ''


def select_only(sql: str) -> bool:
    bare = SQL_QUIET.sub(lambda m: ' ' if m[0][0] in '/-$' else "''", sql)
    return all(_command(x) == 'SELECT' for x in bare.split(';') if x.strip())


def postgres(ctx, node, items):
    if (node['parameters'].get('operation') or '') != 'executeQuery':
        raise NodeFail('Движок умеет в базе только «Выполнить запрос»')
    sqls = []
    for p in ctx.params():
        sql, vals = p.get('query') or '', (p.get('options') or {}).get('queryReplacement', '')
        if isinstance(vals, list):
            sql = re.sub(r'\$(\d+)(?!\d)', lambda m: lit(vals[int(m.group(1)) - 1]) if 0 < int(m.group(1)) <= len(vals) else m.group(0), sql)
        elif vals not in ('', None):
            raise NodeFail('Query Parameters must be a string of comma-separated values or an array of values')
        sqls.append(sql.strip().rstrip(';'))
    out, k = [], 0
    try:
        with db.pool.connection() as c:
            with c.cursor(row_factory=tuple_row) as cur:
                cur.execute(';\n'.join(sqls) if len(sqls) > 1 else sqls[0])
                while True:
                    if cur.description:
                        cols = [(d.name, d.type_code) for d in cur.description]
                        for row in cur.fetchall():
                            out.append({'json': {n: cell(v, o) for (n, o), v in zip(cols, row)}, 'pairedItem': {'item': k}})
                    k += 1
                    if not cur.nextset():
                        break
    except Exception as e:
        if e.__class__.__module__.split('.')[0] not in ('psycopg', 'psycopg_pool'):
            raise
        diag = getattr(e, 'diag', None)
        if ctx.soft:
            msg = str(getattr(diag, 'message_primary', None) or e)[:900]
            return [[{'json': {'message': msg, 'error': {'message': msg, 'code': getattr(diag, 'sqlstate', None)}}}]]
        raise NodeFail(str(getattr(diag, 'message_primary', None) or e)[:900], str(getattr(diag, 'message_detail', None) or getattr(diag, 'message_hint', None) or '')[:600])
    if not out and not all(select_only(s) for s in sqls):
        out = [{'json': {'success': True}, 'pairedItem': [{'item': i} for i in range(len(items))]}]
    return [out]


# ---------- условия ----------
def _truthy(v) -> bool:
    return not (v is None or v is False or v == 0 or v == '' or (isinstance(v, float) and v != v))


def _as(v, kind: str):
    if v is None:
        return None
    if kind == 'boolean':
        if isinstance(v, bool):
            return v
        if isinstance(v, str) and v.lower() in ('true', 'false'):
            return v.lower() == 'true'
        if v in (1, '1'):
            return True
        if v in (0, '0'):
            return False
        return _truthy(v)
    if kind == 'number':
        if isinstance(v, bool):
            return int(v)
        if isinstance(v, (int, float)):
            return v
        try:
            f = float(str(v).strip() or 0)
            return int(f) if f.is_integer() else f
        except ValueError:
            raise NodeFail(f"Conversion error: the string '{v}' can't be converted to a number")
    if kind == 'string':
        return v if isinstance(v, str) else _js_text(v)
    return v


def _cond(c: dict, cs: bool = True) -> bool:
    op = c.get('operator') or {}
    kind, name = op.get('type') or 'string', op.get('operation') or 'equals'
    left = _as(c.get('leftValue'), kind)
    right = None if op.get('singleValue') else _as(c.get('rightValue'), op.get('rightType') or kind)
    if name == 'exists':
        return c.get('leftValue') is not None
    if name == 'notExists':
        return c.get('leftValue') is None
    if kind == 'string':
        a, b = left or '', right or ''
        if not cs:
            a, b = a.lower(), b.lower()
        t = {'equals': a == b, 'notEquals': a != b, 'empty': not a, 'notEmpty': bool(a), 'contains': b in a, 'notContains': b not in a,
             'startsWith': a.startswith(b), 'endsWith': a.endswith(b)}
    elif kind == 'number':
        n = left is not None and right is not None
        z, w = left if left is not None else 0, right if right is not None else 0
        und = 'leftValue' not in c      # undefined > 5 — всегда «нет», null > 5 считается как 0 > 5
        t = {'equals': left == right and not und, 'notEquals': left != right, 'gt': (n or not und) and z > w, 'lt': (n or not und) and z < w,
             'gte': (n or not und) and z >= w, 'lte': (n or not und) and z <= w, 'empty': left is None, 'notEmpty': left is not None}
    elif kind == 'boolean':
        t = {'true': bool(left), 'false': not left, 'equals': left == right, 'notEquals': left != right, 'empty': left is None, 'notEmpty': left is not None}
    else:
        t = {}
    if name not in t:
        raise NodeFail(f'Движок не знает условие «{kind} {name}»')
    return t[name]


def passes(block: dict) -> bool:
    cs = (block.get('options') or {}).get('caseSensitive', True)
    res = [_cond(c, cs) for c in block.get('conditions') or []]
    return any(res) if block.get('combinator') == 'or' else all(res)


def if_(ctx, node, items):
    yes, no = [], []
    for p, it in zip(ctx.params(), items):
        (yes if passes(p['conditions']) else no).append(it)
    return [yes, no]


def filter_(ctx, node, items):
    return if_(ctx, node, items)


def switch(ctx, node, items):
    rules = (node['parameters'].get('rules') or {}).get('values') or []
    opt = node['parameters'].get('options') or {}
    rest = opt.get('fallbackOutput')                     # куда элемент, который не подошёл ни под одно правило: none, extra (отдельный выход) или номер
    out = [[] for _ in rules] + ([[]] if rest == 'extra' else [])
    for p, it in zip(ctx.params(), items):
        hit = False
        for k, r in enumerate(p['rules']['values']):
            if passes(r['conditions']):
                out[k].append(it)
                hit = True
                if not opt.get('allMatchingOutputs'):
                    break
        if not hit and rest not in (None, 'none'):
            out[-1 if rest == 'extra' else int(rest)].append(it)
    return out


# ---------- простые ----------
def code(ctx, node, items):
    p = node.get('parameters') or {}
    return [ctx.code(p.get('jsCode') or '', p.get('mode') or 'runOnceForAllItems')]


def set_(ctx, node, items):
    out = []
    for i, (p, it) in enumerate(zip(ctx.params(), items)):
        j = {}
        for a in ((p.get('assignments') or {}).get('assignments') or []):
            v, kind = a.get('value'), a.get('type') or 'string'
            if v is not None and kind == 'string' and not isinstance(v, str):
                v = _js_text(v)
            elif kind == 'number' and isinstance(v, str):
                v = _as(v, 'number')
            elif kind == 'boolean' and v is not None:
                v = _as(v, 'boolean')
            elif kind in ('object', 'array') and isinstance(v, str):
                v = json.loads(v)
            j[a['name']] = v
        o = {'json': j, 'pairedItem': {'item': i}}
        if it.get('binary') and not (p.get('options') or {}).get('stripBinary'):
            o['binary'] = it['binary']
        out.append(o)
    return [out]


def no_op(ctx, node, items):
    return [items]


def wait(ctx, node, items):
    p = ctx.params()[0]
    ctx.sleep(float(p.get('amount') or 5) * {'seconds': 1, 'minutes': 60, 'hours': 3600, 'days': 86400}[p.get('unit') or 'seconds'] * WAIT_SCALE)
    return [items]


WAIT_SCALE = float(os.environ.get('FLOW_WAIT_SCALE') or 1)     # проверки: ждать в 10 раз меньше


def stop_and_error(ctx, node, items):
    p = ctx.params()[0]
    raise NodeFail(_js_text(p.get('errorMessage')) or 'Остановлено процессом')


def execute_workflow(ctx, node, items):
    from . import runs
    p = ctx.params()
    wid = p[0].get('workflowId')
    wid = str(wid.get('value') if isinstance(wid, dict) else wid)
    hold = (p[0].get('options') or {}).get('waitForSubWorkflow', True) is not False
    packs = [[x] for x in items] if p[0].get('mode') == 'each' else [items]
    out: list = []
    for k, pack in enumerate(packs):
        key = f'{ctx.name}|{ctx.index}|{k}'
        clean = [{'json': x.get('json') or {}, **({'binary': x['binary']} if x.get('binary') else {})} for x in pack]
        try:
            res = runs.child(ctx.run, wid, clean, key, hold)
        except NodeFail as e:
            if ctx.soft:
                out = out or [[]]
                out[0].append({'json': {'error': e.message}, 'pairedItem': {'item': k}})
                continue
            raise NodeFail(e.message if p[0].get('mode') != 'each' else f'Error executing workflow with item at index {k}', e.message if p[0].get('mode') == 'each' else e.description)
        if not hold:
            out = out or [[]]
            out[0] += pack
            continue
        for b, branch in enumerate(res):
            while len(out) <= b:
                out.append([])
            for n, x in enumerate(branch or []):
                o = {'json': x.get('json') or {}, 'pairedItem': {'item': k if len(packs) > 1 or len(items) == 1 else (n if len(branch) == len(items) else 0)}}
                if x.get('binary'):
                    o['binary'] = x['binary']
                out[b].append(o)
    return out or [[]]


# ---------- файлы ----------
def _size(n: int) -> str:
    if n < 1000:
        return f'{n} B'
    for u in ('kB', 'MB', 'GB', 'TB'):
        n /= 1000
        if n < 1000:
            return f'{n:.3g} {u}'
    return f'{n:.0f} PB'


def read_file(ctx, node, items):
    out = []
    for i, p in enumerate(ctx.params()):
        path = str(p.get('fileSelector') or '')
        if not os.path.isfile(path):
            continue          # узел n8n (версия 1): файла нет — элемента нет
        ext = os.path.splitext(path)[1].lstrip('.')
        mime = {'srt': 'application/x-subrip', 'mp4': 'video/mp4', 'jpg': 'image/jpeg'}.get(ext) or mimetypes.guess_type(path)[0] or 'text/plain'
        b = {'path': path, 'fileName': os.path.basename(path), 'mimeType': mime}
        j = {'mimeType': mime, 'fileType': 'video' if mime.startswith('video/') else 'image' if mime.startswith('image/') else 'text' if mime.startswith('text/') else None,
             'fileName': b['fileName'], 'fileExtension': ext, 'fileSize': _size(os.path.getsize(path))}
        out.append({'json': {k: v for k, v in j.items() if v is not None}, 'binary': {'data': b}, 'pairedItem': {'item': i}})
    return [out]


def convert_to_file(ctx, node, items):
    ps = ctx.params()
    op = node['parameters'].get('operation')
    out = []

    def pack(raw: bytes, name: str, mime: str, i):
        p = _tmp_file(ctx, name)
        with open(p, 'wb') as f:
            f.write(raw)
        return {'json': {}, 'binary': {ps[0].get('binaryPropertyName') or 'data': {'path': p, 'fileName': name, 'mimeType': mime}}, 'pairedItem': i}
    if op == 'toJson' and node['parameters'].get('mode') == 'once':
        o = ps[0].get('options') or {}
        raw = json.dumps([x.get('json') for x in items], ensure_ascii=False, indent=2 if o.get('format') else None, separators=None if o.get('format') else (',', ':')).encode()
        return [[pack(raw, o.get('fileName') or 'file.json', 'application/json', [{'item': i} for i in range(len(items))])]]
    if op == 'toText':
        for i, (p, it) in enumerate(zip(ps, items)):
            v = it.get('json') or {}
            for k in str(p.get('sourceProperty') or '').split('.'):
                v = v.get(k) if isinstance(v, dict) else None
            if v is None:
                raise NodeFail(f"The value in '{p.get('sourceProperty')}' is not set")
            raw = (v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, separators=(',', ':'))).encode()
            name = (p.get('options') or {}).get('fileName') or 'file.txt'
            out.append(pack(raw, name, mimetypes.guess_type(name)[0] or 'text/plain', {'item': i}))
        return [out]
    raise NodeFail(f'Движок не умеет делать файл так: {op}')


# ---------- Telegram ----------
def tg_call(token: str, method: str, body: dict, files: dict | None = None, timeout: float = 60):
    """Запрос к боту. Адрес содержит токен — в ошибки он не попадает. До Telegram не достучались — повтор 3 раза (сообщение точно не ушло)."""
    for n in range(4):
        try:
            if files:
                for f in files.values():
                    f[1].seek(0)
                r = httpx.post(f'{TG_API}/bot{token}/{method}', data={k: v if isinstance(v, str) else _js_text(v) for k, v in body.items()}, files=files, timeout=timeout)
            else:
                r = httpx.post(f'{TG_API}/bot{token}/{method}', content=json.dumps(body, ensure_ascii=False).encode('utf-8', 'replace'),
                               headers={'content-type': 'application/json'}, timeout=timeout)
            break
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            if n == 3:
                raise net_fail(e, timeout, True)
            time.sleep((1, 3, 8)[n])
        except httpx.HTTPError as e:
            raise net_fail(e, timeout, True)
    try:
        d = r.json()
    except ValueError:
        d = None
    if r.status_code >= 400 or not isinstance(d, dict) or d.get('ok') is False:
        msg = str((d or {}).get('description') or r.reason_phrase or r.status_code)
        raise NodeFail(_status_text(r.status_code) if r.status_code >= 400 else msg, msg, r.status_code, 'NodeApiError', msg)
    return d


URLISH = re.compile(r'(https?|ftp|file)://\S+|www\.\S+|\S+\.\S+')


def telegram(ctx, node, items):
    q = node['parameters']
    res, op = q.get('resource') or 'message', q.get('operation')
    token = ctx.cred('telegramApi')['accessToken']
    out = []
    for i, (p, it) in enumerate(zip(ctx.params_each(), items)):
        try:
            if isinstance(p, NodeFail):
                raise NodeFail(p.message, name=p.name)
            extra = {k: v for k, v in (p.get('additionalFields') or {}).items() if k != 'appendAttribution' and v is not None}
            if res == 'callback' and op == 'answerQuery':
                d = tg_call(token, 'answerCallbackQuery', dict({'callback_query_id': p.get('queryId')}, **extra))
            elif res == 'file':
                d = tg_call(token, 'getFile', {'file_id': p.get('fileId')})
                fp = d['result']['file_path']
                name = fp.split('/')[-1]
                try:
                    r = httpx.get(f'{TG_API}/file/bot{token}/{fp}', timeout=120)
                    r.raise_for_status()
                except httpx.HTTPError:
                    raise NodeFail('Файл из Telegram не скачался', name='NodeApiError')
                path = _tmp_file(ctx, name)
                with open(path, 'wb') as f:
                    f.write(r.content)
                out.append({'json': d, 'binary': {'data': {'path': path, 'fileName': name, 'mimeType': mimetypes.guess_type(name)[0] or 'application/octet-stream'}}, 'pairedItem': {'item': i}})
                continue
            elif res == 'message' and op == 'sendDocument':
                b = _bin_of(it, p.get('binaryPropertyName') or 'data')
                name = extra.pop('fileName', None) or b.get('fileName')
                if not name:
                    raise NodeFail('File name is needed to sendDocument')
                fh, _ = bin_open(b)
                body = dict({'chat_id': p.get('chatId')}, **extra)
                body['disable_notification'] = _js_text(body.get('disable_notification') or False)
                d = tg_call(token, 'sendDocument', body, {'document': (str(name), fh, b.get('mimeType') or 'application/octet-stream')}, timeout=300)
            elif res == 'message' and op in (None, 'sendMessage'):
                body = {'chat_id': p.get('chatId'), 'text': p.get('text')}
                if not URLISH.search(str(body['text'] or '')) or 'disable_web_page_preview' not in extra:
                    body['disable_web_page_preview'] = True
                extra.setdefault('parse_mode', 'Markdown')
                body.update(extra)
                if p.get('replyMarkup') == 'inlineKeyboard':
                    body['reply_markup'] = {'inline_keyboard': [[dict({'text': b.get('text')}, **(b.get('additionalFields') or {})) for b in (r.get('row') or {}).get('buttons') or []]
                                                                for r in (p.get('inlineKeyboard') or {}).get('rows') or [] if (r.get('row') or {}).get('buttons') is not None]}
                elif p.get('replyMarkup') not in (None, 'none'):
                    raise NodeFail(f'Движок не знает кнопки «{p.get("replyMarkup")}»')
                d = tg_call(token, 'sendMessage', {k: v for k, v in body.items() if v is not None})
            else:
                raise NodeFail(f'Движок не умеет в Telegram: {res} {op}')
            out.append({'json': d, 'pairedItem': {'item': i}})
        except NodeFail as e:
            if not ctx.soft:
                raise
            out.append({'json': {'error': e.description or e.message}, 'pairedItem': {'item': i}})
    return [out]


# ---------- YouTube ----------
def yt_upload(token, path_or_bin: dict, meta: dict, note=None, save=None, sleep=time.sleep) -> dict:
    """Загрузка видео кусками с докачкой. token(force) — доступ Google. note/save — адрес начатой загрузки: после перезапуска Студии
    продолжаем её, а не грузим второй раз (второй раз — это второе видео на канале). Возвращает ответ YouTube с id."""
    fh, size = bin_open(path_or_bin)
    session = (note or {}).get('session')
    if (note or {}).get('done'):
        return note['done']
    if session is None:
        q = urllib.parse.urlencode({'uploadType': 'resumable', 'part': 'snippet,status,recordingDetails', 'notifySubscribers': 'false'})
        for k in (0, 1):
            try:
                r = httpx.post(f'{GOOGLE_API}/upload/youtube/v3/videos?{q}', content=json.dumps(meta, ensure_ascii=False).encode(), timeout=60,
                               headers={'Authorization': 'Bearer ' + token(k == 1), 'Content-Type': 'application/json', 'X-Upload-Content-Length': str(size),
                                        'X-Upload-Content-Type': path_or_bin.get('mimeType') or 'video/mp4'})
            except httpx.HTTPError as e:
                raise net_fail(e, 60, True)
            if r.status_code != 401:
                break
        if r.status_code >= 400:
            raise http_fail(r.status_code, r.text, True)
        session = r.headers.get('location')
        if not session:
            raise NodeFail('YouTube не дал адрес загрузки')
        if save:
            save({'session': session, 'size': size})
        pos = 0
    else:
        pos = None         # спросим, сколько уже дошло
    fails = 0
    while True:
        try:
            if pos is None:
                r = httpx.put(session, headers={'Content-Range': f'bytes */{size}', 'Content-Length': '0'}, timeout=60)
            else:
                fh.seek(pos)
                part = fh.read(YT_CHUNK)
                r = httpx.put(session, content=part, headers={'Content-Range': f'bytes {pos}-{pos + len(part) - 1}/{size}', 'Content-Length': str(len(part))}, timeout=600)
        except httpx.HTTPError as e:
            fails += 1
            if fails > 8:
                raise net_fail(e, 600, True)
            sleep(min(60, 2 ** fails))
            pos = None
            continue
        if r.status_code in (200, 201):
            d = r.json()
            if save:
                save({'session': session, 'size': size, 'done': d})
            return d
        if r.status_code == 308:
            m = re.search(r'(\d+)$', r.headers.get('range') or '')
            pos = int(m.group(1)) + 1 if m else 0
            fails = 0
            continue
        if r.status_code in (500, 502, 503, 504, 429):
            fails += 1
            if fails > 8:
                raise http_fail(r.status_code, r.text, True)
            sleep(min(60, 2 ** fails))
            pos = None
            continue
        raise http_fail(r.status_code, r.text, True)


def youtube(ctx, node, items):
    q = node['parameters']
    if q.get('resource') != 'video' or q.get('operation') != 'upload':
        raise NodeFail('Движок умеет на YouTube только загрузку видео')
    c = ctx.cred('youTubeOAuth2Api')
    out = []
    for i, (p, it) in enumerate(zip(ctx.params(), items)):
        try:
            o = p.get('options') or {}
            sn = {'title': p.get('title'), 'categoryId': p.get('categoryId'), 'description': o.get('description'),
                  'tags': str(o['tags']).split(',') if o.get('tags') is not None else None, 'defaultLanguage': o.get('defaultLanguage')}
            st = {k: o.get(k) for k in ('privacyStatus', 'embeddable', 'publicStatsViewable', 'publishAt', 'selfDeclaredMadeForKids', 'license')}
            meta = {'snippet': {k: v for k, v in sn.items() if v is not None}, 'status': {k: v for k, v in st.items() if v is not None}, 'recordingDetails': {}}
            d = yt_upload(lambda force=False: logins.google(c, force=force), _bin_of(it, p.get('binaryProperty') or 'data'), meta, ctx.note(i), lambda v, n=i: ctx.set_note(n, v), ctx.sleep)
            out.append({'json': {'uploadId': d.get('id')}, 'pairedItem': {'item': i}})
        except NodeFail as e:
            if not ctx.soft:
                raise
            out.append({'json': {'error': e.message}, 'pairedItem': {'item': i}})
    return [out]


# ---------- голос ----------
def openai(ctx, node, items):
    if node['parameters'].get('resource') != 'audio' or node['parameters'].get('operation') != 'transcribe':
        raise NodeFail('Движок умеет в OpenAI только расшифровку голоса')
    c, out = ctx.cred('openAiApi'), []
    for i, (p, it) in enumerate(zip(ctx.params(), items)):
        try:
            b = _bin_of(it, p.get('binaryPropertyName') or 'data')
            fh, _ = bin_open(b)
            data = {'model': 'whisper-1'}
            if (p.get('options') or {}).get('language'):
                data['language'] = p['options']['language']
            base = str(c.get('url') or 'https://api.openai.com/v1').rstrip('/')
            try:
                r = httpx.post(base + '/audio/transcriptions', headers={'Authorization': 'Bearer ' + c['apiKey']}, data=data,
                               files={'file': (b.get('fileName') or 'voice.oga', fh, b.get('mimeType') or 'audio/ogg')}, timeout=300)
            except httpx.HTTPError as e:
                raise net_fail(e, 300, True)
            if r.status_code >= 400:
                raise http_fail(r.status_code, r.text, True)
            out.append({'json': r.json(), 'pairedItem': {'item': i}})
        except NodeFail as e:
            if not ctx.soft:
                raise
            out.append({'json': {'error': e.message}, 'pairedItem': {'item': i}})
    return [out]


def n8n_list(ctx, node, items):
    """«Все воркфлоу» для субботней копии: графы — у n8n, пока он работает, потом — свои."""
    from .. import n8n
    from . import runs
    try:
        data = [n8n.workflow(w) for w in n8n.workflows(True)] if n8n.enabled() else []
    except n8n.N8nError:
        data = []
    return [[{'json': w, 'pairedItem': {'item': 0}} for w in (data or [f.raw for f in runs.flows().values()])]]


TYPES = {'httpRequest': http_request, 'code': code, 'postgres': postgres, 'if': if_, 'filter': filter_, 'switch': switch, 'set': set_, 'noOp': no_op, 'wait': wait,
         'stopAndError': stop_and_error, 'executeWorkflow': execute_workflow, 'readWriteFile': read_file, 'convertToFile': convert_to_file, 'telegram': telegram,
         'youTube': youtube, 'openAi': openai, 'n8n': n8n_list}
TRIGGERS = {'scheduleTrigger', 'webhook', 'executeWorkflowTrigger', 'errorTrigger', 'telegramTrigger'}
