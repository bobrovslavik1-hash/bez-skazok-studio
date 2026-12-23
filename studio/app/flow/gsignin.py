"""Вход в Google из самой Студии (23.12, задача 80): YouTube, отчёты YouTube, Диск.

Раньше умерший вход чинили в n8n («Sign in with Google») и переносили заново. Теперь: Студия → «Процессы» → вход → «Войти заново». Окно
показывает Google, пароль вводят у него; к нам возвращается разовый код, его меняем на долгий ключ и кладём туда же, где лежал прежний.

Прежний вход заменяем, только когда всё сошлось, иначе он остаётся как был:
  • окно открывали мы и тот же человек (подпись state, 15 минут);
  • Google дал все права, что нужны процессам (в его окне можно снять галочку);
  • это тот же канал. На телефоне Алекса два аккаунта Google и два канала; войди не тем — выпуск новостей ушёл бы в «Автоматизацию». Узнаём
    по последним вышедшим роликам: чьи они, спрашиваем у самого YouTube новым доступом. Диск — видна ли наша папка копий.

Адрес возврата (<Студия>/oauth/google/callback) один раз вписывают в клиент OAuth в Google Cloud — у каждого клиента свой список; экран показывает,
в какой проект и какой клиент. Прежний адрес n8n там остаётся: оба входа живут рядом, новый долгий ключ старого не отменяет."""
import datetime as dt
import hashlib
import hmac
import secrets
import time
import urllib.parse

import httpx

from .. import config, db
from . import logins

AUTH_URL = 'https://accounts.google.com/o/oauth2/v2/auth'
API = 'https://www.googleapis.com'
ANALYTICS = 'https://youtubeanalytics.googleapis.com/v2/reports'
CALLBACK = '/oauth/google/callback'
LIVE_S = 900                       # окно входа действует 15 минут
KNOWN = 'flow:google_clients'      # клиенты OAuth, через которые уже входили отсюда: адрес возврата у них вписан
A = 'https://www.googleapis.com/auth/'
# те же права, что просит n8n 2.49.5 у входа этого вида (n8n-nodes-base, *OAuth2Api.credentials.js); у «Google OAuth2 API» права вписаны в самом входе
SCOPES = {'youTubeOAuth2Api': [A + x for x in ('youtube', 'youtubepartner', 'youtube.force-ssl', 'youtube.upload', 'youtubepartner-channel-audit')],
          'googleSheetsOAuth2Api': [A + x for x in ('drive.file', 'spreadsheets', 'drive.metadata')],
          'googleDriveOAuth2Api': [A + x for x in ('drive', 'drive.appdata', 'drive.photos.readonly')]}
REPORTS = {'u3FOMw4FYXvhjofe': 'Ayp26tMcBVjCtBBM', 'D2InnPkqk5X2ZxqW': 'RrI6NYu65WD1L8nw'}   # вход «отчёты» → вход YouTube того же канала
NEWS_FLOW, NEWS_DIR = 'C8kXFSVvCkAlO0lt', 'news'   # К6: вход его узла YouTube — канал новостей


class SignError(logins.Unsure):
    pass


# ---------- что просить и куда возвращаться ----------
def scopes(kind: str, c: dict) -> list:
    own = str(c.get('enabledScopes') or '') if c.get('customScopes') else '' if kind in SCOPES else str(c.get('scope') or '')
    if own.startswith('='):                                    # выражение n8n, а не список
        own = ''
    return own.split() or SCOPES.get(kind) or str((c.get('oauthTokenData') or {}).get('scope') or '').split()


def _client(cid: str) -> tuple:
    r = logins._row(cid)
    if not r or r.get('type') not in logins.GOOGLE:
        raise SignError('Такого входа Google в Студии нет: сначала «Перенести входы из n8n»')
    c = logins.get(cid, r['type'], r.get('name') or '')
    if not c.get('clientId') or not c.get('clientSecret'):
        raise SignError('Во входе нет клиента Google (Client ID и Client Secret) — перенеси входы из n8n заново')
    return r, c


