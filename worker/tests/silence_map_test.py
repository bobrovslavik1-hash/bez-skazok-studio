"""Карта тишины по звуку (14.12, задача 46): silence_map на синтетическом «голосе» с паузами.
Запись: шум комнаты (−55 дБ) всё время; «речь» 2 с — пауза 1,2 с — «речь» 0,6 с — пауза 0,25 с (короткая, не считается)
— «речь» 2 с — пауза 0,8 с со щелчком 40 мс посередине (не рвёт тишину) — «речь» 1,5 с. Через mp3 16 кГц, как /audio.
Проверяем: найдены ровно две паузы (1,2 с и 0,8 с) с точностью ±80 мс, внутри речи тишины нет, уровни разумные;
то же при громком шуме (−40 дБ). Запуск: python3 worker/tests/silence_map_test.py (нужен ffmpeg)."""
import os, subprocess, sys, tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ.setdefault('MEDIA_DIR', tempfile.mkdtemp())
import app  # noqa: E402

SR = 16000
ok = True


def check(name, cond, extra=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
    ok = ok and bool(cond)


def voice(sec, amp, rng):
    t = np.arange(int(sec * SR)) / SR
    f0 = 125 + 20 * np.sin(2 * np.pi * 0.7 * t)
    ph = 2 * np.pi * np.cumsum(f0) / SR
    x = sum(np.sin(k * ph) / k for k in range(1, 8))
    env = 0.35 + 0.65 * np.abs(np.sin(2 * np.pi * 3.5 * t))   # слоги, без провалов до тишины
    return amp * env * x / 3 + 0.002 * rng.standard_normal(len(t))


def build(noise_db, rng):
    parts, marks, t = [], [], 0.0
    def add(sig):
        nonlocal t
        parts.append(sig)
        t += len(sig) / SR
    def pause(sec, click=False):
        z = np.zeros(int(sec * SR))
        if click:
            m = len(z) // 2
            z[m:m + int(0.04 * SR)] = 0.3 * rng.standard_normal(int(0.04 * SR))
        marks.append((t * 1000, (t + sec) * 1000))
        add(z)
    add(voice(2.0, 0.25, rng)); pause(1.2); add(voice(0.6, 0.25, rng)); pause(0.25)
    add(voice(2.0, 0.25, rng)); pause(0.8, click=True); add(voice(1.5, 0.25, rng))
    x = np.concatenate(parts)
    x = x + (10 ** (noise_db / 20)) * rng.standard_normal(len(x))
    return np.clip(x, -1, 1), [marks[0], marks[2]]


for noise_db in (-55, -40):
    rng = np.random.default_rng(7)
    x, want = build(noise_db, rng)
    d = tempfile.mkdtemp()
    wav, mp3 = os.path.join(d, 'a.wav'), os.path.join(d, 'audio.mp3')
    (x * 32767).astype(np.int16).tofile(wav + '.raw')
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 's16le', '-ar', str(SR), '-ac', '1', '-i', wav + '.raw',
                    '-ac', '1', '-ar', '16000', '-b:a', '48k', mp3], check=True)
    sil, lv = app.silence_map(mp3)
    check('шум %d дБ: карта построена' % noise_db, sil is not None, lv)
    inner = [s for s in (sil or []) if s[0] > 100 and s[1] < len(x) / SR * 1000 - 100]   # без краёв файла
    check('шум %d дБ: две паузы (короткая 0,25 с не считается)' % noise_db, len(inner) == 2, inner)
    for (a, b), (wa, wb) in zip(inner, want):
        check('шум %d дБ: пауза %.1f–%.1f с найдена точно' % (noise_db, wa / 1000, wb / 1000),
              abs(a - wa) <= 80 and abs(b - wb) <= 80, (a, b))
    check('шум %d дБ: порог между шумом и речью' % noise_db, lv and lv['noise_db'] < lv['thr_db'] < lv['speech_db'], lv)

print('итог:', 'ок' if ok else 'ЕСТЬ ОШИБКИ')
sys.exit(0 if ok else 1)
