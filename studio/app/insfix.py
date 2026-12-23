"""Ремонт вставок до записи (14.12, задача 47; переключатель «Ремонт вставок до записи», fx_insert_fix — вкл. у всех).

14.12 в ролик не встали 5 вставок с «нет файла вставки», хотя до записи было больше часа:
  №6 скрин поста t.me (сервер не открыл страницу), №18 и №32 архивные фото (Wikimedia «поиск занят»),
  №29 и №43 фото источника — проверка до записи сама увидела, что на фото не тот человек, и убрала, а замены не было.
Здесь, раз в 3 минуты, у сценариев «ждёт запись» (до 12 ч): каждая такая вставка чинится один раз, сама, без К4:
  скрин не сделался → ещё раз сервером монтажа (скрин поста t.me теперь только пост, запасной — карточка поста);
  архивное фото не нашлось → поиск на Wikimedia с повторами (сервер монтажа /download wm_query);
  фото источника не сделалось или «не то» по проверке до записи → скрин самой статьи с выделенной фразой (о ней фраза и есть).
Вышло — вставка «ok» с пометкой «замена» (монтаж её ставит как обычно); нет — остаётся как была, второй раз не трогаем
(spec.fix). Итог по сценарию — одним сообщением в Telegram. Claude не вызывается."""
import datetime as dt
import logging
import time

import httpx
from psycopg.types.json import Jsonb

from . import config, db

log = logging.getLogger('studio.insfix')
EVERY_SEC = 180
HOURS = 12
KIND_RU = {'screenshot': 'скрин', 'wikimedia': 'архивное фото', 'source_media': 'фото/видео источника'}


def _worker(path: str, body: dict, timeout: float = 150) -> dict:
    r = httpx.post(config.WORKER_URL + path, headers={'X-Worker-Key': config.WORKER_KEY}, json=body, timeout=timeout)
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.status_code >= 400 or not isinstance(data, dict):
        raise RuntimeError(str((data or {}).get('error') if isinstance(data, dict) else '') or r.text[:200] or ('код %d' % r.status_code))
    return data


def _flag_on(direction_id: str) -> bool:
    try:
        row = db.q1('SELECT to_jsonb(d) AS j FROM studio_directions d WHERE id = %s', (direction_id,))
        v = ((row or {}).get('j') or {}).get('fx_insert_fix')
        return str(v if v is not None else 'TRUE').upper() == 'TRUE'
    except Exception:  # noqa
        return False


def plan_fix(row: dict) -> tuple | None:
    """Что сделать с вставкой: (путь сервера, тело запроса, новый вид, как назвать) или None (не наш случай)."""
    spec = row.get('spec') or {}
    kind, st = str(row.get('kind') or ''), str(row.get('status') or '')
    url, q = str(spec.get('url') or ''), str(spec.get('query') or '')
    name = 'ins_%s_fix' % ''.join(ch for ch in str(row['marker']) if ch.isalnum())[:12]
    base = {'episode_id': row['episode_id'], 'name': name}
    if kind == 'screenshot' and st == 'fail' and url.startswith('http'):
        return '/screenshot', dict(base, url=url, highlight=q, tidy=True, channel=str(spec.get('source') or '')), 'screenshot', 'скрин со второго захода'
    if kind == 'wikimedia' and st == 'fail' and q:
        return '/download', dict(base, url='', wm_query=q), 'wikimedia', 'фото нашлось со второго захода'
    if kind == 'source_media' and st in ('fail', 'bad') and url.startswith('http') and 't.me/' not in url:
        why = 'фото не подошло — скрин статьи' if st == 'bad' else 'фото не скачалось — скрин статьи'
        return '/screenshot', dict(base, url=url, highlight=q, tidy=True), 'screenshot', why
    if kind == 'source_media' and st in ('fail', 'bad') and 't.me/' in url:
        return '/screenshot', dict(base, url=url, highlight=q, tidy=True, channel=str(spec.get('source') or '')), 'screenshot', 'пост вместо фото'
    return None


