#!/usr/bin/env python3
"""Точные слова (15.12, задача 50): ход на сервере монтажа без модели — /audio {local_asr} запускает процесс, /asr_local ждёт
и сверяет; сбой, тишина процесса, долго, выключено — слова AssemblyAI как есть. Вместо GigaAM — подставной скрипт.

    python3 worker/tests/local_asr_flow_test.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
TMP = tempfile.mkdtemp(prefix='la_flow_')
os.environ['MEDIA_DIR'] = os.path.join(TMP, 'media')
os.environ['STATE_DIR'] = os.path.join(TMP, 'state')
sys.path.insert(0, os.path.join(ROOT, 'worker'))
import app  # noqa: E402

bad = 0


def ok(cond, msg):
    global bad
    print(('ок  ' if cond else 'ОШИБКА ') + msg, flush=True)
    if not cond:
        bad += 1


FAKE = os.path.join(TMP, 'fake_asr.py')
with open(FAKE, 'w', encoding='utf-8') as f:
    f.write(r'''
import json, os, sys, time
audio, out = sys.argv[2], sys.argv[3]
mode = open(os.path.join(os.path.dirname(out), 'mode')).read().strip() if os.path.exists(os.path.join(os.path.dirname(out), 'mode')) else 'ok'
json.dump({'status': 'running', 'pid': os.getpid(), 'started': time.time(), 'audio_size': os.path.getsize(audio)}, open(out, 'w'))
if mode == 'slow':
    time.sleep(120)
if mode == 'die':
    sys.exit(3)
time.sleep(1)
words = [{'text': 'Главное', 'start': 200, 'end': 600, 'confidence': 0.97}, {'text': 'главное', 'start': 2400, 'end': 2800, 'confidence': 0.96},
         {'text': 'практическое', 'start': 2850, 'end': 3500, 'confidence': 0.95}]
json.dump({'status': 'done', 'model': 'fake', 'words': words, 'audio_s': 4.0, 'asr_s': 1.0, 'audio_size': os.path.getsize(audio),
           'pid': os.getpid()}, open(out + '.tmp', 'w'))
os.replace(out + '.tmp', out)
''')
app.LOCAL_ASR_ON = True
app.asr_local.__file__ = FAKE   # процесс запускается по пути модуля — подменяем на подставной


def make_ep(ep, mode='ok'):
    d = app.epdir(ep)
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=size=320x180:rate=30', '-f', 'lavfi', '-i', 'sine=frequency=300',
                    '-t', '4', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', os.path.join(d, 'raw.mp4')], check=True)
    with open(os.path.join(d, 'mode'), 'w') as f:
        f.write(mode)
    return d


A = [{'text': 'Главное,', 'start': 200, 'end': 2800, 'confidence': 0.9, 'speaker': None},   # растянуто на тишину и второй заход
     {'text': 'практическое', 'start': 2850, 'end': 3500, 'confidence': 0.9, 'speaker': None}]
TR = {'id': 'aai-1', 'status': 'completed', 'text': 'Главное, практическое', 'words': A, 'language_code': 'ru'}

# 1) всё штатно: /audio запускает, /asr_local ждёт и сверяет
make_ep('ep_ok')
res = app.do_audio('ep_ok', False, True)
ok((res.get('local_asr') or {}).get('status') == 'started', '/audio {local_asr}: GigaAM запущен рядом (%s)' % res.get('local_asr'))
again = app.la_start(app.epdir('ep_ok'), os.path.join(app.epdir('ep_ok'), 'audio.mp3'))
ok(again.get('status') in ('running', 'done'), 'второй запуск той же записи — не дублируется (%s)' % again.get('status'))
out = app.do_asr_local('ep_ok', TR, 30)
la = out.get('local_asr') or {}
ok(la.get('status') == 'ok' and la.get('inserted_n') == 1 and la.get('retimed_n') == 1, 'сверка: вставлено 1, время у 1 (%s)' % {k: la.get(k) for k in ('status', 'inserted_n', 'retimed_n', 'waited_s')})
ok([w['text'] for w in out['words']] == ['Главное,', 'главное', 'практическое'] and out['words'][0]['end'] < 1500,
   'слова: «Главное, главное практическое», первое — короткое: %s' % [(w['text'], w['start'], w['end']) for w in out['words']])
ok(out.get('id') == 'aai-1' and out.get('text') == TR['text'] and out['words'][0].get('speaker', 'нет') is None, 'остальные поля ответа AssemblyAI — как были')

# 2) «Пересобрать» с готовой расшифровкой — GigaAM не нужен
d2 = make_ep('ep_reuse')
res2 = app.do_audio('ep_reuse', True, True)
ok(not res2.get('asr_reuse') and (res2.get('local_asr') or {}).get('status') == 'started', 'нет прошлого номера — распознаём')
app.la_wait(d2, 30)
# подделка: прошлый номер той же записи с asr.json — тогда local_asr не запускается
os.link(os.path.join(d2, 'raw.mp4'), os.path.join(app.epdir('ep_reuse2'), 'raw.mp4'))
app.asr_save('ep_reuse', TR)
res3 = app.do_audio('ep_reuse2', True, True)
ok(res3.get('asr_reuse') and 'local_asr' not in res3, '«Пересобрать»: расшифровка прошлого номера — GigaAM не запускается')

# 2б) «Точные слова» выключили и нажали «Пересобрать» — слова AssemblyAI без сверки (asr_aai.json от сверки)
app.asr_save('ep_ok', out)   # так делает /render: edl.asr — уже сверенные слова
os.link(os.path.join(app.epdir('ep_ok'), 'raw.mp4'), os.path.join(app.epdir('ep_ok_r'), 'raw.mp4'))
on_ = app.asr_from_prev('ep_ok_r', original=False)
off_ = app.asr_from_prev('ep_ok_r', original=True)
ok(on_ and [w['text'] for w in on_['words']] == ['Главное,', 'главное', 'практическое'], '«Пересобрать», точные слова вкл. — сверенные слова')
ok(off_ and [w['text'] for w in off_['words']] == ['Главное,', 'практическое'] and off_['words'][0]['end'] == 2800,
   '«Пересобрать», точные слова выкл. — слова AssemblyAI как были')
ok(os.path.isfile(os.path.join(app.epdir('ep_ok_r'), 'asr_aai.json')), 'копия слов AssemblyAI переходит к новому номеру')

# 3) выключено (К5 не просил) — ответ AssemblyAI сразу и без изменений
make_ep('ep_off')
app.do_audio('ep_off', False, False)
t0 = time.time()
out3 = app.do_asr_local('ep_off', TR, 30)
ok(out3['words'] == A and out3['local_asr'].get('status') == 'off' and time.time() - t0 < 2, 'выключено: слова AssemblyAI как есть, без ожидания')

# 4) процесс упал без итога — слова AssemblyAI
make_ep('ep_die', 'die')
app.do_audio('ep_die', False, True)
time.sleep(1)
for p_ in list(app._LA['procs'].values()):
    p_.wait(timeout=20)
st = app.la_wait(app.epdir('ep_die'), 0)
ok(st.get('status') in ('running', 'error', 'timeout'), 'процесс упал, ждать 0 с: статус %s' % st.get('status'))
with open(os.path.join(app.epdir('ep_die'), 'local_asr.json')) as f:
    j = json.load(f)
j['started'] = time.time() - 60   # «давно начат»
with open(os.path.join(app.epdir('ep_die'), 'local_asr.json'), 'w') as f:
    json.dump(j, f)
out4 = app.do_asr_local('ep_die', TR, 10)
ok(out4['words'] == A and out4['local_asr'].get('status') == 'error', 'процесс упал: слова AssemblyAI как есть (%s)' % out4['local_asr'])

# 5) долго — останавливаем, слова AssemblyAI
make_ep('ep_slow', 'slow')
app.do_audio('ep_slow', False, True)
pr = app._LA['procs'].get(app.epdir('ep_slow'))
t0 = time.time()
out5 = app.do_asr_local('ep_slow', TR, 3)
ok(out5['words'] == A and out5['local_asr'].get('status') == 'timeout' and time.time() - t0 < 15, 'долго: через 3 с — слова AssemblyAI')
time.sleep(0.5)
ok(pr is not None and pr.poll() is not None, 'долгий процесс остановлен (ядра нужны монтажу)')

# 5б) 28.12 (задача 96): AssemblyAI не ответил — монтаж идёт на своих словах, а не встаёт
BAD = {'error': {'message': '503 Service Unavailable'}}
make_ep('ep_alone')
app.do_audio('ep_alone', False, True)
out6 = app.do_asr_local('ep_alone', BAD, 30)
ok(out6['status'] == 'completed' and [w['text'] for w in out6['words']] == ['Главное', 'главное', 'практическое'] and out6['local_asr']['status'] == 'alone' and '503' in out6['local_asr']['why'],
   'AssemblyAI не ответил: все слова от GigaAM, причина записана (%s)' % out6['local_asr'])
ok(all(a_['end'] <= b_['start'] and a_['end'] > a_['start'] for a_, b_ in zip(out6['words'], out6['words'][1:])) and out6['text'] and out6['audio_duration'] == 4, 'слова друг на друга не заходят, вид ответа — как у AssemblyAI')
ok(app._read_json(os.path.join(app.epdir('ep_alone'), 'asr.json')).get('words'), 'расшифровка сохранена рядом с записью — «Пересобрать» возьмёт её')
make_ep('ep_alone2')
app.do_audio('ep_alone2', False, False)
out7 = app.do_asr_local('ep_alone2', {}, 30)
ok(len(out7['words']) == 3, 'распознаватель ещё не запускали — запускается сейчас')
make_ep('ep_alone3', 'die')
app.do_audio('ep_alone3', False, False)
try:
    app.do_asr_local('ep_alone3', BAD, 25)
    ok(False, 'не вышло и у него — ошибка')
except RuntimeError as e:
    ok('AssemblyAI — 503' in str(e) and 'свой распознаватель' in str(e), 'не вышло и у него — понятная ошибка (%s)' % str(e)[:160])
m = app.asr_local.alone([{'text': 'а', 'start': 100, 'end': 300}, {'text': 'б', 'start': 320, 'end': 500}, {'text': 'в', 'start': 330, 'end': 700}], [(0, 90), (720, 2000)])
ok(all(x['end'] <= y['start'] for x, y in zip(m, m[1:])) and all(x['end'] - x['start'] >= 40 for x in m), 'слова встык и внахлёст — границы по порядку: %s' % [(x['start'], x['end']) for x in m])

# 6) проверка на старой записи: статус без запуска и уборка
st6 = app.do_asr_check({'episode_id': 'nope', 'action': 'status'})
ok(st6.get('status') == 'none' and st6.get('g_words') == 0, 'проверка: нет запуска — статус none')
ok(app.do_asr_check({'episode_id': 'nope', 'action': 'clean'}).get('status') == 'cleaned', 'проверка: уборка')
ok('local_asr' in app.FEATURES and 'local_asr_model' not in app.features(), '/health: метка local_asr; модели нет — без local_asr_model')

shutil.rmtree(TMP, ignore_errors=True)
print('ИТОГ:', 'ошибок нет' if not bad else 'ошибок: %d' % bad)
sys.exit(1 if bad else 0)
