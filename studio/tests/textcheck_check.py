"""25.12 (задача 85) повторы и вода в сценарии: textcheck.measure и поля txt_* в месячном пакете.
Настоящие сценарии — n8n/tests/data_*.json.gz, выдуманный «плохой» — здесь же. Запуск: python3 ci/run_tests.py studio --only textcheck_check"""
import datetime as dt
import gzip
import json
import os
import pathlib
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = pathlib.Path(HERE).parents[1]
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db, textcheck  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
fails = 0


def check(cond, msg, got=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg, '' if cond else got)
    fails += 0 if cond else 1


# ---------- 1. выдуманный выпуск: одна тема в четырёх главах, пустые связки, тезис-пересказ ----------
BAD = {'chapters': [{'heading': 'Паводок: Лесной без моста'}, {'heading': 'Ремонт школы'}, {'heading': 'Паводок: прогноз'}, {'heading': 'Автобусы'}, {'heading': 'Итог'}],
       'segments': [
           {'text': 'Посёлок Лесной остался без моста и дороги. [1] Паводок снёс опоры утром 12-го, спасатели вывезли 340 жителей. Смотрите, что получается. Почему это важно? Паводок идёт ниже по реке.',
            'opinion': ['Лесной остался без моста, паводок снёс опоры утром 12-го', 'Мост строили без подрядчика с лицензией — отвечать будет район']},
           {'text': 'В Заречье открыли школу после ремонта на 600 мест. Ремонт шёл 2 года, его оплатил областной бюджет. Паводок школу не задел, хотя паводок был рядом.', 'opinion': ['Школу ждали дольше, чем строили']},
           {'text': 'И вот что странно. Паводок дойдёт до города к пятнице, говорят гидрологи. Паводок снёс опоры моста, посёлок Лесной остался без дороги. Зачем это было?', 'opinion': []},
           {'text': 'Автобусы пойдут в объезд: паводок закрыл 3 маршрута. Когда паводок спадёт, вернут прежнее расписание.', 'opinion': []},
           {'text': 'Паводок — главное сегодня. Посёлок Лесной остался без моста и дороги.', 'opinion': []}]}
m = textcheck.measure(BAD)
check(m['chapters'] == 5 and m['words'] > 80, 'слова и главы', m)
check(m['theme'] == 'паводок' and m['theme_chapters'] == 4, 'расползшаяся тема: паводок — в 4 главах из 5', (m['theme'], m['theme_chapters']))
check(m['links'] == 4 and m['questions'] == 2, 'пустых связок 4, вопросов 2', (m['links'], m['questions'], m['examples']['links']))
check(m['said'] == 2 and all('Лесной' in x for x in m['examples']['said']), 'повтор: одно и то же про Лесной — ещё 2 раза', m['examples']['said'])
check(m['opinions'] == 3 and m['opinion_same'] == 33, 'тезис-пересказ — 1 из 3', (m['opinions'], m['opinion_same'], m['examples']['opinion_same']))
check('[1]' not in json.dumps(m, ensure_ascii=False), 'метки вставок в примеры не попадают')

# ---------- 2. настоящие сценарии: считается, числа в разумных пределах ----------
for f in ('data_2026-12-10.json.gz', 'data_2026-12-01.json.gz'):
    s = json.load(gzip.open(ROOT / 'n8n' / 'tests' / f))['script']
    x = textcheck.measure(s)
    check(x['chapters'] == 13 and 2000 < x['words'] < 4000 and x['theme_chapters'] <= 4 and 0 < x['links'] < 20 and x['said'] <= 12, 'настоящий сценарий ' + f[5:15], x)
check(textcheck.measure(None) == {} and textcheck.measure({'segments': []}) == {} and textcheck.measure({'segments': [{'text': ''}]}) == {}, 'пустой сценарий — без чисел, не ошибка')
one = textcheck.measure({'segments': [{'heading': 'Тест', 'text': 'Одно предложение про одно событие.'}]})
check(one['chapters'] == 1 and one['said'] == 0 and one['opinion_same'] is None, 'одна глава, без мнения')

# ---------- 3. месячный пакет: поля у выпуска, без сценария — просто нет ----------
db.init()
from psycopg.types.json import Jsonb  # noqa: E402
from app import content, monthpack  # noqa: E402
db.x((ROOT / 'worker' / 'schema.sql').read_text('utf-8'))
db.init()
content.ensure_columns()
db.x("DELETE FROM k_episodes WHERE direction_id = 'txt'")
now = dt.datetime.now(dt.timezone.utc)
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, script, created_at, updated_at) VALUES ('txt-s', 'txt', 'sources', 'used', %s, %s, %s)", (Jsonb(BAD), now, now))
got = monthpack._text([{'id': 'txt-r', 'script_id': 'txt-s'}, {'id': 'txt-old', 'script_id': 'нет-такого'}, {'id': 'txt-0', 'script_id': ''}])
check(list(got) == ['txt-r'] and got['txt-r']['txt_theme'] == 'паводок' and got['txt-r']['txt_theme_chapters'] == 4 and got['txt-r']['txt_links'] == 4, 'месячный пакет: txt_* у записи — из её сценария', got)
check(all(c in monthpack.CSV_COLS for c in got['txt-r']), 'все поля есть в таблице CSV', [c for c in got['txt-r'] if c not in monthpack.CSV_COLS])
db.x("DELETE FROM k_episodes WHERE direction_id = 'txt'")

print('ИТОГ:', 'ошибок %d' % fails if fails else 'всё ок')
sys.exit(1 if fails else 0)
