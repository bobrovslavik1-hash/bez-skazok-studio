"""Данные для разделов Студии и для MCP: обзор, выпуски, источники, отчёт для диагностики."""
import datetime as dt
import logging
import os
import re
import shutil

import httpx
from psycopg.types.json import Jsonb

from . import config, costs, db, hostwatch, logs, montage, n8n
from .flow import runs as flow   # процесс ведёт n8n или Студия — решает движок (23.12, задача 80)

log = logging.getLogger('studio.services')

STATUS = {
    'script_ready': 'Сценарий готов', 'inserts_ready': 'Ждёт запись', 'superseded': 'Заменён новым', 'used': 'Записан',
    'recording': 'Обработка записи', 'rendering': 'Монтаж', 'preview_ready': 'Готов, ждёт решения', 'partial': 'Готов частично',
    'publishing': 'Публикуется', 'published': 'Опубликован', 'redo': 'Пересборка', 'cancelled': 'Отменён', 'error': 'Ошибка',
    'publish_requested': 'Отправлен на публикацию',
}
# Что можно сделать с выпуском из Студии — те же действия, что кнопки бота под превью (К2).
# Публикацию Студия только заказывает (publish_requested), запускает К6 процесс «Студия · Публикация из Студии» раз в минуту.
ACTIONS = {
    'publish': ('preview_ready', 'partial'),
    'redo': ('preview_ready', 'partial', 'error', 'cancelled'),
    'cancel': ('preview_ready', 'partial', 'error', 'script_ready', 'inserts_ready'),
}
SCRIPT_MODES = ('sources', 'topic')
HIDDEN = "coalesce(e.mode, '') <> 'base'"      # 26.12: «основа» короткого без длинного (quickshort.py) — рабочая строка, людям её не показываем


def _iso(v):
    return v.isoformat() if hasattr(v, 'isoformat') else v


def _k_ready() -> bool:
    return db.table_exists('k_episodes')


def server_status() -> dict:
    s = {'n8n': n8n.ping() if n8n.enabled() else None, 'n8n_key': n8n.enabled()}
    try:
        du = shutil.disk_usage(config.MEDIA_DIR)
        s['disk_free_gb'] = round(du.free / 1073741824, 1)
        s['disk_total_gb'] = round(du.total / 1073741824, 1)
    except OSError:
        s['disk_free_gb'] = None
    try:
        r = httpx.get(config.WORKER_URL + '/health', headers={'X-Worker-Key': config.WORKER_KEY}, timeout=4)
        h = r.json()
        s['worker'] = True
        s['worker_jobs'] = h.get('jobs_running', 0)
        s['worker_features'] = h.get('features') or []  # по ним видно, какая версия сервера монтажа работает
        s['google_key'] = h.get('google_key')
    except (httpx.HTTPError, ValueError):
        s['worker'] = False
    if _k_ready():
        b = db.q1("SELECT count(*)::int AS n FROM k_episodes WHERE status IN ('recording', 'rendering') AND updated_at > now() - interval '2 hours'")
        s['montage_busy'] = bool(b and b['n']) or bool(s.get('worker_jobs'))
    try:
        s['host'] = hostwatch.summary()
    except Exception as e:  # сторож не должен ронять обзор
        log.warning('сторож сервера: %s', e)
    return s


def _episode_row(r: dict, cost_map: dict, ins_map: dict) -> dict:
    sid = r.get('script_id')
    ins = ins_map.get(sid or r['id']) or {}
    out = {
        'id': r['id'], 'kind': 'script' if r['mode'] in SCRIPT_MODES else 'recording', 'mode': r['mode'],
        'direction': r['direction_id'], 'title': r.get('title') or r.get('topic') or r['id'], 'topic': r.get('topic'),
        'status': r['status'], 'status_label': STATUS.get(r['status'], r['status']), 'minutes': r.get('minutes'),
        'script_id': sid, 'preview_url': r.get('preview_url'), 'youtube_id': r.get('youtube_id'),
        'created_at': _iso(r['created_at']), 'updated_at': _iso(r['updated_at']),
        'inserts_ok': ins.get('ok'), 'inserts_total': ins.get('total'),
        'cost_usd': round(cost_map.get(r['id'], 0) + (cost_map.get(sid, 0) if sid else 0), 3),
    }
    if r.get('youtube_id'):
        out['youtube_url'] = 'https://youtu.be/' + r['youtube_id']
    return out


def _dir_names() -> dict:
    return {r['id']: r['name'] for r in db.q('SELECT id, name FROM studio_directions WHERE workspace_id = %s', (config.WORKSPACE,))} \
        if db.table_exists('studio_directions') else {}


def dir_formats(ws: str = config.WORKSPACE) -> dict:
    """Формат направления: 'vertical' — короткие 9:16, остальное — длинные горизонтальные. По нему Студия ставит метку «К» или «Д» (22.12)."""
    if not db.table_exists('studio_directions'):
        return {}
    return {r['id']: 'vertical' if r['format'] == 'vertical' else 'horizontal'
            for r in db.q("SELECT id, to_jsonb(d)->>'format' AS format FROM studio_directions d WHERE workspace_id = %s", (ws,))}


def is_vertical(eid: str, ws: str = config.WORKSPACE) -> bool:
    """Выпуск вертикального направления (короткие новости) — у него свой монтаж, свои тексты и своя публикация (КН4)."""
    r = db.q1("SELECT to_jsonb(d)->>'format' AS f FROM k_episodes e JOIN studio_directions d ON d.workspace_id = %s AND d.id = e.direction_id WHERE e.id = %s", (ws, eid))
    return bool(r) and r['f'] == 'vertical'


