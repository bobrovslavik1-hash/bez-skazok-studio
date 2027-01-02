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
# (09.12) откуда пришли зрители — по-русски, как в YouTube Studio (insightTrafficSourceType)
TRAFFIC_RU = {'RELATED_VIDEO': 'Похожие видео', 'SUBSCRIBER': 'Главная и подписки', 'YT_SEARCH': 'Поиск YouTube',
              'EXT_URL': 'Внешние сайты и соцсети', 'NO_LINK_OTHER': 'Прямые заходы', 'NO_LINK_EMBEDDED': 'Встроенный плеер',
              'NOTIFICATION': 'Уведомления', 'YT_CHANNEL': 'Страница канала', 'YT_OTHER_PAGE': 'Другие страницы YouTube',
              'PLAYLIST': 'Плейлисты', 'YT_PLAYLIST_PAGE': 'Страница плейлиста', 'END_SCREEN': 'Конечные заставки',
              'ANNOTATION': 'Подсказки', 'CAMPAIGN_CARD': 'Карточки', 'HASHTAGS': 'Хештеги', 'SHORTS': 'Лента шортсов',
              'SHORTS_CONTENT_LINKS': 'Ссылки из шортсов', 'ADVERTISING': 'Реклама', 'PROMOTED': 'Продвижение',
              'LIVE_REDIRECT': 'С трансляции', 'PRODUCT_PAGE': 'Страница товара', 'SOUND_PAGE': 'Страница звука',
              'VIDEO_REMIXES': 'Ремиксы', 'IMMERSIVE_LIVE': 'Трансляции'}
# канал YouTube направления → ключ сбора в n8n «К8-Р» (статусы deep_<ключ>, reach_<ключ>); свой канал есть у «Автоматизации»
CHANNEL = {'avtomatizaciya-i-uroki': 'auto'}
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
    # (09.12) когда сбор впервые прошёл без ошибки (для CTR — задание отчётов создано): страница пишет «первые цифры — через 1–2 суток»
    old = db.q1('SELECT value FROM studio_settings WHERE workspace_id = %s AND key = %s', (ws, 'ytdeep:' + what)) or {}
    first = (old.get('value') or {}).get('first_ok') if isinstance(old.get('value'), dict) else None
    if first or val['ok']:
        val['first_ok'] = first or val['at']
    db.x("INSERT INTO studio_settings (workspace_id, key, value, updated_at) VALUES (%s, %s, %s, now()) "
         "ON CONFLICT (workspace_id, key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()", (ws, 'ytdeep:' + what, db.Jsonb(val)))
    return True


def _points(curve, width: int = 5) -> list:
    """Точки кривой от n8n: [доля ролика, смотрят, относительно похожих, начали, бросили] (10.12, шаг 4: 5 значений; раньше 2–3).
    Пустое значение в середине — None, хвост из пустых обрезается: старые записи [x, r] и [x, r, rel] читаются как были."""
    pts = []
    for p in (curve or [])[:200]:
        if not (isinstance(p, (list, tuple)) and len(p) >= 2 and _num(p[0]) is not None and _num(p[1]) is not None):
            continue
        v = [round(_num(p[0]), 3), round(_num(p[1]), 4)] + [None if _num(x) is None else round(_num(x), 4) for x in list(p[2:width])]
        while len(v) > 2 and v[-1] is None:
            v.pop()
        pts.append(v)
    return sorted(pts, key=lambda q: q[0])


def seconds_of(eid: str) -> int:
    """Длина ролика по записи выпуска: у длинных — замер готового файла (stats.total_ms), у коротких — итог сборки (v_result.duration). 29.12: К8-Р
    берёт только первое, и кривая короткого пришла бы без секунд."""
    r = db.q1("SELECT meta->'stats'->>'total_ms' AS ms, meta->'v_result'->>'duration' AS vd FROM k_episodes WHERE id = %s", (eid,)) if eid and db.table_exists('k_episodes') else None
    return int(round((_num((r or {}).get('ms')) or 0) / 1000 or _num((r or {}).get('vd')) or 0))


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
        pts = _points(it.get('curve'))
        if not pts:
            raise ValueError('retention: пустая кривая')
        data = {'curve': pts, 'duration': _num(it.get('duration'), int) or seconds_of(str(it.get('episode_id') or '') or episode_of(vid)) or None}
        org = _points(it.get('organic'), 3)   # (10.12, шаг 4) та же кривая без рекламных показов
        if org:
            data['organic'] = org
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


