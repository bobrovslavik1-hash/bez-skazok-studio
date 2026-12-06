"""Проверка «ноутбук + телефон» (06.12): синтетика без сети.
1) «речь» (пачки шума с паузами) + хлопок пишутся двумя «устройствами»: телефон начат на 7,3 с позже, его часы спешат
   на 120 ppm, другой микрофон (другая громкость, свой шум, фильтр); в обе картинки в одни и те же реальные моменты
   вшита белая вспышка;
2) sync() находит сдвиг (±5 мс) и дрейф (±40 ppm), align_cmd() делает phone.mp4 во времени ноутбука —
   вспышки совпадают с ноутбуком до кадра;
3) роли файлов: 886×1920 — телефон, 1920×1080 — ноутбук;
4) тишина в одной записи — sync() честно говорит «не совпало»;
5) plan(): «смотрим на телефон» → крупный план, «возвращаемся к ноутбуку» → назад; наезд справа — телефон слева;
6) graph(): фильтры собираются и ffmpeg их выполняет (кусок 12 с).
Запуск: python3 worker/tests/multicam_test.py"""
import json, os, subprocess, sys, tempfile, time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import multicam as mc  # noqa: E402

SR = 48000
TMP = os.environ.get('MC_TMP') or tempfile.mkdtemp(prefix='mc_')   # MC_TMP — папка с готовой синтетикой (быстрее)
os.makedirs(TMP, exist_ok=True)
rng = np.random.default_rng(7)


def speech(dur, sr=SR):
    """Реальное время → «речь»: пачки полосового шума с паузами, хлопок на 3-й секунде."""
    x = np.zeros(int(dur * sr), np.float32)
    t = 4.0
    while t < dur - 1:
        d = rng.uniform(0.08, 0.5)
        n = int(d * sr)
        burst = rng.standard_normal(n).astype(np.float32)
        burst = np.convolve(burst, np.ones(6) / 6, 'same')
        env = np.sin(np.linspace(0, np.pi, n)) ** 0.5
        i = int(t * sr)
        x[i:i + n] += 0.3 * burst * env * rng.uniform(0.4, 1.0)
        t += d + (rng.uniform(0.05, 0.25) if rng.random() < 0.8 else rng.uniform(0.6, 1.5))
    i = int(3.0 * sr)
    x[i:i + 400] += np.exp(-np.arange(400) / 60.0).astype(np.float32) * 0.9 * np.sign(rng.standard_normal(400)).astype(np.float32)
    return x


def write_wav(path, x, sr=SR):
    import wave
    y = np.clip(x, -1, 1)
    with wave.open(path, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((y * 32000).astype('<i2').tobytes())


def video(path, size, dur, flashes, wav, color='testsrc2'):
    en = '+'.join("between(n,%d,%d)" % (int(round(f * 30)), int(round(f * 30)) + 2) for f in flashes)  # три кадра по номеру
    cmd = ['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', '%s=s=%s:r=30:d=%.3f' % (color, size, dur), '-i', wav,
           '-vf', "drawbox=x=0:y=0:w=iw:h=ih:color=white:t=fill:enable='%s'" % en,
           '-c:v', 'libx264', '-preset', 'ultrafast', '-g', '30', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '96k', '-shortest', path]
    subprocess.run(cmd, check=True, timeout=600)


def lum_peaks(path, w=32, h=18):
    r = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-vf', 'scale=%d:%d,format=gray' % (w, h), '-f', 'rawvideo', '-'],
                       capture_output=True, timeout=600).stdout
    a = np.frombuffer(r, np.uint8).reshape(-1, h, w).mean((1, 2))
    return [i / 30.0 for i in np.nonzero(a > 235)[0]]


