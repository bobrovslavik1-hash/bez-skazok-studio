"""29.12 (задача 101) «Картинка с первой секунды» (fx_first40): в начале длинного нет ни заставки, ни тишины.
1) План: голос — с первой четверти секунды (раньше первое слово звучало на 3,3–3,8-й), картинка — с нулевой, в первые 40 секунд ведущий один в кадре не дольше 10 с;
   выключено — план как был. Настоящие записи: n8n/tests/data_2026-12-01 и 12-10.
2) Сборка (do_render на синтетике): no_intro — первый кадр уже с картинкой, заставка не рисуется, энд-карта на месте; без no_intro — заставка, как раньше.
Запуск: python3 worker/tests/first40_test.py (нужны ffmpeg, Pillow, numpy; браузер не нужен)."""
import glob, os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import chunk_cuts_test as base  # noqa: E402
import plan_parity_test as T  # noqa: E402
app, plan = base.app, T.plan
fails = 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + ('' if cond else '  ' + str(extra)[:400]), flush=True)
    fails += 0 if cond else 1


# ---------- 1. план ----------
def make(words, script, on):
    c = T.case(words, script, dict(T.NEWS, fx_first40='TRUE' if on else 'FALSE', fx_skip_story='TRUE'))
    return plan.build(c['ep'], c['tr'], c['ins'], c['dirs'], c.get('au'))['edl']


def alone(e, upto=40000):
    """Самый длинный кусок первых 40 секунд, когда ведущий один в кадре."""
    last, worst = 0, 0
    for a, b in sorted((p['at_ms'], p['at_ms'] + p['dur_ms']) for p in e['inserts'] if p['kind'] not in ('lower', 'callout')):
        if last >= upto:
            break
        worst, last = max(worst, a - last), max(last, b)
    return worst


for f in sorted(glob.glob(os.path.join(T.ROOT, 'n8n', 'tests', 'data_2026-12-*.json.gz'))):
    w, sc = T.load(f)
    old, new = make(w, sc, False), make(w, sc, True)
    first = lambda e: (e['words'][0]['s'] if isinstance(e['words'][0], dict) else e['words'][0][0])  # noqa: E731
    pic = [p for p in new['inserts'] if p['kind'] not in ('chapter', 'stinger', 'lower', 'callout')]
    check(first(new) <= 300 and new.get('no_intro') is True and new['stinger_intro'] is False and 'no_intro' not in old, '%s: первое слово на %d мс (было %d), заставки нет' % (os.path.basename(f)[5:15], first(new), first(old)))
    check(pic[0]['at_ms'] == 0 and pic[0]['dur_ms'] >= 2000 and pic[0]['layout'] == 'full_pip', 'картинка — с нулевой секунды', pic[0])
    check(alone(new) <= 10000 and alone(new) <= alone(old), 'в первые 40 секунд один в кадре не дольше %.1f с (было %.1f)' % (alone(new) / 1000, alone(old) / 1000))
    row = sorted((p for p in new['inserts'] if p['kind'] not in ('lower', 'callout')), key=lambda p: p['at_ms'])
    check(all(a['at_ms'] + a['dur_ms'] <= b['at_ms'] + 1 for a, b in zip(row, row[1:]) if a['at_ms'] < 60000), 'картинки друг на друга не налезают', [(p['marker'], p['at_ms'], p['dur_ms']) for p in row[:8]])
    late = lambda e, d: [(p['marker'], p['at_ms'] + d) for p in e['inserts'] if p['at_ms'] > 90000 and not p.get('fill')]  # noqa: E731
    shift = old['duration_ms'] - new['duration_ms']
    check(late(old, 0) == late(new, shift), 'дальше план тот же, только раньше на %.1f с' % (shift / 1000))


# ---------- 2. сборка ----------
def main():
    d = tempfile.mkdtemp()
    base.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=red:size=1920x1080', '-frames:v', '1', os.path.join(d, 'red.png')])
    src = os.path.join(d, 'raw.mp4')
    base.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=gray:size=1280x720:rate=30:duration=24', '-f', 'lavfi', '-i', 'aevalsrc=0.3*sin(2*PI*220*t):s=48000:d=24',
              '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', src])
    asked = []

    def frames(jobs):      # вместо браузера: заставка — сплошной синий, энд-карта — зелёный
        out = []
        for _h, sec, p in jobs:
            asked.append(os.path.basename(p))
            c = 'blue' if 'intro' in p else 'green'
            base.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=%s:size=1920x1080:rate=30:duration=%.2f' % (c, sec), '-pix_fmt', 'argb', '-c:v', 'qtrle', p + '.mov'])
            out.append(p + '.mov')
        return out
    app.render_frames = app.render_frames_cached = frames

    def go(name, **kw):
        asked.clear()
        ep = 'f40-' + name
        shutil.rmtree(app.epdir(ep), ignore_errors=True)
        os.link(src, os.path.join(app.epdir(ep), 'raw.mp4'))
        app.do_render(ep, dict({'keep': [{'in_ms': 0, 'out_ms': 24000}], 'inserts': [{'marker': '1', 'kind': 'source_media', 'path': os.path.join(d, 'red.png'), 'at_ms': 0, 'dur_ms': 8000, 'layout': 'full', 'badge': ''}],
                                'words': [], 'srt': '', 'shorts': [], 'brand': {}, 'bumpers': True, 'cta': False, 'zoom': 'off', 'sfx': True, 'denoise': False}, **kw))
        p = os.path.join(app.epdir(ep, 'out'), 'final.mp4')

        def px(t):
            b = subprocess.run(['ffmpeg', '-v', 'error', '-ss', str(t), '-i', p, '-frames:v', '1', '-vf', 'crop=2:2:960:540,scale=1:1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', 'pipe:1'], capture_output=True, check=True).stdout
            return max(zip(b, ('красный', 'зелёный', 'синий')))[1] if max(b) - min(b) > 60 else 'серый'
        return px, round(app.probe(p)['duration'], 1), list(asked)
    px, n1, a1 = go('old')
    check(px(1.0) == 'синий' and px(6.0) == 'красный' and any('intro' in x for x in a1), 'выключено — заставка в начале, как раньше', (px(1.0), px(6.0), a1))
    px, n2, a2 = go('new', no_intro=True)
    check(px(0.0) == 'красный' or px(0.4) == 'красный', 'картинка видна сразу', (px(0.0), px(0.4)))
    check(px(1.0) == 'красный' and not any('intro' in x for x in a2) and any('outro' in x for x in a2) and px(n2 - 1) == 'зелёный' and n1 == n2, 'заставки нет, энд-карта на месте, длина та же: %s с' % n2, (a2, n1, n2, px(n2 - 1)))


main()
print('\nОШИБОК: %d' % fails if fails else '\nВсё ОК')
sys.exit(1 if fails else 0)
