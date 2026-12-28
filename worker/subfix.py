"""Субтитры по сценарию (23.12, задача 78; переключатель «Субтитры по сценарию», fx_sub_fix; edl.say — тексты сюжетов).

Субтитры делаются из расшифровки речи, а она ошибается в именах, названиях и числах: в выпуске 22.12 на экране было «Зейнсайд пишет» (The Insider),
«Урсула Форделяер» (фон дер Ляйен), «три темспасателей» (37 спасателей), «294 4 депутата», «250 тысяч. 000.». Ведущий читает готовый текст — значит,
правильное написание у нас есть.

Правило: расшифровку сверяем со сценарием. Где слова рядом совпали, а между ними короткая ошибка, которая ЗВУЧИТ как слова сценария, — на экран идёт
написание сценария, время — то же. Сказал по-своему (не похоже по звучанию), мнение своими словами, отсебятина — не трогаем: в субтитрах то, что сказано.
Лишние цифры-двойники расшифровки («294 4», «23:01 :01», «000.») убираем. Нарезку и звук модуль не меняет — только текст на экране."""
import difflib
import re

UNITS = ('ноль один два три четыре пять шесть семь восемь девять десять одиннадцать двенадцать тринадцать четырнадцать пятнадцать шестнадцать '
         'семнадцать восемнадцать девятнадцать').split()
TENS = 'двадцать тридцать сорок пятьдесят шестьдесят семьдесят восемьдесят девяносто'.split()
HUNDREDS = 'сто двести триста четыреста пятьсот шестьсот семьсот восемьсот девятьсот'.split()
LAT = [('sch', 'щ'), ('sh', 'ш'), ('ch', 'ч'), ('th', 'з'), ('ph', 'ф'), ('oo', 'у'), ('ee', 'и'), ('ck', 'к'), ('ey', 'ей'), ('ya', 'я'), ('yu', 'ю')]
LAT1 = dict(zip('abcdefghijklmnopqrstuvwxyz', 'а б к д е ф г х и дж к л м н о п к р с т у в в кс и з'.split()))
NUM = re.compile(r'^(ноль|один|одн|два|две|дву|двух|двое|трое|[чпшс]\w+еро|три|тре|трё|четыр|пят|шест|сем|восем|восьм|девят|десят|сорок|сто|ста|двест|триста|тысяч|миллион|миллиард|млн|млрд|пол)', re.I)


def norm(w):
    return re.sub(r'[^0-9a-zа-яіїєґ]', '', str(w or '').lower().replace('ё', 'е'))


