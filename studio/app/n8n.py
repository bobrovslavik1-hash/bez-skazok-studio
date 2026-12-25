"""Чтение n8n через его API: процессы и запуски (журнал). Ключ API создаётся в n8n: Settings → n8n API.

23.12 (задача 80): процессы по одному переезжают в движок Студии (app/flow). Запуски — и n8n, и движка — отдаём отсюда одним списком и в одном
виде: журнал, расходы, алерты и «Ход выпуска» не разбирают, кто вёл процесс. Свой запуск видно по номеру (от 5 триллионов)."""
import logging
import threading
import time

import httpx

from . import config

log = logging.getLogger('studio.n8n')
_cache: dict = {}
_lock = threading.Lock()


class N8nError(Exception):
    pass


def enabled() -> bool:
    return bool(config.N8N_API_KEY)


def _get(path: str, params: dict | None = None, timeout: float = 20):
    if not enabled():
        raise N8nError('Нет ключа n8n API — журнал недоступен')
    try:
        r = httpx.get(config.N8N_API_URL + path, params=params, timeout=timeout,
                      headers={'X-N8N-API-KEY': config.N8N_API_KEY, 'accept': 'application/json'})
    except httpx.HTTPError as e:
        raise N8nError('n8n не отвечает: ' + str(e)[:200])
    if r.status_code == 401:
        raise N8nError('n8n не принял ключ API (401)')
    if r.status_code >= 400:
        raise N8nError(f'n8n ответил {r.status_code}: {r.text[:200]}')
    return r.json()


def _send(method: str, path: str, body: dict | None = None, timeout: float = 40):
    """Запись в n8n (PUT/POST) — только для правок процессов через MCP Студии (n8nedit.py)."""
    if not enabled():
        raise N8nError('Нет ключа n8n API')
    try:
        r = httpx.request(method, config.N8N_API_URL + path, json=body if body is not None else {}, timeout=timeout,
                          headers={'X-N8N-API-KEY': config.N8N_API_KEY, 'accept': 'application/json'})
    except httpx.HTTPError as e:
        raise N8nError('n8n не отвечает: ' + str(e)[:200])
    if r.status_code >= 400:
        raise N8nError(f'n8n ответил {r.status_code}: {r.text[:400]}')
    with _lock:
        _cache.pop('wf', None)
    return r.json() if r.content else {}


def ping() -> bool:
    try:
        _get('/workflows', {'limit': 1}, timeout=5)
        return True
    except N8nError:
        return False


def workflows(force: bool = False) -> dict:
    """id → {name, active, nodes}; кэш на 5 минут."""
    with _lock:
        c = _cache.get('wf')
        if c and not force and time.time() - c[0] < 300:
            return c[1]
    out, cursor = {}, None
    for _ in range(10):
        params = {'limit': 100}
        if cursor:
            params['cursor'] = cursor
        page = _get('/workflows', params)
        for w in page.get('data', []):
            out[str(w['id'])] = {'name': w.get('name', ''), 'active': w.get('active'), 'nodes': w.get('nodes') or []}
        cursor = page.get('nextCursor')
        if not cursor:
            break
    with _lock:
        _cache['wf'] = (time.time(), out)
    return out


def heads() -> list:
    """Процессы n8n без узлов: id, имя, включён ли и версия опубликованного графа (для «Версий»). Без кэша."""
    out, cursor = [], None
    for _ in range(10):
        params = {'limit': 100, 'excludePinnedData': 'true'}
        if cursor:
            params['cursor'] = cursor
        page = _get('/workflows', params)
        for w in page.get('data', []):
            out.append({'id': str(w['id']), 'name': w.get('name', ''), 'active': bool(w.get('active')),
                        'v': str(w.get('activeVersionId') or w.get('versionId') or w.get('updatedAt') or '')})
        cursor = page.get('nextCursor')
        if not cursor:
            break
    return out


def workflow(wid) -> dict:
    """Один процесс целиком (узлы, связи, настройки; у опубликованного — activeVersion). Ключей в ответе нет."""
    return _get(f'/workflows/{wid}', timeout=30)


