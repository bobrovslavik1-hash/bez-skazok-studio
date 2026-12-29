"""18.12 «Звук готового ролика: −14 LUFS и потолок пиков» (Главный план 6.1, задача 65, edl.audio_master). На синтетике, без сети:
- голос тише нормы (шум речевой полосы около −20 LUFS) + звуки монтажа с пиками до 0 dBFS и выше (как «Радар» и свисты) →
  после audio_master громкость −14 ± 1 LUFS, истинный пик ≤ −1 dBTP (было > −0,1 → «может хрипеть»);
- видео не пережимается: кодек, размер и число кадров те же, длина та же;
- громкий файл (−8 LUFS) тоже приводится к −14, а не только «тихий вверх»;
- запись без звука (тишина) — исключение «звука почти нет», ролик вызывающий оставляет как был.
Запуск: python3 worker/tests/audio_master_test.py (нужен ffmpeg)."""
import os, subprocess, sys, tempfile, types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ.setdefault('MEDIA_DIR', tempfile.mkdtemp())
os.environ.setdefault('STATE_DIR', tempfile.mkdtemp())
try:
    import fastapi  # noqa: F401
except ImportError:
    class _App:
        def __init__(self, *a, **k):
            pass

        def _dec(self, *a, **k):
            return lambda f: f
        get = post = put = delete = middleware = _dec
    fa = types.ModuleType('fastapi')
    fa.FastAPI, fa.Request = _App, object
    fr = types.ModuleType('fastapi.responses')
    fr.JSONResponse = dict
    sys.modules['fastapi'], sys.modules['fastapi.responses'] = fa, fr
import app  # noqa: E402

fails = 0


def check(cond, msg):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg, flush=True)
    fails += 0 if cond else 1


T = tempfile.mkdtemp()
DUR = 40


def make(name, voice_db, sfx=True, silent=False):
    """Ролик: тестовая картинка 320×180 + «голос» (розовый шум 300–3400 Гц, громкость voice_db) + щелчки/свисты с пиками выше 0 dBFS."""
    path = os.path.join(T, name)
    if silent:
        a = ['-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo:d=%d' % DUR]
        af = '[1:a]anull[a]'
    else:
        a = ['-f', 'lavfi', '-i', 'anoisesrc=d=%d:c=pink:r=48000:a=0.5:seed=7' % DUR,
             '-f', 'lavfi', '-i', "aevalsrc='if(lt(mod(t,5),0.06),1.5*sin(2*PI*1000*t),0)':s=48000:d=%d" % DUR]
        af = ('[1:a]highpass=f=300,lowpass=f=3400,volume=%sdB,aformat=channel_layouts=stereo[v];' % voice_db +
              ('[2:a]aformat=channel_layouts=stereo[s];[v][s]amix=inputs=2:normalize=0[a]' if sfx else '[v]anull[a]'))
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=320x180:r=30:d=%d' % DUR] + a +
                   ['-filter_complex', af, '-map', '0:v', '-map', '[a]', '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p',
                    '-c:a', 'aac', '-b:a', '160k', '-shortest', path], check=True)
    return path


def vinfo(p):
    out = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-count_packets', '-show_entries',
                          'stream=codec_name,width,height,nb_read_packets', '-of', 'csv=p=0', p], capture_output=True, text=True).stdout
    return out.strip()


# 1. тихий голос + громкие звуки монтажа
src = make('quiet.mp4', 5)
i0, tp0 = app._loudness(src)
print('до: %.1f LUFS, пик %.1f dBTP' % (i0, tp0))
check(tp0 > -0.1 and i0 < -17, 'заготовка как 16–18.12: пик выше −0,1 dBTP (file_check сказал бы «может хрипеть»)')
dst = os.path.join(T, 'quiet_m.mp4')
info = app.audio_master(src, dst)
i1, tp1 = app._loudness(dst)
print('после: %.1f LUFS, пик %.1f dBTP, %s' % (i1, tp1, info))
check(abs(i1 - app.MASTER_I) <= 1.0, 'громкость −14 ± 1 LUFS (%.1f)' % i1)
check(tp1 <= -1.0, 'истинный пик не выше −1 dBTP (%.1f)' % tp1)
check(vinfo(src) == vinfo(dst), 'видео не пережато: кодек, размер и число кадров те же (%s)' % vinfo(dst))
check(abs(app.probe(src)['duration'] - app.probe(dst)['duration']) < 0.1, 'длина та же')
check(info['i_in'] == round(i0, 1) and info['gain_db'] > 0 and info['tp_out'] is not None and info['tries'] in (1, 2, 3),
      'в итоге — громкость до/после, пик после, поправка (%+.1f дБ, заходов %d)' % (info['gain_db'], info['tries']))

