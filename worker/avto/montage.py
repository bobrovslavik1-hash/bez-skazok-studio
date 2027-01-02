# -*- coding: utf-8 -*-
"""Монтаж роликов «Автоматизации» (02.01.2027, задача 102): говорящая голова с одного или двух телефонов + вставки по теме.

Движок кадра и звука — тот же, что у коротких новостей (vertical.py): копия записи, паузы и дубли, субтитры, писк, −14 LUFS.
Здесь — то, чего у новостей нет:
  • два телефона: совмещаются по звуку (хлопать не нужно), у второго — те же кадры по счёту; «перескок» ставится на склейках и концах фраз;
    цвет второго телефона подтягивается к первому по лицу, звук берётся с того, где голос чище;
  • один телефон: «второй ракурс» — наезд на тех же местах;
  • вставки: рисованные сцены и живые экраны Студии (stage.js), их моменты стоят на словах ведущего. Откуда берутся: метки [1]…[/1] сценария
    → план вставок для речи без сценария (job.plan, его пишет Студия через Claude) → база вставок (job.base) по словам речи;
  • свои клипы: файл без речи, в имени — слова, на которых его показать («расходы.mov»);
  • крючок в первые секунды и вопрос в конце — крупной надписью; последние слова — всегда лицом в камеру, без вставок;
  • 9:16 и 16:9 — по тому, как держали телефон.
Ничего из этого не вышло — ролик соберётся проще: без второго ракурса, без вставки, без надписи; причина — в notes."""
import asyncio
import difflib
import json
import os
import re
import subprocess
import time

import numpy as np

import multicam as MC
import vertical as V9
from avto import shoot

HERE = os.path.dirname(os.path.abspath(__file__))
PAUSE_CUT, PAUSE_KEEP = 0.36, 0.08       # короткому ролику паузы нужны короче, чем новостям (0,6 / 0,12)
INS_MIN, INS_MAX = 2.2, 8.0              # вставка: короче не разглядеть, длиннее — уже не говорящая голова
SHARE = 0.58                             # вставки — не больше этой доли ролика (лицо держит доверие), если лицо вообще есть
HOOK_S, CTA_S = 2.8, 4.0


# ---------- мелочи ----------
def norm(w):
    return re.sub(r'[^0-9a-zа-я$%€]', '', str(w).lower().replace('ё', 'е'))


def _toks(s):
    return [x for x in (norm(w) for w in re.split(r'[\s\-—–/]+', str(s))) if x]


def find(words, phrase, lo=0, hi=None):
    """Где в словах речи сказано phrase: слова по порядку, каждое — началом («кнопк» = «кнопкой»). → (первый, последний) или None."""
    ph, hi = _toks(phrase), len(words) if hi is None else hi
    if not ph:
        return None
    for i in range(lo, hi - len(ph) + 1):
        if all(norm(words[i + k][2]).startswith(p) for k, p in enumerate(ph)):
            return i, i + len(ph) - 1
    return None


def load_base(items=None):
    """База вставок — по id. Её хранит и присылает Студия (studio/app/avto/base.json): одна на показ, подбор Claude и монтаж."""
    return {x['id']: x for x in items or [] if isinstance(x, dict) and x.get('id')}


# ---------- записи: кто есть кто ----------
def front(path, size):
    """Насколько лицо смотрит в камеру (0…1) — по носу между глазами; нет лица — 0. Главная камера — та, в которую говорят."""
    try:
        import cv2
        dur, got = V9.probe(path)['duration'] or 1, []
        for i in range(5):
            r = subprocess.run(['ffmpeg', '-v', 'error', '-ss', '%.2f' % (dur * (i + .5) / 5), '-i', path, '-frames:v', '1', '-vf', 'scale=%d:%d' % size, '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'],
                               capture_output=True, timeout=60)
            if len(r.stdout) != size[0] * size[1] * 3:
                continue
            _, F = cv2.FaceDetectorYN.create(V9.FACE_MODEL, '', size, .7).detect(np.frombuffer(r.stdout, np.uint8).reshape(size[1], size[0], 3))
            if F is None or not len(F):
                got.append(0.0)
                continue
            f = max(F, key=lambda x: x[2] * x[3])
            e0, e1, nose = float(f[4]), float(f[6]), float(f[8])
            got.append(max(0.0, 1 - 2 * abs(nose - (e0 + e1) / 2) / max(1.0, abs(e1 - e0))))
        return round(float(np.mean(got)), 3) if got else 0.0
    except Exception as e:  # noqa — без проверки главная та, что длиннее
        print('куда смотрит лицо, не понял:', str(e)[:160], flush=True)
        return 0.0


def snr(path):
    """Насколько голос громче фона, дБ: 90-й против 10-го перцентиля громкости по 50 мс."""
    x = MC.audio_mono(path)
    n = MC.SR // 20
    k = len(x) // n
    if k < 20:
        return 0.0
    r = np.sqrt((x[:k * n].astype(np.float64).reshape(k, n) ** 2).mean(1)) + 1e-6
    return round(float(20 * np.log10(np.percentile(r, 90) / np.percentile(r, 10))), 1)


