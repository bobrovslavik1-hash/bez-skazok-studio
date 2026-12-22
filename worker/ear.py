#!/usr/bin/env python3
"""Слух (22.12, Главный план 5 «дубли по звуку», Л2, задача 71). Сервер монтажа сам прослушивает склейки и спорные места до сборки —
чтобы Алексу осталось проверить только то, где машина правда не уверена.

Зачем. «Нарезка мест для проверки» показывала каждый вырезанный дубль и каждую вставку «под вопросом»: 19–25 мест в день, почти все
в порядке. А оговорки в одно-два слова («должны рас… должна рассмотреть», «Отсрочка от мили— отсрочки от мобилизации») план не видел:
по словам расшифровки не отличить настоящий повтор от ошибки распознавания. Отличает звук.

Как устроено.
  1) План (plan.py) уже решил, что вырезать. Берём звук записи и СОБИРАЕМ МЕСТО ТАК, КАК ЕГО УСЛЫШИТ ЗРИТЕЛЬ: ~4 с до склейки и ~4 с после.
  2) Распознаём этот кусочек GigaAM (та же бесплатная модель, что «Точные слова») и сверяем с текстом сценария, а где ведущий
     говорит своими словами — со словами записи.
  3) Склейка чистая — слова на месте, ничего лишнего, вырезано только повторённое — в нарезку не идёт.
  4) Остаточный повтор: слушаем два варианта — как есть и с вырезом. Вырезаем, только если с вырезом слышен ровно текст сценария,
     ни одно слово не пропало, а без выреза повтор правда слышен. У каждого вырезанного слова должен остаться двойник рядом
     («должны рас… должна рассмотреть»), число — только точно такое же: «двадцати больше человек» и «Deep State» не режем.
     Любое сомнение — не режем. GigaAM сама склеивает повторы («непрерывное непрерывное» пишет один раз), поэтому есть третий вариант —
     без ВТОРОГО раза: если и без первого, и без второго слышно всё, слово целиком сказано дважды — первое вырезаем.
  5) Вставка «под вопросом»: если слова вокруг метки прочитаны по сценарию, место верное — «50-летняя» и «пятидесятилетняя» одно и то же.

Итог — словарь ear: {'cuts': [[от, до мс записи], …], 'review': [{at_ms, why, prio}, …] — места, которые остались человеку, 'stats': {…},
'log': [...]}. Его берут оба плана (Python и узел n8n): лишние вырезы и готовый список мест. Сбой, нет модели, долго — всё как раньше.

    python3 worker/ear.py run <plan_in.json.gz> <звук> <итог.json> [--state DIR]     отдельным процессом: память освобождается сразу
"""
import difflib
import functools
import gzip
import json
import os
import re
import sys
import time

import asr_local as LA
import plan as MP

VERSION = 'e9'
BEFORE_S, AFTER_S = 4.0, 4.0      # сколько оставленной речи слушаем до и после склейки
NEAR = 4                          # слов по обе стороны склейки, которые должны быть чистыми
MAX_CLIPS = 140                   # предел вариантов за выпуск (≈ 140 × 8 с = 19 мин звука ≈ 60 с работы)

# ---------- слова к одному виду: то, что звучит одинаково, должно и сравниваться одинаково ----------
_ROMAN = {'I': 1, 'V': 5, 'X': 10, 'L': 50, 'C': 100}
_ABBR = {'км': 'километров', 'кв': 'квадратных', 'млн': 'миллионов', 'млрд': 'миллиардов', 'трлн': 'триллионов', 'тыс': 'тысяч', 'руб': 'рублей',
         'долл': 'долларов', 'обл': 'области', 'ул': 'улица', 'им': 'имени', 'чел': 'человек', 'мин': 'минут', 'сек': 'секунд', 'см': 'сантиметров',
         'мм': 'миллиметров', 'кг': 'килограммов', 'гг': 'годов'}
_GEN = {'одно': 1, 'двух': 2, 'трех': 3, 'четырех': 4, 'пяти': 5, 'шести': 6, 'семи': 7, 'восьми': 8, 'девяти': 9, 'десяти': 10, 'одиннадцати': 11, 'двенадцати': 12,
        'тринадцати': 13, 'четырнадцати': 14, 'пятнадцати': 15, 'шестнадцати': 16, 'семнадцати': 17, 'восемнадцати': 18, 'девятнадцати': 19,
        'двадцати': 20, 'тридцати': 30, 'сорока': 40, 'пятидесяти': 50, 'шестидесяти': 60, 'семидесяти': 70, 'восьмидесяти': 80, 'девяносто': 90, 'сто': 100,
        'двухсот': 200, 'трехсот': 300, 'четырехсот': 400, 'пятисот': 500, 'шестисот': 600, 'семисот': 700, 'восьмисот': 800, 'девятисот': 900}
_GEN_KEYS = sorted(_GEN, key=len, reverse=True)
NEG = {'не', 'ни', 'нет', 'без'}      # потерять или добавить такое слово — перевернуть смысл
EMPTY = {'это', 'вот', 'как', 'так', 'там', 'тут', 'уже', 'еще', 'что', 'или', 'есть', 'оно', 'они', 'она', 'его', 'этот', 'эта', 'эти', 'значит'}   # само по себе
                                      # ничего не сообщает: «Цели — это заводы…» после «Цели, заводы…» — повтор и без своего «это»
WORDS2 = {'по', 'на', 'за', 'от', 'до', 'из', 'со', 'во', 'ко', 'об', 'не', 'ни', 'но', 'да', 'же', 'ли', 'бы', 'то', 'та', 'те', 'ту', 'мы', 'вы', 'ты', 'он', 'их', 'ей',
          'ее', 'им', 'ну', 'уж', 'ой', 'ай', 'ах', 'эх', 'эй', 'ум', 'рф', 'ес', 'а', 'в', 'и', 'к', 'о', 'с', 'у', 'я'}      # короткие настоящие слова: обрывком не считаем
_GEN_TAIL = ('летн', 'тысячн', 'миллионн', 'миллиардн', 'метров', 'километров', 'миллиметров', 'процентн', 'этажн', 'часов', 'дневн', 'минутн', 'местн', 'градусн',
             'кратн', 'тонн', 'сторонн', 'месячн')
_TOK = re.compile(r'[^\W\d_]+|\d+')
_ORD_TAIL = ('й', 'я', 'е', 'го', 'му', 'м', 'х', 'ю', 'ти', 'ый', 'ой', 'ая', 'ое', 'ые', 'ых', 'ого', 'ому', 'ую', 'ми')


def _compound(w):
    """«пятидесятилетняя» → ['50', 'летняя'], «двадцатипятитысячный» → ['25', 'тысячный']; не числовое — None."""
    v, rest, n = 0, w, 0
    while n < 3:
        k = next((k for k in _GEN_KEYS if rest.startswith(k) and len(rest) > len(k)), None)
        if not k:
            break
        v, rest, n = v + _GEN[k], rest[len(k):], n + 1
        if rest.startswith(_GEN_TAIL):
            return [str(v), rest]
    return None


def _split(text):
    """Текст → слова одного вида, числа словами ещё не собраны."""
    raw = []
    text = MP._FRAC.sub(r'\1', str(text or '')).replace('№', ' номер ')
    for m in _TOK.finditer(text):
        w = m.group(0)
        if 2 <= len(w) <= 6 and all(c in _ROMAN for c in w):
            v = 0
            for a, b in zip(w, w[1:] + '\0'):
                v += -_ROMAN[a] if _ROMAN.get(b, 0) > _ROMAN[a] else _ROMAN[a]
            raw.append(str(v))
            continue
        w = w.lower().replace('ё', 'е')
        if raw and raw[-1].isdigit() and w in _ORD_TAIL and m.start() and text[m.start() - 1] == '-':
            continue   # «10-го», «5-й» — окончание
        if w in ('полтора', 'полутора', 'полторы'):
            raw.append('1')
            continue
        if w == 'ч' and raw and raw[-1].isdigit():       # «4 ч» — так GigaAM пишет «четыре часа»
            v = int(raw[-1][-2:])
            w = 'часов' if 10 < v < 20 or not 0 < v % 10 < 5 else 'час' if v % 10 == 1 else 'часа'
        c = _compound(w)
        raw += c if c else [_ABBR.get(w, w)]
    return raw


def tokens(text):
    """Текст → слова для сверки: строчные, числа цифрами, «50-летняя» = «пятидесятилетняя» = 50 летняя, «кв. км», XVIII = 18."""
    return [x for x in MP.canon_nums(_split(text)) if x]


def tokens_of(words):
    """Список слов → (слова для сверки, номер исходного слова у каждого): число из нескольких слов — по первому («триста двадцать девять» = 329)."""
    raw, ref = [], []
    for i, w in enumerate(words):
        t = _split(w)
        raw += t
        ref += [i] * len(t)
    c = MP.canon_nums(raw)
    return [x for x in c if x], [r for x, r in zip(c, ref) if x]


