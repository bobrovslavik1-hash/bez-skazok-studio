"""Плашка «подпишись» (29.12, задача 100): в длинном выпуске — на третьей минуте, а не на 45-й секунде; в коротком — как раньше.
Место — на ведущем, не на вставке; ведущий сам зовёт подписаться — плашка на его словах.
Запуск: python3 worker/tests/cta_time_test.py"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ.setdefault('MEDIA_DIR', tempfile.mkdtemp())
os.environ.setdefault('STATE_DIR', tempfile.mkdtemp())
import app  # noqa: E402

bad = 0


def ok(c, t, extra=''):
    global bad
    print(('ok   ' if c else 'ОШИБКА  ') + t + ('  ' + str(extra) if extra and not c else ''))
    bad += 0 if c else 1


ins = lambda *q: [{'at_ms': int(a * 1000), 'dur_ms': int(d * 1000)} for a, d in q]  # noqa: E731
srt = lambda t, x: '1\n%s --> %s\n%s\n\n' % (t, t.replace(',000', ',900'), x)  # noqa: E731
a = app.cta_time('', [], 1350, 3.6)
ok(a == 150.0, 'выпуск на 22 минуты — на третьей минуте', a)
a = app.cta_time('', ins((148, 9), (158, 6)), 1350, 3.6)
ok(164.5 <= a <= 180, 'там стоят вставки — сразу за ними, на ведущем', a)
a = app.cta_time('', [], 660, 3.6)
ok(a == 150.0, 'выпуск на 11 минут — тоже на третьей', a)
a = app.cta_time('', [], 170, 0)
ok(abs(a - 170 * .22) < .6, 'ролик на три минуты — как раньше', a)
a = app.cta_time(srt('00:09:20,000', 'Подписывайтесь, если это важно'), [], 1350, 3.6)
ok(a == 560.0, 'сам зовёт подписаться — на его словах', a)
ok(app.cta_time('', [], 30, 0) is None, 'совсем короткий — без плашки')
print('Всё ОК' if not bad else 'ОШИБОК: %d' % bad)
sys.exit(1 if bad else 0)
