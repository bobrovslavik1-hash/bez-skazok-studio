"""Разбор речи (03.12, план 10г, п. 4): что ведущий сказал на записи против сценария.

Считает n8n «К9 · 🗣 Разбор речи» кодом, без Claude, после монтажа каждой записи по сценарию (таблица studio_speech).
Здесь — только показ: три показателя по выпускам (точность фактов, доля своих слов в мнении, дубли на минуту),
флаги цифр («сказал 35%, в сценарии 44%»), темп и списки оборотов, которые идут в промпт К3 (studio_speech_lists).
Убрать фразу из списка — hidden: К9 её больше не вернёт, К3 перестанет видеть сразу.

29.12 (задача 97): К9 берёт только длинные (у них слова лежат в монтажном плане). У коротких слова ролика — в плане сборки на диске
(v_work/v_plan.json); паразиты, запинки и темп по нему считает сама Студия (shorts_collect) — теми же правилами, что К9.
"""
import datetime as dt
import difflib
import json
import logging
import os
import re

from . import config, db

log = logging.getLogger('studio.speech')
VERSION = 3


def _j(v):
    if isinstance(v, (dict, list)):
        return v
    try:
        return json.loads(v or '{}')
    except (TypeError, ValueError):
        return {}


def report(did: str = '', limit: int = 30, ws: str = config.WORKSPACE) -> dict:
    dirs = db.q("SELECT id, name, brand_color, accent_color, coalesce(fx_speech_report, 'FALSE') AS on_ FROM studio_directions "
                "WHERE workspace_id = %s ORDER BY sort, created_at, id", (ws,))
    ids = [d['id'] for d in dirs]
    if not did:  # по умолчанию — направление, где разбор включён и есть записи
        have = {r['direction_id'] for r in db.q("SELECT DISTINCT direction_id FROM studio_speech")} if ids else set()
        did = next((d['id'] for d in dirs if d['id'] in have), next((d['id'] for d in dirs if d['on_'] == 'TRUE'), ids[0] if ids else ''))
    if did and did not in ids:
        raise LookupError('Нет такого направления')
    arch = db.table_exists('studio_stats_eps')  # выпуск удалили — название и ссылку на YouTube берём из архива статистики (03.12)
    rows = db.q(f"""SELECT s.*, coalesce(e.script->>'yt_title', e.script->>'title', {"a.title," if arch else ""} '') AS title, e.status,
                          coalesce(e.youtube_id, {"a.dests->'youtube'->>'id'," if arch else ""} '') AS yt
                   FROM studio_speech s LEFT JOIN k_episodes e ON e.id = s.episode_id
                   {"LEFT JOIN studio_stats_eps a ON a.episode_id = s.episode_id" if arch else ""}
                   WHERE s.direction_id = %s ORDER BY s.recorded_at DESC NULLS LAST, s.created_at DESC LIMIT %s""", (did, max(1, min(100, limit))))
    eps = []
    for r in rows:
        d = _j(r.get('data'))
        fl, stm, stp = d.get('fillers') or {}, d.get('stumbles') or {}, d.get('stops') or {}
        title = r['title'] or ('Запись ' + r['recorded_at'].strftime('%d.%m %H:%M') if r.get('recorded_at') else r['episode_id'])
        eps.append({
            'id': r['episode_id'], 'title': title, 'status': r.get('status'), 'youtube_id': r.get('yt') or '', 'deleted': r.get('status') is None,
            # v3 (03.12): слова-паразиты, запинки, остановки — у записей, разобранных до v3, их нет (None)
            'fillers_n': fl.get('n'), 'fillers_per_min': fl.get('per_min'), 'fillers_top': (fl.get('top') or [])[:12], 'fillers_at': (fl.get('at') or [])[:60],
            'stumbles_n': stm.get('n'), 'stumbles_at': (stm.get('at') or [])[:40],
            'stops_n': stp.get('n'), 'stops_total_s': stp.get('total_s'), 'stops_long': stp.get('long'), 'stops_top': (stp.get('top') or [])[:20], 'at': r['recorded_at'].isoformat() if r.get('recorded_at') else None,
            'minutes': r['minutes'], 'facts_pct': r['facts_pct'], 'facts_words': r['facts_words'], 'facts_said': r['facts_said'],
            'numbers_total': r['numbers_total'], 'numbers_ok': r['numbers_ok'], 'numbers_unknown': r['numbers_unknown'], 'numbers_flags': r['numbers_flags'],
            'opinion_blocks': r['opinion_blocks'], 'opinion_sec': r['opinion_sec'], 'opinion_own_pct': r['opinion_own_pct'],
            'retakes': r['retakes'], 'retakes_per_min': r['retakes_per_min'], 'wpm': r['wpm'], 'has_opinion': r['has_opinion'],
            'error': r['error'] or '', 'flags': (d.get('flags') or [])[:20],
            'added': (d.get('added') or [])[:12], 'skipped': (d.get('skipped') or [])[:12],
        })
    tot: dict = {}  # паразиты за все разобранные записи
    for e in eps:
        for x in e['fillers_top']:
            tot[x['w']] = tot.get(x['w'], 0) + int(x.get('n') or 0)
    lists = db.q1("SELECT mine, skip, hidden, updated_at FROM studio_speech_lists WHERE direction_id = %s", (did,)) or {}
    d0 = next((d for d in dirs if d['id'] == did), {})
    return {'direction': {'id': did, 'name': d0.get('name') or did, 'color': d0.get('accent_color') or d0.get('brand_color'), 'on': d0.get('on_') == 'TRUE'},
            'directions': [{'id': d['id'], 'name': d['name'], 'on': d['on_'] == 'TRUE'} for d in dirs],
            'episodes': eps,
            'fillers_all': [{'w': w, 'n': n} for w, n in sorted(tot.items(), key=lambda x: -x[1])[:12]],
            'lists': {'mine': _j(lists.get('mine')) or [], 'skip': _j(lists.get('skip')) or [], 'hidden': _j(lists.get('hidden')) or [],
                      'updated_at': lists['updated_at'].isoformat() if lists.get('updated_at') else None}}


