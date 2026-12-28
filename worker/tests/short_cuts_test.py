"""Короткие новости: дубли и титры по сценарию (22.12, задача 72, «репетиция», Главный план Л1).
Прежнее правило коротких («та же тройка слов в пределах 30 слов — дубль») на записях 15–21.12 выбрасывало живой текст: то, что повторяется
в самом сценарии («3 млрд евро … ещё 3 млрд евро»), теряло всё между повторами. Ждём:
- повтор из самого сценария не вырезается, настоящий дубль и обрыв — вырезаются (vertical.edit_plan = plan.py, как у длинных);
- титры: имена и формы слов — как в сценарии, числа — только те же, «не» не появляется и не пропадает;
- вставка, чьей фразы нет в записи, — в списке «не встали» с причиной;
- запись не по сценарию — прежнее правило (запасной ход) и пометка почему;
- репетиция (rehearse.py): из настоящей записи 10.12 получается «запись» и сценарий коротких, все вставки встают; кадр — как у iPhone.
Запуск: python3 worker/tests/short_cuts_test.py"""
import gzip
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
import rehearse as R  # noqa: E402
import vertical as V  # noqa: E402

fails = 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)) if extra != '' else ''))
    fails += 0 if cond else 1


def speech(text, t=0.5):
    """Слова подряд по 0,4 с; «|» — пауза 1,2 с, после точки — 0,45 с."""
    out = []
    for w in text.split():
        if w == '|':
            t += 1.2
            continue
        out.append([round(t, 3), round(t + 0.32, 3), w])
        t += 0.4 + (0.45 if re.search(r'[.!?…]["»]?$', w) else 0)
    return out


def said(ed):
    return ' '.join(w[2] for w in ed['words'])


S = {'segments': [
    {'heading': 'Крючок', 'rubric': 'hook', 'text': 'Украина получает 3 млрд евро и последние кластеры. [1]'},
    {'heading': 'Брюссель', 'rubric': '', 'text': 'Во время визита Зеленского Еврокомиссия объявила: сегодня мы выплачиваем ещё 3 млрд евро и последние кластеры открыты. [2] '
     'Глава Еврокомиссии Урсула фон дер Ляйен рассказала об этом Kyiv Independent. [3]'},
    {'heading': 'Запорожье', 'rubric': '', 'text': 'Назначенный Москвой глава области Балицкий подтвердил удар по мосту в Торецке. [4] Никто не погиб, 50-летняя женщина ранена. [5]'},
    {'heading': 'Концовка', 'rubric': 'outro', 'text': 'Полный разбор — в длинном выпуске.'}],
    'inserts': [{'marker': str(i), 'kind': 'source_media'} for i in range(1, 6)], 'v': {'layouts': {str(i): 'split' for i in range(1, 6)}}}
READ = ('Украина получает 3 млрд евро и последние кластеры. | Во время визита Зеленского Еврокомиссия объявила: сегодня мы выплачиваем ещё '
        '3 млрд евро и последние кластеры открыты. Глава Еврокомиссии Урсула Фордерляйн рассказала об этом Киев Индепендент. | '
        'Назначенный Москвой глава области э | Назначенный Москвой глава области Балицкий подтвердил удар по мосту в Тарецке. '
        'Никто не погиб, пятидесятилетняя женщина ранена. | Полный разбор в длинном выпуске.')
words = speech(READ)
old = V.edit_keep(words)
check('Зеленского' not in said(old), 'прежнее правило теряло всё между повторами из сценария (пример годный)', old['retakes'])
new = V.edit_plan(words, S)
t = said(new)
check(t.count('3 млрд евро') == 2 and 'Зеленского Еврокомиссия объявила' in t, 'повтор из самого сценария — не дубль')
check(t.count('Назначенный Москвой глава области') == 1 and ' э ' not in ' ' + t + ' ', 'обрыв и новый заход — остался один', t.count('Назначенный'))
check(new['retakes'] == 1 and new['by'] == 'script', 'дублей посчитано столько, сколько было', new['retakes'])
check(all(new['words'][i][0] >= new['words'][i - 1][0] - 1e-6 for i in range(1, len(new['words']))) and new['words'][-1][1] <= new['total'], 'слова ролика по порядку, внутри ролика')
check(max(new['words'][i][0] - new['words'][i - 1][1] for i in range(1, len(new['words']))) <= 0.6, 'паузы сжаты')

