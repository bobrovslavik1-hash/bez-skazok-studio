import asyncio, sys, pathlib
from playwright.async_api import async_playwright
SHOTS = [('a', 'Концепт А Ex Libris тёмная'), ('a-light', 'Концепт А Ex Libris светлая'), ('b', 'Концепт Б Ночная смена'), ('c', 'Концепт В Северный свет')]
only = sys.argv[1:] or [s[0] for s in SHOTS]
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox', '--font-render-hinting=none'])
        pg = await b.new_page(viewport={'width': 1920, 'height': 1080}, device_scale_factor=1)
        url = pathlib.Path('site/index.html').resolve().as_uri()
        for c, name in SHOTS:
            if c not in only: continue
            await pg.goto(url + '?c=' + c)
            await pg.evaluate('document.fonts.ready')
            await pg.wait_for_timeout(400)
            await pg.screenshot(path=f'out/{name}.png')
            print('shot', name)
        await b.close()
asyncio.run(main())