def main():
    t_all = time.time()
    DUR, OFF, PPM = 330.0, 7.3, 120.0
    real = speech(DUR + 10)
    # ноутбук: реальное время = его время
    lap = real[:int(DUR * SR)] + 0.004 * rng.standard_normal(int(DUR * SR)).astype(np.float32)
    # телефон: t_ноутбука = (t_тел + OFF)·(1 + PPM·1e−6) → t_тел = t_ноутбука / (1 + PPM·1e−6) − OFF
    PDUR = 300.0
    tp = np.arange(int(PDUR * SR)) / float(SR)
    tl = (tp + OFF) * (1 + PPM * 1e-6)
    ph = np.interp(tl, np.arange(len(real)) / float(SR), real).astype(np.float32)
    ph = np.convolve(ph, [0.5, 0.3, 0.2], 'same').astype(np.float32) * 0.6 + 0.01 * rng.standard_normal(len(ph)).astype(np.float32)
    write_wav(os.path.join(TMP, 'lap.wav'), lap)
    write_wav(os.path.join(TMP, 'ph.wav'), ph)
    flashes_l = [60.0, 200.0, 290.0]
    flashes_p = [round((f / (1 + PPM * 1e-6) - OFF) * 30) / 30.0 for f in flashes_l]
    lapv, phv = os.path.join(TMP, 'lap.mp4'), os.path.join(TMP, 'ph.mp4')
    if not (os.path.isfile(lapv) and os.path.isfile(phv)):
        video(lapv, '1920x1080', DUR, flashes_l, os.path.join(TMP, 'lap.wav'))
        video(phv, '886x1920', PDUR, flashes_p, os.path.join(TMP, 'ph.wav'), color='testsrc')
    print('синтетика: %.0f с' % (time.time() - t_all))

    # 3) роли
    infos = [{'id': 'a', 'info': mc.ffprobe(lapv)}, {'id': 'b', 'info': mc.ffprobe(phv)}]
    r = mc.roles(infos)
    assert r['laptop']['id'] == 'a' and r['phone']['id'] == 'b', r
    print('роли: ok')

    # 2) совмещение
    t0 = time.time()
    s = mc.sync(lapv, phv)
    print('sync за %.1f с:' % (time.time() - t0), json.dumps(s, ensure_ascii=False))
    assert s['ok'], s
    want_off = OFF * (1 + PPM * 1e-6)  # в нашей формуле offset умножается на (1+ppm)
    assert abs(s['offset'] * (1 + s['ppm'] * 1e-6) - want_off) < 0.005, (s['offset'], want_off)
    assert abs(s['ppm'] - PPM) < 40, s['ppm']
    out = os.path.join(TMP, 'phone.mp4')
    t0 = time.time()
    subprocess.run(mc.align_cmd(phv, out, s['offset'], s['ppm'], DUR), check=True, timeout=900)
    print('выровненная копия за %.1f с' % (time.time() - t0))
    pi = mc.ffprobe(out)
    assert pi['height'] == mc.PH_H and abs(pi['duration'] - DUR) < 0.2, pi
    pk = lum_peaks(out)
    print('вспышки на ноутбуке:', flashes_l, '→ в выровненном телефоне:', pk)
    for f in flashes_l:   # начало вспышки — до кадра
        assert any(abs(p - f) <= 1.01 / 30 for p in pk), (f, pk)
    act = mc.activity(out)
    assert len(act['act']) >= DUR - 2, len(act['act'])
    print('активность: %d с, ok' % len(act['act']))

    # 4) тишина
    sil = os.path.join(TMP, 'sil.mp4')
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=s=886x1920:r=30:d=60', '-f', 'lavfi', '-i',
                    'anoisesrc=d=60:c=white:a=0.02', '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', '-shortest', sil],
                   check=True, timeout=300)
    s2 = mc.sync(lapv, sil)
    assert not s2['ok'], s2
    print('чужая запись: не совпало — ok (%s)' % s2.get('why'))

    # 5) план
    m = {'ok': True, 'avail': [OFF, OFF + PDUR], 'act': [0.0] * 340, 'top': [0.0] * 340, 'lum': [0.5] * 340}
    for i in list(range(40, 60)) + list(range(100, 104)):
        m['act'][i] = 0.08
    words = [[42000, 42400, 'Смотрим'], [42400, 42600, 'на'], [42600, 43000, 'телефон.'],
             [52000, 52500, 'Возвращаемся'], [52500, 52700, 'к'], [52700, 53200, 'ноутбуку.']]
    lay = mc.plan(m, words, 300.0, 3.6, lambda t: t, zs=[(120.0, 140.0, 1.5, 0.8, 0.5, 0.6)])
    print('план:', json.dumps(lay, ensure_ascii=False))
    f = lay['focus'][0]
    assert 39.4 <= f[0] <= 41.8 and 50 <= f[1] <= 52.3 and f[2] == 'word', f
    assert lay['side'] and lay['side'][0][0] < 41.75, lay['side']
    assert any(sd == 'left' for a, b, sd in lay['side'] if a <= 125 <= b), lay['side']   # наезд справа → телефон слева
    assert all(a >= 3.6 for a, *_ in lay['side'] + lay['focus'])
    print('план: ok')

    # 6) граф для куска 36–48 с (въезд крупного плана посередине)
    fl = ["[0:v]fps=30,trim=start=36:end=48,setpts=PTS-STARTPTS+36/TB,format=yuv420p[base]",
          "[1:v]fps=30,trim=start=36:end=48,setpts=PTS-STARTPTS+36/TB,format=yuv420p[ph]"]
    lab = mc.graph(fl, lay, 'base', 'ph', 36.0, 48.0)
    fl.append('[%s]setpts=PTS-STARTPTS[gout]' % lab)
    lab = 'gout'
    gout = os.path.join(TMP, 'g.mp4')
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', lapv, '-i', out, '-filter_complex', ';'.join(fl), '-map', '[%s]' % lab,
                    '-c:v', 'libx264', '-preset', 'ultrafast', gout], check=True, timeout=300)
    gi = mc.ffprobe(gout)
    assert gi['width'] == 1920 and abs(gi['duration'] - 12.0) < 0.2, gi
    for t, nm in ((38.0, 'side'), (46.0, 'focus')):
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-ss', '%.2f' % (t - 36), '-i', gout, '-frames:v', '1',
                        os.path.join(TMP, 'g_%s.png' % nm)], check=True)
    print('граф: ok, кадры', os.path.join(TMP, 'g_side.png'), os.path.join(TMP, 'g_focus.png'))
    print('ВСЁ OK за %.0f с' % (time.time() - t_all))


if __name__ == '__main__':
    main()
