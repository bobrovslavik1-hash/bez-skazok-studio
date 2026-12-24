"""Короткие новости: картинка не отстаёт от звука, сколько бы планов ни было (24.12, задача 83, нашёл стенд).
Длина каждого плана округлялась до кадра отдельно, а начало бралось по следующему кадру: на записи со сбоями за минуту набежало 2 кадра (66 мс),
на трёхминутке с 40–50 планами — до 4 кадров: губы отставали от голоса. Проверка: запись, где каждый 15-й кадр белый, режется на планы с
границами мимо сетки кадров — в готовом ролике белые кадры должны стоять ровно на тех же местах.
Запуск: python3 worker/tests/vertical_sync_test.py"""
import os
import subprocess
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import vertical as v  # noqa: E402

fails = 0
tmp = tempfile.mkdtemp(prefix='vsync_')


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)) if extra != '' else ''))
    fails += 0 if cond else 1


def white(path):
    """Номера белых кадров и сколько всего кадров."""
    r = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-vf', 'scale=16:16,format=gray', '-f', 'rawvideo', '-fps_mode', 'passthrough', '-'], capture_output=True, check=True)
    m = np.frombuffer(r.stdout, np.uint8).reshape(-1, 256).mean(axis=1)
    return [int(i) for i in np.nonzero(m > 128)[0]], len(m)


D = 21.0
host = os.path.join(tmp, 'host.mp4')       # как после prepare(): 1440×2560, 30 к/с, звук 48 кГц
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', f"color=c=0x202020:s=360x640:r=30:d={D},drawbox=c=white:t=fill:enable='eq(mod(n,15),0)',scale=1440:2560:flags=neighbor",
                '-f', 'lavfi', '-i', f"sine=f=1000:r=48000:d={D},volume='if(lt(mod(t,0.5),0.034),1,0)':eval=frame", '-c:v', 'libx264', '-preset', 'ultrafast', '-qp', '12', '-g', '30',
                '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', host], check=True)
src, n = white(host)
check(n == 630 and src == list(range(0, 630, 15)), 'запись: каждый 15-й кадр белый', (n, len(src)))


def go(name, edges, keep=None):
    segs = [{'t0': a, 't1': b, 'layout': 'host' if i % 2 else 'close'} for i, (a, b) in enumerate(zip(edges, edges[1:]))]
    out = os.path.join(tmp, 'out.mp4')
    v.render({'segments': segs, 'words': [], 'host': host, 'prepared': {'proxy': host}, 'keep': keep or [[0.0, edges[-1]]], 'stories': [],
              'flags': {'fx_v_plates': False, 'fx_v_transitions': False, 'fx_v_intro': False, 'fx_v_face': False}}, os.path.join(tmp, 'work'), out)
    got, total = white(out)
    if keep:           # какие кадры записи остались и где они в ролике
        left = [f for a, b in keep for f in range(v.frames(a), v.frames(b))]
        want = [i for i, f in enumerate(left) if f % 15 == 0]
    else:
        want = [f for f in range(0, v.frames(edges[-1]), 15)]
    shift = [g - w for g, w in zip(got, want)]
    check(got == want and total == v.frames(edges[-1]), f'{name}: белые кадры на местах, длина по плану', f'планов {len(segs)}, кадров {total} из {v.frames(edges[-1])}, сдвиг до {max(map(abs, shift or [0]))} к.')


go('границы мимо сетки', [round(i * 1.449, 3) for i in range(15)])                    # каждый план — 43,47 кадра
go('границы чуть позже кадра', [round(i * 1.337, 3) for i in range(15)])
go('ровно посередине между кадрами', [0.0, 1.55, 2.85, 4.45, 5.85, 7.45, 8.85, 10.55, 12.05], [[0.0, 3.35], [5.05, 9.45], [12.25, 16.55]])
go('после вырезов', [0.0, 1.51, 2.87, 4.46, 5.83, 7.49, 8.86, 10.52, 12.001], [[0.0, 3.337], [5.011, 9.444], [12.23, 16.461]])
print('ИТОГ:', 'всё хорошо' if not fails else f'ошибок: {fails}')
sys.exit(1 if fails else 0)
