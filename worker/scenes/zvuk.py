"""zvuk.py — все звуки сцен и «Перелёта» кодом: ни одного готового семпла, только numpy. python3 zvuk.py папка_задания → sound.wav"""
import json, math, sys, wave
import numpy as np

SR = 48000
midi = lambda n: 440 * 2 ** ((n - 69) / 12)
tt = lambda d: np.arange(max(1, int(d * SR))) / SR


def band(x, lo=None, hi=None, o=2):
    """Срез низа (lo) и верха (hi) через спектр."""
    n = len(x); m = 1 << int(math.ceil(math.log2(n + 2048))); f = np.fft.rfftfreq(m, 1 / SR); g = np.ones(len(f))
    if hi: g = g / np.sqrt(1 + (f / hi) ** (2 * o))
    if lo: g = g * (lambda q: q ** o / np.sqrt(1 + q ** (2 * o)))(f / lo)
    return np.fft.irfft(np.fft.rfft(x, m, axis=0) * (g if x.ndim == 1 else g[:, None]), m, axis=0)[:n]


lp = lambda x, f, o=2: band(x, hi=f, o=o)
hp = lambda x, f, o=2: band(x, lo=f, o=o)


def fold(x, ir):
    m = 1 << int(math.ceil(math.log2(len(x) + len(ir)))); return np.fft.irfft(np.fft.rfft(x, m, axis=0) * np.fft.rfft(ir, m, axis=0), m, axis=0)[:len(x)]


