"""Короткие новости — вертикальная часть Студии (18.12, задача 68; план docs/КОРОТКИЕ_НОВОСТИ/00_ПЛАН.md).

«Длинные новости» — горизонтальный выпуск 17–25 мин (направление news, процессы К3–К6). «Короткие новости» —
вертикальный выпуск «главное за день» 2:50 ± 5 с: своя запись, свой монтаж (сервер монтажа worker/vertical.py),
свои процессы КН1–КН4. Здесь — то, что видит Студия:

- вертикальные направления: те же studio_directions с format = 'vertical' (переключатели, версии, откат, копии —
  общие с длинными). К5 такие папки не смотрит (узел «Направления» К5: format <> 'vertical', 18.12);
- пресеты раскладок кадра (studio_layout_presets): JSON с версиями. Сохранить — новая версия, становится
  действующей; «Вернуть» — сделать действующей старую. Монтаж коротких (КН3) берёт действующую версию пресета
  направления (studio_directions.v_preset).

Пресет по умолчанию — shorts_preset_news916.json (тот же файл у сервера монтажа: worker/vertical_assets/; тест
studio/tests/shorts_check.py следит, чтобы они совпадали).
"""
import copy
import json
import os
import re
import time

from . import filecheck, config, db

PRESET_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'shorts_preset_news916.json')
LAYOUTS = ('host', 'close', 'split', 'window', 'voice', 'card')
ANCHORS = ('bottom', 'center', 'top')
FITS = ('width', 'cover_blur', 'width_blur', 'native', 'cover')
MONTHS_GEN = ('января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря')
PLATE_STYLES = ('dark', 'red', 'white')   # (19.12, v3) плашки сюжета: тёмная / красные ленты как у BBC / белая коробка; rotate — по дням
CARD_THEMES = ('dark', 'mix', 'red', 'white')
INTRO_VARIANTS = ('photo', 'brand')
INTRO_STYLES = ('overlay', 'stamp', 'cover')   # заставка: плашка дня поверх крючка / штамп дня 0,8 с / обложка 1 с, как у длинных (сервер монтажа vertical.INTRO_STYLES)
SAFE_BOTTOM_Y = 1920 - 672   # ниже — подписи и кнопки площадок

# шаги плана (раздел 5): что сделано — видно в Студии, раздел «Короткие новости». Меняется вместе с кодом шага.
STEPS = [
    (1, 'Каркас', 'Раздел Студии, направление «Главное за день», пресеты с версиями, папка на Диске, К5 не трогает вертикальные папки', 'done'),
    (2, 'Макеты на согласование', 'вид v3 по твоим скринам Shorts, Reels и Facebook согласован 19.12 (поля, субтитры внизу, плашки в цветах). Посмотреть на настоящем фото выпуска — вкладка «🎨 Вид». Осталось: первая вертикальная запись → скрин ролика на телефоне → подгонка субтитров и краёв', 'wait'),
    (3, 'Ядро монтажа', 'worker/vertical.py: компилятор пресетов, 6 шаблонов, переходы, эталонный ролик, тест кадров', 'done'),
    (4, 'Субтитры и оформление', 'ASS 9:16 с подсветкой слова, плашка сюжета, счётчик, логотип, «Источник: …»', 'done'),
    (5, 'Вставки 9:16 (КН2)', 'процесс КН2 готов: после сценария коротких и вставок длинных сервер готовит вставки заранее — файлы длинных, карточки 9:16 и карту-локатор сразу 9:16 (точка по центру, карточка места под ней, всё в безопасной зоне) → в бот: сколько готово, что не встало. Монтаж берёт готовое; без КН2 делает то же сам (карта — от длинных). Включено 19.12', 'done'),
    (6, 'Сценарий (КН1)', 'процесс КН1 готов и проверен на сценарии 18.12: Opus пишет 2:50 из сценария длинных (крючок, 5 сюжетов: факты + 2 тезиса мнения, концовка, шаблоны кадра) → суфлёр и бот. Включено 19.12', 'done'),
    (7, 'Монтаж (КН3)', 'процесс КН3 готов: папка Диска → расшифровка → паузы и дубли → вставки длинных по меткам и карточки 9:16 → монтажный план по правилам кадра → ролик → превью в бот. Включено 19.12 Монтажный стол коротких готов (вкладка «🎛 Монтажный стол»: шаблон любого плана, убрать вставку, плашки, слово в субтитрах → пересборка 2–4 мин)', 'done'),
    (8, 'Публикация (КН4)', 'процесс КН4 готов: кнопка «Опубликовать» у превью → YouTube Shorts (канал «Без сказок»), Facebook (страница новостей), Telegram (видео до 48 МБ в канал); Threads — никогда. Instagram Reels — после твоего дела 6. Хэштеги YouTube: тема сюжета в заголовке перед #Shorts, в описании — ссылка на длинный выпуск дня и до 8 хэштегов (#БезСказок, темы, #ГлавноеЗаДень), теги YouTube заполнены. Включено 19.12', 'done'),
    (9, 'Статистика и эксперименты', 'вкладка «Статистика»: просмотры по площадкам и на 7-й день, % досмотра YouTube и Facebook, подписки, переходы в длинный (YouTube «ссылки из шортсов»; /go/ — переключатель «Считать переходы»), ранние просмотры против нарезок из длинных, заготовки экспериментов (окно против сплита, 3:30 на Facebook). Цифры появятся с первыми опубликованными роликами', 'done'),
    (10, 'Инструкция и страховка', 'JSON процессов КН1–КН4 в n8n/, docs/КОРОТКИЕ_НОВОСТИ/ВОССТАНОВЛЕНИЕ.md, тесты в CI, пресеты — в копии базы. Заставка выбрана 19.12: первая секунда — обложка 9:16 с плашкой «● БЕЗ СКАЗОК» и датой (фото сюжета или фирменный фон — по дням); выключается переключателем «Заставка в начале»', 'done'),
]


class PresetError(ValueError):
    pass


def default_preset() -> dict:
    with open(PRESET_FILE, encoding='utf-8') as f:
        return json.load(f)


def _choice(d, key, allowed, where, errs):
    """Необязательный выбор из списка или «rotate» (по дням, со списком в <where>.rotate)."""
    v = d.get(key) if isinstance(d, dict) else None
    if v is None:
        return
    if v != 'rotate' and v not in allowed:
        errs.append(f'{where}.{key}: ' + ', '.join(allowed) + ' или rotate')
    rot = d.get('rotate')
    if rot is not None and not (isinstance(rot, list) and rot and all(x in allowed for x in rot)):
        errs.append(f'{where}.rotate: список из ' + ', '.join(allowed))


def _num(d, key, lo, hi, where, errs, required=True):
    v = d.get(key) if isinstance(d, dict) else None
    if v is None:
        if required:
            errs.append(f'{where}: нет «{key}»')
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        errs.append(f'{where}.{key}: нужно число')
        return None
    if not lo <= v <= hi:
        errs.append(f'{where}.{key}: от {lo} до {hi} (сейчас {v})')
    return v


def validate(p) -> list:
    """Ошибки пресета словами (пусто — годится). Проверяем то, без чего монтаж собрал бы кадр с лицом под субтитрами
    или вставкой под кнопками площадок: холст, шесть шаблонов, безопасные зоны, правила."""
    errs = []
    if not isinstance(p, dict):
        return ['пресет — объект JSON {…}']
    if p.get('canvas') != [1080, 1920]:
        errs.append('canvas: только [1080, 1920]')
    if p.get('fps') not in (25, 30, 60):
        errs.append('fps: 25, 30 или 60')
    safe = p.get('safe') or {}
    top = _num(safe, 'top', 0, 600, 'safe', errs) or 288
    bottom = _num(safe, 'bottom', 0, 900, 'safe', errs) or 672
    low = 1920 - bottom
    subs = p.get('subs') or {}
    _num(subs, 'line_px', 56, 110, 'subs', errs)
    _num(subs, 'max_lines', 1, 3, 'subs', errs)
    _num(subs, 'max_chars', 12, 36, 'subs', errs)
    _num(subs, 'max_cue_s', 1.0, 6.0, 'subs', errs)
    lays = p.get('layouts')
    if not isinstance(lays, dict):
        errs.append('layouts: нужен объект с шестью шаблонами')
        lays = {}
    for k in LAYOUTS:
        lay = lays.get(k)
        if not isinstance(lay, dict):
            errs.append(f'layouts.{k}: нет шаблона')
            continue
        w = f'layouts.{k}'
        s = lay.get('subs') or {}
        if s.get('anchor') not in ANCHORS:
            errs.append(f'{w}.subs.anchor: {", ".join(ANCHORS)}')
        y = _num(s, 'y', top, low, w + '.subs', errs)
        _num(s, 'x', 300, 780, w + '.subs', errs, required=False)   # центр субтитров по ширине (v2: 505 — левее кнопок)
        if y is not None and s.get('anchor') == 'bottom' and y > low:
            errs.append(f'{w}.subs.y: субтитры ниже {low} закроют подписи площадок')
        if k in ('host', 'close'):
            _num(lay, 'zoom', 1.0, 2.0, w, errs)
            _num(lay, 'eye_y', top, low, w, errs)
        ins = lay.get('insert')
        if k in ('split', 'window', 'voice', 'card'):
            if not isinstance(ins, dict) or ins.get('fit') not in FITS:
                errs.append(f'{w}.insert.fit: {", ".join(FITS)}')
        if k == 'split' and isinstance(ins, dict):
            iy = _num(ins, 'y', top - 20, 1200, w + '.insert', errs)
            ih = _num(ins, 'h', 300, 1000, w + '.insert', errs)
            if iy is not None and ih is not None and iy + ih > low:
                errs.append(f'{w}.insert: вставка заходит ниже {low}')
            fy = (lay.get('host') or {}).get('face_y')
            if not (isinstance(fy, list) and len(fy) == 2 and all(isinstance(v, (int, float)) for v in fy) and top <= fy[0] < fy[1] <= low):
                errs.append(f'{w}.host.face_y: [верх лица, низ лица] между {top} и {low}')
        win = lay.get('window')
        if win:
            _num(win, 'd', 240, 520, w + '.window', errs)
            _num(win, 'x', 0, 1080 - 240, w + '.window', errs)
            wy = _num(win, 'y', top, low - 240, w + '.window', errs)
            if wy is not None and wy < top:
                errs.append(f'{w}.window.y: окно выше линии {top} закроет интерфейс')
        if k == 'voice':
            _num(lay, 'max_s', 3, 15, w, errs)
    it = p.get('intro')   # (19.12) заставка: стиль и текст (необязательно — нет, значит как у сервера монтажа)
    if it is not None:
        if not isinstance(it, dict) or it.get('style') not in INTRO_STYLES:
            errs.append('intro.style: ' + ', '.join(INTRO_STYLES))
        elif not (0 < len(str(it.get('title') or '')) <= 40):
            errs.append('intro.title: от 1 до 40 знаков')
        else:
            _num(it, 'overlay_s', 1.0, 4.0, 'intro', errs, required=False)
            _num(it, 'stamp_s', 0.4, 1.5, 'intro', errs, required=False)
            _num(it, 'cover_s', 0.5, 2.0, 'intro', errs, required=False)
            _choice(it, 'variant', INTRO_VARIANTS, 'intro', errs)
            if it.get('badge') not in (None, 'band', 'pill'):
                errs.append('intro.badge: band или pill')
    _num(safe, 'side', 0, 150, 'safe', errs, required=False)   # (19.12, v3) поле с боков: телефоны 19,5:9 режут по ~54 px
    _choice(p.get('plates') or {}, 'style', PLATE_STYLES, 'plates', errs)
    _choice(p.get('cards') or {}, 'theme', CARD_THEMES, 'cards', errs)
    r = p.get('rules') or {}
    _num(r, 'min_shot_s', 0.8, 6, 'rules', errs)
    _num(r, 'max_shot_s', 2, 12, 'rules', errs)
    _num(r, 'max_same_s', 3, 15, 'rules', errs)
    _num(r, 'max_foreign_video_s', 3, 15, 'rules', errs)
    _num(r, 'min_host_share', 0, 1, 'rules', errs)
    _num(r, 'foreign_db', -40, -6, 'rules', errs)
    _num(r, 'lufs', -24, -9, 'rules', errs)
    _num(r, 'target_s', 15, 600, 'rules', errs)
    _num(r, 'tolerance_s', 0, 60, 'rules', errs)
    _num(r, 'max_total_s', 30, 600, 'rules', errs, required=False)   # 19.12: предел длины ролика с заставкой (Shorts — до 3:00)
    if not errs and r.get('min_shot_s', 0) > r.get('max_shot_s', 99):
        errs.append('rules: min_shot_s больше max_shot_s')
    return errs


