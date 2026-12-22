"""Точные слова (15.12, задача 50; план «Конвейер», шаг 1): проверка GigaAM на прошлой записи — инструмент коннектора local_asr_check.

Сервер монтажа берёт звук записи прямо с Диска (без 4K на диске), распознаёт GigaAM и отдаёт: скорость, память, слова GigaAM
в окнах и сверку со словами AssemblyAI этого выпуска (edl.asr — с 14.12 вечера; раньше — слова ролика, переведённые обратно во
время записи по кускам keep и вклейкам «Радара»). Ничего в выпусках не меняет; папка проверки — /data/media/_asrcheck/<выпуск>."""
import httpx

from . import config, db


def _rec_words(edl: dict):
    """Слова AssemblyAI во времени записи и откуда они взяты."""
    asr = (edl or {}).get('asr') or {}
    if isinstance(asr, dict) and asr.get('words'):
        return [w for w in asr['words'] if isinstance(w, dict)], 'edl.asr'
    keep = [k for k in ((edl or {}).get('keep') or []) if isinstance(k, dict) and k.get('in_ms') is not None]
    words = (edl or {}).get('words') or []
    if not keep or not words:
        return [], 'нет слов'
    gaps0 = sorted((int(g.get('at_ms') or 0), int(g.get('dur_ms') or 0)) for g in ((edl or {}).get('gaps') or []) if isinstance(g, dict))
    gaps, acc = [], 0   # вклейка «Радара»: at_ms — место в ролике без вклеек; в готовом ролике сдвинута на все прошлые вклейки
    for at, d in gaps0:
        gaps.append((at + acc, d))
        acc += d
    spans, cur = [], 0   # (начало в ролике без вклеек, конец, начало в записи)
    for k in keep:
        a, b = int(k['in_ms']), int(k['out_ms'])
        sp = float(k.get('speed') or 1.0) or 1.0
        dur = (b - a) / sp
        spans.append((cur, cur + dur, a, sp))
        cur += dur
    out = []
    for w in words:
        try:
            s, e, t = int(w[0]), int(w[1]), str(w[2])
        except (TypeError, ValueError, IndexError):
            continue
        g = sum(d for at, d in gaps if at <= s)
        s0, e0 = s - g, e - g
        for c0, c1, a, sp in spans:
            if c0 <= s0 < c1:
                out.append({'text': t, 'start': int(a + (s0 - c0) * sp), 'end': int(a + min(e0 - c0, c1 - c0) * sp)})
                break
    return out, 'слова ролика → время записи (приблизительно)'


def _windows(text: str):
    """«116-135, 200-210» (секунды записи) → [[мс, мс], …]."""
    res = []
    for part in str(text or '').replace(';', ',').split(','):
        if '-' in part:
            a, b = part.split('-', 1)
            try:
                res.append([int(float(a) * 1000), int(float(b) * 1000)])
            except ValueError:
                continue
    return res[:12]


def _ear_data(eid: str, final: bool = False) -> dict:
    """Вход плана для «слуха» на прошлой записи (22.12, задача 71): слова записи (asr.json в папке выпуска), сценарий, направление. Вставки —
    из сценария, как будто все готовы: слуху важны только их места. final — слова и время готового ролика (edl.words): оригинал с Диска уже удалён."""
    import json
    import os
    row = db.q1('SELECT id, direction_id, script, edl FROM k_episodes WHERE id = %s', (eid,)) or {}
    if final:
        edl = row.get('edl') or {}
        edl = json.loads(edl or '{}') if isinstance(edl, str) else edl
        words = [{'text': str(w[2]), 'start': int(w[0]), 'end': int(w[1])} for w in edl.get('words') or [] if isinstance(w, (list, tuple)) and len(w) >= 3]
        if not words:
            raise ValueError('у этого выпуска нет слов готового ролика')
        # склейки, которые план отдавал человеку («вырезал дубль», «запинка»), — в готовом ролике они уже в звуке: слушаем, чисто ли
        joints = [int(r['at_ms']) for r in edl.get('review') or [] if isinstance(r, dict) and r.get('at_ms') is not None and str(r.get('why') or '').startswith(('вырезал', 'запинка'))]
    else:
        p = os.path.join(config.MEDIA_DIR, eid, 'asr.json')
        if not os.path.isfile(p):
            raise ValueError('слов записи нет на сервере (папка выпуска живёт 7 дней)')
        with open(p, encoding='utf-8') as f:
            words = [{'text': w.get('text'), 'start': w.get('start'), 'end': w.get('end')} for w in json.load(f).get('words') or [] if w.get('text') is not None]
    sc = row.get('script') or {}
    sc = json.loads(sc or '{}') if isinstance(sc, str) else sc
    d = db.q1("SELECT to_jsonb(d) AS d FROM studio_directions d WHERE workspace_id = 'main' AND id = %s", (row.get('direction_id'),)) or {}
    ins = [{'marker': str(i.get('marker')), 'kind': i.get('kind'), 'path': '/x/%s.jpg' % i.get('marker'), 'status': 'ok', 'note': '', 'spec': {}} for i in sc.get('inserts') or []]
    return {'ep': {'id': eid, 'direction_id': row.get('direction_id'), 'script': sc}, 'tr': dict({'words': words}, **({'joints': joints} if final else {})), 'ins': ins, 'dirs': [dict(d.get('d') or {}, id=row.get('direction_id'))]}


def check(episode_id: str, action: str = 'status', windows: str = '') -> dict:
    row = db.q1('SELECT id, status, drive_file_id, edl FROM k_episodes WHERE id = %s', (episode_id,))
    if not row:
        return {'error': 'нет такого выпуска'}
    if not config.WORKER_KEY:
        return {'error': 'нет ключа сервера монтажа'}
    body = {'episode_id': row['id'], 'action': action or 'status', 'drive_file_id': row.get('drive_file_id') or '',
            'windows_ms': _windows(windows)}
    src = ''
    if body['action'] in ('ear', 'ear_final', 'lab', 'lab_final'):
        body['data'] = _ear_data(row['id'], body['action'].endswith('_final'))
        if body['action'].startswith('lab'):      # windows — «сколько мест/вариант», например «40/2»
            n, _, seed = str(windows or '').partition('/')
            body['lab'] = {'n': max(4, min(80, int(n))) if n.strip().isdigit() else 40, 'seed': int(seed) if seed.strip().isdigit() else 1}
            body['windows_ms'] = []
    if body['action'] == 'status':
        ws, src = _rec_words(row.get('edl') or {})
        if ws:
            body['words'] = [{'text': w.get('text'), 'start': w.get('start'), 'end': w.get('end'), 'confidence': w.get('confidence')} for w in ws]
    r = httpx.post(config.WORKER_URL + '/asr_local/check', headers={'X-Worker-Key': config.WORKER_KEY}, json=body, timeout=240)
    r.raise_for_status()
    res = r.json()
    if src:
        res['assemblyai_words'] = {'from': src, 'n': len(body.get('words') or [])}
    return res
