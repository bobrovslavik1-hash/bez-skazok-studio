"""Третье место копий: Backblaze B2 с замком — копия, которую нельзя удалить (25.12, задача 84, «да» Алекса).

Зачем. Копии в Telegram и на Google Диске можно стереть: доступ к ним лежит на этом же сервере. Взломали сервер — стёрли и копии. В B2 каждый
файл ложится под замок Object Lock в режиме compliance на LOCK_DAYS дней: до срока его не удалит никто — ни взломщик с нашим ключом, ни мы.

Как устроено:
  • Набор дня тот же, что на Google Диске (gdrive.items_for): база, процессы n8n, секреты (зашифрованы ключом копий), код, ключ копий, опись.
    Папка в корзине — copies/ГГГГ-ММ-ДД/. Студия грузит сама, без n8n: сломался n8n или вход Google — эта копия всё равно сделается.
  • Каждый файл после загрузки сверяется: размер и SHA-1, которые посчитал сам B2, и срок замка. SHA-256 пишем рядом с файлом — как в описи.
  • Раз в сутки после 05:00 по Софии; не вышло — ещё раз через час. Нет сверенного набора больше 30 ч — сообщение (alerts, правило 16).
  • Проверка замка: при подключении кладём пробный файл под замок на сутки и пробуем его удалить. Удалился — замка нет, ключ не принимаем.
  • Держим: последние 30 дней (их и не удалить), по одному набору с 12 недель и 12 месяцев. Набор ≈ 25 МБ, всего ≈ 1,5 ГБ из бесплатных 10.
  • Ключ B2 вписывает сам Алекс в «Настройках»; лежит в базе зашифрованным (vault), попадает в копию секретов. В чат, MCP и журнал не выходит.

Чего замок не держит: если закрыть сам аккаунт Backblaze, файлы пропадут вместе с ним. Поэтому пароль от него — только у Алекса, на сервере его нет."""
import datetime as dt
import hashlib
import json
import logging
import os
import threading
import time
import urllib.parse

import httpx

from . import config, db, vault

log = logging.getLogger('studio.b2')
KEY = 'key:b2'                 # {enc, last4, bucket, bucket_id, caps, set_at, set_by} — строки key:* в копию базы не входят, в копию секретов — да
STATE = 'b2:state'             # {last, last_ok, first_ok_at, proof, history}
API = os.environ.get('STUDIO_B2_URL', 'https://api.backblazeb2.com').rstrip('/')   # другой адрес — только для тестов
LOCK_DAYS = 30
KEEP = {'daily': 30, 'weekly': 12, 'monthly': 12}
START_H = 5                    # после 05:00 по Софии ночные копии уже сделаны
RETRY_MIN = 60
PREFIX = 'copies/'
MAX_DELETE = 60                # больше за раз не убираем: похоже на ошибку в расчёте
_lock = threading.Lock()


class B2Error(Exception):
    pass


def _now(now=None) -> dt.datetime:
    return now or dt.datetime.now(dt.timezone.utc)


def _iso(x: dt.datetime) -> str:
    return x.isoformat(timespec='seconds')


# ---------- разговор с B2 (родной API, v4) ----------
WHY = {'bad_auth_token': 'доступ устарел', 'expired_auth_token': 'доступ устарел', 'unauthorized': 'у ключа нет права на это',
       'cap_exceeded': 'кончился бесплатный лимит Backblaze (Caps & Alerts)', 'storage_cap_exceeded': 'кончились бесплатные 10 ГБ',
       'transaction_cap_exceeded': 'кончился дневной лимит обращений', 'no_such_file': 'файла нет', 'access_denied': 'отказано'}


def _fail(r: httpx.Response, what: str) -> B2Error:
    try:
        d = r.json()
    except ValueError:
        d = {}
    code = str(d.get('code') or r.status_code)
    e = B2Error(f"{what}: {WHY.get(code, str(d.get('message') or code)[:160])}")
    e.code, e.status = code, r.status_code
    return e


def _http(method: str, url: str, **kw) -> httpx.Response:
    """Сеть моргнула или B2 занят — до четырёх попыток с паузой."""
    last = None
    for n in range(4):
        try:
            r = httpx.request(method, url, timeout=kw.pop('timeout', 60), **kw)
            if r.status_code not in (408, 429, 500, 502, 503, 504):
                return r
            last = r
        except httpx.HTTPError as e:
            last = e
        time.sleep(PAUSE * (n + 1))
    if isinstance(last, httpx.Response):
        return last
    raise B2Error(f'Backblaze не отвечает ({type(last).__name__})')


PAUSE = 2.0


