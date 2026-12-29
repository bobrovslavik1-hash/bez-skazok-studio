"""Копия базы Студии и конвейера: выгрузка в JSON (сжатый gzip) и восстановление.

Каждую ночь в 03:40 n8n присылает копию файлом в Telegram от бота конвейера, без звука —
воркфлоу «💾 Бэкап: база — каждую ночь, воркфлоу — по субботам». С 12.12 он берёт ПОЛНУЮ копию у Студии
(GET http://studio:8000/internal/backup/…, ключ сервера монтажа) — это export_gz() отсюда, файл bez-skazok-db_ГГГГ-ММ-ДД.json.gz.
Запасной ход: если Студия не ответила — прежний узел «Копия базы» (Postgres) шлёт малую копию (CORE, текст запроса —
python -m app.backup sql). Менять TABLES можно без правки n8n: полная копия собирается здесь.

В копию НЕ входят (EXCLUDED): ключи сервисов (key:*), пароли Студии, служебные очереди и отметки, замеры сервера,
копии процессов до правок, кадры для разбора видео и собранные материалы k_items (источники соберут заново).
Поэтому файл можно хранить где угодно. Новая таблица, которой нет ни в TABLES, ни в EXCLUDED, видна в подписи файла
(«вне копии») и в проверке backup_check — её нужно дописать в один из списков.

На сервере (в /opt/n8n):
  восстановить:  docker compose exec -T studio python -m app.backup restore < bez-skazok-db_2026-12-12.json.gz
  выгрузить:     docker compose exec -T studio python -m app.backup export > копия.json.gz
  проверить:     docker compose exec -T studio python -m app.backup check
Восстановление ничего не затирает: строки, которые уже есть в базе, остаются как были, добавляются недостающие.
Понимает и сжатый файл (.json.gz), и прежний (.json). Перед заливкой само создаёт таблицы модулей Студии, которых ещё нет.
После восстановления на новом сервере: пароль Студии задаётся при установке, ключ Apify — заново в Настройках.
"""
import datetime as dt
import gzip
import importlib
import io
import json
import sys

from . import db

FORMAT = 'bez-skazok-backup'
VERSION = 1
MAX_GZ = 45 * 1024 * 1024   # бот Telegram отправляет файлы до 50 МБ; больше — n8n уходит на запасной ход (малая копия)
KEEP_GRAPHS = 10            # графы процессов n8n в копии — только у 10 последних версий (у остальных пометка pruned, как в Студии)
NOTE = 'Копия базы Студии и конвейера. Ключей, паролей и собранных материалов внутри нет.'