@functools.lru_cache(maxsize=60000)
def like(a, b):
    """Похожесть слов 0…1. Числа: равны — 1; одно — хвост другого («27» и «2027») — 0,8."""
    if a == b:
        return 1.0
    if a.isdigit() or b.isdigit():
        if a.isdigit() and b.isdigit():
            x, y = sorted((a, b), key=len)
            return 0.8 if len(x) >= 2 and y.endswith(x) else 0.0
        return 0.0
    ka, kb = MP.rkey(a), MP.rkey(b)
    if ka == kb:
        return 0.95 if len(ka) >= 3 else 0.9
    x, y = MP.lat2cyr(a), MP.lat2cyr(b)
    if min(len(x), len(y)) >= 4 and (x.startswith(y) or y.startswith(x)):
        return 0.8
    if min(len(x), len(y)) <= 2:
        return 0.0
    r = difflib.SequenceMatcher(None, x, y).ratio()
    return r if r >= 0.62 else 0.0


def same_num(a, b):
    """Одно и то же число: равны или год коротко («в 22-м» и «в 2022-м»). «39» и «639» — разные."""
    x, y = sorted((a, b), key=len)
    return a == b or (len(x) == 2 and len(y) == 4 and y[:2] in ('19', '20') and y.endswith(x))


def scrap(w):
    """Обрывок в 1–2 буквы, а не короткое слово: «ег… его», «на АЗ… на АЗС», «Г… Гуманитарным»."""
    return len(w) <= 2 and w.isalpha() and w not in WORDS2


def same_start(a, b):
    """Короткий заход a начат заново в b: слова те же по порядку, последнее может быть обрывком («есть ощущ… есть ощущение»)."""
    n = len(a)
    return bool(a) and len(b) >= n and all(x == y or ((scrap(x) or (k + 1 == n and len(x) >= 3)) and x.isalpha() and len(y) > len(x) and y.startswith(x))
                                           for k, (x, y) in enumerate(zip(a, b)))


def big(w):
    """Значимое слово: не «и», «в», «на»."""
    return len(w) >= 3 or w.isdigit()


def pair(exp, got, free=True):
    """exp напротив got строго по порядку. free — края exp бесплатны (кусочек звука начался и кончился посреди текста).
    Вернёт список пар (номер exp или −1, номер got или −1) по порядку."""
    n, m = len(exp), len(got)
    if not n or not m:
        return [(i, -1) for i in range(n)] + [(-1, j) for j in range(m)]
    miss = [(-1.0 if big(w) else -0.4) for w in exp]
    more = [(-0.9 if big(w) else -0.4) for w in got]
    D = [[0.0] * (m + 1) for _ in range(n + 1)]
    B = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        D[i][0], B[i][0] = (0.0 if free else D[i - 1][0] + miss[i - 1]), 1
    for j in range(1, m + 1):
        D[0][j], B[0][j] = D[0][j - 1] + more[j - 1], 2
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            s = like(exp[i - 1], got[j - 1])
            w = 2.0 if big(exp[i - 1]) and big(got[j - 1]) else 1.0
            best, b = D[i - 1][j - 1] + (w * s if s else -1.6), 0
            u = D[i - 1][j] + (0.0 if (free and j == m) else miss[i - 1])
            if u > best:
                best, b = u, 1
            v = D[i][j - 1] + more[j - 1]
            if v > best:
                best, b = v, 2
            D[i][j], B[i][j] = best, b
    out, i, j = [], n, m
    while i > 0 or j > 0:
        b = B[i][j]
        if b == 0 and i and j:
            if like(exp[i - 1], got[j - 1]):
                out.append((i - 1, j - 1))
            else:
                out += [(-1, j - 1), (i - 1, -1)]
            i, j = i - 1, j - 1
        elif b == 1 and i:
            out.append((i - 1, -1))
            i -= 1
        else:
            out.append((-1, j - 1))
            j -= 1
    out.reverse()
    return out


# ---------- сценарий и оставленная речь ----------
class Said:
    """Оставленная планом речь напротив сценария: какое слово записи — какое слово сценария."""

    def __init__(self, P):
        self.P = P
        self.sw, self.skip, self.at_mark, self.sent = [], [], {}, []   # слова сценария; цена пропуска; метка вставки → сколько слов перед ней; предложение
        k = 0
        for sg in P.segs:
            hd = tokens(MP._t(sg, 'heading'))      # заголовок ведущий часто читает вслух; пропустить его почти бесплатно
            self.sw += hd
            self.skip += [-0.15] * len(hd)
            self.sent += [k] * len(hd)
            k += 1
            for part in MP._MARK_SPLIT.split(MP._t(sg, 'text')):
                mm = MP._MARK_NUM.fullmatch(part)
                if mm:
                    self.at_mark[mm.group(1)] = len(self.sw)
                    continue
                for st in MP._SENT.split(part):
                    tk = tokens(st)
                    if tk:
                        self.sw += tk
                        self.skip += [-1.0] * len(tk)
                        self.sent += [k] * len(tk)
                        k += 1
            k += 1
        # слова записи, которые останутся в ролике; одно слово расшифровки может дать два («50-летняя»)
        self.wi, self.wt = [], []       # номер слова записи; его вид для сверки
        for i in range(P.n):
            if P.in_keep(P.s[i]):
                for x in tokens(MP.js_str(P.t[i])):
                    self.wi.append(i)
                    self.wt.append(x)
        self.match()

    def match(self):
        """Сначала грубо — по ключам слов, строго по порядку (numpy); потом промежутки между найденными — по похожести слов:
        «гречаноподовской» и «Греченоподовской» — одно слово, а не лишнее и пропущенное."""
        sk, wk = [MP.rkey(x) for x in self.sw], [MP.rkey(x) for x in self.wt]
        n, m = len(sk), len(wk)
        self.s2w, self.w2s = [-1] * n, [-1] * m
        if not n or not m or n * m > 60e6:
            return
        bt, j = MP.align_back(sk, self.skip, wk, back=1, jump=-1e9)
        i = m
        while i > 0:
            b = int(bt[i, j])
            if b == 0:
                if sk[j - 1] == wk[i - 1]:
                    self.s2w[j - 1], self.w2s[i - 1] = i - 1, j - 1
                i, j = i - 1, j - 1
            elif b == 1:
                j -= 1
            else:
                i -= 1
        # промежутки
        a = b = 0          # слово сценария и слово речи, с которых начинается промежуток
        for q in range(m + 1):
            if q < m and self.w2s[q] < 0:
                continue
            z = self.w2s[q] if q < m else n
            if q > b and z > a and (q - b) * (z - a) <= 4000:
                for x, y in pair(self.sw[a:z], self.wt[b:q], free=False):
                    if x >= 0 and y >= 0:
                        self.s2w[a + x], self.w2s[b + y] = b + y, a + x
            a, b = z + 1, q + 1

    def pos(self, ms):
        """Номер первого оставленного слова, начавшегося не раньше ms."""
        lo, hi = 0, len(self.wi)
        while lo < hi:
            mid = (lo + hi) // 2
            if self.P.s[self.wi[mid]] < ms:
                lo = mid + 1
            else:
                hi = mid
        return lo

    def scripted(self, a, b):
        """Доля значимых слов речи [a, b), прочитанных по сценарию."""
        x = [q for q in range(max(0, a), min(len(self.wt), b)) if big(self.wt[q])]
        return sum(1 for q in x if self.w2s[q] >= 0) / len(x) if x else 0.0

    def script_range(self, a, b):
        """Кусок сценария, который читали словами речи [a, b): (от, до) или None."""
        x = [self.w2s[q] for q in range(max(0, a), min(len(self.wt), b)) if self.w2s[q] >= 0]
        return (min(x), max(x) + 1) if x else None


# ---------- кусочки звука «как услышит зритель» ----------
def base_keep(P):
    return [(x, y) for x, y, sp in P.keep if sp == 1]


def edit(keep, cuts=(), back=()):
    """Что останется, если вырезать ещё cuts и вернуть back (мс записи)."""
    for c0, c1 in cuts:
        keep = [z for x, y in keep for z in ((x, min(y, c0)), (max(x, c1), y)) if z[1] - z[0] >= 40]
    if back:
        z = []
        for x, y in sorted(list(keep) + [tuple(b) for b in back]):
            if z and x <= z[-1][1] + 1:
                z[-1] = (z[-1][0], max(z[-1][1], y))
            else:
                z.append((x, y))
        keep = z
    return keep


def edges(P, a, b, before=BEFORE_S, after=AFTER_S):
    """Края кусочка (мс записи): before/after секунд оставленной речи от места [a, b], по паузе между словами, если она рядом."""
    keep = base_keep(P)

    def edge(t):
        best, bt = -1, t
        for i in range(1, P.n):
            g0, g1 = P.e[i - 1], P.s[i]
            m = (g0 + g1) / 2
            if m < t - 1400:
                continue
            if m > t + 1400:
                break
            v = min(g1 - g0, 600) - abs(m - t) / 6
            if g1 > g0 - 60 and v > best:
                best, bt = v, m
        return bt
    x0, need = a, before * 1000
    for x, y in reversed([z for z in keep if z[0] < a]):
        y = min(y, a)
        if y - x >= need:
            x0 = max(x, min(edge(y - need), y - 400))
            break
        x0, need = x, need - (y - x)
    x1, need = b, after * 1000
    for x, y in [z for z in keep if z[1] > b]:
        x = max(x, b)
        if y - x >= need:
            x1 = min(y, max(edge(x + need), x + 400))
            break
        x1, need = y, need - (y - x)
    return int(x0), int(x1)


