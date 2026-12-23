"""Вход в Google из самой Студии (23.12, задача 80; studio/app/flow/gsignin.py) — на Postgres, Google подставной.
- ссылка на окно Google: те же права, что просит n8n, долгий ключ, наш адрес возврата; секрет клиента наружу не выходит;
- вход заменяется, только если это тот же канал (YouTube — по последним роликам, отчёты — по их просмотрам, Диск — по папке копий), права все и окно
  открывал тот же человек; иначе прежний вход цел;
- Google закрыл вход посреди работы — одно сообщение в Telegram, а не каждый час; Google просто молчит — вход не помечается умершим;
- перенос из n8n не затирает вход, сделанный в Студии; адрес возврата не мешает входу Facebook.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=ci_gsign python3 studio/tests/google_signin_check.py"""
import json
import os
import sys
import threading
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
os.environ.update(STUDIO_SECRET='test-secret', STUDIO_PUBLIC_URL='https://studio.example', OWNER_CHAT_ID='1')
import httpx  # noqa: E402

from app import auth, config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'), os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'ci_gsign'))
db.init()
from app.flow import gsignin, logins, runs, store  # noqa: E402
from app.flow.engine import NodeFail  # noqa: E402

store.ensure()
fails = 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)[:900]) if extra != '' and not cond else ''), flush=True)
    fails += 0 if cond else 1


# ---------- подставной Google: аккаунт = код входа ----------
WHO = {'news': {'ch': 'UCnews', 'title': 'Без сказок', 'mail': 'a@x', 'videos': {'n1', 'n2', 'n3'}, 'folder': True},
       'avto': {'ch': 'UCavto', 'title': 'Автоматизация', 'mail': 'b@x', 'videos': {'a1'}},
       'pusto': {'ch': None, 'videos': set(), 'mail': 'c@x'}}
OWNER = {v: w['ch'] for w in WHO.values() for v in w['videos']}
G = {'dead': set(), 'down': False, 'drop_scope': '', 'no_refresh': False, 'api_off': False, 'asked': []}


def reply(code, d):
    return httpx.Response(code, json=d, request=httpx.Request('GET', 'https://google'))


def post(url, data=None, **kw):
    assert url == logins.TOKEN_URL, url
    if G['down']:
        raise httpx.ConnectError('нет связи')
    if data['client_secret'] != 'TOPSEKRET-client':
        return reply(401, {'error': 'invalid_client'})
    if data['grant_type'] == 'refresh_token':
        t = data['refresh_token']
        return reply(400, {'error': 'invalid_grant', 'error_description': 'Token has been expired or revoked.'}) if t in G['dead'] else reply(200, {'access_token': 'ya.' + t.split('.')[1], 'expires_in': 3599})
    assert data['grant_type'] == 'authorization_code' and data['redirect_uri'] == 'https://studio.example/oauth/google/callback', data
    if data['code'] not in WHO:
        return reply(400, {'error': 'invalid_grant', 'error_description': 'Malformed auth code.'})
    G['n'] = G.get('n', 0) + 1
    scope = ' '.join(s for s in G['scope'].split() if not (G['drop_scope'] and s.endswith(G['drop_scope'])))
    return reply(200, {'access_token': f"ya.{data['code']}", 'expires_in': 3599, 'scope': scope, 'token_type': 'Bearer', **({} if G['no_refresh'] else {'refresh_token': f"1//.{data['code']}.TOPSEKRET-new-{G['n']}"})})


def get(url, params=None, headers=None, **kw):
    G['asked'].append(url)
    if G['down']:
        return reply(503, {})
    w = WHO[headers['Authorization'][len('Bearer ya.'):]]
    if url.endswith('/youtube/v3/channels'):
        return reply(200, {'items': [{'id': w['ch'], 'snippet': {'title': w['title']}}] if w['ch'] else []})
    if url.endswith('/youtube/v3/videos'):
        return reply(200, {'items': [{'id': v, 'snippet': {'channelId': OWNER[v]}} for v in params['id'].split(',') if v in OWNER]})
    if url == gsignin.ANALYTICS:
        if G['api_off']:
            return reply(403, {'error': {'message': 'YouTube Analytics API has not been used in project 1 before or it is disabled.'}})
        return reply(200, {'rows': [[v, 7] for v in params['filters'][len('video=='):].split(',') if v in w['videos']]})
    if url.endswith('/drive/v3/about'):
        return reply(200, {'user': {'emailAddress': w['mail']}})
    if '/drive/v3/files/' in url:
        return reply(200, {'id': 'папка'}) if w.get('folder') else reply(404, {'error': {'message': 'File not found'}})
    raise AssertionError(url)


