#!/usr/bin/env python3
"""Слух (22.12, задача 71) с настоящей моделью GigaAM на настоящей речи.

Запись собрана из официального примера GigaAM (Сбер, MIT; 11 с Пушкина, у авторов есть время каждого слова): брошенная попытка в начале строки,
запинка на одном слове в середине и «повтор», который есть только в словах расшифровки. Проверяем весь ход ear.py отдельным процессом, как на сервере:
звук → кусочки «как услышит зритель» → GigaAM → приговор. Нет сети — пропуск с предупреждением, как local_asr_model_test.
    python3 worker/tests/ear_model_test.py
"""
import gzip
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'worker'))
import plan  # noqa: E402

EXAMPLE = 'https://cdn.chatwm.opensmodel.sberdevices.ru/GigaAM/example.wav'
REF = [('ничьих', 0.08, 0.44), ('не', 0.52, 0.64), ('требуя', 0.72, 1.0), ('похвал', 1.16, 1.52), ('счастлив', 1.76, 2.2), ('уж', 2.28, 2.4),
       ('я', 2.48, 2.52), ('надеждой', 2.72, 3.12), ('сладкой', 3.2, 3.6), ('что', 3.68, 3.8), ('дева', 3.92, 4.12), ('с', 4.2, 4.24),
       ('трепетом', 4.32, 4.72), ('любви', 4.84, 5.12), ('посмотрит', 5.4, 5.92), ('может', 6.04, 6.24), ('быть', 6.32, 6.48),
       ('украдкой', 6.6, 7.08), ('на', 7.16, 7.24), ('песни', 7.36, 7.64), ('грешные', 7.72, 8.12), ('мои', 8.28, 8.48), ('у', 9.28, 9.32),
       ('лукоморья', 9.44, 10.04), ('дуб', 10.16, 10.36), ('зеленый', 10.48, 10.92)]
SCRIPT = ('У лукоморья дуб зелёный. Ничьих не требуя похвал, счастлив уж я надеждой сладкой, что дева с трепетом любви посмотрит, может быть, украдкой '
          'на песни грешные мои.')
NET = ('Connect', 'resolve', 'proxy', 'Proxy', '403', '429', '502', '503', 'LocalEntryNotFound', 'Offline', 'Max retries', 'HTTPS', 'timed out', 'не скачалась')
# кусочки примера: от, до (с), пауза после (мс)
PARTS = [(9.12, 11.0, 500),      # «у лукоморья дуб зелёный»
         (0.0, 1.10, 900),       # «ничьих не требуя» — сбился: это план найдёт сам, слух проверит склейку
         (0.0, 6.28, 180),       # «ничьих не требуя… посмотрит, может» — запнулся на одном слове: план этого не видит
         (5.98, 8.75, 300)]      # «может быть, украдкой…» до «грешные мои»

if os.environ.get('LOCAL_ASR_MODEL_TEST') == '0' or importlib.util.find_spec('onnx_asr') is None:
    print('пропуск: нет onnx-asr или LOCAL_ASR_MODEL_TEST=0')
    sys.exit(1 if os.environ.get('CI') == 'true' and importlib.util.find_spec('onnx_asr') is None else 0)
tmp = tempfile.mkdtemp(prefix='ear_model_')
bad = 0


def ok(cond, msg):
    global bad
    print(('ок  ' if cond else 'ОШИБКА ') + msg, flush=True)
    bad += 0 if cond else 1


def skip(why):
    print('ПРОПУСК (внешний сбой, не ошибка кода): ' + why, flush=True)
    shutil.rmtree(tmp, ignore_errors=True)
    sys.exit(0)


