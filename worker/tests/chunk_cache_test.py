"""Проверка пересборки по кускам (03.12, edl.chunk_cache): изменился один кусок — собирается только он.
Синтетика: 30 с записи, куски около 15 с (план режет 30 с на 4 части по 7,5 с и собирает по ≥10 с), две «вставки» (картинка с подписью из файла, как badge_N.txt в монтаже).
Убираем первую вставку — номер второй в метках и именах файлов сдвигается, но её кусок должен взяться готовым.
Запуск: python3 worker/tests/chunk_cache_test.py (нужен ffmpeg; сервер монтажа не нужен)."""
import os, sys, shutil, subprocess, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ.setdefault('MEDIA_DIR', tempfile.mkdtemp())
import app  # noqa: E402

FONT = next((f for f in ('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', '/usr/share/fonts/dejavu/DejaVuSans.ttf') if os.path.isfile(f)), '')


def run(cmd):
    subprocess.run(cmd, check=True, capture_output=True)


def main():
    d = tempfile.mkdtemp()
    out = os.path.join(d, 'out')
    os.makedirs(out)
    raw = os.path.join(d, 'raw.mp4')
    run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=size=320x240:rate=30:duration=30', '-f', 'lavfi', '-i',
         'sine=frequency=440:duration=30', '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', raw])
    img = os.path.join(d, 'ins.png')
    run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=red:size=160x120', '-frames:v', '1', img])

    def make_vgraph(inserts):
        def vgraph(T0=0.0, T1=None, win=None, last=False):
            ss, pk = win[0], win[1]   # с 05.12 в окне ещё и начало куска в записи (вклейки «Радара»)
            args = ['ffmpeg', '-y', '-v', 'error', '-ss', '%.3f' % T0, '-t', '%.3f' % (T1 - T0), '-i', raw]
            fl = ['[0:v]fps=30,setpts=PTS-STARTPTS+%.3f/TB[b0]' % T0]
            cur, nin = 'b0', 1
            for k, it in enumerate(inserts):
                if not (T0 <= it['at'] < T1):
                    continue
                tf = os.path.join(out, 'badge_%d.txt' % k)   # как в монтаже: имя по номеру вставки, файл пересоздаётся
                with open(tf, 'w', encoding='utf-8') as f:
                    f.write(it['badge'])
                args += ['-loop', '1', '-t', '3', '-i', img]
                txt = (',drawtext=fontfile=%s:textfile=%s:fontsize=20:fontcolor=white' % (FONT, tf)) if FONT else ''
                fl.append('[%d:v]format=yuv420p%s,setpts=PTS-STARTPTS+%.3f/TB[i%d]' % (nin, txt, it['at'], k))
                fl.append("[%s][i%d]overlay=eof_action=pass:enable='between(t,%.3f,%.3f)'[v%d]" % (cur, k, it['at'], it['at'] + 3, k))
                cur, nin = 'v%d' % k, nin + 1
            return args, fl, cur, nin
        return vgraph

    def agraph(args, fl, nin, sfx_p):
        fl.append('[0:a]anull[aout]')
        return 'aout'

    keep = [(0.0, 30.0, 1)]
    a = {'at': 2.0, 'badge': 'Источник: один'}
    b = {'at': 25.0, 'badge': 'Источник: два'}
    dst = os.path.join(out, 'final.tmp.mp4')
    r1 = app.render_chunked(raw, out, dst, keep, 10.0, make_vgraph([a, b]), agraph, '', 30.0, cache=True)
    assert (r1['chunks'], r1['reused'], [x[0] for x in r1['redo']]) == (2, 0, [1, 2]), r1
    r2 = app.render_chunked(raw, out, dst, keep, 10.0, make_vgraph([a, b]), agraph, '', 30.0, cache=True)
    assert (r2['chunks'], r2['reused'], r2['redo']) == (2, 2, []), r2
    r3 = app.render_chunked(raw, out, dst, keep, 10.0, make_vgraph([b]), agraph, '', 30.0, cache=True)   # убрали первую вставку
    assert (r3['chunks'], r3['reused'], [x[0] for x in r3['redo']]) == (2, 1, [1]), r3   # 15.12: какой кусок собран заново
    b2 = dict(b, badge='Источник: другой')   # подпись поменялась — её кусок собирается заново
    r4 = app.render_chunked(raw, out, dst, keep, 10.0, make_vgraph([b2]), agraph, '', 30.0, cache=True)
    assert (r4['chunks'], r4['reused'], [x[0] for x in r4['redo']]) == (2, 1, [2]), r4
    dur = app.probe(dst)['duration']
    assert abs(dur - 30.0) < 0.5, dur
    left = sorted(os.listdir(os.path.join(out, 'chunks')))
    assert len(left) == 2, left   # куски прошлых сборок убраны
    r5 = app.render_chunked(raw, out, dst, keep, 10.0, make_vgraph([b2]), agraph, '', 30.0, cache=False)   # выключено — как раньше
    assert (r5['chunks'], r5['reused'], len(r5['redo'])) == (2, 0, 2), r5
    shutil.rmtree(d, ignore_errors=True)
    # 15.12 (задача 52, правка 3): куски по 2 минуты записи — запись 21 мин со склейками каждые 7–40 с
    import random
    rnd, t, keep_l = random.Random(15), 0.0, []
    while t < 1270:
        a = t + rnd.uniform(0.3, 2.0)
        b = min(1277.0, a + rnd.uniform(7, 40))
        keep_l.append((round(a, 2), round(b, 2), 1))
        t = b
    for R, lo, hi in ((240.0, 5, 6), (120.0, 10, 11)):
        ch = app.plan_chunks_cuts(keep_l, R)
        flat = [p for c in ch for p in c]
        assert lo <= len(ch) <= hi, (R, len(ch))
        assert abs(sum(app.seg_len(p) for p in flat) - sum(b - a for a, b, _ in keep_l)) < 1e-6, R   # ни кусочка не потеряно и не повторено
        assert all(app.seg_len(p) > 0 for p in flat) and all(flat[k][1] <= flat[k + 1][0] + 1e-9 for k in range(len(flat) - 1)), R
        assert all(sum(app.seg_len(p) for p in c) >= 20 for c in ch), R   # короткий кусок прилипает к соседу
    print('ok: пересборка по кускам — 5 проверок прошли; куски по 2 мин: 21 мин записи → %d кусков вместо %d'
          % (len(app.plan_chunks_cuts(keep_l, 120.0)), len(app.plan_chunks_cuts(keep_l, 240.0))))


if __name__ == '__main__':
    main()
