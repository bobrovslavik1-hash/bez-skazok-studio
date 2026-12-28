"""Сборка длинного выпуска быстрее (25.12, задача 85): два куска сразу и звук рядом с картинкой — ролик тот же.
Настоящий монтаж (do_render) на синтетике: 110 с записи (счётчик кадров + тон), 8 склеек, вставки, «Радар», громкость −14 LUFS; кусок = 25 с.
1) по очереди (как было, edl.par = 0) → по два куска, звук рядом с картинкой, проверка файла и нарезка мест рядом с шортсом:
   картинка и звук в файле те же, ответ тот же;
2) ход выпуска: проценты только растут, подпись «готово 1 из 3 кусков, по 2 сразу»;
3) кусок рядом с другим не собрался (не хватило памяти) — дальше по одному, ролик тот же;
4) звук или проверка файла рядом не вышли — делаем после, ролик и ответ те же;
5) сборка упала совсем — ни одного FFmpeg в фоне не остаётся;
6) chunk_jobs: ядер меньше четырёх или мало памяти — по одному; CHUNK_JOBS=1 — как раньше.
Запуск: python3 worker/tests/chunk_jobs_test.py (нужны ffmpeg, Pillow, numpy; сервер монтажа и браузер не нужны)."""
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import chunk_cuts_test as base  # noqa: E402 — та же заглушка fastapi и та же синтетика
app = base.app
RAW_S = 110
base.RAW_S = RAW_S
KEEP = [(0, 8300), (8900, 19200), (19500, 33100), (33600, 47000), (47400, 58200), (58900, 71000), (71600, 84800), (85100, 110000)]


def md5(path, stream):
    p = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-map', '0:' + stream, '-c', 'copy', '-f', 'md5', '-'], capture_output=True, text=True, check=True)
    return p.stdout.strip()


def same_picture(a, b):
    """Та же картинка: байт в байт или с разницей, как у двух обычных сборок подряд. FFmpeg сам чуть недетерминирован: 25.12 две сборки
    по очереди отличались в 246 кадрах на 52–58 дБ — глазу не видно. Порог — 48 дБ у каждого кадра и столько же кадров."""
    if md5(a, 'v') == md5(b, 'v'):
        return True
    if app.nb_frames(a) != app.nb_frames(b):
        return False
    p = subprocess.run(['ffmpeg', '-v', 'error', '-i', a, '-i', b, '-lavfi', '[0:v][1:v]psnr=stats_file=-', '-an', '-f', 'null', '-'], capture_output=True, text=True, check=True)
    worst = min([float(x.split('psnr_avg:')[1].split()[0]) for x in p.stdout.splitlines() if 'psnr_avg:' in x] or [0.0])
    print('   картинка не байт в байт, худший кадр %.1f дБ' % worst)
    return worst >= 48


def ffmpegs():
    """Сколько FFmpeg работает от этого теста."""
    p = subprocess.run(['ps', '-o', 'pid=,comm=', '--ppid', str(os.getpid())], capture_output=True, text=True)
    return [ln for ln in p.stdout.splitlines() if 'ffmpeg' in ln]


def edl(d, **kw):
    e = base.plan(KEEP, 58900, d)
    e['words'][100][2] = '436'          # число не как в сценарии: место — в ответе и в нарезке для проверки (25.12, задача 86)
    e['say'] = [' '.join('346' if i == 100 else w[2] for i, w in enumerate(e['words']))]
    return dict(e, chunk_s=25, audio_master=True, sfx=True, file_check=True, review_reel=True, **kw,
                review=[{'at_ms': 9000, 'why': 'склейка', 'prio': 3}, {'at_ms': 40000, 'why': 'дубль', 'prio': 2}])