try:
    src = os.path.join(tmp, 'example.wav')
    try:
        with urllib.request.urlopen(EXAMPLE, timeout=60) as r, open(src, 'wb') as f:
            f.write(r.read())
    except Exception as e:  # noqa
        skip('пример GigaAM не скачался: %s' % e)
    # запись и её слова
    flt, words, t = [], [], 0.0
    for k, (a, b, gap) in enumerate(PARTS):
        flt.append('[s%d]atrim=%.3f:%.3f,asetpts=N/SR/TB,apad=pad_dur=%.3f[p%d]' % (k, a, b, gap / 1000.0, k))
        for w, x, y in REF:
            if x >= a - 0.001 and y <= b + 0.001:
                words.append(dict(text=w, start=int((t + x - a) * 1000), end=int((t + y - a) * 1000 + 60)))
        t += b - a + gap / 1000.0
    n = len(PARTS)
    audio = os.path.join(tmp, 'audio.mp3')      # как на сервере: mp3 48 кбит/с, 16 кГц
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', src, '-filter_complex',
                    '[0:a]aresample=16000,asplit=%d%s;%s;%sconcat=n=%d:v=0:a=1[o]' % (n, ''.join('[s%d]' % k for k in range(n)), ';'.join(flt),
                                                                                      ''.join('[p%d]' % k for k in range(n)), n),
                    '-map', '[o]', '-ac', '1', '-ar', '16000', '-b:a', '48k', audio], check=True)
    # «повтор», которого в звуке нет: расшифровка дважды написала «песни»
    k = max(i for i, w in enumerate(words) if w['text'] == 'песни')
    words.insert(k + 1, dict(text='песни', start=words[k]['end'], end=words[k]['end'] + 20))
    data = dict(ep=dict(id='t', direction_id='news', script=dict(segments=[dict(heading='', text=SCRIPT)], inserts=[], chapters=[])), tr=dict(words=words), ins=[],
                dirs=[dict(id='news', name='x', fx_retake_window='TRUE', fx_script_align='TRUE', fx_hidden_pauses='TRUE', fx_review_reel='TRUE')], au=dict(silences=[]))
    p0 = plan.build(**data)
    print('    слова записи: ' + ' '.join('%s[%.1f]' % (w['text'], w['start'] / 1000.0) for w in words))
    print('    без слуха: вырезов %d, мест на проверку %d' % (p0['stats']['cuts'], len(p0['edl']['review'])))
    inp, out = os.path.join(tmp, 'in.json.gz'), os.path.join(tmp, 'out.json')
    with gzip.open(inp, 'wt', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)
    t0 = time.time()
    subprocess.run([sys.executable, os.path.join(ROOT, 'worker', 'ear.py'), 'run', inp, audio, out, '--state', os.path.join(tmp, 'state')], timeout=1200,
                   env=dict(os.environ, HF_HUB_DISABLE_PROGRESS_BARS='1', HF_HUB_DISABLE_TELEMETRY='1'))
    e = json.load(open(out, encoding='utf-8')) if os.path.isfile(out) else {'status': 'error', 'error': 'нет итога'}
    if e.get('status') != 'done' and any(x in str(e.get('error')) for x in NET):
        skip('модель не скачалась: %s' % str(e.get('error'))[:300])
    ok(e.get('status') == 'done', 'ear.py отработал отдельным процессом за %.0f с: %s' % (time.time() - t0, e.get('error') or {k: v for k, v in e['stats'].items() if k != 'log'}))
    for h in e.get('heard') or []:
        print('    %s %d–%d → вариант %s, %s %s' % (h['kind'], h['a'], h['b'], h['pick'], 'чисто' if h['ok'] else 'проверь', h.get('why') or ''))
        for c in h['clips']:
            print('       слышно: ' + ' '.join('%s%s' % (x[2], '' if (x[1] or 1) >= 0.6 else '(%.2f)' % x[1]) for x in c.get('text') or []))
    p1 = plan.build(**dict(data, tr=dict(data['tr'], ear=e)))

    def kept(p):
        return [w for w in words if any(k['in_ms'] <= w['start'] + 40 < k['out_ms'] for k in p['edl']['keep'])]
    line = ' '.join(w['text'] for w in kept(p1))
    mz = [w['start'] for w in words if w['text'] == 'может']
    ok(' '.join(w['text'] for w in kept(p0)).count('может может') == 1, 'сам план повтор «может, может быть» не видит')
    ok(len(e['cuts']) == 1 and e['cuts'][0][0] < mz[0] < e['cuts'][0][1] <= mz[1], 'слух услышал повтор и вырезал первое «может»: %s' % e['cuts'])
    ok(line.count('может') == 1 and line.count('ничьих не требуя') == 1 and e['stats']['joints'] == e['stats']['clean'], 'в ролике каждая фраза один раз, склейки чистые: ' + line)
    ok('песни песни' in line, 'повтор «песни», которого в звуке нет, не тронут')
    ok(not p1['edl']['review'], 'человеку проверять нечего (без слуха — %d): %s' % (len(p0['edl']['review']), [x['why'] for x in p1['edl']['review']]))
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print('ИТОГ:', 'ошибок нет' if not bad else 'ошибок: %d' % bad)
sys.exit(1 if bad else 0)
