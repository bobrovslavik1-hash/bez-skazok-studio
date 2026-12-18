"""Сторож входа в Студию (18.12, задача 62, «кибербезопасность без действий Алекса»).

- Вход из нового места: страна и провайдер (сеть, AS) адреса, с которого ещё не входили под этим логином, — сообщение в Telegram
  (кто, откуда, браузер; «если это не ты — смени пароль»). Мобильный интернет меняет адрес часто, поэтому сравниваем не адрес,
  а пару «страна + провайдер». При первом запуске прошлые входы из журнала действий запоминаются без сообщений.
- Подбор пароля: адрес упёрся в лимит неверных паролей (auth.too_many_attempts) — одно сообщение на адрес раз в 6 часов.
Страна и провайдер — бесплатный ip-api.com (без ключа). Всё — в фоне: вход не ждёт ответа. Ошибка — тихо в лог, вход работает.
"""
import datetime as dt
import ipaddress
import json
import logging
import threading
import time
import urllib.request

from . import config, db

log = logging.getLogger('studio.loginwatch')
SEEN = 'sec:login_seen'      # {login: [{cc, net, first, last, ip}]}
GEO = {}                      # ip → (время, данные) — кэш в памяти
_BRUTE: dict = {}             # ip → когда сообщали о подборе
_lock = threading.Lock()


def public(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip)
        return not (a.is_private or a.is_loopback or a.is_link_local or a.is_reserved)
    except ValueError:
        return False


def lookup(ips: list) -> dict:
    now, out, need = time.time(), {}, []
    for ip in dict.fromkeys(ips):
        if not public(ip):
            continue
        c = GEO.get(ip)
        if c and now - c[0] < 7 * 86400:
            out[ip] = c[1]
        else:
            need.append(ip)
    for i in range(0, len(need), 100):
        try:
            req = urllib.request.Request('http://ip-api.com/batch?fields=status,query,country,countryCode,city,isp,org,as',
                                         data=json.dumps(need[i:i + 100]).encode(), headers={'Content-Type': 'application/json'})
            for r in json.load(urllib.request.urlopen(req, timeout=6)):
                if r.get('status') == 'success':
                    g = {'cc': r.get('countryCode') or '?', 'country': r.get('country') or '', 'city': r.get('city') or '',
                         'isp': r.get('isp') or r.get('org') or '', 'net': (r.get('as') or '').split(' ')[0] or (r.get('isp') or '?')}
                    GEO[r['query']] = (now, g)
                    out[r['query']] = g
        except Exception as e:   # noqa — без страны вход всё равно работает
            log.info('ip-api: %s', e)
    return out


def where(g: dict | None) -> str:
    return ', '.join(x for x in ((g or {}).get('country'), (g or {}).get('city'), (g or {}).get('isp')) if x) or 'страна неизвестна'


def _seed(ws: str) -> dict:
    """Первый раз: прошлые удачные входы из журнала действий (90 дней) — уже «свои» места, без сообщений."""
    rows = db.q("SELECT actor, detail->>'ip' AS ip, max(at) AS at FROM studio_audit WHERE workspace_id = %s AND action = 'login' "
                "AND at > now() - interval '90 days' AND detail ? 'ip' GROUP BY 1, 2", (ws,))
    g = lookup([r['ip'] for r in rows if r['ip']])
    seen: dict = {}
    for r in rows:
        x = g.get(r['ip'])
        if not x:
            continue
        lst = seen.setdefault(str(r['actor']).lower(), [])
        if not any(s['cc'] == x['cc'] and s['net'] == x['net'] for s in lst):
            lst.append({'cc': x['cc'], 'net': x['net'], 'first': r['at'].isoformat(), 'last': r['at'].isoformat(), 'ip': r['ip']})
    return seen


def check_login(login: str, ip: str, ua: str = '', ws: str = config.WORKSPACE) -> str | None:
    """Удачный вход: новое место (страна + провайдер) — сообщение. Возвращает текст сообщения или None."""
    if not public(ip):
        return None
    with _lock:
        seen = db.get_setting(SEEN, None, ws)
        if seen is None:
            seen = _seed(ws)
        g = lookup([ip]).get(ip)
        if not g:
            db.set_setting(SEEN, seen, ws)
            return None
        lst = seen.setdefault(login.lower(), [])
        now = dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')
        hit = next((s for s in lst if s['cc'] == g['cc'] and s['net'] == g['net']), None)
        if hit:
            hit['last'], hit['ip'] = now, ip
            db.set_setting(SEEN, seen, ws)
            return None
        first_ever = not lst
        lst.append({'cc': g['cc'], 'net': g['net'], 'first': now, 'last': now, 'ip': ip})
        seen[login.lower()] = lst[-30:]
        db.set_setting(SEEN, seen, ws)
    if first_ever:
        return None   # самый первый вход под этим логином — запомнили, не тревожим
    br = _browser(ua)
    return (f'🔐 Вход в Студию из нового места: логин {login}, адрес {ip} ({where(g)}){", " + br if br else ""}. '
            'Если это не ты — смени пароль: Студия → «Настройки» → «Сменить пароль», и напиши Claude «чужой вход в Студию».')


def _browser(ua: str) -> str:
    ua = ua or ''
    os_ = next((n for k, n in (('iPhone', 'iPhone'), ('Android', 'Android'), ('Windows', 'Windows'), ('Mac OS', 'Mac'), ('Linux', 'Linux')) if k in ua), '')
    br = next((n for k, n in (('Edg/', 'Edge'), ('OPR/', 'Opera'), ('Chrome/', 'Chrome'), ('Firefox/', 'Firefox'), ('Safari/', 'Safari')) if k in ua), '')
    return ' '.join(x for x in (br, os_) if x)


def check_brute(ip: str, login: str, fails: int) -> str | None:
    """Адрес упёрся в лимит неверных паролей — одно сообщение на адрес раз в 6 часов."""
    now = time.time()
    with _lock:
        if now - _BRUTE.get(ip, 0) < 6 * 3600:
            return None
        _BRUTE[ip] = now
    g = lookup([ip]).get(ip)
    return (f'⚠️ Кто-то подбирает пароль к Студии: адрес {ip} ({where(g)}), {fails} неверных паролей, пробовал логин «{login[:40]}». '
            'Адрес заблокирован на час. Если это не ты — ничего делать не надо; если ты — подожди час.')


def background(fn, *args) -> None:
    """Проверка и сообщение в фоне: вход не ждёт ip-api."""
    def go():
        try:
            txt = fn(*args)
            if txt:
                db.notify(txt, 'security')
        except Exception as e:   # noqa
            log.warning('сторож входа: %s', e)
    threading.Thread(target=go, daemon=True).start()
