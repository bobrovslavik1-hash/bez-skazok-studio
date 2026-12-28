"""hop.py — «Перелёт» (27.12, выбор Алекса): заставка выпуска и переход между темами вместо «Радара». Тема закрывается в точку на карте, камера летит
над планетой к месту следующей темы, на ней — номер и заголовок, и кадр открывается из этой точки. Место — places.py (только названное в тексте),
картинка и звук — свой код (scenes/hop.c, scenes/zvuk.py): ни чужих файлов, ни расходов. Переключатель у направления — fx_hop; не вышло — «Радар».
Длинные: long_clips(план сборки, сценарий) — прозрачные ролики поверх записи, по месту «Радара» (вклейка 1,7 с не меняется).
Короткие: short_clips(план) — поверх начала каждого сюжета, речь не останавливается, всё в 1,4 раза быстрее."""
import hashlib, os, re, struct, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__)); SC = os.path.join(HERE, 'scenes')
if SC not in sys.path: sys.path.append(SC)
import make, places, zvuk  # noqa: E402

VERSION, FPS = 'hop-2', 30
T_SHUT, T_OPEN, T_LEN = .36, 2.30, 4.07          # тема закрылась; начинает открываться следующая; погас заголовок
T_INTRO, INTRO_S = .46, 3.59                      # заставка в начале ролика — сразу с планеты: закрывать ещё нечего
SPEED_V = 1.4
SEEN, CPS, CPS_V, STAY = 2.45, 15., 17., 2.0          # заголовок виден целиком 2,45 с (в коротких в 1,4 раза меньше); букв в секунду; дольше обычного — не больше STAY
PRE, PRE0 = 11, 6                                  # за сколько кадров до вклейки начинается переход (вклейки нет — до первого слова новой темы): целые кадры, иначе ролик дёргается
EARLY = .008                                      # кадры перехода — на четверть кадра раньше сетки: округление времени не покажет один и тот же кадр дважды
MONTHS = 'января февраля марта апреля мая июня июля августа сентября октября ноября декабря'.split()
NOTE = [74, 77, 79, 81, 84, 86, 89, 91, 93, 96, 98, 101]       # ноты тем: каждая следующая выше
FAR = {'label': '', 'lon': 24.0, 'lat': 38.0, 'cc': '', 'far': True}


def ready():
    """Программы и планета на месте? Ничего не собирает — для /health."""
    return bool(make.find())


def stay(title, vert=False, room=9.):
    """На сколько секунд дольше держать заголовок, чтобы его успели прочитать (28.12): «Второй день перемирия: 101 атака и 516 ударов по Запорожью» за
    2,5 с не прочитать. Стоит он уже над ведущим, внизу. room — сколько свободно до следующей вставки: на неё заголовок не заходит (меньше нуля — гаснет раньше)."""
    n = len(re.sub(r'\s+', ' ', str(title or '')).strip()[:90])
    return round(max(-.6, min(room, max(0., min(STAY, n / (CPS_V if vert else CPS) + .15 - SEEN / (SPEED_V if vert else 1))))) * FPS) / FPS


