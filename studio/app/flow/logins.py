"""Входы сервисов для движка: Claude, AssemblyAI, YouTube, боты Telegram, сток. Раньше жили только в n8n.

Перенос — одной кнопкой: Студия → «Процессы» → «Перенести входы из n8n» ставит отметку, сервер (deploy/logins_move.py, раз в 2 минуты)
выгружает входы n8n и сразу отдаёт их сюда по трубе. На диск, в журналы, в чат и в Telegram они не попадают. Здесь лежат зашифрованными
тем же ключом, что и входы Facebook (vault.seal), в настройках key:login:<id> — такие строки не уходят ни в API, ни в MCP, ни в копию базы.
Номера входов — те же, что в n8n: графы процессов ссылаются на них, поэтому менять в графах ничего не надо.

Google (YouTube, отчёты, таблицы): доступ на час получаем сами по долгому ключу (refresh_token), как это делал n8n. Долгий ключ умер —
вход помечается «войти заново», Студия один раз пишет об этом в Telegram, процессы получают понятную ошибку, а не тишину. Войти заново —
там же, на экране «Процессы» (gsignin.py), n8n для этого не нужен."""
import datetime as dt
import json
import sys
import threading
import time

import httpx

from .. import config, db, vault
from .engine import NodeFail

GOOGLE = ('youTubeOAuth2Api', 'googleOAuth2Api', 'googleSheetsOAuth2Api', 'googleDriveOAuth2Api')
KINDS = {'anthropicApi': 'Claude', 'openAiApi': 'OpenAI (голос)', 'telegramApi': 'бот Telegram', 'httpHeaderAuth': 'ключ в заголовке', 'httpQueryAuth': 'ключ в адресе',
         'youTubeOAuth2Api': 'YouTube', 'googleOAuth2Api': 'Google (отчёты YouTube)', 'googleSheetsOAuth2Api': 'Google (Диск и таблицы)'}
OWN = {'postgres', 'n8nApi'}                                   # своё: база — та же, ключ API n8n уже есть у Студии
WORKER = 'Конвейер — ключ сервера монтажа'                      # этот ключ Студия знает сама (WORKER_KEY)
TOKEN_URL = 'https://oauth2.googleapis.com/token'
DEAD = {'invalid_grant': 'доступ отозван или устарел', 'invalid_client': 'Google не узнал клиента: Client ID или Secret сменили', 'unauthorized_client': 'этому клиенту доступ закрыт'}
WANT, REPORT = 'flow:logins_want', 'flow:logins_report'
_tokens: dict = {}
_lock = threading.Lock()
_say = threading.Lock()            # о закрытом входе говорит один запуск, даже если на нём споткнулись сразу три


class Unsure(Exception):
    """Вход есть и доступ даёт, но чей он — не подтвердилось (gsignin.SignError)."""


def _key(cid: str) -> str:
    return 'key:login:' + cid


def _row(cid: str):
    return db.get_setting(_key(cid), None)


def get(cid: str, kind: str, name: str = '') -> dict:
    """Данные входа для узла. Нет — понятная ошибка с именем входа."""
    if kind == 'httpHeaderAuth' and name.strip() == WORKER:
        return {'name': 'X-Worker-Key', 'value': config.WORKER_KEY}
    r = _row(cid)
    raw = vault.unseal(r['enc']) if r and r.get('enc') else None
    if not raw:
        raise NodeFail(f'Нет входа «{name or cid}» в Студии', 'Студия → «Процессы» → «Перенести входы из n8n»', name='NoLogin')
    return dict(json.loads(raw), _id=cid, _name=r.get('name') or name)


def put(cid: str, name: str, kind: str, data: dict, actor: str = '?', here: bool = False, owner: str = '') -> None:
    """here — вошли прямо в Студии (gsignin.py): такой вход новее, чем в n8n, и перенос его не затирает. owner — чей он, словами."""
    db.set_setting(_key(cid), {'enc': vault.seal(json.dumps(data, ensure_ascii=False)), 'name': name, 'type': kind, 'state': 'new',
                               'at': dt.datetime.now(dt.timezone.utc).isoformat(), 'by': actor, **({'here': True} if here else {}), **({'owner': owner} if owner else {})})
    with _lock:
        _tokens.pop(cid, None)


def have() -> dict:
    """id → {name, type, state, at} без секретов."""
    rows = db.q("SELECT key, value - 'enc' AS v FROM studio_settings WHERE workspace_id = %s AND key LIKE 'key:login:%%'", (config.WORKSPACE,))
    return {r['key'][len('key:login:'):]: r['v'] for r in rows}


