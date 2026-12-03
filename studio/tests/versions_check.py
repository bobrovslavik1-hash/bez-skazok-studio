# Проверка «Версий» (studio/app/versions.py) на ЧИСТОЙ тестовой базе, n8n подменён. База целиком стирается!
#   STUDIO_TEST_DSN='postgresql://postgres@/postgres?host=/tmp/pgtest&port=55432' python studio/tests/versions_check.py
# Защита: только база с «test» в адресе — рабочую базу так не сотрёшь.
import os, sys, time, datetime as dt, json
dsn = os.environ.get('STUDIO_TEST_DSN', '')
if 'test' not in dsn:
    sys.exit('Нужна тестовая база: STUDIO_TEST_DSN со словом test в адресе (база будет стёрта)')
os.environ['STUDIO_DB_DSN'] = dsn
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import db, versions, n8n, config
import psycopg
# чистая база
with psycopg.connect(os.environ['STUDIO_DB_DSN'], autocommit=True) as c:
    c.execute('DROP SCHEMA public CASCADE; CREATE SCHEMA public;')
    c.execute(open(os.path.join(HERE, '..', '..', 'worker', 'schema.sql')).read())
db.init()
# n8n — подмена
HEADS = [{'id': 'a1', 'name': 'К3 · 📝 Сценарий', 'active': True, 'v': 'k3-1'},
         {'id': 'a2', 'name': 'К5 · 🎬 Монтаж', 'active': True, 'v': 'k5-1'},
         {'id': 'a3', 'name': 'К8 · 📊 Статистика YouTube', 'active': True, 'v': 'k8-1'},
         {'id': 'a4', 'name': 'МЕНТОР', 'active': True, 'v': 'm-1'}]
n8n.enabled = lambda: True
n8n.heads = lambda: [dict(h) for h in HEADS]
n8n.workflow = lambda wid: {'id': wid, 'nodes': [{'name': 'x'}], 'connections': {}, 'settings': {}, 'activeVersion': {'nodes': [{'name': 'x'}, {'name': 'y'}], 'connections': {}}}
db.x("INSERT INTO studio_directions (id, name, enabled, fx_own_opinion, fx_cover) VALUES ('news', 'Новости', 'TRUE', 'TRUE', 'TRUE'), ('science', 'Наука', 'FALSE', 'FALSE', 'TRUE')")
for i in range(3):
    db.x("INSERT INTO studio_sources (type, url, name, role) VALUES ('telegram', %s, %s, 'Фронт')", (f'https://t.me/s/ch{i}', f'Канал {i}'))
db.x("INSERT INTO studio_sources (type, url, name, enabled) VALUES ('rss', 'https://x/rss', 'Выключенный', FALSE)")

