"""Обложки по 8 шаблонам (08.12, этап 2 плана): сервер рисует каждый шаблон из настоящих файлов выпуска.
Синтетический выпуск: запись ведущего (raw.mp4: лицо, «речь» гудками с паузами), снимки вставок, карта-вставка (mp4).
Проверяем: кадр ведущего выбирается и запоминается; карта — последний кадр вставки; фото по местам не повторяют
прошлую обложку (avoid); /cover отвечает 409, если для шаблона нет данных; все 8 шаблонов рисуются (картинки — в out/).
Запуск: python3 worker/tests/cover_templates_test.py   (нужны ffmpeg, Playwright с Chromium или COVER_TEST_CHROME=/путь/к/chrome)"""
import asyncio, json, os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ.setdefault('MEDIA_DIR', tempfile.mkdtemp())
os.environ.setdefault('STATE_DIR', tempfile.mkdtemp())
import app  # noqa: E402
import gfx  # noqa: E402

CHROME = os.environ.get('COVER_TEST_CHROME')
if CHROME:   # на стенде без Chromium от Playwright — системный Chrome
    async def _browser():
        if 'b' not in app.PW or not app.PW['b'].is_connected():
            from playwright.async_api import async_playwright
            app.PW['p'] = await async_playwright().start()
            app.PW['b'] = await app.PW['p'].chromium.launch(executable_path=CHROME, args=['--no-sandbox', '--disable-dev-shm-usage'])
        return app.PW['b']
    app.browser = _browser

EP = 'news-test-cover'
d = app.epdir(EP)
ins = app.epdir(EP, 'inserts')
OUT = os.environ.get('COVER_TEST_OUT') or os.path.join(tempfile.gettempdir(), 'cover_templates_test')
shutil.rmtree(OUT, ignore_errors=True)
os.makedirs(OUT)


def run(cmd):
    subprocess.run(cmd, check=True)


# снимки «из источников»: настоящие фото из scikit-image (pip install scikit-image) и одна «картинка с текстом» (ровный цвет)
from PIL import Image  # noqa: E402
import skimage  # noqa: E402
SK = os.path.join(os.path.dirname(skimage.__file__), 'data')
photos = []
for i, n in enumerate(['rocket.jpg', 'chelsea.png', 'motorcycle_left.png', 'camera.png', 'astronaut.png']):
    im = Image.open(os.path.join(SK, n)).convert('RGB')
    im = im.resize((im.width * 2, im.height * 2))
    p = os.path.join(ins, 'photo_%d.jpg' % i)
    im.save(p, quality=90)
    photos.append(p)
flat = os.path.join(ins, 'flat_text.png')
Image.new('RGB', (1200, 800), (230, 30, 40)).save(flat)

# лицо для записи ведущего — фото человека из scikit-image
face_src = os.path.join(SK, 'astronaut.png')
raw = os.path.join(d, 'raw.mp4')
if face_src and os.path.isfile(face_src):
    # 40 с: лицо, «речь» — гудки 0,3 с через 0,1 с тишины; вторая половина чуть размыта (лучший кадр — в первой)
    run(['ffmpeg', '-y', '-v', 'error', '-loop', '1', '-i', face_src, '-f', 'lavfi', '-i', 'sine=f=220:d=40', '-filter_complex',
         "[0:v]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,boxblur=enable='gt(t,20)':luma_radius=6,format=yuv420p[v];"
         "[1:a]volume=enable='lt(mod(t\\,0.4)\\,0.1)':volume=0[a]", '-map', '[v]', '-map', '[a]', '-t', '40', '-r', '25',
         '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', raw])
# карта-вставка: ролик, к концу которого появляется «точка» (последний кадр должен быть с ней)
mp = os.path.join(ins, 'map_1.mp4')
run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=0xe9e2d2:s=1920x1080:r=30:d=4', '-vf',
     "drawbox=x=900:y=500:w=120:h=120:color=red@1:t=fill:enable='gt(t,3)'", '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', mp])

