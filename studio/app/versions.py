"""Версии конвейера (03.12, просьба Алекса): «сейчас 48 источников и такие настройки — это версия 1; поменяли что-то —
версия 2; в любой момент откатиться и не потерять, что было».

Версия — снимок в базе (studio_versions):
- направления целиком (studio_directions: длительность, стиль, переключатели fx_*, публикация);
- источники (studio_sources: что собираем, группа, вес, включён ли);
- процессы n8n конвейера (К…, «Студия · …») — опубликованный граф каждого: узлы, связи, настройки (ключей в нём нет,
  n8n хранит их отдельно);
- версия кода Студии (коммит из version.txt).

Номера — v1, v2, … Первая версия появляется сама при первом запуске. Дальше новая — кнопкой «Зафиксировать версию»
или сама: если поменялись направления, источники, процессы К3–К6 (от них зависит ролик) или код и 30 минут больше
не менялись (в заметке — что изменилось). Выпуск относится к версии, которая действовала, когда он записан
(журнал studio_version_events), поэтому у каждой версии своя статистика: выпуски, просмотры YouTube, досмотр,
точность фактов и дубли (К9), цена.

«Вернуть настройки» — направления и источники становятся как в снимке: источники, которых в снимке нет, выключаются
(не удаляются), удалённые после снимка — добавляются обратно. Если сейчас настройки отличаются от действующей версии,
Студия сначала сама фиксирует их новой версией — возврат тоже можно отменить. Процессы n8n и код кнопка не трогает:
их возвращает Claude по просьбе (граф каждого процесса лежит в снимке, код — коммит в git).

В копию базы и в MCP снимки не идут: графы n8n большие, копия процессов n8n и так приходит по субботам.
"""
import datetime as dt
import decimal
import json
import logging
import threading
import time

from . import config, costs, db, n8n

log = logging.getLogger('studio.versions')

SRC_FIELDS = ('direction_id', 'type', 'url', 'name', 'site_url', 'weight', 'enabled', 'note', 'role')
DIR_KEEP = ('workspace_id', 'id', 'created_at', 'updated_at', 'updated_by')  # не сравниваем и не переносим при возврате
FP_SKIP = DIR_KEEP + ('sort',)        # порядок направлений в меню — не повод для новой версии
PIPELINE = ('К', 'K', 'Студия')        # имена процессов n8n конвейера (кириллица и латиница)
CONTENT = ('К3', 'К4', 'К5', 'К6', 'K3', 'K4', 'K5', 'K6', 'КН')  # КН1–КН4 — короткие новости (18.12, задача 68)  # от них зависит сам ролик — их смена = новая версия
SETTLE_SEC = 30 * 60                   # изменения «улеглись» — 30 минут без новых изменений
CHECK_SEC = 10 * 60                    # как часто смотреть, не поменялось ли что-то
KEEP_GRAPHS = 20                       # графы n8n храним у 20 последних версий «сама» и «перед возвратом»; первая и ручные — всегда
_lock = threading.Lock()
_seen: dict = {}                       # ws → {'fp': …, 'since': время первого отличия, 'last': время последнего изменения}

