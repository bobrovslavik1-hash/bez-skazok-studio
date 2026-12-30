"""Месячная статистика («CRM» Алекса, этап 4 плана PDF 8.12, блок 5; задание — docs/ЭТАП_4_МЕСЯЧНАЯ_СТАТИСТИКА.md).

Код сам собирает все цифры месяца по направлению в один «пакет» и считает итоги. Claude раз в месяц читает пакет и прошлый отчёт,
объясняет, что сработало, и пишет стратегию (инструкция — docs/МЕСЯЧНЫЙ_РАЗБОР.md). Числа считает код, поэтому ИИ их не выдумывает.

Что в пакете (build): выпуски месяца с числами на одинаковый возраст (1, 7 и 30 дней — studio_stats_daily), CTR обложки за первую
неделю, удержание, трафик, метки (обложка, рубрики, сюжеты, время записи и публикации, длина), речь, монтаж, стоимость ИИ, фон дня;
итоги: подписчики (начало → конец), суммы и медианы по площадкам, топ-3 и анти-топ-3, сравнение по группам (шаблон и цвет обложки,
формат Threads, рубрика, день недели, время записи и публикации, длина, «тихий / обычный / насыщенный» новостной день), речь по
неделям, производство, эксперименты (вариант против базы), полнота (каких дней и цифр нет). Каждый блок считается отдельно:
упал один — в пакете пусто с причиной (errors), остальные собраны. Только чтение, кроме фона дня (снимок раз в час).

Журнал экспериментов (studio_experiments + studio_experiment_marks): что меняли, с какого числа, метрика и порог, чем закончилось.
Вариант «период» — выпуски от start до stop против такого же числа дней перед стартом; «метки» — у каждого выпуска своя
метка (вариант / база) для чередования внутри одного периода.

Фон дня (studio_daybook, kind news_bg): сколько материалов собрали источники за день, от скольких источников, сколько сильных
(вес источника 2+ или первоисточник) и сколько постов «залетели» (просмотры в 1,5 раза выше обычного для канала). Материалы
k_items живут 30 дней — поэтому снимок пишется каждый час за сегодня и вчера, пока включён переключатель «Месячная статистика:
фон дня и эксперименты» (fx_month_stats). Выключен — снимок не пишется, вкладка «Месяц» показывает пакет без журнала правок.
"""
import csv
import datetime as dt
import io
import logging
import re
import statistics
import time
from zoneinfo import ZoneInfo

from . import config, db

log = logging.getLogger('studio.monthpack')
TZ = ZoneInfo('Europe/Sofia')
VERSION = 1
AGE = 7                       # сравниваем выпуски на 7-й день (правило 5.5 PDF)
MIN_N = 5                     # меньше 5 выпусков в варианте — «пока непонятно»
EVENING = 18                  # «днём» — до 18:00, «вечером» — после
SPIKE_X = 3.0                 # всплеск: больше медианы в 3 раза — отдельно, нормой не считать
PLATS = ('youtube', 'facebook', 'threads', 'instagram', 'telegram')
SHORT = {'youtube': 'yt', 'facebook': 'fb', 'threads': 'th', 'instagram': 'ig', 'telegram': 'tg'}
EXP_STATUS = ('planned', 'running', 'done', 'dropped')
EXP_VERDICT = ('', 'worked', 'failed', 'unclear')
EXP_MODES = ('period', 'marks')
# метрики для сравнения групп и вариантов экспериментов (ключ → подпись)
#
# Чем открыт выпуск (25.12, задача 85). Первый сюжет — он же обложка и половина заголовка: сводка ударов и погибших или событие с последствиями
# (сделка, обмен, новое оружие, взрыв у чужих). Считает код по заголовку первого сюжета: удар и при этом жертвы или украинский город — сводка;
# иначе событие. Свои удары («FP-7», мост, завод в России) — событие: украинского города в заголовке нет.
_VICTIMS = re.compile(r'погиб|жертв|ранен|убил|убит|траур', re.I)
_STRIKE = re.compile(r'удар|атак|обстрел|баллист|дрон|ракет|прил[её]т|сутк', re.I)
_UA_PLACE = re.compile(r'\b(киев|чернигов|харьков|запорож|днепр|одес|херсон|сум[ыас]|сумщин|полтав|винниц|львов|краматорск|славянск|никопол|крив\w+ рог|изюм|черкас|житомир|'
                       r'николаев|терноп|хмельниц|ровн[оеы]|луцк|ужгород|франковск|кременчуг|павлоград|черновц|белгород-днестров|измаил|покровск|константиновк|доброполь)', re.I)
OPEN_KINDS = ('сводка ударов', 'событие')


def open_kind(title) -> str | None:
    t = str(title or '').strip()
    return None if not t else OPEN_KINDS[0] if _STRIKE.search(t) and (_VICTIMS.search(t) or _UA_PLACE.search(t)) else OPEN_KINDS[1]


METRICS = {'yt_d7_views': 'YouTube: просмотры на 7-й день', 'ctr_w1': 'CTR обложки за 1-ю неделю', 'ret_avg': 'средний досмотр (кривая)',
           'ret_at30s': 'смотрят через 30 с', 'yt_d7_avg_pct': '% просмотра (YouTube, 7-й день)', 'yt_d7_subs': 'подписки с ролика (7-й день)',
           'fb_d7_views': 'Facebook: просмотры на 7-й день', 'th_d7_views': 'Threads: просмотры на 7-й день',
           'th_d7_comments': 'Threads: ответы на 7-й день', 'yt_d1_views': 'YouTube: просмотры за сутки',
           'ret_hook3': 'смотрят в конце «крючка» (точка 3 кривой)', 'yt_d7_watch_min': 'YouTube: минуты просмотра на 7-й день',
           'ret_at180s': 'смотрят через 3 минуты', 'cut_d1_views': 'нарезки выпуска: просмотры за сутки, медиана'}
GROUP_METRICS = ('yt_d7_views', 'ctr_w1', 'ret_avg', 'yt_d7_avg_pct', 'fb_d7_views', 'yt_d1_views', 'ret_hook3', 'ret_at180s')
RULES = ['Медианы вместо средних: один залетевший выпуск не делает формат хорошим.',
         'Сравнивать со своей базой прошлого месяца, а не с чужими каналами.',
         f'Минимум {MIN_N} выпусков в каждом варианте; меньше — вывод «пока непонятно» (поле enough).',
         f'Одинаковый возраст: выпуски сравниваются на {AGE}-й день (поля *_d{AGE}_*).',
         'Одна большая перемена в месяц (максимум две), остальное — мелкие правки.',
         '«Тема или упаковка?» Вырос CTR — упаковка; вырос % просмотра — содержание; тема залетела на всех площадках — тема.',
         f'Всплески (больше медианы в {SPIKE_X:g} раза) — отдельно, нормой не считать (platforms.*.spikes).']

SCHEMA = """
CREATE TABLE IF NOT EXISTS studio_experiments (
  id BIGSERIAL PRIMARY KEY, workspace_id TEXT NOT NULL DEFAULT 'main', direction_id TEXT NOT NULL, code TEXT NOT NULL DEFAULT '',
  title TEXT NOT NULL, hypothesis TEXT NOT NULL DEFAULT '', change TEXT NOT NULL DEFAULT '', metric TEXT NOT NULL DEFAULT '',
  metric_key TEXT NOT NULL DEFAULT '', threshold TEXT NOT NULL DEFAULT '', flag TEXT NOT NULL DEFAULT '', mode TEXT NOT NULL DEFAULT 'period',
  started DATE, ends DATE, stopped DATE, status TEXT NOT NULL DEFAULT 'planned', verdict TEXT NOT NULL DEFAULT '', result TEXT NOT NULL DEFAULT '',
  rollback TEXT NOT NULL DEFAULT '', created_by TEXT, created_at TIMESTAMPTZ DEFAULT now(), updated_at TIMESTAMPTZ DEFAULT now());
CREATE INDEX IF NOT EXISTS studio_experiments_dir ON studio_experiments (workspace_id, direction_id, started);
CREATE TABLE IF NOT EXISTS studio_experiment_marks (
  experiment_id BIGINT NOT NULL, episode_id TEXT NOT NULL, arm TEXT NOT NULL DEFAULT 'test', created_by TEXT, at TIMESTAMPTZ DEFAULT now(),
  PRIMARY KEY (experiment_id, episode_id));
CREATE TABLE IF NOT EXISTS studio_daybook (
  workspace_id TEXT NOT NULL DEFAULT 'main', day DATE NOT NULL, direction_id TEXT NOT NULL, kind TEXT NOT NULL, data JSONB NOT NULL DEFAULT '{}'::jsonb,
  at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY (workspace_id, day, direction_id, kind));
"""


