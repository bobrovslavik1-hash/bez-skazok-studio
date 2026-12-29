"""Месячный отчёт и стратегия сами (10.12, «Аналитик» шаг 3; задание — docs/АНАЛИТИК/03_АВТООТЧЁТ.md). Недельной сводки нет
(решение Алекса 10.12).

Как работает (3-го числа в 06:00 по Софии, у направлений с переключателем «Месячный отчёт сам» — fx_auto_report):
1. Код собирает месячный пакет (monthpack.build), пакет прошлого месяца для «было → стало», память советов за 3 месяца с итогами
   и итоги A/B-тестов обложек → плоская таблица «ключ → число» (keyed). Каждое число с подписью, единицей, числом выпусков n
   и разбросом (MAD) — чтобы проверить «уверенно» и «разница больше разброса».
2. Opus 5.5 пишет отчёт строго по схеме (инструмент report): в тексте цифры только заглушками {{ключ}}, у каждого утверждения
   ключи-доказательства и уверенность; советов не больше 3, у каждого metric_key для проверки через месяц.
3. Код проверяет (reportcheck.py): подставляет числа, вычёркивает утверждения с цифрами не из пакета, понижает «уверенно» на малых
   числах. Sonnet 5.5 читает пакет и черновик и возвращает замечания. Есть замечания или вычеркнутое — один повтор у Opus;
   что осталось — выходит пометками в конце отчёта.
4. Советы → память стратегии (studio_strategy_recs): в Студии «Принять / Отклонить / Изменить»; «Принять» создаёт строку
   журнала экспериментов (статус «в плане», включает Алекс). Через месяц код сам считает итог совета (вариант против базы, как
   у экспериментов), и следующий отчёт начинается с раздела «Что советовали и что вышло».
5. HTML-отчёт → PDF (Chrome на сервере монтажа, /pdf) → Telegram (n8n К10, sendDocument) и страница «Месяц · отчёт» в Студии.

Ключ Anthropic — только в n8n: Студия зовёт К10 (POST /webhook/studio-analyst), расход считает costs.py по запускам К10.
Модели и расписание — studio_settings 'analyst:cfg' (без правки кода). Выключен переключатель — ничего не пишется,
разбор делает Claude вручную в чате (docs/МЕСЯЧНЫЙ_РАЗБОР.md).
"""
import base64
import datetime as dt
import html as H
import json
import logging
import re
import statistics
import threading
import time

import httpx

from . import config, cover, db, monthpack, reportcheck
from .flow import runs as flow   # процесс ведёт n8n или Студия — решает движок (23.12, задача 80)

log = logging.getLogger('studio.analyst')
TZ = monthpack.TZ
WEBHOOK = '/webhook/studio-analyst'
WEBHOOK_PDF = '/webhook/studio-analyst-pdf'
CFG = {'writer': 'claude-opus-5-5', 'checker': 'claude-sonnet-5-5', 'max_tokens': 16000, 'checker_max_tokens': 16000, 'day': 3, 'hour': 6, 'retries_per_day': 2}
MON = ['январь', 'февраль', 'март', 'апрель', 'май', 'июнь', 'июль', 'август', 'сентябрь', 'октябрь', 'ноябрь', 'декабрь']
MON_GEN = ['январе', 'феврале', 'марте', 'апреле', 'мае', 'июне', 'июле', 'августе', 'сентябре', 'октябре', 'ноябре', 'декабре']
REC_STATUS = {'proposed': 'предложен', 'accepted': 'принят', 'rejected': 'отклонён', 'done': 'сделан', 'not_done': 'не сделан'}
AB_RESULTS = {'winner': 'Победитель', 'same': 'Одинаково', 'unclear': 'Неясно'}
REFUSED = ('Pexels', 'Opus Clip', 'фоновая музыка в разговорных видео', 'чужие персонажи', 'ИИ-лицо, клон голоса, аватары, липсинк',
           'отключать фото, видео и скрины из источников', 'ежедневные вечерние отчёты', 'платные сервисы сверх нынешних расходов')

SCHEMA = """
CREATE TABLE IF NOT EXISTS studio_reports (
  id BIGSERIAL PRIMARY KEY, workspace_id TEXT NOT NULL DEFAULT 'main', direction_id TEXT NOT NULL, month TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'running', stage TEXT NOT NULL DEFAULT '', actor TEXT, error TEXT NOT NULL DEFAULT '',
  draft JSONB, report JSONB, issues JSONB NOT NULL DEFAULT '[]'::jsonb, remarks JSONB NOT NULL DEFAULT '[]'::jsonb,
  past JSONB NOT NULL DEFAULT '[]'::jsonb, mini JSONB NOT NULL DEFAULT '{}'::jsonb, keys_n INT, retried BOOLEAN NOT NULL DEFAULT FALSE,
  html TEXT, pdf BYTEA, sent_at TIMESTAMPTZ, send_error TEXT NOT NULL DEFAULT '',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS studio_reports_dm ON studio_reports (workspace_id, direction_id, month, id DESC);
CREATE TABLE IF NOT EXISTS studio_strategy_recs (
  id BIGSERIAL PRIMARY KEY, workspace_id TEXT NOT NULL DEFAULT 'main', direction_id TEXT NOT NULL, month TEXT NOT NULL, report_id BIGINT,
  area TEXT NOT NULL DEFAULT '', kind TEXT NOT NULL DEFAULT 'tweak', title TEXT NOT NULL DEFAULT '', text TEXT NOT NULL DEFAULT '',
  change TEXT NOT NULL DEFAULT '', metric_key TEXT NOT NULL DEFAULT '', expect TEXT NOT NULL DEFAULT 'up', threshold TEXT NOT NULL DEFAULT '',
  days INT NOT NULL DEFAULT 14, rollback TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'proposed', experiment_id BIGINT,
  started DATE, stopped DATE, result JSONB NOT NULL DEFAULT '{}'::jsonb, verdict TEXT NOT NULL DEFAULT '', episodes INT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS studio_strategy_recs_dm ON studio_strategy_recs (workspace_id, direction_id, month);
CREATE TABLE IF NOT EXISTS studio_ab_tests (
  id BIGSERIAL PRIMARY KEY, workspace_id TEXT NOT NULL DEFAULT 'main', direction_id TEXT NOT NULL, episode_id TEXT NOT NULL DEFAULT '',
  day DATE, variants TEXT NOT NULL DEFAULT '', result TEXT NOT NULL DEFAULT 'unclear', winner TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '',
  created_by TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS studio_ab_tests_d ON studio_ab_tests (workspace_id, direction_id, day);
"""

_READY = False
_RUN = threading.Lock()
_running: dict = {}


def ensure() -> None:
    global _READY
    if _READY:
        return
    if not (db.table_exists('studio_reports') and db.table_exists('studio_strategy_recs') and db.table_exists('studio_ab_tests')):
        db.x(SCHEMA)
    _READY = True


def cfg(ws: str = config.WORKSPACE) -> dict:
    c = db.get_setting('analyst:cfg', None, ws)
    return {**CFG, **(c if isinstance(c, dict) else {})}