DIR_LABELS = {
    'enabled': 'Включено', 'name': 'Название', 'mode': 'Режим', 'sources_on': 'Собирать новости из источников',
    'inserts': 'Виды вставок', 'ai_images': 'Картинки ИИ', 'language': 'Язык', 'minutes': 'Длительность, мин',
    'words_per_min': 'Темп чтения', 'shorts': 'Шортсов', 'drive_folder_id': 'Папка на Диске', 'brand_color': 'Цвет фона',
    'accent_color': 'Цвет канала', 'logo_url': 'Логотип', 'style_prompt': 'Стиль сценария', 'publish_youtube': 'YouTube',
    'publish_telegram': 'Telegram вместе с YouTube', 'publish_tiktok': 'TikTok', 'youtube_privacy': 'Доступ на YouTube',
    'stock_sources': 'Сток', 'cut_pauses': 'Вырезать паузы', 'pause_cut_ms': 'Паузы длиннее, мс', 'pause_keep_ms': 'Оставлять от паузы, мс',
    'cut_retakes': 'Убирать дубли', 'publish_facebook': 'Facebook вместе с YouTube', 'publish_threads': 'Threads вместе с YouTube', 'publish_instagram': 'Instagram (Reels) вместе с YouTube',
    'hashtags': 'Хэштеги', 'delivery': 'Подача', 'publish_slots': 'Окна публикации', 'insert_brief': 'Бриф вставок',
    'host_on_camera': 'Ведущий в кадре', 'sort': 'Порядок', 'fx_sfx': 'Звуки монтажа', 'fx_bleep': 'Запикивать мат', 'fx_zoom': 'Наезды',
    'fx_denoise': 'Чистка голоса', 'fx_speedup': 'Ускорять ожидание ×3', 'fx_shorts_fit': 'Шортсы: экран целиком',
    'fx_long_inserts': 'Источники подольше', 'fx_cover': 'Обложка выпуска', 'fx_cover_pick': 'Обложка: лучшие фото', 'fx_fb_thumb': 'Обложка в Facebook', 'fx_fb_intro': 'Facebook: обложка первым кадром', 'fx_smart_anchors': 'Вставки по смыслу речи',
    'fx_clean_shots': 'Чистые скрины', 'fx_pip_docs': 'Ведущий в окошке на документах', 'fx_pip_mix': 'Ведущий в окошке 60/40', 'fx_soft_cuts': 'Мягкие склейки', 'fx_exit': 'Уход вставки',
    'fx_locator_map': 'Карта-локатор', 'fx_map_route': 'Карта удара с расстоянием', 'fx_live_media': 'Больше живых кадров', 'fx_read_time': 'Длина по времени чтения', 'fx_smart_inserts': 'Вставки по смыслу',
    'fx_own_opinion': 'Мнение своими словами', 'fx_speech_report': 'Разбор речи',
    'fx_file_check': 'Проверка файла', 'fx_smart_sources': 'Умный отбор источников',
    'fx_yt_captions': 'Субтитры на YouTube', 'fx_yt_open_long': 'Длинный выпуск открывается сам', 'fx_ai_label': 'Отметка «ИИ-контент»',
    'fx_anchor_order': 'Вставки по месту в тексте', 'fx_fast_redo': 'Пересборка по кускам', 'fx_precheck': 'Проверка вставок до записи', 'fx_cold_open': 'Холодное открытие', 'fx_align': 'Сквозное выравнивание', 'fx_max_host': 'Не дольше 30 с в кадре', 'fx_keyterms': 'Словарь названий', 'fx_stinger': 'Заставка «Радар»', 'fx_hop': '«Перелёт» между темами', 'fx_smart_sound': 'Умный звук: под голосом тише, в паузе громче', 'fx_scenes': 'Сцены по словам', 'fx_scene_dir': 'Режиссёр сцен', 'fx_doubts': 'Экран сомнительных вставок', 'fx_voice_opinion': 'Мнение голосом', 'fx_stinger_gap': '«Радар» без паузы', 'fx_live': 'Ход выпуска в Студии', 'fx_tidy': 'Уборка после публикации', 'fx_multicam': 'Ноутбук + телефон', 'fx_keyguard': 'Замазывать ключи', 'fx_memory': 'Память выпусков', 'fx_echelon': 'Второй эшелон', 'fx_cover_rotation': 'Обложка: разные шаблоны', 'fx_cover_v2': 'Обложка v2: фото, лица, крупный текст', 'fx_cover_mix': 'Обложки по очереди: 6 видов', 'fx_cover_story': 'Фото обложки — из своей новости', 'fx_corner': 'Ведущий крупно, вставка в углу', 'fx_script_align': 'Дубли по сценарию', 'fx_threads_hook': 'Threads: цепляющая цепочка', 'fx_audio_master': 'Звук: −14 LUFS без хрипа', 'fx_day_thought': 'Подача: мысль дня и заголовок-формула', 'fx_len_test': 'Тест длины: ≈ 12 мин через выпуск', 'fx_open_event': 'Открывать событием', 'fx_short_main': 'Первый шортс — о главной новости', 'fx_open_fast': 'Сразу первая новость', 'fx_title_first': 'Заголовок — из трёх первых новостей', 'fx_say_marks': 'Ударения у трудных имён', 'fx_open_ab': 'Начало по образцу А / Б', 'fx_say_round': 'Дробные числа — круглыми', 'fx_ask': 'Вопрос зрителю', 'fx_first40': 'Картинка с первой секунды', 'fx_shorts_out': 'Открытый шортс — на Facebook и в Threads', 'fx_avto': 'Ролики с телефона («Автоматизация»)', 'fx_no_repeat': 'Без повторов и воды', 'fx_plan_py': 'План монтажа в коде', 'fx_ear': 'Слух: склейки и оговорки по звуку', 'fx_resume': 'Сбой повторяет один шаг', 'fx_yt_deep': 'Статистика YouTube: CTR, удержание, трафик',
    'fx_month_stats': 'Месячная статистика: фон дня и эксперименты',
    'fx_alerts': 'Алерты в Telegram', 'fx_early_stats': 'Просмотры первых суток', 'fx_retake_window': 'Дубли: перечитка до 5 предложений', 'fx_hidden_pauses': 'Запинки внутри слова (по звуку)', 'fx_local_asr': 'Точные слова (GigaAM на сервере)', 'fx_asr_reuse': 'Расшифровка у прошлого номера', 'fx_stinger_quiet': 'Тишина под «Радаром»', 'fx_review_reel': 'Нарезка мест для проверки', 'fx_insert_fix': 'Ремонт вставок до записи', 'fx_live_video': 'Живое видео', 'fx_media': 'Медиатека: паспорта и люди', 'fx_ins_look': 'Новый вид вставок', 'fx_short_inserts': 'Вставки в шортсах', 'fx_sub_fix': 'Субтитры по сценарию', 'fx_factory_py': 'Фабрика вставок в Студии', 'fx_script_py': 'Сценарий пишет Студия', 'fx_chunk_by_cuts': 'Куски по склейкам записи', 'fx_render_par': 'Быстрая сборка', 'fx_skip_story': 'Пропустил сюжет — без его вставок', 'fx_short_chunks': 'Куски по 2 минуты', 'fx_auto_report': 'Месячный отчёт сам', 'fx_retention_plus': 'Удержание подробно', 'fx_video_review': 'Разбор видео по смыслу', 'fx_comments': 'Комментарии, Facebook и Threads подробно', 'fx_tg_stats': 'Telegram подробно и воронка', 'fx_competitors': 'Чужие каналы', 'fx_words': 'Слова и упаковка', 'fx_bot_stats': 'Статистика в боте', 'fx_pulse': 'Пульс выпуска: 16:00 и 17:00',
    'format': 'Формат', 'v_seconds': 'Длина короткого ролика, с', 'v_preset': 'Пресет раскладок кадра',
    'fx_v_script': 'Короткие: сценарий сам (КН1)', 'fx_v_inserts': 'Короткие: вставки 9:16 (КН2)', 'fx_v_montage': 'Короткие: монтаж из папки (КН3)',
    'fx_v_publish': 'Короткие: публикация одной кнопкой (КН4)', 'fx_v_word_hl': 'Короткие: подсветка слова в субтитрах', 'fx_v_plates': 'Короткие: плашка сюжета, счётчик, логотип',
    'fx_v_transitions': 'Короткие: мягкие переходы на вставки', 'fx_v_len_check': 'Короткие: проверка длины', 'fx_v_face': 'Короткие: кадр по лицу', 'fx_v_route': 'Короткие: перепутал папку — разберётся сама', 'fx_v_intro': 'Короткие: заставка', 'fx_v_go': 'Короткие: счёт переходов в длинный (/go/)'}
