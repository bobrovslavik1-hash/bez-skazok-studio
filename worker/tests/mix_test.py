"""«Умный звук» (27.12, задача 92; mix.py): монтаж слышит, говорит ведущий или молчит.
1) под речью звук тише голоса (удар на 13 дБ, гул на 19), в паузе — почти как голос, уходит до первого слова, между словами не «дышит»;
2) голос по плану монтажа: вырезанное, вклейки, ускоренное, растянутые расшифровкой слова; 3) длинный: smart_sound по записи и переключателю направления,
старые звуки не громче прежнего, выключено или нет голоса — прежние громкости; 4) короткий: build_audio кладёт переход под голос.
Запуск: python3 worker/tests/mix_test.py (нужны ffmpeg и numpy; без сети и базы)."""
import gzip, json, os, subprocess, sys, tempfile, types, wave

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
import app, mix, vertical  # noqa: E401,E402

ok, SR, D = True, mix.SR, tempfile.mkdtemp()
rng = np.random.default_rng(5)


def check(name, cond, extra=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra != '' and not cond else ''), flush=True)
    ok = ok and bool(cond)


def talk(n, spans, db=-17.0):
    """«Речь»: шум в голосовой полосе со слогами 4 раза в секунду на отрезках spans (сек) и тихая комната между ними."""
    t = np.arange(n) / SR
    x = np.fft.irfft(np.fft.rfft(rng.standard_normal(n)) * (lambda f: ((f > 150) & (f < 4000)) / (1 + (f / 700) ** 2))(np.fft.rfftfreq(n, 1 / SR)), n)
    on = np.zeros(n)
    for a, b in spans:
        on[int(a * SR):int(b * SR)] = 1
    x *= (.55 + .45 * np.sin(2 * np.pi * 4 * t)) * on
    return (x / x[on > 0].std() * 10 ** (db / 20) + rng.standard_normal(n) * 10 ** (-62 / 20)).astype(np.float32)


def save(path, x):
    x = x[:, None] if x.ndim == 1 else x
    with wave.open(path, 'wb') as w:
        w.setnchannels(x.shape[1])
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype('<i2').tobytes())
    return path


def fx(sec=5.0):
    """Звук сцены: гул, шорох в середине и удар на второй секунде."""
    n = int(sec * SR)
    t = np.arange(n) / SR
    x = .25 * np.sin(2 * np.pi * 70 * t) + .12 * rng.standard_normal(n)
    k = int(2.0 * SR)
    u = np.arange(n - k) / SR
    x[k:] += .9 * np.sin(2 * np.pi * 95 * u) * np.exp(-u * 9)
    return np.stack([x, x], 1).astype(np.float32) / np.abs(x).max()


# ---------- 1. под речью и в паузе ----------
n = 14 * SR
p = save(os.path.join(D, 'v.wav'), talk(n, [(.2, 5.0), (5.2, 7.0), (9.0, 13.5)]))          # пауза между словами 0,2 с и настоящая — 2 с
v = mix.Voice.file(p)
i_ = subprocess.run(['ffmpeg', '-hide_banner', '-i', p, '-af', 'ebur128=framelog=quiet', '-f', 'null', '-'], capture_output=True, text=True).stderr
i_ = float(i_[i_.rindex('I:') + 2:].split()[0]) + 3.01      # ffmpeg мерит моно; в ролике голос в обоих каналах
check('громкость речи — как у ffmpeg (±1 дБ): %.1f' % v.lufs, abs(v.lufs - i_) < 1.0, (v.lufs, i_))
check('говорит и молчит найдено', v.on[300] and v.on[1000] and not v.on[800] and v.duck[510] > .99 and v.duck[800] < .01, (v.on[300], v.on[800], v.duck[510], v.duck[800]))
for t0, what in ((.5, 'целиком под речью'), (6.0, 'удар в паузе')):
    x = fx()
    y = v.fit(x, t0)
    d = v.curve(t0, len(mix.loud(y)))
    f, s = mix.loud(y) - v.lufs, mix.loud(y, .4) - v.lufs
    on, free = d > .99, d < .01
    check('%s: под речью удар не громче −13 дБ, гул — −19' % what, f[on].max() <= -12.3 and np.percentile(s[on], 90) <= -18.0, (round(f[on].max(), 1), round(float(np.percentile(s[on], 90)), 1)))
    if free.any():
        check('%s: в паузе звук поднялся до голоса (−1 дБ)' % what, -2.0 < f[free].max() < -.3, round(f[free].max(), 1))
        k = int((9.0 - t0) * mix.HZ)
        check('ушёл до первого слова, а не вместе с ним', f[k - 1] < -12, [round(q, 1) for q in f[k - 20:k + 3:4]])
        check('в паузе звук такой же, как задуман: ничего не вынуто', np.corrcoef(y[int(2.1 * SR):int(2.6 * SR), 0], x[int(2.1 * SR):int(2.6 * SR), 0])[0, 1] > .999)
