"""Нарезки не пропадают молча (02.01.27, задача 101). За декабрь из 57 нарезок тихо не собрались 7, а сценарий нового вида (30.12) терял главную:
итог начинался теми же словами, что и первая новость («Сегодня в 23:01…»), и по трём словам принимался за первый сюжет.
Проверяем: итог — свой сюжет, нарезка о главной новости на месте; мнения к сюжету ведущий не сказал — нарезка из фактов того же сюжета, с текстом для
публикации; не вышло совсем — номер, название и причина в итогах плана; место темы на карте — из своего сюжета. JS = Python.
    python3 worker/tests/lost_short_test.py"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..')]
import places  # noqa: E402
import plan  # noqa: E402
import plan_parity_test as T  # noqa: E402

bad = 0


def ok(c, t, extra=''):
    global bad
    print(('ok   ' if c else 'ОШИБКА  ') + t + ('  ' + str(extra)[:900] if extra and not c else ''))
    bad += 0 if c else 1


SEGS = [
    {'heading': 'Удар перед перемирием', 'text': 'Сегодня в 23:01 по Киеву должна начаться новогодняя тишина. [1] А в 2:55 ночи энергосистема страны ушла в аварию. '
     'Без света остаются больше 420 тысяч семей. Кривой Рог погас полностью. Смотрим, куда пришёлся удар и что с водой.\n\nСистемная авария случилась в 2:55. Ночью Россия дважды ударила '
     'баллистикой по столице, взрывы были на Черкасщине и Полтавщине. [2] Под утро в воздухе были шесть бомбардировщиков.', 'opinion': ['а', 'б']},
    {'heading': 'Фицо в Кремле', 'text': 'Премьер Словакии Роберт Фицо прилетел в Москву на переговоры с российским лидером. [3] Это уже пятая их встреча за два года. '
     'Стороны обсуждали поставки газа через Турцию и цены на следующий квартал.', 'opinion': ['а']},
    {'heading': 'Гавана: удар по терминалу', 'text': 'Вашингтон ударил по нефтяному терминалу возле Гаваны, об этом написала The New York Times. [4] Белый дом назвал операцию разовой. '
     'Местные власти сообщили о пожаре и перебоях с топливом.', 'opinion': []},
    {'heading': 'NYT: украинцы в Сирии', 'text': 'The New York Times пишет: украинские военные готовили сирийских повстанцев к наступлению на Дамаск. [5] '
     'Газета ссылается на пятерых чиновников и одного командира.', 'opinion': ['а']},
    {'heading': 'Итог', 'text': 'Сегодня в 23:01 должно начаться новогоднее перемирие. До него была ночь, когда без света остались сотни тысяч семей. '
     'Паузу объявляют политики, а свет и воду по-прежнему держат энергетики.', 'opinion': ['а']}]
plain = lambda s: re.sub(r'\s*\[\d+\]', '', s)      # noqa: E731
SCRIPT = {'title': 'т', 'segments': SEGS, 'chapters': [{'anchor': ' '.join(plain(s['text']).split()[:5]), 'heading': s['heading']} for s in SEGS],
          'inserts': [{'marker': str(i), 'kind': 'source_media', 'anchor': a, 'seconds': 6} for i, a in enumerate(
              ['должна начаться новогодняя тишина', 'взрывы были на Черкасщине и Полтавщине', 'на переговоры с российским лидером', 'об этом написала The New York Times', 'к наступлению на Дамаск'], 1)],
          'shorts': [{'title': 'Удар за день до перемирия', 'main': True, 'start_anchor': 'Сегодня в 23:01 по Киеву', 'end_anchor': 'и что с водой.'},
                     {'title': 'Чего хочет Фицо', 'opinion_of': 2, 'start_anchor': '', 'end_anchor': ''},
                     {'title': 'Чего нет в записи', 'start_anchor': 'таких слов здесь никто не произносил', 'end_anchor': 'и этих тоже не было совсем'}]}
OWN = {0: 'Слушайте ну какая это тишина если люди сидят без света и тепла прямо перед праздником кто вообще верит таким обещаниям после всего что было за год.',
       3: 'Мне кажется газета раскопала серьёзную историю и отвечать на неё придётся сразу нескольким ведомствам хотят они этого или нет совсем не важно теперь.',
       4: 'Берегите себя зарядите телефоны заранее и позвоните родителям сегодня вечером пока связь работает нормально и без больших перебоев.'}


def talk(own):
    """Запись: текст сюжетов дословно, после них — свои слова (у кого сказаны)."""
    out, t = [], 1500
    for i, s in enumerate(SEGS):
        for part in (plain(s['text']), own.get(i, '')):
            for w in part.split():
                out.append([t, t + 380, w])
                t += 380 + (250 if re.search(r'[.!?…]$', w) else 90)
        t += 900
    return out


def read(own=OWN, script=SCRIPT, **flags):
    c = T.case(talk(own), script, dict(T.NEWS, fx_sub_fix='TRUE', fx_short_inserts='TRUE', fx_first40='TRUE', **flags))
    a = plan.build(c['ep'], c['tr'], c['ins'], c['dirs'], c['au'])
    js = T.run_js([c])[0][0]
    d = plan.diff({k: a[k] for k in ('edl', 'chapters_text', 'stats', 'meta')}, {k: js['out'][k] for k in ('edl', 'chapters_text', 'stats', 'meta')}) if 'out' in js else [js]
    ok(not d, 'JS = Python', d[:4])
    return a


text = lambda r, n: ' '.join(w['w'] for w in next((s['words'] for s in r['edl']['shorts'] if s['name'] == 'short_%d' % n), []))      # noqa: E731
r = read()
ok(text(r, 1).startswith('Сегодня в 23:01 по Киеву') and text(r, 1).endswith('и что с водой.'), 'итог начинается как первая новость — нарезка о главной новости на месте', (text(r, 1), r['stats'].get('shorts_missed')))
ok(len(re.findall(r'^\d+:\d\d ', r['chapters_text'], re.M)) == 5 and r['chapters_text'].startswith('0:00 Удар перед перемирием') and r['chapters_text'].split('\n')[-1].endswith(' Итог'), 'главы: первая с 0:00, итог — последняя', r['chapters_text'])
ok([x['seg'] for x in r['stats']['opinion']] == [1, 4, 5], 'мнения — у своих сюжетов', r['stats']['opinion'])
ok(text(r, 2).startswith('Премьер Словакии Роберт Фицо') and text(r, 2).endswith('на следующий квартал.') and r['stats'].get('shorts_facts') == [2], 'мнения к сюжету не сказал — нарезка из его фактов', (text(r, 2), r['stats'].get('shorts_facts')))
m = {x['name']: x for x in r['meta']['shorts']}
ok(list(m) == ['short_1', 'short_2'] and m['short_2']['text'] == text(r, 2) and not m['short_2'].get('opinion') and 'text' not in m['short_1'], 'для текстов публикации — сказанные слова, а не тезисы мнения', m)
ok([(x['n'], x['title']) for x in r['stats']['shorts_missed']] == [(3, 'Чего нет в записи')] and 'не нашлось' in r['stats']['shorts_missed'][0]['why'], 'нарезки нет — сказано какой и почему', r['stats'].get('shorts_missed'))
said = read({**OWN, 1: 'Пятый раз он туда летает и каждый раз возвращается с обещаниями которые потом никто не может проверить ну и где здесь польза для словаков скажите.'})
ok(text(said, 2).startswith('Пятый раз он туда') and 'shorts_facts' not in said['stats'] and {x['name']: x for x in said['meta']['shorts']}['short_2'].get('opinion'), 'мнение сказал — нарезка из мнения, как раньше', text(said, 2))
same = read(script=dict(SCRIPT, shorts=[SCRIPT['shorts'][0], {'title': 'Тот же сюжет', 'opinion_of': 3}, dict(SCRIPT['shorts'][1], title='Фицо: факты', opinion_of=0, start_anchor='Премьер Словакии Роберт Фицо', end_anchor='на следующий квартал.'),
                                        {'title': 'Ещё раз Фицо', 'opinion_of': 2}]))
ok([s['name'] for s in same['edl']['shorts']] == ['short_1', 'short_2', 'short_3'] and same['stats']['shorts_missed'][0]['n'] == 4, 'те же факты второй раз не берём; номера — по порядку', ([s['name'] for s in same['edl']['shorts']], same['stats'].get('shorts_missed')))

# место темы на карте перехода: у выпуска 28.12 «NYT: украинцы в Сирии» летел в Гавану — название газеты раньше стояло внутри сюжета о Кубе
P = [(t['place'] or {}).get('label') for t in places.topics(SCRIPT)]
ok(P[2] == 'ГАВАНА' and P[3] in ('СИРИЯ', 'ДАМАСК') and places.topics(SCRIPT)[4]['kind'] == 'final' and places.topics(SCRIPT)[4]['text'].startswith('сегодня в 23 01 должно'), 'место темы — из своего сюжета', P)
print('ИТОГ:', 'ОШИБОК %d' % bad if bad else 'всё хорошо')
sys.exit(1 if bad else 0)