# ---------- задание для программы ----------
class Job:
    """Папка задания: job.txt — темы, места, сцены; masks.bin — надписи картинками."""

    def __init__(s, vert=False):
        import lib
        s.l, s.v, s.W, s.H, s.M, s.L, s.T = lib, vert, *((1080, 1920) if vert else (1920, 1080)), [], [], []; s.speed = SPEED_V if vert else 1.0; s.hold = 0.

    def mask(s, text, path, size, track=0.0): s.M.append(s.l.mask(text, s.l.font(path, size), track)); return len(s.M) - 1

    def topic(s, p):
        far = not p or p.get('far'); m = s.l.META.get((p or {}).get('cc') or '', None); r = m['r'] if m else .12
        if far: p = dict(FAR, **{k: v for k, v in (p or {}).items() if k in ('lon', 'lat')}); D = 2.5
        else: D = (.56 if p['cc'] in ('UA', '') or (p['cc'] == 'RU' and p['kind'] in ('city', 'region') and p['lon'] < 50) else min(.95, max(.30, 5 * r)))
        s.T.append(p); s.L.append('topic %.4f %.4f %d %d %.3f %.4f' % (p['lon'], p['lat'], m['id'] if m and not far else 0, -1 if far else s.mask(p['label'][:24], s.l.FS('Bold'), 46, 3), D * (.80 if s.v else 1), min(.55, max(.03, r)))); return len(s.T) - 1

    def title(s, t):
        """Заголовок темы: крупно в три строки; длинный — шире, потом четыре строки, потом мельче — за край кадра не уходит никогда."""
        t = re.sub(r'\s+', ' ', str(t or '')).strip()[:90].upper()
        for w, a, b, n in ((820, 150, 78, 3), (900, 110, 66, 3), (900, 90, 56, 4)) if s.v else ((860, 168, 84, 3), (1120, 130, 72, 3), (1120, 100, 60, 4)):
            l, z = s.l.wrap(t, s.l.XC, w, range(a, b, -4), n)
            if z > b: break
        return [s.mask(x, s.l.XC, z) for x in l[:4]]

    def shot(s, t0, typ, a=0, b=0, num='', title=''):
        n = s.mask(num, s.l.FS('SemiBold'), 42, 1.5) if num else -1; l = s.title(title) if title else []; s.L.append('shot %.4f %d %d %d %d %d %s' % (t0, typ, a, b, n, len(l), ' '.join(map(str, l)))); s.kind, s.lines = typ, len(l)

    def logo(s, name, sub):
        ws = name.upper().split(); two = s.v and len(ws) == 2
        if two: f = s.l.font(s.l.MB, 100); z = int(100 * 900 / max(f.getlength(w) for w in ws)); a = [s.mask(w, s.l.MB, z) for w in ws]; s.L.append('logo 2 %d 86 830 %d 86 %d' % (a[0], a[1], 830 + z))
        else: z = int(min(196, 196 * (s.W * .80) / s.l.font(s.l.MB, 196).getlength(name.upper()))); a = s.mask(name.upper(), s.l.MB, z); s.L.append('logo 1 %d %.1f %d' % (a, (s.W - s.M[a][0].shape[1]) / 2, 560 if not s.v else 845))
        s.L.append('sub %d' % s.mask(sub, s.l.FS('Medium'), 42 if s.v else 40, 4))

    def key(s):
        h = hashlib.sha1(('%s|%s|%s|%s\n' % (VERSION, make.version(), zvuk_v(), s.v) + '\n'.join(s.L) + '\n%.4f %.3f' % (s.total, s.hold)).encode())
        for a, b in s.M: h.update(a.tobytes()); h.update(b'%d' % b)
        return h.hexdigest()[:16]

    def write(s, d):
        with open(os.path.join(d, 'job.txt'), 'w') as f: f.write('total %.4f\nspeed %.3f\nhold %.3f\n' % (s.total, s.speed, s.hold * s.speed) + '\n'.join(s.L) + '\n')
        with open(os.path.join(d, 'masks.bin'), 'wb') as f:
            f.write(struct.pack('i', len(s.M)))
            for a, b in s.M: a = np.ascontiguousarray(a, np.uint8); f.write(struct.pack('iii', a.shape[1], a.shape[0], b)); f.write(a.tobytes())


def zvuk_v():
    with open(zvuk.__file__, 'rb') as f: return hashlib.sha1(f.read()).hexdigest()[:8]


# ---------- звук: те же моменты, что у картинки ----------
def ang(a, b):
    p, q = np.radians([a['lon'], a['lat']]), np.radians([b['lon'], b['lat']]); return float(np.arccos(np.clip(np.sin(p[1]) * np.sin(q[1]) + np.cos(p[1]) * np.cos(q[1]) * np.cos(p[0] - q[0]), -1, 1)))


