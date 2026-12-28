"""Заранее, до записи (28.12, задача 96): пока сценарий ждёт запись, сервер монтажа стоит без дела, а в монтаже каждая минута на счету.

Раз в минуту: сценарий готов, записи по нему ещё нет, у направления включён «Перелёт» (fx_hop) → сервер монтажа рисует переходы к его темам
(POST /hop/ahead). В монтаже они берутся готовыми из того же кэша: длинный — на 2,5 минуты быстрее, короткий — на 45 секунд. Заголовки
или порядок тем поправили — рисуем заново только новое. Идёт монтаж — не мешаем: он важнее. Не вышло — монтаж нарисует сам, как раньше.
Что сделано — k_episodes.meta.ahead = {sig, at, job}. Выключить — AHEAD=0 в окружении Студии."""
import datetime as dt
import hashlib
import json
import logging
import os
import re
import threading
import time

from psycopg.types.json import Jsonb

from . import config, db, montage

log = logging.getLogger('studio.ahead')
EVERY_SEC, HOURS, TRIES = 60, 8, 3
SQL = """SELECT e.id, e.script, d.name, (d.format = 'vertical') AS v, e.meta->'ahead' AS ahead
FROM k_episodes e JOIN studio_directions d ON d.workspace_id = %s AND d.id = e.direction_id
WHERE upper(to_jsonb(d)->>'fx_hop') = 'TRUE' AND e.mode IN ('sources', 'topic') AND e.created_at > now() - make_interval(hours => %s)
  AND e.status = ANY(CASE WHEN d.format = 'vertical' THEN ARRAY['script_ready', 'inserts_ready'] ELSE ARRAY['inserts_ready'] END)
  AND NOT EXISTS (SELECT 1 FROM k_episodes r WHERE r.meta->>'script_id' = e.id)
ORDER BY e.created_at DESC LIMIT 6"""
_LOCK = threading.Lock()


def sig(script: dict, name: str) -> str:
    """Всё, от чего зависит рисунок переходов: темы по порядку, их заголовки и слова, по которым ищется место."""
    segs = [[s.get('heading'), re.sub(r'\s+', ' ', str(s.get('text') or ''))] for s in script.get('segments') or []]
    see = [name, script.get('chapters'), [[s.get('n'), s.get('heading')] for s in (script.get('v') or {}).get('stories') or []], segs,
           [[i.get('marker'), i.get('place'), i.get('kind')] for i in script.get('inserts') or [] if isinstance(i, dict) and i.get('place')]]
    return hashlib.sha1(json.dumps(see, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()[:16]


def busy() -> bool:
    """Идёт или вот-вот начнётся монтаж — переходы подождут."""
    r = db.q1("SELECT count(*) AS n FROM k_episodes WHERE status IN ('recording', 'rendering') AND updated_at > now() - interval '2 hours'")
    return bool((r or {}).get('n'))


def run_once(ws: str = config.WORKSPACE, worker=None) -> dict | None:
    if not config.WORKER_KEY or not db.table_exists('k_episodes') or busy() or not _LOCK.acquire(blocking=False):
        return None
    try:
        for e in db.q(SQL, (ws, HOURS)):
            sc, was = e.get('script'), e.get('ahead') or {}
            if not isinstance(sc, dict) or not (sc.get('chapters') or (sc.get('v') or {}).get('stories')):
                continue
            s = sig(sc, e['name'])
            tries = int(was.get('tries') or 0) if was.get('sig') == s else 0
            if was.get('sig') == s and (was.get('job') or tries >= TRIES):
                continue
            info = {'sig': s, 'at': dt.datetime.now(dt.timezone.utc).isoformat()}
            try:
                keep = {k: sc.get(k) for k in ('chapters', 'segments', 'inserts', 'title')}
                keep['v'] = {'stories': (sc.get('v') or {}).get('stories') or []}
                r = (worker or montage._worker)('POST', '/hop/ahead', timeout=60, json={'episode_id': e['id'], 'script': keep, 'name': e['name'], 'vertical': bool(e['v'])})
                info['job'] = r.get('job_id')
            except Exception as x:  # noqa — монтаж нарисует сам
                info.update(tries=tries + 1, error=str(x)[:200])
                log.warning('переходы заранее, %s: %s', e['id'], x)
            db.x("UPDATE k_episodes SET meta = coalesce(meta, '{}'::jsonb) || jsonb_build_object('ahead', %s::jsonb) WHERE id = %s", (Jsonb(info), e['id']))
            return dict(info, id=e['id'])
    finally:
        _LOCK.release()
    return None


def loop() -> None:
    if os.environ.get('AHEAD', '1') == '0':
        return
    time.sleep(120)
    while True:
        try:
            run_once()
        except Exception as e:  # noqa — не должен ронять Студию
            log.warning('заранее: %s', e)
        time.sleep(EVERY_SEC)
