"""Кто приводит зрителей (26.12, задача 88).

Повод: 75–89 % просмотров длинных выпусков приходит из «Похожих видео» — YouTube показывает выпуск рядом с чужим роликом. 22.12 так пришло
3 тысячи зрителей за ночь против обычных 50–130, а с каких роликов — Студия не знала: она видела только слово «Похожие видео» и долю.

Что собирается — раз в сутки после CFG['hour'], по выпускам 2–31 дня (аналитика YouTube приходит с задержкой 1–2 дня), только чтение своей аналитики:
- related — из каких роликов пришли (YouTube Analytics, insightTrafficSourceDetail при insightTrafficSourceType = RELATED_VIDEO), до 25 на выпуск;
- search — что искали (то же при YT_SEARCH), до 25 на выпуск.
Запросы идут через n8n «К13 · YouTube для Студии» (вход YouTube живёт в n8n, ключей в Студии нет); названия роликов и каналов — videos.list там же.
Хранится в studio_stats_yt (kind = 'who') рядом с удержанием и трафиком, названия — в studio_yt_names. Код, без ИИ, $0.

Показывается: «Статистика» → «Главное» — «Кто приводит зрителей» (каналы, ролики, запросы за 7 или 30 дней); «YouTube подробно» — у каждого выпуска;
MCP stats_main и yt_deep. Канал, который приводит много, — кнопкой в «Конкуренты»: добавляет только человек."""
import datetime as dt
import logging
import re
import threading
import time
from zoneinfo import ZoneInfo

from . import config, db

log = logging.getLogger('studio.feeders')
TZ = ZoneInfo('Europe/Sofia')
CFG = {'on': True, 'hour': 7, 'from_d': 2, 'to_d': 31, 'top': 25, 'names_top': 12, 'names_days': 14, 'names_max': 200}
WHO = {'related': 'RELATED_VIDEO', 'search': 'YT_SEARCH'}
VID = re.compile(r'^[\w-]{11}$')
_RUN = threading.Lock()


def cfg(ws: str = config.WORKSPACE) -> dict:
    v = db.get_setting('feeders:cfg', {}, ws) or {}
    return {**CFG, **{k: x for k, x in v.items() if k in CFG}}


# ---------- сбор ----------
def _videos(ws: str, c: dict) -> list:
    """Выпуски, по которым спрашиваем: длинные, на главном канале, 2–31 день. У шортсов «Похожих» нет — их показывает лента."""
    from . import ytdeep
    rows = db.q("""SELECT e.id, e.youtube_id, e.direction_id, e.created_at FROM k_episodes e JOIN studio_directions d ON d.workspace_id = %s AND d.id = coalesce(e.direction_id, 'news')
                   WHERE e.status IN ('published', 'partial') AND coalesce(e.youtube_id, '') <> '' AND coalesce(to_jsonb(d)->>'format', '') <> 'vertical'
                     AND upper(coalesce(to_jsonb(d)->>'fx_yt_deep', 'FALSE')) = 'TRUE'
                     AND e.created_at > now() - make_interval(days => %s) AND e.created_at < now() - make_interval(days => %s)
                   ORDER BY e.created_at DESC LIMIT 28""", (ws, int(c['to_d']), int(c['from_d']))) if db.table_exists('k_episodes') else []
    return [r for r in rows if ytdeep.CHANNEL.get(r['direction_id'] or 'news', 'news') == 'news' and VID.match(r['youtube_id'])]


def _calls(vids: list, today: dt.date, c: dict) -> list:
    out = []
    for r in vids:
        since = (r['created_at'].astimezone(TZ).date() - dt.timedelta(days=1)).isoformat()
        for k, src in WHO.items():
            out.append({'id': f"{k}:{r['youtube_id']}", 'ep': 'reports', 'q': {
                'startDate': since, 'endDate': (today - dt.timedelta(days=1)).isoformat(), 'metrics': 'views,estimatedMinutesWatched', 'dimensions': 'insightTrafficSourceDetail',
                'filters': f"video=={r['youtube_id']};insightTrafficSourceType=={src}", 'sort': '-views', 'maxResults': int(c['top'])}})
    return out


