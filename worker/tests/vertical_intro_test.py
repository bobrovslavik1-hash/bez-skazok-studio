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
check(c and c['style'] == 'cover' and c['title'] == 'Главное за день' and c['date'] == '19 декабря', 'по умолчанию — обложка как у длинных (Алекс 19.12)', c)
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
sx = v.side_x(pr)   # v3: поле 70 px (телефоны режут края)
red = f12[310:400, sx:sx + 10].reshape(-1, 3).mean(0)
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
png = os.path.join(tmp, 'st.png')
v.intro_png(png, pr, {'title': 'Главное за день', 'date': '19 декабря'}, full=True)
from PIL import Image  # noqa: E402
im = Image.open(png)
check(im.size == (v.W, v.H), 'штамп 1080×1920')
w, h = v.intro_png(os.path.join(tmp, 'ov.png'), pr, {'title': 'Главное за день', 'date': '19 декабря'})
check(w == v.W - 2 * sx and 100 < h < 260, 'плашка дня — во всю ширину внутри полей, одна-две строки', (w, h))

# cover — обложка как у длинных: первая секунда — фото сюжета, плашка канала с датой, крючок на красной ленте
p = v.sample_plan(a)
p['flags'] = {'fx_v_intro': True}
p['date'] = '19 декабря'
p['cover_lines'] = ['192 дрона за ночь', 'Главное за день']
p['look'] = {'intro': 'photo'}
out = os.path.join(tmp, 'cover.mp4')
r = v.render(p, os.path.join(tmp, 'w_cover'), out)
check(abs(r['duration'] - 25.0) < 0.06 and r['intro']['style'] == 'cover' and not r['intro'].get('error'), 'cover: обложка 1 с до первого кадра', (r['duration'], r['intro']))
c03 = frame(out, 0.3)
red = c03[1100:1560, sx:sx + 80].reshape(-1, 3)
check(((red[:, 0] > 180) & (red[:, 1] < 90)).mean() > 0.1, 'cover: красная лента с крючком внизу', round(float(((red[:, 0] > 180) & (red[:, 1] < 90)).mean()), 2))
pill = c03[312:376, 760:1000].reshape(-1, 3)
dot = c03[306:382, 600:1000].reshape(-1, 3)
lab = c03[400:444, 860:1005].reshape(-1, 3)
check((pill.sum(1) < 90).mean() > 0.3 and ((dot[:, 0] > 180) & (dot[:, 1] < 90)).mean() > 0.003 and (lab.min(1) > 220).mean() > 0.3,
      'cover v2: пилюля «● БЕЗ СКАЗОК» с красной точкой, под ней дата белой меткой (Алекс 19.12)',
      (round(float((pill.sum(1) < 90).mean()), 2), round(float((lab.min(1) > 220).mean()), 2)))
check(c03[:, 1026:].mean() < 200 and r['intro'].get('variant') == 'photo' and r['look']['intro'] == 'photo', 'cover v2: вариант «фото», в итоге монтажа look')
check(abs(c03.astype(int).mean() - frame(out, 1.5).astype(int).mean()) > 3, 'cover: после 1 с — ведущий')
check(v._cover_lines({'stories': [{'t0': 3, 'title': 'Крымский мост: удар'}]}, {'title': 'Главное за день'}) == ['КРЫМСКИЙ МОСТ', 'ГЛАВНОЕ ЗА ДЕНЬ'],
      'строки обложки без КН1: заголовок первого сюжета до двоеточия + «Главное за день»')
ph = v._cover_photo(p, a['host'], tmp)
check(ph == a['photo'], 'фото обложки — первое фото сюжета', ph)

# предел длины (19.12): Алекс снимает 2:55 — обложка 1 с даёт 2:56 (Shorts до 3:00); если с заставкой вышло бы длиннее max_total_s — без неё
p = v.sample_plan(a)
p['flags'] = {'fx_v_intro': True, 'fx_v_len_check': True}
p['cover_lines'] = ['192 дрона за ночь', 'Главное за день']
p['preset']['rules'] = dict(p['preset'].get('rules') or {}, max_total_s=24.5, target_s=24, tolerance_s=1)
out = os.path.join(tmp, 'cover_long.mp4')
r = v.render(p, os.path.join(tmp, 'w_cover_long'), out)
check(abs(r['duration'] - 24.0) < 0.06 and r['intro'].get('skipped') and r['len_ok'] is True, 'длиннее предела с заставкой — ролик без неё, причина в итоге', (r['duration'], r['intro'], r['len_ok']))
p['preset']['rules']['max_total_s'] = 179
r = v.render(p, os.path.join(tmp, 'w_cover_ok'), os.path.join(tmp, 'cover_ok.mp4'))
check(abs(r['duration'] - 25.0) < 0.06 and r['len_ok'] is True, 'длина сюжетов судится без обложки (25 с ролик = 24 с сюжетов, норма 24 ± 1)', (r['duration'], r['len_ok']))

