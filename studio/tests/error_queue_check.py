"""Сообщение о сбое процесса без повторов (18.12, Главный план 3, задача 59) — SQL узла «В очередь Студии» на Postgres.
Тот же процесс и узел — один раз за 3 часа; та же ошибка из другого процесса — один раз за 10 минут; через 3 часа — снова.
Запуск: PGDATABASE=… python3 studio/tests/error_queue_check.py (CI сам даёт чистую базу)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from app import db  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
SQL = open(os.path.join(ROOT, 'n8n', 'Сбой_процесса_в_очередь.sql'), encoding='utf-8').read().replace('$1', '%(t)s')
SQL = '\n'.join(x for x in SQL.splitlines() if not x.lstrip().startswith('--'))
ok = True


def check(name, cond, extra=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
    ok = ok and bool(cond)


def put(text):
    return db.q(SQL, {'t': text})


db.init()
db.x("DELETE FROM studio_outbox WHERE kind = 'n8n_error'")
A = '🚨 Сбой: К3 · Сценарий · узел «Opus»\nОшибка: 529 overloaded\nКогда: 18.12, 14:05\nЕсли повторится — напиши Claude.'
A2 = A.replace('14:05', '14:20')
B = '🚨 Сбой: К2 · Пульт · узел «К3»\nОшибка: 529 overloaded\nКогда: 18.12, 14:05'
C = '🚨 Сбой: К2 · Пульт · узел «К3»\nОшибка: другое\nКогда: 18.12, 14:06'
check('первое сообщение — в очередь', len(put(A)) == 1)
check('тот же процесс и узел позже — повтор, не кладём', len(put(A2)) == 0)
check('та же ошибка из другого процесса в 10 минут — не кладём', len(put(B)) == 0)
check('другая ошибка другого процесса — в очередь', len(put(C)) == 1)
db.x("UPDATE studio_outbox SET created_at = now() - interval '3 hours 1 minute' WHERE kind = 'n8n_error'")
check('через 3 часа тот же сбой — снова сообщение', len(put(A2)) == 1)
rows = db.q("SELECT text, kind, sent_at FROM studio_outbox WHERE kind = 'n8n_error' ORDER BY id")
check('в очереди 3 сообщения, все ждут отправки', len(rows) == 3 and all(r['sent_at'] is None for r in rows), len(rows))
db.x("DELETE FROM studio_outbox WHERE kind = 'n8n_error'")
print('\n' + ('ВСЁ ОК' if ok else 'ЕСТЬ ОШИБКИ'))
sys.exit(0 if ok else 1)
