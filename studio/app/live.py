"""«Ход выпуска» (05.12): что конвейер делает прямо сейчас — по выпускам, этапами, с процентами, оценкой времени и ошибками.

Откуда берём (n8n не спрашиваем, ничего платного):
- база: статусы выпусков, учёт этапов meta.timeline (триггер studio_k_timeline), причина сбоя meta.fail («узел: текст»,
  пишет «К5 · 🚑 Сбой монтажа»), пересборка с монтажного стола meta.montage_job, вставки сценария и проверка до записи;
- сервер монтажа GET /progress: ход скачивания с Диска (байты), лёгкой копии и монтажа (отчёт ffmpeg), предупреждения
  запасных ходов, звук для расшифровки и кадры для проверки.
Студия спрашивает раз в 2 с, пока что-то идёт (ответ кэшируется на 1,5 с). Готовое и сбои видны недолго и прячутся.
Переключатель у направления «Ход выпуска в Студии» (fx_live): выключен — выпуски направления здесь не показываются."""
import datetime as dt
import logging
import statistics
import threading
import time

import httpx
from psycopg.types.json import Jsonb

from . import config, db

log = logging.getLogger('studio.live')

TTL = 1.5               # с: один ответ на все вкладки
DONE_SHOW = 6 * 60      # с: «Превью готово» висит столько, потом само уходит
REDO_SHOW = 20 * 60     # с: «Пересборка заказана» — пока монтаж не взял запись под новым номером
ERR_SHOW = 12 * 3600    # с: сбой виден полдня или пока не скрыли
SCRIPT_HOURS = 20       # сценарий «ждёт запись» — в «Ходе выпуска» до 20 часов
SHORT_WAIT = 30 * 60    # с: столько ждём вставки 9:16 от КН2, потом «сделает монтаж» (22.12)
K4_STUCK = 60 * 60      # с: фабрика вставок дольше часа — значит, остановилась
# своя графика (К4 рисует сама) — проверка до записи её не смотрит (как в «К4 · ✅ Проверка вставок до записи»)
OWN_KINDS = {'chapter', 'lower', 'callout', 'number', 'quote', 'card', 'map', 'title', 'list', 'diagram', 'timeline', 'compare',
             'icon', 'stinger'}
SCRIPT_MODES = ('sources', 'topic')
# узел К5, на котором упал монтаж → этап (порядок важен: «Монтажный план» — это план, а не монтаж)
FAIL_STAGE = (('до сборки', 'transcribe'), ('после сборки', 'qc'), ('скачать', 'fetch'), ('загрузк', 'fetch'), ('звук', 'transcribe'),
              ('assemblyai', 'transcribe'), ('расшифров', 'transcribe'), ('сверк', 'transcribe'), ('сценари', 'transcribe'),
              ('план', 'transcribe'), ('вставк', 'transcribe'), ('фабрик', 'transcribe'), ('эпизод', 'transcribe'),
              ('кадр', 'qc'), ('проверк', 'qc'), ('превью', 'preview'), ('рендер', 'render'), ('монтаж', 'render'))
REC_STAGES = (('found', 'Запись получена'), ('fetch', 'Скачивание и лёгкая копия'), ('transcribe', 'Расшифровка и план вставок'),
              ('render', 'Монтаж'), ('qc', 'Проверка кадров'), ('redo', 'Пересборка после проверки'), ('preview', 'Превью готово'))
WEIGHT = {'found': (0, 2), 'fetch': (2, 40), 'transcribe': (40, 50), 'render': (50, 90), 'qc': (90, 98), 'redo': (90, 98), 'preview': (100, 100)}

_lock = threading.Lock()
_cache = {'at': 0.0, 'data': None}
_typ = {'at': 0.0, 'v': None}


# ---------- помощники ----------
def _ts(v) -> float | None:
    """Время из базы или ISO-строки → секунды с 1970."""
    if v is None or v == '':
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, dt.datetime):
        return (v if v.tzinfo else v.replace(tzinfo=dt.timezone.utc)).timestamp()
    try:
        t = dt.datetime.fromisoformat(str(v).replace('Z', '+00:00'))
        return (t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)).timestamp()
    except ValueError:
        return None


def _iso(t: float | None) -> str | None:
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat() if t else None


def _timeline(tl) -> list:
    out = []
    for x in tl if isinstance(tl, list) else []:
        if isinstance(x, dict) and x.get('s') and _ts(x.get('at')):
            out.append((str(x['s']), _ts(x['at'])))
    return out


def _first(tl: list, codes, after: float = 0.0) -> float | None:
    return next((t for s, t in tl if s in codes and t >= after - 1), None)