# v3 (19.12): фирменный вариант без фото, вид по дням, плашки и карточки в цветах
p = v.sample_plan(a)
p['flags'] = {'fx_v_intro': True}
p['date'] = '19 декабря'
p['look'] = {'intro': 'brand', 'plates': 'red'}
out = os.path.join(tmp, 'brand.mp4')
r = v.render(p, os.path.join(tmp, 'w_brand'), out)
b03 = frame(out, 0.3)
redpx = b03[400:1000, 200:900].reshape(-1, 3)
check(r['intro'].get('variant') == 'brand' and ((redpx[:, 0] > 180) & (redpx[:, 1] < 90)).mean() > 0.01 and b03[400:1000].mean() < 80,
      'заставка brand: тёмный фон и число дня контуром цвета канала, без фото', (r['intro'].get('variant'), round(float(b03[400:1000].mean()), 1)))
check(r['look']['plates'] == 'red', 'look: плашки — как выбраны в плане')
f4 = frame(out, 4.0 + 1.0)
pl = f4[300 + 64:300 + 64 + 84, 80:500].reshape(-1, 3)
check(((pl[:, 0] > 180) & (pl[:, 1] < 90)).mean() > 0.4, 'плашка red: заголовок на красной ленте', round(float(((pl[:, 0] > 180) & (pl[:, 1] < 90)).mean()), 2))
lk1, lk2 = v.look({'day': '2026-12-19'}, pr), v.look({'day': '2026-12-20'}, pr)
check(lk1['plates'] != lk2['plates'] and lk1['intro'] != lk2['intro'] and v.look({'day': '2026-12-22'}, pr)['plates'] == lk1['plates'],
      'rotate: плашки по кругу из трёх, заставка — из двух, по дням', (lk1, lk2))
check(v.look({}, {'plates': {'style': 'green'}})['plates'] == 'dark' and v.look({}, {})['intro'] == 'photo', 'незнакомое или без пресета — как было (dark, photo)')
for kind, want in (('number', (190, 40, 40)), ('quote', (243, 240, 234)), ('text', (17, 17, 17))):
    cp = os.path.join(tmp, f'c_{kind}.png')
    v.card_png(cp, pr, kind, {'value': '192', 'label': 'дрона', 'text': 'Цитата', 'author': 'Кто', 'title': 'Заголовок'}, 'mix')
    px = Image.open(cp).convert('RGB').getpixel((45, 1800))
    check(sum(abs(a_ - b_) for a_, b_ in zip(px, want)) < 60, f'карточки mix: {kind} — свой цвет фона', px)
pp = os.path.join(tmp, 'pl_white.png')
w2, h2 = v.plate_png(pp, pr, 2, 5, 'Удар по Крымскому мосту', 'white', 'Крым')
wim = Image.open(pp).convert('RGBA')
check(w2 <= v.W - 2 * sx and wim.getpixel((40, 54 + 30))[:3] == (255, 255, 255), 'плашка white: белая коробка, не шире полей', (w2, h2))
check(v._story_place({'inserts': [{'marker': '4', 'kind': 'map', 'place': 'Херсон, Украина'}]}, {'text': 'удар [4] по городу'}) == 'Херсон',
      'место сюжета для метки — из карты вставки')

# вид коротких на фото выпуска (вкладка Студии «🎨 Вид», /vertical/looks)
lr = v.looks(os.path.join(tmp, 'looks'), pr, a['photo'], ['Удар по мосту', 'Главное за день'], '19 декабря', 'Крымский мост')
check(lr['has_photo'] and all(os.path.exists(lr[k]) for k in ('photo', 'brand', 'red', 'white', 'dark', 'sheet')) and Image.open(lr['sheet']).size == (18 + 5 * 378, 640 + 36 + 56),
      'вид: лист — две заставки и три плашки на фото выпуска', Image.open(lr['sheet']).size)
lv = v.looks(os.path.join(tmp, 'looks_v'), pr, a['video'], [], '', '')
check(lv['has_photo'] and os.path.exists(os.path.join(tmp, 'looks_v', 'looks_frame.jpg')), 'вид: у видео — кадр на 1-й секунде')
check(v.looks(os.path.join(tmp, 'looks_0'), pr, None)['has_photo'] is False, 'вид: без фото — фирменный фон, не падает')

print('ИТОГ:', 'всё хорошо' if not fails else f'ошибок: {fails}')
sys.exit(1 if fails else 0)
