"""Большие перечитки коротких (24.12, задача 83, стенд).

Ведущий прочитал весь текст два раза подряд, бросил на 80 % и начал сначала или после концовки перечитал кусок из середины. Поиск дублей длинных
(plan.py) смотрит не дальше 250 слов и 120 с и умеет только «вырезать от первой попытки до последней»: у трёхминутки в ролик шли оба чтения
(5 минут вместо 2:50), а перечитанная середина уносила с собой концовку.

Здесь: запись выравнивается со сценарием со свободными возвратами, по каждой фразе берётся последнее полное прочтение, куски — в порядке сценария.
Мелкие повторы (сбился в предложении, перечитал пару фраз) сюда не попадают: find() отвечает None, их, как и раньше, режет plan.py.

find(toks, words)  → {pieces: [(первое слово, последнее слово)…] в порядке сценария, forward, note, n, again} или None
build(src, …)      → запись, собранная заново в порядке сценария (нужна, только если перечитанный кусок записан позже того, что стоит после него)
"""
import os
import re

import numpy as np

import plan as MP

JUMP = 12.0          # цена перехода в другое место сценария: дешевле пяти совпавших подряд слов — не переход, а похожая фраза
SKIP, EXTRA, MISS = 1.0, 0.6, 2.0      # пропущенное слово сценария, лишнее слово речи, слово не то
HEARD = 0.34         # меньше такой доли слов фразы нет ни в одном чтении — её сказали своими словами или не читали
LIKE_BEST = 0.85     # крайняя фраза чтения годится, если прочитана почти как в лучшей попытке и до того же места
STRONG = 12          # столько совпавших слов — уже перечитка; меньше — цитата самого себя в своих словах
NEAR_S, NEAR_W = 90.0, 200             # ближе — дубль найдёт plan.py (его окно 120 с и 250 слов, с запасом)
SLACK = 4            # на столько слов сценария чтения могут не сойтись краями
PAUSE_S, FIX_S = 0.8, 60.0             # пауза между попытками; одиночную фразу исправляют не позже минуты (или в самом конце записи)
_END = re.compile(r'[.!?…]+[»"”)\]]*$')


def keys(texts):
    """Слова → (ключи для сверки, номер исходного слова): числа, латиница и окончания — как у дублей длинных."""
    try:
        import ear as ME
        a, ref = ME.tokens_of(texts)
    except Exception:  # noqa — без ear.py: по словам
        a, ref = [], []
        for i, t in enumerate(texts):
            for w in MP.norm0(t):
                a.append(w)
                ref.append(i)
    return [MP.rkey(x) for x in a], ref