httpx.post, httpx.get = post, get
gsignin.time.sleep = lambda s: None

NEWS, AVTO, REP, DISK = 'Ayp26tMcBVjCtBBM', 'RrI6NYu65WD1L8nw', 'u3FOMw4FYXvhjofe', '8eHANXcCiEzNSHhQ'
need = logins.needed(runs.flows())
check({NEWS, AVTO, REP, DISK} <= set(need) and gsignin._news_login() == NEWS, 'номера входов — те, что в процессах; канал новостей — вход узла К6')
base = {'clientId': '740593097854-abcdef.apps.googleusercontent.com', 'clientSecret': 'TOPSEKRET-client'}
db.x("DELETE FROM studio_settings WHERE key LIKE 'key:login:%%' OR key LIKE 'flow:%%'")
db.x('DELETE FROM studio_flow_state')
db.x('DELETE FROM studio_outbox')


def seed():
    for cid in (NEWS, AVTO, REP, DISK):
        k = need[cid]['type']
        logins.put(cid, need[cid]['name'], k, dict(base, **({'scope': 'https://www.googleapis.com/auth/yt-analytics.readonly'} if k == 'googleOAuth2Api' else {}),
                                                 oauthTokenData={'refresh_token': '1//.news.TOPSEKRET-old', 'access_token': 'x'}), 'n8n')


def token(cid):
    return logins.get(cid, need[cid]['type'])['oauthTokenData']['refresh_token']


def sign(cid, account, who='alex'):
    """Весь путь: ссылка → окно Google → возврат. Вернёт (ок, текст)."""
    u = gsignin.start(cid, 'https://studio.example', 'alex')
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(u['url']).query))
    G['scope'] = q['scope']
    try:
        return True, gsignin.finish(account, q['state'], 'https://studio.example', who)
    except (gsignin.SignError, NodeFail) as e:
        return False, str(e)


seed()
db.x("DELETE FROM k_episodes WHERE id LIKE 'gs-%%'")
for i, v in enumerate(('n1', 'n2', 'n3')):
    db.x("INSERT INTO k_episodes (id, direction_id, status, youtube_id) VALUES (%s, 'news', 'published', %s)", (f'gs-{i}', v))
db.set_setting('gdrive:copies', {'folder_id': 'папка'})

# --- ссылка
s = gsignin.start(NEWS, 'https://studio.example', 'alex')
q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(s['url']).query))
check(s['url'].startswith('https://accounts.google.com/o/oauth2/v2/auth?') and q['access_type'] == 'offline' and q['prompt'] == 'consent' and q['redirect_uri'] == s['redirect_uri'] == 'https://studio.example/oauth/google/callback'
      and q['client_id'] == base['clientId'], 'окно Google: долгий ключ, наш адрес возврата, тот же клиент', q)
check(q['scope'].split() == ['https://www.googleapis.com/auth/' + x for x in ('youtube', 'youtubepartner', 'youtube.force-ssl', 'youtube.upload', 'youtubepartner-channel-audit')], 'права — те же, что просит n8n', q['scope'])
check('yt-analytics.readonly' in gsignin.start(REP, 'https://studio.example', 'alex')['url'] and gsignin.scopes('youTubeOAuth2Api', {'scope': '={{$self["customScopes"]}}'}) == gsignin.SCOPES['youTubeOAuth2Api']
      and gsignin.scopes('youTubeOAuth2Api', {'customScopes': True, 'enabledScopes': 'a b'}) == ['a', 'b'], 'у входа отчётов — права из самого входа; выражение n8n за список прав не принимаем')
check('TOPSEKRET' not in json.dumps(s) and not s['known'] and s['console'].endswith('project=740593097854') and s['client'] == '740593097854-abcdef', 'секрета в ответе нет; какой проект и клиент — видно', s)

