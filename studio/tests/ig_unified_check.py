# Instagram «единым входом» (с 04.12): вход через приложение Facebook + конфигурация, бессрочный ключ, новости не трогает.
#   STUDIO_TEST_DSN=... python studio/tests/ig_unified_check.py (из корня репозитория; база стирается)
import os, sys
dsn = os.environ['STUDIO_TEST_DSN']; os.environ['STUDIO_DB_DSN'] = dsn
os.environ.setdefault('STUDIO_SECRET', 'test-secret-' + 'x' * 40)
sys.path.insert(0, 'studio')
import psycopg
with psycopg.connect(dsn, autocommit=True) as c:
    c.execute('DROP SCHEMA public CASCADE; CREATE SCHEMA public;')
    c.execute(open('worker/schema.sql').read())
from app import db, meta, vault, stats
db.init()
db.x("INSERT INTO studio_directions (id, name, enabled) VALUES ('news','Новости','TRUE'),('avtomatizaciya-i-uroki','Автоматизация','TRUE')")
db.set_setting('meta_app', {'app_id': '1785391025873017', 'config_id': '1684532276677695'})
vault.put('meta_app_secret', 'a'*32, 'test')
A='avtomatizaciya-i-uroki'
st = meta.status(did=A)['instagram']
print('app', st['app'])
u = meta.login_url('instagram', 'https://s.example', did=A)
print('url', u[:160])
assert 'facebook.com' in u and 'config_id=1931658324662604' in u
calls=[]
def fake(method, url, params=None, data=None, **k):
    calls.append((method, url, params or data))
    if url.endswith('/oauth/access_token'): return {'access_token': 'SUAT'}
    if url.endswith('/me/assigned_instagram_accounts'): return {'data': [{'id': '1784', 'username': 'karkas_systems'}]}
    raise meta.MetaError('x')
meta._call = fake
import urllib.parse
state = urllib.parse.parse_qs(urllib.parse.urlparse(u).query)['state'][0]
print(meta.finish('instagram', 'CODE#_', state, 'https://s.example'))
rec = meta.conn('instagram', A)
assert rec['api']=='fb' and rec['user_id']=='1784' and meta.ig_host(rec)==meta.GRAPH
assert calls[0][2]['client_id']=='1785391025873017' and calls[0][2]['code']=='CODE'
assert not meta.conn('instagram','news').get('enc'), 'news untouched'
assert meta._refresh_instagram_one(db.config.WORKSPACE if hasattr(db,'config') else 'default', A) is False
print('OK')
