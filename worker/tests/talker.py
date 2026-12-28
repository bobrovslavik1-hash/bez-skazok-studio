"""Нарисованный ведущий и «речь» из слогов с паузами — для проверок губ и голоса (28.12, задача 96): фон пёстрый, голова ходит, рот открывается по голосу."""
import os
import subprocess
import wave

import cv2
import numpy as np

SR = 48000
D = ''          # папка теста: start(папка, секунд)
SECS = 44
env = np.zeros(1)


def ff(*a):
    p = subprocess.run(['ffmpeg', '-y', '-v', 'error', *a], capture_output=True, text=True)
    if p.returncode:
        raise SystemExit(p.stderr[-900:])


def start(folder, secs=44, seed=5):
    """Голос: слоги 90–260 мс, паузы между фразами → folder/v.wav."""
    global D, SECS, env
    D, SECS = folder, secs
    rng = np.random.default_rng(seed)
    env, t = np.zeros(SECS * 1000), 300
    while t < SECS * 1000 - 700:
        for _ in range(rng.integers(5, 16)):
            n = int(rng.integers(90, 260))
            if t + n >= len(env):
                break
            env[t:t + n] = np.sin(np.pi * np.arange(n) / n) ** .6 * rng.uniform(.45, 1)
            t += n + int(rng.integers(10, 70))
        t += int(rng.integers(150, 600))
    v = np.interp(np.arange(SECS * SR) / SR, np.arange(len(env)) / 1000, env)
    x = np.convolve(rng.normal(0, 1, len(v)), np.ones(12) / 12, 'same') * v * .5 + rng.normal(0, .0015, len(v))
    with wave.open(os.path.join(D, 'v.wav'), 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32000).astype(np.int16).tobytes())


def smooth(n, step, amp, seed):
    r = np.random.default_rng(seed)
    k = np.arange(0, n + step * 3, step)
    return cv2.resize(r.normal(0, amp, len(k)).astype(np.float32)[None, :], (n, 1), interpolation=cv2.INTER_CUBIC)[0]


def talk(path, w, h, fps=30, still=False, seed=1):
    """Ведущий: пёстрый фон, голова ходит, рот — по голосу."""
    n = SECS * fps
    r = np.random.default_rng(seed)
    bg = cv2.GaussianBlur(cv2.resize(r.integers(30, 200, (12, 20, 3)).astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST), (0, 0), 3)
    s = min(w, h)
    dx, dy = smooth(n, int(fps * .7), s * .02, seed + 1), smooth(n, int(fps * .5), s * .012, seed + 2)
    m = np.interp(np.arange(n) / fps, np.arange(len(env)) / 1000, env)
    p = subprocess.Popen(['ffmpeg', '-y', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', '%dx%d' % (w, h), '-r', str(fps), '-i', '-',
                          '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '20', '-pix_fmt', 'yuv420p', '-g', str(fps), path], stdin=subprocess.PIPE)
    for i in range(n):
        f = bg.copy()
        k = 0 if still else 1
        cx, cy = int(w * .5 + dx[i] * k), int(h * .42 + dy[i] * k)
        cv2.ellipse(f, (int(w * .5), int(h * .98)), (int(s * .42), int(s * .34)), 0, 0, 360, (60, 40, 30), -1)
        cv2.ellipse(f, (cx, cy), (int(s * .15), int(s * .2)), 0, 0, 360, (150, 180, 220), -1)
        for q in (-1, 1):
            cv2.circle(f, (cx + q * int(s * .055), cy - int(s * .04)), max(2, int(s * .013)), (30, 30, 30), -1)
        cv2.ellipse(f, (cx, cy + int(s * .1)), (int(s * .045), max(1, int(s * (.004 + .04 * m[i] * k)))), 0, 0, 360, (40, 30, 120), -1)
        p.stdin.write(f.tobytes())
    p.stdin.close()
    if p.wait():
        raise SystemExit('ffmpeg не нарисовал ведущего')


def mux(pic, out, off=0.0, cut=0.0):
    """off — картинка в файле начинается на столько позже звука (как у телефона 28.12): первые off секунд картинки просто нет."""
    ff(*(['-ss', '%.3f' % off, '-itsoffset', '%.3f' % off] if off else []), '-i', pic, *(['-itsoffset', '%.3f' % cut, '-ss', '%.3f' % cut] if cut else []),
       '-i', os.path.join(D, 'v.wav'), '-map', '0:v', '-map', '1:a', '-c:v', 'copy' if not off else 'libx264', *(['-preset', 'ultrafast', '-crf', '18'] if off else []), '-c:a', 'aac', '-b:a', '160k', out)
