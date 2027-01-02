"""План монтажа: Python (worker/plan.py) = узел n8n «Монтажный план» (n8n/К5_Монтажный_план.js), 22.12, Главный план 10.3.

    python3 worker/tests/plan_parity_test.py [--n 60] [--seed 1] [--data папка с data_*.json.gz ещё]

Нужен node. Настоящие записи (n8n/tests/data_*.json.gz) с переключателями новостей, без значений, всё выключено, всё включено —
и n случаев с правками: дубли, обрывки, оговорки, пропущенные фразы, паузы, растянутые слова с тишиной внутри, чужие и пропавшие
вставки, мнение тезисами, ручные вырезы, запись экрана, любые переключатели. Планы должны совпасть целиком, до миллисекунды.
Не совпало — печатает места и кладёт случай в /tmp/plan_diff_<номер>.json (повторить: --case файл)."""
import argparse
import copy
import glob
import gzip
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'worker'))
import plan  # noqa: E402

JS, RUN = os.path.join(ROOT, 'n8n', 'К5_Монтажный_план.js'), os.path.join(ROOT, 'n8n', 'tests', 'plan_run.js')
# переключатели новостей на 22.12 (Студия → Направления)
NEWS = dict(id='news', name='Без сказок — новости', brand_color='#111111', accent_color='#E53935', logo_url='', shorts=3, pause_cut_ms=700, pause_keep_ms=150,
            cut_pauses='TRUE', cut_retakes='TRUE', host_on_camera='TRUE', fx_zoom='FALSE', fx_multicam='FALSE', fx_keyguard='FALSE', fx_first40='FALSE', fx_ins_look='FALSE', fx_short_inserts='FALSE', fx_sub_fix='FALSE', fx_media='FALSE', fx_skip_story='FALSE',
            **{k: 'TRUE' for k in ('fx_sfx fx_bleep fx_denoise fx_speedup fx_shorts_fit fx_long_inserts fx_smart_anchors fx_clean_shots fx_pip_docs fx_exit fx_read_time '
                                   'fx_file_check fx_anchor_order fx_fast_redo fx_pip_mix fx_soft_cuts fx_align fx_max_host fx_stinger fx_stinger_gap fx_retake_window '
                                   'fx_chunk_by_cuts fx_hidden_pauses fx_stinger_quiet fx_review_reel fx_short_chunks fx_corner fx_script_align fx_audio_master fx_render_par').split()})
FLAGS = [k for k, v in NEWS.items() if v in ('TRUE', 'FALSE')]


def load(path):
    with gzip.open(path, 'rt', encoding='utf-8') as f:
        d = json.load(f)
    return d['words'], d['script']


def inserts(script, rnd=None, live=0):
    out = []
    for k, i in enumerate(script.get('inserts') or []):
        kind = i.get('kind')
        video = kind in ('post', 'map', 'number', 'chapter') or (kind == 'source_media' and k % 3 == 0)
        r = dict(marker=str(i.get('marker')), kind=kind, path='/m/ins_%s.%s' % (i.get('marker'), 'mp4' if video else 'jpg'), status='ok', note='Фото: ' + str(i.get('source') or ''),
                 spec=dict(url=i.get('source_url'), source=i.get('source_name') or 'Источник', badge='Скрин', captured_at='2026-12-21T11:50:59.550496+00:00'))
        if rnd:
            x = rnd.random()
            if x < .08:
                r['status'] = rnd.choice(['error', 'bad', 'pending'])
            elif x < .1:
                r['path'] = None
            elif x < .2:
                r['spec'] = json.dumps(r['spec'], ensure_ascii=False)
            elif x < .24:
                r['spec'] = rnd.choice([None, {}, {'url': 'https://t.me/s/abc/1', 'badge': ''}, {'badge': 'Я', 'captured_at': '2026-07-01T21:59:00Z'}])
            elif x < .27:
                r['kind'] = rnd.choice(['wikimedia', 'stock', 'callout', 'lower', 'quote', 'card', 'diagram'])
            if rnd.random() < .05:
                r['note'] = ''
            # 23.12 (задача 76): живое видео — вырезанный кусок держится целиком, картинки под ним уходят в запас
            if rnd.random() < .12 and isinstance(r['spec'], dict):
                r['spec'] = dict(r['spec'], live=rnd.choice([{'ms': 12000}, {'ms': 18000.4}, {'ms': '9000'}, {'ms': 31000}, {'ms': 24999.5}, {'ms': 5200}, {'ms': 0}, {'ms': None},
                                                             {'ms': 'x'}, {'ms': -5}, {}, None, [], 'да']))
        elif live and kind == 'source_media' and k % live == 0:
            r.update(path='/m/ins_%s_live.mp4' % i.get('marker'), spec=dict(r['spec'], live={'ms': 14000 + 1000 * (k % 9)}))
        out.append(r)
    return out