def path(S, T):
    """Каждому слову записи — слово сценария (или −1: свои слова) и номер отрезка: новый отрезок — после перехода в другое место."""
    n, m = len(S), len(T)
    where = {}
    for i, k in enumerate(S):
        where.setdefault(k, []).append(i + 1)
    where = {k: np.array(v) for k, v in where.items()}
    idx = SKIP * np.arange(n + 1)
    V, G = -idx.copy(), 0.0
    step = np.zeros((m + 1, n + 1), np.int8)      # 0 — слово на место, 1 — пропуск слова сценария, 2 — лишнее слово, 3 — переход сюда
    step[0, 1:] = 1
    jump_from = np.zeros(m + 1, np.int32)         # откуда переход: −1 — из «своих слов», иначе место сценария
    own_from = np.full(m + 1, -1, np.int32)       # «свои слова» начались после этого места (−1 — продолжаются)
    for j in range(1, m + 1):
        js = where.get(T[j - 1])
        best = int(V.argmax())
        vbest = float(V[best])
        row = V - EXTRA
        code = np.full(n + 1, 2, np.int8)
        d = V[:-1] - MISS
        if js is not None:
            s = 3.0 if len(T[j - 1]) >= 3 else 1.0
            d[js - 1] = V[js - 1] + s
        up = d >= row[1:]
        row[1:] = np.where(up, d, row[1:])
        code[1:][up] = 0
        if js is not None:
            a, b = G - JUMP / 2, vbest - JUMP
            jump_from[j] = -1 if a >= b else best
            far = max(a, b) + s
            hit = far > row[js]
            row[js[hit]] = far
            code[js[hit]] = 3
        run = np.maximum.accumulate(row + idx) - idx
        code[run > row + 1e-9] = 1
        if vbest - JUMP / 2 > G:
            own_from[j], G = best, vbest - JUMP / 2
        V = run
        step[j] = code
    pos, part = [-1] * m, [-1] * m
    j, i, cur = m, int(V.argmax()), 0
    own = G > float(V.max())
    while j > 0:
        if own:                                   # слово j — свои слова; own_from[j] ≥ 0 — до него ведущий был на этом месте сценария
            if own_from[j] >= 0:
                i, own = int(own_from[j]), False
            j -= 1
            cur += 1 if not own else 0
            continue
        c = step[j, i]
        if c == 1:
            i -= 1
            continue
        part[j - 1] = cur
        if c == 2:
            j -= 1
        elif c == 0:
            if i > 0 and S[i - 1] == T[j - 1]:
                pos[j - 1] = i - 1
            i -= 1
            j -= 1
        else:
            pos[j - 1] = i - 1
            if jump_from[j] < 0:
                own = True
            else:
                i, cur = int(jump_from[j]), cur + 1
            j -= 1
        if i < 0:
            i = 0
    return pos, [cur - p if p >= 0 else -1 for p in part]


def stretches(pos, part):
    """Отрезки записи, прочитанные по сценарию подряд: {a, b — слова записи, at: {слово сценария: слово записи}}."""
    out = {}
    for j, p in enumerate(pos):
        if p < 0:
            continue
        r = out.setdefault(part[j], {'a': j, 'b': j, 'at': {}})
        r['b'] = j
        r['at'][p] = j
    rs = sorted(out.values(), key=lambda r: r['a'])
    for r in rs:
        r['lo'], r['hi'], r['n'] = min(r['at']), max(r['at']), len(r['at'])
    return rs


def sentences(toks):
    """Фразы сценария: [первое слово, последнее слово] по словам сценария; новый сюжет — новая фраза."""
    out, a = [], 0
    for i, t in enumerate(toks):
        last = i + 1 == len(toks)
        if last or _END.search(str(t[1])) or toks[i + 1][0] != t[0]:
            out.append((a, i))
            a = i + 1
    return out


def readings(rs, sents):
    """Отрезки → чтения: подряд и вперёд. {a, b — слова записи, lo, hi — слова сценария, at, old — докуда он дочитал раньше}. Новое чтение — когда
    вернулся назад или перепрыгнул через то, что уже читал: перечитал кусок и продолжил с места, где остановился. Пропущенное и нигде не прочитанное
    чтение не рвёт."""
    out, top, seen = [], -1, set()

    def skipped(a, b):   # между a и b — то, что он уже читал: дюжина слов или целая фраза
        return sum(1 for i in range(a + 1, b) if i in seen) >= STRONG or any(
            a < x and y < b and y - x >= 3 and sum(1 for i in range(x, y + 1) if i in seen) >= 0.6 * (y - x + 1) for x, y in sents)
    for r in rs:
        c = out[-1] if out else None
        if c is not None and r['lo'] > c['hi'] and not skipped(c['hi'], r['lo']):
            c.update(b=r['b'], hi=r['hi'], n=c['n'] + r['n'], at={**c['at'], **r['at']})
        else:
            out.append(dict(r, old=top))
        top = max(top, r['hi'])
        seen |= set(r['at'])
    for k, c in enumerate(out):
        c['k'] = k
    return out


