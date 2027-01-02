"""Facebook (страница) и Threads: подключение кнопкой в Студии и публикация.

Подключение — вход через Meta (OAuth): человек жмёт «Подключить», входит в Facebook или Threads и выдаёт разрешения.
Студия получает долгий доступ и хранит его зашифрованным (vault.seal) в настройках с префиксом key: — такие настройки
не попадают ни в API, ни в MCP, ни в копию базы. Секрет приложения Meta человек вводит сам в Студии.

Публикует Студия по просьбе процесса К6 (после YouTube), см. /internal/meta/publish. К6 только ставит выпуск в очередь
(meta.social_pending) и сразу идёт дальше, а Студия публикует в фоне — длинное видео грузится минуты, и перезапуск Студии
посреди загрузки не теряет публикацию: очередь подхватит её снова (не больше 3 попыток).
- Facebook — длинное видео на страницу: файл грузится с диска частями (upload_phase start → transfer → finish) по ключу
  страницы — так можно видео до ~45 минут; если Meta этот способ не примет, второй способ — Resumable Upload API.
- Threads — короткий текст (до 500 знаков) со ссылкой на выпуск.
- Telegram — пост в канал (обложка, текст, ссылка), см. telegram.py; в очереди — после Facebook, чтобы была ссылка на видео.
Повторный вызов безопасен: опубликованное отмечается в k_episodes.meta (fb_video_id, threads_post_id) и второй раз не идёт.
"""
import base64
import datetime as dt
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import threading
import time
import urllib.parse

import httpx

from . import config, db, vault

log = logging.getLogger('studio.meta')

GRAPH = 'https://graph.facebook.com/v26.0'        # и для загрузки видео: старый адрес graph-video Meta закрывает
THREADS = 'https://graph.threads.net'
FB_DIALOG = 'https://www.facebook.com/v26.0/dialog/oauth'
TH_DIALOG = 'https://threads.net/oauth/authorize'
# (04.12) Instagram — «Instagram API со входом через Instagram»: свой вход, как Threads; страница Facebook не нужна.
# Аккаунт — профессиональный (автор или бизнес). Публикуем Reels из шортсов выпуска (видео Instagram забирает по ссылке с медиасервера)
IG_DIALOG = 'https://www.instagram.com/oauth/authorize'
IG_API = 'https://api.instagram.com'
IG_GRAPH = 'https://graph.instagram.com'
IG_SCOPES = 'instagram_business_basic,instagram_business_content_publish,instagram_business_manage_insights'
# С ноября 2026 Meta не даёт новым приложениям вход «только через Instagram»: Instagram подключается «единым входом»
# (Facebook Login for Business + конфигурация с аккаунтом Instagram). Приложение и секрет — те же, что у Facebook;
# ключ — бессрочный ключ системного пользователя, запросы идут на graph.facebook.com. Номер конфигурации — не секрет.
IG_CONFIG_DEFAULT = '1931658324662604'
FB_SCOPES = 'pages_show_list,pages_read_engagement,pages_manage_posts,business_management,pages_read_user_content,read_insights'  # (11.12) комментарии зрителей и video_insights  # без business_management Facebook прячет страницы бизнес-портфолио
TH_SCOPES = 'threads_basic,threads_content_publish,threads_manage_replies,threads_manage_insights,threads_read_replies'  # (11.12) ответы зрителей  # ответы — для цепочки постов; insights — лайки и просмотры в «Статистике» (с 04.12)
KINDS = ('facebook', 'threads', 'instagram')
SOCIAL = KINDS + ('telegram',)   # очередь публикаций: Meta и Telegram-канал (telegram.py)
APP_KEY = {'facebook': 'meta_app', 'threads': 'threads_app', 'instagram': 'instagram_app'}
SECRET_KEY = {'facebook': 'meta_app_secret', 'threads': 'threads_app_secret', 'instagram': 'instagram_app_secret'}
CONN_KEY = {'facebook': 'key:meta_fb', 'threads': 'key:meta_threads', 'instagram': 'key:meta_instagram'}  # key: — не уходит в копию базы
# (04.12) подключения — у каждого направления свои: аккаунты разных направлений не пересекаются.
# Новости (MAIN_DIR) — под прежними ключами, ничего не переезжает; другое направление — ключ «…@id». Нет своего — туда не публикуем.
MAIN_DIR = 'news'
_DIR_RE = re.compile(r'^[a-z0-9][a-z0-9_-]{0,63}$')


def norm_dir(did) -> str:
    d = str(did or '').strip() or MAIN_DIR
    if not _DIR_RE.match(d):
        raise ValueError('Неизвестное направление')
    return d


def ckey(kind: str, did=None) -> str:
    d = norm_dir(did)
    return CONN_KEY[kind] if d == MAIN_DIR else f'{CONN_KEY[kind]}@{d}'


def conn(kind: str, did=None, ws: str = config.WORKSPACE) -> dict:
    return db.get_setting(ckey(kind, did), {}, ws) or {}


def dir_ids(ws: str = config.WORKSPACE) -> list:
    ids = [r['id'] for r in db.q('SELECT id FROM studio_directions WHERE workspace_id = %s ORDER BY sort, id', (ws,))] \
        if db.table_exists('studio_directions') else []
    return ids if MAIN_DIR in ids else [MAIN_DIR] + ids


def ep_dir(eid: str) -> str:
    r = db.q1('SELECT direction_id FROM k_episodes WHERE id = %s', (eid,)) or {}
    return r.get('direction_id') or MAIN_DIR


class MetaError(Exception):
    pass


# Meta иногда повторяет в тексте ошибки то, что ей прислали (например «Invalid client_secret: …»).
# Такие куски вырезаем: текст ошибки уходит на экран, в адрес страницы и в журнал.
_SECRET_KV = re.compile(r'(client_secret|access_token|secret|token|code)(\s*[:=]\s*)\S+', re.I)
_LONG_HEX = re.compile(r'\b[0-9a-fA-F]{20,}\b')
_LONG_TOKEN = re.compile(r'\b[A-Za-z0-9_\-|.]{40,}\b')


def clean(msg: str) -> str:
    m = _SECRET_KV.sub(lambda x: x.group(1) + x.group(2) + '***', str(msg or ''))
    return _LONG_TOKEN.sub('***', _LONG_HEX.sub('***', m))


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _call(method: str, url: str, params: dict | None = None, data: dict | None = None, timeout: float = 30,
          files: dict | None = None, headers: dict | None = None, content=None) -> dict:
    try:
        r = httpx.request(method, url, params=params, data=data, files=files, headers=headers, content=content, timeout=timeout)
    except httpx.HTTPError as e:
        raise MetaError('Meta не отвечает: ' + str(e)[:150])
    try:
        body = r.json()
    except ValueError:
        body = {}
    if r.status_code >= 400 or (isinstance(body, dict) and body.get('error')):
        err = (body or {}).get('error') or {}
        if not isinstance(err, dict):  # Threads иногда отдаёт ошибку строкой
            err = {'message': str(err)}
        msg = err.get('error_user_msg') or err.get('message') or body.get('error_message') if isinstance(body, dict) else ''
        msg = msg or r.text[:200]
        if 'client_secret' in str(msg).lower():
            msg = 'неверный секрет приложения — проверь, что вписан секрет именно этого приложения (у Threads свой)'
        human = _explain(err, str(msg))
        raise MetaError(human or ('Meta ответила ошибкой: ' + clean(msg)))
    return body


BLOCKED = 'Meta закрыла приложению доступ к API'


def _explain(err: dict, msg: str) -> str:
    """Частые ответы Meta — понятным текстом: что случилось и где чинить. Пусто — показываем ответ Meta как есть."""
    low = ' '.join(msg.split()).lower()
    if err.get('error_subcode') == 5258005 or 'api access blocked' in low:
        # 30.11: так отвечал любой запрос — даже ключом самого приложения; ключи и разрешения тут ни при чём
        return (BLOCKED + ' (API access blocked): блокировка на стороне Meta, переподключение не поможет. '
                'Причина и кнопка обжалования — developers.facebook.com → приложение → Оповещения, а также developers.facebook.com/appeal')
    if 'before impersonating a user' in low:
        return ('ключ страницы больше не действует: Meta сняла с приложения доступ к странице '
                '(бывает, когда приложение заблокировано или вход отозван) — переподключи Facebook: Студия → Подключения')
    return ''


