"""Статистика выпусков по площадкам: куда ушёл выпуск и сколько набрал (просмотры, лайки, комментарии).

Показываем по направлениям: заходишь в «Статистику» → направление → его выпуски, у каждого видно, куда опубликован
(YouTube, Facebook, Threads, Telegram) и числа. Числа храним в studio_stats и обновляем по расписанию — не на каждый заход,
чтобы не жечь квоты (у площадок эти цифры бесплатные, ИИ тут не нужен).

Кто что собирает (с 03.12):
- Facebook и Threads — сама Студия, токенами из vault (тот же путь, что и публикация): выпуски последних 4 суток —
  каждый час, все — раз в 6 часов.
- YouTube — живёт в n8n (там вход), поэтому числа досылает n8n «К8 · Статистика YouTube» каждый час в POST /internal/stats:
  просмотры, лайки, комментарии (Data API) и, если включён YouTube Analytics API, средний просмотр, % досмотра,
  время просмотра, подписки и репосты — в extra (avg_s, avg_pct, watch_min, subs, shares; an_err — почему аналитики нет).
- Telegram — просмотры поста официальный бот не отдаёт, но у публичного канала они видны на его веб-странице
  (t.me/s/канал): Студия читает оттуда просмотры своих постов (выпуск и шортсы) вместе с Facebook и Threads (с 03.12).
  У закрытого канала (ссылка t.me/c/…) веб-страницы нет — там по-прежнему «опубликовано» и ссылка.

Пустое число (площадка скрыла лайки, аналитика не ответила) старое не затирает; extra дописывается, а не заменяется.

Комментарии пока не собираем, но место под них в базе есть (studio_stats.comments_data) — добавим позже без переделки.
"""
import logging
import re
import time

from . import config, db

log = logging.getLogger('studio.stats')

# как показываем площадки (порядок — как в карточке выпуска)
PLATFORMS = (
    ('youtube', 'YouTube'),
    ('facebook', 'Facebook'),
    ('threads', 'Threads'),
    ('instagram', 'Instagram'),
    ('telegram', 'Telegram'),
)
PLATS = [p for p, _ in PLATFORMS]
NUMS = ('views', 'likes', 'comments')
PUBLISHED = ('published', 'partial')


def _dests(r: dict) -> dict:
    """Куда выпуск опубликован — по данным, которые уже лежат в выпуске (без обращения к площадкам)."""
    m = r.get('meta') or {}
    soc = m.get('social') or {}
    out = {}
    if r.get('youtube_id'):
        out['youtube'] = {'id': r['youtube_id'], 'url': 'https://youtu.be/' + r['youtube_id']}
    if m.get('fb_video_id'):
        out['facebook'] = {'id': str(m['fb_video_id']), 'url': (soc.get('facebook') or {}).get('url') or m.get('fb_url') or ''}
    if m.get('threads_post_id'):
        out['threads'] = {'id': str(m['threads_post_id']), 'url': (soc.get('threads') or {}).get('url') or m.get('threads_url') or ''}
    reels = [v for v in (m.get('ig_reels') or {}).values() if isinstance(v, dict) and v.get('id')]
    if reels:  # (04.12) Instagram: Reels из шортсов — числа складываем по всем
        out['instagram'] = {'id': str(reels[0]['id']), 'url': reels[0].get('url') or m.get('ig_url') or '', 'reels': [str(v['id']) for v in reels]}
    tp = m.get('tg_post') or m.get('tg_video') or {}   # (19.12) tg_video — ролик коротких новостей видео в канал (КН4)
    if tp.get('message_id'):
        out['telegram'] = {'id': str(tp['message_id']), 'url': tp.get('url') or '',
                           'shorts': [str(x.get('message_id')) for x in (m.get('tg_shorts') or {}).values()
                                      if isinstance(x, dict) and x.get('message_id')]}
    return out


def _title(r: dict) -> str:
    sc = r.get('script') or {}
    if isinstance(sc, str):
        import json
        try:
            sc = json.loads(sc)
        except ValueError:
            sc = {}
    return sc.get('yt_title') or sc.get('title') or (r.get('meta') or {}).get('title') or r['id']


def _live(ws: str):
    """Живые выпуски (ещё есть в Студии), которые куда-то опубликованы, новые сверху."""
    if not db.table_exists('k_episodes'):
        return []
    rows = db.q("SELECT id, direction_id, status, script, meta, youtube_id, created_at, updated_at FROM k_episodes "
                "WHERE status = ANY(%s) ORDER BY updated_at DESC", (list(PUBLISHED),))
    out = []
    for r in rows:
        d = _dests(r)
        if d:
            out.append({'row': r, 'dests': d})
    return out


# ---------- архив статистики (03.12): удалённый выпуск остаётся в статистике, и его числа дальше собираются ----------

def remember(items: list, ws: str = config.WORKSPACE) -> int:
    """Запомнить в архиве, куда опубликованы выпуски (название, направление, площадки). Повтор — просто обновляет."""
    if not items or not db.table_exists('studio_stats_eps'):
        return 0
    from psycopg.types.json import Jsonb
    n = 0
    for it in items:
        r = it['row']
        try:
            db.x('INSERT INTO studio_stats_eps (workspace_id, episode_id, direction_id, title, dests, created_at, published_at, updated_at) '
                 'VALUES (%s, %s, %s, %s, %s, %s, %s, now()) ON CONFLICT (workspace_id, episode_id) DO UPDATE SET '
                 'direction_id = EXCLUDED.direction_id, title = EXCLUDED.title, dests = EXCLUDED.dests, '
                 'created_at = COALESCE(studio_stats_eps.created_at, EXCLUDED.created_at), published_at = EXCLUDED.published_at, updated_at = now()',
                 (ws, r['id'], r.get('direction_id'), _title(r), Jsonb(it['dests']), r.get('created_at'), r.get('updated_at')))
            n += 1
        except Exception as e:  # архив — подстраховка: не вышло — статистика живых выпусков работает как раньше
            log.warning('архив статистики %s: %s', r.get('id'), e)
    return n


