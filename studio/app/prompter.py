"""Суфлёр: сценарии конвейера и свои тексты для чтения с экрана.

Плеер получает текст уже разобранным на блоки, одинаково для сценария и своего текста:
  {"type": "section", "text": "Заголовок"}                 — раздел (по ним прыгают, перед ним — пауза)
  {"type": "para", "items": ["слово", "слово", {...}, ...]} — абзац: строки — слова, объекты — метки:
      {"ins": "3", "kind": "map"}          — здесь появится вставка (сценарии конвейера)
      {"pause": 1.5}                       — пауза: в своём тексте пишется «//»
      {"short": 1, "title": "…"}          — здесь начинается шортс № 1
      {"short_end": 1}                     — здесь он кончается
  {"type": "opinion", "theses": ["тезис", ...], "short": 2, "title": "…"} — мнение «своими словами» (03.12, fx_own_opinion):
      тезисы-подсказки, ведущий говорит их своими словами; short — весь блок идёт шортсом № 2
      voice: true — вместо тезисов слова ведущего из голосового боту (05.12, fx_voice_opinion; К2 пишет в meta.voice_op),
      plan — прежние тезисы
Разметка своего текста: «# Заголовок» — раздел, пустая строка — новый абзац, «//» — пауза, «> тезис» — мнение своими словами.
"""
import re

from . import db, say, services

WPM = 130          # слов в минуту по умолчанию — как words_per_min в настройках направления
PAUSE_SEC = 1.5    # «//»
OP_SEC = 17        # тезис мнения ведущий раскрывает своими словами примерно за 15–20 с (так же считает К3)
MAX_TEXT = 200_000
SCRIPT_MODES = services.SCRIPT_MODES
_MARK = re.compile(r'\[(\d+)\]')
_NORM = re.compile(r'[^0-9a-zа-яёіїєґ]+')


def _iso(v):
    return v.isoformat() if hasattr(v, 'isoformat') else v


def _norm(word: str) -> str:
    return _NORM.sub('', str(word).lower().replace('ё', 'е'))


def _words(text: str) -> list:
    return [w for w in str(text or '').split() if w]


def count_words(blocks: list) -> int:
    """Слова, которые читаются с экрана. Тезисы мнения не в счёт: их говорят своими словами."""
    return sum(1 for b in blocks if b['type'] == 'para' for it in b['items'] if isinstance(it, str))


def count_theses(blocks: list) -> int:
    return sum(len(b.get('theses') or []) for b in blocks if b['type'] == 'opinion')


def opinion_of(seg) -> list:
    """Тезисы мнения сюжета (segments[].opinion): строки без меток вставок, пусто — мнения нет."""
    op = seg.get('opinion') if isinstance(seg, dict) else None
    if not isinstance(op, list):
        return []
    return [t for t in (_MARK.sub('', str(x or '')).strip() for x in op) if t][:6]


# ---------- свой текст → блоки ----------
def parse_text(body: str) -> list:
    blocks, para = [], []

    def flush():
        if para:
            blocks.append({'type': 'para', 'items': para.copy()})
            para.clear()

    for line in str(body or '').replace('\r\n', '\n').split('\n'):
        s = line.strip()
        if not s:
            flush()
            continue
        if s.startswith('#'):
            flush()
            title = s.lstrip('#').strip()
            if title:
                blocks.append({'type': 'section', 'text': title[:200]})
            continue
        if s.startswith('>'):  # «> тезис» — мнение своими словами: подряд идущие тезисы — один блок
            flush()
            th = s.lstrip('>').strip()
            if th:
                if blocks and blocks[-1]['type'] == 'opinion':
                    blocks[-1]['theses'].append(th[:300])
                else:
                    blocks.append({'type': 'opinion', 'theses': [th[:300]]})
            continue
        for tok in s.split():
            if re.fullmatch(r'/{2,}', tok):
                para.append({'pause': PAUSE_SEC * (2 if len(tok) > 2 else 1)})
            elif tok.endswith('//') and len(tok) > 2:  # «слово//» — пауза сразу после слова
                para.append(tok.rstrip('/'))
                para.append({'pause': PAUSE_SEC})
            else:
                para.append(tok)
    flush()
    return blocks


