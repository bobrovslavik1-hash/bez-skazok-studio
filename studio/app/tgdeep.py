"""Telegram-канал подробно (11.12, «Аналитик», шаг 7, часть А; задание — docs/АНАЛИТИК/07_TELEGRAM_И_NODA.md).
Переключатель направления «Telegram подробно и воронка» (fx_tg_stats) — один на весь шаг (Алекс: переключателей и так много).

Бот статистику канала не видит. Нужен «пользовательский» вход Telegram (MTProto, библиотека Telethon) от имени администратора
канала — одна сессия на Студию (Алекс — админ обоих каналов). Вход один раз: Студия → «Подключения» → Telegram → «Статистика
канала»: api_id и api_hash с my.telegram.org, номер телефона → код из Telegram (и облачный пароль, если есть). Сессия хранится
зашифрованной (vault.seal), только чтение статистики: Студия от этого входа ничего не пишет и не публикует.

Раз в сутки (после 05:00 по Софии) у каждого направления с переключателем и подключённым каналом:
- посты выпусков (и шортсов): просмотры, пересылки, реакции, ответы — точнее, чем страница t.me/s/ (stats._collect_tg остаётся
  запасным ходом и без входа);
- канал по дням (studio_tg_daily): посты, их просмотры, пересылки и реакции (по дню выхода поста), подписчики;
- если Telegram даёт статистику канала (флаг can_view_stats; порог задаёт Telegram — обычно от 500 подписчиков): рост, пришли и
  ушли, выключили звук, просмотры и пересылки по дням, откуда пришли подписчики и откуда просмотры, языки, часы; у постов выпусков
  моложе 8 дней — кривая просмотров первых суток (stats.getMessageStats);
- пригласительные ссылки по площадкам (funnel) — сколько вступило по каждой.
Нет входа или нет флага — как раньше (просмотры со страницы t.me/s/), причина видна в «Подключениях» и в месячном пакете."""
import asyncio
import datetime as dt
import json
import logging
import re
import threading
import time
from zoneinfo import ZoneInfo

from . import config, db, vault

log = logging.getLogger('studio.tgdeep')
TZ = ZoneInfo('Europe/Sofia')
KEY = 'key:tgsession'            # key: — не уходит наружу и в копию базы
PENDING = 'key:tgsession_pending'
CFG = {'hour': 5, 'days_back': 31, 'msg_stats_days': 8, 'max_posts': 400}
SCHEMA = """
CREATE TABLE IF NOT EXISTS studio_tg_daily (
  workspace_id TEXT NOT NULL DEFAULT 'main', day DATE NOT NULL, direction_id TEXT NOT NULL,
  followers BIGINT, joined BIGINT, left_n BIGINT, muted BIGINT, unmuted BIGINT, views BIGINT, shares BIGINT, reactions BIGINT,
  posts INT, post_views BIGINT, post_shares BIGINT, post_reactions BIGINT,
  sources JSONB NOT NULL DEFAULT '{}'::jsonb, view_sources JSONB NOT NULL DEFAULT '{}'::jsonb, extra JSONB NOT NULL DEFAULT '{}'::jsonb,
  at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY (workspace_id, day, direction_id));
"""
_READY = False
_LOCK = threading.Lock()
# названия линий графиков Telegram → наши поля (Telegram отдаёт английские имена; бывают «Joined»/«Left», «Followers»…)
LINE = {'joined': 'joined', 'left': 'left_n', 'muted': 'muted', 'unmuted': 'unmuted', 'views': 'views', 'shares': 'shares',
        'total followers': 'followers', 'followers': 'followers', 'subscribers': 'followers', 'total subscribers': 'followers'}


class TgStatsError(Exception):
    pass


class _Dead(TgStatsError):
    pass


def ensure() -> None:
    global _READY
    if not _READY:
        if not db.table_exists('studio_tg_daily'):
            db.x(SCHEMA)
        _READY = True


def cfg(ws: str = config.WORKSPACE) -> dict:
    c = db.get_setting('tgdeep:cfg', None, ws)
    return {**CFG, **(c if isinstance(c, dict) else {})}