# ---------- пресеты: версии ----------

SHORT_DAY_FOLDER = '1pZuibWWIZow-UfDuDVSv1uO_iB7PoSQw'   # «📱 Короткие новости — записи» в «🎬 Конвейер» (создал Claude 18.12)
SHORT_DAY_STYLE_1812 = ('Главное за день за 2:50. Крючок — самая сильная новость. 4–5 сюжетов по 28–35 секунд: факты 15–20 с (цифры, кто, где, когда) '
                        'и мнение 8–12 с своими словами. Ничего не выдумывать. Короткие фразы, разговорный русский. Концовка: полный разбор — в длинном выпуске.')
# (19.12, Алекс: «вертикальный формат с провокацией, подъебать себя, высказывание своего мнения») — тезисы мнения с характером;
# статистика — эксперимент KN-PR в журнале (комментарии и реакции на 1000 просмотров против длинных)
SHORT_DAY_STYLE = ('Главное за день за 2:50. Крючок — самая сильная новость. 4–5 сюжетов по 28–35 секунд: факты 15–20 с (цифры, кто, где, когда) '
                   'и мнение 8–12 с своими словами. Мнение — с характером: один тезис острый и спорный — провокация или прямой вопрос зрителю, '
                   'чтобы хотелось ответить в комментариях; второй можно с самоиронией — подколоть себя или «нас». Факты не трогаем, без оскорблений '
                   'людей по национальности и без мата. Ничего не выдумывать. Короткие фразы, разговорный русский. Концовка: полный разбор — в длинном выпуске.')


def ensure(ws: str = config.WORKSPACE) -> None:
    """При старте Студии, один раз: направление «Короткие новости — главное за день» (вертикаль, процессы КН1–КН4 выключены;
    удалишь — не вернётся: отметка mig:short_day_1812) и пресет по умолчанию v1, если пресетов ещё нет.
    Не в миграции: восстановление копии на новом сервере не должно встречать «лишних» строк."""
    if db.table_exists('studio_directions') and not db.get_setting('mig:short_day_1812', None, ws):
        db.x("""INSERT INTO studio_directions (workspace_id, id, sort, enabled, name, mode, sources_on, inserts, ai_images, language, minutes,
                  words_per_min, shorts, drive_folder_id, brand_color, accent_color, style_prompt, publish_youtube, publish_telegram, publish_tiktok,
                  youtube_privacy, cut_pauses, pause_cut_ms, pause_keep_ms, cut_retakes, delivery, host_on_camera, format, v_seconds, v_preset,
                  hashtags, updated_by)
                VALUES (%s, 'short_day', 10, 'TRUE', 'Короткие новости — главное за день', 'sources', 'FALSE',
                  'source_media,card,quote,number,map,screenshot', 'FALSE', 'ru', 3, 150, 0, %s, '#111111', '#E53935', %s,
                  'FALSE', 'FALSE', 'FALSE', 'private', 'TRUE', 600, 120, 'TRUE', 'opinion', 'TRUE', 'vertical', 170, 'news916',
                  '#БезСказок #новости', 'claude') ON CONFLICT DO NOTHING""", (ws, SHORT_DAY_FOLDER, SHORT_DAY_STYLE))
        db.set_setting('mig:short_day_1812', True, ws)
    if db.table_exists('studio_directions') and not db.get_setting('mig:short_day_style_1912', None, ws):
        # стиль коротких: мнение с провокацией и самоиронией — только если стиль не правлен руками (равен первому)
        db.x("UPDATE studio_directions SET style_prompt = %s, updated_at = now(), updated_by = 'claude' WHERE workspace_id = %s AND id = 'short_day' "
             'AND style_prompt = %s', (SHORT_DAY_STYLE, ws, SHORT_DAY_STYLE_1812))
        db.set_setting('mig:short_day_style_1912', True, ws)
    if db.table_exists('studio_directions') and not db.get_setting('mig:short_day_stats_1912', None, ws):
        # (19.12, шаг 9) статистика коротких: просмотры первых суток (К8-Б — сравнение с нарезками) и YouTube подробно (К8-Р — удержание,
        # трафик). Только сбор чисел; пока коротких на YouTube нет — ничего не происходит. Один раз: выключишь — не включится снова
        db.x("UPDATE studio_directions SET fx_early_stats = 'TRUE', fx_yt_deep = 'TRUE', updated_at = now(), updated_by = 'claude' "
             "WHERE workspace_id = %s AND id = 'short_day'", (ws,))
        db.set_setting('mig:short_day_stats_1912', True, ws)
    if db.table_exists('studio_directions') and not db.get_setting('mig:short_day_on_1912', None, ws):
        # (19.12, Алекс: «включай КН1, 2, 3, 4») — процессы коротких и публикация: YouTube (загрузка API остаётся закрытой, открываешь
        # руками, как длинные), Facebook и Telegram — по кнопке «Опубликовать»; статистика как у длинных: комментарии и тон, удержание
        # подробно, месячная статистика и эксперименты. Один раз: выключишь в Студии — не включится снова
        db.x("UPDATE studio_directions SET fx_v_script = 'TRUE', fx_v_inserts = 'TRUE', fx_v_montage = 'TRUE', fx_v_publish = 'TRUE', "
             "publish_youtube = 'TRUE', publish_facebook = 'TRUE', publish_telegram = 'TRUE', publish_threads = 'FALSE', "
             "fx_comments = 'TRUE', fx_retention_plus = 'TRUE', fx_month_stats = 'TRUE', updated_at = now(), updated_by = 'claude' "
             "WHERE workspace_id = %s AND id = 'short_day'", (ws,))
        db.set_setting('mig:short_day_on_1912', True, ws)
    if db.table_exists('studio_directions') and not db.get_setting('mig:short_day_cuts_2212', None, ws):
        # (22.12, задача 72, репетиция) дубли коротких — по сценарию, как у длинных: прежнее правило на записях 15–21.12 выбрасывало живой
        # текст. Один раз: выключишь в Студии — не включится снова
        db.x("UPDATE studio_directions SET fx_script_align = 'TRUE', updated_at = now(), updated_by = 'claude' WHERE workspace_id = %s AND id = 'short_day'", (ws,))
        db.set_setting('mig:short_day_cuts_2212', True, ws)
    if db.table_exists('studio_directions') and not db.get_setting('mig:short_day_tags_1912', None, ws):
        # (19.12, Алекс: «мало хэштегов на шортсах») + #ГлавноеЗаДень — рубрика коротких; КН4 ставит его после тем сюжетов.
        # Только если хэштеги не правлены руками (равны первым). Один раз
        db.x("UPDATE studio_directions SET hashtags = '#БезСказок #ГлавноеЗаДень #новости', updated_at = now(), updated_by = 'claude' "
             "WHERE workspace_id = %s AND id = 'short_day' AND hashtags = '#БезСказок #новости'", (ws,))
        db.set_setting('mig:short_day_tags_1912', True, ws)
    if db.table_exists('studio_directions') and not db.get_setting('mig:short_day_speech_2912', None, ws):
        # (29.12, Алекс: «вести статистику по словам-паразитам… не забывай статистику коротких») разбор речи коротких считает Студия
        # (speech.shorts_collect). Один раз: выключишь — не включится снова
        db.x("UPDATE studio_directions SET fx_speech_report = 'TRUE', updated_at = now(), updated_by = 'claude' WHERE workspace_id = %s AND id = 'short_day'", (ws,))
        db.set_setting('mig:short_day_speech_2912', True, ws)
    if not db.table_exists('studio_layout_presets'):
        return
    p = default_preset()
    if not db.q1('SELECT 1 AS x FROM studio_layout_presets WHERE workspace_id = %s AND name = %s', (ws, p['name'])):
        db.x('INSERT INTO studio_layout_presets (workspace_id, name, version, data, active, note, created_by) '
             'VALUES (%s, %s, 1, %s, TRUE, %s, %s) ON CONFLICT DO NOTHING',
             (ws, p['name'], json.dumps(p, ensure_ascii=False), 'первая версия: 6 шаблонов по плану 18.12', 'claude'))
        db.set_setting('mig:preset_v2_1912', True, ws)   # новая база сразу с этим файлом — переносить нечего
        db.set_setting('mig:preset_v3_1912', True, ws)
    if not db.get_setting('mig:preset_v2_1912', None, ws):
        # (19.12, Алекс: «субтитры с самого низу — сейчас на груди», «заставка как обложки длинных») — действующий пресет первой версии
        # (не правленый руками) → новая версия из файла: субтитры внизу (низ 1500, левее кнопок), заставка-обложка. Вернуть — «Вернуть v1»
        cur = db.q1('SELECT data FROM studio_layout_presets WHERE workspace_id = %s AND name = %s AND active', (ws, p['name']))
        cd = (cur or {}).get('data') or {}
        if (cd.get('safe') or {}).get('bottom') == 672 and (((cd.get('layouts') or {}).get('host') or {}).get('subs') or {}).get('y') == 1236:
            try:
                save(p['name'], p, 'v2: субтитры внизу (низ 1500, левее кнопок), заставка — обложка как у длинных (Алекс 19.12)', 'claude', ws)
            except PresetError:
                pass
        db.x("UPDATE studio_directions SET fx_v_intro = 'TRUE', updated_at = now(), updated_by = 'claude' WHERE workspace_id = %s AND id = 'short_day'", (ws,))
        db.set_setting('mig:preset_v2_1912', True, ws)
    if not db.get_setting('mig:preset_v3_1912', None, ws):
        # (19.12, скрины Алекса Shorts / Reels / Facebook) — действующий пресет v2 из файла (не правленый руками) → v3: субтитры ниже
        # (1590 — выше подписи Instagram), поля 70 px с боков, плашки и карточки в цветах (по дням для теста), заставка v2 с пилюлей
        # «● БЕЗ СКАЗОК» и датой. Вернуть — «Вернуть v2» в «Короткие новости → Обзор → пресет»
        cur = db.q1('SELECT data FROM studio_layout_presets WHERE workspace_id = %s AND name = %s AND active', (ws, p['name']))
        cd = (cur or {}).get('data') or {}
        if (cd.get('safe') or {}).get('bottom') == 400 and (((cd.get('layouts') or {}).get('host') or {}).get('subs') or {}).get('y') == 1500 \
                and 'side' not in (cd.get('safe') or {}):
            try:
                save(p['name'], p, 'v3: зоны Shorts, Reels и Facebook по скринам (субтитры 1590, поля 70), плашки red/white/dark и карточки mix, '
                     'заставка v2: «● БЕЗ СКАЗОК» с датой, фото или фирменный фон по дням (Алекс 19.12)', 'claude', ws)
            except PresetError:
                pass
        db.set_setting('mig:preset_v3_1912', True, ws)


def _ver(r: dict) -> dict:
    return {'name': r['name'], 'version': r['version'], 'active': bool(r['active']), 'note': r.get('note') or '',
            'created_at': r['created_at'].isoformat() if r.get('created_at') else None, 'created_by': r.get('created_by'),
            'title': (r.get('data') or {}).get('title') or r['name']}


def presets(ws: str = config.WORKSPACE) -> list:
    rows = db.q('SELECT name, version, active, note, created_at, created_by, data FROM studio_layout_presets '
                'WHERE workspace_id = %s ORDER BY name, version DESC', (ws,))
    out = {}
    for r in rows:
        x = out.setdefault(r['name'], {'name': r['name'], 'title': (r.get('data') or {}).get('title') or r['name'], 'active': None, 'versions': []})
        x['versions'].append(_ver(r))
        if r['active']:
            x['active'] = r['version']
            x['title'] = (r.get('data') or {}).get('title') or r['name']
    return list(out.values())


def preset(name: str, version: int | None = None, ws: str = config.WORKSPACE) -> dict:
    if version:
        r = db.q1('SELECT * FROM studio_layout_presets WHERE workspace_id = %s AND name = %s AND version = %s', (ws, name, int(version)))
    else:
        r = db.q1('SELECT * FROM studio_layout_presets WHERE workspace_id = %s AND name = %s AND active', (ws, name))
    if not r:
        raise LookupError('Нет такого пресета')
    return {**_ver(r), 'data': r['data']}