ins = {str(i): {'path': '/x/%d.jpg' % i, 'kind': 'image'} for i in range(1, 6)}
plan = V.auto_plan(S, new['words'], ins, new['total'])
cap = ' '.join(w[2] for w in plan['words'])
check('Kyiv Independent' in cap and 'Торецке.' in cap and '50-летняя' in cap, 'титры — имена и слова как в сценарии', cap[-160:])
check(plan['used'] == ['1', '2', '3', '4', '5'] and not plan['missed'], 'все вставки встали', plan['used'])
check(V._caption('погиб,', 'погибла,') == 'погиб,' and V._caption('не', 'ни') == 'ни' and V._caption('27', '2027') == '2027' and V._caption('Львов', 'Харьков') == 'Харьков',
      'титры: другое слово, другое число и «не/ни» из сценария не подставляются')

short = [w for w in new['words'] if w[0] < next(x[0] for x in new['words'] if x[2] == 'Назначенный')]
p2 = V.auto_plan(S, [list(w) for w in short], ins)
check(sorted(x['marker'] for x in p2['missed']) == ['4', '5'] and all(x['why'] for x in p2['missed']), 'непрочитанный сюжет — вставки в «не встали» с причиной', p2['missed'])

# ---------- 28.12: концовку не прочитал, говорил от себя, заголовки прочитал вслух ----------
SS = {'segments': [
    {'rubric': 'hook', 'heading': 'Крючок', 'text': 'Мост закрыли на целый год — и это только начало. [1]'},
    {'rubric': '', 'heading': 'Мост: ремонт на год', 'text': 'Начнём с реки. [2] Городской совет закрыл старый мост через реку до следующей зимы. Объезд идёт через плотину. [3]'},
    {'rubric': '', 'heading': 'Кешбэк: город должен 5 млн', 'text': 'И про ваши деньги. Город задолжал жителям 5 миллионов, сообщает совет. [4] Вернуть обещают весной — частями.'},
    {'rubric': 'outro', 'heading': 'Концовка', 'text': 'А вы как считаете: это честный уговор или лотерея? Полный разбор — в длинном выпуске.'}], 'inserts': []}
SAID = ('Мост закрыли на целый год, и это только начало. | Мост. Ремонт на год. Начнем с реки. Городской совет закрыл старый мост через реку до следующей зимы. Объезд идёт через плотину». Плотину. | '
        'Ну вот как так можно, объясните мне. Теперь он говорит, что мы должны просто подождать. | Кэшбэк. Город должен 5 млн. И про ваши деньги. Город задолжал жителям 5 миллионов, сообщает совет. '
        'Вернуть обещают весной, частями. | Теперь он говорит, что мы должны людям, а люди подождут, и так далее, и тому подобное.')
sw, tt = [], 0.5
for w_ in SAID.split():
    if w_ == '|':
        tt += 0.4
        continue
    L_ = 0.1 if w_ == 'плотину».' else 0.36
    sw.append([round(tt, 3), round(tt + L_ - 0.02, 3), w_])
    tt += L_
q = V.auto_plan(SS, [list(w) for w in sw], {str(i): {'path': '/x/%d.jpg' % i, 'kind': 'image'} for i in range(1, 5)}, tt + 0.3)
cap = ' '.join(w[2] for w in q['words'])
check(cap.count('он говорит, что мы должны') == 2 and 'уговор' not in cap and 'Полный' not in cap, 'титры: слова непрочитанной концовки не лезут в свою речь', cap[-150:])
check('на целый год — и это' in cap and 'весной — частями' in cap and 'через плотину. Ну' in cap and 'Начнём' in cap, 'титры: тире из сценария, слово-огрызок не двоится', cap[:260])
at_ = lambda x, k=0: [w[0] for w in sw if w[2] == x][k]  # noqa: E731
check([round(s['t0'], 2) for s in q['stories']] == [round(at_('Мост.'), 2), round(at_('Кэшбэк.'), 2)], 'прочитал заголовок — сюжет (плашка, переход) с него, а не с текста',
      [(s['t0'], s['title']) for s in q['stories']])
check(q['check']['ok'] and not q['missed'] and sum(1 for s in q['segments'] if (s.get('insert') or {}).get('marker') == '3') == 1, 'своя речь после сюжета — ведущий, а не то же фото ещё раз',
      [(s['t0'], s['layout'], (s.get('insert') or {}).get('marker')) for s in q['segments']])
nohead = [w for w in sw if not (at_('Кэшбэк.') - 1e-6 <= w[0] < at_('И') - 1e-6)]
q = V.auto_plan(SS, [list(w) for w in nohead], {}, tt + 0.3)
check(abs(q['stories'][1]['t0'] - at_('И')) < 0.02, 'заголовок не читал — сюжет с первого слова текста, как раньше', q['stories'][1])