TYPE_LABELS = {'telegram': 'Telegram', 'rss': 'сайты (RSS)', 'youtube': 'YouTube'}


# ---------- снимок ----------

def _plain(v):
    """Значение из базы → то, что ложится в JSON (даты строкой, Decimal числом)."""
    if isinstance(v, (dt.datetime, dt.date)):
        return v.isoformat()
    if isinstance(v, decimal.Decimal):
        return float(v)
    return v


def _row(r: dict) -> dict:
    return {k: _plain(v) for k, v in r.items()}


def _directions(ws: str) -> list:
    return [_row(r) for r in db.q('SELECT * FROM studio_directions WHERE workspace_id = %s ORDER BY sort, created_at, id', (ws,))]


def _sources(ws: str) -> list:
    return [_row(r) for r in db.q('SELECT id, ' + ', '.join(SRC_FIELDS) + ' FROM studio_sources WHERE workspace_id = %s ORDER BY id', (ws,))]


def _pipeline(name: str) -> bool:
    return str(name or '').startswith(PIPELINE)


def _content(name: str) -> bool:
    return str(name or '').startswith(CONTENT)


def _heads() -> list | None:
    """Процессы n8n конвейера: id, имя, включён ли, версия опубликованного графа. n8n недоступен — None."""
    if not n8n.enabled():
        return None
    try:
        return [h for h in n8n.heads() if _pipeline(h['name'])]
    except n8n.N8nError as e:
        log.info('версии: n8n не ответил: %s', e)
        return None