# --- не то окно
old = token(NEWS)
bad = [('', 'пусто'), (q['state'][:-1] + ('0' if q['state'][-1] != '0' else '1'), 'подпись'), ('а.б.в.г.д', 'не наше')]
r = []
for st, _ in bad:
    try:
        gsignin.finish('news', st, 'https://studio.example', 'alex')
        r.append('пустил')
    except gsignin.SignError as e:
        r.append(str(e))
G['scope'] = q['scope']
real = time.time
gsignin.time.time = lambda: real() + 1000
try:
    gsignin.finish('news', q['state'], 'https://studio.example', 'alex')
    late = 'пустил'
except gsignin.SignError as e:
    late = str(e)
gsignin.time.time = real
other = sign(NEWS, 'news', who='чужой')
check(all('устарело' in x for x in r + [late, other[1]]) and token(NEWS) == old, 'чужая, подделанная и старая ссылка (и чужой человек) — отказ, прежний вход цел', (r, late, other))

# --- тот же канал и не тот
ok, msg = sign(NEWS, 'news')
st = {x['id']: x for x in logins.status()['logins']}[NEWS]
check(ok and 'канал «Без сказок»' in msg and token(NEWS) != old and logins.get(NEWS, '')['clientSecret'] == 'TOPSEKRET-client' and st['state'] == 'ok' and st['here'] and st['owner'] == 'канал «Без сказок»', 'тот же канал: вход заменён, клиент прежний', (msg, st))
check(gsignin.start(NEWS, 'https://studio.example', 'alex')['known'] is True, 'второй раз шаги для Google Cloud уже не нужны')
old = token(NEWS)
ok, msg = sign(NEWS, 'avto')
check(not ok and 'другой канал' in msg and 'Автоматизация' in msg and token(NEWS) == old, 'вошёл аккаунтом «Автоматизации»: отказ, вход новостей цел', msg)
ok, msg = sign(NEWS, 'pusto')
check(not ok and 'нет канала' in msg and token(NEWS) == old, 'аккаунт без канала: отказ', msg)
ok, msg = sign(AVTO, 'avto')
check(ok and 'Автоматизация' in msg, 'у направления ещё нет вышедших роликов: сверять не с чем, канал назван', msg)

# --- права, долгий ключ, Google молчит
G['drop_scope'] = 'youtube.upload'
ok, msg = sign(NEWS, 'news')
check(not ok and 'галочки' in msg and token(NEWS) == old, 'сняли галочку прав — отказ', msg)
G['drop_scope'] = 'youtubepartner'       # права, которых не было и у прежнего входа, не требуем
c = logins.get(NEWS, '')
logins.put(NEWS, need[NEWS]['name'], 'youTubeOAuth2Api', dict({k: v for k, v in c.items() if k[0] != '_'}, oauthTokenData=dict(c['oauthTokenData'], scope=' '.join(x for x in G['scope'].split() if not x.endswith('youtubepartner')))), 'n8n')
ok, msg = sign(NEWS, 'news')
check(ok, 'не дали право, которого не было и раньше, — вход принят', msg)
G['drop_scope'], old = '', token(NEWS)
G['no_refresh'] = True
ok, msg = sign(NEWS, 'news')
G['no_refresh'] = False
check(not ok and 'долгий ключ' in msg and token(NEWS) == old, 'Google не дал долгий ключ — отказ', msg)
ok, msg = sign(NEWS, 'код-чужой')
check(not ok and 'не принял' in msg and token(NEWS) == old, 'негодный код — отказ', msg)
G['asked'].clear()
u = gsignin.start(NEWS, 'https://studio.example', 'alex')
save_get = httpx.get
httpx.get = lambda *a, **k: reply(503, {})
ok, msg = sign(NEWS, 'news')
httpx.get = save_get
check(not ok and 'попробуй ещё раз' in msg and token(NEWS) == old, 'канал проверить не вышло — вход не заменён', msg)

