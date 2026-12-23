"""Подключения: каналы и аккаунты, куда конвейер публикует (YouTube, Facebook, Threads, Telegram).

YouTube входит через n8n — Credentials: Студия секретов не видит, берёт из n8n список входов (имя и тип), находит, какие
процессы ими пользуются, и показывает всё в одном окне вместе с тем, что знает сама: ссылка на канал, какие направления
туда публикуют, последние публикации. Подпись и ссылку на канал можно поправить в Студии — они хранятся в studio_accounts.
Facebook и Threads подключаются кнопкой прямо в Студии (вход Meta) и публикует их сама Студия — см. meta.py.
Telegram-канал — бот-админ канала, токен вписывают в Студии; публикует Студия — см. telegram.py.
"""
import logging
import re
import time

import httpx

from . import config, db, n8n
from .flow import runs as flow   # процесс ведёт n8n или Студия — решает движок (23.12, задача 80)

log = logging.getLogger('studio.connections')

PLATFORMS = {
    'youtube': {'title': 'YouTube', 'what': 'длинные видео и шортсы', 'types': ('youTubeOAuth2Api',)},
    'facebook': {'title': 'Facebook', 'what': 'длинные видео на страницу', 'types': ('facebookGraphApi', 'facebookGraphAppApi')},
    'threads': {'title': 'Threads', 'what': 'новости текстом', 'types': ()},
    'instagram': {'title': 'Instagram', 'what': 'Reels из шортсов выпуска', 'types': ()},  # вход — в Студии (meta.py), как Threads
    'telegram': {'title': 'Telegram', 'what': 'канал: пост с обложкой и ссылкой, шортсы видео', 'types': ()},  # входа в n8n нет: бот канала — в Студии
}


def _platform(cred: dict) -> str | None:
    t, name = cred.get('type', ''), str(cred.get('name', '')).lower()
    for pid, p in PLATFORMS.items():
        if t in p['types']:
            return pid
    if 'threads' in name:  # у Threads нет своего типа входа в n8n — узнаём по названию («Threads — …»)
        return 'threads'
    return None


_yt_cache: dict = {}


def youtube_check(force: bool = False) -> dict:
    """Есть ли на самом деле вход в YouTube и к какому каналу он привязан.

    Запись входа в n8n может быть пустой (создана, но в Google никто не входил) — тогда публиковать нельзя.
    Спрашиваем процесс n8n «Студия · 🔑 Проверка входа YouTube»: он читает «мои каналы» (только чтение).
    Ответ: {credential_id, state: ok | no_login | expired | error | unknown, channels: [{id, title, url}], error}.
    """
    now = time.time()
    if not force and _yt_cache.get('at', 0) > now - 600:
        return _yt_cache['data']
    try:
        r = flow.post('/webhook/studio-yt-check', {}, 25)
        body = r.json() if r.status_code == 200 else {}
    except (httpx.HTTPError, ValueError) as e:
        log.warning('проверка входа YouTube: %s', e)
        return {'state': 'unknown', 'error': 'n8n не ответил', 'channels': [], 'credential_id': ''}
    if r.status_code != 200 or not isinstance(body, dict):
        return {'state': 'unknown', 'error': f'проверка недоступна ({r.status_code})', 'channels': [], 'credential_id': ''}
    err = str(body.get('error') or '')
    state = 'ok' if body.get('ok') else ('no_login' if err == 'no_login' else 'expired' if err.startswith('expired') else
                                        'no_channel' if err == 'no_channel' else 'error')
    data = {'credential_id': str(body.get('credential_id') or ''), 'state': state, 'error': '' if state == 'ok' else err[:300],
            'channels': [c for c in (body.get('channels') or []) if isinstance(c, dict)][:10]}
    # (07.12) by_cred — проверка каждого входа YouTube (канал новостей и каналы направлений), ключ — id входа n8n
    data['by_cred'] = {str(k): _yt_state(v) for k, v in (body.get('by_cred') or {}).items() if isinstance(v, dict)} \
        if isinstance(body.get('by_cred'), dict) else {}
    _yt_cache.update(at=now, data=data)
    return data


