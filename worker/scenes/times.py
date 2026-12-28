"""times.py — сколько секунд видно каждую надпись сцены и где она стоит (28.12, задача 93): программа с ключом TRACE не рисует, а пишет места.
read(j) — успеет ли зритель прочитать; box(j) — не вылезло ли за кадр. python3 times.py [vert] [номера] — таблица по всем сценам из demo.py."""
import os, re, subprocess, sys, tempfile
import make

WORD = re.compile(r'w\d+$')
CPS, LEAST, SEE = 15., .35, .85      # букв в секунду (русские субтитры — 15–17), меньше — не прочитать; .85 — «уже видно»


def trace(out, vert, sec, prog='scene', step=1, each=()):
    """Папка задания → {номер маски: [(секунда, видимость, x0, y0, x1, y1)]}; each — эти маски не складывать: каждая цифра на своём месте."""
    r = subprocess.run([os.path.join(make.ready(), prog + ('v' if vert else '') + 't'), '0', str(int(round(sec * 30))), str(step)], env={**os.environ, 'JOB': out, 'GEO': make.ready()}, capture_output=True, text=True, timeout=600)
    if r.returncode: raise RuntimeError(r.stderr[-300:] or 'сцена не посчиталась')
    T = {}
    for l in r.stdout.splitlines():
        f, i, a, *b = l.split(); T.setdefault(int(i), {}).setdefault(int(f), []).append((float(a), *map(float, b)))
    return {i: [(f / 30, *q) for f, v in sorted(F.items()) for q in v] if i in each else [(f / 30, sum(q[0] for q in v), min(q[1] for q in v), min(q[2] for q in v), max(q[3] for q in v), max(q[4] for q in v)) for f, v in sorted(F.items())] for i, F in T.items()}


def ink(j, i):
    """Где у цифры сама краска: маска цифры — во всю высоту шрифта."""
    if not hasattr(j, 'ink_'): j.ink_ = {}
    if i not in j.ink_: a = j.M[i][0]; ys, xs = a.max(1).nonzero()[0], a.max(0).nonzero()[0]; j.ink_[i] = (xs[0] / a.shape[1], ys[0] / a.shape[0], (xs[-1] + 1) / a.shape[1], (ys[-1] + 1) / a.shape[0]) if len(ys) else None
    return j.ink_[i]


def items(j, step=1):
    """Надписи сцены: [{name, text, t0 — видно, t1 — до какой секунды, box, a, S — кадры}] по времени появления; числа — строками num0, num1… сверху вниз."""
    sec = getattr(j, 'out_dur', j.dur); T = trace(j.out, j.v, sec, step=step, each=j.gly); nm = {i: n for n, i in j.names.items()}; R = []; num = {}
    for i, S in T.items():
        if i in j.gly:
            k = ink(j, i)
            for t, a, x0, y0, x1, y1 in S if k else (): num.setdefault(round(t, 4), []).append((a, x0 + (x1 - x0) * k[0], y0 + (y1 - y0) * k[1], x0 + (x1 - x0) * k[2], y0 + (y1 - y0) * k[3], i))
            continue
        if i < 0 or i not in j.txt: n = j.ims[-100 - i] if -100 - len(j.ims) < i <= -100 else 'монета' if i == -90 else 'шар' if i < 0 else nm.get(i, 'значок'); R.append({'name': 'рис ' + n, 'text': j.imt.get(n, '') if i < 0 else '', 'S': S}); continue
        R.append({'name': nm.get(i, 'место'), 'text': j.txt[i], 'S': S})
    rows = []                      # строки чисел: [последнее место, [(секунда, видимость, рамка)], [(секунда, что написано)]]
    for t, V in sorted(num.items()):
        G = []
        for q in sorted(V, key=lambda q: q[1]):              # цифры одного числа: на одной высоте и рядом
            g = next((g for g in G if min(g[4], q[4]) - max(g[2], q[2]) > .4 * min(g[4] - g[2], q[4] - q[2]) and q[1] - g[3] < .6 * (q[4] - q[2])), None)
            if g: g[0], g[2], g[3], g[4] = max(g[0], q[0]), min(g[2], q[2]), max(g[3], q[3]), max(g[4], q[4]); g[5].append(q[5])
            else: G.append([*q[:5], [q[5]]])
        for g in G:
            c = (g[1], (g[2] + g[4]) / 2); r = min((r for r in rows if r[1][-1][0] < t - 1e-6 and abs(r[0][1] - c[1]) < 70 and abs(r[0][0] - c[0]) < 160), key=lambda r: abs(r[0][1] - c[1]) + abs(r[0][0] - c[0]) / 4, default=None)
            if not r: r = [c, [], []]; rows.append(r)
            r[0] = c; r[1].append((t, *g[:5])); r[2].append((t, ''.join(j.gly[i] for i in g[5])))
    for n, (_, S, V) in enumerate(r for r in rows if len(r[1]) > 5 or r[1][-1][0] > sec - .15):
        end = V[-1][1]; k = next((i + 1 for i in range(len(V) - 1, -1, -1) if V[i][1] != end), 0); R.append({'name': 'num%d' % n, 'text': end, 'S': S, 'set': V[k][0]})      # set — досчитало
    for r in R:
        top = max(q[1] for q in r['S']); on = [q for q in r['S'] if q[1] >= SEE * min(1, top)]; r['a'] = top; r['t0'], r['t1'] = on[0][0], on[-1][0] + 1 / 30; r['box'] = (min(q[2] for q in on), min(q[3] for q in on), max(q[4] for q in on), max(q[5] for q in on)); r['S'] = on
        if 'set' in r: r['t0'] = max(r['t0'], r['set'])
        r['still'] = [q for p, q in zip(on, on[1:]) if abs(q[2] - p[2]) + abs(q[3] - p[3]) < 2.2 * step] or on[-3:]      # стоит, а не летит с камерой
    return sorted(R, key=lambda r: r['t0'])


