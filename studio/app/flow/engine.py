"""Движок процессов: выполняет граф процесса внутри Студии — по тем же правилам, что n8n (порядок узлов v1, ветки, повторы,
«продолжить при ошибке», парные элементы). Узлы Code и выражения исполняет Node (box.js), остальное — Python (nodes.py).

Почему свой: Алекс, 23.12 — «чтобы всё работало на едином коде, а не на n8n». Логика процессов не переписывалась: те же графы и тот же
код узлов, что проверены на живых выпусках, лежат в graphs/, а совпадение с настоящим n8n 2.49.5 проверяет n8n/tests/flow_twin.py.

Чем лучше n8n: каждый узел пишется в базу (store.py), и процесс переживает перезапуск Студии — продолжается с того узла, где остановился.
"""
import datetime as dt
import json
import logging
import threading
import time
import uuid

from . import store
from .box import Box, BoxError

log = logging.getLogger('studio.flow')
OWNER = uuid.uuid4().hex[:12]       # эта Студия (процесс): чей запуск, если их вдруг две
MAX_RESUMES = 6                     # столько раз подряд продолжаем после перезапуска, потом — сбой
RUN_MAX_S = 6 * 3600                # запуск дольше 6 часов останавливаем: так долго не идёт ни один выпуск
NN = 'n8n-nodes-base.'


class NodeFail(Exception):
    """Узел не справился. message/description — как у n8n (их читает код процессов), code — ответ сервера, soft — что класть в json.error."""

    def __init__(self, message: str, description: str = '', http_code=None, name: str = 'NodeOperationError', soft=None):
        super().__init__(message)
        self.message, self.description, self.http_code, self.name = message, description or '', http_code, name
        self.soft = soft if soft is not None else message
        self.node = None

    def data(self) -> dict:
        d = {'message': self.message, 'name': self.name, 'description': self.description or None, 'node': {'name': self.node} if self.node else None,
             'httpCode': str(self.http_code) if self.http_code else None}
        return {k: v for k, v in d.items() if v is not None}


class Stopped(Exception):
    """Запуск остановили (Студия выключается или человек нажал «Остановить»)."""


class Flow:
    """Граф процесса: узлы, связи, настройки. Стикеры не в счёт."""

    def __init__(self, g: dict):
        self.id, self.name = str(g['id']), g.get('name') or str(g['id'])
        self.settings = g.get('settings') or {}
        self.nodes = {n['name']: n for n in g['nodes'] if not n['type'].endswith('.stickyNote')}
        self.links = {}
        for src, types in (g.get('connections') or {}).items():
            if src in self.nodes:
                self.links[src] = [[c['node'] for c in (outs or []) if c['node'] in self.nodes] for outs in (types.get('main') or [])]
        self.raw = g

    def kind(self, name: str) -> str:
        return self.nodes[name]['type'].split('.')[-1]

    def find(self, kind: str) -> list:
        return [n for n in self.nodes if self.kind(n) == kind]

    @property
    def tz(self) -> str:
        return self.settings.get('timezone') or 'Europe/Sofia'


def has_expr(v) -> bool:
    if isinstance(v, str):
        return v.startswith('=')
    if isinstance(v, dict):
        return any(has_expr(x) for x in v.values())
    if isinstance(v, list):
        return any(has_expr(x) for x in v)
    return False


def whole(runs: list) -> list:
    """Проходы узла → один выход: ветка к ветке."""
    n = max([len(r) for r in runs] or [0])
    return [[it for r in runs if b < len(r) for it in (r[b] or [])] for b in range(n)] or [[]]