def sync(a, b):
    """Второй телефон во времени первого: t1 = t2 + offset. Длинные — multicam.sync (с дрейфом часов), короткие — то же по окнам, которые в них помещаются."""
    ia, ib = MC.ffprobe(a), MC.ffprobe(b)
    if not ia['audio'] or not ib['audio']:
        return {'ok': False, 'why': 'нет звука'}
    short = min(ia['duration'], ib['duration'])
    if short > 90:
        return MC.sync(a, b)
    xa, xb = MC.audio_mono(a), MC.audio_mono(b)
    ea, eb = MC.envelope(xa), MC.envelope(xb)
    if not len(ea) or not len(eb):
        return {'ok': False, 'why': 'запись короче 5 секунд'}
    need = min(20.0, max(4.0, short * .5))
    c = MC.coarse(ea, eb, min_overlap=need)
    if not c:
        return {'ok': False, 'why': 'записи не перекрываются'}
    lag, fa, fb = c['lag'], MC.env_fine(xa), MC.env_fine(xb)
    lo, hi = max(0.0, lag), min(ia['duration'], lag + ib['duration'])
    span, fine = min(12.0, max(3.0, (hi - lo) * .45)), []
    for at in MC.loud_spots(xa, span=span, step=max(1.0, span / 4), n=4, t0=lo + .2, t1=hi - span - .3) or [lo + .2]:
        r = MC.refine(fa, fb, lag, at, span=span)
        if r and r[1] > .3:
            fine.append(r)
    res = {'ok': False, 'ncc': round(c['ncc'], 3), 'psr': round(c['psr'], 2), 'overlap': round(c['overlap'], 1), 'ppm': 0.0}
    if fine:
        lf = float(np.median([z[0] for z in fine]))
        if abs(lf - lag) <= .04:
            lag, res['q'] = lf, round(max(z[1] for z in fine), 3)
    lag += (ia['a_start'] - ia['f_start']) - (ib['a_start'] - ib['f_start'])
    res['offset'] = round(float(lag), 4)
    res['ok'] = bool(c['psr'] >= 1.25 and c['ncc'] >= .12 and (res.get('q') or 0) >= .45 or (res.get('q') or 0) >= .7)
    if not res['ok']:
        res['why'] = 'звук не совпал (%.2f / %.2f / %.2f)' % (c['ncc'], c['psr'], res.get('q') or 0)
    return res


def group(files, log=print):
    """Файлы папки → съёмки: одна речь с двух телефонов — одна съёмка; без голоса — клип-вставка. files: [{path, name, …}] → [[главный, второй?], …], [клипы]."""
    info = []
    for f in files:
        p = V9.probe(f['path'])
        ff = MC.ffprobe(f['path'])
        talk = ff['audio'] and p['duration'] >= 5 and snr(f['path']) >= 9 and MC.speech_db(MC.audio_mono(f['path'])) > -48
        info.append(dict(f, dur=p['duration'], w=p['w'], h=p['h'], talk=bool(talk)))
    takes, clips = [], [f for f in info if not f['talk']]
    for f in sorted((x for x in info if x['talk']), key=lambda x: -x['dur']):
        for t in takes:
            if len(t) == 1:
                s = sync(t[0]['path'], f['path'])
                log('пара %s + %s: %s' % (t[0].get('name'), f.get('name'), s))
                if s['ok']:
                    t.append(dict(f, sync=s))
                    break
        else:
            takes.append([f])
    return [lead(t) for t in takes], clips


def speech(path):
    """Где в записи говорят: (первая секунда, последняя) — по громкости, без распознавания."""
    x = MC.audio_mono(path)
    n = MC.SR // 10
    k = len(x) // n
    if k < 10:
        return 0.0, 0.0
    r = np.sqrt((x[:k * n].astype(np.float64).reshape(k, n) ** 2).mean(1)) + 1e-6
    lo, hi = np.percentile(r, 10), np.percentile(r, 90)
    on = np.convolve((r > lo + (hi - lo) * .3).astype(float), np.ones(5), 'same') >= 3
    i = np.flatnonzero(on)
    return (float(i[0]) / 10, float(i[-1]) / 10 + .1) if len(i) else (0.0, k / 10)


def lead(t):
    """Какая из двух записей главная: та, в которую смотрит лицо, — но только если она застала всю речь; иначе первая (она длиннее)."""
    if len(t) < 2:
        return t
    a, b = t[0], t[1]
    size = (480, 270) if a['w'] > a['h'] else (270, 480)
    off, (s0, s1) = float(b['sync']['offset']), speech(a['path'])
    sn = dict(b['sync'], offset=round(-off, 4), ppm=-float(b['sync'].get('ppm') or 0))
    turn, all_in = [{k: v for k, v in b.items() if k != 'sync'}, dict(a, sync=sn)], off <= s0 - .1 and off + b['dur'] >= s1
    if a['w'] > a['h'] > 0 and b['w'] < b['h']:       # один телефон лежал, другой стоял: ролик вертикальный, из лежачего берём середину с лицом
        return turn if all_in else [a]
    if a['w'] < a['h'] and b['w'] > b['h']:
        return t
    fa, fb = front(a['path'], size), front(b['path'], size)
    print('куда смотрит лицо: %s — %.2f, %s — %.2f; речь %.1f–%.1f с' % (a.get('name'), fa, b.get('name'), fb, s0, s1), flush=True)
    return turn if fb > fa + .12 and all_in else t