# 2. громкий файл — вниз к −14
src2 = make('loud.mp4', 17, sfx=False)
i2, _ = app._loudness(src2)
dst2 = os.path.join(T, 'loud_m.mp4')
info2 = app.audio_master(src2, dst2)
i3, tp3 = app._loudness(dst2)
check(i2 > -12 and abs(i3 - app.MASTER_I) <= 1.0 and tp3 <= -1.0 and info2['gain_db'] < 0,
      'громкий (%.1f LUFS) → %.1f LUFS, пик %.1f dBTP' % (i2, i3, tp3))

# 2а. 22.12: сжатие в AAC само подняло пик (−0,7 при потолке −2) — второй заход опускает потолок
src4 = os.path.join(T, 'aac.mp4')
burst = "asetnsamples=64,highpass=f=1500,volume='if(lt(mod(t\\,1.7)\\,0.02)\\,0.9\\,0)':eval=frame"
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=320x180:r=30:d=30',
                '-f', 'lavfi', '-i', 'anoisesrc=d=30:c=pink:r=48000:a=0.5:seed=7', '-f', 'lavfi', '-i', 'anoisesrc=d=30:c=white:r=48000:a=0.9:seed=5',
                '-f', 'lavfi', '-i', 'anoisesrc=d=30:c=white:r=48000:a=0.9:seed=9', '-filter_complex',
                f'[1:a]highpass=f=300,lowpass=f=3400,volume=5dB,aformat=channel_layouts=stereo[v];[2:a]{burst}[l];[3:a]{burst}[r];'
                '[l][r]join=inputs=2:channel_layout=stereo[s];[v][s]amix=inputs=2:normalize=0[a]', '-map', '0:v', '-map', '[a]',
                '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', '-b:a', '160k', '-shortest', src4], check=True)
one = os.path.join(T, 'one.m4a')
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', src4, '-vn', '-af', app.master_filter(-14 - app._loudness(src4)[0]), '-c:a', 'aac', '-b:a', '160k', one], check=True)
info4 = app.audio_master(src4, os.path.join(T, 'aac_m.mp4'))
i4, tp4 = app._loudness(os.path.join(T, 'aac_m.mp4'))
check(app._loudness(one)[1] > -1.0 and tp4 <= -0.9 and abs(i4 - app.MASTER_I) <= 1.0 and info4['tries'] > 1 and info4['limit_db'] < app.MASTER_LIMIT_DB,
      'пик после AAC: один заход %.1f dBTP → %.1f dBTP, %.1f LUFS, %s' % (app._loudness(one)[1], tp4, i4, info4))

# 2б. порядок заходов без звука: итог всегда про последний собранный файл, потолок не ниже −4 дБ, лишних заходов нет
real = app._loudness, app.sh, app.probe


def seq(*vals):
    q, made = list(vals), []
    app._loudness = lambda p, timeout=0, **k: q.pop(0)
    app.sh = lambda cmd, timeout=0: made.append([x for x in cmd if 'alimiter' in str(x)])
    app.probe = lambda p: {'duration': 10.0}
    try:
        r = app.audio_master('a', 'b')
    finally:
        app._loudness, app.sh, app.probe = real
    return r, len([m for m in made if m])


r, n = seq((-15.0, 0.4), (-14.2, -0.7), (-14.3, -1.2))
check(n == 2 and r['tries'] == 2 and r['limit_db'] == -2.5 and r['tp_out'] == -1.2 and r['gain_db'] == 1.0, 'как 22.12: −0,7 → потолок −2,5 → −1,2 (%s)' % r)
r, n = seq((-15.0, 0.4), (-14.2, -1.3))
check(n == 1 and r['tries'] == 1 and r['limit_db'] == app.MASTER_LIMIT_DB, 'пик в норме — один заход, как раньше')
r, n = seq((-15.0, 0.4), (-14.2, 1.5), (-14.6, 0.2), (-14.4, -0.8))
check(n == 3 and r['limit_db'] == app.MASTER_LIMIT_MIN and r['tp_out'] == -0.8, 'не больше трёх заходов, потолок не ниже −4 дБ (%s)' % r)

# 3. тишина — не трогаем
src3 = make('silent.mp4', 0, silent=True)
try:
    app.audio_master(src3, os.path.join(T, 'silent_m.mp4'))
    check(False, 'тишина — должно быть исключение')
except RuntimeError as e:
    check('звука почти нет' in str(e), 'тишина → «звука почти нет», громкость не трогаем')

# 4. фильтр — передискретизация вокруг лимитера и без автоусиления
f = app.master_filter(1.5)
check('volume=1.50dB' in f and 'aresample=192000,alimiter' in f and 'level=0' in f and f.endswith('aresample=48000'),
      'фильтр: усиление, лимитер на 192 кГц без автоуровня, обратно 48 кГц')

print('ИТОГ:', 'всё прошло' if not fails else 'ошибок %d' % fails)
sys.exit(1 if fails else 0)
