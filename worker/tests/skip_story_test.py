"""Пропустил сюжет при записи (25.12, задача 86; fx_skip_story): план на настоящей записи 10.12, из которой вырезаны куски речи. Нужен node.
Проверяем: пропущенный сюжет — без вставок, заставки и шортса, назван в stats.skipped, номера следующих сюжетов — подряд; прочитан наполовину —
вставки непрочитанной части чужие слова не закрывают; прочитано всё или переключатель выключен — план прежний; сюжеты прочитаны в другом порядке —
не считаем пропущенными, рассказан своими словами — тоже; JS = Python; сервер монтажа рисует заставку с новым номером; слово с вырезанным звуком в субтитры не идёт.
    python3 worker/tests/skip_story_test.py"""
import copy
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..')]
import gfx  # noqa: E402
import plan  # noqa: E402
import plan_parity_test as T  # noqa: E402

bad = 0


def ok(c, t, extra=''):
    global bad
    print(('ok   ' if c else 'ОШИБКА  ') + t + ('  ' + str(extra)[:600] if extra and not c else ''))
    bad += 0 if c else 1


WORDS, SCRIPT = T.load(os.path.join(T.ROOT, 'n8n', 'tests', 'data_2026-12-10.json.gz'))
ON, OFF = dict(T.NEWS, fx_skip_story='TRUE', fx_sub_fix='TRUE'), dict(T.NEWS, fx_skip_story='FALSE', fx_sub_fix='TRUE')
CH = [i for i in SCRIPT['inserts'] if i['kind'] == 'chapter']
MARKS = [re.findall(r'\[(\d+)\]', s['text']) for s in SCRIPT['segments']]


def read(words, flags, script=SCRIPT):
    """План обоими способами — должны совпасть; отдаёт план Python."""
    c = T.case(words, script, flags)
    a = plan.build(c['ep'], c['tr'], c['ins'], c['dirs'], c['au'])
    js = T.run_js([c])
    js = js[0][0] if isinstance(js, tuple) else js[0]
    d = plan.diff({k: a[k] for k in ('edl', 'chapters_text', 'stats')}, {k: js['out'][k] for k in ('edl', 'chapters_text', 'stats')}) if 'out' in js else [js]
    ok(not d, 'JS = Python', d[:4])
    return a


def starts():
    """Где в записи начинается каждый сюжет (по выравниванию полной записи)."""
    c = T.case(WORDS, SCRIPT, ON)
    p = plan.Plan(c['ep'], c['tr'], c['ins'], c['dirs'], c['au'])
    p.run()
    return p.seg_first + [len(WORDS)], p.UNREAD


def without(a, b):
    """Запись без слов a…b: сюжет не прочитан, дальше — сразу следующий."""
    d = WORDS[b][0] - WORDS[a][0] if b < len(WORDS) else 0
    return [list(w) for w in WORDS[:a]] + [[w[0] - d, w[1] - d, w[2]] for w in WORDS[b:]]


S, un = starts()
ok(not un and all(x >= 0 for x in S[:-1]) and S == sorted(S), 'всё прочитано — ни один сюжет не назван пропущенным', (un, S))
full_on, full_off = read(WORDS, ON), read(WORDS, OFF)
rest_ = lambda r: {q: v for q, v in r['edl'].items() if q not in ('inserts', 'review')}  # noqa: E731
kept = lambda r: {p['marker'] for p in r['edl']['inserts'] if not p.get('fill')}  # noqa: E731
# 28.12: заставка главы стоит на заголовке и больше не съедает первую вставку темы — с переключателем вставка 45 осталась на своём месте, без него она в мнении
ok(rest_(full_on) == rest_(full_off) and kept(full_on) >= kept(full_off) and full_on['stats']['skipped'] == [] and 'skipped' not in full_off['stats'],
   'прочитано всё — речь, субтитры, переходы и шортсы те же, что без переключателя, вставок не меньше', (kept(full_off) - kept(full_on), [q for q in rest_(full_on) if rest_(full_on)[q] != rest_(full_off).get(q)]))

