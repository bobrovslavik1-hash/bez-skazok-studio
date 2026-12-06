# -*- coding: utf-8 -*-
"""06.12 NODA: ключи и токены на записи экрана ноутбука — найти и замазать (решение Алекса 06.12).

Как (бесплатно, процессор):
1) по маленьким кадрам раз в секунду — где и когда экран меняется;
2) текст читаем (Tesseract) только там, где что-то поменялось: первый кадр целиком, дальше — прямоугольник изменений;
3) в словах ищем похожее на ключи: sk-…, ghp_…, AIza…, xox…-, токен бота 123456:ABC…, JWT eyJ….eyJ…, AKIA…, EAA…
   (Facebook), «Bearer …», и просто длинные строки из букв и цифр вперемешку (≥ 28 знаков, высокая «случайность»);
4) найденное держим замазанным, пока это место экрана не поменяется (± 1 с запаса);
5) в монтаже — мозаика поверх записи ноутбука до наезда (наезд не «раскрывает» ключ).
Запись телефона не трогаем (правило Алекса). Номера рекламных кабинетов (act_123…) ключами не считаются — их показываем."""
import math
import os
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor

import numpy as np

PATTERNS = [
    ('openai', re.compile(r'sk-(?:proj-|ant-|svcacct-)?[A-Za-z0-9_\-]{20,}')),
    ('github', re.compile(r'gh[pousr]_[A-Za-z0-9]{30,}')),
    ('google', re.compile(r'AIza[0-9A-Za-z_\-]{30,}')),
    ('slack', re.compile(r'xox[abprs]-[A-Za-z0-9\-]{10,}')),
    ('telegram', re.compile(r'\d{8,10}:[A-Za-z0-9_\-]{30,}')),
    ('jwt', re.compile(r'eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}')),
    ('aws', re.compile(r'AKIA[0-9A-Z]{16}')),
    ('stripe', re.compile(r'(?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9]{16,}')),
    ('facebook', re.compile(r'EAA[A-Za-z0-9]{40,}')),
    ('n8n', re.compile(r'n8n_api_[A-Za-z0-9]{20,}')),
]
SAFE = re.compile(r'^(act_\d+|https?://\S+|\d+)$')   # номера кабинетов, ссылки, просто числа — не ключи


def entropy(s):
    if not s:
        return 0.0
    _, c = np.unique(list(s), return_counts=True)
    p = c / float(len(s))
    return float(-(p * np.log2(p)).sum())


def looks_secret(word, generic=True):
    """Вернёт вид ключа или None. generic=False — только ключи с известным началом (для склеенных слов)."""
    w = word.strip('.,;:"\'()[]{}<>')
    if '=' in w and len(w.split('=', 1)[1]) >= 16:   # NAME=значение — проверяем значение
        w = w.split('=', 1)[1]
    if len(w) < 16 or SAFE.match(w):
        return None
    for name, rx in PATTERNS:
        if rx.search(w):
            return name
    if w.lower().startswith('bearer'):
        return 'bearer'
    core = re.sub(r'[^A-Za-z0-9]', '', w)
    if generic and len(core) >= 28 and re.search(r'[A-Z]', core) and re.search(r'[a-z]', core) and re.search(r'\d', core) \
            and entropy(core) >= 4.0 and not re.search(r'[а-яА-Я]', w):
        return 'generic'
    return None


def gray(raw, fps, w, h, timeout=3600):
    cmd = ['ffmpeg', '-v', 'error', '-i', raw, '-vf', 'fps=%g,scale=%d:%d,format=gray' % (fps, w, h), '-f', 'rawvideo', '-']
    a = np.frombuffer(subprocess.run(cmd, capture_output=True, timeout=timeout).stdout, np.uint8)
    k = len(a) // (w * h)
    return a[:k * w * h].reshape(k, h, w)


def pick_frames(fr, min_change=0.012, every=30, cap=400):
    """Какие секунды читать и где: [(секунда, (x0, y0, x1, y1) в долях кадра)]. Первый кадр — целиком."""
    out = [(0, (0.0, 0.0, 1.0, 1.0))]
    ref = fr[0].astype(np.int16)
    h, w = fr.shape[1:]
    last = 0
    for i in range(1, len(fr)):
        d = np.abs(fr[i].astype(np.int16) - ref) > 18
        frac = d.mean()
        if frac >= min_change or i - last >= every:
            if frac > 0:
                ys, xs = np.nonzero(d)
                box = (xs.min() / w, ys.min() / h, (xs.max() + 1) / w, (ys.max() + 1) / h) if len(xs) else (0, 0, 1, 1)
            else:
                box = None
            if box and (box[2] - box[0]) * (box[3] - box[1]) > 0.6:
                box = (0.0, 0.0, 1.0, 1.0)
            if box:
                out.append((i, box))
            ref, last = fr[i].astype(np.int16), i
        if len(out) >= cap:
            break
    return out