# ---------- сценарий конвейера → блоки ----------
def _find(seq: list, anchor: str, start: int = 0) -> int:
    """Где в списке нормализованных слов начинается якорь (первые/последние слова фрагмента). -1 — не нашли."""
    a = [w for w in (_norm(x) for x in _words(anchor)) if w]
    if not a:
        return -1
    for size in (len(a), 4, 3):  # не нашли целиком — пробуем по первым словам якоря
        part = a[:size]
        if len(part) < min(3, len(a)):
            break
        for i in range(max(0, start), len(seq) - len(part) + 1):
            if seq[i:i + len(part)] == part:
                return i
    return -1


SOURCE_KINDS = ('screenshot', 'source_media', 'card')  # вставки, где на экране материал источника с его названием


def _host(url: str) -> str:
    m = re.match(r'^https?://(?:www\.|m\.)?([^/?#:]+)', str(url or ''), re.I)
    return m.group(1).lower() if m else ''


def insert_cue(it: dict) -> tuple:
    """Что увидит зритель на месте метки — коротко для суфлёра («скрин · Reuters») и подробнее для подсказки.
    Третье значение — это материал источника (выделяем цветом: здесь можно назвать источник вслух)."""
    k = str(it.get('kind') or '')
    src = str(it.get('source_name') or '').strip() or _host(it.get('source_url') or it.get('media_url') or '')
    lab = str(it.get('label') or '').strip()
    q = str(it.get('quote') or '').strip()
    title = str(it.get('source_title') or '').strip()
    with_src = lambda word: word + (' · ' + src if src else '')  # noqa: E731
    cue, det = {
        'screenshot': (with_src('скрин'), q or title),
        'source_media': (with_src('фото/видео'), title),
        'card': (with_src('статья'), title or lab),
        'quote': ('цитата' + (' · ' + lab if lab else ''), q),
        'number': ('цифра · ' + str(it.get('number') or '').strip(), lab),
        'map': ('карта · ' + str(it.get('place') or '').strip(), ''),
        'diagram': ('схема' + (' · ' + lab if lab else ''), '; '.join(str(x) for x in (it.get('diagram') or []))),
        'stock': ('видео-иллюстрация', ''),
        'wikimedia': ('архивное фото', ''),
        'ai_image': ('картинка ИИ', ''),
        'icon': ('карточка · ' + lab, str(it.get('sub') or '')),
        'lower': ('плашка · ' + lab, str(it.get('sub') or '')),
        'callout': ('надпись · ' + lab, str(it.get('sub') or '')),
    }.get(k, ('вставка', ''))
    return cue.strip(' ·')[:40], det[:220], k in SOURCE_KINDS


def voice_lines(text: str) -> list:
    """Мнение из голосового → строки по предложениям (как тезисы, чтобы читалось с экрана)."""
    t = ' '.join(str(text or '').split())
    if not t:
        return []
    parts = [x.strip() for x in re.split(r'(?<=[.!?…])\s+', t) if x.strip()]
    return parts[:40]


# Whisper на тишине и в конце записи иногда дописывает подписи из обучающих субтитров — убираем
_HALLU = re.compile(r'(?:субтитры|редактор субтитров|корректор)\s+(?:сделал|создавал|подготовил)\b[^.!?]*$|продолжение следует\.*\s*$', re.I)
SKIP = '\x00skip'   # мнение темы пропущено: блока мнения в суфлёре нет


def voice_of(meta) -> dict:
    """Мнения из голосовых: номер сюжета → текст как сказан (raw, без чистки «ну/э» — просьба Алекса 05.12) или SKIP.
    meta.voice_op пишет К2 «Пульт»; skip — тема без мнения (ставит Студия)."""
    vo = (meta or {}).get('voice_op') if isinstance(meta, dict) else None
    out = {}
    for k, v in (vo or {}).items() if isinstance(vo, dict) else []:
        if not isinstance(v, dict):
            continue
        txt = ' '.join(str(v.get('raw') or v.get('text') or '').split())
        txt = _HALLU.sub('', txt).strip()
        try:
            if v.get('skip'):
                out[int(k)] = SKIP
            elif txt:
                out[int(k)] = txt
        except (TypeError, ValueError):
            continue
    return out


