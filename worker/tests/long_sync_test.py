"""Длинные новости: писк — на мате, «Радар» — на стыке тем, губы — вместе с голосом, сколько бы склеек ни было (24.12, задача 83).
План считает время в миллисекундах, а ролик режется по кадрам: на каждой склейке набегала разница. На выпуске 24.12 (65 кусков) к концу писк
отставал от мата на полсекунды: слово слышно, запикано соседнее. И громкость выключалась порциями по 0,1 с: начало мата было слышно под писком. Настоящий монтаж (do_render, куски по склейкам, вклейки под «Радар») на
синтетике: белый каждый 15-й кадр и сигнал 2,5 кГц на нём, на «матах» — тон 400 Гц. Замер готового ролика и шортса из него.
Запуск: python3 worker/tests/long_sync_test.py"""
import os
import random
import subprocess
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
os.environ.setdefault('MEDIA_DIR', tempfile.mkdtemp(prefix='lsync_'))
os.environ.setdefault('STATE_DIR', tempfile.mkdtemp(prefix='lsync_s_'))
import app  # noqa: E402

fails, SR, GAP = 0, 48000, 1700


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)) if extra != '' else ''))
    fails += 0 if cond else 1


# ---------- план: куски с границами мимо сетки кадров, вклейки на стыках, маты ----------
random.seed(11)
keep, t = [], 400
while t < 176000:
    b = t + random.randint(17, 39) * 100 + random.choice((0, 10, 20, 50, 50, 70))      # как в настоящем плане: кратно 10 мс; …50 мс — ровно
    keep.append((t, b))                                                                # посередине между кадрами, тут округление и расходилось
    t = b + random.randint(2, 7) * 100 + random.choice((0, 10, 30, 50, 50, 80))
RAW_S = keep[-1][1] / 1000 + 2


def to_out(r):
    acc = 0
    for a, b in keep:
        if r <= b:
            return acc + max(0, r - a)
        acc += b - a
    return acc


joints = [keep[i][0] for i in (len(keep) // 4, len(keep) // 2, len(keep) * 4 // 5)]      # записи: с этого места — новая тема
gaps = [to_out(j) for j in joints]
final_ms = lambda r: to_out(r) + GAP * sum(1 for j in joints if r >= j)  # noqa: E731
mats = [(a + 500, a + 900) for a, b in keep[3::4] if b - a > 1500]          # 0,4 с мата через полсекунды после начала куска
words = []
for a, b in keep:
    for r in range(a + 60, b - 420, 480):
        if not any(r < y + 60 and r + 400 > x - 60 for x, y in mats):
            words.append([final_ms(r), final_ms(r + 400), 'слово'])
words += [[final_ms(x), final_ms(y), 'блядь'] for x, y in mats]
words.sort()
# шортс: куски 20–31 подряд (время слов — от начала шортса, как в плане)
part = keep[20:32]


def in_short(r):
    acc = 0
    for a, b in part:
        if a <= r <= b:
            return acc + r - a
        acc += b - a


short = {'name': 'short1', 'ranges': [{'in_ms': a, 'out_ms': b} for a, b in part],
         'words': [{'s': x, 'e': y, 'w': w} for x, y, w in sorted(
             [[in_short(x), in_short(y), 'блядь'] for x, y in mats if part[0][0] <= x <= part[-1][1]] +
             [[in_short(a + 60), in_short(a + 420), 'слово'] for a, b in part])]}
edl = {'keep': [{'in_ms': a, 'out_ms': b} for a, b in keep], 'inserts': [], 'words': words, 'srt': '', 'gaps': [{'at_ms': g, 'dur_ms': GAP} for g in gaps],
       'duration_ms': sum(b - a for a, b in keep), 'bumpers': False, 'cta': False, 'sfx': False, 'zoom': 'off', 'denoise': False, 'bleep': True, 'soft_cuts': True,
       'chunk_s': 40, 'chunk_cache': True, 'chunk_by_cuts': True, 'shorts': [short], 'shorts_layout': 'crop', 'file_check': False}

# ---------- запись ----------
ep = 'lsync-a'
raw = os.path.join(app.epdir(ep), 'raw.mp4')
n = int(RAW_S * SR)
x, tt = np.zeros(n, np.float32), np.arange(int(0.03 * SR)) / SR
tick = 0.5 * np.sin(2 * np.pi * 2500 * tt)
for k in range(0, int(RAW_S * 30), 15):
    if not any(a - 40 <= k * 1000 / 30 <= b + 10 for a, b in mats) and k * 1600 + len(tick) < n:
        x[k * 1600:k * 1600 + len(tick)] += tick
for a, b in mats:
    i, j = a * SR // 1000, b * SR // 1000
    x[i:j] += 0.4 * np.sin(2 * np.pi * 400 * np.arange(j - i) / SR)
wav = os.path.join(app.epdir(ep), 'raw.wav')
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'f32le', '-ar', str(SR), '-ac', '1', '-i', '-', wav], input=x.tobytes(), check=True)
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', f"color=c=0x202020:s=640x360:r=30:d={RAW_S:.3f},drawbox=c=white:t=fill:enable='eq(mod(n,15),0)'", '-i', wav,
                '-c:v', 'libx264', '-preset', 'ultrafast', '-qp', '12', '-g', '30', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', '-shortest', raw], check=True)


