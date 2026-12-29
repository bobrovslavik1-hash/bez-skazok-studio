"""Что заходит, а что нет (29.12, задача 97). Алекс: «вести статистику по словам-паразитам, по тексту, по картинкам, по голосу, по
вставленным кадрам, по длительности, по хукам… чтобы было на основании чего менять в лучшую сторону».

Две таблицы, считает код, $0. Берут то, что уже собрано (месячный пакет, кривые удержания, монтажные планы), ничего не меняют.

1. links — признак выпуска против результата: живость голоса, паразиты, темп, длина, вставки, текст, заголовок, час выхода → сколько
   осталось через 30 секунд и 3 минуты, просмотры за сутки и неделю. Связь по рангам (Спирмен); случайность — перестановками; «при равной
   длине» — чтобы длинный выпуск не выдавал себя за слова-паразиты (в декабре именно так и было). Связь — подозреваемый, а не причина:
   проверяют опытом «через выпуск».
2. screen — что было на экране, когда уходили. YouTube отдаёт 100 точек на любой ролик (у выпуска 23 минуты — раз в 14 секунд, у короткого
   на три минуты — раз в 2). В каждом отрезке — доля времени каждого вида вставок; против ухода, обычного для этого места ролика; ведущий без
   вставки — точка отсчёта. Разброс — «выкинь один выпуск» (складной нож). 27 шаблонов порознь на наших просмотрах не различить —
   поэтому семьями. Какая сцена стояла, пишет сервер монтажа (out/screen.json → meta.screen); у прежних выпусков — монтажный план.

3. titles — о чём заголовок нарезки против просмотров за первые сутки (у всех одинаковый возраст, закрытые не в счёт). Нарезок до трёх в день, поэтому
   заголовки и крючки проверяются на них быстрее, чем на длинных.

Слова: «уверенно» — разброс мал и выпусков от восьми, «похоже» — указывает, но проверить, остальное — «пока непонятно»."""
import datetime as dt
import json
import logging
import math
import os
import random
import re
import statistics
import time

from . import config, db, speech

log = logging.getLogger('studio.whatworks')
MIN_N = 12            # меньше двенадцати выпусков — связь не считаем
PERM = 600
START_S = 75          # начало ролика уходит по своим законам («крючок») — оно считается отдельно
DAYS = 60
CACHE_S = 6 * 3600
_CACHE: dict = {}

# признак → (название, когда его больше, когда его меньше)
FEATURES = (('v_pitch_st', 'живость голоса', 'Голос живее', 'Голос спокойнее'), ('speech_fillers_per_min', 'слова-паразиты', 'Больше слов-паразитов', 'Меньше слов-паразитов'),
            ('speech_wpm', 'темп речи', 'Речь быстрее', 'Речь медленнее'), ('speech_stumbles_per_min', 'запинки', 'Больше запинок', 'Меньше запинок'),
            ('speech_opinion_own_pct', 'свои слова в мнении', 'Больше своих слов в мнении', 'Меньше своих слов в мнении'),
            ('minutes', 'длина выпуска', 'Выпуск длиннее', 'Выпуск короче'), ('stories', 'число сюжетов', 'Больше сюжетов', 'Меньше сюжетов'),
            ('f_story_med_s', 'длина сюжета', 'Сюжеты длиннее', 'Сюжеты короче'), ('f_first_insert_s', 'первая вставка', 'Первая вставка позже', 'Первая вставка раньше'),
            ('f_inserts_per_min', 'частота вставок', 'Вставки чаще', 'Вставки реже'), ('f_host_share', 'доля ведущего', 'Больше ведущего без вставок', 'Меньше ведущего без вставок'),
            ('txt_links', 'пустые связки в тексте', 'Больше пустых связок', 'Меньше пустых связок'), ('w_t_len', 'длина заголовка', 'Заголовок длиннее', 'Заголовок короче'),
            ('w_t_neg', 'негатив в заголовке', 'Больше негатива в заголовке', 'Меньше негатива в заголовке'), ('w_c_words', 'слова на обложке', 'Больше слов на обложке', 'Меньше слов на обложке'),
            ('pub_hour', 'час выхода', 'Выпуск вышел позже', 'Выпуск вышел раньше'))
