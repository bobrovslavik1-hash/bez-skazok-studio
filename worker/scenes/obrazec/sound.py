"""Звук ролика — тоже из кода: ни одного готового семпла. Моменты берутся из тех же чисел, что и картинка."""
import json, sys
import numpy as np
from scipy import signal as sg
from scipy.io import wavfile

SR, DUR = 48000, 16.0
N = int(SR * DUR); T = np.arange(N) / SR
rng = np.random.default_rng(11)
dry, wet = np.zeros((N + SR * 4, 2)), np.zeros((N + SR * 4, 2))          # сухой звук и посыл в зал
midi = lambda n: 440 * 2 ** ((n - 69) / 12)


def put(x, t0, g=1.0, pan=0.0, rev=0.2):
    i = int(t0 * SR); x = np.asarray(x)
    if i < 0:
        x = x[-i:]; i = 0
    st = np.stack([x * np.cos((pan + 1) * np.pi / 4), x * np.sin((pan + 1) * np.pi / 4)], 1) * 1.414 if x.ndim == 1 else x
    n = min(len(st), len(dry) - i)
    dry[i:i + n] += st[:n] * g; wet[i:i + n] += st[:n] * g * rev


def lp(x, f, o=2): return sg.sosfilt(sg.butter(o, f, 'low', fs=SR, output='sos'), x, axis=0)
def hp(x, f, o=2): return sg.sosfilt(sg.butter(o, f, 'high', fs=SR, output='sos'), x, axis=0)
def tt(d): return np.arange(int(d * SR)) / SR


def boom(f0=130, f1=36, d=1.5, drive=2.2, click=.5):                       # удар: падающий тон, щелчок, перегруз
    t = tt(d); f = f1 + (f0 - f1) * np.exp(-t * 26); x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 3.6 / d * 1.5)
    n = rng.normal(0, 1, len(t)); x = .80 * np.tanh(x * drive) / np.tanh(drive) + .30 * hp(np.tanh(x * 7), 190) + 1.5 * click * hp(lp(n, 1500), 240) * np.exp(-t * 19) + click * hp(n, 1800) * np.exp(-t * 95) * .5 + click * lp(n, 420) * np.exp(-t * 16) * .55
    return x * np.minimum(1, t / .0015)


def whoosh(d, fa, fb, peak=.6, w=.55, stereo=1.0):                         # свист воздуха: полоса шума, которая едет по частоте
    n = int(d * SR); out = []
    for ch in range(2):
        f, tm, Z = sg.stft(rng.normal(0, 1, n + 4096), SR, nperseg=1024, noverlap=768); u = np.clip(tm / d, 0, 1)
        fc = np.exp(np.log(fa) + (np.log(fb) - np.log(fa)) * u); lf = np.log(np.maximum(f, 20))[:, None]
        env = np.where(u < peak, (u / peak) ** 2.4, np.maximum(0, (1 - u) / (1 - peak)) ** 1.7)
        Z *= np.exp(-((lf - np.log(fc)[None]) / w) ** 2) * env[None]; _, y = sg.istft(Z, SR, nperseg=1024, noverlap=768); out.append(y[:n])
    y = np.stack(out, 1); m = y.mean(1, keepdims=True); y = m + (y - m) * stereo
    return y / (np.abs(y).max() + 1e-9)


def bell(f, d=1.1, bright=1.0):
    t = tt(d); x = sum(a * np.sin(2 * np.pi * f * r * t + p) * np.exp(-t * k / d) for r, a, k, p in ((1, 1, 5, 0), (2.001, .42 * bright, 7.5, 1), (3.01, .20 * bright, 11, 2), (4.23, .13 * bright, 16, .5), (6.8, .06 * bright, 24, 0)))
    return x * np.minimum(1, t / .002)


def tick(f=3200, d=.035, n=.6): t = tt(d); return (np.sin(2 * np.pi * f * t) * .6 + n * hp(rng.normal(0, 1, len(t)), 2500)) * np.exp(-t * 130)