def sound(j, note=0):
    """Дорожка перехода (стерео, пик 1). У последней секунды — затухание зала, чтобы звук не обрывался."""
    from zvuk import midi, tt, SR
    m = zvuk.Mix(j.total + .9, 21 + note); T = j.T; Q = 1 / j.speed; pan = lambda p: float(np.clip((p['lon'] - 30) / 110, -.8, .8)); P = [p for p in T if not p.get('far')]

    def opening(t0, g=1.0): m.put(m.whoosh(.62, 300, 6200, .62, .6, 1.5), t0 - .06, .42 * g, rev=.22); m.put(m.boom(95, 42, .5, 1.6, .15), t0 + .02, .30 * g, rev=.1)
    def closing(t0, g=1.0): m.put(m.whoosh(.50, 5200, 420, .55, .55, 1.5), t0 - .02, .36 * g, rev=.2); m.put(m.boom(150, 52, .45, 1.8, .45), t0 + .33 * Q, .42 * g, rev=.15)
    if j.kind == 0:
        t0 = -T_INTRO; n = len(P); st = min(.17, 1.15 / max(1, len(T) - 1)); m.put(m.whoosh(1.7, 260, 900, .35, .7, 1.7, (-.7, .7), .5), t0 + .08, .26, rev=.4)
        for i, p in enumerate(T):
            if not p.get('far'): m.put(m.bell(midi(NOTE[i % 12]), 1.0, .8), t0 + .52 + i * st, .15, pan(p), .6); m.put(m.tick(2600 + 160 * i, .03), t0 + .52 + i * st, .12, 0, .2)
        m.put(m.boom(170, 34, 1.5, 2.6, .8), t0 + 1.86, .70, rev=.3); m.put(m.whoosh(1.0, 700, 5200, .86, .6, 1.8), t0 + 1.84, .50, rev=.35); t = tt(.9); m.put(np.sin(2 * np.pi * np.cumsum(220 * 2 ** (t / .9 * 1.17)) / SR) * (t / .9) ** 2.4, t0 + 1.86, .085, rev=.5); m.put(m.boom(165, 33, 1.9, 3.0, .9), t0 + 2.74, 1.0, rev=.38)
        for i, k in enumerate((74, 81, 86)): m.put(m.bell(midi(k), 1.9, 1.0), t0 + 2.74 + i * .13, .34, (-.25, 0, .25)[i], .55); m.put(m.bell(midi(k - 12), 1.6, .5), t0 + 2.74 + i * .13, .20, 0, .4)     # звуковая подпись: БЕЗ — СКА — ЗОК
        opening(t0 + 3.62, .9)
    elif j.kind == 1:
        A, B = T[0], T[1]; d = ang(A, B); east = 1 if ((B['lon'] - A['lon'] + 540) % 360 - 180) >= 0 else -1; k = min(1.0, .55 + .45 * d); closing(0); m.put(m.whoosh(1.55 * Q, 240, 420, .52, .62, 1.6, (-.75 * east, .75 * east), 1.5 + .6 * min(1, d)), .10 * Q, .55 * k, rev=.3)
        t = tt(1.4 * Q); e = np.sin(np.pi * t / (1.4 * Q)) ** 2; m.put(np.tanh(1.6 * np.sin(2 * np.pi * np.cumsum(52 + 46 * e) / SR)) * e, .10 * Q, .20 * k, rev=.1); m.put(m.boom(150, 40, 1.0, 2.2, .6), 1.32 * Q, .72, rev=.25); n = NOTE[note % 12]; m.put(m.bell(midi(n), 1.6), 1.32 * Q, .24, .35, .6); m.put(m.bell(midi(n - 12), 1.4, .5), 1.32 * Q, .12, .35, .4)
        for i in range(j.lines): m.put(m.tick(1700 + 260 * i, .045, 1.0), (1.24 + .07 * i) * Q, .20, -.5, .15)
        opening(T_OPEN * Q); m.put(m.whoosh(.36, 2600, 900, .5, .5), 3.74 * Q, .10, rev=.1)
    else:
        closing(0); m.put(m.whoosh(1.7, 1500, 260, .40, .65, 1.7, (.7, -.2), .8), .10, .50, rev=.4)
        for i, p in enumerate(P): m.put(m.bell(midi(NOTE[i % 12]), 1.2, .8), .75 + i * .075, .16, pan(p), .65)
        m.put(m.boom(150, 36, 1.4, 2.4, .6), 1.30, .70, rev=.35)
        for i, k in enumerate((62, 69, 74)): m.put(m.bell(midi(k), 2.0, .7), 1.30, .13, (-.3, 0, .3)[i], .6)
        for i in range(j.lines): m.put(m.tick(1700 + 260 * i, .045, 1.0), 1.24 + .07 * i, .18, -.5, .15)
        opening(T_OPEN); m.put(m.whoosh(.36, 2600, 900, .5, .5), 3.74, .10, rev=.1)
    x = m.out(1.0); f = np.minimum(1, (len(x) - np.arange(len(x))) / (.8 * SR)); return (x * f[:, None]).astype(np.float32)