def auth(key_id: str, app_key: str) -> dict:
    r = _http('GET', API + '/b2api/v4/b2_authorize_account', auth=(key_id, app_key))
    if r.status_code == 401:
        raise B2Error('Backblaze не принял ключ: проверь, что keyID и applicationKey скопированы целиком и не перепутаны местами')
    if r.status_code != 200:
        raise _fail(r, 'вход в Backblaze')
    d = r.json()
    st = (d.get('apiInfo') or {}).get('storageApi') or {}
    al = st.get('allowed') or {}
    return {'api': st.get('apiUrl', '').rstrip('/'), 'token': d['authorizationToken'], 'caps': al.get('capabilities') or [],
            'buckets': [b for b in (al.get('buckets') or []) if b and b.get('id')], 'prefix': al.get('namePrefix') or ''}


def _call(a: dict, op: str, body: dict) -> dict:
    r = _http('POST', f"{a['api']}/b2api/v4/{op}", json=body, headers={'Authorization': a['token']})
    if r.status_code != 200:
        raise _fail(r, op)
    return r.json()


def upload(a: dict, bucket_id: str, name: str, data: bytes, until: dt.datetime, sha256: str = '') -> dict:
    """Один файл под замок. Адрес загрузки B2 просит брать заново при сбое. → ответ B2 (fileId, contentLength, contentSha1, fileRetention)."""
    sha1 = hashlib.sha1(data).hexdigest()
    head = {'X-Bz-File-Name': urllib.parse.quote(name, safe='/'), 'Content-Type': 'application/octet-stream', 'X-Bz-Content-Sha1': sha1}
    if sha256:
        head['X-Bz-Info-sha256'] = sha256
    if 'writeFileRetentions' in a['caps']:   # нет такого права — надеемся на замок по умолчанию у корзины; был ли он, видно по ответу и по проверке
        head['X-Bz-File-Retention-Mode'] = 'compliance'
        head['X-Bz-File-Retention-Retain-Until-Timestamp'] = str(int(until.timestamp() * 1000))
    err = None
    for n in range(5):
        try:
            u = _call(a, 'b2_get_upload_url', {'bucketId': bucket_id})
            r = httpx.post(u['uploadUrl'], content=data, headers={**head, 'Authorization': u['authorizationToken']}, timeout=300)
        except httpx.HTTPError as e:
            err = B2Error(f'загрузка не удалась ({type(e).__name__})')
        else:
            if r.status_code == 200:
                d = r.json()
                if d.get('contentLength') != len(data) or str(d.get('contentSha1') or '').replace('unverified:', '') != sha1:
                    raise B2Error(f'{name}: B2 сохранил не то, что отправили')
                return d
            err = _fail(r, f'загрузка {name.rsplit("/", 1)[-1]}')
            if r.status_code not in (401, 408, 429, 500, 502, 503, 504) or err.code in ('unauthorized', 'access_denied'):
                raise err
        time.sleep(PAUSE * (n + 1))
    raise err


def _locked(d: dict) -> tuple:
    """(видно ли, срок замка) по ответу B2. Не видно — у ключа нет права читать замки, тогда решает проверка удалением."""
    fr = d.get('fileRetention') or {}
    if not fr.get('isClientAuthorizedToRead'):
        return False, None
    v = fr.get('value') or {}
    ms = v.get('retainUntilTimestamp')
    return True, dt.datetime.fromtimestamp(ms / 1000, dt.timezone.utc) if v.get('mode') == 'compliance' and ms else None


def prove(a: dict, bucket_id: str, now: dt.datetime | None = None) -> dict:
    """Замок работает? Кладём пробный файл на сутки и пробуем удалить: B2 обязан отказать."""
    now = _now(now)
    name = f'{PREFIX}проверка-замка/{now:%Y-%m-%d_%H%M%S}.txt'
    try:
        d = upload(a, bucket_id, name, f'Проверка замка {_iso(now)}: этот файл нельзя удалить до завтра.'.encode(), now + dt.timedelta(days=1))
    except B2Error as e:
        if getattr(e, 'status', 0) == 400:   # B2 не берёт файл с замком в корзину без замка
            raise B2Error('У корзины не включён Object Lock. Создай новую корзину с Object Lock: Enable') from e
        raise
    if 'deleteFiles' not in a['caps']:
        seen, until = _locked(d)
        if seen and not until:
            raise B2Error('Замка нет: у корзины не включён Object Lock. Создай новую корзину с Object Lock: Enable')
        return {'at': _iso(now), 'ok': True, 'text': 'удалять этот ключ не умеет вообще' + (', замок стоит' if until else '')}
    try:
        _call(a, 'b2_delete_file_version', {'fileName': d['fileName'], 'fileId': d['fileId']})
    except B2Error as e:
        if getattr(e, 'code', '') == 'access_denied':
            return {'at': _iso(now), 'ok': True, 'text': 'пробовал удалить файл под замком — Backblaze отказал'}
        raise B2Error(f'Проверка замка не удалась: {e}') from e
    raise B2Error('Замок не сработал: пробный файл удалился. У корзины не включён Object Lock — создай новую корзину с Object Lock: Enable')


