"""Стенд вертикального формата (24.12, задача 83): разные «записи» коротких → весь монтаж сервера → замер готового файла.

Запись стенда: лицо на экране (снимок NASA, общественное достояние — из scikit-image), слова и ритм речи — из настоящей записи 10.12
(n8n/tests/data_2026-12-10.json.gz, сборка rehearse.compose). На отмеченных словах кадр вспыхивает зелёным и звучит сигнал 2,5 кГц — «хлопушка».
По готовому ролику видно: где сигнал, где вспышка и где они должны быть по плану — звук, картинка и титры не разошлись.
Дальше всё как на сервере: vertical.prepare → vertical.auto (то же задание, что шлёт КН3) → ролик.

Запуск: python3 worker/tests/vertical_stand.py            # все записи (≈ 1 ч 20 мин на 2 ядрах)
        python3 worker/tests/vertical_stand.py обычная,горизонтально   # только эти
        KEEP=папка — оставить ролики и планы."""
import gzip
import json
import os
import subprocess
import sys
import tempfile
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
import numpy as np  # noqa: E402

import rehearse as R  # noqa: E402
import vertical as V  # noqa: E402

try:
    import app as A   # перевод HDR в SDR — как на сервере
except Exception:  # noqa — нет fastapi: записи без HDR проверим и так
    A = None

SRA = 48000
GW, GH = 540, 960          # кадр стенда; до размера записи тянет ffmpeg
TMP = os.environ.get('KEEP') or tempfile.mkdtemp(prefix='vstand_')
os.makedirs(TMP, exist_ok=True)


# ---------- слова и сценарий ----------
def base(target_words=110, target_s=70.0, data='data_2026-12-10'):
    with gzip.open(os.path.join(HERE, '..', '..', 'n8n', 'tests', data + '.json.gz'), 'rt', encoding='utf-8') as f:
        d = json.load(f)
    c = R.compose(d['words'], d['script'], target_words=target_words, target_s=target_s, long_id='stand', known=R.said(d['words'], d['script']))
    return [list(w) for w in c['words']], c['script']


