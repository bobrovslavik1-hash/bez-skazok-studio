"""«Перелёт» — заставка и переход между темами вместо «Радара» (27.12, задача 91; hop.py, places.py, scenes/).
1) места сюжетов — на настоящих заголовках трёх выпусков и на ловушках («Маски», «Того же дня», «сумма»); 2) какой теме какой переход — по словам записи;
3) настоящая сборка длинного (do_render): 34 с записи, холодное открытие, 2 перехода и заставка — длина та же, что с «Радаром», запись до и после перехода
видна, посередине — планета, звук перехода есть, заставка главы рядом убрана; выключено или не нарисовалось — «Радар»; 4) короткие: переход поверх речи,
длина ролика та же, плашка сюжета не повторяется.
Запуск: python3 worker/tests/hop_test.py [--keep папка] (нужны ffmpeg, gcc, numpy, Pillow; без сети и базы)."""
import base64, gzip, io, json, os, subprocess, sys, tempfile, types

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
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
import app, hop, places, vertical  # noqa: E401,E402

ok = True
KEEP = sys.argv[sys.argv.index('--keep') + 1] if '--keep' in sys.argv else ''


def check(name, cond, extra=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra != '' and not cond else ''), flush=True)
    ok = ok and bool(cond)


def run(cmd):
    subprocess.run(cmd, check=True, capture_output=True)


def frame(path, t, w=320, h=180):
    p = subprocess.run(['ffmpeg', '-v', 'error', '-ss', '%.3f' % t, '-i', path, '-frames:v', '1', '-vf', 'scale=%d:%d' % (w, h), '-f', 'rawvideo', '-pix_fmt', 'rgb24', 'pipe:1'], capture_output=True, check=True)
    return np.frombuffer(p.stdout, np.uint8).reshape(h, w, 3).astype(float)


def level(path, a, b):
    p = subprocess.run(['ffmpeg', '-v', 'error', '-ss', '%.3f' % a, '-t', '%.3f' % (b - a), '-i', path, '-ac', '1', '-ar', '16000', '-f', 'f32le', 'pipe:1'], capture_output=True, check=True)
    x = np.frombuffer(p.stdout, np.float32)
    return float(np.sqrt((x ** 2).mean())) if len(x) else 0.0


# --- 1. места
P = lambda h, t='', m=(), prev=None: (places.find([h], t, m, prev) or {}).get('label')  # noqa: E731
REAL = [('Финляндия сбила российскую крылатую ракету Х-101', 'ФИНЛЯНДИЯ'), ('Второй день перемирия: 101 атака и 516 ударов по Запорожью', 'ЗАПОРОЖЬЕ'), ('Киев: 2100 домов без тепла', 'КИЕВ'),
        ('Путин: заберём все 4 области целиком', 'МОСКВА'), ('Бельгия подписала передачу 10 F-16', 'БЕЛЬГИЯ'), ('FT: Китай режет Украине реактивные микродвигатели', 'КИТАЙ'),
        ('Маск: Украина нарушила правила Starlink', 'США'), ('Россия изнутри: призыв 286 тысяч на 2027 год', 'РОССИЯ'), ('Перемирие: Краматорск без света', 'КРАМАТОРСК'), ('Ракеты через Беларусь', 'БЕЛАРУСЬ'),
        ('Фронт: крупнейшая танковая атака года под Ореховом', 'ОРЕХОВ'), ('Продление перемирия и мониторинг США', 'США'), ('Взятки на защите подстанций Киевщины', 'КИЕВСКАЯ ОБЛАСТЬ'),
        ('Удары по России: Ростов за 2 часа до перемирия', 'РОСТОВ'), ('Удары по России: впервые ракета над Ленобластью', 'ЛЕНОБЛАСТЬ'), ('Удары по России: 2 моста снабжения на юге и под Купянском', 'КУПЯНСК'),
        ('Трамп и Зеленский: перехватчики к Patriot', 'ВАШИНГТОН'), ('NYT: завод в Сербии могли атаковать дроны ГРУ', 'СЕРБИЯ'), ('Фото года ЮНИСЕФ: 10-летний Роман из Винницы', 'ВИННИЦА')]
