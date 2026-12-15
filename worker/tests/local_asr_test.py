#!/usr/bin/env python3
"""Точные слова (15.12, задача 50): сверка слов AssemblyAI со словами GigaAM — worker/asr_local.py merge().
Без модели: слова записи 10.12 (n8n/tests/data_2026-12-10.json.gz) и подделки ровно как 14.12 — как их отдаёт AssemblyAI
(растянутое слово прячет второй заход / паузу / повтор) и как их слышит GigaAM (отдельные слова, метки 40 мс).
Потом — «Монтажный план» К5 (node) на сверенных словах, БЕЗ переключателя «Запинки внутри слова» и без карты тишины:
вырезы должны найтись по самим словам.

    python3 worker/tests/local_asr_test.py
"""
import gzip
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'worker'))
import asr_local as LA  # noqa: E402

DATA = os.path.join(ROOT, 'n8n', 'tests', 'data_2026-12-10.json.gz')
K5 = os.path.join(ROOT, 'n8n', 'К5_Монтажный_план.js')
bad = 0


def ok(cond, msg):
    global bad
    print(('ок  ' if cond else 'ОШИБКА ') + msg, flush=True)
    if not cond:
        bad += 1


D = json.load(gzip.open(DATA))
W0 = [list(w) for w in D['words']]   # [нач, кон, текст]


def is_end(t):
    return re.search(r'[.!?…][»"]?$', str(t).strip()) is not None


def spot(W, frm):
    """Предложение из 5+ обычных слов подряд (как в hidden_pauses_check.js) — место для подделки."""
    for i in range(max(1, frm), len(W) - 8):
        if not is_end(W[i - 1][2]):
            continue
        ws = W[i:i + 6]
        if any(is_end(w[2]) or w[1] - w[0] > 700 or len(re.sub(r'[\W\d_]', '', w[2])) < 3 for w in ws[:5]):
            continue
        if any(ws[j + 1][0] - ws[j][1] > 200 for j in range(5)):
            continue
        return i
    return -1


def words(W, src=None):
    return [{'text': t, 'start': s, 'end': e, 'confidence': 0.95} for s, e, t in W]


def shift_from(W, k, d):
    for i in range(k, len(W)):
        W[i][0] += d
        W[i][1] += d


def gfix(W):
    """Как слышит GigaAM: те же слова, метки ±40 мс, растянутых слов не бывает (слово — сколько звучит)."""
    rnd = random.Random(7)
    G = []
    for s, e, t in W:
        d = min(e - s, LA.need(t) + 80)
        j = rnd.choice((-40, 0, 40))
        G.append([max(0, s + j), s + j + max(40, d), t])
    return G


# ---------- 0) чистые случаи ----------
o, r = LA.merge([], [], None)
ok(o == [] and r['a_words'] == 0, 'пусто → пусто')
A = words(W0[:50])
o, r = LA.merge(A, [], None)
ok([w['text'] for w in o] == [w['text'] for w in A] and r['inserted_n'] == 0 and r['retimed_n'] == 0, 'нет слов GigaAM → слова AssemblyAI как есть')
ok(LA.sim('пригородн', 'пригородной') >= 0.8 and LA.sim('удары', 'удар') >= 0.8 and LA.sim('Главное,', 'главное') == 1.0
   and LA.sim('говорит', 'говорил') >= 0.9 and LA.sim('35', 'тридцать') == 0.0 and LA.sim('Kyiv', 'Киев') >= 0.6, 'похожесть слов')

# ---------- токены → слова, куски по тихим местам ----------
class Seg:
    def __init__(self, start, tokens, ts, te, lp):
        self.start, self.tokens, self.timestamps, self.end_timestamps, self.logprobs = start, tokens, ts, te, lp


sw = LA.seg_words(Seg(10.0, [' При', 'город', 'ной', ',', ' э', ' и'], [0.0, 0.08, 0.16, 0.2, 0.5, 0.9],
                      [0.04, 0.12, 0.2, 0.24, 0.56, 0.94], [-0.01, -0.02, -0.01, -0.05, -0.3, -0.01]))
