"""Сцены с настоящей картинкой (28.12, задача 94): «Документ», «Персона», «Было — стало» — scenes/pics.py, заказ в spec.py, файлы вставок в sceny.give.
Лицо подставное (face), страница нарисована здесь же. Запуск: python worker/tests/pics_test.py (нужны gcc и кэш сцен)."""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), os.path.join(os.path.dirname(HERE), 'scenes')]
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

import pics  # noqa: E402
import sceny  # noqa: E402
import spec  # noqa: E402

F = os.path.join(os.path.dirname(HERE), 'fonts')
FONT = ImageFont.truetype(next(os.path.join(F, x) for x in sorted(os.listdir(F)) if 'Regular' in x and x.endswith('.ttf')), 34)
bad = []


def ok(name, cond, note=''):
    print(('✅ ' if cond else '❌ ') + name + (' — %s' % (note,) if not cond else ''))
    cond or bad.append(name)


def fails(f, *a):
    try:
        f(*a)
    except ValueError as e:
        return str(e)
    return ''


def page(path, marks=((4, 420, 1180), (5, 120, 640)), dark=False, w=1500, h=1000):
    """Скрин статьи: строки текста, жёлтый маркер под частью строк, ниже — флаг (жёлтый без букв)."""
    T = 'Предприятие сможет забронировать сто процентов работников за год'
    im, hl = Image.new('RGB', (w, h), (18, 18, 20) if dark else (255, 255, 255)), Image.new('RGB', (w, h), (255, 214, 10))
    d, e = ImageDraw.Draw(im), ImageDraw.Draw(hl)
    for n in range(12):
        y = 80 + n * 58
        for m, x0, x1 in marks:
            if m == n:
                d.rectangle((x0 - 12, y - 12, x1 + 12, y + 54), fill=(114, 98, 16) if dark else (255, 239, 157))
        d.text((120, y), T, font=FONT, fill=(225, 225, 225) if dark else (20, 20, 22))
        e.text((120, y), T, font=FONT, fill=(0, 0, 0))                    # под маркером буквы всегда чёрные — так его красит /screenshot
        for m, x0, x1 in marks:
            if m == n:
                im.paste(hl.crop((x0, y - 2, x1, y + 44)), (x0, y - 2))
    d.rectangle((120, 800, 900, 870), fill=(0, 87, 183))
    d.rectangle((120, 870, 900, 940), fill=(255, 213, 0))
    im.save(path)


