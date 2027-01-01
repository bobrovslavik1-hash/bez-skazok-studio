"""23.12 «Новый вид вставок» (fx_ins_look, задача 78): карточки, подпись источника, окошко ведущего — без сети и базы.
- карточки: дата словами, оборванный заголовок — целыми предложениями, число не вылезает, «250 км» с пробелом, без надписи «Человек»
- карточка «кто это»: фото, должность, строка о человеке, метка; чужая ссылка вместо фото не проходит
- карточка вставки не ложится на субтитры, подпись — плашкой, окошко — скруглённое, лицо по центру, въезд снизу
Запуск: python3 worker/tests/ins_look_test.py (нужны ffmpeg и Pillow)."""
import os, subprocess, sys, tempfile, types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ.setdefault('MEDIA_DIR', tempfile.mkdtemp())
os.environ.setdefault('STATE_DIR', tempfile.mkdtemp())
try:
    import fastapi  # noqa: F401
except ImportError:
    class _App:
        def __init__(self, *a, **k):
            pass

        def _dec(self, *a, **k):
            return lambda f: f
        get = post = put = delete = middleware = _dec
    fa = types.ModuleType('fastapi')
    fa.FastAPI, fa.Request = _App, object
    fr = types.ModuleType('fastapi.responses')
    fr.JSONResponse = dict
    sys.modules['fastapi'], sys.modules['fastapi.responses'] = fa, fr
import app, gfx  # noqa: E401,E402
from PIL import Image  # noqa: E402

ok = True


def check(name, cond, extra=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra and not cond else ''))
    ok = ok and bool(cond)


# --- слова и числа
check('дата словами', gfx.nice_date('2026-12-22T11:45') == '22 декабря' and gfx.nice_date('вчера') == 'вчера')
t = 'У Кременчуці тимчасово перекрили рух мостом через Дніпро в обох напрямках. Обмеже...'
check('оборванный заголовок — целым предложением', gfx.whole(t).endswith('напрямках.'), gfx.whole(t))
check('одно оборванное предложение — целыми словами', gfx.whole('Украина ударила по мосту в Херсонской области и перерезала еще один маршрут в Кры...').endswith('маршрут…'),
      gfx.whole('Украина ударила по мосту в Херсонской области и перерезала еще один маршрут в Кры...'))
check('целый заголовок не трогаем', gfx.whole('Рада звільнила Пишного з посади голови Нацбанку') == 'Рада звільнила Пишного з посади голови Нацбанку')
check('«250 км» — с пробелом', gfx.split_num('250 км') == ('', 250, '\u00a0км') and gfx.split_num('+40%') == ('+', 40, '%') and gfx.split_num('2000+') == ('', 2000, '+'), gfx.split_num('250 км'))
check('не число — не счётчик', gfx.split_num('3 × 48 ч') is None and gfx.split_num('100 F-16') is None)
br = {'accent_color': '#E53935', 'brand_color': '#111111', 'channel': 'Канал'}
ring = lambda n: 'rotate(-90deg)' in gfx.card('number', {'number': n, 'label': 'дом'}, br, 'dark', 1)  # noqa: E731
check('кольцо — только у короткого числа', ring('12') and ring('60') and not ring('2000+') and not ring('3 × 48 ч'))
Q = 'я приказал бить дальше. Но теперь с учётом этого обращения я думаю, что перемирие будет соблюдаться нами'
side = lambda **d: 'text-align:left' in gfx.card('quote', dict({'quote': Q, 'label': 'Владимир Путин, президент России', 'date': '2026-12-24T20:10'}, **d), br, 'dark', 1)  # noqa: E731
check('цитата с длинной подписью и датой — слева: дата не под окошком ведущего (28.12)', side() and not side(label='Стубб', date='') and not side(quote='Мы не уйдём', label='Кто-то'), (side(), side(label='Стубб', date='')))
for kind, d in (('quote', {'quote': 'Слова', 'label': 'Кто-то', 'date': '2026-12-22T11:45'}), ('post', {'post_text': 'Пост', 'channel': 'Канал', 'date': '2026-12-22T09:01'}),
                ('card', {'title': 'Заголовок', 'source': 'Сайт', 'date': '2026-12-22T09:01', 'url': 'https://t.me/x/1'})):
    h = gfx.card(kind, d, br, 'dark', 0)
    check('%s: дата словами, без «T11:45»' % kind, '22 декабря' in h and '2026-12' not in h)