ok([w['text'] for w in sw] == ['Пригородной,', 'э', 'и'] and sw[0]['start'] == 10000 and sw[0]['end'] == 10240 and sw[2]['start'] == 10900
   and 0.9 < sw[0]['confidence'] <= 1.0, 'токены e2e (часть слова с пробелом) → слова и время, мс записи')
sw2 = LA.seg_words(Seg(0.0, ['п', 'р', 'и', ' ', 'и'], [0.0, 0.04, 0.08, 0.12, 0.2], [0.04, 0.08, 0.12, 0.16, 0.24], None))
ok([w['text'] for w in sw2] == ['при', 'и'] and sw2[1]['confidence'] is None, 'словарь по буквам (пробел — отдельный токен) → слова')
sw3 = LA.seg_words(Seg(0.0, [' Гла', 'вное', 'во'], [0.04, 0.2, 6.0], [0.08, 0.3, 6.08], [-0.1, -0.1, -2.0]))
ok([(w['text'], w['start'], w['end']) for w in sw3] == [('Главное', 40, 300), ('во', 6000, 6080)],
   'токены без пробела, но через паузу 5,7 с — разные слова (не одно слово на 6 с)')
try:
    import numpy as np
    rnd = np.random.RandomState(3)
    x = (rnd.randn(16000 * 50) * 3000).astype(np.int16)
    for q0 in (12.0, 27.0, 41.0):   # тихие места
        x[int(q0 * 16000):int((q0 + 0.6) * 16000)] = (rnd.randn(int(0.6 * 16000)) * 30).astype(np.int16)
    sp = LA.spans(x)
    ok(len(sp) >= 3 and all(b - a <= 20.05 for a, b in sp) and abs(sp[-1][1] - 50.0) < 0.05 and sp[0][0] == 0.0
       and all(any(q0 - 0.1 <= a <= q0 + 0.7 for q0 in (12.0, 27.0, 41.0)) for a, _ in sp[1:]),
       'куски ≤ 20 с, границы — в тихих местах: %s' % ', '.join('%.1f–%.1f' % s_ for s_ in sp))
except ImportError:
    print('    (нет numpy — куски не проверены)')

# ---------- 1) вся запись 10.12: GigaAM слышит то же — меняется только время растянутых слов ----------
A1 = words(W0)
G1 = words(gfix(W0))
for g in G1:   # у GigaAM другой вид: без заглавных и с той же пунктуацией — сверка по смыслу слова
    g['text'] = g['text'].lower()
o1, r1 = LA.merge(A1, G1, None)
ok(len(o1) == len(A1) and r1['inserted_n'] == 0, 'запись 10.12 без подделок: ни одного вставленного слова (%d слов)' % len(o1))
ok([w['text'] for w in o1] == [w['text'] for w in A1], 'запись 10.12: текст слов AssemblyAI не тронут')
nst = sum(1 for w in A1 if LA.stretched(w))
ok(r1['retimed_n'] == nst, 'время поменялось только у растянутых слов: %d из %d (растянутых %d)' % (r1['retimed_n'], len(A1), nst))
ok(all(int(o1[k]['start']) >= int(o1[k - 1]['start']) and int(o1[k - 1]['end']) <= int(o1[k]['start']) + 0 for k in range(1, len(o1))),
   'слова по порядку и без наложений')