def _dir_colors() -> dict:
    """Акцентный цвет направления — метка выпуска в Студии, как цветная изолента на пульте."""
    return {r['id']: r['accent_color'] for r in db.q('SELECT id, accent_color FROM studio_directions WHERE workspace_id = %s', (config.WORKSPACE,))} \
        if db.table_exists('studio_directions') else {}


def episodes(limit: int = 30, kind: str | None = None, direction: str | None = None) -> list:
    if not _k_ready():
        return []
    cond, args = [HIDDEN], []
    if kind == 'script':
        cond.append("e.mode IN ('sources', 'topic')")
    elif kind == 'recording':
        cond.append("e.mode NOT IN ('sources', 'topic')")
    if direction:
        cond.append('e.direction_id = %s')
        args.append(direction)
    where = 'WHERE ' + ' AND '.join(cond)
    rows = db.q(f"""SELECT e.id, e.direction_id, e.mode, e.minutes, e.topic, e.status, e.preview_url, e.youtube_id, e.created_at, e.updated_at,
            e.meta->>'script_id' AS script_id, e.meta->>'publish_at' AS publish_at,
            coalesce(e.script->>'yt_title', e.script->>'title', s.script->>'yt_title', s.script->>'title') AS title
        FROM k_episodes e LEFT JOIN k_episodes s ON s.id = e.meta->>'script_id'
        {where} ORDER BY e.created_at DESC LIMIT %s""", (*args, max(1, min(int(limit), 200))))
    ids = {r['id'] for r in rows} | {r['script_id'] for r in rows if r.get('script_id')}
    cost_map = costs.episode_costs(list(ids))
    ins = db.q("SELECT episode_id, count(*)::int AS total, count(*) FILTER (WHERE status = 'ok')::int AS ok FROM k_inserts "
               "WHERE episode_id = ANY(%s) GROUP BY 1", (list(ids),)) if ids and db.table_exists('k_inserts') else []
    ins_map = {r['episode_id']: r for r in ins}
    names, colors, fmts = _dir_names(), _dir_colors(), dir_formats()
    return [dict(_episode_row(r, cost_map, ins_map), direction_name=names.get(r['direction_id']) or r['direction_id'] or '',
                 direction_color=colors.get(r['direction_id']) or '', format=fmts.get(r['direction_id']) or 'horizontal', publish_at=r.get('publish_at')) for r in rows]


def episode_directions() -> list:
    """Направления для фильтра на странице «Выпуски»: название и сколько выпусков и сценариев."""
    if not _k_ready():
        return []
    names, colors = _dir_names(), _dir_colors()
    cnt = {r['d']: r['n'] for r in db.q(f'SELECT e.direction_id AS d, count(*)::int AS n FROM k_episodes e WHERE {HIDDEN} GROUP BY 1')}
    ids = list(names) + [d for d in cnt if d not in names and d]
    fmts = dir_formats()
    return [{'id': d, 'name': names.get(d) or d, 'n': cnt.get(d, 0), 'color': colors.get(d) or '', 'format': fmts.get(d) or 'horizontal'} for d in ids if cnt.get(d)]


# ---------- счётчики для меню: где ждут тебя ----------
STAGES = (  # конвейер по станциям — как доска «По этапам» и «Линия» на «Обзоре»
    ('script', 'Сценарий', ('script_ready', 'inserts_ready')),
    ('montage', 'Монтаж', ('recording', 'rendering', 'redo')),
    ('review', 'Проверка', ('preview_ready', 'partial')),
    ('publish', 'Публикация', ('publish_requested', 'publishing')),
    ('aired', 'В эфире', ('published',)),
)
_ERR_CACHE = {'at': 0.0, 'n': 0, 'note': ''}


def _errors_unacked() -> tuple:
    import time
    if time.time() - _ERR_CACHE['at'] < 60:
        return _ERR_CACHE['n'], _ERR_CACHE['note']
    try:
        n, note = sum(1 for e in recent_errors(24) if not e.get('ack')), ''
    except Exception as e:  # n8n недоступен — меню всё равно рисуем
        n, note = 0, str(e)[:120]
    _ERR_CACHE.update(at=time.time(), n=n, note=note)
    return n, note


def nav_counts() -> dict:
    """Сколько выпусков на каждой станции конвейера (за 3 недели; «В эфире» — за неделю) и сколько ошибок не разобрано."""
    out = {k: 0 for k, _, _ in STAGES}
    last = {}
    if _k_ready():
        rows = db.q("SELECT status, count(*)::int AS n, max(updated_at) AS last FROM k_episodes "
                    "WHERE updated_at > now() - interval '21 days' OR status NOT IN ('published', 'superseded', 'cancelled', 'used', 'error') "
                    "GROUP BY status")
        aired = db.q1("SELECT count(*)::int AS n FROM k_episodes WHERE status = 'published' AND updated_at > now() - interval '7 days'")
        for k, _, sts in STAGES:
            out[k] = sum(r['n'] for r in rows if r['status'] in sts) if k != 'aired' else (aired or {}).get('n', 0)
            ts = [r['last'] for r in rows if r['status'] in sts and r.get('last')]
            last[k] = _iso(max(ts)) if ts else None
        out['error_eps'] = sum(r['n'] for r in rows if r['status'] == 'error')
        sch = db.q1("SELECT count(*)::int AS n FROM k_episodes WHERE meta ? 'publish_at'")
        out['scheduled'] = (sch or {}).get('n', 0)
    n, note = _errors_unacked()
    out['errors'] = n
    out['errors_note'] = note
    out['stages'] = [{'id': k, 'label': t, 'n': out[k], 'last': last.get(k)} for k, t, _ in STAGES]
    return out


