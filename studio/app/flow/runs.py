"""Диспетчер движка: расписание, вопросы Студии, бот, под-процессы, сбои, продолжение после перезапуска и перевод процессов с n8n и обратно.

Кто ведёт процесс — n8n или Студия — хранится в studio_flow_state и меняется кнопкой (switch). Перевод всегда по одному и обратимый:
сначала выключаем процесс в n8n, потом включаем здесь; возврат — наоборот. Двое сразу один процесс не ведут: раз в 5 минут сверяем."""
import collections
import datetime as dt
import glob
import hashlib
import hmac
import json
import logging
import os
import shutil
import threading
import time
import zoneinfo

import httpx

from .. import config, db, n8n
from . import clock, logins, nodes, plan, store
from .box import BoxError, node_ok
from .engine import MAX_RESUMES, OWNER, Flow, NodeFail, Run, Stopped, whole

log = logging.getLogger('studio.flow')
HERE = os.path.dirname(os.path.abspath(__file__))
MAX_LIVE = 24                 # сколько запусков идёт сразу (вместе с дочерними)
PER_FLOW = 3                  # одного процесса — не больше трёх: зависшая проверка не копит сотню запусков
CATCH_UP_MIN = 10             # Студия перезапускалась — пропущенные минуты расписания догоняем, но не старше
STALE_S = 45                  # запуск без отметки дольше — его Студии больше нет, продолжаем
_flows: dict = {}
_live: dict = {}              # id(объекта) → Run
_guard = threading.RLock()
_on: dict = {'at': 0.0, 'ids': set()}
_closing = threading.Event()
_seen: collections.deque = collections.deque(maxlen=300)   # номера последних сообщений Telegram
_started = False
_origin: dict = {}


# ---------- графы ----------
OLD_HOME = 'https://studio.194.146.12.84.sslip.io'   # так Студия записана в узлах (ссылки в сообщениях бота); переехали — подставляем нынешний адрес


def flows() -> dict:
    with _guard:
        if not _flows:
            for p in sorted(glob.glob(os.path.join(HERE, 'graphs', '*.json'))):
                with open(p, encoding='utf-8') as f:
                    text = f.read()
                if config.PUBLIC_URL and config.PUBLIC_URL != OLD_HOME:
                    text = text.replace(OLD_HOME, config.PUBLIC_URL)
                fl = Flow(json.loads(text))
                _flows[fl.id] = fl
        return _flows


def on(flow_id: str) -> bool:
    """Ведёт ли процесс Студия (с кэшем на 5 секунд — спрашиваем каждую минуту по десять раз)."""
    now = time.monotonic()
    with _guard:
        if now - _on['at'] > 5:
            try:
                _on.update(at=now, ids={r['flow_id'] for r in db.q('SELECT flow_id FROM studio_flow_state WHERE on_studio')})
            except Exception as e:  # noqa — база моргнула: живём с прежним списком
                log.warning('движок: кто ведёт — не прочиталось: %s', e)
                _on['at'] = now
        return flow_id in _on['ids']


def any_on() -> bool:
    on('')
    return bool(_on['ids'])


def _forget() -> None:
    with _guard:
        _on['at'] = 0.0


def family(flow_id: str) -> list:
    """Процесс и все, кого он зовёт (под-процессы и обработчик сбоя)."""
    out, queue = [], [flow_id]
    while queue:
        f = flows().get(queue.pop(0))
        if f is None or f.id in out:
            continue
        out.append(f.id)
        for n in f.nodes.values():
            if n['type'].endswith('.executeWorkflow'):
                w = n['parameters'].get('workflowId')
                queue.append(str(w.get('value') if isinstance(w, dict) else w))
        if f.settings.get('errorWorkflow'):
            queue.append(str(f.settings['errorWorkflow']))
    return out


# ---------- запуск ----------
def launch(flow: Flow, mode: str, trigger: str, items: list, parent=None, key=None, inline: bool = False):
    """Новый запуск: в своём потоке (вернёт Run) или здесь же (inline — вернёт выход последнего узла, ошибка — NodeFail)."""
    r = Run(flow, mode, parent.id if parent is not None else None, key, quiet=plan.META.get(flow.id, {}).get('quiet') or ())
    if parent is not None and inline:
        r.stop = parent.stop
    r.begin(trigger, items)
    return _start(r, inline)


