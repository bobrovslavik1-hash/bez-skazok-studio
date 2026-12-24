"""Короткие новости: большие перечитки (24.12, задача 83, takes.py). Прочитал весь текст два раза подряд, бросил и начал сначала, после концовки
перечитал кусок из середины, перечитал только мнение своими словами — в ролике один раз каждая фраза, в порядке сценария.
Слова и ритм — из настоящей записи 10.12 (сборка rehearse.compose, как у репетиции); три длинные записи целиком — проверка, что в обычные мелкие
дубли этот разбор не вмешивается. Сборка в новом порядке — на настоящем ffmpeg: кадры и звук на своих местах.
Запуск: python3 worker/tests/vertical_takes_test.py"""
import difflib
import glob
import gzip
import json
import os
import subprocess
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..'))
import takes as K  # noqa: E402
import vertical as V  # noqa: E402
import vertical_stand as S  # noqa: E402

fails = 0
tmp = tempfile.mkdtemp(prefix='vtk_')


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)) if extra != '' else ''))
    fails += 0 if cond else 1


def shift(ws, ms):
    return [[a + ms, b + ms, t] for a, b, t in ws]


def join(*parts, gap=2500):
    out = []
    for p in parts:
        out += shift(p, (out[-1][1] + gap - p[0][0]) if out else 0)
    return out


def say(txt, d=350):
    return [[i * d, (i + 1) * d - 60, w] for i, w in enumerate(txt.split())]


OWN1 = ('ну смотрите я вам так скажу друзья это всё напоминает мне старый анекдот про соседа который обещал вернуть долг завтра и каждый раз завтра '
        'переносил на следующую неделю вот ровно так же выглядит эта история').split()
OWN2 = ('если честно по-моему тут всё просто обещать можно сколько угодно а делать никто не торопится помните соседа с долгом вот это оно самое и есть '
        'каждый раз на следующей неделе').split()


def own(W, txt, a, b):
    t0, d = W[a][0], (W[b - 1][1] - W[a][0]) / len(txt)
    return W[:a] + [[int(t0 + i * d), int(t0 + (i + 1) * d - 40), w + ('.' if i + 1 == len(txt) else '')] for i, w in enumerate(txt)] + W[b:]


def split(r, ws):
    return [w for a, b in (r['pieces'] if r else [(0, len(ws) - 1)]) for w in ws[a:b + 1]]