def prep(png):
    """Картинку — под Tesseract: серая, светлый фон (тёмную тему инвертируем), увеличение ×2. Вернёт множитель."""
    try:
        from PIL import Image, ImageOps
    except Exception:  # noqa
        return 1.0
    im = Image.open(png).convert('L')
    if np.asarray(im).mean() < 110:
        im = ImageOps.invert(im)
    k = 2.0 if im.width * im.height <= 2200 * 1300 else 1.0
    if k != 1.0:
        im = im.resize((int(im.width * k), int(im.height * k)), Image.LANCZOS)
    im.save(png)
    return k


def ocr_words(png, timeout=60, psm=3):
    """Tesseract → [(слово, x, y, w, h)] в точках картинки."""
    env = dict(os.environ, OMP_THREAD_LIMIT='1')
    r = subprocess.run(['tesseract', png, 'stdout', '--psm', str(psm), '-l', 'eng', 'tsv'], capture_output=True, text=True,
                       timeout=timeout, env=env)
    out = []
    for line in (r.stdout or '').splitlines()[1:]:
        p = line.split('\t')
        if len(p) >= 12 and p[11].strip():
            try:
                out.append((p[11].strip(), int(p[6]), int(p[7]), int(p[8]), int(p[9]), (p[2], p[3], p[4])))
            except ValueError:
                continue
    return out


def find_in_words(words):
    """Ключи в словах одной картинки. Tesseract иногда рвёт длинный ключ на куски («sk-proj» + «-Q7v…») — соседние слова строки
    без настоящего пробела между ними склеиваем и проверяем вместе. Вернёт [(вид, x, y, w, h)]."""
    lines = {}
    for wd in words:
        if re.search(r'[A-Za-z0-9]', wd[0]):   # «|» и прочий мусор распознавания — не слово (у него рамка на всю высоту)
            lines.setdefault(wd[5], []).append(wd)
    found = []
    for ln in lines.values():
        ln.sort(key=lambda z: z[1])
        i = 0
        while i < len(ln):
            j = i
            while j + 1 < len(ln) and ln[j + 1][1] - (ln[j][1] + ln[j][3]) < 0.7 * max(ln[j][4], ln[j + 1][4]):
                j += 1
            group = ln[i:j + 1]
            txt = ''.join(g[0] for g in group)
            # склейка — только ключи с известным началом (sk-, ghp_, AIza…) или NAME=значение; «случайная строка» — по одному слову
            kind = looks_secret(txt, generic=len(group) == 1)
            if not kind:   # склейка могла испортить — каждое слово отдельно
                for g in group:
                    k_ = looks_secret(g[0])
                    if k_:
                        found.append((k_, g[1], g[2], g[3], g[4]))
            else:
                x0, y0 = min(g[1] for g in group), min(g[2] for g in group)
                x1, y1 = max(g[1] + g[3] for g in group), max(g[2] + g[4] for g in group)
                found.append((kind, x0, y0, x1 - x0, y1 - y0))
            i = j + 1
    return found


def _dims(raw):
    r = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height', '-of', 'csv=p=0', raw],
                       capture_output=True, text=True, timeout=60)
    w, h = [int(x) for x in r.stdout.strip().split(',')[:2]]
    return w, h


