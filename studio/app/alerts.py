"""Алерты в Telegram (Аналитик, шаг 1 — 10.12; задание docs/АНАЛИТИК/01_АЛЕРТЫ_ОСНОВА.md).

Решение Алекса 10.12: «каждый вечер драконить отчётами не нужно — только в редких и важных случаях, главное, чтобы работало».
Поэтому вечерней сводки НЕТ. В Telegram уходит только срочное: что-то сломалось или требует действия прямо сейчас.
Несрочное (итог суток, CTR, крючок, отписки, стоимость — шаг 2) только записывается в таблицу studio_alerts: его берут месячный
отчёт (шаг 3) и команды бота (шаг 10), в Telegram оно само не приходит.

fire(rule, key, text, urgent) — одно правило по одному ключу не чаще раза в сутки (день по Софии), а с 24.12 — и не раньше чем через
20 часов: 19.12 «копия не делалась» пришло в 17:29 и ещё раз сразу после полуночи. Срочное — сразу в Telegram
через db.notify; ночью (00:00–07:00 по Софии) копится и приходит одним сообщением утром, кроме «не опубликовалось».
С 4-го срочного за день в сообщении — подсказка «много — поднять пороги?» (норма 0–2 в день).

Правила шага 1 (все срочные):
  1  not_published  — выпуск ушёл на публикацию, прошло 15 мин, а ссылки на какую-то площадку нет;
  2  collect_broken — n8n-сбор (К8, К8-Р, К8-Б) упал 2 раза подряд; нет свежих чисел 26 ч; отчёт CTR не приходил 72 ч
                      (только если раньше приходил); ошибка токена Facebook / Threads / Instagram держится 2 ч;
  3  yt_quota       — квота YouTube Data API за сутки (по Тихоокеанскому времени) больше 80 %: загрузки — 100 в день отдельным счётом
                      (с 06.2026; раньше ролик стоил 1600 единиц из 10 000), всё остальное — 10 000 единиц;
  14 montage_bad    — после сборки не встало больше 20 % вставок (до публикации, ссылка на экран сомнительных).
     Сомнительные места отдельно не шлём: их число уже есть в сообщении превью К5 (у новостей обычно 5–10 — был бы спам).
  15 pulse_preview / pulse_publish — «пульс» выпуска (18.12, Главный план 3, переключатель fx_pulse, вкл. у новостей):
                      сегодня есть сценарий или запись, а превью нет к 16:00 — «стоит на шаге X»; превью есть, но не опубликовано
                      к 17:00 (или монтаж всё ещё идёт) — второе сообщение. Монтаж меньше часа без ошибки — норма, ждём; превью готово
                      меньше 45 минут (pulse_look_min) — тоже ждём.
                      Каждое — раз в день; часы и «норма» — 'alerts:cfg' pulse_*_h, pulse_grace_min.
  16 copies         — копии сервера (18.12, Главный план 4.2, hostbackup.py): копии процессов n8n или секретов нет больше 30 ч
                      (секретов — только когда ключ копий создан) или она не ушла в Telegram за 6 ч. Ночью копится до утра.
  17 short_closed   — шортсы ещё закрыты (22.12, peers.py): через 2 ч после публикации выпуска у шортса 0–2 просмотра — YouTube
                      держит загрузки через API закрытыми, открывает Алекс. Одно сообщение на выпуск со ссылками, что открыть.
  wave              — одно сообщение о выпуске (24.12, Главный план 9.1, peers.rule_wave): закрытые шортсы, взлёт за сутки, шортс и
                      всплеск вместе, не раньше чем через 2 часа после публикации.

Переключатель «Алерты в Telegram» (fx_alerts) у направления. Выключен у всех — ничего не проверяется и не шлётся.
Ошибка в одном правиле — запись в лог, остальные правила работают. Пороги — studio_settings 'alerts:cfg' (без правки кода).
"""
import datetime as dt
import logging
import time
from zoneinfo import ZoneInfo

from . import config, db

log = logging.getLogger('studio.alerts')
TZ = ZoneInfo('Europe/Sofia')
PT = ZoneInfo('America/Los_Angeles')   # квота YouTube сбрасывается в полночь по Тихоокеанскому времени

