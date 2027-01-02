"""Направления: настройки каждой рубрики/канала — длительность, стиль, вставки, монтаж, папка на Диске, публикация.

Раньше жили в Google-таблице (лист directions). Теперь хранятся в Студии (таблица studio_directions), а процессы n8n
(К2–К6) читают их узлом «Направления» (Postgres) запросом N8N_SQL. Поля и значения — те же, что были в таблице:
да/нет — строки 'TRUE'/'FALSE', числа — числами, пустое — пустой строкой. Поэтому код процессов менять не пришлось.
"""
import re

from . import config, db

KINDS = {  # тип вставки → подпись в Студии
    'screenshot': 'Скриншот статьи', 'source_media': 'Фото и видео из источника', 'card': 'Карточка источника',
    'quote': 'Цитата', 'number': 'Цифра', 'map': 'Карта', 'diagram': 'Схема',
    'stock': 'Сток-видео', 'wikimedia': 'Архивное фото', 'ai_image': 'Картинка ИИ', 'post': 'Пост канала',
}
MODES = {'sources': 'Новости из источников', 'topic': 'Тема по запросу', 'free': 'Своё видео без сценария'}
PRIVACY = {'private': 'Ограниченный доступ', 'unlisted': 'Доступ по ссылке', 'public': 'Открытый доступ'}
LANGS = {'ru': 'Русский', 'uk': 'Украинский', 'en': 'Английский'}
DELIVERY = {'opinion': 'Новости с моим мнением', 'facts': 'Только новости, без мнения'}
FORMATS = {'horizontal': 'Горизонтальный выпуск (длинные)', 'vertical': 'Вертикальный 9:16 (короткие новости)'}
STOCK = ('pixabay', 'coverr', 'wikimedia', 'openverse', 'nasa')

