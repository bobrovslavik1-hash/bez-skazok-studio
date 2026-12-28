"""Правка процессов n8n через MCP Студии (05.12): чтобы любой аккаунт Claude правил n8n без переходника на компьютере.
Перед каждой записью — копия прежнего графа в studio_n8n_backups (откат: n8n_undo). Опубликованный процесс после записи
публикуется заново и проверяется, что живая версия = сохранённой."""
import json
import logging
import pathlib
import re
import uuid

from psycopg.types.json import Jsonb

from . import db, n8n

log = logging.getLogger('studio.n8nedit')

SETTINGS = ('executionOrder', 'timezone', 'saveDataErrorExecution', 'saveDataSuccessExecution', 'saveManualExecutions',
            'saveExecutionProgress', 'executionTimeout', 'errorWorkflow', 'callerPolicy', 'callerIds')
# 18.12 (Главный план 3): поля узла, которые можно менять пачкой (field «__merge__») — повторы, «продолжать при сбое» и т. п.
EDITS_DIR = pathlib.Path(__file__).parent / 'n8n_edits'   # 22.12: пачки правок, приехавшие вместе со Студией (field «__file__»)
NODE_KEYS = ('retryOnFail', 'maxTries', 'waitBetweenTries', 'onError', 'alwaysOutputData', 'executeOnce', 'notes', 'notesInFlow', 'disabled')


class EditError(Exception):
    pass


def find(ref: str) -> tuple:
    ref = str(ref or '').strip()
    wf = n8n.workflows(True)
    if ref in wf:
        return ref, wf[ref]['name']
    hits = [(k, v['name']) for k, v in wf.items() if ref.lower() in v['name'].lower()]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        raise EditError(f'нет процесса «{ref}»')
    raise EditError('несколько процессов подходят: ' + '; '.join(f'{n} ({k})' for k, n in hits[:12]) + ' — уточни id')


def _node(w: dict, name: str) -> dict:
    nodes = w.get('nodes') or []
    for n in nodes:
        if n.get('name') == name:
            return n
    hits = [n for n in nodes if str(name).lower() in str(n.get('name', '')).lower()]
    if len(hits) == 1:
        return hits[0]
    raise EditError(f'узел «{name}» не найден' if not hits else 'несколько узлов: ' + '; '.join(n['name'] for n in hits[:12]))


def show(ref: str, node: str = '', full: bool = False) -> dict:
    wid, name = find(ref)
    w = n8n.workflow(wid)
    head = {'id': wid, 'name': name, 'active': w.get('active'), 'versionId': w.get('versionId'),
            'activeVersionId': w.get('activeVersionId'), 'updatedAt': w.get('updatedAt')}
    if node:
        return {**head, 'node': _node(w, node)}
    if full:
        return {**head, 'nodes': w.get('nodes'), 'connections': w.get('connections'), 'settings': w.get('settings')}
    return {**head, 'nodes': [{'name': n.get('name'), 'type': n.get('type'), 'disabled': bool(n.get('disabled')),
                               'params': sorted((n.get('parameters') or {}).keys())} for n in w.get('nodes') or []],
            'connections': w.get('connections')}


def _body(w: dict, settings_all: bool = True) -> dict:
    st = w.get('settings') or {}
    st = {k: v for k, v in st.items() if k in SETTINGS} if settings_all else {k: st[k] for k in ('executionOrder',) if k in st}
    for n in w.get('nodes') or []:   # 22.12 (задача 74): в снимке репозитория адреса триггеров стёрты («НОВЫЙ») — ставим случайные
        for k in ('id', 'webhookId'):
            if n.get(k) == 'НОВЫЙ':
                n[k] = str(uuid.uuid4())
    return {'name': w['name'], 'nodes': w.get('nodes') or [], 'connections': w.get('connections') or {}, 'settings': st}


