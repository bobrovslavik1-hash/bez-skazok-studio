"""Воронка: свои короткие ссылки, метки бота, приглашения в канал, заявки (11.12, «Аналитик», шаг 7, часть Б; задание —
docs/АНАЛИТИК/07_TELEGRAM_И_NODA.md). Переключатель направления «Telegram подробно и воронка» (fx_tg_stats). Цена — $0.

1. Короткие ссылки Студии `…/go/{код}` (studio_go_links): переход записывается (время, код, откуда пришёл — только сайт, без IP:
   для подсчёта уникальных — хэш IP+день с секретом сервера, сам IP не храним; превью ботов соцсетей — отдельно, не переход) и сразу
   перенаправляет. Код вида yt-urok14-opisanie: начало — площадка (yt, th, fb, ig, tg, tt, site). Ссылка на сайт — с UTM по желанию.
   Переключатель выключен — ссылка всё равно перенаправляет (ничего не ломается), только не считает.
2. Ссылки на бота с меткой `t.me/<бот>?start=yt_urok14`: бот при «Старт» получает метку → событие start с площадкой и меткой.
   Первое сообщение после «Старт» — заявка (lead): владельцу уходит сообщение в Telegram (редко и важно). Студия сама читает бота
   (getUpdates), только если у бота нет вебхука (его не держит n8n); иначе n8n может слать события в /internal/funnel.
   Приветствие на «Старт» — только если Алекс сам вписал текст (по умолчанию бот молчит).
3. Пригласительные ссылки в канал — своя на каждую площадку (createChatInviteLink с именем площадки). Сколько вступило: по событиям
   бота (chat_member) и по входу Telegram для статистики (tgdeep — число вступивших по каждой ссылке).
4. Заявка и продажа вручную — кнопкой в Студии (сумма по желанию).
5. Воронка за период: просмотры → переходы → старт бота → вступили → заявки → продажи; «заявок на 1000 просмотров» по площадкам и меткам.
"""
import datetime as dt
import hashlib
import json
import logging
import re
import time
import urllib.parse
from zoneinfo import ZoneInfo

from . import config, db

log = logging.getLogger('studio.funnel')
TZ = ZoneInfo('Europe/Sofia')
PREFIX = {'yt': 'youtube', 'th': 'threads', 'fb': 'facebook', 'ig': 'instagram', 'tg': 'telegram', 'tt': 'tiktok', 'site': 'site', 'li': 'linkedin'}
PLATS = ('youtube', 'threads', 'facebook', 'instagram', 'telegram', 'tiktok', 'site', 'linkedin', 'other')
PLAT_RU = {'youtube': 'YouTube', 'threads': 'Threads', 'facebook': 'Facebook', 'instagram': 'Instagram', 'telegram': 'Telegram', 'tiktok': 'TikTok',
           'site': 'сайт', 'linkedin': 'LinkedIn', 'other': 'другое'}
KINDS = ('click', 'start', 'join', 'lead', 'sale')
CODE_RE = re.compile(r'^[a-z0-9][a-z0-9_-]{1,63}$')
START_RE = re.compile(r'^/start(?:@\w+)?(?:\s+([A-Za-z0-9_-]{1,64}))?\s*$')
BOT_UA = re.compile(r'bot|crawl|spider|preview|facebookexternalhit|meta-externalagent|whatsapp|telegram|slack|discord|skype|vkshare|embedly|curl|wget|python',
                    re.I)
