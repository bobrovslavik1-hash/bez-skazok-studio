"""Память движка процессов: запуски, выходы узлов, кто ведёт каждый процесс.

Каждый выполненный узел пишется сразу: Студия перезапустилась посреди процесса — он продолжится со следующего узла, а не с начала.
Выход узла — сжатый JSON как есть (порядок полей сохраняется: код узлов на него опирается). Номера запусков начинаются с 5 триллионов —
не пересекаются с номерами запусков n8n: журнал, расходы и «Ход выпуска» узнают чужой запуск по номеру.
Пустые проверки по расписанию («новых записей нет») не пишем вовсе: у процесса только отметка «последняя проверка»."""
import json
import zlib

from .. import db

FIRST_ID = 5_000_000_000_001
DDL = f"""
CREATE SEQUENCE IF NOT EXISTS studio_flow_run_seq START {FIRST_ID};
CREATE TABLE IF NOT EXISTS studio_flow_runs (
  id BIGINT PRIMARY KEY DEFAULT nextval('studio_flow_run_seq'), flow_id TEXT NOT NULL, name TEXT NOT NULL DEFAULT '',
  mode TEXT NOT NULL DEFAULT 'trigger', status TEXT NOT NULL DEFAULT 'running', trigger_node TEXT NOT NULL DEFAULT '',
  stack TEXT, node TEXT, last_node TEXT, error JSONB, notes JSONB NOT NULL DEFAULT '{{}}', parent_id BIGINT, parent_key TEXT,
  owner TEXT, resumes INT NOT NULL DEFAULT 0, episode_id TEXT,
  started_at TIMESTAMPTZ NOT NULL DEFAULT now(), stopped_at TIMESTAMPTZ, beat_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS studio_flow_runs_flow ON studio_flow_runs (flow_id, id DESC);
CREATE INDEX IF NOT EXISTS studio_flow_runs_at ON studio_flow_runs (started_at DESC);
CREATE INDEX IF NOT EXISTS studio_flow_runs_live ON studio_flow_runs (id) WHERE status = 'running';
CREATE INDEX IF NOT EXISTS studio_flow_runs_parent ON studio_flow_runs (parent_id) WHERE parent_id IS NOT NULL;
CREATE TABLE IF NOT EXISTS studio_flow_nodes (
  run_id BIGINT NOT NULL REFERENCES studio_flow_runs(id) ON DELETE CASCADE, seq INT NOT NULL, node TEXT NOT NULL, run_index INT NOT NULL,
  status TEXT NOT NULL DEFAULT 'success', started_at TIMESTAMPTZ NOT NULL DEFAULT now(), ms INT NOT NULL DEFAULT 0, src JSONB, out BYTEA,
  error JSONB, PRIMARY KEY (run_id, seq));
CREATE TABLE IF NOT EXISTS studio_flow_state (
  flow_id TEXT PRIMARY KEY, on_studio BOOLEAN NOT NULL DEFAULT FALSE, since TIMESTAMPTZ, changed_by TEXT, stat TEXT,
  last_tick TIMESTAMPTZ, ticks BIGINT NOT NULL DEFAULT 0, note TEXT);
"""


def ensure() -> None:
    db.x(DDL)


def pack(v) -> bytes:
    return zlib.compress(json.dumps(v, ensure_ascii=False, separators=(',', ':')).encode('utf-8', 'surrogatepass'), 1)


def unpack(b):
    return json.loads(zlib.decompress(bytes(b)).decode('utf-8', 'surrogatepass')) if b is not None else None


def clean(v):
    """Для столбцов JSONB: Postgres не принимает нулевой символ и половинки эмодзи."""
    s = json.dumps(v, ensure_ascii=True, default=str)
    if '\\u0000' in s or '\\ud' in s:
        s = json.dumps(_scrub(v), ensure_ascii=True, default=str)
    return db.Jsonb(json.loads(s))


