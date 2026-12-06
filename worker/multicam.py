# -*- coding: utf-8 -*-
"""06.12 NODA «Автоматизация и уроки»: запись экрана ноутбука + запись экрана телефона в одном длинном ролике.

Как устроено (всё на процессоре, бесплатно):
1) roles()  — какой файл чей: вертикальный экран (iPhone) → телефон, горизонтальный → ноутбук (позже — спина).
2) sync()   — совмещение по звуку: оба файла слышат один голос (и хлопок в начале). Огибающая громкости 10 мс →
              взаимная корреляция через FFT → грубый сдвиг; уточнение по самому звуку (8 кГц) → доли миллисекунды;
              окна по 60 с вдоль записи → дрейф часов (ppm). Оценка совпадения: пик против второго пика.
3) align_cmd() — телефон → «выровненная копия» phone.mp4: время как у ноутбука (0 = начало записи ноутбука),
              30 к/с, высота 1040, без звука. Монтаж режет её теми же кусками, что и ноутбук, — кадры совпадают сами.
4) activity() — что и когда происходит на телефоне (по секундам): движение, баннер сверху, тёмный экран.
5) plan()   — раскладки в времени готового ролика: телефон сбоку (L1), телефон в центре с размытым ноутбуком (L2),
              без телефона (L0). Сигналы: твои слова («смотрим на телефон», «пришло», «возвращаемся к ноутбуку»),
              движение на телефоне, где на ноутбуке наезд (телефон уходит на другую сторону).
6) graph()  — фильтры ffmpeg для куска монтажа: телефон как есть (без рамки и тени), въезды 0,35 с, размытие ноутбука
              плавно появляется только в окнах L2 (обрезанная ветка — процессор не тратится на весь ролик).
Запасной ход везде: не совместилось / не вышло — выпуск собирается по одной записи ноутбука, как раньше."""
import json
import math
import os
import re
import subprocess

import numpy as np

FPS = 30
SR = 8000          # звук для совмещения, Гц
HZ = 100           # огибающая: 100 точек в секунду (10 мс)
PH_H = 1040        # высота телефона в выровненной копии
SIDE_H = 880       # телефон сбоку
FOCUS_H = 1020     # телефон в центре
MARGIN = 56        # отступ окна телефона от края кадра
TR = 0.35          # длина въезда / уезда, с

DEFAULTS = {
    'side_before': 4.0,     # телефон появляется сбоку за 4 с до того, как на нём что-то произойдёт
    'side_after': 45.0,     # и держится 45 с после последнего движения (дольше тишина — окошко уезжает)
    'side_min': 3.0,        # короче 3 с окошко не показываем
    'side_gap': 6.0,        # дыры короче 6 с между показами — закрываем (не мельтешит)
    'focus_min': 3.0,       # крупный план телефона — не короче 3 с
    'focus_max': 20.0,      # и не дольше 20 с за раз
    'focus_idle': 3.0,      # телефон замер на 3 с после начала крупного плана — возвращаемся к ноутбуку
    'auto_focus': True,     # без слов: на телефоне долго и сильно что-то происходит, а на ноутбуке тихо — крупный план
    'auto_act': 0.05,       # «сильно» — доля изменившихся точек за секунду
    'act_min': 0.003,       # «что-то произошло» на телефоне
    'side': 'auto',         # 'auto' — сторона, где не мешает наезду на ноутбуке; 'right' / 'left' — всегда там
}

PHONE_RE = re.compile(r'^(телефон|смартфон|айфон|iphone|мобильн|мобил)')
NOTIFY_RE = re.compile(r'^(уведомлен|пришл|пришёл|пришел|прилетел|прилета|приходит|пуш|сообщени)')
LAPTOP_RE = re.compile(r'^(ноутбук|ноут$|компьютер|компе$|компа$|монитор|возвраща|вернёмся|вернемся)')