def set_voice_skip(eid: str, si: int, skip: bool = True) -> dict:
    """Убрать мнение темы из суфлёра (или вернуть): meta.voice_op[si].skip."""
    r = db.q1("SELECT id, script FROM k_episodes WHERE id = %s AND mode = ANY(%s)", (eid, list(SCRIPT_MODES)))
    segs = ((r or {}).get('script') or {}).get('segments') if r else None
    if not isinstance(segs, list) or not 0 <= int(si) < len(segs):
        raise LookupError('Нет такой темы')
    db.q1("UPDATE k_episodes SET meta = jsonb_set(COALESCE(meta, '{}'::jsonb) || jsonb_build_object('voice_op', COALESCE(meta->'voice_op', '{}'::jsonb)), "
          "ARRAY['voice_op', %s], COALESCE(meta->'voice_op'->%s, '{}'::jsonb) || jsonb_build_object('skip', %s::boolean)) WHERE id = %s RETURNING id",
          (str(int(si)), str(int(si)), bool(skip), eid))
    return {'ok': True, 'si': int(si), 'skip': bool(skip)}


def script_blocks(script: dict, voice: dict | None = None) -> tuple:
    """(блоки, шортсы с найденным местом). Метки [n] становятся вставками, якоря шортсов — границами.
    voice — мнения из голосовых {номер сюжета: текст}: встают на место тезисов этого сюжета."""
    segs = script.get('segments') if isinstance(script, dict) else None
    if not isinstance(segs, list):
        return [], []
    kinds = {str(i.get('marker')): i.get('kind') for i in (script.get('inserts') or []) if isinstance(i, dict)}
    cues = {str(i.get('marker')): insert_cue(i) for i in (script.get('inserts') or []) if isinstance(i, dict)}
    # сначала все слова подряд — чтобы найти шортсы по якорям, даже если фрагмент переходит в следующий абзац
    flat, seg_end = [], []  # нормализованные слова всего сценария, в порядке чтения; где кончается каждый сюжет
    for seg in segs:
        for line in str((seg or {}).get('text') or '').split('\n'):
            flat += [_norm(w) for w in _words(_MARK.sub(' ', line)) if _norm(w)]
        seg_end.append(len(flat) - 1)
    starts, ends, shorts = {}, {}, []
    op_short = {}  # номер сюжета → шортс из его мнения
    for n, sh in enumerate(script.get('shorts') or [], 1):
        if not isinstance(sh, dict):
            continue
        k = _int(sh.get('opinion_of'))
        if k and 0 < k <= len(segs) and opinion_of(segs[k - 1]):
            op_short[k - 1] = n
            shorts.append({'n': n, 'title': str(sh.get('title') or f'Шортс {n}')[:120], 'found': True, 'opinion': True})
            continue
        a = _find(flat, sh.get('start_anchor', ''), 0)
        e_words = [w for w in (_norm(x) for x in _words(sh.get('end_anchor', ''))) if w]
        b = _find(flat, sh.get('end_anchor', ''), max(a, 0)) if a >= 0 else -1
        found = a >= 0 and b >= a
        if found:
            starts[a] = n
            ends[b + len(e_words) - 1] = n
        elif a >= 0:  # начало есть, а конец модель написала не дословно — отмечаем примерно: до конца сюжета, не больше 110 слов
            starts[a] = n
            ends[min(a + 110, next((e for e in seg_end if e >= a), len(flat) - 1))] = n
            found = 'start'
        shorts.append({'n': n, 'title': str(sh.get('title') or f'Шортс {n}')[:120], 'found': found})
    titles = {s['n']: s['title'] for s in shorts}
    blocks, wi = [], 0
    for si, seg in enumerate(segs):
        seg = seg or {}
        if seg.get('heading') and not (si == 0 and script.get('open_style')):   # 29.12 «Начало по образцу»: названия первой новости ведущий не читает
            blocks.append({'type': 'section', 'text': str(seg['heading'])[:200]})
        for line in str(seg.get('text') or '').split('\n'):
            items = []
            for tok in re.split(r'(\[\d+\])', line):
                m = _MARK.fullmatch(tok.strip()) if tok.strip() else None
                if m:
                    cue, detail, src = cues.get(m.group(1)) or ('', '', False)
                    items.append({'ins': m.group(1), 'kind': kinds.get(m.group(1)) or '', 'cue': cue, 'detail': detail, 'src': src})
                    continue
                for w in _words(tok):
                    if not _norm(w):  # знак препинания отдельно («—») — приклеиваем к предыдущему слову
                        if items and isinstance(items[-1], str):
                            items[-1] += ' ' + w
                        else:
                            items.append(w)
                        continue
                    if wi in starts:
                        items.append({'short': starts[wi], 'title': titles.get(starts[wi], '')})
                    items.append(w)
                    if wi in ends:
                        items.append({'short_end': ends[wi]})
                    wi += 1
            if items:
                blocks.append({'type': 'para', 'items': items})
        theses = opinion_of(seg)
        if theses:  # мнение — в конце сюжета, как его пишет К3
            ob = {'type': 'opinion', 'theses': theses}
            if (voice or {}).get(si) == SKIP:  # мнение этой темы ведущий пропускает
                continue
            vl = voice_lines((voice or {}).get(si, ''))
            if vl:  # мнение уже наговорено голосовым — на экране твои слова, тезисы остаются планом
                ob = {'type': 'opinion', 'theses': vl, 'voice': True, 'plan': theses}
            if si in op_short:
                ob.update(short=op_short[si], title=titles.get(op_short[si], ''))
            blocks.append(ob)
    return blocks, shorts


