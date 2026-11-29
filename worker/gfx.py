"""Графика вставок «Без сказок»: HTML-страницы 1920×1080 с анимацией появления (CSS), без сети.
Карточки рисуются в одной из четырёх тем и в одной из двух раскладок — тема и раскладка меняются от вставки к вставке,
поэтому соседние карточки в ролике не похожи друг на друга. Заставка главы — прозрачная: монтаж кладёт её поверх
размытого видео. Иконки — Tabler Icons (MIT), шрифт — Montserrat (OFL)."""
import os, re, json, html

W, H = 1920, 1080
FONT = "'Montserrat','Noto Sans','DejaVu Sans',sans-serif"
THEMES = ('dark', 'bold', 'light', 'contrast')
HILITE = '#FFC83D'  # второй акцент — жёлтый, для контрастной темы
CARD_KINDS = ('card', 'quote', 'number', 'diagram', 'steps', 'map', 'icon', 'bars')
try:
    ICONS = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'icons.json'), encoding='utf-8'))
except OSError:
    ICONS = {}


def e(s):
    return html.escape(str(s or ''))


def hexc(c, default):
    c = str(c or '').strip()
    return ('#' + c.lstrip('#')) if re.fullmatch(r'#?[0-9a-fA-F]{6}', c) else default


def rgb(h):
    return tuple(int(h[1 + i:3 + i], 16) for i in (0, 2, 4))


def shade(h, f):  # f<1 — темнее, f>1 — светлее (к белому)
    r, g, b = rgb(h)
    r, g, b = (r * f, g * f, b * f) if f < 1 else (r + (255 - r) * (f - 1), g + (255 - g) * (f - 1), b + (255 - b) * (f - 1))
    return '#%02x%02x%02x' % tuple(max(0, min(255, int(x))) for x in (r, g, b))


def rgba(h, a):
    return 'rgba(%d,%d,%d,%s)' % (rgb(h) + (a,))


def lum(h):  # относительная яркость по WCAG
    def ch(c):
        c = c / 255
        return c / 12.92 if c <= .03928 else ((c + .055) / 1.055) ** 2.4
    r, g, b = rgb(h)
    return .2126 * ch(r) + .7152 * ch(g) + .0722 * ch(b)


def ink(h):  # контрастный текст для фона h: чёрный или белый — что читается лучше
    L = lum(h)
    return '#141414' if (L + .05) / (lum('#141414') + .05) >= 1.05 / (L + .05) else '#ffffff'


def mix(a, b, t):  # смесь двух цветов: t=0 — a, t=1 — b
    return '#%02x%02x%02x' % tuple(int(x + (y - x) * t) for x, y in zip(rgb(a), rgb(b)))


def theme(name, bg, ac):
    """Цвета темы: page — фон, fg — текст, acc — крупные акценты, on — текст на акценте, mut — второстепенный текст."""
    if name == 'bold':  # фон цвета акцента
        k = ink(ac)
        return dict(page=f'linear-gradient(135deg,{shade(ac, 1.1)} 0%,{ac} 55%,{shade(ac, .84)} 100%)', fg=k, acc=k, on=ac,
                    mut=rgba(k, .72), soft=rgba(k, .10), dot=rgba(k, .10))
    if name == 'light':  # светлый фон с оттенком акцента
        a = shade(ac, .7) if sum(rgb(ac)) > 300 else ac
        return dict(page=f'linear-gradient(135deg,{shade(ac, 1.94)} 0%,{shade(ac, 1.84)} 100%)', fg='#141714', acc=a, on=ink(a),
                    mut='rgba(20,23,20,.64)', soft=rgba(a, .14), dot='rgba(0,0,0,.07)')
    if name == 'contrast':  # почти чёрный с жёлтым
        return dict(page=f'radial-gradient(1300px 760px at 82% 18%,{rgba(HILITE, .12)},transparent 62%),#101010', fg='#ffffff',
                    acc=HILITE, on='#141414', mut='rgba(255,255,255,.64)', soft=rgba(HILITE, .14), dot='rgba(255,255,255,.06)')
    return dict(page=(f'radial-gradient(1300px 760px at 84% 16%,{rgba(ac, .24)},transparent 62%),'
                      f'linear-gradient(135deg,{mix(bg, ac, .16)} 0%,{bg} 52%,{shade(bg, .55)} 100%)'),
                fg='#ffffff', acc=ac, on=ink(ac), mut='rgba(255,255,255,.66)', soft=rgba(ac, .16), dot='rgba(255,255,255,.06)')


