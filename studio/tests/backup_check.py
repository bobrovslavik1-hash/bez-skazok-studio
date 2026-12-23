"""Проверка полной копии базы (studio/app/backup.py, 12.12) на настоящей Postgres:
база «как на сервере» (worker/schema.sql + миграции + таблицы всех модулей) с тестовыми строками в КАЖДОЙ таблице
(эмодзи, кавычки, переносы, байты, числа с дробью, NULL) → полная копия .json.gz → НОВАЯ база как после установки
(таблиц модулей ещё нет) → restore → построчное сравнение всех таблиц; повторный restore ничего не добавляет;
счётчики id сдвинуты; ключи key:*, пароли и служебное в копию не попали; графы n8n — только у 10 последних версий;
timeline выпуска не дописан; check() на настоящих данных без изменений в базе; прежний файл .json (малая копия) тоже заливается;
новая таблица видна как «вне копии».
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres python3 studio/tests/backup_check.py  (создаёт базы bk_src и bk_dst)"""
import datetime as dt
import gzip
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import backup, config, db  # noqa: E402

PG = dict(host=os.environ.get('PGHOST', '/tmp'), port=os.environ.get('PGPORT', '54329'), user=os.environ.get('PGUSER', 'postgres'))
SCHEMA = os.path.join(HERE, '..', '..', 'worker', 'schema.sql')
fails = 0


def check(cond, msg):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg)
    fails += 0 if cond else 1


def psql(dbname, *args):
    return subprocess.run(['psql', '-h', PG['host'], '-p', PG['port'], '-U', PG['user'], '-d', dbname, '-v', 'ON_ERROR_STOP=1', '-q', *args],
                          check=True, capture_output=True, text=True)


def use(dbname, lazy=True):
    """Переключить Студию на базу; lazy — создать таблицы модулей (как работающая Студия)."""
    if db.pool:
        db.close()
    config.DB_DSN = 'host=%s port=%s user=%s dbname=%s' % (PG['host'], PG['port'], PG['user'], dbname)
    for m in backup.LAZY:
        mod = __import__('app.' + m, fromlist=['x'])
        mod._READY = False
    db.init()
    if lazy:
        backup._ensure_all()


def fresh(dbname):
    psql('postgres', '-c', f'DROP DATABASE IF EXISTS {dbname}', '-c', f'CREATE DATABASE {dbname}')
    psql(dbname, '-f', SCHEMA)


# ---------- тестовые строки во все таблицы по типам колонок ----------
TRICKY = 'Тест «кавычки» "двойные" \\ обратная, перенос\nстроки, эмодзи 🇺🇦💾, апостроф \' и %s %% {{x}}'


def val(typ, col, i, t):
    if typ in ('text', 'character varying'):
        return f'{t[:6]}-{col}-{i}' if i != 1 else f'{col}-{i} {TRICKY}'
    if typ in ('integer', 'bigint', 'smallint'):
        return 1000 + i * 7
    if typ == 'numeric':
        return f'{i}.12345'
    if typ in ('real', 'double precision'):
        return 0.5 + i
    if typ == 'boolean':
        return i % 2 == 0
    if typ == 'jsonb' or typ == 'json':
        return json.dumps({'i': i, 'txt': TRICKY, 'список': [1, 2.5, None, True], 'вложено': {'a': {'b': 'в'}}}, ensure_ascii=False)
    if typ == 'timestamp with time zone':
        return (dt.datetime(2026, 12, 1, 10, 0, 0, 123456, tzinfo=dt.timezone.utc) + dt.timedelta(hours=i)).isoformat()
    if typ == 'date':
        return (dt.date(2026, 12, 1) + dt.timedelta(days=i)).isoformat()
    if typ == 'bytea':
        return bytes(range(256)) + bytes([i])
    if typ == 'ARRAY':
        return [f'a{i}', 'б «в»']
    raise ValueError(f'нет образца для типа {typ} ({t}.{col})')


def fill(t, n=3):
    cols = db.q("SELECT column_name AS c, data_type AS t, is_nullable = 'YES' AS nul FROM information_schema.columns "
                "WHERE table_schema = current_schema() AND table_name = %s ORDER BY ordinal_position", (t,))
    for i in range(n):
        row = {}
        for c in cols:
            if c['nul'] and i == 2 and c['c'] not in ('id', 'workspace_id'):
                row[c['c']] = None  # третья строка — NULL везде, где можно
                continue
            row[c['c']] = val(c['t'], c['c'], i, t)
        if 'workspace_id' in row:
            row['workspace_id'] = 'main'
        yield row


