"""Сторож входа в Студию (studio/app/loginwatch.py, 18.12, задача 62) и защита сервера — без сети и без базы.
1) Первый запуск: прошлые входы из журнала — свои места без сообщений; вход оттуда же — тихо; из новой страны / сети — сообщение
   (адрес, страна, провайдер, браузер, что делать); внутренний адрес — тихо; самый первый вход под логином — тихо.
2) Подбор пароля: сообщение один раз на адрес за 6 часов.
3) auth.too_many_attempts: 8 за 5 минут или 15 за час — закрыто.
4) deploy/security_watch.py --selftest (разбор журнала SSH, недельная сводка, отчёт).
Запуск: python3 studio/tests/loginwatch_check.py"""
import datetime as dt
import importlib.util
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import auth, db, loginwatch as lw  # noqa: E402

ok = True


def check(name, cond, extra=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
    ok = ok and bool(cond)


S = {}
db.get_setting = lambda k, d=None, *a: S.get(k, d)
db.set_setting = lambda k, v, *a: S.__setitem__(k, v)
now = dt.datetime.now(dt.timezone.utc)
AUDIT = [{'actor': 'alex', 'ip': '85.10.1.1', 'at': now - dt.timedelta(days=3)}, {'actor': 'alex', 'ip': '93.20.2.2', 'at': now - dt.timedelta(days=1)}]
db.q = lambda sql, p=None: AUDIT if 'studio_audit' in sql else []
FAKE = {'85.10.1.1': {'cc': 'BG', 'country': 'Болгария', 'city': 'Банско', 'isp': 'A1 Bulgaria', 'net': 'AS8866'},
        '85.10.9.9': {'cc': 'BG', 'country': 'Болгария', 'city': 'София', 'isp': 'A1 Bulgaria', 'net': 'AS8866'},
        '93.20.2.2': {'cc': 'BG', 'country': 'Болгария', 'city': 'Банско', 'isp': 'Vivacom', 'net': 'AS8717'},
        '45.9.9.9': {'cc': 'NL', 'country': 'Нидерланды', 'city': 'Амстердам', 'isp': 'Some Hosting', 'net': 'AS12345'}}
lw.lookup = lambda ips: {ip: FAKE[ip] for ip in ips if ip in FAKE}
UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit Version/18.0 Mobile/15E148 Safari/604.1'

check('прошлое место (тот же провайдер, другой адрес) — тихо', lw.check_login('alex', '85.10.9.9', UA) is None)
check('при первом запуске прошлые входы запомнены', len(S[lw.SEEN]['alex']) == 2, S.get(lw.SEEN))
t = lw.check_login('alex', '45.9.9.9', UA)
check('новая страна и сеть — сообщение', t and '45.9.9.9' in t and 'Нидерланды' in t and 'Сменить пароль' in t and 'Safari iPhone' in t, t)
check('второй раз оттуда же — тихо', lw.check_login('alex', '45.9.9.9', UA) is None)
check('внутренний адрес (Docker) — тихо', lw.check_login('alex', '172.18.0.5', UA) is None)
check('самый первый вход под новым логином — тихо', lw.check_login('guest', '45.9.9.9', UA) is None)
b1 = lw.check_brute('45.9.9.9', 'admin', 8)
check('подбор пароля — сообщение', b1 and 'подбирает пароль' in b1 and 'Нидерланды' in b1 and '8 неверных' in b1, b1)
check('подбор с того же адреса за 6 часов — тихо', lw.check_brute('45.9.9.9', 'admin', 9) is None)

auth._attempts.clear()
for _ in range(7):
    auth.note_failure('1.1.1.1')
check('7 неверных за 5 минут — ещё можно', not auth.too_many_attempts('1.1.1.1'))
auth.note_failure('1.1.1.1')
check('8 за 5 минут — закрыто', auth.too_many_attempts('1.1.1.1'))
auth._attempts['2.2.2.2'] = [time.time() - 600 - i * 120 for i in range(15)]
check('15 за час (реже, чем 8 за 5 минут) — закрыто', auth.too_many_attempts('2.2.2.2'))
auth._attempts['3.3.3.3'] = [time.time() - 4000 - i for i in range(30)]
check('старше часа не считаются', not auth.too_many_attempts('3.3.3.3'))

spec = importlib.util.spec_from_file_location('sw', os.path.join(HERE, '..', '..', 'deploy', 'security_watch.py'))
sw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sw)
check('deploy/security_watch.py --selftest', sw.selftest() == 0)
print('ВСЁ ОК' if ok else 'ЕСТЬ ОШИБКИ')
sys.exit(0 if ok else 1)
