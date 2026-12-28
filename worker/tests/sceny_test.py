"""«Сцены по словам» (27.12, задача 92; sceny.py): карта, цифра и цитата коротких — живой сценой, её моменты на словах ведущего.
1) число вставки: что это — деньги, проценты, «почти 30»; два числа, минус и дата остаются карточкой; 2) какая сцена: ракеты летят только к названному
городу, «по Украине» — счётчик, люди и беда — без фигурок и звона; 3) моменты: долетели на слове «Пюхяярви», досчитали на слове «тридцать», сбили на
слове «сбили», слова цитаты — по голосу; 4) кадр цитаты начинается с её первого слова; 5) сцена не нарисовалась, фото вместо карты, мало лица ведущего —
как раньше; 6) настоящая сборка: сцена стоит в ролике, субтитры цитаты не двоятся, выключено — карточка.
Запуск: python3 worker/tests/sceny_test.py (нужны ffmpeg, gcc, numpy, Pillow; без сети и базы)."""
import json, os, re, subprocess, sys, tempfile, wave

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import numpy as np  # noqa: E402
import sceny as S, vertical as V  # noqa: E401,E402

ok, D = True, tempfile.mkdtemp()


def check(name, cond, extra=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra != '' and not cond else ''), flush=True)
    ok = ok and bool(cond)


def words(t, t0=0.3, step=.42):
    """Слова подряд: каждое step секунд."""
    return [[round(t0 + i * step, 3), round(t0 + i * step + step * .9, 3), w] for i, w in enumerate(t.split())]


def fact(kind, phrase, before='', **k):
    return dict({'kind': kind, 'phrase': phrase, 'before': before, 'head': '', 'geo': None}, **k)


# ---------- 1. число ----------
N = {'почти 30': (30, 'почти', None, None, False, False, None), '360 000': (360000, None, None, None, False, False, None), '$1,6 млрд': (1.6, None, '$', 'млрд', False, False, None),
     '131,7%': (131.7, None, None, None, True, False, None), '4200+': (4200, None, None, None, False, True, None), '≈70': (70, 'около', None, None, False, False, None),
     '129 км/ч': (129, None, None, None, False, False, 'км/ч'), '3000 грн': (3000, None, '₴', None, False, False, None), '10 F-16': (10, None, None, None, False, False, None),
     'до €3,9 млрд': (3.9, 'до', '€', 'млрд', False, False, None), 'более 200 тыс.': (200, 'более', None, 'тыс.', False, False, None)}
for s, w in N.items():
    n = S.number(s) or {}
    check('число «%s»' % s, tuple(n.get(k) for k in ('v', 'pre', 'cur', 'scale', 'pct', 'plus', 'unit')) == w, n)
check('два числа, минус, дата — карточка', not any(S.number(x) for x in ('36 + 40 + 240', '3–20', '−14°', '25 декабря', '2028 год', 'много')))

# ---------- 2. какая сцена ----------
PH = 'Обломки нашли в районе Пюхяярви, в центральной Финляндии.'
FI = fact('map', PH, place='Пюхяярви', region='Северная Остроботния', cc='FI', lat='63.6833', lon='25.9833')
KV = fact('map', '7 сбили, 3 попали.', 'По Киеву выпустили 10 баллистических ракет.', place='Киев', cc='UA', lat='50.45', lon='30.523', strike=True)
Q = 'В настоящее время нет оснований полагать, что это была преднамеренная акция, направленная против Финляндии'
CASES = [('flyto', FI), ('missiles', KV), ('route', fact('map', 'Поезд пошёл из Варшавы в Киев.', place='Киев', cc='UA', lat='50.45', lon='30.523')),
         ('count', fact('number', 'Россия запустила по Украине почти 30 баллистических ракет.', number='почти 30', label='баллистических ракет за ночь')),
         ('missiles', fact('number', 'По Харькову выпустили 12 дронов.', number='12', label='дронов по Харькову')),
         ('count', fact('number', 'Перенесли вылет 22 рейсов.', number='22', label='рейса перенесено')), ('money', fact('number', 'Дадут 1,6 миллиарда долларов.', number='$1,6 млрд', label='выплаты МВФ')),
         ('percent', fact('number', 'За — 62 процента.', number='62%', label='ответили «да»')), ('number', fact('number', 'Госдолг 131,7% ВВП.', number='131,7%', label='госдолг к ВВП')),
         ('number', fact('number', 'Больше 4200 детей погибли или ранены.', number='4200+', label='детей погибли или ранены')),
         ('number', fact('number', 'Погибли 13 человек.', number='13', label='человек погибли')), ('quote', fact('quote', '«' + Q + '».', quote=Q, label='Александр Стубб, президент Финляндии')),
         (None, fact('number', '36, 40 и 240.', number='36 + 40 + 240', label='ракеты и дроны')), (None, fact('map', 'Где-то.', place='Нигде', cc='UA'))]