def _mins(sec) -> str:
    m = max(1, int(round((sec or 0) / 60.0)))
    return '%d мин' % m if m < 60 else '%d ч %02d мин' % (m // 60, m % 60)


def _num(markers) -> str:
    ms = sorted({str(m) for m in markers}, key=lambda s: (0, int(s), '') if s.isdigit() else (1, 0, s))
    return ', '.join('№' + m for m in ms[:10]) + ('…' if len(ms) > 10 else '')


def _dirs() -> dict:
    """Направления: название, цвет, «Ход выпуска» включён ли, проверка вставок до записи."""
    if not db.table_exists('studio_directions'):
        return {}
    try:
        rows = db.q('SELECT id, name, accent_color, fx_live, fx_precheck, drive_folder_id FROM studio_directions WHERE workspace_id = %s', (config.WORKSPACE,))
    except Exception as e:  # колонки ещё нет — показываем всё, как будто включено
        log.warning('направления для хода выпуска: %s', e)
        rows = [dict(r, fx_live='TRUE', fx_precheck='FALSE') for r in
                db.q('SELECT id, name, accent_color, drive_folder_id FROM studio_directions WHERE workspace_id = %s', (config.WORKSPACE,))]
    from . import services
    fmts = services.dir_formats()
    return {r['id']: {'name': r.get('name') or r['id'], 'color': r.get('accent_color') or '',
                      'live': str(r.get('fx_live') or 'TRUE').upper() != 'FALSE',
                      'precheck': str(r.get('fx_precheck') or '').upper() == 'TRUE',
                      'folder': str(r.get('drive_folder_id') or '').strip(), 'format': fmts.get(r['id']) or 'horizontal'} for r in rows}


def _worker(ids: list) -> dict | None:
    """Ход задач сервера монтажа по этим выпускам. Не ответил — None (покажем то, что знает база)."""
    if not config.WORKER_KEY:
        return None
    try:
        r = httpx.get(config.WORKER_URL + '/progress', params={'episode_id': ','.join(ids[:20])},
                      headers={'X-Worker-Key': config.WORKER_KEY}, timeout=2.5)
        if r.status_code == 404:   # сервер монтажа ещё старой версии — без хода
            return {'old': True, 'jobs': [], 'events': {}}
        d = r.json()
        return d if isinstance(d, dict) else None
    except (httpx.HTTPError, ValueError):
        return None


def typical() -> dict:
    """Сколько обычно длятся этапы (медиана последних записей): от записи до плана и от плана до превью."""
    now = time.time()
    if _typ['v'] is not None and now - _typ['at'] < 600:
        return _typ['v']
    t1, t2 = [], []
    try:
        for r in db.q("""SELECT e.meta->'timeline' AS tl FROM k_episodes e WHERE e.mode NOT IN ('sources', 'topic')
                AND e.created_at > now() - interval '30 days' AND e.meta ? 'timeline' ORDER BY e.created_at DESC LIMIT 15"""):
            tl = _timeline(r.get('tl'))
            a = _first(tl, ('recording',))
            b = _first(tl, ('rendering',), a or 0) if a else None
            c = _first(tl, ('preview_ready', 'partial'), b or 0) if b else None
            if a and b and 60 < b - a < 4 * 3600:
                t1.append(b - a)
            if b and c and 60 < c - b < 4 * 3600:
                t2.append(c - b)
    except Exception as e:  # оценка — не повод ронять ход
        log.warning('обычная длительность этапов: %s', e)
    v = {'to_plan': statistics.median(t1) if t1 else None, 'to_preview': statistics.median(t2) if t2 else None, 'n': max(len(t1), len(t2))}
    _typ.update(at=now, v=v)
    return v


def _hint(text: str, stage: str) -> str:
    """Что делать — по тексту ошибки, простыми словами."""
    t = (text or '').lower()
    if 'перезапускал' in t:
        return 'Сервер монтажа перезапускался (обновление или сбой) — шаг прервался. Нажми «Пересобрать»: запись возьмётся с сервера, без скачивания.'
    if 'памят' in t or 'сигнал 9' in t:
        return 'Не хватило памяти сервера монтажа. Нажми «Пересобрать» — второй заход часто проходит. Повторится — напиши Claude.'
    if 'нет видео или звука' in t:
        return 'В файле на Диске нет видео или звука — похоже, он загрузился не до конца. Загрузи запись в папку ещё раз.'
    if stage == 'fetch' and any(x in t for x in ('403', '404', 'forbidden', 'not found', 'notfound')):
        return 'Сервер не смог взять файл с Диска: нет доступа или файл удалили. Проверь, что запись лежит в папке направления, и нажми «Пересобрать».'
    if 'raw.mp4' in t:
        return 'Запись на сервере не нашлась (её уже убрали). Нажми «Пересобрать» — монтаж скачает её с Диска заново.'
    if 'timeout' in t or 'timed out' in t or 'время ожидания' in t:
        return 'Шаг не уложился во время. Нажми «Пересобрать».'
    if stage == 'transcribe':
        return 'Расшифровка или план не прошли (AssemblyAI или Claude). Нажми «Пересобрать» через пару минут.'
    return 'Нажми «Пересобрать» — выпуск соберётся заново (запись возьмётся с сервера, без скачивания).'


def _fail_stage(fail: str) -> str:
    node = (fail or '').split(':', 1)[0].lower()
    return next((st for key, st in FAIL_STAGE if key in node), 'render')


def _job_stage(j: dict | None, now: float, wait_note: str = '') -> dict:
    """Этап по задаче сервера монтажа: идёт (проценты, полоски, оценка), ждёт очереди, готово (сколько длилось), ошибка."""
    if not j:
        return {'st': 'wait'}
    p = j.get('progress') or {}
    warn = list(p.get('warn') or [])
    if j['status'] == 'queued':
        return {'st': 'wait', 'label': wait_note or 'в очереди сервера монтажа', 'warn': warn}
    if j['status'] == 'running':
        return {'st': 'run', 'label': p.get('label') or 'идёт', 'pct': p.get('pct'), 'bars': p.get('bars') or [], 'eta': p.get('eta'),
                'speed_x': p.get('speed_x'), 'chunk': p.get('chunk'), 'warn': warn, 'since': _iso(j.get('started')),
                'stale': bool(p.get('at')) and now - float(p['at']) > 600}
    took = (float(j['finished']) - float(j['started'])) if (j.get('finished') and j.get('started')) else None
    if j['status'] == 'error':
        err = str(j.get('error') or 'ошибка без текста')
        return {'st': 'err', 'err': err[-300:], 'warn': warn, 'took': took, 'at': _iso(j.get('finished'))}
    return {'st': 'done', 'took': took, 'warn': warn, 'at': _iso(j.get('finished')), 'bars': p.get('bars') or [], 'reused': p.get('reused')}


# ---------- запись: от файла на Диске до превью ----------
def _rec_item(r: dict, w: dict | None, ins: dict, typ: dict, now: float) -> dict | None:
    tl = _timeline(r.get('tl'))
    st = r['status']
    t_rec = t_start = _first(tl, ('recording',)) or _ts(r['created_at'])
    # 22.12 (задача 70): сбой — монтаж продолжается под тем же номером; этапы считаем с момента продолжения, общее время — с начала
    rz = r.get('resume') if isinstance(r.get('resume'), dict) and (r.get('resume') or {}).get('state') in ('wait', 'run') else {}
    t_rs = _ts(rz.get('at')) if rz else None
    if t_rs:
        t_rec = t_rs
    t_rend = _first(tl, ('rendering',), t_rec)
    t_prev = _first(tl, ('preview_ready', 'partial'), t_rend or t_rec) if t_rend else None
    mjob = r.get('mjob') if isinstance(r.get('mjob'), dict) else {}
    jobs = [j for j in ((w or {}).get('jobs') or []) if j.get('ep') == r['id']]
    events = ((w or {}).get('events') or {}).get(r['id']) or []
    busy = (w or {}).get('busy') or {}
    other_busy = busy.get('ep') and busy.get('ep') != r['id']
    wait_note = 'сервер монтажа занят другим выпуском — следующий в очереди' if other_busy else ''
    base = {'id': r['id'], 'title': r.get('title') or r['id'], 'dir': r['direction_id'], 'since': _iso(t_start), 'acts': []}
    worker_note = '' if w else 'сервер монтажа не ответил — проценты не видны'
    if w and w.get('old'):
        worker_note = 'сервер монтажа ещё старой версии — проценты появятся после его обновления'

    # пересборка с монтажного стола (Студия → сервер монтажа)
    if st == 'rendering' and mjob.get('status') == 'running':
        j = next((x for x in jobs if x.get('jid') == mjob.get('jid')), None)
        s = _job_stage(j, now, wait_note)
        if not j:
            s = {'st': 'run', 'label': 'отдаю правки серверу монтажа'}
        s.update(k='render', t='Пересборка с правками' + (' (%s)' % mjob.get('changes') if mjob.get('changes') else ''))
        stages = [s, {'k': 'preview', 't': 'Готово', 'st': 'wait'}]
        er = {'stage': 'render', 'text': s['err'], 'hint': _hint(s['err'], 'render')} if s['st'] == 'err' else None
        return dict(base, kind='table', state='err' if er else 'run', since=mjob.get('at') or base['since'],
                    head='Пересборка с правками остановилась' if er else (s.get('label') or 'пересобираю'),
                    pct=s.get('pct'), eta=s.get('eta'), stages=stages, err=er, warn=list(s.get('warn') or []), note=worker_note)

    # пересборка с монтажного стола только что закончилась (выпуск снова «Готов») — «готово» или «не вышло», недолго
    t_prev_last = max((t for s_, t in tl if s_ in ('preview_ready', 'partial')), default=None)
    m_end = _ts(mjob.get('done_at'))
    if st in ('preview_ready', 'partial') and mjob.get('status') in ('done', 'error') and t_prev_last and m_end and abs(m_end - t_prev_last) < 180:
        ok_ = mjob['status'] == 'done'
        took = (m_end - _ts(mjob.get('at'))) if _ts(mjob.get('at')) else None
        s = {'k': 'render', 't': 'Пересборка с правками', 'st': 'done' if ok_ else 'err', 'took': took}
        if ok_:
            from .montage import chunks_note   # 15.12: «заново собран 1 кусок из 6 (9:00–12:31), остальные 5 взяты готовыми»
            note = chunks_note(mjob.get('chunks'))
            if note:
                s['note'] = note[:1].upper() + note[1:]
        er = None
        if not ok_:
            s['err'] = str(mjob.get('error') or 'не вышло')[:300]
            er = {'stage': 'render', 'text': s['err'], 'hint': ('Видео новое, но шортсы или обложка могли остаться старыми.' if mjob.get('partial')
                                                               else 'Прежний вариант на месте. Попробуй ещё раз; повторится — напиши Claude.')}
        return dict(base, kind='table', state='done' if ok_ else 'err', since=mjob.get('at') or base['since'], pct=100.0 if ok_ else None, eta=None,
                    head=('Пересобрано с правками — можно смотреть' if ok_ else 'Пересборка с правками не вышла'),
                    stages=[s, {'k': 'preview', 't': 'Готово', 'st': 'done' if ok_ else 'skip'}], err=er, warn=[], acts=['hide'], note='',
                    t_done=t_prev_last if ok_ else None, t_err=t_prev_last if not ok_ else None)

    if st == 'redo':
        return dict(base, kind='redo', state='run', head='Пересборка заказана — монтаж возьмёт запись в течение 2 минут (под новым номером)',
                    pct=None, eta=None, stages=[{'k': 'queue', 't': 'Пересборка заказана', 'st': 'run',
                                                 'label': 'ждёт монтажа: запись возьмётся с сервера, без скачивания'}], note='')

    rs_note = ''
    if t_rs:
        rs_note = 'Был сбой (%s) — продолжено с того же места, готовое не переделывалось' % str(rz.get('why') or rz.get('step') or 'без подробностей')[:160]
        if st == 'recording' and rz.get('state') == 'wait':
            return dict(base, kind='rec', state='run', head='Был сбой — продолжу с того же места в течение 2 минут', pct=None, eta=None, err=None, warn=[str(rz.get('why') or '')[:200]],
                        stages=[{'k': 'found', 't': 'Запись получена', 'st': 'done', 'at': _iso(t_start), 'note': r.get('file_name') or ''},
                                {'k': 'resume', 't': 'Продолжение после сбоя', 'st': 'run', 'label': 'готовое не переделывается, нажимать ничего не надо (повтор %s из 3)' % (rz.get('n') or 1),
                                 'warn': [str(rz.get('why') or 'причина не записана')[:200]]}],
                        note=worker_note)
    fetch = next((j for j in reversed(jobs) if j.get('kind') == 'fetch' and (t_rs or float(j.get('created') or 0) >= t_rec - 120)), None)
    lo_r = (t_rend or now + 1) - 120
    hi_r = (t_prev or now) + 5
    renders = [j for j in jobs if j.get('kind') == 'render' and lo_r <= float(j.get('created') or 0) <= hi_r]
    if t_rs:   # та же задача могла идти и до сбоя (упал только n8n, сервер монтажа собирал дальше)
        renders = [j for j in jobs if j.get('kind') == 'render' and t_rend and (j.get('status') in ('queued', 'running') or float(j.get('finished') or 0) >= t_rs)]
    S = {k: {'k': k, 't': t, 'st': 'wait'} for k, t in REC_STAGES}
    S['found'].update(st='done', at=_iso(t_start), note=r.get('file_name') or '', **({'warn': [rs_note]} if rs_note else {}))

    # скачивание и лёгкая копия
    if fetch:
        S['fetch'].update(_job_stage(fetch, now, wait_note))
        res = fetch.get('result') or {}
        light = res.get('light') or {}
        if S['fetch']['st'] == 'done':
            dlb = next((b for b in S['fetch'].get('bars') or [] if b.get('k') == 'dl'), None)
            gb = (dlb or {}).get('total_b')
            S['fetch']['note'] = ('запись уже была на сервере — взята готовая, без скачивания' if (light.get('reused') or S['fetch'].get('reused'))
                                  else ('%.1f ГБ' % (gb / 1073741824.0)).replace('.', ',') if gb else '')
            if light.get('stream_error'):
                S['fetch'].setdefault('warn', []).append('Лёгкая копия по ссылке не вышла — сделана из скачанного файла (дольше)')
        media_s = res.get('media_s') or (fetch.get('progress') or {}).get('media_s')
    else:
        media_s = None
        if st == 'recording':
            S['fetch'].update(st='run', label=worker_note or 'передаю запись серверу монтажа')
        elif t_rend:
            S['fetch'].update(st='done')

    # расшифровка и план (и вставки — у записи без сценария)
    f_done = _ts(fetch.get('finished')) if (fetch and fetch.get('status') == 'done') else None
    if t_rend:
        S['transcribe'].update(st='done', at=_iso(t_rend), took=(t_rend - f_done) if f_done else None)
    elif st == 'recording' and (f_done or (not fetch and any(e.get('k') == 'audio' for e in events))):
        aud = [e for e in events if e.get('k') == 'audio']
        t0 = f_done or (aud[0]['at'] if aud else now)
        if aud and aud[-1].get('st') == 'run':
            label = 'готовлю звук для расшифровки'
        else:
            label = 'AssemblyAI расшифровывает речь'
        own = ins.get(r['id'])
        if own and own['total']:
            label = 'Claude расставил вставки, фабрика их делает: %d из %d' % (own['done'], own['total'])
        exp = max(120.0, 0.12 * float(media_s or 1500) + 60)
        S['transcribe'].update(st='run', label=label, since=_iso(t0), exp=exp, el=now - t0)

    # монтаж, проверка кадров, пересборка после проверки
    if renders:
        S['render'].update(_job_stage(renders[0], now, wait_note))
        res = renders[0].get('result') or {}
        if res.get('safe_mode'):
            S['render'].setdefault('warn', []).append('Собрано без эффектов (наезды, звуки, чистка голоса): ' + str(res['safe_mode'])[:120])
        if res.get('gaps_dropped'):
            S['render'].setdefault('warn', []).append('Вклейки «Радара» не собрались — ролик без них')
        fc = res.get('file_check') or {}
        for x in (fc.get('stop') or [])[:3]:
            S['render'].setdefault('warn', []).append('Проверка файла: ' + str(x))
    elif t_rend and st == 'rendering':
        S['render'].update(st='run', label=worker_note or 'план готов — отдаю серверу монтажа')
    elif t_prev:
        S['render'].update(st='done')
    if renders and renders[0].get('status') == 'done':
        r0_end = _ts(renders[0].get('finished')) or now
        if len(renders) >= 2:
            S['qc'].update(st='done', note='Claude нашёл брак — пересобираю без него')
            S['redo'].update(_job_stage(renders[-1], now, wait_note))
        elif t_prev:
            S['qc'].update(st='done', took=t_prev - r0_end)
        elif st == 'rendering':
            fr = [e for e in events if e.get('k') == 'frames' and e['at'] >= r0_end - 5]
            label = ('Claude смотрит кадры вставок' if (fr and fr[-1].get('st') == 'done')
                     else 'режу кадры для проверки' if fr else 'готовлю проверку кадров')
            S['qc'].update(st='run', label=label, since=_iso(r0_end), exp=150.0, el=now - r0_end)
    elif t_prev:
        S['qc'].update(st='done')
    if t_prev:
        S['preview'].update(st='done', at=_iso(t_prev))

    # сбой: К5 упал (status error) или задача сервера монтажа с ошибкой
    state = 'run'
    err = None
    if st == 'error':
        fail = str(r.get('fail') or '')
        k = next((s['k'] for s in S.values() if s.get('st') == 'err'), None) or _fail_stage(fail)
        msg = S[k].get('err') or (fail.split(':', 1)[1].strip() if ':' in fail else fail) or 'монтаж остановился'
        S[k].update(st='err', err=msg[:300])
        hit = False
        for kk, _ in REC_STAGES:
            if kk == k:
                hit = True
            elif hit and S[kk]['st'] in ('wait', 'run'):
                S[kk]['st'] = 'skip'
        err = {'stage': k, 'text': msg[:300], 'hint': _hint(msg, k)}
        state = 'err'
    elif any(s['st'] == 'err' for s in S.values()):   # сервер монтажа уже упал, К5 ещё не заметил
        s = next(s for s in S.values() if s['st'] == 'err')
        err = {'stage': s['k'], 'text': s['err'], 'hint': _hint(s['err'], s['k'])}
        state = 'err'
    elif st in ('preview_ready', 'partial'):
        state = 'done'
    stages = [S[k] for k, _ in REC_STAGES if k != 'redo' or S['redo']['st'] != 'wait']

    # общий процент и сколько осталось (оценка)
    cur = next((s for s in stages if s['st'] in ('run', 'err')), None)
    pct, eta = None, None
    to_prev = typ.get('to_preview') or 25 * 60
    if state == 'done':
        pct = 100.0
    elif cur:
        lo, hi = WEIGHT.get(cur['k'], (0, 100))
        frac = None
        if cur.get('pct') is not None:
            frac = float(cur['pct']) / 100.0
        elif cur.get('exp'):
            frac = min(0.95, cur.get('el', 0) / cur['exp'])
        pct = round(lo + (hi - lo) * (frac or 0), 1)
        trans_left = max(60.0, 0.12 * float(media_s or 1500) + 60)
        if cur['k'] == 'fetch' and cur.get('eta') is not None:
            eta = cur['eta'] + trans_left + to_prev
        elif cur['k'] == 'transcribe':
            eta = max(30.0, cur['exp'] - cur['el']) + to_prev
        elif cur['k'] in ('render', 'redo') and cur.get('eta') is not None:
            eta = cur['eta'] + (150 if cur['k'] == 'render' else 0)
        elif cur['k'] == 'qc':
            eta = max(20.0, cur['exp'] - cur['el'])
    head = (cur.get('label') or cur['t']) if cur and state == 'run' else ''
    if state == 'done':
        head = 'Превью готово — можно смотреть' + (' · весь монтаж %s' % _mins(t_prev - t_start) if t_prev else '')
    elif state == 'err':
        head = 'Остановился на этапе «%s»' % S[err['stage']]['t']
    acts = []
    if state == 'err':
        still = any(j.get('status') in ('running', 'queued') for j in jobs)
        if st == 'error' and not still:
            acts.append('redo')
        if still:
            err['hint'] = 'Сервер монтажа ещё работает над этим выпуском — дождись, пока он закончит, потом «Пересобрать».'
        acts.append('hide')
    elif state == 'done':
        acts.append('hide')
    warn = [x for s in stages for x in (s.get('warn') or [])]
    return dict(base, kind='rec', state=state, head=head, pct=pct, eta=int(eta) if eta else None, stages=stages, err=err,
                warn=warn[-6:], acts=acts, note=worker_note, t_done=t_prev, t_err=_ts(r.get('updated_at')) if state == 'err' else None)


# ---------- «Автоматизация»: ролик с телефона собирает сама Студия (02.01, задача 102, avto.py) ----------
def _avto_item(r: dict, w: dict | None, now: float) -> dict:
    a, st = r.get('avto') if isinstance(r.get('avto'), dict) else {}, r['status']
    jobs, step = [j for j in ((w or {}).get('jobs') or []) if j.get('ep') == r['id']], a.get('step') or 'take'
    busy = (w or {}).get('busy') or {}
    note = 'сервер монтажа занят другим выпуском — ролик следующий' if busy.get('ep') and busy.get('ep') != r['id'] else ''
    names, order = {'take': 'Скачиваю с Диска и слушаю', 'plan': 'Подбираю вставки', 'build': 'Монтаж'}, ['take', 'plan', 'build']
    S = [{'k': 'found', 't': 'Запись получена', 'st': 'done', 'at': _iso(_ts(r['created_at'])), 'note': r.get('file_name') or ''}]
    done = st in ('preview_ready', 'partial')
    for k in order:
        s = {'k': 'fetch' if k == 'take' else 'transcribe' if k == 'plan' else 'render', 't': names[k], 'st': 'wait'}
        if done or order.index(k) < (order.index(step) if step in order else 3):
            s['st'] = 'done'
        elif k == step and st != 'error':
            j = next((x for x in reversed(jobs) if x.get('jid') == a.get('job') or x.get('kind') == ('atake' if k == 'take' else 'abuild')), None) if k != 'plan' else None
            s.update(_job_stage(j, now, note) if j and j.get('status') != 'done' else {'st': 'run', 'label': note or 'минуту'})
        S.append(s)
    err = None
    if st == 'error':
        i = next((n for n, s in enumerate(S) if s['st'] != 'done'), len(S) - 1) if a.get('files') else 1
        S[i].update(st='err', err=str(r.get('fail') or 'не собрался')[:300])
        for s in S[i + 1:]:
            s['st'] = 'skip'
        err = {'stage': 'render', 'text': S[i]['err'], 'hint': 'Открой «Автоматизацию» — там кнопка «Собрать заново».'}
    S.append({'k': 'preview', 't': 'Готово', 'st': 'done' if done else 'skip' if err else 'wait'})
    cur = next((s for s in S if s['st'] == 'run'), None)
    t = _ts(r.get('updated_at')) or now
    return {'id': r['id'], 'title': r.get('title') or r['id'], 'dir': r['direction_id'], 'since': a.get('since') or _iso(_ts(r['created_at'])), 'kind': 'rec', 'state': 'err' if err else 'done' if done else 'run',
            'head': 'Ролик не собрался' if err else 'Ролик готов — посмотри в «Автоматизации»' if done else (cur or {}).get('label') or 'жду очереди', 'pct': 100.0 if done else (cur or {}).get('pct'), 'eta': (cur or {}).get('eta'),
            'stages': S, 'err': err, 'warn': [], 'acts': ['hide'] if err or done else [], 'note': '' if w else 'сервер монтажа не ответил — проценты не видны', 't_done': t if done else None, 't_err': t if err else None}


# ---------- сценарий коротких: вставки готовит КН2, в k_inserts их нет (22.12, задача 73) ----------
def _short_item(r: dict, now: float) -> dict:
    """Раньше короткий сценарий считался как длинный: «Фабрика делает вставки: 0 из 16», а через час — «Сбой», хотя всё готово. Вставки 9:16
    лежат в самом сценарии (script.v.kn2 — сводка КН2); не готовы — монтаж сделает их сам, записывать можно."""
    k = r.get('kn2') if isinstance(r.get('kn2'), dict) else None
    age = now - (_ts(r['created_at']) or now)
    ins = {'k': 'inserts', 't': 'Вставки 9:16', 'st': 'done'}
    if k:
        n, m = int(k.get('ready_n') or 0), int(k.get('total') or 0)
        ins['note'] = 'готово %d из %d' % (n, m)
    elif age < SHORT_WAIT:
        ins.update(st='run', label='КН2 готовит (проверяет каждые 5 минут)')
    else:
        ins['note'] = 'заранее не готовились — сделает монтаж'
    S = [{'k': 'script', 't': 'Сценарий готов', 'st': 'done', 'at': _iso(_ts(r['created_at']))}, ins,
         {'k': 'ready', 't': 'Можно записывать', 'st': 'done' if ins['st'] == 'done' else 'wait'}]
    ready = ins['st'] == 'done'
    return {'id': r['id'], 'kind': 'script', 'title': r.get('title') or r['id'], 'dir': r['direction_id'], 'state': 'ready' if ready else 'run',
            'head': ('Можно записывать · вставки ' + ins['note']) if ready else 'Вставки 9:16: ' + ins['label'], 'pct': None, 'eta': None, 'since': _iso(_ts(r['created_at'])),
            'stages': S, 'failed': [], 'redo_running': False, 'acts': [], 'err': None, 'warn': []}


# ---------- сценарий: вставки и проверка до записи, пока ты читаешь ----------
def _script_item(r: dict, rows: list, precheck_on: bool, now: float) -> dict:
    planned = [str(m) for m in (r.get('planned') or []) if m not in (None, '')]
    by = {str(x['marker']): x for x in rows}
    total = len(set(planned) | set(by)) or 0
    ok = [m for m, x in by.items() if x['status'] == 'ok']
    working = r['status'] == 'script_ready'
    age = now - (_ts(r['created_at']) or now)
    failed = sorted({m for m, x in by.items() if x['status'] not in ('ok', 'pending', 'bad')}
                    | ({m for m in planned if m not in by} if not working else set()))
    bad = sorted(m for m, x in by.items() if x['status'] == 'bad')
    done_n = len(ok) + len(failed) + len(bad)
    S = []
    S.append({'k': 'script', 't': 'Сценарий готов', 'st': 'done', 'at': _iso(_ts(r['created_at']))})
    ins = {'k': 'inserts', 't': 'Вставки', 'pct': round(done_n * 100.0 / total, 1) if total else None,
           'label': 'готово %d из %d' % (len(ok), total) if total else 'фабрика начинает'}
    notes = []
    if failed:
        notes.append('не сделались: ' + _num(failed))
    if working and age > K4_STUCK:
        ins.update(st='err', err='Фабрика вставок не закончила за час — похоже, остановилась',
                   hint='Открой «Журнал» (ошибки n8n) или нажми «Переделать» у неудавшихся вставок.')
    elif working:
        ins.update(st='run')
    else:
        ins.update(st='done', note=' · '.join(['готово %d из %d' % (len(ok), total)] + notes))
    if notes and working:
        ins['note'] = notes[0]
    S.append(ins)
    if precheck_on:
        chk = [x for x in rows if x['status'] in ('ok', 'bad') and x['kind'] not in OWN_KINDS and x['has_path']]
        seen = [x for x in chk if x.get('pc') in ('ok', 'bad', 'skip')]
        skipped = [x for x in chk if x.get('pc') == 'skip']
        pc = {'k': 'precheck', 't': 'Проверка вставок до записи', 'pct': round(len(seen) * 100.0 / len(chk), 1) if chk else None}
        if working:
            pc.update(st='wait', label='начнётся, когда вставки будут готовы')
        elif chk and len(seen) < len(chk):
            busy = any(x.get('pc') == 'pending' for x in chk)
            pc.update(st='run', label=('Claude смотрит кадры: ' if busy else 'ждёт очереди проверки (раз в 3 мин): ') + 'проверено %d из %d' % (len(seen), len(chk)))
        else:
            pc.update(st='done', note='проверено %d' % len(seen) + (' · убрано: ' + ', '.join('№%s (%s)' % (m, (by[m].get('why') or 'брак')[:60]) for m in bad[:4]) if bad else ''))
            if skipped:
                pc['warn'] = ['Не проверилось %d — их посмотрит проверка кадров после монтажа' % len(skipped)]
        if pc['st'] == 'run' and bad:
            pc['note'] = 'убрано: ' + _num(bad)
        S.append(pc)
    ready = all(s['st'] == 'done' for s in S)
    S.append({'k': 'ready', 't': 'Можно записывать', 'st': 'done' if ready else 'wait'})
    cur = next((s for s in S if s['st'] in ('run', 'err')), None)
    state = 'err' if (cur and cur['st'] == 'err') else 'run' if cur else 'ready'
    pct = None
    if cur and cur['k'] == 'inserts':
        pct = round(0.7 * float(cur.get('pct') or 0), 1)
    elif cur and cur['k'] == 'precheck':
        pct = round(70 + 0.3 * float(cur.get('pct') or 0), 1)
    if state == 'ready':
        head = 'Можно записывать · вставки %d из %d' % (len(ok), total) + (' · не сделались: %s' % _num(failed + bad) if (failed or bad) else '')
    elif state == 'err':
        head = cur['err']
    elif cur['k'] == 'inserts':
        head = 'Фабрика делает вставки: %d из %d' % (len(ok), total)
    else:
        head = cur.get('label') or cur['t']
    redo = r.get('redo') if isinstance(r.get('redo'), dict) else None
    redo_run = bool(redo) and (now - (_ts(redo.get('at')) or 0)) < 45 * 60
    acts = ['inserts_redo'] if ((failed or bad) and not working and not redo_run) else []
    return {'id': r['id'], 'kind': 'script', 'title': r.get('title') or r['id'], 'dir': r['direction_id'], 'state': state, 'head': head,
            'pct': pct, 'eta': None, 'since': _iso(_ts(r['created_at'])), 'stages': S, 'failed': (failed + bad)[:60], 'redo_running': redo_run,
            'acts': acts, 'err': {'stage': cur['k'], 'text': cur['err'], 'hint': cur.get('hint', '')} if state == 'err' else None, 'warn': []}


# ---------- снимок для Студии ----------
def _wait_items(w: dict | None, dirs_by_folder: dict, now: float) -> list:
    """06.12 NODA: подпапки выпусков на Диске, которые сервер видит, но ещё не взял в монтаж (ждёт вторую запись или полторы минуты)."""
    out = []
    for v in (w or {}).get('waiting') or []:
        d = dirs_by_folder.get(str(v.get('parent') or '')) or {}
        if d and not d.get('live', True):
            continue
        n = int(v.get('files') or 0)
        left = max(0, int(float(v.get('start_at') or now) - now))
        if n >= 2:
            head = '%d записи на Диске — начну через %s' % (n, _mins(left) if left >= 60 else 'минуту')
            lab = 'жду полторы минуты: вдруг докидываешь ещё файл'
        else:
            head = '1 запись — жду запись телефона'
            lab = 'кинь запись экрана телефона в эту же подпапку; без неё начну через %s' % _mins(left)
        out.append({'id': 'wait:' + str(v.get('id') or ''), 'kind': 'wait', 'state': 'run', 'title': 'Подпапка «%s»' % (v.get('name') or ''),
                    'head': head, 'pct': None, 'dir': d.get('id') or '',
                    'stages': [{'k': 'drive', 't': 'Записи в подпапке на Диске', 'st': 'done', 'note': 'файлов: %d' % n},
                               {'k': 'start', 't': 'Беру в монтаж', 'st': 'wait', 'label': lab},
                               {'k': 'fetch', 't': 'Скачиваю, совмещаю ноутбук и телефон', 'st': 'wait'}]})
    return out


def snapshot() -> dict:
    with _lock:
        if _cache['data'] is not None and time.time() - _cache['at'] < TTL:
            return _cache['data']
    data = _build()
    with _lock:
        _cache.update(at=time.time(), data=data)
    return data


def _build() -> dict:
    now = time.time()
    if not db.table_exists('k_episodes'):
        return {'items': [], 'poll': 30, 'now': _iso(now)}
    dirs = _dirs()
    recs = db.q("""SELECT e.id, e.direction_id, e.status, e.created_at, e.updated_at, e.drive_file_id, e.mode, e.meta->'avto' AS avto,
            e.meta->'timeline' AS tl, e.meta->>'fail' AS fail, e.meta->'montage_job' AS mjob, e.meta->>'file_name' AS file_name, e.meta->'resume' AS resume,
            e.meta->>'live_hide' AS hide,
            coalesce(e.script->>'yt_title', e.script->>'title', s.script->>'yt_title', s.script->>'title') AS title
        FROM k_episodes e LEFT JOIN k_episodes s ON s.id = e.meta->>'script_id'
        WHERE e.mode NOT IN ('sources', 'topic') AND (
            (e.status IN ('recording', 'rendering') AND e.updated_at > now() - interval '8 hours')
            OR (e.status = 'redo' AND e.updated_at > now() - interval '20 minutes')
            OR (e.status IN ('preview_ready', 'partial', 'error') AND e.updated_at > now() - interval '12 hours'))
        ORDER BY (e.status IN ('recording', 'rendering', 'redo')) DESC, e.created_at DESC LIMIT 20""")
    scripts = db.q("""SELECT e.id, e.direction_id, e.status, e.created_at, e.meta->>'live_hide' AS hide, e.meta->'inserts_redo' AS redo, e.script->'v'->'kn2' AS kn2,
            coalesce(e.script->>'yt_title', e.script->>'title', nullif(e.topic, ''), e.id) AS title,
            (SELECT coalesce(jsonb_agg(x->>'marker'), '[]'::jsonb) FROM jsonb_array_elements(
                CASE WHEN jsonb_typeof(e.script->'inserts') = 'array' THEN e.script->'inserts' ELSE '[]'::jsonb END) x
             WHERE coalesce(x->>'marker', '') <> '') AS planned
        FROM k_episodes e
        WHERE e.mode IN ('sources', 'topic') AND e.status IN ('script_ready', 'inserts_ready')
          AND e.created_at > now() - make_interval(hours => %s)
        ORDER BY e.created_at DESC LIMIT 4""", (SCRIPT_HOURS,))
    recs = [r for r in recs if (dirs.get(r['direction_id']) or {'live': True})['live']]
    scripts = [r for r in scripts if (dirs.get(r['direction_id']) or {'live': True})['live']]
    # пересборка заказана, а монтаж уже взял запись под новым номером — старую строку не показываем; сбой — тоже, если запись пошла заново
    newer = {}
    for r in recs:
        if r.get('drive_file_id'):
            newer[r['drive_file_id']] = max(newer.get(r['drive_file_id'], 0), _ts(r['created_at']) or 0)
    recs = [r for r in recs if not (r['status'] in ('redo', 'error') and r.get('drive_file_id')
                                    and newer.get(r['drive_file_id'], 0) > (_ts(r['created_at']) or 0))]
    ids = [r['id'] for r in recs]
    ins_rows = db.q("""SELECT episode_id, marker, kind, status, path IS NOT NULL AS has_path, spec->>'precheck' AS pc,
            spec->>'precheck_why' AS why FROM k_inserts WHERE episode_id = ANY(%s)""",
                    (ids + [s['id'] for s in scripts],)) if (db.table_exists('k_inserts') and (ids or scripts)) else []
    ins = {}
    for x in ins_rows:
        c = ins.setdefault(x['episode_id'], {'total': 0, 'done': 0, 'rows': []})
        c['total'] += 1
        c['done'] += 1 if x['status'] != 'pending' else 0
        c['rows'].append(x)
    w = _worker(ids)   # 06.12: спрашиваем и без выпусков — подпапки, которые сервер ждёт
    typ = typical() if recs else {}
    items = []
    for r in recs:
        try:
            it = _avto_item(r, w, now) if r.get('mode') == 'arec' else _rec_item(r, w, ins, typ, now)
        except Exception as e:  # один выпуск не должен ронять весь ход
            log.warning('ход выпуска %s: %s', r['id'], e)
            continue
        hide = _ts(r.get('hide'))
        if it['state'] == 'done' and (not it.get('t_done') or now - it['t_done'] > DONE_SHOW or (hide and hide >= it['t_done'])):
            continue
        if it['state'] == 'err' and (now - (it.get('t_err') or now) > ERR_SHOW or (hide and hide >= (it.get('t_err') or 0))):
            continue
        if it['kind'] == 'rec' and r['status'] in ('preview_ready', 'partial') and it['state'] != 'done':
            continue
        if r['status'] == 'redo' and now - (_ts(r['updated_at']) or now) > REDO_SHOW:
            continue
        items.append(it)
    try:
        items += _wait_items(w, {str(d.get('folder') or ''): dict(d, id=k) for k, d in dirs.items() if d.get('folder')}, now)
    except Exception as e:  # noqa
        log.warning('подпапки на Диске: %s', e)
    for s in scripts:
        if s.get('hide'):
            continue
        try:
            if (dirs.get(s['direction_id']) or {}).get('format') == 'vertical':
                items.append(_short_item(s, now))
                continue
            items.append(_script_item(s, (ins.get(s['id']) or {}).get('rows') or [], (dirs.get(s['direction_id']) or {}).get('precheck', False), now))
        except Exception as e:
            log.warning('ход сценария %s: %s', s['id'], e)
    for it in items:
        d = dirs.get(it['dir']) or {}
        it['dir_name'], it['color'], it['format'] = d.get('name') or it['dir'] or '', d.get('color') or '', d.get('format') or 'horizontal'
        for k in ('t_done', 't_err'):
            it.pop(k, None)
        for s in it['stages']:
            s.pop('el', None)
            s.pop('exp', None)
    order = {'err': 0, 'run': 1, 'done': 2, 'ready': 3}
    items.sort(key=lambda x: (order.get(x['state'], 4), 0 if x['kind'] != 'script' else 1, x.get('format') == 'vertical'))   # длинный — раньше короткого
    running = any(x['state'] == 'run' for x in items)
    wk = None
    if w is not None and not w.get('old'):
        wk = {'ok': True, 'busy': bool(w.get('busy')), 'queued': w.get('queued') or 0, 'progress': w.get('on', True)}
    elif ids:
        wk = {'ok': False}
    return {'items': items, 'poll': 2 if running else 15, 'now': _iso(now), 'worker': wk}


def hide(eid: str, actor: str = 'owner') -> dict:
    """Убрать готовое или сбой из «Хода выпуска» (выпуск не трогаем: только метка в meta)."""
    if not db.table_exists('k_episodes'):
        raise LookupError('Выпусков пока нет')
    n = db.x("UPDATE k_episodes SET meta = coalesce(meta, '{}'::jsonb) || %s WHERE id = %s",
             (Jsonb({'live_hide': dt.datetime.now(dt.timezone.utc).isoformat()}), str(eid)[:120]))
    if not n:
        raise LookupError('Нет такого выпуска')
    db.audit(actor, 'live_hide', {'id': eid})
    with _lock:
        _cache.update(at=0.0, data=None)
    return {'ok': True}


def drop_cache() -> None:
    with _lock:
        _cache.update(at=0.0, data=None)

