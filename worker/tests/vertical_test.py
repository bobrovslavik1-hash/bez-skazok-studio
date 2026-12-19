"""Короткие новости 9:16, шаги 3–4 (18.12, задача 68; docs/КОРОТКИЕ_НОВОСТИ/00_ПЛАН.md) — без сети, на заготовках vertical.sample_*.
Ждём:
- проверка плана (правила раздела 4): эталонный план чистый; чужое видео дольше 9 с, «вставка + голос» без ведущего, лицо < 50 %,
  дыра между сегментами, неизвестный шаблон, шаблон без вставки — ошибки; длинный план и длина мимо 2:50 — предупреждения;
- субтитры: реплика не больше 2 строк по 24 знака и 3,2 с, подсветка — ровно одно слово в событии, ASS не ниже 1520 (v2: внизу);
- геометрия: субтитры не на лице ни в одном шаблоне (ведущий, крупно, сплит — по лицу заготовки и по лицу у верхнего/нижнего края);
- плашки: значок и плашка сюжета не висят одновременно, подпись источника в сплите не под плашкой;
- эталонный ролик 24 с со всеми шестью шаблонами и растворениями: 1080×1920, ровно 720 кадров, звук на всю длину, громкость −14 ± 1 LUFS;
  кадры шаблонов похожи на эталонные (миниатюры 90×160, средняя разница < порога; --update — записать эталон);
- замер: сколько секунд сборки на секунду ролика (печать, для плана — 3 минуты на сервере 6–15 мин).
Запуск: python3 worker/tests/vertical_test.py [--update]"""
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
import vertical as v  # noqa: E402

REF = os.path.join(HERE, 'data', 'vertical_ref')
fails = 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)) if extra else ''))
    fails += 0 if cond else 1


tmp = os.environ.get('MC_TMP') or tempfile.mkdtemp(prefix='vt_')
os.makedirs(tmp, exist_ok=True)
t_all = time.time()
a = v.sample_assets(os.path.join(tmp, 'src'))
plan = v.sample_plan(a)
P = v.load_preset(plan['preset'])

# ---------- проверка плана ----------
c = v.check_plan(plan)
check(c['ok'] and not c['warnings'], 'эталонный план чистый', c['errors'] + c['warnings'])
check(c['stats']['host_share'] >= 0.5, 'лицо ведущего ≥ 50 % ролика', c['stats']['host_share'])


def segs(*items):
    out, t = [], 0.0
    for lay, d, ins in items:
        s = {'t0': t, 't1': t + d, 'layout': lay}
        if ins:
            s['insert'] = ins
        out.append(s)
        t += d
    return out


VID = {'path': a['video'], 'kind': 'video'}
bad = {'segments': segs(('host', 3, None), ('split', 4, VID), ('split', 3.5, VID), ('voice', 3, VID), ('host', 3, None)), 'preset': plan['preset']}
e = v.check_plan(bad)['errors']
check(any('чужое видео' in x for x in e), 'чужое видео 10,5 с подряд — ошибка', e)
bad = {'segments': segs(('host', 3, None), ('voice', 5, VID), ('voice', 5, {'path': a['photo'], 'kind': 'image'}), ('host', 3, None)), 'preset': plan['preset']}
check(any('вставка + голос' in x for x in v.check_plan(bad)['errors']), '«вставка + голос» 10 с без ведущего — ошибка')
bad = {'segments': segs(('host', 3, None), ('voice', 4, {'path': a['photo'], 'kind': 'image'}), ('card', 4, {'path': a['card_quote'], 'kind': 'card'}),
                        ('voice', 4, {'path': a['photo'], 'kind': 'image'}), ('card', 4, {'path': a['card_quote'], 'kind': 'card'})), 'preset': plan['preset']}
check(any('лицо ведущего' in x for x in v.check_plan(bad)['errors']), 'лицо ведущего меньше 50 % — ошибка')
bad = {'segments': [{'t0': 0, 't1': 3, 'layout': 'host'}, {'t0': 3.5, 't1': 6, 'layout': 'host'}, {'t0': 6, 't1': 8, 'layout': 'diagonal'},
                    {'t0': 8, 't1': 11, 'layout': 'split'}], 'preset': plan['preset']}
