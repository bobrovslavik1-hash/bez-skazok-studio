"""mix.py — «умный звук» (27.12, задача 92): монтаж слышит, говорит ведущий или молчит.

Говорит — звук перехода, сцены, вставки уходит под голос: гул на 19 дБ тише голоса, удар — на 13, и ещё вынута середина (500–3800 Гц):
там живут согласные, поэтому слова остаются разборчивыми, а звук всё равно чувствуется.
Молчит (вклейка между темами, пауза длиннее 0,45 с) — звук поднимается почти до громкости голоса.
Речь известна заранее, из записи, поэтому звук уходит ДО первого слова, а не вместе с ним, как у обычного компрессора.
Громкость везде в LUFS (ITU-R BS.1770: как слышит ухо), время — секунды готового ролика. Только numpy и ffmpeg; карта — МОНТАЖ.md, М19.

    v = Voice.cut(raw, segs, gaps, total) или Voice.file(host)           # где говорит и как громко
    x = v.fit(clip, t0)                                                  # звук (N, 2) 48 кГц, готовый к сложению с голосом один к одному
"""
import subprocess
import numpy as np

SR, HZ, VSR = 48000, 100, 16000
FREE = -1.0                     # молчит: самое громкое место звука (50 мс) — на столько дБ относительно голоса
TALK, HIT = -19.0, -13.0        # говорит: ровный звук (0,4 с) и удар (50 мс) — тише голоса на столько дБ
CARVE = (500.0, 3800.0, .68)    # середина, которую вынимаем под речью: от, до (Гц), какая доля (0,68 — это −10 дБ)
JOIN = .45                      # пауза короче — всё ещё речь: иначе звук «дышит» между словами
DOWN, LEAD = .16, .03           # уходит за столько секунд и за столько до первого слова уже ушёл
HOLD, UP = .06, .30             # после последнего слова ждёт и поднимается за столько


# ---------- громкость, как её слышит ухо ----------
def _k(f):
    """K-взвешивание BS.1770-4 (коэффициенты для 48 кГц): насколько ухо слышит частоту f."""
    z = np.exp(-2j * np.pi * f / 48000.0)
    q = lambda p: p[0] + p[1] * z + p[2] * z * z  # noqa: E731
    return np.abs(q((1.53512485958697, -2.69169618940638, 1.19839281085285)) / q((1.0, -1.69065929318241, .73248077421585))
                  * q((1.0, -2.0, 1.0)) / q((1.0, -1.99004745483398, .99007225036621)))


