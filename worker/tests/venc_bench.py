"""ВРЕМЕННО: чем сжимать куски — время сборки картинки, размер и похожесть на почти несжатую сборку."""
import json, os, subprocess, sys
os.environ.setdefault('BENCH_NOISE', '1')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import speed_bench as sb  # noqa
app = sb.app
sb.assets()
sec = sb.MIN * 60
src = os.path.join(sb.A, 'raw_n1_%g.mp4' % sec)
if not os.path.exists(src):
    sb.recording(src, sec)
e = dict(sb.plan(sec), par=0)
app.same_rec_dirs = lambda ep: []
os.environ['CHUNK_JOBS'] = '1'


def build(name, enc):
    app.VENC = ['-c:v', 'libx264'] + enc + ['-pix_fmt', 'yuv420p']
    fin, w = sb.one('venc-' + name, src, dict(e), sec)
    return fin, w


ref, _ = build('ref', ['-preset', 'ultrafast', '-qp', '6'])
rows = []
for name, enc in (('veryfast21', ['-preset', 'veryfast', '-crf', '21']), ('superfast21', ['-preset', 'superfast', '-crf', '21']), ('superfast20', ['-preset', 'superfast', '-crf', '20']),
                  ('superfast19', ['-preset', 'superfast', '-crf', '19']), ('ultrafast19', ['-preset', 'ultrafast', '-crf', '19']), ('veryfast21-b', ['-preset', 'veryfast', '-crf', '21'])):
    fin, w = build(name, enc)
    p = subprocess.run(['ffmpeg', '-v', 'info', '-i', fin, '-i', ref, '-lavfi', '[0:v]split[a][b];[1:v]split[c][d];[a][c]ssim;[b][d]psnr', '-an', '-f', 'null', '-'], capture_output=True, text=True)
    s = [x.split('All:')[1].split()[0] for x in p.stderr.splitlines() if 'SSIM' in x][-1:]
    q = [x.split('average:')[1].split()[0] for x in p.stderr.splitlines() if 'PSNR' in x and 'average:' in x][-1:]
    rows.append({'чем': name, 'с': round(w), 'МБ': round(os.path.getsize(fin) / 1e6, 1), 'ssim': s, 'psnr': q})
    print('ИТОГ', json.dumps(rows[-1], ensure_ascii=False), flush=True)