# ---------- 2) подделки как 14.12 ----------
W = [w[:] for w in W0]   # что отдаёт AssemblyAI
T = [w[:] for w in W0]   # что звучит на самом деле (GigaAM)
SIL = []
# (А) «Днепр, удары по пригородн… [2,6 с] Днепр, удар по пригородной» — AssemblyAI: одно растянутое слово на всё
p = spot(W, 300)
frag_txt = re.sub(r'[^\w]', '', T[p + 3][2])
frag_txt = frag_txt[:max(4, int(len(frag_txt) * 0.6))]
frag_d = int((T[p + 3][1] - T[p + 3][0]) * 0.6)
first = [x[:] for x in T[p:p + 3]] + [[T[p + 3][0], T[p + 3][0] + frag_d, frag_txt]]
gap = 2600
delta = (first[-1][1] - T[p][0]) + gap   # второй заход начинается после обрыва и паузы
a_end_first = first[-1][1]
shift_from(T, p, delta)
T[p:p] = first
SIL.append([a_end_first + 60, a_end_first + gap - 60])
# AssemblyAI: первые 3 слова — первого захода, 4-е растянуто от обрыва до конца второго захода, дальше — второй заход
shift_from(W, p + 4, delta)
W[p + 3] = [first[3][0], T[p + 4 + 3][1], W[p + 3][2]]
pA = (first[0][0], T[p + 4][0])   # [начало первого захода, начало второго]
# (Б) «Главное, [тишина] главное практическое»: AssemblyAI — первое растянуто на всё, второе 0,1 с в конце
q = spot(W, p + 400)
qT = next(i for i, x in enumerate(T) if x[0] == W[q][0] and x[2] == W[q][2])
d3 = W[q][1] - W[q][0]
s3 = W[q][0]
second3 = [s3 + d3 + 2000, s3 + 2 * d3 + 2000, W[q][2].lower().rstrip(',.')]
shift_from(W, q + 1, 2000 + d3 + 100)
shift_from(T, qT + 1, 2000 + d3 + 100)
W[q] = [s3, second3[1], W[q][2]]
W.insert(q + 1, [W[q][1], W[q][1] + 100, second3[2]])
T.insert(qT + 1, second3)
SIL.append([s3 + d3 + 60, s3 + d3 + 1940])
pB = (s3, second3[0])
# (В) пауза 2,5 с внутри слова: AssemblyAI тянет слово на тишину после него
u = spot(W, q + 400)
uT = next(i for i, x in enumerate(T) if x[0] == W[u][0] and x[2] == W[u][2])
a4 = W[u + 2][1]
W[u + 2][1] += 2500
shift_from(W, u + 3, 2500)
shift_from(T, uT + 3, 2500)
SIL.append([a4 + 60, a4 + 2440])
pV = (a4 + 300, a4 + 2200)
# (Г) брошенный заход, которого AssemblyAI не написал вовсе (в паузе): GigaAM — «эхо» следующих слов
v = spot(W, u + 400)
vT = next(i for i, x in enumerate(T) if x[0] == W[v][0] and x[2] == W[v][2])
ab = [x[:] for x in T[vT:vT + 2]]
gap2 = 1800
delta2 = (ab[-1][1] - ab[0][0]) + gap2
shift_from(W, v, delta2)
shift_from(T, vT, delta2)
T[vT:vT] = ab
SIL.append([ab[-1][1] + 60, ab[-1][1] + gap2 - 60])
pG = (ab[0][0], W[v][0])
# (Д) шум в паузе: «э», «мм» и неуверенное чужое слово — паузу не рвут
z = spot(W, v + 400)
zT = next(i for i, x in enumerate(T) if x[0] == W[z][0] and x[2] == W[z][2])
shift_from(W, z, 2400)
shift_from(T, zT, 2400)
z0 = W[z][0] - 2400
noise = [{'text': 'э', 'start': z0 + 300, 'end': z0 + 500, 'confidence': 0.9},
         {'text': 'мм', 'start': z0 + 900, 'end': z0 + 1100, 'confidence': 0.8},
         {'text': 'трактор', 'start': z0 + 1400, 'end': z0 + 1800, 'confidence': 0.4}]

A2 = words(W)
G2 = words(gfix(T)) + noise
G2.sort(key=lambda g: g['start'])
o2, r2 = LA.merge(A2, G2, SIL)
txt = lambda lo, hi: [w['text'] for w in o2 if lo <= w['start'] < hi]   # noqa: E731
print('    вставлено: ' + '; '.join('%s (%s)' % (x['text'], x['why']) for x in r2['inserted']))
print('    время GigaAM: ' + '; '.join('%s (%s)' % (x['text'], x['why']) for x in r2['retimed']))
ok(frag_txt in txt(pA[0], pA[1]) and sum(1 for t in txt(pA[0] - 50, pA[1] + 50) if LA.rkey(t) == LA.rkey(W0[p][2])) == 2,
   '(А) обрыв и второй заход видны отдельными словами: %s' % ' '.join(txt(pA[0] - 50, pA[1] + 2000)))