# ----------------------------------------------------------------------------------------------------- файлы и роли
def ffprobe(path, pre=()):
    """Ширина, высота с учётом поворота, длительность, начало звука и видео (секунды контейнера), есть ли звук."""
    r = subprocess.run(['ffprobe', '-v', 'error'] + list(pre) + ['-show_entries',
                        'stream=codec_type,width,height,start_time,avg_frame_rate:stream_side_data=rotation:stream_tags=rotate:format=duration,start_time',
                        '-of', 'json', path], capture_output=True, text=True, timeout=120)
    j = json.loads(r.stdout or '{}')
    v = next((s for s in j.get('streams', []) if s.get('codec_type') == 'video'), None)
    a = next((s for s in j.get('streams', []) if s.get('codec_type') == 'audio'), None)
    w, h, rot = (int(v.get('width') or 0), int(v.get('height') or 0), 0) if v else (0, 0, 0)
    if v:
        try:
            rot = int(float((v.get('tags') or {}).get('rotate') or 0))
        except ValueError:
            rot = 0
        for sd in v.get('side_data_list') or []:
            if 'rotation' in sd:
                rot = int(float(sd['rotation']))
    if abs(rot) % 180 == 90:
        w, h = h, w
    fl = lambda x: float(x) if x not in (None, 'N/A', '') else 0.0  # noqa: E731
    return {'width': w, 'height': h, 'duration': fl((j.get('format') or {}).get('duration')), 'f_start': fl((j.get('format') or {}).get('start_time')),
            'v_start': fl(v.get('start_time')) if v else 0.0, 'a_start': fl(a.get('start_time')) if a else 0.0,
            'video': bool(v), 'audio': bool(a)}


def role_of(info):
    """Вертикальный кадр и вытянутый (как экран телефона, 886×1920 ≈ 1:2,2) — телефон; горизонтальный 16:9 / 16:10 — ноутбук.
    Телефон, повёрнутый боком (1920×886, вытянут сильнее 2:1), — тоже телефон: у ноутбуков таких экранов нет."""
    w, h = info.get('width') or 0, info.get('height') or 0
    if not w or not h:
        return 'other'
    if h > w and h / float(w) >= 1.6:
        return 'phone'
    if w >= h and w / float(h) >= 2.0:
        return 'phone'
    if w >= h:
        return 'laptop'
    return 'other'


def roles(files):
    """files: [{'id', 'name', 'size', 'info': ffprobe()}] → {'laptop': f, 'phone': f, 'extra': [...]}.
    Ноутбук — самый длинный горизонтальный (если их два — второй пока в «запас», это будущая спина)."""
    out = {'laptop': None, 'phone': None, 'extra': []}
    by = {'laptop': [], 'phone': [], 'other': []}
    for f in files:
        by[role_of(f.get('info') or {})].append(f)
    for k in ('laptop', 'phone'):
        lst = sorted(by[k], key=lambda f: -float((f.get('info') or {}).get('duration') or 0))
        if lst:
            out[k] = lst[0]
            out['extra'] += lst[1:]
    out['extra'] += by['other']
    return out


# ----------------------------------------------------------------------------------------------------- звук и совмещение
def audio_mono(path, sr=SR, pre=(), timeout=1800):
    """Первая звуковая дорожка → моно float32 с частотой sr (OBS: дорожка 1 — петличка)."""
    cmd = ['ffmpeg', '-v', 'error'] + list(pre) + ['-i', path, '-map', '0:a:0', '-ac', '1', '-ar', str(sr), '-f', 'f32le', '-']
    raw = subprocess.run(cmd, capture_output=True, timeout=timeout).stdout
    return np.frombuffer(raw, np.float32).copy()


