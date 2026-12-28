"""Короткие новости: мат — как у длинных (28.12, задача 95). В звуке вместо слова писк, в субтитрах звёздочки; остальные слова целы.
И «только звук»: картинка прошлой сборки берётся готовой, если план кадра тот же. Запуск: python3 worker/tests/vertical_bleep_test.py"""
import copy
import glob
import hashlib
import os
import subprocess
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import mat  # noqa: E402
import vertical as V  # noqa: E402

fails, T, SEC, SR = 0, tempfile.mkdtemp(prefix='vbleep_'), 9.0, 48000


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)) if extra != '' else ''), flush=True)
    fails += 0 if cond else 1


# ---------- правило ----------
check([w for w in ('блядь,', 'похуй.', 'хуя', 'пиздец?', 'въебали.', 'дебилы', 'страхует', 'художник', 'сутки', 'ебал') if mat.is_mat(w)] == ['блядь,', 'похуй.', 'хуя', 'пиздец?', 'въебали.', 'ебал'],
      'мат узнаём, похожие слова не трогаем')
check(mat.mask_mat('Пиздец.') == 'П*****.' and mat.mask_mat('П*****.') == 'П*****.' and mat.is_mat('П*****.'), 'звёздочки: первая буква и знак целы, второй раз не прячем')

HZ16 = 16000
tone = lambda sec, amp: (np.sin(2 * np.pi * 180 * np.arange(int(sec * HZ16)) / HZ16) * amp * 32767).astype(np.int16)  # noqa: E731
pcm = np.concatenate([tone(1.0, .2), tone(.2, .0002), tone(.35, .1), tone(.75, .0002), tone(1.0, .2)])      # речь, пауза, слово, пауза, речь
b = mat.tight([[1.16, 2.34], [.3, .8], [2.6, 3.0]], pcm, HZ16)
check(abs(b[0][0] - 1.16) < .02 and abs(b[0][1] - 1.61) < .02 and b[1:] == [[.3, .8], [2.6, 3.0]], 'писк — пока слышно слово: растянутый конец ужат, остальное как было', b)
b = mat.tight([[1.16, 1.6], [.5, 1.0]], pcm, HZ16, at=lambda t: t if t < 1.2 else t + 1)
check(b == [[1.16, 1.6], [.5, 1.0]], 'слово через склейку не трогаем', b)

# ---------- ролик ----------
a = V.sample_assets(T, seconds=SEC)
words = [[0.2, 0.6, 'Ночью'], [0.6, 1.1, 'снова'], [1.1, 1.6, 'удар.'], [1.8, 2.4, 'Блядь,'], [2.4, 2.9, 'сколько'], [2.9, 3.4, 'можно?'], [3.6, 4.4, 'Видео'], [4.4, 5.2, 'с места.'],
         [5.4, 5.8, 'Какого'], [5.8, 6.3, 'хуя'], [6.3, 6.9, 'вы'], [6.9, 7.6, 'молчите?'], [7.7, 8.6, 'Всё.']]
preset = V.default_preset()
preset['rules']['target_s'], preset['rules']['tolerance_s'] = SEC, 1
plan = {'prepared': {'proxy': a['host'], 'face': a['face']}, 'host': a['host'], 'face': a['face'], 'keep': [[0.0, SEC]], 'words': words, 'preset': preset, 'day': '2026-12-19',
        'segments': [{'t0': 0.0, 't1': 3.5, 'layout': 'host'}, {'t0': 3.5, 't1': 6.0, 'layout': 'split', 'insert': {'path': a['video'], 'kind': 'video', 'source': 'Канал', 'ss': 1.0}},
                     {'t0': 6.0, 't1': SEC, 'layout': 'close'}],
        'stories': [{'t0': 0.0, 'title': 'Удар ночью'}], 'flags': {'fx_bleep': True, 'fx_v_intro': False}}
work, out = os.path.join(T, 'work'), os.path.join(T, 'o.mp4')


def sound(path):
    y = np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-ac', '1', '-ar', str(SR), '-f', 's16le', '-'], capture_output=True, check=True).stdout, np.int16) / 32768.0
    return lambda hz, t0, t1: float(np.abs(np.mean(y[int(t0 * SR):int(t1 * SR)] * np.exp(-2j * np.pi * hz * np.arange(int(t1 * SR) - int(t0 * SR)) / SR)))) * 2


def pic(path):
    return hashlib.md5(subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-map', '0:v', '-c', 'copy', '-f', 'h264', '-'], capture_output=True, check=True).stdout).hexdigest()


r = V.render(copy.deepcopy(plan), work, out)
s = sound(out)
voice = np.mean([s(180, x, x + .4) for x in (0.7, 2.45, 6.4, 7.0)])
check(r['audio']['bleeps'] == 2 and all(s(180, x, y) < 0.08 * voice for x, y in ((1.8, 2.4), (5.8, 6.3))), 'на мате голоса не слышно', [round(s(180, 1.8, 2.4), 4), round(s(180, 5.8, 6.3), 4), round(voice, 4)])
check(all(s(1000, x, y) > 0.05 for x, y in ((1.85, 2.35), (5.85, 6.25))) and all(s(1000, x, y) < 0.01 for x, y in ((0.7, 1.5), (2.5, 3.3), (6.45, 7.5))), 'на мате писк, на соседних словах — нет',
      [round(s(1000, x, y), 3) for x, y in ((1.85, 2.35), (5.85, 6.25), (2.5, 3.3), (6.45, 7.5))])
subs = ''.join(open(f, encoding='utf-8').read() for f in glob.glob(os.path.join(work, '**', '*.ass'), recursive=True))
check('Б****' in subs and 'х**' in subs and 'лядь' not in subs and 'хуя' not in subs and 'сколько' in subs, 'в субтитрах звёздочки, остальные слова целы')

p0 = pic(out)
q = copy.deepcopy(plan)
q['flags']['fx_bleep'], q['sound_only'] = False, True
r = V.render(q, work, out)
s = sound(out)
check(r['sound_only'] and pic(out) == p0 and s(1000, 1.85, 2.35) < 0.01 and s(180, 1.85, 2.35) > 0.5 * voice, 'только звук: картинка та же до байта, звук новый', (r['sound_only'], r['seconds']))
q['flags']['fx_bleep'] = True
r = V.render(q, work, out)
check(r['sound_only'] and pic(out) == p0 and sound(out)(1000, 1.85, 2.35) > 0.05, 'и обратно: писк на готовой картинке', r['seconds'])
q['segments'][2]['layout'] = 'host'
r = V.render(q, work, out)
check(not r['sound_only'] and pic(out) != p0, 'кадр поменялся — «только звук» не верит старой картинке и собирает всё')
print('ИТОГ:', 'всё хорошо' if not fails else 'ошибок %d' % fails)
sys.exit(1 if fails else 0)