class Mix:
    def __init__(s, dur, seed=21):
        s.dur = dur; s.N = int(SR * dur); s.dry, s.wet = np.zeros((s.N + SR * 4, 2)), np.zeros((s.N + SR * 4, 2)); s.rng = np.random.default_rng(seed)

    def put(s, x, t0, g=1.0, pan=0.0, rev=.2):
        i = int(t0 * SR); x = np.asarray(x)
        if i < 0: x = x[-i:]; i = 0
        if i >= len(s.dry) or not len(x): return
        st = np.stack([x * math.cos((pan + 1) * math.pi / 4), x * math.sin((pan + 1) * math.pi / 4)], 1) * 1.414 if x.ndim == 1 else x
        n = min(len(st), len(s.dry) - i); s.dry[i:i + n] += st[:n] * g; s.wet[i:i + n] += st[:n] * g * rev

    def noise(s, n): return s.rng.normal(0, 1, n)

    def boom(s, f0=130, f1=38, d=1.2, drive=2.2, click=.5):
        t = tt(d); f = f1 + (f0 - f1) * np.exp(-t * 26); x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 5.4 / d); n = s.noise(len(t))
        return (.8 * np.tanh(x * drive) / np.tanh(drive) + .30 * hp(np.tanh(x * 7), 190) + 1.5 * click * band(n, 240, 1500) * np.exp(-t * 19) + click * hp(n, 1800) * np.exp(-t * 95) * .5) * np.minimum(1, t / .0015)

    def whoosh(s, d, fa, fb, peak=.6, w=.55, stereo=1.2, pan=None, bump=0):
        n = int(d * SR); L, Hp = 1024, 256; k = n // Hp + 6; win = np.hanning(L + 1)[:L]; f = np.fft.rfftfreq(L, 1 / SR); u = np.clip((np.arange(k) * Hp - L / 2) / max(1, n), 0, 1); fc = np.exp(np.log(fa) + (np.log(fb) - np.log(fa)) * u + bump * np.sin(np.pi * u)); lf = np.log(np.maximum(f, 20))
        env = np.where(u < peak, (u / peak) ** 2.2, np.maximum(0, (1 - u) / (1 - peak)) ** 1.6); shape = np.exp(-((lf[None] - np.log(fc)[:, None]) / w) ** 2) * env[:, None]; out = []
        for _ in range(2):
            x = s.noise(k * Hp + L); fr = np.lib.stride_tricks.sliding_window_view(x, L)[::Hp][:k] * win; fr = np.fft.irfft(np.fft.rfft(fr, axis=1) * shape, axis=1) * win; y = np.zeros(k * Hp + L)
            for i in range(k): y[i * Hp:i * Hp + L] += fr[i]
            out.append(y[L // 2:L // 2 + n])
        y = np.stack(out, 1); m = y.mean(1, keepdims=True); y = m + (y - m) * stereo
        if pan: p = np.linspace(pan[0], pan[1], len(y)); y = np.stack([y[:, 0] * np.cos((p + 1) * np.pi / 4), y[:, 1] * np.sin((p + 1) * np.pi / 4)], 1) * 1.414
        return y / (np.abs(y).max() + 1e-9)

    def bell(s, f, d=1.1, b=1.0):
        t = tt(d); x = sum(a * np.sin(2 * np.pi * f * r * t + p) * np.exp(-t * k / d) for r, a, k, p in ((1, 1, 5, 0), (2.001, .42 * b, 7.5, 1), (3.01, .20 * b, 11, 2), (4.23, .13 * b, 16, .5), (6.8, .06 * b, 24, 0))); return x * np.minimum(1, t / .002)

    def tick(s, f=3000, d=.035, n=.8): t = tt(d); return (np.sin(2 * np.pi * f * t) * .6 + n * hp(s.noise(len(t)), 2500)) * np.exp(-t * 130)

    def glide(s, d, f0, f1, k=2.4): t = tt(d); u = t / d; return np.sin(2 * np.pi * np.cumsum(f0 * (f1 / f0) ** u) / SR) * u ** k * np.minimum(1, (d - t) / .02)

    def event(s, e):
        """Одно событие сцены: {t, k, …}. Имя звука — в k, громкость — g."""
        t, k, g, pan = e['t'], e['k'], e.get('g', .3), e.get('pan', 0.)
        if k == 'whoosh': s.put(s.whoosh(e.get('d', 1.2), e.get('a', 300), e.get('b', 900), e.get('p', .6), .62, 1.6), t, g, rev=.3)
        elif k == 'boom': f = e.get('f', 140); s.put(s.boom(f, f * .27, .8 + .7 * g, 2.3, .55), t, g, rev=.28)
        elif k == 'tick': s.put(s.tick(e.get('f', 2400), .04), t, g, pan, .15)
        elif k == 'bell': s.put(s.bell(midi(e.get('n', 81)), 1.6, .9), t, g, pan, .6)
        elif k == 'thud': s.put(s.boom(120, 58, .28, 1.4, .25), t, g, pan, .1)
        elif k == 'launch': s.put(s.whoosh(.55, 500, 2600, .22, .6, 1.4), t, g * 1.5, rev=.35); s.put(s.boom(110, 45, .4, 1.6, .5), t, g * .8, pan, .2)
        elif k == 'pop': d = tt(.35); s.put(s.boom(300, 90, .35, 1.6, .9), t, g, pan, .3); s.put(hp(s.noise(len(d)), 1500) * np.exp(-d * 26) * .35, t, g, pan, .4)
        elif k == 'zip': d = e.get('d', .6); s.put(s.whoosh(d, 900, 5200, .72, .42, 1.4), t, g, rev=.25); s.put(s.glide(d, 240, 720, 1.6), t, g * .18, rev=.4)
        elif k == 'rise': d = e.get('d', 1.); s.put(s.glide(d, e.get('f0', 200), e.get('f1', 600), 1.2), t, g * .45, rev=.4); s.put(s.whoosh(d, 400, 2400, .85, .5, 1.3), t, g * .6, rev=.2)
        elif k == 'coin': d = tt(.5); q = e.get('f', 1.); s.put(sum(a * np.sin(2 * np.pi * h * q * d) * np.exp(-d * z) for h, a, z in ((2310, 1, 22), (3740, .7, 28), (5230, .5, 34), (7480, .3, 46))) * np.minimum(1, d / .001), t, g * .5, pan, .25); s.put(s.tick(900, .03), t, g, pan, .1)
        elif k == 'swipe': s.put(s.whoosh(.34, 1400, 5200, .5, .4, .9), t, g, rev=.12)
        elif k == 'paper': d = tt(.42); s.put(hp(s.noise(len(d)), 2400) * (.35 + .65 * np.abs(np.interp(np.arange(len(d)), np.linspace(0, len(d), 14), s.noise(14)))) * np.sin(np.pi * d / .42) * .35, t, g, rev=.15)
        elif k == 'hum': d = tt(e.get('d', 4.)); s.put((np.sin(2 * np.pi * 55 * d) + .5 * np.sin(2 * np.pi * 110.4 * d + 1) + .2 * np.sin(2 * np.pi * 220.9 * d)) * (.8 + .2 * np.sin(2 * np.pi * .9 * d)) * np.minimum(1, np.minimum(d / .8, (d[-1] - d) / .5 + 1e-3)), t, g, rev=.3)
        elif k == 'rumble': d = tt(e.get('d', 1.5)); x = lp(hp(s.noise(len(d)), 32), 110); s.put(x / np.abs(x).max() * np.sin(np.pi * np.minimum(1, d / d[-1])) ** .7, t, g, rev=.15)
        elif k == 'off': d = tt(.5); s.put(s.glide(.42, 420, 58, .01) * np.exp(-tt(.42) * 5), t, g * .6, rev=.3); s.put(s.tick(1300, .05), t, g, rev=.2); s.put(s.boom(110, 40, .5, 1.6, .3), t + .02, g * .7, rev=.2)
        elif k == 'wind':
            d = tt(e.get('d', 4.)); y = []
            for _ in range(2): m = np.interp(d, np.linspace(0, d[-1], 9), .55 + .45 * s.rng.random(9)); y.append(band(s.noise(len(d)), 220, 900) * m)
            y = np.stack(y, 1); s.put(y / np.abs(y).max() * np.minimum(1, np.minimum(d / .7, (d[-1] - d) / .4 + 1e-3))[:, None], t, g, rev=.25)

    def out(s, peak=.66):
        """Общий зал, моно на басу, мягкий предел."""
        L = int(2.2 * SR); u = np.arange(L) / SR; ir = s.rng.normal(0, 1, (L, 2)) * np.exp(-u * 3.4)[:, None]; dk = lp(ir, 2600); m = np.exp(-u * 3)[:, None]; ir = ir * m + dk * (1 - m); ir[:int(.012 * SR)] *= .1; ir /= np.sqrt((ir ** 2).sum(0))
        x = (s.dry + hp(fold(s.wet, ir), 170) * .95)[:s.N]; x = hp(x, 28); lo = lp(x, 130); m = lo.mean(1, keepdims=True); x = np.tanh((x - lo + m) * 1.25) / np.tanh(1.25); return x * peak / max(1e-6, np.abs(x).max())


def save(path, x):
    with wave.open(path, 'wb') as w: w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes((np.clip(x, -1, 1) * 32767).astype('<i2').tobytes())


def scene(job):
    q = json.load(open(job + '/snd.json', encoding='utf-8')); m = Mix(q['dur'], 7 + len(q['ev'])); [m.event(e) for e in q['ev']]; f = np.minimum(1, (m.N - np.arange(m.N)) / (.12 * SR))[:, None]; save(job + '/sound.wav', m.out() * f)


if __name__ == '__main__': [scene(j) for j in sys.argv[1:]]
