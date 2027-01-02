"""«Автоматизация» (02.01.2027, задача 102; worker/avto/): ролик с одного или двух телефонов + вставки по теме.
Правила: метки сценария, вставки по словам, доля вставок, перескоки без дыр, первый и последний кадр — в камеру. Файлы папки: два телефона одной
съёмки, клип без голоса. Каждая вставка базы и каждого сценария рисуется в 9:16 и 16:9 и никуда не вылезает. Настоящая сборка: два телефона вертикально
по сценарию и один горизонтально своими словами — размер, длина, звук, надписи, субтитры, вставки на своих словах.
Запуск: CHROME=… python3 worker/tests/avto_test.py (Chromium от playwright; MC_TMP — папка)."""
import io
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path[:0] = [os.path.join(HERE, '..'), HERE]
import numpy as np  # noqa: E402
import talker  # noqa: E402
import vertical as V  # noqa: E402
from avto import montage as M, shoot  # noqa: E402
from PIL import Image  # noqa: E402

TMP = os.environ.get('MC_TMP') or '/tmp/avto_test'
os.makedirs(TMP, exist_ok=True)
fails = 0


def check(cond, msg, extra=None):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + ('  ' + str(extra)[:700] if extra is not None and not cond else ''), flush=True)
    fails += 0 if cond else 1


def data(n):
    with open(os.path.join(ROOT, 'studio', 'app', 'avto_data', n + '.json'), encoding='utf-8') as f:
        return json.load(f)


B, T = data('base')['items'], data('topics')['items']
say = lambda s, t0=.5, d=.3, gap=.06: [[round(t0 + i * (d + gap), 3), round(t0 + i * (d + gap) + d, 3), w] for i, w in enumerate(s.split())]  # noqa: E731

# ---------- метки, слова, бренды ----------
sc, at = M.marks({'segments': [{'heading': '', 'text': 'Раз два. [1] Вот моя кнопка ((показать)) здесь. [/1] Дальше [2]ещё три[/2] слова.'}], 'inserts': []})
check(sc['segments'][0]['text'] == 'Раз два. Вот моя кнопка здесь. Дальше ещё три слова.' and at == {'1': [2, 5], '2': [7, 8]}, 'метки и пометки в речь не попадают, место вставки — точное', (sc, at))
w = M.words_of([{'text': 'Youтubе', 'start': 0, 'end': 400}, {'text': 'Т', 'start': 500, 'end': 560}, {'text': 'ут', 'start': 900, 'end': 1100, 'cont': True}, {'text': 'клод', 'start': 1200, 'end': 1500}], {'клод': 'Claude'})
check([x[2] for x in w] == ['YouTube', 'Тут', 'Claude'], 'бренды — буквами бренда, разорванное слово — одно, поправки Студии применяются', w)
check([M.brand(x) for x in ('Yтуbe', 'Yoтуbe', 'Youтубе', 'Телеgram', 'facebook', 'Инстаgram', 'монтаж', 'Кот')] == ['YouTube', 'YouTube', 'YouTube', 'Telegram', 'Facebook', 'Instagram', None, None], 'смешанные буквы распознавателя — снова названия, русские слова не тронуты', [M.brand(x) for x in ('Yтуbe', 'Yoтуbe', 'Youтубе', 'Телеgram', 'facebook', 'Инстаgram', 'монтаж', 'Кот')])
check(M.find(say('Нажал кнопку опубликовать'), 'кнопк опубликов') == (1, 2) and M.find(say('раз два'), 'три') is None, 'слова находятся в любом падеже')