# первое слово заголовка расшифровка перепутала: «NYT» — «Ньют», «Фицо» — «Фица» (настоящая запись 28.12) — сюжет всё равно с заголовка
S4 = {'segments': [SS['segments'][0], {'rubric': '', 'heading': 'NYT: два украинских подразделения помогали повстанцам', 'text': 'Газета пишет: военные готовили бойцов на севере страны. [2] Речь про осень позапрошлого года.'},
                   {'rubric': '', 'heading': 'Фицо в Кремле: 5-я встреча с Путиным', 'text': 'Премьер Словакии прилетел в Москву на переговоры. [3] Стороны обсуждали поставки газа и цены на квартал.'}, SS['segments'][3]], 'inserts': []}
w4 = speech('Мост закрыли на целый год, и это только начало. | Ньют. Украинское подразделение помогли повстанцам. Газета пишет: военные готовили бойцов на севере страны. Речь про осень позапрошлого года. '
            'Ну вот как так можно, объясните мне. | Фица в Кремле. Пятая встреча с Путиным. Премьер Словакии прилетел в Москву на переговоры. Стороны обсуждали поставки газа и цены на квартал. Вот и всё, что надо знать.')
q = V.auto_plan(S4, [list(w) for w in w4], {}, w4[-1][1] + 0.3)
at4 = lambda x: next(w[0] for w in w4 if w[2] == x)  # noqa: E731
check([round(s['t0'], 2) for s in q['stories']] == [round(at4('Ньют.'), 2), round(at4('Фица'), 2)], 'первое слово заголовка перепутано расшифровкой — плашка всё равно на нём', [(s['t0'], s['title']) for s in q['stories']])

# ---------- auto(): запасной ход ----------
V.render = lambda plan, work, out, vf='', progress=None: {'duration': 1.0, 'len_ok': False}
tmp = tempfile.mkdtemp(prefix='short_cuts_')
job = {'words': [{'start': int(a * 1000), 'end': int(b * 1000), 'text': w} for a, b, w in words], 'script': S, 'prepared': {'proxy': '/x.mp4'}, 'long_inserts': []}
r = V.auto(dict(job), tmp, os.path.join(tmp, 'o.mp4'))
check(r['cuts_by'] == 'script' and r['cuts_note'] == '' and r['retakes'] == 1, 'монтаж берёт дубли по сценарию', r['cuts_by'])
check({f['marker'] for f in r['insert_fails']} == {'1', '2', '3', '4', '5'}, 'нет файлов вставок — все в «не встали»')
other = {'segments': [{'heading': 'x', 'text': 'Совсем другой текст про погоду, урожай винограда и цены на рынке в Софии. [1]'}], 'inserts': []}
r = V.auto(dict(job, script=other), tmp, os.path.join(tmp, 'o.mp4'))
check(r['cuts_by'] == 'words' and 'мало похожа' in r['cuts_note'], 'запись не по сценарию — прежнее правило, сказано почему', r['cuts_note'])
r = V.auto(dict(job, script={}), tmp, os.path.join(tmp, 'o.mp4'))
check(r['cuts_by'] == 'words' and r['cuts_note'] == '', 'без сценария — прежнее правило')
r = V.auto(dict(job, direction={'fx_script_align': 'FALSE'}), tmp, os.path.join(tmp, 'o.mp4'))
check(r['cuts_by'] == 'words', 'переключатель «Дубли по сценарию» выключен — прежнее правило')

# ---------- репетиция: из настоящей длинной записи ----------
d = json.load(gzip.open(os.path.join(HERE, '..', '..', 'n8n', 'tests', 'data_2026-12-10.json.gz')))
c = R.compose(d['words'], d['script'])
check(3 <= len(c['answer']['stories']) <= 5 and all(y > x for x, y in c['pieces']) and len(c['pieces']) <= 7, 'сюжеты и куски записи выбраны', [len(c['pieces']), c['raw_s']])
sc = {'segments': [{'heading': 'Крючок', 'text': c['answer'].get('hook') or '', 'rubric': 'hook'}]
      + [{'heading': s['heading'], 'text': s['text'], 'rubric': ''} for s in c['answer']['stories']]
      + [{'heading': 'Концовка', 'text': c['answer'].get('outro') or '', 'rubric': 'outro'}], 'inserts': []}
mk = re.findall(r'\[(\d+)\]', ' '.join(s['text'] for s in sc['segments']))
sc['v'] = {'layouts': {m: 'split' for m in mk}}
ed = V.edit_plan([[w[0] / 1000, w[1] / 1000, w[2]] for w in c['words']], sc)
pl = V.auto_plan(sc, ed['words'], {m: {'path': '/x/%s.jpg' % m, 'kind': 'image'} for m in mk}, ed['total'])
check(pl['aligned'] >= 0.93, 'сценарий репетиции совпал с речью', pl['aligned'])
check(len(pl['used']) >= len(set(mk)) - 1, 'вставки репетиции встали', '%d из %d' % (len(pl['used']), len(set(mk))))
check(pl['check']['ok'], 'план проходит правила кадра', pl['check']['errors'])

