"""Чужие каналы — «Конкуренты» (11.12, «Аналитик», шаг 8; задание — docs/АНАЛИТИК/08_КОНКУРЕНТЫ.md).
Переключатель направления «Чужие каналы» (fx_competitors), вкл. у новостей. Выключено — сбор стоит, список каналов остаётся.

Список каналов — studio_competitors: Алекс сам добавляет их в Студии («Статистика» → «🥊 Конкуренты» → «＋ Добавить канал»):
ссылка youtube.com/@имя, /channel/UC…, сам @имя или название (тогда Студия ищет и предлагает выбрать).

Данные — только официальный YouTube Data API, через n8n «К13 · YouTube для Студии» (вебхук с ключом сервера монтажа, вход YouTube —
тот же, что у К8; ключей в Студии нет). Студия сама решает, что спросить, n8n только выполняет запросы чтения
(channels / playlistItems / videos — остальное узел «Запрос» не пропускает). Запасной ход, если К13 выключен или не ответил:
RSS канала (последние 15 роликов с просмотрами, без лайков и длины) — снимок помечается «rss».

Раз в сутки после 05:00 по Софии (snap_hour):
  channels.list по всем каналам разом (1 единица): подписчики, плейлист загрузок;
  playlistItems.list по плейлисту загрузок, 50 за единицу, пока ролики моложе track_days (первый раз — до 3 страниц, база медиан);
  videos.list пачками по 50 (1 единица): заголовок, описание, длина, дата, просмотры, лайки, комментарии, обложка.
  Итог — studio_comp_videos (последнее) и studio_comp_snaps (снимок ролика по дням с возрастом в часах). Квота — в comp:quota.

«Выброс»: ролик набрал в 3+ раза больше медианы своего канала в том же возрасте (просмотры ровесников на тот же час жизни —
линейно между их суточными снимками; длинные, шортсы и эфиры — отдельно). Пока истории мало (первые недели) — «зрелое» сравнение:
ролики старше 7 дней против медианы роликов канала 7–90 дней. Ровесников меньше 5 — не судим.

Обложки выбросов — картинкой в Gemini Flash-Lite (сотые доли цента): лицо, эмоция, текст, цифра, цвета, приём.
До 20 выбросов в месяц «по смыслу» — ссылка на открытый ролик прямо в Gemini (без скачивания): крючок первых 60 с, порядок сюжетов,
темп, приёмы, что попробовать. Ключ Gemini и лимит денег — общие с «Разбором видео» (Настройки → «Ключи сервисов: Gemini»).
Без ключа — обложки и ролики ждут, снимки и выбросы работают ($0).

Чужие расшифровки официальным API не получить — не берём; неофициальные «скачиватели» в конвейер не ставим.
В месячный пакет — блок competitors (выбросы месяца, признаки обложек и разборов); числа — ключами comp.* для автоотчёта."""
import base64
import datetime as dt
import logging
import re
import statistics
import threading
import time
import urllib.parse
import uuid
from zoneinfo import ZoneInfo

import httpx

from . import config, db
from .flow import runs as flow   # процесс ведёт n8n или Студия — решает движок (23.12, задача 80)

log = logging.getLogger('studio.competitors')
TZ = ZoneInfo('Europe/Sofia')
WEBHOOK = '/webhook/studio-youtube'
CFG = {'snap_hour': 5, 'track_days': 30, 'boot_pages': 3, 'max_pages': 3, 'window_days': 90, 'x': 3.0, 'min_views': 1000, 'min_peers': 5,
       'mature_days': 7, 'short_s': 180, 'quota_day': 300, 'covers_per_day': 30, 'deep_per_month': 20, 'deep_per_day': 2, 'deep_min_age_h': 48,
       'deep_max_s': 3600, 'video_tokens_s': 100, 'max_channels': 30}
NICHES = ('война и Украина', 'новости Украины', 'геополитика', 'США', 'автоматизация', 'другое')
KIND_RU = {'long': 'ролик', 'short': 'шортс', 'live': 'эфир'}
ID_RE = re.compile(r'^UC[A-Za-z0-9_-]{22}$')
SCHEMA = """
CREATE TABLE IF NOT EXISTS studio_competitors (
  workspace_id TEXT NOT NULL DEFAULT 'main', id SERIAL, direction_id TEXT NOT NULL DEFAULT 'news', channel_id TEXT NOT NULL,
  handle TEXT NOT NULL DEFAULT '', title TEXT NOT NULL DEFAULT '', niche TEXT NOT NULL DEFAULT '', weight INT NOT NULL DEFAULT 2,
  enabled BOOLEAN NOT NULL DEFAULT TRUE, uploads TEXT NOT NULL DEFAULT '', subs BIGINT, videos_total BIGINT, thumb TEXT NOT NULL DEFAULT '',
  note TEXT NOT NULL DEFAULT '', booted BOOLEAN NOT NULL DEFAULT FALSE, last_ok TIMESTAMPTZ, last_error TEXT NOT NULL DEFAULT '',
  added_by TEXT NOT NULL DEFAULT '', created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (workspace_id, id), UNIQUE (workspace_id, direction_id, channel_id));
CREATE TABLE IF NOT EXISTS studio_comp_videos (
  workspace_id TEXT NOT NULL DEFAULT 'main', video_id TEXT NOT NULL, channel_id TEXT NOT NULL, title TEXT NOT NULL DEFAULT '',
  description TEXT NOT NULL DEFAULT '', published_at TIMESTAMPTZ, duration_s INT, kind TEXT NOT NULL DEFAULT 'long', thumb TEXT NOT NULL DEFAULT '',
  views BIGINT, likes BIGINT, comments BIGINT, seen_at TIMESTAMPTZ, src TEXT NOT NULL DEFAULT 'api',
  ratio REAL, ratio_mode TEXT, peers_n INT, peers_median REAL, outlier BOOLEAN NOT NULL DEFAULT FALSE, outlier_at TIMESTAMPTZ, ratio_max REAL,
  cover JSONB, cover_at TIMESTAMPTZ, cover_error TEXT NOT NULL DEFAULT '', deep JSONB, deep_at TIMESTAMPTZ, deep_error TEXT NOT NULL DEFAULT '',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY (workspace_id, video_id));
CREATE INDEX IF NOT EXISTS studio_comp_videos_ch ON studio_comp_videos (workspace_id, channel_id, published_at DESC);
CREATE TABLE IF NOT EXISTS studio_comp_snaps (
  workspace_id TEXT NOT NULL DEFAULT 'main', video_id TEXT NOT NULL, day DATE NOT NULL, age_h REAL NOT NULL,
  views BIGINT, likes BIGINT, comments BIGINT, at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY (workspace_id, video_id, day));
"""
_READY = False
_LOCK = threading.Lock()


class CompError(Exception):
    pass


def ensure() -> None:
    global _READY
    if not _READY:
        if not db.table_exists('studio_comp_snaps'):
            db.x(SCHEMA)
        _READY = True


