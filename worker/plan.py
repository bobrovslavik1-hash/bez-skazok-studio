"""«Монтажный план» на Python (22.12, Главный план 10.3, задача 70): сверка записи со сценарием → что вырезать, где ставить вставки,
шортсы, субтитры, главы.

Перенос узла n8n К5 «Монтажный план» (копия — n8n/К5_Монтажный_план.js) ОДИН К ОДНОМУ: на одних данных оба считают одно и то же,
до миллисекунды. Это проверяет worker/tests/plan_parity_test.py (node и Python на настоящих записях и на случайных правках).

Зачем в коде: план лежит рядом с записью, его шаг повторяется отдельно (чекпоинты, worker/steps.py), у него есть тесты,
и он может слушать сам звук, а не только слова расшифровки.

КАК МЕНЯТЬ. Правка плана — здесь и в n8n/К5_Монтажный_план.js одинаково, пока JS остаётся запасным ходом: тест parity упадёт,
если поменять только в одном месте. Округления и порядок сложения дробных чисел — как в JS (jround, выравнивания): от них
зависят ничьи в выравнивании, не «упрощать».

Вход build(): ep — {id, direction_id, script, manual_cuts}; tr — ответ расшифровки {words: [{text, start, end}], local_asr};
ins — строки k_inserts [{marker, kind, path, status, note, spec}]; dirs — строки направлений; au — ответ /audio {screen_share, silences}.
Выход: {episode_id, edl, chapters_text, stats, meta}.
"""
import datetime
import json
import math
import re
from functools import lru_cache

import numpy as np

VERSION = 'p7'   # меняется вместе с правилами плана: старый готовый план (чекпоинт) тогда не подходит

# ---------- мелочи языка: те же правила, что у JS (иначе план разойдётся с узлом n8n) ----------
_WS = '\t\n\x0b\x0c\r \xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff'   # что JS считает пробелом (\s)
_WS_ONE = '\t\n\x0b\x0c\r \xa0\u1680' + ''.join(chr(c) for c in range(0x2000, 0x200b)) + '\u2028\u2029\u202f\u205f\u3000\ufeff'
_WORD = re.compile(r'[^\W_]+')                       # подряд идущие буквы и цифры
_SENT = re.compile('(?<=[.!?…])[%s]+' % _WS)        # граница предложения
_MARK_SP = re.compile(r'[%s]*\[[0-9]+\]' % _WS)     # метка вставки с пробелом перед ней
_MARK = re.compile(r'\[[0-9]+\]')
_MARK_SPLIT = re.compile(r'(\[[0-9]+\])')
_MARK_NUM = re.compile(r'\[([0-9]+)\]')
_DIGITS = re.compile(r'[0-9]+\Z')
_FRAC = re.compile(r'([0-9])[.,][0-9]+')             # 17,1 → 17
_END = re.compile(r'[.!?…]\Z')                      # конец предложения
_ENDQ = re.compile(r'[.!?…][»"]?\Z')
_BREAK = re.compile(r'[.?!…,:;»"]\Z')
_COMMA = re.compile(r'[,;:—–-]\Z')
_VIDEO = re.compile(r'\.(mp4|mov|webm|mkv|m4v)\Z', re.I)
_BRIEF = re.compile(r'[%s]*коротко' % _WS, re.I)
_TG = re.compile(r'https?://(www\.)?t\.me/', re.I)
_MISSING = object()
NOT_READ = ('сюжет не прочитан', 'кусок не прочитан')   # 25.12 (fx_skip_story): почему вставка не встала


def jround(x):
    """Math.round: половина — вверх (в Python round — к чётному)."""
    f = math.floor(x)
    return f + 1 if x - f >= 0.5 else f


def js_str(v):
    """String(v)."""
    if isinstance(v, str):
        return v
    if v is None:
        return 'null'
    if v is _MISSING:
        return 'undefined'
    if v is True:
        return 'true'
    if v is False:
        return 'false'
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e21:
        return str(int(v))
    if isinstance(v, (list, tuple)):
        return ','.join('' if x is None else js_str(x) for x in v)
    if isinstance(v, dict):
        return '[object Object]'
    return str(v)


def js_num(v):
    """Number(v); не число — nan."""
    if v is None or v is False or v == '':
        return 0
    if v is True:
        return 1
    if v is _MISSING or isinstance(v, (list, tuple, dict)):
        return math.nan
    if isinstance(v, (int, float)):
        return v
    s = str(v).strip(_WS_ONE)
    if not s:
        return 0
    if re.fullmatch(r'[+-]?([0-9]+\.?[0-9]*|\.[0-9]+)([eE][+-]?[0-9]+)?', s):
        f = float(s)
        return int(f) if f.is_integer() and abs(f) < 2 ** 53 else f
    return math.nan


def _fin(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _or(v, d):
    """v || d: пустая строка, 0, null, nan, false — берём d (пустой список и словарь в JS — «да»)."""
    if v is None or v is False or v == '' or (isinstance(v, (int, float)) and (v == 0 or v != v)):
        return d
    return v


def _s(d, key):
    """String(d.key) — с «undefined», если ключа нет."""
    return js_str(d.get(key, _MISSING))


def _t(d, key):
    """String(d.key || '')."""
    return js_str(_or(d.get(key), ''))


def _trim(s):
    return s.strip(_WS_ONE)


def _sofia(iso):
    """Время снимка экрана по Софии: «21.12, 13:50» (как toLocaleString ru-RU); не дата — None."""
    try:
        d = datetime.datetime.fromisoformat(js_str(iso).strip().replace('Z', '+00:00'))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=datetime.timezone.utc)
    d = d.astimezone(datetime.timezone.utc)

    def last_sunday(m):
        x = datetime.datetime(d.year, m, 31, 1, tzinfo=datetime.timezone.utc)
        return x - datetime.timedelta(days=(x.weekday() + 1) % 7)
    summer = last_sunday(3) <= d < last_sunday(10)   # летнее время ЕС: последнее воскресенье марта — октября, 01:00 UTC
    return (d + datetime.timedelta(hours=3 if summer else 2)).strftime('%d.%m, %H:%M')


def _add(xs):
    """Сумма по порядку, как reduce в JS (sum() в Python 3.12+ складывает дробные иначе)."""
    r = 0
    for x in xs:
        r += x
    return r


def _cut(s, n):
    """s.slice(0, n): JS считает эмодзи за два знака; половинку эмодзи не оставляем (Postgres её не принимает)."""
    if len(s) <= n // 2 or all(ord(c) < 0x10000 for c in s[:n]):
        return s[:n]
    return s.encode('utf-16-le')[:2 * n].decode('utf-16-le', 'ignore')


