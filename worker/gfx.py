"""Графика вставок «Без сказок»: HTML-страницы 1920×1080 с анимацией появления (CSS), без сети.
Карточки рисуются в одной из четырёх тем и в одной из двух раскладок — тема и раскладка меняются от вставки к вставке,
поэтому соседние карточки в ролике не похожи друг на друга. Заставка главы — прозрачная: монтаж кладёт её поверх
размытого видео. Иконки — Tabler Icons (MIT), шрифт — Montserrat (OFL)."""
import os, re, json, html, math

W, H = 1920, 1080
_GW, _GH = W, H   # (19.12) locator_map(canvas=…) рисует и 9:16; без canvas — эти
FONT = "'Montserrat','Noto Sans','DejaVu Sans',sans-serif"
THEMES = ('dark', 'bold', 'light', 'contrast')
HILITE = '#FFC83D'  # второй акцент — жёлтый, для контрастной темы
CARD_KINDS = ('card', 'quote', 'number', 'diagram', 'steps', 'map', 'icon', 'bars', 'post')
LANG_FROM = {'uk': 'украинского', 'en': 'английского', 'de': 'немецкого', 'fr': 'французского', 'pl': 'польского', 'tr': 'турецкого',
             'et': 'эстонского', 'lv': 'латышского', 'lt': 'литовского', 'he': 'иврита', 'ar': 'арабского', 'fa': 'фарси', 'zh': 'китайского'}


def tr_note(d):
    """«перевод с украинского» — если текст на экране переведён (поле lang — язык оригинала)."""
    lg = str(d.get('lang') or '').lower()[:2]
    return ('перевод с ' + LANG_FROM[lg]) if lg in LANG_FROM else ''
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


MONTHS_GEN = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря']


def nice_date(s):
    """Дата словами: «2026-12-22T11:45» → «22 декабря». Не дата — как было (коротко)."""
    s = str(s or '').strip()
    m = re.match(r'^(\d{4})-(\d{2})-(\d{2})', s)
    return '%d %s' % (int(m.group(3)), MONTHS_GEN[int(m.group(2)) - 1]) if m and 1 <= int(m.group(2)) <= 12 else s[:24]


def whole(t, lim=220):
    """Обрезанный заголовок — без оборванного слова: целыми предложениями, а если предложение одно — целыми словами с многоточием.
    «…рух мостом в обох напрямках. Обмеже...» → «…рух мостом в обох напрямках.»"""
    t = re.sub(r'\s+', ' ', str(t or '')).strip()
    torn = bool(re.search(r'(\.\.\.|…)$', t)) or len(t) > lim
    t = re.sub(r'\s*(\.\.\.|…)$', '', t)[:lim]
    if not torn:
        return t
    ends = [m.end() for m in re.finditer(r'[.!?](?=\s)', t) if m.end() >= 30]
    if ends:
        return t[:ends[-1]]
    w = t.split(' ')[:-1] or [t]
    while len(w) > 2 and (len(w[-1]) <= 3 or w[-1].lower() in ('проти', 'против', 'після', 'после', 'через', 'over', 'with', 'from', 'after')):   # на предлоге фразу не рвём
        w.pop()
    return ' '.join(w).rstrip(',;:–—-') + '…'


# надпись, которая не влезла в отведённую ширину, — мельче, пока не влезет (страница рисуется в Chrome, время анимации идёт отдельно)
FIT_JS = ("<script>document.querySelectorAll('[data-fit]').forEach(function(x){var m=+x.dataset.fit,z=parseFloat(getComputedStyle(x).fontSize);"
          "while(x.scrollWidth>m&&z>18){z-=2;x.style.fontSize=z+'px'}})</script>")


def ems(t):
    """Примерная ширина строки жирным Montserrat в «кеглях»: цифра и буква ≈ 0,68, узкие знаки ≈ 0,34."""
    return sum(.34 if c in " .,:;'’1iIl|!-–" else .95 if c in 'ЖШЩМЮЫФWM%@' else .68 for c in str(t or ''))


def split_num(s):
    """'60' → ('', 60, ''), '+40%' → ('+', 40, '%'); счётчик — только для целых до 99 999."""
    m = re.match(r'^\s*([^\d]*?)(\s*)(\d{1,5})(\s*)([^\d.,]*?)\s*$', str(s or ''))
    return (m.group(1) + ('\u00a0' if m.group(1) and m.group(2) else ''), int(m.group(3)),
            ('\u00a0' if m.group(4) and m.group(5) else '') + m.group(5)) if m else None