# (таблица, какие строки берём, порядок). Порядок списка = порядок восстановления. Порядок строк включает ключ таблицы.
CORE = [
    ('studio_workspaces', 'TRUE', 'id'),
    ('studio_settings', "left(x.key, 4) <> 'key:'", 'workspace_id, key'),  # без ключей сервисов
    ('studio_sources', 'TRUE', 'id'),
    ('studio_balance', 'TRUE', 'id'),
    ('studio_costs', 'TRUE', 'at, execution_id, node, run_index'),
    ('studio_audit', 'TRUE', 'id'),
    ('studio_texts', 'TRUE', 'id'),  # свои тексты для суфлёра
    ('studio_directions', 'TRUE', 'workspace_id, sort, id'),  # настройки направлений (раньше — Google-таблица)
    ('studio_accounts', 'TRUE', 'workspace_id, credential_id'),  # подписи и ссылки подключений (сами входы — в n8n)
    ('k_episodes', 'TRUE', 'created_at, id'),
    ('k_inserts', 'TRUE', 'episode_id, marker'),
    ('k_files', 'TRUE', 'seen_at, drive_file_id'),
]
# (12.12) аналитика, память выпусков, журнал задач и версии — то, что нельзя собрать заново
EXTRA = [
    ('k_steps', 'TRUE', 'episode_id, step'),  # шаги выпусков: сколько длился каждый, попытки, сбои (22.12)
    ('studio_assets', 'TRUE', 'workspace_id, key'),                    # свои картинки оформления
    ('studio_speech_lists', 'TRUE', 'direction_id'),                   # свои списки слов (мои / пропускать / скрытые)
    # статистика площадок и ранние замеры
    ('studio_stats', 'TRUE', 'workspace_id, episode_id, platform'),
    ('studio_stats_eps', 'TRUE', 'workspace_id, episode_id'),
    ('studio_stats_daily', 'TRUE', 'workspace_id, day, episode_id, platform'),
    ('studio_stats_early', 'TRUE', 'workspace_id, episode_id, platform, item, age_min'),
    ('studio_stats_yt', 'TRUE', 'workspace_id, video_id, kind, day'),  # CTR, удержание, трафик YouTube
    ('studio_stats_cuts', 'TRUE', 'workspace_id, video_id'),            # нарезки из длинных: числа и доступ (29.12)
    ('studio_stats_cuts_daily', 'TRUE', 'workspace_id, day, video_id'),
    ('studio_followers', 'TRUE', 'workspace_id, day, direction_id, platform'),
    ('studio_daybook', 'TRUE', 'workspace_id, day, direction_id, kind'),
    ('studio_tg_daily', 'TRUE', 'workspace_id, day, direction_id'),
    ('studio_tg_invites', 'TRUE', 'workspace_id, link'),
    ('studio_go_links', 'TRUE', 'workspace_id, code'),                 # воронка: ссылки /go/ и переходы
    ('studio_go_hits', 'TRUE', 'id'),
    ('studio_funnel', 'TRUE', 'id'),
    ('studio_comments', 'TRUE', 'workspace_id, platform, id'),
    ('studio_speech', 'TRUE', 'episode_id'),                           # голос: темп, паразиты, высота
    ('studio_words_emo', 'TRUE', 'workspace_id, h'),
    ('studio_say', 'TRUE', 'workspace_id, w'),                         # ударения для суфлёра (29.12)
    ('studio_video_review', 'TRUE', 'id'),
    ('studio_media', 'TRUE', 'id'),                                    # медиатека: паспорта роликов и фото (23.12)
    ('studio_people', 'TRUE', 'id'),                                   # реестр людей: имена, должности, метки (23.12)
    ('studio_competitors', 'TRUE', 'workspace_id, id'),
    ('studio_comp_videos', 'TRUE', 'workspace_id, video_id'),
    ('studio_comp_snaps', 'TRUE', 'workspace_id, video_id, day'),
    ('studio_alerts', 'TRUE', 'id'),
    # память выпусков
    ('studio_passports', 'TRUE', 'script_id'),
    ('studio_memory_holds', 'TRUE', 'id'),
    # эксперименты, A/B, отчёты и советы
    ('studio_experiments', 'TRUE', 'id'),
    ('studio_experiment_marks', 'TRUE', 'experiment_id, episode_id'),
    ('studio_ab_tests', 'TRUE', 'id'),
    ('studio_reports', 'TRUE', 'id'),
    ('studio_strategy_recs', 'TRUE', 'id'),
    # журнал задач Claude и версии конвейера
    ('studio_claude_tasks', 'TRUE', 'id'),
    ('studio_claude_steps', 'TRUE', 'id'),
    ('studio_versions', 'TRUE', 'id'),
    ('studio_layout_presets', 'TRUE', 'workspace_id, name, version'),   # 18.12 задача 68: пресеты кадра коротких новостей с версиями
    ('studio_version_events', 'TRUE', 'id'),
    ('studio_flow_state', 'TRUE', 'flow_id'),   # 23.12 задача 80: какие процессы ведёт Студия и их память между запусками
    # память ИИ-бота в n8n (узел Postgres Chat Memory) — таблицу создаёт n8n, не Студия
    ('n8n_chat_histories', 'TRUE', 'id'),
]
TABLES = CORE + EXTRA
# таблицы, которые создаёт не Студия: на новом сервере restore создаёт их сам (схема n8n Postgres Chat Memory)
FOREIGN_DDL = {
    'n8n_chat_histories': 'CREATE TABLE IF NOT EXISTS n8n_chat_histories (id SERIAL PRIMARY KEY, session_id VARCHAR(255) NOT NULL, message JSONB NOT NULL)',
}
# поля, которые в копии заменяются (большое и не нужное для восстановления): добавка к строке (jsonb)
OVERRIDE = {
    'studio_versions': ("CASE WHEN x.n8n IS NULL OR x.n8n ? 'pruned' OR x.num > (SELECT max(v.num) FROM studio_versions v "
                        f"WHERE v.workspace_id = x.workspace_id) - {KEEP_GRAPHS} THEN '{{}}'::jsonb "
                        "ELSE '{\"n8n\": {\"pruned\": true}}'::jsonb END"),
}
# сознательно не входят — с причиной (видно в проверке)
EXCLUDED = {
    'studio_users': 'пароли Студии — задаются при установке',
    'studio_outbox': 'очередь сообщений в Telegram',
    'studio_scan': 'служебные отметки, какие запуски n8n уже просмотрены',
    'studio_metrics': 'замеры нагрузки сервера (хранятся 45 дней)',
    'studio_n8n_backups': 'копии процессов до правок (сами процессы — в субботнем файле и в 10 последних версиях)',
    'studio_review_frames': 'кадры для разбора видео (рабочий материал Gemini)',
    'studio_media_thumbs': 'миниатюры медиатеки — паспорта и ссылки в копии, картинки появятся заново',
    'k_items': 'собранные материалы источников — соберутся заново',
    'studio_flow_runs': 'запуски движка процессов (хранятся 3–14 дней)',
    'studio_flow_nodes': 'выходы узлов этих запусков',
    'studio_host_backups': 'копии секретов и процессов n8n (18.12, Главный план 4.2) — сами уходят в Telegram каждую ночь',
}
# модули Студии, которые создают свои таблицы при первом обращении: на новом сервере их нужно создать до заливки
LAZY = ('analyst', 'monthpack', 'words', 'funnel', 'peers', 'tgdeep', 'video_review', 'alerts', 'competitors', 'comments', 'flow.store', 'cuts')


