"""Короткие новости (24.12, задача 83): заголовок сюжета, лицо и карточка не закрывают друг друга.
На стенде было видно: плашка «3/5 | Тернополь …» ложилась на лицо в круглом окне, на карточке закрывала источник и кавычку цитаты, а длинный
заголовок рвался посреди слова («войска через Европу з…»). Теперь: рядом с окном — узкая плашка справа, карточка опускает содержимое, заголовок
сначала мельче, не влез — режется по словам.
Запуск: python3 worker/tests/vertical_look_test.py"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

import vertical as v  # noqa: E402

fails = 0
tmp = tempfile.mkdtemp(prefix='vlook_')


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)) if extra else ''))
    fails += 0 if cond else 1


dr = ImageDraw.Draw(Image.new('RGB', (10, 10)))
f = v.pil_font(64, 'bold')
two = v._wrap('«Военный Шенген»: войска через Европу за пять дней без разрешений и проверок на границах', f, 860, dr, 2)
check(two[-1].endswith('…') and two[-1][:-1].split()[-1] in 'войска через Европу за пять дней без разрешений и проверок на границах'.split(), 'обрезка по словам', two)
check(v._wrap('Пять областей без света, Тернополь без электричества', f, 860, dr, 2)[-1] == 'света, Тернополь…', 'предлог в конце не остаётся')
check(v._wrap('Краматорск без света', f, 860, dr, 2) == ['Краматорск без света'], 'короткий заголовок — как был')
check(v._wrap('Днепропетровско-Запорожское направление', f, 700, dr, 4) == ['Днепропетровско-', 'Запорожское', 'направление'], 'длинное слово — по дефису')

T = ['Краматорск: город без света и воды', '«Военный Шенген»: войска через Европу за пять дней', 'Пять областей без света, Тернополь без электричества',
     'Днепропетровщина: 14 погибших за одну ночь', 'Днепропетровско-Запорожское направление']
PL = ['Краматорск', '', 'Тернополь', 'Днепропетровская область, Никополь', '']
card = v.card_png(os.path.join(tmp, 'q.png'), v.default_preset(), 'quote', {'text': 'Сегодня танки могут задерживаться на границах до сорока пяти дней',
                                                                           'author': 'замминистра', 'source': 'Kyiv Independent'}, theme='dark')
blank = v.card_png(os.path.join(tmp, 'b.png'), v.default_preset(), 'quote', {}, theme='dark')


def rows_of_text(a, b):
    """Строки, где карточка отличается от пустой такой же: (первая, последняя)."""
    d = np.abs(np.asarray(Image.open(a).convert('RGB')).astype(int) - np.asarray(Image.open(b).convert('RGB')).astype(int)).max((1, 2))
    y = np.flatnonzero(d > 40)
    return int(y[0]), int(y[-1])


for style in ('red', 'white', 'dark'):
    P = json.loads(json.dumps(v.default_preset()))
    P['plates']['style'] = style
    win = P['layouts']['window']['window']
    st = [{'t0': i * 10.0, 'title': T[i], 'place': PL[i]} for i in range(5)]
    segs = [{'t0': i * 10.0, 't1': i * 10.0 + 10, 'layout': ('window', 'card', 'host', 'split', 'card')[i],
             'insert': {'path': card, 'kind': 'card'} if i in (1, 4) else {'path': card, 'kind': 'image'} if i != 2 else None} for i in range(5)]
    A = v.build_assets({'stories': st, 'segments': [dict(s, insert=s['insert'] or {}) for s in segs]}, P, os.path.join(tmp, style))
    side = v.side_x(P)
    for s in A['stories']:
        w, h = Image.open(s['plate_n']).size
        ok = s['nx'] >= win['x'] + win['d'] + win['ring'] and s['nx'] + w <= v.W - side + 2 and win['y'] - 30 <= s['ny'] and s['ny'] + h <= win['y'] + win['d'] + 60
        if not ok:
            check(False, f'{style}: узкая плашка справа от окна', (s['nx'], s['ny'], w, h))
        w, h = Image.open(s['plate']).size
        if side + w > v.W - side + 2:
            check(False, f'{style}: широкая плашка в полях', w)
    fn = v.overlays_fn({'stories': st, 'segments': segs}, P, A, True)
    used = [next(o for o in fn(dict(s, insert=s['insert'] or {}), 10.0) if o.get('fade'))['png'] for s in segs]
    check([os.path.basename(x) for x in used] == ['plate_1n.png', 'plate_2.png', 'plate_3.png', 'plate_4.png', 'plate_5.png'], f'{style}: рядом с окном — узкая, дальше обычная', used)
    low = v.low_card(segs[1], P, A, tmp, 1)
    lowb = v.low_card(dict(segs[1], insert={'path': blank, 'kind': 'card'}), P, A, tmp, 2)
    y0, y1 = rows_of_text(low, lowb)
    bottom = P['plates'].get('story_y', 300) + A['stories'][1]['ph']
    subs_top = P['layouts']['card']['subs']['y'] - 2 * P['subs']['line_px']
    check(y0 >= bottom + 10 and y1 <= subs_top, f'{style}: карточка целиком между плашкой и субтитрами', (bottom, y0, y1, subs_top))
    late = dict(segs[1], t0=13.0)     # плашка уже ушла
    check(v.low_card(late, P, A, tmp, 3) is None and v.low_card(segs[0], P, A, tmp, 4) is None and v.low_card(segs[2], P, A, tmp, 5) is None, f'{style}: без плашки и не карточку не трогаем')
import rehearse  # noqa: E402
check(rehearse.cover_line('Чернигов: удар по торговому центру') == 'ЧЕРНИГОВ: УДАР', 'обложка репетиции — целыми словами, без предлога в конце')
print('ИТОГ:', 'всё хорошо' if not fails else f'ошибок: {fails}')
sys.exit(1 if fails else 0)
