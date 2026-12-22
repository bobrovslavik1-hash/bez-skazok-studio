"""22.12 (задача 74): звук коротких — пик после AAC не выше −1 dBTP, а если поправка не вышла, ролик остаётся как раньше. Без сети, нужен ffmpeg.
Запуск: python3 worker/tests/vertical_sound_test.py"""
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import vertical as v  # noqa: E402

T, fails = tempfile.mkdtemp(), 0


def check(cond, msg):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg, flush=True)
    fails += 0 if cond else 1


def host(name, amp, per=1.7, wid=0.02):
    """«Голос» (шум речевой полосы) и редкие резкие щелчки громкостью amp."""
    p = os.path.join(T, name + '.wav')
    g = f"asetnsamples=64,highpass=f=1500,volume='if(lt(mod(t\\,{per})\\,{wid})\\,{amp}\\,0)':eval=frame"
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'anoisesrc=d=40:c=pink:r=48000:a=0.5:seed=7',
                    '-f', 'lavfi', '-i', 'anoisesrc=d=40:c=white:r=48000:a=0.9:seed=5', '-filter_complex',
                    f'[0:a]highpass=f=300,lowpass=f=3400,volume=5dB[v];[1:a]{g}[b];[v][b]amix=inputs=2:normalize=0,aformat=channel_layouts=mono[a]',
                    '-map', '[a]', '-ac', '1', p], check=True)
    return p


def build(h, out):
    return v.build_audio({'segments': []}, {'preset': {'rules': {}}, 'infos': {h: {'audio': True}}, 'host': h, 'work': T}, 40.0, out)


def dur(p):
    return float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', p], capture_output=True, text=True).stdout)


real = v.tame_peak
for name, amp, per, wid in (('щелчки', 0.9, 1.7, 0.02), ('частые', 0.6, 0.4, 0.015), ('редкие громкие', 1.3, 3.1, 0.03)):
    h, a, b = host(name, amp, per, wid), os.path.join(T, 'a.m4a'), os.path.join(T, 'b.m4a')
    v.tame_peak = lambda *x: {}
    build(h, a)
    v.tame_peak = real
    r = build(h, b)
    (_, tp0), (i1, tp1) = v.loud_peak(a), v.loud_peak(b)
    check(tp0 > -0.5 and tp1 <= -0.9 and r['tp_fixes'] >= 1 and r['tp_out'] == tp1, '%s: пик %.1f → %.1f dBTP, заходов %d' % (name, tp0, tp1, r['tp_fixes']))
    check(abs(i1 + 14) <= 1.2 and abs(dur(a) - dur(b)) < 0.05, '%s: громкость %.1f LUFS, длина та же' % (name, i1))

h, out = host('спокойный', 0.0), os.path.join(T, 'c.m4a')
r = build(h, out)
check(r['tp_fixes'] == 0 and r['tp_out'] <= -1.0, 'пик в норме (%.1f) — второй раз не собираем' % r['tp_out'])


def boom(*a):
    raise RuntimeError('нет ebur128')


v.tame_peak = boom
out = os.path.join(T, 'd.m4a')
r = build(h, out)
v.tame_peak = real
check(r.get('tp_error') == 'нет ebur128' and dur(out) > 39.5, 'поправка упала — звук собран, как раньше, ошибка записана')
check(not [f for f in os.listdir(T) if f.endswith('.tp.m4a')], 'временных файлов не осталось')
print('ИТОГ:', 'всё прошло' if not fails else 'ошибок %d' % fails)
sys.exit(1 if fails else 0)
