"""Шаги выпуска (22.12, Главный план 10.2–10.3, задача 70): сбой повторяет один шаг, а не весь монтаж.

Кто что делает: сервер монтажа отмечает шаги в папке выпуска (worker/steps.py) и сам повторяет скачивание и сборку; упал процесс К5 —
функция базы k_montage_failed решает, продолжать ли (её зовёт обработчик «К5 · 🚑 Сбой монтажа»), и К5 берёт тот же номер снова:
готовые шаги проходят за секунды. Здесь — то, чего они не видят:
watch — запуск К5 кончился, а обработчик сбоя не сработал (остановлен вручную, n8n не успел или не смог его позвать): выпуск висел бы
«в монтаже» два часа. Спрашиваем n8n, жив ли запуск (meta.k5_exec), и зовём ту же k_montage_failed. Ждёт продолжения слишком долго — «Ошибка» и сообщение.
sync — копия отметок сервера монтажа в базу (k_steps): сколько длился каждый шаг, с какой попытки (папки живут 7 дней, таблица — всегда).
plan_check — «План монтажа в коде» (fx_plan_py): пока выключен, К5 считает план в n8n, а сервер монтажа — тот же план рядом
(meta.stats.plan_py: same, diff). PLAN_NEED записей подряд без отличий — включаем сами один раз и пишем в Telegram; выключил владелец —
больше не включаем. Разошлись — одно сообщение на выпуск: монтаж шёл по плану n8n, ролик это не трогает."""
import datetime as dt
import logging
import time

import httpx

from . import config, db, n8n

log = logging.getLogger('studio.steps')
PLAN_NEED = 5   # записей подряд без отличий (решение Алекса — Главный план 10.3: «пять выпусков считают оба, потом Python»)
QUIET_S = 180   # столько секунд выпуск не менялся — пора спросить n8n, жив ли запуск (раньше — его, возможно, уже разбирает обработчик сбоя)
WAIT_S = 1800   # ждёт продолжения дольше получаса, а сервер свободен — К5 запись не берёт
NAMES = {'fetch': 'Скачивание', 'audio': 'Звук', 'asr': 'Расшифровка', 'plan': 'План монтажа', 'render': 'Сборка', 'frames': 'Кадры для проверки',
         'k5': 'Сбой К5', 'take': 'Запись взята в монтаж'}


