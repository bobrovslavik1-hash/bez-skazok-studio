"""sceny.py — «Сцены по словам» коротких (27.12.2026, задача 92, переключатель fx_scenes).

Вместо неподвижной карточки — живая сцена из worker/scenes, и её моменты встают на слова ведущего: сказал «Пюхяярви» — камера долетела
до Пюхяярви, сказал «тридцать» — число досчитало, сказал «сбили» — ракеты сбиты, слова цитаты загораются под голос.

Берутся только свои вставки сценария — карта, цифра, цитата; фото, видео и скрины из источников не трогаем. Данные — из самой вставки и из её
фразы, ничего сверх сказанного: откуда летели ракеты, сцена не показывает, цель — только если место названо. Не вышло — остаётся прежняя карточка.

facts(script, plan) — что известно о метках: в план (его же правит монтажный стол);  put(segs, plan, …) — сцены ровно под длину кадров."""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [p for p in (HERE, os.path.join(HERE, 'scenes')) if p not in sys.path]

FPS = 30
KINDS = ('map', 'number', 'quote')
OWN = ('callout', 'card', 'icon')      # своя графика: на её месте может стоять заказанный шаблон (scenes/spec.py)
HOLD, SLOW, RATE = .45, 1.5, 17.       # прочитал — сцена стоит ещё HOLD; больше SLOW лишнего не стоит: ведущий возвращается; букв в секунду (субтитры — 15–17)
SAD = re.compile(r'погиб|убит|ранен|жертв|смерт|умер|трагед|похорон|казн|пытк|изнасил|детей|ребен|ребён', re.I)      # о людях и беде — без звона и щелчков
WEAP = (('missile', re.compile(r'\bракет|баллист|искандер|кинжал|циркон|калибр|томагавк', re.I)), ('drone', re.compile(r'дрон|беспилотн|шахед|бпла|геран', re.I)))
THING = WEAP + (('plane', re.compile(r'самол|истребит|рейс|\bf-?\d\d|\bф-16|миг-\d|\bсу-\d', re.I)), ('house', re.compile(r'\bдом(а|ов|е)?\b|многоэтаж|квартир', re.I)),
                ('man', re.compile(r'депутат|голос|пленн|человек|люд(ей|и)\b|солдат|военн|студент', re.I)))
DOWN = re.compile(r'сбил|сбит|перехвач|перехватил|уничтож|обезвре|подавлен|подавил', re.I)
HIT = re.compile(r'попал|попадан|прилет|прилёт|достиг|поразил|взрыв|удар', re.I)
FIRE = re.compile(r'выпуст|запуст|применил|атаков|летел|пустил|ударил|обстрел', re.I)
PRE = (('почти', r'почти'), ('около', r'около|примерно|порядка|≈|~'), ('больше', r'более|больше|свыше|>'), ('до', r'до'), ('не менее', r'не менее|минимум|как минимум'), ('меньше', r'меньше|менее|<'))
CUR = (('$', r'\$|долл\w*|usd'), ('€', r'€|евро|eur'), ('₴', r'₴|грн\.?|грив\w*|uah'))
SCALE = (('тыс.', r'тыс\w*\.?'), ('млн', r'млн\.?|миллион\w*'), ('млрд', r'млрд\.?|миллиард\w*'), ('трлн', r'трлн\.?|триллион\w*'))


# ---------- что известно о вставках ----------
def sentences(t):
    return [x.strip() for x in re.split(r'(?<=[.!?…])["»”]?\s+(?=[«"A-ZА-ЯЁ0-9$€])', t) if x.strip()]


def as_number(x):
    """Выноска («1% в месяц» — «за бронь 100%», «32 бомбы» — «по Кубе», «165 из 197» — «сбиты») — та же цифра: число в ней, подпись под ней (28.12, задача 93).
    Год, порядковое («5-я встреча») и выноска без подписи остаются выноской → None."""
    lab, sub = re.sub(r'\s+', ' ', str(x.get('label') or '')).strip(), str(x.get('sub') or '').strip()
    m = re.fullmatch(r'(\d[\d ]*) из (\d[\d ]*)', lab)
    if m and sub:
        a, b = (int(v.replace(' ', '')) for v in m.groups())
        return dict(x, kind='number', number=lab, label=sub, sub='', of=[a, b]) if 1 < a <= b else None
    n = number(lab)
    if not n or not sub or (n['unit'] or '').startswith('-') or not (n['unit'] or n['pct'] or n['cur'] or n['scale']) and 1900 <= n['v'] <= 2100:
        return None
    if n['pct']:
        return dict(x, kind='number', number=(n['pre'] + ' ' if n['pre'] else '') + n['raw'] + '%', label=((n['unit'] or '') + ' ' + sub).strip(), sub='')
    return dict(x, kind='number', number=lab, label=sub, sub='')


def order(x=None, f=None, after=''):
    """Заказ шаблона (scenes/spec.py, 28.12): поле scene у своей вставки, выноска «50 → 465» или то, что сказано вокруг метки. Не годится — None."""
    try:
        import spec
        if x is not None:
            q = x.get('scene')
            if x.get('kind') == 'screenshot' and isinstance(q, dict) and q.get('t') == 'doc':      # тот же скрин на своём месте, только живой: камера находит выделенную строку
                return spec.clean(dict(q, photo=q.get('photo') or x.get('marker')))
            return spec.clean(q or (spec.versus(x) if x.get('kind') == 'callout' else None)) if x.get('kind') in KINDS + OWN else None
        return spec.clean(spec.auto(f, after)) if f else None
    except Exception as e:  # noqa — без шаблона: прежняя сцена или карточка
        print('заказ сцены не разобран:', str(e)[:200], flush=True)
        return None


def facts(script, plan=None):
    """Метка → данные вставки, её фраза и место сюжета. Карта, цифра, цитата и выноска с числом."""
    out, geo = {}, {}
    for s in (plan or {}).get('stories') or []:
        if isinstance(s.get('si'), int):
            geo[s['si']] = s.get('geo')
    ins = {str(x.get('marker') or ''): x for x in script.get('inserts') or [] if isinstance(x, dict)}
    for si, g in enumerate(script.get('segments') or []):
        t = str(g.get('text') or '')
        for m in re.finditer(r'\[(\d+)\]', t):
            x = ins.get(m.group(1))
            o = order(x)
            if x and x.get('kind') == 'callout' and not o:
                x = as_number(x)
            if not x or x.get('kind') not in KINDS and not o:
                continue
            S = sentences(re.sub(r'\s*\[\d+\]', '', t[:m.start()]))
            f = {k: x.get(k) for k in ('kind', 'place', 'region', 'country', 'cc', 'lat', 'lon', 'from_place', 'from_lat', 'from_lon', 'strike', 'number', 'label', 'sub',
                                       'quote', 'person', 'kicker') if x.get(k) not in (None, '', [], False)}
            f = dict(f, si=si, phrase=S[-1] if S else '', before=S[-2] if len(S) > 1 else '', head=str(g.get('heading') or ''), geo=geo.get(si))
            if x.get('of'):                      # «165 из 197»: кого было 197 — из этого же сюжета («197 ударных дронов»); не сказано — остаётся выноска
                R = next((r for q in reversed(S) for r in attack(q) if int(r[0]) == x['of'][1]), None)
                if not R:
                    continue
                f['rows'] = [(str(x['of'][1]), R[1].replace(' сбили', ''), R[2], None, False), (str(x['of'][0]), f['label'], R[2], None, bool(DOWN.search(f['label'])))]
            if f['kind'] == 'number':            # места ударов этого сюжета: «277 км от границы» — линейкой на карте, если расстояние сходится
                f['spots'] = [(str(q.get('place')).split(',')[0].strip(), float(q['lon']), float(q['lat']), str(q.get('cc') or '').upper()) for q in
                              [x] + [ins.get(z) or {} for z in re.findall(r'\[(\d+)\]', t)] if (q is x or q.get('kind') == 'map') and q.get('lat') and q.get('lon') and q.get('place')]
            f['spec'] = o or order(None, f, re.sub(r'\s*\[\d+\]', '', t[m.end():m.end() + 400]).lstrip(' .,;:!?'))
            out[m.group(1)] = f
    return out