def _graphs(heads: list | None) -> dict:
    """Опубликованные графы процессов конвейера — для возврата процессов Claude по просьбе."""
    if heads is None:
        return {'error': 'n8n не ответил — процессы в этот снимок не попали'}
    out = []
    for h in heads:
        try:
            w = n8n.workflow(h['id'])
        except n8n.N8nError as e:
            out.append({**h, 'error': str(e)[:200]})
            continue
        av = w.get('activeVersion') if isinstance(w.get('activeVersion'), dict) else {}
        out.append({**h, 'nodes': av.get('nodes') or w.get('nodes') or [], 'connections': av.get('connections') or w.get('connections') or {},
                    'settings': w.get('settings') or {}})
    return {'workflows': out}


def _fp(dirs: list, srcs: list, heads: list | None, code: dict) -> dict:
    """Отпечаток того, от чего зависит ролик: по нему видно, что что-то поменялось."""
    return {
        'd': {d['id']: {k: d.get(k) for k in sorted(d) if k not in FP_SKIP} for d in dirs},
        's': sorted([[s['direction_id'], s['type'], s['url'], s['name'], int(s.get('weight') or 1), bool(s['enabled']), s.get('role') or '']
                     for s in srcs]),
        'w': None if heads is None else {h['id']: [h['name'], h['v']] for h in heads if _content(h['name'])},
        'c': code.get('commit') or '',
    }


def _same(a: dict | None, b: dict | None) -> bool:
    if not a or not b:
        return False
    keys = ['d', 's', 'c'] + (['w'] if a.get('w') is not None and b.get('w') is not None else [])
    return all(json.dumps(a.get(k), sort_keys=True, ensure_ascii=False) == json.dumps(b.get(k), sort_keys=True, ensure_ascii=False) for k in keys)


def _summary(dirs: list, srcs: list, heads: list | None, code: dict) -> dict:
    on = [s for s in srcs if s.get('enabled')]
    by_type, by_role = {}, {}
    for s in on:
        by_type[s['type']] = by_type.get(s['type'], 0) + 1
        r = s.get('role') or 'без группы'
        by_role[r] = by_role.get(r, 0) + 1
    return {
        'sources_on': len(on), 'sources_total': len(srcs), 'by_type': by_type, 'by_role': by_role,
        'directions': [{'id': d['id'], 'name': d.get('name') or d['id'], 'enabled': d.get('enabled') == 'TRUE',
                        'flags_on': [DIR_LABELS.get(k, k) for k in sorted(d) if k.startswith('fx_') and d.get(k) == 'TRUE']} for d in dirs],
        'n8n': None if heads is None else {'count': len(heads), 'content': sorted(h['name'] for h in heads if _content(h['name']))},
        'code': code,
    }


def _plural(n: int, one: str, few: str, many: str) -> str:
    m10, m100 = n % 10, n % 100
    return one if m10 == 1 and m100 != 11 else few if 2 <= m10 <= 4 and not 12 <= m100 <= 14 else many


def _short(v, n: int = 60) -> str:
    s = '—' if v in (None, '') else ('вкл' if v == 'TRUE' else 'выкл' if v == 'FALSE' else str(v))
    return s if len(s) <= n else s[:n - 1] + '…'