# ---------- монтаж оборвался, а обработчик сбоя этого не видел ----------
def watch(ws: str = config.WORKSPACE) -> list:
    """Выпуски «в монтаже», чей запуск К5 уже закончился, → k_montage_failed. Вернёт её ответы и то, что пометила сама."""
    done = []
    if not db.table_exists('k_episodes') or not (n8n.enabled() or n8n.own_any()):
        return done
    # 22.12 (задача 72): и короткие (КН3 — meta.kn3_exec): n8n перезапустился посреди монтажа — выпуск не висит и не держит длинные
    # 28.12: короткий пересобирается на столе («vdesk», 10–15 минут) — запуск КН3 давно закончен, но это не сбой: раньше сторож через три
    # минуты объявлял ошибку, и запись бралась в монтаж второй раз
    for r in db.q("""SELECT id, direction_id, coalesce(meta->>'k5_exec', meta->>'kn3_exec') AS ex, coalesce(meta->'resume'->>'state', '') AS state, meta->'resume'->>'why' AS why
            FROM k_episodes WHERE status IN ('recording', 'rendering') AND mode IN ('rec', 'free', 'vrec') AND coalesce(meta->>'montage_job', '') = ''
              AND coalesce(meta->>'k5_exec', meta->>'kn3_exec', '') <> '' AND created_at > now() - interval '3 days'
              AND NOT EXISTS (SELECT 1 FROM studio_settings v WHERE v.workspace_id = %s AND v.key = 'vdesk:' || k_episodes.id AND v.value->'job'->>'status' = 'running')
              AND updated_at < now() - make_interval(secs => CASE WHEN meta->'resume'->>'state' = 'wait' THEN %s ELSE %s END)""", (ws, WAIT_S, QUIET_S)):
        if r['state'] == 'wait':
            busy = db.q1("""SELECT 1 FROM k_episodes WHERE id <> %s AND status IN ('recording', 'rendering') AND updated_at > now() - interval '2 hours'
                AND coalesce(meta->'resume'->>'state', '') <> 'wait' LIMIT 1""", (r['id'],))
            if busy:   # сервер собирает другой выпуск — подождём, это нормально
                continue
            if db.x("""UPDATE k_episodes SET status = 'error', updated_at = now(), meta = meta || jsonb_build_object('fail', 'Продолжение: К5 не взял запись снова',
                    'resume', (meta->'resume') || '{"state": "fail"}'::jsonb) WHERE id = %s AND status = 'recording' AND meta->'resume'->>'state' = 'wait'""", (r['id'],)):
                db.notify(f'⚠️ Монтаж не продолжился: {r["id"]}\nБыл сбой: {(r["why"] or "")[:200]}\nК5 полчаса не берёт запись снова — проверь, что она лежит в папке '
                          'направления на Диске и направление включено. Потом нажми «Пересобрать» в Студии.', 'episode', ws)
                done.append({'id': r['id'], 'act': 'wait_too_long'})
            continue
        try:
            st = str(n8n.execution(r['ex'], with_data=False).get('status') or '')
        except n8n.N8nError as e:
            if '404' not in str(e):   # n8n сам сейчас не отвечает — спросим через минуту
                log.info('запуск %s выпуска %s: %s', r['ex'], r['id'], e)
                continue
            st = 'gone'
        if st in ('running', 'waiting', 'new', ''):
            continue
        who = 'в Студии' if n8n.is_own(r['ex']) else 'в n8n'
        why = f'Монтаж остановлен вручную {who}' if st == 'canceled' else f'Запуск монтажа {who} оборвался ({"Студия перезапускалась" if n8n.is_own(r["ex"]) else "n8n перезапускался"})' \
            if st in ('crashed', 'gone') else f'Запуск монтажа {who} закончился ({st}), а выпуск не готов'
        res = db.q1('SELECT k_montage_failed(%s, %s, %s) AS r', (why, r['ex'], r['id']))['r']
        log.warning('выпуск %s: %s → %s', r['id'], why, res)
        done += res or []
    return done + watch_short_files(ws)


def watch_short_files(ws: str = config.WORKSPACE) -> list:
    """22.12 (задача 72) короткие: файл отмечен («Отметить файл»), а выпуска нет — КН3 упал между ними, и запись молча пропала бы.
    Через 3 минуты — снова «новая» (КН3 возьмёт сам), до 3 раз; потом — сообщение."""
    done = []
    if not db.table_exists('k_files') or not db.table_exists('k_steps'):
        return done
    for f in db.q("""SELECT k.drive_file_id AS id, k.name FROM k_files k JOIN studio_directions d ON d.workspace_id = %s AND d.id = k.direction_id
            WHERE d.format = 'vertical' AND k.episode_id IS NULL AND k.seen_at BETWEEN now() - interval '6 hours' AND now() - interval '3 minutes'
              AND NOT EXISTS (SELECT 1 FROM k_episodes e WHERE e.drive_file_id = k.drive_file_id)
              AND NOT EXISTS (SELECT 1 FROM k_steps s WHERE s.episode_id = 'file:' || k.drive_file_id AND s.step = 'take' AND s.status = 'lost')""", (ws,)):
        n = db.q1("""INSERT INTO k_steps (episode_id, step, status, started_at, finished_at, attempt, fails, error) VALUES (%s, 'take', 'err', now(), now(), 1, 1, 'КН3 не завёл выпуск')
            ON CONFLICT (episode_id, step) DO UPDATE SET finished_at = now(), attempt = k_steps.attempt + 1, fails = k_steps.fails + 1, updated_at = now() RETURNING attempt""",
                  ('file:' + f['id'],))['attempt']
        if n <= 3:
            db.x('DELETE FROM k_files WHERE drive_file_id = %s', (f['id'],))
        else:
            db.x("UPDATE k_steps SET status = 'lost' WHERE episode_id = %s AND step = 'take'", ('file:' + f['id'],))
            db.notify(f'⚠️ Короткие: запись «{f["name"] or f["id"]}» не взялась в монтаж, пробовал 4 раза. Напиши Claude: «Короткие новости, восстановление».', 'episode', ws)
        done.append({'file': f['id'], 'act': 'retake' if n <= 3 else 'lost', 'n': n})
    return done