def _mine(wid: str) -> None:
    """23.12 (задача 80): процесс уже ведёт Студия — правка в n8n ничего бы не изменила."""
    if n8n._own().on(wid):
        raise EditError(f'этот процесс ведёт Студия, а не n8n: правь граф в коде — studio/app/flow/graphs/{wid}.json; вернуть в n8n — flows_tool(action="n8n")')


def _save(wid: str, w: dict, actor: str, reason: str) -> dict:
    _mine(wid)
    cur = n8n.workflow(wid)
    db.x('INSERT INTO studio_n8n_backups (wid, name, graph, actor, reason) VALUES (%s, %s, %s, %s, %s)',
         (wid, cur.get('name'), Jsonb({'nodes': cur.get('nodes'), 'connections': cur.get('connections'),
                                       'settings': cur.get('settings')}), actor, reason[:300]))
    w = {**w, 'name': w.get('name') or cur.get('name')}
    try:
        n8n._send('PUT', f'/workflows/{wid}', _body(w))
    except n8n.N8nError as e:
        if 'additional properties' not in str(e):
            raise
        n8n._send('PUT', f'/workflows/{wid}', _body(w, settings_all=False))
    published = None
    if cur.get('active'):
        n8n._send('POST', f'/workflows/{wid}/activate')
    after = n8n.workflow(wid)
    if after.get('active') and after.get('activeVersionId') and after.get('versionId'):
        published = after['activeVersionId'] == after['versionId']
    db.audit(actor, 'n8n_edit', {'wid': wid, 'name': after.get('name'), 'reason': reason[:300]})
    return {'ok': True, 'id': wid, 'name': after.get('name'), 'active': after.get('active'), 'versionId': after.get('versionId'),
            'live_is_saved': published,
            'note': '' if published in (True, None) else 'сохранено, но живая версия старая — проверь публикацию'}


def _walk(obj, path: list):
    for i, k in enumerate(path[:-1]):
        key = int(k) if isinstance(obj, list) else k
        if isinstance(obj, dict) and key not in obj:
            obj[key] = {}
        obj = obj[key]
    last = path[-1]
    return obj, (int(last) if isinstance(obj, list) else last)


def _insert(w: dict, src: dict, spec: str) -> str:
    """15.12 (задача 50): вставить новый узел в существующую связь «src → before» (выход output). spec — JSON
    {"node": {name, type, typeVersion, parameters[, credentials, onError, retryOnFail, …]}, "before": "имя узла", "output": 0}.
    Узел встаёт между ними: src → новый → before; остальные связи src не трогаются. Копия до правки — как у любой правки.
    22.12: before пустой — новый узел последним на свободный выход src (например запасной ход на выход ошибки, output 1)."""
    try:
        sp = json.loads(spec) if isinstance(spec, str) else spec
    except (ValueError, TypeError):
        raise EditError('__insert__: нужен JSON {"node": {...}, "before": "узел", "output": 0}')
    nd, before, out = dict(sp.get('node') or {}), str(sp.get('before') or ''), int(sp.get('output') or 0)
    if not nd.get('name') or not nd.get('type'):
        raise EditError('__insert__: у нового узла нужны name и type')
    names = {n.get('name') for n in w.get('nodes') or []}
    if nd['name'] in names:
        raise EditError(f'узел «{nd["name"]}» уже есть')
    conns = w.setdefault('connections', {})
    if not before:
        outs = conns.setdefault(src['name'], {}).setdefault('main', [])
        while len(outs) <= out:
            outs.append([])
        if outs[out]:
            raise EditError(f'выход {out} узла «{src["name"]}» занят — укажи before')
        p1 = src.get('position') or [0, 0]
        nd.setdefault('id', str(uuid.uuid4()))
        nd.setdefault('typeVersion', 1)
        nd.setdefault('parameters', {})
        nd['position'] = [int(p1[0]) + 260, int(p1[1]) + 180 * out]
        w['nodes'].append(nd)
        outs[out] = [{'node': nd['name'], 'type': 'main', 'index': 0}]
        return f'новый узел «{nd["name"]}» на выход {out} узла «{src["name"]}»'
    dst = _node(w, before)
    outs = (conns.get(src['name']) or {}).get('main') or []
    if out >= len(outs) or not any(c.get('node') == dst['name'] for c in (outs[out] or [])):
        raise EditError(f'нет связи «{src["name"]}» (выход {out}) → «{dst["name"]}»')
    p1, p2 = src.get('position') or [0, 0], dst.get('position') or [0, 0]
    nd.setdefault('id', str(uuid.uuid4()))
    nd.setdefault('typeVersion', 1)
    nd.setdefault('parameters', {})
    nd['position'] = [int((p1[0] + p2[0]) / 2), int((p1[1] + p2[1]) / 2) + 160]
    w['nodes'].append(nd)
    for c in outs[out]:
        if c.get('node') == dst['name']:
            c['node'] = nd['name']
    conns[nd['name']] = {'main': [[{'node': dst['name'], 'type': 'main', 'index': 0}]]}
    return f'новый узел «{nd["name"]}» между «{src["name"]}» и «{dst["name"]}»'