FLAGS = ('enabled', 'sources_on', 'ai_images', 'publish_youtube', 'publish_telegram', 'publish_tiktok', 'cut_pauses', 'cut_retakes',
         'publish_facebook', 'publish_threads', 'publish_instagram', 'host_on_camera',
         'fx_sfx', 'fx_bleep', 'fx_zoom', 'fx_denoise', 'fx_speedup', 'fx_shorts_fit', 'fx_long_inserts', 'fx_cover', 'fx_cover_pick', 'fx_fb_thumb', 'fx_fb_intro', 'fx_smart_anchors',
         'fx_clean_shots', 'fx_pip_docs', 'fx_pip_mix', 'fx_soft_cuts', 'fx_exit', 'fx_locator_map', 'fx_map_route', 'fx_live_media', 'fx_read_time', 'fx_smart_inserts',
         'fx_own_opinion', 'fx_speech_report', 'fx_file_check', 'fx_smart_sources', 'fx_yt_captions', 'fx_yt_open_long', 'fx_ai_label', 'fx_anchor_order', 'fx_fast_redo', 'fx_precheck', 'fx_cold_open', 'fx_align', 'fx_max_host', 'fx_keyterms', 'fx_stinger', 'fx_hop', 'fx_smart_sound', 'fx_scenes', 'fx_scene_dir', 'fx_doubts', 'fx_voice_opinion', 'fx_stinger_gap', 'fx_live', 'fx_tidy', 'fx_multicam', 'fx_keyguard', 'fx_hidden_pauses', 'fx_local_asr', 'fx_asr_reuse', 'fx_stinger_quiet', 'fx_review_reel', 'fx_insert_fix', 'fx_live_video', 'fx_media', 'fx_ins_look', 'fx_short_inserts', 'fx_sub_fix', 'fx_factory_py', 'fx_script_py', 'fx_memory', 'fx_echelon', 'fx_cover_rotation', 'fx_yt_deep', 'fx_month_stats', 'fx_alerts', 'fx_early_stats', 'fx_retake_window', 'fx_chunk_by_cuts', 'fx_short_chunks', 'fx_render_par', 'fx_auto_report', 'fx_retention_plus', 'fx_video_review', 'fx_comments', 'fx_tg_stats', 'fx_competitors', 'fx_words', 'fx_bot_stats', 'fx_cover_v2', 'fx_cover_mix', 'fx_cover_story', 'fx_corner', 'fx_pulse', 'fx_script_align', 'fx_threads_hook', 'fx_audio_master', 'fx_day_thought', 'fx_len_test', 'fx_no_repeat', 'fx_open_event', 'fx_short_main', 'fx_open_fast', 'fx_title_first', 'fx_say_marks', 'fx_open_ab', 'fx_say_round', 'fx_ask', 'fx_first40', 'fx_shorts_out', 'fx_avto', 'fx_skip_story', 'fx_plan_py', 'fx_resume', 'fx_ear',
         'fx_v_script', 'fx_v_inserts', 'fx_v_montage', 'fx_v_publish', 'fx_v_word_hl', 'fx_v_plates', 'fx_v_transitions', 'fx_v_len_check', 'fx_v_face', 'fx_v_intro', 'fx_v_go', 'fx_v_route')  # fx_day_thought — подача: мысль дня во вступлении и итоге, мнение главных сюжетов — ответ на их вопрос, заголовок-формула, рубрики и «Коротко» (К3, 18.12); fx_len_test — тест длины: короткий выпуск 12–15 мин и обычный по очереди, метки эксперимента сами (К3 «Конфиг»/«Направления», Студия monthpack, 18.12)  # fx_audio_master — звук −14 LUFS без хрипа: второй проход звука готового ролика, лимитер, пик ≤ −1 dBTP (сервер монтажа, 18.12, Главный план 6.1)  # fx_threads_hook — Threads: цепляющая цепочка: 1-й пост — обложка картинкой и крючок, «главное за день», сюжеты с позицией и вопросом, ссылка в последнем (Студия pubtexts.py, meta.py, 18.12)  # fx_script_align — дубли по сценарию: вся речь напротив сценария, возврат назад = дубль, пропавшие главы по выравниванию (К5, 18.12, Главный план 5)  # fx_pulse — «пульс» выпуска: превью нет к 16:00 / не опубликовано к 17:00 → Telegram (Студия alerts.py, правило 15, 18.12)  # fx_cover_v2 — обложка v2: только шаблоны с фото, без ротации «не как вчера», крупный текст, угол под длительностью пустой (Студия cover.py, pubtexts.py, сервер монтажа, 18.12); fx_corner — ведущий крупно, вставка в углу: каждое 2-е фото и скрин — карточкой справа сверху (К5 «Монтажный план», сервер монтажа, 18.12)  # fx_short_chunks — куски по 2 минуты записи вместо 4: правка на монтажном столе пересобирает кусок вдвое короче (К5, 15.12)  # fx_local_asr — точные слова: GigaAM на сервере монтажа рядом с AssemblyAI, сверка растянутых слов (К5 «Точные слова (GigaAM)», 15.12)  # fx_bot_stats — статистика в боте-продюсере: /вчера, /сегодня, /сравни, /уходы… (К2 → Студия botstats.py; свободный текст — Claude Haiku выбирает команду, 11.12)  # fx_words — слова и упаковка (шаг 9): метки заголовка/обложки/начала, сглаженный CTR групп; fx_competitors — чужие каналы: снимок раз в сутки (n8n К13 → YouTube Data API, запасной ход RSS), выбросы 3× медианы, обложки и до 20 роликов в месяц в Gemini (Студия competitors.py, 11.12)  # fx_tg_stats — Telegram-канал подробно (вход MTProto: просмотры, пересылки, реакции, рост, источники) и воронка: ссылки /go/, метки бота, приглашения по площадкам, заявки (Студия tgdeep.py, funnel.py, 11.12);  # fx_comments — комментарии YouTube/Facebook/Threads с тоном (Haiku), время просмотра Facebook, репосты и цитаты Threads (Студия comments.py, n8n К8-К, 11.12); fx_video_review — разбор видео по смыслу: кадры в горячих местах + Gemini Flash-Lite, раз в месяц — сравнение лучших и худших (Студия video_review.py, 11.12); fx_retention_plus — удержание подробно: 100 точек с секундами, уходы и приходы, сюжеты, «голые» куски и речь на кривой, признаки выпуска в пакете (Студия ytdeep.py, 10.12); fx_auto_report — месячный отчёт сам 3-го числа: Opus пишет, код и Sonnet проверяют, PDF в Telegram (Студия analyst.py + n8n К10, 10.12); fx_chunk_by_cuts — куски по склейкам записи: правка пересобирает только свой кусок, «Пересобрать» берёт готовое у прошлого номера (сервер монтажа, 10.12); fx_month_stats — месячная статистика: фон дня и журнал экспериментов (Студия monthpack.py, 10.12); fx_yt_deep — статистика YouTube: CTR обложки, удержание, трафик (n8n «К8-Р», Студия ytdeep.py); fx_cover_rotation — обложка: 8 шаблонов и ротация «не как вчера» (Студия cover.py, сервер монтажа); fx_memory — память выпусков: новое/развитие/повтор, окно с прошлого выпуска, усталость темы, лог в бот (К3, Студия memory.py); fx_echelon — второй эшелон: рубрики Z-каналов, резонанс Украины, обещали — проверили, фейк и цифра дня (К3); fx_keyguard — замазывать ключи и токены на записи экрана (К5, сервер монтажа); fx_multicam — ноутбук + телефон в одном ролике: подпапка выпуска на Диске (К5, сервер монтажа); fx_tidy — уборка после публикации (Студия, tidy.py); fx_live — «Ход выпуска» в Студии (только показ); fx_stinger_gap — «Радар» без паузы: вклейка в ленту (К5, сервер монтажа); fx_voice_opinion — мнение голосом в бот (К2, суфлёр); fx_doubts — экран сомнительных вставок (Студия); fx_stinger — заставка «Радар» (К5, сервер монтажа); fx_keyterms — словарь названий для AssemblyAI (К5); fx_max_host — не дольше 30 с одному в кадре (К5); fx_align — вставки по сквозному выравниванию (К5); fx_cold_open — холодное открытие и сюжеты по важности (К3); fx_precheck — проверка вставок до записи (К4 «Проверка вставок до записи», К5); fx_anchor_order — вставки по месту в тексте (К5); fx_fast_redo — пересборка только изменённых кусков (К5, сервер монтажа); fx_ai_label — отметка «ИИ-контент» на YouTube (К6); fx_yt_captions — дорожка субтитров на YouTube (К6); fx_smart_sources — умный отбор источников (К3); fx_file_check — проверка готового файла FFmpeg (К5, сервер монтажа); fx_* — эффекты монтажа, читают К3/К4/К5; fx_own_opinion — мнение своими словами
         # (К3, суфлёр, К5); fx_v_* — короткие новости (вертикаль 9:16, 18.12, задача 68): КН1 сценарий, КН2 вставки 9:16, КН3 монтаж, КН4 публикация, fx_v_go — ссылка «полный выпуск» через /go/ Студии (счёт переходов, 19.12),
         # подсветка слова, плашки, переходы, проверка длины, кадр по лицу, заставка — раздел Студии «Короткие новости» (shorts.py); fx_speech_report — разбор речи после монтажа (К9) и списки оборотов в промпте К3