def _ensure_all() -> list:
    errs = []
    for m in LAZY:
        try:
            importlib.import_module('app.' + m).ensure()
        except Exception as e:  # noqa: BLE001 — копия важнее одного модуля
            errs.append(f'{m}: {e}'[:200])
    return errs


def _order(order: str) -> str:
    return ', '.join('x.' + c.strip() for c in order.split(','))


def _table_sql(t: str, where: str, order: str) -> str:
    """Одна таблица → массив JSON строк (текст) и их число."""
    if t in OVERRIDE:
        return (f"SELECT coalesce(jsonb_agg(to_jsonb(x) || ({OVERRIDE[t]}) ORDER BY {_order(order)})::text, '[]') AS j, count(*)::int AS n "
                f"FROM {t} x WHERE {where}")
    return f"SELECT coalesce(json_agg(x ORDER BY {_order(order)})::text, '[]') AS j, count(*)::int AS n FROM {t} x WHERE {where}"


def _tables_now(c) -> set:
    return {r['n'] for r in c.execute("SELECT tablename AS n FROM pg_tables WHERE schemaname = current_schema()").fetchall()}


def coverage() -> dict:
    """Какие таблицы базы в копии, какие сознательно нет, какие новые (ни там, ни там)."""
    with db.pool.connection() as c:
        have = _tables_now(c)
    known = {t for t, _, _ in TABLES}
    return {'in_backup': sorted(known & have), 'missing': sorted(known - have),
            'excluded': {t: why for t, why in EXCLUDED.items() if t in have},
            'unknown': sorted(have - known - set(EXCLUDED))}


def export_gz() -> tuple:
    """Полная копия одним снимком базы (REPEATABLE READ), сразу в gzip. → (байты .json.gz, сводка)."""
    _ensure_all()
    buf = io.BytesIO()
    info = {'tables': {}, 'missing': [], 'raw_bytes': 0}
    with gzip.GzipFile(fileobj=buf, mode='wb', compresslevel=6, mtime=0) as gz:
        def w(s: str) -> None:
            b = s.encode('utf-8')
            gz.write(b)
            info['raw_bytes'] += len(b)

        with db.pool.connection() as c, c.transaction():
            c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
            have = _tables_now(c)
            info['created_at'] = c.execute('SELECT now() AS t').fetchone()['t'].isoformat()
            head = {'format': FORMAT, 'version': VERSION, 'created_at': info['created_at'], 'note': NOTE}
            w(json.dumps(head, ensure_ascii=False)[:-1] + ', "tables": {')
            first = True
            for t, where, order in TABLES:
                if t not in have:
                    info['missing'].append(t)
                    continue
                r = c.execute(_table_sql(t, where, order)).fetchone()
                w(('' if first else ', ') + json.dumps(t) + ': ' + r['j'])
                info['tables'][t] = r['n']
                first = False
            known = {t for t, _, _ in TABLES}
            info['unknown'] = sorted(have - known - set(EXCLUDED))
        w('}, "counts": ' + json.dumps(info['tables']) + ', "skipped": ' + json.dumps(info['missing']) + '}')
    data = buf.getvalue()
    info.update(gz_bytes=len(data), rows=sum(info['tables'].values()),
                episodes=info['tables'].get('k_episodes', 0), sources=info['tables'].get('studio_sources', 0))
    return data, info