def diff(a: dict, b: dict) -> list:
    """Что изменилось от отпечатка a к b — строками для человека (без ключей и ссылок на папки)."""
    out = []
    da, db_ = a.get('d') or {}, b.get('d') or {}
    for did in sorted(set(da) | set(db_)):
        if did not in da:
            out.append(f'Новое направление «{db_[did].get("name") or did}»')
            continue
        if did not in db_:
            out.append(f'Направления «{da[did].get("name") or did}» больше нет')
            continue
        ch = []
        for k in sorted(set(da[did]) | set(db_[did])):
            x, y = da[did].get(k), db_[did].get(k)
            if x != y and k != 'sort':
                lab = DIR_LABELS.get(k, k)
                ch.append(f'{lab}: изменено' if k in ('style_prompt', 'insert_brief', 'drive_folder_id', 'inserts', 'stock_sources')
                          else f'{lab}: {_short(x)} → {_short(y)}')
        if ch:
            out.append(f'«{db_[did].get("name") or did}»: ' + '; '.join(ch[:12]) + (f' и ещё {len(ch) - 12}' if len(ch) > 12 else ''))
    sa = {(s[0], s[1], s[2]): s for s in a.get('s') or []}
    sb = {(s[0], s[1], s[2]): s for s in b.get('s') or []}
    on_a = {k for k, s in sa.items() if s[5]}
    on_b = {k for k, s in sb.items() if s[5]}
    added = [sb[k][3] for k in sorted(on_b - on_a)]
    gone = [sa[k][3] for k in sorted(on_a - on_b)]
    if added:
        out.append(f'Источников включено +{len(added)}: ' + ', '.join(added[:6]) + ('…' if len(added) > 6 else ''))
    if gone:
        out.append(f'Источников выключено или удалено −{len(gone)}: ' + ', '.join(gone[:6]) + ('…' if len(gone) > 6 else ''))
    regroup = [sb[k][3] for k in sorted(on_a & on_b) if (sa[k][6], sa[k][4], sa[k][3]) != (sb[k][6], sb[k][4], sb[k][3])]
    if regroup:
        out.append(f'Источников с другой группой, весом или именем: {len(regroup)}')
    wa, wb = a.get('w'), b.get('w')
    if wa is not None and wb is not None:
        ch = sorted({(wb.get(i) or wa.get(i))[0] for i in set(wa) | set(wb) if wa.get(i) != wb.get(i)})
        if ch:
            out.append('Процессы n8n: ' + ', '.join(ch))
    if (a.get('c') or '') != (b.get('c') or ''):
        out.append(f'Код Студии: {a.get("c") or "—"} → {b.get("c") or "—"}')
    return out


def _state(ws: str, with_graphs: bool = False) -> dict:
    dirs, srcs, code = _directions(ws), _sources(ws), config.version()
    heads = _heads()
    st = {'dirs': dirs, 'srcs': srcs, 'heads': heads, 'code': code, 'fp': _fp(dirs, srcs, heads, code)}
    if with_graphs:
        st['graphs'] = _graphs(heads)
    return st


def _active(ws: str) -> dict | None:
    """Действующая версия: последнее событие журнала (создание или возврат)."""
    return db.q1('SELECT v.id, v.num, v.name, v.fp FROM studio_version_events e JOIN studio_versions v ON v.id = e.version_id '
                 'WHERE e.workspace_id = %s ORDER BY e.at DESC, e.id DESC LIMIT 1', (ws,))


def snapshot(note: str = '', actor: str = 'studio', kind: str = 'manual', since=None, ws: str = config.WORKSPACE, st: dict | None = None) -> dict:
    """Зафиксировать текущее состояние новой версией (vN) и сделать её действующей с момента since (по умолчанию — сейчас)."""
    with _lock:
        if st is None or 'graphs' not in st:
            st = _state(ws, with_graphs=True)
        act = _active(ws)
        changes = diff(act['fp'] or {}, st['fp']) if act else []
        num = (db.q1('SELECT coalesce(max(num), 0) + 1 AS n FROM studio_versions WHERE workspace_id = %s', (ws,)) or {}).get('n') or 1
        summary = dict(_summary(st['dirs'], st['srcs'], st['heads'], st['code']), changes=changes, base=act['name'] if act else None)
        r = db.q1('INSERT INTO studio_versions (workspace_id, num, name, note, kind, created_by, code, fp, summary, directions, sources, n8n) '
                  'VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id, created_at',
                  (ws, num, f'v{num}', str(note or '')[:300], kind, actor, db.Jsonb(st['code']), db.Jsonb(st['fp']), db.Jsonb(summary),
                   db.Jsonb(st['dirs']), db.Jsonb(st['srcs']), db.Jsonb(st['graphs'])))
        at = since if since and since <= r['created_at'] else r['created_at']
        db.x('INSERT INTO studio_version_events (workspace_id, version_id, kind, at, actor) VALUES (%s, %s, %s, %s, %s)',
             (ws, r['id'], 'start', at, actor))
        db.x("UPDATE studio_versions SET n8n = '{\"pruned\": true}'::jsonb WHERE workspace_id = %s AND kind IN ('auto', 'backup') "
             "AND num <= %s AND NOT (coalesce(n8n, '{}'::jsonb) ? 'pruned')", (ws, num - KEEP_GRAPHS))
        _seen.pop(ws, None)
    db.audit(actor, 'version.create', {'version': f'v{num}', 'kind': kind, 'changes': changes[:10]}, ws)
    log.info('версия v%s (%s): %s', num, kind, '; '.join(changes[:5]) or 'первая')
    return {'id': r['id'], 'num': num, 'name': f'v{num}', 'created_at': r['created_at'].isoformat(), 'changes': changes, 'summary': summary}


