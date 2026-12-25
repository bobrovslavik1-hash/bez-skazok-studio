"""Замер скорости сборки длинного выпуска на похожем материале (25.12, задача 85): настоящий do_render, 1080p, 30 к/с.
Запись «ведущий в кадре» с шумом, склейки каждые ~16 с, на 2 минуты — как в декабрьских выпусках: заставка главы, 2–3 фото, видео источника,
карточка-цитата или цифра, карта, надпись; субтитры по словам, наезды на склейках, окошко ведущего.
    python3 worker/tests/speed_bench.py ПАПКА [минут] — собрать и показать: сколько шла картинка, сколько ядер занято, пик памяти
    BENCH_REF=папка/final.mp4 — сверить картинку с прошлой сборкой (SSIM по кадрам)
    BENCH_FULL=1 — как настоящий выпуск: чистка и громкость звука, звуки монтажа, три шортса, проверка файла, нарезка мест
    BENCH_PAR=1,2 — собрать подряд несколькими способами: 1 — всё по очереди, 2 и 3 — столько кусков сразу и звук рядом
Не в CI: это замер, а не проверка."""
import asyncio
import json
import os
import random
import resource
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = sys.argv[1] if len(sys.argv) > 1 else '/tmp/speed'
MIN = float(sys.argv[2]) if len(sys.argv) > 2 else 4.2
os.makedirs(ROOT, exist_ok=True)
os.environ['MEDIA_DIR'] = os.path.join(ROOT, 'media')
os.environ['STATE_DIR'] = os.path.join(ROOT, 'state')
for k in ('MEDIA_DIR', 'STATE_DIR'):
    os.makedirs(os.environ[k], exist_ok=True)
sys.path.insert(0, os.environ.get('WORKER_DIR') or os.path.dirname(HERE))
import app  # noqa: E402
import gfx  # noqa: E402

BRAND = {'brand_color': '#111111', 'accent_color': '#E53935', 'channel': 'Без сказок', 'title': 'Замер скорости'}
A = os.path.join(ROOT, 'assets')
os.makedirs(A, exist_ok=True)


def run(cmd):
    subprocess.run(cmd, check=True, capture_output=True)