def save(name: str, data, note: str = '', actor: str = 'owner', ws: str = config.WORKSPACE) -> dict:
    """Новая версия пресета — сразу действующая. Старые версии остаются: «Вернуть» делает действующей любую."""
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError as e:
            raise PresetError(f'Это не JSON: {e}')
    errs = validate(data)
    if errs:
        raise PresetError('Пресет не сохранён: ' + '; '.join(errs[:6]) + (f' (и ещё {len(errs) - 6})' if len(errs) > 6 else ''))
    data = copy.deepcopy(data)
    data['name'] = name
    cur = db.q1('SELECT version, data FROM studio_layout_presets WHERE workspace_id = %s AND name = %s AND active', (ws, name))
    if cur and cur['data'] == data:
        return {**preset(name, ws=ws), 'same': True}
    n = db.q1('SELECT coalesce(max(version), 0) + 1 AS n FROM studio_layout_presets WHERE workspace_id = %s AND name = %s', (ws, name))['n']
    db.x('UPDATE studio_layout_presets SET active = FALSE WHERE workspace_id = %s AND name = %s AND active', (ws, name))
    db.x('INSERT INTO studio_layout_presets (workspace_id, name, version, data, active, note, created_by) VALUES (%s, %s, %s, %s, TRUE, %s, %s)',
         (ws, name, n, json.dumps(data, ensure_ascii=False), str(note or '')[:300], actor))
    db.audit(actor, 'layout_preset_save', {'name': name, 'version': n, 'note': str(note or '')[:120]}, ws)
    return preset(name, ws=ws)


def activate(name: str, version: int, actor: str = 'owner', ws: str = config.WORKSPACE) -> dict:
    """«Вернуть»: действующей становится выбранная версия (ничего не удаляется)."""
    if not db.q1('SELECT 1 AS x FROM studio_layout_presets WHERE workspace_id = %s AND name = %s AND version = %s', (ws, name, int(version))):
        raise LookupError('Нет такой версии пресета')
    # две команды: уникальный индекс «одна действующая» проверяется по каждой строке, одной командой поменять нельзя
    db.x('UPDATE studio_layout_presets SET active = FALSE WHERE workspace_id = %s AND name = %s AND active AND version <> %s', (ws, name, int(version)))
    db.x('UPDATE studio_layout_presets SET active = TRUE WHERE workspace_id = %s AND name = %s AND version = %s', (ws, name, int(version)))
    db.audit(actor, 'layout_preset_activate', {'name': name, 'version': int(version)}, ws)
    return preset(name, ws=ws)


# ---------- раздел Студии ----------

def overview(ws: str = config.WORKSPACE) -> dict:
    from . import directions, quickshort, stats
    dirs = [d for d in directions.list_(ws) if (d.get('format') or 'horizontal') == 'vertical']
    eps = []
    if dirs and db.table_exists('k_episodes'):
        eps = [{'id': r['id'], 'direction_id': r['direction_id'], 'mode': r['mode'], 'status': r['status'], 'title': r.get('title') or '',
                'created_at': r['created_at'].isoformat() if r.get('created_at') else None, 'preview_url': r.get('preview_url'),
                'youtube_id': r.get('youtube_id'), 'v': r.get('v') or {}, 'social': r.get('social') or {}, 'kn2': r.get('kn2') or None,
                'rehearsal': bool(r.get('reh')), 'quick': bool(r.get('quick')), 'stop': [str(q) for q in r.get('stop') or []]}
               for r in db.q("SELECT id, direction_id, mode, status, created_at, preview_url, youtube_id, coalesce(script->>'title', '') AS title, "
                             "meta->'v_result' AS v, meta->'file_check'->'stop' AS stop, meta->'social' AS social, script->'v'->'kn2' AS kn2, script->'v'->'rehearsal' AS reh, meta->'quick' AS quick "
                             'FROM k_episodes WHERE direction_id = ANY(%s) ORDER BY created_at DESC LIMIT 20', ([d['id'] for d in dirs],))]
    nums = stats._nums(ws) if eps else {}     # (25.12) просмотры и досмотр — прямо в списке «Прошлые»
    for e in eps:
        n = nums.get(e['id']) or {}
        vs = [n[p]['views'] for p in SHORT_PLATS if isinstance((n.get(p) or {}).get('views'), int)]
        e['views'], e['pct'] = sum(vs) if vs else None, ((n.get('youtube') or {}).get('extra') or {}).get('avg_pct')
    return {'directions': dirs, 'presets': presets(ws), 'episodes': eps, 'quick': quickshort.view(ws),
            'steps': [{'n': n, 'title': t, 'what': w, 'status': s} for n, t, w, s in STEPS],
            'layouts': {k: (default_preset()['layouts'][k].get('title'), default_preset()['layouts'][k].get('when')) for k in LAYOUTS}}


# ---------- публикация коротких (шаг 8, КН4) ----------
# Кнопка «Опубликовать» в разделе «Короткие новости» ставит выпуск в очередь (status v_publish); КН4 (n8n) берёт его, грузит на YouTube
# (Shorts — вертикально и до 3 минут, тот же канал, что у длинных), делает версию для Telegram (до 48 МБ) на сервере монтажа и зовёт
# /internal/shorts/publish — Facebook (загрузка видео страницы) и Telegram (видео в канал). Threads — никогда (решение Алекса 18.12).
# Подключения — у вертикального направления свои, а если своих нет — его «старшего» горизонтального (короткие новости → news).
PARENT = 'news'
TG_MAX = 50 * 1024 * 1024
OK_TO_PUBLISH = ('preview_ready', 'partial')