# ---------- мелочи ----------
def _f(v):
    try:
        return float(v) if v is not None and str(v).strip() != '' else None
    except (TypeError, ValueError):
        return None


def _med(xs):
    xs = [x for x in (_f(v) for v in xs) if x is not None]
    if not xs:
        return None
    m = statistics.median(xs)
    return round(m, 4) if isinstance(m, float) and not m.is_integer() else (int(m) if float(m).is_integer() else m)


def _sum(xs):
    xs = [x for x in (_f(v) for v in xs) if x is not None]
    return (int(sum(xs)) if all(float(x).is_integer() for x in xs) else round(sum(xs), 2)) if xs else None


def _parse_dt(v):
    if isinstance(v, dt.datetime):
        return v if v.tzinfo else v.replace(tzinfo=dt.timezone.utc)
    try:
        t = dt.datetime.fromisoformat(str(v).replace('Z', '+00:00'))
        return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)
    except (TypeError, ValueError):
        return None


def _loc(t):
    t = _parse_dt(t)
    return t.astimezone(TZ) if t else None


def _date(v) -> dt.date | None:
    if isinstance(v, dt.date) and not isinstance(v, dt.datetime):
        return v
    try:
        return dt.date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def today() -> dt.date:
    return dt.datetime.now(TZ).date()