def rows_of(body: dict) -> list:
    """Ответ Analytics → [[откуда, просмотры, минуты], …]: столбцы ищем по именам, порядок Google не обещает."""
    h = [str(x.get('name') or '') for x in body.get('columnHeaders') or [] if isinstance(x, dict)]
    if 'insightTrafficSourceDetail' not in h or 'views' not in h:
        return []
    a, b, c = h.index('insightTrafficSourceDetail'), h.index('views'), h.index('estimatedMinutesWatched') if 'estimatedMinutesWatched' in h else -1
    out = []
    for r in body.get('rows') or []:
        try:
            if int(r[b]) > 0 and str(r[a]).strip():
                out.append([str(r[a]).strip()[:200], int(r[b]), round(float(r[c]), 1) if c >= 0 else 0])
        except (TypeError, ValueError, IndexError):
            continue
    return sorted(out, key=lambda x: -x[1])


def _names(ids: list, ws: str, c: dict) -> int:
    """Названия и каналы роликов: чего ещё нет или устарело — videos.list по 50 за единицу квоты. Не вернулся — удалён или закрыт, запоминаем и это."""
    from . import competitors
    ids = [x for x in dict.fromkeys(ids) if VID.match(x)]
    if not ids:
        return 0
    fresh = {r['video_id'] for r in db.q('SELECT video_id FROM studio_yt_names WHERE workspace_id = %s AND video_id = ANY(%s) AND at > now() - make_interval(days => %s)', (ws, ids, int(c['names_days'])))}
    ask = [x for x in ids if x not in fresh][:int(c['names_max'])]
    packs = [ask[i:i + 50] for i in range(0, len(ask), 50)]
    got = competitors.yt([{'id': f'n:{i}', 'ep': 'videos', 'q': {'part': 'snippet,statistics', 'id': ','.join(p), 'maxResults': 50}} for i, p in enumerate(packs)], ws) if packs else {}
    n = 0
    for i, p in enumerate(packs):
        b = got.get(f'n:{i}') or {'error': 'нет ответа'}
        if b.get('error'):
            log.warning('кто приводит, названия: %s', b['error'])
            continue
        have = {str(x.get('id')): x for x in b.get('items') or []}
        for v in p:
            sn, st = (have.get(v) or {}).get('snippet') or {}, (have.get(v) or {}).get('statistics') or {}
            db.x("""INSERT INTO studio_yt_names (workspace_id, video_id, title, channel_id, channel, published_at, views, at) VALUES (%s,%s,%s,%s,%s,%s,%s,now())
                    ON CONFLICT (workspace_id, video_id) DO UPDATE SET title = COALESCE(NULLIF(EXCLUDED.title, ''), studio_yt_names.title), channel_id = COALESCE(NULLIF(EXCLUDED.channel_id, ''), studio_yt_names.channel_id),
                      channel = COALESCE(NULLIF(EXCLUDED.channel, ''), studio_yt_names.channel), published_at = COALESCE(EXCLUDED.published_at, studio_yt_names.published_at),
                      views = COALESCE(EXCLUDED.views, studio_yt_names.views), at = now()""",
                 (ws, v, str(sn.get('title') or '')[:300], str(sn.get('channelId') or '')[:40], str(sn.get('channelTitle') or '')[:200], sn.get('publishedAt') or None,
                  int(st['viewCount']) if str(st.get('viewCount') or '').isdigit() else None))
            n += 1
    return n