def give(F, files):
    """Сценам с картинкой («Персона», «Документ», «Было — стало») — файлы вставок этого же выпуска: files = {метка: путь}. Метки в плане нет — ищем рядом по имени (ins_09.jpg)."""
    import glob

    import spec
    files = {str(k): str(p) for k, p in (files or {}).items() if p}
    home = next((os.path.dirname(p) for p in files.values()), '')
    for f in F.values():
        q = f.get('spec')
        if q and q['t'] in spec.PICS:
            f['spec'] = dict(q, files={m: files.get(m) or next(iter(sorted(glob.glob(os.path.join(glob.escape(home), 'ins_%02d*.*' % int(m))), reverse=True)), '') if home or m in files else ''
                                       for m in (q[k] for k in spec.PICS[q['t']])})
    return F


def pre_of(t):
    """«почти», «больше» перед числом — тем же словом, что в тексте; знак ≈ или > — словом."""
    for k, p in PRE:
        m = re.search(r'(?:^|\s)(%s)\s*$' % p, str(t).lower())
        if m:
            return m.group(1) if re.fullmatch(r'[а-яё ]+', m.group(1)) else k
    return None


def number(s):
    """«почти 30», «$1,6 млрд», «131,7%», «4200+», «129 км/ч» → из чего состоит число. Два числа и больше — не наше дело (None)."""
    t = ' ' + re.sub(r'[\u00a0\u202f\u2009]', ' ', str(s or '')).strip().lower() + ' '
    t = re.sub(r'\b[a-zа-яё]{1,4}-\d+[a-zа-яё]*\b', ' ', t)           # F-16, Х-101 — имя, а не число
    N = re.findall(r'\d+(?: \d{3})*(?:[.,]\d+)?', t)
    if len(N) != 1 or re.search(r'[-−–]\s*\d', t) or re.search(r'\d\s*(январ|феврал|март|апрел|ма[йя]|июн|июл|август|сентябр|октябр|ноябр|декабр|год|г\.)', t):
        return None                      # два числа, минус, дата — остаётся карточка
    raw = N[0]
    r = {'raw': raw, 'v': float(raw.replace(' ', '').replace(',', '.')), 'dec': len(re.split(r'[.,]', raw)[1]) if re.search(r'[.,]', raw) else 0, 'pre': None, 'cur': None, 'scale': None}
    a, b = t.split(raw, 1)
    r['pct'], r['plus'] = bool(re.match(r'\s*(%|процент)', b)), bool(re.match(r'\s*\+', b))
    b = re.sub(r'^\s*(%|процент\w*|\+)', ' ', b)
    r['pre'] = pre_of(re.sub(r'[$€₴]', '', a))
    for k, p in CUR:
        if re.search(r'(%s)' % p, a) or re.search(r'(^|\s)(%s)' % p, b):
            r['cur'] = k
            a, b = re.sub(p, ' ', a), re.sub(p, ' ', b)
            break
    for k, p in SCALE:
        if re.match(r'\s*(%s)(\s|$)' % p, b):
            r['scale'] = k
            b = re.sub(r'^\s*(%s)' % p, ' ', b)
            break
    r['unit'] = b.strip() or None
    return r


def icon_of(*texts):
    for t in texts:
        for k, p in THING:
            if t and p.search(t):
                return k
    return None


def shot_down(phrase, n):
    """Сколько сбили — если это число сказано в той же фразе рядом со словом «сбили»."""
    for part in re.split(r'[,;.:!?—–]|\s(?:а|но|и)\s', re.sub(r'(\d) (\d{3})', r'\1\2', phrase)):      # «7 сбили, 3 попали» — число из той же части фразы
        W = re.findall(r'[0-9]+|[A-Za-zА-Яа-яЁё-]+', part)
        i = next((k for k, w in enumerate(W) if DOWN.search(w)), None)
        N = [(abs(k - i), int(w)) for k, w in enumerate(W) if w.isdigit() and 0 < int(w) < n] if i is not None else []
        if N and min(N)[0] <= 4:
            return min(N)[1]
        if i is not None and 'не' not in [w.lower() for w in W[max(0, i - 2):i]] and (re.search(r'\bвс[её]\b', part) or str(n) in W):      # «сбили больше 30 таких ракет» — сбиты все, о ком речь
            return n
    return 0


# ---------- слова ведущего ----------
class Said:
    """Слова кадра: секунды — от его начала."""
    def __init__(s, words, t0, t1):
        s.t0, s.L = t0, t1 - t0
        s.W = [(float(w[0]) - t0, float(w[1]) - t0, str(w[2])) for w in words or [] if len(w) >= 3 and float(w[1]) > t0 - .25 and float(w[0]) < t1 + .1]

    def rx(s, p, frm=0):
        return next((i for i in range(frm, len(s.W)) if p.search(s.W[i][2])), None)

    def num(s, raw, frm=0):
        """Где сказано число: (номер первого слова, номер последнего — вместе с «миллиарда долларов»). frm — искать с этого слова."""
        import ear as ME
        want = ME.tokens(str(raw).split()[0])
        T, R = ME.tokens_of([w for _, _, w in s.W])
        k = next((R[i] for i, x in enumerate(T) if want and x == want[0] and R[i] >= frm), None)
        if k is None:
            return None
        e = k
        while e + 1 < len(s.W) and re.match(r'(тысяч|миллион|миллиард|триллион|процент|доллар|евро|гривен|гривн|километр|метр|\d{3}$)', re.sub(r'[^0-9a-zа-яё]', '', s.W[e + 1][2].lower())):
            e += 1
        return k, e

    def name(s, name):
        """Где названо место: по началу слова («Киеве», «Ореховском»)."""
        import ear as ME
        q = [x for x in re.split(r'[\s-]+', re.sub(r'[^0-9a-zа-яё\s-]', '', str(name or '').lower().replace('ё', 'е'))) if len(x) > 2]
        if not q:
            return None
        k = max(4, len(q[0]) - 2)
        for i, (_, _, w) in enumerate(s.W):
            x = re.sub(r'[^0-9a-zа-яё-]', '', w.lower().replace('ё', 'е'))
            if len(x) >= 3 and (x[:k] == q[0][:k] or (len(q[0]) > 4 and ME.like(x, q[0]) >= .78)):
                return i
        return None


# ---------- какая сцена ----------
def city_said(f):
    """Город, названный в самой фразе или строкой раньше, — цель ракет. Страна или область целью не считаются."""
    import places
    for t in (f.get('phrase'), f.get('before')):
        C = [x for x in places.scan(re.sub(r'«[^»]*»', ' ', t or '')) if x[1] == 'city']
        if len({x[2] for x in C}) == 1:
            return C[0][2], C[0][3], C[0][4], C[0][5]
    return None


def way(f):
    """«Из Варшавы в Киев» — откуда и куда, если во фразе ровно два города с такими предлогами: ((имя, долгота, широта, страна), (…)) или None."""
    import places
    t = re.sub(r'\s+', ' ', f.get('phrase') or '')
    C = [(p, n, lo, la, cc) for p, k, n, lo, la, cc in places.scan(t) if k == 'city']
    if len({c[1] for c in C}) != 2 or len(C) != 2:
        return None
    pr = [(re.findall(r'[а-яё-]+', t[:c[0]].lower()) or [''])[-1] for c in C]
    a = next((c for c, q in zip(C, pr) if q in ('из', 'от', 'с', 'со')), None)
    b = next((c for c, q in zip(C, pr) if q in ('в', 'на', 'до', 'к', 'по', 'под')), None)
    if not a or not b or a is b:
        return None
    return tuple((nice(c[1], t), c[2], c[3], (c[4] or places.country_at(c[2], c[3]) or 'UA')) for c in (a, b))


