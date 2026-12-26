"""Фабрика вставок в коде (23.12, задача 79; переключатель «Фабрика вставок в Студии», fx_factory_py) — первая часть ухода от n8n.

Алекс 23.12: «нам нужно постепенно уходить от n8n в сам код, чтобы по итогу у нас всё работало на едином коде».
Раньше файлы вставок по меткам сценария делал процесс n8n К4 (33 узла). Теперь то же самое — здесь, теми же запросами к серверу монтажа:
  - `rows` — что делать с каждой меткой (вид, запасной ход, оформление карточек по порядку, подпись, данные) — двойник узла К4 «Список вставок»,
    сверяется с ним тестом studio/tests/factory_check.py;
  - `make` — сделать одну вставку: скрин, фото или видео из поста (не вышло — карточка источника), своя графика (вторая попытка), архивное фото;
  - `run` — весь сценарий или только названные метки: по 4 сразу, каждая пишется в k_inserts, как только готова.
Чем лучше n8n: сбой повторяет одну вставку, а не процесс; видно, какая вставка сколько делалась и почему не вышла; проверяется тестами.
Как включено: К4 спрашивает Студию (`/internal/factory`) и ждёт. Выключено, сток или картинки ИИ (их делает только n8n), Студия не ответила или
перезапустилась — К4 делает вставки сам, как раньше."""
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
from psycopg.types.json import Jsonb

from . import config, db

log = logging.getLogger('studio.factory')
AT_ONCE = 4
THEMES = ['dark', 'bold', 'light', 'contrast']
GFX = ('card', 'icon', 'chapter', 'lower', 'callout', 'post')      # своя графика: не зависит от внешних источников, доступна всегда
OVER = ('lower', 'callout')                                       # надписи поверх ведущего — без тем карточек
ROUTES = {'screenshot': 'screenshot', 'source_media': 'media', 'stock': 'stock', 'wikimedia': 'wikimedia', 'ai_image': 'ai'}
_LOCK = threading.Lock()
_running: dict = {}


class FactoryError(Exception):
    pass


# ---------- значения сценария так, как их понимает JavaScript узла ----------
def _s(v) -> str:
    """String(v || '')."""
    if v is None or v is False or v == '' or v == 0:
        return ''
    if v is True:
        return 'true'
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, (list, tuple)):
        return ','.join(_s(x) for x in v)
    return str(v) if not isinstance(v, dict) else '[object Object]'


def _or(*vals):
    """a || b || c."""
    for v in vals:
        if not (v is None or v is False or v == '' or (isinstance(v, (int, float)) and v == 0)):
            return v
    return vals[-1]


def _num(v):
    """Число или пусто: координаты места, секунды, номер метки."""
    if v is None or v == '' or isinstance(v, (dict, list)):
        return ''
    if isinstance(v, (bool, int, float)):
        return int(v) if float(v).is_integer() else v
    t = v.strip()
    if t and not re.fullmatch(r'[+-]?(\d+\.?\d*|\.\d+)(e[+-]?\d+)?', t, re.I):
        return ''
    x = float(t or 0)
    return int(x) if x.is_integer() else x


def _cut(s: str, n: int) -> str:
    """s.slice(0, n): JavaScript считает эмодзи за два знака; половинку эмодзи не оставляем."""
    return s[:n] if all(ord(c) < 0x10000 for c in s[:n]) else s.encode('utf-16-le')[:2 * n].decode('utf-16-le', 'ignore')


def on(v) -> bool:
    return _s(v).upper() == 'TRUE'


def host(u) -> str:
    m = re.match(r'^https?://(?:www\.|m\.)?([^/?#:]+)', _s(u), re.I)
    return m.group(1) if m else ''


def badge(kind: str, it: dict, smart: bool = False) -> str:
    """Подпись на кадре: зритель должен понимать, что перед ним — доказательство или иллюстрация."""
    if smart and kind == 'wikimedia' and it.get('person'):
        return 'Архивное фото · ' + _cut(_s(it['person']), 60)
    src = lambda *u: _s(_or(it.get('source_name'), host(_or(*u))))  # noqa: E731
    return {'stock': 'Иллюстрация', 'wikimedia': 'Архивное фото', 'ai_image': 'Изображение создано ИИ', 'screenshot': 'Скриншот · ' + src(it.get('source_url')),
            'source_media': 'Источник: ' + src(it.get('source_url'), it.get('media_url'))}.get(kind, '')