check('пост канала: не «t.me», а Telegram', 'Telegram' in gfx.card('card', {'title': 'З', 'source': 'К', 'url': 'https://t.me/x/1'}, br))

# --- карточка «кто это»
check('плашка с именем — без слова «Человек»', 'Человек' not in gfx.lower({'label': 'Имя', 'sub': 'роль', 'kicker': 'Человек'}, br) and 'Сервис' in gfx.lower({'label': 'X', 'kicker': 'Сервис'}, br))
h = gfx.lower({'label': 'Иван Иванов', 'sub': 'депутат', 'bio': 'Избран в 2019 году. До этого работал врачом в Одессе.', 'tag': 'метка', 'photo': 'data:image/jpeg;base64,AAAA'}, br, 6)
check('кто это: фото, должность, строка в две строчки, метка', all(x in h for x in ('data:image/jpeg', 'депутат', 'Избран в 2019 году.<br>', 'метка')))
check('кто это: чужая ссылка вместо фото не проходит', 'http' not in gfx.lower({'label': 'И', 'bio': 'б', 'photo': 'https://x.y/z.jpg'}, br, 6))
check('кто это: текст экранируется', '<b>x' not in gfx.lower({'label': '<b>x', 'bio': '<i>y'}, br, 6))
check('кто это: 9:16', 'width:1080px;height:1920px' in gfx.person({'label': 'И', 'bio': 'б'}, br, 6, True))

# --- геометрия
for mw, mh in ((1600, 900), (1600, 1000), (720, 1280), (1000, 1000)):
    for pip in (False, True):
        cw, ch, cx, cy = app.card_geom(mw, mh, pip, app.PIP2_W + 80 if pip else 0)
        check('карточка %d×%d%s — выше субтитров и в кадре' % (mw, mh, ' с окошком' if pip else ''), cy >= 30 and cy + ch <= app.SAFE_BOT + 1 and cx >= 40, (cw, ch, cx, cy))
        if pip:
            check('   и не заходит под окошко', cx + cw <= app.W - app.PIP2_W - app.PIP2_PAD - 20, cx + cw)
w, h_, x, y = app.pip_crop({'cx': .53, 'ey': .27, 'fh': .23, 'fw': .1})
check('окошко: лицо по центру, пропорции окошка', abs((x + w / 2) / app.W - .53) < .01 and abs(w / h_ - app.PIP2_W / app.PIP2_H) < .02 and x >= 0 and y >= 0, (w, h_, x, y))
w, h_, x, y = app.pip_crop({'cx': .98, 'ey': .05, 'fh': .3, 'fw': .1})
check('окошко: лицо у края — кусок не выходит за кадр', x + w <= app.W and y >= 0 and y + h_ <= app.H, (w, h_, x, y))
check('окошко: лица нет — весь кадр', app.pip_crop(None) is None and app.pip_crop({'fh': 0}) is None)
s = app.pip_slide([(2.0, 5.0), (5.3, 8.0), (12.0, 15.0)], 700)
check('окошко: вставки вплотную — между ними не дёргается', s.count('pow(max(0,1-') == 2 and s.count(',2)') == 2, s)
p = app.badge_png(tempfile.mkdtemp(), 1, 'Источник: Очень длинное название издания, которое не поместится', 380)
check('подпись: не шире карточки', p and p[1] <= 380, p)

# --- монтаж целиком
ep = 'ins-look'
d, ins, tmp = app.epdir(ep), app.epdir(ep, 'inserts'), tempfile.mkdtemp()

# ---------- субтитры под вставкой (23.12): не заходят под окошко, на светлом — тёмные буквы ----------
Z = [{'marker': '1', 'kind': 'source_media', 'path': 'a.jpg', 'at_ms': 1000, 'dur_ms': 4000, 'layout': 'full_pip'},
     {'marker': '2', 'kind': 'source_media', 'path': 'a.jpg', 'at_ms': 6000, 'dur_ms': 4000, 'layout': 'corner'},
     {'marker': '3', 'kind': 'quote', 'path': 'q.mp4', 'at_ms': 11000, 'dur_ms': 4000, 'layout': 'full_pip'},
     {'marker': '4', 'kind': 'number', 'path': 'n.mp4', 'at_ms': 16000, 'dur_ms': 4000, 'layout': 'full'},
     {'marker': '5', 'kind': 'map', 'path': 'm.mp4', 'at_ms': 21000, 'dur_ms': 4000, 'layout': 'full_pip'},
     {'marker': '6', 'kind': 'source_media', 'path': 'v.mp4', 'at_ms': 26000, 'dur_ms': 4000, 'layout': 'full_pip'},
     {'marker': '7', 'kind': 'lower', 'path': 'l.mov', 'at_ms': 31000, 'dur_ms': 4000, 'layout': 'full_pip'},
     {'marker': '101', 'kind': 'chapter', 'path': 'c.mov', 'at_ms': 36000, 'dur_ms': 3000, 'layout': 'full'}]
