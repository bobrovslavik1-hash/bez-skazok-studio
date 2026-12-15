#!/usr/bin/env python3
"""Точные слова (15.12, задача 50): настоящая модель GigaAM (onnx-asr, int8) — скачивается с Hugging Face (~0,25 ГБ) и распознаёт
русскую речь синтезатора espeak-ng с паузой и повтором слова. Проверяем, что ход «звук → куски → токены → слова с метками»
работает с настоящей моделью: итог done, слова по порядку, у повтора — два отдельных слова с паузой между ними.

В GitHub (CI=true) любой сбой — ошибка. Локально без доступа к Hugging Face — пропуск. Выключить: LOCAL_ASR_MODEL_TEST=0.
    python3 worker/tests/local_asr_model_test.py
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
ASR = os.path.join(ROOT, 'worker', 'asr_local.py')
CI = os.environ.get('CI') == 'true'
if os.environ.get('LOCAL_ASR_MODEL_TEST') == '0':
    print('пропуск: LOCAL_ASR_MODEL_TEST=0')
    sys.exit(0)
if importlib.util.find_spec('onnx_asr') is None:
    print('пропуск: нет onnx-asr (pip install -r worker/requirements.txt)')
    sys.exit(1 if CI else 0)

tmp = tempfile.mkdtemp(prefix='la_model_')
bad = 0


def ok(cond, msg):
    global bad
    print(('ок  ' if cond else 'ОШИБКА ') + msg, flush=True)
    if not cond:
        bad += 1


try:
    wav = os.path.join(tmp, 'speech.wav')
    parts = []
    if shutil.which('espeak-ng'):
        phrases = ['Главное.', 'Главное практическое значение этой новости.', 'Днепр, удар по пригородной электричке.']
        for k, ph in enumerate(phrases):
            pw = os.path.join(tmp, 'p%d.wav' % k)
            subprocess.run(['espeak-ng', '-v', 'ru', '-s', '140', '-w', pw, ph], check=True)
            parts.append(pw)
        # склейка с паузами 2,5 с — как «Главное, [тишина] главное практическое»
        inputs, filt = [], []
        for k, pw in enumerate(parts):
            inputs += ['-i', pw]
            filt.append('[%d:a]aresample=16000,apad=pad_dur=2.5[a%d]' % (k, k))
        filt.append(''.join('[a%d]' % k for k in range(len(parts))) + 'concat=n=%d:v=0:a=1[o]' % len(parts))
        subprocess.run(['ffmpeg', '-y', '-v', 'error', *inputs, '-filter_complex', ';'.join(filt), '-map', '[o]', '-ac', '1', '-ar', '16000', wav],
                       check=True)
        offs, acc = [], 0.0   # где в склейке начинается каждая фраза (длина фразы + 2,5 с паузы)
        for pw in parts:
            d_ = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', pw],
                                      capture_output=True, text=True).stdout.strip() or 0)
            offs.append((acc, d_))
            acc += d_ + 2.5
    else:
        print('    (нет espeak-ng — проверяю только ход на тоне без речи)')
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'sine=frequency=220:duration=8', '-ac', '1', '-ar', '16000', wav], check=True)
    out = os.path.join(tmp, 'out.json')
    state = os.path.join(tmp, 'state')
    env = dict(os.environ, HF_HUB_DISABLE_PROGRESS_BARS='1', HF_HUB_DISABLE_TELEMETRY='1')
    p = subprocess.run([sys.executable, ASR, 'run', wav, out, '--state', state], capture_output=True, text=True, timeout=1200, env=env)
    res = json.load(open(out, encoding='utf-8')) if os.path.exists(out) else {}
    if res.get('status') != 'done' and not CI and any(x in str(res.get('error')) for x in ('Connect', 'resolve', 'proxy', '403', 'LocalEntryNotFound',
                                                                                          'Offline', 'Max retries', 'HTTPS')):
        print('пропуск: нет доступа к Hugging Face отсюда —', str(res.get('error'))[:200])
        sys.exit(0)
    ok(res.get('status') == 'done', 'модель скачалась и отработала: %s' % ({k: res.get(k) for k in ('status', 'model', 'load_s', 'asr_s', 'speed_x',
                                                                                                 'chunks', 'peak_mb', 'error')}))
    words = res.get('words') or []
    print('    слова: ' + ' '.join('%s[%.2f–%.2f]' % (w['text'], w['start'] / 1000.0, w['end'] / 1000.0) for w in words))
    ok(all(words[k]['start'] >= words[k - 1]['start'] for k in range(1, len(words))), 'слова по порядку')
    ok(all(0 <= w['end'] - w['start'] <= 3000 for w in words), 'ни одного растянутого слова (> 3 с)')
    ok(os.path.isdir(os.path.join(state, 'models', 'gigaam-v3-e2e-ctc-int8')), 'модель лежит в папке состояния (переживёт пересборку)')
    if parts:
        sys.path.insert(0, os.path.join(ROOT, 'worker'))
        import asr_local as LA
        gl = [w for w in words if LA.rkey(w['text']) == LA.rkey('главное')]
        ok(len(words) >= 5, 'речь распознана: %d слов' % len(words))
        firsts = []
        for a_, d_ in offs:   # первое слово каждой фразы — в начале фразы (время от начала записи, а не куска)
            ws_ = [w for w in words if a_ * 1000 - 300 <= w['start'] <= (a_ + d_) * 1000]
            firsts.append(round(ws_[0]['start'] / 1000.0 - a_, 2) if ws_ else None)
        ok(all(f_ is not None and -0.3 <= f_ <= 0.8 for f_ in firsts), 'время слов — от начала записи: фразы начинаются через %s с' % firsts)
        ok(len(gl) >= 2 and gl[1]['start'] - gl[0]['end'] >= 1500,
           '«Главное. [2,5 с] Главное…» — два отдельных слова, пауза между ними видна: %s' % [(w['text'], w['start'], w['end']) for w in gl])
        # второй прогон — модель уже на диске, без сети
        out2 = os.path.join(tmp, 'out2.json')
        env2 = dict(env, HF_HUB_OFFLINE='1')
        subprocess.run([sys.executable, ASR, 'run', wav, out2, '--state', state], capture_output=True, text=True, timeout=600, env=env2)
        r2 = json.load(open(out2, encoding='utf-8'))
        ok(r2.get('status') == 'done' and len(r2.get('words') or []) == len(words), 'второй раз — модель с диска, без сети (%s с)' % r2.get('load_s'))
    if p.returncode != 0 and res.get('status') == 'done':
        ok(False, 'код выхода %d' % p.returncode)
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print('ИТОГ:', 'ошибок нет' if not bad else 'ошибок: %d' % bad)
sys.exit(1 if bad else 0)