def _link(w: dict, src: dict, spec: str) -> str:
    """23.12 (задача 79): связь от выхода output узла src к узлу, который уже есть: {"to": "имя узла", "output": 1}. Остальные связи не трогаются."""
    try:
        sp = json.loads(spec) if isinstance(spec, str) else spec
        to, out = str(sp.get('to') or ''), int(sp.get('output') or 0)
    except (ValueError, TypeError, AttributeError):
        raise EditError('__link__: нужен JSON {"to": "узел", "output": 0}')
    dst = _node(w, to)
    outs = w.setdefault('connections', {}).setdefault(src['name'], {}).setdefault('main', [])
    while len(outs) <= out:
        outs.append([])
    outs[out] = outs[out] or []
    if any(c.get('node') == dst['name'] for c in outs[out]):
        raise EditError(f'связь «{src["name"]}» (выход {out}) → «{dst["name"]}» уже есть')
    outs[out].append({'node': dst['name'], 'type': 'main', 'index': 0})
    return f'связь «{src["name"]}» (выход {out}) → «{dst["name"]}»'


def _unlink(w: dict, src: dict, spec: str) -> str:
    """28.12 (задача 96): убрать связь от выхода output узла src к узлу: {"to": "имя узла", "output": 0}. Остальные связи не трогаются."""
    try:
        sp = json.loads(spec) if isinstance(spec, str) else spec
        to, out = str(sp.get('to') or ''), int(sp.get('output') or 0)
    except (ValueError, TypeError, AttributeError):
        raise EditError('__unlink__: нужен JSON {"to": "узел", "output": 0}')
    outs = (w.get('connections', {}).get(src['name']) or {}).get('main') or []
    if out >= len(outs) or not any(c.get('node') == to for c in (outs[out] or [])):
        raise EditError(f'связи «{src["name"]}» (выход {out}) → «{to}» нет')
    outs[out] = [c for c in outs[out] if c.get('node') != to]
    return f'убрана связь «{src["name"]}» (выход {out}) → «{to}»'


def _remove(w: dict, n: dict) -> str:
    """28.12 (задача 96): убрать узел, до которого больше нет ни одной связи и на который никто не ссылается по имени (сначала — __unlink__)."""
    name, con = n['name'], w.get('connections') or {}
    if any(c.get('node') == name for o in con.values() for outs in (o or {}).values() for b in outs or [] for c in b or []):
        raise EditError(f'к узлу «{name}» ещё ведут связи — сначала убери их (__unlink__)')
    if any(re.search(r'\$\(\s*["\']%s["\']\s*\)' % re.escape(name), json.dumps(x.get('parameters') or {}, ensure_ascii=False).replace('\\"', '"')) for x in w['nodes'] if x is not n):
        raise EditError(f'на узел «{name}» ссылаются другие узлы')
    con.pop(name, None)
    w['nodes'] = [x for x in w['nodes'] if x is not n]
    return f'убран узел «{name}»'


