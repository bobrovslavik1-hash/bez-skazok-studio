"""Длинные новости: склейки кадр в кадр (24.12, задача 83). Отбор кадров сравнивал время кадра с границей, округлённой до 4 знаков: часть границ теряла
кадр, часть прибавляла — на 45 кусках ролик уходил от плана до 0,17 с, на 150 — до секунды. С ним уезжали субтитры, вставки, писк на мате и «ямка»
на склейке (soft_cuts): щелчок оставался, а тише становилось рядом. Проверяем самим ffmpeg: какие кадры и какие кусочки звука он взял.
Запуск: python3 worker/tests/long_cuts_test.py"""
import json
import os
import random
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
os.environ['MEDIA_DIR'] = tempfile.mkdtemp(prefix='lcut_')
os.environ.setdefault('STATE_DIR', tempfile.mkdtemp(prefix='lcut_s_'))
import app  # noqa: E402

fails = 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)) if extra != '' else ''))
    fails += 0 if cond else 1


def want(keep):
    """Номера кадров записи, которые обещал план (ускоренный кусок — каждый N-й)."""
    out = []
    for k in keep:
        a, b, sp = app.seg(k)
        out += list(range(round(app.grid(a) * 30), round(app.grid(b) * 30), sp))
    return out


def took(keep, kind):
    """Номера кадров (или кусочков звука по 1/30 с), которые на самом деле взял ffmpeg."""
    d = max(k[1] for k in keep) + 1
    src = f'color=s=16x16:r=30:d={d:.2f}' if kind == 'v' else f'anullsrc=r=48000:cl=mono:d={d:.2f},asetnsamples=n=1600:p=0'
    g = f"{src},{'' if kind == 'v' else 'a'}select='{app.sel_expr(keep)}'[out0]"
    p = os.path.join(os.environ['MEDIA_DIR'], 'g.txt')
    with open(p, 'w', encoding='utf-8') as f:
        f.write(g.replace('[out0]', ''))
    r = subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', src, *(['-vf'] if kind == 'v' else ['-af']),
                        f"{'' if kind == 'v' else 'a'}select='{app.sel_expr(keep)}'", '-fps_mode' if kind == 'v' else '-ac', 'passthrough' if kind == 'v' else '1',
                        '-f', 'framecrc', '-'], capture_output=True, text=True, check=True)
    tb, out = None, []
    for ln in r.stdout.splitlines():
        if ln.startswith('#tb 0:'):
            n, m = ln.split(':')[1].strip().split('/')
            tb = int(n) / int(m)
        elif ln and not ln.startswith('#'):
            out.append(round(int(ln.split(',')[2]) * tb * 30))
    return out


def drift(keep, got):
    """Самый большой уход готового ролика от плана, с: по каждому кадру записи — где он стоит и где должен."""
    w = {n: i for i, n in enumerate(want(keep))}
    return max([abs(i - w[n]) for i, n in enumerate(got) if n in w] or [0]) / 30.0


plan = json.load(open(os.path.join(HERE, '..', '..', 'n8n', 'К5_Монтажный_план.js.out.json'), encoding='utf-8'))
real = [(k['in_ms'] / 1000, k['out_ms'] / 1000, int(k.get('speed') or 1)) for k in plan['keep']]
random.seed(24)
many, t = [], 0.0
for i in range(150):
    a = t + random.uniform(.2, 1.2)
    t = a + random.uniform(.8, 5)
    many.append((round(a, 3), round(t, 3), 3 if i % 40 == 39 else 1))
for name, keep in (('настоящий план', real), ('150 кусков, есть ускоренные', many), ('один кусок с нуля', [(0.0, 12.345, 1)])):
    v, a = took(keep, 'v'), took(keep, 'a')
    check(v == want(keep), f'{name}: кадры ровно по плану ({len(keep)} кусков)', f'взял {len(v)}, план {len(want(keep))}, уход до {drift(keep, v):.2f} с')
    check(a == v, f'{name}: звук режется там же, где картинка', f'{len(a)} и {len(v)}')
    joints, k = [], 0
    for i in range(1, len(v)):
        if v[i] - v[i - 1] not in (1, 3):
            joints.append(i / 30.0)
    plan_j = app.cut_bounds(keep)
    off = max([abs(x - y) for x, y in zip(joints, plan_j)] or [0])
    check(len(joints) == len(plan_j) and off < 0.001, f'{name}: смягчение щелчка стоит точно на склейке', f'склеек {len(joints)}, мимо до {off:.2f} с')
# куски по 2 минуты считают время от своего начала, звук — от начала записи: кадр обязан выйти один и тот же (…,05 с — ровно между кадрами)
bad = [(ms, m) for ms in range(0, 1700000, 730) for m in (0, 1, 599, 3599, 40001) if ms * 30 >= m * 1000
       and round(app.grid(ms / 1000 - m / 30) * 30) + m != round(app.grid(ms / 1000) * 30)]
half = [(ms, m) for ms in range(50, 1700000, 100) for m in (1, 599, 3599) if ms * 30 >= m * 1000
        and round(app.grid(ms / 1000 - m / 30) * 30) + m != round(app.grid(ms / 1000) * 30)]
check(not bad and not half, 'граница между кадрами округляется одинаково в куске и во всей записи', (bad + half)[:3] or '')
print('ИТОГ:', 'всё хорошо' if not fails else f'ошибок: {fails}')
sys.exit(1 if fails else 0)
