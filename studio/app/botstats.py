"""Статистика в боте (11.12, «Аналитик» шаг 10, часть А). Переключатель «Статистика в боте» (fx_bot_stats), вкл. у новостей.

n8n К2 «Пульт» получает сообщение Алекса, «Разбор команды» узнаёт команду (/вчера, /сравни 12.12 15.12 …) или отдаёт свободный текст,
и зовёт /internal/bot. Здесь:
- команду со слешем разбирает код (parse);
- свободный текст («как вчерашний выпуск?») — Claude Haiku 5.5 через шлюз К10 только выбирает команду и даты (инструмент intent),
  инструкция в кэше на час; не ответил — запасной ход: ключевые слова кодом;
- все числа — из Студии (месячный пакет, ровесники, разбор видео, конкуренты, воронка, расходы), ИИ чисел не пишет.
Ответ — HTML для Telegram (≤ 3900 знаков); /месяц ещё присылает PDF автоотчёта, если он готов.
"""
import datetime as dt
import html
import json
import logging
import re
import statistics

from . import config, db
from .flow import runs as flow   # процесс ведёт n8n или Студия — решает движок (23.12, задача 80)

log = logging.getLogger('botstats')
TZ = dt.timezone(dt.timedelta(hours=2))
try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo('Europe/Sofia')
except Exception:   # noqa
    pass

CMDS = {   # команда → (слова, что отвечает)
    'yesterday': (('вчера', 'yesterday'), 'итог суток, CTR, крючок, где уходили'),
    'today': (('сегодня', 'today'), 'сегодняшний выпуск против ровесников'),
    'week': (('неделя', 'week'), 'сводка за 7 дней'),
    'month': (('месяц', 'month'), 'сводка месяца и PDF автоотчёта'),
    'compare': (('сравни', 'compare'), 'два выпуска рядом: /сравни 12.12 15.12'),
    'covers': (('обложки', 'covers'), 'шаблоны обложек: выпусков, сглаженный CTR'),
    'experiments': (('опыты', 'эксперименты', 'experiments'), 'что проверяем и сколько осталось до вывода'),
    'drops': (('уходы', 'drops'), '3 места ухода зрителей: /уходы 10.12'),
    'competitors': (('конкуренты', 'competitors'), 'выбросы чужих каналов за неделю'),
    'health': (('здоровье', 'health'), 'состояние сборов и сервера'),
    'costs': (('расходы', 'costs'), 'траты на ИИ и баланс'),
    'noda': (('noda', 'нода'), 'переходы и заявки NODA за неделю'),
    'stats': (('стат', 'stats', 'статистика'), 'список этих команд'),
}
WORD2CMD = {w: k for k, (ws_, _) in CMDS.items() for w in ws_}
NODA_DIR = 'avtomatizaciya-i-uroki'
WEBHOOK = '/webhook/studio-analyst'
MIN_N = 5
PLAT = (('youtube', 'YouTube', 'yt'), ('facebook', 'Facebook', 'fb'), ('threads', 'Threads', 'th'), ('instagram', 'Instagram', 'ig'),
        ('telegram', 'Telegram', 'tg'))


# ---------- мелочи ----------
def esc(x) -> str:
    return html.escape(str(x if x is not None else ''), quote=False)


def num(v) -> str:
    if v is None:
        return '—'
    try:
        v = float(v)
    except (TypeError, ValueError):
        return esc(v)
    if abs(v - round(v)) < 1e-9:
        return f'{int(round(v)):,}'.replace(',', ' ')
    return f'{v:.1f}'.replace('.', ',')


def pct(v, digits=1) -> str:
    if v is None:
        return '—'
    return (f'{float(v) * 100:.{digits}f}'.replace('.', ',')) + '%'


def mmss(sec) -> str:
    if sec is None:
        return ''
    sec = int(sec)
    return f'{sec // 60}:{sec % 60:02d}'


def today() -> dt.date:
    return dt.datetime.now(TZ).date()


def ddmm(d) -> str:
    if isinstance(d, str):
        try:
            d = dt.date.fromisoformat(d[:10])
        except ValueError:
            return d
    return d.strftime('%d.%m') if d else ''