def export() -> dict:
    return json.loads(gzip.decompress(export_gz()[0]))


def export_sql(tables=None) -> str:
    """Малая копия одним запросом (запасной ход в n8n, узел «Копия базы»): только CORE. json_build_object — не больше 50 таблиц."""
    tables = tables or CORE
    parts = ',\n    '.join(f"'{t}', (SELECT coalesce(json_agg(x ORDER BY {_order(order)}), '[]'::json) FROM {t} x WHERE {where})"
                           for t, where, order in tables)
    return ("SELECT b.backup, octet_length(b.backup) AS bytes,\n"
            "  (SELECT count(*) FROM studio_sources)::int AS sources, (SELECT count(*) FROM k_episodes)::int AS episodes, "
            "(SELECT count(*) FROM studio_costs)::int AS costs\n"
            "FROM (SELECT json_build_object('format', '" + FORMAT + "', 'version', " + str(VERSION) + ", 'created_at', now(),\n"
            "  'note', '" + NOTE + "',\n"
            "  'tables', json_build_object(\n    " + parts + ")\n)::text AS backup) b")


def load(raw: bytes) -> dict:
    """Файл копии (.json.gz или .json) → словарь."""
    if raw[:2] == b'\x1f\x8b':
        raw = gzip.decompress(raw)
    return json.loads(raw.decode('utf-8-sig'))


def _check_format(data) -> None:
    if not isinstance(data, dict) or data.get('format') != FORMAT:
        raise ValueError('Это не копия базы «Без сказок»')
    if int(data.get('version') or 0) > VERSION:
        raise ValueError('Копия сделана более новой версией Студии — сначала обнови Студию')


def _insert_all(c, tables: dict, seq: bool = True) -> tuple:
    """Залить строки во все таблицы (ON CONFLICT DO NOTHING). seq — сдвинуть счётчики id после вставки с готовыми id."""
    added, skipped = {}, []
    for name, _, _ in TABLES:
        rows = tables.get(name) or []
        if not rows:
            added[name] = 0
            continue
        if not c.execute('SELECT to_regclass(%s) IS NOT NULL AS ok', (name,)).fetchone()['ok']:
            skipped.append(name)  # например, конвейер ещё не установлен
            continue
        att = c.execute("SELECT attname, pg_get_expr(d.adbin, d.adrelid) AS def FROM pg_attribute a "
                        "LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum "
                        "WHERE a.attrelid = to_regclass(%s) AND a.attnum > 0 AND NOT a.attisdropped ORDER BY a.attnum", (name,)).fetchall()
        keys = set().union(*(r.keys() for r in rows))
        cols = ', '.join('"%s"' % a['attname'] for a in att if a['attname'] in keys)  # колонки, которые есть и в копии, и в базе
        cur = c.execute(f'INSERT INTO {name} ({cols}) SELECT {cols} FROM json_populate_recordset(NULL::{name}, %s::json) '
                        'ON CONFLICT DO NOTHING', (json.dumps(rows, ensure_ascii=False),))
        added[name] = cur.rowcount
        if seq:
            for a in att:
                if a['def'] and a['def'].startswith('nextval(') and a['attname'] in keys:
                    c.execute(f"SELECT setval(pg_get_serial_sequence(%s, %s), GREATEST((SELECT coalesce(max(\"{a['attname']}\"), 0) FROM {name}), 1))",
                              (name, a['attname']))
    return added, skipped


def restore(data: dict) -> dict:
    """Залить копию в базу одной транзакцией. Возвращает, сколько строк добавлено в каждую таблицу."""
    _check_format(data)
    _ensure_all()  # на новом сервере таблицы модулей ещё не созданы
    with db.pool.connection() as c, c.transaction():
        c.execute("SET LOCAL studio.restore = '1'")  # учёт этапов выпуска (триггер k_episodes) не дописывает «сейчас» в timeline
        for t, ddl in FOREIGN_DDL.items():
            if (data.get('tables') or {}).get(t):
                c.execute(ddl)
        added, skipped = _insert_all(c, data.get('tables') or {})
    return {'added': added, 'skipped': skipped, 'created_at': data.get('created_at')}


