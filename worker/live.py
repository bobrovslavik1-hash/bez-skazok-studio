"""Живое видео для вставок (23.12, задача 76, переключатель fx_live_video «Живое видео по сюжетам»).

Раньше видео бралось только из того поста, по которому написан факт, и всегда первые 5–12 секунд. Здесь — три дела сервера монтажа:
  grab  — скачать ролик поста целиком (прямой файл с превью Telegram, не вышло — yt-dlp по ссылке на пост);
  scan  — понять, из каких кусков он состоит (склейки, чёрные кадры, стоп-кадр, движение), и отдать кадры на просмотр Claude;
  cut   — вырезать выбранный кусок: без звука (видео идёт под голос ведущего), в размер вставки.
Что искать и какой кусок взять, решает Студия (studio/app/livevideo.py). Здесь нет сети к Claude и нет базы.

Анализ — на маленькой серой копии 64×36, 4 кадра в секунду: минута видео — доли секунды процессора, память — единицы мегабайт."""
import base64
import os
import re
import subprocess

import numpy as np

VERSION = 'lv1'
GW, GH, GFPS = 64, 36, 4
MAX_S = 180              # длиннее не смотрим: дальше редко бывает лучше, а качать и разбирать дольше
MIN_SCENE = 0.75         # куски короче — склеиваем с соседом (вспышка, дрожь камеры)
CUT_ABS, CUT_HIST = 16.0, 0.38
VIDEO_RE = re.compile(r'\.(mp4|webm|mov|m4v)(\?|$)', re.I)


class LiveError(RuntimeError):
    """Понятная причина, почему ролик не подошёл."""


# ---------- скачать ----------
def grab(folder, name, media_url, post_url, fetch, sh, safe, max_mb=60, max_s=MAX_S):
    """Ролик поста → файл folder/name.mp4 (как есть, без пережатия). fetch, sh, safe — помощники сервера монтажа (app.py)."""
    out, why = os.path.join(folder, name + '.mp4'), []
    if os.path.isfile(out) and os.path.getsize(out) > 1000:
        return out
    if media_url and VIDEO_RE.search(media_url):
        try:
            fetch(safe(media_url), out, max_mb)
            return out
        except Exception as e:  # noqa — адрес с токеном протух или файл велик: пробуем страницу поста
            why.append('файл: ' + str(e)[:120])
    if post_url:
        base = name + '_dl'
        try:
            sh(['yt-dlp', '--no-playlist', '--max-filesize', '%dM' % max_mb, '--socket-timeout', '20', '-f', 'bv*[height<=1080]+ba/b[height<=1080]/b',
                '--download-sections', '*0-%d' % int(max_s), '-o', os.path.join(folder, base + '.%(ext)s'), safe(post_url)], 90)
            got = sorted(f for f in os.listdir(folder) if f.startswith(base) and not f.endswith('.part'))
            if got:
                os.replace(os.path.join(folder, got[0]), out)
                return out
            why.append('в посте нет видео, которое отдаёт Telegram')
        except Exception as e:  # noqa
            why.append('пост: ' + str(e)[-160:])
        finally:
            for f in os.listdir(folder):
                if f.startswith(base):
                    os.remove(os.path.join(folder, f))
    raise LiveError('; '.join(why) or 'нечего скачивать')


# ---------- разобрать ----------
def gray(path, max_s=MAX_S):
    """Серая копия 64×36, GFPS кадров в секунду: массив [кадр, строка, столбец]."""
    p = subprocess.run(['ffmpeg', '-v', 'error', '-t', '%.2f' % max_s, '-i', path, '-an', '-vf', 'fps=%d,scale=%d:%d:flags=area,format=gray' % (GFPS, GW, GH),
                        '-f', 'rawvideo', 'pipe:1'], capture_output=True, timeout=180)
    n = len(p.stdout) // (GW * GH)
    if p.returncode and not n:
        raise LiveError('видео не читается: ' + p.stderr.decode('utf-8', 'replace').strip()[-160:])
    return np.frombuffer(p.stdout[:n * GW * GH], np.uint8).reshape(n, GH, GW)