# ---------- второй ракурс ----------
def skin(path, face, size):
    """Средний цвет лица (R, G, B) — по нему второй телефон подкрашивается под первый."""
    dur, out = V9.probe(path)['duration'] or 1, []
    w, h = size
    for i in range(5):
        r = subprocess.run(['ffmpeg', '-v', 'error', '-ss', '%.2f' % (dur * (i + .5) / 5), '-i', path, '-frames:v', '1', '-vf', 'scale=%d:%d' % size, '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True, timeout=60)
        if len(r.stdout) != w * h * 3:
            continue
        im = np.frombuffer(r.stdout, np.uint8).reshape(h, w, 3).astype(np.float32)
        fw = float(face.get('fw') or face['fh'] * .75 * h / w)
        x0, x1 = int((face['cx'] - fw * .28) * w), int((face['cx'] + fw * .28) * w)
        y0, y1 = int((face['ey'] + face['fh'] * .05) * h), int((face['ey'] + face['fh'] * .38) * h)
        box = im[max(0, y0):max(1, y1), max(0, x0):max(1, x1)]
        if box.size:
            out.append(np.median(box.reshape(-1, 3), 0))
    return np.median(np.array(out), 0) if out else None


def second(V, main, other, s, dur, work, vf):
    """Копия второго телефона во времени первого: тот же размер, 30 к/с, кадр в кадр. → {proxy, face, cover: [с, по]} или None."""
    out = os.path.join(work, 'cam2.mp4')
    i2, off, k = V.probe(other), float(s['offset']), 1.0 + float(s.get('ppm') or 0) * 1e-6
    pre = (vf.rstrip(',') + ',') if vf else ''
    box = V.turned_box(other, i2)
    if box:
        pre = f"crop={box['w']}:{box['h']}:{box['x']}:0," + pre
    V.sh(['ffmpeg', '-y', '-v', 'error', '-i', other, '-map', '0:v:0', '-an', '-vf',
          "setpts='(PTS-STARTPTS+%.6f/TB)*%.9f',trim=start=0,fps=%d:start_time=0:round=near,%sscale=%d:%d:force_original_aspect_ratio=increase:flags=bicubic,crop=%d:%d,setsar=1,"
          "tpad=stop_mode=clone:stop_duration=%.3f,trim=end=%.3f,setpts=PTS-STARTPTS" % (off, k, V.FPS, pre, V.PROXY_W, V.PROXY_H, V.PROXY_W, V.PROXY_H, dur + 2, dur)]
         + V.VMID + ['-g', '30', '-movflags', '+faststart', out], timeout=7200)
    face = V.detect_face(out)
    cover = [max(0.0, off) + .1, min(dur, off + i2['duration']) - .1]
    return {'proxy': out, 'face': face, 'cover': cover, 'sync': s}


def same_colour(V, a, face_a, c2, work):
    """Подтянуть цвет второго телефона к первому: усиление по каналам, не больше 22 % — дальше заметно, что «покрасили»."""
    size = (270, 480) if not V.WIDE else (480, 270)
    x, y = skin(a, face_a, size), skin(c2['proxy'], c2['face'], size)
    if x is None or y is None or min(y) < 8:
        return None
    g = np.clip(x / y, .82, 1.22)
    if np.abs(g - 1).max() < .03:
        return None
    out = os.path.join(work, 'cam2c.mp4')
    V.sh(['ffmpeg', '-y', '-v', 'error', '-i', c2['proxy'], '-an', '-vf', 'colorchannelmixer=rr=%.3f:gg=%.3f:bb=%.3f,format=yuv420p' % tuple(float(v) for v in g)] + V.VMID + ['-g', '30', out], timeout=7200)
    os.replace(out, c2['proxy'])
    return [round(float(v), 3) for v in g]


CLEAN = 'highpass=f=70,afftdn=nr=10:nf=-40:tn=1'      # та же чистка голоса, что у длинных


def voice(V, proxy, other=None, off=0.0):
    """Звук копии: чистка; other — взять голос второго телефона (он слышнее), сдвинув во время первого."""
    tmp, dur = proxy + '.v.mp4', V.probe(proxy)['duration']
    if other:
        sh = 'adelay=%d:all=1' % round(off * 1000) if off >= 0 else 'atrim=start=%.3f,asetpts=PTS-STARTPTS' % -off
        cmd = ['-i', proxy, '-i', other, '-filter_complex', '[1:%s]aresample=async=1:first_pts=0,%s,%s,aresample=%d,apad,atrim=end=%.3f[a]' % (V.audio_map(other)[1].split(':')[1], sh, CLEAN, V.SR, dur), '-map', '0:v:0', '-map', '[a]']
    else:
        cmd = ['-i', proxy, '-map', '0:v:0', '-map', '0:a:0', '-af', CLEAN]
    V.sh(['ffmpeg', '-y', '-v', 'error', *cmd, '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-ar', str(V.SR), '-movflags', '+faststart', tmp], timeout=1800)
    os.replace(tmp, proxy)


# ---------- вставки: где стоят и на каких словах их моменты ----------
MARK = re.compile(r'\[(/?)(\d+)\]')


def marks(script):
    """Метки сценария: «[1] закидываю видео в папку [/1]» → чистый сценарий и {номер: [с какого слова, до какого]} (слова — как у vertical._script_tokens)."""
    sc, at, n = json.loads(json.dumps(script or {})), {}, 0
    for s in sc.get('segments') or []:
        out = []
        for tok in re.split(r'\s+', re.sub(r'\(\([^()]*\)\)', ' ', str(s.get('text') or ''))):      # ((показать на экран)) — пометка для ведущего, её не читают
            for m in MARK.finditer(tok):
                k = n + (1 if V9.wnorm(MARK.sub('', tok[:m.start()])) else 0)      # метка без пробела: «три[/2]» — слово ещё внутри вставки
                if m.group(1):
                    at.setdefault(m.group(2), [k, None])[1] = k - 1
                else:
                    at[m.group(2)] = [k, None]
            t = MARK.sub('', tok)
            if t:
                out.append(t)
                n += 1 if V9.wnorm(t) else 0
        s['text'] = ' '.join(out)
    return sc, at


def _end(words, i, b_min, b_max):
    """Где закончить вставку: конец фразы после слова i, не раньше b_min и не позже b_max."""
    best = None
    for k in range(i, len(words)):
        e = float(words[k][1])
        if e > b_max:
            break
        nxt = float(words[k + 1][0]) if k + 1 < len(words) else e + 1
        if e >= b_min:
            best = best or (min(e + .12, (e + nxt) / 2 + .04))
            if re.search(r'[.!?…,:;]$', str(words[k][2])) or nxt - e > .14:
                return min(e + .12, (e + nxt) / 2 + .04)
    return best if best is not None else b_max


def moments(words, i0, i1, keys, a):
    """Секунды моментов вставки (от её начала) — на словах keys внутри слов i0…i1; не сказано — None: сцена расставит сама."""
    out, j = [], i0
    for k in keys or []:
        r = None
        for alt in str(k or '').split('|'):
            q = find(words, alt, j, min(len(words), i1 + 1))
            if q and (r is None or q[0] < r[0]):
                r = q
        out.append(round(max(.05, float(words[r[0]][0]) - a), 3) if r else None)
        j = r[0] + 1 if r else j
    return out


def _item(x, a, b, i0, i1, words, why):
    a, b = max(0.0, a), max(a + INS_MIN, b)
    d = dict(x, a=a, b=min(b, a + float(x.get('max') or INS_MAX)), why=why)
    d['m'] = moments(words, i0, i1, x.get('b'), a)
    return d


def from_script(script, at, words, V, base):
    """Вставки по меткам сценария: начало — слово после [n], конец — [/n] или конец фразы после последнего момента."""
    toks, m = V.align_words(script, words)
    good, out, fails = V._read_words(toks, m, words), [], []
    ins = {str(x.get('marker')): x for x in script.get('inserts') or []}
    for k, (t0, t1) in sorted(at.items(), key=lambda q: q[1][0]):
        x = ins.get(k)
        if not x:
            continue
        x = dict(base.get(x.get('base')) or {}, **{q: v for q, v in x.items() if v is not None})
        if not x.get('scene'):
            fails.append({'marker': k, 'why': 'в базе нет вставки «%s»' % x.get('base')})
            continue
        i0 = next((good[t] for t in range(t0, min(len(toks), t0 + 6)) if t in good), None)
        if i0 is None:
            fails.append({'marker': k, 'why': 'эти слова не прозвучали'})
            continue
        i1 = next((good[t] for t in range(t1, max(t0 - 1, t1 - 6), -1) if t in good), None) if t1 is not None else None
        a = float(words[i0][0]) - .06
        if i1 is not None and i1 >= i0:
            e, nxt = float(words[i1][1]), float(words[i1 + 1][0]) if i1 + 1 < len(words) else float(words[i1][1]) + .3
            b = min(e + .14, (e + nxt) / 2 + .04)
            if b - a < INS_MIN:
                b = _end(words, i1, a + INS_MIN, a + INS_MAX)
        else:
            i1 = next((i for i in range(i0, len(words)) if float(words[i][1]) >= a + float(x.get('s') or 3.4) - .4), len(words) - 1)
            b = _end(words, i1, a + INS_MIN, a + INS_MAX)
            i1 = max(i for i in range(i0, len(words)) if float(words[i][0]) < b) if b > a else i1
        out.append(_item(dict(x, marker=k), a, b, i0, i1, words, 'сценарий'))
    return out, fails


def from_plan(plan, words, base):
    """Вставки плана, который Студия составила по расшифровке (речь без сценария): {from: «слова», to: «слова», scene|base, d, b}."""
    out, fails, j = [], [], 0
    for n, x in enumerate(plan or []):
        q = find(words, x.get('from') or '', j) or find(words, x.get('from') or '')
        if not q:
            fails.append({'marker': str(n + 1), 'why': 'нет слов «%s»' % str(x.get('from'))[:40]})
            continue
        x = dict(base.get(x.get('base')) or {}, **{k: v for k, v in x.items() if v is not None})
        if not x.get('scene'):
            fails.append({'marker': str(n + 1), 'why': 'в базе нет вставки «%s»' % x.get('base')})
            continue
        a = float(words[q[0]][0]) - .06
        r = find(words, x.get('to') or '', q[0]) if x.get('to') else None
        b = float(words[r[1]][1]) + .12 if r and float(words[r[1]][1]) - a <= INS_MAX else _end(words, q[1], a + max(INS_MIN, float(x.get('s') or 3.2) - .6), a + INS_MAX)
        i1 = max(i for i in range(q[0], len(words)) if float(words[i][0]) < b)
        out.append(_item(dict(x, marker=x.get('marker') or 'p%d' % (n + 1)), a, b, q[0], i1, words, 'план'))
        j = q[1]
    return out, fails


def from_base(base, words, busy, clips=()):
    """Вставки по словам речи: у каждой записи базы — свои слова; одна запись — один раз; между вставками — хотя бы 1,6 с лица. busy — занятые промежутки."""
    out, own = [], []
    for c in clips:      # свой клип: «расходы и баланс.mov» — показать на слове «расходы»
        name = re.sub(r'\.\w+$', '', str(c.get('name') or ''))
        keys = [w[:max(4, len(w) - 2)] for w in _toks(name) if len(w) > 3 and not re.fullmatch(r'img\w*|\d+|copy|копия|screenrecording|rpreplay\w*|final', w)]
        if keys:
            own.append({'id': 'clip:' + name, 'words': keys, 'clip': c, 'pr': 9})
    for x in sorted(own + list(base.values()), key=lambda q: -float(q.get('pr') or 1)):
        for k in x.get('words') or []:
            q = find(words, k)
            while q:
                a = float(words[q[0]][0]) - .06
                b = _end(words, q[1], a + max(INS_MIN, float(x.get('s') or 3.2) - .5), a + min(INS_MAX, float(x.get('s') or 3.2) + 1.2))
                if all(b + 1.6 <= c or a >= d + 1.6 for c, d in busy):
                    break
                q = find(words, k, q[0] + 1)
            if q:
                i1 = max(i for i in range(q[0], len(words)) if float(words[i][0]) < b)
                out.append(_item(dict(x, marker='b' + str(len(out) + 1)), a, b, q[0], i1, words, 'слово «%s»' % words[q[0]][2].strip('.,!?:;')))
                busy = busy + [(out[-1]['a'], out[-1]['b'])]
                break
    return sorted(out, key=lambda q: q['a'])


def settle(ins, total, hook, last, share):
    """Порядок: первые секунды и последние слова — лицо; вставки не налезают; дырка короче 1,1 с между соседними — впритык; доля — не больше share."""
    out, notes = [], []
    for x in sorted(ins, key=lambda q: q['a']):
        x = dict(x)
        lo = 0.0 if x.get('first') else hook
        if x['a'] < lo:
            cut = lo - x['a']
            x['a'], x['m'] = lo, [None if v is None else max(.05, v - cut) for v in x['m']]
        x['b'] = min(x['b'], last)
        if out and x['a'] < out[-1]['b'] + 1.1:
            if x['a'] - out[-1]['a'] >= INS_MIN:
                out[-1]['b'] = x['a']
            else:
                notes.append('вставка «%s» не поместилась рядом с «%s»' % (x.get('id') or x.get('scene'), out[-1].get('id') or out[-1].get('scene')))
                continue
        if x['b'] - x['a'] < INS_MIN - .5:
            notes.append('вставке «%s» не хватило места' % (x.get('id') or x.get('scene')))
            continue
        out.append(x)
    while out and sum(x['b'] - x['a'] for x in out) > share * total:
        i = min(range(len(out)), key=lambda k: (out[k]['why'] == 'сценарий', float(out[k].get('pr') or 1), -(out[k]['b'] - out[k]['a'])))
        if out[i]['why'] == 'сценарий':
            break
        notes.append('вставок больше %d %% ролика — убрал «%s»' % (share * 100, out[i].get('id') or out[i].get('scene')))
        out.pop(i)
    return out, notes


# ---------- кадры ведущего: перескоки ----------
def jumps(words, bounds, a, b, lo=1.5, hi=4.4, want=2.9):
    """Где сменить план на отрезке [a, b]: сначала — места, где из речи что-то вырезано (там картинка и так прыгает), потом концы фраз и вдохи."""
    c = {round(t, 3): 3.0 for t in bounds if a + .9 < t < b - .9}
    for w, n in zip(words, words[1:]):
        t = (float(w[1]) + float(n[0])) / 2
        if a + .9 < t < b - .9:
            s = 2.0 if re.search(r'[.!?…]$', str(w[2])) else 1.4 if re.search(r'[,:;—]$', str(w[2])) else min(1.0, (float(n[0]) - float(w[1])) * 5)
            c[round(t, 3)] = max(c.get(round(t, 3), 0), s)
    out, cur = [], a
    while b - cur > lo * 2:
        near = [(v - abs(t - cur - want) * .55, t) for t, v in c.items() if cur + lo <= t <= min(cur + hi, b - lo)]
        if not near or (b - cur <= hi and max(near)[0] < 1.0):
            break
        cur = max(near)[1]
        out.append(cur)
    return out


def shots(total, words, bounds, ins, cam2, hook, last, face, wide):
    """Ролик по кадрам: вставки на своих местах, между ними — ведущий с перескоками. Первый и последний кадр — камера 1, прямо в глаза."""
    segs, k, edge = [], 0, [0.0] + [v for x in ins for v in (x['a'], x['b'])] + [total]
    plans2 = [('host', 1), ('host', 2), ('close', 1), ('close', 2)]      # два телефона
    plans1 = [('host', 1), ('close', 1)]                                 # один: общий и наезд

    def ok2(a, b, back):
        return bool(cam2) and all(cam2['cover'][0] <= q <= cam2['cover'][1] for q in (back(a), back(max(a, b - .05))))
    for i in range(0, len(edge), 2):
        a, b = edge[i], edge[i + 1]
        if b - a > 1e-3:
            marks_ = [a] + jumps(words, bounds, a, b) + [b]
            for t0, t1 in zip(marks_, marks_[1:]):
                seq = plans2 if cam2 and ok2(t0, t1, cam2['back']) else plans1
                lay, cam = seq[k % len(seq)]
                k += 1
                if t0 < hook - .05:
                    lay, cam = 'host', 1
                elif t1 > last + .05 and t0 >= last - .6:
                    lay, cam = ('close' if segs and segs[-1]['layout'] == 'host' and segs[-1].get('cam', 1) == 1 and not segs[-1].get('insert') else 'host'), 1
                elif segs and not segs[-1].get('insert') and (segs[-1]['layout'], segs[-1].get('cam', 1)) == (lay, cam):
                    lay, cam = seq[k % len(seq)]
                    k += 1
                segs.append({'t0': t0, 't1': t1, 'layout': lay if face else 'host', 'cam': cam if face else 1})
        if i // 2 < len(ins):
            x = ins[i // 2]
            segs.append({'t0': x['a'], 't1': x['b'], 'layout': 'window' if x.get('bubble') and face and x.get('scene') != 'ekran' else 'voice',
                         'window': bool(x.get('bubble') and face), 'insert': {'path': x['path'], 'kind': 'video', 'own': True, 'marker': x['marker'], 'scene': x.get('scene') or 'clip', 'mute': bool(x.get('mute')),
                                                                             'audio_db': x.get('audio_db', -20), 'ss': float(x.get('ss') or 0)}, 'trans': 'cut'})
    return segs


# ---------- всё вместе ----------
BRAND = {x.lower(): x for x in ('YouTube', 'Facebook', 'Instagram', 'Threads', 'Telegram', 'Claude', 'TikTok', 'ChatGPT', 'Google', 'iPhone', 'Meta', 'WhatsApp')}
SOUND = dict(zip('абвгдезийклмнопрстуфхыэ', 'abvgdeziiklmnoprstufhie'), ё='e', ю='u', ч='ch', ш='sh')      # как слышится — латиницей


def brand(core):
    """Распознаватель мешает буквы: «Yтуbe», «Телеgram» → YouTube, Telegram. Чисто русские слова не трогаем."""
    if not re.search(r'[a-z]', core, re.I):
        return None
    if not re.search(r'[а-яё]', core, re.I):
        return BRAND.get(core.lower())
    lat = ''.join(SOUND.get(c, c) for c in core.lower())
    q, name = max((difflib.SequenceMatcher(None, lat, k).ratio(), v) for k, v in BRAND.items())
    return name if q >= .72 else None


def words_of(tr, fix=None):
    """Слова распознавателя [{text, start, end}] в мс → [[с, с, слово]]. Слово, разорванное паузой («Т … ут»), — снова одно; «Youтubе» — буквами бренда;
    fix — поправки к расслышанному от Студии {как расслышал: как надо}."""
    out = []
    for w in tr:
        if isinstance(w, dict) and w.get('cont') and out:
            p = out[-1]
            out[-1] = dict(p, text=p['text'] + str(w.get('text') or ''), start=w['start'] if p['end'] - p['start'] < 90 and w['start'] - p['end'] > 300 else p['start'], end=w['end'])
        else:
            out.append(w)
    ws, fix = V9.aai_words({'words': out}) if out and isinstance(out[0], dict) else V9.aai_words(out), {norm(k): str(v) for k, v in (fix or {}).items()}
    for w in ws:
        core = re.sub(r'^\W+|\W+$', '', w[2])
        new = fix.get(norm(core))
        new = brand(core) if new is None else new
        if new:
            w[2] = w[2].replace(core, new)
    return ws


def fillers(ws):
    """Без «э», «эм», «мм» — их вырезает и монтаж новостей."""
    bad = {'э', 'ээ', 'эээ', 'эм', 'эмм', 'мм', 'ммм', 'хм', 'гм', 'ам'}
    return [w for w in ws if norm(w[2]) not in bad]


def build(job, work, out, run, words_fn, vf=lambda p: '', step=lambda pct, label: None):
    """Ролик целиком. job: {files: [{path, name}] — одна съёмка (1–2 телефона), clips, script, plan, base, hook, cta, flags, words?}.
    run — запустить съёмку сцены (корутину с браузером) и дождаться; words_fn(звук) → слова распознавателя; vf(путь) — фильтр HDR → SDR."""
    t_all, notes = time.time(), []
    os.makedirs(work, exist_ok=True)
    files = list(job['files'])
    wide = V9.probe(files[0]['path'])
    wide = wide['w'] > wide['h'] and job.get('format') != 'vertical'
    V = V9.wide() if wide else V9
    main = files[0]['path']
    step(4, 'Лёгкая копия записи')
    prep = V.prepare(main, work, vf(main))
    dur, face, cam2 = V.probe(prep['proxy'])['duration'], prep.get('face'), None
    if len(files) > 1:
        try:
            step(14, 'Второй телефон: совмещаю по звуку')
            s = files[1].get('sync') or sync(main, files[1]['path'])
            if not s.get('ok'):
                raise RuntimeError(s.get('why') or 'звук не совпал')
            cam2 = second(V, main, files[1]['path'], s, dur, work, vf(files[1]['path']))
            if not cam2['face']:
                raise RuntimeError('на записи второго телефона нет лица')
            if cam2['cover'][1] - cam2['cover'][0] < 4:
                raise RuntimeError('второй телефон снимал слишком мало')
            cam2['gain'] = same_colour(V, prep['proxy'], face, cam2, work) if face else None
        except Exception as e:  # noqa — второй ракурс не вышел: ролик с одного телефона
            notes.append('второй телефон не взял: ' + str(e)[:160])
            cam2 = None
    # звук: чище тот, где голос дальше от фона
    try:
        if cam2:
            q1, q2 = snr(main), snr(files[1]['path'])
            use2 = q2 > q1 + 4 and cam2['cover'][0] < 1.0 and cam2['cover'][1] > dur - 1.0
            voice(V, prep['proxy'], files[1]['path'] if use2 else None, cam2['sync']['offset'])
            if use2:
                notes.append('звук взял со второго телефона: голос там чище (%.0f дБ против %.0f)' % (q2, q1))
        else:
            voice(V, prep['proxy'])
    except Exception as e:  # noqa
        notes.append('голос не почистился: ' + str(e)[:120])
    step(20, 'Слушаю запись')
    raw = job.get('words') or words_fn(prep['proxy'])
    ws = fillers(words_of(raw, job.get('fix')))
    if len(ws) < 4:
        raise RuntimeError('в записи не слышно речи (слов: %d)' % len(ws))
    script, at = marks(job.get('script') or {})
    # паузы и дубли
    ed, by = None, ''
    if script.get('segments'):
        try:
            jb = V.retell({'prepared': prep, 'words': [{'start': int(w[0] * 1000), 'end': int(w[1] * 1000), 'text': w[2]} for w in ws], 'script': script, 'direction': {}}, work)
            if (jb.get('takes') or {}).get('pieces', 0) > 1:
                cam2, prep = None, jb['prepared']          # перечитал куски в другом порядке — запись собрана заново, второй телефон с ней не совпадёт
                notes.append(jb['takes'].get('note') or 'перечитанное поставил на место')
            ws2 = V.aai_words(jb['words'])
            ws2, chat, lt = V.drop_chat(script, ws2)
            ed = V.edit_plan(ws2, script, PAUSE_CUT, PAUSE_KEEP, dur=V.probe(prep['proxy'])['duration'], **lt)
            toks, m = V.align_words(script, ed['words'])
            if len(m) < .5 * len(toks):
                ed, by = None, 'говорил не по сценарию (совпало %d %% слов) — вставки по словам речи' % (100 * len(m) / max(1, len(toks)))
        except Exception as e:  # noqa
            ed, by = None, 'сверка со сценарием не вышла: ' + str(e)[:140]
    free = ed is None
    if free:
        ed = V.edit_keep(ws, pause_cut=PAUSE_CUT, pause_keep=PAUSE_KEEP, dur=dur)
        if by:
            notes.append(by)
    words, total = ed['words'], ed['total']
    if script.get('segments') and not free:       # титры — буквами сценария
        toks, m = V.align_words(script, words)
        cap = V._captions(toks, V._read_words(toks, m, words), words, script['segments'])
        rd = V._read_words(toks, m, words)
        words = [[w[0], w[1], cap.get({v: k for k, v in rd.items()}.get(i), w[2])] for i, w in enumerate(words)]
    words = V._no_echo(words)
    bounds = V.cut_bounds(ed['keep'])
    hmap = V.host_map(ed['keep'])

    def back(t):       # секунда ролика → секунда записи
        f = V.frames(t)
        return next(((src + f - a) / V.FPS for a, src, n in hmap if a <= f < a + n), dur)
    if cam2:
        cam2['back'] = back
    step(26, 'Вставки: что показать и на каких словах')
    base = load_base(job.get('base'))
    sents = [i for i, w in enumerate(words) if re.search(r'[.!?…]$', str(w[2]))]
    i_last = (sents[-2] + 1 if len(sents) > 1 and sents[-1] >= len(words) - 1 else sents[-1] + 1 if sents and sents[-1] < len(words) - 1 else max(0, len(words) - 8))
    last = max(total * .55, min(float(words[min(i_last, len(words) - 1)][0]) - .05, total - 1.6), total - 7.0)
    hook_l = [str(x) for x in ((job.get('hook') or script.get('hook') or [])) if str(x).strip()][:3]
    hook = min(HOOK_S if face else 2.2, total * .2)
    if not face:      # показывать в конце нечего — вставки идут почти до вопроса
        last = max(last, total - CTA_S)
    ins, fails = [], []
    if not free and at:
        ins, fails = from_script(script, at, words, V, base)
    elif job.get('plan'):
        ins, fails = from_plan(job['plan'], words, base)
    if free or job.get('clips'):
        ins += from_base(base if free else {}, words, [(x['a'], x['b']) for x in ins], job.get('clips') or [])
    ins, n2 = settle(ins, total, hook, last, SHARE if face else .92)
    notes += n2
    # съёмка вставок
    spec_wh = (1920, 1080) if wide else (1080, 1920)
    try:
        lufs = float((V.loudness(prep['proxy']) or {}).get('input_i') or -20)
    except Exception:  # noqa
        lufs = -20.0
    done = []
    os.makedirs(os.path.join(work, 'ins'), exist_ok=True)
    for n, x in enumerate(ins):
        step(28 + 32 * n / max(1, len(ins)), 'Рисую вставку %d из %d' % (n + 1, len(ins)))
        try:
            if x.get('clip'):
                x.update(path=x['clip']['path'], mute=True, scene='')
            else:
                sp = {'scene': x['scene'], 'd': screens(x.get('d') or {}, wide), 'b': x['m'], 's': round(x['b'] - x['a'] + .15, 3), 'w': spec_wh[0], 'h': spec_wh[1], 'bubble': bool(x.get('bubble') and face), 'night': bool(x.get('night'))}
                r = run(lambda br, sp=sp, n=n: shoot.scene(br, sp, os.path.join(work, 'ins', 'i%02d.mp4' % n)))
                notes += ['вставка «%s»: %s' % (x.get('id') or x['scene'], w) for w in r['warn']]
                x.update(path=r['path'], audio_db=round(max(-32.0, min(0.0, lufs + 6)), 1))
            done.append(x)
        except Exception as e:  # noqa — вставка не нарисовалась: на её месте ведущий
            fails.append({'marker': x['marker'], 'why': str(e)[:200]})
    ins = done
    # надписи: крючок и вопрос
    step(61, 'Крючок и надписи')
    with open(os.path.join(HERE, 'preset%s.json' % ('169' if wide else '916')), encoding='utf-8') as f:
        preset = V._merge(json.load(f), job.get('preset') or {})
    tops = []
    cta = str(job.get('cta') or script.get('cta') or '').strip()
    try:
        first = ins[0]['a'] if ins else total
        if hook_l:
            png = os.path.join(work, 'hook.png')
            r = run(lambda br: shoot.label(br, hook_l, png, spec_wh, 'hook'))
            tops.append({'png': png, 't0': 0.0, 't1': min(max(hook, 2.2), first, total - .5), 'x': r[0], 'y': off_face(V, face, r, preset['layouts']['host']), 'fade': 'out'})      # с первого же кадра: по нему ролик выбирают в ленте
        if cta:
            png = os.path.join(work, 'cta.png')
            r = run(lambda br: shoot.label(br, [cta], png, spec_wh, 'cta'))
            tops.append({'png': png, 't0': max(last, total - CTA_S), 't1': total + 1, 'x': r[0], 'y': r[1], 'fade': 'in', 'slide': True})      # висит до последнего кадра
    except Exception as e:  # noqa
        notes.append('надпись не вышла: ' + str(e)[:160])
    segs = shots(total, words, bounds, ins, cam2, hook, last, bool(face), wide)
    plan = {'host': prep['proxy'], 'prepared': prep, 'keep': ed['keep'], 'segments': segs, 'words': words, 'stories': [], 'preset': preset, 'face': face, 'tops': tops,
            'flags': dict({'fx_v_word_hl': True, 'fx_v_plates': True, 'fx_v_transitions': True, 'fx_v_len_check': False, 'fx_v_face': True, 'fx_v_intro': False, 'fx_bleep': True}, **(job.get('flags') or {}))}
    if cam2:
        plan['cam2'] = {k: cam2[k] for k in ('proxy', 'face', 'cover')}
    with open(os.path.join(work, 'avto_plan.json'), 'w', encoding='utf-8') as f:
        json.dump(plan, f, ensure_ascii=False)
    res = V.render(plan, work, out, '', progress=lambda i, n: step(63 + 33 * i / max(1, n), 'Собираю кадр %d из %d' % (i, n)))
    step(97, 'Обложка и титры')
    d = os.path.dirname(out)
    V.sh(['ffmpeg', '-y', '-v', 'error', '-ss', '%.2f' % min(1.0, total / 3), '-i', out, '-frames:v', '1', '-q:v', '2', os.path.join(d, 'cover.jpg')])
    with open(os.path.join(d, 'subs.srt'), 'w', encoding='utf-8') as f:
        f.write(srt(V.cues(words, **V._cue_args(V.load_preset(preset)))))
    chapters = heads(script, words, V) if wide and not free else []
    return {'ok': True, 'out': out, 'duration': res['duration'], 'format': 'horizontal' if wide else 'vertical', 'phones': 2 if cam2 else 1, 'face': bool(face), 'by': 'script' if not free else 'speech',
            'inserts': [{'marker': x['marker'], 'id': x.get('id') or '', 'scene': x.get('scene') or 'clip', 'a': round(x['a'], 2), 'b': round(x['b'], 2), 'why': x['why']} for x in ins],
            'insert_share': round(sum(x['b'] - x['a'] for x in ins) / max(.1, total), 2), 'fails': fails, 'notes': notes, 'cut_s': ed['cut_s'], 'retakes': ed['retakes'], 'shots': len(segs),
            'cam2_shots': sum(s.get('cam') == 2 for s in segs), 'sync': (cam2 or {}).get('sync'), 'gain': (cam2 or {}).get('gain'), 'audio': res.get('audio'), 'check': res.get('check'), 'file_check': res.get('file_check'),
            'chapters': chapters, 'text': ' '.join(w[2] for w in words), 'seconds': round(time.time() - t_all, 1)}


def off_face(V, face, r, lay):
    """Крючок не ложится на лицо: сверху хватает места — сверху, нет — под подбородком. r — (x, y, ширина, высота) надписи."""
    x, y, w, h = r
    if not face or V.WIDE:
        return y
    v = V.host_view(face, lay.get('zoom', 1.0), lay.get('eye_y', 700))
    eye, fh = face['ey'] * v['h'] - v['y'], face['fh'] * v['h']
    if y + h - 30 <= eye - .78 * fh:       # до макушки
        return y
    low = eye + .78 * fh
    return int(min(1400 - h, low)) if 1400 - h > eye + .55 * fh else y


def heads(script, words, V):
    """Главы для YouTube: [секунда, заголовок] — по первым словам частей сценария."""
    toks, m = V.align_words(script, words)
    out = []
    for si, s in enumerate(script.get('segments') or []):
        i = next((m[t] for t in sorted(m) if toks[t][0] == si), None)
        if i is not None and s.get('heading'):
            out.append([0 if not out else int(float(words[i][0])), str(s['heading'])])
    return [c for i, c in enumerate(out) if not i or c[0] - out[i - 1][0] >= 10]


def srt(cs):
    t = lambda x: '%02d:%02d:%02d,%03d' % (x // 3600, x % 3600 // 60, x % 60, round(x % 1 * 1000) % 1000)  # noqa: E731
    return '\n'.join('%d\n%s --> %s\n%s\n' % (i + 1, t(c['t0']), t(c['t1']), '\n'.join(' '.join(c['words'][k][2] for k in ln) for ln in c['lines'])) for i, c in enumerate(cs))


# ---------- живые экраны Студии ----------
_SC = {}


def screens(d, wide):
    """Данные сцены «экран»: имена экранов и мест на них («пульт», «кнопка») → картинки и точки. Чего нет в базе экранов — ошибка: на месте вставки будет ведущий."""
    if not d.get('shots') or not isinstance(d['shots'][0], str):
        return d
    import base64
    if not _SC:
        with open(os.path.join(HERE, 'ekrany', 'ekrany.json'), encoding='utf-8') as f:
            _SC.update(json.load(f))
    d = json.loads(json.dumps(d))
    frame = d.get('frame') or ('pc' if wide else 'phone')
    keys = ['%s_%s' % (frame, s) for s in d['shots']]
    d['frame'], cur, sh = frame, 0, []
    for k in keys:
        q = _SC[k]
        with open(os.path.join(HERE, 'ekrany', k + '.webp'), 'rb') as f:
            sh.append({'w': q['w'], 'h': q['h'], 'src': 'data:image/webp;base64,' + base64.b64encode(f.read()).decode()})
    for a in d.get('acts') or []:
        for p in ('click', 'zoom', 'hl'):
            if isinstance(a.get(p), str):
                a[p] = _SC[keys[cur]]['box'][a[p]]
        if isinstance(a.get('scroll'), str):
            a['scroll'] = max(0, _SC[keys[cur]]['box'][a['scroll']][1] - 180)
        if a.get('to') is not None:
            cur = int(a['to'])
    d['shots'] = sh
    return d


def runner():
    """Браузер для запуска из командной строки и тестов: run(корутина с браузером) → итог. Сервер монтажа даёт свой."""
    from playwright.async_api import async_playwright
    loop = asyncio.new_event_loop()
    st = {}

    async def go(fn):
        if 'b' not in st:
            st['p'] = await async_playwright().start()
            st['b'] = await st['p'].chromium.launch(executable_path=os.environ.get('CHROME') or None, args=['--no-sandbox', '--disable-dev-shm-usage'])
        return await fn(st['b'])

    def run(fn):
        return loop.run_until_complete(go(fn))

    def close():
        async def bye():
            if 'b' in st:
                await st['b'].close()
                await st['p'].stop()
        loop.run_until_complete(bye())
        loop.close()
    run.close = close
    return run
