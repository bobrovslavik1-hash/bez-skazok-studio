"""Куски по склейкам записи (10.12, edl.chunk_by_cuts): правка в начале ролика пересобирает только свой кусок.
Настоящий монтаж (do_render) на синтетике: 120 с записи (счётчик кадров + тон), 9 склеек, вставки-картинки с подписью,
вставка-видео, «Радар» на вклейке, субтитры по словам; кусок = 30 с записи.
1) первая сборка — все куски заново; 2) та же — все готовые;
3) вырез 8 с в начале (как дубль 10.12) — заново только первый кусок, длина ролика на 8 с короче;
4) «Пересобрать» новым номером (запись — жёсткая ссылка, как reuse_fetched) — все куски и шортс у прошлого номера;
5) кадры совпадают со сборкой старым способом (одним заходом, без кэша; допуск ±1 кадр): вставки, вклейка, субтитры на своих местах.
Запуск: python3 worker/tests/chunk_cuts_test.py (нужны ffmpeg, Pillow, numpy; сервер монтажа и браузер не нужны)."""
import os, sys, shutil, subprocess, tempfile, types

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
import app  # noqa: E402

RAW_S = 120


def run(cmd):
    subprocess.run(cmd, check=True, capture_output=True)


def frame(path, t):
    p = subprocess.run(['ffmpeg', '-v', 'error', '-ss', '%.3f' % t, '-i', path, '-frames:v', '1', '-vf', 'scale=320:180',
                        '-f', 'rawvideo', '-pix_fmt', 'rgb24', 'pipe:1'], capture_output=True, check=True)
    return np.frombuffer(p.stdout, np.uint8).reshape(180, 320, 3).astype(float)


def psnr(a, b):
    m = ((a - b) ** 2).mean()
    return 99.0 if m == 0 else 10 * np.log10(255.0 ** 2 / m)


def plan(keep_ms, gap_raw_ms, d):
    """Как К5: время в ролике по записи (toOut), вклейки, вставки и слова — в целых мс плана."""
    def to_out(r):
        acc = 0
        for a, b in keep_ms:
            if r < a:
                return acc
            if r <= b:
                return acc + (r - a)
            acc += b - a
        return acc
    g_out = to_out(gap_raw_ms)
    GAP = 1700

    def gp(t):   # во времени ролика с вклейкой
        return t + (GAP if t >= g_out else 0)
    imgs = [(14000, 'red'), (40000, 'blue'), (71000, 'green'), (101000, 'yellow')]
    inserts = []
    for i, (r, c) in enumerate(imgs):
        inserts.append({'marker': str(i + 1), 'kind': 'photo', 'path': os.path.join(d, c + '.png'), 'at_ms': gp(to_out(r)),
                        'dur_ms': 4000, 'layout': 'full_pip', 'badge': 'Источник: %s' % c})
    inserts.append({'marker': '9', 'kind': 'source_media', 'path': os.path.join(d, 'clip.mp4'), 'at_ms': gp(to_out(86000)),
                    'dur_ms': 3000, 'layout': 'full', 'badge': ''})
    inserts.append({'marker': 'R1', 'kind': 'stinger', 'path': '/data/media/_brand/stinger.mp4', 'at_ms': g_out, 'dur_ms': GAP,
                    'layout': 'full', 'badge': ''})
    words, r = [], 500
    while r < RAW_S * 1000 - 600:   # слово — по месту в записи (вырез не меняет остальные слова)
        if any(a <= r and r + 400 <= b for a, b in keep_ms):
            n = r // 600
            words.append([gp(to_out(r)), gp(to_out(r + 400)), 'слово%d%s' % (n, '.' if n % 6 == 0 else '')])
        r += 600
    shorts = [{'name': 'short_1', 'ranges': [{'in_ms': 60000, 'out_ms': 75000}],
               'words': [{'s': 0, 'e': 400, 'w': 'тест'}, {'s': 500, 'e': 900, 'w': 'шортса.'}]}]
    total = sum(b - a for a, b in keep_ms)
    return {'keep': [{'in_ms': a, 'out_ms': b} for a, b in keep_ms], 'inserts': inserts, 'words': words, 'srt': '',
            'gaps': [{'at_ms': g_out, 'dur_ms': GAP}], 'duration_ms': total, 'bumpers': False, 'cta': False, 'sfx': False,
            'zoom': 'off', 'denoise': False, 'bleep': False, 'chunk_s': 30, 'chunk_cache': True, 'chunk_by_cuts': True,
            'shorts': shorts, 'shorts_layout': 'crop', 'file_check': False}