def clip(keep, x0, x1):
    """Отрезки записи внутри [x0, x1]: [(от, до), …] мс."""
    out = []
    for x, y in keep:
        x, y = max(x, x0), min(y, x1)
        if y - x < 40:
            continue
        if out and x - out[-1][1] <= 1:
            out[-1] = (out[-1][0], int(y))
        else:
            out.append((int(x), int(y)))
    return out


def to_rec(segs, ms):
    """Время в кусочке → время записи."""
    for x, y in segs:
        if ms <= y - x:
            return x + ms
        ms -= y - x
    return segs[-1][1] + ms if segs else ms


def to_clip(segs, t):
    """Время записи → время в кусочке (вырезанное — к началу следующего отрезка)."""
    acc = 0
    for x, y in segs:
        if t < x:
            return acc
        if t <= y:
            return acc + t - x
        acc += y - x
    return acc


def heard(words, segs):
    """Слова распознавателя в кусочке → [(вид слова, уверенность, начало мс записи, начало мс в кусочке)]."""
    words, out = list(words or []), []
    for x, i in zip(*tokens_of([str(w.get('text') or '') for w in words])):       # все слова вместе: «двадцать втором» — это 22, а не 20 и 2
        w = words[i]
        if x in LA.FILLERS or x == 'э':
            continue
        out.append((x, w.get('confidence') if w.get('confidence') is not None else 1.0, to_rec(segs, w['start']), w['start']))
    return out


def glue(got, ex):
    """GigaAM иногда пишет число по кускам: «6 3 9 дронов», «6 39 дронов» — и слово: «За порожье». Склеиваем, только если рядом в сценарии стоит ровно
    такое число или слово."""
    big_n, long_w, out, i = {x for x in ex if x.isdigit() and len(x) >= 2}, {x for x in ex if x.isalpha() and len(x) >= 6}, [], 0
    while i < len(got):
        n = next((n for n in (4, 3, 2) if i + n <= len(got) and all(g[0].isdigit() for g in got[i:i + n]) and ''.join(g[0] for g in got[i:i + n]) in big_n), 1)
        if n == 1 and i + 1 < len(got) and got[i][0].isalpha() and got[i][0] + got[i + 1][0] in long_w:
            n = 2
        g = got[i:i + n]
        out.append((''.join(z[0] for z in g), min(z[1] for z in g), g[0][2], g[0][3], g[-1][3]) if n > 1 else g[0])
        i += n
    return out


# ---------- что проверяем ----------
def spots(P):
    """Склейки, которые план показывал бы человеку: вырезанные дубли, запинки, повторы. Одинаковые места — одно."""
    out = []
    manual = {a for a, _b in P.MANUAL}
    for a, b in P.merged:
        if not any(ra < b and rb > a and ra not in manual for ra, rb in P.retakes):
            continue          # обычная пауза
        if any(a <= m <= b for m in manual):
            continue          # вырез Алекса — он его и посмотрит
        out.append((a, b))
    return out


def leftovers(S):
    """Остаточные повторы в прочитанном по сценарию: лишние слова речи, которые на самом деле — брошенная попытка того же места.
    Вернёт [{'a','b' — номера слов речи [a, b) первого варианта выреза, 'alts' — другие варианты, 'why'}]."""
    wt, w2s, sw, out = S.wt, S.w2s, S.sw, []
    n, q = len(wt), 0
    while q < n:
        if w2s[q] >= 0:
            q += 1
            continue
        x = q
        while q < n and w2s[q] < 0:
            q += 1
        y = q                       # лишние слова [x, y)
        if y - x > 24 or y >= n or w2s[y] < 0:
            continue
        # вокруг правда читают сценарий: 3 из 4 следующих значимых слов и хоть одно из 3 прошлых (или начало предложения)
        nxt = [k for k in range(y, min(n, y + 9)) if big(wt[k])][:4]
        if sum(1 for k in nxt if w2s[k] >= 0) < min(3, len(nxt)):
            continue
        s1 = w2s[y]                 # слово сценария сразу после лишнего
        s0 = max((w2s[k] for k in range(max(0, x - 6), x) if w2s[k] >= 0), default=-1)
        if s0 < 0 and x > 3 and not (s1 and S.sent[s1] != S.sent[s1 - 1]):
            continue
        # повтор одинаков, если сдвинуть вырез: «должны рас.. должна» → режем первую попытку, оставляем последнюю
        lo, hi = x, y
        while lo > 0 and x - lo < 8 and (like(wt[hi - 1], wt[lo - 1]) >= 0.8 and w2s[lo - 1] >= 0):
            lo, hi = lo - 1, hi - 1
        near = sw[max(0, s1 - (y - x) - 3):s1 + (y - x) + 3]
        body = [k for k in range(lo, hi)]
        if any(wt[k] in NEG and wt[k] not in near for k in body):
            continue                # «…может закончиться, а может и НЕ закончиться» — смысл, а не оговорка
        words = [wt[k] for k in body if big(wt[k])]

        def said_near(w):
            if any(like(w, z) >= 0.75 for z in near):
                return True
            return len(w) >= 2 and not w.isdigit() and any(len(z) > len(w) and z.startswith(w) for z in near)   # обрывок
        hit = [w for w in words if said_near(w)]
        if words:
            if len(hit) < 0.6 * len(words):
                continue            # свои слова, а не повтор
        elif not same_start([wt[k] for k in body], wt[hi:hi + len(body)]):      # только короткие: «В В Шевченковском», «на АЗ… на АЗС»
            continue
        # «О» + «братите» — одно слово, разбитое распознавателем
        joined = ''.join(wt[lo:hi]) + wt[hi]
        if len(joined) >= 4 and any(joined == z or MP.rkey(joined) == MP.rkey(z) for z in near) and hi - lo <= 2 and len(''.join(wt[lo:hi])) <= 3:
            continue
        alts = []
        if hi - 1 > lo and wt[hi].isdigit() and wt[hi - 1].isdigit():
            alts.append((lo, hi - 1))       # «…на число 6» + «39 дронов» — это 639: начало числа остаётся с ним
        if (lo, hi) != (x, y):
            alts.append((x, y))
        out.append({'a': lo, 'b': hi, 'alts': alts, 's1': s1 - (y - hi)})       # s1 — слово сценария, которое читают сразу после выреза
    return out


# ---------- приговор ----------
def expect(S, x0, x1, more=()):
    """Кусок сценария, который читают в отрезке записи [x0, x1]: (от, до) или None. more — ещё номера слов сценария (пропавшие с вырезом)."""
    q = [k for k in range(S.pos(x0 - 60), S.pos(x1 - 60)) if S.w2s[k] >= 0]
    z = [S.w2s[k] for k in q] + list(more)
    if len(q) < 3 or not z:
        return None
    return max(0, min(z) - 3), min(len(S.sw), max(z) + 4)


def match_text(exp, got):
    """exp — слова, got — услышанное [(слово, уверенность, …)]. → {ok: сумма похожести, miss: [слова], more: [номера got], of: got → exp}."""
    r = {'ok': 0.0, 'miss': [], 'more': [], 'of': {}}
    pp = pair(exp, [g[0] for g in got])
    ys = [y for x, y in pp if x >= 0 and y >= 0]
    lo = min((x for x, y in pp if x >= 0 and y >= 0), default=0)
    hi = max((x for x, y in pp if x >= 0 and y >= 0), default=-1)
    for x, y in pp:
        if x >= 0 and y >= 0:
            r['ok'] += like(exp[x], got[y][0]) * (1.0 if big(exp[x]) else 0.3)
            r['of'][y] = x
        elif y >= 0:
            r['more'].append(y)
        elif lo < x < hi:           # края сценария за пределами кусочка — не пропажа
            r['miss'].append(x)
    r['n'] = len(ys)
    return r


def _w(tok):
    return 1.0 if big(tok) else 0.3


def score(exp, got):
    m = match_text(exp, got)
    m['score'] = m['ok'] - sum(_w(exp[x]) for x in m['miss']) - sum(_w(got[y][0]) for y in m['more'])
    return m


def region(got, at, near=NEAR):
    """Номера услышанных слов вокруг места at (мс кусочка): near до и near после."""
    k = next((i for i, g in enumerate(got) if g[3] >= at - 60), len(got))
    return range(max(0, k - near), min(len(got), k + near)), k