def main():
    d, eps = tempfile.mkdtemp(), []
    for c in ('red', 'blue', 'green', 'yellow'):
        base.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=%s:size=640x480' % c, '-frames:v', '1', os.path.join(d, c + '.png')])
    base.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'mandelbrot=size=1280x720:rate=30', '-t', '4', '-c:v', 'libx264',
              '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', os.path.join(d, 'clip.mp4')])
    src = os.path.join(d, 'raw.mp4')
    base.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=1280x720:rate=30:duration=%d' % RAW_S, '-f', 'lavfi', '-i',
              'aevalsrc=0.3*sin(2*PI*220*t)*(0.6+0.4*sin(2*PI*3*t)):s=48000:d=%d' % RAW_S, '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', src])
    app.same_rec_dirs = lambda ep: []      # готовые куски у «прошлых номеров» той же записи не искать: сборка каждый раз с нуля

    def go(name, jobs, par):
        ep = 'jobs-' + name
        eps.append(ep)
        shutil.rmtree(app.epdir(ep), ignore_errors=True)
        os.link(src, os.path.join(app.epdir(ep), 'raw.mp4'))
        os.environ['CHUNK_JOBS'] = str(jobs)
        t = time.time()
        r = app.do_render(ep, edl(d, **({} if par else {'par': 0})))
        return r, os.path.join(app.epdir(ep, 'out'), 'final.mp4'), time.time() - t

    # 1) как было и по-новому
    r1, f1, t1 = go('one', 1, False)
    c1 = r1['chunks']
    n = c1['chunks']
    assert c1['mode'] == 'cuts' and n >= 3 and c1['reused'] == 0 and 'jobs' not in c1, c1
    assert r1['audio_master'].get('i_out') is not None and r1['timing']['par'] is False, (r1['audio_master'], r1['timing'])
    a1 = md5(f1, 'a')
    same = lambda fc: dict(fc, secs=0, look=dict(fc.get('look') or {}, secs=0))      # noqa: E731 — время проверки у каждого своё
    fc1, rv1 = same(r1['file_check']), dict(r1['review'], secs=0, url='')
    assert fc1['info']['lufs'] and rv1['n'] == 3 and len(r1['shorts']) == 1, (fc1, rv1, r1['shorts'])
    assert [(x['said'], x['script']) for x in r1['misread']] == [('436', '346')], r1['misread']

    seen, prog0 = [], app.prog
    app.prog = lambda jid=None, bar=None, **kw: seen.append(kw)
    # ход FFmpeg пишется только внутри задачи — подставляем её
    app.JOBS['t'] = {'status': 'running', 'started': time.time(), 'progress': None}
    app._TL.jid = 't'
    try:
        r2, f2, t2 = go('two', 2, True)
    finally:
        app.prog, app._TL.jid = prog0, None
    c2 = r2['chunks']
    assert c2['jobs'] == 2 and c2['sound'] == 'рядом' and c2['reused'] == 0 and len(c2['redo']) == n, c2
    assert 'master' not in c2 and r2['audio_master'].get('i_out') == r1['audio_master']['i_out'], (c2, r2['audio_master'], r1['audio_master'])
    assert c2['redo'] == c1['redo'], (c1['redo'], c2['redo'])
    assert same_picture(f1, f2), 'картинка другая'
    assert md5(f2, 'a') == a1, 'звук другой'
    # проверка файла и нарезка мест шли рядом с шортсом — ответ тот же
    assert same(r2['file_check']) == fc1 and dict(r2['review'], secs=0, url='') == rv1 and r2['timing']['par'] is True, (r2['file_check'], fc1, r2['review'], rv1)
    sh_ = [os.path.join(os.path.dirname(f), 'short_1.mp4') for f in (f1, f2)]
    assert same_picture(*sh_)
    print('1) по одному %.0f с → по два и звук рядом %.0f с; картинка и звук те же' % (t1, t2))

    # кадры для проверки: по несколько сразу — в том же порядке и те же
    ask = [{'marker': str(i), 't_ms': 3000 + i * 7000} for i in range(12)] + [{'marker': 'за концом', 't_ms': 999000}]
    cpu0 = os.cpu_count
    try:
        os.cpu_count = lambda: 1
        fr1 = app.do_frames(eps[-1], ask, 320)['frames']
        os.cpu_count = lambda: 4
        fr4 = app.do_frames(eps[-1], ask, 320)['frames']
    finally:
        os.cpu_count = cpu0
    assert [x['marker'] for x in fr1] == [str(i) for i in range(12)] and fr1 == fr4, ([x['marker'] for x in fr1], [x['marker'] for x in fr4])

    # 2) ход
    pcts = [k['pct'] for k in seen if k.get('pct') is not None and k['pct'] <= 86]
    assert len(pcts) > 5 and all(b >= a - 0.11 for a, b in zip(pcts, pcts[1:])), pcts
    labels = list(dict.fromkeys(k['label'] for k in seen if k.get('label')))
    assert any(x.startswith('Собираю видео: готово') and x.endswith('из %d кусков, по 2 сразу' % n) for x in labels), labels
    assert not any(x.startswith('Собираю видео: кусок') for x in labels), labels
    assert any(x.startswith('Склеиваю куски') for x in labels), labels
    print('2) ход:', ' | '.join(labels[:7]))

    # 3) одному куску рядом с другим не хватило памяти
    sh0, fails = app.sh, []

    def sh_oom(cmd, timeout=None, track=None):
        if not fails and '-filter_complex_script' in cmd and any('graph_01.txt' in str(x) for x in cmd):
            fails.append(1)
            raise RuntimeError('ffmpeg: остановлен системой (сигнал 9) — не хватило памяти сервера монтажа')
        return sh0(cmd, timeout, track)
    app.sh = sh_oom
    try:
        r3, f3, _ = go('oom', 2, True)
    finally:
        app.sh = sh0
    c3 = r3['chunks']
    assert fails and c3['jobs'] == 1 and c3['mode'] == 'cuts' and len(c3['redo']) == n, c3
    assert same_picture(f1, f3) and md5(f3, 'a') == a1
    print('3) кусок рядом не собрался — дальше по одному, ролик тот же')

    # 4) звук рядом не собрался
    fails.clear()

    def sh_snd(cmd, timeout=None, track=None):
        if not fails and str(cmd[-1]).endswith('audio.m4a'):
            fails.append(1)
            raise RuntimeError('ffmpeg: проба — звук')
        return sh0(cmd, timeout, track)
    fc0, bad = app.file_check, []

    def fc_bad(*a, **k):
        if not bad:
            bad.append(1)
            raise RuntimeError('проба — проверка рядом упала')
        return fc0(*a, **k)
    app.sh, app.file_check = sh_snd, fc_bad
    try:
        r4, f4, _ = go('snd', 2, True)
    finally:
        app.sh, app.file_check = sh0, fc0
    assert fails and r4['chunks']['sound'] == 'после', r4['chunks']
    assert same_picture(f1, f4) and md5(f4, 'a') == a1
    assert bad and same(r4['file_check']) == fc1, r4['file_check']
    print('4) звук и проверка файла рядом не вышли — сделали после, ролик и ответ те же')

    # 5) упало всё: и по кускам, и одним заходом — в фоне ничего не работает
    def sh_all(cmd, timeout=None, track=None):
        if any('graph_00.txt' in str(x) for x in cmd) or '-filter_complex_script' in cmd and any(str(x).endswith('graph.txt') for x in cmd):
            raise RuntimeError('ffmpeg: проба — всё упало')
        return sh0(cmd, timeout, track)
    app.sh = sh_all
    try:
        go('dead', 2, True)
        raise AssertionError('должно было упасть')
    except RuntimeError as e:
        assert 'всё упало' in str(e), e
    finally:
        app.sh = sh0
    assert not ffmpegs(), ffmpegs()
    print('5) сборка упала — FFmpeg в фоне не остался')

    # 6) сколько сразу
    cpu0, mem0 = os.cpu_count, app.mem_info
    try:
        os.environ['CHUNK_JOBS'] = 'auto'
        for cores, lim, used, want in ((4, 4.6, 0.4, 2), (4, 4.6, 2.4, 1), (2, 4.6, 0.4, 1), (8, None, None, 2), (4, 2.0, 0.1, 1)):
            os.cpu_count = lambda c=cores: c
            app.mem_info = lambda a=lim, b=used: {'limit_gb': a, 'used_gb': b}
            assert app.chunk_jobs() == want, (cores, lim, used, app.chunk_jobs())
        for v, want in (('1', 1), ('3', 3), ('9', 4), ('0', 1), ('ерунда', 2)):
            os.environ['CHUNK_JOBS'] = v
            os.cpu_count = lambda: 4
            app.mem_info = lambda: {'limit_gb': 4.6, 'used_gb': 0.3}
            assert app.chunk_jobs() == want, (v, app.chunk_jobs())
    finally:
        os.cpu_count, app.mem_info = cpu0, mem0
    print('6) chunk_jobs: ядра, память, переключатель CHUNK_JOBS')
    for e in eps:
        shutil.rmtree(app.epdir(e), ignore_errors=True)
    shutil.rmtree(d, ignore_errors=True)
    print('ok: куски по два сразу и звук рядом — 6 проверок прошли')


if __name__ == '__main__':
    main()