def hide(did: str, phrase: str, on: bool = True, actor: str = 'studio', ws: str = config.WORKSPACE) -> dict:
    """Убрать фразу из списков (и из промпта К3) или вернуть её."""
    phrase = ' '.join(str(phrase or '').split()).lower()[:120]
    if not phrase:
        raise ValueError('Пустая фраза')
    if not db.q1("SELECT 1 FROM studio_directions WHERE workspace_id = %s AND id = %s", (ws, did)):
        raise LookupError('Нет такого направления')
    row = db.q1("SELECT hidden, mine, skip FROM studio_speech_lists WHERE direction_id = %s", (did,)) or {}
    hidden = [p for p in (_j(row.get('hidden')) or []) if p != phrase] + ([phrase] if on else [])
    keep = lambda a: [x for x in (_j(a) or []) if not (on and str((x or {}).get('p', '')) == phrase)]
    db.x("""INSERT INTO studio_speech_lists (direction_id, mine, skip, hidden, updated_at) VALUES (%s, %s::jsonb, %s::jsonb, %s::jsonb, now())
            ON CONFLICT (direction_id) DO UPDATE SET mine = EXCLUDED.mine, skip = EXCLUDED.skip, hidden = EXCLUDED.hidden, updated_at = now()""",
         (did, json.dumps(keep(row.get('mine')), ensure_ascii=False), json.dumps(keep(row.get('skip')), ensure_ascii=False),
          json.dumps(hidden, ensure_ascii=False)))
    db.audit(actor, 'speech_hide' if on else 'speech_unhide', {'direction': did, 'phrase': phrase}, ws)
    return {'ok': True, 'hidden': hidden}


# ---------- короткие: паразиты, запинки, темп (правила — n8n/К9_Разбор_речи.js, v3) ----------
FILLERS = [f.split() for f in ('на самом деле', 'в принципе', 'в общем', 'как бы', 'так сказать', 'скажем так', 'это самое', 'то есть', 'как говорится', 'что называется',
                               'ну', 'вот', 'типа', 'короче', 'значит', 'собственно', 'блин', 'э', 'ээ', 'эээ', 'эм', 'мм', 'ммм')]
NOT_AFTER = {'значит': re.compile('^(что|это|ли)$'), 'вот': re.compile('^(так|такой|такая|такие|этот|эта|это|эти|почему|зачем|где|как|что|и)$')}      # «это значит, что», «вот почему» — по делу
REPEAT_OK = set('да нет очень ну вот так-так еще все'.split())
_WORD = re.compile(r'[^\w-]', re.U)


def _clean(w) -> str:
    return _WORD.sub('', str(w or '').lower().replace('ё', 'е')).strip('-_')