def echo(got, reg, known=()):
    """Слышен ли повтор рядом со склейкой: то же значимое слово дважды в пределах 4 слов. known — номера услышанных слов, которые так и
    стоят в сценарии («тысячу на тысячу», «ранены… ранен») — это не повтор. Вернёт слово или ''."""
    for y in reg:
        w = got[y][0]
        if len(w) < 4 and not (w.isdigit() and len(w) >= 2):
            continue
        for z in range(y + 1, min(len(got), y + 5)):
            u = got[z][0]
            if y in known or z in known:
                same = like(w, u) >= 0.9 and not (y in known and z in known)
            else:            # своими словами: «терроризирует, занимается террором» — не повтор; то же слово или обрывок — повтор
                same = w == u or (len(u) > len(w) >= 3 and u.startswith(w))
            if same:
                return w
    return ''


def clean(S, segs, got, at_rec, exp, x0, x1):
    """Чисто ли на слух рядом с местом at_rec (мс записи): слова на месте, ничего лишнего, повтора нет.
    Сверяем со сценарием (exp), а где ведущий говорит своими словами — со словами записи. → {'ok', 'why', 'text', 'by'}."""
    P = S.P
    said = tokens_of([MP.js_str(P.t[i]) for i in range(P.n) if any(x_ - 60 <= P.s[i] <= y_ - 60 for x_, y_ in segs)])[0]
    r = clean1(S, got, to_clip(segs, at_rec), exp, said)
    if not r['ok']:       # слова и числа, написанные по кускам («6 3 9», «За порожье»), — то же самое место
        whole_ = glue(got, (S.sw[exp[0]:exp[1]] if exp else []) + said)
        r2 = clean1(S, whole_, to_clip(segs, at_rec), exp, said) if len(whole_) < len(got) else r
        r = r2 if r2['ok'] else r
    return r


def clean1(S, got, at, exp, said):
    reg, k = region(got, at)
    res = {'ok': False, 'text': ' '.join(g[0] for g in got[max(0, k - 6):k]) + ' | ' + ' '.join(g[0] for g in got[k:k + 6])}
    if len(got) < 4 or k == 0 or k >= len(got):
        return dict(res, why='мало слов вокруг')
    best, known = None, set()
    for name, ex in (('сценарий', S.sw[exp[0]:exp[1]] if exp else []), ('слова записи', said)):
        if len(ex) < 4:
            continue
        m = match_text(ex, got)
        if name == 'сценарий':
            known = set(m['of'])
        more = [got[y][0] for y in m['more'] if y in reg and big(got[y][0]) and got[y][0] not in EMPTY]      # своё «ещё», «вот» — не ошибка склейки
        more += [got[y][0] for y in reg if y in m['of'] and got[y][0].isdigit() and ex[m['of'][y]].isdigit() and not same_num(got[y][0], ex[m['of'][y]])]   # «39» вместо «639»
        xs = [m['of'][y] for y in reg if y in m['of']]       # пропало: слово между услышанными соседями склейки
        near = [got[y][0] for y in reg]
        miss = [ex[x] for x in m['miss'] if xs and min(xs) < x < max(xs) and big(ex[x])
                and not (len(ex[x]) >= 3 and ex[x].isalpha() and any(len(u) > len(ex[x]) + 2 and u.startswith(ex[x]) for u in near))]      # «Укр оборонпром» = «Укроборонпром»
        if best is None or len(more) + len(miss) < best[0]:
            best = (len(more) + len(miss), name, more, miss)
    if best is None:
        return dict(res, why='не с чем сверить')
    _n, name, more, miss = best
    res['by'] = name
    e = echo(got, reg, known)
    low = [got[y][1] for y in reg if big(got[y][0])]
    if e:
        res['why'] = 'слышен повтор «%s»' % e
    elif more:
        res['why'] = 'лишнее: «%s»' % ' '.join(more[:4])
    elif miss:
        res['why'] = 'не слышно: «%s»' % ' '.join(miss[:4])
    elif low and min(low) < 0.35:
        res['why'] = 'неразборчиво на склейке'
    else:
        res['ok'] = True
    return res


ASIDE = re.compile(r'^(бля|хуй|хуя|хуе|пизд|еба|ебу|ебы|сук[аи]|нахуй|мудак|пидор|ой|алло|извин|прошу|прощен|стоп|заново|снова|блин|черт|тест)')   # сбился, отвлёкся


def lost_words(S, cut):
    """Что пропало вместе с вырезом: (номера слов сценария, которых в ролике больше нет; свои слова ведущего, если их много и он не сбивался)."""
    P, a, b = S.P, cut[0], cut[1]
    gone = [x for i in range(P.n) if a - 40 <= P.s[i] < b - 40 for x in tokens(MP.js_str(P.t[i]))]
    if not gone:
        return [], []
    k = S.pos(b - 60)
    p0 = next((S.w2s[q] for q in range(k - 1, max(-1, k - 25), -1) if S.w2s[q] >= 0), None)
    p1 = next((S.w2s[q] for q in range(k, min(len(S.wt), k + 25)) if S.w2s[q] >= 0), None)
    lost, used = [], set()
    if p0 is not None or p1 is not None:
        lo = max(0, (p0 if p0 is not None else p1) - 4)
        hi = min(len(S.sw), (p1 if p1 is not None else p0) + len(gone) + 6)
        for x, y in pair(S.sw[lo:hi], gone):
            if x >= 0 and y >= 0:
                used.add(y)
                if S.s2w[lo + x] < 0 and big(S.sw[lo + x]) and S.skip[lo + x] <= -1:   # заголовок пропустить можно
                    lost.append(lo + x)
    kept = S.wt[max(0, k - 8):k + len(gone) + 12]
    own = [w for y, w in enumerate(gone) if y not in used and big(w) and not w.isdigit() and w not in LA.FILLERS
           and not any(like(w, z) >= 0.75 or (len(z) > len(w) and z.startswith(w)) for z in kept)]
    if len(own) < 6 or any(ASIDE.match(w) for w in gone):
        own = []
    return lost, own


def restores(S, cut, lost):
    """Вырез захватил нужное: что вернуть — только то, чего в ролике больше нет. Конец выреза — «А теперь Россия», перечитанное вместе со следующим
    предложением; начало — последние слова прошлой фразы или первое слово нового захода («Удар» перед «тяжёлыми… тяжёлым дроном»); последние
    предложения выреза с пропавшими словами; короткий вырез — целиком. → [(от, до) мс записи, …]."""
    P, (a, b), out = S.P, cut, []
    idx = [i for i in range(P.n) if a - 40 <= P.s[i] < b - 40]
    if not idx or not lost:
        return out
    want = {MP.rkey(S.sw[x]) for x in lost}

    def words(i):
        return tokens(MP.js_str(P.t[i]))

    def lost_n(ii):
        return sum(1 for i in ii for t in words(i) if MP.rkey(t) in want)

    def here(x):
        """Значимое слово сценария x уже звучит в ролике — возвращать его незачем."""
        return big(S.sw[x]) and S.s2w[x] >= 0
    # хвост: слова прямо перед повтором, которые читают сценарий подряд и в ролике не звучат
    sb = next((S.w2s[q] for q in range(S.pos(b - 60), min(len(S.wt), S.pos(b - 60) + 4)) if S.w2s[q] >= 0), None)
    if sb is not None:
        i, x, first = idx[-1], sb - 1, None
        while i >= idx[0] and x >= 0:
            ks = words(i)
            if not ks:
                i -= 1
                continue
            d = next((d for d in range(0, len(ks)) if x - d >= 0 and any(like(t, S.sw[x - d]) >= 0.75 for t in ks)), None)
            if d is None or here(x - d):
                break
            first = i
            x -= len(ks)
            i -= 1
        if first is not None and lost_n(range(first, idx[-1] + 1)):
            out.append((max(a, P.s[first] - 80), b))
    # голова: первые слова выреза, которые продолжают прошлую фразу, — до слова, которое дальше перечитано
    q = S.pos(a - 60) - 1
    sa = S.w2s[q] if 0 <= q < len(S.wt) else -1
    if sa >= 0:
        i, x, last = idx[0], sa + 1, None
        while i <= idx[-1] and x < len(S.sw):
            tk = words(i)
            if not tk:
                i += 1
                continue
            if like(tk[0], S.sw[x]) < 0.75 or here(x):
                break
            last = i
            x += len(tk)
            i += 1
        if last is not None and lost_n(range(idx[0], last + 1)):
            out.append((a, min(b, P.s[last + 1] - 80 if last + 1 < P.n else b)))
    # предложения в конце выреза, где есть все пропавшие слова: порядок мог быть и не как в сценарии («Коротко о вчерашнем. Взрыв в Сербии»)
    for i in reversed(idx[1:]):
        if b - P.s[i] > 9000:
            break
        if MP._ENDQ.search(MP.js_str(P.t[i - 1])) or P.s[i] - P.e[i - 1] >= 400:
            if {MP.rkey(t) for z in range(i, idx[-1] + 1) for t in words(z)} >= want:
                out.append((max(a, P.s[i] - 80), b))
                break
    if b - a <= 4000:
        out.append((a, b))
    return list(dict.fromkeys((int(x), int(y)) for x, y in out if y - x >= 120))


def alike(a, b):
    """Похожесть двух записей одного звука: «кономики» и «экономических»."""
    return difflib.SequenceMatcher(None, MP.lat2cyr(a), MP.lat2cyr(b)).ratio()