def _int(v) -> int:
    try:
        return int(round(float(v)))
    except (TypeError, ValueError):
        return 0


def outlet(url: str, name: str = '') -> str:
    """Издание по ссылке — для подсчёта независимых источников. Где на одной площадке пишет много редакций
    (Telegram, Bluesky, YouTube, Google Новости), считаем по каналу, а не по домену. То же правило — в «Разборе сценария» (n8n, К3)."""
    m = re.match(r'^https?://(?:www\.|m\.)?([^/?#:]+)(?::\d+)?([^?#]*)', str(url or ''), re.I)
    if not m:
        return ''
    h, p = m.group(1).lower(), [x for x in m.group(2).split('/') if x]
    if h in ('t.me', 'telegram.me'):
        return 't.me/' + ((p[1] if len(p) > 1 and p[0] == 's' else p[0]) if p else '').lower()
    if h == 'bsky.app':
        return 'bsky.app/' + (p[1].lower() if len(p) > 1 else '')
    if h.endswith('youtube.com') or h in ('youtu.be', 'news.google.com'):
        return h + '/' + str(name or '/'.join(p)).lower()
    return h


def _claims(script: dict) -> list:
    src = {str(s.get('sid') or s.get('id')): s for s in (script.get('source_list') or []) if isinstance(s, dict)}
    out = []
    for c in script.get('claims') or []:
        if not isinstance(c, dict):
            continue
        links, outlets = [], set()
        for sid in c.get('sources') or []:
            s = src.get(str(sid))
            if s and s.get('url'):
                links.append({'name': s.get('source_name') or '', 'title': (s.get('title') or '')[:140], 'url': s['url']})
                outlets.add(outlet(s['url'], s.get('source_name') or ''))
        status, note = c.get('status') or 'single', str(c.get('note') or '')[:200]
        # до 27.11 «Разбор сценария» не мог разобрать адреса и понижал всё до «один источник» — восстанавливаем по ссылкам
        if c.get('downgraded') and status == 'single' and len(outlets - {''}) >= 2:
            status, note = 'confirmed', ''
        out.append({'text': str(c.get('text') or '')[:400], 'status': status, 'note': note, 'sources': links[:4]})
    return out