# --- отчёты и Диск
ok, msg = sign(REP, 'news')
check(ok and 'канал тот же' in msg, 'отчёты YouTube: тот же канал узнан по просмотрам', msg)
old = token(REP)
ok, msg = sign(REP, 'avto')
check(not ok and 'другой канал' in msg and token(REP) == old, 'отчёты чужого канала — отказ', msg)
G['api_off'] = True
ok, msg = sign(REP, 'news')
G['api_off'] = False
check(ok and 'проверить не вышло' in msg, 'в проекте Google нет Analytics API: вход принят, сказано честно', msg)
ok, msg = sign(DISK, 'news')
check(ok and 'a@x' in msg, 'Диск: наша папка копий видна', msg)
old = token(DISK)
ok, msg = sign(DISK, 'avto')
check(not ok and 'другой аккаунт' in msg and token(DISK) == old, 'Диск другого аккаунта — отказ', msg)

# --- вход умер посреди работы
box = lambda: [r['text'] for r in db.q("SELECT text FROM studio_outbox WHERE kind = 'flow' ORDER BY id")]  # noqa: E731
db.x('DELETE FROM studio_outbox')


def use(cid):
    logins._tokens.clear()
    try:
        return logins.google(logins.get(cid, ''))
    except NodeFail as e:
        return e


G['dead'].add(token(NEWS))
a, b = use(NEWS), use(NEWS)
m = box()
check(isinstance(a, NodeFail) and isinstance(b, NodeFail) and len(m) == 1 and 'YouTube — канал «Без сказок»' in m[0] and 'https://studio.example/#/flows' in m[0] and 'доступ отозван' in m[0] and 'TOPSEKRET' not in m[0], 'вход умер: одно сообщение по-русски и с адресом, а не каждый час', m)
check('Token has been expired' in a.description, 'в самой ошибке — слова Google: по ним процессы узнают, что вход умер', a.description)
check({x['id']: x for x in logins.status()['logins']}[NEWS]['state'] == 'expired' and any('войти заново' in x for x in runs.ready('YLJmkqV6lzdzjgNf', False)), 'на экране — «войти заново», перевести процесс с ним нельзя')
ok, msg = sign(NEWS, 'news')
check(ok and use(NEWS) == 'ya.news' and {x['id']: x for x in logins.status()['logins']}[NEWS]['state'] == 'ok', 'вошли заново — процессы снова работают', msg)
G['dead'].add(token(NEWS))
ts = [threading.Thread(target=use, args=(NEWS,)) for _ in range(6)]
[t.start() for t in ts]
[t.join() for t in ts]
check(len(box()) == 2, 'умер ещё раз — новое сообщение, и тоже одно, хотя споткнулись сразу шесть запусков', box())
sign(NEWS, 'news')

# --- кнопка «Проверить»
G['down'] = True
logins.time.sleep = lambda s: None
r = logins.check(NEWS)
G['down'] = False
check(not r['ok'] and {x['id']: x for x in logins.status()['logins']}[NEWS]['state'] == 'ok', 'Google молчит — это сбой связи, вход умершим не считается', r)
r = logins.check(NEWS)
check(r['ok'], 'проверка живого входа', r)
c = logins.get(NEWS, '')
logins.put(NEWS, need[NEWS]['name'], 'youTubeOAuth2Api', dict({k: v for k, v in c.items() if k[0] != '_'}, oauthTokenData={'refresh_token': '1//.avto.TOPSEKRET'}), 'n8n')
r = logins.check(NEWS)
check(not r['ok'] and 'другой канал' in r['error'], '«Проверить» замечает, что вход от другого канала', r)

# --- перенос из n8n не затирает своё
seed()
sign(NEWS, 'news')
mine = token(NEWS)
rows = [{'id': cid, 'name': need[cid]['name'], 'type': need[cid]['type'], 'data': dict(base, oauthTokenData={'refresh_token': '1//.news.TOPSEKRET-n8n'})} for cid in (NEWS, AVTO)]
rep = logins.take(rows)
check(token(NEWS) == mine and token(AVTO).endswith('-n8n') and rep['kept'] == [need[NEWS]['name']], '«Перенести заново»: свой вход новее — оставлен, остальные обновлены', rep)
logins.mark(NEWS, 'expired', 'тест')
logins.take(rows)
check(token(NEWS).endswith('-n8n') and not {x['id']: x for x in logins.status()['logins']}[NEWS]['here'], 'свой вход умер — берём тот, что в n8n')
sign(NEWS, 'news')
store.set_state('WewBb7S9qti4dTbi', True, 'тест')
runs._forget()
check(runs.card('WewBb7S9qti4dTbi')['here'] == [need[NEWS]['name']] and {x['id']: x for x in logins.status()['logins']}[NEWS]['used'] and not {x['id']: x for x in logins.status()['logins']}[DISK]['used'], 'видно, какими входами пользуется сама Студия и что в n8n вход прежний')

