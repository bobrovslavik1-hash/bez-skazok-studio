"""Короткие новости: заставка (19.12, задача 68, шаг 10; переключатель fx_v_intro, стиль — preset.intro.style).
На эталонном ролике 24 с (sample_assets + sample_plan) ждём:
- без переключателя — ролик как был (24,0 с, intro нет);
- overlay — «плашка дня» поверх крючка: длина та же, в 1,2 с у верхней безопасной линии тёмная плашка с красной полосой слева,
  значка «БЕЗ СКАЗОК» справа нет; к 2,6 с плашка ушла, значок на месте; первая плашка сюжета не перекрыта;
- stamp — «штамп дня» 0,8 с: ролик длиннее на 0,8 с (видео и звук), первые кадры — тёмный экран с текстом, дальше — ведущий;
- картинки заставки: заголовок в две ровные строки, дата.
Запуск: python3 worker/tests/vertical_intro_test.py"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
import vertical as v  # noqa: E402

fails = 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)) if extra else ''))
    fails += 0 if cond else 1


def frame(path, t):
    """Кадр в t с — массив H×W×3 (uint8)."""
    import numpy as np
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-ss', '%.3f' % t, '-i', path, '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(v.H, v.W, 3)


def dur(path, kind):
    r = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', kind, '-show_entries', 'stream=duration', '-of', 'csv=p=0', path],
                       capture_output=True, text=True)
    return float((r.stdout.strip().splitlines() or ['0'])[0] or 0)


tmp = os.environ.get('MC_TMP') or tempfile.mkdtemp(prefix='vint_')
os.makedirs(tmp, exist_ok=True)
a = v.sample_assets(os.path.join(tmp, 'a'))

# без переключателя
plan = v.sample_plan(a)
plan['flags'] = {'fx_v_intro': False}
check(v.intro_cfg(plan, v.load_preset(plan['preset'])) is None, 'без fx_v_intro заставки нет')
plan['flags'] = {'fx_v_intro': True}
pr = v.load_preset(plan['preset'])
c = v.intro_cfg(dict(plan, date='19 декабря'), pr)
check(c and c['style'] == 'overlay' and c['title'] == 'Главное за день' and c['date'] == '19 декабря', 'по умолчанию — плашка дня поверх крючка', c)
c2 = v.intro_cfg(plan, pr)
check(c2 and c2['date'].split()[1] in v.MONTHS_GEN, 'дата — сегодня по Софии, месяц словом', c2 and c2['date'])
check(v.intro_cfg(plan, dict(pr, intro={'style': 'radar'})) is None, 'незнакомый стиль — без заставки (не падает)')

res = {}
for style in ('overlay', 'stamp'):
    p = v.sample_plan(a)
    p['preset']['intro'] = {'style': style, 'title': 'Главное за день', 'overlay_s': 2.2, 'stamp_s': 0.8}
    p['flags'] = {'fx_v_intro': True}
    p['date'] = '19 декабря'
    out = os.path.join(tmp, f'{style}.mp4')
    r = v.render(p, os.path.join(tmp, 'w_' + style), out)
    res[style] = (out, r)

out, r = res['overlay']
check(abs(r['duration'] - 24.0) < 0.05 and r['intro'] == {'style': 'overlay', 'seconds': 2.2}, 'overlay: длина та же (24 с), заставка 2,2 с', (r['duration'], r['intro']))
f12, f26 = frame(out, 1.2), frame(out, 2.6)
band = f12[320:440, 700:1000].mean()   # фон плашки правее текста
red = f12[310:400, 40:50].reshape(-1, 3).mean(0)
check(band < 40, 'overlay: в 1,2 с у верхней линии — тёмная плашка дня', round(float(band), 1))
check(red[0] > 150 and red[1] < 90, 'overlay: красная полоса слева', red.round(0).tolist())
chip12 = f12[318:360, 1000:1040].mean()
chip26 = f26[318:360, 1000:1040].mean()
check(chip26 < chip12 - 15 or f26[320:440, 700:1000].mean() > band + 20, 'overlay: к 2,6 с плашка ушла, значок «БЕЗ СКАЗОК» вернулся', (round(float(chip12), 1), round(float(chip26), 1)))
f01 = frame(out, 0.08)
check(f01[320:440, 700:1000].mean() > band + 15, 'overlay: в начале плашка ещё въезжает слева (справа её нет)', round(float(f01[320:440, 700:1000].mean()), 1))

out, r = res['stamp']
check(abs(r['duration'] - 24.8) < 0.06 and r['intro']['style'] == 'stamp' and not r['intro'].get('error'), 'stamp: ролик длиннее на 0,8 с', (r['duration'], r['intro']))
check(abs(dur(out, 'v:0') - dur(out, 'a:0')) < 0.1, 'stamp: звук и видео одной длины', (dur(out, 'v:0'), dur(out, 'a:0')))
s03, s12 = frame(out, 0.3), frame(out, 1.2)
check(s03[:, :, :].mean() < 45 and s03[900:1100, 100:980].max() > 200, 'stamp: первые кадры — тёмный штамп с белым заголовком', round(float(s03.mean()), 1))
check(s12.mean() > s03.mean() + 20, 'stamp: после 0,8 с — ведущий', round(float(s12.mean()), 1))

# картинки: две ровные строки
from PIL import ImageDraw  # noqa: E402
png = os.path.join(tmp, 'st.png')
v.intro_png(png, pr, {'title': 'Главное за день', 'date': '19 декабря'}, full=True)
from PIL import Image  # noqa: E402
im = Image.open(png)
check(im.size == (v.W, v.H), 'штамп 1080×1920')
w, h = v.intro_png(os.path.join(tmp, 'ov.png'), pr, {'title': 'Главное за день', 'date': '19 декабря'})
check(w == v.W - 80 and 100 < h < 260, 'плашка дня — ширина 1000, одна-две строки', (w, h))

print('ИТОГ:', 'всё хорошо' if not fails else f'ошибок: {fails}')
sys.exit(1 if fails else 0)