def nice(label, t=''):
    return re.sub(r'(^|[\s-])([а-яёa-z])', lambda m: m.group(1) + m.group(2).upper(), str(label).lower()) if str(label).isupper() else str(label)


def flying(f):
    """Сколько ракет или дронов летело: (сколько, что, подпись, «почти») — из цифры вставки или из фразы рядом с картой."""
    if f['kind'] == 'number':
        n = number(f.get('number'))
        if not n or n['cur'] or n['pct'] or n['dec'] or n['scale'] or n['unit'] and not icon_of(n['unit']):
            return None
        for k, p in WEAP:
            if p.search(str(f.get('label') or '') + ' ' + (n['unit'] or '')):
                return int(n['v']), k, str(f.get('label') or n['unit']), n['pre'], n['raw']
        return None
    for P in (f.get('phrase'), f.get('before')):       # число могло быть строкой раньше: «Выпустили 10 ракет. Семь сбили»
        r = rockets(P)
        if r:
            return r
    return None


NOUN = re.compile(r'^(ракет(а|ы|у|ой|ами|ах)?|дрон\w*|беспилотник\w*|шахед\w*|бпла|авиабомб\w*)$', re.I)
KIND = re.compile(r'^(баллистическ\w*|крылат\w*|ударн\w*|реактивн\w*)$', re.I)


FORMS = (('ракет', ('ракета', 'ракеты', 'ракет')), ('дрон', ('дрон', 'дрона', 'дронов')), ('беспилотник', ('беспилотник', 'беспилотника', 'беспилотников')),
         ('шахед', ('шахед', 'шахеда', 'шахедов')), ('авиабомб', ('авиабомба', 'авиабомбы', 'авиабомб')))


def noun(w, n):
    """«97 дронами» → «дронов»: на экране число и слово стоят сами по себе."""
    for k, q in FORMS:
        if w.lower().startswith(k):
            return q[2] if n % 100 in range(11, 15) or n % 10 in (0, 5, 6, 7, 8, 9) else q[0] if n % 10 == 1 else q[1]
    return 'БПЛА' if w.lower() == 'бпла' else re.sub(r'([иы])ми$', r'\1х', w)


def attack(P):
    """«36 баллистических, 40 крылатых ракет и больше 240 ударных дронов» → строки сводки [(число как сказано, подпись, значок, «почти», сбили ли)]."""
    P, R, end, was = re.sub(r'(\d) (\d{3})', r'\1\2', P or ''), [], 0, False
    N = list(re.finditer(r'(?<![\d-])\d{1,5}(?=\s)', P))
    for q, m in enumerate(N):
        n, after = int(m.group(0)), P[m.end():N[q + 1].start() if q + 1 < len(N) else len(P)]
        W = re.match(r'\s*((?:[а-яё-]+\s*){0,6})', after, re.I).group(1).split()
        k = next((i for i, w in enumerate(W[:5]) if NOUN.match(w)), None)
        if k is None:
            k = next((i for i, w in enumerate(W[:2]) if KIND.match(w)), None)
        if k is None or n < 2:
            continue
        gap, prev = P[end:m.start()], re.findall(r'[а-яё]+', P[:m.start()].lower())[-1:]
        d = DOWN.search(P)
        ok = prev != ['из'] and (bool(DOWN.search(gap)) or was and re.fullmatch(r'(\s|,|и|ещё|почти|около|более|больше|свыше|примерно)*', gap) is not None)
        if d and not ok and m.start() > d.start():
            return []                    # «сбила 20 из 36 ракет и 200 дронов» — непонятно, что сбито, а что летело: не гадаем
        lab = ' '.join(noun(w, n) for w in W[:k + 1])
        pre = pre_of(P[:m.start()])
        R.append((m.group(0), lab + (' сбили' if ok else ''), 'missile' if re.match(r'ракет|баллист|крылат|авиабомб', W[k], re.I) else 'drone', pre, ok))
        end, was = m.end() + [x.end() for x in re.finditer(r'[а-яё-]+', after, re.I)][k], ok
    return R[:4]


def rows_of(f):
    """Строки сводки удара: из фразы, а если там одна — вместе с предыдущей. Меньше двух — сводка не нужна."""
    if f['kind'] != 'number':
        return [], ''
    if f.get('rows'):
        return f['rows'], str(f.get('phrase') or '')
    a, one = attack(f.get('phrase')), lambda t, r: t[re.search(r'(?<!\d)' + r[0][0][:3] + r'(?=\d* )', t).start():]      # с первого числа  # noqa: E731
    if len(a) >= 2:
        return a, one(f['phrase'], a)
    b = attack(f.get('before')) if a else []
    return (b + a, one(f['before'], b) + ' ' + f['phrase']) if b and len(b) + len(a) <= 4 else ([], '')


def rockets(P):
    P = re.sub(r'(\d) (\d{3})', r'\1\2', P or '')
    m = re.search(r'(?:(почти|около|более|больше|свыше|до|примерно)\s+)?(?<![\d-])(\d{1,4})\s+((?:[а-яё-]+\s+){0,3}?)(ракет\w*|дрон\w*|беспилотник\w*|шахед\w*|бпла)', P, re.I)
    if not m:
        return None
    pre = pre_of(m.group(1) or '')
    return int(m.group(2)), 'missile' if m.group(4).lower().startswith('ракет') else 'drone', (m.group(3) + m.group(4)).strip(), pre, m.group(2)


def kick_of(f):
    """Рубрика над числом — только своя у вставки. Место сюжета сюда не берём: «4200 детей» с начала войны — это не «Винница»."""
    return str(f.get('kicker') or '').strip()[:22] or None


def scene(f, said, top=None):
    """Данные вставки и слова → (имя сцены, что рисовать, какие моменты на какие секунды, с какой секунды сцены начать). None — оставить карточку."""
    if f.get('spec'):
        import spec
        return spec.scene(f['spec'], said, kick_of(f))
    if f['kind'] == 'quote':
        return quote_(f, said, top)
    if rows_of(f)[0]:
        return tally_(f, said, top)
    fly = flying(f)
    if fly:
        n, ic, cap, pre, raw = fly
        w = way(f)
        c = (f['place'].split(',')[0], float(f['lon']), float(f['lat']), str(f.get('cc') or 'UA')) if f['kind'] == 'map' and f.get('lat') and f.get('place') else w[1] if w else city_said(f)
        if c and 1 < n <= 40:
            return missiles_(f, said, c, n, ic, cap, pre, raw, [w[0][1:3]] if w and w[1][0].lower()[:4] == c[0].lower()[:4] else None)
        if 1 < n <= 60:
            return count_(f, said, n, ic, cap, pre, raw)
    if f['kind'] == 'map':
        return map_(f, said)
    return gap_(f, said) or number_(f, said)


def tidy(t, n=64):
    t = re.sub(r'\s+', ' ', str(t or '')).strip(' .,;:—–-')
    return t if len(t) <= n else t[:n].rsplit(' ', 1)[0].rstrip(' ,;:—–-') + '…'


def at_num(said, raw, lo=.9):
    """Секунда, когда число договорили."""
    k = said.num(raw)
    return max(lo, said.W[k[1]][1] - .06) if k else None


