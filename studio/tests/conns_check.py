# Проверка подключений по направлениям (04.12): у новостей — прежние аккаунты, у другого направления — свои, чужие не берутся.
#   STUDIO_TEST_DSN='postgresql://postgres@/postgres?host=/tmp/pgtest&port=55432&application_name=test' python studio/tests/conns_check.py
# База целиком стирается!
import os, sys, time, json
dsn = os.environ.get('STUDIO_TEST_DSN', '')
if 'test' not in dsn:
    sys.exit('Нужна тестовая база: STUDIO_TEST_DSN со словом test в адресе (база будет стёрта)')
os.environ['STUDIO_DB_DSN'] = dsn
os.environ.setdefault('STUDIO_SECRET', 'test-secret-' + 'x' * 40)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
import psycopg
with psycopg.connect(dsn, autocommit=True) as c:
    c.execute('DROP SCHEMA public CASCADE; CREATE SCHEMA public;')
    c.execute(open(os.path.join(HERE, '..', '..', 'worker', 'schema.sql')).read())
from app import db, meta, telegram, vault, stats, connections, directions, n8n
db.init()
calls = []
meta._call = lambda *a, **k: calls.append(a) or (_ for _ in ()).throw(meta.MetaError('сеть в тесте закрыта'))
telegram._call = lambda *a, **k: calls.append(a) or (_ for _ in ()).throw(telegram.TgError('сеть в тесте закрыта'))
db.x("INSERT INTO studio_directions (id, name, enabled, publish_facebook, publish_threads, publish_telegram) VALUES "
     "('news', 'Новости', 'TRUE', 'TRUE', 'TRUE', 'TRUE'), ('avtomatizaciya-i-uroki', 'Автоматизация', 'TRUE', 'TRUE', 'TRUE', 'TRUE')")
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, script, meta) VALUES ('ep_news1', 'news', 'rec', 'published', '{}', '{}'), "
     "('ep_avto1', 'avtomatizaciya-i-uroki', 'rec', 'published', '{}', '{}')")
# подключения новостей лежат под прежними ключами — как на сервере до 04.12
db.set_setting('key:meta_fb', {'user': 'Алекс', 'page_id': 'P1', 'pages': [{'id': 'P1', 'name': 'Без сказок', 'enc': vault.seal('pagetoken')}]})
db.set_setting('key:meta_threads', {'user_id': 'U1', 'username': 'gnosis_key', 'enc': vault.seal('thtoken'), 'expires_at': '2099-01-01T00:00:00+00:00'})
db.set_setting('key:telegram', {'enc': vault.seal('123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw1'), 'chat': {'id': -1001, 'title': 'Без сказок', 'username': 'bezskazokFM'}, 'bot': {'username': 'bot'}, 'can_post': True})
ok = True
def check(cond, what):
    global ok
    print(('✓ ' if cond else '✗ ') + what)
    ok = ok and bool(cond)
A = 'avtomatizaciya-i-uroki'
check(meta.status(did='news')['threads']['username'] == 'gnosis_key' and meta.status()['facebook']['page']['name'] == 'Без сказок', 'новости: Facebook и Threads — прежние, без переподключения')
check(telegram.status()['chat']['username'] == 'bezskazokFM', 'новости: Telegram-канал прежний')
st = meta.status(did=A)
check(not st['facebook']['connected'] and not st['threads']['connected'] and not telegram.status(did=A)['connected'], 'автоматизация: ничего не подключено (чужое не видно)')
# публикация выпуска автоматизации — никуда не уходит, в сеть не ходит
calls.clear()
r = meta._fb_publish('ep_avto1', 't', 'd', 'main')
check(not r['ok'] and 'Автоматизация' in r['error'] and not calls, 'Facebook: выпуск автоматизации не идёт на страницу новостей')
r = meta._threads_publish(['пост'], '', 'main', None, A)
check(not r['ok'] and 'Автоматизация' in r['error'] and not calls, 'Threads: выпуск автоматизации не идёт в аккаунт новостей')
try:
    telegram._token_chat('main', A); check(False, 'Telegram: выпуск автоматизации не идёт в канал новостей')