e = v.check_plan(bad)['errors']
check(any('дыра' in x for x in e) and any('неизвестный шаблон' in x for x in e) and any('нужна вставка' in x for x in e),
      'дыра, неизвестный шаблон, сплит без вставки — ошибки', e)
w = v.check_plan({'segments': segs(('host', 2, None), ('split', 6, {'path': a['photo'], 'kind': 'image'}), ('host', 2, None))})['warnings']
check(any('длинный план' in x for x in w) and any('длина' in x for x in w), 'план 6 с и ролик 10 с вместо 2:50 — предупреждения', w)

# ---------- субтитры ----------
cs = v.cues(plan['words'], **v._cue_args(P))
check(all(len(x['lines']) <= 2 for x in cs), 'реплика — не больше 2 строк')
check(all(len(' '.join(x['words'][i][2] for i in ln)) <= 24 or len(ln) == 1 for x in cs for ln in x['lines']), 'строка — до 24 знаков')
check(all(x['t1'] - x['t0'] <= 3.2 + 0.61 for x in cs), 'реплика — до 3,2 с (+ удержание до 0,6 с)')
check(all(cs[i]['t1'] <= cs[i + 1]['t0'] + 1e-6 for i in range(len(cs) - 1)), 'реплики не наслаиваются')
ass = os.path.join(tmp, 'x.ass')
n = v.seg_ass(ass, P, 'host', cs, 0, 3, True)
body = [ln for ln in open(ass, encoding='utf-8') if ln.startswith('Dialogue:')]
check(n > 0 and all(ln.count('\\c&H3DC8FF&') == 1 for ln in body), 'подсветка: ровно одно слово в событии', n)
check(all('\\pos(505,1590)' in ln for ln in body), 'ведущий: субтитры внизу (низ 1590 — над подписью Instagram, центр 505 — левее кнопок; пресет v3, 19.12)')
v.seg_ass(ass, P, 'split', cs, 3, 6, True)
check(all('\\an5\\pos(540,905)' in ln for ln in open(ass, encoding='utf-8') if ln.startswith('Dialogue:')), 'сплит: субтитры на стыке (центр 905)')
v.seg_ass(ass, P, 'voice', cs, 6, 9, False)
dl = [ln for ln in open(ass, encoding='utf-8') if ln.startswith('Dialogue:')]
check(dl and all(',Box,' in ln and '\\c&H3DC8FF&' not in ln for ln in dl), 'вставка + голос: подложка, без подсветки при выключенной')

# ---------- субтитры не на лице ----------
line_px = P['subs']['line_px']
for face in (a['face'], {'cx': 0.5, 'ey': 0.22, 'fh': 0.12}, {'cx': 0.45, 'ey': 0.45, 'fh': 0.2}):
    f = v.face_or_default(face)
    for k in ('host', 'close'):
        L = P['layouts'][k]
        g = v.host_view(f, L['zoom'], L['eye_y'])
        chin = (f['ey'] + 0.62 * f['fh']) * g['h'] - g['y']
        top = L['subs']['y'] - 2 * line_px
        check(top > chin, f'{k}: верх субтитров ({top}) ниже подбородка ({chin:.0f}), лицо {face}')
    L = P['layouts']['split']
    iy, ih = L['insert']['y'], L['insert']['h']
    g = v.split_view(f, L['host']['face_y'], iy + ih)
    eyes = f['ey'] * g['h'] - g['crop_y'] + g['top']
    sub_bottom = L['subs']['y'] + line_px
    check(sub_bottom < eyes - 0.25 * f['fh'] * g['h'], f'сплит: субтитры над лбом, не на глазах (низ {sub_bottom}, глаза {eyes:.0f}), лицо {face}')