def case(words, script, flags, ins=None, au=None, ep=None):
    return dict(ep=dict(dict(id='t', direction_id='news', script=script), **(ep or {})), tr=dict(words=[dict(text=t, start=s, end=e) for s, e, t in words]),
                ins=inserts(script) if ins is None else ins, dirs=[{'id': 'other'}, flags], au={'screen_share': 0.022} if au is None else au)


# ---------- правки ----------
FILL = ['ну', 'э', 'знаете', 'блин', 'так', 'короче', 'ещё', 'раз', 'в', 'принципе', '35%', '1702', 'три', 'тысячи', 'The', 'Times', 'НАТО.', 'сто', 'двадцатого']


def spoil(rnd, words, script):
    """Случайные правки записи и сценария — как в жизни, только гуще."""
    W, sc = [list(w) for w in words], copy.deepcopy(script)
    if rnd.random() < .75:   # кусок выпуска: короче и быстрее, сценарий — целиком или его часть
        n = rnd.randint(60, 1400)
        a = rnd.randint(0, max(0, len(W) - n))
        W = W[a:a + n]
        if rnd.random() < .6:
            k = rnd.randint(1, len(sc['segments']))
            j = rnd.randint(0, len(sc['segments']) - k)
            if rnd.random() < .5:   # те же сюжеты, что и в записи (примерно)
                j = min(len(sc['segments']) - k, int(a / max(1, len(words)) * len(sc['segments'])))
            sc['segments'] = sc['segments'][j:j + k]
            sc['chapters'] = (sc.get('chapters') or [])[j:j + k]
    t0 = W[0][0] - rnd.randint(0, 5000)
    W = [[max(0, s - t0), max(0, e - t0), t] for s, e, t in W]

    def shift(i, d):
        for w in W[i:]:
            w[0] += d
            w[1] += d
    SIL = []
    for _ in range(rnd.randint(0, 14)):
        i, x = rnd.randint(0, len(W) - 1), rnd.random()
        if x < .4:   # дубль: 2–30 слов прочитаны, пауза или нет, прочитаны ещё раз (иногда с другого слова, с оговоркой, обрывком)
            n = min(rnd.choice([1, 2, 3, 4, 6, 9, 14, 22, 30]), len(W) - i)
            rep = [list(w) for w in W[i:i + n]]
            if n > 3 and rnd.random() < .5:
                rep = rep[:rnd.randint(2, n)]
            for w in rep:
                if rnd.random() < .12:
                    w[2] = rnd.choice(FILL) if rnd.random() < .5 else re.sub('.$', rnd.choice('аыоуе'), w[2])
            if rnd.random() < .2:
                rep = [w for w in rep if rnd.random() > .15] or rep
            pause = rnd.choice([0, 60, 260, 500, 900, 2500])
            d = rep[-1][1] - rep[0][0] + pause
            shift(i, d)
            W[i:i] = rep
        elif x < .5:   # пропустил
            del W[i:i + rnd.choice([1, 2, 5, 12, 40])]
            if not W:
                W = [[0, 300, 'конец.']]
        elif x < .62:   # свои слова
            t, new = W[i][0], []
            for _k in range(rnd.randint(1, 25)):
                d = rnd.randint(120, 500)
                new.append([t, t + d, rnd.choice(FILL)])
                t += d + rnd.choice([0, 0, 20, 300])
            shift(i, t - W[i][0])
            W[i:i] = new
        elif x < .8:   # пауза
            shift(i, rnd.choice([200, 700, 701, 900, 1500, 2299, 2300, 2400, 5000, 26000]))
        else:   # растянутое слово: внутри тишина и, может быть, второй заход
            s, e, _t = W[i]
            d, post = rnd.choice([500, 900, 2500]), rnd.choice([0, 100, 400, 900, 2500])
            W[i][1] += d + post
            shift(i + 1, d + post)
            SIL.append([e + rnd.choice([-40, 0, 40]), e + d])
            if rnd.random() < .3 and i + 1 < len(W):
                W.insert(i + 1, [W[i][1], W[i][1] + 100, W[i][2].lower().strip('.,')])
                shift(i + 2, 100)
    for w in W:
        if rnd.random() < .01:
            w[2] = rnd.choice(FILL)
        elif rnd.random() < .01:
            w[2] = w[2].rstrip('.,') + rnd.choice(['.', ',', '…', '?', ' —', '»', ''])
    # сценарий
    if rnd.random() < .5:
        for sg in sc['segments']:
            if rnd.random() < .4:   # часть текста — тезисами (мнение)
                p = re.split(r'(?<=[.!?…])\s+', sg.get('text') or '')
                k = rnd.randint(1, len(p))
                sg['text'], tail = ' '.join(p[:k]), p[k:]
                sg['opinion'] = [' '.join(x.split()[:7]) for x in tail][:4]
    for sh in sc.get('shorts') or []:
        x = rnd.random()
        if x < .3:
            sh['opinion_of'] = rnd.randint(1, len(sc['segments']))
        elif x < .5:
            sh[rnd.choice(['start_anchor', 'end_anchor'])] = rnd.choice(['', 'такого в записи нет совсем', ' '.join(w[2] for w in W[:5])])
        elif x < .7:
            a = rnd.randint(0, len(W) - 1)
            sh['start_anchor'], sh['end_anchor'] = ' '.join(w[2] for w in W[a:a + 5]), ' '.join(w[2] for w in W[a + 60:a + 66])
    for it in sc.get('inserts') or []:
        x = rnd.random()
        if x < .04:
            it['anchor'] = rnd.choice(['', None, 'совсем другие слова здесь стоят'])
        elif x < .08:
            it['anchor'] = ' '.join(w[2] for w in W[rnd.randint(0, len(W) - 1):][:rnd.randint(1, 7)])
        elif x < .1:
            it['marker'] = int(it['marker']) if str(it.get('marker')).isdigit() else it.get('marker')
        elif x < .13:
            it['seconds'] = rnd.choice([None, '7', 0, 12.5, 'x', 3])
        elif x < .16:
            it.update(kind=rnd.choice(['number', 'callout', 'lower', 'map', 'quote']), label=rnd.choice([W[rnd.randint(0, len(W) - 1)][2], 'С 15 декабря', '5 погибших', '']))
        elif x < .18:
            for k in ('label', 'quote', 'number', 'seconds', 'anchor')[:rnd.randint(1, 5)]:
                it.pop(k, None)
    if rnd.random() < .2:
        rnd.shuffle(sc['inserts'])
    if rnd.random() < .15:
        sc['cold_open_end'] = rnd.choice(['', None, ' '.join(w[2] for w in W[20:26])])
    for ch in sc.get('chapters') or []:
        if rnd.random() < .06:
            ch['anchor'] = rnd.choice(['', 'Итог.', ' '.join(w[2] for w in W[:3])])
    if rnd.random() < .3 and len(sc['segments']) > 1:   # 02.01: сюжет (чаще итог) начинается теми же словами, что первая новость
        k = rnd.choice([len(sc['segments']) - 1, rnd.randint(1, len(sc['segments']) - 1)])
        head = ' '.join(re.sub(r'\[\d+\]', ' ', sc['segments'][0].get('text') or '').split()[:rnd.randint(2, 6)])
        sc['segments'][k]['text'] = head + ' ' + str(sc['segments'][k].get('text') or '')
        if len(sc.get('chapters') or []) == len(sc['segments']):
            sc['chapters'][k]['anchor'] = ' '.join(sc['segments'][k]['text'].split()[:rnd.randint(3, 8)])
    if rnd.random() < .05:
        sc.pop(rnd.choice(['chapters', 'shorts', 'title', 'inserts']), None)
    return W, sc, SIL