def single(S, T, rs, hush, big):
    """Одна фраза или её часть, перечитанная между двумя паузами («последнюю цифру перепутал»): среди слов, которым места в сценарии не нашлось.
    Для path() по всей записи она слишком коротка — два перехода дороже, поэтому сверяем каждый такой кусок отдельно. Похожие слова посреди своей
    речи (с лишним, с пропусками, ни разу до того не прочитанные) — не она."""
    used = {j for r in rs for j in r['at'].values()}
    seen = {i for r in rs for i in r['at']}
    out, x = [], 0
    while x < len(T):
        if x in used:
            x += 1
            continue
        y = x
        while y + 1 < len(T) and y + 1 not in used and hush(y + 1) < PAUSE_S:
            y += 1
        if y - x >= 4 and hush(x) >= PAUSE_S:
            for r in stretches(*path(S, T[x:y + 1])):
                width = r['hi'] - r['lo'] + 1
                if r['n'] >= 5 and r['n'] >= LIKE_BEST * width and r['a'] <= 5 and big(x + r['a'], y) <= r['n'] + 2 and sum(1 for i in r['at'] if i in seen) >= 0.6 * r['n']:
                    out.append(dict(r, a=x + r['a'], b=x + r['b'], at={i: x + j for i, j in r['at'].items()}, solo=True))
        x = y + 1
    return out