# ---------- готовый прозрачный ролик ----------
def clip(j, cache, note=0):
    """Задание → (ролик .mov с прозрачностью, звук .wav). Такое же уже есть в кэше — берём готовое."""
    k = j.key(); mov, wav = os.path.join(cache, 'hop_%s.mov' % k), os.path.join(cache, 'hop_%s.wav' % k)
    if os.path.isfile(mov) and os.path.isfile(wav): os.utime(mov); os.utime(wav); return mov, wav
    B = make.ready(); n = int(round(j.total * FPS))
    with tempfile.TemporaryDirectory(prefix='hop_', dir=cache) as d:
        j.write(d); zvuk.save(os.path.join(d, 's.wav'), sound(j, note)); t = os.path.join(d, 'v.mov')
        r = subprocess.Popen([os.path.join(B, 'hopv' if j.v else 'hop'), '0', str(n)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=dict(os.environ, JOB=d, GEO=B))
        try:
            f = subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', '%dx%d' % (j.W, j.H), '-r', str(FPS), '-i', '-', '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuva444p10le', '-c:v', 'prores_ks', '-profile:v', '4444', '-alpha_bits', '8', '-qscale:v', '18', '-vendor', 'apl0',
                                '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv', t], stdin=r.stdout, capture_output=True, timeout=1200)
        finally:
            r.stdout.close()
            if r.poll() is None: time.sleep(.2); r.poll() is None and r.kill()
        err = r.stderr.read().decode('utf-8', 'replace')[-300:]; r.stderr.close(); r.wait()
        if f.returncode or r.returncode: raise RuntimeError('перелёт не нарисовался: %s %s' % (err, f.stderr.decode('utf-8', 'replace')[-300:]))
        os.replace(t, mov); os.replace(os.path.join(d, 's.wav'), wav)
    return mov, wav


def draw(jobs, cache, tick=None):
    """Все ролики сразу, по числу ядер. jobs — [(задание, нота)] → [(mov, wav)] в том же порядке."""
    os.makedirs(cache, exist_ok=True); make.ready(); done = []

    def one(q):
        r = clip(q[0], cache, q[1]); done.append(1); tick and tick(len(done), len(jobs)); return r
    with ThreadPoolExecutor(max(1, min(len(jobs) or 1, os.cpu_count() or 2))) as ex: return list(ex.map(one, jobs))


def load(wav):
    """Звук перехода для дорожки монтажа: стерео float32."""
    import wave
    with wave.open(wav) as w: return np.frombuffer(w.readframes(w.getnframes()), '<i2').reshape(-1, 2).astype(np.float32) / 32768


# ---------- длинный выпуск ----------
def norm(t): return re.sub(r'[^а-яa-z0-9 ]+', ' ', str(t or '').lower().replace('ё', 'е')).split()


def match(starts, words, tops):
    """Какой теме принадлежит каждый переход: слова сразу после него сравниваются с якорем и заголовком глав. Порядок глав не нарушается."""
    out, lo = [], 0
    for n, t in enumerate(starts):
        said = [x for a, b, w in words if b > t for x in norm(w)][:16]; best = None
        for i in range(lo, len(tops)):
            a, h = norm(tops[i]['anchor'])[:7], norm(tops[i]['title'])[:7]; q = max(sum(1 for x in v if x in said) / max(3, len(v)) for v in (a, h) if v) if a or h else 0
            q += .25 * (bool(a) and a[:2] == said[:2]) - .03 * (i - lo)
            if best is None or q > best[0] + 1e-9: best = (q, i)
        i = best[1] if best and best[0] >= .30 else (min(lo, len(tops) - 1) if tops else 0); out.append(i); lo = min(len(tops) - 1, i + 1)
    return out