for want, f in CASES:
    r = S.scene(f, S.Said(words(f['before'] + ' ' + f['phrase']), 0, 6))
    check('сцена: %s ← «%s»' % (want or 'карточка', f['phrase'][:44]), (r or [None])[0] == want, r and r[0])
TAL = {'36 баллистических, 40 крылатых и авиационных ракет и больше 240 ударных дронов': [('36', 'баллистических', 'missile', None, False), ('40', 'крылатых и авиационных ракет', 'missile', None, False), ('240', 'ударных дронов', 'drone', 'больше', False)],
       'Сбили 22 ракеты и 130 дронов': [('22', 'ракеты сбили', 'missile', None, True), ('130', 'дронов сбили', 'drone', None, True)],
       'ПВО сбила 20 из 36 ракет и 200 дронов': [], 'Ночью атаковал 2 ракетами и 97 дронами, ПВО сбила 80 дронов': [('2', 'ракеты', 'missile', None, False), ('97', 'дронов', 'drone', None, False), ('80', 'дронов сбили', 'drone', None, True)],
       'С вечера 22-го — 6 волн ракетных атак': [], 'Погибли 13 человек, ранены 40': [], 'Из 36 баллистических сбили 20': [('36', 'баллистических', 'missile', None, False)]}
for t, w in TAL.items():
    check('сводка: «%s»' % t[:40], S.attack(t) == w, S.attack(t))
ZE = fact('number', 'Зеленский уточнил: с вечера 22-го — 36 баллистических, 40 крылатых и авиационных ракет и больше 240 ударных дронов.', number='36 + 40 + 240', label='баллистика, крылатые ракеты и дроны')
W = words(ZE['phrase'], .3, .4)
j, name, _ = S.job(ZE, W, 0, 8, D + '/t')
tt = [float(x) for x in next(l for l in j.L if l.startswith('f tt ')).split()[3:]]
check('сводка удара: строка появляется на своём числе', name == 'tally' and len(tt) == 3 and all(abs(a - next(q for q, _, w in W if w == n)) < .1 for a, n in zip(tt, ('36', '40', '240'))), (name, tt))
for t, n, w in (('10 ракет. 7 сбили, 3 попали', 10, 7), ('Из 30 ракет сбили 22', 30, 22), ('ПВО сбила все 10 ракет', 10, 10), ('сбили больше 30 таких ракет', 30, 30), ('10 ракет, сбить не удалось', 10, 0), ('не сбили 10 ракет', 10, 0)):
    check('сбили: «%s» — %d' % (t, w), S.shot_down(t, n) == w, S.shot_down(t, n))
sc = {'segments': [{'text': 'Крючок. [1]', 'heading': 'Крючок', 'rubric': 'hook'}, {'text': 'Первая фраза. Вторая про Киев. [2] «Цитата тут». [3]', 'heading': 'Сюжет'}],
      'inserts': [{'marker': '1', 'kind': 'source_media'}, {'marker': '2', 'kind': 'map', 'place': 'Киев'}, {'marker': '3', 'kind': 'quote', 'quote': 'Цитата тут'}]}
F = S.facts(sc, {'stories': [{'si': 1, 'geo': {'label': 'КИЕВ'}}]})
check('данные вставок: только свои, фраза — перед меткой', sorted(F) == ['2', '3'] and F['2']['phrase'] == 'Вторая про Киев.' and F['2']['before'] == 'Первая фраза.' and F['3']['phrase'] == '«Цитата тут».', F)

