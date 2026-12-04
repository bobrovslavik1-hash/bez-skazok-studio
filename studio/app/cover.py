"""Обложка выпуска для YouTube: фото из источников выпуска, две строки крупного текста и плашка канала с датой.

Текст (две строки, цитата сверху) и фото выбирает Claude вместе с текстами публикации — часть cover в pubtexts.
Нет такой части (тексты писались до обложки) — строки берём из названий сюжетов, фото — первые снимки из вставок.
Рисует сервер монтажа (POST /cover → out/cover.jpg, 1280×720): HTML-страница, шрифт Fira Sans Extra Condensed,
фото кадрируются по лицу (детектор YuNet), без лица — по самому «интересному» месту снимка.

На YouTube обложку ставит процесс n8n «Студия · 🖼 Обложка на YouTube» (вход в YouTube живёт в n8n):
сам — когда К6 загрузил выпуск (К6 в конце зовёт /internal/meta/publish, Студия заодно ставит обложку),
и по кнопке «Поставить на YouTube» на странице выпуска. Переключатель у направления — fx_cover («Обложка выпуска»):
выключен — обложку не рисуем и не ставим, YouTube берёт свой кадр, как раньше.
"""
import datetime as dt
import json
import logging
import os
import re
import threading
import time
from zoneinfo import ZoneInfo

import httpx

from . import config, db

log = logging.getLogger('studio.cover')

WEBHOOK = '/webhook/studio-cover'
SKIP_HEADS = ('заход', 'вступление', 'итог', 'итоги')
PHOTO_KINDS = ('source_media', 'screenshot')   # снимки из источников; скриншоты статей — только если фото нет
MONTHS = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря']
_lock = threading.Lock()


class CoverError(Exception):
    """Понятная причина, почему обложка не вышла."""


def _ep(eid: str) -> dict:
    r = db.q1('SELECT id, direction_id, created_at, status, script, meta, youtube_id FROM k_episodes WHERE id = %s', (eid,))
    if not r:
        raise LookupError('Нет такого выпуска')
    return r


def _script(r: dict) -> dict:
    s = r.get('script') if isinstance(r.get('script'), dict) else None
    sid = (r.get('meta') or {}).get('script_id')
    if not s and sid:
        x = db.q1('SELECT script FROM k_episodes WHERE id = %s', (sid,))
        s = x['script'] if x and isinstance(x.get('script'), dict) else None
    return s or {}