def pad(notes, d, cut=1500, att=.5, rel=.8):
    t = tt(d); out = np.zeros((len(t), 2))
    for k, n in enumerate(notes):
        for c in range(2):
            for det in (-.07, .0, .08):
                f = midi(n + det + (c - .5) * .05); ph = rng.random() * 6.28; vib = 1 + .0012 * np.sin(2 * np.pi * (.21 + .07 * k) * t + ph)
                p = 2 * np.pi * np.cumsum(f * vib) / SR + ph
                for h in range(1, 9):
                    if f * h < 9000: out[:, c] += np.sin(p * h) / h * np.exp(-(f * h / cut) ** 1.2) * (.8 + .2 * np.sin(2 * np.pi * .13 * h * t + ph))
    env = np.minimum(1, t / att) * np.minimum(1, np.maximum(0, (d - t) / rel)); return out / 6 / len(notes) ** .6 * env[:, None]


def bass(n, d, g=1.0):
    t = tt(d); f = midi(n); x = np.sin(2 * np.pi * f * t) + .5 * np.sin(4 * np.pi * f * t) + .22 * np.sin(6 * np.pi * f * t); return np.tanh(x * 1.5) * np.minimum(1, t / .006) * np.minimum(1, (d - t) / .05) * np.exp(-t * 1.6) * g


eio = lambda x: np.where(np.clip(x, 0, 1) < .5, 4 * np.clip(x, 0, 1) ** 3, 1 - (2 - 2 * np.clip(x, 0, 1)) ** 3 / 2)

# --- 0–3 с: титры
put(boom(150, 38, 1.6, 2.6, .8), 0, .95, rev=.22)
for i, t0 in enumerate((.5, 1.0, 1.5)):
    put(whoosh(.30, 700, 3600, .62, .5), t0 - .20, .46, rev=.15); put(tick(1500 + 300 * i, .05, 1.0), t0 + .045, .42, rev=.25); put(boom(210, 62, .32, 1.6, .55), t0 + .03, .34 if i < 2 else 0, rev=.12)
put(boom(170, 34, 2.0, 3.4, 1.0), 1.5, 1.05, rev=.30)
t = tt(1.25); re = sum(np.sign(np.sin(2 * np.pi * midi(26) * (1 + d) * t)) for d in (-.006, 0, .007)) / 3; put(lp(re, 950, 3) * np.exp(-t * 1.5) * np.minimum(1, t / .01), 1.5, .30, rev=.10)
for i in range(26):                                                        # код «печатается»
    put(tick(rng.uniform(2200, 5200), .02, 1.2), 1.56 + i * .0355 + rng.uniform(-.008, .008), rng.uniform(.10, .24), rng.uniform(-.8, .8), .1)
put(whoosh(.92, 180, 7800, .90, .62, 1.4), 2.20, .72, rev=.30)
t = tt(.75); put(np.sin(2 * np.pi * np.cumsum(110 * 2 ** (t / .75 * 2.6)) / SR) * (t / .75) ** 3, 2.26, .16, rev=.35)

# --- ритм и гармония 3–12 с (120 ударов в минуту: 1 удар = 15 кадров)
CH = [(3.0, 2.0, (50, 57, 60, 64, 65), 26), (5.0, 2.0, (46, 53, 57, 60, 65), 22), (7.0, 2.0, (53, 57, 60, 64, 67), 29), (9.0, 1.5, (48, 55, 59, 62, 67), 24), (10.5, 1.5, (50, 57, 60, 64, 69), 26)]
for t0, d, nt, b in CH:
    put(pad(nt, d + .7, 1250 if t0 < 9 else 1800, .35 if t0 > 3 else .9, .7), t0 - .02, .62, rev=.55)
    for k in range(int(d / .5)):
        put(bass(b + 12, .46), t0 + k * .5, .20 if t0 + k * .5 > 4 else .10, rev=.02)
