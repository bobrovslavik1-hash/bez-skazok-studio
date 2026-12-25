"""Вся графика одним набором картинок (25.12, задача 84): карточки, карты, плашки, заставки, обложки — в конечном виде.
Нужна, когда меняется браузер или шрифты: снять до и после и сравнить глазами и по пикселям.
    python3 worker/tests/gallery.py ПАПКА             — внутри образа сервера монтажа (там браузер и шрифты те же, что в работе)
    python3 worker/tests/gallery.py ПАПКА движение    — ещё и кадры анимации тем же путём, каким их снимает монтаж (app.shoot)"""
import asyncio
import json
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.environ.get('WORKER_DIR') or os.path.dirname(HERE))
os.environ.setdefault('MEDIA_DIR', tempfile.mkdtemp())
os.environ.setdefault('STATE_DIR', tempfile.mkdtemp())
import app  # noqa: E402
import gfx  # noqa: E402

BRAND = {'brand_color': '#111111', 'accent_color': '#E53935', 'channel': 'Без сказок'}
CARDS = {
    'number': {'number': '1 240 000', 'label': 'человек остались без света', 'sub': 'в двенадцати областях', 'source': 'Минэнерго', 'date': '24.12'},
    'number_pct': {'number': '37%', 'label': 'рост цен на газ за год', 'source': 'Eurostat'},
    'quote': {'quote': 'Мы не будем обсуждать это без наших партнёров — ни сегодня, ни через месяц', 'label': 'Президент', 'source': 'Reuters'},
    'post': {'channel': 'Мэр Харькова', 'post_text': 'Ночью город снова атаковали. Есть попадания в жилой дом. Спасатели работают, количество пострадавших уточняется.', 'date': '24 декабря, 07:15'},
    'steps': {'label': 'Что решили в Брюсселе', 'diagram': ['Продлить санкции до июля', 'Дать кредит на 90 млрд', 'Ускорить поставки ПВО']},
    'bars': {'label': 'Поддержка по странам, млрд €', 'diagram': ['Германия: 28', 'Британия: 21', 'Франция: 9', 'Польша: 7']},
    'icon': {'icon': 'zap', 'label': 'Свет дают по графику', 'sub': 'по 4 часа через 4'},
    'card': {'title': 'Отсрочка для студентов старше 25', 'text': 'Рада проголосовала во втором чтении. Закон ждёт подписи.', 'source': 'Рада', 'eyebrow': 'Главное'},
}
COVER = {'lines': ['Краматорск', 'без света', 'в перемирие'], 'badge': '24.12', 'number': '60%', 'number_label': 'города без тепла', 'quote': 'Нам нечем греть дома', 'quote_by': 'мэр города',
         'post_text': 'Город без света третьи сутки', 'channel': 'Мэр'}


MOTION = (0, 4, 8, 12, 16, 20, 26, 32, 45, 60, 90, 120)     # какие кадры анимации сравнивать


async def main(out, motion=False):
    os.makedirs(out, exist_ok=True)
    pages = {}
    for theme in ('dark', 'light'):
        for name, d in CARDS.items():
            pages[f'{theme}_{name}'] = gfx.card(name.split('_')[0], d, BRAND, theme, 0)
    for name in ('number', 'quote', 'post', 'icon'):
        pages[f'var1_{name}'] = gfx.card(name, CARDS[name], BRAND, 'dark', 1)
    pages['chapter'] = gfx.chapter({'label': 'Краматорск без света', 'chapter_no': 2, 'kicker': 'Сюжет'}, BRAND, 60 * 3)
    pages['chapter_long'] = gfx.chapter({'label': 'Отсрочки для студентов: что изменится с января'}, BRAND, 60 * 3)
    pages['lower'] = gfx.lower({'label': 'Институт изучения войны', 'sub': 'ежедневная сводка', 'kicker': 'Источник'}, BRAND, 60 * 3)
    pages['callout'] = gfx.callout({'label': '−18°'}, BRAND, 60 * 3)
    for tpl in gfx.COVER_TEMPLATES:
        try:
            pages[f'cover_{tpl}'] = gfx.cover_page({**COVER, 'template': tpl}, BRAND)
        except Exception as e:  # noqa — шаблону не хватило фото: он проверяется в cover_templates_test
            print('пропуск', tpl, str(e)[:80])
    geo = {'lat': 48.7389, 'lon': 37.5844, 'name': 'Краматорск', 'country': 'UA'}
    for st in ('dark', 'light'):
        try:
            pages[f'map_{st}'] = gfx.locator_map({'place': 'Краматорск', 'label': 'Краматорск'}, geo, BRAND, 8.0, style=st)
        except Exception as e:  # noqa
            print('пропуск карты', st, repr(e)[:160])
    for name, html in pages.items():
        await app.shoot_png(html, os.path.join(out, name + '.png'))
    took = {}
    if motion:
        for name, html in pages.items():
            if name.startswith('cover_'):
                continue
            tmp, t0 = tempfile.mkdtemp(), time.time()
            n = await app.shoot(html, 8.0, tmp, transparent=name in ('lower', 'callout') or name.startswith('chapter'))
            took[name] = [n, round(time.time() - t0, 1)]
            for i in sorted({k for k in MOTION if k < n} | {n - 1}):
                shutil.copyfile(os.path.join(tmp, 'f_%04d.png' % i), os.path.join(out, 'кадр_%s_%03d.png' % (name, i)))
            shutil.rmtree(tmp, ignore_errors=True)
    b = await app.browser()
    json.dump({'browser': b.version, 'n': len(pages), 'took': took}, open(os.path.join(out, 'info.json'), 'w'))
    print('картинок', len(pages), 'браузер', b.version)
    await b.close()


if __name__ == '__main__':
    asyncio.run(main(sys.argv[1], len(sys.argv) > 2))