# ---------- выдача ----------
def listing(ws: str = 'main', limit: int = 30) -> dict:
    scripts = []
    if db.table_exists('k_episodes'):
        rows = db.q("""SELECT id, direction_id, mode, minutes, status, created_at, topic,
                coalesce(script->>'yt_title', script->>'title', topic, id) AS title,
                (SELECT string_agg(coalesce(s->>'text', ''), ' ') FROM jsonb_array_elements(
                    CASE WHEN jsonb_typeof(script->'segments') = 'array' THEN script->'segments' ELSE '[]'::jsonb END) s) AS body
            FROM k_episodes WHERE mode = ANY(%s) AND script IS NOT NULL ORDER BY created_at DESC LIMIT %s""",
                    (list(SCRIPT_MODES), max(1, min(int(limit), 100))))
        fmts = services.dir_formats(ws)
        for r in rows:
            words = len([w for w in _words(_MARK.sub(' ', r['body'] or '')) if _norm(w)])
            if not words:  # сценарий без текста (оборванный или пустой) читать нечего
                continue
            scripts.append({'kind': 'script', 'id': r['id'], 'title': r['title'], 'direction': r['direction_id'], 'mode': r['mode'],
                            'format': fmts.get(r['direction_id']) or 'horizontal',
                            'minutes': r['minutes'], 'status': r['status'], 'status_label': services.STATUS.get(r['status'], r['status']),
                            'words': words, 'created_at': _iso(r['created_at'])})
    texts = [{'kind': 'text', 'id': r['id'], 'title': r['title'], 'words': len(_words(re.sub(r'(?m)^#.*$|/{2,}', ' ', r['body'] or ''))),
              'created_at': _iso(r['created_at']), 'updated_at': _iso(r['updated_at']), 'created_by': r['created_by']}
             for r in db.q('SELECT id, title, body, created_at, updated_at, created_by FROM studio_texts WHERE workspace_id = %s '
                           'ORDER BY updated_at DESC LIMIT 200', (ws,))]
    return {'scripts': scripts, 'texts': texts, 'wpm': WPM}


