"""Тембр и подача голоса (11.12, «Аналитик» шаг 10, часть 0). Кодом, без ИИ, $0.

Сервер монтажа (/voice) читает звук готового ролика out/final.mp4 (время YouTube) и отдаёт по секундам
[высота голоса Гц, громкость дБ, доля голоса]. Студия раз в 30 минут берёт выпуски последних 6 дней без meta.voice
(готовый ролик лежит на сервере 7 дней) и кладёт ряд в meta.voice. Вклейки («Радар», остановки) из сводки вычитаются.

Что считаем:
- высота голоса — медиана (Гц);
- живость — разброс высоты в полутонах (стандартное отклонение): меньше mono — «монотонно», больше lively — «живо»;
- громкость (дБ от полной шкалы — сравнима между выпусками только при той же петличке и усилении) и её перепады (p90−p10 по секундам);
- по минутам и по сюжетам; «к концу тише/монотоннее» — последняя треть против первой.
На кривую удержания (retplus) — живость и громкость у каждой точки и в местах резкого ухода.

Переключатель — «Удержание подробно» (fx_retention_plus): отдельного не делаем (Алекс 11.12 просит меньше переключателей).
"""
import datetime as dt
import logging
import math
import statistics
import threading
import time

import httpx

from . import config, db

log = logging.getLogger('voice')
DEFAULT_CFG = {'mono': 1.8, 'lively': 3.2, 'days': 6, 'per_pass': 3}
LABELS = ('монотонно', 'обычно', 'живо')
_busy = threading.Lock()


def cfg(ws: str = config.WORKSPACE) -> dict:
    c = dict(DEFAULT_CFG)
    v = db.get_setting('voice:cfg', None, ws)
    if isinstance(v, dict):
        c.update({k: v[k] for k in v if k in DEFAULT_CFG})
    return c


def label(st, c: dict | None = None):
    if st is None:
        return None
    c = c or DEFAULT_CFG
    return LABELS[0] if st < c['mono'] else LABELS[2] if st > c['lively'] else LABELS[1]


def _pct(xs, q):
    xs = sorted(xs)
    if not xs:
        return None
    k = (len(xs) - 1) * q
    a = int(math.floor(k))
    b = min(len(xs) - 1, a + 1)
    return xs[a] + (xs[b] - xs[a]) * (k - a)


def _st(hz, med):
    return 12 * math.log2(hz / med)


def _speech(secs: list, skip=None) -> list:
    """[(сек, Гц, дБ)] — секунды с голосом (≥ 30 % окон), кроме вклеек."""
    out = []
    for i, s in enumerate(secs or []):
        if not isinstance(s, (list, tuple)) or len(s) < 3 or not s[0] or (s[2] or 0) < 0.3:
            continue
        if skip and any(a <= i < b for a, b in skip):
            continue
        out.append((i, float(s[0]), float(s[1])))
    return out


def window(v: dict, a: float, b: float, med: float | None = None) -> dict:
    """Живость и громкость на отрезке [a, b) секунд YouTube. Меньше 5 секунд голоса — пусто."""
    secs = (v or {}).get('seconds') or []
    med = med or (v or {}).get('pitch_hz')
    part = _speech(secs[int(max(0, a)):int(max(0, b))])
    if len(part) < 5 or not med:
        return {}
    st = [_st(h, med) for _, h, _ in part]
    return {'st': round(statistics.pstdev(st), 2), 'db': round(statistics.median(d for _, _, d in part), 1), 'speech_s': len(part)}