def _hist(f):
    h = np.bincount(f.ravel() >> 4, minlength=16).astype(np.float32)
    return h / h.sum()


def scenes(g):
    """Куски между склейками: [{a, b (секунды), motion, light, dark, flat, still}]. motion — среднее движение внутри куска."""
    n = len(g)
    if not n:
        return []
    f = g.astype(np.int16)
    d = np.zeros(n, np.float32)
    if n > 1:
        d[1:] = np.abs(f[1:] - f[:-1]).mean(axis=(1, 2))
    hs = [_hist(x) for x in g]
    hd = np.array([0.0] + [float(np.abs(hs[i] - hs[i - 1]).sum()) / 2 for i in range(1, n)], np.float32)
    med = float(np.median(d[1:])) if n > 1 else 0.0
    # склейка — резкий скачок и по яркости точек, и по гистограмме: дрожащая камера даёт только первое, вспышка — короткий кусок
    cuts = [i for i in range(1, n) if d[i] > max(CUT_ABS, 3.5 * med) and (hd[i] > CUT_HIST or d[i] > 45)]
    edges, last = [0], 0
    for c in cuts:
        if (c - last) / GFPS >= MIN_SCENE:
            edges.append(c)
            last = c
    if (n - edges[-1]) / GFPS < MIN_SCENE and len(edges) > 1:
        edges.pop()
    out = []
    for i, a in enumerate(edges):
        b = edges[i + 1] if i + 1 < len(edges) else n
        part = g[a:b]
        mv = float(np.median(d[a + 1:b])) if b - a > 1 else 0.0
        light, spread = float(part.mean()), float(part.reshape(len(part), -1).std(axis=1).mean())
        out.append({'a': round(a / GFPS, 2), 'b': round(b / GFPS, 2), 'motion': round(mv, 2), 'light': round(light, 1),
                    'dark': light < 16 and spread < 12, 'flat': spread < 5, 'still': mv < 0.25})
    return out


def dhash(frame):
    """Отпечаток кадра (64 бита): одинаковая картинка в другом сжатии или размере — почти тот же отпечаток."""
    ys = np.linspace(0, GH, 9).astype(int)
    xs = np.linspace(0, GW, 10).astype(int)
    f = frame.astype(np.float32)
    s = np.array([[f[ys[r]:ys[r + 1], xs[c]:xs[c + 1]].mean() for c in range(9)] for r in range(8)])
    bits = (s[:, 1:] > s[:, :-1]).ravel()
    return '%016x' % int(''.join('1' if x else '0' for x in bits), 2)


def signature(g, sc):
    """Отпечатки середины кусков (до 8): по ним Студия узнаёт тот же ролик в другом канале и уже показанное видео."""
    out = []
    for s in [x for x in sc if not (x['dark'] or x['flat'])][:8]:
        i = min(len(g) - 1, int((s['a'] + s['b']) / 2 * GFPS))
        out.append(dhash(g[i]))
    return out


