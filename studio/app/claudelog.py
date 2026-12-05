"""Журнал задач Claude (05.12): два аккаунта Claude передают друг другу работу — задача, план, шаги, что дальше."""
from . import db


def _iso(rows):
    for r in rows:
        for k in ('created_at', 'updated_at', 'at'):
            if r.get(k):
                r[k] = r[k].isoformat()
    return rows


def start(title: str, request: str, plan: str, touches: str = '', account: str = '') -> dict:
    r = db.q1('INSERT INTO studio_claude_tasks (title, request, plan, touches, account) VALUES (%s,%s,%s,%s,%s) RETURNING id',
              (title[:300], request[:4000], plan[:4000], touches[:1000], account[:40]))
    db.audit('claude-' + (account or 'mcp'), 'task_start', {'id': r['id'], 'title': title[:200]})
    return {'ok': True, 'task_id': r['id']}


def step(task_id: int, done: str, changed: str = '', next_: str = '', account: str = '', plan: str = '') -> dict:
    if not db.q1('SELECT id FROM studio_claude_tasks WHERE id=%s', (task_id,)):
        return {'error': 'нет такой задачи'}
    db.x('INSERT INTO studio_claude_steps (task_id, account, done, changed, next) VALUES (%s,%s,%s,%s,%s)',
         (task_id, account[:40], done[:3000], changed[:2000], next_[:1000]))
    db.x('UPDATE studio_claude_tasks SET updated_at=now()' + (', plan=%s' if plan else '') + ' WHERE id=%s',
         (plan[:4000], task_id) if plan else (task_id,))
    return {'ok': True}


def finish(task_id: int, result: str, status: str = 'done', account: str = '') -> dict:
    status = status if status in ('done', 'dropped', 'open') else 'done'
    n = db.x('UPDATE studio_claude_tasks SET status=%s, result=%s, updated_at=now() WHERE id=%s', (status, result[:3000], task_id))
    db.audit('claude-' + (account or 'mcp'), 'task_finish', {'id': task_id, 'status': status})
    return {'ok': bool(n)}


def tasks(view: str = 'open', limit: int = 10) -> list:
    where = "WHERE status='open'" if view == 'open' else ''
    ts = _iso(db.q(f'SELECT * FROM studio_claude_tasks {where} ORDER BY updated_at DESC LIMIT %s', (max(1, min(limit, 50)),)))
    for t in ts:
        t['steps'] = _iso(db.q('SELECT account, done, changed, next, at FROM studio_claude_steps WHERE task_id=%s ORDER BY at DESC LIMIT 20',
                               (t['id'],)))[::-1]
    return ts
