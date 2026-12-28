"""Шаги выпуска (22.12, Главный план 10.2–10.3, задача 70; studio/app/steps.py) — на Postgres, выдуманные выпуски.
Сверка планов: 5 РАЗНЫХ записей подряд без отличий → «План монтажа в коде» включается сам, одно сообщение; «Пересобрать» той же записи —
одна запись; отличие или другая версия — счёт заново, одно сообщение на выпуск; выключил владелец — сами больше не включаем.
Сбой монтажа (функция базы k_montage_failed): продолжить под тем же номером, «Ошибка» или, если переключатель выключен, пересборка, как раньше;
сторож запусков К5 (n8n подставной), копия шагов сервера монтажа в базу, «Ход выпуска» при продолжении.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/steps_check.py"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from app import steps  # noqa: E402

fails, N = 0, 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)) if extra else ''))
    fails += 0 if cond else 1


def ep(plan_py, file=None, mode='rec', direction='news'):
    global N
    N += 1
    db.x("INSERT INTO k_episodes (id, direction_id, mode, status, drive_file_id, meta, created_at) VALUES (%s, %s, %s, 'preview_ready', %s, %s, now() - interval '10 days' + %s * interval '1 hour')",
         ('st-%d' % N, direction, mode, file or 'file-%d' % N, db.Jsonb({'stats': dict({'cuts': 1}, **({'plan_py': plan_py} if plan_py else {}))}), N))
    return 'st-%d' % N


def flag(did='news'):
    return db.q1("SELECT fx_plan_py FROM studio_directions WHERE id = %s", (did,))['fx_plan_py']


def out():
    r = [x['text'] for x in db.q("SELECT text FROM studio_outbox ORDER BY id")]
    db.x('DELETE FROM studio_outbox')
    return r


OK, BAD = {'v': 'p1', 'same': True, 'diff': [], 'error': None}, {'v': 'p1', 'same': False, 'diff': ['edl.inserts[3].at_ms: 100 → 140'], 'error': None}
db.x("DELETE FROM studio_directions WHERE id = 'news'")
db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES ('main', 'news', 'Без сказок — новости')")
db.init()   # второй запуск миграций — без ошибок, значение по умолчанию
check(flag() == 'FALSE', 'по умолчанию выключено')
out()
check(steps.plan_check() == [] and steps.plan_state('news')['run'] == 0, 'выпусков со сверкой нет — тишина')
ep(None)
for _ in range(3):
    ep(OK)
for _ in range(3):
    ep(OK, file='same-file')   # «Пересобрать» три раза — одна запись
check(steps.plan_state('news')['run'] == 4 and steps.plan_check() == [] and flag() == 'FALSE', '3 записи и три пересборки одной — это 4 записи, ждём')
b = ep(BAD)
check(steps.plan_state('news')['run'] == 0 and steps.plan_check() == [('news', 'diff')], 'планы разошлись — счёт заново')
m = out()
check(len(m) == 1 and b in m[0] and 'at_ms' in m[0] and 'по плану n8n' in m[0], 'одно сообщение: выпуск и что отличается', m)
check(steps.plan_check() == [] and out() == [], 'второй раз о том же выпуске не пишем')
e = ep({'v': None, 'same': False, 'diff': [], 'error': 'connect ECONNREFUSED'})
check(steps.plan_check() == [('news', 'diff')] and 'не посчитал' in out()[0], 'сервер не ответил — так и говорим', e)
ep(OK, mode='sources')
for _ in range(4):
    ep(OK)
check(steps.plan_state('news')['run'] == 4 and steps.plan_check() == [], '4 подряд после отличия — рано')
ep(OK)
check(steps.plan_check() == [('news', 'on')] and flag() == 'TRUE', '5 подряд — включилось само')
m = out()
check(len(m) == 1 and '5 записей подряд' in m[0], 'одно сообщение', m)
check(steps.plan_check() == [] and out() == [], 'включено — больше не трогаем')
db.x("UPDATE studio_directions SET fx_plan_py = 'FALSE' WHERE id = 'news'")
ep(OK)
check(steps.plan_check() == [] and flag() == 'FALSE' and out() == [], 'выключил владелец — сами не включаем')
db.x("DELETE FROM studio_settings WHERE key = 'plan_check:news'")
ep(dict(OK, v='p2'))
check(steps.plan_state('news')['run'] == 1 and steps.plan_check() == [], 'новая версия плана — счёт заново')

# ---------- сбой монтажа: продолжить с того же места ----------
def rec(i, status='rendering', ex='e1', mode='rec', ago=5, meta=None, file=None, direction='news', created=30):
    """Выпуск в монтаже: статус, запуск К5, сколько минут назад менялся."""
    db.x('DELETE FROM k_episodes WHERE id = %s', (i,))
    db.x("INSERT INTO k_episodes (id, direction_id, mode, status, drive_file_id, meta, created_at, updated_at) VALUES (%s, %s, %s, %s, %s, %s, now() - %s * interval '1 minute', now() - %s * interval '1 minute')",
         (i, direction, mode, status, file or 'f-' + i, db.Jsonb(dict({'file_name': i + '.mov', 'k5_exec': ex}, **(meta or {}))), created, ago))
    db.x('INSERT INTO k_files (drive_file_id, direction_id, name, episode_id) VALUES (%s, %s, %s, %s) ON CONFLICT (drive_file_id) DO UPDATE SET episode_id = EXCLUDED.episode_id', (file or 'f-' + i, direction, i, i))


def failed(msg, ex='e1', i=None):
    return db.q1('SELECT k_montage_failed(%s, %s, %s) AS r', (msg, ex, i))['r']


def row(i):
    r = db.q1('SELECT status, meta FROM k_episodes WHERE id = %s', (i,))
    return r['status'], r['meta'].get('resume') or {}, r['meta']


def in_files(i):
    return bool(db.q1('SELECT 1 FROM k_files WHERE drive_file_id = %s', ('f-' + i,)))


def take(i, ex):
    """К5 взял запись снова (узлы «Отметить файл» и «Статус: запись получена»)."""
    db.x("INSERT INTO k_files (drive_file_id, direction_id, name) VALUES (%s, 'news', 'x') ON CONFLICT DO NOTHING", ('f-' + i,))
    db.x("UPDATE k_episodes SET updated_at = now(), meta = meta || jsonb_build_object('k5_exec', %s::text, 'resume', (meta->'resume') || '{\"state\": \"run\"}'::jsonb) WHERE id = %s", (ex, i))


db.x('DELETE FROM k_episodes'), db.x('DELETE FROM k_files'), db.x('DELETE FROM k_steps'), out()
check(db.q1("SELECT fx_resume FROM studio_directions WHERE id = 'news'")['fx_resume'] == 'TRUE', '«Сбой повторяет один шаг» — включено по умолчанию')
# слух (fx_ear, задача 71): 22.12 включён у новостей один раз; выключил владелец — перезапуск Студии не включает; у остальных — выключен
db.x("DELETE FROM studio_settings WHERE key = 'mig:news_ear_2212'")
db.x('UPDATE studio_directions SET fx_ear = NULL')
db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES ('main', 'ear2', 'Другое')")
db.init()
fl = {r['id']: r['fx_ear'] for r in db.q('SELECT id, fx_ear FROM studio_directions')}
check(fl.get('news') == 'TRUE' and fl.get('ear2') == 'FALSE', 'слух: включён у новостей, у остальных выключен', fl)
db.x("DELETE FROM studio_directions WHERE id = 'ear2'")
db.x("UPDATE studio_directions SET fx_ear = 'FALSE' WHERE id = 'news'")
db.init()
check(db.q1("SELECT fx_ear FROM studio_directions WHERE id = 'news'")['fx_ear'] == 'FALSE', 'слух: выключенное руками само не включается')
rec('a1')
r = failed('Сохранить план: Connection terminated unexpectedly')
st, rz, _ = row('a1')
check(r == [{'id': 'a1', 'act': 'resume', 'n': 1}] and st == 'recording' and rz['state'] == 'wait' and rz['step'] == 'Сохранить план' and rz['was'] == 'rendering' and not in_files('a1') and out() == [],
      'временный сбой — тот же номер ждёт продолжения, запись снова «новая», сообщение пришлёт К5', (r, st, rz))
check(failed('Сохранить план: Connection terminated unexpectedly') == [], 'обработчик пришёл второй раз — тот же запуск не разбираем')
take('a1', 'e2')
check(failed('старый запуск: что угодно', 'e1') == [] and row('a1')[0] == 'recording', 'опоздавшее сообщение прошлого запуска идущий монтаж не роняет')
r = failed('Ошибка: загрузка: Сервер монтажа: запись не скачалась — Read timed out', 'e2')
take('a1', 'e3')
r3 = failed('AssemblyAI: статус: The service refused the connection - perhaps it is offline', 'e3')
check(r[0]['act'] == 'resume' and r3[0] == {'id': 'a1', 'act': 'resume', 'n': 3} and len(row('a1')[1]['log']) == 3, 'второй и третий сбой — продолжаем, история сбоев на месте', (r, r3))
take('a1', 'e4')
r = failed('Рендер: The connection timed out, consider setting the "Retry on Fail" option', 'e4')
m = out()
check(r[0]['act'] == 'error' and row('a1')[0] == 'error' and row('a1')[1]['state'] == 'fail' and len(m) == 1 and 'повторов: 3' in m[0] and 'Пересобрать' in m[0] and in_files('a1'), 'четвёртый — «Ошибка» и одно сообщение', (r, m))
k = db.q1("SELECT status, attempt, fails FROM k_steps WHERE episode_id = 'a1' AND step = 'k5'")
check(k == {'status': 'err', 'attempt': 4, 'fails': 4}, 'сбои записаны в k_steps', k)

for name, msg, want in (
        ('в записи нет звука — сразу «Ошибка»', 'Ошибка: загрузка: Сервер монтажа: запись не скачалась — в файле нет видео или звука', 'error'),
        ('нет доступа к файлу — сразу «Ошибка»', 'Ошибка: загрузка: Сервер монтажа: запись не скачалась — 403 Client Error: Forbidden for url', 'error'),
        ('сборка не вышла после повторов сервера — сразу «Ошибка»', 'Ошибка: монтаж: Сервер монтажа: монтаж не выполнен — ffmpeg: Invalid argument', 'error'),
        ('сборка: 2,5 часа без результата — «Ошибка»', 'Ошибка: монтаж: Сервер монтажа: монтаж не выполнен — нет результата больше 2,5 часа', 'error'),
        ('кончились деньги Claude — «Ошибка»', 'Claude: план вставок: Your credit balance is too low to access the Anthropic API', 'error'),
        ('сервер забыл задачу (404) — продолжаем', 'Статус: монтаж: Request failed with status code 404', 'resume'),
        ('сервер монтажа перезапускался — продолжаем', 'Ошибка: монтаж: Сервер монтажа: монтаж не выполнен — сервер монтажа перезапускался', 'resume'),
        ('AssemblyAI не расшифровал — ещё раз', 'Ошибка: расшифровка: AssemblyAI не расшифровал запись (ошибка или дольше 30 минут).', 'resume'),
        ('n8n перезапускался — продолжаем', 'План (Python): Workflow did not finish, possible out-of-memory issue', 'resume'),
        ('сервис ответил 500 — продолжаем', 'AssemblyAI: старт: The service was not able to process your request', 'resume'),
        ('сервер не виден (EHOSTUNREACH) — продолжаем', 'Рендер: The host is unreachable, perhaps the server is offline', 'resume'),
        ('нечем платить (402) — «Ошибка»', 'Claude: план вставок: Payment required - perhaps check your payment details?', 'error'),
        ('ошибка в коде узла — один повтор', "Монтажный план: Cannot read properties of undefined (reading 'words') [line 12]", 'resume')):
    rec('b1')
    r = failed(msg)
    check(r[0]['act'] == want, name, r)
    if 'did not finish' in msg:
        check(row('b1')[1]['why'] == 'План (Python): n8n перезапускался посреди монтажа' and row('b1')[1]['step'] == 'План (Python)', 'причина — по-русски', row('b1')[1])
take('b1', 'e2')
r = failed("Монтажный план: Cannot read properties of undefined (reading 'words') [line 12]", 'e2')
check(r[0]['act'] == 'error', 'та же ошибка второй раз — больше не повторяем', r)
out()
rec('v1', mode='vrec', ex=None), rec('s1', mode='sources', ex=None), rec('m1', meta={'montage_job': {'jid': 'x', 'status': 'running'}})
check(failed('Рендер: 503', 'e1') == [] and [row(x)[0] for x in ('v1', 's1', 'm1')] == ['rendering'] * 3, 'короткие, сценарии и пересборка с монтажного стола — не трогаем')
rec('old', ex=None)
db.x("UPDATE k_episodes SET meta = meta - 'k5_exec' WHERE id IN ('old', 'v1', 's1')")
r = failed('Рендер: 503 Service Unavailable', 'e77')
check([x['id'] for x in r] == ['old'], 'выпуск, начатый до обновления К5 (без номера запуска), — тоже разбираем', r)
db.x("UPDATE studio_directions SET fx_resume = 'FALSE' WHERE id = 'news'")
rec('c1')
r, m = failed('Рендер: 503 Service Unavailable'), out()
check(r[0]['act'] == 'redo' and row('c1')[0] == 'redo' and row('c1')[2]['auto_redo'] is True and not in_files('c1') and 'один раз' in m[0], 'выключено — как раньше: одна пересборка под новым номером', (r, m))
rec('c2', meta={'file_name': 'c1.mov'})
r, m = failed('Рендер: 503 Service Unavailable'), out()
check(r[0]['act'] == 'error' and 'Монтаж упал' in m[0] and 'повторов' not in m[0], 'выключено, пересборка уже была — «Ошибка»', (r, m))
db.x("UPDATE studio_directions SET fx_resume = 'TRUE' WHERE id = 'news'")
# упал раньше, чем у записи появился номер: запись не теряется
db.x('DELETE FROM k_episodes'), db.x('DELETE FROM k_files')
db.x("INSERT INTO studio_directions (workspace_id, id, name, format) VALUES ('main', 'v916', 'Короткие', 'vertical') ON CONFLICT DO NOTHING")
acts = []
for i in range(4):
    db.x("INSERT INTO k_files (drive_file_id, direction_id, name) VALUES ('lost', 'news', 'моя запись.mov'), ('vert', 'v916', 'короткая') ON CONFLICT DO NOTHING")
    acts.append(failed('Найти сценарий: Connection terminated', 'x%d' % i))
m = out()
check([a[0]['act'] for a in acts] == ['retake'] * 3 + ['lost'] and all(len(a) == 1 for a in acts) and len(m) == 1 and 'моя запись.mov' in m[0], 'запись без номера: три раза берём снова, потом сообщение; чужую (короткие) не трогаем', (acts, m))
check(failed('Сервер свободен?: что-то', 'x9') == [], 'сбой до записи — ничего не трогаем')

# ---------- короткие (КН3, 22.12, задача 72): сбой не висит молча и не держит длинные ----------
db.x('DELETE FROM k_episodes'), db.x('DELETE FROM k_files'), db.x('DELETE FROM k_steps'), out()


def short(i, ex, file='vf1', status='rendering', meta=None):
    rec(i, status=status, ex=None, mode='vrec', direction='v916', file=file, meta=dict({'kn3_exec': ex}, **(meta or {})))


short('sh1', 'n1'), rec('long1', ex='k1')
r, m = failed('Монтаж коротких: The service refused the connection - perhaps it is offline', 'n1'), out()
check(r == [{'id': 'sh1', 'act': 'redo', 'n': 1}] and row('sh1')[0] == 'error' and row('long1')[0] == 'rendering' and not db.q1("SELECT 1 FROM k_files WHERE drive_file_id = 'vf1'")
      and len(m) == 1 and 'сам' in m[0], 'короткие: временный сбой — запись берём ещё раз сама, длинный выпуск не тронут', (r, m))
short('sh2', 'n2')
r, m = failed('Монтаж коротких: The service refused the connection - perhaps it is offline', 'n2'), out()
check(r[0]['act'] == 'error' and row('sh2')[0] == 'error' and len(m) == 1 and 'монтаж упал' in m[0], 'короткие: второй раз на той же записи — «Ошибка» и сообщение', (r, m))
short('sh3', 'n3', file='vf3', status='recording')
r = failed('Ошибка: загрузка: в файле нет видео или звука', 'n3')
check(r[0]['act'] == 'error', 'короткие: дело в записи — сразу «Ошибка»', r)
short('sh4', 'n4', file='rehearse_short-1-reh')
check(failed('Статус: монтаж (задача): Request failed with status code 404', 'n4')[0]['act'] == 'error', 'репетиция второй раз не берётся (файл уже забран)')
short('sh5', 'n5', file='vf5')
check(failed('Статус: монтаж (задача): Request failed with status code 404', 'n5')[0]['act'] == 'redo', 'короткие: сервер забыл задачу — берём запись ещё раз')
out()
steps.n8n.enabled, _en = (lambda: True), steps.n8n.enabled
ago = lambda i, m_: db.x("INSERT INTO k_files (drive_file_id, direction_id, name, seen_at) VALUES (%s, 'v916', 'IMG_7.MOV', now() - %s * interval '1 minute') ON CONFLICT (drive_file_id) DO UPDATE SET seen_at = EXCLUDED.seen_at, episode_id = NULL", (i, m_))  # noqa: E731
ago('vlost', 1)
check(steps.watch_short_files() == [], 'короткие: файл отмечен только что — ждём')
acts = []
for i in range(5):
    ago('vlost', 5)
    acts += [x['act'] for x in steps.watch_short_files()]
m = out()
check(acts == ['retake'] * 3 + ['lost'] and len(m) == 1 and 'IMG_7.MOV' in m[0], 'короткие: файл есть, выпуска нет — три раза берём снова, потом одно сообщение', (acts, m))
ago('vdone', 5), short('sh6', 'n6', file='vdone')
check(steps.watch_short_files() == [], 'короткие: у файла есть выпуск — не трогаем')
steps.n8n.enabled = _en

# ---------- сторож: n8n перезапустился, обработчик не сработал ----------
db.x('DELETE FROM k_episodes'), db.x('DELETE FROM k_files')
STAT, asked = {}, []


def fake(eid, with_data=True):
    asked.append(eid)
    if STAT.get(eid) is None:
        raise steps.n8n.N8nError('n8n ответил 404: not found')
    if STAT[eid] == 'down':
        raise steps.n8n.N8nError('n8n не отвечает: connect')
    return {'status': STAT[eid]}


steps.n8n.enabled, steps.n8n.execution = (lambda: True), fake
STAT.update(w1='running', w2='crashed', w3='down', w4='canceled', w5='error', sw='crashed')
short('shw', 'sw', file='vfw')
r = [x for x in steps.watch() if x['id'] == 'shw']
check(r and r[0]['act'] == 'redo' and row('shw')[0] == 'error', 'короткие: n8n перезапустился посреди монтажа — сторож не даёт висеть', r)
db.x("DELETE FROM k_episodes WHERE id = 'shw'"), out()
# 28.12: короткий на столе пересобирается 12 минут, запуск КН3 давно закончен (success) — это не сбой
STAT['sd'] = 'success'
short('shd', 'sd', file='vfd')
db.set_setting('vdesk:shd', {'job': {'status': 'running', 'jid': 'j1'}})
check(steps.watch() == [] and row('shd')[0] == 'rendering' and not out(), 'короткий пересобирается на столе — сторож его не трогает')
db.set_setting('vdesk:shd', {'job': {'status': 'done', 'jid': 'j1'}})
r = [x for x in steps.watch() if x['id'] == 'shd']
check(r and r[0]['act'] == 'redo', 'стол закончил, а выпуск завис — сторож работает, как раньше', r)
db.x("DELETE FROM k_episodes WHERE id = 'shd'"), out()
for i in range(1, 7):
    rec('w%d' % i, ex='w%d' % i, ago=1 if i == 5 else 5)
r = {x['id']: x['act'] for x in steps.watch()}
check(r == {'w2': 'resume', 'w4': 'error', 'w6': 'resume'} and 'w5' not in asked, 'идёт — не трогаем, оборвался или пропал — продолжаем, остановлен вручную — «Ошибка», n8n молчит или только что менялся — ждём', (r, asked))
check(any('остановлен вручную' in x for x in out()), 'об остановленном вручную — сообщение')
check(steps.watch() == [] and row('w2')[1]['state'] == 'wait', 'ждёт продолжения — второй раз не разбираем')
db.x("UPDATE k_episodes SET updated_at = now() - interval '40 minutes' WHERE id = 'w2'")
check(steps.watch() == [], 'ждёт давно, но сервер занят другим выпуском — это нормально')
db.x("UPDATE k_episodes SET status = 'published' WHERE id NOT IN ('w2')")
r, m = steps.watch(), out()
check(r == [{'id': 'w2', 'act': 'wait_too_long'}] and row('w2')[0] == 'error' and len(m) == 1 and 'не берёт запись' in m[0], 'сервер свободен, а запись полчаса не берут — «Ошибка» и что проверить', (r, m))

# ---------- шаги сервера монтажа → база ----------
class Ans:
    status_code = 200

    def __init__(self, d):
        self.d = d

    def json(self):
        return self.d


ST = {'w1': {'fetch': {'st': 'done', 'try': 2, 'at': 1000.0, 'end': 1840.0, 'secs': 840.0, 'fp': 'a', 'fails': 1, 'last_err': 'Read timed out', 'reused': 0, 'note': '', 'files': ['raw.mp4']},
             'render': {'st': 'run', 'try': 1, 'at': 1900.0, 'end': None, 'secs': None, 'fp': 'b', 'files': []}}}
config.WORKER_KEY = 'k'
steps.httpx.get = lambda *a, **k: Ans({'on': True, 'steps': ST})
check(steps.sync() == 2 and steps.sync() == 0, 'записали два шага, без изменений — не пишем')
ST['w1']['render'].update(st='done', end=2980.0, secs=1080.0)
check(steps.sync() == 1, 'поменялся один шаг — одна строка')
s1 = {x['step']: x for x in steps.show('w1')[0]['steps']}
check(s1['fetch']['seconds'] == 840 and s1['fetch']['attempt'] == 2 and s1['fetch']['error'] == 'Read timed out' and s1['render']['seconds'] == 1080, 'время и попытки шагов видны', s1)
check(steps.show()[0]['id'] in ('w1', 'w2', 'w4', 'w6'), 'последние выпуски — без номера')

# ---------- «Ход выпуска»: ждёт продолжения, идёт, готово ----------
from app import live  # noqa: E402
import time  # noqa: E402

T = time.time()
iso = lambda t: live._iso(T - t * 60)  # noqa: E731
base = {'id': 'L', 'direction_id': 'news', 'created_at': iso(40), 'updated_at': iso(0), 'file_name': 'x.mov', 'title': 'Т', 'mjob': None, 'fail': None}
rz = {'state': 'wait', 'n': 1, 'step': 'Рендер', 'why': 'Рендер: 503', 'at': iso(5)}
it = live._rec_item(dict(base, status='recording', tl=[{'s': 'recording', 'at': iso(40)}, {'s': 'rendering', 'at': iso(20)}, {'s': 'recording', 'at': iso(5)}], resume=rz), {'jobs': []}, {}, {}, T)
check(it['state'] == 'run' and 'с того же места' in it['head'] and it['since'] == iso(40) and it['stages'][-1]['st'] == 'run' and not it['acts'], 'ждёт продолжения: так и написано, время — с начала', it['head'])
jobs = [{'ep': 'L', 'jid': 'j1', 'kind': 'fetch', 'status': 'done', 'created': T - 2390, 'started': T - 2390, 'finished': T - 1500, 'result': {'light': {'light': 'x'}}},
        {'ep': 'L', 'jid': 'j2', 'kind': 'render', 'status': 'error', 'created': T - 1200, 'started': T - 1200, 'finished': T - 330, 'error': 'ffmpeg убит сигналом 9'},
        {'ep': 'L', 'jid': 'j3', 'kind': 'fetch', 'status': 'done', 'created': T - 200, 'started': T - 200, 'finished': T - 200, 'result': {'light': {'light': 'x', 'reused': True}}}]
rz['state'] = 'run'
tl = [{'s': 'recording', 'at': iso(40)}, {'s': 'rendering', 'at': iso(20)}, {'s': 'recording', 'at': iso(5)}]
it = live._rec_item(dict(base, status='recording', tl=tl, resume=rz), {'jobs': jobs}, {}, {}, T)
S = {x['k']: x for x in it['stages']}
check(it['state'] == 'run' and S['fetch']['st'] == 'done' and S['transcribe']['st'] == 'run' and S['render']['st'] == 'wait' and 'Был сбой' in it['warn'][0], 'продолжается: прошлый сбой сборки не показан как ошибка', {k: v['st'] for k, v in S.items()})
run = {'ep': 'L', 'jid': 'j4', 'kind': 'render', 'status': 'running', 'created': T - 1100, 'started': T - 1100, 'progress': {'pct': 60.0, 'label': 'собираю', 'at': T}}
it = live._rec_item(dict(base, status='rendering', tl=tl + [{'s': 'rendering', 'at': iso(1)}], resume=rz), {'jobs': jobs + [run]}, {}, {}, T)
S = {x['k']: x for x in it['stages']}
check(S['render']['st'] == 'run' and S['render']['pct'] == 60.0 and it['state'] == 'run', 'сборка шла на сервере, пока n8n перезапускался, — видно её проценты', S['render'])
it = live._rec_item(dict(base, status='preview_ready', tl=tl + [{'s': 'rendering', 'at': iso(3)}, {'s': 'preview_ready', 'at': iso(0)}], resume=rz), {'jobs': jobs + [dict(run, status='done', finished=T - 60)]}, {}, {}, T)
check(it['state'] == 'done' and '40 мин' in it['head'], 'готово: общее время — с начала, вместе со сбоем', it['head'])
db.close()
print('ИТОГ:', 'всё прошло' if not fails else 'ошибок %d' % fails)
sys.exit(1 if fails else 0)
