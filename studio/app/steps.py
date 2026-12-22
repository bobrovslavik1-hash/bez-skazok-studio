"""Шаги выпуска (22.12, Главный план 10.2–10.3, задача 70): сбой повторяет один шаг, а не весь монтаж.

plan_check — «План монтажа в коде» (fx_plan_py): пока выключен, К5 считает план в n8n, а сервер монтажа — тот же план рядом
(meta.stats.plan_py: same, diff). PLAN_NEED записей подряд без отличий — включаем сами один раз и пишем в Telegram; выключил владелец —
больше не включаем. Разошлись — одно сообщение на выпуск: монтаж шёл по плану n8n, ролик это не трогает."""
import logging
import time

from . import config, db

log = logging.getLogger('studio.steps')
PLAN_NEED = 5   # записей подряд без отличий (решение Алекса — Главный план 10.3: «пять выпусков считают оба, потом Python»)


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
    while True:
        try:
            plan_check()
        except Exception:  # фоновая задача не должна падать навсегда
            log.exception('сверка планов монтажа')
        time.sleep(300)