def unread(tops, idx, starts, words):
    """Номера тем, которых в записи нет: перехода к теме нет, и между соседними переходами не звучит её текст (ни трёх четвёрок слов подряд).
    Их не считаем: на экране «3 / 9» — третья из девяти, что прозвучали, а не «4 / 10» сразу после «2 / 10»."""
    out, W = set(), [(a, x) for a, _, w in words for x in norm(w)]
    for i, t in enumerate(tops):
        T = norm(t.get('text'))
        if i in idx or t['kind'] == 'final' or len(T) < 20: continue
        lo, hi = max((starts[n] for n, k in enumerate(idx) if k < i), default=0.0), min((starts[n] for n, k in enumerate(idx) if k > i), default=1e9)
        said = [x for a, x in W if lo <= a < hi]; S = {tuple(said[q:q + 4]) for q in range(len(said) - 3)}
        if sum(tuple(T[q:q + 4]) in S for q in range(len(T) - 3)) < 3: out.add(i)
    return out


def free_from(ins):
    """Секунды, к которым заголовок должен погаснуть: начала вставок. Крупное слово — справа сверху, не мешает; плашка «кто говорит» стоит на месте заголовка, но
    умеет подождать (app.clear_lower) — для неё последняя секунда, с которой она ещё простоит 2 с."""
    at = lambda i: float(i.get('at_ms') or 0) / 1000  # noqa: E731
    B = sorted((at(i), str(i.get('kind') or ''), float(i.get('dur_ms') or 4000) / 1000) for i in ins if str(i.get('kind') or '') not in ('stinger', 'chapter', 'callout')); out = []
    for n, (a, kind, d) in enumerate(B): out.append(max(a, min(a + d, B[n + 1][0] - .1 if n + 1 < len(B) else 1e9) - 2.1) if kind == 'lower' else a)
    return sorted(out)


def plate_topic(i, tops, words):
    """Плашка «Сюжет N» (вставка chapter, метка 101, 102…) → номер её темы, если дальше и правда звучит начало этой темы; иначе None."""
    m = re.fullmatch(r'1(\d\d)', str(i.get('marker') or '')); k = int(m.group(1)) - 1 if m else -1
    if not 0 <= k < len(tops): return None
    t = float(i.get('at_ms') or 0) / 1000; said = [x for a, b, w in words if b > t - .3 for x in norm(w)][:18]; v = [norm(tops[k][q])[:7] for q in ('anchor', 'title')]
    return k if max(sum(1 for x in q if x in said) / max(3, len(q)) for q in v) >= .4 else None


def date_of(ep):
    m = re.search(r'(20\d\d)(\d\d)(\d\d)', str(ep or '')); t = time.localtime()
    return (int(m.group(3)), int(m.group(2))) if m and 1 <= int(m.group(2)) <= 12 and 1 <= int(m.group(3)) <= 31 else (t.tm_mday, t.tm_mon)


