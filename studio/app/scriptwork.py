"""Сценарий выпуска в коде Студии (23.12, задача 79; переключатель «Сценарий пишет Студия», fx_script_py) — вторая часть ухода от n8n.

Алекс 23.12: «нам нужно постепенно уходить от n8n в сам код, чтобы по итогу у нас всё работало на едином коде».
Раньше всё это делал процесс n8n К3. Теперь ту же работу ведёт Студия — ТЕМИ ЖЕ узлами (`app/k3/*.js` = `n8n/К3_*.js`, исполняет `jsnode`), теми же
запросами к базе и теми же запросами к Claude, поэтому выпуск получается тем же, меняется только место:
  материалы за сутки → промпт отбора → Claude → мало сюжетов? → повтор → статьи целиком (все сразу) → пакет → промпт сценария → Claude
  (Opus; не ответил или оборвался — Sonnet) → разбор: вставки, факты, шортсы, суфлёр.
Как включено: К3 после «Конфига» спрашивает Студию (`/internal/script`) и ждёт. Готово — К3 только доставляет: суфлёр и лист фактов в бот, запись
выпуска, вставки. Выключено, выпуск по теме (`/topic`), проба отбора, любая ошибка — К3 пишет сценарий сам, как раньше.
Что видно: аудит `script` — сколько шёл каждый шаг, что вернул отбор, какие статьи не открылись, сколько знаков и чем кончился ответ Claude."""
import base64
import datetime as dt
import decimal
import json
import logging
import pathlib
import re
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import claude, config, db, feeds
from .jsnode import Flow

log = logging.getLogger('studio.script')
DIR = pathlib.Path(__file__).parent / 'k3'
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36'   # как в узле «Текст статьи»
SPARE = {'model': 'claude-sonnet-5-5', 'max_tokens': 64000}      # «Sonnet: запасной сценарий»
_LOCK = threading.Lock()
_running: set = set()


class ScriptError(Exception):
    pass


def node(name: str) -> str:
    """Текст узла К3: «Промпт отбора» → app/k3/К3_Промпт_отбора.js."""
    return (DIR / ('К3_' + name.replace(' ', '_') + '.js')).read_text(encoding='utf-8')


# ---------- запросы к базе так, как их отдаёт узел Postgres в n8n ----------
def _val(v, oid: int):
    if v is None:
        return None
    if isinstance(v, dt.datetime):
        v = v if v.tzinfo else v.replace(tzinfo=dt.timezone.utc)
        return v.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.') + '%03dZ' % (v.microsecond // 1000)
    if isinstance(v, decimal.Decimal) or oid == 20:      # numeric и bigint n8n отдаёт строкой
        return str(v)
    if isinstance(v, list) and oid == 1016:              # bigint[]
        return [str(x) for x in v]
    return v


def sql(name: str, *params) -> list:
    """Запрос узла (`$1`, `$2`…) из app/k3/К3_<имя>.sql → строки с теми же типами, что у n8n."""
    text = (DIR / ('К3_' + name.replace(' ', '_') + '.sql')).read_text(encoding='utf-8').replace('%', '%%')
    text = re.sub(r'\$(\d+)', r'%(p\1)s', text)
    with db.pool.connection() as c:
        cur = c.execute(text, {f'p{i + 1}': p for i, p in enumerate(params)})
        oids = {d.name: d.type_code for d in cur.description}
        return [{k: _val(v, oids[k]) for k, v in r.items()} for r in cur.fetchall()]


# ---------- статьи целиком ----------
def _page(url: str) -> dict:
    try:
        _, body, ctype = feeds.fetch(url, accept='text/html,application/xhtml+xml;q=0.9,*/*;q=0.5', ua=UA)
    except Exception as e:   # noqa — страница не открылась: узел «Пакет материалов» возьмёт текст, который Студия достала раньше
        return {'error': str(e)[:200]}
    m = re.search(r'charset=["\']?([\w-]+)', ctype, re.I) or re.search(rb'<meta[^>]+charset=["\']?([\w-]+)', body[:3000], re.I)
    enc = m.group(1) if m else 'utf-8'
    enc = enc.decode('ascii', 'ignore') if isinstance(enc, bytes) else enc
    try:
        return {'data': body.decode(enc, 'replace')}
    except LookupError:
        return {'data': body.decode('utf-8', 'replace')}