def flag_on(did: str, ws: str = config.WORKSPACE) -> bool:
    try:
        r = db.q1('SELECT fx_tg_stats FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, did or 'news')) or {}
    except Exception:   # noqa — старая база без колонки
        return False
    return str(r.get('fx_tg_stats') or 'FALSE').upper() == 'TRUE'


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _ts(v):
    try:
        t = dt.datetime.fromisoformat(str(v).replace('Z', '+00:00'))
        return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)
    except (TypeError, ValueError):
        return None


# ---------- вход (один раз, делает Алекс в Студии) ----------
def _client(api_id: int, api_hash: str, session: str = ''):
    from telethon import TelegramClient
    from telethon.sessions import StringSession
    return TelegramClient(StringSession(session or ''), int(api_id), api_hash, device_model='Studio Bez Skazok', app_version='stats-1.0',
                          system_version='Linux', receive_updates=False)


def _run(coro):
    """Telethon асинхронный, Студия — потоки: каждый заход — свой цикл событий."""
    return asyncio.run(coro)


def _human(e: Exception) -> str:
    n = type(e).__name__
    s = str(e)
    if n == 'FloodWaitError':
        return f'Telegram просит подождать {getattr(e, "seconds", "?")} с — попробуй позже'
    return {'ApiIdInvalidError': 'api_id и api_hash не подходят: скопируй их с my.telegram.org заново',
            'PhoneNumberInvalidError': 'номер телефона не подходит: впиши его в международном виде, например +359…',
            'PhoneNumberBannedError': 'этот номер заблокирован в Telegram',
            'PhoneCodeInvalidError': 'код не подошёл — впиши код из Telegram ещё раз',
            'PhoneCodeExpiredError': 'код устарел — нажми «Прислать код» снова',
            'PasswordHashInvalidError': 'облачный пароль Telegram не подошёл',
            'AuthKeyUnregisteredError': 'вход Telegram для статистики слетел — войди снова в «Подключениях»',
            'SessionRevokedError': 'вход Telegram для статистики завершён (сеанс закрыли в «Устройствах») — войди снова',
            'AuthKeyDuplicatedError': 'вход Telegram для статистики сбился — войди снова',
            'UserDeactivatedError': 'аккаунт Telegram отключён',
            'ChatAdminRequiredError': 'этот аккаунт не администратор канала — статистику Telegram показывает только админам',
            'ChannelPrivateError': 'канал закрыт для этого аккаунта — войди тем аккаунтом, который админ канала'}.get(n, (n + ': ' + s)[:240])


DEAD = ('AuthKeyUnregisteredError', 'SessionRevokedError', 'AuthKeyDuplicatedError', 'UserDeactivatedError')


def status(ws: str = config.WORKSPACE) -> dict:
    s = db.get_setting(KEY, {}, ws) or {}
    p = db.get_setting(PENDING, {}, ws) or {}
    st = db.get_setting('tgdeep:status', {}, ws) or {}
    return {'connected': bool(s.get('session')) and not s.get('dead'), 'dead': s.get('dead') or '', 'user': s.get('user') or {},
            'phone_last4': s.get('phone_last4') or '', 'connected_at': s.get('connected_at'), 'api_id': s.get('api_id'),
            'pending': p.get('step') or '', 'pending_phone_last4': (p.get('phone') or '')[-4:] if p else '',
            'channels': st, 'collected_at': db.get_setting('tgdeep:collected_at', None, ws)}