def flag_on(did: str, ws: str = config.WORKSPACE) -> bool:
    try:
        r = db.q1('SELECT * FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, did)) or {}
    except Exception:   # noqa — старая база без колонки
        return False
    return str(r.get('fx_auto_report') or 'FALSE').upper() == 'TRUE'


def month_name(m: str) -> str:
    return f'{MON[int(m[5:7]) - 1]} {m[:4]}'


def prev_month(m: str) -> str:
    d = dt.date(int(m[:4]), int(m[5:7]), 1) - dt.timedelta(days=1)
    return d.strftime('%Y-%m')


# ---------- 1. пакет с ключами ----------
def _f(v):
    return monthpack._f(v)


def _mad(xs):
    xs = [x for x in (_f(v) for v in xs) if x is not None]
    if len(xs) < 2:
        return None
    m = statistics.median(xs)
    return round(statistics.median([abs(x - m) for x in xs]), 4)


_TR = dict(zip('абвгдеёжзийклмнопрстуфхцчшщъыьэюя', ['a', 'b', 'v', 'g', 'd', 'e', 'e', 'zh', 'z', 'i', 'y', 'k', 'l', 'm', 'n', 'o', 'p', 'r', 's', 't',
                                                     'u', 'f', 'h', 'c', 'ch', 'sh', 'sch', '', 'y', '', 'e', 'yu', 'ya']))


def slug(s) -> str:
    s = ''.join(_TR.get(c, c) for c in str(s or '').lower())
    s = re.sub(r'[^a-z0-9]+', '_', s).strip('_')
    return s[:28] or 'x'


RATIO = {'ctr_w1', 'ret_avg', 'ret_at30s', 'ret_at60s', 'ret_at120s', 'ret_at180s', 'ret_at300s', 'ret_at10', 'ret_at50', 'ret_at90', 'ctr_all', 'traffic_top_share', 'ret_hook1', 'ret_hook2', 'ret_hook3',
         'f_host_share', 'cm_pos', 'cm_neg', 'cm_spam', 'fb_d7_ret50', 'v_mono_min'}
EP_KEYS = [('yt_d1_views', 'YouTube: просмотры за 1-е сутки', 'просм.'), ('yt_d7_views', 'YouTube: просмотры на 7-й день', 'просм.'),
           ('yt_d30_views', 'YouTube: просмотры на 30-й день', 'просм.'), ('yt_d7_avg_pct', 'YouTube: % просмотра на 7-й день', '%'),
           ('yt_d7_subs', 'YouTube: подписки с ролика на 7-й день', 'подп.'), ('yt_d7_likes', 'YouTube: лайки на 7-й день', 'шт.'),
           ('yt_d7_comments', 'YouTube: комментарии на 7-й день', 'шт.'), ('yt_h24_views', 'YouTube: просмотры за первые 24 ч (ранние замеры)', 'просм.'),
           ('yt_h24_x', 'YouTube: во сколько раз выше «ровесников» на 24 ч', 'раз'),
           ('ctr_w1', 'CTR обложки за 1-ю неделю', '%'), ('impressions_w1', 'показы обложки за 1-ю неделю', 'пок.'),
           ('ret_avg', 'средний досмотр по кривой удержания', '%'), ('ret_at30s', 'смотрят через 30 с', '%'),
           ('ret_at60s', 'смотрят через минуту', '%'), ('ret_at120s', 'смотрят через 2 минуты', '%'), ('ret_at180s', 'смотрят через 3 минуты', '%'), ('ret_at300s', 'смотрят через 5 минут', '%'),
           ('ret_steepest_min', 'минута, где сильнее всего уходят', 'мин'), ('traffic_top_share', 'доля главного источника трафика', '%'),
           ('cut_d1_views', 'нарезки выпуска: просмотры за 1-е сутки, медиана', 'просм.'),
           ('fb_d1_views', 'Facebook: просмотры за 1-е сутки', 'просм.'), ('fb_d7_views', 'Facebook: просмотры на 7-й день', 'просм.'),
           ('th_d1_views', 'Threads: просмотры за 1-е сутки', 'просм.'), ('th_d7_views', 'Threads: просмотры на 7-й день', 'просм.'),
           ('th_d7_comments', 'Threads: ответы на 7-й день', 'шт.'), ('tg_d7_views', 'Telegram: просмотры на 7-й день', 'просм.'),
           ('minutes', 'длина выпуска', 'мин'), ('stories', 'сюжетов', 'шт.'),
           ('speech_fillers_per_min', 'слова-паразиты в минуту', 'в мин'), ('speech_wpm', 'темп речи', 'слов/мин'),
           ('speech_stumbles_per_min', 'запинки в минуту', 'в мин'), ('speech_stops_long', 'длинные паузы', 'шт.'),
           ('speech_facts_pct', 'точность фактов против суфлёра', '%'), ('speech_opinion_own_pct', 'свои слова в мнении', '%'),
           ('rec_to_pub_min', 'от записи до публикации', 'мин'), ('cost_usd', 'ИИ на выпуск', '$'),
           ('inserts_total', 'вставок в плане', 'шт.'), ('inserts_placed', 'вставок встало', 'шт.'), ('doubts', 'сомнительных вставок', 'шт.'),
           ('news_items', 'материалов в новостном фоне дня', 'шт.'), ('news_strong', 'сильных материалов в фоне дня', 'шт.'),
           ('pub_hour', 'час публикации', 'ч'), ('recorded_hour', 'час записи', 'ч'),
           # (10.12, шаг 4) удержание подробно и признаки выпуска (код)
           ('ret_hook1', 'смотрят на 1-й точке кривой (1 % ролика)', '%'), ('ret_hook3', 'смотрят в конце «крючка» (3-я точка, 3 % ролика)', '%'),
           ('ret_rel', 'удержание против похожих роликов YouTube (0,5 — медиана)', ''), ('ret_loss_rel_min', 'теряем зрителей в минуту (от тех, кто был)', '%/мин'),
           ('f_intro_s', 'вступление до первого сюжета', 'с'), ('f_first_insert_s', 'первая вставка на секунде', 'с'),
           ('f_inserts_per_min', 'вставок в минуту', 'в мин'), ('f_avg_shot_s', 'средняя длина плана', 'с'),
           ('f_host_share', 'доля ведущего во весь кадр', '%'), ('f_bare_n', '«голых» кусков (ведущий без вставок дольше 20 с)', 'шт.'),
           ('f_story_med_s', 'длина сюжета, медиана', 'с'), ('f_story_max_s', 'самый длинный сюжет', 'с'), ('f_wpm', 'слов в минуту (по расшифровке)', 'слов/мин'),
           ('drops_fillers', 'паразитов в местах резкого ухода', 'шт.'), ('drops_pause_s', 'пауз в местах резкого ухода', 'с'),
           # (11.12, шаг 6) комментарии зрителей (тон — Claude Haiku), Facebook и Threads подробно
           ('cm_n', 'комментариев зрителей (YouTube + Facebook + Threads)', 'шт.'), ('cm_pos', 'доля позитивных комментариев', '%'),
           ('cm_neg', 'доля негативных комментариев', '%'), ('cm_spam', 'доля спама в комментариях', '%'),
           ('fb_d7_avg_s', 'Facebook: средний просмотр на 7-й день', 'с'), ('fb_d7_watch_min', 'Facebook: минут просмотра на 7-й день', 'мин'),
           ('fb_d7_complete', 'Facebook: досмотров до конца на 7-й день', 'шт.'), ('fb_d7_ret50', 'Facebook: смотрят на середине ролика', '%'),
           ('th_d7_reposts', 'Threads: репосты на 7-й день', 'шт.'), ('th_d7_quotes', 'Threads: цитаты на 7-й день', 'шт.'),
           ('th_d7_shares', 'Threads: пересылки на 7-й день', 'шт.'),
           # (11.12, шаг 7) Telegram подробно (вход MTProto)
           ('tg_d7_views', 'Telegram: просмотры поста на 7-й день', 'просм.'), ('tg_d7_shares', 'Telegram: пересылки поста на 7-й день', 'шт.'),
           ('tg_d7_reactions', 'Telegram: реакции на пост на 7-й день', 'шт.'), ('tg_d7_views_24h', 'Telegram: просмотры поста за первые сутки', 'просм.'),
           # (11.12, шаг 10) тембр и подача голоса (код по звуку ролика; громкость сравнима только при той же петличке)
           ('v_pitch_hz', 'высота голоса, медиана', 'Гц'), ('v_pitch_st', 'живость голоса: разброс высоты (меньше 1,8 — монотонно, больше 3,2 — живо)', 'полутона'),
           ('v_loud_db', 'громкость голоса', 'дБ'), ('v_loud_range_db', 'перепады громкости (p90−p10 по секундам)', 'дБ'),
           ('v_end_st', 'к концу выпуска живость голоса изменилась на (последняя треть − первая)', 'полутона'),
           ('v_end_db', 'к концу выпуска громкость изменилась на', 'дБ'), ('v_mono_min', 'доля монотонных минут', '%'),
           ('drops_v_st', 'живость голоса в местах резкого ухода', 'полутона')]
EP_LABEL = {k: (lab, u) for k, lab, u in EP_KEYS}
SPEECH_F = (('fillers_per_min', 'слова-паразиты в минуту', 'в мин'), ('wpm', 'темп речи', 'слов/мин'), ('stumbles_per_min', 'запинки в минуту', 'в мин'),
            ('stops_long', 'длинные паузы', 'шт.'), ('facts_pct', 'точность фактов', '%'), ('opinion_own_pct', 'свои слова в мнении', '%'),
            ('retakes_per_min', 'дубли в минуту', 'в мин'))
GROUP_RU = {'cover_template': 'шаблон обложки', 'cover_color': 'цвет обложки', 'cover_face': 'лицо на обложке', 'threads_format': 'формат Threads', 'rubric': 'рубрика',
            'weekday': 'день недели', 'recorded_hour': 'время записи', 'published_hour': 'время публикации', 'length': 'длина',
            'stories': 'число сюжетов', 'news_day': 'новостной день', 'open_kind': 'чем открыт выпуск', 'open_hour': 'чем открыт и когда вышел', 'hook': 'что в «крючке»', 'story_len': 'длина сюжета',
            'voice': 'подача голоса'}
PL_RU = monthpack.PLATS
PL_NAME = {'youtube': 'YouTube', 'facebook': 'Facebook', 'threads': 'Threads', 'instagram': 'Instagram', 'telegram': 'Telegram'}


def _val(k, v):
    v = _f(v)
    if v is None:
        return None
    return round(v * 100, 2) if k in RATIO else v


def _date_ru(s):
    d = monthpack._date(s)
    return d.strftime('%d.%m') if d else '—'


KIND_RU_C = {'long': 'ролик', 'short': 'шортс', 'live': 'эфир'}


def words_groups(pack: dict) -> list:
    """(11.12, шаг 9) группы слов для отчёта: с вердиктом «работает / вредит» и все, где ≥ 2 выпусков (порядок стабилен — ключи words.gN)."""
    gs = (pack.get('words') or {}).get('groups') or []
    return [g for g in gs if g.get('verdict') in ('works', 'hurts') or (g.get('n') or 0) >= 2][:60]


def keyed(pack: dict, prev: dict | None = None, recs: list | None = None, ab: list | None = None) -> dict:
    """Пакет → плоский словарь «ключ → {v, label, unit, n, spread, metric}». Пустые числа не попадают (их нет — «нет данных»)."""
    K = {}

    def put(key, v, label, unit='', n=None, spread=None, metric=None, ratio=False):
        v = _f(v)
        if v is None:
            return
        if ratio:
            v = round(v * 100, 2)
            spread = round(spread * 100, 2) if spread is not None else None
        K[key] = {'v': int(v) if float(v).is_integer() and unit not in ('%', '$') else round(v, 4), 'label': label, 'unit': unit}
        if n is not None:
            K[key]['n'] = int(n)
        if spread is not None:
            K[key]['spread'] = spread
        if metric:
            K[key]['metric'] = metric

    def block(p, pre, tag):
        cp = p.get('completeness') or {}
        put(f'{pre}month.episodes', cp.get('episodes'), f'{tag}выпусков за месяц', 'шт.')
        put(f'{pre}month.days', cp.get('days'), f'{tag}дней в счёте', 'дн.')
        put(f'{pre}month.days_with_episode', cp.get('days_with_episode'), f'{tag}дней с выпуском', 'дн.')
        put(f'{pre}month.days_without', len(cp.get('days_without_episode') or []), f'{tag}дней без выпуска', 'дн.')
        eps = p.get('episodes') or []
        for pl, f in (p.get('followers') or {}).items():
            nm = PL_NAME.get(pl, pl)
            put(f'{pre}fol.{pl}.start', f.get('start'), f'{tag}{nm}: подписчиков в начале ({_date_ru(f.get("start_day"))})', 'подп.')
            put(f'{pre}fol.{pl}.end', f.get('end'), f'{tag}{nm}: подписчиков в конце ({_date_ru(f.get("end_day"))})', 'подп.')
            put(f'{pre}fol.{pl}.delta', f.get('delta'), f'{tag}{nm}: прирост подписчиков за месяц', 'подп.', metric=f'fol_{pl}_delta')
        for pl, x in (p.get('platforms') or {}).items():
            nm, sh = PL_NAME.get(pl, pl), monthpack.SHORT.get(pl, pl)
            put(f'{pre}pl.{pl}.d7_median', x.get('views_d7_median'), f'{tag}{nm}: медиана просмотров выпуска на 7-й день', 'просм.',
                n=x.get('episodes_d7'), spread=_mad(e.get(f'{sh}_d7_views') for e in eps), metric=f'{sh}_d7_views')
            put(f'{pre}pl.{pl}.d1_median', x.get('views_d1_median'), f'{tag}{nm}: медиана просмотров выпуска за 1-е сутки', 'просм.',
                n=x.get('episodes_d1'), spread=_mad(e.get(f'{sh}_d1_views') for e in eps), metric=f'{sh}_d1_views')
            put(f'{pre}pl.{pl}.d7_sum', x.get('views_d7_sum'), f'{tag}{nm}: сумма просмотров на 7-й день (у выпусков с 7-м днём)', 'просм.',
                n=x.get('episodes_d7'))
            put(f'{pre}pl.{pl}.d7_n', x.get('episodes_d7'), f'{tag}{nm}: выпусков с 7-м днём', 'шт.')
            put(f'{pre}pl.{pl}.d1_n', x.get('episodes_d1'), f'{tag}{nm}: выпусков с 1-ми сутками', 'шт.')
            for f, lab in (('likes_d7_median', 'медиана лайков на 7-й день'), ('comments_d7_median', 'медиана комментариев на 7-й день'),
                           ('shares_d7_median', 'медиана репостов на 7-й день')):
                put(f'{pre}pl.{pl}.{f.replace("_median", "")}', x.get(f), f'{tag}{nm}: {lab}', 'шт.', n=x.get('episodes_d7'))
            put(f'{pre}pl.{pl}.spikes', len(x.get('spikes') or []), f'{tag}{nm}: всплесков (выше медианы в 3+ раза)', 'шт.')
        sp_fields = {f: [e.get('speech_' + f) for e in eps if e.get('speech_' + f) is not None] for f, _, _ in SPEECH_F}
        for f, lab, u in SPEECH_F:
            xs = sp_fields[f]
            if xs:
                put(f'{pre}speech.month.{f}', statistics.median(xs), f'{tag}речь за месяц, медиана: {lab}', u, n=len(xs), spread=_mad(xs),
                    metric='speech_' + f)
        pr = p.get('production') or {}
        put(f'{pre}prod.published', pr.get('published'), f'{tag}опубликовано выпусков', 'шт.')
        put(f'{pre}prod.rec_to_pub_min', pr.get('rec_to_pub_min_median'), f'{tag}от записи до публикации, медиана', 'мин', n=len(eps),
            spread=_mad(e.get('rec_to_pub_min') for e in eps), metric='rec_to_pub_min')
        put(f'{pre}prod.cost_month', pr.get('cost_usd_month'), f'{tag}ИИ за месяц', '$')
        put(f'{pre}prod.cost_episode', pr.get('cost_usd_per_episode_median'), f'{tag}ИИ на выпуск, медиана', '$', n=len(eps),
            spread=_mad(e.get('cost_usd') for e in eps), metric='cost_usd')
        put(f'{pre}prod.inserts_placed_share', pr.get('inserts_placed_share_median'), f'{tag}доля вставших вставок, медиана', '%', ratio=True)
        put(f'{pre}prod.doubts', pr.get('doubts_median'), f'{tag}сомнительных вставок на выпуск, медиана', 'шт.')
        put(f'{pre}prod.cut_min', pr.get('montage_cut_min_median'), f'{tag}вырезано монтажом на выпуск, медиана', 'мин')
        for st, n in (pr.get('recordings_by_status') or {}).items():
            put(f'{pre}prod.recordings.{slug(st)}', n, f'{tag}записей со статусом «{st}»', 'шт.')
        tg = p.get('telegram') or {}   # (11.12, шаг 7) Telegram-канал подробно
        if tg.get('have'):
            for f, lab, u in (('followers_end', 'подписчиков в конце', 'подп.'), ('followers_change', 'прирост подписчиков', 'подп.'),
                              ('joined', 'пришло подписчиков', 'подп.'), ('left', 'ушло подписчиков', 'подп.'), ('muted', 'выключили звук', 'подп.'),
                              ('posts', 'постов за месяц', 'шт.'), ('post_views', 'просмотров постов месяца', 'просм.'),
                              ('views_per_post', 'просмотров на пост в среднем', 'просм.'), ('post_shares', 'пересылок постов месяца', 'шт.'),
                              ('post_reactions', 'реакций на посты месяца', 'шт.'), ('notif_on_pct', 'со включённым звуком', '%')):
                put(f'{pre}tg.{f}', tg.get(f), f'{tag}Telegram-канал: {lab}', u)
            for src, sh in (tg.get('sources_new_followers') or {}).items():
                put(f'{pre}tg.src.{slug(src)}', sh, f'{tag}Telegram: доля новых подписчиков из «{src}»', '%', ratio=True)
            for src, sh in (tg.get('view_sources') or {}).items():
                put(f'{pre}tg.vsrc.{slug(src)}', sh, f'{tag}Telegram: доля просмотров из «{src}»', '%', ratio=True)
        fn = p.get('funnel') or {}   # (11.12, шаг 7) воронка
        for pl, x in list((fn.get('platforms') or {}).items()) + ([('all', fn['total'])] if fn.get('total') else []):
            nm = 'все площадки' if pl == 'all' else PL_NAME.get(pl, pl)
            for f, lab, u in (('views', 'просмотры выпусков', 'просм.'), ('clicks', 'переходы по ссылкам /go/', 'чел.'), ('starts', '«Старт» в боте', 'чел.'),
                              ('joins', 'вступили в канал по ссылке', 'чел.'), ('leads', 'заявки', 'шт.'), ('sales', 'продажи', 'шт.'),
                              ('amount', 'сумма продаж', '€'), ('leads_per_1000_views', 'заявок на 1000 просмотров', 'шт.'),
                              ('click_rate_pct', 'переходов на 100 просмотров', '%')):
                if x.get(f) or f in ('leads', 'views'):
                    put(f'{pre}funnel.{pl}.{f}', x.get(f), f'{tag}воронка, {nm}: {lab}', u)

        cpb = p.get('competitors') or {}   # (11.12, шаг 8) чужие каналы
        for i, ch in enumerate(cpb.get('channels') or [], 1):
            nm = f'{tag}чужой канал «{(ch.get("title") or "")[:50]}»'
            put(f'{pre}comp.ch{i}.subs', ch.get('subs'), f'{nm}: подписчиков', 'подп.')
            put(f'{pre}comp.ch{i}.videos', ch.get('videos'), f'{nm}: роликов за месяц', 'шт.')
            put(f'{pre}comp.ch{i}.outliers', ch.get('outliers'), f'{nm}: выбросов за месяц', 'шт.')
            put(f'{pre}comp.ch{i}.median', ch.get('median_long'), f'{nm}: медиана просмотров ролика', 'просм.')
        for i, o in enumerate(cpb.get('outliers') or [], 1):
            nm = f'{tag}выброс {i} «{(o.get("title") or "")[:60]}» ({(o.get("channel") or "")[:40]})'
            put(f'{pre}comp.out{i}.x', o.get('ratio_max') or o.get('ratio'), f'{nm}: во сколько раз выше медианы своего канала', 'раз')
            put(f'{pre}comp.out{i}.views', o.get('views'), f'{nm}: просмотров', 'просм.')
        cf = cpb.get('cover_features') or {}
        if cf.get('n'):
            put(f'{pre}comp.covers.n', cf.get('n'), f'{tag}обложек выбросов разобрано', 'шт.')
            for f, lab in (('face', 'с лицом крупно'), ('text', 'с надписью'), ('number', 'с цифрой')):
                put(f'{pre}comp.covers.{f}', cf.get(f), f'{tag}обложки выбросов: доля {lab}', '%', ratio=True)

    block(pack, '', '')
    eps = pack.get('episodes') or []
    cp = pack.get('completeness') or {}
    put('month.young', len(cp.get('young_episodes') or []), 'выпусков моложе 7 дней (без 7-го дня)', 'шт.')
    for k, c in (cp.get('coverage') or {}).items():
        put(f'cov.{k}.have', c.get('have'), f'полнота: у скольких выпусков есть «{c.get("label")}»', 'шт.')
    put('cov.of', len(eps), 'полнота: всего выпусков', 'шт.')
    for i, e in enumerate(eps, 1):
        tag = f'выпуск {_date_ru(e.get("published"))} «{(e.get("title") or "")[:70]}»: '
        for k, lab, u in EP_KEYS:
            put(f'ep{i}.{k}', _val(k, e.get(k)), tag + lab, u)
            if f'ep{i}.{k}' in K:      # 29.12: на декабре заголовок повторялся 1100 раз — две пятых запроса к Claude и его цены
                K[f'ep{i}.{k}']['short'] = lab
    # группы: медианы с числом выпусков и разбросом
    byid = {e['id']: e for e in eps}
    for g, items in (pack.get('groups') or {}).items():
        for it in items or []:
            s = slug(it.get('key'))
            xs = [byid[i] for i in it.get('ids') or [] if i in byid]
            kn = cover.name_ru(it.get('key')) if g == 'cover_template' else it.get('key')      # «Кадр на весь экран», а не wide (29.12)
            put(f'grp.{g}.{s}.n', it.get('n'), f'{GROUP_RU.get(g, g)} «{kn}»: выпусков', 'шт.')
            for m, v in (it.get('median') or {}).items():
                lab, u = EP_LABEL.get(m, (m, ''))
                put(f'grp.{g}.{s}.{m}', _val(m, v), f'{GROUP_RU.get(g, g)} «{kn}»: {lab}, медиана', u,
                    n=(it.get('have') or {}).get(m), spread=_val(m, _mad(x.get(m) for x in xs)), metric=m)
    for i, g in enumerate(words_groups(pack), 1):   # (11.12, шаг 9) слова и упаковка: вердикт считал код (порог честности)
        nm = f'{g["label"]} (вердикт кода: {g.get("verdict_ru")})'
        put(f'words.g{i}.n', g.get('n'), f'{nm}: выпусков', 'шт.')
        put(f'words.g{i}.ctr', g.get('ctr_smooth'), f'{nm}: сглаженный CTR 1-й недели', '%', n=g.get('n_ctr'), ratio=True)
        put(f'words.g{i}.ctr_diff', g.get('ctr_diff'), f'{nm}: сглаженный CTR против CTR канала за 60 дней', '%', n=g.get('n_ctr'), ratio=True)
        put(f'words.g{i}.resid', g.get('resid'), f'{nm}: просмотры на 7-й день против ожидаемых по похожим выпускам (1 — как ожидали), медиана', 'раз',
            n=g.get('n_resid'))
        put(f'words.g{i}.hook', g.get('hook'), f'{nm}: доля зрителей на точках 2–3 кривой, медиана', '%', n=g.get('n_hook'), ratio=True)
        put(f'words.g{i}.hook_diff', g.get('hook_diff'), f'{nm}: доля на точках 2–3 против всех выпусков месяца', '%', n=g.get('n_hook'), ratio=True)
    wd = pack.get('words') or {}
    put('words.ch_ctr', (wd.get('channel') or {}).get('ctr'), 'CTR канала за 60 дней (база для сглаживания)', '%', ratio=True)
    put('words.labeled', wd.get('labeled'), 'выпусков месяца с метками слов', 'шт.')
    for i, h in enumerate([h for h in ((wd.get('hypotheses') or {}).get('features') or []) if h.get('hypothesis')], 1):
        put(f'words.hyp{i}.out', h.get('share_out'), f'чужие выбросы: доля с признаком «{h.get("label")}»', '%', ratio=True,
            n=(wd.get('hypotheses') or {}).get('outliers'))
        put(f'words.hyp{i}.all', h.get('share_all'), f'все чужие ролики: доля с признаком «{h.get("label")}»', '%', ratio=True,
            n=(wd.get('hypotheses') or {}).get('videos'))
    for w in (pack.get('speech') or {}).get('weeks') or []:
        wk = 'w' + str(w.get('week', '')).split('-W')[-1]
        for f, lab, u in SPEECH_F:
            put(f'speech.{wk}.{f}', w.get(f), f'речь, {wk[1:]}-я неделя, медиана: {lab}', u, n=w.get('n'))
    for x in (pack.get('speech') or {}).get('fillers_top10') or []:
        put(f'speech.filler.{slug(x.get("w"))}', x.get('n'), f'слово-паразит «{x.get("w")}»: раз за месяц', 'раз')
    items = [b.get('items') for b in pack.get('news_bg') or [] if b.get('items') is not None]
    if items:
        put('bg.items_median', statistics.median(items), 'новостной фон: материалов в день, медиана', 'шт.', n=len(items))
    for x in pack.get('experiments') or []:
        a, xid = x.get('arms') or {}, x.get('id')
        for side in ('test', 'base'):
            s = a.get(side) or {}
            put(f'exp{xid}.{side}.n', s.get('n'), f'эксперимент {x.get("code") or xid} «{x.get("title")}»: выпусков в {"варианте" if side == "test" else "базе"}', 'шт.')
            for m, v in (s.get('median') or {}).items():
                lab, u = EP_LABEL.get(m, (monthpack.METRICS.get(m, m), ''))
                put(f'exp{xid}.{side}.{m}', _val(m, v), f'эксперимент {x.get("code") or xid}: {"вариант" if side == "test" else "база"}, {lab}, медиана', u,
                    n=s.get('n'), metric=m)
        mn = a.get('main') or {}
        put(f'exp{xid}.change_pct', mn.get('change_pct'), f'эксперимент {x.get("code") or xid}: изменение главной метрики «{mn.get("label")}»', '%',
            n=min((a.get('test') or {}).get('n') or 0, (a.get('base') or {}).get('n') or 0))
    for r in recs or []:
        res, rid = r.get('result') or {}, r.get('id')
        mn = res.get('main') or {}
        lab, u = EP_LABEL.get(r.get('metric_key'), (monthpack.METRICS.get(r.get('metric_key'), ''), ''))
        n = min((res.get('test') or {}).get('n') or 0, (res.get('base') or {}).get('n') or 0)
        put(f'rec{rid}.test', _val(r.get('metric_key'), mn.get('test')), f'совет {r.get("month")} «{r.get("title")}»: {lab} после, медиана', u, n=n, metric=r.get('metric_key'))
        put(f'rec{rid}.base', _val(r.get('metric_key'), mn.get('base')), f'совет {r.get("month")} «{r.get("title")}»: {lab} до, медиана', u, n=n, metric=r.get('metric_key'))
        put(f'rec{rid}.change_pct', mn.get('change_pct'), f'совет {r.get("month")} «{r.get("title")}»: изменение', '%', n=n)
        put(f'rec{rid}.test_n', (res.get('test') or {}).get('n'), f'совет {r.get("month")}: выпусков после', 'шт.')
        put(f'rec{rid}.base_n', (res.get('base') or {}).get('n'), f'совет {r.get("month")}: выпусков до', 'шт.')
    bt = pack.get('together') or {}   # (29.12) длинные, короткие и нарезки вместе
    for x in bt.get('rows') or []:
        nm = {'long': 'длинные выпуски', 'short': 'короткие новости (вертикальные, до 3 минут)', 'cuts': 'нарезки из длинных (шортсы)', 'all': 'всё вместе'}.get(x['key'], x['key'])
        for f, lab, u in (('n', 'роликов', 'шт.'), ('views', 'просмотров к этой минуте', 'просм.'), ('youtube', 'из них YouTube', 'просм.'), ('facebook', 'из них Facebook', 'просм.'),
                          ('likes', 'лайков', 'шт.'), ('comments', 'комментариев', 'шт.'), ('subs', 'подписок с роликов YouTube', 'подп.')):
            if x.get(f) or f in ('n', 'views', 'comments'):
                put(f'all.{x["key"]}.{f}', x.get(f), f'месяц, {nm}: {lab}', u)
    if bt:
        put('all.cuts.closed', bt.get('closed'), 'нарезки: сколько закрыто (не для всех)', 'шт.')
        put('all.cuts.day1', bt.get('cut_median'), 'нарезка: просмотров за первые сутки, медиана открытых', 'просм.')
        put('all.threads', bt.get('threads'), 'Threads: просмотров постов за месяц (в сумму роликов не входит)', 'просм.')
    wk = pack.get('whatworks') or {}   # (29.12) что заходит — вывод уже сделал код
    for i, x in enumerate((wk.get('links') or {}).get('found') or [], 1):
        lab, u = x['what'], '%' if x['unit'] == 'pct' else 'просм.'
        for side, nm in (('low', 'нижняя треть'), ('high', 'верхняя треть')):
            put(f'link{i}.{side}', x[side], f'связь «{x["name"]}» с «{lab}» ({x["level"]}): {nm} по признаку, медиана', u, n=x['n'], ratio=x['unit'] == 'pct')
    for i, x in enumerate((wk.get('screen') or {}).get('rows') or [], 1):
        put(f'scr{i}.pct', x['pct'], f'на экране «{x["name"]}» ({x["level"]}): уход зрителей против «ведущий без вставки» (минус — уходят реже)', '%', n=x['episodes'], spread=x['se'])
    for x in wk.get('see') or []:
        put(f'see.{x["key"]}', x['see'], f'какую разницу видно за 20 дней через раз (7 на 7 выпусков), {x["name"]}: меньшая — случайность', 'раз' if x['unit'] == 'x' else 'п.п.', n=x['n'])
    for i, x in enumerate((wk.get('titles') or {}).get('rows') or [], 1):
        for side, nm in (('with', 'есть'), ('without', 'нет')):
            put(f'ttl{i}.{side}', x[side], f'заголовок нарезки, «{x["name"]}» — {nm} ({x["level"]}): просмотров за первые сутки, медиана', 'просм.', n=x['n_' + side])
    if ab is not None:
        put('ab.n', len(ab), 'A/B-тестов обложек YouTube с итогом за месяц', 'шт.')
        for k, lab in AB_RESULTS.items():
            put(f'ab.{k}', sum(1 for x in ab if x.get('result') == k), f'A/B-тесты: итог «{lab}»', 'шт.')
    if prev and prev.get('episodes'):
        block(prev, 'prev.', 'прошлый месяц: ')
    return K


# ---------- 2. просьба к Opus ----------
def _claim_schema():
    return {'type': 'object', 'properties': {
        'text': {'type': 'string', 'description': 'Одна мысль по-русски. Цифры — только {{ключ}}.'},
        'evidence': {'type': 'array', 'items': {'type': 'string'}, 'description': 'ключи пакета, на которых стоит утверждение'},
        'confidence': {'type': 'string', 'enum': list(reportcheck.CONF)}}, 'required': ['text', 'evidence', 'confidence']}


REPORT_TOOL = {'name': 'report', 'description': 'Месячный отчёт и стратегия по готовым числам пакета.', 'input_schema': {
    'type': 'object', 'properties': {
        'main': {**_claim_schema(), 'description': 'Главный вывод месяца — одна фраза до 30 слов: что сильнее всего помогло или мешает'},
        'summary': {'type': 'array', 'items': _claim_schema(), 'description': 'Что изменилось: ровно 3 строки — что выросло, что упало, чему пока нельзя верить'},
        'sections': {'type': 'array', 'items': {'type': 'object', 'properties': {
            'id': {'type': 'string', 'enum': [s for s, _ in reportcheck.SECTIONS if s != 'summary']},
            'claims': {'type': 'array', 'items': _claim_schema()}}, 'required': ['id', 'claims']}},
        'speech_tips': {'type': 'array', 'items': _claim_schema(), 'description': 'Ровно 3 конкретных совета по речи'},
        'recs': {'type': 'array', 'description': 'Советы на следующий месяц: не больше 3, по одному на область', 'items': {'type': 'object', 'properties': {
            'area': {'type': 'string', 'enum': list(reportcheck.AREAS)},
            'kind': {'type': 'string', 'enum': ['experiment', 'tweak'], 'description': 'experiment — крупный опыт (1–2 в месяц), tweak — мелкая правка'},
            'title': {'type': 'string', 'description': 'коротко, что делаем'},
            'text': {'type': 'string', 'description': 'гипотеза: почему должно сработать (цифры — {{ключ}})'},
            'change': {'type': 'string', 'description': 'что именно меняем'},
            'metric_key': {'type': 'string', 'enum': list(monthpack.METRICS)},
            'expect': {'type': 'string', 'enum': ['up', 'down']},
            'threshold': {'type': 'string', 'description': 'порог успеха словами'},
            'days': {'type': 'integer', 'description': 'срок, дней (7–42)'},
            'rollback': {'type': 'string', 'description': 'как откатить'},
            'evidence': {'type': 'array', 'items': {'type': 'string'}}},
            'required': ['area', 'kind', 'title', 'text', 'change', 'metric_key', 'expect', 'threshold', 'days', 'rollback', 'evidence']}}},
    'required': ['main', 'summary', 'sections', 'speech_tips', 'recs']}}

REMARKS_TOOL = {'name': 'remarks', 'description': 'Замечания к черновику отчёта (пусто — замечаний нет).', 'input_schema': {
    'type': 'object', 'properties': {'remarks': {'type': 'array', 'items': {'type': 'object', 'properties': {
        'where': {'type': 'string', 'description': 'раздел и номер утверждения, например platforms[1] или recs[0]'},
        'problem': {'type': 'string'}, 'fix': {'type': 'string'}}, 'required': ['where', 'problem', 'fix']}}}, 'required': ['remarks']}}


def system_prompt(pack: dict) -> str:
    name = (pack.get('direction') or {}).get('name') or ''
    m = pack.get('month') or ''
    rules = '\n'.join('- ' + r for r in pack.get('rules') or monthpack.RULES)
    return f"""Ты — аналитик канала Алекса «{name}». Пишешь месячный отчёт и стратегию за {month_name(m) if m else 'месяц'}.
Читает Алекс: пиши по-русски, коротко и живо, без канцелярита и без англицизмов там, где есть русское слово (не «вовлечённость» — «лайки и ответы», не «инсайт», не «перформанс»).

ГЛАВНОЕ ПРАВИЛО: числа считает код. Ни одной цифры от себя. Любое число в тексте — только заглушкой {{{{ключ}}}} из таблицы ПАКЕТ, ровно как ключ написан там
(код сам подставит значение с единицей: «{{{{pl.youtube.d7_median}}}} просмотров» → «996 просмотров», проценты — уже с «%»).
Без заглушки можно только: даты (03.12), порядковые («7-й день»), названия выпусков в «ёлочках». Нет нужного ключа — пиши «нет данных».
Не складывай, не дели, не считай проценты и «в N раз» сам: если готового ключа нет — сравни словами («выше», «примерно как»).
Утверждение с цифрой не из пакета код вычеркнет.

У каждого утверждения: evidence — ключи, на которых оно стоит; confidence:
- «уверенно» — только если в группе/варианте не меньше 5 выпусков (поле n) и разница больше разброса (поле ±);
- «похоже» — числа указывают, но выпусков мало или данные неполные;
- «пока непонятно» — меньше 5 выпусков, молодые выпуски без 7-го дня, разница в пределах разброса.

Правила маленьких чисел:
{rules}
- Тихий новостной день (мало материалов в фоне) — не плохой выпуск: смотри фон дня, прежде чем ругать выпуск.
- CTR при показах меньше 1000 не обсуждай.
- Выпуски моложе 7 дней сравнивай только по первым суткам и пиши об этом.
- Сначала полнота: где данных нет у половины выпусков — вывода по этой метрике нет, так и пиши.

Речь: слова-паразиты — цель не больше 3 в минуту, тревога — больше 6 (оптимум около 1). Темп — против своего среднего. speech_tips — ровно 3 конкретных совета
(что сказать иначе, где сократить паузу, какое слово убрать), не общие слова.
Голос (ключи v_*, группа «подача голоса»): живость — разброс высоты в полутонах (меньше 1,8 — монотонно, больше 3,2 — живо); смотри, монотоннее ли голос
в местах резкого ухода (drops_v_st против v_pitch_st) и к концу выпуска (v_end_st). Громкость сравнивай только между выпусками, не с нормой.

Разделы (sections, по порядку, в каждом 2–5 коротких утверждений):
- past — «Что советовали и что вышло»: по таблице ПАМЯТЬ СОВЕТОВ (итог считал код: вариант против базы). Нет таблицы — одно утверждение: это первый автоотчёт, советов ещё не было.
- platforms — подписчики (начало → конец), просмотры (сумма и медиана на выпуск) по площадкам; всплески — отдельно, нормой не считать; длинные, короткие новости и нарезки рядом (ключи all.*): что даёт больше просмотров, комментариев, подписок.
- episodes — топ-3 и анти-топ-3 (YouTube на 7-й день; если 7-го дня нет — по первым суткам с пометкой). У каждого ответ «тема или упаковка»:
  вырос CTR — упаковка; вырос % просмотра/досмотр — содержание; тема залетела на всех площадках — тема.
- packaging — шаблоны и цвета обложек (CTR, % просмотра), A/B-тесты; слова заголовков, обложек и первых секунд — только по вердикту кода из раздела СЛОВА И УПАКОВКА (ключи words.*).
- content — рубрики, длина, число сюжетов, новостной день, где уходят зрители, время записи и публикации; ЧТО ЗАХОДИТ (связи и экран — вывод и уверенность уже поставил код, не усиливай: «похоже» — это повод для опыта, не причина).
- speech — речь по неделям и за месяц.
- production — от записи до публикации, сбои, вставки, стоимость ИИ на выпуск.
- experiments — по каждому эксперименту журнала: «сработало / не сработало / мало данных». Нет экспериментов — так и скажи.
ПЕРВАЯ СТРАНИЦА отчёта — то, что Алекс прочитает за минуту: восемь чисел поставит код, от тебя — main, summary и один эксперимент.
main — главный вывод месяца одной фразой до 30 слов: что сильнее всего помогло или мешает. Не список и не пересказ чисел.
summary — что изменилось: ровно 3 строки по одной мысли (что выросло, что упало, чему пока нельзя верить), без повтора main.

Советы (recs) на следующий месяц: не больше 3, по одному на область: упаковка, содержание, площадки и время. Одна большая перемена в месяц:
первый в списке — эксперимент месяца, kind=experiment, ровно один; остальные tweak. У каждого: metric_key — только из списка МЕТРИКИ (по ней код проверит совет через месяц), expect (up/down),
threshold (порог успеха), days (срок), change (что меняем), rollback (обычно — выключить переключатель или вернуть как было).
Метрику и порог эксперимента бери такие, чтобы разницу было видно (ключи see.*): просмотры длинных прыгают от темы — ими опыт не меряй. Начало, длину, вставки — досмотром
(ret_at30s, ret_at180s), обложку — ctr_w1 или A/B-тестом YouTube, заголовок и крючок — на нарезках (cut_d1_views), порог — не меньше see.*. Выпуски по-новому и по-старому — через раз.
Не предлагай то, от чего Алекс отказался: {'; '.join(REFUSED)}.

Ответ — только вызовом инструмента report."""


def _fmt_line(k, it):
    extra = []
    if it.get('n') is not None:
        extra.append(f'n={it["n"]}')
    if it.get('spread') is not None:
        extra.append('±' + reportcheck.fmt(it['spread'], it.get('unit', '')))
    lab = it.get('short') or it.get('label') or ''      # у ключей epN.* — без даты и заголовка: они стоят в списке ВЫПУСКИ
    return f'{k} = {reportcheck.fmt(it.get("v"), it.get("unit", ""))} | {lab}' + (f' | {", ".join(extra)}' if extra else '')


def user_prompt(pack: dict, keys: dict, recs: list, ab: list, exps: list, prev_summary: list) -> str:
    cp = pack.get('completeness') or {}
    eps = pack.get('episodes') or []
    lines = [f'НАПРАВЛЕНИЕ: {(pack.get("direction") or {}).get("name")} · МЕСЯЦ: {pack.get("month")} · посчитано по {pack.get("period", {}).get("counted_to")}']
    lines.append('\nПОЛНОТА И ПРЕДУПРЕЖДЕНИЯ:')
    lines += ['- ' + n for n in cp.get('notes') or []] or ['- нет']
    if cp.get('days_without_episode'):
        lines.append('- дни без выпуска: ' + ', '.join(_date_ru(d) for d in cp['days_without_episode']))
    for k, v in (pack.get('errors') or {}).items():
        lines.append(f'- блок «{k}» не собрался: {v}')
    lines.append('\nВЫПУСКИ (ключи epN.*):')
    young = set(cp.get('young_episodes') or [])
    for i, e in enumerate(eps, 1):
        tags = [x for x in (f'обложка «{cover.name_ru(e.get("cover_template"))}»' if e.get('cover_template') else '', f'цвет {e.get("cover_color")}' if e.get('cover_color') else '',
                            ('рубрики: ' + ', '.join(e.get('rubrics'))) if e.get('rubrics') else '', f'новостной день {e.get("news_day")}' if e.get('news_day') else '',
                            f'начало: {e.get("opening")}' if e.get('opening') else '', f'где сильнее уходят: глава «{e.get("ret_steepest_chapter")}»' if e.get('ret_steepest_chapter') else '',
                            f'главный трафик: {e.get("traffic_top")}' if e.get('traffic_top') else '', 'моложе 7 дней' if e['id'] in young else '',
                            'удалён из Студии' if e.get('deleted') else '', ('эксперименты: ' + ', '.join(e.get('experiments'))) if e.get('experiments') else '',
                            f'главная тема комментариев: {e.get("cm_topic")}' if e.get('cm_topic') else '',
                            f'чаще всего уходили (Gemini по кадрам): {e.get("vr_top_cause")}' if e.get('vr_top_cause') else '') if x]
        lines.append(f'ep{i}: {_date_ru(e.get("published"))} «{e.get("title")}» — {"; ".join(tags)}')
    top = pack.get('top') or {}
    nmap = {e['id']: f'ep{i}' for i, e in enumerate(eps, 1)}
    for k, lab in (('top3', 'топ-3 на 7-й день'), ('bottom3', 'анти-топ-3 на 7-й день'), ('top3_d1', 'топ-3 за 1-е сутки'), ('bottom3_d1', 'анти-топ-3 за 1-е сутки')):
        xs = [nmap.get(x['id'], '?') for x in top.get(k) or []]
        lines.append(f'{lab}: {", ".join(xs) if xs else "нет (мало выпусков с числами)"}')
    wk = pack.get('whatworks') or {}
    ln, sc, tt = wk.get('links') or {}, (wk.get('screen') or {}).get('rows') or [], (wk.get('titles') or {}).get('rows') or []
    if ln or sc or tt:   # (29.12) слова — без чисел: числа ключами link*, scr* и ttl*
        lines.append('\nЧТО ЗАХОДИТ (считал код; «похоже» — подозреваемый, проверяется опытом):')
        lines += [f'- link{i}: {x["name"]} ↔ {x["what"]}: {"больше признак — больше результат" if x["rho"] > 0 else "меньше признак — больше результат"} ({x["level"]})' for i, x in enumerate(ln.get('found') or [], 1)]
        if ln.get('none'):
            lines.append('- разницы не видно: ' + ', '.join(ln['none']))
        lines += [f'- scr{i}: на экране «{x["name"]}» — {x["level"]}' for i, x in enumerate(sc, 1)]
        if wk.get('see'):
            lines.append('- ВИДНО ЗА 20 ДНЕЙ (меньшая разница — случайность; по этим строкам выбирай метрику и порог эксперимента): ' + ', '.join(f'see.{x["key"]} — {x["name"]}' for x in wk['see']))
        lines += [f'- ttl{i}: заголовок нарезки, «{x["name"]}»: {"собирает больше" if x["with"] > x["without"] else "собирает меньше"} ({x["level"]})' for i, x in enumerate(tt, 1)]
    cmb = pack.get('comments') or {}
    if cmb.get('topics'):   # (11.12, шаг 6) темы без чисел: числа комментариев — только ключами пакета
        lines.append('\nТЕМЫ КОММЕНТАРИЕВ МЕСЯЦА (по убыванию; тон — чего больше):')
        for t in cmb['topics']:
            tn = 'чаще негатив' if t.get('neg', 0) > t.get('pos', 0) else 'чаще позитив' if t.get('pos', 0) > t.get('neg', 0) else 'нейтрально'
            lines.append(f'- {t["topic"]} ({tn})')
    cpb = pack.get('competitors') or {}
    if cpb.get('outliers'):   # (11.12, шаг 8) чужие выбросы — признаки словами, числа — только ключами comp.*
        lines.append('\nЧУЖИЕ КАНАЛЫ: ВЫБРОСЫ МЕСЯЦА (ролики в 3+ раза выше медианы своего канала; числа — ключами comp.outN.*). '
                     'Из них — гипотезы «что попробовать у себя» для журнала экспериментов, своими словами, без копирования:')
        for i, o in enumerate(cpb['outliers'], 1):
            cv, dp = o.get('cover') or {}, o.get('deep') or {}
            bits = [f'comp.out{i}: «{o.get("title")}» — {o.get("channel")}, {KIND_RU_C.get(o.get("kind"), "ролик")}']
            if cv:
                bits.append('обложка: ' + '; '.join(x for x in (('лицо' + (f' ({cv.get("face_who")})' if cv.get('face_who') else '')) if cv.get('face') else 'без лица',
                                                              f'эмоция {cv.get("emotion")}' if cv.get('emotion') else '', f'надпись «{cv.get("text")}»' if cv.get('text') else 'без надписи',
                                                              'есть цифра' if cv.get('number') else '', f'приём: {cv.get("hook")}' if cv.get('hook') else '') if x))
            if dp:
                bits.append(f'крючок: {dp.get("hook_60s") or "—"}; темп: {dp.get("pace") or "—"}; приёмы: {", ".join(dp.get("techniques") or []) or "—"}; '
                            f'попробовать: {", ".join(dp.get("try_here") or []) or "—"}')
            lines.append('- ' + ' | '.join(bits))
    wd = pack.get('words') or {}
    if wd.get('groups'):   # (11.12, шаг 9) слова и упаковка — вердикт считал код
        lines.append('\nСЛОВА И УПАКОВКА (заголовок, обложка, первые ≈54 с; вердикт считал код по порогу честности: ≥ 5 выпусков, разница ≥ 15 % '
                     '(точки 2–3 — ≥ 5 %), в прошлом месяце в ту же сторону). Пиши «работает / вредит» только там, где так сказал код; остальное — «пока непонятно», без выводов:')
        gs = words_groups(pack)
        firm = [(i, g) for i, g in enumerate(gs, 1) if g.get('verdict') in ('works', 'hurts')]
        for i, g in firm:
            lines.append(f'- words.g{i}: {g["label"]} — {g["verdict_ru"]} ({g.get("why")})')
        if not firm:
            lines.append('- ни одна группа пока не прошла порог честности (данных мало или держится один месяц) — так и напиши одним утверждением')
        hy = [h for h in ((wd.get('hypotheses') or {}).get('features') or []) if h.get('hypothesis')]
        if hy:
            lines.append('Гипотезы из чужих выбросов (идея для опыта, не доказательство; ключи words.hypN.*): ' + '; '.join(
                f'words.hyp{i}: {h["label"]}' for i, h in enumerate(hy, 1)))
    lines.append('\nЖУРНАЛ ЭКСПЕРИМЕНТОВ (ключи expID.*):')
    for x in exps or []:
        a = x.get('arms') or {}
        lines.append(f'exp{x["id"]}: {x.get("code") or ""} «{x.get("title")}» — статус {x.get("status")}, {a.get("how") or ""}; гипотеза: {x.get("hypothesis") or "—"}; '
                     f'метрика {x.get("metric_key") or "—"}; порог: {x.get("threshold") or "—"}; итог в журнале: {x.get("verdict") or "—"} {x.get("result") or ""}'
                     + (f'; {a["note"]}' if a.get('note') else ''))
    if not exps:
        lines.append('- экспериментов не было')
    lines.append('\nПАМЯТЬ СОВЕТОВ за 3 прошлых месяца (ключи recID.*; итог считал код):')
    for r in recs or []:
        lines.append(f'rec{r["id"]}: {r.get("month")} [{r.get("area")}] «{r.get("title")}» — {REC_STATUS.get(r.get("status"), r.get("status"))}; '
                     f'метрика {r.get("metric_key")} (ждали {"рост" if r.get("expect") != "down" else "снижение"}), порог: {r.get("threshold") or "—"}; '
                     f'итог кодом: {r.get("verdict") or "нет данных"}' + (f'; {(r.get("result") or {}).get("note")}' if (r.get('result') or {}).get('note') else ''))
    if not recs:
        lines.append('- нет: это первый автоотчёт')
    lines.append('\nA/B-ТЕСТЫ ОБЛОЖЕК YouTube (итог вносит Алекс формой):')
    for x in ab or []:
        lines.append(f'- {_date_ru(x.get("day"))} {x.get("episode_id") or ""}: варианты «{x.get("variants")}» → {AB_RESULTS.get(x.get("result"), x.get("result"))}'
                     + (f', победил «{x.get("winner")}»' if x.get('winner') else '') + (f'; {x.get("note")}' if x.get('note') else ''))
    if not ab:
        lines.append('- не было')
    if prev_summary:
        lines.append('\nИТОГ ПРОШЛОГО ОТЧЁТА (для «было → стало»):')
        lines += ['- ' + s for s in prev_summary]
    lines.append('\nМЕТРИКИ для metric_key советов:')
    lines += [f'- {k}: {v}' for k, v in monthpack.METRICS.items()]
    lines.append('\nПАКЕТ (ключ = значение | что это | n — выпусков, ± — разброс):')
    lines += [_fmt_line(k, it) for k, it in keys.items()]
    lines.append('\nОтветь одним вызовом инструмента report.')
    return '\n'.join(lines)


def review_prompt(keys: dict, checked: dict, user: str) -> str:
    rep = checked.get('report') or {}
    out = []
    for i, c in enumerate(rep.get('summary') or []):
        out.append(f'summary[{i}] ({c["confidence"]}; ключи {", ".join(c["evidence"]) or "—"}): {c["text"]}')
    for s in rep.get('sections') or []:
        for i, c in enumerate(s.get('claims') or []):
            if not c.get('struck'):
                out.append(f'{s["id"]}[{i}] ({c["confidence"]}; ключи {", ".join(c["evidence"]) or "—"}): {c["text"]}')
    for i, c in enumerate(rep.get('speech_tips') or []):
        out.append(f'speech_tips[{i}]: {c["text"]}')
    for i, r in enumerate(rep.get('recs') or []):
        out.append(f'recs[{i}] [{r["area"]}, {r["kind"]}] «{r["title"]}»: {r["text"]} | меняем: {r["change"]} | метрика {r["metric_key"]} ({r["expect"]}), '
                   f'порог: {r["threshold"]}, срок {r["days"]} дн., откат: {r["rollback"]}')
    return user + '\n\nЧЕРНОВИК ОТЧЁТА (числа уже подставлены кодом):\n' + '\n'.join(out) + '\n\nОтветь одним вызовом инструмента remarks.'


REVIEW_SYSTEM = """Ты проверяешь месячный отчёт канала перед отправкой автору. Тебе даны ПАКЕТ (все числа посчитаны кодом, им верь) и ЧЕРНОВИК.
Найди только серьёзное:
1) вывод не следует из чисел своих ключей или противоречит им;
2) причинность там, где только совпадение («потому что обложка» без сравнения);
3) «уверенно» на малом числе выпусков (n меньше 5) или при разнице в пределах разброса;
4) противоречит журналу экспериментов, памяти советов или предупреждениям о полноте;
5) совет нельзя проверить его метрикой, у совета нет порога или он из списка того, от чего автор отказался;
6) упущено важное из пакета (взлёт, провал, блок не собрался, дыра в данных), советов больше 3 или по речи не ровно 3.
Мелочи стиля не трогай. Нет серьёзных замечаний — пустой список. Ответ — только инструментом remarks."""


# ---------- 3. вызов Claude через n8n К10 ----------
class AnalystError(Exception):
    """Понятная причина, почему отчёт не получился."""


def _claude(model: str, system: str, user: str, tool: dict, purpose: str, tag: str, max_tokens: int) -> dict:
    body = {'episode_id': tag, 'purpose': purpose,
            'body': {'model': model, 'max_tokens': max_tokens, 'system': system, 'messages': [{'role': 'user', 'content': user}],
                     'tools': [tool], 'tool_choice': {'type': 'auto'}}}   # Opus 5.5 не принимает tool_choice tool/any — просим инструментом в тексте
    try:
        r = flow.post(WEBHOOK, body, 900)
    except httpx.HTTPError as e:
        raise AnalystError(f'n8n не ответил: {e.__class__.__name__}')
    if r.status_code == 404:
        raise AnalystError('В n8n нет включённого процесса «К10 · 🧮 Аналитик»')
    if r.status_code != 200:
        raise AnalystError(f'n8n ответил {r.status_code}')
    try:
        j = r.json()
    except ValueError:
        raise AnalystError('n8n вернул не JSON')
    if isinstance(j, list):
        j = j[0] if j else {}
    if j.get('error'):
        e = j['error']
        msg = ' — '.join(str(e.get(k)) for k in ('message', 'description') if e.get(k)) if isinstance(e, dict) else str(e)
        raise AnalystError('Claude: ' + msg[:400])
    blk = next((b for b in j.get('content') or [] if isinstance(b, dict) and b.get('type') == 'tool_use' and b.get('name') == tool['name']), None)
    if blk and isinstance(blk.get('input'), dict):
        return blk['input']
    txt = '\n'.join(b.get('text') or '' for b in j.get('content') or [] if isinstance(b, dict) and b.get('type') == 'text')
    m = re.search(r'\{[\s\S]*\}', re.sub(r'^```(?:json)?|```\s*$', '', txt.strip(), flags=re.M))   # запасной ход: JSON текстом
    if m:
        try:
            x = json.loads(m.group(0))
            if isinstance(x, dict) and (('summary' in x and 'sections' in x) if tool['name'] == 'report' else 'remarks' in x):
                return x
        except ValueError:
            pass
    raise AnalystError('Claude не вернул отчёт по схеме' + (' (кончились токены)' if j.get('stop_reason') == 'max_tokens' else ''))


# ---------- 4. память советов ----------
def _row_rec(r: dict) -> dict:
    o = {k: r.get(k) for k in ('id', 'direction_id', 'month', 'report_id', 'area', 'kind', 'title', 'text', 'change', 'metric_key', 'expect', 'threshold',
                               'days', 'rollback', 'status', 'experiment_id', 'verdict', 'episodes')}
    o['result'] = r.get('result') or {}
    for k in ('started', 'stopped'):
        o[k] = r[k].isoformat() if r.get(k) else None
    return o


def recs_list(did: str, months: list, ws: str = config.WORKSPACE) -> list:
    ensure()
    rows = db.q('SELECT * FROM studio_strategy_recs WHERE workspace_id = %s AND direction_id = %s AND month = ANY(%s) ORDER BY month DESC, id',
                (ws, did, list(months)))
    return [_row_rec(r) for r in rows]


def _verdict(arms: dict, expect: str) -> str:
    if not arms or not arms.get('main'):
        return 'нет данных'
    if not arms.get('enough'):
        return 'пока непонятно'
    ch = float(arms['main'].get('change_pct') or 0) * (-1 if expect == 'down' else 1)
    return 'сработало' if ch > 5 else 'не сработало' if ch < -5 else 'без разницы'


def evaluate(recs: list, pool: list, exps: dict, ws: str = config.WORKSPACE) -> list:
    """Итог каждого совета кодом: эксперимент из журнала (если совет принят как эксперимент) или «с даты принятия против столько же до»."""
    today = monthpack.today()
    out = []
    for r in recs:
        arms = {}
        if r.get('experiment_id'):
            x = exps.get(r['experiment_id'])
            if x and x.get('started'):
                arms = monthpack._arms(x, pool, x.get('marks') or [], today)
                r['exp_status'] = x.get('status')
        elif r.get('status') in ('accepted', 'done') and r.get('started'):
            arms = monthpack._arms({'mode': 'period', 'started': r['started'], 'stopped': r.get('stopped'), 'metric_key': r.get('metric_key')}, pool, [], today)
        if arms:
            r['result'] = {k: arms.get(k) for k in ('how', 'main', 'enough', 'note')} | {
                'test': {'n': (arms.get('test') or {}).get('n')}, 'base': {'n': (arms.get('base') or {}).get('n')}}
            r['episodes'] = (arms.get('test') or {}).get('n')
        r['verdict'] = _verdict(arms, r.get('expect')) if r.get('status') not in ('proposed', 'rejected') else ''
        if r.get('id'):
            try:
                db.x('UPDATE studio_strategy_recs SET result = %s::jsonb, verdict = %s, episodes = %s, updated_at = now() WHERE id = %s',
                     (json.dumps(r.get('result') or {}, ensure_ascii=False, default=str), r['verdict'], r.get('episodes'), r['id']))
            except Exception as e:   # noqa — итог можно пересчитать в следующий раз
                log.warning('итог совета %s: %s', r.get('id'), e)
        out.append(r)
    return out


def save_recs(report_id: int, did: str, month: str, recs: list, ws: str = config.WORKSPACE) -> list:
    """Советы нового отчёта: прошлые «предложенные» этого месяца заменяются (принятые и отклонённые остаются)."""
    ensure()
    db.x("DELETE FROM studio_strategy_recs WHERE workspace_id = %s AND direction_id = %s AND month = %s AND status = 'proposed'", (ws, did, month))
    for r in recs:
        if r.get('struck'):
            continue
        db.x('INSERT INTO studio_strategy_recs (workspace_id, direction_id, month, report_id, area, kind, title, text, change, metric_key, expect, '
             'threshold, days, rollback) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
             (ws, did, month, report_id, r['area'], r['kind'], r['title'][:300], r['text'][:3000], r.get('change', '')[:1000], r['metric_key'], r['expect'],
              r.get('threshold', '')[:300], int(r.get('days') or 14), r.get('rollback', '')[:400]))
    return recs_list(did, [month], ws)


def rec_action(rec_id: int, action: str, data: dict | None = None, actor: str = 'studio', ws: str = config.WORKSPACE) -> dict:
    """Принять (→ строка журнала экспериментов «в плане»), отклонить, изменить текст, отметить сделан / не сделан."""
    ensure()
    r = db.q1('SELECT * FROM studio_strategy_recs WHERE workspace_id = %s AND id = %s', (ws, int(rec_id)))
    if not r:
        raise LookupError('Нет такого совета')
    data = data or {}
    if action == 'accept':
        if r['status'] == 'accepted' and r.get('experiment_id'):
            return _row_rec(r)
        exp = monthpack.exp_save({'direction_id': r['direction_id'], 'code': f'С{r["id"]}'[:8], 'title': r['title'][:160], 'hypothesis': r['text'],
                                  'change': r['change'], 'metric_key': r['metric_key'], 'metric': monthpack.METRICS.get(r['metric_key'], ''),
                                  'threshold': r['threshold'], 'rollback': r['rollback'], 'mode': 'period', 'status': 'planned'}, actor, ws)
        db.x("UPDATE studio_strategy_recs SET status = 'accepted', experiment_id = %s, updated_at = now() WHERE id = %s", (exp['id'], r['id']))
    elif action == 'reject':
        db.x("UPDATE studio_strategy_recs SET status = 'rejected', updated_at = now() WHERE id = %s", (r['id'],))
    elif action in ('done', 'not_done'):
        db.x('UPDATE studio_strategy_recs SET status = %s, stopped = coalesce(stopped, %s), updated_at = now() WHERE id = %s',
             (action, monthpack.today(), r['id']))
    elif action == 'edit':
        vals = {k: ' '.join(str(data[k]).split())[:lim] for k, lim in (('title', 300), ('text', 3000), ('change', 1000), ('threshold', 300), ('rollback', 400))
                if k in data and str(data[k]).strip()}
        if not vals:
            raise ValueError('Нечего менять')
        db.x('UPDATE studio_strategy_recs SET ' + ', '.join(f'{k} = %s' for k in vals) + ', updated_at = now() WHERE id = %s', tuple(vals.values()) + (r['id'],))
        if r.get('experiment_id'):   # принятый совет: правим и строку журнала
            ex = {'id': r['experiment_id']}
            for a, b in (('title', 'title'), ('text', 'hypothesis'), ('change', 'change'), ('threshold', 'threshold'), ('rollback', 'rollback')):
                if a in vals:
                    ex[b] = vals[a]
            monthpack.exp_save(ex, actor, ws)
    else:
        raise ValueError('action: accept, reject, edit, done, not_done')
    db.audit(actor, 'strategy_rec_' + action, {'id': r['id']}, ws)
    return _row_rec(db.q1('SELECT * FROM studio_strategy_recs WHERE id = %s', (r['id'],)))


def sync_started(ws: str = config.WORKSPACE) -> None:
    """Принятый совет начинается, когда Алекс начал его эксперимент в журнале («Начать сегодня»)."""
    db.x("""UPDATE studio_strategy_recs r SET started = e.started, stopped = coalesce(r.stopped, e.stopped),
              status = CASE WHEN e.status = 'done' AND r.status = 'accepted' THEN 'done' WHEN e.status = 'dropped' AND r.status = 'accepted' THEN 'not_done' ELSE r.status END,
              updated_at = now()
            FROM studio_experiments e WHERE e.id = r.experiment_id AND r.workspace_id = %s
              AND (r.started IS DISTINCT FROM e.started OR (e.status IN ('done', 'dropped') AND r.status = 'accepted'))""", (ws,))


# ---------- A/B-тесты обложек YouTube (итог вручную: через API его не получить) ----------
def ab_list(did: str, month: str = '', ws: str = config.WORKSPACE) -> list:
    ensure()
    if month:
        _, d0, d1 = monthpack.month_range(month)
        rows = db.q('SELECT * FROM studio_ab_tests WHERE workspace_id = %s AND direction_id = %s AND day BETWEEN %s AND %s ORDER BY day, id', (ws, did, d0, d1))
    else:
        rows = db.q('SELECT * FROM studio_ab_tests WHERE workspace_id = %s AND direction_id = %s ORDER BY day DESC, id DESC LIMIT 100', (ws, did))
    return [{**{k: r.get(k) for k in ('id', 'direction_id', 'episode_id', 'variants', 'result', 'winner', 'note', 'created_by')},
             'day': r['day'].isoformat() if r.get('day') else None} for r in rows]


def ab_save(data: dict, actor: str = 'studio', ws: str = config.WORKSPACE) -> dict:
    ensure()
    did = str(data.get('direction_id') or 'news').strip()
    if not db.q1('SELECT 1 FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, did)):
        raise LookupError('Нет такого направления')
    if data.get('delete') and data.get('id'):
        db.x('DELETE FROM studio_ab_tests WHERE workspace_id = %s AND id = %s', (ws, int(data['id'])))
        return {'ok': True}
    res = str(data.get('result') or 'unclear')
    if res not in AB_RESULTS:
        raise ValueError('Итог: winner (победитель), same (одинаково) или unclear (неясно)')
    eid = str(data.get('episode_id') or '').strip()[:80]
    day = monthpack._date(data.get('day'))
    if not day and eid:
        r = db.q1('SELECT created_at FROM k_episodes WHERE id = %s', (eid,)) if db.table_exists('k_episodes') else None
        day = monthpack._loc(r['created_at']).date() if r and r.get('created_at') else None
    day = day or monthpack.today()
    variants = ' '.join(str(data.get('variants') or '').split())[:300]
    if not variants:
        raise ValueError('Напиши варианты, например: «лицо» против «карта»')
    winner = ' '.join(str(data.get('winner') or '').split())[:120] if res == 'winner' else ''
    if res == 'winner' and not winner:
        raise ValueError('Какой вариант победил?')
    r = db.q1('INSERT INTO studio_ab_tests (workspace_id, direction_id, episode_id, day, variants, result, winner, note, created_by) '
              'VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id', (ws, did, eid, day, variants, res, winner, str(data.get('note') or '').strip()[:500], actor))
    db.audit(actor, 'ab_test', {'id': r['id'], 'episode': eid, 'result': res}, ws)
    return {'ok': True, 'id': r['id']}


# ---------- 5. отчёты ----------
def _report_out(r: dict, with_html: bool = False) -> dict:
    if not r:
        return {}
    o = {k: r.get(k) for k in ('id', 'direction_id', 'month', 'status', 'stage', 'actor', 'error', 'report', 'issues', 'remarks', 'past', 'retried',
                               'send_error', 'keys_n')}
    o.update(created_at=r['created_at'].isoformat() if r.get('created_at') else None, updated_at=r['updated_at'].isoformat() if r.get('updated_at') else None,
             sent_at=r['sent_at'].isoformat() if r.get('sent_at') else None, has_pdf=bool(r.get('pdf')), has_html=bool(r.get('html')))
    if with_html:
        o['html'] = r.get('html')
    return o


def latest(did: str, month: str, ws: str = config.WORKSPACE, full: bool = False):
    ensure()
    cols = '*' if full else 'id, direction_id, month, status, stage, actor, error, report, issues, remarks, past, retried, send_error, keys_n, created_at, updated_at, sent_at, (pdf IS NOT NULL) AS pdf, (html IS NOT NULL) AS html'
    return db.q1(f'SELECT {cols} FROM studio_reports WHERE workspace_id = %s AND direction_id = %s AND month = %s ORDER BY id DESC LIMIT 1', (ws, did, month))


def _stage(rid: int, stage: str) -> None:
    db.x('UPDATE studio_reports SET stage = %s, updated_at = now() WHERE id = %s', (stage, rid))


def _mini(pack: dict) -> dict:
    eps = pack.get('episodes') or []
    return {'name': (pack.get('direction') or {}).get('name'), 'counted_to': (pack.get('period') or {}).get('counted_to'),
            'episodes': [{'day': e.get('published'), 'title': e.get('title'), 'd1': e.get('yt_d1_views'), 'd7': e.get('yt_d7_views')} for e in eps],
            'speech_weeks': (pack.get('speech') or {}).get('weeks') or [], 'notes': (pack.get('completeness') or {}).get('notes') or [],
            'errors': pack.get('errors') or {}, 'followers': pack.get('followers') or {}}


def _first_page(did: str, month: str, ws: str = config.WORKSPACE) -> dict:
    """(25.12, задача 85; Главный план 9.2) восемь чисел месяца для первой страницы — те же, что на экране «Месяц». Не вышло — отчёт без них."""
    try:
        from . import mainstats
        x = mainstats.month(did, month, ws)
        return {k: x.get(k) for k in ('metrics', 'say', 'best', 'worst', 'days', 'episodes', 'together')} if x.get('episodes') else {}
    except Exception as e:   # noqa — первая страница обойдётся словами
        log.warning('восемь чисел для отчёта %s %s: %s', did, month, e)
        return {}


def run(did: str, month: str = '', send: bool = False, actor: str = 'auto', ws: str = config.WORKSPACE) -> dict:
    """Весь путь: пакет → Opus → проверка кодом → Sonnet → (один повтор) → советы → HTML → PDF → Telegram."""
    ensure()
    month = monthpack.month_range(month)[0]
    key = (ws, did, month)
    with _RUN:
        if _running.get(key):
            raise ValueError('Отчёт уже собирается')
        _running[key] = True
    rid = db.q1('INSERT INTO studio_reports (workspace_id, direction_id, month, status, stage, actor) VALUES (%s,%s,%s,%s,%s,%s) RETURNING id',
                (ws, did, month, 'running', 'собираю пакет', actor))['id']
    try:
        c = cfg(ws)
        tag = f'report-{did}-{month}'
        pack = monthpack.build(did, month, False, ws)
        prev = None
        try:
            prev = monthpack.build(did, prev_month(month), False, ws)
        except Exception as e:   # noqa — без прошлого месяца отчёт тоже пишется
            log.warning('пакет прошлого месяца %s: %s', did, e)
        sync_started(ws)
        pool = list(pack.get('episodes') or [])
        have = {e['id'] for e in pool}
        pool += [e for e in (prev or {}).get('episodes') or [] if e['id'] not in have]
        exps_all = {x['id']: x for x in monthpack.exp_list(did, ws)}
        m1 = prev_month(month)
        hist = evaluate(recs_list(did, [m1, prev_month(m1), prev_month(prev_month(m1))], ws), pool, exps_all, ws)
        ab = ab_list(did, month, ws)
        keys = keyed(pack, prev, hist, ab)
        pr = latest(did, m1, ws)
        prev_sum = [c_['text'] for c_ in ((pr or {}).get('report') or {}).get('summary') or [] if not c_.get('struck')] if pr else []
        user = user_prompt(pack, keys, hist, ab, pack.get('experiments') or [], prev_sum)
        system = system_prompt(pack)
        _stage(rid, 'Opus пишет')
        draft = _claude(c['writer'], system, user, REPORT_TOOL, 'month_report', tag, int(c['max_tokens']))
        chk = reportcheck.check(draft, keys, monthpack.METRICS)
        _stage(rid, 'Sonnet проверяет')
        remarks, rnote = [], ''
        try:
            remarks = _claude(c['checker'], REVIEW_SYSTEM, review_prompt(keys, chk, user), REMARKS_TOOL, 'month_review', tag, int(c['checker_max_tokens'])).get('remarks') or []   # Sonnet 5.5 сначала думает: 4000 не хватало
        except AnalystError as e:
            rnote = f'проверка Sonnet не прошла: {e}'
        retried = False
        if chk['hard'] or remarks:
            _stage(rid, 'Opus исправляет')
            fix = (user + '\n\nТВОЙ ЧЕРНОВИК (JSON):\n' + json.dumps(draft, ensure_ascii=False) +
                   '\n\nЗАМЕЧАНИЯ ПРОВЕРКИ КОДОМ:\n' + (reportcheck.issues_text(chk['issues']) or '- нет') +
                   '\n\nЗАМЕЧАНИЯ ПРОВЕРЯЮЩЕГО:\n' + ('\n'.join(f'- {x.get("where")}: {x.get("problem")} → {x.get("fix")}' for x in remarks) or '- нет') +
                   '\n\nПерепиши отчёт целиком, исправив замечания. Цифры — только заглушками.')
            try:
                draft2 = _claude(c['writer'], system, fix, REPORT_TOOL, 'month_report_fix', tag, int(c['max_tokens']))
                chk2 = reportcheck.check(draft2, keys, monthpack.METRICS)
                if chk2['hard'] <= chk['hard']:
                    draft, chk, retried = draft2, chk2, True
                    _stage(rid, 'Sonnet проверяет ещё раз')
                    try:
                        remarks = _claude(c['checker'], REVIEW_SYSTEM, review_prompt(keys, chk, user), REMARKS_TOOL, 'month_review', tag, int(c['checker_max_tokens'])).get('remarks') or []   # Sonnet 5.5 сначала думает: 4000 не хватало
                    except AnalystError as e:
                        rnote = f'повторная проверка Sonnet не прошла: {e}'
            except AnalystError as e:
                rnote = f'повтор у Opus не получился: {e}'
        if rnote:
            remarks = list(remarks) + [{'where': '—', 'problem': rnote, 'fix': ''}]
        _stage(rid, 'советы и PDF')
        recs = save_recs(rid, did, month, chk['report']['recs'], ws)
        past = [{k: r.get(k) for k in ('id', 'month', 'area', 'title', 'status', 'metric_key', 'expect', 'threshold', 'verdict', 'episodes', 'exp_status')}
                | {'main': (r.get('result') or {}).get('main'), 'note': (r.get('result') or {}).get('note')} for r in hist]
        mini = {**_mini(pack), 'first': _first_page(did, month, ws)}
        try:   # (11.12, шаг 5) лучшие против худших целиком в Gemini — свой раздел отчёта (числа в нём не наши: только слова)
            from . import video_review
            if video_review.flag_on(did, ws):
                _stage(rid, 'Gemini сравнивает лучшие и худшие')
                mini['video_compare'] = video_review.month_compare(did, month, ws)
        except Exception as e:   # noqa — отчёт пишется и без этого раздела
            log.warning('сравнение выпусков %s %s: %s', did, month, e)
            mini['video_compare'] = {'status': 'error', 'error': str(e)[:300]}
        db.x('UPDATE studio_reports SET draft = %s::jsonb, report = %s::jsonb, issues = %s::jsonb, remarks = %s::jsonb, past = %s::jsonb, mini = %s::jsonb, '
             'keys_n = %s, retried = %s, updated_at = now() WHERE id = %s',
             (json.dumps(draft, ensure_ascii=False), json.dumps(chk['report'], ensure_ascii=False), json.dumps(chk['issues'], ensure_ascii=False),
              json.dumps(remarks, ensure_ascii=False), json.dumps(past, ensure_ascii=False, default=str), json.dumps(mini, ensure_ascii=False, default=str),
              len(keys), retried, rid))
        row = db.q1('SELECT * FROM studio_reports WHERE id = %s', (rid,))
        page = render_html(row, recs)
        pdf = to_pdf(page)
        db.x("UPDATE studio_reports SET html = %s, pdf = %s, status = 'ready', stage = %s, updated_at = now() WHERE id = %s",
             (page, pdf, 'готов' if pdf else 'готов (без PDF: сервер монтажа не ответил)', rid))
        if send:
            send_report(rid, ws)
        return _report_out(db.q1('SELECT * FROM studio_reports WHERE id = %s', (rid,)))
    except Exception as e:
        log.exception('месячный отчёт %s %s', did, month)
        db.x("UPDATE studio_reports SET status = 'error', error = %s, updated_at = now() WHERE id = %s", (str(e)[:500], rid))
        raise
    finally:
        with _RUN:
            _running.pop(key, None)


def run_bg(did: str, month: str = '', send: bool = False, actor: str = 'studio', ws: str = config.WORKSPACE) -> dict:
    month = monthpack.month_range(month)[0]
    if (ws, did, month) in _running:
        raise ValueError('Отчёт уже собирается')
    if not db.q1('SELECT 1 FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, did)):
        raise LookupError('Нет такого направления')

    def go():
        try:
            run(did, month, send, actor, ws)
        except Exception as e:   # noqa — причина уже в строке отчёта
            log.warning('отчёт %s %s: %s', did, month, e)
    threading.Thread(target=go, name=f'report-{did}-{month}', daemon=True).start()
    return {'ok': True, 'started': True, 'month': month}


# ---------- 6. HTML и PDF ----------
CSS = """
@page { size: A4; margin: 16mm 14mm 16mm 14mm; }
* { box-sizing: border-box; }
body { font-family: 'Montserrat','Noto Sans','DejaVu Sans',sans-serif; color: #1d2230; font-size: 11pt; line-height: 1.45; margin: 0; }
h1 { font-size: 20pt; margin: 0 0 2mm; } h2 { font-size: 13.5pt; margin: 7mm 0 2mm; padding-bottom: 1mm; border-bottom: 2px solid #e4e7ee; break-after: avoid; }
.sub { color: #687086; font-size: 9.5pt; margin-bottom: 4mm; }
ul { margin: 0; padding-left: 5mm; } li { margin: 1.2mm 0; break-inside: avoid; }
.c { display: inline-block; font-size: 8pt; padding: 0 2mm; border-radius: 2mm; margin-left: 1.5mm; vertical-align: 1px; white-space: nowrap; }
.c-u { background: #e3f4ea; color: #1d6b3c; } .c-p { background: #eef0f6; color: #4b5470; } .c-n { background: #fbf0dc; color: #8a5a07; }
.struck { color: #9aa1b2; text-decoration: line-through; }
.note { background: #f6f7fb; border-left: 3px solid #c4cad8; padding: 2mm 3mm; font-size: 9.5pt; color: #4b5470; margin: 2mm 0; }
.warn { background: #fff7e6; border-left-color: #e0a526; }
table { border-collapse: collapse; width: 100%; font-size: 9.5pt; margin: 2mm 0; } th, td { border-bottom: 1px solid #e4e7ee; padding: 1.4mm 2mm; text-align: left; vertical-align: top; }
th { color: #687086; font-weight: 600; } .r { text-align: right; white-space: nowrap; }
.rec { border: 1px solid #e4e7ee; border-radius: 2mm; padding: 2.5mm 3.5mm; margin: 2.5mm 0; break-inside: avoid; }
.rec b { font-size: 11pt; } .rec .m { color: #687086; font-size: 9pt; margin-top: 1mm; }
.tag { font-size: 8pt; color: #fff; background: #4b5ccc; border-radius: 2mm; padding: 0 2mm; margin-right: 2mm; }
.tag.t { background: #7a8296; }
.k8 { display: grid; grid-template-columns: repeat(4, 1fr); gap: 2.5mm; margin: 4mm 0 5mm; } .k8 div { border: 1px solid #e4e7ee; border-radius: 2mm; padding: 2.5mm 3mm; }
.k8 span, .k8 small { display: block; color: #687086; font-size: 8.5pt; line-height: 1.3; } .k8 b { font-size: 15pt; line-height: 1.25; } .k8 b.t { font-size: 11pt; } .k8 i { font-style: normal; font-size: 9pt; font-weight: 600; margin-left: 1.5mm; }
.k8 i.up { color: #1d6b3c; } .k8 i.dn { color: #b3372c; } .big { font-size: 13.5pt; line-height: 1.4; margin: 1mm 0 0; } .exp { border: 2px solid #4b5ccc; border-radius: 3mm; padding: 3.5mm 4.5mm; margin-top: 2mm; }
.exp b { font-size: 13pt; } .exp .m { color: #687086; font-size: 9pt; margin-top: 1.5mm; } .pb { break-after: page; } .first li { margin: 1.8mm 0; } svg { display: block; margin: 2mm 0; } .ax { font-size: 7.5pt; fill: #687086; }
"""
CONF_CLS = {'уверенно': 'c-u', 'похоже': 'c-p', 'пока непонятно': 'c-n'}


def _li(c: dict) -> str:
    cls = 'struck' if c.get('struck') else ''
    conf = '' if c.get('struck') else f'<span class="c {CONF_CLS.get(c.get("confidence"), "c-p")}">{H.escape(c.get("confidence") or "")}</span>'
    tail = ' <small>(вычеркнуто: цифра не из пакета)</small>' if c.get('struck') else ''
    return f'<li class="{cls}">{H.escape(c.get("text") or "")}{conf}{tail}</li>'


def _bars(eps: list) -> str:
    xs = [e for e in eps if e.get('d1') is not None or e.get('d7') is not None]
    if not xs:
        return ''
    W, Hh, L, B = 680, 150, 34, 30
    mx = max(max(_f(e.get('d7')) or 0, _f(e.get('d1')) or 0) for e in xs) or 1
    bw = (W - L) / len(xs)
    out = [f'<svg viewBox="0 0 {W} {Hh}" width="100%" role="img" aria-label="Просмотры YouTube по выпускам">',
           f'<line x1="{L}" x2="{W}" y1="{Hh - B}" y2="{Hh - B}" stroke="#c4cad8"/>',
           f'<text x="{L - 4}" y="12" text-anchor="end" class="ax">{H.escape(reportcheck.fmt(mx))}</text>']
    for i, e in enumerate(xs):
        x = L + i * bw
        for j, (k, col) in enumerate((('d1', '#b9c2ef'), ('d7', '#4b5ccc'))):
            v = _f(e.get(k))
            if v is None:
                continue
            h = (Hh - B - 14) * v / mx
            out.append(f'<rect x="{x + bw * (0.12 + 0.38 * j):.1f}" y="{Hh - B - h:.1f}" width="{bw * 0.36:.1f}" height="{h:.1f}" fill="{col}" rx="1.5"/>')
        out.append(f'<text x="{x + bw / 2:.1f}" y="{Hh - B + 12}" text-anchor="middle" class="ax">{H.escape(_date_ru(e.get("day")))}</text>')
    out.append(f'<text x="{L}" y="{Hh - 3}" class="ax">светлые — 1-е сутки, тёмные — 7-й день</text></svg>')
    return ''.join(out)


def _speech_svg(weeks: list) -> str:
    xs = [w for w in weeks if w.get('fillers_per_min') is not None]
    if not xs:
        return ''
    W, Hh, L, B = 680, 110, 34, 26
    mx = max(6.5, max(float(w['fillers_per_min']) for w in xs))
    bw = (W - L) / len(xs)
    y = lambda v: Hh - B - (Hh - B - 10) * v / mx
    out = [f'<svg viewBox="0 0 {W} {Hh}" width="100%" role="img" aria-label="Слова-паразиты по неделям">',
           f'<line x1="{L}" x2="{W}" y1="{y(3):.1f}" y2="{y(3):.1f}" stroke="#2f9e5b" stroke-dasharray="4 3"/><text x="{L - 4}" y="{y(3) + 3:.1f}" text-anchor="end" class="ax">3</text>',
           f'<line x1="{L}" x2="{W}" y1="{y(6):.1f}" y2="{y(6):.1f}" stroke="#d9534f" stroke-dasharray="4 3"/><text x="{L - 4}" y="{y(6) + 3:.1f}" text-anchor="end" class="ax">6</text>']
    for i, w in enumerate(xs):
        v = float(w['fillers_per_min'])
        x = L + i * bw
        out.append(f'<rect x="{x + bw * 0.3:.1f}" y="{y(v):.1f}" width="{bw * 0.4:.1f}" height="{Hh - B - y(v):.1f}" fill="#4b5ccc" rx="1.5"/>')
        out.append(f'<text x="{x + bw / 2:.1f}" y="{Hh - B + 12}" text-anchor="middle" class="ax">{H.escape(str(w.get("week", "")).split("-W")[-1])}-я нед.</text>')
    out.append(f'<text x="{L}" y="{Hh - 3}" class="ax">паразиты в минуту: зелёная линия — цель, красная — тревога</text></svg>')
    return ''.join(out)


def main_claim(rep: dict) -> str:
    """Главный вывод: поле main; в отчётах до 25.12 его нет — последняя живая строка итога."""
    x = rep.get('main') or {}
    if x.get('text') and not x.get('struck'):
        return x['text']
    live = [c['text'] for c in rep.get('summary') or [] if c.get('text') and not c.get('struck')]
    t = re.sub(r'^Главный вывод:\s*', '', live[-1]) if live else ''
    return t[:1].upper() + t[1:]


def main_rec(recs: list) -> dict | None:
    """Эксперимент месяца: первый живой совет-эксперимент, а нет такого — первый живой совет."""
    live = [r for r in recs or [] if not r.get('struck') and r.get('status') != 'rejected']
    return next((r for r in live if r.get('kind') == 'experiment'), live[0] if live else None)


def _num(m: dict, v) -> str:
    if v is None:
        return '—'
    if m['unit'] == 'text':
        return str(v)
    if m['unit'] == 'sec':
        return f'{int(round(v)) // 60}:{int(round(v)) % 60:02d}'
    return reportcheck.fmt(v, '%' if m['unit'] == 'pct' else '')


def together_html(t: dict | None) -> str:
    """(29.12) Длинные, короткие и нарезки — одной таблицей на первой странице. Чего в месяце не было — без строки."""
    rows = [x for x in (t or {}).get('rows') or [] if x.get('n')]
    if len(rows) < 3:      # один вид роликов и «вместе» — то же самое
        return ''
    n = lambda v: H.escape(reportcheck.fmt(v or 0))      # noqa: E731
    return ('<table><tr><th>Что вышло</th><th class="r">Роликов</th><th class="r">Просмотры</th><th class="r">Лайки</th><th class="r">Комментарии</th><th class="r">Подписки</th></tr>'
            + ''.join(f'<tr><td>{"<b>" if x["key"] == "all" else ""}{H.escape(x["name"])}{"</b>" if x["key"] == "all" else ""}'
                      + (f' <small>закрыто {t["closed"]}</small>' if x['key'] == 'cuts' and t.get('closed') else '')
                      + f'</td><td class="r">{n(x["n"])}</td><td class="r"><b>{n(x["views"])}</b></td><td class="r">{n(x["likes"])}</td><td class="r">{n(x["comments"])}</td><td class="r">{n(x["subs"])}</td></tr>'
                      for x in rows) + '</table>')


def first_page(row: dict, recs: list) -> str:
    """Первая страница — «что изменилось, один вывод, один эксперимент» (Главный план 9.2). Остальное — со второй."""
    rep, mini, m = row.get('report') or {}, row.get('mini') or {}, row['month']
    f = mini.get('first') or {}
    nxt = MON_GEN[int(m[5:7]) % 12]
    out = [f'<div class="first"><h1>{H.escape(month_name(m).capitalize())}: главное</h1><div class="sub">{H.escape(mini.get("name") or row["direction_id"])} · числа посчитаны кодом по '
           f'{H.escape(_date_ru(mini.get("counted_to")))}</div>']
    if f.get('metrics'):
        cells = []
        for x in f['metrics']:
            ch = x.get('chg')
            arrow = '' if not ch else f'<i class="{"up" if ch > 0 else "dn"}">{"▲" if ch > 0 else "▼"} {reportcheck.fmt(abs(ch))}{" п. п." if x.get("pp") else " %"}</i>'
            v = _num(x, x.get('v'))
            cells.append(f'<div><span>{H.escape(x["label"])}</span><b{" class=t" if x["unit"] == "text" and len(v) > 9 else ""}>{H.escape(v)}</b>{arrow}<small>{H.escape(x.get("sub") or "")}</small></div>')
        out.append('<div class="k8">' + ''.join(cells) + '</div>')
    out.append(together_html(f.get('together')))
    mc = main_claim(rep)
    chg = [c['text'] for c in rep.get('summary') or [] if not c.get('struck') and c.get('text') and not c['text'].lower().endswith(mc.lower() or '\n')][:3]
    if chg:
        out.append('<h2>Что изменилось</h2><ul>' + ''.join(f'<li>{H.escape(t)}</li>' for t in chg) + '</ul>')
    if mc:
        out.append(f'<h2>Вывод</h2><p class="big">{H.escape(mc)}</p>')
    r = main_rec(recs)
    if r:
        lab = monthpack.METRICS.get(r.get('metric_key'), r.get('metric_key') or '')
        out.append(f'<h2>Один эксперимент в {nxt}</h2><div class="exp"><b>{H.escape(r.get("title") or "")}</b><div>{H.escape(r.get("text") or "")}</div>'
                   + (f'<div><i>Меняем:</i> {H.escape(r["change"])}</div>' if r.get('change') else '')
                   + f'<div class="m">Сработало, если: {H.escape(r.get("threshold") or lab)} · {int(r.get("days") or 14)} дн.</div></div>'
                   '<div class="note">Студия → «Месяц · отчёт» → «Принять» или «Отклонить».</div>')
    return ''.join(out) + '</div><div class="pb"></div>'


def render_html(row: dict, recs: list | None = None) -> str:
    rep, mini = row.get('report') or {}, row.get('mini') or {}
    m = row['month']
    secs = {s['id']: s for s in rep.get('sections') or []}
    rl0 = recs if recs is not None else [r for r in rep.get('recs') or [] if not r.get('struck')]
    parts = [first_page(row, rl0),
             f'<h1>Отчёт за {H.escape(month_name(m))}: подробно</h1><div class="sub">{H.escape(mini.get("name") or row["direction_id"])} · числа посчитаны кодом по '
             f'{H.escape(_date_ru(mini.get("counted_to")))} · написал Claude Opus, проверили код и Claude Sonnet</div>']
    notes = list(mini.get('notes') or []) + [f'блок «{k}» не собрался: {v}' for k, v in (mini.get('errors') or {}).items()]
    if notes:
        parts.append('<div class="note warn"><b>Что не учтено:</b><br>' + '<br>'.join('• ' + H.escape(n) for n in notes) + '</div>')
    # 1. что советовали и что вышло — таблица кодом + слова ИИ
    parts.append('<h2>1. Что советовали и что вышло</h2>')
    past = row.get('past') or []
    if past:
        trs = []
        for p in past:
            mn = p.get('main') or {}
            ch = '' if mn.get('change_pct') is None else (('+' if mn['change_pct'] > 0 else '') + reportcheck.fmt(mn['change_pct'], '%'))
            trs.append(f'<tr><td>{H.escape(p.get("month") or "")}</td><td>{H.escape(p.get("title") or "")}</td><td>{H.escape(REC_STATUS.get(p.get("status"), p.get("status") or ""))}</td>'
                       f'<td class="r">{H.escape(ch) or "—"}</td><td>{H.escape(p.get("verdict") or "—")}</td></tr>')
        parts.append('<table><tr><th>Месяц</th><th>Совет</th><th>Статус</th><th class="r">Изменение</th><th>Итог</th></tr>' + ''.join(trs) + '</table>')
    cl = (secs.get('past') or {}).get('claims') or []
    if cl:
        parts.append('<ul>' + ''.join(_li(c) for c in cl) + '</ul>')
    elif not past:
        parts.append('<div class="note">Это первый автоотчёт: советов ещё не было.</div>')
    parts.append('<h2>2. Итог месяца</h2><ul>' + ''.join(_li(c) for c in rep.get('summary') or []) + '</ul>')
    n = 3
    for sid, title in reportcheck.SECTIONS:
        if sid in ('past', 'summary'):
            continue
        s = secs.get(sid) or {}
        parts.append(f'<h2>{n}. {H.escape(title)}</h2>')
        if sid == 'episodes':
            parts.append(_bars(mini.get('episodes') or []))
        if sid == 'speech':
            parts.append(_speech_svg(mini.get('speech_weeks') or []))
        cl = s.get('claims') or []
        parts.append('<ul>' + ''.join(_li(c) for c in cl) + '</ul>' if cl else '<div class="note">нет данных</div>')
        if sid == 'speech' and rep.get('speech_tips'):
            parts.append('<p><b>3 совета по речи:</b></p><ol>' + ''.join(_li(c).replace('<li', '<li', 1) for c in rep['speech_tips']) + '</ol>')
        n += 1
    vc = mini.get('video_compare') or {}
    if vc.get('status') == 'ready':
        parts.append(f'<h2>{n}. Лучшие и худшие выпуски глазами (Gemini)</h2>')
        names = lambda xs: ', '.join(f'{_date_ru(x.get("day"))} «{H.escape(x.get("title") or "")}»' for x in xs)   # noqa: E731
        parts.append(f'<div class="sub">Лучшие по удержанию: {names(vc.get("best") or [])}. Худшие: {names(vc.get("worst") or [])}. '
                     + ('Смотрел ролики по ссылкам YouTube.' if vc.get('mode') == 'video' else 'Сравнение по расшифровкам, признакам и разбору горячих мест.')
                     + (f' {H.escape(vc["note"])}' if vc.get('note') else '') + '</div>')
        if vc.get('summary'):
            parts.append(f'<p>{H.escape(vc["summary"])}</p>')
        dfs = vc.get('differences') or []
        if dfs:
            parts.append('<table><tr><th>Что</th><th>В лучших</th><th>В худших</th><th>Вывод</th></tr>' + ''.join(
                f'<tr><td>{H.escape(d.get("aspect") or "")}</td><td>{H.escape(d.get("best") or "")}</td><td>{H.escape(d.get("worst") or "")}</td>'
                f'<td>{H.escape(d.get("takeaway") or "")}</td></tr>' for d in dfs) + '</table>')
        if vc.get('advice'):
            parts.append('<p><b>Что попробовать:</b></p><ol>' + ''.join(f'<li>{H.escape(a)}</li>' for a in vc['advice']) + '</ol>')
        parts.append('<div class="note">Этот раздел пишет Gemini по картинке и словам; проверку чисел кодом он не проходит — это наблюдения, не цифры.</div>')
        n += 1
    elif vc.get('status') in ('error', 'limit'):
        parts.append(f'<div class="note warn">Сравнение лучших и худших выпусков (Gemini) не вышло: {H.escape(vc.get("error") or "")}</div>')
    parts.append(f'<h2>{n}. Что делаем дальше</h2>')
    rl = recs if recs is not None else [r for r in rep.get('recs') or [] if not r.get('struck')]
    if not rl:
        parts.append('<div class="note">Советов с проверяемой метрикой нет.</div>')
    for r in rl:
        lab = monthpack.METRICS.get(r.get('metric_key'), r.get('metric_key'))
        st = REC_STATUS.get(r.get('status'), '') if r.get('status') else ''
        parts.append(f'<div class="rec"><span class="tag{"" if r.get("kind") == "experiment" else " t"}">{"эксперимент" if r.get("kind") == "experiment" else "правка"}</span>'
                     f'<small>{H.escape(r.get("area") or "")}</small>{" · <small>" + H.escape(st) + "</small>" if st else ""}<br><b>{H.escape(r.get("title") or "")}</b>'
                     f'<div>{H.escape(r.get("text") or "")}</div>' + (f'<div><i>Меняем:</i> {H.escape(r.get("change") or "")}</div>' if r.get('change') else '') +
                     f'<div class="m">Метрика: {H.escape(lab)} ({"ждём рост" if r.get("expect") != "down" else "ждём снижение"}) · порог: {H.escape(r.get("threshold") or "—")} · '
                     f'срок: {int(r.get("days") or 14)} дн. · откат: {H.escape(r.get("rollback") or "—")}</div></div>')
    parts.append('<div class="note">Советы — предложения. В Студии («Месяц · отчёт») у каждого кнопки «Принять / Отклонить / Изменить»; '
                 '«Принять» записывает эксперимент в журнал «в плане», начинаешь его сам.</div>')
    rem = [x for x in row.get('remarks') or [] if x.get('problem')]
    soft = [x for x in row.get('issues') or [] if not x.get('hard')]
    if rem or soft:
        parts.append('<h2>Пометки проверки</h2><div class="note warn">' + '<br>'.join(
            ['• ' + H.escape(f'{x.get("where")}: {x.get("problem")}' + (f' — {x.get("fix")}' if x.get('fix') else '')) for x in rem] +
            ['• ' + H.escape(f'{x.get("where")}: {x.get("text")}') for x in soft]) + '</div>')
    return ('<!DOCTYPE html><html lang="ru"><head><meta charset="utf-8"><title>' + H.escape(f'Отчёт {month_name(m)} — {mini.get("name") or ""}') +
            f'</title><style>{CSS}</style></head><body>' + ''.join(parts) + '</body></html>')


def to_pdf(page: str) -> bytes | None:
    """PDF печатает Chrome на сервере монтажа. Не ответил — отчёт остаётся страницей в Студии."""
    try:
        r = httpx.post(config.WORKER_URL + '/pdf', headers={'X-Worker-Key': config.WORKER_KEY}, json={'html': page}, timeout=120)
        if r.status_code == 200 and r.content[:5] == b'%PDF-':
            return r.content
        log.warning('PDF: сервер монтажа ответил %s', r.status_code)
    except httpx.HTTPError as e:
        log.warning('PDF: %s', e)
    return None


def send_report(rid: int, ws: str = config.WORKSPACE) -> dict:
    """PDF в Telegram (n8n К10, sendDocument). Нет PDF или К10 молчит — короткое сообщение через очередь уведомлений."""
    r = db.q1('SELECT * FROM studio_reports WHERE id = %s AND workspace_id = %s', (int(rid), ws))
    if not r:
        raise LookupError('Нет такого отчёта')
    mini, rep = r.get('mini') or {}, r.get('report') or {}
    lines = [f'📊 Отчёт за {month_name(r["month"])} — {mini.get("name") or r["direction_id"]}']
    mc, mr = main_claim(rep), main_rec(recs_list(r['direction_id'], [r['month']], ws) or rep.get('recs') or [])
    if mc:
        lines.append('Вывод: ' + mc)
    if mr:
        lines.append(f'Эксперимент в {MON_GEN[int(r["month"][5:7]) % 12]}: {mr.get("title") or ""}')
    lines.append('Первая страница — главное, дальше подробно. «Принять» или «Отклонить» — в Студии: «Месяц · отчёт».')
    cap = '\n'.join(lines)
    err = ''
    if r.get('pdf'):
        try:
            resp = flow.post(WEBHOOK_PDF, {'chat_id': config.OWNER_CHAT_ID or '', 'caption': cap[:1000], 'file_name': f'Отчёт {r["month"]} {r["direction_id"]}.pdf',
                                           'pdf_b64': base64.b64encode(bytes(r['pdf'])).decode()}, 120)
            if resp.status_code == 200:
                db.x("UPDATE studio_reports SET status = 'sent', sent_at = now(), send_error = '', updated_at = now() WHERE id = %s", (r['id'],))
                return {'ok': True, 'via': 'pdf'}
            err = f'К10 ответил {resp.status_code}'
        except httpx.HTTPError as e:
            err = f'К10 не ответил: {e.__class__.__name__}'
    else:
        err = 'PDF нет'
    db.notify(cap + ('\n(PDF не ушёл: ' + err + ')' if err else ''), 'report', ws)
    db.x("UPDATE studio_reports SET status = 'sent', sent_at = now(), send_error = %s, updated_at = now() WHERE id = %s", (err, r['id']))
    return {'ok': True, 'via': 'text', 'error': err}


def file(did: str, month: str, kind: str = 'pdf', rid: int = 0, ws: str = config.WORKSPACE):
    ensure()
    r = db.q1('SELECT id, month, direction_id, html, pdf FROM studio_reports WHERE workspace_id = %s AND id = %s', (ws, int(rid))) if rid else \
        db.q1('SELECT id, month, direction_id, html, pdf FROM studio_reports WHERE workspace_id = %s AND direction_id = %s AND month = %s AND html IS NOT NULL '
              'ORDER BY id DESC LIMIT 1', (ws, did, monthpack.month_range(month)[0]))
    if not r or not r.get('html'):
        raise LookupError('Отчёта ещё нет')
    if kind == 'pdf':
        if not r.get('pdf'):
            raise LookupError('PDF нет — открой отчёт страницей')
        return bytes(r['pdf']), f'report-{r["direction_id"]}-{r["month"]}.pdf'
    return r['html'], f'report-{r["direction_id"]}-{r["month"]}.html'


def view(did: str, month: str = '', ws: str = config.WORKSPACE) -> dict:
    """Для страницы «Месяц · отчёт»: последний отчёт, его советы, A/B-тесты месяца, переключатель и настройки."""
    ensure()
    month = monthpack.month_range(month)[0]
    r = latest(did, month, ws)
    out = _report_out(r) if r else None
    if out:
        out['has_pdf'], out['has_html'] = bool(r.get('pdf')), bool(r.get('html'))
    return {'month': month, 'flag_on': flag_on(did, ws), 'cfg': {k: v for k, v in cfg(ws).items() if k in ('writer', 'checker', 'day', 'hour')},
            'running': (ws, did, month) in _running, 'report': out, 'recs': recs_list(did, [month], ws), 'ab': ab_list(did, month, ws),
            'areas': list(reportcheck.AREAS), 'metrics': monthpack.METRICS, 'rec_status': REC_STATUS, 'ab_results': AB_RESULTS}


# ---------- 7. расписание: 3-го числа 06:00 по Софии (до 7-го — догоняет, если сервер был выключен) ----------
def due(now: dt.datetime, c: dict) -> str | None:
    day, hour = int(c.get('day') or 3), int(c.get('hour') or 6)
    if day <= now.day <= day + 4 and (now.day > day or now.hour >= hour):
        return prev_month(now.strftime('%Y-%m'))
    return None


def early(r: dict, m: str) -> bool:
    """Отчёт за месяц m начат, когда месяц ещё шёл (по Софии): в нём не все выпуски, месяц он не закрывает."""
    at = r.get('created_at')
    return bool(at) and at.astimezone(TZ).strftime('%Y-%m') <= m


MIN_EPISODES = 3      # меньше трёх выпусков за месяц — отчёта нет: ни одной группы, а Opus и PDF стоят денег («Автоматизация»: один ролик за декабрь)


def episodes_n(did: str, m: str, ws: str = config.WORKSPACE) -> int:
    return sum(1 for day, _it in monthpack._all_episodes(did, ws)[0] if day.strftime('%Y-%m') == m)


def tick(now: dt.datetime | None = None, ws: str = config.WORKSPACE) -> list:
    ensure()
    now = now or dt.datetime.now(TZ)
    c = cfg(ws)
    m = due(now, c)
    if not m:
        return []
    done = []
    for d in db.q("SELECT id FROM studio_directions WHERE workspace_id = %s AND fx_auto_report = 'TRUE' ORDER BY id", (ws,)):
        did = d['id']
        if (ws, did, m) in _running:
            continue
        r = latest(did, m, ws)
        if r and early(r, m):     # 29.12: пробный отчёт (10.12) и отчёт, собранный раньше по просьбе, — не итог месяца: итоговый собираем всё равно
            r = None
        if r and r['status'] == 'sent':
            continue
        if r and r['status'] == 'ready':   # собран вручную, но не отправлен — отправляем
            try:
                send_report(r['id'], ws)
                done.append((did, 'sent'))
            except Exception as e:   # noqa
                log.warning('отправка отчёта %s: %s', did, e)
            continue
        if r and r['status'] == 'running' and (dt.datetime.now(dt.timezone.utc) - r['updated_at']).total_seconds() < 3600:
            continue
        tries = db.q1("SELECT count(*)::int AS n FROM studio_reports WHERE workspace_id = %s AND direction_id = %s AND month = %s "
                      "AND (created_at AT TIME ZONE 'Europe/Sofia')::date = %s", (ws, did, m, now.date()))['n']
        if tries >= int(c.get('retries_per_day') or 2):
            continue
        if episodes_n(did, m, ws) < MIN_EPISODES:
            continue
        try:
            run(did, m, True, 'auto', ws)
            done.append((did, 'ok'))
        except Exception as e:   # noqa — причина в строке отчёта; следующая попытка — в следующем цикле (не больше 2 в день)
            done.append((did, 'error'))
            if tries + 1 >= int(c.get('retries_per_day') or 2):
                db.notify(f'Месячный отчёт ({did}, {month_name(m)}) не собрался: {str(e)[:200]}. Студия → «Месяц · отчёт» → «Собрать отчёт сейчас».', 'alert', ws)
    return done


def loop() -> None:
    time.sleep(120)
    while True:
        try:
            if db.table_exists('studio_directions'):
                tick()
        except Exception as e:   # noqa
            log.warning('расписание отчёта: %s', e)
        time.sleep(600)