def envelope(x, sr=SR, hz=HZ):
    """Огибающая громкости (лог), без медленных изменений уровня: разные микрофоны дают похожую «форму речи»."""
    n = sr // hz
    k = len(x) // n
    if k < hz * 5:
        return np.zeros(0, np.float32)
    e = np.log(np.sqrt((x[:k * n].astype(np.float64).reshape(k, n) ** 2).mean(1)) + 1e-4)
    win = hz  # минус скользящее среднее за 1 с
    c = np.cumsum(np.concatenate([[0.0], e]))
    lo, hi = np.clip(np.arange(k) - win // 2, 0, k), np.clip(np.arange(k) + win // 2 + 1, 0, k)
    m = (c[hi] - c[lo]) / np.maximum(1, hi - lo)
    d = np.clip(e - m, -3, 3)
    d -= d.mean()
    s = d.std()
    return (d / s).astype(np.float32) if s > 1e-6 else d.astype(np.float32)


def xcorr(a, b):
    """Корреляция для всех сдвигов: r[lag] = Σ a[i] · b[i - lag]; lag от −(len(b)−1) до len(a)−1."""
    n = len(a) + len(b) - 1
    nf = 1 << (n - 1).bit_length()
    r = np.fft.irfft(np.fft.rfft(a, nf) * np.conj(np.fft.rfft(b, nf)), nf)
    return np.concatenate([r[nf - (len(b) - 1):], r[:len(a)]]), -(len(b) - 1)


def speech_db(x, sr=SR):
    """Громкость речи, дБ от полной шкалы: средняя громкость самых громких 30 % полусекунд (тишина и паузы не тянут вниз)."""
    n = sr // 2
    k = len(x) // n
    if k < 4:
        return -99.0
    r = np.sqrt((x[:k * n].astype(np.float64).reshape(k, n) ** 2).mean(1))
    top = np.sort(r)[-max(1, int(k * 0.3)):]
    v = float(np.sqrt((top ** 2).mean()))
    return round(20 * math.log10(v), 1) if v > 1e-6 else -99.0


def coarse(ea, eb, hz=HZ, min_overlap=20.0):
    """Грубый сдвиг огибающих (с): событие на ноутбуке в tl слышно на телефоне в tl − lag. Оценка: пик / второй пик."""
    r, l0 = xcorr(ea, eb)
    lags = np.arange(len(r)) + l0
    ov = np.minimum(len(ea), lags + len(eb)) - np.maximum(0, lags)   # сколько секунд перекрываются
    ok = ov >= min_overlap * hz
    if not ok.any():
        return None
    rn = np.where(ok, r / np.maximum(ov, 1), -np.inf)                 # среднее произведение на перекрытии
    i = int(np.argmax(rn))
    peak = float(rn[i])
    far = np.abs(lags - lags[i]) > hz                                  # дальше 1 с от пика
    second = float(np.max(np.where(ok & far, rn, -np.inf))) if (ok & far).any() else 0.0
    return {'lag': lags[i] / float(hz), 'ncc': peak, 'psr': peak / second if second > 1e-9 else 99.0,
            'overlap': float(ov[i]) / hz}


def env_fine(x, sr=SR, hz=1000, win=32):
    """Подробная огибающая (1 мс): громкость в окне 4 мс, лог, без медленных изменений (0,3 с). Не зависит от фазы и тембра
    микрофона — петличка и микрофон телефона дают одну «форму речи»."""
    hop = sr // hz
    k = (len(x) - win) // hop
    if k < hz * 5:
        return np.zeros(0, np.float32)
    c = np.concatenate([[0.0], np.cumsum(x.astype(np.float64) ** 2)])
    idx = np.arange(k) * hop
    e = np.log(np.sqrt((c[idx + win] - c[idx]) / win) + 1e-4)
    m_ = int(0.3 * hz)
    ce = np.concatenate([[0.0], np.cumsum(e)])
    lo, hi = np.clip(np.arange(k) - m_ // 2, 0, k), np.clip(np.arange(k) + m_ // 2 + 1, 0, k)
    d = np.clip(e - (ce[hi] - ce[lo]) / np.maximum(1, hi - lo), -3, 3)
    return d.astype(np.float32)


def refine(fa, fb, lag, at, hz=1000, span=20.0, search=0.06):
    """Уточнить сдвиг по подробным огибающим в окне [at, at + span] записи ноутбука, поиск ±search с вокруг lag.
    Вернёт (сдвиг, качество 0…1) или None."""
    a0, a1 = int(at * hz), int((at + span) * hz)
    b0, b1 = int((at - lag - search) * hz), int((at + span - lag + search) * hz)
    if a0 < 0 or b0 < 0 or a1 > len(fa) or b1 > len(fb):
        return None
    a = fa[a0:a1].astype(np.float64)
    b = fb[b0:b1].astype(np.float64)
    a = a - a.mean()
    if a.std() < 1e-6 or b.std() < 1e-6:
        return None
    L, S = len(a), int(round(search * hz))
    best, bi, vals = -2.0, None, {}
    # сдвиги 0…2S: a против b[j:j+L]
    cb = np.concatenate([[0.0], np.cumsum(b)])
    cb2 = np.concatenate([[0.0], np.cumsum(b * b)])
    r, l0 = xcorr(a, b)
    for j in range(0, min(2 * S, len(b) - L) + 1):
        # Σ a[i]·b[i+j] = r[lag' = −j]
        num = r[-j - l0]
        sb = cb[j + L] - cb[j]
        sb2 = cb2[j + L] - cb2[j]
        var_b = sb2 - sb * sb / L
        if var_b <= 1e-9:
            continue
        v = num / np.sqrt((a * a).sum() * var_b)
        vals[j] = v
        if v > best:
            best, bi = v, j
    if bi is None:
        return None
    frac = 0.0
    if bi - 1 in vals and bi + 1 in vals:
        y0, y1, y2 = vals[bi - 1], vals[bi], vals[bi + 1]
        den = y0 - 2 * y1 + y2
        frac = 0.5 * (y0 - y2) / den if abs(den) > 1e-12 else 0.0
    # совпадение при j = S означает: сдвиг ровно lag; больше j — событие на телефоне позже → сдвиг меньше
    delta = (bi + frac - S) / float(hz)
    return lag - delta, float(best)


def loud_spots(x, sr=SR, span=20.0, step=10.0, n=3, t0=0.0, t1=None):
    """Окна с самой громкой речью — для уточнения сдвига."""
    t1 = len(x) / float(sr) - span if t1 is None else t1
    best = []
    t = max(0.0, t0)
    while t <= t1:
        seg = x[int(t * sr):int((t + span) * sr)]
        if len(seg):
            best.append((float(np.sqrt((seg.astype(np.float64) ** 2).mean())), t))
        t += step
    best.sort(reverse=True)
    return [t for _, t in best[:n]]


def sync(lap, ph, lap_pre=(), ph_pre=(), log=print):
    """Совместить запись телефона с записью ноутбука по звуку.
    Вернёт {'ok', 'offset' (с: время ноутбука = время телефона + offset), 'ppm', 'ncc', 'psr', 'why'}."""
    il, ip = ffprobe(lap, lap_pre), ffprobe(ph, ph_pre)
    if not il['audio'] or not ip['audio']:
        return {'ok': False, 'why': 'нет звука в записи %s' % ('ноутбука' if not il['audio'] else 'телефона')}
    xa, xb = audio_mono(lap, pre=lap_pre), audio_mono(ph, pre=ph_pre)
    lev = {'lap_db': speech_db(xa), 'ph_db': speech_db(xb)}
    ea, eb = envelope(xa), envelope(xb)
    if not len(ea) or not len(eb):
        return {'ok': False, 'why': 'запись слишком короткая или тихая'}
    c = coarse(ea, eb)
    if not c:
        return {'ok': False, 'why': 'записи почти не перекрываются по времени'}
    res = {'ok': False, 'ncc': round(c['ncc'], 3), 'psr': round(c['psr'], 2), 'overlap': round(c['overlap'], 1), 'ppm': 0.0, **lev}
    lag = c['lag']
    fa, fb = env_fine(xa), env_fine(xb)
    # уточнение по подробным огибающим: 3 самых громких места в перекрытии
    lo, hi = max(0.0, lag), min(len(xa) / float(SR), lag + len(xb) / float(SR))
    fine = []
    for at in loud_spots(xa, t0=lo + 0.5, t1=hi - 21.0):
        r_ = refine(fa, fb, lag, at)
        if r_ and r_[1] > 0.3:
            fine.append(r_)
    if fine:
        fine.sort(key=lambda z: -z[1])
        lag_f = float(np.median([z[0] for z in fine]))
        if abs(lag_f - lag) <= 0.03:
            lag = lag_f
        res['q'] = round(float(fine[0][1]), 3)
    # дрейф часов: окна по 60 с вдоль перекрытия
    pts = []
    t = lo + 5.0
    while t + 25.0 < hi:
        r_ = refine(fa, fb, lag, t, span=20.0, search=0.05)
        if r_ and r_[1] > 0.3:
            pts.append((t + 10.0, r_[0]))
        t += 60.0
    if len(pts) >= 5:
        T, D = np.array(pts).T
        for _ in range(2):  # прямая и отброс выбросов
            k, b = np.polyfit(T, D, 1)
            e = D - (k * T + b)
            keep = np.abs(e) < max(0.004, 3 * np.std(e))
            if keep.sum() < 5:
                break
            T, D = T[keep], D[keep]
        k, b = np.polyfit(T, D, 1)
        resid = float(np.std(D - (k * T + b)))
        ppm = k * 1e6
        res.update(drift_points=len(T), drift_resid_ms=round(resid * 1000, 2))
        if abs(ppm) >= 10 and abs(ppm) <= 400 and resid < 0.006:
            res['ppm'] = round(float(ppm), 2)
            lag = float(b)   # сдвиг в начале записи ноутбука
    # звук в файле может начинаться не с нуля: переводим сдвиг во время кадров (как его видит ffmpeg в монтаже)
    lag += (il['a_start'] - il['f_start']) - (ip['a_start'] - ip['f_start'])
    res['offset'] = round(float(lag), 4)
    # оценка: пик сильно выше остальных и записи перекрываются
    good = c['psr'] >= 1.25 and c['ncc'] >= 0.12 and c['overlap'] >= 20
    res['ok'] = bool(good)
    if not good:
        res['why'] = 'звук не совпал уверенно (пик %.2f, второй пик в %.2f раза ниже)' % (c['ncc'], c['psr'])
    log('совмещение: сдвиг %.3f с, дрейф %s ppm, оценка %.3f / %.2f, перекрытие %.0f с, ok=%s'
        % (lag, res['ppm'], c['ncc'], c['psr'], c['overlap'], res['ok']))
    return res


# ----------------------------------------------------------------------------------------------------- выровненная копия
def align_cmd(ph, out, offset, ppm, dur, pre=(), height=PH_H, preset='veryfast', threads=3):
    """Телефон → phone.mp4 во времени ноутбука: 0 = начало записи ноутбука, длина = длина записи ноутбука, 30 к/с, без звука.
    t_ноутбука = (t_телефона + offset) · (1 + ppm·1e−6): время телефона растягиваем на дрейф и сдвигаем.
    До начала и после конца записи телефона — первый / последний кадр (окошко там скрыто планом)."""
    s = 1.0 + float(ppm or 0) * 1e-6
    vf = ("setpts='(PTS+%.6f/TB)*%.9f',trim=start=0,fps=%d:start_time=0,trim=end=%.3f,"
          "tpad=stop_mode=clone:stop_duration=%.3f,trim=end=%.3f,setpts=PTS-STARTPTS,"
          "scale='if(gt(iw,ih),-2,-2)':'if(gt(iw,ih),%d,%d)':flags=bicubic,setsar=1,format=yuv420p") % (offset, s, FPS, dur, dur + 2.0, dur, 740, height)
    return (['ffmpeg', '-y', '-v', 'error', '-threads', str(threads)] + list(pre) + ['-i', ph, '-map', '0:v:0', '-an', '-vf', vf,
            '-r', str(FPS), '-c:v', 'libx264', '-preset', preset, '-crf', '21', '-g', str(FPS), '-pix_fmt', 'yuv420p',
            '-threads', str(threads), '-movflags', '+faststart', out])


def audio_swap_cmd(raw, ph, out, offset, dur, pre=()):
    """Звук телефона, сдвинутый во время ноутбука, — вместо звука записи ноутбука (картинка не пережимается).
    Дрейф часов на звук не переносим: за 25 минут это доли секунды, для записи экрана не заметно."""
    if offset >= 0:
        af = 'adelay=%d:all=1' % int(round(offset * 1000))
    else:
        af = 'atrim=start=%.3f,asetpts=PTS-STARTPTS' % (-offset)
    af += ',aresample=48000,apad,atrim=end=%.3f' % dur
    return (['ffmpeg', '-y', '-v', 'error', '-i', raw] + list(pre) + ['-i', ph, '-filter_complex', '[1:a:0]%s[a]' % af,
            '-map', '0:v:0', '-map', '[a]', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', out])


def activity(path, fps=2, w=64, h=138, timeout=1800):
    """По секундам выровненной копии: доля изменившихся точек (всё и верхние 12 % — баннер уведомления) и яркость."""
    cmd = ['ffmpeg', '-v', 'error', '-i', path, '-vf', 'fps=%d,scale=%d:%d,format=gray' % (fps, w, h), '-f', 'rawvideo', '-']
    a = np.frombuffer(subprocess.run(cmd, capture_output=True, timeout=timeout).stdout, np.uint8)
    k = len(a) // (w * h)
    if k < 2:
        return {'act': [], 'top': [], 'lum': []}
    fr = a[:k * w * h].reshape(k, h, w).astype(np.int16)
    ch = np.abs(fr[1:] - fr[:-1]) > 18
    top = int(round(h * 0.12))
    n = (k - 1) // fps
    allv = ch[:n * fps].reshape(n, fps, h, w).mean((2, 3)).max(1)
    topv = ch[:n * fps, :top].reshape(n, fps, top, w).mean((2, 3)).max(1)
    lum = fr[:n * fps].reshape(n, fps, h, w).mean((1, 2, 3)) / 255.0
    r3 = lambda v: [round(float(x), 4) for x in v]  # noqa: E731
    return {'act': r3(allv), 'top': r3(topv), 'lum': r3(lum)}


# ----------------------------------------------------------------------------------------------------- план раскладок
def _intervals(mask, dt=1.0):
    out, s = [], None
    for i, m in enumerate(mask):
        if m and s is None:
            s = i
        elif not m and s is not None:
            out.append([s * dt, i * dt])
            s = None
    if s is not None:
        out.append([s * dt, len(mask) * dt])
    return out


def _merge(iv, gap):
    out = []
    for a, b in sorted(iv):
        if out and a - out[-1][1] <= gap:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def _cut(iv, holes):
    """Вычесть из промежутков iv промежутки holes."""
    res = []
    for a, b in iv:
        segs = [[a, b]]
        for c, d in holes:
            nxt = []
            for x, y in segs:
                if d <= x or c >= y:
                    nxt.append([x, y])
                else:
                    if c > x:
                        nxt.append([x, c])
                    if d < y:
                        nxt.append([d, y])
            segs = nxt
        res += segs
    return res


def _norm(w):
    return re.sub(r'[^\w]', '', str(w).lower().replace('ё', 'е'))


def plan(mc, words, total, intro_s, to_raw, zs=(), opts=None):
    """Раскладки в времени готового ролика. mc — multicam.json (avail, act, top, lum); words — [[нач_мс, кон_мс, слово]];
    to_raw(t) — время записи ноутбука для секунды ролика (None — вырезано); zs — наезды на ноутбук [(S, E, z, cx, cy, T)].
    Вернёт {'side': [[a, b, 'right'|'left']], 'focus': [[a, b, 'word'|'auto']], 'why': …} или None (телефона нет)."""
    o = dict(DEFAULTS, **(opts or {}))
    if not mc or not mc.get('ok'):
        return None
    act, top, lum = mc.get('act') or [], mc.get('top') or [], mc.get('lum') or []
    a0, a1 = (mc.get('avail') or [0, 0])[:2]
    n = int(math.ceil(total))
    if n < 3 or not act:
        return None
    avail = np.zeros(n, bool)
    pa, pt = np.zeros(n), np.zeros(n)
    for s in range(n):
        r = to_raw(s + 0.5)
        if r is None or not (a0 + 0.3 <= r <= a1 - 0.3):
            continue
        i = int(r)
        if 0 <= i < len(act):
            dark = i < len(lum) and lum[i] < 0.02          # экран телефона погас — не показываем
            avail[s] = not dark
            pa[s], pt[s] = act[i], (top[i] if i < len(top) else 0.0)
    start = intro_s + 0.6
    avail[:int(math.ceil(start))] = False
    # слова → время ролика (с)
    ws = []
    for w in words or []:
        try:
            ws.append((float(w[0]) / 1000.0, float(w[1]) / 1000.0, _norm(w[2])))
        except (TypeError, ValueError, IndexError):
            continue
    moved = (pa > o['act_min']) & avail
    # крупный план по словам
    focus = []
    lap_words = [t for t, _, x in ws if LAPTOP_RE.match(x)]
    for t, e, x in ws:
        if not (0 <= int(t) < n) or not avail[int(t)]:
            continue
        hit = bool(PHONE_RE.match(x))
        if not hit and NOTIFY_RE.match(x):  # «пришло» — только если на телефоне правда что-то произошло рядом
            lo_, hi_ = max(0, int(t) - 2), min(n, int(t) + 4)
            hit = bool(moved[lo_:hi_].any())
        if not hit:
            continue
        a = max(start, t - 0.25)
        b = a + o['focus_max']
        nxt = [lt for lt in lap_words if lt > t + 0.3]
        if nxt:
            b = min(b, nxt[0] + 0.2)
        # телефон замер — назад к ноутбуку
        s0 = int(a + o['focus_min'])
        idle = 0
        for s in range(s0, min(n, int(b) + 1)):
            idle = idle + 1 if not moved[s] else 0
            if idle >= o['focus_idle']:
                b = min(b, s - o['focus_idle'] + 1.0)
                break
        b = max(b, a + o['focus_min'])
        # не дальше, чем доступен телефон
        s = int(a)
        while s < n and s < b and avail[s]:
            s += 1
        b = min(b, float(s))
        if b - a >= o['focus_min'] - 0.01:
            focus.append([a, b, 'word'])
    # крупный план без слов: на телефоне сильно и долго, на ноутбуке нет наезда
    if o['auto_focus']:
        strong = (pa > o['auto_act']) & avail
        zon = np.zeros(n, bool)
        for z in zs or []:
            zon[max(0, int(z[0])):min(n, int(math.ceil(z[1])))] = True
        for a, b in _intervals(strong & ~zon):
            if b - a >= 2.0:
                a2, b2 = max(start, a - 0.5), min(b + 1.5, a + 15.0)
                b2 = max(b2, a2 + o['focus_min'])
                if b2 <= n and avail[int(a2):int(math.ceil(b2)) - 1].all():
                    focus.append([a2, b2, 'auto'])
    # склеить близкие крупные планы
    fm = []
    for a, b, why in sorted(focus):
        if fm and a - fm[-1][1] <= 2.0:
            fm[-1][1] = max(fm[-1][1], b)
            if why == 'word':
                fm[-1][2] = 'word'
        else:
            fm.append([a, b, why])
    for f in fm:
        # «возвращаемся к ноутбуку» сильнее всего: крупный план заканчивается на этих словах
        nxt = [lt for lt in lap_words if f[0] + 1.0 < lt < f[1]]
        if nxt:
            f[1] = nxt[0] + 0.2
        f[1] = min(f[1], total - 0.5)
    fm = [f for f in fm if f[1] - f[0] >= 1.5]
    # телефон сбоку: рядом с движением на нём (за side_before до и side_after после), пока он доступен
    near = np.zeros(n, bool)
    for s in np.nonzero(moved)[0]:
        near[max(0, int(s - o['side_before'])):min(n, int(s + o['side_after']) + 1)] = True
    side = _merge(_intervals(near & avail), o['side_gap'])
    side = _cut(side, [[a - 0.05, b + 0.05] for a, b, _ in fm])
    side = [[a, min(b, total - 0.3)] for a, b in side if min(b, total - 0.3) - a >= o['side_min']]
    # сторона: наезд на ноутбук справа — телефон слева
    out_side = []
    for a, b in side:
        sd = o['side'] if o['side'] in ('left', 'right') else 'right'
        if o['side'] == 'auto':
            wsum, xsum = 0.0, 0.0
            for z in zs or []:
                ov = min(b, z[1]) - max(a, z[0])
                if ov > 0:
                    wsum += ov
                    xsum += ov * float(z[3])
            if wsum > 0.3 * (b - a) and xsum / wsum > 0.58:
                sd = 'left'
        out_side.append([round(a, 3), round(b, 3), sd])
    return {'side': out_side, 'focus': [[round(a, 3), round(b, 3), w] for a, b, w in fm],
            'shown_s': round(sum(b - a for a, b, _ in out_side) + sum(b - a for a, b, _ in fm), 1)}


# ----------------------------------------------------------------------------------------------------- фильтры для монтажа
def _ease(t0):
    """0→1 за TR секунд начиная с t0 (плавно)."""
    return '(1-cos(PI*clip((t-%.3f)/%.3f,0,1)))/2' % (t0, TR)


def needed(lay, T0, T1):
    """Нужен ли телефон в куске [T0, T1) ролика."""
    if not lay:
        return False
    return any(b + TR > T0 - 0.5 and a < T1 + 0.5 for a, b, *_ in (lay.get('side') or []) + (lay.get('focus') or []))


def side_w(h=SIDE_H, ar=886 / 1920.0):
    return int(round(h * ar / 2.0)) * 2


def box(kind, ar, W=1920, H=1080):
    """Размер окна телефона (ш, в): вертикальный — по высоте (сбоку 880, крупно 1020); боком — по ширине (сбоку 760, крупно 1600)."""
    if ar <= 1.0:
        h = SIDE_H if kind == 'side' else FOCUS_H
        return side_w(h, ar), h
    w = 760 if kind == 'side' else 1600
    h = int(round(w / ar / 2.0)) * 2
    return w, h


def graph(fl, lay, base, ph, T0, T1, W=1920, H=1080, ar=886 / 1920.0, pre='mc'):
    """Дописать в fl фильтры: base — ноутбук, ph — выровненный телефон (оба: время кадров как в целом ролике).
    Вернёт метку результата. Телефон — как есть: без рамки, тени, скругления."""
    side = [s for s in (lay.get('side') or []) if s[1] + TR > T0 - 0.5 and s[0] < T1 + 0.5]
    focus = [f for f in (lay.get('focus') or []) if f[1] + TR > T0 - 0.5 and f[0] < T1 + 0.5]
    if not side and not focus:
        fl.append('[%s]nullsink' % ph)
        return base
    cur = base
    # размытый ноутбук под крупным планом телефона: ветка только на окна крупного плана
    if focus:
        fl.append('[%s]split=%d[%sm%s' % (cur, len(focus) + 1, pre, ''.join('][%sb%d' % (pre, i) for i in range(len(focus)))) + ']')
        cur = '%sm' % pre
        for i, (a, b, _) in enumerate(focus):
            fl.append(("[%sb%d]trim=start=%.3f:end=%.3f,scale=480:270,boxblur=8:2,scale=%d:%d,eq=brightness=-0.22:saturation=0.8,"
                       "format=yuva420p,fade=t=in:st=%.3f:d=%.2f:alpha=1,fade=t=out:st=%.3f:d=%.2f:alpha=1[%sbl%d]")
                      % (pre, i, a, b + TR, W, H, a, TR, b, TR, pre, i))
            fl.append('[%s][%sbl%d]overlay=eof_action=pass[%sbo%d]' % (cur, pre, i, pre, i))
            cur = '%sbo%d' % (pre, i)
    n_out = (1 if side else 0) + (1 if focus else 0)
    if n_out == 2:
        fl.append('[%s]split=2[%sps][%spf]' % (ph, pre, pre))
        ps, pf = '%sps' % pre, '%spf' % pre
    else:
        ps = pf = ph
    if side:
        sw, sh_ = box('side', ar, W, H)
        fl.append('[%s]scale=%d:%d,setsar=1[%sss]' % (ps, sw, sh_, pre))
        xs, en = [], []
        for a, b, sd in side:
            x_on = (W - sw - MARGIN) if sd == 'right' else MARGIN
            x_off = (W + 12) if sd == 'right' else (-sw - 12)
            e = '%s*(1-%s)' % (_ease(a), _ease(b))
            xs.append('between(t,%.3f,%.3f)*(%d+(%d)*%s)' % (a, b + TR, x_off, x_on - x_off, e))
            en.append('between(t,%.3f,%.3f)' % (a, b + TR))
        fl.append("[%s][%sss]overlay=x='%s':y=%d:eval=frame:enable='%s'[%sso]"
                  % (cur, pre, '+'.join(xs), (H - sh_) // 2 if ar <= 1.0 else H - sh_ - MARGIN, '+'.join(en), pre))
        cur = '%sso' % pre
    if focus:
        fw, fh = box('focus', ar, W, H)
        fl.append('[%s]scale=%d:%d,setsar=1[%sfs]' % (pf, fw, fh, pre))
        y_on = (H - fh) // 2
        ys, en = [], []
        for a, b, _ in focus:
            e = '%s*(1-%s)' % (_ease(a), _ease(b))
            ys.append('between(t,%.3f,%.3f)*(%d+(%d)*%s)' % (a, b + TR, H + 12, y_on - H - 12, e))
            en.append('between(t,%.3f,%.3f)' % (a, b + TR))
        fl.append("[%s][%sfs]overlay=x=%d:y='%s':eval=frame:enable='%s'[%sfo]"
                  % (cur, pre, (W - fw) // 2, '+'.join(ys), '+'.join(en), pre))
        cur = '%sfo' % pre
    return cur
