"""Проверка «Хода выпуска» (studio/app/live.py, 05.12) на настоящей Postgres без Студии и без сервера монтажа.
База — через psql (PGHOST/PGPORT/PGUSER/PGDATABASE; таблицы — worker/schema.sql и миграции db.py уже применены),
ответ сервера монтажа /progress — подставной. Засеваем выпуски на всех этапах и сверяем, что видит Студия:
сценарий (вставки, проверка до записи), запись (скачивание, расшифровка, монтаж, проверка кадров), сбой, готово,
пересборка с монтажного стола, заказанная пересборка, выключенное направление.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/live_check.py"""
import json, os, subprocess, sys, time, types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..'))
for name in ('httpx', 'psycopg', 'psycopg.types', 'psycopg.types.json'):   # без сетевых пакетов — заглушки
    try:
        __import__(name)
    except ImportError:
        m = types.ModuleType(name)
        m.HTTPError = Exception
        m.Jsonb = lambda v: ('__jsonb__', v)
        sys.modules[name] = m


def _lit(v):
    if v is None:
        return 'NULL'
    if isinstance(v, tuple) and v and v[0] == '__jsonb__':
        return _lit(json.dumps(v[1], ensure_ascii=False)) + '::jsonb'
    if type(v).__name__ in ('Jsonb', 'Json') and hasattr(v, 'obj'):   # настоящий psycopg установлен (CI) — Jsonb из live.py
        return _lit(json.dumps(v.obj, ensure_ascii=False, default=str)) + '::jsonb'
    if isinstance(v, bool):
        return 'TRUE' if v else 'FALSE'
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, (list, tuple)):
        return 'ARRAY[%s]::text[]' % ','.join(_lit(x) for x in v) if v else "ARRAY[]::text[]"
    return "'" + str(v).replace("'", "''") + "'"


def _sql(sql, params):
    parts = sql.split('%s')
    if params is None:
        return sql
    assert len(parts) == len(params) + 1, (sql, params)
    return ''.join(p + (_lit(params[i]) if i < len(params) else '') for i, p in enumerate(parts))


def psql(sql):
    r = subprocess.run(['psql', '-X', '-At', '-v', 'ON_ERROR_STOP=1', '-c', sql], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr.strip()[:800])
    return r.stdout


fdb = types.ModuleType('studio.app.db')


def q(sql, params=None):
    s = _sql(sql, params).strip().rstrip(';')
    if not s.lower().startswith(('select', 'with')):
        psql(s)
        return []
    out = psql("SELECT coalesce(json_agg(q_), '[]'::json) FROM (%s) q_" % s).strip()   # своё имя: столбец «t» не путается со строкой
    return json.loads(out or '[]')


def q1(sql, params=None):
    r = q(sql, params)
    return r[0] if r else None


def x(sql, params=None):
    out = psql(_sql(sql, params))
    return int(out.split()[-1]) if out.strip() else 0


fdb.q, fdb.q1, fdb.x = q, q1, x
fdb.table_exists = lambda n: bool(q1('SELECT to_regclass(%s) IS NOT NULL AS ok', (n,))['ok'])
fdb.audit = lambda *a, **k: None
import studio.app as pkg  # noqa: E402
sys.modules['studio.app.db'] = fdb
pkg.db = fdb
from studio.app import config, live  # noqa: E402

config.WORKER_KEY = 'x'
NOW = time.time()


def ago(sec):
    return NOW - sec


def check(cond, msg):
    print(('ок  ' if cond else 'ОШИБКА ') + msg)
    if not cond:
        raise SystemExit(1)