def pick(seed, index):
    """Тема и раскладка карточки: соседние вставки всегда в разных темах, раскладка чередуется."""
    i = int(seed) + int(index or 0)
    return THEMES[i % len(THEMES)], (i // len(THEMES) + i) % 2


KEYS = ('@keyframes up{from{opacity:0;transform:translateY(46px)}to{opacity:1;transform:none}}'
        '@keyframes left{from{opacity:0;transform:translateX(-70px)}to{opacity:1;transform:none}}'
        '@keyframes fade{from{opacity:0}to{opacity:1}}'
        '@keyframes wipe{from{transform:scaleX(0)}to{transform:scaleX(1)}}'
        '@keyframes pop{0%{opacity:0;transform:scale(.55)}65%{opacity:1;transform:scale(1.06)}100%{opacity:1;transform:scale(1)}}'
        '@keyframes draw{from{stroke-dashoffset:1}to{stroke-dashoffset:0}}')


def an(name, delay, dur=.55, ease='cubic-bezier(.2,.8,.2,1)'):
    return f'animation:{name} {dur}s {ease} {delay:.2f}s both;'


def icon_svg(name, size, color, sw=1.5, delay=.1, dur=.9, extra=''):
    """Иконка Tabler: линии «рисуются» (stroke-dashoffset)."""
    body = ICONS.get(str(name or '').strip().lower().replace('_', '-').replace(' ', '-')) or ICONS.get('sparkles') or ''
    body = re.sub(r'<(path|line|circle|rect|polyline|polygon|ellipse)\b', r'<\1 pathLength="1"', body)
    return (f"<svg viewBox='0 0 24 24' width='{size}' height='{size}' fill='none' stroke='{color}' stroke-width='{sw}' "
            f"stroke-linecap='round' stroke-linejoin='round' style='stroke-dasharray:1;stroke-dashoffset:1;"
            f"animation:draw {dur}s cubic-bezier(.45,0,.2,1) {delay:.2f}s both;overflow:visible;{extra}'>{body}</svg>")


def size_for(text, steps):
    """Кегль по длине текста: steps = [(до символов, кегль), ...], последний — для самых длинных."""
    n = len(str(text or ''))
    for lim, px in steps:
        if n <= lim:
            return px
    return steps[-1][1]


def split_num(s):
    """'60' → ('', 60, ''), '+40%' → ('+', 40, '%'); счётчик — только для целых до 99 999."""
    m = re.match(r'^\s*([^\d]*?)\s*(\d{1,5})\s*([^\d.,]*)\s*$', str(s or ''))
    return (m.group(1), int(m.group(2)), m.group(3)) if m else None


def page(T, body, channel, extra_css='', watermark=''):
    css = (f"*{{box-sizing:border-box;margin:0;padding:0}}html,body{{width:{W}px;height:{H}px;overflow:hidden}}"
           f"body{{font-family:{FONT};color:{T['fg']};background:{T['page']};-webkit-font-smoothing:antialiased}}"
           f".dots{{position:absolute;inset:0;background-image:radial-gradient({T['dot']} 1.6px,transparent 1.8px);background-size:38px 38px;"
           f"-webkit-mask-image:linear-gradient(115deg,transparent 30%,#000 100%);{an('fade', 0, .6)}}}"
           f".pad{{position:absolute;inset:0;padding:120px 150px;display:flex;flex-direction:column;justify-content:center}}"
           f".kick{{font-size:36px;font-weight:800;letter-spacing:.06em;text-transform:uppercase;color:{T['acc']};margin-bottom:34px}}"
           f".ch{{position:absolute;right:70px;bottom:58px;font-size:28px;font-weight:700;color:{T['mut']}}}"
           f".mark{{position:absolute;left:68px;bottom:66px;width:16px;height:16px;border-radius:50%;background:{T['acc']}}}"
           f".wm{{position:absolute;right:-120px;bottom:-160px;opacity:.06;transform:rotate(-12deg)}}" + KEYS + extra_css)
    return (f"<html><head><meta charset=utf-8><style>{css}</style></head><body><div class=dots></div>"
            f"{watermark}<div class=pad>{body}</div><div class=mark></div><div class=ch>{e(channel)}</div></body></html>")


def number_html(d, T, v):
    raw, label = str(d.get('number') or '').strip(), str(d.get('label') or '').strip()
    sn = split_num(raw)
    css = ''
    if sn:  # счётчик от нуля до числа
        pre, n, suf = sn
        css = ("@property --n{syntax:'<integer>';initial-value:0;inherits:false}"
               f"@keyframes cnt{{from{{--n:0}}to{{--n:{n}}}}}"
               f".cnt{{counter-reset:n var(--n);animation:cnt 1.1s cubic-bezier(.15,.75,.25,1) .1s both}}.cnt::after{{content:counter(n)}}")
        num = f"{e(pre)}<span class=cnt></span>{e(suf)}"
    else:
        num = e(raw)
    shown = raw if not sn else (sn[0] + str(sn[1]) + sn[2])
    if v == 1:  # по центру, в кольце
        ns = size_for(shown, [(3, 250), (5, 190), (8, 140), (99, 110)])
        body = (f"<div style='display:flex;flex-direction:column;align-items:center;text-align:center'>"
                f"<div style='position:relative;width:600px;height:600px;display:flex;align-items:center;justify-content:center'>"
                f"<svg viewBox='0 0 100 100' width=600 height=600 style='position:absolute;inset:0;transform:rotate(-90deg)'>"
                f"<circle cx=50 cy=50 r=46 fill='none' stroke='{T['soft']}' stroke-width='3'/>"
                f"<circle cx=50 cy=50 r=46 fill='none' stroke='{T['acc']}' stroke-width='3' stroke-linecap='round' pathLength=1 "
                f"style='stroke-dasharray:1;stroke-dashoffset:1;animation:draw 1.1s cubic-bezier(.45,0,.2,1) .05s both'/></svg>"
                f"<div style='font-size:{ns}px;font-weight:900;line-height:1;color:{T['acc']};letter-spacing:-.02em;{an('pop', .15, .6)}'>{num}</div></div>"
                f"<div style='font-size:{size_for(label, [(24, 64), (44, 54), (999, 46)])}px;font-weight:700;line-height:1.15;margin-top:34px;"
                f"max-width:1300px;{an('up', .45)}'>{e(label)}</div></div>")
        return body, css
    ns = size_for(shown, [(3, 340), (5, 260), (8, 190), (99, 140)])
    body = (f"<div style='font-size:{ns}px;font-weight:900;line-height:.92;color:{T['acc']};letter-spacing:-.03em;{an('up', .0, .6)}'>{num}</div>"
            f"<div style='width:190px;height:12px;border-radius:6px;background:{T['acc']};margin:44px 0 38px;transform-origin:left;{an('wipe', .35, .5)}'></div>"
            f"<div style='font-size:{size_for(label, [(24, 76), (44, 62), (999, 52)])}px;font-weight:700;line-height:1.12;max-width:1450px;{an('up', .45)}'>{e(label)}</div>")
    return body, css


def quote_html(d, T, v, channel):
    q = str(d.get('quote') or d.get('text') or '').strip()
    src = str(d.get('label') or d.get('source') or channel or '').strip()
    words = q.split()
    fs = size_for(q, [(60, 84), (110, 70), (170, 60), (999, 52)])
    step = min(.06, 0.9 / max(1, len(words)))
    text = ' '.join(f"<span style='display:inline-block;{an('up', .25 + i * step, .45)}'>{e(w)}</span>" for i, w in enumerate(words))
    align = 'center' if v == 1 else 'flex-start'
    date = f"<div style='font-size:34px;color:{T['mut']}'>{e(d.get('date'))}</div>" if d.get('date') else ''
    body = (f"<div style='display:flex;flex-direction:column;align-items:{align};text-align:{'center' if v == 1 else 'left'}'>"
            f"<div style='font-size:340px;font-weight:900;line-height:.72;height:170px;color:{T['acc']};{an('pop', 0, .5)}'>&ldquo;</div>"
            f"<div style='font-size:{fs}px;font-weight:400;line-height:1.24;max-width:1560px;margin-top:20px'>{text}</div>"
            f"<div style='margin-top:54px;display:flex;align-items:center;gap:22px;{an('fade', .35 + len(words) * step, .5)}'>"
            f"<div style='width:70px;height:6px;border-radius:3px;background:{T['acc']}'></div>"
            f"<div style='font-size:38px;font-weight:700'>{e(src)}</div>{date}</div></div>")
    return body, ''


def list_html(d, T, v):
    items = [str(x).strip() for x in (d.get('diagram') or d.get('steps') or []) if str(x).strip()][:6]
    title = str(d.get('label') or d.get('eyebrow') or 'Коротко').strip()
    if v == 1 and 2 <= len(items) <= 4 and all(len(x) <= 30 for x in items):  # горизонтальная лента шагов
        n = len(items)
        col = 1620 // n
        nodes = ''.join(
            f"<div style='width:{col}px;display:flex;flex-direction:column;align-items:center;text-align:center'>"
            f"<div style='width:120px;height:120px;border-radius:50%;background:{T['acc']};color:{T['on']};display:flex;align-items:center;"
            f"justify-content:center;font-size:56px;font-weight:900;box-shadow:0 0 0 16px {T['soft']};{an('pop', .25 + i * .18, .5)}'>{i + 1}</div>"
            f"<div style='margin-top:48px;font-size:{size_for(t, [(14, 58), (22, 50), (99, 42)])}px;font-weight:700;line-height:1.18;max-width:{col - 50}px;"
            f"{an('up', .35 + i * .18)}'>{e(t)}</div></div>" for i, t in enumerate(items))
        body = (f"<div class=kick style='{an('left', 0)}'>{e(title)}</div>"
                f"<div style='position:relative;display:flex;justify-content:space-between;width:1620px;margin-top:40px'>"
                f"<div style='position:absolute;left:{col // 2}px;right:{col // 2}px;top:58px;height:6px;border-radius:3px;background:{T['soft']}'></div>"
                f"<div style='position:absolute;left:{col // 2}px;right:{col // 2}px;top:58px;height:6px;border-radius:3px;background:{T['acc']};"
                f"transform-origin:left;{an('wipe', .2, .2 + n * .18, 'linear')}'></div>{nodes}</div>")
        return body, ''
    fs = size_for(max(items, key=len) if items else '', [(22, 70), (34, 60), (99, 50)])
    rows = ''.join(
        f"<div style='display:flex;align-items:center;gap:36px;{an('left', .2 + i * .14)}'>"
        f"<div style='min-width:104px;height:104px;border-radius:26px;background:{T['acc']};color:{T['on']};display:flex;align-items:center;"
        f"justify-content:center;font-size:54px;font-weight:900'>{i + 1}</div>"
        f"<div style='font-size:{fs}px;font-weight:600;line-height:1.15'>{e(t)}</div></div>" for i, t in enumerate(items))
    return (f"<div class=kick style='{an('left', 0)}'>{e(title)}</div>"
            f"<div style='display:flex;flex-direction:column;gap:{30 if len(items) <= 4 else 22}px'>{rows}</div>"), ''


def bars_html(d, T, parsed):
    mx = max(abs(v) for _, v, _ in parsed) or 1
    rows = ''.join(
        f"<div style='display:flex;align-items:center;margin:20px 0;gap:28px'>"
        f"<div style='width:470px;font-size:42px;font-weight:600;text-align:right;{an('fade', .1 + i * .12, .4)}'>{e(l)}</div>"
        f"<div style='height:62px;width:{int(820 * abs(v) / mx) + 12}px;border-radius:12px;background:{T['acc']};transform-origin:left;"
        f"{an('wipe', .2 + i * .12, .7)}'></div>"
        f"<div style='font-size:46px;font-weight:800;{an('fade', .6 + i * .12, .4)}'>{e(('%g' % v) + u)}</div></div>"
        for i, (l, v, u) in enumerate(parsed))
    return f"<div class=kick style='{an('left', 0)}'>{e(d.get('label') or d.get('eyebrow') or 'В цифрах')}</div>{rows}", ''


def icon_html(d, T, v):
    name, label, sub = d.get('icon') or 'bulb', str(d.get('label') or '').strip(), str(d.get('sub') or '').strip()
    ls = size_for(label, [(12, 120), (20, 100), (32, 84), (999, 70)])
    wm = f"<div class=wm>{icon_svg(name, 980, T['acc'], 1.2, 0, .01)}</div>"
    if v == 1:  # по центру
        body = (f"<div style='display:flex;flex-direction:column;align-items:center;text-align:center'>"
                f"<div style='width:400px;height:400px;border-radius:50%;background:{T['soft']};display:flex;align-items:center;justify-content:center;"
                f"{an('pop', 0, .5)}'>{icon_svg(name, 250, T['acc'], 1.5, .15)}</div>"
                f"<div style='font-size:{ls}px;font-weight:800;line-height:1.05;margin-top:56px;max-width:1500px;{an('up', .3)}'>{e(label)}</div>"
                + (f"<div style='font-size:50px;font-weight:500;color:{T['mut']};margin-top:26px;max-width:1400px;{an('up', .45)}'>{e(sub)}</div>" if sub else '')
                + "</div>")
        return body, '', wm
    body = (f"<div style='display:flex;align-items:center;gap:100px'>"
            f"<div style='flex:none;width:470px;height:470px;border-radius:50%;background:{T['soft']};display:flex;align-items:center;justify-content:center;"
            f"{an('pop', 0, .5)}'>{icon_svg(name, 290, T['acc'], 1.5, .15)}</div>"
            f"<div><div style='font-size:{ls}px;font-weight:800;line-height:1.04;max-width:1050px;{an('left', .3)}'>{e(label)}</div>"
            + (f"<div style='font-size:52px;font-weight:500;color:{T['mut']};margin-top:30px;max-width:1050px;{an('left', .45)}'>{e(sub)}</div>" if sub else '')
            + "</div></div>")
    return body, '', wm


def card_html(d, T):
    t = d.get('title') or d.get('text')
    src = ' · '.join(x for x in (str(d.get('source') or '').strip(), str(d.get('date') or '').strip()) if x)
    body = ((f"<div class=kick style='{an('left', 0)}'>{e(src)}</div>" if src else '')
            + f"<div style='font-size:{size_for(t, [(40, 92), (80, 76), (130, 64), (999, 54)])}px;font-weight:800;line-height:1.12;max-width:1560px;{an('up', .1)}'>{e(t)}</div>"
            f"<div style='width:190px;height:12px;border-radius:6px;background:{T['acc']};margin-top:50px;transform-origin:left;{an('wipe', .4, .5)}'></div>")
    return body, ''


def map_html(d, T):
    body = (f"<div class=kick style='{an('left', 0)}'>Место события</div><div style='display:flex;align-items:center;gap:56px'>"
            f"<div style='{an('pop', .1, .5)}'>{icon_svg('map-pin', 230, T['acc'], 1.6, .15)}</div>"
            f"<div style='font-size:{size_for(d.get('place'), [(10, 160), (18, 120), (999, 90)])}px;font-weight:900;line-height:1;{an('left', .3)}'>{e(d.get('place'))}</div></div>")
    return body, ''


def nums(lst):  # 'подпись: значение' → [(подпись, число, ед)] если всё числовое, иначе None
    if not lst:
        return None
    out = []
    for x in lst:
        m = re.match(r'\s*(.+?)\s*[:—–]\s*([-+]?[\d\s.,]+?)\s*(%|[^\d\s]*)\s*$', str(x))
        if not m:
            return None
        try:
            out.append((m.group(1), float(m.group(2).replace(' ', '').replace(',', '.')), m.group(3)))
        except ValueError:
            return None
    return out


def card(kind, d, brand, theme_name='dark', variant=0):
    """HTML карточки-вставки (непрозрачная, на весь кадр)."""
    bg, ac = hexc(brand.get('brand_color'), '#111111'), hexc(brand.get('accent_color'), '#E53935')
    T = theme(theme_name if theme_name in THEMES else 'dark', bg, ac)
    channel = brand.get('channel') or ''
    wm = ''
    if kind == 'number':
        body, css = number_html(d, T, variant)
    elif kind == 'quote':
        body, css = quote_html(d, T, variant, channel)
    elif kind == 'icon':
        body, css, wm = icon_html(d, T, variant)
    elif kind in ('steps', 'diagram', 'bars'):
        parsed = nums(d.get('diagram'))
        body, css = bars_html(d, T, parsed) if parsed else list_html(d, T, variant)
    elif kind == 'map':
        body, css = map_html(d, T)
    else:
        body, css = card_html(d, T)
    return page(T, body, channel, css, wm)


def chapter(d, brand, seconds=2.8):
    """Заставка главы: прозрачный фон (под ней — размытое видео), плашка цвета акцента с названием.
    Одинаковый дизайн на всех главах — меняется только текст, как у телепередач."""
    ac = hexc(brand.get('accent_color'), '#E53935')
    title = str(d.get('label') or d.get('title') or '').strip()
    n = str(d.get('chapter_no') or '').strip()
    fs = size_for(title, [(12, 150), (18, 128), (26, 108), (36, 92), (999, 78)])
    out = max(.6, float(seconds) - .4)
    css = (f"*{{box-sizing:border-box;margin:0;padding:0}}html,body{{width:{W}px;height:{H}px;overflow:hidden;background:transparent}}"
           f"body{{font-family:{FONT};-webkit-font-smoothing:antialiased}}" + KEYS +
           "@keyframes out{to{opacity:0;transform:translateX(60px)}}"
           "@keyframes band{from{transform:skewX(-10deg) scaleX(0)}to{transform:skewX(-10deg) scaleX(1)}}"
           f".wrap{{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;"
           f"animation:out .4s cubic-bezier(.6,0,.8,.4) {out:.2f}s forwards}}"
           f".kick{{font-size:40px;font-weight:800;letter-spacing:.14em;text-transform:uppercase;color:#fff;margin-bottom:30px;"
           f"text-shadow:0 2px 18px rgba(0,0,0,.55);{an('left', .05, .45)}}}"
           f".kick b{{color:{ac}}}"
           f".band{{position:relative;padding:22px 64px 30px;max-width:1720px}}"
           f".bg{{position:absolute;inset:0;background:{ac};transform-origin:left;"
           f"box-shadow:0 24px 70px rgba(0,0,0,.35);{an('band', 0, .45, 'cubic-bezier(.7,0,.25,1)')}}}"
           f".t{{position:relative;font-size:{fs}px;font-weight:900;font-style:italic;text-transform:uppercase;letter-spacing:-.01em;"
           f"line-height:1.02;color:{ink(ac)};{an('left', .18, .5)}}}")
    kick = f"<div class=kick>Часть <b>{e(n)}</b></div>" if n else ''
    return (f"<html><head><meta charset=utf-8><style>{css}</style></head><body><div class=wrap>{kick}"
            f"<div class=band><div class=bg></div><div class=t>{e(title)}</div></div></div></body></html>")