def collect(ws: str = config.WORKSPACE, now: dt.datetime | None = None) -> dict:
    """Один сбор: по каждому выпуску — чужие ролики и поисковые запросы, потом названия. Не ответил один запрос — остальные сохраняем."""
    from . import competitors
    if not _RUN.acquire(blocking=False):
        return {'busy': True}
    now, c = now or dt.datetime.now(dt.timezone.utc), cfg(ws)
    out = {'at': now.isoformat(), 'ok': False, 'episodes': 0, 'saved': 0, 'names': 0, 'error': ''}
    try:
        today, vids, errs = now.astimezone(TZ).date(), _videos(ws, c), []
        out['episodes'] = len(vids)
        got = competitors.yt(_calls(vids, today, c), ws) if vids else {}
        ids = []
        for r in vids:
            data = {}
            for k in WHO:
                b = got.get(f"{k}:{r['youtube_id']}") or {'error': 'нет ответа'}
                if b.get('error'):
                    errs.append(str(b['error'])[:160])
                else:
                    data[k] = rows_of(b)
            if data.get('related') or data.get('search'):
                db.x("INSERT INTO studio_stats_yt (workspace_id, video_id, kind, day, episode_id, data, src, at) VALUES (%s, %s, 'who', %s, %s, %s, 'analytics', now()) "
                     'ON CONFLICT (workspace_id, video_id, kind, day) DO UPDATE SET data = studio_stats_yt.data || EXCLUDED.data, at = now()', (ws, r['youtube_id'], today, r['id'], db.Jsonb(data)))
                out['saved'] += 1
                ids += [x[0] for x in (data.get('related') or [])[:int(c['names_top'])]]
        if ids:
            out['names'] = _names([v['youtube_id'] for v in vids[:1]] + ids, ws, c)       # свой ролик — чтобы знать номер своего канала
        out.update(ok=not errs, error='; '.join(sorted(set(errs))[:3]))
    except competitors.CompError as e:
        out['error'] = str(e)
    finally:
        _RUN.release()
    db.set_setting('feeders:run', out, ws)
    return out


# ---------- сводка ----------
def _last(eids: list, ws: str) -> list:
    """Последний сбор по каждому выпуску: числа накопительные, складывать дни нельзя."""
    if not eids or not db.table_exists('studio_stats_yt'):
        return []
    return db.q("SELECT DISTINCT ON (video_id) video_id, episode_id, day, data FROM studio_stats_yt WHERE workspace_id = %s AND kind = 'who' AND episode_id = ANY(%s) ORDER BY video_id, day DESC", (ws, eids))


def _title_map(ids: list, ws: str) -> dict:
    return {r['video_id']: r for r in db.q('SELECT video_id, title, channel_id, channel, published_at, views FROM studio_yt_names WHERE workspace_id = %s AND video_id = ANY(%s)', (ws, ids))} if ids else {}


def _own(ws: str) -> tuple:
    """Свои ролики (выпуски и шортсы) и номер своего канала — по названиям, которые уже спрашивали."""
    ids = {r['v'] for r in db.q("""SELECT youtube_id AS v FROM k_episodes WHERE coalesce(youtube_id, '') <> ''
                                   UNION SELECT s.value FROM k_episodes, jsonb_each_text(CASE WHEN jsonb_typeof(meta->'yt_shorts') = 'object' THEN meta->'yt_shorts' ELSE '{}'::jsonb END) s""")} if db.table_exists('k_episodes') else set()
    ch = {r['channel_id'] for r in db.q("SELECT DISTINCT channel_id FROM studio_yt_names WHERE workspace_id = %s AND channel_id <> '' AND video_id = ANY(%s)", (ws, list(ids)))} if ids else set()
    return ids, ch


def _query(s: str) -> str:
    return re.sub(r'\s+', ' ', str(s).lower().replace('ё', 'е')).strip()


