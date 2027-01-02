"""places.py — где происходит сюжет (27.12, «Перелёт»): место из заголовка, вставки с картой или первых фраз. Только то, что названо в тексте:
город, область, страна или те, чьё место известно (Кремль — Москва, НАТО — Брюссель). Не нашлось — места нет, показываем всю планету.
find(заголовки, текст, карты, прошлое место) → {'label', 'lon', 'lat', 'cc', 'kind', 'w'} или None. Claude не нужен, расходов нет."""
import json, os, re
from functools import lru_cache

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data')
# окончания: «Киев» → «Киева», «Киевом»; «Киевская», «Киевщины»
END = set('а у ом е ы и ой ою ей ею ю я ь й ов ев ам ям ами ями ах ях о ем ём ём ью ии ия ию ией иям иях'.split()) | {''}
VOW = 'аеиоуыэюяьй'
# города, которых нет в общей базе или там стоит тёзка: место, долгота, широта, страна
CITY = """Покровск 37.18 48.28 UA|Орехов 35.785 47.567 UA|Гуляйполе 36.26 47.66 UA|Часов Яр 37.83 48.59 UA|Торецк 37.85 48.39 UA|Волчанск 36.94 50.29 UA|Мирноград 37.26 48.30 UA|Авдеевка 37.75 48.14 UA|Угледар 37.25 47.78 UA|Лиман 37.80 48.99 UA|Северск 38.10 48.87 UA|Константиновка 37.71 48.53 UA|Дружковка 37.53 48.62 UA|Славянск 37.61 48.85 UA|Краматорск 37.53 48.72 UA|Бахмут 38.00 48.59 UA|Соледар 38.09 48.68 UA|Энергодар 34.66 47.50 UA|Никополь 34.39 47.57 UA|Марганец 34.63 47.65 UA|Токмак 35.71 47.25 UA|Геническ 34.80 46.17 UA|Каховка 33.48 46.81 UA|Очаков 31.55 46.61 UA|Чернобыль 30.22 51.27 UA|Славутич 30.75 51.52 UA|Шостка 33.48 51.86 UA|Конотоп 33.20 51.24 UA|Купянск 37.61 49.71 UA|Изюм 37.25 49.21 UA|Донецк 37.80 48.00 UA|Луганск 39.31 48.57 UA|Мариуполь 37.55 47.10 UA|Мелитополь 35.37 46.85 UA|Бердянск 36.79 46.76 UA|Павлоград 35.87 48.53 UA|Кривой Рог 33.39 47.91 UA|Белая Церковь 30.12 49.80 UA|Днепр 35.04 48.46 UA|Запорожье 35.14 47.84 UA|Киев 30.523 50.45 UA|Харьков 36.23 49.99 UA|Одесса 30.73 46.48 UA|Львов 24.03 49.84 UA|Сумы 34.80 50.91 UA|Чернигов 31.29 51.50 UA|Полтава 34.55 49.59 UA|Черкассы 32.06 49.44 UA|Винница 28.47 49.23 UA|Житомир 28.66 50.25 UA|Ровно 26.25 50.62 UA|Луцк 25.33 50.75 UA|Тернополь 25.59 49.55 UA|Хмельницкий 26.99 49.42 UA|Черновцы 25.94 48.29 UA|Ивано-Франковск 24.71 48.92 UA|Ужгород 22.29 48.62 UA|Кропивницкий 32.26 48.51 UA|Николаев 31.99 46.97 UA|Херсон 32.62 46.64 UA|Измаил 28.84 45.35 UA|Симферополь 34.10 44.95 UA|Севастополь 33.52 44.62 UA|Керчь 36.47 45.36 UA|Джанкой 34.39 45.71 UA|Белгород 36.59 50.60 RU|Курск 36.19 51.73 RU|Брянск 34.36 53.24 RU|Суджа 35.27 51.19 RU|Энгельс 46.12 51.50 RU|Саратов 46.03 51.53 RU|Таганрог 38.90 47.24 RU|Новороссийск 37.77 44.72 RU|Туапсе 39.07 44.10 RU|Усть-Луга 28.42 59.67 RU|Ростов 39.70 47.24 RU|Ростов-на-Дону 39.70 47.24 RU|Санкт-Петербург 30.32 59.94 RU|Петербург 30.32 59.94 RU|Москва 37.614 55.754 RU|Нью-Йорк -73.996 40.722 US|Вашингтон -77.011 38.901 US|Газа 34.46 31.50 PS|Иерусалим 35.21 31.77 IL|Тель-Авив 34.78 32.08 IL|Страсбург 7.75 48.58 FR|Женева 6.14 46.20 CH|Гаага 4.30 52.08 NL|Мюнхен 11.58 48.14 DE|Стамбул 28.98 41.01 TR|Анкара 32.86 39.93 TR|Гонконг 114.17 22.32 CN|Шанхай 121.47 31.23 CN|Дубай 55.27 25.20 AE|Давос 9.84 46.80 CH|Рамштайн 7.60 49.44 DE|Эр-Рияд 46.72 24.69 SA|Джидда 39.19 21.49 SA"""
# страны, о которых говорят новости: как в тексте, код, метка на экране (пусто — то же слово)
LAND = """Украина UA|Россия RU|США US|Беларусь BY|Белоруссия BY БЕЛАРУСЬ|Польша PL|Германия DE|Франция FR|Великобритания GB|Британия GB|Англия GB|Италия IT|Испания ES|Португалия PT|Бельгия BE|Нидерланды NL|Голландия NL|Дания DK|Норвегия NO|Швеция SE|Финляндия FI|Эстония EE|Латвия LV|Литва LT|Чехия CZ|Словакия SK|Венгрия HU|Румыния RO|Молдова MD|Молдавия MD МОЛДОВА|Болгария BG|Греция GR|Турция TR|Сербия RS|Хорватия HR|Черногория ME|Албания AL|Словения SI|Австрия AT|Швейцария CH|Ирландия IE|Исландия IS|Кипр CY|Грузия GE|Армения AM|Азербайджан AZ|Казахстан KZ|Узбекистан UZ|Киргизия KG|Кыргызстан KG|Таджикистан TJ|Туркменистан TM|Китай CN|Япония JP|Индия IN|Пакистан PK|Иран IR|Ирак IQ|Израиль IL|Сирия SY|Ливан LB|Иордания JO|Египет EG|Египта EG ЕГИПЕТ|Египте EG ЕГИПЕТ|Ливия LY|Судан SD|Йемен YE|Катар QA|ОАЭ AE|Эмираты AE ОАЭ|КНДР KP|Афганистан AF|Канада CA|Мексика MX|Бразилия BR|Аргентина AR|Венесуэла VE|Куба CU|Колумбия CO|Австралия AU|Индонезия ID|Вьетнам VN|Филиппины PH|Тайвань TW|ЮАР ZA|Нигерия NG|Эфиопия ET|Монголия MN"""
# кто или что → где это: начало слова, место на экране, долгота, широта, страна
WHO = """путин|песков|лавров|кремл|госдум|медведев|белоусов|мишустин|фсб|гру|минобороны рф|российск|россиян=МОСКВА 37.614 55.754 RU
зеленск|верховн рад|рад|раде|раду|рады|кабмин|генштаб|всу|сбу|набу|сап|вакс|антикоррупц|корецк|сибиг|сырск|буданов|гур|укрэнерго|дтэк|гривен|гривн|кличко=КИЕВ 30.523 50.45 UA
трамп|бел дом|пентагон|госдеп|конгресс|вэнс|рубио|уиткофф|кушнер|мвф|хегсет=ВАШИНГТОН -77.011 38.901 US
маск|spacex|starlink|tesla|openai|google|apple|nvidia|microsoft|meta=США -98.0 32.5 US
нато|рютте|ес|евросоюз|еврокомисс|еврокоммис|каллас|ляйен|еврособр|евросовет=БРЮССЕЛЬ 4.352 50.847 BE
оон|гутерреш|совбез=НЬЮ-ЙОРК -73.97 40.75 US
юнисеф=НЬЮ-ЙОРК -73.97 40.75 US
макрон=ПАРИЖ 2.35 48.86 FR
мерц|бундестаг|бундесвер=БЕРЛИН 13.40 52.52 DE
стармер=ЛОНДОН -0.12 51.50 GB
лукашенк=МИНСК 27.56 53.90 BY
стубб=ХЕЛЬСИНКИ 24.94 60.17 FI
орбан|мадьяр=БУДАПЕШТ 19.04 47.50 HU
фицо=БРАТИСЛАВА 17.11 48.15 SK
туск|навроцк=ВАРШАВА 21.01 52.23 PL
мелони=РИМ 12.50 41.90 IT
эрдоган=АНКАРА 32.86 39.93 TR
нетаньяху|хамас=ИЗРАИЛЬ 35.21 31.77 IL
цзиньпин=ПЕКИН 116.39 39.90 CN
ким чен=ПХЕНЬЯН 125.75 39.02 KP
моди=НЬЮ-ДЕЛИ 77.21 28.61 IN
мус|гаагск=ГААГА 4.30 52.08 NL
магатэ=ВЕНА 16.37 48.21 AT"""
REGION = """Ленобласть 30.6 59.95 RU|Донбасс 37.9 48.4 UA|Крым 34.2 45.2 UA|Кубань 38.98 45.04 RU|Чечня 45.7 43.3 RU|Дагестан 47.0 42.9 RU|Татарстан 49.1 55.8 RU|Башкирия 55.97 54.74 RU|Закарпатье 22.9 48.4 UA|Балтика 19.5 58.0 -|Чёрное море 34.5 43.3 -|Черное море 34.5 43.3 -|Арктика 40.0 78.0 -|Европа 14.0 50.0 -|Африка 20.0 5.0 -|Ближний Восток 40.0 32.0 -|Гренландия -42.0 70.0 GL|Ближнем Востоке 40.0 32.0 -|Ближнего Востока 40.0 32.0 -|Крымский мост 36.51 45.31 UA|Крымского моста 36.51 45.31 UA|Крымскому мосту 36.51 45.31 UA|Саудовская Аравия 46.7 24.7 SA|Саудовской Аравии 46.7 24.7 SA|Южная Корея 127.0 37.55 KR|Южной Корее 127.0 37.55 KR|Южной Кореи 127.0 37.55 KR|Северная Корея 125.75 39.02 KP|Северной Корее 125.75 39.02 KP|Северной Кореи 125.75 39.02 KP"""
LABEL = {'ЧЕРНОЕ МОРЕ': 'ЧЁРНОЕ МОРЕ', 'БЛИЖНЕМ ВОСТОКЕ': 'БЛИЖНИЙ ВОСТОК', 'БЛИЖНЕГО ВОСТОКА': 'БЛИЖНИЙ ВОСТОК', 'КРЫМСКОГО МОСТА': 'КРЫМСКИЙ МОСТ', 'КРЫМСКОМУ МОСТУ': 'КРЫМСКИЙ МОСТ', 'САУДОВСКОЙ АРАВИИ': 'САУДОВСКАЯ АРАВИЯ',
         'ЮЖНОЙ КОРЕЕ': 'ЮЖНАЯ КОРЕЯ', 'ЮЖНОЙ КОРЕИ': 'ЮЖНАЯ КОРЕЯ', 'СЕВЕРНОЙ КОРЕЕ': 'СЕВЕРНАЯ КОРЕЯ', 'СЕВЕРНОЙ КОРЕИ': 'СЕВЕРНАЯ КОРЕЯ'}