# ---------- цифры у пунктов меню: только новое ----------
# «Выпуски» и «Суфлёр» показывают, сколько появилось нового с тех пор, как человек открыл раздел (или сам выпуск).
# Открыл — цифра пропала. Помним по логину номера выпусков, которые он уже видел на этой станции (с телефона и с ноутбука — одно и то же).
# «Линия» на «Обзоре» и кот по-прежнему считают всё, что ждёт на станции.
NAV_SEEN_KEY = 'nav_seen:'
NAV_SEEN_STAGES = {k: sts for k, _, sts in STAGES if k in ('review', 'script')}
NAV_SEEN_STAGES['review_short'] = NAV_SEEN_STAGES['review']     # 25.12: короткие на проверке — своя цифра у «Коротких новостей»
NAV_SEEN_STAGES['review_avto'] = NAV_SEEN_STAGES['review']      # 02.01: ролики с телефона — у «Автоматизации»


def _stage_ids(stage: str) -> list:
    if not _k_ready() or stage not in NAV_SEEN_STAGES:
        return []
    rows = db.q('SELECT id, direction_id, mode FROM k_episodes WHERE status = ANY(%s) ORDER BY updated_at DESC LIMIT 300', (list(NAV_SEEN_STAGES[stage]),))
    if stage != 'script':      # превью: длинные — в «Длинных новостях», короткие — в «Коротких», ролики с телефона — в «Автоматизации»; суфлёр общий
        fmts = dir_formats()
        rows = [r for r in rows if stage == ('review_avto' if r['mode'] == 'arec' else 'review_short' if fmts.get(r['direction_id']) == 'vertical' else 'review')]
    return [r['id'] for r in rows]


def nav_new(login: str) -> dict:
    """Сколько выпусков на проверке и сценариев на запись этот человек ещё не видел."""
    out = {k + '_new': 0 for k in NAV_SEEN_STAGES}
    try:
        seen = db.get_setting(NAV_SEEN_KEY + str(login), {}) or {}
        for k in NAV_SEEN_STAGES:
            have = set(seen.get(k) or [])
            out[k + '_new'] = sum(1 for i in _stage_ids(k) if i not in have)
    except Exception as e:  # без памяти «видел» — цифры как раньше: всё, что ждёт
        log.warning('nav_new: %s', e)
        c = nav_counts()
        out = {k + '_new': c.get(k, 0) for k in NAV_SEEN_STAGES}
    return out


def nav_seen(login: str, stage: str, eid: str | None = None) -> dict:
    """Человек открыл раздел (eid пустой — видел всё на станции) или один выпуск (eid — только его)."""
    if stage not in NAV_SEEN_STAGES:
        raise ValueError('Неизвестный раздел')
    key = NAV_SEEN_KEY + str(login)
    rec = db.get_setting(key, {}) or {}
    now = _stage_ids(stage)
    if eid:
        have = [i for i in (rec.get(stage) or []) if i in now]  # ушедшие со станции не храним
        rec[stage] = have + ([eid] if eid in now and eid not in have else [])
    else:
        rec[stage] = now
    db.set_setting(key, rec)
    return nav_new(login)


# ---------- ошибки конвейера: «разобрано» ----------
# Разобранная ошибка не горит красным в меню и на «Обзоре», но в журнале и в MCP видна (с пометкой ack).
ACK_KEY = 'errors_ack'


def acked() -> set:
    return set((db.get_setting(ACK_KEY, {}) or {}).get('ids') or [])


def ack_errors(ids: list | None, actor: str = 'owner') -> dict:
    """Отметить ошибки разобранными: список номеров запусков или (ids=None) — все за неделю."""
    if ids is None:
        try:
            ids = [e['id'] for e in recent_errors(24 * 7, limit=100)]
        except n8n.N8nError as e:
            raise ValueError('n8n не ответил — попробуй позже: ' + str(e)[:120])
    ids = [str(i)[:40] for i in ids if str(i).strip()][:200]
    if not ids:
        return {'acked': 0}
    rec = db.get_setting(ACK_KEY, {}) or {}
    have = list(rec.get('ids') or [])
    new = [i for i in ids if i not in have]
    db.set_setting(ACK_KEY, {'ids': (have + new)[-500:], 'at': dt.datetime.now(dt.timezone.utc).isoformat(), 'by': actor})
    db.audit(actor, 'errors_ack', {'ids': new[:20], 'n': len(new)})
    _ERR_CACHE['at'] = 0  # счётчик в меню гаснет сразу, а не через минуту
    return {'acked': len(new)}