def find(toks, words):
    """toks — слова сценария [(сегмент, как написано, …)], words — слова записи [начало, конец, слово] в секундах."""
    S, sref = keys([t[1] for t in toks])
    T, tref = keys([w[2] for w in words])
    if len(S) < 30 or len(T) < 30 or len(S) * len(T) > 40e6:
        return None
    W = lambda j: words[tref[j]]  # noqa: E731
    hush = lambda j: W(j)[0] - W(j - 1)[1] if j > 0 else 9.0     # noqa: E731 — пауза перед словом j
    big = lambda a, b: sum(1 for j in range(a, b + 1) if len(T[j]) >= 3)  # noqa: E731

    # фразы сценария — в номерах ключей
    first, last = {}, {}
    for k, i in enumerate(sref):
        first.setdefault(i, k)
        last[i] = k
    sents = []
    for a, b in sentences(toks):
        ks = [i for i in range(a, b + 1) if i in first]
        if ks:
            sents.append((first[ks[0]], last[ks[-1]]))
    cost = [3.0 if len(k) >= 3 else 1.0 for k in S]

    def read(r, s):      # как прочитана фраза в этом чтении: доля слов, первое и последнее совпавшее слово
        got = [i for i in range(s[0], s[1] + 1) if i in r['at']]
        return (sum(cost[i] for i in got) / sum(cost[s[0]:s[1] + 1]), got[0], got[-1]) if got else (0.0, s[1], s[0])
    rs = stretches(*path(S, T))
    strong = [r for r in rs if r['n'] >= STRONG]

    def fits(r):         # короткий отрезок не по порядку — цитата в своих словах, а не перечитка
        prev = [q for q in strong if q['b'] < r['a']]
        nxt = [q for q in strong if q['a'] > r['b']]
        return (not prev or prev[-1]['hi'] < r['lo']) and (not nxt or nxt[0]['lo'] > r['hi'])

    rs = [r for r in rs if r['n'] >= STRONG or fits(r)]
    fix = []
    for r in single(S, T, rs, hush, big):
        was = [q['at'][i] for q in rs for i in range(r['lo'], r['hi'] + 1) if i in q['at'] and q['at'][i] < r['a']]
        tail = not any(q['b'] > r['b'] for q in rs)     # после неё по сценарию больше ничего не читал
        if was and (tail or W(r['a'])[0] - W(max(was))[0] <= FIX_S):      # иначе это заголовок сюжета вслух, похожий на строчку вступления
            fix.append(r)
    for f in fix:        # исправление посреди чтения: до него и после — два отрезка
        for q in [q for q in rs if q['a'] < f['a'] and q['b'] > f['b']]:
            rs.remove(q)
            for part in ({i: j for i, j in q['at'].items() if j < f['a']}, {i: j for i, j in q['at'].items() if j > f['b']}):
                if part:
                    rs.append({'a': min(part.values()), 'b': max(part.values()), 'at': part, 'lo': min(part), 'hi': max(part), 'n': len(part)})
    rs = sorted(rs + fix, key=lambda r: r['a'])
    # начал заново после паузы не с начала предложения — там и граница: первая половина фразы из одного чтения, вторая — из другого
    cuts = {r['lo'] for r in rs if hush(r['a']) >= PAUSE_S / 2 or r.get('solo')} | {r['hi'] + 1 for r in rs if r.get('solo')}
    sents = [(x, y - 1) for a, b in sents for q in [sorted({a, b + 1} | {c for c in cuts if a < c <= b})] for x, y in zip(q, q[1:])]
    rd = readings(rs, sents)
    if len(rd) < 2:
        return None
    def own_start(a, j):      # «так, мнение ещё раз» (пауза) «я думаю…» — свои слова начинаются после паузы
        for x in range(min(a + 10, j), a, -1):
            if hush(x) >= PAUSE_S:
                return x
        return a

    best = [max(read(r, s) for r in rd) for s in sents]

    # Нужны ли мы. plan.py режет «от первой попытки до последней» и смотрит недалеко. Его хватает, если после каждого возврата назад перечитано
    # всё, что успел прочитать раньше, а брошенная попытка рядом. Иначе он или оставит оба чтения, или вырежет то, что второй раз не читали.
    need = False
    for r in rd[1:]:
        if r['lo'] > r['old'] - 2:
            continue                                    # пошёл дальше
        prev = [q['at'][i] for q in rd[:r['k']] for i in range(r['lo'], r['lo'] + 6) if i in q['at']]
        j0 = min(prev) if prev else r['a']
        lost = 0                                        # перед местом возврата — фразы, которых нет ни в одном чтении: мнение своими словами…
        for s, b in reversed([(s, b) for s, b in zip(sents, best) if s[1] < r['lo'] + 2]):
            if b[0] >= HEARD:
                break
            lost += s[1] - s[0] + 1
        again = own_start(rd[r['k'] - 1]['b'] + 1, r['a'])
        if lost >= 8 and big(again, r['a'] - 1) >= max(8, 0.4 * lost):
            need = True                                 # …и перечитывал он как раз его: plan.py вырезал бы новое, а не старое
        need = need or r['hi'] < r['old'] - SLACK or W(r['a'])[0] - W(j0)[0] > NEAR_S or r['a'] - j0 > NEAR_W
    if not need:
        return None

    pick = [None] * len(sents)
    for r in rd:         # чтение накрывает прежние на всём своём участке; его крайние фразы — только если дочитаны не хуже прежних
        ins = [k for k, s in enumerate(sents) if s[1] >= r['lo'] and s[0] <= r['hi']]

        def whole(k):
            x, f, z = read(r, sents[k])
            slack = max(1, round(0.2 * (sents[k][1] - sents[k][0] + 1)))
            return x >= LIKE_BEST * best[k][0] and f <= best[k][1] + slack and z >= best[k][2] - slack
        while ins and not whole(ins[0]):
            ins.pop(0)
        while ins and not whole(ins[-1]):
            ins.pop()
        for k in ins:
            if best[k][0] >= HEARD:
                pick[k] = r
    if all(r is None for r in pick):
        return None

    groups = []
    for k, r in enumerate(pick):
        if r is None:
            continue
        if groups and groups[-1][0] is r:
            groups[-1][2] = k
        else:
            groups.append([r, k, k])
    busy = sorted({j for r in rd for j in r['at'].values()})
    held = set(busy)
    ends = lambda j: bool(_END.search(str(W(j)[2]))) and (j + 1 >= len(T) or tref[j + 1] != tref[j])  # noqa: E731 — тут кончилась сказанная фраза

    def at(r, k, end):   # слово записи, где в чтении r начинается (кончается) фраза k; недослышанные крайние слова — тоже её
        a, b = sents[k]
        got = [i for i in range(a, b + 1) if i in r['at']]
        if not got:      # сказана своими словами: от соседних фраз
            near = [j for i, j in r['at'].items() if (i > b if end else i < a)]
            return (min(near) - 1 if near else r['b']) if end else (max(near) + 1 if near else r['a'])
        i = got[-1] if end else got[0]
        j, left, d = r['at'][i], (b - i) if end else (i - a), 1 if end else -1
        while left > 0 and 0 <= j + d < len(T) and (j + d) not in held and hush(max(j, j + d)) <= PAUSE_S / 2:
            j, left = j + d, left - 1
        return j
    pieces = [[at(r, k0, False), at(r, k1, True)] for r, k0, k1 in groups]

    def own_after(j):    # свои слова после куска; кончилось и чтение — до первой паузы (дальше «так, ещё раз…»); недоговорённое не берём
        z = min([x for x in busy if x > j] or [len(T)]) - 1
        if not any(r['a'] <= j < r['b'] for r in rd):
            z = next((x - 1 for x in range(j + 1, z + 1) if hush(x) >= PAUSE_S), z)
        while z > j and not ends(z):
            z -= 1
        return z

    def own_before(j, lost):   # свои слова перед куском; с них чтение началось — берём, только если пропала целая фраза или он просто продолжил
        a = max([x for x in busy if x < j] or [-1]) + 1
        r = next((r for r in rd if r['a'] == j or (r['a'] >= j and r['a'] - j <= 3)), None)
        if r is not None or not any(r['a'] < j <= r['b'] for r in rd):
            a = own_start(a, j)
            if lost < 8 and not (r is not None and r['lo'] > r['old'] - SLACK and big(a, j - 1) >= 6):
                return j
        while a < j and a > 0 and not ends(a - 1) and hush(a) < PAUSE_S:
            a += 1
        return a
    for x, (g, h) in enumerate(zip(groups, groups[1:])):
        lost = sum(sents[k][1] - sents[k][0] + 1 for k in range(g[2] + 1, h[1]))
        e, b0 = pieces[x][1], pieces[x + 1][0]
        z, a0 = own_after(e), own_before(b0, lost)
        na, nb = big(e + 1, z), big(a0, b0 - 1)
        if (nb and a0 > e and nb >= 0.6 * na) or (nb and na < 0.6 * nb):    # сказано и там и там — берём то, что позже, если не заметно короче
            pieces[x + 1][0] = a0
        elif na:
            pieces[x][1] = z
    if groups[0][0]['k'] == 0:               # начало и конец записи — как есть: рабочие фразы уберёт drop_chat, мнение и прощание останутся
        pieces[0][0] = 0
    if groups[-1][0]['k'] == len(rd) - 1:
        pieces[-1][1] = len(T) - 1
    else:                                    # после концовки перечитывал: прощание своими словами — до первой паузы
        pieces[-1][1] = own_after(pieces[-1][1])
    out = [(tref[a], tref[b]) for a, b in pieces if b >= a]
    if not out or any(b2 >= a1 and a2 <= b1 for x, (a1, b1) in enumerate(out) for a2, b2 in out[x + 1:]):   # a1–b1 и a2–b2 пересеклись
        return None                          # не разобрались — пусть будет как раньше
    got = {i for r in rd for i, j in r['at'].items() if any(a <= j <= b for a, b in pieces)}
    if len(got) < 0.93 * len({i for r in rd for i in r['at']}):
        return None                          # потеряли бы прочитанное
    forward = all(b[0] > a[1] for a, b in zip(out, out[1:]))
    head = lambda p: ' '.join(str(w[2]) for w in words[p[0]:p[1] + 1][:5]).rstrip('.,:;!?…')  # noqa: E731
    if forward:
        note = 'Перечитывал большими кусками: взял последнее полное чтение'
    else:
        late = [p for x, p in enumerate(out) if any(q[0] < p[0] for q in out[x + 1:])]
        note = 'Перечитанное позже поставил на своё место: ' + ', '.join('«%s…»' % head(p) for p in late[:2])
    gone = (words[-1][1] - words[0][0]) - sum(words[b][1] - words[a][0] for a, b in out)
    return {'pieces': out, 'forward': forward, 'note': note, 'n': len(rd) - 1, 'gone_s': round(max(0.0, gone), 2)}