def mark(cid: str, state: str, error: str = '') -> None:
    r = _row(cid)
    if r and (r.get('state'), r.get('error') or '') != (state, error):
        db.set_setting(_key(cid), dict(r, state=state, error=error, checked_at=dt.datetime.now(dt.timezone.utc).isoformat()))


def _died(cid: str, name: str, why: str) -> None:
    """Google закрыл вход посреди работы: пометить и один раз сказать человеку, что нажать."""
    with _say:
        was = (_row(cid) or {}).get('state')
        mark(cid, 'expired', why)
    if was != 'expired':
        db.notify(f'🔑 Google закрыл вход «{name}» ({why}). Процессы с ним стоят, остальные работают.\nОткрой Студию → «Процессы» → «Входы сервисов» → «Войти заново»'
                  + (f': {config.PUBLIC_URL}/#/flows' if config.PUBLIC_URL else ''), 'flow')


# ---------- Google ----------
def google(c: dict, force: bool = False) -> str:
    """Доступ на час. force — сервис ответил 401: взять новый."""
    cid, now = c['_id'], time.time()
    with _lock:
        t = _tokens.get(cid)
        if t and not force and t[1] > now + 60:
            return t[0]
    tok = c.get('oauthTokenData') or {}
    if not tok.get('refresh_token'):
        _died(cid, c['_name'], 'нет долгого ключа')
        raise NodeFail('Unable to sign without access token', f'Вход «{c["_name"]}»: Google не дал долгий ключ — войти заново', 401, 'NodeApiError')
    for n in range(3):
        try:
            r = httpx.post(TOKEN_URL, timeout=30, data={'grant_type': 'refresh_token', 'refresh_token': tok['refresh_token'], 'client_id': c.get('clientId') or '',
                                                         'client_secret': c.get('clientSecret') or ''})
        except httpx.HTTPError as e:
            if n == 2:
                raise NodeFail('The connection cannot be established', f'Google не отвечает ({e.__class__.__name__})', None, 'NodeApiError')
            time.sleep(2 * (n + 1))
            continue
        if r.status_code < 500:
            break
        time.sleep(2 * (n + 1))
    d = {}
    try:
        d = r.json()
    except ValueError:
        pass
    if r.status_code != 200 or not d.get('access_token'):
        why = str(d.get('error_description') or d.get('error') or r.status_code)[:200]
        if d.get('error') in DEAD:
            _died(cid, c['_name'], DEAD[d['error']])
        raise NodeFail('Forbidden - perhaps check your credentials?', f'Вход «{c["_name"]}»: access token не обновился ({why}) — войти заново', 401, 'NodeApiError')
    with _lock:
        _tokens[cid] = (d['access_token'], now + int(d.get('expires_in') or 3600))
    mark(cid, 'ok')
    return d['access_token']


# ---------- перенос ----------
def needed(flows: dict) -> dict:
    """Какие входы нужны процессам: id → {name, type, flows: [имена]}."""
    out = {}
    for f in flows.values():
        for n in f.nodes.values():
            for kind, c in (n.get('credentials') or {}).items():
                if kind in OWN or (kind == 'httpHeaderAuth' and str(c.get('name') or '').strip() == WORKER):
                    continue
                x = out.setdefault(str(c['id']), {'name': c.get('name') or '', 'type': kind, 'flows': []})
                if f.name not in x['flows']:
                    x['flows'].append(f.name)
    return out


def want(actor: str) -> dict:
    """Человек нажал «Перенести входы»: сервер заметит отметку в течение 2 минут."""
    db.set_setting(WANT, {'at': dt.datetime.now(dt.timezone.utc).isoformat(), 'by': actor})
    db.audit(actor, 'flow_logins_want', {})
    return status()


def status() -> dict:
    from . import runs
    need, got = needed(runs.flows()), have()
    fam = {i for fid in runs.plan.META if runs.on(fid) for i in runs.family(fid)}      # что ведёт Студия — вместе с под-процессами
    busy = needed({i: runs.flows()[i] for i in fam})
    rows = [{'id': cid, 'name': x['name'], 'kind': KINDS.get(x['type'], x['type']), 'flows': x['flows'], 'have': cid in got,
             'state': (got.get(cid) or {}).get('state'), 'error': (got.get(cid) or {}).get('error') or '', 'at': (got.get(cid) or {}).get('at'),
             'google': x['type'] in GOOGLE, 'used': cid in busy, 'here': bool((got.get(cid) or {}).get('here')), 'owner': (got.get(cid) or {}).get('owner') or ''} for cid, x in need.items()]
    rows.sort(key=lambda r: (r['have'], r['name']))
    return {'logins': rows, 'missing': sum(not r['have'] for r in rows), 'wanted': db.get_setting(WANT, None), 'report': db.get_setting(REPORT, None)}