# ---------- возврат ----------

def restore(vid: int, actor: str = 'studio', ws: str = config.WORKSPACE) -> dict:
    """Вернуть направления и источники версии vid. Источники не удаляются: лишние выключаются, пропавшие добавляются."""
    v = db.q1('SELECT id, num, name, fp, directions, sources FROM studio_versions WHERE workspace_id = %s AND id = %s', (ws, int(vid)))
    if not v:
        raise LookupError('Нет такой версии')
    st = _state(ws)
    act = _active(ws)
    backup = None
    if not act or not _same(act['fp'], st['fp']):  # сейчас не то, что в действующей версии — сначала зафиксировать
        st['graphs'] = _graphs(st['heads'])
        backup = snapshot(f'сохранено перед возвратом к {v["name"]}', actor, 'backup', ws=ws, st=st)['name']
    if _same(v['fp'], st['fp']):
        return {'ok': True, 'name': v['name'], 'nothing': True, 'backup': backup, 'directions': 0, 'sources': {}}
    rep = {'directions': 0, 'sources': {'enabled': 0, 'disabled': 0, 'restored': 0, 'changed': 0}}
    with _lock:
        cols = {r['column_name'] for r in db.q("SELECT column_name FROM information_schema.columns WHERE table_name = 'studio_directions'")}
        for d in v['directions'] or []:
            keys = [k for k in d if k in cols and k not in DIR_KEEP]
            if not keys:
                continue
            n = db.x(f'UPDATE studio_directions SET {", ".join(k + " = %s" for k in keys)}, updated_at = now(), updated_by = %s '
                     'WHERE workspace_id = %s AND id = %s', (*[d[k] for k in keys], f'возврат к {v["name"]}', ws, d['id']))
            rep['directions'] += n
        old = {(s['direction_id'], s['type'], s['url']): s for s in v['sources'] or []}
        cur = {(s['direction_id'], s['type'], s['url']): s for s in _sources(ws)}
        for key, s in old.items():
            c = cur.get(key)
            if not c:
                db.x('INSERT INTO studio_sources (workspace_id, direction_id, type, url, name, site_url, weight, enabled, note, role, created_by) '
                     'VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (workspace_id, direction_id, type, url) DO NOTHING',
                     (ws, s['direction_id'], s['type'], s['url'], s['name'], s.get('site_url'), s.get('weight') or 1, bool(s['enabled']),
                      s.get('note'), s.get('role'), f'возврат к {v["name"]}'))
                rep['sources']['restored'] += 1
                continue
            fields = ('name', 'site_url', 'weight', 'enabled', 'note', 'role')
            if any(c.get(f) != s.get(f) for f in fields):
                if bool(c['enabled']) != bool(s['enabled']):
                    rep['sources']['enabled' if s['enabled'] else 'disabled'] += 1
                else:
                    rep['sources']['changed'] += 1
                db.x('UPDATE studio_sources SET name = %s, site_url = %s, weight = %s, enabled = %s, note = %s, role = %s, updated_at = now() '
                     'WHERE id = %s', (s['name'], s.get('site_url'), s.get('weight') or 1, bool(s['enabled']), s.get('note'), s.get('role'), c['id']))
        for key, c in cur.items():
            if key not in old and c['enabled']:
                db.x('UPDATE studio_sources SET enabled = FALSE, updated_at = now() WHERE id = %s', (c['id'],))
                rep['sources']['disabled'] += 1
        db.x('INSERT INTO studio_version_events (workspace_id, version_id, kind, actor) VALUES (%s, %s, %s, %s)', (ws, v['id'], 'restore', actor))
        _seen.pop(ws, None)
    left = diff(v['fp'], _state(ws)['fp'])
    db.audit(actor, 'version.restore', {'version': v['name'], 'backup': backup, **rep, 'not_restored': left[:10]}, ws)
    return {'ok': True, 'name': v['name'], 'backup': backup, **rep, 'not_restored': left}