def _vertical_ep(eid: str, ws: str) -> tuple:
    ep = db.q1('SELECT id, direction_id, status, script, meta, youtube_id FROM k_episodes WHERE id = %s', (eid,))
    if not ep:
        raise LookupError('Нет такого выпуска')
    d = db.q1('SELECT * FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, ep['direction_id'])) or {}
    if (d.get('format') or 'horizontal') != 'vertical':
        raise ValueError('Это не выпуск коротких новостей')
    return ep, d


def pub_dir(did: str, kind: str, ws: str = config.WORKSPACE) -> str:
    """Чьи подключения брать: своё у вертикального направления — его, нет — старшего горизонтального (news)."""
    from . import meta, telegram
    try:
        own = meta.conn(kind, did, ws) if kind in ('facebook', 'threads', 'instagram') else telegram._conn(ws, did)
    except Exception:  # noqa — неизвестное направление и т. п.
        own = {}
    return did if own else PARENT


# ---------- тексты под площадки (22.12, задача 69) ----------
# КН1 пишет их тем же вызовом, что и сценарий: script.pub = {youtube: {title, description}, facebook: {text}, telegram: {text}, pin,
# question, topics (заголовки сюжетов), tags}. Студия показывает их («📋 Тексты» у выпуска), даёт поправить и публикует ровно сохранённое.
# Правила — исследование 22.12: ссылки в описании Shorts не нажимаются (справка YouTube) — длинный выпуск ведёт «Видео по теме»;
# Facebook — без ссылок, без капса, до 5 хэштегов (Meta, «Combating unoriginal content»). У старых сценариев pub нет — собираем по-старому.
PUB_LIM = {'yt_title': 100, 'yt_desc': 4500, 'fb': 2000, 'tg': 800, 'pin': 500}
MAX_TAGS = 5
_URL = re.compile(r'https?://\S+', re.I)
_TAG = re.compile(r'#[^\s#]+')


def _tags(script: dict, d: dict) -> list:
    """До 5 хэштегов: канал первым, темы ролика, потом общие направления; без повторов."""
    own = [t for t in str(d.get('hashtags') or '').split() if t.startswith('#')]
    pub = script.get('pub') if isinstance(script.get('pub'), dict) else {}
    mine = pub.get('tags') or ['#' + str(x).lstrip('#').replace(' ', '') for x in (script.get('tags') or [])]
    out, seen = [], set()
    for t in own[:1] + [str(x) for x in mine] + own[1:]:
        if len(t) > 1 and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return out[:MAX_TAGS]


def _story_times(ep: dict, ws: str) -> dict:
    """{заголовок сюжета: секунда начала в готовом ролике} — из плана монтажа (со сдвигом на заставку); плана нет — пусто."""
    m = ep.get('meta') or {}
    if not isinstance(m.get('v_result'), dict):
        return {}
    plan, _auto = _plan_now(ep['id'], ws)
    it = (m.get('v_result') or {}).get('intro') or {}
    shift = float(it.get('seconds') or 0) if it.get('style') in ('stamp', 'cover') and not it.get('skipped') and not it.get('error') else 0.0
    out = {}
    for x in (plan or {}).get('stories') or []:
        t = str(x.get('title') or '').strip()
        if t and t not in out:
            out[t] = float(x.get('t0') or 0) + shift
    return out


def _timed(text: str, times: dict) -> str:
    """Строки списка «— Крымский мост: …» → «0:38 Крымский мост: …», если монтаж знает, где сюжет начинается.
    Время ставим всем строкам или ни одной: половина списка со временем выглядит ошибкой."""
    lines = str(text or '').split('\n')
    rows = [i for i, x in enumerate(lines) if x.startswith('— ')]
    if not rows or any(lines[i][2:].strip() not in times for i in rows):
        return text
    for i in rows:
        t = int(times[lines[i][2:].strip()])
        lines[i] = f'{t // 60}:{t % 60:02d} ' + lines[i][2:].strip()
    return '\n'.join(lines)


def _untimed(text: str, topics) -> str:
    """Обратно: «0:38 Крымский мост: …» → «— Крымский мост: …» (храним без времени: после пересборки оно другое)."""
    known = {str(t).strip() for t in topics or []}
    out = []
    for ln in str(text or '').split('\n'):
        m = re.match(r'^\d{1,2}:\d{2} (.+)$', ln)
        out.append('— ' + m.group(1).strip() if m and m.group(1).strip() in known else ln)
    return '\n'.join(out)


def pub_texts(ep: dict, d: dict, ws: str = config.WORKSPACE, timed: bool = True) -> dict:
    """Готовые тексты короткого. by: kn1 — написал КН1 (или поправлены в Студии), old — сценарий до 22.12, собраны по-старому."""
    s = ep.get('script') if isinstance(ep.get('script'), dict) else {}
    pub = s.get('pub') if isinstance(s.get('pub'), dict) else {}
    tags = _tags(s, d)
    title = str((pub.get('youtube') or {}).get('title') or s.get('yt_title') or s.get('title') or '').strip()
    if pub.get('youtube'):
        yt = str(pub['youtube'].get('description') or '').strip()
        fb = str((pub.get('facebook') or {}).get('text') or '').strip()
        tg = str((pub.get('telegram') or {}).get('text') or '').strip()
        by = 'kn1'
    else:
        body = '\n'.join(x for x in (_TAG.sub('', ln).strip() for ln in str(s.get('yt_description') or '').split('\n')) if x and 'ссылк' not in x.lower())
        yt = '\n\n'.join(x for x in (body, 'Полный разбор — в длинном выпуске на канале.', ' '.join(tags)) if x)
        fb = '\n\n'.join(x for x in (body, ' '.join(tags)) if x)
        tg, by = body, 'old'
    if timed:
        times = _story_times(ep, ws)
        yt, tg = _timed(yt, times), _timed(tg, times)
    return {'id': ep['id'], 'by': by, 'youtube': {'title': title[:PUB_LIM['yt_title']], 'description': yt[:PUB_LIM['yt_desc']]},
            'facebook': {'text': fb[:PUB_LIM['fb']]}, 'telegram': {'text': tg[:PUB_LIM['tg']]}, 'tags': tags,
            'question': str(pub.get('question') or ''), 'pin': str(pub.get('pin') or '')[:PUB_LIM['pin']]}


def texts_view(eid: str, ws: str = config.WORKSPACE) -> dict:
    ep, d = _vertical_ep(eid, ws)
    out = pub_texts(ep, d, ws)
    if not out['youtube']['title'] and not out['youtube']['description']:
        raise ValueError('Текстов нет: у этой записи нет сценария коротких')
    out.update(status=ep['status'], can_edit=ep['status'] not in ('v_publish', 'publishing', 'published'), limits=PUB_LIM)
    return out


def texts_save(eid: str, body: dict, actor: str = 'owner', ws: str = config.WORKSPACE) -> dict:
    """Правка текстов в Студии: сохраняем в script.pub этого выпуска. Публикуется ровно сохранённое; что выбивается из правил площадок —
    подсказкой (warn), без запрета."""
    ep, d = _vertical_ep(eid, ws)
    if ep['status'] in ('v_publish', 'publishing', 'published'):
        raise ValueError('Ролик уже ушёл на публикацию — тексты поменяй на самих площадках')
    cur = pub_texts(ep, d, ws)
    get = lambda a, b, old, lim: str(((body.get(a) or {}) if isinstance(body.get(a), dict) else {}).get(b, old) or '').strip()[:lim]  # noqa: E731
    title = get('youtube', 'title', cur['youtube']['title'], PUB_LIM['yt_title'])
    if not title:
        raise ValueError('Заголовок YouTube пустой')
    s = ep.get('script') if isinstance(ep.get('script'), dict) else {}
    pub = dict(s.get('pub') if isinstance(s.get('pub'), dict) else {})
    topics = list(pub.get('topics') or []) + list(_story_times(ep, ws))
    yt = _untimed(get('youtube', 'description', cur['youtube']['description'], PUB_LIM['yt_desc']), topics)
    fb = get('facebook', 'text', cur['facebook']['text'], PUB_LIM['fb'])
    tg = _untimed(get('telegram', 'text', cur['telegram']['text'], PUB_LIM['tg']), topics)
    pub.update(v=1, youtube={'title': title, 'description': yt}, facebook={'text': fb}, telegram={'text': tg}, tags=cur['tags'],
               pin=str(body.get('pin', cur['pin']) or '').strip()[:PUB_LIM['pin']], question=cur['question'], edited_by=actor)
    db.x("UPDATE k_episodes SET script = COALESCE(script, '{}'::jsonb) || jsonb_build_object('pub', %s::jsonb, 'yt_title', %s::text, 'yt_description', %s::text), "
         'updated_at = now() WHERE id = %s', (json.dumps(pub, ensure_ascii=False), title, yt, eid))
    db.audit(actor, 'shorts_texts', {'id': eid}, ws)
    warn = []
    if _URL.search(yt):
        warn.append('YouTube: ссылка в описании Shorts не нажимается — длинный выпуск ставь в «Видео по теме»')
    if _URL.search(fb):
        warn.append('Facebook: подписи без ссылок набирают больше (совет Meta)')
    if len(_TAG.findall(fb)) > MAX_TAGS:
        warn.append(f'Facebook: хэштегов больше {MAX_TAGS} — Meta советует не больше')
    return dict(texts_view(eid, ws), warn=warn)


# ---------- репетиция (22.12, задача 72, Главный план Л1) ----------
# Весь путь коротких на настоящих процессах без новой записи: из длинной записи сервер монтажа выбирает крючок, 5 сюжетов и концовку, вырезает эти
# куски с Диска в вертикальный файл «как с iPhone» и показывает его КН3 в папке коротких. КН2 готовит вставки, КН3 расшифровывает и собирает,
# превью приходит в бот. Публикации нет: request_publish репетицию не берёт. КН3 отдаёт сценарий репетиции только её файлу (номер — в имени).
REH = 'shorts:rehearsal'


def is_rehearsal(script) -> bool:
    if isinstance(script, str):
        try:
            script = json.loads(script or '{}')
        except ValueError:
            return False
    return bool(((script or {}).get('v') or {}).get('rehearsal'))


TRY = ('fx_scenes', 'fx_smart_sound')      # что репетиция умеет показать, не включая у направления (worker/vertical.NEW_FX)


def rehearse(eid: str, ws: str = config.WORKSPACE, actor: str = 'claude', with_: str = '') -> dict:
    """Начать репетицию из длинной записи eid (смонтированной не больше 7 дней назад). Идёт монтаж — отказ: сервер один.
    with_ — переключатели через запятую, которые включить только в этой репетиции (TRY): у направления они остаются как есть."""
    extra = [x.strip() for x in str(with_ or '').split(',') if x.strip()]
    if set(extra) - set(TRY):
        raise ValueError('Репетиция умеет попробовать только: ' + ', '.join(TRY))
    L = db.q1('SELECT id, direction_id, drive_file_id, script, meta FROM k_episodes WHERE id = %s', (eid,)) or {}
    if not L.get('drive_file_id'):
        raise ValueError('Нужна длинная запись с Диска: номер выпуска-монтажа')
    d = db.q1("SELECT * FROM studio_directions WHERE workspace_id = %s AND format = 'vertical' AND enabled = 'TRUE' AND fx_v_montage = 'TRUE' "
              "AND coalesce(drive_folder_id, '') <> '' ORDER BY sort, id LIMIT 1", (ws,))
    if not d:
        raise ValueError('Нет включённых коротких с «Монтаж из папки (КН3)»')
    if (db.q1("SELECT count(*) AS n FROM k_episodes WHERE status IN ('recording', 'rendering') AND updated_at > now() - interval '2 hours'") or {}).get('n'):
        raise ValueError('Идёт монтаж — репетиция подождёт')
    sc, meta = L.get('script') or {}, L.get('meta') or {}
    sc = json.loads(sc or '{}') if isinstance(sc, str) else sc
    meta = json.loads(meta or '{}') if isinstance(meta, str) else meta
    from . import montage
    r = montage._worker('POST', '/vertical/rehearse_plan', timeout=120,
                        json={'episode_id': eid, 'script': sc, 'long_id': meta.get('script_id') or eid, 'seconds': d.get('v_seconds') or 170})
    if extra:
        r['script']['v'] = dict(r['script'].get('v') or {}, **{'try': extra})
    rid = 'short-' + time.strftime('%Y%m%d-%H%M', time.gmtime(time.time())) + '-reh'
    db.x("INSERT INTO k_episodes (id, direction_id, mode, status, script, meta, updated_at) VALUES (%s, %s, 'sources', 'script_ready', %s::jsonb, %s::jsonb, now()) "
         'ON CONFLICT (id) DO NOTHING', (rid, d['id'], json.dumps(r['script'], ensure_ascii=False),
                                         json.dumps({'rehearsal': True, 'rehearsal_of': eid})))
    job = montage._worker('POST', '/vertical/rehearse', json={'id': rid, 'file_id': L['drive_file_id'], 'pieces': r['pieces'], 'folder_id': d['drive_folder_id']})
    st = {'id': rid, 'from': eid, 'job': job.get('job_id'), 'at': time.time(), 'raw_s': r.get('raw_s'), 'total_s': r.get('total_s'), 'pieces': len(r['pieces'])}
    db.set_setting(REH, st, ws)
    db.audit(actor, 'shorts_rehearse', {'id': rid, 'from': eid}, ws)
    return dict(st, stories=r.get('stories'), note='дальше само: запись 4K — минуты, потом КН3 увидит её в папке коротких; ход — rehearse_status')


def rehearse_status(ws: str = config.WORKSPACE) -> dict:
    st = db.get_setting(REH, None, ws)
    if not st:
        return {'status': 'none'}
    try:
        from . import montage
        j = montage._worker('GET', '/jobs/' + str(st.get('job') or ''), timeout=30)
    except Exception as e:  # noqa — задача уже забыта сервером
        j = {'status': 'unknown', 'error': str(e)[:200]}
    sc = db.q1("SELECT status, script->'v'->'kn2' AS kn2 FROM k_episodes WHERE id = %s", (st['id'],)) or {}
    rec = db.q1("SELECT id, status, preview_url, meta FROM k_episodes WHERE mode = 'vrec' AND meta->>'script_id' = %s ORDER BY created_at DESC LIMIT 1", (st['id'],))
    return {'rehearsal': st, 'recording_job': {k: j.get(k) for k in ('status', 'error', 'result', 'progress', 'started', 'finished')}, 'script': sc, 'montage': rec}


def rehearse_done(ws: str = config.WORKSPACE, actor: str = 'claude') -> dict:
    """Убрать репетицию из работы: сценарий и монтаж — «Отменён» (файлы уберёт tidy.run_trials через 2 часа)."""
    st = db.get_setting(REH, None, ws)
    if not st:
        return {'status': 'none'}
    n = db.x("UPDATE k_episodes SET status = 'cancelled', updated_at = now() WHERE (id = %s OR (mode = 'vrec' AND meta->>'script_id' = %s)) "
             "AND status NOT IN ('recording', 'rendering', 'published', 'publishing', 'cancelled')", (st['id'], st['id']))
    db.audit(actor, 'shorts_rehearse_done', {'id': st['id'], 'n': n}, ws)
    return {'ok': True, 'cancelled': n}


def request_publish(eid: str, actor: str = 'owner', ws: str = config.WORKSPACE) -> dict:
    """«Опубликовать» у превью коротких: в очередь КН4. Без переключателя «Публикация одной кнопкой (КН4)» — ошибка словами.
    Тексты фиксируются здесь (meta.vpub): YouTube грузит КН4, Facebook и Telegram — Студия, и все берут одно и то же."""
    ep, d = _vertical_ep(eid, ws)
    if str(d.get('fx_v_publish') or '').upper() != 'TRUE':
        raise ValueError('Публикация коротких выключена: включи «Публикация одной кнопкой (КН4)» у направления (и процесс КН4 в n8n)')
    if is_rehearsal(ep.get('script')):
        raise ValueError('Это репетиция коротких — она не публикуется')
    if ep['status'] not in OK_TO_PUBLISH:
        raise ValueError(f'Опубликовать можно готовое превью (сейчас: {ep["status"]})')
    n = db.x("UPDATE k_episodes SET status = 'v_publish', updated_at = now(), meta = COALESCE(meta, '{}'::jsonb) || %s::jsonb "
             'WHERE id = %s AND status = ANY(%s)', (json.dumps({'v_publish_by': actor, 'vpub': pub_texts(ep, d, ws)}, ensure_ascii=False), eid, list(OK_TO_PUBLISH)))
    db.audit(actor, 'shorts_publish', {'id': eid}, ws)
    return {'ok': bool(n), 'status': 'v_publish'}


def _long_link(script: dict) -> str:
    """Ссылка на полный выпуск дня (длинные): короткие ведут туда — «полный разбор в длинном выпуске»."""
    src = (script.get('v') or {}).get('from')
    if not src:
        return ''
    r = db.q1("SELECT youtube_id FROM k_episodes WHERE mode = 'rec' AND youtube_id IS NOT NULL AND youtube_id <> '' "
              "AND (meta->>'script_id' = %s OR id = %s) ORDER BY created_at DESC LIMIT 1", (src, src)) or {}
    return ('https://youtu.be/' + r['youtube_id']) if r.get('youtube_id') else ''


def _tg_video(eid: str, ws: str, did: str, title: str, body: str, link: str, tags: str) -> dict:
    from . import telegram
    path = telegram._out(eid, 'final_tg.mp4') or telegram._out(eid, 'final.mp4')
    if not path:
        return {'ok': False, 'error': 'нет файла ролика на сервере (уже убран?)'}
    size = os.path.getsize(path)
    if size > TG_MAX:
        return {'ok': False, 'error': f'ролик {size // 1048576} МБ, бот отправляет до 50 МБ — версия для Telegram не сделалась'}
    token, chat = telegram._token_chat(ws, did)
    with open(path, 'rb') as f:
        msg = telegram._call(token, 'sendVideo', {'chat_id': chat['id'], 'parse_mode': 'HTML', 'supports_streaming': 'true', 'width': 1080, 'height': 1920,
                                                  'caption': telegram.compose(title, body, link, tags, telegram.CAPTION, '▶️ Полный выпуск: ')},
                             files={'video': ('short.mp4', f, 'video/mp4')}, timeout=600)
    return {'ok': True, 'id': msg['message_id'], 'url': telegram._msg_link(chat, msg['message_id'])}


def publish_social(eid: str, ws: str = config.WORKSPACE) -> dict:
    """КН4 после YouTube: Facebook (видео страницы) и Telegram (видео в канал), как включено у направления. Повторный вызов
    безопасен: уже вышедшее второй раз не публикуется. Итог — в meta.social выпуска и сообщением в бот."""
    from . import meta as M
    ep, d = _vertical_ep(eid, ws)
    on = lambda k: str(d.get(k) or '').upper() == 'TRUE'  # noqa: E731
    s = ep.get('script') or {}
    m = ep.get('meta') or {}
    tx = m.get('vpub') if isinstance(m.get('vpub'), dict) and (m.get('vpub') or {}).get('youtube') else pub_texts(ep, d, ws)
    title = str(tx['youtube'].get('title') or eid)[:250]
    body = str(tx['telegram'].get('text') or '')
    tags = ' '.join(tx.get('tags') or [])[:200]
    link = _long_link(s)
    go = (lambda plat: go_link(eid, ep['direction_id'], plat, link, ws)) if on('fx_v_go') else (lambda plat: link)  # noqa: E731 — шаг 9: счёт переходов
    out, patch = {}, {}
    if on('publish_facebook'):
        if m.get('fb_video_id'):
            out['facebook'] = {'ok': True, 'again': True, 'url': m.get('fb_url') or ''}
        else:
            text = str(tx['facebook'].get('text') or '')   # 22.12: без ссылки — подписи без ссылок на Facebook набирают больше (совет Meta)
            try:
                r = M._fb_publish(eid, title, text, ws, did=pub_dir(ep['direction_id'], 'facebook', ws))
            except Exception as e:  # noqa — площадка не должна ронять остальные
                r = {'ok': False, 'error': str(e)[:300]}
            out['facebook'] = r
            if r.get('ok'):
                patch.update(fb_video_id=r['id'], fb_url=r['url'])
    if on('publish_telegram'):
        if m.get('tg_video'):
            out['telegram'] = {'ok': True, 'again': True, 'url': (m.get('tg_video') or {}).get('url', '')}
        else:
            try:
                r = _tg_video(eid, ws, pub_dir(ep['direction_id'], 'telegram', ws), title, body, go('telegram'), tags)
            except Exception as e:  # noqa
                r = {'ok': False, 'error': str(e)[:300]}
            out['telegram'] = r
            if r.get('ok'):
                patch['tg_video'] = {'message_id': r['id'], 'url': r['url']}
    if out:
        soc = {k: {'ok': v['ok'], 'url': v.get('url') or '', 'error': v.get('error') or ''} for k, v in out.items()}
        db.x("UPDATE k_episodes SET meta = jsonb_set(COALESCE(meta, '{}'::jsonb) || %s::jsonb, '{social}', COALESCE(meta->'social', '{}'::jsonb) || %s::jsonb), "
             'updated_at = now() WHERE id = %s', (json.dumps(patch), json.dumps(soc), eid))
    lines = []
    for k, label in (('facebook', '📘 Facebook'), ('telegram', '✈️ Telegram')):
        r = out.get(k)
        if r and not r.get('again'):
            lines.append(f"{label}: опубликовано {r.get('url') or ''}".rstrip() if r['ok'] else f"{label}: не вышло — {r.get('error')}")
    if lines:
        db.notify('📱 ' + title + '\n' + '\n'.join(lines), 'meta', ws)
    return {'ok': all(v.get('ok') for v in out.values()) if out else True, 'social': out}


# ---------- переходы в длинный выпуск (шаг 9): ссылка «полный выпуск» через /go/ Студии ----------
# Выключено по умолчанию (fx_v_go): в подписи зритель увидит адрес Студии вместо youtu.be. Включил — у каждого ролика и площадки
# своя короткая ссылка (fb-kn-…, tg-kn-…), переходы видны в статистике коротких. Ведёт туда же — на длинный выпуск дня.
GO_PREFIX = {'facebook': 'fb', 'telegram': 'tg', 'instagram': 'ig', 'youtube': 'yt'}


def go_code(eid: str, platform: str) -> str:
    import re
    tail = re.sub(r'[^a-z0-9_-]', '', str(eid or '').lower().split('-', 1)[-1])[-40:] or 'x'
    return f"{GO_PREFIX.get(platform, 'site')}-kn-{tail}"[:64]


def go_link(eid: str, did: str, platform: str, url: str, ws: str = config.WORKSPACE) -> str:
    """Короткая ссылка Студии на длинный выпуск (своя на площадку). Не вышло (нет адреса Студии, ошибка) — сама ссылка, как было."""
    from . import funnel, tgdeep
    if not url or not config.PUBLIC_URL:
        return url
    code = go_code(eid, platform)
    try:
        funnel.ensure()
        r = db.q1('SELECT url FROM studio_go_links WHERE workspace_id = %s AND code = %s', (ws, code))
        if not r:
            # счёт переходов идёт, только если у направления ссылки включена воронка: своё — если включено, иначе старшее (news)
            own = did if tgdeep.flag_on(did, ws) else PARENT
            funnel.create_link(code, url, own, platform, eid, 'короткие → полный выпуск', False, 'claude', ws)
        elif r['url'] != url:
            return url
        return funnel.link_url(code)
    except Exception:  # noqa — ссылка без счёта лучше, чем публикация без ссылки
        return url


# ---------- статистика коротких (шаг 9, 19.12) ----------
# Что видно (раздел «Короткие новости» → «Статистика»):
# - каждый ролик: просмотры по площадкам (Threads у коротких нет), на 7-й день (studio_stats_daily), % досмотра YouTube
#   (К8: avg_pct) и Facebook (средний просмотр / длина ролика), подписки с ролика (YouTube), переходы в длинный (/go/);
# - ранние просмотры YouTube (К8-Б: 1, 3, 6, 24 ч, 7 дней) против нынешних нарезок из длинных (шортсы выпусков news) —
#   медианы ровесников: решать, выключать ли нарезки, когда короткие заработают (слово Алекса);
# - длинные выпуски: сколько просмотров пришло «по ссылкам из шортсов» (YouTube, SHORTS_CONTENT_LINKS у длинного ролика);
# - эксперименты коротких (журнал studio_experiments) и готовые заготовки: окно против сплита, 3:30 на Facebook.
EXP_TEMPLATES = {
    'window_vs_split': {'code': 'KN-WS', 'title': 'Короткие: окно против сплита',
                        'hypothesis': 'Факты окном (вставка на весь экран + круглое окно ведущего) удерживают лучше, чем сплит (вставка сверху, ведущий снизу)',
                        'change': 'основной шаблон фактов — window вместо split: пресет кадра новой версией (старую можно вернуть); выпуски метить «вариант / база»',
                        'metric': '% досмотра YouTube на 7-й день', 'metric_key': 'yt_d7_avg_pct', 'threshold': '+5 п. п. к базе на 5+ роликах в каждой группе',
                        'mode': 'marks', 'rollback': 'вернуть прежнюю версию пресета (Короткие новости → Пресет раскладок: версии → «Вернуть»)'},
    'fb_330': {'code': 'KN-FB', 'title': 'Короткие: 3:30 на Facebook',
               'hypothesis': 'Facebook не ограничивает длину: версия 3:30 даст больше минут просмотра без потери охвата',
               'change': 'отдельная версия 3:30 только для Facebook (остальные площадки — 2:50)',
               'metric': 'Facebook: просмотры на 7-й день', 'metric_key': 'fb_d7_views', 'threshold': 'просмотры не ниже −10 %, минуты просмотра +20 %',
               'mode': 'marks', 'rollback': 'публиковать на Facebook тот же файл 2:50'},
    'look_plates': {'code': 'KN-PL', 'title': 'Короткие: цвет плашек (красная / белая / тёмная)',
                    'hypothesis': 'Плашки в стиле BBC (белый текст на красной ленте, белая коробка) держат внимание лучше тёмной: выше досмотр и реакции',
                    'change': 'пресет v3: plates.style = rotate — стиль меняется по дням по кругу; какой был у ролика — в итоге монтажа (look)',
                    'metric': '% досмотра YouTube и реакции на 1000 просмотров по стилям', 'metric_key': 'yt_d7_avg_pct',
                    'threshold': 'лучший стиль: +3 п. п. досмотра или +20 % реакций на 4+ роликах каждого', 'mode': 'marks',
                    'rollback': 'plates.style = dark (или вернуть v2 пресета)'},
    'look_intro': {'code': 'KN-IN', 'title': 'Короткие: заставка — фото сюжета против фирменной',
                   'hypothesis': 'Первая секунда с фото главного сюжета удерживает лучше фирменной (число дня крупно)',
                   'change': 'пресет v3: intro.variant = rotate — фото и фирменная по дням; вариант ролика — в итоге монтажа',
                   'metric': 'удержание YouTube на 3-й секунде и % досмотра', 'metric_key': 'yt_d7_avg_pct',
                   'threshold': '+3 п. п. удержания на 3-й секунде на 4+ роликах каждого', 'mode': 'marks',
                   'rollback': 'intro.variant = photo (или выключить заставку)'},
}
SHORT_PLATS = ('youtube', 'facebook', 'instagram', 'telegram')


def _med(xs):
    import statistics
    xs = [x for x in xs if isinstance(x, (int, float))]
    return round(statistics.median(xs), 1) if xs else None


def _d7(eid: str, pub, ws: str) -> dict | None:
    """Просмотры на 7-й день по площадкам (последний снимок дня не позже публикации + 7). Ролику меньше 7 дней — None."""
    import datetime as _dt
    if not pub or not db.table_exists('studio_stats_daily'):
        return None
    if _dt.datetime.now(_dt.timezone.utc) - pub < _dt.timedelta(days=7):
        return None
    day = (pub + _dt.timedelta(days=7)).date()
    out = {}
    for r in db.q('SELECT DISTINCT ON (platform) platform, views FROM studio_stats_daily WHERE workspace_id = %s AND episode_id = %s AND day <= %s '
                  'ORDER BY platform, day DESC', (ws, eid, day)):
        if r['platform'] in SHORT_PLATS and isinstance(r.get('views'), int):
            out[r['platform']] = r['views']
    return out or None


def _clicks(eids: list, ws: str) -> dict:
    """Переходы по ссылкам /go/ коротких: {выпуск: {всего, людей, по площадкам}} — без превью ботов соцсетей."""
    if not eids or not db.table_exists('studio_go_hits'):
        return {}
    out: dict = {}
    for r in db.q('SELECT l.episode_id, l.platform, count(*)::int AS n, count(DISTINCT h.visitor)::int AS u FROM studio_go_links l '
                  'JOIN studio_go_hits h ON h.workspace_id = l.workspace_id AND h.code = l.code AND NOT h.bot '
                  'WHERE l.workspace_id = %s AND l.episode_id = ANY(%s) GROUP BY 1, 2', (ws, eids)):
        x = out.setdefault(r['episode_id'], {'n': 0, 'people': 0, 'by': {}})
        x['n'] += r['n']
        x['people'] += r['u']
        x['by'][r['platform']] = r['u']
    return out


def _long_from_shorts(ws: str, limit: int = 14) -> list:
    """Длинные выпуски: сколько просмотров YouTube пришло по ссылкам из шортсов (последний замер трафика К8-Р)."""
    if not db.table_exists('studio_stats_yt'):
        return []
    rows = db.q("SELECT DISTINCT ON (y.video_id) y.video_id, y.episode_id, y.day, y.data FROM studio_stats_yt y "
                "WHERE y.workspace_id = %s AND y.kind = 'traffic' AND y.day > current_date - 45 ORDER BY y.video_id, y.day DESC", (ws,))
    out = []
    for r in rows:
        src = (r.get('data') or {}).get('sources') or {}
        tot = sum(int((v or [0])[0] or 0) for v in src.values())
        sl = int((src.get('SHORTS_CONTENT_LINKS') or [0])[0] or 0)
        feed = int((src.get('SHORTS') or [0])[0] or 0)
        e = db.q1("SELECT direction_id, coalesce(script->>'yt_title', script->>'title', id) AS title FROM k_episodes WHERE id = %s",
                  (r.get('episode_id') or '',)) if db.table_exists('k_episodes') and r.get('episode_id') else None
        if e and (e.get('direction_id') or 'news') != PARENT:
            continue
        out.append({'video_id': r['video_id'], 'episode_id': r.get('episode_id') or '', 'title': (e or {}).get('title') or r['video_id'],
                    'day': r['day'].isoformat(), 'views': tot, 'from_shorts': sl, 'shorts_feed': feed,
                    'share': round(sl / tot, 3) if tot else None})
    out.sort(key=lambda x: x['day'], reverse=True)
    return out[:limit]


def _vs_cut(vdirs: list, ws: str) -> list:
    """Ранние просмотры YouTube: короткие (свои ролики) против нарезок из длинных (шортсы выпусков news) — медианы ровесников."""
    from . import peers
    sh_eps = [e for d in vdirs for e, _t in peers._episodes(d, ws)][:30]
    cut_eps = [e for e, _t in peers._episodes(PARENT, ws)][:20]
    sh = peers._series(sh_eps, 'youtube', ws)
    # (22.12) закрытые нарезки (их забыли открыть) — не «ровесники»: с ними медиана была около нуля
    cut = {k: p for k, p in peers._series(cut_eps, 'youtube_short', ws).items() if not peers.looks_closed(p)}
    out = []
    for key, age in peers.AGES:
        a = [v for v in (peers.value_at(p, age) for p in sh.values()) if v is not None]
        b = [v for v in (peers.value_at(p, age) for p in cut.values()) if v is not None]
        ma, mb = _med(a), _med(b)
        out.append({'age': key, 'label': peers.AGE_RU[key], 'short_med': ma, 'short_n': len(a), 'cut_med': mb, 'cut_n': len(b),
                    'ratio': round(ma / mb, 2) if ma is not None and mb else None})
    return out


def stats_page(ws: str = config.WORKSPACE) -> dict:
    from . import directions as D, monthpack, peers
    from . import stats as S
    vd = [d for d in D.list_(ws) if (d.get('format') or 'horizontal') == 'vertical']
    vids = [d['id'] for d in vd]
    nums = S._nums(ws)
    pub = [it for it in S._published(ws) if (it['row'].get('direction_id') or '') in vids]
    eids = [it['row']['id'] for it in pub]
    clicks = _clicks(eids, ws)
    early = peers._series(eids, 'youtube', ws) if eids else {}
    eps = []
    import datetime as _dt
    now = _dt.datetime.now(_dt.timezone.utc)
    for it in pub:
        r = it['row']
        eid, m = r['id'], r.get('meta') or {}
        n = nums.get(eid) or {}
        plats = [p for p in S._ep_platforms(it['dests'], n) if p['platform'] in SHORT_PLATS]
        pubt = peers._pub_of(m, r.get('updated_at'))
        dur = ((m.get('v_result') or {}).get('duration')) or None
        yt = (n.get('youtube') or {}).get('extra') or {}
        fb = (n.get('facebook') or {}).get('extra') or {}
        pts = [p for (e, _i), p in early.items() if e == eid]
        eps.append({'id': eid, 'title': S._title(r), 'direction_id': r.get('direction_id'), 'status': r.get('status'),
                    'published_at': pubt.isoformat() if pubt else None, 'age_h': round((now - pubt).total_seconds() / 3600, 1) if pubt else None,
                    'duration': dur, 'platforms': plats,
                    'views': sum(p['views'] for p in plats if isinstance(p.get('views'), int)),
                    'views_d7': _d7(eid, pubt, ws),
                    'yt_pct': yt.get('avg_pct'), 'yt_avg_s': yt.get('avg_s'), 'subs': yt.get('subs'),
                    'fb_pct': round(100.0 * fb['avg_s'] / dur, 1) if isinstance(fb.get('avg_s'), (int, float)) and dur else None,
                    'clicks': clicks.get(eid) or {'n': 0, 'people': 0, 'by': {}},
                    'look': ((m.get('v_result') or {}).get('look') or None),
                    'react': sum(int(p.get('likes') or 0) + int(p.get('comments') or 0) + int((p.get('extra') or {}).get('shares') or 0) for p in plats),
                    'coms': sum(int(p.get('comments') or 0) for p in plats),
                    'early': {k: peers.value_at(pts[0], a) if pts else None for k, a in peers.AGES}})
    d7 = [sum(e['views_d7'].values()) for e in eps if e['views_d7']]
    views = sum(e['views'] for e in eps)
    people = sum(e['clicks']['people'] for e in eps)
    summary = {'n': len(eps), 'views': views, 'views_d7_med': _med(d7), 'd7_n': len(d7), 'yt_pct_med': _med([e['yt_pct'] for e in eps]),
               'fb_pct_med': _med([e['fb_pct'] for e in eps]), 'subs': sum(e['subs'] for e in eps if isinstance(e['subs'], int)),
               'clicks': people, 'clicks_per_1000': round(1000.0 * people / views, 2) if views else None}
    exps = []
    for d in vids:
        try:
            exps += monthpack.exp_list(d, ws)
        except Exception:  # noqa — журнал экспериментов не мешает статистике
            pass
    return {'directions': [{'id': d['id'], 'name': d['name'], 'go': bool(d.get('fx_v_go'))} for d in vd],
            'episodes': eps, 'summary': summary, 'vs_cut': _vs_cut(vids, ws) if vids else [], 'long_from_shorts': _long_from_shorts(ws),
            'experiments': exps, 'templates': [{'key': k, 'title': v['title'], 'hypothesis': v['hypothesis'], 'metric': v['metric']}
                                               for k, v in EXP_TEMPLATES.items()],
            'by_look': by_look(eps), 'public_url': bool(config.PUBLIC_URL)}


def by_look(eps: list) -> list:
    """(19.12, эксперименты KN-PL и KN-IN) Ролики по виду: плашки и заставка — сколько роликов, медиана % досмотра YouTube,
    реакции и комментарии на 1000 просмотров (все площадки, кроме Threads). Ролики до пресета v3 (без look) — не считаются."""
    out = []
    for key, names in (('plates', {'red': 'Плашки: красные', 'white': 'Плашки: белые', 'dark': 'Плашки: тёмные'}),
                       ('intro', {'photo': 'Заставка: фото сюжета', 'brand': 'Заставка: фирменная'})):
        for val, label in names.items():
            g = [e for e in eps if isinstance(e.get('look'), dict) and e['look'].get(key) == val]
            if not g:
                continue
            v = sum(e['views'] for e in g)
            out.append({'key': key, 'value': val, 'label': label, 'n': len(g), 'views_med': _med([e['views'] for e in g]),
                        'yt_pct_med': _med([e['yt_pct'] for e in g]),
                        'react_1000': round(1000.0 * sum(e['react'] for e in g) / v, 1) if v else None,
                        'com_1000': round(1000.0 * sum(e['coms'] for e in g) / v, 1) if v else None})
    return out


def exp_from_template(key: str, did: str = 'short_day', actor: str = 'owner', ws: str = config.WORKSPACE) -> dict:
    """Заготовка эксперимента коротких → журнал экспериментов (статус «запланирован»; начать — в журнале, когда готов)."""
    from . import monthpack
    t = EXP_TEMPLATES.get(key)
    if not t:
        raise LookupError('Нет такой заготовки')
    if db.q1('SELECT 1 AS x FROM studio_directions WHERE workspace_id = %s AND id = %s AND format = %s', (ws, did, 'vertical')) is None:
        raise ValueError('Это не вертикальное направление')
    have = db.q1("SELECT id FROM studio_experiments WHERE workspace_id = %s AND direction_id = %s AND code = %s AND status IN ('planned', 'running')",
                 (ws, did, t['code'])) if db.table_exists('studio_experiments') else None
    if have:
        return {'id': have['id'], 'same': True}
    return monthpack.exp_save(dict(t, direction_id=did, status='planned'), actor, ws)


# ---------- монтажный стол коротких (19.12) ----------
# Готовый ролик коротких можно поправить без пересъёмки: шаблон кадра у любого плана (у вставки — сплит / окно / голос / карточка,
# без вставки — ведущий / крупно), убрать вставку (на её месте ведущий), заголовок плашки сюжета, слово в субтитрах. «Проверить» —
# правила кадра на сервере монтажа без сборки; «Пересобрать с правками» — сервер монтажа собирает ролик заново по новому плану
# (/vertical/render, та же лёгкая копия записи, ≈ 2–4 мин); «Вернуть как было» — первый план КН3.
# Планы лежат в studio_settings (vdesk:<выпуск>: auto — первый план КН3, cur — действующий, next — пересобирается, job — задача),
# а не в k_episodes.edl: те колонки — монтажного стола длинных, путать нельзя. Первый план — v_work/v_plan.json сервера монтажа.
DESK_EDITABLE = ('preview_ready',)
WITH_INSERT = ('split', 'window', 'voice', 'card')
NO_INSERT = ('host', 'close')
LAYOUT_RU = {'host': 'ведущий', 'close': 'ведущий крупно', 'split': 'сплит', 'window': 'вставка + окно', 'voice': 'вставка + голос', 'card': 'карточка'}
DESK_JOB_TIMEOUT = 3600
ASSET_EXT = ('.png', '.jpg', '.jpeg', '.webp', '.mp4', '.mov', '.webm', '.mkv', '.m4v')


class DeskError(ValueError):
    pass


def _media(path: str) -> str:
    """Путь сервера монтажа (/data/media/…) → тот же файл у Студии (MEDIA_DIR, только чтение)."""
    p = str(path or '')
    return config.MEDIA_DIR.rstrip('/') + p[len('/data/media'):] if p.startswith('/data/media/') else p


def asset_path(rel: str) -> str:
    """Файл вставки коротких для показа: только картинки и видео из папок вставок выпусков (inserts, v_inserts, v_work)."""
    root = os.path.realpath(config.MEDIA_DIR)
    p = os.path.realpath(os.path.join(root, rel or ''))
    parts = os.path.relpath(p, root).split(os.sep) if p.startswith(root + os.sep) else []
    if not (3 <= len(parts) <= 4 and parts[1] in ('inserts', 'v_inserts', 'v_work') and os.path.splitext(p)[1].lower() in ASSET_EXT
            and os.path.isfile(p)):
        raise LookupError('Нет такого файла')
    return p


def _asset_url(path: str) -> str:
    import urllib.parse
    p = os.path.realpath(_media(path))
    root = os.path.realpath(config.MEDIA_DIR)
    if not p.startswith(root + os.sep) or not os.path.isfile(p):
        return ''
    return '/api/shorts/asset?p=' + urllib.parse.quote(os.path.relpath(p, root))


# ---------- вид коротких (19.12, вкладка «🎨 Вид»): что по дням и как выглядит на фото выпуска ----------
LOOK_LABEL = {'red': 'красная', 'white': 'белая', 'dark': 'тёмная', 'photo': 'фото сюжета', 'brand': 'фирменная', 'mix': 'mix'}
IMG_EXT = ('.jpg', '.jpeg', '.png', '.webp')


def _look_for(p: dict, day) -> dict:
    """Тот же выбор, что у сервера монтажа (vertical.look): rotate — по дням по кругу (номер дня от 1 января 1 года)."""
    di = day.toordinal()

    def pick(sec, key, allowed, default):
        d = p.get(sec) or {}
        v = d.get(key)
        if v == 'rotate':
            r = [x for x in (d.get('rotate') or allowed) if x in allowed] or list(allowed)
            return r[di % len(r)]
        return v if v in allowed else default
    return {'plates': pick('plates', 'style', PLATE_STYLES, 'dark'), 'cards': pick('cards', 'theme', CARD_THEMES, 'dark'),
            'intro': pick('intro', 'variant', INTRO_VARIANTS, 'photo')}


def _short_dir(ws: str) -> dict:
    from . import directions
    try:
        return directions.get('short_day', ws) or {}
    except Exception:  # noqa — нет направления коротких
        return {}


def _active_preset(ws: str) -> dict:
    d = _short_dir(ws)
    name = (d or {}).get('v_preset') or 'news916'
    try:
        return preset(name, ws=ws)
    except LookupError:
        return {'name': name, 'version': 0, 'data': default_preset()}


def looks_calendar(days: int = 7, ws: str = config.WORKSPACE) -> dict:
    import datetime as _dt
    from zoneinfo import ZoneInfo
    pr = _active_preset(ws)
    today = _dt.datetime.now(ZoneInfo('Europe/Sofia')).date()
    out = []
    for i in range(max(1, min(21, int(days)))):
        day = today + _dt.timedelta(days=i)
        lk = _look_for(pr['data'], day)
        out.append(dict(lk, day=day.isoformat(), plates_label=LOOK_LABEL.get(lk['plates'], lk['plates']),
                        intro_label=LOOK_LABEL.get(lk['intro'], lk['intro'])))
    intro_on = bool(_short_dir(ws).get('fx_v_intro'))
    return {'preset': {'name': pr['name'], 'version': pr['version'], 'title': (pr['data'] or {}).get('title') or ''},
            'days': out, 'intro_on': intro_on, 'last': db.get_setting('vlooks:last', None, ws)}


def _looks_source(ws: str) -> dict:
    """Фото для превью: снимок последнего длинного выпуска новостей (как у обложек: фото и видео источников) и сюжет, к которому он стоит."""
    from . import cover
    rows = db.q("SELECT * FROM k_episodes WHERE direction_id = 'news' AND mode = 'sources' ORDER BY created_at DESC LIMIT 6", ())
    for r in rows:
        try:
            cands = cover.candidates(r)
        except Exception:  # noqa
            cands = []
        cands = sorted(cands, key=lambda c: (os.path.splitext(str(c.get('path') or ''))[1].lower() not in IMG_EXT, 0))
        for c in cands:
            if os.path.isfile(_media(c.get('path') or '')):
                title = str(((r.get('script') or {}).get('title') if isinstance(r.get('script'), dict) else '') or '')
                return {'episode': r['id'], 'path': c['path'], 'story': str(c.get('story') or ''), 'title': title}
    return {}


def looks_preview(ws: str = config.WORKSPACE) -> dict:
    """Лист «как будут выглядеть короткие» на фото последнего длинного выпуска (сервер монтажа /vertical/looks); выпуски не меняет."""
    import datetime as _dt
    from zoneinfo import ZoneInfo
    pr = _active_preset(ws)
    src = _looks_source(ws)
    sc = db.q1("SELECT script FROM k_episodes WHERE direction_id = 'short_day' AND mode = 'sources' ORDER BY created_at DESC LIMIT 1", ())
    cov = [str(x) for x in ((((sc or {}).get('script') or {}).get('v') or {}).get('cover') or []) if str(x or '').strip()][:2] if sc else []
    story = (src.get('story') or '').split(':')[0].strip()
    lines = cov or [x for x in (story or (src.get('title') or '').split(',')[0].strip(), 'Главное за день') if x]
    now = _dt.datetime.now(ZoneInfo('Europe/Sofia'))
    body = {'preset': pr['data'], 'photo': src.get('path') or '', 'lines': lines, 'title': story or (lines[0] if lines else ''),
            'date': f'{now.day} {MONTHS_GEN[now.month - 1]}'}
    from . import montage
    r = montage._worker('POST', '/vertical/looks', timeout=180, json=body)
    url = _asset_url(r.get('sheet') or '')
    if not url:
        raise ValueError('сервер монтажа нарисовал лист, но Студия его не видит (папка vlooks)')
    res = {'url': url + '&t=' + str(int(time.time())), 'episode': src.get('episode') or '', 'story': story, 'lines': lines,
           'photo': bool(r.get('photo')), 'at': now.isoformat(timespec='minutes'), 'preset_version': pr['version']}
    db.set_setting('vlooks:last', res, ws)
    return res


def _desk_get(eid: str, ws: str) -> dict:
    v = db.get_setting('vdesk:' + eid, None, ws)
    return v if isinstance(v, dict) else {}


def _desk_put(eid: str, v: dict, ws: str) -> None:
    db.set_setting('vdesk:' + eid, v, ws)


def _file_plan(eid: str) -> dict | None:
    f = os.path.join(config.MEDIA_DIR, eid, 'v_work', 'v_plan.json')
    try:
        with open(f, encoding='utf-8') as fh:
            p = json.load(fh)
        return p if isinstance(p, dict) and p.get('segments') else None
    except (OSError, ValueError):
        return None


def _desk_ep(eid: str, ws: str) -> tuple:
    ep, d = _vertical_ep(eid, ws)
    if (ep.get('meta') or {}).get('v_result') is None and not _desk_get(eid, ws):
        raise DeskError('У этого выпуска нет монтажа коротких (это сценарий или монтаж ещё не закончился)')
    return ep, d


def _plan_now(eid: str, ws: str) -> tuple:
    """(действующий план, первый план КН3). Первый раз — из файла сервера монтажа, и он же запоминается как «как было»."""
    v = _desk_get(eid, ws)
    cur, auto = v.get('cur'), v.get('auto')
    if not auto:
        auto = _file_plan(eid)
    return (cur or auto), auto


def _mmss(t) -> str:
    t = float(t or 0)
    return f'{int(t // 60)}:{t % 60:04.1f}'.replace('.', ',')


def _seg_words(words: list, t0: float, t1: float) -> str:
    return ' '.join(str(w[2]) for w in words or [] if isinstance(w, (list, tuple)) and len(w) >= 3 and t0 - 0.01 <= float(w[0]) < t1)


def desk_why_not(ep: dict, plan: dict | None, v: dict) -> str:
    if not plan:
        return 'Плана монтажа нет: файл плана на сервере монтажа уже убран (папки живут 7 дней) или монтаж старый'
    if (v.get('job') or {}).get('status') == 'running' or ep['status'] == 'rendering':
        return 'Идёт пересборка с правками'
    if ep['status'] not in DESK_EDITABLE:
        return 'Править можно готовое превью до публикации (сейчас: ' + str(ep['status']) + ')'
    prox = ((plan.get('prepared') or {}).get('proxy')) or ''
    if prox and not os.path.exists(_media(prox)):
        return 'Лёгкой копии записи на сервере уже нет (папки живут 7 дней) — пересобрать нельзя, только смотреть'
    return ''


def desk_view(eid: str, ws: str = config.WORKSPACE) -> dict:
    ep, d = _desk_ep(eid, ws)
    v = _desk_get(eid, ws)
    plan, auto = _plan_now(eid, ws)
    why = desk_why_not(ep, plan, v)
    m = ep.get('meta') or {}
    segs = []
    words = (plan or {}).get('words') or []
    for i, s in enumerate(sorted((plan or {}).get('segments') or [], key=lambda x: float(x.get('t0') or 0))):
        ins = s.get('insert') or {}
        segs.append({'i': i, 't0': float(s['t0']), 't1': float(s['t1']), 'layout': s.get('layout'), 'trans': s.get('trans') or '',
                     'insert': {'kind': ins.get('kind') or '', 'source': ins.get('source') or '', 'marker': str(ins.get('marker') or s.get('marker') or ''),
                                'own': bool(ins.get('own')), 'asset': _asset_url(ins.get('path') or ''),
                                'video': os.path.splitext(str(ins.get('path') or ''))[1].lower() in ('.mp4', '.mov', '.webm', '.mkv', '.m4v')} if ins.get('path') else None,
                     'options': list(WITH_INSERT if ins.get('path') else NO_INSERT), 'text': _seg_words(words, float(s['t0']), float(s['t1']))[:200]})
    res = m.get('v_result') or {}
    job = v.get('job') or None
    return {'id': eid, 'title': str((ep.get('script') or {}).get('yt_title') or (ep.get('script') or {}).get('title') or eid), 'status': ep['status'],
            'preview_url': (db.q1('SELECT preview_url FROM k_episodes WHERE id = %s', (eid,)) or {}).get('preview_url') or res.get('final_url') or '',
            'can_edit': not why, 'reason': why, 'segments': segs,
            'stories': [{'i': i, 't0': float(x.get('t0') or 0), 'title': str(x.get('title') or '')} for i, x in enumerate((plan or {}).get('stories') or [])],
            'duration': float(segs[-1]['t1']) if segs else 0.0, 'words_n': len(words), 'edited': bool(v.get('cur')) and v.get('cur') != auto,
            'check': res.get('check') or {}, 'len_ok': res.get('len_ok'), 'layouts': LAYOUT_RU, 'job': job,
            'look': (plan or {}).get('look') or {}, 'look_made': res.get('look') or {}, 'look_labels': LOOK_LABEL,
            'target_s': int(d.get('v_seconds') or 170)}


def _wordfix(words: list, frm: str, to: str) -> int:
    import re
    frm, to = str(frm or '').strip(), str(to or '').strip()
    if not frm or not to or ' ' in frm or len(to) > 40:
        raise DeskError('Слово в субтитрах: одно слово «что» → «на что» (до 40 знаков)')
    n = 0
    key = frm.lower().strip('.,!?…:;«»"()—–-')
    for w in words:
        if isinstance(w, list) and len(w) >= 3:
            m = re.match(r'^([«"(]*)(.*?)([.,!?…:;»")]*)$', str(w[2]))
            if m and m.group(2).lower() == key:
                w[2] = m.group(1) + to + m.group(3)
                n += 1
    return n


def desk_build(plan: dict, body: dict) -> tuple:
    """Новый план из правок стола. Правки: segments [{i, layout?, remove?}], stories [{i, title}], words [{from, to}].
    Возвращает (план, сколько правок). Неправильная правка — ошибка словами, план не меняется."""
    new = copy.deepcopy(plan)
    segs = sorted(new.get('segments') or [], key=lambda x: float(x.get('t0') or 0))
    new['segments'] = segs
    n = 0
    for ch in (body.get('segments') or [])[:300]:
        try:
            i = int(ch.get('i'))
            s = segs[i]
        except (TypeError, ValueError, IndexError):
            raise DeskError('Нет такого плана в ролике')
        if ch.get('remove'):
            if not (s.get('insert') or {}).get('path'):
                raise DeskError(f'План {i + 1}: вставки нет — убирать нечего')
            s.pop('insert', None)
            s['layout'] = 'host'
            s.pop('trans', None)
            n += 1
            continue
        lay = str(ch.get('layout') or '')
        if lay and lay != s.get('layout'):
            ok = WITH_INSERT if (s.get('insert') or {}).get('path') else NO_INSERT
            if lay not in ok:
                raise DeskError(f'План {i + 1}: «{LAYOUT_RU.get(lay, lay)}» сюда нельзя — можно: ' + ', '.join(LAYOUT_RU[x] for x in ok))
            s['layout'] = lay
            n += 1
    for ch in (body.get('stories') or [])[:20]:
        try:
            st = (new.get('stories') or [])[int(ch.get('i'))]
        except (TypeError, ValueError, IndexError):
            raise DeskError('Нет такого сюжета')
        t = str(ch.get('title') or '').strip()
        if not t or len(t) > 80:
            raise DeskError('Заголовок плашки сюжета — от 1 до 80 знаков')
        if t != st.get('title'):
            st['title'] = t
            n += 1
    for ch in (body.get('words') or [])[:30]:
        k = _wordfix(new.get('words') or [], ch.get('from'), ch.get('to'))
        if not k:
            raise DeskError(f'В субтитрах нет слова «{str(ch.get("from") or "")[:30]}»')
        n += k
    lk = body.get('look')   # (19.12) вид этого ролика: плашки и заставка вручную ('' — по дням, как в пресете)
    if isinstance(lk, dict):
        cur = dict(new.get('look') or {})
        for key, allowed in (('plates', PLATE_STYLES), ('intro', INTRO_VARIANTS)):
            if key not in lk:
                continue
            v = str(lk.get(key) or '')
            if v and v not in allowed:
                raise DeskError(f'Вид: «{v}» — можно ' + ', '.join(LOOK_LABEL.get(x, x) for x in allowed))
            if v:
                cur[key] = v
            else:
                cur.pop(key, None)
        if cur != (new.get('look') or {}):
            n += 1
        if cur:
            new['look'] = cur
        else:
            new.pop('look', None)
    return new, n


def _check(plan: dict) -> dict:
    from . import montage
    try:
        return montage._worker('POST', '/vertical/check', timeout=30, json={'plan': plan, 'preset': plan.get('preset')})
    except montage.MontageError as e:
        raise DeskError(str(e))


def desk_apply(eid: str, body: dict, actor: str = 'owner', ws: str = config.WORKSPACE) -> dict:
    """Правки стола: check_only — только правила кадра; иначе — пересборка ролика с правками (или «как было», revert)."""
    from . import montage
    ep, _d = _desk_ep(eid, ws)
    v = _desk_get(eid, ws)
    plan, auto = _plan_now(eid, ws)
    why = desk_why_not(ep, plan, v)
    if body.get('revert'):
        if not v.get('cur') or v.get('cur') == auto:
            raise DeskError('Ролик и так собран по первому плану')
        new, n = copy.deepcopy(auto), 0
    else:
        new, n = desk_build(plan or {}, body or {})
        if not n and not body.get('check_only'):
            raise DeskError('Правок нет')
    chk = _check(new)
    if body.get('check_only'):
        return {'ok': bool(chk.get('ok')), 'check': chk, 'changes': n}
    if why:
        raise DeskError(why)
    if not chk.get('ok'):
        raise DeskError('Правила кадра не пускают: ' + '; '.join((chk.get('errors') or [])[:4]))
    r = montage._worker('POST', '/vertical/render', timeout=60, json={'episode_id': eid, 'plan': new})
    import datetime as _dt
    v.update(auto=auto, next=new, job={'jid': r.get('job_id'), 'status': 'running', 'at': _dt.datetime.now(_dt.timezone.utc).isoformat(),
                                        'by': actor, 'changes': n, 'revert': bool(body.get('revert')), 'prev_status': ep['status']})
    _desk_put(eid, v, ws)
    db.x("UPDATE k_episodes SET status = 'rendering', updated_at = now() WHERE id = %s AND status = %s", (eid, ep['status']))
    db.audit(actor, 'shorts_desk', {'id': eid, 'changes': n, 'revert': bool(body.get('revert'))}, ws)
    return {'ok': True, 'job': v['job'], 'warnings': chk.get('warnings') or []}


def desk_poll_once(ws: str = config.WORKSPACE) -> int:
    """Пересборки стола коротких: готово — новый план действующий, у выпуска прежний статус и новые итоги; ошибка — прежнее видео и план."""
    from . import montage
    import datetime as _dt
    rows = db.q("SELECT key, value FROM studio_settings WHERE workspace_id = %s AND key LIKE 'vdesk:%%' AND value->'job'->>'status' = 'running'", (ws,))
    done = 0
    for r in rows:
        eid, v = r['key'][len('vdesk:'):], dict(r['value'] or {})
        job = dict(v.get('job') or {})
        try:
            j = montage._worker('GET', '/jobs/' + str(job.get('jid') or 'x'), timeout=15)
        except montage.MontageError:
            continue
        if j.get('status') in ('queued', 'running'):
            try:
                age = (_dt.datetime.now(_dt.timezone.utc) - _dt.datetime.fromisoformat(job.get('at'))).total_seconds()
            except (TypeError, ValueError):
                age = 0
            if age < DESK_JOB_TIMEOUT:
                continue
            j = {'status': 'error', 'error': 'сервер монтажа не закончил за час'}
        ok = j.get('status') == 'done'
        res = j.get('result') or {}
        job.update(status='done' if ok else 'error', done_at=_dt.datetime.now(_dt.timezone.utc).isoformat(),
                   error=None if ok else str(j.get('error') or 'неизвестная ошибка')[:400])
        if ok:
            v['cur'] = v.get('next')
        v['next'] = None
        v['job'] = job
        _desk_put(eid, v, ws)
        prev = job.get('prev_status') or 'preview_ready'
        patch = {}
        if ok:
            old = (db.q1('SELECT meta FROM k_episodes WHERE id = %s', (eid,)) or {}).get('meta') or {}
            vr = dict(old.get('v_result') or {})
            vr.update({k: res[k] for k in ('duration', 'len_ok', 'segments', 'soft_cuts', 'seconds') if k in res})
            if isinstance(res.get('check'), dict):
                vr['check'] = {'warnings': res['check'].get('warnings') or [], 'stats': res['check'].get('stats') or {}}
            fc = res.get('file_check') if isinstance(res.get('file_check'), dict) else {}      # 28.12 (задача 96): губы и голос новой сборки; прежний итог — уже не про этот ролик
            patch = {'v_result': vr, 'v_desk_rev': int(time.time()), 'file_check': fc}
        db.x("UPDATE k_episodes SET status = CASE WHEN status IN ('rendering', 'error') THEN %s ELSE status END, "
             "meta = COALESCE(meta, '{}'::jsonb) || %s::jsonb, updated_at = now() WHERE id = %s", (prev, json.dumps(patch), eid))
        title = (db.q1("SELECT coalesce(script->>'yt_title', script->>'title', id) AS t FROM k_episodes WHERE id = %s", (eid,)) or {}).get('t') or eid
        if ok:
            db.notify(('✅ Стол коротких: «%s» снова собран как было' if job.get('revert') else '✅ Стол коротких: «%s» пересобран с правками (%s)')
                      % ((title, job.get('changes') or 0) if not job.get('revert') else (title,))
                      + (f" · {int(res['duration'] // 60)}:{int(round(res['duration'] % 60)):02d}" if isinstance(res.get('duration'), (int, float)) else '')
                      + '. Посмотри перед публикацией.' + (('\n' + filecheck.summary(fc)) if fc.get('stop') or fc.get('warn') else ''), 'episode')
        else:
            db.notify(f'⚠️ Стол коротких: «{title}» не пересобрался — {job["error"][:200]}. Прежний ролик на месте.', 'episode')
        done += 1
    return done


# ---------- перепутал папку (24.12, задача 83) ----------
# Сервер монтажа сам смотрит новую запись (стоя или лёжа, сколько минут) и отдаёт её своему процессу: КН3 — короткие, К5 — длинные, —
# в какой бы из двух папок она ни лежала (worker/app.py by_kind). Какая папка чья, знает Студия: говорит серверу сразу после перемены
# и раз в 10 минут. Выключатель — «Перепутал папку» у коротких (fx_v_route).
LONG_DIR = 'news'              # длинные этой пары — как у КН1
_PAIR = {'sent': None, 'at': 0.0, 'looked': 0.0}


def folder_pair(ws: str = config.WORKSPACE) -> dict:
    """{on, long, short}: папки Диска. on — разбирать перепутанное: обе папки заданы, разные, и монтаж обеих включён (иначе запись не взял бы никто)."""
    from . import directions
    s = _short_dir(ws)
    try:
        lng = directions.get(LONG_DIR, ws) or {}
    except LookupError:
        lng = {}
    a, b = str(lng.get('drive_folder_id') or '').strip(), str(s.get('drive_folder_id') or '').strip()
    return {'on': bool(s.get('fx_v_route') and s.get('enabled') and s.get('fx_v_montage') and lng.get('enabled') and a and b and a != b), 'long': a, 'short': b}


def push_pair_once(ws: str = config.WORKSPACE, now: float | None = None) -> bool:
    now = time.time() if now is None else now
    if now - _PAIR['looked'] < 60:
        return False
    _PAIR['looked'] = now
    p = folder_pair(ws)
    if p == _PAIR['sent'] and now - _PAIR['at'] < 600:
        return False
    from . import montage
    montage._worker('POST', '/drive/pair', timeout=15, json=p)
    _PAIR.update(sent=p, at=now)
    return True


def desk_loop() -> None:
    import logging
    log = logging.getLogger('studio.shorts')
    time.sleep(25)
    while True:
        try:
            desk_poll_once()
        except Exception as e:  # noqa — цикл не должен умирать
            log.warning('стол коротких: %s', e)
        try:
            push_pair_once()
        except Exception as e:  # noqa — сервер монтажа занят или ещё старый: через минуту снова
            log.info('папки длинных и коротких: %s', e)
        time.sleep(15)


# ---------- длинные и короткие рядом (19.12, Алекс: «новости — длинный выпуск, короткий выпуск и статистика; Facebook один,
# по коротким поймём, где больше реагируют и пишут комментарии») ----------
# Студия → «Статистика» → «⚖️ Длинные и короткие» (/api/shorts/compare). Пары по дню публикации (по Софии): длинный выпуск
# новостей и короткие того же дня. По каждой площадке: просмотры, реакции (лайки + комментарии + репосты) и комментарии на 1000
# просмотров, % досмотра (YouTube — Analytics, Facebook — средний просмотр / длина). Итог — медианы и «короткие / длинные».
CMP_PLATS = ('youtube', 'facebook', 'telegram', 'instagram')


def _ep_nums(st: dict, dur) -> dict:
    v, lk, cm = st.get('views'), st.get('likes'), st.get('comments')
    ex = st.get('extra') or {}
    sh_ = sum(int(ex.get(k) or 0) for k in ('shares', 'reposts', 'quotes') if isinstance(ex.get(k), (int, float)))
    out = {'views': v, 'likes': lk, 'comments': cm, 'shares': sh_ or None}
    if isinstance(v, int) and v > 0:
        react = sum(x for x in (lk, cm, sh_) if isinstance(x, int))
        out['react_1000'] = round(1000.0 * react / v, 1)
        out['com_1000'] = round(1000.0 * cm / v, 1) if isinstance(cm, int) else None
    pct = ex.get('avg_pct')
    if pct is None and isinstance(ex.get('avg_s'), (int, float)) and dur:
        pct = 100.0 * float(ex['avg_s']) / float(dur)
    out['pct'] = round(float(pct), 1) if isinstance(pct, (int, float)) else None
    return out


def compare(days: int = 30, ws: str = config.WORKSPACE) -> dict:
    import datetime as _dt
    from zoneinfo import ZoneInfo
    from . import directions as D, peers
    from . import stats as S
    vd = [d['id'] for d in D.list_(ws) if (d.get('format') or 'horizontal') == 'vertical']
    nums = S._nums(ws)
    tz = ZoneInfo('Europe/Sofia')
    since = _dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=int(days))
    by_day: dict = {}
    for it in S._published(ws):
        r = it['row']
        did = r.get('direction_id') or PARENT
        kind = 'short' if did in vd else ('long' if did == PARENT else None)
        if not kind:
            continue
        m = r.get('meta') or {}
        pubt = peers._pub_of(m, r.get('updated_at')) or r.get('updated_at')
        if not pubt or pubt < since:
            continue
        day = pubt.astimezone(tz).date().isoformat()
        dur = ((m.get('v_result') or {}).get('duration') if kind == 'short' else ((m.get('stats') or {}).get('total_ms') or 0) / 1000.0) or None
        n = nums.get(r['id']) or {}
        plats = {p: _ep_nums(n.get(p) or {}, dur) for p in CMP_PLATS if p in it['dests']}
        x = by_day.setdefault(day, {'day': day, 'long': None, 'short': None})
        if x[kind] is None:   # за день — один (последний опубликованный: _published — новые сверху)
            x[kind] = {'id': r['id'], 'title': S._title(r), 'duration': round(dur) if dur else None, 'plats': plats}
    rows = sorted(by_day.values(), key=lambda x: x['day'], reverse=True)
    summary = []
    for p in CMP_PLATS:
        row = {'platform': p}
        for kind in ('long', 'short'):
            vals = [x[kind]['plats'][p] for x in rows if x[kind] and p in x[kind]['plats']]
            row[kind] = {'n': len(vals), **{k: _med([v.get(k) for v in vals]) for k in ('views', 'react_1000', 'com_1000', 'pct')}}
        if row['long']['n'] or row['short']['n']:
            a, b = row['short'].get('react_1000'), row['long'].get('react_1000')
            row['react_x'] = round(a / b, 2) if a is not None and b else None
            a, b = row['short'].get('com_1000'), row['long'].get('com_1000')
            row['com_x'] = round(a / b, 2) if a is not None and b else None
            summary.append(row)
    return {'days': rows, 'summary': summary, 'hints': cmp_hints(summary), 'period_days': int(days),
            'both_days': sum(1 for x in rows if x['long'] and x['short'])}


