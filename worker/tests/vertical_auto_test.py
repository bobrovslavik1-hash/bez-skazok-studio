"""Короткие новости, шаг 7 (19.12, задача 68): ядро КН3 на сервере монтажа — паузы и дубли, вставки из длинных, монтажный план.
На настоящем сценарии коротких 18.12 (data/kn_short_1812.json — КН1 из сценария длинных 18.12) и «записи» из слов сценария
(150 слов/мин, паузы на точках, мнение своими словами после каждого сюжета, один дубль, одна длинная пауза) ждём:
- edit_keep: дубль найден и вырезан (остаётся последняя попытка), пауза 2,5 с сжата, слова ролика идут подряд без наложений;
- inserts_from_long: цитаты и цифры — новые карточки 9:16, видео и фото — файлы длинных, вставка, которая у длинных не
  получилась, — в fails (на её месте ведущий);
- auto_plan: план проходит check_plan (чужое видео ≤ 9 с подряд, «голос» ≤ 9 с, лицо ≥ 50 %), сюжетов 5 с заголовками,
  мнение — крупным планом, вставки по меткам стоят во время своей фразы, субтитры с регистром и знаками сценария;
- FULL=1 — ролик целиком (≈ 2:50, проверка длины и 30 к/с).
Запуск: python3 worker/tests/vertical_auto_test.py"""
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
import vertical as v  # noqa: E402

fails = 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)) if extra else ''))
    fails += 0 if cond else 1


tmp = os.environ.get('MC_TMP') or tempfile.mkdtemp(prefix='vta_')
os.makedirs(tmp, exist_ok=True)
S = json.load(open(os.path.join(HERE, 'data', 'kn_short_1812.json'), encoding='utf-8'))

# ---------- «запись»: слова сценария + мнение своими словами + дубль + длинная пауза ----------
OPINION = 'по-моему это значит одно война идёт по своим правилам и никто не собирается уступать так что ждём продолжения'.split()
words, t = [], 0.6
retake_at = None
for si, seg in enumerate(S['segments']):
    toks = [x for x in v.re.sub(r'\[\d+\]', ' ', seg['text']).split() if v.wnorm(x)]
    if si == 2:   # сюжет 2: сбился на первых шести словах и начал фразу заново
        for w in toks[:6]:
            words.append([t, t + 0.32, w])
            t += 0.4
        words.append([t, t + 0.25, 'э'])
        t += 1.1
        retake_at = len(words)
    for w in toks:
        words.append([round(t, 3), round(t + 0.32, 3), w])
        t += 0.4 + (0.45 if v.re.search(r'[.!?…]["»]?$', w) else 0)
    if seg.get('rubric') not in ('hook', 'outro'):
        t += 0.5
        for w in OPINION:
            words.append([round(t, 3), round(t + 0.3, 3), w])
            t += 0.38
        t += 0.6
    if si == 3:
        t += 2.5   # длинная пауза между сюжетами
raw_s = t
ed = v.edit_keep(words, pause_cut=0.6, pause_keep=0.12)
check(ed['retakes'] >= 1, 'дубль найден', ed['retakes'])
spoken = ' '.join(w[2] for w in ed['words'])
first6 = ' '.join(w[2] for w in words[retake_at:retake_at + 6])
check(spoken.count(first6) == 1, 'от дубля осталась одна (последняя) попытка', first6)
check(' э ' not in ' ' + spoken + ' ', '«э» между попытками вырезано')
check(ed['cut_s'] >= 2.5 + 1.1, 'вырезано: дубль и паузы', (ed['cut_s'], round(raw_s, 1)))
check(all(ed['words'][i][0] >= ed['words'][i - 1][0] - 1e-6 for i in range(1, len(ed['words']))), 'слова ролика по порядку')
check(abs(ed['total'] - (ed['words'][-1][1] + 0.35)) < 0.2, 'длина ролика = конец последнего слова + хвост', (ed['total'], ed['words'][-1][1]))
gaps = [ed['words'][i][0] - ed['words'][i - 1][1] for i in range(1, len(ed['words']))]
check(max(gaps) <= 0.6 + 1e-3, 'длинные паузы сжаты (≤ 0,6 с)', round(max(gaps), 3))

# ---------- вставки из длинных ----------
a = v.sample_assets(os.path.join(tmp, 'src'), seconds=4.0)
rows = []
for ins in S['inserts']:
    mk, kind = str(ins['marker']), ins['kind']
    if kind == 'source_media':
        rows.append({'marker': mk, 'kind': kind, 'path': a['video'] if int(mk) % 2 == 0 or mk == '35' else a['photo'], 'status': 'ok'})
    elif kind == 'map':
        rows.append({'marker': mk, 'kind': kind, 'path': a['photo'], 'status': 'ok'})
rows = [r for r in rows if r['marker'] != '27'] + [{'marker': '27', 'kind': 'source_media', 'path': '', 'status': 'error', 'note': 'видео не скачалось'}]
ins_map, ins_fails = v.inserts_from_long(S, rows, os.path.join(tmp, 'ins'), None)
cards = [k for k, x in ins_map.items() if x['kind'] == 'card']
check(sorted(cards, key=int) == ['3', '9', '22', '28', '36'], 'цитаты, цифры и выноски — карточки 9:16', cards)
check(all(os.path.exists(ins_map[k]['path']) for k in cards), 'файлы карточек есть')
check([f['marker'] for f in ins_fails] == ['27'] and 'не скачалось' in ins_fails[0]['why'], 'неудачная вставка длинных — в fails с причиной', ins_fails)
check(ins_map['8']['kind'] == 'video' and ins_map['8']['source'] and not ins_map['8'].get('own'), 'видео длинных — чужое видео с источником')
check(ins_map['12']['kind'] == 'image' and not ins_map['12']['source'], 'карта длинных — своя картинка, без «Источник»')