except telegram.TgError as e:
    check('Автоматизация' in str(e), 'Telegram: выпуск автоматизации не идёт в канал новостей')
tok, chat = telegram._token_chat('main', 'news')
check(chat['id'] == -1001, 'Telegram: выпуск новостей — в канал новостей')
# вход Meta: направление зашито в подпись
s1 = meta._state('threads', A)
check(meta._check_state(s1, 'threads') == A and meta.state_dir(s1) == A, 'вход Threads для автоматизации возвращается к автоматизации')
old = 'threads.%d.abcdefgh' % int(time.time())
import hmac, hashlib
old += '.' + hmac.new(meta.config.SECRET.encode(), old.encode(), hashlib.sha256).hexdigest()[:24]
check(meta._check_state(old, 'threads') == 'news', 'старая ссылка входа (без направления) — новости, как раньше')
try:
    meta._check_state(s1.replace(A, 'news'), 'threads'); check(False, 'подменить направление в ссылке нельзя')
except meta.MetaError:
    check(True, 'подменить направление в ссылке нельзя')
# подключили Threads автоматизации — у новостей не изменилось
db.set_setting(meta.ckey('threads', A), {'user_id': 'U2', 'username': 'avto_acc', 'enc': vault.seal('t2'), 'expires_at': '2099-01-01T00:00:00+00:00'})
check(meta.status(did=A)['threads']['username'] == 'avto_acc' and meta.status()['threads']['username'] == 'gnosis_key', 'Threads автоматизации свой, у новостей прежний')
meta.disconnect('threads', 'test', 'main', A)
check(not meta.status(did=A)['threads']['connected'] and meta.status()['threads']['connected'], 'отключил Threads автоматизации — новости не задело')
# один Telegram-канал — одному направлению
telegram._verify = lambda token, ref: {'bot': {'id': 1, 'username': 'bot', 'name': 'b'}, 'chat': {'id': -1001, 'title': 'Без сказок', 'username': 'bezskazokFM', 'type': 'channel'}}
try:
    telegram.connect('', '@bezskazokFM', 'test', 'main', A); check(False, 'канал новостей к автоматизации не подключить')
except telegram.TgError as e:
    check('Новости' in str(e), 'канал новостей к автоматизации не подключить')
telegram._verify = lambda token, ref: {'bot': {'id': 1, 'username': 'bot', 'name': 'b'}, 'chat': {'id': -1002, 'title': 'Автоматизация', 'username': 'avto', 'type': 'channel'}}
telegram.connect('', '@avto', 'test', 'main', A)
check(telegram.status(did=A)['chat']['username'] == 'avto' and telegram.status()['chat']['username'] == 'bezskazokFM', 'свой канал у автоматизации (бот тот же, токен не вписывал), у новостей прежний')
# YouTube: вход n8n — одному направлению; новости не трогаем
n8n.credentials = lambda: [{'id': 'Ayp26tMcBVjCtBBM', 'name': 'YouTube — канал «Без сказок»', 'type': 'youTubeOAuth2Api'}, {'id': 'YT2', 'name': 'YouTube — Автоматизация', 'type': 'youTubeOAuth2Api'}]
connections._usage = lambda: {'Ayp26tMcBVjCtBBM': ['К6 · 🚀 Публикация (под-процесс)']}
connections.youtube_check = lambda force=False: {'state': 'ok', 'credential_id': 'Ayp26tMcBVjCtBBM', 'channels': [], 'error': ''}
try:
    connections.set_youtube(A, 'Ayp26tMcBVjCtBBM', 'test', 'main'); check(False, 'канал новостей к автоматизации не привязать')
except ValueError:
    check(True, 'канал новостей к автоматизации не привязать')