def _yt_state(b: dict) -> dict:
    """Ответ проверки одного входа → {credential_id, state, error, channels}."""
    err = str(b.get('error') or '')
    state = 'ok' if b.get('ok') else ('no_login' if err == 'no_login' else 'expired' if err.startswith('expired') else
                                     'no_channel' if err == 'no_channel' else 'error')
    return {'credential_id': str(b.get('credential_id') or ''), 'state': state, 'error': '' if state == 'ok' else err[:300],
            'channels': [c for c in (b.get('channels') or []) if isinstance(c, dict)][:10]}


_N8N_CACHE: dict = {}


def _cached(name: str, fn, ttl: int = 60):
    """(04.12) Ответы n8n (входы, процессы) — на минуту: страница «Подключения» открывается сразу, а не через 5 секунд."""
    now = time.time()
    hit = _N8N_CACHE.get(name)
    if hit and hit[0] > now - ttl:
        return hit[1]
    val = fn()
    _N8N_CACHE[name] = (now, val)
    return val


def _creds() -> list:
    return _cached('creds', _creds_now)


def _creds_now() -> list:
    """Входы из n8n. n8n молчит или выключен — те, что уже перенесены в Студию (23.12, задача 80)."""
    try:
        return n8n.credentials()
    except n8n.N8nError:
        own = [{'id': cid, 'name': v.get('name') or cid, 'type': v.get('type') or '', 'created_at': v.get('at')} for cid, v in flow.logins.have().items()]
        if not own:
            raise
        return own


def _usage() -> dict:
    return _cached('usage', _usage_now)


def _usage_now() -> dict:
    """id входа → процессы, которые им пользуются."""
    try:
        wfs = n8n.workflows()
    except n8n.N8nError:
        if not flow.any_on():
            raise
        wfs = flow.workflows()      # те же процессы, что ведёт сама Студия
    out = {}
    for wid, w in wfs.items():
        for node in w.get('nodes') or []:
            for c in (node.get('credentials') or {}).values():
                if isinstance(c, dict) and c.get('id'):
                    names = out.setdefault(str(c['id']), [])
                    if w['name'] not in names:
                        names.append(w['name'])
    return out


def _k6_youtube(creds: list, usage: dict) -> str:
    """Вход YouTube, которым публикует К6 (канал новостей): его же берут новости, если у них не отмечено иное."""
    for c in creds:
        if _platform(c) == 'youtube' and any(str(n).startswith('К6') for n in usage.get(c['id'], [])):
            return c['id']
    return ''


def _dir_yt(d: dict, k6: str) -> str:
    from . import meta
    own = str((d or {}).get('yt_credential_id') or '')
    return own or (k6 if (d or {}).get('id') == meta.MAIN_DIR else '')


def directions_summary(ws: str = config.WORKSPACE) -> list:
    """(04.12) Вкладки страницы «Подключения»: у каждого направления — что подключено именно у него."""
    from . import meta, telegram
    if not db.table_exists('studio_directions'):
        return []
    try:
        creds, usage = _creds(), _usage()
    except n8n.N8nError:
        creds, usage = [], {}
    k6 = _k6_youtube(creds, usage)
    out = []
    for d in db.q("SELECT * FROM studio_directions WHERE workspace_id = %s ORDER BY sort, id", (ws,)):
        st = meta.status(ws, d['id'])
        out.append({'id': d['id'], 'name': d['name'], 'enabled': d['enabled'] == 'TRUE', 'color': d.get('accent_color') or '',
                    'youtube': bool(_dir_yt(d, k6)), 'facebook': st['facebook']['connected'], 'threads': st['threads']['connected'], 'instagram': st['instagram']['connected'],
                    'telegram': telegram.status(ws, d['id']).get('connected', False)})
    return out