def pages(urls: list) -> list:
    """Все статьи сразу, по 8 в ряд; порядок тот же, что у списка."""
    with ThreadPoolExecutor(8) as ex:
        return list(ex.map(_page, urls))


# ---------- ход ----------
def _answered(j: dict) -> bool:
    """Узел «Opus ответил?»: первый текстовый блок длиннее 200 знаков и ответ не оборван."""
    t = next((b.get('text') or '' for b in j.get('content') or [] if isinstance(b, dict) and b.get('type') == 'text'), '')
    return len(t) > 200 and j.get('stop_reason') != 'max_tokens'


def write(start: dict, cfg: dict, ask=None, load=None, rows=None, dirs=None) -> dict:
    """Материалы → готовый сценарий. `start` — вход К3, `cfg` — его «Конфиг». → {item: {json, binary}, memory_text, trace} или {empty: True}.
    ask/load/rows/dirs — для проверок."""
    ask = ask or claude.call
    fl, trace, t0 = Flow(), {'steps': []}, time.time()
    eid = str(cfg.get('episode_id') or '')

    def step(name: str, **info):
        nonlocal t0
        trace['steps'].append({'name': name, 's': round(time.time() - t0, 1), **info})
        t0 = time.time()

    fl.put('Старт', [start])
    fl.put('Направления', dirs if dirs is not None else sql('Направления'))
    fl.put('Конфиг', [cfg])
    mats = fl.put('Материалы за сутки', (rows if rows is not None else sql('Материалы за сутки', str(cfg.get('direction_id') or ''))) or [{}])
    step('материалы', n=len(mats))
    po = fl.run('Промпт отбора', node('Промпт отбора'), mats)[0]['json']
    if po.get('empty'):
        return {'empty': True, 'trace': trace}
    step('промпт отбора', chars=sum(len(str(m.get('content') or '')) for m in po['body'].get('messages') or []))
    ans = ask(po['body'], 'script-select', eid, timeout=420, tries=3)
    chk = fl.run('Проверка отбора', node('Проверка отбора'), [ans], 0)
    step('отбор сюжетов', n=chk[0]['json'].get('_sel_n'))
    if chk[0]['json'].get('_few') is True:
        again = fl.run('Повтор отбора', node('Повтор отбора'), chk)[0]['json']
        ans = ask(again['body'], 'script-select', eid, timeout=420, tries=3)
        chk = fl.run('Проверка отбора', node('Проверка отбора'), [ans], 1)
        step('повтор отбора', n=chk[0]['json'].get('_sel_n'))
    arts = fl.run('Статьи для чтения', node('Статьи для чтения'), chk)
    got = (load or pages)([str(a['json'].get('url') or '') for a in arts])
    bad = [a['json'].get('url') for a, g in zip(arts, got) if g.get('error')]
    step('статьи', n=len(arts), bad=len(bad), bad_urls=[str(u)[:120] for u in bad[:6]])
    pack = fl.run('Пакет материалов', node('Пакет материалов'), got)
    prompt = fl.run('Промпт сценария', node('Промпт сценария'), pack)
    if not prompt:                                   # проба отбора («dry_run»): сценарий не пишем
        return {'empty': True, 'dry': True, 'memory_text': pack[0]['json'].get('memory_text') or '', 'trace': trace}
    body = prompt[0]['json']['body']
    step('промпт сценария', chars=len(str(body.get('system') or '')) + sum(len(str(m.get('content') or '')) for m in body.get('messages') or []))
    try:
        res = ask(body, 'script-write', eid, timeout=900, tries=3)
        step('сценарий', model=res.get('model'), stop=res.get('stop_reason'), out=(res.get('usage') or {}).get('output_tokens'))
    except claude.ClaudeError as e:
        res = {}
        step('сценарий', error=str(e)[:200])
    if not _answered(res):
        res = ask({**body, **SPARE}, 'script-write', eid, timeout=900, tries=3)
        step('запасной сценарий', model=res.get('model'), stop=res.get('stop_reason'), out=(res.get('usage') or {}).get('output_tokens'))
    item = fl.run('Разбор сценария', node('Разбор сценария'), [res])[0]
    step('разбор', words=item['json'].get('words'), inserts=item['json'].get('inserts_count'), stories=item['json'].get('story_n'))
    return {'item': item, 'memory_text': pack[0]['json'].get('memory_text') or '', 'trace': trace}