def _dir(r: dict, ws: str) -> dict:
    return db.q1('SELECT * FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, r.get('direction_id'))) or {}


def enabled(r: dict, ws: str = config.WORKSPACE) -> bool:
    d = _dir(r, ws)
    return str(d.get('fx_cover') if d.get('fx_cover') is not None else 'TRUE').upper() == 'TRUE'


def _in_media(p: str) -> bool:
    root = os.path.realpath(config.MEDIA_DIR)
    rp = os.path.realpath(str(p or ''))
    return rp.startswith(root + os.sep) and os.path.isfile(rp)


def candidates(r: dict) -> list:
    """Снимки выпуска, из которых можно собрать обложку: фото и видео из источников (сначала), потом скриншоты статей.
    О каждом: номер вставки, источник, фраза, к которой он стоит, и сюжет."""
    meta = r.get('meta') or {}
    sid = meta.get('script_id') or r['id']
    if not db.table_exists('k_inserts'):
        return []
    rows = db.q("SELECT marker, kind, path, note FROM k_inserts WHERE episode_id = %s AND status = 'ok' AND kind = ANY(%s) AND path IS NOT NULL",
                (sid, list(PHOTO_KINDS)))
    script = _script(r)
    plan = {str(i.get('marker')): i for i in (script.get('inserts') or []) if isinstance(i, dict)}
    segs = [s for s in (script.get('segments') or []) if isinstance(s, dict)]
    out = []
    for x in rows:
        if not _in_media(x['path']):
            continue
        m = str(x['marker'])
        it = plan.get(m, {})
        seg = next((s for s in segs if f'[{m}]' in str(s.get('text') or '')), {})
        # фраза сценария, к которой стоит снимок: по ней видно, о ком он (Claude самих фото не видит)
        said = next((re.sub(r'\s*\[\d+\]', '', p).strip() for p in re.split(r'(?<=[.!?…])\s+', str(seg.get('text') or '')) if f'[{m}]' in p), '')
        out.append({'marker': m, 'kind': x['kind'], 'path': x['path'], 'story': str(seg.get('heading') or ''),
                    'source': str(it.get('source_name') or it.get('source') or ''), 'about': str(it.get('anchor') or it.get('query') or '')[:90],
                    'said': said[:200], 'telegram': 'telesco.pe' in str(x.get('note') or '') or 't.me/' in str(it.get('source_url') or '')})
    order = {m: i for i, m in enumerate(plan)}
    out.sort(key=lambda c: (PHOTO_KINDS.index(c['kind']), order.get(c['marker'], 999)))
    return out


def _date(r: dict) -> str:
    t = r.get('created_at') or dt.datetime.now(dt.timezone.utc)
    if isinstance(t, str):
        t = dt.datetime.fromisoformat(t)
    t = t.astimezone(ZoneInfo('Europe/Sofia'))
    return f'{t.day} {MONTHS[t.month - 1]}'


def _label(d: dict) -> str:
    return re.split(r'\s+[—–-]\s+', str(d.get('name') or 'Без сказок'))[0].strip()[:24]


def _plan(r: dict, shift: int = 0) -> dict:
    """Что будет на обложке: строки и цитата — от Claude (pub.cover), иначе из названий сюжетов; фото — выбранные Claude,
    иначе по сюжетам строк; shift — «Другие фото»: берём следующие по списку снимки."""
    meta = r.get('meta') or {}
    pub = meta.get('pub') if isinstance(meta.get('pub'), dict) else {}
    cv = pub.get('cover') if isinstance(pub.get('cover'), dict) else {}
    script = _script(r)
    heads = [str(c.get('heading') or '').strip() for c in (script.get('chapters') or []) if isinstance(c, dict)]
    heads = [h for h in heads if h and h.lower() not in SKIP_HEADS]
    lines = [str(x).strip() for x in (cv.get('lines') or []) if str(x or '').strip()][:2] or heads[:2]
    cands = candidates(r)
    by_m = {c['marker']: c for c in cands}
    chosen = [by_m[str(m)] for m in (cv.get('photos') or []) if str(m) in by_m][:2]
    if not chosen:  # Claude фото не выбирал — по сюжетам строк, потом что есть
        for ln in lines:
            w = set(re.findall(r'\w{4,}', ln.lower()))
            hit = next((c for c in cands if c not in chosen and w & set(re.findall(r'\w{4,}', (c['story'] + ' ' + c['about']).lower()))), None)
            if hit:
                chosen.append(hit)
        for c in cands:
            if len(chosen) >= 2:
                break
            if c not in chosen and c['kind'] == 'source_media':
                chosen.append(c)
    if shift and cands:
        pool = [c for c in cands if c['kind'] == 'source_media'] or cands
        start = (shift * 2) % len(pool)
        chosen = (pool[start:] + pool[:start])[:2]
    # все снимки выпуска для «Обложка: лучшие фото» (fx_cover_pick): сначала из сюжетов строк обложки, потом остальные по порядку
    words = set(re.findall(r'\w{4,}', ' '.join(lines).lower()))
    pool = sorted(cands, key=lambda c: (0 if words & set(re.findall(r'\w{4,}', (c['story'] + ' ' + c['about']).lower())) else 1,
                                        PHOTO_KINDS.index(c['kind'])))
    return {'lines': lines, 'quote': str(cv.get('quote') or '').strip(), 'photos': chosen, 'pool': pool}


def render(eid: str, ws: str = config.WORKSPACE, actor: str = 'auto', shift: int | None = None, b64: bool = False) -> dict:
    """Нарисовать обложку (сервер монтажа). shift=None — как в прошлый раз (или 0); число — «Другие фото»."""
    with _lock:
        r = _ep(eid)
        meta = r.get('meta') or {}
        if not meta.get('final_url'):
            raise CoverError('Обложка рисуется после монтажа')
        old = meta.get('cover') if isinstance(meta.get('cover'), dict) else {}
        sh = int(old.get('shift') or 0) if shift is None else int(shift)
        p = _plan(r, sh)
        if not p['lines']:
            raise CoverError('Нет текста для обложки — напиши строки на странице выпуска')
        d = _dir(r, ws)
        body = {'episode_id': eid, 'photos': [c['path'] for c in p['photos']], 'lines': p['lines'], 'quote': p['quote'],
                'label': _label(d), 'date': _date(r), 'brand': {'accent_color': d.get('accent_color') or '#E53935'}, 'b64': b64}
        # 04.12 «Обложка: лучшие фото»: Claude выбирает фото вслепую (видит только подписи) — 04.12 взял картинку-текст и флаг.
        # Сервер монтажа смотрит на сами снимки: картинки-текст и флаги меняет на живые фото, одно — с лицом. «Другие фото» — как раньше
        pick = str(d.get('fx_cover_pick') if d.get('fx_cover_pick') is not None else 'FALSE').upper() == 'TRUE'
        if pick and not sh:
            body['pool'] = [c['path'] for c in p['pool']]
        try:
            resp = httpx.post(config.WORKER_URL + '/cover', json=body, headers={'X-Worker-Key': config.WORKER_KEY}, timeout=120)
            res = resp.json() if resp.status_code == 200 else {}
        except (httpx.HTTPError, ValueError) as e:
            raise CoverError(f'сервер монтажа не ответил: {e.__class__.__name__}')
        if resp.status_code != 200 or not res.get('path'):
            raise CoverError(f'сервер монтажа не нарисовал обложку ({resp.status_code})')
        by_path = {c['path']: c['marker'] for c in p['pool']}
        used = [by_path[x] for x in (res.get('used') or []) if x in by_path] if body.get('pool') else []
        cov = {'at': dt.datetime.now(dt.timezone.utc).isoformat(), 'by': actor, 'shift': sh, 'lines': p['lines'], 'quote': p['quote'],
               'photos': used or [c['marker'] for c in p['photos']], 'bytes': res.get('bytes'), 'yt': old.get('yt') or {},
               'picked': bool(used)}
        db.x("UPDATE k_episodes SET meta = COALESCE(meta, '{}'::jsonb) || jsonb_build_object('cover', %s::jsonb), updated_at = now() WHERE id = %s",
             (json.dumps(cov, ensure_ascii=False), eid))
        db.audit(actor, 'cover_render', {'id': eid, 'photos': cov['photos'], 'shift': sh}, ws)
        if b64:
            cov['b64'] = res.get('b64') or ''
        return cov


def to_youtube(eid: str, ws: str = config.WORKSPACE, actor: str = 'auto') -> dict:
    """Поставить обложку выпуску на YouTube (thumbnails.set через n8n). Нужен канал, подтверждённый по телефону."""
    r = _ep(eid)
    meta = r.get('meta') or {}
    vid = r.get('youtube_id') or meta.get('yt_main') or ''
    cov = meta.get('cover') if isinstance(meta.get('cover'), dict) else {}
    if not vid:
        raise CoverError('Выпуска ещё нет на YouTube')
    if not cov.get('at'):
        raise CoverError('Обложки ещё нет — сначала «Пересобрать обложку»')
    url = config.N8N_API_URL.rsplit('/api/', 1)[0] + WEBHOOK
    try:
        resp = httpx.post(url, headers={'X-Worker-Key': config.WORKER_KEY}, json={'episode_id': eid, 'youtube_id': vid}, timeout=90)
        res = resp.json() if resp.status_code == 200 else {}
    except (httpx.HTTPError, ValueError) as e:
        res, resp = {'ok': False, 'error': f'n8n не ответил: {e.__class__.__name__}'}, None
    if resp is not None and resp.status_code == 404:
        res = {'ok': False, 'error': 'В n8n нет включённого процесса «Студия · 🖼 Обложка на YouTube»'}
    elif resp is not None and resp.status_code != 200:
        res = {'ok': False, 'error': f'n8n ответил {resp.status_code}'}
    if isinstance(res, list):
        res = res[0] if res else {}
    yt = {'at': dt.datetime.now(dt.timezone.utc).isoformat(), 'ok': bool(res.get('ok')), 'video': vid, 'cover_at': cov.get('at'),
          'error': str(res.get('error') or '')[:300]}
    db.x("UPDATE k_episodes SET meta = jsonb_set(COALESCE(meta, '{}'::jsonb), '{cover,yt}', %s::jsonb, true) WHERE id = %s",
         (json.dumps(yt, ensure_ascii=False), eid))
    db.audit(actor, 'cover_youtube', {'id': eid, 'ok': yt['ok'], 'error': yt['error'][:120]}, ws)
    return yt


def _ts(v):
    try:
        t = dt.datetime.fromisoformat(str(v).replace('Z', '+00:00'))
        return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None


def _when(meta: dict, status: str):
    """Когда выпуск последний раз переходил в status (по meta.timeline)."""
    for t in reversed(meta.get('timeline') or []):
        if isinstance(t, dict) and t.get('s') == status:
            return _ts(t.get('at'))
    return None


def after_youtube(eid: str, ws: str = config.WORKSPACE) -> None:
    """К6 загрузил выпуск — ставим обложку (в фоне, ошибки только в журнал: публикацию это не задерживает)."""
    def run():
        try:
            r = _ep(eid)
            meta = r.get('meta') or {}
            if not enabled(r, ws) or not (r.get('youtube_id') or meta.get('yt_main')):
                return
            cov = meta.get('cover') if isinstance(meta.get('cover'), dict) else {}
            if not cov.get('at'):
                render(eid, ws)
                cov = (_ep(eid).get('meta') or {}).get('cover') or {}
            else:
                req = _when(meta, 'publish_requested')
                if req and _ts(cov['at']) and _ts(cov['at']) > req:
                    return   # обложку перерисовали уже после публикации — на видео её ставит человек кнопкой
            yt = cov.get('yt') or {}
            if yt.get('ok') and yt.get('video') == (r.get('youtube_id') or meta.get('yt_main')) and yt.get('cover_at') == cov.get('at'):
                return   # эта же обложка этому видео уже стоит
            res = to_youtube(eid, ws)
            if not res['ok']:
                db.notify(f'🖼 Обложка на YouTube не встала: {res["error"] or "без ответа"}. Студия → выпуск → «Поставить на YouTube».', 'cover', ws)
        except Exception as e:  # обложка не должна ронять публикацию
            log.warning('обложка %s: %s', eid, e)
    threading.Thread(target=run, name='cover-yt', daemon=True).start()


def view(r: dict, ws: str = config.WORKSPACE) -> dict:
    """Для страницы выпуска: когда нарисована, что на ней, стоит ли на YouTube, из каких снимков можно выбрать."""
    meta = r.get('meta') or {}
    cov = meta.get('cover') if isinstance(meta.get('cover'), dict) else {}
    return {'enabled': enabled(r, ws), 'at': cov.get('at') or '', 'photos': cov.get('photos') or [], 'error': cov.get('error') or '',
            'yt': cov.get('yt') or {}, 'candidates': len(candidates(r)) if meta.get('final_url') else 0}


def loop() -> None:
    """Готовы монтаж и тексты, а обложки нет — рисуем сами (до 2 попыток; только выпуски, ждущие решения)."""
    time.sleep(70)
    while True:
        try:
            if db.table_exists('k_episodes'):
                rows = db.q("SELECT id, meta FROM k_episodes WHERE meta ? 'final_url' AND meta ? 'pub' AND NOT (meta ? 'cover') "
                            "AND status = 'preview_ready' AND COALESCE((meta->>'cover_tries')::int, 0) < 2 ORDER BY updated_at DESC LIMIT 3")
                for x in rows:
                    n = int((x.get('meta') or {}).get('cover_tries') or 0) + 1
                    db.x("UPDATE k_episodes SET meta = meta || jsonb_build_object('cover_tries', %s::int) WHERE id = %s", (n, x['id']))
                    r = _ep(x['id'])
                    if not enabled(r):
                        continue
                    try:
                        render(x['id'])
                    except (CoverError, LookupError) as e:
                        log.warning('обложка %s: %s', x['id'], e)
                        if n >= 2:
                            db.notify(f'🖼 Обложка для {x["id"]} не получилась: {str(e)[:200]}. Студия → выпуск → «Пересобрать обложку».', 'cover')
        except Exception as e:
            log.warning('обложки: %s', e)
        time.sleep(60)
