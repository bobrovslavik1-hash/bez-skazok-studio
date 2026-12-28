"""Губы и голос готового ролика (28.12, задача 96; worker/lips.py). Нарисованный ведущий (фон, голова, рот — по голосу) и «речь» из слогов с паузами:
ролик из кусков записи с крупностью и цветом — всё сходится; картинка в записи началась на 2 с позже звука, а ролик собран «с нуля» — стоп; мелкий сдвиг,
сдвиг в одном куске, ролик мимо плана, неподвижный ведущий, 60 кадров/с. Запуск: python3 worker/tests/lips_test.py"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..'), HERE]
import lips as L  # noqa: E402
import talker  # noqa: E402
from talker import ff, mux, talk  # noqa: E402

D = tempfile.mkdtemp(prefix='lips_')
fails = 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)[:900]) if (extra != '' and not cond) else ''), flush=True)
    fails += 0 if cond else 1


talker.start(D)
KEEP = [(1.0, 5.4), (6.2, 9.8), (10.5, 14.9), (15.6, 19.2), (20.0, 24.2), (25.0, 28.6), (29.5, 33.7), (34.4, 38.2)]


def cook(pic, out, shift=lambda i: 0.0, vf='', at=0.0, size='1280:720', rate=30):
    """Ролик из кусков KEEP: картинка берётся на shift(i) секунд позже голоса; at — и то и другое позже плана."""
    fl, lab = [], ''
    for i, (a, b) in enumerate(KEEP):
        s = shift(i) + at
        fl.append("[0:v]fps=30,trim=%.4f:%.4f,setpts=PTS-STARTPTS[v%d];[1:a]atrim=%.4f:%.4f,asetpts=PTS-STARTPTS[a%d]" % (a + s, b + s, i, a + at, b + at, i))
        lab += '[v%d][a%d]' % (i, i)
    fl.append('%sconcat=n=%d:v=1:a=1[v][a];[v]%sscale=%s,setsar=1[o];[a]highpass=90,volume=1.6,acompressor=threshold=0.2:ratio=4[z]' % (lab, len(KEEP), vf, size))
    ff('-i', pic, '-i', os.path.join(D, 'v.wav'), '-filter_complex', ';'.join(fl), '-map', '[o]', '-map', '[z]', '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '23', '-c:a', 'aac', out)


def free():
    out, T = [], 0.0
    for a, b in KEEP:
        out.append((T, a, b - a))
        T += b - a
    return out


J = lambda n: os.path.join(D, n)  # noqa: E731
talk(J('p.mp4'), 1280, 720)
mux(J('p.mp4'), J('rec.mp4'))
mux(J('p.mp4'), J('late.mp4'), off=2.0)
S = (L.small(1280, 720), L.small(1280, 720))
P = L.choose(free(), 7)
check(len(P) >= 6 and all(any(a <= t and t + L.WIN_S <= b for a, b in KEEP) for _T, t in P), 'места: в разных частях ролика, каждое внутри одного куска', P)

cook(J('p.mp4'), J('ok.mp4'))
r = L.lips(J('ok.mp4'), J('rec.mp4'), P, S)
q = L.verdict(r)
check(q['ok'] >= 6 and all(abs(p['lag']) <= 40 and abs(p['pic']) <= 40 for p in r if p.get('ok')) and not q['stop'] and not q['warn'], 'всё сходится — молчит', (q, r))

cook(J('p.mp4'), J('zoom.mp4'), vf='crop=iw/1.18:ih/1.18:iw*0.07:ih*0.04,eq=contrast=1.12:brightness=0.03:saturation=1.2,')
r = L.lips(J('zoom.mp4'), J('rec.mp4'), P, S)
q = L.verdict(r)
check(q['ok'] >= 6 and all(abs(p['lag']) <= 40 for p in r if p.get('ok')) and not q['stop'], 'крупность и цвет не мешают', (q, r))

r = L.lips(J('ok.mp4'), J('late.mp4'), P, S)
q = L.verdict(r)
check(q['ok'] >= 5 and not q['stop'] and all(abs(p['lag']) <= 40 for p in r if p.get('ok')), 'картинка в записи началась на 2 с позже, ролик собран верно — молчит', (q, r))

# ошибка 28.12: кадры записи считали с нуля, без времени в файле — картинка на 2 с раньше голоса
cook(J('p.mp4'), J('bad.mp4'), shift=lambda i: 2.0)
r = L.lips(J('bad.mp4'), J('late.mp4'), P, S)
q = L.verdict(r)
check(q['stop'] and 'раньше голоса на 2,0 с' in q['stop'][0] and q['lag_ms'] == 2000, 'ошибка 28.12: губы на 2 с впереди голоса — стоп', (q, r))

cook(J('p.mp4'), J('bit.mp4'), shift=lambda i: -.2 if i >= 4 else 0.0)
r = L.lips(J('bit.mp4'), J('rec.mp4'), P, S)
q = L.verdict(r)
check(q['stop'] and 'позже голоса на 0,2 с' in q['stop'][0], 'вторая половина отстаёт на 0,2 с — стоп', (q, r))

cook(J('p.mp4'), J('one.mp4'), shift=lambda i: .5 if i == 3 else 0.0)
r = L.lips(J('one.mp4'), J('rec.mp4'), L.choose(free(), 8), S)
q = L.verdict(r)
check(not q['stop'] and q['warn'] and '0,5 с' in q['warn'][0], 'один кусок съехал — «проверь» с местом', (q, r))

cook(J('p.mp4'), J('plan.mp4'), at=.6)
r = L.lips(J('plan.mp4'), J('rec.mp4'), P, S)
q = L.verdict(r)
check(q['stop'] and 'впереди плана на 0,6 с' in q['stop'][-1] and 'губы' not in q['stop'][0], 'ролик целиком мимо плана — стоп: вставки не на своих словах', (q, r))

q = L.verdict([{'t': 5, 'ok': True, 'lag': 0, 'snd': 0}, {'t': 9, 'ok': True, 'lag': 33, 'snd': 0}, {'t': 19, 'ok': True, 'lag': 0, 'snd': 0}], base=2000)
check(q['stop'] and '2,0 с' in q['stop'][0], 'сдвиг уже в копии записи складывается', q)

talk(J('s.mp4'), 1280, 720, still=True)
mux(J('s.mp4'), J('srec.mp4'))
cook(J('s.mp4'), J('still.mp4'), shift=lambda i: 1.0)
r = L.lips(J('still.mp4'), J('srec.mp4'), P, S)
q = L.verdict(r)
check(q['ok'] == 0 and not q['stop'] and not q['warn'], 'ведущий не шевелится — не выдумывает', (q, r))

# вертикальный кадр, запись 60 кадров/с, снизу субтитры
KEEP = KEEP[:5]
talk(J('v.mp4'), 540, 960, fps=60, seed=9)
mux(J('v.mp4'), J('vrec.mp4'))
cook(J('v.mp4'), J('vok.mp4'), size='540:960', vf='drawbox=x=40:y=ih*0.72:w=iw-80:h=90:color=white:t=fill,')
r = L.lips(J('vok.mp4'), J('vrec.mp4'), L.choose(free(), 5), (L.small(540, 960), L.small(540, 960)), box=(.06, .1, .94, .62))
q = L.verdict(r)
check(q['ok'] >= 4 and not q['stop'] and all(abs(p['lag']) <= 40 for p in r if p.get('ok')), 'вертикальный, запись 60 кадров/с', (q, r))

b = L.subtract([(0.0, 10.0, 8.0), (8.0, 30.0, 4.0)], [(2.0, 4.0), (7.5, 9.0)], pad=0)
check(b == [(0.0, 10.0, 2.0), (4.0, 14.0, 3.5), (9.0, 31.0, 3.0)], 'места под вставками не берём', b)
# ---------- уши: слова субтитров против услышанного ----------
W = 'сегодня ночью снова был удар по городу есть попадание в дом рядом со школой пострадали четыре человека среди них ребёнок спасатели работают на месте до утра'.split()
sub = [(1 + i * .42, 1 + i * .42 + .36, w) for i, w in enumerate(W)]
got = lambda d=0.0, skip=(), more=(): sorted([{'text': w, 'start': int((a + d) * 1000), 'end': int((b + d) * 1000)} for i, (a, b, w) in enumerate(sub) if i not in skip] + list(more), key=lambda g: g['start'])  # noqa: E731
Z = [(0.0, 14.0)]
r = L.compare(sub, got(), Z)
check(not r['stop'] and not r['warn'] and r['heard'] == 1.0 and r['shift_ms'] == 0, 'слышно то же, что написано, — молчит', r)
r = L.compare(sub, got(.4), Z)
check(not r['stop'] and 'субтитры раньше слов на 0,4 с' in ''.join(r['warn']), 'субтитры на 0,4 с раньше слов — «проверь»', r)
r = L.compare(sub, got(2.1), Z)
check('субтитры раньше слов на 2,1 с' in ''.join(r['stop']), 'субтитры на 2 с раньше слов — стоп', r)
r = L.compare(sub, got(skip=range(18, 25)), Z, add=1.0)
check(r.get('mute') and 'которых не слышно' in ''.join(r['warn']) and r['mute'][0][0] == round(sub[18][0] + 1, 1), 'слова в субтитрах, которых в ролике нет (хвост непрочитанного сюжета)', r)
r = L.compare(sub[:5] + [(sub[5][0], sub[5][1], 'б****')] + sub[6:], got(skip=(5,)), Z)
check(not r['warn'], 'запиканное слово не слышно — так и надо', r)
r = L.compare(sub, got(more=[{'text': 'блядь,', 'start': 13000, 'end': 13400}]), Z)
check('слышен мат: 0:13' in ''.join(r['warn']), 'мат без писка — слышно', r)
r = L.compare(sub, got(skip=(4, 9, 10, 17)), Z)
check(not r['warn'] and not r['stop'], 'отдельные нерасслышанные слова — не повод', r)
w = L.windows(1500, [(100, 100.5), (701, 701.4)])
check(L.windows(178) == [(0.0, 178.0)] and sum(b - a for a, b in w) <= 240 and any(a <= 98 and b >= 102 for a, b in w) and all(x[1] < y[0] for x, y in zip(w, w[1:])), 'короткий слушаем весь, длинный — местами и у каждого писка', w)
print('ИТОГ: ' + ('всё хорошо' if not fails else 'ошибок %d' % fails))
sys.exit(1 if fails else 0)