# ---------- ключ ----------
def _row(ws: str = config.WORKSPACE) -> dict:
    return db.get_setting(KEY, None, ws) or {}


def _creds(ws: str) -> dict:
    raw = vault.unseal(_row(ws).get('enc') or '')
    if not raw:
        raise B2Error('ключ B2 не подключён или зашифрован другим ключом Студии — подключи заново')
    return json.loads(raw)


def connect(key_id: str, app_key: str, actor: str = 'owner', ws: str = config.WORKSPACE) -> dict:
    """Принять ключ, только если он открывает одну корзину и замок в ней по-настоящему держит."""
    key_id, app_key = (key_id or '').strip(), (app_key or '').strip()
    if len(key_id) < 10 or len(app_key) < 20 or any(c.isspace() for c in key_id + app_key):
        raise B2Error('Ключ выглядит неполным: скопируй keyID и applicationKey целиком, без пробелов')
    a = auth(key_id, app_key)
    if 'writeFiles' not in a['caps']:
        raise B2Error('У этого ключа нет права записи. Создай ключ с доступом «Read and Write»')
    if len(a['buckets']) != 1:
        raise B2Error('Ключ открывает все корзины сразу. Создай новый и в «Allow access to Bucket(s)» выбери только корзину для копий')
    if a['prefix'] and not PREFIX.startswith(a['prefix']):
        raise B2Error('Ключ ограничен папкой «' + a['prefix'][:40] + '». Создай новый, поле «File name prefix» оставь пустым')
    b = a['buckets'][0]
    proof = prove(a, b['id'])
    db.set_setting(KEY, {'enc': vault.seal(json.dumps({'key_id': key_id, 'app_key': app_key})), 'last4': key_id[-4:], 'bucket': b.get('name') or '',
                         'bucket_id': b['id'], 'caps': sorted(a['caps']), 'set_at': _iso(_now()), 'set_by': actor}, ws)
    db.set_setting(STATE, {**(db.get_setting(STATE, None, ws) or {}), 'proof': proof}, ws)
    db.audit(actor, 'Копия B2: ключ подключён', {'bucket': b.get('name'), 'proof': proof['text']}, ws)
    return status(ws)


def disconnect(actor: str = 'owner', ws: str = config.WORKSPACE) -> dict:
    """Забыть ключ. Сами копии в B2 остаются: под замком их всё равно не удалить."""
    db.x('DELETE FROM studio_settings WHERE workspace_id = %s AND key = %s', (ws, KEY))
    db.audit(actor, 'Копия B2: ключ отключён', {}, ws)
    return status(ws)


# ---------- набор дня ----------
def run(now: dt.datetime | None = None, ws: str = config.WORKSPACE) -> dict:
    """Собрать набор дня, положить под замок, сверить каждый файл, убрать лишнее. Пишет итог в STATE."""
    from . import gdrive
    now = _now(now)
    day, until = gdrive.day_of(now), now + dt.timedelta(days=LOCK_DAYS)
    files, errors, notes, removed = [], [], [], 0
    try:
        c, bid = _creds(ws), _row(ws)['bucket_id']
        a = auth(c['key_id'], c['app_key'])
        items, notes = gdrive.items_for(day, now, ws)
        man = gdrive.manifest(day, items, notes, now, folder=f"B2: {_row(ws).get('bucket') or ''}/{PREFIX}{day}")
        items.append(gdrive.manifest_item(day, man, now))
        for it in items:
            data = man if it['item'] == 'manifest' else gdrive.item_bytes(it, ws)
            f = {'item': it['item'], 'name': it['name'], 'bytes': len(data), 'sha_tail': it['sha256'][-8:]}
            try:
                d = upload(a, bid, f"{PREFIX}{day}/{it['name']}", data, until, it['sha256'])
                seen, lock = _locked(d)
                if seen and (not lock or lock < until - dt.timedelta(minutes=5)):
                    raise B2Error('лёг без замка')
                f |= {'ok': True, 'file_id': d['fileId']}
            except B2Error as e:
                f |= {'ok': False, 'why': str(e)[:200]}
                errors.append(f"{it['name']}: {e}")
            files.append(f)
        if not errors:
            try:
                removed = tidy(a, bid, day, now)
            except B2Error as e:   # уборка не вышла — копия от этого не хуже
                notes = notes + [f'уборка старых: {e}']
    except (B2Error, gdrive.DriveError, httpx.HTTPError, KeyError, ValueError) as e:
        errors.append(str(e)[:300] or type(e).__name__)
    st = db.get_setting(STATE, None, ws) or {}
    last = {'day': day, 'at': _iso(now), 'ok': not errors, 'files': files, 'errors': errors[:8], 'notes': notes, 'removed': removed,
            'locked_until': _iso(until) if not errors else None}
    st |= {'last': last, 'history': ([{k: last[k] for k in ('day', 'at', 'ok', 'errors')}] + (st.get('history') or []))[:14]}
    if last['ok']:
        st['last_ok'] = {'day': day, 'at': last['at'], 'files': len(files), 'bytes': sum(f['bytes'] for f in files), 'locked_until': last['locked_until']}
        st.setdefault('first_ok_at', last['at'])
        db.audit('Студия', 'Копия в B2 под замком', {'day': day, 'files': len(files), 'removed': removed}, ws)
    db.set_setting(STATE, st, ws)
    return last


