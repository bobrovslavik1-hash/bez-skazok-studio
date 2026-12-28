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