# ---------- 3. моменты на словах ----------
W = words(PH)
j, name, _ = S.job(FI, W, 0, 5, D + '/a')
t = next(a for a, _, w in W if w.startswith('Пюхяярви'))
check('камера долетает на слове «Пюхяярви»', abs(j.at(j.beats['city']) - t) < .25, (j.at(j.beats['city']), t))
f = CASES[3][1]
W = words(f['phrase'], .3, .5)
j, name, _ = S.job(f, W, 0, 6, D + '/b')
t = next(b for _, b, w in W if w == '30')
check('число досчитало, когда его договорили', abs(j.at(j.beat()) - t) < .12, (j.at(j.beat()), t))
W = words(KV['before'] + ' ' + KV['phrase'], .3, .5)
j, name, _ = S.job(KV, W, 0, 6.5, D + '/c')
t = next(a for a, _, w in W if w == 'сбили,')
check('ракеты сбиты на слове «сбили»', abs(j.at(j.beats['down']) - t) < .3 and len(j.beats) == 6, (j.at(j.beats['down']), t, j.beats))
snd = json.load(open(D + '/c/snd.json'))
check('звуки сцены — в тех же секундах, что картинка', abs(min(e['t'] for e in snd['ev'] if e['k'] == 'pop') - j.at(j.beats['down'])) < .05)
W = words('Стубб говорит прямо: «' + Q + '».', .2, .4)
j, name, hide = S.job(CASES[11][1], W, 0, 7.5, D + '/d')
B = [(q, j.at(t)) for t, q in j.beats['w']]
bad = [(q, round(t, 2)) for (q, t), (a, _, w) in zip(B, W[3:]) if a < 7.2 and abs(t - a) > .45]
check('слова цитаты загораются под голос', not bad, bad[:4])
check('субтитры молчат только на самой цитате', hide and abs(hide[0] - W[3][0]) < .1 and abs(hide[1] - W[-1][1]) < .2, hide)
j, name, hide = S.job(CASES[11][1], words(' '.join(Q.split()[8:]), .1, .4), 0, 4, D + '/e')
check('кадр начался посреди цитаты — сказанное уже стоит', j.W_[0][1] > 1.2, j.W_[:2])
j, name, _ = S.job(CASES[9][1], words(CASES[9][1]['phrase']), 0, 5, D + '/f')
check('погибшие и раненые: без звона и щелчков', not {'bell', 'tick', 'rise'} & {e['k'] for e in j.ev}, {e['k'] for e in j.ev})

# ---------- 4–5. кадры ----------
HOST = {'layout': 'host'}
CARD = os.path.join(D, 'card.png')
V.card_png(CARD, V.load_preset(None), 'quote', {'text': 'Цитата', 'author': 'Кто-то'})
two = 'Только что подписал передачу. С Рождеством и Слава Украине!'
W = words('Министр обороны вчера написал об этом в сети. ' + two, .3, .45)
last = next(a for a, _, w in W if w == 'С')
SEGS = [dict(HOST, t0=0.0, t1=last), {'t0': last, 't1': last + 3, 'layout': 'card', 'insert': {'path': CARD, 'kind': 'card', 'marker': '3'}}, dict(HOST, t0=last + 3, t1=last + 12)]
P = {'facts': {'3': fact('quote', 'С Рождеством и Слава Украине!', quote=two, label='Тео Франкен, министр')}, 'words': W}
S.clip, clip0 = (lambda d, sec, cache: (CARD, CARD)), S.clip
seg = [json.loads(json.dumps(x)) for x in SEGS]
snd, info = S.put(seg, P, D + '/cache')
first = next(a for a, _, w in W if w == 'Только')
check('кадр цитаты — с её первого слова', abs(seg[1]['t0'] - (first - .3)) < .04 and seg[0]['t1'] == seg[1]['t0'] and info['n'] == 1, (seg[:2], info))
seg = [json.loads(json.dumps(x)) for x in SEGS]
snd, info = S.put(seg, P, D + '/cache', check=lambda q: all(x['layout'] != 'card' or x['insert'].get('kind') != 'video' for x in q))
check('ведущего стало мало — карточка как была', seg[1]['insert'] == SEGS[1]['insert'] and seg[1]['layout'] == 'card' and 'nosub' not in seg[1] and info['n'] == 0 and 'лица' in info['skip'][0][1], (info, seg[1]))