tones = {'q.mp4': 'light', 'n.mp4': 'red', 'm.mp4': 'map'}
zn = app.cap_zones(Z, {'pip_docs': True, 'pip_mix': True}, lambda p: (1600, 900), lambda p, m=False: tones.get(p, ''))
check('зоны субтитров: окошко, цитата, цифра, карта, видео; угол, плашка и заставка — как обычно', [(z['a'] // 1000, z.get('cx'), z.get('split'), z.get('tone')) for z in zn] ==
      [(1, 716, 58, None), (11, None, 36, 'light'), (16, None, None, 'red'), (21, None, 36, 'map'), (26, 716, None, None)], zn)
cue = [[1200 + 300 * i, 1450 + 300 * i, w] for i, w in enumerate('полностью прекращаются артиллерия, ракетные.'.split())]
cue2 = [[11300 + 300 * i, 11550 + 300 * i, w] for i, w in enumerate('Она добавила, что переговоры 21 идут.'.split())]
assf = os.path.join(tmp, 's.ass')
app.words_to_ass_wide(cue + cue2, assf, '&H3539E5&', zones=zn)
ev = [x for x in open(assf, encoding='utf-8').read().split('\n') if x.startswith('Dialogue')]
cx = [(int(x.split(',')[5]) + app.W - int(x.split(',')[6])) / 2 for x in ev if ',Sub,' in x]
lt = [x for x in ev if ',SubL,' in x]
check('фото с окошком: строка по центру карточки, правый край не доходит до окошка', cx and all(abs(c - 716) <= 1 for c in cx) and 716 + 23 * 22 < app.W - app.PIP2_PAD - app.PIP2_W, cx)
check('светлая карточка: тёмный стиль, цифры без жёлтого', len(lt) == 6 and '4FD5FF' not in ''.join(lt), lt[:1])
long1 = [[1300 + 200 * i, 1480 + 200 * i, w] for i, w in enumerate('Международный валютный фонд согласовал предупреждение.'.split())]
app.words_to_ass_wide(long1, assf, '&H3539E5&', zones=zn)
l1 = open(assf, encoding='utf-8').read()
app.words_to_ass_wide(long1, assf, '&H3539E5&')
check('под фото длинная реплика — в одну строку, без вставки — в две', '\\N' not in l1.split('[Events]')[1] and '\\N' in open(assf, encoding='utf-8').read(), l1[-300:])
# реплика на стыке: под фото — одна строка, на следующей карточке с окошком — в две
z2 = app.cap_zones([dict(Z[0], at_ms=1000, dur_ms=2000), dict(Z[2], at_ms=3000, dur_ms=4000)], {'pip_docs': True, 'pip_mix': True}, lambda p: (1600, 900), lambda p, m=False: 'light')
app.words_to_ass_wide([[2000 + 300 * i, 2250 + 300 * i, w] for i, w in enumerate('Три периода по сорок восемь часов, время киевское.'.split())], assf, '&H3539E5&', zones=z2)
br = [('\\N' in x, ',SubL,' in x) for x in open(assf, encoding='utf-8').read().split('\n') if x.startswith('Dialogue') and 'Три' in x]
check('стык фото и карточки: перенос меняется вместе с кадром', set(br) == {(False, False), (True, True)}, br)
app.words_to_ass_wide(cue + cue2, assf, '&H3539E5&', 1000, 5000, zn)
sh = [x for x in open(assf, encoding='utf-8').read().split('\n') if x.startswith('Dialogue')]
check('кусок ролика: зоны сдвинуты вместе со словами', len(sh) == 4 and all(',Sub,,1,488,' in x for x in sh), sh[:2])
long_ = [[4000, 4300, 'слово'], [5400, 5700, 'дальше.']]      # слово держится до следующего, а кадр сменился
app.words_to_ass_wide(long_, assf, '&H3539E5&', zones=zn)
lg = [x for x in open(assf, encoding='utf-8').read().split('\n') if x.startswith('Dialogue')]
check('кадр сменился посреди слова — строка вернулась на место, слово второй раз не прыгает', len(lg) == 3 and ',1,488,' in lg[0] and '0:00:04.80,' in lg[0] and ',Sub,,0,0,0,,' in lg[1] and 'fscx108' not in lg[1], lg)
far = app.wide_cues([[4000, 4300, 'слово'], [6500, 6800, 'дальше.']])
check('перерыв больше 1,2 с — строка заканчивается, а не висит до следующего слова', [len(c) for c in far] == [1, 1], far)
app.words_to_ass_wide(cue + cue2, assf, '&H3539E5&')
old = open(assf, encoding='utf-8').read()
check('без новых вставок субтитры прежние до буквы', old.startswith(app.WIDE_HEAD) and 'SubL' not in old and all(',Sub,,0,0,0,,' in x for x in old.split('\n') if x.startswith('Dialogue')))
for nm, col, want in (('li', (252, 235, 236), 'light'), ('re', (229, 57, 53), 'red'), ('da', (18, 18, 22), '')):
    Image.new('RGB', (1920, 1080), col).save(tmp + '/%s.png' % nm)
    check('фон под субтитрами: ' + (want or 'тёмный — как обычно'), app.cap_tone(tmp + '/%s.png' % nm) == want, app.cap_tone(tmp + '/%s.png' % nm))
# слова без длины и вплотную: одна и та же строка не двоится даже на кадр
app.words_to_ass_wide([[1000, 1020, 'раз'], [1000, 1015, 'два'], [1015, 1400, 'три'], [1400, 1900, 'четыре.'], [2000, 2000, 'дальше.'], [2030, 2400, 'Новая'], [2400, 2900, 'фраза.']], assf, '&H3539E5&')
tt = sorted((x.split(',')[1], x.split(',')[2], x) for x in open(assf, encoding='utf-8').read().split('\n') if x.startswith('Dialogue'))
check('строка не двоится и не мелькает', all(p_[1] <= q_[0] for p_, q_ in zip(tt, tt[1:])) and not any('дальше' in x[2] for x in tt) and any('Новая' in x[2] for x in tt) and sum('два' in x[2] for x in tt) >= 3, [x[:2] for x in tt])
raw = os.path.join(d, 'raw.mp4')
Image.new('RGB', (1920, 1080), (200, 60, 60)).save(tmp + '/host.png')
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-loop', '1', '-i', tmp + '/host.png', '-f', 'lavfi', '-i', 'sine=f=220:d=10', '-t', '10', '-r', '30',
                '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', raw], check=True)