CFG = {'lead_dir': 'avtomatizaciya-i-uroki', 'welcome': {}, 'lead_window_days': 30, 'notify': True}
SCHEMA = """
CREATE TABLE IF NOT EXISTS studio_go_links (
  workspace_id TEXT NOT NULL DEFAULT 'main', code TEXT NOT NULL, url TEXT NOT NULL, direction_id TEXT NOT NULL DEFAULT 'news',
  platform TEXT NOT NULL DEFAULT 'other', episode_id TEXT NOT NULL DEFAULT '', label TEXT NOT NULL DEFAULT '', utm BOOLEAN NOT NULL DEFAULT FALSE,
  archived BOOLEAN NOT NULL DEFAULT FALSE, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), created_by TEXT, PRIMARY KEY (workspace_id, code));
CREATE TABLE IF NOT EXISTS studio_go_hits (
  id BIGSERIAL PRIMARY KEY, workspace_id TEXT NOT NULL DEFAULT 'main', code TEXT NOT NULL, at TIMESTAMPTZ NOT NULL DEFAULT now(),
  visitor TEXT NOT NULL DEFAULT '', bot BOOLEAN NOT NULL DEFAULT FALSE, ref TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS studio_go_hits_code ON studio_go_hits (workspace_id, code, at);
CREATE TABLE IF NOT EXISTS studio_funnel (
  id BIGSERIAL PRIMARY KEY, workspace_id TEXT NOT NULL DEFAULT 'main', direction_id TEXT NOT NULL, kind TEXT NOT NULL,
  platform TEXT NOT NULL DEFAULT 'other', campaign TEXT NOT NULL DEFAULT '', episode_id TEXT NOT NULL DEFAULT '', user_hash TEXT NOT NULL DEFAULT '',
  contact TEXT NOT NULL DEFAULT '', name TEXT NOT NULL DEFAULT '', text TEXT NOT NULL DEFAULT '', amount NUMERIC, note TEXT NOT NULL DEFAULT '',
  at TIMESTAMPTZ NOT NULL DEFAULT now(), by TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS studio_funnel_dir ON studio_funnel (workspace_id, direction_id, at);
CREATE TABLE IF NOT EXISTS studio_tg_invites (
  workspace_id TEXT NOT NULL DEFAULT 'main', link TEXT NOT NULL, direction_id TEXT NOT NULL, platform TEXT NOT NULL, name TEXT NOT NULL DEFAULT '',
  usage INT, usage_at TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), created_by TEXT, PRIMARY KEY (workspace_id, link));
"""
_READY = False


def ensure() -> None:
    global _READY
    if not _READY:
        if not db.table_exists('studio_tg_invites'):
            db.x(SCHEMA)
        _READY = True


def cfg(ws: str = config.WORKSPACE) -> dict:
    c = db.get_setting('funnel:cfg', None, ws)
    return {**CFG, **(c if isinstance(c, dict) else {})}


def flag_on(did: str, ws: str = config.WORKSPACE) -> bool:
    from . import tgdeep
    return tgdeep.flag_on(did, ws)


def _hash(*parts) -> str:
    return hashlib.sha256(('funnel:' + (config.SECRET or 'dev') + ':' + ':'.join(str(p) for p in parts)).encode()).hexdigest()[:16]


def platform_of(code: str) -> str:
    """«yt-urok14», «yt_urok14», «th-post-0312» → площадка по началу кода/метки."""
    head = re.split(r'[-_]', str(code or '').lower(), maxsplit=1)[0]
    return PREFIX.get(head, 'other')


# ---------- 1. короткие ссылки ----------
def _clean_url(url: str) -> str:
    u = str(url or '').strip()
    p = urllib.parse.urlsplit(u)
    if p.scheme not in ('http', 'https') or not p.netloc or len(u) > 1500:
        raise ValueError('Куда вести — полный адрес, начинается с https://')
    return u


def with_utm(url: str, platform: str, code: str) -> str:
    """UTM — только для своего сайта: у t.me, YouTube и соцсетей своя статистика, метки там лишние."""
    p = urllib.parse.urlsplit(url)
    host = p.netloc.lower()
    if any(h in host for h in ('t.me', 'telegram.', 'youtube.', 'youtu.be', 'facebook.', 'instagram.', 'threads.', 'tiktok.')):
        return url
    q = urllib.parse.parse_qsl(p.query, keep_blank_values=True)
    have = {k for k, _ in q}
    q += [(k, v) for k, v in (('utm_source', platform), ('utm_medium', 'social'), ('utm_campaign', code)) if k not in have]
    return urllib.parse.urlunsplit((p.scheme, p.netloc, p.path, urllib.parse.urlencode(q), p.fragment))


def link_url(code: str) -> str:
    return (config.PUBLIC_URL or '') + '/go/' + code


