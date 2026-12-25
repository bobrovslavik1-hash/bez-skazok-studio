"""Входы сервисов: живы ли и когда кончатся (25.12, задача 84: «проверить токены OAuth»).

Раз в сутки утром и по просьбе (MCP logins_health). Наружу — только имена, даты и состояние; ключей в ответе нет.
  • Google (YouTube, отчёты, Таблицы) — входы лежат в n8n. Доступ он обновляет сам каждый час. Опасность одна: приложение в Google Cloud в режиме
    «Testing» — тогда вход умирает ровно через 7 дней. Видно по датам: вход старше 8 дней и за последние двое суток обновлялся — значит, «In production».
  • Facebook — ключ страницы без срока, но доступ к данным Meta даёт на 90 дней от последнего входа. Спрашиваем у Meta (debug_token).
  • Threads, Instagram — 60 дней; Студия продлевает за 20 дней до конца (meta.loop). Осталось меньше 14 — продлить не выходит, говорим.
  • Telegram-канал — отвечает ли бот (getMe).
Нужен новый вход — одно сообщение в Telegram, повтор не чаще раза в 3 дня."""
import datetime as dt
import logging
import time
import zoneinfo

from . import config, db, meta, n8n, telegram, vault

log = logging.getLogger('studio.loginhealth')
STATE = 'logins:health'
TZ = zoneinfo.ZoneInfo('Europe/Sofia')
WARN_DAYS = 14
REPEAT_H = 72
GOOGLE = {'youTubeOAuth2Api', 'googleOAuth2Api', 'googleSheetsOAuth2Api', 'googleDriveOAuth2Api'}
NAMES = {'threads': 'Threads', 'instagram': 'Instagram', 'facebook': 'Facebook', 'telegram': 'Telegram-канал'}


def _now(now=None) -> dt.datetime:
    return now or dt.datetime.now(dt.timezone.utc)


def _when(x) -> dt.datetime | None:
    """Дата из ISO или секунд Unix; 0 и пусто — «без срока»."""
    if not x:
        return None
    if isinstance(x, (int, float)):
        return dt.datetime.fromtimestamp(x, dt.timezone.utc)
    try:
        d = dt.datetime.fromisoformat(str(x).replace('Z', '+00:00'))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def _row(kind, name, state, text, until=None, now=None, **k) -> dict:
    left = (until - _now(now)).days if until else None
    return {'kind': kind, 'name': name, 'state': state, 'text': text, 'until': until.date().isoformat() if until else None, 'days_left': left, **k}


def google(now=None) -> list:
    """Входы Google в n8n: по датам создания и последнего обновления."""
    out = []
    for c in n8n.credentials():
        if c.get('type') not in GOOGLE:
            continue
        born, fresh = _when(c.get('created_at')), _when(c.get('updated_at'))
        if not born or not fresh:
            out.append(_row('google', c.get('name') or '', 'unknown', 'n8n не дал дат', now=now))
            continue
        age, idle = (_now(now) - born).days, (_now(now) - fresh).total_seconds() / 3600
        if idle > 48:
            r = ('idle', f'не обновлялся {int(idle // 24)} дн. — им не пользуются или вход слетел')
        elif age >= 8:
            r = ('ok', f'живёт {age} дн. и обновляется — приложение Google в режиме «In production», сам не кончится')
        else:
            r = ('young', f'входу {age} дн.: «Testing» или «In production» — станет видно через {8 - age} дн.')
        out.append(_row('google', c.get('name') or '', *r, now=now, created=born.date().isoformat(), refreshed=fresh.isoformat(timespec='minutes')))
    return out


def _debug(token: str, ws: str) -> dict:
    a, secret = db.get_setting(meta.APP_KEY['facebook'], {}, ws) or {}, vault.get(meta.SECRET_KEY['facebook'], ws)
    if not (token and a.get('app_id') and secret):
        return {}
    return (meta._call('GET', meta.GRAPH + '/debug_token', {'input_token': token, 'access_token': f"{a['app_id']}|{secret}"}) or {}).get('data') or {}