def long_clips(edl, script, name, ep, cache, intro=True, tick=None):
    """План сборки + сценарий → {'hops': [{at — секунда плана, где стоял «Радар», gap, mov, wav, t0, num, title, place}], 'intro': (mov, wav) или None, 'n': тем, 'skipped': [не прочитанные], 'plates': [плашки «Сюжет N», которые повторили бы переход]}. it — вставка плана.
    t0 — секунда ролика, с которой кладём ролик: на вклейке тема закрывается ровно к её началу, новая речь идёт уже под открытием."""
    S = sorted((i for i in edl.get('inserts') or [] if str(i.get('kind') or '') == 'stinger'), key=lambda i: float(i.get('at_ms') or 0))
    words = [(float(w['s'] if isinstance(w, dict) else w[0]) / 1000, float(w['e'] if isinstance(w, dict) else w[1]) / 1000, w['w'] if isinstance(w, dict) else w[2]) for w in edl.get('words') or []]
    tops = places.topics(script)
    if not tops: raise RuntimeError('в сценарии нет глав')
    at = [float(i.get('at_ms') or 0) / 1000 for i in S]; idx = match([a + (1.0 if i.get('gap') else 1.2) for a, i in zip(at, S)], words, tops); jobs, hops = [], []
    # 28.12, проба на выпуске 25.12: у тем с переходом та же тема ещё раз вставала старой плашкой «Сюжет N» через 2–7 с, а у темы без паузы перед ней перехода не было вовсе.
    # Теперь у каждой темы одно открытие: переход уже был — плашка не нужна; нет — плашка становится переходом, речь под ним не прерывается (как в коротких). В зачине
    # (первая тема, до «Начинаем с…») плашка остаётся: там она — заголовок выпуска, а планета только что была в заставке
    plates = [(float(i.get('at_ms') or 0) / 1000, i, plate_topic(i, tops, words)) for i in edl.get('inserts') or [] if str(i.get('kind') or '') == 'chapter']; Q = list(zip(at, S, idx))
    for a, i, k in plates:
        if k is not None and (k or a > 25) and all((k > n) == (a > b) and k != n and abs(a - b) > 6 for b, _, n in Q): Q.append((a, i, k))
    Q.sort(key=lambda q: q[0]); at, S, idx = [q[0] for q in Q], [q[1] for q in Q], [q[2] for q in Q]
    again = [i for a, i, k in plates if any(k == n and a > b - 1 for b, x, n in Q if x is not i)]
    busy = free_from(edl.get('inserts') or [])
    skip = unread(tops, idx, at, words) if S else set(); live = [q for q in range(len(tops)) if q not in skip]; num = {q: n + 1 for n, q in enumerate(q for q in live if tops[q]['kind'] != 'final')}; N = len(num)
    for a, i, k in zip(at, S, idx):
        t = tops[k]; was = [q for q in live if q < k]; prev = next((tops[q]['place'] for q in reversed(was) if tops[q]['place']), None); j = Job(); t0 = a - (PRE if i.get('gap') else PRE0) / FPS
        if str(i.get('kind') or '') == 'chapter': t0 = max(0., round((min([w[0] for w in words] or [a], key=lambda s: abs(s - a - .3)) - T_SHUT - .04) * FPS) / FPS)      # плашка — за 0,3 с до первого слова темы; закрываемся на последнем слове прошлой
        j.hold = 0. if t['kind'] == 'final' else stay(t['title'], room=min([b - .1 - t0 - T_LEN for b in busy if b > a + .2] or [9.])); j.total = T_LEN + j.hold
        if t['kind'] == 'final':
            for q in (tops[q] for q in live):
                if q['place'] and not (j.T and j.T[-1].get('label') == q['place']['label']): j.topic(q['place'])
            if not j.T: j.topic(None)
            j.shot(0, 2, len(j.T) - 1, len(j.T) - 1, 'ИТОГ', 'Что из этого главное')
        else:
            j.topic(prev if was and tops[was[-1]]['place'] else dict(FAR, **({'lon': prev['lon'], 'lat': prev['lat'] * .8} if prev else {}))); p = t['place'] or dict(FAR, **({'lon': prev['lon'] + 6, 'lat': prev['lat'] * .8} if prev else {})); j.topic(p); j.shot(0, 1, 0, 1, '%d / %d' % (num.get(k, k + 1), N), t['title'])
        jobs.append((j, k)); hops.append({'it': i, 'at': a, 'gap': bool(i.get('gap')), 't0': t0, 'len': j.total, 'num': num.get(k), 'title': t['title'], 'place': (t['place'] or {}).get('label') or ''})
    if intro:
        j = Job(); j.total = INTRO_S; P = [tops[q]['place'] for q in live if tops[q]['place']]
        for q, p in enumerate(P):
            if not q or P[q - 1]['label'] != p['label']: j.topic(p)
        if not j.T: j.topic(None)
        d, mo = date_of(ep); j.logo(re.split(r'\s+[—–-]\s+', str(name or 'Без сказок'))[0] or 'Без сказок', 'НОВОСТИ ЗА ДЕНЬ  ·  %d %s' % (d, MONTHS[mo - 1].upper())); j.shot(-T_INTRO, 0); jobs.append((j, 0))
    R = draw(jobs, cache, tick)
    for h, r in zip(hops, R): h['mov'], h['wav'] = r
    return {'hops': hops, 'intro': R[len(hops)] if intro else None, 'n': N, 'skipped': [tops[q]['title'] for q in sorted(skip)], 'plates': again}