# 1) кадр ведущего: оценка один раз, кадр сохраняется (после уборки записи «Пересобрать» берёт его)
if os.path.isfile(raw):
    f = app.host_frame(EP)
    assert f and f['w'] > 800 and f['hash'], f and {k: f[k] for k in ('w', 'h', 'x', 'y')}
    rank = json.load(open(os.path.join(d, 'out', 'cover_face.json')))
    assert rank and all(r['t'] < 21 for r in rank[:3]), ('лучшие кадры — из резкой половины', rank[:3])
    os.rename(raw, raw + '.bak')   # запись «убрали» — кадр остаётся
    assert app.host_frame(EP), 'кадр ведущего без записи'
    os.rename(raw + '.bak', raw)
    print('лицо: ок, лучшие', rank[:3])
else:
    print('лицо: нет фото человека — проверка пропущена')

# 2) карта: последний кадр вставки — с «точкой»
m = app.map_frame(mp, EP)
assert m and m['w'] == 1920, m
fr = Image.open(os.path.join(d, 'out', '_cover_map.jpg')).convert('RGB')
assert fr.getpixel((960, 560))[0] > 180 and fr.getpixel((960, 560))[1] < 90, fr.getpixel((960, 560))
assert app.map_frame('/etc/passwd', EP) is None
print('карта: ок')

# 3) места для фото: картинку-текст не берём, фото с прошлой обложки (avoid) — тоже, если есть другое
h0 = app.dhash(Image.open(photos[0]).convert('RGB'))
got = app.cover_slots([[flat, photos[0], photos[1]], [photos[2]], [photos[3], photos[4]]], EP, avoid=[h0])
assert [os.path.basename(x['path']) for x in got] == ['photo_1.jpg', 'photo_2.jpg', 'photo_3.jpg'], [x and x['path'] for x in got]
got = app.cover_slots([[flat]], EP)
assert got[0] and got[0]['path'] == flat, 'нет живых — берём что есть'
assert app.cover_slots([[]], EP) == [None]
# 29.12 (задача 100): снимки уже смотрел Claude — ровное небо не «картинка с текстом», берём по порядку; фото с прошлой обложки всё равно пропускаем
got = app.cover_slots([[flat, photos[1]], [photos[0], photos[2]]], EP, avoid=[h0], trust=True)
assert [os.path.basename(x['path']) for x in got] == ['flat_text.png', 'photo_2.jpg'], [x and x['path'] for x in got]
print('места для фото: ок')


# 4) все шаблоны через /cover + 409, когда данных нет
class Req:
    def __init__(self, b):
        self.b = b

    async def json(self):
        return self.b


B = {'episode_id': EP, 'label': 'Без сказок', 'date': '8 декабря', 'date_short': '8.12', 'brand': {'accent_color': '#E53935'}, 'small': True}
CASES = {
    'two_photos': dict(B, template='two_photos', color='#1E6FFF', lines=['Помощь Украине под угрозой', 'Взрыв в Сарове'], photos=photos[:2]),
    'main': dict(B, template='main', color='#FFD60A', lines=['США могут остановить помощь'], slots=[[photos[1]]]),
    'three': dict(B, template='three', color='#FFFFFF', lines=['Винница', 'КНДР', 'AfD'], slots=[[photos[0]], [photos[1]], [photos[2]]]),
    'number': dict(B, template='number', color='#FF7A1A', number='-24%', source='по данным Reuters', lines=['Бензин в России'], slots=[[photos[3]]]),
    'quote': dict(B, template='quote', color='#00C2E0', quote='Ничего. Ноль.', who='Зеленский о гарантиях 1994 года · The Telegraph', slots=[]),
    'post': dict(B, template='post', color='#E53935', lines=['Даже Z-каналы'],
                 post={'channel': 'Romanov Light', 'text': 'На фронте искусственно созданный профильным ведомством МО дефицит ударных дронов.',
                       'highlight': 'дефицит ударных дронов'}),
    'map': dict(B, template='map', color='#1E6FFF', lines=['США проверяют воздух'], map=mp),
}
CASES.update({   # 29.12 «Обложки по очереди»: ещё три вида
    'wide': dict(B, template='wide', color='#00C2E0', lines=['12 погибших за сутки', 'Отсрочки после 25'], slots=[[photos[4]]], v2=True),
    'circle': dict(B, template='circle', color='#E53935', lines=['Удар по Рязанскому НПЗ', 'Трамп: 24 часа'], slots=[[photos[2]], [photos[0], photos[4]]], v2=True),
    'half': dict(B, template='half', color='#FFD60A', lines=['197 дронов за ночь', 'Бронь за 1% в армию'], slots=[[photos[0]]], v2=True),
})
if os.path.isfile(raw):
    CASES['face'] = dict(B, template='face', color='#FFD60A', lines=['50 литров', 'и не больше'])