def episode(eid: str) -> dict | None:
    if not _k_ready():
        return None
    r = db.q1("""SELECT e.*, e.meta->>'script_id' AS script_id,
            coalesce(e.script->>'yt_title', e.script->>'title', s.script->>'yt_title', s.script->>'title') AS title
        FROM k_episodes e LEFT JOIN k_episodes s ON s.id = e.meta->>'script_id' WHERE e.id = %s""", (eid,))
    if not r:
        return None
    sid = r.get('script_id')
    cost_map = costs.episode_costs([x for x in (eid, sid) if x])
    script = r.get('script')
    if not script and sid:
        s = db.q1('SELECT script FROM k_episodes WHERE id = %s', (sid,))
        script = s['script'] if s else None
    inserts = db.q('SELECT marker, kind, status, note, spec FROM k_inserts WHERE episode_id = %s ORDER BY marker', (sid or eid,)) \
        if db.table_exists('k_inserts') else []
    ins_map = {sid or eid: {'total': len(inserts), 'ok': sum(1 for i in inserts if i['status'] == 'ok')}}
    out = _episode_row(r, cost_map, ins_map)
    sc = script if isinstance(script, dict) else {}
    out.update({
        'script': {'title': sc.get('title'), 'yt_title': sc.get('yt_title'), 'chapters': len(sc.get('chapters') or []),
                   'segments': len(sc.get('segments') or []), 'claims': len(sc.get('claims') or []), 'shorts': len(sc.get('shorts') or []),
                   'sources': len(sc.get('source_list') or sc.get('sources') or [])} if sc else None,
        'inserts': [{'marker': i['marker'], 'kind': i['kind'], 'status': i['status'], 'note': (i['note'] or '')[:300],
                     'query': (i.get('spec') or {}).get('query'), 'source': (i.get('spec') or {}).get('source')} for i in inserts],
        'meta': logs.clip(r.get('meta') or {}),
        'costs': db.q('SELECT workflow_name, node, model, input_tokens, output_tokens, usd, at FROM studio_costs WHERE episode_id = ANY(%s) ORDER BY at',
                      ([x for x in (eid, sid) if x],)),
    })
    for c in out['costs']:
        c['usd'] = float(c['usd'])
        c['at'] = _iso(c['at'])
    out['actions'] = allowed_actions(r)
    out['format'] = 'vertical' if is_vertical(eid) else 'horizontal'
    try:   # у короткого своих вставок в фабрике нет (файлы — от длинного, 9:16 делает КН2): «не получились 14 из 14» было бы неправдой
        out['inserts_redo'] = None if out['format'] == 'vertical' else inserts_redo_state(r)
    except Exception as e:  # кнопка переделки не должна ломать карточку выпуска
        log.warning('вставки для переделки %s: %s', eid, e)
        out['inserts_redo'] = None
    out['video'] = _video(r.get('meta') or {}, r.get('preview_url'))
    if out['video']:
        try:
            out['video']['doubts'] = _doubts(r)
        except Exception as e:  # экран сомнительных не должен ломать карточку выпуска
            log.warning('сомнительные вставки %s: %s', eid, e)
            out['video']['doubts'] = None
    out['social_todo'] = _social_todo(r, out['video'])
    try:   # память выпусков (08.12): у сценария — что решил отбор, у записи — паспорт выпуска
        from . import memory
        out['memory'] = memory.for_episode(r, sc)
    except Exception as e:  # память не должна ломать карточку выпуска
        log.warning('память выпусков %s: %s', eid, e)
        out['memory'] = None
    try:
        out['report'] = _report(r, sid, out['video'], out['script'] or {})
    except Exception as e:  # учёт не должен ломать карточку выпуска
        log.warning('учёт выпуска %s: %s', eid, e)
        out['report'] = None
    if r.get('status') in ('published', 'partial'):
        try:   # (10.12, Аналитик шаг 2) «против ровесников»: просмотры в 1/3/6/24 ч против медианы прошлых выпусков того же возраста
            from . import peers
            out['peers'] = peers.vs_peers(eid)
        except Exception as e:  # не должно ломать карточку выпуска
            log.warning('ровесники %s: %s', eid, e)
            out['peers'] = None
    from . import pubtexts  # тексты публикации: страница выпуска
    try:
        out['pub'] = pubtexts.view(eid)
    except Exception as e:  # тексты не должны ломать карточку выпуска
        log.warning('тексты публикации %s: %s', eid, e)
        out['pub'] = None
    return out


def _timeline(meta) -> list:
    out = []
    for t in (meta or {}).get('timeline') or []:
        if isinstance(t, dict) and t.get('s') and t.get('at'):
            out.append({'s': str(t['s']), 'at': str(t['at'])})
    return out


def _report(r: dict, sid: str | None, video: dict | None, sc: dict) -> dict:
    """Как прошёл выпуск: этапы со временем (meta.timeline сценария и записи), сколько длились монтаж, проверка и публикация,
    сколько шортсов готово, какая была подача. Учёт ведёт сама база (триггер studio_k_timeline) — с 28.11."""
    sm = {}
    if sid:
        s = db.q1('SELECT meta FROM k_episodes WHERE id = %s', (sid,))
        sm = (s or {}).get('meta') or {}
    m = r.get('meta') or {}
    tl = _timeline(sm) + _timeline(m)
    first = {}
    for t in tl:
        first.setdefault(t['s'], t['at'])

    def gap(a_keys, b_keys):
        a = next((first[k] for k in a_keys if k in first), None)
        b = next((first[k] for k in b_keys if k in first), None)
        if not a or not b:
            return None
        try:
            sec = (dt.datetime.fromisoformat(b) - dt.datetime.fromisoformat(a)).total_seconds()
        except ValueError:
            return None
        return int(sec) if sec >= 0 else None

    planned = (sc or {}).get('shorts')
    return {
        'steps': [{'status': t['s'], 'label': STATUS.get(t['s'], t['s']), 'at': t['at']} for t in tl][-24:],
        'montage_s': gap(('recording',), ('preview_ready', 'partial')),
        'review_s': gap(('preview_ready', 'partial'), ('publish_requested',)),
        'publish_s': gap(('publish_requested',), ('published',)),
        'total_s': gap(('script_ready', 'recording'), ('published',)),
        'delivery': sm.get('delivery') or m.get('delivery'),
        'shorts_ready': len((video or {}).get('shorts') or []) if video else None,
        'shorts_planned': planned if isinstance(planned, int) else None,
    }