def spans(words, pieces, dur=None, lead=0.15, tail=0.3, fps=30):
    """Кусок слов → [первый кадр, кадр после последнего]: с запасом тишины, но не залезая на соседнее слово."""
    out = []
    for a, b in pieces:
        t0, t1 = words[a][0], words[b][1]
        prev = words[a - 1][1] if a > 0 else 0.0
        nxt = words[b + 1][0] if b + 1 < len(words) else (dur if dur else t1 + tail)
        t0 -= min(lead, max(0.0, (t0 - prev) * (0.6 if a > 0 else 1.0)))
        t1 += min(tail, max(0.0, (nxt - t1) * (0.6 if b + 1 < len(words) else 1.0)))
        out.append((int(round(max(0.0, t0) * fps)), int(round(t1 * fps))))
    return out


def relocate(words, pieces, cuts, fps=30):
    """Слова после сборки в новом порядке: [начало, конец, слово]."""
    out, at = [], 0
    for (a, b), (f0, f1) in zip(pieces, cuts):
        for w in words[a:b + 1]:
            s, e = w[0] - f0 / fps + at / fps, w[1] - f0 / fps + at / fps
            out.append([round(max(at / fps, s), 3), round(min((at + f1 - f0) / fps, e), 3), w[2]])
        at += f1 - f0
    return out