EXTRA = ('sort', 'publish_facebook', 'publish_threads', 'publish_instagram', 'hashtags', 'publish_slots', 'insert_brief',
         'format', 'v_seconds', 'v_preset')  # 18.12 задача 68: формат (horizontal / vertical), длина и пресет коротких новостей  # есть в Студии, но не в запросе n8n: Facebook и Threads публикует сама Студия
# publish_slots — окна публикации по расписанию (schedule.py): «В ближайшее окно» у выпуска
# publish_telegram — из бывшей таблицы, в запросе n8n он есть, но К6 его не читает: «Telegram вместе с YouTube» делает Студия (telegram.py)
TAG_RE = re.compile(r'#?([^\W_][\w]{0,49})')


def tags(raw, limit: int = 10) -> list:
    """Хэштеги из строки или списка: «#БезСказок новости, #война» → ['#БезСказок', '#новости', '#война']. Без повторов."""
    # в списке «#бюджет ЕС» — один хэштег из двух слов: склеиваем; в строке пробел разделяет хэштеги
    items = [re.sub(r'\s+', '', str(x or '')) for x in raw] if isinstance(raw, list) else re.split(r'[\s,;]+', str(raw or ''))
    out, seen = [], set()
    for it in items:
        m = TAG_RE.fullmatch(str(it or '').strip())
        if not m:
            continue
        t = '#' + m.group(1)
        if t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return out[:limit]