def _social_todo(r: dict, video: dict | None) -> list:
    """Куда этот готовый выпуск ещё можно отправить: Facebook / Threads / Telegram включены в направлении, но там его пока нет."""
    m = r.get('meta') or {}
    if not video or r.get('status') not in ('published', 'partial') or m.get('social_pending') or r.get('mode') == 'vrec':
        return []   # vrec — короткие: их площадки догружает КН4 («Опубликовать» ещё раз), кнопки длинных им не подходят
    from . import meta as meta_mod  # Facebook и Threads публикует Студия (meta.py)
    try:
        t = meta_mod.flag_targets(r['id'])
    except LookupError:
        return []
    done = {'facebook': m.get('fb_video_id'), 'threads': m.get('threads_post_id'), 'telegram': (m.get('tg_post') or {}).get('message_id'),
            'instagram': bool(m.get('ig_reels')) and len(m.get('ig_reels') or {}) >= len(m.get('shorts') or [])}
    return [k for k in t if not done.get(k)]


def allowed_actions(r: dict) -> list:
    script = r.get('mode') in SCRIPT_MODES
    return [a for a, st in ACTIONS.items() if r.get('status') in st and (a == 'cancel' or not script)]


def _doubts(r: dict) -> dict | None:
    """Экран сомнительных вставок (переключатель fx_doubts): какие вставки в ролике посмотреть глазами и почему.
    None — переключатель выключен, карточка показывает «проверь место» по-старому."""
    if not montage.doubts_on(r.get('direction_id')):
        return None
    meta = r.get('meta') or {}
    qc, seen = montage.qc_doubts(meta), montage.doubts_ok(meta)
    items = []
    for it in ((r.get('edl') or {}).get('inserts') or []):
        why = montage.doubt_reasons(it, qc)
        if why:
            mk = str(it.get('marker') or '')
            items.append({'marker': mk, 'at_ms': int(it.get('at_ms') or 0), 'dur_ms': int(it.get('dur_ms') or 6000), 'why': why, 'ok': mk in seen})
    items.sort(key=lambda x: x['at_ms'])
    return {'items': items, 'left': sum(1 for x in items if not x['ok'])}


def _video(meta: dict, preview_url: str | None) -> dict | None:
    """Готовое видео для просмотра в Студии: сам выпуск, шортсы, обложка, места «проверь глазами»."""
    final = meta.get('final_url') or preview_url
    if not final or not str(final).endswith('/final.mp4'):
        return None
    base = final[:-len('final.mp4')]
    st = meta.get('stats') or {}
    names = [s for s in (meta.get('shorts') or []) if isinstance(s, dict) and s.get('name')]
    return {
        'final_url': final, 'thumb_url': base + 'thumb.jpg', 'subs_url': base + 'subs.srt',
        'shorts': [{'name': s['name'], 'title': s.get('title') or s['name'],
                    'url': base + ''.join(ch for ch in str(s['name']) if ch.isalnum() or ch in '-_') + '.mp4'} for s in names],
        'chapters_text': meta.get('chapters_text') or '',
        'cuts': st.get('cuts'), 'cut_ms': st.get('cut_ms'), 'inserts_placed': st.get('inserts_placed'),
        'review': [{'marker': str(x.get('marker')), 'at_ms': x.get('at_ms'), 'conf': x.get('conf')}
                   for x in (st.get('low_conf') or []) if isinstance(x, dict)],
        'missed': [{'marker': str(x.get('marker')), 'why': x.get('why') or ''} for x in (st.get('inserts_missed') or []) if isinstance(x, dict)],
        'credits': meta.get('credits') or [],
        'social': _social(meta),
        'rev': meta.get('montage_rev'),
        'file_check': meta.get('file_check') if isinstance(meta.get('file_check'), dict) else None,
    }


def _social(meta: dict) -> dict:
    """Где ещё опубликовано: Facebook, Threads и Telegram — ссылка или причина, почему нет; pending — ещё публикуется."""
    soc = meta.get('social') or {}
    out = {}
    for k, idk, urlk in (('facebook', 'fb_video_id', 'fb_url'), ('threads', 'threads_post_id', 'threads_url')):
        s = soc.get(k) or {}
        if meta.get(idk):
            out[k] = {'ok': True, 'url': meta.get(urlk) or s.get('url') or ''}
            if k == 'threads' and len(meta.get('threads_chain') or [1]) < int(meta.get('threads_total') or 0):  # цепочка вышла не вся
                out[k] = {'ok': False, 'url': out[k]['url'], 'error': s.get('error') or 'цепочка вышла не вся'}
        elif s:
            out[k] = {'ok': False, 'error': s.get('error') or ''}
    tp, ts = meta.get('tg_post') or {}, soc.get('telegram') or {}
    if tp.get('message_id'):
        out['telegram'] = {'ok': True, 'url': tp.get('url') or ''}
    elif ts:
        out['telegram'] = {'ok': False, 'error': ts.get('error') or ''}
    if meta.get('social_pending'):
        out['pending'] = True
    return out


DELETE_BUSY = ('recording', 'rendering', 'publishing', 'publish_requested', 'redo')