ov = connections.set_youtube(A, 'YT2', 'test', 'main')
check([a['credential_id'] for a in ov['platforms']['youtube']['accounts']] == ['YT2'], 'YouTube автоматизации — свой вход')
check([a['credential_id'] for a in connections.overview('main', 'news')['platforms']['youtube']['accounts']] == ['Ayp26tMcBVjCtBBM'], 'YouTube новостей — прежний')
try:
    connections.set_youtube('news', 'YT2', 'test', 'main'); check(False, 'YouTube новостей из Студии не меняется')
except ValueError:
    check(True, 'YouTube новостей из Студии не меняется')
sm = {x['id']: x for x in connections.directions_summary('main')}
check(sm['news']['youtube'] and sm[A]['youtube'] and sm[A]['telegram'] and not sm[A]['threads'], 'вкладки «Подключений»: у каждого направления — своё')
check(sorted(d['id'] for d in stats.directions()['directions']) == sorted(['news', A]), 'статистика: вкладка у каждого направления')
dm = directions.meta()
check(dm['connected_by']['news']['facebook'] and not dm['connected_by'][A]['facebook'], 'форма направления: «подключено» — своё у каждого')
# Instagram (04.12): у направления свой; Reels из шортсов; без входа — в сеть не ходим
check(not meta.status(did=A)['instagram']['connected'] and not meta.status()['instagram']['connected'], 'Instagram: нигде не подключён')
db.x("UPDATE k_episodes SET meta = %s WHERE id = 'ep_avto1'", (json.dumps({'final_url': 'https://media.x/m/T/ep_avto1/out/final.mp4', 'shorts': [{'name': 'short_1', 'title': 'Бот за вечер'}, {'name': 'short_2', 'title': 'n8n'}]}),))
ep = db.q1("SELECT id, direction_id, meta FROM k_episodes WHERE id = 'ep_avto1'")
calls.clear()
r = meta._ig_publish('ep_avto1', ep, 'main')
check(not r['ok'] and 'Автоматизация' in r['error'] and not calls, 'Instagram: без своего входа выпуск никуда не уходит')
db.set_setting(meta.ckey('instagram', A), {'user_id': 'IG1', 'username': 'karkas_systems', 'enc': vault.seal('igtoken'), 'expires_at': '2099-01-01T00:00:00+00:00'})
seen = []
def fake(method, url, params=None, data=None, timeout=30, **k):
    seen.append((method, url.split('/v21.0/')[-1], (data or {}).get('video_url')))
    if url.endswith('/media') and method == 'POST':
        return {'id': 'C%d' % len(seen)}
    if url.endswith('/media_publish'):
        return {'id': 'M%d' % len(seen)}
    if 'fields' in (params or {}) and params['fields'].startswith('status'):
        return {'status_code': 'FINISHED'}
    return {'permalink': 'https://www.instagram.com/reel/X/'}
meta._call = fake
meta.time.sleep = lambda s: None
r = meta._ig_publish('ep_avto1', ep, 'main')
vids = [v for _, _, v in seen if v]
check(r['ok'] and len(r['reels']) == 2 and vids == ['https://media.x/m/T/ep_avto1/out/short_1.mp4', 'https://media.x/m/T/ep_avto1/out/short_2.mp4'], 'Instagram: 2 шортса → 2 Reels, видео по ссылке медиасервера')
seen.clear(); ep['meta']['ig_reels'] = r['reels']
r2 = meta._ig_publish('ep_avto1', ep, 'main')
check(r2['ok'] and not seen, 'Instagram: повтор не публикует второй раз')
check(meta.status()['instagram']['connected'] is False and meta.status(did=A)['instagram']['username'] == 'karkas_systems', 'Instagram автоматизации — свой, у новостей пусто')
print('ИТОГ: ВСЁ ОК' if ok else 'ИТОГ: ЕСТЬ ОШИБКИ')