def _set_setting(wid: str, w: dict, key: str, new: str, actor: str) -> dict:
    """18.12: настройка процесса (не узла), например errorWorkflow — какой процесс сообщает о сбое. Пустое new — убрать."""
    if key not in SETTINGS:
        raise EditError('такую настройку процесса не меняем: %s (можно: %s)' % (key, ', '.join(SETTINGS)))
    try:
        val = json.loads(new)
    except (ValueError, TypeError):
        val = new
    st = dict(w.get('settings') or {})
    if val in ('', None):
        st.pop(key, None)
    else:
        st[key] = val
    w['settings'] = st
    res = _save(wid, w, actor, 'настройка процесса %s' % key)
    got = (n8n.workflow(wid).get('settings') or {}).get(key)
    if (got or None) != (st.get(key) or None):
        raise EditError('n8n не сохранил настройку %s (сейчас: %r) — копия до правки есть, откат n8n_undo' % (key, got))
    return {**res, 'settings': {key: got}}


def _apply(w: dict, node: str, field: str, new: str, old: str = '') -> str:
    """Одна правка в памяти (без записи в n8n). Вернёт, что сделано, — для копии и журнала."""
    n = _node(w, node)
    if field == '__insert__':
        return _insert(w, n, new)
    if field == '__link__':
        return _link(w, n, new)
    if field == '__unlink__':
        return _unlink(w, n, new)
    if field == '__remove__':
        return _remove(w, n)
    if field == '__merge__':
        try:
            patch = json.loads(new)
        except (ValueError, TypeError):
            raise EditError('для __merge__ нужен JSON-объект, например {"retryOnFail": true, "maxTries": 3, "waitBetweenTries": 5000}')
        if not isinstance(patch, dict) or not patch:
            raise EditError('для __merge__ нужен непустой JSON-объект')
        bad = [k for k in patch if k not in NODE_KEYS]
        if bad:
            raise EditError('эти поля узла пачкой не меняем: %s (можно: %s)' % (', '.join(bad), ', '.join(NODE_KEYS)))
        for k, v in patch.items():
            if v is None:
                n.pop(k, None)
            else:
                n[k] = v
        return 'узел «%s», поля %s' % (n['name'], ', '.join(patch))
    path = [p for p in str(field or '').split('.') if p]
    if not path or path[0] in ('id', 'name', 'type'):
        raise EditError('укажи поле узла, например parameters.jsCode (id, name, type не меняем)')
    parent, key = _walk(n, path)
    if old:
        cur = parent.get(key) if isinstance(parent, dict) else parent[key]
        if not isinstance(cur, str):
            raise EditError('замена текста возможна только в текстовом поле')
        c = cur.count(old)
        if c != 1:
            raise EditError(f'старый текст встречается {c} раз — нужен ровно 1 (возьми кусок длиннее)')
        parent[key] = cur.replace(old, new)
    else:
        try:
            parent[key] = json.loads(new)
        except (ValueError, TypeError):
            parent[key] = new
    return f'узел «{n["name"]}», поле {field}'


def edit_node(ref: str, node: str, field: str, new: str, old: str = '', actor: str = 'claude-mcp') -> dict:
    """field — путь в узле через точку: parameters.jsCode, parameters.options.timeout, disabled, parameters.values.0.value.
    field «__insert__» (15.12): вставить новый узел после node в его связь с узлом before (new — JSON, см. _insert).
    field «__link__» (23.12): связь от выхода узла node к узлу, который уже есть: new — {"to": "узел", "output": 1}.
    field «__unlink__» (28.12): убрать такую связь; «__remove__» — убрать узел, к которому связей больше нет.
    field «__merge__» (18.12): new — JSON-объект полей узла из NODE_KEYS (retryOnFail, maxTries, waitBetweenTries, onError…)
    одной правкой; null — убрать поле. field «__settings__.errorWorkflow» (18.12): настройка процесса, node — любое.
    field «__file__» (22.12): new — имя файла из studio/app/n8n_edits (см. edit_file), old «dry» — только проверить; node — любое."""
    if field == '__file__':
        return edit_file(ref, new, str(old or '').strip().lower() == 'dry', actor)
    wid, _ = find(ref)
    w = n8n.workflow(wid)
    if str(field or '').startswith('__settings__.'):
        return _set_setting(wid, w, str(field).split('.', 1)[1], new, actor)
    return _save(wid, w, actor, _apply(w, node, field, new, old))