RESULTS = (('yt_d7_views', 'просмотров за неделю', 'n'), ('yt_d1_views', 'просмотров за сутки', 'n'), ('ret_at180s', 'зрителей на 3-й минуте', 'pct'), ('ret_at30s', 'зрителей на 30-й секунде', 'pct'))
LENGTHY = {'minutes', 'stories'}      # сами и есть длина — «при равной длине» к ним не применяем

# что на экране → семья
FAMILY = {'source_media': 'фото и видео', 'wikimedia': 'фото и видео', 'stock': 'фото и видео', 'video': 'фото и видео', 'screenshot': 'скрин статьи или поста', 'post': 'скрин статьи или поста',
          'card': 'карточка с текстом', 'callout': 'карточка с текстом', 'diagram': 'карточка с текстом', 'quote': 'цитата', 'number': 'цифра', 'map': 'карта'}
SWITCH = ('stinger', 'chapter')       # смена темы
FAMS = tuple(dict.fromkeys(FAMILY.values()))
# живые сцены (worker/scenes, 27 шаблонов) — в те же семьи: «карта» остаётся картой, живая она или картинкой
SCENES = {**{k: 'карта' for k in ('flyto', 'route', 'strike', 'missiles', 'points', 'weather', 'energy', 'shot', 'attack')},
          **{k: 'цифра' for k in ('number', 'count', 'money', 'tally', 'percent', 'compare', 'growth', 'poll')}, 'quote': 'цитата', 'doc': 'скрин статьи или поста',
          'before': 'фото и видео', 'ba': 'фото и видео', 'person': 'карточка с текстом', 'steps': 'карточка с текстом', 'time': 'карточка с текстом'}