SKIP = {'коротко', 'деньги', 'фронт', 'война', 'мир', 'день'}
ABBR = set('фсб гру всу сбу набу сап вакс гур мвф ес оон мус магатэ нато дтэк юнисеф'.split())      # только большими буквами
LOW = ('гривен', 'гривн', 'антикоррупц', 'российск', 'россиян')                                 # эти — и с маленькой


def _load(n):
    with open(os.path.join(DATA, n + '.json'), encoding='utf-8') as f:
        return json.load(f)


def stem(name):
    """Основа: без последней гласной или мягкого знака — «Запорожье» → «запорожь», «Китай» → «кита»."""
    n = name.lower().replace('ё', 'е'); return n[:-1] if len(n) > 3 and n[-1] in VOW else n


@lru_cache(1)
def book():
    """Справочник: основа первого слова → [(полное имя, вид, метка, долгота, широта, страна)]."""
    B = {}

    def put(name, kind, label, lon, lat, cc):
        w = re.split(r'[\s]+', name)
        B.setdefault(stem(w[0]), []).append((tuple(stem(x) for x in w), kind, label, float(lon), float(lat), cc))
    known = set()
    for r in CITY.split('|'):
        n, lon, lat, cc = r.rsplit(' ', 3); put(n, 'city', n.upper(), lon, lat, cc); known.add(n)
    cap = {}
    for n, lon, lat, pop, c in _load('cities'):
        if n not in known and ((c == 1 and (pop or 0) > 3e5) or (pop or 0) > 1.5e6) and (len(n) > 3 or n == 'Рим'):
            put(n, 'city', n.upper(), lon, lat, ''); known.add(n)
        if c == 1: cap.setdefault((round(lon), round(lat)), (lon, lat))
    C = {}
    for c in _load('countries'):
        C[c['a2']] = (c['lx'], c['ly'])
    pol = {c['a2']: c['p'] for c in _load('countries')}
    for r in LAND.split('|'):
        p = r.split(' ')
        if p[1] in C:
            lon, lat = capital(p[1], pol, cap) or C[p[1]]; put(p[0], 'land', p[2] if len(p) > 2 else p[0].upper(), lon, lat, p[1])
    for a in _load('admin1'):
        if a['a2'] in ('UA', 'RU') and a['n'].endswith('ая область'):
            put(a['n'].split(' ')[0], 'oblast', a['n'].upper(), a['lx'], a['ly'], a['a2'])
    for r in REGION.split('|'):
        n, lon, lat, cc = r.rsplit(' ', 3); put(n, 'region', LABEL.get(n.upper(), n.upper()), lon, lat, '' if cc == '-' else cc)
    return B


