"""Нарезки из длинных выпусков — полный учёт (29.12, задача 97).

У каждого длинного выпуска на YouTube выходят до трёх нарезок (meta.yt_shorts). До 29.12 их числа жили только в ранних замерах
(первые сутки, peers.py): ни «Главное», ни «Месяц» их не видели — а в декабре нарезки за первые сутки собрали вдвое больше просмотров,
чем сами длинные. Теперь n8n «К8» раз в час присылает по каждой нарезке за 45 дней просмотры, лайки, комментарии, открыта ли она,
досмотр и подписки: POST /internal/stats, {kind: 'cut', video_id, episode_id, item, …}.

Хранится по ролику: studio_stats_cuts (сейчас) и studio_stats_cuts_daily (история по дням). Нет строки (К8 ещё не прислал, старый
выпуск) — берём последний ранний замер. Считает код, $0. Сами нарезки, публикацию и доступ к ним модуль не трогает."""
import logging
import statistics

from . import config, db

log = logging.getLogger('studio.cuts')
CLOSED_MAX = 5            # без сведений о доступе: через сутки не больше пяти просмотров — нарезка закрыта
SCHEMA = """
CREATE TABLE IF NOT EXISTS studio_stats_cuts (
  workspace_id TEXT NOT NULL DEFAULT 'main', video_id TEXT NOT NULL, episode_id TEXT NOT NULL, item TEXT NOT NULL DEFAULT '',
  title TEXT NOT NULL DEFAULT '', seconds INT, privacy TEXT NOT NULL DEFAULT '', published_at TIMESTAMPTZ,
  views BIGINT, likes BIGINT, comments BIGINT, extra JSONB NOT NULL DEFAULT '{}'::jsonb, checked_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (workspace_id, video_id));
CREATE INDEX IF NOT EXISTS studio_stats_cuts_ep ON studio_stats_cuts (workspace_id, episode_id);
CREATE TABLE IF NOT EXISTS studio_stats_cuts_daily (
  workspace_id TEXT NOT NULL DEFAULT 'main', day DATE NOT NULL, video_id TEXT NOT NULL, views BIGINT, likes BIGINT, comments BIGINT,
  PRIMARY KEY (workspace_id, day, video_id));
"""
_READY = False


def ensure() -> None:
    global _READY
    if not _READY:
        if not (db.table_exists('studio_stats_cuts') and db.table_exists('studio_stats_cuts_daily')):
            db.x(SCHEMA)
        _READY = True


def _num(v):
    try:
        return max(0, int(float(v))) if v is not None and str(v) != '' else None
    except (TypeError, ValueError):
        return None


def _iso_seconds(v):
    """PT1M2S → 62; число — как есть."""
    import re
    if isinstance(v, (int, float)):
        return int(v)
    m = re.fullmatch(r'P(?:\d+D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?', str(v or ''))
    return sum(int(x or 0) * k for x, k in zip(m.groups(), (3600, 60, 1))) if m and any(m.groups()) else None


def ingest(it: dict, ws: str = config.WORKSPACE) -> bool:
    """Числа одной нарезки от n8n. Пустое число прежнее не затирает; просмотры не убывают (закрытую нарезку YouTube отдаёт с нулём)."""
    vid, eid = str(it.get('video_id') or '').strip()[:20], str(it.get('episode_id') or '').strip()[:80]
    if not vid or not eid:
        raise ValueError('cut: нужны video_id и episode_id')
    ensure()
    from . import stats
    extra = stats._clean_extra(it.get('extra'))
    db.x("""INSERT INTO studio_stats_cuts (workspace_id, video_id, episode_id, item, title, seconds, privacy, published_at, views, likes, comments, extra, checked_at)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,now()) ON CONFLICT (workspace_id, video_id) DO UPDATE SET
              episode_id = EXCLUDED.episode_id, item = EXCLUDED.item, title = COALESCE(NULLIF(EXCLUDED.title, ''), studio_stats_cuts.title),
              seconds = COALESCE(EXCLUDED.seconds, studio_stats_cuts.seconds), privacy = COALESCE(NULLIF(EXCLUDED.privacy, ''), studio_stats_cuts.privacy),
              published_at = COALESCE(EXCLUDED.published_at, studio_stats_cuts.published_at),
              views = GREATEST(EXCLUDED.views, studio_stats_cuts.views), likes = COALESCE(EXCLUDED.likes, studio_stats_cuts.likes),
              comments = COALESCE(EXCLUDED.comments, studio_stats_cuts.comments), extra = studio_stats_cuts.extra || EXCLUDED.extra, checked_at = now()""",
         (ws, vid, eid, str(it.get('item') or '')[:60], str(it.get('title') or '')[:200], _iso_seconds(it.get('seconds')), str(it.get('privacy') or '')[:12],
          it.get('published_at') or None, _num(it.get('views')), _num(it.get('likes')), _num(it.get('comments')), db.Jsonb(extra)))
    db.x("INSERT INTO studio_stats_cuts_daily (workspace_id, day, video_id, views, likes, comments) SELECT workspace_id, %s, video_id, views, likes, comments "
         "FROM studio_stats_cuts WHERE workspace_id = %s AND video_id = %s ON CONFLICT (workspace_id, day, video_id) DO UPDATE SET views = EXCLUDED.views, "
         "likes = EXCLUDED.likes, comments = EXCLUDED.comments", (stats.today(), ws, vid))
    return True