def fail(d, sec, cache):
    raise RuntimeError('нет gcc')


S.clip = fail
seg = [json.loads(json.dumps(x)) for x in SEGS]
snd, info = S.put(seg, P, D + '/cache')
check('не нарисовалось — карточка, причина в итоге', seg[1]['insert']['path'] == CARD and seg[1]['insert']['kind'] == 'card' and not snd and 'gcc' in info['skip'][0][1], info)
S.clip = lambda d, sec, cache: (CARD, CARD)
seg = [json.loads(json.dumps(x)) for x in SEGS]
seg[1]['insert'] = {'path': CARD, 'kind': 'image', 'marker': '3', 'source': 'Reuters'}
S.put(seg, P, D + '/cache')
check('вместо карточки стоит настоящее фото — его не трогаем', seg[1]['insert'].get('source') == 'Reuters')
S.clip = clip0

# ---------- 6. настоящая сборка ----------
SR = 48000
TXT = 'По данным полиции, обломки нашли в районе Пюхяярви, в центральной Финляндии. Стубб говорит прямо: «' + Q + '». Вот так это выглядит сегодня, и дальше будем следить за этой историей каждый день вместе с вами.'
W = words(TXT, .4, .40)
T = W[-1][1] + .6
x = np.random.default_rng(3).normal(0, 1e-3, int(T * SR)).astype(np.float32)
for a, b, _ in W:
    i, k = int(a * SR), int((b - a) * SR)
    x[i:i + k] += .16 * np.sin(2 * np.pi * 170 * np.arange(k) / SR) * np.hanning(k)
with wave.open(D + '/v.wav', 'wb') as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes((x * 32767).astype('<i2').tobytes())  # noqa: E702
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', f'color=c=0x40506a:s={V.PROXY_W}x{V.PROXY_H}:r=30', '-i', D + '/v.wav', '-t', '%.3f' % T, '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'pcm_s16le', D + '/p.mkv'], check=True)
script = {'segments': [{'rubric': '', 'heading': 'Финляндия', 'text': TXT.replace('Финляндии. Стубб', 'Финляндии. [5] Стубб').replace('Финляндии». Вот', 'Финляндии». [6] Вот')}],
          'inserts': [dict({k: v for k, v in FI.items() if k not in ('phrase', 'before', 'head', 'geo')}, marker='5'), {'marker': '6', 'kind': 'quote', 'quote': Q, 'label': 'Александр Стубб, президент Финляндии'}], 'v': {'layouts': {'5': 'window', '6': 'card'}}}
job = {'prepared': {'proxy': D + '/p.mkv', 'face': {'cx': .5, 'ey': .34, 'fh': .15, 'found': True}}, 'words': [{'start': int(a * 1000), 'end': int(b * 1000), 'text': w} for a, b, w in W], 'script': script, 'long_inserts': [],
       'flags': {}, 'direction': {'cut_pauses': 'FALSE', 'cut_retakes': 'FALSE', 'fx': {'fx_smart_sound': 'TRUE', 'fx_scenes': 'TRUE'}}}