DEFAULTS = {
    'quiet_from': 0, 'quiet_to': 7,                  # тишина ночью, часы по Софии
    'urgent_warn': 3,                                # больше 3 срочных за день — подсказка поднять пороги
    'repeat_h': 20,                                  # одно и то же — не чаще: новый день не повод повторить через 15 минут
    'pub_wait_min': 15, 'pub_max_h': 48,             # «не опубликовалось»: ждём 15 мин, старше 48 ч не смотрим
    'collect_wfs': ['Ap1dkyGC7V8tSNRu', 'MZ4I9BOoHeBnYWk7', 'DHw51MX7j19PgNND'],   # К8, К8-Р, К8-Б (ранние просмотры)
    'early_wf': '',
    'daily_stale_h': 26, 'reach_stale_h': 72, 'token_err_h': 2,
    'quota_units': 10000, 'quota_share': 0.8, 'quota_uploads': 100, 'quota_thumb': 50, 'quota_captions': 400, 'quota_reads': 300,
    'missed_share': 0.2, 'missed_min_total': 5,
    'pulse_preview_h': 16, 'pulse_publish_h': 17, 'pulse_until_h': 22,   # «пульс»: часы по Софии; позже pulse_until_h не шлём
    'pulse_grace_min': 60,   # запись монтируется меньше часа и без ошибки — это норма, «пульс» ждёт, а не шлёт
    'pulse_look_min': 45,    # 02.01.27: превью готово меньше 45 минут назад — человек его ещё смотрит (28.12 «не опубликован» пришло через минуту после превью)
    'copies_stale_h': 30, 'copies_unsent_h': 6,   # 16 копии сервера (18.12, Главный план 4.2)
}
PLAT_NAME = {'youtube': 'YouTube', 'facebook': 'Facebook', 'threads': 'Threads', 'instagram': 'Instagram', 'telegram': 'Telegram'}
PUB_S = ('publish_requested', 'publishing', 'published')   # 'partial' — «Готов частично», это ещё проверка, не публикация

SCHEMA = """
CREATE TABLE IF NOT EXISTS studio_alerts (
  id BIGSERIAL PRIMARY KEY, workspace_id TEXT NOT NULL DEFAULT 'main', rule TEXT NOT NULL, key TEXT NOT NULL, day DATE NOT NULL,
  direction_id TEXT, text TEXT NOT NULL, urgent BOOLEAN NOT NULL DEFAULT TRUE, held BOOLEAN NOT NULL DEFAULT FALSE,
  sent_at TIMESTAMPTZ, data JSONB NOT NULL DEFAULT '{}'::jsonb, at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (workspace_id, rule, key, day));
CREATE INDEX IF NOT EXISTS studio_alerts_at ON studio_alerts (workspace_id, at DESC);
"""
_READY = False
_FIRST_BAD: dict = {}   # когда впервые увидели сбой (для «держится 2 ч»); после перезапуска считаем заново
_LAST_SLOW: dict = {}   # когда последний раз проверяли «только запись» (раз в час)


def ensure() -> None:
    global _READY
    if not _READY:
        if not db.table_exists('studio_alerts'):
            db.x(SCHEMA)
        _READY = True


def cfg(ws: str = config.WORKSPACE) -> dict:
    c = dict(DEFAULTS)
    try:
        c.update(db.get_setting('alerts:cfg', {}, ws) or {})
    except Exception:   # noqa — настройки не прочитались: пороги по умолчанию
        pass
    return c


def now_utc() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _ts(v) -> dt.datetime | None:
    if not v:
        return None
    if isinstance(v, dt.datetime):
        return v if v.tzinfo else v.replace(tzinfo=dt.timezone.utc)
    try:
        t = dt.datetime.fromisoformat(str(v).replace('Z', '+00:00'))
        return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None


def quiet(now: dt.datetime, c: dict) -> bool:
    h = now.astimezone(TZ).hour
    a, b = int(c['quiet_from']), int(c['quiet_to'])
    return (a <= h < b) if a <= b else (h >= a or h < b)


def flag_dirs(ws: str = config.WORKSPACE) -> set:
    """Направления, у которых включён переключатель «Алерты в Telegram»."""
    if not db.table_exists('studio_directions'):
        return set()
    try:
        return {r['id'] for r in db.q("SELECT id FROM studio_directions WHERE workspace_id = %s AND fx_alerts = 'TRUE'", (ws,))}
    except Exception:   # noqa — колонки ещё нет (старая база): выключено
        return set()


def _link(eid: str, check: bool = False) -> str:
    if not config.PUBLIC_URL:
        return ''
    return f"\n{config.PUBLIC_URL}/#/episodes?ep={eid}" + ('&check=1' if check else '')