def page(T, body, channel, extra_css='', watermark=''):
    css = (f"*{{box-sizing:border-box;margin:0;padding:0}}html,body{{width:{W}px;height:{H}px;overflow:hidden}}"
           f"body{{font-family:{FONT};color:{T['fg']};background:{T['page']};-webkit-font-smoothing:antialiased}}"
           f".dots{{position:absolute;inset:0;background-image:radial-gradient({T['dot']} 1.6px,transparent 1.8px);background-size:38px 38px;"
           f"-webkit-mask-image:linear-gradient(115deg,transparent 30%,#000 100%);{an('fade', 0, .6)}}}"
           f".pad{{position:absolute;inset:0;padding:80px 150px 290px;display:flex;flex-direction:column;justify-content:center}}"
           f".kick{{font-size:36px;font-weight:800;letter-spacing:.06em;text-transform:uppercase;color:{T['acc']};margin-bottom:34px}}"
           f".ch{{position:absolute;left:138px;bottom:64px;font-size:28px;line-height:1;font-weight:700;color:{T['mut']}}}"   # справа внизу — окошко ведущего
           f".mark{{position:absolute;left:108px;bottom:70px;width:16px;height:16px;border-radius:50%;background:{T['acc']}}}"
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
    lab = size_for(label, [(24, 76), (44, 62), (999, 52)])
    if v == 1 and ems(shown) <= 2.2:  # короткое число — по центру, в кольце. Длинное в кольцо не лезет («2000+» 22.12) — крупно без кольца
        body = (f"<div style='display:flex;flex-direction:column;align-items:center;text-align:center'>"
                f"<div style='position:relative;width:480px;height:480px;display:flex;align-items:center;justify-content:center'>"
                f"<svg viewBox='0 0 100 100' width=480 height=480 style='position:absolute;inset:0;transform:rotate(-90deg)'>"
                f"<circle cx=50 cy=50 r=47 fill='none' stroke='{T['soft']}' stroke-width='2.6'/>"
                f"<circle cx=50 cy=50 r=47 fill='none' stroke='{T['acc']}' stroke-width='2.6' stroke-linecap='round' pathLength=1 "
                f"style='stroke-dasharray:1;stroke-dashoffset:1;animation:draw 1.1s cubic-bezier(.45,0,.2,1) .05s both'/></svg>"
                f"<div style='font-size:{int(min(220, 370 / max(.6, ems(shown))))}px;font-weight:900;line-height:1;color:{T['acc']};letter-spacing:-.02em;white-space:nowrap;"
                f"{an('pop', .15, .6)}'>{num}</div></div>"
                f"<div style='font-size:{min(lab, 62)}px;font-weight:700;line-height:1.12;margin-top:30px;max-width:1160px;{an('up', .45)}'>{e(label)}</div></div>")
        return body, css
    ns = int(min(size_for(shown, [(3, 340), (5, 270), (8, 200), (99, 150)]), 1500 / max(.6, ems(shown))))
    mid = v == 1
    body = (f"<div style='display:flex;flex-direction:column;align-items:{'center' if mid else 'flex-start'};text-align:{'center' if mid else 'left'}'>"
            f"<div style='font-size:{ns}px;font-weight:900;line-height:.92;color:{T['acc']};letter-spacing:-.03em;white-space:nowrap;{an('up', .0, .6)}'>{num}</div>"
            f"<div style='width:190px;height:12px;border-radius:6px;background:{T['acc']};margin:44px 0 38px;transform-origin:{'center' if mid else 'left'};{an('wipe', .35, .5)}'></div>"
            f"<div style='font-size:{lab}px;font-weight:700;line-height:1.12;max-width:{1160 if mid else 1200}px;{an('up', .45)}'>{e(label)}</div></div>")
    return body, css


def quote_html(d, T, v, channel):
    q = str(d.get('quote') or d.get('text') or '').strip()
    src = str(d.get('label') or d.get('source') or channel or '').strip()
    words = q.split()
    fs = size_for(q, [(60, 84), (110, 70), (170, 60), (999, 52)])
    step = min(.06, 0.9 / max(1, len(words)))
    text = ' '.join(f"<span style='display:inline-block;{an('up', .25 + i * step, .45)}'>{e(w)}</span>" for i, w in enumerate(words))
    # длинная цитата или длинная подпись — слева: подпись по центру уходила под окошко ведущего (28.12: дата у «Владимир Путин, президент России»)
    v = 0 if len(q) > 150 or len(q) > 85 and 92 + 22 * len(src) + (202 if d.get('date') else 0) > 860 else v
    align = 'center' if v == 1 else 'flex-start'
    date = f"<div style='font-size:32px;color:{T['mut']}'>{e(nice_date(d.get('date')))}</div>" if d.get('date') else ''
    body = (f"<div style='display:flex;flex-direction:column;align-items:{align};text-align:{'center' if v == 1 else 'left'}'>"
            f"<div style='font-size:340px;font-weight:900;line-height:.72;height:170px;color:{T['acc']};{an('pop', 0, .5)}'>&ldquo;</div>"
            f"<div style='font-size:{fs}px;font-weight:400;line-height:1.24;max-width:1560px;margin-top:20px'>{text}</div>"
            f"<div style='margin-top:54px;display:flex;align-items:center;gap:22px;{an('fade', .35 + len(words) * step, .5)}'>"
            f"<div style='width:70px;height:6px;border-radius:3px;background:{T['acc']}'></div>"
            f"<div style='font-size:38px;font-weight:700'>{e(src)}</div>{date}</div>"
            + (f"<div style='margin-top:18px;font-size:28px;font-style:italic;color:{T['mut']};{an('fade', .45 + len(words) * step, .5)}'>{e(tr_note(d))}</div>" if tr_note(d) else '')
            + "</div>")
    return body, ''


def post_html(d, T, v):
    """Пост канала нашей карточкой (как ТВ показывает посты из соцсетей): аватар с буквой, название канала, текст, дата.
    Текст — по-русски, как его читает ведущий; если это перевод — внизу пометка «перевод с …»."""
    ch = str(d.get('channel') or d.get('source') or '').strip()[:60] or 'Telegram'
    txt = whole(d.get('post_text') or d.get('quote') or d.get('text') or '', 340)
    words = txt.split()
    fs = size_for(txt, [(90, 60), (160, 52), (240, 44), (999, 39)])
    step = min(.035, 0.8 / max(1, len(words)))
    body_txt = ' '.join(f"<span style='display:inline-block;{an('up', .45 + i * step, .4)}'>{e(w)}</span>" for i, w in enumerate(words))
    dark = T['fg'] == '#ffffff'
    panel, fg, mut = ('#17212b', '#ffffff', '#8b9aa8') if dark else ('#ffffff', '#141714', '#707579')
    date = nice_date(d.get('date'))
    note = tr_note(d)
    tg = ("<svg width=40 height=40 viewBox='0 0 24 24'><circle cx=12 cy=12 r=12 fill='#2aabee'/>"
          "<path d='M5.5 11.6l11-4.3c.5-.2 1 .1.8.9l-1.9 8.8c-.1.6-.5.8-1 .5l-2.8-2.1-1.4 1.3c-.2.2-.3.3-.6.3l.2-2.9 5.3-4.8c.2-.2 0-.3-.3-.1l-6.6 4.1-2.8-.9c-.6-.2-.6-.6.1-.8z' fill='#fff'/></svg>")
    long_ = len(txt) > 200      # окошко ведущего — справа внизу: высокая карточка стоит левее него
    body = (f"<div style='width:{1190 if long_ else 1380}px;align-self:{'center' if v == 1 and not long_ else 'flex-start'};background:{panel};color:{fg};border-radius:36px;padding:54px 64px 46px;"
            f"box-shadow:0 30px 80px rgba(0,0,0,.35);{an('up', 0, .5)}'>"
            f"<div style='display:flex;align-items:center;gap:26px'>"
            f"<div style='width:96px;height:96px;border-radius:50%;background:{T['acc'] if dark else T['acc']};color:{T['on']};display:flex;align-items:center;"
            f"justify-content:center;font-size:48px;font-weight:900;flex:none'>{e(ch[:1].upper())}</div>"
            f"<div style='flex:1;min-width:0'><div style='font-size:42px;font-weight:800;white-space:nowrap;overflow:hidden;text-overflow:ellipsis'>{e(ch)}</div>"
            f"<div style='font-size:28px;color:{mut};margin-top:4px'>пост в Telegram</div></div>{tg}</div>"
            f"<div style='font-size:{fs}px;line-height:1.3;margin-top:38px;font-weight:500'>{body_txt}</div>"
            f"<div style='display:flex;justify-content:space-between;align-items:center;margin-top:34px;font-size:28px;color:{mut};"
            f"{an('fade', .5 + len(words) * step, .4)}'><span style='font-style:italic'>{e(note)}</span><span>{e(date)}</span></div></div>")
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
    """Карточка источника — как вырезка статьи: белый лист, название издания с буквой-значком и датой, заголовок,
    ключевая фраза выделена маркером, внизу — адрес сайта. Так зритель сразу видит, откуда факт (как у новостных каналов)."""
    import urllib.parse
    t = str(d.get('title') or d.get('label') or d.get('text') or '').strip()
    t = re.sub(r'^[^\w«"„(]+', '', t)          # значки в начале заголовка поста (⚡️, флаги)
    t = whole(t, 200)                           # оборванный заголовок — целыми предложениями или словами
    q = str(d.get('quote') or '').strip()
    orig = whole(d.get('orig') or '', 170)      # заголовок издания на его языке — под русским (карточка с переводом, 23.12)
    src = str(d.get('source') or '').strip()
    host = urllib.parse.urlparse(str(d.get('url') or '')).netloc.lower().replace('www.', '') if d.get('url') else ''
    if not src:
        src = host or 'Источник'
    if host in ('t.me', 'telegram.me'):
        host = 'Telegram'
    date = nice_date(d.get('date'))
    ac = T['acc']
    hs = size_for(t, [(40, 68), (80, 58), (130, 50), (999, 44)])
    serif = "'Noto Serif','DejaVu Serif',Georgia,serif"
    css = (f".clip{{align-self:center;width:1320px;max-width:1500px;background:#fbfbf8;color:#141414;border-radius:18px;padding:52px 64px 46px;"
           f"box-shadow:0 40px 90px rgba(0,0,0,.45),0 0 0 1px rgba(0,0,0,.06);transform:rotate(-1deg);{an('clipin', 0, .6)}}}"
           "@keyframes clipin{from{opacity:0;transform:translateY(60px) rotate(-3deg) scale(.96)}to{opacity:1;transform:rotate(-1deg)}}"
           f".hd{{display:flex;align-items:center;gap:18px;margin-bottom:28px;font-family:{FONT}}}"
           f".fav{{width:54px;height:54px;border-radius:50%;background:{ac};color:{ink(ac)};display:flex;align-items:center;justify-content:center;"
           f"font-size:30px;font-weight:900}}"
           ".src{font-size:34px;font-weight:800;letter-spacing:-.01em}.dt{font-size:26px;color:#6b6b6b;font-weight:600}"
           f".tag{{margin-left:auto;font-size:20px;font-weight:800;letter-spacing:.18em;color:{ac};border:2px solid {ac};border-radius:8px;padding:5px 12px}}"
           f".hl{{font-family:{serif};font-weight:700;font-size:{hs}px;line-height:1.16}}"
           f".ex{{font-family:{serif};font-size:36px;line-height:1.42;margin-top:26px;color:#2a2a2a}}"
           ".mk{background:linear-gradient(transparent 56%,#FFE066 56%,#FFE066 92%,transparent 92%) no-repeat;background-size:0% 100%;"
           "-webkit-box-decoration-break:clone;box-decoration-break:clone;animation:mk .9s cubic-bezier(.3,.7,.3,1) .85s forwards}"
           "@keyframes mk{to{background-size:100% 100%}}"
           f".or{{font-family:{serif};font-style:italic;font-size:30px;line-height:1.35;margin-top:24px;color:#6b6b6b}}"
           f".ft{{margin-top:30px;padding-top:18px;border-top:2px solid #e6e3dc;font-family:{FONT};font-size:24px;color:#7a7a7a;font-weight:600}}")
    body = (f"<div class=clip><div class=hd><div class=fav>{e(src[:1].upper())}</div><div class=src>{e(src[:40])}</div>"
            + (f"<div class=dt>· {e(date)}</div>" if date else '') + "<div class=tag>ИСТОЧНИК</div></div>"
            + (f"<div class=hl>{e(t)}</div>" if t and q else f"<div class=hl><span class=mk>{e(t)}</span></div>")
            + (f"<div class=ex><span class=mk>«{e(whole(q, 250))}»</span></div>" if q else '')
            + (f"<div class=or>{e(orig)}</div>" if orig else '')
            + (f"<div class=ft>{e(host)} ↗</div>" if host else '') + "</div>")
    return body, css


def map_html(d, T):
    # 04.12: без значка-булавки и «Место события» — название крупно, под ним область и страна (если сценарий их дал)
    sub_ = ' · '.join(x for x in (str(d.get('region') or '').strip(), str(d.get('country') or '').strip()) if x)
    body = (f"<div style='display:flex;align-items:center;gap:44px'>"
            f"<div style='width:46px;height:46px;border-radius:50%;background:{T['acc']};box-shadow:0 0 0 14px {rgba(T['acc'], .22)};{an('pop', .1, .5)}'></div>"
            f"<div style='font-size:{size_for(d.get('place'), [(10, 160), (18, 120), (999, 90)])}px;font-weight:900;line-height:1;{an('left', .3)}'>{e(d.get('place'))}</div></div>"
            + (f"<div style='margin-top:34px;margin-left:90px;font-size:44px;font-weight:700;opacity:.75;{an('left', .5)}'>{e(sub_)}</div>" if sub_ else ''))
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
    elif kind == 'post':
        body, css = post_html(d, T, variant)
    else:
        body, css = card_html(d, T)
    return page(T, body, channel, css, wm)


def chapter(d, brand, seconds=3.0):
    """Заставка главы / сюжета: прозрачный фон (под ней — размытое видео ведущего), крупный заголовок на полупрозрачной
    полосе, над ним — «Часть 2» или «Сюжет 2». Один дизайн на все главы и сюжеты — меняется только текст.
    Появление: полоса раскрывается слева, заголовок «проявляется» с цветным сдвигом, по полосе пробегает блик."""
    ac = hexc(brand.get('accent_color'), '#E53935')
    title = re.sub(r'\s+', ' ', str(d.get('label') or d.get('title') or '')).strip()
    n = str(d.get('chapter_no') or '').strip()
    kick = str(d.get('kicker') or 'Часть').strip()[:20]
    # кегль под ширину: короткое название — одной строкой во всю ширину, длинное — в две строки
    n_ch = max(1, len(title))
    fs = int(max(84, min(220, 1660 / (.8 * n_ch)))) if n_ch <= 24 else int(max(70, min(124, 3200 / (.8 * n_ch))))
    S = float(seconds)
    out = max(.9, S - .42)
    copy = lambda cls: f"<div class='t {cls}' aria-hidden=true>{e(title)}</div>"  # noqa
    css = (f"*{{box-sizing:border-box;margin:0;padding:0}}html,body{{width:{W}px;height:{H}px;overflow:hidden;background:transparent}}"
           f"body{{font-family:{FONT};-webkit-font-smoothing:antialiased}}" + KEYS +
           "@keyframes wout{to{opacity:0;transform:translateX(110px)}}"
           "@keyframes rev{from{clip-path:inset(-20% 100% -20% 0);transform:translateX(-50px)}to{clip-path:inset(-20% -2% -20% 0);transform:none}}"
           "@keyframes g1{0%{opacity:0;transform:translate(-26px,0)}18%{opacity:.95}70%{opacity:.5;transform:translate(7px,0)}100%{opacity:0;transform:none}}"
           "@keyframes g2{0%{opacity:0;transform:translate(26px,0)}18%{opacity:.95}70%{opacity:.5;transform:translate(-7px,0)}100%{opacity:0;transform:none}}"
           "@keyframes sweep{from{transform:translateX(-40%) skewX(-18deg)}to{transform:translateX(260%) skewX(-18deg)}}"
           f".wrap{{position:absolute;inset:0;display:flex;flex-direction:column;justify-content:center;align-items:stretch;"
           f"animation:wout .42s cubic-bezier(.7,0,.84,0) {out:.2f}s forwards}}"
           f".kick{{align-self:center;margin-bottom:30px;background:{ac};color:{ink(ac)};padding:9px 26px 10px;transform:skewX(-12deg);"
           f"box-shadow:0 10px 30px rgba(0,0,0,.35);{an('left', .12, .45)}}}"
           f".kick span{{display:block;transform:skewX(12deg);font-size:32px;font-weight:900;letter-spacing:.2em;text-transform:uppercase;padding-left:.2em}}"
           f".band{{position:relative;padding:36px 110px 46px;text-align:center;overflow:hidden}}"
           f".band .bg{{position:absolute;inset:0;background:linear-gradient(90deg,rgba(0,0,0,0) 0%,rgba(8,10,12,.62) 15%,rgba(8,10,12,.62) 85%,rgba(0,0,0,0) 100%);"
           f"transform-origin:left;{an('wipe', 0, .5, 'cubic-bezier(.7,0,.25,1)')}}}"
           f".band .bg:before,.band .bg:after{{content:'';position:absolute;left:0;right:0;height:2px;"
           f"background:linear-gradient(90deg,transparent,rgba(255,255,255,.28) 20%,rgba(255,255,255,.28) 80%,transparent)}}"
           f".band .bg:before{{top:0}}.band .bg:after{{bottom:0}}"
           f".band .ln{{position:absolute;left:50%;bottom:0;width:260px;height:9px;margin-left:-130px;background:{ac};transform-origin:center;"
           f"box-shadow:0 0 26px {rgba(ac, .55)};{an('wipe', .34, .45)}}}"
           f".band .sh{{position:absolute;top:0;bottom:0;left:0;width:22%;background:linear-gradient(90deg,transparent,rgba(255,255,255,.10),transparent);"
           f"animation:sweep 1.5s cubic-bezier(.4,0,.2,1) .55s both}}"
           f".ttl{{position:relative;display:inline-block;max-width:1700px}}"
           f".t{{font-size:{fs}px;font-weight:900;font-style:italic;text-transform:uppercase;letter-spacing:-.015em;line-height:1.0;color:#fff;"
           f"overflow-wrap:anywhere}}"
           f".main{{position:relative;text-shadow:.045em .045em 0 rgba(0,0,0,.55),0 14px 50px rgba(0,0,0,.45);"
           f"animation:rev .55s cubic-bezier(.2,.8,.2,1) .1s both}}"
           f".c1,.c2{{position:absolute;inset:0}}"
           f".c1{{color:{rgba('#FF2D55', .8)};animation:g1 .6s cubic-bezier(.2,.8,.2,1) .1s both}}"
           f".c2{{color:{rgba('#29E0FF', .8)};animation:g2 .6s cubic-bezier(.2,.8,.2,1) .1s both}}")
    kick_html = f"<div class=kick><span>{e(kick)} {e(n)}</span></div>" if n else ''
    return (f"<html><head><meta charset=utf-8><style>{css}</style></head><body><div class=wrap>{kick_html}"
            f"<div class=band><div class=bg></div><div class=sh></div><div class=ttl>{copy('c1')}{copy('c2')}"
            f"<div class='t main'>{e(title)}</div></div><div class=ln></div></div></div></body></html>")


def lower(d, brand, seconds=4.0):
    """Плашка снизу поверх ведущего (видео не закрывает): название сервиса, человека, термина или источника.
    Цветная полоса растёт, панель раскрывается слева, текст въезжает; в конце панель уходит влево."""
    ac = hexc(brand.get('accent_color'), '#E53935')
    title = re.sub(r'\s+', ' ', str(d.get('label') or d.get('title') or '')).strip()[:48]
    sub = re.sub(r'\s+', ' ', str(d.get('sub') or '')).strip()[:70]
    kick = re.sub(r'\s+', ' ', str(d.get('kicker') or '')).strip()[:24]
    if d.get('photo') or d.get('bio') or d.get('tag'):
        return person(d, brand, seconds)
    if kick.lower() in ('человек', 'персона', 'имя', 'кто это'):   # и так видно, что это человек
        kick = ''
    S = float(seconds)
    out = max(1.0, S - .45)
    tfs = 50 if len(title) <= 22 else (42 if len(title) <= 34 else 36)
    css = (f"*{{box-sizing:border-box;margin:0;padding:0}}html,body{{width:{W}px;height:{H}px;overflow:hidden;background:transparent}}"
           f"body{{font-family:{FONT};-webkit-font-smoothing:antialiased}}" + KEYS +
           "@keyframes bar{from{transform:scaleY(0)}to{transform:scaleY(1)}}"
           "@keyframes open{from{clip-path:inset(0 100% 0 0)}to{clip-path:inset(0 0 0 0)}}"
           "@keyframes shut{from{clip-path:inset(0 0 0 0);opacity:1}to{clip-path:inset(0 100% 0 0);opacity:.6}}"
           f".box{{position:absolute;left:84px;bottom:212px;display:flex;align-items:stretch;max-width:1180px;"
           f"filter:drop-shadow(0 18px 40px rgba(0,0,0,.45));animation:shut .42s cubic-bezier(.7,0,.84,0) {out:.2f}s forwards}}"
           f".bar{{width:12px;background:{ac};transform-origin:50% 100%;{an('bar', 0, .28, 'cubic-bezier(.2,.8,.2,1)')}}}"
           f".pn{{background:linear-gradient(100deg,rgba(14,16,18,.92),rgba(14,16,18,.80));padding:18px 38px 20px 28px;"
           f"{an('open', .12, .42, 'cubic-bezier(.7,0,.25,1)')}}}"
           f".k{{font-size:20px;font-weight:800;letter-spacing:.22em;text-transform:uppercase;color:{ac};margin-bottom:6px;{an('left', .3, .4)}}}"
           f".t{{font-size:{tfs}px;font-weight:800;line-height:1.08;color:#fff;{an('left', .26, .45)}}}"
           f".s{{font-size:28px;font-weight:500;line-height:1.25;color:rgba(255,255,255,.78);margin-top:6px;{an('left', .38, .45)}}}")
    body = ("<div class=box><div class=bar></div><div class=pn>" + (f"<div class=k>{e(kick)}</div>" if kick else '')
            + f"<div class=t>{e(title)}</div>" + (f"<div class=s>{e(sub)}</div>" if sub else '') + "</div></div>")
    return f"<html><head><meta charset=utf-8><style>{css}</style></head><body>{body}</body></html>"


def two_lines(t, lim=48):
    """Строка о человеке — не больше двух ровных строк: две фразы — каждая на своей строке, одна длинная — делится у середины."""
    t = str(t or '')
    if len(t) <= lim:
        return [t] if t else []
    m = re.match(r'^(.{8,}?[.!?])\s+(.{8,})$', t)
    if m and max(len(m.group(1)), len(m.group(2))) <= lim + 6:
        return [m.group(1), m.group(2)]
    cut_ = min((i for i, c in enumerate(t) if c == ' '), key=lambda i: abs(i - len(t) / 2 - 2), default=0)
    return [t[:cut_], t[cut_ + 1:]] if cut_ else [t]


def person(d, brand, seconds=6.0, vert=False):
    """Карточка «кто это» поверх ведущего (23.12): фото, имя, должность, одна строка о человеке; у пропагандиста — метка.
    d: label — имя, sub — должность, bio — строка о человеке, photo — data:image или пусто, tag — метка. vert — кадр 9:16.
    Стоит ниже подбородка ведущего и выше субтитров. Панель раскрывается слева, строки поднимаются по очереди, в конце уходит туда же."""
    ac = hexc(brand.get('accent_color'), '#E53935')
    clean_ = lambda k, n: re.sub(r'\s+', ' ', str(d.get(k) or '')).strip()[:n]  # noqa: E731
    name, role, bio, tag, photo = clean_('label', 48), clean_('sub', 90), whole(d.get('bio') or '', 96), clean_('tag', 44), str(d.get('photo') or '')
    photo = photo if photo.startswith('data:image/') else ''
    S = float(seconds)
    out = max(1.4, S - .42)
    w, h = (1080, 1920) if vert else (W, H)
    left, bottom, tw, ph = (56, 600, 640 if photo else 860, 236) if vert else (84, 152, 690 if photo else 800, 212)
    tfs = 48 if len(name) <= 20 else (42 if len(name) <= 28 else 36)
    rise = lambda t: f"animation:rise .45s cubic-bezier(.2,.8,.2,1) {t}s both"  # noqa: E731
    css = (f"*{{box-sizing:border-box;margin:0;padding:0}}html,body{{width:{w}px;height:{h}px;overflow:hidden;background:transparent}}"
           f"body{{font-family:{FONT};-webkit-font-smoothing:antialiased}}"
           "@keyframes open{from{clip-path:inset(0 100% 0 0 round 14px)}to{clip-path:inset(0 0 0 0 round 14px)}}"
           "@keyframes shut{from{clip-path:inset(0 0 0 0 round 14px);opacity:1}to{clip-path:inset(0 100% 0 0 round 14px);opacity:.5}}"
           "@keyframes rise{from{opacity:0;transform:translateY(16px)}to{opacity:1;transform:none}}"
           "@keyframes soft{from{opacity:0;transform:scale(1.07)}to{opacity:1;transform:none}}"
           f".box{{position:absolute;left:{left}px;bottom:{bottom}px;animation:shut .4s cubic-bezier(.7,0,.84,0) {out:.2f}s forwards}}"
           f".in{{display:flex;align-items:stretch;min-height:{ph}px;border-radius:14px;overflow:hidden;background:rgba(15,17,20,.94);"
           f"animation:open .5s cubic-bezier(.65,0,.2,1) both}}"
           f".bar{{width:10px;flex:none;background:{ac}}}"
           f".ph{{width:{int(ph * .84)}px;flex:none;position:relative;overflow:hidden;background:#24282e}}"
           f".ph img{{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;object-position:50% 20%;animation:soft .9s cubic-bezier(.2,.8,.2,1) .18s both}}"
           f".tx{{padding:22px 40px 24px 32px;display:flex;flex-direction:column;justify-content:center;max-width:{tw + 72}px}}"
           f".t{{font-size:{tfs}px;font-weight:800;line-height:1.08;letter-spacing:-.01em;color:#fff;{rise(.28)}}}"
           f".s{{font-size:29px;font-weight:600;line-height:1.24;color:rgba(255,255,255,.92);margin-top:7px;{rise(.36)}}}"
           f".b{{font-size:26px;font-weight:500;line-height:1.32;color:rgba(255,255,255,.68);margin-top:10px;white-space:nowrap;{rise(.44)}}}"
           f".g{{align-self:flex-start;margin-top:13px;font-size:23px;font-weight:700;color:{'#fff' if 1.05 / (lum(ac) + .05) >= 3 else ink(ac)};background:{ac};border-radius:7px;padding:5px 14px 6px;{rise(.52)}}}")
    body = ("<div class=box><div class=in><div class=bar></div>" + (f"<div class=ph><img src='{e(photo)}'></div>" if photo else '') + f"<div class=tx><div class=t>{e(name)}</div>"
            + (f"<div class=s>{e(role)}</div>" if role else '') + (f"<div class=b>{'<br>'.join(e(x) for x in two_lines(bio))}</div>" if bio else '') + (f"<div class=g>{e(tag)}</div>" if tag else '')
            + "</div></div></div>")
    return f"<html><head><meta charset=utf-8><style>{css}</style></head><body>{body}</body></html>"


def callout(d, brand, seconds=3.0):
    """Крупная надпись поверх ведущего: ключевое слово или цифра момента на цветной наклейке справа.
    Наклейка «шлёпается» с поворотом, вокруг — короткие штрихи, в конце уменьшается и гаснет."""
    ac = hexc(brand.get('accent_color'), '#E53935')
    title = re.sub(r'\s+', ' ', str(d.get('label') or d.get('title') or '')).strip()[:18]
    sub = re.sub(r'\s+', ' ', str(d.get('sub') or '')).strip()[:40]
    S = float(seconds)
    out = max(.9, S - .38)
    n = max(1, len(title))
    fs = int(max(60, min(124, 560 / (.70 * n))))  # наклейка не шире ~трети кадра: лицо ведущего не закрывает
    css = (f"*{{box-sizing:border-box;margin:0;padding:0}}html,body{{width:{W}px;height:{H}px;overflow:hidden;background:transparent}}"
           f"body{{font-family:{FONT};-webkit-font-smoothing:antialiased}}" + KEYS +
           "@keyframes slap{0%{opacity:0;transform:rotate(-9deg) scale(.45)}60%{opacity:1;transform:rotate(-2deg) scale(1.08)}100%{opacity:1;transform:rotate(-4deg) scale(1)}}"
           "@keyframes bye{to{opacity:0;transform:rotate(-4deg) scale(.82)}}"
           "@keyframes dash{0%{opacity:0;transform:rotate(var(--a)) translateX(0) scaleX(.2)}30%{opacity:1}100%{opacity:0;transform:rotate(var(--a)) translateX(60px) scaleX(1)}}"
           f".wrap{{position:absolute;right:120px;top:250px;display:flex;flex-direction:column;align-items:flex-end;"
           f"animation:bye .38s cubic-bezier(.7,0,.84,0) {out:.2f}s forwards}}"
           f".st{{position:relative;background:{ac};color:{ink(ac)};padding:14px 34px 18px;border-radius:14px;"
           f"box-shadow:0 22px 60px rgba(0,0,0,.45),inset 0 -6px 0 rgba(0,0,0,.12);transform-origin:80% 50%;"
           f"animation:slap .42s cubic-bezier(.2,.8,.2,1) .02s both}}"
           f".t{{font-size:{fs}px;font-weight:900;font-style:italic;text-transform:uppercase;letter-spacing:-.01em;line-height:1;white-space:nowrap}}"
           f".s{{margin-top:16px;background:rgba(14,16,18,.86);color:#fff;font-size:34px;font-weight:700;padding:8px 18px 10px;border-radius:10px;"
           f"{an('up', .22, .4)}}}"
           f".d{{position:absolute;left:-30px;top:50%;width:46px;height:8px;margin-top:-4px;border-radius:4px;background:{ac};"
           f"transform-origin:100% 50%;animation:dash .5s cubic-bezier(.2,.8,.2,1) .12s both}}")
    dashes = ''.join(f"<div class=d style='--a:{a}deg;left:{x}px;top:{y}%'></div>" for a, x, y in ((-160, -40, 30), (180, -46, 55), (160, -40, 80)))
    body = (f"<div class=wrap><div class=st>{dashes}<div class=t>{e(title)}</div></div>"
            + (f"<div class=s>{e(sub)}</div>" if sub else '') + "</div>")
    return f"<html><head><meta charset=utf-8><style>{css}</style></head><body>{body}</body></html>"


OVERLAY_KINDS = ('lower', 'callout')  # надписи поверх видео: прозрачный фон, ведущий виден


def initials(name):
    """Монограмма канала: первые буквы двух первых значимых слов («Автоматизация и уроки» → «АУ»)."""
    words = re.findall(r'[0-9A-Za-zА-Яа-яЁёІіЇїЄєҐґ]+', str(name or ''))
    big = [w for w in words if len(w) > 2 or w[0].isdigit()] or words
    return ''.join(w[0] for w in big[:2]).upper() or 'TV'


def cat_svg():
    """Свой кот-талисман плашки подписки (не чей-то персонаж): тёмная мордочка, жёлтые глаза, розовый нос.
    Слои — отдельными группами, каждую анимирует плашка: выглядывает, мяукает, моргает, глаза-сердечки, довольные глаза."""
    fur, eye, pink, line = '#1d1f22', '#FFD54F', '#ff8fab', 'rgba(255,255,255,.85)'
    return (
        "<svg class=cat viewBox='0 0 124 124' width='124' height='124'>"
        "<g class=peek><g class=tilt>"
        f"<g class=earL><path d='M30 58 L36 22 L58 42 Z' fill='{fur}'/><path d='M36 48 L39 31 L50 42 Z' fill='{pink}'/></g>"
        f"<g class=earR><path d='M94 58 L88 22 L66 42 Z' fill='{fur}'/><path d='M88 48 L85 31 L74 42 Z' fill='{pink}'/></g>"
        f"<ellipse cx='62' cy='74' rx='38' ry='33' fill='{fur}'/>"
        "<g class=eyes><g class=blink>"
        f"<ellipse cx='48' cy='70' rx='7.5' ry='9' fill='{eye}'/><ellipse cx='48' cy='70' rx='2.4' ry='7' fill='#111'/>"
        f"<ellipse cx='76' cy='70' rx='7.5' ry='9' fill='{eye}'/><ellipse cx='76' cy='70' rx='2.4' ry='7' fill='#111'/>"
        "<circle cx='50.5' cy='66' r='1.8' fill='#fff'/><circle cx='78.5' cy='66' r='1.8' fill='#fff'/></g></g>"
        "<g class=hearts>"
        "<path d='M48 78 C38 70 40 61 45 61 C47 61 48 63 48 64 C48 63 49 61 51 61 C56 61 58 70 48 78 Z' fill='#ff3b5c'/>"
        "<path d='M76 78 C66 70 68 61 73 61 C75 61 76 63 76 64 C76 63 77 61 79 61 C84 61 86 70 76 78 Z' fill='#ff3b5c'/></g>"
        f"<g class=happy fill='none' stroke='{eye}' stroke-width='3.4' stroke-linecap='round'>"
        "<path d='M41 71 Q48 62 55 71'/><path d='M69 71 Q76 62 83 71'/></g>"
        f"<path d='M58 81 L66 81 L62 86 Z' fill='{pink}'/>"
        f"<path class=mouthC d='M55 89 Q58.5 93 62 89 Q65.5 93 69 89' fill='none' stroke='{line}' stroke-width='2' stroke-linecap='round'/>"
        "<ellipse class=mouthO cx='62' cy='93' rx='6' ry='7' fill='#7a1c2e'/>"
        f"<g stroke='{line}' stroke-width='1.6' stroke-linecap='round'>"
        "<path d='M44 84 L22 80'/><path d='M44 88 L21 89'/><path d='M45 92 L24 98'/>"
        "<path d='M80 84 L102 80'/><path d='M80 88 L103 89'/><path d='M79 92 L100 98'/></g>"
        "</g></g></svg>")


def cat_css(S, BX, BY, kf):
    """Анимации кота: выглядывает из кружка, мяукает (с облачком «мяу!»), дёргает ушами, моргает,
    на лайк — глаза-сердечки, на подписку — довольные глаза, на колокольчик — подпрыгивает, в конце прячется."""
    T = lambda v: 'transform:' + v  # noqa: E731
    return (".cat g{transform-box:fill-box;transform-origin:center}.cat .peek{transform-origin:50% 100%}.cat .tilt{transform-origin:50% 90%}"
            ".cat .earL{transform-origin:70% 100%}.cat .earR{transform-origin:30% 100%}"
            + kf('peek', [(0, T('translateY(70px)')), (.18, T('translateY(70px)')), (.5, T('translateY(-4px)')), (.62, T('none')),
                          (S - .5, T('none')), (S - .3, T('translateY(70px)')), (S, T('translateY(70px)'))])
            + kf('tilt', [(0, T('none')), (.78, T('none')), (.9, T('rotate(-7deg) scale(1.04)')), (1.2, T('rotate(-7deg) scale(1.04)')),
                          (1.34, T('none')), (2.86, T('none')), (2.96, T('translateY(-5px)')), (3.06, T('none')), (S, T('none'))])
            + kf('earL', [(0, T('none')), (.66, T('none')), (.72, T('rotate(-16deg)')), (.8, T('none')),
                          (2.86, T('none')), (2.92, T('rotate(-14deg)')), (3.0, T('none')), (S, T('none'))])
            + kf('earR', [(0, T('none')), (.72, T('none')), (.78, T('rotate(16deg)')), (.86, T('none')),
                          (2.9, T('none')), (2.96, T('rotate(14deg)')), (3.04, T('none')), (S, T('none'))])
            + kf('blink', [(0, T('none')), (1.4, T('none')), (1.46, T('scaleY(.1)')), (1.52, T('none')),
                           (3.6, T('none')), (3.66, T('scaleY(.1)')), (3.72, T('none')), (S, T('none'))])
            + kf('eyes', [(0, 'opacity:1'), (1.5, 'opacity:1'), (1.52, 'opacity:0'), (2.74, 'opacity:0'), (2.78, 'opacity:1'), (S, 'opacity:1')])
            + kf('hearts', [(0, 'opacity:0;' + T('scale(.3)')), (1.5, 'opacity:0;' + T('scale(.3)')), (1.6, 'opacity:1;' + T('scale(1.25)')),
                            (1.72, 'opacity:1;' + T('scale(1)')), (2.14, 'opacity:1;' + T('scale(1)')), (2.18, 'opacity:0;' + T('scale(.3)')),
                            (S, 'opacity:0;' + T('scale(.3)'))])
            + kf('happy', [(0, 'opacity:0'), (2.18, 'opacity:0'), (2.22, 'opacity:1'), (2.74, 'opacity:1'), (2.78, 'opacity:0'), (S, 'opacity:0')])
            + kf('mouthC', [(0, 'opacity:1'), (.82, 'opacity:1'), (.84, 'opacity:0'), (1.24, 'opacity:0'), (1.26, 'opacity:1'), (S, 'opacity:1')])
            + kf('mouthO', [(0, T('scale(0)')), (.82, T('scale(0)')), (.92, T('scale(1.1)')), (1.16, T('scale(.9)')), (1.26, T('scale(0)')), (S, T('scale(0)'))])
            + kf('meow', [(0, 'opacity:0;' + T('scale(.4) rotate(-8deg)')), (.84, 'opacity:0;' + T('scale(.4) rotate(-8deg)')),
                          (.96, 'opacity:1;' + T('scale(1.08) rotate(4deg)')), (1.06, 'opacity:1;' + T('scale(1) rotate(4deg)')),
                          (1.42, 'opacity:1;' + T('scale(1) rotate(4deg)')), (1.54, 'opacity:0;' + T('scale(.6) rotate(4deg)')), (S, 'opacity:0')])
            + f".cat .peek{{animation:peek {S}s cubic-bezier(.3,.7,.3,1) 0s both}}.cat .tilt{{animation:tilt {S}s ease-in-out 0s both}}"
            + f".cat .earL{{animation:earL {S}s linear 0s both}}.cat .earR{{animation:earR {S}s linear 0s both}}"
            + f".cat .blink{{animation:blink {S}s linear 0s both}}.cat .eyes{{animation:eyes {S}s linear 0s both}}"
            + f".cat .hearts{{animation:hearts {S}s cubic-bezier(.2,.8,.2,1) 0s both}}.cat .happy{{animation:happy {S}s linear 0s both}}"
            + f".cat .mouthC{{animation:mouthC {S}s linear 0s both}}.cat .mouthO{{animation:mouthO {S}s ease-out 0s both}}"
            + f".meow{{position:absolute;left:{BX + 50}px;top:{BY - 80}px;padding:8px 16px 9px;border-radius:18px 18px 18px 4px;background:#fff;"
            + "color:#141414;font-size:24px;font-weight:900;letter-spacing:.02em;box-shadow:0 8px 22px rgba(0,0,0,.35);transform-origin:0% 100%;"
            + f"animation:meow {S}s cubic-bezier(.2,.8,.2,1) 0s both}}")


def subscribe(brand, seconds=5.0):
    """Плашка «лайк и подписка» поверх видео (прозрачный фон): из кружка-монограммы справа «вырастает» карточка канала,
    курсор ставит лайк, жмёт «Подписаться» и колокольчик, карточка сворачивается обратно в кружок.
    Цвета — направления; одна и та же плашка во всех роликах. Иконки — Tabler (MIT)."""
    bg, ac = hexc(brand.get('brand_color'), '#111111'), hexc(brand.get('accent_color'), '#E53935')
    on = ink(ac)
    S = max(4.2, float(seconds))
    pc = lambda t: '%.2f%%' % max(0.0, min(100.0, t / S * 100))  # noqa: время → доля анимации
    def kf(name, pts):  # [(секунда, 'css'), …] → @keyframes с долями от общей длительности
        return '@keyframes %s{%s}' % (name, ''.join('%s{%s}' % (pc(t), v) for t, v in pts))
    PX, PY, PW, PH = W - 64 - 440, 176, 440, 668          # карточка: справа, выше субтитров
    BX, BY = 220, 104                                      # центр монограммы внутри карточки
    LIKE, BELL, BTN = (PX + 156, PY + 468), (PX + 284, PY + 468), (PX + 220, PY + 588)
    TIP = (7, 10)                                          # кончик курсора внутри иконки 58 px
    cur = lambda xy: 'transform:translate(%dpx,%dpx)' % (xy[0] - TIP[0], xy[1] - TIP[1])  # noqa
    start, leave = (W - 40, H - 70), (W - 50, H - 110)
    channel = str(brand.get('channel') or '').strip()
    nfs = 30 if len(channel) <= 18 else (26 if len(channel) <= 30 else 22)
    def svg(name, size, color, filled=False, sw=1.8):
        body = ICONS.get(name, '')
        paint = f"fill='{color}' stroke='none'" if filled else (f"fill='none' stroke='{color}' stroke-width='{sw}' "
                                                                 "stroke-linecap='round' stroke-linejoin='round'")
        return f"<svg viewBox='0 0 24 24' width='{size}' height='{size}' {paint}>{body}</svg>"
    noise = ("url(\"data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='180' height='180'>"
             "<filter id='n'><feTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='2' stitchTiles='stitch'/>"
             "<feColorMatrix values='0 0 0 0 1 0 0 0 0 1 0 0 0 0 1 0 0 0 .07 0'/></filter>"
             "<rect width='100%' height='100%' filter='url(%23n)'/></svg>\")")
    clip = lambda r: f'clip-path:circle({r}px at {BX}px {BY}px)'  # noqa
    css = (f"*{{box-sizing:border-box;margin:0;padding:0}}html,body{{width:{W}px;height:{H}px;overflow:hidden;background:transparent}}"
           f"body{{font-family:{FONT};-webkit-font-smoothing:antialiased;color:#fff}}"
           + kf('grow', [(0, clip(0)), (.18, clip(66)), (.24, clip(66)), (.72, clip(1000)), (S - .62, clip(1000)), (S - .26, clip(66)), (S - .08, clip(0)), (S, clip(0))])
           + kf('badge', [(0, 'transform:scale(0)'), (.18, 'transform:scale(1.12)'), (.3, 'transform:scale(1)'),
                          (S - .3, 'transform:scale(1)'), (S - .08, 'transform:scale(0)'), (S, 'transform:scale(0)')])
           + kf('ring', [(0, 'transform:scale(.9);opacity:0'), (.2, 'transform:scale(.95);opacity:.9'), (.75, 'transform:scale(1.7);opacity:0'), (S, 'transform:scale(1.7);opacity:0')])
           + kf('move', [(0, cur(start)), (1.0, cur(start)), (1.4, cur(LIKE)), (1.66, cur(LIKE)), (2.1, cur(BTN)), (2.36, cur(BTN)),
                         (2.76, cur(BELL)), (3.06, cur(BELL)), (3.55, cur(leave)), (S, cur(leave))])
           + kf('cvis', [(0, 'opacity:0'), (.98, 'opacity:0'), (1.12, 'opacity:1'), (3.3, 'opacity:1'), (3.52, 'opacity:0'), (S, 'opacity:0')])
           + kf('click', [(0, 'transform:scale(1)'), (1.44, 'transform:scale(1)'), (1.5, 'transform:scale(.8)'), (1.6, 'transform:scale(1)'),
                          (2.14, 'transform:scale(1)'), (2.2, 'transform:scale(.8)'), (2.3, 'transform:scale(1)'),
                          (2.8, 'transform:scale(1)'), (2.86, 'transform:scale(.8)'), (2.96, 'transform:scale(1)'), (S, 'transform:scale(1)')])
           + "@keyframes in{from{opacity:0;transform:translateY(18px)}to{opacity:1;transform:none}}"
           "@keyframes gone{to{opacity:0;transform:translateY(-8px)}}"
           "@keyframes show{from{opacity:0;transform:scale(.6)}60%{opacity:1;transform:scale(1.14)}to{opacity:1;transform:scale(1)}}"
           "@keyframes hide{to{opacity:0;transform:scale(.85)}}"
           "@keyframes rip{0%{opacity:0;transform:scale(.2)}10%{opacity:.95}100%{opacity:0;transform:scale(2.6)}}"
           "@keyframes burst{0%{opacity:0;transform:rotate(var(--a)) translateY(0) scale(1)}10%{opacity:1}100%{opacity:0;transform:rotate(var(--a)) translateY(-62px) scale(.3)}}"
           "@keyframes swing{0%{transform:rotate(0)}15%{transform:rotate(16deg)}32%{transform:rotate(-13deg)}50%{transform:rotate(9deg)}68%{transform:rotate(-6deg)}84%{transform:rotate(3deg)}100%{transform:rotate(0)}}"
           f".panel{{position:absolute;left:{PX}px;top:{PY}px;width:{PW}px;height:{PH}px;border-radius:36px;overflow:hidden;"
           f"background:{noise},radial-gradient(420px 260px at 50% 0%,{rgba(ac, .34)},transparent 70%),"
           f"linear-gradient(165deg,{mix(bg, ac, .22)} 0%,{shade(bg, .92)} 46%,{shade(bg, .58)} 100%);"
           f"box-shadow:0 40px 100px rgba(0,0,0,.55),inset 0 0 0 1px rgba(255,255,255,.10);"
           f"animation:grow {S}s cubic-bezier(.4,0,.2,1) 0s both}}"
           f".badge{{position:absolute;left:{BX - 62}px;top:{BY - 62}px;width:124px;height:124px;border-radius:50%;"
           f"background:linear-gradient(145deg,{shade(ac, 1.18)},{ac} 55%,{shade(ac, .78)});color:{on};display:flex;align-items:center;"
           f"justify-content:center;font-size:50px;font-weight:900;letter-spacing:-.02em;box-shadow:0 14px 34px {rgba(ac, .45)};"
           f"overflow:hidden;animation:badge {S}s cubic-bezier(.3,.7,.3,1) 0s both}}"
           + cat_css(S, BX, BY, kf) +
           f".ring{{position:absolute;left:{PX + BX - 66}px;top:{PY + BY - 66}px;width:132px;height:132px;border-radius:50%;"
           f"border:4px solid {ac};animation:ring {S}s ease-out 0s both}}"
           f".el{{position:absolute;left:0;right:0;text-align:center;opacity:0}}"
           f".nm{{top:186px;padding:0 34px;font-size:{nfs}px;font-weight:700;line-height:1.2;color:rgba(255,255,255,.92);"
           f"display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}}"
           f".kk{{top:272px;font-size:22px;font-weight:800;letter-spacing:.22em;text-transform:uppercase;color:{ac}}}"
           f".hd{{top:306px;font-size:38px;font-weight:900;line-height:1.1;color:#fff}}"
           f".ic{{top:416px;height:104px}}"
           f".ib{{position:absolute;top:0;width:104px;height:104px;border-radius:30px;background:rgba(255,255,255,.08);"
           f"box-shadow:inset 0 0 0 1px rgba(255,255,255,.12);display:flex;align-items:center;justify-content:center}}"
           f".ib .on{{position:absolute;inset:0;border-radius:30px;background:{ac};display:flex;align-items:center;justify-content:center;"
           f"box-shadow:0 10px 30px {rgba(ac, .5)};opacity:0}}"
           f".lk{{left:104px}}.bl{{left:232px}}"
           f".lk .on{{animation:show .38s cubic-bezier(.2,.8,.2,1) 1.5s both}}"
           f".bl .on{{animation:show .38s cubic-bezier(.2,.8,.2,1) 2.86s both}}"
           f".bl .on svg{{transform-origin:50% 12%;animation:swing .8s ease-in-out 2.96s both}}"
           f".bt{{top:548px;left:36px;right:36px;height:80px}}"
           f".bt .a,.bt .b{{position:absolute;inset:0;border-radius:40px;display:flex;align-items:center;justify-content:center;gap:12px;"
           f"font-size:30px;font-weight:800}}"
           f".bt .a{{background:{ac};color:{on};box-shadow:0 14px 34px {rgba(ac, .45)};animation:hide .22s ease 2.2s forwards}}"
           f".bt .b{{background:rgba(255,255,255,.14);color:#fff;box-shadow:inset 0 0 0 1px rgba(255,255,255,.16);opacity:0;"
           f"animation:show .34s cubic-bezier(.2,.8,.2,1) 2.24s both}}"
           f".p{{position:absolute;left:{LIKE[0] - 6}px;top:{LIKE[1] - 6}px;width:12px;height:12px;border-radius:50%;background:{ac};"
           f"opacity:0;animation:burst .5s cubic-bezier(.2,.8,.2,1) 1.52s both}}"
           f".rp{{position:absolute;width:44px;height:44px;margin:-22px 0 0 -22px;border-radius:50%;border:3px solid rgba(255,255,255,.9);opacity:0}}"
           f".cur{{position:absolute;left:0;top:0;animation:move {S}s cubic-bezier(.45,0,.2,1) 0s both}}"
           f".cur i{{display:block;transform-origin:{TIP[0]}px {TIP[1]}px;animation:click {S}s linear 0s both,cvis {S}s linear 0s both;"
           f"filter:drop-shadow(0 4px 10px rgba(0,0,0,.45))}}")
    t_in = lambda d0: f"animation:in .45s cubic-bezier(.2,.8,.2,1) {d0:.2f}s both,gone .26s ease {S - .78:.2f}s forwards"  # noqa
    parts = ''.join(f"<div class=p style='--a:{a}deg'></div>" for a in (-75, -40, 0, 40, 75))
    rips = ''.join(f"<div class=rp style='left:{x}px;top:{y}px;animation:rip .5s ease-out {t:.2f}s both'></div>"
                   for (x, y), t in ((LIKE, 1.5), (BTN, 2.2), (BELL, 2.86)))
    pointer = (f"<svg viewBox='0 0 24 24' width='58' height='58'><g fill='#ffffff' stroke='#141414' stroke-width='1.1' "
               f"stroke-linejoin='round'>{ICONS.get('pointer-filled', '')}</g></svg>")
    body = (f"<div class=ring></div><div class=panel><div class=badge>{cat_svg()}</div><div class=meow>мяу!</div>"
            f"<div class='el nm' style='{t_in(.42)}'>{e(channel)}</div>"
            f"<div class='el kk' style='{t_in(.5)}'>Понравилось?</div>"
            f"<div class='el hd' style='{t_in(.58)}'>Поставь лайк<br>и подпишись</div>"
            f"<div class='el ic' style='{t_in(.66)}'>"
            f"<div class='ib lk'>{svg('thumb-up', 54, '#ffffff')}<div class=on>{svg('thumb-up-filled', 54, on, True)}</div></div>"
            f"<div class='ib bl'>{svg('bell', 54, '#ffffff')}<div class=on>{svg('bell-ringing-filled', 54, on, True)}</div></div></div>"
            f"<div class='el bt' style='{t_in(.74)}'><div class=a>Подписаться</div>"
            f"<div class=b>{svg('check', 34, '#ffffff', sw=2.6)}Вы подписаны</div></div></div>"
            f"{parts}{rips}<div class=cur><i>{pointer}</i></div>")
    return f"<html><head><meta charset=utf-8><style>{css}</style></head><body>{body}</body></html>"

# ---------- обложка выпуска для YouTube (1280×720) ----------
CW, CH = 1280, 720
COVER_FONT = "'Fira Sans Extra Condensed','Montserrat','Noto Sans',sans-serif"
_COVER_FIT = """<script>(function(){
  function fitW(el,max,min,w){var s=max;el.style.fontSize=s+'px';while(el.scrollWidth>w&&s>min){s-=2;el.style.fontSize=s+'px';}return s;}
  function fitH(el,max,min,h){var s=max;el.style.fontSize=s+'px';while(el.scrollHeight>h&&s>min){s-=2;el.style.fontSize=s+'px';}return s;}
  function go(){
    var a=document.querySelector('.l1 span'),b=document.querySelector('.l2 span'),q=document.querySelector('.q');
    var s1=a?fitW(a,%(m1)d,%(n1)d,%(w1)d):0, s2=b?fitW(b,%(m2)d,%(n2)d,%(w2)d):0;
    if(a&&b&&s2>s1){b.style.fontSize=s1+'px';}
    if(q){fitH(q,52,30,%(qh)d);}
    document.body.setAttribute('data-ready','1');
  }
  (document.fonts&&document.fonts.ready?document.fonts.ready:Promise.resolve()).then(go,go);
})();</script>"""


def _outline(px, color='#000'):
    """Обводка букв тенями (надёжнее, чем -webkit-text-stroke: тот съедает буквы изнутри)."""
    pts = [(1, 0), (.92, .38), (.71, .71), (.38, .92), (0, 1), (-.38, .92), (-.71, .71), (-.92, .38),
           (-1, 0), (-.92, -.38), (-.71, -.71), (-.38, -.92), (0, -1), (.38, -.92), (.71, -.71), (.92, -.38)]
    return ','.join('%.1fpx %.1fpx 0 %s' % (x * px, y * px, color) for x, y in pts)


def _cover_img(cls, p, bw, tx, ty=.4, grow=1.0):
    """Фото в окне обложки шириной bw: увеличиваем, чтобы закрыть окно, и сдвигаем так, чтобы самое интересное место
    (p.x, p.y — доли от сервера) встало в точку окна (tx, ty) — выше строк текста.
    grow — во сколько раз можно приблизить ещё, если лицо иначе не увести в точку tx (29.12: лицо пряталось под строками)."""
    if isinstance(p, str):
        return '<div class="ph %s"><img src="%s"></div>' % (cls, e(p))
    iw, ih = max(1, int(p.get('w') or 1)), max(1, int(p.get('h') or 1))
    sy = float(p.get('y', .4))
    k = max(bw / iw, CH / ih)
    if sy > ty:  # главное внизу кадра (огонь, толпа) — чуть приближаем, чтобы поднять его над текстом (не больше чем в 1,4 раза)
        k *= min(1.4, max(1.0, (1 - ty) / max(.05, 1 - sy) * CH / (ih * k)))
    if grow > 1 and p.get('face') and float(p.get('x', .5)) > .05:
        k = max(k, min(k * grow, tx * bw / (float(p.get('x', .5)) * iw)))
    w, h = iw * k, ih * k
    ox = min(0.0, max(bw - w, tx * bw - float(p.get('x', .5)) * w))
    oy = min(0.0, max(CH - h, ty * CH - sy * h))
    return ('<div class="ph %s"><img class="fix" src="%s" style="width:%.0fpx;height:%.0fpx;left:%.0fpx;top:%.0fpx"></div>'
            % (cls, e(p.get('src') or ''), w + 1, h + 1, ox, oy))


def cover_html(d, brand):
    """Обложка выпуска: одно-два фото из источников (два — с косым белым швом), снизу две строки крупного текста:
    первая на ленте цвета канала, вторая белая с чёрной обводкой; справа сверху — плашка канала с датой,
    слева сверху — короткая цитата, если есть. Размер текста подбирает скрипт в самой странице; когда подобрал —
    у body появляется data-ready=1, после этого сервер делает снимок. d.photos — картинки (data: URI)."""
    bc = hexc((brand or {}).get('accent_color'), '#E53935')
    # 08.12 этап 2: цвет ленты — из ротации обложек (d.color); плашка «канал | дата» — всегда цвет канала (узнаваемость).
    # Без d.color всё как раньше: и лента, и плашка цвета канала
    ac = hexc(d.get('color'), bc)
    photos = [p for p in (d.get('photos') or []) if p][:2]
    lines = [str(x).strip() for x in (d.get('lines') or []) if str(x or '').strip()][:2]
    quote = str(d.get('quote') or '').strip().strip('«»"„“” ')
    label, date = str(d.get('label') or '').strip(), str(d.get('date') or '').strip()
    if len(photos) == 2:
        bg = (_cover_img('pa', photos[0], 794, .42) + _cover_img('pb', photos[1], 614, .62) + '<div class="seam"></div>')
    elif photos:
        bg = _cover_img('p1', photos[0], CW, .5)
    else:
        bg = '<div class="ph p0"></div>'
    badge = ''
    if label or date:
        badge = ('<div class="badge">' + ('<b><span>%s</span></b>' % e(label) if label else '')
                 + ('<i><span>%s</span></i>' % e(date) if date else '') + '</div>')
    q = '<div class="q">«%s»</div>' % e(quote) if quote else ''
    hl = ''
    if lines:
        hl = '<div class="hl"><div class="l1"><span>%s</span></div>' % e(lines[0])
        if len(lines) > 1:
            hl += '<div class="l2"><span>%s</span></div>' % e(lines[1])
        hl += '</div>'
    css = ('*{margin:0;padding:0;box-sizing:border-box}'
           'html,body{width:1280px;height:720px;overflow:hidden;background:#0d0d0d}'
           'body{font-family:FONT;-webkit-font-smoothing:antialiased;color:#fff}'
           '.ph{position:absolute;top:0;bottom:0;overflow:hidden}'
           '.ph img{width:100%;height:100%;object-fit:cover;object-position:50% 30%;filter:contrast(1.08) saturate(1.12)}'
           '.ph img.fix{position:absolute;max-width:none;object-fit:fill}'
           '.p1,.p0{left:0;right:0}.p0{background:radial-gradient(circle at 70% 30%,#3a3a3a,#0d0d0d 70%)}'
           '.pa{left:0;width:794px;clip-path:polygon(0 0,100% 0,83.9% 100%,0 100%)}'
           '.pb{left:666px;right:0;clip-path:polygon(20.8% 0,100% 0,100% 100%,0 100%)}'
           '.seam{position:absolute;inset:0;background:#fff;clip-path:polygon(789px 0,799px 0,671px 720px,661px 720px)}'
           '.shade{position:absolute;inset:0;background:linear-gradient(0deg,rgba(0,0,0,.9) 0%,rgba(0,0,0,.62) 24%,rgba(0,0,0,0) 56%),'
           'linear-gradient(180deg,rgba(0,0,0,.58) 0%,rgba(0,0,0,0) 30%)}'
           '.badge{position:absolute;top:24px;right:30px;display:flex;transform:skewX(-10deg);box-shadow:0 8px 22px rgba(0,0,0,.5)}'
           '.badge b,.badge i{display:block;font-style:normal;font-weight:900;font-size:38px;line-height:1;padding:9px 16px 11px;'
           'text-transform:uppercase;letter-spacing:.5px}'
           '.badge b{background:#0d0d0d;color:#fff}.badge i{background:BADGE;color:#fff}'
           '.badge span{display:block;transform:skewX(10deg)}'
           '.q{position:absolute;top:22px;left:32px;width:600px;font-weight:800;font-size:50px;line-height:1.02;'
           'text-transform:uppercase;text-shadow:OUT5,0 6px 18px rgba(0,0,0,.6)}'
           '.hl{position:absolute;left:34px;right:34px;bottom:30px;display:flex;flex-direction:column;align-items:flex-start;gap:12px}'
           '.l1{background:ACCENT;transform:skewX(-10deg);padding:2px 26px 8px;box-shadow:0 12px 30px rgba(0,0,0,.55)}'
           '.l1 span{display:inline-block;transform:skewX(10deg);font-weight:900;font-size:120px;line-height:1;white-space:nowrap;'
           'text-transform:uppercase;letter-spacing:.5px;text-shadow:0 3px 0 rgba(0,0,0,.25);color:INK1}'
           '.l2{padding-left:8px}'
           '.l2 span{display:inline-block;font-weight:900;font-size:112px;line-height:1;white-space:nowrap;text-transform:uppercase;'
           'letter-spacing:.5px;text-shadow:OUT7,0 8px 24px rgba(0,0,0,.7)}'
           ).replace('FONT', COVER_FONT).replace('ACCENT', ac).replace('BADGE', bc).replace('INK1', cover_ink(ac) if d.get('color') else '#fff') \
        .replace('OUT5', _outline(5)).replace('OUT7', _outline(7))
    fit = _COVER_FIT % {'m1': 126, 'n1': 58, 'w1': 1140, 'm2': 118, 'n2': 54, 'w2': 1190, 'qh': 160}
    if d.get('v2'):
        # 18.12 «Обложка v2»: строки выше и уже — правый нижний угол (x > 1000, y > 590) пустой, там YouTube ставит длительность ролика
        # (раньше «ПЯТЬ ПОГИБШИХ В САРОВЕ» читалось как «ПЯТЬ ПОГИБШИХ В»); буквы не мельче 72–76 px — читается с телефона
        css += '.hl{bottom:78px}.shade{background:linear-gradient(0deg,rgba(0,0,0,.92) 0%,rgba(0,0,0,.66) 30%,rgba(0,0,0,0) 62%),' \
               'linear-gradient(180deg,rgba(0,0,0,.5) 0%,rgba(0,0,0,0) 26%)}'
        # нижняя граница кегля низкая нарочно: строка до 20 знаков встаёт крупно (90–118 px), а слишком длинная — уменьшается,
        # но не уезжает вправо под длительность ролика
        fit = _COVER_FIT % {'m1': 128, 'n1': 44, 'w1': 1100, 'm2': 118, 'n2': 40, 'w2': 930, 'qh': 160}
    return ('<!doctype html><html lang="ru"><head><meta charset="utf-8"><style>%s</style></head><body>%s<div class="shade"></div>%s%s%s%s</body></html>'
            % (css, bg, q, badge, hl, fit))


# ---------- 08.12, этап 2 плана: 8 шаблонов обложки (PDF «план улучшений», блок 3) ----------
# Узнаваемость остаётся: шрифт Fira Sans Extra Condensed, плашка «канал | дата» цвета канала, не больше 4 слов крупно.
# Меняются композиция и акцентный цвет. two_photos — прежняя обложка (cover_html); остальные семь — ниже.
# Шаблон и цвет выбирает Студия (ротация «не как вчера», studio/app/cover.py); сервер только рисует.
COVER_TEMPLATES = ('two_photos', 'main', 'three', 'number', 'quote', 'post', 'map', 'face', 'wide', 'circle', 'half')      # три последних — 29.12, «Обложки по очереди»

# размер текста подбирает сама страница: у элемента data-max/data-min (кегль), data-w (ширина в одну строку) или data-h
# (высота блока, перенос слов разрешён); data-group — один кегль на группу (три слова «Трёх сюжетов»). Готово — data-ready=1
_FIT_ALL = """<script>(function(){
  function fit(el){
    var mx=+el.dataset.max||100, mn=+el.dataset.min||28, w=+el.dataset.w||0, h=+el.dataset.h||0, s=mx;
    function over(){ if(h){ return el.scrollHeight>h+1 || el.scrollWidth>el.clientWidth+1; } return w && el.scrollWidth>w+1; }
    el.style.fontSize=s+'px';
    while(over() && s>mn){ s-=2; el.style.fontSize=s+'px'; }
    return s;
  }
  function go(){
    var els=[].slice.call(document.querySelectorAll('[data-max]')), g={};
    els.forEach(function(el){ var s=fit(el), k=el.dataset.group; if(k){ g[k]=Math.min(g[k]||1e9, s); } });
    els.forEach(function(el){ var k=el.dataset.group; if(k && g[k]){ el.style.fontSize=g[k]+'px'; } });
    document.body.setAttribute('data-ready','1');
  }
  (document.fonts&&document.fonts.ready?document.fonts.ready:Promise.resolve()).then(go,go);
})();</script>"""


def cover_ink(h):
    """Текст на цветной ленте: на светлом цвете (жёлтый, оранжевый, бирюзовый, белый) — почти чёрный, на тёмном — белый."""
    return '#141414' if lum(h) > .3 else '#ffffff'


def _cover_base(bc):
    return ('*{margin:0;padding:0;box-sizing:border-box}'
            'html,body{width:1280px;height:720px;overflow:hidden;background:#0b0b0b}'
            'body{font-family:FONT;-webkit-font-smoothing:antialiased;color:#fff}'
            '.ph{position:absolute;top:0;bottom:0;overflow:hidden}'
            '.ph img{width:100%;height:100%;object-fit:cover;object-position:50% 30%;filter:contrast(1.08) saturate(1.12)}'
            '.ph img.fix{position:absolute;max-width:none;object-fit:fill}'
            '.badge{position:absolute;top:24px;right:30px;display:flex;transform:skewX(-10deg);box-shadow:0 8px 22px rgba(0,0,0,.5);z-index:5}'
            '.badge b,.badge i{display:block;font-style:normal;font-weight:900;font-size:38px;line-height:1;padding:9px 16px 11px;'
            'text-transform:uppercase;letter-spacing:.5px}'
            '.badge b{background:#0d0d0d;color:#fff}.badge i{background:BADGE;color:#fff}'
            '.badge span{display:block;transform:skewX(10deg)}'
            '.up{font-weight:900;text-transform:uppercase;letter-spacing:.5px;line-height:.96}'
            '.one{display:inline-block;white-space:nowrap}'
            ).replace('FONT', COVER_FONT).replace('BADGE', bc)


def _cover_badge(d):
    label, date = str(d.get('label') or '').strip(), str(d.get('date') or '').strip()
    if not (label or date):
        return ''
    return ('<div class="badge">' + ('<b><span>%s</span></b>' % e(label) if label else '')
            + ('<i><span>%s</span></i>' % e(date) if date else '') + '</div>')


def _cover_doc(css, body):
    return ('<!doctype html><html lang="ru"><head><meta charset="utf-8"><style>%s</style></head><body>%s%s</body></html>'
            % (css, body, _FIT_ALL))


def _cv_lines(d, n=3):
    return [str(x).strip() for x in (d.get('lines') or []) if str(x or '').strip()][:n]


def _glow(ac):
    """Нет фото — тёмный фон со свечением акцентного цвета (чтобы панель не была пустой)."""
    return 'background:radial-gradient(circle at 62%% 42%%,%s 0%%,%s 38%%,#0b0b0b 74%%)' % (rgba(ac, .55), rgba(ac, .12))


def _cv_face(d, ac, base, badge):
    """«Лицо ведущего»: кадр из записи слева (сервер выбрал: лицо крупно, резко, глаза открыты, между словами), справа чёрная
    панель — крупная строка акцентным цветом (по умолчанию жёлтым) и строка помельче белым."""
    ph = (d.get('photos') or [None])[0]
    ln = _cv_lines(d, 2)
    img = _cover_img('pf', ph, 720, .5, .4) if ph else '<div class="ph pf" style="%s"></div>' % _glow(ac)
    css = base + ('.pf{left:0;width:720px}'
                  '.fade{position:absolute;top:0;bottom:0;left:500px;width:230px;background:linear-gradient(90deg,rgba(11,11,11,0),#0b0b0b 90%)}'
                  '.panel{position:absolute;top:0;bottom:0;left:720px;right:0;background:#0b0b0b}'
                  '.vig{position:absolute;top:0;bottom:0;left:0;width:730px;background:radial-gradient(ellipse at 45% 40%,rgba(0,0,0,0) 50%,rgba(0,0,0,.5) 100%)}'
                  '.tx{position:absolute;left:650px;right:40px;top:96px;bottom:40px;display:flex;flex-direction:column;justify-content:center;gap:20px}'
                  '.a{color:AC;width:590px;text-shadow:0 6px 24px rgba(0,0,0,.6)}.b{color:#fff;width:590px}').replace('AC', ac)
    body = (img + '<div class="vig"></div><div class="fade"></div><div class="panel"></div><div class="tx">'
            + ('<div class="up a" data-max="156" data-min="56" data-h="340">%s</div>' % e(ln[0]) if ln else '')
            + ('<div class="up b" data-max="88" data-min="40" data-h="200">%s</div>' % e(ln[1]) if len(ln) > 1 else '')
            + '</div>' + badge)
    return _cover_doc(css, body)


def _cv_number(d, ac, base, badge):
    """«Крупная цифра»: цифра на всю высоту акцентным цветом (по умолчанию оранжевым), под ней — откуда цифра,
    снизу — что это; справа фото к теме с затемнением к цифре. Цифру Студия берёт только из сценария (вставка «цифра»)."""
    ph = (d.get('photos') or [None])[0]
    ln = _cv_lines(d, 1)
    num = re.sub(r'\s+', ' ', str(d.get('number') or '')).strip()
    if num[:1] in '-–':   # минус — настоящий знак минуса, а не дефис
        num = '−' + num[1:].lstrip()
    src = str(d.get('source') or '').strip()
    img = _cover_img('pr', ph, 700, .62, .42) if ph else '<div class="ph pr" style="%s"></div>' % _glow(ac)
    css = base + ('.pr{left:580px;right:0}'
                  '.shade{position:absolute;inset:0;background:linear-gradient(90deg,#0b0b0b 0%,#0b0b0b 44%,rgba(11,11,11,.62) 60%,rgba(11,11,11,0) 82%),'
                  'linear-gradient(0deg,rgba(0,0,0,.55) 0%,rgba(0,0,0,0) 35%)}'
                  '.col{position:absolute;left:54px;top:84px;bottom:50px;width:680px;display:flex;flex-direction:column;justify-content:space-between}'
                  '.n{color:AC;font-weight:900;line-height:.84;letter-spacing:-2px;white-space:nowrap;display:inline-block;'
                  'text-shadow:0 10px 40px rgba(0,0,0,.5)}'
                  '.src{font-weight:700;font-size:30px;color:rgba(255,255,255,.66);text-transform:uppercase;letter-spacing:1px;margin-top:14px}'
                  '.lab{color:#fff;width:680px}').replace('AC', ac)
    body = (img + '<div class="shade"></div><div class="col"><div><div class="n" data-max="330" data-min="110" data-w="680">%s</div>' % e(num)
            + ('<div class="src">%s</div>' % e(src) if src else '') + '</div>'
            + ('<div class="up lab" data-max="98" data-min="44" data-h="210">%s</div>' % e(ln[0]) if ln else '')
            + '</div>' + badge)
    return _cover_doc(css, body)


def _cv_quote(d, ac, base, badge):
    """«Цитата»: огромные кавычки, 2–4 слова цитаты крупно (последняя фраза или слово — акцентным цветом), снизу подпись
    «кто, о чём · где»; справа фото того, кто сказал (только если Студия уверена, что на снимке он), иначе свечение."""
    ph = (d.get('photos') or [None])[0]
    q = re.sub(r'\s+', ' ', str(d.get('quote') or '')).strip().strip('«»"„“” ')
    who = str(d.get('who') or '').strip()
    parts = re.split(r'(?<=[.!?…])\s+', q)
    if len(parts) > 1:
        qh = e(' '.join(parts[:-1])) + ' <em>%s</em>' % e(parts[-1])
    else:
        w = q.split(' ')
        qh = (e(' '.join(w[:-1])) + ' <em>%s</em>' % e(w[-1])) if len(w) > 1 else '<em>%s</em>' % e(q)
    img = _cover_img('pr', ph, 640, .6, .4) if ph else '<div class="ph pr" style="%s"></div>' % _glow(ac)
    css = base + ('.pr{left:640px;right:0}'
                  '.shade{position:absolute;inset:0;background:linear-gradient(90deg,#0b0b0b 0%,#0b0b0b 48%,rgba(11,11,11,.6) 62%,rgba(11,11,11,0) 84%)}'
                  '.qm{position:absolute;left:40px;top:-6px;font-weight:900;font-size:260px;line-height:1;color:AC}'
                  '.qt{position:absolute;left:54px;top:222px;width:700px;color:#fff}.qt em{font-style:normal;color:AC}'
                  '.who{position:absolute;left:58px;bottom:42px;width:640px;font-weight:700;font-size:29px;line-height:1.15;'
                  'color:rgba(255,255,255,.78)}').replace('AC', ac)
    body = (img + '<div class="shade"></div><div class="qm">«</div>'
            '<div class="up qt" data-max="156" data-min="54" data-h="350">%s</div>' % qh
            + ('<div class="who">%s</div>' % e(who) if who else '') + badge)
    return _cover_doc(css, body)


def _post_excerpt(text, hl, n=230):
    """Кусок поста вокруг подсвеченной фразы (до n знаков) → HTML с <u>фразой</u>."""
    t = re.sub(r'\s+', ' ', str(text or '')).strip()
    h = re.sub(r'\s+', ' ', str(hl or '')).strip().strip('«»"„“”.… ')
    i = t.lower().find(h.lower()) if h else -1
    if i < 0:
        s = t[:n].rsplit(' ', 1)[0] + ('…' if len(t) > n else '')
        return e(s)
    a = max(0, i - max(0, (n - len(h)) // 2))
    if a:
        a = t.find(' ', a) + 1 or a
    b = min(len(t), max(i + len(h), a + n))
    if b < len(t):
        b = t.rfind(' ', i + len(h), b) if t.rfind(' ', i + len(h), b) > 0 else b
    return (('…' if a else '') + e(t[a:i]) + '<u>%s</u>' % e(t[i:i + len(h)]) + e(t[i + len(h):b]) + ('…' if b < len(t) else ''))


def _cv_post(d, ac, base, badge):
    """«Скрин поста»: тёмно-красный фон, сверху лента-заголовок, по центру белая карточка поста Telegram (канал, текст)
    с подчёркнутой фразой. Для дней с рубрикой «Что несут Z-каналы» и громких заявлений в Telegram."""
    ln = _cv_lines(d, 1)
    p = d.get('post') if isinstance(d.get('post'), dict) else {}
    ch = str(p.get('channel') or 'Telegram').strip()
    css = base + ('body{background:radial-gradient(circle at 28% 18%,#5a1010 0%,#1c0707 52%,#0b0b0b 100%)}'
                  '.rib{position:absolute;left:44px;top:34px;background:AC;transform:skewX(-10deg);padding:4px 28px 12px;'
                  'box-shadow:0 12px 30px rgba(0,0,0,.55)}'
                  '.rib span{transform:skewX(10deg);color:INK}'
                  '.card{position:absolute;left:92px;top:206px;width:960px;background:#fff;color:#161616;border-radius:22px;'
                  'padding:30px 42px 38px;transform:rotate(-1.6deg);box-shadow:0 36px 80px rgba(0,0,0,.62)}'
                  ".hd{display:flex;align-items:center;gap:16px;font-family:'Montserrat',sans-serif;font-size:30px;line-height:1.1}"
                  '.av{flex:none;width:64px;height:64px;border-radius:50%;background:#2f80ed;color:#fff;font-weight:800;font-size:27px;'
                  'display:flex;align-items:center;justify-content:center}'
                  '.hd b{font-weight:800}.hd s{text-decoration:none;color:#8a8a8a;font-weight:600}'
                  ".tx{margin-top:20px;font-family:'Montserrat',sans-serif;font-weight:600;line-height:1.34;width:876px;color:#262626}"
                  '.tx u{text-decoration:underline;text-decoration-color:AC;text-decoration-thickness:6px;text-underline-offset:8px;'
                  'font-weight:800;color:#000;background:linear-gradient(transparent 60%,ACL 60%)}'
                  ).replace('ACL', rgba(ac, .18)).replace('AC', ac).replace('INK', cover_ink(ac))
    body = (('<div class="rib"><span class="up one" data-max="98" data-min="48" data-w="820">%s</span></div>' % e(ln[0]) if ln else '')
            + '<div class="card"><div class="hd"><div class="av">%s</div><b>%s</b><s>· пост в Telegram</s></div>' % (e(initials(ch)), e(ch))
            + '<div class="tx" data-max="44" data-min="24" data-h="300">%s</div></div>' % _post_excerpt(p.get('text'), p.get('highlight'))
            + badge)
    return _cover_doc(css, body)


def _cv_three(d, ac, base, badge):
    """«Три сюжета»: три вертикальные полосы с фото, внизу каждой — одно слово (один кегль на все три). Для дней без одной
    главной темы. Нейтральный тёмно-серый; слова — акцентным цветом (по умолчанию белым)."""
    ph = (list(d.get('photos') or []) + [None, None, None])[:3]
    ws = (_cv_lines(d, 3) + ['', '', ''])[:3]
    box = ((0, 427), (427, 426), (853, 427))
    imgs = ''.join((_cover_img('s%d' % i, p, w, .5, .36) if p else '<div class="ph s%d" style="%s"></div>' % (i, _glow(ac)))
                   for i, (p, (_, w)) in enumerate(zip(ph, box)))
    css = base + ''.join('.s%d{left:%dpx;width:%dpx}' % (i, x, w) for i, (x, w) in enumerate(box)) + (
        '.tint{position:absolute;inset:0;background:linear-gradient(0deg,rgba(0,0,0,.9) 0%,rgba(0,0,0,.5) 28%,rgba(0,0,0,0) 56%),'
        'rgba(28,28,30,.22)}'
        '.sep{position:absolute;top:0;bottom:0;width:7px;background:#0b0b0b}'
        '.w{position:absolute;bottom:40px;text-align:center}.w span{color:AC;text-shadow:0 6px 22px rgba(0,0,0,.7)}').replace('AC', ac)
    body = (imgs + '<div class="tint"></div><div class="sep" style="left:424px"></div><div class="sep" style="left:850px"></div>'
            + ''.join('<div class="w" style="left:%dpx;width:%dpx"><span class="up one" data-max="124" data-min="46" data-w="%d" '
                      'data-group="w">%s</span></div>' % (x, w, w - 40, e(t)) for (x, w), t in zip(box, ws) if t)
            + badge)
    return _cover_doc(css, body)


def _cv_main(d, ac, base, badge):
    """«Главное»: тёмный фон слева, справа фото героя дня с косым краем, по диагонали лента «Главное за 8.12» (по умолчанию
    жёлтая), снизу крупная белая строка с обводкой. Только для действительно резкой новости."""
    ph = (d.get('photos') or [None])[0]
    ln = _cv_lines(d, 2)
    tag = str(d.get('kicker') or '').strip() or ('Главное за ' + str(d.get('date_short') or '').strip()).strip()
    img = _cover_img('pm', ph, 820, .55, .38) if ph else '<div class="ph pm" style="%s"></div>' % _glow(ac)
    css = base + ('.pm{left:460px;right:0;clip-path:polygon(22% 0,100% 0,100% 100%,0 100%)}'
                  '.edge{position:absolute;inset:0;background:AC;clip-path:polygon(640px 0,650px 0,470px 720px,460px 720px);opacity:.95}'
                  '.shade{position:absolute;inset:0;background:linear-gradient(0deg,rgba(0,0,0,.92) 0%,rgba(0,0,0,.6) 26%,rgba(0,0,0,0) 54%)}'
                  '.rib{position:absolute;left:-60px;top:176px;background:AC;transform:rotate(-8deg);padding:8px 60px 14px 104px;'
                  'box-shadow:0 18px 44px rgba(0,0,0,.6)}'
                  '.rib span{color:INK}'
                  '.hl{position:absolute;left:46px;right:46px;bottom:34px;display:flex;flex-direction:column;align-items:flex-start;gap:10px}'
                  '.h1{color:#fff;width:1188px;text-shadow:OUT7,0 8px 26px rgba(0,0,0,.7)}'
                  '.h2{color:AC;width:1188px;text-shadow:OUT5,0 6px 20px rgba(0,0,0,.7)}'
                  ).replace('AC', ac).replace('INK', cover_ink(ac)).replace('OUT7', _outline(7)).replace('OUT5', _outline(5))
    m1, m2 = (56, 36)
    if d.get('v2'):   # 18.12 «Обложка v2»: правый нижний угол пустой (длительность ролика), строки крупнее
        css += '.hl{bottom:78px}.h1{width:930px}.h2{width:930px}'
        m1, m2 = (44, 36)   # не мельче 44/36 только у слишком длинной строки; короткая встаёт крупно
    body = (img + '<div class="edge"></div><div class="shade"></div>'
            + ('<div class="rib"><span class="up one" data-max="74" data-min="40" data-w="560">%s</span></div>' % e(tag) if tag else '')
            + '<div class="hl">'
            + ('<div class="up h1" data-max="132" data-min="%d" data-h="262">%s</div>' % (m1, e(ln[0])) if ln else '')
            + ('<div class="up h2" data-max="%d" data-min="%d" data-h="%d">%s</div>' % (84 if d.get('v2') else 70, m2, 96 if d.get('v2') else 80, e(ln[1]))
               if len(ln) > 1 else '')
            + '</div>' + badge)
    return _cover_doc(css, body)


def _cv_map(d, ac, base, badge):
    """«Карта»: последний кадр карты-вставки этого выпуска (наша светлая «газетная» карта: место, расстояние) во весь кадр,
    снизу лента акцентным цветом (по умолчанию синим): что и где. Для историй «где и откуда»."""
    ph = (d.get('photos') or [None])[0]
    ln = _cv_lines(d, 2)
    img = _cover_img('mp', ph, CW, .5, .45) if ph else '<div class="ph mp" style="background:#e9e2d2"></div>'
    css = base + ('.mp{left:0;right:0}.mp img{filter:none}'
                  '.sh{position:absolute;left:0;right:0;bottom:0;height:320px;background:linear-gradient(0deg,rgba(0,0,0,.42),rgba(0,0,0,0))}'
                  '.bl{position:absolute;left:40px;right:40px;bottom:40px;display:flex;flex-direction:column;align-items:flex-start;gap:12px}'
                  '.sub{background:#0d0d0d;transform:skewX(-10deg);padding:4px 20px 8px;box-shadow:0 10px 26px rgba(0,0,0,.4)}'
                  '.sub span{transform:skewX(10deg);color:#fff}'
                  '.rib{background:AC;transform:skewX(-10deg);padding:4px 28px 12px;box-shadow:0 14px 34px rgba(0,0,0,.45)}'
                  '.rib span{transform:skewX(10deg);color:INK}').replace('AC', ac).replace('INK', cover_ink(ac))
    body = (img + '<div class="sh"></div><div class="bl">'
            + ('<div class="sub"><span class="up one" data-max="58" data-min="30" data-w="900">%s</span></div>' % e(ln[1]) if len(ln) > 1 else '')
            + ('<div class="rib"><span class="up one" data-max="112" data-min="48" data-w="1100">%s</span></div>' % e(ln[0]) if ln else '')
            + '</div>' + badge)
    return _cover_doc(css, body)


# ---------- 29.12 (задача 97): ещё три вида с фото — чтобы обложки не были на одно лицо ----------
# Правила те же, что у «Обложки v2»: живое фото, две строки крупно, правый нижний угол (x > 1000, y > 590) пустой — там длительность ролика.
def _cv_wide(d, ac, base, badge):
    """«Кадр на весь экран»: одно фото во всю обложку, слева цветная черта, две строки одна под другой — без лент и плашек; вторая — цветом."""
    ph = (d.get('photos') or [None])[0]
    ln = _cv_lines(d, 2)
    img = _cover_img('fw', ph, CW, .74, .4, 1.7) if ph else '<div class="ph fw" style="%s"></div>' % _glow(ac)
    css = base + ('.fw{left:0;right:0}'
                  '.shade{position:absolute;inset:0;background:linear-gradient(90deg,rgba(0,0,0,.9) 0%,rgba(0,0,0,.66) 34%,rgba(0,0,0,.12) 66%,rgba(0,0,0,0) 100%),'
                  'linear-gradient(0deg,rgba(0,0,0,.55) 0%,rgba(0,0,0,0) 40%)}'
                  '.col{position:absolute;left:48px;top:112px;bottom:84px;width:800px;display:flex;flex-direction:column;justify-content:center;gap:18px;padding-left:36px;border-left:16px solid AC}'
                  '.a{color:#fff;width:748px;text-shadow:OUT4,0 8px 26px rgba(0,0,0,.7)}.b{color:AC;width:748px;text-shadow:OUT4,0 6px 20px rgba(0,0,0,.7)}'
                  ).replace('AC', ac).replace('OUT4', _outline(4))
    body = (img + '<div class="shade"></div><div class="col">'
            + ('<div class="up a" data-max="158" data-min="60" data-h="310">%s</div>' % e(ln[0]) if ln else '')
            + ('<div class="up b" data-max="104" data-min="46" data-h="200">%s</div>' % e(ln[1]) if len(ln) > 1 else '') + '</div>' + badge)
    return _cover_doc(css, body)


def _cv_circle(d, ac, base, badge):
    """«Событие и лицо в круге»: место события на весь экран, справа в круге — человек из второй темы; строки — на чёрных полосах, без наклона."""
    ph = [p for p in (d.get('photos') or []) if p]
    ln = _cv_lines(d, 2)
    img = _cover_img('fw', ph[0], CW, .36, .34) if ph else '<div class="ph fw" style="%s"></div>' % _glow(ac)
    R = 400
    ring = ''
    if len(ph) > 1:
        f = ph[1]
        if isinstance(f, str):
            pic = '<img src="%s" style="width:100%%;height:100%%;object-fit:cover">' % e(f)
        else:
            iw, ih = max(1, int(f.get('w') or 1)), max(1, int(f.get('h') or 1))
            fit, fh = max(R / iw, R / ih), (float(f.get('face') or 0) * iw * ih * 1.35) ** .5      # лицо — около половины круга: на телефоне должно узнаваться
            k = max(fit, min(fit * 3.2, .54 * R / fh)) if fh > 1 else fit * 1.12
            w, h = iw * k, ih * k
            ox = min(0.0, max(R - w, .5 * R - float(f.get('x', .5)) * w))
            oy = min(0.0, max(R - h, .44 * R - float(f.get('y', .4)) * h))
            pic = '<img src="%s" style="position:absolute;max-width:none;width:%.0fpx;height:%.0fpx;left:%.0fpx;top:%.0fpx">' % (e(f.get('src') or ''), w + 1, h + 1, ox, oy)
        ring = '<div class="ring">%s</div>' % pic
    css = base + ('.fw{left:0;right:0}'
                  '.shade{position:absolute;inset:0;background:linear-gradient(0deg,rgba(0,0,0,.72) 0%,rgba(0,0,0,.2) 52%,rgba(0,0,0,.28) 100%)}'
                  '.ring{position:absolute;right:58px;top:118px;width:RRpx;height:RRpx;border-radius:50%;overflow:hidden;box-shadow:0 0 0 14px AC,0 0 0 20px #0b0b0b,0 26px 60px rgba(0,0,0,.6)}'
                  '.ring img{filter:contrast(1.08) saturate(1.1)}'
                  '.bl{position:absolute;left:0;bottom:78px;display:flex;flex-direction:column;align-items:flex-start;gap:12px}'
                  '.bl div{padding:4px 30px 14px 44px;box-shadow:0 14px 36px rgba(0,0,0,.5)}'
                  '.r1{background:#0b0b0b;border-left:18px solid AC}.r1 span{color:#fff}.r2{background:AC;border-left:18px solid #0b0b0b}.r2 span{color:INK}'
                  ).replace('RR', str(R)).replace('AC', ac).replace('INK', cover_ink(ac))
    body = (img + '<div class="shade"></div>' + ring + '<div class="bl">'
            + ('<div class="r1"><span class="up one" data-max="126" data-min="52" data-w="900">%s</span></div>' % e(ln[0]) if ln else '')
            + ('<div class="r2"><span class="up one" data-max="92" data-min="42" data-w="850">%s</span></div>' % e(ln[1]) if len(ln) > 1 else '') + '</div>' + badge)
    return _cover_doc(css, body)


def _cv_half(d, ac, base, badge):
    """«Цветная половина»: справа фото, слева сплошной цвет с косым краем и строками в столбик — издалека видно, что это другой выпуск."""
    ph = (d.get('photos') or [None])[0]
    ln = _cv_lines(d, 2)
    ink = cover_ink(ac)
    img = _cover_img('ph2', ph, 760, .56, .4) if ph else '<div class="ph ph2" style="%s"></div>' % _glow(ac)
    css = base + ('.ph2{left:520px;right:0}'
                  '.pan{position:absolute;inset:0;background:AC;clip-path:polygon(0 0,690px 0,556px 720px,0 720px);box-shadow:inset 0 0 0 1px rgba(0,0,0,.1)}'
                  '.pan2{position:absolute;inset:0;background:#0b0b0b;clip-path:polygon(690px 0,712px 0,578px 720px,556px 720px)}'
                  '.col{position:absolute;left:44px;top:56px;bottom:56px;width:520px;display:flex;flex-direction:column;justify-content:center;gap:26px}'
                  '.a{color:INK;width:540px}.b{align-self:flex-start;color:#fff;background:#0b0b0b;padding:8px 20px 14px;width:490px}'
                  ).replace('AC', ac).replace('INK', ink)
    body = (img + '<div class="pan"></div><div class="pan2"></div><div class="col">'
            + ('<div class="up a" data-max="150" data-min="58" data-h="400">%s</div>' % e(ln[0]) if ln else '')
            + ('<div class="up b" data-max="76" data-min="38" data-h="190">%s</div>' % e(ln[1]) if len(ln) > 1 else '') + '</div>' + badge)
    return _cover_doc(css, body)


def cover_page(d, brand):
    """Обложка нужного шаблона (d.template). Нет шаблона или он неизвестен — прежняя обложка «два фото со швом»."""
    tpl = str(d.get('template') or 'two_photos')
    if tpl not in COVER_TEMPLATES or tpl == 'two_photos':
        return cover_html(d, brand)
    bc = hexc((brand or {}).get('accent_color'), '#E53935')
    ac = hexc(d.get('color'), bc)
    base, badge = _cover_base(bc), _cover_badge(d)
    return {'face': _cv_face, 'number': _cv_number, 'quote': _cv_quote, 'post': _cv_post, 'three': _cv_three,
            'main': _cv_main, 'map': _cv_map, 'wide': _cv_wide, 'circle': _cv_circle, 'half': _cv_half}[tpl](d, ac, base, badge)


# ---------- карта-локатор (03.12): страна, точка города, название по-русски, наезд от страны к городу ----------
# Контуры стран — Natural Earth 1:10m в варианте «с точки зрения Украины» (Крым — Украина), упрощённые до ~2 км
# (worker/data/countries.json: n — название по-русски, a2 — код страны, lx/ly — точка подписи, p — кольца [lon, lat]).
_COUNTRIES = []
_CITIES = []   # крупные города и столицы (Natural Earth): [название по-русски, lon, lat, население, столица] — ориентиры на карте


def cities():
    if not _CITIES:
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'cities.json'), encoding='utf-8') as f:
                _CITIES.extend(json.load(f))
        except (OSError, ValueError):
            pass
    return _CITIES


def countries():
    if not _COUNTRIES:
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'countries.json'), encoding='utf-8') as f:
                _COUNTRIES.extend(json.load(f))
        except (OSError, ValueError):
            pass
    return _COUNTRIES