LABELS = {'minutes': 'Длительность', 'words_per_min': 'Темп чтения', 'shorts': 'Шортсов', 'pause_cut_ms': 'Паузы длиннее',
          'pause_keep_ms': 'Оставлять от паузы', 'sort': 'Порядок', 'v_seconds': 'Длина короткого ролика, с'}
INTS = {'minutes': (1, 90), 'words_per_min': (60, 250), 'shorts': (0, 5), 'pause_cut_ms': (200, 3000), 'pause_keep_ms': (0, 1000), 'sort': (0, 999),
        'v_seconds': (15, 600)}
# порядок полей — как в бывшей таблице (новые поля — в конце): так узлы n8n получают ровно то, что получали раньше
FIELDS = ('id', 'enabled', 'name', 'mode', 'sources_on', 'inserts', 'ai_images', 'language', 'minutes', 'words_per_min', 'shorts',
          'drive_folder_id', 'brand_color', 'accent_color', 'logo_url', 'style_prompt', 'publish_youtube', 'publish_telegram',
          'publish_tiktok', 'youtube_privacy', 'stock_sources', 'cut_pauses', 'pause_cut_ms', 'pause_keep_ms', 'cut_retakes',
          'delivery')

N8N_SQL = ("SELECT (row_number() OVER (ORDER BY sort, created_at, id) + 1)::int AS row_number, " + ', '.join(FIELDS) +
           " FROM studio_directions WHERE workspace_id = 'main' ORDER BY sort, created_at, id")

ID_RE = re.compile(r'^[a-z][a-z0-9_-]{1,30}$')
COLOR_RE = re.compile(r'^#[0-9a-fA-F]{6}$')
FOLDER_RE = re.compile(r'(?:folders/|id=)([A-Za-z0-9_-]{10,})')


def _row(r: dict) -> dict:
    """Строка базы → вид для Студии: да/нет — True/False, вставки и сток — списки, ссылка на папку."""
    out = {k: r.get(k) for k in FIELDS + EXTRA}
    for k in FLAGS:
        out[k] = str(r.get(k) or '').upper() == 'TRUE'
    out['format'] = r.get('format') or 'horizontal'
    out['inserts'] = [k for k in str(r.get('inserts') or '').split(',') if k.strip()]
    out['stock_sources'] = [k for k in str(r.get('stock_sources') or '').split(',') if k.strip()]
    out['publish_slots'] = [k for k in str(r.get('publish_slots') or '').split(',') if k.strip()]
    fid = r.get('drive_folder_id') or ''
    out['folder_url'] = f'https://drive.google.com/drive/folders/{fid}' if fid else ''
    out['updated_at'] = r['updated_at'].isoformat() if r.get('updated_at') else None
    out['updated_by'] = r.get('updated_by')
    return out


def list_(ws: str = config.WORKSPACE) -> list:
    rows = db.q('SELECT * FROM studio_directions WHERE workspace_id = %s ORDER BY sort, created_at, id', (ws,))
    eps = {}
    if db.table_exists('k_episodes'):
        for r in db.q("SELECT direction_id, count(*)::int AS n, max(created_at) AS last FROM k_episodes "
                      "WHERE created_at > now() - interval '30 days' AND coalesce(mode, '') <> 'base' GROUP BY direction_id"):
            eps[r['direction_id']] = r
    src = {r['direction_id']: r['n'] for r in db.q('SELECT direction_id, count(*)::int AS n FROM studio_sources '
                                                    'WHERE workspace_id = %s AND enabled GROUP BY direction_id', (ws,))}
    out = []
    for r in rows:
        d = _row(r)
        e = eps.get(r['id']) or {}
        d['episodes_30d'] = e.get('n', 0)
        d['last_episode_at'] = e['last'].isoformat() if e.get('last') else None
        d['sources_on_count'] = src.get(r['id'], 0)
        out.append(d)
    return out