# ---------- отправка ----------
def fire(rule: str, key: str, text: str, urgent: bool = True, direction: str = '', data: dict | None = None,
         now: dt.datetime | None = None, ws: str = config.WORKSPACE) -> str:
    """Записать сработавшее правило. Возвращает: sent — ушло в Telegram, held — ночь, придёт утром, logged — несрочное
    (только запись), dup — это правило по этому ключу сегодня уже было."""
    ensure()
    now = now or now_utc()
    c = cfg(ws)
    day = now.astimezone(TZ).date()
    if db.q1('SELECT 1 AS x FROM studio_alerts WHERE workspace_id = %s AND rule = %s AND key = %s AND at > %s AND at <= %s LIMIT 1',
             (ws, rule, str(key)[:300], now - dt.timedelta(hours=float(c['repeat_h'])), now)):
        return 'dup'
    row = db.q1("INSERT INTO studio_alerts (workspace_id, rule, key, day, direction_id, text, urgent, data, at) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (workspace_id, rule, key, day) DO NOTHING RETURNING id",
                (ws, rule, str(key)[:300], day, direction or None, text[:3500], bool(urgent), db.Jsonb(data or {}), now))
    if not row:
        return 'dup'
    if not urgent:
        return 'logged'
    if quiet(now, c) and rule != 'not_published':
        db.x('UPDATE studio_alerts SET held = TRUE WHERE id = %s', (row['id'],))
        return 'held'
    n = db.q1("SELECT count(*)::int AS n FROM studio_alerts WHERE workspace_id = %s AND day = %s AND urgent AND sent_at IS NOT NULL",
              (ws, day))['n']
    if n == int(c['urgent_warn']):   # это 4-е срочное за день — один раз подсказываем
        text += f"\n\n(сегодня это уже {n + 1}-е срочное. Если часто — скажи Claude «подними пороги алертов».)"
    db.notify(text, 'alert', ws)
    db.x('UPDATE studio_alerts SET sent_at = %s WHERE id = %s', (now, row['id']))
    return 'sent'


def flush_held(now: dt.datetime | None = None, ws: str = config.WORKSPACE) -> int:
    """Утро: всё срочное, что накопилось ночью, — одним сообщением."""
    ensure()
    now = now or now_utc()
    if quiet(now, cfg(ws)):
        return 0
    rows = db.q("SELECT id, text FROM studio_alerts WHERE workspace_id = %s AND held AND sent_at IS NULL AND at > %s ORDER BY at",
                (ws, now - dt.timedelta(hours=24)))
    if not rows:
        return 0
    body = rows[0]['text'] if len(rows) == 1 else '🌅 За ночь:\n\n' + '\n\n'.join(r['text'] for r in rows)
    db.notify(body[:3900], 'alert', ws)
    db.x('UPDATE studio_alerts SET sent_at = %s WHERE id = ANY(%s)', (now, [r['id'] for r in rows]))
    return len(rows)


def recent(days: int = 7, ws: str = config.WORKSPACE) -> list:
    """Что срабатывало (для Студии, бота и подстройки порогов на шаге 10)."""
    ensure()
    rows = db.q("SELECT rule, key, day, direction_id, text, urgent, held, sent_at, at FROM studio_alerts WHERE workspace_id = %s AND at > %s "
                "ORDER BY at DESC LIMIT 300", (ws, now_utc() - dt.timedelta(days=max(1, min(int(days), 90)))))
    return [{**r, 'day': r['day'].isoformat(), 'sent_at': r['sent_at'].isoformat() if r.get('sent_at') else None,
             'at': r['at'].isoformat()} for r in rows]


def _persist(key: str, bad: bool, hours: float, now: dt.datetime) -> bool:
    """Сбой держится дольше hours (не разовая осечка)."""
    if not bad:
        _FIRST_BAD.pop(key, None)
        return False
    first = _FIRST_BAD.setdefault(key, now)
    return now - first >= dt.timedelta(hours=hours)


# ---------- правило 1: не опубликовалось ----------
def _pub_start(m: dict) -> dt.datetime | None:
    """Когда выпуск ушёл на публикацию: первая отметка публикации в истории статусов, кнопка «Опубликовать везде» или расписание."""
    ts = [_ts(x.get('at')) for x in (m.get('timeline') or []) if isinstance(x, dict) and x.get('s') in PUB_S]
    pa = m.get('publish_all') if isinstance(m.get('publish_all'), dict) else {}
    ts += [_ts(pa.get('at')), _ts(m.get('publish_at_fired'))]
    ts = [t for t in ts if t]
    return min(ts) if ts else None


def _expected(r: dict, ws: str) -> list:
    """Куда выпуск должен был выйти: YouTube (если включён у направления) + площадки, что заказаны кнопкой или включены у направления."""
    from . import meta
    m = r.get('meta') or {}
    want = []
    try:
        if meta._yt_on(r['id'], ws):
            want.append('youtube')
    except Exception:   # noqa
        pass
    pa = m.get('publish_all') if isinstance(m.get('publish_all'), dict) else {}
    if isinstance(pa.get('targets'), list):
        soc = [k for k in pa['targets'] if k in meta.SOCIAL]
    elif isinstance(m.get('social_targets'), list) and m['social_targets']:
        soc = [k for k in m['social_targets'] if k in meta.SOCIAL]
    else:
        try:
            soc = meta.flag_targets(r['id'], ws)
        except Exception:   # noqa
            soc = []
    return want + [k for k in meta.SOCIAL if k in soc]