def credentials() -> list:
    """Входы (credentials) n8n: только id, имя и тип — секреты API не отдаёт. Кэш на 2 минуты."""
    with _lock:
        c = _cache.get('cred')
        if c and time.time() - c[0] < 120:
            return c[1]
    out, cursor = [], None
    for _ in range(10):
        params = {'limit': 100}
        if cursor:
            params['cursor'] = cursor
        page = _get('/credentials', params)
        out += [{'id': str(x.get('id')), 'name': x.get('name', ''), 'type': x.get('type', ''),
                 'created_at': x.get('createdAt'), 'updated_at': x.get('updatedAt')} for x in page.get('data', [])]
        cursor = page.get('nextCursor')
        if not cursor:
            break
    with _lock:
        _cache['cred'] = (time.time(), out)
    return out


def _own():
    from .flow import runs   # движок сам читает этот файл — поэтому здесь, а не наверху
    return runs


def is_own(eid) -> bool:
    """Запуск движка Студии (номера от 5 триллионов), а не n8n."""
    return _own().is_mine(eid)


def own_any() -> bool:
    """Ведёт ли Студия хоть один процесс сама."""
    return _own().any_on()


def workflow_name(wid) -> str:
    try:
        name = workflows().get(str(wid), {}).get('name')
    except N8nError:
        name = None
    if not name:
        f = _own().flows().get(str(wid))
        name = f.name if f else None
    return name or str(wid)


def _start(e: dict) -> str:
    return str(e.get('startedAt') or e.get('createdAt') or '')


def executions(limit: int = 50, status: str | None = None, workflow_id: str | None = None, cursor: str | None = None, own: bool | None = None) -> dict:
    """Запуски, новые сверху: n8n и движок Студии вместе. own: False — только n8n, True — только движок.
    Курсор — «место в n8n~время»: свои запуски берём за то же время, что и страница n8n."""
    cur, _, upper = (cursor or '').partition('~')
    limit = max(1, min(int(limit), 250))
    page = {'data': [], 'nextCursor': None}
    if own is not True and not (cursor and not cur):
        params = {'limit': limit, 'includeData': 'false'}
        if status:
            params['status'] = status
        if workflow_id:
            params['workflowId'] = workflow_id
        if cur:
            params['cursor'] = cur
        try:
            page = _get('/executions', params)
        except N8nError:
            if own is False or not _own().any_on():   # n8n молчит, но часть процессов ведёт Студия — её запуски показать можно
                raise
    if own is False:
        return page
    data = list(page.get('data') or [])
    low = min((_start(e) for e in data if _start(e)), default='') if page.get('nextCursor') else ''
    try:
        mine = _own().executions(250 if low else limit, status, workflow_id, before=upper or None, after=low or None)
    except Exception as e:  # noqa — движок не запустился (нет его таблиц): журнал n8n работает как раньше
        if own is True:
            raise
        log.warning('запуски движка не прочитались: %s', e)
        mine = []
    if page.get('nextCursor'):
        nxt = f"{page['nextCursor']}~{low}"
    else:
        nxt = f"~{mine[-1]['startedAt']}" if len(mine) >= limit else None
    return {'data': sorted(data + mine, key=_start, reverse=True), 'nextCursor': nxt}


def delete_execution(eid) -> None:
    """Убрать запуск из истории n8n (только для n8nprune: пустые проверки)."""
    try:
        r = httpx.delete(f'{config.N8N_API_URL}/executions/{int(eid)}', timeout=30, headers={'X-N8N-API-KEY': config.N8N_API_KEY, 'accept': 'application/json'})
    except httpx.HTTPError as e:
        raise N8nError('n8n не отвечает: ' + str(e)[:200])
    if r.status_code >= 400:
        raise N8nError(f'n8n ответил {r.status_code}: {r.text[:200]}')


def execution(eid, with_data: bool = True) -> dict:
    if _own().is_mine(eid):
        return _own().execution(eid, with_data)
    return _get(f'/executions/{eid}', {'includeData': 'true' if with_data else 'false'}, timeout=60)