def insert(t, row):
    cols = list(row)
    db.x(f"INSERT INTO {t} ({', '.join(chr(34) + c + chr(34) for c in cols)}) VALUES ({', '.join(['%s'] * len(cols))})",
         tuple(row.values()))


def dump(t, order):
    """Все строки таблицы как JSON (сравнение по значениям)."""
    o = ', '.join('x.' + c.strip() for c in order.split(','))
    return json.loads(db.q1(f"SELECT coalesce(json_agg(x ORDER BY {o})::text, '[]') AS j FROM {t} x")['j'])


# 1) база «как на сервере» со строками во всех таблицах
fresh('bk_src')
use('bk_src')
for ddl in backup.FOREIGN_DDL.values():  # на сервере их создаёт n8n
    db.x(ddl)
allt = [r['t'] for r in db.q("SELECT tablename AS t FROM pg_tables WHERE schemaname = 'public' ORDER BY 1")]
known = {t for t, _, _ in backup.TABLES} | set(backup.EXCLUDED)
check(set(allt) <= known, 'каждая таблица Студии — в копии или в исключениях с причиной: ' + (', '.join(sorted(set(allt) - known)) or 'новых нет'))
for t in allt:
    if t in ('studio_workspaces', 'studio_flow_nodes'):   # выходы узлов держатся за свой запуск; в копию не идут
        continue
    for row in fill(t):
        if t == 'studio_versions':
            continue
        if t == 'studio_settings':
            row['key'] = row['key'] + str(row['value'])[:3]
        insert(t, row)
db.x("INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'key:apify', '\"СЕКРЕТ\"'::jsonb)")
for num in range(1, 13):  # 12 версий с графами n8n — в копии графы только у 10 последних
    db.x("INSERT INTO studio_versions (workspace_id, num, name, note, kind, code, fp, summary, directions, sources, n8n) "
         "VALUES ('main', %s, %s, 'заметка ✅', 'manual', '{}', '{}', '{}', '[]', '[]', %s)",
         (num, f'v{num}', json.dumps({'workflows': [{'id': 'w', 'nodes': ['узел'] * 50}]})))
db.x("UPDATE studio_versions SET n8n = '{\"pruned\": true}' WHERE num = 1")
db.x("UPDATE k_episodes SET status = 'published' WHERE id LIKE '%%-1%%'")  # timeline с двумя отметками
src = {t: dump(t, order) for t, _, order in backup.TABLES}
check(all(src[t] for t, _, _ in backup.TABLES), 'в каждой таблице копии есть строки: ' + ', '.join(f'{t}={len(src[t])}' for t in src))
tl = src['k_episodes'][0]['meta'].get('timeline') or []
check(len(tl) >= 1, 'у выпуска есть timeline (триггер учёта этапов работает): %d отметок' % len(tl))