def flag_on(did: str = 'news', ws: str = config.WORKSPACE) -> bool:
    try:
        r = db.q1('SELECT fx_bot_stats FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, did or 'news')) or {}
    except Exception:   # noqa — колонки ещё нет
        return False
    return str(r.get('fx_bot_stats') or 'FALSE').upper() == 'TRUE'


def link(path: str) -> str:
    return (config.PUBLIC_URL or '') + '/' + path.lstrip('/') if config.PUBLIC_URL else ''


# ---------- разбор команды кодом ----------
DATE_RE = re.compile(r'(?<!\d)(\d{1,2})[./-](\d{1,2})(?:[./-](\d{2,4}))?(?!\d)')


def parse_dates(text: str, base: dt.date | None = None) -> list:
    base = base or today()
    out = []
    low = (text or '').lower()
    for w, k in (('позавчера', 2), ('вчера', 1), ('сегодня', 0)):
        if re.search(r'\b' + w, low):
            out.append(base - dt.timedelta(days=k))
            low = re.sub(r'\b' + w + r'\w*', ' ', low)
    for m in DATE_RE.finditer(text or ''):
        d, mo, y = int(m.group(1)), int(m.group(2)), m.group(3)
        yy = int(y) + (2000 if y and len(y) == 2 else 0) if y else base.year
        try:
            x = dt.date(yy, mo, d)
        except ValueError:
            continue
        if not y and x > base + dt.timedelta(days=1):   # «28.12» в январе — прошлый год
            x = dt.date(yy - 1, mo, d)
        out.append(x)
    return out


def parse(text: str) -> tuple:
    """'/сравни 12.12 15.12' → ('compare', [даты], остальное). Не команда статистики — (None, [], текст)."""
    t = (text or '').strip()
    m = re.match(r'^/?([\wё]+)(?:@\w+)?\s*(.*)$', t, re.I | re.S)
    if not m or not t.startswith('/'):
        return None, parse_dates(t), t
    cmd = WORD2CMD.get(m.group(1).lower())
    return cmd, parse_dates(m.group(2)), m.group(2).strip()


KEYWORDS = (('compare', r'сравн'), ('drops', r'уход|уходил|бросал|теря|слива'), ('covers', r'обложк|превью|ctr'), ('experiments', r'опыт|эксперимент|тест'),
            ('competitors', r'конкурент|чуж\w+ канал'), ('costs', r'расход|трат|баланс|деньг|денег|стоим|прожёг|прожег|клод'), ('health', r'здоров|сбор|сломал|ошибк|сервер'),
            ('noda', r'noda|нода|воронк|заявк'), ('month', r'месяц|отч[её]т'), ('week', r'недел'), ('today', r'сегодня'), ('yesterday', r'вчера|вчерашн'))


def guess(text: str) -> str | None:
    low = (text or '').lower()
    for k, rx in KEYWORDS:
        if re.search(rx, low):
            return k
    return None


INTENT_TOOL = {'name': 'intent', 'description': 'Какую команду статистики хочет человек и за какие даты.', 'input_schema': {
    'type': 'object', 'properties': {
        'cmd': {'type': 'string', 'enum': list(CMDS) + ['none']},
        'dates': {'type': 'array', 'items': {'type': 'string', 'description': 'YYYY-MM-DD'}, 'maxItems': 2}},
    'required': ['cmd']}}
INTENT_SYSTEM = """Ты — разборщик команд в Telegram-боте автора русскоязычного новостного YouTube-канала «Без сказок» (и второго направления NODA про автоматизацию).
Автор пишет боту свободным текстом, часто голосом через расшифровку, с опечатками и матом. Твоя задача — только понять, какую команду статистики он хочет,
и за какие даты. Сам ничего не отвечай и чисел не придумывай: числа бот возьмёт из базы. Ответ — только инструментом intent.

Команды:
- yesterday — как прошёл вчерашний выпуск: просмотры за сутки, CTR обложки, крючок (первые секунды), где уходили зрители.
- today — как идёт сегодняшний выпуск против прошлых выпусков в том же возрасте («ровесников»), по площадкам.
- week — сводка за 7 дней: сколько выпусков, просмотры, лучший выпуск.
- month — сводка месяца и PDF месячного автоотчёта.
- compare — сравнить два выпуска (даты двух выпусков).
- covers — какие шаблоны обложек лучше: CTR по шаблонам.
- experiments — какие опыты идут и сколько выпусков осталось до вывода.
- drops — где именно уходили зрители в выпуске (одна дата), с причинами по кадрам.
- competitors — что выстрелило у чужих каналов за неделю.
- health — всё ли работает: сборы статистики, сервер, ошибки.
- costs — сколько потрачено на ИИ, какой баланс.
- noda — переходы и заявки по меткам NODA (воронка Telegram-бота) за неделю.
- stats — человек просит список команд статистики.
- none — сообщение не про статистику (просьба написать сценарий, приветствие, вопрос не по теме).

Даты: верни в dates в формате YYYY-MM-DD. «Вчера», «вчерашний» — вчера от сегодняшней даты; «позавчера» — на 2 дня раньше; «в понедельник» — последний
прошедший понедельник; «12-го» — 12-е число текущего месяца (если оно в будущем — прошлого месяца). Для compare — две даты по порядку. Дат нет — пустой список.
Примеры: «как вчерашний выпуск?» → yesterday; «а где вчера сливались люди» → drops + вчера; «сравни выпуск 12 и 15 числа» → compare + две даты;
«чё по обложкам» → covers; «сколько я там прожёг на клода» → costs; «всё ли собирается» → health; «напиши сценарий» → none."""


def _haiku_intent(text: str) -> dict:
    user = f'Сегодня {today().isoformat()} ({("пн", "вт", "ср", "чт", "пт", "сб", "вс")[today().weekday()]}). Сообщение автора: «{text[:600]}»'
    body = {'episode_id': 'bot-intent', 'purpose': 'bot_intent',
            'body': {'model': 'claude-haiku-5-5', 'max_tokens': 1000,
                     'system': [{'type': 'text', 'text': INTENT_SYSTEM, 'cache_control': {'type': 'ephemeral', 'ttl': '1h'}}],
                     'messages': [{'role': 'user', 'content': user}], 'tools': [INTENT_TOOL], 'tool_choice': {'type': 'auto'}}}
    r = flow.post(WEBHOOK, body, 60)
    if r.status_code != 200:
        raise RuntimeError(f'К10 ответил {r.status_code}')
    j = r.json()
    j = (j[0] if j else {}) if isinstance(j, list) else j
    if j.get('error'):
        raise RuntimeError('Claude: ' + str(j['error'])[:200])
    blk = next((b for b in j.get('content') or [] if isinstance(b, dict) and b.get('type') == 'tool_use' and b.get('name') == 'intent'), None)
    if blk:
        return blk.get('input') or {}
    m = re.search(r'\{[\s\S]*\}', '\n'.join(b.get('text') or '' for b in j.get('content') or [] if isinstance(b, dict)))
    if m:
        return json.loads(m.group(0))
    raise RuntimeError('Claude не выбрал команду')


def understand(text: str, use_ai: bool = True) -> tuple:
    """Свободный текст → (команда, даты, кто понял). Haiku; не вышло — ключевые слова кодом."""
    if use_ai:
        try:
            it = _haiku_intent(text)
            cmd = it.get('cmd')
            dates = []
            for x in it.get('dates') or []:
                try:
                    dates.append(dt.date.fromisoformat(str(x)[:10]))
                except ValueError:
                    pass
            if cmd in CMDS or cmd == 'none':
                return (None if cmd == 'none' else cmd), dates or parse_dates(text), 'haiku'
        except Exception as e:   # noqa — запасной ход ниже
            log.warning('бот: Haiku не понял: %s', e)
    return guess(text), parse_dates(text), 'code'


# ---------- данные выпусков ----------
def _episodes(did: str, ws: str) -> tuple:
    from . import monthpack
    items, arch = monthpack._all_episodes(did, ws)
    items.sort(key=lambda x: (x[0], x[1]['row'].get('created_at') or dt.datetime.min.replace(tzinfo=dt.timezone.utc)))
    return items, arch


def _row(item, arch, ws, detail=True) -> dict:
    from . import monthpack
    return monthpack._one(item, arch, ws, detail)


def _on_day(items, d: dt.date):
    xs = [it for day, it in items if day == d]
    return xs[-1] if xs else None


def _latest_before(items, d: dt.date):
    xs = [(day, it) for day, it in items if day <= d]
    return xs[-1] if xs else (None, None)


def _now_views(eid: str, ws: str) -> dict:
    from . import stats
    try:
        return stats._nums(ws).get(eid) or {}
    except Exception:   # noqa
        return {}


def _views_line(eid: str, o: dict, ws: str, age: str = '') -> str:
    cur = _now_views(eid, ws)
    parts = []
    for p, lab, k in PLAT:
        v = o.get(f'{k}_{age}_views') if age else None
        if v is None:
            v = (cur.get(p) or {}).get('views')
        if v is None and p not in (o.get('platforms') or []):
            continue
        parts.append(f'{lab} <b>{num(v)}</b>')
    return ' · '.join(parts) or 'чисел пока нет'


def _detail(eid: str, ws: str) -> dict:
    from . import ytdeep
    try:
        return ytdeep.detail(eid, ws) or {}
    except Exception as e:   # noqa
        log.warning('бот: удержание %s: %s', eid, e)
        return {}


def _hook_line(d: dict) -> str:
    hk = d.get('hook') or []
    return ' · '.join(f'{h.get("t")} — <b>{pct(h.get("r"), 0)}</b>' for h in hk[:3]) if hk else ''


def _main_drop(d: dict) -> dict | None:
    dr = (d.get('hotspots') or {}).get('drops') or []
    return max(dr, key=lambda h: h.get('value') or 0) if dr else None


def _drop_text(h: dict) -> str:
    s = f'{h.get("from_t")}–{h.get("t")} <b>−{pct(h.get("value"))}</b>'
    if h.get('chapter'):
        s += f' · «{esc(h["chapter"])}»'
    if h.get('insert') is not None:
        s += f' · на экране: {esc(h.get("insert") or "ведущий без вставки")}'
    sp = h.get('speech') or {}
    said = [f'паразитов {sp["fillers"]}' if sp.get('fillers') else '', f'пауза {num(sp["pause_s"])} с' if sp.get('pause_s') else '']
    if any(said):
        s += ' · ' + ', '.join(x for x in said if x)
    return s


# ---------- ответы ----------
def a_help(**_) -> str:
    rows = [f'/{v[0][0]} — {esc(v[1])}' for k, v in CMDS.items() if k != 'stats']
    return '📊 <b>Статистика</b>\n' + '\n'.join(rows) + '\n\nМожно и словами: «как вчерашний выпуск?», «где уходили 10.12?».'


def a_yesterday(did, ws, dates=None, **_) -> str:
    items, arch = _episodes(did, ws)
    want = (dates or [today() - dt.timedelta(days=1)])[0]
    it = _on_day(items, want)
    note = ''
    if not it:
        day, it = _latest_before(items, want)
        if not it:
            return 'Опубликованных выпусков пока нет.'
        note = f'{ddmm(want)} выпуска не было — показываю последний, {ddmm(day)}.\n'
    o = _row(it, arch, ws)
    d = _detail(o['id'], ws)
    lines = [f'📊 <b>{ddmm(o.get("published"))}</b> — «{esc(o.get("title"))}»', note.strip()]
    lines.append('Просмотры: ' + _views_line(o['id'], o, ws, 'd1') + (' (за 1-е сутки)' if o.get('yt_d1_views') is not None else ' (сейчас)'))
    if o.get('yt_h24_x') is not None:
        lines.append(f'YouTube за 24 ч: ×{num(o["yt_h24_x"])} к ровесникам')
    if o.get('ctr_w1') is not None:
        lines.append(f'CTR обложки: <b>{pct(o["ctr_w1"])}</b> при {num(o.get("impressions_w1"))} показах' +
                     (' — показов мало, выводы рано' if (o.get('impressions_w1') or 0) < 1000 else ''))
    else:
        lines.append('CTR обложки: YouTube ещё не отдал (обычно через ~2 суток).')
    hk = _hook_line(d)
    lines.append('Крючок: ' + hk if hk else 'Крючок и уходы: кривой удержания ещё нет (YouTube отдаёт через ~2 суток).')
    md = _main_drop(d)
    if md:
        lines.append('Главный уход: ' + _drop_text(md))
    if o.get('ret_avg') is not None:
        lines.append(f'Средний досмотр: {pct(o["ret_avg"])}')
    if o.get('v_label'):
        lines.append(f'Голос: {esc(o["v_label"])} ({num(o.get("v_pitch_st"))} полутона)')
    if o.get('cm_n'):
        lines.append(f'Комментариев: {num(o["cm_n"])}' + (f', негатив {pct(o.get("cm_neg"), 0)}' if o.get('cm_neg') is not None else ''))
    day = next((d_ for d_, x in items if x is it), None)
    lines += together_lines(did, ws, day, day) if day else []
    u = link(f'#/stats?yt=1&dir={did}&ep={o["id"]}')
    if u:
        lines.append(f'<a href="{u}">Подробно в Студии</a>')
    return '\n'.join(x for x in lines if x)


AGE_RU = {'h1': '1 ч', 'h3': '3 ч', 'h6': '6 ч', 'h24': '24 ч', 'd7': '7 дн'}


def a_today(did, ws, dates=None, **_) -> str:
    from . import peers
    items, arch = _episodes(did, ws)
    want = (dates or [today()])[0]
    it = _on_day(items, want)
    if not it:
        day, it = _latest_before(items, want)
        if not it:
            return 'Опубликованных выпусков пока нет.'
        head = f'{ddmm(want)} выпуска ещё нет — последний, {ddmm(day)}.'
    else:
        head = ''
    r = it['row']
    from . import stats
    title = stats._title(r)
    lines = [f'⏱ <b>{esc(title)}</b>', head]
    vp = None
    try:
        vp = peers.vs_peers(r['id'], ws)
    except Exception as e:   # noqa
        log.warning('бот: ровесники: %s', e)
    if not vp:
        lines.append('Ранних замеров нет (их собирают первые сутки после публикации).')
        lines.append('Сейчас: ' + _views_line(r['id'], {'platforms': list(it.get('dests') or {})}, ws))
        return '\n'.join(x for x in lines if x)
    lines.append(f'Возраст: {vp["age_min"] // 60} ч {vp["age_min"] % 60} мин. Против ровесников (медиана прошлых выпусков в том же возрасте):')
    for p, v in vp['platforms'].items():
        ages = v.get('ages') or {}
        k = list(ages)[-1] if ages else None
        if not k:
            continue
        c = ages[k]
        if c.get('ratio') is not None and (c.get('n') or 0) >= 3:
            arrow = '🔥' if c['ratio'] >= 1.8 else '🔻' if c['ratio'] <= 0.55 else '➖'
            lines.append(f'{arrow} {esc(v["label"])}: {num(c.get("x"))} за {AGE_RU.get(k, k)} — медиана {num(c.get("med"))}, <b>×{num(round(c["ratio"], 2))}</b> (ровесников {c.get("n")})')
        else:
            lines.append(f'➖ {esc(v["label"])}: {num(c.get("x"))} за {AGE_RU.get(k, k)} — ровесников мало, сравнивать рано')
    return '\n'.join(x for x in lines if x)


def together_lines(did, ws, d0: dt.date, d1: dt.date) -> list:
    """«Вместе с короткими и нарезками»: сумма роликов, просмотров, лайков и комментариев (29.12, Алекс: «суммарно записывай») — у новостей и коротких."""
    from . import mainstats, shorts
    try:
        if did != shorts.PARENT and not db.q1("SELECT 1 AS x FROM studio_directions WHERE workspace_id = %s AND id = %s "
                                              "AND to_jsonb(studio_directions)->>'format' = 'vertical'", (ws, did)):
            return []
        t = mainstats.together(d0, d1, ws)
    except Exception as e:   # noqa — без суммы ответ всё равно полезен
        log.warning('бот: всё вместе: %s', e)
        return []
    if not t:
        return []
    rows = {r['key']: r for r in t['rows']}
    a = rows['all']
    if a['n'] <= max(rows['long']['n'], rows['short']['n']):      # кроме длинных (или коротких) ничего не выходило — складывать нечего
        return []
    parts = [f'{nm} {num(rows[k]["views"])}' for k, nm in (('long', 'длинные'), ('short', 'короткие'), ('cuts', 'нарезки')) if rows[k]['n']]
    out = [f'🧮 Всё вместе: роликов {a["n"]}, просмотров <b>{num(a["views"])}</b> ({" · ".join(parts)}), лайков {num(a["likes"])}, комментариев {num(a["comments"])}']
    if t.get('threads'):
        out.append(f'Threads отдельно: {num(t["threads"])}')
    if t.get('closed'):
        out.append(f'Закрытых нарезок: {t["closed"]} — их никто не видит')
    return out


def _period(did, ws, d0, d1) -> list:
    items, arch = _episodes(did, ws)
    return [(day, _row(it, arch, ws, False)) for day, it in items if d0 <= day <= d1]


def a_week(did, ws, **_) -> str:
    t = today()
    d0 = t - dt.timedelta(days=6)
    eps = _period(did, ws, d0, t)
    if not eps:
        return f'За 7 дней ({ddmm(d0)}–{ddmm(t)}) выпусков не было.'
    lines = [f'🗓 <b>Неделя {ddmm(d0)}–{ddmm(t)}</b>: выпусков {len(eps)}']
    for p, lab, k in PLAT:
        vs = []
        for _, o in eps:
            v = (_now_views(o['id'], ws).get(p) or {}).get('views')
            if v is not None:
                vs.append(v)
        if vs:
            lines.append(f'{lab}: всего <b>{num(sum(vs))}</b>, медиана на выпуск {num(round(statistics.median(vs)))}')
    best = max(eps, key=lambda e: (_now_views(e[1]['id'], ws).get('youtube') or {}).get('views') or -1)
    bv = (_now_views(best[1]['id'], ws).get('youtube') or {}).get('views')
    if bv is not None:
        lines.append(f'Лучший на YouTube: {ddmm(best[0])} «{esc(best[1].get("title"))}» — {num(bv)}')
    ctr = [o['ctr_w1'] for _, o in eps if o.get('ctr_w1') is not None]
    if ctr:
        lines.append(f'CTR обложки, медиана: {pct(statistics.median(ctr))} (по {len(ctr)} выпускам)')
    ra = [o['ret_avg'] for _, o in eps if o.get('ret_avg') is not None]
    if ra:
        lines.append(f'Средний досмотр, медиана: {pct(statistics.median(ra))}')
    lines += together_lines(did, ws, d0, t)
    u = link('#/stats' + (f'?dir={did}' if did else ''))
    if u:
        lines.append(f'<a href="{u}">Статистика в Студии</a>')
    return '\n'.join(lines)


MONTHS = ('январ', 'феврал', 'март', 'апрел', 'ма[йя]', 'июн', 'июл', 'август', 'сентябр', 'октябр', 'ноябр', 'декабр')


def month_arg(rest: str, base: dt.date) -> str | None:
    """«2026-11», «11.2026», «ноябрь», «прошлый» → '2026-11'; нет — None."""
    low = (rest or '').lower()
    m = re.search(r'(20\d\d)[-./](\d{1,2})(?!\d)', low) or None
    if m:
        return f'{int(m.group(1))}-{int(m.group(2)):02d}'
    m = re.search(r'(?<!\d)(\d{1,2})[./](20\d\d)', low)
    if m:
        return f'{int(m.group(2))}-{int(m.group(1)):02d}'
    for i, w in enumerate(MONTHS, 1):
        if re.search(r'\b' + w, low):
            y = base.year if i <= base.month else base.year - 1
            return f'{y}-{i:02d}'
    if re.search(r'прошл', low):
        return (base.replace(day=1) - dt.timedelta(days=1)).strftime('%Y-%m')
    return None


def a_month(did, ws, dates=None, send_pdf=True, rest='', **_) -> str:
    from . import analyst, monthpack
    t = today()
    month = month_arg(rest, t) or (dates[0] if dates else (t.replace(day=1) - dt.timedelta(days=1) if t.day <= 7 else t)).strftime('%Y-%m')
    pk = monthpack.brief(monthpack.build(did, month))
    lines = [f'📅 <b>Месяц {month}</b>: выпусков {num(pk.get("episodes_n"))}']
    for p, lab, k in PLAT:
        tp = (pk.get('platforms') or {}).get(p) or {}
        if tp.get('views_d7_sum') is not None:
            lines.append(f'{lab} на 7-й день: всего {num(tp["views_d7_sum"])}, медиана на выпуск {num(tp.get("views_d7_median"))} (выпусков {tp.get("episodes_d7")})')
        elif tp.get('views_d1_median') is not None:
            lines.append(f'{lab} за 1-е сутки: медиана {num(tp["views_d1_median"])} (выпусков {tp.get("episodes_d1")})')
        for sp in (tp.get('spikes') or [])[:2]:
            lines.append(f'   всплеск: {ddmm(sp.get("published"))} «{esc((sp.get("title") or "")[:50])}» ×{num(sp.get("x"))}')
    for p, v in (pk.get('followers') or {}).items():
        if isinstance(v, dict) and v.get('start') is not None:
            lab = dict((a, b) for a, b, _ in PLAT).get(p, p)
            lines.append(f'Подписчики {esc(lab)}: {num(v["start"])} → <b>{num(v["end"])}</b> ({"+" if v.get("delta", 0) >= 0 else ""}{num(v.get("delta"))})')
    _m, m0, m1 = monthpack.month_range(month)
    lines += together_lines(did, ws, m0, min(m1, t))
    rep = {}
    try:
        rep = (analyst.view(did, month, ws) or {}).get('report') or {}
    except Exception as e:   # noqa
        log.warning('бот: отчёт: %s', e)
    if rep.get('id') and rep.get('has_pdf'):
        if send_pdf:
            try:
                analyst.send_report(rep['id'])
                lines.append('PDF автоотчёта прислал отдельным сообщением.')
            except Exception as e:   # noqa
                lines.append(f'PDF автоотчёта не отправился: {esc(str(e)[:120])}')
    else:
        lines.append('Автоотчёт за этот месяц ещё не собран (сам собирается 3-го числа следующего месяца).')
    u = link('#/month')
    if u:
        lines.append(f'<a href="{u}">«Месяц» в Студии</a>')
    return '\n'.join(lines)


CMP_ROWS = (('Опубликован', lambda o: ddmm(o.get('published'))), ('YouTube на 7-й день', lambda o: num(o.get('yt_d7_views'))),
            ('YouTube за 1-е сутки', lambda o: num(o.get('yt_d1_views'))), ('CTR обложки', lambda o: pct(o.get('ctr_w1'))),
            ('Обложка', lambda o: esc(cover_name(o.get('cover_template')) or '—')), ('Средний досмотр', lambda o: pct(o.get('ret_avg'))),
            ('Крючок (3-я точка)', lambda o: pct(o.get('ret_hook3'), 0)), ('Длина', lambda o: (num(o.get('minutes')) + ' мин') if o.get('minutes') else '—'),
            ('Сюжетов', lambda o: num(o.get('stories'))), ('Сюжет, медиана', lambda o: mmss(o.get('f_story_med_s')) or '—'),
            ('Слов в минуту', lambda o: num(o.get('f_wpm') or o.get('speech_wpm'))), ('Паразиты в минуту', lambda o: num(o.get('speech_fillers_per_min'))),
            ('Голос', lambda o: esc(o.get('v_label') or '—')), ('Теряем в минуту', lambda o: (num(o.get('ret_loss_rel_min')) + '%') if o.get('ret_loss_rel_min') is not None else '—'),
            ('Сильный сюжет', lambda o: esc((o.get('ret_strongest') or '—')[:40])))


def a_compare(did, ws, dates=None, **_) -> str:
    dates = list(dates or [])
    items, arch = _episodes(did, ws)
    if len(dates) < 2:
        if len(items) >= 2 and not dates:
            dates = [items[-2][0], items[-1][0]]
        else:
            return 'Напиши две даты: /сравни 12.12 15.12'
    rows = []
    for d in dates[:2]:
        it = _on_day(items, d)
        if not it:
            return f'{ddmm(d)} выпуска нет. Даты выпусков рядом: ' + ', '.join(ddmm(x) for x, _ in items if abs((x - d).days) <= 4) or '—'
        rows.append(_row(it, arch, ws, False))
    a, b = rows
    lines = [f'⚖️ <b>{ddmm(a.get("published"))}</b> «{esc(a.get("title"))[:60]}»\n    против <b>{ddmm(b.get("published"))}</b> «{esc(b.get("title"))[:60]}»', '']
    for lab, fn in CMP_ROWS[1:]:
        x, y = fn(a), fn(b)
        if x in ('—', '') and y in ('—', ''):
            continue
        lines.append(f'{lab}: {x} | {y}')
    lines.append('\nМеньше 7 дней у выпуска — сравнивай по первым суткам.')
    return '\n'.join(lines)


def cover_name(t) -> str:
    from . import cover
    return cover.name_ru(t)


def a_covers(did, ws, **_) -> str:
    t = today()
    eps = [o for _, o in _period(did, ws, t - dt.timedelta(days=60), t)]
    have = [o for o in eps if o.get('ctr_w1') is not None and (o.get('impressions_w1') or 0) > 0]
    if not have:
        return 'CTR обложек пока нет ни у одного выпуска за 60 дней (YouTube отдаёт его через ~2 суток после выхода).'
    clicks = sum(o['ctr_w1'] * o['impressions_w1'] for o in have)
    imps = sum(o['impressions_w1'] for o in have)
    base = clicks / imps
    prior = 2000.0   # сглаживание: как будто у шаблона ещё 2000 показов с CTR канала
    g = {}
    for o in eps:
        k = o.get('cover_template') or 'без шаблона'
        g.setdefault(k, []).append(o)
    lines = [f'🖼 <b>Обложки за 60 дней</b> — CTR канала {pct(base)}. Сглаженный CTR: как будто у шаблона ещё 2000 показов со средним CTR.']
    rows = []
    for k, xs in g.items():
        hv = [o for o in xs if o.get('ctr_w1') is not None and (o.get('impressions_w1') or 0) > 0]
        c = sum(o['ctr_w1'] * o['impressions_w1'] for o in hv)
        im = sum(o['impressions_w1'] for o in hv)
        sm = (c + prior * base) / (im + prior)
        rows.append((sm, k, len(xs), len(hv)))
    for sm, k, n, nh in sorted(rows, reverse=True):
        verdict = 'пока непонятно' if nh < MIN_N else ('лучше среднего' if sm > base * 1.15 else 'хуже среднего' if sm < base * 0.85 else 'как все')
        lines.append(f'• {esc(cover_name(k))}: выпусков {n} (с CTR {nh}), сглаженный CTR <b>{pct(sm)}</b> — {verdict}')
    lines.append(f'Вывод — только от {MIN_N} выпусков с CTR и разницы больше ±15 %.')
    return '\n'.join(lines)


def a_experiments(did, ws, **_) -> str:
    from . import monthpack
    xs = [e for e in monthpack.exp_list(did, ws) if e.get('status') in ('planned', 'running')]
    if not xs:
        return 'Сейчас опытов нет. Предложения — в «Месяц · отчёт» (кнопка «Принять» у совета).'
    lines = ['🧪 <b>Опыты</b>']
    for e in xs[:10]:
        st = 'идёт' if e['status'] == 'running' else 'в плане'
        s = f'• <b>{esc(e.get("title") or e.get("code"))}</b> — {st}'
        if e.get('mode') == 'marks':
            m = e.get('marks') or []
            test = sum(1 for x in m if x.get('arm') == 'test')
            base = sum(1 for x in m if x.get('arm') != 'test')
            left = max(0, MIN_N - test) + max(0, MIN_N - base)
            s += f': вариант {test}, база {base} — ' + (f'до вывода ещё {left} выпусков' if left else 'хватает на вывод')
        else:
            if e.get('started'):
                s += f', с {ddmm(e["started"])}'
            if e.get('ends'):
                dleft = (dt.date.fromisoformat(e['ends']) - today()).days
                s += f', до {ddmm(e["ends"])}' + (f' (ещё {dleft} дн.)' if dleft > 0 else ' — пора подводить итог')
        if e.get('metric'):
            s += f'. Смотрим: {esc(e["metric"])}'
        lines.append(s)
    return '\n'.join(lines)


def a_drops(did, ws, dates=None, **_) -> str:
    from . import video_review
    items, arch = _episodes(did, ws)
    want = (dates or [today() - dt.timedelta(days=1)])[0]
    it = _on_day(items, want)
    if not it:
        day, it = _latest_before(items, want)
        if not it:
            return 'Опубликованных выпусков пока нет.'
    r = it['row']
    from . import stats
    head = f'📉 <b>Где уходили</b>: {ddmm(want if _on_day(items, want) else day)} «{esc(stats._title(r))}»'
    vr = {}
    try:
        vr = video_review.public(r['id'], ws)
    except Exception:   # noqa
        pass
    lines = [head]
    spots = [s for s in (vr.get('spots') or []) if s.get('kind') == 'drop'] if vr.get('status') == 'ready' else []
    if spots:
        spots = sorted(spots, key=lambda s: -(s.get('value') or 0))[:3]
        for s in sorted(spots, key=lambda s: s.get('sec') or 0):
            x = f'• {esc(s.get("from_t"))}–{esc(s.get("t"))} −{pct(s.get("value"))}'
            if s.get('cause_ru'):
                x += f' — <b>{esc(s["cause_ru"])}</b>'
            if s.get('chapter'):
                x += f' · «{esc(s["chapter"])}»'
            if s.get('seen'):
                x += f'\n   на кадрах: {esc(s["seen"])[:160]}'
            lines.append(x)
        lines.append('Причины — догадка Gemini по кадрам и словам, проверяй глазами.')
    else:
        d = _detail(r['id'], ws)
        dr = sorted((d.get('hotspots') or {}).get('drops') or [], key=lambda h: -(h.get('value') or 0))[:3]
        if not dr:
            return head + '\nКривой удержания ещё нет (YouTube отдаёт через ~2 суток).'
        for h in sorted(dr, key=lambda h: h.get('sec') or 0):
            lines.append('• ' + _drop_text(h))
        lines.append({'nokey': 'Разбор по кадрам ждёт ключ Gemini.', 'none': 'Разбор по кадрам ещё не делали.'}.get(vr.get('status'), 'Разбор по кадрам ещё не готов.'))
    u = link(f'#/stats?yt=1&dir={did}&ep={r["id"]}')
    if u:
        lines.append(f'<a href="{u}">Кадры и кривая в Студии</a>')
    return '\n'.join(lines)


def a_competitors(did, ws, **_) -> str:
    from . import competitors
    pg = competitors.page(did, ws, days=7)
    if not pg.get('channels'):
        return 'Чужих каналов ещё нет. Добавь: Студия → «Статистика» → «🥊 Конкуренты» → «＋ Добавить канал».'
    out = pg.get('outliers') or []
    if not out:
        return f'🥊 За неделю у {len(pg["channels"])} каналов выбросов нет (ничего не набрало в 3+ раза больше своей медианы).'
    lines = [f'🥊 <b>Выстрелили за неделю</b> ({len(out)}):']
    for v in out[:8]:
        lines.append(f'• {esc(v.get("channel"))}: <a href="{v["url"]}">{esc((v.get("title") or "")[:70])}</a> — {num(v.get("views"))}, '
                     f'<b>×{num(round(v.get("ratio_max") or v.get("ratio") or 0, 1))}</b> к медиане канала')
    return '\n'.join(lines)


def a_health(did, ws, **_) -> str:
    from . import alerts, services
    ov = services.overview()
    srv = ov.get('server') or {}
    lines = ['🩺 <b>Здоровье</b>']
    errs = [e for e in ov.get('errors_24h') or [] if not e.get('ack')]   # отмеченные «разобрано» в Журнале — не считаем
    lines.append(f'Ошибки n8n за сутки: <b>{len(errs)}</b>' + ('' if not errs else ' — ' + ', '.join(esc(e.get('workflow') or e.get('name') or '?') for e in errs[:4])))
    if srv.get('disk_free_gb') is not None:
        lines.append(f'Диск сервера: свободно {num(srv["disk_free_gb"])} из {num(srv.get("disk_total_gb"))} ГБ')
    lines.append('Сервер монтажа: ' + ('на связи' if srv.get('worker') else '<b>не отвечает</b>') + (', сейчас монтирует' if srv.get('montage_busy') else ''))
    if srv.get('n8n') is not None:
        lines.append('n8n: ' + ('на связи' if srv.get('n8n') else '<b>не отвечает</b>'))
    try:
        al = alerts.recent(2, ws)
        bad = [a for a in al if str(a.get('rule')) in ('1', '2', '3', '14')]
        lines.append('Сборы и публикации: ' + ('всё в порядке' if not bad else '; '.join(esc(a.get('text') or '')[:120] for a in bad[:3])))
    except Exception as e:   # noqa
        lines.append(f'Алерты не прочитались: {esc(str(e)[:80])}')
    for k, lab in (('voice:run', 'Тембр голоса'), ('words:label_run', 'Слова и упаковка')):
        v = db.get_setting(k, None, ws)
        if isinstance(v, dict) and v.get('at'):
            lines.append(f'{lab}: последний проход {esc(str(v["at"])[5:16].replace("T", " "))} UTC')
    b = ov.get('balance') or {}
    if b.get('known'):
        lines.append(f'Баланс Claude API ≈ <b>${num(b.get("estimate"))}</b>' + (' — пора пополнить' if b.get('low') else ''))
    return '\n'.join(lines)


def a_costs(did, ws, **_) -> str:
    from . import costs
    c = costs.summary(30, ws)
    lines = ['💸 <b>Расходы на ИИ</b>', f'Сегодня ${num(round(c["today"], 2))} · 7 дней ${num(round(c["d7"], 2))} · 30 дней <b>${num(round(c["d30"], 2))}</b>']
    for m in (c.get('by_model') or [])[:4]:
        lines.append(f'• {esc(m.get("model"))}: ${num(round(m["usd"], 2))}')
    b = c.get('balance') or {}
    if b.get('known'):
        lines.append(f'Баланс Claude API ≈ <b>${num(b.get("estimate"))}</b> (порог ${num(b.get("threshold"))})' + (' — пора пополнить' if b.get('low') else ''))
    else:
        lines.append('Баланс не задан: Студия → «Расходы» → вписать остаток.')
    return '\n'.join(lines)


def a_noda(did, ws, **_) -> str:
    from . import funnel
    t = today()
    d = NODA_DIR if db.q1('SELECT 1 AS x FROM studio_directions WHERE id = %s', (NODA_DIR,)) else did
    r = funnel.report(d, t - dt.timedelta(days=6), t, ws)
    tot = r.get('total') or {}
    lines = [f'🔗 <b>NODA за неделю {ddmm(t - dt.timedelta(days=6))}–{ddmm(t)}</b>',
             f'Переходы {num(tot.get("clicks"))} → «Старт» {num(tot.get("starts"))} → заявки {num(tot.get("leads"))} → продажи {num(tot.get("sales"))}'
             + (f' · вступили в канал {num(tot.get("joins"))}' if tot.get('joins') else '')]
    for c in (r.get('campaigns') or [])[:6]:
        if c.get('clicks') or c.get('starts') or c.get('leads'):
            lines.append(f'• {esc(c.get("label"))} ({esc(c.get("platform"))}): {num(c.get("clicks"))} / {num(c.get("starts"))} / {num(c.get("leads"))}')
    if not any(tot.get(k) for k in ('clicks', 'starts', 'leads', 'joins')):
        lines.append('Пока пусто: ссылки /go/ и метки бота — в Студии → «Статистика» → «📣 Telegram и воронка».')
    return '\n'.join(lines)


ANSWER = {'stats': a_help, 'yesterday': a_yesterday, 'today': a_today, 'week': a_week, 'month': a_month, 'compare': a_compare,
          'covers': a_covers, 'experiments': a_experiments, 'drops': a_drops, 'competitors': a_competitors, 'health': a_health,
          'costs': a_costs, 'noda': a_noda}


def cut(text: str, limit: int = 3900) -> str:
    if len(text) <= limit:
        return text
    t = text[:limit]
    return t[:t.rfind('\n')] + '\n…'


def answer(text: str, help_text: str = '', did: str = 'news', ws: str = config.WORKSPACE, use_ai: bool = True, send_pdf: bool = True) -> dict:
    """Сообщение Алекса → {text, cmd, by}. Выключено или не про статистику — help_text (как раньше) или пусто."""
    if not flag_on(did, ws):
        return {'text': help_text or '', 'cmd': None, 'by': 'off'}
    cmd, dates, rest = parse(text)
    by = 'code'
    if cmd is None and not (text or '').strip().startswith('/'):
        cmd, dates, by = understand(text, use_ai)
        rest = text
    if cmd is None:
        return {'text': help_text or a_help(), 'cmd': None, 'by': by}
    try:
        out = ANSWER[cmd](did=did, ws=ws, dates=dates, send_pdf=send_pdf, rest=rest if cmd in ('month',) else '')
    except Exception as e:   # noqa — ответ всегда есть
        log.exception('бот: %s', cmd)
        out = f'Не вышло посчитать (/{CMDS[cmd][0][0]}): {esc(str(e)[:200])}'
    db.set_setting('bot:last', {'at': dt.datetime.now(dt.timezone.utc).isoformat(), 'cmd': cmd, 'by': by, 'text': (text or '')[:200]}, ws)
    return {'text': cut(out), 'cmd': cmd, 'by': by}