# ---------- плашки ----------
assets = v.build_assets(plan, P, os.path.join(tmp, 'gfx'))
fn = v.overlays_fn(plan, P, assets, True)
for sg in plan['segments']:
    L = float(sg['t1']) - float(sg['t0'])
    ov = fn(sg, L)
    plates = [o for o in ov if 'plate_' in o['png']]
    chips = [o for o in ov if 'chip_' in o['png']]
    srcs = [o for o in ov if 'src_' in o['png']]
    clash = any(max(p['a'], c_['a']) < min(p['b'], c_['b']) - 1e-6 for p in plates for c_ in chips)
    check(not clash, f'{sg["layout"]} {sg["t0"]}: значок и плашка сюжета не вместе')
    if sg['layout'] == 'split':
        check(not any(max(p['a'], s_['a']) < min(p['b'], s_['b']) - 1e-6 for p in plates for s_ in srcs), 'сплит: подпись источника не под плашкой')

# ---------- эталонный ролик ----------
t0 = time.time()
r = v.render(plan, os.path.join(tmp, 'work'), os.path.join(tmp, 'final.mp4'))
sec = time.time() - t0
pr = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-count_frames', '-show_entries', 'stream=codec_type,width,height,nb_read_frames,duration',
                                '-of', 'json', r['out']], capture_output=True, text=True).stdout)
vs = [s_ for s_ in pr['streams'] if s_['codec_type'] == 'video'][0]
au = [s_ for s_ in pr['streams'] if s_['codec_type'] == 'audio']
check((vs['width'], vs['height']) == (1080, 1920), 'кадр 1080×1920', (vs['width'], vs['height']))
check(int(vs['nb_read_frames']) == 720, 'ровно 720 кадров (24 с × 30), растворения длину не съели', vs['nb_read_frames'])
check(au and abs(float(au[0]['duration']) - 24.0) < 0.1, 'звук на всю длину', au and au[0].get('duration'))
check(r['soft_cuts'] >= 3 and r['groups'] < r['segments'], 'растворения на вставки собраны', (r['soft_cuts'], r['groups'], r['segments']))
lo = v.loudness(r['out'])
check(lo and abs(float(lo['input_i']) + 14) <= 1.0, 'громкость −14 ± 1 LUFS', lo and lo['input_i'])
tg = v.tg_version(r['out'], os.path.join(tmp, 'tg_same.mp4'), 48)
check(not tg['reencoded'] and os.path.getsize(tg['path']) == os.path.getsize(r['out']), 'Telegram: влезает в 48 МБ — тот же файл без пережатия')
tg = v.tg_version(r['out'], os.path.join(tmp, 'tg_small.mp4'), 2.0)
check(tg['reencoded'] and os.path.getsize(tg['path']) <= 2 * 1048576 and v.probe(tg['path'])['h'] == 1280, 'Telegram: не влезает — 720×1280 под размер', tg)
print(f'замер: {sec:.1f} с сборки на 24 с ролика — {sec / 24:.2f} с на секунду ролика (3 мин ≈ {sec / 24 * 170 / 60:.1f} мин на этой машине)')


def thumb(t):
    return subprocess.run(['ffmpeg', '-v', 'error', '-ss', '%.2f' % t, '-i', r['out'], '-frames:v', '1', '-vf', 'scale=90:160,format=gray',
                           '-f', 'rawvideo', '-'], capture_output=True).stdout


update = '--update' in sys.argv
os.makedirs(REF, exist_ok=True)
for k, t in v.MOCKUP_AT.items():
    px = thumb(t)
    ref = os.path.join(REF, k + '.gray')
    if update or not os.path.exists(ref):
        open(ref, 'wb').write(px)
        print('эталон записан:', ref)
        continue
    old = open(ref, 'rb').read()
    diff = sum(abs(x - y) for x, y in zip(px, old)) / max(1, len(px)) if len(px) == len(old) else 255
    check(diff < 12, f'кадр шаблона «{k}» похож на эталон', round(diff, 2))

print(f'всё за {time.time() - t_all:.0f} с')
print('ИТОГ:', 'всё хорошо' if not fails else f'ошибок: {fails}')
sys.exit(1 if fails else 0)