MARKS_S = (30, 60, 120, 180, 300)   # (25.12) сколько осталось на этой секунде: досмотр в процентах длины у роликов 18 и 29 минут не сравнить


def starts(curve: list | None) -> list:
    """Кривая удержания со временем НАЧАЛА кусков (30.12, задача 101). YouTube делит ролик на 100 кусков и пишет у каждого время КОНЦА (справка YouTube Analytics:
    elapsedVideoTimeRatio — «exclusive end of the interval»), а в число куска входит каждый, кто его застал хоть на миг. Значит, число говорит, сколько людей дошло
    до НАЧАЛА куска. Раньше Студия ставила его в конец — у 22-минутного выпуска на 13 секунд позже правды: «на 10-й секунде 99 из 100» вместо 86.
    Кривую, которая уже начинается с нуля, второй раз не двигаем."""
    c = [p for p in curve or [] if isinstance(p, (list, tuple)) and len(p) > 1 and p[0] is not None]
    if len(c) < 2 or float(c[0][0]) <= 0:
        return c
    step = float(c[1][0]) - float(c[0][0])
    return [[round(max(0.0, float(p[0]) - step), 6), *list(p)[1:]] for p in c]


def at_second(curve: list, dur, sec: float):
    """Доля зрителей на секунде sec — между соседними точками кривой по прямой: точка кривой — 1 % ролика, это 10–18 секунд.
    Раньше бралась ближайшая: «через 30 секунд» у одного выпуска значило 23-ю, у другого — 35-ю, и у начала это 5–15 процентных пунктов."""
    curve = starts(curve)
    if not curve or not dur or sec > dur:
        return None
    x = sec / dur
    a, b = [p for p in curve if p[0] <= x], [p for p in curve if p[0] >= x]
    if not a or not b:
        return (a or b)[-1 if a else 0][1]
    (x0, y0), (x1, y1) = a[-1][:2], b[0][:2]
    return round(y0 if x1 == x0 else y0 + (y1 - y0) * (x - x0) / (x1 - x0), 4)


def _retention(rows: list, full: bool = False) -> dict | None:
    rs = sorted((r for r in rows if r['kind'] == 'retention'), key=lambda r: r['day'])
    if not rs:
        return None
    last = rs[-1]['data']
    c = starts(last.get('curve'))
    if not c:
        return None

    def at(x):
        return min(c, key=lambda p: abs(p[0] - x))[1]
    drop = max(((c[i][1] - c[i + 1][1], c[i][0]) for i in range(len(c) - 1)), default=(0, 0))
    dur = last.get('duration') or 0
    out = {'day': rs[-1]['day'].isoformat(), 'at10': at(.1), 'at25': at(.25), 'at50': at(.5), 'at75': at(.75), 'at90': at(.9),
           'avg': round(sum(p[1] for p in c) / len(c), 4), 'steepest_at': drop[1],
           'steepest_min': round(drop[1] * dur / 60, 1) if dur else None, 'points': [p[:2] for p in c[::10]]}
    if dur and dur > 60:   # (09.12) первые 30 секунд — главное место, где уходят с новостей; (25.12) и дальше по секундам: 1, 2, 3, 5 минут
        out.update({f'at{s}s': at_second(c, dur, s) for s in MARKS_S if dur > s * 1.5 or s == 30})
    if full:   # (09.12) страница «YouTube подробно»: кривая целиком и сравнение с похожими по длине роликами YouTube
        out.update(curve=[p[:2] for p in c], duration=dur or None)
        rel = sorted(p[2] for p in c if len(p) > 2 and p[2] is not None)
        if rel:
            out['rel_median'] = rel[len(rel) // 2]
    return out


def _traffic(rows: list, full: bool = False) -> dict | None:
    rs = sorted((r for r in rows if r['kind'] == 'traffic'), key=lambda r: r['day'])
    if not rs:
        return None
    src = rs[-1]['data'].get('sources') or {}
    tot = sum(v[0] for v in src.values()) or 0
    top = sorted(src.items(), key=lambda kv: -kv[1][0])[:6]
    out = {'day': rs[-1]['day'].isoformat(), 'views': tot,
           'share': {k: round(v[0] / tot, 3) if tot else 0 for k, v in top}}
    if full:
        out['list'] = [{'key': k, 'name': TRAFFIC_RU.get(k, k), 'views': v[0], 'minutes': v[1] if len(v) > 1 else None,
                        'share': round(v[0] / tot, 3) if tot else 0} for k, v in sorted(src.items(), key=lambda kv: -kv[1][0])]
    return out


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
                                      **({k: ex[k] for k in ('avg_pct', 'avg_s', 'watch_min', 'subs', 'shares', 'complete', 'ret50', 'reposts', 'quotes', 'reactions', 'views_24h') if ex.get(k) is not None} if isinstance(ex, dict) else {})}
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
        from . import cover
        out['cover_face'] = cover.face_kind(cov)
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
    w = meta.get('words')
    if isinstance(w, dict) and w.get('v'):   # (11.12, шаг 9) слова и упаковка: метки заголовка, обложки и начала
        try:
            from . import words
            if words.flag_on(out['direction'] or 'news', ws):
                out['words'] = words._brief(w)['labels']
        except Exception as e:   # noqa — без меток слов страница цела
            log.warning('слова %s: %s', eid, e)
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