def create_link(code: str, url: str, did: str = 'news', platform: str = '', episode_id: str = '', label: str = '', utm: bool = False,
                actor: str = 'owner', ws: str = config.WORKSPACE) -> dict:
    ensure()
    code = str(code or '').strip().lower().replace(' ', '-')
    if not CODE_RE.fullmatch(code):
        raise ValueError('Код ссылки — латиница, цифры, «-» и «_», 2–64 знака; начало — площадка: yt-…, th-…, fb-…, ig-…, tg-…, site-…')
    url = _clean_url(url)
    plat = platform if platform in PLATS else platform_of(code)
    if db.q1('SELECT 1 FROM studio_go_links WHERE workspace_id = %s AND code = %s', (ws, code)):
        raise ValueError('Такой код уже есть — придумай другой (старые ссылки уже где-то стоят, их не трогаем)')
    db.x('INSERT INTO studio_go_links (workspace_id, code, url, direction_id, platform, episode_id, label, utm, created_by) '
         'VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)', (ws, code, url, did or 'news', plat, str(episode_id or '')[:80], str(label or '')[:200],
                                                       bool(utm), actor))
    db.audit(actor, 'go_link_create', {'code': code, 'direction': did}, ws)
    return {'code': code, 'short': link_url(code), 'url': url, 'platform': plat}


def archive_link(code: str, archived: bool = True, actor: str = 'owner', ws: str = config.WORKSPACE) -> dict:
    """Убрать из списка (ссылка продолжает вести куда вела — она уже где-то опубликована)."""
    ensure()
    n = db.x('UPDATE studio_go_links SET archived = %s WHERE workspace_id = %s AND code = %s', (bool(archived), ws, code))
    if not n:
        raise LookupError('Нет такой ссылки')
    return {'code': code, 'archived': bool(archived)}


def is_bot(ua: str) -> bool:
    return not ua or bool(BOT_UA.search(ua))


def go(code: str, ua: str = '', ip: str = '', ref: str = '', ws: str = config.WORKSPACE) -> str | None:
    """Переход по короткой ссылке → куда вести (None — нет такой). Запись — только при включённом переключателе."""
    ensure()
    code = str(code or '').strip().lower()
    if not CODE_RE.fullmatch(code):
        return None
    r = db.q1('SELECT url, direction_id, platform, utm FROM studio_go_links WHERE workspace_id = %s AND code = %s', (ws, code))
    if not r:
        return None
    try:
        if flag_on(r['direction_id'], ws):
            day = dt.datetime.now(TZ).date().isoformat()
            host = urllib.parse.urlsplit(ref or '').netloc.lower()[:120]
            db.x('INSERT INTO studio_go_hits (workspace_id, code, visitor, bot, ref) VALUES (%s, %s, %s, %s, %s)',
                 (ws, code, _hash(ip, ua[:200], day), is_bot(ua), host))
    except Exception as e:  # noqa — счётчик не мешает перейти
        log.warning('переход %s: %s', code, e)
    return with_utm(r['url'], r['platform'], code) if r['utm'] else r['url']


def links(did: str, ws: str = config.WORKSPACE, archived: bool = False) -> list:
    ensure()
    rows = db.q('SELECT l.*, (SELECT count(DISTINCT visitor) FROM studio_go_hits h WHERE h.workspace_id = l.workspace_id AND h.code = l.code AND NOT h.bot) AS clicks, '
                '(SELECT count(*) FROM studio_go_hits h WHERE h.workspace_id = l.workspace_id AND h.code = l.code AND NOT h.bot) AS hits, '
                '(SELECT max(at) FROM studio_go_hits h WHERE h.workspace_id = l.workspace_id AND h.code = l.code AND NOT h.bot) AS last_at '
                'FROM studio_go_links l WHERE l.workspace_id = %s AND l.direction_id = %s AND l.archived = %s ORDER BY l.created_at DESC',
                (ws, did, bool(archived)))
    return [{'code': r['code'], 'short': link_url(r['code']), 'url': r['url'], 'platform': r['platform'], 'episode_id': r['episode_id'], 'label': r['label'],
             'utm': r['utm'], 'clicks': r['clicks'], 'hits': r['hits'], 'last_at': r['last_at'].isoformat() if r['last_at'] else None,
             'created_at': r['created_at'].isoformat()} for r in rows]


# ---------- 2. метки бота и заявки ----------
def parse_start(text: str) -> dict | None:
    """«/start yt_urok14» → {'payload': 'yt_urok14', 'platform': 'youtube', 'campaign': 'urok14'}; «/start» без метки — платформа other."""
    m = START_RE.match(str(text or '').strip())
    if not m:
        return None
    payload = (m.group(1) or '').lower()
    parts = re.split(r'[-_]', payload, maxsplit=1)
    plat = PREFIX.get(parts[0], 'other') if payload else 'other'
    camp = (parts[1] if len(parts) > 1 and plat != 'other' else payload)
    return {'payload': payload, 'platform': plat, 'campaign': camp}