def _start(r: Run, inline: bool):
    with _guard:
        _live[id(r)] = r
    if inline:
        return _drive(r)
    r.thread = threading.Thread(target=_quietly, args=(r,), name=f'flow-{r.flow.name[:20]}', daemon=True)
    r.thread.start()
    return r


def _quietly(r: Run) -> None:
    try:
        r.result = _drive(r)
    except (NodeFail, Stopped) as e:
        r.failed = e
    except Exception as e:  # noqa — поток не должен умирать молча
        r.failed = e
        log.exception('движок: %s', r.flow.name)


def _drive(r: Run) -> list:
    """Довести запуск до конца и записать, чем кончилось."""
    try:
        res = r.go()
        if r.saved:
            r.save(None)
            store.finish(r.id, 'success', last=r.last)
        return res
    except Stopped:
        if not _closing.is_set() and r.saved:
            store.finish(r.id, 'canceled', {'message': 'остановлен человеком'}, r.last)
        raise
    except Exception as e:  # noqa
        if _closing.is_set():
            raise Stopped()                       # Студия выключается: база и сеть уже закрываются — продолжим после запуска
        f = e if isinstance(e, NodeFail) else NodeFail(f'{e.__class__.__name__}: {e}'[:500], name=e.__class__.__name__)
        if f.node is None:
            f.node = r.node_now
        if not isinstance(e, (NodeFail, BoxError)):
            log.exception('движок: %s, узел %s', r.flow.name, f.node)
        try:
            r.save(f.node)
            store.finish(r.id, 'error', f.data(), r.last)
        except Exception:  # noqa
            log.exception('движок: сбой не записался')
        _on_error(r, f)
        raise f from e
    finally:
        r.close()
        with _guard:
            _live.pop(id(r), None)
        if r._id is not None:
            shutil.rmtree(os.path.join(nodes.TMP, str(r._id)), ignore_errors=True)


def _on_error(r: Run, f: NodeFail) -> None:
    """Обработчик сбоев процесса (настройка errorWorkflow) — тот же, что в n8n: алерт или «продолжить монтаж»."""
    ew = flows().get(str(r.flow.settings.get('errorWorkflow') or ''))
    trig = ew.find('errorTrigger') if ew else []
    if r.mode == 'error' or not trig:
        return
    err = dict(f.data(), stack=f'{f.name}: {f.message}')
    err['node'] = {'name': f.node}
    launch(ew, 'error', trig[0], [{'json': {'execution': {'id': str(r.id), 'url': run_url(r.id), 'error': err, 'lastNodeExecuted': r.last, 'mode': r.mode},
                                            'workflow': {'id': r.flow.id, 'name': r.flow.name}}}])


def run_url(rid) -> str:
    return f'{config.PUBLIC_URL}/#/logs?run={rid}' if config.PUBLIC_URL else ''


def child(parent: Run, flow_id: str, items: list, key: str, hold: bool) -> list:
    """Под-процесс. hold — ждать и вернуть выход его последнего узла. После перезапуска второй раз не запускаем: берём начатый."""
    f = flows().get(flow_id)
    trig = f.find('executeWorkflowTrigger') if f else []
    if not trig:
        raise NodeFail(f'Нет под-процесса {flow_id}')
    if not parent.saved:
        parent.save(parent.node_now)
    old = db.q1('SELECT * FROM studio_flow_runs WHERE parent_id = %s AND parent_key = %s ORDER BY id DESC LIMIT 1', (parent.id, key))
    if old and old['status'] in ('success', 'running'):
        if not hold:
            return [[]]
        if old['status'] == 'running':
            store.own(old['id'], OWNER)
            r = Run.restore(old, f)
            r.stop = parent.stop
            return _start(r, True)
        return _last_out(old)
    res = launch(f, 'integrated', trig[0], items, parent, key, inline=hold)
    return res if hold else [[]]


def _last_out(row: dict) -> list:
    return whole([n['out'] or [[]] for n in store.nodes_of(row['id']) if n['node'] == row['last_node'] and not (n['status'] == 'error' and not n['out'])])