def frame(p, t):
    r = subprocess.run(['ffmpeg', '-v', 'error', '-ss', '%.3f' % t, '-i', p, '-frames:v', '1', '-vf', 'scale=270:480', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True, check=True).stdout
    return np.frombuffer(r, np.uint8).reshape(480, 270, 3).astype(int)


os.makedirs(D + '/w1')
r = V.auto(job, D + '/w1', D + '/on.mp4')
check('сборка со сценами: карта и цитата', (r.get('scenes') or {}).get('n') == 2 and [x[1] for x in r['scenes']['scenes']] == ['flyto', 'quote'], (r.get('scenes'), r.get('insert_fails')))
check('карта длинных не получилась — карту рисует сцена', r['insert_fails'] == [] and '5' in r['inserts_used'], r['insert_fails'])
check('звук сцен — через «умный звук»', (r['audio'].get('sound') or {}).get('talk_db') is not None and not r['audio']['sound'].get('error'), r['audio'].get('sound'))
job['direction']['fx']['fx_scenes'] = 'FALSE'
os.makedirs(D + '/w2')
r2 = V.auto(job, D + '/w2', D + '/off.mp4')
check('длина та же', abs(V.probe(D + '/on.mp4')['duration'] - V.probe(D + '/off.mp4')['duration']) < .04, (V.probe(D + '/on.mp4')['duration'], V.probe(D + '/off.mp4')['duration']))
check('выключено — карточки, как раньше', r2.get('scenes') is None and r2['inserts_used'] == ['6'], (r2.get('scenes'), r2['inserts_used']))
W = json.load(open(r['plan']))['words']        # секунды ролика: начало записи обрезано
q0 = next(a for a, _, w in W if w == '«В')
mid = next(a for a, _, w in W if w == 'преднамеренная')
a, b = frame(D + '/on.mp4', mid + .3), frame(D + '/off.mp4', mid + .3)
check('на экране сцена, а не карточка', np.abs(a - b).mean() > 6, round(float(np.abs(a - b).mean()), 1))
low = lambda im: int((im[355:400, 20:235].min(axis=2) > 200).sum())  # noqa: E731
check('слова цитаты не повторяются в субтитрах', low(a) < 25 and low(frame(D + '/on.mp4', W[2][0] + .1)) > 60, (low(a), low(frame(D + '/on.mp4', W[2][0] + .1))))
n1 = frame(D + '/on.mp4', q0 + .9)
br = lambda im: int((im[90:350, 15:240].min(axis=2) > 170).sum())  # noqa: E731
n2 = frame(D + '/on.mp4', next(b for _, b, w in W if w.startswith('Финляндии»')) - .1)
check('цитата загорается постепенно', br(n1) * 4 < br(n2), (br(n1), br(n2)))
job['script']['v']['try'] = ['fx_scenes']
TRY = re.search(r"^TRY = \(([^)]*)\)", open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'studio', 'app', 'shorts.py'), encoding='utf-8').read(), re.M)
TRY = set(re.findall(r"'(\w+)'", TRY.group(1)))      # что Студия просит попробовать — монтаж обязан знать каждое; писк (28.12) — в том же списке
check('репетиция «с тем, что ещё выключено»', TRY and TRY <= set(V.NEW_FX) and {'fx_smart_sound', 'fx_scenes', 'fx_bleep'} == set(V.NEW_FX), (sorted(TRY), V.NEW_FX))
os.environ.get('KEEP') and subprocess.run(['cp', D + '/on.mp4', D + '/off.mp4', D + '/w1/v_plan.json', os.environ['KEEP']])
# ---------- 7. длинный (16:9): та же вставка на том же месте, но сценой ----------
SEG = [('Финляндия', 'Обломки нашли в районе Пюхяярви, в центральной Финляндии. [1] Дальше разбираемся спокойно. Президент ответил так. «' + Q + '». [2] Запомним это.'),
       ('Деньги', 'Международный валютный фонд перечислил 1,6 миллиарда долларов. [3] Это много. На фото здание фонда. [4] Идём дальше.')]
SC = {'segments': [{'heading': h, 'text': t} for h, t in SEG], 'chapters': [], 'inserts': [
    {'marker': '1', 'kind': 'map', 'place': 'Пюхяярви', 'region': 'Северная Остроботния', 'cc': 'FI', 'lat': '63.6833', 'lon': '25.9833'}, {'marker': '2', 'kind': 'quote', 'quote': Q, 'label': 'Александр Стубб, президент Финляндии'},
    {'marker': '3', 'kind': 'number', 'number': '$1,6 млрд', 'label': 'новые выплаты МВФ'}, {'marker': '4', 'kind': 'source_media', 'label': 'здание'}]}
W7 = words(re.sub(r'\s*\[\d+\]', '', ' '.join(t for _, t in SEG)), 1.0)
at = lambda w, n=0: [x[0] for x in W7 if x[2].lower().startswith(w)][n]  # noqa: E731
qa, qb, m1, m4 = at('«в'), at('финляндии»'), at('международный'), at('фото') - .4
card = os.path.join(D, 'card.png')
open(card, 'wb').write(b'x')
ins = lambda mk, k, t, d, **o: dict({'marker': mk, 'kind': k, 'path': card, 'at_ms': int(t * 1000), 'dur_ms': int(d * 1000), 'layout': 'full_pip', 'badge': ''}, **o)  # noqa: E731
E7 = {'words': [[int(a_ * 1000), int(b_ * 1000), w] for a_, b_, w in W7],
      'inserts': [ins('R1', 'stinger', .4, 1.7, hop=.37, hop_len=4.07), ins('1', 'map', .9, 5), ins('2', 'quote', qa + 3, 5), ins('3', 'number', m1 - .1, 5), ins('4', 'source_media', m4, 4)]}