def social(ws: str = config.WORKSPACE, now=None) -> list:
    out = []
    for did in meta.dir_ids(ws):
        fb = meta.conn('facebook', did, ws)
        page = next((p for p in fb.get('pages') or [] if p['id'] == fb.get('page_id')), None)
        if page:
            title = f"Facebook «{page.get('name') or ''}» ({did})"
            try:
                d = _debug(vault.unseal(page.get('enc') or '') or '', ws)
                until = _when(d.get('expires_at')) or _when(d.get('data_access_expires_at'))
                if not d:
                    out.append(_row('facebook', title, 'unknown', 'нечем спросить Meta: нет ключа приложения', now=now))
                elif not d.get('is_valid'):
                    out.append(_row('facebook', title, 'dead', 'Meta говорит: вход недействителен', now=now))
                else:
                    out.append(_row('facebook', title, 'ok', 'действует' + ('; доступ к данным — до этой даты' if until and not d.get('expires_at') else ''), until, now))
            except Exception as e:  # noqa — Meta не ответила: это не «вход умер»
                out.append(_row('facebook', title, 'unknown', 'Meta не ответила: ' + meta.clean(str(e))[:160], now=now))
        for kind in ('threads', 'instagram'):
            c = meta.conn(kind, did, ws)
            if c.get('enc'):
                until = _when(c.get('expires_at'))
                fresh = _when(c.get('refreshed_at'))
                out.append(_row(kind, f"{NAMES[kind]} {c.get('username') or ''} ({did})".replace('  ', ' '), 'ok' if not until or until > _now(now) else 'dead',
                                'продлевается сам' if until else 'без срока', until, now, refreshed=fresh.isoformat(timespec='minutes') if fresh else None))
        c = telegram._conn(ws, did)
        if c.get('enc'):
            title = f"Telegram-канал «{(c.get('chat') or {}).get('title') or ''}» ({did})"
            try:
                me = telegram._call(vault.unseal(c['enc']) or '', 'getMe')
                out.append(_row('telegram', title, 'ok', f"бот @{me.get('username') or '?'} отвечает", now=now))
            except telegram.TgError as e:
                dead = 'unauthorized' in str(e).lower() or '401' in str(e)
                out.append(_row('telegram', title, 'dead' if dead else 'unknown', 'бот не отвечает: ' + meta.clean(str(e))[:140], now=now))
    return out


def problem(r: dict) -> str:
    """Что сказать человеку; '' — всё в порядке."""
    if r['state'] == 'dead':
        return f"{r['name']}: вход не работает. Студия → «Подключения» → «Переподключить»."
    if r['kind'] in NAMES and r.get('days_left') is not None and r['days_left'] < WARN_DAYS:
        return f"{r['name']}: вход кончится {dt.date.fromisoformat(r['until']):%d.%m} (через {max(r['days_left'], 0)} дн.). Студия → «Подключения» → «Переподключить»."
    return ''


def check(ws: str = config.WORKSPACE, now=None) -> dict:
    now, rows = _now(now), []
    for name, fn in (('google', lambda: google(now)), ('social', lambda: social(ws, now))):
        try:
            rows += fn()
        except Exception as e:  # noqa
            log.warning('входы: %s — %s', name, e)
            rows.append(_row(name, name, 'unknown', 'не проверилось: ' + meta.clean(str(e))[:160], now=now))
    out = {'at': now.isoformat(timespec='seconds'), 'logins': rows, 'problems': [p for p in map(problem, rows) if p]}
    db.set_setting(STATE, {**(db.get_setting(STATE, None, ws) or {}), **out}, ws)
    return out


def tick(ws: str = config.WORKSPACE, now=None) -> str | None:
    """Раз в сутки после 10:00 по Софии: проверить; есть о чём — сказать (одно и то же — не чаще раза в 3 дня)."""
    now = _now(now)
    st = db.get_setting(STATE, None, ws) or {}
    if now.astimezone(TZ).hour < 10 or (st.get('at') and _when(st['at']).astimezone(TZ).date() == now.astimezone(TZ).date()):
        return None
    r, said = check(ws, now), {k: v for k, v in (st.get('said') or {}).items() if now - _when(v) < dt.timedelta(hours=REPEAT_H)}
    new = [p for p in r['problems'] if p.split(':')[0] not in said]
    if new:
        db.notify('🔑 Скоро понадобится вход заново:\n' + '\n'.join('• ' + p for p in new), 'alert', ws)
        said |= {p.split(':')[0]: now.isoformat() for p in new}
    db.set_setting(STATE, {**(db.get_setting(STATE, None, ws) or {}), 'said': said}, ws)
    return 'said' if new else 'ok'


def loop() -> None:
    time.sleep(180)
    while True:
        try:
            tick()
        except Exception:   # фоновая задача не должна падать навсегда
            log.exception('проверка входов сорвалась')
        time.sleep(1800)