def _scrub(v):
    if isinstance(v, str):
        return v.replace('\x00', '').encode('utf-8', 'replace').decode('utf-8')
    if isinstance(v, dict):
        return {_scrub(k): _scrub(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_scrub(x) for x in v]
    return v


# ---------- запуски ----------
def new_run(flow_id: str, name: str, mode: str, trigger: str, owner: str, parent=None, key=None, started=None) -> int:
    return db.q1('INSERT INTO studio_flow_runs (flow_id, name, mode, trigger_node, owner, parent_id, parent_key, started_at) '
                 'VALUES (%s, %s, %s, %s, %s, %s, %s, coalesce(%s, now())) RETURNING id',
                 (flow_id, name, mode, trigger, owner, parent, key, started))['id']


def next_id() -> int:
    """Номер запуска до первой записи: выражениям нужен $execution.id, а пустой запуск в базу не попадёт."""
    return db.q1("SELECT nextval('studio_flow_run_seq') AS id")['id']


def save(run: dict, rows: list, stack: list, node: str | None) -> None:
    """Строка запуска (первый раз — вставить), новые узлы и стопка «что дальше» — одной записью."""
    with db.pool.connection() as c, c.transaction():
        c.execute('INSERT INTO studio_flow_runs (id, flow_id, name, mode, trigger_node, owner, parent_id, parent_key, started_at, stack, node, last_node, episode_id) '
                  'VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (id) DO UPDATE SET stack = EXCLUDED.stack, node = EXCLUDED.node, '
                  'last_node = coalesce(EXCLUDED.last_node, studio_flow_runs.last_node), episode_id = coalesce(studio_flow_runs.episode_id, EXCLUDED.episode_id), beat_at = now()',
                  (run['id'], run['flow_id'], run['name'], run['mode'], run['trigger'], run['owner'], run.get('parent'), run.get('key'), run['started'],
                   json.dumps(stack, ensure_ascii=False), node, run.get('last'), run.get('episode')))
        for r in rows:
            c.execute('INSERT INTO studio_flow_nodes (run_id, seq, node, run_index, status, started_at, ms, src, out, error) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) '
                      'ON CONFLICT (run_id, seq) DO NOTHING',
                      (run['id'], r['seq'], r['node'], r['run'], r['status'], r['at'], r['ms'], clean(r['src']) if r['src'] else None, pack(r['out']),
                       clean(r['error']) if r.get('error') else None))


def finish(rid: int, status: str, error=None, last=None) -> None:
    db.x('UPDATE studio_flow_runs SET status = %s, error = %s, last_node = coalesce(%s, last_node), node = NULL, stack = NULL, stopped_at = now(), beat_at = now() WHERE id = %s',
         (status, clean(error) if error else None, last, rid))


def note(rid: int, key: str, value) -> None:
    """Заметка узла, которая переживёт перезапуск (адрес начатой загрузки на YouTube)."""
    db.x('UPDATE studio_flow_runs SET notes = notes || %s WHERE id = %s', (clean({key: value}), rid))


def beat(ids: list) -> None:
    if ids:
        db.x('UPDATE studio_flow_runs SET beat_at = now() WHERE id = ANY(%s)', (ids,))


def own(rid: int, owner: str) -> None:
    """Запуск продолжает эта Студия."""
    db.x('UPDATE studio_flow_runs SET owner = %s, resumes = resumes + 1, beat_at = now() WHERE id = %s', (owner, rid))


def run_row(rid):
    return db.q1('SELECT * FROM studio_flow_runs WHERE id = %s', (int(rid),))


def nodes_of(rid) -> list:
    rows = db.q('SELECT * FROM studio_flow_nodes WHERE run_id = %s ORDER BY seq', (int(rid),))
    for r in rows:
        r['out'] = unpack(r['out'])
    return rows


def purge() -> int:
    """Уборка: удачные запуски — 3 дня (расходы Claude к этому времени посчитаны), с ошибкой — 14."""
    return db.x("DELETE FROM studio_flow_runs WHERE status <> 'running' AND started_at < now() - CASE WHEN status = 'success' THEN interval '3 days' ELSE interval '14 days' END")


# ---------- кто ведёт процесс ----------
def state(flow_id: str) -> dict:
    return db.q1('SELECT * FROM studio_flow_state WHERE flow_id = %s', (flow_id,)) or {'flow_id': flow_id, 'on_studio': False, 'since': None, 'changed_by': None,
                                                                                  'stat': None, 'last_tick': None, 'ticks': 0, 'note': None}


def states() -> dict:
    return {r['flow_id']: r for r in db.q('SELECT * FROM studio_flow_state')}


def set_state(flow_id: str, on: bool, actor: str, note_: str | None = None) -> None:
    db.x('INSERT INTO studio_flow_state (flow_id, on_studio, since, changed_by, note) VALUES (%s, %s, now(), %s, %s) '
         'ON CONFLICT (flow_id) DO UPDATE SET on_studio = EXCLUDED.on_studio, since = now(), changed_by = EXCLUDED.changed_by, note = EXCLUDED.note', (flow_id, on, actor, note_))


def tick(flow_id: str) -> None:
    db.x('INSERT INTO studio_flow_state (flow_id, last_tick, ticks) VALUES (%s, now(), 1) ON CONFLICT (flow_id) DO UPDATE SET last_tick = now(), ticks = studio_flow_state.ticks + 1', (flow_id,))


def stat_get(flow_id: str) -> dict:
    s = state(flow_id).get('stat')
    try:
        return json.loads(s) if s else {}
    except ValueError:
        return {}


def stat_set(flow_id: str, data: dict) -> None:
    """Память процесса между запусками ($getWorkflowStaticData): у К8-Р там номера заданий YouTube Reporting."""
    db.x('INSERT INTO studio_flow_state (flow_id, stat) VALUES (%s, %s) ON CONFLICT (flow_id) DO UPDATE SET stat = EXCLUDED.stat',
         (flow_id, json.dumps(data, ensure_ascii=False)))