z = v.fit(fx(), 1.0)
S = lambda q, a, b: float((np.abs(np.fft.rfft(q[:, 0])) ** 2)[int(a * len(q) / SR):int(b * len(q) / SR)].sum())  # noqa: E731
q0 = fx()
check('под речью вынута середина, где согласные', S(z, 900, 2500) / S(z, 60, 200) < .2 * S(q0, 900, 2500) / S(q0, 60, 200), (S(z, 900, 2500) / S(z, 60, 200), S(q0, 900, 2500) / S(q0, 60, 200)))
check('нет щелчков: соседние отсчёты не прыгают', np.abs(np.diff(v.fit(fx(), 6.0)[:, 0])).max() <= 1.05 * np.abs(np.diff(fx()[:, 0])).max() * 10 ** ((v.lufs - 1 - mix.loud(fx()).max()) / 20))
check('старый звук (cap) не громче прежнего', np.abs(v.fit(fx(), 7.2, cap=.05)).max() <= .0501)
check('сплошной шум — считаем речью: лучше тише, чем поверх слов', mix.Voice.file(save(os.path.join(D, 'noise.wav'), (rng.standard_normal(5 * SR) * .05).astype(np.float32))).duck.min() > .99)

# ---------- 2. голос по плану монтажа ----------
raw = save(os.path.join(D, 'raw.wav'), talk(40 * SR, [(1, 9), (12, 20), (22, 30)]))
segs = [(1.0, 0.0, 8.0, 1), (12.0, 8.0, 8.0, 1), (30.5, 16.0, 1.0, 3), (22.0, 17.0, 8.0, 1)]          # речь, речь, ускоренное ожидание, речь
c = mix.Voice.cut(raw, segs, [(8.0, 1.7)], 28.0, words=[(7.5, 9.6), (9.75, 10.0), (17.8, 18.4)], mute=[(20.0, 21.0)])
w = lambda t: bool(c.on[int(t * mix.HZ)])  # noqa: E731
check('речь до вклейки, вклейка молчит, речь после', w(7.0) and not w(8.9) and w(10.5) and c.duck[890] < .01, (w(7.0), w(8.9), w(10.5), float(c.duck[890])))
check('растянутое слово паузу не закрывает, тихое слово из расшифровки — речь', not w(8.5) and w(18.1), (w(8.5), w(18.1)))
check('где микрофон выключен — свободно; длина — весь ролик', not w(20.5) and w(22.0) and abs(len(c.on) / mix.HZ - 28) < .05, (w(20.5), w(22.0), len(c.on)))

# ---------- 3. длинный выпуск ----------
ep = 'news-20261227-1500-mix'
keep = [(1.0, 9.0, 1), (12.0, 20.0, 1), (22.0, 30.0, 1)]
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', raw, '-ac', '1', '-ar', '16000', '-b:a', '48k', os.path.join(app.epdir(ep), 'audio.mp3')], check=True)


def plan(flag, nested=False):
    row = {'id': 'news', 'fx': {'fx_smart_sound': flag}} if nested else {'id': 'news', 'fx_smart_sound': flag}
    with gzip.open(os.path.join(app.epdir(ep), app.PLAN_IN_FILE), 'wt', encoding='utf-8') as f:
        json.dump({'ep': {'id': ep, 'direction_id': 'news'}, 'dirs': [{'id': 'other', 'fx_smart_sound': 'TRUE'}, row]}, f)


real, gaps = app.real_time(keep, [(8.0, 1.7), (16.0, 1.7)])
track = [(6.9, fx(), .28), (16.6, fx(), .28), (3.0, 'whoosh', .075), (12.0, 'click', .2), (26.0, 'whoosh', .14)]
warned = []
app.warn = lambda s: warned.append(s)
for what, prep, want in (('выключено', lambda: plan('FALSE'), False), ('включено строкой направления', lambda: plan('TRUE'), True), ('включено через fx', lambda: plan('TRUE', True), True)):
    prep()
    r, info = app.smart_sound(ep, {'words': []}, keep, gaps, real, 27.4, track, [])
    check('длинный: %s' % what, (info is not None) == want and (r is track) != want, info)