# ---------- вставки по словам ----------
base = M.load_base(B)
txt = say('Сегодня покажу. Сначала кладу файл в папку и всё. Потом жму одну кнопку и ролик уходит. ' + 'Просто слова без смысла и дела. ' * 3 + 'А сколько это стоит в месяц покажу на экране сейчас. ' + 'И ещё немного обычных слов тут. ' * 3 + 'Тебе такое надо?')
ins = M.from_base(base, txt, [], [{'name': 'обычных.mov', 'path': '/x.mov'}])
check(len(ins) >= 2 and all(b['a'] - a['b'] >= 1.6 for a, b in zip(ins, ins[1:])) and any(x['id'] == 'clip:обычных' for x in ins), 'база: вставки на своих словах, между ними — лицо; свой клип — на слове из имени файла', [(x['id'], x['a'], x['b'], x['why']) for x in ins])
pl, bad = M.from_plan([{'from': 'кладу файл', 'to': 'папку', 'base': 'fayl-v-papku'}, {'from': 'такого не говорил', 'base': 'kod'}], txt, base)
check(len(pl) == 1 and abs(pl[0]['a'] - (M.find(txt, 'кладу')[0] * .36 + .5 - .06)) < .01 and bad[0]['why'].startswith('нет слов'), 'план Claude: на словах, которых не было, вставки нет', (pl, bad))
total = txt[-1][1] + .3
st, notes = M.settle(ins * 1 + [dict(ins[0], a=total - 3, b=total)], total, 2.8, total - 2.5, .58)
check(all(2.8 <= x['a'] and x['b'] <= total - 2.5 + 1e-6 for x in st) and sum(x['b'] - x['a'] for x in st) <= .58 * total, 'первые секунды и последние слова — лицом, вставок не больше 58 %', [(x['a'], x['b']) for x in st])
big, n2 = M.settle([dict(ins[0], a=3 + i * 5, b=7.8 + i * 5, why='план', pr=i) for i in range(9)], 50, 2.8, 47, .58)
check(sum(x['b'] - x['a'] for x in big) <= .58 * 50 and n2, 'вставок слишком много — лишние уходят, об этом сказано', n2)
st = [dict(x, path='/x.mp4') for x in st]
for cam2 in (None, {'cover': (0.0, 99.0), 'back': lambda t: t}):
    segs = M.shots(total, txt, [6.0, 14.2], st, cam2, 2.8, total - 2.5, True, False)
    host = [s for s in segs if not s.get('insert')]
    same = [(a, b) for a, b in zip(segs, segs[1:]) if not a.get('insert') and not b.get('insert') and (a['layout'], a['cam']) == (b['layout'], b['cam'])]
    check(segs[0]['t0'] == 0 and abs(segs[-1]['t1'] - total) < 1e-6 and all(abs(a['t1'] - b['t0']) < 1e-6 for a, b in zip(segs, segs[1:])) and not same and segs[0]['cam'] == segs[-1]['cam'] == 1
          and max(s['t1'] - s['t0'] for s in host) <= 7.5 and (any(s['cam'] == 2 for s in host) == bool(cam2)), 'перескоки (%s): без дыр, соседние планы разные, начало и конец — в камеру' % ('два телефона' if cam2 else 'один телефон'), [(round(s['t0'], 2), round(s['t1'], 2), s['layout'], s.get('cam')) for s in segs])
check(M.srt([{'t0': 1.5, 't1': 62.25, 'words': [[0, 1, 'Раз'], [1, 2, 'два']], 'lines': [[0], [1]]}]) == '1\n00:00:01,500 --> 00:01:02,250\nРаз\nдва\n', 'субтитры для YouTube — в правильном виде')

# ---------- все вставки рисуются ----------
run = M.runner()
SPECS = [(x['id'], x['scene'], x['d'], x.get('s') or 3.5) for x in B] + [(t['id'] + '/' + str(i['marker']), i['scene'], i['d'], 4.0) for t in T for i in t['inserts'] if i.get('scene')]


async def stills(br):
    out = []
    seen = set()
    for wide in (False, True):
        for n, k, d, s in SPECS:
            if wide and k != 'ekran' and (k, wide) in seen:      # горизонтально — каждый вид по разу и все экраны: иначе на машинах GitHub это четверть часа
                continue
            seen.add((k, wide))
            for q in ((.97,) if k != 'ekran' or wide else (.5, .97)):
                got = []
                try:
                    r = await shoot.frames(br, {'scene': k, 'd': M.screens(d, wide), 's': s, 'w': 1920 if wide else 1080, 'h': 1080 if wide else 1920}, got.append, still=s * q)
                    if r['warn']:
                        out.append((n, wide, q, r['warn']))
                    a = np.asarray(Image.open(io.BytesIO(got[0])).convert('L'), dtype=float)
                    if a.std() < 4:
                        out.append((n, wide, q, 'пустой кадр'))
                except Exception as e:  # noqa
                    out.append((n, wide, q, str(e)[:200]))
    return out