def missiles_(f, said, c, n, ic, cap, pre, raw, orig=None):
    down = shot_down(f.get('phrase') or '', n) or shot_down(f.get('before') or '', n)
    k, w = said.num(raw), said.W
    a = w[k[0]][0] - .12 if k else (lambda i: w[i][0] if i is not None else None)(said.rx(FIRE))
    d = said.rx(DOWN) if down else None
    h = said.rx(HIT, (d if d is not None else k[1] if k else 0) + 1)
    t0 = max(.55, a if a is not None else .9)
    fly = max(1.7, min(4.2, (w[d][0] - t0) / .60 if d is not None and w[d][0] > t0 else (w[h][0] - t0) if h is not None and w[h][0] > t0 else 2.1))      # летят столько, сколько он до «сбили» говорит

    def pins(j):
        B, P = j.beats, []
        if a is not None:
            P += [(B['launch'], t0), (B['all'], t0 + .85)]
        if d is not None:
            P += [(B['down'], w[d][0]), (B['downed'], w[d][0] + .9)]
        if h is not None and 'hit' in B:
            P += [(B['hit'], w[h][0] + .05)]
        return P
    return 'missiles', 3.4 + fly + 1.0, lambda j: _m().missiles(j, (c[1], c[2]), c[0], n, down, c[3] or 'UA', cap=tidy(cap), kick=kick_of(f), ic=ic, seq=True, pre=pre, origins=orig, fly=fly, py=.60), pins, 0.


def tally_(f, said, top=None):
    R, _ = rows_of(f)
    n, T, frm = number(f.get('number')), [], 0
    for i, (raw, lab, ic, pre, ok) in enumerate(R):
        k = said.num(raw, frm)
        t = max(.35, said.W[k[0]][0] - .05) if k else (T[-1][0] + .9 if T else .5)
        if k:
            frm = k[1] + 1
        own = n and n['raw'].replace(' ', '') == raw and not ok and any(p.search(str(f.get('label') or '')) for _, p in WEAP)      # у этой цифры подпись уже есть
        T.append((max(t, T[-1][0] + .35) if T else t, int(raw), tidy(f['label'], 48) if own else lab, ic, pre, ok))
    return 'tally', said.L + .5, lambda j: _p().tally(j, T, kick_of(f), top=top), lambda j: [], 0.


def count_(f, said, n, ic, cap, pre, raw):
    e = at_num(said, raw)
    return 'count', 5.2, lambda j: _p().count(j, n, ic, tidy(cap), kick_of(f), pre=pre), lambda j: [(j.beat(), e)] if e else [], 0.


def map_(f, said):
    from lib import data
    try:
        lat, lon = float(f['lat']), float(f['lon'])
    except (KeyError, TypeError, ValueError):
        return None
    a2, city = str(f.get('cc') or '').upper(), str(f.get('place') or '').split(',')[0].strip()
    from lib import META
    if not city or a2 not in META:
        return None
    w = way(f)
    if f.get('from_lat') and f.get('from_lon') and f.get('from_place'):
        A, na = (float(f['from_lon']), float(f['from_lat'])), str(f['from_place']).split(',')[0].strip()
    elif w and any(x[0].lower()[:4] == city.lower()[:4] for x in w):
        (na, *A), (city, lon, lat) = w[0][:3], w[1][:3]
    else:
        A = None
    if A:
        A = (float(A[0]), float(A[1]))
        ia, ib = said.name(na), said.name(city)
        return 'route', 6.2, lambda j: _m().route(j, A, (lon, lat), na, city, 'по прямой', kick=kick_of(f)), \
            lambda j: ([(.45, said.W[ia][0])] if ia is not None else []) + ([(3.2, said.W[ib][0] + .1)] if ib is not None else []), 0.
    reg = str(f.get('region') or '').strip()
    R = [r['n'] for r in data('admin1') if r['a2'] == a2 and reg and r['n'].lower()[:7] == reg.lower()[:7]]
    reg = R[0] if len(R) == 1 and city.lower()[:4] != reg.lower()[:4] else None
    land = next((c['n'] for c in data('countries') if c['a2'] == a2), None) or str(f.get('country') or '')
    small = reg if a2 in ('UA', 'RU') else land if land and city.lower()[:4] != land.lower()[:4] else None      # под именем: область у своих мест, страна — у остальных
    i, r, c = said.name(city), said.name(reg) if reg else None, said.name(land)
    t = said.W[i][0] + .12 if i is not None else min(2.3, said.L * .45)
    start = max(0., min(1.3, 3.35 - max(1.15, t) * 1.7))      # место названо сразу — начинаем уже над страной

    def pins(j):
        B, P = j.beats, []
        if c is not None and (i is None or c < i):
            P.append((B['land'], said.W[c][0]))
        if r is not None and 'reg' in B and (i is None or r < i):
            P.append((B['reg'], said.W[r][0]))
        return P + [(B['city'], max(1.1, t))]
    return 'flyto', 5.6, lambda j: _m().flyto(j, lon, lat, city, a2, reg, land or None, small=small), pins, start


def gap_(f, said):
    """«277 км — от границы»: карта удара с линейкой до границы (28.12). Только если место удара известно, а расстояние по карте сходится со сказанным (5 %)."""
    n = number(f.get('number'))
    if f.get('plain') or not n or not re.match(r'(км|километр)', n['unit'] or '') or 'границ' not in (str(f.get('label')) + ' ' + str(f.get('phrase'))).lower():
        return None
    for name, lon, lat, cc in f.get('spots') or []:
        other = {'RU': 'UA', 'UA': 'RU'}.get(cc)
        if other and abs(_m().gap((lon, lat), other)[1] - n['v']) <= max(6, n['v'] * .05):
            e = at_num(said, n['raw'])
            return 'strike', 5.6, lambda j: _m().strike(j, (lon, lat), name, cc, other=other, kick=kick_of(f) or 'Расстояние удара', cap='от границы с ' + ('Украиной' if other == 'UA' else 'Россией'),
                                                        say=round(n['v'])), lambda j: [(2.85, max(1.9, e))] if e else [], 0.
    return None


def number_(f, said):
    n = number(f.get('number'))
    if not n:
        return None
    lab, e, pre = tidy(f.get('label') or f.get('sub')), at_num(said, n['raw']), n['pre']
    if not lab:
        return None
    one = lambda j: [(j.beat(), e)] if e else []  # noqa: E731
    if n['cur'] and not n['plus'] and not n['unit'] and n['v'] < 100000:
        uah = n['cur'] == '₴'                                        # «5 млрд грн», а не «5 ₴ млрд» (28.12)
        big, unit = len(n['raw']) + (4 if n['scale'] else 0) + (3 if uah else 0), ' '.join(x for x in (n['scale'], 'грн' if uah else None) if x) or None
        return 'money', 5.2, lambda j: (_p().money(j, n['v'], '' if uah else n['cur'], unit, lab, dec=n['dec'], kick=kick_of(f), before=not uah, pre=pre), j.f('sc', min(1., 7.6 / max(1, big)))), one, 0.
    if n['cur']:
        return None
    if n['pct'] and 0 < n['v'] <= 100 and not n['plus'] and not pre:
        return 'percent', 5.0, lambda j: _p().percent(j, n['v'], lab, [], kick_of(f), None, dec=n['dec']), one, 0.
    ic = icon_of(lab, n['unit'])
    whole = not (n['dec'] or n['scale'] or n['pct'] or n['plus'])
    if whole and ic and 1 < n['v'] <= 60 and not (ic == 'man' and SAD.search(lab)):
        return 'count', 5.2, lambda j: _p().count(j, int(n['v']), ic, tidy(((n['unit'] or '') + ' ' + lab).strip()), kick_of(f), pre=pre), one, 0.
    unit = ' '.join(x for x in (n['scale'], n['unit']) if x) or None
    if unit and len(unit) > 12:
        return None
    return 'number', 4.8, lambda j: _p().number(j, n['v'], lab, kick_of(f), pre=pre, unit=unit, suf='%' if n['pct'] else '+' if n['plus'] else '', dec=n['dec']), one, 0.