def _clean_num(v):
    """Для JSON: целые числа — без «.0» (как пишет JS): отпечатки кусков монтажа не зависят от того, кто считал план."""
    if isinstance(v, float):
        return int(v) if v.is_integer() else v
    if isinstance(v, dict):
        return {k: _clean_num(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_clean_num(x) for x in v]
    return v


# ---------- слова: к одному виду ----------
def norm0(s):
    """Слова строки: строчные, ё → е, только буквы и цифры."""
    return _WORD.findall(js_str(_or(s, '')).lower().replace('ё', 'е'))


# числа: в сценарии их пишут словами («тридцать пять процентов»), в расшифровке — цифрами («35%»). Приводим к одному виду:
# числительные (и порядковые) → цифры, составные — в одно число («трёхсот пятидесяти» = 350, «двадцать третьего» = 23,
# «две тысячи двадцать третьем» = 2023); «процент…», дробную часть («17,1» → 17, «пять с половиной» → 5) убираем.
# Длина списка сохраняется: поглощённые слова становятся '' — номера слов расшифровки не сдвигаются
def _numw():
    m = {}

    def put(v, *ws):
        for w in ws:
            m[w] = v
    put(0, 'ноль', 'нуля', 'нулю', 'нулем')
    put(1, 'один', 'одна', 'одно', 'одного', 'одной', 'одному', 'одним', 'одном', 'одну')
    put(2, 'два', 'две', 'двух', 'двум', 'двумя')
    put(3, 'три', 'трех', 'трем', 'тремя')
    put(4, 'четыре', 'четырех', 'четырем', 'четырьмя')
    put(5, 'пять', 'пяти', 'пятью')
    put(6, 'шесть', 'шести', 'шестью')
    put(7, 'семь', 'семи')
    put(8, 'восемь', 'восьми', 'восемью', 'восьмью')
    put(9, 'девять', 'девяти', 'девятью')
    put(40, 'сорок', 'сорока')
    put(90, 'девяносто', 'девяноста')
    put(100, 'сто', 'ста')
    for i, s in enumerate(('одиннадцат', 'двенадцат', 'тринадцат', 'четырнадцат', 'пятнадцат', 'шестнадцат', 'семнадцат', 'восемнадцат', 'девятнадцат')):
        put(11 + i, s + 'ь', s + 'и', s + 'ью')
    for v, s in ((10, 'десят'), (20, 'двадцат'), (30, 'тридцат')):
        put(v, s + 'ь', s + 'и', s + 'ью')
    for a, b, v in (('пять', 'пяти', 50), ('шесть', 'шести', 60), ('семь', 'семи', 70), ('восемь', 'восьми', 80)):
        put(v, a + 'десят', b + 'десяти', re.sub('ь$', '', a) + 'ьюдесятью')
    put(80, 'восьмьюдесятью')
    put(200, 'двести', 'двухсот', 'двумстам', 'двумястами', 'двухстах')
    put(300, 'триста', 'трехсот', 'тремстам', 'тремястами', 'трехстах')
    put(400, 'четыреста', 'четырехсот', 'четыремстам', 'четырьмястами', 'четырехстах')
    for s, v in (('пят', 500), ('шест', 600), ('сем', 700), ('восьм', 800), ('девят', 900)):
        e = s.replace('восьм', 'восем')
        put(v, e + 'ьсот', s + 'исот', s + 'истам', e + 'ьюстами', s + 'истах')
    return m


NUMW = _numw()
_ORDW = [(re.compile(p), v) for p, v in (
    ('перв', 1), ('втор', 2), ('трет', 3), ('четверт', 4), ('пят', 5), ('шест', 6), ('седьм', 7), ('восьм', 8), ('девят', 9), ('десят', 10),
    ('одиннадцат', 11), ('двенадцат', 12), ('тринадцат', 13), ('четырнадцат', 14), ('пятнадцат', 15), ('шестнадцат', 16), ('семнадцат', 17),
    ('восемнадцат', 18), ('девятнадцат', 19), ('двадцат', 20), ('тридцат', 30), ('сороков', 40), ('пятидесят', 50), ('шестидесят', 60),
    ('семидесят', 70), ('восьмидесят', 80), ('девяност', 90), ('сот', 100))]
_ORDEND = re.compile(r'(ый|ий|ой|ая|ья|ое|ье|ого|ьего|ому|ьему|ым|ьим|ом|ьем|ьей|ую|ью|ые|ьи|ых|ьих|ыми|ьими)\Z')


@lru_cache(maxsize=50000)
def _num_of(w):
    """Числительное → (значение, порядковое ли) или None."""
    v = NUMW.get(w)
    if v is not None:
        return v, False
    if not _ORDEND.search(w):
        return None
    for rx, v in _ORDW:
        if rx.match(w):
            rest = rx.sub('', w, count=1)
            if _ORDEND.search(rest) and len(_ORDEND.sub('', rest, count=1)) <= 1:
                return v, True
    return None


def canon_nums(toks):
    """Числа словами и цифрами — к одному виду; длина списка та же."""
    out, n = list(toks), len(toks)

    def at(i):
        return toks[i] if i < n else ''

    def small(i):   # число до тысячи из слов, начиная с i: [сотни] [десятки|11–19] [единицы]; порядковое — только последним
        v, j, last = 0, i, math.inf
        while j < n:
            x = _num_of(toks[j])
            if not x:
                break
            val, is_ord = x
            cls = 100 if val >= 100 else 10 if val >= 20 else 5 if val >= 10 else 1
            if val == 0 or cls >= last or last == 5:
                break
            v += val
            last = cls
            j += 1
            if is_ord:
                break
        return (v, j) if j > i else None

    i = 0
    while i < n:
        r, digit = small(i), False
        if not r and _DIGITS.match(toks[i]):
            r, digit = (int(toks[i]), i + 1), True
        if not r:
            if toks[i].startswith('процент'):
                out[i] = ''
            i += 1
            continue
        v, j = r
        if not digit and v < 10 and at(j).startswith('тысяч'):   # «две тысячи двадцать третьем» = 2023
            r2 = small(j + 1)
            if r2:
                v, j = v * 1000 + r2[0], r2[1]
        if at(j) == 'целых':   # 17,1 → 17
            j += 1
            r2 = small(j)
            if r2:
                j = r2[1]
            if at(j).startswith(('десят', 'сот', 'тысячн')):
                j += 1
        elif at(j) == 'с' and at(j + 1).startswith('половин'):
            j += 2   # «пять с половиной» → 5 (в расшифровке 5,5 → 5)
        out[i] = js_str(float(v)) if v >= 2 ** 53 else str(v)
        for k in range(i + 1, min(j, n)):
            out[k] = ''
        if at(j).startswith('процент'):
            out[j] = ''
            j += 1
        i = j
    return out


@lru_cache(maxsize=20000)
def _norm_n(s):
    return tuple(x for x in canon_nums(norm0(_FRAC.sub(r'\1', s))) if x)


def norm_n(s):
    """Слова строки, числа — цифрами."""
    return _norm_n(js_str(_or(s, '')))


@lru_cache(maxsize=20000)
def _norm_0(s):
    return tuple(norm0(s))


def norm_0(s):
    return _norm_0(js_str(_or(s, '')))


# ---------- похожесть слов ----------
def lcs(a, b, eq=None):
    """Сколько слов фразы a встретилось в b по порядку (длина общей подпоследовательности)."""
    prev = [0] * (len(b) + 1)
    for x in a:
        row, left = [0], 0
        for j, y in enumerate(b):
            if (x == y) if eq is None else eq(x, y):
                left = prev[j] + 1
            elif prev[j + 1] > left:
                left = prev[j + 1]
            row.append(left)
        prev = row
    return prev[-1]


# нечёткий поиск (запасной): окончания слов и латиница ↔ кириллица («фронт» = «фронты», «ArcelorMittal» = «АрселорМиттал»)
_LAT = {'a': 'а', 'b': 'б', 'c': 'к', 'd': 'д', 'e': 'е', 'f': 'ф', 'g': 'г', 'h': 'х', 'i': 'и', 'j': 'дж', 'k': 'к', 'l': 'л', 'm': 'м', 'n': 'н',
        'o': 'о', 'p': 'п', 'q': 'к', 'r': 'р', 's': 'с', 't': 'т', 'u': 'у', 'v': 'в', 'w': 'в', 'x': 'кс', 'y': 'й', 'z': 'з'}
_LAT_TWO = [(re.compile('ee|ea'), 'и'), (re.compile('oo'), 'у'), (re.compile('sh'), 'ш'), (re.compile('ch'), 'ч'), (re.compile('th'), 'т'),
            (re.compile('ph'), 'ф'), (re.compile('c(?=[eiy])'), 'с')]
_LATIN = re.compile('[a-z]')


@lru_cache(maxsize=50000)
def lat2cyr(w):
    if not _LATIN.search(w):
        return w
    for rx, r in _LAT_TWO:
        w = rx.sub(r, w)
    return _LATIN.sub(lambda m: _LAT[m.group(0)], w)


@lru_cache(maxsize=50000)
def stem(w):
    return lat2cyr(w)[:5]


@lru_cache(maxsize=50000)
def rkey(w):
    """Ключ слова для дублей: латиница → кириллица, гласные свёрнуты, первые 5 букв."""
    x = re.sub('ь|ъ', '', re.sub('[оа]', 'а', re.sub('[йиыеэяю]', 'и', lat2cyr(w))))
    return x if len(x) <= 3 else x[:5]


def same(a, b):
    return a == b or (len(a) >= 4 and len(b) >= 4 and (a.startswith(b) or b.startswith(a)))


def same_l(a, b):   # «сходятся» ≈ «сходится»
    return same(a, b) or (len(a) >= 5 and len(b) >= 5 and a[:4] == b[:4])


# ---------- выравнивания (динамика по строкам: numpy, а цепочка «слева направо» — обычным циклом, чтобы дробные суммы складывались как в JS) ----------
def _chain(first, cells, steps):
    """row[0] = first; row[j] = max(cells[j-1], row[j-1] + steps[j-1])."""
    out, r = [first], first
    add = out.append
    for x, g in zip(cells, steps):
        r += g
        if x > r:
            r = x
        add(r)
    return np.array(out)


def align_back(script, skip, said, back=80, jump=-6.0, extra=-0.6):
    """Вся речь (said — ключи слов) напротив сценария (script — ключи слов, skip — цена пропуска слова сценария) слово в слово,
    но ведущему можно вернуться назад (до back слов). Вернёт таблицу шагов bt и место конца: 0 — слово речи = слово сценария,
    1 — слово сценария пропущено, 2 — лишнее слово речи, 3+k — возврат на k слов."""
    n, m = len(script), len(said)
    where = {}
    for j, k in enumerate(script):
        where.setdefault(k, []).append(j)
    where = {k: np.array(v) for k, v in where.items()}
    bt = np.zeros((m + 1, n + 1), np.uint8)
    prev = _chain(0.0, [-math.inf] * n, skip)
    bt[0, 1:] = 1
    off = np.arange(1, back + 1)
    pad = np.full(back, -math.inf)
    for i in range(1, m + 1):
        d, u = prev[:-1] + -2.0, prev[1:] + extra
        cells = np.maximum(d, u)
        js = where.get(said[i - 1])
        jp = jk = None
        if js is not None:
            s1 = 3.0 if len(said[i - 1]) >= 3 else 1.0
            d[js] = prev[js] + s1
            win = np.concatenate((prev, pad))[js[:, None] + off]   # откуда вернуться: лучшее из prev[j+1 .. j+back], при равных — ближнее
            jk = win.argmax(axis=1)
            jp = (win[np.arange(len(js)), jk] + jump) + s1
            cells[js] = np.maximum(np.maximum(d[js], u[js]), jp)
        row = _chain(float(prev[0]) + extra, cells.tolist(), skip)
        left = row[:-1] + np.asarray(skip)
        best = np.maximum(d, u)
        b = np.where(u > d, 2, 0)
        b = np.where(left > best, 1, b)
        if js is not None:
            best = np.maximum(best, left)
            hit = jp > best[js]
            b[js[hit]] = 3 + jk[hit] + 1
        bt[i, 0] = 2
        bt[i, 1:] = b
        prev = row
    tail = [0.0] * (n + 1)
    for q in range(n - 1, -1, -1):
        tail[q] = tail[q + 1] + skip[q]
    return bt, int(np.argmax(prev + np.array(tail)))


def align_order(words, said, skip=-1.0, extra=-0.6):
    """Слова сценария (words) напротив оставленной речи (said) строго по порядку: точное слово — 3, похожее — 2, другое — −2.
    Вернёт для каждого слова сценария номер слова речи или −1 и сколько слов нашлось."""
    n, m = len(words), len(said)
    uniq = list(dict.fromkeys(said))
    num = {w: k for k, w in enumerate(uniq)}
    inv = np.array([num[w] for w in said])
    by4, bys = {}, {}
    for k, w in enumerate(uniq):
        s = stem(w)
        bys.setdefault(s, []).append(k)
        if len(s) >= 4:
            by4.setdefault(s[:4], []).append(k)
    memo = {}

    def price(w):
        if w not in memo:
            v, s = np.full(len(uniq), -2.0), stem(w)
            for k in bys.get(s, ()):
                v[k] = 2.0
            for k in by4.get(s[:4], ()) if len(s) >= 4 else ():
                if same(s, stem(uniq[k])):
                    v[k] = 2.0
            if w in num:
                v[num[w]] = 3.0
            memo[w] = v
        return memo[w]
    bt = np.zeros((n + 1, m + 1), np.uint8)
    prev = np.array([j * extra for j in range(m + 1)])
    bt[0, 1:] = 2
    steps = [extra] * m
    for i in range(1, n + 1):
        d, u = prev[:-1] + price(words[i - 1])[inv], prev[1:] + skip
        row = _chain(i * skip, np.maximum(d, u).tolist(), steps)
        left = row[:-1] + extra
        bt[i, 0] = 1
        bt[i, 1:] = np.where((d >= u) & (d >= left), 0, np.where(u >= left, 1, 2))
        prev = row
    at, ok, i, j = [-1] * n, 0, n, m
    while i > 0 or j > 0:
        b = bt[i, j] if (i > 0 and j > 0) else (1 if i > 0 else 2)
        if b == 0:
            if price(words[i - 1])[inv[j - 1]] > 0:
                at[i - 1] = j - 1
                ok += 1
            i -= 1
            j -= 1
        elif b == 1:
            i -= 1
        else:
            j -= 1
    return at, ok


# ---------- длина вставок ----------
# (30.11, по разбору выпусков Майкла Наки: фото ~6 с, скрин статьи и цитата — 8–15 с, пока ведущий о них говорит):
# источник держится до конца фразы, в которой стоит якорь, но в границах по виду вставки; соседние вставки и главы потом её подрежут.
HOLD = {'source_media': (8, 12), 'screenshot': (9, 14), 'card': (9, 14), 'quote': (9, 15), 'map': (9, 14), 'number': (6, 9), 'post': (9, 15)}
# длина по времени чтения (03.12, fx_read_time): документ держится, пока текст на нём можно прочитать (≈2,5 слова в секунду + 2 с)
READ_LIM = {'screenshot': (10, 16), 'post': (10, 16), 'quote': (10, 16), 'card': (9, 15), 'source_media': (8, 12), 'wikimedia': (7, 10), 'map': (9, 12), 'number': (6, 9)}
# живое видео (23.12, задача 76, fx_live_video): кусок ролика вырезан заранее под этот сюжет (8–15 с, spec.live.ms) и держится целиком под голос
# ведущего. Фото, архив и сток, которые начались бы посреди него, уходят в запас — их берёт «не дольше 30 с одному в кадре»
LIVE_MAX_MS = 15000
UNDER_LIVE = ('source_media', 'wikimedia', 'stock')
GAP_MS = 1700     # вклейка под «Радар» без паузы
AHEAD = 600       # ≈ 4 минуты речи: дальше от прошлой вставки фразу не ищем (fx_anchor_order)
STINGER = '/data/media/_brand/stinger.mp4'


def head_start(A, WS, s, gap, ends, z):
    """Где начат заголовок, который ведущий читает вслух (28.12; им же пользуются короткие). A — основы слов заголовка; WS, s, gap, ends — слова записи
    подряд: основа, начало (мс), пауза перед словом, конец ли предложения; z — слово, с которого пошёл текст темы. → номер слова (z — заголовок не читал)."""
    n, best = len(A), None
    for y in range(max(0, z - (3 if n == 1 else 26)), z):
        w = WS[y]
        h = next((k for k in range(min(3, n)) if same_l(w, A[k])), -1) if len(w) >= 3 or _DIGITS.match(w) else -1
        if h < 0 or n == 1 and s[z] - s[y] > 4000:
            continue
        win = WS[y:y + n + 3]
        got, own = lcs(A[h:], win, same_l), lcs(A[h:], win[:z - y], same_l)
        if got >= max(min(2, n), math.ceil(n * 0.6)) and own >= (min(2, n) if got * 5 >= n * 4 else max(min(2, n), math.ceil(n * 0.4))) and (best is None or got > best[0] or got == best[0] and h < best[2]):
            best = (got, y, h)
    if best is None:
        return z
    _got, y, left = best

    def back(q, most):       # начало предложения, в котором слово q; дальше most слов — не оно
        j = q
        while j > 0 and q - j <= most and not ends[j - 1]:
            j -= 1
        return j if q - j <= most and (j == 0 or ends[j - 1]) else -1
    if left:
        j = back(y, left)
        if j >= 0:
            left -= y - j
            y = j
            j = back(y - 1, left) if left and y > 0 else -1      # «Ньют. Украинское подразделение…» — первое слово отдельным предложением
            if j >= 0 and (j == 0 or gap[j] >= gap[y]):
                y = j
    return y


class Plan:
    """Один план. Шаги — в том же порядке, что в узле n8n: порядок важен (место поиска, ничьи, общие списки вырезов)."""

    def __init__(self, ep, tr, ins, dirs, au):
        self.ep, self.tr = ep, tr
        self.ins = [r for r in ins or [] if r and _or(r.get('marker'), None) is not None and r.get('status') == 'ok' and _or(r.get('path'), None) is not None]
        sc = ep.get('script')
        self.script = json.loads(sc or '{}') if isinstance(sc, str) else _or(sc, {})
        self.dir = next((d for d in dirs or [] if d and _s(d, 'id') == _s(ep, 'direction_id')), {})
        self.au = au if isinstance(au, dict) else {}
        d = self.dir
        self.CUT_PAUSES, self.CUT_RETAKES = self.fx('cut_pauses'), self.fx('cut_retakes')
        self.HOST_CAM = self.fx('host_on_camera')
        # запись экрана (> 0.25) или камера (< 0.08): меряет сервер монтажа, когда готовит звук для расшифровки
        ss = self.au.get('screen_share')
        self.SCREEN = None if ss is None else js_num(ss)
        self.SPEEDUP = self.fx('fx_speedup') and self.CUT_PAUSES and self.SCREEN is not None and self.SCREEN > 0.25
        self.PAUSE_MS = _or(js_num(d.get('pause_cut_ms', _MISSING)), 700)
        self.KEEP_MS = _or(js_num(d.get('pause_keep_ms', _MISSING)), 150)
        words = [w for w in (tr.get('words') or []) if _or(w.get('text'), None) is not None]
        self.t = [w['text'] for w in words]          # слова записи: текст, начало, конец (мс)
        self.s = [w.get('start') for w in words]
        self.e = [w.get('end') for w in words]
        self.n = len(words)
        if not words:
            raise ValueError('В расшифровке нет слов — проверь запись')
        # переключатель fx_smart_anchors («Вставки по смыслу речи»): выключен — как раньше (числа словами и цифрами — разные слова,
        # надписи без найденной фразы пропускаются)
        self.SMART = self.fx('fx_smart_anchors')
        self.norm = norm_n if self.SMART else norm_0
        self.WT0 = [(norm0(t) or [''])[0] for t in self.t]     # слова как есть — дубли ищем по ним
        self.WT = canon_nums([(norm0(_FRAC.sub(r'\1', js_str(t))) or [''])[0] for t in self.t]) if self.SMART else self.WT0
        self.WS = [stem(w) for w in self.WT]
        self.TK = [rkey(w) if w else '' for w in self.WT]      # числа словами и цифрами — одно (как у вставок)
        self.segs = self.script.get('segments') if isinstance(self.script.get('segments'), list) else []
        self.chaps = self.script.get('chapters') if isinstance(self.script.get('chapters'), list) else []
        self.plan = self.script.get('inserts') if isinstance(self.script.get('inserts'), list) else []
        self.cur = 0

    # --- переключатели направления ---
    def _flag(self, key, default):
        v = self.dir.get(key)
        return default if v is None or v == '' else js_str(v).upper() == 'TRUE'

    def fx(self, key):    # без значения — включено
        return self._flag(key, True)

    def fxn(self, key):   # без значения — выключено (монтаж новостей v2, с 03.12)
        return self._flag(key, False)

    # --- поиск фразы в расшифровке (по порядку слов, с допуском ошибок) ---
    def find_all(self, phrase, a, b, T=None, nf=None):
        T = self.WT if T is None else T
        A = (nf or self.norm)(phrase)[-8:]
        if not A:
            return []
        thr = max(min(2, len(A)), math.ceil(len(A) * 0.6))
        res, L, p, stop = [], len(A) + 2, max(0, a), min(len(T), b)
        second = A[1] if len(A) > 1 else None
        while p < stop:
            if T[p] == A[0] or T[p] == second:
                win = T[p:p + L]
                sc = lcs(A, win)
                if sc >= thr:
                    end = p
                    for k, x in enumerate(win):
                        if x in A:
                            end = p + k
                    res.append({'p': p, 'end': end, 'sc': sc, 'len': len(A)})
                    p = end
            p += 1
        return res

    def find_one(self, phrase, a, look=60, T=None, nf=None):
        found = self.find_all(phrase, a, len(self.WT if T is None else T), T, nf)
        if not found:
            return None
        first = pick = found[0]
        for m in found[1:]:   # повтор фразы рядом = перезапись дубля, берём последний
            if m['p'] - first['p'] <= look and m['sc'] >= first['sc']:
                pick = m
            else:
                break
        return {'first': first, 'pick': pick}

    def find_fuzzy_all(self, phrase, a, strict_first=False, until=None):
        A = [stem(x) for x in self.norm(phrase)[:8]]
        if len(A) < 2:
            return []
        WS, thr, L = self.WS, max(2, math.ceil(len(A) * 0.6)), len(A) + 3
        res, p, stop = [], max(0, a), min(len(WS), until or len(WS))
        while p < stop:
            if same(WS[p], A[0]) or (not strict_first and same(WS[p], A[1])):
                win = WS[p:p + L]
                sc = lcs(A, win, same)
                if sc >= thr:
                    end = p
                    for k, x in enumerate(win):
                        if any(same(y, x) for y in A):
                            end = p + k
                    res.append({'p': p, 'end': end, 'sc': sc, 'len': len(A)})
                    p = end
            p += 1
        return res

    def find_fuzzy(self, phrase, a, strict_first=False, until=None):
        r = self.find_fuzzy_all(phrase, a, strict_first, until)
        return r[0] if r else None

    def text(self, a, b):
        return ' '.join(js_str(x) for x in self.t[max(0, a):b])

    def cut(self, a, b, retake=True):
        """Вырез записи [a, b] мс; retake — дубль (а не пауза)."""
        c = [a, b]
        self.cuts.append(c)
        (self.retakes if retake else self.pauses).append(c)
        return c

    # ================= вырезаем: дубли (перечитанные фразы) и длинные паузы =================
    def find_cuts(self):
        self.cuts, self.retakes, self.pauses = [], [], []   # дубли и паузы отдельно: паузы на записи экрана можно ускорить
        self.sentences = [s for sg in self.segs for s in _SENT.split(_MARK_SP.sub('', _t(sg, 'text'))) if len(norm0(s)) >= 3]
        self.sent_keys = [[k for k in (rkey(x) for x in self.norm(s)) if k] for s in self.sentences]
        # весь текст сценария ключами подряд: то, что повторяется в самом тексте («…по линии фронта. Линия фронта…»), — не дубль (22.12)
        self.seq = ' ' + ' '.join(k for sg in self.segs for k in (rkey(x) for x in self.norm(_MARK.sub(' ', _t(sg, 'text')))) if k) + ' '
        self.sa_found, self.sa_doubt, self.SA = [], [], None
        self.SALIGN = self.fxn('fx_script_align')
        if self.SALIGN:
            try:
                self.SA = self.script_align()
            except Exception:  # noqa — не вышло: дубли как раньше (fx_retake_window)
                self.SA = None
        if self.fx('fx_retake_window'):
            self.retakes_window()
        else:
            self.retakes_old()
        self.retakes_script()
        self.HIDDEN = self.fxn('fx_hidden_pauses')
        self.repeats, self.hidden = [], []
        if self.CUT_RETAKES:
            self.repeats_near()
        if self.HIDDEN and self.CUT_RETAKES:
            self.stumbles()
        self.MANUAL = self.manual_cuts()
        for a, b in self.MANUAL:
            self.cut(a, b)
        self.take_ear()
        self.stinger_places()
        if self.CUT_PAUSES:
            for i in range(self.n - 1):
                if self.s[i + 1] - self.e[i] > self.PAUSE_MS:
                    self.cut(self.e[i] + self.KEEP_MS, self.s[i + 1] - (2100 if i in self.sting_at else self.KEEP_MS), retake=False)

    # 10.12 перечитка до 5 предложений назад (fx_retake_window, без значения — включено; выключено — retakes_old).
    # Было: начало фразы (4 слова) сравнивалось буква в букву и только в 80 словах — «Kyiv Independent со ссылкой» (латиница)
    # и «Киев Индепендентса. Ссылка…» не совпали, оба дубля остались. Теперь слова сравниваются по ключу (латиница → кириллица,
    # гласные свёрнуты, первые 5 букв), окно — до 250 слов и 120 с. Повтор начала предложения считается дублем, только если
    # дальше идёт то же предложение (продолжение похоже) и это не начало соседнего предложения сценария. Вырезается всё от первого
    # прочтения до последнего (обрывки и посторонние слова между ними тоже), остаётся последний дубль.
    def starts_of(self, A, a, b):   # где в записи начинается предложение (первые 6 ключей, 60% по порядку, 2+ слова не короче 3 букв)
        k6 = A[:6]
        if len(k6) < 4:
            return []
        TK, thr, L, res = self.TK, max(3, math.ceil(len(k6) * 0.6)), len(k6) + 2, []
        k0, k1 = k6[0], k6[1]
        for p in range(max(0, a), min(len(TK), b)):
            x = TK[p]
            if not x or (x != k0 and x != k1):
                continue
            j0 = 1 if x == k0 else 2   # начало привязано: следующее слово фразы — в ближайших 3 словах записи
            near = TK[p + 1:p + 4]
            if k6[j0] not in near and k6[j0 + 1] not in near:
                continue
            win = TK[p:p + L]
            sc = lcs(k6, win)
            if sc < thr or sum(1 for k in k6 if len(k) >= 3 and k in win) < 2:
                continue
            if res and (p - res[-1]['p'] <= 1 or (p - res[-1]['p'] <= 4 and x != k0)):   # одно прочтение — одна находка: «то же начало со второго слова» не считаем
                continue   # заново — с первого слова, или не ближе 5 слов
            res.append({'p': p, 'sc': sc})
        return res

    def cont_sc(self, A, p):   # насколько дальше то же предложение
        a = A[:12]
        return lcs(a, self.TK[p:p + len(a) + 3]) / len(a) if a else 0

    # 22.12: брошенная попытка должна начинаться как само предложение. «…вышли бы Зеленский и Залужный. И вот тут не сходится» — общее только «и»:
    # это конец прошлой фразы, а не дубль. С 10.12 так пропадали 2–3 конца фразы за выпуск («и Залужный», «в скандал», «на остановке»). Вырез
    # начинается с первого места, которое похоже на настоящую попытку; нет такого — не режем (вернём место повтора). Не попытка:
    #  • те же слова стоят в сценарии в конце прошлого предложения («…по линии фронта. Линия фронта не застыла»);
    #  • первое значимое слово (не число — их распознаватель путает) — не из начала предложения («в Германии. В следующем году»);
    #  • из первых четырёх значимых слов совпало мало: до 6 слов — больше половины, длиннее (внутри бывают чужие слова) — половина;
    #    два первых подряд те же, что у предложения («Коротко о вчерашнем. Верхняя Салда. Коротко о вчерашнем…») — попытка в любом случае;
    #  • начато со второго слова предложения, а повтор — с первого («Главное за сегодня»): только длинная попытка, совпавшая на 80%.
    def try_start(self, i, A, starts, fp, pp, cur):
        TK = self.TK

        def big(k):
            return len(k) >= 3 or bool(_DIGITS.match(k))
        lead = [k for k in A if big(k)][:2]
        for p in starts:
            if p < fp:
                continue
            if p >= pp:
                break
            if len(A) > 1 and p > 0 and TK[p] == A[1] and TK[p - 1] == A[0]:
                if p <= cur:
                    continue   # это чтение прошлого предложения, оно начинается так же («По данным Генштаба, за сутки… По данным Генштаба, за неделю…»)
                p -= 1     # оборвался так рано, что поиск взял второе слово
            R = [k for k in TK[p:pp] if k]
            words = [k for k in R if big(k)]
            if not words:
                return p   # одни предлоги: «В… в Харькове»
            if len(R) <= 6 and i > 0:
                tail = self.sent_keys[i - 1][-(len(R) + 1):]
                if all(k in tail for k in words):
                    continue
            if len(lead) == 2 and words[:2] == lead:
                return p
            w0 = next((k for k in words if not _DIGITS.match(k)), None)
            if w0 is not None and w0 not in A[:5]:
                continue
            head, zone = words[:4], A[:max(8, len(R) + 4)]
            r = sum(1 for k in head if k in zone) / len(head)
            if TK[p] != A[0] and TK[pp] == A[0] and (len(R) < 4 or r < 0.8):
                continue
            if r > 0.5 or (len(R) > 6 and r >= 0.5):
                return p
        return pp

    def retakes_window(self):
        TK, keys, s, e = self.TK, self.sent_keys, self.s, self.e
        last = len(self.sentences) - 1
        cur = 0
        for i, A in enumerate(keys):
            found = self.starts_of(A, cur, cur + 400)   # сначала рядом (до 400 слов), дальше — только уверенное совпадение
            if not found:
                found = self.starts_of(A, cur + 400, len(TK))
                f = next((k for k, x in enumerate(found) if self.cont_sc(A, x['p']) >= 0.7), -1)
                found = [] if f < 0 else found[f:]
            if not found:
                continue
            first = pick = found[0]
            for m in found[1:]:
                if m['p'] - first['p'] > 250 or s[m['p']] - s[first['p']] > 120000:
                    break
                if m['sc'] < first['sc'] - 1 or self.cont_sc(A, m['p']) < 0.6:
                    continue
                # не начало соседнего предложения сценария (одинаково начинающиеся фразы: «По данным Генштаба…»)
                mine = self.cont_sc(A, m['p']) + 0.05
                if any(self.cont_sc(keys[k], m['p']) > mine for k in range(i + 1, min(last, i + 8) + 1)):
                    continue
                # между дублями ведущий не ушёл дальше чем на 6 предложений вперёд (иначе это не перечитка)
                if any(self.cont_sc(keys[k], x['p']) >= 0.7 for k in range(i + 7, min(last, i + 14) + 1)
                       for x in self.starts_of(keys[k], first['p'] + 1, m['p'])):
                    break
                pick = m
            fp, pp = first['p'], pick['p']
            if pp > fp:
                fp = self.try_start(i, A, [x['p'] for x in found], fp, pp, cur)
            cs = fp   # дубль начат не с первого слова («Киев назвал мою цену… назвал свою цену») — первое слово оставляем
            if TK[pp] != A[0]:
                cs = next((q for q in range(fp, min(pp, fp + 4)) if TK[q] == TK[pp]), fp)
            if self.CUT_RETAKES and pp > cs:
                self.cut(max(s[cs] - 120, e[cs - 1]) if cs > fp else s[cs] - 120, s[pp] - 120)
            cur = pp + 1

    def retakes_old(self):
        cur = 0
        for st in self.sentences:
            r = self.find_one(' '.join(norm0(st)[:4]), cur, 80, self.WT0, norm_0)
            if not r:
                continue
            a, b = r['first']['p'], r['pick']['p']
            if self.CUT_RETAKES and b > a:
                self.cut(self.s[a] - 120, self.s[b] - 120)
            cur = b + 1

    # 18.12 ДУБЛИ ПО СЦЕНАРИЮ (Главный план 5, переключатель fx_script_align «Дубли по сценарию», без значения — выключено).
    # Вся речь выстраивается напротив сценария слово в слово (Витерби), но ведущему можно ВЕРНУТЬСЯ назад (до 80 слов сценария) —
    # это и есть дубль: начал фразу, сбился, прочитал заново. Решает сам текст сценария, а не похожесть начал предложений.
    # Вырез — от начала брошенной попытки до начала новой («последний полный дубль»; обрывки — тоже в вырез). Возврат засчитывается,
    # только если после него ведущий действительно читает сценарий (3+ слова из 5 совпали) и в брошенной попытке было слово того же
    # места. Уверенно — вырез (в нарезку «вырезал дубль»); неуверенно — не режем, а кладём в нарезку «похоже на дубль». Мнение своими
    # словами в сценарии текстом не записано — там возврату не за что зацепиться.
    def script_align(self):
        TK, WS_ = self.TK, self.s
        # слова сценария по порядку: заголовок сюжета (ведущий часто читает его вслух — пропустить его почти бесплатно) и предложения
        S, s_of, skip, seg_at, si = [], [], [], [], 0
        for sg in self.segs:
            seg_at.append(len(S))
            for k in (rkey(x) for x in self.norm(_t(sg, 'heading'))):
                if k:
                    S.append(k)
                    s_of.append(-1)
                    skip.append(-0.15)
            for st in _SENT.split(_MARK_SP.sub('', _t(sg, 'text'))):
                if len(norm0(st)) < 3:
                    continue
                for k in self.sent_keys[si] if si < len(self.sent_keys) else ():
                    S.append(k)
                    s_of.append(si)
                    skip.append(-1.0)
                si += 1
        P = [p for p, k in enumerate(TK) if k]
        n, m = len(S), len(P)
        if n < 20 or not m or n * m > 30e6:
            return None
        bt, j = align_back(S, skip, [TK[p] for p in P])
        pos, jumps = [-1] * m, []        # слово речи → слово сценария; возвраты: (номер слова речи, куда, откуда)
        pos_any = [-1] * m               # то же, но и с несовпавшим словом на месте слова сценария (оговорка «мою / свою»)
        i = m
        while i > 0:
            b = int(bt[i, j])
            if b == 0:
                pos_any[i - 1] = j - 1
                if S[j - 1] == TK[P[i - 1]]:
                    pos[i - 1] = j - 1
                i -= 1
                j -= 1
            elif b == 1:
                j -= 1
            elif b == 2:
                i -= 1
            else:
                pos[i - 1] = pos_any[i - 1] = j - 1
                jumps.append((i - 1, j - 1, j - 1 + (b - 3)))
                i -= 1
                j += (b - 3) - 1
        jumps.reverse()
        last_at = [-1] * n   # слово сценария → где в записи оно прочитано последний раз (номер слова записи)
        for q in range(m):
            if pos[q] >= 0:
                last_at[pos[q]] = P[q]

        def content(q):
            return pos[q] >= 0 and len(S[pos[q]]) >= 3

        def big(q):          # значимое слово речи (не «и», «в», «на»)
            return len(TK[P[q]]) >= 3
        for i, to, _from in jumps:
            # начало брошенной попытки: идём назад по словам, совпавшим со сценарием не раньше места возврата; 5 значимых слов подряд
            # без совпадения (свои слова, мнение) или совпадение раньше места возврата — попытка началась после них
            a, hit, miss = i, 0, 0
            for q in range(i - 1, -1, -1):
                if 0 <= pos[q] < to:
                    break
                if content(q):
                    a, miss = q, 0
                    hit += 1
                elif big(q):
                    miss += 1
                    if miss >= 5:
                        break
                if WS_[P[i]] - WS_[P[q]] > 90000:
                    break
            big_n, lo, hi, qa, qb, cov = 0, 1e9, -1, -1, -1, set()
            for q in range(a, i):
                if big(q):
                    big_n += 1
                x = pos_any[q]
                if x >= to:
                    cov.add(x)
                    lo, hi = min(lo, x), max(hi, x)
                    if qa < 0:
                        qa = q
                    qb = q
            swaps = sum(1 for q in range(qa + 1, qb) if pos_any[q] < 0)   # оговорка («мою» вместо «свою») — слово на месте слова, не пропуск
            # брошенная попытка идёт по сценарию подряд: «может закончиться, а может и НЕ закончиться» — это не дубль (в первом
            # заходе пропущены слова сценария), «Министр финансов предложил поднять… Министр финансов…» — дубль
            gaps = max(0, (hi - lo + 1) - len(cov) - swaps) if hi >= lo else 0
            # повтор читается по сценарию ровно: «война может закончиться, а может И НЕ закончиться» (17.12, свои слова внутри повтора) —
            # не дубль; слово-паразит в длинном повторе допустимо
            extra = 0
            for q in range(i, min(m, i + 40)):
                if pos_any[q] > hi:
                    break
                if pos_any[q] < 0:
                    extra += 1
            nxt = sum(1 for q in range(i, min(m, i + 5)) if content(q))   # после возврата ведущий читает сценарий: из 5 слов речи 3+ совпали (значимые)
            fr, till = WS_[P[a]], WS_[P[i]]
            sec = (till - fr) / 1000
            if a >= i or sec <= 0.25 or sec > 60:
                continue
            dense = hit / big_n if big_n else 0   # брошенная попытка — это сценарий (а не свои слова, случайно совпавшие)
            item = {'from': fr, 'till': till, 'p0': P[a], 'p1': P[i], 'si': s_of[to], 'conf': min(1, (nxt / 5) * 0.5 + min(1, dense) * 0.5)}
            sure = nxt >= 3 and hit >= 1 and dense >= 0.6 and sec <= 30 and gaps <= (1 if hi - lo >= 10 else 0) and extra <= (1 if hi - to >= 5 else 0)
            (self.sa_found if sure else self.sa_doubt).append(item)
        # начало сюжета по выравниванию: самое раннее из последних прочтений первых 12 слов сюжета (заголовок или первая фраза)
        seg_start = []
        for k, a in enumerate(seg_at):
            b = min(seg_at[k + 1] if k + 1 < len(seg_at) else n, a + 12)
            seg_start.append(min((last_at[q] for q in range(a, b) if last_at[q] >= 0), default=-1))
        return {'n': n, 'm': m, 'jumps': len(jumps), 'seg_start': seg_start}

    def retakes_script(self):   # дубли по сценарию дополняют прежние: всё, что нашёл прежний поиск, остаётся; новое — только там, где прежний ничего не вырезал
        if not self.SA:
            return
        old = list(self.retakes)

        def hit_old(r):
            return any(x < r['till'] - 200 and y > r['from'] + 200 for x, y in old)
        self.sa_found = [r for r in self.sa_found if not hit_old(r)]
        self.sa_doubt = [d for d in self.sa_doubt if not hit_old(d) and not any(r['from'] < d['till'] and r['till'] > d['from'] for r in self.sa_found)]
        if self.CUT_RETAKES:
            for r in self.sa_found:
                self.cut(max(r['from'] - 120, self.e[r['p0'] - 1] if r['p0'] > 0 else 0), r['till'] - 120)

    def in_script(self, keys, times=1):
        """Эти слова стоят в сценарии подряд (times — сколько раз): повтор написан автором, это не оговорка."""
        x = ' ' + ' '.join(k for k in keys if k) + ' '
        if len(x) <= 2:
            return False
        n, at = 0, self.seq.find(x)
        while at >= 0 and n < times:
            n, at = n + 1, self.seq.find(x, at + 1)
        return n >= times

    # --- повторы вне сценария (04.12, разбор выпуска Алексом): «перед этим наступлением, перед этим наступлением» и брошенное начало
    # «И, знаете, люди… И знаете, люди…». Сверка со сценарием их не видит: оговорка внутри фразы, свои слова, мнение. Оставляем последнюю
    # попытку. Переключатель — тот же «Резать дубли» (cut_retakes).
    def repeats_near(self):
        T, s, e, N = self.WT0, self.s, self.e, self.n
        K = self.TK if self.HIDDEN else T   # 14.12: «говорит … / говорил …» — по ключам

        def start_ok(i):
            return i == 0 or bool(_BREAK.search(_trim(js_str(self.t[i - 1])))) or s[i] - e[i - 1] >= 250
        i = 0
        while i < N:   # 1) 2–6 слов подряд сказаны дважды (не «меньше и меньше»: нужно 2+ полных слова)
            for n in range(6, 1, -1):
                if i + 2 * n > N or not all(T[i + k] and K[i + k] == K[i + n + k] for k in range(n)):
                    continue
                if sum(1 for x in T[i:i + n] if len(x) >= 4) < 2 or s[i + n] - s[i] > 8000:
                    continue
                if self.in_script(self.TK[i:i + 2 * n]):
                    continue
                self.cut(s[i] - 80, s[i + n] - 80)
                self.repeats.append({'at': s[i], 'kind': 'повтор', 'text': self.text(i, i + 2 * n)})
                i += n - 1
                break
            i += 1
        i = 0
        while i < N - 3:   # 2) начал фразу заново: те же 3 первых слова через 4–30 слов, и попытки похожи (40%+ общих слов)
            t3 = T[i:i + 3]
            if all(t3) and any(len(x) >= 4 for x in t3) and start_ok(i):
                for j in range(i + 4, min(N - 3, i + 30) + 1):
                    if T[j] != t3[0] or T[j + 1] != t3[1] or T[j + 2] != t3[2] or not start_ok(j):
                        continue
                    if s[j] - s[i] <= 15000 and not self.in_script(self.TK[i:i + 3], 2):
                        a, bs = T[i + 3:j], set(T[j + 3:j + 3 + max(4, j - i - 3)])
                        if (sum(1 for x in a if x in bs) / len(a) if a else 1) >= 0.4:
                            self.cut(s[i] - 80, s[j] - 80)
                            self.repeats.append({'at': s[i], 'kind': 'заново', 'text': self.text(i, j + 3)})
                            i = j - 1
                    break
            i += 1

    # 14.12 запинки внутри слова (fx_hidden_pauses, задача 46). AssemblyAI не пишет запинку словами: растягивает одно слово на всё
    # место («пригородной» 4,5 с, «Главное» 4,4 с), тишина и второй заход оказываются внутри слова — по словам их не видно.
    # Сервер монтажа отдаёт карту тишины по самому звуку (/audio → silences, мс записи). Слово дольше нормы
    # (≥ 1 с и в 1,8 раза дольше, чем нужно на его буквы) с тишиной ≥ 0,5 с внутри:
    #  • после тишины внутри слова речи хватает на само слово (≥ 70 % нормы) — слово сказано ещё раз (новые слова расшифровка
    #    написала бы), это второй заход: вырез от начала первого (с начала фразы, если по темпу речи после тишины похоже, что
    #    повторена вся фраза; не через конец предложения, не дальше 8 слов) до конца тишины; слово в конце предложения
    #    («далее.») — не второй заход: после тишины там бывает шорох (порог тишины низкий) или начало следующей фразы;
    #  • иначе — вырезается сама тишина (по 150 мс у краёв, не дальше конца слова и не ближе 150 мс к следующему — паузу
    #    перед «Радаром» и начало следующего слова не трогаем; паузу между словами режет обычное правило).
    # Плюс «X, [пауза ≥ 0,4 с] X» — повтор одного слова (не растянутого): остаётся второй. Нет карты тишины — только повтор слова.
    def stumbles(self):
        t, s, e, TK, N, KEEP = self.t, self.s, self.e, self.TK, self.n, self.KEEP_MS
        sil = []
        try:
            if isinstance(self.au.get('silences'), list):
                sil = [(js_num(x[0]), js_num(x[1])) for x in self.au['silences']]
                sil = [(a, b) for a, b in sil if _fin(a) and b > a]
        except Exception:  # noqa
            sil = []

        def need(x):
            return 75 * sum(len(w) for w in _WORD.findall(js_str(_or(x, '')))) + 120

        def end_s(x):
            return bool(_ENDQ.search(_trim(js_str(_or(x, '')))))

        def stretched(k):
            d = e[k] - s[k]
            return d >= 1000 and d >= 1.8 * need(t[k])
        for i in range(N):
            if not stretched(i):
                continue
            best = None   # самая длинная тишина внутри слова
            for a, b in sil:
                if b <= s[i] or a >= e[i]:
                    continue
                x, y = max(a, s[i]), min(b, e[i])
                if y - x >= 500 and (best is None or y - x > best[1] - best[0]):
                    best = (x, y)
            if best is None:
                continue
            x, y = best
            post = e[i] - y   # речь после тишины внутри слова
            # «Главное, [тишина] главное практическое»: второе «главное» AssemblyAI ставит отдельным словом на 0,1 с — а звук его
            # внутри растянутого первого. Следующее слово с тем же ключом и короче нормы — тоже второй заход этого слова
            twin = i + 1 < N and TK[i] and TK[i + 1] == TK[i] and e[i + 1] - s[i + 1] < 0.6 * need(t[i + 1])
            if twin and x - s[i] >= 150:
                c = self.cut(s[i] - 80, y - 100)
                self.hidden.append({'at': c[0], 'kind': 'второй заход', 'text': js_str(t[i]) + ' … ' + js_str(t[i + 1])})
            elif post >= 0.7 * need(t[i]) and x - s[i] >= 150 and not end_s(t[i]):   # после тишины слово сказано ещё раз (новые слова расшифровка написала бы)
                # (слово в конце предложения — нет: после тишины там может быть шорох или начало следующей фразы — только тишину режем)
                # откуда второй заход: заново начинают с начала фразы (начало предложения, после запятой или паузы ≥ 0,25 с). Речь после
                # тишины = повтор слов от этого места + само слово, второй раз обычно быстрее: темп r = речь после / (первый заход от места
                # + норма слова) в 0,5…1,2 — место подходит; из подходящих — самое дальнее (не через конец предложения, ≤ 8 слов). 14.12:
                # «Днепр, удары по пригородн… [2,6 с] Днепр, удар по пригородной» — после тишины 1,7 с, второй заход быстрее первого
                p = pick = i
                while p > 0 and i - p < 8 and not end_s(t[p - 1]):
                    p -= 1
                    r = post / ((s[i] - s[p]) + need(t[i]))
                    if 0.5 <= r <= 1.2 and (p == 0 or end_s(t[p - 1]) or _COMMA.search(_trim(js_str(t[p - 1]))) or s[p] - e[p - 1] >= 250):
                        pick = p
                    if r < 0.5:
                        break
                c = self.cut(s[pick] - 80, y - 100)
                self.hidden.append({'at': c[0], 'kind': 'второй заход', 'text': self.text(pick, i + 1)})
            else:
                next_s = s[i + 1] if i + 1 < N else e[i] + KEEP   # не дальше конца слова и не в начало следующего
                a, b = x + KEEP, min(e[i] if y >= e[i] - 20 else y - KEEP, next_s - KEEP)
                if b - a >= 200:
                    c = self.cut(a, b, retake=False)
                    self.hidden.append({'at': c[0], 'kind': 'пауза в слове', 'text': t[i]})
        for i in range(N - 1):   # «X, [пауза] X» — повтор одного слова
            if not TK[i] or TK[i] != TK[i + 1] or len(self.WT0[i]) < 4 or stretched(i) or stretched(i + 1) or s[i + 1] - e[i] < 400:
                continue
            if self.in_script(TK[i:i + 2]):
                continue   # «…по инфраструктуре. Инфраструктуре нужен ремонт»
            c = self.cut(s[i] - 80, s[i + 1] - 80)
            self.hidden.append({'at': c[0], 'kind': 'повтор слова', 'text': js_str(t[i]) + ' ' + js_str(t[i + 1])})

    # 14.12 ручные вырезы (задача 46): места, которые Алекс показал по таймкодам готового ролика, — отрезки ЗАПИСИ, мс
    # ([от, до] или {from_ms, to_ms}; из времени ролика переводятся по его плану). Лежат у выпуска (meta.manual_cuts) и переходят
    # на «Пересобрать» той же записи: «Загрузить эпизод» собирает их у всех номеров с тем же файлом на Диске. Нет — всё как раньше.
    def manual_cuts(self):
        try:
            m = self.ep.get('manual_cuts')
            if isinstance(m, str):
                m = json.loads(m or '[]')
            out = []
            for c in m if isinstance(m, list) else []:
                if isinstance(c, list):
                    a, b = (js_num(c[k]) if len(c) > k else math.nan for k in (0, 1))
                elif isinstance(c, dict):
                    a, b = js_num(c.get('from_ms', _MISSING)), js_num(c.get('to_ms', _MISSING))
                else:
                    continue
                if _fin(a) and _fin(b) and b > a:
                    out.append((a, b))
            return out
        except Exception:  # noqa
            return []

    # 22.12 «слух» (fx_ear, worker/ear.py, задача 71): сервер монтажа прослушал склейки и спорные места — вот что ещё вырезать (cuts), что вернуть
    # из вырезанного (back) и какие места остались человеку (review). Нет его — всё как раньше.
    def take_ear(self):
        e = self.tr.get('ear')
        self.EAR = e if isinstance(e, dict) and isinstance(e.get('cuts'), list) and isinstance(e.get('back'), list) and self.CUT_RETAKES else None
        if not self.EAR:
            return
        for x, y in self.EAR['back']:
            for c in list(self.retakes):
                if x >= c[1] or y <= c[0] or (c[0], c[1]) in self.MANUAL:   # твой вырез не отменяем
                    continue
                if x <= c[0]:
                    c[0] = min(y, c[1])
                elif y >= c[1]:
                    c[1] = x
                else:
                    self.cut(y, c[1])
                    c[1] = x
        for a, b in self.EAR['cuts']:
            self.cut(a, b)

    # 05.12 заставка «Радар» (fx_stinger): после холодного открытия (cold_open_end) и перед каждой следующей темой (якорь главы) —
    # только там, где ты сам сделал паузу ≥ 2,3 с: из неё оставляем 2 с тишины, поверх — «Радар» 1,7 с. Паузы нет — «Радара» нет
    # (речь не режем и не накрываем). В начале ролика — «Радар» вместо обычной заставки; помолчал после «запись» до 4 с — он на тишине.
    # 05.12 «Радар» без паузы (fx_stinger_gap): паузы перед темой нет — на границе темы в ленту вклеивается 1,7 с (чёрное + тишина),
    # поверх — «Радар». Речь не режется и не накрывается, ролик на 1,7 с длиннее на каждом переходе. Все времена ниже — с вклейками.
    def seg_idx(self, anchor):
        A = self.norm(anchor)
        if not A:
            return -1
        # 02.01.27 (задача 101): сначала самое длинное совпадение с началом сюжета, потом короче, до трёх слов. Итог начинается как первая новость («Сегодня
        # в 23:01 по Киеву…» — «Сегодня в 23:01 должно начаться…»): по трём словам он принимался за первый сюжет, и шортс о главной новости пропадал
        for n in range(len(A), min(3, len(A)) - 1, -1):
            a = ' '.join(A[:n]) + ' '
            i = next((k for k, x in enumerate(self.seg_plain) if (x + ' ').startswith(a)), -1)   # 28.12: «The New York…» есть и внутри чужого сюжета
            if i >= 0:
                return i
        return next((k for k, x in enumerate(self.seg_plain) if ' '.join(A[:3]) in x), -1)

    def gone(self, i):
        """Слово записи вырезано (дубль, твой вырез)."""
        return any(a <= self.s[i] < b for a, b in self.cuts)

    def headline(self, si, p):
        """Тема начинается там, где ведущий начал читать вслух её заголовок (28.12, задача 96): «Фица в Кремле. Пятая встреча с Путиным. Премьер
        Словакии…». Поиск фразы ждёт первое слово, а его расшифровка и путает («Фицо» — «Фица», NYT — «Ньют», «Одесщина» — «отдащина»): переход с
        названием темы выходил на 2–5 с позже — когда заголовок уже прочитан. Ищем рядом, раньше найденного места p (до 26 оставленных слов): от
        60 % слов заголовка по порядку; непохожие первые слова — вместе с ним. → номер слова, с которого начат заголовок; не читал — p."""
        A = [stem(x) for x in self.norm(_t(self.segs[si], 'heading'))[:12]] if si >= 0 else []
        if not A or not 0 < p < self.n:
            return p
        s, e, n = self.s, self.e, len(A)
        K = [i for i in range(max(0, p - 90), min(self.n, p + n + 3)) if i == p or not self.gone(i)]      # вырезанный дубль не считаем
        y = head_start(A, [self.WS[i] for i in K], [s[i] for i in K], [s[i] - e[i - 1] if i else 0 for i in K], [bool(_END.search(js_str(self.t[i]))) for i in K], K.index(p))
        return K[y]

    def stinger_places(self):
        s, e, N, norm = self.s, self.e, self.n, self.norm
        self.STING = self.fxn('fx_stinger')
        self.F40 = self.fxn('fx_first40')      # 29.12 «Картинка с первой секунды» (задача 101): без заставки и тишины в начале
        self.STING_GAP = self.STING and self.fxn('fx_stinger_gap')
        self.seg_plain = [' '.join(norm(_MARK.sub(' ', _t(sg, 'text')))) for sg in self.segs]
        self.sting_at, self.sting_gap = {}, {}   # номер слова, после которого пауза под «Радар»; номер слова, ПЕРЕД которым вклейка (порядок — как нашлись)
        if not self.STING:
            return

        def gap_at(p):       # 28.12: пауза ушла вместе с вырезанным дублем — считай, её нет
            return s[p] - e[p - 1] if 0 < p < N and not any(a < s[p] - 400 and b > s[p] - 2050 for a, b in self.cuts) else 0

        def left(c):         # первый заход вырезан — места в нём не годятся; других нет — первое оставленное слово после выреза
            q = [x for x in c if not self.gone(x['p'])]
            for x in c if not q else ():
                p = x['p']
                while p < N and self.gone(p):
                    p += 1
                if p < N:
                    q.append(dict(x, p=p))
            return q

        def by_p(c):
            return sorted(c, key=lambda x: x['p'])
        try:
            fr = 0
            if _or(self.script.get('cold_open_end'), None) is not None:   # конец холодного открытия: последние слова фразы-обещания
                a, lim = js_str(self.script['cold_open_end']), jround(N * 0.25)
                c = self.find_all(a, 0, lim, self.WT0, norm_0) + self.find_fuzzy_all(a, 0, False, lim)
                c = [x for x in c if not self.gone(x['end'])] or c
                best = by_p([x for x in c if gap_at(x['end'] + 1) >= 2300])
                if best:
                    self.sting_at[best[0]['end']] = 1
                    fr = best[0]['end'] + 1
                elif self.STING_GAP and c:
                    q = by_p(c)[0]['end'] + 1
                    while q < N and self.gone(q):       # 28.12: начало темы перечитал, первый заход вырезан — переход терялся вместе с ним
                        q += 1
                    if q < N:
                        self.sting_gap[q] = 1
                        fr = q
            # начало каждой следующей темы: якорь главы или её заголовок; из найденных — то место, перед которым ты помолчал ≥ 2,3 с
            for ch in self.chaps[1:]:
                anchor = _t(ch, 'anchor')
                until, si = min(N, fr + 2500), self.seg_idx(anchor)
                c = self.find_all(anchor, fr, until, self.WT0, norm_0) + self.find_fuzzy_all(anchor, fr, False, until)
                H = self.find_fuzzy_all(js_str(self.segs[si]['heading']), fr, True, until) if si >= 0 and _or(self.segs[si].get('heading'), None) is not None else []
                c += [dict(x, h=1) for x in H]
                # 28.12 (задача 96): заголовок прочитан вслух — переход на нём (headline); место вырезано вместе с дублем — берём оставленное
                c += [dict(x, p=q, h=1) for x in list(c) for q in [self.headline(si, x['p'])] if q != x['p']]
                c = left(c)
                # похожие слова бывают и в прошлой теме («…писала The New York Times ещё летом») — верим месту, где тема начинается по выравниванию речи
                q = self.SA['seg_start'][si] if self.SA and si >= 0 else -1
                if q >= fr:
                    c = [x for x in c if q - 4 <= x['p'] <= q + 25] or c
                ok = by_p([x for x in c if gap_at(x['p']) >= 2300])
                if ok:
                    self.sting_at[ok[0]['p'] - 1] = 1
                    fr = ok[0]['p'] + 1
                elif c:
                    f = by_p(c)[0]
                    if not f.get('h'):       # похожие на якорь слова в конце прошлой темы («Украину-то подогнать. Итак, МВФ…») — заголовок рядом точнее
                        f = next((x for x in by_p(c) if x.get('h') and f['p'] < x['p'] <= f['p'] + 12 and x['sc'] * f['len'] > f['sc'] * x['len']), f)
                    if self.STING_GAP and f['p'] > 0:
                        self.sting_gap[f['p']] = 1
                    fr = f['p'] + 1
        except Exception:  # noqa
            self.sting_at, self.sting_gap = {}, {}

    # ================= что остаётся от записи и время в готовом ролике =================
    def timeline(self):
        s, e, N = self.s, self.e, self.n
        self.full = [max(0, s[0] - (3800 if self.STING and not self.F40 else 250)), e[N - 1] + 400]
        merged = []
        for a, b in sorted(self.cuts, key=lambda c: c[0]):
            if b <= a:
                continue
            if merged and a <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        self.merged = merged
        keep, pos = [], self.full[0]
        for a, b in merged:
            if a > pos:
                keep.append((pos, min(a, self.full[1]), 1))
            pos = max(pos, b)
        if pos < self.full[1]:
            keep.append((pos, self.full[1], 1))
        keep = [k for k in keep if k[1] - k[0] >= 200]
        # ожидание на записи экрана: молчание дольше 2 с не вырезаем, а показываем в 3 раза быстрее (сервер монтажа ставит «×3»)
        speed = []
        if self.SPEEDUP:
            for pa, pb in self.pauses:
                if pb - pa < 2000 or any(ra < pb and rb > pa for ra, rb in self.retakes):
                    continue
                a, b = math.ceil(pa / 100) * 100, math.floor(pb / 100) * 100   # кратно 100 мс (3 кадра): звук и картинка не разъезжаются
                if b - a < 1500:
                    continue
                speed += [(a, a + 12000, 3), (b - 12000, b, 3)] if b - a > 24000 else [(a, b, 3)]
        self.speed_segs = speed
        if speed:
            keep = sorted(keep + [x for x in speed if not any(k[0] < x[1] and k[1] > x[0] for k in keep)], key=lambda k: k[0])
        self.keep = keep
        # вклейки под «Радар»: T — время в записи между последним словом прошлой темы и первым словом новой; h — где в ролике без вклеек
        gaps = []
        for p in self.sting_gap:
            if 0 < p < N and self.in_keep(s[p]):
                a, b = e[p - 1], s[p]
                gaps.append(b - 120 if b - a > 240 else (a + b) / 2)
        gaps = [(T, self.to_out_h(T)) for T in sorted(gaps)]
        self.GAPS = [g for i, g in enumerate(gaps) if g[1] > 5000 and (i == 0 or g[1] - gaps[i - 1][1] > 20000)]   # не в самом начале и не чаще раза в 20 с
        self.total = _add((b - a) / sp for a, b, sp in keep) + len(self.GAPS) * GAP_MS

    def to_out_h(self, t):
        """Время записи → время ролика без вклеек."""
        acc = 0
        for a, b, sp in self.keep:
            if t < a:
                return acc
            if t <= b:
                return acc + (t - a) / sp
            acc += (b - a) / sp
        return acc

    def to_out(self, t):
        """Время записи → время готового ролика (с вклейками под «Радар»)."""
        x = self.to_out_h(t)
        for T, _h in self.GAPS:
            if t >= T:
                x += GAP_MS
        return x

    def in_keep(self, t):
        return any(sp == 1 and a <= t <= b for a, b, sp in self.keep)

    # ================= вставки: появляются, когда ведущий начинает фразу-якорь (в оставленном дубле) =================
    def phrase_end(self, p):
        return next((k for k in range(p, min(self.n, p + 60)) if _END.search(js_str(self.t[k]))), min(self.n - 1, p + 25))

    def hold_ms(self, kind, it, end_idx, at_ms):
        base = jround((_or(js_num(it.get('seconds', _MISSING)), 6)) * 1000)
        lim = (READ_LIM.get(kind) if self.READ else None) or HOLD.get(kind)
        if not (self.LONG or self.READ) or not lim:
            return base
        want = jround(self.to_out(self.e[self.phrase_end(end_idx)])) + 400 - at_ms   # до конца фразы и ещё чуть-чуть
        q = len(self.norm(it.get('quote'))) if kind == 'quote' else 0
        if q:
            want = max(want, jround(q / 2.6 * 1000) + 1500)     # цитату успеть прочитать глазами
        text = ''
        if self.READ:
            text = {'post': lambda: it.get('post_text'), 'quote': lambda: it.get('quote'), 'screenshot': lambda: _or(it.get('quote'), it.get('anchor')),
                    'card': lambda: ' '.join(js_str(x) for x in (it.get('source_title'), it.get('quote')) if _or(x, None) is not None)}.get(kind, lambda: '')()
        rw = len(self.norm(text)) if self.READ else 0
        if rw:
            want = max(want, jround(rw / 2.5 * 1000) + 2000)
        return max(lim[0] * 1000, min(lim[1] * 1000, max(want, base)))

    @staticmethod
    def spec_of(file):
        sp = file.get('spec')
        return json.loads(sp or '{}') if isinstance(sp, str) else _or(sp, {})

    def card_words(self, kind, it):
        """23.12 (задача 78, fx_short_inserts) «Вставки в шортсах»: слова цитаты, цифры и поста едут вместе со вставкой — в шортсе из них своя карточка 9:16."""
        if not self.fxn('fx_short_inserts') or kind not in ('quote', 'number', 'post'):
            return {}
        v = {}
        for k, f in (('quote', 'quote'), ('label', 'label'), ('number', 'number'), ('post_text', 'post_text'), ('channel', 'channel'), ('lang', 'lang'), ('source', 'source_name'), ('date', 'source_date')):
            s = _cut(js_str(_or(it.get(f), '')), 600)
            if s:
                v[k] = s
        return {'v': v}

    @staticmethod
    def live_ms(spec):
        """Длина куска живого видео, мс (spec.live.ms); 0 — обычная вставка."""
        lv = spec.get('live') if isinstance(spec, dict) else None
        v = js_num(lv.get('ms', _MISSING)) if isinstance(lv, dict) else 0
        return min(LIVE_MAX_MS, jround(v)) if v > 0 else 0

    def put(self, it, file, r, conf=None):
        spec, kind = self.spec_of(file), file.get('kind')
        badge = _or(spec.get('badge'), '')
        if kind == 'screenshot' and self.fxn('fx_clean_shots'):   # чистые скрины: у поста Telegram подписи нет, у статьи — только источник
            badge = '' if _TG.match(_t(spec, 'url')) else ('Источник: ' + js_str(spec['source']) if _or(spec.get('source'), None) is not None else '')
        elif kind == 'screenshot' and _or(spec.get('captured_at'), None) is not None:
            at = _sofia(spec['captured_at'])
            if at:
                badge = js_str(badge) + ' · снято ' + at
        pick = r['pick']
        if conf is None:
            conf = jround((pick['sc'] / max(1, pick['len'])) * 100) / 100   # доля слов якоря, найденных в речи
        at_ms = max(0, jround(self.to_out(self.s[pick['p']])) - 200)
        live = self.live_ms(spec) if kind == 'source_media' else 0
        self.placed.append(dict({'marker': _s(it, 'marker'), 'kind': kind, 'path': file.get('path'), 'at_ms': at_ms, 'dur_ms': live or self.hold_ms(kind, it, pick['end'], at_ms),
                                 'layout': 'full' if (kind == 'source_media' or not self.HOST_CAM) else 'full_pip', 'badge': badge, 'conf': conf}, **({'live': True} if live else {}), **self.card_words(kind, it)))
        self.pos_of[_s(it, 'marker')] = pick['p']

    def miss(self, it, why):
        self.missed.append(dict({'marker': it['marker']} if 'marker' in it else {}, why=why))

    def marks(self):
        """Метка → сколько слов сценария перед ней; и сколько слов всего (без мнения)."""
        at, n = {}, 0
        for sg in self.segs:
            for part in _MARK_SPLIT.split(_t(sg, 'text')):
                mm = _MARK_NUM.fullmatch(part)
                if mm:
                    at[mm.group(1)] = n
                else:
                    n += len(self.norm(part))
        return at, n

    # вставки по месту в тексте (03.12, fx_anchor_order «Вставки по месту в тексте»): фразу ищем не дальше ~4 минут речи от прошлой
    # найденной вставки, а из нескольких совпадений берём ближайшее к месту, где вставка стоит по тексту сценария (сколько слов от прошлой
    # вставки). Раньше одна фраза, которую расшифровка записала иначе («The Moscow Times» → «Замосковтайм»), находилась на 13 минут дальше
    # («Об этом пишет The Moscow Times» в другом сюжете) — и 30 следующих вставок пропускались, хотя в записи они были дословно (выпуск 03.12)
    def find_near(self, it):
        found = self.find_all(_or(it.get('anchor'), ''), self.cur, min(self.n, self.cur + AHEAD))
        if not found:
            return None
        mk, lm = _s(it, 'marker'), self.last_mk
        exp = self.cur + max(0, self.mark_w[mk] - (self.mark_w[lm] if lm is not None and lm in self.mark_w else 0)) * self.per_w if mk in self.mark_w else self.cur
        best = found[0]
        for b in found[1:]:
            if abs(b['p'] - exp) - b['sc'] * 3 < abs(best['p'] - exp) - best['sc'] * 3:
                best = b
        pick = best
        for m in found:
            if m['p'] <= best['p']:
                continue
            if m['p'] - best['p'] <= 80 and m['sc'] >= best['sc']:   # повтор фразы рядом = дубль, берём последний
                pick = m
            else:
                break
        return {'first': best, 'pick': pick}

    # 05.12 СКВОЗНОЕ ВЫРАВНИВАНИЕ (переключатель fx_align «Вставки по сквозному выравниванию»): весь текст сценария и вся оставленная
    # речь выстраиваются друг напротив друга слово в слово, строго по порядку (как молния). Место вставки — там, где в речи стоят слова
    # сценария прямо перед её меткой; позицию задают соседи, а не похожесть фразы, поэтому «нашлось в другом месте» невозможно.
    # Фраза не прочитана или сказана своими словами (цитата №28 04.12), а соседние предложения прочитаны — вставка встаёт между ними
    # (по пропорции) с пометкой «проверь место»; не прочитан весь кусок вокруг (≈40 слов) — не ставим (кусок пропущен). Нет совпадения — старый поиск.
    def align(self):
        if not self.fxn('fx_align'):
            return None
        sw, m_at = [], {}   # слова сценария (без мнения: его ведущий говорит своими словами) и где стоит каждая метка
        for sg in self.segs:
            for part in _MARK_SPLIT.split(_t(sg, 'text')):
                mm = _MARK_NUM.fullmatch(part)
                if mm:
                    m_at[mm.group(1)] = len(sw)
                else:
                    sw += self.norm(part)
        ti = [p for p in range(self.n) if self.WT[p] and self.in_keep(self.s[p])]   # только оставленная речь (без вырезанных дублей)
        if not sw or not ti or len(sw) * len(ti) > 40e6:
            return None
        at, ok = align_order(sw, [self.WT[p] for p in ti])
        return {'m_at': m_at, 'at': [ti[j] if j >= 0 else -1 for j in at], 'ok': ok, 'n': len(sw)}

    # 25.12 ПРОПУСТИЛ СЮЖЕТ (fx_skip_story «Пропустил сюжет — без его вставок», задача 86). 24 и 25.12 Алекс пропустил по сюжету целиком
    # («Зимние 1000 гривен», «призыв 286 тысяч»), а их фото и цифры встали поверх чужих слов: выравнивание находит в любой речи отдельные «в»,
    # «и», «на». Прочитанным считаем только плотный кусок: рядом (±6 слов сценария) не меньше четырёх совпавших слов, и в записи они тоже рядом.
    # У прочитанных сюжетов так остаётся всё (80–99 % слов), у пропущенных — ноль. Пропущенный сюжет — без вставок, заставки и шортса.
    def find_unread(self):
        self.SKIP = self.fxn('fx_skip_story') and self.AL is not None
        self.UNREAD, self.RETOLD, self.seg_of_mark = set(), set(), {}
        self.seg_first, self.seg_span = [], []   # слово записи, с которого сюжет начали читать (−1 — не читали); его слова в сценарии
        if not self.SKIP:
            return
        AL, WS = self.AL, self.WS
        was, n = AL['at'], AL['n']
        at = list(was)
        for i in range(n):
            if was[i] >= 0 and sum(1 for j in range(max(0, i - 6), min(n, i + 7)) if was[j] >= 0 and abs(was[j] - was[i]) <= 3 * abs(j - i) + 3) < 4:
                at[i] = -1
        AL['at'] = at
        tri = {(WS[p], WS[p + 1], WS[p + 2]) for p in range(self.n - 2)}
        k, seg_last, strong, maybe = 0, [], [], []
        for si, sg in enumerate(self.segs):
            own, big = [], set()
            for part in _MARK_SPLIT.split(_t(sg, 'text')):
                mm = _MARK_NUM.fullmatch(part)
                if mm:
                    self.seg_of_mark[mm.group(1)] = si
                else:
                    ws = self.norm(part)
                    own += [stem(w) for w in ws]
                    big |= {stem(w) for w in ws if len(w) >= 5 or _DIGITS.match(w)}
            hit = [at[i] for i in range(k, k + len(own)) if at[i] >= 0]
            seg_last.append(max(hit) if hit else -1)
            strong.append(big)
            self.seg_span.append((k, k + len(own)))
            k += len(own)
            self.seg_first.append(hit[0] if hit else -1)
            if len(own) < 30 or len(hit) >= 0.06 * len(own):
                continue
            if sum(1 for i in range(len(own) - 2) if (own[i], own[i + 1], own[i + 2]) in tri) < max(4, 0.06 * len(own)):
                maybe.append(si)   # иначе сюжет прочитан, но в другом порядке — ищем вставки, как раньше
        for si in maybe:   # рассказал своими словами? В промежутке между соседними сюжетами звучат слова, которые есть только в этом
            fr, to = max([-1] + seg_last[:si]) + 1, min([x for x in self.seg_first[si + 1:] if x >= 0], default=len(WS))
            only, said = strong[si] - set().union(*(o for j, o in enumerate(strong) if j != si)), set(WS[fr:to])
            if len(only & said) >= max(4, 0.15 * len(only)):
                self.RETOLD.add(si)
                self.seg_first[si] = fr
            else:
                self.UNREAD.add(si)

    def near_read(self, mk):
        """Рядом с меткой (≈40 слов своего сюжета) прочитано хоть что-то — вставка о том, о чём говорит ведущий: пригодится как картинка темы.
        «Коротко» — несколько новостей в одном сюжете: там рядом — это 10 слов."""
        k, si = self.AL['m_at'].get(mk), self.seg_of_mark.get(mk)
        if k is None or si is None or si in self.RETOLD:
            return True
        r, (a, b) = 10 if _BRIEF.match(_t(self.segs[si], 'heading')) else 40, self.seg_span[si]
        return any(self.AL['at'][i] >= 0 for i in range(max(a, k - r), min(b, k + r)))

    def in_story(self, mk, p):
        """Запасной поиск фразы — только внутри своего сюжета: дальше начинается чужой."""
        si = self.seg_of_mark.get(mk)
        if si is None or self.seg_first[si] < 0:
            return True
        after = [x for x in self.seg_first[si + 1:] if x >= 0]
        return p >= self.seg_first[si] and (not after or p < min(after))

    def unread(self, si):
        return self.SKIP and si in self.UNREAD

    def align_find(self, it):
        AL = self.AL
        k = AL['m_at'].get(_s(it, 'marker')) if AL else None
        if k is None:
            return None
        at = AL['at']
        s0 = max(0, k - (len(self.norm(it.get('anchor'))) or 5))
        hit = [i for i in range(s0, k) if at[i] >= 0]
        if hit:   # слова якоря прочитаны: начало — первое из них в речи, конец — последнее
            m = {'p': at[hit[0]], 'end': at[hit[-1]], 'sc': len(hit), 'len': k - s0}
            return {'first': m, 'pick': m, 'conf': len(hit) / max(1, k - s0)}
        # правило подстановки: ближайшие прочитанные слова до и после (в пределах ≈40 слов)
        b = next((i for i in range(s0 - 1, max(0, s0 - 40) - 1, -1) if at[i] >= 0), -1)
        a = next((i for i in range(k, min(AL['n'], k + 40)) if at[i] >= 0), -1)
        if b < 0 or a < 0:
            return None   # кусок вокруг не прочитан — вставку не ставим
        pb, pa = at[b], at[a]
        p = min(pa, max(pb + 1, jround(pb + (pa - pb) * (s0 - b) / max(1, a - b))))
        m = {'p': p, 'end': p, 'sc': 1, 'len': 2}
        return {'first': m, 'pick': m, 'conf': 0.5}

    def place_inserts(self):
        self.LONG, self.READ = self.fx('fx_long_inserts'), self.fxn('fx_read_time')
        self.by_marker = {_s(r, 'marker'): r for r in self.ins}
        self.placed, self.missed, self.pos_of = [], [], {}
        order = self.fxn('fx_anchor_order')
        self.mark_w, _n = self.marks()
        script_w = max(1, sum(len(self.norm(_MARK.sub(' ', _t(sg, 'text')))) + self.opinion_words(sg) for sg in self.segs))
        self.per_w = self.n / script_w   # слов записи на слово сценария (с мнением своими словами)
        self.last_mk = None
        self.AL = self.align()
        self.find_unread()
        self.cur = 0
        for it in self.plan:
            if _s(it, 'kind') == 'chapter':
                continue   # заставки глав ставим отдельно, ниже
            file = self.by_marker.get(_s(it, 'marker'))
            if not file:
                self.miss(it, 'нет файла вставки')
                continue
            mk = _s(it, 'marker')
            if self.SKIP and self.seg_of_mark.get(mk) in self.UNREAD:
                self.miss(it, NOT_READ[0])
                continue
            ra = self.align_find(it)
            if ra and self.in_keep(self.s[ra['pick']['p']]):
                self.cur, self.last_mk = max(self.cur, ra['pick']['end'] + 1), _s(it, 'marker')
                self.put(it, file, ra, jround(min(1, ra['conf']) * 100) / 100)
                continue
            if self.SKIP and mk in self.AL['m_at'] and not self.near_read(mk):
                self.miss(it, NOT_READ[1])
                continue
            anchor = _or(it.get('anchor'), '')
            r = self.find_near(it) if order else self.find_one(anchor, self.cur, 80)
            if not r:
                f = self.find_fuzzy(anchor, self.cur, False, self.cur + 600)   # запасной: нечётко и недалеко вперёд
                r = {'first': f, 'pick': f} if f else None
            if not r or not self.in_keep(self.s[r['pick']['p']]) or (self.SKIP and not self.in_story(mk, r['pick']['p'])):
                self.miss(it, 'фраза не найдена в записи')
                continue
            self.cur, self.last_mk = r['pick']['end'] + 1, _s(it, 'marker')
            self.put(it, file, r)

    @staticmethod
    def opinion_words(sg):   # мнение тезисами (03.12): ведущий говорит ≈17 с, ≈37 слов на тезис
        return len(sg['opinion']) * 37 if isinstance(sg.get('opinion'), list) else 0

    # начала глав: по порядку, каждую — после предыдущей. Кандидаты: фраза-якорь (точно и нечётко) и заголовок сюжета
    # (ведущий часто читает его вслух вместо связки «Теперь…»). Берём ближайший к месту, где глава должна быть по тексту сценария.
    def find_chapters(self):
        s, N, segs = self.s, self.n, self.segs
        seg_words = [len(self.norm(_MARK.sub(' ', _t(sg, 'text')))) + len(self.norm(sg.get('heading'))) + self.opinion_words(sg) for sg in segs]
        self.word_ratio = N / max(1, sum(seg_words))
        self.chap_pos = {}
        fr = 0
        for ch in self.chaps:
            a = _t(ch, 'anchor')
            if not a:
                continue
            until, si = fr + 1500, self.seg_idx(a)
            if self.unread(si):
                continue
            exp = jround(sum(seg_words[:si]) * self.word_ratio) if si >= 0 else fr
            cand = []   # (слово, бонус)
            r = self.find_one(a, fr, 80)
            if r and r['pick']['p'] < until:
                cand.append((r['pick']['p'], 40))
            # 14.12 (задача 47): «Итог. Если коротко. Итог. Если коротко.» — первый заход вырезан как повтор, а find_one взял его → «начало
            # главы не найдено в записи» (№113). Все точные вхождения — тоже кандидаты: из оставленных выберется ближайшее к ожидаемому.
            cand += [(m['p'], 30) for m in self.find_all(a, fr, until) if not r or m['p'] != r['pick']['p']]
            cand += [(f['p'], 0) for f in self.find_fuzzy_all(a, fr, False, until)]
            if si >= 0 and _or(segs[si].get('heading'), None) is not None:
                cand += [(f['p'], 0) for f in self.find_fuzzy_all(segs[si]['heading'], fr, True, until)]
            # 18.12 (Главный план 5, fx_script_align): ничего не нашлось — место начала сюжета из выравнивания всей речи со сценарием
            if self.SA and si >= 0 and self.SA['seg_start'][si] >= fr and not any(self.in_keep(s[p]) for p, _b in cand):
                p = self.SA['seg_start'][si]
                while p < N - 1 and not self.in_keep(s[p]):
                    p += 1
                if p < until + 600:
                    cand.append((p, 0))
            # 28.12: якоря слово в слово нет — из похожих мест верим тому, что подтвердило выравнивание (01.12 глава стояла на 90 слов позже)
            if self.SA and si >= 0 and self.SA['seg_start'][si] >= 0 and not any(b >= 30 for _p, b in cand):
                cand = [(p, 100 if abs(p - self.SA['seg_start'][si]) <= 3 else b) for p, b in cand]
            ok = sorted((c for c in cand if self.in_keep(s[c[0]])), key=lambda c: abs(c[0] - exp) - c[1])
            if ok:
                self.chap_pos[a] = ok[0][0]
                fr = ok[0][0] + 1

    def chap_at(self, anchor):
        if anchor in self.chap_pos:
            return self.chap_pos[anchor]
        if self.SKIP and self.unread(self.seg_idx(anchor)):
            return -1
        r = self.find_one(anchor, 0, 80)
        if not r:
            return -1
        p = r['pick']['p']
        if self.in_keep(self.s[p]):
            return p   # 14.12: взятый заход вырезан — ближайший оставленный после него (перезапись)
        return next((m['p'] for m in self.find_all(anchor, p + 1, min(self.n, p + 300)) if self.in_keep(self.s[m['p']])), p)

    def head_at(self, anchor, p):
        """Где тема начинается для зрителя: заголовок, прочитанный вслух, или первая фраза текста."""
        q = self.headline(self.seg_idx(anchor), p)
        return q if self.in_keep(self.s[q]) else p

    def seg_starts(self, first=False):
        """Сюжет → слово, с которого он начался (по найденным главам)."""
        out = {}
        for ch in self.chaps:
            si, p = self.seg_idx(_t(ch, 'anchor')), self.chap_pos.get(_t(ch, 'anchor'))
            if si >= 0 and p is not None and not (first and si in out):
                out[si] = p
        return out

    # мнение своими словами (03.12, план 10г; segments[].opinion — тезисы): ведущий говорит без текста — от конца фактов сюжета
    # до начала следующего. Там вставок нет (ведущий в кадре), шортс из мнения режется по этим границам. Без мнения в сценарии — всё как раньше
    def find_opinion(self):
        segs, N = self.segs, self.n
        self.OPS = [i for i, sg in enumerate(segs) if _or(sg, None) is not None and isinstance(sg.get('opinion'), list) and sg['opinion'] and i not in self.UNREAD]
        self.OPR = []   # seg, a, b, a_ms, b_ms: слова a..b-1 расшифровки; время — в готовом ролике
        if not self.OPS:
            return

        def sents(sg):
            return [x for x in _SENT.split(_MARK_SP.sub('', _t(sg, 'text'))) if len(self.norm(x)) >= 4]
        try:
            starts = self.seg_starts(first=True)
            for si in self.OPS:
                fr = next((starts[k] for k in range(si, -1, -1) if k in starts), 0)
                for r in self.OPR:
                    fr = max(fr, r['b'])
                to = starts.get(si + 1, -1) if si + 1 < len(segs) else N   # начало следующего сюжета — по главе
                lim = N if to < 0 else to
                a = -1
                for x in reversed(sents(segs[si])[-2:]):   # конец фактов: последняя (или предпоследняя) фраза сюжета, последний дубль
                    hit = self.find_all(x, fr, lim)
                    if hit:
                        e = hit[-1]['end']
                        if self.fxn('fx_short_inserts'):   # 23.12: окно поиска на два слова шире фразы — случайно совпавшее слово следующей («…именно мосты? Ну, так же») — уже мнение
                            z = self.norm(x)[-1]
                            e = next((k for k in range(max(hit[-1]['p'], e - 2), e) if self.WT[k] == z and _END.search(js_str(self.t[k]))), e)
                        pe = self.phrase_end(e)
                        a = (pe if pe - e <= 4 else e) + 1   # хвост фразы, сказанный чуть иначе, — ещё факты
                        break
                    f = self.find_fuzzy_all(x, fr, True, lim)
                    if f:
                        a = self.phrase_end(f[-1]['end']) + 1
                        break
                if a < 0 or a >= N:
                    continue
                if to < 0:   # главы нет — по первым словам следующего сюжета
                    n1 = sents(segs[si + 1])[:1]
                    r = self.find_one(' '.join(self.norm(n1[0])[:6]), a, 80) if n1 else None
                    to = r['first']['p'] if r else -1
                nxt = segs[si + 1] if si + 1 < len(segs) else None
                if to > a and nxt and _trim(_t(nxt, 'heading')):   # заголовок следующего сюжета, сказанный вслух, — уже не мнение
                    h = self.find_all(js_str(nxt['heading']), max(a, to - 25), to)
                    if h and len(self.norm(nxt['heading'])) >= 2:
                        to = h[0]['p']
                    to = max(a + 1, self.headline(si + 1, to)) if to < N else to      # 28.12: и с непохожим первым словом («Фица в Кремле…»)
                if to < 0 or to - a < 5:
                    continue
                a_ms, b_ms = self.to_out(self.s[a]), self.to_out(self.e[to - 1])
                if b_ms - a_ms < 3000 or b_ms - a_ms > 360000:
                    continue
                self.OPR.append({'seg': si, 'a': a, 'b': to, 'a_ms': a_ms, 'b_ms': b_ms})
        except Exception:  # noqa — не разобрались: монтаж как без мнения
            self.OPR = []

    # заставки глав: на начало каждой главы (кроме самого начала ролика); обычные вставки с них сдвигаем
    def place_chapters(self):
        placed, skip_ch = self.placed, 0   # skip_ch — сколько сюжетов до этой главы пропущено: номер на заставке — подряд (после «Сюжет 8» шёл «Сюжет 10»)
        for it in [x for x in self.plan if _s(x, 'kind') == 'chapter']:
            file = self.by_marker.get(_s(it, 'marker'))
            if self.SKIP and self.unread(self.seg_idx(_t(it, 'anchor'))):
                skip_ch += 1
                self.miss(it, NOT_READ[0])
                continue
            if not file:
                self.miss(it, 'нет заставки главы')
                continue
            cp = self.chap_at(_t(it, 'anchor'))
            if cp < 0 or not self.in_keep(self.s[cp]):
                self.miss(it, 'начало главы не найдено в записи')
                continue
            cp = self.head_at(_t(it, 'anchor'), cp)
            at = max(0, jround(self.to_out(self.s[cp])) - 300)
            if at < 6000 or at > self.total - 4000 or any(p['kind'] == 'chapter' and abs(p['at_ms'] - at) < 3500 for p in placed):
                continue
            end = at + 3000
            for p in placed:   # обычная вставка не должна попадать на заставку
                if p['kind'] == 'chapter':
                    continue
                pe = p['at_ms'] + p['dur_ms']
                if p['at_ms'] < end + 300 and pe > at - 300:
                    if p['at_ms'] < at:
                        p['dur_ms'] = max(0, at - 300 - p['at_ms'])
                    else:
                        p['at_ms'] = end + 300
                        p['dur_ms'] = max(0, pe - p['at_ms'])
            ch = {'marker': _s(it, 'marker'), 'kind': 'chapter', 'path': file.get('path'), 'at_ms': at, 'dur_ms': 3000, 'layout': 'full', 'badge': '', 'conf': 1}
            if skip_ch and js_num(it.get('chapter_no')) > skip_ch:   # сервер монтажа перерисует заставку
                ch['redo'] = {'label': _t(it, 'label'), 'kicker': _t(it, 'kicker'), 'chapter_no': js_num(it.get('chapter_no')) - skip_ch}
            placed.append(ch)

    # запасной ход (01.12): ведущий сказал своими словами, и фразы-якоря в записи нет. Надпись (крупное слово, цифра, имя, место)
    # ставим туда, где ведущий произносит её слова: в том же сюжете, до следующей найденной вставки, не поверх другой вставки,
    # ближе всего к месту по тексту сценария. conf 0.5 — попадает в список «проверить». В выпуске 01.12 так терялись
    # «Baltic Leader», «С 15 декабря», «5 погибших»…
    def place_labels(self):
        if not self.SMART:
            return
        done, norm, N = set(), self.norm, self.n
        try:   # страховка: если в запасном ходе что-то пойдёт не так, монтаж идёт как раньше, без него
            parts = [[stem(x) for x in norm_n(t)] for t in self.t]   # все части слова: «аш-16» → аш, 16
            seg_at = self.seg_starts()
            mark_at, n_w = self.marks()   # где метка стоит в тексте сценария (номер слова)
            order = [_s(x, 'marker') for x in self.plan if _s(x, 'kind') != 'chapter']
            for ms in [x for x in self.missed if x['why'] == 'фраза не найдена в записи']:
                mk = _s(ms, 'marker')
                it = next((x for x in self.plan if _s(x, 'marker') == mk), None)
                file = self.by_marker.get(mk)
                if not it or not file or _s(file, 'kind') not in ('callout', 'number', 'lower', 'quote', 'map'):
                    continue
                label = _or(it.get('label'), it.get('place')) if file.get('kind') == 'map' else it.get('label')
                L = list(dict.fromkeys(stem(x) for x in norm(it.get('number')) + norm(label)))[:4]
                strong = [n for n, x in enumerate(L) if _DIGITS.match(x) or len(x) >= 4]
                if not strong:
                    continue   # одни предлоги — не ищем
                need = len(strong) if len(L) <= 2 or len(strong) <= 2 else len(strong) - 1
                k = order.index(mk) if mk in order else -1
                a, b, sa, sb = 0, N, 0, n_w
                for q in range(k - 1, -1, -1):
                    if order[q] in self.pos_of:
                        a, sa = self.pos_of[order[q]] + 1, mark_at.get(order[q]) or 0
                        break
                for q in range(k + 1, len(order)):
                    if order[q] in self.pos_of:
                        b, sb = self.pos_of[order[q]], mark_at.get(order[q]) or n_w
                        break
                exp = a + (mark_at[mk] - sa) / (sb - sa) * (b - a) if mk in mark_at and sb > sa else (a + b) / 2
                si = next((i for i, sg in enumerate(self.segs) if '[' + mk + ']' in _t(sg, 'text')), -1)
                fr = a
                for q in range(si, -1, -1):
                    if q in seg_at:
                        fr = min(a, seg_at[q])   # слова надписи часто звучат раньше, в начале сюжета
                        break
                best = None
                for p in range(fr, b):
                    if not any(same(x, t) for t in parts[p] for x in L) or not self.in_keep(self.s[p]):
                        continue
                    hit, end = set(), p
                    for q in range(p, min(b, p + len(L) + 3)):
                        for n, x in enumerate(L):
                            if any(same(x, t) for t in parts[q]):
                                hit.add(n)
                                end = max(end, q)
                    if (len(L) <= 2 and len(hit) < len(L)) or sum(1 for n in strong if n in hit) < need:
                        continue
                    at = max(0, jround(self.to_out(self.s[p])) - 200)
                    dur = self.hold_ms(file.get('kind'), it, end, at)
                    if any(at < x['at_ms'] + x['dur_ms'] + 300 and at + dur > x['at_ms'] - 300 for x in self.placed):
                        continue   # не поверх другой вставки
                    if best is None or abs(p - exp) < abs(best['p'] - exp):
                        best = {'p': p, 'end': end, 'sc': len(hit), 'len': len(L)}
                if best:
                    self.put(it, file, {'first': best, 'pick': best}, 0.5)
                    done.add(mk)
        except Exception:  # noqa — запасной ход не сработал: остальной монтаж не трогаем
            pass
        self.missed[:] = [x for x in self.missed if _s(x, 'marker') not in done]

    def place_stingers(self):
        placed, st_n = self.placed, 0

        def radar(at, dur, **kw):
            placed.append(dict({'marker': 'R%d' % st_n, 'kind': 'stinger', 'path': STINGER, 'at_ms': at, 'dur_ms': dur, 'layout': 'full', 'badge': '', 'conf': 1}, **kw))
        for i in self.sting_at:   # «Радар» на оставленной паузе: [начало следующей фразы − 2,05 с, … − 0,35 с]
            B = self.s[i + 1]
            if self.in_keep(B - 2050) and self.in_keep(B - 400):
                st_n += 1
                radar(jround(self.to_out(B - 2050)), 1700)
        for T, _h in self.GAPS:   # «Радар» на вклейке: вставка ровно на вклейке; что начиналось внутри вклейки — сдвигаем за неё
            g0 = jround(self.to_out(T) - GAP_MS)
            g1 = g0 + GAP_MS
            for p in placed:
                if g0 <= p['at_ms'] < g1:
                    p['dur_ms'] = max(0, p['at_ms'] + p['dur_ms'] - g1)
                    p['at_ms'] = g1
            st_n += 1
            radar(g0, GAP_MS, gap=True)

    def settle(self):
        """Соседние вставки не наезжают друг на друга, в мнении ведущий в кадре, раскладка (окошко, на весь кадр, карточка в углу)."""
        placed, total = self.placed, self.total
        placed.sort(key=lambda p: p['at_ms'])
        for i, p in enumerate(placed):   # живое видео: картинки, которые начались бы посреди него, — в запас
            if not p.get('live'):
                continue
            for q in placed[i + 1:]:
                if q['at_ms'] >= p['at_ms'] + p['dur_ms'] - 300 or q.get('live') or q['kind'] not in UNDER_LIVE:
                    break
                q.update(dur_ms=0, why='под живым видео', under=True)
        row = [p for p in placed if not p.pop('under', False)]
        for i, p in enumerate(row):
            nx = row[i + 1] if i + 1 < len(row) else None
            if nx and p['at_ms'] + p['dur_ms'] > nx['at_ms'] - 300:
                p['dur_ms'] = max(0, nx['at_ms'] - 300 - p['at_ms'])
            if p['at_ms'] + p['dur_ms'] > total:
                p['dur_ms'] = max(0, total - p['at_ms'] - 200)
        for p in placed:
            if p.get('gap'):
                p['dur_ms'] = GAP_MS   # вклейка целиком под «Радаром» (соседи подрезаны выше)
        # мнение своими словами: в блоке мнения ведущий в кадре — вставки туда не заходят (заставка главы стоит уже на следующем сюжете)
        why = 'в мнении — ведущий в кадре'
        for r in self.OPR:
            for p in placed:
                if p['kind'] in ('chapter', 'stinger'):
                    continue
                if r['a_ms'] - 300 <= p['at_ms'] < r['b_ms']:
                    p['dur_ms'] = 0
                    p['why'] = why
                elif p['at_ms'] < r['a_ms'] and p['at_ms'] + p['dur_ms'] > r['a_ms'] - 300:
                    p['dur_ms'] = max(0, jround(r['a_ms']) - 300 - p['at_ms'])
                    if p['dur_ms'] < 2000:
                        p['why'] = why
        self.inserts = [p for p in placed if p['dur_ms'] >= 2000 or (p['kind'] == 'stinger' and p['dur_ms'] >= 1200)]
        # 04.12 «Ведущий в окошке 60/40» (fx_pip_mix): по порядку в ролике 3 вставки из 5 — ведущий в окошке в углу поверх вставки,
        # 2 из 5 — вставка на весь кадр (раньше — по типу: фото/видео с места всегда без окошка, остальное — с окошком)
        if self.fxn('fx_pip_mix') and self.HOST_CAM:
            for n, p in enumerate([p for p in self.inserts if p['kind'] not in ('chapter', 'lower', 'callout', 'stinger')]):
                p['layout'] = 'full' if n % 5 in (2, 4) else 'full_pip'
        # 18.12 «Ведущий крупно, вставка в углу» (fx_corner, Алекс 17.12 по кадру Наки): каждое 2-е фото и скрин статьи (1-е, 3-е, 5-е…) —
        # маленькой карточкой справа сверху, ведущий на весь кадр (сервер монтажа: layout 'corner'; старый сервер рисует как 'full_pip').
        # Видео с места, карты и своя графика — как было: им нужен весь кадр
        # 23.12 «Новый вид вставок» (fx_ins_look): скрин статьи в углу не прочитать — в угол только фото, скрин остаётся крупно
        if self.fxn('fx_corner') and self.HOST_CAM:
            small = ('source_media',) if self.fxn('fx_ins_look') else ('screenshot', 'source_media')
            for n, p in enumerate([p for p in self.inserts if p['kind'] in small and not _VIDEO.search(_t(p, 'path'))]):
                if n % 2 == 0:
                    p['layout'] = 'corner'
        for p in placed:
            if p['dur_ms'] < 2000 and p['kind'] != 'stinger':
                self.missed.append({'marker': p['marker'], 'why': p.get('why') or 'слишком близко к соседней вставке'})

    # 05.12 «Не дольше 30 с одному в кадре» (fx_max_host, Алекс: «голым в кадре дольше 30 с не держать»): где ведущий без вставок дольше 30 с,
    # ставим на 6 с картинку ЭТОЙ ЖЕ темы, ведущий — в окошке в углу (говорит дальше). Сначала — готовые фото/видео/карты темы, которые не
    # встали (слишком близко к соседней, в мнении, фраза не найдена), потом — уже показанные фото/видео темы ещё раз (не больше 2 раз каждое).
    # Цитаты, цифры, скрины и посты не берём: они про конкретную фразу. Картинок у темы нет — ведущий остаётся в кадре, ничего не выдумываем.
    # Любая ошибка — монтаж как без этого правила.
    def fill_host(self):
        self.fills = fills = []
        maxh = self.fxn('fx_max_host')
        if not ((maxh or self.F40) and self.HOST_CAM):
            return
        limit, fill, total = 30000, 6000, self.total
        try:
            seg_of = {}
            for i, sg in enumerate(self.segs):
                for mk in _MARK_NUM.findall(_t(sg, 'text')):
                    seg_of[mk] = i
            starts = []
            for ch in self.chaps:
                si, p = self.seg_idx(_t(ch, 'anchor')), self.chap_pos.get(_t(ch, 'anchor'))
                if si >= 0 and p is not None and self.in_keep(self.s[p]):
                    starts.append((self.to_out(self.s[p]), si))
            starts.sort(key=lambda x: x[0])
            pool = {}

            def add(mk, pri):
                si, file = seg_of.get(mk), self.by_marker.get(mk)
                if si is None or not file or _s(file, 'kind') not in ('source_media', 'wikimedia', 'stock', 'map') or any(x['mk'] == mk for x in pool.get(si, ())):
                    return
                pool.setdefault(si, []).append({'mk': mk, 'file': file, 'pri': pri, 'used': 0})
            for ms in self.missed:
                if ms.get('why') not in NOT_READ:   # о непрочитанном картинок не ставим
                    add(_s(ms, 'marker'), 0)
            for p in self.inserts:
                add(p['marker'], 1)
            # 23.12 (задача 77, fx_media) свежие фото того же сюжета (script.spares, медиатека Студии) — раньше, чем второй показ уже виденного
            for i, x in enumerate(self.script.get('spares') if self.fxn('fx_media') and isinstance(self.script.get('spares'), list) else [], 1):
                si = x.get('seg') if isinstance(x, dict) else None
                if isinstance(si, int) and not isinstance(si, bool) and si >= 0 and x.get('path'):
                    pool.setdefault(si, []).append({'mk': 'ф%d' % i, 'file': {'kind': 'source_media', 'path': js_str(x['path']), 'spec': {'badge': js_str(_or(x.get('badge'), ''))}},
                                                    'pri': .5, 'used': 0})

            def seg_at(tt):
                si = starts[0][1] if starts else 0
                for t, k in starts:
                    if t <= tt:
                        si = k
                return si

            def next_pic(si):
                c = min((x for x in pool.get(si, ()) if x['used'] < (1 if x['pri'] < 1 else 2)), key=lambda x: (x['pri'], x['used']), default=None)
                if c:
                    c['used'] += 1
                return c

            def fill_of(c, at, dur):
                return {'marker': c['mk'] if c['pri'] < 1 else '%sп%d' % (c['mk'], c['used']), 'kind': c['file'].get('kind'), 'path': c['file'].get('path'),
                        'at_ms': jround(at), 'dur_ms': jround(dur), 'layout': 'full_pip', 'badge': _or(self.spec_of(c['file']).get('badge'), ''), 'conf': 1, 'fill': True}
            if self.F40:   # первые 40 секунд: картинка с нулевой, один в кадре — не дольше 10 с (готовые картинки этой же новости по 5 с)
                h, alone, ln = 40000, 10000, 5000
                main = [p for p in self.inserts if p['kind'] not in ('chapter', 'stinger', 'lower', 'callout')]
                f = main[0] if main else None
                shut = [p for p in self.inserts if p['kind'] not in ('lower', 'callout')]      # заставка темы — тоже не «один в кадре»
                if f and f['at_ms'] <= 4000 and f['kind'] in ('source_media', 'wikimedia', 'stock', 'map'):
                    f['dur_ms'] = min(f['dur_ms'] + f['at_ms'], max(f['dur_ms'], 9000))
                    f['at_ms'], f['layout'] = 0, 'full_pip'
                elif not f or f['at_ms'] >= 2300:
                    c = next_pic(seg_at(0))
                    if c:
                        fills.append(fill_of(c, 0, min(ln, f['at_ms'] - 300) if f else ln))
                holes, end = [], 0
                for a, b in sorted(((p['at_ms'], p['at_ms'] + p['dur_ms']) for p in shut + fills), key=lambda x: x[0]):
                    if a - end > alone and end < h:
                        holes.append((end, a))
                    end = max(end, b)
                if end < h and total - end > alone:
                    holes.append((end, total))
                for a, b in holes:
                    t0 = a
                    while t0 < h and b - t0 > alone:
                        at = t0 + min(4000, (b - t0 - ln) / 2)
                        if at + ln > b - 1000 or at > total - 4000:
                            break
                        c = next_pic(seg_at(at))
                        if not c:
                            break
                        fills.append(fill_of(c, at, ln))
                        t0 = at + ln
            free, last = [], 0
            if maxh:
                for a, b in sorted(((p['at_ms'], p['at_ms'] + p['dur_ms']) for p in self.inserts + fills), key=lambda x: x[0]):
                    if a - last > limit:
                        free.append((last, a))
                    last = max(last, b)
                if total - last > limit:
                    free.append((last, total))
            for a, b in free:
                t0 = a
                while b - t0 > limit:
                    at = t0 + min(15000, (b - t0 - fill) / 2)
                    if at + fill > b - 1500 or at > total - 4000:
                        break
                    si = starts[0][1] if starts else 0
                    for t, k in starts:
                        if t <= at:
                            si = k
                    c = min((x for x in pool.get(si, ()) if x['used'] < (1 if x['pri'] < 1 else 2)), key=lambda x: (x['pri'], x['used']), default=None)
                    if not c:
                        break
                    c['used'] += 1
                    fills.append({'marker': c['mk'] if c['pri'] < 1 else '%sп%d' % (c['mk'], c['used']), 'kind': c['file'].get('kind'), 'path': c['file'].get('path'),
                                  'at_ms': jround(at), 'dur_ms': fill, 'layout': 'full_pip', 'badge': _or(self.spec_of(c['file']).get('badge'), ''), 'conf': 1, 'fill': True})
                    t0 = at + fill
        except Exception:  # noqa
            fills.clear()
            return
        self.inserts = sorted(self.inserts + fills, key=lambda p: p['at_ms'])
        used = {f['marker'] for f in fills}
        self.missed[:] = [x for x in self.missed if _s(x, 'marker') not in used]

    # ================= субтитры =================
    def heard(self, d, i):
        return not self.GHOST or (d > 0 if self.e[i] - self.s[i] < 60 else d >= 0.2 * (self.e[i] - self.s[i]))

    def subtitles(self):
        # 25.12 (задача 86, с «Субтитрами по сценарию»): слово, чей звук вырезан (дубль начинался ровно на склейке), на экране не показываем:
        # в ролике 25.12 шло «говорит: настоящее «В настоящее время». Слышно меньше пятой части слова — нет и в субтитрах
        self.GHOST = self.fxn('fx_sub_fix')
        # слова в новом времени; конец слова — без вклейки посередине
        self.words = [{'w': self.t[i], 's': jround(self.to_out(s)), 'e': jround(self.to_out(s) + self.to_out_h(self.e[i]) - self.to_out_h(s))}
                      for i, s in enumerate(self.s) if self.in_keep(s) and self.heard(self.to_out_h(self.e[i]) - self.to_out_h(s), i)]

        def fmt(ms):
            return '%02d:%02d:%02d,%03d' % (ms // 3600000, ms % 3600000 // 60000, ms % 60000 // 1000, ms % 1000)
        cues, buf = [], []
        for w in self.words:
            buf.append(w)
            if len(' '.join(js_str(b['w']) for b in buf)) > 38 or len(buf) >= 7 or _END.search(js_str(w['w'])) or w['e'] - buf[0]['s'] > 3500:
                cues.append(buf)
                buf = []
        if buf:
            cues.append(buf)
        self.srt = '\n\n'.join('%d\n%s --> %s\n%s' % (i + 1, fmt(c[0]['s']), fmt(c[-1]['e']), ' '.join(js_str(b['w']) for b in c)) for i, c in enumerate(cues)) + '\n'

    # ================= шортсы =================
    # Ведущий часто говорит мнение своими словами («Мой взгляд. Россия — нефтяная держава» → «Ну, знаете, Россия — это нефтяная держава»).
    # Шортс ищем только внутри своего сюжета (начала сюжетов — по главам), якорь — точно, нечётко, нечётко с любого из первых трёх слов.
    # Не нашлось начало (или конец) — отмеряем по длине этого куска в сценарии от найденного конца (или начала), по границе предложения.
    def find_loose(self, phrase, a, until):
        A = [stem(x) for x in self.norm(phrase)[:8]]
        if len(A) < 3:
            return None
        WS, thr, L = self.WS, max(3, math.ceil(len(A) * 0.5)), len(A) + 4
        for p in range(max(0, a), min(len(WS), until or len(WS))):
            if not any(same_l(WS[p], x) for x in A[:3]):
                continue
            win = WS[p:p + L]
            sc = lcs(A, win, same_l)
            if sc >= thr:
                end = p
                for k, x in enumerate(win):
                    if any(same_l(y, x) for y in A):
                        end = p + k
                return {'p': p, 'end': end, 'sc': sc, 'len': len(A)}
        return None

    def find_anchor(self, phrase, a, until):
        r = self.find_one(phrase, a, 80)
        if r and r['pick']['p'] < (until or self.n):
            return r['pick']
        return self.find_fuzzy(phrase, a, False, until) or self.find_loose(phrase, a, until)

    def make_shorts(self):
        t, s, e, N, segs, norm = self.t, self.s, self.e, self.n, self.segs, self.norm
        self.shorts, self.op_shorts = [], set()   # op_shorts — шортсы из мнения: в мета — сказанный текст (для текстов публикации)
        # 02.01.27 (задача 101): за декабрь молча пропали 7 нарезок из 57, чаще всего — мнение, которого ведущий к этому сюжету не сказал. Теперь такая нарезка
        # собирается из фактов того же сюжета (shorts_facts), а если не вышло совсем — номер и причина видны в «Превью» (shorts_missed)
        self.shorts_missed, self.shorts_facts = [], []
        off = self.dir.get('shorts')
        if not isinstance(self.script.get('shorts'), list) or (off is not None and off != '' and js_num(off) == 0):   # 06.12: «Шортсов» = 0 у направления — шортсов нет
            return
        starts = self.seg_starts()
        SW = norm(' '.join(_MARK.sub(' ', _t(sg, 'text')) for sg in segs))

        def region(phrase):
            a = ' '.join(norm(phrase))
            si = next((i for i, x in enumerate(self.seg_plain) if a in x), -1) if a else -1
            if si < 0:
                return 0, N
            x = next((starts[k] for k in range(si, -1, -1) if k in starts), 0)
            y = next((starts[k] for k in range(si + 1, len(segs)) if k in starts), N)
            return max(0, x - 20), min(N, y + 40)

        def span_words(sa, ea):   # сколько слов в сценарии от начала до конца шортса
            a, z = norm(sa)[:3], norm(ea)[-3:]
            if not a or not z:
                return 0

            def at(seq, fr):
                return next((i for i in range(fr, len(SW) - len(seq) + 1) if SW[i:i + len(seq)] == seq), -1)
            i0 = at(a, 0)
            i1 = at(z, i0) if i0 >= 0 else -1
            return i1 + len(z) - i0 if i1 >= 0 else 0

        def ends(k):
            return bool(_END.search(js_str(t[k])))

        def lost(i, sh, why, si=-1):   # si — сюжет, из фактов которого можно собрать вместо мнения
            self.shorts_missed.append({'n': i + 1, 'title': _cut(js_str(_or(sh.get('title'), 'Шортс %d' % (i + 1))), 120), 'why': why})
            if si >= 0:
                again.append((i, sh, si))

        def put(i, sh, a, b_end, opr):   # слова a…b_end → шортс; пусто — вышел, иначе почему нет
            gap_b = s[a] - e[a - 1] if a > 0 else 1000   # запас тишины, не залезая в соседнее слово
            gap_a = s[b_end + 1] - e[b_end] if b_end + 1 < N else 1000
            s0, s1 = s[a] - min(150, max(0, gap_b - 40)), e[b_end] + min(350, max(0, gap_a - 40))
            rng = [(max(x, s0), min(y, s1)) for x, y, sp in self.keep if sp == 1]
            rng = [(x, y) for x, y in rng if y - x > 150]
            dur = _add(y - x for x, y in rng)
            if dur < 8000 or dur > 180000:
                return 'короче 8 секунд' if dur < 8000 else 'длиннее 3 минут'

            def loc(tt):
                acc = 0
                for x, y in rng:
                    if tt < x:
                        return acc
                    if tt <= y:
                        return acc + (tt - x)
                    acc += y - x
                return acc
            sw = [{'w': t[k], 's': jround(loc(s[k])), 'e': jround(loc(e[k]))} for k in range(N) if s[k] >= s0 and e[k] <= s1 and any(x <= s[k] <= y for x, y in rng) and self.heard(loc(e[k]) - loc(s[k]), k)]
            name = 'short_%d' % (i + 1)
            if opr:
                self.op_shorts.add(name)
            self.shorts.append({'name': name, 'title': _or(sh.get('title'), 'Шортс %d' % (i + 1)),
                                'ranges': [{'in_ms': jround(x), 'out_ms': jround(y)} for x, y in rng], 'words': sw, 'dur_ms': dur})
            return ''

        def facts(si):   # факты сюжета: от первых слов текста до мнения, следующей темы или конца фразы не позже 60-й секунды
            if si not in starts:
                return None
            a, o = starts[si], next((x for x in self.OPR if x['seg'] == si), None)
            k = next((k for k in range(si + 1, len(segs)) if k in starts and starts[k] > a), -1)
            b = (o['a'] if o else self.headline(k, starts[k]) if k >= 0 else N) - 1
            while b > a + 8 and not (ends(b) and e[b] - s[a] <= 60000):
                b -= 1
            if b <= a + 8:
                return None
            both = _add(max(0, min(e[b], r['out_ms']) - max(s[a], r['in_ms'])) for x in self.shorts for r in x['ranges'])
            return None if both > (e[b] - s[a]) * 0.4 else (a, b)   # это уже есть в другом шортсе

        again = []
        for i, sh in enumerate(self.script['shorts']):
            # шортс из мнения (opinion_of — номер сюжета): весь блок мнения, от конца фактов до начала следующего сюжета;
            # хвост-связку к следующему сюжету отрезаем по концу фразы; длиннее ~3 мин — тоже по концу фразы
            of = js_num(sh.get('opinion_of', _MISSING))
            ok = jround(of) if of >= 1 else 0
            if self.SKIP:   # шортс из пропущенного сюжета
                a0 = ' '.join(norm(_or(sh.get('start_anchor'), '')))
                if (ok - 1 if ok else next((k for k, x in enumerate(self.seg_plain) if a0 in x), -1) if a0 else -1) in self.UNREAD:
                    lost(i, sh, 'его сюжет не прочитан')
                    continue
            opr = next((x for x in self.OPR if x['seg'] == ok - 1), None) if ok else None
            if ok and not opr:
                lost(i, sh, 'мнения к этому сюжету в записи нет', ok - 1)
                continue
            sa, ea = _or(sh.get('start_anchor'), ''), _or(sh.get('end_anchor'), '')
            if opr:
                a = opr['a']
                b_end = next((q for q in range(opr['b'] - 1, a + 8, -1) if ends(q)), opr['b'] - 1)
                while b_end > a + 8 and e[b_end] - s[a] > 170000:
                    q = b_end - 1
                    while q > a + 8 and not ends(q):
                        q -= 1
                    b_end = q
            else:
                n = jround(span_words(sa, ea) * self.word_ratio)
                r0, r1 = region(sa)
                fa = self.find_anchor(sa, r0, r1)
                a = fa['p'] if fa else None
                fb = self.find_anchor(ea, a, min(N, max(r1, a + n * 2))) if fa else self.find_anchor(ea, r0, r1)
                b = fb['end'] if fb else None
                if a is None and b is not None and n:   # начало не нашлось — отмеряем назад, до начала предложения
                    p = max(r0, b - n)
                    a = next((k for k in range(p, min(N, p + 14)) if k > 0 and ends(k - 1)), p)
                if a is not None and b is None and n:
                    b = min(N - 1, a + n)
                if a is None or b is None or b <= a:
                    lost(i, sh, 'его первых или последних слов в записи не нашлось')
                    continue
                b_end = next((k for k in range(b, min(N, b + 14)) if ends(k)), b)
            if b_end <= a:
                lost(i, sh, 'его первых или последних слов в записи не нашлось')
                continue
            why = put(i, sh, a, b_end, opr)
            if why:
                lost(i, sh, why, ok - 1 if opr and why.startswith('короче') else -1)
        for i, sh, si in again:
            f = facts(si)
            if f and not put(i, sh, f[0], f[1], None):
                self.shorts_facts.append(i + 1)
                self.shorts_missed = [x for x in self.shorts_missed if x['n'] != i + 1]
        self.shorts.sort(key=lambda x: int(x['name'][6:]))

    # ================= главы для описания YouTube =================
    def chapters_list(self):
        ch = []
        for c in self.chaps:
            cp = self.chap_at(_t(c, 'anchor'))
            if cp >= 0 and self.in_keep(self.s[cp]):
                cp = self.head_at(_t(c, 'anchor'), cp)
                # 28.12: глава на YouTube — с перехода и заголовка темы, а не после них (нажал — и попал в середину первой фразы)
                g = next((T for T, _h in self.GAPS if cp > 0 and self.e[cp - 1] <= T <= self.s[cp]), None)
                ch.append([self.to_out(self.s[cp]) if g is None else self.to_out(g) - GAP_MS, _s(c, 'heading')])
        ch.sort(key=lambda x: x[0])
        if ch:
            ch[0][0] = 0

        def mmss(ms):
            x = math.floor(ms / 1000)
            return '%d:%02d' % (x // 60, x % 60)
        self.chapters_text = '\n'.join(mmss(x) + ' ' + h for x, h in ch) if len(ch) >= 3 else ''

    # 14.12 (задача 47): места для проверки глазами — сервер монтажа собирает из них короткую нарезку (review.mp4, ~5–6 с на место),
    # «Превью» даёт ссылку: Алекс смотрит 1–3 минуты вместо всего выпуска. prio: 1 — твой вырез, 2 — второй заход / повтор слова,
    # 3 — вставка под вопросом, 5 — вырезанный дубль (мат добавляет сервер монтажа, prio 4). Мест больше 25 — сначала важные.
    def review_list(self):
        out = []

        def say(x):
            return _cut(_trim(re.sub('[%s]+' % _WS, ' ', js_str(_or(x, '')))), 42)

        def add(at, why, prio):
            out.append({'at_ms': at, 'why': why, 'prio': prio})
        try:
            for a, _b in self.MANUAL:
                add(jround(self.to_out(a)), 'твой вырез', 1)
            for h in self.hidden:
                if h['kind'] != 'пауза в слове':
                    add(jround(self.to_out(h['at'])), 'запинка (' + h['kind'] + '): «' + say(h['text']) + '»', 2)
            for p in self.inserts:
                if p['conf'] < 0.8 and p['kind'] not in ('chapter', 'stinger'):
                    add(p['at_ms'], 'вставка №' + p['marker'] + ' — место под вопросом', 3)
            for d in self.sa_doubt:   # 18.12 дубли по сценарию: неуверенно — не режем, а показываем
                text = ' '.join(js_str(self.t[i]) for i, s in enumerate(self.s) if d['from'] <= s < d['till'])
                add(jround(self.to_out(d['from'])), 'похоже на дубль (не вырезал): «' + say(text) + '»', 4)
            said, mine = {jround(r['at'] / 1000): r for r in self.repeats}, {a for a, _b in self.MANUAL}
            for a, _b in self.retakes:
                if a in mine:
                    continue
                r = said.get(jround(a / 1000))
                add(jround(self.to_out(a)), 'вырезал дубль' + (': «' + say(r['text']) + '»' if r else ''), 5)
        except Exception:  # noqa
            out = []
        self.review = out
        if self.EAR and isinstance(self.EAR.get('review'), list):   # 22.12 «слух»: сервер прослушал склейки — человеку остались только эти места
            self.review = self.EAR['review']

    # ================= итог =================
    def local_asr_note(self):   # 15.12 (задача 50): точные слова — сверка AssemblyAI с GigaAM на сервере монтажа
        try:
            x = _or(self.tr.get('local_asr'), None)
            if x is None:
                return None
            out = {k: x[k] for k in ('status', 'model', 'asr_s', 'waited_s', 'speed_x') if k in x}
            for k, src in (('retimed', 'retimed_n'), ('inserted', 'inserted_n')):
                if src in x:
                    out[k] = x[src]
            out['suspect'] = _or(x.get('suspect'), None)
            out['error'] = _cut(js_str(x['error']), 200) if _or(x.get('error'), None) is not None else None
            out['inserted_at'] = [dict({'at_ms': jround(self.to_out(w['at']))}, **{k: w[k] for k in ('text', 'why') if k in w}) for w in _or(x.get('inserted'), [])[:20]]
            return out
        except Exception:  # noqa
            return None

    def result(self):
        fx, fxn, ep, d, sc, inserts = self.fx, self.fxn, self.ep, self.dir, self.script, self.inserts
        brand = {'brand_color': _or(d.get('brand_color'), '#111111'), 'accent_color': _or(d.get('accent_color'), '#E53935'), 'logo_url': _or(d.get('logo_url'), ''),
                 'channel': _or(d.get('name'), ''), 'title': _cut(js_str(_or(sc.get('title'), _or(sc.get('yt_title'), ''))), 90)}
        edl = {'episode_id': ep.get('id'), 'source': 'raw.mp4',
               'keep': [dict({'in_ms': jround(a), 'out_ms': jround(b)}, **({'speed': sp} if sp > 1 else {})) for a, b, sp in self.keep],
               'inserts': inserts, 'shorts': self.shorts, 'srt': self.srt, 'duration_ms': jround(self.total), 'brand': brand,
               'sfx': fx('fx_sfx'), 'bleep': fx('fx_bleep'), 'pip_docs': fxn('fx_pip_docs'), 'exit_fx': fxn('fx_exit'), 'zoom': 'auto' if fx('fx_zoom') else 'off',
               'denoise': fx('fx_denoise'), 'shorts_layout': 'auto' if fx('fx_shorts_fit') else 'crop',
               'pip_mix': fxn('fx_pip_mix'),              # ведущий в окошке 60/40 (04.12): окошко и сдвиг карточки — у всех вставок с окошком
               'pip_look': 2 if fxn('fx_ins_look') else 1,   # 23.12 «Новый вид вставок»: окошко ведущего со скруглением, лицо крупнее
               **({'say': [_cut((js_str(sg['heading']) + '. ' if _or(sg.get('heading'), '') else '') + js_str(_or(sg.get('text'), '')), 20000) for sg in self.segs]}
                  if fxn('fx_sub_fix') else {}),   # 23.12 «Субтитры по сценарию»; 25.12 — и заголовки сюжетов: их читают вслух
               'short_look': 2 if fxn('fx_short_inserts') else 1,   # 23.12 «Вставки в шортсах»: шортс собирается со вставками длинного, шаблоны 9:16
               'stinger_intro': self.STING and not self.F40, **({'no_intro': True} if self.F40 else {}),               # 05.12: заставка выпуска — «Радар»
               'gaps': [{'at_ms': jround(h), 'dur_ms': GAP_MS} for _T, h in self.GAPS],   # 05.12: вклейки под «Радар» без паузы
               'soft_cuts': fx('fx_soft_cuts'),           # мягкие склейки (04.12): звук на стыке плавно уходит и возвращается за 15 мс
               'file_check': fxn('fx_file_check'),        # проверка готового файла FFmpeg (03.12, 10д п. 3)
               'audio_master': fxn('fx_audio_master'),    # 18.12 (Главный план 6.1): второй проход звука — −14 LUFS, пик ≤ −1 dBTP
               'keyguard': fxn('fx_keyguard'),            # 06.12 NODA: замазывать ключи и токены на записи экрана (Tesseract)
               'chunk_cache': fxn('fx_fast_redo'),        # пересборка только изменённых кусков (03.12): после проверки кадров и с монтажного стола
               'chunk_by_cuts': fx('fx_chunk_by_cuts')}   # 10.12: куски по склейкам записи — «Пересобрать» берёт готовое у прошлого номера
        if fx('fx_short_chunks'):
            edl['chunk_s'] = 120                          # 15.12: куски по 2 мин записи вместо 4 — правка пересобирает кусок вдвое короче
        if not fx('fx_render_par'):
            edl['par'] = 0                                # 25.12 «Быстрая сборка» выключена: куски, звук и проверки — по очереди, как раньше
        edl.update({'stinger_quiet': fx('fx_stinger_quiet'),   # 14.12: под «Радаром» и заставкой в начале — без микрофона ведущего
                    'review_reel': fx('fx_review_reel'), 'review': self.review,   # 14.12: нарезка мест для проверки (→ «Превью»)
                    'words': [[w['s'], w['e'], w['w']] for w in self.words]})     # слова в новом времени: субтитры с подсветкой активного слова
        out = self.to_out
        stats = {'total_ms': jround(self.total), 'cut_ms': jround((self.full[1] - self.full[0]) - self.total), 'cuts': len(self.merged), 'manual_cuts': len(self.MANUAL),
                 'hidden_cuts': [{'at_ms': jround(out(h['at'])), 'kind': h['kind'], 'text': _cut(js_str(h['text']), 80)} for h in self.hidden],
                 'inserts_placed': len(inserts), 'inserts_missed': self.missed,
                 'low_conf': [{'marker': p['marker'], 'at_ms': p['at_ms'], 'conf': p['conf']} for p in inserts if p['conf'] < 0.8],   # неуверенные места → человеку на проверку
                 'shorts': len(self.shorts), 'settings': {'cut_pauses': self.CUT_PAUSES, 'cut_retakes': self.CUT_RETAKES, 'pause_cut_ms': self.PAUSE_MS, 'pause_keep_ms': self.KEEP_MS},
                 'speedups': len(self.speed_segs), 'screen_share': None if self.SCREEN is not None and self.SCREEN != self.SCREEN else self.SCREEN, 'retakes': len(self.retakes)}
        if self.SALIGN:   # 18.12 дубли по сценарию
            stats['script_align'] = {'jumps': self.SA['jumps'], 'found': len(self.sa_found), 'doubt': len(self.sa_doubt),
                                     'doubts': [{'from': x['from'], 'till': x['till'], 'conf': jround(x['conf'] * 100) / 100} for x in self.sa_doubt[:30]]} \
                if self.SA else {'off': 'выравнивание не вышло — дубли как раньше'}
        stats['local_asr'] = self.local_asr_note()
        if self.EAR:
            stats['ear'] = _or(self.EAR.get('stats'), None)   # 22.12: сколько склеек чистых, что вырезано и возвращено по звуку
        if self.SKIP:   # 25.12: сюжеты, которых в записи нет — для «Превью» и памяти выпусков
            stats['skipped'] = [{'n': i + 1, 'title': _cut(_t(self.segs[i], 'heading'), 120)} for i in sorted(self.UNREAD)]
        if self.shorts_missed:
            stats['shorts_missed'] = self.shorts_missed
        if self.shorts_facts:
            stats['shorts_facts'] = self.shorts_facts
        if self.F40:   # 29.12: картинок в первые 40 секунд
            stats['first40'] = sum(1 for p in self.inserts if p['at_ms'] < 40000 and p['kind'] not in ('chapter', 'stinger', 'lower', 'callout'))
        stats['host_fills'] = len(self.fills)   # 05.12: сколько раз сработало «не дольше 30 с одному в кадре»
        stats['stingers'] = sum(1 for p in inserts if p['kind'] == 'stinger')   # 05.12: сколько «Радаров» встало между темами
        stats['stinger_gaps'] = len(self.GAPS)
        stats['repeats'] = [{'at_ms': jround(out(r['at'])), 'kind': r['kind'], 'text': _cut(r['text'], 100)} for r in self.repeats]   # повторы вне сценария (04.12)
        if self.OPS:
            stats['opinion'] = [{'seg': r['seg'] + 1, 'from_ms': jround(r['a_ms']), 'to_ms': jround(r['b_ms'])} for r in self.OPR]
            stats['opinion_missed'] = len(self.OPS) - len(self.OPR)
        shown = {p['marker'] for p in inserts}
        credits = list(dict.fromkeys(r['note'] for r in self.ins if _s(r, 'marker') in shown and _or(r.get('note'), None) is not None))
        meta = {'stats': stats, 'chapters_text': self.chapters_text, 'credits': credits,
                'shorts': [dict({'name': x['name'], 'title': x['title']},
                                **({'opinion': True, 'text': _cut(' '.join(js_str(w['w']) for w in x['words']), 1500)} if x['name'] in self.op_shorts else
                                   {'text': _cut(' '.join(js_str(w['w']) for w in x['words']), 1500)} if int(x['name'][6:]) in self.shorts_facts else {})) for x in self.shorts]}
        return _clean_num({'episode_id': ep.get('id'), 'edl': edl, 'chapters_text': self.chapters_text, 'stats': stats, 'meta': meta})

    def run(self):
        self.find_cuts()
        self.timeline()
        self.place_inserts()
        self.find_chapters()
        self.find_opinion()
        self.place_chapters()
        self.place_labels()
        self.place_stingers()
        self.settle()
        self.fill_host()
        self.subtitles()
        self.make_shorts()
        self.chapters_list()
        self.review_list()
        return self.result()


def build(ep, tr, ins, dirs, au=None):
    """План монтажа выпуска. dirs — строки направлений (нужная — по ep.direction_id) или одна строка."""
    return Plan(ep or {}, tr or {}, ins or [], [dirs] if isinstance(dirs, dict) else dirs, au).run()


def diff(a, b, path='', out=None, limit=40):
    """Чем план b отличается от a: список строк «место: было → стало» (для сверки JS и Python)."""
    out = [] if out is None else out
    if len(out) >= limit:
        return out
    if isinstance(a, dict) and isinstance(b, dict):
        for k in list(a) + [k for k in b if k not in a]:
            if (k in a) != (k in b):
                out.append('%s.%s: %s' % (path, k, 'только в JS' if k in a else 'только в Python'))
            else:
                diff(a[k], b[k], '%s.%s' % (path, k) if path else str(k), out, limit)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            out.append('%s: длина %d → %d' % (path, len(a), len(b)))
        for i, (x, y) in enumerate(zip(a, b)):
            diff(x, y, '%s[%d]' % (path, i), out, limit)
    elif isinstance(a, bool) != isinstance(b, bool) or a != b:
        out.append('%s: %s → %s' % (path, json.dumps(a, ensure_ascii=False)[:120], json.dumps(b, ensure_ascii=False)[:120]))
    return out[:limit]


if __name__ == '__main__':   # python3 worker/plan.py <plan_in.json.gz> — посчитать план по сохранённому входу (папка выпуска на сервере)
    import gzip
    import sys
    with (gzip.open if sys.argv[1].endswith('.gz') else open)(sys.argv[1], 'rt', encoding='utf-8') as f_:
        print(json.dumps(build(**json.load(f_)), ensure_ascii=False))