def slip(a, b):
    """Оговорка в один звук: «сети» — «Сечи» (в слове от 8 букв — в два)."""
    n, m = len(a), len(b)
    if a.isdigit() or b.isdigit() or min(n, m) < 4 or abs(n - m) > 1 or a[0] != b[0]:      # «за такой атакой» — не оговорка
        return False
    row = list(range(m + 1))
    for i in range(1, n + 1):
        prev, row = row, [i] + [0] * m
        for j in range(1, m + 1):
            row[j] = min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + (a[i - 1] != b[j - 1]))
    return row[m] <= (2 if min(n, m) >= 8 else 1)


def double(w, kept, near):
    """Двойник вырезаемого слова w среди оставшихся kept: то же слово (или та же основа), целое слово вместо обрывка, оговорка в один звук,
    которую сценарий (near) исправляет. Число — только точно такое же (или хвост целого числа сценария: «280… 80»). → номер в kept или −1."""
    for k, z in enumerate(kept):
        if w.isdigit() or z.isdigit() or w in NEG:
            if w == z or (w == '1' and z.startswith('одн')) or (w.isdigit() and z in near and len(z) > len(w) >= 2 and z.endswith(w)):
                return k
        elif w == z or (len(w) >= 3 and MP.rkey(w) == MP.rkey(z)) or (len(w) >= 2 and len(z) > len(w) and z.startswith(w)):
            return k
    if not w.isdigit() and w not in NEG and not any(like(w, z) >= 0.9 for z in near):
        for k, z in enumerate(kept):
            if z in near and slip(w, z):
                return k
    return -1


def judge_joint(S, pl, got):
    """Склейка: оставить вырез как есть или вернуть часть. pl — место из places(), got — услышанное по вариантам."""
    v0 = pl['variants'][0]
    exp = pl['exp']
    base = clean(S, v0['segs'], got[0], pl['b'], exp, pl['x0'], pl['x1'])
    res = dict(kind='joint', pick=0, **base)
    lost = [S.sw[x] for x in pl['lost']]
    if lost and exp:
        ex, best = S.sw[max(0, exp[0] - 16):exp[1] + 4], None      # с запасом: вместе с «Теперь сам обмен» возвращается и прочитанный заголовок перед ним
        w0 = [z[0] for z in got[0]]
        res['scores'] = [round(score(ex, g)['score'], 1) for g in got]
        for k in range(1, len(got)):
            v, wk = pl['variants'][k], [z[0] for z in got[k]]
            c = [clean(S, v['segs'], got[k], t, exp, pl['x0'], pl['x1']) for t in v['back'][0]]
            if not all(z['ok'] for z in c):
                continue
            new = [wk[y] for x, y in pair(w0, wk, free=False) if x < 0 and y >= 0]      # что вернулось в ролик
            gain = [w for w in lost if any(like(w, z) >= 0.75 for z in new)]
            alien = [w for w in new if big(w) and not any(like(w, z) >= 0.75 for z in ex)]      # не из сценария
            twice = [w for w in new if big(w) and sum(like(w, z) >= 0.9 for z in wk) > max(1, sum(like(w, z) >= 0.9 for z in ex))]
            if len(gain) * 2 < len(lost) or not gain or alien or twice:
                continue
            mark = (len(gain), res['scores'][k], v['back'][0][0] - v['back'][0][1])      # всё пропавшее; ближе к сценарию; короче
            if best is None or mark > best:
                best = mark
                res.update(pick=k, ok=True, text=c[0]['text'], why='вернул: «%s»' % ' '.join(gain[:8]))
        if best is None and len(lost) >= (1 if pl['b'] - pl['a'] <= 3000 else 2):
            res.update(ok=False, why='вместе с повтором вырезано: «%s»' % ' '.join(lost[:8]), lost=True)
    if res['pick'] == 0 and pl['own']:
        res.update(ok=False, why='вырезаны твои слова: «%s»' % ' '.join(pl['own'][:8]), lost=True)
    return res


def stitch(a, b, c0, c1, segs):
    """Услышанное с вырезом (b), а вдали от него — как в прослушивании без выреза (a): звук там один и тот же, а модель каждый раз слышит край
    кусочка чуть иначе («21-го» и «2X1-го»), и правильный вырез проигрывал из-за чужой ошибки. Берём стык по одинаковым словам не ближе 1,2 с
    и четырёх слов от места."""
    ib = [y for y, g in enumerate(b) if g[2] < c0]
    ia = [y for y, g in enumerate(b) if g[2] >= c1 - 60]

    def same(ys):
        for y in ys:
            x = next((x for x, g in enumerate(a) if g[0] == b[y][0] and abs(g[2] - b[y][2]) <= 200), None)
            if x is not None:
                return x, y
        return None
    p = same([y for y in reversed(ib[:-4]) if b[y][2] <= c0 - 1200])
    q = same([y for y in ia[4:] if b[y][2] >= c1 + 1200])
    out = [(z[0], z[1], z[2], to_clip(segs, z[2])) for z in a[:p[0]]] + b[p[1]:] if p else list(b)
    if q:
        d = len(out) - len(b)
        out = out[:q[1] + d] + [(z[0], z[1], z[2], to_clip(segs, z[2])) for z in a[q[0]:]]
    return out


def twice(pl, got, ex):
    """GigaAM часто пишет повторённое слово один раз: лишнего в тексте нет, а повтор в звуке есть. Признак: и как есть, и без первого раза,
    и без второго слышно одно и то же, слово в слово, — значит, оно целиком сказано дважды. Половинки одного слова так не звучат
    (и сюда не попадают — whole). → номер варианта, где вырезан первый раз, или 0."""
    if not pl.get('dbl'):
        return 0

    def much(v, gap):
        """Вырез правда убирает один раз целиком: без кусочка в 120 мс «сказал» слышно так же, и это ничего не доказывает."""
        return v['cuts'][0][1] - v['cuts'][0][0] >= 0.65 * gap
    probe = [k for k, v in enumerate(pl['variants']) if v.get('probe') and much(v, pl['gaps'][1])]
    lo, hi = pl['dbl'][0] - pl['exp'][0], pl['dbl'][1] - pl['exp'][0]

    def full(k):
        m = match_text(ex, got[k])
        at = {x: y for y, x in m['of'].items()}
        need = [x for x in range(max(0, lo - 2), min(len(ex), hi + 2)) if big(ex[x]) or lo <= x < hi]
        if len(need) < 3 or any(x not in at for x in need):
            return False
        ys = [at[x] for x in need]
        return not any(min(ys) <= y <= max(ys) for y in m['more']) and all(
            like(ex[x], got[k][at[x]][0]) >= 0.9 and got[k][at[x]][1] >= 0.5 for x in range(max(0, lo), hi))
    if not full(0) or not any(full(k) for k in probe):
        return 0
    # …и каждый раз отдельно, без соседей, слышно это же слово: по соседям модель достраивает и половинку («Мартин ска|зал, что», «Новый год|…»)
    want = ''.join(tokens(pl.get('words')))       # одной строкой: первую букву кусочка модель часто пишет отдельно («С ам.»)

    def alone(g):
        w = ''.join(z[0] for z in g)
        m = difflib.SequenceMatcher(None, w, want, autojunk=False)
        return m.ratio() >= 0.85 or m.find_longest_match(0, len(w), 0, len(want)).size >= 0.85 * len(want)       # и с хвостом следующего слова
    if not all(alone(got[k]) for k, v in enumerate(pl['variants']) if v.get('solo')):
        return 0
    return next((k for k, v in enumerate(pl['variants']) if v.get('cuts') and not v.get('probe') and much(v, pl['gaps'][0]) and full(k)), 0)