def record(kind: str, did: str, platform: str = 'other', campaign: str = '', user_key: str = '', contact: str = '', name: str = '', text: str = '',
           amount=None, note: str = '', episode_id: str = '', by: str = 'bot', ws: str = config.WORKSPACE) -> int | None:
    ensure()
    if kind not in KINDS:
        raise ValueError('Неизвестное событие воронки')
    platform = platform if platform in PLATS else 'other'
    uh = _hash('u', user_key) if user_key else ''
    if kind in ('start', 'join') and uh and db.q1(   # повторное «Старт» того же человека с той же меткой за сутки — не новое
            "SELECT 1 FROM studio_funnel WHERE workspace_id = %s AND direction_id = %s AND kind = %s AND user_hash = %s AND campaign = %s "
            "AND at > now() - interval '1 day'", (ws, did, kind, uh, campaign)):
        return None
    try:
        amount = round(float(amount), 2) if amount not in (None, '') else None
    except (TypeError, ValueError):
        raise ValueError('Сумма — число')
    r = db.q1('INSERT INTO studio_funnel (workspace_id, direction_id, kind, platform, campaign, episode_id, user_hash, contact, name, text, amount, note, by) '
              'VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id',
              (ws, did, kind, platform, str(campaign or '')[:80], str(episode_id or '')[:80], uh, str(contact or '')[:120], str(name or '')[:120],
               str(text or '')[:1000], amount, str(note or '')[:500], str(by or '')[:40]))
    return r['id'] if r else None


def mark(did: str, kind: str, platform: str = '', campaign: str = '', amount=None, note: str = '', contact: str = '', actor: str = 'owner',
         ws: str = config.WORKSPACE) -> dict:
    """Кнопка в Студии: «заявка» или «продажа» вручную (пришла не через бота — в личку, на почту, по телефону)."""
    if kind not in ('lead', 'sale'):
        raise ValueError('Отметить можно заявку или продажу')
    plat = platform if platform in PLATS else (platform_of(campaign) if campaign else 'other')
    i = record(kind, did, plat, campaign, '', contact, '', '', amount, note, '', actor, ws)
    db.audit(actor, 'funnel_mark', {'kind': kind, 'direction': did, 'platform': plat}, ws)
    return {'id': i, 'kind': kind, 'platform': plat}


def unmark(eid: int, actor: str = 'owner', ws: str = config.WORKSPACE) -> dict:
    """Ошибся кнопкой — убрать отметку (только ручные заявки и продажи)."""
    ensure()
    n = db.x("DELETE FROM studio_funnel WHERE workspace_id = %s AND id = %s AND kind IN ('lead', 'sale') AND by <> 'bot'", (ws, int(eid)))
    if not n:
        raise LookupError('Нет такой ручной отметки')
    db.audit(actor, 'funnel_unmark', {'id': eid}, ws)
    return {'ok': True}


def _lead_dir(dirs: list, ws: str) -> str:
    c = cfg(ws)
    return c['lead_dir'] if c['lead_dir'] in dirs else dirs[0]