def summarize(v: dict, gaps: list | None = None, c: dict | None = None) -> dict:
    """Сводка по meta.voice без вклеек (gaps — [(с, по)] секунд YouTube)."""
    c = c or DEFAULT_CFG
    sp = _speech((v or {}).get('seconds') or [], gaps)
    if len(sp) < 20:
        return {'speech_s': len(sp)}
    med = statistics.median(h for _, h, _ in sp)
    st = [_st(h, med) for _, h, _ in sp]
    ld = [d for _, _, d in sp]
    o = {'speech_s': len(sp), 'pitch_hz': round(med, 1), 'pitch_st': round(statistics.pstdev(st), 2),
         'pitch_range_st': round(_pct(st, .95) - _pct(st, .05), 1), 'loud_db': round(statistics.median(ld), 1),
         'loud_range_db': round(_pct(ld, .9) - _pct(ld, .1), 1)}
    o['label'] = label(o['pitch_st'], c)
    n = len(sp)
    if n >= 90:   # первая треть против последней: к концу монотоннее / тише?
        a, z = sp[:n // 3], sp[-n // 3:]
        sa, sz = statistics.pstdev([_st(h, med) for _, h, _ in a]), statistics.pstdev([_st(h, med) for _, h, _ in z])
        o['end_vs_start_st'] = round(sz - sa, 2)
        o['end_vs_start_db'] = round(statistics.median(d for _, _, d in z) - statistics.median(d for _, _, d in a), 1)
    mins = {}
    for i, h, d in sp:
        mins.setdefault(i // 60, []).append((h, d))
    o['minutes'] = [{'m': m, 'speech_s': len(xs), 'st': round(statistics.pstdev([_st(h, med) for h, _ in xs]), 2),
                     'db': round(statistics.median(d for _, d in xs), 1)} for m, xs in sorted(mins.items()) if len(xs) >= 10]
    if o['minutes']:
        o['mono_min_share'] = round(sum(1 for x in o['minutes'] if x['st'] < c['mono']) / len(o['minutes']), 2)
    return o


# ---------- сбор ----------
def _dirs_on(ws: str) -> list:
    return [r['id'] for r in db.q("SELECT id FROM studio_directions WHERE workspace_id = %s AND upper(coalesce(fx_retention_plus, 'FALSE')) = 'TRUE'", (ws,))]


def due(ws: str = config.WORKSPACE, days: int | None = None) -> list:
    if not db.table_exists('k_episodes'):
        return []
    dirs = _dirs_on(ws)
    if not dirs:
        return []
    days = int(days or cfg(ws)['days'])
    return db.q("""SELECT id FROM k_episodes WHERE coalesce(direction_id, 'news') = ANY(%s) AND coalesce(mode, '') NOT IN ('sources', 'topic', 'arec')
                   AND status IN ('published', 'partial', 'publishing', 'publish_requested', 'preview_ready')
                   AND created_at > now() - %s::interval
                   AND (meta->'voice' IS NULL OR (meta->'voice'->>'error' IS NOT NULL AND coalesce((meta->'voice'->>'tries')::int, 0) < 3))
                   ORDER BY created_at DESC""", (dirs, f'{days} days'))


def fetch(eid: str) -> dict:
    r = httpx.post(config.WORKER_URL + '/voice', json={'episode_id': eid}, headers={'X-Worker-Key': config.WORKER_KEY}, timeout=900)
    if r.status_code == 404:
        return {'error': 'сервер монтажа ещё не умеет /voice (не обновился)', 'retry': True}
    if r.status_code != 200:
        return {'error': f'сервер монтажа ответил {r.status_code}', 'retry': True}
    return r.json()


def measure(eid: str, ws: str = config.WORKSPACE) -> dict:
    """Один выпуск: /voice → meta.voice. Нет готового ролика — пометка missing (больше не пробуем)."""
    old = db.q1("SELECT meta->'voice' AS v FROM k_episodes WHERE id = %s", (eid,)) or {}
    tries = int(((old.get('v') or {}) if isinstance(old.get('v'), dict) else {}).get('tries') or 0)
    try:
        j = fetch(eid)
    except Exception as e:   # noqa — сервер монтажа занят или недоступен
        j = {'error': str(e)[:200], 'retry': True}
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')
    if j.get('missing'):
        v = {'missing': j['missing'], 'at': now}
    elif j.get('error'):
        if j.get('retry') and 'не обновился' in j['error']:
            return {'error': j['error']}   # ждём выкладку, попытку не тратим
        v = {'error': j['error'], 'tries': tries + 1, 'at': now}
    else:
        v = {k: j.get(k) for k in ('v', 'step_s', 'seconds', 'duration', 'pitch_hz', 'pitch_st', 'loud_db', 'loud_range_db', 'speech_s')}
        v['at'] = now
    db.x("UPDATE k_episodes SET meta = COALESCE(meta, '{}'::jsonb) || jsonb_build_object('voice', %s::jsonb) WHERE id = %s", (db.Jsonb(v), eid))
    return {k: v.get(k) for k in ('pitch_hz', 'pitch_st', 'loud_db', 'missing', 'error')}


def tick(ws: str = config.WORKSPACE) -> list:
    if not _busy.acquire(blocking=False):
        return []
    try:
        out = []
        for r in due(ws)[: int(cfg(ws)['per_pass'])]:
            out.append({'id': r['id'], **measure(r['id'], ws)})
        if out:
            db.set_setting('voice:run', {'at': dt.datetime.now(dt.timezone.utc).isoformat(), 'done': out}, ws)
        return out
    finally:
        _busy.release()


def loop() -> None:
    time.sleep(240)
    while True:
        try:
            tick()
        except Exception as e:   # noqa
            log.warning('тембр голоса: %s', e)
        time.sleep(1800)


def for_episode(eid: str, ws: str = config.WORKSPACE) -> dict:
    """Сводка по выпуску (без вклеек) — для страницы и MCP."""
    from .retplus import Timeline
    r = db.q1('SELECT edl, meta FROM k_episodes WHERE id = %s', (eid,)) or {}
    v = (r.get('meta') or {}).get('voice') or {}
    if not v.get('seconds'):
        return {k: v.get(k) for k in ('missing', 'error', 'at') if v.get(k)} or {'status': 'нет замера'}
    s = summarize(v, Timeline(r.get('edl') or {}).gap_spans(), cfg(ws))
    s['at'] = v.get('at')
    return s
