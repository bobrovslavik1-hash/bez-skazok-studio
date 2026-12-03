"""Разбор речи (03.12, план 10г, п. 4): что ведущий сказал на записи против сценария.

Считает n8n «К9 · 🗣 Разбор речи» кодом, без Claude, после монтажа каждой записи по сценарию (таблица studio_speech).
Здесь — только показ: три показателя по выпускам (точность фактов, доля своих слов в мнении, дубли на минуту),
флаги цифр («сказал 35%, в сценарии 44%»), темп и списки оборотов, которые идут в промпт К3 (studio_speech_lists).
Убрать фразу из списка — hidden: К9 её больше не вернёт, К3 перестанет видеть сразу.
"""
import json

from . import config, db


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
    rows = db.q("""SELECT s.*, coalesce(e.script->>'yt_title', e.script->>'title', s.episode_id) AS title, e.status
                   FROM studio_speech s LEFT JOIN k_episodes e ON e.id = s.episode_id
                   WHERE s.direction_id = %s ORDER BY s.recorded_at DESC NULLS LAST, s.created_at DESC LIMIT %s""", (did, max(1, min(100, limit))))
    eps = []
    for r in rows:
        d = _j(r.get('data'))
        eps.append({
            'id': r['episode_id'], 'title': r['title'], 'status': r.get('status'), 'at': r['recorded_at'].isoformat() if r.get('recorded_at') else None,
            'minutes': r['minutes'], 'facts_pct': r['facts_pct'], 'facts_words': r['facts_words'], 'facts_said': r['facts_said'],
            'numbers_total': r['numbers_total'], 'numbers_ok': r['numbers_ok'], 'numbers_unknown': r['numbers_unknown'], 'numbers_flags': r['numbers_flags'],
            'opinion_blocks': r['opinion_blocks'], 'opinion_sec': r['opinion_sec'], 'opinion_own_pct': r['opinion_own_pct'],
            'retakes': r['retakes'], 'retakes_per_min': r['retakes_per_min'], 'wpm': r['wpm'], 'has_opinion': r['has_opinion'],
            'error': r['error'] or '', 'flags': (d.get('flags') or [])[:20],
            'added': (d.get('added') or [])[:12], 'skipped': (d.get('skipped') or [])[:12],
        })
    lists = db.q1("SELECT mine, skip, hidden, updated_at FROM studio_speech_lists WHERE direction_id = %s", (did,)) or {}
    d0 = next((d for d in dirs if d['id'] == did), {})
    return {'direction': {'id': did, 'name': d0.get('name') or did, 'color': d0.get('accent_color') or d0.get('brand_color'), 'on': d0.get('on_') == 'TRUE'},
            'directions': [{'id': d['id'], 'name': d['name'], 'on': d['on_'] == 'TRUE'} for d in dirs],
            'episodes': eps,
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