def board(eps: list, did: str = 'news', ws: str = config.WORKSPACE, top: int = 8) -> dict | None:
    """Сводка по выпускам eps [{'id', 'title', 'related': всего зрителей из «Похожих» или None}, …]: каналы, ролики, запросы. Нет сбора — None."""
    by = {e['id']: e for e in eps}
    rows = _last(list(by), ws)
    if not rows:
        return None
    vids, search = {}, {}
    for r in rows:
        for v, n, _m in r['data'].get('related') or []:
            x = vids.setdefault(v, {'views': 0, 'eps': {}})
            x['views'] += n
            x['eps'][r['episode_id']] = x['eps'].get(r['episode_id'], 0) + n
        for q, n, _m in r['data'].get('search') or []:
            x = search.setdefault(_query(q), {'q': q, 'views': 0, 'eps': set()})
            x['views'] += n
            x['eps'].add(r['episode_id'])
    names, (own_ids, own_ch) = _title_map(list(vids), ws), _own(ws)
    total, chans = sum(x['views'] for x in vids.values()), {}
    for v, x in vids.items():
        nm = names.get(v) or {}
        x.update(id=v, title=nm.get('title') or '', channel=nm.get('channel') or '', channel_id=nm.get('channel_id') or '', own=v in own_ids or (nm.get('channel_id') or '-') in own_ch)
        if x['channel_id']:
            c = chans.setdefault(x['channel_id'], {'id': x['channel_id'], 'title': x['channel'], 'views': 0, 'videos': 0, 'eps': set(), 'own': x['own']})
            c['views'] += x['views']
            c['videos'] += 1
            c['eps'] |= set(x['eps'])
    watched = {r['channel_id'] for r in db.q('SELECT channel_id FROM studio_competitors WHERE workspace_id = %s AND direction_id = %s', (ws, did))} if db.table_exists('studio_competitors') else set()
    sh = lambda n, t: round(n / t, 3) if t else 0      # noqa: E731
    stot = sum(x['views'] for x in search.values())
    ep = lambda e, n: {'id': e, 'title': (by.get(e) or {}).get('title') or '', 'views': n}      # noqa: E731
    allrel = sum(by[r['episode_id']].get('related') or 0 for r in rows if r['episode_id'] in by)
    return {'day': max(r['day'] for r in rows).isoformat(), 'episodes': len(rows), 'views': total, 'all': max(allrel, total),
            'own': sh(sum(x['views'] for x in vids.values() if x['own']), total), 'named': sh(sum(x['views'] for x in vids.values() if x['title']), total),
            'channels': [{**c, 'eps': len(c['eps']), 'share': sh(c['views'], total), 'watched': c['id'] in watched} for c in sorted(chans.values(), key=lambda c: -c['views'])[:top]],
            'videos': [{'id': x['id'], 'title': x['title'], 'channel': x['channel'], 'own': x['own'], 'views': x['views'], 'share': sh(x['views'], total), 'n': len(x['eps']),
                        'ep': ep(*max(x['eps'].items(), key=lambda kv: kv[1]))} for x in sorted(vids.values(), key=lambda x: -x['views'])[:top]],
            'search': [{'q': x['q'], 'views': x['views'], 'share': sh(x['views'], stot), 'n': len(x['eps'])} for x in sorted(search.values(), key=lambda x: -x['views'])[:top]]}


def say(b: dict | None) -> str:
    """Один вывод словами — для «Что видно». Молчим, если данных мало или никто не выделяется."""
    if not b or b['views'] < 100:
        return ''
    if b['own'] >= .3:
        return f"{round(b['own'] * 100)} % зрителей из «Похожих» приходят с твоих же роликов."
    c = next((c for c in b['channels'] if not c['own']), None)
    if c and c['share'] >= .15:
        return f"Больше всего зрителей приводит канал «{c['title']}»: {round(c['share'] * 100)} % всех, кто пришёл из «Похожих»."
    return ''


def episode(eid: str, ws: str = config.WORKSPACE, top: int = 5) -> dict | None:
    """Для «YouTube подробно»: откуда пришли на этот выпуск."""
    b = board([{'id': eid, 'title': '', 'related': None}], ws=ws, top=top)
    return {k: b[k] for k in ('day', 'views', 'channels', 'videos', 'search', 'own')} if b else None


def state(ws: str = config.WORKSPACE) -> dict:
    return {'cfg': cfg(ws), 'run': db.get_setting('feeders:run', {}, ws) or {}}


# ---------- расписание ----------
def tick(now: dt.datetime | None = None, ws: str = config.WORKSPACE) -> dict | None:
    c, now = cfg(ws), now or dt.datetime.now(dt.timezone.utc)
    loc = now.astimezone(TZ)
    if not c['on'] or loc.hour < int(c['hour']):
        return None
    run = db.get_setting('feeders:run', {}, ws) or {}
    at = dt.datetime.fromisoformat(run['at']) if run.get('at') else None
    if at and at.astimezone(TZ).date() == loc.date() and (run.get('ok') or (now - at).total_seconds() < 3 * 3600):      # сегодня уже собрали; не вышло — ещё раз через 3 часа
        return None
    return collect(ws, now)


def loop() -> None:
    time.sleep(540)
    while True:
        try:
            tick()
        except Exception as e:   # noqa — статистика не должна ронять Студию
            log.warning('кто приводит зрителей: %s', e)
        time.sleep(1800)