def settle_redo() -> list:
    """Пересборка закончилась, когда та же запись пришла новым выпуском: старый выпуск — «Заменён новым».
    Без этого он навсегда оставался «Пересборкой»: считался занятым, его нельзя было удалить, а стол монтажа ждал 3 часа."""
    if not _k_ready():
        return []
    rows = db.q("UPDATE k_episodes o SET status = 'superseded', updated_at = now() "
                "WHERE o.status = 'redo' AND coalesce(o.meta->>'file_name', '') <> '' AND EXISTS ("
                "SELECT 1 FROM k_episodes n WHERE n.id <> o.id AND n.direction_id = o.direction_id "
                "AND n.meta->>'file_name' = o.meta->>'file_name' AND n.created_at > o.updated_at - interval '1 minute') "
                "RETURNING o.id")
    ids = [r['id'] for r in rows]
    if ids:
        db.audit('studio', 'episode_superseded', {'ids': ids})
    return ids


def _dir_size(p: str) -> int:
    total = 0
    for root, _, files in os.walk(p):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def delete_episode(eid: str, actor: str = 'owner') -> dict:
    """Удалить выпуск или сценарий целиком: запись в базе, вставки и файлы на сервере.

    Остаются: статистика (просмотры, лайки — в архиве статистики, и дальше обновляются), расходы (деньги уже потрачены) и отметка «файл с Диска уже обработан» — иначе монтаж принял бы
    исходник на Google Диске за новый и собрал бы его заново. Сам исходник на Диске не трогаем.
    """
    if not re.fullmatch(r'[A-Za-z0-9_-]{3,80}', eid or ''):
        raise LookupError('Нет такого выпуска')
    if not _k_ready():
        raise LookupError('Выпусков пока нет')
    r = db.q1("SELECT id, mode, status, coalesce(script->>'yt_title', script->>'title', id) AS title FROM k_episodes WHERE id = %s", (eid,))
    if not r:
        raise LookupError('Нет такого выпуска')
    if r['status'] == 'redo' and eid in settle_redo():  # пересборка уже пришла новым выпуском — этот можно удалять
        r['status'] = 'superseded'
    if r['status'] in DELETE_BUSY:
        raise ValueError(f"Выпуск сейчас в работе («{STATUS.get(r['status'], r['status'])}») — удалить можно, когда закончится.")
    folder = os.path.join(config.MEDIA_DIR, eid)  # Студия видит файлы только на чтение — удаляет сервер монтажа
    before = _dir_size(folder) if os.path.isdir(folder) else 0
    try:
        httpx.post(config.WORKER_URL + '/trim', json={'episode_id': eid, 'delete_all': True, 'delete_raw': True},
                   headers={'X-Worker-Key': config.WORKER_KEY}, timeout=120)
    except httpx.HTTPError as e:
        log.warning('удаление файлов %s: %s', eid, e)
    left = _dir_size(folder) if os.path.isdir(folder) else 0
    from . import stats  # статистика выпуска остаётся: перед удалением запоминаем, куда он опубликован (03.12)
    stats.forget_episode(eid)
    if db.table_exists('k_inserts'):
        db.x('DELETE FROM k_inserts WHERE episode_id = %s', (eid,))
    db.x('DELETE FROM k_episodes WHERE id = %s', (eid,))
    freed_mb = round(max(0, before - left) / 1048576)
    db.audit(actor, 'episode_delete', {'id': eid, 'title': r['title'], 'status': r['status'], 'freed_mb': freed_mb, 'left_mb': round(left / 1048576)})
    return {'deleted': eid, 'title': r['title'], 'freed_mb': freed_mb, 'files_left_mb': round(left / 1048576)}


def episode_action(eid: str, action: str, actor: str = 'owner') -> dict:
    """Опубликовать / пересобрать / отменить — из Студии. Статус меняется атомарно: если выпуск уже ушёл дальше, ничего не трогаем."""
    if action not in ACTIONS:
        raise ValueError('Неизвестное действие')
    if not _k_ready():
        raise LookupError('Выпусков пока нет')
    r = db.q1("SELECT id, mode, status, coalesce(script->>'yt_title', script->>'title', id) AS title FROM k_episodes WHERE id = %s", (eid,))
    if not r:
        raise LookupError('Нет такого выпуска')
    if action not in allowed_actions(r):
        raise ValueError(f"Сейчас этого сделать нельзя: выпуск в статусе «{STATUS.get(r['status'], r['status'])}». Обнови страницу.")
    if r['mode'] == 'arec' and action in ('redo', 'cancel'):      # 02.01 (задача 102): ролик с телефона пересобирает сама Студия, не К5
        from . import avto
        (avto.redo if action == 'redo' else avto.cancel)(eid, actor=actor)
        return episode(eid)
    if action == 'publish' and is_vertical(eid):   # 22.12 (задача 74): короткий уходит в КН4, а не в К6 — путь длинных
        from . import shorts
        shorts.request_publish(eid, actor)
        db.notify(f"🎛 Из Студии: «{r['title']}» — короткий отправил на публикацию (YouTube Shorts, Facebook, Telegram), начнётся в течение минуты.", 'episode')
        return episode(eid)
    allowed = list(ACTIONS[action])
    new = {'publish': 'publish_requested', 'redo': 'redo', 'cancel': 'cancelled'}[action]
    done = db.q1('UPDATE k_episodes SET status = %s, updated_at = now() WHERE id = %s AND status = ANY(%s) RETURNING id', (new, eid, allowed))
    if not done:
        raise ValueError('Статус выпуска только что изменился — обнови страницу.')
    title = r['title']
    if action == 'redo' and db.table_exists('k_files'):
        db.x('DELETE FROM k_files WHERE episode_id = %s', (eid,))  # монтаж увидит запись как новую и соберёт заново (как кнопка в боте)
    text = {
        'publish': f'🎛 Из Студии: «{title}» — отправил на публикацию, начнётся в течение минуты.',
        'redo': f'🔁 Из Студии: пересоберу «{title}» — запись заново пройдёт монтаж в течение 2 минут (под новым номером).',
        'cancel': (f'🗑 Из Студии: сценарий «{title}» отменён — запись к нему не привяжется.' if r['mode'] in SCRIPT_MODES
                   else f'🗑 Из Студии: выпуск «{title}» отменён. Файлы на сервере удалятся сами через 7 дней.'),
    }[action]
    db.audit(actor, 'episode_' + action, {'id': eid, 'from': r['status'], 'to': new})
    db.notify(text, 'episode')
    return episode(eid)


