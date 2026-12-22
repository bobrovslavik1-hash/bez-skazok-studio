#!/usr/bin/env python3
"""План со слухом целиком — как его зовёт К5 (22.12, задача 71): «План (Python)» → do_plan → слух отдельным процессом → план с вырезами и местами
для человека → ответ, из которого узел «Монтажный план» берёт ear. Модель подменена; запись — настоящие слова и сценарий 10.12.
Главное: слух включён — вырезы и места попали в план и в папку выпуска; выключен, сломался, завис, не нашёл звук — план ровно как без него.
    python3 worker/tests/plan_ear_test.py
"""
import gzip
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'worker'))
tmp = tempfile.mkdtemp(prefix='plan_ear_')
os.environ.update(MEDIA=tmp, MEDIA_DIR=tmp, STATE=os.path.join(tmp, 'state'), WORKER_TOKEN='x')
bad = 0


def ok(cond, msg):
    global bad
    print(('ок  ' if cond else 'ОШИБКА ') + msg, flush=True)
    bad += 0 if cond else 1


try:
    import app  # noqa: E402
    import ear  # noqa: E402
    import plan  # noqa: E402
    app.MEDIA = tmp
    app.EAR_ON = True
    with gzip.open(os.path.join(ROOT, 'n8n', 'tests', 'data_2026-12-10.json.gz'), 'rt', encoding='utf-8') as f:
        src = json.load(f)
    flags = ('fx_script_align', 'fx_hidden_pauses', 'cut_pauses', 'cut_retakes', 'fx_retake_window', 'fx_smart_anchors', 'fx_anchor_order', 'fx_review_reel')
    ins = [dict(marker=str(i.get('marker')), kind=i.get('kind'), path='/x/%s.jpg' % i.get('marker'), status='ok', note='', spec={}) for i in src['script'].get('inserts') or []]
    words = [dict(start=w[0], end=w[1], text=w[2]) for w in src['words']]

    def body(eid, on='TRUE'):
        os.makedirs(os.path.join(tmp, eid), exist_ok=True)
        if not os.path.isfile(os.path.join(tmp, eid, 'audio.mp3')):
            with open(os.path.join(tmp, eid, 'audio.mp3'), 'wb') as f:
                f.write(b'audio')
        return json.loads(json.dumps(dict(episode_id=eid, ep=dict(id=eid, direction_id='news', script=src['script']), tr=dict(words=words), ins=ins,
                                          dirs=[dict({k: 'TRUE' for k in flags}, id='news', fx_ear=on)], au=dict(silences=[], screen_share=0.02))))
    runs = []

    def hear(clips):
        """Распознаватель слышит ровно то, что написано в расшифровке."""
        out = []
        for segs in clips:
            g, acc = [], 0
            for a, b in segs:
                g += [dict(text=w['text'], start=acc + max(0, w['start'] - a), end=acc + w['end'] - a, confidence=0.95) for w in words if a - 60 <= w['start'] < b - 60]
                acc += b - a
            out.append(g)
        return out
    real = subprocess.run

    def fake(cmd, **kw):
        """Вместо процесса «ear.py run <вход> <звук> <итог>» — тот же ear.run с подменённой моделью; остальные команды — настоящие."""
        if len(cmd) > 5 and str(cmd[4]).endswith('ear.py'):
            runs.append(cmd)
            if mode == 'timeout':
                raise subprocess.TimeoutExpired(cmd, kw.get('timeout'))
            if mode == 'crash':
                return subprocess.CompletedProcess(cmd, 1)
            with gzip.open(cmd[6], 'rt', encoding='utf-8') as f:
                d = json.load(f)
            with open(cmd[8], 'w', encoding='utf-8') as f:
                json.dump(dict(ear.run(d, hear=hear), status='done') if mode == 'ok' else {'status': 'error', 'error': 'модель не открылась'}, f, ensure_ascii=False)
            return subprocess.CompletedProcess(cmd, 0)
        return real(cmd, **kw)
    app.subprocess.run = fake
    mode = 'ok'
    off = app.do_plan(body('off', 'FALSE'))
    ok(off['ear'] is None and not runs, 'выключен — процесс слуха не запускается')
    on = app.do_plan(body('on'))
    e, p = on['ear'], on['plan']
    ok(len(runs) == 1 and e and e['cuts'] and set(e) == {'v', 'cuts', 'back', 'review', 'stats'}, 'включён — вернул вырезы (%d) и места (%d)' % (len(e['cuts']), len(e['review'])))
    keep = p['edl']['keep']
    ok(all(not any(k['in_ms'] < b - 60 and k['out_ms'] > a + 60 for k in keep) for a, b in e['cuts']), 'вырезанного слухом в ролике нет: %s' % e['cuts'][:3])
    ok(len(p['edl']['review']) == len(e['review']) and len(p['edl']['review']) < len(off['plan']['edl']['review']) and p['stats']['ear']['cut'] == len(e['cuts']),
       'мест на проверку: без слуха %d, со слухом %d' % (len(off['plan']['edl']['review']), len(p['edl']['review'])))
    with gzip.open(os.path.join(tmp, 'on', app.PLAN_IN_FILE), 'rt', encoding='utf-8') as f:
        saved = json.load(f)
    ok(saved['tr']['ear']['cuts'] == e['cuts'] and plan.build(**saved) == json.loads(json.dumps(p)), 'в папке выпуска — вход вместе со слухом: план повторяется один в один')
    n = len(runs)
    ok(app.do_plan(body('on'))['ear'] == e and len(runs) == n, 'К5 повторил запрос — слух не слушает второй раз')

    def bare(r):
        return json.dumps({k: v for k, v in r['plan']['edl'].items() if k != 'episode_id'}, ensure_ascii=False, sort_keys=True)
    base = bare(off)
    for mode, name, why in (('error', 'модель не открылась', 'error'), ('crash', 'процесс упал', 'error'), ('timeout', 'завис', 'timeout')):
        r = app.do_plan(body('bad-' + mode))
        ok(bare(r) == base and r['ear']['stats']['off'] == why and not r['ear']['cuts'], '%s — план ровно как без слуха, причина видна' % name)
    mode, b = 'ok', body('noaudio')
    os.remove(os.path.join(tmp, 'noaudio', 'audio.mp3'))
    r = app.do_plan(b)
    ok(bare(r) == base and r['ear']['stats']['off'] == 'no_audio', 'звука нет — план ровно как без слуха')
    app.ear_run = lambda *a, **k: 1 / 0
    r = app.do_plan(body('boom'))
    ok(bare(r) == base and r['ear']['stats']['off'] == 'error', 'ошибка в самом слухе — план ровно как без него')
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print('ИТОГ:', 'ошибок нет' if not bad else 'ошибок: %d' % bad)
sys.exit(1 if bad else 0)
