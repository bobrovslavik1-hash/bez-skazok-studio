# -*- coding: utf-8 -*-
"""Съёмка сцен «Автоматизации» (02.01.2027, задача 102): страница stage.html рисует кадр на время t → JPEG → ffmpeg → ролик со своим звуком.
Сервер монтажа зовёт scene() со своим браузером; из командной строки: python3 -m avto.shoot сцена.json ролик.mp4 (нужен PYTHONPATH=worker)."""
import asyncio
import base64
import functools
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FPS = 30
FONTS = (('Onest', 'onest', 'normal', '100 900'), ('Literata', 'literata', 'italic', '200 900'), ('JetBrains Mono', 'jetbrains-mono', 'normal', '100 800'))
RANGES = {'cyrillic': 'U+0301,U+0400-045F,U+0490-0491,U+04B0-04B1,U+2116',
          'latin': 'U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD'}


@functools.lru_cache(maxsize=1)
def _css():
    out = []
    for fam, f, style, w in FONTS:
        for sub, rng in RANGES.items():
            p = os.path.join(HERE, 'fonts', '%s-%s-wght-%s.woff2' % (f, sub, style))
            with open(p, 'rb') as h:
                out.append("@font-face{font-family:'%s';font-style:%s;font-weight:%s;src:url(data:font/woff2;base64,%s) format('woff2');unicode-range:%s}" % (
                    fam, style, w, base64.b64encode(h.read()).decode(), rng))
    with open(os.path.join(HERE, 'stage.css'), encoding='utf-8') as h:
        return '\n'.join(out) + '\n' + h.read()


@functools.lru_cache(maxsize=1)
def _js():
    with open(os.path.join(HERE, 'stage.js'), encoding='utf-8') as h:
        return h.read()


@functools.lru_cache(maxsize=1)
def _icons():
    with open(os.path.join(os.path.dirname(HERE), 'icons.json'), encoding='utf-8') as h:
        return json.load(h)


def _names(x, out):
    if isinstance(x, dict):
        for k, v in x.items():
            if k in ('icon', 'token') and isinstance(v, str):
                out.add(v)
            _names(v, out)
    elif isinstance(x, (list, tuple)):
        for v in x:
            _names(v, out)
    return out


NEED = ('file-text', 'rocket', 'user', 'folder', 'video', 'camera', 'player-play')


def html(spec):
    ic = _icons()
    s = dict(spec, icons={k: ic[k] for k in _names(spec.get('d') or {}, set(NEED)) if k in ic})
    return ('<!doctype html><html lang="ru"><head><meta charset="utf-8"><style>%s</style></head><body><div id="bg"></div><div id="cam" style="position:absolute;inset:0"><div id="safe"></div></div>'
            '<script>window.SPEC=%s;</script><script>%s</script></body></html>') % (_css(), json.dumps(s, ensure_ascii=False).replace('</', '<\\/'), _js())