def with_spares(rnd, sc):
    """23.12: свежие фото сюжетов (script.spares) — вместе с тем, что может прийти битым."""
    n = max(1, len(sc.get('segments') or []))
    sp = [{'seg': rnd.randrange(n), 'path': '/m/spare_%d.jpg' % i, 'badge': rnd.choice(['Источник: Канал', '', None])} for i in range(rnd.randint(1, 20))]
    return dict(sc, spares=sp + rnd.sample([None, {'seg': '2', 'path': '/m/x.jpg'}, {'seg': -1, 'path': '/m/x.jpg'}, {'seg': 0}, {'seg': 1.5, 'path': '/m/x.jpg'}, 'текст'], rnd.randint(0, 3)))


def random_case(rnd, words, script):
    W, sc, SIL = spoil(rnd, words, script)
    if rnd.random() < .6:
        sc = with_spares(rnd, sc)
    if rnd.random() < .5:
        d = dict(NEWS)
        for k in rnd.sample(FLAGS, rnd.randint(0, 5)):
            d[k] = rnd.choice(['TRUE', 'FALSE', '', None])
    else:
        d = {'id': 'news'}
        for k in FLAGS:
            x = rnd.random()
            if x < .75:
                d[k] = 'TRUE' if x < .5 else rnd.choice(['FALSE', 'true', '', None])
    if rnd.random() < .2:
        d.update(pause_cut_ms=rnd.choice([400, 1200, None, '', '900', 0]), pause_keep_ms=rnd.choice([0, 80, 250, '200', None]))
    if rnd.random() < .1:
        d['shorts'] = rnd.choice([0, '0', '', None, 5])
    au = {'screen_share': rnd.choice([0.02, 0.02, 0.1, 0.4, None, 0.9])}
    if rnd.random() < .7:
        au['silences'] = sorted([[a, b] for a, b in SIL] + [[w[1], w[1] + rnd.randint(300, 900)] for w in rnd.sample(W, min(len(W), 40))])
    ep = {}
    if rnd.random() < .3:
        end = W[-1][1]
        cuts = [[a, a + rnd.randint(200, 9000)] for a in (rnd.randint(0, end) for _ in range(rnd.randint(1, 4)))]
        ep['manual_cuts'] = rnd.choice([cuts, json.dumps(cuts), [dict(from_ms=a, to_ms=b) for a, b in cuts], cuts + [None, ['x', 'y'], [5, 1]]])
    if rnd.random() < .1:
        ep['script'] = json.dumps(sc, ensure_ascii=False)
    c = case(W, sc, d, inserts(sc, rnd), au if rnd.random() < .95 else {}, ep)
    if rnd.random() < .4:   # «слух» (22.12, задача 71): что ещё вырезать, что вернуть, какие места показать
        end = W[-1][1]
        spans = lambda n, m: [[x, x + rnd.randint(80, m)] for x in (rnd.randint(0, end) for _ in range(rnd.randint(0, n)))]   # noqa: E731
        c['tr']['ear'] = {'v': 'e', 'cuts': spans(5, 4000), 'back': spans(6, 6000), 'stats': {'joints': 3, 'clean': 2}, 'review': [{'at_ms': 5, 'why': 'x', 'prio': 4}]}
        if rnd.random() < .2:
            c['tr']['ear'].pop(rnd.choice(['cuts', 'back', 'review', 'stats']))
    if rnd.random() < .3:
        c['tr']['local_asr'] = rnd.choice([{'status': 'error', 'error': 'нет ответа ' * 40}, {'status': 'ok', 'model': 'g', 'asr_s': 41.5, 'waited_s': 3, 'speed_x': 33.1,
                                          'retimed_n': 12, 'inserted_n': 2, 'inserted': [{'at': W[len(W) // 2][0], 'text': 'слово', 'why': 'пауза'}, {'at': 100, 'text': 'x'}]}, {}])
    return c


def run_js(cases):
    with tempfile.TemporaryDirectory() as t:
        a, b = os.path.join(t, 'c.json'), os.path.join(t, 'o.json')
        with open(a, 'w', encoding='utf-8') as f:
            json.dump(cases, f, ensure_ascii=False)
        r = subprocess.run(['node', RUN, JS, a, b], capture_output=True, text=True)
        if r.returncode:
            raise SystemExit('node: ' + r.stderr[-2000:])
        with open(b, encoding='utf-8') as f:
            return json.load(f), r.stdout.strip()


def run_py(c):
    try:
        return {'out': json.loads(json.dumps(plan.build(c['ep'], c['tr'], c['ins'], c['dirs'], c.get('au')), ensure_ascii=False))}
    except Exception as e:  # noqa
        return {'err': '%s: %s' % (type(e).__name__, e)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--n', type=int, default=60)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--data', default='')
    ap.add_argument('--case', default='')
    a = ap.parse_args()
    names, cases = [], []
    if a.case:
        names, cases = [a.case], [json.load(open(a.case, encoding='utf-8'))]
    else:
        files = sorted(glob.glob(os.path.join(ROOT, 'n8n', 'tests', 'data_*.json.gz')) + (glob.glob(os.path.join(a.data, '*.json.gz')) if a.data else []))
        recs = [load(f) for f in files]
        for f, (w, s) in zip(files, recs):
            for nm, d in (('новости', NEWS), ('без значений', {'id': 'news'}), ('всё выкл.', {'id': 'news', **{k: 'FALSE' for k in FLAGS}}), ('всё вкл.', {'id': 'news', **{k: 'TRUE' for k in FLAGS}})):
                names.append('%s · %s' % (os.path.basename(f), nm))
                cases.append(case(w, s, d))
            names.append('%s · живое видео' % os.path.basename(f))
            cases.append(case(w, s, NEWS, inserts(s, live=2)))
            names.append('%s · новый вид, свежие фото' % os.path.basename(f))
            cases.append(case(w, with_spares(random.Random(7), s), dict(NEWS, fx_ins_look='TRUE', fx_short_inserts='TRUE', fx_sub_fix='TRUE', fx_media='TRUE')))
        for k in range(a.n):
            rnd = random.Random(a.seed * 100003 + k)
            w, s = rnd.choice(recs)
            names.append('правки %d/%d' % (a.seed, k))
            cases.append(random_case(rnd, w, s))
    bad, js_err, t_py, cut_n, ins_n, sa_n = 0, 0, 0.0, 0, 0, 0
    for at in range(0, len(cases), 200):
        part = cases[at:at + 200]
        js, note = run_js(part)
        for k, (c, j) in enumerate(zip(part, js)):
            t = time.time()
            p = run_py(c)
            t_py += time.time() - t
            name = names[at + k]
            if 'err' in j or 'err' in p:
                js_err += 1
                if ('err' in j) != ('err' in p):   # падать должны оба
                    d = ['JS: %s | Python: %s' % (j.get('err', 'ок'), p.get('err', 'ок'))]
                else:
                    continue
            else:
                d = plan.diff(j['out'], p['out'])
                cut_n += j['out']['stats']['cuts']
                ins_n += len(j['out']['edl']['inserts'])
                sa_n += (j['out']['stats'].get('script_align') or {}).get('jumps') or 0
            if d:
                bad += 1
                fn = '/tmp/plan_diff_%d.json' % (at + k)
                json.dump(c, open(fn, 'w', encoding='utf-8'), ensure_ascii=False)
                print('НЕ СОВПАЛО %s (%d мест) → %s' % (name, len(d), fn))
                for x in d[:6]:
                    print('    ' + x)
    print('случаев %d: совпало %d, не совпало %d (упали оба: %d) · вырезов %d, вставок %d, возвратов %d · Python %.1f с' % (
        len(cases), len(cases) - bad, bad, js_err, cut_n, ins_n, sa_n, t_py))
    if not a.case and (js_err > len(cases) * 0.1 or not cut_n or not sa_n):
        print('ОШИБКА: случаи не проверяют план (слишком много падений или пусто)')
        bad += 1
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