# ---------- переделать неудавшиеся вставки: К4 только по этим меткам ----------
# Студия зовёт процесс n8n «Студия · 🔁 Переделать вставки» (POST /webhook/studio-inserts-redo, ключ сервера монтажа).
# Тот запускает К4 с only_markers (остальные вставки не трогаются, оформление считается по всему ролику), ждёт его
# и пишет итог в meta выпуска (inserts_redo_last) и в Telegram. В готовый ролик новые вставки попадают после «Пересобрать».
INS_REDO_HOOK = '/webhook/studio-inserts-redo'
INS_REDO_FROM = ('script_ready', 'inserts_ready', 'preview_ready', 'partial', 'error', 'cancelled')
INS_REDO_WAIT_MIN = 45  # К4 ждёт графику до 30 минут; дольше «переделываю» не держим — значит, n8n не дошёл до конца
INS_REDO_MAX = 150


def _marker_key(m) -> tuple:
    s = str(m)
    return (0, int(s), '') if s.isdigit() else (1, 0, s)


def _age_min(at) -> float:
    try:
        t = dt.datetime.fromisoformat(str(at).replace('Z', '+00:00'))
        if t.tzinfo is None:
            t = t.replace(tzinfo=dt.timezone.utc)
        return (dt.datetime.now(dt.timezone.utc) - t).total_seconds() / 60
    except ValueError:
        return 1e9


def inserts_redo_state(r: dict) -> dict:
    """Какие вставки не получились (файла нет) и идёт ли переделка. r — строка k_episodes (id, status, meta, script).

    failed — метки сценария без готового файла: их и переделывает К4.
    ready_missed — в ролик не встали, потому что файла тогда не было, а теперь он есть: их ставит «Пересобрать».
    phrase_missed — не встали, потому что фраза не нашлась в записи: файл есть, это забота монтажа («Пересобрать»)."""
    meta = r.get('meta') or {}
    sid = meta.get('script_id') or r['id']
    script = r.get('script') if sid == r['id'] else (db.q1('SELECT script FROM k_episodes WHERE id = %s', (sid,)) or {}).get('script')
    sc = script if isinstance(script, dict) else {}
    planned = [str(it.get('marker')) for it in (sc.get('inserts') or []) if isinstance(it, dict) and it.get('marker') not in (None, '')]
    st = {x['marker']: x['status'] for x in db.q('SELECT marker, status FROM k_inserts WHERE episode_id = %s', (sid,))} \
        if db.table_exists('k_inserts') else {}
    failed = sorted({m for m in planned if st.get(m) != 'ok'} | {m for m, s in st.items() if s != 'ok'}, key=_marker_key)
    missed = [x for x in ((meta.get('stats') or {}).get('inserts_missed') or []) if isinstance(x, dict)]
    ready_missed = sorted({str(x.get('marker')) for x in missed if 'фраза' not in str(x.get('why') or '')
                           and st.get(str(x.get('marker'))) == 'ok'}, key=_marker_key)
    phrase_missed = sorted({str(x.get('marker')) for x in missed if 'фраза' in str(x.get('why') or '')}, key=_marker_key)
    run = meta.get('inserts_redo') if isinstance(meta.get('inserts_redo'), dict) else None
    stale = bool(run) and _age_min(run.get('at')) > INS_REDO_WAIT_MIN
    last = meta.get('inserts_redo_last') if isinstance(meta.get('inserts_redo_last'), dict) else None
    return {'script_id': sid, 'failed': failed, 'running': None if stale else run, 'stale': stale, 'last': last,
            'ready_missed': ready_missed, 'phrase_missed': phrase_missed, 'can': r.get('status') in INS_REDO_FROM,
            'has_video': bool(meta.get('final_url'))}