# ---------- отметки шагов сервера монтажа → база ----------
def _ts(v):
    return dt.datetime.fromtimestamp(float(v), dt.timezone.utc) if v else None


def sync() -> int:
    """Отметки шагов сервера монтажа → k_steps (сколько строк записано или обновлено)."""
    if not config.WORKER_KEY:
        return 0
    try:
        r = httpx.get(config.WORKER_URL + '/steps', headers={'X-Worker-Key': config.WORKER_KEY}, timeout=10)
        data = r.json().get('steps') if r.status_code == 200 else None
    except (httpx.HTTPError, ValueError, AttributeError):
        return 0
    n = 0
    for ep, st in (data or {}).items():
        for name, x in (st or {}).items():
            n += db.x("""INSERT INTO k_steps (episode_id, step, status, input_hash, artifact_path, started_at, finished_at, seconds, attempt, fails, reused, error, note)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (episode_id, step) DO UPDATE SET status = EXCLUDED.status,
                    input_hash = EXCLUDED.input_hash, artifact_path = EXCLUDED.artifact_path, started_at = EXCLUDED.started_at, finished_at = EXCLUDED.finished_at,
                    seconds = EXCLUDED.seconds, attempt = EXCLUDED.attempt, fails = EXCLUDED.fails, reused = EXCLUDED.reused, error = EXCLUDED.error,
                    note = EXCLUDED.note, updated_at = now()
                WHERE (k_steps.status, k_steps.finished_at, k_steps.attempt, k_steps.reused, k_steps.input_hash, k_steps.fails)
                    IS DISTINCT FROM (EXCLUDED.status, EXCLUDED.finished_at, EXCLUDED.attempt, EXCLUDED.reused, EXCLUDED.input_hash, EXCLUDED.fails)""",
                      (str(ep)[:120], str(name)[:40], x.get('st'), x.get('fp'), ', '.join(x.get('files') or [])[:300] or None, _ts(x.get('at')), _ts(x.get('end')),
                       x.get('secs'), int(x.get('try') or 1), int(x.get('fails') or 0), int(x.get('reused') or 0), (x.get('err') or x.get('last_err') or None),
                       x.get('note') or None))
    return n


def show(eid: str = '', limit: int = 5) -> list:
    """Шаги выпусков словами: сколько длился каждый, попытки, сбои. eid — один выпуск, пусто — последние limit."""
    if not db.table_exists('k_steps'):
        return []
    ids = [eid] if eid else [r['id'] for r in db.q("""SELECT s.episode_id AS id FROM k_steps s WHERE s.episode_id NOT LIKE 'file:%%'
        GROUP BY 1 ORDER BY max(s.started_at) DESC NULLS LAST LIMIT %s""", (max(1, min(int(limit), 30)),))]
    out = []
    for i in ids:
        rows = db.q('SELECT * FROM k_steps WHERE episode_id = %s ORDER BY started_at NULLS LAST', (i,))
        e = db.q1("SELECT status, meta->'resume' AS resume FROM k_episodes WHERE id = %s", (i,)) or {}
        out.append({'id': i, 'status': e.get('status'), 'resume': e.get('resume'), 'steps': [
            {'step': x['step'], 'name': NAMES.get(x['step'], x['step']), 'status': x['status'], 'seconds': x['seconds'], 'attempt': x['attempt'], 'fails': x['fails'],
             'reused': x['reused'], 'started_at': x['started_at'].isoformat() if x['started_at'] else None, 'error': x['error'], 'note': x['note'], 'files': x['artifact_path']} for x in rows]})
    return out


