# Студия глазами: каждая страница на компьютере и телефоне, без сервера (studio/web, API подменён).
# Ответы API — из studio/tests/fixtures/ui/<путь>.json (снятые с настоящей Студии), иначе пустые.
# Скрины — в /tmp/ui_shots; ошибки страницы (pageerror) — в выводе, код выхода 1, если они есть.
#   python3 studio/tests/ui_shots.py [страница …]
import datetime, json, os, re, sys
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(HERE, '..', 'web')
FIX = os.path.join(HERE, 'fixtures', 'ui')
OUT = '/tmp/ui_shots'
PAGES = ['/', '/episodes', '/prompter', '/stats', '/directions', '/sources', '/connections', '/costs', '/logs', '/versions', '/settings']
ONLY = sys.argv[1:] or PAGES


def fixture(path, query=''):
    name = path.strip('/').replace('/', '_') or 'root'
    f = os.path.join(FIX, name + '.json')
    m = re.search(r'(?:^|&)direction=([\w-]+)', query)      # разные ответы на разные направления: <путь>__<направление>.json (FX_<направление>=имя — подменить)
    if m:
        g = os.path.join(FIX, f"{name}__{os.environ.get('FX_' + m.group(1), m.group(1))}.json")
        f = g if os.path.exists(g) else f
    if os.path.exists(f):
        with open(f, encoding='utf-8') as fh:
            now = datetime.datetime.now(datetime.timezone.utc)      # "__AGO_20__" в фикстуре — «20 часов назад» от сейчас
            return json.loads(re.sub(r'__AGO_(\d+)__', lambda m: (now - datetime.timedelta(hours=int(m.group(1)))).isoformat(), fh.read()))
    return None


def route(r):
    u = r.request.url.split('studio.test', 1)[1]
    if u.startswith('/static/'):
        f = os.path.join(WEB, u[len('/static/'):].split('?')[0])
        return r.fulfill(path=f) if os.path.exists(f) else r.fulfill(status=404)
    if u in ('/', '/index.html') or u.startswith('/#'):
        return r.fulfill(path=os.path.join(WEB, 'index.html'))
    if u == '/sw.js':
        return r.fulfill(path=os.path.join(WEB, 'sw.js'))
    if u.startswith('/api/'):
        path = u.split('?')[0]
        if path == '/api/appearance' and os.environ.get('WALL_PHOTO'):  # WALL_PHOTO=файл.jpg — проверить вид «своё фото на обоях»
            return r.fulfill(json={'wall': 'photo', 'mascot': True, 'photo_v': 1})
        if path == '/api/appearance/photo' and os.environ.get('WALL_PHOTO'):
            return r.fulfill(path=os.environ['WALL_PHOTO'])
        if path == '/api/me':
            return r.fulfill(json=fixture(path) or {'user': {'name': 'alex', 'login': 'alex', 'role': 'owner'}, 'version': {'commit': 'test'}})
        data = fixture(path, u.partition('?')[2])
        return r.fulfill(json=data if data is not None else {})
    return r.fulfill(status=404)


os.makedirs(OUT, exist_ok=True)
errs = []
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.environ['CHROME']) if os.environ.get('CHROME') else p.chromium.launch()   # CHROME=/usr/bin/google-chrome — без скачивания браузера
    for vw, (w, h) in (('pc', (1440, 900)), ('phone', (390, 844))):
        pg = b.new_page(viewport={'width': w, 'height': h}, device_scale_factor=1)
        pg.on('pageerror', lambda e, vw=vw: errs.append(f'{vw}: {e}'))
        th = os.environ.get('THEME')
        if th:
            pg.add_init_script("localStorage.setItem('studio-theme-v2', '1'); localStorage.setItem('studio-theme', '%s')" % th)   # libris-day — светлая
        pg.route('http://studio.test/**', route)
        for path in ONLY:
            pg.goto('http://studio.test/#' + path)
            pg.wait_for_timeout(900)
            name = re.sub(r'[^\w-]+', '_', path.strip('/') or 'overview')
            pg.screenshot(path=f'{OUT}/{vw}_{name}.png', full_page=bool(os.environ.get('FULL')))  # FULL=1 — страница целиком
        pg.close()
    b.close()
print('скрины:', OUT)
for e in errs:
    print('ОШИБКА СТРАНИЦЫ', e)
sys.exit(1 if errs else 0)