def rule_not_published(dirs: set, now: dt.datetime, c: dict, ws: str) -> int:
    from . import meta
    if not db.table_exists('k_episodes'):
        return 0
    n = 0
    rows = db.q("SELECT id, direction_id, status, youtube_id, meta, coalesce(script->>'yt_title', script->>'title', id) AS title FROM k_episodes "
                "WHERE (status = ANY(%s) OR meta ? 'publish_at_fired' OR meta ? 'publish_all') AND updated_at > %s",
                (list(PUB_S), now - dt.timedelta(hours=int(c['pub_max_h']) + 24)))
    for r in rows:
        if (r.get('direction_id') or 'news') not in dirs:
            continue
        m = r.get('meta') or {}
        t0 = _pub_start(m)
        if not t0:
            continue
        age = (now - t0).total_seconds() / 60
        if age < int(c['pub_wait_min']) or age > int(c['pub_max_h']) * 60:
            continue
        if m.get('social_pending') and (now - (_ts(m.get('social_requested_at')) or now)).total_seconds() < 1800:
            continue   # очередь соцсетей ещё работает (у неё свои 3 попытки и своё сообщение) — ждём до 30 мин
        miss = []
        for k in _expected(r, ws):
            ok = bool(r.get('youtube_id')) if k == 'youtube' else meta._done(k, m)
            if not ok:
                miss.append(k)
        if not miss:
            continue
        names = ', '.join(PLAT_NAME.get(k, k) for k in miss)
        txt = (f"🚨 Не опубликовалось: «{r['title']}» — нет на: {names} (прошло {int(age)} мин).\n"
               f"Студия → выпуск → «Опубликовать везде» докинет недостающее (вышедшее второй раз не уйдёт)." + _link(r['id']))
        if fire('not_published', f"{r['id']}:{','.join(miss)}", txt, True, r.get('direction_id') or 'news', {'missing': miss}, now, ws) == 'sent':
            n += 1
    return n