a_, b_ = os.path.join(ins, 'a.jpg'), os.path.join(ins, 'b.mp4')
Image.new('RGB', (1600, 900), (30, 60, 220)).save(a_, quality=95)
Image.new('RGB', (1920, 1080), (20, 160, 60)).save(tmp + '/b.png')
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-loop', '1', '-i', tmp + '/b.png', '-t', '4', '-r', '30', '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', b_], check=True)
words = [[300 + 600 * i, 700 + 600 * i, 'слово'] for i in range(14)]
edl = {'keep': [{'in_ms': 0, 'out_ms': 10000}], 'words': words, 'bumpers': False, 'cta': False, 'sfx': False, 'zoom': 'off', 'chunk_s': 40, 'srt': '', 'denoise': False,
       'pip_docs': True, 'pip_mix': True, 'pip_look': 2, 'exit_fx': True,
       'inserts': [{'marker': '1', 'kind': 'source_media', 'path': a_, 'at_ms': 1500, 'dur_ms': 3000, 'layout': 'full_pip', 'badge': 'Источник: Канал'},
                   {'marker': '2', 'kind': 'source_media', 'path': b_, 'at_ms': 6000, 'dur_ms': 3000, 'layout': 'full', 'badge': 'Источник: Канал'}]}


def frame(t, name):
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-ss', '%.2f' % t, '-i', os.path.join(d, 'out', 'final.mp4'), '-frames:v', '1', os.path.join(tmp, name)], check=True)
    return Image.open(os.path.join(tmp, name)).convert('RGB')


