"""Готовый ролик — глазами и ушами, до превью (28.12, задача 96).

28.12 телефон начал картинку на 2 с позже звука, монтаж считал её с нуля — и весь выпуск шёл с губами мимо голоса. План, длины и число кадров при этом
сходились: такую ошибку не поймать ничем, кроме самого готового ролика. Теперь сервер смотрит и слушает его сам.

ГУБЫ (lips). В нескольких местах, где ведущий один в кадре, берём полторы секунды ролика и ищем в записи (±2,5 с от места по плану), какому её моменту
отвечает картинка (движение губ, головы, рук — кадр за кадром) и какому — голос (громкость, шаг 10 мс). Разница — насколько губы мимо голоса; общий сдвиг —
насколько ролик мимо плана (тогда вставки, плашки и субтитры не там). Запись читаем так, как её покажет любой плеер: по времени внутри файла, а не по счёту кадров.
Крупность не мешает: сначала находим, какую часть записи показывает кадр. Уверенности нет (ведущий не шевелится, поверх что-то едет) — место не в счёт.

УШИ (ears). Дорожку ролика слушает GigaAM (asr_local.py): слова в субтитрах, которых не слышно, субтитры мимо слов, слышимый мат.

Ничего не чинит — только говорит: stop — «не публикуй, пока не посмотришь», warn — «проверь». Не вышла сама проверка — ролик как был."""
import subprocess
from concurrent.futures import ThreadPoolExecutor

import numpy as np

FPS = 30
WIN_S = 1.6             # сколько ролика смотрим в одном месте
NEAR_S, REACH_S = .7, 2.5      # насколько далеко от места по плану ищем в записи: сначала рядом, не нашлось — дальше
SR, HOP = 8000, 80      # звук: 8 кГц, громкость каждые 10 мс
SIDE = 256              # длинная сторона кадра для сверки
LAG = 3                 # движение: разница с кадром 0,1 с назад
WARN_MS, STOP_MS, PLAN_MS = 95, 150, 300


def _pipe(cmd, timeout=240):
    p = subprocess.run(cmd, capture_output=True, timeout=timeout)
    if p.returncode and not p.stdout:
        raise RuntimeError('ffmpeg: ' + p.stderr.decode('utf-8', 'ignore')[-300:])
    return p.stdout


def small(w, h):
    k = SIDE / float(max(w, h))
    return max(16, int(round(w * k / 2)) * 2), max(16, int(round(h * k / 2)) * 2)


def pics(path, t0, secs, size, skip=()):
    """Серые кадры по сетке 30/с: [n, h, w]. t0 — секунда файла, как у плеера (начало раньшей из дорожек — ноль)."""
    w, h = size
    a, n = max(0.0, t0 - .25 / FPS), int(round(secs * FPS))
    raw = _pipe(['ffmpeg', '-v', 'error', *skip, '-ss', '%.4f' % a, '-i', path, '-map', '0:v:0', '-an', '-sn', '-dn',
                 '-vf', 'fps=%d:start_time=0,scale=%d:%d:flags=area,format=gray' % (FPS, w, h), '-frames:v', str(n), '-f', 'rawvideo', '-'])
    k = len(raw) // (w * h)
    return np.frombuffer(raw[:k * w * h], np.uint8).reshape(k, h, w)