def month_range(month: str = '') -> tuple:
    """'2026-12' → (1.12, 31.12). Пусто — прошлый месяц, если сегодня 1–7 число (месячный разбор), иначе текущий."""
    m = str(month or '').strip()
    if not m:
        t = today()
        d = (t.replace(day=1) - dt.timedelta(days=1)) if t.day <= 7 else t
        m = d.strftime('%Y-%m')
    if not re.fullmatch(r'20\d\d-(0[1-9]|1[0-2])', m):
        raise ValueError('Месяц — в виде 2026-12')
    d0 = dt.date(int(m[:4]), int(m[5:]), 1)
    d1 = (d0.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
    return m, d0, d1


def flag_on(did: str, ws: str = config.WORKSPACE) -> bool:
    try:
        r = db.q1('SELECT * FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, did)) or {}
    except Exception:   # noqa — нет колонки (старая база) — выключено
        return False
    return str(r.get('fx_month_stats') or 'FALSE').upper() == 'TRUE'


_READY = False


def ensure() -> None:
    """Таблицы журнала экспериментов и фона дня создаёт миграция Студии (db.py); здесь — один раз на процесс, на случай старой базы."""
    global _READY
    if _READY:
        return
    if not (db.table_exists('studio_experiments') and db.table_exists('studio_experiment_marks') and db.table_exists('studio_daybook')):
        db.x(SCHEMA)
    _READY = True


# ---------- фон дня (снимок раз в час, пока k_items не убраны через 30 дней) ----------
def news_bg(did: str, day: dt.date) -> dict | None:
    """Новостной фон дня по материалам источников: всего, источников, сильных, «залетевших» постов, по ролям источников."""
    if not db.table_exists('k_items'):
        return None
    t0 = dt.datetime.combine(day, dt.time(0), TZ)
    t1 = t0 + dt.timedelta(days=1)
    has_src = db.table_exists('studio_sources')
    rows = db.q(f"""SELECT k.source_id, k.source_name, coalesce(k.weight, 1) AS w, (to_jsonb(k)->>'views')::int AS views,
                          {"s.role" if has_src else "NULL::text"} AS role
                   FROM k_items k {"LEFT JOIN studio_sources s ON s.id = k.source_id" if has_src else ""}
                   WHERE k.direction_id = %s AND coalesce(k.published_at, k.collected_at) >= %s AND coalesce(k.published_at, k.collected_at) < %s""",
                (did, t0, t1))
    if not rows:
        oldest = db.q1('SELECT min(collected_at) AS t FROM k_items WHERE direction_id = %s', (did,))
        if not oldest or not oldest.get('t') or oldest['t'] > t0:
            return None   # материалов за этот день уже (или ещё) нет — не путать с «тихим днём»
    # обычные просмотры канала — медиана за 7 дней до этого дня (только где Студия собирает просмотры: пропаганда, резонанс)
    with_views = sorted({r['source_id'] for r in rows if r.get('views') and r.get('source_id')})
    base = {}
    if with_views:
        for b in db.q("""SELECT source_id, percentile_cont(0.5) WITHIN GROUP (ORDER BY (to_jsonb(k)->>'views')::int) AS m FROM k_items k
                         WHERE source_id = ANY(%s) AND (to_jsonb(k)->>'views')::int > 0 AND coalesce(published_at, collected_at) >= %s
                         AND coalesce(published_at, collected_at) < %s GROUP BY source_id""", (with_views, t0 - dt.timedelta(days=7), t1)):
            base[b['source_id']] = float(b['m'] or 0)
    roles, main, srcs, strong, viral = {}, 0, set(), 0, 0
    for r in rows:
        role = r.get('role') or ''
        roles[role or 'без группы'] = roles.get(role or 'без группы', 0) + 1
        if role == 'propaganda':
            continue   # пропаганда — не новость, считаем отдельно
        main += 1
        srcs.add(r.get('source_id') or r.get('source_name'))
        if (r.get('w') or 1) >= 2 or role == 'official':
            strong += 1
    for r in rows:
        m = base.get(r.get('source_id'))
        if r.get('views') and m and r['views'] >= 1.5 * m:
            viral += 1
    return {'items': main, 'sources': len(srcs), 'strong': strong, 'viral': viral, 'propaganda': roles.get('propaganda', 0),
            'roles': dict(sorted(roles.items(), key=lambda kv: -kv[1]))}


def snapshot_day(did: str, day: dt.date, ws: str = config.WORKSPACE) -> bool:
    data = news_bg(did, day)
    if data is None:
        return False
    db.x("INSERT INTO studio_daybook (workspace_id, day, direction_id, kind, data, at) VALUES (%s, %s, %s, 'news_bg', %s, now()) "
         "ON CONFLICT (workspace_id, day, direction_id, kind) DO UPDATE SET data = EXCLUDED.data, at = now()", (ws, day, did, db.Jsonb(data)))
    return True


def run_once(ws: str = config.WORKSPACE) -> dict:
    """Фон дня за сегодня и вчера — у направлений с включённой «Месячной статистикой»."""
    ensure()
    done = {}
    for r in db.q('SELECT id FROM studio_directions WHERE workspace_id = %s', (ws,)) if db.table_exists('studio_directions') else []:
        if not flag_on(r['id'], ws):
            continue
        t = today()
        for d in (t - dt.timedelta(days=1), t):
            try:
                done[f"{r['id']}:{d.isoformat()}"] = snapshot_day(r['id'], d, ws)
            except Exception as e:   # один день с ошибкой не мешает остальным
                log.warning('фон дня %s %s: %s', r['id'], d, e)
    return done


def loop() -> None:
    time.sleep(240)
    while True:
        try:
            run_once()
        except Exception:   # фоновая задача не должна падать навсегда
            log.exception('месячная статистика: фон дня')
        time.sleep(3600)


# ---------- журнал экспериментов ----------
EXP_FIELDS = ('direction_id', 'code', 'title', 'hypothesis', 'change', 'metric', 'metric_key', 'threshold', 'flag', 'mode',
              'started', 'ends', 'stopped', 'status', 'verdict', 'result', 'rollback')


def _exp_out(r: dict) -> dict:
    o = {k: r.get(k) for k in ('id',) + EXP_FIELDS}
    for k in ('started', 'ends', 'stopped'):
        o[k] = r[k].isoformat() if r.get(k) else None
    o['updated_at'] = r['updated_at'].isoformat() if r.get('updated_at') else None
    o['created_by'] = r.get('created_by')
    return o


# 18.12 (задача 66): эксперименты, в которых вариант выпуска ставит сам конвейер — метки «вариант / база» по полю сценария записи
# (К3 «Разбор сценария» пишет script.len_variant при «Тесте длины»). Ручная метка (experiment_mark) не перезаписывается.
AUTO_ARMS = {'len1215': ('len_variant', {'short': 'test', 'long': 'base'}), 'len-week': ('len_variant', {'short': 'test', 'long': 'base'}),      # 30.12: с 4 января — по понедельникам и средам
             'open-ab': ('open_style', {'b': 'test', 'a': 'base'})}      # 30.12 (задача 101): начало по образцу Б против А


def auto_marks(rows: list, ws: str = config.WORKSPACE) -> int:
    """Проставить метки экспериментам из AUTO_ARMS (режим marks): записи направления, у сценария которых есть это поле. Сколько новых."""
    if not db.table_exists('k_episodes'):
        return 0
    n = 0
    for r in rows:
        spec = AUTO_ARMS.get(r.get('code') or '')
        if not spec or r.get('mode') != 'marks':
            continue
        field, arms = spec
        for e in db.q("SELECT rec.id, s.script->>%s AS v FROM k_episodes rec JOIN k_episodes s ON s.id = rec.meta->>'script_id' "
                      "WHERE rec.direction_id = %s AND rec.mode = 'rec' AND coalesce(rec.status, '') <> 'superseded' AND s.script ? %s",
                      (field, r['direction_id'], field)):
            arm = arms.get(e.get('v') or '')
            if arm and db.q1('INSERT INTO studio_experiment_marks (experiment_id, episode_id, arm, created_by) VALUES (%s, %s, %s, %s) '
                             'ON CONFLICT (experiment_id, episode_id) DO NOTHING RETURNING experiment_id', (r['id'], e['id'], arm, 'auto')):
                n += 1
    return n


def exp_list(did: str = '', ws: str = config.WORKSPACE) -> list:
    ensure()
    rows = db.q('SELECT * FROM studio_experiments WHERE workspace_id = %s AND (%s = \'\' OR direction_id = %s) '
                'ORDER BY coalesce(started, created_at::date) DESC, id DESC', (ws, did or '', did or ''))
    try:
        auto_marks(rows, ws)
    except Exception as e:   # noqa — метки сами не встали: журнал всё равно показываем
        print('auto_marks:', e, flush=True)
    marks = {}
    if rows:
        for m in db.q('SELECT experiment_id, episode_id, arm FROM studio_experiment_marks WHERE experiment_id = ANY(%s)', ([r['id'] for r in rows],)):
            marks.setdefault(m['experiment_id'], []).append({'episode_id': m['episode_id'], 'arm': m['arm']})
    return [{**_exp_out(r), 'marks': marks.get(r['id'], [])} for r in rows]


def exp_save(data: dict, actor: str = 'studio', ws: str = config.WORKSPACE) -> dict:
    """Новый эксперимент (без id) или правка (с id): только переданные поля. Статус done/dropped без даты конца — сегодня."""
    ensure()
    data = dict(data or {})
    eid = data.pop('id', None)
    vals = {}
    for k in EXP_FIELDS:
        if k not in data:
            continue
        v = data[k]
        if k in ('started', 'ends', 'stopped'):
            if v in (None, ''):
                vals[k] = None
                continue
            d = _date(v)
            if not d:
                raise ValueError(f'{k}: дата — в виде 2026-12-15')
            vals[k] = d
            continue
        v = ' '.join(str(v or '').split()) if k not in ('hypothesis', 'change', 'result', 'rollback') else str(v or '').strip()
        lim = {'code': 8, 'title': 160, 'metric_key': 40, 'flag': 40, 'mode': 10, 'status': 10, 'verdict': 10, 'direction_id': 40}.get(k, 2000)
        vals[k] = v[:lim]
    if 'status' in vals and vals['status'] not in EXP_STATUS:
        raise ValueError('status: ' + ', '.join(EXP_STATUS))
    if 'verdict' in vals and vals['verdict'] not in EXP_VERDICT:
        raise ValueError('verdict: worked, failed, unclear или пусто')
    if 'mode' in vals and vals['mode'] not in EXP_MODES:
        raise ValueError('mode: period (по датам) или marks (метки у выпусков)')
    if vals.get('metric_key') and vals['metric_key'] not in METRICS:
        raise ValueError('metric_key: ' + ', '.join(METRICS))
    if vals.get('flag') and not re.fullmatch(r'fx_[a-z0-9_]{2,36}|words:[tco]_[a-z]{1,12}(=[a-z]{2,10})?', vals['flag']):
        raise ValueError('flag — имя переключателя направления, например fx_cover_rotation (или признак слов words:t_q)')
    if vals.get('status') in ('done', 'dropped') and not vals.get('stopped'):
        cur = db.q1('SELECT stopped FROM studio_experiments WHERE id = %s', (eid,)) if eid else None
        if not (cur or {}).get('stopped'):
            vals['stopped'] = today()
    if vals.get('status') == 'running' and not vals.get('started'):
        cur = db.q1('SELECT started FROM studio_experiments WHERE id = %s', (eid,)) if eid else None
        if not (cur or {}).get('started'):
            vals['started'] = today()
    if eid:
        if not db.q1('SELECT 1 FROM studio_experiments WHERE workspace_id = %s AND id = %s', (ws, int(eid))):
            raise LookupError('Нет такого эксперимента')
        if 'title' in vals and not vals['title']:
            raise ValueError('Нужно название')
        if vals:
            db.x('UPDATE studio_experiments SET ' + ', '.join(f'{k} = %s' for k in vals) + ', updated_at = now() WHERE id = %s',
                 tuple(vals.values()) + (int(eid),))
        db.audit(actor, 'experiment_edit', {'id': int(eid), **{k: str(v) for k, v in vals.items()}}, ws)
        r = db.q1('SELECT * FROM studio_experiments WHERE id = %s', (int(eid),))
    else:
        if not vals.get('title'):
            raise ValueError('Нужно название')
        did = vals.get('direction_id') or 'news'
        if not db.q1('SELECT 1 FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, did)):
            raise LookupError('Нет такого направления')
        vals['direction_id'] = did
        vals.setdefault('mode', 'period')
        vals.setdefault('status', 'planned')
        cols = list(vals) + ['workspace_id', 'created_by']
        r = db.q1(f"INSERT INTO studio_experiments ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))}) RETURNING *",
                  tuple(vals.values()) + (ws, actor))
        db.audit(actor, 'experiment_new', {'id': r['id'], 'title': r['title'], 'direction': did}, ws)
    return _exp_out(r)


def exp_mark(exp_id: int, episode_id: str, arm: str = 'test', actor: str = 'studio', ws: str = config.WORKSPACE) -> dict:
    """Метка выпуска в эксперименте «по меткам»: test — вариант, base — база, пусто — снять."""
    ensure()
    if not db.q1('SELECT 1 FROM studio_experiments WHERE workspace_id = %s AND id = %s', (ws, int(exp_id))):
        raise LookupError('Нет такого эксперимента')
    episode_id = str(episode_id or '').strip()[:80]
    if not episode_id:
        raise ValueError('Нужен выпуск')
    arm = str(arm or '').strip()
    if arm and arm not in ('test', 'base'):
        raise ValueError('arm: test (вариант), base (база) или пусто — снять')
    if arm:
        db.x('INSERT INTO studio_experiment_marks (experiment_id, episode_id, arm, created_by) VALUES (%s, %s, %s, %s) '
             'ON CONFLICT (experiment_id, episode_id) DO UPDATE SET arm = EXCLUDED.arm, at = now()', (int(exp_id), episode_id, arm, actor))
    else:
        db.x('DELETE FROM studio_experiment_marks WHERE experiment_id = %s AND episode_id = %s', (int(exp_id), episode_id))
    db.audit(actor, 'experiment_mark', {'id': int(exp_id), 'episode': episode_id, 'arm': arm}, ws)
    return {'ok': True, 'experiment_id': int(exp_id), 'episode_id': episode_id, 'arm': arm}


# ---------- выпуски ----------
def _pub_at(row: dict, arch: dict) -> dt.datetime | None:
    """Когда опубликован: первая отметка «published» / «partial» в истории статусов (перепубликация дату не сдвигает), иначе архив
    статистики, иначе время записи."""
    tl = (row.get('meta') or {}).get('timeline') or []
    at = next((x.get('at') for x in tl if isinstance(x, dict) and x.get('s') in ('published', 'partial')), None)
    return _loc(at) or _loc(arch.get('published_at')) or _loc(row.get('updated_at')) or _loc(row.get('created_at'))


def _chapters(text: str) -> list:
    out = []
    for line in str(text or '').splitlines():
        m = re.match(r'\s*(\d{1,2}):(\d{2})(?::(\d{2}))?\s+(.+)', line)
        if m:
            sec = int(m.group(1)) * 60 + int(m.group(2)) if m.group(3) is None else int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
            out.append((sec, m.group(4).strip()[:80]))
    return out


def _band(v, edges, labels):
    if v is None:
        return None
    for e, lab in zip(edges, labels):
        if v < e:
            return lab
    return labels[-1]


def _hour_band(h):
    return _band(h, (12, 15, 18), ('до 12:00', '12–15', '15–18', 'после 18:00'))


def _one(item: dict, arch: dict, ws: str, detail: bool) -> dict:
    """Одна строка пакета: всё по выпуску, плоско (для таблицы) + немного вложенного (сюжеты — при detail)."""
    from . import ytdeep
    r, dests = item['row'], item.get('dests') or {}
    eid = r['id']
    meta = r.get('meta') or {}
    pub = _pub_at(r, arch.get(eid, {}))
    rec = _loc(r.get('created_at'))
    o = {'id': eid, 'title': '', 'deleted': r.get('status') == 'deleted', 'published': pub.date().isoformat() if pub else None,
         'pub_hour': pub.hour if pub else None, 'weekday': pub.isoweekday() if pub else None,
         'platforms': sorted(dests, key=lambda p: PLATS.index(p) if p in PLATS else 9)}
    from . import stats
    o['title'] = stats._title(r)
    yt_id = (dests.get('youtube') or {}).get('id') or r.get('youtube_id') or ''
    s = ytdeep.summary(eid, ws, main_video=yt_id)
    lab = s.get('labels') or {}
    o.update(recorded_hour=lab.get('recorded_hour', rec.hour if rec else None), minutes=lab.get('minutes'), stories=lab.get('stories'),
             opening=lab.get('opening'), open_kind=open_kind(lab.get('opening')), rubrics=lab.get('rubrics') or [], memory=lab.get('memory') or {},
             cover_template=lab.get('cover_template'), cover_color=lab.get('cover_color'), cover_face=lab.get('cover_face'), cover_by=lab.get('cover_by'),
             threads=lab.get('threads') if 'threads' in dests else None, shorts=lab.get('shorts'), sources_mix=lab.get('sources_mix') or {})
    snaps = ytdeep.snapshots(eid, pub.date() if pub else None, ws)
    for age in ('d1', 'd7', 'd30'):
        for p, v in (snaps.get(age) or {}).items():
            k = SHORT.get(p, p)
            o[f'{k}_{age}_views'] = v.get('views')
            if age == 'd7':
                for f in ('likes', 'comments', 'shares', 'avg_pct', 'subs', 'watch_min', 'avg_s', 'complete', 'ret50', 'reposts', 'quotes', 'reactions', 'views_24h'):
                    if v.get(f) is not None:
                        o[f'{k}_d7_{f}'] = v[f]
    if meta.get('yt_shorts'):   # (29.12) нарезки выпуска: просмотры за первые сутки, медиана открытых — по ним проверяют заголовки и крючки
        from . import cuts
        try:
            o['cut_d1_views'] = _med(cuts.first_day([eid], ws))
        except Exception as e:   # noqa — без нарезок выпуск всё равно в пакете
            log.warning('нарезки %s: %s', eid, e)
    rc = s.get('reach') or {}
    w1 = rc.get('week1') or {}
    o.update(ctr_w1=w1.get('ctr'), impressions_w1=w1.get('impressions'), ctr_all=rc.get('ctr'), impressions_all=rc.get('impressions'))
    rt = s.get('retention') or {}
    o.update(ret_at30s=rt.get('at30s'), ret_at10=rt.get('at10'), ret_at50=rt.get('at50'), ret_at90=rt.get('at90'), ret_avg=rt.get('avg'),
             ret_steepest_min=rt.get('steepest_min'), **{f'ret_at{x}s': rt.get(f'at{x}s') for x in ytdeep.MARKS_S if x != 30})
    chs = _chapters(meta.get('chapters_text'))
    if chs and rt.get('steepest_min') is not None:   # где сильнее всего уходят — в какой главе
        sec = rt['steepest_min'] * 60
        o['ret_steepest_chapter'] = next((h for t, h in reversed(chs) if t <= sec), chs[0][1])
    try:   # (10.12, Аналитик шаг 4) признаки выпуска кодом: монтаж, сюжеты, «крючок», речь на кривой
        from . import retplus
        if retplus.on(r.get('direction_id') or 'news', ws):
            dt_ = ytdeep.detail(eid, ws, main_video=yt_id) or {}
            f = dt_.get('features') or {}
            o.update(f_intro_s=f.get('intro_s'), f_first_insert_s=f.get('first_insert_s'), f_inserts_per_min=f.get('inserts_per_min'),
                     f_avg_shot_s=f.get('avg_shot_s'), f_host_share=f.get('host_share'), f_bare_n=f.get('bare_n'), f_bare_s=f.get('bare_s'),
                     f_story_med_s=f.get('story_med_s'), f_story_max_s=f.get('story_max_s'), f_wpm=f.get('wpm'),
                     f_pauses_s=f.get('pauses_s'), f_long_pauses=f.get('long_pauses'), ret_rel=f.get('rel_median'),
                     ret_hook1=f.get('hook1'), ret_hook2=f.get('hook2'), ret_hook3=f.get('hook3'), hook_kind=f.get('hook_kind'),
                     ret_loss_rel_min=dt_.get('loss_rel_min'), ret_bare_vs_all=dt_.get('bare_vs_all'))
            if f.get('v_pitch_hz'):   # (11.12, шаг 10) тембр и подача голоса
                o.update(v_pitch_hz=f.get('v_pitch_hz'), v_pitch_st=f.get('v_pitch_st'), v_loud_db=f.get('v_loud_db'),
                         v_loud_range_db=f.get('v_loud_range_db'), v_label=f.get('v_label'), v_end_st=f.get('v_end_st'),
                         v_end_db=f.get('v_end_db'), v_mono_min=f.get('v_mono_min'))
            dv = dt_.get('drops_voice') or {}
            if dv:
                o['drops_v_st'] = dv.get('st')
            mem = lab.get('memory') or {}
            tot = sum(mem.values()) or 0
            if tot:   # доля «новое / развитие / повтор» (классы памяти К3: new, dev, devp — большое развитие, rep, hold)
                o.update(f_mem_new=round(mem.get('new', 0) / tot, 2), f_mem_dev=round((mem.get('dev', 0) + mem.get('devp', 0)) / tot, 2),
                         f_mem_rep=round(mem.get('rep', 0) / tot, 2))
            ds = dt_.get('drops_speech') or {}
            if ds:
                o.update(drops_fillers=ds.get('fillers'), drops_stumbles=ds.get('stumbles'), drops_pause_s=ds.get('pause_s'))
            if dt_.get('strongest'):
                o['ret_strongest'] = dt_['strongest'].get('title')
            if detail:
                o['hotspots'] = dt_.get('hotspots') or {}
                o['ret_chapters'] = [{**{k: c.get(k) for k in ('n', 'title', 't', 'len_s', 'loss_rel_min', 'accel_t', 'wpm', 'memo', 'rank')},
                                      'voice_st': (c.get('voice') or {}).get('st'), 'voice_db': (c.get('voice') or {}).get('db')}
                                     for c in dt_.get('chapters') or []]
                o['bare'] = dt_.get('bare') or []
            try:   # (11.12, шаг 6) комментарии зрителей: сколько, тон, главная тема
                from . import comments
                if comments.flag_on(r.get('direction_id') or 'news', ws):
                    o.update(comments.pack_fields(eid, ws))
            except Exception as e:   # noqa — дополнение
                log.warning('комментарии в пакете %s: %s', eid, e)
            try:   # (11.12, шаг 5) разбор видео по смыслу: причины в горячих местах
                from . import video_review
                if video_review.flag_on(r.get('direction_id') or 'news', ws):
                    vb = video_review.brief(eid, ws)
                    if vb.get('status') == 'ready':
                        o['vr_top_cause'] = vb.get('top_cause')
                        if detail:
                            o['video_review'] = vb
            except Exception as e:   # noqa — дополнение
                log.warning('разбор видео в пакете %s: %s', eid, e)
    except Exception as e:   # noqa — дополнение, пакет без него цел
        log.warning('признаки выпуска %s: %s', eid, e)
    try:   # (11.12, шаг 9) слова и упаковка: метки заголовка, обложки и первых ≈54 с (meta.words; нет — считаем тут же, кодом)
        from . import words
        if words.flag_on(r.get('direction_id') or 'news', ws):
            w = meta.get('words')
            if not (isinstance(w, dict) and w.get('v')):
                full = db.q1('SELECT id, meta, edl, script FROM k_episodes WHERE id = %s', (eid,)) if db.table_exists('k_episodes') else None
                w = words.label_episode(full, ws) if full else {}
            o.update(words.flat(w))
    except Exception as e:   # noqa — дополнение, пакет без него цел
        log.warning('слова в пакете %s: %s', eid, e)
    tr = (s.get('traffic') or {}).get('share') or {}
    if tr:
        k = max(tr, key=tr.get)
        o.update(traffic_top=ytdeep.TRAFFIC_RU.get(k, k), traffic_top_share=tr[k])
    st = meta.get('stats') if isinstance(meta.get('stats'), dict) else {}
    il = meta.get('insert_log') if isinstance(meta.get('insert_log'), dict) else {}
    o.update(montage_cut_min=round(st['cut_ms'] / 60000, 1) if st.get('cut_ms') else None, retakes_cut=st.get('retakes'),
             inserts_total=il.get('total'), inserts_placed=il.get('placed'), inserts_missed=il.get('missed'),
             doubts=il.get('low_conf'))
    if pub and rec and pub >= rec:
        o['rec_to_pub_min'] = round((pub - rec).total_seconds() / 60)
    try:   # (10.12, Аналитик шаг 2) ранние замеры: просмотры YouTube в 1/3/6/24 ч и × ровесников на 24 ч
        from . import peers
        o.update(peers.pack_fields(eid, ws))
    except Exception as e:   # noqa — дополнение, пакет без него цел
        log.warning('ровесники в пакете %s: %s', eid, e)
    o['script_id'] = meta.get('script_id') or ''
    if detail:   # сюжеты с секундами (темы × удержание) и точки кривой — только в полном пакете
        o['chapters'] = [{'t': t, 'h': h} for t, h in chs]
        if rt.get('points'):
            o['ret_points'] = rt['points']
        sid = o['script_id']
        p = db.q1('SELECT data FROM studio_passports WHERE script_id = %s', (sid,)) if sid and db.table_exists('studio_passports') else None
        o['story_list'] = [{k: x.get(k) for k in ('n', 'title', 'rank', 'sec', 'memo', 'rubric')}
                           for x in ((p or {}).get('data') or {}).get('stories') or [] if isinstance(x, dict)]
    return o


def _speech(ids: list) -> dict:
    if not ids or not db.table_exists('studio_speech'):
        return {}
    out = {}
    for r in db.q('SELECT * FROM studio_speech WHERE episode_id = ANY(%s)', (list(ids),)):
        d = r.get('data') if isinstance(r.get('data'), dict) else {}
        fl, stm, stp = d.get('fillers') or {}, d.get('stumbles') or {}, d.get('stops') or {}
        mins = _f(r.get('minutes'))
        out[r['episode_id']] = {'speech_fillers_per_min': fl.get('per_min'), 'speech_wpm': r.get('wpm'),
                                'speech_stumbles_per_min': round(stm['n'] / mins, 2) if stm.get('n') is not None and mins else None,
                                'speech_stops_long': stp.get('long'), 'speech_facts_pct': r.get('facts_pct'),
                                'speech_opinion_own_pct': r.get('opinion_own_pct'), 'speech_retakes_per_min': r.get('retakes_per_min'),
                                '_fillers_top': fl.get('top') or [], '_at': r.get('recorded_at')}
    return out


def _text(eps: list) -> dict:
    """(25.12, задача 85) повторы и вода в сценарии — по тексту, который читал ведущий (textcheck.py): {id выпуска: txt_*}."""
    from . import textcheck
    sid = {e['script_id']: e['id'] for e in eps if e.get('script_id')}
    if not sid or not db.table_exists('k_episodes'):
        return {}
    out = {}
    for r in db.q('SELECT id, script FROM k_episodes WHERE id = ANY(%s)', (list(sid),)):
        x = textcheck.measure(r.get('script') if isinstance(r.get('script'), dict) else None)
        if x:
            out[sid[r['id']]] = {'txt_words': x['words'], 'txt_chapters': x['chapters'], 'txt_links': x['links'], 'txt_questions': x['questions'],
                                 'txt_theme': x['theme'], 'txt_theme_chapters': x['theme_chapters'], 'txt_said': x['said'], 'txt_opinion_same': x['opinion_same']}
    return out


def _costs(eps: list) -> dict:
    ids = [e['id'] for e in eps] + [e['script_id'] for e in eps if e.get('script_id')]
    if not ids or not db.table_exists('studio_costs'):
        return {}
    by = {r['episode_id']: float(r['usd']) for r in db.q('SELECT episode_id, sum(usd) AS usd FROM studio_costs WHERE episode_id = ANY(%s) GROUP BY 1', (ids,))}
    return {e['id']: round(by.get(e['id'], 0) + by.get(e.get('script_id') or '', 0), 3) for e in eps if e['id'] in by or e.get('script_id') in by}


def _all_episodes(did: str, ws: str) -> tuple:
    """Опубликованные выпуски направления (живые и удалённые из Студии) с датой публикации; архив статистики."""
    from . import stats
    arch = {}
    if db.table_exists('studio_stats_eps'):
        arch = {a['episode_id']: a for a in db.q('SELECT episode_id, published_at FROM studio_stats_eps WHERE workspace_id = %s', (ws,))}
    items = []
    for it in stats._published(ws):
        if (it['row'].get('direction_id') or '—') != did:
            continue
        pub = _pub_at(it['row'], arch.get(it['row']['id'], {}))
        if pub:
            items.append((pub.date(), it))
    return items, arch


# ---------- итоги ----------
def _group(eps: list, keyfn, name: str) -> list:
    g = {}
    for e in eps:
        ks = keyfn(e)
        for k in (ks if isinstance(ks, list) else [ks]):
            if k is None or k == '':
                continue
            g.setdefault(str(k), []).append(e)
    out = []
    for k, xs in sorted(g.items(), key=lambda kv: -len(kv[1])):
        out.append({'key': k, 'n': len(xs), 'enough': len(xs) >= MIN_N, 'ids': [x['id'] for x in xs],
                    'median': {m: _med(x.get(m) for x in xs) for m in GROUP_METRICS},
                    'have': {m: sum(1 for x in xs if x.get(m) is not None) for m in GROUP_METRICS}})
    return out


def _arms(exp: dict, pool: list, marks: list, d_today: dt.date) -> dict:
    """Вариант против базы: по датам (период и столько же дней до него) или по меткам у выпусков."""
    if exp.get('mode') == 'marks':
        by = {m['episode_id']: m['arm'] for m in marks}
        test = [e for e in pool if by.get(e['id']) == 'test']
        base = [e for e in pool if by.get(e['id']) == 'base']
        how = 'по меткам у выпусков'
    else:
        s = _date(exp.get('started'))
        if not s:
            return {'note': 'нет даты старта — не с чем сравнить'}
        ends = [x for x in (_date(exp.get('stopped')), _date(exp.get('ends'))) if x]
        end = min(min(ends) if ends else d_today, d_today)   # остановили раньше плана — по факту; закрыли позже — по плану
        span = max(1, (end - s).days + 1)
        b0 = s - dt.timedelta(days=span)
        test = [e for e in pool if e.get('published') and s <= _date(e['published']) <= end]
        base = [e for e in pool if e.get('published') and b0 <= _date(e['published']) < s]
        how = f'вариант {s:%d.%m}–{end:%d.%m}, база — {span} дн. до старта ({b0:%d.%m}–{(s - dt.timedelta(days=1)):%d.%m})'
    keys = [exp['metric_key']] if exp.get('metric_key') in METRICS else []
    keys += [k for k in ('yt_d7_views', 'ctr_w1', 'ret_avg', 'ret_at30s', 'yt_d7_avg_pct', 'yt_d7_subs', 'fb_d7_views', 'th_d7_comments', 'yt_d7_watch_min') if k not in keys]
    arm = lambda xs: {'n': len(xs), 'ids': [x['id'] for x in xs], 'median': {k: _med(x.get(k) for x in xs) for k in keys},
                      'have': {k: sum(1 for x in xs if x.get(k) is not None) for k in keys}}
    t, b = arm(test), arm(base)
    out = {'how': how, 'test': t, 'base': b, 'enough': t['n'] >= MIN_N and b['n'] >= MIN_N}
    mk = keys[0]
    tv, bv = t['median'].get(mk), b['median'].get(mk)
    if tv is not None and bv:
        out['main'] = {'metric': mk, 'label': METRICS[mk], 'test': tv, 'base': bv, 'change_pct': round((tv - bv) / bv * 100, 1)}
    if not out['enough']:
        out['note'] = f'пока непонятно: нужно по {MIN_N} выпусков в варианте и в базе (сейчас {t["n"]} и {b["n"]})'
    return out


def _followers(did: str, d0: dt.date, d1: dt.date, ws: str) -> dict:
    if not db.table_exists('studio_followers'):
        return {}
    rows = db.q('SELECT day, platform, followers FROM studio_followers WHERE workspace_id = %s AND direction_id = %s AND followers IS NOT NULL '
                'AND day >= %s AND day <= %s ORDER BY day', (ws, did, d0 - dt.timedelta(days=1), d1))
    out = {}
    for p in PLATS:
        seq = [(r['day'], int(r['followers'])) for r in rows if r['platform'] == p]
        if not seq:
            continue
        a, z = seq[0], seq[-1]
        out[p] = {'start': a[1], 'start_day': a[0].isoformat(), 'end': z[1], 'end_day': z[0].isoformat(), 'delta': z[1] - a[1],
                  'days': len(seq), 'partial': a[0] > d0}
    return out


def _speech_weeks(sp: dict) -> tuple:
    wk = {}
    words = {}
    for v in sp.values():
        t = _loc(v.get('_at'))
        if t:
            y, w, _ = t.isocalendar()
            wk.setdefault(f'{y}-W{w:02d}', []).append(v)
        for x in v.get('_fillers_top') or []:
            if isinstance(x, dict) and x.get('w'):
                words[x['w']] = words.get(x['w'], 0) + int(x.get('n') or 0)
    keys = ('speech_fillers_per_min', 'speech_wpm', 'speech_stumbles_per_min', 'speech_stops_long', 'speech_facts_pct', 'speech_opinion_own_pct',
            'speech_retakes_per_min')
    weeks = [{'week': k, 'n': len(xs), **{kk.replace('speech_', ''): _med(x.get(kk) for x in xs) for kk in keys}} for k, xs in sorted(wk.items())]
    return weeks, [{'w': w, 'n': n} for w, n in sorted(words.items(), key=lambda kv: -kv[1])[:10]]


def _block(errors: dict, name: str, fn, default=None):
    try:
        return fn()
    except Exception as e:   # блок с ошибкой — пустой с причиной, остальные собираются
        log.warning('месячный пакет, блок %s: %s', name, e)
        errors[name] = str(e)[:300]
        return default


def build(did: str = 'news', month: str = '', detail: bool = False, ws: str = config.WORKSPACE) -> dict:
    """Месячный пакет направления. detail — ещё сюжеты с секундами, главы и точки кривой удержания у каждого выпуска."""
    did = str(did or 'news').strip()
    d = db.q1('SELECT id, name FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, did)) if db.table_exists('studio_directions') else None
    if not d:
        raise LookupError('Нет такого направления')
    m, d0, d1 = month_range(month)
    t = today()
    last = min(d1, t)
    errors = {}
    ensure()
    allep, arch = _block(errors, 'episodes', lambda: _all_episodes(did, ws), ([], {}))
    in_month = [it for day, it in allep if d0 <= day <= d1]
    eps = []
    for it in sorted(in_month, key=lambda it: _pub_at(it['row'], arch.get(it['row']['id'], {}))):
        e = _block(errors, 'episode:' + it['row']['id'], lambda it=it: _one(it, arch, ws, detail))
        if e:
            eps.append(e)
    sp = _block(errors, 'speech', lambda: _speech([e['id'] for e in eps]), {}) or {}
    for e in eps:
        e.update({k: v for k, v in (sp.get(e['id']) or {}).items() if not k.startswith('_')})
    tx = _block(errors, 'text', lambda: _text(eps), {}) or {}
    for e in eps:
        e.update(tx.get(e['id']) or {})
    cost = _block(errors, 'costs', lambda: _costs(eps), {}) or {}
    for e in eps:
        e['cost_usd'] = cost.get(e['id'])
    # фон дня: снимки + то, что ещё можно посчитать по материалам (k_items живут 30 дней)
    bg = {}
    def _bg():
        for r in db.q("SELECT day, data FROM studio_daybook WHERE workspace_id = %s AND direction_id = %s AND kind = 'news_bg' AND day >= %s AND day <= %s",
                      (ws, did, d0, d1)):
            bg[r['day']] = {**r['data'], 'src': 'снимок'}
        day = d0
        while day <= last:
            if day not in bg:
                x = news_bg(did, day)
                if x is not None:
                    bg[day] = {**x, 'src': 'по материалам'}
            day += dt.timedelta(days=1)
        return True
    _block(errors, 'news_bg', _bg)
    items = sorted(v['items'] for v in bg.values() if v.get('items') is not None)
    lo, hi = (items[len(items) // 3], items[(2 * len(items)) // 3]) if len(items) >= 3 else (None, None)
    for e in eps:
        x = bg.get(_date(e['published'])) if e.get('published') else None
        if x:
            e.update(news_items=x.get('items'), news_strong=x.get('strong'), news_viral=x.get('viral'))
            if lo is not None:
                e['news_day'] = 'тихий' if x['items'] < lo else 'насыщенный' if x['items'] > hi else 'обычный'
    # эксперименты: пул — выпуски месяца и база до него (до 31 дня назад)
    exps = _block(errors, 'experiments_list', lambda: [x for x in exp_list(did, ws) if (_date(x.get('started')) or d1) <= d1
                                                     and (_date(x.get('stopped')) or t) >= d0 or x.get('status') == 'planned'], []) or []
    pool = list(eps)
    if exps:
        have = {e['id'] for e in eps}
        for day, it in allep:
            if d0 - dt.timedelta(days=31) <= day < d0 and it['row']['id'] not in have:
                e = _block(errors, 'base:' + it['row']['id'], lambda it=it: _one(it, arch, ws, False))
                if e:
                    pool.append(e)
    exp_out = []
    for x in exps:
        a = _block(errors, f'experiment:{x["id"]}', lambda x=x: _arms(x, pool, x.get('marks') or [], t), {}) or {}
        exp_out.append({**{k: v for k, v in x.items() if k != 'marks'}, 'arms': a})
        for side in ('test', 'base'):
            for i in (a.get(side) or {}).get('ids') or []:
                for e in eps:
                    if e['id'] == i:
                        e.setdefault('experiments', []).append(f'{x.get("code") or x["id"]}:{side}')
    # площадки: суммы и медианы на 7-й день, всплески
    plats = {}
    for p in PLATS:
        k = SHORT[p]
        d7 = [e.get(f'{k}_d7_views') for e in eps if e.get(f'{k}_d7_views') is not None]
        d1v = [e.get(f'{k}_d1_views') for e in eps if e.get(f'{k}_d1_views') is not None]
        if not d7 and not d1v:
            continue
        med = _med(d7)
        plats[p] = {'episodes_d7': len(d7), 'views_d7_sum': _sum(d7), 'views_d7_median': med, 'views_d1_median': _med(d1v), 'episodes_d1': len(d1v),
                    'likes_d7_median': _med(e.get(f'{k}_d7_likes') for e in eps), 'comments_d7_median': _med(e.get(f'{k}_d7_comments') for e in eps),
                    'shares_d7_median': _med(e.get(f'{k}_d7_shares') for e in eps),
                    'spikes': [{'id': e['id'], 'title': e['title'], 'published': e['published'], 'views_d7': e[f'{k}_d7_views'],
                                'x': round(e[f'{k}_d7_views'] / med, 1)} for e in eps
                               if med and e.get(f'{k}_d7_views') is not None and e[f'{k}_d7_views'] > SPIKE_X * med]}
    # топ-3 и анти-топ-3: YouTube на 7-й день; у кого 7-го дня ещё нет — отдельно по первым суткам
    rank7 = sorted((e for e in eps if e.get('yt_d7_views') is not None), key=lambda e: -e['yt_d7_views'])
    rank1 = sorted((e for e in eps if e.get('yt_d1_views') is not None), key=lambda e: -e['yt_d1_views'])
    brief = lambda e, k: {'id': e['id'], 'title': e['title'], 'published': e['published'], k: e.get(k), 'ctr_w1': e.get('ctr_w1'),
                          'ret_avg': e.get('ret_avg'), 'yt_d7_avg_pct': e.get('yt_d7_avg_pct'), 'cover_template': e.get('cover_template'),
                          'opening': e.get('opening'), 'fb_d7_views': e.get('fb_d7_views'), 'th_d7_views': e.get('th_d7_views')}
    top = {'by': f'yt_d{AGE}_views', 'top3': [brief(e, 'yt_d7_views') for e in rank7[:3]],
           'bottom3': [brief(e, 'yt_d7_views') for e in rank7[-3:][::-1]] if len(rank7) >= 6 else [],
           'top3_d1': [brief(e, 'yt_d1_views') for e in rank1[:3]], 'bottom3_d1': [brief(e, 'yt_d1_views') for e in rank1[-3:][::-1]] if len(rank1) >= 6 else []}
    groups = {
        'cover_template': _group(eps, lambda e: e.get('cover_template'), 'шаблон обложки'),
        'cover_color': _group(eps, lambda e: e.get('cover_color'), 'цвет обложки'),
        'cover_face': _group(eps, lambda e: e.get('cover_face'), 'лицо на обложке'),      # с 29.12: есть ли на снимках обложки лицо
        'threads_format': _group(eps, lambda e: e.get('threads'), 'формат Threads'),
        'rubric': _group(eps, lambda e: e.get('rubrics') or ['без рубрик'], 'рубрика'),
        'weekday': _group(eps, lambda e: ('пн', 'вт', 'ср', 'чт', 'пт', 'сб', 'вс')[e['weekday'] - 1] if e.get('weekday') else None, 'день недели'),
        'recorded_hour': _group(eps, lambda e: _hour_band(e.get('recorded_hour')), 'время записи'),
        'published_hour': _group(eps, lambda e: _hour_band(e.get('pub_hour')), 'время публикации'),
        'length': _group(eps, lambda e: _band(e.get('minutes'), (15, 20, 25), ('до 15 мин', '15–20 мин', '20–25 мин', '25+ мин')), 'длина'),
        'stories': _group(eps, lambda e: _band(e.get('stories'), (8, 11, 14), ('до 7 сюжетов', '8–10', '11–13', '14+')), 'сюжетов'),
        'news_day': _group(eps, lambda e: e.get('news_day'), 'новостной день'),
        # (10.12, шаг 4) что сказано в «крючке» (точки 1–3: главная новость, цифра, вопрос) и длина сюжета (медиана по выпуску)
        'hook': _group(eps, lambda e: e.get('hook_kind'), 'крючок'),
        # (25.12, задача 85) чем открыт выпуск — и он же вместе с временем выхода: в декабре события чаще выходили днём, сводки — вечером,
        # и «днём смотрят втрое больше» было наполовину про тему, а не про час
        'open_kind': _group(eps, lambda e: e.get('open_kind'), 'чем открыт выпуск'),
        'open_hour': _group(eps, lambda e: f"{e['open_kind']}, {'до' if e['pub_hour'] < EVENING else 'после'} {EVENING}:00"
                            if e.get('open_kind') and e.get('pub_hour') is not None else None, 'чем открыт и когда вышел'),
        'story_len': _group(eps, lambda e: _band(e.get('f_story_med_s'), (60, 90, 120), ('сюжет до 60 с', '60–90 с', '90–120 с', '120+ с')),
                            'длина сюжета'),
        # (11.12, шаг 10) подача голоса: монотонно / обычно / живо (разброс высоты голоса в полутонах)
        'voice': _group(eps, lambda e: e.get('v_label'), 'подача голоса'),
    }
    weeks, fillers = _speech_weeks(sp) if sp else ([], [])
    def _prod():
        recs = db.q("SELECT status, count(*)::int AS n FROM k_episodes WHERE direction_id = %s AND mode NOT IN ('sources', 'topic', 'base') "
                    "AND (created_at AT TIME ZONE 'Europe/Sofia')::date BETWEEN %s AND %s GROUP BY status", (did, d0, d1)) \
            if db.table_exists('k_episodes') else []
        tot = db.q1("SELECT coalesce(sum(c.usd), 0) AS usd FROM studio_costs c JOIN k_episodes e ON e.id = c.episode_id WHERE e.direction_id = %s "
                    "AND (c.at AT TIME ZONE 'Europe/Sofia')::date BETWEEN %s AND %s", (did, d0, d1)) \
            if db.table_exists('studio_costs') and db.table_exists('k_episodes') else None
        return {'recordings_by_status': {r['status']: r['n'] for r in recs}, 'published': len(eps),
                'rec_to_pub_min_median': _med(e.get('rec_to_pub_min') for e in eps),
                'cost_usd_month': round(float((tot or {}).get('usd') or 0), 2),
                'cost_usd_per_episode_median': _med(e.get('cost_usd') for e in eps),
                'inserts_placed_share_median': _med((e['inserts_placed'] / e['inserts_total']) if e.get('inserts_total') and e.get('inserts_placed') is not None else None
                                                    for e in eps),
                'montage_cut_min_median': _med(e.get('montage_cut_min') for e in eps), 'doubts_median': _med(e.get('doubts') for e in eps)}
    prod = _block(errors, 'production', _prod, {})
    fol = _block(errors, 'followers', lambda: _followers(did, d0, d1, ws), {})

    def _cm():   # (11.12, шаг 6) комментарии месяца: тон по площадкам, топ тем
        from . import comments
        return comments.month_topics([e['id'] for e in eps], ws) if comments.flag_on(did, ws) else {}
    cm = _block(errors, 'comments', _cm, {})

    def _tg():   # (11.12, шаг 7) Telegram-канал подробно: рост, пришли/ушли, откуда, просмотры постов
        from . import tgdeep
        return tgdeep.month(did, d0, last, ws) if tgdeep.flag_on(did, ws) else {}
    tgm = _block(errors, 'telegram', _tg, {})

    def _fn():   # (11.12, шаг 7) воронка: просмотры → переходы → «Старт» → вступили → заявки → продажи
        from . import funnel
        return funnel.report(did, d0, last, ws) if funnel.flag_on(did, ws) else {}
    fnl = _block(errors, 'funnel', _fn, {})

    def _cp():   # (11.12, шаг 8) чужие каналы: выбросы месяца, признаки обложек, разборы роликов
        from . import competitors
        return competitors.month(did, d0, last, ws) if competitors.flag_on(did, ws) else {}
    comp = _block(errors, 'competitors', _cp, {})

    def _wd():   # (11.12, шаг 9) слова и упаковка: сглаженный CTR групп, порог честности, остаток против ожидаемого, гипотезы, A/B
        from . import words
        return words.section(did, d0, d1, eps, ws) if words.flag_on(did, ws) else {}
    wd = _block(errors, 'words', _wd, {})
    def _all():   # (29.12) длинные, короткие и нарезки вместе — у новостей
        from . import mainstats, shorts
        return mainstats.together(d0, last, ws) if did == shorts.PARENT else {}
    both = _block(errors, 'together', _all, {}) or {}

    def _ww():   # (29.12) что заходит: признаки выпусков против результатов; что было на экране, когда уходили
        from . import whatworks
        return {'links': whatworks.links(eps), 'screen': whatworks.screen(whatworks._load(did, d0, last, ws)), 'titles': whatworks.titles(did, d0, last, ws), 'see': whatworks.visible(eps)}
    ww = _block(errors, 'whatworks', _ww, {}) or {}
    # полнота: каких дней и цифр нет
    days_total = (last - d0).days + 1 if last >= d0 else 0
    pub_days = sorted({e['published'] for e in eps if e.get('published')})
    missing_days = [(d0 + dt.timedelta(days=i)).isoformat() for i in range(days_total) if (d0 + dt.timedelta(days=i)).isoformat() not in pub_days]
    cov = {}
    for k, lab in (('yt_d1_views', 'YouTube 1-й день'), ('yt_d7_views', 'YouTube 7-й день'), ('ctr_w1', 'CTR 1-й недели'), ('ret_avg', 'удержание'),
                   ('yt_d7_avg_pct', '% просмотра'), ('fb_d7_views', 'Facebook 7-й день'), ('th_d7_views', 'Threads 7-й день'),
                   ('speech_fillers_per_min', 'разбор речи'), ('cost_usd', 'стоимость ИИ'), ('cover_template', 'метка обложки'),
                   ('stories', 'паспорт (сюжеты)'), ('news_items', 'фон дня')):
        miss = [e['id'] for e in eps if e.get(k) is None]
        cov[k] = {'label': lab, 'have': len(eps) - len(miss), 'of': len(eps), 'missing': miss[:40]}
    young = [e['id'] for e in eps if e.get('published') and (t - _date(e['published'])).days < AGE]
    notes = []
    if young:
        notes.append(f'{len(young)} выпуск(ов) моложе {AGE} дней — 7-го дня у них ещё нет; сравнение по ним — только по первым суткам (top3_d1).')
    if eps and not cov['ctr_w1']['have']:
        notes.append('CTR обложки нет ни у одного выпуска: проверь сбор (Статистика → «YouTube подробно»; у «Автоматизации» — YouTube Reporting API в проекте 636708243075).')
    if d0 < dt.date(2026, 12, 5):
        notes.append('История по дням ведётся с 05.12.2026, удержание и трафик — с 08.12, CTR — с 09.12: в начале декабря снимков нет.')
    if not flag_on(did, ws):
        notes.append('«Месячная статистика: фон дня и эксперименты» у направления выключена — фон дня не снимается каждый день.')
    deleted = [e['id'] for e in eps if e.get('deleted')]
    if deleted:
        notes.append(f'{len(deleted)} выпуск(ов) удалены из Студии: числа есть, меток (обложка, сюжеты, монтаж) нет.')
    completeness = {'days': days_total, 'days_with_episode': len(pub_days), 'days_without_episode': missing_days, 'episodes': len(eps),
                    'young_episodes': young, 'coverage': cov,
                    'news_bg_days': {'snapshot': sum(1 for v in bg.values() if v.get('src') == 'снимок'),
                                     'by_items': sum(1 for v in bg.values() if v.get('src') == 'по материалам'),
                                     'none': max(0, days_total - len([k for k in bg if k <= last]))},
                    'notes': notes}
    if not detail:
        for e in eps:
            e.pop('script_id', None)
    return {'v': VERSION, 'direction': {'id': did, 'name': d.get('name') or did, 'flag_on': flag_on(did, ws)}, 'month': m,
            'period': {'from': d0.isoformat(), 'to': d1.isoformat(), 'counted_to': last.isoformat()}, 'built_at': dt.datetime.now(TZ).isoformat(timespec='seconds'),
            'age_days': AGE, 'rules': RULES, 'metrics': METRICS, 'completeness': completeness, 'followers': fol, 'platforms': plats, 'top': top,
            'groups': groups, 'speech': {'weeks': weeks, 'fillers_top10': fillers}, 'production': prod, 'experiments': exp_out, 'comments': cm, 'telegram': tgm, 'funnel': fnl, 'competitors': comp, 'words': wd, 'together': both, 'whatworks': ww,
            'news_bg': [{'day': k.isoformat(), **v} for k, v in sorted(bg.items())], 'episodes': eps, 'errors': errors}


# ---------- таблица CSV (для Excel / Google Таблиц: «;», запятая в дробях, BOM) ----------
CSV_COLS = ['id', 'published', 'title', 'weekday', 'pub_hour', 'recorded_hour', 'minutes', 'stories', 'opening', 'open_kind', 'rubrics', 'cover_template', 'cover_color', 'cover_face',
            'threads', 'experiments', 'news_day', 'news_items', 'news_strong',
            'yt_d1_views', 'yt_d7_views', 'yt_d30_views', 'yt_d7_likes', 'yt_d7_comments', 'yt_d7_avg_pct', 'yt_d7_subs', 'yt_d7_watch_min',
            'ctr_w1', 'impressions_w1', 'ret_at30s', 'ret_at60s', 'ret_at120s', 'ret_at180s', 'ret_at300s', 'ret_at50', 'ret_avg', 'ret_steepest_min', 'ret_steepest_chapter', 'traffic_top',
            'cut_d1_views', 'fb_d1_views', 'fb_d7_views', 'fb_d7_likes', 'fb_d7_comments', 'fb_d7_shares', 'th_d1_views', 'th_d7_views', 'th_d7_likes', 'th_d7_comments',
            'tg_d7_views', 'speech_fillers_per_min', 'speech_wpm', 'speech_stumbles_per_min', 'speech_stops_long', 'speech_facts_pct',
            'speech_opinion_own_pct', 'montage_cut_min', 'inserts_total', 'inserts_placed', 'inserts_missed', 'doubts', 'rec_to_pub_min', 'cost_usd',
            'yt_h1_views', 'yt_h3_views', 'yt_h6_views', 'yt_h24_views', 'yt_h24_x',
            # (10.12, шаг 4) признаки выпуска и удержание подробно
            'ret_hook1', 'ret_hook2', 'ret_hook3', 'hook_kind', 'ret_rel', 'ret_loss_rel_min', 'ret_strongest', 'ret_bare_vs_all',
            'f_intro_s', 'f_first_insert_s', 'f_inserts_per_min', 'f_avg_shot_s', 'f_host_share', 'f_bare_n', 'f_bare_s',
            'f_story_med_s', 'f_story_max_s', 'f_wpm', 'f_pauses_s', 'f_long_pauses', 'f_mem_new', 'f_mem_dev', 'f_mem_rep',
            'drops_fillers', 'drops_stumbles', 'drops_pause_s', 'vr_top_cause',
            # (25.12, задача 85) повторы и вода в сценарии: слов, глав, пустых связок, вопросов, самая расползшаяся тема и в скольких она главах, повторных фраз, % тезисов-пересказов
            'txt_words', 'txt_chapters', 'txt_links', 'txt_questions', 'txt_theme', 'txt_theme_chapters', 'txt_said', 'txt_opinion_same',
            # (11.12, шаг 10) тембр и подача голоса
            'v_pitch_hz', 'v_pitch_st', 'v_label', 'v_loud_db', 'v_loud_range_db', 'v_end_st', 'v_end_db', 'v_mono_min', 'drops_v_st',
            # (11.12, шаг 6) комментарии и Facebook/Threads подробно
            'cm_n', 'cm_pos', 'cm_neg', 'cm_spam', 'cm_topic', 'cm_yo_n', 'cm_fa_n', 'cm_th_n', 'fb_d7_avg_s', 'fb_d7_watch_min', 'fb_d7_complete', 'fb_d7_ret50',
            'th_d7_reposts', 'th_d7_quotes', 'th_d7_shares',
            # (11.12, шаг 7) Telegram подробно
            'tg_d7_shares', 'tg_d7_reactions', 'tg_d7_views_24h',
            # (11.12, шаг 9) слова и упаковка
            'w_t_name', 'w_t_who', 'w_t_num', 'w_t_q', 'w_t_emo', 'w_t_explain', 'w_t_urgent', 'w_t_quote', 'w_t_len', 'w_t_neg',
            'w_c_words', 'w_c_num', 'w_c_name', 'w_c_emo', 'w_o_main', 'w_o_num', 'w_o_q', 'w_o_emo', 'w_expected', 'w_resid']


def to_csv(pack: dict) -> str:
    def cell(v):
        if v is None:
            return ''
        if isinstance(v, (list, tuple)):
            return ', '.join(str(x) for x in v)
        if isinstance(v, dict):
            return ', '.join(f'{k} {x}' for k, x in v.items())
        if isinstance(v, float):
            return ('%.4f' % v).rstrip('0').rstrip('.').replace('.', ',')
        return str(v)
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=';', lineterminator='\r\n')
    w.writerow(CSV_COLS)
    for e in pack.get('episodes') or []:
        w.writerow([cell(e.get(c)) for c in CSV_COLS])
    return '\ufeff' + buf.getvalue()


def brief(pack: dict) -> dict:
    """Короткая сводка пакета для экрана «Месяц» (без строк выпусков)."""
    return {k: pack.get(k) for k in ('v', 'direction', 'month', 'period', 'built_at', 'completeness', 'followers', 'platforms', 'top', 'production',
                                      'experiments', 'comments', 'telegram', 'funnel', 'competitors', 'words', 'together', 'whatworks', 'errors')} | {'speech_weeks': (pack.get('speech') or {}).get('weeks') or [],
                                                                    'news_bg': pack.get('news_bg') or [], 'episodes_n': len(pack.get('episodes') or [])}