bad = [(h, P(h), w) for h, w in REAL if P(h) != w]
check('места из настоящих заголовков: %d из %d' % (len(REAL) - len(bad), len(REAL)), not bad, bad)
TRAP = ['Маски сброшены', 'Того же дня', 'Рад сообщить', 'сумма выросла', 'Коротко', 'Коррупция: «Крепость» и «Карфаген»', 'модификация закона', 'Чад и дым']
bad = [(h, P(h)) for h in TRAP if P(h)]
check('ловушки: места не выдумываются', not bad, bad)
check('Крым и Севастополь — Украина', places.find(['Севастополь: удар по порту'])['cc'] == 'UA' and places.find(['Крым без топлива'])['cc'] == 'UA')
m = [{'place': 'Пюхяярви', 'lat': '63.6833', 'lon': '25.9833', 'cc': 'FI'}]
r = places.find(['Финляндия сбила ракету'], '', m)
check('страна из заголовка, точка — с карты сюжета', r['label'] == 'ФИНЛЯНДИЯ' and abs(r['lat'] - 63.6833) < 1e-6, r)
check('тот же город подряд — берём другое место, если оно названо', P('Зеленский предупреждал Трампа', prev='КИЕВ') == 'ВАШИНГТОН' and P('Зеленский предупреждал Трампа') == 'КИЕВ')
check('нет в заголовке — из первых фраз', P('Отсрочки для студентов 25+', 'Теперь то, что касается многих. Верховная Рада получила законопроект.') == 'КИЕВ')

# --- 2. какой переход какой теме
SEG = [('Финляндия сбила ракету', 'Финляндия, страна НАТО, сбила ракету. Дальше в выпуске. Начинаем с Финляндии.'), ('Киев: 2100 домов без тепла', 'Киевская городская администрация сообщает о тепле.'),
       ('Бельгия: 10 F-16', 'Министр обороны Бельгии подписал документ.'), ('Итог', 'Итак, что из всего этого складывается.')]
script = {'segments': [{'heading': h, 'text': t} for h, t in SEG], 'chapters': [{'heading': h, 'anchor': ' '.join(t.split()[:5])} for h, t in SEG], 'inserts': []}
T = places.topics(script)
check('темы: место, итог', [t['kind'] for t in T] == ['topic'] * 3 + ['final'] and [bool(t['place']) for t in T] == [True, True, True, False], T)
say = lambda t0, s: [(t0 + i * .4, t0 + i * .4 + .3, w) for i, w in enumerate(s.split())]  # noqa: E731
W_ = say(3.0, 'Финляндия страна НАТО сбила ракету начинаем с Финляндии') + say(12.0, 'Финляндия страна НАТО сбила') + say(20.0, 'министр обороны Бельгии подписал документ') + say(30.0, 'итак что из всего этого')
check('пропущенная тема не сбивает счёт', hop.match([11.0, 19.0, 29.0], W_, T) == [0, 2, 3], hop.match([11.0, 19.0, 29.0], W_, T))
LONG = ['Финляндия страна НАТО сбила ракету ночью над своей территорией и подняла в воздух пару истребителей министр обороны сообщил об этом утром на брифинге в Хельсинки',
        'Киевская администрация сообщает что без тепла остались две тысячи домов ремонт магистрали займёт от пяти до семи дней пункты обогрева работают круглосуточно в каждом районе',
        'Министр обороны Бельгии подписал документ о передаче десяти истребителей первые машины придут весной лётчики уже учатся в Дании и Румынии по полгода каждый',
        'Итак что из всего этого складывается посмотрим на день целиком']
