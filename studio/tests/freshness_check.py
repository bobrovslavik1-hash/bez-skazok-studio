"""Закреплённые версии не устарели? (studio/app/freshness.py, 25.12, задача 84) — npm, postgresql.org, GitHub и OSV подставные.
Что работает — из описи сервера; вышло новее — в списке, старее — нет; дыры в библиотеках по requirements.lock; источник не ответил — не тревога;
сообщение раз в неделю, в понедельник после 11, и только если есть что ставить.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=ci_freshness python3 studio/tests/freshness_check.py"""
import datetime as dt
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
os.environ.setdefault('STUDIO_SECRET', 'тест-секрет-студии-1234567890')
from app import config, db, freshness as fr, inventory  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'), os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
fails = 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + ('' if cond else f'  {str(extra)[:700]}'))
    fails += 0 if cond else 1


db.x('TRUNCATE studio_outbox')
db.x("DELETE FROM studio_settings WHERE key IN ('versions:fresh', 'host:inventory')")
db.set_setting('host:inventory', {'at': '2026-12-25T05:17:00Z', 'docker': {'version': '29.10.0', 'containers': [
    {'service': 'n8n', 'image': 'docker.n8n.io/n8nio/n8n:2.50.20', 'image_version': '2.50.20', 'env': {'values': {}}},
    {'service': 'postgres', 'image': 'postgres:16.16', 'image_version': None, 'env': {'values': {'PG_VERSION': '16.16-1.pgdg13+1'}}},
    {'service': 'caddy', 'image': 'caddy:2.11.9', 'image_version': 'v2.11.9', 'env': {'values': {'CADDY_VERSION': 'v2.11.9'}}}]}})
check(fr.running() == {'docker': (29, 10, 0), 'n8n': (2, 50, 20), 'postgres': (16, 16), 'caddy': (2, 11, 9)}, 'что работает — из описи', fr.running())
NET = {'npm': {'latest': '3.8.0', 'release-v2': '2.50.23'}, 'pg': [{'major': 17, 'latestMinor': 9}, {'major': 16, 'latestMinor': 16}], 'caddy': 'v2.11.9', 'docker': 'docker-v29.9.9', 'osv': {}, 'down': set(),
       'pypi': {'info': {'version': '1.68.0'}, 'releases': {'1.66.1': [{'upload_time_iso_8601': '2026-12-18T10:00:00.000000Z'}]}}}


def fake(url, body=None):
    kind = 'pypi' if 'pypi.org' in url else 'npm' if 'npmjs' in url else 'pg' if 'postgresql' in url else 'caddy' if 'caddy' in url else 'docker' if 'moby' in url else 'osv'
    if kind in NET['down']:
        raise OSError('не отвечает')
    if kind == 'osv':
        return {'results': [{'vulns': [{'id': i} for i in NET['osv'].get((q['package']['name'], q['version']), [])]} if NET['osv'].get((q['package']['name'], q['version'])) else {} for q in body['queries']]}
    return NET[kind] if kind in ('npm', 'pg', 'pypi') else {'tag_name': NET[kind]}


class R:
    status_code = 200

    def __init__(self, text):
        self.text = text


fr._json = fake
fr.httpx = type('H', (), {'get': staticmethod(lambda url, **k: R(open(os.path.join(HERE, '..', '..', url.split('/main/')[1]), encoding='utf-8').read() if '/studio/requirements' in url else 'pillow==9.0.0 \\\n    --hash=sha256:aa\nplaywright==1.66.1 \\\n    --hash=sha256:bb\n')), 'HTTPError': OSError})
xmas = dt.datetime(2026, 12, 26, 9, tzinfo=dt.timezone.utc)
r = fr.check(now=xmas)
check([(t['what'], t['new']) for t in r['todo']] == [('n8n', '2.50.23')], 'новее только n8n; третья ветка и старый Docker — не в счёт', r['todo'])
check(r['holes'] == [] and r['errors'] == [], 'дыр в библиотеках нет', r)
NET['osv'] = {('pillow', '9.0.0'): ['GHSA-1', 'GHSA-2']}
r = fr.check()
check(len(r['holes']) == 1 and r['holes'][0]['lib'] == 'pillow' and r['holes'][0]['where'] == 'сервер монтажа', 'дыра в библиотеке — видно какая и где', r['holes'])
r = fr.check(now=xmas + dt.timedelta(days=70))
check({'what': 'browser', 'have': '1.66.1', 'new': '1.68.0'} in r['todo'] and 'Браузер сервера монтажа 1.66.1 → 1.68.0 — нашему больше двух месяцев' in fr.message(r), 'браузер старше двух месяцев — в списке', r['todo'])
# 02.01.2027: код закрыт — версии библиотек приносит опись сервера, на GitHub не ходим
inv, hub = db.get_setting('host:inventory'), fr.httpx
db.set_setting('host:inventory', {**inv, 'repo': {'locks': {'Студия': {'fastapi': '0.1'}, 'сервер монтажа': {'pillow': '9.0.0', 'playwright': '1.66.1'}}}})
fr.httpx = type('H', (), {'get': staticmethod(lambda url, **k: 1 / 0), 'HTTPError': OSError})
r = fr.check(now=xmas + dt.timedelta(days=70))
check([h['lib'] for h in r['holes']] == ['pillow'] and any(t['what'] == 'browser' for t in r['todo']) and not r['errors'], 'код закрыт: версии библиотек — из описи сервера, GitHub не спрашиваем', r)
db.set_setting('host:inventory', inv)
fr.httpx = hub
NET['down'] = {'pypi'}
check(any('браузер' in e for e in fr.check(now=xmas)['errors']) and [t['what'] for t in fr.check(now=xmas)['todo']] == ['n8n'], 'PyPI не ответил — записано, остальное на месте')
NET['down'] = set()
mon = dt.datetime(2026, 12, 28, 9, 30, tzinfo=dt.timezone.utc)      # понедельник, 11:30 по Софии
said = lambda: [x['text'] for x in db.q('SELECT text FROM studio_outbox ORDER BY id')]      # noqa: E731
check(fr.tick(now=mon - dt.timedelta(days=1)) is None and fr.tick(now=mon.replace(hour=7)) is None, 'в воскресенье и с утра молчит')
check(fr.tick(now=mon) == 'said' and 'n8n 2.50.20 → 2.50.23 — исправления безопасности' in said()[0] and 'pillow' in said()[0] and 'обнови версии' in said()[0], 'в понедельник — что вышло и что написать', said())
check(fr.tick(now=mon + dt.timedelta(hours=3)) is None and len(said()) == 1, 'раз в неделю')
NET.update(npm={'release-v2': '2.50.20'}, osv={}, down={'caddy'})
check(fr.tick(now=mon + dt.timedelta(days=7)) == 'ok' and len(said()) == 1, 'ставить нечего, один источник не ответил — молчит')
check('caddy: источник не ответил' in db.get_setting(fr.STATE)['errors'], 'но это записано')
check(inventory.report('fresh')['data']['have']['n8n'] == '2.50.20', 'видно в server_inventory(section=fresh)')
db.close()
print('ИТОГ:', 'всё прошло' if not fails else f'ошибок {fails}')
sys.exit(1 if fails else 0)