def handle_update(u: dict, dirs: list, chat_dirs: dict, token: str, ws: str = config.WORKSPACE) -> str | None:
    """Одно обновление бота → событие воронки. dirs — направления этого бота с переключателем; chat_dirs — {id канала: направление}."""
    cm = u.get('chat_member')
    if cm:   # вступил в канал (по пригласительной ссылке — знаем площадку)
        did = chat_dirs.get(str((cm.get('chat') or {}).get('id')))
        old, new = (cm.get('old_chat_member') or {}).get('status'), (cm.get('new_chat_member') or {}).get('status')
        if did and new in ('member', 'administrator') and old in ('left', 'kicked', None):
            inv = cm.get('invite_link') or {}
            plat = 'other'
            if inv.get('invite_link'):
                r = db.q1('SELECT platform FROM studio_tg_invites WHERE workspace_id = %s AND link = %s', (ws, inv['invite_link']))
                plat = (r or {}).get('platform') or platform_of(inv.get('name') or '')
            record('join', did, plat, inv.get('name') or '', str((cm.get('from') or {}).get('id') or ''), by='bot', ws=ws)
            return 'join'
        return None
    m = u.get('message') or {}
    if (m.get('chat') or {}).get('type') != 'private' or not m.get('text') or not dirs:
        return None
    frm = m.get('from') or {}
    uid = str(frm.get('id') or '')
    contact = ('@' + frm['username']) if frm.get('username') else f'tg://user?id={uid}'
    name = ' '.join(x for x in (frm.get('first_name'), frm.get('last_name')) if x)
    st = parse_start(m['text'])
    did = _lead_dir(dirs, ws)
    if st:
        record('start', did, st['platform'], st['campaign'], uid, contact, name, by='bot', ws=ws)
        hello = (cfg(ws).get('welcome') or {}).get(did) or ''
        if hello.strip():
            try:
                from . import telegram
                telegram._call(token, 'sendMessage', {'chat_id': m['chat']['id'], 'text': hello[:4000]})
            except Exception as e:  # noqa
                log.info('приветствие бота: %s', e)
        return 'start'
    if m['text'].startswith('/'):
        return None
    uh = _hash('u', uid)
    win = int(cfg(ws)['lead_window_days'])
    s = db.q1("SELECT platform, campaign FROM studio_funnel WHERE workspace_id = %s AND direction_id = %s AND kind = 'start' AND user_hash = %s "
              "AND at > now() - make_interval(days => %s) ORDER BY at DESC LIMIT 1", (ws, did, uh, win))
    if db.q1("SELECT 1 FROM studio_funnel WHERE workspace_id = %s AND direction_id = %s AND kind = 'lead' AND user_hash = %s "
             "AND at > now() - make_interval(days => %s)", (ws, did, uh, win)):
        return None   # заявка этого человека уже есть — дальше переписка, не новая заявка
    plat, camp = (s['platform'], s['campaign']) if s else ('telegram', 'без метки')
    record('lead', did, plat, camp, uid, contact, name, m['text'], by='bot', ws=ws)
    if cfg(ws).get('notify'):
        from . import meta
        db.notify(f'📩 Заявка · {meta._dname(did, ws)} · {PLAT_RU.get(plat, plat)}{" · " + camp if camp else ""}\n{name or "без имени"} {contact}\n«{m["text"][:400]}»',
                  'lead', ws)
    return 'lead'


def _bots(ws: str) -> dict:
    """{токен: {'dirs': [направления с переключателем], 'chats': {id канала: направление}}} — один бот читается один раз."""
    from . import meta, telegram, vault
    out: dict = {}
    for did in meta.dir_ids(ws):
        if not flag_on(did, ws):
            continue
        c = telegram._conn(ws, did)
        tok = vault.unseal(c.get('enc')) if c.get('enc') else None
        if not tok:
            continue
        b = out.setdefault(tok, {'dirs': [], 'chats': {}, 'bot': (c.get('bot') or {}).get('username') or ''})
        b['dirs'].append(did)
        if (c.get('chat') or {}).get('id'):
            b['chats'][str(c['chat']['id'])] = did
    return out


def poll_once(ws: str = config.WORKSPACE) -> dict:
    """Прочитать новые обновления ботов. Бот с вебхуком (его держит n8n) не трогаем — только отмечаем причину."""
    from . import telegram
    ensure()
    res = {}
    st = db.get_setting('funnel:bots', {}, ws) or {}
    for tok, b in _bots(ws).items():
        bid = tok.split(':', 1)[0]
        s = st.get(bid) or {}
        try:
            now = time.time()
            if not s.get('checked') or now - float(s['checked']) > 3600 or s.get('webhook'):
                wh = telegram._call(tok, 'getWebhookInfo') or {}
                s.update(checked=now, webhook=bool(wh.get('url')))
            if s.get('webhook'):
                s.update(text=f'бота @{b["bot"]} держит n8n (вебхук) — метки «Старт» и заявки Студия сама не видит; вступления по ссылкам считает вход Telegram для статистики',
                         ok=False)
                st[bid] = s
                continue
            ups = telegram._call(tok, 'getUpdates', {'offset': int(s.get('offset') or 0), 'timeout': 0, 'limit': 100,
                                                     'allowed_updates': json.dumps(['message', 'chat_member'])}, timeout=20) or []
            n = 0
            for u in ups:
                s['offset'] = int(u['update_id']) + 1
                try:
                    if handle_update(u, b['dirs'], b['chats'], tok, ws):
                        n += 1
                except Exception as e:  # noqa
                    log.warning('обновление бота: %s', e)
            s.update(ok=True, text=f'бот @{b["bot"]} читается Студией: «Старт» с меткой, заявки и вступления по ссылкам записываются', at=dt.datetime.now(dt.timezone.utc).isoformat())
            res[bid] = n
        except Exception as e:  # noqa
            s.update(ok=False, text=f'бот @{b["bot"]}: {telegram.clean(e)[:200]}')
        st[bid] = s
    db.set_setting('funnel:bots', st, ws)
    return res