k = len(SCRIPT['segments']) // 2                       # пропускаем сюжет из середины целиком
cut = without(S[k], S[k + 1])
on, off = read(cut, ON), read(cut, OFF)
mine = lambda r: [p['marker'] for p in r['edl']['inserts'] if re.sub(r'п\d+$', '', p['marker']) in MARKS[k]]  # noqa: E731
ok([x['n'] for x in on['stats']['skipped']] == [k + 1] and on['stats']['skipped'][0]['title'] == SCRIPT['segments'][k]['heading'], 'пропущенный сюжет назван', on['stats']['skipped'])
ok(not mine(on), 'вставок пропущенного сюжета в ролике нет', mine(on))
wrong, tried = {False: 0, True: 0}, []
trio = lambda t: {tuple(x) for w in [[plan.stem(y) for y in plan.norm_n(t)]] for x in zip(w, w[1:], w[2:])}  # noqa: E731
for q in range(1, len(SCRIPT['segments']) - 1):          # каждый сюжет по очереди: сколько его вставок встало поверх чужих слов
    rest = without(S[q], S[q + 1])
    if len(trio(' '.join(w[2] for w in rest)) & trio(plan._MARK.sub(' ', SCRIPT['segments'][q]['text']))) > 3:
        continue                                         # остался первый заход этого сюжета — часть его прочитана
    tried.append(q + 1)
    for f in (OFF, ON):
        c = T.case(rest, SCRIPT, f)
        r = plan.build(c['ep'], c['tr'], c['ins'], c['dirs'], c['au'])
        wrong[f is ON] += sum(re.sub(r'п\d+$', '', p['marker']) in MARKS[q] for p in r['edl']['inserts'])
        if f is ON and [x['n'] for x in r['stats']['skipped']] != [q + 1]:
            ok(False, 'сюжет %d назван пропущенным' % (q + 1), r['stats']['skipped'])
ok(wrong[True] == 0 and wrong[False] > 0 and len(tried) > 4, 'пропустили любой из %d сюжетов: было чужих вставок %d, стало %d' % (len(tried), wrong[False], wrong[True]), tried)
why = {x['marker']: x['why'] for x in on['stats']['inserts_missed']}
ok(all(why.get(m) == 'сюжет не прочитан' for m in MARKS[k]), 'и сказано почему', why)
num = {p['marker']: p.get('redo') for p in on['edl']['inserts'] if p['kind'] == 'chapter'}
no = {str(i['marker']): i['chapter_no'] for i in CH}
ok(all((num[m] or {}).get('chapter_no', no[m]) == no[m] - (1 if no[m] > k + 1 else 0) for m in num) and any(num.values()) and str(CH[k]['marker']) not in num, 'номера сюжетов на заставках — подряд', num)
ok(all(v['label'] and v['kicker'] for v in num.values() if v), 'с названием и подписью — серверу монтажа есть что рисовать')
other = lambda r: {p['marker']: p['kind'] for p in r['edl']['inserts'] if 'п' not in p['marker'] and p['kind'] != 'stinger' and p['marker'] not in MARKS[k]}  # noqa: E731
ok(set(other(off)) - set(other(on)) <= {str(CH[k]['marker'])}, 'вставки остальных сюжетов на месте', set(other(off)) - set(other(on)))

sc = copy.deepcopy(SCRIPT)                              # шортс из мнения пропущенного сюжета не режем из чужих слов
sc['shorts'] = [{'title': 'Ш', 'opinion_of': k + 1}, {'title': 'Ш2', 'start_anchor': ' '.join(plan._MARK.sub('', SCRIPT['segments'][k]['text']).split()[:6]), 'end_anchor': 'x'}]
ok(read(cut, ON, sc)['edl']['shorts'] == [], 'шортса из пропущенного сюжета нет')