def read(j, L=None, cps=CPS, skip=('tag', 'tagn', 'src')):
    """Как читает зритель: надпись за надписью, как появляются; число — когда досчитало; цитату — вместе с голосом. → (секунда, когда всё на экране; когда дочитал;
    длина; [(надпись, сколько видно, сколько нужно)] — где не успел)."""
    L = L or items(j); sec = getattr(j, 'out_dur', j.dur); t = .15; last = 0.; bad = []; Q = []
    for r in L:
        if not r['text'] or r['name'] in skip: continue
        n = len(r['text']); w = WORD.match(r['name']); Q.append((r['t0'], max(LEAST, n / cps) if not w else (n + 1) / cps, r, w))
    for t0, need, r, w in sorted(Q, key=lambda q: q[0]):
        last = max(last, t0); t = max(t, t0) + need
        if r['t1'] < sec - .1 and r['t1'] - r['t0'] < need: bad.append((r['text'], round(r['t1'] - r['t0'], 2), round(need, 2)))
        elif t > sec - .12: bad.append((r['text'], round(sec - .12 - t0, 2), round(need, 2)))
    seen = {r['text'] for r in L}; bad += [(x, 0, round(len(x) / cps, 2)) for i, x in j.txt.items() if x not in seen and j.names.get('tag') != i and j.names.get('tagn') != i]      # до этой надписи сцена не дошла
    return last, t, sec, bad


SUBS = {True: (105, 1425, 905, 1590), False: (420, 958, 1500, 1020)}      # где субтитры монтажа: 9:16 — две строки над кнопками площадок, 16:9 — внизу по центру


def crooked(j, L=None, area=None, skip=('tag', 'tagn'), subs=False):
    """Что стоит криво: надпись за краем кадра (area — где можно), две надписи друг на друге, значок на надписи. → [строка для человека]; пусто — всё ровно."""
    L = [r for r in (L or items(j)) if r['name'] not in skip]; W, H = j.W, j.H; x0, y0, x1, y1 = area or (30, 40, W - 30, H - 24); out = []; T = [r for r in L if r['text'] and not r['name'].startswith('рис ')]
    for r in T:
        S = r['still'] if r['name'] != 'место' else [q for q in r['still'] if q[0] > getattr(j, 'out_dur', j.dur) - .5]      # имя на карте едет вместе с камерой: важно, где оно в конце
        if not S: continue
        a, b, c, d = min(q[2] for q in S), min(q[3] for q in S), max(q[4] for q in S), max(q[5] for q in S)
        if a < x0 - 2 or b < y0 - 2 or c > x1 + 2 or d > y1 + 2: out.append('за краем: «%s» %d…%d × %d…%d' % (r['text'][:40], a, c, b, d))
    for r in T if subs else ():      # subs — слова ведущего на экране: под ними надписей сцены нет (у цитаты с voice-словами субтитров нет)
        a, b, c, d = SUBS[bool(j.v)]; n = sum(1 for q in r['still'] if min(q[4], c) - max(q[2], a) > 8 and min(q[5], d) - max(q[3], b) > 8)
        if n > 15 and not (r['name'] == 'src' and not j.v): out.append('под субтитрами %.1f с: «%s»' % (n / 30, r['text'][:40]))
    for i, p in enumerate(T):
        for q in T[i + 1:]:
            if WORD.match(p['name']) and WORD.match(q['name']): continue
            P = {round(s[0], 3): s for s in p['still']}; bad = [(s, P[round(s[0], 3)]) for s in q['still'] if round(s[0], 3) in P]
            n = sum(1 for u, v in bad if min(u[4], v[4]) - max(u[2], v[2]) > 8 and min(u[5], v[5]) - max(u[3], v[3]) > .34 * min(u[5] - u[3], v[5] - v[3]))
            if n > 6: out.append('друг на друге %.1f с: «%s» и «%s»' % (n / 30, p['text'][:30], q['text'][:30]))
    return out


def fit(new, lo=3.0, hi=9.0, tail=.7, cps=CPS):
    """Сцена ровно той длины, что нужна её тексту: всё встало, прочитали и ещё tail. new(секунды) → готовое задание (Job.save уже был)."""
    d = lo
    for _ in range(7):
        j = new(round(d, 2)); last, t, sec, bad = read(j, cps=cps); want = min(hi, max(lo, t + tail, j.done() + tail))
        if d >= hi - .01 or abs(want - d) < .08 and not bad: break
        d = min(hi, max(want, d + .5)) if any(b[1] == 0 for b in bad) or bad and want <= d else want
    return j


if __name__ == '__main__':
    import demo
    v = 'vert' in sys.argv; want = [int(a) for a in sys.argv[1:] if a.isdigit()] or sorted(demo.A)
    print('№  сцена                 длина  всё видно  прочитал  запас')
    with tempfile.TemporaryDirectory() as d:
        for n in want: j = demo.job(n, v, os.path.join(d, str(n))); last, t, sec, bad = read(j); print('%2d %-22s %4.1f %8.1f %9.1f %8.1f  %s' % (n, demo.A[n][0], sec, last, t, sec - t, bad or ''))