def main():
    d = tempfile.mkdtemp()
    for c in ('red', 'blue', 'green', 'yellow'):
        run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=%s:size=640x480' % c, '-frames:v', '1', os.path.join(d, c + '.png')])
    run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'mandelbrot=size=1280x720:rate=30', '-t', '4', '-c:v', 'libx264',
         '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', os.path.join(d, 'clip.mp4')])
    epA, epB, epO = 'cuts-a', 'cuts-b', 'cuts-old'
    rawA = os.path.join(app.epdir(epA), 'raw.mp4')
    run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=1280x720:rate=30:duration=%d' % RAW_S, '-f', 'lavfi', '-i',
         'sine=frequency=330:duration=%d' % RAW_S, '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', rawA])
    keep = [(0, 8300), (8900, 19200), (19500, 33100), (33600, 47000), (47400, 61200), (61900, 75000), (75600, 88800),
            (89100, 104300), (104800, 120000)]
    gap_raw = 61900   # «Радар» между темами — на склейке
    r1 = app.do_render(epA, plan(keep, gap_raw, d))
    c1 = r1['chunks']
    print('1) первая сборка:', c1, r1['timing'])
    assert c1['mode'] == 'cuts' and c1['reused'] == 0 and c1['chunks'] >= 3, c1
    assert [x[0] for x in c1['redo']] == list(range(1, c1['chunks'] + 1)), c1['redo']
    r2 = app.do_render(epA, plan(keep, gap_raw, d))
    print('2) та же:', r2['chunks'])
    assert r2['chunks']['reused'] == c1['chunks'], r2['chunks']
    # 3) дубль в начале: вырезаем 8 с записи (1,0–9,0 с) — как правило «перечитка» 10.12
    keep3 = [(0, 1000), (9000, 19200)] + keep[2:]
    e3 = plan(keep3, gap_raw, d)
    labels, prog0 = [], app.prog   # 15.12: ход пересборки — что меняю и сколько беру готовыми
    app.prog = lambda jid=None, bar=None, **kw: labels.append(kw['label']) if kw.get('label') else None
    try:
        r3 = app.do_render(epA, e3)
    finally:
        app.prog = prog0
    print('3) вырез 8 с в начале:', r3['chunks'])
    assert r3['chunks']['chunks'] == c1['chunks'] and r3['chunks']['reused'] == c1['chunks'] - 1, r3['chunks']
    assert [x[0] for x in r3['chunks']['redo']] == [1] and r3['chunks']['redo'][0][1] == 0.0, r3['chunks']['redo']
    n_ = c1['chunks']
    want = 'Меняю кусок 1 из %d (0:00–' % n_
    assert any(x.startswith(want) and x.endswith('остальные %d беру готовыми' % (n_ - 1)) for x in labels), labels
    assert any(x.startswith('Меняю 1 кусок из %d (0:00–' % n_) for x in labels), labels   # готовые куски — сводкой
    assert not any(x.startswith('Собираю видео: кусок') for x in labels), labels
    assert any(x == 'Склеиваю куски в один ролик (без пережатия)' for x in labels), labels
    print('   ход:', ' | '.join(dict.fromkeys(x for x in labels if 'кус' in x)))
    fa = os.path.join(app.epdir(epA, 'out'), 'final.mp4')
    da = app.probe(fa)['duration']
    exp = sum(b - a for a, b in keep3) / 1000.0 + 1.7
    assert abs(da - exp) < 0.3, (da, exp)
    # 4) «Пересобрать»: новый номер, запись — жёсткая ссылка на ту же
    os.link(rawA, os.path.join(app.epdir(epB), 'raw.mp4'))
    r4 = app.do_render(epB, plan(keep3, gap_raw, d))
    print('4) «Пересобрать» новым номером:', r4['chunks'], r4['timing'])
    assert r4['chunks']['reused'] == c1['chunks'] and r4['chunks']['from_prev'] == c1['chunks'], r4['chunks']
    assert r4['chunks']['redo'] == [], r4['chunks']
    fb = os.path.join(app.epdir(epB, 'out'), 'final.mp4')
    assert abs(app.probe(fb)['duration'] - da) < 0.05
    # 5) сравнение со сборкой по-старому (одним заходом, время всего ролика)
    os.link(rawA, os.path.join(app.epdir(epO), 'raw.mp4'))
    e5 = dict(plan(keep3, gap_raw, d), chunk_s=0, chunk_cache=False, chunk_by_cuts=False, shorts=[])
    app.do_render(epO, e5)
    fo = os.path.join(app.epdir(epO, 'out'), 'final.mp4')
    worst = 99.0
    for it in e3['inserts'] + [{'at_ms': w[0], 'dur_ms': 300} for w in e3['words'][::17]]:
        t = it['at_ms'] / 1000.0 + min(2.0, it['dur_ms'] / 2000.0)
        fn = frame(fa, t)   # по кускам и одним заходом кадр записи может отличаться на один (так было и раньше) — допуск ±1 кадр
        p = max(psnr(fn, frame(fo, t + dt)) for dt in (-1 / 30.0, 0.0, 1 / 30.0))
        worst = min(worst, p)
        if p <= 24 and os.environ.get('CUTS_DEBUG'):
            for nm, f_ in (('new', fa), ('old', fo)):
                subprocess.run(['ffmpeg', '-y', '-v', 'error', '-ss', '%.3f' % t, '-i', f_, '-frames:v', '1', '-vf', 'scale=640:-2',
                                os.path.join(os.environ['CUTS_DEBUG'], '%s_%.2f.png' % (nm, t))])
            continue
        assert p > 24, ('кадр не совпал со сборкой по-старому', it.get('marker'), t, round(p, 1))
    print('5) кадры как у сборки по-старому: худший PSNR %.1f дБ' % worst)
    if os.environ.get('CUTS_DEBUG'):
        return
    for e in (epA, epB, epO):
        shutil.rmtree(app.epdir(e), ignore_errors=True)
    shutil.rmtree(d, ignore_errors=True)
    print('ok: куски по склейкам записи — 5 проверок прошли')


if __name__ == '__main__':
    main()
