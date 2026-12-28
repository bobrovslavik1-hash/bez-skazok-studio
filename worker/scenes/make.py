"""make.py — один раз собрать программы сцен и планету: python3 make.py папка (в образе сервера монтажа — при его сборке, worker/Dockerfile).
find() — папка с готовым: из SCENES_BIN, рядом (bin/), в кэше; пусто — нигде нет. ready() — то же, но если есть gcc, собирает в кэш (тесты, проба у себя)."""
import hashlib, os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROG = [(n, v, t) for n in ('hop', 'scene') for v in ('', 'v') for t in ('', 't')]      # v — вертикальная; t — не рисует, а пишет, что и сколько секунд видно (times.py)
NEED = tuple(''.join(p) for p in PROG) + ('coarse.bin', 'fine.bin', 'lights.bin', 'lines.bin', 'countries_meta.json')
CC = ['gcc', '-O3', '-march=native', '-ffast-math', '-funroll-loops', '-Wno-format-truncation']


def version():
    h = hashlib.sha1()
    for n in ('core.h', 'hop.c', 'scene.c', 'scenes2.h', 'geo.py'):
        with open(os.path.join(HERE, n), 'rb') as f: h.update(f.read())
    return h.hexdigest()[:12]


def build(dst):
    tmp = '%s.%d' % (dst, os.getpid()); shutil.rmtree(tmp, ignore_errors=True); os.makedirs(tmp)
    jobs = [subprocess.Popen(CC + (['-DW=1080', '-DH=1920'] if v else []) + (['-DTRACE', '-O1', '-fno-unroll-loops'] if t else []) + [n + '.c', '-o', os.path.join(os.path.abspath(tmp), n + v + t), '-lm'], cwd=HERE) for n, v, t in PROG] + [subprocess.Popen([sys.executable, os.path.join(HERE, 'geo.py'), tmp])]
    if any([j.wait() for j in jobs]): shutil.rmtree(tmp, ignore_errors=True); raise RuntimeError('программы сцен не собрались')
    if whole(dst): shutil.rmtree(tmp, ignore_errors=True); return dst        # пока собирали, соседний процесс уже положил
    shutil.rmtree(dst, ignore_errors=True); os.replace(tmp, dst); return dst


def whole(d): return bool(d) and all(os.path.isfile(os.path.join(d, n)) for n in NEED)
def cache(): return os.path.join(os.environ.get('XDG_CACHE_HOME') or os.path.expanduser('~/.cache'), 'bez-skazok-scenes', version())
def find(): return next((d for d in (os.environ.get('SCENES_BIN') or '', os.path.join(HERE, 'bin'), cache()) if whole(d)), '')


def ready():
    d = find()
    if d: return d
    if not shutil.which('gcc'): raise RuntimeError('нет программ сцен и нечем собрать (gcc)')
    os.makedirs(os.path.dirname(cache()), exist_ok=True); return build(cache())


if __name__ == '__main__': print(build(os.path.abspath(sys.argv[1])))