def photo(path, w, h, seed):
    """Похоже на фото: плавные пятна, мелкие детали, шум."""
    import numpy as np
    from PIL import Image
    r = np.random.default_rng(seed)
    im = sum(np.asarray(Image.fromarray((r.random((h // k + 2, w // k + 2, 3)) * 255).astype('uint8')).resize((w, h), Image.BICUBIC), dtype=float) * a
             for k, a in ((160, .5), (40, .25), (9, .15), (2, .1)))
    Image.fromarray(im.clip(0, 255).astype('uint8')).save(path, quality=90)


async def cards():
    jobs = {'chapter.mov': (gfx.chapter({'label': 'Краматорск без света', 'chapter_no': 2, 'kicker': 'Сюжет'}, BRAND, 3.0), 3.0, True),
            'callout.mov': (gfx.callout({'label': '346 «нарушений»', 'sub': 'за первые сутки'}, BRAND, 3.0), 3.0, True),
            'quote.mp4': (gfx.card('quote', {'quote': 'Можно сделать только то, что можно. Война — мерзкая вещь', 'label': 'Президент', 'source': 'Axios'}, BRAND, 'dark', 0), 7.0, False),
            'number.mp4': (gfx.card('number', {'number': '240', 'label': 'ударных дронов', 'sub': 'за сутки', 'source': 'ПСУ'}, BRAND, 'light', 0), 7.0, False),
            'map.mp4': (gfx.locator_map({'place': 'Краматорск', 'label': 'Краматорск'}, {'lat': 48.7389, 'lon': 37.5844, 'name': 'Краматорск', 'country': 'UA'}, BRAND, 7.0, style='light'), 7.0, False)}
    for name, (html, sec, alpha) in jobs.items():
        out = os.path.join(A, name)
        if os.path.exists(out):
            continue
        n = await app.shoot(html, sec, os.path.join(A, name + '_f'), transparent=alpha, **({'full': True} if alpha else {}))
        app.encode_frames(os.path.join(A, name + '_f'), n, sec, out, *([True] if alpha else []))
    b = await app.browser()
    await b.close()


def assets():
    for i, (w, h) in enumerate(((1600, 1067), (1280, 720), (1200, 900), (1080, 1350))):
        if not os.path.exists(os.path.join(A, 'photo%d.jpg' % i)):
            photo(os.path.join(A, 'photo%d.jpg' % i), w, h, i + 1)
    if not os.path.exists(os.path.join(A, 'shot.png')):
        photo(os.path.join(A, 'shot.png'), 1400, 1000, 9)
    if not os.path.exists(os.path.join(A, 'clip.mp4')):
        run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'mandelbrot=size=1280x720:rate=25', '-t', '9', '-c:v', 'libx264', '-preset', 'veryfast', '-pix_fmt', 'yuv420p', os.path.join(A, 'clip.mp4')])
    asyncio.run(cards())


def recording(path, sec):
    """«Ведущий»: размытый фон, крупная фигура покачивается, шум матрицы — лёгкая копия такого весит как настоящая (~20 Мбит/с)."""
    photo(os.path.join(A, 'bg.png'), 1920, 1080, 77)
    photo(os.path.join(A, 'host.png'), 760, 940, 78)
    g = ("[0:v]gblur=sigma=14[b];[1:v]format=rgba,geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='255*lt(hypot((X-380)/370,(Y-470)/460),1)',loop=loop=-1:size=1:start=0,fps=30[h];"
         "[b]loop=loop=-1:size=1:start=0,fps=30[bb];[bb][h]overlay=x='580+26*sin(2*PI*t/3.7)':y='150+14*sin(2*PI*t/1.9)':shortest=0,noise=alls=%s:allf=t,format=yuv420p[v]" % os.environ.get('BENCH_NOISE', '3') + "")
    run(['ffmpeg', '-y', '-v', 'error', '-i', os.path.join(A, 'bg.png'), '-i', os.path.join(A, 'host.png'), '-f', 'lavfi', '-i', 'sine=frequency=220:duration=%g' % sec,
         '-filter_complex', g, '-map', '[v]', '-map', '2:a', '-t', '%g' % sec, '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '16', '-g', '60', '-c:a', 'aac', path])


def plan(sec):
    random.seed(5)
    keep, t = [], 0
    while t < sec * 1000 - 9000:
        d = random.choice((9300, 14200, 17600, 22400, 6100))
        keep.append((t, min(t + d, int(sec * 1000))))
        t += d + random.choice((400, 700, 1300))
    total = sum(b - a for a, b in keep)
    P = lambda n: os.path.join(A, n)      # noqa: E731
    ins, t, n = [], 7000, 0
    seq = [('chapter', 'chapter.mov', 3000), ('source_media', 'photo0.jpg', 5200), ('quote', 'quote.mp4', 6400), ('source_media', 'clip.mp4', 6000), ('callout', 'callout.mov', 3000),
           ('source_media', 'photo2.jpg', 5600), ('map', 'map.mp4', 6000), ('chapter', 'chapter.mov', 3000), ('screenshot', 'shot.png', 6200), ('source_media', 'photo3.jpg', 5000), ('number', 'number.mp4', 5600)]
    while t < total - 9000:
        k, f, d = seq[n % len(seq)]
        ins.append({'marker': str(n + 1), 'kind': k, 'path': P(f), 'at_ms': t, 'dur_ms': d, 'layout': 'full' if n % 5 in (1, 3) else 'full_pip', 'badge': '' if k in ('chapter', 'callout', 'quote', 'map', 'number') else 'Источник: Reuters'})
        t += d + random.choice((11000, 17000, 21000))
        n += 1
    words, r = [], 300
    while r < total - 600:
        words.append([r, r + 380, 'слово%d%s' % (r // 500, '.' if (r // 500) % 7 == 0 else '')])
        r += 500
    return {'keep': [{'in_ms': a, 'out_ms': b} for a, b in keep], 'inserts': ins, 'words': words, 'srt': '', 'gaps': [], 'duration_ms': total, 'brand': BRAND, 'bumpers': False, 'cta': False,
            'sfx': False, 'zoom': os.environ.get('BENCH_ZOOM', 'cuts'), 'denoise': False, 'bleep': False, 'chunk_s': 120, 'chunk_cache': True, 'chunk_by_cuts': True, 'pip_docs': True, 'pip_mix': True,
            'exit_fx': True, 'pip_look': int(os.environ.get('BENCH_PIP', '1')), 'shorts': [], 'file_check': False,
            **(full(keep, total) if os.environ.get('BENCH_FULL') == '1' else {})}


def full(keep, total):
    """Всё, что идёт в настоящем выпуске после картинки."""
    sh_ = []
    for k in range(3):
        a = keep[2 + 4 * k][0]
        b = min(keep[2 + 4 * k][1] + 26000, keep[-1][1])
        sh_.append({'name': 'short_%d' % (k + 1), 'ranges': [{'in_ms': a, 'out_ms': b}], 'words': [{'s': i * 500, 'e': i * 500 + 380, 'w': 'слово%d' % i} for i in range((b - a) // 500)]})
    return {'denoise': True, 'sfx': True, 'bleep': True, 'audio_master': True, 'file_check': True, 'soft_cuts': True, 'shorts': sh_, 'shorts_layout': 'crop',
            'review_reel': True, 'review': [{'at_ms': int(total * (i + 1) / 11), 'why': 'склейка', 'prio': 3} for i in range(10)]}


def watch(stop, peak):
    """Пик памяти всех ffmpeg сразу, МБ."""
    while not stop.wait(.5):
        s = 0
        for p in os.listdir('/proc'):
            if p.isdigit():
                try:
                    with open('/proc/%s/comm' % p) as f:
                        if f.read().strip() != 'ffmpeg':
                            continue
                    with open('/proc/%s/statm' % p) as f:
                        s += int(f.read().split()[1]) * 4096 / 1e6
                except (OSError, ValueError, IndexError):
                    pass
        peak[0] = max(peak[0], s)


def one(ep, src, e, sec):
    raw = os.path.join(app.epdir(ep), 'raw.mp4')
    subprocess.run(['rm', '-rf', app.epdir(ep)])
    os.link(src, os.path.join(app.epdir(ep), 'raw.mp4'))
    assert os.path.exists(raw)
    stop, peak = threading.Event(), [0.0]
    th = threading.Thread(target=watch, args=(stop, peak), daemon=True)
    th.start()
    c0, t0 = resource.getrusage(resource.RUSAGE_CHILDREN), time.time()
    r = app.do_render(ep, e)
    w, c1 = time.time() - t0, resource.getrusage(resource.RUSAGE_CHILDREN)
    stop.set()
    cpu = c1.ru_utime + c1.ru_stime - c0.ru_utime - c0.ru_stime
    ch = r.get('chunks') or {}
    v = (ch.get('secs') or {}).get('video') or 0
    out = {'всего_с': round(w), 'картинка_с': v, 'к_реальному': round(e['duration_ms'] / 1000 / max(1, v), 2), 'ядер_занято': round(cpu / w, 2), 'процессора_с': round(cpu), 'память_МБ': round(peak[0]),
           'куски': ch, 'звук': r.get('audio_master'), 'время': r.get('timing')}
    print(json.dumps(out, ensure_ascii=False), flush=True)
    return os.path.join(app.epdir(ep, 'out'), 'final.mp4'), w


def md5(path, stream):
    return subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-map', '0:' + stream, '-c', 'copy', '-f', 'md5', '-'], capture_output=True, text=True).stdout.strip()


def main():
    sec = MIN * 60
    assets()
    src = os.path.join(A, 'raw_%g.mp4' % sec)
    if not os.path.exists(src):
        recording(src, sec)
    e = plan(sec)
    app.same_rec_dirs = lambda ep: []      # каждый раз с нуля, без готовых кусков
    print('запись %.1f мин (%.1f Мбит/с), вставок %d, склеек %d, ядер %d' % (sec / 60, os.path.getsize(src) * 8 / sec / 1e6, len(e['inserts']), len(e['keep']), os.cpu_count()), flush=True)
    fin, res = '', []
    for how in os.environ.get('BENCH_PAR', '').split(',') if os.environ.get('BENCH_PAR') else [None]:
        if how is not None:
            os.environ['CHUNK_JOBS'] = how
            e['par'] = 0 if how == '1' else 1
            print('--- %s' % ('по очереди, как раньше' if how == '1' else 'по %s куска сразу, звук рядом' % how), flush=True)
        fin, w = one('bench-' + os.environ.get('BENCH_NAME', 'a') + (how or ''), src, dict(e), sec)
        res.append((how, w, md5(fin, 'v'), md5(fin, 'a')))
    if len(res) > 1:
        for how, w, v, a_ in res:
            print('способ %s: %.0f с, быстрее в %.2f раза, картинка %s, звук %s' % (how, w, res[0][1] / w, 'та же' if v == res[0][2] else 'ДРУГАЯ', 'тот же' if a_ == res[0][3] else 'ДРУГОЙ'), flush=True)
    ref = os.environ.get('BENCH_REF')
    if ref:
        p = subprocess.run(['ffmpeg', '-v', 'info', '-i', fin, '-i', ref, '-lavfi', '[0:v][1:v]ssim=stats_file=%s' % os.path.join(ROOT, 'ssim.txt'), '-an', '-f', 'null', '-'], capture_output=True, text=True)
        print([x for x in p.stderr.splitlines() if 'SSIM' in x][-1:])
    print('файл', fin, round(os.path.getsize(fin) / 1e6, 1), 'МБ')


if __name__ == '__main__':
    main()