def _detail(eid: str, rows: list) -> dict | None:
    from . import retplus
    rs = sorted((r for r in rows if r['kind'] == 'retention'), key=lambda r: r['day'])
    if not rs or not (rs[-1]['data'].get('curve')):
        return None
    d = rs[-1]['data']
    out = retplus.for_episode(eid, d['curve'], d.get('duration'), d.get('organic'))
    out['day'] = rs[-1]['day'].isoformat()
    return out


def detail(eid: str, ws: str = config.WORKSPACE, main_video: str = '') -> dict | None:
    """(10.12, «Аналитик», шаг 4) Удержание подробно по главному ролику выпуска: retplus.analyze — точки с секундами, горячие места,
    сюжеты, «голые» куски, речь на кривой, признаки. Нет кривой — None."""
    rows = db.q("SELECT video_id, kind, day, data FROM studio_stats_yt WHERE workspace_id = %s AND episode_id = %s AND kind = 'retention' "
                'ORDER BY day', (ws, eid)) if db.table_exists('studio_stats_yt') else []
    vids = {}
    for r in rows:
        vids[r['video_id']] = vids.get(r['video_id'], 0) + 1
    if not vids:
        return None
    main_video = main_video or video_of(eid, ws)
    vid = main_video if main_video in vids else max(vids, key=vids.get)
    return _detail(eid, [r for r in rows if r['video_id'] == vid])


def hotspots(eid: str, ws: str = config.WORKSPACE, main_video: str = '') -> list:
    """Горячие места выпуска (для шага 5 «разбор видео»): резкие падения, рост (пересмотры), где бросают, куда перематывают —
    по порядку секунд, у каждого глава, вставка и фраза."""
    d = detail(eid, ws, main_video) or {}
    hs = d.get('hotspots') or {}
    return sorted((h for k in ('drops', 'rises', 'stopped', 'started') for h in hs.get(k) or []), key=lambda h: h.get('sec') or 0)


def video_of(eid: str, ws: str = config.WORKSPACE) -> str:
    """Сам выпуск на YouTube (не нарезка): из архива статистики, иначе из выпуска. Не знаем — пусто."""
    for table, sql, args in (('studio_stats_eps', "SELECT dests->'youtube'->>'id' AS v FROM studio_stats_eps WHERE workspace_id = %s AND episode_id = %s", (ws, eid)),
                             ('k_episodes', "SELECT coalesce(nullif(meta->>'yt_main', ''), youtube_id) AS v FROM k_episodes WHERE id = %s", (eid,))):
        v = (db.q1(sql, args) or {}).get('v') if db.table_exists(table) else ''
        if v:
            return v
    return ''