# ---------- что делать с каждой меткой ----------
def rows(ep: dict, d: dict, only: list | None = None) -> list:
    """Задания фабрики по сценарию — те же, что у узла К4 «Список вставок». ep: {id, script}; d — строка направления; only — номера меток (None — все)."""
    script = ep.get('script') or {}
    allowed = [x.strip() for x in _s(_or(d.get('inserts'), 'card,quote,number')).split(',') if x.strip()]
    ai_ok = on(d.get('ai_images')) and 'ai_image' in allowed
    tidy, locator, smart = on(d.get('fx_clean_shots')), on(d.get('fx_locator_map')), on(d.get('fx_smart_inserts'))
    route_, live = on(d.get('fx_map_route')), on(d.get('fx_live_media'))
    sci = re.search(r'наук|science', _s(d.get('id')) + ' ' + _s(d.get('name')), re.I)
    stock = _s(_or(d.get('stock_sources'), 'pixabay,coverr,nasa' if sci else 'pixabay,coverr')).lower()
    brand = {'brand_color': _or(d.get('brand_color'), '#111111'), 'accent_color': _or(d.get('accent_color'), '#E53935'), 'logo_url': _or(d.get('logo_url'), ''), 'channel': _or(d.get('name'), '')}
    todo = []
    for it in script.get('inserts') or []:
        kind = _s(_or(it.get('kind'), 'card'))
        # запасные ходы: запрещённый или невозможный вид → ближайший разрешённый, в крайнем случае карточка
        if kind == 'ai_image' and not ai_ok:
            kind = 'stock' if 'stock' in allowed else 'card'
        if kind in ('screenshot', 'card') and not it.get('source_url'):
            kind = 'quote' if it.get('quote') else 'number' if it.get('number') else 'card'
        if kind == 'source_media' and not (it.get('media_url') or it.get('source_url')):
            kind = 'card'
        if kind not in allowed and kind not in GFX:
            kind = 'screenshot' if 'screenshot' in allowed and it.get('source_url') else 'icon' if it.get('icon') else 'card'
        todo.append({'it': it, 'kind': kind, 'route': ROUTES.get(kind, 'graphic'), 'look': None})
    _looks(_s(ep.get('id')), todo)
    out = []
    for r in todo:
        it, kind = r['it'], r['kind']
        qs = [q for q in dict.fromkeys(_s(q).strip() for q in [*(it['queries'] if isinstance(it.get('queries'), list) else []), it.get('query')]) if q][:3]
        fb = it['fallback'] if isinstance(it.get('fallback'), dict) else {}
        mk = _s(it.get('marker')) or ('0' if it.get('marker') == 0 else '')
        shot = live and kind == 'source_media'
        out.append({
            'episode_id': ep.get('id'), 'marker': mk, 'kind': kind, 'route': r['route'], 'name': 'ins_' + mk.zfill(2), 'url': _or(it.get('source_url'), ''), 'media_url': _or(it.get('media_url'), ''),
            'try_video': shot, 'post_url': it['source_url'] if shot and re.match(r'^https://t\.me/', _s(it.get('source_url')), re.I) else '', 'highlight': _or(it.get('quote'), it.get('anchor'), ''),
            'seconds': _or(_num(it.get('seconds')), 3 if kind in ('chapter', 'callout') else 4 if kind == 'lower' else 5), 'query': _or(qs[0] if qs else '', it.get('label'), it.get('anchor'), ''),
            'queries': qs, 'context': _cut(_s(_or(it.get('context'), it.get('anchor'), '')), 240), 'fallback': {'icon': _s(_or(fb.get('icon'), it.get('icon'), '')), 'label': _cut(_s(fb.get('label')), 60)},
            'look': r['look'] or {'theme': '', 'variant': ''}, 'stock_sources': stock, 'tidy': tidy and kind == 'screenshot', 'badge': badge(kind, it, smart),
            'source': _or(it.get('source_name'), host(it.get('source_url'))),
            'data': {'title': _or(it.get('source_title'), it.get('label'), ''), 'quote': _or(it.get('quote'), ''), 'label': _or(it.get('label'), ''), 'number': _or(it.get('number'), ''),
                     'source': _or(it.get('source_name'), ''), 'date': _or(it.get('source_date'), ''), 'place': _or(it.get('place'), ''), 'diagram': it.get('diagram') or [], 'url': _or(it.get('source_url'), ''),
                     'text': _or(it.get('anchor'), ''), 'icon': _or(it.get('icon'), ''), 'sub': _or(it.get('sub'), ''), 'chapter_no': _or(it.get('chapter_no'), ''), 'kicker': _or(it.get('kicker'), ''),
                     'channel': _or(it.get('channel'), it.get('source_name'), ''), 'post_text': _or(it.get('post_text'), ''), 'lang': _or(it.get('lang'), ''), 'locator': locator,
                     'lat': _num(it.get('lat')), 'lon': _num(it.get('lon')), 'region': _or(it.get('region'), ''), 'country': _or(it.get('country'), ''), 'cc': _or(it.get('cc'), ''),
                     'place_type': _or(it.get('place_type'), ''), 'strike': it.get('strike') is True or _s(it.get('strike')).lower() == 'true', 'route': route_,
                     'from_place': _or(it.get('from_place'), ''), 'from_gen': _or(it.get('from_gen'), ''), 'from_lat': _num(it.get('from_lat')), 'from_lon': _num(it.get('from_lon'))},
            'brand': brand, 'title': _cut(_s(_or(script.get('title'), script.get('yt_title'), '')), 120)})
    if only is None:
        return out
    want = {_s(x).strip() for x in only}
    return [x for x in out if x['marker'] in want]