check('длинный: под речью не громче −13 дБ, в паузе до −1 дБ', info['talk_db'] <= -12.3 and -2 < info['free_db'] < -.3 and not info.get('error'), info)
app.write_sfx([(real(e[0]),) + tuple(e[1:]) for e in r], 27.4, os.path.join(D, 'sfx.wav'))
with wave.open(os.path.join(D, 'sfx.wav')) as f:
    y = np.frombuffer(f.readframes(f.getnframes()), '<i2').reshape(-1, 2) / 32768.0
f = mix.loud(y) + 14.0
check('в готовой дорожке: пауза между темами слышна, слова после неё чистые', f[840:950].max() > -2.0 and f[968:1180].max() < -12.0, (round(f[840:950].max(), 1), round(f[968:1180].max(), 1)))
bank = app.sfx_bank()
check('старые звуки не громче прежнего', all(np.abs(a[1]).max() <= b[2] * np.abs(bank[b[1]]).max() + 1e-6 for a, b in zip(r, track) if isinstance(b[1], str)))
# мат: конец слова растянут в паузу — до вклейки «Радара» и после неё; среди речи; через вклейку
K2, B = [(1.0, 9.6, 1), (12.0, 20.6, 1)], [[7.6, 8.55], [17.9, 18.85], [10.7, 11.2], [8.4, 10.5]]
r2, g2 = app.real_time(K2, [(8.6, 1.7)])
b = app.tight_bleeps(ep, K2, B, r2, g2)
check('длинный: писк кончается вместе со словом, а не с паузой — и после вклейки', 8.0 <= b[0][1] <= 8.12 and 18.3 <= b[1][1] <= 18.42 and abs(b[1][0] - 17.9) < .02 and b[2:] == B[2:], b)
check('длинный: записи нет — писк на всё слово', app.tight_bleeps('news-20261227-1500-net', keep, B) == B)
os.remove(os.path.join(app.epdir(ep), 'audio.mp3'))
save(os.path.join(app.epdir(ep), 'audio.mp3.wav'), np.zeros(30 * SR, np.float32))
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', os.path.join(app.epdir(ep), 'audio.mp3.wav'), os.path.join(app.epdir(ep), 'audio.mp3')], check=True)
r, info = app.smart_sound(ep, {'words': []}, keep, gaps, real, 27.4, track, [])
check('в записи тишина — прежние громкости и предупреждение', r is track and info.get('error') and warned, (info, warned))
r, info = app.smart_sound(ep, {'words': [], 'smart_sound': False}, keep, gaps, real, 27.4, track, [])
check('запасной заход и ручное «выключить» — без умного звука', r is track and info is None)

# ---------- 4. короткий ----------
host = save(os.path.join(D, 'host.wav'), talk(20 * SR, [(.2, 9.7), (9.95, 19.6)]))
hop_wav = save(os.path.join(D, 'hop.wav'), fx(3.5) * .99)
ctx = {'preset': {'rules': {}}, 'infos': {}, 'host': host, 'work': D}
H = [{'t0': 9.5, 'len': 2.9, 'wav': hop_wav}, {'t0': -.2, 'len': 2.9, 'wav': hop_wav}]
for on in (True, False):
    a = vertical.build_audio({'segments': [], 'words': [[9.0, 9.6, 'слово']], 'flags': {'fx_smart_sound': on}}, ctx, 20.0, os.path.join(D, 'a%d.m4a' % on), hops=H)
    if on:
        check('короткий: переход под голосом', a['sound'] and a['sound']['talk_db'] <= -12.3 and a['sound']['free_db'] is None and not a['sound'].get('error'), a['sound'])
        with wave.open(os.path.join(D, 'fx.wav')) as f:
            check('короткий: дорожка звуков — длиной с ролик, моно', f.getnchannels() == 1 and abs(f.getnframes() / SR - 20) < .01, f.getnframes() / SR)
    else:
        check('короткий: выключено — ровная громкость, как раньше', a['sound'] is None)
for on in (True, False):
    x = subprocess.run(['ffmpeg', '-v', 'error', '-i', os.path.join(D, 'a%d.m4a' % on), '-f', 's16le', '-ac', '1', '-ar', '48000', '-'], capture_output=True).stdout
    check('короткий: длина звука 20 с (%s)' % ('умный' if on else 'ровный'), abs(len(x) / 2 / SR - 20) < .1, len(x) / 2 / SR)
print('ИТОГ:', 'всё хорошо' if ok else 'ЕСТЬ ОШИБКИ')
sys.exit(0 if ok else 1)
