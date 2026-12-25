"""Полная репетиция длинного выпуска до живой записи (25.12, задача 85): настоящие слова, сценарий и план узла К5 с переключателями сервера.
Вместо записи — «ведущий» (лицо из образцов scikit-image), вместо чужих фото и скринов — заглушки; карточки, заставки глав, карта, надписи и
«кто это» рисуются настоящие. Нужна перед каждой выкладкой, где меняется сборка: видно, что всё новое работает ВМЕСТЕ, а не по отдельности.

    python3 worker/tests/full_build.py ДАННЫЕ.json ПАПКА [--flags флаги.json] [--pics папка с картинками] [--set fx_ins_look=FALSE,…] [--name a] [--plan]
ДАННЫЕ.json — ответ montage_data коннектора Студии; флаги.json — строка направления (list_directions; значения 'TRUE'/'FALSE' или true/false).
--plan — только план и вставки, без сборки. CHUNK_JOBS=2 — по два куска сразу и на двух ядрах (память мерить так).
Итог: ПАПКА/ИМЯ.json (время этапов, пик памяти, предупреждения), листы кадров — ПАПКА/ИМЯ_вставки_N.jpg и ИМЯ_шортсы.jpg. Не в CI: 25–60 минут."""
import argparse
import asyncio
import base64
import io
import json
import os
import shutil
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
ap = argparse.ArgumentParser()
ap.add_argument('data')
ap.add_argument('dir')
ap.add_argument('--flags', default='')
ap.add_argument('--pics', default='')
ap.add_argument('--set', default='')
ap.add_argument('--name', default='a')
ap.add_argument('--plan', action='store_true')
A = ap.parse_args()
A.dir = os.path.abspath(A.dir)
os.environ['MEDIA_DIR'], os.environ['STATE_DIR'] = os.path.join(A.dir, 'media'), os.path.join(A.dir, 'state')
for d in (os.environ['MEDIA_DIR'], os.environ['STATE_DIR'], os.path.join(A.dir, 'assets')):
    os.makedirs(d, exist_ok=True)
sys.path[:0] = [os.path.join(ROOT, 'worker'), HERE]
import app  # noqa: E402
import gfx  # noqa: E402

EP = 'reh-' + A.name
ASSETS = os.path.join(A.dir, 'assets')
VIDEO = ('.mp4', '.mov')


def run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode:
        raise SystemExit(' '.join(cmd)[:300] + '\n' + p.stderr[-1500:])