def start_login(api_id, api_hash: str, phone: str, actor: str = 'owner', ws: str = config.WORKSPACE) -> dict:
    """Шаг 1: api_id, api_hash, телефон → Telegram присылает код в приложение. Пустой api_hash — взять сохранённый."""
    old = db.get_setting(KEY, {}, ws) or {}
    try:
        api_id = int(str(api_id or old.get('api_id') or '').strip())
    except ValueError:
        raise ValueError('api_id — это число с my.telegram.org (поле «App api_id»)')
    api_hash = str(api_hash or '').strip() or (vault.unseal(old.get('hash')) if old.get('hash') else '') or ''
    if not re.fullmatch(r'[0-9a-f]{32}', api_hash):
        raise ValueError('api_hash — 32 знака (цифры и латинские a–f) с my.telegram.org (поле «App api_hash»)')
    phone = re.sub(r'[\s()-]', '', str(phone or ''))
    if not re.fullmatch(r'\+?\d{8,15}', phone):
        raise ValueError('Номер телефона — в международном виде, например +359…')
    phone = '+' + phone.lstrip('+')

    async def go():
        c = _client(api_id, api_hash)
        await c.connect()
        try:
            sent = await c.send_code_request(phone)
            return sent.phone_code_hash, c.session.save()
        finally:
            await c.disconnect()
    try:
        h, sess = _run(go())
    except Exception as e:  # noqa
        raise TgStatsError(_human(e))
    db.set_setting(PENDING, {'step': 'code', 'api_id': api_id, 'hash': vault.seal(api_hash), 'phone': phone, 'code_hash': h,
                             'session': vault.seal(sess), 'at': _now()}, ws)
    db.audit(actor, 'tgstats_code_sent', {'phone_last4': phone[-4:]}, ws)
    return status(ws)


def finish_login(code: str, password: str = '', actor: str = 'owner', ws: str = config.WORKSPACE) -> dict:
    """Шаг 2: код из Telegram (и облачный пароль, если включён) → сессия сохраняется зашифрованной."""
    p = db.get_setting(PENDING, {}, ws) or {}
    if not p.get('session'):
        raise ValueError('Сначала нажми «Прислать код»')
    if _ts(p.get('at')) and (dt.datetime.now(dt.timezone.utc) - _ts(p['at'])).total_seconds() > 1800:
        raise ValueError('Прошло больше 30 минут — нажми «Прислать код» снова')
    code = re.sub(r'\D', '', str(code or ''))
    api_id, api_hash, sess0 = int(p['api_id']), vault.unseal(p['hash']) or '', vault.unseal(p['session']) or ''

    async def go():
        from telethon import errors
        c = _client(api_id, api_hash, sess0)
        await c.connect()
        try:
            need_pw = p.get('step') == 'password'
            if not need_pw:
                if not code:
                    raise ValueError('Впиши код из Telegram')
                try:
                    await c.sign_in(phone=p['phone'], code=code, phone_code_hash=p['code_hash'])
                except errors.SessionPasswordNeededError:
                    need_pw = True
            if need_pw:
                if not password:
                    return 'password', c.session.save(), None
                await c.sign_in(password=password)
            me = await c.get_me()
            return 'ok', c.session.save(), {'id': me.id, 'name': ' '.join(x for x in (me.first_name, me.last_name) if x), 'username': me.username or ''}
        finally:
            await c.disconnect()
    try:
        step, sess, user = _run(go())
    except ValueError:
        raise
    except Exception as e:  # noqa
        raise TgStatsError(_human(e))
    if step == 'password':
        db.set_setting(PENDING, {**p, 'step': 'password', 'session': vault.seal(sess)}, ws)
        return status(ws)
    db.set_setting(KEY, {'api_id': api_id, 'hash': vault.seal(api_hash), 'session': vault.seal(sess), 'user': user,
                         'phone_last4': p['phone'][-4:], 'connected_at': _now(), 'connected_by': actor}, ws)
    db.x('DELETE FROM studio_settings WHERE workspace_id = %s AND key = %s', (ws, PENDING))
    db.audit(actor, 'tgstats_connect', {'user': user.get('username') or user.get('name')}, ws)
    threading.Thread(target=lambda: _safe_collect(ws), name='tgdeep-first', daemon=True).start()   # первый сбор — сразу
    return status(ws)