# ---------- числа ----------
def _ok(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _ranks(xs: list) -> list:
    o = sorted(range(len(xs)), key=lambda i: xs[i])
    r, i = [0.0] * len(xs), 0
    while i < len(o):
        j = i
        while j + 1 < len(o) and xs[o[j + 1]] == xs[o[i]]:
            j += 1
        for k in range(i, j + 1):
            r[o[k]] = (i + j) / 2.0
        i = j + 1
    return r


def _norm(xs: list) -> list | None:
    m = sum(xs) / len(xs)
    d = [x - m for x in xs]
    s = sum(x * x for x in d) ** .5
    return [x / s for x in d] if s > 1e-9 else None


def _dot(a: list, b: list) -> float:
    return sum(x * y for x, y in zip(a, b))


def spearman(a: list, b: list, rnd: random.Random, by: list | None = None, n: int = PERM) -> tuple | None:
    """(связь −1…1, доля случайных перемешиваний не слабее). by — третий признак, при равном значении которого сравниваем."""
    x, y = _norm(_ranks(a)), _norm(_ranks(b))
    if x is None or y is None:
        return None
    if by is not None:
        z = _norm(_ranks(by))
        if z is not None:
            x = _norm([p - _dot(x, z) * q for p, q in zip(x, z)])
            y = _norm([p - _dot(y, z) * q for p, q in zip(y, z)])
            if x is None or y is None:
                return None
    r, hit, s = _dot(x, y), 0, list(y)
    for _ in range(n):
        rnd.shuffle(s)
        hit += abs(_dot(x, s)) >= abs(r) - 1e-9
    return r, (hit + 1) / (n + 1)


def _thirds(a: list, b: list) -> tuple:
    """Медиана результата в нижней и в верхней трети признака."""
    o = sorted(range(len(a)), key=lambda i: a[i])
    k = max(3, len(o) // 3)
    return statistics.median(b[i] for i in o[:k]), statistics.median(b[i] for i in o[-k:])


def links(eps: list) -> dict:
    """Признаки выпусков против результатов. found — подозреваемые (сильнейшие сверху), none — где разницы не видно, few — мало выпусков."""
    found, none, few = [], [], []
    for key, name, more, less in FEATURES:
        best, had = None, False
        for m, what, unit in RESULTS:
            rows = [(e[key], e[m], e.get('minutes')) for e in eps if _ok(e.get(key)) and _ok(e.get(m))]
            if len(rows) < MIN_N:
                continue
            had = True
            a, b, c = ([r[i] for r in rows] for i in range(3))
            rnd = random.Random(f'{key}|{m}|{len(rows)}')      # одни и те же данные — один и тот же ответ
            x = spearman(a, b, rnd)
            if not x:
                continue
            r, p = x
            if key not in LENGTHY and all(_ok(v) for v in c) and p <= .05:
                y = spearman(a, b, rnd, c)
                if not y or y[1] > .05 or y[0] * r < 0:      # держалось только на длине
                    p = max(p, .5)
            if abs(r) >= .5 and p <= .02 and (best is None or p < best['p']):
                lo, hi = _thirds(a, b)
                best = {'key': key, 'name': name, 'metric': m, 'what': what, 'unit': unit, 'rho': round(r, 2), 'p': round(p, 4), 'n': len(rows), 'low': lo, 'high': hi, 'level': 'похоже'}
        if best:
            up = best['high'] >= best['low']
            hi, lo = (best['high'], best['low']) if up else (best['low'], best['high'])
            best['text'] = f"{more if up else less} — больше {best['what']}: {_say(hi, best['unit'])} против {_say(lo, best['unit'])}"
            found.append(best)
        else:
            (none if had else few).append(name)
    return {'found': sorted(found, key=lambda x: x['p']), 'none': none, 'few': few, 'n': len(eps)}


def _say(v, unit: str) -> str:
    return f'{v * 100:.0f}\u00a0%' if unit == 'pct' else f'{int(round(v)):,}'.replace(',', '\u00a0')      # неразрывный пробел: «1 368» и «34 %» не рвутся на строки


# ---------- какую разницу вообще видно ----------
SEE_DAYS, SEE_PER = 20, 7      # двадцать дней — около четырнадцати длинных: семь по-новому, семь по-старому
SEE = (('ret_at30s', 'осталось через 30 секунд', 'pp'), ('ret_at180s', 'осталось через 3 минуты', 'pp'), ('ctr_w1', 'нажимают на обложку', 'pp'),
       ('yt_d7_views', 'просмотры длинного за неделю', 'x'), ('cut_d1_views', 'просмотры нарезки за сутки', 'x'))


def visible(eps: list) -> list:
    """Наименьшая разница, которую видно за 20 дней «через раз» (7 на 7 выпусков; заметить с вероятностью 80 %, ошибиться — 5 %): 2,8 разброса на √(2/n).
    pp — процентные пункты, x — во сколько раз. Просмотры длинных прыгают от темы (в декабре от 68 до 6197) — по ним видно только разницу в разы,
    поэтому опыт на длинных меряют досмотром и нажатиями, а заголовки и крючки — нарезками."""
    out = []
    for key, name, unit in SEE:
        v = [float(e[key]) for e in eps if _ok(e.get(key)) and (unit == 'pp' or e[key] > 0)]
        if len(v) < 8:
            continue
        d = 2.8 * statistics.stdev([math.log(x) for x in v] if unit == 'x' else v) * math.sqrt(2 / SEE_PER)
        out.append({'key': key, 'name': name, 'unit': unit, 'see': round(math.exp(d), 1) if unit == 'x' else round(d * 100, 1), 'n': len(v)})
    return out


# ---------- заголовки нарезок ----------
HIT_RE = re.compile(r'удар|ракет|дрон|беспилот|взрыв|обстрел|\bбь[её]т|атак|разбит', re.I)
CALL_RE = re.compile(r'отсроч|\bброн[ьи]\b|\bтцк\b|мобилиз|призыв|повестк', re.I)
TITLES = (('hit', 'удар, ракета, дрон'), ('call', 'мобилизация, отсрочки, бронь'), ('name', 'имя политика'), ('num', 'цифра'), ('ask', 'вопрос'), ('own', 'мнение ведущего'))
MAIN = ('main', 'о главной новости дня')      # 29.12 (задача 100): тест «Первая нарезка — главная новость» — против двух других нарезок того же выпуска


def title_marks(text: str, own: bool = False) -> dict:
    """О чём заголовок нарезки: признаки из TITLES → да/нет."""
    from . import words
    t = re.sub(r'#\w+', '', str(text or ''))
    return {'hit': bool(HIT_RE.search(t)), 'call': bool(CALL_RE.search(t)), 'name': bool(words.persons(t)), 'num': bool(words.has_number(t)), 'ask': '?' in t, 'own': bool(own)}


def main_stats(xs: list) -> dict | None:
    """Нарезка о главной новости против остальных нарезок ТОГО ЖЕ выпуска: день у них один, поэтому тема дня сравнению не мешает. xs — нарезки с полями ep, main, v.
    Случайность — перестановками внутри выпуска: «какая из трёх могла быть главной»."""
    by: dict = {}
    for x in xs:
        if x.get('main') is not None and x.get('ep'):
            by.setdefault(x['ep'], []).append(x)
    eps = [ys for _e, ys in sorted(by.items()) if 0 < sum(bool(y['main']) for y in ys) < len(ys)]
    if len(eps) < 4:
        return None
    logs = [([math.log(y['v'] + 1) for y in ys], [i for i, y in enumerate(ys) if y['main']]) for ys in eps]
    gap = lambda ls, ix: statistics.fmean(ls[i] for i in ix) - statistics.fmean(v for i, v in enumerate(ls) if i not in ix)      # noqa: E731
    d, rnd, hit = abs(statistics.fmean(gap(*x) for x in logs)), random.Random(f'main|{len(eps)}'), 0
    for _ in range(PERM * 3):
        hit += abs(statistics.fmean(gap(ls, rnd.sample(range(len(ls)), len(ix))) for ls, ix in logs)) >= d - 1e-9
    a, b = [y['v'] for ys in eps for y in ys if y['main']], [y['v'] for ys in eps for y in ys if not y['main']]
    p, n = (hit + 1) / (PERM * 3 + 1), len(eps)
    return {'key': MAIN[0], 'name': MAIN[1], 'with': statistics.median(a), 'without': statistics.median(b), 'n_with': len(a), 'n_without': len(b), 'p': round(p, 4), 'episodes': n,
            'better': sum(gap(*x) > 0 for x in logs), 'level': 'уверенно' if p <= .01 and n >= 10 else 'похоже' if p <= .05 and n >= 5 else 'пока непонятно'}


def title_stats(xs: list) -> dict:
    """xs — нарезки: {'v': просмотры за сутки, 't': заголовок, 'own': мнение ведущего}. Медиана с признаком и без; случайность — перестановками логарифмов."""
    if len(xs) < MIN_N:
        return {'rows': [], 'n': len(xs)}
    marks, rows = [title_marks(x['t'], x.get('own')) for x in xs], []
    for key, name in TITLES:
        a, b = [x['v'] for x, m in zip(xs, marks) if m[key]], [x['v'] for x, m in zip(xs, marks) if not m[key]]
        if min(len(a), len(b)) < 4:      # меньше четырёх с одной стороны — не сравниваем
            continue
        la, al = [math.log(v + 1) for v in a], [math.log(v + 1) for v in a + b]
        d, rnd, hit, k = abs(statistics.fmean(la) - statistics.fmean(al[len(a):])), random.Random(f'{key}|{len(xs)}'), 0, len(a)
        for _ in range(PERM * 3):
            rnd.shuffle(al)
            hit += abs(statistics.fmean(al[:k]) - statistics.fmean(al[k:])) >= d - 1e-9
        p, small = (hit + 1) / (PERM * 3 + 1), min(len(a), len(b))
        rows.append({'key': key, 'name': name, 'with': statistics.median(a), 'without': statistics.median(b), 'n_with': len(a), 'n_without': len(b), 'p': round(p, 4),
                     'level': 'уверенно' if p <= .01 and small >= 10 else 'похоже' if p <= .05 and small >= 5 else 'пока непонятно'})
    rows += [r for r in [main_stats(xs)] if r]
    return {'rows': sorted(rows, key=lambda r: r['p']), 'n': len(xs)}


def titles(did: str, d0: dt.date, d1: dt.date, ws: str = config.WORKSPACE) -> dict:
    """Нарезки выпусков за d0…d1: заголовок против просмотров первых суток."""
    from . import cuts, monthpack
    rows = [it['row'] for day, it in monthpack._all_episodes(did, ws)[0] if d0 <= day <= d1 and it['row'].get('status') != 'deleted']
    first, xs = cuts._early([r['id'] for r in rows], ws), []
    for eid, cs in cuts.for_episodes(rows, ws).items():
        for c in cs:
            v, _l, _c, age = first.get((eid, c['item'])) or (0, 0, 0, 0)
            if (age or 0) >= 1200 and (v or 0) > cuts.CLOSED_MAX and c.get('title'):
                xs.append({'v': v, 't': c['title'], 'own': c.get('opinion'), 'main': c.get('main'), 'ep': eid})
    return title_stats(xs)


# ---------- что на экране ----------
def _solve(A: list, y: list) -> list:
    """Гаусс с выбором строки; вырожденный столбец (вставок такого вида нет) даёт ноль."""
    n = len(y)
    M = [list(r) + [v] for r, v in zip(A, y)]
    for i in range(n):
        k = max(range(i, n), key=lambda j: abs(M[j][i]))
        M[i], M[k] = M[k], M[i]
        if abs(M[i][i]) < 1e-12:
            continue
        for j in range(i + 1, n):
            f = M[j][i] / M[i][i]
            if f:
                M[j] = [p - f * q for p, q in zip(M[j], M[i])]
    x = [0.0] * n
    for i in range(n - 1, -1, -1):
        x[i] = (M[i][n] - sum(M[i][j] * x[j] for j in range(i + 1, n))) / M[i][i] if abs(M[i][i]) >= 1e-12 else 0.0
    return x


def family(x) -> str | None:
    """[с, по, вид(, сцена)] → семья; ведущий, подписи и смена темы — None."""
    if x[2] == 'scene':
        return SCENES.get(x[3] if len(x) > 3 else '', 'карточка с текстом')
    return FAMILY.get(x[2])


def topics(scr: list) -> list:
    """Секунды, когда началась новая тема: конец перехода; у выпусков без переходов — начало карточки сюжета."""
    st = [x[1] for x in scr if x[2] == 'stinger']
    return sorted(st + [x[0] for x in scr if x[2] == 'chapter' and not any(abs(x[0] - t) < 8 for t in st)])


def _steps(ep: dict) -> list:
    """Отрезки одного ролика: [вес — сколько зрителей было, уход сверх обычного для этого места, уход, признаки]."""
    r = {int(round(p[0] * 100)): float(p[1]) for p in ep['curve'] if len(p) > 1 and p[1] is not None}
    D, views = float(ep['duration'] or 0), max(1, int(ep.get('views') or 0))
    if D < 120 or len(r) < 90:
        return []
    start = min(START_S, D * .12)
    loss = {k: (r[k - 1] - r[k]) / r[k - 1] for k in range(2, 101) if k in r and r.get(k - 1, 0) > 0}
    spans = [(float(x[0]), float(x[1]), f) for x in ep['screen'] for f in [family(x)] if f]
    new_at = topics(ep['screen'])
    out = []
    for k, h in loss.items():
        if (k - 2) / 100 * D < start or k > 97:
            continue
        near = [j for j in range(k - 9, k + 10) if j != k and j in loss and (j - 2) / 100 * D >= start and j <= 97]
        if len(near) < 6:
            continue
        w = sum(r[j - 1] for j in near)
        base = sum(r[j - 1] * loss[j] for j in near) / w
        t0, t1 = (k - 2) / 100 * D, k / 100 * D        # точка — доля смотревших отрезок; уход между k-1 и k — то, что показали в них обоих
        sh = {f: 0.0 for f in FAMS}
        for a, b, f in spans:
            if b > t0 and a < t1:
                sh[f] += (min(b, t1) - max(a, t0)) / (t1 - t0)
        mid = (k - 1) / 100 * D
        new = any(mid <= t < t1 for t in new_at)      # новая тема началась в этом отрезке
        was = any(t0 <= t < mid for t in new_at)
        out.append((views * r[k - 1], h - base, h, [1.0, float(new), float(was)] + [min(1.0, sh[f]) for f in FAMS]))
    return out


def _fit(rows: list) -> tuple:
    n = len(rows[0][3])
    A, y, wl, w = [[0.0] * n for _ in range(n)], [0.0] * n, 0.0, 0.0
    for q, d, h, f in rows:
        w += q
        wl += q * h
        for i in range(n):
            if f[i]:
                qi = q * f[i]
                y[i] += qi * d
                for j in range(n):
                    A[i][j] += qi * f[j]
    for i in range(n):
        A[i][i] += 1e-6 * max(1.0, w)
    return _solve(A, y), (wl / w if w else 0)


def screen(eps: list) -> dict:
    """eps: [{curve, duration, views, screen: [(начало, конец, вид)]}] → насколько чаще или реже уходят под каждым видом вставки."""
    parts = [p for p in (_steps(e) for e in eps) if p]
    if len(parts) < 5:
        return {'rows': [], 'episodes': len(parts), 'viewers': 0}
    full, avg = _fit([x for p in parts for x in p])
    if avg <= 0:
        return {'rows': [], 'episodes': len(parts), 'viewers': 0}
    jk = [_fit([x for j, p in enumerate(parts) if j != i for x in p])[0] for i in range(len(parts))]
    n, names = len(parts), ['смена темы', None] + list(FAMS)
    count = {f: 0 for f in FAMS}
    count['смена темы'] = 0
    seen = {f: 0 for f in count}
    for e in eps:
        ks = [family(x) for x in e['screen']] + ['смена темы'] * len(topics(e['screen']))
        for f in count:
            c = ks.count(f)
            count[f] += c
            seen[f] += c > 0
    out = []
    for i, name in enumerate(names):
        if not name:
            continue
        v = [j[i + 1] for j in jk]
        m = sum(v) / n
        se = ((n - 1) / n * sum((x - m) ** 2 for x in v)) ** .5
        b = full[i + 1]
        if not count[name] or se <= 0:
            continue
        z = b / se
        level = 'уверенно' if abs(z) >= 3 and seen[name] >= 8 else 'похоже' if abs(z) >= 2 and seen[name] >= 5 else 'пока непонятно'
        out.append({'name': name, 'pct': round(b / avg * 100), 'se': round(se / avg * 100), 'z': round(z, 1), 'n': count[name], 'episodes': seen[name], 'level': level})
    order = {'уверенно': 0, 'похоже': 1, 'пока непонятно': 2}
    return {'rows': sorted(out, key=lambda x: (order[x['level']], x['pct'])), 'episodes': n, 'viewers': int(sum(x[0] for p in parts for x in p[:1]))}


# ---------- что было на экране: файл сервера монтажа → выпуск ----------
def collect(ws: str = config.WORKSPACE) -> int:
    """out/screen.json готовых роликов (worker: vertical.screen_note) → k_episodes.meta.screen: папка выпуска живёт неделю, а кривая YouTube
    дозревает дольше. Пересобрали ролик — файл новее, берём заново. Карточка коротких помнит только номер вставки — вид берём из сценария."""
    if not db.table_exists('k_episodes'):
        return 0
    n = 0
    for r in db.q("SELECT id, meta->>'script_id' AS sid, meta->>'screen_at' AS at FROM k_episodes WHERE mode NOT IN ('sources', 'topic', 'base') AND updated_at > now() - interval '9 days' "
                  "AND status IN ('preview_ready', 'partial', 'publish_requested', 'publishing', 'published')"):
        f = os.path.join(config.MEDIA_DIR, r['id'], 'out', 'screen.json')
        try:
            at = str(int(os.path.getmtime(f)))
            if at == (r['at'] or ''):
                continue
            with open(f, encoding='utf-8') as h:
                on = json.load(h).get('on') or []
        except (OSError, ValueError):
            continue
        s = db.q1("SELECT script->'inserts' AS i FROM k_episodes WHERE id = %s", (r['sid'] or r['id'],)) or {}
        kinds = {str(i.get('marker')): str(i.get('kind') or '') for i in s.get('i') or [] if isinstance(i, dict)}
        scr = []
        for x in on[:400]:
            if isinstance(x, list) and len(x) >= 5 and _ok(x[0]) and _ok(x[1]):
                kind = {'image': 'source_media', 'video': 'source_media'}.get(x[2], x[2])
                scr.append([x[0], x[1], kinds.get(str(x[4])) or kind if kind == 'card' else kind, x[3]])
        db.x("UPDATE k_episodes SET meta = COALESCE(meta, '{}'::jsonb) || %s WHERE id = %s", (db.Jsonb({'screen': scr, 'screen_at': at}), r['id']))
        n += 1
    return n


def loop() -> None:
    time.sleep(90)
    while True:
        for what, fn in (('что было на экране', collect), ('речь коротких', speech.shorts_collect)):
            try:
                fn()
            except Exception as e:   # noqa
                log.warning('%s: %s', what, e)
        time.sleep(600)


# ---------- из базы ----------
def _load(did: str, d0: dt.date, d1: dt.date, ws: str) -> list:
    from . import monthpack, stats
    nums, out = stats._nums(ws), []
    items = [(day, it) for day, it in monthpack._all_episodes(did, ws)[0] if d0 <= day <= d1 and it['row'].get('status') != 'deleted']
    ids = [it['row']['id'] for _d, it in items]
    if not ids or not db.table_exists('studio_stats_yt'):
        return []
    curves = {r['episode_id']: r['data'] for r in db.q(
        "SELECT DISTINCT ON (episode_id) episode_id, data FROM studio_stats_yt WHERE workspace_id = %s AND kind = 'retention' AND episode_id = ANY(%s) ORDER BY episode_id, day DESC", (ws, ids))}
    plans = {r['id']: r for r in db.q("SELECT id, edl->'inserts' AS ins, meta->'screen' AS scr, meta->'stats'->>'total_ms' AS ms, meta->'v_result'->>'duration' AS vd FROM k_episodes WHERE id = ANY(%s)",
                                      (list(curves),))} if curves else {}
    for i, c in curves.items():
        p, c = plans.get(i) or {}, c if isinstance(c, dict) else {}
        scr = [tuple(x[:4]) for x in p.get('scr') or [] if isinstance(x, list) and len(x) > 2] if isinstance(p.get('scr'), list) else \
            [(float(x['at_ms']) / 1000, (float(x['at_ms']) + float(x.get('dur_ms') or 0)) / 1000, str(x.get('kind') or '')) for x in p.get('ins') or []
             if isinstance(x, dict) and _ok(x.get('at_ms'))]
        dur = c.get('duration') or float(p.get('ms') or 0) / 1000 or float(p.get('vd') or 0)
        if c.get('curve') and dur and scr:
            out.append({'id': i, 'curve': c['curve'], 'duration': dur, 'views': ((nums.get(i) or {}).get('youtube') or {}).get('views'), 'screen': scr})
    return out


def build(did: str = 'news', ws: str = config.WORKSPACE, days: int = DAYS, eps: list | None = None, d1: dt.date | None = None, fresh: bool = False) -> dict:
    """Все три таблицы за последние days дней. Кэш 6 часов: кривые YouTube обновляются раз в сутки."""
    from . import monthpack
    d1 = d1 or monthpack.today()
    key, now = (ws, did, days, d1), time.monotonic()
    if not fresh and eps is None and key in _CACHE and now - _CACHE[key][0] < CACHE_S:
        return _CACHE[key][1]
    d0 = d1 - dt.timedelta(days=days - 1)
    if eps is None:
        eps, m = [], d0.replace(day=1)
        while m <= d1:
            eps += [e for e in monthpack.build(did, m.strftime('%Y-%m'), False, ws).get('episodes') or [] if e.get('published') and d0.isoformat() <= e['published'] <= d1.isoformat()]
            m = (m + dt.timedelta(days=32)).replace(day=1)
    out = {'direction': did, 'from': d0.isoformat(), 'to': d1.isoformat(), 'links': links(eps), 'screen': screen(_load(did, d0, d1, ws)), 'titles': titles(did, d0, d1, ws), 'see': visible(eps)}
    _CACHE[key] = (now, out)
    return out
