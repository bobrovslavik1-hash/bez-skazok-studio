"""snd.py — звук «Перелёта» кодом: берёт те же моменты, что и картинка. Ни одного готового семпла."""
import sys, math
import numpy as np
from scipy import signal as sg
from scipy.io import wavfile

J = sys.argv[1] if len(sys.argv) > 1 else 'job'
SR = 48000; rng = np.random.default_rng(21)
job = [l.split() for l in open(J + '/job.txt')]
DUR = float(next(l[1] for l in job if l[0] == 'total')); topics = [(float(l[1]), float(l[2])) for l in job if l[0] == 'topic']
SP = float(next((l[1] for l in job if l[0] == 'speed'), 1)); Q = 1 / SP
shots = [(float(l[1]), int(l[2]), int(l[3]), int(l[4]), int(l[6]) if len(l) > 6 else 0) for l in job if l[0] == 'shot']
N = int(SR * DUR); dry, wet = np.zeros((N + SR * 4, 2)), np.zeros((N + SR * 4, 2))
midi = lambda n: 440 * 2 ** ((n - 69) / 12); tt = lambda d: np.arange(int(d * SR)) / SR
lp = lambda x, f, o=2: sg.sosfilt(sg.butter(o, f, 'low', fs=SR, output='sos'), x, axis=0)
hp = lambda x, f, o=2: sg.sosfilt(sg.butter(o, f, 'high', fs=SR, output='sos'), x, axis=0)


def put(x, t0, g=1.0, pan=0.0, rev=.2):
    i = int(t0 * SR); x = np.asarray(x)
    if i < 0: x = x[-i:]; i = 0
    st = np.stack([x * np.cos((pan + 1) * np.pi / 4), x * np.sin((pan + 1) * np.pi / 4)], 1) * 1.414 if x.ndim == 1 else x
    n = min(len(st), len(dry) - i); dry[i:i + n] += st[:n] * g; wet[i:i + n] += st[:n] * g * rev


def boom(f0=130, f1=38, d=1.2, drive=2.2, click=.5):
    t = tt(d); f = f1 + (f0 - f1) * np.exp(-t * 26); x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 5.4 / d); n = rng.normal(0, 1, len(t))
    return (.8 * np.tanh(x * drive) / np.tanh(drive) + .30 * hp(np.tanh(x * 7), 190) + 1.5 * click * hp(lp(n, 1500), 240) * np.exp(-t * 19) + click * hp(n, 1800) * np.exp(-t * 95) * .5) * np.minimum(1, t / .0015)


def whoosh(d, fa, fb, peak=.6, w=.55, stereo=1.2, pan=None, bump=0):
    n = int(d * SR); out = []
    for ch in range(2):
        f, tm, Z = sg.stft(rng.normal(0, 1, n + 4096), SR, nperseg=1024, noverlap=768); u = np.clip(tm / d, 0, 1); fc = np.exp(np.log(fa) + (np.log(fb) - np.log(fa)) * u + bump * np.sin(np.pi * u)); lf = np.log(np.maximum(f, 20))[:, None]
        env = np.where(u < peak, (u / peak) ** 2.2, np.maximum(0, (1 - u) / (1 - peak)) ** 1.6); Z *= np.exp(-((lf - np.log(fc)[None]) / w) ** 2) * env[None]; _, y = sg.istft(Z, SR, nperseg=1024, noverlap=768); out.append(y[:n])
    y = np.stack(out, 1); m = y.mean(1, keepdims=True); y = m + (y - m) * stereo
    if pan: p = np.linspace(pan[0], pan[1], n); y = np.stack([y[:, 0] * np.cos((p + 1) * np.pi / 4), y[:, 1] * np.sin((p + 1) * np.pi / 4)], 1) * 1.414
    return y / (np.abs(y).max() + 1e-9)


def bell(f, d=1.1, b=1.0):
    t = tt(d); x = sum(a * np.sin(2 * np.pi * f * r * t + p) * np.exp(-t * k / d) for r, a, k, p in ((1, 1, 5, 0), (2.001, .42 * b, 7.5, 1), (3.01, .20 * b, 11, 2), (4.23, .13 * b, 16, .5), (6.8, .06 * b, 24, 0))); return x * np.minimum(1, t / .002)


def tick(f=3000, d=.035, n=.8): t = tt(d); return (np.sin(2 * np.pi * f * t) * .6 + n * hp(rng.normal(0, 1, len(t)), 2500)) * np.exp(-t * 130)


def ang(a, b):
    a, b = np.radians(a), np.radians(b); return float(np.arccos(np.clip(np.sin(a[1]) * np.sin(b[1]) + np.cos(a[1]) * np.cos(b[1]) * np.cos(a[0] - b[0]), -1, 1)))


NOTE = [74, 77, 79, 81, 84, 86, 89, 91, 93, 96, 98, 101]                    # ноты тем: каждая следующая выше
def opening(t0, g=1.0): put(whoosh(.62, 300, 6200, .62, .6, 1.5), t0 - .06, .42 * g, rev=.22); put(boom(95, 42, .5, 1.6, .15), t0 + .02, .30 * g, rev=.1)
def closing(t0, g=1.0): put(whoosh(.50, 5200, 420, .55, .55, 1.5), t0 - .02, .36 * g, rev=.2); put(boom(150, 52, .45, 1.8, .45), t0 + .33, .42 * g, rev=.15)