bad = run(stills)
check(not bad and len(SPECS) > 30, 'все вставки базы и сценариев рисуются вертикально и горизонтально, текст не вылезает (%d)' % len(SPECS), bad)
x = next(x for x in B if x['id'] == 'odna-knopka')
r = run(lambda br: shoot.scene(br, {'scene': x['scene'], 'd': x['d'], 's': 3.0, 'w': 1080, 'h': 1920, 'b': [.6, 1.2]}, os.path.join(TMP, 'one.mp4')))
p = V.probe(r['path'])
lv = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-i', r['path'], '-af', 'volumedetect', '-f', 'null', '-'], capture_output=True, text=True).stderr
check((p['w'], p['h']) == (1080, 1920) and abs(p['duration'] - 3.0) < .1 and float(re.search(r'max_volume: (-?[\d.]+)', lv).group(1)) > -40, 'вставка снимается в ролик со звуком', p)

# ---------- файлы из папки ----------
# нарисованную голову поиск лиц не узнаёт — говорим, где она: в ролике лицо есть, вставкам и надписям есть что обходить
V.detect_face = V.wide().detect_face = lambda path, *a, **k: {'cx': .5, 'ey': .4, 'fh': .22, 'fw': .3}
SECS = 24
talker.start(TMP, SECS)
f = lambda n: os.path.join(TMP, n)  # noqa: E731
talker.talk(f('v1.mp4'), 540, 960)
talker.mux(f('v1.mp4'), f('IMG_1.mp4'))
# второй телефон: включили на 1,3 с позже, стоит ближе, картинка холоднее, голос тише и с шумом
talker.ff('-ss', '1.3', '-t', '22', '-i', f('IMG_1.mp4'), '-f', 'lavfi', '-i', 'anoisesrc=a=0.004:r=48000:d=22', '-filter_complex', '[0:v]crop=432:768:54:60,scale=540:960,colorbalance=bm=.15[v];[0:a]volume=.5[a];[a][1:a]amix=2:normalize=0[o]',
          '-map', '[v]', '-map', '[o]', '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', f('IMG_2.mp4'))
talker.ff('-f', 'lavfi', '-i', 'testsrc2=s=540x960:r=30:d=4', '-f', 'lavfi', '-i', 'anullsrc=r=48000', '-shortest', '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', f('расходы.mp4'))
takes, clips = M.group([{'id': n, 'name': n, 'path': f(n)} for n in ('расходы.mp4', 'IMG_2.mp4', 'IMG_1.mp4')], log=lambda *a: None)
check(len(takes) == 1 and [x['name'] for x in takes[0]] == ['IMG_1.mp4', 'IMG_2.mp4'] and [c['name'] for c in clips] == ['расходы.mp4'], 'папка разобрана: два телефона — одна съёмка, главный — тот, что застал всю речь; без голоса — клип', (takes, clips))
off = (takes[0][1].get('sync') or {}).get('offset') if takes and len(takes[0]) > 1 else None
check(off is not None and abs(off - 1.3) < .04, 'второй телефон совмещён по звуку', off)

# ---------- слова «речи»: по слогам нарисованного ведущего ----------
env, syl, i = talker.env, [], 0
on = np.flatnonzero(np.diff(np.concatenate([[0], (env > 0).astype(int), [0]])))
syl = [(int(a), int(b)) for a, b in zip(on[::2], on[1::2])]
SEG = ('Я нажимаю всего одну кнопку и готовый ролик сам выходит сразу везде, а я в это время просто пью свой кофе. [1] Вот он, мой ролик на экране, его уже собрал сервер. Жму опубликовать и больше ничего не делаю. [/1] '
       'Дальше я не нужен совсем. Пока всё это идёт, я занимаюсь своими делами и даже не открываю компьютер. [2] Ютуб Фейсбук Инстаграм Тредс и ещё Телеграм, везде свой текст и свои хэштеги. [/2] Кот снова спит рядом. Какой площадки не хватает тебе?')
plain = re.sub(r'\[/?\d\]\s*', '', SEG).split()
words = [{'text': t, 'start': a, 'end': b} for t, (a, b) in zip(plain, syl)]
check(len(words) == len(plain), 'слогов хватает на весь сценарий', (len(syl), len(plain)))
job = {'files': takes[0], 'words': words, 'base': B, 'hook': ['Одна кнопка —', 'пять соцсетей'], 'cta': 'Какой площадки не хватает тебе?',
       'script': {'segments': [{'heading': '', 'text': SEG}], 'inserts': [{'marker': '1', 'base': 'ekran-gotov', 'b': ['ролик', 'опубликовать']}, {'marker': '2', 'base': 'odna-knopka', 'b': [None, 'ютуб', 'фейсбук', 'инстаграм', 'тредс', 'телеграм']}]}}