def _spec(x, gain):
    """Фильтр через спектр, без сдвига по времени: gain(частоты) → во сколько раз."""
    n = len(x)
    m = 1 << int(n + SR // 5).bit_length()
    g = gain(np.fft.rfftfreq(m, 1.0 / SR))
    return np.fft.irfft(np.fft.rfft(x, m, axis=0) * g[:, None], m, axis=0)[:n]


def _mean(p, win):
    """Скользящее среднее мощности окном win секунд, HZ раз в секунду."""
    c = np.concatenate([[0.0], np.cumsum(p)])
    i = np.arange(max(1, -(-len(p) * HZ // SR))) * (SR // HZ)
    h = int(win * SR / 2)
    a, b = np.clip(i - h, 0, len(p)), np.clip(i + h, 0, len(p))
    return (c[b] - c[a]) / np.maximum(1, b - a)


def loud(x, win=.05):
    """LUFS звука (N, каналы) окном win секунд, HZ раз в секунду."""
    return -.691 + 10 * np.log10(_mean((_spec(x, _k) ** 2).sum(1), win) + 1e-12)


def carve(x):
    """Тот же звук без середины: под речью не спорит с согласными."""
    lo, hi, k = CARVE
    band = lambda f: 1.0 / np.sqrt(1 + (f / hi) ** 6) * (lambda q: q ** 3 / np.sqrt(1 + q ** 6))(f / lo)  # noqa: E731
    return _spec(x, lambda f: 1.0 - k * band(f))


# ---------- голос ----------
def _pcm(path):
    p = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-vn', '-ac', '1', '-ar', str(VSR), '-f', 's16le', 'pipe:1'], capture_output=True, timeout=900)
    if p.returncode != 0 or len(p.stdout) < VSR // 2:
        raise RuntimeError('нет звука в записи: ' + p.stderr.decode('utf-8', 'replace')[-200:])
    return np.frombuffer(p.stdout, np.int16)


def _db(x):
    """Громкость 10-миллисекундными окнами, дБ (для «говорит или молчит», не для меры на слух)."""
    h = VSR // HZ
    n = len(x) // h
    out = np.empty(n, np.float32)
    for k in range(0, n, 6000):                      # по минуте: на длинной записи без лишней памяти
        f = x[k * h:min(n, k + 6000) * h].reshape(-1, h).astype(np.float32) / 32768.0
        out[k:k + len(f)] = 10 * np.log10((f * f).mean(1) + 1e-10)
    return out


def heard(db):
    """Где звучит голос: порог — шум комнаты + 35 % разницы до речи, не выше шум + 12 дБ (как silence_map); всплеск короче 60 мс — щелчок."""
    if len(db) < HZ // 2:
        return np.zeros(len(db), bool)
    q = np.convolve(db, np.ones(3) / 3, 'same')
    noise, speech = float(np.percentile(q, 10)), float(np.percentile(q, 90))
    if speech - noise < 6:                           # ровный шум или сплошная речь без пауз — считаем, что говорит
        return np.full(len(db), speech > -50)
    return _runs(q > min(noise + .35 * (speech - noise), noise + 12.0), 6, True)


def _runs(on, n, val):
    """Отрезки val короче n кадров — в обратное."""
    on = on.copy()
    e = np.flatnonzero(np.diff(np.concatenate([[0], (on == val).astype(np.int8), [0]])))
    for a, b in zip(e[::2], e[1::2]):
        if b - a < n:
            on[a:b] = not val
    return on


def speech_lufs(pcm, on):
    """Громкость речи (LUFS, моно в обоих каналах): только там, где говорит, без тихих хвостов (порог −10 дБ, как в BS.1770)."""
    x = pcm.astype(np.float32) / 32768.0
    m = 1 << int(len(x) + VSR // 5).bit_length()
    f = np.fft.rfftfreq(m, 1.0 / VSR)
    y = np.fft.irfft(np.fft.rfft(x, m) * _k(f), m)[:len(x)]
    h = VSR // HZ
    n = min(len(y) // h, len(on))
    p = (y[:n * h].reshape(-1, h) ** 2).mean(1)
    p = np.convolve(p, np.ones(40) / 40, 'same')[on[:n]]          # окна 0,4 с
    p = p[p > 1e-9]
    if not len(p):
        return -99.0
    p = p[p > p.mean() * .1]
    return float(-.691 + 10 * np.log10(2 * p.mean()))


class Voice:
    """Где ведущий говорит (on, HZ раз в секунду) и как громко (lufs). duck: 1 — под голосом, 0 — свободно."""

    def __init__(s, on, lufs=-14.0):
        s.on, s.lufs = np.asarray(on, bool), float(lufs)
        n = len(s.on)
        on = _runs(s.on, int(JOIN * HZ), False) if s.on.any() else s.on
        i = np.arange(n)
        last = np.maximum.accumulate(np.where(on, i, -10 ** 6)) if n else i
        nxt = np.minimum.accumulate(np.where(on, i, 10 ** 7)[::-1])[::-1] if n else i
        since, till = (i - last) / HZ, (nxt - i) / HZ
        d = np.maximum(np.clip(1 - (since - HOLD) / UP, 0, 1), np.clip(1 - (till - LEAD) / DOWN, 0, 1))
        s.duck = (d * d * (3 - 2 * d)).astype(np.float32)
        s.stat = {'talk': [], 'free': []}

    @classmethod
    def file(cls, path, words=None, lufs=None):
        """Готовая дорожка ведущего (короткие): время файла = время ролика. lufs не дан — громкость речи меряем сами."""
        x = _pcm(path)
        on = heard(_db(x))
        return cls(cls._join(on, words), speech_lufs(x, on) if lufs is None else lufs)

    @classmethod
    def cut(cls, raw, segs, gaps, total, words=None, mute=(), lufs=-14.0):
        """Голос по плану монтажа: segs — [(начало в записи, начало в ролике без вклеек, длина в ролике, скорость)], gaps — [(место без вклеек, длина)].
        mute — где микрофон выключен. Возвращает голос во времени готового ролика."""
        src = heard(_db(_pcm(raw)))
        n = int(round(max([b + c for _, b, c, _ in segs] or [0]) * HZ))
        out = np.zeros(n, bool)
        for a, b, L, sp in segs:
            i = np.arange(int(round(b * HZ)), min(n, int(round((b + L) * HZ))))
            j = np.round(a * HZ + (i - b * HZ) * sp).astype(int)
            k = (j >= 0) & (j < len(src))
            if sp == 1:                              # ускоренное ожидание — без голоса
                out[i[k]] = src[j[k]]
        for h, d in sorted(gaps, reverse=True):      # вклейки — с конца, чтобы места не съезжали
            q = int(round(h * HZ))
            out = np.concatenate([out[:q], np.zeros(int(round(d * HZ)), bool), out[q:]])
        out = np.concatenate([out, np.zeros(max(0, int(total * HZ) + 1 - len(out)), bool)])
        out = cls._join(out, words)
        free = np.zeros(len(out), bool)
        acc = 0.0
        for h, d in sorted(gaps):                    # во вклейке голоса нет, что бы ни говорила расшифровка (она растягивает слова на паузы)
            free[int(round((h + acc) * HZ)):int(round((h + acc + d) * HZ))] = True
            acc += d
        for a, b in mute:
            free[max(0, int(a * HZ)):int(b * HZ)] = True
        return cls(out & ~free, lufs)

    @staticmethod
    def _join(on, words):
        """Слова расшифровки — вторая проверка: тихое слово, которое порог по громкости пропустил, тоже речь. Растянутое слово (длиннее 1,2 с) не в счёт."""
        on = on.copy()
        for a, b in words or ():
            if 0 < b - a <= 1.2:
                on[max(0, int(a * HZ)):int(b * HZ)] = True
        return on

    def curve(s, t0, n):
        """duck для n кадров (HZ) от секунды t0; за краем ролика — свободно."""
        i = np.arange(n) + int(round(t0 * HZ))
        k = (i >= 0) & (i < len(s.duck))
        out = np.zeros(n, np.float32)
        out[k] = s.duck[i[k]]
        return out

    def fit(s, x, t0, free=FREE, talk=TALK, hit=HIT, cap=None):
        """Звук x (N, 2), который начинается на секунде t0 → такой же длины, готовый лечь на голос.
        cap — громче этого множителя не делать (старые звуки монтажа: в паузе — как были, под голосом — не громче, чем можно)."""
        x = np.asarray(x, np.float64)
        x = np.stack([x, x], 1) if x.ndim == 1 else x
        if len(x) < SR // 50 or not np.abs(x).max():
            return x.astype(np.float32)
        full = loud(x)
        top = s.lufs + free - float(full.max())      # одно усиление на весь звук: в паузе он звучит как задуман
        if cap is not None:
            top = min(top, 20 * np.log10(max(cap, 1e-6)))
        n = len(full)
        d = s.curve(t0, n)
        if d.max() > 0:
            safe = carve(x)
            lim = np.minimum(np.minimum(s.lufs + hit - loud(safe), s.lufs + talk - loud(safe, .4)), top)
            r = 4                                    # усиление под голосом: худшее за ±40 мс, потом плавно — иначе удар «хрустит»
            pad = np.pad(lim, r, 'edge')
            lim = np.min(np.lib.stride_tricks.sliding_window_view(pad, 2 * r + 1), 1)
            w = np.hanning(9)[1:-1]
            lim = np.convolve(np.pad(lim, 3, 'edge'), w / w.sum(), 'valid')
            t, tt = np.arange(len(x)) / SR, np.arange(n) / HZ
            up = np.interp(t, tt, (1 - d) ** 2)[:, None]
            y = x * 10 ** (top / 20) * up + safe * (10 ** (np.interp(t, tt, lim) / 20))[:, None] * (1 - up)
        else:
            y = x * 10 ** (top / 20)
        lv = loud(y) - s.lufs
        s.stat['talk'] += [float(v) for v in lv[d > .99]]
        s.stat['free'] += [float(v) for v in lv[d < .01]]
        return y.astype(np.float32)

    def info(s):
        """Итог для отчёта: насколько звук тише голоса под речью (самое громкое место) и в паузах, сколько секунд говорит."""
        q = lambda v: round(max(v), 1) if v else None  # noqa: E731
        return {'talk_db': q(s.stat['talk']), 'free_db': q(s.stat['free']), 'voice_s': round(float(s.on.sum()) / HZ, 1), 'free_s': round(float((s.duck < .01).sum()) / HZ, 1), 'lufs': round(s.lufs, 1)}
