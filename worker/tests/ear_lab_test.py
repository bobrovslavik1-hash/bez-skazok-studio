#!/usr/bin/env python3
"""Лаборатория слуха (22.12, задача 71): worker/ear_lab.py без модели и адреса проверки на сервере монтажа.

Слова и сценарий — настоящая запись 10.12; распознаватель подменён правдой о том, что звучит, и, как GigaAM, пишет повтор один раз. Ни один «призрак»
(повтор только в словах расшифровки) не должен быть вырезан, подсаженные в звук повторы — найдены, соседние слова — целы.
    python3 worker/tests/ear_lab_test.py
"""
import gzip
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'worker'))
tmp = tempfile.mkdtemp(prefix='ear_lab_')
os.environ.update(MEDIA_DIR=tmp, WORKER_STATE=os.path.join(tmp, 'state'), STATE_DIR=os.path.join(tmp, 'state'), LOCAL_ASR_WARM='0')
import ear  # noqa: E402
import ear_lab  # noqa: E402
bad = 0


def ok(cond, msg):
    global bad
    print(('ок  ' if cond else 'ОШИБКА ') + msg, flush=True)
    bad += 0 if cond else 1


def norm(t):
    return re.sub(r'\W', '', t).lower()


def mock(truth):
    """Слышит то, что звучит; одинаковые слова подряд — один раз; от куска слова — кусок."""
    def listen(clips, audio=None, state=None):
        out = []
        for segs in clips:
            g, acc = [], 0
            for x, y in segs:
                for w in truth:
                    a, b, t = w['start'], w['end'], w['text']
                    o, n = min(b, y) - max(a, x), max(1, b - a)
                    if o >= 0.78 * n:
                        z = dict(text=t, confidence=0.95)
                    elif o >= 90:
                        k = max(1, int(len(t) * o / n))
                        z = dict(text=t[:k] if a >= x else t[-k:], confidence=0.6)
                    else:
                        continue
                    z.update(start=acc + max(0, a - x), end=acc + min(y, b) - x)
                    if g and norm(g[-1]['text']) == norm(z['text']):
                        g[-1] = z
                    else:
                        g.append(z)
                acc += y - x
            out.append(g)
        return out
    return listen


try:
    with gzip.open(os.path.join(ROOT, 'n8n', 'tests', 'data_2026-12-10.json.gz'), 'rt', encoding='utf-8') as f:
        src = json.load(f)
    flags = ('fx_script_align', 'fx_hidden_pauses', 'cut_pauses', 'cut_retakes', 'fx_retake_window', 'fx_smart_anchors', 'fx_anchor_order')
    data = dict(ep=dict(id='t', direction_id='news', script=src['script']), tr=dict(words=[dict(start=w[0], end=w[1], text=w[2]) for w in src['words']]), ins=[],
                dirs=[dict({k: 'TRUE' for k in flags}, id='news')], au=dict(silences=[]))
    rnd = np.random.default_rng(0)
    x = rnd.normal(0, 30, (src['words'][-1][1] + 2000) * 16).astype(np.int16)
    for a, b, _t in src['words']:
        x[a * 16:b * 16] = rnd.normal(0, 2500, (b - a) * 16).astype(np.int16)
    d2, x2, marks, truth = ear_lab.build(data, x, 40, 1)
    n = {k: sum(m['kind'] == k for m in marks) for k in ('ghost', 'real')}
    ok(n['ghost'] >= 12 and n['real'] >= 12, 'подсажено мест: %s' % n)
    ok(abs((len(x2) - len(x)) / 16 - sum(m['b'] - m['a'] for m in marks if m['kind'] == 'real')) < 40, 'звук длиннее ровно на подсаженные повторы')
    ear.MAX_CLIPS, ear.listen = 2000, mock(truth)
    e = ear.run(d2, x2)
    r = ear_lab.judge(d2, e, marks)
    ok(not r['ghost']['ear_cut'], 'ложных вырезов нет (%d мест): %s' % (n['ghost'], [m['text'] for m in r['ghost']['ear_cut']]))
    found = r['real']['by_ear'] + r['real']['by_plan']
    ok(found >= 0.8 * n['real'], 'настоящих повторов найдено %d из %d (слух %d, план %d); мимо: %s' % (found, n['real'], r['real']['by_ear'], r['real']['by_plan'],
                                                                                                        [m['text'] for m in r['real']['missed']]))
    ok(not r['real']['hurt'], 'соседние слова целы: %s' % [(m['text'], m['extra_ms']) for m in r['real']['hurt']])

    # адреса проверки: звук берётся из готового ролика, итог — в своей папке, запись выпуска не трогается
    import app  # noqa: E402
    calls = []
    app.EAR_ON = True
    app.ear_run = lambda d, dd, audio, wait=0: calls.append(('ear', d, audio, dd['au']['silences'])) or {'status': 'done', 'stats': {'cut': 0}}
    app.lab_run = lambda d, dd, audio, wait=0: calls.append(('lab', d, audio, dd['lab'])) or {'status': 'done', 'ghost': {'n': 1}}
    body = dict(episode_id='ep1', data=dict(tr=dict(words=[])))
    ok(app.do_asr_check(dict(body, action='ear_final'))['status'] == 'no_audio' and app.do_asr_check(dict(body, action='ear'))['status'] == 'no_audio', 'нет звука — сказано')
    ok(app.do_asr_check(dict(body, action='ear_status_final')) == {'status': 'none'}, 'ещё не запускали — none')
    os.makedirs(os.path.join(app.MEDIA, 'ep1', 'out'), exist_ok=True)
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=s=160x90:r=5:d=4', '-f', 'lavfi', '-i', 'sine=440:d=4', '-shortest',
                    os.path.join(app.MEDIA, 'ep1', 'out', 'final.mp4')], check=True)

    def wait(act):
        for _ in range(100):
            z = app.do_asr_check(dict(body, action=act))
            if z.get('status') != 'running':
                return z
            time.sleep(0.1)
        return z
    ok(app.do_asr_check(dict(body, action='ear_final')) == {'status': 'started', 'audio': 'ролик'} and wait('ear_status_final').get('stats') == {'cut': 0}, 'слух по готовому ролику')
    ok(app.do_asr_check(dict(body, action='lab_final', lab={'n': 8, 'seed': 2}))['status'] == 'started' and wait('lab_status_final').get('ghost') == {'n': 1}, 'лаборатория по готовому ролику')
    ok([c[0] for c in calls] == ['ear', 'lab'] and all(c[2].endswith('final.mp3') and os.path.isfile(c[2]) for c in calls) and calls[1][3] == {'n': 8, 'seed': 2}
       and len({c[1] for c in calls}) == 2, 'звук — дорожка ролика, папки у проверок разные')
    ok(sorted(os.listdir(os.path.join(app.MEDIA, 'ep1'))) == ['out'], 'папка выпуска не тронута')
    app.JOBS['x'] = {'status': 'running'}
    ok(app.do_asr_check(dict(body, action='lab_final'))['status'] == 'busy_montage', 'идёт монтаж — проверка ждёт')
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print('ИТОГ:', 'ошибок нет' if not bad else 'ошибок: %d' % bad)
sys.exit(1 if bad else 0)
