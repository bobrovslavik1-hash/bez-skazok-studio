"""Короткие новости 9:16 — компилятор пресетов и рендер на ffmpeg (CPU), 18.12, задача 68.
План: docs/КОРОТКИЕ_НОВОСТИ/00_ПЛАН.md (шаги 3–4, раздел 4 — шаблоны и правила кадра).

Что на входе (монтажный план, plan):
    {"host": "rec.mp4",                      # запись ведущего (вертикально, 4K) — один раз уменьшаем до 1440×2560 (prepare)
     "keep": [[0.0, 12.4], [13.1, 40.0]],     # что оставить из записи (секунды записи): паузы и дубли уже вырезаны
     "segments": [                            # кадры готового ролика (секунды ролика), подряд без дыр
        {"t0": 0, "t1": 3.0, "layout": "host"},
        {"t0": 3.0, "t1": 6.4, "layout": "split", "insert": {"path": "a.mp4", "kind": "video", "source": "Труха"}, "trans": "fade"},
        ...],
     "words": [[0.12, 0.40, "Главное"], ...], # слова ролика (секунды ролика) — субтитры
     "stories": [{"t0": 3.0, "title": "Удар по мосту"}, ...],   # начала сюжетов — плашка «2/5» и счётчик
     "preset": {...}}                         # действующая версия пресета из Студии (studio_layout_presets)

Шесть шаблонов (пресет, layouts): host — ведущий во весь экран; close — ведущий крупно (мнение); split — вставка 16:9 сверху,
ведущий снизу; window — вставка на весь экран + круглое окно ведущего; voice — вставка + голос (не дольше 9 с);
card — карточка 9:16. Субтитры по шаблону и никогда не на лице. Переходы: склейка или растворение 0,25 с на вставку
(xfade без сдвига звука: у кадра перед растворением — «хвост» своего же шаблона).

Как собирается: каждый кадр-сегмент — своим ffmpeg (вход: кусок записи, вставка, плашки PNG, ASS сегмента), склейка
сегментов — группами по растворениям (xfade), группы — без пережатия (concat), звук — запись целиком + звук вставок
на −22 дБ, громкость −14 LUFS (два прохода loudnorm, пик ≤ −1,5 dBTP). Модуль без FastAPI: его зовёт app.py (/vertical/*),
тесты и макеты — напрямую.
"""
import contextlib
import copy
import hashlib
import json
import math
import os
import re
import subprocess
import textwrap
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, 'vertical_assets')
WIDE = __name__.endswith('_wide')     # 02.01 (задача 102, «Автоматизация»): тот же движок для ролика 16:9 — второй экземпляр модуля, его поднимает wide()
W, H, FPS = (1920, 1080, 30) if WIDE else (1080, 1920, 30)
PROXY_W, PROXY_H = (2560, 1440) if WIDE else (1440, 2560)
LAYOUTS = ('host', 'close', 'split', 'window', 'voice', 'card')
HOST_SEEN = ('host', 'close', 'split', 'window')      # шаблоны, где лицо ведущего в кадре (card — если у неё окно)
VENC = ['-c:v', 'libx264', '-preset', os.environ.get('VERTICAL_PRESET', 'veryfast'), '-crf', os.environ.get('VERTICAL_CRF', '20'),
        '-pix_fmt', 'yuv420p', '-profile:v', 'high', '-g', '60', '-r', str(FPS)]
# Промежуточные файлы (копия записи, склейка ведущего, кадры под растворение и «Перелёт») соберут ещё раз: важны скорость и точность, а не размер.
# 28.12 (задача 96): veryfast здесь съедал почти половину сборки короткого, а картинка у ultrafast 15 ближе к записи, чем у veryfast 17.
VMID = ['-c:v', 'libx264', '-preset', os.environ.get('VERTICAL_MID_PRESET', 'ultrafast'), '-crf', os.environ.get('VERTICAL_MID_CRF', '15'), '-pix_fmt', 'yuv420p']
JOBS = max(1, min(3, int(os.environ.get('VERTICAL_JOBS') or (2 if (os.cpu_count() or 2) >= 4 else 1))))      # сколько кадров короткого собирать сразу
FONT_DIRS = [d for d in (os.environ.get('VERTICAL_FONTS', ''), '/usr/share/fonts/truetype/bez', os.path.join(HERE, 'fonts')) if d]
FACE_MODEL = os.path.join(HERE, 'models', 'face_yunet.onnx')
DEFAULT_FACE = {'cx': 0.5, 'ey': 0.34, 'fh': 0.15, 'found': False}   # глаза на трети высоты, лицо ~15 % кадра (iPhone, 1–1,5 м)
SR = 48000
HOP_CACHE = None      # общий кэш «Перелёта» (app.cache_dir): переходы нарисованы ещё до записи — здесь берутся готовыми
EARS = None           # app: () → папка состояния с моделью GigaAM или '' (нет распознавателя, мало памяти) — слушать готовую дорожку
LOOK = os.environ.get('FINAL_LOOK', '1') != '0'      # 28.12 (задача 96): готовый ролик — глазами и ушами (lips.py)


class VerticalError(RuntimeError):
    pass


def wide():
    """Этот же модуль, но с кадром 1920×1080 (горизонтальные ролики «Автоматизации»). Новости его не зовут."""
    import importlib.util
    import sys
    name = 'vertical_wide'
    if name not in sys.modules:
        sp = importlib.util.spec_from_file_location(name, os.path.abspath(__file__))
        m = importlib.util.module_from_spec(sp)
        sys.modules[name] = m
        sp.loader.exec_module(m)
    return sys.modules[name]


# ---------- пресет ----------
def default_preset() -> dict:
    with open(os.path.join(ASSETS, 'preset_news916.json'), encoding='utf-8') as f:
        return json.load(f)


def _merge(base, over):
    if not isinstance(base, dict) or not isinstance(over, dict):
        return copy.deepcopy(over)
    out = copy.deepcopy(base)
    for k, v in over.items():
        out[k] = _merge(base.get(k), v) if isinstance(v, dict) and isinstance(base.get(k), dict) else copy.deepcopy(v)
    return out


def load_preset(p=None) -> dict:
    """Пресет из Студии поверх пресета по умолчанию: чего нет в присланном — берём из файла (старая версия пресета не ломает монтаж)."""
    return _merge(default_preset(), p or {})


# ---------- ffmpeg ----------
def sh(cmd, timeout=1800):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if r.returncode:
        raise VerticalError('ffmpeg: ' + (r.stderr or r.stdout or '')[-1500:])
    return r


def probe(path, pre=()) -> dict:
    """pre — параметры перед входом (ссылка на Диск — с заголовком)."""
    r = sh(['ffprobe', '-v', 'error', *pre, '-show_entries', 'format=duration:stream=index,codec_type,width,height,r_frame_rate,color_transfer:stream_tags=rotate:stream_side_data=rotation',
            '-of', 'json', path], timeout=120)
    js = json.loads(r.stdout or '{}')
    try:
        dur = float((js.get('format') or {}).get('duration') or 0)
    except ValueError:   # картинка: длины нет
        dur = 0.0
    out = {'duration': dur, 'audio': False, 'video': False}
    for s in js.get('streams') or []:
        if s.get('codec_type') == 'video' and not out['video']:
            w, h = int(s.get('width') or 0), int(s.get('height') or 0)
            rot = 0
            try:
                rot = int(float((s.get('tags') or {}).get('rotate') or 0))
            except ValueError:
                pass
            for sd in s.get('side_data_list') or []:
                if 'rotation' in sd:
                    rot = int(float(sd['rotation']))
            if abs(rot) % 180 == 90:
                w, h = h, w
            num, _, den = str(s.get('r_frame_rate') or '30/1').partition('/')
            out.update(video=True, w=w, h=h, fps=(float(num) / float(den or 1)) if float(den or 1) else 30.0,
                       hdr=str(s.get('color_transfer') or '') in ('arib-std-b67', 'smpte2084'))
        elif s.get('codec_type') == 'audio':
            out['audio'] = True
    return out


def grid(t):
    return frames(t) / FPS


