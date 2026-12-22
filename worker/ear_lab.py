#!/usr/bin/env python3
"""Лаборатория слуха (22.12, задача 71): проверка ear.py на настоящем голосе Алекса с заранее известным ответом. В выпусках ничего не меняет.

В словах и в звуке записи (или готового ролика) подсаживаются места, где ответ известен:
  «призрак» — повтор есть только в словах: расшифровка разделила слово пополам, дописала его в паузе, переставила два слова местами.
              В звуке повтора нет → вырезать нельзя ничего;
  «повтор»  — кусок звука (1–3 слова или обрывок) сказан ещё раз прямо перед собой, как настоящая оговорка → вырезать надо его и только его.
Потом — обычный ход ear.run и сверка: сколько призраков вырезано (должно быть 0), сколько повторов найдено, не задет ли соседний звук.

    python3 worker/ear_lab.py run <plan_in.json.gz> <звук> <итог.json> [--state DIR]     в plan_in — поле lab: {n, seed}
"""
import gzip
import json
import os
import random
import re
import sys
import time

import asr_local as LA
import ear as ME
import plan as MP

APART = 11000      # мс между подсаженными местами: кусочки для прослушивания не должны задевать соседние


def spots(data, need):
    """Где можно подсадить: слово, вокруг которого читают сценарий (3 до и 5 после), не рядом с настоящими местами слуха. → [номер слова, …]"""
    P = MP.Plan(**data)
    P.run()
    S = ME.Said(P)
    busy = [(p['a'], p['b']) for p in ME.places(S)] + [(a, b) for a, b in P.merged if b - a > 2500]
    out = []
    for q in range(4, len(S.wt) - 8):
        i = S.wi[q]
        if S.wi[q - 1] == i or S.wi[q + 1] == i or any(S.w2s[z] < 0 for z in range(q - 3, q + 6)):
            continue
        if any(S.w2s[z + 1] - S.w2s[z] != 1 for z in range(q - 3, q + 5)):
            continue
        if any(S.wi[z + 1] - S.wi[z] != 1 for z in range(q - 3, q + 5)) or not 160 <= P.e[i] - P.s[i] <= 1100:
            continue
        if any(a - 9000 < P.s[i] < b + 9000 for a, b in busy) or P.e[i + 4] - P.s[i - 3] > 6500:
            continue
        out.append(i)
    return P, out


def pick(P, cand, n, rnd):
    rnd.shuffle(cand)
    got = []
    for i in cand:
        if all(abs(P.s[i] - P.s[j]) >= APART for j in got):
            got.append(i)
            if len(got) == n:
                break
    return sorted(got)


def bare(t):
    return re.sub(r'[^\w-]+', '', str(t))


