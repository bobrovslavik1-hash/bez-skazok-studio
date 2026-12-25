"""ВРЕМЕННО: сколько ядер и секунд уходит на лёгкую копию 4K HEVC → 1080p, и что даёт каждая правка команды."""
import json, os, resource, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
R = sys.argv[1]; SEC = int(sys.argv[2]) if len(sys.argv) > 2 else 40
os.makedirs(R, exist_ok=True)
for k in ('MEDIA_DIR', 'STATE_DIR'):
    os.environ[k] = os.path.join(R, k); os.makedirs(os.environ[k], exist_ok=True)
sys.path.insert(0, os.path.dirname(HERE))
import app  # noqa
import speed_bench as sb  # noqa


def run(c):
    p = subprocess.run(c, capture_output=True, text=True)
    if p.returncode:
        print(p.stderr[-1500:]); raise SystemExit(1)
    return p


def timed(c):
    a, t = resource.getrusage(resource.RUSAGE_CHILDREN), time.time(); run(c); w = time.time() - t; b = resource.getrusage(resource.RUSAGE_CHILDREN)
    return w, b.ru_utime + b.ru_stime - a.ru_utime - a.ru_stime


src = os.path.join(R, 'src4k.mp4')
if not os.path.exists(src):
    sb.photo(os.path.join(R, 'bg.png'), 3840, 2160, 77); sb.photo(os.path.join(R, 'host.png'), 1520, 1880, 78)
    g = ("[0:v]gblur=sigma=20[b];[1:v]format=rgba,geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='255*lt(hypot((X-760)/740,(Y-940)/920),1)',loop=loop=-1:size=1:start=0,fps=30[h];"
         "[b]loop=loop=-1:size=1:start=0,fps=30[bb];[bb][h]overlay=x='1160+52*sin(2*PI*t/3.7)':y='280+28*sin(2*PI*t/1.9)':shortest=0,noise=alls=4:allf=t,format=yuv420p[v]")
    run(['ffmpeg', '-y', '-v', 'error', '-i', os.path.join(R, 'bg.png'), '-i', os.path.join(R, 'host.png'), '-f', 'lavfi', '-i', 'sine=frequency=220:duration=%d' % SEC, '-filter_complex', g,
         '-map', '[v]', '-map', '2:a', '-t', str(SEC), '-c:v', 'libx265', '-preset', 'veryfast', '-b:v', '22M', '-maxrate', '28M', '-bufsize', '44M', '-x265-params', 'log-level=error:sao=1:deblock=1', '-tag:v', 'hvc1', '-c:a', 'aac', src + '.a.mp4'])
    run(['ffmpeg', '-y', '-v', 'error', '-display_rotation', '180', '-i', src + '.a.mp4', '-c', 'copy', src])
p = app.probe(src)
print('исходник', p, round(os.path.getsize(src) * 8 / SEC / 1e6, 1), 'Мбит/с', flush=True)
ref = os.path.join(R, 'ref.mkv')
if not os.path.exists(ref):
    run(['ffmpeg', '-y', '-v', 'error', '-i', src, '-vf', 'scale=1920:1080:flags=lanczos,format=yuv420p', '-an', '-c:v', 'libx264', '-preset', 'ultrafast', '-qp', '4', ref])
base = app.light_cmd(['-i', src], p, os.path.join(R, 'o.mp4'))


def variant(pre=(), vf=None, crf=None, preset=None, flags='bicubic', flip=False):
    c = list(base)
    i = c.index('-i'); c[i:i] = list(pre)
    k = c.index('-vf'); v = c[k + 1]
    v = v.replace('flags=bicubic', 'flags=' + flags)
    if flip:
        v = v.replace('fps=%d' % app.FPS, 'hflip,vflip,fps=%d' % app.FPS)
    c[k + 1] = v
    if crf:
        c[c.index('-crf') + 1] = str(crf)
    if preset:
        c[c.index('-preset') + 1] = preset
    return c


NR = ['-display_rotation', '0']
V = [('как сейчас', variant()),
     ('только распаковка', ['ffmpeg', '-v', 'error', '-noautorotate', '-i', src, '-map', '0:v', '-f', 'null', '-']),
     ('распаковка без деблокинга', ['ffmpeg', '-v', 'error', '-skip_loop_filter', 'all', '-noautorotate', '-i', src, '-map', '0:v', '-f', 'null', '-']),
     ('переворот после уменьшения', variant(NR, flip=True)),
     ('+ bilinear', variant(NR, flip=True, flags='bilinear')),
     ('+ area', variant(NR, flip=True, flags='area')),
     ('+ fast_bilinear', variant(NR, flip=True, flags='fast_bilinear')),
     ('+ bilinear, без деблокинга неопорных', variant(NR + ['-skip_loop_filter', 'nonref'], flip=True, flags='bilinear')),
     ('+ bilinear, без деблокинга совсем', variant(NR + ['-skip_loop_filter', 'all'], flip=True, flags='bilinear')),
     ('+ bilinear, crf 18', variant(NR, flip=True, flags='bilinear', crf=18)),
     ('+ bilinear, crf 20', variant(NR, flip=True, flags='bilinear', crf=20)),
     ]
b0 = None
for name, c in V:
    w, cpu = min((timed(c) for _ in range(2)), key=lambda x: x[0])
    o = {'с': round(w, 1), 'x': round(SEC / w, 2), 'ядер': round(cpu / w, 2), 'процессора_с': round(cpu, 1)}
    if b0 is None:
        b0 = w
    o['быстрее'] = '%.0f%%' % (100 * (b0 / w - 1))
    if c[-1] != '-':
        q = app.probe(c[-1]); o['Мбит/с'] = round(os.path.getsize(c[-1]) * 8 / SEC / 1e6, 1); o['поворот'] = q['rotation']
        s = subprocess.run(['ffmpeg', '-v', 'info', '-i', c[-1], '-i', ref, '-lavfi', '[0:v][1:v]ssim', '-an', '-f', 'null', '-'], capture_output=True, text=True).stderr
        o['ssim'] = [x.split('All:')[1].split()[0] for x in s.splitlines() if 'SSIM' in x][-1:]
    print(name, json.dumps(o, ensure_ascii=False), flush=True)