SEED = """
DELETE FROM k_episodes WHERE id LIKE '%-t-%'; DELETE FROM k_inserts WHERE episode_id LIKE '%-t-%';
INSERT INTO studio_directions (workspace_id, id, name, accent_color, fx_live, fx_precheck) VALUES
  ('main', 'news', 'Новости', '#E53935', 'TRUE', 'TRUE'), ('main', 'auto', 'Автоматизация', '#2f5fc4', 'FALSE', 'FALSE')
  ON CONFLICT (workspace_id, id) DO UPDATE SET fx_live = EXCLUDED.fx_live, fx_precheck = EXCLUDED.fx_precheck, accent_color = EXCLUDED.accent_color;
-- сценарии: фабрика работает; вставки готовы, идёт проверка до записи
INSERT INTO k_episodes (id, direction_id, mode, status, script, meta, created_at, updated_at) VALUES
 ('news-t-script1', 'news', 'sources', 'script_ready', '{"title":"Сценарий в работе","inserts":[{"marker":"1"},{"marker":"2"},{"marker":"3"},{"marker":"4"},{"marker":"5"},{"marker":"6"},{"marker":"7"},{"marker":"8"},{"marker":"9"},{"marker":"10"}]}', '{}', now() - interval '5 min', now()),
 ('news-t-script2', 'news', 'sources', 'inserts_ready', '{"title":"Сценарий готов","inserts":[{"marker":"1"},{"marker":"2"},{"marker":"3"},{"marker":"4"},{"marker":"5"},{"marker":"6"}]}', '{}', now() - interval '50 min', now());
INSERT INTO k_inserts (episode_id, marker, kind, spec, path, status, note) VALUES
 ('news-t-script1','1','screenshot','{}','/m/1.png','ok',''), ('news-t-script1','2','source_media','{}','/m/2.mp4','ok',''),
 ('news-t-script1','3','card','{}','/m/3.mp4','ok',''), ('news-t-script1','4','stock','{}','/m/4.mp4','ok',''),
 ('news-t-script1','5','post','{}','/m/5.png','ok',''), ('news-t-script1','6','screenshot','{}',NULL,'error','t.me не открылся'),
 ('news-t-script2','1','screenshot','{"precheck":"ok"}','/m/1.png','ok',''), ('news-t-script2','2','source_media','{"precheck":"ok"}','/m/2.mp4','ok',''),
 ('news-t-script2','3','stock','{"precheck":"pending"}','/m/3.mp4','ok',''), ('news-t-script2','4','card','{}','/m/4.mp4','ok',''),
 ('news-t-script2','5','source_media','{"precheck":"bad","precheck_why":"видео не о том"}','/m/5.mp4','bad','Проверка до записи: видео не о том'),
 ('news-t-script2','6','screenshot','{}','/m/6.png','ok','');
-- записи на всех этапах
INSERT INTO k_episodes (id, direction_id, mode, status, drive_file_id, meta, created_at, updated_at) VALUES
 ('news-t-fetch', 'news', 'rec', 'recording', 'f1', '{"file_name":"IMG_9819.MOV","script_id":"news-t-script2"}', now() - interval '3 min', now() - interval '3 min'),
 ('news-t-trans', 'news', 'rec', 'recording', 'f2', '{"file_name":"IMG_9820.MOV"}', now() - interval '20 min', now() - interval '20 min'),
 ('news-t-render', 'news', 'rec', 'recording', 'f3', '{}', now() - interval '40 min', now() - interval '40 min'),
 ('news-t-qc', 'news', 'rec', 'recording', 'f4', '{}', now() - interval '60 min', now() - interval '60 min'),
 ('news-t-err', 'news', 'rec', 'recording', 'f5', '{}', now() - interval '30 min', now() - interval '30 min'),
 ('news-t-prev', 'news', 'rec', 'recording', 'f6', '{}', now() - interval '45 min', now() - interval '45 min'),
 ('news-t-old', 'news', 'rec', 'recording', 'f7', '{}', now() - interval '90 min', now() - interval '90 min'),
 ('news-t-table', 'news', 'rec', 'preview_ready', 'f8', '{}', now() - interval '3 hours', now() - interval '3 hours'),
 ('news-t-redo', 'news', 'rec', 'redo', 'f9', '{}', now() - interval '2 hours', now() - interval '2 min'),
 ('news-t-redo2', 'news', 'rec', 'recording', 'f9', '{}', now() - interval '1 min', now() - interval '1 min'),
 ('news-t-redo3', 'news', 'rec', 'redo', 'f10', '{}', now() - interval '2 hours', now() - interval '1 min'),
 ('auto-t-rec', 'auto', 'rec', 'recording', 'f11', '{}', now() - interval '2 min', now() - interval '2 min');
-- учёт этапов: первая отметка — время появления выпуска (в жизни триггер ставит её при вставке)
UPDATE k_episodes SET meta = jsonb_set(meta, '{timeline}', jsonb_build_array(jsonb_build_object('s', status, 'at', created_at))) WHERE id LIKE '%-t-%';
"""