ok(sum(1 for t in txt(pB[0] - 300, pB[1] + 400) if LA.rkey(t) == LA.rkey(W0[q][2])) == 2 and
   all(not LA.stretched(w) for w in o2 if pB[0] - 300 <= w['start'] < pB[1] + 400), '(Б) «X, [тишина] x»: два коротких слова, ни одного растянутого')
wv = [w for w in o2 if w['start'] <= pV[0] < w['end'] + 100]
ok(not wv, '(В) пауза 2,5 с больше не внутри слова')
ok(len(txt(pG[0] - 50, pG[1] - 50)) == 2, '(Г) брошенный заход в паузе вставлен как «эхо»: %s' % ' '.join(txt(pG[0] - 50, pG[1] - 50)))
ok(not txt(z0 + 100, z0 + 2300), '(Д) «э», «мм» и неуверенное чужое слово в паузе не вставлены')
ok(all(int(o2[k - 1]['end']) <= int(o2[k]['start']) for k in range(1, len(o2))), 'слова по порядку и без наложений')
far = [x for x in r2['retimed'] if x['why'] == 'не на месте']
ok(len(far) <= 2, 'слов «не на месте» почти нет (подделки ±40 мс): %d' % len(far))


# ---------- предохранители: распознавания «не сходятся» — слова AssemblyAI как есть ----------
Gs = [dict(g, start=g['start'] + 550, end=g['end'] + 550) for g in G1]   # сдвиг всех меток на 0,55 с
os_, rs = LA.merge(A1, Gs, None)
ok(rs.get('suspect') and [w['start'] for w in os_] == [w['start'] for w in A1], 'сдвиг всех меток GigaAM — сверка отменена: %s' % rs.get('suspect'))
Gc = [dict(g, start=g['start'] % 20000, end=g['start'] % 20000 + (g['end'] - g['start'])) for g in G1]   # время «от начала куска»
Gc.sort(key=lambda g: g['start'])
oc, rc = LA.merge(A1, Gc, None)
ok(rc.get('suspect') and [w['start'] for w in oc] == [w['start'] for w in A1], 'время GigaAM не от начала записи — сверка отменена: %s' % rc.get('suspect'))
ok(not r1.get('suspect') and not r2.get('suspect'), 'на честных данных предохранитель молчит')


# ---------- 3) «Монтажный план» на сверенных словах (без «Запинок внутри слова» и без карты тишины) ----------
RUN = r"""
const fs = require('fs'), zlib = require('zlib');
const [codeFile, dataFile, wordsFile, flagsJson] = process.argv.slice(2);
const D = JSON.parse(zlib.gunzipSync(fs.readFileSync(dataFile)).toString('utf8'));
const words = JSON.parse(fs.readFileSync(wordsFile, 'utf8'));
const fl = JSON.parse(flagsJson || '{}'); const au = { screen_share: 0.08 }; if (fl.__sil) { au.silences = fl.__sil; delete fl.__sil; }
const dir = Object.assign({ id: 'news', name: 'Без сказок' }, fl);
const nodes = { 'Загрузить эпизод': [{ json: { id: 'replay', direction_id: 'news', script: D.script } }],
  'Расшифровка готова': [{ json: { words } }], 'Звук для расшифровки': [{ json: au }], 'Направления': [{ json: dir }] };
const $ = (n) => ({ first: () => nodes[n][0], all: () => nodes[n] });
const ins = D.script.inserts.map(i => ({ json: { marker: String(i.marker), kind: i.kind, path: '/x/ins_' + i.marker, status: 'ok', note: '', spec: {} } }));
const out = new Function('$', '$input', 'Buffer', fs.readFileSync(codeFile, 'utf8'))($, { all: () => ins }, Buffer)[0].json;
process.stdout.write(JSON.stringify({ keep: out.edl.keep, retakes: out.stats.retakes, repeats: out.stats.repeats }));
"""


def plan(ws, flags):
    tmp = tempfile.mkdtemp(prefix='la_plan_')
    try:
        js, wf = os.path.join(tmp, 'run.js'), os.path.join(tmp, 'w.json')
        with open(js, 'w', encoding='utf-8') as f:
            f.write(RUN)
        with open(wf, 'w', encoding='utf-8') as f:
            json.dump([{'text': w['text'], 'start': w['start'], 'end': w['end']} for w in ws], f, ensure_ascii=False)
        p = subprocess.run(['node', js, K5, DATA, wf, json.dumps(flags)], capture_output=True, text=True, timeout=120)
        if p.returncode != 0:
            raise RuntimeError(p.stderr[-800:])
        return json.loads(p.stdout)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def kept(o, a, b):
    return any(r['in_ms'] < b and r['out_ms'] > a for r in o['keep'])


