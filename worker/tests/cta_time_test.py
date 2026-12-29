"""Плашка «подпишись» (29.12, задача 100): в длинном выпуске — на третьей минуте, а не на 45-й секунде; в коротком — как раньше.
Место — на ведущем, не на вставке; ведущий сам зовёт подписаться — плашка на его словах.
И первая минута длинного: писк или непроверенная склейка — отдельной строкой в «Проверь файл» до публикации.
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
R = [{'at_ms': 17400, 'why': 'слышен повтор «на»', 'prio': 4}, {'at_ms': 30000, 'why': 'вставка №7 — место под вопросом', 'prio': 3}, {'at_ms': 41000, 'why': 'твой вырез', 'prio': 1},
     {'at_ms': 75000, 'why': 'вырезал дубль — проверь склейку', 'prio': 4}]
a = app.first_minute(R, [(42.3, 42.8), (300, 300.4)], 1350)
ok(a == 'в первой минуте запинка или склейка (0:17), писк (0:42) — послушай до публикации: начало слышат почти все', 'первая минута: запинка и писк — одной строкой, остальное не мешаем', a)
ok(app.first_minute(R[1:], [(300, 300.4)], 1350) == '' and app.first_minute(None, None, 1350) == '', 'в первой минуте чисто — молчим')
ok(app.first_minute(R, [(5, 5.4)], 170) == '', 'короткий ролик — не сюда')
ok(app.first_minute([{'at_ms': 17100, 'why': 'слышен повтор'}, {'at_ms': 17800, 'why': 'неразборчиво на склейке'}, {'at_ms': None, 'why': None}], [], 1350).count('0:17') == 1, 'два замечания об одной секунде — одно место')
print('Всё ОК' if not bad else 'ОШИБОК: %d' % bad)
sys.exit(1 if bad else 0)