def shift(eid, status, sec):
    """Статус «sec секунд назад» — как его поставил бы конвейер (учёт этапов пишет триггер)."""
    psql("UPDATE k_episodes SET status = '%s', updated_at = now() WHERE id = '%s'" % (status, eid))
    psql("""UPDATE k_episodes SET meta = jsonb_set(meta, '{timeline}', (SELECT jsonb_agg(CASE WHEN t->>'s' = '%s' AND (t->>'at')::timestamptz > now() - interval '5 s'
            THEN jsonb_build_object('s', t->>'s', 'at', now() - make_interval(secs => %d)) ELSE t END) FROM jsonb_array_elements(meta->'timeline') t)),
            updated_at = now() - make_interval(secs => %d) WHERE id = '%s'""" % (status, sec, sec, eid))


def worker_mock(ids):
    J = lambda **k: dict({'created': k.get('started'), 'finished': None, 'error': None, 'progress': None, 'result': None}, **k)  # noqa: E731
    jobs = [
        J(jid='a1', ep='news-t-fetch', kind='fetch', status='running', started=ago(170),
          progress={'label': 'Скачиваю запись с Диска и сразу делаю лёгкую копию 1080p', 'pct': 41.0, 'eta': 600, 'warn': [],
                    'bars': [{'k': 'dl', 'label': 'Скачивание с Диска', 'pct': 63.0, 'done_b': 3.7e9, 'total_b': 5.9e9, 'rate_bps': 1.8e7, 'eta': 120},
                             {'k': 'light', 'label': 'Лёгкая копия 1080p', 'pct': 41.0, 'speed_x': 1.8, 'eta': 600}]}),
        J(jid='b1', ep='news-t-trans', kind='fetch', status='done', started=ago(1150), finished=ago(600),
          progress={'pct': 100.0, 'bars': [{'k': 'dl', 'pct': 100.0, 'total_b': 5.9e9}, {'k': 'light', 'pct': 100.0}]},
          result={'light': {'light': True, 'stream': True}, 'media_s': 1500.0}),
        J(jid='c1', ep='news-t-render', kind='fetch', status='done', started=ago(2380), finished=ago(1500), result={'light': {'light': True}, 'media_s': 1400.0}),
        J(jid='c2', ep='news-t-render', kind='render', status='running', started=ago(460),
          progress={'label': 'Собираю видео: кусок 3 из 7', 'pct': 47.0, 'eta': 500, 'warn': ['Наезды не посчитались — монтирую без них']}),
        J(jid='d1', ep='news-t-qc', kind='fetch', status='done', started=ago(3500), finished=ago(2800)),
        J(jid='d2', ep='news-t-qc', kind='render', status='done', started=ago(1500), finished=ago(60), result={'file_check': {'stop': [], 'warn': []}}),
        J(jid='e1', ep='news-t-err', kind='fetch', status='error', started=ago(1700), finished=ago(1650),
          error='RuntimeError: в файле нет видео или звука'),
        J(jid='g1', ep='news-t-table', kind='render', status='running', started=ago(200), progress={'label': 'Собираю видео: кусок 2 из 7', 'pct': 30.0, 'eta': 470}),
    ]
    jobs = [j for j in jobs if j['ep'] in ids]
    ev = {'news-t-trans': [{'k': 'audio', 'st': 'run', 'at': ago(590)}, {'k': 'audio', 'st': 'done', 'at': ago(560)}],
          'news-t-qc': [{'k': 'frames', 'st': 'run', 'at': ago(40)}, {'k': 'frames', 'st': 'done', 'at': ago(30)}]}
    return {'now': NOW, 'on': True, 'jobs': jobs, 'events': {e: ev.get(e, []) for e in ids}, 'busy': {'jid': 'c2', 'ep': 'news-t-render'}, 'queued': 0}