def scan(raw, W=1920, H=1080, workers=2, log=print):
    """Найти ключи на записи. Вернёт {'frames': сколько прочитано, 'hits': [{'t0', 't1', 'box': [x, y, w, h] в точках кадра
    ролика W×H (запись вписана в кадр, как в монтаже), 'kind'}]}."""
    rw, rh = _dims(raw)
    fs = min(W / float(rw), H / float(rh))   # запись вписана в кадр ролика (как в монтаже)
    ox, oy = (W - rw * fs) / 2.0, (H - rh * fs) / 2.0
    lw, lh = 192, 108
    fr = gray(raw, 1, lw, lh)
    if len(fr) < 2:
        return {'frames': 0, 'hits': []}
    picks = pick_frames(fr)
    tmp = tempfile.mkdtemp(prefix='kg_')

    def one(item):
        sec, box = item
        x0, y0 = int(box[0] * rw) - 40, int(box[1] * rh) - 30          # в точках записи
        x1, y1 = int(math.ceil(box[2] * rw)) + 40, int(math.ceil(box[3] * rh)) + 30
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(rw, x1), min(rh, y1)
        if x1 - x0 < 40 or y1 - y0 < 16:
            return []
        png = os.path.join(tmp, 'f%05d.png' % sec)
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-ss', '%.2f' % (sec + 0.2), '-i', raw, '-frames:v', '1',
                        '-vf', 'crop=%d:%d:%d:%d' % (x1 - x0, y1 - y0, x0, y0), png], timeout=60)
        if not os.path.isfile(png):
            return []
        found = []
        try:
            k = prep(png)   # тёмная тема (терминал, VS Code) — инвертируем; мелкий текст — ×2
            full = box == (0.0, 0.0, 1.0, 1.0)
            for kind, x, y, w, h in find_in_words(ocr_words(png, psm=3 if full else 6)):
                if kind:   # в точки кадра ролика
                    x, y, w, h = x / k, y / k, w / k, h / k
                    found.append({'sec': sec, 'box': [ox + (x0 + x) * fs, oy + (y0 + y) * fs, w * fs, h * fs], 'kind': kind})
        finally:
            os.remove(png)
        return found

    hits = []
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        for got in ex.map(one, picks):
            hits += got
    try:
        os.rmdir(tmp)
    except OSError:
        pass
    # сколько держать: пока это место экрана не поменяется (по маленьким кадрам), ± 1 с
    out = []
    for hit in hits:
        x, y, w, h = hit['box']
        nx, ny, nw, nh = (x - ox) / fs / rw, (y - oy) / fs / rh, w / fs / rw, h / fs / rh   # доли кадра записи
        bx0, by0 = max(0, int(nx * lw) - 1), max(0, int(ny * lh) - 1)
        bx1, by1 = min(lw, int(math.ceil((nx + nw) * lw)) + 1), min(lh, int(math.ceil((ny + nh) * lh)) + 1)
        reg = fr[:, by0:by1, bx0:bx1].astype(np.int16)
        s = hit['sec']
        a = s
        while a > 0 and (np.abs(reg[a - 1] - reg[s]) > 18).mean() < 0.15:
            a -= 1
        b = s
        while b + 1 < len(reg) and (np.abs(reg[b + 1] - reg[s]) > 18).mean() < 0.15:
            b += 1
        pad = 10
        out.append({'t0': max(0.0, a - 1.0), 't1': b + 2.0, 'box': [int(max(0, x - pad)), int(max(0, y - pad)), int(w + 2 * pad), int(h + 2 * pad)],
                    'kind': hit['kind']})
    # одинаковые места подряд — одним куском
    out.sort(key=lambda z: (z['box'][0] // 40, z['box'][1] // 40, z['t0']))
    merged = []
    for z in out:
        m = merged[-1] if merged else None
        if m and abs(m['box'][0] - z['box'][0]) < 40 and abs(m['box'][1] - z['box'][1]) < 40 and z['t0'] <= m['t1'] + 0.5:
            m['t1'] = max(m['t1'], z['t1'])
            m['box'] = [min(m['box'][0], z['box'][0]), min(m['box'][1], z['box'][1]),
                        max(m['box'][0] + m['box'][2], z['box'][0] + z['box'][2]) - min(m['box'][0], z['box'][0]),
                        max(m['box'][1] + m['box'][3], z['box'][1] + z['box'][3]) - min(m['box'][1], z['box'][1])]
        else:
            merged.append(dict(z))
    log('ключи на записи: прочитано кадров %d, найдено мест %d' % (len(picks), len(merged)))
    return {'frames': len(picks), 'hits': sorted(merged, key=lambda z: z['t0'])}


def to_out(hits, keep, raw_to_out_fn):
    """Время записи → время ролика: каждый кусок записи (a, b, скорость) переводится отдельно."""
    res = []
    for z in hits:
        for k in keep:
            a, b = float(k[0]), float(k[1])
            s, e = max(a, z['t0']), min(b, z['t1'])
            if e - s <= 0.02:
                continue
            o0, o1 = raw_to_out_fn(s), raw_to_out_fn(e)
            if o0 is None or o1 is None:
                continue
            res.append({'a': round(o0, 3), 'b': round(o1, 3), 'box': z['box'], 'kind': z['kind']})
    return res


def graph(fl, spans, cur, T0, T1, W=1920, H=1080, pre='kg'):
    """Мозаика поверх записи ноутбука. Время в fl — от начала куска (T0), spans — во времени ролика."""
    sp = [s for s in spans if s['b'] > T0 - 0.1 and s['a'] < T1 + 0.1]
    for i, s in enumerate(sp):
        x, y, w, h = [int(v) for v in s['box']]
        x, y = max(0, min(W - 8, x)), max(0, min(H - 8, y))
        w, h = max(8, min(W - x, w)), max(8, min(H - y, h))
        w, h = w - w % 2, h - h % 2
        bw, bh = max(2, w // 14), max(2, h // 14)
        fl.append('[%s]split=2[%sa%d][%sb%d]' % (cur, pre, i, pre, i))
        fl.append('[%sb%d]crop=%d:%d:%d:%d,scale=%d:%d,scale=%d:%d:flags=neighbor[%sm%d]' % (pre, i, w, h, x, y, bw, bh, w, h, pre, i))
        fl.append("[%sa%d][%sm%d]overlay=x=%d:y=%d:enable='between(t,%.3f,%.3f)'[%so%d]"
                  % (pre, i, pre, i, x, y, max(0.0, s['a'] - T0), s['b'] - T0, pre, i))
        cur = '%so%d' % (pre, i)
    return cur