def quote_(f, said, top=None):
    import ear as ME
    q = re.sub(r'\s+', ' ', str(f.get('quote') or '')).strip(' «»"“”')
    n = len(q.split())
    if not 2 <= n <= 60:
        return None
    who, _, role = str(f.get('label') or f.get('person') or '').partition(',')
    Q = q.split()
    a, ra = ME.tokens_of(Q)
    b, rb = ME.tokens_of([w for _, _, w in said.W])
    M = {}
    for x, y in ME.pair(a, b, free=False) if a and b else []:
        if x >= 0 and y >= 0:
            M.setdefault(ra[x], rb[y])
    ok = len(M) >= 3 and len(M) >= .55 * (max(M) - min(M) + 1)       # сказана вся цитата или её конец — слова до этого уже стоят
    hide = None
    if ok:
        i0, i1 = min(M), max(M)
        hide = (said.W[M[i0]][0] - .02, said.W[M[i1]][1] + .05)

    def pins(j):
        if not ok:
            return []
        P = []
        for i in sorted(M):
            t = said.W[M[i]][0] + .06
            if not P or t > P[-1][1] + .02:
                P.append((j.beats['w'][i][0], t))
        k = max(1, -(-len(P) // 20))
        return P[::k] if P[-1] in P[::k] else P[::k] + [P[-1]]

    def start(j):
        """Кадр начался посреди цитаты — уже сказанные слова стоят сразу."""
        i = min(M) if ok else 0
        return max(0., j.beats['w'][i][0] - .35) if i > 0 else 0.
    return 'quote', None, lambda j: _p().quote(j, q, '', who.strip() or 'Цитата', role.strip(), None, top=None if top == 0 else top or 300), pins, start, hide


def _m():
    import maps
    return maps


def _p():
    import plain
    return plain


# ---------- рисуем ----------
PY = {'count': .565, 'money': .60, 'percent': .44}      # предметы выше, чем в самой сцене: в начале сюжета внизу ещё висит заголовок «Перелёта»


def job(f, words, t0, t1, d, top=None, tail=.5, vert=True):
    """Задание сцены для кадра t0…t1 (секунды ролика) в папке d → (задание, имя, когда субтитры не нужны) или None. vert=False — 16:9, для длинного."""
    import lib
    said = Said(words, t0, t1)
    r = scene(f, said, top if vert else 0)
    if not r:
        return None
    name, dur, draw, pins, start = r[:5]
    out = t1 - t0 + tail
    kinds = {'missiles': 'map', 'flyto': 'map', 'route': 'map', 'strike': 'map', 'number': 'num', 'points': 'map', 'weather': 'map', 'energy': 'map', 'border': 'map'}
    if dur is None:
        q = str(f.get('quote'))
        dur = 1.2 + (max(1.5, min(3.2, len(q.split()) * .15)) if vert else max(1.5, len(q) / 16)) + 1.2
    j = lib.Job(kinds.get(name, name), dur, vert, d)
    if vert:
        j.x0 = 70
        j.f('x0', 70)
        j.f('yt', (top or 300) + 22)
    draw(j)
    if name in PY and vert:
        j.f('py', PY[name])
    if name == 'quote':
        j.ev = []
        j.sound(0, 'whoosh', d=.8, a=300, b=900, p=.5, g=.35)
    if SAD.search(' '.join(str(f.get(k) or '') for k in ('label', 'phrase', 'sub'))) or f.get('strike') and name == 'flyto':
        j.ev = [dict(e, g=round(e.get('g', .3) * .7, 3)) for e in j.ev if e['k'] in ('boom', 'whoosh', 'launch', 'pop')]
    j.pin(out, pins(j), start=start(j) if callable(start) else start, **({'lo': .12, 'hi': 6.} if name == 'quote' else {'lo': .10} if f.get('spec') else {}))
    j.save()
    return j, name, (r[5] if len(r) > 5 else None)


def need(j, name, f):
    """Сколько секунд нужно сцене: всё встало, зритель дочитал — и ещё HOLD. Цитату он читает вместе с голосом; звучит только её конец — добавляем на начало."""
    if name == 'quote':
        end = j.at(j.beats['w'][-1][0]) + .35
        return max(end, min(end + (1.2 if j.W_[0][1] > .01 else .4), (len(str(f.get('quote') or '')) + len(str(f.get('label') or ''))) / RATE)) + HOLD
    import times
    L = [r for r in times.items(j) if not (r['name'] == 'место' and r['text'] in j.ctx)] if getattr(j, 'ctx', None) else None
    return max(times.read(j, L, cps=RATE)[1], j.at(min(j.done(), j.dur)) + getattr(j, 'more', 0) / RATE) + HOLD      # more — буквы, которых в надписях нет: строка документа


def key(d, n):
    h = hashlib.sha1(('сцены 2 %d ' % n).encode())
    import make
    h.update(make.version().encode())
    for x in sorted(os.listdir(d)):
        with open(os.path.join(d, x), 'rb') as f:
            h.update(x.encode() + f.read())
    return h.hexdigest()[:16]


def clip(d, sec, cache, vert=True):
    """Папка задания → (ролик 1080×1920 или 1920×1080 без звука, звук) — из кэша, если уже нарисованы."""
    import make
    import zvuk
    n = int(round(sec * FPS))
    k = key(d, n) + ('' if vert else 'h')
    mp4, wav = os.path.join(cache, 'sc_%s.mp4' % k), os.path.join(cache, 'sc_%s.wav' % k)
    if os.path.isfile(mp4) and os.path.isfile(wav):
        return mp4, wav
    B = make.ready()
    zvuk.scene(d)
    tmp = mp4[:-4] + '.tmp.mp4'
    r = subprocess.Popen([os.path.join(B, 'scenev' if vert else 'scene'), '0', str(n)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env={**os.environ, 'JOB': d, 'GEO': B})
    f = subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '1080x1920' if vert else '1920x1080', '-r', str(FPS), '-i', '-', '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p',
                        '-c:v', 'libx264', '-crf', '14', '-preset', 'ultrafast', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', '-an', '-frames:v', str(n), tmp], stdin=r.stdout, stderr=subprocess.PIPE)
    r.stdout.close()
    r.wait()
    if f.returncode or r.returncode:
        raise RuntimeError('сцена не нарисовалась: ' + (f.stderr or b'').decode('utf-8', 'replace')[-200:])
    os.replace(os.path.join(d, 'sound.wav'), wav)
    os.replace(tmp, mp4)
    return mp4, wav


def whole(f):
    """Что сцена показывает целиком: цитату или «Выпустили 10 ракет. Семь сбили» — если это несколько предложений."""
    if f.get('spec'):
        return ''
    if f['kind'] == 'quote':
        return str(f.get('quote') or '')
    if f['kind'] == 'number':
        return rows_of(f)[1]
    if f['kind'] == 'map' and f.get('before') and not rockets(f.get('phrase')) and rockets(f['before']):
        return f['before'] + ' ' + f['phrase']
    return ''


def tight_match(M, T, V):
    """{номер слова текста: номер слова речи} без случайных краёв: «в» из прошлой фразы — не начало цитаты «В настоящее время…» (28.12). T, V — слова текста и речи."""
    K, eq = sorted(M), lambda a, b: re.sub(r'\W', '', str(a).lower()) == re.sub(r'\W', '', str(b).lower())  # noqa: E731
    while len(K) > 4 and M[K[1]] - M[K[0]] > (K[1] - K[0]) * 2 + 2:
        K.pop(0)
    while len(K) > 4 and M[K[-1]] - M[K[-2]] > (K[-1] - K[-2]) * 2 + 2:
        K.pop()
    M = {k: M[k] for k in K}
    while K and min(M) > 0 and M[min(M)] > 0 and eq(T[min(M) - 1], V[M[min(M)] - 1]):      # само первое слово — вплотную перед найденным
        M[min(M) - 1] = M[min(M)] - 1
    while K and max(M) + 1 < len(T) and M[max(M)] + 1 < len(V) and eq(T[max(M) + 1], V[M[max(M)] + 1]):
        M[max(M) + 1] = M[max(M)] + 1
    return M


def from_start(segs, i, f, words, least=2.0, most=9.0):
    """Цитата из нескольких предложений, сводка: кадр начинался с последних слов. Берём время у ведущего перед ней (один-два его плана) — и слышно,
    и видно её целиком. План ведущего короче least секунд не оставляем: делим поровну или отдаём кадру целиком. → номер кадра после правки."""
    host = lambda k: k >= 0 and not segs[k].get('insert') and abs(float(segs[k]['t1']) - float(segs[k + 1]['t0'])) < .02  # noqa: E731
    s = segs[i]
    if not host(i - 1):
        return i
    import ear as ME
    a0 = i - 2 if host(i - 2) else i - 1                      # откуда можно взять время
    t0, t1, lo = float(s['t0']), float(s['t1']), float(segs[a0]['t0'])
    W = [w for w in words if len(w) >= 3 and max(lo, t1 - most) - .1 <= float(w[0]) < t1]
    T = re.sub(r'[«»"“”]', ' ', whole(f)).split()
    a, ra = ME.tokens_of(T)
    b, rb = ME.tokens_of([w[2] for w in W])
    M = {}
    for x, y in ME.pair(a, b, free=False) if a and b else []:
        if x >= 0 and y >= 0:
            M.setdefault(ra[x], rb[y])
    M = tight_match(M, T, [w[2] for w in W])
    if len(M) < 4 or min(M) > 2 or len(M) < .6 * (max(M) + 1):
        return i
    t = max(float(W[M[min(M)]][0]) - .3, t1 - most, lo + (0 if lo > .01 else least))      # с нуля ролик начинает ведущий
    if t > t0 - .2:
        return i
    q, p, r = segs[a0], segs[i - 1], lambda x: round(x * FPS) / FPS
    if t - float(p['t0']) >= least:                         # хватает прошлого плана
        p['t1'] = s['t0'] = r(t)
    elif a0 < i - 1 and t - lo >= 2 * least:                # два плана ведущего — поровну
        q['t1'] = p['t0'] = r((lo + t) / 2)
        p['t1'] = s['t0'] = r(t)
    elif a0 < i - 1 and t - lo >= least:                    # второй план не помещается — остаётся один
        q['t1'] = s['t0'] = r(t)
        segs.pop(i - 1)
        i -= 1
    elif a0 < i - 1:
        q['t1'] = s['t0'] = r(lo + least)
        segs.pop(i - 1)
        i -= 1
    elif float(p['t0']) + least < t0 - .2:
        p['t1'] = s['t0'] = r(float(p['t0']) + least)
    return i


def right_len(segs, i, want, edges, least=2.0, longest=4.9):
    """Кадр сцены — столько, сколько ей нужно (28.12): мало — продлеваем за счёт ведущего после неё, не вышло — начинаем раньше; прочитали, а она стоит ещё
    дольше SLOW — ведущий возвращается раньше. Границы сюжетов (edges) не двигаем: там «Перелёт». → изменилось ли."""
    r = lambda x: round(x * FPS) / FPS  # noqa: E731
    s = segs[i]
    host = lambda k: 0 <= k < len(segs) and not segs[k].get('insert')  # noqa: E731
    edge = lambda t: any(abs(t - e) < .12 for e in edges)  # noqa: E731
    size = lambda k: float(segs[k]['t1']) - float(segs[k]['t0'])  # noqa: E731
    more, was = want - size(i), size(i)
    if more > .06:
        if host(i + 1) and not edge(float(s['t1'])):
            x = min(more, size(i + 1) - least)
            if x > .03:
                s['t1'] = segs[i + 1]['t0'] = r(float(s['t1']) + x)
        more = want - size(i)
        if more > .15 and host(i - 1) and not edge(float(s['t0'])) and float(s['t0']) > .01:
            x = min(more, size(i - 1) - least)
            if x > .03:
                s['t0'] = segs[i - 1]['t1'] = r(float(s['t0']) - x)
    elif more < HOLD - SLOW and host(i + 1) and not edge(float(s['t1'])):
        x = min(-more - .25, was - max(want, 2.4), longest - size(i + 1))
        if x > .3:
            s['t1'] = segs[i + 1]['t0'] = r(float(s['t1']) - x)
    return abs(size(i) - was) > .02


def put(segs, plan, cache, check=None, plates=(), tick=None):
    """Кадры со своими вставками → сцены. segs правит на месте; check(segs) → план годится (лица ведущего хватает). plates — [(с, по, низ плашки)].
    Возвращает (звуки [{t0, wav}], итог)."""
    F, words, t_ = plan.get('facts') or {}, plan.get('words') or [], time.time()
    give(F, {(s.get('insert') or {}).get('marker'): (s.get('insert') or {}).get('path') for s in segs})
    i = 0
    while i < len(segs):
        s = segs[i]
        f = F.get(str((s.get('insert') or {}).get('marker') or ''))
        if f and whole(f) and s.get('layout') in ('card', 'window'):
            was = [(x, x['t0'], x['t1']) for x in segs]
            try:
                i = from_start(segs, i, f, words)
                bad = check and not check(segs)
            except Exception:  # noqa — кадр прежней длины
                bad = True
            if bad:
                segs[:] = [x for x, _, _ in was]
                for x, p, q in was:
                    x['t0'], x['t1'] = p, q
                i = segs.index(s)
        i += 1
    os.makedirs(cache, exist_ok=True)
    jobs, skip, times_ = [], [], []
    edges = [float(x['t0']) for x in plan.get('stories') or [] if x.get('t0') is not None]

    def ours(s):
        """Вставка сцены этого кадра — или None: на месте карты или цифры стоит настоящее фото или видео, оно важнее."""
        x = s.get('insert') or {}
        f = F.get(str(x.get('marker') or ''))
        if not f or s.get('layout') not in ('card', 'window', 'split', 'voice') or x.get('kind') == 'video' and not x.get('own') or x.get('kind') in ('image', 'screenshot') and x.get('source'):
            return None
        return f

    def top_of(a, b):
        return max([int(y) + 24 for p, q, y in plates if p < b - .05 and q > a + .05] or [0]) or None
    with tempfile.TemporaryDirectory(prefix='sc_', dir=cache) as D:
        for i, s in enumerate(segs):     # длина кадра — по сцене: успели прочитать, но и не застыла
            f = ours(s)
            if not f:
                continue
            was = [(x, x['t0'], x['t1']) for x in segs]
            try:
                a, b = float(s['t0']), float(s['t1'])
                r = job(f, words, a, b, os.path.join(D, 'n%03d' % i), top_of(a, b), tail=0.)
                n = need(r[0], r[1], f) if r else 0
                if r and right_len(segs, i, n, edges) and check and not check(segs):
                    raise ValueError('правила кадра')
                if r and r[1] == 'strike' and n > float(s['t1']) - float(s['t0']) + 1.5:      # карту с линейкой не успеть прочитать, а место взять негде — просто число (28.12)
                    f['plain'] = True
                    for x, p, q in was:
                        x['t0'], x['t1'] = p, q
                    r = job(f, words, a, b, os.path.join(D, 'n%03d' % i), top_of(a, b), tail=0.)
                    n = need(r[0], r[1], f) if r else 0
                    if r and right_len(segs, i, n, edges) and check and not check(segs):
                        raise ValueError('правила кадра')
                if r:
                    times_.append([str(s['insert'].get('marker')), r[1], round(b - a, 1), round(n, 1), round(float(s['t1']) - float(s['t0']), 1)])
            except Exception:  # noqa — кадр прежней длины
                for x, p, q in was:
                    x['t0'], x['t1'] = p, q
        for i, s in enumerate(segs):
            mk = str((s.get('insert') or {}).get('marker') or '')
            f = ours(s)
            if not f:
                continue
            a, b = float(s['t0']), float(s['t1'])
            top = top_of(a, b)
            try:
                d = os.path.join(D, '%03d' % i)
                r = job(f, words, a, b, d, top)
                if r and f.get('spec') and need(r[0], r[1], f) > b - a + 1.2:
                    raise ValueError('мало времени: %.1f с' % (b - a))
            except Exception as e:  # noqa — эта вставка остаётся карточкой
                r = None
                skip.append([mk, str(e)[:140]])
            if r:
                jobs.append((i, d, b - a + .5, r[1], r[2]))
            elif not skip or skip[-1][0] != mk:
                skip.append([mk, 'карточка подходит больше'])

        def one(q):
            try:
                x = clip(q[1], q[2], cache)
            except Exception as e:  # noqa
                x = None
                skip.append([segs[q[0]]['insert'].get('marker'), str(e)[:140]])
            tick and tick()
            return x
        with ThreadPoolExecutor(max(1, min(len(jobs) or 1, os.cpu_count() or 2))) as ex:
            R = list(ex.map(one, jobs))
    snd, done = [], []
    for (i, _, _, name, hide), r in zip(jobs, R):
        if not r:
            continue
        s = segs[i]
        old = (dict(s), s.get('insert'))
        s['insert'] = {'path': r[0], 'kind': 'video', 'own': True, 'mute': True, 'ss': 0.0, 'marker': s['insert'].get('marker'), 'scene': name}
        s['layout'] = s['layout'] if s['layout'] == 'window' and name in ('flyto', 'route') else 'card'
        s.pop('window', None)
        if check and not check(segs):          # лица ведущего стало меньше половины — с ведущим в кружке, не помогло — как было
            s['layout'] = 'window'
            if name not in ('flyto', 'route') or not check(segs):
                s.clear()
                s.update(old[0])
                skip.append([str((old[1] or {}).get('marker')), 'не хватает лица ведущего'])
                continue
        if hide:
            s['nosub'] = [round(float(s['t0']) + hide[0], 3), round(float(s['t0']) + hide[1], 3)]
        snd.append({'t0': float(s['t0']), 'wav': r[1], 'len': float(s['t1']) - float(s['t0']), 'scene': name})
        done.append([s['insert']['marker'], name])
    return snd, {'n': len(done), 'scenes': done, 'skip': skip[:12], 'times': times_, 'secs': round(time.time() - t_, 1)}


# ---------- длинный выпуск (16:9) ----------
LONG_MAX = 11.0      # дольше сцена не стоит: зритель хочет видеть ведущего
SHUT = 2.2           # «Перелёт»: через сколько секунд от начала перехода планета раскрывается (hop.T_OPEN)
FREE = ('stinger', 'chapter', 'lower', 'callout')      # поверх ведущего или своя: сцене не мешают


def long_put(edl, script, out, cache, tick=None, look=None):
    """Длинный (28.12, задача 93, переключатель fx_scenes у направления): свои карточки — карта, цифра, цитата — сценами 16:9, моменты на словах ведущего. План
    сборки не меняется: та же вставка, на том же месте, только стоит столько, сколько её читать, и не заходит на следующую. Правит edl['inserts'] на месте.
    → {'n', 'scenes': [[метка, сцена, было секунд, стало]], 'skip'}; не вышла — остаётся карточка. look(задание, имя, вставка) — проба до записи (rehearse):
    ничего не рисуем, только смотрим; вернула строку — сцена не годится."""
    t_ = time.time()
    W = [(float(w['s'] if isinstance(w, dict) else w[0]) / 1000, float(w['e'] if isinstance(w, dict) else w[1]) / 1000, w['w'] if isinstance(w, dict) else w[2]) for w in edl.get('words') or []]
    F, skip, jobs, quiet = give(facts(script), {i.get('marker'): i.get('path') for i in edl.get('inserts') or []}), [], [], {}
    ins = [i for i in edl.get('inserts') or [] if str(i.get('kind') or '') not in FREE or i.get('hop') is not None]
    for c in [i for i in edl.get('inserts') or [] if i.get('kind') == 'callout' and i.get('hop') is None and str(i.get('marker') or '') in F]:
        t = float(c.get('at_ms') or 0)
        if any(float(i.get('at_ms') or 0) <= t < float(i.get('at_ms') or 0) + float(i.get('dur_ms') or 0) - 50 for i in ins if i.get('kind') != 'callout'):
            skip.append([c.get('marker'), 'поверх другой вставки'])          # там выноской и остаётся
        else:
            ins.append(c)
    ins.sort(key=lambda i: float(i.get('at_ms') or 0))
    os.makedirs(cache, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='sl_', dir=cache) as D:
        for n, it in enumerate(ins):
            f = F.get(str(it.get('marker') or ''))
            if not f or not W or str(it.get('kind') or '') not in KINDS + (OWN if f.get('spec') else ('callout',)) + (('screenshot',) if (f.get('spec') or {}).get('t') == 'doc' else ()):
                continue
            a, was = float(it['at_ms']) / 1000, float(it.get('dur_ms') or 5000) / 1000
            end = lambda x: (float(x['at_ms']) / 1000 - x['hop'] + (x.get('hop_len') or 4.07)) if x.get('hop') is not None else (float(x['at_ms']) + float(x.get('dur_ms') or 0)) / 1000  # noqa: E731
            lo = max([end(x) for x in ins[:n]] or [0.])                                        # раньше нельзя: там прошлая вставка
            hi = min([float(x['at_ms']) / 1000 - (x.get('hop') or 0) for x in ins[n + 1:] if float(x['at_ms']) / 1000 > a + .5] or [1e9]) - .1
            shut = max([float(x['at_ms']) / 1000 - x['hop'] + SHUT for x in ins[:n] if x.get('hop') is not None] or [0.])      # тему ещё закрывает планета перехода: сцена начинается, когда она раскроется
            if it.get('kind') == 'callout' and a < lo:             # прошлая сцена стала длиннее — выноска ждёт её конца
                a = lo + .05
            if a < shut:
                a, was = shut, max(2.5, was - (shut - a))
            try:
                if f['kind'] == 'quote' or f['kind'] == 'number' and rows_of(f)[0]:              # цитату и сводку — с первого слова
                    import ear as ME
                    V = [w for w in W if a - 9 < w[0] < a + 12]
                    T = re.sub(r'[«»"“”]', ' ', whole(f)).split()
                    x, rx = ME.tokens_of(T)
                    y, ry = ME.tokens_of([w[2] for w in V])
                    M = {}
                    for p, q in ME.pair(x, y, free=False) if x and y else []:
                        if p >= 0 and q >= 0:
                            M.setdefault(rx[p], ry[q])
                    M = tight_match(M, T, [w[2] for w in V])
                    if len(M) >= 4 and min(M) <= 2:
                        a = max(lo + .1, V[M[min(M)]][0] - .35)
                        was = max(was, V[M[max(M)]][1] - a)
                        if f['kind'] == 'quote':
                            quiet[n] = [int(V[M[min(M)]][0] * 1000), int(V[M[max(M)]][1] * 1000)]
                if f.get('spec'):                    # хроника, схема, опрос: от первого названного до последнего
                    import spec
                    q = spec.span(f['spec'], [w for w in W if a - 9 < w[0] < a + LONG_MAX])
                    if q:
                        a = max(lo + .1, shut, min(a, q[0] - .35))
                        was = max(was, q[1] + .6 - a)
                a = round(a * FPS) / FPS
                sec = min(LONG_MAX, max(2.5, min(was, hi - a)))
                for _ in range(3):
                    r = job(f, W, a, a + sec, os.path.join(D, '%03d' % n), None, tail=.1, vert=False)
                    want = need(r[0], r[1], f) if r else 0
                    new = min(LONG_MAX, hi - a, max(want, min(sec, want + SLOW - HOLD)))
                    if not r or abs(new - sec) < .06:
                        break
                    sec = new
                if not r:
                    skip.append([it.get('marker'), 'карточка подходит больше'])
                    continue
                if sec < max(2.2, want - 1.0):       # следующая вставка слишком близко — не успеть прочитать: карточка проще
                    skip.append([it.get('marker'), 'мало времени: %.1f из %.1f с' % (sec, want)])
                    continue
                bad = look(r[0], r[1], it) if look else None
                if bad:
                    raise ValueError(bad)
                jobs.append((it, os.path.join(D, '%03d' % n), a, round(sec * FPS) / FPS, r[1], round(float(it.get('dur_ms') or 0) / 1000, 1), quiet.get(n)))
            except Exception as e:  # noqa — эта вставка остаётся карточкой
                skip.append([it.get('marker'), str(e)[:140]])

        def one(q):
            try:
                r = clip(q[1], q[3] + .1, cache, vert=False)
            except Exception as e:  # noqa
                skip.append([q[0].get('marker'), str(e)[:140]])
                return None
            tick and tick()
            return r
        if look:
            return {'n': len(jobs), 'scenes': [[q[0].get('marker'), q[4], q[5], round(q[3], 1)] for q in jobs], 'skip': skip}
        with ThreadPoolExecutor(max(1, min(len(jobs) or 1, os.cpu_count() or 2))) as ex:
            R = list(ex.map(one, jobs))
    done, nosub = [], []
    for (it, _, a, sec, name, was, q), r in zip(jobs, R):
        if not r:
            continue
        p = os.path.join(out, os.path.basename(r[0]))
        try:
            os.path.exists(p) or os.link(r[0], p)
        except OSError:
            shutil.copy(r[0], p)
        it.update(kind='scene', path=p, snd=r[1], at_ms=int(round(a * 1000)), dur_ms=int(round(sec * 1000)), layout='full', badge='', scene=name)
        done.append([it.get('marker'), name, was, round(sec, 1)])
        q and nosub.append(q)      # слова цитаты горят в самой сцене — внизу их второй раз не пишем
    return {'n': len(done), 'scenes': done, 'skip': skip[:20], 'nosub': nosub, 'secs': round(time.time() - t_, 1)}


def outro(out, cache, sec, lines=('Спасибо за просмотр', 'Новости каждый день — без сказок'), btn='Подписаться', nxt=None):
    """«Финал» вместо энд-карты длинного (28.12, шаблон 20): планета, название, кнопка; справа пусто — под конечные заставки
    YouTube (их Алекс ставит сам, поэтому рамок «следующее видео», nxt, нет). → (ролик, звук)."""
    import lib
    os.makedirs(cache, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='so_', dir=cache) as D:
        j = lib.Job('outro', sec, False, os.path.join(D, 'o'))
        _p().outro(j, list(lines), btn, nxt)
        j.save()
        mp4, wav = clip(j.out, sec, cache, vert=False)
    p = os.path.join(out, 'ov_final.mp4')
    os.path.exists(p) and os.remove(p)
    try:
        os.link(mp4, p)
    except OSError:
        shutil.copy(mp4, p)
    return p, wav


# ---------- проба до записи ----------
STAY = {'source_media': 6, 'screenshot': 8, 'post': 9, 'card': 7, 'map': 6, 'quote': 8, 'number': 5, 'callout': 3, 'lower': 4, 'icon': 5}      # сколько обычно стоит вставка


def speech(script):
    """Сценарий вслух, пока записи нет: слова с расчётным временем и метки на них. → ([[с, по, слово]] мс, {метка: мс}, [начало сюжета мс])."""
    W, M, G, t = [], {}, [], 1.0
    for g in script.get('segments') or []:
        G.append(int(t * 1000))
        for w in re.findall(r'\[\d+\]|[^\s\[\]]+', str(g.get('text') or '')):
            m = re.fullmatch(r'\[(\d+)\]', w)
            if m:
                M[m.group(1)] = int(t * 1000)
                continue
            if not re.search(r'\w', w):               # «.» после метки — конец фразы
                if W and w[0] in '.!?…':
                    W[-1][2] += w
                    t += .42
                continue
            d = .10 + .052 * len(w)
            W.append([int(t * 1000), int((t + d) * 1000), w])
            t += d + .045 + (.42 if re.search(r'[.!?…»]$', w) else .14 if w[-1] in ',:;' else 0)
        t += 1.6
    return W, M, G


def rehearse(script, marks, vertical=False, files=None):
    """Встанет ли сцена на этих метках и успеет ли зритель её прочитать — по тексту, до съёмки (28.12, задача 94; спрашивает Студия, scenedir.py).
    files — {метка: файл вставки}: картинки для «Персоны», «Документа» и «Было — стало».
    → {метка: {'ok', 'scene', 'secs'} | {'ok': False, 'why'}}. Ничего не рисует: пара секунд на весь сценарий."""
    import times
    W, M, G = speech(script)
    marks, out = [str(m) for m in marks], {}
    kinds = {str(i.get('marker') or ''): str(i.get('kind') or '') for i in script.get('inserts') or [] if isinstance(i, dict)}

    def crook(j, name, it=None):
        if it is not None and str(it.get('marker')) not in marks:
            return None
        c = times.crooked(j, area=(40, 284, 1040, 1432) if vertical else (40, 50, 1880, 1060), subs=name != 'quote')
        return 'надписи: ' + '; '.join(c[:2]) if c else None
    if vertical:
        F, w = give(facts(script), files), [[a / 1000, b / 1000, x] for a, b, x in W]
        with tempfile.TemporaryDirectory(prefix='sv_') as D:
            for m in marks:
                try:
                    if m not in F or m not in M:
                        raise ValueError('нечего показать')
                    t = max(0., M[m] / 1000 - 2.2)
                    r = job(F[m], w, t, t + 4.9, os.path.join(D, m), 330)
                    if not r:
                        raise ValueError('карточка подходит больше')
                    n = need(r[0], r[1], F[m])
                    bad = crook(r[0], r[1]) or ('не успеть прочитать: %.1f с' % n if n > 6.6 and r[1] != 'quote' else None)
                    if bad:
                        raise ValueError(bad)
                    out[m] = {'ok': True, 'scene': r[1], 'secs': round(n, 1)}
                except Exception as e:  # noqa — эта сцена не годится
                    out[m] = {'ok': False, 'why': str(e)[:160]}
        return out
    I = [{'marker': 'R%d' % k, 'kind': 'stinger', 'at_ms': a - 400, 'dur_ms': 1700, 'hop': .37, 'hop_len': 4.07} for k, a in enumerate(G) if k]
    T = sorted((t, m) for m, t in M.items() if kinds.get(m) and kinds[m] != 'lower')      # вставка стоит не дольше, чем до следующей — как в монтажном плане
    I += [{'marker': m, 'kind': kinds[m], 'at_ms': t, 'dur_ms': max(1500, min(STAY.get(kinds[m], 6) * 1000, T[k + 1][0] - t - 200 if k + 1 < len(T) else 9e9)), 'path': str((files or {}).get(m) or '')} for k, (t, m) in enumerate(T)]
    with tempfile.TemporaryDirectory(prefix='sr_') as D:
        r = long_put({'words': W, 'inserts': I}, script, D, D, look=crook)
    done, why = {str(x[0]): x for x in r['scenes']}, {str(x[0]): x[1] for x in r['skip']}
    for m in marks:
        out[m] = {'ok': True, 'scene': done[m][1], 'secs': done[m][3]} if m in done else {'ok': False, 'why': why.get(m) or 'нечего показать'}
    return out