def with_retakes(words, n=4, k=4):
    """Сбился n раз: первые k слов фразы, «блядь», пауза — и фраза заново."""
    starts = [i for i in range(1, len(words)) if str(words[i - 1][2])[-1:] in '.!?…' and i + k < len(words)]
    pick = set(starts[1::max(1, len(starts) // n)][:n])
    out, sh = [], 0
    for i, w in enumerate(words):
        if i in pick:
            t0 = words[i][0]
            for x in words[i:i + k]:
                out.append([x[0] + sh, x[1] + sh, x[2]])
            end = words[i + k - 1][1]
            out.append([end + sh + 200, end + sh + 560, 'блядь'])
            sh += end - t0 + 1400
        out.append([w[0] + sh, w[1] + sh, w[2]])
    return out


def after_end(words, text='так всё стоп выключай камеру вроде нормально', gap=1500):
    t, out = words[-1][1] + gap, [list(w) for w in words]
    for x in text.split():
        out.append([t, t + 260, x])
        t += 340
    return out


def cut_middle(words, a=0.40, b=0.62):
    """Пропустил кусок сценария: слов нет, дальше — сразу следующее."""
    i, j = int(len(words) * a), int(len(words) * b)
    d = words[j][0] - words[i][0]
    return [list(w) for w in words[:i]] + [[w[0] - d, w[1] - d, w[2]] for w in words[j:]]


def own_words(words, every=2):
    return [[w[0], w[1], 'слово' + str(i % 7) if i % every else w[2]] for i, w in enumerate(words)]


# ---------- картинка и звук записи ----------
def host_image(face=True, cx=0.5, ey=0.36, fh=0.16):
    im = np.zeros((GH, GW, 3), np.uint8)
    im[:] = (52, 60, 84)
    if not face:
        return im
    from skimage import data
    import cv2
    a = data.astronaut()                      # 512×512: глаза ≈ (224, 112), лицо от лба до подбородка ≈ 135 точек
    k = fh * GH / 135.0
    a = cv2.resize(a, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
    x, y = int(cx * GW - 224 * k), int(ey * GH - 112 * k)
    x0, y0, x1, y1 = max(0, x), max(0, y), min(GW, x + a.shape[1]), min(GH, y + a.shape[0])
    im[y0:y1, x0:x1] = a[y0 - y:y1 - y, x0 - x:x1 - x]
    return im


def pick_marks(words, step_ms=420):
    out, last = [], -1e9
    for w in words:
        if w[0] - last >= step_ms and w[1] - w[0] >= 80:
            out.append(int(w[0]))
            last = w[0]
    return out


def sound(words, marks, dur, gain=1.0):
    n = int(dur * SRA)
    a = np.random.default_rng(1).normal(0, 0.0006, n).astype(np.float32)
    t = np.arange(n, dtype=np.float32) / SRA
    for w in words:
        i, j = int(w[0] / 1000 * SRA), min(n, int(w[1] / 1000 * SRA))
        a[i:j] += 0.09 * np.sin(2 * np.pi * 180 * t[i:j])
    for m in marks:
        i = int(m / 1000 * SRA)
        j = min(n, i + int(0.060 * SRA))
        a[i:j] += 0.45 * np.sin(2 * np.pi * 2500 * t[i:j])
    return np.clip(a * gain, -1, 1)


def record(path, words, marks, dur, face=None, size=(1080, 1920), fps='30', codec='h264', hdr=False, rotated=False, land=False, apac=False,
           audio_late=0.0, gain=1.0):
    im = host_image(**(face or {}))
    fl = (im * 0.25 + np.array([0, 255, 0]) * 0.75).astype(np.uint8)
    if land:                                  # снято горизонтально: тот же человек посреди широкого кадра
        wide = lambda x: np.concatenate([np.repeat(x[:, :1], 583, 1), x, np.repeat(x[:, -1:], 584, 1)], 1)  # noqa: E731
        im, fl = wide(im), wide(fl)
    h, w = im.shape[:2]
    f = eval(fps) if '/' in fps else float(fps)   # noqa: S307 — своя же строка «30000/1001»
    wav = path + '.wav'
    pcm = (sound(words, marks, dur, gain) * 32767).astype('<i2').tobytes()
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 's16le', '-ar', str(SRA), '-ac', '1', '-i', 'pipe:0', wav], input=pcm, check=True)
    W_, H_ = (size[1], size[0]) if land else size
    vf = [f'scale={W_}:{H_}:flags=bilinear']
    if hdr:
        vf.append('zscale=tin=bt709:min=bt709:pin=bt709:rin=full:t=arib-std-b67:p=bt2020:m=bt2020nc:r=tv,format=yuv420p10le')
    else:
        vf.append('format=yuv420p')
    if rotated:
        vf.append('transpose=2')
    enc = ['-c:v', 'libx265', '-preset', 'ultrafast', '-crf', '24', '-tag:v', 'hvc1', '-x265-params', 'log-level=error'] if codec == 'hevc' else \
        ['-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '20']
    if hdr:
        enc += ['-color_primaries', 'bt2020', '-color_trc', 'arib-std-b67', '-colorspace', 'bt2020nc']
    flat = path if not rotated else path + '.flat.mov'
    aud = ['-map', '0:v', '-map', '1:a'] + (['-map', '1:a'] if apac else []) + ['-c:a', 'aac', '-b:a', '192k', '-ac:a:0', '2'] + \
        (['-ac:a:1', '4', '-disposition:a:0', 'default', '-disposition:a:1', '0'] if apac else [])
    p = subprocess.Popen(['ffmpeg', '-y', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{w}x{h}', '-r', fps, '-i', 'pipe:0'] +
                         (['-itsoffset', '%.3f' % audio_late] if audio_late else []) + ['-i', wav] + aud + ['-vf', ','.join(vf)] + enc + ['-f', 'mov', flat], stdin=subprocess.PIPE)
    ib, fb, n = im.tobytes(), fl.tobytes(), int(dur * f)
    on = set()
    for m in marks:
        a = int(np.ceil(m / 1000 * f - 1e-6))
        on.update(range(a, a + max(2, int(round(f / 15)))))
    for i in range(n):
        p.stdin.write(fb if i in on else ib)
    p.stdin.close()
    if p.wait():
        raise RuntimeError('запись стенда не собралась')
    if rotated:
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-display_rotation:v:0', '-90', '-i', flat, '-map', '0', '-c', 'copy', '-tag:v', 'hvc1' if codec == 'hevc' else 'avc1', path], check=True)
        os.remove(flat)
    os.remove(wav)
    if apac:                                  # вторая дорожка — код формата, который ffmpeg не знает
        with open(path, 'rb') as fh_:
            b = fh_.read()
        i = b.rfind(b'stsd')
        b = b[:i] + b[i:].replace(b'mp4a', b'apac').replace(b'esds', b'xxxx')
        with open(path, 'wb') as fh_:
            fh_.write(b)


# ---------- замер готового ролика ----------
def beeps(path):
    r = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-map', '0:a:0', '-ac', '1', '-ar', '16000', '-f', 's16le', '-'], capture_output=True, check=True)
    a = np.frombuffer(r.stdout, '<i2').astype(np.float32) / 32768
    hop, win = 32, 256                        # 2 мс шаг, 16 мс окно: сила 2,5 кГц
    t = np.arange(win) / 16000
    c, s = np.cos(2 * np.pi * 2500 * t) * np.hanning(win), np.sin(2 * np.pi * 2500 * t) * np.hanning(win)
    n = max(0, (len(a) - win) // hop)
    e = np.empty(n, np.float32)
    for i0 in range(0, n, 20000):
        idx = np.arange(i0, min(n, i0 + 20000))[:, None] * hop + np.arange(win)[None, :]
        x = a[idx]
        e[i0:i0 + len(idx)] = np.hypot(x @ c, x @ s)
    if not n:
        return []
    th = max(1e-3, np.percentile(e, 99.5) * 0.35)
    out, last = [], -1e9
    for i in np.flatnonzero(e > th):
        tt = (i * hop + win / 2) / 16000
        if tt - last > 0.10:
            out.append(tt)
        last = tt
    return out


def flashes(path):
    w, h = 108, 192
    r = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-map', '0:v:0', '-vf', f'fps=30,scale={w}:{h}:flags=area', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                       capture_output=True, check=True)
    v = np.frombuffer(r.stdout, np.uint8).reshape(-1, h, w, 3).astype(np.int16)
    g = ((v[..., 1] - v[..., 0] > 45) & (v[..., 1] - v[..., 2] > 45)).mean((1, 2))
    out = [i / 30.0 for i in range(1, len(g)) if g[i] - g[i - 1] > 0.012 and (not i > 1 or g[i - 1] - g[i - 2] <= 0.012)]
    return out, len(v), g


def expected(marks, keep, shift):
    """Где отметка должна быть в готовом ролике: по кускам записи, которые оставил план."""
    out, off = [], 0.0
    for a, b in keep:
        fa, fb = V.frames(a), V.frames(b)
        for m in marks:
            if fa / 30 + 0.02 <= m / 1000 < fb / 30 - 0.09:
                out.append((m, shift + off + m / 1000 - fa / 30))
        off += (fb - fa) / 30.0
    return out


def near(xs, t, d=0.25):
    xs = np.asarray(xs)
    if not len(xs):
        return None
    i = int(np.argmin(np.abs(xs - t)))
    return float(xs[i] - t) if abs(xs[i] - t) <= d else None


def measure(path, plan, res, marks, late=0.0):
    """late — в самой записи звук позже картинки на столько секунд: в ролике должно остаться так же."""
    it = res.get('intro') or {}
    shift = float(it.get('seconds') or 0) if it.get('style') in ('stamp', 'cover') else 0.0
    ex = expected(marks, plan['keep'], shift)
    b, (f, nf, _) = beeps(path), flashes(path)
    rows = [(t, near(b, t), near(f, t - late)) for _, t in ex]
    au = [(t, x) for t, x, _ in rows if x is not None]
    vi = [(t, y) for t, _, y in rows if y is not None]
    med = lambda q: float(np.median(q)) if len(q) else None  # noqa: E731
    cut = lambda q: (med([x for t, x in q[:max(1, len(q) // 4)]]), med([x for t, x in q[-max(1, len(q) // 4):]])) if q else (None, None)  # noqa: E731
    av = [y - x for _, x, y in rows if x is not None and y is not None]
    ln = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-i', path, '-map', '0:a:0', '-af', 'ebur128=peak=true', '-f', 'null', '-'], capture_output=True, text=True).stderr
    lufs = float(ln.rsplit('I:', 1)[1].split('LUFS')[0]) if 'I:' in ln else None
    peak = float(ln.rsplit('Peak:', 1)[1].split('dBFS')[0]) if 'Peak:' in ln else None
    blk = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-i', path, '-vf', 'blackdetect=d=0.05:pix_th=0.08', '-an', '-f', 'null', '-'], capture_output=True, text=True).stderr.count('black_start')
    p = V.probe(path)
    return {'dur': round(p['duration'], 2), 'wh': (p['w'], p['h']), 'frames': nf, 'marks': len(ex), 'heard': len(au), 'seen': len(vi),
            'audio_ms': [None if x is None else round(1000 * x) for x in (med([x for _, x in au]), *cut(au))],
            'video_ms': [None if x is None else round(1000 * x) for x in (med([x for _, x in vi]), *cut(vi))],
            'av_ms': [round(1000 * x) for x in (med(av), min(av), max(av))] if av else None, 'lufs': lufs, 'peak': peak, 'black': blk}


# ---------- записи ----------
def scenarios():
    w, s = base()
    full_w, full_s = base(260, 170.0)
    S = {}

    def add(name, words=w, script=s, lead=0, tail=2.0, rows=True, **rec):
        S[name] = dict(words=[[x[0] + lead, x[1] + lead, x[2]] for x in words], script=script, tail=tail, rows=rows, rec=rec)
    add('обычная')
    add('айфон', codec='hevc', hdr=True, rotated=True, fps='30000/1001', apac=True)
    add('60 кадров', fps='60')
    add('24 кадра', fps='24')
    add('горизонтально', land=True, apac=True)
    add('лицо с краю', face={'cx': 0.24, 'ey': 0.30, 'fh': 0.13})
    add('лицо крупно', face={'cx': 0.5, 'ey': 0.40, 'fh': 0.34})
    add('без лица', face={'face': False})
    add('долгие края', lead=9000, tail=14.0)
    add('обрыв', tail=0.05)
    add('сбивался', words=with_retakes(w))
    add('болтовня в конце', words=after_end(w), tail=1.0)
    add('пропустил сюжет', words=cut_middle(w))
    add('своими словами', words=own_words(w))
    add('без вставок', rows=False)
    add('тихо', gain=0.03)
    add('громко', gain=4.0)
    add('звук позже', audio_late=0.25)
    add('полная', words=full_w, script=full_s)
    part = full_w[int(len(full_w) * .4):int(len(full_w) * .6)]
    add('прочитал дважды', words=again(full_w, full_w), script=full_s)
    add('перечитал середину', words=again(full_w, part), script=full_s)
    return S


def again(words, more, gap=2500):
    """Дочитал — и через паузу ещё раз: весь текст или кусок."""
    d = words[-1][1] + gap - more[0][0]
    return words + [[a + d, b + d, t] for a, b, t in more]


def moved(marks, cuts):
    """Отметки (мс) после сборки записи в порядке сценария (takes.py): где они теперь."""
    out, off = [], 0
    for f0, f1 in cuts:
        out += [m - f0 * 1000 / 30 + off * 1000 / 30 for m in marks if f0 / 30 + 0.02 <= m / 1000 < f1 / 30 - 0.09]
        off += f1 - f0
    return out


def run(name, sc, assets):
    d = os.path.join(TMP, name.replace(' ', '_'))
    os.makedirs(d, exist_ok=True)
    words, script = sc['words'], json.loads(json.dumps(sc['script']))
    marks = pick_marks(words)
    dur = words[-1][1] / 1000 + sc['tail']
    raw = os.path.join(d, 'raw.mov')
    record(raw, words, marks, dur, **sc['rec'])
    t0 = time.time()
    chain = A.sdr_chain(A.probe(raw)) if A else ''
    if sc['rec'].get('hdr') and not chain:
        raise RuntimeError('нет перевода HDR — запускать там, где стоит requirements.txt сервера монтажа')
    prep = V.prepare(raw, os.path.join(d, 'v'), chain)
    late = int(sc['rec'].get('audio_late', 0) * 1000)       # расшифровка слышит звук там, где он в файле
    tr = [{'start': int(w[0]) + late, 'end': int(w[1]) + late, 'text': w[2]} for w in words]
    rows = []
    for i in script.get('inserts') or []:
        k = i.get('kind')
        if sc['rows'] and k in ('source_media', 'wikimedia', 'map', 'screenshot', 'post', 'stock'):
            m = int(i['marker'])
            rows.append({'marker': str(m), 'kind': k, 'status': 'ok', 'path': assets['screen'] if k in ('screenshot', 'post') else assets['video'] if m % 2 else assets['photo']})
    if not sc['rows']:
        script['inserts'] = [i for i in script.get('inserts') or [] if i.get('kind') not in ('quote', 'number', 'callout', 'card')]
    (script.get('v') or {}).pop('ready', None)
    out = os.path.join(d, 'final.mp4')
    job = {'prepared': prep, 'words': tr, 'script': script, 'long_inserts': rows, 'preset': None,
           'flags': {k: True for k in ('fx_v_word_hl', 'fx_v_plates', 'fx_v_transitions', 'fx_v_len_check', 'fx_v_face', 'fx_v_intro')},
           'direction': {'cut_pauses': 'TRUE', 'cut_retakes': 'TRUE', 'fx_script_align': 'TRUE', 'fx_ear': 'FALSE', 'pause_cut_ms': 600, 'pause_keep_ms': 120}}
    os.makedirs(os.path.join(d, 'work'), exist_ok=True)
    res = V.auto(job, os.path.join(d, 'work'), out)
    with open(os.path.join(d, 'work', 'v_plan.json'), encoding='utf-8') as f:
        plan = json.load(f)
    late_marks = [m + late for m in marks]
    if (res.get('takes') or {}).get('cuts'):
        late_marks = moved(late_marks, res['takes']['cuts'])
    m = measure(out, plan, res, late_marks, late / 1000)
    m.update(secs=round(time.time() - t0), face=bool((prep.get('face') or {}).get('found')), cut_s=res.get('cut_s'), retakes=res.get('retakes'), by=res.get('cuts_by'),
             note=res.get('cuts_note'), used=len(res.get('inserts_used') or []), fails=len(res.get('insert_fails') or []), len_ok=res.get('len_ok'),
             trim=res.get('tail_trim'), takes=(res.get('takes') or {}).get('note'), warn=len((res.get('check') or {}).get('warnings') or []), said=' '.join(w[2] for w in plan['words'][-6:]))
    return m


def verdict(m):
    bad = []
    if m['wh'] != (1080, 1920):
        bad.append(f"размер {m['wh']}")
    if m['heard'] < 0.9 * m['marks']:
        bad.append(f"сигналов слышно {m['heard']} из {m['marks']}")
    for k, nm in (('audio_ms', 'звук'), ('video_ms', 'картинка')):
        v = m[k]
        if v[0] is None:
            bad.append(nm + ': отметок не нашлось')
        elif max(abs(x) for x in v) > 50 or abs(v[2] - v[1]) > 20:        # вспышка в записи начинается на кадре после отметки: +17 мс в среднем
            bad.append(f'{nm} ушла от плана: середина {v[0]}, начало {v[1]}, конец {v[2]} мс')
    if m['av_ms'] and abs(m['av_ms'][0]) > 50:
        bad.append(f"звук и картинка врозь: {m['av_ms'][0]} мс")
    if m['lufs'] is None or abs(m['lufs'] + 14) > 1.2:
        bad.append(f"громкость {m['lufs']}")
    if m['peak'] is None or m['peak'] > -0.9:
        bad.append(f"пик {m['peak']}")
    if m['black']:
        bad.append(f"чёрных мест {m['black']}")
    return bad


def main():
    only = [x.strip() for x in (sys.argv[1] if len(sys.argv) > 1 else '').split(',') if x.strip()]
    S = scenarios()
    assets = V.sample_assets(os.path.join(TMP, '_src'), seconds=2.0)
    fails = 0
    for name, sc in S.items():
        if only and name not in only:
            continue
        try:
            m = run(name, sc, assets)
            bad = verdict(m)
        except Exception as e:  # noqa — упавшая запись — это и есть находка
            m, bad = None, ['УПАЛО: ' + str(e)[-400:].replace('\n', ' ')]
            if not isinstance(e, V.VerticalError):
                traceback.print_exc()
        fails += bool(bad)
        print(('ОК  ' if not bad else 'ОШИБКА ') + name + (': ' + '; '.join(bad) if bad else ''), flush=True)
        if m:
            print('     ', json.dumps(m, ensure_ascii=False), flush=True)
    print('ИТОГ:', 'всё хорошо' if not fails else f'записей с ошибкой: {fails}', '| папка', TMP)
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