# 2) полная копия
gz, info = backup.export_gz()
check(gz[:2] == b'\x1f\x8b' and len(gz) < info['raw_bytes'], 'копия сжата: %d КБ из %d КБ' % (len(gz) // 1024, info['raw_bytes'] // 1024))
data = backup.load(gz)
check(data['format'] == backup.FORMAT and set(data['tables']) == {t for t, _, _ in backup.TABLES}, 'в файле все %d таблиц' % len(data['tables']))
check(data['counts'] == {t: len(src[t]) - (1 if t == 'studio_settings' else 0) for t in src}, 'числа строк в файле = в базе (без key:*)')
raw = gzip.decompress(gz).decode()
check('СЕКРЕТ' not in raw and 'key:apify' not in raw, 'ключ сервиса (key:*) в копию не попал')
check(not any(t in data['tables'] for t in backup.EXCLUDED), 'пароли, очередь, замеры, k_items — не в копии')
vers = {v['num']: v['n8n'] for v in data['tables']['studio_versions']}
check(all(vers[n] == {'pruned': True} for n in (1, 2)) and all('workflows' in vers[n] for n in range(3, 13)),
      'графы n8n — у 10 последних версий, у старших пометка pruned')
check(info['unknown'] == [] and info['missing'] == [], 'таблиц вне копии нет, отсутствующих нет')

# 3) новый сервер: только установка (таблиц модулей ещё нет) → restore
fresh('bk_dst')
use('bk_dst', lazy=False)
before = {r['t'] for r in db.q("SELECT tablename AS t FROM pg_tables WHERE schemaname = 'public'")}
check('studio_passports' in before and 'studio_comments' not in before and 'n8n_chat_histories' not in before, 'новая база: таблиц модулей (комментарии и др.) и памяти бота n8n ещё нет')
res = backup.restore(data)
check(not res['skipped'], 'restore: пропущенных таблиц нет (таблицы модулей и памяти бота созданы сами)')
for t, _, order in backup.TABLES:
    exp = src[t]
    if t == 'studio_settings':
        exp = [r for r in exp if not r['key'].startswith('key:')]
    if t == 'studio_versions':
        exp = [dict(r, n8n={'pruned': True}) if r['num'] in (1, 2) else r for r in exp]
    got = dump(t, order)
    if t in ('studio_workspaces', 'studio_settings'):
        # строки, которые создаёт сама установка (пространство main, отметки миграций mig:*), restore не затирает —
        # у них остаются свои created_at/updated_at; значения те же
        seeded = lambda r: r.get('id') == 'main' or str(r.get('key', '')).startswith('mig:')  # noqa: E731
        strip = lambda rows: [{k: v for k, v in r.items() if not (seeded(r) and k in ('created_at', 'updated_at'))} for r in rows]  # noqa: E731
        got, exp = strip(got), strip(exp)
    if got != exp:
        bad = next((i for i, (a, b) in enumerate(zip(got, exp)) if a != b), None)
        detail = ''
        if bad is not None:
            detail = ' | ' + ', '.join(f'{k}: {got[bad].get(k)!r:.60} ≠ {exp[bad].get(k)!r:.60}' for k in exp[bad] if got[bad].get(k) != exp[bad].get(k))
        check(False, f'{t}: строки не совпали ({len(got)} из {len(exp)}){detail}')
check(fails == 0, 'все %d таблиц после restore совпали с исходной базой 1:1 (текст, JSON, байты, даты, NULL)' % len(backup.TABLES))
check(dump('k_episodes', 'created_at, id')[0]['meta'].get('timeline') == tl, 'timeline выпуска перенесён как был (без лишней отметки «сейчас»)')
res2 = backup.restore(data)
check(sum(res2['added'].values()) == 0, 'повторный restore ничего не добавил (без дублей)')
db.x("INSERT INTO studio_audit (workspace_id, actor, action) VALUES ('main', 'test', 'после восстановления')")
db.x("INSERT INTO studio_claude_tasks (title) VALUES ('после восстановления')")
check(True, 'новые строки после restore встают без конфликта id (счётчики сдвинуты)')
db.x("INSERT INTO k_episodes (id, status, meta) VALUES ('после-restore', 'new', '{}')")
check(len(db.q1("SELECT meta FROM k_episodes WHERE id = 'после-restore'")['meta'].get('timeline') or []) == 1,
      'учёт этапов выпуска после restore снова работает')

# 4) check() на «настоящих» данных: база не меняется
use('bk_src')
n_before = {t: db.q1(f'SELECT count(*) AS n FROM {t}')['n'] for t, _, _ in backup.TABLES}
r = backup.check()
check(r['ok'] and r['tables'] == len(backup.TABLES) and r['fits_telegram'], 'check(): заливка во временные таблицы 1:1, без дублей: %s' % (r['problems'] or 'проблем нет'))
check(n_before == {t: db.q1(f'SELECT count(*) AS n FROM {t}')['n'] for t, _, _ in backup.TABLES}, 'check() базу не изменил')
db.x("CREATE TABLE studio_zz_new (id INT PRIMARY KEY)")
r = backup.check()
check(r['unknown'] == ['studio_zz_new'], 'новая таблица вне копии видна: %s' % r['unknown'])
db.x("DROP TABLE studio_zz_new")
db.x("UPDATE k_episodes SET script = %s::jsonb WHERE id = (SELECT min(id) FROM k_episodes)", (json.dumps({'t': 'а\u0000б'.replace('\u0000', '')}),))
check(backup.check()['ok'], 'check() после правки данных — снова ок')

# 5) прежний файл .json (малая копия n8n, запасной ход) заливается
old = json.loads(db.q1(backup.export_sql())['backup'])
check(set(old['tables']) == {t for t, _, _ in backup.CORE}, 'малая копия (запрос n8n) — только основные таблицы')
fresh('bk_dst')
use('bk_dst', lazy=False)
res = backup.restore(backup.load(json.dumps(old, ensure_ascii=False).encode()))
check(res['added']['k_episodes'] == len(src['k_episodes']) and not res['skipped'], 'прежний .json восстанавливается')

db.close()
print('\nИТОГ:', 'всё ОК' if not fails else f'ошибок: {fails}')
sys.exit(1 if fails else 0)