def pick_times(sc, dur, n=6):
    """Где взять кадры для просмотра: по одному из каждого живого куска, у длинных — ещё; всего не больше n, по порядку."""
    live = [s for s in sc if not (s['dark'] or s['flat'])] or sc
    if not live:
        return [round(min(1.0, dur / 2), 2)] if dur else []
    ts = [(s['b'] - s['a'], (s['a'] + s['b']) / 2) for s in live]
    if len(ts) >= n:   # кусков много: самые длинные, но в порядке ролика
        return sorted(round(t, 2) for _, t in sorted(ts, reverse=True)[:n])
    out = [t for _, t in ts]
    pool = sorted(live, key=lambda s: s['a'] - s['b'])
    k = 0
    while len(out) < n and k < 24:   # добираем в самых длинных кусках: четверть, три четверти, края
        s = pool[k % len(pool)]
        L = s['b'] - s['a']
        t = s['a'] + L * (0.2, 0.8, 0.35, 0.65)[min(3, k // len(pool))]
        if L > 2.5 and all(abs(t - x) > 1.0 for x in out):
            out.append(t)
        k += 1
    return sorted(round(t, 2) for t in out)


def frame(path, t, box=448):
    p = subprocess.run(['ffmpeg', '-v', 'error', '-ss', '%.2f' % max(0.0, t), '-i', path, '-frames:v', '1', '-vf',
                        'scale=%d:%d:force_original_aspect_ratio=decrease' % (box, box), '-q:v', '5', '-f', 'image2', '-c:v', 'mjpeg', 'pipe:1'],
                       capture_output=True, timeout=60)
    return base64.b64encode(p.stdout).decode() if p.returncode == 0 and p.stdout else ''


def scan(path, probe, n=6, box=448, max_s=MAX_S):
    """Разбор ролика и кадры для просмотра. Бросает LiveError, если это не видео или смотреть там нечего."""
    pr = probe(path)
    dur = float(pr.get('duration') or 0)
    if not pr.get('video') or dur < 2:
        raise LiveError('это не видео или оно короче 2 секунд')
    g = gray(path, max_s)
    sc = scenes(g)
    good = [s for s in sc if not (s['dark'] or s['flat'])]
    if not good:
        raise LiveError('чёрный экран или пустая заставка')
    if all(s['still'] for s in good):
        raise LiveError('стоп-кадр: картинка, а не видео')
    w, h = pr['width'], pr['height']
    if abs(int(pr.get('rotation') or 0)) % 180 == 90:
        w, h = h, w
    fr = [{'t': t, 'b64': b} for t, b in ((t, frame(path, t, box)) for t in pick_times(sc, min(dur, max_s), n)) if b]
    if not fr:
        raise LiveError('не получилось взять кадры')
    return {'dur': round(min(dur, max_s), 2), 'w': w, 'h': h, 'scenes': sc[:40], 'frames': fr, 'sig': signature(g, sc), 'v': VERSION}


# ---------- вырезать ----------
def tidy_window(sc, a, b, dur, want=10.0, max_len=25.0):
    """Края куска: не на чёрном и не за 0,4 с до или после склейки (иначе в начале вставки мелькает чужой кадр).
    Кусок короче want — дотягиваем вперёд, потом назад, но не через чёрное."""
    a, b = max(0.0, float(a)), min(float(dur), float(b))
    if b - a < 1.0:
        a, b = max(0.0, min(a, dur - 1.0)), min(dur, a + want)
    dark = [(s['a'], s['b']) for s in sc if s['dark'] or s['flat']]
    lo = max([y for _x, y in dark if y <= a + 0.6] + [0.0])
    hi = min([x for x, _y in dark if x >= b - 0.6] + [float(dur)])
    a, b = max(a, lo), min(b, hi)
    for x, y in dark:     # чёрное внутри куска: берём часть подлиннее
        if a < x and y < b:
            a, b = (a, x) if x - a >= b - y else (y, b)
    lo = max([y for _x, y in dark if y <= a + 0.05] + [0.0])
    hi = min([x for x, _y in dark if x >= b - 0.05] + [float(dur)])
    if b - a < want:
        b = min(hi, a + want)
    if b - a < want:
        a = max(lo, b - want)
    for s in sc[1:]:      # край у самой склейки — сдвигаем на неё
        if 0 < s['a'] - a <= 0.4 and b - s['a'] >= 3:
            a = s['a']
        if 0 < b - s['a'] <= 0.4 and s['a'] - a >= 3:
            b = s['a']
    return round(a, 2), round(min(b, a + max_len), 2)


def bars(path, a, b):
    """Чёрные поля, впечатанные в ролик (вертикальное видео в кадре 16:9, кино в рамке): какую часть кадра оставить — (ширина, высота, x, y) долями или None.
    Поле — полоса, чёрная во всех кадрах куска, с двух сторон поровну и с ровной границей: ночное небо и тёмные края за поле не принимаем."""
    bw, bh = 192, 108
    p = subprocess.run(['ffmpeg', '-v', 'error', '-ss', '%.2f' % a, '-t', '%.2f' % (b - a), '-i', path, '-an', '-vf', 'fps=3,scale=%d:%d:flags=area,format=gray' % (bw, bh),
                        '-f', 'rawvideo', 'pipe:1'], capture_output=True, timeout=120)
    n = len(p.stdout) // (bw * bh)
    if n < 2:
        return None
    top = np.frombuffer(p.stdout[:n * bw * bh], np.uint8).reshape(n, bh, bw).max(axis=0).astype(int)      # самое светлое за кусок в каждой точке

    def side(m):          # m — строки × столбцы: сколько столбцов чёрные слева и справа, и ровная ли граница
        dark = m.max(axis=0) <= 20
        if dark.all() or not dark.any():
            return 0, 0
        lo, hi = int(np.argmin(dark)), int(np.argmin(dark[::-1]))
        w = m.shape[1]
        lit = sorted(float((m[:, c] > 45).mean()) for c in (min(w - 1, lo + 1), max(0, w - hi - 2)))       # сразу за полем — картинка, а не постепенный свет
        ok = lo >= .04 * w and hi >= .04 * w and abs(lo - hi) <= .03 * w and lo + hi <= .75 * w and lit[1] >= .5 and lit[0] >= .15
        return (lo, hi) if ok else (0, 0)
    x0, x1 = side(top)
    y0, y1 = side(top.T)
    if not (x0 or y0):
        return None
    fx, fy = (x0 + 1) / bw if x0 else 0.0, (y0 + 1) / bh if y0 else 0.0            # чуть внутрь: тонкая кромка поля не остаётся
    return round(1 - fx - ((x1 + 1) / bw if x1 else 0), 4), round(1 - fy - ((y1 + 1) / bh if y1 else 0), 4), round(fx, 4), round(fy, 4)


def cut(path, a, b, out, sh, box=1920):
    """Кусок [a, b] → вставка: без звука, 30 к/с, в своём размере (длинная сторона не больше box, увеличивать не увеличиваем): вертикальный
    ролик в коротких 9:16 встаёт на весь кадр без мыла. Перекодируем — рез точно по кадру, а не по ключевому."""
    try:
        k = bars(path, a, b)
    except Exception:  # noqa — поля не посчитались: кусок как есть
        k = None
    sh(['ffmpeg', '-y', '-v', 'error', '-ss', '%.3f' % a, '-i', path, '-t', '%.3f' % (b - a), '-an', '-vf',
        ('crop=iw*%.4f:ih*%.4f:iw*%.4f:ih*%.4f,' % k if k else '') +
        "scale='min(%d,iw)':'min(%d,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2,fps=30,setsar=1" % (box, box),
        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', out], 600)
    return out


def reel(items, out, sh, font, each=6.0):
    """Нарезка для репетиции: по each секунд от каждой вставки, снизу — номер, сюжет и источник. items: [{path, label}]."""
    parts = []
    try:
        for i, it in enumerate(items):
            p, tx = out + '.%02d.mp4' % i, out + '.%02d.txt' % i
            with open(tx, 'w', encoding='utf-8') as f:
                f.write(str(it.get('label') or '')[:110])
            sh(['ffmpeg', '-y', '-v', 'error', '-t', '%.2f' % each, '-i', it['path'], '-an', '-vf',
                "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2:color=0x101010,fps=30,setsar=1,"
                "drawtext=fontfile='%s':textfile='%s':fontsize=26:fontcolor=white:box=1:boxcolor=black@0.62:boxborderw=12:x=24:y=h-th-28" % (font, tx),
                '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '24', '-pix_fmt', 'yuv420p', p], 300)
            parts += [p]
            os.remove(tx)
        lst = out + '.list'
        with open(lst, 'w', encoding='utf-8') as f:
            f.write(''.join("file '%s'\n" % p.replace("'", "'\\''") for p in parts))
        sh(['ffmpeg', '-y', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', '-movflags', '+faststart', out], 300)
        os.remove(lst)
    finally:
        for p in parts:
            if os.path.exists(p):
                os.remove(p)
    return out