with tempfile.TemporaryDirectory() as D:
    p = os.path.join(D, 'ins_07.png')
    page(p)
    im, box, n = pics.sheet(p)
    ok('на скрине найдены обе строки маркера, флаг — не маркер', len(box) == 8, box)
    ok('место строк верное', all(abs(a - b) < .012 for a, b in zip(box, [420 / 1500, 310 / 1000, 1180 / 1500, 356 / 1000, 120 / 1500, 368 / 1000, 640 / 1500, 414 / 1000])), box)
    ok('маркера на листе больше нет, буквы целы', im.getpixel((430, 316))[2] > 235 and min(im.crop((420, 312, 1180, 354)).convert('L').getextrema()) < 60 and im.getpixel((300, 900)) == (255, 213, 0), im.getpixel((430, 316)))
    ok('букв в выделенном — столько, сколько читать', 30 <= n <= 90, n)
    for name, kw, why in (('без маркера', {'marks': ()}, 'выделен'), ('тёмная страница', {'dark': True}, 'тёмный'), ('мелкий скрин', {'w': 600}, 'мелк')):
        q = os.path.join(D, 'x.png')
        page(q, **kw)
        ok('%s — «Документа» нет' % name, why in fails(pics.sheet, q), fails(pics.sheet, q))
    ok('нет файла — причина словами', 'нет картинки' in fails(pics.sheet, os.path.join(D, 'net.png')))

    # портрет
    ph = os.path.join(D, 'ins_09.jpg')
    Image.radial_gradient('L').resize((1300, 820)).convert('RGB').save(ph)
    was, one = pics.faces, [[600., 200., 180., 220.]]
    pics.faces = lambda im: one
    g = pics.portrait(ph)
    ok('портрет 4:5', g.size == (900, 1120), g.size)
    pics.faces = lambda im: one + [[100., 200., 150., 190.]]
    ok('двое на фото — неясно, кто из них: портрета нет', 'не один' in fails(pics.portrait, ph))
    pics.faces = lambda im: one + [[100., 200., 60., 70.]]
    ok('лицо в толпе за спиной не мешает', fails(pics.portrait, ph) == '')
    pics.faces = lambda im: []
    ok('лица нет — портрета нет', 'не видно' in fails(pics.portrait, ph))
    pics.faces = lambda im: [[600., 200., 50., 60.]]
    ok('лицо-крошка — портрета нет', 'мелк' in fails(pics.portrait, ph))
    pics.faces = lambda im: one

    # заказ
    P = {'t': 'person', 'photo': '9', 'name': 'Имя Фамилия', 'role': 'министр энергетики', 'items': ['два года в должности', 'трижды был в Брюсселе']}
    B = {'t': 'before', 'a': '9', 'b': '[7]', 'la2': '24 декабря', 'lb2': '28 декабря'}
    ok('заказы понятны и переживают JSON', all(spec.clean(json.loads(json.dumps(spec.clean(q)))) == spec.clean(q) and spec.clean(q) for q in (P, B, {'t': 'doc', 'photo': '7'})))
    ok('без номера фото или без дат заказа нет', not spec.clean(dict(P, photo='')) and not spec.clean(dict(B, la2='')) and not spec.clean(dict(B, b='9')) and not spec.clean({'t': 'doc'}))
    ok('«Документ» — только на скрине', sceny.order({'kind': 'screenshot', 'marker': '7', 'scene': {'t': 'doc'}})['photo'] == '7' and sceny.order({'kind': 'source_media', 'marker': '9', 'scene': {'t': 'doc'}}) is None
       and sceny.order({'kind': 'screenshot', 'marker': '7', 'scene': P}) is None and sceny.order({'kind': 'screenshot', 'marker': '7'}) is None)
    G = sceny.give({'201': {'spec': spec.clean(P)}, '7': {'spec': spec.clean({'t': 'doc', 'photo': '7'})}, '3': {'kind': 'number'}}, {'7': p})
    ok('файл фото, которого нет в плане, найден рядом', G['201']['spec']['files'] == {'9': ph} and G['7']['spec']['files'] == {'7': p}, G)

    # на место скрина и на свою метку
    sc = {'segments': [{'heading': 'Проба', 'text': 'Экипаж вернулся на Землю после десяти суток. Командир — Имя Фамилия, министр энергетики [201]. Он два года в должности и трижды был в Брюсселе. Правила бронирования '
                        'тем временем изменили. Предприятие сможет забронировать сто процентов работников, если передаст армии двенадцать процентов военнообязанных [7]. Документ вступит в силу после публикации, и тогда '
                        'бронь начнут пересматривать. Это касается энергетики, транспорта и связи, остальным придётся ждать решения министерства.'}],
          'inserts': [{'marker': '9', 'kind': 'source_media'}, {'marker': '7', 'kind': 'screenshot', 'scene': {'t': 'doc', 'title': 'Правила брони'}}, {'marker': '201', 'kind': 'callout', 'label': 'Фамилия', 'sub': 'министр', 'scene': P}]}
    r = sceny.rehearse(sc, ['201', '7'], False, {'9': ph, '7': p})
    ok('«Персона» и «Документ» встают, их успевают прочитать', all(v['ok'] and 3 <= v['secs'] <= 9 for v in r.values()) and [r['201']['scene'], r['7']['scene']] == ['person', 'doc'], r)
    r = sceny.rehearse(sc, ['201', '7'], False, {})
    ok('без файлов — не встают, причина понятна', all(not v['ok'] and 'карт' in v['why'] for v in r.values()), r)
    pics.faces = was
print('\n' + ('НЕ ТАК: ' + '; '.join(bad) if bad else 'всё верно'))
sys.exit(1 if bad else 0)