def judge_left(S, pl, got):
    """Остаточный повтор: как есть (вариант 0) или с вырезом. Вырезаем, только если с вырезом слышен ровно сценарий, без выреза
    повтор слышен, ни одно слово сценария не пропало, а у каждого вырезанного слова рядом остался двойник."""
    exp = pl['exp']
    res = {'kind': 'left', 'pick': 0, 'ok': False}
    if not exp or len(got[0]) < 4:
        return dict(res, why='мало слов вокруг')
    ex = S.sw[exp[0]:exp[1]]
    got = [glue(g, ex) for g in got]
    A = score(ex, got[0])
    segs = pl['variants'][0]['segs']
    lo, hi = to_clip(segs, pl['a']) - 700, to_clip(segs, pl['b']) + 1200
    extra = [got[0][y][0] for y in A['more'] if lo <= got[0][y][3] <= hi]
    res['text'] = ' '.join(g[0] for g in got[0] if lo - 1200 <= g[3] <= hi + 1200)
    if not extra:
        k = twice(pl, got, ex)
        if k:
            return dict(res, pick=k, ok=True, by='сказано дважды')
        return dict(res, ok=True, why='повтора не слышно')
    miss_a = {x for x in A['miss'] if big(ex[x])}
    near_a = [got[0][y][0] for y in A['more']]
    for w in tokens(pl.get('words')):
        if w in near_a:
            near_a.remove(w)
    best, top, why = 0, 0.0, 'с вырезом не лучше'
    for k in range(1, len(got)):
        v, g = pl['variants'][k], got[k]
        if len(g) < 3 or v.get('probe') or v.get('solo'):
            continue
        c0, c1 = v['cuts'][0]
        g = got[k] = stitch(got[0], g, c0, c1, v['segs'])
        B = score(ex, g)
        reg, _k = region(g, to_clip(v['segs'], c1), 3)
        # что ушло из звука: слова внутри выреза и слова, которых с вырезом больше не слышно
        both = pair([z[0] for z in got[0]], [z[0] for z in g], free=False)
        out = [z[0] for z in got[0] if c0 - 60 <= z[2] < c1 - 60]
        # осталось: слово стоит до выреза, звук его никуда не делся, а с вырезом модель его не пишет — склеила с повтором («поражена |
        # поражены российские»); вырез внутри числа («шестьсот | тридцать девять» из двух заходов) — тоже не чисто
        rest = [z[0] for z in got[0] if c0 - 700 <= z[2] < c0 - 140 and not any(abs(u[2] - z[2]) <= 220 for u in g)]
        rest += [z[0] for z in g if len(z) > 4 and z[3] < to_clip(v['segs'], c1) - 20 <= z[4]]
        gone = out + [got[0][x][0] for x, y in both if x >= 0 and y < 0 and got[0][x][0] not in out and c0 - 500 <= got[0][x][2] < c1 + 900]
        if not gone:
            why = 'в вырезе слов не слышно'
            continue
        # двойник первого слова — только ПОСЛЕ склейки: режем брошенный заход, а не слова, сказанные ещё раз для выразительности («семь погибших.
        # Семь.»). Хвост захода может стоять и прямо перед ней: «на число: | 639 дронов за один. Обратите внимание на число | 639 дронов»
        k0 = _k
        while _k > 0 and g[_k - 1][3] >= to_clip(v['segs'], c1) - 200:      # модель ставит слово чуть раньше, чем оно началось
            _k -= 1
        after, before = [z[0] for z in g[_k:_k + len(gone) + 4]], [z[0] for z in g[max(0, _k - len(gone)):_k]]
        last, first, lost, worse = 0, 99, '', ''
        plain = tokens(pl.get('words'))
        wrote = [u for u in plain if not u.isdigit() and u not in NEG and len(u) >= 3]
        solid = [w for w in gone if (big(w) and w not in EMPTY) or w in NEG]
        for w in gone:
            if w not in solid:
                if not solid and not any(same_start(gone, after[d:]) or (len(gone) <= len(plain) and same_start(plain, after[d:]) and alike(''.join(gone), ''.join(plain)) >= 0.5)
                                         for d in range(k0 - _k + 1)):
                    lost = lost or w      # одни короткие: «В | В Шевченковском», но не «на | ссылке на Фонтанку»
                continue
            j = double(w, after, ex)
            if j < 0 and not w.isdigit() and w not in NEG:       # ослышалась на обрывке («кономики») — берём слово расшифровки («экономических»)
                j = next((x for x in (double(u, after, ex) for u in wrote if alike(w, u) >= 0.6 or (len(w) >= 3 and w in u)) if x >= 0), -1)
            if j < 0 and first < 99 and double(w, before, ex) >= 0:
                continue
            if j < 0:
                lost = lost or w
                continue
            last, first = max(last, j), min(first, j)
            e = ex[B['of'][_k + j]] if _k + j in B['of'] else ''
            if e and like(w, e) > like(after[j], e) + 0.15:      # первый раз сказано вернее (окончание не в счёт)
                worse = worse or w
        # до склейки чужая ошибка (она есть и без выреза) вырезу не в вину; сам повтор после склейки — ровно сценарий, ни одного лишнего слова:
        # «война может закончиться, а может и НЕ закончиться» — не дубль, вырез перевернул бы смысл
        reg = range(reg.start, min(len(g), _k + last + 2))      # и слово сразу за повтором: «легко захватить, да, захватят ОН» — не чистый повтор
        more = [g[y][0] for y in B['more'] if y in reg and (y >= _k or not any(g[y][0] == u or alike(g[y][0], u) >= 0.75 for u in near_a))]
        low = [g[y][1] for y in reg]
        xs = [B['of'][y] for y in reg if y in B['of']]
        gap = [ex[x] for x in B['miss'] if xs and min(xs) - 1 <= x <= max(xs) + 1 and ((big(ex[x]) and x not in miss_a) or ex[x] in NEG)]
        # заход начат заново сразу после склейки: «российская… поражены российские», а не «пострадали девять | человек, среди них 9-летняя»
        far = solid and first < 99 and sum(1 for z in after[:first] if big(z)) > 1
        # на месте вырезанного в сценарии стоит другое слово («зарядку» вместо «взрывчатку») — это оговорка, а не повтор
        x0 = max((B['of'][y] for y in range(max(0, _k - 4), _k) if y in B['of']), default=None)
        x1 = min((B['of'][y] for y in range(_k, min(len(g), _k + 3)) if y in B['of']), default=None)
        hole = [ex[x] for x in range(x0 + 1, x1) if big(ex[x]) or x in A['of'].values()] if x0 is not None and x1 is not None else []      # и предлог, если без выреза он слышен
        num = [g[y][0] for y in range(max(0, _k - 2), min(len(g), max(reg.stop, _k + 2))) if y in B['of'] and (g[y][0].isdigit() or ex[B['of'][y]].isdigit())
               and not same_num(g[y][0], ex[B['of'][y]])]      # от «639» остались «39» — это уже другая новость
        if lost:
            why = 'вырез теряет «%s»' % lost
        elif far:
            why = 'это не повтор: «%s» сказано ещё раз, но дальше' % after[first]
        elif hole:
            why = 'на этом месте в сценарии «%s»' % ' '.join(hole[:3])
        elif worse:
            why = 'первый раз сказано вернее: «%s»' % worse
        elif num:
            why = 'с вырезом другое число: «%s»' % num[0]
        elif more:
            why = 'с вырезом лишнее: «%s»' % ' '.join(more[:3])
        elif gap or [x for x in B['miss'] if big(ex[x]) and x not in miss_a and x1 is not None and abs(x - x1) <= 6]:
            why = 'с вырезом пропадает слово'
        elif not low or min(low) < 0.4:
            why = 'неразборчиво на склейке'
        elif B['score'] >= A['score'] + 0.25 * max(1, len(extra)) and (not best or B['score'] - 0.5 * len(rest) > top + 0.2):
            best, top = k, B['score'] - 0.5 * len(rest)
            res.update(pick=k, ok=True, rest=rest, text=' '.join(z[0] for z in g[max(0, _k - 6):_k]) + ' | ' + ' '.join(z[0] for z in g[_k:_k + 6]))
    return res if best else dict(res, why=why, heard=' '.join(extra[:8]))


def restart(a, b, ex):
    """Заход a (услышанные слова) начат заново в b: у каждого значимого слова есть двойник, и первое значимое слово b — двойник одного из них."""
    solid = [w for w in a if (big(w) and w not in EMPTY) or w in NEG]
    if not solid:
        return same_start(a, b)
    at = [double(w, b, ex) for w in solid]
    return min(at) >= 0 and sum(1 for z in b[:min(at)] if big(z)) == 0


def second(S, pl, got):
    """Время слов у расшифровки бывает сдвинуто на полсекунды, и вырез падал не на тот раз: из «Основная экономика, экономия» уходила «экономия».
    Берём повтор прямо из услышанного (как есть) и время слов самого распознавателя. → [(от, до)] мс записи — ещё один вариант, или None."""
    exp = pl['exp']
    if not exp or len(got) < 5:
        return None
    ex = S.sw[exp[0]:exp[1]]
    got = glue(got, ex)
    A, segs = score(ex, got), pl['variants'][0]['segs']
    lo, hi = to_clip(segs, pl['a']) - 1500, to_clip(segs, pl['b']) + 1500
    extra = [y for y in A['more'] if lo <= got[y][3] <= hi]
    w, best = [g[0] for g in got], None
    for i in range(max(0, min(extra) - 4), max(extra) + 1) if extra else ():
        for j in range(i + 1, min(len(got) - 2, i + 9)):
            if not any(i <= y < 2 * j - i + 1 for y in extra) or not restart(w[i:j], w[j:j + (j - i) + 3], ex):
                continue
            B = score(ex, got[:i] + got[j:])
            mark = (round(B['score'] - A['score'], 2), i - j)
            if mark[0] >= 0.5 and got[j][2] - got[i][2] >= 160 and (best is None or mark > best[0]):
                best = (mark, i, j)
    return [(got[best[1]][2] - 40, got[best[2]][2] - 40)] if best else None


