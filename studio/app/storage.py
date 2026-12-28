"""Хранилище (05.12): что и сколько лежит на сервере, что когда убирается и где риск — без входа на сервер.

Числа:
- сервер монтажа GET /storage — папки выпусков по видам файлов: запись 4K (orig), лёгкая копия (raw), звук, готовое видео,
  куски для пересборки, шортсы, вставки; жёсткие ссылки (пересборка берёт ту же запись) считаются один раз;
- база — размер каждой базы на сервере Postgres и самые большие таблицы;
- хост — update.sh раз в час пишет studio_settings 'host:storage': диск, Docker (образы, кэш сборки, тома), логи контейнеров.
Только чтение: ничего не удаляет. Правила уборки (кто, что и когда удаляет) — RULES ниже, в отчёте рядом с числами."""
import datetime as dt
import logging
import re

import httpx

from . import config, db, inventory

log = logging.getLogger('studio.storage')
GB = 1073741824.0
# кто, что и когда убирает (сверено с кодом 05.12)
RULES = [
    'К7 «Уборка» каждую ночь 04:30: папка выпуска целиком — если ни один файл в ней не менялся 7 дней; запись 4K, лёгкая копия, '
    'звук и куски пересборки — через 7 дней (raw_days); k_items (материалы источников) — старше 30 дней; зависшие выпуски (>6 ч) — «ошибка».',
    'К6 после публикации убирает запись выпуска (orig/raw/audio) в его папке; Студия (tidy.py, fx_tidy, с 05.12) раз в 10 мин — ещё куски '
    'пересборки опубликованного выпуска и заменённые пересборки той же записи целиком. С 12.12 ещё: Facebook вышел — копия для Facebook '
    '(final_fb.mp4); все записи сценария опубликованы/заменены — папка вставок сценария; заменённый сценарий — через сутки. '
    'Готовое видео и шортсы — 7 дней (К7).',
    'Репетиции Claude — через 2 часа после «убрать» (забытые — через сутки), отменённая запись — через двое суток: папка целиком (tidy.run_trials, 28.12).',
    'Студия «Удалить» у выпуска — папка выпуска целиком и строки в базе (только по нажатию).',
    'Студия: замеры сервера studio_metrics — 45 дней. Сервер монтажа: задачи старше 7 дней (jobs.json).',
    'Docker (update.sh): кэш сборки старше суток — раз в сутки, а сверх 4 ГБ — раз в час (28.12); образы без контейнеров — раз в сутки, когда прошла неделя после обновления n8n (28.12); логи контейнеров — до 3×20 МБ (после пересоздания контейнера). Замер — раз в час.',
    'Не убирается само: исходники на Google Диске, выпуски и сценарии в базе, расходы, статистика, журнал действий, очередь сообщений.',
]


def _worker() -> dict | None:
    if not config.WORKER_KEY:
        return None
    try:
        r = httpx.get(config.WORKER_URL + '/storage', headers={'X-Worker-Key': config.WORKER_KEY}, timeout=90)
        return r.json() if r.status_code == 200 else {'error': 'сервер монтажа ответил %d' % r.status_code}
    except (httpx.HTTPError, ValueError) as e:
        return {'error': 'сервер монтажа не ответил: %s' % e.__class__.__name__}


def _gb(b) -> float:
    return round(float(b or 0) / GB, 2)


def _db() -> dict:
    out = {}
    try:
        out['databases'] = [{'name': r['datname'], 'gb': _gb(r['b'])} for r in
                            db.q('SELECT datname, pg_database_size(datname) AS b FROM pg_database WHERE NOT datistemplate ORDER BY 2 DESC')]
    except Exception as e:  # прав на чужие базы может не быть — тогда только своя
        log.warning('размер баз: %s', e)
        r = db.q1('SELECT current_database() AS n, pg_database_size(current_database()) AS b')
        out['databases'] = [{'name': r['n'], 'gb': _gb(r['b'])}] if r else []
    out['tables'] = [{'name': r['n'], 'mb': round(float(r['b']) / 1048576, 1), 'rows': max(0, int(r['rows'] or 0))} for r in db.q(
        """SELECT c.relname AS n, pg_total_relation_size(c.oid) AS b, c.reltuples::bigint AS rows FROM pg_class c
           JOIN pg_namespace s ON s.oid = c.relnamespace WHERE c.relkind = 'r' AND s.nspname = 'public'
           ORDER BY pg_total_relation_size(c.oid) DESC LIMIT 15""")]
    return out


def _day(eid: str) -> str:
    m = re.search(r'-(\d{8})-', eid or '')
    return m.group(1) if m else ''


