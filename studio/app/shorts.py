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
    (8, 'Публикация (КН4)', 'процесс КН4 готов: кнопка «Опубликовать» у превью → YouTube Shorts (канал «Без сказок»), Facebook (страница новостей), Telegram (видео до 48 МБ в канал); Threads — никогда. Instagram Reels — после твоего дела 6. Ждёт твоего «включай»', 'wait'),
    (9, 'Статистика и эксперименты', 'отдельная статистика коротких, сравнение с нарезками', 'todo'),
    (10, 'Инструкция и страховка', 'JSON процессов КН1, КН3, КН4 в n8n/, docs/КОРОТКИЕ_НОВОСТИ/ВОССТАНОВЛЕНИЕ.md, тесты в CI, пресеты — в копии базы; заставка / «Радар» для коротких — придумываем вместе', 'work'),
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
                'created_at': r['created_at'].isoformat() if r.get('created_at') else None, 'preview_url': r.get('preview_url'),
                'youtube_id': r.get('youtube_id'), 'v': r.get('v') or {}, 'social': r.get('social') or {}}
               for r in db.q("SELECT id, direction_id, mode, status, created_at, preview_url, youtube_id, coalesce(script->>'title', '') AS title, "
                             "meta->'v_result' AS v, meta->'social' AS social "
                             'FROM k_episodes WHERE direction_id = ANY(%s) ORDER BY created_at DESC LIMIT 20', ([d['id'] for d in dirs],))]
    return {'directions': dirs, 'presets': presets(ws), 'episodes': eps,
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


def request_publish(eid: str, actor: str = 'owner', ws: str = config.WORKSPACE) -> dict:
    """«Опубликовать» у превью коротких: в очередь КН4. Без переключателя «Публикация одной кнопкой (КН4)» — ошибка словами."""
    ep, d = _vertical_ep(eid, ws)
    if str(d.get('fx_v_publish') or '').upper() != 'TRUE':
        raise ValueError('Публикация коротких выключена: включи «Публикация одной кнопкой (КН4)» у направления (и процесс КН4 в n8n)')
    if ep['status'] not in OK_TO_PUBLISH:
        raise ValueError(f'Опубликовать можно готовое превью (сейчас: {ep["status"]})')
    n = db.x("UPDATE k_episodes SET status = 'v_publish', updated_at = now(), meta = COALESCE(meta, '{}'::jsonb) || %s::jsonb "
             'WHERE id = %s AND status = ANY(%s)', (json.dumps({'v_publish_by': actor}), eid, list(OK_TO_PUBLISH)))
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
    title = str(s.get('yt_title') or s.get('title') or eid)[:250]
    desc = str(s.get('yt_description') or '').strip()
    body = desc.split('\n\n#')[0].strip() if desc else ''
    tags = ' '.join(t if t.startswith('#') else '#' + t for t in (str(d.get('hashtags') or '').split() + ['#' + x for x in (s.get('tags') or [])]))
    tags = ' '.join(dict.fromkeys(tags.split()))[:200]
    link = _long_link(s)
    out, patch = {}, {}
    if on('publish_facebook'):
        if m.get('fb_video_id'):
            out['facebook'] = {'ok': True, 'again': True, 'url': m.get('fb_url') or ''}
        else:
            text = '\n\n'.join(x for x in (body, ('▶️ Полный выпуск: ' + link) if link else '', tags) if x)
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
                r = _tg_video(eid, ws, pub_dir(ep['direction_id'], 'telegram', ws), title, body, link, tags)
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
