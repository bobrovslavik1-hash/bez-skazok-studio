"""Готовый ролик глазами и ушами — в настоящей сборке (28.12, задача 96): длинный (do_render) и короткий (vertical.render) из записи, где телефон начал
картинку на 2 с позже звука. Собрано верно — молчит; тот же ролик против записи, где картинка стоит на другом месте, — стоп. Уши здесь подставные:
модели речи в тестах нет. Запуск: python3 worker/tests/final_look_test.py"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..'), HERE]
os.environ.setdefault('MEDIA_DIR', tempfile.mkdtemp(prefix='look_'))
os.environ.setdefault('STATE_DIR', tempfile.mkdtemp(prefix='look_s_'))
import app  # noqa: E402
import lips as L  # noqa: E402
import talker  # noqa: E402
import vertical as V  # noqa: E402
from talker import ff, mux, talk  # noqa: E402

D = tempfile.mkdtemp(prefix='look_t_')
J = lambda n: os.path.join(D, n)  # noqa: E731
fails = 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)[:1500]) if (extra != '' and not cond) else ''), flush=True)
    fails += 0 if cond else 1


talker.start(D, 40)
talk(J('p.mp4'), 960, 540)
mux(J('p.mp4'), J('late.mp4'), off=2.0)      # как телефон 28.12
mux(J('p.mp4'), J('flat.mp4'))
ff('-f', 'lavfi', '-i', 'testsrc2=s=960x540:d=1', '-frames:v', '1', J('card.png'))

# уши: «услышанное» — слова плана на своих местах; что спросили — запоминаем
HEARD = []
WORDS = 'город мост ночью дети сирена фронт завод вода поезд рынок школа пилот берег цена закон письмо хлеб тревога суд граница'.split()


def hear(track, W, work, state, timeout=150):
    HEARD.append((track, W, state))
    return [dict(w) for w in SAID]


L.hear = hear
app.ears_state = lambda: '/нет/модели'
V.EARS = lambda: '/нет/модели'

# ---------- длинный ----------
ep, KEEP = 'look-1', [(2300, 6700), (7200, 11000), (11800, 16000), (16900, 21100), (21900, 26300), (27000, 31200), (31900, 36100)]
d = app.epdir(ep)
os.replace(J('late.mp4'), os.path.join(d, 'raw.mp4'))
acc, words = 0, []
for a, b in KEEP:
    for r in range(a + 100, b - 400, 430):
        words.append([acc + r - a, acc + r - a + 360, WORDS[len(words) % 20]])
    acc += b - a
cut3 = sum(b - a for a, b in KEEP[:3])
words = [[a + (1700 if a >= cut3 else 0), b + (1700 if a >= cut3 else 0), w] for a, b, w in words]
SAID = [{'text': w, 'start': a, 'end': b} for a, b, w in words]
edl = {'keep': [{'in_ms': a, 'out_ms': b} for a, b in KEEP], 'inserts': [{'marker': '1', 'path': J('card.png'), 'kind': 'photo', 'layout': 'full', 'at_ms': 5200, 'dur_ms': 3500}],
       'words': words, 'srt': '', 'gaps': [{'at_ms': cut3, 'dur_ms': 1700}], 'duration_ms': acc, 'bumpers': False, 'cta': False, 'sfx': False, 'zoom': 'cuts', 'denoise': False, 'bleep': True,
       'soft_cuts': True, 'chunk_s': 12, 'chunk_cache': True, 'chunk_by_cuts': True, 'shorts': [], 'file_check': True}
r = app.do_render(ep, edl)
fc = r['file_check']
lk = fc.get('look') or {}
check((lk.get('lips') or {}).get('ok', 0) >= 4 and abs(lk['lips']['lag_ms']) <= 40 and not fc['stop'], 'длинный: картинка в записи позже звука на 2 с, собрано верно — губы на месте, молчит', fc)
scr = json.load(open(os.path.join(d, 'out', 'screen.json'), encoding='utf-8'))      # 29.12 (задача 97): что и когда на экране — для статистики
check(scr['on'] == [[5.2, 8.7, 'photo', '', '1']] and abs(scr['len'] - r['duration_ms'] / 1000) < .05, 'длинный: что было на экране — записано', scr)
check(all(not (5.0 < p['t'] < 8.8) and not (12.4 < p['t'] + L.WIN_S and p['t'] < 14.1) for p in lk['lips']['spots']), 'места — мимо вставки и вклейки', lk['lips']['spots'])
check((lk.get('ears') or {}).get('heard') == 1.0 and HEARD and HEARD[-1][0].endswith('final.mp4'), 'длинный: послушал готовый файл, слова на месте', lk.get('ears'))
os.replace(os.path.join(d, 'raw.mp4'), J('late.mp4'))
# та же картинка, но в файле она стоит на 2 с раньше — так выглядит ролик, где монтаж забыл про сдвиг телефона
ff('-i', J('late.mp4'), '-itsoffset', '-2', '-i', J('late.mp4'), '-map', '1:v', '-map', '0:a', '-c', 'copy', os.path.join(d, 'raw.mp4'))
r2 = app.do_final_look({'episode_id': ep})
check(any('губы мимо голоса' in x and '2,0 с' in x for x in r2['stop']), 'сдвиг на 2 с — стоп', {k: r2[k] for k in ('stop', 'warn', 'lips')})
SAID = [dict(w, start=w['start'] + 2000, end=w['end'] + 2000) for w in SAID]
r3 = app.do_final_look({'episode_id': ep})
check(any('субтитры раньше слов на 2,0 с' in x for x in r3['stop']), 'субтитры на 2 с раньше слов — стоп', r3['stop'])
# запись тяжёлая: ролик собран из лёгкой копии, а сдвиг появился в копии
os.replace(os.path.join(d, 'raw.mp4'), J('early.mp4'))
os.replace(J('late.mp4'), os.path.join(d, 'raw.mp4'))
os.replace(J('early.mp4'), os.path.join(d, 'orig.mp4'))
r4 = app.do_final_look({'episode_id': ep})
check(any('губы мимо голоса' in x for x in r4['stop']) and abs((r4['lips'].get('copy') or {}).get('lag') or 0) >= 1900, 'копия разошлась с записью — стоп', {k: r4[k] for k in ('stop', 'lips')})

# ---------- короткий ----------
talk(J('v.mp4'), 540, 960, seed=4)
mux(J('v.mp4'), J('vrec.mp4'), off=2.0)
keep = [[2.3, 7.7], [8.2, 13.0], [13.8, 18.0], [18.9, 24.1], [24.9, 30.3]]
total = sum(b - a for a, b in keep)
ws, t = [], 0.0
for a, b in keep:
    x = t + .1
    while x < t + b - a - .5:
        ws.append([round(x, 2), round(x + .36, 2), WORDS[len(ws) % 20]])
        x += .43
    t += b - a
segs, t = [], 0.0
for n, k in enumerate((5.4, 4.8, 4.2, 5.2, 5.4)):
    segs.append({'t0': round(t, 3), 't1': round(t + k, 3), 'layout': ('host', 'close', 'split', 'host', 'close')[n]})
    if segs[-1]['layout'] == 'split':
        segs[-1]['insert'] = {'path': J('card.png'), 'kind': 'photo'}
    t += k
work, out = J('v_work'), J('v_out.mp4')
os.makedirs(J('v'), exist_ok=True)
prep = V.prepare(J('vrec.mp4'), J('v'))
V.copy_look(J('vrec.mp4'), prep['proxy'], prep['source'])
c = json.load(open(os.path.join(J('v'), 'copy_lips.json'), encoding='utf-8'))
check(c['ok'] >= 2 and c['lag'] == 0, 'короткий: губы в лёгкой копии на месте', c)
SAID = [{'text': w, 'start': int(a * 1000), 'end': int(b * 1000)} for a, b, w in ws]
plan = {'segments': segs, 'words': ws, 'keep': keep, 'prepared': prep, 'host': prep['proxy'], 'stories': [{'n': 1, 't0': 9.0, 'title': 'Удар по мосту'}], 'flags': {}, 'face': prep.get('face'),
        'preset': {'intro': {'style': 'cover', 'cover_s': 1.0}, 'rules': {'min_total_s': 5}}}
r = V.render(plan, work, out)
fc = r['file_check'] or {}
check((fc.get('lips') or {}).get('ok', 0) >= 2 and abs(fc['lips']['lag_ms']) <= 40 and not fc['stop'] and not fc['warn'], 'короткий: собрано верно — молчит', fc)
check((fc.get('ears') or {}).get('heard') == 1.0 and HEARD[-1][0].endswith('audio.m4a'), 'короткий: дорожку послушал рядом с картинкой', fc.get('ears'))
scr = json.load(open(os.path.join(os.path.dirname(out), 'screen.json'), encoding='utf-8'))
lead = r['duration'] - total      # заставка-обложка сдвигает всё, что после неё; здесь её нет — сдвиг 0
check(len(scr['on']) == 1 and scr['on'][0][2] == 'photo' and abs(scr['on'][0][0] - 10.2 - lead) < .06 and abs(scr['on'][0][1] - 14.4 - lead) < .06 and abs(scr['len'] - r['duration']) < .05,
      'короткий: что было на экране — записано', (scr, lead, r.get('intro')))
check(V.screen_note('/нет/папки', [(0, 1, 'photo', '', '1')], 5) == 0, 'не записалось — ролику всё равно')
json.dump({'lag': 400, 'ok': 3, 'n': 4}, open(os.path.join(J('v'), 'copy_lips.json'), 'w'))
r = V.render(dict(plan, sound_only=False), work, out)
check(any('губы мимо голоса' in x for x in (r['file_check'] or {}).get('stop') or []), 'сдвиг в копии — стоп и у короткого', r['file_check'])
V.EARS = None
hear_n = len(HEARD)
r = V.render(dict(plan, sound_only=True), work, out)
check(r['sound_only'] and r['ok'] and len(HEARD) == hear_n and 'error' not in (r['file_check'] or {}), 'пересборка одного звука без распознавателя — проходит', r['file_check'])
print('ИТОГ: ' + ('всё хорошо' if not fails else 'ошибок %d' % fails))
sys.exit(1 if fails else 0)