# ---------- список и статистика по версиям ----------

def _f(v):
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def _avg(vals: list):
    vals = [x for x in vals if x is not None]
    return round(sum(vals) / len(vals), 2) if vals else None


def _episodes(ws: str) -> list:
    if not db.table_exists('k_episodes'):
        return []
    rows = db.q("""SELECT e.id, e.direction_id, e.status, e.created_at, e.youtube_id, e.meta->>'script_id' AS script_id,
                          st.views AS yt_views, (st.extra->>'avg_pct') AS yt_avg_pct, (st.extra->>'ctr') AS yt_ctr,
                          sp.facts_pct, sp.retakes_per_min
                   FROM k_episodes e
                   LEFT JOIN studio_stats st ON st.workspace_id = %s AND st.episode_id = e.id AND st.platform = 'youtube'
                   LEFT JOIN studio_speech sp ON sp.episode_id = e.id
                   WHERE e.mode NOT IN ('sources', 'topic', 'base') AND coalesce(e.status, '') NOT IN ('superseded', 'cancelled')
                   ORDER BY e.created_at""", (ws,))
    ids = [r['id'] for r in rows] + [r['script_id'] for r in rows if r.get('script_id')]
    cm = costs.episode_costs(ids) if ids else {}
    for r in rows:
        r['cost'] = round(cm.get(r['id'], 0) + (cm.get(r['script_id'], 0) if r.get('script_id') else 0), 3)
    return rows


def _stats(eps: list) -> dict:
    pub = [e for e in eps if e['status'] in ('published', 'partial')]
    return {
        'episodes': len(eps), 'published': len(pub),
        'yt_views_avg': _avg([_f(e['yt_views']) for e in pub if e.get('youtube_id')]),
        'yt_avg_pct': _avg([_f(e['yt_avg_pct']) for e in pub]),
        'yt_ctr': _avg([_f(e['yt_ctr']) for e in pub]),
        'facts_pct': _avg([_f(e['facts_pct']) for e in eps]),
        'retakes_per_min': _avg([_f(e['retakes_per_min']) for e in eps]),
        'cost_avg': _avg([e['cost'] for e in eps if e['cost']]),
    }


