"""Просмотры первых суток и «ровесники» (Аналитик, шаг 2 — 10.12; задание docs/АНАЛИТИК/02_РОВЕСНИКИ_И_АЛЕРТЫ.md).

Зачем: просмотры первых часов задним числом не собрать, а сравнивать выпуск честно можно только с выпусками того же возраста.

Ранние замеры (studio_stats_early): каждый замер выпуска моложе 8 суток запоминается с возрастом в минутах от публикации.
  - YouTube — n8n «К8-Б · ранние просмотры» каждые 15 мин (только ролики моложе 24 ч, выпуск и шортсы, videos.list —
    1 единица квоты на 50 роликов); n8n «К8» раз в час — как раньше, его числа тоже ложатся сюда;
  - Facebook, Threads, Telegram — сама Студия: выпуски моложе 24 ч каждые 15 мин (stats.loop), дальше — как раньше.
  Возраст YouTube считается от publishedAt ролика, остальных площадок — от первой отметки публикации выпуска.

Ровесники: значение выпуска в возрасте 1 / 3 / 6 / 24 ч и 7 дней (линейно между соседними замерами; в точке 0 — ноль) против
медианы последних 20 выпусков направления в том же возрасте. Отдельно по площадкам и отдельно шортсы.
Выброс: на логарифме модифицированный z = 0,6745 × (ln x − медиана ln) / MAD; срабатывает, только если вместе: |z| > 3,5,
разница в разах ≥ 1,8 (вверх) или ≤ 0,55 (вниз) и база не меньше порога. MAD около нуля — работает только «в разах».

Алерты (через alerts.fire; решение Алекса 10.12 — в Telegram только редкое и важное, вечерней сводки нет):
  срочно в Telegram: 4 выпуск взлетает, 5 выпуск проваливается, 9 всплеск Facebook / Threads, 10 шортс выстрелил;
  только запись (для месячного отчёта и бота): 6 итог суток, 7 CTR упал, 8 слабый крючок, 11 отписки, 13 стоимость ИИ.
Ровесников меньше 5 — молчим (первые дни после включения база набирается).

24.12 (Главный план 9.1, пороги по данным 15–23.12):
  - правила 9, 10 и 17 об одном выпуске — ОДНО сообщение, не раньше чем через 2 часа после публикации (rule_wave): 22 и 23.12 их
    приходило по три за день. Каждое событие записано отдельно, «только запись». 'wave_after': 0 — порознь, как раньше;
  - «взлетел за сутки» (rule_day_rise): 22.12 выпуск набрал 3247 против обычных 74 за 24 ч, а правило 4 смотрит только первые 7 часов;
  - шортсы судим с 3 часов и до суток: на первом часу ×3,4 (22.12) и ×3,0 (23.12) к третьему часу стали ×1,1 и ×1,3 — YouTube раздаёт
    первую тысячу показов в разное время. А 5097 за сутки (×3,6, 22.12) правило не видело: окно кончалось ровно на 24 ч;
  - Threads и Facebook — от 400 просмотров, а не 200: 17.12 «всплеск» пришёл на 220, за сутки пост набрал 380.

Переключатель «Просмотры первых суток» (fx_early_stats) — замеры и К8-Б; алерты — под «Алертами в Telegram» (fx_alerts).
"""
import datetime as dt
import logging
import math
import statistics

from . import config, db

log = logging.getLogger('studio.peers')
AGES = (('h1', 60), ('h3', 180), ('h6', 360), ('h24', 1440), ('d7', 10080))
AGE_RU = {'h1': '1 ч', 'h3': '3 ч', 'h6': '6 ч', 'h24': '24 ч', 'd7': '7 дн'}
MAX_AGE = 8 * 1440
YOUNG = 1440
PLATS = ('youtube', 'facebook', 'threads', 'telegram', 'youtube_short')
PLAT_RU = {'youtube': 'YouTube', 'facebook': 'Facebook', 'threads': 'Threads', 'telegram': 'Telegram', 'youtube_short': 'шортсы YouTube'}
DEFAULTS = {'peers_n': 20, 'peers_min': 5, 'z': 3.5, 'up_x': 1.8, 'down_x': 0.55, 'up_min': 100, 'down_base': 50,
            'spike_x': 3.0, 'spike_min': 400, 'short_x': 3.0, 'short_min': 300, 'ctr_x': 0.7, 'ctr_impr': 1000,
            'cost_x': 2.0, 'closed_after': 120,   # closed_after — через сколько минут после публикации напомнить о закрытых шортсах
            'short_from': 180,              # шортс судим не раньше этого возраста, мин
            'wave_after': 120,              # всплеск, шортс и закрытые шортсы — одним сообщением не раньше этого возраста; 0 — порознь
            'day_x': 5.0, 'day_min': 300}   # «взлетел за сутки»: во сколько раз и от скольких просмотров