def edit_many(ref: str, text, actor: str = 'claude-mcp', dry: bool = False) -> dict:
    """22.12 (задача 70): много правок одного процесса одной записью — одна копия (один n8n_undo) и одна публикация; не подошла хоть
    одна — не пишем ничего. text — JSON: список {node, field, new, old} или файл правок репозитория {имя: {id, edits: [...]}, …}.
    dry — только проверить, что все правки подходят к живому процессу."""
    wid, name = find(ref)
    try:
        d = json.loads(text) if isinstance(text, str) else text
    except (ValueError, TypeError):
        raise EditError('нужен JSON со списком правок')
    if isinstance(d, dict):
        d = next((x.get('edits') for x in d.values() if isinstance(x, dict) and x.get('id') == wid), None)
    if not isinstance(d, list) or not d or not all(isinstance(x, dict) and x.get('node') and x.get('field') for x in d):
        raise EditError(f'в JSON нет списка правок для «{name}» ({wid})')
    w, done = n8n.workflow(wid), []
    for i, x in enumerate(d):
        try:
            if str(x['field']).startswith('__settings__.'):
                raise EditError('настройки процесса — отдельной правкой n8n_edit_node')
            done.append(_apply(w, x['node'], x['field'], x.get('new') if isinstance(x.get('new'), str) else json.dumps(x.get('new'), ensure_ascii=False), x.get('old') or ''))
        except EditError as e:
            raise EditError(f'правка {i + 1} из {len(d)} («{x["node"]}», {x["field"]}): {e}. Ничего не записано')
    if dry:
        return {'ok': True, 'id': wid, 'name': name, 'dry': True, 'edits': len(done), 'what': done}
    return {**_save(wid, w, actor, f'{len(done)} правок сразу: ' + '; '.join(dict.fromkeys(done))), 'edits': len(done)}


def edit_file(ref: str, name: str, dry: bool = False, actor: str = 'claude-mcp') -> dict:
    """22.12 (задача 70): пачка правок файлом, который выложен вместе со Студией (studio/app/n8n_edits/<имя>.json — копия файла из n8n/).
    Записывается ровно то, что проверено тестами, без пересылки кода через чат. Дальше — как edit_many: всё или ничего, одна копия."""
    have = sorted(p.name for p in EDITS_DIR.glob('*.json'))
    if name not in have:
        raise EditError(f'нет файла правок «{name}», есть: ' + (', '.join(have) or 'ни одного'))
    return {**edit_many(ref, (EDITS_DIR / name).read_text('utf-8'), actor, dry), 'file': name}


def replace_graph(ref: str, graph: str, actor: str = 'claude-mcp') -> dict:
    wid, _ = find(ref)
    g = json.loads(graph) if isinstance(graph, str) else graph
    if not isinstance(g, dict) or not isinstance(g.get('nodes'), list):
        raise EditError('нужен JSON с nodes (и connections)')
    w = n8n.workflow(wid)
    w['nodes'], w['connections'] = g['nodes'], g.get('connections') or {}
    if g.get('settings'):
        w['settings'] = g['settings']
    return _save(wid, w, actor, 'граф целиком')