half = without(S[k] + (S[k + 1] - S[k]) // 3, S[k + 1])  # прочитал треть сюжета — и дальше следующий
h = read(half, ON)
ok(h['stats']['skipped'] == [] and h['edl']['inserts'], 'прочитан наполовину — сюжет не назван пропущенным')
beg = next(p['at_ms'] for p in h['edl']['inserts'] if p['kind'] == 'chapter' and no.get(p['marker'], 0) == k + 2)
ok(all(p['at_ms'] < beg for p in h['edl']['inserts'] if re.sub(r'п\d+$', '', p['marker']) in MARKS[k]), 'его вставки не заходят в следующий сюжет', [(p['marker'], p['at_ms']) for p in h['edl']['inserts'] if re.sub(r'п\d+$', '', p['marker']) in MARKS[k]] + [beg])

j = k + 1                                                # следующий сюжет прочитан раньше этого
A, B, C = WORDS[S[k]:S[j]], WORDS[S[j]:S[j + 1]], WORDS[S[j + 1]:]
sh = lambda ws, d: [[w[0] + d, w[1] + d, w[2]] for w in ws]  # noqa: E731
swap = [list(w) for w in WORDS[:S[k]]] + sh(B, A[0][0] - B[0][0]) + sh(A, B[-1][1] - B[0][0] + 400) + [list(w) for w in C]
ok(read(swap, ON)['stats']['skipped'] == [], 'сюжеты в другом порядке — не пропущены')

own = [w for w in plan.norm_n(plan._MARK.sub(' ', SCRIPT['segments'][k]['text'])) if len(w) >= 5][::2]      # тот же сюжет — своими словами
random.Random(4).shuffle(own)
t0, talk = WORDS[S[k]][0], []
for q, w in enumerate(own):
    talk += [[t0 + q * 900, t0 + q * 900 + 420, w], [t0 + q * 900 + 450, t0 + q * 900 + 600, ('ну', 'там', 'короче', 'знаете')[q % 4]]]
told = [list(w) for w in WORDS[:S[k]]] + talk + sh(WORDS[S[j]:], talk[-1][1] + 400 - WORDS[S[j]][0])
r = read(told, ON)
ok(r['stats']['skipped'] == [] and not any(p.get('redo') for p in r['edl']['inserts']), 'рассказал своими словами — сюжет не пропущен', r['stats']['skipped'])
beg = next(p['at_ms'] for p in r['edl']['inserts'] if p['kind'] == 'chapter' and no.get(p['marker'], 0) == k + 2)
ok(all(p['at_ms'] < beg for p in r['edl']['inserts'] if re.sub(r'п\d+$', '', p['marker']) in MARKS[k]), 'и его вставки не заходят в чужой', [p['marker'] for p in r['edl']['inserts'] if re.sub(r'п\d+$', '', p['marker']) in MARKS[k]])

for d in (ON, OFF):                                      # субтитры: «настоящее» вырезано ровно по границе — на экране его нет
    c = T.case(WORDS, SCRIPT, d)
    r = plan.build(c['ep'], c['tr'], c['ins'], c['dirs'], c['au'])['edl']
    low = [w for w in r['words'] if w[1] - w[0] <= 10]
    ok(len(low) == 0 or all(any(x[1] - x[0] < 60 and x[2] == w[2] for x in WORDS) for w in low), 'слов без звука в субтитрах нет', low)
page = gfx.chapter({'label': 'Коротко', 'kicker': 'Сюжет', 'chapter_no': 9}, {}, 3.0)
ok('Сюжет 9' in page.replace('&nbsp;', ' ') and 'Коротко' in page, 'заставка рисуется с новым номером')
print('ВСЁ OK' if not bad else 'ОШИБОК: %d' % bad)
sys.exit(1 if bad else 0)
