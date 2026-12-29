"""Ударения в суфлёре (29.12, задача 100; app/say.py): знак — только там, где два ответа сошлись, слово спрашиваем один раз, сценарий в базе не меняется,
поставленное рукой модель не трогает, ошибка Claude не мешает суфлёру. Нужны Postgres (PG*) и node (сверка с суфлёром в браузере)."""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..'), HERE]
from app import db, prompter, say as S  # noqa: E402

db.init()
ok = True


def check(cond, what, extra=''):
    global ok
    print(('OK  ' if cond else 'FAIL ') + what + (('  ' + str(extra)[:600]) if not cond else ''))
    ok = ok and bool(cond)


A = S.ACUTE
SC = {'title': 'День', 'yt_title': 'Сибига о саммите', 'segments': [
    {'heading': 'Сибига: саммит в Анкаре', 'text': 'Министр Андрей Сибига прилетел в Анкару [1]. Почему это важно? «Рейнметалл» строит завод под Ужгородом. Никто не знает, почему так.',
     'opinion': ['Рютте обещал, Сибига — напомнил', 'Дальше: Бёрбок и Мерц']},
    {'heading': 'Коротко', 'text': 'В Нур-Султане холодно. Завод стоит, ЗАВОД работает.'}],
    'inserts': [{'marker': '1', 'kind': 'source_media', 'anchor': 'прилетел в Анкару'}], 'shorts': [{'title': 'Саммит', 'start_anchor': 'Министр Андрей Сибига', 'end_anchor': 'под Ужгородом'}]}
W = S.words_of(SC)
check({'сибига', 'анкаре', 'анкару', 'рейнметалл', 'ужгородом', 'рютте', 'андрей', 'султане'} <= set(W), 'имена и названия — из заголовков, текста и тезисов', list(W))
check(not {'почему', 'завод', 'бёрбок', 'мерц', 'нур'} & set(W), 'не берём: встречается с маленькой буквы, с «ё», в один слог', list(W))
check('[1]' not in str(W) and W['сибига'][0] == 'Сибига' and 'саммит' in W['сибига'][1], 'к слову — фраза вокруг, без меток вставок', W.get('сибига'))
al = {'сибига', 'анкару'}
check(S.clean('Сиби' + A + 'га', al) == ('сибига', 'сиби' + A + 'га') and S.clean('Анка́ру'.replace('а́', 'á'), al) == ('анкару', 'анка' + A + 'ру'), 'ответ: знак после гласной, латинская «á» — тоже знак')
check(not any(S.clean(x, al) for x in ('Сибига', 'Си' + A + 'би' + A + 'га', 'Сиб' + A + 'ига', A + 'Сибига', 'Сиби' + A + 'ги', 'Кра' + A + 'ков', None, 5, '')),
      'не берём: без знака, два знака, знак на согласной, другая форма, чужое слово, мусор')

SENT, ANS = [], []


def ask(purpose, eid, model, system, content, effort=''):
    SENT.append((purpose, eid, model, content[0]['text']))
    r = ANS.pop(0)
    if isinstance(r, Exception):
        raise r
    return r


db.x('DELETE FROM studio_say')
db.x('DELETE FROM k_episodes')
db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES ('main', 'news', 'Без сказок — новости'), ('main', 'say_off', 'Без знаков') ON CONFLICT DO NOTHING")
db.x("UPDATE studio_directions SET fx_say_marks = CASE WHEN id = 'news' THEN 'TRUE' ELSE 'FALSE' END WHERE id IN ('news', 'say_off')")


def ep(eid, d='news', status='inserts_ready', ago='1 minute', sc=SC):
    db.x("INSERT INTO k_episodes (id, direction_id, mode, status, script, meta, created_at) VALUES (%s, %s, 'sources', %s, %s, '{\"voice_op\": {}}', now() - %s::interval)",
         (eid, d, status, S.Jsonb(sc), ago))


