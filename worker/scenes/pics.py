"""pics.py — картинки для сцен «Персона», «Документ» и «Было — стало» (28.12.2026, задача 94): только настоящие фото и скрины этого же выпуска.

portrait(путь) — портрет 4:5 вокруг лица: на снимке должен быть один человек, иначе неясно, чьё имя рядом;
sheet(путь) — скрин статьи без жёлтого маркера и место выделенной фразы: маркер по ней проведёт сама сцена;
wide(путь, w, h) — снимок во весь кадр. Не годится — ValueError с причиной: вставка остаётся прежней."""
import io
import os

import numpy as np
from PIL import Image, ImageCms, ImageOps

FACE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'models', 'face_yunet.onnx')


def load(path):
    if not path or not os.path.isfile(path) or not path.lower().endswith(('.jpg', '.jpeg', '.png', '.webp')):
        raise ValueError('нет картинки')
    im = Image.open(path)
    icc = im.info.get('icc_profile')
    im = ImageOps.exif_transpose(im)
    if icc:
        try:
            im = ImageCms.profileToProfile(im.convert('RGB'), ImageCms.ImageCmsProfile(io.BytesIO(icc)), ImageCms.createProfile('sRGB'), outputMode='RGB')
        except Exception:  # noqa — профиль битый: цвета как есть
            pass
    return im.convert('RGB')


def faces(im):
    """Лица на снимке, крупные первыми: [(x, y, w, h)] в точках снимка."""
    import cv2
    a = np.ascontiguousarray(np.asarray(im)[:, :, ::-1])
    k = min(1., 800. / max(a.shape[:2]))
    b = cv2.resize(a, (max(1, int(a.shape[1] * k)), max(1, int(a.shape[0] * k))), interpolation=cv2.INTER_AREA) if k < 1 else a
    _, f = cv2.FaceDetectorYN.create(FACE, '', (b.shape[1], b.shape[0]), .72, .3, 50).detect(b)
    return sorted(([float(v) / k for v in r[:4]] for r in (f if f is not None else [])), key=lambda r: -r[2] * r[3])


def portrait(path, w=900, h=1120):
    im = load(path)
    F = faces(im)
    if not F:
        raise ValueError('на фото не видно лица')
    x, y, fw, fh = F[0]
    if len(F) > 1 and F[1][2] * F[1][3] > .30 * fw * fh:
        raise ValueError('на фото не один человек')
    if fh < 90:
        raise ValueError('лицо слишком мелкое')
    ch = min(im.height, im.width * h / w, fh / .40)                    # лицо — 40 % высоты портрета, глаза — на 40 % от верха
    if fh > .72 * ch:
        raise ValueError('лицо обрезано')
    cw = ch * w / h
    x0, y0 = min(max(0., x + fw / 2 - cw / 2), im.width - cw), min(max(0., y + fh * .42 - ch * .40), im.height - ch)
    return im.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch))).resize((w, h), Image.LANCZOS)


def lines(a):
    """Где на скрине жёлтый маркер с буквами под ним: [(x0, y0, x1, y1)] по строкам. Жёлтое без букв (флаг, баннер) — не маркер."""
    r, g, b = (a[..., i].astype(int) for i in range(3))
    m = (r > 232) & (g > 184) & (g < 236) & (b < 96)
    rows, L = np.nonzero(m.sum(1) > max(24, a.shape[1] * .012))[0], []
    for q in np.split(rows, np.nonzero(np.diff(rows) > 3)[0] + 1) if len(rows) else []:
        y0, y1 = int(q[0]), int(q[-1]) + 1
        c = np.nonzero(m[y0:y1].sum(0) > (y1 - y0) * .25)[0]
        if not 14 <= y1 - y0 <= a.shape[0] * .16 or not len(c):
            continue
        x0, x1 = int(c[0]), int(c[-1]) + 1
        dark = float((a[y0:y1, x0:x1].max(2) < 110).mean())
        if x1 - x0 > 1.6 * (y1 - y0) and .02 < dark < .55:
            L.append((x0, y0, x1, y1))
    return L


def sheet(path, most=4):
    """→ (скрин с белым листом вместо маркера, [x0, y0, x1, y1, …] долями, сколько букв в выделенном)."""
    im = load(path)
    if im.width < 700:
        raise ValueError('скрин слишком мелкий')
    a = np.asarray(im).copy()
    L = lines(a)
    if not 1 <= len(L) <= most:
        raise ValueError('на скрине нет выделенной строки')
    if np.median(a.max(2)) < 130:
        raise ValueError('скрин тёмный')
    H, W = a.shape[:2]
    for x0, y0, x1, y1 in L:
        g = int((y1 - y0) * .55) + 6
        z = a[max(0, y0 - g):y1 + g, max(0, x0 - g):x1 + g]
        y = (z[..., 0].astype(int) - z[..., 2] > 24) & (z[..., 0] >= z[..., 1])           # чёрные буквы на жёлтом: красный канал — это они же на белом
        z[y] = z[y][:, :1]
    n = sum((x1 - x0) / ((y1 - y0) * .42) for x0, y0, x1, y1 in L)
    return Image.fromarray(a), [v for x0, y0, x1, y1 in L for v in (x0 / W, y0 / H, x1 / W, y1 / H)], int(n)


def wide(path, w, h):
    im = load(path)
    if min(im.width / w, im.height / h) < .42:
        raise ValueError('снимок слишком мелкий')
    return ImageOps.fit(im, (w, h), Image.LANCZOS)