def loud(path, t0, secs, amap=('-map', '0:a:0')):
    """Громкость каждые 10 мс, дБ. Дорожка началась позже — на её месте тишина."""
    n = int(round(secs * SR / HOP))
    raw = _pipe(['ffmpeg', '-v', 'error', '-ss', '%.4f' % max(0.0, t0), '-i', path, *amap, '-vn', '-sn', '-dn', '-af', 'aresample=async=1:first_pts=0', '-t', '%.3f' % (secs + .1),
                 '-ac', '1', '-ar', str(SR), '-f', 's16le', '-'])
    x = np.frombuffer(raw[:len(raw) // 2 * 2], np.int16).astype(np.float32)[:n * HOP]
    x = np.pad(x, (0, n * HOP - len(x))).reshape(n, HOP)
    db = 10 * np.log10((x * x).mean(1) + 30.0)
    return np.convolve(np.pad(db, 1, mode='edge'), np.ones(3) / 3, 'valid')


def ncc(A, B):
    """Похожесть окна A [n, P] на каждое такое же окно B [m, P]: m − n + 1 чисел от −1 до 1."""
    n, m = len(A), len(B)
    if n < 4 or m < n:
        return np.zeros(0)
    C = A @ B.T
    num = np.array([np.trace(C[:, d:d + n]) for d in range(m - n + 1)])
    e = np.concatenate([[0], np.cumsum((B * B).sum(1))])
    return num / np.sqrt(np.maximum((A * A).sum() * (e[n:] - e[:-n]), 1e-9))


def peak(c, near):
    """(место лучшей похожести, сама похожесть, насколько она выше любой другой дальше near шагов)."""
    if not len(c):
        return 0, 0.0, 0.0
    i = int(np.argmax(c))
    far = np.concatenate([c[:max(0, i - near)], c[i + near + 1:]])
    return i, float(c[i]), float(c[i] - (far.max() if len(far) else 0.0))


def where(F, R, box):
    """Какую часть записи показывает кадр ролика: F, R — средние кадры (движение смазано, остаётся фон), box — где в кадре ролика нет надписей (доли).
    → (насколько похоже, кусок F, кусок R) — срезы одинаковой формы, или None."""
    import cv2
    H, W = F.shape
    x0, y0, x1, y1 = int(box[0] * W), int(box[1] * H), int(box[2] * W), int(box[3] * H)
    T, best = F[y0:y1, x0:x1].astype(np.float32), None
    k0 = min(R.shape[0] / float(H), R.shape[1] / float(W))
    for k in np.arange(1.0, .52, -.02) * k0:
        w, h = int(round((x1 - x0) * k)), int(round((y1 - y0) * k))
        if w < 24 or h < 24 or h > R.shape[0] or w > R.shape[1]:
            continue
        m = cv2.matchTemplate(R.astype(np.float32), cv2.resize(T, (w, h), interpolation=cv2.INTER_AREA), cv2.TM_CCOEFF_NORMED)
        _a, v, _b, at = cv2.minMaxLoc(m)
        if best is None or v > best[0]:
            best = (float(v), (x0, y0, x1, y1), (at[0], at[1], w, h))
    return best


def moves(X, r):
    """Движение в вырезке: разница с кадром 0,1 с назад, чуть смазанная; [n − LAG, точки]."""
    import cv2
    x, y, w, h, tw, th = r
    Y = np.stack([cv2.GaussianBlur(cv2.resize(f[y:y + h, x:x + w], (tw, th), interpolation=cv2.INTER_AREA).astype(np.float32), (3, 3), 0) for f in X])
    return (Y[LAG:] - Y[:-LAG]).reshape(len(Y) - LAG, -1)


def spot(final, rec, T, t, sizes, box, skip=(), amap=('-map', '0:a:0'), win=WIN_S, reach=REACH_S):
    """Одно место: в ролике секунда T, по плану это секунда t записи. → {t, rec, pic, snd, ok…}: pic, snd — насколько позже (мс) в записи то, что видно и слышно."""
    res = {'t': round(T, 2), 'rec': round(t, 2)}
    r0 = max(0.0, t - reach)
    back = int(round((t - r0) * FPS))
    r0 = t - back / float(FPS)
    A = pics(final, T, win, sizes[0])
    B = pics(rec, r0, win + reach + (t - r0), sizes[1], skip)
    if len(A) < win * FPS * .8 or len(B) < len(A):
        return dict(res, why='мало кадров')
    g = where(A.mean(0), B.mean(0), box)
    if not g or g[0] < .6:
        return dict(res, why='кадр не найден в записи', geo=round(g[0], 2) if g else 0)
    (x0, y0, x1, y1), (x, y, w, h) = g[1], g[2]
    a, b = moves(A, (x0, y0, x1 - x0, y1 - y0, w, h)), moves(B, (x, y, w, h, w, h))
    st = a.std(0)
    on = st >= max(1.0, float(np.quantile(st, .75)))            # где и правда что-то движется; остальное — шум сжатия
    if on.sum() < 40:
        return dict(res, why='ведущий не шевелится', geo=round(g[0], 2))
    i, c, m = peak(ncc(a[:, on], b[:, on]), 5)
    res.update(geo=round(g[0], 2), pic=int(round((i - back) * 1000.0 / FPS)), pic_c=round(c, 2), pic_m=round(m, 2))
    E, G = loud(final, T, win), loud(rec, r0, win + reach + (t - r0), amap)
    if E.max() - E.min() < 12:
        return dict(res, why='тихо')
    n, bk = len(E), int(round((t - r0) * SR / HOP))
    cs = np.array([np.corrcoef(E, G[d:d + n])[0, 1] if G[d:d + n].std() > .5 else 0.0 for d in range(len(G) - n + 1)])
    j, cj, mj = peak(np.nan_to_num(cs), 15)
    res.update(snd=int(round((j - bk) * 1000.0 * HOP / SR)), snd_c=round(cj, 2), snd_m=round(mj, 2))
    res['lag'] = res['pic'] - res['snd']
    if c < .45 or m < .1:
        return dict(res, why='движение не узнать')
    if cj < .6 or mj < .08:
        return dict(res, why='голос не узнать')
    return dict(res, ok=True)


def choose(free, n, win=WIN_S):
    """Где смотреть: free — [(секунда ролика, секунда записи, длина)], куски, где ведущий один. Ролик делим на n равных частей, из каждой — самый длинный кусок."""
    F = sorted(x for x in free if x[2] >= win + .1)
    if not F:
        return []
    a, b = F[0][0], F[-1][0] + F[-1][2]
    out = []
    for i in range(n):
        lo, hi = a + (b - a) * i / n, a + (b - a) * (i + 1) / n
        c = [x for x in F if lo <= x[0] + x[2] / 2 < hi or (i == n - 1 and x[0] + x[2] / 2 == hi)]
        if c:
            T, t, L = max(c, key=lambda x: min(x[2], 4.0))
            d = round((L - win) / 2 * FPS) / float(FPS)
            out.append((T + d, t + d))
    return out


def subtract(spans, busy, pad=.15):
    """Из кусков [(T, t, длина)] убрать занятое время ролика busy = [(с, по)]."""
    out = []
    for T, t, L in spans:
        cuts = sorted((max(T, a - pad), min(T + L, b + pad)) for a, b in busy if a - pad < T + L and b + pad > T)
        x = T
        for a, b in cuts:
            if a > x:
                out.append((x, t + x - T, a - x))
            x = max(x, b)
        if x < T + L:
            out.append((x, t + x - T, T + L - x))
    return out


def lips(final, rec, spots, sizes, box=(.12, .06, .88, .7), skip=(), amap=('-map', '0:a:0'), jobs=2, **k):
    """spots — [(секунда ролика, секунда записи)]. → список мест (spot). Сначала ищем рядом (±0,7 с — втрое меньше читать), не нашлось — до ±2,5 с."""
    def one(q):
        r = {}
        for reach in (NEAR_S, REACH_S):
            try:
                r = spot(final, rec, q[0], q[1], sizes, box, skip, amap, reach=reach, **k)
            except Exception as e:  # noqa — одно место не посчиталось: остальные считаем
                r = {'t': round(q[0], 2), 'rec': round(q[1], 2), 'why': str(e)[-160:]}
            if r.get('ok') or r.get('why') in ('ведущий не шевелится', 'тихо'):
                break
        return r
    with ThreadPoolExecutor(max(1, jobs), thread_name_prefix='lips') as ex:
        return list(ex.map(one, spots))


def copy_lag(copy, rec, sizes, dur, amap=('-map', '0:a:0'), skip=(), spots=None, n=4):
    """Лёгкая копия против самой записи: ролик собирают из копии, а правда — запись. → {'lag': мс, 'ok', 'n', 'spots'}."""
    Q = spots or [(round(dur * (i + .5) / n * FPS) / float(FPS),) * 2 for i in range(n)]
    P = lips(copy, rec, Q, sizes, (.04, .04, .96, .96), skip, amap)
    return {'lag': base_of(P), 'ok': sum(1 for p in P if p.get('ok')), 'n': len(P), 'spots': P}


def inside(spans, a, b):
    """Куски [(T, t, длина)], обрезанные отрезком ролика a…b."""
    out = []
    for T, t, L in spans:
        x, y = max(T, a), min(T + L, b)
        if y > x:
            out.append((x, t + x - T, y - x))
    return out


def _mm(t):
    t = int(round(t))
    return '%d:%02d' % (t // 60, t % 60)


def _s(ms):
    return ('%.1f' % (abs(ms) / 1000.0)).replace('.', ',') + ' с'


def base_of(C):
    """Сдвиг губ в самой лёгкой копии записи, мс: середина по местам; один кадр — погрешность, а не сдвиг."""
    ok = sorted(p['lag'] for p in C if p.get('ok'))
    b = ok[len(ok) // 2] if ok else 0
    return b if abs(b) > 40 else 0


def verdict(P, base=0):
    """Что сказать. base — насколько мимо голоса картинка уже в лёгкой копии записи (мс): ролик собран из копии, поэтому сдвиги складываются.
    stop — в двух местах и больше (или в единственном сверенном) губы мимо голоса на 0,15 с и больше, или ролик целиком мимо плана на 0,3 с."""
    M = [p for p in P if p.get('ok')]
    res = {'n': len(P), 'ok': len(M), 'stop': [], 'warn': []}
    if not M:
        return res
    L = sorted(p['lag'] + base for p in M)
    res['lag_ms'] = L[len(L) // 2]
    at = lambda Q: ', '.join(_mm(p['t']) for p in Q[:4]) + (' и ещё %d' % (len(Q) - 4) if len(Q) > 4 else '')      # noqa: E731
    bad = [p for p in M if abs(p['lag'] + base) >= WARN_MS]
    hard = [p for p in bad if abs(p['lag'] + base) >= STOP_MS]
    if hard and (len(hard) >= 2 or len(M) < 3):
        w = sorted((p['lag'] + base for p in hard), key=abs)[len(hard) // 2]
        res['stop'].append('губы мимо голоса: картинка %s голоса на %s (%s)' % ('раньше' if w > 0 else 'позже', _s(w), at(hard)))
    elif bad and (hard or len(bad) >= 2):
        w = max((p['lag'] + base for p in bad), key=abs)
        res['warn'].append('губы расходятся с голосом на %s (%s) — посмотри это место' % (_s(w), at(bad)))
    off = [p for p in M if abs(p['snd']) >= PLAN_MS]
    if len(off) >= 2:
        w = sorted((p['snd'] for p in off), key=abs)[len(off) // 2]
        res['stop'].append('голос идёт %s плана на %s: вставки, плашки и субтитры не на своих словах (%s)' % ('впереди' if w > 0 else 'позади', _s(w), at(off)))
    return res


# ---------- уши: дорожку ролика слушает GigaAM ----------
PAD_S = 1.0             # тишина между местами в том, что слушаем
SUB_WARN_MS, SUB_STOP_MS = 300, 600


def windows(total, beeps=(), n=12, win=12.0, near=2.5, limit=240.0):
    """Что слушать: короткий ролик — весь; длинный — n мест по win секунд, ровно по выпуску, и вокруг каждого писка."""
    if total <= limit:
        return [(0.0, float(total))]
    W = [(total * (i + .5) / n - win / 2, total * (i + .5) / n + win / 2) for i in range(n)]
    for a, b in sorted(beeps, key=lambda x: x[0]):
        if sum(y - x for x, y in W) + b - a + 2 * near > limit:
            break
        W.append((a - near, b + near))
    out = []
    for a, b in sorted((max(0.0, a), min(total, b)) for a, b in W):
        if out and a <= out[-1][1] + .5:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def hear(track, W, work, state, timeout=150):
    """Места дорожки → слова {text, start, end} в мс ролика. Отдельным процессом: память освобождается сразу."""
    import json
    import os
    import sys
    import wave

    import asr_local
    x, sr = asr_local.decode(track), asr_local.SR
    parts, at, pos = [], [], 0
    for a, b in W:
        y = x[int(a * sr):int(b * sr)]
        at.append((pos / float(sr), a, len(y) / float(sr)))
        parts += [y, np.zeros(int(PAD_S * sr), np.int16)]
        pos += len(y) + int(PAD_S * sr)
    wav, out = os.path.join(work, 'ears.wav'), os.path.join(work, 'ears.json')
    with wave.open(wav, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(np.concatenate(parts).astype(np.int16).tobytes())
    try:
        env = dict(os.environ, OMP_NUM_THREADS=str(asr_local.THREADS), HF_HOME=os.path.join(state, 'hf'), HF_HUB_DISABLE_TELEMETRY='1', HF_HUB_DISABLE_PROGRESS_BARS='1')
        subprocess.run(['nice', '-n', '5', sys.executable, os.path.abspath(asr_local.__file__), 'run', wav, out, '--state', state], env=env, capture_output=True, timeout=timeout)
        with open(out, encoding='utf-8') as f:
            r = json.load(f)
        if r.get('status') != 'done':
            raise RuntimeError(str(r.get('error') or r.get('status'))[-200:])
        G = []
        for g in r.get('words') or []:
            s = g['start'] / 1000.0
            p, a, n = next((q for q in reversed(at) if q[0] <= s + .05), at[0])
            if s - p <= n:
                G.append(dict(g, start=int(round((a + s - p) * 1000)), end=int(round((a + min(n, g['end'] / 1000.0 - p)) * 1000))))
        return G
    finally:
        for f in (wav, out):
            if os.path.exists(f):
                os.remove(f)


def compare(words, G, W, beeps=(), add=0.0):
    """words — субтитры [(с, по, слово)] в секундах дорожки, G — услышанное (hear), W — какие места слушали. add — сколько в ролике до начала дорожки (обложка)."""
    import asr_local
    from mat import is_mat
    res = {'stop': [], 'warn': []}
    A = [{'text': str(w[2]), 'start': int(w[0] * 1000), 'end': int(w[1] * 1000)} for w in words if any(a + .3 <= w[0] and w[1] <= b - .3 for a, b in W)]
    G = sorted(G, key=lambda g: g['start'])
    say = [a for a in A if '*' not in a['text'] and asr_local.norm_word(a['text'])]
    res.update(words=len(say))
    if len(say) >= 20:
        best = None
        for d in (0, 1500, -1500, 3000, -3000):       # субтитры могли уехать дальше, чем ищет сверка слов
            m = asr_local.align([dict(a, start=a['start'] + d, end=a['end'] + d) for a in say], G)
            if best is None or len(m) > len(best[1]) * 1.25:
                best = (d, m)
            if len(best[1]) >= .75 * len(say):
                break
        m = best[1]
        res['heard'] = round(len(m) / float(len(say)), 2)
        dif = sorted((G[j]['start'] - say[i]['start'], say[i]['start']) for i, j in m.items())
        if len(dif) >= 12:
            res['shift_ms'] = dif[len(dif) // 2][0]
            zones = {}
            for x, t in dif:
                zones.setdefault(int(t // 30000), []).append(x)
            far = sorted((k, sorted(z)[len(z) // 2]) for k, z in zones.items() if len(z) >= 8 and abs(sorted(z)[len(z) // 2]) >= SUB_WARN_MS)
            if far:
                w = max((x for _k, x in far), key=abs)
                (res['stop'] if abs(w) >= SUB_STOP_MS else res['warn']).append('субтитры %s слов на %s (около %s)' % (
                    'раньше' if w > 0 else 'позже', _s(w), ', '.join(_mm(k * 30 + 15 + add) for k, _x in far[:3])))
        elif res['heard'] < .3:
            res['warn'].append('слова в субтитрах не похожи на то, что слышно, — посмотри ролик')
        # подряд четыре слова и больше, которых не слышно, — и на их месте не звучит почти ничего
        run = []
        for i, a in enumerate(say + [None]):
            if a is not None and i not in m and (not run or a['start'] - say[run[-1]]['end'] < 1200):
                run.append(i)
                continue
            if len(run) >= 4:
                x, y = say[run[0]]['start'], say[run[-1]]['end']
                if sum(1 for g in G if x - 100 <= (g['start'] + g['end']) / 2 <= y + 100) <= len(run) * .3:
                    near = ' '.join(g['text'] for g in G if x - 1500 <= g['start'] <= y + 1500)      # что там слышно на самом деле — для разбора
                    res.setdefault('mute', []).append([round(x / 1000 + add, 1), ' '.join(say[k]['text'] for k in run)[:60], near[:120]])
            run = [i] if a is not None and i not in m else []
    loud_mat = [g for g in G if is_mat(g['text'])]
    if loud_mat:
        res['mat'] = [round(g['start'] / 1000.0 + add, 1) for g in loud_mat]
        res['warn'].append('слышен мат: %s' % ', '.join(_mm(t) for t in res['mat'][:5]))
    if res.get('mute'):
        res['warn'].append('в субтитрах слова, которых не слышно: %s' % '; '.join('%s «%s»' % (_mm(q[0]), q[1]) for q in res['mute'][:3]))
    return res


def ears(track, words, total, work, state, beeps=(), add=0.0, timeout=150):
    W = windows(total, beeps)
    G = hear(track, W, work, state, timeout)
    return dict(compare(words, G, W, beeps, add), listened_s=round(sum(b - a for a, b in W)))
