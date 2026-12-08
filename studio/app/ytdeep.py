"""Глубокая статистика YouTube (08.12, этап 3 плана «сбор CTR и удержания», блок 5.2 PDF; переключатель «Статистика YouTube:
CTR, удержание, трафик», fx_yt_deep). Код, без ИИ.

Что собирается (числа шлёт n8n «К8-Р» в POST /internal/stats, вход в YouTube живёт в n8n):
- reach — показы обложки и CTR по дням (YouTube Reporting API, отчёт channel_reach_basic_a1: date, video_id,
  video_thumbnail_impressions, video_thumbnail_impressions_ctr). Отчёт за день приходит через 1–2 суток; YouTube может
  прислать исправленный — тогда строка дня перезаписывается.
- retention — кривая удержания: доля зрителей в каждой точке ролика (Analytics API, elapsedVideoTimeRatio →
  audienceWatchRatio, relativeRetentionPerformance), раз в сутки для роликов 1–30 дней.
- traffic — откуда пришли зрители (Analytics API, insightTrafficSourceType → views, estimatedMinutesWatched), раз в сутки.

Что считает сама Студия:
- снимки на одинаковый возраст выпуска — через сутки, 7 и 30 дней после публикации (из studio_stats_daily), чтобы свежий
  выпуск не сравнивать со старым;
- метки выпуска — шаблон и цвет обложки, время записи, длина, сюжеты, рубрики, «новое / развитие / повтор», откуда сюжеты.
Всё вместе — summary(); его отдаёт stats.history (MCP stats_history) и MCP yt_deep. Это сырьё для месячного разбора (этап 4).
"""
import datetime as dt
import logging
from zoneinfo import ZoneInfo

from . import config, db

log = logging.getLogger('studio.ytdeep')
KINDS = ('reach', 'retention', 'traffic', 'status')
AGES = (('d1', 1), ('d7', 7), ('d30', 30))
ROLE_RU = {'front': 'фронт', 'ru_inside': 'Россия изнутри', 'world': 'мир и США', 'ua_media': 'Украина внутри', 'resonance': 'Украина внутри',
           'official': 'официально', 'opinion': 'мнения', 'propaganda': 'Z-каналы', 'signal': 'сигналы'}