def summary(eid: str, ws: str = config.WORKSPACE, full: bool = False, main_video: str = '', plus: bool = False) -> dict:
    """Всё «глубокое» по выпуску: CTR (всего и за первую неделю), удержание (точки, где уходят), трафик, снимки на 1/7/30 день, метки.
    full — для страницы «YouTube подробно»: кривая удержания целиком и все источники трафика. main_video — id самого выпуска на
    YouTube; пусто — найдём сами (02.01.27: без него главным становился ролик с большим числом показов, и у выпуска 23.12 это была нарезка)."""
    main_video = main_video or video_of(eid, ws)
    rows = db.q('SELECT video_id, kind, day, data FROM studio_stats_yt WHERE workspace_id = %s AND episode_id = %s ORDER BY day',
                (ws, eid)) if db.table_exists('studio_stats_yt') else []
    pub = _pub_day(eid, ws)
    main = {}
    for r in rows:   # главный ролик — тот, у которого больше всего показов/записей (шортсы — отдельно)
        main[r['video_id']] = main.get(r['video_id'], 0) + (int(r['data'].get('impressions') or 0) if r['kind'] == 'reach' else 1)
    vids = sorted(main, key=lambda v: -main[v])
    if main_video and vids:   # о самом выпуске данных ещё нет — так и будет «нет данных», а не числа нарезки
        vids = [main_video] + [v for v in vids if v != main_video]
    out = {'published': pub.isoformat() if pub else None, 'labels': labels(eid, ws), 'snapshots': snapshots(eid, pub, ws)}
    if vids:
        top = [r for r in rows if r['video_id'] == vids[0]]
        out.update(video_id=vids[0], reach=_reach(top, pub), retention=_retention(top, full), traffic=_traffic(top, full))
        if full and plus:   # (10.12, шаг 4) все 100 точек с секундами, горячие места, сюжеты, «голые» куски, речь на кривой
            try:
                out['detail'] = _detail(eid, top)
                try:   # (11.12, шаг 5) «Где уходили и что было на экране» — разбор кадров Gemini
                    from . import video_review
                    if out['detail'] is not None:
                        out['detail']['review'] = video_review.public(eid, ws)
                except Exception as e:   # noqa — без разбора страница цела
                    log.warning('разбор видео %s: %s', eid, e)
            except Exception as e:   # дополнение: сводка без него цела
                log.warning('удержание подробно %s: %s', eid, e)
                out['detail'] = {'error': str(e)[:200]}
        if full and plus:
            try:   # (11.12, шаг 6) комментарии зрителей всех площадок: сколько, тон, темы
                from . import comments
                out['comments'] = comments.summary(eid, ws)
            except Exception as e:   # noqa — без комментариев страница цела
                log.warning('комментарии %s: %s', eid, e)
        if len(vids) > 1:
            out['other_videos'] = {v: _reach([r for r in rows if r['video_id'] == v], pub) for v in vids[1:6]}
    return out


# ---------- страница «YouTube подробно» (09.12): выпуски направления, сравнение, CTR по шаблонам обложки, как идёт сбор ----------
def _fmt_day(v) -> str:
    try:
        return dt.datetime.fromisoformat(str(v).replace('Z', '+00:00')).astimezone(ZoneInfo('Europe/Sofia')).strftime('%d.%m %H:%M')
    except ValueError:
        return str(v or '')[:16]


def collect_state(did: str, ws: str = config.WORKSPACE) -> dict:
    """Как идёт сбор у канала направления — словами для страницы: CTR (ждёт входа / ждёт отчётов / идёт) и удержание с трафиком."""
    ch = CHANNEL.get(did, 'news')
    st = status(ws)
    runs = st.get('runs') or {}
    rch, deep = runs.get('reach_' + ch) or {}, runs.get('deep_' + ch) or {}
    last_reach = None
    if db.table_exists('studio_stats_yt'):
        r = db.q1("SELECT max(y.day) AS d FROM studio_stats_yt y JOIN k_episodes e ON e.id = y.episode_id WHERE y.workspace_id = %s "
                  "AND y.kind = 'reach' AND coalesce(e.direction_id, 'news') = %s", (ws, did)) if db.table_exists('k_episodes') else None
        last_reach = (r or {}).get('d')
    err = str(rch.get('error') or '')
    if last_reach:
        ctr = {'state': 'ok', 'text': f'отчёты приходят, последний — за {last_reach.strftime("%d.%m")}' +
               (f'; последняя попытка с ошибкой: {err[:140]}' if rch and not rch.get('ok') else '')}
    elif not rch:
        ctr = {'state': 'off', 'text': 'для этого канала CTR ещё не подключён: нужен вход n8n с правом на отчёты YouTube'}
    elif not rch.get('ok') and any(s in err for s in ('insufficient', 'scope', 'SCOPE', 'PERMISSION_DENIED', 'Forbidden')):
        ctr = {'state': 'need_cred', 'text': 'ждёт вход n8n «Google OAuth2 API» с правом на отчёты YouTube (yt-analytics.readonly)'}
    elif not rch.get('ok') and any(s in err for s in ('has not been used', 'disabled', 'SERVICE_DISABLED', 'accessNotConfigured')):
        ctr = {'state': 'need_api', 'text': 'в Google Cloud не включён «YouTube Reporting API»'}
    elif not rch.get('ok'):
        ctr = {'state': 'error', 'text': 'ошибка: ' + err[:200]}
    else:
        since = rch.get('first_ok') or rch.get('at')
        ctr = {'state': 'waiting', 'text': f'задание отчётов создано {_fmt_day(since)}; первые цифры YouTube отдаёт через 1–2 суток, '
                                           'сразу и за 30 дней назад'}
    if rch.get('at'):
        ctr['at'] = rch['at']
    if not deep:
        dp = {'state': 'off', 'text': 'ещё не собирали: начнётся, когда ролику исполнится 2 дня'}
    elif deep.get('ok'):
        dp = {'state': 'ok', 'text': f'собираются раз в сутки, последний сбор — {_fmt_day(deep.get("at"))}'}
    else:
        dp = {'state': 'error', 'text': f'последний сбор {_fmt_day(deep.get("at"))} с ошибкой: {str(deep.get("error") or "")[:200]}'}
    return {'channel': ch, 'ctr': ctr, 'deep': dp}


