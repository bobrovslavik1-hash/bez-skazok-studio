"""Закреплённые версии не должны устареть незаметно (25.12, задача 84).

С 25.12 версии n8n, Postgres, Caddy, Docker и библиотек меняются только подписанным кодом — сами не обновятся. Поэтому раз в неделю (понедельник после
11:00 по Софии) Студия смотрит, что вышло, и пишет в Telegram — только если есть что ставить:
  • n8n — свежая версия нашей ветки (npm, метка release-v2): во второй ветке выходят только исправления безопасности, значит ставить надо;
  • Postgres — свежая 16.x (postgresql.org), Caddy и Docker — последние выпуски (GitHub);
  • браузер сервера монтажа (Playwright) — если нашему больше двух месяцев: им открываются чужие сайты, а до 25.12 он не менялся два года;
  • библиотеки Python Студии и сервера монтажа (файлы requirements.lock) — известные уязвимости по базе OSV (osv.dev).
Ставит Claude по слову «обнови версии»: правка строки в deploy/docker-compose.override.tmpl, deploy/docker-engine.txt или requirements.lock → тесты → подпись →
deploy/stack.py переводит с копией и откатом. Состояние — studio_settings 'versions:fresh', MCP server_inventory(section='fresh')."""
import datetime as dt
import logging
import re
import time
import zoneinfo

import httpx

from . import config, db
from .release import REPO

log = logging.getLogger('studio.freshness')
STATE = 'versions:fresh'
TZ = zoneinfo.ZoneInfo('Europe/Sofia')
RAW = f'https://raw.githubusercontent.com/{REPO}/main'
LOCKS = {'Студия': 'studio/requirements.lock', 'сервер монтажа': 'worker/requirements.lock'}
BROWSER_DAYS = 60
RX_PIN = re.compile(r'^([a-z0-9][a-z0-9._-]*)==([^\s\\]+)', re.I | re.M)


def _json(url: str, body: dict | None = None):
    r = httpx.request('POST' if body is not None else 'GET', url, json=body, timeout=40, follow_redirects=True, headers={'User-Agent': 'bez-skazok-studio'})
    r.raise_for_status()
    return r.json()


def _ver(s) -> tuple:
    m = re.search(r'\d+(?:\.\d+)+', str(s or ''))
    return tuple(int(x) for x in m.group(0).split('.')) if m else ()


def _text(v: tuple) -> str:
    return '.'.join(map(str, v))


def running(ws: str = config.WORKSPACE) -> dict:
    """Что работает на сервере — из описи (host:inventory)."""
    d = (db.get_setting('host:inventory', None, ws) or {}).get('docker') or {}
    out = {'docker': _ver(d.get('version'))}
    for c in d.get('containers') or []:
        env = (c.get('env') or {}).get('values') or {}
        if c.get('service') in ('n8n', 'postgres', 'caddy'):
            out[c['service']] = _ver(env.get('PG_VERSION') or env.get('CADDY_VERSION') or c.get('image_version') or c.get('image'))
    return out


def newest() -> dict:
    """Что вышло. Источник не ответил — его просто нет в ответе."""
    out = {}
    for name, fn in (('n8n', lambda: _json('https://registry.npmjs.org/-/package/n8n/dist-tags').get('release-v2')),
                     ('postgres', lambda: next(f"{x['major']}.{x['latestMinor']}" for x in _json('https://www.postgresql.org/versions.json') if str(x['major']) == '16')),
                     ('caddy', lambda: _json('https://api.github.com/repos/caddyserver/caddy/releases/latest')['tag_name']),
                     ('docker', lambda: _json('https://api.github.com/repos/moby/moby/releases/latest')['tag_name'])):
        try:
            v = _ver(fn())
            if v:
                out[name] = v
        except Exception as e:  # noqa
            log.info('свежие версии: %s — %s', name, str(e)[:160])
    return out


def pins(ws: str = config.WORKSPACE) -> dict:
    """{'Студия': {библиотека: версия}, 'сервер монтажа': {…}} — из описи сервера. Код на GitHub закрыт (02.01.2027); описи с версиями ещё нет — как раньше,
    из открытого репозитория."""
    got = ((db.get_setting('host:inventory', None, ws) or {}).get('repo') or {}).get('locks') or {}
    if any(got.values()):
        return got
    for where, path in LOCKS.items():
        try:
            r = httpx.get(f'{RAW}/{path}', timeout=40, follow_redirects=True)
        except httpx.HTTPError as e:
            log.info('список библиотек (%s): %s', where, type(e).__name__)
            continue
        if r.status_code == 200:
            got[where] = dict(RX_PIN.findall(r.text))
    return got