def on(direction_id: str, ws: str = config.WORKSPACE) -> bool:
    d = db.q1('SELECT fx_yt_deep FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, direction_id or 'news')) or {}
    return str(d.get('fx_yt_deep') or 'FALSE').upper() == 'TRUE'


def _num(v, cast=float):
    try:
        return cast(v) if v is not None and str(v).strip() != '' else None
    except (TypeError, ValueError):
        return None


def _day(v) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def episode_of(video_id: str) -> str:
    """Выпуск по id видео YouTube: сам выпуск (youtube_id, yt_main) или его шортс (yt_shorts), иначе архив статистики."""
    if not video_id:
        return ''
    r = db.q1("SELECT id FROM k_episodes WHERE youtube_id = %s OR meta->>'yt_main' = %s ORDER BY created_at DESC LIMIT 1",
              (video_id, video_id)) if db.table_exists('k_episodes') else None
    if r:
        return r['id']
    r = db.q1("SELECT id FROM k_episodes WHERE meta->'yt_shorts' IS NOT NULL AND EXISTS "
              "(SELECT 1 FROM jsonb_each_text(meta->'yt_shorts') s WHERE s.value = %s) LIMIT 1", (video_id,)) \
        if db.table_exists('k_episodes') else None
    if r:
        return r['id']
    a = db.q1("SELECT episode_id FROM studio_stats_eps WHERE dests->'youtube'->>'id' = %s LIMIT 1", (video_id,)) \
        if db.table_exists('studio_stats_eps') else None
    return a['episode_id'] if a else ''


def save_status(it: dict, ws: str = config.WORKSPACE) -> bool:
    """Как прошёл сбор (от n8n «К8-Р»): {kind: status, what: reach_news | deep_news …, ok, error, …} — видно в deep_status."""
    what = str(it.get('what') or '')[:40]
    if not what:
        raise ValueError('status: нет what')
    val = {'ok': bool(it.get('ok')), 'error': str(it.get('error') or '')[:600], 'at': dt.datetime.now(dt.timezone.utc).isoformat(),
           **{k: it[k] for k in ('action', 'n', 'job_id', 'reports') if k in it and isinstance(it[k], (int, float, str))}}
    db.x("INSERT INTO studio_settings (workspace_id, key, value, updated_at) VALUES (%s, %s, %s, now()) "
         "ON CONFLICT (workspace_id, key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()", (ws, 'ytdeep:' + what, db.Jsonb(val)))
    return True


def ingest(it: dict, ws: str = config.WORKSPACE) -> bool:
    """Одна запись от n8n: {kind: reach|retention|traffic, video_id, day, …}. Повтор того же дня — перезапись (YouTube
    присылает исправленные отчёты). kind: status — как прошёл сбор."""
    if it.get('kind') == 'status':
        return save_status(it, ws)
    kind, vid = str(it.get('kind') or ''), str(it.get('video_id') or '').strip()[:20]
    day = _day(it.get('day')) or dt.date.today()
    if kind not in KINDS or not vid:
        raise ValueError('Нужны kind (reach, retention, traffic) и video_id')
    if kind == 'reach':
        imp = _num(it.get('impressions'), int)
        ctr = _num(it.get('ctr'))
        if imp is None:
            raise ValueError('reach: нет impressions')
        if ctr is not None and (ctr > 1 or it.get('ctr_scale') == 'pct'):   # в отчёте может быть процент — храним долю 0..1
            ctr = ctr / 100.0
        data = {'impressions': max(0, imp), 'ctr': round(ctr, 5) if ctr is not None else None, 'ctr_raw': it.get('ctr')}
    elif kind == 'retention':
        pts = []
        for p in (it.get('curve') or [])[:200]:
            if isinstance(p, (list, tuple)) and len(p) >= 2 and _num(p[0]) is not None and _num(p[1]) is not None:
                pts.append([round(_num(p[0]), 3), round(_num(p[1]), 4)] + ([round(_num(p[2]), 4)] if len(p) > 2 and _num(p[2]) is not None else []))
        if not pts:
            raise ValueError('retention: пустая кривая')
        data = {'curve': sorted(pts), 'duration': _num(it.get('duration'), int)}
    else:
        src = {}
        for k, v in list((it.get('sources') or {}).items())[:30]:
            if isinstance(v, (list, tuple)) and v:
                src[str(k)[:40]] = [_num(v[0], int) or 0, round(_num(v[1]) or 0, 1) if len(v) > 1 else 0]
        if not src:
            raise ValueError('traffic: нет источников')
        data = {'sources': src}
    eid = str(it.get('episode_id') or '') or episode_of(vid)
    db.x("INSERT INTO studio_stats_yt (workspace_id, video_id, kind, day, episode_id, data, src, at) VALUES (%s, %s, %s, %s, %s, %s, %s, now()) "
         "ON CONFLICT (workspace_id, video_id, kind, day) DO UPDATE SET data = EXCLUDED.data, episode_id = COALESCE(NULLIF(EXCLUDED.episode_id, ''), "
         "studio_stats_yt.episode_id), src = EXCLUDED.src, at = now()",
         (ws, vid, kind, day, eid, db.Jsonb(data), str(it.get('src') or '')[:120]))
    return True


# ---------- сводка по выпуску ----------
def _reach(rows: list, pub: dt.date | None) -> dict | None:
    rs = [r for r in rows if r['kind'] == 'reach']
    if not rs:
        return None

    def agg(xs):
        imp = sum(int(r['data'].get('impressions') or 0) for r in xs)
        clk = sum(int(r['data'].get('impressions') or 0) * float(r['data'].get('ctr') or 0) for r in xs)
        return {'impressions': imp, 'ctr': round(clk / imp, 4) if imp else None, 'days': len(xs)}
    out = agg(rs)
    out['last_day'] = max(r['day'] for r in rs).isoformat()
    if pub:
        w = [r for r in rs if 0 <= (r['day'] - pub).days < 7]
        if w:
            out['week1'] = agg(w)
    return out


def _retention(rows: list) -> dict | None:
    rs = sorted((r for r in rows if r['kind'] == 'retention'), key=lambda r: r['day'])
    if not rs:
        return None
    last = rs[-1]['data']
    c = last.get('curve') or []
    if not c:
        return None

    def at(x):
        return min(c, key=lambda p: abs(p[0] - x))[1]
    drop = max(((c[i][1] - c[i + 1][1], c[i][0]) for i in range(len(c) - 1)), default=(0, 0))
    dur = last.get('duration') or 0
    return {'day': rs[-1]['day'].isoformat(), 'at10': at(.1), 'at25': at(.25), 'at50': at(.5), 'at75': at(.75), 'at90': at(.9),
            'avg': round(sum(p[1] for p in c) / len(c), 4), 'steepest_at': drop[1],
            'steepest_min': round(drop[1] * dur / 60, 1) if dur else None, 'points': [p[:2] for p in c[::10]]}


def _traffic(rows: list) -> dict | None:
    rs = sorted((r for r in rows if r['kind'] == 'traffic'), key=lambda r: r['day'])
    if not rs:
        return None
    src = rs[-1]['data'].get('sources') or {}
    tot = sum(v[0] for v in src.values()) or 0
    top = sorted(src.items(), key=lambda kv: -kv[1][0])[:6]
    return {'day': rs[-1]['day'].isoformat(), 'views': tot,
            'share': {k: round(v[0] / tot, 3) if tot else 0 for k, v in top}}


def snapshots(eid: str, pub: dt.date | None, ws: str = config.WORKSPACE) -> dict:
    """Числа выпуска на одинаковый возраст: через сутки, 7 и 30 дней после публикации (последнее число того дня; нет того дня —
    ближайший следующий, не позже чем через 2 дня). Не дошёл до возраста — нет снимка."""
    if not pub or not db.table_exists('studio_stats_daily'):
        return {}
    rows = db.q('SELECT day, platform, views, likes, comments, extra FROM studio_stats_daily WHERE workspace_id = %s AND episode_id = %s '
                'ORDER BY day', (ws, eid))
    out = {}
    for name, n in AGES:
        target = pub + dt.timedelta(days=n)
        per = {}
        for r in rows:
            if target <= r['day'] <= target + dt.timedelta(days=2) and r['platform'] not in per:
                ex = r.get('extra') or {}
                per[r['platform']] = {'views': r['views'], 'likes': r['likes'], 'comments': r['comments'], 'day': r['day'].isoformat(),
                                      **({k: ex[k] for k in ('avg_pct', 'avg_s', 'watch_min', 'subs', 'shares') if ex.get(k) is not None} if isinstance(ex, dict) else {})}
        if per:
            out[name] = per
    return out


def labels(eid: str, ws: str = config.WORKSPACE) -> dict:
    """Метки выпуска для разбора «что сработало»: обложка (шаблон, цвет, кто выбрал), когда записан, длина, сюжеты, рубрики,
    память («новое / развитие / повтор»), откуда сюжеты (роли источников), шортсы."""
    r = db.q1("SELECT id, direction_id, created_at, meta FROM k_episodes WHERE id = %s", (eid,)) if db.table_exists('k_episodes') else None
    if not r:
        return {}
    meta = r.get('meta') or {}
    cov = meta.get('cover') if isinstance(meta.get('cover'), dict) else {}
    out = {'direction': r.get('direction_id') or ''}
    if cov.get('at'):
        out.update(cover_template=cov.get('template') or 'two_photos', cover_color=cov.get('color') or ('red' if not cov.get('template') else ''),
                   cover_by=cov.get('src') or ('legacy' if not cov.get('template') else ''), cover_level=cov.get('level'))
    t = r.get('created_at')
    if isinstance(t, dt.datetime):
        loc = t.astimezone(ZoneInfo('Europe/Sofia'))
        out.update(recorded_hour=loc.hour, weekday=loc.isoweekday())
    st = meta.get('stats') if isinstance(meta.get('stats'), dict) else {}
    if st.get('total_ms'):
        out['minutes'] = round(st['total_ms'] / 60000, 1)
    out['shorts'] = len([x for x in (meta.get('shorts') or []) if isinstance(x, dict)])
    out['threads'] = 'chain'   # формат Threads (план «2 поста в день» — потом); поменяется — писать сюда
    if meta.get('experiment'):
        out['experiment'] = str(meta['experiment'])[:60]
    sid = meta.get('script_id')
    p = db.q1('SELECT data FROM studio_passports WHERE script_id = %s', (sid,)) if sid and db.table_exists('studio_passports') else None
    stories = [s for s in ((p or {}).get('data') or {}).get('stories') or [] if isinstance(s, dict) and s.get('rank')]
    if stories:
        mem = {}
        for s in stories:
            if s.get('memo'):
                mem[s['memo']] = mem.get(s['memo'], 0) + 1
        out.update(stories=len(stories), opening=str(stories[0].get('title') or '')[:80],
                   rubrics=sorted({s['rubric'] for s in stories if s.get('rubric')}), memory=mem)
    sc = db.q1('SELECT script FROM k_episodes WHERE id = %s', (sid,)) if sid else None
    script = (sc or {}).get('script') if isinstance((sc or {}).get('script'), dict) else {}
    srcs = script.get('sources') if isinstance(script.get('sources'), dict) else {}
    if srcs:   # откуда сюжеты: роль источника у каждого материала выпуска → доли (фронт, Россия изнутри, мир и США…)
        roles = {}
        for v in srcs.values():
            if isinstance(v, dict) and v.get('source_role'):
                k = ROLE_RU.get(v['source_role'], v['source_role'])
                roles[k] = roles.get(k, 0) + 1
        tot = sum(roles.values()) or 1
        out['sources_mix'] = {k: round(v / tot, 2) for k, v in sorted(roles.items(), key=lambda kv: -kv[1])}
    return out


def _pub_day(eid: str, ws: str) -> dt.date | None:
    a = db.q1('SELECT published_at FROM studio_stats_eps WHERE workspace_id = %s AND episode_id = %s', (ws, eid)) \
        if db.table_exists('studio_stats_eps') else None
    t = (a or {}).get('published_at')
    if not t and db.table_exists('k_episodes'):
        r = db.q1('SELECT meta, created_at FROM k_episodes WHERE id = %s', (eid,))
        tl = ((r or {}).get('meta') or {}).get('timeline') or []
        at = next((x.get('at') for x in reversed(tl) if isinstance(x, dict) and x.get('s') == 'published'), None)
        try:
            t = dt.datetime.fromisoformat(str(at).replace('Z', '+00:00')) if at else (r or {}).get('created_at')
        except ValueError:
            t = (r or {}).get('created_at')
    if isinstance(t, dt.datetime):
        return t.astimezone(ZoneInfo('Europe/Sofia')).date()
    return None


def summary(eid: str, ws: str = config.WORKSPACE) -> dict:
    """Всё «глубокое» по выпуску: CTR (всего и за первую неделю), удержание (точки, где уходят), трафик, снимки на 1/7/30 день, метки."""
    rows = db.q('SELECT video_id, kind, day, data FROM studio_stats_yt WHERE workspace_id = %s AND episode_id = %s ORDER BY day',
                (ws, eid)) if db.table_exists('studio_stats_yt') else []
    pub = _pub_day(eid, ws)
    main = {}
    for r in rows:   # главный ролик — тот, у которого больше всего показов/записей (шортсы — отдельно)
        main[r['video_id']] = main.get(r['video_id'], 0) + (int(r['data'].get('impressions') or 0) if r['kind'] == 'reach' else 1)
    vids = sorted(main, key=lambda v: -main[v])
    out = {'published': pub.isoformat() if pub else None, 'labels': labels(eid, ws), 'snapshots': snapshots(eid, pub, ws)}
    if vids:
        top = [r for r in rows if r['video_id'] == vids[0]]
        out.update(video_id=vids[0], reach=_reach(top, pub), retention=_retention(top), traffic=_traffic(top))
        if len(vids) > 1:
            out['other_videos'] = {v: _reach([r for r in rows if r['video_id'] == v], pub) for v in vids[1:6]}
    return out


def status(ws: str = config.WORKSPACE) -> dict:
    """Что уже пришло: сколько дней и роликов по каждому виду, последний день — видно, работает ли сбор."""
    if not db.table_exists('studio_stats_yt'):
        return {}
    rows = db.q('SELECT kind, count(DISTINCT video_id)::int AS videos, count(*)::int AS n, max(day) AS last, max(at) AS at '
                'FROM studio_stats_yt WHERE workspace_id = %s GROUP BY kind', (ws,))
    out = {r['kind']: {'videos': r['videos'], 'rows': r['n'], 'last_day': r['last'].isoformat() if r.get('last') else None,
                       'at': r['at'].isoformat() if r.get('at') else None} for r in rows}
    st = db.q("SELECT key, value FROM studio_settings WHERE workspace_id = %s AND key LIKE 'ytdeep:%%'", (ws,))
    if st:
        out['runs'] = {r['key'][7:]: r['value'] for r in st}
    return out