def disconnect(actor: str = 'owner', ws: str = config.WORKSPACE) -> dict:
    """Забыть вход и закрыть сеанс в Telegram (в «Устройствах» он исчезнет)."""
    s = db.get_setting(KEY, {}, ws) or {}
    if s.get('session') and not s.get('dead'):
        try:
            async def go():
                c = _client(int(s['api_id']), vault.unseal(s['hash']) or '', vault.unseal(s['session']) or '')
                await c.connect()
                try:
                    await c.log_out()
                finally:
                    await c.disconnect()
            _run(go())
        except Exception as e:  # noqa — забыть всё равно
            log.info('выход Telegram: %s', e)
    db.x('DELETE FROM studio_settings WHERE workspace_id = %s AND key IN (%s, %s)', (ws, KEY, PENDING))
    db.audit(actor, 'tgstats_disconnect', {}, ws)
    return status(ws)


# ---------- графики статистики Telegram ----------
def parse_graph(data) -> dict:
    """JSON графика Telegram ({"columns": [["x", мс…], ["y0", …]], "names": {"y0": "Joined"}}) → {день: {имя линии: число}}.
    Ось x — время в мс (полночь UTC у дневных графиков)."""
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError:
            return {}
    if not isinstance(data, dict):
        return {}
    cols = {c[0]: c[1:] for c in data.get('columns') or [] if isinstance(c, list) and c}
    xs = cols.pop('x', None)
    if not xs:
        return {}
    names = data.get('names') or {}
    out: dict = {}
    for key, vals in cols.items():
        name = str(names.get(key) or key)
        for x, v in zip(xs, vals):
            try:
                day = dt.datetime.fromtimestamp(int(x) / 1000, dt.timezone.utc).date().isoformat()
            except (TypeError, ValueError, OverflowError):
                continue
            if isinstance(v, (int, float)):
                cell = out.setdefault(day, {})
                cell[name] = cell.get(name, 0) + v
    return out


def graph_step_ms(data) -> int:
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError:
            return 0
    xs = next((c[1:] for c in (data or {}).get('columns') or [] if c and c[0] == 'x'), [])
    return int(xs[1]) - int(xs[0]) if len(xs) >= 2 else 0


def first_day_views(data) -> int | None:
    """Кривая просмотров поста (stats.getMessageStats → views_graph): сумма первых суток, если шаг — час."""
    step = graph_step_ms(data)
    if not step or step > 3600 * 1000:
        return None
    if isinstance(data, str):
        data = json.loads(data)
    cols = [c for c in data.get('columns') or [] if c and c[0] != 'x']
    names = {k: str(v).lower() for k, v in (data.get('names') or {}).items()}
    col = next((c for c in cols if names.get(c[0]) == 'views'), cols[0] if cols else None)
    return int(sum(v for v in (col or [None])[1:25] if isinstance(v, (int, float)))) if col else None


def broadcast_rows(graphs: dict) -> dict:
    """Графики канала {имя графика: JSON} → строки по дням для studio_tg_daily."""
    rows: dict = {}
    for gname in ('growth_graph', 'followers_graph', 'mute_graph', 'interactions_graph'):
        for day, vals in parse_graph(graphs.get(gname)).items():
            r = rows.setdefault(day, {})
            for name, v in vals.items():
                f = LINE.get(name.strip().lower())
                if f:
                    r[f] = int(v)
    for gname, field in (('new_followers_by_source_graph', 'sources'), ('views_by_source_graph', 'view_sources')):
        for day, vals in parse_graph(graphs.get(gname)).items():
            rows.setdefault(day, {})[field] = {k: int(v) for k, v in vals.items() if v}
    for day, vals in parse_graph(graphs.get('reactions_by_emotion_graph')).items():
        rows.setdefault(day, {})['reactions'] = int(sum(vals.values()))
    return rows


def _share(vals: dict) -> dict:
    tot = sum(v for v in vals.values() if isinstance(v, (int, float)))
    return {k: round(v / tot, 3) for k, v in sorted(vals.items(), key=lambda kv: -kv[1])} if tot else {}


def _sum_graph(data) -> dict:
    tot: dict = {}
    for vals in parse_graph(data).values():
        for k, v in vals.items():
            tot[k] = tot.get(k, 0) + v
    return tot


def _reactions(msg) -> int:
    r = getattr(msg, 'reactions', None)
    return int(sum(getattr(x, 'count', 0) or 0 for x in (getattr(r, 'results', None) or [])))