# 22.12, репетиция на сервере: крючок и первый сюжет — видео из источников подряд, 9,7 с при пределе 9, и монтаж падал («план не прошёл проверку»).
# Любые виды и длины вставок — план обязан пройти правила; раньше падал каждый восьмой
import random  # noqa: E402

bad, short, n = [], 0, 0
al = V.align_words(sc, ed['words'])
real_align, V.align_words = V.align_words, lambda s, w: al
for seed in range(300):
    rnd = random.Random(seed)
    kinds = {m: ('video' if not seed else rnd.choice(('video', 'video', 'video', 'image', 'card'))) for m in mk}
    ii = {m: dict({'path': '/x/%s.mp4' % m, 'kind': k}, **({'duration': 60.0 if not seed else rnd.choice((2.2, 3.1, 4.0, 5.5, 8.0, 40.0))} if k == 'video' else {})) for m, k in kinds.items()}
    sc['v'] = {'layouts': {m: ('card' if kinds[m] == 'card' else rnd.choice(('split', 'split', 'window', 'voice'))) for m in mk}}
    q = V.auto_plan(sc, [list(w) for w in ed['words']], ii, ed['total'])
    n += len(q['used'])
    if [e for e in q['check']['errors'] if 'подряд' in e]:
        bad.append((seed, q['check']['errors'][:2]))
    short += sum(1 for a, b in zip(q['segments'], q['segments'][1:]) if abs(a['t1'] - b['t0']) > 1e-6)
V.align_words = real_align
check(not bad, 'чужое видео подряд не дольше 9 с при любых вставках (300 планов)', bad[:3])
check(not short and n / 300 >= len(set(mk)) - 1.5, 'дыр между кадрами нет, вставки на месте', round(n / 300, 1))
vid = lambda a, b: {'t0': a, 't1': b, 'layout': 'split', 'insert': {'path': '/x.mp4', 'kind': 'video'}}  # noqa: E731
fx = V._break_foreign([vid(0.0, 5.3), vid(5.3, 9.7), vid(9.7, 14.0), vid(14.0, 26.0)], 9.0, 2.0)
run = worst = 0.0
for s_ in fx:
    run = run + s_['t1'] - s_['t0'] if s_.get('insert') else 0.0
    worst = max(worst, run)
check(worst <= 9.05 and fx[0]['t0'] == 0 and fx[-1]['t1'] == 26.0 and all(a['t1'] == b['t0'] and a['t1'] - a['t0'] >= 1.95 for a, b in zip(fx, fx[1:])),
      'страховка: лишнее видео сменяет ведущий, кадры без дыр и не короче 2 с', [round(s_['t1'] - s_['t0'], 1) for s_ in fx])

# ---------- репетиция: кадр как у iPhone ----------
src = os.path.join(tmp, 'long.mp4')
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-t', '6', '-i', 'color=c=red:s=640x360:r=30', '-f', 'lavfi', '-t', '6', '-i', 'sine=f=300:r=48000',
                '-vf', 'drawbox=x=320:y=0:w=320:h=180:color=green:t=fill,drawbox=x=320:y=180:w=320:h=180:color=blue:t=fill', '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', src], check=True)
out = os.path.join(tmp, 'phone.mov')
dur = R.cut_vertical(src, [[500, 2500], [3000, 4000]], out, cx=0.75, size=(270, 480))
p = V.probe(out)
check(abs(dur - 3.0) < 0.15 and (p['w'], p['h']) == (270, 480) and p['audio'], 'вертикальная запись: длина и размер', (dur, p['w'], p['h']))
raw = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=codec_name,width,height', '-of', 'csv=p=0', out], capture_output=True, text=True).stdout.strip()
check(raw.startswith('hevc,480,270'), 'в файле кадр лежит на боку с меткой поворота, HEVC — как снимает iPhone', raw)
px = subprocess.run(['ffmpeg', '-v', 'error', '-ss', '1', '-i', out, '-frames:v', '1', '-vf', 'scale=2:2:flags=area', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True).stdout
check(len(px) == 12 and px[1] > 60 and px[8] > 120, 'верх кадра остался верхом (зелёный сверху, синий снизу)', list(px))

print('ИТОГ:', 'всё хорошо' if not fails else f'ошибок: {fails}')
sys.exit(1 if fails else 0)
