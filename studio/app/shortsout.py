"""Открытый шортс — ещё на Facebook и в Threads (30.12, задача 101, пункт 7 итога «Большой статистики»; «да» Алекса 29.12, 20:08).

Из длинного выпуска Студия делает три шортса, на YouTube они приходят закрытыми, и Алекс сам решает, какой открыть. Раньше на этом всё кончалось:
на Facebook и в Threads их не было, хотя смотрят там короткое. Теперь открытый на YouTube шортс (это видно в часовом сборе К8, studio_stats_cuts.privacy)
сам уходит и туда — тем же файлом, со своим заголовком. Выбор остаётся за Алексом: закрытый шортс никуда не идёт, новых дел у него нет.

Правила: только выпуски с 30.12 и не старше трёх дней (остывшую новость не несём); на одной площадке между шортсами не меньше двух часов; ночью (23–8) ждём;
площадка — та, что включена у направления и подключена в «Подключениях». Facebook делает из вертикального видео Reels сам. Ссылок в тексте нет: со ссылкой площадки показывают реже.
Память — meta.out_shorts выпуска: {шортс: {facebook: {id, url, at}, threads: {…}}}; вышедшее второй раз не идёт. Не вышло три раза — одно сообщение и больше не пробуем."""
import logging
import re
import time

from . import config, db

log = logging.getLogger('studio.shortsout')
FLAG, NESTED = 'fx_shorts_out', 'out_shorts'
SINCE, KEEP_DAYS, GAP_MIN, TRIES, EVERY_S = '2026-12-30', 3, 120, 3, 300
NAMES = {'facebook': 'Facebook', 'threads': 'Threads'}
_last = [0.0]


def _night() -> bool:
    h = db.q1("SELECT extract(hour FROM now() AT TIME ZONE 'Europe/Sofia')::int AS h")['h']
    return h >= 23 or h < 8


def due(ws: str = config.WORKSPACE) -> list:
    """Открытые шортсы, которых ещё нет на площадке: [{eid, name, platform, title, tries}], первым — тот, что открыли раньше."""
    from . import cuts
    cuts.ensure()
    rows = db.q("""SELECT c.episode_id AS eid, c.item, c.title, c.published_at, e.meta->%s AS done, upper(COALESCE(to_jsonb(d)->>'publish_facebook', '')) AS facebook,
                          upper(COALESCE(to_jsonb(d)->>'publish_threads', '')) AS threads
                   FROM studio_stats_cuts c JOIN k_episodes e ON e.id = c.episode_id JOIN studio_directions d ON d.id = e.direction_id AND d.workspace_id = c.workspace_id
                   WHERE c.workspace_id = %s AND c.privacy = 'public' AND upper(COALESCE(to_jsonb(d)->>%s, '')) = 'TRUE'
                     AND e.created_at >= (%s::date::timestamp AT TIME ZONE 'Europe/Sofia') AND e.created_at > now() - make_interval(days => %s)
                   ORDER BY c.published_at NULLS LAST, c.item""", (NESTED, ws, FLAG, SINCE, KEEP_DAYS))
    out = []
    for r in rows:
        name = re.sub(r'[^A-Za-z0-9_-]', '', str(r['item'] or '').split(':')[-1])[:40]
        was = (r['done'] or {}).get(name) or {}
        for p in NAMES:
            x = was.get(p) or {}
            if name and r[p] == 'TRUE' and not x.get('id') and int(x.get('tries') or 0) < TRIES:
                out.append({'eid': r['eid'], 'name': name, 'platform': p, 'title': r['title'], 'tries': int(x.get('tries') or 0)})
    return out


def _busy(platform: str) -> bool:
    """На этой площадке шортс вышел меньше двух часов назад — следующий подождёт."""
    r = db.q1("""SELECT max(x.value->%s->>'at') AS at FROM k_episodes e, jsonb_each(CASE WHEN jsonb_typeof(e.meta->%s) = 'object' THEN e.meta->%s ELSE '{}'::jsonb END) x
                 WHERE e.updated_at > now() - interval '4 days' AND x.value->%s->>'id' IS NOT NULL""", (platform, NESTED, NESTED, platform))
    return bool(r and r['at'] and db.q1('SELECT %s::timestamptz > now() - make_interval(mins => %s) AS b', (r['at'], GAP_MIN))['b'])


def text(eid: str, name: str, ws: str = config.WORKSPACE) -> dict:
    """Заголовок и подпись шортса со страницы выпуска — без ссылок."""
    from . import pubtexts, telegram
    t = pubtexts.for_telegram_short(telegram._ep(eid), name, ws)
    clean = lambda s: re.sub(r'\n{3,}', '\n\n', re.sub(r'[ \t]*https?://\S+', '', re.sub(r'(?i)\s*#shorts\b', '', str(s or '')))).strip()  # noqa: E731
    title, body, tags = clean(t['title'])[:200], clean(t['text']), clean(t['tags'])
    return {'title': title, 'facebook': '\n\n'.join(x for x in (title, body, tags) if x)[:2000], 'threads': (title + ('\n\n' + body if body else ''))[:480].strip()}