def main():
    psql(SEED)
    shift('news-t-render', 'rendering', 480)
    shift('news-t-qc', 'rendering', 1520)
    shift('news-t-err', 'error', 1600)
    psql("""UPDATE k_episodes SET meta = meta || '{"fail": "Ошибка: загрузка: Сервер монтажа: в файле нет видео или звука"}' WHERE id = 'news-t-err'""")
    shift('news-t-prev', 'rendering', 1200)
    shift('news-t-prev', 'preview_ready', 120)
    shift('news-t-old', 'rendering', 3000)
    shift('news-t-old', 'preview_ready', 1800)
    psql("""UPDATE k_episodes SET status = 'rendering', updated_at = now(), meta = meta || jsonb_build_object('montage_job',
            jsonb_build_object('jid', 'g1', 'status', 'running', 'at', now() - interval '200 s', 'changes', 3)) WHERE id = 'news-t-table'""")
    live._worker = worker_mock
    live.drop_cache()
    snap = live.snapshot()
    items = {i['id']: i for i in snap['items']}
    print(json.dumps({k: [v['state'], v['head'], v.get('pct'), v.get('eta')] for k, v in items.items()}, ensure_ascii=False, indent=1))
    st = lambda eid, k: next(s for s in items[eid]['stages'] if s['k'] == k)  # noqa: E731

    check(snap['poll'] == 2, 'что-то идёт — Студия спрашивает раз в 2 с')
    check('auto-t-rec' not in items, 'направление с выключенным «Ходом выпуска» не показывается')
    check('news-t-old' not in items, 'превью получасовой давности не висит')
    check('news-t-redo' not in items and 'news-t-redo2' in items, 'заказанная пересборка уходит, когда монтаж взял запись под новым номером')
    check(items['news-t-redo3']['kind'] == 'redo' and items['news-t-redo3']['state'] == 'run', 'заказанная пересборка видна, пока монтаж не взял запись')

    i = items['news-t-script1']
    check(i['kind'] == 'script' and i['state'] == 'run' and st('news-t-script1', 'inserts')['st'] == 'run', 'сценарий: фабрика делает вставки')
    check(i['head'] == 'Фабрика делает вставки: 5 из 10', 'сценарий: «5 из 10» — %s' % i['head'])
    check('№6' in (st('news-t-script1', 'inserts').get('note') or ''), 'сценарий: неудавшаяся вставка видна сразу (№6)')
    check(st('news-t-script1', 'precheck')['st'] == 'wait', 'проверка до записи ждёт, пока фабрика не закончит')
    i = items['news-t-script2']
    pc = st('news-t-script2', 'precheck')
    check(pc['st'] == 'run' and 'проверено 3 из 5' in pc['label'] and pc['label'].startswith('Claude смотрит'), 'проверка до записи: %s' % pc['label'])
    check('№5' in (pc.get('note') or '') and i['acts'] == ['inserts_redo'], 'убранная проверкой №5 — видна, можно «Переделать»')

    i = items['news-t-fetch']
    f = st('news-t-fetch', 'fetch')
    check(i['state'] == 'run' and f['st'] == 'run' and len(f['bars']) == 2 and f['pct'] == 41.0, 'запись: скачивание и копия с полосками')
    check(st('news-t-fetch', 'found')['note'] == 'IMG_9819.MOV', 'запись получена: имя файла')
    check(2 < i['pct'] < 40 and i['eta'] and i['eta'] > 600, 'общий процент %s и оценка %s с' % (i['pct'], i['eta']))
    i = items['news-t-trans']
    t = st('news-t-trans', 'transcribe')
    check(t['st'] == 'run' and t['label'] == 'AssemblyAI расшифровывает речь' and st('news-t-trans', 'fetch')['note'] == '5,5 ГБ', 'расшифровка идёт; скачано 5,5 ГБ')
    i = items['news-t-render']
    r = st('news-t-render', 'render')
    check(r['st'] == 'run' and r['label'] == 'Собираю видео: кусок 3 из 7' and r['pct'] == 47.0 and st('news-t-render', 'transcribe')['st'] == 'done',
          'монтаж: кусок 3 из 7, 47%')
    check('Наезды не посчитались' in ' '.join(i['warn']), 'предупреждение запасного хода видно сразу')
    i = items['news-t-qc']
    check(st('news-t-qc', 'qc')['st'] == 'run' and st('news-t-qc', 'qc')['label'] == 'Claude смотрит кадры вставок', 'проверка кадров: Claude смотрит')
    i = items['news-t-err']
    check(i['state'] == 'err' and i['err']['stage'] == 'fetch' and 'загрузился не до конца' in i['err']['hint'], 'сбой: этап и подсказка — %s' % i['err']['hint'])
    check(i['acts'] == ['redo', 'hide'] and st('news-t-err', 'render')['st'] == 'skip', 'сбой: «Пересобрать», «Скрыть»; дальше — пропущено')
    i = items['news-t-prev']
    check(i['state'] == 'done' and i['pct'] == 100.0 and 'весь монтаж' in i['head'], 'готово: %s' % i['head'])
    i = items['news-t-table']
    check(i['kind'] == 'table' and i['state'] == 'run' and i['pct'] == 30.0 and 'Пересборка с правками (3)' == i['stages'][0]['t'], 'пересборка с монтажного стола')
    order = [x['state'] for x in snap['items']]
    check(order == sorted(order, key=lambda s: {'err': 0, 'run': 1, 'done': 2, 'ready': 3}[s]), 'порядок: сбои, идёт, готово')

    # пересборка с монтажного стола закончилась: «готово» и «не вышло» — недолго, потом уходят
    for eid, stt in (('news-t-tbl-ok', 'done'), ('news-t-tbl-bad', 'error')):
        psql("""INSERT INTO k_episodes (id, direction_id, mode, status, drive_file_id, meta, created_at, updated_at)
                VALUES ('%s', 'news', 'rec', 'rendering', 'x-%s', '{}', now() - interval '3 hours', now())""" % (eid, eid))
        shift(eid, 'preview_ready', 60)
        psql("""UPDATE k_episodes SET meta = meta || jsonb_build_object('montage_job', jsonb_build_object('jid', 'z', 'status', '%s',
                'at', now() - interval '10 min', 'done_at', now() - interval '60 s', 'error', 'ffmpeg: кусок 3 не собрался',
                'chunks', '{"n": 6, "reused": 5, "redo": [[4, 540.5, 751.3]]}'::jsonb)) WHERE id = '%s'""" % (stt, eid))
    live.drop_cache()
    it2 = {i['id']: i for i in live.snapshot()['items']}
    a, b = it2.get('news-t-tbl-ok'), it2.get('news-t-tbl-bad')
    check(a and a['kind'] == 'table' and a['state'] == 'done' and a['head'].startswith('Пересобрано'), 'пересборка с правками готова — видно недолго')
    check(b and b['state'] == 'err' and 'Прежний вариант на месте' in b['err']['hint'] and b['acts'] == ['hide'], 'пересборка с правками не вышла — с подсказкой')
    check(a['stages'][0].get('note') == 'Заново собран 1 кусок из 6 (9:00–12:31), остальные 5 взяты готовыми', 'пересборка: что собрано заново (15.12)')
    from studio.app import montage   # 15.12: подписи «что пересобрано» — Telegram, монтажный стол
    cb = montage.chunks_brief({'chunks': 6, 'reused': 4, 'redo': [[2, 190.24, 395.0], [4, 540.5, 751.3]], 'mode': 'cuts'})
    check(cb == {'n': 6, 'reused': 4, 'redo': [[2, 190.2, 395.0], [4, 540.5, 751.3]]}, 'куски: коротко для meta.montage_job')
    check(montage.chunks_note(cb) == 'заново собраны 2 куска из 6 (3:10–6:35, 9:00–12:31), остальные 4 взяты готовыми', 'куски: два заново')
    check(montage.chunks_note({'n': 6, 'reused': 6, 'redo': []}) == 'все 6 кусков без изменений — взяты готовыми', 'куски: все готовые')
    check(montage.chunks_note({'n': 2, 'reused': 1}) == 'заново собран 1 кусок из 2, ещё один взят готовым', 'куски: старый сервер (без redo)')
    check(montage.chunks_note({'n': 5, 'reused': 0, 'redo': [[i, 0, 1] for i in range(1, 6)]}) == 'собраны заново все 5 кусков', 'куски: все заново')
    check(montage.chunks_note(None) == '' and montage.chunks_brief({'chunks': 0}) is None, 'куски: сервер не сказал — пусто')
    check(montage._took(45) == 'меньше чем за минуту' and montage._took(316) == 'за 5 мин', 'время пересборки словами')
    check(montage.chunks_note({'n': 12, 'reused': 7, 'redo': [[i, 0, 1] for i in range(1, 6)]}).startswith('заново собрано 5 кусков из 12'), 'куски: склонение «собрано»')
    eta = montage._eta({'chunk_cache': True}, {'stats': {'total_ms': 1060700, 'cut_ms': 216461}})   # 15.12: оценка на кнопке пересборки
    check(eta['cache'] and 195000 < eta['chunk_ms'] < 205000 and eta['per_chunk_s'] == 150 and eta['base_s'] == 170, 'оценка: кусок ≈ 3,3 мин ролика')
    check(montage._eta({'chunk_cache': True, 'chunk_s': 120}, {})['per_chunk_s'] == 75, 'оценка: куски по 2 мин — вдвое быстрее кусок')
    check(not montage._eta({'chunk_cache': True, 'chunk_s': 0}, {})['cache'], 'оценка: одним заходом — весь ролик')

    live.hide('news-t-err')
    live.hide('news-t-prev')
    items2 = {i['id'] for i in live.snapshot()['items']}
    check('news-t-err' not in items2 and 'news-t-prev' not in items2, '«Скрыть» убирает сбой и готовое')
    live._worker = lambda ids: None
    live.drop_cache()
    i = {x['id']: x for x in live.snapshot()['items']}['news-t-fetch']
    check(i['state'] == 'run' and 'не ответил' in (i.get('note') or ''), 'сервер монтажа не ответил — ход по базе, с пометкой')
    # 22.12 (задача 73): короткий сценарий — свои шаги (вставки в script.v.kn2), метка формата, длинный — раньше короткого
    psql("""INSERT INTO studio_directions (workspace_id, id, name, fx_live, format) VALUES ('main', 'v916', 'Короткие', 'TRUE', 'vertical')
              ON CONFLICT (workspace_id, id) DO UPDATE SET format = 'vertical', fx_live = 'TRUE';
            DELETE FROM k_episodes WHERE id LIKE '%-t-%';
            INSERT INTO k_episodes (id, direction_id, mode, status, script, meta, created_at, updated_at) VALUES
             ('news-t-long', 'news', 'sources', 'inserts_ready', '{"title":"Длинный","inserts":[{"marker":"1"}]}', '{}', now() - interval '70 min', now()),
             ('short-t-ok', 'v916', 'sources', 'script_ready', '{"title":"Короткий","inserts":[{"marker":"1"}],"v":{"kn2":{"ready_n":16,"total":16}}}', '{}', now() - interval '65 min', now()),
             ('short-t-new', 'v916', 'sources', 'script_ready', '{"title":"Короткий новый","inserts":[{"marker":"1"}],"v":{}}', '{}', now() - interval '3 min', now()),
             ('short-t-no', 'v916', 'sources', 'script_ready', '{"title":"Короткий без КН2","inserts":[{"marker":"1"}],"v":{}}', '{}', now() - interval '80 min', now());
            INSERT INTO k_inserts (episode_id, marker, kind, spec, path, status, note) VALUES ('news-t-long','1','card','{}','/m/1.mp4','ok','')
              ON CONFLICT (episode_id, marker) DO NOTHING""")
    live.drop_cache()
    L = live.snapshot()['items']
    by = {i['id']: i for i in L}
    check(by['short-t-ok']['state'] == 'ready' and by['short-t-ok']['head'] == 'Можно записывать · вставки готово 16 из 16' and by['short-t-ok']['format'] == 'vertical',
          'короткий: через час после сценария — «можно записывать», а не «Сбой»: %s' % by['short-t-ok']['head'])
    check(by['short-t-new']['state'] == 'run' and 'КН2' in by['short-t-new']['head'], 'короткий: КН2 ещё готовит вставки')
    check(by['short-t-no']['state'] == 'ready' and 'сделает монтаж' in by['short-t-no']['head'], 'короткий: КН2 не сработал — записывать всё равно можно')
    ready = [i['id'] for i in L if i['state'] == 'ready']
    check(by['news-t-long']['format'] == 'horizontal' and ready[0] == 'news-t-long', 'длинный — раньше короткого: %s' % ready)
    psql("DELETE FROM studio_directions WHERE id = 'v916'")
    psql("DELETE FROM k_episodes WHERE id LIKE '%-t-%'; DELETE FROM k_inserts WHERE episode_id LIKE '%-t-%'")
    live.drop_cache()
    check(live.snapshot()['poll'] == 15 and not live.snapshot()['items'], 'ничего не идёт — пусто, опрос раз в 15 с')
    print('всё в порядке')


if __name__ == '__main__':
    main()
