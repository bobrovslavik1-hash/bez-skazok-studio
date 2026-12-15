#!/usr/bin/env python3
"""Точные слова (15.12, задача 50): настоящая модель GigaAM (onnx-asr, int8) на настоящей речи.

Запись — официальный пример GigaAM (Сбер, MIT): example.wav, 11 с Пушкина, к нему у авторов есть эталон слов и их времени
(tests/test_timestamps.py, v3_ctc). Проверяем весь ход «звук → куски → токены → слова»:
  1) слова и их время совпадают с эталоном (время — от начала записи, не куска);
  2) «запинка» из той же речи: «Ничьих не требуя похвал… [тишина 2 с] Ничьих не требуя похвал, счастлив…» — GigaAM видит
     заход дважды и паузу между ними; сверка с «AssemblyAI», который спрятал всё в одном растянутом слове, вставляет заход.
Модель — с Hugging Face (~0,25 ГБ), пример — с сервера Сбера. Нет сети (локально, или сбой Hugging Face/Сбера в GitHub) —
пропуск с предупреждением: внешний сбой не должен красить CI. Выключить: LOCAL_ASR_MODEL_TEST=0.
    python3 worker/tests/local_asr_model_test.py
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
ASR = os.path.join(ROOT, 'worker', 'asr_local.py')
sys.path.insert(0, os.path.join(ROOT, 'worker'))
import asr_local as LA  # noqa: E402

EXAMPLE = 'https://cdn.chatwm.opensmodel.sberdevices.ru/GigaAM/example.wav'
# эталон авторов GigaAM для example.wav (v3_ctc): слово, начало, конец (с)
REF = [('ничьих', 0.08, 0.44), ('не', 0.52, 0.64), ('требуя', 0.72, 1.0), ('похвал', 1.16, 1.52), ('счастлив', 1.76, 2.2), ('уж', 2.28, 2.4),
       ('я', 2.48, 2.52), ('надеждой', 2.72, 3.12), ('сладкой', 3.2, 3.6), ('что', 3.68, 3.8), ('дева', 3.92, 4.12), ('с', 4.2, 4.24),
       ('трепетом', 4.32, 4.72), ('любви', 4.84, 5.12), ('посмотрит', 5.4, 5.92), ('может', 6.04, 6.24), ('быть', 6.32, 6.48),
       ('украдкой', 6.6, 7.08), ('на', 7.16, 7.24), ('песни', 7.36, 7.64), ('грешные', 7.72, 8.12), ('мои', 8.28, 8.48), ('у', 9.28, 9.32),
       ('лукоморья', 9.44, 10.04), ('дуб', 10.16, 10.36), ('зеленый', 10.48, 10.92)]
NET = ('Connect', 'resolve', 'proxy', 'Proxy', '403', '429', '502', '503', 'LocalEntryNotFound', 'Offline', 'Max retries', 'HTTPS', 'timed out',
       'не скачалась')

if os.environ.get('LOCAL_ASR_MODEL_TEST') == '0':
    print('пропуск: LOCAL_ASR_MODEL_TEST=0')
    sys.exit(0)
if importlib.util.find_spec('onnx_asr') is None:
    print('пропуск: нет onnx-asr (pip install -r worker/requirements.txt)')
    sys.exit(1 if os.environ.get('CI') == 'true' else 0)

tmp = tempfile.mkdtemp(prefix='la_model_')
bad = 0


def ok(cond, msg):
    global bad
    print(('ок  ' if cond else 'ОШИБКА ') + msg, flush=True)
    if not cond:
        bad += 1


def skip(why):
    print('ПРОПУСК (внешний сбой, не ошибка кода): ' + why, flush=True)
    shutil.rmtree(tmp, ignore_errors=True)
    sys.exit(0)


def run(wav, out, state, env):
    subprocess.run([sys.executable, ASR, 'run', wav, out, '--state', state], capture_output=True, text=True, timeout=1200, env=env)
    return json.load(open(out, encoding='utf-8')) if os.path.exists(out) else {'status': 'error', 'error': 'нет итога'}


try:
    ex = os.path.join(tmp, 'example.wav')
    try:
        with urllib.request.urlopen(EXAMPLE, timeout=60) as r, open(ex, 'wb') as f:
            f.write(r.read())
    except Exception as e:  # noqa
        skip('пример GigaAM не скачался: %s' % e)
    state = os.path.join(tmp, 'state')
    env = dict(os.environ, HF_HUB_DISABLE_PROGRESS_BARS='1', HF_HUB_DISABLE_TELEMETRY='1')
    res = run(ex, os.path.join(tmp, 'out.json'), state, env)
    if res.get('status') != 'done' and any(x in str(res.get('error')) for x in NET):
        skip('модель не скачалась: %s' % str(res.get('error'))[:300])
    ok(res.get('status') == 'done', 'модель отработала: %s' % {k: res.get(k) for k in ('status', 'model', 'load_s', 'asr_s', 'speed_x', 'chunks',
                                                                                     'peak_mb', 'error')})
    words = res.get('words') or []
    print('    слова: ' + ' '.join('%s[%.2f–%.2f]' % (w['text'], w['start'] / 1000.0, w['end'] / 1000.0) for w in words))
    got = [LA.norm_word(w['text']) for w in words]
    ref = [w for w, _, _ in REF]
    same = sum(1 for a, b in zip(got, ref) if a == b)
    ok(len(got) == len(ref) and same >= len(ref) - 2, 'слова как у эталона авторов: %d из %d' % (same, len(ref)))
    errs = sorted(abs(w['start'] / 1000.0 - r[1]) for w, r in zip(words, REF) if LA.norm_word(w['text']) == r[0])
    med = errs[len(errs) // 2] if errs else 9
    ok(errs and med <= 0.1 and errs[-1] <= 0.3, 'время слов — от начала записи, как у эталона: медиана %.2f с, худшее %.2f с' % (med, errs[-1] if errs else 9))
    ok(all(0 < w['end'] - w['start'] <= 1500 for w in words), 'ни одного растянутого слова')
    ok(os.path.isdir(os.path.join(state, 'models', 'gigaam-v3-e2e-ctc-int8')), 'модель лежит в папке состояния (переживёт пересборку)')

    # запинка из настоящей речи: первые 1,62 с («ничьих не требуя похвал») + тишина 2 с + вся запись
    st_ = os.path.join(tmp, 'stutter.wav')
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', ex, '-filter_complex',
                    '[0:a]aresample=16000,asplit=2[x][y];[x]atrim=0:1.62,asetpts=N/SR/TB,apad=pad_dur=2[a];[y]asetpts=N/SR/TB[b];'
                    '[a][b]concat=n=2:v=0:a=1[o]', '-map', '[o]', '-ac', '1', '-ar', '16000', st_], check=True)
    r2 = run(st_, os.path.join(tmp, 'out2.json'), state, dict(env, HF_HUB_OFFLINE='1'))
    ok(r2.get('status') == 'done', 'второй раз — модель с диска, без сети (%s с)' % r2.get('load_s'))
    w2 = r2.get('words') or []
    print('    запинка: ' + ' '.join('%s[%.2f]' % (w['text'], w['start'] / 1000.0) for w in w2[:12]))
    nich = [w for w in w2 if LA.norm_word(w['text']) == 'ничьих']
    ok(len(nich) == 2 and nich[1]['start'] - nich[0]['start'] >= 3000, '«ничьих…» — два захода, между ними пауза: %s' % [(w['start'], w['end']) for w in nich])
    # «AssemblyAI»: эталонные слова второго захода, а первый заход спрятан в одном растянутом слове «Ничьих» (как 14.12)
    sh = 3620   # сдвиг второго захода: 1,62 с + 2 с тишины
    A = [{'text': 'Ничьих', 'start': 80, 'end': sh + 440, 'confidence': 0.6}] + \
        [{'text': w, 'start': int(s * 1000) + sh, 'end': int(e * 1000) + sh, 'confidence': 0.95} for w, s, e in REF[1:]]
    merged, rep = LA.merge(A, w2, None)
    print('    вставлено: ' + '; '.join('%s (%s)' % (x['text'], x['why']) for x in rep['inserted']))
    first = [w for w in merged if w['start'] < sh - 300]
    ok([LA.norm_word(w['text']) for w in first] == ['ничьих', 'не', 'требуя', 'похвал'] and not rep.get('suspect'),
       'сверка: первый заход вставлен отдельными словами — «Монтажный план» его увидит: %s' % [w['text'] for w in first])
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print('ИТОГ:', 'ошибок нет' if not bad else 'ошибок: %d' % bad)
sys.exit(1 if bad else 0)
