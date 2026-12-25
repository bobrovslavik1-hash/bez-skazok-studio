"""Входы сервисов: живы ли и когда кончатся (studio/app/loginhealth.py, 25.12, задача 84) — n8n, Meta и Telegram подставные.
Google: старый и свежий — «In production»; молодой — ждём; не обновлялся — idle. Facebook: срок доступа к данным; недействителен. Threads: продлевается сам, не продлился —
предупреждение за 14 дней. Telegram: бот отозван. Одно и то же — не чаще раза в 3 дня; ключей в ответе и в базе нет; сервис не ответил — не тревога.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=ci_loginhealth python3 studio/tests/loginhealth_check.py"""
import datetime as dt
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
os.environ.setdefault('STUDIO_SECRET', 'тест-секрет-студии-1234567890')
from app import config, db, loginhealth as lh, meta, n8n, telegram, vault  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'), os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
fails = 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + ('' if cond else f'  {str(extra)[:700]}'))
    fails += 0 if cond else 1


NOW = dt.datetime(2026, 12, 25, 9, 0, tzinfo=dt.timezone.utc)      # 11:00 по Софии
iso = lambda **k: (NOW - dt.timedelta(**k)).isoformat()      # noqa: E731
db.x('TRUNCATE studio_outbox')
db.x("DELETE FROM studio_settings WHERE key LIKE 'meta:%%' OR key LIKE 'telegram%%' OR key IN ('logins:health', 'meta_app')")
n8n.credentials = lambda: [
    {'id': '1', 'name': 'YouTube — Без сказок', 'type': 'youTubeOAuth2Api', 'created_at': iso(days=30), 'updated_at': iso(hours=1)},
    {'id': '2', 'name': 'YouTube — новый', 'type': 'youTubeOAuth2Api', 'created_at': iso(days=3), 'updated_at': iso(hours=1)},
    {'id': '3', 'name': 'Таблицы — забытый', 'type': 'googleSheetsOAuth2Api', 'created_at': iso(days=30), 'updated_at': iso(days=12)},
    {'id': '4', 'name': 'Pixabay', 'type': 'httpHeaderAuth', 'created_at': iso(days=30), 'updated_at': iso(days=30)}]
FB = {'is_valid': True, 'expires_at': 0, 'data_access_expires_at': int((NOW + dt.timedelta(days=60)).timestamp())}
CALLS = []


def meta_call(method, url, params=None, **k):
    CALLS.append(url)
    if FB.get('boom'):
        raise meta.MetaError('сеть access_token=SECRETTOKEN')
    return {'data': dict(FB)}


meta._call, TG = meta_call, {'dead': False}


def tg_call(token, method, *a, **k):
    if TG['dead']:
        raise telegram.TgError('Unauthorized')
    return {'username': 'kanal_bot'}


telegram._call = tg_call
db.set_setting('meta_app', {'app_id': '777'})
vault.put(meta.SECRET_KEY['facebook'], 'app-secret-SECRET', 'тест')
db.set_setting(meta.ckey('facebook', 'news'), {'page_id': 'p', 'pages': [{'id': 'p', 'name': 'Без сказок', 'enc': vault.seal('PAGE-SECRET')}]})


def threads(days):
    db.set_setting(meta.ckey('threads', 'news'), {'username': 'bez', 'enc': vault.seal('TH-SECRET'), 'expires_at': (NOW + dt.timedelta(days=days)).isoformat(), 'refreshed_at': iso(days=1)})


threads(55)
db.set_setting(telegram._key('news') if hasattr(telegram, '_key') else 'telegram_channel', {'enc': vault.seal('TG-SECRET'), 'chat': {'title': 'Канал'}})
r = lh.check(now=NOW)
by = {x['name']: x for x in r['logins']}
check(by['YouTube — Без сказок']['state'] == 'ok' and 'In production' in by['YouTube — Без сказок']['text'], 'Google: старый и обновляется — режим «In production»', by)
check(by['YouTube — новый']['state'] == 'young' and '5 дн' in by['YouTube — новый']['text'], 'Google: моложе недели — рано судить', by['YouTube — новый'])
check(by['Таблицы — забытый']['state'] == 'idle' and 'Pixabay' not in by, 'Google: давно не обновлялся — видно; чужие входы не смешиваем', by)
fb = by['Facebook «Без сказок» (news)']
check(fb['state'] == 'ok' and fb['days_left'] in (59, 60), 'Facebook: до какого числа Meta даёт доступ к данным', fb)
check(by['Threads bez (news)']['days_left'] in (54, 55) and by['Telegram-канал «Канал» (news)']['state'] == 'ok', 'Threads и Telegram-канал', by)
check(r['problems'] == [], 'всё в порядке — говорить не о чем', r['problems'])
raw = json.dumps(r, ensure_ascii=False) + json.dumps(db.get_setting(lh.STATE), ensure_ascii=False)
check('SECRET' not in raw, 'ключей в ответе и в базе нет')
db.x("DELETE FROM studio_settings WHERE key = 'logins:health'")
said = lambda: [x['text'] for x in db.q('SELECT text FROM studio_outbox ORDER BY id')]      # noqa: E731
check(lh.tick(now=NOW.replace(hour=5)) is None, 'до 10 утра молчит')
check(lh.tick(now=NOW) == 'ok' and lh.tick(now=NOW + dt.timedelta(hours=2)) is None and said() == [], 'раз в сутки, без сообщений')
threads(9)
FB['is_valid'] = False
TG['dead'] = True
check(lh.tick(now=NOW + dt.timedelta(days=1)) == 'said' and len(said()) == 1, 'кончаются — одно сообщение на всё', said())
t = said()[0]
check('Threads bez' in t and 'Facebook' in t and 'Telegram-канал' in t and 'Переподключить' in t and '03.01' in t, 'в нём — что, когда и куда нажать', t)
check(lh.tick(now=NOW + dt.timedelta(days=2)) == 'ok' and len(said()) == 1, 'назавтра то же самое не повторяет')
check(lh.tick(now=NOW + dt.timedelta(days=5)) == 'said' and len(said()) == 2, 'через три дня — напоминает')
FB.update(is_valid=True, boom=True)
r = lh.check(now=NOW)
fb = next(x for x in r['logins'] if x['kind'] == 'facebook')
check(fb['state'] == 'unknown' and 'SECRETTOKEN' not in json.dumps(r) and not any('Facebook' in p for p in r['problems']), 'Meta не ответила — не тревога, ключа в тексте ошибки нет', fb)
db.close()
print('ИТОГ:', 'всё прошло' if not fails else f'ошибок {fails}')
sys.exit(1 if fails else 0)
