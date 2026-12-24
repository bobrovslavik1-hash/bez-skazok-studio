"""Короткие новости (24.12, задача 82): запись кончилась сразу после последнего слова.
Репетиция 24.12 13:04 встала: «ролик ведущего 173.5 с короче плана 173.7 с» — план просил 0,35 с тишины после последнего слова, а в записи
её уже не было. На живой записи так выйдет, если выключить камеру сразу после последней фразы.
- edit_keep / edit_plan с длиной записи: план не длиннее того, что в ней есть; без длины — как раньше;
- auto целиком (сценарий 18.12): слова до самого конца файла, план ложится на вырезанный ролик ведущего; старый счёт на той же записи не ложится;
- render: не хватает доли секунды — хвост укорочен, ролик собран; не хватает 3 секунд — честная ошибка, как раньше.
Запуск: python3 worker/tests/vertical_tail_test.py"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
import vertical as v  # noqa: E402

fails = 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)) if extra else ''))
    fails += 0 if cond else 1


tmp = tempfile.mkdtemp(prefix='vtail_')
S = json.load(open(os.path.join(HERE, 'data', 'kn_short_1812.json'), encoding='utf-8'))
words, t = [], 0.6
for seg in S['segments']:
    for w in [x for x in v.re.sub(r'\[\d+\]', ' ', seg['text']).split() if v.wnorm(x)]:
        words.append([round(t, 3), round(t + 0.32, 3), w])
        t += 0.4 + (0.9 if v.re.search(r'[.!?…]["»]?$', w) else 0)
last = words[-1][1]
dur = round(last + 0.05, 3)      # камера выключена через 0,05 с после последнего слова

# ---------- длина плана ----------
for name, old, new in (('edit_keep', v.edit_keep(words), v.edit_keep(words, dur=dur)), ('edit_plan', v.edit_plan(words, S), v.edit_plan(words, S, dur=dur))):
    check(old['keep'][-1][1] > dur + 0.2, f'{name} без длины записи: как раньше, хвост за концом файла', old['keep'][-1][1] - dur)
    check(last - 0.05 <= new['keep'][-1][1] <= dur + 1e-6 and new['words'] == old['words'], f'{name} с длиной: до конца записи, слова те же', new['keep'][-1][1])
check(v.edit_plan(words, S, dur=last + 30) == v.edit_plan(words, S), 'в записи есть запас тишины — план прежний, до миллисекунды')
check(v.edit_plan(words, S, dur=0) == v.edit_plan(words, S), 'длина неизвестна — план прежний')

# ---------- auto: план ложится на ролик ведущего ----------
host = os.path.join(tmp, 'proxy.mp4')   # как после prepare(): mp4, 30 к/с, AAC
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-t', str(dur), '-i', 'color=c=gray:s=108x192:r=30', '-f', 'lavfi', '-t', str(dur), '-i',
                'sine=f=200:r=48000', '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', host], check=True)
got = {}
real, v.render = v.render, lambda plan, work, out, vf_pre='', progress=None: got.update(plan=plan) or {'ok': True}
work = os.path.join(tmp, 'w')
os.makedirs(work, exist_ok=True)
v.auto({'prepared': {'proxy': host, 'face': None}, 'words': words, 'script': S, 'long_inserts': [], 'direction': {}}, work, os.path.join(tmp, 'x.mp4'))
v.render = real
plan = got['plan']
cut1 = v.cut(host, plan['keep'], os.path.join(tmp, 'cut.mkv'))
hd = v.probe(cut1)['duration']
total = float(plan['segments'][-1]['t1'])
check(abs(hd - total) <= 0.1, 'auto: план ровно на вырезанную запись', (round(hd, 3), total))
npk = lambda f, st: int(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', st, '-count_packets', '-show_entries',  # noqa: E731
                                        'stream=nb_read_packets', '-of', 'csv=p=0', f], capture_output=True, text=True).stdout.strip().split(',')[0])
wav = os.path.join(tmp, 'a.wav')
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', cut1, '-map', '0:a', '-c', 'copy', wav], check=True)
a_s, v_s = v.probe(wav)['duration'], npk(cut1, 'v:0') / v.FPS
check(abs(a_s - v_s) <= 0.05, f"звук и картинка после {len(plan['keep'])} кусков не разошлись", (round(a_s, 3), round(v_s, 3)))
ed = v.edit_plan(words, S)
hd0 = v.probe(v.cut(host, ed['keep'], os.path.join(tmp, 'cut0.mkv')))['duration']
check(hd0 + 0.2 < ed['total'], 'прежний счёт на этой записи — та самая ошибка репетиции', (round(hd0, 3), ed['total']))

# ---------- render: запасной ход ----------
a = v.sample_assets(os.path.join(tmp, 'src'))
P = v.sample_plan(a)
full = v.probe(P['host_cut'])['duration']
want = float(P['segments'][-1]['t1'])
for miss, ok in ((0.4, True), (3.0, False)):
    h = os.path.join(tmp, f'host_{miss}.mkv')
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', P['host_cut'], '-t', '%.3f' % (want - miss), '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p',
                    '-c:a', 'pcm_s16le', h], check=True)
    q = json.loads(json.dumps(P))
    q['host_cut'] = h
    try:
        r = v.render(q, os.path.join(tmp, f'work_{miss}'), os.path.join(tmp, f'out_{miss}.mp4'))
        intro = float((r.get('intro') or {}).get('seconds') or 0) if (r.get('intro') or {}).get('style') in ('stamp', 'cover') else 0.0
        check(ok and r['tail_trim'] and abs(r['duration'] - intro - (want - miss)) < 0.15, f'не хватает {miss} с: ролик собран, хвост короче', (r['duration'], r['tail_trim'], want))
    except v.VerticalError as e:
        check(not ok and 'короче плана' in str(e), f'не хватает {miss} с: честная ошибка', e)

print('ИТОГ:', 'всё хорошо' if not fails else f'ошибок: {fails}')
sys.exit(1 if fails else 0)