def loop() -> None:
    time.sleep(240)
    while True:
        try:
            if db.q1("SELECT 1 FROM studio_directions WHERE upper(coalesce(fx_tg_stats, 'FALSE')) = 'TRUE' LIMIT 1"):
                poll_once()
        except Exception as e:  # noqa — воронка не должна ронять Студию
            log.warning('воронка: %s', e)
        time.sleep(60)


# ---------- 3. пригласительные ссылки в канал ----------
def create_invite(did: str, platform: str, actor: str = 'owner', ws: str = config.WORKSPACE) -> dict:
    from . import telegram
    ensure()
    if platform not in PLATS:
        raise ValueError('Выбери площадку')
    tok, chat = telegram._token_chat(ws, did)
    have = db.q1('SELECT link FROM studio_tg_invites WHERE workspace_id = %s AND direction_id = %s AND platform = %s', (ws, did, platform))
    if have:
        return {'link': have['link'], 'platform': platform, 'again': True}
    r = telegram._call(tok, 'createChatInviteLink', {'chat_id': chat['id'], 'name': PLAT_RU.get(platform, platform)[:32]})
    db.x('INSERT INTO studio_tg_invites (workspace_id, link, direction_id, platform, name, usage, created_by) VALUES (%s, %s, %s, %s, %s, 0, %s)',
         (ws, r['invite_link'], did, platform, r.get('name') or '', actor))
    db.audit(actor, 'tg_invite_create', {'direction': did, 'platform': platform}, ws)
    return {'link': r['invite_link'], 'platform': platform}


def invites(did: str, ws: str = config.WORKSPACE) -> list:
    ensure()
    rows = db.q('SELECT i.*, (SELECT count(*) FROM studio_funnel f WHERE f.workspace_id = i.workspace_id AND f.direction_id = i.direction_id AND f.kind = %s '
                'AND f.platform = i.platform) AS joins_bot FROM studio_tg_invites i WHERE i.workspace_id = %s AND i.direction_id = %s ORDER BY i.created_at',
                ('join', ws, did))
    return [{'link': r['link'], 'platform': r['platform'], 'name': r['name'], 'usage': r['usage'], 'joins_bot': r['joins_bot'],
             'usage_at': r['usage_at'].isoformat() if r['usage_at'] else None} for r in rows]


def set_invite_usage(did: str, got: dict, ws: str = config.WORKSPACE) -> int:
    n = 0
    for link, usage in got.items():
        n += db.x('UPDATE studio_tg_invites SET usage = %s, usage_at = now() WHERE workspace_id = %s AND direction_id = %s AND link = %s',
                  (int(usage), ws, did, link))
    return n