# ---------- заглушки: фото, скрин, видео, лицо ----------
def pictures():
    from PIL import Image
    src = sorted(os.path.join(A.pics, f) for f in os.listdir(A.pics)) if A.pics else []
    src = [p for p in src if os.path.basename(p).split('.')[0] in ('coffee', 'rocket', 'motorcycle_left', 'chelsea', 'hubble_deep_field', 'retina', 'brick', 'motorcycle_right')]
    out = []
    for i, (w, h) in enumerate(((1600, 1067), (1280, 720), (1200, 900), (1080, 1350), (1600, 900), (900, 1200), (1300, 820), (630, 360))):
        p = os.path.join(ASSETS, 'photo%d.jpg' % i)
        if not os.path.exists(p):
            if src:
                im = Image.open(src[i % len(src)]).convert('RGB')
                k = max(w / im.width, h / im.height)
                im = im.resize((round(im.width * k) + 1, round(im.height * k) + 1), Image.LANCZOS)
                im.crop(((im.width - w) // 2, (im.height - h) // 2, (im.width - w) // 2 + w, (im.height - h) // 2 + h)).save(p, quality=90)
            else:
                import speed_bench
                speed_bench.photo(p, w, h, i + 1)
        out.append(p)
    return out


def face_png():
    p = os.path.join(A.pics, 'astronaut.png') if A.pics else ''
    return p if p and os.path.exists(p) else ''


def recording(sec):
    """Ведущий 1080p, 30 к/с: минута, повторённая копированием — готова за секунды, для сборки — обычная запись."""
    from PIL import Image, ImageDraw, ImageFilter
    one, full = os.path.join(ASSETS, 'host60.mp4'), os.path.join(ASSETS, 'host_%d.mp4' % sec)
    if not os.path.exists(one):
        bg = Image.open(pictures()[0]).convert('RGB').resize((1920, 1080)).filter(ImageFilter.GaussianBlur(22))
        bg.save(os.path.join(ASSETS, 'bg.png'))
        f = face_png()
        im = (Image.open(f).convert('RGB') if f else Image.new('RGB', (512, 512), (170, 130, 110))).resize((1080, 1080), Image.LANCZOS)
        mask = Image.new('L', im.size, 0)
        ImageDraw.Draw(mask).ellipse((60, -80, 1020, 1300), fill=255)
        im.putalpha(mask.filter(ImageFilter.GaussianBlur(6)))
        im.save(os.path.join(ASSETS, 'host.png'))
        g = ("[0:v]loop=loop=-1:size=1:start=0,fps=30[b];[1:v]loop=loop=-1:size=1:start=0,fps=30[h];[b][h]overlay=x='420+22*sin(2*PI*t/4)':y='12*sin(2*PI*t/2)':shortest=0,noise=alls=3:allf=t,format=yuv420p[v]")
        run(['ffmpeg', '-y', '-v', 'error', '-i', os.path.join(ASSETS, 'bg.png'), '-i', os.path.join(ASSETS, 'host.png'), '-f', 'lavfi', '-i', 'anoisesrc=color=pink:amplitude=.12:duration=60', '-filter_complex', g,
             '-map', '[v]', '-map', '2:a', '-t', '60', '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '20', '-g', '60', '-c:a', 'aac', '-ar', '48000', one])
    if not os.path.exists(full):
        run(['ffmpeg', '-y', '-v', 'error', '-stream_loop', str(sec // 60 + 1), '-i', one, '-t', str(sec), '-c', 'copy', full])
    return full


# ---------- вставки: карточки настоящие, фото и скрины — заглушки ----------
class Req:
    def __init__(self, b):
        self.b = b

    async def json(self):
        return self.b


def make_inserts(script, flags):
    """Тот же заказ, что фабрика отдаёт серверу монтажа (studio/app/factory.py: rows и make), только «сервер» — здесь."""
    sys.path.insert(0, os.path.join(ROOT, 'studio'))
    keep, sys.modules['app'] = sys.modules['app'], None
    del sys.modules['app']
    os.environ.setdefault('STUDIO_DB_DSN', 'host=none')
    from importlib import import_module
    factory = import_module('app.factory')
    for k in [k for k in sys.modules if k == 'app' or k.startswith('app.')]:
        del sys.modules[k]
    sys.modules['app'] = keep
    sys.path.remove(os.path.join(ROOT, 'studio'))
    pics, n = pictures(), [0]
    clip, shot = os.path.join(ASSETS, 'clip.mp4'), os.path.join(A.pics, 'page.png') if A.pics else pics[1]
    if not os.path.exists(clip):
        run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'mandelbrot=size=1280x720:rate=25', '-t', '9', '-c:v', 'libx264', '-preset', 'veryfast', '-pix_fmt', 'yuv420p', clip])
    if face_png():
        app.person_photo = lambda url: 'data:image/png;base64,' + base64.b64encode(open(face_png(), 'rb').read()).decode()
    loop = asyncio.new_event_loop()

    def worker(path, body, timeout=0):
        if path in ('/media', '/download', '/screenshot'):
            n[0] += 1
            return {'path': shot if path == '/screenshot' else clip if n[0] % 6 == 0 else pics[n[0] % len(pics)]}
        r = loop.run_until_complete(app.graphic(Req(body)))
        if not isinstance(r, dict):
            raise RuntimeError(r.body.decode())
        return r
    t0, rows = time.time(), []
    old = os.path.join(A.dir, 'inserts.json')
    if os.path.exists(old):
        return json.load(open(old, encoding='utf-8'))
    for j in factory.rows({'id': 'reh-ins', 'script': script}, flags):
        if j['kind'] == 'lower' and str(j['data'].get('kicker') or '').lower() in ('человек', ''):      # карточка «кто это» (whois.py): фото и строка о человеке
            j['data'].update(photo_url='x', bio='Занимает пост с 1 марта 2024 года; раньше — министр и депутат', seconds=6)
            j['seconds'] = 6
        r = factory.make(j, worker)
        rows.append(dict(marker=r['marker'], kind=r['kind'], path=r['path'], status=r['status'], note=r['note'] or 'Фото: источник', spec=r['spec']))
    loop.run_until_complete((loop.run_until_complete(app.browser())).close())
    bad = [r for r in rows if r['status'] != 'ok']
    print('вставок %d за %.0f с, не вышло: %s' % (len(rows), time.time() - t0, bad or 'нет'), flush=True)
    json.dump(rows, open(old, 'w', encoding='utf-8'), ensure_ascii=False)
    return rows


# ---------- план: живой узел К5 ----------
def make_plan(words, script, flags, ins):
    c = dict(ep=dict(id=EP, direction_id=flags['id'], script=script), tr=dict(words=[dict(text=t, start=s, end=e) for s, e, t in words]), ins=ins, dirs=[flags], au={'screen_share': 0.0})
    a, b = os.path.join(A.dir, 'case.json'), os.path.join(A.dir, 'plan_%s.json' % A.name)
    json.dump([c], open(a, 'w', encoding='utf-8'), ensure_ascii=False)
    run(['node', os.path.join(ROOT, 'n8n', 'tests', 'plan_run.js'), os.path.join(ROOT, 'n8n', 'К5_Монтажный_план.js'), a, b])
    r = json.load(open(b, encoding='utf-8'))[0]
    if r.get('err'):
        raise SystemExit('план: ' + r['err'])
    return r['out']


# ---------- память всего дерева процессов ----------
def tree_mb():
    kids, rss, name = {}, {}, {}
    for p in os.listdir('/proc'):
        if p.isdigit():
            try:
                st = open('/proc/%s/stat' % p).read()
                f = st[st.rindex(')') + 2:].split()
                kids.setdefault(int(f[1]), []).append(int(p))
                rss[int(p)], name[int(p)] = int(open('/proc/%s/statm' % p).read().split()[1]) * 4096 / 1e6, st[st.index('(') + 1:st.rindex(')')]
            except (OSError, ValueError, IndexError):
                pass
    s, ff, todo = 0, 0, [os.getpid()]
    while todo:
        p = todo.pop()
        s += rss.get(p, 0)
        ff += rss.get(p, 0) if name.get(p) == 'ffmpeg' else 0
        todo += kids.get(p, [])
    return s, ff


def watch(stop, log):
    t0 = time.time()
    while not stop.wait(.5):
        log.append((round(time.time() - t0, 1), *[round(x) for x in tree_mb()]))


# ---------- листы кадров ----------
def sheet(frames, path, w=480, cols=4):
    from PIL import Image, ImageDraw, ImageFont
    font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 17)
    ims = [(t, Image.open(io.BytesIO(base64.b64decode(b))).convert('RGB')) for t, b in frames]
    if not ims:
        return
    h = max(i.height * w // i.width for _, i in ims) + 24
    out = Image.new('RGB', (cols * w, h * ((len(ims) + cols - 1) // cols)), '#222')
    d = ImageDraw.Draw(out)
    for n, (t, im) in enumerate(ims):
        x, y = n % cols * w, n // cols * h
        out.paste(im.resize((w - 4, im.height * (w - 4) // im.width)), (x + 2, y + 22))
        d.text((x + 6, y + 2), t, fill='#fff', font=font)
    out.save(path, quality=86)


def main():
    d = json.load(open(A.data, encoding='utf-8'))
    words, script = d['words'], d['script']
    flags = json.load(open(A.flags, encoding='utf-8')) if A.flags else __import__('plan_parity_test').NEWS
    flags = {k: ('TRUE' if v else 'FALSE') if isinstance(v, bool) else v for k, v in flags.items()}
    flags.update(x.split('=') for x in A.set.split(',') if '=' in x)
    ins = make_inserts(script, flags)
    pl = make_plan(words, script, flags, ins)
    e = pl['edl']
    print('план: вставок %d, кусков речи %d, длина %.1f мин, шортсов %d; %s' % (len(e['inserts']), len(e['keep']), e['duration_ms'] / 60000, len(e.get('shorts') or []),
          {k: e.get(k) for k in ('par', 'pip_look', 'short_look', 'chunk_s', 'chunk_cache', 'shorts_layout', 'audio_master', 'file_check', 'review_reel') if k in e}), flush=True)
    print('субтитры по сценарию: %s' % (len(e.get('say') or []) and 'да, сюжетов %d' % len(e['say'])), flush=True)
    if A.plan:
        return
    e['asr'] = {'id': 'x', 'language_code': 'ru', 'audio_duration': words[-1][1] / 1000, 'words': [{'text': t, 'start': s, 'end': x, 'confidence': .95} for s, x, t in words]}
    src = recording(int(words[-1][1] / 1000) + 4)
    shutil.rmtree(app.epdir(EP), ignore_errors=True)
    os.link(src, os.path.join(app.epdir(EP), 'raw.mp4'))
    app.same_rec_dirs = lambda ep: []
    stop, log = threading.Event(), []
    th = threading.Thread(target=watch, args=(stop, log), daemon=True)
    th.start()
    t0 = time.time()
    r = app.do_render(EP, e)
    stop.set()
    th.join()
    top = max(log, key=lambda x: x[1])
    res = {'секунд': round(time.time() - t0), 'пик_МБ': top[1], 'из_них_ffmpeg': top[2], 'на_секунде': top[0], 'итог': {k: v for k, v in r.items() if k not in ('words', 'asr')}}
    json.dump(dict(res, память=log), open(os.path.join(A.dir, A.name + '.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps(res, ensure_ascii=False)[:6000], flush=True)
    items = [{'marker': '%s %s' % (i['marker'], i['kind']), 't_ms': i['at_ms'] + i['dur_ms'] / 2} for i in e['inserts']]
    fr = app.do_frames(EP, items, 640)['frames']
    for k in range(0, len(fr), 24):
        sheet([(x['marker'] + ' · %.0f с' % (x['t_ms'] / 1000), x['b64']) for x in fr[k:k + 24]], os.path.join(A.dir, '%s_вставки_%d.jpg' % (A.name, k // 24 + 1)))
    sh = []
    for f in sorted(os.listdir(app.epdir(EP, 'out'))):
        if f.startswith('short_') and f.endswith('.mp4') and f[6:-4].isdigit():
            n = app.probe(os.path.join(app.epdir(EP, 'out'), f))['duration'] or 0
            sh += [(f[:-4] + ' %s с' % x['marker'], x['b64']) for x in app.do_frames(EP, [{'marker': '%.0f' % t, 't_ms': t * 1000} for t in [n * (i + .5) / 12 for i in range(12)]], 360, f)['frames']]
    sheet(sh, os.path.join(A.dir, A.name + '_шортсы.jpg'), 240, 12)


if __name__ == '__main__':
    main()