def redo_inserts(eid: str, actor: str = 'owner') -> dict:
    """Кнопка «Переделать неудавшиеся вставки»: К4 заново делает только вставки без файла. Ответ сразу, итог — в Telegram."""
    if not _k_ready():
        raise LookupError('Выпусков пока нет')
    r = db.q1('SELECT id, mode, status, meta, script FROM k_episodes WHERE id = %s', (eid,))
    if not r:
        raise LookupError('Нет такого выпуска')
    if is_vertical(eid):   # 22.12 (задача 74)
        raise ValueError('У короткого вставки берутся от длинного выпуска — переделывай их там, а короткий потом пересобери')
    s = inserts_redo_state(r)
    if not s['can']:
        raise ValueError(f"Сейчас нельзя: выпуск в статусе «{STATUS.get(r['status'], r['status'])}». Подожди, пока он закончится.")
    if s['running']:
        raise ValueError('Вставки уже переделываются — итог придёт в Telegram и появится здесь.')
    markers = s['failed'][:INS_REDO_MAX]
    if not markers:
        raise ValueError('Переделывать нечего: файлы всех вставок есть.')
    run = {'at': dt.datetime.now(dt.timezone.utc).isoformat(), 'markers': markers, 'by': actor}
    db.x("UPDATE k_episodes SET meta = coalesce(meta, '{}'::jsonb) || %s WHERE id = %s", (Jsonb({'inserts_redo': run}), eid))
    after = ('Чтобы они встали в ролик, нажми «Пересобрать» у выпуска.' if s['has_video']
             else 'В ролик они встанут, когда монтаж соберёт запись.')
    body = {'episode_id': s['script_id'], 'record_id': eid, 'only_markers': markers, 'after': after}
    err = ''
    try:
        resp = flow.post(INS_REDO_HOOK, body, 30)
        if resp.status_code == 404:
            err = 'В n8n нет включённого процесса «Студия · 🔁 Переделать вставки».'
        elif resp.status_code != 200:
            err = f'n8n ответил {resp.status_code}.'
    except httpx.HTTPError as e:
        err = f'n8n не ответил: {e.__class__.__name__}.'
    if err:  # не запустилось — снимаем «переделываю», чтобы кнопку можно было нажать снова
        db.x("UPDATE k_episodes SET meta = meta - 'inserts_redo' WHERE id = %s", (eid,))
        raise ValueError(err)
    db.audit(actor, 'inserts_redo', {'id': eid, 'script_id': s['script_id'], 'markers': markers[:40], 'n': len(markers)})
    db.notify(f'🔁 Из Студии: переделываю {len(markers)} {_plural(len(markers), "вставку", "вставки", "вставок")} '
              f'(№ {", ".join(markers[:12])}{"…" if len(markers) > 12 else ""}). Обычно это 2–10 минут, итог придёт сюда.', 'episode')
    return episode(eid)


def _plural(n: int, one: str, few: str, many: str) -> str:
    n = abs(n) % 100
    if 10 < n < 20:
        return many
    return one if n % 10 == 1 else few if 2 <= n % 10 <= 4 else many


def sources() -> dict:
    """Источники для отчёта: список с состоянием каждого и состояние сборщика."""
    from . import sources as src  # здесь, чтобы не тянуть модуль при импорте сервисов
    try:
        return {'sources': src.list_sources()[:60], 'collector': src.collector_state()}
    except Exception as e:  # отчёт должен собраться, даже если с источниками беда
        return {'error': str(e)[:300]}


def recent_errors(hours: int = 24, limit: int = 50) -> list:
    if not n8n.enabled():
        return []
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)
    out = []
    for e in logs.list_runs(limit=limit, view='errors')['runs']:
        try:
            started = dt.datetime.fromisoformat(str(e['started_at']).replace('Z', '+00:00'))
        except ValueError:
            continue
        if started >= since:
            out.append(e)
    ack = acked() if out else set()
    for e in out:
        e['ack'] = str(e.get('id')) in ack
    return out


def overview() -> dict:
    out = {'version': config.version(), 'now': dt.datetime.now(dt.timezone.utc).isoformat(), 'server': server_status()}
    try:
        out['errors_24h'] = recent_errors(24)
    except n8n.N8nError as e:
        out['errors_24h'] = []
        out['errors_note'] = str(e)
    out['episodes'] = episodes(limit=6)
    if _k_ready():
        out['waiting_scripts'] = db.q1("SELECT count(*)::int AS n FROM k_episodes WHERE status IN ('script_ready', 'inserts_ready')")['n']
    c = costs.summary(30)
    out['costs'] = {k: c[k] for k in ('today', 'd7', 'd30', 'total')}
    out['balance'] = c['balance']
    out['links'] = {'n8n': config.N8N_PUBLIC_URL or None, 'settings_sheet': config.SETTINGS_SHEET_URL or None}
    from . import release   # 25.12 (задача 84): в main новый код, а подписи нет — сервер его не берёт
    st = release.status()
    if st['waiting'] or st['asked']:
        out['version']['unsigned'] = {'main': (st['host'] or {}).get('main', '')[:7], 'subject': (st['host'] or {}).get('subject'), 'asked': st['asked'],
                                      'how': "сервер берёт только подписанный код: deploy_tool(action='sign')"}
    return out


def report(hours: int = 24) -> dict:
    """Общий отчёт для диагностики: его скачивают кнопкой «Скачать JSON» и пересылают Claude (или Claude берёт его сам через MCP)."""
    rep = {'kind': 'bez-skazok-studio-report', 'generated_at': dt.datetime.now(dt.timezone.utc).isoformat(), 'hours': hours,
           'version': config.version()}
    try:
        rep['overview'] = overview()
    except Exception as e:  # отчёт должен собраться, даже если часть сломана
        rep['overview_error'] = str(e)[:500]
    try:
        errs = recent_errors(hours)
        rep['errors'] = [logs.run_details(e['id'], samples=True) for e in errs[:8]]
        rep['errors_total'] = len(errs)
    except n8n.N8nError as e:
        rep['errors_note'] = str(e)
    try:
        rep['recent_runs'] = logs.list_runs(limit=40, view='important')['runs']
    except n8n.N8nError as e:
        rep['runs_note'] = str(e)
    rep['episodes'] = episodes(limit=15)
    rep['costs'] = costs.summary(7)
    rep['sources'] = sources()
    return logs.redact(rep)