SCHEMA = """
CREATE TABLE IF NOT EXISTS studio_stats_early (
  workspace_id TEXT NOT NULL DEFAULT 'main', episode_id TEXT NOT NULL, platform TEXT NOT NULL, item TEXT NOT NULL DEFAULT '',
  age_min INT NOT NULL, views BIGINT, likes BIGINT, comments BIGINT, at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (workspace_id, episode_id, platform, item, age_min));
CREATE INDEX IF NOT EXISTS studio_stats_early_ep ON studio_stats_early (episode_id, platform);
"""
_READY = False


def ensure() -> None:
    global _READY
    if not _READY:
        if not db.table_exists('studio_stats_early'):
            db.x(SCHEMA)
        _READY = True


def cfg(ws: str = config.WORKSPACE) -> dict:
    c = dict(DEFAULTS)
    try:
        c.update(db.get_setting('alerts:peers', {}, ws) or {})
    except Exception:   # noqa
        pass
    return c


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _ts(v):
    from .alerts import _ts as t
    return t(v)


def on(did: str, ws: str = config.WORKSPACE) -> bool:
    try:
        r = db.q1('SELECT * FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, did or 'news')) or {}
    except Exception:   # noqa
        return False
    return str(r.get('fx_early_stats') or 'FALSE').upper() == 'TRUE'


def _pub_of(m: dict, fallback=None) -> dt.datetime | None:
    """Когда выпуск вышел: первая отметка «published / partial» в истории статусов, иначе — когда ушёл на публикацию."""
    from .alerts import _pub_start
    tl = [_ts(x.get('at')) for x in ((m or {}).get('timeline') or []) if isinstance(x, dict) and x.get('s') == 'published']
    tl = [t for t in tl if t]
    return min(tl) if tl else (_pub_start(m or {}) or _ts(fallback))


def _ep(eid: str) -> tuple:
    """(направление, время публикации) выпуска — из Студии или из архива статистики."""
    r = db.q1('SELECT direction_id, meta, updated_at FROM k_episodes WHERE id = %s', (eid,)) if db.table_exists('k_episodes') else None
    if r:
        return (r.get('direction_id') or 'news'), _pub_of(r.get('meta') or {})
    a = db.q1('SELECT direction_id, published_at FROM studio_stats_eps WHERE episode_id = %s', (eid,)) if db.table_exists('studio_stats_eps') else None
    return ((a or {}).get('direction_id') or 'news'), _ts((a or {}).get('published_at'))


def _num(v):
    try:
        return max(0, int(v)) if v is not None and str(v) != '' else None
    except (TypeError, ValueError):
        return None


def note(eid: str, platform: str, views=None, likes=None, comments=None, item: str = '', published_at=None,
         now: dt.datetime | None = None, ws: str = config.WORKSPACE) -> bool:
    """Запомнить замер, если выпуску меньше 8 суток и у направления включены «Просмотры первых суток»."""
    if platform not in PLATS or _num(views) is None:
        return False
    ensure()
    now = now or _now()
    did, t0 = _ep(eid)
    t0 = _ts(published_at) or t0
    if not t0 or not on(did, ws):
        return False
    age = int((now - t0).total_seconds() // 60)
    if age < 0 or age > MAX_AGE:
        return False
    db.x("INSERT INTO studio_stats_early (workspace_id, episode_id, platform, item, age_min, views, likes, comments, at) "
         "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (workspace_id, episode_id, platform, item, age_min) DO UPDATE SET "
         "views = COALESCE(EXCLUDED.views, studio_stats_early.views), likes = COALESCE(EXCLUDED.likes, studio_stats_early.likes), "
         "comments = COALESCE(EXCLUDED.comments, studio_stats_early.comments), at = EXCLUDED.at",
         (ws, eid, platform, str(item or '')[:60], age, _num(views), _num(likes), _num(comments), now))
    return True


def ingest_early(it: dict, ws: str = config.WORKSPACE) -> bool:
    """Замер от n8n «К8-Б»: {kind: early, episode_id, platform: youtube | youtube_short, item (ключ шортса), published_at, views…}.
    Числа выпуска (не шортса) идут и в обычную статистику — там они свежее часовых."""
    from . import stats
    eid, p = str(it.get('episode_id') or ''), str(it.get('platform') or 'youtube')
    if not eid or p not in ('youtube', 'youtube_short'):
        raise ValueError('early: нужен episode_id и площадка youtube / youtube_short')
    if p == 'youtube':
        stats.ingest(eid, 'youtube', {k: it.get(k) for k in ('views', 'likes', 'comments')}, ws, early=False)
    return note(eid, p, it.get('views'), it.get('likes'), it.get('comments'), it.get('item') or '', it.get('published_at'), ws=ws)


# ---------- значение в возрасте и ровесники ----------
def value_at(pts: list, age: int):
    """Просмотры в возрасте age (мин) по замерам [(возраст, просмотры)]: линейно между соседними, в точке 0 — ноль.
    Соседние замеры дальше друг от друга, чем max(60 мин, age/2), — не угадываем (None)."""
    pts = sorted([(0, 0)] + [(a, v) for a, v in pts if v is not None])
    exact = [v for a, v in pts if a == age]
    if exact:
        return exact[-1]
    lo = max((p for p in pts if p[0] < age), default=None, key=lambda p: p[0])
    hi = min((p for p in pts if p[0] > age), default=None, key=lambda p: p[0])
    if not lo or not hi or hi[0] - lo[0] > max(60, age / 2):
        return None
    return round(lo[1] + (hi[1] - lo[1]) * (age - lo[0]) / (hi[0] - lo[0]), 1)


def _episodes(did: str, ws: str) -> list:
    """Опубликованные выпуски направления (живые + архив): [(id, время публикации)], новые сверху."""
    out = {}
    if db.table_exists('k_episodes'):
        for r in db.q("SELECT id, status, meta, updated_at FROM k_episodes WHERE coalesce(direction_id, 'news') = %s AND (status = 'published' "
                      "OR (status = 'partial' AND coalesce(youtube_id, '') <> ''))", (did,)):
            t = _pub_of(r.get('meta') or {}, r.get('updated_at') if r['status'] == 'published' else None)
            if t:
                out[r['id']] = t
    if db.table_exists('studio_stats_eps'):
        for a in db.q("SELECT episode_id, published_at FROM studio_stats_eps WHERE workspace_id = %s AND coalesce(direction_id, 'news') = %s",
                      (ws, did)):
            if a['episode_id'] not in out and a.get('published_at'):
                out[a['episode_id']] = _ts(a['published_at'])
    return sorted(out.items(), key=lambda x: x[1], reverse=True)


def _series(ids: list, platform: str, ws: str) -> dict:
    """{(выпуск, шортс): [(возраст, просмотры)]}"""
    if not ids:
        return {}
    ensure()
    out: dict = {}
    for r in db.q('SELECT episode_id, item, age_min, views FROM studio_stats_early WHERE workspace_id = %s AND platform = %s AND episode_id = ANY(%s)',
                  (ws, platform, ids)):
        out.setdefault((r['episode_id'], r['item']), []).append((r['age_min'], r['views']))
    return out


def compare(x, base: list, c: dict) -> dict | None:
    """x против базы ровесников: медиана, во сколько раз, z на логарифме (MAD около нуля — z нет)."""
    base = [b for b in base if b is not None]
    if x is None or len(base) < int(c['peers_min']):
        return None
    med = statistics.median(base)
    lb = [math.log(b + 1) for b in base]
    ml = statistics.median(lb)
    mad = statistics.median([abs(v - ml) for v in lb])
    z = None if mad < 1e-6 else round(0.6745 * (math.log(x + 1) - ml) / mad, 2)
    return {'x': x, 'med': round(med, 1), 'ratio': round(x / med, 2) if med else None, 'z': z, 'n': len(base)}


def _is_up(cmp: dict, c: dict) -> bool:
    return bool(cmp and cmp['ratio'] and cmp['ratio'] >= float(c['up_x']) and (cmp['z'] is None or cmp['z'] > float(c['z'])))


def _is_down(cmp: dict, c: dict) -> bool:
    return bool(cmp and cmp['ratio'] is not None and cmp['ratio'] <= float(c['down_x']) and cmp['med'] >= float(c['down_base'])
                and (cmp['z'] is None or cmp['z'] < -float(c['z'])))


CLOSED_MAX = 2   # просмотров у шортса, который ещё закрыт (сам Алекс открыл посмотреть)


def looks_closed(pts: list, after: int = 180) -> bool:
    """Шортс, который не открыли: замеры позже after минут есть, а просмотров не больше 2. Загрузка через API всегда закрытая (проект
    Google без аудита), открывает Алекс. 22.12: из 35 шортсов за 03–21.12 открыты 10; закрытые попадали в «ровесников», медиана была 1,
    и «Шортс выстрелил» приходило почти каждый день на обычные 900 просмотров."""
    late = [v for a, v in pts if a >= after and v is not None]
    return bool(late) and max(late) <= CLOSED_MAX


def peers_at(did: str, platform: str, age: int, before: dt.datetime, exclude: str = '', ws: str = config.WORKSPACE,
             c: dict | None = None, eps: list | None = None, ser: dict | None = None) -> list:
    """Значения в возрасте age у последних N выпусков направления, вышедших раньше before (у шортсов — все шортсы этих выпусков)."""
    c = c or cfg(ws)
    eps = eps if eps is not None else _episodes(did, ws)
    prev = [(e, t) for e, t in eps if e != exclude and t < before]
    ser = ser if ser is not None else _series([e for e, _ in prev], platform, ws)
    vals = []
    for e, _ in prev:
        got = [value_at(pts, age) for (eid, _item), pts in ser.items() if eid == e and not (platform == 'youtube_short' and looks_closed(pts))]
        vals += [v for v in got if v is not None]
        if len(vals) >= int(c['peers_n']):
            break
    return vals[:int(c['peers_n'])]


def vs_peers(eid: str, ws: str = config.WORKSPACE) -> dict | None:
    """Для страницы выпуска: по площадкам — возраст → {x, med, ratio, n}. Нет замеров — None."""
    ensure()
    did, t0 = _ep(eid)
    if not t0 or not db.q1('SELECT 1 AS x FROM studio_stats_early WHERE episode_id = %s LIMIT 1', (eid,)):
        return None
    c = cfg(ws)
    eps = _episodes(did, ws)
    age_now = int((_now() - t0).total_seconds() // 60)
    out = {}
    for p in PLATS:
        own = _series([eid], p, ws)
        if not own:
            continue
        ser = _series([e for e, _ in eps], p, ws)
        row = {}
        for k, a in AGES:
            if a > age_now:
                continue
            vals = [value_at(pts, a) for pts in own.values() if not (p == 'youtube_short' and looks_closed(pts))]
            vals = [v for v in vals if v is not None]
            if not vals:
                continue
            x = max(vals) if p == 'youtube_short' else vals[0]   # шортсы — лучший из шортсов выпуска
            base = peers_at(did, p, a, t0, eid, ws, c, eps, ser)
            cm = compare(x, base, {**c, 'peers_min': 1}) or {'x': x, 'med': None, 'ratio': None, 'z': None, 'n': 0}
            row[k] = cm
        if row:
            out[p] = {'label': PLAT_RU[p], 'ages': row}
    return {'platforms': out, 'age_min': age_now, 'peers_min': int(c['peers_min'])} if out else None


def young(ws: str = config.WORKSPACE, minutes: int = YOUNG) -> set:
    """Выпуски моложе minutes минут после публикации у направлений с «Просмотрами первых суток» — их Студия собирает каждые 15 мин."""
    if not db.table_exists('k_episodes'):
        return set()
    now = _now()
    out = set()
    for r in db.q("SELECT id, direction_id, meta FROM k_episodes WHERE (status = 'published' OR coalesce(youtube_id, '') <> '') AND updated_at > %s",
                  (now - dt.timedelta(minutes=minutes + 2880),)):
        t = _pub_of(r.get('meta') or {})
        if t and 0 <= (now - t).total_seconds() / 60 <= minutes and on(r.get('direction_id') or 'news', ws):
            out.add(r['id'])
    return out


# ---------- алерты шага 2 ----------
def _fire(*a, **k):
    from .alerts import fire
    return fire(*a, **k)


def _once(rule: str, key: str, ws: str) -> bool:
    """«Только запись» — одна запись на выпуск за всё время (не каждый день, пока выпуск в окне проверки)."""
    from .alerts import ensure
    ensure()
    return not db.q1('SELECT 1 AS x FROM studio_alerts WHERE workspace_id = %s AND rule = %s AND key = %s LIMIT 1', (ws, rule, key))


def _fire_once(rule: str, key: str, txt: str, urgent: bool, d: str, data: dict, now: dt.datetime, ws: str) -> str:
    """Событие выпуска (взлёт, провал, всплеск, шортс) — одно сообщение за всё время, а не раз в сутки.
    18.12: «шортс выстрелил» пришёл вечером 17.12, а после полуночи по Софии (новый день — новый ключ) — второй раз утром."""
    if not _once(rule, key, ws):
        return 'dup'
    return _fire(rule, key, txt, urgent, d, data, now, ws)


def _event(out, rule: str, key: str, txt: str, short: str, d: str, data: dict, e: str, age: int, now: dt.datetime, ws: str) -> int:
    """Событие выпуска: out нет — своё сообщение сразу; out — список, из которого rule_wave соберёт одно (short — строка для него)."""
    if out is None:
        return int(_fire_once(rule, key, txt, True, d, data, now, ws) == 'sent')
    if _once(rule, key, ws):
        out.append({'rule': rule, 'key': key, 'txt': txt, 'short': short, 'd': d, 'data': data, 'e': e, 'age': age})
    return 0


def vs_usual(cm: dict, who: str = '', dat: str = '') -> str:
    """«×N к обычному…» — только если обычное не около нуля. Медиана < 10 → честно: «а обычно … набирает около N»
    (18.12: «×912 к обычному шортсу» при медиане 1 — число без смысла)."""
    med = float(cm.get('med') or 0)
    if cm.get('ratio') and med >= 10:
        r = float(cm['ratio'])
        return f"×{int(round(r)) if r >= 10 else f'{r:.1f}'.replace('.', ',')} к обычному{(' ' + dat) if dat else ''}"   # ×43, ×3,6
    return f"а обычно {who or 'выпуск'} к этому времени набирает около {int(round(med))}"


def _title(eid: str) -> str:
    r = db.q1("SELECT coalesce(script->>'yt_title', script->>'title', id) AS t FROM k_episodes WHERE id = %s", (eid,)) if db.table_exists('k_episodes') else None
    return (r or {}).get('t') or eid


def _young_eps(dirs: set, now: dt.datetime, ws: str, max_min: int) -> list:
    """[(направление, выпуск, время публикации, возраст мин)] — выпуски моложе max_min у направлений с алертами и ранними замерами."""
    out = []
    for d in dirs:
        if not on(d, ws):
            continue
        for e, t in _episodes(d, ws):
            age = (now - t).total_seconds() / 60
            if age > max_min:
                break
            if age >= 0:
                out.append((d, e, t, int(age)))
    return out


def rule_rise_fall(dirs: set, now: dt.datetime, ac: dict, ws: str) -> int:
    """4 — выпуск взлетает (1 / 3 / 6 ч, ≥ 1,8× и z > 3,5), 5 — проваливается (3 / 6 ч, ≤ 0,55×, z < −3,5, база ≥ 50). YouTube."""
    c, sent = cfg(ws), 0
    for d, e, t, age in _young_eps(dirs, now, ws, 420):
        own = _series([e], 'youtube', ws).get((e, ''))
        if not own:
            continue
        eps = _episodes(d, ws)
        ser = _series([x for x, _ in eps], 'youtube', ws)
        for k, a in AGES[:3]:
            if a > age:
                break
            cm = compare(value_at(own, a), peers_at(d, 'youtube', a, t, e, ws, c, eps, ser), c)
            if _is_up(cm, c) and cm['x'] >= float(c['up_min']):
                txt = (f"🚀 Выпуск взлетает: «{_title(e)}» — {int(cm['x'])} просмотров за {AGE_RU[k]}, {vs_usual(cm)} "
                       f"(медиана {int(cm['med'])} у {cm['n']} прошлых выпусков в том же возрасте).\n"
                       "Сейчас самое время: закрепи комментарий, сделай шортс из лучшего места, перепости.")
                sent += _fire_once('yt_rise', e, txt, True, d, {**cm, 'age': k}, now, ws) == 'sent'
                break
            if a >= 180 and _is_down(cm, c):
                txt = (f"📉 Выпуск проседает: «{_title(e)}» — {int(cm['x'])} просмотров за {AGE_RU[k]}, это ×{cm['ratio']} к обычному "
                       f"(медиана {int(cm['med'])}).\nЕщё можно сменить обложку или заголовок — первые часы решают.")
                sent += _fire_once('yt_fall', e, txt, True, d, {**cm, 'age': k}, now, ws) == 'sent'
                break
    return sent


def rule_day_rise(dirs: set, now: dt.datetime, ac: dict, ws: str, out: list | None = None) -> int:
    """4 за сутки (24.12) — выпуск взлетел: за 24 ч ≥ 5× медианы ровесников и не меньше 300 просмотров. YouTube. Без z: у молодого
    канала разброс такой, что 22.12 при ×44 вышло всего z = 3,74. Ключ общий с «взлетает» — об одном выпуске одно сообщение."""
    c, sent = cfg(ws), 0
    for d, e, t, age in _young_eps(dirs, now, ws, YOUNG + 420):
        own = _series([e], 'youtube', ws).get((e, '')) if age >= YOUNG else None
        cm = compare(value_at(own, YOUNG), peers_at(d, 'youtube', YOUNG, t, e, ws, c), c) if own else None
        if cm and cm['ratio'] and cm['ratio'] >= float(c['day_x']) and cm['x'] >= float(c['day_min']):
            num = f"{int(cm['x'])} просмотров за сутки, {vs_usual(cm)} (медиана {int(cm['med'])} у {cm['n']} прошлых выпусков)"
            todo = 'Ответь на свежие комментарии, закрепи свой и поставь этот выпуск в «Видео по теме» у шортсов.'
            sent += _event(out, 'yt_rise', e, f'🚀 Выпуск взлетел: «{_title(e)}» — {num}.\n{todo}', f'🚀 Выпуск взлетел: {num}. {todo}',
                           d, {**cm, 'age': 'h24'}, e, age, now, ws)
    return sent


def rule_social_spike(dirs: set, now: dt.datetime, ac: dict, ws: str, out: list | None = None) -> int:
    """9 — всплеск Facebook / Threads: просмотры ≥ 3× медианы ровесников площадки (и не меньше 400)."""
    c, sent = cfg(ws), 0
    for d, e, t, age in _young_eps(dirs, now, ws, YOUNG):
        eps = None
        for p in ('facebook', 'threads'):
            own = _series([e], p, ws).get((e, ''))
            if not own:
                continue
            eps = eps or _episodes(d, ws)
            ser = _series([x for x, _ in eps], p, ws)
            for k, a in reversed(AGES[:4]):
                if a > age:
                    continue
                cm = compare(value_at(own, a), peers_at(d, p, a, t, e, ws, c, eps, ser), c)
                if not cm:
                    continue   # в этом возрасте замеров нет — смотрим возраст помладше
                if cm['ratio'] and cm['ratio'] >= float(c['spike_x']) and cm['x'] >= float(c['spike_min']):
                    txt = (f"🔥 Всплеск в {PLAT_RU[p]}: «{_title(e)}» — {int(cm['x'])} просмотров за {AGE_RU[k]}, {vs_usual(cm, 'пост')}.\n"
                           "Отвечай в комментариях, пока пост на волне.")
                    short = (f"🔥 {PLAT_RU[p]}: {int(cm['x'])} просмотров за {AGE_RU[k]}, {vs_usual(cm, 'пост')}. "
                             'Отвечай в комментариях, пока пост на волне.')
                    sent += _event(out, 'social_spike', f'{e}:{p}', txt, short, d, {**cm, 'age': k}, e, age, now, ws)
                break
    return sent


def rule_short_hit(dirs: set, now: dt.datetime, ac: dict, ws: str, out: list | None = None) -> int:
    """10 — шортс выстрелил: ≥ 3× медианы шортсов в том же возрасте (и не меньше 300). Возраст 3 / 6 / 24 ч — первый час не судим."""
    c, sent = cfg(ws), 0
    ages = [x for x in AGES[:4] if x[1] >= int(c['short_from'])]
    for d, e, t, age in _young_eps(dirs, now, ws, YOUNG + 420):
        own = {item: pts for (eid, item), pts in _series([e], 'youtube_short', ws).items()}
        if not own:
            continue
        eps = _episodes(d, ws)
        ser = _series([x for x, _ in eps], 'youtube_short', ws)
        m = (db.q1('SELECT meta FROM k_episodes WHERE id = %s', (e,)) or {}).get('meta') or {}
        ids = m.get('yt_shorts') or {}
        names = {s.get('name'): f"«{s['title']}»" for s in (m.get('shorts') or []) if isinstance(s, dict) and s.get('title')}
        for item, pts in own.items():
            for k, a in reversed(ages):
                if a > age:
                    continue
                cm = compare(value_at(pts, a), peers_at(d, 'youtube_short', a, t, e, ws, c, eps, ser), c)
                if not cm:
                    continue
                if cm['ratio'] and cm['ratio'] >= float(c['short_x']) and cm['x'] >= float(c['short_min']):
                    who = names.get(item, item)
                    txt = (f"⚡ Шортс выстрелил: {who} из «{_title(e)}» — {int(cm['x'])} просмотров за {AGE_RU[k]}, "
                           f"{vs_usual(cm, 'шортс', 'шортсу')}.\nПоставь ему «Видео по теме» → полный выпуск: ссылки в комментариях и описании Shorts не нажимаются."
                           + (f"\nhttps://studio.youtube.com/video/{ids[item]}/edit" if ids.get(item) else ''))
                    short = (f"⚡ Шортс {who} выстрелил: {int(cm['x'])} просмотров за {AGE_RU[k]}, {vs_usual(cm, 'шортс', 'шортсу')}. "
                             'Поставь ему «Видео по теме» → полный выпуск.'
                             + (f"\nhttps://studio.youtube.com/video/{ids[item]}/edit" if ids.get(item) else ''))
                    sent += _event(out, 'short_hit', f'{e}:{item}', txt, short, d, {**cm, 'age': k}, e, age, now, ws)
                break
    return sent


def rule_short_closed(dirs: set, now: dt.datetime, ac: dict, ws: str, out: list | None = None) -> int:
    """17 — шортсы ещё закрыты (22.12, задача 69): через 2 часа после публикации выпуска — одно сообщение со ссылками, какие открыть."""
    c, sent = cfg(ws), 0
    after = int(c['closed_after'])
    for d, e, t, age in _young_eps(dirs, now, ws, YOUNG):
        if age < after:
            continue
        own = {item: pts for (_eid, item), pts in _series([e], 'youtube_short', ws).items()}
        shut = sorted(i for i, pts in own.items() if looks_closed(pts, after - 30))
        if not shut:
            continue
        m = (db.q1('SELECT meta FROM k_episodes WHERE id = %s', (e,)) or {}).get('meta') or {}
        ids = m.get('yt_shorts') or {}
        pub = (m.get('pub') or {}).get('shorts') or {}
        names = {str(x.get('name')): str(x.get('title') or '') for x in (m.get('shorts') or []) if isinstance(x, dict)}
        rows = [f"• {(pub.get(i) or {}).get('title') or names.get(i) or i}" + (f"\n  https://studio.youtube.com/video/{ids[i]}/edit" if ids.get(i) else '') for i in shut]
        base = sorted(max(v for _a, v in pts) for (eid, _i), pts in _series([x for x, _ in _episodes(d, ws)[:12]], 'youtube_short', ws).items()
                      if eid != e and pts and not looks_closed(pts) and max(a for a, _v in pts) >= 600)
        usual = f' Открытый обычно набирает около {int(statistics.median(base))} за сутки, закрытый — ноль.' if len(base) >= 3 else ''
        txt = (f"🔒 Шортсы ещё закрыты: {len(shut)} из {len(own)} у «{_title(e)}».{usual}\n"
               'Открой доступ в Творческой студии YouTube (с телефона тоже можно):\n' + '\n'.join(rows))
        short = (f"🔒 Закрыты шортсы: {len(shut)} из {len(own)}.{usual}\nОткрой доступ в Творческой студии YouTube:\n" + '\n'.join(rows))
        sent += _event(out, 'short_closed', e, txt, short, d, {'items': shut}, e, age, now, ws)
    return sent


def rule_wave(dirs: set, now: dt.datetime, ac: dict, ws: str) -> int:
    """9, 10, 17 и «взлетел за сутки» вместе (24.12, Главный план 9.1): не раньше чем через 2 часа после публикации — одно сообщение о
    выпуске: какие шортсы закрыты, взлёт, какой шортс выстрелил, где всплеск. Одно событие — его обычный текст. То, что случится
    позже, придёт отдельно, но каждое — один раз."""
    after = int(cfg(ws).get('wave_after') or 0)
    finders = (rule_short_closed, rule_day_rise, rule_short_hit, rule_social_spike)   # сначала то, что стоит ноль просмотров
    if not after:
        return sum(fn(dirs, now, ac, ws) for fn in finders)
    found: list = []
    errs = []
    for fn in finders:
        try:
            fn(dirs, now, ac, ws, found)
        except Exception as ex:   # noqa — одно правило с ошибкой не прячет остальные: сначала шлём найденное, потом говорим об ошибке
            errs.append(f'{fn.__name__}: {ex}')
    sent = 0
    for e in dict.fromkeys(x['e'] for x in found):
        ev = [x for x in found if x['e'] == e and x['age'] >= after]
        if len(ev) == 1:
            x = ev[0]
            sent += _fire_once(x['rule'], x['key'], x['txt'], True, x['d'], x['data'], now, ws) == 'sent'
        elif ev:
            txt = f'📣 «{_title(e)}»\n\n' + '\n\n'.join(x['short'] for x in ev)
            key = e + '|' + '+'.join(x['rule'] + x['key'][len(e):] for x in ev)   # другой набор событий — другое сообщение
            st = _fire('wave', key, txt, True, ev[0]['d'], {'events': [x['key'] for x in ev]}, now, ws)
            if st in ('sent', 'held'):
                for x in ev:
                    _fire(x['rule'], x['key'], x['txt'], False, x['d'], x['data'], now, ws)
            sent += st == 'sent'
    if errs:
        raise RuntimeError('; '.join(errs)[:300])
    return sent


def rule_day_total(dirs: set, now: dt.datetime, ac: dict, ws: str) -> int:
    """6 — итог суток вне «медиана ± 3,5 MAD» (на логарифме). Только запись."""
    c, n = cfg(ws), 0
    for d, e, t, age in _young_eps(dirs, now, ws, 2880):
        if age < 1440 or not _once('day_total', e, ws):
            continue
        own = _series([e], 'youtube', ws).get((e, ''))
        cm = compare(value_at(own or [], 1440), peers_at(d, 'youtube', 1440, t, e, ws, c), c)
        if cm and cm['z'] is not None and abs(cm['z']) > float(c['z']):
            n += _fire('day_total', e, f"Итог суток «{_title(e)}»: {int(cm['x'])} (×{cm['ratio']}, z {cm['z']})", False, d, cm, now, ws) == 'logged'
    return n


def _recent(d: str, now: dt.datetime, ws: str, c: dict, metric, lo_days: float, hi_days: float, rule: str) -> list:
    """Выпуски направления в окне [lo_days, hi_days] после публикации, у которых метрика уже есть и записи ещё не было:
    [(выпуск, значение, база — значения у других из последних 20)]."""
    eps = _episodes(d, ws)[:int(c['peers_n']) + 10]
    val = {}
    for e, t in eps:
        try:
            v = metric(e, t)
        except Exception as ex:   # noqa — у одного выпуска не посчиталось
            log.info('%s %s: %s', rule, e, ex)
            v = None
        if v is not None:
            val[e] = v
    out = []
    for e, t in eps:
        age = (now - t).total_seconds() / 86400
        if e in val and lo_days <= age <= hi_days and _once(rule, e, ws):
            base = [v for k, v in val.items() if k != e][:int(c['peers_n'])]
            if len(base) >= int(c['peers_min']):
                out.append((e, val[e], base))
    return out


def rule_ctr(dirs: set, now: dt.datetime, ac: dict, ws: str) -> int:
    """7 — CTR за первые 2 дня < 0,7× медианы 20 выпусков при ≥ 1000 показов. Только запись."""
    if not db.table_exists('studio_stats_yt'):
        return 0
    c, n = cfg(ws), 0

    def ctr2(e, t):
        rows = db.q("SELECT day, data FROM studio_stats_yt WHERE workspace_id = %s AND episode_id = %s AND kind = 'reach'", (ws, e))
        pub = t.astimezone(dt.timezone.utc).date()
        w = [r['data'] for r in rows if 0 <= (r['day'] - pub).days < 2]
        imp = sum(int(x.get('impressions') or 0) for x in w)
        return sum(int(x.get('impressions') or 0) * float(x.get('ctr') or 0) for x in w) / imp if imp >= int(c['ctr_impr']) else None
    for d in dirs:
        for e, v, base in _recent(d, now, ws, c, ctr2, 2, 10, 'ctr_low'):
            if v < float(c['ctr_x']) * statistics.median(base):
                n += _fire('ctr_low', e, f"CTR «{_title(e)}» за 2 дня {v:.1%} — ниже 0,7× медианы {statistics.median(base):.1%}",
                           False, d, {'ctr': v}, now, ws) == 'logged'
    return n


def rule_hook(dirs: set, now: dt.datetime, ac: dict, ws: str) -> int:
    """8 — слабый крючок: доля зрителей на 3-й точке кривой ниже 10-го процентиля последних 20. Только запись."""
    if not db.table_exists('studio_stats_yt'):
        return 0
    c, n = cfg(ws), 0

    def p3(e, t):
        r = db.q1("SELECT data FROM studio_stats_yt WHERE workspace_id = %s AND episode_id = %s AND kind = 'retention' ORDER BY day DESC LIMIT 1", (ws, e))
        cur = ((r or {}).get('data') or {}).get('curve') or []
        return cur[2][1] if len(cur) >= 3 else None
    for d in dirs:
        for e, v, base in _recent(d, now, ws, c, p3, 1, 10, 'hook_weak'):
            b = sorted(base)
            if v < b[max(0, int(len(b) * 0.1) - 1)]:
                n += _fire('hook_weak', e, f"Слабый крючок «{_title(e)}»: на 3-й точке {v:.0%} (хуже прошлых)", False, d, {'p3': v}, now, ws) == 'logged'
    return n


def rule_unsubs(dirs: set, now: dt.datetime, ac: dict, ws: str) -> int:
    """11 — подписчиков стало меньше, чем вчера. Только запись."""
    from .alerts import TZ
    if not db.table_exists('studio_followers'):
        return 0
    n, today = 0, now.astimezone(TZ).date()
    for r in db.q("SELECT a.direction_id, a.platform, a.followers AS t, b.followers AS y FROM studio_followers a JOIN studio_followers b "
                  "ON b.workspace_id = a.workspace_id AND b.direction_id = a.direction_id AND b.platform = a.platform AND b.day = a.day - 1 "
                  "WHERE a.workspace_id = %s AND a.day = %s AND a.followers IS NOT NULL AND b.followers IS NOT NULL AND a.followers < b.followers",
                  (ws, today)):
        if r['direction_id'] in dirs:
            n += _fire('unsubs', f"{r['direction_id']}:{r['platform']}", f"{r['platform']}: подписчиков {r['y']} → {r['t']}", False,
                       r['direction_id'], {'from': r['y'], 'to': r['t']}, now, ws) == 'logged'
    return n


def rule_cost(dirs: set, now: dt.datetime, ac: dict, ws: str) -> int:
    """13 — расходы ИИ на выпуск > 2× медианы последних 20. Только запись."""
    if not db.table_exists('studio_costs') or not db.table_exists('k_episodes'):
        return 0
    c, n = cfg(ws), 0

    def usd(e, t):
        r = db.q1("SELECT meta->>'script_id' AS sid FROM k_episodes WHERE id = %s", (e,)) or {}
        u = (db.q1('SELECT coalesce(sum(usd), 0)::float AS u FROM studio_costs WHERE episode_id = ANY(%s)',
                   ([x for x in (e, r.get('sid')) if x],)) or {}).get('u')
        return u or None
    for d in dirs:
        for e, v, base in _recent(d, now, ws, c, usd, 0, 3, 'cost_high'):
            if v > float(c['cost_x']) * statistics.median(base):
                n += _fire('cost_high', e, f"Стоимость ИИ «{_title(e)}» ${v:.2f} — больше 2× медианы ${statistics.median(base):.2f}",
                           False, d, {'usd': v}, now, ws) == 'logged'
    return n


RULES = [('4/5 взлёт и провал', rule_rise_fall), ('9/10/17 первые сутки выпуска', rule_wave)]
SLOW = [('6 итог суток', rule_day_total), ('7 CTR', rule_ctr), ('8 крючок', rule_hook), ('11 отписки', rule_unsubs), ('13 стоимость', rule_cost)]
# SLOW — только запись в таблицу, без Telegram: проверяются раз в час (alerts.run_once)


# ---------- в месячный пакет ----------
def pack_fields(eid: str, ws: str = config.WORKSPACE) -> dict:
    """yt_h1_views, yt_h3_views, yt_h6_views, yt_h24_views и yt_h24_x (× ровесников на 24 ч) — для monthpack._one."""
    try:
        v = vs_peers(eid, ws) or {}
    except Exception as e:   # noqa
        log.warning('ровесники %s: %s', eid, e)
        return {}
    ages = ((v.get('platforms') or {}).get('youtube') or {}).get('ages') or {}
    out = {f'yt_{k}_views': (ages.get(k) or {}).get('x') for k in ('h1', 'h3', 'h6', 'h24')}
    out['yt_h24_x'] = (ages.get('h24') or {}).get('ratio')
    return out