def tidy(a: dict, bucket_id: str, day: str, now: dt.datetime) -> int:
    """Убрать наборы старше поколений KEEP. Что под замком — B2 сам не даст удалить, и это не ошибка. Нет права удалять — ничего не делаем."""
    from . import gdrive
    if not {'deleteFiles', 'listFiles'} <= set(a['caps']):
        return 0
    found, nxt = [], {}
    while True:
        r = _call(a, 'b2_list_file_versions', {'bucketId': bucket_id, 'prefix': PREFIX, 'maxFileCount': 1000, **nxt})
        found += [f for f in r.get('files') or [] if f.get('action') == 'upload']
        if not r.get('nextFileName') or len(found) > 20000:
            break
        nxt = {'startFileName': r['nextFileName'], 'startFileId': r.get('nextFileId')}
    old = dt.datetime.now(dt.timezone.utc) if now is None else now
    days, probes = {}, []
    for f in found:
        d = f['fileName'][len(PREFIX):].split('/', 1)[0]
        if gdrive.DAY_RE.match(d):
            days.setdefault(d, []).append(f)
        elif d == 'проверка-замка' and f['uploadTimestamp'] / 1000 < (old - dt.timedelta(days=2)).timestamp():
            probes.append(f)
    keep = gdrive.keep_days(set(days) | {day}, KEEP)
    drop = [f for d, fs in days.items() if d not in keep for f in fs] + probes
    if len(drop) > MAX_DELETE:
        drop = sorted(drop, key=lambda f: f['uploadTimestamp'])[:MAX_DELETE]
    n = 0
    for f in drop:
        try:
            _call(a, 'b2_delete_file_version', {'fileName': f['fileName'], 'fileId': f['fileId']})
            n += 1
        except B2Error as e:
            if getattr(e, 'code', '') != 'access_denied':
                raise
    return n


def due(now: dt.datetime | None = None, ws: str = config.WORKSPACE) -> bool:
    """Пора ли: ключ есть, сегодня сверенного набора нет (или после него появилась копия секретов), прошлая неудача — не меньше часа назад."""
    from . import gdrive
    if not _row(ws).get('enc'):
        return False
    now = _now(now)
    last = (db.get_setting(STATE, None, ws) or {}).get('last') or {}
    if last.get('day') == gdrive.day_of(now) and last.get('ok'):
        return gdrive.late(last, ws) is not None
    if last and not last.get('ok') and now - dt.datetime.fromisoformat(last['at']) < dt.timedelta(minutes=RETRY_MIN):
        return False
    return now.astimezone(gdrive.TZ).hour >= START_H or not (db.get_setting(STATE, None, ws) or {}).get('first_ok_at')


def tick(now: dt.datetime | None = None, ws: str = config.WORKSPACE) -> dict | None:
    if not due(now, ws) or not _lock.acquire(blocking=False):
        return None
    try:
        return run(now, ws)
    finally:
        _lock.release()


def loop() -> None:
    time.sleep(90)
    while True:
        try:
            r = tick()
            if r:
                log.info('копия в B2: %s', 'под замком' if r['ok'] else '; '.join(r['errors'])[:300])
        except Exception:   # фоновая задача не должна падать навсегда
            log.exception('копия в B2 сорвалась')
        time.sleep(300)


def status(ws: str = config.WORKSPACE) -> dict:
    """Коротко для Настроек, backup_check и алертов. Значений ключа нет."""
    k, st = _row(ws), db.get_setting(STATE, None, ws) or {}
    last = st.get('last') or {}
    return {'place': 'Backblaze B2', 'set': bool(k.get('enc')), 'bucket': k.get('bucket') or None, 'last4': k.get('last4'), 'set_at': k.get('set_at'),
            'lock_days': LOCK_DAYS, 'keep': KEEP, 'proof': st.get('proof'), 'first_ok_at': st.get('first_ok_at'), 'last_ok': st.get('last_ok'),
            'last': {x: last.get(x) for x in ('day', 'at', 'ok', 'errors', 'notes', 'files', 'removed', 'locked_until')} if last else None}