# --- адреса
from fastapi.testclient import TestClient  # noqa: E402
from app import main  # noqa: E402

app = main.app.inner if hasattr(main.app, 'inner') else main.app
db.x("DELETE FROM studio_users WHERE login IN ('gs-owner', 'gs-guest')")
auth.set_password('gs-owner', 'пароль-для-теста')
auth.set_password('gs-guest', 'пароль-для-теста', role='viewer')
C = {}
for who in ('gs-owner', 'gs-guest'):
    C[who] = TestClient(app, base_url='https://studio.example', follow_redirects=False)
    C[who].cookies.set(auth.COOKIE, auth.make_cookie(db.q1('SELECT id FROM studio_users WHERE login = %s', (who,))['id']))
ask = lambda who, h=True: C[who].post('/api/flows/logins', json={'do': 'google', 'id': NEWS}, headers={'x-studio': '1'} if h else {})  # noqa: E731
r = ask('gs-owner')
check(r.status_code == 200 and 'accounts.google.com' in r.json()['url'] and ask('gs-guest').status_code == 403 and ask('gs-owner', False).status_code == 403, 'ссылку на вход получает только владелец и только со страницы Студии', (r.status_code, r.text[:200]))
q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(r.json()['url']).query))
G['scope'] = q['scope']
cb = lambda c, **p: c.get('/oauth/google/callback?' + urllib.parse.urlencode(p))  # noqa: E731
r = cb(C['gs-owner'], code='news', state=q['state'])
loc = urllib.parse.unquote(r.headers.get('location', ''))
check(r.status_code == 302 and loc.startswith('/#/flows?ok=') and 'Без сказок' in loc, 'возврат из Google: вход принят, снова экран «Процессы»', (r.status_code, loc, r.text[:300]))
r1, r2 = cb(C['gs-owner'], error='access_denied', state=q['state']), cb(C['gs-owner'], code='avto', state=q['state'])
check('отменён' in urllib.parse.unquote(r1.headers['location']) and '/#/flows?err=' in r2.headers['location'] and 'другой канал' in urllib.parse.unquote(r2.headers['location']), 'отмена и чужой канал — причина на экране')
check(cb(C['gs-guest'], code='news', state=q['state']).status_code == 403 and cb(TestClient(app, base_url='https://studio.example', follow_redirects=False), code='news', state=q['state']).status_code == 401, 'без входа в Студию возврат не действует')
r = C['gs-owner'].get('/oauth/facebook/callback?error=access_denied&state=x')
check(r.status_code == 302 and '/#/connections' in r.headers['location'], 'вход Facebook работает как раньше', (r.status_code, r.headers.get('location')))

raw = ''.join(str(r) for r in db.q('SELECT key, value::text FROM studio_settings')) + ''.join(str(r) for r in db.q('SELECT detail::text FROM studio_audit')) + ''.join(box()) + json.dumps(logins.status(), ensure_ascii=False, default=str)
check('TOPSEKRET' not in raw, 'ключей нет ни в базе открытым текстом, ни в журнале, ни в сообщениях')
if os.environ.get('GS_DUMP'):      # ответы для скринов: ui_shots.py
    logins.mark(NEWS, 'expired', logins.DEAD['invalid_grant'])
    json.dump(runs.listing(), open(os.path.join(os.environ['GS_DUMP'], 'api_flows.json'), 'w'), ensure_ascii=False, default=str)
    json.dump(gsignin.start(NEWS, 'https://studio.194.146.12.84.sslip.io', 'alex'), open(os.path.join(os.environ['GS_DUMP'], 'api_flows_logins.json'), 'w'), ensure_ascii=False)
db.x('DELETE FROM studio_flow_state')
db.close()
print('итог: ошибок', fails)
sys.exit(1 if fails else 0)