ep('say-off', 'say_off')
ep('say-old', ago='2 days')
ep('say-rec', status='recording')
check(S.run_once(ask=ask) is None and not SENT, 'выключено, старый сценарий, уже записывается — не спрашиваем')
ep('say-1')
ANS[:] = [RuntimeError('Claude не ответил')]
r = S.run_once(ask=ask)
check(r['tries'] == 1 and 'не ответил' in r['error'] and prompter.script('say-1')['blocks'][0]['text'] == 'Сибига: саммит в Анкаре', 'Claude не ответил — суфлёр как раньше', r)
ANS[:] = [{'words': ['Сиби́га', 'Ю́ргене', 'Ужгоро́дом', 'Рю́тте', 'Рейнмета́лл', 'Анкара́']}, {'words': ['Рейнмета́лл', 'Рю́тте', 'У́жгородом', 'Сиби́га']}]
r = S.run_once(ask=ask)
check(r['new'] == 3 and r['differ'] == ['ужгородом'] and r['at'] and SENT[-1][0] == 'say' and 'sonnet' in SENT[-1][2], 'в словарь — только то, в чём два ответа сошлись', r)
asked = lambda t: [x.split(' — ')[0] for x in t.split('\n')[1:]]      # noqa: E731
check(sorted(asked(SENT[-1][3])) == ['Рейнметалл', 'Рютте', 'Сибига', 'Ужгородом'] and A not in SENT[-1][3], 'второй раз — те же слова, без подсказки', SENT[-1][3])
check(S.run_once(ask=ask) is None and len(SENT) == 3, 'за тем же сценарием второй раз не ходим')
d = prompter.script('say-1')
B, T = d['blocks'], json.dumps(d['blocks'], ensure_ascii=False)
check(B[0]['text'] == 'Сиби́га: саммит в Анкаре' and any(x == '«Рейнмета́лл»' for x in B[1]['items'] if isinstance(x, str)) and 'Рю́тте обещал, Сиби́га — напомнил' in T and 'Ужгородом' in T,
      'суфлёр: знак в заголовке, в тексте и в тезисах; спорное слово — без знака', T[:900])
check(any(isinstance(x, dict) and x.get('ins') == '1' for x in B[1]['items']) and any(isinstance(x, dict) and x.get('short') == 1 for x in B[1]['items']) and d['shorts'][0]['found'] is True, 'метки вставок и шортсов на месте', B[1]['items'][:8])
sc = db.q1("SELECT script, meta FROM k_episodes WHERE id = 'say-1'")
check(A not in json.dumps(sc['script'], ensure_ascii=False) and A not in d['plain'] and 'voice_op' in sc['meta'], 'сценарий в базе и копия для правки — без знаков, остальное в meta цело')
ep('say-2', sc=dict(SC, segments=SC['segments'] + [{'heading': 'Ещё', 'text': 'Сибиги нет. Приехал Каллас.'}]))
ANS[:] = [{'words': ['Ка́ллас', 'Сиби́ги']}, {'words': ['Ка́ллас', 'Сиби́ги']}]
r = S.run_once(ask=ask)
check(asked(SENT[-2][3]) == ['Сибиги', 'Приехал', 'Каллас'] and r['new'] == 2, 'знакомые слова не спрашиваем, новую форму — спрашиваем', (r, SENT[-2][3]))
ep('say-3')
n = len(SENT)
r = S.run_once(ask=ask)
check(r['asked'] == 0 and r['at'] and len(SENT) == n, 'все слова знакомы — без Claude', r)
check(S.set_word('Ужгородом', 'У́жгородом')['say'] == 'у́жгородом' and 'У́жгородом' in json.dumps(prompter.script('say-1')['blocks'], ensure_ascii=False), 'поправил рукой — видно сразу')
S.set_word('Рютте')
check('Рютте' in json.dumps(prompter.script('say-1')['blocks'], ensure_ascii=False) and S.listing()['with_mark'] == 5, 'снял рукой — знака нет', S.listing())
bad = 0
for w, s in (('Два слова', ''), ('Сибига', 'Сибига'), ('Сибига', 'Кра́ков'), ('', '')):
    try:
        S.set_word(w, s)
    except ValueError:
        bad += 1
check(bad == 4, 'рукой: ошибка понятная, лишнего не пишет', bad)
db.x('INSERT INTO studio_directions (workspace_id, id, name) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING', ('main', 'say_off', '-'))
check(A not in json.dumps(prompter.script('say-off')['blocks'], ensure_ascii=False), 'переключатель выключен — без знаков')
check(S.put('Сибига-Рейнметалл', {'сибига': 'сиби́га'}) == 'Сиби́га-Рейнметалл' and S.put('сибига', {'сибига': 'сиби́га'}) == 'сибига' and S.put('СИБИГА!', {'сибига': 'сиби́га'}) == 'СИБИ́ГА!', 'регистр, дефис и знаки препинания на месте')
js = open(os.path.join(HERE, '..', 'web', 'app.js'), encoding='utf-8').read()
line = re.search(r'const pNorm = .*', js).group(0)
out = subprocess.run(['node', '-e', line + ';console.log(JSON.stringify([pNorm("«Сиби\u0301га,"), pNorm("Сибига")]))'], capture_output=True, text=True).stdout
check(json.loads(out or '[]') == ['сибига', 'сибига'], 'слежение за голосом: слово со знаком — то же слово', out)
print('ВСЁ ХОРОШО' if ok else 'ЕСТЬ ОШИБКИ')
sys.exit(0 if ok else 1)