def report() -> dict:
    """Отчёт для MCP (storage_report): сервер монтажа, база, хост, правила уборки и риски."""
    now = dt.datetime.now(dt.timezone.utc)
    w = _worker() or {}
    eps = w.get('episodes') or []
    st = {}
    if eps and db.table_exists('k_episodes'):
        st = {r['id']: r for r in db.q("""SELECT id, status, mode, youtube_id IS NOT NULL AS on_yt, updated_at FROM k_episodes WHERE id = ANY(%s)""",
                                       ([e['id'] for e in eps],))}
    rows, per_day = [], {}
    for e in eps:
        r = st.get(e['id']) or {}
        age = (now.timestamp() - float(e.get('mtime') or 0)) / 86400.0
        rows.append({'id': e['id'], 'status': r.get('status') or ('служебная' if e['id'].startswith('_') else 'нет в базе'),
                     'own_gb': _gb(e.get('own')), 'shared_gb': _gb(e.get('shared')), 'age_days': round(age, 1),
                     'cat_gb': {k: _gb(v) for k, v in sorted((e.get('cat') or {}).items(), key=lambda x: -x[1]) if v > 5 * 1048576}})
        if _day(e['id']):
            per_day[_day(e['id'])] = per_day.get(_day(e['id']), 0.0) + float(e.get('own') or 0)
    rows.sort(key=lambda x: -x['own_gb'])
    host = db.get_setting('host:storage') or None
    out = {'at': now.isoformat(), 'rules': RULES, 'database': _db(), 'host': host}
    if w.get('error'):
        out['worker_error'] = w['error']
    disk = w.get('disk') or (host or {}).get('disk') or {}
    out['disk_gb'] = {'total': _gb(disk.get('total')), 'used': _gb(disk.get('used')), 'free': _gb(disk.get('free'))}
    out['media'] = {'total_gb': _gb(w.get('media_bytes')), 'by_kind_gb': {k: _gb(v) for k, v in sorted((w.get('by_cat') or {}).items(), key=lambda x: -x[1])},
                    'per_day_gb': {k: _gb(v) for k, v in sorted(per_day.items())}, 'folders': rows[:40], 'state_mb': round(float(w.get('state_bytes') or 0) / 1048576, 1),
                    'tmp_mb': round(float(w.get('tmp_bytes') or 0) / 1048576, 1)}
    # риски простыми словами
    risks = []
    days = [v for v in per_day.values() if v > 0]
    if days and disk.get('total'):
        avg = sum(days) / len(days)
        week = avg * 7
        out['media']['avg_day_gb'] = _gb(avg)
        out['media']['week_at_this_pace_gb'] = _gb(week)
        if week > float(disk.get('free') or 0) + float(w.get('media_bytes') or 0) - 10 * GB:
            risks.append('Если выпуск каждый день, неделя записей (%.0f ГБ при нынешнем темпе) не помещается в свободное место — '
                         'уборка через 7 дней не успеет.' % (week / GB))
    linked = [r for r in rows if r['shared_gb'] >= 1 and r['status'] in ('superseded', 'error', 'cancelled')]
    if linked:
        risks.append('Заменённые пересборки держат запись (%s) — уберутся уборкой после публикации (если выпуск опубликован и fx_tidy включён).'
                     % ', '.join(r['id'] for r in linked[:4]))
    old = [r for r in rows if r['age_days'] > 7.5 and not r['id'].startswith('_') and r['own_gb'] + r['shared_gb'] >= 0.01]  # пустые папки (x, probe) — не риск
    if old:
        risks.append('Есть папки старше 7 дней — ночная уборка их не убрала: %s.' % ', '.join(r['id'] for r in old[:5]))
    if disk.get('free') and float(disk['free']) < 15 * GB:
        risks.append('Свободно меньше 15 ГБ — следующая запись 4K может не поместиться.')
    if host:
        dang = int(host.get('dangling_images') or 0)
        if dang > 5:
            risks.append('Неиспользуемых образов Docker: %d — сами не убираются (каждое обновление оставляет старый образ).' % dang)
        big = [x for x in host.get('logs') or [] if int(x.get('bytes') or 0) > 500 * 1048576]
        if big:
            risks.append('Большие логи контейнеров: %s — растут без ограничения.' % ', '.join(
                '%s %.1f ГБ' % (x['name'], int(x['bytes']) / GB) for x in big))
    else:
        risks.append('Нет отчёта хоста (update.sh пишет его раз в час) — образы, кэш сборки и логи Docker не видны.')
    out['risks'] = risks
    # 18.12 (Главный план 4.1): опись сервера коротко — версии, контейнеры, сервисы compose, имена переменных, тома, расписание,
    # безопасность и риски. Целиком по разделам — MCP server_inventory.
    try:
        out['inventory'] = inventory.brief()
    except Exception as e:  # опись — дополнение: её сбой не ломает отчёт о хранилище
        log.warning('опись сервера: %s', e)
        out['inventory'] = {'error': str(e)[:200]}
    return out