def set_youtube(did: str, credential_id: str, actor: str = 'owner', ws: str = config.WORKSPACE) -> dict:
    """Канал YouTube направления = вход n8n. Один вход — одному направлению: каналы не пересекаются.
    Канал новостей здесь не меняется: его публикует К6 (защита от «случайно отключил YouTube у новостей»)."""
    from . import meta
    if did == meta.MAIN_DIR:
        raise ValueError('YouTube новостей публикует К6 — его вход меняется только в n8n (скажи Claude)')
    d = db.q1('SELECT id, name FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, did))
    if not d:
        raise LookupError('Нет такого направления')
    cid = str(credential_id or '').strip()
    if cid:
        creds = _creds_now()
        usage = _usage()
        c = next((x for x in creds if x['id'] == cid), None)
        if not c or _platform(c) != 'youtube':
            raise ValueError('Нет такого входа YouTube в n8n')
        k6 = _k6_youtube(creds, usage)
        taken = [x for x in db.q("SELECT id, name, yt_credential_id FROM studio_directions WHERE workspace_id = %s AND id <> %s", (ws, did))
                 if _dir_yt(x, k6) == cid]
        if taken:
            raise ValueError(f'Этот канал уже у направления «{taken[0]["name"]}» — у каждого направления свой YouTube')
    db.x('UPDATE studio_directions SET yt_credential_id = %s, updated_at = now() WHERE workspace_id = %s AND id = %s', (cid or None, ws, did))
    db.audit(actor, 'direction_youtube', {'direction': did, 'credential_id': cid}, ws)
    return overview(ws, did)


def overview(ws: str = config.WORKSPACE, did: str = '') -> dict:
    """Подключения направления did (пусто — новости): аккаунты, кто туда публикует, последние публикации — только этого направления."""
    from . import meta
    did = meta.norm_dir(did)
    err = None
    try:
        creds = _creds()
        usage = _usage()
    except n8n.N8nError as e:
        creds, usage, err = [], {}, str(e)
    saved = {r['credential_id']: r for r in db.q('SELECT * FROM studio_accounts WHERE workspace_id = %s', (ws,))}
    dirs = db.q("SELECT * FROM studio_directions WHERE workspace_id = %s AND id = %s", (ws, did)) if db.table_exists('studio_directions') else []
    k6 = _k6_youtube(creds, usage)
    my_yt = _dir_yt(dirs[0] if dirs else {'id': did}, k6)
    taken_yt = {_dir_yt(x, k6): x['name'] for x in db.q("SELECT * FROM studio_directions WHERE workspace_id = %s AND id <> %s", (ws, did))} \
        if db.table_exists('studio_directions') else {}
    has_eps = db.table_exists('k_episodes')
    title = "coalesce(script->>'yt_title', script->>'title', id) AS title"
    pubs = db.q(f"SELECT id, {title}, youtube_id, meta->'yt_shorts' AS shorts, updated_at "
                "FROM k_episodes WHERE youtube_id IS NOT NULL AND youtube_id <> '' AND direction_id = %s ORDER BY updated_at DESC LIMIT 5", (did,)) if has_eps else []
    social = {k: db.q(f"SELECT id, {title}, meta->>'{u}' AS url, updated_at FROM k_episodes WHERE meta->>'{i}' IS NOT NULL AND direction_id = %s "
                      "ORDER BY updated_at DESC LIMIT 5", (did,)) if has_eps else []
              for k, i, u in (('facebook', 'fb_video_id', 'fb_url'), ('threads', 'threads_post_id', 'threads_url'), ('instagram', 'ig_url', 'ig_url'))}
    social['telegram'] = db.q(f"SELECT id, {title}, meta->'tg_post'->>'url' AS url, updated_at FROM k_episodes WHERE meta ? 'tg_post' AND direction_id = %s "
                              "ORDER BY updated_at DESC LIMIT 5", (did,)) if has_eps else []
    out = {}
    here = {x['id'] for x in flow.logins.status()['logins'] if x['used'] and x['have']} if flow.any_on() else set()   # входом пользуется сама Студия
    yt = youtube_check() if any(_platform(c) == 'youtube' for c in creds) else None
    for pid, p in PLATFORMS.items():
        accounts = []
        for c in creds:
            if _platform(c) != pid:
                continue
            if pid == 'youtube' and c['id'] != my_yt:  # YouTube: только канал этого направления (остальные — в выборе ниже)
                continue
            s = saved.get(c['id']) or {}
            check = None
            if pid == 'youtube':  # вход в n8n может быть пустым — показываем только проверенное
                check = (yt or {}).get('by_cred', {}).get(c['id']) or \
                    (yt if yt and yt.get('credential_id') == c['id'] else {'state': 'unknown', 'error': '', 'channels': []})
            accounts.append({'credential_id': c['id'], 'credential_name': c['name'], 'title': s.get('title') or c['name'],
                             'url': s.get('url') or '', 'notes': s.get('notes') or '', 'used_by': usage.get(c['id'], []),
                             'connected_at': c.get('created_at'), 'check': check, 'here': c['id'] in here})
        targets = [{'id': d['id'], 'name': d['name'], 'enabled': d['enabled'] == 'TRUE', 'privacy': d['youtube_privacy'] if pid == 'youtube' else ''}
                   for d in dirs if d.get('publish_' + pid) == 'TRUE']
        if pid == 'youtube':
            publications = [{'id': r['id'], 'title': r['title'], 'url': 'https://youtu.be/' + r['youtube_id'],
                             'shorts': len(r['shorts'] or {}), 'at': r['updated_at'].isoformat()} for r in pubs]
        else:
            publications = [{'id': r['id'], 'title': r['title'], 'url': r['url'] or '', 'shorts': 0, 'at': r['updated_at'].isoformat()}
                            for r in social[pid]]
        out[pid] = {'title': p['title'], 'what': p['what'], 'accounts': accounts, 'directions': targets, 'publications': publications}
    # YouTube направления: какие входы n8n можно выбрать (свободные — не занятые другим направлением)
    out['youtube']['own'] = my_yt
    out['youtube']['main'] = did == meta.MAIN_DIR
    out['youtube']['choices'] = [{'id': c['id'], 'name': c['name'], 'taken_by': taken_yt.get(c['id'], '')}
                                 for c in creds if _platform(c) == 'youtube']
    return {'platforms': out, 'error': err}


def save(credential_id: str, data: dict, actor: str = 'owner', ws: str = config.WORKSPACE) -> dict:
    """Подпись, ссылка на канал и заметка к входу из n8n (сам вход и секреты — только в n8n)."""
    if not re.fullmatch(r'[A-Za-z0-9]{6,40}', credential_id or ''):
        raise LookupError('Нет такого подключения')
    if credential_id not in {c['id'] for c in _creds_now()}:
        raise LookupError('Нет такого входа в n8n — обнови страницу')
    title = str(data.get('title') or '').strip()[:120]
    url = str(data.get('url') or '').strip()[:300]
    if url and not re.match(r'^https://', url):
        raise ValueError('Ссылка на канал — начинается с https://')
    notes = str(data.get('notes') or '').strip()[:500]
    db.x('INSERT INTO studio_accounts (workspace_id, credential_id, title, url, notes, updated_by) VALUES (%s, %s, %s, %s, %s, %s) '
         'ON CONFLICT (workspace_id, credential_id) DO UPDATE SET title = EXCLUDED.title, url = EXCLUDED.url, notes = EXCLUDED.notes, '
         'updated_at = now(), updated_by = EXCLUDED.updated_by', (ws, credential_id, title, url, notes, actor))
    db.audit(actor, 'account_update', {'credential_id': credential_id, 'title': title, 'url': url}, ws)
    return overview(ws)