for k in range(18):
    b = 3.0 + k * .5
    if b >= 4.0: put(boom(115, 44, .34, 1.8, .25), b, .40, rev=.05)
    if b >= 4.0: put(hp(rng.normal(0, 1, int(.05 * SR)), 7000) * np.exp(-tt(.05) * 90), b + .25, .10, .25, .1)
    for q in range(4):
        if b >= 5.0: put(tick(6200, .012, 1.0), b + q * .125, .035 + .02 * (q == 2), (-1) ** q * .5, .1)

# --- 3–6 с: планета
put(boom(90, 30, 2.6, 1.5, .15), 3.0, .85, rev=.55)
ENDS = [(-77, 38.9), (-.1, 51.5), (139.7, 35.7), (31.2, 30), (77.2, 28.6), (18, 59.3), (-46.6, -23.5)]
def ang(a, b):
    a, b = np.radians(a), np.radians(b); return np.arccos(np.sin(a[1]) * np.sin(b[1]) + np.cos(a[1]) * np.cos(b[1]) * np.cos(a[0] - b[0]))
for a, e in enumerate(ENDS):
    d = ang((30.523, 50.45), e); ta = 3.72 + a * .19; dur = .55 + d * .30; pan = float(np.clip((e[0] - 20) / 110, -.85, .85))
    put(whoosh(dur * .9, 900, 3800, .35, .35), ta, .085, rev=.4); put(bell(midi((74, 81, 77, 84, 79, 86, 89)[a]), 1.5, .8), ta + dur * .93, .105, pan, .75)

# --- 5–9 с: пикирование и полёт по маршруту
put(whoosh(1.85, 5200, 240, .52, .75, 1.5), 5.12, .62, rev=.35); put(boom(100, 32, 1.8, 1.6, .2), 6.5, .55, rev=.45)
for i in range(46):
    u = rng.random() ** .7; put(bell(midi(rng.choice([86, 89, 91, 93, 96, 98])), .35, .4), 6.0 + 1.5 * u, .014 + .012 * rng.random(), rng.uniform(-.9, .9), .8)
s = np.linspace(0, 1, 4000); hp_ = eio((s * 2.17)[None][0] / 2.17); tm = 6.55 + s * 2.17
for i in range(1, 19):                                                     # отметка каждые 100 км
    q = i * 100 / 1836.1; put(tick(1400 + 110 * i, .04, .5), float(np.interp(q, hp_, tm)), .17, -.5 + i / 18, .3)
t = tt(2.17); sp = np.gradient(eio(t / 2.17), 1 / SR); sp /= sp.max(); f = 98 + 150 * sp + 60 * t / 2.17
put(lp(np.tanh(2 * np.sin(2 * np.pi * np.cumsum(f) / SR)), 900) * sp ** .7, 6.55, .11, rev=.35); put(whoosh(2.17, 500, 1500, .5, .6, 1.6), 6.55, .17, rev=.3)
put(bell(midi(81), 2.2), 8.72, .22, 0, .8); put(bell(midi(88), 2.2), 8.74, .13, .3, .8); put(boom(140, 40, 1.0, 1.8, .3), 8.72, .42, rev=.35)

# --- 9–12 с: каждый столбец — нота, высота ноты — просмотры выпуска
put(whoosh(.52, 260, 5200, .55, .7, 1.5), 8.90, .50, rev=.3); put(boom(150, 38, 1.4, 2.2, .6), 9.0, .62, rev=.25)
V = json.loads('[101,3523,265,849,1936,2500,1364,372,1619,517,283,258,75,727,399,5800,168,161,79]'); SC = [48, 52, 55, 59, 60, 62, 64, 67, 71, 72, 74, 76, 79, 83, 84, 86, 88, 91]
for i, v in enumerate(V):
    k = int(round((np.log(v) - np.log(70)) / (np.log(5800) - np.log(70)) * (len(SC) - 1))); t0 = 9.12 + .052 * i
    put(bell(midi(SC[k] + 12), .8 + .8 * v / 5800, .9), t0 + .05, .10 + .10 * (v / 5800) ** .5, (i - 9) / 11, .45)
