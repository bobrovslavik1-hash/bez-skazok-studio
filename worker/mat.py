"""Мат: в звуке — писк, в субтитрах — звёздочки. Одно правило для длинных (app.py) и коротких (vertical.py, 28.12, задача 95)."""
import re

try:
    import numpy as np
except ImportError:  # без numpy — тишина вместо писка
    np = None

SR = 48000

MAT = re.compile(r'ху[йяеию]|пизд|^бля(?!ха)|^(?:за|вы|у|на|от|отъ|подъ|разъ|съ|до|пере|при|про|по|из|изъ|въ|о|об|объ|рас|раз)?еб(?:а|у|л|н|е|и|ы|о)'
                 r'|^сук(?:а|и|е|у|ой|ам|ами|ах)?$|^суч(?:к|ар|ий|ье|ья)|^муд(?:ак|ил|оз|ач)|^пид[оа]р|^пидр|^г[ао]ндон|^залуп|^шлюх'
                 r'|^fuck|^motherf|^shit|^bitch')


def is_mat(word):
    w = str(word or '').lower().replace('ё', 'е')
    if re.search(r'[a-zа-я]\*', w):  # расшифровка сама спрятала слово звёздочками
        return True
    w = re.sub(r'[^a-zа-я]', '', w)
    return bool(w) and 'страху' not in w and bool(MAT.search(w))


def mask_mat(word):
    """«Блядь,» → «Б****,»: первая буква остаётся, знаки препинания тоже."""
    w = str(word)
    if not is_mat(w) or '*' in w:      # уже со звёздочками — второй раз не прячем
        return w
    m = re.match(r'^(\W*)(\w)(\w*)(.*)$', w, re.S)
    return (m.group(1) + m.group(2) + '*' * max(2, len(m.group(3))) + m.group(4)) if m else '***'


def mask_text(t):
    return re.sub(r'\S+', lambda m: mask_mat(m.group()), str(t or ''))


def mat_spans(words, pad=40):
    """Слова расшифровки ([[начало, конец, слово]] или {s, e, w}, мс) → отрезки для писка в секундах."""
    sp = []
    for w in words or []:
        a, b, t = (w[0], w[1], w[2]) if isinstance(w, (list, tuple)) and len(w) >= 3 else \
            ((w.get('s'), w.get('e'), w.get('w')) if isinstance(w, dict) else (None, None, None))
        try:
            a, b = float(a), float(b)
        except (TypeError, ValueError):
            continue
        if is_mat(t):
            a, b = max(0.0, a - pad) / 1000.0, (max(b, a + 120) + pad) / 1000.0
            if sp and a - sp[-1][1] < .08:
                sp[-1][1] = max(sp[-1][1], b)
            else:
                sp.append([a, b])
    return sp


def mute_expr(spans):
    """Тишина на отрезках. Громкость выключается целыми порциями звука, а после выравнивания громкости они по 0,1 с — начало мата было слышно
    под писком, а следующее слово теряло первый слог (24.12, задача 83); поэтому сначала режем на порции по 10 мс."""
    return (",asetnsamples=n=480:p=0,volume=0:enable='%s'" % '+'.join('between(t,%.3f,%.3f)' % (a, b) for a, b in spans)) if spans else ''


def bleep_tone(sec):
    t = np.arange(max(1, int(sec * SR))) / SR
    x = np.sin(2 * np.pi * 1000 * t) * np.minimum(1, np.minimum(t, sec - t) / .004).clip(0, 1)
    return np.stack([x, x], 1).astype(np.float32)


def tight(spans, pcm, sr, at=None, drop=28.0, pad=.06):
    """Писк ровно на слове. Расшифровка тянет последнее слово фразы в паузу за ним: «п****.» звучало 0,35 с, а отмечено было 1,1 —
    писк висел бы в тишине (28.12, КР12). Ужимаем отрезок до того места, где голос и правда слышен: тише самого громкого в слове на drop дБ —
    уже не слово. Только короче, длиннее — никогда. pcm — голос (int16, моно, sr), at(секунда) — где это место в записи (нет — там же)."""
    if np is None:
        return spans
    res, h = [], sr // 100
    for a, b in spans:
        x, y = (at(a), at(b)) if at else (a, b)
        v = pcm[max(0, int(round(x * sr))):max(0, int(round(y * sr)))].astype(np.float32)
        n = len(v) // h
        if n >= 8 and abs((y - x) - (b - a)) < .03:           # слово через склейку или на «×3» — место не то, не трогаем
            db = 10 * np.log10((v[:n * h].reshape(n, h) ** 2).mean(1) + 1.0)
            top = db[6:-6].max() if n > 30 else db.max()        # по краям — запас mat_spans: там уже может звучать соседнее слово
            on = np.concatenate([[0], (db > max(20.0, float(top) - drop)).astype(np.int8), [0]])
            runs = list(zip(np.flatnonzero(np.diff(on) == 1), np.flatnonzero(np.diff(on) == -1)))
            while len(runs) > 1 and runs[-1][1] >= n - 1 and runs[-1][1] - runs[-1][0] <= 8 and runs[-1][0] - runs[-2][1] >= 12:
                runs.pop()                                        # крошка следующего слова после паузы
            while len(runs) > 1 and runs[0][0] <= 1 and runs[0][1] - runs[0][0] <= 8 and runs[1][0] - runs[0][1] >= 12:
                runs.pop(0)                                       # хвостик предыдущего
            if runs:
                a, b = max(a, a + float(runs[0][0]) * .01 - pad), min(b, a + float(runs[-1][1]) * .01 + pad)
        res.append([a, b])
    return res