# ---------- расписание ----------
def _fire(f: Flow, trigger: str, now: dt.datetime) -> None:
    with _guard:
        same = sum(r.flow.id == f.id and r.parent is None for r in _live.values())
        full = len(_live) >= MAX_LIVE
    if same >= PER_FLOW or full:
        log.warning('движок: %s — %s, эту минуту пропускаю', f.name, 'идёт много запусков' if full else f'уже идут {same}')
        return
    try:
        store.tick(f.id)
    except Exception as e:  # noqa
        log.warning('движок: отметка проверки: %s', e)
    launch(f, 'trigger', trigger, [{'json': clock.item(now, f.tz)}])


def tick(now: dt.datetime, minutes: int = 1) -> list:
    """Запустить всё, что приходится на эту минуту (или на пропущенные перед ней — каждое расписание один раз)."""
    fired = []
    for f in flows().values():
        if not on(f.id):
            continue
        for t in f.find('scheduleTrigger'):
            if f.nodes[t].get('disabled'):
                continue
            z = zoneinfo.ZoneInfo(f.tz)
            slots = [(now - dt.timedelta(minutes=k)).astimezone(z) for k in range(minutes)]
            if any(clock.due(e, s) for e in clock.crons(f.nodes[t]) for s in slots):
                _fire(f, t, now)
                fired.append((f.id, t))
    return fired