def _shoot(r: dict, ws: str = 'main') -> dict:
    """Как снимать и куда класть (22.12, задача 73): Алекс начал читать короткий сценарий, думая, что это длинный. format — 'vertical' | 'horizontal',
    folder — папка записей направления, long_waiting — длинный за последние сутки, который ещё не записан (короткий без вопроса не открываем)."""
    fmt = services.dir_formats(ws).get(r['direction_id']) or 'horizontal'
    d = db.q1('SELECT drive_folder_id FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, r['direction_id'])) or {}
    out = {'format': fmt, 'folder': ('https://drive.google.com/drive/folders/' + d['drive_folder_id']) if d.get('drive_folder_id') else '', 'long_waiting': None}
    if fmt == 'vertical':
        w = db.q1("""SELECT e.id, coalesce(e.script->>'yt_title', e.script->>'title', e.id) AS title FROM k_episodes e
            LEFT JOIN studio_directions d ON d.workspace_id = %s AND d.id = e.direction_id
            WHERE e.mode = ANY(%s) AND e.script IS NOT NULL AND e.status IN ('script_ready', 'inserts_ready') AND e.created_at > now() - interval '24 hours'
              AND coalesce(to_jsonb(d)->>'format', 'horizontal') <> 'vertical' ORDER BY e.created_at DESC LIMIT 1""", (ws, list(SCRIPT_MODES)))
        out['long_waiting'] = {'id': w['id'], 'title': w['title']} if w else None
    return out


def script(eid: str) -> dict | None:
    if str(eid).startswith('avto:'):      # 02.01 (задача 102): сценарий темы «Автоматизации» — у него нет выпуска, пока не снято
        from . import avto
        return avto.prompter_doc(str(eid)[5:])
    if not db.table_exists('k_episodes'):
        return None
    r = db.q1("SELECT id, direction_id, mode, minutes, status, created_at, script, meta FROM k_episodes WHERE id = %s AND mode = ANY(%s)",
              (eid, list(SCRIPT_MODES)))
    if not r or not isinstance(r.get('script'), dict):
        return None
    sc = r['script']
    try:
        voice = voice_of(r.get('meta'))
    except Exception:  # мнения из голосовых не должны ломать суфлёр
        voice = {}
    blocks, shorts = script_blocks(sc, voice)
    try:      # 29.12 «Ударения у трудных имён»: знак — только на экране суфлёра
        blocks = say.dress(blocks) if say.on(r['direction_id']) else blocks
    except Exception:  # noqa — нет словаря: читаем без знаков
        pass
    return {'kind': 'script', 'id': r['id'], 'title': sc.get('yt_title') or sc.get('title') or r['id'], 'subtitle': sc.get('title') or '',
            'direction': r['direction_id'], 'minutes': r['minutes'], 'status': r['status'],
            'status_label': services.STATUS.get(r['status'], r['status']), 'created_at': _iso(r['created_at']),
            'blocks': blocks, 'words': count_words(blocks), 'theses': count_theses(blocks), 'op_sec': OP_SEC,
            'shorts': shorts, 'claims': _claims(sc), 'wpm': WPM, 'plain': script_plain(sc), **_shoot(r)}


def script_plain(sc: dict) -> str:
    """Сценарий в разметке своего текста — для «Сделать копию и править»: без меток вставок."""
    parts = []
    for si, seg in enumerate(sc.get('segments') or []):
        seg = seg or {}
        if seg.get('heading') and not (si == 0 and sc.get('open_style')):
            parts.append('# ' + str(seg['heading']).strip())
        body = re.sub(r'[ \t]*\[\d+\]', '', str(seg.get('text') or '')).strip()
        if body:
            parts.append(body)
        theses = opinion_of(seg)
        if theses:
            parts.append('\n'.join('> ' + t for t in theses))
    return '\n\n'.join(parts)


def text(tid: int, ws: str = 'main') -> dict | None:
    r = db.q1('SELECT * FROM studio_texts WHERE id = %s AND workspace_id = %s', (int(tid), ws))
    if not r:
        return None
    blocks = parse_text(r['body'])
    return {'kind': 'text', 'id': r['id'], 'title': r['title'], 'body': r['body'], 'blocks': blocks, 'words': count_words(blocks),
            'theses': count_theses(blocks), 'op_sec': OP_SEC,
            'created_at': _iso(r['created_at']), 'updated_at': _iso(r['updated_at']), 'created_by': r['created_by'], 'wpm': WPM}


def _clean(title, body) -> tuple:
    title = re.sub(r'\s+', ' ', str(title or '')).strip()[:200]
    body = str(body or '').replace('\r\n', '\n')
    if len(body) > MAX_TEXT:
        raise ValueError('Текст слишком длинный — больше 200 000 знаков')
    if not body.strip():
        raise ValueError('Текст пустой')
    if not title:
        first = next((ln.strip().lstrip('#').strip() for ln in body.split('\n') if ln.strip()), '')
        title = (first[:60] + '…') if len(first) > 60 else first
    return title or 'Без названия', body


def save_text(actor: str, title, body, tid: int | None = None, ws: str = 'main') -> dict:
    title, body = _clean(title, body)
    if tid is None:
        r = db.q1('INSERT INTO studio_texts (workspace_id, title, body, created_by) VALUES (%s, %s, %s, %s) RETURNING id', (ws, title, body, actor))
        db.audit(actor, 'text_add', {'id': r['id'], 'title': title}, ws)
        return text(r['id'], ws)
    r = db.q1('UPDATE studio_texts SET title = %s, body = %s, updated_at = now() WHERE id = %s AND workspace_id = %s RETURNING id',
              (title, body, int(tid), ws))
    if not r:
        raise LookupError('Текст не найден')
    db.audit(actor, 'text_update', {'id': int(tid), 'title': title}, ws)
    return text(int(tid), ws)


def delete_text(actor: str, tid: int, ws: str = 'main') -> None:
    r = db.q1('DELETE FROM studio_texts WHERE id = %s AND workspace_id = %s RETURNING title', (int(tid), ws))
    if not r:
        raise LookupError('Текст не найден')
    db.audit(actor, 'text_delete', {'id': int(tid), 'title': r['title']}, ws)