# ---------- 5. воронка ----------
def report(did: str, d0: dt.date, d1: dt.date, ws: str = config.WORKSPACE) -> dict:
    """Просмотры → переходы → «Старт» → вступили → заявки → продажи по площадкам за период; заявок на 1000 просмотров; по меткам."""
    ensure()
    t0 = dt.datetime.combine(d0, dt.time(0), TZ)
    t1 = dt.datetime.combine(d1 + dt.timedelta(days=1), dt.time(0), TZ)
    plat: dict = {}

    def P(p):
        return plat.setdefault(p, {'views': 0, 'clicks': 0, 'starts': 0, 'joins': 0, 'leads': 0, 'sales': 0, 'amount': 0.0})
    if db.table_exists('studio_stats') and db.table_exists('k_episodes'):   # просмотры выпусков направления, вышедших за период
        for r in db.q("SELECT s.platform, sum(s.views)::bigint AS v FROM studio_stats s JOIN k_episodes e ON e.id = s.episode_id "
                      "WHERE s.workspace_id = %s AND coalesce(e.direction_id, 'news') = %s AND e.created_at >= %s AND e.created_at < %s GROUP BY s.platform",
                      (ws, did, t0, t1)):
            if r['v']:
                P(r['platform'])['views'] += int(r['v'])
    camp: dict = {}
    for r in db.q('SELECT l.platform, l.code, l.label, count(DISTINCT h.visitor) AS c FROM studio_go_hits h JOIN studio_go_links l ON l.workspace_id = h.workspace_id '
                  'AND l.code = h.code WHERE h.workspace_id = %s AND l.direction_id = %s AND NOT h.bot AND h.at >= %s AND h.at < %s GROUP BY l.platform, l.code, l.label',
                  (ws, did, t0, t1)):
        P(r['platform'])['clicks'] += r['c']
        camp.setdefault(r['code'], {'platform': r['platform'], 'code': r['code'], 'label': r['label'] or r['code'], 'clicks': 0, 'starts': 0, 'leads': 0,
                                     'sales': 0})['clicks'] += r['c']
    key = {'start': 'starts', 'join': 'joins', 'lead': 'leads', 'sale': 'sales'}
    for r in db.q('SELECT kind, platform, campaign, count(*) AS n, sum(amount) AS a FROM studio_funnel WHERE workspace_id = %s AND direction_id = %s '
                  'AND at >= %s AND at < %s GROUP BY kind, platform, campaign', (ws, did, t0, t1)):
        k = key.get(r['kind'])
        if not k:
            continue
        P(r['platform'])[k] += r['n']
        if r['kind'] == 'sale' and r['a'] is not None:
            P(r['platform'])['amount'] += float(r['a'])
        if r['campaign'] and k != 'joins':
            c = camp.setdefault(f"{r['platform']}:{r['campaign']}", {'platform': r['platform'], 'label': r['campaign'], 'clicks': 0, 'starts': 0, 'leads': 0, 'sales': 0})
            c[k] += r['n']
    tot = {k: sum(v[k] for v in plat.values()) for k in ('views', 'clicks', 'starts', 'joins', 'leads', 'sales', 'amount')}
    for v in list(plat.values()) + [tot]:
        v['amount'] = round(v['amount'], 2)
        v['leads_per_1000_views'] = round(v['leads'] / v['views'] * 1000, 2) if v['views'] else None
        v['click_rate_pct'] = round(v['clicks'] / v['views'] * 100, 2) if v['views'] else None
    return {'period': {'from': d0.isoformat(), 'to': d1.isoformat()}, 'total': tot,
            'platforms': {k: v for k, v in sorted(plat.items(), key=lambda kv: -kv[1]['views'])},
            'campaigns': sorted(camp.values(), key=lambda c: -(c['leads'] * 1000 + c['starts'] * 10 + c['clicks']))[:30],
            'invites': invites(did, ws)}


def recent(did: str, ws: str = config.WORKSPACE, limit: int = 30) -> list:
    ensure()
    rows = db.q("SELECT id, kind, platform, campaign, contact, name, text, amount, note, at, by FROM studio_funnel WHERE workspace_id = %s AND direction_id = %s "
                "AND kind IN ('lead', 'sale', 'start') ORDER BY at DESC LIMIT %s", (ws, did, int(limit)))
    return [{**r, 'amount': float(r['amount']) if r['amount'] is not None else None, 'at': r['at'].isoformat()} for r in rows]


def page(did: str, ws: str = config.WORKSPACE) -> dict:
    from . import telegram
    t = dt.datetime.now(TZ).date()
    bot = (telegram._conn(ws, did).get('bot') or {}).get('username') or ''
    bots = db.get_setting('funnel:bots', {}, ws) or {}
    return {'flag_on': flag_on(did, ws), 'base': (config.PUBLIC_URL or '') + '/go/', 'bot': bot,
            'bot_state': next((v for v in bots.values() if bot and ('@' + bot) in str(v.get('text') or '')), {}),
            'links': links(did, ws), 'report': report(did, t - dt.timedelta(days=30), t, ws), 'recent': recent(did, ws),
            'welcome': (cfg(ws).get('welcome') or {}).get(did) or '', 'plats': {k: PLAT_RU[k] for k in PLATS}}


def set_welcome(did: str, text: str, actor: str = 'owner', ws: str = config.WORKSPACE) -> dict:
    c = db.get_setting('funnel:cfg', {}, ws) or {}
    w = dict(c.get('welcome') or {})
    w[did] = str(text or '').strip()[:2000]
    db.set_setting('funnel:cfg', {**c, 'welcome': w}, ws)
    db.audit(actor, 'funnel_welcome', {'direction': did, 'len': len(w[did])}, ws)
    return {'welcome': w[did]}