for t0, typ, a, b, nl in shots:
    if typ == 0:
        closing(t0, 1.05); put(whoosh(1.7, 260, 900, .35, .7, 1.7, (-.7, .7), .5), t0 + .08, .26, rev=.4); n = len(topics); st = min(.17, 1.15 / max(1, n - 1))
        for i, (lo, la) in enumerate(topics): put(bell(midi(NOTE[i % 12]), 1.0, .8), t0 + .52 + i * st, .15, float(np.clip((lo - 30) / 110, -.8, .8)), .6); put(tick(2600 + 160 * i, .03), t0 + .52 + i * st, .12, 0, .2)
        put(boom(170, 34, 1.5, 2.6, .8), t0 + 1.86, .70, rev=.3); sw = whoosh(1.0, 700, 5200, .86, .6, 1.8); put(sw, t0 + 1.84, .50, rev=.35); t = tt(.9); put(np.sin(2 * np.pi * np.cumsum(220 * 2 ** (t / .9 * 1.17)) / SR) * (t / .9) ** 2.4, t0 + 1.86, .085, rev=.5)
        put(boom(165, 33, 1.9, 3.0, .9), t0 + 2.74, 1.0, rev=.38)
        for i, m in enumerate((74, 81, 86)): put(bell(midi(m), 1.9, 1.0), t0 + 2.74 + i * .13, .34, (-.25, 0, .25)[i], .55); put(bell(midi(m - 12), 1.6, .5), t0 + 2.74 + i * .13, .20, 0, .4)   # звуковая подпись: БЕЗ — СКА — ЗОК
        opening(t0 + 3.62, .9)
    elif typ == 1:
        A, B = topics[a], topics[b]; d = ang(A, B); east = 1 if ((B[0] - A[0] + 540) % 360 - 180) > 0 else -1; k = min(1.0, .55 + .45 * d)
        closing(t0); put(whoosh(1.55 * Q, 240, 420, .52, .62, 1.6, (-.75 * east, .75 * east), 1.5 + .6 * min(1, d)), t0 + .10 * Q, .55 * k, rev=.3); t = tt(1.4 * Q); e = np.sin(np.pi * t / (1.4 * Q)) ** 2; put(np.tanh(1.6 * np.sin(2 * np.pi * np.cumsum(52 + 46 * e) / SR)) * e, t0 + .10 * Q, .20 * k, rev=.1)
        put(boom(150, 40, 1.0, 2.2, .6), t0 + 1.32 * Q, .72, rev=.25); put(bell(midi(NOTE[b % 12]), 1.6), t0 + 1.32 * Q, .24, .35, .6); put(bell(midi(NOTE[b % 12] - 12), 1.4, .5), t0 + 1.32 * Q, .12, .35, .4)
        for i in range(nl): put(tick(1700 + 260 * i, .045, 1.0), t0 + 1.24 * Q + .07 * Q * i, .20, -.5, .15)
        opening(t0 + 2.30 * Q); put(whoosh(.36, 2600, 900, .5, .5), t0 + 3.74 * Q, .10, rev=.1)
    else:
        closing(t0); put(whoosh(1.7, 1500, 260, .40, .65, 1.7, (.7, -.2), .8), t0 + .10, .50, rev=.4)
        for i, (lo, la) in enumerate(topics): put(bell(midi(NOTE[i % 12]), 1.2, .8), t0 + .75 + i * .075, .16, float(np.clip((lo - 30) / 110, -.8, .8)), .65)
        put(boom(150, 36, 1.4, 2.4, .6), t0 + 1.30, .70, rev=.35)
        for i, m in enumerate((62, 69, 74)): put(bell(midi(m), 2.0, .7), t0 + 1.30, .13, (-.3, 0, .3)[i], .6)
        for i in range(nl): put(tick(1700 + 260 * i, .045, 1.0), t0 + 1.24 + .07 * i, .18, -.5, .15)
        opening(t0 + 2.30); put(whoosh(.36, 2600, 900, .5, .5), t0 + 3.74, .10, rev=.1)

L = int(2.2 * SR); u = np.arange(L) / SR; ir = rng.normal(0, 1, (L, 2)) * np.exp(-u * 3.4)[:, None]; dk = lp(ir, 2600); m = np.exp(-u * 3)[:, None]; ir = ir * m + dk * (1 - m); ir[:int(.012 * SR)] *= .1; ir /= np.sqrt((ir ** 2).sum(0))
x = (dry + hp(np.stack([sg.fftconvolve(wet[:, c], ir[:, c])[:len(wet)] for c in range(2)], 1), 170) * .95)[:N]; x = hp(x, 28); lo = lp(x, 130); m = lo.mean(1, keepdims=True); x = np.tanh((x - lo + m) * 1.25) / np.tanh(1.25); x *= .66 / np.abs(x).max()
wavfile.write(J + '/sound.wav', SR, (x * 32767).astype(np.int16)); print('звук', DUR, 'с')