def short_words(words: list, text: str, lead: float = 0.0) -> dict:
    """words — [[с, по, слово], …] ролика; text — сценарий. Слово, которое стоит в сценарии на этом месте, паразитом не считается."""
    W = [(float(w[0]), float(w[1]), str(w[2])) for w in words if isinstance(w, (list, tuple)) and len(w) > 2]
    cw = [_clean(w[2]) for w in W]
    sc = [x for x in (_clean(t) for t in re.sub(r'\[\d+\]', ' ', str(text or '')).split()) if x]
    said = set()
    for m in difflib.SequenceMatcher(None, cw, sc, autojunk=False).get_matching_blocks():
        said.update(range(m.a, m.a + m.size))
    mins = max(.1, (W[-1][1] if W else 0) / 60)
    near = lambda k, a, b: ' '.join(w[2] for w in W[max(0, k - a):k + b])      # noqa: E731
    fill, count, k = [], {}, 0
    while k < len(W):
        for f in FILLERS:
            n = len(f)
            key = ' '.join(f)
            if cw[k:k + n] != f or any(q in said for q in range(k, k + n)) or (key in NOT_AFTER and k + 1 < len(cw) and NOT_AFTER[key].match(cw[k + 1])):
                continue
            fill.append({'ms': int((W[k][0] + lead) * 1000), 'w': key, 'ctx': near(k, 4, n + 4)})
            count[key] = count.get(key, 0) + 1
            k += n - 1
            break
        k += 1
    stum, k = [], 0
    while k + 1 < len(W):
        a, b = cw[k], cw[k + 1]
        frag = bool(re.search(r'^(\.\.\.|…)|(\.\.\.|…)$', W[k + 1][2].strip()) or re.search(r'(\.\.\.|…)$', W[k][2].strip()))
        rep = a == b and len(a) >= 2 and a not in REPEAT_OK and not (k in said and k + 1 in said)
        pre = len(a) >= 2 and len(b) >= len(a) + 2 and b.startswith(a) and k not in said
        if a and b and (frag or rep or pre):
            stum.append({'ms': int((W[k][0] + lead) * 1000), 'text': W[k][2] + ' ' + W[k + 1][2], 'ctx': near(k, 4, 6)})
            k += 1
        k += 1
    per = lambda n: round(n / mins, 2)      # noqa: E731
    return {'minutes': round(mins, 2), 'wpm': int(round(len(W) / mins)), 'data': {
        'version': VERSION, 'src': 'studio', 'fillers': {'n': len(fill), 'per_min': per(len(fill)), 'top': [{'w': w, 'n': n} for w, n in sorted(count.items(), key=lambda x: -x[1])[:12]], 'at': fill[:60]},
        'stumbles': {'n': len(stum), 'per_min': per(len(stum)), 'at': stum[:40]}}}


def shorts_collect(ws: str = config.WORKSPACE) -> int:
    """Готовые короткие за девять дней → studio_speech. Ролик пересобрали — план новее, считаем заново; репетиции не в счёт."""
    from . import shorts
    if not (db.table_exists('k_episodes') and db.table_exists('studio_speech')):
        return 0
    n = 0
    for r in db.q("""SELECT e.id, e.direction_id, e.created_at, e.meta->>'script_id' AS sid, e.meta->'v_result'->'intro' AS intro, s.script, sp.data->>'at' AS at
                     FROM k_episodes e JOIN studio_directions d ON d.workspace_id = %s AND d.id = e.direction_id AND d.fx_speech_report = 'TRUE'
                     LEFT JOIN k_episodes s ON s.id = e.meta->>'script_id' LEFT JOIN studio_speech sp ON sp.episode_id = e.id
                     WHERE e.mode = 'vrec' AND e.status IN ('preview_ready', 'partial', 'publish_requested', 'publishing', 'published') AND e.updated_at > now() - interval '9 days'""", (ws,)):
        f, sc = os.path.join(config.MEDIA_DIR, r['id'], 'v_work', 'v_plan.json'), r['script'] if isinstance(r['script'], dict) else {}
        try:
            at = str(int(os.path.getmtime(f)))
            if at == (r['at'] or '') or shorts.is_rehearsal(sc):
                continue
            with open(f, encoding='utf-8') as h:
                words = json.load(h).get('words') or []
        except (OSError, ValueError):
            continue
        it = r['intro'] if isinstance(r['intro'], dict) else {}
        x = short_words(words, ' '.join(str(g.get('text') or '') for g in sc.get('segments') or [] if isinstance(g, dict)), float(it.get('seconds') or 0) if it.get('style') in ('stamp', 'cover') else 0.0)
        x['data']['at'] = at
        db.x("INSERT INTO studio_speech (episode_id, direction_id, script_id, recorded_at, minutes, wpm, has_opinion, data) VALUES (%s,%s,%s,%s,%s,%s,FALSE,%s) ON CONFLICT (episode_id) DO UPDATE SET "
             "minutes = EXCLUDED.minutes, wpm = EXCLUDED.wpm, data = EXCLUDED.data, error = ''", (r['id'], r['direction_id'], r['sid'], r['created_at'] or dt.datetime.now(dt.timezone.utc), x['minutes'], x['wpm'], db.Jsonb(x['data'])))
        n += 1
    return n
