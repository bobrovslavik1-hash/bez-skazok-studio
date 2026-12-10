"""Монтаж «ноутбук + телефон» целиком (06.12): синтетика из multicam_test (MC_TMP), без сети и браузера.
Выпуск 100 с, монтаж по кускам 40 с: телефон сбоку, на «смотрим на телефон» (42 с) — крупно, на «возвращаемся к ноутбуку»
(52 с) — назад; телефон в кадре совпадает по времени (счётчик testsrc); без телефона (edl.multicam = False) — как раньше.
Запуск: MC_TMP=/tmp/mc_cache python3 worker/tests/multicam_render_test.py (сначала multicam_test.py с тем же MC_TMP);
MC_CUTS=1 — в режиме «куски по склейкам записи»."""
import json, os, shutil, subprocess, sys, tempfile, types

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
import app  # noqa: E402
import multicam as mc  # noqa: E402

SRC = os.environ.get('MC_TMP', '/tmp/mc_cache')


def frame(path, t, out):
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-ss', '%.2f' % t, '-i', path, '-frames:v', '1', out], check=True)


def main():
    lapv, phv = os.path.join(SRC, 'lap.mp4'), os.path.join(SRC, 'ph.mp4')
    assert os.path.isfile(lapv) and os.path.isfile(phv), 'сначала multicam_test.py с MC_TMP=%s' % SRC
    ep = 'mctest-ep'
    d = app.epdir(ep)
    raw = os.path.join(d, 'raw.mp4')
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', lapv, '-t', '100', '-c', 'copy', raw], check=True)
    s = mc.sync(raw, phv)
    assert s['ok'], s
    subprocess.run(mc.align_cmd(phv, os.path.join(d, 'phone.mp4'), s['offset'], s['ppm'], 100.0), check=True)
    a = mc.activity(os.path.join(d, 'phone.mp4'))
    json.dump(dict(s, ok=True, avail=[s['offset'], 100.0], **a), open(os.path.join(d, 'multicam.json'), 'w'))
    words = [[42000, 42400, 'Смотрим'], [42400, 42600, 'на'], [42600, 43000, 'телефон.'],
             [52000, 52500, 'Возвращаемся'], [52500, 52700, 'к'], [52700, 53200, 'ноутбуку.']]
    edl = {'keep': [{'in_ms': 0, 'out_ms': 100000}], 'words': words, 'bumpers': False, 'cta': False, 'sfx': False,
           'chunk_s': 40, 'srt': '', 'inserts': [], 'denoise': False, 'keyguard': True}
    if os.environ.get('MC_CUTS'):   # 10.12: то же в режиме «куски по склейкам записи» (время куска от его начала)
        edl.update(chunk_cache=True, chunk_by_cuts=True)
    r = app.do_render_safe(ep, dict(edl))
    print('монтаж:', json.dumps({k: r.get(k) for k in ('multicam', 'keyguard', 'zooms', 'chunks', 'safe_mode', 'multicam_dropped')}, ensure_ascii=False)[:600])
    assert r.get('multicam') and r['multicam']['focus'] >= 1 and not r.get('safe_mode') and not r.get('multicam_dropped'), r
    fin = os.path.join(d, 'out', 'final.mp4')
    pi = mc.ffprobe(fin)
    assert abs(pi['duration'] - 100.0) < 0.5, pi
    for t in (30.0, 47.0, 60.0):
        frame(fin, t, os.path.join(SRC, 'r_%d.png' % t))
    # без телефона — как раньше
    r2 = app.do_render_safe(ep, dict(edl, multicam=False))
    assert r2.get('multicam') is None, r2.get('multicam')
    print('без телефона: ok')
    print('ВСЁ OK; кадры:', ' '.join(os.path.join(SRC, 'r_%d.png' % t) for t in (30, 47, 60)))


if __name__ == '__main__':
    main()