# ---------- монтажный план ----------
P = v.default_preset()
plan = v.auto_plan(S, ed['words'], ins_map, ed['total'], P)
c = plan['check']
check(c['ok'], 'план проходит правила кадра', c['errors'])
check(c['stats']['host_share'] >= 0.5, 'лицо ведущего ≥ 50 %', c['stats']['host_share'])
check(plan['aligned'] >= 0.9, 'сценарий совпал с речью', plan['aligned'])
check(len(plan['stories']) == 5 and all(s_['title'] for s_ in plan['stories']), '5 сюжетов с заголовками', [s_['title'] for s_ in plan['stories']])
segs = plan['segments']
check(abs(segs[0]['t0']) < 1e-6 and abs(segs[-1]['t1'] - ed['total']) < 1e-3, 'план от 0 до конца ролика')
check(all(abs(segs[i]['t0'] - segs[i - 1]['t1']) < 1e-6 for i in range(1, len(segs))), 'сегменты подряд без дыр')
used = plan['used']
check('27' not in used and len(used) >= 9, 'вставки по меткам стоят (кроме неудавшейся)', used)
# мнение — крупно: середина каждого мнения (после текста сюжета) приходится на close или host
op_ok = 0
for st in plan['stories']:
    sp = [w for w in ed['words'] if w[2] in ('правилам', 'уступать') and w[0] > st['t0']][:2]
    if sp:
        tt = sp[0][0]
        lay = next(x['layout'] for x in segs if x['t0'] <= tt < x['t1'])
        op_ok += lay in ('close', 'host')
check(op_ok >= 4, 'мнение — на ведущем (крупно / обычно)', op_ok)
check(any(x['layout'] == 'close' for x in segs), 'крупный план есть')
# вставка — во время своей фразы: цитата Аксёнова [3] — на словах цитаты
w_q = next(w for w in plan['words'] if v.wnorm(w[2]) == 'приостановлено')
seg_q = next(x for x in segs if x['t0'] <= w_q[0] < x['t1'])
check((seg_q.get('insert') or {}).get('path') == ins_map['3']['path'], 'цитата [3] на экране, пока звучит цитата', seg_q)
check(any(w[2] == 'Аксёнов:' or w[2].startswith('Аксёнов') for w in plan['words']), 'субтитры с регистром и знаками сценария')
# 28.12: запинка перед словом — не слово субтитров, слово появляется с её начала; план кадров тот же
W2 = [list(w) for w in ed['words']]
k = next(i for i, w in enumerate(W2) if v.wnorm(w[2]) == 'приостановлено')
W2.insert(k, [W2[k][0] - 0.06, W2[k][0] - 0.02, 'П'])
p2 = v.auto_plan(S, W2, ins_map, ed['total'], P)
w2 = next(w for w in p2['words'] if v.wnorm(w[2]) == 'приостановлено')
check(p2.get('stutters') == 1 and len(p2['words']) == len(plan['words']) and abs(w2[0] - W2[k][0]) < 0.002 and 'stutters' not in plan, 'запинка «П приостановлено» — не в субтитрах', (p2.get('stutters'), w2))
check([(x['t0'], x['t1'], x['layout']) for x in p2['segments']] == [(x['t0'], x['t1'], x['layout']) for x in segs], 'план кадров от запинки не изменился')
fv = 0.0
for x in segs:
    i_ = x.get('insert') or {}
    fv = fv + (x['t1'] - x['t0']) if i_.get('kind') == 'video' and not i_.get('own') else 0.0
    check(fv <= 9.05, f'чужое видео подряд ≤ 9 с ({x["t0"]:.1f})') if fv > 9.05 else None
print('план:', json.dumps(c['stats'], ensure_ascii=False), '; предупреждений', len(c['warnings']))
for w_ in c['warnings'][:6]:
    print('   ', w_)

if os.environ.get('FULL') == '1':
    host = os.path.join(tmp, 'host_long.mkv')
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-loop', '1', '-framerate', '30', '-t', '%.2f' % (raw_s + 1), '-i', a['host_png'],
                    '-f', 'lavfi', '-t', '%.2f' % (raw_s + 1), '-i', 'sine=f=200:r=48000,volume=0.3', '-c:v', 'libx264', '-preset', 'ultrafast',
                    '-pix_fmt', 'yuv420p', '-c:a', 'pcm_s16le', '-shortest', host], check=True)
    plan.update({'keep': ed['keep'], 'prepared': {'proxy': host, 'face': a['face']}, 'host': host, 'face': a['face']})
    t0 = time.time()
    r = v.render(plan, os.path.join(tmp, 'work'), os.path.join(tmp, 'short.mp4'))
    check(abs(r['duration'] - ed['total']) < 0.1, 'ролик целиком: длина как у плана', (r['duration'], ed['total']))
    print(f'ролик {r["duration"]:.1f} с собран за {time.time() - t0:.0f} с, len_ok={r["len_ok"]}')

print('ИТОГ:', 'всё хорошо' if not fails else f'ошибок: {fails}')
sys.exit(1 if fails else 0)