def save_days(did: str, rows: dict, ws: str = config.WORKSPACE) -> int:
    """Строки по дням → studio_tg_daily. Пустое поле старое не затирает; sources/view_sources/extra дописываются."""
    ensure()
    n = 0
    cols = ('followers', 'joined', 'left_n', 'muted', 'unmuted', 'views', 'shares', 'reactions', 'posts', 'post_views', 'post_shares', 'post_reactions')
    for day, r in rows.items():
        vals = [r.get(c) for c in cols]
        db.x(f"INSERT INTO studio_tg_daily (workspace_id, day, direction_id, {', '.join(cols)}, sources, view_sources, extra) "
             f"VALUES (%s, %s, %s, {', '.join(['%s'] * len(cols))}, %s, %s, %s) ON CONFLICT (workspace_id, day, direction_id) DO UPDATE SET "
             + ', '.join(f'{c} = COALESCE(EXCLUDED.{c}, studio_tg_daily.{c})' for c in cols)
             + ", sources = studio_tg_daily.sources || EXCLUDED.sources, view_sources = studio_tg_daily.view_sources || EXCLUDED.view_sources, "
               "extra = studio_tg_daily.extra || EXCLUDED.extra, at = now()",
             (ws, day, did, *vals, db.Jsonb(r.get('sources') or {}), db.Jsonb(r.get('view_sources') or {}), db.Jsonb(r.get('extra') or {})))
        n += 1
    return n


# ---------- сбор ----------
def _targets(ws: str) -> list:
    """Направления с переключателем и подключённым каналом: [(did, chat, bot_username, [(eid, post_id, [shorts ids])])]."""
    from . import meta, stats, telegram
    pub = stats._published(ws)
    out = []
    for did in meta.dir_ids(ws):
        if not flag_on(did, ws):
            continue
        c = telegram._conn(ws, did)
        chat = c.get('chat') or {}
        if not chat.get('id'):
            continue
        posts = []
        for it in pub:
            if (it['row'].get('direction_id') or meta.MAIN_DIR) != did:
                continue
            t = it['dests'].get('telegram') or {}
            if str(t.get('id') or '').isdigit():
                posts.append((it['row']['id'], int(t['id']), [int(s) for s in t.get('shorts') or [] if str(s).isdigit()],
                              it['row'].get('created_at')))
        out.append((did, chat, (c.get('bot') or {}).get('username') or '', posts))
    return out


async def _stats_call(client, req, dc):
    """Запрос статистики: Telegram держит её на своём сервере (stats_dc) — туда и шлём."""
    from telethon import errors
    try:
        return await client(req), dc
    except errors.StatsMigrateError as e:
        dc = e.dc
    sender = await client._borrow_exported_sender(dc)
    try:
        return await sender.send(req), dc
    finally:
        await client._return_exported_sender(sender)


async def _graph_json(client, g, dc):
    from telethon import functions, types
    if isinstance(g, types.StatsGraphAsync):
        try:
            g, dc = await _stats_call(client, functions.stats.LoadAsyncGraphRequest(token=g.token), dc)
        except Exception as e:  # noqa — один график не мешает остальным
            log.info('график Telegram: %s', e)
            return None, dc
    if isinstance(g, types.StatsGraph):
        return g.json.data, dc
    return None, dc