def frames(t):
    """Ближайший кадр; ровно посередине — всегда вверх (как app.grid)."""
    return int((float(t) * FPS + 0.500001) // 1)


def sel_expr(ranges):
    """Какие кадры оставить: с frames(a) по frames(b) − 1. Границы — на полкадра раньше (24.12, задача 82): время ровно на кадре после округления
    до 4 знаков то теряло кадр, то прибавляло — на 28 кусках ролик ушёл от плана на 0,97 с, а с ним субтитры и вставки. Звук режется
    порциями в один кадр (asetnsamples=1600) по тем же границам, поэтому не расходится с картинкой."""
    return '+'.join('gte(t,%.4f)*lt(t,%.4f)' % ((frames(a) - 0.5) / FPS, (frames(b) - 0.5) / FPS) for a, b in ranges if frames(b) > frames(a))


def cut_bounds(keep):
    """Стыки кусков в новом времени — там мягкая склейка звука (как у длинных: app.cut_bounds)."""
    out, t, prev = [], 0, None
    for a, b in keep:
        n = frames(grid(b)) - frames(grid(a))
        if n <= 0:
            continue
        if prev is not None and abs(grid(a) - prev) > 1e-6:
            out.append(t / float(FPS))
        t += n
        prev = grid(b)
    return out


def soft_cut_chain(bounds, s=0.015):
    bs = [b for b in bounds if b > s]
    if not bs:
        return ''
    return "asetnsamples=n=48:p=0,volume=volume='%s':eval=frame," % '*'.join('min(1,abs(t-%.4f)/%.3f)' % (b, s) for b in bs)


# 28.12 (задача 96): раньше запись сначала склеивали в один ролик ведущего (host_cut.mkv, 1440×2560) — почти половина сборки и лишнее сжатие.
# Теперь склеивается только звук, а кадры каждый план берёт прямо из лёгкой копии — те же самые, по той же сетке. VERTICAL_DIRECT=0 — как раньше.
DIRECT = os.environ.get('VERTICAL_DIRECT', '1') != '0'


def host_map(keep):
    """Склейка → копия записи: [(кадр склейки, кадр копии, сколько кадров)] — ровно те кадры, что оставляет cut()."""
    out, at = [], 0
    for a, b in keep:
        n = frames(b) - frames(a)
        if n > 0:
            out.append((at, frames(a), n))
            at += n
    return out


def host_pieces(hmap, f0, n):
    """Кадры склейки f0…f0+n−1 → куски копии [(кадр копии, сколько)]; дальше конца записи — ничего."""
    out = []
    for at, src, m in hmap:
        a, b = max(f0, at), min(f0 + n, at + m)
        if b > a:
            if out and out[-1][0] + out[-1][1] == src + a - at:      # соседние куски без вырезки — один вход
                out[-1] = (out[-1][0], out[-1][1] + b - a)
            else:
                out.append((src + a - at, b - a))
    return out


def video_frames(path):
    """Сколько кадров в картинке (по длине дорожки видео, а не файла: звук бывает длиннее)."""
    r = sh(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=nb_frames,duration', '-of', 'json', path], timeout=120)
    st = (json.loads(r.stdout or '{}').get('streams') or [{}])[0]
    try:
        return int(st.get('nb_frames') or 0) or int(float(st.get('duration') or 0) * FPS + .5)
    except ValueError:
        return int(float(st.get('duration') or 0) * FPS + .5)


# ---------- подготовка записи ----------
def audio_map(path, pre=()) -> list:
    """Какую звуковую дорожку брать: ['-map', '0:N'] первой, которую ffmpeg умеет читать; звука нет — []. 24.12 (задача 83, стенд):
    iPhone 16 и новее со «Пространственным аудио» пишет две — обычную AAC и apac, которую ffmpeg не читает («no decoder found for: none»):
    «-map 0:a» на таком файле падает. Порядок дорожек у телефонов разный, поэтому смотрим на формат, а не на номер.
    Звук в файле начинается позже видео или прерывается — на этом месте тишина (aresample first_pts): дальше монтаж считает его от нуля, и без
    неё голос уезжал от губ ровно на эту пустоту, а слова расшифровки — от голоса."""
    r = sh(['ffprobe', '-v', 'error', *pre, '-select_streams', 'a', '-show_entries', 'stream=index,codec_name,channels:stream_disposition=default', '-of', 'json', path], timeout=120)
    st = [x for x in json.loads(r.stdout or '{}').get('streams') or [] if str(x.get('codec_name') or 'unknown') not in ('unknown', 'none') and int(x.get('channels') or 0) > 0]
    st.sort(key=lambda x: (-int((x.get('disposition') or {}).get('default') or 0), int(x['index'])))
    return ['-map', '0:%d' % int(st[0]['index']), '-af', 'aresample=async=1:first_pts=0'] if st else []


def spare_frames(inp, fps, dur):
    """60 кадров/с, а ролику нужно 30: у телефона каждый второй кадр обычно ни одному соседу не нужен (не опорный), и декодер может его не
    распаковывать — это до трети времени копии (28.12, задача 96). Верим не слову, а пробе: в трёх местах записи по секунде без
    таких кадров — и между оставшимися нигде нет дырки больше 1/30. inp — вход ffmpeg. Вернёт ['-skip_frame', 'noref'] или []."""
    if not fps or fps < 45 or not dur:
        return []
    skip, left, need = ['-skip_frame', 'noref'], 0, 0
    try:
        for at in sorted({0.0, round(max(0.0, dur * .5 - 1), 2), round(max(0.0, dur - 4), 2)}):
            r = subprocess.run(['ffmpeg', '-v', 'error', *skip, '-ss', '%.2f' % at, *inp, '-map', '0:v:0', '-t', '1', '-an', '-fps_mode', 'passthrough', '-f', 'framecrc', '-'],
                               capture_output=True, text=True, timeout=120)
            tb = re.search(r'#tb 0: (\d+)/(\d+)', r.stdout or '')
            ts = sorted(int(x.split(',')[2]) for x in (r.stdout or '').splitlines() if x.startswith('0,'))
            span = min(1.0, max(0.0, dur - at))
            if r.returncode or not tb or len(ts) < 10:
                return []
            k = int(tb.group(1)) / float(tb.group(2))
            if max((b - a) * k for a, b in zip(ts, ts[1:])) > 1.0 / FPS + .004 or (ts[-1] - ts[0]) * k < span - .15:
                return []
            left, need = left + len(ts), need + span * fps
    except Exception:  # noqa — не проверилось: распаковываем всё, как раньше
        return []
    return skip if left < .75 * need else []      # пропускать почти нечего — и не начинаем


def proxy_cmd(inp, info, amap, out, vf_pre='', box=None, skip=()):
    """Команда лёгкой копии 1440×2560. Частота — раньше размера: у записи 60 кадров/с уменьшались и те кадры, которые тут же выбрасывались."""
    pre = (vf_pre.rstrip(',') + ',') if vf_pre else ''
    if box:
        pre = f"crop={box['w']}:{box['h']}:{box['x']}:0,{pre}"      # сначала вырезать: перевод HDR считает втрое меньше точек
    head, fps = ['ffmpeg', '-y', '-v', 'error', *skip, *inp], f'fps={FPS}:start_time=0'
    if box or info['w'] * H == info['h'] * W or abs(info['w'] / max(1, info['h']) - W / H) < 0.01:
        cmd = head + ['-vf', f'{fps},{pre}scale={PROXY_W}:{PROXY_H}:flags=bicubic,setsar=1', '-map', '0:v:0'] + amap
    else:
        bw, bh = (640, 360) if WIDE else (360, 640)
        fc = (f'[0:v]{fps},{pre}split=2[a][b];[a]scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh},boxblur=12:2,scale={PROXY_W}:{PROXY_H}[bg];'
              f'[b]scale={PROXY_W}:{PROXY_H}:force_original_aspect_ratio=decrease[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1[v]')
        cmd = head + ['-filter_complex', fc, '-map', '[v]'] + amap
    return cmd + VMID + ['-g', '30', '-c:a', 'aac', '-b:a', '192k', '-ar', str(SR), '-movflags', '+faststart', out]


def prepare(src, work, vf_pre='', made=None):
    """Запись 4K → лёгкая копия 1440×2560 30 к/с (дальше всё с неё), звук 48 кГц. vf_pre — перевод HDR в SDR (app.sdr_chain).
    Телефон лежал набок (24.12, задача 83) — вырезаем кадр 9:16 вокруг лица: ведущий на весь экран, как при обычной съёмке.
    Лицо не нашлось или кадр другой формы — вписываем по высоте на размытом фоне (ролик всё равно соберётся).
    made — копия уже сделана, пока запись качалась (app.do_vertical_fetch): проверяем длину и ищем лицо."""
    os.makedirs(work, exist_ok=True)
    info = probe(src)
    if not info.get('video'):
        raise VerticalError('в записи нет видео')
    out = os.path.join(work, 'proxy.mp4')
    if made and os.path.isfile(made):
        try:
            if abs(probe(made)['duration'] - info['duration']) < 1.0:
                os.replace(made, out)
                return {'proxy': out, 'source': info, 'face': detect_face(out), 'copy': 'во время скачивания'}
        except Exception as e:  # noqa — готовая копия не читается: делаем из скачанного файла
            print('копия, сделанная во время скачивания, не подошла:', str(e)[:200], flush=True)
    box = turned_box(src, info)
    if box:
        info = dict(info, crop=box)
    skip = spare_frames(['-i', src], info.get('fps'), info.get('duration'))
    cmd = proxy_cmd(['-i', src], info, audio_map(src), out, vf_pre, box, skip)
    try:
        sh(cmd, timeout=7200)
    except VerticalError:
        if not skip:
            raise
        sh(proxy_cmd(['-i', src], info, audio_map(src), out, vf_pre, box), timeout=7200)
    return {'proxy': out, 'source': info, 'face': detect_face(out), 'skip': bool(skip)}


def turned_box(src, info):
    """Запись шире 9:16 — окно 9:16 во всю высоту, лицо по центру: {w, h, x}. Не шире или лица нет — None (прежний вид: размытый фон)."""
    w, h = int(info.get('w') or 0), int(info.get('h') or 0)
    cw = int(h * W / H / 2) * 2
    if not h or w / h < W / H + 0.01 or cw < 2:
        return None
    try:
        f = detect_face(src, size=(960, max(2, int(960 * h / w / 2) * 2)))
    except Exception:  # noqa — поиск лица не должен останавливать монтаж
        f = None
    if not f:
        return None
    return {'w': cw, 'h': h, 'x': int(min(max(0, f['cx'] * w - cw / 2), w - cw) / 2) * 2}


def detect_face(path, n=7, size=(960, 540) if WIDE else (540, 960)):
    """Где лицо ведущего на записи: медиана по n кадрам (YuNet, OpenCV). Нет OpenCV или лица — None (кадр по умолчанию)."""
    try:
        import cv2
        import numpy as np
    except Exception:  # noqa
        return None
    if not os.path.exists(FACE_MODEL):
        return None
    dur = probe(path)['duration'] or 1
    found = []
    for i in range(n):
        t = dur * (i + 0.5) / n
        r = subprocess.run(['ffmpeg', '-v', 'error', '-ss', '%.2f' % t, '-i', path, '-frames:v', '1', '-vf', 'scale=%d:%d' % size, '-f', 'image2pipe',
                            '-vcodec', 'png', '-'], capture_output=True, timeout=60)
        if r.returncode or not r.stdout:
            continue
        im = cv2.imdecode(np.frombuffer(r.stdout, np.uint8), cv2.IMREAD_COLOR)
        if im is None:
            continue
        h, w = im.shape[:2]
        det = cv2.FaceDetectorYN.create(FACE_MODEL, '', (w, h), 0.7)
        ok, faces = det.detect(im)
        if faces is None or not len(faces):
            continue
        f = max(faces, key=lambda x: x[2] * x[3])
        x, y, fw, fh = [float(v) for v in f[:4]]
        ey = (float(f[5]) + float(f[7])) / 2   # глаза: точки 4–7 (правый и левый глаз)
        found.append((((x + fw / 2) / w), ey / h, fh / h, fw / w))
    if not found:
        return None
    med = lambda k: sorted(v[k] for v in found)[len(found) // 2]  # noqa: E731
    return {'cx': med(0), 'ey': med(1), 'fh': med(2), 'fw': med(3), 'found': True, 'frames': len(found)}


def faces_by_key(path, w=960, h=540):
    """Лицо на каждом опорном кадре ролика: [(секунда, левый край, правый край, глаза, высота, ширина)] — доли кадра. Читаются только опорные кадры — это быстро."""
    import cv2
    import numpy as np
    k = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-skip_frame', 'nokey', '-show_entries', 'frame=pts_time', '-of', 'csv=p=0', path], capture_output=True, text=True, timeout=120)
    ts = [float(x.strip(', ')) for x in k.stdout.split() if x.strip(', ')]
    r = subprocess.run(['ffmpeg', '-v', 'error', '-skip_frame', 'nokey', '-i', path, '-fps_mode', 'passthrough', '-vf', 'scale=%d:%d' % (w, h), '-an', '-f', 'rawvideo', '-pix_fmt', 'bgr24', 'pipe:1'],
                       capture_output=True, timeout=300)
    n = min(len(ts), len(r.stdout) // (w * h * 3))
    det, out = cv2.FaceDetectorYN.create(FACE_MODEL, '', (w, h), 0.7), []
    for i in range(n):
        _, F = det.detect(np.frombuffer(r.stdout, np.uint8, w * h * 3, i * w * h * 3).reshape(h, w, 3))
        if F is None or not len(F):
            continue
        f = max(F, key=lambda x: x[2] * x[3])
        x, y, fw, fh = [float(v) for v in f[:4]]
        out.append((ts[i], x / w, (x + fw) / w, (float(f[5]) + float(f[7])) / 2 / h, fh / h, fw / w))
    return out


def seg_faces(segs, path, face, layouts, size):
    """Шортс из записи 16:9: кадр 9:16 стоял по одному положению лица на всю запись, и лицо резалось, когда ведущий наклонялся к камере или вбок (28.12, проба на
    выпуске 25.12). Смотрим каждый план: лицо не влезает с запасом — кадр этого плана ставим по лицу. Влезает — ничего не меняем. Меняет segs (face), → сколько планов."""
    if not face or not os.path.exists(FACE_MODEL):
        return 0
    F, n, EDGE = faces_by_key(path), 0, .03

    def lost(v, G):      # насколько лицо вылезает за край кадра, в долях ширины ролика
        return max(max(v['x'] + EDGE * W - g[1] * v['w'], g[2] * v['w'] - (v['x'] + (1 - EDGE) * W), 0) for g in G) / W
    for s in segs:
        if s['layout'] not in ('host', 'close', 'split'):
            continue
        G = [g for g in F if float(s['t0']) - .05 <= g[0] < float(s['t1']) - .05]
        if not G:
            continue
        lay = layouts[s['layout']]

        def view(f):
            if s['layout'] == 'split':
                ic = lay.get('insert') or {}
                return split_view(f, (lay.get('host') or {}).get('face_y') or [990, 1240], int(ic.get('y', 300)) + int(ic.get('h', 608)), *size)
            return host_view(f, lay.get('zoom', 1.0), lay.get('eye_y', 700), *size)
        med = lambda k: sorted(g[k] for g in G)[len(G) // 2]  # noqa: E731
        was = lost(view(face), G)
        if was <= 0:
            continue
        lo, hi = min(g[1] for g in G), max(g[2] for g in G)
        for cx in ((lo + hi) / 2, (med(1) + med(2)) / 2):      # все движения плана в кадре; не влезают — по середине
            f = dict(face, cx=cx, ey=med(3), fh=med(4), fw=med(5))
            if lost(view(f), G) < was - .005:
                s['face'], n = f, n + 1
                break
    return n


def face_or_default(face):
    f = dict(DEFAULT_FACE)
    if isinstance(face, dict):
        f.update({k: float(v) for k, v in face.items() if k in ('cx', 'ey', 'fh', 'fw') and v is not None})
        f['found'] = bool(face.get('found', True))
    return f


def cut(proxy, keep, out):
    """Куски записи → один непрерывный ролик ведущего (видео + звук), мягкие склейки звука. out — .wav: только звук (кадры — host_map)."""
    expr = sel_expr(keep)
    if not expr:
        raise VerticalError('план: в keep нет ни одного куска')
    info = probe(proxy)
    bounds, only = cut_bounds(keep), out.endswith('.wav')
    cmd = ['ffmpeg', '-y', '-v', 'error', '-i', proxy]
    if not only:
        cmd += ['-vf', f"select='{expr}',setpts=N/{FPS}/TB"]
    if info.get('audio'):
        cmd += ['-af', f"aresample={SR},asetnsamples=n=1600:p=0,aselect='{expr}',asetpts=N/SR/TB,{soft_cut_chain(bounds)}aresample={SR}",
                '-c:a', 'pcm_s16le']
    elif only:
        raise VerticalError('в записи нет звука')
    else:
        cmd += ['-an']
    sh(cmd + (['-vn', out] if only else VMID + ['-g', '15', '-f', 'matroska', out]), timeout=7200)
    return out


# ---------- геометрия ведущего ----------
def host_view(face, zoom, eye_y, sw=PROXY_W, shh=PROXY_H):
    """Ведущий во весь экран: масштаб (ширина ролика × zoom), сдвиг так, чтобы лицо по центру, глаза на высоте eye_y."""
    f = face_or_default(face)
    zoom = max(1.0, float(zoom or 1))
    s = max(W / float(sw), H / float(shh)) * zoom      # широкий кадр (шортс из длинного) заполняет экран по высоте
    vw, vh = int(round(sw * s / 2) * 2), int(round(shh * s / 2) * 2)
    x = min(max(0, f['cx'] * vw - W / 2), vw - W)
    y = min(max(0, f['ey'] * vh - float(eye_y)), max(0, vh - H))
    return {'w': vw, 'h': vh, 'x': int(x), 'y': int(y)}


def split_view(face, face_y, top, sw=PROXY_W, shh=PROXY_H):
    """Сплит: ведущий под вставкой, лицо в полосе face_y (верх, низ). Ширина не меньше ширины ролика — без полей по бокам.
    Возвращает масштаб кадра и где его верх (oy, может быть > top) — показываем только полосу ниже вставки."""
    f = face_or_default(face)
    y0, y1 = float(face_y[0]), float(face_y[1])
    fm = f['ey'] + 0.08 * f['fh']
    low = min((H - (y0 + y1) / 2) / max(.2, 1 - fm), 400 / f['fh'])     # лицо низко в кадре: чуть крупнее, иначе под лицом не хватит картинки и оно уедет под субтитры
    s = max(W / float(sw), (y1 - y0) / (f['fh'] * shh), (H - int(top)) / float(shh), low / float(shh))
    vw, vh = int(round(sw * s / 2) * 2), int(round(shh * s / 2) * 2)
    # лицо — серединой в полосу face_y: если оно больше полосы (камера ближе 1 м), выходит поровну вверх и вниз
    face_mid = (f['ey'] + 0.08 * f['fh']) * vh          # середина лица ≈ чуть ниже глаз
    oy = (y0 + y1) / 2 - face_mid
    x = min(max(0, f['cx'] * vw - W / 2), vw - W)
    crop_y = int(max(0, top - oy))                     # с какой строки кадра начинается видимая полоса
    band = H - int(top)
    if crop_y + band > vh:                             # кадр кончился раньше низа экрана — поднимаем
        crop_y = max(0, vh - band)
    return {'w': vw, 'h': vh, 'x': int(x), 'crop_y': crop_y, 'band': band, 'top': int(top)}


def window_crop(face, sw=PROXY_W, shh=PROXY_H):
    """Квадрат вокруг лица для круглого окна: сторона ≈ 2,3 высоты лица, центр чуть ниже глаз (виден подбородок)."""
    f = face_or_default(face)
    side = int(min(sw, shh, max(240, 2.3 * f['fh'] * shh)) // 2 * 2)
    cx, cy = f['cx'] * sw, (f['ey'] + 0.18 * f['fh']) * shh
    x = int(min(max(0, cx - side / 2), sw - side))
    y = int(min(max(0, cy - side / 2), shh - side))
    return {'x': x, 'y': y, 'side': side}


# ---------- шрифты и графика (Pillow) ----------
def font_file(kind='bold'):
    names = {'bold': ('Montserrat-ExtraBold.ttf',), 'semi': ('Montserrat[wght].ttf',), 'cond': ('FiraSansExtraCondensed-ExtraBold.ttf',),
             'black': ('FiraSansExtraCondensed-Black.ttf', 'FiraSansExtraCondensed-ExtraBold.ttf')}[kind]   # black — обложка (как у длинных)
    for d in FONT_DIRS:
        for n in names:
            p = os.path.join(d, n)
            if os.path.exists(p):
                return p
    for p in ('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',):
        if os.path.exists(p):
            return p
    raise VerticalError('нет шрифта Montserrat')


def pil_font(size, kind='bold'):
    from PIL import ImageFont
    f = ImageFont.truetype(font_file(kind), int(size))
    if kind == 'semi':
        try:
            f.set_variation_by_axes([650])
        except Exception:  # noqa
            pass
    return f


def hx(c, default='#E53935'):
    c = str(c or '').strip()
    c = c if re.fullmatch(r'#[0-9a-fA-F]{6}', c) else default
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


def _canvas(w, h, ss=2):
    from PIL import Image
    return Image.new('RGBA', (w * ss, h * ss), (0, 0, 0, 0))


def _down(im, w, h):
    from PIL import Image
    return im.resize((w, h), Image.LANCZOS)


TAIL_W = {'и', 'в', 'во', 'на', 'с', 'со', 'к', 'о', 'об', 'у', 'из', 'за', 'для', 'без', 'по', 'от', 'до', 'не', 'а', 'но', 'через', 'при', 'под', 'над', 'про'}


def _pieces(word, font, max_w, draw):
    """Слово шире строки — по дефису («Днепропетровско-» / «Запорожское»), нет дефиса — по буквам с переносом."""
    if draw.textlength(word, font=font) <= max_w:
        return [word]
    if '-' in word[1:-1]:
        i = word.index('-', 1) + 1
        return _pieces(word[:i], font, max_w, draw) + _pieces(word[i:], font, max_w, draw)
    i = len(word) - 1
    while i > 3 and draw.textlength(word[:i] + '-', font=font) > max_w:
        i -= 1
    return [word[:i] + '-'] + _pieces(word[i:], font, max_w, draw) if 3 < i < len(word) - 1 else [word]


def _wrap(text, font, max_w, draw, max_lines=3):
    words, lines, cur = [p_ for w_ in str(text or '').split() for p_ in _pieces(w_, font, max_w, draw)], [], ''
    for wd in words:
        t = (cur + ' ' + wd).strip()
        if draw.textlength(t, font=font) <= max_w or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = wd
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        while last and draw.textlength(last + '…', font=font) > max_w:   # 24.12: по словам, а не «войска через Европу з…»
            last = last.rsplit(' ', 1)[0] if ' ' in last else last[:-1]
        while ' ' in last and last.rsplit(' ', 1)[1].lower().strip('«(—–-,') in TAIL_W | {''}:   # «…, Тернополь без…» → «…, Тернополь…»
            last = last.rsplit(' ', 1)[0]
        lines[-1] = last.rstrip(' ,;:—–-') + '…'
    return lines


def _fit(text, sizes, max_w, draw, max_lines, ss=2):
    """Самый крупный размер, при котором текст влезает целиком: (шрифт, размер, строки). Не влезает и мелкий — мелкий, с обрезкой по словам."""
    for size in sizes:
        f = pil_font(size * ss, 'bold')
        if any(draw.textlength(x, font=f) > max_w * ss for w_ in str(text or '').split() for x in re.split(r'(?<=-)', w_)):
            continue                      # слово не влезает даже по дефису — мельче
        lines = _wrap(text, f, max_w * ss, draw, 99)
        if len(lines) <= max_lines:
            return f, size, lines
    return f, size, _wrap(text, f, max_w * ss, draw, max_lines)


def chip_png(path, preset, counter=''):
    """Значок справа сверху: точка цвета канала, «БЕЗ СКАЗОК», счётчик сюжета «2/5»."""
    from PIL import ImageDraw
    st = preset.get('style') or {}
    ss, h = 2, 58
    f = pil_font(26 * ss, 'bold')
    logo = str(st.get('logo') or 'БЕЗ СКАЗОК') if (preset.get('plates') or {}).get('logo', True) else ''
    probe_im = _canvas(10, 10, ss)
    dr = ImageDraw.Draw(probe_im)
    tw = dr.textlength(logo, font=f) / ss if logo else 0
    cw = dr.textlength(counter, font=f) / ss if counter else 0
    w = int(18 + 14 + 12 + tw + (18 + cw if counter else 0) + 22)
    im = _canvas(w, h, ss)
    dr = ImageDraw.Draw(im)
    dr.rounded_rectangle((0, 0, w * ss - 1, h * ss - 1), radius=h * ss // 2, fill=(17, 17, 17, 214))
    ac = hx(st.get('accent'))
    dr.ellipse((18 * ss, (h // 2 - 7) * ss, 32 * ss, (h // 2 + 7) * ss), fill=ac + (255,))
    x = 44
    if logo:
        dr.text((x * ss, h * ss // 2), logo, font=f, fill=(255, 255, 255, 255), anchor='lm')
        x += tw + 18
    if counter:
        dr.text((x * ss, h * ss // 2), counter, font=f, fill=hx(st.get('hilite'), '#FFC83D') + (255,), anchor='lm')
    _down(im, w, h).save(path)
    return w, h


PLATE_STYLES = ('dark', 'red', 'white')   # (19.12, Алекс: «вставки разных цветов, как у BBC») — dark как было; red — белый текст на красных
# лентах и белая метка «2/5 | место или дата»; white — белая коробка с чёрным текстом и красной тенью; rotate — по дням для теста
CARD_THEMES = ('dark', 'mix', 'red', 'white')   # mix: цифра — красная, цитата — белая, остальное — тёмная
INTRO_VARIANTS = ('photo', 'brand')           # заставка-обложка: фото сюжета на весь экран / фирменный фон без фото


def side_x(preset, old=40):
    """Поле с боков: на телефонах 19,5:9 (iPhone) Shorts, Reels и Facebook обрезают ролик по ~54 px с каждого края (скрины Алекса 19.12).
    В пресете v3 — safe.side = 70; без него — старые места (old)."""
    v = (preset.get('safe') or {}).get('side')
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else old


def _day_index(plan):
    import datetime
    d = str(plan.get('day') or '')
    try:
        return datetime.date.fromisoformat(d[:10]).toordinal()
    except Exception:  # noqa
        try:
            from zoneinfo import ZoneInfo
            return datetime.datetime.now(ZoneInfo('Europe/Sofia')).date().toordinal()
        except Exception:  # noqa
            return datetime.date.today().toordinal()


def look(plan, preset):
    """Внешний вид ролика: стиль плашек, тема карточек, вариант заставки. «rotate» в пресете — по дням по кругу (тест: какой
    вид собирает больше реакций и досмотра); plan.look — явный выбор (стол, проверка). Записывается в итог монтажа."""
    want = plan.get('look') or {}
    pl = preset.get('plates') or {}
    it = preset.get('intro') or {}
    cd = preset.get('cards') or {}
    di = _day_index(plan)

    def pick(v, allowed, rot, default):
        if v == 'rotate':
            r = [x for x in (rot or allowed) if x in allowed] or list(allowed)
            return r[di % len(r)]
        return v if v in allowed else default
    return {'plates': pick(want.get('plates') or pl.get('style'), PLATE_STYLES, pl.get('rotate'), 'dark'),
            'cards': pick(want.get('cards') or cd.get('theme'), CARD_THEMES, cd.get('rotate'), 'dark'),
            'intro': pick(want.get('intro') or it.get('variant'), INTRO_VARIANTS, it.get('rotate'), 'photo')}


def plate_png_alt(path, preset, n, total, title, style, label='', width=None, max_lines=2):
    """Плашка сюжета red / white (19.12). red — метка «2/5 | Херсон» белым с чёрным текстом, под ней строки заголовка — каждая
    на своей красной ленте, белым; white — белая коробка с чёрным текстом и красной тенью со сдвигом, метка — красная."""
    from PIL import ImageDraw
    st = preset.get('style') or {}
    ac = hx(st.get('accent'))
    sx = side_x(preset)
    maxw = int(width or W - 2 * sx - 20)
    ss = 2
    probe_ = ImageDraw.Draw(_canvas(10, 10, ss))
    num = f'{n}/{total}' if total else str(n)
    lab = num + (f'  |  {label}' if label else '')
    for size in (34, 30, 26):                                    # метка с длинным местом — мельче; не влезла и так — только номер
        fl = pil_font(size * ss, 'bold')
        lw = int(probe_.textlength(lab, font=fl) / ss) + 32
        if lw <= maxw:
            break
    else:
        lab, fl = num, pil_font(34 * ss, 'bold')
        lw = int(probe_.textlength(lab, font=fl) / ss) + 32
    lh = 54
    text = str(title or '').strip()
    if style == 'white':
        text = text.upper()
    big = 64 if style == 'red' else 58                           # крупно, как у BBC: читается на телефоне с первого взгляда
    ft, size, lines = _fit(text, (50, 46, 42, 38, 34) if width else (big, big - 6, big - 12, 44), maxw - (60 if style == 'red' else 70), probe_, max_lines)
    lines = lines or ['']
    tws = [int(probe_.textlength(ln, font=ft) / ss) for ln in lines]
    th = int(round((84 if style == 'red' else 78) * size / big))
    if style == 'red':
        w = max(lw, max(tws) + 44)
        h = lh + 10 + th * len(lines) + 6 * (len(lines) - 1)
        im = _canvas(w, h, ss)
        dr = ImageDraw.Draw(im)
        dr.rectangle((0, 0, lw * ss, lh * ss), fill=(255, 255, 255, 255))
        dr.text((16 * ss, lh * ss // 2), lab, font=fl, fill=(17, 17, 17, 255), anchor='lm')
        y = lh + 10
        for ln, tw_ in zip(lines, tws):
            dr.rectangle((0, y * ss, (tw_ + 44) * ss, (y + th) * ss), fill=ac + (255,))
            dr.text((22 * ss, (y + th / 2) * ss), ln, font=ft, fill=(255, 255, 255, 255), anchor='lm')
            y += th + 6
    else:   # white
        off = 12
        bw = max(tws) + 56
        bh = th * len(lines) + 24
        w = max(lw, bw + off)
        h = lh + bh + off
        im = _canvas(w, h, ss)
        dr = ImageDraw.Draw(im)
        dr.rectangle((0, 0, lw * ss, lh * ss), fill=ac + (255,))
        dr.text((16 * ss, lh * ss // 2), lab, font=fl, fill=(255, 255, 255, 255), anchor='lm')
        dr.rectangle((off * ss, (lh + off) * ss, (bw + off) * ss, (lh + bh + off) * ss), fill=ac + (255,))
        dr.rectangle((0, lh * ss, bw * ss, (lh + bh) * ss), fill=(255, 255, 255, 255))
        y = lh + 12
        for ln in lines:
            dr.text((28 * ss, (y + th / 2) * ss), ln, font=ft, fill=(17, 17, 17, 255), anchor='lm')
            y += th
    _down(im, w, h).save(path)
    return w, h


def plate_png(path, preset, n, total, title, style='dark', label='', width=None, max_lines=2):
    """Плашка-заголовок сюжета (2–3 с в начале сюжета): номер «2/5» цветом канала и заголовок до двух строк. width — узкая (рядом с окном
    ведущего, 24.12): заголовок мельче и до max_lines строк."""
    from PIL import ImageDraw
    if style in ('red', 'white'):
        return plate_png_alt(path, preset, n, total, title, style, label, width, max_lines)
    st = preset.get('style') or {}
    ss, w = 2, int(width or W - 2 * side_x(preset))
    f_n = pil_font(40 * ss, 'bold')
    dr = ImageDraw.Draw(_canvas(10, 10, ss))
    num = f'{n}/{total}' if total else str(n)
    nw = int(dr.textlength(num, font=f_n) / ss) + 40
    f_t, size, lines = _fit(str(title or '').upper(), (42, 38, 34, 30) if width else (50, 46, 42, 38), w - nw - 60, dr, max_lines)
    lh = int(round(60 * size / 50))
    h = max(96, 34 + lh * len(lines))
    im = _canvas(w, h, ss)
    dr = ImageDraw.Draw(im)
    dr.rounded_rectangle((0, 0, w * ss - 1, h * ss - 1), radius=22 * ss, fill=(14, 14, 14, 226))
    ac = hx(st.get('accent'))
    dr.rounded_rectangle((16 * ss, 16 * ss, (16 + nw) * ss, (h - 16) * ss), radius=16 * ss, fill=ac + (255,))
    dr.text(((16 + nw / 2) * ss, h * ss // 2), num, font=f_n, fill=(255, 255, 255, 255), anchor='mm')
    y = (h - lh * len(lines)) / 2 + lh / 2
    for ln in lines:
        dr.text(((16 + nw + 24) * ss, int(y * ss)), ln, font=f_t, fill=(255, 255, 255, 255), anchor='lm')
        y += lh
    _down(im, w, h).save(path)
    return w, h


# ---------- заставка коротких (19.12, fx_v_intro; стиль — preset.intro.style) ----------
# overlay — «плашка дня» поверх крючка: ведущий уже говорит, ролик не длиннее (въезд слева 0,3 с, держится ~2 с, растворение);
# stamp — «штамп дня» 0,8 с до первого кадра: тёмный экран, «ГЛАВНОЕ ЗА ДЕНЬ», дата, тихий писк — ролик длиннее на 0,8 с.
INTRO_STYLES = ('overlay', 'stamp', 'cover')
INTRO_DEF = {'style': 'overlay', 'title': 'Главное за день', 'overlay_s': 2.2, 'stamp_s': 0.8, 'cover_s': 1.0}
# cover (Алекс 19.12: «заставка как последние обложки длинных») — первая секунда ролика — обложка 9:16 в стиле обложек длинных:
# фото главного сюжета (нет — кадр ведущего) на весь экран, плашка «БЕЗ СКАЗОК | 19 ДЕКАБРЯ», строка-крючок на красной ленте,
# вторая — белая с обводкой, шрифт Fira Sans Extra Condensed. Первый кадр — он же картинка ролика в Facebook и Instagram.
MONTHS_GEN = ('января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря')


def intro_cfg(plan, preset):
    """Заставка этого ролика или None: переключатель fx_v_intro в плане, стиль и текст — из пресета (preset.intro)."""
    if not (plan.get('flags') or {}).get('fx_v_intro'):
        return None
    c = dict(INTRO_DEF, **{k: v for k, v in (preset.get('intro') or {}).items() if v not in (None, '')})
    if c.get('style') not in INTRO_STYLES:
        return None
    c['date'] = date_text(plan)
    c['variant'] = look(plan, preset)['intro']
    return c


def date_text(plan):
    """«19 декабря»: plan.date или сегодня по Софии."""
    d = plan.get('date')
    if not d:
        import datetime
        try:
            from zoneinfo import ZoneInfo
            now = datetime.datetime.now(ZoneInfo('Europe/Sofia'))
        except Exception:  # noqa
            now = datetime.datetime.now()
        d = f'{now.day} {MONTHS_GEN[now.month - 1]}'
    return str(d)


def intro_png(path, preset, cfg, full=False):
    """overlay — плашка 1000 px поверх кадра (у верхней безопасной линии); full — штамп на весь экран 1080×1920."""
    from PIL import ImageDraw
    st = preset.get('style') or {}
    ac = hx(st.get('accent'))
    logo = str(st.get('logo') or 'БЕЗ СКАЗОК')
    title = str(cfg.get('title') or INTRO_DEF['title']).upper()
    date = str(cfg.get('date') or '').upper()
    ss = 2
    if not full:
        w = W - 2 * side_x(preset)
        f1, f2 = pil_font(58 * ss, 'bold'), pil_font(30 * ss, 'bold')
        dr = ImageDraw.Draw(_canvas(10, 10, ss))
        lines = _wrap(title, f1, (w - 80) * ss, dr, max_lines=2)
        h = 64 * len(lines) + 92
        im = _canvas(w, h, ss)
        dr = ImageDraw.Draw(im)
        dr.rounded_rectangle((0, 0, w * ss - 1, h * ss - 1), radius=24 * ss, fill=(14, 14, 14, 232))
        dr.rounded_rectangle((0, 0, 12 * ss, h * ss - 1), radius=6 * ss, fill=ac + (255,))
        y = 30
        for ln in lines:
            dr.text((44 * ss, int((y + 30) * ss)), ln, font=f1, fill=(255, 255, 255, 255), anchor='lm')
            y += 64
        dr.ellipse((44 * ss, (y + 12) * ss, 60 * ss, (y + 28) * ss), fill=ac + (255,))
        dr.text((72 * ss, int((y + 20) * ss)), (date + '  ·  ' if date else '') + logo, font=f2,
                fill=hx(st.get('hilite'), '#FFC83D') + (255,), anchor='lm')
        _down(im, w, h).save(path)
        return w, h
    from PIL import Image
    im = Image.new('RGBA', (W * ss, H * ss), hx(st.get('bg'), '#111111') + (255,))
    dr = ImageDraw.Draw(im)
    f0, f1, f2 = pil_font(40 * ss, 'bold'), pil_font(128 * ss, 'bold'), pil_font(56 * ss, 'bold')
    dr.ellipse(((W / 2 - 150) * ss, 606 * ss, (W / 2 - 126) * ss, 630 * ss), fill=ac + (255,))
    dr.text(((W / 2 - 110) * ss, 618 * ss), logo, font=f0, fill=(255, 255, 255, 220), anchor='lm')
    lines = _wrap(title, f1, (W - 120) * ss, dr, max_lines=3)
    tw_ = title.split()
    if len(lines) == 2 and len(tw_) >= 2:   # две строки поровнее: «ГЛАВНОЕ / ЗА ДЕНЬ», а не «ГЛАВНОЕ ЗА / ДЕНЬ»
        best = min(((max(dr.textlength(' '.join(tw_[:k]), font=f1), dr.textlength(' '.join(tw_[k:]), font=f1)), k) for k in range(1, len(tw_))))
        if best[0] <= (W - 120) * ss:
            lines = [' '.join(tw_[:best[1]]), ' '.join(tw_[best[1]:])]
    y = 960 - 70 * (len(lines) - 1)
    for ln in lines:
        dr.text((W / 2 * ss, y * ss), ln, font=f1, fill=(255, 255, 255, 255), anchor='mm')
        y += 140
    dr.rounded_rectangle(((W / 2 - 60) * ss, (y - 40) * ss, (W / 2 + 60) * ss, (y - 30) * ss), radius=5 * ss, fill=ac + (255,))
    if date:
        dr.text((W / 2 * ss, (y + 40) * ss), date, font=f2, fill=ac + (255,), anchor='mm')
    _down(im, W, H).convert('RGB').save(path)
    return W, H


def _cover_lines(plan, cfg):
    """Строки обложки: от сценария коротких (КН1: script.v.cover, до 2 строк по 2–4 слова) или заголовок первого сюжета до двоеточия;
    вторая — заголовок заставки («Главное за день»)."""
    lines = [str(x).strip() for x in (plan.get('cover_lines') or []) if str(x or '').strip()][:2]
    if not lines:
        st = sorted(plan.get('stories') or [], key=lambda s: float(s.get('t0') or 0))
        head = str((st[0].get('title') if st else '') or '').split(':')[0].strip()
        lines = [x for x in (head, str(cfg.get('title') or '')) if x]
    return [x.upper() for x in lines] or [str(cfg.get('title') or INTRO_DEF['title']).upper()]


def _brand_bg(preset, cfg):
    """Фирменный фон заставки без фото (вариант brand, 19.12): тёмный градиент, сетка как у карточек, красное свечение снизу слева
    и большое число дня контуром — «выпуск за 19-е»."""
    from PIL import Image, ImageDraw, ImageFilter
    st = preset.get('style') or {}
    ac = hx(st.get('accent'))
    g = Image.new('L', (1, H))
    for y in range(H):
        g.putpixel((0, y), int(26 - 14 * y / H))
    im = Image.merge('RGB', [g.resize((W, H))] * 3)
    dr = ImageDraw.Draw(im)
    for x in range(0, W, 90):
        dr.line((x, 0, x, H), fill=(36, 36, 36), width=1)
    glow = Image.new('L', (W, H), 0)
    ImageDraw.Draw(glow).ellipse((-420, 980, 760, 2240), fill=120)
    glow = glow.filter(ImageFilter.GaussianBlur(190))
    im.paste(Image.new('RGB', (W, H), ac), (0, 0), glow)
    dr = ImageDraw.Draw(im)
    date = str(cfg.get('date') or '')
    day = date.split()[0] if date.split() and date.split()[0].isdigit() else ''
    if day:
        f = pil_font(560, 'black')
        dr.text((W / 2, 720), day, font=f, fill=(20, 20, 20), anchor='mm', stroke_width=6, stroke_fill=ac)
        mon = ' '.join(date.split()[1:]).upper()
        if mon:
            dr.text((W / 2, 1040), mon, font=pil_font(70, 'black'), fill=(235, 235, 235), anchor='mm')
    return im


def _pill_badge(im, preset, cfg, top):
    """Плашка-пилюля «● БЕЗ СКАЗОК» (как значок в ролике, Алекс 19.12: «круглая с красной точкой — нравится больше»), под ней —
    дата белой меткой. Справа, под линией интерфейса, в поле side."""
    from PIL import ImageDraw
    st = preset.get('style') or {}
    ac = hx(st.get('accent'))
    sx = side_x(preset, 36)
    dr = ImageDraw.Draw(im, 'RGBA')
    logo = str(st.get('logo') or 'БЕЗ СКАЗОК').upper()
    f = pil_font(36, 'bold')
    h = 76
    tw = dr.textlength(logo, font=f)
    w = int(30 + 18 + 16 + tw + 32)
    x1, y0 = W - sx, top + 18
    x0 = x1 - w
    dr.rounded_rectangle((x0, y0, x1, y0 + h), radius=h // 2, fill=(17, 17, 17, 222))
    dr.ellipse((x0 + 30, y0 + h / 2 - 10, x0 + 50, y0 + h / 2 + 10), fill=ac + (255,))
    dr.text((x0 + 64, y0 + h / 2), logo, font=f, fill=(255, 255, 255, 255), anchor='lm')
    date = str(cfg.get('date') or '').upper()
    if date:
        fd = pil_font(32, 'bold')
        dw = int(dr.textlength(date, font=fd) + 36)
        dy = y0 + h + 12
        dr.rectangle((x1 - dw, dy, x1, dy + 54), fill=(255, 255, 255, 255))
        dr.text((x1 - dw / 2, dy + 27), date, font=fd, fill=(17, 17, 17, 255), anchor='mm')


def cover_png(path, preset, cfg, lines, photo=None):
    """Обложка 9:16 (заставка cover): фото на весь кадр с затемнением (вариант photo) или фирменный фон (brand, и когда фото нет),
    плашка канала с датой под линией 288 (intro.badge: pill — «● БЕЗ СКАЗОК» и дата под ней, band — лента как у длинных),
    крючок на ленте цвета канала (наклон −10°, как у длинных), вторая строка — белая с чёрной обводкой; текст — в нижней безопасной зоне."""
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter
    st = preset.get('style') or {}
    ac = hx(st.get('accent'))
    safe = preset.get('safe') or {}
    top, low = int(safe.get('top', 288)), H - int(safe.get('bottom', 672))
    sx = side_x(preset, 50)
    use_photo = photo and os.path.exists(photo) and cfg.get('variant', 'photo') != 'brand'
    if use_photo:
        im = Image.open(photo).convert('RGB')
        k = max(W / im.width, H / im.height)
        im = im.resize((int(im.width * k) + 1, int(im.height * k) + 1), Image.LANCZOS)
        x0, y0 = (im.width - W) // 2, max(0, min(im.height - H, int((im.height - H) * 0.35)))
        im = im.crop((x0, y0, x0 + W, y0 + H))
        if k > 1.6:   # фото маленькое или горизонтальное (растянуто) — чуть резкости, чтобы на весь экран не было «мыла»
            im = im.filter(ImageFilter.UnsharpMask(radius=2.2, percent=70, threshold=2))
        im = ImageEnhance.Contrast(ImageEnhance.Color(im).enhance(1.12)).enhance(1.08)
    elif cfg.get('variant') == 'brand' or (preset.get('intro') or {}).get('badge') == 'pill':
        im = _brand_bg(preset, cfg)
    else:
        im = Image.new('RGB', (W, H), hx(st.get('bg'), '#111111'))
    # затемнение: снизу (под текст) и сверху (под плашку)
    sh_ = Image.new('L', (1, H))
    for y in range(H):
        b = max(0.0, (y - H * 0.40) / (H * 0.60)) ** 1.15 * (0.92 if use_photo else 0.55)
        t = max(0.0, 1 - y / (H * 0.28)) * 0.55
        sh_.putpixel((0, y), int(255 * min(0.95, max(b, t))))
    im = Image.composite(Image.new('RGB', (W, H), (0, 0, 0)), im, sh_.resize((W, H)))
    dr = ImageDraw.Draw(im)
    sk = 0.176   # tan 10°

    def band(x0, x1, y0, h, color):
        dr.polygon([(x0 + h * sk, y0), (x1 + h * sk, y0), (x1, y0 + h), (x0, y0 + h)], fill=color)
    if (preset.get('intro') or {}).get('badge') == 'pill':
        _pill_badge(im, preset, cfg, top)
        dr = ImageDraw.Draw(im)
    else:
        # плашка «БЕЗ СКАЗОК | ДАТА» справа сверху, под линией интерфейса
        fb = pil_font(46, 'black')
        logo = str(st.get('logo') or 'БЕЗ СКАЗОК').upper()
        date = str(cfg.get('date') or '').upper()
        bh = 64
        wl, wd = dr.textlength(logo, font=fb) + 36, (dr.textlength(date, font=fb) + 36 if date else 0)
        bx1, by0 = W - side_x(preset, 36), top + 22
        bx0 = bx1 - wl - wd
        band(bx0, bx0 + wl, by0, bh, (13, 13, 13))
        dr.text((bx0 + wl / 2 + bh * sk / 2, by0 + bh / 2), logo, font=fb, fill=(255, 255, 255), anchor='mm')
        if date:
            band(bx0 + wl, bx1, by0, bh, ac)
            dr.text((bx0 + wl + wd / 2 + bh * sk / 2, by0 + bh / 2), date, font=fb, fill=(255, 255, 255), anchor='mm')
    # строки: крючок на ленте, вторая — белая с обводкой; снизу вверх от нижней безопасной линии
    maxw = W - 2 * sx
    def fit(text, size, smin):
        while size > smin:
            f = pil_font(size, 'black')
            if dr.textlength(text, font=f) <= maxw - 60:
                return f, [text]
            size -= 4
        f = pil_font(smin, 'black')
        return f, _wrap(text, f, maxw - 60, dr, max_lines=2)
    f1, l1 = fit(lines[0], 168, 104)
    f2, l2 = fit(lines[1], 132, 84) if len(lines) > 1 else (None, [])
    h1 = int(f1.size * 1.04)
    h2 = int(f2.size * 1.02) if f2 else 0
    y = low - 30 - h2 * len(l2) - (24 if l2 else 0) - h1 * len(l1)
    for ln in l1:
        tw = dr.textlength(ln, font=f1)
        band(sx, sx + tw + 56, y, h1 + 6, ac)
        dr.text((sx + 28 + (h1 + 6) * sk / 2, y + (h1 + 6) / 2), ln, font=f1, fill=(255, 255, 255), anchor='lm')
        y += h1 + 14
    y += 10
    for ln in l2:
        dr.text((sx + 8, y + h2 / 2), ln, font=f2, fill=(255, 255, 255), anchor='lm', stroke_width=7, stroke_fill=(0, 0, 0))
        y += h2
    im.save(path)
    return path


def _cover_photo(plan, host, work, host_ok=True):
    """Фото для обложки: первое фото сюжета (не карточка, не своя графика) → кадр первого чужого видео → кадр ведущего
    (host_ok; в пресете v3 вместо кадра ведущего — фирменный фон)."""
    segs = sorted(plan.get('segments') or [], key=lambda s: float(s.get('t0') or 0))
    for want in ('image', 'video'):
        for s in segs:
            ins = s.get('insert') or {}
            p = ins.get('path')
            if not p or ins.get('own') or ins.get('kind') != want or not os.path.exists(p):
                continue
            if want == 'image':
                return p
            out = os.path.join(work, 'cover_frame.jpg')
            try:
                sh(['ffmpeg', '-y', '-v', 'error', '-ss', '%.2f' % (float(ins.get('ss') or 0) + 1.0), '-i', p, '-frames:v', '1', '-q:v', '3', out], timeout=120)
                return out
            except Exception:  # noqa
                continue
    if not host_ok:
        return None
    out = os.path.join(work, 'cover_host.jpg')
    try:
        at = 1.0 + (float((plan.get('keep') or [[0]])[0][0]) if host.endswith('.mp4') and not plan.get('host_cut') else 0.0)      # кадр из копии записи — после её начала
        sh(['ffmpeg', '-y', '-v', 'error', '-ss', '%.2f' % at, '-i', host, '-frames:v', '1', '-q:v', '3', out], timeout=120)
        return out
    except Exception:  # noqa
        return None


def intro_stamp(png, secs, out):
    """Штамп дня: картинка на secs с лёгким наездом 3 %, тот же кодек, что у сегментов (склейка без пережатия)."""
    n = frames(secs)
    sh(['ffmpeg', '-y', '-v', 'error', '-loop', '1', '-framerate', str(FPS), '-t', '%.3f' % (secs + 0.2), '-i', png, '-filter_complex',
        f"scale={2 * W}:{2 * H}:flags=bicubic,zoompan=z='1+0.03*on/{n}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s={W}x{H}:fps={FPS},"
        f"setsar=1,format=yuv420p", '-frames:v', str(n), '-an', *VENC, out])
    return out


def source_png(path, preset, text):
    """«Источник: …» — подпись чужого кадра (правило: у чужого видео и фото всегда видно, откуда)."""
    from PIL import ImageDraw
    ss, h = 2, 46
    f = pil_font(24 * ss, 'semi')
    txt = str((preset.get('plates') or {}).get('source_prefix', 'Источник: ')) + str(text or '')
    dr = ImageDraw.Draw(_canvas(10, 10, ss))
    while dr.textlength(txt, font=f) / ss > 900 and len(txt) > 12:
        txt = txt[:-2].rstrip() + '…' if not txt.endswith('…') else txt[:-2].rstrip() + '…'
    w = int(dr.textlength(txt, font=f) / ss) + 36
    im = _canvas(w, h, ss)
    dr = ImageDraw.Draw(im)
    dr.rounded_rectangle((0, 0, w * ss - 1, h * ss - 1), radius=12 * ss, fill=(10, 10, 10, 200))
    dr.text((18 * ss, h * ss // 2), txt, font=f, fill=(255, 255, 255, 235), anchor='lm')
    _down(im, w, h).save(path)
    return w, h


def mask_png(path, d):
    """Маска круглого окна ведущего (сглаженная)."""
    from PIL import Image, ImageDraw
    ss = 4
    im = Image.new('L', (d * ss, d * ss), 0)
    ImageDraw.Draw(im).ellipse((0, 0, d * ss - 1, d * ss - 1), fill=255)
    im.resize((d, d), Image.LANCZOS).save(path)


def ring_png(path, d, ring, color):
    """Кольцо цвета канала и мягкая тень вокруг окна ведущего."""
    from PIL import Image, ImageDraw, ImageFilter
    pad = ring + 14
    size = d + 2 * pad
    sh_ = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(sh_).ellipse((pad - ring, pad - ring + 6, pad + d + ring, pad + d + ring + 6), fill=(0, 0, 0, 120))
    sh_ = sh_.filter(ImageFilter.GaussianBlur(8))
    ss = 4
    rg = Image.new('RGBA', (size * ss, size * ss), (0, 0, 0, 0))
    dr = ImageDraw.Draw(rg)
    dr.ellipse(((pad - ring) * ss, (pad - ring) * ss, (pad + d + ring) * ss - 1, (pad + d + ring) * ss - 1), fill=hx(color) + (255,))
    dr.ellipse((pad * ss, pad * ss, (pad + d) * ss - 1, (pad + d) * ss - 1), fill=(0, 0, 0, 0))
    rg = rg.resize((size, size), Image.LANCZOS)
    out = Image.alpha_composite(sh_, rg)
    # внутри кольца — прозрачно (видео окна под кольцом не затемняем тенью)
    hole = Image.new('L', (size * ss, size * ss), 255)
    ImageDraw.Draw(hole).ellipse((pad * ss, pad * ss, (pad + d) * ss - 1, (pad + d) * ss - 1), fill=0)
    hole = hole.resize((size, size), Image.LANCZOS)
    a = out.getchannel('A')
    from PIL import ImageChops
    out.putalpha(ImageChops.multiply(a, hole))
    out.save(path)
    return pad


def card_pal(preset, kind, theme=None):
    """Цвета карточки по теме (19.12): dark — как было; red — красный фон, белый текст; white — светлый фон, чёрный текст, красный
    акцент; mix — цифра красная, цитата белая, остальное тёмное; rotate — по дням (look)."""
    st = preset.get('style') or {}
    ac = hx(st.get('accent'))
    bg = hx(st.get('bg'), '#111111')
    t = theme or look({}, preset)['cards']
    if t == 'mix':
        t = {'number': 'red', 'quote': 'white'}.get(kind, 'dark')
    if t == 'red':
        b = tuple(int(c * 0.84) for c in ac)
        return {'theme': t, 'bg': b, 'ink': (255, 255, 255), 'sub': (255, 222, 222), 'author': (255, 236, 236), 'accent': (255, 255, 255),
                'glow': ((0, 0, 0), 60), 'grid': tuple(min(255, c + 14) for c in b), 'box': tuple(int(c * 0.78) for c in b),
                'box_ink': (255, 255, 255), 'when': (255, 210, 210), 'dot': (17, 17, 17)}
    if t == 'white':
        return {'theme': t, 'bg': (243, 240, 234), 'ink': (17, 17, 17), 'sub': (110, 110, 110), 'author': (70, 70, 70), 'accent': ac,
                'glow': (ac, 36), 'grid': (230, 226, 219), 'box': (255, 255, 255), 'box_ink': (25, 25, 25), 'when': (120, 120, 120), 'dot': ac}
    return {'theme': 'dark', 'bg': bg, 'ink': (255, 255, 255), 'sub': (175, 175, 175), 'author': (220, 220, 220), 'accent': ac,
            'glow': (ac, 70), 'grid': tuple(min(255, c + 10) for c in bg), 'box': (30, 30, 30), 'box_ink': (240, 240, 240), 'when': (160, 160, 160), 'dot': ac}


def _card_sub(dr, d, x0, y, low, pal):
    """Строка под главным: «200 МЛН ГРН» — «залог» (28.12: без неё непонятно, о чём число; у длинных она есть). Не влезает над субтитрами — не ставим."""
    f = pil_font(50, 'semi')
    for ln in _wrap(str(d.get('sub') or ''), f, W - 2 * x0, dr, 2) if str(d.get('sub') or '').strip() else []:
        if y + 24 + 64 > low:
            break
        dr.text((x0, y + 24), ln, font=f, fill=pal['author'])
        y += 64
    return y


def card_png(path, preset, kind, data, theme=None):
    """Карточка сразу 9:16 (шаблон «Карточка»): quote — цитата, number — цифра, post — пост канала, text — заголовок.
    Тёмный фон и красный акцент, как у длинных; текст в безопасной зоне (288…1248)."""
    from PIL import Image, ImageDraw
    pal = card_pal(preset, kind, theme)
    ac, bg, ink = pal['accent'], pal['bg'], pal['ink']
    im = Image.new('RGB', (W, H), bg)
    dr = ImageDraw.Draw(im)
    # мягкое пятно цвета канала сверху и сетка — карточка не «пустая»
    glow = Image.new('L', (W, H), 0)
    ImageDraw.Draw(glow).ellipse((-300, -200, W + 300, 900), fill=pal['glow'][1])
    from PIL import ImageFilter
    glow = glow.filter(ImageFilter.GaussianBlur(160))
    im.paste(Image.new('RGB', (W, H), pal['glow'][0]), (0, 0), glow)
    dr = ImageDraw.Draw(im)
    for x in range(0, W, 90):
        dr.line((x, 0, x, H), fill=pal['grid'], width=1)
    x0, top, low = 90, 420, 1030   # низ — над субтитрами шаблона (1086…1236)
    d = data or {}
    src = str(d.get('source') or '')
    if src:   # источник — сверху маленькой строкой: внизу его закрыли бы субтитры
        dr.text((x0, 350), ((preset.get('plates') or {}).get('source_prefix', 'Источник: ') + src).upper(), font=pil_font(30, 'semi'), fill=pal['sub'])
    if kind == 'number':
        num = str(d.get('value') or d.get('number') or '—')
        size = 260 if len(num) <= 4 else 200 if len(num) <= 7 else 150
        f = pil_font(size, 'bold')
        dr.text((x0 - 6, 640), num, font=f, fill=ac, anchor='ls')
        y = 700
        for size in (62, 54, 46, 40):   # подпись к цифре — целиком и над субтитрами
            fl = pil_font(size, 'bold')
            lines = _wrap(d.get('label') or '', fl, W - 2 * x0, dr, 99)
            if len(lines) * int(size * 1.26) <= low - y:
                break
        for ln in _wrap(d.get('label') or '', fl, W - 2 * x0, dr, max(1, (low - y) // int(size * 1.26))):
            dr.text((x0, y), ln, font=fl, fill=ink)
            y += int(size * 1.26)
        y = _card_sub(dr, d, x0, y, low, pal)
    elif kind == 'quote':
        fq = pil_font(220, 'bold')
        dr.text((x0 - 10, top + 150), '«', font=fq, fill=ac, anchor='ls')
        text = str(d.get('text') or '')
        fa = pil_font(36, 'semi')
        alines = _wrap(str(d.get('author') or ''), fa, W - 2 * x0, dr, 2)
        y0 = top + 170
        room = low - y0 - (40 + 48 * len(alines) if alines else 0)
        for size in (62, 56, 50, 46, 42, 38, 34):   # длинная цитата — мельче, но целиком и над субтитрами
            ft = pil_font(size, 'bold')
            lines = _wrap(text, ft, W - 2 * x0, dr, 99)
            if len(lines) * int(size * 1.28) <= room:
                break
        lines = _wrap(text, ft, W - 2 * x0, dr, max(1, room // int(size * 1.28)))
        y = y0
        for ln in lines:
            dr.text((x0, y), ln, font=ft, fill=ink)
            y += int(size * 1.28)
        if alines:
            dr.rectangle((x0, y + 18, x0 + 70, y + 24), fill=ac)
            y += 40
            for ln in alines:
                dr.text((x0, y), ln, font=fa, fill=pal['author'])
                y += 48
            if d.get('note'):   # «перевод с английского»
                dr.text((x0, y + 4), str(d['note'])[:40], font=pil_font(28, 'semi'), fill=pal['sub'])
    elif kind == 'post':
        dr.rounded_rectangle((x0 - 30, top, W - x0 + 30, low), radius=36, fill=pal['box'])
        fc = pil_font(42, 'bold')
        dr.ellipse((x0, top + 40, x0 + 84, top + 124), fill=pal['dot'])
        dr.text((x0 + 42, top + 82), (str(d.get('channel') or '?')[:1]).upper(), font=fc, fill=(255, 255, 255), anchor='mm')
        dr.text((x0 + 108, top + 60), str(d.get('channel') or ''), font=fc, fill=ink)
        dr.text((x0 + 108, top + 112), str(d.get('when') or ''), font=pil_font(30, 'semi'), fill=pal['when'])
        y = top + 190
        for size in (50, 46, 42, 38, 34):   # длинный пост — мельче, но целиком
            ft = pil_font(size, 'semi')
            lines = _wrap(d.get('text') or '', ft, W - 2 * x0 - 20, dr, 99)
            if len(lines) * int(size * 1.42) <= low - 40 - y:
                break
        for ln in lines[:max(1, (low - 40 - y) // int(size * 1.42))]:
            dr.text((x0, y), ln, font=ft, fill=pal['box_ink'])
            y += int(size * 1.42)
    else:
        title = str(d.get('title') or d.get('text') or '').upper()
        dr.rectangle((x0, 470, x0 + 120, 480), fill=ac)
        y = 520
        for size in (96, 84, 72, 62, 54):
            ft = pil_font(size, 'bold')
            lines = _wrap(title, ft, W - 2 * x0, dr, 99)
            if len(lines) * int(size * 1.2) <= low - y:
                break
        for ln in _wrap(title, ft, W - 2 * x0, dr, max(1, (low - y) // int(size * 1.2))):
            dr.text((x0, y), ln, font=ft, fill=ink)
            y += int(size * 1.2)
        _card_sub(dr, d, x0, y, low, pal)
    im.save(path)
    return path


# ---------- субтитры ----------
def ass_time(t):
    cs = max(0, int(round(float(t) * 100)))
    return '%d:%02d:%02d.%02d' % (cs // 360000, cs % 360000 // 6000, cs % 6000 // 100, cs % 100)


def ass_color(c, a=0):
    r, g, b = hx(c, '#FFFFFF')
    return '&H%02X%02X%02X%02X' % (a, b, g, r)


def _esc(t):
    return str(t).replace('\\', '\u2216').replace('{', '(').replace('}', ')').replace('\n', ' ')


def cues(words, max_chars=24, max_lines=2, max_s=3.2):
    """Слова → реплики субтитров: не больше max_lines строк по max_chars знаков и max_s секунд; рвём на знаках
    препинания и паузах длиннее 0,45 с. Строки — сразу разбиты (\\N), чтобы перенос не зависел от шрифта."""
    out, cur = [], []

    def flush():
        if cur:
            lines, line = [], []
            for i, w in enumerate(cur):
                t = ' '.join(x[2] for x in line + [w])
                if line and len(t) > max_chars:
                    lines.append(line)
                    line = []
                line.append(w)
            if line:
                lines.append(line)
            out.append({'t0': cur[0][0], 't1': cur[-1][1], 'words': list(cur), 'lines': [[cur.index(w) for w in ln] for ln in lines]})
            cur.clear()

    for w in words:
        t0, t1, txt = float(w[0]), float(w[1]), str(w[2]).strip()
        if not txt:
            continue
        if cur:
            text = ' '.join(x[2] for x in cur + [(t0, t1, txt)])
            n_lines = len(textwrap.wrap(text, max_chars))
            gap = t0 - cur[-1][1]
            if n_lines > max_lines or t1 - cur[0][0] > max_s or gap > 0.45 or re.search(r'[.!?…]$', cur[-1][2]) or \
                    (re.search(r'[,;:—]$', cur[-1][2]) and len(' '.join(x[2] for x in cur)) > max_chars * 0.6):
                flush()
        cur.append((t0, t1, txt))
    flush()
    for i, c in enumerate(out):   # реплика держится до следующей (без мигания между словами), но не дольше +0,6 с
        nxt = out[i + 1]['t0'] if i + 1 < len(out) else c['t1'] + 0.6
        if nxt > c['t1']:
            c['t1'] = min(nxt, c['t1'] + 0.6)
    return out


def ass_head(preset):
    s = preset.get('subs') or {}
    st = preset.get('style') or {}
    size = int(round(float(s.get('line_px') or 80) * 0.82))
    return ('[Script Info]\nScriptType: v4.00+\nPlayResX: {}\nPlayResY: {}\nWrapStyle: 2\nScaledBorderAndShadow: yes\n\n[V4+ Styles]\n'
            'Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, '
            'ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n'
            'Style: Sub,{f},{z},{ink},{hl},{oc},{bc},0,0,0,0,100,100,0,0,1,{ol},2,2,60,60,60,1\n'
            'Style: Box,{f},{z},{ink},{hl},{boxc},{bc},0,0,0,0,100,100,0,0,3,14,0,2,60,60,60,1\n\n[Events]\n'
            'Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n').format(
        W, H, f=(st.get('font') or 'Montserrat ExtraBold'), z=size, ink=ass_color(st.get('ink') or '#FFFFFF'), hl=ass_color(st.get('hilite') or '#FFC83D'),
        oc=ass_color(st.get('edge') or '#000000'), bc=ass_color(st.get('edge') or '#000000', 0x60), ol=int(s.get('outline') or 5), boxc=ass_color('#0B0B0B', 0x50))


def _bgr(c, default='#FFFFFF'):
    return '&H%02X%02X%02X&' % tuple(reversed(hx(c, default)))


def cue_text(c, cur=None, hl_color='#FFC83D', upper=False, ink='#FFFFFF'):
    """Текст реплики со строками \\N; cur — номер текущего слова (подсветка цветом hl_color)."""
    lines = []
    for ln in c['lines']:
        parts = []
        for i in ln:
            t = _esc(c['words'][i][2].upper() if upper else c['words'][i][2])
            parts.append('{\\c%s}%s{\\c%s}' % (_bgr(hl_color, '#FFC83D'), t, _bgr(ink)) if i == cur else t)
        lines.append(' '.join(parts))
    return '\\N'.join(lines)


def seg_ass(path, preset, layout, all_cues, t0, t1, hl=True):
    """ASS одного сегмента: реплики, которые попадают в [t0, t1), время — от начала сегмента; место — по шаблону."""
    lay = (preset.get('layouts') or {}).get(layout) or {}
    s = lay.get('subs') or {}
    an = {'bottom': 2, 'center': 5, 'top': 8}.get(s.get('anchor'), 2)
    y = int(s.get('y') or 1236)
    if any(s.get(k) for k in ('ink', 'hilite', 'edge')):       # 02.01 (задача 102): на светлой вставке — тёмные буквы со светлым краем
        preset = dict(preset, style=dict(preset.get('style') or {}, **{k: s[k] for k in ('ink', 'hilite', 'edge') if s.get(k)}))
    st = preset.get('style') or {}
    hl_c, ink = st.get('hilite') or '#FFC83D', st.get('ink') or '#FFFFFF'
    upper = bool((preset.get('subs') or {}).get('upper'))
    ev = []
    for c in all_cues:
        if c['t1'] <= t0 or c['t0'] >= t1:
            continue
        if not hl:
            ev.append((max(c['t0'], t0), min(c['t1'], t1), cue_text(c, None, hl_c, upper, ink)))
            continue
        ws = c['words']
        for i, w in enumerate(ws):
            a = c['t0'] if i == 0 else w[0]
            b = ws[i + 1][0] if i + 1 < len(ws) else c['t1']
            if b <= t0 or a >= t1 or b <= a:
                continue
            ev.append((max(a, t0), min(b, t1), cue_text(c, i, hl_c, upper, ink)))
    pos = '{\\an%d\\pos(%d,%d)}' % (an, int(s.get('x') or W // 2), y)   # x — левее кнопок площадок справа (пресет v2, 19.12)
    style = 'Box' if s.get('box', (preset.get('subs') or {}).get('box')) else 'Sub'   # подложка: у шаблона или у всех субтитров
    body = ''.join('Dialogue: 0,%s,%s,%s,,0,0,0,,%s%s\n' % (ass_time(a - t0), ass_time(b - t0), style, pos, txt) for a, b, txt in ev if b - a > 0.005)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(ass_head(preset) + body)
    return len(ev)


# ---------- проверка плана (правила раздела 4) ----------
def check_plan(plan, preset=None):
    """Монтажный план против правил: подряд без дыр, известные шаблоны, вставка там, где она нужна, чужое видео не дольше
    max_foreign_video_s подряд, «вставка + голос» не дольше max_s и потом ведущий, лицо ведущего ≥ min_host_share ролика,
    смена плана каждые min_shot_s…max_shot_s, однородный кадр не дольше max_same_s, длина ± tolerance_s.
    errors — собирать нельзя; warnings — соберём, но видно в превью."""
    p = load_preset(preset or plan.get('preset'))
    r = p.get('rules') or {}
    segs = sorted(plan.get('segments') or [], key=lambda s: float(s['t0']))
    errors, warnings = [], []
    if not segs:
        return {'ok': False, 'errors': ['в плане нет сегментов'], 'warnings': [], 'stats': {}}
    total = float(segs[-1]['t1']) - float(segs[0]['t0'])
    if abs(float(segs[0]['t0'])) > 1e-6:
        errors.append('план начинается не с нуля')
    host_t = foreign_run = voice_run = same_run = 0.0
    prev_key = None
    for i, s in enumerate(segs):
        a, b, lay = float(s['t0']), float(s['t1']), s.get('layout')
        d = b - a
        tag = f'сегмент {i + 1} ({a:.1f}–{b:.1f} с)'
        if lay not in LAYOUTS:
            errors.append(f'{tag}: неизвестный шаблон «{lay}»')
            continue
        if d <= 0:
            errors.append(f'{tag}: пустой')
            continue
        if i and abs(a - float(segs[i - 1]['t1'])) > 1 / FPS:
            errors.append(f'{tag}: дыра или наложение с предыдущим')
        ins = s.get('insert') or {}
        if lay in ('split', 'window', 'voice', 'card') and not ins.get('path'):
            errors.append(f'{tag}: шаблону «{lay}» нужна вставка')
        seen = lay in HOST_SEEN or (lay == 'card' and ((p['layouts'].get('card') or {}).get('window') or s.get('window')))
        host_t += d if seen else 0
        foreign = ins.get('kind') == 'video' and not ins.get('own') and lay in ('split', 'window', 'voice')
        foreign_run = foreign_run + d if foreign else 0.0
        if foreign_run > float(r.get('max_foreign_video_s', 9)) + 0.05:
            errors.append(f'{tag}: чужое видео подряд {foreign_run:.1f} с — не дольше {r.get("max_foreign_video_s", 9)} с')
            foreign_run = 0.0
        voice_run = voice_run + d if lay == 'voice' else 0.0
        vmax = float((p['layouts'].get('voice') or {}).get('max_s', 9))
        if voice_run > vmax + 0.05:
            errors.append(f'{tag}: «вставка + голос» {voice_run:.1f} с — не дольше {vmax:g} с, потом ведущий')
            voice_run = 0.0
        key = (lay, ins.get('path'))
        same_run = same_run + d if key == prev_key else d
        prev_key = key
        moving = ins.get('kind') == 'video'   # видео события — движется само, правило «однородный кадр» не про него
        if same_run > float(r.get('max_same_s', 7)) + 0.05 and not moving:
            warnings.append(f'{tag}: один и тот же кадр {same_run:.1f} с (лучше до {r.get("max_same_s", 7)} с)')
        if d < float(r.get('min_shot_s', 2)) - 0.05 and 0 < i < len(segs) - 1:
            warnings.append(f'{tag}: короткий план {d:.1f} с (норма от {r.get("min_shot_s", 2)} с)')
        if d > float(r.get('max_shot_s', 4.5)) + (1.5 if lay == 'card' else 0) + 0.05 and key != ('host', None) and lay != 'voice':
            warnings.append(f'{tag}: длинный план {d:.1f} с (норма до {r.get("max_shot_s", 4.5)} с)')
    share = host_t / total if total else 0
    if share < float(r.get('min_host_share', 0.5)) - 1e-6:
        errors.append(f'лицо ведущего {share * 100:.0f} % ролика — нужно не меньше {float(r.get("min_host_share", .5)) * 100:.0f} %')
    tgt, tol = float(r.get('target_s', 170)), float(r.get('tolerance_s', 5))
    if abs(total - tgt) > tol + 1e-6:
        warnings.append(f'длина {total:.1f} с — норма {tgt:.0f} ± {tol:.0f} с')
    return {'ok': not errors, 'errors': errors, 'warnings': warnings,
            'stats': {'total_s': round(total, 2), 'host_share': round(share, 3), 'segments': len(segs),
                      'avg_shot_s': round(total / len(segs), 2), 'len_ok': abs(total - tgt) <= tol + 1e-6}}


# ---------- сборка одного сегмента ----------
def _cover(w, h):
    return f'scale={w}:{h}:force_original_aspect_ratio=increase:flags=bicubic,crop={w}:{h},setsar=1'


def _blur_bg(w=W, h=H):
    # размытие на уменьшенном кадре — в десятки раз дешевле, чем на полном (план, раздел 4)
    a, b = (480, 270) if WIDE else (270, 480)
    return f'scale={a}:{b}:force_original_aspect_ratio=increase,crop={a}:{b},boxblur=14:2,scale={w}:{h}:flags=bilinear,eq=brightness=-0.10:saturation=0.85,setsar=1'


def _insert_input(ins, L, info):
    """Аргументы входа вставки: видео — с точки ss на L с (короче — по кругу), фото — один кадр (zoompan сам даст L с),
    длинный скрин — кадр на L с (прокрутка кропом)."""
    p = ins['path']
    if ins.get('kind') == 'video':
        ss = float(ins.get('ss') or 0)
        loop = ['-stream_loop', '-1'] if info.get('duration', 0) and info['duration'] - ss < L else []
        return loop + ['-ss', '%.3f' % ss, '-t', '%.3f' % L, '-i', p]
    return ['-loop', '1', '-framerate', str(FPS), '-t', '%.3f' % L, '-i', p]


def _insert_chain(ins, info, w, h, L, motion=True):
    """Вставка → кадр w×h: видео — по размеру (cover), фото — медленный наезд, длинный скрин — прокрутка сверху вниз."""
    kind = ins.get('kind') or 'image'
    if kind == 'video':
        return f'fps={FPS},setpts=PTS-STARTPTS,{_cover(w, h)}'
    iw, ih = info.get('w') or w, info.get('h') or h
    tall = ih / max(1, iw) > (h / w) * 1.35
    if tall and kind in ('image', 'screenshot'):   # длинный скрин Telegram — прокрутка, а не мелкий текст
        y = f"(ih-oh)*min(1\\,max(0\\,(t-0.5)/{max(0.5, L - 1.0):.3f}))"
        return f"scale={w}:-2:flags=bicubic,crop={w}:{h}:0:'{y}',setsar=1"
    n = max(1, frames(L))
    if not motion or kind == 'card':
        return _cover(w, h)
    z = 0.06   # наезд на 6 % за сегмент — заметно, но спокойно
    return (f"scale={2 * w}:{2 * h}:force_original_aspect_ratio=increase:flags=bicubic,crop={2 * w}:{2 * h},"
            f"zoompan=z='1+{z}*on/{n}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s={w}x{h}:fps={FPS},setsar=1")


def seg_cmd(seg, ctx, L, out, enc=None):
    """Команда ffmpeg одного сегмента. ctx — общее: host (ролик ведущего после cut), face, preset, cues, overlays, work. enc — чем сжимать:
    кадры, которые ещё пойдут в растворение или под «Перелёт», — VMID, остальные — сразу начисто (VENC)."""
    p, lay_key = ctx['preset'], seg['layout']
    lay = p['layouts'][lay_key]
    t0 = float(seg['t0'])
    ins = seg.get('insert') or {}
    inputs, chains, idx = [], [], 0
    Li = L + 0.2   # входы чуть длиннее сегмента: точную длину держит -frames:v (иначе -ss/-t на стыке теряет кадр)
    need_host = lay_key in ('host', 'close', 'split', 'window') or (lay_key == 'card' and (lay.get('window') or seg.get('window')))
    ii = None
    hs = ''
    if need_host:
        # на 5 мс раньше: «0,6667» после округления позже самого кадра 0,66667 — и план начинался со следующего
        P = host_pieces(ctx['host_map'][1], frames(t0), frames(L) + 3) if ctx.get('host_map') else []
        two = ctx.get('cam2') if seg.get('cam') == 2 and P else None      # 02.01 (задача 102): второй телефон — копия с тем же временем, кадры те же по счёту
        if P:
            for m, (f_, n_) in enumerate(P):
                inputs += ['-ss', '%.4f' % max(0.0, f_ / FPS - 0.005), '-t', '%.4f' % (n_ / FPS + 0.2), '-i', two['proxy'] if two else ctx['host_map'][0]]
                chains.append(f'[{idx}:v]fps={FPS},trim=end_frame={n_},setpts=PTS-STARTPTS[hc{m}]')
                idx += 1
            if len(P) > 1:
                chains.append(''.join(f'[hc{m}]' for m in range(len(P))) + f'concat=n={len(P)}:v=1:a=0,settb=1/{FPS},setpts=N[hc]')
            hs = f"[{'hc' if len(P) > 1 else 'hc0'}]fps={FPS}"
        else:
            inputs += ['-ss', '%.4f' % max(0.0, t0 - 0.005), '-t', '%.4f' % Li, '-i', ctx['host']]
            hs, idx = f'[{idx}:v]fps={FPS},setpts=PTS-STARTPTS', idx + 1
    if ins.get('path'):
        info = ctx['infos'].get(ins['path']) or {}
        inputs += _insert_input(ins, Li, info)
        ii, idx = idx, idx + 1
    face = seg.get('face') or (ctx['cam2'].get('face') if need_host and seg.get('cam') == 2 and ctx.get('cam2') and ctx.get('host_map') else ctx['face'])
    sw, shh = ctx.get('size') or (PROXY_W, PROXY_H)
    if lay_key in ('host', 'close'):
        v = host_view(face, lay.get('zoom', 1.0), lay.get('eye_y', 700), sw, shh)
        chains.append(f"{hs},scale={v['w']}:{v['h']}:flags=bicubic,crop={W}:{H}:{v['x']}:{v['y']},setsar=1[base]")
    elif lay_key == 'split':
        ic = lay.get('insert') or {}
        iy, ih_ = int(ic.get('y', 300)), int(ic.get('h', 608))
        v = split_view(face, (lay.get('host') or {}).get('face_y') or [990, 1240], iy + ih_, sw, shh)
        info = ctx['infos'].get(ins['path']) or {}
        chains.append(f"[{ii}:v]{_insert_chain(ins, info, W, ih_, L, ctx['motion'])},split=2[ia][ib]")
        chains.append(f'[ia]{_blur_bg()}[bg]')
        chains.append(f"{hs},scale={v['w']}:{v['h']}:flags=bicubic,crop={W}:{v['band']}:{v['x']}:{v['crop_y']},setsar=1[hp]")
        chains.append(f"[bg][hp]overlay=0:{v['top']}[b1];[b1][ib]overlay=0:{iy}[base]")
    elif lay_key in ('window', 'voice'):
        info = ctx['infos'].get(ins['path']) or {}
        iw, ih = info.get('w') or W, info.get('h') or H
        landscape = iw / max(1, ih) > 0.8
        if landscape:   # 16:9 и квадрат — по ширине на размытом фоне; вертикальное — на весь экран
            fh = int(round(W * ih / max(1, iw) / 2) * 2)
            fh = min(fh, H)
            cy = H // 2
            chains.append(f"[{ii}:v]{_insert_chain(ins, info, W, fh, L, ctx['motion'])},split=2[ia][ib]")
            chains.append(f'[ia]{_blur_bg()}[bg]')
            chains.append(f'[bg][ib]overlay=0:{int(cy - fh / 2)}[b0]')
        else:
            chains.append(f"[{ii}:v]{_insert_chain(ins, info, W, H, L, ctx['motion'])}[b0]")
        chains.append('[b0]null[b1]' if lay_key == 'voice' else '[b0]null[bw]')
    else:   # card: карточка 9:16 как есть (без наезда); окно ведущего — если оно есть у шаблона или сегмента
        info = ctx['infos'].get(ins['path']) or {}
        chains.append(f"[{ii}:v]{_insert_chain(ins, info, W, H, L, False)}[bw]")
    if lay_key == 'window' or (lay_key == 'card' and need_host):
        wn = lay.get('window') or (p['layouts'].get('window') or {}).get('window') or {'x': 40, 'y': 304, 'd': 400}
        d, wx, wy = int(wn.get('d', 400)), int(wn.get('x', 40)), int(wn.get('y', 304))
        c = window_crop(face, sw, shh)
        inputs += ['-loop', '1', '-framerate', str(FPS), '-t', '%.3f' % Li, '-i', ctx['assets']['mask']]
        mi, idx = idx, idx + 1
        inputs += ['-loop', '1', '-framerate', str(FPS), '-t', '%.3f' % Li, '-i', ctx['assets']['ring']]
        ri, idx = idx, idx + 1
        rp = ctx['assets']['ring_pad']
        chains.append(f"{hs},crop={c['side']}:{c['side']}:{c['x']}:{c['y']},scale={d}:{d}:flags=bicubic,format=rgba[w0];[{mi}:v]format=gray,scale={d}:{d}[m0];"
                      f"[w0][m0]alphamerge[w1];[bw][w1]overlay={wx}:{wy}[b2];[{ri}:v]format=rgba[rg];[b2][rg]overlay={wx - rp}:{wy - rp}[base]")
    elif lay_key in ('voice', 'card'):
        chains.append(f"[{'b1' if lay_key == 'voice' else 'bw'}]null[base]")
    cur = 'base'
    # плашки: «Источник: …», плашка сюжета (первые story_s с сюжета) и значок с логотипом и счётчиком (после плашки)
    k = 0
    for ov in ctx['overlays_for'](seg, L):
        inputs += ['-loop', '1', '-framerate', str(FPS), '-t', '%.3f' % Li, '-i', ov['png']]
        oi, idx = idx, idx + 1
        fade = ''
        if ov.get('fade'):   # плашка сюжета: появляется и уходит растворением 0,2 с
            fade += f",fade=t=in:st={ov['a']:.3f}:d=0.2:alpha=1" if ov['a'] >= 0 and ov['fade'] != 'out' else ''
            fade += f",fade=t=out:st={max(0.0, ov['b'] - 0.2):.3f}:d=0.2:alpha=1" if ov['b'] < L and ov['fade'] != 'in' else ''
        en = f":enable='between(t,{max(0.0, ov['a']):.3f},{min(L, ov['b']):.3f})'"
        ox = ov['x']
        if ov.get('slide'):   # заставка overlay: въезд слева за 0,3 с (плавно), потом стоит
            a0 = max(0.0, ov['a'])
            ox = f"'if(lt(t,{a0 + 0.3:.3f}),-w+({ov['x']}+w)*(1-pow(1-(t-{a0:.3f})/0.3,3)),{ov['x']})'"
        chains.append(f"[{oi}:v]format=rgba{fade}[o{k}];[{cur}][o{k}]overlay={ox}:{ov['y']}{en}[c{k}]")
        cur, k = f'c{k}', k + 1
    fonts = next((d for d in FONT_DIRS if os.path.isdir(d)), '')
    if ctx.get('ass_full'):   # субтитры всего ролика одним файлом: кадрам сегмента даём их время в ролике
        af = (ctx.get('ass_by') or {}).get(seg.get('tone')) or ctx['ass_full']      # карточка на весь экран — субтитры под её фон
        sub = f",setpts=PTS-STARTPTS+{t0:.4f}/TB,ass='{af}'" + (f":fontsdir='{fonts}'" if fonts else '') + ',setpts=PTS-STARTPTS'
    else:
        ass, cs = out[:-4] + '.ass', ctx['cues']
        if seg.get('nosub'):       # 27.12 «Сцены по словам»: слова цитаты горят в самой сцене — второй раз внизу их не пишем
            qa, qb = seg['nosub']
            cs = cues([w for w in ctx.get('words') or [] if not qa <= (float(w[0]) + float(w[1])) / 2 <= qb], **_cue_args(p))
        n_ev = seg_ass(ass, p, lay_key, cs, t0, t0 + L, ctx['word_hl'])
        sub = f",ass='{ass}'" + (f":fontsdir='{fonts}'" if fonts else '') if n_ev else ''
    chains.append(f'[{cur}]format=yuv420p{sub},fps={FPS}[v]')
    return ['ffmpeg', '-y', '-v', 'error', *inputs, '-filter_complex', ';'.join(chains), '-map', '[v]',
            '-frames:v', str(frames(L)), '-an', *(enc or VENC), out]


# ---------- плашки на весь ролик ----------
def build_assets(plan, preset, work):
    """PNG один раз на ролик: маска и кольцо окна, значки с логотипом и счётчиком, плашки сюжетов, подписи источников."""
    os.makedirs(work, exist_ok=True)
    st = preset.get('style') or {}
    win = (preset['layouts'].get('window') or {}).get('window') or {'d': 400, 'ring': 8}
    a = {'mask': os.path.join(work, 'win_mask.png'), 'ring': os.path.join(work, 'win_ring.png')}
    mask_png(a['mask'], int(win.get('d', 400)))
    a['ring_pad'] = ring_png(a['ring'], int(win.get('d', 400)), int(win.get('ring', 8)), st.get('accent'))
    stories = sorted(plan.get('stories') or [], key=lambda s: float(s['t0']))
    a['stories'] = []
    total = len(stories)
    lk = look(plan, preset)
    day = date_text(plan).upper()
    for i, s in enumerate(stories):
        pp = os.path.join(work, f'plate_{i + 1}.png')
        pw, ph = plate_png(pp, preset, i + 1, total, s.get('title') or '', lk['plates'], str(s.get('place') or '').strip() or day)
        cp = os.path.join(work, f'chip_{i + 1}.png')
        cw, chh = chip_png(cp, preset, f'{i + 1}/{total}' if (preset.get('plates') or {}).get('counter', True) else '')
        npth = os.path.join(work, f'plate_{i + 1}n.png')   # 24.12: рядом с окном ведущего — узкая, иначе заголовок ложился на лицо
        nx = int(win.get('x', 40)) + int(win.get('d', 400)) + int(win.get('ring', 8)) + 24
        _, nh = plate_png(npth, preset, i + 1, total, s.get('title') or '', lk['plates'], str(s.get('place') or '').strip() or day,
                          width=W - side_x(preset) - nx, max_lines=4)
        a['stories'].append({'t0': float(s['t0']), 'plate': pp, 'pw': pw, 'ph': ph, 'chip': cp, 'cw': cw,
                             'plate_n': npth, 'nx': nx, 'ny': int(win.get('y', 304)) + max(0, (int(win.get('d', 400)) - nh) // 2)})
    cp = os.path.join(work, 'chip_0.png')
    a['chip0'], a['chip0_w'] = cp, chip_png(cp, preset, '')[0]
    ic = intro_cfg(plan, preset)
    a['intro'] = None
    if ic and ic['style'] == 'overlay':   # плашка дня поверх крючка — до первой плашки сюжета
        ip = os.path.join(work, 'intro_overlay.png')
        intro_png(ip, preset, ic)
        first = min([float(s['t0']) for s in stories] or [99.0])
        a['intro'] = {'png': ip, 'end': max(0.8, min(float(ic.get('overlay_s') or 2.2), first - 0.1))}
    a['sources'] = {}
    for s in plan.get('segments') or []:
        src = str((s.get('insert') or {}).get('source') or '').strip()
        if src and src not in a['sources'] and s.get('layout') != 'card':
            sp = os.path.join(work, f'src_{len(a["sources"])}.png')
            a['sources'][src] = (sp,) + source_png(sp, preset, src)
    return a


CARD_TOP = 350   # с этой высоты у карточки начинается содержимое (строка «Источник», card_png)
CARD_LOW = 1030  # и здесь кончается


def low_card(seg, preset, assets, work, i):
    """Карточка, которая стоит в начале сюжета (24.12): плашка с заголовком закрывала её верх. Содержимое — ниже плашки, фон тот же.
    Возвращает путь новой картинки или None (плашки рядом нет, это не карточка 9:16, опускать некуда)."""
    from PIL import Image
    ins = seg.get('insert') or {}
    pl = preset.get('plates') or {}
    story_s = float(pl.get('story_s', 2.6))
    sty = int(pl.get('story_y', int((preset.get('safe') or {}).get('top', 288)) + 12))
    near_ = [st for st in assets['stories'] if st['t0'] < float(seg['t1']) - 0.05 and st['t0'] + story_s > float(seg['t0']) + 0.05]
    if seg.get('layout') != 'card' or ins.get('kind') not in ('card', 'image') or not near_ or not str(ins.get('path') or '').lower().endswith(('.png', '.jpg', '.jpeg')):
        return None
    subs = (preset['layouts'].get('card') or {}).get('subs') or {}
    free = int(subs.get('y', 1236)) - 2 * int((preset.get('subs') or {}).get('line_px', 80)) - 24 - CARD_LOW     # до субтитров
    dy = min(max(st['ph'] for st in near_) + sty + 28 - CARD_TOP, free)
    im = Image.open(ins['path']).convert('RGB')
    if dy < 20 or im.size != (W, H):
        return None
    out = Image.new('RGB', (W, H))
    out.paste(im.crop((0, 0, W, CARD_TOP - 10)).resize((W, CARD_TOP - 10 + dy), Image.BICUBIC), (0, 0))   # верх фона растянут — без шва
    out.paste(im.crop((0, CARD_TOP - 10, W, H - dy)), (0, CARD_TOP - 10 + dy))
    path = os.path.join(work, 'low_%03d.png' % i)
    out.save(path)
    return path


def lower_cards(segs, preset, assets, infos, work):
    for i, s in enumerate(segs):
        try:
            lp = low_card(s, preset, assets, work, i)
        except Exception:  # noqa — не вышло опустить: карточка как раньше
            lp = None
        if lp:
            infos[lp] = infos.get(s['insert']['path']) or probe(lp)
            s['insert'] = dict(s['insert'], path=lp)


def overlays_fn(plan, preset, assets, plates_on=True):
    """Плашки сегмента: подпись источника (весь сегмент), плашка сюжета (story_s секунд с начала сюжета, растворение) и
    значок «логотип + n/N» справа сверху — всё время, кроме плашки (в ней тот же номер). Времена — от начала сегмента."""
    safe = preset.get('safe') or {}
    top = int(safe.get('top', 288))
    sx = side_x(preset)   # 40 как было; v3 — 70 (телефоны режут края)
    story_s = float((preset.get('plates') or {}).get('story_s', 2.6))
    sty = int((preset.get('plates') or {}).get('story_y', top + 12))
    stories = assets['stories']
    plated = [s for s in stories if not s.get('hop')]      # 27.12: у сюжета с «Перелётом» номер и заголовок уже на переходе

    def story_at(t):
        cur = None
        for s in stories:
            if s['t0'] <= t + 1e-6:
                cur = s
        return cur

    intro = assets.get('intro') if plates_on else None
    i_end = float(intro['end']) if intro else 0.0

    def in_plate(t):
        return t < i_end or any(s['t0'] - 1e-6 <= t < s['t0'] + story_s for s in plated)

    tops = plan.get('tops') or []      # 02.01 (задача 102): готовые надписи поверх кадра — {png, t0, t1, x, y, fade (True, 'in', 'out'), slide} в секундах ролика

    def over(t0, L):
        return [{'png': o['png'], 'x': int(o.get('x') or 0), 'y': int(o.get('y') or 0), 'a': float(o['t0']) - t0, 'b': float(o['t1']) - t0, 'fade': o.get('fade') or False,
                 'slide': bool(o.get('slide')) and float(o['t0']) >= t0 - 1e-6} for o in tops if float(o['t1']) > t0 + 1e-6 and float(o['t0']) < t0 + L - 1e-6]

    def fn(seg, L):
        out = over(float(seg['t0']), L)
        t0, lay = float(seg['t0']), seg['layout']
        src = str((seg.get('insert') or {}).get('source') or '').strip()
        if src in assets['sources']:
            sp, _, sh_ = assets['sources'][src]
            if lay == 'split':
                xy = (side_x(preset, 24), int((preset['layouts']['split'].get('insert') or {}).get('y', 300)) + 18)
            else:
                sy = int((preset['layouts'][lay].get('subs') or {}).get('y', 1236))
                xy = (sx, sy - 2 * int((preset.get('subs') or {}).get('line_px', 80)) - 24 - sh_)
                if (preset.get('plates') or {}).get('source_top'):   # шортс из длинного: сверху; окно ведущего — тогда под ним
                    wn = (preset['layouts'].get('window') or {}).get('window') or {}
                    xy = (sx, top + 18 if lay != 'window' else int(wn.get('y', 304)) + int(wn.get('d', 400)) + 28)
            if lay == 'split' and plates_on:   # в сплите подпись под плашкой сюжета — пока висит плашка, подписи нет
                cuts = sorted({0.0, L} | {x for st in plated for x in (st['t0'] - t0, st['t0'] + story_s - t0) if 0 < x < L})
                for a, b in zip(cuts, cuts[1:]):
                    if b - a >= 1 / FPS and not in_plate(t0 + (a + b) / 2):
                        out.append({'png': sp, 'x': xy[0], 'y': xy[1], 'a': a, 'b': b})
            else:
                out.append({'png': sp, 'x': xy[0], 'y': xy[1], 'a': 0.0, 'b': L})
        if not plates_on:
            return out
        for st in plated:
            a, b = st['t0'] - t0, st['t0'] + story_s - t0
            if b > 0 and a < L:
                if lay == 'window' or (lay == 'card' and ((preset['layouts'].get('card') or {}).get('window') or seg.get('window'))):
                    out.append({'png': st['plate_n'], 'x': st['nx'], 'y': st['ny'], 'a': a, 'b': b, 'fade': True})
                else:
                    out.append({'png': st['plate'], 'x': sx, 'y': sty, 'a': a, 'b': b, 'fade': True})
        if intro and t0 < i_end:   # плашка дня (заставка overlay): въезд слева в первом сегменте, уход растворением
            out.append({'png': intro['png'], 'x': sx, 'y': sty, 'a': -t0, 'b': i_end - t0, 'fade': True, 'slide': t0 < 0.05})
        if (preset.get('plates') or {}).get('chip') is False:      # «Автоматизация»: без значка канала в углу
            return out
        # значок: куски сегмента между началами сюжетов и концами плашек
        cuts = sorted({0.0, L} | {x for st in stories for x in (st['t0'] - t0, st['t0'] + story_s - t0) if 0 < x < L}
                      | ({i_end - t0} if 0 < i_end - t0 < L else set()))
        runs = []
        for a, b in zip(cuts, cuts[1:]):
            mid = t0 + (a + b) / 2
            if b - a < 1 / FPS or in_plate(mid):
                continue
            st = story_at(mid)
            png, cw = (st['chip'], st['cw']) if st else (assets['chip0'], assets['chip0_w'])
            if runs and runs[-1]['png'] == png and abs(runs[-1]['b'] - a) < 1e-6:
                runs[-1]['b'] = b
            else:
                runs.append({'png': png, 'x': W - side_x(preset, 30) - cw, 'y': top + 12, 'a': a, 'b': b})
        return out + runs
    return fn


# ---------- звук ----------
def loudness(path):
    r = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-i', path, '-af', 'loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json', '-f', 'null', '-'],
                       capture_output=True, text=True, timeout=1800)
    m = re.search(r'\{[^{}]*"input_i"[^{}]*\}', r.stderr or '', re.S)
    return json.loads(m.group(0)) if m else None


def loud_peak(path):
    """(громкость LUFS, истинный пик dBTP) готовой дорожки — ebur128, как у длинных."""
    r = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-v', 'info', '-i', path, '-map', '0:a:0', '-af', 'ebur128=peak=true', '-f', 'null', '-'],
                       capture_output=True, text=True, timeout=600)
    num = lambda rx: next((float(x) for x in reversed(re.findall(rx, r.stderr or '', re.M)) if x != '-inf'), None)
    return num(r'^\s*I:\s*(-?[\d.]+|-inf)\s*LUFS'), num(r'^\s*Peak:\s*(-?[\d.]+|-inf)\s*dBFS')


def tame_peak(mix, af, out, tp_max=-1.0, tries=3):
    """22.12 (задача 74): сжатие в AAC само поднимает пики (у длинных 22.12 +1,3 дБ), на громких местах это хрип. Мерим готовую дорожку:
    пик не выше −1 dBTP — не трогаем; выше — собираем ещё раз с лимитером, каждый раз ниже (не ниже −5 дБ). Берём, только если стало лучше."""
    i, tp = loud_peak(out)
    limit, fixes, tmp = -2.0, 0, out + '.tp.m4a'
    try:
        for _ in range(tries):
            if tp is None or tp <= tp_max or limit < -5:
                break
            lim = ',aresample=192000,alimiter=limit=%.4f:attack=1:release=60:level=0,aresample=%d' % (10 ** (limit / 20.0), SR)
            sh(['ffmpeg', '-y', '-v', 'error', '-i', mix, '-af', af + lim, '-c:a', 'aac', '-b:a', '160k', '-ar', str(SR), tmp])
            i2, tp2 = loud_peak(tmp)
            if tp2 is not None and tp2 < tp:
                os.replace(tmp, out)
                i, tp, fixes = i2, tp2, fixes + 1
            limit -= max(0.7, (tp2 if tp2 is not None else tp) - tp_max + 0.2)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return {'i_out': i, 'tp_out': tp, 'tp_fixes': fixes}


def beep_wav(ctx, total):
    """Писк одной дорожкой на местах мата (ctx['bleeps']) — по громкости ровно как голос."""
    import wave

    import mat
    import numpy as np
    try:
        lufs = float((loudness(ctx['host']) or {}).get('input_i') or -16)
    except Exception:  # noqa
        lufs = -16.0
    amp = min(0.5, 10 ** ((max(-40.0, lufs) + 3) / 20))        # синус: пик на 3 дБ выше своей громкости
    buf = np.zeros(int(total * SR) + 1, np.float32)
    for a, b in ctx['bleeps']:
        x, i = mat.bleep_tone(b - a)[:, 0] * amp, int(a * SR)
        n = min(len(x), len(buf) - i)
        if n > 0:
            buf[i:i + n] = x[:n]
    p = os.path.join(ctx['work'], 'beep.wav')
    with wave.open(p, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(buf, -1, 1) * 32767).astype('<i2').tobytes())
    return p


def build_audio(plan, ctx, total, out, hops=()):
    """Звук ролика: голос ведущего целиком + звук чужих видео на foreign_db (−22 дБ) под голосом, −14 LUFS в два прохода.
    hops — «Перелёт» (27.12): его звук; «Умный звук» (fx_smart_sound, mix.py) — под словами тихо, в паузе громче, иначе ровно на HOP_DB от голоса."""
    p = ctx['preset']
    db = float((p.get('rules') or {}).get('foreign_db', -22))
    lufs = float((p.get('rules') or {}).get('lufs', -14))
    hinfo = ctx['infos'].get(ctx['host']) or probe(ctx['host'])
    inputs = ['-i', ctx['host']] if hinfo.get('audio') else ['-f', 'lavfi', '-t', '%.3f' % total, '-i', f'anullsrc=r={SR}:cl=mono']
    mute, beep = '', None
    if ctx.get('bleeps'):       # 28.12 (задача 95): на мате голос молчит, вместо него писк — как у длинных
        import mat
        mute = mat.mute_expr(ctx['bleeps'])
        try:
            beep = beep_wav(ctx, total)
        except Exception as e:  # noqa — без писка: на мате просто тишина
            print('писк не вышел, на мате тишина:', str(e)[:300], flush=True)
    chains, labels = [f'[0:a]aresample={SR},aformat=channel_layouts=mono,apad,atrim=0:{total:.4f}{mute}[h]'], ['[h]']
    k = 1
    if beep:
        inputs += ['-i', beep]
        chains.append(f'[{k}:a]aresample={SR},aformat=channel_layouts=mono[f{k}]')
        labels.append(f'[f{k}]')
        k += 1
    for s in plan.get('segments') or []:
        ins = s.get('insert') or {}
        if ins.get('kind') != 'video' or ins.get('mute'):
            continue
        info = ctx['infos'].get(ins['path']) or {}
        if not info.get('audio'):
            continue
        L = float(s['t1']) - float(s['t0'])
        inputs += ['-ss', '%.3f' % float(ins.get('ss') or 0), '-t', '%.3f' % L, '-i', ins['path']]
        ms = int(round(float(s['t0']) * 1000))
        vdb = float(ins.get('audio_db', db))
        chains.append(f'[{k}:a]aresample={SR},aformat=channel_layouts=mono,afade=t=in:d=0.15,afade=t=out:st={max(0, L - 0.2):.3f}:d=0.2,'
                      f'volume={vdb}dB,adelay={ms}:all=1[f{k}]')
        labels.append(f'[f{k}]')
        k += 1
    nf, sound = k - 1 - (1 if beep else 0), None
    if hops and (plan.get('flags') or {}).get('fx_smart_sound'):
        try:
            fx, sound = smart_hops(plan, ctx, total, hops)
            inputs += ['-i', fx]
            chains.append(f'[{k}:a]aresample={SR},aformat=channel_layouts=mono[f{k}]')
            labels.append(f'[f{k}]')
            k, hops = k + 1, ()
        except Exception as e:  # noqa — не вышло: прежняя ровная громкость
            print('умный звук не вышел, громкость ровная:', str(e)[:300], flush=True)
            sound = {'error': str(e)[:200]}
    if hops:
        try:
            hdb = float((loudness(ctx['host']) or {}).get('input_i') or -16) + HOP_DB
        except Exception:  # noqa
            hdb = -16.0 + HOP_DB
        for h in hops:
            inputs += ['-i', h['wav']]
            hb = hdb - (SCENE_UNDER if h.get('scene') else 0)
            chains.append(f"[{k}:a]aresample={SR},aformat=channel_layouts=mono,volume={max(-60.0, min(0.0, hb)):.1f}dB,adelay={max(0, int(round(float(h['t0']) * 1000)))}:all=1[f{k}]")
            labels.append(f'[f{k}]')
            k += 1
    mix = os.path.join(ctx['work'], 'mix.wav')
    chains.append(''.join(labels) + (f'amix=inputs={len(labels)}:normalize=0:duration=first[a]' if len(labels) > 1 else 'anull[a]'))
    sh(['ffmpeg', '-y', '-v', 'error', *inputs, '-filter_complex', ';'.join(chains), '-map', '[a]', '-c:a', 'pcm_s16le', '-ar', str(SR), mix])
    m = loudness(mix)
    if m and m.get('input_i') not in (None, '-inf'):
        af = (f"loudnorm=I={lufs}:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}:"
              f"measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true,aresample={SR}")
    else:
        af = f'loudnorm=I={lufs}:TP=-1.5:LRA=11,aresample={SR}'
    sh(['ffmpeg', '-y', '-v', 'error', '-i', mix, '-af', af, '-c:a', 'aac', '-b:a', '160k', '-ar', str(SR), out])
    info = {'measured_i': (m or {}).get('input_i'), 'foreign': nf, 'sound': sound, 'bleeps': len(ctx.get('bleeps') or [])}
    try:
        info.update(tame_peak(mix, af, out))
    except Exception as e:  # noqa — звук уже собран, это только поправка пика: не вышла — ролик как раньше
        info['tp_error'] = str(e)[:200]
    return info


# ---------- «Перелёт» между сюжетами (27.12, задача 91; hop.py, переключатель fx_hop) ----------
SCENE_UNDER = 14.0      # «Сцены по словам» без умного звука: сцена идёт под речью целиком — ровно на столько тише перехода
HOP_DB = 0.0     # пик перехода относительно громкости голоса (LUFS): после выравнивания голос −14 LUFS, переход — пиком около −14 dBFS


def smart_hops(plan, ctx, total, hops):
    """Звук переходов одной дорожкой под голос ведущего (mix.py) → (файл, итог)."""
    import hop
    import mix
    import numpy as np
    import wave
    vo = mix.Voice.file(ctx['host'], words=[(float(w[0]), float(w[1])) for w in plan.get('words') or [] if isinstance(w, (list, tuple)) and len(w) >= 2])
    if vo.on.sum() < 5 * mix.HZ:
        raise RuntimeError('голоса в записи не слышно')
    n = int(total * mix.SR) + 1
    buf = np.zeros(n, np.float32)
    for h in hops:
        x, t0 = hop.load(h['wav']).mean(1), float(h['t0'])
        if t0 < 0:
            x, t0 = x[int(-t0 * mix.SR):], 0.0
        x, a = vo.fit(x, t0).mean(1), int(round(t0 * mix.SR))
        b = min(n, a + len(x))
        buf[a:b] += x[:max(0, b - a)]
    p = os.path.join(ctx['work'], 'fx.wav')
    with wave.open(p, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(mix.SR)
        w.writeframes((np.clip(buf, -1, 1) * 32767).astype('<i2').tobytes())
    return p, vo.info()


def group_cmd(files, g, d, q, at, n, out):
    """Группа кадров — одним чистовым проходом (28.12, задача 96): растворения внутри неё и прозрачные ролики «Перелёта» поверх. Раньше было
    до трёх сжатий подряд: кадр, потом группа, потом переход. files — [(файл, кадров, хвост)], g — номера кадров группы, q — [(с какого кадра
    ролика, переход)], at — с какого кадра ролика начинается группа, n — сколько в ней кадров. Кадр в кадр."""
    inp, fc, off, last = [], [], 0.0, 's0'
    for j, i in enumerate(g):
        inp += ['-i', files[i][0]]
        fc.append(f'[{j}:v]fps={FPS},settb=1/{FPS},format=yuv420p[s{j}]')
    for j in range(1, len(g)):
        off += files[g[j - 1]][1] / FPS
        fc.append(f'[{last}][s{j}]xfade=transition=fade:duration={d:.3f}:offset={off:.4f}[x{j}]')
        last = f'x{j}'
    for k, (f0, h) in enumerate(q):
        x = (f0 - at) / FPS - .008       # четверть кадра: округление времени не покажет один кадр перехода дважды
        inp += ['-threads', '1', '-i', h['mov']]
        fc += [f'[{len(g) + k}:v]format=yuva420p,settb=AVTB,setpts=PTS-STARTPTS+{x:.4f}/TB[h{k}]',
               f"[{last}][h{k}]overlay=eof_action=pass:enable='between(t,{x:.4f},{x + h['len']:.4f})'[o{k}]"]
        last = f'o{k}'
    return ['ffmpeg', '-y', '-v', 'error', *inp, '-filter_complex', ';'.join(fc), '-map', f'[{last}]', '-frames:v', str(n), '-an', *VENC, out]


# ---------- ролик целиком ----------
TAIL_MAX = 1.5   # на сколько секунд план может быть длиннее записи: столько тишины в конце просто не будет (24.12)


def _pic_sig(plan):
    """Отпечаток всего, что видно в кадре: по нему `sound_only` понимает, что готовая картинка — от этого же плана."""
    try:
        from mat import mask_mat
    except Exception:  # noqa
        mask_mat = str
    see = {k: plan.get(k) for k in ('segments', 'stories', 'preset', 'facts', 'keep', 'cover_lines', 'look', 'face')}
    see.update({k: plan[k] for k in ('tops', 'cam2') if plan.get(k)})
    see['words'] = [[w[0], w[1], mask_mat(w[2])] for w in plan.get('words') or [] if len(w) >= 3]
    see['flags'] = {k: v for k, v in (plan.get('flags') or {}).items() if k not in ('fx_bleep', 'fx_smart_sound')}
    return hashlib.sha1(json.dumps(see, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()


def _pic_was(work):
    try:
        with open(os.path.join(work, 'video.sig'), encoding='utf-8') as f:
            return f.read().strip()
    except OSError:
        return ''


def copy_look(src, proxy, info):
    """Губы в лёгкой копии — сразу после неё, пока расшифровка думает (сервер свободен): сам ролик потом сверяется с копией. Итог — copy_lips.json рядом с копией."""
    out = os.path.join(os.path.dirname(proxy), 'copy_lips.json')
    with contextlib.suppress(OSError):
        os.remove(out)
    try:
        import lips
        r = lips.copy_lag(proxy, src, (lips.small(PROXY_W, PROXY_H), lips.small(info['w'], info['h'])), info['duration'], audio_map(src)[:2] or ('-map', '0:a:0'),
                          spare_frames(['-i', src], info.get('fps'), info.get('duration')))
        with open(out, 'w', encoding='utf-8') as f:
            json.dump(r, f, ensure_ascii=False)
        print('губы в копии записи: сдвиг %d мс, мест %d из %d' % (r['lag'], r['ok'], r['n']), flush=True)
    except Exception as e:  # noqa — не посчиталось: ролик сверится с копией как есть
        print('губы в копии записи не сверились:', str(e)[:200], flush=True)


def final_look(out, segs, hmap, add, busy, ear_job):
    """Готовый ролик — глазами и ушами: губы в местах, где ведущий один в кадре; дорожку уже послушали рядом с картинкой. add — сколько ролика до первого слова (обложка).
    → {'stop', 'warn', 'lips', 'ears', 'secs'}."""
    import time

    import lips
    t0, res = time.time(), {'stop': [], 'warn': []}
    if hmap:
        spans = [(a / FPS + add, f / FPS, n / FPS) for a, f, n in hmap[1]]
        free = [q for s in segs if s['layout'] in ('host', 'close') and not s.get('insert') and s.get('cam') != 2 for q in lips.inside(spans, float(s['t0']) + add, float(s['t1']) + add)]
        P = lips.lips(out, hmap[0], lips.choose(lips.subtract(free, busy), 8), (lips.small(W, H), lips.small(PROXY_W, PROXY_H)), box=(.08, .2, .92, .6))
        base = 0
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError), open(os.path.join(os.path.dirname(hmap[0]), 'copy_lips.json'), encoding='utf-8') as f:
            base = int(json.load(f)['lag'])
        v = lips.verdict(P, base)
        res['stop'] += v.pop('stop')
        res['warn'] += v.pop('warn')
        res['lips'] = dict(v, copy_ms=base, spots=P)
    if ear_job is not None:
        try:
            e = ear_job.result()
            res['stop'] += e.pop('stop', [])
            res['warn'] += e.pop('warn', [])
            res['ears'] = e
        except Exception as e:  # noqa — не послушалось: ролик как был
            res['ears'] = {'error': str(e)[-200:]}
    return dict(res, secs=round(time.time() - t0, 1))


def screen_note(folder, rows, secs):
    """29.12 (задача 97): что и когда стояло на экране готового ролика — [[с, по, вид, сцена, метка], …] в out/screen.json. По нему Студия
    считает, под какими вставками зрители уходят, а под какими остаются (studio/app/whatworks.py). Не записалось — ролику всё равно."""
    try:
        p = os.path.join(folder, 'screen.json')
        on_ = [[round(float(a), 2), round(float(b), 2), str(k or ''), str(sc or ''), str(m or '')] for a, b, k, sc, m in rows if float(b) > float(a)]
        with open(p + '.tmp', 'w', encoding='utf-8') as f:
            json.dump({'v': 1, 'len': round(float(secs), 2), 'on': sorted(on_)}, f, ensure_ascii=False)
        os.replace(p + '.tmp', p)
        return len(on_)
    except Exception as e:  # noqa
        print('что было на экране, не записалось:', str(e)[:200], flush=True)
        return 0


def render(plan, work, out, vf_pre='', progress=None):
    """Монтажный план → готовый ролик 1080×1920. Возвращает итог: длина, проверка плана, сколько сегментов, время сборки."""
    import time
    t_start = time.time()
    os.makedirs(work, exist_ok=True)
    preset = load_preset(plan.get('preset'))
    chk = check_plan(plan, preset)
    if not chk['ok']:
        raise VerticalError('план не прошёл проверку: ' + '; '.join(chk['errors'][:5]))
    flags = plan.get('flags') or {}
    on = lambda k, d=True: bool(flags.get(k, d))  # noqa: E731
    segs = sorted(plan['segments'], key=lambda s: float(s['t0']))
    for s in segs:       # 24.12 (задача 83): границы планов — на сетку кадров один раз для всего ролика; раньше длина округлялась у каждого
        s['t0'], s['t1'] = grid(s['t0']), grid(s['t1'])      # отдельно, и картинка отставала от голоса — до 0,2 с к концу
    total = float(segs[-1]['t1'])
    host = plan.get('host_cut')
    face = plan.get('face')
    # 28.12 (задача 95): картинка та же, меняется только звук — готовая картинка прошлой сборки, минута вместо двенадцати. Нет её или другой длины — собираем всё
    video, kept = os.path.join(work, 'video.mp4'), False
    was = next((q for q in (os.path.join(work, 'host_cut.wav'), os.path.join(work, 'host_cut.mkv')) if os.path.isfile(q)), None)
    if plan.get('sound_only') and not host and plan.get('audio') != 'host' and os.path.isfile(video) and was:
        kept = abs(round(probe(video)['duration'] * FPS) - frames(total)) <= 1 and _pic_was(work) in ('', _pic_sig(plan))
    if not kept:
        with contextlib.suppress(OSError):
            os.remove(os.path.join(work, 'video.sig'))
    hmap, pic = None, None      # откуда план берёт кадры ведущего: прямо из копии записи; сколько кадров там есть
    if kept:
        host = was
        face = face or ((plan.get('prepared') or {}).get('face') if on('fx_v_face') else None)
    if not host:
        src = plan['host']
        prep = plan.get('prepared') or prepare(src, work, vf_pre)
        face = face or (prep.get('face') if on('fx_v_face') else None)
        keep = plan.get('keep') or [[0, probe(prep['proxy'])['duration']]]
        for old in ('host_cut.wav', 'host_cut.mkv'):
            with contextlib.suppress(OSError):
                os.remove(os.path.join(work, old))
        if DIRECT and probe(prep['proxy']).get('audio'):
            hmap, have = host_map(keep), video_frames(prep['proxy'])
            pic = sum(max(0, min(n, have - f_)) for _a, f_, n in hmap)
            host, hmap = cut(prep['proxy'], keep, os.path.join(work, 'host_cut.wav')), (prep['proxy'], hmap)
        else:
            host = cut(prep['proxy'], keep, os.path.join(work, 'host_cut.mkv'))
    infos = {host: probe(host)}
    for s in segs:
        pth = (s.get('insert') or {}).get('path')
        if pth and pth not in infos:
            if not os.path.exists(pth):
                raise VerticalError(f'нет файла вставки: {pth}')
            infos[pth] = probe(pth)
    hd = pic / FPS if pic is not None else infos[host].get('duration') or 0      # звук короче — в конце тишина, а кадров взять негде
    trimmed = 0.0
    if hd and hd + 0.2 < total:
        end = int(hd * FPS) / FPS
        if total - hd > TAIL_MAX or end - float(segs[-1]['t0']) < 0.5:   # не хватает заметного куска — это уже не хвост, а ошибка плана
            raise VerticalError(f'ролик ведущего {hd:.1f} с короче плана {total:.1f} с')
        trimmed, segs[-1]['t1'], total = round(total - end, 3), end, end   # весь голос на месте: отрезаем только то, чего в записи нет
    assets = build_assets(plan, preset, os.path.join(work, 'gfx'))
    hops, hop_info = [], None
    if on('fx_hop', False) and plan.get('audio') != 'host' and len(plan.get('stories') or []) > 1:
        t_h = time.time()
        try:      # 27.12: не вышло — сюжеты с плашкой, как раньше
            import hop
            hops = hop.short_clips(plan['stories'], HOP_CACHE() if HOP_CACHE else os.path.join(work, 'hop'))
            by_t = {round(float(plan['stories'][h['story']]['t0']), 3) for h in hops}
            for s in assets['stories']:
                s['hop'] = round(s['t0'], 3) in by_t
            hop_info = {'n': len(hops), 'secs': round(time.time() - t_h, 1), 'places': [[h['title'][:60], h['place']] for h in hops]}
            print('«Перелёт» коротких:', hop_info, flush=True)
        except Exception as e:  # noqa
            hops, hop_info = [], {'n': 0, 'error': str(e)[-300:]}
            print('«Перелёт» коротких не вышел, ставлю плашки:', str(e)[-300:], flush=True)
    snd, scene_info = [], None
    if on('fx_scenes', False) and plan.get('facts') and plan.get('audio') != 'host':
        try:      # 27.12 (задача 92): карта, цифра и цитата — живой сценой, её моменты на словах; не вышло — карточка, как раньше
            import sceny
            ss_ = float((preset.get('plates') or {}).get('story_s', 2.6))
            sy_ = int((preset.get('plates') or {}).get('story_y', int((preset.get('safe') or {}).get('top', 288)) + 12))
            new = [dict(s) for s in segs]
            snd, scene_info = sceny.put(new, plan, os.path.join(work, 'scenes'), check=lambda q: check_plan(dict(plan, segments=q), preset)['ok'],
                                        plates=[(s['t0'], s['t0'] + ss_, sy_ + s['ph']) for s in assets['stories'] if not s.get('hop')] if on('fx_v_plates') else ())
            for s in new:
                pth = (s.get('insert') or {}).get('path')
                if pth and pth not in infos:
                    infos[pth] = probe(pth)
            segs = new
            print('сцены по словам:', scene_info, flush=True)
        except Exception as e:  # noqa
            snd, scene_info = [], {'n': 0, 'error': str(e)[-300:]}
            print('сцены по словам не вышли, стоят карточки:', str(e)[-300:], flush=True)
    if on('fx_v_plates'):
        lower_cards(segs, preset, assets, infos, os.path.join(work, 'gfx'))
    said = [w for w in plan.get('words') or [] if len(w) >= 3]
    bleeps = []
    if on('fx_bleep', False) and plan.get('audio') != 'host':      # 28.12 (задача 95): мат — как у длинных: в звуке писк, в субтитрах звёздочки
        try:
            import mat
            bleeps = mat.mat_spans([[float(w[0]) * 1000, float(w[1]) * 1000, w[2]] for w in said])
            if bleeps:
                try:      # слово в расшифровке бывает длиннее, чем звучит: писк — только пока слышен голос
                    import mix
                    bleeps = mat.tight(bleeps, mix._pcm(host), mix.VSR)
                except Exception as e:  # noqa — не прочиталось: писк на всё слово, как в расшифровке
                    print('писк по голосу не уточнился:', str(e)[:200], flush=True)
            said = [[w[0], w[1], mat.mask_mat(w[2])] + list(w[3:]) for w in said]
        except Exception as e:  # noqa — не вышло: ролик без писка, но собран
            print('мат не запикался:', str(e)[:300], flush=True)
    ctx = {'preset': preset, 'host': host, 'host_map': hmap, 'cam2': plan.get('cam2') or None, 'face': face if on('fx_v_face') else None, 'infos': infos, 'work': work, 'assets': assets,
           'size': (infos[host]['w'], infos[host]['h']) if plan.get('wide') and infos[host].get('w') else None, 'ass_full': plan.get('ass'), 'ass_by': plan.get('ass_by') or {},
           'words': said, 'bleeps': bleeps,
           'cues': cues(said, **_cue_args(preset)),
           'word_hl': on('fx_v_word_hl') and bool((preset.get('subs') or {}).get('word_hl', True)),
           'motion': True, 'overlays_for': overlays_fn(plan, preset, assets, on('fx_v_plates'))}
    trans_on = on('fx_v_transitions')
    d = float((preset.get('transitions') or {}).get('d', 0.25))
    soft = [i > 0 and trans_on and (s.get('trans') or ('fade' if s.get('insert') and s['layout'] != segs[i - 1]['layout'] and
                                                         (preset.get('transitions') or {}).get('insert_in') == 'fade' else 'cut')) != 'cut'
            for i, s in enumerate(segs)]
    # 28.12 (задача 96): звук — рядом с картинкой, как у длинных: он считается на одном ядре, и остальные три его ждали
    audio, snd_job, ear_job, side = os.path.join(work, 'audio.m4a'), None, None, None
    if plan.get('audio') != 'host':
        side = ThreadPoolExecutor(1, thread_name_prefix='sound')
        snd_job = side.submit(build_audio, plan, ctx, total, audio, list(hops) + snd)
        state = EARS() if EARS and LOOK and said else ''
        if state:
            ic_ = intro_cfg(plan, preset) or {}
            add_ = frames(float(ic_.get('cover_s' if ic_.get('style') == 'cover' else 'stamp_s') or .8)) / FPS if ic_.get('style') in ('cover', 'stamp') else 0.0

            def listen(snd_=snd_job, a=audio):
                import lips
                snd_.result()
                return lips.ears(a, said, total, work, state, bleeps, add_)
            ear_job = side.submit(listen)
        side.shutdown(wait=False)
    # хвост растворения не должен выходить за конец ролика ведущего и быть длиннее следующего сегмента
    files, groups = [], []
    if not kept:
        for i, s in enumerate(segs):
            L = float(s['t1']) - float(s['t0'])
            tail = d if (i + 1 < len(segs) and soft[i + 1] and float(segs[i + 1]['t1']) - float(segs[i + 1]['t0']) > d + 0.1) else 0.0
            if i + 1 < len(segs) and soft[i + 1] and not tail:
                soft[i + 1] = False
            files.append((os.path.join(work, 'seg_%03d.mp4' % i), frames(L), frames(tail), frames(L + tail)))
        # группы по растворениям → xfade; между группами — склейка без пережатия
        cur = [0]
        for i in range(1, len(segs)):
            if soft[i]:
                cur.append(i)
            else:
                groups.append(cur)
                cur = [i]
        groups.append(cur)
        todo, at = [], 0
        for g in groups:        # какие переходы накрывают группу: сегмент без хвоста в конце группы и одиночный — ровно своей длины, хвосты внутри съест xfade
            n = sum(files[i][1] for i in g)
            todo.append((g, at, n, [(frames(h['t0']), h) for h in hops if frames(h['t0']) < at + n and frames(h['t0']) + frames(h['len']) > at]))
            at += n
        again, left = {i for g, _a, _n, q in todo if len(g) > 1 or q for i in g}, [len(segs)]

        def shoot(i):
            sh(seg_cmd(segs[i], ctx, files[i][3] / FPS, files[i][0], VMID + ['-g', '60', '-r', str(FPS)] if i in again else None))
            left[0] -= 1
            if progress:
                progress(len(segs) - left[0], len(segs))
        with ThreadPoolExecutor(JOBS, thread_name_prefix='seg') as ex:
            list(ex.map(shoot, range(len(segs))))
        parts = []
        for gi, (g, at, n, q) in enumerate(todo):
            if len(g) == 1 and not q:
                parts.append(files[g[0]][0])
                continue
            parts.append(os.path.join(work, 'grp_%03d.mp4' % gi))
            sh(group_cmd(files, g, d, q, at, n, parts[-1]))
        lst = os.path.join(work, 'concat.txt')
        with open(lst, 'w') as f:
            for pth in parts:
                f.write("file '%s'\n" % pth.replace("'", "'\\''"))
        sh(['ffmpeg', '-y', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', video])
        with open(os.path.join(work, 'video.sig'), 'w', encoding='utf-8') as f:
            f.write(_pic_sig(plan))
    if plan.get('audio') == 'host':     # звук уже собран (шортс из длинного: чистка, писк, громкость) — берём как есть
        audio, a_info = host, {'host': True}
    else:
        try:
            a_info = snd_job.result()
        except Exception as e:  # noqa — рядом с картинкой не вышло: считаем сейчас, как раньше
            print('звук рядом с картинкой не собрался, считаю после неё:', str(e)[:300], flush=True)
            a_info = build_audio(plan, ctx, total, audio, list(hops) + snd)
    ic = intro_cfg(plan, preset)
    intro_res = None
    max_total = float((preset.get('rules') or {}).get('max_total_s', 179))   # YouTube Shorts — до 3:00; запись 2:55 + обложка 1 с проходит
    if ic and ic['style'] in ('stamp', 'cover') and total + frames(float(ic.get('cover_s' if ic['style'] == 'cover' else 'stamp_s') or 0.8)) / FPS > max_total:
        intro_res = {'style': ic['style'], 'skipped': f'ролик {total:.1f} с — с заставкой вышло бы длиннее {max_total:.0f} с'}
        ic = None
    if ic and ic['style'] in ('stamp', 'cover'):   # штамп дня / обложка до первого кадра: видео склейкой без пережатия, звук — писк + голос
        ss_ = frames(float(ic.get('cover_s' if ic['style'] == 'cover' else 'stamp_s') or 0.8)) / FPS
        try:
            png = os.path.join(work, 'gfx', 'intro_stamp.png')
            if ic['style'] == 'cover':
                ph = None if ic.get('variant') == 'brand' else _cover_photo(plan, hmap[0] if hmap else host, os.path.join(work, 'gfx'),
                                                                            host_ok=(preset.get('intro') or {}).get('badge') != 'pill')
                cover_png(png, preset, ic, _cover_lines(plan, ic), ph)
                ic['variant'] = 'photo' if ph else 'brand'
            else:
                intro_png(png, preset, ic, full=True)
            stamp = intro_stamp(png, ss_, os.path.join(work, 'intro_stamp.mp4'))
            lst2 = os.path.join(work, 'concat_intro.txt')
            with open(lst2, 'w') as f:
                f.write("file '%s'\nfile '%s'\n" % (stamp.replace("'", "'\\''"), video.replace("'", "'\\''")))
            video2 = os.path.join(work, 'video_intro.mp4')
            sh(['ffmpeg', '-y', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', lst2, '-c', 'copy', video2])
            audio2 = os.path.join(work, 'audio_intro.m4a')
            sh(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-t', '%.3f' % ss_, '-i',
                f'sine=frequency=1250:sample_rate=48000:duration={ss_:.3f},volume=0.22,afade=t=out:st=0.03:d={max(0.1, ss_ - 0.2):.3f},'
                f'apad=whole_dur={ss_:.3f},aformat=channel_layouts=stereo', '-i', audio,
                '-filter_complex', '[0:a]aformat=sample_rates=48000:channel_layouts=stereo[a0];[1:a]aformat=sample_rates=48000:channel_layouts=stereo[a1];'
                '[a0][a1]concat=n=2:v=0:a=1[a]', '-map', '[a]', '-c:a', 'aac', '-b:a', '192k', audio2])
            video, audio, total = video2, audio2, total + ss_
            intro_res = {'style': ic['style'], 'seconds': round(ss_, 3), 'png': png, 'variant': ic.get('variant')}
        except Exception as e:  # noqa — штамп не собрался: ролик без него, причина в итоге
            intro_res = {'style': ic['style'], 'error': str(e)[-200:]}
    elif ic:
        intro_res = {'style': 'overlay', 'seconds': round(float((assets.get('intro') or {}).get('end') or 0), 3)}
    sh(['ffmpeg', '-y', '-v', 'error', '-i', video, '-i', audio, '-map', '0:v', '-map', '1:a', '-c', 'copy', '-t', '%.3f' % total,
        '-movflags', '+faststart', out])
    fin = probe(out)
    try:
        lead = float((intro_res or {}).get('seconds') or 0) if (intro_res or {}).get('style') in ('stamp', 'cover') else 0.0
        screen_note(os.path.dirname(out), [(s['t0'] + lead, s['t1'] + lead, 'scene' if i.get('scene') else i.get('kind'), i.get('scene'), i.get('marker')) for s in segs for i in [s.get('insert')] if i]
                    + [(float(x['t0']) + lead, float(x['t0']) + lead + 1.0, 'chapter', '', '') for x in (plan.get('stories') or [])[1:] if x.get('t0') is not None], fin['duration'])
    except Exception as e:  # noqa — статистика подождёт, ролик готов
        print('что было на экране, не собралось:', str(e)[:200], flush=True)
    seen = None
    if LOOK and plan.get('audio') != 'host':
        try:
            add = float((intro_res or {}).get('seconds') or 0) if (intro_res or {}).get('style') in ('stamp', 'cover') else 0.0
            ps = float((preset.get('plates') or {}).get('story_s', 2.6))
            busy = [(s['t0'] + add, s['t0'] + ps + add) for s in assets.get('stories') or []] + [(h['t0'] + add, h['t0'] + h['len'] + add) for h in hops] + \
                   [(a + add, b + add) for a, b in bleeps] + [(0.0, float((assets.get('intro') or {}).get('end') or 0) + .3)]
            seen = final_look(out, segs, hmap, add, busy, ear_job)
            print('готовый ролик глазами и ушами:', json.dumps({k: v for k, v in seen.items() if k in ('stop', 'warn', 'secs')}, ensure_ascii=False), flush=True)
        except Exception as e:  # noqa — не вышло: ролик как был
            print('готовый ролик не проверился:', str(e)[:300], flush=True)
            seen = {'error': str(e)[:300]}
    tgt = float((preset.get('rules') or {}).get('target_s', 170))
    tol = float((preset.get('rules') or {}).get('tolerance_s', 5))
    body = fin['duration'] - float((intro_res or {}).get('seconds') or 0 if (intro_res or {}).get('style') in ('stamp', 'cover') else 0)   # длину сюжетов судим без заставки
    return {'ok': True, 'out': out, 'duration': round(fin['duration'], 3), 'segments': len(segs), 'groups': len(groups),
            'soft_cuts': sum(1 for x in soft if x), 'check': chk, 'audio': a_info,
            'sound_only': kept or None, 'file_check': seen,
            'len_ok': (abs(body - tgt) <= tol + 1e-6 and fin['duration'] <= max_total + 0.05) if on('fx_v_len_check') else None,
            'face': ctx['face'], 'tail_trim': trimmed or None, 'intro': intro_res, 'hop': hop_info, 'scenes': scene_info, 'look': dict(look(plan, preset), **({'intro': intro_res.get('variant')} if (intro_res or {}).get('variant') else {})),
            'seconds': round(time.time() - t_start, 1)}


def _cue_args(preset):
    s = preset.get('subs') or {}
    return {'max_chars': int(s.get('max_chars', 24)), 'max_lines': int(s.get('max_lines', 2)), 'max_s': float(s.get('max_cue_s', 3.2))}


# ---------- кадр шаблона (макеты на согласование, шаг 2) ----------
def still(plan, work, t, out_png):
    """Один кадр готового монтажа в момент t (сек ролика) — без сборки всего ролика: только свой сегмент."""
    preset = load_preset(plan.get('preset'))
    segs = sorted(plan['segments'], key=lambda s: float(s['t0']))
    s = next((x for x in segs if float(x['t0']) <= t < float(x['t1'])), segs[-1])
    host = plan.get('host_cut') or plan['host']
    infos = {host: probe(host)}
    for x in segs:
        pth = (x.get('insert') or {}).get('path')
        if pth and pth not in infos:
            infos[pth] = probe(pth)
    assets = build_assets(plan, preset, os.path.join(work, 'gfx'))
    lower_cards([s], preset, assets, infos, os.path.join(work, 'gfx'))
    ctx = {'preset': preset, 'host': host, 'face': plan.get('face'), 'infos': infos, 'work': work, 'assets': assets,
           'cues': cues(plan.get('words') or [], **_cue_args(preset)), 'word_hl': True, 'motion': True,
           'overlays_for': overlays_fn(plan, preset, assets, True)}
    L = float(s['t1']) - float(s['t0'])
    tmp = os.path.join(work, 'still_seg.mp4')
    sh(seg_cmd(s, ctx, L, tmp))
    sh(['ffmpeg', '-y', '-v', 'error', '-ss', '%.3f' % max(0, t - float(s['t0'])), '-i', tmp, '-frames:v', '1', out_png])
    return out_png


# ---------- вид коротких на настоящем фото (19.12, вкладка Студии «🎨 Вид») ----------
LOOK_NAMES = {'photo': 'Заставка: фото сюжета', 'brand': 'Заставка: фирменная', 'red': 'Плашка: красная', 'white': 'Плашка: белая',
              'dark': 'Плашка: тёмная'}


def _photo_frame(photo, work):
    """Картинка для превью: фото как есть, у видео — кадр на 1-й секунде."""
    if os.path.splitext(str(photo or ''))[1].lower() in VIDEO_EXT:
        out = os.path.join(work, 'looks_frame.jpg')
        sh(['ffmpeg', '-y', '-v', 'error', '-ss', '1.0', '-i', photo, '-frames:v', '1', '-q:v', '3', out], timeout=120)
        return out
    return photo


def looks(work, preset=None, photo=None, lines=None, date='', title=''):
    """Лист «как будут выглядеть короткие» на фото выпуска: обе заставки и три стиля плашки сюжета (поверх того же фото, со
    значком «● БЕЗ СКАЗОК 1/5»). Ничего не публикует и выпуски не трогает — только картинки в work."""
    from PIL import Image, ImageDraw, ImageEnhance
    p = load_preset(preset)
    os.makedirs(work, exist_ok=True)
    ph = _photo_frame(photo, work) if photo and os.path.exists(photo) else None
    cfg = dict(INTRO_DEF, **{k: v for k, v in (p.get('intro') or {}).items() if v not in (None, '')})
    cfg['date'] = str(date or date_text({}))
    ln = [str(x).upper() for x in (lines or []) if str(x or '').strip()][:2] or [str(cfg.get('title') or INTRO_DEF['title']).upper()]
    out = {}
    for var in INTRO_VARIANTS:
        fp = os.path.join(work, f'look_cover_{var}.png')
        cover_png(fp, p, dict(cfg, variant=var), ln, ph if var == 'photo' else None)
        out[var] = fp
    if ph:
        bg = Image.open(ph).convert('RGB')
        k = max(W / bg.width, H / bg.height)
        bg = bg.resize((int(bg.width * k) + 1, int(bg.height * k) + 1), Image.LANCZOS)
        x0, y0 = (bg.width - W) // 2, max(0, (bg.height - H) // 3)
        bg = ImageEnhance.Brightness(bg.crop((x0, y0, x0 + W, y0 + H))).enhance(0.8)
    else:
        bg = Image.open(out['brand']).convert('RGB')
    sx = side_x(p)
    top = int((p.get('safe') or {}).get('top', 288))
    sty = int((p.get('plates') or {}).get('story_y', top + 12))
    head = str(title or ln[0]).strip()
    for st in PLATE_STYLES:   # плашка первого сюжета поверх фото (в ролике она висит первые 2,6 с сюжета)
        im = bg.copy().convert('RGBA')
        pp = os.path.join(work, f'look_plate_{st}.png')
        plate_png(pp, p, 1, 5, head[:60], st, str(cfg['date']).upper())
        im.alpha_composite(Image.open(pp).convert('RGBA'), (sx, sty))
        fp = os.path.join(work, f'look_plate_{st}_frame.png')
        im.convert('RGB').save(fp)
        out[st] = fp
    # лист: пять кадров в ряд с подписями
    tw, th, pad = 360, 640, 18
    order = list(INTRO_VARIANTS) + list(PLATE_STYLES)
    sheet = Image.new('RGB', (pad + len(order) * (tw + pad), th + 2 * pad + 56), (24, 24, 24))
    dr = ImageDraw.Draw(sheet)
    for i, key in enumerate(order):
        x = pad + i * (tw + pad)
        sheet.paste(Image.open(out[key]).convert('RGB').resize((tw, th), Image.LANCZOS), (x, pad))
        dr.text((x, pad + th + 14), LOOK_NAMES[key], font=pil_font(24, 'bold'), fill=(255, 255, 255))
    sp = os.path.join(work, 'looks_sheet.png')
    sheet.save(sp)
    out['sheet'] = sp
    out['has_photo'] = bool(ph)
    return out


# ---------- пример: эталонный ролик и макеты без настоящей записи ----------
def sample_assets(work, host_png=None, seconds=24.0):
    """Заготовки для эталонного ролика и макетов: «ведущий» (картинка-заглушка или кадр Алекса — host_png), фото 16:9,
    видео 16:9 со звуком, длинный скрин, карточки 9:16. Всё рисуется здесь же — без сети."""
    from PIL import Image, ImageDraw, ImageFilter
    os.makedirs(work, exist_ok=True)
    out = {}
    hp = os.path.join(work, 'host.png')
    if host_png and os.path.exists(host_png):
        im = Image.open(host_png).convert('RGB')
        r = im.width / im.height
        if abs(r - 9 / 16) > 0.01:   # горизонтальный кадр длинных — вырезаем середину 9:16
            nw = int(im.height * 9 / 16)
            im = im.crop(((im.width - nw) // 2, 0, (im.width - nw) // 2 + nw, im.height))
        im.resize((PROXY_W, PROXY_H), Image.LANCZOS).save(hp)
        face = None
    else:
        im = Image.new('RGB', (PROXY_W, PROXY_H), (58, 64, 74))
        dr = ImageDraw.Draw(im)
        for y in range(PROXY_H):   # стена: мягкий градиент
            c = int(70 - 22 * y / PROXY_H)
            dr.line((0, y, PROXY_W, y), fill=(c + 8, c + 12, c + 20))
        dr.rectangle((0, int(PROXY_H * .62), PROXY_W, PROXY_H), fill=(46, 52, 62))
        cx, ey, fh = PROXY_W / 2, PROXY_H * 0.34, PROXY_H * 0.15
        dr.ellipse((cx - 560, ey + 0.62 * fh, cx + 560, ey + 0.62 * fh + 1500), fill=(36, 48, 66))           # плечи, пиджак
        dr.polygon([(cx - 120, ey + 0.62 * fh), (cx + 120, ey + 0.62 * fh), (cx, ey + 0.62 * fh + 260)], fill=(230, 230, 230))  # рубашка
        dr.rectangle((cx - 70, ey + 0.35 * fh, cx + 70, ey + 0.75 * fh), fill=(196, 160, 132))              # шея
        dr.ellipse((cx - 0.36 * fh, ey - 0.42 * fh, cx + 0.36 * fh, ey + 0.58 * fh), fill=(214, 178, 150))  # лицо
        dr.chord((cx - 0.38 * fh, ey - 0.52 * fh, cx + 0.38 * fh, ey + 0.05 * fh), 180, 360, fill=(60, 44, 36))  # волосы
        for sx in (-1, 1):
            dr.ellipse((cx + sx * 0.14 * fh - 16, ey - 10, cx + sx * 0.14 * fh + 16, ey + 10), fill=(40, 40, 40))
        dr.arc((cx - 70, ey + 0.22 * fh, cx + 70, ey + 0.32 * fh + 30), 15, 165, fill=(150, 90, 80), width=8)
        f = pil_font(54, 'bold')
        dr.text((cx, PROXY_H * 0.92), 'ЗДЕСЬ БУДЕШЬ ТЫ', font=f, fill=(150, 160, 175), anchor='mm')
        im = im.filter(ImageFilter.GaussianBlur(1.2))
        im.save(hp)
        face = {'cx': 0.5, 'ey': 0.34, 'fh': 0.15, 'found': True}
    hv = os.path.join(work, 'host.mkv')   # «запись»: картинка с лёгким покачиванием и голосом-тоном
    sh(['ffmpeg', '-y', '-v', 'error', '-loop', '1', '-framerate', str(FPS), '-t', '%.2f' % seconds, '-i', hp,
        '-f', 'lavfi', '-t', '%.2f' % seconds, '-i', f'sine=f=180:r={SR},volume=0.3,tremolo=f=4:d=0.7',
        '-vf', f"scale={PROXY_W + 24}:{PROXY_H + 42},crop={PROXY_W}:{PROXY_H}:'12+10*sin(t*0.9)':'20+16*sin(t*0.7)',format=yuv420p",
        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-g', '30', '-c:a', 'pcm_s16le', '-shortest', hv])
    out['host'], out['face'], out['host_png'] = hv, face, hp
    ph = os.path.join(work, 'photo.jpg')   # «фото с места»: небо, дым, здание
    im = Image.new('RGB', (1600, 900), (120, 140, 160))
    dr = ImageDraw.Draw(im)
    for y in range(900):
        dr.line((0, y, 1600, y), fill=(int(150 - 60 * y / 900), int(160 - 50 * y / 900), int(175 - 40 * y / 900)))
    dr.rectangle((200, 420, 760, 900), fill=(70, 66, 62))
    dr.rectangle((820, 300, 1300, 900), fill=(84, 80, 76))
    for x in range(240, 740, 70):
        for y in range(460, 880, 80):
            dr.rectangle((x, y, x + 36, y + 44), fill=(200, 190, 140))
    dr.ellipse((900, 120, 1400, 520), fill=(60, 60, 64))
    im = im.filter(ImageFilter.GaussianBlur(1.5))
    im.save(ph, quality=90)
    out['photo'] = ph
    vv = os.path.join(work, 'event.mp4')   # «видео события» 16:9 со своим звуком
    sh(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-t', '12', '-i', 'testsrc2=s=1280x720:r=30', '-f', 'lavfi', '-t', '12', '-i', f'anoisesrc=r={SR}:a=0.4',
        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '23', '-c:a', 'aac', '-shortest', vv])
    out['video'] = vv
    sc = os.path.join(work, 'screen.png')   # длинный скрин поста Telegram
    im = Image.new('RGB', (1080, 2600), (24, 33, 44))
    dr = ImageDraw.Draw(im)
    dr.rounded_rectangle((40, 40, 1040, 2560), radius=30, fill=(33, 46, 60))
    f1, f2 = pil_font(44, 'bold'), pil_font(40, 'semi')
    dr.text((80, 90), 'Новости · канал', font=f1, fill=(120, 190, 255))
    y = 180
    txt = ('По данным источника, ночью в районе моста зафиксировано несколько попаданий. Движение поездов остановлено, '
           'на месте работают экстренные службы. ') * 6
    for ln in _wrap(txt, f2, 900, dr, 40):
        dr.text((80, y), ln, font=f2, fill=(230, 235, 240))
        y += 58
    im.save(sc)
    out['screen'] = sc
    preset = default_preset()
    out['card_quote'] = card_png(os.path.join(work, 'card_quote.png'), preset, 'quote',
                                 {'text': 'Мы не будем вести переговоры, пока продолжаются удары по городам', 'author': 'министр, 18 декабря', 'source': 'Reuters'})
    out['card_number'] = card_png(os.path.join(work, 'card_number.png'), preset, 'number',
                                  {'value': '730 000', 'label': 'украинцев могут получить гражданство Германии', 'source': 'Spiegel'})
    return out


def sample_plan(a, seconds=24.0):
    """Эталонный план ~24 с со всеми шаблонами и обоими переходами (шаг 3: «эталонный 20-секундный ролик со всеми шаблонами»)."""
    words_txt = ('Главное за день за три минуты. Ночью снова атаковали Крымский мост. Видно несколько попаданий по арке. '
                 'Поезда остановлены до утра. Вот как это выглядело. Германия упрощает гражданство. Это касается семисот тысяч украинцев. '
                 'Моё мнение простое: это надолго. Полный разбор в длинном выпуске.').split()
    step = seconds / len(words_txt)
    words = [[round(i * step + 0.03, 3), round((i + 0.86) * step, 3), w] for i, w in enumerate(words_txt)]
    segs = [
        {'t0': 0.0, 't1': 3.0, 'layout': 'host'},
        {'t0': 3.0, 't1': 6.5, 'layout': 'split', 'insert': {'path': a['photo'], 'kind': 'image', 'source': 'Telegram · Крымский мост'}},
        {'t0': 6.5, 't1': 9.5, 'layout': 'voice', 'insert': {'path': a['video'], 'kind': 'video', 'source': 'Труха', 'ss': 1.0}},
        {'t0': 9.5, 't1': 12.5, 'layout': 'window', 'insert': {'path': a['screen'], 'kind': 'screenshot', 'source': 't.me/news'}},
        {'t0': 12.5, 't1': 15.5, 'layout': 'host'},
        {'t0': 15.5, 't1': 18.5, 'layout': 'card', 'insert': {'path': a['card_number'], 'kind': 'card'}},
        {'t0': 18.5, 't1': 21.5, 'layout': 'close'},
        {'t0': 21.5, 't1': seconds, 'layout': 'host'},
    ]
    preset = default_preset()
    preset['rules']['target_s'], preset['rules']['tolerance_s'] = seconds, 1
    return {'host_cut': a['host'], 'face': a['face'], 'segments': segs, 'words': words,
            'stories': [{'t0': 3.0, 'title': 'Удар по Крымскому мосту'}, {'t0': 12.5, 'title': 'Гражданство Германии'}],
            'preset': preset, 'flags': {}, 'day': '2026-12-19'}   # день — постоянный: вид «по дням» (look) у эталона не меняется


MOCKUP_AT = {'host': 1.6, 'split': 4.2, 'voice': 8.0, 'window': 11.0, 'card': 17.0, 'close': 20.0}


def mockups(work, host_png=None, preset=None):
    """Макеты шести шаблонов (шаг 2): кадр каждого шаблона на заглушке или на кадре ведущего + лист «все шесть рядом»."""
    from PIL import Image, ImageDraw
    a = sample_assets(os.path.join(work, 'src'), host_png)
    plan = sample_plan(a)
    if preset:
        plan['preset'] = _merge(plan['preset'], preset)
    if not a['face']:
        plan['face'] = detect_face(a['host']) or None
    out = {}
    p = load_preset(plan['preset'])
    for k, t in MOCKUP_AT.items():
        png = os.path.join(work, f'layout_{k}.png')
        still(plan, os.path.join(work, 'tmp_' + k), t, png)
        out[k] = png
    # лист: шесть кадров с подписями и красными зонами интерфейса площадок
    tw, th, pad = 360, 640, 28
    sheet = Image.new('RGB', (pad + 3 * (tw + pad), 110 + 2 * (th + 90)), (16, 16, 18))
    dr = ImageDraw.Draw(sheet)
    dr.text((pad, 34), 'Короткие новости — 6 шаблонов кадра (пресет ' + str(p.get('name', '')) + ')', font=pil_font(34, 'bold'), fill=(255, 255, 255))
    order = ('host', 'close', 'split', 'window', 'voice', 'card')
    for i, k in enumerate(order):
        x, y = pad + (i % 3) * (tw + pad), 100 + (i // 3) * (th + 90)
        im = Image.open(out[k]).convert('RGB').resize((tw, th), Image.LANCZOS)
        ov = Image.new('RGBA', (tw, th), (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)
        s = p.get('safe') or {}
        k_ = th / H
        od.rectangle((0, 0, tw, int(s.get('top', 288) * k_)), fill=(229, 57, 53, 50))
        od.rectangle((0, int((H - s.get('bottom', 672)) * k_), tw, th), fill=(229, 57, 53, 50))
        im = Image.alpha_composite(im.convert('RGBA'), ov).convert('RGB')
        sheet.paste(im, (x, y))
        L = p['layouts'][k]
        dr.text((x, y + th + 12), f'{i + 1}. {L.get("title", k)}', font=pil_font(21, 'bold'), fill=(255, 255, 255))
        dr.text((x, y + th + 46), str(L.get('when', '')), font=pil_font(19, 'semi'), fill=(170, 170, 170))
    sp = os.path.join(work, 'layouts_sheet.png')
    sheet.save(sp)
    out['sheet'] = sp
    return out


# ---------- монтажный план из сценария и слов (шаг 7, ядро КН3) ----------
INSERT_S = {'split': 3.6, 'window': 3.6, 'card': 3.0, 'voice': 6.0}   # сколько держим вставку, если речь не мешает


def wnorm(w):
    return re.sub(r'[^0-9a-zа-я]', '', str(w).lower().replace('ё', 'е'))


def _script_tokens(script):
    """Слова сценария коротких по сегментам: (сегмент, слово как в сценарии, нормальное, метка после слова)."""
    out = []
    for si, s in enumerate(script.get('segments') or []):
        mark = None
        for tok in re.split(r'\s+', str(s.get('text') or '')):
            m = re.fullmatch(r'(.*?)\[(\d+)\](.*)', tok)
            if m:
                pre, mark, post = m.group(1), m.group(2), m.group(3)
                if wnorm(pre):
                    out.append([si, pre, wnorm(pre), None])
                if out:
                    out[-1][3] = mark
                tok = post
            n = wnorm(tok)
            if n:
                out.append([si, tok, n, None])
    return out


def align_words(script, words):
    """Сценарий ↔ сказанные слова по порядку: номер слова сценария → номер сказанного слова. С 22.12 (задача 72) — по смыслу записи, как у длинных
    (ear.py): «пятидесятилетняя» = «50-летняя», «WELT» = «Вельт», «Жовтенькое» = «Жовтенькая». Не вышло — как раньше, буква в букву (difflib)."""
    toks = _script_tokens(script)
    try:
        m = _align_like([t[1] for t in toks], [w[2] for w in words])
        if m:
            return toks, m
    except Exception:  # noqa — нет модуля или сбой: прежняя сверка
        pass
    import difflib
    a = [t[2] for t in toks]
    b = [wnorm(w[2]) for w in words]
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    m = {}
    for blk in sm.get_matching_blocks():
        for k in range(blk.size):
            m[blk.a + k] = blk.b + k
    return toks, m


def _align_like(said_as_written, spoken):
    """Слова сценария и слова записи списками → {номер в сценарии: номер в записи}."""
    import ear as ME
    a, ra = ME.tokens_of(said_as_written)
    b, rb = ME.tokens_of(spoken)
    if len(a) * len(b) > 3e6:       # не короткие (запись на полчаса) — прежняя сверка
        return {}
    m, busy = {}, set()
    for x, y in ME.pair(a, b, free=False):
        if x < 0 or y < 0:
            continue
        i, j = ra[x], rb[y]
        if i not in m and j not in busy:
            m[i] = j
            busy.add(j)
    return m


def _read_words(toks, m, words):
    """Какие совпадения со сценарием — прочитанный текст, а не случайность (28.12). Концовку не прочитал, говорил от себя — и сверка
    находила её слова в чужой речи: «Теперь он говорит» стало «Теперь он уговор», «мы должны людям» — «мы Полный людям». Верим слову,
    только если рядом (через одно) — точно такое же слово сценария на своём месте. Осталось меньше половины — верим всем, как раньше."""
    same = {ti for ti in m if wnorm(toks[ti][1]) == wnorm(words[m[ti]][2])}
    keep = {}
    for ti, wi in m.items():
        for d in (-1, 1, -2, 2):
            q = ti + d
            if q in same and toks[q][0] == toks[ti][0] and 0 < (m[q] - wi) * (1 if d > 0 else -1) <= abs(d) + 1:
                keep[ti] = wi
                break
    return keep if len(keep) >= 0.5 * len(m) else dict(m)


def _heads(script, words, starts, ends):
    """Прочитал заголовок сюжета вслух («Лавров. Постоянного прекращения огня не будет») — сюжет начинается с него: и плашка, и «Перелёт»
    выходят на этих словах, а не через три секунды поверх первой вставки (28.12). → {сюжет: с какой секунды}; не читал — его нет."""
    import difflib

    import plan as MP
    alike = lambda x, y: x == y or (min(len(x), len(y)) > 3 and difflib.SequenceMatcher(None, x, y, autojunk=False).ratio() >= 0.8)   # noqa: E731 — «кэшбэк» = «кешбэк»
    at = lambda x, h, j=0: next((q for q in range(j, len(h)) if alike(x, h[q])), -1)   # noqa: E731
    segs, out = script.get('segments') or [], {}
    order = sorted(starts)
    for k, si in enumerate(order):
        head = [wnorm(x) for x in re.split(r'[\s—–-]+', str((segs[si] or {}).get('heading') or '')) if wnorm(x)]
        if len(head) < 2 or (segs[si].get('rubric') or '') in ('hook', 'outro'):
            continue
        lo = ends.get(order[k - 1], 0.0) if k else 0.0
        near = [w for w in words if lo - 1e-6 <= float(w[0]) < starts[si] - 1e-6 and float(w[0]) > starts[si] - 12.0]
        # как у длинных: первое слово расшифровка путает («Ньют» вместо NYT, «Фица») — заголовок всё равно узнаём и берём с него
        A = [MP.stem(x) for x in MP.norm_n(segs[si].get('heading'))[:12]]
        W = near + [w for w in words if float(w[0]) >= starts[si] - 1e-6][:len(A) + 3]
        ms = [(int(float(w[0]) * 1000), int(float(w[1]) * 1000)) for w in W]
        y = MP.head_start(A, [MP.stem(x) for x in MP.canon_nums([(MP.norm0(MP._FRAC.sub(r'\1', str(w[2]))) or [''])[0] for w in W])], [a for a, _b in ms],
                          [a - ms[i - 1][1] if i else 0 for i, (a, _b) in enumerate(ms)], [bool(re.search(r'[.!?…]$', str(w[2]))) for w in W], len(near)) if near and len(W) > len(near) else len(near)
        if y < len(near) and starts[si] - float(near[min(y + len(A) + 3, len(near)) - 1][1]) < 4.0:
            out[si] = float(near[y][0])
            continue
        said = [wnorm(w[2]) for w in near]
        best = None
        for i in range(len(said)):
            if at(said[i], head[:2]) < 0:
                continue
            got, j = 0, 0
            for x in said[i:i + len(head) + 3]:
                q = at(x, head, j)
                if q >= 0:
                    j, got = q + 1, got + 1
            if got >= max(2, 0.6 * len(head)) and (best is None or got > best[0]):
                best = (got, i, i + len(head) + 3)
        if best and starts[si] - float(near[min(best[2], len(near)) - 1][1]) < 4.0:
            out[si] = float(near[best[1]][0])
    return out


def _caption(raw, spoken):
    """Слово титра: как в сценарии, если сказано то же слово (расшифровка путает имена и окончания: «Провоискра», «Индепенденса»);
    число — только то же самое, короткое слово и «не/ни» — только буква в букву."""
    if wnorm(raw) == wnorm(spoken):
        return raw
    try:
        import ear as ME
        a, b = ME.tokens(raw), ME.tokens(spoken)
    except Exception:  # noqa
        return spoken
    if a == b and a:
        return raw
    if len(a) != 1 or len(b) != 1 or a[0].isdigit() or b[0].isdigit() or min(len(a[0]), len(b[0])) < 4 or {a[0], b[0]} & ME.NEG:
        return spoken
    return raw if ME.like(a[0], b[0]) >= 0.66 else spoken


def _captions(toks, m, words, segs):
    """Титры прочитанных слов — как в сценарии: {номер слова сценария: слово титра}. Знак между словами — тоже его: тире стоит там, где
    дальше идёт то же слово сценария; перешёл на своё («США, ЕС, Швейцарии» вместо «США и ЕС») — остаётся сказанная запятая."""
    out = {}
    for ti, wi in m.items():
        si, raw, spoken = toks[ti][0], toks[ti][1], words[wi][2]
        on = ti + 1 < len(toks) and toks[ti + 1][0] == si and m.get(ti + 1) == wi + 1
        cap = _caption(raw, spoken)
        a, b = wnorm(raw), wnorm(spoken)
        if cap == spoken and a != b and on and min(len(a), len(b)) > 1 and max(len(a), len(b)) < 4 and (a.startswith(b) or b.startswith(a)) and not {a, b} & {'не', 'ни', 'нет'}:
            cap = raw                                   # «Под данным издания» → «По данным издания»
        if cap == raw and raw[-1:].isalnum():
            if on and re.search(r'(?<!\w)' + re.escape(raw) + r'(?:\s*\[\d+\])*\s+[—–]\s', str((segs[si] or {}).get('text') or '')):
                cap = raw + ' —'
            elif not on and spoken[-1:] in ',:;':
                cap = raw + spoken[-1]
        out[ti] = cap
    return out


def _no_echo(words):
    """Расшифровка записала одно слово дважды: огрызок в десятую секунды и сразу оно же («авиазаводу». Авиазаводу.») — в титрах оно одно."""
    out = []
    for w in words:
        p = out[-1] if out else None
        if p and len(wnorm(w[2])) > 3 and wnorm(p[2]) == wnorm(w[2]) and float(p[1]) - float(p[0]) < 0.16 and float(w[0]) - float(p[1]) < 0.16:
            out[-1] = [p[0], w[1], p[2].rstrip('.,:;!?…»”"') + (re.search(r'[.,:;!?…»”"]*$', w[2]).group(0))] + list(w[3:])
        else:
            out.append(w)
    return out


def _story_place(script, seg):
    """Место сюжета для метки плашки «2/5 | Херсон» (19.12): у вставок сюжета (метки [n] в тексте) — place карты; нет — пусто."""
    mks = set(re.findall(r'\[(\d+)\]', str(seg.get('text') or '')))
    for ins in script.get('inserts') or []:
        if str(ins.get('marker') or '') in mks and str(ins.get('place') or '').strip():
            return str(ins['place']).split(',')[0].strip()[:28]
    return ''


def auto_plan(script, words, inserts, total=None, preset=None):
    """Монтажный план коротких из сценария (КН1: крючок, сюжеты, концовка, метки [n] и их шаблоны) и сказанных слов
    (секунды ролика, после вырезанных пауз и дублей). inserts: метка → {path, kind, source, duration}.
    Сюжет: факты — ведущий и вставки по меткам (с начала фразы, к которой метка), мнение (речь после текста сюжета до
    следующего) — крупно, со сменой плана; правила кадра — check_plan. Слова субтитров получают регистр и знаки сценария."""
    p = load_preset(preset)
    r = p.get('rules') or {}
    words = _no_echo([list(w) for w in words if len(w) >= 3])
    if not words:
        raise VerticalError('нет слов записи')
    total = float(total or words[-1][1] + 0.4)
    toks, m = align_words(script, words)
    m = _read_words(toks, m, words)
    segs_s = script.get('segments') or []
    lay_of = ((script.get('v') or {}).get('layouts') or {})
    # начало и конец текста каждого сегмента сценария (по сказанным словам)
    first, last = {}, {}
    for ti, t in enumerate(toks):
        if ti in m:
            si = t[0]
            first.setdefault(si, m[ti])
            last[si] = m[ti]
    starts = {si: float(words[wi][0]) for si, wi in first.items()}
    ends = {si: float(words[wi][1]) for si, wi in last.items()}
    order = sorted(starts)
    try:
        begin = {**starts, **_heads(script, words, starts, ends)}      # сюжет — с прочитанного заголовка
    except Exception as e:  # noqa — как раньше: с первого слова текста
        print('заголовки сюжетов в речи не нашлись:', str(e)[:200], flush=True)
        begin = dict(starts)
    # субтитры: регистр и знаки сценария там, где слово совпало
    for ti, w in _captions(toks, m, words, segs_s).items():
        words[m[ti]][2] = w
    events = []   # (t0, t1, layout, insert)
    used, missed = [], []
    fv_max, mins = float(r.get('max_foreign_video_s', 9)), float(r.get('min_shot_s', 2))
    # чужое видео подряд считаем временем ролика, а не суммой вставок: дырку короче min_shot_s занимает прошлый кадр, а первый кадр начинается
    # с нуля (22.12, репетиция: 5,3 + 4,4 с стали 9,7 с при пределе 9 — и монтаж не собрался). block — с какой секунды идёт
    last_end, last_foreign, block = 0.0, False, 0.0
    for k, si in enumerate(order):
        s_t0 = starts[si]
        s_t1 = ends.get(si, s_t0)
        nxt = begin[order[k + 1]] if k + 1 < len(order) else total
        # вставки по меткам этого сегмента
        cur = s_t0
        for ti, t in enumerate(toks):
            if t[0] != si or not t[3] or t[3] not in (inserts or {}):
                continue
            ins = dict(inserts[t[3]], marker=t[3])   # метка — для монтажного стола коротких (19.12)
            lay = lay_of.get(t[3]) or ins.get('layout') or ('split' if ins.get('kind') in ('video', 'image') else 'window')
            if lay not in ('split', 'window', 'voice', 'card'):
                lay = 'split'
            # начало: с начала фразы, к которой метка (КН1 ставит метку после фразы), но не раньше конца прошлой вставки;
            # фраза длиннее кадра — берём её конец (картинка — к словам, которые слышно)
            j0 = ti
            while j0 > 0 and toks[j0 - 1][0] == si and not re.search(r'[.!?…]["»”]?$', toks[j0 - 1][1]) and not toks[j0 - 1][3]:
                j0 -= 1
            said = [m[j] for j in range(j0, ti + 1) if j in m]
            if not said:
                missed.append({'marker': t[3], 'why': 'фразы нет в записи (сказал по-другому или пропустил)'})
                continue
            d = INSERT_S[lay]
            if ins.get('kind') == 'video' and ins.get('duration'):
                d = min(d if lay != 'voice' else float(r.get('max_foreign_video_s', 9)), max(2.0, float(ins['duration']) - float(ins.get('ss') or 0)))
            phrase_a, phrase_b = float(words[said[0]][0]), float(words[said[-1]][1])
            cap = d if lay == 'voice' else max(d, 6.0 if lay == 'card' else float(r.get('max_shot_s', 4.5)))   # карточку надо успеть прочитать
            a = max(cur, s_t0, phrase_a if phrase_b - phrase_a <= cap else phrase_b - cap)
            d = max(d, min(cap, phrase_b + 0.3 - a))
            foreign = ins.get('kind') == 'video' and not ins.get('own')
            near = a - last_end < mins - 0.05      # ведущий между ними не успеет: дырку займёт прошлый кадр
            start = a if not near else block if last_foreign else a if events else 0.0
            if foreign and a + d - start > fv_max:
                if near and last_foreign:          # чужое видео подряд дольше 9 с — сначала ведущий
                    a = start = last_end + mins
                d = min(d, fv_max - (a - start))
            b = min(a + d, max(s_t1 + 0.3, a + mins), nxt)
            if b - a < mins - 0.05:
                missed.append({'marker': t[3], 'why': 'не хватило времени: рядом другая вставка или конец сюжета'})
                continue
            last_end, last_foreign, block = b, foreign, start
            events.append((a, b, lay, {k2: v for k2, v in ins.items() if k2 in ('path', 'kind', 'source', 'ss', 'own', 'mute', 'marker')}))
            used.append(t[3])
            cur = b
    events.sort()
    # каркас: от 0 до конца — вставки, между ними ведущий; мнение — крупно; длинный кусок ведущего — смена плана
    stories = [(begin[si], ends.get(si, starts[si]), (begin[order[k + 1]] if k + 1 < len(order) else total), si)
               for k, si in enumerate(order) if (segs_s[si].get('rubric') or '') not in ('hook', 'outro')]
    op_spans = [(e, n) for (_, e, n, _) in stories if n - e > 1.5]

    def host_fill(a, b, out):
        """Ведущий от a до b, раздельно по границам мнений: мнение — крупно/обычно по очереди, факты — ведущий и ещё раз
        фото сюжета; куски ≤ max_shot_s, обрезки короче min_shot_s — к соседу."""
        cuts = sorted({a, b} | {x for sp in op_spans for x in sp if a + 1e-3 < x < b - 1e-3})
        parts = [[x, y] for x, y in zip(cuts, cuts[1:])]
        mins_ = float(r.get('min_shot_s', 2))
        i = 0
        while i < len(parts) and len(parts) > 1:
            if parts[i][1] - parts[i][0] < mins_ - 0.05:
                if i + 1 < len(parts):
                    parts[i + 1][0] = parts[i][0]
                else:
                    parts[i - 1][1] = parts[i][1]
                parts.pop(i)
                continue
            i += 1
        for x, y in parts:
            _fill(x, y, out)

    def _fill(a, b, out):
        if b - a <= 1e-3:
            return
        in_op = any(oa - 0.05 <= a and b <= ob + 0.05 for oa, ob in op_spans) or any(oa <= (a + b) / 2 < ob for oa, ob in op_spans)
        mx = float(r.get('max_shot_s', 4.5))
        n = max(1, int(math.ceil((b - a) / mx - 1e-6)))
        if (b - a) / n < float(r.get('min_shot_s', 2)) and n > 1:
            n -= 1
        cyc = ('close', 'host') if in_op else ('host', 'close')
        if out and not out[-1].get('insert') and out[-1]['layout'] == cyc[0]:   # тот же план встык — начинаем с другого
            cyc = (cyc[1], cyc[0])
        again = None
        if not in_op and n > 1:   # факты: вместо крупного плана — ещё раз фото или скрин этого сюжета (крупно — только мнение)
            st0 = max([x[0] for x in stories if x[0] <= a + 1e-3] or [0.0])
            prev = [x for x in out if x.get('insert') and x['t1'] >= st0 - 1e-3 and x['insert'].get('kind') in ('image', 'screenshot')]
            if prev:
                again = prev[-1]
        step = (b - a) / n
        for i in range(n):
            seg_ = {'t0': round(a + i * step, 3), 't1': round(a + (i + 1) * step, 3), 'layout': cyc[i % 2]}
            if again is not None and i % 2:
                seg_.update(layout=again['layout'] if again['layout'] in ('split', 'window') else 'split', insert=dict(again['insert']))
            out.append(seg_)

    out, t = [], 0.0
    for a, b, lay, ins in events:
        if a - t >= float(r.get('min_shot_s', 2)) - 0.05:
            host_fill(t, a, out)
        elif out:            # маленькая дырка — продлеваем прошлый кадр
            out[-1]['t1'] = round(a, 3)
        else:
            a = 0.0
        out.append({'t0': round(a, 3), 't1': round(b, 3), 'layout': lay, 'insert': ins})
        t = b
    if total - t >= float(r.get('min_shot_s', 2)) - 0.05 or not out:
        host_fill(t, total, out)
    else:
        out[-1]['t1'] = round(total, 3)
    # склейки без дыр и наложений
    for i in range(1, len(out)):
        out[i]['t0'] = out[i - 1]['t1']
    out = [s for s in out if s['t1'] - s['t0'] > 1e-3]
    plan = {'segments': out, 'words': words, 'preset': p,
            'stories': [dict({'t0': round(a, 3), 'title': segs_s[si].get('heading') or '', 'si': si},
                             **({'place': _story_place(script, segs_s[si])} if _story_place(script, segs_s[si]) else {})) for a, _, _, si in stories]}
    out = plan['segments'] = _break_foreign(out, fv_max, mins)
    # правила: чужое видео подряд, «голос» и лицо ≥ половины — чиним заменой шаблона (не выкидываем вставку)
    for _ in range(3):
        chk = check_plan(plan, p)
        if chk['ok']:
            break
        for s in out:
            if s['layout'] == 'voice':
                s['layout'] = 'split'
            elif s['layout'] == 'card' and chk['stats'].get('host_share', 1) < float(r.get('min_host_share', .5)):
                s['window'] = True
    try:      # 28.12 (задача 93): запинка («Ф Финляндия») и начало фразы заново — не слова субтитров, как у длинных; звук не трогаем
        import subfix
        ws, n = subfix.stutter([[int(round(w[0] * 1000)), int(round(w[1] * 1000)), str(w[2])] for w in words], [str(s.get('text') or '') for s in segs_s])
        if n:
            plan['words'], plan['stutters'] = [[x / 1000.0, y / 1000.0, t] for x, y, t in ws], n
    except Exception as e:  # noqa — субтитры как раньше
        print('запинки в субтитрах не проверились:', str(e)[:200], flush=True)
    plan['check'] = check_plan(plan, p)
    plan['aligned'] = round(len(m) / max(1, len(toks)), 3)
    plan['used'] = sorted(set(used), key=lambda x: int(x))
    seen = set(used) | {x['marker'] for x in missed}     # сюжет не прочитан целиком — его меток нет ни там, ни там
    plan['missed'] = missed + [{'marker': mk, 'why': 'сюжета нет в записи'} for mk in (inserts or {}) if mk not in seen and any(t[3] == mk for t in toks)]
    return plan


def _break_foreign(segs, fv_max, mins):
    """Страховка правила «чужое видео подряд не дольше fv_max»: где счёт переполнился, кусок начинается с ведущего (mins секунд), дальше — то же
    видео; остаток короче mins — весь кусок ведущему. Остальные куски не трогаем."""
    out, run, todo = [], 0.0, list(segs)
    while todo:
        s = todo.pop(0)
        d, ins = s['t1'] - s['t0'], s.get('insert') or {}
        if not (ins.get('kind') == 'video' and not ins.get('own') and s.get('layout') in ('split', 'window', 'voice')):
            run = 0.0
        elif run + d <= fv_max + 0.04:
            run += d
        elif run <= 0:                     # один кадр длиннее предела: до предела — видео, остальное разбираем заново
            cut = round(min(s['t0'] + fv_max, s['t1'] - mins), 3)
            todo.insert(0, dict(s, t0=cut))
            s, run = dict(s, t1=cut), fv_max
        else:
            cut = round(s['t0'] + mins, 3) if d - mins >= mins else s['t1']
            if cut < s['t1']:
                todo.insert(0, dict(s, t0=cut))
            s, run = {'t0': s['t0'], 't1': cut, 'layout': 'host'}, 0.0
        out.append(s)
    return out


# ---------- шортс из длинного выпуска со вставками (23.12, задача 78) ----------
SHORT_SUBS = 1530     # низ субтитров шортса: ниже лица в «сплите» и выше кнопок площадок (безопасная зона — до 1590)
SHORT_LOOK = {   # поверх пресета: лицо в кадре 16:9 уже крупное — без лишнего приближения; подпись источника — сверху, как у длинного
    'layouts': {'host': {'zoom': 1.0, 'eye_y': 640}, 'close': {'zoom': 1.16, 'eye_y': 690}, 'split': {'host': {'face_y': [1020, 1280]}}},
    'plates': {'source_prefix': '', 'source_top': True, 'logo': False, 'counter': False}}
SHORT_FIRST, SHORT_GAP, SHORT_MIN = 1.6, 1.5, 2.0      # первый кадр — ведущий; дырка между вставками короче 1,5 с — без мелькания; вставка — от 2 с


def _short_kind(it):
    """Вставка длинного → (шаблон, вставка, сколько держать) или None, если в шортсе ей не место."""
    kind, path, v = str(it.get('kind') or ''), str(it.get('path') or ''), it.get('v') or {}
    info = it.get('info') or {}
    vid = os.path.splitext(path)[1].lower() in VIDEO_EXT
    wide = (info.get('w') or 16) / max(1, info.get('h') or 9) > 0.8
    src = str(it.get('source') or '').strip()
    if kind in ('quote', 'number', 'post') and it.get('card'):     # своя карточка 9:16 с тем же текстом
        n = len(str(v.get('quote') or v.get('post_text') or v.get('label') or ''))
        return 'card', {'path': it['card'], 'kind': 'card'}, min(6.0, max(3.0, 1.4 + n / 17.0))
    if kind in ('source_media', 'photo', 'image', 'stock', 'clip'):
        if vid:
            d = max(0.0, float(info.get('duration') or 0))
            return ('split' if wide else 'voice'), {'path': path, 'kind': 'video', 'source': src, 'mute': True}, min(9.0, d or 9.0)
        return ('split' if wide else 'window'), {'path': path, 'kind': 'image', 'source': src}, 5.5
    if kind == 'screenshot':
        return ('split' if wide else 'window'), {'path': path, 'kind': 'screenshot', 'source': src}, 5.5
    if kind in ('map', 'card', 'quote', 'number', 'post', 'steps', 'diagram', 'bars', 'icon', 'chart') and wide:
        return 'split', {'path': path, 'kind': 'video' if vid else 'image', 'own': True, 'mute': True}, 7.0 if kind == 'map' else 5.5   # карта: наезд — 3 с
    return None


def _phrase_cuts(words, a, b, lo=2.4, hi=6.0):
    """Где сменить план ведущего: на концах фраз, куски от lo до hi секунд. → границы внутри (a, b)."""
    ends = [float(w[1]) for w in words if a + lo <= float(w[1]) <= b - lo and re.search(r'[.!?…,;:—]["»”]?$', str(w[2]))]
    out, t = [], a
    while b - t > hi:
        near = [x for x in ends if t + lo <= x <= t + hi]
        x = near[-1] if near else next((float(w[1]) for w in reversed(words) if t + lo <= float(w[1]) <= min(t + hi, b - lo)), t + hi)
        if b - x < lo - 1e-6:
            break
        out.append(round(x, 3))
        t = x
    return out


def _short_fill(ev, pool, words, total, fmax):
    """Один ведущий дольше 14 с — показываем фото или видео ЭТОГО ЖЕ сюжета (как «не дольше 30 с одному в кадре» у длинных), раз в ~12 с,
    с начала фразы, каждую картинку один раз. Так живёт и шортс-мнение, где своих вставок нет."""
    pool, new = list(pool or []), []
    starts = [float(b[0]) for a, b in zip(words, words[1:]) if re.search(r'[.!?…]["»”]?$', str(a[2]))]
    edges = [0.0] + [x for e in ev for x in (e[0], e[1])] + [total]
    for a, b in zip(edges[::2], edges[1::2]):
        t = a + (2.6 if a == 0 else 6.0)
        while pool and b - a > 14 and t < b - 7:
            at = next((x for x in starts if t <= x <= min(t + 6, b - 7)), None)
            if at is None:
                t += 6
                continue
            got = _short_kind(pool.pop(0))
            if not got:
                continue
            lay, ins, want = got
            d = min(want, 7.0 if ins.get('kind') == 'video' else 4.6, fmax)
            new.append([at, at + d, lay, ins])
            t = at + d + 8.0
    return sorted(ev + new, key=lambda x: x[0])


def short_plan(words, items, total, preset=None, pool=None):
    """Монтажный план шортса из длинного выпуска: вставки уже стоят на своих словах (их места посчитал план длинного), здесь —
    шаблоны 9:16, длина и смена плана ведущего. items: [{t, d — секунды шортса, kind, path, source, info, card, v}], pool — фото и видео
    того же сюжета, которых в шортсе нет (для мест, где ведущий долго один). Первые секунды — ведущий."""
    p = _merge(load_preset(preset), SHORT_LOOK)
    r = p.get('rules') or {}
    fmax = float(r.get('max_foreign_video_s', 9))
    ev = []
    src = sorted((dict(i) for i in items or []), key=lambda i: float(i['t']))
    for k, it in enumerate(src):
        got = _short_kind(it)
        if not got:
            continue
        lay, ins, want = got
        a = max(float(it['t']), SHORT_FIRST)
        left = float(it['t']) + float(it['d']) - a          # сколько вставке осталось по плану длинного
        if ev and a < ev[-1][1]:
            if ev[-1][1] - a > 1.0 and a - ev[-1][0] >= SHORT_MIN:   # следующая уже пришла — прошлую заканчиваем
                ev[-1][1] = a
            else:
                a = ev[-1][1]
        d = min(want, max(left, SHORT_MIN), total - 0.8 - a)
        if ins.get('kind') == 'video' and not ins.get('own') and ev and a - ev[-1][1] < SHORT_GAP and ev[-1][3].get('kind') == 'video' and not ev[-1][3].get('own'):
            d = min(d, fmax - (ev[-1][1] - ev[-1][0]))     # чужое видео подряд — не дольше 9 с
        if d < SHORT_MIN - 0.02:
            continue
        ev.append([a, a + d, lay, ins])
    for x, y in zip(ev, ev[1:]):                          # короткая дырка — без мелькания ведущего
        if 0 < y[0] - x[1] < SHORT_GAP:
            grow = y[0] - x[1]
            if x[3].get('kind') == 'video' and not x[3].get('own') and x[1] - x[0] + grow > fmax:
                y[0] = x[1]
            else:
                x[1] = y[0]
    ev = _short_fill(ev, pool, words, total, fmax)
    if ev and total - ev[-1][1] < 1.2:
        ev[-1][1] = total
    out, t, n = [], 0.0, 0

    def host(a, b):
        nonlocal n
        cuts = [a] + _phrase_cuts(words, a, b) + [b]
        for x, y in zip(cuts, cuts[1:]):
            out.append({'t0': round(x, 3), 't1': round(y, 3), 'layout': ('host', 'close')[n % 2]})
            n += 1
    for a, b, lay, ins in ev:
        if a - t > 1e-3:
            host(t, a)
        out.append({'t0': round(a, 3), 't1': round(b, 3), 'layout': lay, 'insert': ins})
        t = b
    if total - t > 1e-3:
        host(t, total)
    out = _break_foreign(out, fmax, SHORT_MIN)
    plan = {'segments': out, 'words': words, 'preset': p, 'stories': [], 'flags': {'fx_v_plates': False, 'fx_v_intro': False, 'fx_v_len_check': False}}
    for s_ in out:                                        # лицо — не меньше половины шортса: в карточке появляется окно ведущего
        if check_plan(plan, p)['stats'].get('host_share', 1) >= float(r.get('min_host_share', .5)):
            break
        if s_['layout'] == 'card':
            s_['window'] = True
        elif s_['layout'] == 'voice':
            s_['layout'] = 'window'
    plan['check'] = check_plan(plan, p)
    plan['used'] = [i for i in out if i.get('insert')]
    return plan


# ---------- паузы и дубли (шаг 7): что оставить из записи ----------
SHORT_W = {'и', 'в', 'на', 'не', 'что', 'это', 'а', 'но', 'с', 'по', 'к', 'у', 'за', 'из', 'о', 'же', 'то', 'как', 'так', 'вот', 'ну', 'э', 'эм'}


def _strong(tri):
    """Тройка слов годится для поиска дубля: не одни служебные слова и не меньше 9 букв всего."""
    return sum(len(w) for w in tri) >= 9 and sum(1 for w in tri if w not in SHORT_W) >= 2


def _tail_end(last, tail, dur, start):
    """Где кончается последний кусок: слово + хвост тишины, но не дальше конца записи. 24.12 (задача 82, репетиция): запись кончилась сразу
    после последнего слова, план просил ещё 0,35 с — «ролик ведущего короче плана», монтаж вставал. dur не известен — как раньше."""
    b = last + tail
    if dur and dur > start + 0.1:
        b = min(b, int(float(dur) * FPS) / FPS)
    return b


def edit_keep(words, pause_cut=0.6, pause_keep=0.12, retakes=True, lead=0.15, tail=0.35, max_back=30, dur=None):
    """Слова записи (секунды записи) → что оставить: дубли и паузы вырезаны.
    Дубль: та же тройка значимых слов сказана снова не дальше max_back слов назад — оставляем последний раз (как у длинных:
    «сбился — повтори фразу»), всё от начала прошлой попытки до новой — в вырез. Работает и для мнения своими словами
    (сценарий не нужен). Пауза длиннее pause_cut — сжимаем до pause_keep с каждой стороны.
    Возвращает keep (секунды записи), слова во времени ролика, сколько вырезано и сколько дублей."""
    ws = [[float(w[0]), float(w[1]), str(w[2])] for w in words if len(w) >= 3 and str(w[2]).strip()]
    if not ws:
        return {'keep': [], 'words': [], 'retakes': 0, 'cut_s': 0.0, 'total': 0.0}
    n = [wnorm(w[2]) for w in ws]
    drop = [False] * len(ws)
    retake_n = 0
    if retakes:
        seen = {}   # тройка слов → где она начиналась (среди не вырезанного)
        for i in range(len(ws) - 2):
            tri = tuple(n[i:i + 3])
            j = seen.get(tri)
            if j is not None and _strong(tri) and 0 < i - j <= max_back and not drop[j]:
                for k in range(j, i):          # прошлая попытка — целиком до новой
                    drop[k] = True
                retake_n += 1
                seen = {t: x for t, x in seen.items() if x < j}
            seen[tri] = i
    kept = [w for w, d in zip(ws, drop) if not d]
    keep = []
    for w in kept:
        a, b = max(0.0, w[0] - pause_keep), w[1] + pause_keep
        if keep and a - keep[-1][1] <= pause_cut - 2 * pause_keep:
            keep[-1][1] = max(keep[-1][1], b)
        elif keep and a <= keep[-1][1]:
            keep[-1][1] = max(keep[-1][1], b)
        else:
            keep.append([a, b])
    keep[0][0] = max(0.0, kept[0][0] - lead)
    keep[-1][1] = _tail_end(kept[-1][1], tail, dur, keep[-1][0])
    out, off = _lay_out(keep, kept)     # слова во времени ролика: та же сетка кадров, что у cut()
    raw = ws[-1][1] + tail - max(0.0, ws[0][0] - lead)
    return {'keep': [[round(a, 3), round(b, 3)] for a, b in keep], 'words': out, 'retakes': retake_n,
            'cut_s': round(max(0.0, raw - off), 2), 'total': round(off, 3)}


def _lay_out(keep, kept):
    """Оставленные куски (секунды записи) и слова → слова во времени ролика (та же сетка кадров, что у cut()) и длина ролика."""
    out, spans, off = [], [], 0.0
    for a, b in keep:
        fa, fb = frames(grid(a)), frames(grid(b))
        spans.append((grid(a), grid(b), off))
        off += (fb - fa) / FPS
    for w in kept:
        for a, b, o in spans:
            if a - 1e-6 <= w[0] < b + 1e-6:
                out.append([round(o + max(0.0, w[0] - a), 3), round(o + min(b, w[1]) - a, 3), w[2]])
                break
    return out, off


def edit_plan(words, script, pause_cut=0.6, pause_keep=0.12, retakes=True, pauses=True, lead=0.15, tail=0.35, ear=None, dur=None):
    """Паузы и дубли по сценарию — тем же кодом, что у длинных (plan.py; 22.12, задача 72). Прежнее правило «та же тройка слов в пределах
    30 слов — дубль» на записях 15–21.12 выбрасывало живой текст: «3 млрд евро и последние кластеры. … сегодня мы выплачиваем ещё 3 млрд евро»
    теряло всё между повторами. Итог — как у edit_keep. ear — итог «слуха» (ear.py): что ещё вырезать и вернуть."""
    import plan as MP
    ws = [[float(w[0]), float(w[1]), str(w[2])] for w in words if len(w) >= 3 and str(w[2]).strip()]
    P = MP.Plan(**plan_data(ws, script, pause_cut, pause_keep, retakes, pauses, ear))
    P.find_cuts()
    P.timeline()
    keep = [[a / 1000.0, b / 1000.0] for a, b, sp in P.keep if sp == 1]
    kept = [w for i, w in enumerate(ws) if P.in_keep(P.s[i])]
    if not keep or not kept:
        raise VerticalError('план по сценарию ничего не оставил')
    keep[0][0], keep[-1][1] = max(0.0, kept[0][0] - lead), _tail_end(kept[-1][1], tail, dur, keep[-1][0])
    keep = [k for k in keep if k[1] - k[0] > 0.05]
    out, off = _lay_out(keep, kept)
    gone, n = sorted([a, b] for a, b in P.retakes if b > a), 0
    end = -1e9
    for a, b in gone:          # сцепленные вырезы — один дубль
        n += a > end + 1
        end = max(end, b)
    raw = ws[-1][1] + tail - max(0.0, ws[0][0] - lead)
    return {'keep': [[round(a, 3), round(b, 3)] for a, b in keep], 'words': out, 'retakes': n,
            'cut_s': round(max(0.0, raw - off), 2), 'total': round(off, 3), 'by': 'script'}


def plan_data(ws, script, pause_cut=0.6, pause_keep=0.12, retakes=True, pauses=True, ear=None):
    """Вход plan.py для коротких: слова (секунды записи) → мс, сценарий, переключатели."""
    tf = lambda v: 'TRUE' if v else 'FALSE'  # noqa: E731
    d = {'id': 'v', 'cut_pauses': tf(pauses), 'cut_retakes': tf(retakes), 'pause_cut_ms': int(round(pause_cut * 1000)), 'pause_keep_ms': int(round(pause_keep * 1000)),
         'fx_script_align': 'TRUE', 'fx_retake_window': 'TRUE', 'fx_hidden_pauses': 'TRUE', 'fx_smart_anchors': 'TRUE'}
    tr = {'words': [{'start': int(round(w[0] * 1000)), 'end': int(round(w[1] * 1000)), 'text': w[2]} for w in ws]}
    if ear:
        tr['ear'] = ear
    return {'ep': {'id': 'v', 'direction_id': 'v', 'script': script or {}}, 'tr': tr, 'ins': [], 'dirs': [d], 'au': {}}


# ---------- вставки коротких из вставок длинных (шаг 5/7) ----------
VIDEO_EXT = ('.mp4', '.mov', '.webm', '.mkv', '.m4v')
CARD_KINDS = ('quote', 'number', 'callout')


def inserts_from_long(script, rows, work, preset=None):
    """Метки сценария коротких → файлы вставок: фото и видео — те же файлы, что у длинных (k_inserts.path), цитаты и цифры —
    новые карточки 9:16 (с данными из сценария). Нет файла или вставка у длинных не получилась — метка без вставки
    (на этом месте останется ведущий), в fails — почему."""
    p = load_preset(preset)
    byrow = {str(r.get('marker')): r for r in rows or [] if isinstance(r, dict)}
    ready = (script.get('v') or {}).get('ready') or {}   # (19.12) КН2 приготовил до записи: карта 9:16, карточки, файлы длинных
    out, fails = {}, []
    os.makedirs(work, exist_ok=True)
    for ins in script.get('inserts') or []:
        mk = str(ins.get('marker') or '')
        if not mk:
            continue
        rd = ready.get(mk)
        # 24.12 (задача 83): КН2 взял файл длинных в 14:30, а в 14:31 «Проверка вставок до записи» его забраковала — под словами об интервью встал бы
        # чужой раненый человек. Файл длинных (не своя карточка и не карта 9:16) сверяем со вставкой, какой она стала к монтажу:
        # забракована — на её месте ведущий, заменили другой — берём замену
        now_ = byrow.get(mk)
        if isinstance(rd, dict) and now_ and rd.get('kind') != 'card' and not rd.get('map916'):
            st_ = str(now_.get('status') or 'ok')
            if st_ not in ('ok', 'done'):
                fails.append({'marker': mk, 'kind': str(ins.get('kind') or ''), 'why': (now_.get('note') or 'у длинных вставка ' + st_)[:160]})
                continue
            if now_.get('path') and str(now_['path']) != str(rd.get('path')) and os.path.exists(str(now_['path'])):
                rd = None                 # ниже — обычный путь: файл, вид и подпись новой вставки
                ins = dict(ins, kind=now_.get('kind') or ins.get('kind'))
        if isinstance(rd, dict) and rd.get('path') and os.path.exists(str(rd['path'])):
            out[mk] = {k: rd[k] for k in ('path', 'kind', 'layout', 'source', 'own', 'mute', 'duration', 'ss') if k in rd}
            continue
        kind = str(ins.get('kind') or '')
        lay = ins.get('v_layout') or ((script.get('v') or {}).get('layouts') or {}).get(mk)
        src = str(ins.get('source_name') or ins.get('channel') or '').strip()
        if kind in CARD_KINDS:
            if kind == 'number' and str(ins.get('number') or '').strip():
                data = {'value': str(ins.get('number')), 'label': ins.get('label') or ins.get('sub') or '', 'sub': ins.get('sub') if ins.get('label') else '', 'source': src}
                ck = 'number'
            elif str(ins.get('quote') or '').strip():
                data = {'text': ins.get('quote'), 'author': ins.get('label') or ins.get('person') or '', 'source': src}
                ck = 'quote'
            else:
                data = {'title': ins.get('label') or ins.get('sub') or ins.get('anchor') or '', 'sub': ins.get('sub') if ins.get('label') else '', 'source': src}
                ck = 'text'
            path = os.path.join(work, f'card_{mk}.png')
            card_png(path, p, ck, data)
            out[mk] = {'path': path, 'kind': 'card', 'layout': 'card' if lay in (None, 'card') else lay}
            continue
        r = byrow.get(mk) or {}
        path = str(r.get('path') or '')
        if str(r.get('status') or 'ok') not in ('ok', 'done') or not path or not os.path.exists(path):
            gone = str(r.get('status') or '') in ('ok', 'done')      # вставка была хорошей, а файла нет: папку выпуска уже убрали (репетиция на прошлой записи)
            fails.append({'marker': mk, 'kind': kind, 'why': ('файла уже нет на сервере' if gone else r.get('note') or ('у длинных вставка ' + str(r.get('status') or 'не найдена')))[:160]})
            continue
        info = probe(path)
        ext = os.path.splitext(path)[1].lower()
        if ext in VIDEO_EXT and info.get('duration', 0) > 0.5:
            own = kind in ('card', 'map', 'chart', 'diagram')   # своя графика длинных (анимация) — не «чужое видео»
            out[mk] = {'path': path, 'kind': 'video', 'source': '' if own else src, 'own': own, 'mute': own,
                       'duration': info['duration'], 'ss': 0.0, 'layout': lay}
        else:
            out[mk] = {'path': path, 'kind': 'screenshot' if kind in ('screenshot', 'post') else 'image',
                       'source': '' if kind in ('card', 'map') else src, 'layout': lay}
    return out, fails


def map_cards(script, out, fails, work, preset):
    """«Сцены по словам» рисуют карту сами: карта длинных не получилась — место в ролике всё равно держим (карточкой с названием места, её и заменит сцена)."""
    left = []
    for x in fails:
        ins = next((i for i in script.get('inserts') or [] if str(i.get('marker') or '') == x.get('marker')), {})
        if ins.get('kind') != 'map' or not ins.get('lat') or not ins.get('lon') or not str(ins.get('place') or '').strip():
            left.append(x)
            continue
        path = os.path.join(work, f"card_{x['marker']}.png")
        card_png(path, preset, 'text', {'title': str(ins['place']).split(',')[0].strip(), 'source': ''})
        out[x['marker']] = {'path': path, 'kind': 'card', 'layout': 'card'}
    return left


def prepare_inserts(script, rows, work, preset=None, map_fn=None):
    """КН2 (шаг 5, 19.12): вставки коротких до записи — то же, что inserts_from_long делает в монтаже, но заранее, и карта
    сразу 9:16. map_fn(marker, spec) → путь ролика карты 9:16 (рисует сервер монтажа; не вышло — исключение, тогда остаётся
    карта длинных). Итог: {ready: {метка: вставка}, fails: [...], maps: n} — ready кладётся в сценарий коротких (script.v.ready),
    монтаж (КН3) берёт оттуда готовое и не делает второй раз."""
    ready, fails = inserts_from_long(dict(script, v=dict(script.get('v') or {}, ready={})), rows, work, preset)
    byrow = {str(r.get('marker')): r for r in rows or [] if isinstance(r, dict)}
    maps, map_fails = 0, []
    for ins in script.get('inserts') or []:
        mk = str(ins.get('marker') or '')
        if not mk or str(ins.get('kind') or (byrow.get(mk) or {}).get('kind') or '') != 'map' or map_fn is None:
            continue
        spec = dict((byrow.get(mk) or {}).get('spec') or {})
        for k in ('place', 'lat', 'lon', 'region', 'country', 'label', 'from_lat', 'from_lon', 'strike'):
            if ins.get(k) not in (None, '') and k not in spec:
                spec[k] = ins[k]
        if not (spec.get('place') or (spec.get('lat') and spec.get('lon'))):
            continue
        try:
            path = map_fn(mk, spec)
        except Exception as e:  # noqa — карта 9:16 не нарисовалась: остаётся карта длинных (или ведущий)
            map_fails.append({'marker': mk, 'why': ('карта 9:16: ' + str(e))[:160]})
            continue
        if path and os.path.exists(path):
            info = probe(path)
            ready[mk] = {'path': path, 'kind': 'video' if info.get('duration', 0) > 0.5 else 'card', 'own': True, 'mute': True,
                         'source': '', 'layout': 'card', 'duration': info.get('duration', 0), 'ss': 0.0, 'map916': True}
            fails = [f for f in fails if f.get('marker') != mk]
            maps += 1
    total = len([i for i in script.get('inserts') or [] if str(i.get('marker') or '')])
    return {'ready': ready, 'fails': fails, 'map_fails': map_fails, 'maps': maps, 'total': total}


def aai_words(transcript):
    """Ответ AssemblyAI (слова {start, end, text} в мс) или список [нач, конец, слово] → [[с, с, слово]].
    Список: единицы — по всему списку (конец последнего слова > 1000 — миллисекунды), не по слову."""
    ws = transcript.get('words') if isinstance(transcript, dict) else transcript
    out = []
    lists = [w for w in ws or [] if isinstance(w, (list, tuple)) and len(w) >= 3]
    k = 1000.0 if lists and max(float(w[1]) for w in lists) > 1000 else 1.0
    for w in ws or []:
        if isinstance(w, dict):
            out.append([float(w.get('start', 0)) / 1000.0, float(w.get('end', 0)) / 1000.0, str(w.get('text') or '')])
        elif isinstance(w, (list, tuple)) and len(w) >= 3:
            out.append([float(w[0]) / k, float(w[1]) / k, str(w[2])])
    return [w for w in out if w[2].strip()]


def edit_args(job):
    """Настройки пауз и дублей направления — одни и те же у монтажа и у «слуха» (app.do_vertical_auto)."""
    d = job.get('direction') or {}
    on = lambda k: str(d.get(k, True)).upper() in ('TRUE', '1')  # noqa: E731
    return {'pause_cut': float(d.get('pause_cut_ms') or 600) / 1000.0, 'pause_keep': float(d.get('pause_keep_ms') or 120) / 1000.0,
            'retakes': on('cut_retakes'), 'pauses': on('cut_pauses')}


# ---------- рабочие фразы до первой строки сценария и после концовки (24.12, задача 83, стенд) ----------
# «раз, два, проверка, камера пишет, поехали» — и крючок; концовка — и «так, всё, стоп, выключай камеру». Раньше это оставалось в ролике.
# Вырезаем только явно рабочее. Всё, что похоже на слова зрителю («пишите в комментариях…», «всем привет»), остаётся.
CHAT_STRONG = re.compile(r'^(стоп\w*|выключ\w+|включ\w+|камер\w+|снято|снята|снима\w+|провер\w+|поехал\w*|погнал\w*|мотор|пишет|пишем|дубл\w+|микрофон\w*|петличк\w*|суфлер\w*)$')
CHAT_WEAK = {'так', 'итак', 'все', 'ну', 'ладно', 'окей', 'ок', 'вот', 'вроде', 'нормально', 'норм', 'хорошо', 'готово', 'раз', 'два', 'три', 'четыре', 'пять', 'блядь', 'блять',
             'бля', 'сука', 'нахуй', 'фух', 'уф', 'давай', 'еще', 'и', 'э', 'эм', 'а', 'это', 'тут', 'да', 'отлично', 'начали', 'начинаем', 'начнем', 'хватит', 'хорош', 'идет', 'запись'}


def _is_chat(chunk, gap):
    n = [x for x in (wnorm(w[2]).replace('ё', 'е') for w in chunk) if x]
    strong = sum(bool(CHAT_STRONG.match(x)) for x in n)
    weak = sum(x in CHAT_WEAK or x.isdigit() for x in n)
    if not n or len(n) > 14:
        return False
    if strong:
        return gap >= 0.12 and strong + weak >= 0.6 * len(n)
    return gap >= 0.5 and weak == len(n)          # одни «так, ну, вот»: рядом с фразой — живая речь, отдельно — нет


def drop_chat(script, words):
    """Слова записи (секунды) без рабочих фраз по краям. Возвращает (слова, {start, end — что убрано}, {lead, tail} для edit_*).
    Конец режем, только если концовка сценария прочитана: иначе последним может быть мнение. Повтор концовки — дубль, его решает edit_plan."""
    toks, m = align_words(script, words)
    if len(toks) < 20 or len(m) < 0.5 * len(toks):
        return words, {}, {}
    chat, lt, i, j = {}, {}, 0, len(words) - 1
    hook = [k for k, t in enumerate(toks) if t[0] == toks[0][0]]
    outro = [k for k, t in enumerate(toks) if t[0] == toks[-1][0]]
    near_ = lambda k, d: any(q in m and 0 < (m[q] - m[k]) * d <= 3 for q in (k + d, k + 2 * d))   # noqa: E731 — рядом ещё совпадение: слово на своём месте
    got = [k for k in hook if k in m and near_(k, 1)]
    if len([k for k in hook if k in m]) >= 0.5 * len(hook) and got:
        i = max(0, m[got[0]] - (got[0] - hook[0]))
        if i > 0 and _is_chat(words[:i], words[i][0] - words[i - 1][1]):
            chat['start'], lt['lead'] = ' '.join(w[2] for w in words[:i]), min(0.15, max(0.0, words[i][0] - words[i - 1][1] - 0.04))
        else:
            i = 0
    got = [k for k in outro if k in m and near_(k, -1)]
    if len([k for k in outro if k in m]) >= 0.6 * len(outro) and got:
        j = min(len(words) - 1, m[got[-1]] + (outro[-1] - got[-1]))
        rest = words[j + 1:]
        if rest and _is_chat(rest, words[j + 1][0] - words[j][1]):
            chat['end'], lt['tail'] = ' '.join(w[2] for w in rest), min(0.35, max(0.05, words[j + 1][0] - words[j][1] - 0.06))
        else:
            j = len(words) - 1
    return (words[i:j + 1], chat, lt) if j - i > 20 else (words, {}, {})


def retell(job, folder, step=None):
    """Прочитал весь текст дважды, бросил и начал сначала, после концовки перечитал кусок из середины (takes.py, 24.12, задача 83): запись и слова —
    только последние полные чтения, в порядке сценария. Одно чтение целиком — просто его слова; куски в другом порядке — запись собирается заново
    (folder/takes.mov, минута-полторы). Не нужно, выключено или не вышло — job как был. Второй раз не делается (job['takes'])."""
    if job.get('takes') is not None:
        return job
    d, sc, kw = job.get('direction') or {}, job.get('script') or {}, edit_args(job)
    if not sc.get('segments') or not kw['retakes'] or str(d.get('fx_script_align', True)).upper() not in ('TRUE', '1'):
        return dict(job, takes={})
    try:
        import takes as TK
        ws = aai_words(job.get('words') or job.get('transcript') or [])
        r = TK.find(_script_tokens(sc), ws)
        if not r:
            return dict(job, takes={})
        info = {'note': r['note'], 'n': r['n'], 'pieces': len(r['pieces']), 'gone_s': r['gone_s']}
        ms = lambda xs: [{'start': int(round(w[0] * 1000)), 'end': int(round(w[1] * 1000)), 'text': w[2]} for w in xs]  # noqa: E731
        if len(r['pieces']) == 1:
            a, b = r['pieces'][0]
            if a > 0:
                info['lead'] = round(min(0.15, max(0.0, ws[a][0] - ws[a - 1][1] - 0.04)), 3)
            if b + 1 < len(ws):
                info['tail'] = round(min(0.35, max(0.05, ws[b + 1][0] - ws[b][1] - 0.06)), 3)
            return dict(job, words=ms(ws[a:b + 1]), takes=info)
        prep = dict(job.get('prepared') or {})
        src = prep.get('proxy') or job.get('host')
        cuts = TK.spans(ws, r['pieces'], probe(src)['duration'], fps=FPS)
        out = os.path.join(folder, 'takes.mov')
        TK.build(src, cuts, out, sh, FPS, step)
        mp3 = os.path.join(folder, 'takes.mp3')          # для «слуха» (ear.py): он слушает склейки по этой же записи
        sh(['ffmpeg', '-y', '-v', 'error', '-i', out, '-vn', '-ac', '1', '-ar', '16000', '-b:a', '48k', mp3], timeout=900)
        words = TK.relocate(ws, r['pieces'], cuts, FPS)
        return dict(job, prepared=dict(prep, proxy=out), host=out, words=ms(words), takes=dict(info, audio=mp3, cuts=[list(c) for c in cuts]))
    except Exception as e:  # noqa — не разобрались: монтаж как раньше
        print('перечитки: не вышло — %s' % str(e)[:300], flush=True)
        return dict(job, takes={'error': str(e)[:200]})


NEW_FX = ('fx_smart_sound', 'fx_scenes', 'fx_bleep')      # переключатели, которые приходят одним объектом direction.fx (в процессе n8n их не перечисляем)


def auto(job, work, out, vf_pre='', progress=None):
    """КН3 целиком на сервере монтажа: запись (уже скачана /vertical/fetch) + слова + сценарий коротких + вставки длинных →
    паузы и дубли → монтажный план → ролик. job: {prepared: {proxy, face}, words|transcript, script, long_inserts, preset, flags,
    direction: {pause_cut_ms, pause_keep_ms, cut_pauses, cut_retakes}}. Итог: ролик, план (v_plan.json), что вырезано, проверка."""
    p = load_preset(job.get('preset'))
    job = retell(job, work)
    tk = job.get('takes') or {}
    d = job.get('direction') or {}
    on = lambda k, dv=True: str(d.get(k, dv)).upper() in ('TRUE', '1') if not isinstance(d.get(k, dv), bool) else d.get(k, dv)  # noqa: E731
    raw_words = aai_words(job.get('words') or job.get('transcript') or [])
    if len(raw_words) < 20:
        raise VerticalError(f'в расшифровке {len(raw_words)} слов — это не запись коротких')
    sc = job.get('script') or {}
    kw = edit_args(job)
    try:
        kw['dur'] = probe((job.get('prepared') or {}).get('proxy') or job.get('host'))['duration']
    except Exception:  # noqa — длину не узнали: план как раньше, хвост поправит render
        kw['dur'] = None
    ed, by_text, chat, lt = None, '', {}, {k: tk[k] for k in ('lead', 'tail') if k in tk}
    if sc.get('segments') and on('fx_script_align'):
        try:
            raw_words, chat, lt2 = drop_chat(sc, raw_words)
            lt = dict(lt, **lt2)
        except Exception:  # noqa — не разобрались: запись целиком, как раньше
            chat = {}
    if sc.get('segments') and on('fx_script_align'):     # 22.12 (задача 72): дубли по сценарию, как у длинных; не вышло — прежнее правило
        try:
            ed = edit_plan(raw_words, sc, ear=job.get('ear'), **kw, **lt)
            toks, m = align_words(sc, ed['words'])
            if len(m) < 0.5 * len(toks):
                ed, by_text = None, f'запись мало похожа на сценарий ({round(100 * len(m) / max(1, len(toks)))} %)'
        except Exception as e:  # noqa
            ed, by_text = None, 'дубли по сценарию не сработали: ' + str(e)[:160]
    if ed is None:
        ed = edit_keep(raw_words, pause_cut=kw['pause_cut'] if kw['pauses'] else 99.0, pause_keep=kw['pause_keep'], retakes=kw['retakes'], dur=kw['dur'], **lt)
    ins, fails = inserts_from_long(job.get('script') or {}, job.get('long_inserts') or [], os.path.join(work, 'inserts'), p)
    fx = d.get('fx') if isinstance(d.get('fx'), dict) else {}       # 27.12: все переключатели направления; новые берём отсюда, прежние — из flags
    tryit = set(((job.get('script') or {}).get('v') or {}).get('try') or [])        # репетиция «с тем, что ещё выключено» (shorts_rehearsal, with_)
    new_fx = {k: str(fx.get(k) or '').upper() == 'TRUE' or k in tryit for k in NEW_FX}
    if new_fx['fx_scenes']:
        fails = map_cards(job.get('script') or {}, ins, fails, os.path.join(work, 'inserts'), p)
    plan = auto_plan(job.get('script') or {}, ed['words'], ins, ed['total'], p)
    fails += [dict(x, kind=(ins.get(x['marker']) or {}).get('kind') or '') for x in plan.get('missed') or []]
    if (job.get('flags') or {}).get('fx_hop'):       # 27.12 «Перелёт»: где происходит каждый сюжет — в план, его и правит монтажный стол
        try:
            import hop
            for s, g in zip(plan['stories'], hop.short_places(job.get('script') or {}, plan['stories'])):
                s['geo'] = g
        except Exception as e:  # noqa
            print('места сюжетов для «Перелёта» не нашлись:', str(e)[:200], flush=True)
    prep = job.get('prepared') or {}
    plan.update({'keep': ed['keep'], 'prepared': prep, 'host': prep.get('proxy') or job.get('host'), 'face': prep.get('face'),
                 'flags': dict(new_fx, **(job.get('flags') or {}))})
    if plan['flags'].get('fx_scenes'):       # 27.12 «Сцены по словам»: что известно о картах, цифрах и цитатах — в план; рисует render, ровно под длину кадра
        try:
            import sceny
            plan['facts'] = sceny.facts(job.get('script') or {}, plan)
        except Exception as e:  # noqa
            print('данные для сцен не собрались:', str(e)[:200], flush=True)
    sv = (job.get('script') or {}).get('v') or {}
    if sv.get('cover'):   # строки обложки-заставки от КН1 (19.12)
        plan['cover_lines'] = [str(x) for x in sv['cover']][:2]
    with open(os.path.join(work, 'v_plan.json'), 'w', encoding='utf-8') as f:
        json.dump(plan, f, ensure_ascii=False)
    res = render(plan, work, out, vf_pre, progress)
    res.update({'cut_s': round(ed['cut_s'] + float(tk.get('gone_s') or 0), 2), 'retakes': ed['retakes'] + int(tk.get('n') or 0), 'raw_words': len(raw_words), 'insert_fails': fails,
                'inserts_used': plan.get('used'), 'aligned': plan.get('aligned'), 'plan': os.path.join(work, 'v_plan.json'),
                'chat': chat or None, 'takes': tk or None, 'cuts_by': ed.get('by') or 'words', 'cuts_note': by_text, 'ear': (job.get('ear') or {}).get('stats')})
    seen = auto_notes(prep.get('source'), chat, tk)
    if seen and isinstance(res.get('check'), dict):      # первыми: сообщение с превью печатает четыре строки
        res['check'] = dict(res['check'], warnings=seen + list(res['check'].get('warnings') or []))
    return res


def auto_notes(source, chat, takes=None):
    """Что сервер решил сам и Алексу стоит глянуть в превью: большие перечитки, запись набок, убранные рабочие фразы (24.12, задача 83)."""
    out, src = [], source or {}
    if (takes or {}).get('note'):
        out.append(takes['note'])
    if src.get('crop'):
        out.append('Запись лежала набок: вырезал вертикальный кадр вокруг лица')
    elif int(src.get('w') or 0) > int(src.get('h') or 0) > 0:
        out.append('Запись лежала набок, лицо не нашёл: ведущий в окошке на размытом фоне')
    cut = [(k, str((chat or {}).get(q) or '').strip()) for k, q in (('в начале', 'start'), ('в конце', 'end'))]
    cut = [f'{k} — «{t if len(t) <= 60 else t[:57].rsplit(" ", 1)[0] + "…"}»' for k, t in cut if t]
    if cut:
        out.append('Не взял рабочие фразы: ' + ', '.join(cut))
    return out


# ---------- версия для Telegram (шаг 8): бот отправляет видео до 50 МБ ----------
def tg_version(src, out, max_mb=48.0):
    """Ролик ≤ max_mb: влезает — та же копия; нет — 720×1280 с битрейтом под размер (звук 128 кбит/с), не влезло — ещё раз ниже."""
    size = os.path.getsize(src)
    if size <= max_mb * 1024 * 1024:
        try:
            if os.path.exists(out):
                os.remove(out)
            os.link(src, out)
        except OSError:
            import shutil
            shutil.copyfile(src, out)
        return {'path': out, 'mb': round(size / 1048576, 1), 'reencoded': False}
    dur = max(1.0, probe(src)['duration'])
    kbps = int(max_mb * 8 * 1024 / dur * 0.92) - 128
    for _ in range(3):
        v = max(250, min(6000, kbps))
        sh(['ffmpeg', '-y', '-v', 'error', '-i', src, '-vf', 'scale=720:1280:flags=bicubic', '-c:v', 'libx264', '-preset', 'veryfast',
            '-b:v', f'{v}k', '-maxrate', f'{int(v * 1.3)}k', '-bufsize', f'{v * 2}k', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '128k',
            '-movflags', '+faststart', out], timeout=1800)
        size = os.path.getsize(out)
        if size <= max_mb * 1024 * 1024:
            return {'path': out, 'mb': round(size / 1048576, 1), 'reencoded': True, 'kbps': v}
        kbps = int(v * max_mb * 1024 * 1024 / size * 0.95)
    raise VerticalError(f'версия для Telegram не влезла в {max_mb:g} МБ ({size / 1048576:.0f} МБ)')
