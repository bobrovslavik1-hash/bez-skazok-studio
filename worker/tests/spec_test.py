"""Заказанные шаблоны (28.12, задача 94; scenes/spec.py): опрос, хроника, сравнение, схема, точки, погода, энергетика, граница, график, наука.
Проверяем: заказ проверяется строго (кривой — None, остаётся карточка); что сказано словами — находится само, а лишнего не находит; каждый шаблон рисуется
в 9:16 и 16:9, надписи не друг на друге, не за краем и не под субтитрами; строки загораются на словах; длинный ставит сцену на место карточки.
    python3 worker/tests/spec_test.py"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..'), os.path.join(HERE, '..', 'scenes')]
import make  # noqa: E402
import sceny as S  # noqa: E402
import spec  # noqa: E402
import times  # noqa: E402

ok = True


def check(name, cond, extra=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + name + (('  ' + str(extra)[:700]) if not cond else ''))
    ok = ok and bool(cond)


def words(t, t0=.4):
    W = []
    for w in t.split():
        d = .10 + .052 * len(w)
        W.append((t0, t0 + d, w))
        t0 += d + .05 + (.4 if w[-1] in '.!?' else 0)
    return W


GOOD = {
    'poll': ({'t': 'poll', 'items': [['Да', 62], ['Нет', '24'], ['Не знаю', 14]], 'cap': 'за перемирие', 'title': 'Нужно ли перемирие', 'kick': 'Опрос'}, 'Да ответили 62 процента. Нет — 24. Не знаю — 14 процентов'),
    'compare': ({'t': 'compare', 'a': 50, 'b': 465, 'an': 'артиллерия', 'bn': 'дроны', 'title': 'Чем били за сутки'}, '50 ударов артиллерией и 465 дронами'),
    'time': ({'t': 'time', 'items': [['24 дек', 'Владимира избили на пешеходном переходе'], ['27 дек', 'Директору лицея объявили подозрение'], ['28 дек', 'Мужчина умер']]},
             '24-го на проспекте его избили. 27-го полиция объявила подозрение директору. А 28-го мужчина умер'),
    'steps': ({'t': 'steps', 'items': [['1% в месяц', 'компания передаёт в армию'], ['12% за год', '12 человек из каждых 100'], ['100% бронь', 'всем, кто остался']], 'title': 'Как получить бронь'},
              'каждый месяц компания передаёт 1% людей. За год это 12%. Взамен бронь на 100% работников'),
    'points': ({'t': 'points', 'items': [['Киев', '2100 домов без тепла'], ['Запорожье', '3 погибших'], ['Одесса', '']], 'title': 'Ночь на 28 декабря'}, 'в Киеве без тепла две тысячи домов в Запорожье трое погибших в Одессе нет света'),
    'weather': ({'t': 'weather', 'items': [['Киев', -12], ['Львов', '−7'], ['Харьков', -17]], 'title': 'Мороз до −17°', 'sub': 'и сильный ветер'}, 'в Киеве минус 12, во Львове минус 7, в Харькове минус 17'),
    'energy': ({'t': 'energy', 'off': ['Харьковская', 'Одесская область'], 'part': ['Львовская'], 'sub': '3 области'}, 'без света Харьковская и Одесская области а в Львовской графики'),
    'border': ({'t': 'border', 'a': 'UA', 'b': 'BY', 'km': 1084, 'cap': 'граница Украины с Беларусью'}, 'вся граница с Беларусью это 1084 километра'),
    'growth': ({'t': 'growth', 'items': [['янв', '41,2'], ['мар', 41.5], ['июн', 42.1], ['сен', 42.9], ['дек', 44.1]], 'unit': 'грн', 'title': 'Доллар за год', 'kick': 'Курс'}, 'доллар за год подорожал до 44 и одной десятой гривны'),
    'scale': ({'t': 'scale', 'items': [['Луна', 3474, '3 474 км в диаметре'], ['Земля', 12742, '12 742 км'], ['Юпитер', 139820, '139 820 км']], 'title': 'Кто больше'}, 'Луна меньше Земли а Юпитер больше всех планет'),
    'orbit': ({'t': 'orbit', 'items': [['≈ 410 км', 'высота над Землёй'], ['27 600 км/ч', 'скорость']], 'title': 'МКС рядом'}, 'станция летит на высоте 410 километров над Землёй'),
    'atom': ({'t': 'atom', 'name': 'Углерод', 'p': 6, 'n': 6, 'shells': [2, 4]}, 'в атоме углерода шесть протонов и шесть нейтронов'),
    'cut': ({'t': 'cut', 'items': [['Кора', '5–70 км'], ['Мантия', 'до 2900 км'], ['Ядро', '≈ 5200 °C']], 'title': 'Что внутри Земли'}, 'кора мантия и ядро вот что внутри нашей Земли')}

# ---------- 1. проверка заказа ----------
C = {k: spec.clean(q) for k, (q, _) in GOOD.items()}
C = json.loads(json.dumps(C, ensure_ascii=False))      # план короткого хранится в файле: заказ должен пережить запись
check('все 13 заказов без снимка приняты (со снимком — pics_test)', all(C.values()) and set(C) == set(spec.NAMES) - set(spec.PICS), {k: bool(v) for k, v in C.items()})
BAD = [None, {}, {'t': 'нет такого'}, {'t': 'poll', 'items': [['Да', 80], ['Нет', 40]]}, {'t': 'poll', 'items': [['Да', 'много']]}, {'t': 'poll', 'items': []}, {'t': 'time', 'items': [['24 дек', 'одно событие']]},
       {'t': 'time', 'items': [['24 дек', 'я' * 80], ['25 дек', 'два']]}, {'t': 'time', 'items': [['двадцать четвёртого декабря', 'раз'], ['25 дек', 'два']]}, {'t': 'steps', 'items': [['раз', 'два'], ['три', '']]},
       {'t': 'points', 'items': [['Киев', ''], ['Нигдеград', '']]}, {'t': 'weather', 'items': [['Киев', 200], ['Львов', 1]]}, {'t': 'energy', 'off': ['Марсианская']}, {'t': 'energy', 'off': []},
       {'t': 'compare', 'a': 0, 'b': 5}, {'t': 'compare', 'a': 1, 'b': 100000}, {'t': 'growth', 'items': [['а', 1], ['б', 1], ['в', 1], ['г', 1]]}, {'t': 'border', 'a': 'UA', 'b': 'PT', 'cap': 'граница'},
       {'t': 'scale', 'items': [['Марс', 6779, 'км'], ['Луна', 3474, 'км']]}, {'t': 'atom', 'name': 'Кислород', 'p': 8, 'n': 8, 'shells': [2, 5]}, {'t': 'cut', 'items': 'кора'}, 'строка', {'t': 'poll', 'items': [['Да']]}]
check('кривой заказ — None, остаётся карточка', not any(spec.clean(q) for q in BAD), [q for q in BAD if spec.clean(q)])
check('во сколько раз и на сколько', [spec.ratio(*x) for x in ((50, 465), (8, 30), (100, 130), (200, 176), (40, 41.2), (100, 1500))] == ['×9,3', '×3,8', '+30%', '−12%', '+3%', '×15'],
      [spec.ratio(*x) for x in ((50, 465), (8, 30), (100, 130), (200, 176), (40, 41.2), (100, 1500))])


# ---------- 2. само из слов ----------
def F(text, **x):
    f = S.facts({'segments': [{'heading': '', 'text': text}], 'inserts': [dict({'marker': '1'}, **x)]}).get('1')
    return f and f.get('spec')


q = F('При обработке почти 98% бюллетеней у него 84,75% [1]. Бывший премьер Ивица Дачич — 8,51%, бизнесмен Боголюб Карич — 4,19%. Явка низкая, около 33%.', kind='callout', label='84,75%', sub='у Саичича')
check('голоса: главный и остальные', q and q['t'] == 'poll' and q['items'] == [('у Саичича', 84.75), ('Дачич', 8.51), ('Карич', 4.19)] and q['kick'] == 'Выборы' and q['dec'] == 2, q)
q = F('По опросу, за перемирие выступают 62% украинцев [1]. Против — 24%, не определились — 14%.', kind='number', number='62%', label='за перемирие')
check('опрос: за, против, не определились', q and [v for _, v in q['items']] == [62, 24, 14] and q['kick'] == 'Опрос', q)
q = F('Без света остались Харьковская, Одесская и Черниговская области [1].', kind='map', place='Харьков', lat=49.9, lon=36.2, cc='UA')
check('энергетика: названные области', q and q['t'] == 'energy' and len(q['states']) == 3 and q['sub'] == '3 области', q)
q = F('Ночью мороз: в Киеве минус 12, во Львове минус 7, в Харькове минус 17 [1].', kind='number', number='-17', label='градусов')
check('погода: города и градусы', q and q['t'] == 'weather' and [x[3] for x in q['items']] == [-12, -7, -17] and q['title'] == 'Мороз до −17°', q)
q = F('Взрывы были в Киеве, Одессе и Харькове [1].', kind='map', place='Киев', lat=50.4, lon=30.5, cc='UA', strike=True)
check('несколько городов — точки на карте', q and q['t'] == 'points' and [x[0] for x in q['items']] == ['Киев', 'Одесса', 'Харьков'], q)
q = F('Проезд подорожал с 8 до 30 гривен [1].', kind='callout', label='8 → 30 грн', sub='проезд в Киеве')
check('выноска «8 → 30 грн» — сравнение', q and q['t'] == 'compare' and (q['a'], q['b'], q['word'], q['title']) == (8, 30, '×3,8', 'проезд в Киеве'), q)
q = F('Дело тянется с 24-го [1].', kind='callout', label='Хроника', sub='дела', scene=GOOD['time'][0])
check('заказ сценария — у любой своей карточки', q and q['t'] == 'time', q)
NO = [F('Компания отдаёт 1% людей, а бронь — 100% [1].', kind='callout', label='1% в месяц', sub='за бронь 100%'), F('Без света осталась Харьковская область [1].', kind='map', place='Харьков', lat=49.9, lon=36.2, cc='UA'),
      F('В Киеве 24 декабря, а во Львове 25 декабря был мороз [1].', kind='map', place='Киев', lat=50.4, lon=30.5, cc='UA'), F('Самолёт летел из Киева во Львов [1].', kind='map', place='Львов', lat=49.8, lon=24.0, cc='UA'),
      F('Сбиты 165 [1].', kind='callout', label='165 из 197', sub='сбиты'), F('Срок — 2027 год [1].', kind='callout', label='2027', sub='срок погашения'),
      F('Дело с 24-го [1].', kind='source_media', scene=GOOD['time'][0]), F('Дело с 24-го [1].', kind='callout', label='Дело', sub='', scene={'t': 'time', 'items': [['24 дек', 'раз']]})]
check('лишнего не находит, у фото из источника заказа нет', not any(NO), NO)

# ---------- 3. каждый шаблон: 9:16 и 16:9 ----------
B = make.ready()
with tempfile.TemporaryDirectory() as D:
    crook, empty, late = [], [], []
    for k, (_, say) in GOOD.items():
        for v in (True, False):
            W = words(say)
            f, L = {'kind': 'callout', 'spec': C[k], 'phrase': say, 'label': ''}, W[-1][1] + 1.
            d = os.path.join(D, k + str(v))
            r = S.job(f, W, 0, L, d, 330 if v else None, tail=.1, vert=v)
            n = S.need(r[0], r[1], f)
            r = S.job(f, W, 0, max(L, n), d, 330 if v else None, tail=.1, vert=v)
            c = times.crooked(r[0], area=(40, 284, 1040, 1432) if v else (40, 50, 1880, 1060), subs=True)
            c and crook.append((k, v, c[:3]))
            last = times.read(r[0], cps=S.RATE)[1]
            last > max(L, n) + .3 and late.append((k, v, round(last, 1), round(max(L, n), 1)))
            t = int(max(L, n) * .8 * 30)
            p = subprocess.run([os.path.join(B, 'scenev' if v else 'scene'), str(t), str(t + 1)], env={**os.environ, 'JOB': d, 'GEO': B}, capture_output=True)
            x = p.stdout
            (len(x) != 1080 * 1920 * 3 or max(x[::997]) < 150) and empty.append((k, v, len(x), p.stderr[-120:]))
    check('рисуются все, кадр не пустой', not empty, empty)
    check('ни одной кривой надписи: край, друг на друге, под субтитрами', not crook, crook)
    check('всё успевают прочитать', not late, late)

    far = []
    for P in (['Львов', 'Харьков', 'Одесса', 'Киев'], ['Киев', 'Чернигов'], ['Запорожье', 'Херсон', 'Николаев'], ['Сумы', 'Харьков', 'Днепр', 'Запорожье', 'Одесса'], ['Варшава', 'Берлин', 'Вильнюс'], ['Москва', 'Белгород', 'Курск']):
        for v in (True, False):
            q = spec.clean({'t': 'points', 'items': [[x, 'взрывы ночью'] for x in P], 'title': 'Удары по городам'})
            r = q and S.job({'kind': 'map', 'spec': q, 'phrase': ''}, [], 0, 1.1 + .55 * len(P) + 2.4, os.path.join(D, 'p'), 330 if v else None, tail=.1, vert=v)
            c = times.crooked(r[0], area=(40, 284, 1040, 1432) if v else (40, 50, 1880, 1060), subs=True) if r else ['нет']
            c and far.append((P, v, c[:3]))
    check('точки на карте: любые города стоят ровно', not far, far)

    # ---------- 4. моменты на словах ----------
    W = words(GOOD['time'][1], 1.0)
    r = S.job({'kind': 'callout', 'spec': C['time'], 'phrase': ''}, W, 0, W[-1][1] + 1.2, os.path.join(D, 'w'), None, vert=False)
    j, st = r[0], (r[0].dur - 1.3) / 3
    at = [next(a for a, _, w in W if w.startswith(x)) for x in ('24', '27', '28')]
    check('хроника: дата загорается, когда её называют', all(abs(j.at(.55 + i * st) - t) < .25 for i, t in enumerate(at)), ([round(j.at(.55 + i * st), 2) for i in range(3)], at))

    # ---------- 5. длинный: на месте карточки, от первого названного до последнего ----------
    say = 'Что известно о деле. ' + GOOD['time'][1] + '. Суд решит позже. Идём дальше.'
    W = [[int(a * 1000), int(b * 1000), w] for a, b, w in words(say, 2.0)]
    m = next(a for a, _, w in W if w.startswith('24'))
    SC = {'segments': [{'heading': 'Дело', 'text': say.replace('избили.', 'избили [7].')}], 'inserts': [{'marker': '7', 'kind': 'card', 'label': 'Хроника', 'scene': GOOD['time'][0]}]}
    E = {'words': W, 'inserts': [{'marker': '7', 'kind': 'card', 'path': 'x', 'at_ms': m + 1500, 'dur_ms': 5000, 'layout': 'full'}]}
    clip0, S.clip = S.clip, lambda d, sec, cache, vert=True: (__file__, __file__)
    r = S.long_put(E, SC, D, os.path.join(D, 'c'))
    S.clip = clip0
    i = E['inserts'][0]
    last = next(b for _, b, w in W if w.startswith('умер'))
    check('длинный: хроника с первой даты до последней', r['n'] == 1 and i['kind'] == 'scene' and i['scene'] == 'time' and abs(i['at_ms'] - (m - 350)) < 60 and i['at_ms'] + i['dur_ms'] > last, (r, i, m, last))

# ---------- 6. проба до записи: сервер отвечает Студии («Режиссёр сцен»), ничего не рисуя ----------
T6 = ('Предприятие каждый месяц передаёт в армию 1% от числа своих военнообязанных работников. За год это 12%. Взамен компания получает право забронировать 100% [2]. Пока это идея, а не закон, и деталей в заявлении министра нет. '
      'Попадания зафиксированы на 15 локациях [3], обломки упали ещё на 14, и это только за одну ночь. На фото последствия удара [4]. Срок в 2027 году [5] называют только примерно и без подробностей.')
S6 = {'segments': [{'heading': 'Бронь', 'text': T6}], 'inserts': [{'marker': '2', 'kind': 'callout', 'label': '1% в месяц', 'sub': 'за бронь 100%', 'scene': GOOD['steps'][0]}, {'marker': '3', 'kind': 'callout', 'label': '15 локаций', 'sub': 'с попаданиями'},
                                                             {'marker': '4', 'kind': 'source_media'}, {'marker': '5', 'kind': 'callout', 'label': '2027', 'sub': 'срок погашения'}]}
r = S.rehearse(S6, ['2', '3', '4', '5', '77'])
check('проба: схема и число встают, фото, год и пустая метка — нет', [r[k]['ok'] for k in ('2', '3', '4', '5', '77')] == [True, True, False, False, False] and r['2']['scene'] == 'steps' and r['3']['scene'] == 'number', r)
r = S.rehearse(S6, ['2', '3'], True)
check('проба короткого: схему за 5 секунд не прочитать, число — да', not r['2']['ok'] and 'не успеть' in r['2']['why'] and r['3']['ok'], r)

print('ИТОГ: ' + ('всё хорошо' if ok else 'есть ошибки'))
sys.exit(0 if ok else 1)