def _my(lat):  # Меркатор: широта → «градусы» по вертикали
    import math
    lat = max(-84.0, min(84.0, float(lat)))
    return math.degrees(math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)))


def _bbox(c):
    xs = [p[0] for r in c['p'] for p in r]
    ys = [p[1] for r in c['p'] for p in r]
    return min(xs), min(ys), max(xs), max(ys)


def locator(d, geo, brand, seconds=8.0):
    """Карта-локатор на весь кадр. geo — итог геокодера: lat, lon, name (по-русски), country, cc (код страны), type.
    Сначала видна страна с соседями, затем плавный наезд к точке; точка «пульсирует», справа — название и страна."""
    ac = hexc(brand.get('accent_color'), '#E53935')
    lat, lon = float(geo['lat']), float(geo['lon'])
    cc = str(geo.get('cc') or '').upper()
    is_country = str(geo.get('type') or '') == 'country'
    cs = countries()
    home = next((c for c in cs if str(c.get('a2') or '').upper() == cc), None) if cc else None
    if home:
        x0, y0, x1, y1 = _bbox(home)
        cw = max(2.0, min(x1 - x0, 60.0))
    else:
        cw = 12.0
    if is_country:  # страна целиком: наезд от континента к стране
        lon = (x0 + x1) / 2 if home and (x1 - x0) < 60 else lon
        end_span = max(6.0, min(cw * 1.35, 40.0))
        start_span = min(end_span * 2.4, 90.0)
        fx = 0.5
    else:
        end_span = max(4.5, min(cw * 0.45, 10.0)) if cw < 40 else 17.0   # 04.12: в большой стране (Россия) при 10° кадр пустой — шире, видны Москва и границы
        start_span = max(end_span * 3.2, min(cw * 1.6, 60.0))
        fx = 0.42
    cy = _my(lat)

    def mat(span):
        k = W / span
        return 'matrix(%.5f,0,0,%.5f,%.3f,%.3f)' % (k, k, W * fx - lon * k, H * 0.5 + cy * k)

    # только страны, попадающие в начальный кадр (с запасом) — страница лёгкая
    hw = start_span * 0.8
    vx0, vx1 = lon - hw, lon + hw
    vy0, vy1 = lat - hw * 0.75, lat + hw * 0.75
    paths, labels = [], []
    for c in cs:
        bx0, by0, bx1, by1 = _bbox(c)
        if bx1 < vx0 or bx0 > vx1 or by1 < vy0 or by0 > vy1:
            continue
        dd = ' '.join('M' + ' L'.join('%.3f,%.3f' % (x, -_my(y)) for x, y in r) + 'Z' for r in c['p'])
        tgt = home is c
        paths.append(f"<path class='{'t' if tgt else 'l'}' d='{dd}'/>")
        # подписи соседних стран — в конечном кадре
        kk = W / end_span
        sx, sy = W * fx + (c['lx'] - lon) * kk, H * 0.5 - (_my(c['ly']) - cy) * kk
        if not tgt and 80 < sx < W - 80 and 60 < sy < H - 60 and abs(sx - W * fx) + abs(sy - H * 0.5) > 260:
            labels.append(f"<div class=cl style='left:{sx:.0f}px;top:{sy:.0f}px'>{e(c['n'])}</div>")
    # ориентиры: до 5 крупных городов рядом (Москва возле Твери), не поверх точки и подписи, не теснее 170 px друг к другу
    kk = W / end_span
    px0, py0 = W * fx, H * 0.5
    taken = []
    refs = []
    for nm_, cx_, cy_, pop_, cap_ in sorted(cities(), key=lambda c: -c[3]):
        if len(refs) >= 5:
            break
        sx, sy = px0 + (cx_ - lon) * kk, py0 - (_my(cy_) - cy) * kk
        if not (70 < sx < W - 50 - 17 * len(str(nm_)) - 30 and 60 < sy < H - 60) or (abs(cx_ - lon) < .25 and abs(cy_ - lat) < .25):
            continue
        if (px0 - 90 < sx < px0 + 760 and py0 - 150 < sy < py0 + 130) or any((sx - a) ** 2 + (sy - b) ** 2 < 170 ** 2 for a, b in taken):
            continue
        taken.append((sx, sy))
        refs.append(f"<div class='rc{' cap' if cap_ else ''}' style='left:{sx:.0f}px;top:{sy:.0f}px'><i></i>{e(nm_)}</div>")
    if is_country:
        refs = []
    name = str(geo.get('name') or d.get('place') or '').strip()
    country = str(geo.get('country') or (home or {}).get('n') or '').strip()
    sub = '' if is_country or not country or country == name else country
    S = float(seconds)
    zoom_end = min(2.6, S * .4)
    fs = size_for(name, [(9, 118), (14, 96), (22, 76), (999, 60)])
    css = (f"*{{box-sizing:border-box;margin:0;padding:0}}html,body{{width:{W}px;height:{H}px;overflow:hidden;background:#0c131d}}"
           f"body{{font-family:{FONT};-webkit-font-smoothing:antialiased}}"
           f"svg{{position:absolute;inset:0;opacity:0;animation:mapin .5s ease-out 0s both}}"
           f"#w{{transform:{mat(start_span)};transform-origin:0 0;animation:zoom {zoom_end - .3:.2f}s cubic-bezier(.55,0,.25,1) .3s both}}"
           f"path{{vector-effect:non-scaling-stroke;stroke-linejoin:round}}"
           f".l{{fill:#1d2733;stroke:#3a4757;stroke-width:1.4}}"
           f".t{{fill:{rgba(ac, .13)};stroke:{ac};stroke-width:2.6}}"
           f".vg{{position:absolute;inset:0;background:radial-gradient(ellipse at {fx * 100:.0f}% 50%,transparent 45%,rgba(5,9,14,.75) 100%)}}"
           f".cl{{position:absolute;transform:translate(-50%,-50%);font-size:30px;font-weight:700;color:#8b97a6;letter-spacing:.02em;"
           f"opacity:0;animation:fade .5s ease-out {zoom_end - .2:.2f}s both;white-space:nowrap}}"
           f".dot{{position:absolute;left:{W * fx - 17:.0f}px;top:{H * .5 - 17:.0f}px;width:34px;height:34px;border-radius:50%;"
           f"background:{ac};border:6px solid #fff;box-shadow:0 0 0 4px {rgba(ac, .5)};opacity:0;animation:pop .45s cubic-bezier(.3,1.6,.5,1) {zoom_end - .25:.2f}s both}}"
           f".ring{{position:absolute;left:{W * fx - 60:.0f}px;top:{H * .5 - 60:.0f}px;width:120px;height:120px;border-radius:50%;"
           f"border:5px solid {ac};opacity:0;animation:ring 1.3s ease-out {zoom_end:.2f}s 2 both}}"
           f".lab{{position:absolute;left:{W * fx + 58:.0f}px;top:{H * .5:.0f}px;transform:translateY(-50%);max-width:{W * (1 - fx) - 140:.0f}px;"
           f"opacity:0;animation:labin .6s cubic-bezier(.2,.8,.2,1) {zoom_end:.2f}s both}}"
           f".kick{{font-size:30px;font-weight:800;letter-spacing:.08em;text-transform:uppercase;color:{ac};margin-bottom:10px}}"
           f".nm{{font-size:{fs}px;font-weight:900;line-height:1.02;color:#fff;text-shadow:0 4px 24px rgba(0,0,0,.6)}}"
           f".sub{{font-size:40px;font-weight:700;color:#c9d2dd;margin-top:14px}}"
           f".rc{{position:absolute;transform:translate(-7px,-50%);font-size:28px;font-weight:700;color:#aeb8c5;white-space:nowrap;"
           f"display:flex;align-items:center;gap:12px;opacity:0;animation:fade .5s ease-out {zoom_end - .1:.2f}s both}}"
           f".rc i{{width:12px;height:12px;border-radius:50%;background:#aeb8c5;flex:none}}.rc.cap i{{background:transparent;border:3px solid #aeb8c5}}"
           f"@keyframes mapin{{from{{opacity:0}}to{{opacity:1}}}}"
           f"@keyframes zoom{{from{{transform:{mat(start_span)}}}to{{transform:{mat(end_span)}}}}}"
           f"@keyframes fade{{from{{opacity:0}}to{{opacity:1}}}}"
           f"@keyframes pop{{from{{opacity:0;transform:scale(.2)}}to{{opacity:1;transform:scale(1)}}}}"
           f"@keyframes ring{{0%{{opacity:.9;transform:scale(.3)}}100%{{opacity:0;transform:scale(1.6)}}}}"
           f"@keyframes labin{{from{{opacity:0;transform:translate(-30px,-50%)}}to{{opacity:1;transform:translate(0,-50%)}}}}")
    point = '' if is_country else "<div class=ring></div><div class=dot></div>"
    # 04.12: без надписи «Место события» (Алекс: «и так понятно») — сверху область/край, если известна, снизу страна
    region = str(geo.get('region') or d.get('region') or '').strip()
    kick = '' if is_country or not region or region == name else region
    lab = (f"<div class=lab>{f'<div class=kick>{e(kick)}</div>' if kick else ''}<div class=nm>{e(name)}</div>"
           + (f"<div class=sub>{e(sub)}</div>" if sub else '') + "</div>")
    grid = ''.join("<path class=gr d='M%d,%.3f L%d,%.3f'/>" % (int(lon) - 60, -_my(gy), int(lon) + 60, -_my(gy)) for gy in range(int(lat) - 30, int(lat) + 31, 5) if -80 < gy < 80) + \
        ''.join("<path class=gr d='M%d,%.3f L%d,%.3f'/>" % (gx, -_my(max(-80, lat - 30)), gx, -_my(min(80, lat + 30))) for gx in range(int(lon) // 5 * 5 - 60, int(lon) + 61, 5))
    css += '.gr{fill:none;stroke:rgba(255,255,255,.05);stroke-width:1}'
    return (f"<html><head><meta charset=utf-8><style>{css}</style></head><body>"
            f"<svg width={W} height={H} viewBox='0 0 {W} {H}'><g id=w>{grid}{''.join(paths)}</g></svg><div class=vg></div>"
            f"{''.join(labels)}{''.join(refs)}{point}{lab}</body></html>")


# ---------- карта-локатор 2 (05.12): области, реки и водохранилища, врезка страны ----------
# Было: точка внутри большой страны — в кадре одна заливка (кадр «Канев» 05.12: тёмный экран и три слова).
# Данные — Natural Earth (public domain), собраны worker/tools/build_geo.py: data/admin1.json (области/штаты, n — по-русски),
# data/hydro.json (реки и озёра/водохранилища). Нет данных или ошибка — старый locator().
_ADMIN1, _HYDRO = [], {}


def _load_geo():
    base = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data')
    if not _ADMIN1:
        try:
            with open(os.path.join(base, 'admin1.json'), encoding='utf-8') as f:
                _ADMIN1.extend(json.load(f))
        except (OSError, ValueError):
            pass
    if not _HYDRO:
        try:
            with open(os.path.join(base, 'hydro.json'), encoding='utf-8') as f:
                _HYDRO.update(json.load(f))
        except (OSError, ValueError):
            pass
    return _ADMIN1, _HYDRO


def _in_ring(x, y, r):
    ins = False
    j = len(r) - 1
    for i in range(len(r)):
        xi, yi = r[i]
        xj, yj = r[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi:
            ins = not ins
        j = i
    return ins


def _in_shape(x, y, c):
    return any(_in_ring(x, y, r) for r in c['p'])


_GEN = {'Киев': 'Киева', 'Москва': 'Москвы', 'Минск': 'Минска', 'Варшава': 'Варшавы', 'Вильнюс': 'Вильнюса', 'Рига': 'Риги',
        'Таллин': 'Таллина', 'Кишинёв': 'Кишинёва', 'Кишинев': 'Кишинёва', 'Бухарест': 'Бухареста', 'Тбилиси': 'Тбилиси',
        'Ереван': 'Еревана', 'Баку': 'Баку', 'Анкара': 'Анкары', 'Берлин': 'Берлина', 'Париж': 'Парижа', 'Лондон': 'Лондона',
        'Тегеран': 'Тегерана', 'Вашингтон': 'Вашингтона', 'Хельсинки': 'Хельсинки', 'Будапешт': 'Будапешта', 'Братислава': 'Братиславы'}


def _gen(name):
    """«от Киева», «от Москвы», «от Триполи»: родительный падеж названия столицы (словарь, иначе простое правило)."""
    n = str(name or '').strip()
    if n in _GEN:
        return _GEN[n]
    if ' ' in n or '-' in n or not n:
        return n
    if n[-1] in 'ийоуеюэы':
        return n
    if n[-1] == 'а':
        return n[:-1] + ('и' if n[-2:-1] in 'гкхжшчщ' else 'ы')
    if n[-1] == 'я':
        return n[:-1] + 'и'
    if n[-1] == 'ь':
        return n[:-1] + 'я'
    return n + 'а'


def _short_region(n):
    return re.sub(r'\s+область$', ' обл.', str(n or '').strip())


_TOWNS = []


def towns():
    if not _TOWNS:
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'towns.json'), encoding='utf-8') as f:
                _TOWNS.extend(json.load(f))
        except (OSError, ValueError):
            pass
    return _TOWNS


MAP_STYLES = {
    # тёмная подробная
    'dark': dict(bg='#0a111b', lo='#141d28', lh='#1c2836', bo='#34414f', bh='#8a9ab0', ah='#3b4a5c', ao='#26313e', rv='#2f6aa3',
                 lk='#1d3c5e', lks='#2e5b88', rd='#2a3442', gr='rgba(255,255,255,.035)', city='#d3dbe5', cdot='#d3dbe5',
                 reg='#66778b', ctry='#4f5e70', sea='#3e6d9b', card='rgba(7,11,17,.86)', ct='#fff', cs='#c9d2dd', vg='rgba(4,8,13,.72)',
                 ib='rgba(7,11,17,.88)', ibd='#2d3a49', ih='#2a3747', ihs='#8193a8', sh='0 2px 8px #000', scale='#c9d2dd', font=None),
    # светлая «газетная»
    'light': dict(bg='#b9d3e6', lo='#e7e2d6', lh='#fbf8f1', bo='#a49e91', bh='#4a4944', ah='#cbc3b2', ao='#d8d2c4', rv='#6fa6d6',
                  lk='#b9d3e6', lks='#86b2d9', rd='#e3c79c', gr='rgba(0,0,0,.035)', city='#1f1f1f', cdot='#1f1f1f',
                  reg='#8b8373', ctry='#968e7d', sea='#4b7aa3', card='#ffffff', ct='#141414', cs='#555', vg='rgba(255,255,255,0)',
                  ib='#ffffff', ibd='#cfc8ba', ih='#ece7dc', ihs='#8a8476', sh='0 1px 0 #fff,0 0 6px rgba(255,255,255,.9)', scale='#333', font=None),
    # «штабная» — в цветах «Радара»
    'tactical': dict(bg='#040c08', lo='#08150e', lh='#0c1f15', bo='#1b4a32', bh='#3ccf7e', ah='#1d5a3b', ao='#12321f', rv='#1f7c95',
                     lk='#0b2c31', lks='#1f7c95', rd='#143524', gr='rgba(60,255,140,.07)', city='#9ef5c4', cdot='#9ef5c4',
                     reg='#2f8f5c', ctry='#2a7550', sea='#2a8a8a', card='rgba(2,12,7,.88)', ct='#e2fff0', cs='#9ef5c4', vg='rgba(0,0,0,.6)',
                     ib='rgba(2,12,7,.9)', ibd='#3ccf7e', ih='#0f2a1b', ihs='#3ccf7e', sh='0 0 6px #000', scale='#9ef5c4',
                     font="'DejaVu Sans Mono','Noto Sans Mono',monospace"),
}


def _coords(lat, lon):
    return '%s° %s · %s° %s' % (('%.2f' % abs(lat)).replace('.', ','), 'с. ш.' if lat >= 0 else 'ю. ш.',
                                ('%.2f' % abs(lon)).replace('.', ','), 'в. д.' if lon >= 0 else 'з. д.')


def locator_map(d, geo, brand, seconds=8.0, style='dark', mode='region', dist=True, inset=True, canvas=None):
    """Карта-локатор (05.12, вместо пустой карты «Канев»): страна → наезд к области. Подсвечена область, видны все области,
    реки и водохранилища, крупные дороги, все заметные города (без наложений), соседние страны и моря, масштаб, координаты,
    «≈ N км от столицы» с пунктиром, врезка «где это в стране». style: dark / light / tactical. mode: region / country.
    canvas=(1080, 1920) — сразу 9:16 для коротких новостей (19.12): точка по центру выше середины, карточка под ней, врезка,
    масштаб и подписи — только в безопасной зоне площадок (y 300–1240). Без canvas — как было, 1920×1080."""
    W, H = canvas if canvas else (_GW, _GH)
    vert = H > W
    ylo, yhi = (300, 1240) if vert else (20, H - (190 if canvas is None else 20))   # 16:9: внизу субтитры — подписей городов под ними нет
    adm, hyd = _load_geo()
    if not adm:
        raise RuntimeError('нет data/admin1.json')
    P = MAP_STYLES.get(style) or MAP_STYLES['dark']
    ac = hexc(brand.get('accent_color'), '#E53935')
    FNT = P['font'] or FONT
    lat, lon = float(geo['lat']), float(geo['lon'])
    cc = str(geo.get('cc') or '').upper()
    cs = countries()
    home = next((c for c in cs if str(c.get('a2') or '').upper() == cc), None) if cc else None
    if home is None:
        home = next((c for c in cs if _in_shape(lon, lat, c)), None)
        cc = str((home or {}).get('a2') or '').upper()
    if home is None:
        raise RuntimeError('страна точки не найдена')
    reg = next((a for a in adm if a['a2'] == cc and _in_shape(lon, lat, a)), None)
    hx0, hy0, hx1, hy1 = _bbox(home)
    if hx1 - hx0 > 60:   # Россия, США: «страна целиком» слишком мелко — вокруг точки
        hx0, hx1, hy0, hy1 = lon - 25, lon + 25, lat - 12, lat + 12
    my = _my(lat)
    if mode == 'country':
        cxl, cyl = (hx0 + hx1) / 2, (_my(hy0) + _my(hy1)) / 2
        end_span = max(6.0, (hx1 - hx0) * 1.18, (_my(hy1) - _my(hy0)) * 1.18 * W / H)
    else:
        if reg is not None:
            rx0, ry0, rx1, ry1 = _bbox(reg)
            end_span = max(3.6, min(12.0, (rx1 - rx0) * 2.9, (_my(ry1) - _my(ry0)) * 2.9 * W / H))
        else:
            end_span = 6.0
        cxl, cyl = lon + end_span * (0.5 - 0.40), my
    if vert:   # 9:16: точка по центру по ширине и на 0,38 высоты — под ней карточка
        cxl, cyl = lon, my - 0.12 * H * end_span / W
    start_span = min(90.0, max(end_span * 2.4, (hx1 - hx0) * 1.35))
    scx, scy = (hx0 + hx1) / 2, (_my(hy0) + _my(hy1)) / 2

    def mat(span, cx, cy):
        k = W / span
        return 'matrix(%.5f,0,0,%.5f,%.3f,%.3f)' % (k, k, W / 2 - cx * k, H / 2 + cy * k)
    k_end = W / end_span

    def to_px(lo, la):
        return W / 2 + (lo - cxl) * k_end, H / 2 - (_my(la) - cyl) * k_end
    px, py = to_px(lon, lat)
    vx0, vx1 = min(scx, cxl) - start_span * .7, max(scx, cxl) + start_span * .7
    vy0, vy1 = min(hy0, lat) - start_span * .45, max(hy1, lat) + start_span * .45
    ex0, ex1 = cxl - end_span / 2 - .5, cxl + end_span / 2 + .5   # конечный кадр (для мелочей: дороги, подписи)

    def vis(c, x0=None, x1=None):
        bx0, by0, bx1, by1 = _bbox(c)
        return not (bx1 < (vx0 if x0 is None else x0) or bx0 > (vx1 if x1 is None else x1) or by1 < vy0 or by0 > vy1)

    def dpath(rs):
        return ' '.join('M' + ' L'.join('%.3f,%.3f' % (x, -_my(y)) for x, y in r) + 'Z' for r in rs)

    def lpath(ls):
        return ' '.join('M' + ' L'.join('%.3f,%.3f' % (x, -_my(y)) for x, y in l) for l in ls if len(l) > 1)

    def near(pts, x0, x1):
        return any(x0 < x < x1 and vy0 < y < vy1 for x, y in pts[::max(1, len(pts) // 6)])
    land, borders = [], []
    for c in cs:
        if not vis(c):
            continue
        dd = dpath(c['p'])
        land.append(f"<path class='{'h' if c is home else 'l'}' d='{dd}'/>")
        borders.append(f"<path class='{'hb' if c is home else 'b'}' d='{dd}'/>")
    adml = [f"<path class='{'ah' if a['a2'] == cc else 'ao'}' d='{dpath(a['p'])}'/>" for a in adm
            if (a['a2'] == cc and vis(a)) or (end_span < 14 and vis(a, ex0 - 3, ex1 + 3))]
    regp = f"<path class=rg d='{dpath(reg['p'])}'/>" if reg is not None else ''
    smax = 8 if end_span < 14 else 6
    water = [f"<path class=lk d='{dpath(lk['p'])}'/>" for lk in hyd.get('lakes', []) if any(near(r, vx0, vx1) for r in lk['p'])]
    for rv in hyd.get('rivers', []):
        if (rv.get('s') or 99) <= smax and any(near(l, vx0, vx1) for l in rv['l']):
            w_ = 3.4 if (rv.get('s') or 9) <= 4 else (2.4 if rv['s'] <= 6 else 1.6)
            water.append(f"<path class=rv style='stroke-width:{w_}' d='{lpath(rv['l'])}'/>")
    roads = [f"<path class=rd style='stroke-width:{1.8 if (r_.get('s') or 9) <= 4 else 1.2}' d='{lpath(r_['l'])}'/>"
             for r_ in hyd.get('roads', []) if end_span < 16 and any(near(l, ex0 - 2, ex1 + 2) for l in r_['l'])]
    # --- подписи без наложений: занятые прямоугольники ---
    boxes = []
    left_card = px > W * 0.58 and not vert
    cl = px + 70
    if reg is not None and not left_card:
        rr = to_px(_bbox(reg)[2], lat)[0] + 40
        if rr > cl and rr + 640 < W:
            cl = rr
    cardw = 720 if left_card else max(460, min(720, int(W - cl - 72)))   # табличка не уходит за край кадра (Кременчуг, 22.12)
    # 28.12 (задача 93, репетиция): справа сверху — значок «БЕЗ СКАЗОК 1/5» (y 300–358), слева — кружок ведущего (x 60–490, y 300–715): врезка — под значком,
    # масштаб — под врезкой; раньше значок закрывал врезку, а линейка масштаба пряталась за кружок
    ins_t = ylo + 76
    sc_t = ins_t + (314 if inset and mode != 'country' else 8)
    if vert:
        cardw = W - 120
        boxes.append((40, py + 110, W - 40, py + 470))
        if inset and mode != 'country':
            boxes.append((W - 480, ylo - 10, W, ins_t + 310))
        boxes.append((px - 90, py - 90, px + 90, py + 90))
        boxes.append((W - 420, sc_t - 10, W, sc_t + 50))
        boxes.append((0, ylo - 10, 505, ylo + 430))
    else:
        boxes.append((px - cardw - 80, py - 220, px - 40, py + 220) if left_card else (cl - 20, py - 220, cl + cardw, py + 220))
        if inset and mode != 'country':
            boxes.append((W - 500, 0, W, 350))
        boxes.append((px - 90, py - 90, px + 90, py + 90))
        boxes.append((0, H - 110, 420, H))   # масштаб

    def put(x0, y0, x1, y1, pad=14):
        if x0 < 24 or x1 > W - 24 or y0 < ylo or y1 > yhi:
            return False
        for a0, b0, a1, b1 in boxes:
            if x0 - pad < a1 and a0 < x1 + pad and y0 - pad < b1 and b0 < y1 + pad:
                return False
        boxes.append((x0, y0, x1, y1))
        return True
    tw = lambda txt, fs: len(str(txt)) * fs * (0.62 if P['font'] else 0.56)
    refs = []
    # расстояние от столицы (подпись столицы — первой)
    dist_html, dist_svg = '', ''
    capt = next((t for t in towns() if t[4] == 2 and _in_shape(t[1], t[2], home)), None) if dist else None
    if capt:
        km = km_between({'lat': capt[2], 'lon': capt[1]}, {'lat': lat, 'lon': lon})
        if km >= 20:
            gen = _gen(capt[0])
            km_n = '{:,}'.format(int(round(km / 10.0) * 10)).replace(',', ' ') if km >= 100 else str(int(round(km / 5.0) * 5))
            dist_html = f"<div class=dt>{e('≈ %s км от %s' % (km_n, gen) if gen else '≈ %s км от столицы' % km_n)}</div>"
            cxp, cyp = to_px(capt[1], capt[2])
            if 40 < cxp < W - (40 if vert else 200) and ylo < cyp < yhi:
                dist_svg = f"<path class=ds d='M{cxp:.1f} {cyp:.1f} L{px:.1f} {py:.1f}'/>"
    seen = set()
    order = sorted(towns(), key=lambda t: (-t[4], -t[3]))
    for nm_, tx_, ty_, pop_, kind_ in order:
        if len(refs) >= 26:
            break
        if not (ex0 < tx_ < ex1) or nm_ in seen or (abs(tx_ - lon) < .12 and abs(ty_ - lat) < .12):
            continue
        if kind_ == 0 and pop_ < (60000 if end_span < 10 else 250000):
            continue
        sx, sy = to_px(tx_, ty_)
        fs = 32 if kind_ == 2 else (28 if kind_ == 1 else 24)
        w_ = tw(nm_, fs) + 30
        right = sx + w_ + 20 < W - 30
        bx = (sx - 10, sy - fs * .7, sx + w_, sy + fs * .7) if right else (sx - w_, sy - fs * .7, sx + 10, sy + fs * .7)
        if not put(*bx):
            continue
        seen.add(nm_)
        cls = 'cap' if kind_ == 2 else ('adm' if kind_ == 1 else 'twn')
        refs.append(f"<div class='rc {cls}{' rt' if not right else ''}' style='left:{sx:.0f}px;top:{sy:.0f}px;font-size:{fs}px'><i></i><span>{e(nm_)}</span></div>")
    labs = []
    if mode != 'country':   # области: подпись, если область в кадре достаточно большая
        for a in adm:
            if a['a2'] != cc or a is reg or not a.get('n') or a['n'] in seen:
                continue
            bx0, by0, bx1, by1 = _bbox(a)
            if (bx1 - bx0) * k_end < 220:
                continue
            sx, sy = to_px(a['lx'], a['ly'])
            t_ = _short_region(a['n']).upper()
            w_ = tw(t_, 20) * 1.15
            if put(sx - w_ / 2, sy - 16, sx + w_ / 2, sy + 16, 30):
                labs.append(f"<div class=rl style='left:{sx:.0f}px;top:{sy:.0f}px'>{e(t_)}</div>")
    for c in cs:   # соседние страны
        if c is home or not vis(c, ex0, ex1):
            continue
        sx, sy = to_px(c['lx'], c['ly'])
        t_ = str(c['n']).upper()
        w_ = tw(t_, 34) * 1.2
        if put(sx - w_ / 2, sy - 24, sx + w_ / 2, sy + 24, 30):
            labs.append(f"<div class=cn style='left:{sx:.0f}px;top:{sy:.0f}px'>{e(t_)}</div>")
    for nm_, sx_, sy_, sr_ in hyd.get('seas', []):
        if not (ex0 < sx_ < ex1 and vy0 < sy_ < vy1):
            continue
        sx, sy = to_px(sx_, sy_)
        w_ = tw(nm_, 28) * 1.15
        if put(sx - w_ / 2, sy - 20, sx + w_ / 2, sy + 20, 20):
            labs.append(f"<div class=sea style='left:{sx:.0f}px;top:{sy:.0f}px'>{e(nm_)}</div>")
    # масштаб
    kmpp = 111.32 * math.cos(math.radians(lat)) / k_end
    lo_, hi_ = (115, 245) if vert else (170, 380)      # 9:16: линейка справа, у точки — короче
    L = next((v for v in (10, 20, 25, 50, 100, 200, 250, 500, 1000) if lo_ <= v / kmpp <= hi_), 100)
    scale = f"<div class=sc><b style='width:{L / kmpp:.0f}px'></b><span>{L} км</span></div>"
    name = str(geo.get('name') or d.get('place') or '').strip()
    country = str(geo.get('country') or home.get('n') or '').strip()
    region = str(geo.get('region') or d.get('region') or (reg or {}).get('n') or '').strip()
    kick = region if region and region != name else ''
    sub = country if country and country != name else ''
    S = float(seconds)
    zoom_end = min(2.6, S * .4)
    fs = size_for(name, [(9, 112), (14, 92), (22, 72), (999, 58)])
    cardpos = (f"right:{W - px + 70:.0f}px" if left_card else f"left:{cl:.0f}px") + f";top:{py:.0f}px"
    if vert:
        cardpos = f"left:60px;right:60px;top:{py + 130:.0f}px"
    inset_html = ''
    if inset and mode != 'country':
        IW, IH = 420, 280
        pts_ = [q for r in home['p'] for q in r]
        if max(q[0] for q in pts_) - min(q[0] for q in pts_) > 180:   # Россия, США: части по обе стороны 180° — берём полушарие точки
            pts_ = [q for q in pts_ if (q[0] >= 0) == (lon >= 0)] or pts_
        ix0, ix1 = min(q[0] for q in pts_), max(q[0] for q in pts_)
        iy0, iy1 = _my(min(q[1] for q in pts_)), _my(max(q[1] for q in pts_))
        ik = min((IW - 40) / max(.1, ix1 - ix0), (IH - 50) / max(.1, iy1 - iy0))
        ox, oy = IW / 2 - (ix0 + ix1) / 2 * ik, (IH - 20) / 2 + (iy0 + iy1) / 2 * ik
        im = 'matrix(%.5f,0,0,%.5f,%.3f,%.3f)' % (ik, ik, ox, oy)
        ipx, ipy = ox + lon * ik, oy - my * ik
        inset_html = (f"<div class=ins><svg width={IW} height={IH}><g transform='{im}'><path class=ih d='{dpath(home['p'])}'/>"
                      + (f"<path class=ir d='{dpath(reg['p'])}'/>" if reg is not None else '')
                      + f"</g><circle cx='{ipx:.1f}' cy='{ipy:.1f}' r='9' class=id /></svg><div class=inn>{e(home.get('n') or country)}</div></div>")
    tac = style == 'tactical'
    css = (f"*{{box-sizing:border-box;margin:0;padding:0}}html,body{{width:{W}px;height:{H}px;overflow:hidden;background:{P['bg']}}}"
           f"body{{font-family:{FONT};-webkit-font-smoothing:antialiased}}"
           f"svg.m{{position:absolute;inset:0;opacity:0;animation:fade .5s ease-out 0s both}}"
           f"#w{{transform:{mat(end_span, cxl, cyl)};transform-origin:0 0;animation:zoom {zoom_end - .3:.2f}s cubic-bezier(.55,0,.25,1) .3s both}}"
           f"path{{vector-effect:non-scaling-stroke;stroke-linejoin:round;stroke-linecap:round}}"
           f".l{{fill:{P['lo']}}}.h{{fill:{P['lh']}}}"
           f".b{{fill:none;stroke:{P['bo']};stroke-width:1.5}}.hb{{fill:none;stroke:{P['bh']};stroke-width:2.6}}"
           f".ah{{fill:none;stroke:{P['ah']};stroke-width:1.3}}.ao{{fill:none;stroke:{P['ao']};stroke-width:1}}"
           f".rg{{fill:{rgba(ac, .24 if style != 'light' else .2)};stroke:{ac};stroke-width:3.4;opacity:0;animation:fade .6s ease-out {zoom_end - .5:.2f}s both}}"
           f".lk{{fill:{P['lk']};stroke:{P['lks']};stroke-width:1}}.rv{{fill:none;stroke:{P['rv']}}}.rd{{fill:none;stroke:{P['rd']}}}"
           f".gr{{fill:none;stroke:{P['gr']};stroke-width:1}}"
           f".vg{{position:absolute;inset:0;background:radial-gradient(ellipse at {px / W * 100:.0f}% {py / H * 100:.0f}%,transparent 45%,{P['vg']} 100%)}}"
           f".fd{{opacity:0;animation:fade .5s ease-out {zoom_end - .1:.2f}s both}}"
           f".rl,.cn,.sea{{position:absolute;transform:translate(-50%,-50%);white-space:nowrap;text-shadow:{P['sh']}}}"
           f".rl{{font-size:20px;font-weight:700;letter-spacing:.12em;color:{P['reg']}}}"
           f".cn{{font-size:34px;font-weight:800;letter-spacing:.28em;color:{P['ctry']}}}"
           f".sea{{font-size:28px;font-weight:600;font-style:italic;letter-spacing:.14em;color:{P['sea']}}}"
           f".rc{{position:absolute;transform:translate(-8px,-50%);font-weight:700;color:{P['city']};white-space:nowrap;"
           f"display:flex;align-items:center;gap:10px;text-shadow:{P['sh']};font-family:{FNT}}}"
           f".rc.rt{{transform:translate(calc(-100% + 8px),-50%);flex-direction:row-reverse}}"
           f".rc i{{width:10px;height:10px;border-radius:50%;background:{P['cdot']};flex:none}}"
           f".rc.adm i{{width:13px;height:13px}}.rc.twn{{font-weight:600;opacity:.88}}"
           f".rc.cap i{{background:transparent;border:3px solid {P['cdot']};width:18px;height:18px;box-shadow:inset 0 0 0 3px {P['bg']},inset 0 0 0 9px {P['cdot']}}}"
           f".dot{{position:absolute;left:{px - 19:.0f}px;top:{py - 19:.0f}px;width:38px;height:38px;border-radius:50%;"
           f"background:{ac};border:7px solid #fff;box-shadow:0 0 0 5px {rgba(ac, .45)},0 0 40px {rgba(ac, .8)};opacity:0;animation:pop .45s cubic-bezier(.3,1.6,.5,1) {zoom_end - .25:.2f}s both}}"
           f".ring{{position:absolute;left:{px - 70:.0f}px;top:{py - 70:.0f}px;width:140px;height:140px;border-radius:50%;"
           f"border:5px solid {ac};opacity:0;animation:ring 1.4s ease-out {zoom_end:.2f}s 3 forwards}}"
           f".card{{position:absolute;{cardpos};transform:translateY(-50%);background:{P['card']};"
           + (f"border:2px solid {P['bh']};" if tac else f"border-{'right' if left_card else 'left'}:8px solid {ac};")
           + f"padding:26px 38px 30px;border-radius:{2 if tac else 6}px;box-shadow:0 20px 60px rgba(0,0,0,{.25 if style == 'light' else .6});max-width:{cardw}px;"
           f"text-align:{'right' if left_card else 'left'};opacity:0;animation:cin .6s cubic-bezier(.2,.8,.2,1) {zoom_end:.2f}s both}}"
           f".kick{{font-size:27px;font-weight:800;letter-spacing:.08em;text-transform:uppercase;color:{ac};margin-bottom:8px;font-family:{FNT}}}"
           # 28.12: ширина — по самому слову: во всю табличку FIT_JS считал «не влезает» и ужимал имя места до 18 px (все карты 9:16 с 25.12)
           f".nm{{font-size:{fs}px;font-weight:900;line-height:1.02;color:{P['ct']};width:fit-content;margin:{'0 auto' if vert else '0 0 0 auto' if left_card else '0'}}}"
           f".sub{{font-size:34px;font-weight:700;color:{P['cs']};margin-top:10px}}"
           f".co{{font-size:24px;font-weight:600;color:{P['cs']};opacity:.8;margin-top:8px;font-family:{FNT};letter-spacing:.04em}}"
           f".dt{{font-size:30px;font-weight:800;color:#fff;margin-top:16px;display:inline-block;background:{ac};padding:6px 14px;border-radius:{2 if tac else 6}px}}"
           f".ds{{fill:none;stroke:{P['ct'] if style == 'light' else '#fff'};stroke-width:3;stroke-dasharray:10 9;opacity:0;animation:fade .5s ease-out {zoom_end + .2:.2f}s both}}"
           f".ins{{position:absolute;right:{36 if vert else 72}px;top:{36 if vert else 56}px;background:{P['ib']};border:2px solid {P['ibd']};border-radius:{2 if tac else 8}px;padding:6px;"
           f"box-shadow:0 10px 30px rgba(0,0,0,{.2 if style == 'light' else .5});opacity:0;animation:fade .5s ease-out {zoom_end:.2f}s both}}.ins svg{{display:block}}"
           f".ih{{fill:{P['ih']};stroke:{P['ihs']};stroke-width:1.5}}.ir{{fill:{ac};stroke:none;opacity:.9}}.id{{fill:#fff;stroke:{ac};stroke-width:4}}"
           f".inn{{position:absolute;left:16px;bottom:10px;font-size:20px;font-weight:800;letter-spacing:.12em;text-transform:uppercase;color:{P['ihs']};font-family:{FNT}}}"
           f".sc{{position:absolute;left:{60 if vert else 96}px;bottom:{52 if vert else 64}px;display:flex;align-items:center;gap:14px;color:{P['scale']};font-size:24px;font-weight:700;font-family:{FNT};text-shadow:{P['sh']}}}"
           f".sc b{{display:block;height:12px;border:3px solid {P['scale']};border-top:none}}"
           f"@keyframes fade{{from{{opacity:0}}to{{opacity:1}}}}"
           f"@keyframes zoom{{from{{transform:{mat(start_span, scx, scy)}}}to{{transform:{mat(end_span, cxl, cyl)}}}}}"
           f"@keyframes pop{{from{{opacity:0;transform:scale(.2)}}to{{opacity:1;transform:scale(1)}}}}"
           f"@keyframes ring{{0%{{opacity:.9;transform:scale(.3)}}100%{{opacity:0;transform:scale(1.7)}}}}"
           f"@keyframes cin{{from{{opacity:0;transform:translate({'30px' if left_card else '-30px'},-50%)}}to{{opacity:1;transform:translate(0,-50%)}}}}")
    if not vert and not left_card:   # справа над табличкой — врезка, под ней — окошко ведущего: табличка ниже ростом, между ними воздух
        css += (f".card{{padding:20px 34px 22px}}.kick{{font-size:24px;margin-bottom:6px}}.nm{{font-size:{int(fs * .9)}px}}.sub{{font-size:29px;margin-top:8px}}"
                f".co{{font-size:21px;margin-top:6px}}.dt{{font-size:26px;margin-top:12px;padding:5px 12px}}")
    if vert:   # 9:16: карточка под точкой по центру, врезка и масштаб — внутри безопасной зоны площадок
        css += (f".card{{transform:none;text-align:center;max-width:none;animation-name:cinv}}.ins{{top:{ins_t}px}}"
                f".sc{{left:auto;right:44px;bottom:auto;top:{sc_t}px}}@keyframes cinv{{from{{opacity:0;transform:translateY(30px)}}to{{opacity:1;transform:none}}}}")
    step = 1 if end_span < 14 else 2
    grid = ''.join("<path class=gr d='M%d,%.3f L%d,%.3f'/>" % (int(lon) - 90, -_my(gy), int(lon) + 90, -_my(gy))
                   for gy in range(int(lat) - 40, int(lat) + 41, step) if -80 < gy < 80) + \
        ''.join("<path class=gr d='M%d,%.3f L%d,%.3f'/>" % (gx, -_my(max(-80, lat - 40)), gx, -_my(min(80, lat + 40)))
                for gx in range(int(lon) - 90, int(lon) + 91, step))
    deco = ''
    if tac:   # «штабная»: перекрестье через точку, уголки кадра, развёртка, подписи сетки
        css += (f".xh{{position:absolute;background:{rgba('#3ccf7e', .35)}}}.xv{{left:{px:.0f}px;top:0;bottom:0;width:1px}}.xz{{top:{py:.0f}px;left:0;right:0;height:1px}}"
                f".cr{{position:absolute;width:70px;height:70px;border:3px solid #3ccf7e}}"
                f".scan{{position:absolute;inset:0;background:repeating-linear-gradient(0deg,rgba(0,0,0,.18) 0 2px,transparent 2px 4px);pointer-events:none}}"
                f".hud{{position:absolute;left:60px;top:44px;font-family:{FNT};font-size:22px;letter-spacing:.16em;color:#3ccf7e}}"
                f".tk{{position:absolute;left:{px - 46:.0f}px;top:{py - 46:.0f}px;width:92px;height:92px;border:2px solid #3ccf7e;opacity:0;animation:fade .4s ease-out {zoom_end:.2f}s both}}")
        deco = (f"<div class='xh xv fd'></div><div class='xh xz fd'></div><div class=tk></div>"
                f"<div class=cr style='left:24px;top:24px;border-right:none;border-bottom:none'></div>"
                f"<div class=cr style='right:24px;top:24px;border-left:none;border-bottom:none'></div>"
                f"<div class=cr style='left:24px;bottom:24px;border-right:none;border-top:none'></div>"
                f"<div class=cr style='right:24px;bottom:24px;border-left:none;border-top:none'></div>"
                f"<div class='hud fd'>{e(_coords(lat, lon))}</div><div class=scan></div>")
    card = (f"<div class=card>{f'<div class=kick>{e(kick)}</div>' if kick else ''}<div class=nm data-fit={int(cardw) - 86} style='white-space:nowrap'>{e(name)}</div>"
            + (f"<div class=sub>{e(sub)}</div>" if sub else '') + (f"<div class=co>{e(_coords(lat, lon))}</div>" if not tac else '')
            + dist_html + "</div>")
    return (f"<html><head><meta charset=utf-8><style>{css}</style></head><body>"
            f"<svg class=m width={W} height={H} viewBox='0 0 {W} {H}'><g id=w>{grid}{''.join(land)}{''.join(roads)}{''.join(adml)}{regp}"
            f"{''.join(water)}{''.join(borders)}</g>{dist_svg}</svg><div class=vg></div>"
            f"<div class=fd>{''.join(labs)}{''.join(refs)}{scale}</div>{deco}<div class=ring></div><div class=dot></div>{card}{inset_html}{FIT_JS}</body></html>")


def km_between(a, b):
    import math
    p1, p2 = math.radians(a['lat']), math.radians(b['lat'])
    dl, dp = math.radians(b['lon'] - a['lon']), p2 - p1
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def locator_route(d, geo, orig, brand, seconds=8.0):
    """Карта «расстояние» (04.12, удары и атаки): страна с соседями, дуга от точки отсчёта (обычно Киев) до цели рисуется,
    у цели пульсирующая точка и название, над дугой — «≈ 990 км от Киева». geo/orig — lat, lon, name (+ region, country)."""
    ac = hexc(brand.get('accent_color'), '#E53935')
    la1, lo1, la2, lo2 = float(orig['lat']), float(orig['lon']), float(geo['lat']), float(geo['lon'])
    km = km_between({'lat': la1, 'lon': lo1}, {'lat': la2, 'lon': lo2})
    y1, y2 = _my(la1), _my(la2)
    cx, cy = (lo1 + lo2) / 2, (y1 + y2) / 2
    span = max(5.0, abs(lo2 - lo1) * 1.9, abs(y2 - y1) * 1.9 * W / H)
    k = W / span
    S0 = span * 1.12   # запас по краям при отборе стран

    def mat(sp):
        kk = W / sp
        return 'matrix(%.5f,0,0,%.5f,%.3f,%.3f)' % (kk, kk, W / 2 - cx * kk, H / 2 + cy * kk)

    def pt(lo, yy):
        return W / 2 + (lo - cx) * k, H / 2 - (yy - cy) * k
    hw = S0 * .75
    paths = []
    cs = countries()
    cc = str(geo.get('cc') or '').upper()
    for c in cs:
        bx0, by0, bx1, by1 = _bbox(c)
        if bx1 < cx - hw or bx0 > cx + hw or by1 < min(la1, la2) - hw or by0 > max(la1, la2) + hw:
            continue
        dd = ' '.join('M' + ' L'.join('%.3f,%.3f' % (x, -_my(y)) for x, y in r) + 'Z' for r in c['p'])
        tgt = bool(cc) and str(c.get('a2') or '').upper() == cc
        paths.append(f"<path class='{'t' if tgt else 'l'}' d='{dd}'/>")
    ax, ay = pt(lo1, y1)
    bx, by = pt(lo2, y2)
    mx, my = (ax + bx) / 2, (ay + by) / 2
    dx, dy = bx - ax, by - ay
    ln = max(1.0, (dx * dx + dy * dy) ** .5)
    nx, ny = -dy / ln, dx / ln
    if ny > 0:   # дуга выгибается вверх
        nx, ny = -nx, -ny
    qx, qy = mx + nx * ln * .28, my + ny * ln * .28
    tx, ty = (ax + 2 * qx + bx) / 4, (ay + 2 * qy + by) / 4   # вершина дуги — место для километров
    oname = str(orig.get('name') or '').strip()
    name = str(geo.get('name') or d.get('place') or '').strip()
    sub_ = ' · '.join(x for x in (str(geo.get('region') or d.get('region') or '').strip(), str(geo.get('country') or d.get('country') or '').strip()) if x and x != name)
    km_n = '{:,}'.format(int(round(km / 10.0) * 10)).replace(',', '\u202f')
    og = str(orig.get('from_gen') or d.get('from_gen') or oname).strip()
    km_txt = ('≈ %s км от %s' % (km_n, og)) if og else ('≈ %s км' % km_n)
    css = (f"*{{box-sizing:border-box;margin:0;padding:0}}html,body{{width:{W}px;height:{H}px;overflow:hidden;background:#0c131d}}"
           f"body{{font-family:{FONT};-webkit-font-smoothing:antialiased}}"
           f"svg{{position:absolute;inset:0;opacity:0;animation:fade .5s ease-out 0s forwards}}#w{{transform:{mat(span)};transform-origin:0 0}}"
           f"path{{vector-effect:non-scaling-stroke;stroke-linejoin:round}}.l{{fill:#1d2733;stroke:#3a4757;stroke-width:1.4}}"
           f".t{{fill:{rgba(ac, .10)};stroke:{rgba(ac, .7)};stroke-width:2}}"
           f".arc{{fill:none;stroke:{ac};stroke-width:7;stroke-linecap:round;stroke-dasharray:1;stroke-dashoffset:1;animation:draw 1.5s cubic-bezier(.5,0,.2,1) .5s forwards}}"
           f".vg{{position:absolute;inset:0;background:radial-gradient(ellipse at 50% 50%,transparent 50%,rgba(5,9,14,.7) 100%)}}"
           f".p{{position:absolute;border-radius:50%;transform:translate(-50%,-50%)}}"
           f".o{{width:26px;height:26px;background:#5b8def;border:5px solid #fff;opacity:0;animation:fade .4s ease-out .3s both}}"
           f".g{{width:34px;height:34px;background:{ac};border:6px solid #fff;opacity:0;animation:pop .45s cubic-bezier(.3,1.6,.5,1) 1.9s both}}"
           f".ring{{width:120px;height:120px;border:5px solid {ac};opacity:0;animation:ring 1.3s ease-out 2.2s 3 both}}"
           f".lb{{position:absolute;white-space:nowrap;opacity:0}}"
           f".on{{font-size:40px;font-weight:700;color:#c9d2dd;animation:fade .4s ease-out .4s forwards}}"
           f".gn{{font-size:{size_for(name, [(9, 96), (14, 80), (999, 60)])}px;font-weight:900;color:#fff;line-height:1;text-shadow:0 4px 24px rgba(0,0,0,.6);animation:fade .5s ease-out 2.1s forwards}}"
           f".gs{{font-size:34px;font-weight:700;color:#aeb8c5;margin-top:10px}}"
           f".km{{position:absolute;transform:translate(-50%,-100%);background:{ac};color:#fff;font-size:46px;font-weight:900;padding:14px 28px;border-radius:10px;"
           f"white-space:nowrap;opacity:0;animation:kin .5s cubic-bezier(.2,.8,.2,1) 1.8s forwards}}"
           f"@keyframes zoom{{from{{transform:{mat(S0)}}}to{{transform:{mat(span)}}}}}"
           f"@keyframes draw{{to{{stroke-dashoffset:0}}}}@keyframes fade{{to{{opacity:1}}}}"
           f"@keyframes pop{{from{{opacity:0;transform:translate(-50%,-50%) scale(.2)}}to{{opacity:1;transform:translate(-50%,-50%) scale(1)}}}}"
           f"@keyframes ring{{0%{{opacity:.9;transform:translate(-50%,-50%) scale(.3)}}100%{{opacity:0;transform:translate(-50%,-50%) scale(1.6)}}}}"
           f"@keyframes kin{{from{{opacity:0;transform:translate(-50%,-80%)}}to{{opacity:1;transform:translate(-50%,-100%)}}}}")
    # подписи: точка отсчёта — с той стороны, где нет дуги; цель — справа (или слева, если у правого края)
    on_left = ax < bx
    above = by > ay   # цель ниже точки отсчёта — подпись отсчёта сверху, чтобы не попасть под дугу и километры
    olab = (f"<div class='lb on' style='left:{ax + (-24 if on_left else 24):.0f}px;top:{ay + (-86 if above else 34):.0f}px;"
            f"transform:translateX({'-100%' if on_left else '0'})'>{e(oname)}</div>") if oname else ''
    right_ok = bx + 560 < W
    glab = (f"<div class='lb gn' style='left:{bx + (-30 if right_ok else 40):.0f}px;top:{by + 56:.0f}px;transform:translateX({'0' if right_ok else '-100%'});text-align:{'left' if right_ok else 'right'}'>"
            f"{e(name)}" + (f"<div class=gs>{e(sub_)}</div>" if sub_ else '') + "</div>")
    return (f"<html><head><meta charset=utf-8><style>{css}</style></head><body>"
            f"<svg width={W} height={H} viewBox='0 0 {W} {H}'><g id=w>{''.join(paths)}</g>"
            f"<path class=arc pathLength=1 d='M{ax:.1f} {ay:.1f} Q{qx:.1f} {qy:.1f} {bx:.1f} {by:.1f}'/></svg><div class=vg></div>"
            f"<div class='p o' style='left:{ax:.0f}px;top:{ay:.0f}px'></div>{olab}"
            f"<div class='p ring' style='left:{bx:.0f}px;top:{by:.0f}px'></div><div class='p g' style='left:{bx:.0f}px;top:{by:.0f}px'></div>{glab}"
            f"<div class=km style='left:{tx:.0f}px;top:{ty - 26:.0f}px'>{e(km_txt)}</div></body></html>")