def _looks(eid: str, todo: list) -> None:
    """Оформление карточек по порядку в ролике: соседние — в разных темах, карточки одного вида не повторяют ни тему, ни раскладку."""
    codes = eid.encode('utf-16-le')
    seed = sum(codes[i] + 256 * codes[i + 1] for i in range(0, len(codes), 2)) % len(THEMES)
    rot, prev, last, cnt = 0, '', {}, {}

    def pick(avoid):
        return next((c for c in (THEMES[(seed + rot + j) % len(THEMES)] for j in range(len(THEMES))) if c not in avoid), THEMES[seed])
    seq = sorted((x for x in todo if x['kind'] != 'chapter' and x['kind'] not in OVER), key=lambda x: _or(_num(x['it'].get('marker')), 0))
    for r in (x for x in seq if x['route'] == 'graphic'):
        k = r['kind']
        r['look'] = {'theme': pick([x for x in (prev, last.get(k)) if x]), 'variant': cnt.get(k, 0) % 2}
        prev = last[k] = r['look']['theme']
        cnt[k], rot = cnt.get(k, 0) + 1, rot + 1
    for i, r in enumerate(seq):      # у стока — запасная карточка с иконкой: её тема не совпадает с соседними
        if r['route'] != 'stock':
            continue
        before = next((x for x in reversed(seq[:i]) if x['look'] and x['route'] == 'graphic'), None)
        after = next((x for x in seq[i + 1:] if x['look'] and x['route'] == 'graphic'), None)
        r['look'] = {'theme': pick([x for x in (before and before['look']['theme'], after and after['look']['theme'], last.get('icon')) if x]), 'variant': cnt.get('icon', 0) % 2}
        last['icon'] = r['look']['theme']
        cnt['icon'], rot = cnt.get('icon', 0) + 1, rot + 1


# ---------- сделать вставку ----------
def _worker(path: str, body: dict, timeout: float) -> dict:
    r = httpx.post(config.WORKER_URL + path, headers={'X-Worker-Key': config.WORKER_KEY}, json=body, timeout=timeout)
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.status_code >= 400 or not isinstance(data, dict):
        raise FactoryError(str((data or {}).get('error') if isinstance(data, dict) else '') or r.text[:200] or f'код {r.status_code}')
    if data.get('error') or not data.get('path'):
        raise FactoryError(str(data.get('error') or data.get('note') or 'нет файла'))
    return data