S2 = {'segments': [{'heading': h, 'text': t} for (h, _), t in zip(SEG, LONG)], 'chapters': [{'heading': h, 'anchor': ' '.join(t.split()[:5])} for (h, _), t in zip(SEG, LONG)], 'inserts': []}
draw0, hop.draw = hop.draw, lambda jobs, cache, tick=None: [('', '')] * len(jobs)
for what, second in (('не прочитана — номера подряд', False), ('прочитана без перехода — её место в счёте остаётся', True)):
    W2 = say(12.0, LONG[0]) + (say(24.0, LONG[1]) if second else []) + say(42.0, LONG[2]) + say(62.0, LONG[3])
    r = hop.long_clips({'inserts': [{'kind': 'stinger', 'at_ms': t * 1000, 'gap': True} for t in (10.5, 40.5, 60.5)], 'words': [[a * 1000, b * 1000, w] for a, b, w in W2]}, S2, 'Проба', 'news-20261227-1500-x', '/tmp')
    check('вторая тема ' + what, [h['num'] for h in r['hops']] == ([1, 3, None] if second else [1, 2, None]) and r['n'] == (3 if second else 2) and bool(r['skipped']) != second, (r['hops'], r['n'], r['skipped']))
# у каждой темы одно открытие (28.12, проба на выпуске 25.12)
W3 = say(5.0, 'Финляндия страна НАТО сбила ракету дальше в выпуске') + say(32.0, LONG[0]) + say(46.0, LONG[1]) + say(66.0, LONG[2]) + say(86.0, LONG[3])
ed = {'inserts': [{'marker': 'R1', 'kind': 'stinger', 'at_ms': 30500, 'gap': True}, {'marker': 'R2', 'kind': 'stinger', 'at_ms': 64500, 'gap': True}, {'marker': 'R3', 'kind': 'stinger', 'at_ms': 84500, 'gap': True}] +
      [{'marker': m, 'kind': 'chapter', 'at_ms': t * 1000 - 300, 'dur_ms': 3000} for m, t in (('101', 5.0), ('102', 46.0), ('103', 70.0), ('104', 90.0))], 'words': [[a * 1000, b * 1000, w] for a, b, w in W3]}
r = hop.long_clips(ed, S2, 'Проба', 'news-20261227-1500-x', '/tmp')
check('тема без паузы — переходом стала её плашка', [h['num'] for h in r['hops']] == [1, 2, 3, None] and r['hops'][1]['it']['marker'] == '102' and not r['hops'][1]['gap'], r['hops'])
check('он закрывает прошлую тему к первому слову новой', abs(r['hops'][1]['t0'] + hop.T_SHUT - 46.0) < .08, r['hops'][1]['t0'])
check('плашки, повторяющие переход, убраны; в зачине — осталась', [i['marker'] for i in r['plates']] == ['103', '104'], r['plates'])
r = hop.long_clips(dict(ed, inserts=[i for i in ed['inserts'] if i['kind'] == 'chapter']), S2, 'Проба', 'news-20261227-1500-x', '/tmp')
check('пауз между темами нет вовсе — переходы на местах плашек, плашка в зачине прежняя', [h['num'] for h in r['hops']] == [2, 3, None] and r['plates'] == [], (r['hops'], r['plates']))
r = hop.long_clips(dict(ed, inserts=ed['inserts'][:3] + [{'marker': '103', 'kind': 'chapter', 'at_ms': 40000, 'dur_ms': 3000}]), S2, 'Проба', 'news-20261227-1500-x', '/tmp')
check('под плашкой звучит другое — не трогаем', len(r['hops']) == 3 and r['plates'] == [], (r['hops'], r['plates']))
hop.draw = draw0