# ---------- короткие новости ----------
def short_places(script, stories):
    """Место каждого сюжета коротких (stories — [{title, si — номер сегмента сценария}]): в план монтажа, stories[].geo."""
    segs = script.get('segments') or []; P, prev = [], None
    for s in stories:
        g = segs[s['si']] if isinstance(s.get('si'), int) and 0 <= s['si'] < len(segs) else {}; mk = set(re.findall(r'\[(\d+)\]', str(g.get('text') or '')))
        r = places.find([s.get('title'), g.get('heading')], g.get('text'), [x for x in script.get('inserts') or [] if str(x.get('marker') or '') in mk], prev); P.append(r); prev = (r or {}).get('label') or prev
    return P


def short_clips(stories, cache, tick=None):
    """Сюжеты ролика [{t0, title, geo}] → переходы перед вторым и дальше: [{t0, len, mov, wav, story, title, place}]. Речь не останавливается:
    прошлая тема закрывается на её последнем слове, новая звучит уже под полётом."""
    jobs, out, Q = [], [], 1 / SPEED_V
    for k in range(1, len(stories)):
        if not str(stories[k].get('title') or '').strip(): continue
        j = Job(True); j.hold = stay(stories[k]['title'], True, .8); j.total = T_LEN * Q + j.hold; j.topic(stories[k - 1].get('geo')); j.topic(stories[k].get('geo')); j.shot(0, 1, 0, 1, '%d / %d' % (k + 1, len(stories)), stories[k]['title']); jobs.append((j, k)); out.append({'t0': max(0.0, float(stories[k]['t0']) - (T_SHUT + .04) * Q), 'len': round(j.total * FPS) / FPS, 'story': k, 'title': stories[k]['title'], 'place': (stories[k].get('geo') or {}).get('label') or ''})
    for h, r in zip(out, draw(jobs, cache, tick)): h['mov'], h['wav'] = r
    return out


# ---------- заранее, до записи ----------
def ahead(script, name, ep, cache, vert=False, tick=None):
    """Те же переходы по одному сценарию, пока записи ещё нет (28.12, задача 96): монтаж потом находит их готовыми в том же кэше — у выпуска 28.12
    так встали бы все 13 из 13, а это 160 секунд сборки. Темы — все и по порядку; пропустил тему или вставка стоит вплотную к заголовку — такой
    переход монтаж дорисует сам. Вернёт, сколько роликов готово."""
    if vert:
        S = [{'t0': 20.0 * i, 'title': s.get('heading'), 'si': s.get('n')} for i, s in enumerate((script.get('v') or {}).get('stories') or [])]
        for s, g in zip(S, short_places(script, S)): s['geo'] = g
        return len(short_clips(S, cache, tick))
    ins, words, t = [], [], 20.0
    for i, x in enumerate(places.topics(script)):
        # у первой темы переход бывает, когда выпуск начинается с обещания («…Начинаем с ночной атаки»): он стоит сразу после него
        if i or script.get('cold_open_end'): ins.append({'kind': 'stinger', 'gap': True, 'at_ms': int(t * 1000)}); t += 1.7
        for w in re.sub(r'\[\d+\]', ' ', str(x.get('text') or x.get('title') or '')).split(): words.append([int(t * 1000), int(t * 1000) + 300, w]); t += .4
        t += 1.0
    r = long_clips({'inserts': ins, 'words': words}, script, name, ep, cache, True, tick)
    return len(r['hops']) + bool(r['intro'])