def take(items: list, actor: str = 'server') -> dict:
    """Выгрузка n8n (расшифрованная) → наши входы. Берём только нужные процессам. Возвращает имена — без значений."""
    from . import runs
    need, got, done, skipped, bad, kept = needed(runs.flows()), have(), [], [], [], []
    for c in items:
        cid, data = str(c.get('id') or ''), c.get('data')
        if cid not in need:
            skipped.append(str(c.get('name') or cid))
            continue
        if not isinstance(data, dict):
            bad.append(str(c.get('name') or cid))        # пришло зашифрованным — брать нельзя
            continue
        mine = got.get(cid) or {}
        if mine.get('here') and mine.get('state') != 'expired':   # вошли в самой Студии — в n8n вход старее
            kept.append(str(c.get('name') or cid))
            continue
        put(cid, str(c.get('name') or ''), str(c.get('type') or need[cid]['type']), data, actor)
        done.append(str(c.get('name') or cid))
    left = [x['name'] for cid, x in need.items() if cid not in have()]
    rep = {'at': dt.datetime.now(dt.timezone.utc).isoformat(), 'taken': sorted(done), 'bad': sorted(bad), 'missing': sorted(left), 'kept': sorted(kept), 'other': len(skipped)}
    db.set_setting(REPORT, rep)
    db.x('DELETE FROM studio_settings WHERE workspace_id = %s AND key = %s', (config.WORKSPACE, WANT))
    db.audit(actor, 'flow_logins_taken', {'taken': len(done), 'missing': left})
    return rep


def check(cid: str) -> dict:
    """Живая проверка входа: только чтение, ничего не публикует."""
    r = _row(cid)
    if not r:
        return {'ok': False, 'error': 'входа нет'}
    kind = r.get('type')
    try:
        c = get(cid, kind, r.get('name') or '')
        if kind in GOOGLE:
            from . import gsignin
            owner = gsignin.whose(cid, kind, google(c, force=True))
            r = _row(cid)
            if r and r.get('owner') != owner:
                db.set_setting(_key(cid), dict(r, owner=owner))
        elif kind == 'telegramApi':
            from .nodes import tg_call
            tg_call(c['accessToken'], 'getMe', {}, timeout=20)
        elif kind == 'anthropicApi':
            h = httpx.get('https://api.anthropic.com/v1/models?limit=1', headers={'x-api-key': c['apiKey'], 'anthropic-version': '2023-06-01'}, timeout=20)
            if h.status_code in (401, 403):
                raise NodeFail('Claude не принял ключ', http_code=h.status_code)
        mark(cid, 'ok')
        return {'ok': True, 'error': ''}
    except Unsure as e:                              # вход живой, а проверка канала не прошла: чужой канал или Google промолчал
        return {'ok': False, 'error': str(e)[:300]}
    except (NodeFail, httpx.HTTPError, KeyError) as e:
        err = str(getattr(e, 'description', '') or e)[:200] if not isinstance(e, KeyError) else f'в входе нет поля {e}'
        # сервис молчит или сбоит — вход тут ни при чём, не помечаем; умерший вход Google пометил сам google()
        if isinstance(e, KeyError) or (kind not in GOOGLE and getattr(e, 'http_code', None) in (401, 403, 404)):
            mark(cid, 'error', err)
        return {'ok': False, 'error': err}


def main(argv: list) -> int:
    """Для сервера: python -m app.flow.logins wanted | missing | take (входы — на вход JSON) | fail ТЕКСТ. Значений не печатает."""
    db.init()
    try:
        if argv[:1] == ['wanted']:
            print('yes' if db.get_setting(WANT, None) else 'no')
        elif argv[:1] == ['missing']:           # скольких входов не хватает процессам (restore.sh)
            print(status()['missing'])
        elif argv[:1] == ['take']:
            print(json.dumps(take(json.loads(sys.stdin.buffer.read().decode())), ensure_ascii=False))
        elif argv[:1] == ['fail']:
            db.set_setting(REPORT, {'at': dt.datetime.now(dt.timezone.utc).isoformat(), 'error': ' '.join(argv[1:])[:300]})
            db.x('DELETE FROM studio_settings WHERE workspace_id = %s AND key = %s', (config.WORKSPACE, WANT))
        else:
            return 2
    finally:
        db.close()
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