class Run:
    """Один запуск процесса. Живёт в своём потоке; дочерний с ожиданием — в потоке родителя."""

    def __init__(self, flow: Flow, mode: str = 'trigger', parent=None, key=None, quiet=(), rid=None):
        self.flow, self.mode, self.parent, self.key = flow, mode, parent, key
        self.quiet = set(quiet)                 # узлы-проверки: пока идут только они, запуск в базу не пишем
        self._id = rid
        self.out: dict = {}                     # узел → [{out, src}, …] по проходам
        self.stack: list = []                   # что дальше: [узел, {node, output, run}]
        self.pending: list = []                 # выполненные узлы, которых ещё нет в базе
        self.saved = rid is not None
        self.seq, self.trigger, self.last, self.episode = 0, '', None, None
        self.started = dt.datetime.now(dt.timezone.utc)
        self.t0 = time.monotonic()
        self.box, self.stat0 = None, None
        self.stop = threading.Event()
        self.node_now = None
        self.notes: dict = {}
        self.thread, self.result, self.failed = None, None, None

    # ---------- номер, коробка, память ----------
    @property
    def id(self) -> int:
        if self._id is None:
            self._id = store.next_id()
        return self._id

    def js(self) -> Box:
        if self.box is None:
            b = Box()
            stat = store.stat_get(self.flow.id) if 'getWorkflowStaticData' in json.dumps(self.flow.raw, ensure_ascii=False) else {}
            self.stat0 = json.dumps(stat, ensure_ascii=False)
            b.call('init', exec={'id': str(self.id), 'mode': 'production'}, wf={'id': self.flow.id, 'name': self.flow.name}, nodes=list(self.flow.nodes),
                   links=self.flow.links, stat=stat)
            for name, runs in self.out.items():
                for i, r in enumerate(runs):
                    if r is not None:
                        b.call('put', node=name, run=i, out=r['out'], src=r['src'])
            self.box = b
        return self.box

    def close(self) -> None:
        if self.box is not None:
            self.box.close()
            self.box = None

    def sleep(self, seconds: float) -> None:
        """Ожидание, которое можно прервать (выключение Студии, «Остановить»)."""
        if self.stop.wait(max(0.0, seconds)):
            raise Stopped()

    # ---------- ход ----------
    def begin(self, trigger: str, items: list) -> 'Run':
        self.trigger = trigger
        self._done(trigger, None, [[dict(x) for x in items]], time.time(), 'success')
        return self

    def go(self) -> list:
        """До конца. Возвращает выход последнего узла (ветки → элементы); ошибка узла — NodeFail с именем узла."""
        while self.stack:
            if self.stop.is_set():
                raise Stopped()
            if time.monotonic() - self.t0 > RUN_MAX_S:
                raise NodeFail(f'процесс идёт дольше {RUN_MAX_S // 3600} часов — остановлен')
            name, src = self.stack[0]
            node = self.flow.nodes[name]
            if not self.saved and (self.mode != 'trigger' or (self._works(name) and name not in self.quiet) or time.monotonic() - self.t0 > 20):
                self.save(name)
            self.node_now = name
            t = time.time()
            try:
                out, soft = self._exec(name, node, src)
            except (NodeFail, BoxError) as e:
                f = e if isinstance(e, NodeFail) else NodeFail(str(e) + (f' [line {e.line}]' if e.line else ''), e.description, name=e.name)
                f.node = name
                self.last = name
                self.pending.append(self._row(name, src, [], t, 'error', f.data()))
                raise f from e
            self.stack.pop(0)
            if out is None:            # узел ничего не дал (код без возврата) — дальше по этой ветке не идём
                self.save(None) if self.saved else None
                continue
            self._done(name, src, out, t, 'error' if soft else 'success', soft)
        return self.tail()

    def tail(self) -> list:
        """Чем закончился процесс: выход последнего узла. Под-процесс отдаёт родителю все проходы этого узла подряд, вебхук отвечает последним (как n8n)."""
        runs = [r['out'] for r in self.out.get(self.last) or []]
        return whole(runs) if self.parent is not None else (runs or [[[]]])[-1]

    def _works(self, name: str) -> bool:
        """Узел, после которого запуск уже что-то сделал снаружи (или ждёт): до него — пустая проверка."""
        return self.flow.kind(name) in ('httpRequest', 'telegram', 'youTube', 'executeWorkflow', 'wait', 'openAi', 'googleSheets')

    def items_of(self, src, once: bool = False) -> list:
        r = (self.out.get(src['node']) or [])[src['run']]
        items = (r['out'][src['output']] if src['output'] < len(r['out']) else []) or []
        return items[:1] if once else items

    def _row(self, name, src, out, t, status, error=None) -> dict:
        self.seq += 1
        return {'seq': self.seq, 'node': name, 'run': len(self.out.get(name) or []), 'src': src, 'out': out, 'status': status, 'error': error,
                'at': dt.datetime.fromtimestamp(t, dt.timezone.utc), 'ms': int((time.time() - t) * 1000)}

    def _done(self, name, src, out, t, status, error=None) -> None:
        """Узел выполнен: записать выход, поставить следующих (верхний левый — первым, как в n8n v1)."""
        row = self._row(name, src, out, t, status, error)
        self.out.setdefault(name, []).append({'out': out, 'src': src})
        if self.box is not None:
            self.box.call('put', node=name, run=row['run'], out=out, src=src)
        self.last = name
        if self.episode is None:
            for it in out[0][:1] if out else []:
                j = it.get('json') or {}
                self.episode = next((str(j[k]) for k in ('episode_id', 'script_id') if isinstance(j, dict) and isinstance(j.get(k), str) and j.get(k)), None)
        nxt = []
        for i, targets in enumerate(self.flow.links.get(name) or []):
            if i < len(out) and out[i]:
                for to in targets:
                    x, y = (self.flow.nodes[to].get('position') or [0, 0])[:2]
                    nxt.append((y, x, to, i))
        nxt.sort(key=lambda a: (-a[0], -a[1]))
        self.stack[:0] = [[to, {'node': name, 'output': i, 'run': row['run']}] for _, _, to, i in reversed(nxt)]
        self.pending.append(row)
        if self.saved:
            self.save(self.stack[0][0] if self.stack else None)

    def save(self, node) -> None:
        store.save({'id': self.id, 'flow_id': self.flow.id, 'name': self.flow.name, 'mode': self.mode, 'trigger': self.trigger, 'owner': OWNER, 'parent': self.parent,
                    'key': self.key, 'started': self.started, 'last': self.last, 'episode': self.episode}, self.pending, self.stack, node)
        self.pending, self.saved = [], True

    # ---------- один узел ----------
    def _exec(self, name: str, node: dict, src: dict):
        from . import nodes
        once = node.get('executeOnce') is True
        items = self.items_of(src, once)
        if node.get('disabled'):
            return [[dict(x, pairedItem={'item': i}) for i, x in enumerate(items)]], None
        fn = nodes.TYPES.get(node['type'].split('.')[-1])
        if fn is None:
            raise NodeFail(f'Движок не знает узел «{node["type"]}»')
        ctx = Ctx(self, name, node, src, items, once)
        tries = min(5, max(2, int(node.get('maxTries') or 3))) if node.get('retryOnFail') is True else 1
        pause = min(5000, max(0, int(node.get('waitBetweenTries') or 1000))) / 1000
        out, fail = None, None
        for k in range(tries):
            if k:
                self.sleep(pause)
            try:
                out, fail = fn(ctx, node, [dict(x, pairedItem={'item': i}) for i, x in enumerate(items)]), None
            except NodeFail as e:
                out, fail = None, e
                continue
            except BoxError as e:
                out, fail = None, e
                if e.name == 'BoxDied':
                    self.box = None
                continue
            except (Stopped, KeyboardInterrupt, SystemExit):
                raise
            except Exception as e:  # noqa — неожиданное внутри узла: это сбой узла (повторы и «при ошибке — дальше» работают), а не всего движка
                log.exception('движок: %s, узел %s', self.flow.name, name)
                out, fail = None, NodeFail(f'{e.__class__.__name__}: {e}'[:500], name=e.__class__.__name__)
                continue
            first = (((out or [[]])[0] or [{}])[0].get('json') or {}) if out else {}
            if first.get('error') in (None, False):
                break
        if fail is not None:
            if not ctx.soft:
                raise fail
            f = fail if isinstance(fail, NodeFail) else NodeFail(str(fail), fail.description, name=fail.name)
            return [[dict(x, pairedItem={'item': i}) for i, x in enumerate(items)]], dict(f.data(), node={'name': name})   # n8n отдаёт дальше вход узла
        if node.get('onError') == 'continueErrorOutput':
            out = self._split(self._pair(out, len(items)), items)
        out = self._pair(out, len(items))
        if node.get('alwaysOutputData') is True and not (out and out[0]):
            out = out or [[]]
            out[0] = [{'json': {}, 'pairedItem': [{'item': i} for i in range(len(items))]}]
        return out, None

    @staticmethod
    def _split(out, items: list):
        """«Ошибки — отдельным выходом»: удачные элементы — в первый, с ошибкой — в последний, вместе с полями своего входа."""
        good, bad = [], []
        for it in (out or [[]])[0] or []:
            j = it.get('json') or {}
            if not (j.get('error') and all(k in ('error', 'message', 'details') for k in j)):
                good.append(it)
                continue
            p = it.get('pairedItem')
            p = p[0] if isinstance(p, list) and p else p
            i = p.get('item') if isinstance(p, dict) else p
            src = (items[i].get('json') or {}) if isinstance(i, int) and i < len(items) else {}
            bad.append(dict(it, json={**src, **j}))
        return [good, bad]

    @staticmethod
    def _pair(out, n: int):
        """Из какого элемента входа получился каждый элемент выхода — если узел не сказал сам (правила n8n)."""
        if not out:
            return out
        same = len(out) == 1 and n == len(out[0] or [])
        for branch in out:
            for i, it in enumerate(branch or []):
                if it.get('pairedItem') is None:
                    if n == 1:
                        it['pairedItem'] = {'item': 0}
                    elif same:
                        it['pairedItem'] = {'item': i}
                    else:
                        return out
        return out

    # ---------- продолжение после перезапуска ----------
    @classmethod
    def restore(cls, row: dict, flow: Flow) -> 'Run':
        r = cls(flow, row['mode'], row.get('parent_id'), row.get('parent_key'), rid=row['id'])
        for n in store.nodes_of(row['id']):
            r.seq = max(r.seq, n['seq'])
            if n['status'] == 'error' and n['out'] == [] and n['error']:
                continue
            r.out.setdefault(n['node'], []).append({'out': n['out'], 'src': n['src']})
        r.stack = json.loads(row['stack'] or '[]')
        r.trigger, r.last, r.episode, r.started, r.notes = row['trigger_node'], row['last_node'], row['episode_id'], row['started_at'], row.get('notes') or {}
        return r