def make(j: dict, worker=None) -> dict:
    """Одна вставка → строка k_inserts. Ошибка — статус fail с причиной: ремонт вставок (insfix.py) попробует ещё раз."""
    w = worker or _worker
    base = {'episode_id': j['episode_id'], 'name': j['name']}
    gfx = dict(base, kind=j['kind'], data=j['data'], brand=j['brand'], seconds=j['seconds'], index=j['marker'], theme=j['look'].get('theme') or '', variant=j['look'].get('variant'))
    err, r = '', None
    try:
        if j['route'] == 'screenshot':
            r = w('/screenshot', dict(base, url=j['url'], highlight=j['highlight'], tidy=bool(j['tidy']), post_text=_s(j['data'].get('post_text')), channel=_s(_or(j['data'].get('channel'), j['source']))), 150)
        elif j['route'] == 'media':
            try:
                r = w('/media', dict(base, url=_or(j['media_url'], j['url']), max_seconds=j['seconds'] + 2, post_url=j['post_url'], try_video=bool(j['try_video'])), 240)
            except Exception as e:  # noqa — ни видео, ни фото из поста: карточка источника
                err = str(e)[:160]
                r = dict(w('/graphic', dict(gfx, kind='card', theme='', variant=0, seconds=min(6, j['seconds']), data=dict(j['data'], quote='')), 300), kind='card')
        elif j['route'] == 'wikimedia':
            r = w('/download', dict(base, url='', wm_query=_s(j['query'])), 180)
        elif j['route'] == 'graphic':
            try:
                r = w('/graphic', gfx, 900)
            except Exception:  # noqa — браузер сервера занят или перезапустился: вторая попытка
                time.sleep(0 if worker else 8)
                r = w('/graphic', gfx, 900)
        else:
            raise FactoryError('этот вид делает только n8n')
    except Exception as e:  # noqa
        err = (err + '; ' if err else '') + str(e)[:200]
        r = {}
    ok = bool(r.get('path'))
    other = ok and r.get('kind') and r['kind'] != j['kind']     # вместо фото — карточка
    spec = {'route': j['route'], 'url': j['url'], 'query': j['query'], 'credit': r.get('credit') or '', 'badge': '' if other else j['badge'], 'source': j['source'],
            'captured_at': r.get('captured_at') or ''}
    return {'episode_id': j['episode_id'], 'marker': j['marker'], 'kind': r['kind'] if other else j['kind'], 'path': r.get('path') or '', 'status': 'ok' if ok else 'fail',
            'note': (r.get('credit') or '') if ok else (err or 'нет файла')[:300], 'spec': spec}


def save(r: dict) -> None:
    db.x("""INSERT INTO k_inserts (episode_id, marker, kind, path, status, note, spec) VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (episode_id, marker) DO UPDATE SET kind = EXCLUDED.kind, path = EXCLUDED.path, status = EXCLUDED.status, note = EXCLUDED.note, spec = EXCLUDED.spec""",
         (r['episode_id'], r['marker'], r['kind'], r['path'], r['status'], r['note'], Jsonb(r['spec'])))


def flag_on(did: str, ws: str = config.WORKSPACE) -> bool:
    r = db.q1("SELECT to_jsonb(d)->>'fx_factory_py' AS v FROM studio_directions d WHERE workspace_id = %s AND id = %s", (ws, did)) or {}
    return on(r.get('v'))


N8N_ONLY = ('stock', 'ai_image')      # сток и картинки ИИ умеет только n8n


