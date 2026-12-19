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

from . import config, db

PRESET_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'shorts_preset_news916.json')
LAYOUTS = ('host', 'close', 'split', 'window', 'voice', 'card')
ANCHORS = ('bottom', 'center', 'top')
FITS = ('width', 'cover_blur', 'width_blur', 'native', 'cover')
SAFE_BOTTOM_Y = 1920 - 672   # ниже — подписи и кнопки площадок

# шаги плана (раздел 5): что сделано — видно в Студии, раздел «Короткие новости». Меняется вместе с кодом шага.
STEPS = [
    (1, 'Каркас', 'Раздел Студии, направление «Главное за день», пресеты с версиями, папка на Диске, К5 не трогает вертикальные папки', 'done'),
    (2, 'Макеты на согласование', 'макеты на заглушке готовы (сервер монтажа /vertical/mockups); на твоей эталонной записи — после дела 4, потом твоё «да»', 'wait'),
    (3, 'Ядро монтажа', 'worker/vertical.py: компилятор пресетов, 6 шаблонов, переходы, эталонный ролик, тест кадров', 'done'),
    (4, 'Субтитры и оформление', 'ASS 9:16 с подсветкой слова, плашка сюжета, счётчик, логотип, «Источник: …»', 'done'),
    (5, 'Вставки 9:16 (КН2)', 'монтаж уже сам делает 9:16 из вставок длинных (видео по ширине на размытом фоне, фото с наездом, скрины прокруткой) и карточки 9:16; впереди — процесс КН2 и карта 9:16', 'work'),
    (6, 'Сценарий (КН1)', 'процесс КН1 готов и проверен на сценарии 18.12: Opus пишет 2:50 из сценария длинных (крючок, 5 сюжетов: факты + 2 тезиса мнения, концовка, шаблоны кадра) → суфлёр и бот. Ждёт твоего «включай»', 'wait'),
    (7, 'Монтаж (КН3)', 'процесс КН3 готов: папка Диска → расшифровка → паузы и дубли → вставки длинных по меткам и карточки 9:16 → монтажный план по правилам кадра → ролик → превью в бот. Ждёт первой настоящей записи и твоего «включай»; монтажный стол коротких в Студии — впереди', 'wait'),
    (8, 'Публикация (КН4)', 'одна кнопка: YouTube Shorts, Facebook, Instagram Reels, Telegram', 'todo'),
    (9, 'Статистика и эксперименты', 'отдельная статистика коротких, сравнение с нарезками', 'todo'),
    (10, 'Инструкция и страховка', 'JSON процессов, ВОССТАНОВЛЕНИЕ.md, тесты, копии', 'todo'),
]


class PresetError(ValueError):
    pass


def default_preset() -> dict:
    with open(PRESET_FILE, encoding='utf-8') as f:
        return json.load(f)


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
    if not errs and r.get('min_shot_s', 0) > r.get('max_shot_s', 99):
        errs.append('rules: min_shot_s больше max_shot_s')
    return errs


# ---------- пресеты: версии ----------

SHORT_DAY_FOLDER = '1pZuibWWIZow-UfDuDVSv1uO_iB7PoSQw'   # «📱 Короткие новости — записи» в «🎬 Конвейер» (создал Claude 18.12)
SHORT_DAY_STYLE = ('Главное за день за 2:50. Крючок — самая сильная новость. 4–5 сюжетов по 28–35 секунд: факты 15–20 с (цифры, кто, где, когда) '
                   'и мнение 8–12 с своими словами. Ничего не выдумывать. Короткие фразы, разговорный русский. Концовка: полный разбор — в длинном выпуске.')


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
    if not db.table_exists('studio_layout_presets'):
        return
    p = default_preset()
    if not db.q1('SELECT 1 AS x FROM studio_layout_presets WHERE workspace_id = %s AND name = %s', (ws, p['name'])):
        db.x('INSERT INTO studio_layout_presets (workspace_id, name, version, data, active, note, created_by) '
             'VALUES (%s, %s, 1, %s, TRUE, %s, %s) ON CONFLICT DO NOTHING',
             (ws, p['name'], json.dumps(p, ensure_ascii=False), 'первая версия: 6 шаблонов по плану 18.12', 'claude'))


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
    from . import directions
    dirs = [d for d in directions.list_(ws) if (d.get('format') or 'horizontal') == 'vertical']
    eps = []
    if dirs and db.table_exists('k_episodes'):
        eps = [{'id': r['id'], 'direction_id': r['direction_id'], 'mode': r['mode'], 'status': r['status'], 'title': r.get('title') or '',
                'created_at': r['created_at'].isoformat() if r.get('created_at') else None, 'preview_url': r.get('preview_url')}
               for r in db.q("SELECT id, direction_id, mode, status, created_at, preview_url, coalesce(script->>'title', '') AS title "
                             'FROM k_episodes WHERE direction_id = ANY(%s) ORDER BY created_at DESC LIMIT 20', ([d['id'] for d in dirs],))]
    return {'directions': dirs, 'presets': presets(ws), 'episodes': eps,
            'steps': [{'n': n, 'title': t, 'what': w, 'status': s} for n, t, w, s in STEPS],
            'layouts': {k: (default_preset()['layouts'][k].get('title'), default_preset()['layouts'][k].get('when')) for k in LAYOUTS}}
