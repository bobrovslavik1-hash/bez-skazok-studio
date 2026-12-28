"""Уборка после публикации (05.12, по просьбе Алекса; переключатель направления «Уборка после публикации», fx_tidy).

Выпуск опубликован — на сервере ему больше не нужны запись (4K, лёгкая копия, звук) и куски для быстрой пересборки,
а заменённые пересборки той же записи (тот же файл на Диске) не нужны совсем. Раньше К6 убирал запись только у
опубликованного выпуска, а «Пересобрать» держит ту же запись жёсткими ссылками в заменённых папках — ~10 ГБ висели 7 дней.
Что остаётся: готовое видео опубликованного выпуска, версия для Facebook и шортсы — 7 дней (их берут Facebook, Threads,
Telegram и перезаливка), дальше — ночная уборка К7. Строки выпусков в базе (история, статистика, расходы) не трогаем.
Записи на Google Диске не трогаем. Раз в 10 минут; итог — meta.tidy у опубликованного выпуска (второй раз не делается).

12.12 (пункт 4 разбора «Аналитика», «исправь, почему место не чистим»): диск ел ~1,35 ГБ в день, из них после публикации лишнее —
копия для Facebook (out/final_fb.mp4, ~0,4 ГБ: обложка первой секундой; нужна раз, перезалив соберёт её заново из final.mp4)
и папка вставок сценария (~0,3 ГБ: вставки уже вшиты в готовое видео; описание вставок — в базе). Теперь:
- Facebook вышел → final_fb.mp4 убираем (сервер монтажа умеет с features 'trim_fb'; старый — ждём, не отмечаем);
- все записи сценария опубликованы или заменены (ни одна не ждёт монтажа/публикации) → папку сценария целиком;
- заменённый новым сценарий (status superseded) — папку целиком через сутки.
Готовое видео (final.mp4) и шортсы остаются 7 дней: из видео «Разбор видео по смыслу» берёт кадры на 2-й день, шортсы — Instagram.
Итог — meta.tidy2_at / meta.tidy2.

28.12 (задача 96, «не забывай все удалять с диска старое»): репетиции Claude лежали по гигабайту неделю — десять штук за три дня. Теперь run_trials():
репетиция убрана (rehearse_done) или закончилась больше TRIAL_H часов назад — её папки целиком; «Отменён» у обычной записи — через CANCEL_H часов.
Строки в базе остаются, запись на Диске не трогаем: понадобится — скачается заново."""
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
SCRIPT_MODES = ('sources', 'topic')                   # сценарии (у них папка — только вставки)
SCRIPT_BUSY = ('published', 'superseded', 'error', 'cancelled', 'deleted')   # записи сценария, которым вставки уже не нужны
OLD_SCRIPT_H = 24                                     # заменённый сценарий — убрать через сутки
TRIAL_H, TRIAL_MAX_H, CANCEL_H = 2, 24, 48            # репетиция убрана — через 2 ч (успеть разобрать), забыли убрать — через сутки; отменённая запись — через двое
_FEAT = {'at': 0.0, 'set': None}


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


def _features() -> set:
    """Что умеет сервер монтажа (features из /health), помним 5 минут. Не ответил — пусто (ничего нового не делаем)."""
    now = time.time()
    if _FEAT['set'] is None or now - _FEAT['at'] > 300:
        try:
            h = httpx.get(config.WORKER_URL + '/health', headers={'X-Worker-Key': config.WORKER_KEY}, timeout=6).json()
            _FEAT['set'] = set(h.get('features') or [])
        except (httpx.HTTPError, ValueError, AttributeError):
            _FEAT['set'] = set()
        _FEAT['at'] = now
    return _FEAT['set']


def _fb_done(meta: dict) -> bool:
    soc = ((meta or {}).get('social') or {}).get('facebook') or {}
    pub = (((meta or {}).get('pub') or {}).get('published') or {}).get('facebook') or {}
    return bool(soc.get('ok') or pub.get('id'))