def _facebook(eid: str, path: str, t: dict, did: str, ws: str) -> dict:
    from . import meta, vault
    fb = meta.conn('facebook', did, ws)
    page = next((p for p in fb.get('pages') or [] if p['id'] == fb.get('page_id')), None)
    if not page:
        raise meta.MetaError('Facebook не подключён — Студия → Подключения')
    vid = meta._fb_chunked(page['id'], vault.unseal(page['enc']) or '', path, t['title'], t['facebook'])
    return {'id': vid, 'url': f"https://www.facebook.com/{page['id']}/videos/{vid}"}


def _threads(eid: str, name: str, t: dict, did: str, ws: str) -> dict:
    """Видео Threads скачивает сам по ссылке медиасервера: заготовка → ждём, пока обработает (до 5 минут) → публикуем."""
    from . import meta, vault
    th = meta.conn('threads', did, ws)
    token = vault.unseal(th.get('enc')) if th.get('enc') else None
    if not token:
        raise meta.MetaError('Threads не подключён — Студия → Подключения')
    if not config.MEDIA_PUBLIC_BASE:
        raise meta.MetaError('нет адреса медиасервера')
    base = meta.THREADS + f"/v1.0/{th['user_id']}"
    c = meta._call('POST', base + '/threads', data={'media_type': 'VIDEO', 'video_url': f'{config.MEDIA_PUBLIC_BASE}/{eid}/out/{name}.mp4', 'text': t['threads'], 'access_token': token,
                                                         **({'topic_tag': t['tag']} if t.get('tag') else {})}, timeout=60)      # tag — тема поста (02.01, «Автоматизация»)
    for n in range(30):
        time.sleep(10)
        st = meta._call('GET', meta.THREADS + f"/v1.0/{c['id']}", {'fields': 'status,error_message', 'access_token': token})
        if st.get('status') == 'FINISHED':
            break
        if st.get('status') in ('ERROR', 'EXPIRED'):
            raise meta.MetaError('Threads не принял видео: ' + meta.clean(str(st.get('error_message') or st.get('status')))[:200])
    else:
        raise meta.MetaError('Threads не обработал видео за 5 минут')
    pid = str(meta._call('POST', base + '/threads_publish', data={'creation_id': c['id'], 'access_token': token})['id'])
    url = ''
    try:
        url = meta._call('GET', meta.THREADS + f'/v1.0/{pid}', {'fields': 'permalink', 'access_token': token}).get('permalink') or ''
    except meta.MetaError:
        pass
    return {'id': pid, 'url': url}


def _mark(eid: str, name: str, platform: str, patch: dict) -> None:
    from . import telegram
    was = ((db.q1('SELECT meta->%s AS m FROM k_episodes WHERE id = %s', (NESTED, eid)) or {}).get('m') or {}).get(name) or {}
    telegram._save(eid, {name: {**was, platform: {**(was.get(platform) or {}), **patch}}}, nested=NESTED)


def send(x: dict, ws: str = config.WORKSPACE) -> dict:
    """Один шортс на одну площадку. Попытку записываем до отправки: Студию перезапустили посреди загрузки — вечного круга не будет."""
    from . import meta, telegram
    eid, name, p = x['eid'], x['name'], x['platform']
    n = x.get('tries', 0) + 1
    _mark(eid, name, p, {'tries': n, 'try_at': telegram._now()})
    try:
        path = telegram._out(eid, name + '.mp4')
        if not path:
            raise LookupError('файла шортса нет на сервере')
        did, t = telegram._ep(eid).get('direction_id'), text(eid, name, ws)
        r = _facebook(eid, path, t, did, ws) if p == 'facebook' else _threads(eid, name, t, did, ws)
    except Exception as e:  # noqa: BLE001 — одна площадка не мешает другой; что случилось — в журнале и, на третий раз, в сообщении
        err = re.sub(r'\s+', ' ', meta.clean(str(e)))[:200]
        log.warning('шортс %s/%s на %s не вышел (%d из %d): %s', eid, name, p, n, TRIES, err)
        _mark(eid, name, p, {'error': err})
        if n >= TRIES:
            db.notify(f'⚠️ Шортс «{str(x.get("title") or name)[:80]}» на {NAMES[p]} не вышел: {err}. Больше не пробую, остальное не задето.', 'shorts')
        return {'ok': False, 'error': err}
    _mark(eid, name, p, {**r, 'at': telegram._now(), 'error': ''})
    db.audit('studio', 'short_out', {'id': eid, 'short': name, 'platform': p, 'url': r['url']}, ws)
    db.notify(f'📲 Шортс «{str(x.get("title") or name)[:80]}» вышел и на {NAMES[p]}' + (f': {r["url"]}' if r['url'] else ''), 'shorts')
    return {'ok': True, **r}


def tick(ws: str = config.WORKSPACE, now: bool = False) -> int:
    """Один проход (из очереди Facebook / Threads, раз в пять минут): не больше одного шортса на площадку."""
    if not now and time.time() - _last[0] < EVERY_S:
        return 0
    _last[0] = time.time()
    todo = due(ws)
    if not todo or (not now and _night()):
        return 0
    n = 0
    for p in NAMES:
        x = next((x for x in todo if x['platform'] == p), None)
        if x and not _busy(p):
            n += 1 if send(x, ws)['ok'] else 0
    return n