# плашка «кто говорит» ждёт, пока погаснет заголовок перехода
I = [{'marker': '2', 'kind': 'lower', 'at_ms': 38940, 'dur_ms': 4000}, {'marker': '3', 'kind': 'card', 'at_ms': 47210, 'dur_ms': 5000}]
check('заголовок: плашка может подождать до 40,8 с', abs(hop.free_from(I)[0] - 40.84) < .01 and hop.free_from(I)[1] == 47.21, hop.free_from(I))
m = app.clear_lower(I, [(36.21, 4.07)])
check('плашка ждёт заголовок', m == [['2', 1440]] and I[0]['at_ms'] == 40380 and I[0]['dur_ms'] == 4000, (m, I))
I = [{'marker': '2', 'kind': 'lower', 'at_ms': 38940, 'dur_ms': 4000}, {'marker': '3', 'kind': 'card', 'at_ms': 43000, 'dur_ms': 5000}]
check('дальше сразу вставка — плашка короче, но не меньше 2 с', app.clear_lower(I, [(36.21, 4.07)]) == [['2', 1440]] and I[0]['dur_ms'] == 2520, I)
I = [{'marker': '2', 'kind': 'lower', 'at_ms': 38940, 'dur_ms': 2500}, {'marker': '3', 'kind': 'card', 'at_ms': 41500, 'dur_ms': 5000}, {'marker': '4', 'kind': 'lower', 'at_ms': 60000, 'dur_ms': 4000}]
check('места нет — плашка на месте; далёкая не тронута', app.clear_lower(I, [(36.21, 4.07)]) == [] and [i['at_ms'] for i in I] == [38940, 41500, 60000], I)

# --- 3. длинный выпуск: настоящая сборка
d = tempfile.mkdtemp()
run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=0x2060A0:size=640x480', '-frames:v', '1', os.path.join(d, 'photo.png')])
run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=0xC0C0C0:size=1920x1080:rate=30', '-t', '3', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', os.path.join(d, 'chapter.mp4')])
RAW = 27.0
G = [(9000, 'R1'), (18000, 'R2')]                       # вклейки по 1,7 с — секунды ролика без вклеек
gp = lambda ms: ms + sum(1700 for g, _ in G if ms >= g)  # noqa: E731


def edl():
    words = [[gp(int(a * 1000)), gp(int(b * 1000)), w] for a, b, w in say(3.7, 'Финляндия страна НАТО сбила ракету') + say(9.1, 'Киевская городская администрация сообщает о тепле') + say(18.1, 'Итак что из всего этого складывается')]
    ins = [{'marker': '1', 'kind': 'source_media', 'path': os.path.join(d, 'photo.png'), 'at_ms': gp(13000), 'dur_ms': 3000, 'layout': 'full_pip', 'badge': ''},
           {'marker': 'C2', 'kind': 'chapter', 'path': os.path.join(d, 'chapter.mp4'), 'at_ms': gp(9000) - 300, 'dur_ms': 3000, 'layout': 'full', 'badge': ''}] + \
          [{'marker': m, 'kind': 'stinger', 'path': '/data/media/_brand/stinger.mp4', 'at_ms': g + 1700 * i, 'dur_ms': 1700, 'layout': 'full', 'badge': '', 'gap': True} for i, (g, m) in enumerate(G)]
    return {'keep': [{'in_ms': 0, 'out_ms': int(RAW * 1000)}], 'inserts': ins, 'words': words, 'srt': '', 'gaps': [{'at_ms': g, 'dur_ms': 1700} for g, _ in G], 'duration_ms': int(RAW * 1000) + 3400,
            'bumpers': True, 'stinger_intro': True, 'cta': False, 'sfx': True, 'zoom': 'off', 'denoise': False, 'bleep': False, 'shorts': [], 'file_check': False, 'host': True,
            'brand': {'brand_color': '#111111', 'accent_color': '#E53935', 'channel': 'Без сказок — новости', 'title': 'Проба'}}


def episode(ep, fx):
    p = app.epdir(ep)
    run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=1280x720:rate=30:duration=%g' % RAW, '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo', '-t', '%g' % RAW, '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', os.path.join(p, 'raw.mp4')])
    with gzip.open(os.path.join(p, app.PLAN_IN_FILE), 'wt', encoding='utf-8') as f:
        json.dump({'ep': {'id': ep, 'direction_id': 'news', 'script': json.dumps(script, ensure_ascii=False)}, 'dirs': [{'id': 'news', 'name': 'Без сказок — новости', 'fx_hop': fx}]}, f, ensure_ascii=False)