def cfg(ws: str = config.WORKSPACE) -> dict:
    c = db.get_setting('competitors:cfg', None, ws)
    return {**CFG, **(c if isinstance(c, dict) else {})}


def flag_on(did: str, ws: str = config.WORKSPACE) -> bool:
    try:
        r = db.q1('SELECT fx_competitors FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, did or 'news')) or {}
    except Exception:   # noqa — старая база без колонки
        return False
    return str(r.get('fx_competitors') or 'FALSE').upper() == 'TRUE'


def _dirs_on(ws: str) -> list:
    try:
        return [r['id'] for r in db.q("SELECT id FROM studio_directions WHERE workspace_id = %s AND upper(coalesce(fx_competitors, 'FALSE')) = 'TRUE'", (ws,))]
    except Exception:   # noqa
        return []


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _ts(v):
    if not v:
        return None
    if isinstance(v, dt.datetime):
        return v if v.tzinfo else v.replace(tzinfo=dt.timezone.utc)
    try:
        t = dt.datetime.fromisoformat(str(v).replace('Z', '+00:00'))
        return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None


def _int(v):
    try:
        return max(0, int(v)) if v is not None and str(v) != '' else None
    except (TypeError, ValueError):
        return None


def iso_dur(s: str) -> int | None:
    """PT1H2M3S → 3723."""
    m = re.match(r'^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$', str(s or ''))
    if not m:
        return None
    d, h, mi, se = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + se


# ---------- квота и шлюз n8n К13 ----------
UNITS = {'channels': 1, 'playlistItems': 1, 'videos': 1, 'reports': 0}     # reports — аналитика своего канала (feeders.py, 26.12): квота у неё отдельная


def _quota_add(n: int, ws: str) -> None:
    day = dt.datetime.now(ZoneInfo('America/Los_Angeles')).date().isoformat()   # квота YouTube обнуляется в полночь по Тихоокеанскому времени
    q = db.get_setting('competitors:quota', {}, ws) or {}
    q = {k: v for k, v in q.items() if k >= (dt.date.fromisoformat(day) - dt.timedelta(days=14)).isoformat()}
    q[day] = int(q.get(day) or 0) + int(n)
    db.set_setting('competitors:quota', q, ws)


def quota_today(ws: str = config.WORKSPACE) -> int:
    day = dt.datetime.now(ZoneInfo('America/Los_Angeles')).date().isoformat()
    return int((db.get_setting('competitors:quota', {}, ws) or {}).get(day) or 0)


def yt(calls: list, ws: str = config.WORKSPACE) -> dict:
    """Запросы чтения YouTube Data API через n8n К13: [{id, ep, q}] → {id: тело ответа}. Ошибка YouTube по одному запросу —
    {'error': текст} у него; К13 не ответил — CompError (тогда запасной ход — RSS)."""
    if not calls:
        return {}
    c = cfg(ws)
    units = sum(UNITS.get(x['ep'], 1) for x in calls)
    if quota_today(ws) + units > int(c['quota_day']):
        raise CompError(f'дневной потолок квоты Студии ({c["quota_day"]} единиц из 10 000) — продолжим завтра')
    try:
        r = flow.post(WEBHOOK, {'calls': calls}, 180)
    except httpx.HTTPError as e:
        raise CompError(f'n8n К13 не ответил: {e.__class__.__name__}')
    if r.status_code == 404:
        raise CompError('n8n К13 «YouTube для Студии» выключен или не создан')
    if r.status_code != 200:
        raise CompError(f'n8n К13 ответил {r.status_code}')
    try:
        j = r.json()
    except ValueError:
        raise CompError('n8n К13 ответил не JSON')
    j = (j[0] if j else {}) if isinstance(j, list) else (j or {})
    _quota_add(units, ws)
    out = {}
    for it in j.get('results') or []:
        b = it.get('body') if isinstance(it.get('body'), dict) else {}
        st = int(it.get('status') or 0)
        if st != 200 or b.get('error'):
            e = b.get('error') or {}
            msg = (e.get('message') if isinstance(e, dict) else str(e)) or f'HTTP {st}'
            out[str(it.get('id'))] = {'error': re.sub(r'<[^>]+>', '', str(msg))[:300]}
        else:
            out[str(it.get('id'))] = b
    db.set_setting('competitors:gateway', {'ok': True, 'at': _now().isoformat()}, ws)
    return out


def _gw_fail(err: str, ws: str) -> None:
    db.set_setting('competitors:gateway', {'ok': False, 'err': str(err)[:300], 'at': _now().isoformat()}, ws)


# ---------- ссылка → канал ----------
def parse_link(s: str) -> dict:
    s = (s or '').strip().strip('<>').strip()
    if not s:
        raise ValueError('Вставь ссылку на канал YouTube: youtube.com/@имя')
    if len(s) > 300:
        raise ValueError('Слишком длинная ссылка')
    if ID_RE.match(s):
        return {'channel_id': s}
    m = re.match(r'^(?:https?://)?(?:www\.|m\.)?youtube\.com/(.*)$', s, re.I)
    if m:
        rest = urllib.parse.unquote(m.group(1))
        m2 = re.match(r'channel/(UC[A-Za-z0-9_-]{22})', rest)
        if m2:
            return {'channel_id': m2.group(1)}
        if rest.startswith(('watch', 'shorts/', 'live/', 'playlist')):
            raise ValueError('Это ссылка на видео. Нужна ссылка на сам канал: открой канал и скопируй адрес вида youtube.com/@имя')
        m3 = re.match(r'(@[^/?#]+)', rest)
        if m3:
            return {'handle': m3.group(1)}
        m4 = re.match(r'(c/[^/?#]+|user/[^/?#]+)', rest)
        if m4:
            return {'page': 'https://www.youtube.com/' + m4.group(1)}
        raise ValueError('Нужна ссылка на канал YouTube: youtube.com/@имя')
    if re.match(r'^(?:https?://)?youtu\.be/', s, re.I):
        raise ValueError('Это ссылка на видео. Нужна ссылка на сам канал: youtube.com/@имя')
    if re.match(r'^https?://', s, re.I):
        raise ValueError('Это не YouTube. Нужна ссылка на канал YouTube: youtube.com/@имя')
    if s.startswith('@') and ' ' not in s:
        return {'handle': s}
    return {'query': s}


def _chan_from_api(b: dict) -> dict | None:
    it = (b.get('items') or [None])[0]
    if not it:
        return None
    sn, st, cd = it.get('snippet') or {}, it.get('statistics') or {}, it.get('contentDetails') or {}
    th = (sn.get('thumbnails') or {})
    return {'channel_id': it.get('id'), 'title': sn.get('title') or '', 'handle': sn.get('customUrl') or '',
            'uploads': ((cd.get('relatedPlaylists') or {}).get('uploads')) or '',
            'subs': None if st.get('hiddenSubscriberCount') else _int(st.get('subscriberCount')), 'videos_total': _int(st.get('videoCount')),
            'thumb': ((th.get('default') or th.get('medium') or {}).get('url')) or ''}


def _chan_from_rss(cid: str) -> dict:
    from . import feeds
    try:
        d = feeds.load('youtube', cid)
    except Exception as e:   # noqa
        raise ValueError(f'Канал не открылся: {e}')
    return {'channel_id': cid, 'title': (d.feed.get('title') or '').strip(), 'handle': '', 'uploads': 'UU' + cid[2:], 'subs': None,
            'videos_total': None, 'thumb': ''}


def resolve(link: str, ws: str = config.WORKSPACE) -> dict:
    """Что вставил Алекс → канал {channel_id, title, handle, uploads, subs, …}. Название без ссылки → {'choose': [варианты]}."""
    p = parse_link(link)
    if p.get('query'):
        from . import feeds
        try:
            found = feeds.youtube_search_channel(p['query'])
        except Exception as e:   # noqa
            raise ValueError(f'Поиск YouTube не ответил ({e}). Вставь ссылку на канал: youtube.com/@имя')
        if not found:
            raise ValueError('Ничего не нашлось. Вставь ссылку на канал: открой канал на YouTube и скопируй адрес вида youtube.com/@имя')
        return {'choose': found}
    if p.get('page'):
        from . import feeds
        try:
            p = {'channel_id': feeds.youtube_channel_id(p['page'])}
        except Exception as e:   # noqa
            raise ValueError(str(e))
    q = {'part': 'snippet,statistics,contentDetails', 'maxResults': 1}
    q.update({'id': p['channel_id']} if p.get('channel_id') else {'forHandle': p['handle']})
    try:
        b = yt([{'id': 'ch', 'ep': 'channels', 'q': q}], ws).get('ch') or {}
        if b.get('error'):
            raise CompError(b['error'])
        ch = _chan_from_api(b)
        if not ch:
            raise ValueError('Канал не найден — проверь ссылку (открой канал на YouTube и скопируй адрес вида youtube.com/@имя)')
        return ch
    except CompError as e:
        _gw_fail(str(e), ws)
        log.info('конкуренты: К13 не помог (%s) — узнаю канал по странице', e)
    cid = p.get('channel_id')
    if not cid:
        from . import feeds
        try:
            cid = feeds.youtube_channel_id('https://www.youtube.com/' + p['handle'])
        except Exception as e:   # noqa
            raise ValueError(str(e))
    ch = _chan_from_rss(cid)
    if p.get('handle'):
        ch['handle'] = p['handle']
    return ch


# ---------- список каналов ----------
def _pub(r: dict) -> dict:
    o = {k: r.get(k) for k in ('id', 'direction_id', 'channel_id', 'handle', 'title', 'niche', 'weight', 'enabled', 'subs', 'videos_total', 'thumb', 'note',
                               'last_error', 'added_by')}
    o['url'] = f"https://www.youtube.com/{r['handle']}" if (r.get('handle') or '').startswith('@') else f"https://www.youtube.com/channel/{r['channel_id']}"
    o['last_ok'] = r['last_ok'].isoformat() if r.get('last_ok') else None
    o['created_at'] = r['created_at'].isoformat() if r.get('created_at') else None
    return o


def channels(did: str = '', ws: str = config.WORKSPACE) -> list:
    ensure()
    rows = db.q('SELECT * FROM studio_competitors WHERE workspace_id = %s' + (' AND direction_id = %s' if did else '') + ' ORDER BY weight DESC, title',
                (ws, did) if did else (ws,))
    return [_pub(r) for r in rows]


def add(link: str, did: str = 'news', niche: str = '', weight: int = 2, note: str = '', actor: str = 'owner', ws: str = config.WORKSPACE) -> dict:
    """Добавить канал. Название без ссылки → {'choose': [...]}: Студия нашла варианты, Алекс выбирает (повторный вызов с UC… id)."""
    ensure()
    did = did or 'news'
    c = cfg(ws)
    n = db.q1('SELECT count(*)::int AS n FROM studio_competitors WHERE workspace_id = %s AND direction_id = %s', (ws, did))['n']
    if n >= int(c['max_channels']):
        raise ValueError(f'У направления уже {n} каналов — это потолок. Убери ненужные')
    ch = resolve(link, ws)
    if ch.get('choose'):
        return ch
    if db.q1('SELECT 1 FROM studio_competitors WHERE workspace_id = %s AND direction_id = %s AND channel_id = %s', (ws, did, ch['channel_id'])):
        raise ValueError(f'«{ch.get("title") or ch["channel_id"]}» уже есть в списке')
    w = max(1, min(3, int(weight or 2)))
    r = db.q1("""INSERT INTO studio_competitors (workspace_id, direction_id, channel_id, handle, title, niche, weight, uploads, subs, videos_total, thumb, note, added_by)
                 VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
              (ws, did, ch['channel_id'], (ch.get('handle') or '')[:120], (ch.get('title') or '')[:200], (niche or '')[:60], w, ch.get('uploads') or '',
               ch.get('subs'), ch.get('videos_total'), ch.get('thumb') or '', (note or '')[:300], actor[:60]))
    if flag_on(did, ws):   # первый снимок сразу — не ждать утра
        threading.Thread(target=_safe_collect, args=(ws, r['id']), name='comp-first', daemon=True).start()
    return _pub(r)


def _safe_collect(ws, cid):
    try:
        collect(ws, only=cid)
    except Exception as e:   # noqa
        log.warning('конкуренты: первый снимок: %s', e)


def update(cid: int, fields: dict, actor: str = 'owner', ws: str = config.WORKSPACE) -> dict:
    ensure()
    r = db.q1('SELECT * FROM studio_competitors WHERE workspace_id = %s AND id = %s', (ws, int(cid)))
    if not r:
        raise LookupError('Такого канала в списке нет')
    sets, vals = [], []
    if 'enabled' in fields:
        sets.append('enabled = %s'); vals.append(bool(fields['enabled']))
    if 'niche' in fields:
        sets.append('niche = %s'); vals.append(str(fields['niche'] or '')[:60])
    if 'weight' in fields:
        sets.append('weight = %s'); vals.append(max(1, min(3, int(fields['weight'] or 2))))
    if 'note' in fields:
        sets.append('note = %s'); vals.append(str(fields['note'] or '')[:300])
    if not sets:
        return _pub(r)
    r = db.q1(f'UPDATE studio_competitors SET {", ".join(sets)}, updated_at = now() WHERE workspace_id = %s AND id = %s RETURNING *', (*vals, ws, int(cid)))
    return _pub(r)


def remove(cid: int, actor: str = 'owner', ws: str = config.WORKSPACE) -> dict:
    """Убрать канал из списка (по кнопке Алекса). Его снимки тоже удаляются, если канала нет у другого направления."""
    ensure()
    r = db.q1('DELETE FROM studio_competitors WHERE workspace_id = %s AND id = %s RETURNING channel_id, title', (ws, int(cid)))
    if not r:
        raise LookupError('Такого канала в списке нет')
    if not db.q1('SELECT 1 FROM studio_competitors WHERE workspace_id = %s AND channel_id = %s', (ws, r['channel_id'])):
        db.x('DELETE FROM studio_comp_snaps WHERE workspace_id = %s AND video_id IN (SELECT video_id FROM studio_comp_videos WHERE workspace_id = %s AND channel_id = %s)',
             (ws, ws, r['channel_id']))
        db.x('DELETE FROM studio_comp_videos WHERE workspace_id = %s AND channel_id = %s', (ws, r['channel_id']))
    return {'ok': True, 'removed': r['title']}


# ---------- снимок ----------
def _kind(it: dict, c: dict) -> str:
    sn = it.get('snippet') or {}
    if it.get('liveStreamingDetails') or sn.get('liveBroadcastContent') in ('live', 'upcoming'):
        return 'live'
    d = iso_dur((it.get('contentDetails') or {}).get('duration'))
    return 'short' if d is not None and d <= int(c['short_s']) else 'long'


def _thumb(sn: dict) -> str:
    th = sn.get('thumbnails') or {}
    for k in ('maxres', 'standard', 'high', 'medium', 'default'):
        if (th.get(k) or {}).get('url'):
            return th[k]['url']
    return ''


def save_video(ws: str, cid: str, v: dict, now: dt.datetime, src: str = 'api') -> None:
    """Последнее состояние ролика + снимок дня (возраст в часах). v: video_id, title, description, published_at, duration_s, kind, thumb, views, likes, comments."""
    pub = _ts(v.get('published_at'))
    if not v.get('video_id') or not pub:
        return
    db.x("""INSERT INTO studio_comp_videos (workspace_id, video_id, channel_id, title, description, published_at, duration_s, kind, thumb, views, likes, comments, seen_at, src)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (workspace_id, video_id) DO UPDATE SET title = EXCLUDED.title,
              description = CASE WHEN EXCLUDED.description <> '' THEN EXCLUDED.description ELSE studio_comp_videos.description END,
              duration_s = COALESCE(EXCLUDED.duration_s, studio_comp_videos.duration_s),
              kind = CASE WHEN EXCLUDED.src = 'api' THEN EXCLUDED.kind ELSE studio_comp_videos.kind END,
              thumb = CASE WHEN EXCLUDED.thumb <> '' THEN EXCLUDED.thumb ELSE studio_comp_videos.thumb END,
              views = COALESCE(EXCLUDED.views, studio_comp_videos.views), likes = COALESCE(EXCLUDED.likes, studio_comp_videos.likes),
              comments = COALESCE(EXCLUDED.comments, studio_comp_videos.comments), seen_at = EXCLUDED.seen_at, src = EXCLUDED.src""",
         (ws, v['video_id'], cid, (v.get('title') or '')[:300], (v.get('description') or '')[:2000], pub, v.get('duration_s'), v.get('kind') or 'long',
          v.get('thumb') or '', _int(v.get('views')), _int(v.get('likes')), _int(v.get('comments')), now, src))
    if v.get('views') is None:
        return
    age = max(0.0, (now - pub).total_seconds() / 3600)
    db.x("""INSERT INTO studio_comp_snaps (workspace_id, video_id, day, age_h, views, likes, comments, at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (workspace_id, video_id, day) DO UPDATE SET age_h = EXCLUDED.age_h, views = EXCLUDED.views,
              likes = COALESCE(EXCLUDED.likes, studio_comp_snaps.likes), comments = COALESCE(EXCLUDED.comments, studio_comp_snaps.comments), at = EXCLUDED.at""",
         (ws, v['video_id'], now.astimezone(TZ).date(), round(age, 2), _int(v.get('views')), _int(v.get('likes')), _int(v.get('comments')), now))


def _video_from_api(it: dict, c: dict) -> dict:
    sn, st, cd = it.get('snippet') or {}, it.get('statistics') or {}, it.get('contentDetails') or {}
    return {'video_id': it.get('id'), 'title': sn.get('title') or '', 'description': sn.get('description') or '', 'published_at': sn.get('publishedAt'),
            'duration_s': iso_dur(cd.get('duration')), 'kind': _kind(it, c), 'thumb': _thumb(sn),
            'views': st.get('viewCount'), 'likes': st.get('likeCount'), 'comments': st.get('commentCount'),
            'upcoming': sn.get('liveBroadcastContent') == 'upcoming'}


def _collect_api(ws: str, rows: list, c: dict, now: dt.datetime) -> dict:
    out = {}
    # 1) каналы разом: подписчики, плейлист загрузок
    ids = list({r['channel_id'] for r in rows})
    calls = [{'id': f'ch{i}', 'ep': 'channels', 'q': {'part': 'snippet,statistics,contentDetails', 'id': ','.join(ids[i:i + 50]), 'maxResults': 50}}
             for i in range(0, len(ids), 50)]
    res = yt(calls, ws)
    info = {}
    for b in res.values():
        for it in b.get('items') or []:
            ch = _chan_from_api({'items': [it]})
            if ch:
                info[ch['channel_id']] = ch
    for r in rows:
        ch = info.get(r['channel_id'])
        if ch:
            db.x("""UPDATE studio_competitors SET subs = COALESCE(%s, subs), videos_total = COALESCE(%s, videos_total), uploads = %s,
                      title = CASE WHEN title = '' THEN %s ELSE title END, thumb = CASE WHEN %s <> '' THEN %s ELSE thumb END,
                      handle = CASE WHEN handle = '' THEN %s ELSE handle END WHERE workspace_id = %s AND id = %s""",
                 (ch['subs'], ch['videos_total'], ch['uploads'] or r['uploads'], ch['title'], ch['thumb'], ch['thumb'], ch['handle'], ws, r['id']))
            r['uploads'] = ch['uploads'] or r['uploads']
    # 2) загрузки: страницы playlistItems, пока ролики моложе track_days (первый раз — boot_pages)
    border = now - dt.timedelta(days=int(c['track_days']))
    vids = {}
    for r in rows:
        if not r.get('uploads'):
            r['uploads'] = 'UU' + r['channel_id'][2:]
    todo = [(r, None, 1) for r in rows]
    while todo:
        calls = []
        for i, (r, tok, pg) in enumerate(todo):
            q = {'part': 'contentDetails', 'playlistId': r['uploads'], 'maxResults': 50}
            if tok:
                q['pageToken'] = tok
            calls.append({'id': f'pl{i}', 'ep': 'playlistItems', 'q': q})
        res = yt(calls, ws)
        nxt = []
        for i, (r, tok, pg) in enumerate(todo):
            b = res.get(f'pl{i}') or {}
            if b.get('error'):
                out.setdefault(r['id'], {})['error'] = 'загрузки: ' + b['error']
                continue
            oldest = None
            for it in b.get('items') or []:
                cd = it.get('contentDetails') or {}
                vid, at = cd.get('videoId'), _ts(cd.get('videoPublishedAt'))
                if vid:
                    vids[vid] = r['channel_id']
                    oldest = at if at and (oldest is None or at < oldest) else oldest
            limit = int(c['boot_pages']) if not r.get('booted') else int(c['max_pages'])
            if b.get('nextPageToken') and pg < limit and (not r.get('booted') or (oldest and oldest > border)):
                nxt.append((r, b['nextPageToken'], pg + 1))
        todo = nxt
    # трекаем ещё и знакомые ролики моложе track_days, выпавшие из первых страниц (не бывает у каналов с <150 роликов в месяц)
    for x in db.q('SELECT video_id, channel_id FROM studio_comp_videos WHERE workspace_id = %s AND channel_id = ANY(%s) AND published_at > %s',
                  (ws, ids, border)):
        vids.setdefault(x['video_id'], x['channel_id'])
    # 3) числа роликов пачками по 50
    vl = list(vids)
    calls = [{'id': f'v{i}', 'ep': 'videos', 'q': {'part': 'snippet,statistics,contentDetails,liveStreamingDetails', 'id': ','.join(vl[i:i + 50]), 'maxResults': 50}}
             for i in range(0, len(vl), 50)]
    got = 0
    for b in yt(calls, ws).values() if calls else []:
        if b.get('error'):
            out.setdefault('_videos', {})['error'] = b['error']
            continue
        for it in b.get('items') or []:
            v = _video_from_api(it, c)
            if v.get('upcoming'):
                continue
            save_video(ws, vids.get(v['video_id']) or (it.get('snippet') or {}).get('channelId'), v, now, 'api')
            got += 1
    for r in rows:
        if not (out.get(r['id']) or {}).get('error'):
            db.x("UPDATE studio_competitors SET booted = TRUE, last_ok = %s, last_error = '' WHERE workspace_id = %s AND id = %s", (now, ws, r['id']))
    out['_n'] = got
    return out


def _collect_rss(ws: str, rows: list, now: dt.datetime) -> dict:
    """Запасной ход без К13: RSS канала — 15 последних роликов с просмотрами (без лайков, длины и описания)."""
    from . import feeds
    out, got = {}, 0
    for r in rows:
        try:
            d = feeds.load('youtube', r['channel_id'])
        except Exception as e:   # noqa
            out[r['id']] = {'error': f'RSS: {e}'}
            continue
        for e in d.entries or []:
            vid = e.get('yt_videoid') or (str(e.get('id') or '').split(':')[-1])
            views = ((e.get('media_statistics') or {}).get('views'))
            link = str(e.get('link') or '')
            save_video(ws, r['channel_id'], {'video_id': vid, 'title': e.get('title') or '', 'published_at': e.get('published'),
                                             'kind': 'short' if '/shorts/' in link else 'long', 'thumb': f'https://i.ytimg.com/vi/{vid}/hqdefault.jpg',
                                             'views': views}, now, 'rss')
            got += 1
        db.x("UPDATE studio_competitors SET last_ok = %s, last_error = 'снимок по RSS (К13 не ответил): только 15 последних роликов и просмотры' "
             "WHERE workspace_id = %s AND id = %s", (now, ws, r['id']))
    out['_n'] = got
    return out


def collect(ws: str = config.WORKSPACE, only: int | None = None) -> dict:
    """Снимок всех включённых каналов направлений с «Чужими каналами» (или одного only — сразу после добавления)."""
    ensure()
    if not _LOCK.acquire(timeout=1):
        return {'busy': True}
    try:
        c, now = cfg(ws), _now()
        dirs = _dirs_on(ws)
        rows = db.q('SELECT * FROM studio_competitors WHERE workspace_id = %s AND enabled AND direction_id = ANY(%s)' + (' AND id = %s' if only else '')
                    + ' ORDER BY id', (ws, dirs, only) if only else (ws, dirs))
        uniq, seen = [], set()
        for r in rows:
            if r['channel_id'] not in seen:
                seen.add(r['channel_id'])
                uniq.append(r)
        if not uniq:
            return {'channels': 0}
        mode = 'api'
        try:
            res = _collect_api(ws, uniq, c, now)
        except CompError as e:
            _gw_fail(str(e), ws)
            log.warning('конкуренты: К13 — %s; запасной ход RSS', e)
            mode, res = 'rss', _collect_rss(ws, uniq, now)
        for r in uniq:
            err = (res.get(r['id']) or {}).get('error')
            if err:
                db.x('UPDATE studio_competitors SET last_error = %s WHERE workspace_id = %s AND channel_id = %s', (err[:300], ws, r['channel_id']))
        ol = outliers_update(ws, [r['channel_id'] for r in uniq])
        run = {'at': now.isoformat(), 'mode': mode, 'channels': len(uniq), 'videos': res.get('_n', 0), 'new_outliers': ol,
               'errors': sum(1 for r in uniq if (res.get(r['id']) or {}).get('error')), 'quota_today': quota_today(ws)}
        if not only:
            db.set_setting('competitors:run', run, ws)
        return run
    finally:
        _LOCK.release()


# ---------- выбросы ----------
def views_at(pts: list, age: float, tol: float = 0.12) -> float | None:
    """Просмотры ролика в возрасте age (ч) по его снимкам [(возраст, просмотры)]: линейно между соседними снимками;
    рядом со снимком (±12 %, не меньше ±6 ч) — по нему; ноль в момент публикации — только если первый снимок моложе 36 ч."""
    p = sorted((float(a), float(v)) for a, v in pts if v is not None)
    if not p:
        return None
    if p[0][0] <= 36:
        p = [(0.0, 0.0)] + p
    for (a0, v0), (a1, v1) in zip(p, p[1:]):
        if a0 <= age <= a1:
            return v0 if a1 == a0 else v0 + (v1 - v0) * (age - a0) / (a1 - a0)
    near = min(p, key=lambda x: abs(x[0] - age))
    if abs(near[0] - age) <= max(6.0, age * tol):
        return near[1]
    return None


def score(video: dict, peers: list, c: dict) -> dict:
    """video/peers: {video_id, kind, age_h, views, pts}. → {ratio, mode, n, median} или {} (судить нельзя)."""
    age, v = float(video['age_h']), video.get('views')
    if v is None:
        return {}
    same = [p for p in peers if p['video_id'] != video['video_id'] and p['kind'] == video['kind']]
    vals = [x for x in (views_at(p['pts'], age) for p in same if p['age_h'] >= age * 0.9) if x is not None]
    if len(vals) >= int(c['min_peers']):
        med = statistics.median(vals)
        return {'ratio': round(v / med, 2) if med > 0 else None, 'mode': 'age', 'n': len(vals), 'median': round(med, 1)}
    md = float(c['mature_days']) * 24
    if age >= md:
        vals = [p['views'] for p in same if p.get('views') is not None and md <= p['age_h'] <= float(c['window_days']) * 24]
        if len(vals) >= int(c['min_peers']):
            med = statistics.median(vals)
            return {'ratio': round(v / med, 2) if med > 0 else None, 'mode': 'mature', 'n': len(vals), 'median': round(med, 1)}
    return {}


def outliers_update(ws: str, channel_ids: list) -> int:
    """Пересчитать «во сколько раз выше своих» у роликов каналов за window_days. Возвращает, сколько новых выбросов."""
    c, now = cfg(ws), _now()
    since = now - dt.timedelta(days=int(c['window_days']))
    new = 0
    for cid in channel_ids:
        vs = db.q('SELECT video_id, kind, published_at, views, outlier, ratio_max FROM studio_comp_videos WHERE workspace_id = %s AND channel_id = %s AND published_at > %s',
                  (ws, cid, since))
        if not vs:
            continue
        snaps = {}
        for s in db.q('SELECT video_id, age_h, views FROM studio_comp_snaps WHERE workspace_id = %s AND video_id = ANY(%s)', (ws, [v['video_id'] for v in vs])):
            snaps.setdefault(s['video_id'], []).append((s['age_h'], s['views']))
        items = [{'video_id': v['video_id'], 'kind': v['kind'], 'age_h': (now - v['published_at']).total_seconds() / 3600, 'views': v['views'],
                  'pts': snaps.get(v['video_id']) or []} for v in vs]
        prev = {v['video_id']: v for v in vs}
        for it in items:
            s = score(it, items, c)
            r = s.get('ratio')
            out = bool(r is not None and r >= float(c['x']) and (it['views'] or 0) >= int(c['min_views']))
            was = prev[it['video_id']]
            if out and not was['outlier']:
                new += 1
            db.x("""UPDATE studio_comp_videos SET ratio = %s, ratio_mode = %s, peers_n = %s, peers_median = %s,
                      outlier = outlier OR %s, outlier_at = CASE WHEN %s AND outlier_at IS NULL THEN now() ELSE outlier_at END,
                      ratio_max = GREATEST(coalesce(ratio_max, 0), coalesce(%s, 0)) WHERE workspace_id = %s AND video_id = %s""",
                 (r, s.get('mode'), s.get('n'), s.get('median'), out, out, r, ws, it['video_id']))
    return new


# ---------- Gemini: обложки и ролики по смыслу ----------
COVER_SCHEMA = {'type': 'OBJECT', 'properties': {
    'face': {'type': 'BOOLEAN'}, 'face_who': {'type': 'STRING'}, 'emotion': {'type': 'STRING'},
    'text': {'type': 'STRING'}, 'text_words': {'type': 'INTEGER'}, 'number': {'type': 'BOOLEAN'}, 'number_text': {'type': 'STRING'},
    'colors': {'type': 'ARRAY', 'items': {'type': 'STRING'}}, 'objects': {'type': 'ARRAY', 'items': {'type': 'STRING'}},
    'hook': {'type': 'STRING'}, 'title_match': {'type': 'STRING'}},
    'required': ['face', 'emotion', 'text', 'number', 'colors', 'hook']}
COVER_SYSTEM = """Ты разбираешь обложку ролика русскоязычного YouTube-канала о войне, Украине и политике. Ролик набрал в несколько раз больше обычного для этого канала.
Опиши, что на обложке, коротко и по-русски: face — есть ли лицо крупно; face_who — чьё (ведущий, политик по имени, военный, неизвестный; пусто, если лица нет);
emotion — эмоция лица или обложки в 1–3 словах (тревога, гнев, удивление, ухмылка, нейтрально); text — надпись на обложке дословно (пусто, если нет);
text_words — сколько в ней слов; number — есть ли цифра; number_text — какая; colors — 2–3 главных цвета; objects — что ещё в кадре (карта, флаг, техника, взрыв, стрелка);
hook — главный приём обложки одной фразой; title_match — как обложка дополняет заголовок (повторяет, договаривает, интригует, противоречит). Только анализ."""
DEEP_SCHEMA = {'type': 'OBJECT', 'properties': {
    'hook_60s': {'type': 'STRING'}, 'hook_kind': {'type': 'STRING'}, 'stories': {'type': 'ARRAY', 'items': {'type': 'STRING'}},
    'pace': {'type': 'STRING'}, 'visuals': {'type': 'STRING'}, 'techniques': {'type': 'ARRAY', 'items': {'type': 'STRING'}},
    'promise_kept': {'type': 'STRING'}, 'try_here': {'type': 'ARRAY', 'items': {'type': 'STRING'}}},
    'required': ['hook_60s', 'stories', 'pace', 'techniques', 'try_here']}
DEEP_SYSTEM = """Ты разбираешь ролик чужого русскоязычного YouTube-канала о войне, Украине и политике — он набрал в несколько раз больше обычного для своего канала.
Это нужно ведущему другого канала («Без сказок»: ежедневные новости, ведущий в кадре, вставки — фото, видео, скрины), чтобы понять приёмы, а не копировать.
По-русски и коротко: hook_60s — что сказано и показано в первые 60 секунд; hook_kind — тип крючка (главная новость, вопрос, обещание, цифра, конфликт, личное);
stories — сюжеты по порядку (до 10, по 3–8 слов); pace — темп и подача (монолог, интервью, смена планов, длина реплик); visuals — что на экране кроме ведущего;
techniques — приёмы удержания (до 6); promise_kept — выполнено ли обещание заголовка и обложки; try_here — 2–4 приёма, которые можно попробовать у себя своими словами. Только анализ."""


def _gem_cfg(ws):
    from . import video_review
    return video_review.cfg(ws)


def _book(ws, node, ref, model, inp, outp, usd) -> None:
    db.x('INSERT INTO studio_costs (execution_id, node, run_index, workspace_id, workflow_id, workflow_name, episode_id, model, input_tokens, output_tokens, usd, at) '
         'VALUES (%s, %s, 0, %s, %s, %s, %s, %s, %s, %s, %s, now())',
         ('gemini-' + uuid.uuid4().hex[:16], node, ws, 'studio', 'Студия · Конкуренты (Gemini)', None, model, int(inp), int(outp), usd))


def gemini_ready(ws: str = config.WORKSPACE) -> tuple:
    """(можно ли звать Gemini, почему нет)."""
    from . import video_review
    if not video_review.has_key(ws):
        return False, 'ждёт ключ Gemini (Настройки → «Ключи сервисов: Gemini»)'
    g = _gem_cfg(ws)
    if video_review.spent_month(ws) >= float(g['max_usd_month']):
        return False, f'лимит Gemini ${g["max_usd_month"]} в месяц исчерпан'
    return True, ''


def cover_one(video_id: str, ws: str = config.WORKSPACE) -> dict:
    from . import video_review
    v = db.q1('SELECT video_id, title, thumb FROM studio_comp_videos WHERE workspace_id = %s AND video_id = %s', (ws, video_id))
    if not v:
        raise LookupError('Ролика нет')
    url = v['thumb'] or f'https://i.ytimg.com/vi/{video_id}/hqdefault.jpg'
    try:
        r = httpx.get(url, timeout=30, follow_redirects=True)
        if r.status_code != 200 and 'maxres' in url:
            r = httpx.get(f'https://i.ytimg.com/vi/{video_id}/hqdefault.jpg', timeout=30)
        r.raise_for_status()
    except httpx.HTTPError as e:
        raise CompError(f'обложка не скачалась: {e.__class__.__name__}')
    g = _gem_cfg(ws)
    parts = [{'text': f'Заголовок ролика: «{v["title"]}»'}, {'inline_data': {'mime_type': r.headers.get('content-type', 'image/jpeg').split(';')[0], 'data': base64.b64encode(r.content).decode()}}]
    try:
        ans, inp, outp = video_review.gemini(g['model'], COVER_SYSTEM, parts, COVER_SCHEMA, g, '', ws)
    except video_review.ReviewError as e:
        raise CompError(str(e))
    usd = video_review.cost(g['model'], inp, outp, g)
    _book(ws, 'comp_cover', video_id, g['model'], inp, outp, usd)
    db.x("UPDATE studio_comp_videos SET cover = %s::jsonb, cover_at = now(), cover_error = '' WHERE workspace_id = %s AND video_id = %s",
         (_json(ans), ws, video_id))
    return ans


def deep_one(video_id: str, ws: str = config.WORKSPACE) -> dict:
    """Ролик по ссылке прямо в Gemini (открытые ролики YouTube, без скачивания)."""
    from . import video_review
    v = db.q1('SELECT video_id, title, description, duration_s FROM studio_comp_videos WHERE workspace_id = %s AND video_id = %s', (ws, video_id))
    if not v:
        raise LookupError('Ролика нет')
    g, c = _gem_cfg(ws), cfg(ws)
    est = video_review.cost(g['model'], int(min(v['duration_s'] or 1800, int(c['deep_max_s'])) * int(c['video_tokens_s'])) + 3000, 2000, g)
    if video_review.spent_month(ws) + est > float(g['max_usd_month']):
        raise CompError(f'лимит Gemini ${g["max_usd_month"]} в месяц: разбор не влезает')
    parts = [{'file_data': {'file_uri': f'https://www.youtube.com/watch?v={video_id}'}},
             {'text': f'Заголовок: «{v["title"]}»\nОписание (начало): {(v["description"] or "")[:600]}'}]
    if (v['duration_s'] or 0) > int(c['deep_max_s']):   # длинный эфир — только первые deep_max_s секунд
        parts[0]['video_metadata'] = {'end_offset': f'{int(c["deep_max_s"])}s'}
    try:
        ans, inp, outp = video_review.gemini(g['model'], DEEP_SYSTEM, parts, DEEP_SCHEMA, g, 'MEDIA_RESOLUTION_LOW', ws)
    except video_review.ReviewError as e:
        raise CompError(str(e))
    usd = video_review.cost(g['model'], inp, outp, g)
    _book(ws, 'comp_video', video_id, g['model'], inp, outp, usd)
    db.x("UPDATE studio_comp_videos SET deep = %s::jsonb, deep_at = now(), deep_error = '' WHERE workspace_id = %s AND video_id = %s", (_json(ans), ws, video_id))
    return ans


def _json(x) -> str:
    import json
    return json.dumps(x, ensure_ascii=False)


def analyze(ws: str = config.WORKSPACE) -> dict:
    """Обложки новых выбросов (до covers_per_day) и до deep_per_day роликов «по смыслу» (не больше deep_per_month за месяц)."""
    ok, why = gemini_ready(ws)
    if not ok:
        return {'skipped': why}
    c, out = cfg(ws), {'covers': 0, 'deep': 0, 'errors': []}
    for v in db.q("""SELECT video_id FROM studio_comp_videos WHERE workspace_id = %s AND outlier AND cover IS NULL AND cover_error = ''
                     ORDER BY ratio_max DESC NULLS LAST LIMIT %s""", (ws, int(c['covers_per_day']))):
        try:
            cover_one(v['video_id'], ws)
            out['covers'] += 1
        except (CompError, LookupError) as e:
            db.x('UPDATE studio_comp_videos SET cover_error = %s WHERE workspace_id = %s AND video_id = %s', (str(e)[:300], ws, v['video_id']))
            out['errors'].append(str(e)[:120])
            if 'лимит' in str(e) or 'ключ' in str(e):
                return out
    ms = dt.datetime.now(TZ).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    done = db.q1('SELECT count(*)::int AS n FROM studio_comp_videos WHERE workspace_id = %s AND deep_at >= %s', (ws, ms))['n']
    room = max(0, min(int(c['deep_per_day']), int(c['deep_per_month']) - done))
    if room:
        for v in db.q("""SELECT video_id FROM studio_comp_videos WHERE workspace_id = %s AND outlier AND kind <> 'short' AND deep IS NULL AND deep_error = ''
                           AND published_at < now() - make_interval(hours => %s) ORDER BY ratio_max DESC NULLS LAST LIMIT %s""",
                      (ws, int(c['deep_min_age_h']), room)):
            try:
                deep_one(v['video_id'], ws)
                out['deep'] += 1
            except (CompError, LookupError) as e:
                db.x('UPDATE studio_comp_videos SET deep_error = %s WHERE workspace_id = %s AND video_id = %s', (str(e)[:300], ws, v['video_id']))
                out['errors'].append(str(e)[:120])
                if 'лимит' in str(e) or 'ключ' in str(e):
                    break
    db.set_setting('competitors:analyze', {**out, 'at': _now().isoformat()}, ws)
    return out


# ---------- для экрана, MCP и месячного пакета ----------
def _vpub(v: dict, titles: dict) -> dict:
    o = {k: v.get(k) for k in ('video_id', 'channel_id', 'title', 'kind', 'duration_s', 'views', 'likes', 'comments', 'ratio', 'ratio_mode', 'peers_n',
                               'peers_median', 'ratio_max', 'outlier', 'cover', 'deep', 'cover_error', 'deep_error', 'thumb', 'src')}
    o['channel'] = titles.get(v['channel_id'], '')
    o['url'] = f"https://www.youtube.com/{'shorts/' + v['video_id'] if v.get('kind') == 'short' else 'watch?v=' + v['video_id']}"
    o['published_at'] = v['published_at'].isoformat() if v.get('published_at') else None
    o['age_h'] = round((_now() - v['published_at']).total_seconds() / 3600, 1) if v.get('published_at') else None
    return o


def page(did: str = 'news', ws: str = config.WORKSPACE, days: int = 30) -> dict:
    ensure()
    chs = channels(did, ws)
    ids = [c['channel_id'] for c in chs]
    titles = {c['channel_id']: c['title'] for c in chs}
    since = _now() - dt.timedelta(days=days)
    stat = {r['channel_id']: r for r in db.q("""
        SELECT channel_id, count(*)::int AS n, count(*) FILTER (WHERE outlier)::int AS outliers,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY views) FILTER (WHERE kind = 'long') AS med_long,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY views) FILTER (WHERE kind = 'short') AS med_short,
               max(published_at) AS last_pub, max(seen_at) AS seen
        FROM studio_comp_videos WHERE workspace_id = %s AND channel_id = ANY(%s) AND published_at > %s GROUP BY channel_id""", (ws, ids, since))} if ids else {}
    for c in chs:
        s = stat.get(c['channel_id']) or {}
        c.update({'videos_30d': s.get('n') or 0, 'outliers_30d': s.get('outliers') or 0,
                  'median_long': round(s['med_long']) if s.get('med_long') is not None else None,
                  'median_short': round(s['med_short']) if s.get('med_short') is not None else None,
                  'last_video': s['last_pub'].isoformat() if s.get('last_pub') else None})
    outl = [_vpub(v, titles) for v in db.q("""SELECT * FROM studio_comp_videos WHERE workspace_id = %s AND channel_id = ANY(%s) AND outlier AND published_at > %s
                                               ORDER BY ratio_max DESC NULLS LAST LIMIT 60""", (ws, ids, since))] if ids else []
    ok, why = gemini_ready(ws)
    gw = db.get_setting('competitors:gateway', {}, ws) or {}
    return {'direction': did, 'flag_on': flag_on(did, ws), 'channels': chs, 'outliers': outl, 'niches': list(NICHES),
            'run': db.get_setting('competitors:run', {}, ws) or {}, 'analyze': db.get_setting('competitors:analyze', {}, ws) or {},
            'gateway': gw, 'quota_today': quota_today(ws), 'gemini': {'ready': ok, 'why': why}, 'cfg': {k: cfg(ws)[k] for k in ('x', 'min_views', 'snap_hour', 'deep_per_month')}}


def channel_videos(cid: int, ws: str = config.WORKSPACE, limit: int = 60) -> dict:
    ensure()
    r = db.q1('SELECT * FROM studio_competitors WHERE workspace_id = %s AND id = %s', (ws, int(cid)))
    if not r:
        raise LookupError('Такого канала в списке нет')
    titles = {r['channel_id']: r['title']}
    vs = db.q('SELECT * FROM studio_comp_videos WHERE workspace_id = %s AND channel_id = %s ORDER BY published_at DESC LIMIT %s', (ws, r['channel_id'], int(limit)))
    return {'channel': _pub(r), 'videos': [_vpub(v, titles) for v in vs]}


def month(did: str, d0: dt.date, d1: dt.date, ws: str = config.WORKSPACE) -> dict:
    """Блок месячного пакета: выбросы роликов, вышедших в месяце, их обложки и разборы; сводка по каналам."""
    ensure()
    chs = [c for c in channels(did, ws)]
    if not chs:
        return {}
    ids = [c['channel_id'] for c in chs]
    titles = {c['channel_id']: c['title'] for c in chs}
    t0 = dt.datetime.combine(d0, dt.time(), TZ)
    t1 = dt.datetime.combine(d1 + dt.timedelta(days=1), dt.time(), TZ)
    per = []
    for c in chs:
        s = db.q1("""SELECT count(*)::int AS n, count(*) FILTER (WHERE outlier)::int AS outliers,
                       percentile_cont(0.5) WITHIN GROUP (ORDER BY views) FILTER (WHERE kind = 'long') AS med_long
                     FROM studio_comp_videos WHERE workspace_id = %s AND channel_id = %s AND published_at >= %s AND published_at < %s""",
                  (ws, c['channel_id'], t0, t1)) or {}
        per.append({'title': c['title'], 'niche': c['niche'], 'weight': c['weight'], 'subs': c['subs'], 'videos': s.get('n') or 0,
                    'outliers': s.get('outliers') or 0, 'median_long': round(s['med_long']) if s.get('med_long') is not None else None})
    outl = [_vpub(v, titles) for v in db.q("""SELECT * FROM studio_comp_videos WHERE workspace_id = %s AND channel_id = ANY(%s) AND outlier
                                               AND published_at >= %s AND published_at < %s ORDER BY ratio_max DESC NULLS LAST LIMIT 20""", (ws, ids, t0, t1))]
    for o in outl:
        o.pop('thumb', None)
        o.pop('src', None)
    covers = [o['cover'] for o in outl if isinstance(o.get('cover'), dict)]
    feats = {}
    if covers:
        n = len(covers)
        feats = {'n': n, 'face': round(sum(1 for x in covers if x.get('face')) / n, 3), 'text': round(sum(1 for x in covers if (x.get('text') or '').strip()) / n, 3),
                 'number': round(sum(1 for x in covers if x.get('number')) / n, 3)}
        emo = {}
        for x in covers:
            e = str(x.get('emotion') or '').strip().lower()
            if e:
                emo[e] = emo.get(e, 0) + 1
        feats['emotions'] = dict(sorted(emo.items(), key=lambda kv: -kv[1])[:6])
    return {'channels': per, 'outliers': outl, 'cover_features': feats, 'x': cfg(ws)['x']}


def state(ws: str = config.WORKSPACE) -> dict:
    ensure()
    n = db.q1("SELECT count(*)::int AS v, count(*) FILTER (WHERE outlier)::int AS o, count(*) FILTER (WHERE cover IS NOT NULL)::int AS c, "
              "count(*) FILTER (WHERE deep IS NOT NULL)::int AS d FROM studio_comp_videos WHERE workspace_id = %s", (ws,))
    ok, why = gemini_ready(ws)
    return {'directions_on': _dirs_on(ws), 'channels': len(channels('', ws)), 'videos': n['v'], 'outliers': n['o'], 'covers': n['c'], 'deep': n['d'],
            'run': db.get_setting('competitors:run', {}, ws) or {}, 'analyze': db.get_setting('competitors:analyze', {}, ws) or {},
            'gateway': db.get_setting('competitors:gateway', {}, ws) or {}, 'quota_today': quota_today(ws), 'gemini': {'ready': ok, 'why': why}}


# ---------- расписание ----------
def tick(now: dt.datetime | None = None, ws: str = config.WORKSPACE) -> dict:
    ensure()
    c = cfg(ws)
    now = now or _now()
    loc = now.astimezone(TZ)
    out = {}
    run = db.get_setting('competitors:run', {}, ws) or {}
    if loc.hour >= int(c['snap_hour']) and (not run.get('at') or _ts(run['at']).astimezone(TZ).date() < loc.date()):
        out['collect'] = collect(ws)
        out['analyze'] = analyze(ws)
    return out


def loop() -> None:
    time.sleep(420)
    while True:
        try:
            if _dirs_on(config.WORKSPACE):
                tick()
        except Exception as e:   # noqa — сбор чужих каналов не должен ронять Студию
            log.warning('конкуренты: %s', e)
        time.sleep(1800)