def forget_episode(eid: str, ws: str = config.WORKSPACE) -> bool:
    """Выпуск удаляют из Студии: перед этим запоминаем его в архиве и ставим отметку «удалён». Числа (studio_stats) не трогаем."""
    try:
        live = [it for it in _live(ws) if it['row']['id'] == eid]
        remember(live, ws)
        if db.table_exists('studio_stats_eps'):
            return db.x('UPDATE studio_stats_eps SET deleted_at = now() WHERE workspace_id = %s AND episode_id = %s', (ws, eid)) > 0
    except Exception as e:
        log.warning('архив статистики при удалении %s: %s', eid, e)
    return False


def _archived(ws: str, skip: set):
    """Выпуски из архива, которых в Студии уже нет — в том же виде, что и живые."""
    if not db.table_exists('studio_stats_eps'):
        return []
    out = []
    for a in db.q('SELECT episode_id, direction_id, title, dests, created_at, published_at FROM studio_stats_eps WHERE workspace_id = %s', (ws,)):
        if a['episode_id'] in skip or not a.get('dests'):
            continue
        row = {'id': a['episode_id'], 'direction_id': a.get('direction_id'), 'status': 'deleted', 'script': {'title': a.get('title') or a['episode_id']},
               'meta': {}, 'youtube_id': (a['dests'].get('youtube') or {}).get('id'), 'created_at': a.get('created_at') or a.get('published_at'),
               'updated_at': a.get('published_at') or a.get('created_at')}
        out.append({'row': row, 'dests': a['dests']})
    return out


def _published(ws: str):
    """Все опубликованные выпуски для статистики: живые + удалённые из Студии (из архива), новые сверху."""
    live = _live(ws)
    try:
        arch = _archived(ws, {it['row']['id'] for it in live})
    except Exception as e:
        log.warning('архив статистики: %s', e)
        arch = []
    if not arch:
        return live
    import datetime as _dt
    far = _dt.datetime(1970, 1, 1, tzinfo=_dt.timezone.utc)
    return sorted(live + arch, key=lambda it: it['row'].get('updated_at') or far, reverse=True)


def _nums(ws: str) -> dict:
    """Сохранённые числа: {episode_id: {platform: {views, likes, comments, checked_at, extra}}}."""
    if not db.table_exists('studio_stats'):
        return {}
    out: dict = {}
    for s in db.q('SELECT episode_id, platform, views, likes, comments, extra, checked_at FROM studio_stats WHERE workspace_id = %s', (ws,)):
        out.setdefault(s['episode_id'], {})[s['platform']] = {
            'views': s.get('views'), 'likes': s.get('likes'), 'comments': s.get('comments'),
            'extra': s.get('extra') or {}, 'checked_at': s['checked_at'].isoformat() if s.get('checked_at') else None}
    return out


def _ep_platforms(dests: dict, nums: dict) -> list:
    """Список площадок выпуска с числами и ссылкой — в порядке PLATFORMS."""
    res = []
    for p, label in PLATFORMS:
        if p not in dests:
            continue
        st = (nums or {}).get(p) or {}
        res.append({'platform': p, 'label': label, 'url': dests[p].get('url') or '',
                    'views': st.get('views'), 'likes': st.get('likes'), 'comments': st.get('comments'),
                    'extra': st.get('extra') or {}, 'checked_at': st.get('checked_at'),
                    'no_counts': p == 'telegram' and st.get('views') is None})
    return res


def directions(ws: str = config.WORKSPACE) -> dict:
    """Список направлений, у которых есть опубликованные выпуски, с итогами по числам."""
    pub = _published(ws)
    nums = _nums(ws)
    names = {r['id']: (r['name'], r.get('accent_color') or '', r.get('format') or 'horizontal')   # (19.12) format — «Новости · короткие» рядом с длинными
             for r in db.q("SELECT id, name, accent_color, to_jsonb(studio_directions)->>'format' AS format FROM studio_directions WHERE workspace_id = %s", (ws,))} \
        if db.table_exists('studio_directions') else {}
    by: dict = {}
    for item in pub:
        did = item['row']['direction_id'] or '—'
        g = by.setdefault(did, {'id': did, 'name': (names.get(did) or (did,))[0], 'color': (names.get(did) or ('', ''))[1],
                               'format': (names.get(did) or ('', '', 'horizontal'))[2],
                               'episodes_n': 0, 'views': 0, 'views_threads': 0, 'likes': 0, 'comments': 0, 'shares': 0, 'last': None, 'has_counts': False})
        g['episodes_n'] += 1
        up = item['row'].get('updated_at')
        if up and (not g['last'] or up.isoformat() > g['last']):
            g['last'] = up.isoformat()
        for p in item['dests']:
            st = (nums.get(item['row']['id']) or {}).get(p) or {}
            for n in NUMS:
                if isinstance(st.get(n), int):
                    g[n] += st[n]
                    g['has_counts'] = True
            if p == 'threads' and isinstance(st.get('views'), int):  # (14.12) Threads отдельно: просмотров много, толку мало
                g['views_threads'] += st['views']
            ex = st.get('extra') or {}  # (05.12) репосты: Facebook — shares, Threads — reposts (+ цитаты)
            for k in ('shares', 'reposts', 'quotes'):
                if isinstance(ex.get(k), int):
                    g['shares'] += ex[k]
    # (04.12) вкладка у каждого включённого направления — даже без выпусков (пустая: «появятся, когда опубликуешь»)
    rows = db.q("SELECT id, name, accent_color, enabled FROM studio_directions WHERE workspace_id = %s ORDER BY sort, created_at, id", (ws,)) \
        if db.table_exists('studio_directions') else []
    for r in rows:
        if r['id'] not in by and r.get('enabled') == 'TRUE':
            by[r['id']] = {'id': r['id'], 'name': r['name'], 'color': r.get('accent_color') or '', 'format': (names.get(r['id']) or ('', '', 'horizontal'))[2],
                           'episodes_n': 0, 'views': 0, 'views_threads': 0, 'likes': 0,
                           'comments': 0, 'shares': 0, 'last': None, 'has_counts': False}
    order = {r['id']: i for i, r in enumerate(rows)}
    dirs = sorted(by.values(), key=lambda g: order.get(g['id'], 999))
    return {'directions': dirs, 'platforms': [{'id': p, 'label': t} for p, t in PLATFORMS]}


