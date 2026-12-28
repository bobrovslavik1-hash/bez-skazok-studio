"""Пустые запуски n8n — вон (25.12, задача 84: «почистить базу n8n»).

К5 каждые две минуты, КН4 каждую минуту смотрят, нет ли работы. Пустая проверка — тоже запуск, а n8n кладёт в базу рядом с каждым запуском весь процесс
(у К5 — четверть мегабайта). 10 000 таких запусков набираются за 2,5 дня: база 1,2 ГБ, а нужные запуски (сценарии, монтаж, публикация) вытесняются из истории.

Раз в час удаляем через API n8n:
  • пустые проверки (logs.is_quiet) старше QUIET_H часов — только у процессов, которые ходят не реже раза в час;
  • успешные запуски публикации и копий старше HEAVY_H часов: они держат в истории сами файлы — ролики и копии, полгигабайта на выпуск.
Последние KEEP_LAST запусков каждого процесса (у публикаций и копий — KEEP_HEAVY) не трогаем никогда: по ним журнал и алерты видят, что процесс жив. Ошибки и запуски с работой остаются —
n8n хранит их 14 дней. Место внутри файла базы возвращает диску сжатие при обновлении n8n (deploy/stack.py)."""
import collections
import datetime as dt
import logging
import time

from . import config, db, logs, n8n

log = logging.getLogger('studio.n8nprune')
STATE = 'n8n:prune'
KEEP_HEAVY = 2          # у публикаций и копий каждый запуск — это файл до полугигабайта: пять последних держали 2,5 ГБ
QUIET_H, HEAVY_H, KEEP_LAST, PER_PASS, PAGES = 6, 24, 5, 1500, 80      # 28.12: публикации — сутки, а не трое: ролик и так лежит в папке выпуска 7 дней
HEAVY = {'C8kXFSVvCkAlO0lt', '84jjGV8HeP78q1di', 'LcDnVcnPfyMWHcAV', 'hGyuecmiAXxE3X3p', '0aWz0CSfFBY6NWZ7'}      # К6, К6-А, КН4, копии на Диск и базы


def _t(x) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(str(x).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None


def victims(rows: list, now: dt.datetime) -> list:
    """Что удалить, старые первыми. rows — запуски n8n, новые сверху."""
    day = collections.Counter(str(e.get('workflowId')) for e in rows if (_t(e.get('startedAt')) or now) > now - dt.timedelta(hours=24))
    seen, out = collections.Counter(), []
    for e in rows:
        wid, end = str(e.get('workflowId')), _t(e.get('stoppedAt'))
        seen[wid] += 1
        if seen[wid] <= (KEEP_HEAVY if wid in HEAVY else KEEP_LAST) or not end or e.get('status') != 'success':
            continue
        age = now - end
        if (age > dt.timedelta(hours=QUIET_H) and day[wid] >= 24 and logs.is_quiet(e)) or (wid in HEAVY and age > dt.timedelta(hours=HEAVY_H)):
            out.append(str(e['id']))
    return out[::-1]


def run(now: dt.datetime | None = None, ws: str = config.WORKSPACE) -> dict:
    now = now or dt.datetime.now(dt.timezone.utc)
    rows, cursor, done, err = [], None, 0, ''
    st = db.get_setting(STATE, None, ws) or {}
    try:
        for _ in range(PAGES):
            page = n8n.executions(limit=250, cursor=cursor, own=False)
            rows += page.get('data') or []
            cursor = page.get('nextCursor')
            if not cursor:
                break
        todo = victims(rows, now)
        for i in todo[:PER_PASS]:
            try:
                n8n.delete_execution(i)
                done += 1
            except n8n.N8nError as e:
                if ' 404' in str(e):      # n8n сам успел убрать
                    continue
                raise
    except n8n.N8nError as e:
        todo, err = [], ('у ключа n8n API нет права удалять запуски' if ' 403' in str(e) else str(e)[:200])
    st = {'at': now.isoformat(timespec='seconds'), 'scanned': len(rows), 'deleted': done, 'left': max(len(todo) - done, 0), 'error': err,
          'total': int(st.get('total') or 0) + done, 'since': st.get('since') or now.date().isoformat(), 'keep_h': QUIET_H}
    db.set_setting(STATE, st, ws)
    return st


def busy(ws: str = config.WORKSPACE) -> bool:
    return bool(db.table_exists('k_episodes') and db.q1("SELECT 1 AS x FROM k_episodes WHERE status IN ('recording', 'rendering', 'publishing', 'publish_requested', 'redo') "
                                                         "AND updated_at > now() - interval '3 hours' LIMIT 1"))


def loop() -> None:
    time.sleep(300)
    while True:
        pause = 3600
        try:
            if n8n.enabled() and not busy():
                r = run()
                pause = 6 * 3600 if r['error'] else 300 if r['left'] else 3600
                if r['deleted'] or r['error']:
                    log.info('пустые запуски n8n: убрано %s, осталось %s %s', r['deleted'], r['left'], r['error'])
            else:
                pause = 600
        except Exception:   # фоновая задача не должна падать навсегда
            log.exception('уборка запусков n8n сорвалась')
        time.sleep(pause)