async def _collect_channel(client, did, chat, bot_username, posts, ws, c):
    from telethon import functions, types
    if chat.get('username'):
        ent = await client.get_entity(chat['username'])
    else:
        ent = None
        cid = int(str(chat['id']).replace('-100', '', 1))
        async for d in client.iter_dialogs():
            if getattr(d.entity, 'id', None) == cid:
                ent = d.entity
                break
        if ent is None:
            raise TgStatsError('этого канала нет в списке чатов аккаунта — войди тем аккаунтом, который админ канала')
    full = (await client(functions.channels.GetFullChannelRequest(ent))).full_chat
    res = {'followers': full.participants_count, 'can_view_stats': bool(getattr(full, 'can_view_stats', False)), 'title': getattr(ent, 'title', ''),
           'posts': 0, 'episodes': 0, 'graphs': False, 'invites': 0}
    today = dt.datetime.now(TZ).date()
    rows = {today.isoformat(): {'followers': full.participants_count}}
    # посты за месяц: что вышло в какой день и сколько набрало (просмотры растут — пишем по дню выхода поста)
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=int(c['days_back']))
    by_id = {}
    async for m in client.iter_messages(ent, limit=int(c['max_posts'])):
        if m.date and m.date < since:
            break
        if getattr(m, 'views', None) is None:
            continue
        by_id[m.id] = m
        day = m.date.astimezone(TZ).date().isoformat()
        r = rows.setdefault(day, {})
        r['posts'] = r.get('posts', 0) + 1
        r['post_views'] = r.get('post_views', 0) + (m.views or 0)
        r['post_shares'] = r.get('post_shares', 0) + (m.forwards or 0)
        r['post_reactions'] = r.get('post_reactions', 0) + _reactions(m)
    res['posts'] = len(by_id)
    # посты выпусков (старше месяца — отдельным запросом)
    need = sorted({i for _, p, sh, _ in posts for i in [p] + sh if i not in by_id})
    for i in range(0, len(need), 100):
        for m in await client.get_messages(ent, ids=need[i:i + 100]):
            if m is not None:
                by_id[m.id] = m
    dc = getattr(full, 'stats_dc', None) or 0
    ep_data = {}
    for eid, pid, sh, created in posts:
        m = by_id.get(pid)
        if m is None or getattr(m, 'views', None) is None:
            continue
        ex = {'shares': m.forwards or 0, 'reactions': _reactions(m), 'src': 'mtproto'}
        if getattr(m, 'replies', None) is not None:
            ex['replies'] = m.replies.replies
        shs = [by_id[s] for s in sh if s in by_id and getattr(by_id[s], 'views', None) is not None]
        if shs:
            ex.update(shorts_views=sum(s.views or 0 for s in shs), shorts_posts=len(shs), shorts_shares=sum(s.forwards or 0 for s in shs))
        if res['can_view_stats'] and m.date and (dt.datetime.now(dt.timezone.utc) - m.date).days < int(c['msg_stats_days']):
            try:
                ms, dc = await _stats_call(client, functions.stats.GetMessageStatsRequest(channel=ent, msg_id=pid), dc)
                js, dc = await _graph_json(client, ms.views_graph, dc)
                fd = first_day_views(js) if js else None
                if fd is not None:
                    ex['views_24h'] = fd
            except Exception as e:  # noqa
                log.info('статистика поста %s: %s', pid, e)
        ep_data[eid] = {'views': m.views, 'extra': ex}
    res['episodes'] = len(ep_data)
    # статистика канала (если Telegram её даёт)
    if res['can_view_stats']:
        st, dc = await _stats_call(client, functions.stats.GetBroadcastStatsRequest(channel=ent), dc)
        graphs = {}
        for g in ('growth_graph', 'followers_graph', 'mute_graph', 'interactions_graph', 'views_by_source_graph', 'new_followers_by_source_graph',
                  'languages_graph', 'top_hours_graph', 'reactions_by_emotion_graph'):
            if getattr(st, g, None) is not None:
                graphs[g], dc = await _graph_json(client, getattr(st, g), dc)
        for day, r in broadcast_rows(graphs).items():
            rows.setdefault(day, {}).update({k: v for k, v in r.items() if k != 'followers' or day != today.isoformat()})
        pct = getattr(st, 'enabled_notifications', None)
        summ = {'notif_on_pct': round(pct.part / pct.total * 100, 1) if pct and pct.total else None,
                'views_per_post': getattr(getattr(st, 'views_per_post', None), 'current', None),
                'shares_per_post': getattr(getattr(st, 'shares_per_post', None), 'current', None),
                'reactions_per_post': getattr(getattr(st, 'reactions_per_post', None), 'current', None),
                'languages': _share(_sum_graph(graphs.get('languages_graph'))),
                'top_hours': _sum_graph(graphs.get('top_hours_graph'))}
        rows.setdefault(today.isoformat(), {})['extra'] = {k: v for k, v in summ.items() if v not in (None, {})}
        res['graphs'] = bool(graphs)
    # пригласительные ссылки площадок: сколько вступило по каждой
    try:
        from . import funnel
        mine = funnel.invites(did, ws)
        if mine and bot_username:
            bot = await client.get_input_entity(bot_username)
            r = await client(functions.messages.GetExportedChatInvitesRequest(peer=ent, admin_id=bot, limit=100))
            got = {i.link: (i.usage or 0) for i in r.invites if isinstance(i, types.ChatInviteExported)}
            res['invites'] = funnel.set_invite_usage(did, got, ws)
    except Exception as e:  # noqa
        log.info('приглашения %s: %s', did, e)
    return res, rows, ep_data


