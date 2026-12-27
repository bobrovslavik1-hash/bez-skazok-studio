"""reel.py — задания → ролик со звуком. python3 reel.py итог.mp4 папка 01 03 …  (вертикальные — 01v 03v …; задания пишет demo.py)"""
import os, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
import make, zvuk


def clip(job, out, crf=17, fade=.13):
    """Одна сцена: кадры рисует программа scene, звук — zvuk.py по тем же моментам."""
    v = job.rstrip('/').endswith('v'); W, H = (1080, 1920) if v else (1920, 1080); B = make.ready(); tmp = out[:-4] + '.tmp.mp4'; zvuk.scene(job)
    with open(job + '/job.txt') as f: dur = float(next(l.split()[1] for l in f if l.startswith('dur')))
    n = int(round(dur * 30)); r = subprocess.Popen([os.path.join(B, 'scenev' if v else 'scene'), '0', str(n)], stdout=subprocess.PIPE, env={**os.environ, 'JOB': job, 'GEO': B})
    f = subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '%dx%d' % (W, H), '-r', '30', '-i', '-', '-i', job + '/sound.wav', '-vf', 'fade=t=in:d=%.2f,fade=t=out:st=%.3f:d=%.2f,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p' % (fade, dur - fade, fade),
                        '-c:v', 'libx264', '-crf', str(crf), '-preset', 'veryfast', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', '-c:a', 'aac', '-b:a', '192k', '-t', '%.3f' % dur, tmp], stdin=r.stdout)
    r.stdout.close(); r.wait()
    if f.returncode or r.returncode: raise RuntimeError('сбой на %s' % job)
    os.replace(tmp, out); return out


def join(clips, out):
    with tempfile.NamedTemporaryFile('w', suffix='.txt', delete=False) as f: f.write(''.join("file '%s'\n" % os.path.abspath(c) for c in clips))
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', f.name, '-c', 'copy', '-movflags', '+faststart', out], check=True); os.remove(f.name)


if __name__ == '__main__':
    t = time.time(); out, d, J = sys.argv[1], sys.argv[2], sys.argv[3:]
    with ThreadPoolExecutor(max(1, os.cpu_count() or 1)) as ex: C = list(ex.map(lambda j: clip(os.path.join(d, j), os.path.join(d, 'clip_%s.mp4' % j)), J))
    join(C, out); print('готово', out, '%.0f с' % (time.time() - t))
