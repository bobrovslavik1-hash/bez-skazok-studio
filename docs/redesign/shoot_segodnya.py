"""Снимки макета «Сегодня» (docs/redesign/segodnya.html): python3 docs/redesign/shoot_segodnya.py <папка>. Нужны playwright и Chrome."""
import os
import sys

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(HERE, '..', '..', 'studio', 'web')
OUT = sys.argv[1] if len(sys.argv) > 1 else HERE
NAMES = {'p1': '1 запись', 'p2': '2 монтаж', 'p3': '3 проверка', 'p4': '4 публикация', 'pc': '5 компьютер'}


def route(r):
    u = r.request.url.split('mock.test', 1)[1].split('?')[0]
    f = os.path.join(HERE, 'segodnya.html') if u == '/' else os.path.join(WEB, u[len('/static/'):]) if u.startswith('/static/') else ''
    return r.fulfill(path=f) if f and os.path.isfile(f) else r.fulfill(status=404)


with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.environ.get('CHROME') or '/usr/bin/google-chrome')
    pg = b.new_page(viewport={'width': 1800, 'height': 1900}, device_scale_factor=2)
    pg.route('http://mock.test/**', route)
    pg.goto('http://mock.test/')
    pg.evaluate('document.fonts.ready')
    pg.wait_for_timeout(600)
    for k, name in NAMES.items():
        el = pg.locator('#' + k)
        over = el.evaluate("e => { const R = e.getBoundingClientRect(); return [...e.querySelectorAll('*')].filter(x => !x.closest('svg') && "
                           "(x.getBoundingClientRect().bottom > R.bottom + 1 || x.getBoundingClientRect().right > R.right + 1)).length; }")
        body = el.evaluate("e => { const b = e.querySelector('.z-body'), n = e.querySelector('.z-nav'); if (!b || !n) return 0; const l = b.lastElementChild; "
                           "return Math.round(n.getBoundingClientRect().top - l.getBoundingClientRect().bottom); }")
        el.screenshot(path=os.path.join(OUT, f'Сегодня {name}.png'))
        print(name, 'за краем:', over, 'запас до меню:', body)
    b.close()