class Ctx:
    """Что узлу нужно от движка: параметры с посчитанными выражениями, код, входы сервисов, ожидание, заметки."""

    def __init__(self, run: Run, name: str, node: dict, src: dict, items: list, once: bool):
        self.run, self.name, self.node, self.src, self.items, self.once = run, name, node, src, items, once
        self.soft = node.get('onError') in ('continueRegularOutput', 'continueErrorOutput') or node.get('continueOnFail') is True
        self.index = len(run.out.get(name) or [])

    def params(self, params=None) -> list:
        """Параметры узла для каждого элемента входа."""
        p = self.node.get('parameters') or {} if params is None else params
        if not has_expr(p):
            return [p] * max(1, len(self.items))
        return self.run.js().call('params', node=self.name, run=self.index, src=self.src, once=self.once, params=p)

    def params_each(self) -> list:
        """То же, но у узла с «при ошибке — дальше» выражение, которое не посчиталось, — ошибка одного элемента (NodeFail на его месте)."""
        p = self.node.get('parameters') or {}
        if not self.soft or not has_expr(p):
            return self.params()
        res = self.run.js().call('params', node=self.name, run=self.index, src=self.src, once=self.once, params=p, each=True)
        return [r['ok'] if 'ok' in r else NodeFail(r['err']['message'], r['err'].get('description') or '', name=r['err'].get('name') or 'ExpressionError') for r in res]

    def code(self, js: str, mode: str) -> list:
        r = self.run.js().call('code', limit=300, node=self.name, run=self.index, src=self.src, once=self.once, js=js, mode=mode, soft=self.soft)
        stat = json.dumps(r.get('stat') or {}, ensure_ascii=False)
        if self.run.stat0 is not None and stat != self.run.stat0:
            store.stat_set(self.run.flow.id, r['stat'])
            self.run.stat0 = stat
        return r['out']

    def cred(self, kind: str) -> dict:
        from . import logins
        c = (self.node.get('credentials') or {}).get(kind) or {}
        return logins.get(str(c.get('id') or ''), kind, c.get('name') or '')

    def note_key(self, i: int) -> str:
        return f'{self.name}|{self.index}|{i}'

    def note(self, i: int):
        return self.run.notes.get(self.note_key(i))

    def set_note(self, i: int, value) -> None:
        if not self.run.saved:
            self.run.save(self.name)
        self.run.notes[self.note_key(i)] = value
        store.note(self.run.id, self.note_key(i), value)

    def sleep(self, s: float) -> None:
        self.run.sleep(s)