def _clock() -> None:
    last = None
    try:
        s = db.get_setting('flow:clock', None)
        last = dt.datetime.fromisoformat(s) if s else None
    except Exception:  # noqa
        pass
    try:
        guard_twice()                    # Студия лежала, и процессы включили в n8n руками — уступаем до первого запуска по часам
    except Exception as e:  # noqa
        log.warning('движок: сверка с n8n при запуске: %s', e)
    while not _closing.is_set():
        now = dt.datetime.now(dt.timezone.utc).replace(second=0, microsecond=0)
        if last is None or now > last:
            n = 1 if last is None else max(1, min(CATCH_UP_MIN, int((now - last).total_seconds() // 60)))
            try:
                tick(now, n)
                db.set_setting('flow:clock', now.isoformat())
            except Exception:  # noqa
                log.exception('движок: расписание')
            last = now
        _closing.wait(1)


# ---------- вопросы Студии (бывшие вебхуки n8n) ----------
def _hook_flow(path: str):
    name = path.rsplit('/webhook/', 1)[-1].strip('/')
    for f in flows().values():
        for t in f.find('webhook'):
            if f.nodes[t]['parameters'].get('path') == name:
                return f, t
    return None, None


def post(path: str, body: dict | None = None, timeout: float = 60) -> httpx.Response:
    """Спросить процесс: ведёт Студия — здесь же, без сети; ведёт n8n — прежний вебхук. Ответ — как от httpx, чтобы вызывающий код не менялся."""
    f, t = _hook_flow(path)
    url = config.N8N_API_URL.rsplit('/api/', 1)[0] + '/webhook/' + path.rsplit('/webhook/', 1)[-1].strip('/')
    if f is None or not on(f.id):
        return httpx.post(url, headers={'X-Worker-Key': config.WORKER_KEY}, json=body or {}, timeout=timeout)
    req = httpx.Request('POST', url)
    item = {'json': {'headers': {}, 'params': {}, 'query': {}, 'body': json.loads(json.dumps(body or {}, ensure_ascii=False)), 'webhookUrl': '', 'executionMode': 'production'}}
    r = launch(f, 'webhook', t, [item])
    if (f.nodes[t]['parameters'].get('responseMode') or 'onReceived') == 'onReceived':
        return httpx.Response(200, json={'message': 'Workflow was started'}, request=req)
    r.thread.join(timeout)
    if r.thread.is_alive():
        raise httpx.ReadTimeout(f'процесс «{f.name}» не ответил за {timeout:.0f} с', request=req)
    err = getattr(r, 'failed', None)
    if err is not None:
        return httpx.Response(500, json={'message': 'Error in workflow', 'detail': str(err)[:300]}, request=req)
    first = ((r.result or [[]])[0] or [None])[0]
    if first is None:
        return httpx.Response(500, json={'code': 0, 'message': 'No item to return was found'}, request=req)
    return httpx.Response(200, json=first.get('json'), request=req)


# ---------- бот ----------
def tg_secret(flow_id: str) -> str:
    return hmac.new(b'flow-telegram:' + config.SECRET.encode(), flow_id.encode(), hashlib.sha256).hexdigest()[:48]


def _tg_login(f: Flow, t: str) -> str:
    c = (f.nodes[t].get('credentials') or {}).get('telegramApi') or {}
    return logins.get(str(c.get('id')), 'telegramApi', c.get('name') or '')['accessToken']


def tg_connect(f: Flow) -> None:
    """Сообщения боту — в Студию: адрес приёма и секрет, которым Telegram подписывает каждое сообщение."""
    for t in f.find('telegramTrigger'):
        if not config.PUBLIC_URL.startswith('https://'):
            raise ValueError('у Студии нет адреса https — Telegram не сможет присылать сообщения')
        nodes.tg_call(_tg_login(f, t), 'setWebhook', {'url': f'{config.PUBLIC_URL}/tg/{f.id}', 'secret_token': tg_secret(f.id),
                                                      'allowed_updates': f.nodes[t]['parameters'].get('updates') or ['message']})


def tg_check() -> list:
    """Бота ведёт Студия, а Telegram шлёт его сообщения не сюда (новый адрес сервера, чужой setWebhook) — подключаем заново."""
    out = []
    for f in flows().values():
        if not f.find('telegramTrigger') or not on(f.id):
            continue
        try:
            got = [((nodes.tg_call(_tg_login(f, t), 'getWebhookInfo', {}, timeout=20).get('result') or {}).get('url') or '') for t in f.find('telegramTrigger')]
            if any(u != f'{config.PUBLIC_URL}/tg/{f.id}' for u in got):
                tg_connect(f)
                out.append(f.name)
                log.warning('движок: «%s» — Telegram слал сообщения не в Студию, подключил заново', f.name)
        except (NodeFail, ValueError) as e:
            log.warning('движок: проверка бота «%s»: %s', f.name, getattr(e, 'description', '') or e)
    return out


def tg_update(flow_id: str, secret: str, update: dict) -> bool:
    """Сообщение от Telegram. Чужое (без секрета) и выключенный процесс — мимо."""
    f = flows().get(flow_id)
    trig = f.find('telegramTrigger') if f else []
    if not trig or not hmac.compare_digest(str(secret or '').encode(), tg_secret(flow_id).encode()):
        return False
    uid = update.get('update_id')
    with _guard:                       # Telegram не дождался ответа и прислал то же ещё раз — второй раз не выполняем
        if uid is not None and uid in _seen:
            return True
        _seen.append(uid)
    if on(flow_id):
        launch(f, 'webhook', trig[0], [{'json': update}])
    return True


# ---------- перевод процессов ----------
def _norm(g: dict) -> dict:
    """Граф без того, что на работу не влияет: заметки, места узлов на экране, подписи, номера адресов приёма."""
    keep = ('type', 'typeVersion', 'parameters', 'onError', 'retryOnFail', 'maxTries', 'waitBetweenTries', 'alwaysOutputData', 'executeOnce', 'disabled', 'continueOnFail')
    ns = {}
    for n in g.get('nodes') or []:
        if n['type'].endswith('.stickyNote'):
            continue
        d = {k: n[k] for k in keep if n.get(k) not in (None, False, {}, '')}
        d['credentials'] = {k: str(v.get('id')) for k, v in (n.get('credentials') or {}).items()}
        ns[n['name']] = d
    links = {s: [[c['node'] for c in (o or [])] for o in (t.get('main') or [])] for s, t in (g.get('connections') or {}).items() if s in ns}
    return {'nodes': json.loads(json.dumps(ns, sort_keys=True)), 'links': {s: x for s, x in links.items() if any(x)}, 'error': (g.get('settings') or {}).get('errorWorkflow') or ''}


def print_of(g: dict) -> str:
    """Отпечаток графа: одинаков, пока не поменялось то, что влияет на работу. Адрес Студии — не отличие: после переезда он другой у всех."""
    text = json.dumps(_norm(g), ensure_ascii=False, sort_keys=True)
    return hashlib.sha256((text.replace(config.PUBLIC_URL, OLD_HOME) if config.PUBLIC_URL else text).encode()).hexdigest()[:16]


def origin() -> dict:
    """id → отпечаток процесса n8n, с которого снят граф в коде (origin.json, пишет n8n/tools/to_flow.py). Дальше граф правим только в коде."""
    global _origin
    if not _origin:
        with open(os.path.join(HERE, 'origin.json'), encoding='utf-8') as f:
            _origin = json.load(f)
    return _origin


def ahead(flow_id: str) -> list:
    """Какие графы семьи в коде уже новее, чем в n8n: вернуть в n8n можно, но там — прежняя версия."""
    return [flows()[i].name for i in family(flow_id) if origin().get(i) not in (None, print_of(flows()[i].raw))]


def drift(flow_id: str) -> list:
    """Чем живой процесс в n8n отличается от того, с которого снят код: в n8n правили после снимка — переводить нельзя, потеряется правка.
    Код ушёл вперёд, а в n8n всё тот же процесс — можно."""
    f = flows().get(flow_id)
    if f is None or not n8n.enabled():
        return []
    w = n8n.workflow(flow_id)
    if print_of(w) == origin().get(flow_id):
        return []
    a, b = _norm(f.raw), _norm(w)
    out = [f'узел «{x}» есть только в n8n' for x in b['nodes'] if x not in a['nodes']] + [f'узел «{x}» есть только в коде' for x in a['nodes'] if x not in b['nodes']]
    out += [f'узел «{x}» отличается' for x in a['nodes'] if x in b['nodes'] and a['nodes'][x] != b['nodes'][x]]
    if a['links'] != b['links']:
        out.append('связи узлов отличаются')
    if a['error'] != b['error']:
        out.append('обработчик сбоя отличается')
    return out                       # пусто — в n8n уже стоит та же версия, что в коде


def ready(flow_id: str, live: bool = True, have: dict | None = None, node: str | None = None) -> list:
    """Что мешает перевести процесс на Студию. Пусто — можно."""
    bad = []
    if not (node_ok() if node is None else node):
        bad.append('на сервере нет Node — обнови Студию')
    need, have = logins.needed({i: flows()[i] for i in family(flow_id)}), logins.have() if have is None else have
    miss = sorted({x['name'] for cid, x in need.items() if cid not in have})
    if miss:
        bad.append('нет входов: ' + ', '.join(miss))
    dead = sorted({x['name'] for cid, x in need.items() if (have.get(cid) or {}).get('state') in ('expired', 'error')})
    if dead:
        bad.append('войти заново: ' + ', '.join(dead))
    if live:
        for i in family(flow_id):
            try:
                d = drift(i)
            except n8n.N8nError as e:
                bad.append(f'n8n не отдал процесс «{flows()[i].name}»: {e}')
                continue
            if d:
                bad.append(f'«{flows()[i].name}» в n8n меняли после снимка ({"; ".join(d[:3])}) — скажи Claude обновить')
    return bad


BUSY = ('recording', 'rendering', 'publishing')


def busy() -> str:
    """Идёт монтаж или публикация — процессы, которые их ведут, посреди дела не переводим."""
    r = db.q1("SELECT id, status FROM k_episodes WHERE status = ANY(%s) AND updated_at > now() - interval '2 hours' ORDER BY updated_at DESC LIMIT 1", (list(BUSY),)) if db.table_exists('k_episodes') else None
    return f'{r["id"]} ({"публикуется" if r["status"] == "publishing" else "монтируется"})' if r else ''


def switch(flow_id: str, to_studio: bool, actor: str = '?') -> dict:
    """Перевести процесс на Студию или вернуть в n8n. Вторая половина не вышла — возвращаем как было."""
    f, m = flows().get(flow_id), plan.META.get(flow_id)
    if f is None or m is None:
        raise ValueError('Такого процесса нет или он идёт вместе с другим')
    if on(flow_id) == to_studio and store.state(flow_id)['on_studio'] == to_studio:
        return card(flow_id)
    if m['part'] in ('publish', 'montage', 'bot'):
        b = busy()
        if b:
            raise ValueError(f'Сейчас идёт выпуск {b} — переведу, когда закончится')
    if to_studio:
        bad = ready(flow_id)
        if bad:
            raise ValueError('Пока нельзя: ' + '; '.join(bad))
        if n8n.enabled():
            w = n8n.workflow(flow_id)
            if isinstance(w.get('staticData'), dict) and w['staticData'] and not store.stat_get(flow_id):
                store.stat_set(flow_id, {k: v for k, v in w['staticData'].items() if k == 'global' or k.startswith('node:')})
            n8n._send('POST', f'/workflows/{flow_id}/deactivate')
            if n8n.workflow(flow_id).get('active'):
                raise ValueError('n8n не выключил процесс — ничего не поменял')
        try:
            store.set_state(flow_id, True, actor)
            _forget()
            tg_connect(f)
        except Exception as e:
            store.set_state(flow_id, False, actor, f'не перевёлся: {e}'[:300])
            _forget()
            if n8n.enabled():
                n8n._send('POST', f'/workflows/{flow_id}/activate')
            raise ValueError(f'Не получилось: {e}. Вернул в n8n, всё как было')
    else:
        if not n8n.enabled():
            raise ValueError('n8n не отвечает — вернуть некуда')
        store.set_state(flow_id, False, actor)
        _forget()
        try:
            n8n._send('POST', f'/workflows/{flow_id}/activate')
        except n8n.N8nError as e:
            store.set_state(flow_id, True, actor, f'n8n не включил: {e}'[:300])
            _forget()
            tg_connect(f)
            raise ValueError(f'n8n не включил процесс ({e}) — оставил у Студии')
    db.audit(actor, 'flow_switch', {'flow': f.name, 'to': 'studio' if to_studio else 'n8n'})
    log.info('движок: «%s» ведёт %s', f.name, 'Студия' if to_studio else 'n8n')
    return card(flow_id)


def switch_many(ids: list, to_studio: bool, actor: str = '?') -> dict:
    """Несколько процессов подряд («Перевести все», «Вернуть всё в n8n»). Один не вышел — остальные всё равно идут, список неудач в ответе."""
    done, bad = [], []
    for i in ids:
        title = (plan.META.get(i) or {}).get('title') or str(i)
        try:
            switch(i, to_studio, actor)
            done.append(title)
        except (ValueError, n8n.N8nError) as e:
            bad.append({'title': title, 'why': str(e)[:300]})
    return {'done': done, 'bad': bad}


def guard_twice() -> list:
    """Процесс включили в n8n руками, пока его ведёт Студия, — уступаем n8n и говорим об этом: вдвоём нельзя (двойные публикации)."""
    if not n8n.enabled() or not any_on():
        return []
    try:
        wf = n8n.workflows(True)
    except n8n.N8nError:
        return []
    out = []
    for fid, s in store.states().items():
        if s['on_studio'] and (wf.get(fid) or {}).get('active'):
            store.set_state(fid, False, 'сторож', 'включён в n8n — уступил')
            out.append(flows()[fid].name if fid in flows() else fid)
    if out:
        _forget()
        db.notify('⚠️ В n8n включили процесс, который вела Студия: ' + ', '.join(out) + '. Чтобы не сделать одно дело дважды, Студия уступила — его снова ведёт n8n.', 'flow')
    return out


# ---------- продолжение и уход ----------
def adopt() -> int:
    """После перезапуска: незаконченные запуски — дальше с того же узла. Дочерние с ожиданием поднимет родитель."""
    n = 0
    rows = db.q("SELECT * FROM studio_flow_runs WHERE status = 'running' AND owner <> %s AND beat_at < now() - make_interval(secs => %s) ORDER BY id", (OWNER, STALE_S))
    for row in rows:
        f = flows().get(row['flow_id'])
        if row['parent_id'] and _held(row):
            p = store.run_row(row['parent_id'])
            if not p or p['status'] != 'running':      # родителя уже нет — результат ждать некому
                store.finish(row['id'], 'canceled', {'message': 'процесс, который это запускал, уже закончился'}, row['last_node'])
            continue                                   # иначе дочерний продолжит сам родитель, когда дойдёт до своего узла
        if f is None or row['resumes'] >= MAX_RESUMES or (dt.datetime.now(dt.timezone.utc) - row['started_at']).total_seconds() > 12 * 3600:
            store.finish(row['id'], 'crashed', {'message': 'Студия перезапускалась, запуск не продолжился'}, row['last_node'])
            if f is not None:
                r = Run.restore(row, f)
                r.stack = []
                _on_error(r, NodeFail('Студия перезапускалась, запуск не продолжился', name='WorkflowCrashedError'))
            continue
        if not db.q1('UPDATE studio_flow_runs SET owner = %s, resumes = resumes + 1, beat_at = now() WHERE id = %s AND owner = %s RETURNING id', (OWNER, row['id'], row['owner'])):
            continue
        log.info('движок: «%s» продолжаю с узла «%s»', f.name, row['node'])
        _start(Run.restore(row, f), False)
        n += 1
    return n


def _held(row: dict) -> bool:
    """Ждёт ли родитель этого запуска."""
    p = store.run_row(row['parent_id'])
    f = flows().get((p or {}).get('flow_id'))
    node = (f.nodes.get(str(row['parent_key'] or '').split('|')[0]) or {}) if f else {}
    return ((node.get('parameters') or {}).get('options') or {}).get('waitForSubWorkflow', True) is not False


def holding() -> list:
    """Что сейчас нельзя обрывать без потерь: ответ Claude (заплатим второй раз) и загрузка на YouTube. Обновление Студии это ждёт (update.sh)."""
    with _guard:
        live = [(r.flow, r.node_now) for r in _live.values() if r.node_now]
    out = []
    for f, name in live:
        n = f.nodes.get(name) or {}
        k = f.kind(name) if n else ''
        if k in ('youTube', 'openAi') or (k == 'httpRequest' and (n['parameters'].get('nodeCredentialType') == 'anthropicApi' or 'upload' in str(n['parameters'].get('url') or ''))):
            out.append(f'{f.name}: {name}')
    return out


def _beat() -> None:
    k = 0
    while not _closing.wait(10):
        k += 1
        try:
            with _guard:
                ids = [r.id for r in _live.values() if r.saved]
            store.beat(ids)
            h = holding()
            if h:
                db.set_setting('flow:hold', {'at': dt.datetime.now(dt.timezone.utc).isoformat(), 'what': h[:3]})
            if k % 3 == 0:
                adopt()
            if k % 30 == 1:                 # сразу после запуска и дальше раз в 5 минут
                guard_twice()
                tg_check()
            if k % 360 == 0:
                store.purge()
        except Exception as e:  # noqa
            log.warning('движок: отметка живых запусков: %s', e)


def start() -> None:
    global _started
    if _started:
        return
    _started = True
    store.ensure()
    shutil.rmtree(nodes.TMP, ignore_errors=True)
    threading.Thread(target=_clock, name='flow-clock', daemon=True).start()
    threading.Thread(target=_beat, name='flow-beat', daemon=True).start()
    log.info('движок процессов: графов %s, Node %s', len(flows()), node_ok() or 'нет')


def shutdown(wait: float = 6) -> None:
    """Студия выключается: запуски не считаем сбоем — следующая Студия продолжит. Узлам, которые вот-вот закончат, даём несколько секунд."""
    _closing.set()
    with _guard:
        for r in _live.values():
            r.stop.set()
    t = time.monotonic()
    while _live and time.monotonic() - t < wait:
        time.sleep(0.05)


def cancel(rid) -> bool:
    with _guard:
        for r in _live.values():
            if r._id == int(rid):
                r.stop.set()
                return True
    return False


# ---------- для экранов, журнала и расходов: тот же вид, что у API n8n ----------
def is_mine(eid) -> bool:
    return str(eid).isdigit() and int(eid) >= store.FIRST_ID


def _ex(row: dict) -> dict:
    iso = lambda v: v.isoformat().replace('+00:00', 'Z') if v else None  # noqa: E731
    return {'id': str(row['id']), 'finished': row['status'] == 'success', 'mode': row['mode'], 'status': row['status'], 'startedAt': iso(row['started_at'].astimezone(dt.timezone.utc)),
            'stoppedAt': iso(row['stopped_at'].astimezone(dt.timezone.utc)) if row['stopped_at'] else None, 'workflowId': row['flow_id'], 'by': 'studio'}


def executions(limit: int = 50, status: str | None = None, workflow_id: str | None = None, before=None, after=None) -> list:
    """Запуски движка, новые сверху."""
    w, p = ['TRUE'], []
    for sql, v in (('status = ANY(%s)', ['error', 'crashed'] if status == 'error' else [status] if status else None), ('flow_id = %s', workflow_id), ('started_at < %s', before), ('started_at >= %s', after)):
        if v:
            w.append(sql)
            p.append(v)
    return [_ex(r) for r in db.q(f"SELECT * FROM studio_flow_runs WHERE {' AND '.join(w)} ORDER BY id DESC LIMIT %s", (*p, max(1, min(int(limit), 250))))]


def execution(eid, with_data: bool = True) -> dict:
    row = store.run_row(eid)
    if not row:
        raise n8n.N8nError(f'404: запуска {eid} уже нет — удачные храним 3 дня, с ошибкой — 14')
    ex, f = _ex(row), flows().get(row['flow_id'])
    if not with_data:
        return ex
    run: dict = {}
    for n in store.nodes_of(row['id']):
        d = {'startTime': int(n['started_at'].timestamp() * 1000), 'executionTime': n['ms'], 'executionStatus': n['status'], 'data': {'main': n['out']},
             'source': [{'previousNode': n['src']['node'], 'previousNodeOutput': n['src']['output'], 'previousNodeRun': n['src']['run']}] if n['src'] else []}
        if n['error']:
            d['error'] = n['error']
        run.setdefault(n['node'], []).append(d)
    ex['workflowData'] = {'id': row['flow_id'], 'name': row['name'], 'nodes': (f.raw.get('nodes') if f else []) or []}
    ex['data'] = {'resultData': {'runData': run, 'lastNodeExecuted': row['last_node'], **({'error': row['error']} if row['error'] else {})}}
    return ex


def workflows() -> dict:
    """Процессы в виде n8n.workflows(): для расходов (где вызывается Claude) и журнала."""
    return {f.id: {'name': f.name, 'active': on(f.id), 'nodes': f.raw.get('nodes') or []} for f in flows().values()}


# ---------- экран «Процессы» ----------
def card(flow_id: str, st: dict | None = None, last: dict | None = None) -> dict:
    f, m = flows()[flow_id], plan.META.get(flow_id) or {}
    s = st if st is not None else store.state(flow_id)
    try:
        when = [clock.human(e) for t in f.find('scheduleTrigger') for e in clock.crons(f.nodes[t])]
    except ValueError as e:
        when = [str(e)]
    if f.find('telegramTrigger'):
        when.append('по сообщению боту')
    if f.find('webhook'):
        when.append('когда спросит Студия')
    subs = [plan.SUBS.get(i) or flows()[i].name for i in family(flow_id)[1:] if i in flows() and i != 'neIAc6S8GoHNipQs']
    return {'id': flow_id, 'name': f.name, 'title': m.get('title') or f.name, 'what': m.get('what') or '', 'part': m.get('part') or '', 'n': m.get('n') or 99, 'when': ', '.join(dict.fromkeys(when)),
            'studio': bool(s['on_studio']), 'since': s['since'].isoformat() if s.get('since') else None, 'by': s.get('changed_by'), 'note': s.get('note'),
            'last_tick': s['last_tick'].isoformat() if s.get('last_tick') else None, 'with': subs, 'last_run': last, 'ahead': bool(ahead(flow_id))}


def listing() -> dict:
    st = store.states()
    last = {r['flow_id']: {'id': str(r['id']), 'status': r['status'], 'at': r['started_at'].isoformat(), 'error': (r['error'] or {}).get('message')}
            for r in db.q('SELECT DISTINCT ON (flow_id) flow_id, id, status, started_at, error FROM studio_flow_runs ORDER BY flow_id, id DESC')}
    blank = {'on_studio': False}
    have, node = logins.have(), node_ok()
    rows = [dict(card(i, dict(blank, **(st.get(i) or {})), last.get(i)), stop=ready(i, False, have, node)) for i in plan.META if i in flows()]
    return {'parts': [{'id': a, 'name': b} for a, b in plan.PARTS], 'flows': sorted(rows, key=lambda r: r['n']), 'on': sum(r['studio'] for r in rows), 'total': len(rows),
            'live': len(_live), 'busy': busy(), 'node': node, 'left': plan.LEFT, **{'logins': logins.status()}}