def _early(ids: list, ws: str) -> dict:
    """{(выпуск, ключ нарезки): (просмотры, лайки, комментарии, возраст последнего замера, мин)} из замеров первых суток."""
    if not ids or not db.table_exists('studio_stats_early'):
        return {}
    return {(r['episode_id'], r['item']): (r['v'], r['l'], r['c'], r['a']) for r in db.q(
        "SELECT episode_id, item, max(views) AS v, max(likes) AS l, max(comments) AS c, max(age_min) AS a FROM studio_stats_early "
        "WHERE workspace_id = %s AND platform = 'youtube_short' AND episode_id = ANY(%s) GROUP BY episode_id, item", (ws, ids))}


def _norm(t) -> str:
    import re
    return ' '.join(re.findall(r'\w+', re.sub(r'\[\d+\]', ' ', str(t or '')).lower().replace('ё', 'е')))


def about_main(shorts: list, first: str, second: str = '', opened: str = '') -> list:
    """Какие нарезки — о главной новости дня (29.12, задача 100, тест «Первая нарезка — главная новость»): да / нет / None — не понять, по порядку shorts.
    first, second — тексты двух первых сюжетов, opened — последние слова вступления: вступление отдельной главой — главный сюжет второй."""
    a, end = _norm(first), _norm(opened)
    i = a.find(end) if end else -1
    alone = i >= 0 and len(a[i + len(end):].split()) < 40
    n, text = (2, _norm(second)) if alone else (1, a)
    out = []
    for x in shorts or []:
        x = x if isinstance(x, dict) else {}
        k, w = _num(x.get('opinion_of')) or 0, _norm(x.get('start_anchor'))
        out.append(True if x.get('main') else k == n if k else (w in text) if w and text else None)
    return out


def _mains(rows: list) -> dict:
    """{выпуск: [нарезка short_1 — о главной новости?, short_2…]} — по сценарию выпуска."""
    sid = {r['id']: str((r.get('meta') or {}).get('script_id') or r['id']) for r in rows}
    if not sid:
        return {}
    got = {x['id']: about_main(x['shorts'], x['a'], x['b'], x['c']) for x in db.q(
        "SELECT id, script->'shorts' AS shorts, script->'segments'->0->>'text' AS a, script->'segments'->1->>'text' AS b, script->>'cold_open_end' AS c "
        "FROM k_episodes WHERE id = ANY(%s) AND jsonb_typeof(script->'shorts') = 'array'", (sorted(set(sid.values())),))}
    return {e: got[s] for e, s in sid.items() if s in got}


def for_episodes(rows: list, ws: str = config.WORKSPACE) -> dict:
    """{id выпуска: [нарезка, …]} для строк выпусков (id, meta). closed: True — закрыта, False — открыта, None — неизвестно."""
    ids = [r['id'] for r in rows]
    if not ids:
        return {}
    ensure()
    own = {}
    for c in db.q('SELECT * FROM studio_stats_cuts WHERE workspace_id = %s AND episode_id = ANY(%s)', (ws, ids)):
        own[(c['episode_id'], c['item'])] = c
    early, out, mains = _early(ids, ws), {}, _mains(rows)
    for r in rows:
        eid, m = r['id'], r.get('meta') or {}
        names = {str(s.get('name') or ''): s for s in (m.get('shorts') or []) if isinstance(s, dict)}
        sh = {k: v for k, v in (m.get('yt_shorts') or {}).items() if v} if isinstance(m.get('yt_shorts'), dict) else {}
        keys = sorted(set(sh) | {i for e, i in own if e == eid})
        for k in keys:
            c, e, s = own.get((eid, k)), early.get((eid, k)), names.get(k) or {}
            x = {'episode_id': eid, 'item': k, 'video_id': (c or {}).get('video_id') or str(sh.get(k) or ''), 'title': (c or {}).get('title') or str(s.get('title') or ''),
                 'opinion': bool(s.get('opinion')), 'seconds': (c or {}).get('seconds'), 'src': 'now' if c else 'day1' if e else ''}
            no = int(k[6:]) - 1 if k[:6] == 'short_' and k[6:].isdigit() else -1
            x['main'] = mains[eid][no] if 0 <= no < len(mains.get(eid) or []) else None      # о главной новости дня (29.12)
            if c:
                ex = c.get('extra') or {}
                x.update(views=c['views'], likes=c['likes'], comments=c['comments'], closed=c['privacy'] != 'public' if c['privacy'] else None,
                         avg_pct=ex.get('avg_pct'), subs=ex.get('subs'), shares=ex.get('shares'), watch_min=ex.get('watch_min'))
            elif e:
                x.update(views=e[0], likes=e[1], comments=e[2], closed=(e[0] or 0) <= CLOSED_MAX if (e[3] or 0) >= 1200 else None)
            else:
                x.update(views=None, likes=None, comments=None, closed=None)
            out.setdefault(eid, []).append(x)
    return out


def first_day(ids: list, ws: str = config.WORKSPACE) -> list:
    """Просмотры открытых нарезок за первые сутки (последний замер не раньше 20-го часа) — для «сколько приносит одна нарезка»."""
    return sorted(v for v, _l, _c, a in _early(ids, ws).values() if (a or 0) >= 1200 and (v or 0) > CLOSED_MAX)


def summary(cs: list) -> dict:
    """Сумма по списку нарезок: сколько, сколько закрыто, просмотры, лайки, комментарии; median — у открытых."""
    op = [c for c in cs if not c.get('closed') and c.get('views') is not None]
    vs = [c['views'] for c in op]
    return {'n': len(cs), 'closed': sum(1 for c in cs if c.get('closed')), 'views': sum(c['views'] or 0 for c in cs),
            'likes': sum(c['likes'] or 0 for c in cs), 'comments': sum(c['comments'] or 0 for c in cs), 'subs': sum(int(c.get('subs') or 0) for c in cs),
            'median': int(statistics.median(vs)) if vs else None}