def flag_on(did: str, ws: str = config.WORKSPACE) -> bool:
    r = db.q1("SELECT upper(coalesce(to_jsonb(d)->>'fx_script_py', 'FALSE')) AS f FROM studio_directions d WHERE d.workspace_id = %s AND d.id = %s", (ws, did))
    return bool(r) and r['f'] == 'TRUE'


def run(start: dict, cfg: dict, ws: str = config.WORKSPACE, **kw) -> dict:
    """Вход для К3: ok: true — сценарий готов (`item` — как выход узла «Разбор сценария»); ok: false — пишет n8n, `why` — почему."""
    eid, did = str((cfg or {}).get('episode_id') or ''), str((cfg or {}).get('direction_id') or '')
    if not eid or not did:
        return {'ok': False, 'why': 'нет номера выпуска или направления'}
    if not flag_on(did, ws):
        return {'ok': False, 'why': 'выключено'}
    if str(cfg.get('mode') or '') != 'sources' or (start or {}).get('dry_run') is True:
        return {'ok': False, 'why': 'выпуск по теме и пробу отбора делает n8n'}
    with _LOCK:
        if eid in _running:
            return {'ok': False, 'why': 'уже пишется'}
        _running.add(eid)
    t = time.time()
    try:
        r = write(start or {}, cfg, **kw)
    except Exception as e:   # noqa — любой сбой: сценарий напишет n8n
        log.exception('сценарий %s', eid)
        db.audit('script', 'script', {'episode': eid, 'ok': False, 'error': (type(e).__name__ + ': ' + str(e))[:400], 'took': round(time.time() - t)}, ws)
        return {'ok': False, 'why': str(e)[:300]}
    finally:
        with _LOCK:
            _running.discard(eid)
    db.audit('script', 'script', {'episode': eid, 'ok': not r.get('empty'), 'took': round(time.time() - t), **r['trace']}, ws)
    if r.get('empty'):
        return {'ok': False, 'why': 'в источниках ничего нет'}
    return {'ok': True, 'item': r['item'], 'memory_text': r['memory_text'], 'took': round(time.time() - t)}


# ---------- проба сценария (29.12, задача 100): как пишут новые правила — без выпуска, без сообщений и без вставок ----------
TRY = 'script:try'


def try_state(ws: str = config.WORKSPACE) -> dict:
    """Последняя проба: идёт, готова (что получилось) или чем кончилась."""
    return db.get_setting(TRY, None, ws) or {}


def _start(s: dict) -> dict:
    """Первые 40 секунд (30.12, задача 101): образец, сколько слов в первом абзаце и какие картинки после какого слова стоят."""
    first = str((s.get('segments') or [{}])[0].get('text') or '').split('\n\n')[0]
    by, pics, n = {str(x.get('marker')): x for x in s.get('inserts') or []}, [], 0
    for part in re.split(r'(\[\d+\])', first):
        m = re.fullmatch(r'\[(\d+)\]', part)
        if m:
            x = by.get(m.group(1)) or {}
            src = (s.get('sources') or {}).get(str(x.get('source'))) or {}
            pics.append({'after': n, 'kind': x.get('kind'), 'what': str(x.get('label') or x.get('quote') or x.get('number') or x.get('place') or src.get('title') or src.get('url') or '')[:110], 'seconds': x.get('seconds')})
        n += len(re.findall(r'\w+', part)) if not m else 0
    return {'style': s.get('open_style') or '', 'words': n, 'pics': pics}