def _ff(out, w, h):
    return subprocess.Popen(['ffmpeg', '-y', '-v', 'error', '-f', 'image2pipe', '-framerate', str(FPS), '-c:v', 'mjpeg', '-i', '-', '-vf',
                             'scale=%d:%d:in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p' % (w, h), '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '15',
                             '-color_range', 'tv', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-movflags', '+faststart', out], stdin=subprocess.PIPE)


async def _block(route):
    await (route.continue_() if route.request.url.startswith(('data:', 'about:')) else route.abort())


async def frames(browser, spec, sink, still=None):
    """Кадры сцены в sink(bytes); still — только один кадр на это время (секунды). Вернёт {ev, warn, n}."""
    w, h = int(spec['w']), int(spec['h'])
    ctx = await browser.new_context(viewport={'width': w, 'height': h}, device_scale_factor=1)
    try:
        page = await ctx.new_page()
        errs = []
        page.on('pageerror', lambda e: errs.append(str(e)[:300]))
        await page.route('**/*', _block)
        await page.set_content(html(spec), wait_until='load')
        info = await page.evaluate('() => window.__run()')
        if errs:
            raise RuntimeError('сцена %s: %s' % (spec.get('scene'), errs[0]))
        cdp = await ctx.new_cdp_session(page)
        shot = functools.partial(cdp.send, 'Page.captureScreenshot', {'format': 'jpeg', 'quality': 93, 'optimizeForSpeed': True})
        if still is not None:
            await page.evaluate('t => window.__seek(t)', float(still) * 1000)
            sink(base64.b64decode((await shot())['data']))
            return dict(info, n=1)
        spans = await page.evaluate('() => window.__spans()')
        n, step, prev = max(1, int(round(float(spec['s']) * FPS))), 1000.0 / FPS, None
        for i in range(n):
            t = i * step
            if prev is None or any(a - step <= t <= b + step for a, b in spans):   # ничего не движется — прежний кадр, снимок не нужен
                await page.evaluate('t => window.__seek(t)', t)
                prev = base64.b64decode((await shot())['data'])
            sink(prev)
        return dict(info, n=n)
    finally:
        await ctx.close()


LABEL = """<!doctype html><html lang="ru"><head><meta charset="utf-8"><style>%(css)s
html,body{background:transparent!important}#l{position:absolute;left:0;top:0;display:inline-flex;flex-direction:column;align-items:flex-start;padding:30px 30px 44px;gap:%(gap)dpx;max-width:%(max)dpx}
.r{background:#fffdf8;color:#211f1a;border-radius:%(rad)dpx;padding:%(pad)s;font-weight:800;letter-spacing:-.035em;line-height:1.06;font-size:%(fs)dpx;box-shadow:0 16px 34px -14px rgba(20,12,0,.55)}
.r.h{background:linear-gradient(170deg,#d98c30,#a8610f);color:#fff9ee}.cta .r{font-weight:700;letter-spacing:-.02em;line-height:1.14;text-wrap:balance}</style></head><body><div id="l" class="%(kind)s">%(rows)s</div></body></html>"""


async def label(browser, lines, png, wh, kind='hook'):
    """Крупная надпись поверх ведущего (крючок в начале, вопрос в конце) → прозрачная картинка; вернёт, куда её поставить: (x, y, ширина, высота)."""
    import html as H
    w, h = wh
    tall, hook = h > w, kind == 'hook'
    fs = (96 if hook else 54) if tall else (84 if hook else 50)
    nb = lambda t: re.sub(r'(^|[\s(«])(\w{1,2}) ', '\\1\\2\u00a0', H.escape(t))  # noqa: E731
    rows = ''.join('<div class="r%s">%s</div>' % (' h' if (hook and i == len(lines) - 1 and len(lines) > 1) or not hook else '', nb(x)) for i, x in enumerate(lines))
    ctx = await browser.new_context(viewport={'width': w, 'height': h})
    try:
        page = await ctx.new_page()
        await page.route('**/*', _block)
        mx = (w - 150 if hook else 860) if tall else (1100 if hook else 980)
        while True:       # строка крючка — в одну строку: не влезла — мельче
            await page.set_content(LABEL % {'css': _css(), 'gap': 12, 'max': mx + 60, 'rad': 26 if hook else 30, 'pad': '14px 30px 18px' if hook else '24px 36px 28px', 'fs': fs, 'kind': kind, 'rows': rows}, wait_until='load')
            await page.evaluate("() => Promise.all(['800 90px Onest', '700 50px Onest'].map(f => document.fonts.load(f, 'Aя')))")
            bad = await page.evaluate("() => [...document.querySelectorAll('.r')].some(e => e.scrollWidth > e.clientWidth + 1 || (document.querySelector('#l').className === 'hook' && e.clientHeight > parseFloat(getComputedStyle(e).fontSize) * 1.9))")
            if not bad or fs <= 44:
                break
            fs -= 4
        # плашка — по ширине самих строк: перенос оставляет справа пустое место
        await page.evaluate("""() => document.querySelectorAll('.r').forEach(e => { const r = document.createRange(); r.selectNodeContents(e); const s = getComputedStyle(e);
            const w = Math.max(...[...r.getClientRects()].map(q => q.right)) - e.getBoundingClientRect().left + parseFloat(s.paddingRight); e.style.width = Math.ceil(w) + 1 + 'px'; e.style.textWrap = 'balance'; })""")
        el = page.locator('#l')
        box = await el.bounding_box()
        await el.screenshot(path=png, omit_background=True)
        bw, bh = int(box['width']), int(box['height'])
    finally:
        await ctx.close()
    if tall:
        return (44, 236, bw, bh) if hook else (max(20, (w - 130 - bw) // 2), 1384 - bh, bw, bh)
    return (70, 850 - bh, bw, bh)


def sound(ev, dur, out):
    """Звук сцены: события → wav (numpy, ни одного готового семпла). Нет zvuk/numpy или нет событий — None, ролик будет без звука."""
    if not ev:
        return None
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scenes'))
        import numpy as np
        import zvuk
        m = zvuk.Mix(dur, 7 + len(ev))
        for e in ev:
            if e['t'] < dur:
                m.event(e)
        loud = max(float(e.get('g', .3)) * {'tick': .45, 'swipe': .6, 'whoosh': .7, 'paper': .7, 'rise': .7}.get(e['k'], 1) for e in ev)      # тихая сцена остаётся тихой: out() иначе поднял бы и один щелчок до полного пика
        x = m.out(.5 * min(1.0, max(.22, loud / .32))) * np.minimum(1, (m.N - np.arange(m.N)) / (.1 * zvuk.SR))[:, None]
        zvuk.save(out, x)
        return out
    except Exception as e:  # noqa
        print('звук сцены не собрался (%s) — ролик будет без звука' % str(e)[:160], flush=True)
        return None
    finally:
        if sys.path and sys.path[0].endswith('scenes'):
            sys.path.pop(0)


async def scene(browser, spec, out):
    """spec: {scene, d, b, s, w, h, night?, bubble?} → ролик out. Вернёт {path, s, warn}."""
    tmp = out + '.v.mp4'
    p = _ff(tmp, int(spec['w']), int(spec['h']))
    loop = asyncio.get_running_loop()
    try:
        info = await frames(browser, spec, p.stdin.write)
    except BaseException:
        p.kill()
        raise
    p.stdin.close()
    if await loop.run_in_executor(None, p.wait):
        raise RuntimeError('ffmpeg не собрал сцену %s' % spec.get('scene'))
    dur = info['n'] / float(FPS)
    wav = await loop.run_in_executor(None, sound, info['ev'], dur, out + '.wav') if spec.get('sound', True) else None
    if wav:
        r = await loop.run_in_executor(None, lambda: subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', tmp, '-i', wav, '-map', '0:v', '-map', '1:a', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '160k',
                                                                     '-t', '%.3f' % dur, '-movflags', '+faststart', out], capture_output=True, text=True))
        os.remove(wav)
        if r.returncode == 0:
            os.remove(tmp)
            return {'path': out, 's': round(dur, 3), 'warn': info['warn']}
    os.replace(tmp, out)
    return {'path': out, 's': round(dur, 3), 'warn': info['warn']}


async def _cli(src, out):
    from playwright.async_api import async_playwright
    with open(src, encoding='utf-8') as f:
        spec = json.load(f)
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=os.environ.get('CHROME') or None, args=['--no-sandbox', '--disable-dev-shm-usage'])
        try:
            print(json.dumps(await scene(b, spec, out), ensure_ascii=False))
        finally:
            await b.close()


if __name__ == '__main__':
    asyncio.run(_cli(sys.argv[1], sys.argv[2]))
