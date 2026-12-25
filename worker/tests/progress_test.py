"""Проверка «Хода выпуска» (05.12): сервер монтажа пишет этап, проценты и полоски задачи, GET /progress их отдаёт.
Синтетика без сети и без Google: тяжёлая запись (2560×1440) отдаётся локальным HTTP-сервером медленно, кусками.
1) скачивание с копией на лету (файл с оглавлением в начале) — полоски «Скачивание» и «Лёгкая копия» растут до 100;
2) файл с оглавлением в конце — копия по ссылке не выходит, предупреждение и копия из скачанного файла;
3) монтаж по кускам + шортс + проверка файла — этапы «кусок N из M», «звук», «склейка», «шортсы», «проверка файла»;
4) звук для расшифровки — лёгкий шаг в events; GET /progress — задачи выпуска с ходом;
5) WORKER_PROGRESS=0 — без хода, команды ffmpeg без -progress.
Запуск: python3 worker/tests/progress_test.py (нужен ffmpeg; без FastAPI — подставит заглушку)."""
import asyncio, http.server, os, shutil, subprocess, sys, tempfile, threading, time, types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ.setdefault('MEDIA_DIR', tempfile.mkdtemp())
os.environ.setdefault('STATE_DIR', tempfile.mkdtemp())
try:
    import fastapi  # noqa: F401
except ImportError:  # заглушка: декораторы возвращают функцию как есть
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

SRC = tempfile.mkdtemp()


def run(cmd):
    subprocess.run(cmd, check=True, capture_output=True)


class Slow(http.server.SimpleHTTPRequestHandler):
    """Отдаёт файл кусками по 256 КБ с паузой — как медленный Диск (без поддержки Range)."""
    def __init__(self, *a, **k):
        super().__init__(*a, directory=SRC, **k)

    def copyfile(self, src, dst):
        while True:
            b = src.read(256 << 10)
            if not b:
                break
            dst.write(b)
            time.sleep(0.12)

    def log_message(self, *a):
        pass


def wait_job(jid, snaps, limit=600):
    t0 = time.time()
    while time.time() - t0 < limit:
        j = app.JOBS[jid]
        if j.get('progress'):
            snaps.append(dict(j['progress']))
        if j['status'] in ('done', 'error'):
            return j
        time.sleep(0.4)
    raise SystemExit('задача не закончилась: %s' % jid)


def check(cond, msg):
    print(('ок  ' if cond else 'ОШИБКА ') + msg)
    if not cond:
        raise SystemExit(1)