async def main():
    for name, body in CASES.items():
        res = await app.cover(Req(body))
        assert isinstance(res, dict) and res.get('template') == name and os.path.getsize(res['path']) > 20000, (name, res)
        assert res.get('small'), name
        shutil.copyfile(res['path'], os.path.join(OUT, name + '.jpg'))
        print('шаблон', name, ': ок,', res['bytes'] // 1024, 'КБ, фото', res['photos'])
    r = await app.cover(Req(dict(B, template='map', map='', lines=['x'])))
    assert getattr(r, 'status_code', 0) == 409, r
    r = await app.cover(Req(dict(B, template='three', lines=['a', 'b', 'c'], slots=[[photos[0]], [], []])))
    assert getattr(r, 'status_code', 0) == 409, r
    pv = await app.cover(Req(dict(CASES['number'], preview='alt1')))
    assert pv['path'].endswith('cover_alt1.jpg'), pv['path']
    old = await app.cover(Req(dict(B, lines=['Строка один', 'Строка два'], photos=photos[:2])))   # прежний вызов без шаблона
    assert old['template'] == 'two_photos' and old['path'].endswith('/out/cover.jpg'), old
    # 18.12 «Обложка v2» (задача 57): правый нижний угол (x > 1000, y > 590 на 1280×720) пустой — там YouTube пишет длительность ролика.
    # Без фото фон тёмный: в углу не должно быть ни одной светлой буквы; прежняя обложка с той же длинной строкой туда заходит
    long2 = ['12 погибших за сутки', 'Пробки на блокпостах Львова']
    zone = (1000, 590, 1280, 720)
    for v2, want_empty in ((True, True), (False, False)):
        res = await app.cover(Req(dict(B, template='two_photos', color='#E53935', lines=long2, photos=[], v2=v2, preview='zone%d' % v2)))
        im = Image.open(res['path']).convert('L').crop(zone)
        bright = max(im.getdata())
        assert (bright < 110) == want_empty, ('v2' if v2 else 'v1', 'яркость в углу длительности', bright)
        print('угол длительности, %s: %s (яркость %d)' % ('v2' if v2 else 'прежняя', 'пусто' if bright < 110 else 'текст заходит', bright))
    dark = os.path.join(ins, 'dark.jpg')   # «Главное» без фото не рисуется — тёмное фото, чтобы в углу светлыми были только буквы
    Image.new('RGB', (1600, 900), (8, 8, 8)).save(dark)
    res = await app.cover(Req(dict(B, template='main', color='#FFD60A', lines=['США могут остановить помощь Украине'], slots=[[dark]], v2=True,
                                   preview='zone_main')))
    bright = max(Image.open(res['path']).convert('L').crop(zone).getdata())
    assert bright < 110, ('main v2: яркость в углу длительности', bright)
    print('угол длительности, «Главное» v2: пусто (яркость %d)' % bright)
    # 29.12: три новых вида — тоже с пустым углом; самые длинные строки (20 знаков) и тёмное фото: светлыми в углу могут быть только буквы
    dark2 = os.path.join(ins, 'dark2.jpg')
    Image.new('RGB', (1600, 900), (9, 9, 12)).save(dark2)
    for name, col in (('wide', '#FFD60A'), ('half', '#1E6FFF')):
        res = await app.cover(Req(dict(B, template=name, color=col, lines=long2, slots=[[dark2]], v2=True, preview='zone_' + name)))
        bright = max(Image.open(res['path']).convert('L').crop(zone).getdata())
        assert bright < 110, (name, 'яркость в углу длительности', bright)
        print('угол длительности, «%s»: пусто (яркость %d)' % (name, bright))
    # «Событие и лицо в круге»: в круг идёт снимок с лицом, даже если он не первый; лицо только у события — снимки меняются местами; лиц нет — 409
    res = await app.cover(Req(dict(CASES['circle'], preview='c1')))
    assert [os.path.basename(x) for x in res['used']] == ['photo_2.jpg', 'photo_4.jpg'], res['used']
    assert len(res['faces']) == 2 and res['faces'][0] < app.RING_FACE <= res['faces'][1], ('метка «с лицом» для статистики', res['faces'])
    res = await app.cover(Req(dict(CASES['circle'], slots=[[photos[4]], [photos[0]]], preview='c2')))
    assert [os.path.basename(x) for x in res['used']] == ['photo_0.jpg', 'photo_4.jpg'], res['used']
    r = await app.cover(Req(dict(CASES['circle'], slots=[[photos[2]], [photos[0]]], preview='c3')))
    assert getattr(r, 'status_code', 0) == 409, r
    im = Image.open((await app.cover(Req(dict(CASES['circle'], slots=[[dark2], [photos[4]]], lines=long2, preview='c4'))))['path']).convert('L')
    assert max(im.crop(zone).getdata()) < 110, 'круг: текст или круг заходят под длительность'
    print('круг: лицо на месте, без лица — 409, угол пустой')
    # 29.12 (задача 100) «Фото обложки — из своей новости»: у «двух фото» снимок первой строки — слева, второй — справа, даже если лицо только слева;
    # картинку с текстом меняем снимком своей же строки; у круга снимки строк местами не меняются — лица у второй строки нет, значит другой вид
    two = dict(CASES['two_photos'], photos=[flat, photos[0]], slots=[[flat, photos[4]], [photos[0], photos[2]]], own=True, preview='own')
    res = await app.cover(Req(two))
    assert [os.path.basename(x) for x in res['used']] == ['photo_4.jpg', 'photo_0.jpg'] and res['faces'][0] > res['faces'][1], res
    res = await app.cover(Req(dict(two, seen=True)))
    assert [os.path.basename(x) for x in res['used']] == ['flat_text.png', 'photo_0.jpg'], res['used']
    one = await app.cover(Req(dict(two, slots=[[photos[2]]], lines=['Строка один', 'Строка два'])))
    assert [os.path.basename(x) for x in one['used']] == ['photo_2.jpg'], one['used']
    lost = await app.cover(Req(dict(two, slots=[['/нет/такого.jpg'], ['/и/такого.jpg']], photos=[photos[1]])))
    assert lost['photos'] == 1 and os.path.getsize(lost['path']) > 20000, lost
    r = await app.cover(Req(dict(CASES['circle'], slots=[[photos[4]], [photos[0]]], own=True, preview='c5')))
    assert getattr(r, 'status_code', 0) == 409, r
    print('снимки своих строк: местами не меняются, чужие не подставляются')
    for name in ('two_photos', 'main', 'number'):   # v2 рисуется у всех трёх шаблонов с фото
        body = dict(CASES[name], v2=True, preview='v2_' + name)
        if name == 'two_photos':
            body['lines'] = ['12 погибших за сутки', 'Отсрочки после 25']
        res = await app.cover(Req(body))
        assert res.get('template') == name and os.path.getsize(res['path']) > 20000, (name, res)
        shutil.copyfile(res['path'], os.path.join(OUT, 'v2_' + name + '.jpg'))
        print('v2', name, ': ок')
    if 'p' in app.PW:
        await app.PW['b'].close()
        await app.PW['p'].stop()

asyncio.run(main())
assert gfx.cover_page({'template': 'nope', 'lines': ['a']}, {}) == gfx.cover_html({'template': 'nope', 'lines': ['a']}, {})
print('ВСЁ ОК; картинки —', OUT)