def build(data, x, n=40, seed=1):
    """→ (data с подсаженными словами, звук с подсаженными повторами, места [{'kind','how','a','b','text'}], правда — что на самом деле звучит)"""
    import numpy as np
    rnd = random.Random(seed)
    P, cand = spots(data, n)
    at = pick(P, cand, n, rnd)
    ms = LA.SR // 1000
    W = [[P.s[i], P.e[i], str(P.t[i])] for i in range(P.n)]
    words, truth, parts, marks, shift, last, used = [], [], [], [], 0, 0, set(at)
    q = np.sort(np.abs(x[::97].astype(np.int32)))
    lvl = max(2.0, float(q[len(q) // 10]))      # фон записи: паузу вставляем не мёртвой тишиной
    noise = np.random.default_rng(seed)
    k, i = 0, 0
    while i < P.n:
        s, e, t = W[i]
        if i not in used:
            words.append({'text': t, 'start': s + shift, 'end': e + shift})
            truth.append(words[-1])
            i += 1
            continue
        how = ('half', 'full', 'pause', 'part', 'swap', 'full2', 'tail', 'part')[k % 8]
        k += 1
        gap = s - W[i - 1][1]
        if how == 'pause' and gap < 260:
            how = 'half'
        if how in ('half', 'tail', 'pause', 'swap'):                 # призрак: звук не трогаем
            m = int(s + (e - s) * rnd.uniform(0.4, 0.6))
            if how == 'half':
                new = [[s, m, bare(t)], [m, e, t]]
            elif how == 'tail':
                new = [[s, m, t], [m, e, bare(t)[len(bare(t)) // 2:] or t]]
            elif how == 'pause':
                new = [[int(s - gap * 0.75), int(s - 30), bare(t)], [s, e, t]]
            else:                                                    # слова местами: времена остаются, слова меняются
                s2, e2, t2 = W[i + 1]
                new = [[s, e, t2], [s2, e2, t]]
                truth.append({'text': t, 'start': s + shift, 'end': e + shift})
                i += 1
                s, e, t = W[i]
            truth.append({'text': t, 'start': s + shift, 'end': e + shift})
            words += [{'text': c, 'start': a + shift, 'end': b + shift} for a, b, c in new]
            marks.append({'kind': 'ghost', 'how': how, 'a': new[0][0] + shift, 'b': new[-1][1] + shift, 'text': ' '.join(c for _a, _b, c in new)})
            i += 1
            continue
        nw = {'full': 1, 'full2': rnd.choice((2, 3)), 'part': rnd.choice((1, 2))}[how]
        frag = how == 'part'
        z = i + nw - 1
        t1 = W[z][1] + 25
        said = [[a, b, bare(c)] for a, b, c in W[i:z + 1]]
        if frag:                                                     # обрывок последнего слова: «должны рас…»
            share = rnd.uniform(0.5, 0.75)
            t1 = int(W[z][0] + (W[z][1] - W[z][0]) * share)
            c = said[-1][2]
            said[-1] = [said[-1][0], t1, c[:max(2, int(len(c) * share))]]
        c0 = max(s - 40, W[i - 1][1] - 10)
        piece = x[c0 * ms:t1 * ms].copy()
        if len(piece) < 120 * ms:
            words.append({'text': t, 'start': s + shift, 'end': e + shift})
            truth.append(words[-1])
            i += 1
            continue
        f = 8 * ms                                                   # без щелчков на стыках
        r = np.linspace(0, 1, f)
        piece[:f] = (piece[:f] * r).astype(np.int16)
        piece[-f:] = (piece[-f:] * r[::-1]).astype(np.int16)
        pause = rnd.choice((60, 140, 260, 420, 650))
        hush = (noise.normal(0, lvl, pause * ms)).astype(np.int16)
        parts += [x[last * ms:c0 * ms], piece, hush]
        d = t1 - c0 + pause
        words += [{'text': c, 'start': a + shift, 'end': b + shift} for a, b, c in said]
        truth += words[-len(said):]
        marks.append({'kind': 'real', 'how': how, 'a': c0 + shift, 'b': c0 + shift + d, 'text': ' '.join(c for _a, _b, c in said) + ' | ' + ' '.join(w[2] for w in W[i:z + 2]), 'pause': pause})
        last, shift = c0, shift + d
        words.append({'text': t, 'start': s + shift, 'end': e + shift})
        truth.append(words[-1])
        i += 1
    parts.append(x[last * ms:])
    return dict(data, tr=dict(data['tr'], words=words, joints=[])), np.concatenate(parts), marks, truth


def judge(data, ear, marks):
    """Сверка с правдой. Вырезы — и самого плана (дубли), и слуха."""
    P0 = MP.Plan(**data)
    P0.run()
    plan_cuts = [(a, b) for a, b in P0.retakes if b - a >= 60]
    ears = [(a, b) for a, b in ear['cuts']]

    def over(cs, a, b):
        return sum(max(0, min(b, y) - max(a, x)) for x, y in cs)
    res = {'ghost': {'n': 0, 'ear_cut': [], 'plan_cut': []}, 'real': {'n': 0, 'by_ear': 0, 'by_plan': 0, 'missed': [], 'hurt': [], 'edges': []}, 'other': []}
    heard = {(h['a'], h['b']): h for h in ear.get('heard') or []}
    for m in marks:
        a, b = m['a'], m['b']
        near = [dict(why=h.get('why'), pick=h['pick'], heard=[' '.join(w[2] for w in c.get('text') or []) for c in h['clips']]) for (u, v), h in heard.items() if u < b + 300 and v > a - 300]
        if m['kind'] == 'ghost':
            res['ghost']['n'] += 1
            if over(ears, a, b) >= 60:
                res['ghost']['ear_cut'].append(dict(m, near=near))
            elif over(plan_cuts, a, b) >= 60:
                res['ghost']['plan_cut'].append(m)
            continue
        R = res['real']
        R['n'] += 1
        by_plan, by_ear = over(plan_cuts, a, b), over(ears, a, b)
        if by_plan >= 0.6 * (b - a):
            R['by_plan'] += 1
        elif by_ear >= 0.6 * (b - a - m['pause']):
            R['by_ear'] += 1
            c = [z for z in ears if z[0] < b and z[1] > a]
            R['edges'].append([min(z[0] for z in c) - a, max(z[1] for z in c) - b])      # мс: начало и конец выреза против правды
            wide = max(a - min(z[0] for z in c), max(z[1] for z in c) - b)
            if wide > 90:
                R['hurt'].append(dict(m, extra_ms=wide, near=near))
        else:
            R['missed'].append(dict(m, near=near))
    for x, y in ears:
        if not any(x < m['b'] + 50 and y > m['a'] - 50 for m in marks):
            h = next((h for h in ear.get('heard') or [] if any(c.get('cuts') and c['cuts'][0][0] == x for c in h['clips'])), {})
            res['other'].append({'a': x, 'b': y, 'words': h.get('words'), 'heard': [' '.join(w[2] for w in c.get('text') or []) for c in h.get('clips') or []]})
    return res


def run(data, audio, state=None):
    lab = data.pop('lab', None) or {}
    t0 = time.time()
    x = LA.decode(audio)
    d2, x2, marks, _truth = build(data, x, int(lab.get('n') or 40), int(lab.get('seed') or 1))
    ME.MAX_CLIPS = 2000
    e = ME.run(d2, x2, state)
    r = judge(d2, e, marks)
    return {'status': 'done', 'v': ME.VERSION, 'marks': len(marks), 'ghost': r['ghost'], 'real': r['real'], 'other': r['other'], 'stats': {k: v for k, v in e['stats'].items() if k != 'log'},
            'secs': round(time.time() - t0, 1), 'peak_mb': LA._peak_mb(),
            'replay': {'words': [[w['start'], w['end'], w['text']] for w in d2['tr']['words']], 'au': d2.get('au'), 'marks': marks, 'heard': e['heard']}}


def main(argv):
    if len(argv) < 4 or argv[0] != 'run':
        print('ear_lab.py run <plan_in.json.gz> <звук> <итог.json> [--state DIR]')
        return 2
    try:
        with gzip.open(argv[1], 'rt', encoding='utf-8') as f:
            data = json.load(f)
        out = run(data, argv[2], argv[argv.index('--state') + 1] if '--state' in argv else None)
    except Exception as e:  # noqa
        out = {'status': 'error', 'error': LA.why(e)[-800:]}
    with open(argv[3] + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False)
    os.replace(argv[3] + '.tmp', argv[3])
    return 0 if out['status'] == 'done' else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