# ---------- вставки «под вопросом» ----------
def insert_ok(S, marker, at_ms=None):
    """Место вставки верное, если вокруг её метки прочитан сценарий: из 10 значимых слов рядом (6 до, 4 после) нашлись 8+,
    и среди двух ближних с каждой стороны — хотя бы по одному. Слова сравниваются по смыслу записи («50-летняя» = «пятидесятилетняя»)."""
    k = S.at_mark.get(str(marker))
    if k is None:
        return False
    L = [x for x in range(max(0, k - 12), k) if big(S.sw[x])][-6:]
    R = [x for x in range(k, min(len(S.sw), k + 9)) if big(S.sw[x])][:4]
    if len(L) < 3 or len(R) < 2:
        return False
    hit = [x for x in L + R if S.s2w[x] >= 0]
    if len(hit) < 0.8 * len(L + R) or not any(S.s2w[x] >= 0 for x in L[-2:]) or not any(S.s2w[x] >= 0 for x in R[:2]):
        return False
    w = [S.s2w[x] for x in hit]     # слова идут подряд, а не разбросаны по записи
    return max(w) - min(w) <= 40


# ---------- места и варианты ----------
def whole(S, a, b):
    """Слова речи [a, b) и такие же сразу за ними сказаны целиком, а не половинки одного слова: каждый раз занимает своё время — не меньше 42 мс
    на букву и не меньше 0,8 темпа соседей: медленное «сказал» (0,54 с), разделённое пополам, — это 0,71 (лаборатория 22.12, запись 17.12), настоящие
    повторы — 0,89 и больше. Числа — никогда: из «шесть|десят» модель и в одиночку достраивает «60»."""
    P, n = S.P, b - a
    let = sum(len(w) for w in S.wt[a:b])
    if any(w.isdigit() for w in S.wt[a:b]):
        return False
    near = [k for k in list(range(max(0, a - 8), a)) + list(range(b + n, min(len(S.wt), b + n + 8))) if S.wt[k].isalpha()]
    pace = sum(P.e[S.wi[k]] - P.s[S.wi[k]] for k in near) / sum(len(S.wt[k]) for k in near) if near else 70
    return min(P.e[S.wi[z + n - 1]] - P.s[S.wi[z]] for z in (a, b)) >= max(120 if let > 2 else 60, 42 * let, 0.8 * min(pace, 100) * let)


def places(S, joints=()):
    """Что слушать: склейки дублей (как есть / вернуть часть) и остаточные повторы (как есть / с вырезом). joints — готовый ролик (проверка
    на прошлом выпуске): времена склеек, которые в нём уже сделаны; слушаем, чисто ли, вернуть там нечего."""
    P, out = S.P, []
    keep = base_keep(P)

    def add(kind, a, b, variants, **kw):
        x0, x1 = edges(P, a, b)
        vs = []
        for v in variants:
            segs = v['solo'] if v.get('solo') else clip(edit(keep, v.get('cuts') or (), v.get('back') or ()), x0, x1)
            if segs and segs not in [z['segs'] for z in vs]:
                vs.append(dict(v, segs=segs))
        if vs:
            out.append(dict(kw, kind=kind, a=a, b=b, x0=x0, x1=x1, variants=vs, exp=expect(S, x0, x1, kw.get('lost') or ())))
    for a, b in spots(P):
        lost, own = lost_words(S, (a, b))
        add('joint', a, b, [{}] + [{'back': [r]} for r in restores(S, (a, b), lost)[:4]], lost=lost, own=own)
    for t in sorted({int(t) for t in joints or ()}):
        add('joint', t, t, [{}], lost=[], own=[])
    for L in leftovers(S):
        cs = []
        for x, y in [(L['a'], L['b'])] + L['alts']:
            i, j = S.wi[x], S.wi[y]
            c0 = max(P.s[i] - 80, P.e[i - 1] if i and P.e[i - 1] <= P.s[i] else 0)
            c1 = P.s[j] - 80
            if c1 - c0 >= 80:
                cs.append((int(c0), int(c1), int(P.s[i])))
        if not cs:
            continue
        vs, m, dbl, gaps = [{'cuts': [c[:2]], 'word': c[2]} for c in cs], L['b'] - L['a'], None, None
        if m <= 4 and L['b'] + m < len(S.wt) and all(like(S.wt[L['a'] + q], S.wt[L['b'] + q]) >= 0.94 for q in range(m)) and whole(S, L['a'], L['b']):
            i, j = S.wi[L['b']], S.wi[L['b'] + m]        # то же самое дважды подряд: ещё вариант — без второго раза
            if P.s[j] - P.s[i] >= 80 and i != S.wi[L['a']]:
                vs.append({'cuts': [(int(P.s[i] - 80), int(P.s[j] - 80))], 'probe': True, 'word': int(P.s[i])})
                dbl = (L['s1'], L['s1'] + m)
                gaps = (P.s[i] - P.s[S.wi[L['a']]], P.s[j] - P.s[i])       # от первого раза до второго и от второго до следующего слова
                if sum(len(w) for w in S.wt[L['a']:L['b']]) >= 3:           # каждый раз — отдельно, без соседей
                    for q, z in ((L['a'], i), (L['b'], j)):
                        end = P.e[S.wi[q + m - 1]] + 80
                        vs.append({'solo': [(int(P.s[S.wi[q]] - 40), int(max(P.s[S.wi[q]] + 120, min(end, P.s[z] - 30))))]})
        add('left', cs[0][0], cs[0][1], [{}] + vs, words=' '.join(S.wt[L['a']:L['b']]), dbl=dbl, gaps=gaps)
    out.sort(key=lambda z: z['a'])
    return out


# ---------- вырез — по тихому месту ----------
def quiet(x, t, lo, hi):
    """Самое тихое место рядом с t (мс записи): 30 мс с наименьшей громкостью в [t + lo, t + hi]; дальше от t — хуже (1 дБ за 25 мс)."""
    import numpy as np
    n = LA.SR // 1000
    a = max(0, int(t + lo))
    y = x[a * n:(int(t + hi) + 30) * n].astype(np.float32)
    if len(y) < 40 * n:
        return int(t)
    c = np.concatenate([[0.0], np.cumsum(y * y, dtype=np.float64)])
    k = np.arange(0, len(y) - 30 * n, 5 * n)
    at = a + k / n + 15
    return int(round(float(at[np.argmin(10 * np.log10((c[k + 30 * n] - c[k]) / (30 * n) + 1.0) + np.abs(at - t) / 25.0)])))


def snap(S, pls, x):
    """Границы новых вырезов — на тихое место между словами: время слов у расшифровки гуляет на 50–150 мс, и вырез задевал бы соседний звук.
    Прежняя граница остаётся запасным вариантом: тихое место могло оказаться за коротким «в»."""
    keep = base_keep(S.P)
    for pl in pls:
        if pl['kind'] != 'left':
            continue
        out, early = [], None
        for v in pl['variants']:
            if v.get('cuts'):
                # начало — не глубже 15 мс в первое слово: у слов без паузы самое тихое место — смычка внутри («о|бороны»), и начало слова осталось бы
                c = [(quiet(x, a, -60, max(0, min(90, v.get('word', a + 90) - 15 - a))), quiet(x, b, -100, 80)) for a, b in v['cuts']]
                segs = clip(edit(keep, c, ()), pl['x0'], pl['x1']) if all(b - a >= 80 for a, b in c) else None
                if segs and max(abs(p - q) for z, w in zip(c, v['cuts']) for p, q in zip(z, w)) > 25:
                    out.append(dict(v, cuts=c, segs=segs))
                    if v.get('probe'):
                        continue
                if not v.get('probe') and v is pl['variants'][1]:
                    a, b = v['cuts'][0]
                    c = [(c[0][0], quiet(x, b - 260, -160, 120))]
                    segs = clip(edit(keep, c, ()), pl['x0'], pl['x1']) if c[0][1] - c[0][0] >= 120 and b - c[0][1] > 60 else None
                    if segs:
                        early = dict(v, cuts=c, segs=segs)
            out.append(v)
        if early:
            out.append(early)
        pl['variants'] = out
    return pls


# ---------- распознать кусочки ----------
_MODEL = {}


def listen(clips, audio, state=None):
    """clips — [[(от, до), …], …] мс записи → для каждого кусочка слова распознавателя {text, start, end, confidence}, время — от его начала.
    audio — файл или уже раскодированный звук (16 кГц, int16)."""
    import numpy as np
    x = LA.decode(audio) if isinstance(audio, str) else audio
    n, parts, sp, at, pads = LA.SR // 1000, [], [], 0, []
    fade = np.linspace(0.0, 1.0, 12 * n, dtype=np.float32)      # как «мягкие склейки» при сборке: стык без щелчка
    for segs in clips:
        t0, pad = at, 400 if sum(b - a for a, b in segs) < 1500 else 0        # одно слово — с тишиной вокруг, иначе модель его теряет
        pads.append(pad)
        if pad:
            parts.append(np.zeros(pad * n, dtype=np.float32))
            at += pad * n
        for k, (a, b) in enumerate(segs):
            y = x[max(0, a * n):b * n].astype(np.float32) / 32768.0
            if len(y) > 2 * len(fade):
                if k:
                    y[:len(fade)] *= fade
                if k + 1 < len(segs):
                    y[-len(fade):] *= fade[::-1]
            parts.append(y)
            at += len(y)
        if pad:
            parts.append(np.zeros(pad * n, dtype=np.float32))
            at += pad * n
        sp.append((t0 / LA.SR, at / LA.SR))
    del x
    m = _MODEL.get(state) or _MODEL.setdefault(state, LA.load(state))       # процесс отдельный: память освободится вместе с ним
    xf, res = np.concatenate(parts), []
    for (t0, _t1), pad, seg in zip(sp, pads, m.recognize_segments(xf, sp, sample_rate=LA.SR, batch_size=LA.BATCH)):
        ws = LA.seg_words(seg)
        off = int(round(t0 * 1000)) + pad
        res.append([dict(w, start=w['start'] - off, end=w['end'] - off) for w in ws])
    return res