def fix_one(row: dict) -> dict:
    """Одна вставка: попытка ремонта и запись итога в k_inserts. Вернёт {'marker', 'ok', 'what'}."""
    p = plan_fix(row)
    spec = dict(row.get('spec') or {})
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    if not p:
        return {}
    path_, body, new_kind, what = p
    try:
        res = _worker(path_, body)
        path = str(res.get('path') or '')
        if not path:
            raise RuntimeError('сервер не вернул файл')
    except Exception as e:  # noqa
        spec['fix'] = {'at': now, 'ok': False, 'why': str(e)[:200], 'from': row.get('kind'), 'status_was': row.get('status')}
        db.x('UPDATE k_inserts SET spec = %s WHERE episode_id = %s AND marker = %s', (Jsonb(spec), row['episode_id'], row['marker']))
        return {'marker': row['marker'], 'ok': False, 'what': KIND_RU.get(str(row.get('kind')), row.get('kind')), 'why': str(e)[:120]}
    credit = str(res.get('credit') or '')
    spec['fix'] = {'at': now, 'ok': True, 'what': what, 'from': row.get('kind'), 'status_was': row.get('status'), 'note_was': str(row.get('note') or '')[:300]}
    if credit:
        spec['credit'] = credit
    if res.get('captured_at'):
        spec['captured_at'] = res['captured_at']
    db.x("UPDATE k_inserts SET kind = %s, path = %s, status = 'ok', note = %s, spec = %s WHERE episode_id = %s AND marker = %s",
         (new_kind, path, (credit or what)[:300], Jsonb(spec), row['episode_id'], row['marker']))
    return {'marker': row['marker'], 'ok': True, 'what': what}


def run_once() -> list:
    """Один проход: сценарии «ждёт запись» за HOURS часов → их сломанные вставки (по одной попытке на каждую)."""
    if not config.WORKER_KEY or not db.table_exists('k_inserts'):
        return []
    rows = db.q("""SELECT i.episode_id, i.marker, i.kind, i.spec, i.status, i.note, e.direction_id, e.script->>'title' AS title
                   FROM k_inserts i JOIN k_episodes e ON e.id = i.episode_id
                   WHERE e.status IN ('script_ready', 'inserts_ready') AND e.created_at > now() - make_interval(hours => %s)
                     AND i.status IN ('fail', 'bad') AND NOT (coalesce(i.spec, '{}'::jsonb) ? 'fix') AND NOT (coalesce(i.spec, '{}'::jsonb) ?| ARRAY['live', 'live_dup'])
                   ORDER BY i.episode_id, i.marker""", (HOURS,))
    done, flags = [], {}
    for r in rows:
        d = str(r.get('direction_id') or '')
        if d not in flags:
            flags[d] = _flag_on(d)
        if not flags[d] or not plan_fix(r):
            continue
        out = fix_one(r)
        if out:
            done.append(dict(out, episode_id=r['episode_id'], title=r.get('title') or r['episode_id']))
    by = {}
    for x in done:
        by.setdefault(x['episode_id'], []).append(x)
    for eid, xs in by.items():
        good = [x for x in xs if x['ok']]
        lines = ['• №%s — %s' % (x['marker'], x['what']) for x in good] + ['• №%s — не вышло (%s)' % (x['marker'], x.get('why', '')) for x in xs if not x['ok']]
        db.notify('🔧 Починил вставки до записи «%s»: %d из %d\n%s' % (str(xs[0]['title'])[:70], len(good), len(xs), '\n'.join(lines)), 'episode')
        db.audit('auto', 'insert_fix', {'id': eid, 'ok': len(good), 'n': len(xs), 'markers': [x['marker'] for x in xs]})
    return done


def loop() -> None:
    time.sleep(120)
    while True:
        try:
            run_once()
        except Exception as e:  # ремонт вставок не должен ронять Студию
            log.warning('ремонт вставок: %s', e)
        time.sleep(EVERY_SEC)