# ---------- правило 2: сбор сломан ----------
def rule_collect_broken(dirs: set, now: dt.datetime, c: dict, ws: str) -> int:
    from . import n8n
    out = 0
    wfs = list(c.get('collect_wfs') or []) + ([c['early_wf']] if c.get('early_wf') else [])
    for wf in wfs:
        try:
            runs = (n8n.executions(limit=2, workflow_id=wf).get('data') or [])[:2]
        except Exception as e:   # noqa — n8n не ответил: это не «сбор сломан», а n8n недоступен (о нём пишет hostwatch)
            log.info('алерты: n8n %s не ответил: %s', wf, e)
            continue
        if len(runs) == 2 and all(x.get('status') in ('error', 'crashed') for x in runs):
            name = n8n.workflow_name(wf)
            txt = (f"🚨 Сбор статистики сломан: «{name}» упал 2 раза подряд.\nЧисла выпусков сейчас не обновляются. "
                   f"Напиши Claude: «посмотри, почему упал {name.split(' ')[0]}».")
            out += fire('collect_broken', f'wf:{wf}', txt, True, '', {'workflow': wf}, now, ws) == 'sent'
    # нет свежих чисел вообще (ни YouTube из n8n, ни Facebook / Threads из Студии)
    if db.table_exists('studio_stats_daily') and db.table_exists('k_episodes'):
        has_pub = db.q1("SELECT 1 AS x FROM k_episodes WHERE status IN ('published', 'partial') AND updated_at > %s LIMIT 1",
                        (now - dt.timedelta(days=30),))
        last = (db.q1('SELECT max(at) AS t FROM studio_stats_daily WHERE workspace_id = %s', (ws,)) or {}).get('t')
        if has_pub and last and now - last > dt.timedelta(hours=int(c['daily_stale_h'])):
            h = int((now - last).total_seconds() // 3600)
            txt = f"🚨 Статистика не обновлялась {h} ч: ни одной свежей цифры по выпускам. Напиши Claude: «почему стоит сбор статистики»."
            out += fire('collect_broken', 'daily_stale', txt, True, '', {'hours': h}, now, ws) == 'sent'
    # отчёт CTR обложки (Reporting API): раньше приходил, а теперь нет 72 ч — по направлениям
    if db.table_exists('studio_stats_yt'):
        rows = db.q("SELECT coalesce(e.direction_id, a.direction_id, 'news') AS d, max(y.at) AS t FROM studio_stats_yt y "
                    "LEFT JOIN k_episodes e ON e.id = y.episode_id LEFT JOIN studio_stats_eps a ON a.episode_id = y.episode_id "
                    "WHERE y.workspace_id = %s AND y.kind = 'reach' GROUP BY 1", (ws,)) if db.table_exists('k_episodes') else []
        for r in rows:
            if r['d'] in dirs and r.get('t') and now - r['t'] > dt.timedelta(hours=int(c['reach_stale_h'])):
                txt = (f"🚨 CTR обложки не приходит {int((now - r['t']).total_seconds() // 3600)} ч (направление {r['d']}). "
                       "Обычно это вход YouTube в n8n или выключенный Reporting API. Напиши Claude: «почему не приходит CTR».")
                out += fire('collect_broken', f"reach:{r['d']}", txt, True, r['d'], {}, now, ws) == 'sent'
    # ошибка токена Meta (подписчики Facebook / Threads / Instagram не читаются) держится 2 ч
    if db.table_exists('studio_followers'):
        bad = {(r['direction_id'], r['platform']): r['err'] for r in db.q(
            "SELECT direction_id, platform, err FROM studio_followers WHERE workspace_id = %s AND day = %s "
            "AND platform IN ('facebook', 'threads', 'instagram') AND coalesce(err, '') <> ''", (ws, now.astimezone(TZ).date()))}
        for d in dirs:
            for p in ('facebook', 'threads', 'instagram'):
                err = bad.get((d, p))
                if _persist(f'tok:{d}:{p}', bool(err), float(c['token_err_h']), now):
                    txt = (f"🚨 {PLAT_NAME[p]} ({d}): Студия не может читать статистику — {str(err)[:200]}\n"
                           "Чаще всего нужен новый вход: Студия → Подключения → переподключить.")
                    out += fire('collect_broken', f'tok:{d}:{p}', txt, True, d, {}, now, ws) == 'sent'
    return out


# ---------- правило 3: квота YouTube ----------
def quota_estimate(now: dt.datetime, c: dict, ws: str = config.WORKSPACE) -> dict:
    """Оценка расхода квоты YouTube Data API за текущие сутки (по Тихоокеанскому времени), отдельно на каждый вход YouTube
    (у каждого свой проект Google). 28.12 (задача 96): загрузки YouTube считает отдельно — 100 роликов в день, а не 1600 единиц за каждый: день с двумя
    выпусками и шортсами давал ложное «8800 из 10 000». Единицы — на остальное: обложка 50, субтитры 400, чтения статистики ≈ 300."""
    if not db.table_exists('k_episodes') or not db.table_exists('studio_directions'):
        return {}
    start = now.astimezone(PT).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(dt.timezone.utc)
    dirs = {r['id']: r for r in db.q("SELECT id, coalesce(to_jsonb(d)->>'yt_credential_id', '') AS cred, "
                                     "coalesce(to_jsonb(d)->>'fx_yt_captions', 'FALSE') AS caps FROM studio_directions d WHERE workspace_id = %s", (ws,))}
    out: dict = {}
    for r in db.q("SELECT id, direction_id, youtube_id, meta FROM k_episodes WHERE youtube_id IS NOT NULL AND youtube_id <> '' AND updated_at > %s",
                  (start - dt.timedelta(hours=2),)):
        m = r.get('meta') or {}
        tl = [t for t in (_ts(x.get('at')) for x in (m.get('timeline') or []) if isinstance(x, dict) and x.get('s') == 'published') if t]
        t = min(tl) if tl else _pub_start(m)
        if not t or t < start:
            continue
        d = dirs.get(r.get('direction_id') or 'news') or {}
        cred = d.get('cred') or 'news'
        shorts = len([v for v in (m.get('yt_shorts') or {}).values() if v])
        units = int(c['quota_thumb'])
        if str(d.get('caps') or '').upper() == 'TRUE':
            units += int(c['quota_captions'])
        o = out.setdefault(cred, {'units': int(c['quota_reads']), 'uploads': 0, 'episodes': []})
        o['units'] += units
        o['uploads'] += 1 + shorts
        o['episodes'].append(r['id'])
    return out


def rule_quota(dirs: set, now: dt.datetime, c: dict, ws: str) -> int:
    out = 0
    lim, ups = int(c['quota_units']) * float(c['quota_share']), int(c['quota_uploads']) * float(c['quota_share'])
    day = now.astimezone(PT).date().isoformat()
    for cred, o in quota_estimate(now, c, ws).items():
        if o['units'] > lim or o['uploads'] > ups:
            much = f"загружено {o['uploads']} роликов из {int(c['quota_uploads'])}" if o['uploads'] > ups else f"потрачено примерно {o['units']} из {int(c['quota_units'])} единиц"
            txt = (f"⚠️ Квота YouTube: сегодня {much} ({len(o['episodes'])} выпуск(а) с шортсами). Ещё одна загрузка может не пройти до 10:00 по Софии "
                   "(сброс квоты). Если нужно — публикуй главное, шортсы позже.")
            out += fire('yt_quota', f'{cred}:{day}', txt, True, '', o, now, ws) == 'sent'
    return out


# ---------- правило 14: брак монтажа ----------
def rule_montage_bad(dirs: set, now: dt.datetime, c: dict, ws: str) -> int:
    if not db.table_exists('k_episodes'):
        return 0
    out = 0
    for r in db.q("SELECT id, direction_id, meta, coalesce(script->>'yt_title', script->>'title', id) AS title FROM k_episodes "
                  "WHERE status IN ('preview_ready', 'partial') AND (youtube_id IS NULL OR youtube_id = '') AND meta ? 'insert_log' "
                  "AND updated_at > %s", (now - dt.timedelta(hours=48),)):
        if (r.get('direction_id') or 'news') not in dirs:
            continue
        il = (r.get('meta') or {}).get('insert_log') or {}
        try:
            total, placed = int(il.get('total') or 0), int(il.get('placed') or 0)
        except (TypeError, ValueError):
            continue
        if total < int(c['missed_min_total']):
            continue
        miss = total - placed
        if miss / total > float(c['missed_share']):
            txt = (f"🎞 Брак монтажа: «{r['title']}» — не встали {miss} из {total} вставок ({round(100 * miss / total)} %). "
                   "Посмотри до публикации; «🔁 Переделать вставки» на странице выпуска." + _link(r['id'], True))
            out += fire('montage_bad', f"{r['id']}:{il.get('at') or ''}", txt, True, r.get('direction_id') or 'news',
                        {'total': total, 'placed': placed}, now, ws) == 'sent'
    return out


# ---------- правило 15: «пульс» выпуска (18.12, Главный план 3) ----------
PREVIEW_S = ('preview_ready', 'partial') + PUB_S


def pulse_dirs(ws: str = config.WORKSPACE) -> set:
    """Направления с переключателем «Пульс выпуска» (fx_pulse)."""
    try:
        return {r['id'] for r in db.q("SELECT id FROM studio_directions d WHERE workspace_id = %s "
                                      "AND coalesce(to_jsonb(d)->>'fx_pulse', 'FALSE') = 'TRUE'", (ws,))}
    except Exception:   # noqa — колонки ещё нет: выключено
        return set()


def _fired(rule: str, key: str, day, ws: str) -> bool:
    return bool(db.q1('SELECT 1 AS x FROM studio_alerts WHERE workspace_id = %s AND rule = %s AND key = %s AND day = %s', (ws, rule, key, day)))


def _hm(t: dt.datetime | None) -> str:
    return t.astimezone(TZ).strftime('%H:%M') if t else '?'


def _ago(now: dt.datetime, t: dt.datetime | None) -> str:
    if not t:
        return ''
    m = max(0, int((now - t).total_seconds() // 60))
    return '%d мин' % m if m < 60 else '%d ч %02d мин' % (m // 60, m % 60)


def _t_status(m: dict, statuses) -> dt.datetime | None:
    ts = [_ts(x.get('at')) for x in (m.get('timeline') or []) if isinstance(x, dict) and x.get('s') in statuses]
    ts = [t for t in ts if t]
    return min(ts) if ts else None


def _step(r: dict) -> str:
    """Где стоит запись — словами: из «Хода выпуска» (тот же текст, что сверху Студии), а нет его — по статусу."""
    m = r.get('meta') or {}
    if r['status'] == 'error':
        return 'монтаж упал' + (': ' + str(m.get('fail'))[:200] if m.get('fail') else '')
    try:
        from . import live
        it = next((x for x in (live.snapshot().get('items') or []) if x.get('id') == r['id']), None)
        if it and it.get('head'):
            pct = (' — %d %%' % int(it['pct'])) if it.get('pct') is not None and it.get('state') == 'run' else ''
            eta = (', осталось ≈ %d мин' % max(1, int(it['eta']) // 60)) if it.get('eta') else ''
            return str(it['head']) + pct + eta
    except Exception as e:   # noqa — «Ход выпуска» не ответил: хватит статуса
        log.info('пульс: ход выпуска: %s', e)
    from .services import STATUS
    return STATUS.get(r['status'], r['status'] or '?')


def rule_pulse(dirs: set, now: dt.datetime, c: dict, ws: str) -> int:
    """Сегодня есть сценарий или запись, а превью нет к 16:00 → «стоит на шаге X»; к 17:00 не опубликовано → второе сообщение."""
    if not db.table_exists('k_episodes'):
        return 0
    loc = now.astimezone(TZ)
    h_prev, h_pub, h_end = int(c['pulse_preview_h']), int(c['pulse_publish_h']), int(c['pulse_until_h'])
    if not (h_prev <= loc.hour < h_end):
        return 0
    pd = pulse_dirs(ws)
    if not pd:
        return 0
    day = loc.date()
    start = loc.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(dt.timezone.utc)
    out = 0
    for d in sorted(pd):
        k_prev, k_pub = f'{d}:{day}', f'{d}:{day}'
        need_prev, need_pub = not _fired('pulse_preview', k_prev, day, ws), loc.hour >= h_pub and not _fired('pulse_publish', k_pub, day, ws)
        if not need_prev and not need_pub:
            continue
        scripts = db.q("SELECT id, status, coalesce(script->>'yt_title', script->>'title', topic, id) AS title FROM k_episodes "
                       "WHERE direction_id = %s AND mode = ANY(%s) AND created_at >= %s AND coalesce(status, '') NOT IN ('cancelled', 'superseded') "
                       "ORDER BY created_at DESC", (d, ['sources', 'topic'], start - dt.timedelta(hours=2)))
        recs = db.q("""SELECT e.id, e.status, e.meta, e.created_at,
                              coalesce(e.script->>'yt_title', s.script->>'yt_title', s.script->>'title', e.topic, e.id) AS title
                       FROM k_episodes e LEFT JOIN k_episodes s ON s.id = e.meta->>'script_id'
                       WHERE e.direction_id = %s AND e.mode = 'rec' AND e.created_at >= %s
                         AND coalesce(e.status, '') NOT IN ('cancelled', 'superseded') ORDER BY e.created_at DESC""", (d, start))
        if not scripts and not recs:
            continue   # сегодня выпуска не было в планах (нет ни сценария, ни записи) — молчим
        prev = [r for r in recs if r['status'] in PREVIEW_S]
        pub = [r for r in recs if r['status'] in PUB_S]
        last = recs[0] if recs else None
        # запись монтируется меньше pulse_grace_min и без ошибки — норма: ждём следующей проверки (раз в 5 мин), а не шлём
        busy = bool(last) and last['status'] != 'error' and not prev and \
            (now - (_ts(last.get('created_at')) or now)) < dt.timedelta(minutes=int(c['pulse_grace_min']))
        if need_prev and not prev and not busy:
            if not last:
                txt = (f"⏰ {h_prev}:00 — превью сегодняшнего выпуска ещё нет: сценарий готов, записи пока нет.\n"
                       "Если пишешь позже — всё в порядке, это просто напоминание." + _link(scripts[0]['id']))
            else:
                t_rec = _ts(last.get('created_at'))
                txt = (f"⏰ {h_prev}:00 — превью ещё нет: «{last['title']}» стоит на шаге «{_step(last)}» "
                       f"(запись пришла в {_hm(t_rec)}, прошло {_ago(now, t_rec)})." + _link(last['id']))
            out += fire('pulse_preview', k_prev, txt, True, d, {'episode': last['id'] if last else ''}, now, ws) == 'sent'
        if need_pub and not pub:
            if prev:
                r = prev[0]
                t_p = _t_status(r.get('meta') or {}, ('preview_ready', 'partial')) or _ts(r.get('created_at'))
                if t_p and now - t_p < dt.timedelta(minutes=int(c['pulse_look_min'])):
                    continue
                txt = (f"⏰ {h_pub}:00 — выпуск не опубликован: превью «{r['title']}» готово с {_hm(t_p)}.\n"
                       "Студия → выпуск → «🚀 Опубликовать везде»." + _link(r['id']))
            elif last and not busy:
                t_rec = _ts(last.get('created_at'))
                txt = (f"⏰ {h_pub}:00 — выпуска ещё нет: «{last['title']}» стоит на шаге «{_step(last)}», "
                       f"запись пришла в {_hm(t_rec)} (прошло {_ago(now, t_rec)})." + _link(last['id']))
            else:
                continue   # записи нет и в 17:00 (напоминание было в 16:00) или монтаж идёт в пределах нормы — второе не шлём
            out += fire('pulse_publish', k_pub, txt, True, d, {'episode': (prev or recs)[0]['id']}, now, ws) == 'sent'
    return out


def rule_copies(dirs: set, now: dt.datetime, c: dict, ws: str) -> int:
    """16 (18.12, Главный план 4.2): копия процессов n8n или секретов не делалась больше copies_stale_h (секретов — только если
    ключ копий создан раньше), или сделана, но не ушла в Telegram за copies_unsent_h. Молчит, пока хост ни разу не запускал копию."""
    from . import hostbackup
    st = hostbackup.status(ws)
    run = st.get('host_run') or {}
    if not run and not (st.get('second_place') or {}).get('first_ok_at'):
        return 0
    stale, unsent, n = float(c['copies_stale_h']), float(c['copies_unsent_h']), 0
    why = '; '.join(run.get('errors') or [])[:300]
    tail = f'\nПоследний запуск: {_ago(now, _ts(run.get("started_at"))) or "?"} назад{". Ошибка: " + why if why else ""}.\nСкажи Claude «посмотри копии».'
    names = {'workflows': 'процессов n8n', 'secrets': 'секретов'}
    for kind in (('workflows', 'secrets') if run else ()):
        if kind == 'secrets':
            k = st['key']
            if not k.get('set') or (_ts(k.get('created_at')) or now) > now - dt.timedelta(hours=stale):
                continue
        last = (st['last'] or {}).get(kind) or {}
        at = _ts(last.get('at'))
        if not at or at < now - dt.timedelta(hours=stale):
            n += fire('copies', f'stale:{kind}', f'⚠️ Копия {names[kind]} не делалась больше {int(stale)} ч.' + tail, now=now, ws=ws) == 'sent'
        elif not last.get('sent_at') and at < now - dt.timedelta(hours=unsent):
            n += fire('copies', f'unsent:{kind}', f'⚠️ Копия {names[kind]} сделана, но не ушла в Telegram: процесс n8n '
                      '«💾 Копия процессов и секретов» не отправил её. Скажи Claude «посмотри копии».', now=now, ws=ws) == 'sent'
    # 18.12 (4.2, Б2): копия на Google Диск — молчит, пока ни одна не сверилась; потом — нет сверенной больше copies_stale_h
    gd = st.get('second_place') or {}
    if gd.get('first_ok_at'):
        at = _ts((gd.get('last_ok') or {}).get('at'))
        if not at or at < now - dt.timedelta(hours=stale):
            why = '; '.join(((gd.get('last') or {}).get('errors') or []))[:300]
            n += fire('copies', 'stale:gdrive', f'⚠️ Копии на Google Диск не было больше {int(stale)} ч'
                      + (f'. Последняя попытка: {why}' if why else '') + '.\nСкажи Claude «посмотри копии на Диске».', now=now, ws=ws) == 'sent'
    # 25.12 (задача 84): копия под замком в Backblaze B2 — так же: молчит, пока ключ не подключён и ни одна не легла
    b = st.get('third_place') or {}
    if b.get('set') and b.get('first_ok_at'):
        at = _ts((b.get('last_ok') or {}).get('at'))
        if not at or at < now - dt.timedelta(hours=stale):
            why = '; '.join(((b.get('last') or {}).get('errors') or []))[:300]
            n += fire('copies', 'stale:b2', f'⚠️ Копии в Backblaze B2 (та, что под замком) не было больше {int(stale)} ч'
                      + (f'. Последняя попытка: {why}' if why else '') + '.\nСкажи Claude «посмотри копии в B2».', now=now, ws=ws) == 'sent'
    return n


RULES = [('1 не опубликовалось', rule_not_published), ('2 сбор сломан', rule_collect_broken), ('3 квота YouTube', rule_quota),
         ('14 брак монтажа', rule_montage_bad), ('15 пульс выпуска', rule_pulse), ('16 копии сервера', rule_copies)]


def run_once(now: dt.datetime | None = None, ws: str = config.WORKSPACE) -> dict:
    ensure()
    now = now or now_utc()
    dirs = flag_dirs(ws)
    if not dirs:
        return {'off': True}
    c = cfg(ws)
    done = {}
    rules = list(RULES)
    try:   # шаг 2: ранние просмотры и «ровесники» (свой переключатель внутри); «только запись» — раз в час
        from . import peers
        rules += peers.RULES
        if now - _LAST_SLOW.get(ws, now - dt.timedelta(hours=2)) >= dt.timedelta(minutes=55):
            rules += peers.SLOW
            _LAST_SLOW[ws] = now
    except ImportError:
        pass
    for name, fn in rules:
        try:
            done[name] = fn(dirs, now, c, ws)
        except Exception as e:   # одно правило с ошибкой не мешает остальным
            log.warning('алерт «%s»: %s', name, e)
            done[name] = f'ошибка: {str(e)[:120]}'
    try:
        done['утро'] = flush_held(now, ws)
    except Exception as e:   # noqa
        log.warning('алерты: утреннее сообщение: %s', e)
    return done


def loop() -> None:
    time.sleep(300)
    while True:
        try:
            run_once()
        except Exception:   # фоновая задача не должна падать навсегда
            log.exception('алерты')
        time.sleep(300)