def fake_frames(jobs):
    """Заставка и энд-карта рисуются браузером — здесь его нет: тёмная картинка нужной длины."""
    out = []
    for h_, sec, path in jobs:
        run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=0x101014:size=1920x1080:rate=30', '-t', '%.3f' % sec, '-c:v', 'libx264', '-pix_fmt', 'yuv420p', path + '.mp4'])
        out.append(path + '.mp4')
    return out


app.render_frames = app.render_frames_cached = fake_frames
script['chapters'], script['segments'] = [script['chapters'][0], script['chapters'][1], script['chapters'][3]], [script['segments'][0], script['segments'][1], script['segments'][3]]
episode('news-20261227-1500-hop', 'TRUE')
e0 = edl()
r1 = app.do_render('news-20261227-1500-hop', e0)
f1 = os.path.join(app.epdir('news-20261227-1500-hop', 'out'), 'final.mp4')
print('   ', r1['hop'])
check('переходы и заставка нарисованы', r1['hop'] and r1['hop']['n'] == 2 and r1['hop']['intro'] and [x[1] for x in r1['hop']['places']] == ['КИЕВ', ''], r1['hop'])
episode('news-20261227-1501-rad', 'FALSE')
r2 = app.do_render('news-20261227-1501-rad', edl())
f2 = os.path.join(app.epdir('news-20261227-1501-rad', 'out'), 'final.mp4')
check('выключено — «Радар», как раньше', r2['hop'] is None)
da, db = app.probe(f1)['duration'], app.probe(f2)['duration']
check('длина ролика та же', abs(da - db) < .05, (da, db))
diff = lambda t: float(np.abs(frame(f1, t) - frame(f2, t)).mean())  # noqa: E731
g0, g1 = 9.0, 9.0 + 1.7 + 9.0
check('до перехода и после него — та же запись', max(diff(8.0), diff(16.6), diff(26.5)) < 2.5, [round(diff(t), 1) for t in (8.0, 16.6, 26.5)])
check('в переходе — планета, а не «Радар»', min(diff(g0 + .9), diff(g1 + .9)) > 6, [round(diff(t), 1) for t in (g0 + .9, g1 + .9)])
a, b = frame(f1, g0 + 1.0), frame(f1, g1 + 1.0)
check('вклейка закрыта целиком (нет чёрных кадров)', min(frame(f1, g0 + x).mean() for x in (.03, .4, 1.0, 1.6)) > 12, [round(frame(f1, g0 + x).mean(), 1) for x in (.03, .4, 1.0, 1.6)])
src = frame(os.path.join(app.epdir('news-20261227-1500-hop'), 'raw.mp4'), 9.0 + 1.2)     # 1,2 с после начала темы: заставки главы нет, ведущий в кадре, снизу слева — заголовок
fin = frame(f1, g0 + 1.7 + 1.2)
check('заставка главы убрана: через секунду после перехода — запись', np.abs(src[:90] - fin[:90]).mean() < 8, round(float(np.abs(src[:90] - fin[:90]).mean()), 1))
check('заголовок темы ещё висит слева внизу', np.abs(src[118:165, 12:90] - fin[118:165, 12:90]).mean() > 12, round(float(np.abs(src[118:165, 12:90] - fin[118:165, 12:90]).mean()), 1))
check('звук перехода есть, на записи тихо', level(f1, g0 + .9, g0 + 1.6) > .02 > .004 > level(f1, 18.4, 19.2), (level(f1, g0 + .9, g0 + 1.6), level(f1, 18.4, 19.2)))
check('заставка в начале — «Перелёт»', diff(1.2) > 5 and level(f1, 1.8, 3.4) > .02, (diff(1.2), level(f1, 1.8, 3.4)))
check('план сборки не тронут (запасной ход — с исходного)', len(e0['inserts']) == 4 and not any('hop' in i for i in e0['inserts']))
c0 = hop.clip
hop.clip = lambda *a, **k: (_ for _ in ()).throw(RuntimeError('проверка: программа не запустилась'))
r3 = app.do_render('news-20261227-1500-hop', edl())
hop.clip = c0
check('не нарисовалось — «Радар», ролик собран', r3['hop'] is None and abs(app.probe(f1)['duration'] - db) < .05)
if KEEP:
    app.do_render('news-20261227-1500-hop', edl()); os.makedirs(KEEP, exist_ok=True); subprocess.run(['cp', f1, os.path.join(KEEP, 'long.mp4')])