# ---------- всё вместе ----------
def decide(S, pls, words, again=None):
    """Приговоры по услышанному: words — слова распознавателя по кусочкам, в порядке clips_of(pls). again(кусочки) — прослушать ещё (вторая попытка)."""
    it, res = iter(words), []
    by = [[next(it) for _v in pl['variants']] for pl in pls]

    def judge(pl, ws):
        got = [heard(w, v['segs']) for w, v in zip(ws, pl['variants'])]
        r = judge_joint(S, pl, got) if pl['kind'] == 'joint' else judge_left(S, pl, got)
        v = pl['variants'][r['pick']]
        return dict(r, a=pl['a'], b=pl['b'], cuts=v.get('cuts') or [], back=v.get('back') or [], words=pl.get('words') or '')
    res = [judge(pl, ws) for pl, ws in zip(pls, by)]
    more = []
    for k, (pl, ws, r) in enumerate(zip(pls, by, res)):
        c = second(S, pl, heard(ws[0], pl['variants'][0]['segs'])) if again and pl['kind'] == 'left' and (not r['ok'] or r.get('rest')) else None
        if c:
            more.append((k, c))
    if more:
        vs = again([(pls[k], c) for k, c in more])
        for (k, _c), (v, w) in zip(more, vs):
            if v:
                pls[k]['variants'].append(v)
                by[k].append(w)
                res[k] = judge(pls[k], by[k])
    for r in res:       # «слышен повтор» на склейке, а соседний вырез («этом» перед «Об этом же саммите») его уже убрал — и проверен на слух
        if r['kind'] == 'joint' and not r['ok'] and not r.get('lost') and any(c0 <= r['a'] + 150 and c1 >= r['b'] - 150 for z in res for c0, c1 in z['cuts']):
            r.update(ok=True, why='поправил соседний вырез')
    return res, by


def clips_of(pls):
    return [v['segs'] for pl in pls for v in pl['variants']]


def result(data, S, res, secs=None, n_clips=0):
    """Приговоры → ear для плана: лишние вырезы, возвраты и готовый список мест для человека (время — уже по новому плану)."""
    cuts = sorted([int(a), int(b)] for r in res if r['kind'] == 'left' for a, b in r['cuts'])
    back = sorted([int(a), int(b)] for r in res if r['kind'] == 'joint' for a, b in r['back'])
    ear = {'v': VERSION, 'cuts': cuts, 'back': back}
    P = MP.Plan(**dict(data, tr=dict(data['tr'], ear=ear)))
    P.run()

    def say(x):
        return ' '.join(str(x or '').split())[:42]

    def put(at, why, prio):
        rv.append({'at_ms': MP.jround(P.to_out(at)), 'why': why, 'prio': prio})
    rv = []
    for a, _b in P.MANUAL:
        put(a, 'твой вырез', 1)
    for r in res:
        if r['ok']:
            if r['back']:        # возврат — редкость (0–5 за выпуск), и промах тут виден зрителю: показываем
                put(r['back'][0][0], str(r.get('why') or 'вернул вырезанное')[:80], 2)
            elif r['cuts'] and r.get('rest'):
                put(r['cuts'][0][0], ('вырезал оговорку — не осталось ли «%s»?' % ' '.join(r['rest']))[:80], 4)
            continue
        if r['kind'] == 'joint':
            put(r['a'], ('вырезал дубль — ' if not r.get('lost') else '') + str(r.get('why') or 'проверь склейку')[:80], 2 if r.get('lost') else 4)
        elif len(r['words'].split()) >= 3:
            put(r['a'], 'похоже на дубль (не вырезал): «%s»' % say(r['words']), 4)
    n_ins = 0
    S1 = Said(P)
    for p in P.inserts:
        if p['conf'] < 0.8 and p['kind'] not in ('chapter', 'stinger'):
            if insert_ok(S1, p['marker']):
                n_ins += 1
            else:
                rv.append({'at_ms': p['at_ms'], 'why': 'вставка №' + p['marker'] + ' — место под вопросом', 'prio': 3})
    rv.sort(key=lambda x: (x['prio'], x['at_ms']))
    J, Lf = [r for r in res if r['kind'] == 'joint'], [r for r in res if r['kind'] == 'left']
    ear['review'] = rv
    ear['stats'] = {'v': VERSION, 'joints': len(J), 'clean': sum(1 for r in J if r['ok']), 'restored': len(back), 'left': len(Lf), 'cut': len(cuts),
                    'inserts_ok': n_ins, 'review': len(rv), 'clips': n_clips, 'secs': secs,
                    'log': [{'at_ms': MP.jround(P.to_out(r['a'])), 'kind': 'вернул' if r['back'] else 'вырезал' if r['cuts'] else 'проверь', 'text': str(r.get('why') if r['back'] or not r['cuts'] else r['words'])[:90]}
                            for r in res if r['back'] or r['cuts'] or not r['ok']][:40]}
    return ear


def run(data, audio=None, state=None, hear=None):
    """Весь ход. hear(clips) — подмена распознавателя в тестах. Нечего слушать — тоже итог (вставки проверяются по словам)."""
    t0 = time.time()
    P = MP.Plan(**data)
    P.run()
    S = Said(P)
    pls = places(S, (data.get('tr') or {}).get('joints'))
    if pls and audio is not None and not hear:
        audio = LA.decode(audio) if isinstance(audio, str) else audio
        pls = snap(S, pls, audio)
    clips = clips_of(pls)
    if len(clips) > MAX_CLIPS:        # испорченная запись: слушаем склейки, остаточные повторы — сколько влезет
        pls = [p for p in pls if p['kind'] == 'joint'] + [p for p in pls if p['kind'] == 'left']
        while pls and len(clips_of(pls)) > MAX_CLIPS:
            pls.pop()
        pls.sort(key=lambda z: z['a'])
        clips = clips_of(pls)

    def ears(cl):
        return (hear(cl) if hear else listen(cl, audio, state)) if cl else []

    def again(todo):
        """[(место, вырез)] → [(вариант, слова) или (None, None)]: границы — на тихое место, слушаем только их."""
        keep, vs = base_keep(P), []
        for pl, c in todo:
            if audio is not None and not hear:
                c = [(quiet(audio, a, -120, 40), quiet(audio, b, -120, 40)) for a, b in c]
            sg = clip(edit(keep, c, ()), pl['x0'], pl['x1']) if all(b - a >= 120 for a, b in c) else None
            vs.append({'cuts': [(int(a), int(b)) for a, b in c], 'segs': sg} if sg and sg not in [z['segs'] for z in pl['variants']] else None)
        w = iter(ears([v['segs'] for v in vs if v]))
        return [(v, next(w)) if v else (None, None) for v in vs]
    res, by = decide(S, pls, ears(clips), again)
    ear = result(data, S, res, round(time.time() - t0, 1), sum(len(z) for z in by))
    ear['heard'] = [{'kind': p['kind'], 'a': p['a'], 'b': p['b'], 'pick': r['pick'], 'ok': r['ok'], 'why': r.get('why'), 'words': p.get('words'), 'scores': r.get('scores'),
                     'clips': [dict({'segs': v['segs'], 'cuts': v.get('cuts'), 'back': v.get('back')}, **{q: 1 for q in ('probe', 'solo') if v.get(q)}) for v in p['variants']]}
                    for p, r in zip(pls, res)]
    for h, w in zip([c for e in ear['heard'] for c in e['clips']], [w for z in by for w in z]):
        h['text'] = [[x['start'], x.get('confidence'), x['text']] for x in w]
    return ear


def main(argv):
    if len(argv) < 4 or argv[0] != 'run':
        print('ear.py run <plan_in.json.gz> <звук> <итог.json> [--state DIR]')
        return 2
    state = argv[argv.index('--state') + 1] if '--state' in argv else None
    try:
        with gzip.open(argv[1], 'rt', encoding='utf-8') as f:
            data = json.load(f)
        out = dict(run(data, argv[2], state), status='done', peak_mb=LA._peak_mb())
    except Exception as e:  # noqa — сервер монтажа увидит ошибку и отдаст план без слуха
        out = {'status': 'error', 'error': LA.why(e)[-800:]}
    with open(argv[3] + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False)
    os.replace(argv[3] + '.tmp', argv[3])
    return 0 if out['status'] == 'done' else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