def create(name: str, graph: str, actor: str = 'claude-mcp') -> dict:
    g = json.loads(graph) if isinstance(graph, str) else graph
    res = n8n._send('POST', '/workflows', _body({'name': name, 'nodes': g.get('nodes') or [], 'connections': g.get('connections') or {},
                                               'settings': g.get('settings') or {'executionOrder': 'v1'}}))
    db.audit(actor, 'n8n_create', {'wid': res.get('id'), 'name': name})
    return {'ok': True, 'id': res.get('id'), 'name': name, 'active': False}


def set_active(ref: str, active: bool, actor: str = 'claude-mcp') -> dict:
    wid, name = find(ref)
    if active:
        _mine(wid)
    n8n._send('POST', f'/workflows/{wid}/{"activate" if active else "deactivate"}')
    db.audit(actor, 'n8n_active', {'wid': wid, 'name': name, 'active': bool(active)})
    return {'ok': True, 'id': wid, 'name': name, 'active': n8n.workflow(wid).get('active')}


TEMP_MARK = 'ВРЕМЕННО'


def delete_temp(ref: str, actor: str = 'claude-mcp') -> dict:
    """(18.12, решение Алекса: «всегда удаляй временные процессы, чтобы не копился мусор») Удалить ВРЕМЕННЫЙ процесс:
    в названии «ВРЕМЕННО» и он выключен. Рабочие процессы так не удалить. Перед удалением — полная копия графа
    в studio_n8n_backups (reason «удалён»): вернуть можно через n8n_create_workflow из этой копии."""
    wid, name = find(ref)
    if TEMP_MARK not in str(name).upper():
        raise EditError(f'«{name}» не временный (в названии нет «{TEMP_MARK}») — так удаляются только временные процессы')
    cur = n8n.workflow(wid)
    if cur.get('active'):
        raise EditError(f'«{name}» включён — временный процесс удаляется только выключенным')
    db.x('INSERT INTO studio_n8n_backups (wid, name, graph, actor, reason) VALUES (%s, %s, %s, %s, %s)',
         (wid, name, Jsonb({'nodes': cur.get('nodes'), 'connections': cur.get('connections'), 'settings': cur.get('settings')}),
          actor, 'удалён (временный процесс)'))
    # (22.12, задача 69) вместе с процессом n8n удаляет его запуски — расходы Claude из них записываем до удаления, иначе их нет в учёте
    try:
        from . import costs
        spent = costs.scan_workflow(wid, name) if n8n.enabled() else 0
    except Exception as e:  # noqa — учёт не должен мешать уборке
        log.warning('расходы временного процесса %s не записаны: %s', wid, e)
        spent = 0
    n8n._send('DELETE', f'/workflows/{wid}')
    db.audit(actor, 'n8n_delete_temp', {'wid': wid, 'name': name, 'cost_runs': spent})
    return {'ok': True, 'deleted': wid, 'name': name, 'backup': 'копия графа — studio_n8n_backups (n8n_backups по id)'}


def backups(ref: str, limit: int = 10) -> list:
    try:
        wid, _ = find(ref)
    except EditError:   # процесса уже нет (удалён) — ищем копии по id
        wid = str(ref or '').strip()
    rows = db.q('SELECT id, name, actor, reason, at FROM studio_n8n_backups WHERE wid=%s ORDER BY at DESC LIMIT %s', (wid, limit))
    return [{**r, 'at': r['at'].isoformat()} for r in rows]


def undo(ref: str, backup_id: int | None = None, actor: str = 'claude-mcp') -> dict:
    wid, _ = find(ref)
    r = db.q1('SELECT id, graph FROM studio_n8n_backups WHERE wid=%s' + (' AND id=%s' if backup_id else '') +
              ' ORDER BY at DESC LIMIT 1', (wid, backup_id) if backup_id else (wid,))
    if not r:
        raise EditError('копий этого процесса нет')
    w = n8n.workflow(wid)
    g = r['graph']
    w['nodes'], w['connections'] = g.get('nodes') or [], g.get('connections') or {}
    if g.get('settings'):
        w['settings'] = g['settings']
    return {**_save(wid, w, actor, f'откат к копии {r["id"]}'), 'restored_backup': r['id']}