made = []


def fake(d, sec, cache, vert=True):
    made.append((sec, vert))
    p = os.path.join(D, 'long%d.mov' % len(made))
    open(p, 'wb').write(b'x')
    return p, p


clip0, S.clip = S.clip, fake
r = S.long_put(E7, SC, D, os.path.join(D, 'cache7'))
S.clip = clip0
I = {i['marker']: i for i in E7['inserts']}
end = lambda i: (i['at_ms'] + i['dur_ms']) / 1000  # noqa: E731
check('длинный: карта, цитата и деньги — сцены 16:9, фото из источника на месте', r['n'] == 3 and all(not v for _, v in made) and I['4']['kind'] == 'source_media' and I['1']['kind'] == I['2']['kind'] == I['3']['kind'] == 'scene', (r, made))
check('длинный: тему ещё закрывает планета — сцена ждёт, пока она раскроется', abs(I['1']['at_ms'] / 1000 - (.4 - .37 + S.SHUT)) < .05, I['1'])
check('длинный: цитата — с первого слова и до последнего', abs(I['2']['at_ms'] / 1000 - (qa - .35)) < .06 and end(I['2']) > qb + .3, (I['2'], qa, qb))
check('длинный: слова цитаты внизу второй раз не пишем', len(r['nosub']) == 1 and abs(r['nosub'][0][0] / 1000 - qa) < .05 and abs(r['nosub'][0][1] / 1000 - qb - .38) < .1, (r['nosub'], qa, qb))
check('длинный: сцена не заходит на следующую вставку', end(I['3']) <= m4 - .05 and end(I['1']) <= I['2']['at_ms'] / 1000, [(k, i['at_ms'], i['dur_ms']) for k, i in I.items()])
E8 = {'words': E7['words'], 'inserts': [ins('3', 'number', m1 - .1, 5), ins('4', 'source_media', m1 + 1.6, 4)]}
S.clip = fake
r = S.long_put(E8, SC, D, os.path.join(D, 'cache7'))
S.clip = clip0
check('длинный: до следующей вставки не прочитать — остаётся карточка', r['n'] == 0 and E8['inserts'][0]['kind'] == 'number' and r['skip'] and 'мало времени' in r['skip'][0][1], r)

# ---------- 8. выноски с числом — тоже сцены (28.12, задача 93, первый выпуск со сценами) ----------
N_ = lambda l, u: S.as_number({'kind': 'callout', 'label': l, 'sub': u})  # noqa: E731
check('выноска: процент, километры, деньги и бомбы — цифра с подписью', [(x['number'], x['label']) for x in (N_('1% в месяц', 'за бронь 100%'), N_('277 км', 'от границы'), N_('32 бомбы', 'по Кубе'), N_('84,75%', 'у Саичича'))]
      == [('1%', 'в месяц за бронь 100%'), ('277 км', 'от границы'), ('32 бомбы', 'по Кубе'), ('84,75%', 'у Саичича')])
check('выноска: год, порядковое, без числа, без подписи — остаются выноской', not any((N_('2027', 'срок погашения'), N_('5-я встреча', 'с начала вторжения'), N_('Лавров', 'глава МИД'), N_('277 км', ''))))
SC9 = {'segments': [{'heading': 'Ночь', 'text': 'Россия запустила 197 ударных дронов [2]. Ещё «Герберы». Сбиты или подавлены 165 [3]. Завод стоит возле аэродрома в Смоленске [16]. '
                     'От границы до завода — минимум 277 километров [20]. Долг — 5 миллиардов гривен [23].'}],
       'inserts': [{'marker': '2', 'kind': 'post'}, {'marker': '3', 'kind': 'callout', 'label': '165 из 197', 'sub': 'сбиты или подавлены'},
                   {'marker': '16', 'kind': 'map', 'place': 'Смоленск', 'region': 'Смоленская область', 'country': 'Россия', 'cc': 'RU', 'lat': 54.7818, 'lon': 32.0401, 'strike': True},
                   {'marker': '20', 'kind': 'callout', 'label': '277 км', 'sub': 'от границы'}, {'marker': '23', 'kind': 'number', 'number': '5 млрд грн', 'label': 'долг государства'}]}