i = 15; put(whoosh(.75, 300, 4200, .8, .4), 9.12 + .052 * i, .20, rev=.3); put(bell(midi(91), 2.0), 10.62, .16, .5, .7); put(tick(2600, .05, .8), 10.62, .30, .4, .3); put(boom(160, 48, .6, 1.8, .3), 10.62, .35, rev=.2)

# --- 12–16 с: частицы и название
put(boom(190, 32, 2.2, 3.2, 1.0), 12.0, 1.0, rev=.32); put(hp(rng.normal(0, 1, int(.9 * SR)), 900) * np.exp(-tt(.9) * 6.5), 12.0, .15, 0, .6)
sw = whoosh(1.95, 380, 1500, .45, .75, 1.8); u = np.arange(len(sw)) / SR; sw[:, 0] *= .65 + .35 * np.sin(2 * np.pi * 1.7 * u); sw[:, 1] *= .65 - .35 * np.sin(2 * np.pi * 1.7 * u); put(sw, 12.05, .48, rev=.4)
put(whoosh(1.25, 420, 9000, .96, .55, 1.4), 12.78, .52, rev=.3); put(pad((38, 50, 57, 64), 2.0, 900, .8, .25), 12.0, .40, rev=.5)
t = tt(1.2); put(np.sin(2 * np.pi * np.cumsum(146.8 * 2 ** (t / 1.2 * 1.0)) / SR) * (t / 1.2) ** 2.5, 12.78, .10, rev=.5)
put(boom(170, 29, 2.4, 3.0, .9), 13.98, 1.10, rev=.42); put(pad((38, 50, 57, 62, 66, 69, 76), 2.9, 2400, .02, 1.6), 13.98, .92, rev=.6)
put(whoosh(.85, 3000, 11000, .45, .4, 1.6), 14.02, .12, rev=.5)
for i, n in enumerate((81, 86, 78)):
    put(bell(midi(n + 12), 1.4, .7), 14.25 + .125 * i, .17, (-.4, 0, .4)[i], .7)
for t0 in (14.47, 14.62):
    put(tick(2100, .04, .7), t0, .14, -.3, .3)

# --- зал и мастер
L = int(2.6 * SR); u = np.arange(L) / SR; ir = rng.normal(0, 1, (L, 2)) * np.exp(-u * 2.9)[:, None]; dark = lp(ir, 2600); m = np.exp(-u * 3)[:, None]; ir = ir * m + dark * (1 - m); ir[:int(.012 * SR)] *= .1; ir /= np.sqrt((ir ** 2).sum(0))
rv = hp(np.stack([sg.fftconvolve(wet[:, c], ir[:, c])[:len(wet)] for c in range(2)], 1), 170)
x = (dry + rv * .95)[:N]
x = hp(x, 26); lo = lp(x, 130); m = lo.mean(1, keepdims=True); x = x - lo + m                         # низ — в моно
pk = np.maximum.accumulate(np.abs(x).max(1)[::-1])[::-1] * 0 + np.abs(x).max(1); e = sg.lfilter([1 - np.exp(-1 / (.09 * SR))], [1, -np.exp(-1 / (.09 * SR))], sg.lfilter([1], [1], pk)); g = 1 / np.maximum(1, (e / .30)) ** .35
x = x * g[:, None]; x = np.tanh(x * 1.28) / np.tanh(1.28)
x *= np.minimum(1, np.maximum(0, (DUR - T) / .35))[:, None] ** 1.2
x *= .65 / np.abs(x).max()
wavfile.write('out/sound.wav', SR, (x * 32767).astype(np.int16)); print('звук', x.shape, 'rms', round(float(20 * np.log10(np.sqrt((x ** 2).mean()))), 1), 'дБ')