def run(eid: str, only: list | None = None, ws: str = config.WORKSPACE, worker=None, force: bool = False) -> dict:
    """Вставки сценария целиком (или только метки only). → {ok: True, n, fail, secs}; {ok: False, why} — пусть делает n8n.
    force — сделать и при выключенном переключателе (короткий без длинного, quickshort.py): вместо стока и картинок ИИ — скрин, иконка или карточка."""
    e = db.q1('SELECT id, direction_id, script FROM k_episodes WHERE id = %s', (eid,))
    if not e or not isinstance(e.get('script'), dict):
        return {'ok': False, 'why': 'нет сценария'}
    if not force and not flag_on(e.get('direction_id') or '', ws):
        return {'ok': False, 'why': 'выключено'}
    d = db.q1('SELECT * FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, e['direction_id'])) or {}
    if force:
        d = dict(d, ai_images='FALSE', inserts=','.join(x for x in _s(_or(d.get('inserts'), 'card,quote,number')).split(',') if x.strip() not in N8N_ONLY))
    jobs = rows(e, d, only)
    if [j for j in jobs if j['route'] in ('stock', 'ai')]:
        return {'ok': False, 'why': 'сток и картинки ИИ делает n8n'}
    with _LOCK:
        if eid in _running and only is None:
            return {'ok': False, 'why': 'вставки этого сценария уже делаются'}
        _running[eid] = time.time()
    t0, res = time.time(), []
    try:
        def one(j):
            t = time.time()
            r = make(j, worker)
            save(r)
            return dict(r, secs=round(time.time() - t, 1))
        with ThreadPoolExecutor(max_workers=AT_ONCE) as ex:
            res = list(ex.map(one, jobs))
    finally:
        with _LOCK:
            _running.pop(eid, None)
    bad = [r for r in res if r['status'] != 'ok']
    out = {'ok': True, 'n': len(res), 'fail': len(bad), 'secs': round(time.time() - t0), 'failed': [{'marker': r['marker'], 'kind': r['kind'], 'why': r['note'][:160]} for r in bad][:20],
           'slow': [[r['marker'], r['kind'], r['secs']] for r in sorted(res, key=lambda r: -r['secs'])[:5]]}
    db.audit('auto', 'factory', dict(out, id=eid, only=only), ws)
    log.info('фабрика %s: %d вставок за %d с, не вышло %d', eid, out['n'], out['secs'], out['fail'])
    return out


# ---------- вставки коротких 9:16 (вместо процесса n8n КН2) ----------
# Сценарий коротких за 36 ч, у которого вставки 9:16 ещё не готовились. Ждём вставки длинного и его живое видео (короткий возьмёт те же
# файлы), через 3 ч — всё равно: карточки и карта 9:16 от длинного не зависят. Две попытки; не вышло — делает КН2, как раньше.
SHORT_SQL = """SELECT e.id, e.script, e.meta->'kn2_studio' AS st, (SELECT p.data FROM studio_layout_presets p WHERE p.workspace_id = d.workspace_id AND p.name = d.v_preset AND p.active) AS preset
FROM k_episodes e JOIN studio_directions d ON d.workspace_id = %s AND d.id = e.direction_id
WHERE d.format = 'vertical' AND d.enabled = 'TRUE' AND d.fx_v_inserts = 'TRUE' AND upper(d.fx_factory_py) = 'TRUE'
  AND e.mode = 'sources' AND e.status IN ('script_ready', 'inserts_ready') AND jsonb_typeof(e.script->'inserts') = 'array'
  AND e.created_at > now() - interval '36 hours' AND e.script->'v'->'kn2' IS NULL AND coalesce((e.meta->'kn2_studio'->>'tries')::int, 0) < 2
  AND (e.created_at < now() - interval '3 hours' OR EXISTS (SELECT 1 FROM k_episodes l WHERE l.id = e.script->'v'->>'from'
       AND l.status IN ('inserts_ready', 'used', 'recording', 'rendering', 'preview_ready', 'publish_requested', 'publishing', 'published', 'partial')
       AND (l.status <> 'inserts_ready' OR l.meta ? 'live_video' OR l.updated_at < now() - interval '20 minutes'
            OR NOT EXISTS (SELECT 1 FROM studio_directions ld WHERE ld.workspace_id = d.workspace_id AND ld.id = l.direction_id AND upper(ld.fx_live_video) = 'TRUE'))))
ORDER BY e.created_at DESC LIMIT 1"""
KIND_RU = {'card': 'карточка', 'video': 'видео'}


def _job(path: str, body: dict, limit: float = 1200) -> dict:
    """Задача сервера монтажа: поставить и дождаться итога."""
    h = {'X-Worker-Key': config.WORKER_KEY}
    r = httpx.post(config.WORKER_URL + path, headers=h, json=body, timeout=120)
    r.raise_for_status()
    jid, t0 = str(r.json().get('job_id') or ''), time.time()
    if not jid:
        raise FactoryError('сервер монтажа не принял задачу')
    while time.time() - t0 < limit:
        time.sleep(10)
        try:
            j = httpx.get(config.WORKER_URL + '/jobs/' + jid, headers=h, timeout=30).json()
        except (httpx.HTTPError, ValueError):   # сервер перезапускается — подождём
            continue
        if j.get('status') == 'done':
            return j.get('result') or {}
        if j.get('status') in ('error', 'lost', 'cancelled'):
            raise FactoryError(str(j.get('error') or j['status'])[:300])
    raise FactoryError('дольше 20 минут')


def short_text(eid: str, r: dict) -> str:
    """Сообщение в бот — только если что-то не встало: сколько готово и почему нет остального."""
    ready, fails, maps = r.get('ready') or {}, r.get('fails') or [], r.get('map_fails') or []
    if not fails and not maps:
        return ''
    kinds: dict = {}
    for x in ready.values():
        k = 'карта 9:16' if x.get('map916') else KIND_RU.get(x.get('kind'), 'фото/скрин')
        kinds[k] = kinds.get(k, 0) + 1
    say = lambda xs, n: '; '.join(f"[{f.get('marker')}] {f.get('why')}" for f in xs[:n])  # noqa: E731
    t = f"📱 КОРОТКИЙ · вставки готовы не все · {eid}\n🖼 {len(ready)} из {r.get('total') or len(ready)}" + (' (' + ', '.join(f'{k} {v}' for k, v in kinds.items()) + ')' if kinds else '') + '\n'
    if fails:
        t += '⚠️ Не встали (на их месте будет ведущий): ' + say(fails, 5) + '\n'
    if maps:
        t += '🗺 Карта 9:16 не нарисовалась — будет карта длинных: ' + say(maps, 3) + '\n'
    return t + 'Записывать можно: монтаж возьмёт готовое.'


def short_tick(ws: str = config.WORKSPACE, job=None) -> dict | None:
    """Один сценарий коротких: вставки 9:16 → script.v.ready, итог — script.v.kn2 (их берёт монтаж КН3)."""
    if not config.WORKER_KEY or not db.table_exists('k_inserts'):
        return None
    e = db.q1(SHORT_SQL, (ws,))
    if not e:
        return None
    n = int((e['st'] or {}).get('tries') or 0) + 1
    mark = lambda **k: db.x("UPDATE k_episodes SET meta = coalesce(meta, '{}'::jsonb) || %s WHERE id = %s", (Jsonb({'kn2_studio': dict(k, tries=n, at=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()))}), e['id']))  # noqa: E731
    mark(state='run')                              # попытка — до сервера монтажа: Студия перезапустится — счёт не потеряется
    rows_ = [{'marker': r['marker'], 'kind': r['kind'] or '', 'path': r['path'] or '', 'status': r['status'] or '', 'note': r['note'] or '', 'spec': r['spec'] or {}}
             for r in db.q('SELECT marker, kind, path, status, note, spec FROM k_inserts WHERE episode_id = %s', (((e['script'].get('v') or {}).get('from') or ''),))]
    try:
        r = (job or _job)('/vertical/inserts', {'episode_id': e['id'], 'script': e['script'], 'long_inserts': rows_, 'preset': e['preset'] or None, 'maps': True})
    except Exception as ex:  # noqa — после второй неудачи сценарий берёт КН2
        mark(state='fail', why=str(ex)[:300])
        log.warning('вставки 9:16 %s: %s', e['id'], ex)
        return {'id': e['id'], 'ok': False, 'why': str(ex)[:300]}
    fails = (r.get('fails') or []) + (r.get('map_fails') or [])
    ready = r.get('ready') or {}
    kn2 = {'at': time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime()), 'ready_n': len(ready), 'total': r.get('total') or len(ready), 'maps': r.get('maps') or 0, 'fails': fails[:20], 'by': 'studio'}
    db.x("UPDATE k_episodes SET script = jsonb_set(jsonb_set(script, '{v,ready}', %s, true), '{v,kn2}', %s, true), updated_at = now() WHERE id = %s", (Jsonb(ready), Jsonb(kn2), e['id']))
    mark(state='done')
    t = short_text(e['id'], r)
    if t:
        db.notify(t, 'episode', ws)
    db.audit('auto', 'factory_short', {'id': e['id'], 'ready': len(ready), 'fails': len(fails)}, ws)
    return {'id': e['id'], 'ok': True, 'ready': len(ready), 'fails': len(fails)}


def loop() -> None:
    time.sleep(75)
    while True:
        try:
            short_tick()
        except Exception as e:  # noqa — фабрика не должна ронять Студию
            log.warning('фабрика коротких: %s', e)
        time.sleep(60)