steps = []
os.makedirs(f('out'), exist_ok=True)
res = M.build(job, f('work'), f('out/final.mp4'), run, lambda p: 1 / 0, step=lambda pct, label: steps.append(pct))
p = V.probe(f('out/final.mp4'))
want = {k: next(w['start'] for w in words if w['text'].startswith(t)) / 1000 for k, t in (('1', 'Вот'), ('2', 'Ютуб'))}
plan = json.load(open(f('work/avto_plan.json'), encoding='utf-8'))


def ready(src):      # секунда записи → секунда ролика
    a = 0
    for s0, s1 in plan['keep']:
        if src < s1:
            return a + max(0, src - s0)
        a += s1 - s0
    return a
check((p['w'], p['h']) == (1080, 1920) and abs(p['duration'] - res['duration']) < .2 and res['format'] == 'vertical' and res['phones'] == 2 and res['cam2_shots'] >= 1, 'ролик 9:16 с двух телефонов собрался, второй ракурс есть', {k: res[k] for k in ('duration', 'format', 'phones', 'cam2_shots', 'notes', 'fails')})
check(not res['fails'] and [x['id'] for x in res['inserts']] == ['ekran-gotov', 'odna-knopka'], 'обе вставки сценария на месте', res['inserts'])
check(all(abs(x['a'] - ready(want[x['marker']]) + .06) < .12 for x in res['inserts']), 'вставки начинаются на своих словах', [(x['a'], ready(want[x['marker']])) for x in res['inserts']])
check(not (res['file_check'] or {}).get('stop') and abs(float((res['audio'] or {}).get('i', (res['audio'] or {}).get('input_i', -14)) or -14) + 14) < 1.5, 'проверка готового файла чистая, громкость −14', (res['file_check'], res['audio']))
check(os.path.getsize(f('out/cover.jpg')) > 5000 and '-->' in open(f('out/subs.srt'), encoding='utf-8').read() and steps == sorted(steps) and steps[-1] >= 97, 'обложка и субтитры лежат рядом, ход растёт', steps)


def frame(path, t):
    r = subprocess.run(['ffmpeg', '-v', 'error', '-ss', '%.2f' % t, '-i', path, '-frames:v', '1', '-f', 'image2pipe', '-c:v', 'mjpeg', '-'], capture_output=True).stdout
    return np.asarray(Image.open(io.BytesIO(r)).convert('RGB'), dtype=float)
bright = lambda a: float((a.min(2) > 235).mean())  # noqa: E731
a0, a1 = frame(f('out/final.mp4'), .8), frame(f('out/final.mp4'), (res['inserts'][0]['b'] + res['inserts'][1]['a']) / 2)
check(bright(a0) > bright(a1) + .02, 'крючок — крупной надписью в первые секунды', (bright(a0), bright(a1)))

# ---------- горизонтально, один телефон, своими словами ----------
talker.talk(f('h1.mp4'), 960, 540, seed=3)
talker.mux(f('h1.mp4'), f('IMG_9.mp4'))
free = 'Сегодня расскажу как я работаю каждый день. Кладу файл в папку на диске и иду пить кофе. Всё остальное делает сервер сам без меня. А сколько это стоит в месяц вот чек. Напиши что делаешь руками ты.'.split()
res = M.build({'files': [{'id': 'h', 'name': 'IMG_9.mp4', 'path': f('IMG_9.mp4')}], 'words': [{'text': t, 'start': a, 'end': b} for t, (a, b) in zip(free, syl)], 'base': B, 'hook': ['Мой рабочий', 'день'], 'cta': 'Что делаешь руками ты?',
               'plan': [{'from': 'кладу файл', 'to': 'на диске', 'base': 'fayl-v-papku'}, {'from': 'этого не было', 'base': 'kod'}]}, f('work9'), f('out/final9.mp4'), run, lambda p: 1 / 0)
p = V.probe(f('out/final9.mp4'))
check((p['w'], p['h']) == (1920, 1080) and res['format'] == 'horizontal' and res['phones'] == 1 and res['by'] == 'speech' and any(x['id'] == 'fayl-v-papku' for x in res['inserts']), 'ролик 16:9 с одного телефона: вставка плана на месте', {k: res[k] for k in ('format', 'inserts', 'notes', 'fails')})
check([x['why'] for x in res['fails']] == ['нет слов «этого не было»'], 'чего не говорил — того на экране нет, причина записана', res['fails'])
run.close()
print('\n' + ('ВСЁ ОК' if not fails else 'ОШИБОК: %d' % fails))
sys.exit(1 if fails else 0)