q = app.do_hop_check({'from': 'Киев', 'to': 'Бельгия: 10 F-16', 'vertical': True})
check('проба на сервере: рисует и отвечает', q['ok'] and q['places'] == ['КИЕВ', 'БЕЛЬГИЯ'] and len(q['jpg']) > 5000, {k: v for k, v in q.items() if k != 'jpg'})
for v in (False, True):      # все сцены каталога — по кадру: ни одна не разучилась рисоваться
    q = app.do_hop_check({'scenes': True, 'vertical': v}); im = Image.open(io.BytesIO(base64.b64decode(q['jpg']))).convert('L'); w, h = im.width // 6, im.height // -(-q['n'] // 6)
    dark = [k + 1 for k in range(q['n']) if np.asarray(im.crop((k % 6 * w, k // 6 * h, k % 6 * w + w, k // 6 * h + h))).max() < 120]
    check('все сцены рисуются (%s): %d, %s с' % ('9:16' if v else '16:9', q['n'], q['secs']), q['ok'] and q['n'] == 26 and not dark, (q['bad'], dark))
    if KEEP:
        os.makedirs(KEEP, exist_ok=True); im.save(os.path.join(KEEP, 'scenes%d.jpg' % v))

# --- 4. короткие
wk = tempfile.mkdtemp()
A = vertical.sample_assets(wk)
pl = vertical.sample_plan(A)
st = sorted(pl.get('stories') or [], key=lambda s: s['t0'])
pl['stories'] = [dict(s, geo=places.find([h])) for s, h in zip(st, ('Киев без света', 'Финляндия сбила ракету', 'Бельгия: 10 F-16', 'Путин об областях', 'Одесса'))]
v0 = vertical.render(json.loads(json.dumps(pl)), os.path.join(wk, 'a'), os.path.join(wk, 'a.mp4'))
pl['flags'] = dict(pl.get('flags') or {}, fx_hop=True)
v1 = vertical.render(json.loads(json.dumps(pl)), os.path.join(wk, 'b'), os.path.join(wk, 'b.mp4'))
print('   ', v1['hop'], [round(s['t0'], 2) for s in pl['stories']])
n = len(pl['stories']) - 1
check('короткие: переход у второго сюжета и дальше', v1['hop'] and v1['hop']['n'] == n and v0['hop'] is None, v1['hop'])
check('короткие: длина та же', abs(v0['duration'] - v1['duration']) < .05, (v0['duration'], v1['duration']))
t = float(pl['stories'][1]['t0'])
vd = lambda x: float(np.abs(frame(os.path.join(wk, 'a.mp4'), x, 180, 320) - frame(os.path.join(wk, 'b.mp4'), x, 180, 320)).mean())  # noqa: E731
check('короткие: до перехода кадр тот же, в переходе — планета', vd(t - 1.0) < 2 and vd(t + .7) > 10, (vd(t - 1.0), vd(t + .7)))
check('короткие: голос на месте', abs((v0['audio'].get('i_out') or -14) - (v1['audio'].get('i_out') or -14)) < 1.5, (v0['audio'], v1['audio']))
if KEEP: subprocess.run(['cp', os.path.join(wk, 'b.mp4'), os.path.join(KEEP, 'short.mp4')])
print('ИТОГ:', 'всё хорошо' if ok else 'ЕСТЬ ОШИБКИ')
sys.exit(0 if ok else 1)