P = S.scenarios()
for nm, (W, sc) in (('текст на минуту', S.base()), ('текст на 2:40', (P['полная']['words'], P['полная']['script']))):
    toks, n = V._script_tokens(sc), len(W)
    ends = [i for i, w in enumerate(W) if w[2][-1:] in '.!?']
    st = lambda f: min(ends, key=lambda i: abs(i - n * f)) + 1  # noqa: E731 — начало фразы около доли f
    c = lambda a, b: W[int(n * a):int(n * b)]  # noqa: E731
    src = [w[2].lower() for w in W]
    # фраза из сценария (5–25 слов, прочитана почти дословно) около доли f записи
    kt, ref = K.keys([w[2] for w in W])
    pos, _ = K.path(K.keys([t[1] for t in toks])[0], kt)
    hit = {ref[j] for j, x in enumerate(pos) if x >= 0}
    good = [(a + 1, b + 1) for a, b in zip([-1] + ends, ends) if 5 <= b - a <= 25 and sum(1 for i in range(a + 1, b + 1) if i in hit) >= .85 * (b - a)]
    near = lambda f: min(good, key=lambda g: abs(g[0] - n * f))  # noqa: E731
    ph = lambda f: W[near(f)[0]:near(f)[1]]  # noqa: E731
    f0, f1 = near(.45)
    f3 = [x for x in ends if x >= f1 + 12][0] + 1
    # (запись, сколько текста должно остаться, сколько лишних слов можно, вмешиваться: True / False / None — всё равно, лишь бы вышло верно)
    cases = {
        'одно чтение': (W, 1, 0, False), 'сбивался в предложениях': (S.with_retakes(W), 1, 99, False),
        'три раза подряд': (join(W, W, W), 1, 0, True), 'дважды, второй раз бросил на середине': (join(W, say('ладно ещё разок'), c(0, .5)), .97, 0, True),
        'перечитал начало в конце': (join(W, say('ещё раз начало'), c(0, .25)), .97, 0, True),
        'перечитал середину в конце': (join(W, say('середину ещё раз'), c(.4, .6)), .97, 0, True),
        'перечитал начало и середину': (join(W, say('ещё раз'), c(0, .2), say('и вот это'), c(.5, .7)), .97, 0, True),
        'вернулся к началу и продолжил с того же места': (join(W[:st(.6)], say('начало ещё раз'), W[:st(.2)], W[st(.6):]), .97, 0, True),
        'перечитал один сюжет дважды в конце': (join(W, say('ещё раз'), W[st(.3):st(.5)], say('и ещё'), W[st(.3):st(.5)]), .97, 0, True),
        'дважды, во второй раз пропустил сюжет': (join(W, W[:st(.3)] + W[st(.5):]), .97, 0, True),
        'перечитал одну фразу в конце': (join(W, say('ещё раз'), ph(.35)), .97, 0, True), 'две разные фразы в конце': (join(W, ph(.2), ph(.6)), .97, 0, True),
        'вернулся на фразу назад и пошёл дальше': (join(W[:f3], W[f0:f1], W[f3:], gap=1200), .97, 0, True)}
    if n > 250:            # трёхминутка: вторая попытка дальше, чем смотрит plan.py
        cases.update({'два раза подряд': (join(W, W), 1, 0, True), 'бросил на 80 %, начал заново': (join(c(0, .8), say('блядь ещё раз с начала'), W), 1, 0, True),
                      'между попытками болтал': (join(W[:st(.55)], say('слушай а сколько там времени уже ладно давай сначала собака опять лает'), W), 1, 0, True)})
    bad = []
    for name, (words, keep, more, act) in cases.items():
        ws = [[a / 1000, b / 1000, t] for a, b, t in words]
        r = K.find(toks, ws)
        said = [w[2].lower() for w in split(r, ws)]
        m = sum(b.size for b in difflib.SequenceMatcher(None, src, said, autojunk=False).get_matching_blocks())
        if (act is not None and bool(r) != act) or m < keep * len(src) or len(said) - m > more:
            bad.append((name, 'разобрал' if r else 'не вмешался', f'{m / len(src):.0%}', len(said) - m, r and r['pieces']))
    check(not bad, f'{nm}: {len(cases)} способов перечитать — каждая фраза один раз и по порядку', bad)
    # мнение своими словами: берём сказанное последним
    a, b = st(.70), st(.82)
    A, B = own(W, OWN1, a, b), own(W, OWN2, a, b)
    res = {}
    for name, words in (('перечитал мнение и концовку', join(A, say('мнение ещё раз'), B[a:])), ('перечитал другой сюжет', join(A, say('так ещё раз второй'), W[st(.2):st(.4)])),
                        ('прочитал всё дважды', join(A, B, say('ну вот'))) if n > 250 else ('одно чтение', A)):
        ws = [[x / 1000, y / 1000, t] for x, y, t in words]
        txt = ' '.join(w[2] for w in split(K.find(toks, ws), ws))
        res[name] = ('соседа который' in txt) * 1 + ('сколько угодно' in txt) * 2
    want = {'перечитал мнение и концовку': 2, 'перечитал другой сюжет': 1, 'прочитал всё дважды': 2, 'одно чтение': 1}
    check(all(want[k] == x for k, x in res.items()), f'{nm}: мнение своими словами — одно, последнее', res)

real = {}
for f in sorted(glob.glob(os.path.join(HERE, '..', '..', 'n8n', 'tests', 'data_*.json.gz'))):
    d = json.load(gzip.open(f))
    r = K.find(V._script_tokens(d['script']), [[a / 1000, b / 1000, t] for a, b, t in d['words']])
    real[os.path.basename(f)[5:15]] = r and r['pieces']
check(len(real) >= 3 and not any(real.values()), 'настоящие записи по 24–36 минут с обычными дублями: не вмешиваемся', real)

# ---------- сборка записи в порядке сценария ----------
host = os.path.join(tmp, 'host.mp4')
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', "color=c=0x202020:s=180x320:r=30:d=24,drawbox=c=white:t=fill:enable='eq(mod(n,15),0)'",
                '-f', 'lavfi', '-i', "sine=f=1000:r=48000:d=24,volume='if(lt(mod(t,0.5),0.03),1,0)':eval=frame", '-c:v', 'libx264', '-preset', 'ultrafast', '-qp', '10',
                '-g', '30', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', host], check=True)