def collect(ws: str = config.WORKSPACE) -> dict:
    """Сбор по всем направлениям с переключателем. Нет входа — {'skipped': причина}."""
    ensure()
    s = db.get_setting(KEY, {}, ws) or {}
    if not s.get('session') or s.get('dead'):
        return {'skipped': 'нет входа Telegram для статистики'}
    targets = _targets(ws)
    if not targets:
        return {'skipped': 'ни у одного направления с переключателем нет подключённого канала'}
    c = cfg(ws)

    async def go():
        cl = _client(int(s['api_id']), vault.unseal(s['hash']) or '', vault.unseal(s['session']) or '')
        await cl.connect()
        try:
            if not await cl.is_user_authorized():
                raise _Dead('вход Telegram для статистики слетел — войди снова в «Подключениях»')
            out = {}
            for did, chat, bot, posts in targets:
                try:
                    out[did] = ('ok', *(await _collect_channel(cl, did, chat, bot, posts, ws, c)))
                except Exception as e:  # noqa — один канал не мешает другому
                    if type(e).__name__ in DEAD or isinstance(e, _Dead):
                        raise
                    out[did] = ('err', _human(e) if not isinstance(e, TgStatsError) else str(e))
            return out
        finally:
            await cl.disconnect()
    with _LOCK:
        try:
            got = _run(go())
        except Exception as e:  # noqa
            msg = str(e) if isinstance(e, TgStatsError) else _human(e)
            if type(e).__name__ in DEAD or isinstance(e, _Dead):
                db.set_setting(KEY, {**s, 'dead': msg}, ws)
            db.set_setting('tgdeep:status', {did: {'ok': False, 'text': msg, 'at': _now()} for did, *_ in targets}, ws)
            return {'error': msg}
    from . import stats
    st, summary = {}, {}
    for did, r in got.items():
        if r[0] != 'ok':
            st[did] = {'ok': False, 'text': r[1], 'at': _now()}
            continue
        res, rows, ep_data = r[1], r[2], r[3]
        save_days(did, rows, ws)
        try:
            stats.save_followers(did, 'telegram', res['followers'], '', ws)
        except Exception as e:  # noqa
            log.info('подписчики Telegram: %s', e)
        for eid, data in ep_data.items():
            try:
                stats.ingest(eid, 'telegram', data, ws, early=False)
            except Exception as e:  # noqa
                log.info('пост выпуска %s: %s', eid, e)
        txt = (f"подписчиков {res['followers']}, постов за месяц {res['posts']}, выпусков {res['episodes']}; "
               + ('статистика канала есть (рост, источники, просмотры по дням)' if res['graphs'] else
                  'подробной статистики канала Telegram пока не даёт (нужно больше подписчиков — обычно от 500); просмотры, пересылки и реакции постов собираются'))
        st[did] = {'ok': True, 'text': txt, 'at': _now(), 'can_view_stats': res['can_view_stats'], 'followers': res['followers'], 'title': res['title']}
        summary[did] = {k: res[k] for k in ('followers', 'posts', 'episodes', 'can_view_stats', 'graphs', 'invites')}
    db.set_setting('tgdeep:status', st, ws)
    db.set_setting('tgdeep:collected_at', _now(), ws)
    return summary or {'errors': {d: v['text'] for d, v in st.items()}}