r = app.do_render_safe(ep, dict(edl))
check('монтаж прошёл без запасного режима', not r.get('safe_mode') and not r.get('error'), {k: r.get(k) for k in ('safe_mode', 'error')})
f = frame(3.0, 'a.png')
px0, py0 = app.W - app.PIP2_PAD - app.PIP2_W, app.H - app.PIP2_PAD - app.PIP2_H
k = f.width / float(app.W)
at = lambda im, x, y: im.getpixel((int(x * k), int(y * k)))  # noqa: E731
mid = at(f, px0 + app.PIP2_W / 2, py0 + app.PIP2_H / 2)
cor = at(f, px0 + 2, py0 + 2)
check('окошко на месте: в середине — ведущий', mid[0] > 150 and mid[2] < 110, mid)
check('окошко скруглено: в самом углу — не ведущий и не обводка', not (cor[0] > 150 and cor[2] < 110) and sum(cor) < 600, cor)
e_ = at(f, px0 + app.PIP2_W / 2, py0 - 2)
check('у окошка светлая обводка', min(e_) > 150, e_)
cw, ch, cx, cy = app.card_geom(1600, 900, True, app.PIP2_W + 80)
b1 = at(f, cx + 32, cy + ch - 45)
check('подпись — тёмная плашка внизу карточки', sum(b1) < 330, b1)
f0 = frame(1.56, 'c.png')
m0 = at(f0, px0 + app.PIP2_W / 2, py0 + 30)
check('окошко въезжает снизу: в начале вставки его верха ещё нет', not (m0[0] > 185 and m0[1] < 75 and m0[2] < 75) or at(f0, px0 + app.PIP2_W / 2, py0 - 2)[2] < 150, m0)
f2 = frame(7.5, 'b.png')
b2 = at(f2, 52, 62)
check('видео на весь кадр: подпись слева сверху, внизу чисто', sum(b2) < 330 and at(f2, 52, 1010)[1] > 120, (b2, at(f2, 52, 1010)))
# вставки почти вплотную (план оставляет 0,3 с): ведущий между ними не мелькает, время самих вставок не меняется
I1, I2 = edl['inserts']
J = [dict(I1, at_ms=1500, dur_ms=2000), dict(I2, at_ms=3800, dur_ms=2700), dict(I1, marker='3', at_ms=6800, dur_ms=2200)]
jn = app.join_inserts(J + [{'marker': '4', 'kind': 'lower', 'path': b_, 'at_ms': 9100, 'dur_ms': 800}])
check('соседние вставки держатся до следующей', [x.get('_hold') for x in jn] == [0.7, 0.7, None, None] and [(x['at_ms'], x['dur_ms']) for x in jn[:3]] == [(x['at_ms'], x['dur_ms']) for x in J] and '_hold' not in J[0], jn)
check('далеко, «Радар» и карточка в углу — как были', not any('_hold' in x for x in app.join_inserts([J[0], dict(J[1], at_ms=4200)]) + app.join_inserts([J[0], dict(J[1], kind='stinger')])
      + app.join_inserts([J[0], dict(J[1], layout='corner')]) + app.join_inserts([J[1], J[0]])))
zj = app.cap_zones(app.join_inserts(J), edl, lambda p: (1600, 900), lambda p, m=False: '')
check('субтитры на стыке не прыгают на место ведущего', zj[0]['b'] - app.CAP_FADE >= 3800 + app.CAP_FADE, zj)
blue, green, red_ = (lambda c: c[2] > 150 and c[0] < 110), (lambda c: c[1] > 110 and c[0] < 90), (lambda c: c[0] > 150 and c[2] < 110)
r = app.do_render_safe(ep, dict(edl, inserts=J))
g1, g2 = at(frame(3.65, 'j1.png'), 700, 400), at(frame(6.65, 'j2.png'), 700, 400)
check('в промежутке — прежняя вставка, а не ведущий', not r.get('safe_mode') and blue(g1) and green(g2), (r.get('safe_mode'), g1, g2))
check('следующая вставка — на своём месте', green(at(frame(5.0, 'j3.png'), 700, 400)) and blue(at(frame(8.0, 'j4.png'), 700, 400)) and red_(at(frame(9.6, 'j5.png'), 700, 400)))
old_ = {k_: v for k_, v in edl.items() if k_ != 'pip_look'}
r = app.do_render_safe(ep, dict(old_, inserts=J))
check('переключатель выключен — как раньше', not r.get('safe_mode') and red_(at(frame(3.65, 'j6.png'), 700, 400)), at(frame(3.65, 'j6.png'), 700, 400))
print('кадры:', tmp)
print('ВСЁ OK' if ok else 'ЕСТЬ ОШИБКИ')
sys.exit(0 if ok else 1)