# ---------- план монтажа: n8n и код считают одно и то же? ----------
def plan_state(did: str) -> dict:
    """Сверка планов у направления: сколько записей подряд совпало (новые сверху; «Пересобрать» той же записи — одна запись)."""
    rows = db.q("""SELECT id, created_at, p FROM (
            SELECT DISTINCT ON (coalesce(nullif(drive_file_id, ''), id)) id, created_at, meta->'stats'->'plan_py' AS p FROM k_episodes
            WHERE direction_id = %s AND mode NOT IN ('sources', 'topic') AND jsonb_typeof(meta->'stats'->'plan_py') = 'object'
              AND created_at > now() - interval '60 days'
            ORDER BY coalesce(nullif(drive_file_id, ''), id), created_at DESC) x ORDER BY created_at DESC LIMIT 20""", (did,))
    run = 0
    for r in rows:
        if r['p'].get('same') is not True or r['p'].get('v') != rows[0]['p'].get('v'):
            break
        run += 1
    last = rows[0] if rows else None
    return {'run': run, 'need': PLAN_NEED, 'last': last and {'id': last['id'], 'same': last['p'].get('same') is True, 'v': last['p'].get('v'),
                                                          'diff': (last['p'].get('diff') or [])[:8], 'error': last['p'].get('error')}}


def plan_check(ws: str = config.WORKSPACE) -> list:
    """Включить «План монтажа в коде» там, где планы совпали PLAN_NEED записей подряд. Вернёт, что сделано: [(направление, 'on' | 'diff')]."""
    done = []
    if not db.table_exists('k_episodes'):
        return done
    for d in db.q("SELECT id, name, fx_plan_py FROM studio_directions WHERE workspace_id = %s AND format <> 'vertical'", (ws,)):
        if str(d.get('fx_plan_py') or '').upper() == 'TRUE':
            continue
        key, st = 'plan_check:' + d['id'], plan_state(d['id'])
        mem = db.get_setting(key, {}, ws) or {}
        last = st['last']
        if not last:
            continue
        if last['same'] is False and mem.get('told') != last['id']:
            what = '; '.join(last['diff'][:3]) or last['error'] or 'без подробностей'
            db.set_setting(key, dict(mem, told=last['id']), ws)
            db.notify(('🔎 План монтажа: код и n8n посчитали по-разному' if last['diff'] else '🔎 План монтажа: сервер не посчитал свой план для сверки')
                      + f' — {last["id"]}. Ролик собран по плану n8n, как всегда. Тебе делать ничего не надо, при случае напиши Claude «план разошёлся».\n{what[:500]}', 'episode', ws)
            done.append((d['id'], 'diff'))
        elif st['run'] >= PLAN_NEED and not mem.get('on_at'):   # один раз: выключил владелец — больше сами не включаем
            db.x("UPDATE studio_directions SET fx_plan_py = 'TRUE', updated_at = now(), updated_by = 'studio' WHERE workspace_id = %s AND id = %s", (ws, d['id']))
            db.set_setting(key, dict(mem, on_at=time.time(), run=st['run'], v=last['v']), ws)
            db.audit('studio', 'plan_py_on', {'direction': d['id'], 'run': st['run'], 'v': last['v']}, ws)
            db.notify(f'✅ «{d["name"]}»: план монтажа теперь считает код сервера, а не n8n — {st["run"]} записей подряд оба дали одно и то же. '
                      'Прежний план n8n остался запасным. Делать ничего не надо.', 'episode', ws)
            done.append((d['id'], 'on'))
    return done


def loop() -> None:
    time.sleep(60)
    n = 0
    while True:
        for what, every in ((watch, 1), (sync, 2), (plan_check, 5)):   # раз в столько минут
            if n % every:
                continue
            try:
                what()
            except Exception:  # фоновая задача не должна падать навсегда
                log.exception('шаги выпуска: %s', what.__name__)
        n += 1
        time.sleep(60)