def run_after() -> list:
    """12.12, второй этап после публикации: копия для Facebook и папка вставок сценария; заменённые сценарии через сутки."""
    if not (config.WORKER_KEY and db.table_exists('k_episodes')):
        return []
    done = []
    feats = _features()
    pubs = db.q("""SELECT id, direction_id, meta FROM k_episodes
        WHERE status = 'published' AND mode NOT IN ('sources', 'topic') AND updated_at > now() - make_interval(days => %s)
          AND coalesce(meta->>'tidy_at', '') <> '' AND coalesce(meta->>'tidy2_at', '') = '' ORDER BY updated_at""", (FRESH_DAYS,))
    for p in pubs:
        if not _on(p['direction_id']):
            continue
        m = p.get('meta') or {}
        freed, parts, wait = 0, [], False
        try:
            fb_file = os.path.exists(os.path.join(config.MEDIA_DIR, p['id'], 'out', 'final_fb.mp4'))
            if fb_file and _fb_done(m):
                if 'trim_fb' in feats:
                    freed += _trim({'episode_id': p['id'], 'delete_fb': True})
                    parts.append('final_fb')
                else:
                    wait = True   # старый сервер монтажа не умеет — дождёмся обновления
            sid = m.get('script_id') or ''
            if sid and sid != p['id'] and _exists(sid):
                busy = db.q1("""SELECT count(*)::int AS n FROM k_episodes WHERE meta->>'script_id' = %s AND NOT (status = ANY(%s))""",
                             (sid, list(SCRIPT_BUSY)))
                st = db.q1('SELECT status, mode FROM k_episodes WHERE id = %s', (sid,))
                # (19.12) вставки длинных нужны коротким новостям того же дня (КН3 и стол коротких берут те же файлы): папка сценария
                # длинных ждёт, пока короткие по нему (за 48 ч) не опубликованы и не отменены. Коротких нет — как раньше
                short = db.q1("""SELECT count(*)::int AS n FROM k_episodes s WHERE s.mode = 'sources' AND s.script->'v'->>'from' = %s
                    AND s.status <> 'superseded' AND s.created_at > now() - interval '48 hours'
                    AND NOT EXISTS (SELECT 1 FROM k_episodes r WHERE r.meta->>'script_id' = s.id AND r.status = ANY(%s))""",
                              (sid, ['published', 'cancelled', 'deleted']))
                if short and short['n']:
                    busy = short
                if st and st.get('mode') in SCRIPT_MODES and not (busy and busy['n']):
                    freed += _trim({'episode_id': sid, 'delete_all': True})
                    parts.append(sid)
                elif busy and busy['n']:
                    wait = True   # по сценарию ещё идёт другая запись — вставки нужны
        except (httpx.HTTPError, RuntimeError, ValueError) as e:
            log.warning('уборка после публикации (2) %s: %s', p['id'], e)
            continue
        if wait:
            continue
        info = {'tidy2_at': dt.datetime.now(dt.timezone.utc).isoformat(), 'tidy2': {'removed': parts, 'freed_mb': freed}}
        db.x("UPDATE k_episodes SET meta = coalesce(meta, '{}'::jsonb) || %s WHERE id = %s", (Jsonb(info), p['id']))
        db.audit('studio', 'tidy_published_2', {'id': p['id'], 'removed': parts, 'freed_mb': freed})
        log.info('уборка после публикации (2) %s: %s, освобождено ~%d МБ', p['id'], parts, freed)
        done.append({'id': p['id'], 'removed': parts, 'freed_mb': freed})
    olds = db.q("""SELECT id, direction_id FROM k_episodes WHERE status = 'superseded' AND mode = ANY(%s)
        AND updated_at < now() - make_interval(hours => %s) AND updated_at > now() - make_interval(days => %s)""",
                (list(SCRIPT_MODES), OLD_SCRIPT_H, FRESH_DAYS))
    for o in olds:
        if not _on(o['direction_id']) or not _exists(o['id']):
            continue
        busy = db.q1("""SELECT count(*)::int AS n FROM k_episodes WHERE meta->>'script_id' = %s AND NOT (status = ANY(%s))""",
                     (o['id'], list(SCRIPT_BUSY)))
        if busy and busy['n']:
            continue   # по заменённому сценарию всё же идёт запись — не трогаем
        try:
            freed = _trim({'episode_id': o['id'], 'delete_all': True})
        except (httpx.HTTPError, RuntimeError, ValueError) as e:
            log.warning('уборка заменённого сценария %s: %s', o['id'], e)
            continue
        db.audit('studio', 'tidy_script_superseded', {'id': o['id'], 'freed_mb': freed})
        done.append({'id': o['id'], 'removed': [o['id']], 'freed_mb': freed})
    try:      # 26.12: вставки «основы» короткого без длинного (quickshort.py) — через 4 дня
        from . import quickshort
        done += quickshort.tidy()
    except Exception as e:  # noqa
        log.warning('уборка основы короткого: %s', e)
    return done


def run_trials() -> list:
    """28.12: папки репетиций и отменённых записей."""
    if not (config.WORKER_KEY and db.table_exists('k_episodes')):
        return []
    done = []
    rows = db.q("""SELECT e.id, e.status, e.direction_id, (coalesce(s.id, e.id) ~ '-reh$') AS trial FROM k_episodes e LEFT JOIN k_episodes s ON s.id = e.meta->>'script_id'
        WHERE e.created_at > now() - interval '9 days' AND (
          (coalesce(s.id, e.id) ~ '-reh$' AND ((e.status = 'cancelled' AND e.updated_at < now() - make_interval(hours => %s))
             OR (e.status NOT IN ('recording', 'rendering', 'publishing') AND e.updated_at < now() - make_interval(hours => %s))))
          OR (e.status = 'cancelled' AND e.mode NOT IN ('sources', 'topic') AND e.updated_at < now() - make_interval(hours => %s)))""",
                (TRIAL_H, TRIAL_MAX_H, CANCEL_H))
    for r in rows:
        if not _exists(r['id']) or (not r['trial'] and not _on(r['direction_id'])):
            continue
        try:
            freed = _trim({'episode_id': r['id'], 'delete_all': True})
        except (httpx.HTTPError, RuntimeError, ValueError) as e:
            log.warning('уборка %s: %s', r['id'], e)
            continue
        db.audit('studio', 'tidy_trial' if r['trial'] else 'tidy_cancelled', {'id': r['id'], 'freed_mb': freed})
        done.append({'id': r['id'], 'freed_mb': freed})
    return done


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
            run_after()
            run_trials()
        except Exception as e:  # уборка не должна ронять Студию
            log.warning('уборка после публикации: %s', e)
        time.sleep(EVERY_SEC)
