"""Уборка после публикации (05.12, по просьбе Алекса; переключатель направления «Уборка после публикации», fx_tidy).

Выпуск опубликован — на сервере ему больше не нужны запись (4K, лёгкая копия, звук) и куски для быстрой пересборки,
а заменённые пересборки той же записи (тот же файл на Диске) не нужны совсем. Раньше К6 убирал запись только у
опубликованного выпуска, а «Пересобрать» держит ту же запись жёсткими ссылками в заменённых папках — ~10 ГБ висели 7 дней.
Что остаётся: готовое видео опубликованного выпуска, версия для Facebook и шортсы — 7 дней (их берут Facebook, Threads,
Telegram и перезаливка), дальше — ночная уборка К7. Строки выпусков в базе (история, статистика, расходы) не трогаем.
Записи на Google Диске не трогаем. Раз в 10 минут; итог — meta.tidy у опубликованного выпуска (второй раз не делается)."""
import datetime as dt
import logging
import os
import time

import httpx
from psycopg.types.json import Jsonb

from . import config, db

log = logging.getLogger('studio.tidy')
EVERY_SEC = 600
SIBLING_ST = ('superseded', 'error', 'cancelled')   # заменённые, упавшие и отменённые попытки той же записи
FRESH_DAYS = 8                                        # опубликованные за последние дни (старше — уже убрал К7)


def _on(direction_id: str) -> bool:
    """Переключатель направления; не прочитать — включено (уборка только того, что точно не нужно)."""
    try:
        r = db.q1('SELECT fx_tidy FROM studio_directions WHERE id = %s', (direction_id or 'news',))
        return not r or str(r.get('fx_tidy') or 'TRUE').upper() != 'FALSE'
    except Exception as e:  # noqa
        log.warning('fx_tidy %s: %s', direction_id, e)
        return True


def _exists(eid: str) -> bool:
    return os.path.isdir(os.path.join(config.MEDIA_DIR, eid))


def _trim(body: dict) -> int:
    r = httpx.post(config.WORKER_URL + '/trim', json=body, headers={'X-Worker-Key': config.WORKER_KEY}, timeout=300)
    d = r.json() if r.headers.get('content-type', '').startswith('application/json') else {}
    if r.status_code != 200 or not d.get('ok'):
        raise RuntimeError('сервер монтажа: %s' % (d.get('error') or r.status_code))
    return int(d.get('freed_mb') or 0)


def run_once() -> list:
    """Один проход: что убрали (для журнала и проверки)."""
    if not (config.WORKER_KEY and db.table_exists('k_episodes')):
        return []
    done = []
    pubs = db.q("""SELECT id, direction_id, drive_file_id FROM k_episodes
        WHERE status = 'published' AND mode NOT IN ('sources', 'topic') AND updated_at > now() - make_interval(days => %s)
          AND coalesce(meta->>'tidy_at', '') = '' ORDER BY updated_at""", (FRESH_DAYS,))
    for p in pubs:
        if not _on(p['direction_id']):
            continue
        freed, folders, errs = 0, [], []
        try:
            if _exists(p['id']):   # сам выпуск: запись (если К6 не успел) и куски пересборки; видео, Facebook, шортсы — остаются
                freed += _trim({'episode_id': p['id'], 'delete_raw': True, 'delete_chunks': True})
            sibs = db.q('SELECT id, status FROM k_episodes WHERE drive_file_id = %s AND id <> %s AND status = ANY(%s)',
                        (p['drive_file_id'], p['id'], list(SIBLING_ST))) if p.get('drive_file_id') else []
            for s in sibs:
                if _exists(s['id']):
                    freed += _trim({'episode_id': s['id'], 'delete_all': True})
                    folders.append(s['id'])
        except (httpx.HTTPError, RuntimeError, ValueError) as e:
            errs.append(str(e)[:200])
        if errs:   # сервер монтажа не ответил — попробуем в следующий проход
            log.warning('уборка после публикации %s: %s', p['id'], errs[0])
            continue
        info = {'tidy_at': dt.datetime.now(dt.timezone.utc).isoformat(), 'tidy': {'folders': folders, 'freed_mb': freed}}
        db.x("UPDATE k_episodes SET meta = coalesce(meta, '{}'::jsonb) || %s WHERE id = %s", (Jsonb(info), p['id']))
        db.audit('studio', 'tidy_published', {'id': p['id'], 'folders': folders, 'freed_mb': freed})
        log.info('уборка после публикации %s: папок заменённых %d, освобождено ~%d МБ', p['id'], len(folders), freed)
        done.append({'id': p['id'], 'folders': folders, 'freed_mb': freed})
    return done


def loop() -> None:
    time.sleep(90)   # после запуска Студии — не сразу
    while True:
        try:
            run_once()
        except Exception as e:  # уборка не должна ронять Студию
            log.warning('уборка после публикации: %s', e)
        time.sleep(EVERY_SEC)