def build(src, cuts, out, sh, fps=30, step=None):
    """Лёгкая копия записи → та же запись, куски в новом порядке. Каждый кусок — отдельно и с точностью до кадра, склейка без пережатия."""
    d = os.path.dirname(out)
    parts = []
    try:
        for i, (f0, f1) in enumerate(cuts):
            base = max(0, f0 // fps - 1)                      # целая секунда до куска: дальше считаем от неё
            s, e = f0 / fps - base, f1 / fps - base
            p = os.path.join(d, 'take_%02d.mov' % i)
            sh(['ffmpeg', '-y', '-v', 'error', '-ss', str(base), '-t', '%.3f' % (e + 0.5), '-i', src, '-filter_complex',
                '[0:v]trim=start=%.4f:end=%.4f,setpts=N/%d/TB[v];[0:a]aresample=48000,atrim=start=%.5f:end=%.5f,asetpts=N/SR/TB,apad=whole_len=%d,atrim=end_sample=%d[a]'
                % (s - 0.5 / fps, e - 0.5 / fps, fps, s, e, (f1 - f0) * 48000 // fps, (f1 - f0) * 48000 // fps),
                '-map', '[v]', '-map', '[a]', '-r', str(fps), '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '16', '-pix_fmt', 'yuv420p', '-g', '30',
                '-video_track_timescale', '90000', '-c:a', 'pcm_s16le', '-ar', '48000', p], timeout=3600)
            parts.append(p)
            if step:
                step(i + 1, len(cuts))
        lst = os.path.join(d, 'takes.txt')
        with open(lst, 'w', encoding='utf-8') as f:
            f.write(''.join("file '%s'\n" % p for p in parts))
        sh(['ffmpeg', '-y', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', lst, '-map', '0', '-c', 'copy', out], timeout=1800)
        os.remove(lst)
    finally:
        for p in parts:
            if os.path.exists(p):
                os.remove(p)
    return out