def by_direction(did: str, ws: str = config.WORKSPACE) -> dict:
    """Выпуски направления с числами по площадкам."""
    nums = _nums(ws)
    name = db.q1('SELECT name, accent_color FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, did)) if db.table_exists('studio_directions') else None
    eps = []
    for item in _published(ws):
        r = item['row']
        if (r['direction_id'] or '—') != did:
            continue
        eps.append({'id': r['id'], 'title': _title(r), 'status': r['status'], 'at': r['updated_at'].isoformat() if r.get('updated_at') else None,
                    'rec': r['created_at'].isoformat() if r.get('created_at') else None,
                    'platforms': _ep_platforms(item['dests'], nums.get(r['id']) or {})})
    return {'direction': {'id': did, 'name': (name or {}).get('name') or did, 'color': (name or {}).get('accent_color') or ''},
            'episodes': eps, 'platforms': [{'id': p, 'label': t} for p, t in PLATFORMS], 'followers': _safe_followers(did, ws)}


def _safe_followers(did, ws):
    try:
        return followers(did, 60, ws)
    except Exception as e:  # noqa — без подписчиков страница всё равно открывается
        log.warning('подписчики %s: %s', did, e)
        return {'platforms': [], 'days': []}


# ---------- запись чисел ----------

def _clean_extra(x) -> dict:
    """extra от площадки: только простые значения (числа, короткие строки, null), не больше 30 ключей."""
    if not isinstance(x, dict):
        return {}
    out = {}
    for k, v in list(x.items())[:30]:
        k = str(k)[:40]
        if v is None or isinstance(v, bool) or isinstance(v, (int, float)):
            out[k] = v
        elif isinstance(v, str):
            out[k] = v[:300]
    return out


# (14.12) Meta иногда отдаёт просмотры 0 (или меньше прежнего) при живых лайках: в ночь на 14.12 — Threads по всем постам
# и Facebook по 5 выпускам; ноль записывался поверх настоящих чисел («Без сказок» 13.12 — 69 672, 14.12 — 8 812).
# Просмотры «за всё время» не падают: меньше прежнего максимума — держим максимум, сырое число площадки — в extra.views_api.
GROW_ONLY = ('facebook', 'threads', 'instagram')


def _hold_views(ws: str, episode_id: str, platform: str, views: int, extra: dict) -> int:
    try:
        r = db.q1("SELECT GREATEST((SELECT MAX(views) FROM studio_stats_daily WHERE workspace_id = %s AND episode_id = %s AND platform = %s), "
                  "(SELECT views FROM studio_stats WHERE workspace_id = %s AND episode_id = %s AND platform = %s)) AS m",
                  (ws, episode_id, platform, ws, episode_id, platform))
        best = (r or {}).get('m')
    except Exception as e:  # noqa — без истории число записывается как пришло
        log.warning('просмотры %s %s: прежний максимум не прочитан: %s', episode_id, platform, e)
        return views
    if best is not None and views < best:
        log.info('просмотры %s %s: площадка дала %s, держим %s', episode_id, platform, views, best)
        extra['views_api'] = views
        return int(best)
    extra['views_api'] = None
    return views


def ingest(episode_id: str, platform: str, data: dict, ws: str = config.WORKSPACE, early: bool = True) -> dict:
    """Сохранить числа по одной площадке выпуска. Для POST /internal/stats (YouTube из n8n) и своего сбора."""
    episode_id = str(episode_id or '').strip()
    platform = str(platform or '').strip()
    if not episode_id or platform not in PLATS:
        raise ValueError('Нужны episode_id и известная площадка')

    def num(v):
        try:
            return max(0, int(v)) if v is not None and str(v) != '' else None
        except (TypeError, ValueError):
            return None
    extra = _clean_extra(data.get('extra'))
    views = num(data.get('views'))
    if views is not None and platform in GROW_ONLY:
        views = _hold_views(ws, episode_id, platform, views, extra)
    # пустое число не затирает старое (лайки скрыты, площадка не ответила); extra дописывается к старому
    db.x("INSERT INTO studio_stats (workspace_id, episode_id, platform, views, likes, comments, extra, checked_at) "
         "VALUES (%s, %s, %s, %s, %s, %s, %s, now()) "
         "ON CONFLICT (workspace_id, episode_id, platform) DO UPDATE SET views = COALESCE(EXCLUDED.views, studio_stats.views), "
         "likes = COALESCE(EXCLUDED.likes, studio_stats.likes), comments = COALESCE(EXCLUDED.comments, studio_stats.comments), "
         "extra = COALESCE(studio_stats.extra, '{}'::jsonb) || EXCLUDED.extra, checked_at = now()",
         (ws, episode_id, platform, views, num(data.get('likes')), num(data.get('comments')), db.Jsonb(extra)))
    try:  # (05.12) история по дням — для аналитики «какой выпуск сколько набрал к какому дню»
        db.x("INSERT INTO studio_stats_daily (workspace_id, day, episode_id, platform, views, likes, comments, extra) "
             "SELECT workspace_id, %s, episode_id, platform, views, likes, comments, extra FROM studio_stats "
             "WHERE workspace_id = %s AND episode_id = %s AND platform = %s "
             "ON CONFLICT (workspace_id, day, episode_id, platform) DO UPDATE SET views = EXCLUDED.views, likes = EXCLUDED.likes, "
             "comments = EXCLUDED.comments, extra = EXCLUDED.extra, at = now()", (today(), ws, episode_id, platform))
    except Exception as e:  # история — дополнение, основное число уже записано
        log.warning('история статистики: %s', e)
    if early and platform in ('youtube', 'facebook', 'threads', 'telegram'):
        try:  # (10.12, Аналитик шаг 2) ранний замер с возрастом выпуска — для «ровесников» (fx_early_stats)
            from . import peers
            peers.note(episode_id, platform, views, num(data.get('likes')), num(data.get('comments')), ws=ws)
        except Exception as e:  # ранние замеры — дополнение
            log.warning('ранний замер %s %s: %s', episode_id, platform, e)
    return {'ok': True, 'episode_id': episode_id, 'platform': platform}


# ---------- сбор Facebook и Threads (сама Студия) ----------

def _fb_total(x):
    v = ((x or {}).get('summary') or {}).get('total_count')
    return v if isinstance(v, int) else None


def _fb_max(a, b):
    return b if a is None else (a if b is None else max(a, b))


def _fb_stats(video_id: str, token: str, deep: bool = False) -> dict | None:
    """(05.12) Facebook — каждое число отдельным запросом. Причина: выпуск 04.12 получил комментарии зрителей, и общий запрос
    «просмотры + лайки + комментарии» стал падать целиком (#10: комментарии людей — это право pages_read_user_content, у нас его нет) —
    числа выпуска застыли (255 просмотров, 0 лайков). Теперь: не вышло одно число — остальные собираются.
    Лайки, которые видно на странице («75»), — реакции поста с видео; репосты — shares поста; берём большее из видео и поста."""
    from . import meta

    def get(obj, fields):
        try:
            return meta._call('GET', meta.GRAPH + f'/{obj}', {'fields': fields, 'access_token': token}), ''
        except Exception as e:  # noqa — одно поле не отдали: остальные числа не теряем
            log.info('FB %s %s: %s', obj, fields, e)
            return {}, str(e)[:200]
    r, err = get(video_id, 'views')
    if err and 'views' not in r:
        r2, err2 = get(video_id, 'likes.summary(true).limit(0)')
        if err2:  # видео вообще не читается — как раньше: без чисел
            return None
    out = {'views': r.get('views'), 'likes': None, 'comments': None, 'extra': {}}
    a, _ = get(video_id, 'likes.summary(true).limit(0)')
    out['likes'] = _fb_total(a.get('likes'))
    a, _ = get(video_id, 'reactions.summary(total_count).limit(0)')
    out['likes'] = _fb_max(out['likes'], _fb_total(a.get('reactions')))
    a, cerr = get(video_id, 'comments.summary(true).limit(0)')
    out['comments'] = _fb_total(a.get('comments'))
    a, perr = get(video_id, 'post_id,from{id}')
    pid, page = str(a.get('post_id') or ''), str((a.get('from') or {}).get('id') or '')
    if pid:
        full = pid if '_' in pid or not page else f'{page}_{pid}'
        b, serr = get(full, 'shares')
        if not serr:
            out['extra']['shares'] = int(((b.get('shares') or {}).get('count')) or 0)
        b, _ = get(full, 'reactions.summary(total_count).limit(0)')
        out['likes'] = _fb_max(out['likes'], _fb_total(b.get('reactions')))
        b, c2 = get(full, 'comments.summary(total_count).limit(0)')
        out['comments'] = _fb_max(out['comments'], _fb_total(b.get('comments')))
        cerr = '' if out['comments'] is not None else (c2 or cerr)
    out['extra']['comments_err'] = cerr if out['comments'] is None else ''
    out['extra']['post_err'] = perr
    if deep:   # (11.12, Аналитик шаг 6, fx_comments) время просмотра и удержание Facebook; total_video_impressions не берём — Meta его убирает
        out['extra'].update(fb_insights(video_id, token))
    return out


FB_INS = 'total_video_avg_time_watched,total_video_view_total_time,total_video_complete_views,total_video_retention_graph'
# (29.12, задача 98) Видео страницы Facebook теперь считает Reels: по прежним именам отвечает пустым списком без ошибки. У Reels свои имена,
# досмотров среди них нет
FB_INS_REELS = {'post_video_avg_time_watched': 'total_video_avg_time_watched', 'post_video_view_time': 'total_video_view_total_time',
                'post_video_retention_graph': 'total_video_retention_graph'}


def fb_insights(video_id: str, token: str) -> dict:
    """/{видео}/video_insights → avg_s (средний просмотр, с), watch_min (всего минут), complete (досмотров), ret50 и ret_graph
    (доля смотрящих по 40 отрезкам ролика, строкой). Пустое не возвращаем — старое не затирается."""
    from . import meta
    try:
        rows = meta._call('GET', meta.GRAPH + f'/{video_id}/video_insights', {'metric': FB_INS, 'period': 'lifetime', 'access_token': token}).get('data') or []
    except Exception as e:  # noqa — нет права read_insights у страницы и т. п.: числа выпуска собираются как раньше
        log.info('FB video_insights %s: %s', video_id, e)
        return {'ins_err': str(e)[:200]}
    if not any((m.get('values') or [{}])[0].get('value') for m in rows):   # пусто — это Reels: спрашиваем их именами
        try:
            rows = meta._call('GET', meta.GRAPH + f'/{video_id}/video_insights', {'metric': ','.join(FB_INS_REELS), 'period': 'lifetime', 'access_token': token}).get('data') or []
        except Exception as e:  # noqa
            log.info('FB video_insights, Reels %s: %s', video_id, e)
            return {'ins_err': ('Reels: ' + str(e))[:200]}
        if not rows:
            return {'ins_err': 'Facebook пока не отдал время просмотра (ответ пустой)'}
    val = {}
    for m in rows:
        v = m.get('values') or []
        val[FB_INS_REELS.get(m.get('name'), m.get('name'))] = v[0].get('value') if v and isinstance(v[0], dict) else None
    out = {'ins_err': ''}
    if isinstance(val.get('total_video_avg_time_watched'), (int, float)):
        out['avg_s'] = round(val['total_video_avg_time_watched'] / 1000.0, 1)
    if isinstance(val.get('total_video_view_total_time'), (int, float)):
        out['watch_min'] = round(val['total_video_view_total_time'] / 60000.0, 1)
    if isinstance(val.get('total_video_complete_views'), (int, float)):
        out['complete'] = int(val['total_video_complete_views'])
    g = val.get('total_video_retention_graph')
    if isinstance(g, dict) and g:
        pts = [float(g[k]) for k in sorted(g, key=lambda k: int(k)) if isinstance(g[k], (int, float))]
        if pts and max(pts) > 1.5:   # Reels могут отдать проценты, а не доли
            pts = [p / 100 for p in pts]
        if pts:
            out['ret_graph'] = ','.join(f'{p:.2f}'.rstrip('0').rstrip('.') for p in pts)[:290]
            out['ret50'] = round(pts[len(pts) // 2], 3)
    return out


def _threads_stats(post_id: str, token: str, chain: list | None = None, own: str = '', deep: bool = False) -> dict | None:
    from . import meta
    try:
        rows = meta._call('GET', meta.THREADS + f'/v1.0/{post_id}/insights', {'metric': 'views,likes,replies,reposts,quotes', 'access_token': token}).get('data') or []
        if deep:   # (11.12, шаг 6) shares у Meta «в разработке»: не отдали — остальное цело
            try:
                rows += meta._call('GET', meta.THREADS + f'/v1.0/{post_id}/insights', {'metric': 'shares', 'access_token': token}).get('data') or []
            except Exception as e:  # noqa
                log.info('Threads shares %s: %s', post_id, e)
    except Exception as e:  # чаще всего — у входа в Threads нет права threads_manage_insights: причина видна в «Статистике»
        log.info('Threads статистика %s: %s', post_id, e)
        return {'views': None, 'likes': None, 'comments': None, 'extra': {'err': str(e)[:280]}}
    val = {}
    for m in rows:
        v = m.get('values') or []
        val[m.get('name')] = (v[0].get('value') if v else None) if isinstance(v, list) else m.get('total_value', {}).get('value')
    # (05.12) «replies» у Threads считает и наши посты цепочки (продолжение выпуска) — это не комментарии.
    # Считаем ответы других людей по всей ветке; не дали прав на ответы — вычитаем свои посты цепочки
    raw, mine = val.get('replies'), {str(x) for x in (chain or [])}
    real = None
    try:
        conv, after = [], None
        for _ in range(10):
            q = {'fields': 'id,username', 'limit': 100, 'access_token': token}
            if after:
                q['after'] = after
            page = meta._call('GET', meta.THREADS + f'/v1.0/{post_id}/conversation', q)
            conv += page.get('data') or []
            after = ((page.get('paging') or {}).get('cursors') or {}).get('after') if (page.get('paging') or {}).get('next') else None
            if not after:
                break
        real = sum(1 for c in conv if str(c.get('id')) not in mine and (not own or str(c.get('username') or '').lower() != own.lower()))
    except Exception as e:  # noqa — нет права на чтение ответов
        log.info('Threads ответы %s: %s', post_id, e)
        if raw is not None:
            real = max(0, int(raw) - max(0, len(mine) - 1))
    return {'views': val.get('views'), 'likes': val.get('likes'), 'comments': real,
            'extra': dict({k: val.get(k) for k in ('reposts', 'quotes', 'shares') if val.get(k) is not None}, err='', replies_raw=raw)}


def _ig_stats(media_ids: list, token: str, host: str = '') -> dict | None:
    """Instagram: Reels выпуска — просмотры, лайки, комментарии (сумма по всем Reels)."""
    from . import meta
    host = host or meta.IG_GRAPH + '/v21.0'
    tot = {'views': 0, 'likes': 0, 'comments': 0}
    seen = False
    for mid in media_ids[:10]:
        try:
            r = meta._call('GET', host + f'/{mid}', {'fields': 'like_count,comments_count', 'access_token': token})
            tot['likes'] += int(r.get('like_count') or 0)
            tot['comments'] += int(r.get('comments_count') or 0)
            seen = True
            try:
                ins = meta._call('GET', host + f'/{mid}/insights', {'metric': 'views', 'access_token': token}).get('data') or []
                for m in ins:
                    v = m.get('values') or []
                    tot['views'] += int((v[0].get('value') if v else (m.get('total_value') or {}).get('value')) or 0)
            except Exception:  # noqa — просмотры могут быть недоступны: лайки и комментарии всё равно есть
                pass
        except Exception as e:  # noqa
            log.info('Instagram статистика %s: %s', mid, e)
            return {'views': None, 'likes': None, 'comments': None, 'extra': {'err': str(e)[:280]}} if not seen else None
    return dict(tot, extra={'reels': len(media_ids), 'err': ''}) if seen else None


# ---------- просмотры Telegram с веб-страницы публичного канала (без бота и ключей) ----------
TG_POST = re.compile(r'^https://t\.me/([A-Za-z0-9_]{4,64})/(\d+)$')


def _tg_num(s: str):
    """«1.2K» → 1200, «3,4M» → 3400000, «987» → 987."""
    m = re.match(r'\s*([\d.,]+)\s*([KMkm]?)', str(s or ''))
    if not m:
        return None
    try:
        v = float(m.group(1).replace(',', '.'))
    except ValueError:
        return None
    return int(round(v * {'k': 1e3, 'm': 1e6}.get(m.group(2).lower(), 1)))


def _tg_parse(page: str, user: str) -> dict:
    """Страница канала t.me/s/… или встраивание поста → {номер поста: просмотры}."""
    out = {}
    parts = re.split(r'data-post="', page)
    for seg in parts[1:]:
        m = re.match(r'([A-Za-z0-9_]+)/(\d+)"', seg)
        if not m or m.group(1).lower() != user.lower():
            continue
        v = re.search(r'class="tgme_widget_message_views"[^>]*>([^<]+)<', seg)
        if v:
            n = _tg_num(v.group(1))
            if n is not None:
                out[m.group(2)] = n
    return out


def _tg_views(user: str, ids: list) -> dict:
    """Просмотры постов канала: одна страница t.me/s/канал (последние ~20 постов до нужного), остальные — по одному."""
    from . import feeds
    ids = sorted({str(i) for i in ids if str(i).isdigit()}, key=int)
    if not ids:
        return {}
    got: dict = {}
    try:
        _, body, _ = feeds.fetch(f'https://t.me/s/{user}?before={int(ids[-1]) + 1}', accept='text/html')
        got.update(_tg_parse(body.decode('utf-8', 'replace'), user))
    except Exception as e:  # сбор не должен ничего ронять
        log.info('Telegram просмотры %s: %s', user, e)
    for i in [x for x in ids if x not in got][:20]:  # старые посты, которых нет на первой странице
        try:
            _, body, _ = feeds.fetch(f'https://t.me/{user}/{i}?embed=1&mode=tme', accept='text/html')
            got.update(_tg_parse(body.decode('utf-8', 'replace'), user))
        except Exception as e:
            log.info('Telegram просмотры %s/%s: %s', user, i, e)
        time.sleep(1)
    return got


def _collect_tg(pub: list, ws: str) -> tuple:
    """Просмотры Telegram по опубликованным выпускам: пост выпуска → views, шортсы → extra.shorts_views."""
    want: dict = {}
    for item in pub:
        t = item['dests'].get('telegram') or {}
        m = TG_POST.match(t.get('url') or '')
        if m:
            want.setdefault(m.group(1), []).append((item['row']['id'], m.group(2), t.get('shorts') or []))
    ok = err = 0
    for user, posts in want.items():
        views = _tg_views(user, [p for _, mid, sh in posts for p in [mid] + sh])
        for eid, mid, sh in posts:
            if mid not in views:
                continue
            data = {'views': views[mid]}
            sv = [views[s] for s in sh if s in views]
            if sv:
                data['extra'] = {'shorts_views': sum(sv), 'shorts_posts': len(sv)}
            try:
                ingest(eid, 'telegram', data, ws)
                ok += 1
            except Exception:
                err += 1
    return ok, err


def _conn_dir(did: str, kind: str, ws: str = config.WORKSPACE) -> str:
    """Чьим подключением забирать числа: своё у направления — его; у вертикального без своего — старшего (новости), как при публикации."""
    try:
        from . import mainstats, shorts
        return shorts.pub_dir(did, kind, ws) if mainstats.is_vertical(did, ws) else did
    except Exception:   # noqa — не вышло: как раньше, своё
        return did


def collect(ws: str = config.WORKSPACE, fresh_hours: int | None = None, only: set | None = None, followers: bool = True) -> dict:
    """Собрать числа Facebook и Threads по опубликованным выпускам (fresh_hours — только записанные за последние N часов).
    Защищено: сбой одной площадки не мешает другим."""
    import datetime as _dt
    from . import meta, vault
    remember(_live(ws), ws)  # архив статистики: всё опубликованное запомнено, даже если выпуск потом удалят
    if followers:
        try:
            collect_followers(ws)
        except Exception as e:  # подписчики — отдельно: их сбой не мешает числам выпусков
            log.warning('подписчики: %s', e)
    pub = _published(ws)
    if only is not None:  # (10.12) ранние замеры: только выпуски моложе суток (peers.young)
        pub = [p for p in pub if p['row']['id'] in only]
    if fresh_hours:
        cut = _dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(hours=fresh_hours)
        pub = [p for p in pub if p['row'].get('created_at') and p['row']['created_at'] >= cut]
    done = {'facebook': 0, 'threads': 0, 'telegram': 0, 'errors': 0, 'episodes': len(pub)}
    keys: dict = {}  # (04.12) ключи — направления выпуска: у каждого направления свои аккаунты
    th_user: dict = {}  # (05.12) своё имя в Threads — свои ответы не считаем комментариями

    def tokens(did):
        did = did or meta.MAIN_DIR
        if did not in keys:
            try:   # (29.12) короткие публикуются подключением новостей (shorts.pub_dir) — им же и числа забираем: у short_day своего нет
                fb = meta.conn('facebook', _conn_dir(did, 'facebook', ws), ws)
                page = next((p for p in fb.get('pages') or [] if p['id'] == fb.get('page_id')), None)
                th = meta.conn('threads', _conn_dir(did, 'threads', ws), ws)
                keys[did] = (vault.unseal(page['enc']) if page and page.get('enc') else None, vault.unseal(th.get('enc')) if th.get('enc') else None)
            except Exception as e:  # noqa — направление с кривым id: просто без чисел
                log.warning('ключи направления %s: %s', did, e)
                keys[did] = (None, None)
        return keys[did]
    def tokens_ig(did):
        try:
            ig = meta.conn('instagram', _conn_dir(did or meta.MAIN_DIR, 'instagram', ws), ws)
            return (vault.unseal(ig.get('enc')), meta.ig_host(ig)) if ig.get('enc') else (None, '')
        except Exception:  # noqa
            return None, ''
    deep_dirs: dict = {}
    for item in pub:
        eid, d = item['row']['id'], item['dests']
        fb_token, th_token = tokens(item['row'].get('direction_id'))
        dd = item['row'].get('direction_id') or meta.MAIN_DIR
        if dd not in deep_dirs:   # (11.12, шаг 6) «Комментарии, Facebook и Threads подробно» (fx_comments)
            try:
                from . import comments
                deep_dirs[dd] = comments.flag_on(dd, ws)
            except Exception:  # noqa
                deep_dirs[dd] = False
        if 'facebook' in d and fb_token:
            s = _fb_stats(d['facebook']['id'], fb_token, deep_dirs[dd] and only is None)
            if s:
                try:
                    ingest(eid, 'facebook', s, ws)
                    done['facebook'] += 1
                except Exception:
                    done['errors'] += 1
        if 'instagram' in d:
            ig_token, ig_host = tokens_ig(item['row'].get('direction_id'))
            s = _ig_stats(d['instagram'].get('reels') or [d['instagram']['id']], ig_token, ig_host) if ig_token else None
            if s:
                try:
                    ingest(eid, 'instagram', s, ws)
                    done['instagram'] = done.get('instagram', 0) + 1
                except Exception:
                    done['errors'] += 1
        if 'threads' in d and th_token:
            did_ = item['row'].get('direction_id') or meta.MAIN_DIR
            if did_ not in th_user:
                try:
                    th_user[did_] = str(meta.conn('threads', _conn_dir(did_, 'threads', ws), ws).get('username') or '')
                except Exception:  # noqa
                    th_user[did_] = ''
            s = _threads_stats(d['threads']['id'], th_token, (item['row'].get('meta') or {}).get('threads_chain') or [], th_user[did_], deep_dirs[dd])
            if s:
                try:
                    ingest(eid, 'threads', s, ws)
                    done['threads'] += 1
                except Exception:
                    done['errors'] += 1
    try:
        done['telegram'], e = _collect_tg(pub, ws)
        done['errors'] += e
    except Exception as e:  # Telegram — подсказка; не вышло — остальное собрано
        log.warning('Telegram просмотры: %s', e)
    if only is None:
        db.set_setting('stats_collected_at', _dt.datetime.now(_dt.timezone.utc).isoformat(), ws)
    log.info('статистика собрана: FB %s, Threads %s, Telegram %s, выпусков %s%s', done['facebook'], done['threads'], done.get('telegram', 0), done['episodes'],
             f' (свежие за {fresh_hours} ч)' if fresh_hours else '')
    return done


# ---------- подписчики направления по дням (05.12) ----------

def today():
    import datetime as _dt
    from zoneinfo import ZoneInfo
    return _dt.datetime.now(ZoneInfo('Europe/Sofia')).date()


def save_followers(did: str, platform: str, n, err: str = '', ws: str = config.WORKSPACE) -> None:
    """Число подписчиков площадки направления на сегодня (последнее за день). Пустое число старое не затирает."""
    try:
        n = max(0, int(n)) if n is not None and str(n) != '' else None
    except (TypeError, ValueError):
        n = None
    db.x("INSERT INTO studio_followers (workspace_id, day, direction_id, platform, followers, err) VALUES (%s, %s, %s, %s, %s, %s) "
         "ON CONFLICT (workspace_id, day, direction_id, platform) DO UPDATE SET followers = COALESCE(EXCLUDED.followers, studio_followers.followers), "
         "err = EXCLUDED.err, at = now()", (ws, today(), did, platform, n, (err or '')[:280]))


def _count(platform: str, did: str, ws: str):
    """Подписчики одной площадки направления: (число, ошибка). Не подключено — (None, None)."""
    from . import meta, telegram, vault
    try:
        if platform == 'facebook':
            fb = meta.conn('facebook', did, ws)
            page = next((p for p in fb.get('pages') or [] if p['id'] == fb.get('page_id')), None)
            if not page or not page.get('enc'):
                return None, None
            r = meta._call('GET', meta.GRAPH + f"/{page['id']}", {'fields': 'followers_count,fan_count', 'access_token': vault.unseal(page['enc'])})
            return r.get('followers_count') if r.get('followers_count') is not None else r.get('fan_count'), ''
        if platform == 'threads':
            th = meta.conn('threads', did, ws)
            if not th.get('enc') or not th.get('user_id'):
                return None, None
            rows = meta._call('GET', meta.THREADS + f"/v1.0/{th['user_id']}/threads_insights",
                              {'metric': 'followers_count', 'access_token': vault.unseal(th['enc'])}).get('data') or []
            for m in rows:
                if m.get('name') == 'followers_count':
                    return (m.get('total_value') or {}).get('value'), ''
            return None, 'Threads не отдал followers_count'
        if platform == 'instagram':
            ig = meta.conn('instagram', did, ws)
            if not ig.get('enc') or not ig.get('user_id'):
                return None, None
            r = meta._call('GET', meta.ig_host(ig) + f"/{ig['user_id']}", {'fields': 'followers_count', 'access_token': vault.unseal(ig['enc'])})
            return r.get('followers_count'), ''
        if platform == 'telegram':
            try:
                token, chat = telegram._token_chat(ws, did)
            except Exception:  # noqa — канал не подключён
                return None, None
            return telegram._call(token, 'getChatMemberCount', {'chat_id': chat['id']}), ''
    except Exception as e:  # noqa — площадка не ответила: пишем причину, число вчерашнее остаётся
        return None, str(e)[:280]
    return None, None


def collect_followers(ws: str = config.WORKSPACE) -> dict:
    """Facebook, Threads, Instagram, Telegram — сама Студия; YouTube присылает n8n (К8) в /internal/stats с полем followers."""
    rows = db.q("SELECT id FROM studio_directions WHERE workspace_id = %s AND enabled = 'TRUE'", (ws,)) if db.table_exists('studio_directions') else []
    done = {}
    for r in rows:
        for pl in ('facebook', 'threads', 'instagram', 'telegram'):
            n, err = _count(pl, r['id'], ws)
            if n is None and err is None:
                continue
            try:
                save_followers(r['id'], pl, n, err or '', ws)
                done[f"{r['id']}:{pl}"] = n if n is not None else 'ошибка'
            except Exception as e:  # noqa
                log.warning('подписчики %s %s: %s', r['id'], pl, e)
    return done


def followers(did: str, days: int = 60, ws: str = config.WORKSPACE) -> dict:
    """Подписчики направления: сейчас, за сутки и за 7 дней, и по дням (новые сверху)."""
    if not db.table_exists('studio_followers'):
        return {'platforms': [], 'days': []}
    rows = db.q("SELECT day, platform, followers, err FROM studio_followers WHERE workspace_id = %s AND direction_id = %s "
                "AND day >= current_date - %s ORDER BY day", (ws, did, int(days) + 8))
    by_day: dict = {}
    for r in rows:
        by_day.setdefault(r['day'], {})[r['platform']] = {'n': r['followers'], 'err': r['err'] or ''}
    plats = [p for p in PLATS if any(p in v for v in by_day.values())]
    days_sorted = sorted(by_day)
    out_days, prev = [], {}
    for d in days_sorted:
        vals = {}
        for p in plats:
            cur = (by_day[d].get(p) or {}).get('n')
            vals[p] = {'n': cur, 'delta': (cur - prev[p]) if cur is not None and prev.get(p) is not None else None}
            if cur is not None:
                prev[p] = cur
        out_days.append({'day': d.isoformat(), 'v': vals})
    cur = []
    for p in plats:
        seq = [(d, (by_day[d].get(p) or {}).get('n')) for d in days_sorted]
        seq = [(d, n) for d, n in seq if n is not None]
        last = seq[-1] if seq else (None, None)
        def ago(k):
            import datetime as _dt
            if not seq:
                return None
            target = seq[-1][0] - _dt.timedelta(days=k)
            old = [n for d, n in seq if d <= target]
            return seq[-1][1] - old[-1] if old else None
        errs = [(by_day[d].get(p) or {}).get('err') for d in days_sorted]
        cur.append({'platform': p, 'n': last[1], 'd1': ago(1), 'd7': ago(7), 'since': seq[0][0].isoformat() if seq else None,
                    'err': next((e for e in reversed(errs) if e is not None), '') if last[1] is None else ''})
    return {'platforms': cur, 'days': out_days[::-1][:days]}


def history(did: str = '', days: int = 60, ws: str = config.WORKSPACE) -> dict:
    """Для аналитики (MCP): подписчики по дням и числа каждого выпуска по дням."""
    eps = {it['row']['id']: {'title': _title(it['row']), 'direction': it['row'].get('direction_id'),
                             'recorded': it['row']['created_at'].isoformat() if it['row'].get('created_at') else None}
           for it in _published(ws) if not did or (it['row'].get('direction_id') or '—') == did}
    rows = db.q("SELECT day, episode_id, platform, views, likes, comments, extra FROM studio_stats_daily WHERE workspace_id = %s "
                "AND day >= current_date - %s ORDER BY day", (ws, int(days))) if db.table_exists('studio_stats_daily') else []
    for r in rows:
        if r['episode_id'] in eps:
            eps[r['episode_id']].setdefault('daily', []).append({'day': r['day'].isoformat(), 'platform': r['platform'], 'views': r['views'],
                                                                 'likes': r['likes'], 'comments': r['comments'], 'extra': r['extra']})
    from . import ytdeep   # (08.12, этап 3) CTR обложки, удержание, трафик, снимки на 1/7/30 день, метки выпуска
    for eid, e in eps.items():
        try:
            e['deep'] = ytdeep.summary(eid, ws)
        except Exception as ex:  # сводка — дополнение, история по дням важнее
            log.warning('глубокая статистика %s: %s', eid, ex)
    dirs = [did] if did else [r['id'] for r in db.q("SELECT id FROM studio_directions WHERE workspace_id = %s", (ws,))]
    try:
        deep = ytdeep.status(ws)
    except Exception as ex:
        deep = {'error': str(ex)[:200]}
    return {'followers': {d: followers(d, days, ws) for d in dirs}, 'episodes': eps, 'deep_status': deep}


FRESH_HOURS = 96  # «свежие» выпуски (записаны за 4 суток) — числа каждый час, остальные — раз в 6 часов


EARLY_SEC = 900  # (10.12, Аналитик шаг 2) выпуски моложе суток — каждые 15 мин (Facebook, Threads, Telegram; YouTube — n8n К8-Б)


def loop() -> None:
    time.sleep(90)
    n = 0
    while True:
        if n % 4 == 0:   # каждый час: свежие; каждый 6-й час — все (как до 10.12)
            try:
                collect(fresh_hours=None if (n // 4) % 6 == 0 else FRESH_HOURS)
            except Exception as e:  # одна поломка не останавливает сбор
                log.warning('сбор статистики: %s', e)
        else:
            try:
                from . import peers
                ids = peers.young()
                if ids:
                    collect(only=ids, followers=False)
            except Exception as e:  # ранние замеры — дополнение
                log.warning('ранние замеры: %s', e)
        n += 1
        time.sleep(EARLY_SEC)