def cmp_hints(summary: list) -> list:
    """Что улучшать — простые правила по медианам (решает Алекс; меняем одну вещь за раз)."""
    out = []
    by = {r['platform']: r for r in summary}
    yt = by.get('youtube') or {}
    s = yt.get('short') or {}
    if s.get('n', 0) >= 3 and s.get('pct') is not None:
        if s['pct'] < 50:
            out.append(f"Короткие на YouTube досматривают {s['pct']:.0f}% — ниже 50%: сильнее крючок и обложка первой секунды, сюжеты короче.")
        elif s['pct'] >= 70:
            out.append(f"Короткие на YouTube досматривают {s['pct']:.0f}% — хорошо: можно пробовать 3:00 на Facebook (заготовка KN-FB).")
    for p, name in (('facebook', 'Facebook'), ('youtube', 'YouTube')):
        r = by.get(p) or {}
        if (r.get('short') or {}).get('n', 0) >= 3 and (r.get('long') or {}).get('n', 0) >= 3 and r.get('com_x') is not None:
            if r['com_x'] >= 1.5:
                out.append(f'{name}: на коротких комментариев на 1000 просмотров в {r["com_x"]:.1f} раза больше — провокация в мнении работает (эксперимент KN-PR).')
            elif r['com_x'] < 1:
                out.append(f'{name}: на коротких комментариев меньше, чем на длинных — вопрос зрителю в конце сюжета прямее, тезис острее.')
    if not out:
        out.append('Мало данных: выводы — с 3+ пар «длинный + короткий» на площадке (лучше 7+).')
    return out