def _safe_collect(ws: str = config.WORKSPACE) -> dict:
    try:
        return collect(ws)
    except Exception as e:  # noqa — сбор не должен ронять Студию
        log.warning('Telegram статистика: %s', e)
        return {'error': str(e)[:200]}


def loop() -> None:
    time.sleep(420)
    while True:
        try:
            s = db.get_setting(KEY, {}) or {}
            if s.get('session') and not s.get('dead') and db.q1("SELECT 1 FROM studio_directions WHERE upper(coalesce(fx_tg_stats, 'FALSE')) = 'TRUE' LIMIT 1"):
                now = dt.datetime.now(TZ)
                last = _ts(db.get_setting('tgdeep:collected_at', None))
                if now.hour >= int(cfg()['hour']) and (not last or last.astimezone(TZ).date() < now.date()):
                    _safe_collect()
        except Exception as e:  # noqa
            log.warning('Telegram статистика (цикл): %s', e)
        time.sleep(1800)


# ---------- для месячного пакета и страницы ----------
def month(did: str, d0: dt.date, d1: dt.date, ws: str = config.WORKSPACE) -> dict:
    """Канал за период: подписчики в начале и конце, пришли/ушли, просмотры и пересылки, посты, откуда пришли подписчики и просмотры."""
    ensure()
    rows = db.q('SELECT * FROM studio_tg_daily WHERE workspace_id = %s AND direction_id = %s AND day BETWEEN %s AND %s ORDER BY day', (ws, did, d0, d1))
    if not rows:
        st = (db.get_setting('tgdeep:status', {}, ws) or {}).get(did) or {}
        why = st.get('text') if st and not st.get('ok') else ('нет входа Telegram для статистики (Подключения → Telegram → «Статистика канала»)'
                                                                 if not status(ws)['connected'] else 'данных за период ещё нет')
        return {'have': False, 'why': why}

    def s(f):
        v = [r[f] for r in rows if r.get(f) is not None]
        return sum(v) if v else None
    fol = [r['followers'] for r in rows if r.get('followers') is not None]
    src: dict = {}
    vsrc: dict = {}
    for r in rows:
        for k, v in (r.get('sources') or {}).items():
            src[k] = src.get(k, 0) + v
        for k, v in (r.get('view_sources') or {}).items():
            vsrc[k] = vsrc.get(k, 0) + v
    posts, pv = s('posts'), s('post_views')
    last_extra = next((r['extra'] for r in reversed(rows) if r.get('extra')), {})
    return {'have': True, 'days': len(rows), 'followers_start': fol[0] if fol else None, 'followers_end': fol[-1] if fol else None,
            'followers_change': (fol[-1] - fol[0]) if len(fol) >= 2 else None, 'joined': s('joined'), 'left': s('left_n'), 'muted': s('muted'),
            'views': s('views'), 'shares': s('shares'), 'reactions': s('reactions'), 'posts': posts, 'post_views': pv, 'post_shares': s('post_shares'),
            'post_reactions': s('post_reactions'), 'views_per_post': round(pv / posts) if posts and pv is not None else None,
            'sources_new_followers': _share(src), 'sources_new_followers_n': src, 'view_sources': _share(vsrc),
            'notif_on_pct': last_extra.get('notif_on_pct'), 'languages': last_extra.get('languages') or {},
            'graphs': any(r.get('joined') is not None for r in rows)}


def page(did: str, ws: str = config.WORKSPACE) -> dict:
    t = dt.datetime.now(TZ).date()
    ensure()
    days = db.q('SELECT day, followers, joined, left_n, views, shares, posts, post_views FROM studio_tg_daily WHERE workspace_id = %s AND direction_id = %s '
                'AND day >= %s ORDER BY day', (ws, did, t - dt.timedelta(days=30)))
    return {'status': (status(ws)['channels'] or {}).get(did) or {}, 'login': {k: v for k, v in status(ws).items() if k != 'channels'},
            'flag_on': flag_on(did, ws), 'month': month(did, t - dt.timedelta(days=30), t, ws),
            'days': [{**r, 'day': r['day'].isoformat()} for r in days]}