def page(did: str, ws: str = config.WORKSPACE, limit: int = 20) -> dict:
    """Страница «YouTube подробно»: опубликованные на YouTube выпуски направления (новые сверху) — у каждого сводка с кривой
    удержания целиком; CTR по шаблонам обложки (когда есть показы); как идёт сбор. Только чтение, без ИИ."""
    from . import cover, stats
    dirs = db.q('SELECT id, name, accent_color, fx_yt_deep FROM studio_directions WHERE workspace_id = %s ORDER BY id', (ws,)) \
        if db.table_exists('studio_directions') else []
    d = next((x for x in dirs if x['id'] == did), None) or {'id': did, 'name': did}
    from . import retplus
    plus = retplus.on(did, ws)   # (10.12, шаг 4) «Удержание подробно»
    eps = []
    for item in stats._published(ws):
        r = item['row']
        if (r.get('direction_id') or '—') != did:
            continue
        yt = (item.get('dests') or {}).get('youtube') or {}
        vid = yt.get('id') or r.get('youtube_id')
        if not vid:
            continue
        try:
            s = summary(r['id'], ws, full=True, main_video=vid, plus=plus)
        except Exception as e:   # одна сводка с ошибкой не роняет страницу
            log.warning('страница YouTube подробно, %s: %s', r['id'], e)
            s = {'error': str(e)[:200]}
        lab = s.get('labels') or {}
        if lab.get('cover_template'):
            t = cover.TEMPLATES.get(lab['cover_template']) or {}
            c = cover.COLORS.get(lab.get('cover_color') or '')
            lab.update(cover_name=t.get('name') or lab['cover_template'], cover_hex=c[0] if c else '', cover_color_name=c[1] if c else '')
        eps.append({'id': r['id'], 'title': stats._title(r), 'deleted': r.get('status') == 'deleted', 'youtube_id': vid,
                    'url': yt.get('url') or 'https://youtu.be/' + vid,
                    'recorded': r['created_at'].isoformat() if isinstance(r.get('created_at'), dt.datetime) else None, **s})
        if len(eps) >= limit:
            break
    by_tpl = {}   # CTR по шаблонам обложки — взвешенно по показам; за первую неделю выпуска (одинаковый возраст), нет её — за всё время
    for e in eps:
        rc, lab = e.get('reach') or {}, e.get('labels') or {}
        rc = rc.get('week1') or rc
        if not rc.get('impressions') or not lab.get('cover_template'):
            continue
        b = by_tpl.setdefault(lab['cover_template'], {'template': lab['cover_template'], 'name': lab.get('cover_name') or lab['cover_template'],
                                                      'episodes': 0, 'impressions': 0, 'clicks': 0.0})
        b['episodes'] += 1
        b['impressions'] += rc['impressions']
        b['clicks'] += rc['impressions'] * (rc.get('ctr') or 0)
    tpl = [{**{k: v for k, v in b.items() if k != 'clicks'}, 'ctr': round(b['clicks'] / b['impressions'], 4) if b['impressions'] else None}
           for b in sorted(by_tpl.values(), key=lambda b: -b['impressions'])]
    return {'direction': {'id': d['id'], 'name': d.get('name') or did, 'color': d.get('accent_color') or '',
                          'on': str(d.get('fx_yt_deep') or 'FALSE').upper() == 'TRUE', 'plus': plus},
            'directions': [{'id': x['id'], 'name': x.get('name') or x['id'], 'on': str(x.get('fx_yt_deep') or 'FALSE').upper() == 'TRUE'}
                           for x in dirs],
            'state': collect_state(did, ws), 'by_template': tpl, 'episodes': eps}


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