def main():
    fast, slow_moov = os.path.join(SRC, 'fast.mp4'), os.path.join(SRC, 'late.mp4')
    gen = ['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=2560x1440:rate=30:duration=30', '-f', 'lavfi', '-i',
           'sine=frequency=330:duration=30', '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '30', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest']
    run(gen + ['-movflags', '+faststart', fast])
    run(gen + [slow_moov])
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Slow)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = 'http://127.0.0.1:%d/' % srv.server_address[1]
    check(app.ff_progress_ok(), 'ffmpeg пишет ход в файл (-progress, -stats_period)')

    # 1) скачивание + копия на лету
    ep = 'test-20261205-prog'
    jid = app.submit(app.drive_fetch_stream, ep, base + 'fast.mp4', 'x', ep=ep, kind='fetch')['job_id']
    snaps = []
    j = wait_job(jid, snaps)
    check(j['status'] == 'done', 'скачивание с копией на лету: готово (%s)' % (j.get('error') or ''))
    dl = [b['pct'] for s in snaps for b in s.get('bars') or [] if b['k'] == 'dl' and b.get('pct') is not None]
    lt = [b['pct'] for s in snaps for b in s.get('bars') or [] if b['k'] == 'light' and b.get('pct') is not None]
    check(len(set(dl)) >= 3 and max(dl) == 100.0, 'полоска «Скачивание» растёт: %s…%s (%d замеров)' % (dl[:1], dl[-1:], len(set(dl))))
    check(len(set(lt)) >= 2 and max(lt) == 100.0, 'полоска «Лёгкая копия» растёт: %s…%s' % (lt[:1], lt[-1:]))
    pc = [s.get('pct') for s in snaps if s.get('pct') is not None]
    check(pc == sorted(pc) and pc[-1] == 100.0, 'проценты задачи не падают и доходят до 100 (самая медленная полоска)')
    check(any(s.get('eta') for s in snaps), 'есть оценка «осталось»')
    check(not [f for f in os.listdir(tempfile.gettempdir()) if f.endswith('.ffprog')], 'файлы хода ffmpeg убраны')

    # 2) оглавление в конце, без Range — копия по ссылке не выходит: предупреждение, копия из скачанного файла
    ep2 = 'test-20261205-late'
    jid2 = app.submit(app.drive_fetch_stream, ep2, base + 'late.mp4', 'x', ep=ep2, kind='fetch')['job_id']
    snaps2 = []
    j2 = wait_job(jid2, snaps2)
    w = (j2.get('progress') or {}).get('warn') or []
    ok_light = j2['status'] == 'done' and (j2['result'] or {}).get('light', {}).get('light')
    if (j2['result'] or {}).get('light', {}).get('stream_error'):
        check(ok_light and any('из скачанного' in x for x in w), 'копия по ссылке не вышла → предупреждение и копия из скачанного файла')
    else:
        check(ok_light, 'ffmpeg справился и без Range — копия по ссылке вышла (запасной ход не понадобился)')

    # 2б) копия из уже скачанного файла (запасной ход и старые записи) — своя полоска
    ep3 = 'test-20261205-mk'
    shutil.copy(fast, os.path.join(app.epdir(ep3), 'raw.mp4'))
    jid4 = app.submit(app.make_light, ep3, ep=ep3, kind='fetch')['job_id']
    snaps4 = []
    j4 = wait_job(jid4, snaps4)
    lt4 = [b['pct'] for s in snaps4 for b in s.get('bars') or [] if b['k'] == 'light' and b.get('pct') is not None]
    check(j4['status'] == 'done' and (j4['result'] or {}).get('light') and lt4 and max(lt4) == 100.0 and j4['progress']['pct'] == 100.0,
          'копия из скачанного файла: полоска растёт до 100 (%d замеров)' % len(set(lt4)))

    # 3) монтаж по кускам + шортс + проверка файла
    edl = {'keep': [{'in_ms': 0, 'out_ms': 30000}], 'bumpers': False, 'cta': False, 'zoom': 'off', 'chunk_s': 8, 'file_check': True, 'par': 0,   # по очереди — видно каждый этап; быстрая сборка (25.12) — chunk_jobs_test
           'shorts': [{'name': 'short_1', 'ranges': [{'in_ms': 2000, 'out_ms': 12000}], 'words': []}], 'srt': '', 'sfx': False}
    jid3 = app.submit(app.do_render_safe, ep, edl, ep=ep, kind='render')['job_id']
    snaps3 = []
    j3 = wait_job(jid3, snaps3)
    check(j3['status'] == 'done', 'монтаж: готово (%s)' % (j3.get('error') or '')[:300])
    labels = [s.get('label') or '' for s in snaps3]
    for want in ('Собираю видео: кусок 1 из', 'Свожу звук', 'Склеиваю', 'Шортсы: 1 из 1', 'Проверяю готовый файл'):
        check(any(x.startswith(want) for x in labels), 'этап монтажа «%s»' % want)
    pc3 = [s.get('pct') for s in snaps3 if s.get('pct') is not None]
    check(pc3 == sorted(pc3), 'проценты монтажа не падают: %s → %s' % (pc3[0], pc3[-1]))
    check(not (j3.get('progress') or {}).get('warn'), 'монтаж без предупреждений')

    # 4) звук для расшифровки — лёгкий шаг; GET /progress
    app.do_audio(ep)
    pr = asyncio.run(app.progress(episode_id=ep + ',' + ep2))
    kinds = [(x['ep'], x['kind'], x['status']) for x in pr['jobs']]
    check((ep, 'fetch', 'done') in kinds and (ep, 'render', 'done') in kinds and (ep2, 'fetch', 'done') in kinds,
          '/progress: задачи выпусков %s' % kinds)
    check([e['st'] for e in pr['events'][ep] if e['k'] == 'audio'] == ['run', 'done'], '/progress: звук для расшифровки — run, done')
    check(pr['busy'] is None and pr['queued'] == 0, '/progress: сервер свободен')
    r3 = next(x for x in pr['jobs'] if x['kind'] == 'render')
    check('file_check' in (r3['result'] or {}), '/progress: у монтажа — итог проверки файла')

    # 5) выключатель
    app.PROGRESS_ON = False
    jid5 = app.submit(app.do_render_safe, ep, dict(edl, shorts=[], file_check=False), ep=ep, kind='render')['job_id']
    j5 = wait_job(jid5, [])
    check(j5['status'] == 'done' and not j5.get('progress'), 'WORKER_PROGRESS=0: монтаж как раньше, без хода')
    srv.shutdown()
    print('всё в порядке')


if __name__ == '__main__':
    main()