# ---------- состояние входа: подписано секретом сервера, живёт 15 минут ----------
def _state(kind: str, did: str = MAIN_DIR) -> str:
    payload = f'{kind}:{norm_dir(did)}.{int(time.time())}.{secrets.token_urlsafe(8)}'   # направление — внутри подписи: подменить нельзя
    return payload + '.' + hmac.new(config.SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()[:24]


def _check_state(state: str, kind: str) -> str:
    """Проверить подпись и срок; вернуть направление, для которого входили."""
    parts = str(state or '').split('.')
    if len(parts) != 4:
        raise MetaError('Ссылка входа устарела — нажми «Подключить» ещё раз')
    payload = '.'.join(parts[:3])
    good = hmac.new(config.SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()[:24]
    k, _, d = parts[0].partition(':')
    if k != kind or not hmac.compare_digest(good, parts[3]) or time.time() - int(parts[1] or 0) > 900:
        raise MetaError('Ссылка входа устарела — нажми «Подключить» ещё раз')
    return norm_dir(d or MAIN_DIR)


def state_dir(state: str) -> str:
    """Направление из ссылки входа — только чтобы вернуть человека на нужную вкладку (подпись проверяет finish)."""
    head = str(state or '').split('.')[0]
    try:
        return norm_dir(head.partition(':')[2] or MAIN_DIR)
    except ValueError:
        return MAIN_DIR


# ---------- приложение Meta: номер (не секрет) и секрет (в vault) ----------
def _ig_unified(ws: str = config.WORKSPACE) -> bool:
    """Instagram через единый вход (приложение Facebook)? Да, если не вписано отдельное приложение Instagram со своим секретом."""
    a = db.get_setting(APP_KEY['instagram'], {}, ws) or {}
    return not (a.get('app_id') and not a.get('config_id') and vault.info(SECRET_KEY['instagram'], ws)['set'])


def _app_kind(kind: str, ws: str) -> str:
    """Чьё приложение (номер и секрет) использует площадка."""
    return 'facebook' if kind == 'instagram' and _ig_unified(ws) else kind


def _ig_config(ws: str) -> str:
    a = db.get_setting(APP_KEY['instagram'], {}, ws) or {}
    return str(a.get('config_id') or IG_CONFIG_DEFAULT)


def ig_host(rec: dict) -> str:
    """Адрес API для подключённого Instagram: единый вход — graph.facebook.com, старый вход — graph.instagram.com."""
    return GRAPH if rec.get('api') == 'fb' else IG_GRAPH + '/v21.0'


def app(kind: str, ws: str = config.WORKSPACE) -> dict:
    if kind == 'instagram' and _ig_unified(ws):
        f = app('facebook', ws)
        return {'app_id': f['app_id'], 'config_id': _ig_config(ws), 'secret': f['secret'], 'unified': True}
    a = db.get_setting(APP_KEY[kind], {}, ws) or {}
    return {'app_id': a.get('app_id') or '', 'config_id': a.get('config_id') or '', 'secret': vault.info(SECRET_KEY[kind], ws)['set']}


def save_app(kind: str, app_id: str, secret: str, actor: str = 'owner', ws: str = config.WORKSPACE, config_id: str = '') -> dict:
    if kind not in KINDS:
        raise LookupError('Неизвестная площадка')
    app_id = re.sub(r'\D', '', str(app_id or ''))
    if not 5 <= len(app_id) <= 25:
        raise ValueError('Номер приложения (App ID) — только цифры, его видно в «Настройки приложения → Основное»')
    prev = db.get_setting(APP_KEY[kind], {}, ws) or {}
    # другое приложение: старый секрет и старая конфигурация к нему не подходят, старый вход — тоже
    changed = bool(prev.get('app_id')) and str(prev.get('app_id')) != app_id
    secret = str(secret or '').strip()
    if secret:
        if not re.fullmatch(r'[0-9a-fA-F]{20,64}', secret):
            raise ValueError('Секрет приложения — 32 знака из цифр и букв a–f, скопируй его целиком')
    elif changed:
        raise ValueError('Это другое приложение — впиши и его секрет: у каждого приложения свой')
    elif not vault.info(SECRET_KEY[kind], ws)['set']:
        raise ValueError('Вставь секрет приложения (App Secret)')
    # номер конфигурации «Входа для бизнеса» — не обязателен: без него вход просит разрешения списком (scope)
    cfg = re.sub(r'\D', '', str(config_id or '')) if kind == 'facebook' else ''
    if cfg and not 5 <= len(cfg) <= 25:
        raise ValueError('Номер конфигурации — только цифры')
    if cfg and cfg == app_id:
        raise ValueError('В поле конфигурации стоит номер приложения — впиши «Номер конфигурации» из «Вход через Facebook для бизнеса → Конфигурации»')
    if changed and cfg and cfg == str(prev.get('config_id') or ''):
        raise ValueError('Номер конфигурации остался от старого приложения — впиши номер конфигурации нового')
    if secret:
        vault.put(SECRET_KEY[kind], secret, actor, ws)
    db.set_setting(APP_KEY[kind], {'app_id': app_id, 'config_id': cfg, 'set_by': actor, 'set_at': _now().isoformat()}, ws)
    db.audit(actor, 'meta_app_set', {'kind': kind, 'app_id': app_id, 'changed': changed}, ws)
    if changed:
        # ключи доступа выданы старым приложением — публикации через них видны не всем; нужен новый вход (у всех направлений)
        for d in dir_ids(ws):
            if db.get_setting(ckey(kind, d), None, ws):
                db.x('DELETE FROM studio_settings WHERE workspace_id = %s AND key = %s', (ws, ckey(kind, d)))
                db.audit(actor, 'meta_disconnect', {'kind': kind, 'why': 'app_changed', 'direction': d}, ws)
    return status(ws)


# ---------- вход ----------
def login_url(kind: str, base: str, ws: str = config.WORKSPACE, did: str = MAIN_DIR) -> str:
    a = app(kind, ws)
    if not a['app_id'] or not a['secret']:
        raise MetaError('Сначала впиши номер и секрет приложения Meta')
    redirect = base + f'/oauth/{kind}/callback'
    if kind == 'facebook':
        q = {'client_id': a['app_id'], 'redirect_uri': redirect, 'state': _state(kind, did), 'response_type': 'code'}
        if a.get('config_id'):
            q['config_id'] = a['config_id']
        else:
            q['scope'] = FB_SCOPES
        return FB_DIALOG + '?' + urllib.parse.urlencode(q)
    if kind == 'instagram' and a.get('unified'):
        q = {'client_id': a['app_id'], 'redirect_uri': redirect, 'config_id': a['config_id'], 'response_type': 'code',
             'override_default_response_type': 'true', 'state': _state(kind, did)}
        return FB_DIALOG + '?' + urllib.parse.urlencode(q)
    if kind == 'instagram':
        q = {'client_id': a['app_id'], 'redirect_uri': redirect, 'scope': IG_SCOPES, 'response_type': 'code', 'state': _state(kind, did),
             'enable_fb_login': '0', 'force_authentication': '1'}   # входим именно в Instagram, с выбором аккаунта
        return IG_DIALOG + '?' + urllib.parse.urlencode(q)
    q = {'client_id': a['app_id'], 'redirect_uri': redirect, 'scope': TH_SCOPES, 'response_type': 'code', 'state': _state(kind, did)}
    return TH_DIALOG + '?' + urllib.parse.urlencode(q)


def finish(kind: str, code: str, state: str, base: str, actor: str = 'owner', ws: str = config.WORKSPACE) -> str:
    """Обмен кода на долгий доступ. Возвращает короткий итог для человека."""
    did = _check_state(state, kind)
    dname = _dname(did, ws)
    ak = _app_kind(kind, ws)
    a = db.get_setting(APP_KEY[ak], {}, ws) or {}
    secret = vault.get(SECRET_KEY[ak], ws)
    if not a.get('app_id') or not secret:
        raise MetaError('Нет номера или секрета приложения Meta')
    redirect = base + f'/oauth/{kind}/callback'
    if kind == 'instagram' and ak == 'facebook':   # единый вход: бессрочный ключ системного пользователя
        tok = _call('GET', GRAPH + '/oauth/access_token', {'client_id': a['app_id'], 'redirect_uri': redirect, 'client_secret': secret,
                                                          'code': str(code or '').split('#')[0]})['access_token']
        accs = _call('GET', GRAPH + '/me/assigned_instagram_accounts', {'fields': 'id,username', 'access_token': tok}).get('data') or []
        if not accs:
            db.audit(actor, 'meta_connect_fail', {'kind': kind, 'direction': did, 'note': 'no_ig_accounts'}, ws)
            raise MetaError('Meta не дала доступ ни к одному Instagram. При входе отметь нужный аккаунт Instagram; '
                            'он должен быть профессиональным и добавлен тестировщиком Instagram в приложении Meta')
        acc = accs[0]
        name = acc.get('username') or ''
        if not name:
            try:
                name = _call('GET', GRAPH + f"/{acc['id']}", {'fields': 'username', 'access_token': tok}).get('username') or ''
            except MetaError:
                pass
        rec = {'user_id': str(acc['id']), 'username': name, 'api': 'fb', 'enc': vault.seal(tok), 'expires_at': None,
               'accounts': [{'id': str(x['id']), 'username': x.get('username') or ''} for x in accs],
               'connected_at': _now().isoformat(), 'by': actor}
        db.set_setting(ckey(kind, did), rec, ws)
        db.audit(actor, 'meta_connect', {'kind': kind, 'direction': did, 'username': name, 'api': 'fb'}, ws)
        return f"«{dname}»: Instagram подключён — @{name or acc['id']}"
    if kind == 'facebook':
        short = _call('GET', GRAPH + '/oauth/access_token', {'client_id': a['app_id'], 'redirect_uri': redirect, 'client_secret': secret, 'code': code})
        lr = _call('GET', GRAPH + '/oauth/access_token', {'grant_type': 'fb_exchange_token', 'client_id': a['app_id'], 'client_secret': secret,
                                                          'fb_exchange_token': short['access_token']})
        long = lr['access_token']
        me = _call('GET', GRAPH + '/me', {'fields': 'id,name', 'access_token': long})
        listed = _call('GET', GRAPH + '/me/accounts', {'fields': 'id,name,access_token,link,tasks', 'limit': 50, 'access_token': long}).get('data') or []
        pages = [p for p in listed if p.get('access_token')]
        if not pages:  # вход «для бизнеса» отдаёт страницы точечно: ищем их по выданным разрешениям (debug_token)
            pages = _pages_by_grant(a['app_id'], secret, long)
        if not pages:  # страница принадлежит бизнес-портфолио: /me/accounts её не показывает — берём из портфолио
            pages = _pages_by_business(long)
        if not pages:
            note = _grant_note(long, len(listed))
            db.audit(actor, 'meta_connect_fail', {'kind': kind, 'note': note}, ws)
            raise MetaError('Facebook не дал доступ ни к одной странице. ' + note)
        # ключ страницы, полученный через долгий ключ человека, не истекает; ключ человека (~60 дней) — только для запасного способа загрузки
        rec = {'user': me.get('name') or '', 'pages': [{'id': str(p['id']), 'name': p.get('name') or '', 'link': p.get('link') or '',
                                                     'tasks': p.get('tasks') or [], 'enc': vault.seal(p['access_token'])} for p in pages],
               'page_id': str(pages[0]['id']) if len(pages) == 1 else '', 'connected_at': _now().isoformat(), 'by': actor, 'fb_user_id': str(me.get('id') or ''),
               'user_enc': vault.seal(long), 'user_expires_at': (_now() + dt.timedelta(seconds=int(lr.get('expires_in') or 5184000))).isoformat()}
        db.set_setting(ckey(kind, did), rec, ws)
        db.audit(actor, 'meta_connect', {'kind': kind, 'direction': did, 'pages': [p['name'] for p in rec['pages']]}, ws)
        return f'«{dname}»: Facebook подключён' + (f': страница «{pages[0].get("name")}»' if rec['page_id'] else ' — выбери страницу')
    if kind == 'instagram':
        code = str(code or '').split('#')[0]   # Instagram дописывает к коду «#_»
        short = _call('POST', IG_API + '/oauth/access_token', data={'client_id': a['app_id'], 'client_secret': secret, 'grant_type': 'authorization_code',
                                                                  'redirect_uri': redirect, 'code': code})
        lr = _call('GET', IG_GRAPH + '/access_token', {'grant_type': 'ig_exchange_token', 'client_secret': secret, 'access_token': short['access_token']})
        me = _call('GET', IG_GRAPH + '/v21.0/me', {'fields': 'user_id,username,account_type', 'access_token': lr['access_token']})
        rec = {'user_id': str(me.get('user_id') or short.get('user_id') or ''), 'username': me.get('username') or '',
               'account_type': me.get('account_type') or '', 'enc': vault.seal(lr['access_token']),
               'expires_at': (_now() + dt.timedelta(seconds=int(lr.get('expires_in') or 5184000))).isoformat(),
               'refreshed_at': _now().isoformat(), 'connected_at': _now().isoformat(), 'by': actor}
        db.set_setting(ckey(kind, did), rec, ws)
        db.audit(actor, 'meta_connect', {'kind': kind, 'direction': did, 'username': rec['username']}, ws)
        return f"«{dname}»: Instagram подключён — @{rec['username']}"
    short = _call('POST', THREADS + '/oauth/access_token', data={'client_id': a['app_id'], 'client_secret': secret, 'grant_type': 'authorization_code',
                                                                 'redirect_uri': redirect, 'code': code})
    lr = _call('GET', THREADS + '/access_token', {'grant_type': 'th_exchange_token', 'client_secret': secret, 'access_token': short['access_token']})
    me = _call('GET', THREADS + '/v1.0/me', {'fields': 'id,username', 'access_token': lr['access_token']})
    rec = {'user_id': str(me.get('id') or short.get('user_id') or ''), 'username': me.get('username') or '', 'enc': vault.seal(lr['access_token']),
           'expires_at': (_now() + dt.timedelta(seconds=int(lr.get('expires_in') or 5184000))).isoformat(),
           'refreshed_at': _now().isoformat(), 'connected_at': _now().isoformat(), 'by': actor}
    db.set_setting(ckey(kind, did), rec, ws)
    db.audit(actor, 'meta_connect', {'kind': kind, 'direction': did, 'username': rec['username']}, ws)
    return f"«{dname}»: Threads подключён — @{rec['username']}"


def _signed(kind: str, signed: str, ws: str) -> dict:
    """Разобрать signed_request от Meta: подпись HMAC-SHA256 секретом приложения — подделать без секрета нельзя."""
    secret = vault.get(SECRET_KEY[_app_kind(kind, ws)], ws)
    if not secret:
        raise MetaError('Приложение не настроено')
    try:
        sig_b64, payload_b64 = str(signed or '').split('.', 1)
        sig = base64.urlsafe_b64decode(sig_b64 + '=' * (-len(sig_b64) % 4))
        data = json.loads(base64.urlsafe_b64decode(payload_b64 + '=' * (-len(payload_b64) % 4)))
    except (ValueError, TypeError):
        raise MetaError('Неверный запрос')
    good = hmac.new(secret.encode(), payload_b64.encode(), hashlib.sha256).digest()
    if not isinstance(data, dict) or not hmac.compare_digest(sig, good) or str(data.get('algorithm') or '').upper() != 'HMAC-SHA256':
        raise MetaError('Подпись не сошлась')
    return data


def revoke(kind: str, signed: str, deletion: bool, base: str, ws: str = config.WORKSPACE) -> dict:
    """Meta сообщает: человек убрал приложение (uninstall) или просит удалить данные (delete).
    Если это наш подключённый аккаунт — забываем ключи доступа и пишем владельцу. Для delete Meta ждёт ссылку и код."""
    if kind not in KINDS:
        raise LookupError('Неизвестная площадка')
    data = _signed(kind, signed, ws)
    uid = str(data.get('user_id') or '')
    mine = False
    for d in dir_ids(ws):   # этот аккаунт может быть подключён к любому направлению (или к нескольким)
        rec = conn(kind, d, ws)
        if not uid or uid != str(rec.get('fb_user_id' if kind == 'facebook' else 'user_id') or ''):
            continue
        mine = True
        db.x('DELETE FROM studio_settings WHERE workspace_id = %s AND key = %s', (ws, ckey(kind, d)))
    if mine:
        db.notify(f"⚠️ {({'threads': 'Threads', 'instagram': 'Instagram'}).get(kind, 'Facebook')}: доступ отозван в Meta — Студия забыла ключи и туда больше не публикует. "
                  'Если это не ты — проверь аккаунт; подключить снова: Студия → Подключения.', 'meta', ws)
    code = secrets.token_hex(6)
    db.audit('meta', 'meta_delete' if deletion else 'meta_uninstall', {'kind': kind, 'ours': mine, 'code': code}, ws)
    if deletion:
        return {'url': (config.PUBLIC_URL or base) + '/privacy#delete', 'confirmation_code': code}
    return {'ok': True}


def _pages_by_grant(app_id: str, secret: str, user_token: str) -> list:
    """Страницы, к которым человек дал доступ при входе (granular_scopes в debug_token), — с ключами страниц."""
    try:
        d = _call('GET', GRAPH + '/debug_token', {'input_token': user_token, 'access_token': f'{app_id}|{secret}'}).get('data') or {}
    except MetaError as e:
        log.warning('debug_token: %s', e)
        return []
    ids = []
    for g in d.get('granular_scopes') or []:
        if g.get('scope') in ('pages_show_list', 'pages_manage_posts', 'pages_read_engagement'):
            ids += [str(t) for t in g.get('target_ids') or [] if str(t) not in ids]
    out = []
    for pid in ids[:20]:
        try:
            p = _call('GET', GRAPH + f'/{pid}', {'fields': 'id,name,access_token,link', 'access_token': user_token})
        except MetaError as e:
            log.warning('страница %s: %s', pid, e)
            continue
        if p.get('access_token'):
            out.append(p)
    return out


def _pages_by_business(user_token: str) -> list:
    """Страницы из бизнес-портфолио человека (owned_pages, client_pages) — нужно разрешение business_management."""
    try:
        biz = _call('GET', GRAPH + '/me/businesses', {'fields': 'id,name', 'limit': 25, 'access_token': user_token}).get('data') or []
    except MetaError as e:
        log.warning('me/businesses: %s', e)
        return []
    out = []
    for b in biz[:10]:
        for edge in ('owned_pages', 'client_pages'):
            try:
                rows = _call('GET', GRAPH + f"/{b['id']}/{edge}", {'fields': 'id,name,access_token,link', 'limit': 50,
                                                                  'access_token': user_token}).get('data') or []
            except MetaError as e:
                log.warning('%s/%s: %s', b.get('id'), edge, e)
                continue
            out += [p for p in rows if p.get('access_token') and all(str(p['id']) != str(q['id']) for q in out)]
    return out


def _grant_note(user_token: str, listed: int) -> str:
    """Почему страниц нет: какие разрешения человек выдал и сколько страниц вернул Facebook — без ключей."""
    try:
        perms = _call('GET', GRAPH + '/me/permissions', {'access_token': user_token}).get('data') or []
    except MetaError:
        perms = []
    ok = [p.get('permission') for p in perms if p.get('status') == 'granted']
    no = [p.get('permission') for p in perms if p.get('status') != 'granted']
    s = f'Страниц в ответе: {listed}. Выданы: {", ".join(ok) or "—"}'
    if no:
        s += f'; не выданы: {", ".join(no)}'
    if 'business_management' not in ok:  # страницу из бизнес-портфолио Facebook без этого разрешения не показывает
        return s + '. Добавь в конфигурацию входа (Meta → «Вход через Facebook для бизнеса» → «Конфигурации») разрешение business_management и нажми «Подключить» ещё раз.'
    return s + '. Нажми «Подключить» ещё раз и на шагах входа отметь свою страницу и бизнес-портфолио.'


def choose_page(page_id: str, actor: str = 'owner', ws: str = config.WORKSPACE, did: str = MAIN_DIR) -> dict:
    rec = conn('facebook', did, ws)
    if not any(p['id'] == str(page_id) for p in rec.get('pages') or []):
        raise LookupError('Нет такой страницы среди подключённых')
    rec['page_id'] = str(page_id)
    db.set_setting(ckey('facebook', did), rec, ws)
    db.audit(actor, 'meta_page', {'page_id': page_id, 'direction': norm_dir(did)}, ws)
    return status(ws, did)


def disconnect(kind: str, actor: str = 'owner', ws: str = config.WORKSPACE, did: str = MAIN_DIR) -> dict:
    if kind not in KINDS:
        raise LookupError('Неизвестная площадка')
    db.x('DELETE FROM studio_settings WHERE workspace_id = %s AND key = %s', (ws, ckey(kind, did)))
    db.audit(actor, 'meta_disconnect', {'kind': kind, 'direction': norm_dir(did)}, ws)
    return status(ws, did)


def _can_post(p: dict) -> bool:
    tasks = p.get('tasks') or []
    return not tasks or 'CREATE_CONTENT' in tasks or 'MANAGE' in tasks


def _dname(did: str, ws: str) -> str:
    r = db.q1('SELECT name FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, did)) if db.table_exists('studio_directions') else None
    return (r or {}).get('name') or did


def status(ws: str = config.WORKSPACE, did: str = MAIN_DIR) -> dict:
    fb = conn('facebook', did, ws)
    th = conn('threads', did, ws)
    ig = conn('instagram', did, ws)
    page = next((p for p in fb.get('pages') or [] if p['id'] == fb.get('page_id')), None)
    base = config.PUBLIC_URL or ''
    return {
        'facebook': {'app': app('facebook', ws), 'connected': bool(page), 'user': fb.get('user') or '',
                     'redirect_uri': base and base + '/oauth/facebook/callback', 'privacy_url': base and base + '/privacy',
                     'uninstall_url': base and base + '/oauth/facebook/uninstall', 'delete_url': base and base + '/oauth/facebook/delete',
                     'pages': [{'id': p['id'], 'name': p['name'], 'link': p.get('link') or '', 'can_post': _can_post(p)} for p in fb.get('pages') or []],
                     'page': {'id': page['id'], 'name': page['name'], 'link': page.get('link') or f"https://www.facebook.com/{page['id']}"} if page else None,
                     'connected_at': fb.get('connected_at')},
        'threads': {'app': app('threads', ws), 'connected': bool(th.get('enc')), 'username': th.get('username') or '',
                    'redirect_uri': base and base + '/oauth/threads/callback', 'privacy_url': base and base + '/privacy',
                    'uninstall_url': base and base + '/oauth/threads/uninstall', 'delete_url': base and base + '/oauth/threads/delete',
                    'expires_at': th.get('expires_at'), 'connected_at': th.get('connected_at')},
        'instagram': {'app': app('instagram', ws), 'connected': bool(ig.get('enc')), 'username': ig.get('username') or '',
                      'account_type': ig.get('account_type') or '',
                      'redirect_uri': base and base + '/oauth/instagram/callback', 'privacy_url': base and base + '/privacy',
                      'uninstall_url': base and base + '/oauth/instagram/uninstall', 'delete_url': base and base + '/oauth/instagram/delete',
                      'expires_at': ig.get('expires_at'), 'connected_at': ig.get('connected_at')},
    }


def refresh_threads(ws: str = config.WORKSPACE) -> bool:
    """Продлить доступ Threads у всех направлений. Ошибка одного не мешает другим; первая ошибка — наружу (уведомление)."""
    done, err = False, None
    for d in dir_ids(ws):
        for fn in (_refresh_threads_one, _refresh_instagram_one):
            try:
                done = fn(ws, d) or done
            except Exception as e:  # noqa
                err = err or e
    if err:
        raise err
    return done


def _refresh_instagram_one(ws: str, did: str) -> bool:
    """Долгий доступ Instagram тоже ~60 дней — продлеваем за 20 дней до конца."""
    ig = conn('instagram', did, ws)
    token = vault.unseal(ig.get('enc')) if ig.get('enc') else None
    if not token or not ig.get('expires_at'):
        return False
    if dt.datetime.fromisoformat(ig['expires_at']) - _now() > dt.timedelta(days=20):
        return False
    r = _call('GET', IG_GRAPH + '/refresh_access_token', {'grant_type': 'ig_refresh_token', 'access_token': token})
    ig.update(enc=vault.seal(r['access_token']), refreshed_at=_now().isoformat(),
              expires_at=(_now() + dt.timedelta(seconds=int(r.get('expires_in') or 5184000))).isoformat())
    db.set_setting(ckey('instagram', did), ig, ws)
    return True


def _refresh_threads_one(ws: str, did: str) -> bool:
    """Долгий доступ Threads живёт ~60 дней — продлеваем заранее (за 20 дней до конца)."""
    th = conn('threads', did, ws)
    token = vault.unseal(th.get('enc')) if th.get('enc') else None
    if not token or not th.get('expires_at'):
        return False
    left = dt.datetime.fromisoformat(th['expires_at']) - _now()
    if left > dt.timedelta(days=20):
        return False
    r = _call('GET', THREADS + '/refresh_access_token', {'grant_type': 'th_refresh_token', 'access_token': token})
    th.update(enc=vault.seal(r['access_token']), refreshed_at=_now().isoformat(),
              expires_at=(_now() + dt.timedelta(seconds=int(r.get('expires_in') or 5184000))).isoformat())
    db.set_setting(ckey('threads', did), th, ws)
    return True


def loop() -> None:
    time.sleep(60)
    while True:
        try:
            refresh_threads()
        except Exception as e:  # не роняем фоновый цикл; сообщаем не чаще раза в сутки
            log.warning('Threads: продлить доступ не вышло: %s', e)
            last = (db.get_setting('meta_refresh_alert', {}) or {}).get('at')
            if not last or (_now() - dt.datetime.fromisoformat(last)).total_seconds() > 86400:
                db.notify('⚠️ Threads или Instagram: не получилось продлить доступ. Открой Студию → Подключения → «Переподключить».', 'meta')
                db.set_setting('meta_refresh_alert', {'at': _now().isoformat()})
        time.sleep(6 * 3600)


# ---------- проверка подключения: что именно отвечает Meta (без ключей в ответе) ----------
def _raw(method: str, url: str, params: dict) -> dict:
    """Как _call, но не бросает исключение и отдаёт код и подкод ошибки Meta — по ним видно, где именно блокировка."""
    try:
        r = httpx.request(method, url, params=params, timeout=30)
        body = r.json()
    except Exception as e:  # noqa
        return {'ok': False, 'message': clean(str(e))[:200]}
    if r.status_code >= 400 or (isinstance(body, dict) and body.get('error')):
        err = body.get('error') if isinstance(body, dict) else {}
        if not isinstance(err, dict):
            err = {'message': str(err)}
        return {'ok': False, 'status': r.status_code, 'code': err.get('code'), 'subcode': err.get('error_subcode'), 'type': err.get('type'),
                'message': clean(err.get('message') or '')[:300], 'user_msg': clean(err.get('error_user_title') or err.get('error_user_msg') or '')[:300]}
    return {'ok': True, 'data': body}


def _brief(r: dict) -> dict:
    return {k: v for k, v in r.items() if k != 'data'}


def diagnose(ws: str = config.WORKSPACE, did: str = MAIN_DIR) -> dict:
    """Проверка Facebook и Threads по шагам: приложение, ключ человека, ключ страницы, ключ Threads.
    Для каждого шага — ответ Meta (код, подкод, текст). Ключи доступа наружу не уходят."""
    out = {}
    fb = conn('facebook', did, ws)
    a = db.get_setting(APP_KEY['facebook'], {}, ws) or {}
    secret = vault.get(SECRET_KEY['facebook'], ws)
    app_tok = f"{a.get('app_id')}|{secret}" if a.get('app_id') and secret else ''
    user_tok = vault.unseal(fb['user_enc']) if fb.get('user_enc') else ''
    page = next((p for p in fb.get('pages') or [] if p['id'] == fb.get('page_id')), None)
    page_tok = vault.unseal(page['enc']) if page else ''
    f = {'app_id': a.get('app_id') or '', 'page': page['name'] if page else '', 'page_id': page['id'] if page else '',
         'connected_at': fb.get('connected_at'), 'user_expires_at': fb.get('user_expires_at')}
    if app_tok:
        r = _raw('GET', GRAPH + f"/{a['app_id']}", {'fields': 'id,name,link,category', 'access_token': app_tok})
        f['app'] = {'ok': True, 'name': (r['data'] or {}).get('name')} if r['ok'] else _brief(r)
        for name, tok in (('user_token', user_tok), ('page_token', page_tok)):
            if not tok:
                continue
            r = _raw('GET', GRAPH + '/debug_token', {'input_token': tok, 'access_token': app_tok})
            if r['ok']:
                d = (r['data'] or {}).get('data') or {}
                f[name] = {'valid': d.get('is_valid'), 'type': d.get('type'), 'expires_at': d.get('expires_at'),
                           'data_access_expires_at': d.get('data_access_expires_at'), 'scopes': d.get('scopes'), 'error': d.get('error')}
            else:
                f[name] = _brief(r)
    if user_tok:
        f['user_me'] = _brief(_raw('GET', GRAPH + '/me', {'fields': 'id', 'access_token': user_tok}))
        r = _raw('GET', GRAPH + '/me/permissions', {'access_token': user_tok})
        f['user_permissions'] = ({'ok': True, 'granted': [x.get('permission') for x in (r['data'].get('data') or []) if x.get('status') == 'granted'],
                                  'not_granted': [x.get('permission') for x in (r['data'].get('data') or []) if x.get('status') != 'granted']}
                                 if r['ok'] else _brief(r))
    if page_tok and page:
        f['page_read'] = _brief(_raw('GET', GRAPH + f"/{page['id']}", {'fields': 'id,name', 'access_token': page_tok}))
        f['page_videos'] = _brief(_raw('GET', GRAPH + f"/{page['id']}/videos", {'fields': 'id', 'limit': 1, 'access_token': page_tok}))
        # 04.12: видео выпуска «опубликовано», а на странице его нет — смотрим, что с последними видео (обработка, публикация, ошибки)
        r = _raw('GET', GRAPH + f"/{page['id']}/videos", {'fields': 'id,title,created_time,length,published,status,permalink_url,picture',
                                                          'limit': 6, 'access_token': page_tok})
        f['recent_videos'] = (r['data'] or {}).get('data') if r['ok'] else _brief(r)
        for v in (db.q("SELECT id, meta->>'fb_video_id' AS v FROM k_episodes WHERE meta ? 'fb_video_id' ORDER BY created_at DESC LIMIT 3") or []):
            r = _raw('GET', GRAPH + f"/{v['v']}", {'fields': 'id,title,created_time,length,published,status,permalink_url,backdated_time,'
                                                             'universal_video_id', 'access_token': page_tok})
            f.setdefault('episode_videos', {})[v['id']] = r['data'] if r['ok'] else _brief(r)
            t = _raw('GET', GRAPH + f"/{v['v']}/thumbnails", {'fields': 'id,is_preferred,uri,width,height', 'access_token': page_tok})
            f.setdefault('episode_thumbs', {})[v['id']] = (t['data'] or {}).get('data') if t['ok'] else _brief(t)
    out['facebook'] = f
    th = conn('threads', did, ws)
    th_tok = vault.unseal(th['enc']) if th.get('enc') else ''
    t = {'app_id': (db.get_setting(APP_KEY['threads'], {}, ws) or {}).get('app_id') or '', 'username': th.get('username') or '',
         'expires_at': th.get('expires_at'), 'connected_at': th.get('connected_at')}
    if th_tok:
        t['me'] = _brief(_raw('GET', THREADS + '/v1.0/me', {'fields': 'id,username', 'access_token': th_tok}))
        if th.get('user_id'):
            r = _raw('GET', THREADS + f"/v1.0/{th['user_id']}/threads_publishing_limit", {'fields': 'quota_usage,config', 'access_token': th_tok})
            t['publishing_limit'] = {'ok': True, 'data': (r['data'] or {}).get('data')} if r['ok'] else _brief(r)
            # 04.12: возьмёт ли Threads обложку выпуска картинкой — создаём контейнер с картинкой, НЕ публикуем (сам истечёт через сутки)
            ep = db.q1("SELECT id, meta FROM k_episodes WHERE meta->'cover'->>'at' IS NOT NULL AND meta->>'final_url' IS NOT NULL "
                       "ORDER BY created_at DESC LIMIT 1")
            img = _cover_url(ep['id'], ep.get('meta') or {}) if ep else ''
            if img:
                c = _raw('POST', THREADS + f"/v1.0/{th['user_id']}/threads",
                         {'media_type': 'IMAGE', 'image_url': img, 'text': 'проверка обложки', 'access_token': th_tok})
                if c['ok'] and (c['data'] or {}).get('id'):
                    st = {}
                    for _ in range(6):
                        time.sleep(5)
                        r = _raw('GET', THREADS + f"/v1.0/{c['data']['id']}", {'fields': 'status,error_message', 'access_token': th_tok})
                        st = r['data'] if r['ok'] else _brief(r)
                        if st.get('status') in ('FINISHED', 'ERROR', 'EXPIRED'):
                            break
                    t['cover_image_check'] = {'episode': ep['id'], 'container': st}
                else:
                    t['cover_image_check'] = {'episode': ep['id'], 'create': _brief(c)}
    out['threads'] = t
    return out


# ---------- публикация ----------
def _texts(ep: dict) -> tuple:
    """(заголовок, описание для Facebook, посты Threads). Есть тексты со страницы выпуска (pubtexts) — берём их;
    нет — собираем по-старому из сценария: описание сценариста, главы, источники; в Threads один пост с темами."""
    from . import pubtexts  # тексты публикации пишет и хранит pubtexts.py
    s = ep.get('script') or {}
    meta = ep.get('meta') or {}
    p = pubtexts.for_publish(ep) or {}
    title = (p.get('title') or s.get('yt_title') or s.get('title') or ep['id'])[:250]
    parts = [p.get('fb_text') if p else (s.get('yt_description') or '')]
    if meta.get('chapters_text'):
        parts.append(meta['chapters_text'])
    srcs = [x for x in (s.get('source_list') or []) if isinstance(x, dict) and x.get('url')]
    if srcs:
        parts.append('Источники:\n' + '\n'.join('• ' + (x.get('source_name') + ': ' if x.get('source_name') else '') + str(x.get('title') or '')[:90] + ' — ' + x['url']
                                                for x in srcs[:15]))
    if p.get('fb_tags'):
        parts.append(p['fb_tags'])
    description = '\n\n'.join(x for x in parts if x)[:5000]
    if p.get('threads'):
        return title, description, [x[:500] for x in p['threads']]
    heads = [str(c.get('heading') or '').strip() for c in (s.get('chapters') or []) if isinstance(c, dict)]
    heads = [h for h in heads if h and h.lower() not in ('заход', 'вступление', 'итог', 'итоги')]
    text = title
    for h in heads:
        line = '\n• ' + h
        if len(text) + len(line) > 470:
            break
        text += line
    return title, description, [text[:500]]


CHUNK_TRIES = 3


class _StartRejected(MetaError):
    """Meta не приняла сам способ загрузки частями — можно попробовать второй способ."""


def _final_path(eid: str) -> str | None:
    """Готовый выпуск на диске: общий том монтажа, Студия видит его только на чтение."""
    if not re.fullmatch(r'[A-Za-z0-9._-]{3,120}', eid or ''):
        return None
    root = os.path.realpath(config.MEDIA_DIR)
    p = os.path.realpath(os.path.join(root, eid, 'out', 'final.mp4'))
    return p if p.startswith(root + os.sep) and os.path.isfile(p) else None


def _fb_chunked(page_id: str, token: str, path: str, title: str, description: str, thumb: str = '') -> str:
    """Загрузка частями по ключу страницы: start → transfer (сколько попросит Meta) → finish. Видео до ~45 минут."""
    url = GRAPH + f'/{page_id}/videos'
    try:
        s = _call('POST', url, data={'upload_phase': 'start', 'file_size': os.path.getsize(path), 'access_token': token}, timeout=60)
        sid, vid = str(s['upload_session_id']), str(s['video_id'])
        start, end = int(s['start_offset']), int(s['end_offset'])
    except (MetaError, KeyError, TypeError, ValueError) as e:
        raise _StartRejected(str(e) if isinstance(e, MetaError) else 'Meta не начала загрузку частями')
    with open(path, 'rb') as f:
        while start < end:
            f.seek(start)
            chunk = f.read(end - start)
            for n in range(CHUNK_TRIES):
                try:
                    r = _call('POST', url, data={'upload_phase': 'transfer', 'upload_session_id': sid, 'start_offset': start, 'access_token': token},
                              files={'video_file_chunk': ('final.mp4', chunk, 'application/octet-stream')}, timeout=600)
                    break
                except MetaError:
                    if n == CHUNK_TRIES - 1:
                        raise
                    time.sleep(10 * (n + 1))
            start, end = int(r['start_offset']), int(r['end_offset'])
    fin = {'upload_phase': 'finish', 'upload_session_id': sid, 'title': title, 'description': description, 'access_token': token}
    if thumb:   # 04.12: обложка выпуска — превью сразу при публикации (иначе Facebook берёт первый кадр — красную или тёмную заставку)
        try:
            with open(thumb, 'rb') as tf:
                _call('POST', url, data=fin, files={'thumb': ('cover.jpg', tf.read(), 'image/jpeg')}, timeout=180)
            return vid
        except MetaError as e:
            log.warning('Facebook: обложка при публикации не принята (%s) — публикую без неё', e)
    _call('POST', url, data=fin, timeout=180)
    return vid


def _fb_resumable(app_id: str, user_token: str, page_id: str, page_token: str, path: str, title: str, description: str) -> str:
    """Второй способ (Resumable Upload API): файл одним потоком на сессию приложения, затем публикация по выданному ярлыку."""
    size = os.path.getsize(path)
    sess = _call('POST', GRAPH + f'/{app_id}/uploads', params={'file_name': 'final.mp4', 'file_length': size, 'file_type': 'video/mp4',
                                                              'access_token': user_token})['id']

    def stream():
        with open(path, 'rb') as f:
            while True:
                b = f.read(1 << 20)
                if not b:
                    break
                yield b
    h = _call('POST', GRAPH + '/' + sess, headers={'Authorization': 'OAuth ' + user_token, 'file_offset': '0', 'Content-Length': str(size)},
              content=stream(), timeout=1800)['h']
    r = _call('POST', GRAPH + f'/{page_id}/videos', data={'title': title, 'description': description, 'fbuploader_video_file_chunk': h,
                                                          'access_token': page_token}, timeout=180)
    return str(r['id'])


def _fb_version(eid: str) -> str | None:
    """04.12 «Facebook: обложка первым кадром» (fx_fb_intro): сервер монтажа делает out/final_fb.mp4 — обложка первой секундой,
    дальше ролик без пережатия (2–4 минуты на 25-минутный выпуск). Не вышло — None, грузим обычный ролик."""
    try:
        r = httpx.post(config.WORKER_URL + '/fb_version', json={'episode_id': eid, 'seconds': 1.0},
                       headers={'X-Worker-Key': config.WORKER_KEY}, timeout=1800)
        if r.status_code != 200:
            raise MetaError(f'сервер монтажа ответил {r.status_code}')
    except (httpx.HTTPError, MetaError) as e:
        log.warning('Facebook: версия с обложкой первым кадром не вышла (%s) — гружу обычный ролик', e)
        return None
    root = os.path.realpath(config.MEDIA_DIR)
    p = os.path.realpath(os.path.join(root, eid, 'out', 'final_fb.mp4'))
    return p if p.startswith(root + os.sep) and os.path.isfile(p) else None


def _fb_publish(eid: str, title: str, description: str, ws: str, did: str | None = None) -> dict:
    did = did or ep_dir(eid)   # страница направления выпуска; своей нет — не публикуем (чужую не берём). did — короткие новости (19.12): страница старшего направления
    fb = conn('facebook', did, ws)
    page = next((p for p in fb.get('pages') or [] if p['id'] == fb.get('page_id')), None)
    if not page:
        return {'ok': False, 'error': f'у направления «{_dname(did, ws)}» Facebook не подключён — Студия → Подключения'}
    path = _final_path(eid)
    if not path:
        return {'ok': False, 'error': 'нет файла выпуска на сервере (уже убран?)'}
    token = vault.unseal(page['enc']) or ''
    from . import telegram
    d = db.q1("SELECT upper(COALESCE(to_jsonb(d)->>'fx_fb_thumb', 'TRUE')) AS flag, upper(COALESCE(to_jsonb(d)->>'fx_fb_intro', 'TRUE')) AS intro "
              "FROM studio_directions d WHERE d.workspace_id = %s AND d.id = %s", (ws, did)) or {}
    from . import services
    tall = services.is_vertical(eid, ws)   # 22.12 (задача 74): обложка 1280×720 в ролике 9:16 — секунда с чёрными полями; у коротких своя заставка
    thumb = (telegram._out(eid, 'cover.jpg') or '') if d.get('flag', 'TRUE') == 'TRUE' and not tall else ''
    if d.get('intro', 'TRUE') == 'TRUE' and not tall and telegram._out(eid, 'cover.jpg'):
        path = _fb_version(eid) or path   # обложка первой секундой — Facebook берёт превью с первого кадра
    try:
        try:
            vid = _fb_chunked(page['id'], token, path, title, description, thumb)
        except _StartRejected as e1:
            user_token = vault.unseal(fb['user_enc']) if fb.get('user_enc') else None
            app_id = (db.get_setting(APP_KEY['facebook'], {}, ws) or {}).get('app_id')
            if not user_token or not app_id:
                raise
            log.warning('Facebook: загрузка частями не принята (%s) — пробую второй способ', e1)
            try:
                vid = _fb_resumable(app_id, user_token, page['id'], token, path, title, description)
            except MetaError as e2:
                if str(e2).startswith(BLOCKED):  # приложение заблокировано — это и есть причина, первая ошибка лишь её следствие
                    raise e2
                raise MetaError(f'{e1}; второй способ: {e2}')
    except MetaError as e:
        return {'ok': False, 'error': str(e)}
    return {'ok': True, 'id': vid, 'url': f"https://www.facebook.com/{page['id']}/videos/{vid}"}


def _threads_post(th: dict, token: str, text: str, link: str = '', reply_to: str = '', image: str = '') -> str:
    """Один пост Threads. link — карточка-ссылка (только у текстового поста); image — адрес картинки: тогда пост с картинкой,
    ссылку кладём в текст (у поста с картинкой карточки-ссылки не бывает)."""
    q = {'media_type': 'IMAGE', 'image_url': image, 'text': text, 'access_token': token} if image \
        else {'media_type': 'TEXT', 'text': text, 'access_token': token}
    if link and not image:
        q['link_attachment'] = link
    if reply_to:
        q['reply_to_id'] = reply_to
    c = _call('POST', THREADS + f"/v1.0/{th['user_id']}/threads", data=q)
    tries = 5 if image else 3   # картинку Threads сначала скачивает — ждём дольше
    for n in range(tries):  # контейнеру нужно мгновение, прежде чем его можно опубликовать
        time.sleep(3 * (n + 1))
        try:
            return str(_call('POST', THREADS + f"/v1.0/{th['user_id']}/threads_publish", data={'creation_id': c['id'], 'access_token': token})['id'])
        except MetaError:
            if n == tries - 1:
                raise
    raise MetaError('Threads не опубликовал пост')


def _with_link(text: str, link: str, limit: int = 500) -> str:
    """Текст поста + ссылка строкой в конце; не влезает в 500 знаков — укорачиваем текст, ссылку оставляем."""
    if not link:
        return text[:limit]
    tail = '\n\n▶️ ' + link
    room = limit - len(tail)
    body = text if len(text) <= room else text[:max(0, room - 1)].rstrip() + '…'
    return body + tail


_LINK_ERR = re.compile(r'lien|link|ссылк|enlace|collegament|verknüpf', re.I)   # Meta пишет ошибку на языке аккаунта


def _threads_publish(posts: list, link: str, ws: str, done: list | None = None, did: str = MAIN_DIR, image: str = '',
                     link_last: bool = False) -> dict:
    """Цепочка: первый пост — со ссылкой на видео, каждый следующий — ответом на предыдущий.
    done — посты, которые уже вышли: повтор продолжает с места, вышедшее второй раз не идёт.
    image — обложка выпуска: первый пост выходит картинкой, ссылка — текстом (когда ссылка не на YouTube: карточка Facebook
    в Threads выходит без картинки — 04.12 так и было).
    link_last (18.12, «Threads: цепляющая цепочка»): ссылка на видео — в последнем посте, первый — только картинка и крючок."""
    th = conn('threads', did, ws)   # аккаунт направления выпуска; своего нет — не публикуем
    token = vault.unseal(th.get('enc')) if th.get('enc') else None
    if not token:
        return {'ok': False, 'error': f'у направления «{_dname(did, ws)}» Threads не подключён — Студия → Подключения', 'chain': list(done or [])}
    chain, err = list(done or []), ''
    try:
        for i in range(len(chain), len(posts)):
            lk = link if i == ((len(posts) - 1) if link_last else 0) else ''
            if i == 0 and image:
                try:
                    chain.append(_threads_post(th, token, _with_link(posts[0], lk), '', '', image))
                    continue
                except MetaError as e:   # картинку Threads не взял — как раньше, текст с карточкой-ссылкой
                    log.warning('Threads: пост с обложкой не вышел (%s) — публикую текстом со ссылкой', e)
            try:
                chain.append(_threads_post(th, token, posts[i], lk, chain[-1] if chain else ''))
            except MetaError as e:
                if not lk or not _LINK_ERR.search(str(e)):
                    raise
                # Threads не принял ссылку-карточку (30.11: видео в Facebook, только что загруженное) — ставим её текстом, если влезает
                log.warning('Threads: ссылка-карточка не принята (%s) — ставлю ссылку текстом', e)
                txt = posts[i] + ('\n' + lk if len(posts[i]) + 1 + len(lk) <= 500 else '')
                chain.append(_threads_post(th, token, txt, '', chain[-1] if chain else ''))
    except MetaError as e:
        err = str(e)
    if not chain:
        return {'ok': False, 'error': err or 'не опубликовано', 'chain': []}
    url = ''
    if not done:
        try:
            url = _call('GET', THREADS + f'/v1.0/{chain[0]}', {'fields': 'permalink', 'access_token': token}).get('permalink') or ''
        except MetaError:
            pass
    out = {'ok': len(chain) >= len(posts), 'id': chain[0], 'url': url, 'chain': chain}
    if not out['ok']:
        need = ' — для цепочки нужно разрешение threads_manage_replies: Meta → «Доступ к Threads API» → «Настроить» → «+ Добавить», ' \
               'потом в Студии «Переподключить» Threads' if re.search(r'permission|разреш|\(10\)|#10', err, re.I) else ''
        out['error'] = f'вышло {len(chain)} из {len(posts)} постов цепочки: {err}{need}'
    return out


def _ig_publish(eid: str, ep: dict, ws: str) -> dict:
    """Шортсы выпуска → Reels в Instagram направления. Видео Instagram скачивает сам по ссылке медиасервера.
    Уже вышедшие (meta.ig_reels) второй раз не идут. Своего Instagram у направления нет — не публикуем."""
    did = ep.get('direction_id') or MAIN_DIR
    ig = conn('instagram', did, ws)
    token = vault.unseal(ig.get('enc')) if ig.get('enc') else None
    if not token:
        return {'ok': False, 'error': f'у направления «{_dname(did, ws)}» Instagram не подключён — Студия → Подключения'}
    host = ig_host(ig)
    meta = ep.get('meta') or {}
    final = str(meta.get('final_url') or '')
    shorts = [x for x in (meta.get('shorts') or []) if isinstance(x, dict) and x.get('name')]
    if not final.endswith('/final.mp4') or not shorts:
        return {'ok': False, 'error': 'у выпуска нет шортсов для Reels'}
    base = final[:-len('final.mp4')]
    pub = meta.get('pub') if isinstance(meta.get('pub'), dict) else {}
    done = dict(meta.get('ig_reels') or {})
    err, urls = '', []
    for sh in shorts:
        name = ''.join(ch for ch in str(sh['name']) if ch.isalnum() or ch in '-_')
        if name in done:
            continue
        ps = (pub.get('shorts') or {}).get(sh['name']) or {}
        tags = ' '.join(t if str(t).startswith('#') else '#' + str(t) for t in (ps.get('hashtags') or []) if str(t).strip())
        caption = '\n\n'.join(x for x in (str(ps.get('title') or sh.get('title') or ''), str(ps.get('description') or ''), tags) if x.strip())[:2100]
        try:
            c = _call('POST', host + f"/{ig['user_id']}/media",
                      data={'media_type': 'REELS', 'video_url': base + name + '.mp4', 'caption': caption, 'share_to_feed': 'true', 'access_token': token}, timeout=60)
            for _ in range(36):   # Instagram скачивает и обрабатывает видео — ждём до 6 минут
                time.sleep(10)
                st = _call('GET', host + f"/{c['id']}", {'fields': 'status_code,status', 'access_token': token})
                if st.get('status_code') == 'FINISHED':
                    break
                if st.get('status_code') in ('ERROR', 'EXPIRED'):
                    raise MetaError('Instagram не принял видео: ' + clean(str(st.get('status') or st.get('status_code')))[:200])
            else:
                raise MetaError('Instagram слишком долго обрабатывает видео — нажми «Опубликовать» ещё раз позже')
            mid = str(_call('POST', host + f"/{ig['user_id']}/media_publish", data={'creation_id': c['id'], 'access_token': token})['id'])
            url = ''
            try:
                url = _call('GET', host + f'/{mid}', {'fields': 'permalink', 'access_token': token}).get('permalink') or ''
            except MetaError:
                pass
            done[name] = {'id': mid, 'url': url}
            urls.append(url)
        except MetaError as e:
            err = str(e)
            break
    out = {'ok': not err and len(done) >= len(shorts), 'reels': done, 'url': next((v['url'] for v in done.values() if v.get('url')), '')}
    if err:
        out['error'] = f'вышло {len(done)} из {len(shorts)} Reels: {err}'
    return out


def _cover_url(eid: str, meta: dict) -> str:
    """Открытый адрес обложки выпуска на медиасервере (рядом с final.mp4), если она нарисована; иначе пусто."""
    from . import telegram
    final = str(meta.get('final_url') or '')
    if not final.endswith('/final.mp4') or not telegram._out(eid, 'cover.jpg'):
        return ''
    return final[:-len('final.mp4')] + 'cover.jpg'


def publish(eid: str, ws: str = config.WORKSPACE) -> dict:
    ep = db.q1('SELECT id, direction_id, script, meta, youtube_id, mode FROM k_episodes WHERE id = %s', (eid,))
    if not ep:
        raise LookupError('Нет такого выпуска')
    if ep.get('mode') == 'arec':      # 02.01 (задача 102): ролик «Автоматизации» — сам файл на каждую площадку, со своим текстом
        from . import avto
        return avto.publish(eid, targets(eid, ws), ws)
    d = db.q1('SELECT name, publish_facebook, publish_threads, publish_youtube, youtube_privacy, '
              "COALESCE(to_jsonb(studio_directions)->>'fx_threads_hook', 'FALSE') AS fx_threads_hook "
              'FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, ep['direction_id'])) or {}
    meta = ep.get('meta') or {}
    tg = targets(eid, ws)
    title, description, posts = _texts(ep)
    patch, out = {}, {}
    if 'facebook' in tg:
        if meta.get('fb_video_id'):
            out['facebook'] = {'ok': True, 'id': meta['fb_video_id'], 'url': meta.get('fb_url') or '', 'again': True}
        else:
            out['facebook'] = r = _fb_publish(eid, title, description, ws)
            if r['ok']:
                patch.update(fb_video_id=r['id'], fb_url=r['url'])
    if 'threads' in tg:
        chain = list(meta.get('threads_chain') or ([meta['threads_post_id']] if meta.get('threads_post_id') else []))
        total = int(meta.get('threads_total') or len(chain))
        if chain and len(chain) >= total:
            out['threads'] = {'ok': True, 'id': chain[0], 'url': meta.get('threads_url') or '', 'again': True}
        else:
            # ссылка — туда, где выпуск открыт для всех: YouTube (загружен открытым или открыт потом вручную), иначе Facebook
            from . import telegram
            link, image, yt, priv = '', '', ep.get('youtube_id'), d.get('youtube_privacy') or ''
            if yt and not chain and not telegram.yt_is_open(yt, priv):
                # 04.12: видео только что загружено, YouTube его ещё обрабатывает и «открытым» не отдаёт — Threads ушёл со ссылкой
                # на Facebook, без обложки. Ждём до 6 минут: откроется — будет карточка YouTube с обложкой, как 03.12
                for _ in range(12):
                    time.sleep(30)
                    if telegram.yt_is_open(yt, priv, fresh=True):
                        break
            if yt and telegram.yt_is_open(yt, priv):
                link = 'https://youtu.be/' + yt
            else:
                link = patch.get('fb_url') or meta.get('fb_url') or ''
                image = _cover_url(eid, meta)   # карточка не на YouTube — обложку ставим картинкой
            # 18.12 «Threads: цепляющая цепочка» (fx_threads_hook): первый пост — всегда обложка картинкой и крючок, ссылка — в последнем
            hook = str(d.get('fx_threads_hook') or 'FALSE').upper() == 'TRUE'
            if hook:
                image = _cover_url(eid, meta)
            out['threads'] = r = _threads_publish(posts, link, ws, chain, ep.get('direction_id') or MAIN_DIR, image, link_last=hook)
            if r.get('chain'):
                patch.update(threads_post_id=r['chain'][0], threads_chain=r['chain'], threads_total=max(len(posts), len(r['chain'])),
                             threads_url=r.get('url') or meta.get('threads_url') or '')
    if 'instagram' in tg:  # Reels из шортсов; после Facebook и Threads — их ссылки не ждут Instagram
        r = _ig_publish(eid, ep, ws)
        if r.get('ok') and r.get('reels') == (meta.get('ig_reels') or {}):
            r['again'] = True   # всё уже вышло раньше — в итоге не повторяем
        if r.get('reels') and r['reels'] != (meta.get('ig_reels') or {}):
            patch.update(ig_reels=r['reels'], ig_url=r.get('url') or meta.get('ig_url') or '')
        out['instagram'] = r
    if out:
        soc = {k: {'ok': v['ok'], 'url': v.get('url') or '', 'error': v.get('error') or '', 'at': _now().isoformat()} for k, v in out.items()}
        # social сливаем с тем, что уже записано (другие площадки и Telegram пишут туда сами), а не затираем
        db.x("UPDATE k_episodes SET meta = jsonb_set(COALESCE(meta, '{}'::jsonb) || %s::jsonb, '{social}', COALESCE(meta->'social', '{}'::jsonb) || %s::jsonb), "
             "updated_at = now() WHERE id = %s", (json.dumps(patch), json.dumps(soc), eid))
    if 'telegram' in tg:  # после Facebook: в посте может понадобиться ссылка на видео там
        from . import telegram
        try:
            out['telegram'] = telegram.publish_post(eid, ws, 'auto', quiet=True)
        except (telegram.TgError, LookupError) as e:
            out['telegram'] = {'ok': False, 'error': str(e)}
    lines = []
    for k, label in (('facebook', '📘 Facebook'), ('threads', '🧵 Threads'), ('instagram', '📸 Instagram'), ('telegram', '✈️ Telegram')):
        r = out.get(k)
        if not r or r.get('again'):
            continue
        if r['ok']:
            lines.append(f"{label}: опубликовано {r.get('url') or ''}".rstrip())
        elif r.get('chain'):  # цепочка Threads вышла не вся
            lines.append(f"{label}: {r['error']} {r.get('url') or ''}".rstrip())
        else:
            lines.append(f"{label}: не вышло — {r['error']}")
    if lines:
        db.notify(f'🚀 {title}\n' + '\n'.join(lines), 'meta', ws)
    return out


# ---------- очередь: К6 ставит, Студия публикует в фоне ----------
_wake = threading.Event()
MAX_TRIES = 3


def flag_targets(eid: str, ws: str = config.WORKSPACE) -> list:
    """Куда публикует направление выпуска («Направления» → Публикация)."""
    ep = db.q1('SELECT direction_id FROM k_episodes WHERE id = %s', (eid,))
    if not ep:
        raise LookupError('Нет такого выпуска')
    d = db.q1("SELECT publish_facebook, publish_threads, publish_telegram, coalesce(to_jsonb(studio_directions)->>'publish_instagram', 'FALSE') AS publish_instagram "
              'FROM studio_directions WHERE workspace_id = %s AND id = %s',
              (ws, ep['direction_id'])) or {}
    return [k for k in SOCIAL if d.get('publish_' + k) == 'TRUE']


def targets(eid: str, ws: str = config.WORKSPACE) -> list:
    """Куда публикуем сейчас: что заказали кнопкой на странице выпуска, иначе — как в направлении."""
    ep = db.q1("SELECT meta->'social_targets' AS only FROM k_episodes WHERE id = %s", (eid,))
    if not ep:
        raise LookupError('Нет такого выпуска')
    only = ep.get('only')
    if isinstance(only, list) and only:
        return [k for k in SOCIAL if k in only]
    return flag_targets(eid, ws)


def request_publish(eid: str, ws: str = config.WORKSPACE, only: list | None = None) -> dict:
    """Поставить выпуск в очередь на Facebook и/или Threads. only — кнопка на странице выпуска (площадка, нажатая человеком);
    без only — как в направлении (так зовёт К6 после YouTube). Пока очередь не дошла, заказы складываются. Возвращает сразу."""
    ep = db.q1('SELECT meta FROM k_episodes WHERE id = %s', (eid,))
    if not ep:
        raise LookupError('Нет такого выпуска')
    if only is not None:
        bad = [k for k in only if k not in SOCIAL]
        if bad or not only:
            raise ValueError('Неизвестная площадка')
    want = set(only) if only else set(flag_targets(eid, ws))
    m = ep.get('meta') or {}
    pa = m.get('publish_all') if isinstance(m.get('publish_all'), dict) else {}
    if only is None and isinstance(pa.get('targets'), list):   # «Опубликовать везде»: после YouTube — все площадки, что нажал человек
        want |= {k for k in pa['targets'] if k in SOCIAL}
    if m.get('social_pending') and isinstance(m.get('social_targets'), list):
        want |= set(m['social_targets'])
    t = [k for k in SOCIAL if k in want]
    if only is None:  # зовёт К6 после YouTube: выпуск уже там — ставим ему обложку (в фоне)
        from . import cover
        cover.after_youtube(eid, ws)
    if t:
        db.x("UPDATE k_episodes SET meta = COALESCE(meta, '{}'::jsonb) || jsonb_build_object('social_pending', true, 'social_tries', 0, "
             "'social_requested_at', now()::text, 'social_targets', %s::jsonb) WHERE id = %s", (json.dumps(t), eid))
        _wake.set()
    return {'ok': True, 'targets': t, 'queued': bool(t)}


# ---------- «Опубликовать везде» (04.12): одна кнопка под видео вместо четырёх ----------
def all_targets(eid: str, ws: str = config.WORKSPACE) -> list:
    """Куда опубликует «Опубликовать везде», кроме YouTube: всё, что подключено у направления выпуска (Facebook, Threads,
    Instagram — Reels из шортсов, Telegram-канал), по порядку очереди."""
    from . import telegram
    did = ep_dir(eid)
    st = status(ws, did)
    on = {k for k in KINDS if st[k]['connected']}
    if telegram.status(ws, did).get('connected'):
        on.add('telegram')
    return [k for k in SOCIAL if k in on]


def _done(k: str, m: dict) -> bool:
    if k == 'facebook':
        return bool(m.get('fb_video_id'))
    if k == 'threads':
        ch = m.get('threads_chain') or []
        return bool(ch) and len(ch) >= int(m.get('threads_total') or len(ch))
    if k == 'instagram':
        return bool(m.get('ig_reels')) and len(m['ig_reels']) >= len([x for x in (m.get('shorts') or []) if isinstance(x, dict)])
    if k == 'telegram':
        return bool((m.get('tg_post') or {}).get('message_id'))
    return False


def _yt_on(eid: str, ws: str) -> bool:
    """YouTube включён у направления выпуска («Направления» → Публикация → YouTube). Выключен — «везде» без YouTube
    (у «Автоматизации» своего канала пока нет — чужой канал не трогаем)."""
    d = db.q1('SELECT publish_youtube FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, ep_dir(eid))) or {}
    return str(d.get('publish_youtube') or '').upper() == 'TRUE'


def all_view(r: dict, ws: str = config.WORKSPACE) -> dict:
    """Для кнопки под видео: куда пойдёт, что ещё не вышло, идёт ли публикация сейчас."""
    m = r.get('meta') or {}
    try:
        targets = all_targets(r['id'], ws)
    except Exception as e:  # noqa — подключения не прочитались: кнопка всё равно опубликует YouTube
        log.warning('«Опубликовать везде»: подключения направления не прочитались: %s', e)
        targets = []
    yt = _yt_on(r['id'], ws)
    left = ([] if r.get('youtube_id') or not yt else ['youtube']) + [k for k in targets if not _done(k, m)]
    busy = r.get('status') in ('publish_requested', 'publishing') or bool(m.get('social_pending'))
    return {'targets': (['youtube'] if yt else []) + targets, 'left': left, 'busy': busy}


def publish_all(eid: str, ws: str = config.WORKSPACE, actor: str = 'owner') -> dict:
    """«Опубликовать везде»: YouTube (через К6), после него — Facebook, Threads, Instagram, Telegram (очередь, по порядку).
    Выпуск уже на YouTube — сразу остальное. Уже вышедшее второй раз не идёт."""
    r = db.q1('SELECT id, status, youtube_id, meta FROM k_episodes WHERE id = %s', (eid,))
    if not r:
        raise LookupError('Нет такого выпуска')
    if not (r.get('meta') or {}).get('final_url'):
        raise ValueError('Сначала нужен готовый выпуск — кнопка заработает после монтажа')
    from . import services
    if services.is_vertical(eid, ws):   # 22.12 (задача 74): короткий — своя очередь КН4 (YouTube Shorts, Facebook, Telegram), не К6
        services.episode_action(eid, 'publish', actor)
        return {'ok': True, 'youtube': 'загружается', 'targets': ['facebook', 'telegram']}
    t = all_targets(eid, ws)
    pa = {'at': _now().isoformat(), 'by': actor, 'targets': t}
    db.x("UPDATE k_episodes SET meta = COALESCE(meta, '{}'::jsonb) || jsonb_build_object('publish_all', %s::jsonb) WHERE id = %s",
         (json.dumps(pa), eid))
    if r.get('youtube_id') or not _yt_on(eid, ws):
        q = request_publish(eid, ws, t) if t else {'targets': []}
        return {'ok': True, 'youtube': 'уже там' if r.get('youtube_id') else 'выключен', 'targets': q.get('targets') or []}
    services.episode_action(eid, 'publish', actor)   # YouTube — К6; после загрузки К6 позовёт request_publish, а он возьмёт publish_all
    return {'ok': True, 'youtube': 'загружается', 'targets': t}


# Обложка выпуска — превью видео в Facebook (04.12): только при загрузке (_fb_chunked, поле thumb). Ставить её уже вышедшему видео
# (POST /{video}/thumbnails) пробовали 04.12: Facebook отвечает «ок», но у видео-Reels превью не меняет — в очередь не включаем.


def _run(eid: str) -> None:
    r = db.q1("SELECT COALESCE((meta->>'social_tries')::int, 0) AS n FROM k_episodes WHERE id = %s", (eid,))
    if not r:
        return
    if r['n'] >= MAX_TRIES:  # три раза начинали и не закончили (Студию перезапускали посреди загрузки) — больше не пробуем
        ep = db.q1('SELECT meta FROM k_episodes WHERE id = %s', (eid,)) or {}
        m = ep.get('meta') or {}
        done = {'facebook': m.get('fb_video_id'), 'threads': m.get('threads_post_id'), 'instagram': m.get('ig_reels'), 'telegram': (m.get('tg_post') or {}).get('message_id')}
        soc = dict(m.get('social') or {})
        for k in targets(eid):
            if not done[k]:
                soc[k] = {'ok': False, 'url': '', 'error': f'загрузка прерывалась {MAX_TRIES} раза', 'at': _now().isoformat()}
        db.x("UPDATE k_episodes SET meta = meta || jsonb_build_object('social_pending', false, 'social', %s::jsonb) WHERE id = %s", (json.dumps(soc), eid))
        db.notify(f'⚠️ Соцсети: выпуск {eid} не получилось опубликовать за {MAX_TRIES} попытки. '
                  'Открой его в Студии → «Выпуски» → «Публикация» и нажми кнопку у площадки.', 'meta')
        return
    db.x("UPDATE k_episodes SET meta = meta || jsonb_build_object('social_tries', %s::int) WHERE id = %s", (r['n'] + 1, eid))
    asked = (db.q1("SELECT COALESCE(meta->>'social_requested_at', '') AS at FROM k_episodes WHERE id = %s", (eid,)) or {}).get('at') or ''
    try:
        publish(eid)
    finally:
        # снимаем «в очереди», только если за время публикации не пришёл новый заказ (03.12: Алекс нажал Facebook, через 2 минуты
        # К6 после YouTube заказал Facebook + Threads — и Threads потерялся). Пришёл — очередь запустит ещё раз: вышедшее не повторится
        db.x("UPDATE k_episodes SET meta = meta || '{\"social_pending\": false}'::jsonb "
             "WHERE id = %s AND COALESCE(meta->>'social_requested_at', '') = %s", (eid, asked))


def queue_loop() -> None:
    time.sleep(15)
    while True:
        try:
            for r in db.q("SELECT id FROM k_episodes WHERE meta->>'social_pending' = 'true' ORDER BY updated_at LIMIT 5"):
                try:
                    _run(r['id'])
                except Exception as e:  # одна поломка не останавливает очередь
                    log.exception('Facebook/Threads: выпуск %s: %s', r['id'], e)
                    db.notify(f'⚠️ Facebook/Threads: выпуск {r["id"]} — ошибка Студии: {str(e)[:200]}', 'meta')
        except Exception as e:
            log.warning('очередь Facebook/Threads: %s', e)
        try:   # 04.12: пост в Telegram не ушёл из-за сети — повторяем сами (telegram.retry_failed)
            from . import telegram
            telegram.retry_failed()
        except Exception as e:
            log.warning('повтор постов Telegram: %s', e)
        try:   # 30.12 (задача 101): шортс, который Алекс открыл на YouTube, — ещё на Facebook и в Threads
            from . import shortsout
            shortsout.tick()
        except Exception as e:
            log.warning('открытые шортсы на Facebook и в Threads: %s', e)
        _wake.wait(60)
        _wake.clear()