def overview(ws: str = config.WORKSPACE) -> dict:
    """Версии (новые сверху) со статистикой выпусков и что изменилось с действующей версии."""
    vers = db.q('SELECT id, num, name, note, kind, created_at, created_by, code, summary FROM studio_versions '
                'WHERE workspace_id = %s ORDER BY num DESC', (ws,))
    events = db.q('SELECT version_id, kind, at, actor FROM studio_version_events WHERE workspace_id = %s ORDER BY at, id', (ws,))
    eps = _episodes(ws)
    by: dict = {}
    before = []
    for e in eps:
        t = e['created_at']
        cur = None
        for ev in events:
            if ev['at'] <= t:
                cur = ev['version_id']
            else:
                break
        (by.setdefault(cur, []) if cur else before).append(e)
    act = _active(ws)
    st = _state(ws)
    drift = diff(act['fp'] or {}, st['fp']) if act and not _same(act['fp'], st['fp']) else []
    out = []
    for v in vers:
        evs = [{'kind': ev['kind'], 'at': ev['at'].isoformat(), 'actor': ev['actor']} for ev in events if ev['version_id'] == v['id']]
        out.append({'id': v['id'], 'num': v['num'], 'name': v['name'], 'note': v['note'], 'kind': v['kind'],
                    'created_at': v['created_at'].isoformat(), 'created_by': v['created_by'], 'code': v['code'] or {},
                    'summary': v['summary'] or {}, 'active': bool(act and act['id'] == v['id']), 'events': evs,
                    'stats': _stats(by.get(v['id'], []))})
    seen = _seen.get(ws) or {}
    return {'versions': out, 'active': act['name'] if act else None, 'drift': drift,
            'drift_since': seen['since'].isoformat() if seen.get('since') else None,
            'before': _stats(before), 'settle_min': SETTLE_SEC // 60}


def details(vid: int, ws: str = config.WORKSPACE) -> dict:
    """Одна версия: сводка, что в ней отличается от того, что сейчас, и список процессов n8n (без графов)."""
    v = db.q1('SELECT id, num, name, note, kind, created_at, created_by, code, fp, summary, n8n FROM studio_versions '
              'WHERE workspace_id = %s AND id = %s', (ws, int(vid)))
    if not v:
        raise LookupError('Нет такой версии')
    st = _state(ws)
    wfs = [{'name': w.get('name'), 'active': w.get('active'), 'v': w.get('v'), 'nodes': len(w.get('nodes') or []), 'error': w.get('error')}
           for w in (v['n8n'] or {}).get('workflows') or []]
    return {'id': v['id'], 'name': v['name'], 'note': v['note'], 'kind': v['kind'], 'created_at': v['created_at'].isoformat(),
            'code': v['code'] or {}, 'summary': v['summary'] or {}, 'since_then': diff(v['fp'] or {}, st['fp']),
            'same_as_now': _same(v['fp'], st['fp']), 'n8n': wfs,
            'n8n_error': 'графы процессов этой версии очищены (храним у 20 последних)' if (v['n8n'] or {}).get('pruned') else (v['n8n'] or {}).get('error')}


def workflow_of(version: str, workflow: str, ws: str = config.WORKSPACE) -> dict:
    """Граф одного процесса n8n из снимка версии (для возврата процесса через n8n по просьбе)."""
    name = str(version or '').strip().lower().lstrip('v')
    if not name.isdigit():
        raise ValueError('Версия — как «v1»')
    v = db.q1('SELECT name, created_at, n8n FROM studio_versions WHERE workspace_id = %s AND num = %s', (ws, int(name)))
    if not v:
        raise LookupError('Нет такой версии')
    wfs = (v['n8n'] or {}).get('workflows') or []
    q = str(workflow or '').strip().lower()
    hit = [w for w in wfs if q and q in str(w.get('name') or '').lower()]
    if not hit:
        raise LookupError('В снимке нет такого процесса. Есть: ' + ', '.join(str(w.get('name')) for w in wfs)[:600] +
                          ('' if wfs else ' (процессы в этот снимок не попали или уже очищены)'))
    if len(hit) > 1:
        raise ValueError('Подходит несколько процессов: ' + ', '.join(w['name'] for w in hit) + ' — уточни имя')
    w = hit[0]
    return {'version': v['name'], 'created_at': v['created_at'].isoformat(), 'id': w.get('id'), 'name': w.get('name'), 'active': w.get('active'),
            'version_id': w.get('v'), 'nodes': w.get('nodes') or [], 'connections': w.get('connections') or {}, 'settings': w.get('settings') or {}}


# ---------- сама: первая версия и новые после изменений ----------

def check(ws: str = config.WORKSPACE, now: float | None = None) -> dict | None:
    """Раз в 10 минут: нет версий — сделать v1; поменялось и 30 минут не менялось — новая версия (заметка — что изменилось)."""
    now = time.time() if now is None else now
    if not db.q1('SELECT 1 AS x FROM studio_versions WHERE workspace_id = %s LIMIT 1', (ws,)):
        src = (db.q1('SELECT count(*) FILTER (WHERE enabled) AS n FROM studio_sources WHERE workspace_id = %s', (ws,)) or {}).get('n') or 0
        return snapshot(f'первая версия: {src} {_plural(src, "источник", "источника", "источников")} и настройки '
                        f'на {dt.date.today().strftime("%d.%m.%Y")}', 'studio', 'first', ws=ws)
    act = _active(ws)
    st = _state(ws)
    if act and _same(act['fp'], st['fp']):
        _seen.pop(ws, None)
        return None
    seen = _seen.get(ws)
    if seen is None or not _same(seen['fp'], st['fp']):  # новое изменение — ждём, пока уляжется
        _seen[ws] = {'fp': st['fp'], 'since': (seen or {}).get('since') or dt.datetime.now(dt.timezone.utc), 'last': now}
        return None
    if now - seen['last'] < SETTLE_SEC:
        return None
    changes = diff(act['fp'] or {}, st['fp']) if act else []
    return snapshot('' if changes else 'изменились настройки', 'studio', 'auto', since=seen['since'], ws=ws)


def loop() -> None:
    time.sleep(120)
    while True:
        try:
            check()
        except Exception as e:  # версии не должны ничего ронять
            log.warning('версии: %s', e)
        time.sleep(CHECK_SEC)
