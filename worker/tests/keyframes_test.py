"""Ключевые кадры для разбора видео (11.12, «Аналитик» шаг 5): /keyframes на синтетическом ролике.
Ролик 40 с: 0–10 с синий («ведущий»), 10–16 с красный («вставка»), 16–40 с синий, с 30 с зелёный («вставка»).
Проверяем: кадр в начале вставки — нужного цвета; кадры ≤ ширины; сохраняются в out/keyframes и берутся готовыми;
время файлов кадров = время final.mp4 (уборка К7 не продлевает жизнь папке); смена сцен находит обе вставки; нет final.mp4 — ответ с причиной.
Запуск: python3 worker/tests/keyframes_test.py (нужен ffmpeg; сервер монтажа не нужен)."""
import base64, io, os, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
MEDIA = tempfile.mkdtemp()
os.environ['MEDIA_DIR'] = MEDIA
import app  # noqa: E402

app.MEDIA = MEDIA


def color_of(b64):
    """Средний цвет кадра (через ffmpeg → 1×1 rgb24)."""
    p = subprocess.run(['ffmpeg', '-v', 'error', '-i', 'pipe:0', '-vf', 'scale=1:1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', 'pipe:1'],
                       input=base64.b64decode(b64), capture_output=True, check=True)
    r, g, b = p.stdout[:3]
    return 'red' if r > 150 and g < 90 else 'green' if g > 100 and r < 90 else 'blue' if b > 150 and r < 90 else '?(%d,%d,%d)' % (r, g, b)


def width_of(b64):
    p = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'stream=width,height', '-of', 'csv=p=0', '-i', 'pipe:0'],
                       input=base64.b64decode(b64), capture_output=True, check=True)
    return [int(x) for x in p.stdout.decode().strip().split(',')]


def main():
    ep = 'news-test-kf'
    out = os.path.join(MEDIA, ep, 'out')
    os.makedirs(out)
    final = os.path.join(out, 'final.mp4')
    flt = ("color=c=blue:size=1280x720:rate=30:duration=40[a];color=c=red:size=1280x720:rate=30:duration=40[r];"
           "color=c=green:size=1280x720:rate=30:duration=40[g];"
           "[a][r]overlay=enable='between(t,10,16)'[x];[x][g]overlay=enable='gte(t,30)'")
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-filter_complex', flt, '-t', '40', '-c:v', 'libx264', '-preset', 'ultrafast',
                    '-pix_fmt', 'yuv420p', final], check=True)
    old = time.time() - 3 * 86400
    os.utime(final, (old, old))

    items = [{'t_ms': 2000, 'marker': 'host'}, {'t_ms': 10200, 'marker': 'insert 1'}, {'t_ms': 30200, 'marker': 'insert 2'},
             {'t_ms': 99000, 'marker': 'after end'}]
    r = app.do_keyframes(ep, items, 512, True, False)
    fr = r['frames']
    assert len(fr) == 4, r
    cols = [color_of(f['b64']) for f in fr]
    assert cols[:3] == ['blue', 'red', 'green'], cols
    assert cols[3] == 'green', cols   # за концом — последний кадр, не ошибка
    w, h = width_of(fr[1]['b64'])
    assert w <= 512 and h <= 512, (w, h)
    kd = os.path.join(out, 'keyframes')
    files = sorted(os.listdir(kd))
    assert len(files) == 4 and files[0] == 'k_00002000.jpg', files
    assert all(abs(os.path.getmtime(os.path.join(kd, f)) - old) < 2 for f in files), 'время кадров должно быть как у final.mp4'
    print('ok: кадры в начале вставок нужного цвета, ≤512 px, сохранены в out/keyframes, время = final.mp4')

    t0 = time.time()
    r2 = app.do_keyframes(ep, items[:3], 512, True, False)
    assert [f['b64'] for f in r2['frames']] == [f['b64'] for f in fr[:3]]
    print('ok: второй раз кадры берутся готовыми (%.2f с)' % (time.time() - t0))

    sc = app.do_keyframes(ep, [], 320, False, True)
    ts = [f['t_ms'] for f in sc['frames']]
    assert any(9500 <= t <= 10600 for t in ts) and any(29500 <= t <= 30600 for t in ts), ts
    print('ok: смена сцен находит вставки:', ts)

    os.remove(final)
    r3 = app.do_keyframes(ep, items, 512, True, False)
    assert r3['frames'] == [] and r3.get('missing') == 'final', r3
    print('ok: нет final.mp4 — пустой ответ с причиной')
    print('ВСЁ ОК')


if __name__ == '__main__':
    main()