def say_num(n):
    """Число словами (именительный падеж) — чтобы сравнить звучание «37» и «три тем…»."""
    if n < 20:
        return UNITS[n]
    if n < 100:
        return TENS[n // 10 - 2] + (UNITS[n % 10] if n % 10 else '')
    if n < 1000:
        return HUNDREDS[n // 100 - 1] + (say_num(n % 100) if n % 100 else '')
    if n < 1000000:
        return say_num(n // 1000) + 'тысяч' + (say_num(n % 1000) if n % 1000 else '')
    return str(n)


def sound(tokens):
    """Примерное звучание: числа словами, латиница — русскими буквами, безударные о/е сведены к а/и."""
    t = ' '.join(str(x) for x in tokens).lower().replace('ё', 'е')
    t = re.sub(r'\d+', lambda m: say_num(int(m.group(0))) if len(m.group(0)) < 7 else m.group(0), t)
    for a, b in LAT:
        t = t.replace(a, b)
    t = ''.join(LAT1.get(c, c) for c in t)
    t = re.sub(r'[^а-яіїєґ0-9]', '', t)
    return re.sub(r'(.)\1+', r'\1', t.translate(str.maketrans('оеэйъь', 'аииии ')).replace(' ', ''))


def alike(a, b):
    """Насколько похоже звучат две короткие фразы: 0…1."""
    x, y = sound(a), sound(b)
    return difflib.SequenceMatcher(None, x, y, autojunk=False).ratio() if x and y else 0.0


def covered(words, other, need):
    """Каждое длинное слово слышно в другой фразе хотя бы на need: «утром 22-го» вместо «22 числа» не проходит — «утром» он не говорил."""
    y = sound(other)
    for w in words:
        x = sound([w])
        if len(norm(w)) >= 4 and sum(m.size for m in difflib.SequenceMatcher(None, x, y, autojunk=False).get_matching_blocks()) < need * len(x):
            return False
    return True


def tokens(say):
    """Слова сценария без меток [n]; тире и кавычки сами по себе — не слова: прилипают к соседнему."""
    out = []
    for text in say or []:
        for w in re.sub(r'\[\d+\]', ' ', str(text or '')).split():
            if norm(w):
                out.append(w)
            elif out and w in ('—', '–', '-'):
                out[-1] += ' —'
    return out


def twin(extra, near):
    """Лишний токен расшифровки — хвост или начало соседнего числа: «294 4», «23:01 :01», «1 1702»."""
    e, n = re.sub(r'\D', '', extra), re.sub(r'\D', '', near)
    if not e or re.search(r'[^\d:.,\s]', extra):
        return False
    return len(e) < len(n) and (n.endswith(e) or n.startswith(e))


def _spread(new, a, b):
    """Слова new на отрезок времени a…b — по длине слов."""
    total = float(sum(len(w) + 1 for w in new)) or 1.0
    out, t = [], float(a)
    for w in new:
        d = (b - a) * (len(w) + 1) / total
        out.append([int(round(t)), int(round(t + d)), w])
        t += d
    out[-1][1] = b
    return out


# обрывок: ведущий начал слово и начал заново — «Ф… Финляндия», «П… Президент», «спе… спецподразделения» (25.12, задача 86: 5–10 мест на выпуск)
CONS = set('бгджзлмнпртфхцчшщ')       # «в», «к», «с» и гласные — ещё и обычные слова: их убираем, только если в сценарии на этом месте их нет
SHORT = set('без бы был вам вас все всё вы где год да для до его ее её ей если еще ещё ею же за из или им их как кто ли лет мне мой мы на над нам нас не нет ни но ну об '
            'он она они от ото по под при про раз сам со так там то тут ты уж уже чем что эта это эту'.split())


MONTH = re.compile(r'(январ|феврал|март|апрел|ма[йя]$|июн|июл|август|сентябр|октябр|ноябр|декабр)')


def torn(a, b):
    """Насколько похоже на обрывок следующего слова: 2 — точно (одинокая согласная, не слово), 1 — может быть и обычным словом, 0 — нет."""
    x, y = norm(a), norm(b)
    if not 1 <= len(x) <= 3 or re.search(r'\d', x + y) or len(y) < len(x) + 2 or not y.startswith(x):
        return 0
    return 2 if x in CONS or (len(x) > 1 and x not in SHORT) else 1


def clean(ws, say):
    """Мусор расшифровки, который видно без сверки по местам (25.12, задача 86; пять-десять мест на выпуск): «465 4 6 5 дроны», «Один дин из командиров»,
    «Ну, [пауза] Ну, знаете», «И [пауза] Итак», «1ринадц:д2дцати 13:20», «на украинские украинские позиции». Время лишнего слова — соседнему."""
    b = [norm(t) for t in tokens(say)]
    pairs, vocab, out, n, i = set(zip(b, b[1:])), set(b), [], 0, 0
    ws = [list(w) for w in ws]
    digits = lambda t: re.sub(r'\D', '', t)  # noqa: E731
    while i < len(ws):
        s, e, t = ws[i]
        x, nxt = norm(t), ws[i + 1] if i + 1 < len(ws) else None
        y = norm(nxt[2]) if nxt else ''
        gap = nxt[0] - e if nxt else 0
        k = i                                    # цифры по одной вслед за тем же числом: «465 4 6 5», «3-5-10-20 3 5, 10, 20»
        while k < len(ws) and re.fullmatch(r'\d{1,3}[.,]?', ws[k][2]):
            k += 1
        if out and k - i >= 2:
            while k - i >= 2 and digits(out[-1][2]) != ''.join(digits(w[2]) for w in ws[i:k]):
                k -= 1
            if k - i >= 2:
                out[-1][1] = max(out[-1][1], ws[k - 1][1])
                n, i = n + 1, k
                continue
        if '-' not in t and out and (re.search(r'\d[^\W\d_]{2,}.*\d', t) or re.search(r'\d[а-яё]+\d', t) and x not in vocab):       # «1ринадц:д2дцати», «0л0н» — каша из цифр и букв
            q = digits(out[-1][2])
            if len(out) > 1 and re.fullmatch(r'\d{1,2}', out[-1][2]) and any(len(q) < len(digits(w[2])) and digits(w[2]).endswith(q) for w in out[-4:-1]) and (norm(out[-2][2]), q) not in pairs:
                e = max(e, out.pop()[1])                                                      # «22 млн 2 0л0н евро» — вместе с обрывком числа перед ней (28.12)
                n += 1
            out[-1][1], n, i = max(out[-1][1], e), n + 1, i + 1
            continue
        d, p = digits(t), digits(out[-1][2]) if out else ''
        if (d and len(d) < len(p) and p.endswith(d) and re.fullmatch(r'\d+(?:[.,]\d+)?%?[.,]?', t) and s - out[-1][1] <= 700 and (norm(out[-1][2]), x) not in pairs and not MONTH.match(y) and
                (re.search(r'\d$', out[-1][2]) or '%' in t and '%' in out[-1][2])):            # хвост того же числа отдельным словом: «277 7 км», «8,51%, 1%. бизнесмен» (28.12)
            out[-1][1], n, i = max(out[-1][1], e), n + 1, i + 1
            continue
        twice = bool(x) and x == y and (x, y) not in pairs and (
            x.isdigit() or len(x) == 1 or gap >= 250 or
            len(x) >= 4 and out and (norm(out[-1][2]), x) in pairs and not any(p == x and alike([p], [q]) >= .75 for p, q in pairs))   # «не защищает, защищают ПВО» — не двойник
        # одна буква, пауза и слово на неё же с заглавной: «И… Итак», «О… Обломки». «В Вашингтоне» — без паузы или есть в сценарии — не трогаем
        start = (len(x) == 1 and x.isalpha() and len(y) >= 3 and y[0] == x and gap >= 250 and (x, y) not in pairs and re.fullmatch(r'\w', t.strip('«"„(')) and
                 t.strip('«"„(').isupper() and nxt[2].strip('«"„(')[:1].isupper())
        if twice or start:
            if nxt[0] - s <= 1500:
                nxt[0] = s
            n, i = n + 1, i + 1
            continue
        if out and 2 <= len(x) <= 4 and x.isalpha() and x not in SHORT and x not in vocab and s - out[-1][1] <= 120:      # «Один дин» — хвост прошлого слова
            p = norm(out[-1][2])
            if p.endswith(x) and len(p) > len(x):
                out[-1][1], n, i = max(out[-1][1], e), n + 1, i + 1
                continue
        out.append(ws[i])
        i += 1
    return out, n


def both(old, new):
    """Одно слово двумя расшифровками подряд: «ХА-101. Хасту-1.» вместо «Х-101», «вX. Икса:» вместо «X:»."""
    return any(alike(old[:m], new) >= .6 and alike(old[m:], new) >= .6 for m in range(1, len(old)))


PAIRS = re.compile(r'(нов\w* год|бел\w* дом|красн\w* площад|северн\w* поток|(ч[её]рн|азовск|балтийск|каспийск|средиземн)\w* мор)', re.I)   # с заглавной только первое слово


def polish(ws, say):
    """Мелочи расшифровки: «Инициаторы— это» → «Инициаторы — это»; «это Перелом» → «это перелом» — когда это слово в тексте выпуска или чаще в самой
    речи пишется со строчной, а посреди фразы с заглавной в тексте не стоит. Имена, «Новым годом», «Белого дома», «Минобороны», РФ и ПВО не трогаем."""
    core = lambda t: re.sub(r'^\W+|\W+$', '', t)  # noqa: E731
    ends = lambda t: bool(re.search(r'[.!?…:]\W*$', t))  # noqa: E731
    low, names, more, prev = set(), set(), {}, '.'
    for t in [t for x in say or [] for t in tokens([x]) + ['.']]:
        c = core(t)
        if c[:1].islower():
            low.add(c)
        elif c[:1].isupper() and not ends(prev) and t[:1] not in '«"(':
            names.add(c.lower()[:4])
        prev = t
    prev = '.'
    for _a, _b, t in ws:                            # в речи: слово чаще со строчной, чем с заглавной посреди фразы
        c = core(t)
        more[c.lower()] = more.get(c.lower(), 0) + (1 if c[:1].islower() else -1 if c[:1].isupper() and not ends(prev) else 0)
        prev = t
    out = []
    for i, (a, b, t) in enumerate(ws):
        t, c = re.sub(r'(?<=[^\W_])[—–]$', ' —', t), core(t)
        w, after = c.lower(), ws[i + 1][2] if i + 1 < len(ws) else ''
        if (i and c[:1].isupper() and c[1:] == c[1:].lower() and t[:1] == c[:1] and not ends(ws[i - 1][2]) and (w in low or more.get(w, 0) >= 0 and len(w) > 1 and any(
                core(x[2]) == w for x in ws)) and w[:4] not in names and not PAIRS.match(c + ' ' + core(after)) and not (core(after)[:1].isupper() and t[-1:].isalpha())):
            t = t[:1].lower() + t[1:]
        out.append([a, b, t])
    return out


OUTLETS = [(r'ки[еи]?в$', r'индепендент', ('Kyiv', 'Independent')), (r'фин[ае]нс|файн[еэ]н', r'тайм', ('Financial', 'Times'))]


def outlets(ws):
    """Издание, которое сценарий или расшифровка пишет русскими буквами («пишет киев индепендент», «Финанс Тайм»), на экране — как оно называется."""
    out = [list(w) for w in ws]
    for x, y in zip(out, out[1:]):
        full = next((v for a, z, v in OUTLETS if re.match(a, norm(x[2])) and re.match(z, norm(y[2]))), None)
        if full:
            for w, name in zip((x, y), full):
                m = re.match(r'^(\W*)[\w-]+(.*)$', w[2], re.S)
                w[2] = m.group(1) + name + m.group(2)
    return out


ONE = set('аивскоуябж')      # слова из одной буквы
CYR = str.maketrans('abcehkmoptxy', 'авсенкмортху')


def stutter(ws, say=()):
    """Запинка перед словом: «Ф Финляндия», «П Президент», «И Итак», «А А» — на экране её нет (голос не трогаем). То же с началом фразы заново:
    «говорит: настоящее… «В настоящее время» — если в сценарии стоит «в настоящее», а такого повтора нет («день в день» остаётся). → (слова, сколько)"""
    core = lambda t: re.sub(r'^\W+|\W+$', '', t).lower().translate(CYR)  # noqa: E731
    S = [norm(t) for t in tokens(say or [])]
    two, three = set(zip(S, S[1:])), set(zip(S, S[1:], S[2:]))
    out, n, start = [], 0, None
    for i, (a, b, t) in enumerate(ws):
        c, x = core(t), core(ws[i + 1][2]) if i + 1 < len(ws) else ''
        gap = ws[i + 1][0] - b if i + 1 < len(ws) else 9e9
        # «О Обломки» — тоже запинка: перед «о» говорят «об»
        one = len(c) == 1 and c.isalpha() and x[:1] == c and (c not in ONE or c == 'о' or x == c or (c, x) == ('и', 'итак')) and gap < 4000
        again = False
        if i + 2 < len(ws) and ws[i + 2][0] - a < 1600:
            q = [norm(w[2]) for w in ws[i:i + 3]]
            again = q[0] == q[2] and len(q[0]) >= 4 and 0 < len(q[1]) <= 2 and (q[1], q[2]) in two and tuple(q) not in three
        if one or again:
            n, start = n + 1, (a if start is None else start) if gap < 700 else None      # после паузы (переход между темами) слово — со своего места
            continue
        out.append([a if start is None else start, b, t])
        start = None
    return out, n


def fix(words, say, max_run=4):
    """[[начало, конец, слово]] расшифровки + тексты сценария → (исправленные слова, сколько мест). Не вышло сверить — слова как были."""
    ws, n = [], 0
    for w in words or []:
        if norm(w[2]) == '000' and ws:             # «250 тысяч. 000.» — двойник расшифровки, отдельным словом «000» не говорят
            n += 1
            a, b = (re.sub(r'\D', '', q[2]) for q in ([0, 0, ''] + ws)[-2:]) if len(ws) > 1 else ('', '')
            if b and len(b) < len(a) and a.endswith(b) and re.fullmatch(r'\d+', ws[-1][2]):      # «133 3 000 гривен»: «3» — хвост «133», а тысячи настоящие (28.12)
                ws[-1][2] = str(w[2])
            ws[-1][1] = max(ws[-1][1], w[1])
        else:
            ws.append([w[0], w[1], str(w[2])])
    b = tokens(say)
    if len(ws) < 6 or len(b) < 6:
        return ws, n
    ws, m = clean(ws, say)
    n += m
    ops = difflib.SequenceMatcher(None, [norm(w[2]) for w in ws], [norm(w) for w in b], autojunk=False).get_opcodes()
    out, early = [], {}

    def scrap(run, q, i2, left, right):
        """Обрывок следующего слова — на экран не идёт, а само слово показываем с первой попытки его сказать. Обычное короткое слово («и», «по», «с»)
        — обрывок, только если дальше читает по сценарию, а в нём этого слова здесь нет: посреди чтения или в начале фразы («Итог. И… Итак, что…»)."""
        x, nxt = run[q], run[q + 1] if q + 1 < len(run) else ws[i2] if i2 < len(ws) else None
        t = torn(x[2], nxt[2]) if nxt else 0
        if t == 1:
            fresh = not out or bool(re.search(r'[.!?…]\W*$', out[-1][2]))
            t = 2 if q == len(run) - 1 and (len(run) == 1 and left >= 2 and right >= 2 or fresh and right >= 3) else 0
        if t and nxt[0] - x[0] <= 1500:
            early[id(nxt)] = x[0]
        return bool(t)

    def keep(run, i2, left, right):
        """Слова, которых в сценарии нет: остаются, кроме обрывков и цифр-двойников."""
        nonlocal n
        for q, x in enumerate(run):
            if scrap(run, q, i2, left, right):
                n += 1
                continue
            near = ([out[-1][2]] if out else []) + ([ws[i2][2]] if i2 < len(ws) else [])
            after = run[q + 1][2] if q + 1 < len(run) else ws[i2][2] if i2 < len(ws) else ''
            if out and left + right >= 2 and any(twin(x[2], y) for y in near) and not MONTH.match(norm(after)):     # цифра-двойник: её время — соседнему слову; «в 2022 2 января» — дата
                n += 1
                out[-1][1] = max(out[-1][1], x[1])
                if re.search(r'[.!?…]$', x[2]) and not re.search(r'[.!?…,:;]$', out[-1][2]):
                    out[-1][2] += x[2][-1]
            else:
                out.append([early.get(id(x), x[0]), x[1], x[2]])
    for k, (tag, i1, i2, j1, j2) in enumerate(ops):
        run = ws[i1:i2]
        left = ops[k - 1][2] - ops[k - 1][1] if k and ops[k - 1][0] == 'equal' else 0            # сколько слов рядом совпало: слева и справа
        right = ops[k + 1][2] - ops[k + 1][1] if k + 1 < len(ops) and ops[k + 1][0] == 'equal' else 0
        if tag == 'delete':
            keep(run, i2, left, right)
            continue
        if tag != 'replace':
            out += [[early.get(id(x), x[0]), x[1], x[2]] for x in run]
            continue
        old, new = [w[2] for w in run], [re.sub(r' —$', '', w) if j == j2 - 1 else w for j, w in zip(range(j1, j2), b[j1:j2])]
        said_num = all(NUM.match(re.sub(r'^\W+', '', w)) for w in old) and any(re.search(r'\d', w) for w in new)      # «семь» вместо «7» — и так верно
        latin = bool(re.search(r'[A-Za-z]', ' '.join(new)))
        # расслышал другое число — оно и остаётся («436» вместо «346»): поправляем, только если одно — кусок другого
        d1, d2 = (''.join(norm(w) for w in z) for z in (old, new))
        other = d1.isdigit() and d2.isdigit() and d1 not in d2 and d2 not in d1
        tight = len(old) == len(new) == 1 and len(d2) <= 6 and new[0][:1].islower() and d1 not in d2 and d2 not in d1      # короткие обычные слова: «удара» — не «дрона»
        name = latin or bool(re.search(r'\d|[А-ЯЁІЇЄҐ]', ' '.join(new)))      # имя, название, число — или обычные слова, но тогда рядом с обеих сторон должно совпасть по два слова
        if (not said_num and not other and left + right >= 2 and (name or min(left, right) >= 2) and len(old) <= max_run and len(new) <= max_run + 1 and
                run[-1][1] - run[0][0] < 6000 and (alike(old, new) >= (0.45 if latin else 0.75 if tight else 0.6) and covered(new, old, .5) and covered(old, new, .4) or name and both(old, new))):
            out += _spread(new, early.get(id(run[0]), run[0][0]), run[-1][1])
            n += 1
        else:
            keep(run, i2, left, right)
    out, m = stutter(outlets(polish(out, say)), say)
    return out, n + m


# ---------- число прозвучало не так, как в сценарии (25.12, задача 86): «насчитало 436 нарушений», в сценарии — 346 ----------
ROOTS = sorted({**{w: i for i, w in enumerate('ноль один дв три четыр пят шест сем восем девят десят одиннадцат двенадцат тринадцат четырнадцат пятнадцат шестнадцат '
                                             'семнадцат восемнадцат девятнадцат двадцат'.split())},
                'одн': 1, 'перв': 1, 'втор': 2, 'тр': 3, 'трет': 3, 'четвер': 4, 'седьм': 7, 'восьм': 8, 'тридцат': 30, 'сорок': 40, 'пятьдесят': 50, 'пятидесят': 50,
                'шестьдесят': 60, 'шестидесят': 60, 'семьдесят': 70, 'семидесят': 70, 'восемьдесят': 80, 'восьмидесят': 80, 'девяност': 90, 'сто': 100, 'ста': 100,
                'двест': 200, 'двухсот': 200, 'трист': 300, 'трехсот': 300, 'четырест': 400, 'пятьсот': 500, 'шестьсот': 600, 'семьсот': 700, 'восемьсот': 800,
                'девятьсот': 900}.items(), key=lambda x: -len(x[0]))
TAIL = re.compile(r'(|[ьаиыяуюеоя]|ой|ый|ий|ая|ое|ые|ую|ого|его|ому|ему|ом|ем|ым|им|ых|их|ыми|ими|ух|ум|ум?я|ех|емя|ер(о|ых|ым)|ое|оих|оим|ью|ьей|ья|ье|ьих|ьего|ьему|ьем|ьи|ья?ми?|'
                  r'(ух|ех|и|а)?(летн|этажн|часов|дневн|тонн|метров|комнатн)\w+)')


def amounts(words):
    """Числа фразы по порядку: «двадцать седьмой» → 27, «63-летний» → 63, «7 782» → 7 и 782."""
    out, prev = [], None
    for part in re.findall(r'\d+|[^\W\d_]+', ' '.join(str(w) for w in words).lower().replace('ё', 'е')):
        if part.isdigit():
            out.append(int(part))
            prev = None
            continue
        v = next((n for r, n in ROOTS if part.startswith(r) and TAIL.fullmatch(part[len(r):])), None)
        if v is not None and prev and prev >= 20 and v < (10 if prev % 100 else 100) and prev % 10 == 0:      # «двадцать» + «седьмой», «сто» + «двадцать»
            out[-1] += v
            prev = out[-1]
        elif v is not None:
            out.append(v)
            prev = v
        else:
            prev = None
    return out


def misread(words, say, limit=8):
    """Где ведущий назвал не то число, что в сценарии: [{'at_ms', 'said', 'script'}] — в сообщение с превью и в нарезку для проверки. Только посреди чтения
    (слева и справа слова совпали) и только настоящая разница: тут же поправился, округлил («63-летний» — «шестидесятилетний»), год без века
    («в 28 году»), «100 F-16» одним числом «116» — молчим. На шести выпусках 18–25.12 — одно место: 25.12, «436» вместо «346»."""
    b, res = tokens(say), []
    if len(words or []) < 6 or len(b) < 6:
        return res
    ops = difflib.SequenceMatcher(None, [norm(w[2]) for w in words], [norm(w) for w in b], autojunk=False).get_opcodes()
    for k, (tag, i1, i2, j1, j2) in enumerate(ops):
        if tag != 'replace' or i2 - i1 > 6 or j2 - j1 > 6 or not 0 < k < len(ops) - 1:
            continue
        left, right = ops[k - 1][2] - ops[k - 1][1], ops[k + 1][2] - ops[k + 1][1]
        if ops[k - 1][0] != 'equal' or ops[k + 1][0] != 'equal' or left + right < 3:
            continue
        text = lambda a, z: [w[2] for w in words[max(0, a):z]]  # noqa: E731
        need, got = amounts(b[j1:j2]), amounts(text(i1, i2))
        if not need or not got or any(x + y in got for x, y in zip(need, need[1:])):
            continue
        near, solid = set(amounts(text(i1 - 6, i2 + 14))), re.sub(r'\D', '', ''.join(text(i1 - 3, i2 + 4)))
        if any(x not in near and str(x) not in solid and not (1900 <= x <= 2100 and x % 100 in near) and
               not any(g % 10 == 0 and x >= 50 and abs(x - g) <= .12 * x for g in got) for x in need):
            res.append({'at_ms': int(words[i1][0]), 'said': ' '.join(text(i1, i2)).strip(' .,;:')[:40], 'script': ' '.join(b[j1:j2]).strip(' .,;:—')[:40]})
    return res[:limit]


def fix_short(words, say):
    """То же для слов шортса ({'w', 's', 'e'}, миллисекунды шортса)."""
    ws, n = fix([[w['s'], w['e'], w['w']] for w in words or []], say)
    same = [w for _a, _b, w in ws] == [str(w['w']) for w in words or []]
    return (words, 0) if same else ([{'w': w, 's': a, 'e': b} for a, b, w in ws], n)


def srt(words, cues):
    """Субтитры-файл для YouTube из тех же слов; cues — app.wide_cues (те же реплики, что на экране)."""
    t = lambda ms: '%02d:%02d:%02d,%03d' % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)  # noqa: E731
    return '\n'.join('%d\n%s --> %s\n%s\n' % (i, t(c[0][0]), t(max(c[-1][1], c[0][0] + 250)), ' '.join(w for _, _, w in c)) for i, c in enumerate(cues(words), 1))