def check() -> dict:
    """Проверка на настоящих данных, без изменений в базе: полная выгрузка → сжатый файл → распаковка → заливка во временные
    копии таблиц (транзакция откатывается) → те же строки 1:1; повторная заливка ничего не добавляет."""
    t0 = dt.datetime.now(dt.timezone.utc)
    gz, info = export_gz()
    data = load(gz)
    tables = data['tables']
    res = {'ok': True, 'gz_mb': round(len(gz) / 1048576, 2), 'raw_mb': round(info['raw_bytes'] / 1048576, 2),
           'fits_telegram': len(gz) <= MAX_GZ, 'tables': len(tables), 'rows': info['rows'], 'per_table': info['tables'],
           'problems': [], 'missing': info['missing'], 'unknown': info['unknown'], 'excluded': EXCLUDED}
    with db.pool.connection() as c, c.transaction(force_rollback=True):
        schema = c.execute('SELECT current_schema() AS s').fetchone()['s']
        for name in tables:
            c.execute(f'CREATE TEMP TABLE {name} (LIKE {schema}.{name} INCLUDING DEFAULTS INCLUDING CONSTRAINTS INCLUDING INDEXES) ON COMMIT DROP')
        added, skipped = _insert_all(c, tables, seq=False)
        again, _ = _insert_all(c, tables, seq=False)
        for t, where, order in TABLES:
            if t not in tables:
                continue
            n = len(tables[t])
            if added.get(t, 0) != n:
                res['problems'].append(f'{t}: в файле {n}, залилось {added.get(t, 0)}')
            if again.get(t, 0):
                res['problems'].append(f'{t}: повторная заливка добавила {again[t]} (дубли)')
            back = json.loads(c.execute(_table_sql(t, where, order)).fetchone()['j'])
            if back != tables[t]:
                diff = next((i for i, (a, b) in enumerate(zip(back, tables[t])) if a != b), min(len(back), len(tables[t])))
                res['problems'].append(f'{t}: после заливки строки не совпали (первое отличие — строка {diff})')
        if skipped:
            res['problems'].append('не нашлись таблицы: ' + ', '.join(skipped))
    if not res['fits_telegram']:
        res['problems'].append(f'сжатый файл {res["gz_mb"]} МБ — больше лимита Telegram (n8n пришлёт малую копию)')
    res['ok'] = not res['problems']
    res['seconds'] = round((dt.datetime.now(dt.timezone.utc) - t0).total_seconds(), 1)
    return res


def file_name(at: dt.datetime | None = None) -> str:
    from zoneinfo import ZoneInfo
    at = at or dt.datetime.now(dt.timezone.utc)
    return 'bez-skazok-db_%s.json.gz' % at.astimezone(ZoneInfo('Europe/Sofia')).strftime('%Y-%m-%d')


def main(argv: list) -> int:
    cmd = argv[1] if len(argv) > 1 else ''
    if cmd == 'sql':
        print(export_sql())
        return 0
    if cmd not in ('export', 'restore', 'check'):
        print(__doc__)
        return 1
    db.init()
    try:
        if cmd == 'export':
            gz, info = export_gz()
            sys.stdout.buffer.write(gz)
            print(f'таблиц {len(info["tables"])}, строк {info["rows"]}, {info["gz_bytes"] // 1024} КБ сжато', file=sys.stderr)
            return 0
        if cmd == 'check':
            res = check()
            print(json.dumps({k: v for k, v in res.items() if k not in ('per_table', 'excluded')}, ensure_ascii=False, indent=1))
            return 0 if res['ok'] else 2
        raw = open(argv[2], 'rb').read() if len(argv) > 2 else sys.stdin.buffer.read()
        res = restore(load(raw))
        print('Копия от', res['created_at'])
        for t, n in res['added'].items():
            print(f'  {t}: добавлено {n}')
        if res['skipped']:
            print('  нет в базе, пропущено:', ', '.join(res['skipped']))
        return 0
    finally:
        db.close()


if __name__ == '__main__':
    sys.exit(main(sys.argv))