def browser(now: dt.datetime) -> dict | None:
    """Браузер, которым сервер монтажа снимает сайты: старше BROWSER_DAYS и вышел новее → строка для todo."""
    have = (pins().get('сервер монтажа') or {}).get('playwright')
    if not have:
        return None
    d = _json('https://pypi.org/pypi/playwright/json')
    new, born = d['info']['version'], dt.datetime.fromisoformat(d['releases'][have][0]['upload_time_iso_8601'].replace('Z', '+00:00'))
    return {'what': 'browser', 'have': have, 'new': new} if (now - born).days > BROWSER_DAYS and _ver(new) > _ver(have) else None


def holes() -> list:
    """Известные уязвимости в закреплённых библиотеках → [{lib, version, where, ids, fixed}]."""
    have = {}
    for where, libs in pins().items():
        for n, v in libs.items():
            have.setdefault((n.lower(), v), []).append(where)
    if not have:
        return []
    keys, out = sorted(have), []
    res = _json('https://api.osv.dev/v1/querybatch', {'queries': [{'package': {'name': n, 'ecosystem': 'PyPI'}, 'version': v} for n, v in keys]}).get('results') or []
    for (n, v), r in zip(keys, res):
        ids = [x['id'] for x in (r or {}).get('vulns') or []]
        if ids:
            out.append({'lib': n, 'version': v, 'where': ', '.join(have[(n, v)]), 'ids': ids[:5]})
    return out


def check(ws: str = config.WORKSPACE, now: dt.datetime | None = None) -> dict:
    now = now or dt.datetime.now(dt.timezone.utc)
    have, new, errors, bad = running(ws), newest(), [], []
    try:
        bad = holes()
    except Exception as e:  # noqa
        errors.append('уязвимости библиотек не проверились: ' + str(e)[:120])
    todo = [{'what': k, 'have': _text(have[k]), 'new': _text(v)} for k, v in new.items() if have.get(k) and v > have[k]]
    try:
        todo += [b for b in [browser(now)] if b]
    except Exception as e:  # noqa
        errors.append('браузер сервера монтажа не проверился: ' + str(e)[:120])
    out = {'at': now.isoformat(timespec='seconds'), 'have': {k: _text(v) for k, v in have.items() if v}, 'new': {k: _text(v) for k, v in new.items()},
           'todo': todo, 'holes': bad, 'errors': errors + [f'{k}: источник не ответил' for k in ('n8n', 'postgres', 'caddy', 'docker') if k not in new]}
    db.set_setting(STATE, {**(db.get_setting(STATE, None, ws) or {}), **out}, ws)
    return out


NAME = {'n8n': 'n8n', 'postgres': 'Postgres', 'caddy': 'Caddy', 'docker': 'Docker', 'browser': 'Браузер сервера монтажа'}
WHY = {'n8n': ' — исправления безопасности', 'browser': ' — нашему больше двух месяцев, а им открываются чужие сайты'}


def message(r: dict) -> str:
    lines = [f"• {NAME[t['what']]} {t['have']} → {t['new']}" + WHY.get(t['what'], '') for t in r['todo']]
    lines += [f"• библиотека {h['lib']} {h['version']} ({h['where']}) — известная уязвимость" for h in r['holes'][:6]]
    if len(r['holes']) > 6:
        lines.append(f"• и ещё библиотек с уязвимостями: {len(r['holes']) - 6}")
    return '🔧 Вышли обновления для сервера:\n' + '\n'.join(lines) + '\nНапиши Claude «обнови версии» — вечером, после публикации.' if lines else ''


def tick(ws: str = config.WORKSPACE, now: dt.datetime | None = None) -> str | None:
    """Понедельник после 11:00 по Софии, раз в неделю. То же самое, что в прошлый раз, повторяем: значит, ещё не поставили."""
    now = now or dt.datetime.now(dt.timezone.utc)
    here, st = now.astimezone(TZ), db.get_setting(STATE, None, ws) or {}
    if here.weekday() != 0 or here.hour < 11 or st.get('week') == f'{here:%G-%V}':
        return None
    text = message(check(ws, now))
    db.set_setting(STATE, {**(db.get_setting(STATE, None, ws) or {}), 'week': f'{here:%G-%V}'}, ws)
    if text:
        db.notify(text, 'alert', ws)
    return 'said' if text else 'ok'


def loop() -> None:
    time.sleep(240)
    while True:
        try:
            tick()
        except Exception:   # фоновая задача не должна падать навсегда
            log.exception('проверка свежих версий сорвалась')
        time.sleep(1800)