r = versions.check(); print('1) первая:', r['name'], r['summary']['sources_on'], r['summary']['n8n'])
assert r['name'] == 'v1'
assert versions.check() is None; print('2) без изменений — новой версии нет')
# эпизод в v1
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, youtube_id, created_at) VALUES ('e1', 'news', 'rec', 'published', 'Y1', now())")
db.x("INSERT INTO studio_stats (episode_id, platform, views, extra) VALUES ('e1', 'youtube', 30, '{\"avg_pct\": 12.5}')")
# изменение: +источник, флаг, процесс К5
db.x("INSERT INTO studio_sources (type, url, name, role) VALUES ('rss', 'https://new/rss', 'Новый сайт', 'Мир и США')")
db.x("UPDATE studio_directions SET fx_own_opinion = 'FALSE' WHERE id = 'news'")
HEADS[1]['v'] = 'k5-2'; HEADS[2]['v'] = 'k8-2'  # К8 не в счёт
t0 = time.time()
assert versions.check(now=t0) is None; print('3) изменение замечено, ждём 30 мин; drift:', versions.overview()['drift'])
assert versions.check(now=t0 + 600) is None
r2 = versions.check(now=t0 + 31 * 60); print('4) вторая (сама):', r2['name'], r2['changes'])
assert r2['name'] == 'v2' and any('Новый сайт' in c for c in r2['changes']) and any('К5' in c for c in r2['changes']) and not any('К8' in c for c in r2['changes'])
time.sleep(0.05)
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, youtube_id, created_at) VALUES ('e2', 'news', 'rec', 'published', 'Y2', now())")
db.x("INSERT INTO studio_stats (episode_id, platform, views) VALUES ('e2', 'youtube', 100)")
ov = versions.overview()
print('5) статистика:', [(v['name'], v['active'], v['stats']['episodes'], v['stats']['yt_views_avg'], v['stats']['yt_avg_pct']) for v in ov['versions']])
assert [(v['name'], v['stats']['episodes']) for v in ov['versions']] == [('v2', 1), ('v1', 1)]
# возврат к v1
v1 = [v for v in ov['versions'] if v['name'] == 'v1'][0]
rr = versions.restore(v1['id'], 'alex'); print('6) возврат:', json.dumps(rr, ensure_ascii=False))
assert rr['backup'] is None and rr['sources']['disabled'] == 1 and rr['directions'] == 2
src = db.q1("SELECT enabled FROM studio_sources WHERE url = 'https://new/rss'"); assert src['enabled'] is False  # не удалён, выключен
assert db.q1("SELECT fx_own_opinion FROM studio_directions WHERE id='news'")['fx_own_opinion'] == 'TRUE'
print('   не вернулось (процессы/код):', rr['not_restored'])
ov = versions.overview(); print('7) действующая после возврата:', ov['active'], 'drift:', ov['drift'])
assert ov['active'] == 'v1'
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, created_at) VALUES ('e3', 'news', 'rec', 'preview_ready', now())")
ov = versions.overview(); print('8) e3 → v1:', [(v['name'], v['stats']['episodes']) for v in ov['versions']])
assert [(v['name'], v['stats']['episodes']) for v in ov['versions']] == [('v2', 1), ('v1', 2)]
# ручная версия + удалённый источник возвращается
db.x("DELETE FROM studio_sources WHERE url = 'https://t.me/s/ch0'")
r3 = versions.snapshot('убрал канал 0', 'alex'); print('9) ручная:', r3['name'], r3['changes'])
rr = versions.restore(v1['id'], 'alex'); print('10) возврат к v1 — канал вернулся:', rr['sources'], 'бэкап:', rr['backup'])
assert rr['sources']['restored'] == 1 and db.q1("SELECT count(*) AS n FROM studio_sources WHERE url = 'https://t.me/s/ch0'")['n'] == 1
d = versions.details(r3['id']); print('11) детали v3:', d['since_then'], [w['name'] for w in d['n8n']])
# возврат, когда сейчас не как в действующей версии → сначала бэкап
db.x("UPDATE studio_directions SET minutes = 25 WHERE id = 'news'")
rr = versions.restore(r2['id'], 'alex'); print('12) бэкап перед возвратом:', rr['backup'], rr['directions'], rr['sources'])
assert rr['backup'] == 'v4'
print('13) список:', [(v['name'], v['kind'], v['active'], v['note'][:40]) for v in versions.overview()['versions']])
# n8n недоступен — процессы не сравниваем, версия не плодится
n8n.heads = lambda: (_ for _ in ()).throw(n8n.N8nError('нет'))
assert versions.check(now=time.time() + 4000) is None
print('ВСЁ ОК')
# граф процесса из снимка
n8n.heads = lambda: [dict(h) for h in HEADS]
w = versions.workflow_of('v1', 'к5'); print('14) граф К5 из v1:', w['name'], len(w['nodes']), 'узлов')
try:
    versions.workflow_of('v1', 'к')
except ValueError as e:
    print('15) неоднозначно:', str(e)[:80])
# чистка графов: 25 «сама»
versions.KEEP_GRAPHS = 2
for i in range(3):
    HEADS[0]['v'] = f'k3-{10+i}'
    versions.snapshot('', 'studio', 'auto')
rows = db.q("SELECT num, kind, (n8n ? 'pruned') AS pr FROM studio_versions ORDER BY num")
print('16) чистка:', [(r['num'], r['kind'], r['pr']) for r in rows])
assert [r['pr'] for r in rows if r['kind'] in ('auto', 'backup')][:2] == [True, True]
print('ВСЁ ОК 2')