F9 = S.facts(SC9)
check('«165 из 197»: сколько летело и чего — из того же сюжета', F9['3'].get('rows') == [('197', 'ударных дронов', 'drone', None, False), ('165', 'сбиты или подавлены', 'drone', None, True)], F9['3'])
sd = lambda t: S.Said([[.3 + i * .4, .6 + i * .4, w] for i, w in enumerate(t.split())], 0, 6)  # noqa: E731
q9 = {k: S.scene(F9[k], sd(t)) for k, t in (('3', 'Сбиты или подавлены 165'), ('20', 'От границы до завода минимум 277 километров'), ('23', 'Долг 5 миллиардов гривен'))}
check('сводка, расстояние на карте, деньги', [q9[k][0] for k in ('3', '20', '23')] == ['tally', 'strike', 'money'], {k: v and v[0] for k, v in q9.items()})
far = dict(F9['20'], number='900 км')
check('расстояние не сходится с картой — просто число', S.scene(far, sd('минимум 900 километров'))[0] == 'number')
W9 = [[i * 420, i * 420 + 300, w] for i, w in enumerate(re.sub(r' ?\[[0-9]+\]', '', SC9['segments'][0]['text']).split())]
at = lambda w: next(a for a, _, x in W9 if x.startswith(w))  # noqa: E731
E9 = {'words': W9, 'inserts': [{'marker': '3', 'kind': 'callout', 'at_ms': at('165'), 'dur_ms': 3000, 'path': 'x'}, {'marker': '16', 'kind': 'map', 'at_ms': at('Смоленске'), 'dur_ms': 2600, 'path': 'x'},
                               {'marker': '20', 'kind': 'callout', 'at_ms': at('Смоленске') + 900, 'dur_ms': 3000, 'path': 'x'}]}
S.clip = fake
r = S.long_put(E9, SC9, D, os.path.join(D, 'cache7'))
S.clip = clip0
check('длинный: выноска стала сводкой, а выноска поверх карты осталась выноской', [x[:2] for x in r['scenes']] == [['3', 'tally'], ['16', 'flyto']] and E9['inserts'][2]['kind'] == 'callout', r)


def shot(size, after):
    """Короткий: кадр size секунд с «277 км», после него ведущий ещё after секунд → какая сцена встала и сколько стоит."""
    G = [{'t0': 0., 't1': 2., 'layout': 'host'}, {'t0': 2., 't1': 2. + size, 'layout': 'card', 'insert': {'marker': '20', 'kind': 'card', 'path': 'x'}}, {'t0': 2. + size, 't1': 2. + size + after, 'layout': 'host'}]
    S.clip = fake
    S.put(G, {'facts': {'20': dict(F9['20'])}, 'words': [[1.2 + i_ * .4, 1.5 + i_ * .4, w] for i_, w in enumerate('От границы до завода минимум 277 километров и это много'.split())]}, os.path.join(D, 'cache7'))
    S.clip = clip0
    return (G[1].get('insert') or {}).get('scene'), round(G[1]['t1'] - G[1]['t0'], 1)


q, w_ = shot(3., 9.), shot(2.4, 2.1)
check('короткий: есть время — карта удара, нет — просто число', q[0] == 'strike' and q[1] > 4 and w_[0] == 'number', (q, w_))

o_, w_ = S.outro(D, os.path.join(D, 'cache7'), 2.0)
pr = subprocess.run(['ffprobe', '-v', 'error', '-count_frames', '-show_entries', 'stream=width,height,nb_read_frames', '-of', 'csv=p=0', o_], capture_output=True, text=True).stdout.strip()
check('«Финал»: ролик 16:9 нужной длины и звук', pr == '1920,1080,60' and os.path.getsize(w_) > 1000, (pr, w_))

print('ИТОГ: ' + ('всё хорошо' if ok else 'есть ошибки'))
sys.exit(0 if ok else 1)