def get(did: str, ws: str = config.WORKSPACE) -> dict:
    r = db.q1('SELECT * FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, did))
    if not r:
        raise LookupError('Нет такого направления')
    return _row(r)


def _flag(v) -> str:
    if isinstance(v, str):
        return 'TRUE' if v.strip().upper() in ('TRUE', '1', 'ДА', 'YES', 'ON') else 'FALSE'
    return 'TRUE' if v else 'FALSE'


def _clean(data: dict) -> dict:
    """Проверка и приведение полей формы к виду хранения. Неизвестные поля молча пропускаем."""
    out = {}
    for k in FLAGS:
        if k in data:
            out[k] = _flag(data[k])
    for k, (lo, hi) in INTS.items():
        if k in data:
            try:
                v = int(float(data[k]))
            except (TypeError, ValueError):
                raise ValueError(f'«{LABELS[k]}»: нужно число')
            if not lo <= v <= hi:
                raise ValueError(f'«{LABELS[k]}»: от {lo} до {hi}')
            out[k] = v
    if 'name' in data:
        name = str(data['name'] or '').strip()
        if not name:
            raise ValueError('Нужно название')
        out['name'] = name[:120]
    if 'mode' in data:
        if data['mode'] not in MODES:
            raise ValueError('Неизвестный режим')
        out['mode'] = data['mode']
    if 'language' in data:
        lang = str(data['language'] or 'ru').strip().lower()
        if not re.fullmatch(r'[a-z]{2}', lang):
            raise ValueError('Язык — две латинские буквы, например ru')
        out['language'] = lang
    if 'inserts' in data:
        kinds = data['inserts'] if isinstance(data['inserts'], list) else str(data['inserts'] or '').split(',')
        kinds = [k.strip() for k in kinds if k and k.strip()]
        bad = [k for k in kinds if k not in KINDS]
        if bad:
            raise ValueError('Неизвестные вставки: ' + ', '.join(bad))
        if not kinds:
            raise ValueError('Выбери хотя бы один вид вставок')
        out['inserts'] = ','.join(k for k in KINDS if k in kinds)  # порядок как в списке
        if 'ai_images' not in data:  # картинки ИИ включаются вместе с этим видом вставок
            out['ai_images'] = 'TRUE' if 'ai_image' in kinds else 'FALSE'
    if 'stock_sources' in data:
        st = data['stock_sources'] if isinstance(data['stock_sources'], list) else str(data['stock_sources'] or '').split(',')
        st = [s.strip().lower() for s in st if s and s.strip()]
        bad = [s for s in st if s not in STOCK]
        if bad:
            raise ValueError('Неизвестные стоки: ' + ', '.join(bad))
        out['stock_sources'] = ','.join(s for s in STOCK if s in st)  # пусто — набор по умолчанию
    for k in ('brand_color', 'accent_color'):
        if k in data:
            c = str(data[k] or '').strip()
            if not COLOR_RE.match(c):
                raise ValueError('Цвет — в виде #RRGGBB')
            out[k] = c.upper()
    if 'logo_url' in data:
        u = str(data['logo_url'] or '').strip()
        if u and not re.match(r'^https?://', u):
            raise ValueError('Логотип — ссылка, начинается с https://')
        out['logo_url'] = u[:500]
    if 'drive_folder_id' in data:
        raw = str(data['drive_folder_id'] or '').strip()
        m = FOLDER_RE.search(raw)
        fid = m.group(1) if m else raw
        if fid and not re.fullmatch(r'[A-Za-z0-9_-]{10,}', fid):
            raise ValueError('Папка на Диске: вставь ссылку на папку или её номер')
        out['drive_folder_id'] = fid
    if 'style_prompt' in data:
        out['style_prompt'] = str(data['style_prompt'] or '').strip()[:4000]
    if 'insert_brief' in data:  # бриф для вставок (видео без сценария): о чём ролик и какие вставки нужны
        out['insert_brief'] = str(data['insert_brief'] or '').strip()[:2000]
    if 'hashtags' in data:
        raw = data['hashtags']
        bad = [w for w in (raw if isinstance(raw, list) else re.split(r'[\s,;]+', str(raw or ''))) if w and not TAG_RE.fullmatch(w.strip())]
        if bad:
            raise ValueError('Хэштег — одно слово из букв и цифр, можно слитно: ' + ', '.join(bad[:3]))
        out['hashtags'] = ' '.join(tags(raw))
    if 'delivery' in data:
        if data['delivery'] not in DELIVERY:
            raise ValueError('Подача: «с мнением» или «только новости»')
        out['delivery'] = data['delivery']
    if 'publish_slots' in data:
        from .schedule import clean_slots
        out['publish_slots'] = clean_slots(data['publish_slots'])
    if 'format' in data:
        if data['format'] not in FORMATS:
            raise ValueError('Формат: horizontal или vertical')
        out['format'] = data['format']
    if 'v_preset' in data:
        vp = str(data['v_preset'] or '').strip()
        if not re.fullmatch(r'[a-z0-9_-]{2,40}', vp):
            raise ValueError('Пресет раскладок: латиница, цифры, - и _')
        out['v_preset'] = vp
    if 'youtube_privacy' in data:
        if data['youtube_privacy'] not in PRIVACY:
            raise ValueError('Неизвестный доступ к видео')
        out['youtube_privacy'] = data['youtube_privacy']
    return out


def save(did: str, data: dict, actor: str = 'owner', ws: str = config.WORKSPACE) -> dict:
    """Изменить направление: меняются только присланные поля. В журнал действий пишется, что было и что стало."""
    old = db.q1('SELECT * FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, did))
    if not old:
        raise LookupError('Нет такого направления')
    new = _clean(data)
    diff = {k: [old.get(k), v] for k, v in new.items() if old.get(k) != v}
    if diff:
        cols = ', '.join(f'{k} = %s' for k in diff)
        db.x(f'UPDATE studio_directions SET {cols}, updated_at = now(), updated_by = %s WHERE workspace_id = %s AND id = %s',
             tuple(v[1] for v in diff.values()) + (actor, ws, did))
        db.audit(actor, 'direction_update', {'id': did, 'changes': {k: [str(a)[:80], str(b)[:80]] for k, (a, b) in diff.items()}}, ws)
    return get(did, ws)


def create(did: str, data: dict, copy_from: str | None = None, actor: str = 'owner', ws: str = config.WORKSPACE) -> dict:
    """Новое направление. copy_from — взять настройки другого направления за основу (папку на Диске не копируем)."""
    did = str(did or '').strip().lower()
    if not ID_RE.match(did):
        raise ValueError('Код направления — латиницей, 2–31 знак, например blog или history')
    if db.q1('SELECT 1 AS x FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, did)):
        raise ValueError('Направление с таким кодом уже есть')
    base = {}
    if copy_from:
        src = db.q1('SELECT * FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, copy_from))
        if not src:
            raise LookupError('Нет направления, из которого копировать')
        base = {k: src[k] for k in FIELDS if k not in ('id', 'drive_folder_id')}
    row = {**base, **(_clean(data) if data else {})}  # в базе значения уже в виде хранения
    row.setdefault('name', did)
    nxt = db.q1('SELECT coalesce(max(sort), 0) + 1 AS n FROM studio_directions WHERE workspace_id = %s', (ws,))
    row.setdefault('sort', nxt['n'] if nxt else 1)
    cols = ['workspace_id', 'id', 'updated_by'] + list(row)
    db.x(f"INSERT INTO studio_directions ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})", (ws, did, actor, *row.values()))
    db.audit(actor, 'direction_create', {'id': did, 'copy_from': copy_from}, ws)
    return get(did, ws)


def meta() -> dict:
    """Справочники для формы."""
    from . import meta, telegram  # подключены ли Facebook, Threads и Telegram — чтобы в форме не включить публикацию «в никуда»
    by = {}  # (04.12) подключения у каждого направления свои
    for did in meta.dir_ids():
        st = meta.status(did=did)
        by[did] = {'facebook': st['facebook']['connected'], 'threads': st['threads']['connected'], 'instagram': st['instagram']['connected'],
                   'telegram': telegram.status(did=did)['connected']}
    return {'kinds': KINDS, 'modes': MODES, 'privacy': PRIVACY, 'langs': LANGS, 'delivery': DELIVERY, 'stock': list(STOCK), 'formats': FORMATS,
            'connected': by.get(meta.MAIN_DIR, {}), 'connected_by': by}


# ---------- папка на Google Диске: видит ли её монтаж и что в ней лежит ----------
_FOLDER_CACHE: dict = {}
FOLDER_TTL = 60  # секунд: страница «Направления» не дёргает Google на каждое обновление


def folder_check(did: str, ws: str = config.WORKSPACE, fresh: bool = False) -> dict:
    """Спрашивает сервер монтажа (у него ключ Google, только чтение): видна ли папка направления, сколько в ней видео
    и сколько из них монтаж ещё не брал (нет в k_files). Видео в подпапках монтаж не видит — об этом тоже говорим."""
    import time
    import httpx
    d = get(did, ws)
    fid = d.get('drive_folder_id') or ''
    if not fid:
        return {'ok': False, 'reason': 'no_folder'}
    hit = _FOLDER_CACHE.get(fid)
    if hit and not fresh and time.time() - hit[0] < FOLDER_TTL:
        res = dict(hit[1])
    else:
        try:
            r = httpx.post(config.WORKER_URL + '/drive/check', json={'folder_id': fid}, headers={'X-Worker-Key': config.WORKER_KEY}, timeout=60)
        except httpx.HTTPError as e:
            return {'ok': False, 'reason': 'worker', 'error': 'сервер монтажа не ответил (' + e.__class__.__name__ + ')'}
        if r.status_code == 404:
            return {'ok': False, 'reason': 'old_worker', 'error': 'сервер монтажа ещё не обновился — проверка папки заработает в течение пары минут'}
        try:
            res = r.json()
        except ValueError:
            res = {}
        if r.status_code != 200:
            err = str(res.get('error') or r.status_code)
            return {'ok': False, 'reason': 'no_key' if 'нет ключа Google' in err else 'error', 'error': err[:300]}
        _FOLDER_CACHE[fid] = (time.time(), dict(res))  # в кэше — ответ как есть: ниже его дополняем
    if res.get('ok'):
        vids = [v for v in res.get('videos') or [] if int(v.get('size') or 0) >= 1_000_000]  # как К5: файлы меньше 1 МБ не берёт
        seen = set()
        if vids and db.table_exists('k_files'):
            seen = {r['drive_file_id'] for r in db.q('SELECT drive_file_id FROM k_files WHERE drive_file_id = ANY(%s)', ([v['id'] for v in vids],))}
        res['videos_n'] = len(vids)
        res['waiting'] = [{'name': v['name'], 'size_mb': round(int(v.get('size') or 0) / 1048576), 'created': v.get('created')}
                          for v in vids if v['id'] not in seen][:10]
        res['waiting_n'] = sum(1 for v in vids if v['id'] not in seen)
        res.pop('videos', None)
        # подпапка, которая сама папка другого направления, — не беда: у неё свой монтаж. Предупреждаем только про остальные
        ids = res.pop('folder_ids', None)
        if ids is not None:
            other = {r['drive_folder_id'] for r in db.q("SELECT drive_folder_id FROM studio_directions WHERE workspace_id = %s AND drive_folder_id <> ''", (ws,))}
            names = list(res.get('folders') or [])
            keep = [names[i] for i, fid in enumerate(ids) if fid not in other and i < len(names)]
            res['dir_folders_n'] = sum(1 for fid in ids if fid in other)
            res['folders'] = keep[:20]
            res['folders_n'] = sum(1 for fid in ids if fid not in other)
    res['enabled'] = d.get('enabled')
    return res