def _seen(item: dict) -> dict:
    """Готовый сценарий → то, что надо проверить глазами: заголовок, порядок, начало целиком, мнение первого сюжета, шортсы."""
    s = json.loads(base64.b64decode(item['json']['script_b64']).decode('utf-8'))
    text = [re.sub(r'\s*\[\d+\]', '', str(g.get('text') or '')).strip() for g in s.get('segments') or []]
    return {'title': s.get('title'), 'yt_title': s.get('yt_title'), 'day_thought': s.get('day_thought'), 'cold_open_end': s.get('cold_open_end'), 'words': item['json'].get('words'),
            'start': _start(s), 'question': s.get('viewer_question'), 'summary': str(item['json'].get('summary') or '')[:900],
            'stories': [{'n': i, 'heading': g.get('heading'), 'words': len(t.split()), 'text': t if i == 1 else t[:260] + ('…' if len(t) > 260 else ''),
                         'opinion': (g.get('opinion') or []) if i == 1 else len(g.get('opinion') or [])} for i, (g, t) in enumerate(zip(s.get('segments') or [], text), 1)],
            'shorts': [{k: x.get(k) for k in ('title', 'start_anchor', 'end_anchor', 'opinion_of', 'main', 'main_auto') if x.get(k)} for x in s.get('shorts') or []]}


def try_write(did: str = 'news', with_: tuple = (), ws: str = config.WORKSPACE, **kw) -> dict:
    """Сценарий по сегодняшним материалам с переключателями направления (with_ — ещё не включённые, только на эту пробу). В базу выпусков ничего не пишет."""
    dirs = [dict(d, **{k: 'TRUE' for k in with_}) if str(d.get('id')) == did else d for d in sql('Направления')]
    start = {'mode': 'sources', 'direction_id': did, 'chat_id': '0'}
    fl = Flow()
    fl.put('Старт', [start])
    conf = fl.run('Конфиг', node('Конфиг'), dirs)[0]['json']
    conf['episode_id'] = 'try-' + secrets.token_hex(4)
    r = write(start, conf, dirs=dirs, **kw)
    return {'empty': True, 'trace': r['trace']} if r.get('empty') else {**_seen(r['item']), 'trace': r['trace']}


def try_start(did: str = 'news', with_: str = '', ws: str = config.WORKSPACE, wait: bool = False, **kw) -> dict:
    """Запустить пробу в фоне (3–8 минут, ≈ доллар). Вторую одновременно не запускаем."""
    was, now = try_state(ws), dt.datetime.now(dt.timezone.utc)
    if was.get('state') == 'running' and now - dt.datetime.fromisoformat(was['at']) < dt.timedelta(minutes=25):
        return {'error': 'проба уже идёт', **was}
    flags = tuple(x for x in re.split(r'[\s,]+', with_ or '') if re.fullmatch(r'fx_[a-z0-9_]+', x))
    head = {'at': now.isoformat(), 'direction': did, 'with': list(flags)}
    db.set_setting(TRY, {**head, 'state': 'running'}, ws)

    def go():
        t = time.time()
        try:
            out = {'state': 'done', **try_write(did, flags, ws, **kw)}
        except Exception as e:   # noqa — проба никого не касается: ошибку видно в её состоянии
            log.exception('проба сценария')
            out = {'state': 'error', 'error': (type(e).__name__ + ': ' + str(e))[:400]}
        db.set_setting(TRY, {**head, **out, 'took': round(time.time() - t)}, ws)
    th = threading.Thread(target=go, name='script-try', daemon=True)
    th.start()
    if wait:
        th.join()
        return try_state(ws)
    return {**head, 'state': 'running'}
