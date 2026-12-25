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
NUM = re.compile(r'^(ноль|один|одн|два|две|дву|двух|три|тре|трё|четыр|пят|шест|сем|восем|восьм|девят|десят|сорок|сто|ста|двест|триста|тысяч|миллион|миллиард|млн|млрд|пол)', re.I)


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


def torn(a, b):
    """Насколько похоже на обрывок следующего слова: 2 — точно (одинокая согласная, не слово), 1 — может быть и обычным словом, 0 — нет."""
    x, y = norm(a), norm(b)
    if not 1 <= len(x) <= 3 or re.search(r'\d', x + y) or len(y) < len(x) + 2 or not y.startswith(x):
        return 0
    return 2 if x in CONS or (len(x) > 1 and x not in SHORT) else 1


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


def fix(words, say, max_run=4):
    """[[начало, конец, слово]] расшифровки + тексты сценария → (исправленные слова, сколько мест). Не вышло сверить — слова как были."""
    ws, n = [], 0
    for w in words or []:
        if norm(w[2]) == '000' and ws:             # «250 тысяч. 000.» — двойник расшифровки, отдельным словом «000» не говорят
            n += 1
            ws[-1][1] = max(ws[-1][1], w[1])
        else:
            ws.append([w[0], w[1], str(w[2])])
    b = tokens(say)
    if len(ws) < 6 or len(b) < 6:
        return ws, n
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
    for k, (tag, i1, i2, j1, j2) in enumerate(ops):
        run = ws[i1:i2]
        left = ops[k - 1][2] - ops[k - 1][1] if k and ops[k - 1][0] == 'equal' else 0            # сколько слов рядом совпало: слева и справа
        right = ops[k + 1][2] - ops[k + 1][1] if k + 1 < len(ops) and ops[k + 1][0] == 'equal' else 0
        if tag == 'delete':
            for q, x in enumerate(run):
                if scrap(run, q, i2, left, right):
                    n += 1
                    continue
                near = ([out[-1][2]] if out else []) + ([ws[i2][2]] if i2 < len(ws) else [])
                if out and left + right >= 2 and any(twin(x[2], y) for y in near):     # цифра-двойник: её время — соседнему слову
                    n += 1
                    out[-1][1] = max(out[-1][1], x[1])
                    if re.search(r'[.!?…]$', x[2]) and not re.search(r'[.!?…,:;]$', out[-1][2]):
                        out[-1][2] += x[2][-1]
                else:
                    out.append([early.get(id(x), x[0]), x[1], x[2]])
            continue
        if tag != 'replace':
            out += [[early.get(id(x), x[0]), x[1], x[2]] for x in run]
            continue
        old, new = [w[2] for w in run], [re.sub(r' —$', '', w) if j == j2 - 1 else w for j, w in zip(range(j1, j2), b[j1:j2])]
        said_num = all(NUM.match(re.sub(r'^\W+', '', w)) for w in old) and any(re.search(r'\d', w) for w in new)      # «семь» вместо «7» — и так верно
        latin = bool(re.search(r'[A-Za-z]', ' '.join(new)))
        name = latin or bool(re.search(r'\d|[А-ЯЁІЇЄҐ]', ' '.join(new)))      # имя, название, число — или обычные слова, но тогда рядом с обеих сторон должно совпасть по два слова
        if (not said_num and left + right >= 2 and (name or min(left, right) >= 2) and len(old) <= max_run and len(new) <= max_run + 1 and
                run[-1][1] - run[0][0] < 6000 and alike(old, new) >= (0.45 if latin else 0.6) and covered(new, old, .5) and covered(old, new, .4)):
            out += _spread(new, early.get(id(run[0]), run[0][0]), run[-1][1])
            n += 1
        else:
            for q, x in enumerate(run):
                if scrap(run, q, i2, left, right):
                    n += 1
                else:
                    out.append([early.get(id(x), x[0]), x[1], x[2]])
    return polish(out, say), n


def fix_short(words, say):
    """То же для слов шортса ({'w', 's', 'e'}, миллисекунды шортса)."""
    ws, n = fix([[w['s'], w['e'], w['w']] for w in words or []], say)
    same = [w for _a, _b, w in ws] == [str(w['w']) for w in words or []]
    return (words, 0) if same else ([{'w': w, 's': a, 'e': b} for a, b, w in ws], n)


def srt(words, cues):
    """Субтитры-файл для YouTube из тех же слов; cues — app.wide_cues (те же реплики, что на экране)."""
    t = lambda ms: '%02d:%02d:%02d,%03d' % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)  # noqa: E731
    return '\n'.join('%d\n%s --> %s\n%s\n' % (i, t(c[0][0]), t(max(c[-1][1], c[0][0] + 250)), ' '.join(w for _, _, w in c)) for i, c in enumerate(cues(words), 1))