# ---------- замер ----------
def band(x, hz, w=960, step=120):
    """Громкость частоты hz по времени: окно 20 мс, шаг 2,5 мс."""
    c = x * np.exp(-2j * np.pi * hz * np.arange(len(x)) / SR)
    s = np.concatenate([[0], np.cumsum(c)])
    return np.abs(s[w::step][:(len(x) - w) // step + 1] - s[:-w:step][:(len(x) - w) // step + 1]) / w


def measure(path):
    r = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-vf', 'crop=iw/3:ih/3:0:0,scale=8:8,format=gray', '-f', 'rawvideo', '-fps_mode', 'passthrough', '-'], capture_output=True, check=True)
    lum = np.frombuffer(r.stdout, np.uint8).reshape(-1, 64).mean(axis=1)
    y = np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-ac', '1', '-ar', str(SR), '-f', 's16le', '-'], capture_output=True, check=True).stdout, np.int16) / 32768.0
    return [int(i) for i in np.nonzero(lum > 128)[0]], len(lum), y


def nb_real(path):
    return int(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v', '-count_frames', '-show_entries', 'stream=nb_read_frames', '-of', 'csv=p=0', path],
                              capture_output=True, text=True, check=True).stdout.strip().strip(','))


def frames(ms):
    return (ms * 60 + 1000) // 2000      # до ближайшего кадра, ровно посередине — вверх (как app.grid)


def expect(keep, joints=()):
    """Где что должно стоять: куски по сетке кадров, вклейка — ровно на стыке. → белые кадры [(место, кадр записи)], куски, длина."""
    want, spans, at = [], [], 0
    for a, b in keep:
        at += round(GAP * 30 / 1000) if a in joints else 0
        want += [(at + f - frames(a), f) for f in range(frames(a), frames(b)) if f % 15 == 0]
        spans.append((at, a, b))
        at += frames(b) - frames(a)
    return want, spans, at


near = lambda xs, v: min(xs, key=lambda q: abs(q - v)) - v if len(xs) else 9e9  # noqa: E731


def verify(path, keep, joints, mats, what):
    want, spans, total = expect(keep, joints)
    white, nf, y = measure(path)
    inner = [(o, f) for o, f in want if any(frames(a) + 2 <= f <= frames(b) - 3 for a, b in keep)]
    ev = [abs(near(white, o)) for o, _ in inner]
    check(abs(nf - total) <= 2 and max(ev) <= 1, f'{what}: картинка по плану', f'кадров {nf} из {total}, белые кадры мимо до {max(ev)} к.')
    tk = band(y, 2500)
    on = np.nonzero(tk > 0.35 * np.percentile(tk, 99.5))[0]
    ticks = [i * 120 / SR + 0.01 for k, i in enumerate(on) if k == 0 or i - on[k - 1] > 12]
    ea = [abs(near(ticks, o / 30 + 0.005)) for o, f in inner if not any(x - 60 <= f * 1000 / 30 <= y_ + 30 for x, y_ in mats)]
    check(max(ea) < 0.030, f'{what}: голос по плану и вместе с картинкой' + (', паузы под «Радар» — ровно на стыке' if joints else ''), f'сигналов {len(ea)}, мимо до {1000 * max(ea):.0f} мс')
    lo, hi, bad = band(y, 400), band(y, 1000), []
    ref = np.percentile(hi, 99.5)
    place = lambda ms: next(((s + (ms * 30 / 1000 - frames(a))) / 30 for s, a, b in spans if a <= ms <= b), None)  # noqa: E731
    for a, b in mats:
        i, j = int(place(a) * SR / 120), int(place(b) * SR / 120)
        open_ = float(np.mean(lo[i:j - 8] > 0.12 * ref)) * (b - a)
        if open_ > 5:
            bad.append((f'{place(a):.0f} с', f'слышно {open_:.0f} из {b - a} мс'))
    check(len(mats) and not bad, f'{what}: писк закрывает мат целиком ({len(mats)} слов)', bad)


res = app.do_render(ep, edl)
check(res['chunks']['mode'] == 'cuts' and res['chunks']['chunks'] >= 3, 'монтаж кусками, как у выпуска', (len(keep), 'склеек', res['chunks']['chunks'], 'куска'))
out_ = app.epdir(ep, 'out')
verify(os.path.join(out_, 'final.mp4'), keep, joints, mats, 'выпуск')
verify(os.path.join(out_, 'short1.mp4'), part, (), [m for m in mats if part[0][0] <= m[0] <= part[-1][1]], 'шортс')
# сервер сам видит, если картинка и голос разошлись: по числу кадров в кусках
check(res['chunks']['lag_ms'] == 0, 'самопроверка: кадров в кусках столько же, сколько в звуке', res['chunks']['lag_ms'])
nb = app.nb_frames
app.nb_frames = lambda path: nb(path) - (2 if os.sep + 'chunks' + os.sep in path else 0)      # будто каждый кусок на два кадра короче, и собрать заново не помогает
again = app.do_render(ep, dict(edl, shorts=[], file_check=True))
app.nb_frames = nb
check(again['chunks']['lag_ms'] <= -100 and any('губы' in x for x in again['file_check']['warn']),
      'самопроверка: разошлись — в проверке файла строка «губы расходятся с голосом»', again['file_check']['warn'])


# 28.12: в записи телефона картинка началась на 2 с позже звука — первый кусок вышел на 60 кадров короче, и губы ушли вперёд до конца ролика
late, src = 'lsync-late', raw
lraw = os.path.join(app.epdir(late), 'raw.mp4')
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-itsoffset', '2', '-ss', '2', '-i', src, '-i', src, '-map', '0:v', '-map', '1:a', '-c', 'copy', lraw], check=True)
lkeep = [(0, keep[0][1])] + keep[1:]
d0 = keep[0][0]
ledl = dict(edl, episode_id=late, keep=[{'in_ms': a, 'out_ms': b} for a, b in lkeep], shorts=[], file_check=True, gaps=[dict(g, at_ms=g['at_ms'] + d0) for g in edl.get('gaps') or []],
            words=[[w[0] + d0, w[1] + d0] + list(w[2:]) for w in edl['words']])
r = app.do_render(late, ledl)
check(r['chunks']['lag_ms'] == 0 and not r['chunks'].get('mended') and not any('губы' in x for x in r['file_check']['warn']), 'картинка в записи началась позже звука — кадров столько же, сколько голоса',
      (r['chunks']['lag_ms'], r['chunks'].get('mended'), r['file_check']['warn']))
verify(os.path.join(app.epdir(late, 'out'), 'final.mp4'), lkeep, joints, mats, 'картинка позже звука')
clip, lite = os.path.join(app.epdir(late), 'clip.mp4'), os.path.join(app.epdir(late), 'lite.mp4')
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', lraw, '-t', '6', '-c', 'copy', clip], check=True)
app.sh(app.light_cmd(['-i', clip], app.probe(clip), lite))
check(abs(nb_real(lite) - 180) <= 3, 'лёгкая копия такой записи — с картинкой с нуля', nb_real(lite))


# 28.12: первый кусок выпуска вышел на 60 кадров короче, FFmpeg ошибки не сказал — губы ушли на 2 с вперёд до конца ролика
def cut(path, k=60):
    """Кусок без последних k кадров — как вышло 28.12."""
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', path, '-frames:v', str(nb(path) - k), '-c:v', 'libx264', '-preset', 'ultrafast', '-qp', '12', '-an', path + '.cut.mp4'], check=True)
    os.replace(path + '.cut.mp4', path)


cd = os.path.join(out_, 'chunks')
one = dict(edl, shorts=[], file_check=True)
first = next(os.path.join(cd, f) for f in sorted(os.listdir(cd)) if f.endswith('.mp4'))
cut(first)
r = app.do_render(ep, one)
m = r['chunks'].get('mended') or []
check(len(m) == 1 and m[0][2] - m[0][1] == 60 and m[0][3] == m[0][2] and m[0][4] == 'собран ещё раз' and r['chunks']['lag_ms'] == 0 and not any('губы' in x or 'последний кадр' in x for x in r['file_check']['warn']),
      'готовый кусок короче голоса — собран ещё раз, губы на месте', (m, r['chunks']['lag_ms'], r['file_check']['warn']))
verify(os.path.join(out_, 'final.mp4'), keep, joints, mats, 'после починки куска')
sh0, left = app.sh, {}


def short_sh(times):
    """FFmpeg, который первые times раз отдаёт кусок без последних 60 кадров — и молчит."""
    def f(cmd, timeout=None, track=None):
        r_ = sh0(cmd, timeout, track)
        o = str(cmd[-1])
        if '-filter_complex_script' in cmd and os.sep + 'chunks' + os.sep in o and left.setdefault(o.split('.mp4')[0], times) > 0 and o.split('.mp4')[0] == min(left):
            left[o.split('.mp4')[0]] -= 1
            cut(o)
        return r_
    return f


for times, how in ((1, 'собран ещё раз'), (2, 'дотянут последним кадром')):
    for f in os.listdir(cd):
        os.remove(os.path.join(cd, f))
    left.clear()
    app.sh = short_sh(times)
    r = app.do_render(ep, dict(one, par=0))
    app.sh = sh0
    m = r['chunks'].get('mended') or []
    check(m and all(q[3] == q[2] and q[4] == how for q in m) and r['chunks']['lag_ms'] == 0 and any('последний кадр' in x for x in r['file_check']['warn']) == (times == 2),
          f'FFmpeg отдал короткий кусок {times} раз — {how}', (m, r['chunks']['lag_ms'], r['file_check']['warn']))
for f in os.listdir(cd):
    os.remove(os.path.join(cd, f))
fine = app.do_render(ep, dict(edl, shorts=[], file_check=True))
check(fine['chunks']['lag_ms'] == 0 and not any('губы' in x for x in fine['file_check']['warn']), 'самопроверка: всё на месте — лишней строки нет', fine['file_check']['warn'])
print('ИТОГ:', 'всё хорошо' if not fails else f'ошибок: {fails}')
sys.exit(1 if fails else 0)