def _sign(payload: str) -> str:
    return hmac.new(b'flow-google:' + config.SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()[:32]


def _state(cid: str, who: str) -> str:
    p = f"{cid}.{int(time.time())}.{secrets.token_urlsafe(9)}.{hashlib.sha256(who.encode()).hexdigest()[:12]}"
    return p + '.' + _sign(p)


def _open_state(state: str, who: str) -> str:
    x = str(state or '').split('.')
    if len(x) != 5 or not hmac.compare_digest(_sign('.'.join(x[:4])).encode(), x[4].encode()) or time.time() - int(x[1]) > LIVE_S or x[3] != hashlib.sha256(who.encode()).hexdigest()[:12]:
        raise SignError('Окно входа устарело — нажми «Войти заново» ещё раз')
    return x[0]


def start(cid: str, base: str, who: str) -> dict:
    """Ссылка на окно Google и что один раз вписать в Google Cloud."""
    r, c = _client(cid)
    client = str(c['clientId'])
    q = {'client_id': client, 'redirect_uri': base + CALLBACK, 'response_type': 'code', 'scope': ' '.join(scopes(r['type'], c)), 'access_type': 'offline', 'prompt': 'consent',
         'state': _state(cid, who)}
    num = client.split('-')[0]
    return {'url': AUTH_URL + '?' + urllib.parse.urlencode(q), 'redirect_uri': base + CALLBACK, 'client': client.split('.apps.')[0], 'known': client in (db.get_setting(KNOWN, []) or []),
            'console': 'https://console.cloud.google.com/auth/clients' + (f'?project={num}' if num.isdigit() else ''), 'name': r.get('name') or ''}


# ---------- тот ли это канал ----------
def _get(url: str, tok: str, params: dict) -> tuple:
    """(код ответа, тело). Google не ответил — просим повторить: без проверки канала вход не заменяем."""
    for n in range(3):
        try:
            r = httpx.get(url, params=params, headers={'Authorization': 'Bearer ' + tok}, timeout=20)
        except httpx.HTTPError:
            r = None
        if r is not None and r.status_code < 500 and r.status_code != 429:
            try:
                return r.status_code, r.json()
            except ValueError:
                return r.status_code, {}
        if n < 2:
            time.sleep(1.5 * (n + 1))
    raise SignError('Google не ответил на проверку канала — попробуй ещё раз через минуту')


def _why(d: dict) -> str:
    e = d.get('error') if isinstance(d, dict) else None
    return str((e or {}).get('message') if isinstance(e, dict) else e or '')[:200]


def _news_login() -> str:
    from . import runs
    f = runs.flows().get(NEWS_FLOW)
    return next((str(n['credentials']['youTubeOAuth2Api']['id']) for n in (f.nodes.values() if f else ()) if n['type'].endswith('.youTube') and (n.get('credentials') or {}).get('youTubeOAuth2Api')), '')


def videos(cid: str) -> list:
    """Последние ролики, что вышли через этот вход (у входа «отчёты» — через вход YouTube того же канала)."""
    yt = REPORTS.get(cid, cid)
    if not db.table_exists('k_episodes'):
        return []
    dirs = [r['id'] for r in db.q('SELECT id FROM studio_directions WHERE yt_credential_id = %s', (yt,))] + ([NEWS_DIR] if yt == _news_login() else [])
    return [r['youtube_id'] for r in db.q("SELECT youtube_id FROM k_episodes WHERE direction_id = ANY(%s) AND coalesce(youtube_id, '') <> '' ORDER BY updated_at DESC LIMIT 15", (dirs,))]


def _youtube(cid: str, tok: str) -> str:
    code, d = _get(API + '/youtube/v3/channels', tok, {'part': 'snippet', 'mine': 'true', 'maxResults': 5})
    if code != 200:
        raise SignError(f'YouTube не показал канал этого аккаунта: {_why(d) or code}')
    if not d.get('items'):
        raise SignError('У этого аккаунта Google нет канала YouTube. Войди тем, где канал')
    ch = d['items'][0]
    title, ids = str((ch.get('snippet') or {}).get('title') or ch['id']), videos(cid)
    if ids:
        code, d = _get(API + '/youtube/v3/videos', tok, {'part': 'snippet', 'id': ','.join(ids), 'maxResults': 50})
        if code != 200:
            raise SignError(f'YouTube не дал сверить канал: {_why(d) or code}')
        if ch['id'] not in {(v.get('snippet') or {}).get('channelId') for v in d.get('items') or []}:
            raise SignError(f'Это другой канал — «{title}»: последних выпусков этого входа на нём нет. Прежний вход не тронут. Нажми «Войти заново» и выбери аккаунт с нужным каналом')
    return f'канал «{title}»'


def _reports(cid: str, tok: str) -> str:
    ids, day = videos(cid), dt.date.today()
    if not ids:
        return 'отчёты YouTube'
    code, d = _get(ANALYTICS, tok, {'ids': 'channel==MINE', 'startDate': str(day - dt.timedelta(days=180)), 'endDate': str(day), 'metrics': 'views', 'dimensions': 'video',
                                    'filters': 'video==' + ','.join(ids), 'sort': '-views', 'maxResults': 200})
    if code == 403 and ('has not been used' in _why(d) or 'disabled' in _why(d)):    # в этом проекте Google Cloud не включён Analytics API — спросить нечем
        return 'отчёты YouTube, канал проверить не вышло'
    if code != 200:
        raise SignError(f'YouTube не дал сверить канал отчётов: {_why(d) or code}')
    if not any((r[1] if len(r) > 1 else 0) for r in d.get('rows') or []):
        raise SignError('Это другой канал: просмотров последних выпусков у него нет. Прежний вход не тронут. Нажми «Войти заново» и выбери аккаунт с нужным каналом')
    return 'отчёты YouTube, канал тот же'


def _drive(cid: str, tok: str) -> str:
    code, d = _get(API + '/drive/v3/about', tok, {'fields': 'user(emailAddress)'})
    if code != 200:
        raise SignError(f'Диск не ответил: {_why(d) or code}')
    mail = str((d.get('user') or {}).get('emailAddress') or '')
    folder = (db.get_setting('gdrive:copies', {}) or {}).get('folder_id')
    if folder:
        code, d = _get(f'{API}/drive/v3/files/{urllib.parse.quote(str(folder))}', tok, {'fields': 'id'})
        if code != 200:
            raise SignError(f'На Диске {mail or "этого аккаунта"} нет папки с нашими копиями — это другой аккаунт. Прежний вход не тронут')
    return f'Диск {mail}'.strip()


def whose(cid: str, kind: str, tok: str) -> str:
    """Чей это вход, словами для человека. Чужой канал или аккаунт — SignError."""
    return {'youTubeOAuth2Api': _youtube, 'googleOAuth2Api': _reports}.get(kind, _drive)(cid, tok)


# ---------- вернулись из окна Google ----------
def finish(code: str, state: str, base: str, who: str) -> str:
    cid = _open_state(state, who)
    r, c = _client(cid)
    kind, old = r['type'], c.get('oauthTokenData') or {}
    try:
        a = httpx.post(logins.TOKEN_URL, timeout=30, data={'grant_type': 'authorization_code', 'code': code, 'client_id': c['clientId'], 'client_secret': c['clientSecret'],
                                                          'redirect_uri': base + CALLBACK})
        d = a.json()
    except (httpx.HTTPError, ValueError) as e:
        raise SignError(f'Google не ответил ({e.__class__.__name__}) — попробуй ещё раз')
    if a.status_code != 200 or not d.get('access_token'):
        raise SignError('Google не принял вход: ' + str(d.get('error_description') or d.get('error') or a.status_code)[:200])
    if not d.get('refresh_token'):
        raise SignError('Google не дал долгий ключ — нажми «Войти заново» ещё раз')
    want, had, got = scopes(kind, c), set(str(old.get('scope') or '').split()), set(str(d.get('scope') or '').split())
    lost = [s for s in want if s not in got and (not had or s in had)]      # чего не было и у прежнего входа, того не требуем
    if got and lost:
        raise SignError('В окне Google сняты галочки, а без них процессы не работают. Нажми «Войти заново» и оставь все галочки')
    owner = whose(cid, kind, d['access_token'])
    data = {k: v for k, v in c.items() if not k.startswith('_')}
    data['oauthTokenData'] = dict(old, **{k: d[k] for k in ('access_token', 'refresh_token', 'scope', 'token_type', 'expires_in') if d.get(k) is not None})
    logins.put(cid, r.get('name') or '', kind, data, who, here=True, owner=owner)
    logins.mark(cid, 'ok')
    db.set_setting(KNOWN, sorted({*(db.get_setting(KNOWN, []) or []), str(c['clientId'])}))
    db.audit(who, 'flow_google_login', {'login': r.get('name'), 'owner': owner})
    return f'Вход «{r.get("name")}» работает: {owner}'