if not shutil.which('node'):
    print('    (нет node — прогон «Монтажного плана» пропущен)')
else:
    OFF = {'fx_hidden_pauses': 'FALSE'}
    ON = {'fx_hidden_pauses': 'TRUE', '__sil': SIL}   # как у новостей: «Запинки внутри слова» включены, карта тишины есть
    before = plan(A2, OFF)   # как было до 14.12: слова AssemblyAI
    after = plan(o2, OFF)    # сверенные слова — без эвристик по тишине
    ok(kept(before, pA[0] + 50, pA[1] - 300), '(А) до: первый заход «Днепр…» остаётся (как 14.12)')
    ok(not kept(after, pA[0] + 50, pA[1] - 300) and kept(after, pA[1] + 50, pA[1] + 600),
       '(А) после: первый заход и пауза вырезаны, второй заход остался — по словам, без карты тишины')
    ok(kept(before, pB[0] + 50, pB[1] - 300), '(Б) до: первое «главное» и тишина остаются')
    ok(not kept(after, pB[0] + d3 + 400, pB[1] - 300), '(Б) после: тишина между «главное … главное» вырезана')
    ok(kept(before, pV[0], pV[1]), '(В) до: пауза 2,5 с внутри слова остаётся')
    ok(not kept(after, pV[0], pV[1]), '(В) после: пауза вырезана')
    ok(not kept(after, pG[0] + 50, pG[1] - 300) and kept(after, pG[1] + 50, pG[1] + 600), '(Г) брошенный заход вырезан, настоящий остался')
    on = plan(o2, ON)
    ok(not kept(on, pA[0] + 50, pA[1] - 300) and kept(on, pA[1] + 50, pA[1] + 600), '(А) как у новостей: первый заход вырезан, второй остался')
    ok(not kept(on, pB[0] + 50, pB[1] - 300) and kept(on, pB[1] + 20, pB[1] + 200), '(Б) как у новостей: первое «главное» и тишина вырезаны, второе осталось')
    ok(not kept(on, pV[0], pV[1]) and not kept(on, pG[0] + 50, pG[1] - 300), '(В, Г) как у новостей: пауза и брошенный заход вырезаны')
    # остальное не пострадало: всё, что звучало и оставалось раньше (начало каждого слова), остаётся и теперь
    spots = [(pA[0] - 3000, pA[1] + 3000), (pB[0] - 3000, pB[1] + 3000), (pV[0] - 3000, pV[1] + 3000), (pG[0] - 3000, pG[1] + 3000)]
    lost = [w['text'] for w in A2 if all(w['end'] < a or w['start'] > b for a, b in spots)
            and kept(before, w['start'] + 20, w['start'] + 120) and not kept(after, w['start'] + 20, w['start'] + 120)]
    ok(len(lost) <= 3, 'вне подделанных мест слова не пропали: %d %s' % (len(lost), ' '.join(lost[:8])))
    cut_b = sum(r['out_ms'] - r['in_ms'] for r in before['keep'])
    cut_a = sum(r['out_ms'] - r['in_ms'] for r in after['keep'])
    print('    ролик: было %.1f с, стало %.1f с (паузы, спрятанные в растянутых словах, теперь видны и режутся)' % (cut_b / 1000.0, cut_a / 1000.0))
    base_on = plan(A2, ON)
    lost2 = [w['text'] for w in A2 if all(w['end'] < a or w['start'] > b for a, b in spots)
             and kept(base_on, w['start'] + 20, w['start'] + 120) and not kept(on, w['start'] + 20, w['start'] + 120)]
    ok(len(lost2) <= 3, 'как у новостей: вне подделанных мест слова не пропали: %d %s' % (len(lost2), ' '.join(lost2[:8])))

print('ИТОГ:', 'ошибок нет' if not bad else 'ошибок: %d' % bad)
sys.exit(1 if bad else 0)