cuts = [(37, 200), (401, 533), (233, 400), (560, 719)]
out = K.build(host, cuts, os.path.join(tmp, 'takes.mov'), V.sh)
raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', out, '-vf', 'scale=8:8,format=gray', '-f', 'rawvideo', '-fps_mode', 'passthrough', '-'], capture_output=True, check=True).stdout
lum = np.frombuffer(raw, np.uint8).reshape(-1, 64).mean(axis=1)
left = [f for a, b in cuts for f in range(a, b)]
check(len(lum) == len(left) and [int(i) for i in np.nonzero(lum > 128)[0]] == [i for i, f in enumerate(left) if f % 15 == 0], 'куски в новом порядке — кадр в кадр', (len(lum), len(left)))
def pcm(path):
    r = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-ac', '1', '-ar', '48000', '-f', 's16le', '-'], capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.int16).astype(float)


A, B, at, off = pcm(host), pcm(out), 0, []
for f0, f1 in cuts:      # звук куска напротив того же места исходной записи: сдвиг, при котором они совпадают лучше всего
    x, y, k = A[f0 * 1600:f1 * 1600], B[at:at + (f1 - f0) * 1600], (f1 - f0) * 1600 - 6000
    off.append(max(range(-1600, 1601, 4), key=lambda q: float(np.dot(x[3000:3000 + k], y[3000 + q:3000 + q + k]))))
    at += (f1 - f0) * 1600
check(len(B) == len(left) * 1600 and not any(off), 'звук кусков — отсчёт в отсчёт', f'сдвиг {off}')
left_files = [x for x in os.listdir(tmp) if x.startswith('take_') or x == 'takes.txt']
check(not left_files, 'за собой убрали', left_files)

# ---------- вход монтажа: retell ----------
W, sc = P['полная']['words'], P['полная']['script']
aai = lambda words: [{'start': int(a), 'end': int(b), 'text': t} for a, b, t in words]  # noqa: E731
base = {'script': sc, 'prepared': {'proxy': host, 'face': None}, 'direction': {'cut_retakes': 'TRUE', 'cut_pauses': 'TRUE', 'fx_script_align': 'TRUE'}}
j = V.retell(dict(base, words=aai(W)), tmp)
check(j['takes'] == {} and j['words'] == aai(W), 'одно чтение — запись и слова как были')
two = join(W, say('ещё раз'), W)
j = V.retell(dict(base, words=aai(two)), tmp)
check(len(j['words']) == len(W) and j['prepared']['proxy'] == host and 'lead' in j['takes'] and j['takes']['note'], 'прочитал дважды — та же запись, слова второго чтения', j['takes'])
check(V.retell(j, tmp) is j, 'второй раз не разбирает')
off = V.retell(dict(base, words=aai(two), direction={'cut_retakes': 'FALSE'}), tmp)
check(off['takes'] == {} and len(off['words']) == len(two), '«Вырезать дубли» выключено — ничего не трогаем')
built = []
K.build, keep_build = (lambda src, cuts, out, sh, fps=30, step=None: built.append((src, cuts)) or subprocess.run(['cp', host, out], check=True) or out), K.build
mid = join(W, say('середину ещё раз'), W[int(len(W) * .4):int(len(W) * .6)])
j = V.retell(dict(base, words=aai(mid)), tmp)
t = [w['start'] for w in j['words']]
check(len(built) == 1 and j['prepared']['proxy'].endswith('takes.mov') and os.path.isfile(j['takes']['audio']) and t == sorted(t), 'перечитал середину — запись собрана заново, слова по порядку', j['takes']['note'])


def broken(*a, **k):
    raise RuntimeError('ffmpeg упал')


K.build = broken
j = V.retell(dict(base, words=aai(mid)), tmp)
check(j['takes'].get('error') and len(j['words']) == len(mid) and j['prepared']['proxy'] == host, 'сборка не вышла — монтаж как раньше', j['takes'])
K.build = keep_build
check(V.auto_notes({}, {}, {'note': 'Перечитывал'})[0] == 'Перечитывал', 'в сообщении с превью — что сделано с перечиткой')
# ---------- новый файл доезжает до сервера ----------
W_ = os.path.join(HERE, '..')
copied = ' '.join(ln for ln in open(os.path.join(W_, 'Dockerfile'), encoding='utf-8') if ln.startswith('COPY')).split()
lost = [f for f in sorted(os.listdir(W_)) if f.endswith('.py') and f not in copied]
check(not lost, 'все модули сервера монтажа есть в образе (worker/Dockerfile)', lost)
print('ИТОГ:', 'всё хорошо' if not fails else f'ошибок: {fails}')
sys.exit(1 if fails else 0)
