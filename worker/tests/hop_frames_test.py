"""«Перелёт» идёт кадр в кадр (27.12, задача 91): ни повторов, ни пропусков — одним заходом, по кускам и когда граница куска попала на переход.
Вместо настоящего ролика — кадры с номером (две половины разной яркости): по готовому видео видно, какой кадр перехода стоит в каком кадре выпуска.
Длинный: три режима сборки (одним заходом; куски по времени; куски по склейкам записи — так собираются выпуски); короткий — переход на стыке кусков.
Запуск: python3 worker/tests/hop_frames_test.py (нужны ffmpeg, numpy, Pillow; без сети, базы и gcc)."""
import gzip, json, os, subprocess, sys, tempfile, types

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
import app, hop, vertical  # noqa: E401,E402

ok = True


def check(name, cond, extra=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra != '' and not cond else ''), flush=True)
    ok = ok and bool(cond)


def run(cmd, **k):
    subprocess.run(cmd, check=True, capture_output=True, **k)


# ---------- вместо «Перелёта» — номера кадров ----------
D = tempfile.mkdtemp()
M, LO, STEP = 12, 24, 18          # номер = M · правая половина + левая; яркость половины = LO + STEP · цифра


def numbered(W, H, n, name):
    mov, wav = os.path.join(D, name + '.mov'), os.path.join(D, name + '.wav')
    if not os.path.isfile(mov):
        row = lambda k: bytes([LO + STEP * (k % M)]) * 96 + bytes([LO + STEP * (k // M)]) * 96  # noqa: E731
        raw = b''.join(row(k) * 36 for k in range(n))
        run(['ffmpeg', '-y', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '64x36', '-r', '30', '-i', '-', '-vf', 'scale=%d:%d:flags=neighbor:out_color_matrix=bt709:out_range=tv,format=yuva444p10le' % (W, H),
             '-c:v', 'prores_ks', '-profile:v', '4444', '-alpha_bits', '8', '-colorspace', 'bt709', '-color_range', 'tv', mov], input=raw)
        run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo', '-t', '%.3f' % (n / 30), '-c:a', 'pcm_s16le', wav])
    return mov, wav


def fake_clip(j, cache, note=0):
    n = int(round(j.total * 30))
    return numbered(j.W, j.H, n, 'n%d_%d' % (n, j.v))


hop.clip = fake_clip
for v_, s_ in ((0, hop.INTRO_S), (0, hop.T_LEN), (1, hop.T_LEN / hop.SPEED_V)):      # заранее: переходы рисуются сразу в несколько потоков
    numbered(*((1080, 1920) if v_ else (1920, 1080)), int(round(s_ * 30)), 'n%d_%d' % (int(round(s_ * 30)), v_))
hop.make.ready = lambda: D
hop.zvuk_v = lambda: 'x'


class J(hop.Job):        # надписи и планета здесь не нужны
    def __init__(s, vert=False):
        s.v, s.W, s.H, s.M, s.L, s.T = vert, *((1080, 1920) if vert else (1920, 1080)), [], [], []
        s.speed, s.kind, s.lines = hop.SPEED_V if vert else 1.0, 0, 0

    def topic(s, p):
        s.T.append(p)
        return len(s.T) - 1

    def shot(s, *a, **k): pass
    def logo(s, *a): pass


hop.Job = J


def numbers(path, y):
    """Какой кадр перехода стоит в каждом кадре ролика: −1 — перехода нет, None — не разобрать. y — высота, где нет ни субтитров, ни плашек."""
    b = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-vf', 'crop=iw:ih/16:0:ih*%.3f,scale=8:1:flags=area:in_color_matrix=bt709,format=rgb24' % y, '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True).stdout
    q = np.frombuffer(b, np.uint8).reshape(-1, 8, 3).mean(2)
    out = []
    for lo, hi in zip(q[:, 1], q[:, 6]):
        d, e = (lo - LO) / STEP, (hi - LO) / STEP
        out.append(-1 if max(lo, hi) < 14 else int(round(e)) * M + int(round(d)) if abs(d - round(d)) < .3 and abs(e - round(e)) < .3 else None)
    return out


def wrong(num, f0, n):
    """Кадры f0 … f0+n−1 — это кадры перехода 0 … n−1? → [(какой должен, какой стоит)], где не так."""
    return [(k, num[f0 + k]) for k in range(n) if num[f0 + k] != k]


# ---------- длинный выпуск ----------
R = 21.0                                                # куски по 21 с
G = [21.0, 40.8]                                        # первая вклейка — ровно на границе куска, второй переход накрывает границу 42,0
RAW = 64.0
T = {'chapters': [{'title': 'Первая: Киев', 'anchor': 'раз два три четыре пять'}, {'title': 'Вторая: Одесса', 'anchor': 'шесть семь восемь девять десять'}, {'title': 'Третья: Львов', 'anchor': 'один одна одно одни однажды'}], 'segments': [{}, {}, {}], 'title': 'Проба', 'inserts': []}


def edl(**k):
    cuts = [0.0, 21.0, 30.0, 40.8, 42.0, 55.0, RAW]
    ins = [{'marker': 'R%d' % (i + 1), 'kind': 'stinger', 'path': '/data/media/_brand/stinger.mp4', 'at_ms': int(g * 1000) + 1700 * i, 'dur_ms': 1700, 'layout': 'full', 'badge': '', 'gap': True} for i, g in enumerate(G)]
    return dict({'keep': [{'in_ms': int(a * 1000), 'out_ms': int(b * 1000)} for a, b in zip(cuts, cuts[1:])], 'inserts': ins, 'words': [], 'srt': '', 'gaps': [{'at_ms': int(g * 1000), 'dur_ms': 1700} for g in G],
                 'duration_ms': int(RAW * 1000) + 3400, 'bumpers': True, 'stinger_intro': True, 'cta': False, 'sfx': False, 'zoom': 'off', 'denoise': False, 'bleep': False, 'shorts': [], 'file_check': False, 'host': True,
                 'brand': {'brand_color': '#111111', 'accent_color': '#E53935', 'channel': 'Проба', 'title': 'Проба'}}, **k)


def fake_frames(jobs):
    out = []
    for h_, sec, path in jobs:
        run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=0x101014:size=1920x1080:rate=30', '-t', '%.3f' % sec, '-c:v', 'libx264', '-pix_fmt', 'yuv420p', path + '.mp4'])
        out.append(path + '.mp4')
    return out


app.render_frames = app.render_frames_cached = fake_frames
rec = os.path.join(D, 'raw.mp4')
run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=black:size=640x360:rate=30:duration=%g' % RAW, '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo', '-t', '%g' % RAW, '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', rec])
nI, nH = int(round(hop.INTRO_S * 30)), int(round(hop.T_LEN * 30))
for name, what, kw in (('one', 'одним заходом', {'chunk_s': 0}), ('acc', 'куски по времени', {'chunk_s': R}), ('cuts', 'куски по склейкам, как у выпусков', {'chunk_s': R, 'chunk_cache': True, 'chunk_by_cuts': True})):
    ep = 'news-20261227-1500-' + name
    os.link(rec, os.path.join(app.epdir(ep), 'raw.mp4')) if not os.path.exists(os.path.join(app.epdir(ep), 'raw.mp4')) else None
    with gzip.open(os.path.join(app.epdir(ep), app.PLAN_IN_FILE), 'wt', encoding='utf-8') as f:
        json.dump({'ep': {'id': ep, 'direction_id': 'news', 'script': json.dumps(T, ensure_ascii=False)}, 'dirs': [{'id': 'news', 'name': 'Проба', 'fx_hop': 'TRUE'}]}, f, ensure_ascii=False)
    r = app.do_render(ep, edl(**kw))
    num = numbers(os.path.join(app.epdir(ep, 'out'), 'final.mp4'), .45)
    c = r['chunks'] or {}
    check('%s: переходов 2, кусков %s' % (what, c.get('chunks') or 'нет'), r['hop'] and r['hop']['n'] == 2 and (c.get('chunks') or 0) == (0 if name == 'one' else 3), (r['hop'], c))
    f = [int(round((g + 1.7 * i) * 30)) - hop.PRE for i, g in enumerate(G)]
    check('%s: заставка — кадр в кадр' % what, not wrong(num, 0, nI - 1), wrong(num, 0, nI - 1)[:12])
    for i, f0 in enumerate(f):
        bad = wrong(num, f0, nH - 1)
        check('%s: переход %d — кадр в кадр%s' % (what, i + 1, '' if name == 'one' else ' через границу куска'), not bad and num[f0 - 1] == num[f0 + nH + 1] == -1, (bad[:12], num[f0 - 1], num[f0 + nH + 1]))

# ---------- короткий ----------
wk = tempfile.mkdtemp()
pl = vertical.sample_plan(vertical.sample_assets(wk))
pl['stories'] = sorted(pl.get('stories') or [], key=lambda s: s['t0'])
pl['flags'] = dict(pl.get('flags') or {}, fx_hop=True)
v = vertical.render(pl, os.path.join(wk, 'b'), os.path.join(wk, 'b.mp4'))
H = hop.short_clips(pl['stories'], D)
num = numbers(os.path.join(wk, 'b.mp4'), .28)
for h in H:
    f0, n = int(round(h['t0'] * 30)), int(round(h['len'] * 30))
    check('короткие: переход к сюжету %d — кадр в кадр' % (h['story'] + 1), not wrong(num, f0, n - 1), wrong(num, f0, n - 1)[:12])
check('короткие: переходов %d' % len(H), v['hop'] and v['hop']['n'] == len(H) > 0, v['hop'])
print('ИТОГ:', 'всё хорошо' if ok else 'ЕСТЬ ОШИБКИ')
sys.exit(0 if ok else 1)
