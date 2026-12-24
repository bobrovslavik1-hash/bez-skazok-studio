"""Короткие новости (24.12, задача 83): рабочие фразы до первой строки сценария и после концовки в ролик не попадают, слова зрителю — остаются.
Слова и ритм — из настоящей записи 10.12 (как у стенда vertical_stand.py), без сборки видео.
Запуск: python3 worker/tests/vertical_chat_test.py"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..'))
import vertical as v  # noqa: E402
import vertical_stand as S  # noqa: E402

fails = 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)) if extra else ''))
    fails += 0 if cond else 1


W, SC = S.base()
A0, Z0 = ' '.join(w[2] for w in W[:4]), ' '.join(w[2] for w in W[-4:])
OUT = len([x for x in v.re.sub(r'\[\d+\]', ' ', SC['segments'][-1]['text']).split()])


def before(words, text, gap):
    t, out = 400, []
    for x in text.split():
        out.append([t, t + 260, x])
        t += 340
    sh = t + gap - words[0][0]
    return out + [[w[0] + sh, w[1] + sh, w[2]] for w in words]


def go(words):
    """То же, что auto до сборки: слова ролика и что убрано."""
    raw = v.aai_words([{'start': w[0], 'end': w[1], 'text': w[2]} for w in words])
    kept, chat, lt = v.drop_chat(SC, raw)
    ed = v.edit_plan(kept, SC, **lt)
    return ' '.join(w[2] for w in ed['words']), chat, ed, raw


for name, words, side in (('«раз, два, проверка, камера пишет, поехали» до крючка', before(W, 'раз два проверка камера пишет поехали', 1500), 'start'),
                          ('«так, поехали» почти без паузы', before(W, 'так поехали', 250), 'start'),
                          ('«так, всё, стоп, выключай камеру» после концовки', S.after_end(W), 'end')):
    said, chat, ed, raw = go(words)
    check(said.startswith(A0) and said.endswith(Z0) and side in chat, name + ' — убрано', chat)
    k = ed['keep'][0][0] if side == 'start' else ed['keep'][-1][1]
    near = raw[len(chat[side].split()) - 1][1] if side == 'start' else raw[-len(chat[side].split())][0]
    check(k >= near if side == 'start' else k <= near, '   и на склейке его не слышно', (round(k, 2), round(near, 2)))
for name, words, want in (('прощание после паузы', S.after_end(W, 'всем спасибо увидимся завтра пока', 900), 'увидимся завтра пока'),
                          ('«пишите в комментариях» после паузы', S.after_end(W, 'пишите в комментариях что вы об этом думаете', 1200), 'об этом думаете'),
                          ('своя концовка без паузы', S.after_end(W, 'пишите в комментариях что думаете', 180), 'что думаете'),
                          ('концовку не прочитал, закончил мнением', S.after_end(W[:-OUT], 'я думаю это плохая история так всё нормально не бывает', 900), 'нормально не бывает'),
                          ('мнение вместо концовки со словом «стоп»', S.after_end(W[:-OUT], 'всё стоп дальше только переговоры', 900), 'только переговоры')):
    said, chat, _, _ = go(words)
    check(said.endswith(want) and not chat, name + ' — остаётся', said[-60:])
said, chat, _, _ = go(before(W, 'всем привет это без сказок', 900))
check(said.startswith('всем привет') and not chat, 'приветствие до крючка — остаётся', said[:50])
last = W[-OUT:]
sh = W[-1][1] + 1500 - last[0][0]
said, chat, ed, _ = go(S.after_end(W + [[w[0] + sh, w[1] + sh, w[2]] for w in last], 'всё стоп'))
check(said.count(Z0) == 1 and said.endswith(Z0) and chat.get('end') == 'всё стоп', 'концовку повторил и сказал «стоп» — одна концовка', chat)
raw = v.aai_words([{'start': w[0], 'end': w[1], 'text': w[2]} for w in W])
check(v.drop_chat(SC, raw) == (raw, {}, {}), 'обычная запись — ничего не меняется')
check(v.drop_chat(SC, v.aai_words([{'start': w[0], 'end': w[1], 'text': w[2]} for w in S.own_words(W)]))[1] == {}, 'сказал своими словами — не режем')
got = {}
real, v.render = v.render, lambda plan, work, out, vf_pre='', progress=None: got.update(plan=plan) or {'ok': True}
work = os.path.join(S.TMP, 'chat')
os.makedirs(work, exist_ok=True)
r = v.auto({'prepared': {'proxy': 'нет', 'face': None}, 'words': [{'start': w[0], 'end': w[1], 'text': w[2]} for w in S.after_end(before(W, 'раз два поехали', 900))],
            'script': json.loads(json.dumps(SC)), 'long_inserts': [], 'direction': {}}, work, 'x.mp4')
v.render = real
check(r['chat'] == {'start': 'раз два поехали', 'end': 'так всё стоп выключай камеру вроде нормально'} and got['plan']['check']['ok'], 'auto: убрано с обоих краёв, план проходит, в итоге видно что', r['chat'])
print('ИТОГ:', 'всё хорошо' if not fails else f'ошибок: {fails}')
sys.exit(1 if fails else 0)