def capital(cc, pol, cap):
    """Столица страны: единственная столица внутри её границ; у вытянутых и островных — ближайшая к главному куску."""
    big = max(pol[cc], key=len); xs, ys = [p[0] for p in big], [p[1] for p in big]
    q = [(lon, lat) for lon, lat in cap.values() if min(xs) - .3 <= lon <= max(xs) + .3 and min(ys) - .3 <= lat <= max(ys) + .3]
    q = [c for c in q if any(inside(p, *c) for p in pol[cc])] or []
    return q[0] if q else None


def inside(p, x, y):
    r, j = False, len(p) - 1
    for i in range(len(p)):
        (xi, yi), (xj, yj) = p[i], p[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            r = not r
        j = i
    return r


@lru_cache(1)
def who():
    out = []
    for l in WHO.split('\n'):
        keys, v = l.split('='); n, lon, lat, cc = v.rsplit(' ', 3)
        for k in keys.split('|'):
            out.append((tuple(k.split(' ')), n, float(lon), float(lat), cc))
    return out


def tokens(t):
    return [(m.group(0), m.start()) for m in re.finditer(r"[A-Za-zА-Яа-яЁё][\w’'ʼ-]*", t)]


def is_who(k, w):
    """Слово w — это k (начало имени, учреждения)? «Путина» — да, «путиной» — нет."""
    lw = w.lower().replace('ё', 'е')
    if k in ABBR: return w.isupper() and lw == k
    if k in LOW: return lw.startswith(k)
    if not w[0].isupper() or not lw.startswith(k): return False
    if k == 'маск': return lw[4:] in ('', 'а', 'у', 'ом', 'е')
    return len(k) > 5 or (lw[len(k):] in END and (k != 'рад' or lw != 'рад'))


def scan(text):
    """Все места текста по порядку: [(позиция, вид, метка, lon, lat, cc)]. Имена — только с большой буквы; «Киевская область», «Киевщина» — область."""
    T = tokens(re.sub(r'\[\d+\]', ' ', text or '')); B = book(); out = []; i = 0
    while i < len(T):
        w, pos = T[i]; lw = w.lower().replace('ё', 'е'); hit = None; nx = T[i + 1][0].lower() if i + 1 < len(T) else ''
        m = re.match(r'(.{4,}?)щин(?:а|ы|е|у|ой)$', lw)
        if w[0].isupper() and (nx.startswith('област') or m):
            root = m.group(1) if m else re.sub(r'(ая|ой|ую|ою)$', '', lw)
            r = next((x for v in B.values() for x in v if x[1] == 'oblast' and (x[0][0].startswith(root) if m else re.sub(r'а$', '', x[0][0]) == root)), None)
            if r: hit = (pos, 'region', r[2], r[3], r[4], r[5], 1 if m else 2)
        if hit is None and w[0].isupper() and lw not in SKIP:
            for k in range(len(lw), 2, -1):
                for names, kind, label, lon, lat, cc in B.get(lw[:k], ()):
                    if kind == 'oblast' or lw[k:] not in END or (w.isupper() and len(w) <= 4 and label != w): continue
                    if len(names) > 1 and not (i + len(names) <= len(T) and all(T[i + q][0].lower().replace('ё', 'е').startswith(names[q]) for q in range(1, len(names)))): continue
                    if hit is None or len(names) > hit[6]: hit = (pos, kind, label, lon, lat, cc, len(names))
                if hit: break
        if hit is None:
            for keys, label, lon, lat, cc in who():
                if is_who(keys[0], w) if len(keys) == 1 else (w[0].isupper() and i + len(keys) <= len(T) and all(T[i + q][0].lower().startswith(keys[q]) for q in range(len(keys)))):
                    hit = (pos, 'who', label, lon, lat, cc, len(keys)); break
        if hit: out.append(hit[:6]); i += hit[6]
        else: i += 1
    return out


def country_at(lon, lat):
    return next((c['a2'] for c in _load('countries') if any(inside(p, lon, lat) for p in c['p'])), '')


def find(heads, text='', maps=(), prev=None):
    """heads — заголовки сюжета (короткий первым); maps — [{place, lat, lon, cc}] вставок-карт сюжета; prev — метка прошлого места:
    при равных берём другое, чтобы камера не стояла на месте."""
    cand = []
    W = {'city': 100, 'region': 92, 'land': 82, 'who': 64}
    for hi, h in enumerate(heads):
        t = re.sub(r'«[^»]*»', lambda m: ' ' * len(m.group(0)), str(h or ''))
        for pos, kind, label, lon, lat, cc in scan(t):
            w = W[kind] - 4 * hi - min(9, pos / 12)
            if label in ('УКРАИНА', 'РОССИЯ') : w -= 26 if label == 'УКРАИНА' else 14
            cand.append((w, label, lon, lat, cc, kind))
    M = []
    for m in maps or ():
        try: M.append((str(m.get('place') or '').split(',')[0].strip(), float(m['lon']), float(m['lat']), str(m.get('cc') or '').upper()))
        except (KeyError, TypeError, ValueError): continue
    for p, lon, lat, cc in M[:1]:
        if p: cand.append((70, p.upper()[:22], lon, lat, cc, 'map'))
    if not cand:
        S = re.split(r'(?<=[.!?…])\s+', re.sub(r'\[\d+\]', '', str(text or '')))[:4]; T2 = {'city': 40, 'region': 36, 'land': 30, 'who': 24}
        for si, s in enumerate(S):
            for pos, kind, label, lon, lat, cc in scan(s):
                w = T2[kind] - 7 * si - min(6, pos / 25)
                if label in ('УКРАИНА', 'РОССИЯ'): w -= 14
                cand.append((w, label, lon, lat, cc, kind))
    if not cand: return None
    cand.sort(key=lambda c: -c[0]); best = cand[0]
    if prev and best[1] == prev:
        other = next((c for c in cand if c[1] != prev and c[0] > best[0] - 12), None)
        if other: best = other
    w, label, lon, lat, cc, kind = best
    for p, mlon, mlat, mcc in M:       # страна в заголовке, точное место — на карте сюжета
        if kind in ('land', 'region') and mcc and mcc == cc: lon, lat = mlon, mlat; break
    return {'label': label, 'lon': lon, 'lat': lat, 'cc': cc or country_at(lon, lat), 'kind': kind, 'w': round(w)}


def topics(script):
    """Темы выпуска по порядку: [{'title', 'anchor', 'text' — слова сюжета через пробел, 'kind': 'topic' | 'brief' | 'final', 'place': … или None}]."""
    segs = script.get('segments') or []; norm = lambda t: re.sub(r'[^а-яa-z0-9 ]+', ' ', re.sub(r'\[\d+\]', ' ', str(t or '')).lower().replace('ё', 'е')).split(); T = [' '.join(norm(g.get('text'))) for g in segs]; out, prev = [], None
    heads = [(str(c.get('heading') or ''), str(c.get('anchor') or '')) for c in script.get('chapters') or [] if c.get('anchor')]
    for n, (h, a) in enumerate(heads):
        # сюжет — тот, что начинается со слов якоря: самое длинное совпадение, потом короче (02.01.27: итог начинается как первая новость, «Сегодня в 23:01…»)
        A = norm(a); si = next((i for k in range(len(A), min(3, len(A)) - 1, -1) for i, t in enumerate(T) if A and (t + ' ').startswith(' '.join(A[:k]) + ' ')), -1)
        if si < 0: si = next((i for i, t in enumerate(T) if A and ' '.join(A[:3]) in t), -1)
        g = segs[si] if si >= 0 else {}; mk = set(re.findall(r'\[(\d+)\]', str(g.get('text') or '')))
        kind = 'final' if re.match(r'\s*(итог|главное|что в итоге|вывод)', h, re.I) and n >= len(heads) - 2 else 'brief' if g.get('rubric') == 'brief' or re.match(r'\s*коротко', h, re.I) else 'topic'
        r = None if kind != 'topic' else find([h, g.get('heading')], g.get('text'), [x for x in script.get('inserts') or [] if str(x.get('marker')) in mk and x.get('kind') == 'map'], prev)
        out.append({'title': h or str(g.get('heading') or ''), 'anchor': a, 'text': T[si] if si >= 0 else '', 'kind': kind, 'place': r}); prev = (r or {}).get('label') or prev
    return out


if __name__ == '__main__':       # python3 places.py сценарий.json … — какие места нашлись
    import sys
    for f in sys.argv[1:]:
        with open(f, encoding='utf-8') as fh: s = json.load(fh)
        for t in topics(s.get('script') or s): r = t['place'] or {}; print('%-46s %-6s → %-20s %s %s' % (t['title'], t['kind'], r.get('label'), r.get('cc'), r and (r['kind'], r['w'], round(r['lon'], 1), round(r['lat'], 1))))
        print()
