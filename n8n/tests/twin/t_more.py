"""Ветки, которых не касались остальные сценарии (список даёт cover.py): второй канал YouTube в статистике, публикация «Автоматизации» во всех
вариантах, «Переделать вставки» до конца, запасные ходы — база не приняла сценарий, сообщение о сбое не легло в очередь, нет функции «сбой монтажа»."""
from scen import *
import copy, gzip, datetime as dt, hashlib
import twin
here = os.path.dirname(os.path.abspath(__file__))
src = open(here + '/t_rest.py', encoding='utf-8').read()
exec(src[src.index('now = dt.'):src.index('S, yt, tg =')], globals())          # подставные YouTube Analytics, Reporting, комментарии — те же, что в t_rest
K8, K8B, K8K, K8R, REDO, K4, AL, ERR, K6A, KN3, KN4, DOR, CHK = ('Ap1dkyGC7V8tSNRu', 'DHw51MX7j19PgNND', 'X3DrCWXchLhqqIS6', 'MZ4I9BOoHeBnYWk7', 'XhQQcJs1SrIxr3cD', '5x8UJwEEGoi4E19a', 'neIAc6S8GoHNipQs', 'P4dpsHFBCEFezCXj',
    '84jjGV8HeP78q1di', '76NV4wTnBHieZwh9', 'LcDnVcnPfyMWHcAV', 'HP3PRZIcV21so7bH', 'Wq0KgYrpGRXs1jEJ')
ONLY = sys.argv[1] if len(sys.argv) > 1 else ''
def bad(fid, name, err):   # маленький процесс, который падает: смотрим, что сделает его обработчик сбоя
    return {'id': fid, 'name': name, 'settings': {'executionOrder': 'v1', 'errorWorkflow': err, 'timezone': 'Europe/Sofia'}, 'nodes': [
        {'id': 'a', 'name': 'Старт', 'type': 'n8n-nodes-base.executeWorkflowTrigger', 'typeVersion': 1.1, 'position': [0, 0], 'parameters': {'inputSource': 'passthrough'}},
        {'id': 'b', 'name': 'Ждать', 'type': 'n8n-nodes-base.code', 'typeVersion': 2, 'position': [200, 0], 'parameters': {'jsCode': "throw new Error('сервис не ответил <b>1</b>');"}}],
        'connections': {'Старт': {'main': [[{'node': 'Ждать', 'type': 'main', 'index': 0}]]}}}
EX = {g['id']: g for g in (bad('failMario0000001', 'WF-9 · личный процесс', AL), bad('failTelegram0001', 'Студия · 📮 Уведомления (проверка)', AL), bad('failQueue0000001', 'К99 · проверка', AL), bad('failMontage00001', 'К5 · 🎬 Монтаж (папки на Диске → превью)', ERR))}
_g = twin.graph
twin.graph = lambda f: copy.deepcopy(EX[f]) if f in EX else _g(f)
S, yt, tg = Svc(), YT(), TG()
VS = {}
def rest(r):
    p, b = r['path'], r['body']; J = lambda: json.loads(b or b'{}')   # noqa: E731
    if p == '/worker/trim': return 200, {'ok': True}
    if p == '/worker/vertical/tg_version': return 200, {'ok': True, 'mb': 41}
    if p == '/worker/vertical/fetch': return 200, {'job_id': 'vf'}
    if p == '/worker/vertical/auto': return 200, {'job_id': 'va'}
    if p == '/worker/drive/list': return 200, {'files': [{'id': 'V1', 'name': 'запись.mov', 'mimeType': 'video/quicktime', 'size': '90000000', 'createdTime': '2026-12-23T12:00:00Z'}]}
    if p == '/worker/jobs/vf': return 200, {'status': 'error', 'error': 'Диск не отдал <файл>'}
    if p == '/studio/internal/shorts/publish': return 200, {'ok': True, 'social': {'facebook': {'ok': True}, 'telegram': {'ok': True}}}
    if p.startswith('/worker/') and p.split('/')[-1] in ('graphic', 'screenshot', 'media', 'save', 'download'):
        q = J()
        if p.endswith('download') and VS.get('nostock'): return 502, {'detail': 'не скачалось'}
        if p.endswith(('screenshot', 'media')) and q.get('name', '').endswith('4'): return 500, {'detail': 'страница не открылась'}
        return 200, {'path': f"/data/media/{q.get('episode_id')}/{q.get('name')}.png", 'credit': q.get('credit') or ''}
    if p == '/worker/thumbs': return 200, {'images': []}
    if p == '/pixabay/api/videos/': return 200, {'hits': [{'id': 7, 'pageURL': 'https://pixabay.com/videos/7', 'tags': 'city, night, road', 'duration': 12, 'user': 'u', 'videos': {s: {'url': f'https://cdn.pixabay.com/{s}.mp4', 'width': 1920, 'height': 1080, 'size': 9000000} for s in ('large', 'medium')}}]}
    if p.startswith(('/pixabay', '/coverr', '/openverse')): return 200, {'hits': [], 'results': []}
    if p.startswith(('/wiki', '/nasa')): return 200, {}
T = Twin([AL, ERR, K8, K8B, K8K, K8R, K4, REDO, K6A, KN3, KN4, DOR, CHK, *EX]); T.calm = 4
T.mock.routes += [rest, tg, S, yt]
def rs(tgfail=None, v=None, **k):
    def go(): S.reset(**k); yt.reset(); tg.reset(tgfail); VS.clear(); VS.update(v or {})
    return go
FX = dict(fx_early_stats='TRUE', fx_comments='TRUE', fx_yt_deep='TRUE')
AV = dict(AUTO, id='avtomatizaciya-i-uroki', **FX)
D = [row('studio_directions', **dict(NEWS, **FX)), row('studio_directions', **AV), row('studio_directions', **SHORT)]
E = [ep(id='news-1', status='published', youtube_id='yA', created_at=ago(days=5), meta={'stats': {'total_ms': 1200000}, 'published': {'youtube': {'at': ago(hours=4)}}}),
     ep(id='auto-1', direction_id=AV['id'], status='published', youtube_id='yC', created_at=ago(days=4), meta={'stats': {'total_ms': 600000}, 'yt_shorts': [{'id': 'sC', 'name': 'short_1'}], 'published': {'youtube': {'at': ago(hours=5)}}})]
NORM = [(r'\n?https?://\S+/executions/\d+', ''), (r'\n\S*/#/(runs\?id|logs\?run)=\d+', ''), (r'20\d\d-\d\d-\d\d( |T)\d\d:\d\d:\d\d(\.\d+)?(Z|\+00:?0?0?)?', '<миг>'), (r'\bshort(_day)?-\d{8}(-\d{4})?-[a-z0-9]{2,5}\b', 'short-НОМЕР')]
TB = ['k_episodes', 'k_inserts', 'k_files', 'studio_outbox']
KW = dict(tables=TB, norm=NORM, order=False, skip_nodes=('Ошибка в процессе', 'Монтаж упал'), ignore=r"\.ct: n8n .application/x-www-form-urlencoded. ≠ Студия ..$|fileType|fileSize|\]\.bytes: |kn3_exec")
def case(name, *a, **k):
    if ONLY and ONLY not in name: return
    return T.case(name, *a, **dict(KW, **k))
GO = [{'timestamp': 'x'}]
STAT = lambda *a: None  # noqa: E731
for nm, f in (('К8', K8), ('К8-Б', K8B), ('К8-К', K8K), ('К8-Р', K8R)):
    case(nm + ': оба канала', f, GO, D + E, reset=rs())
    case(nm + ': только «Автоматизация», квота', f, GO, D + E[1:], reset=rs(quota=True, noan=True, norights=True))
HOOK = lambda b: [{'headers': {}, 'params': {}, 'query': {}, 'body': b}]  # noqa: E731
SI = {'title': 'т', 'inserts': [{'marker': '1', 'kind': 'number', 'label': '25', 'sub': 'дронов'}, {'marker': '2', 'kind': 'stock', 'query': 'night city road'}, {'marker': '4', 'kind': 'screenshot', 'url': 'https://site.example/a', 'label': 'Статья'}, {'marker': '7', 'kind': 'quote', 'label': 'слова', 'sub': 'кто'}], 'segments': [{'heading': 'х', 'text': '[1] а [2] б [4] в [7]'}]}
ES = [row('k_episodes', id='news-s', direction_id='news', mode='sources', status='inserts_ready', script=SI, meta={}), row('k_episodes', id='news-r', direction_id='news', mode='rec', status='preview_ready', script=SI, meta={'script_id': 'news-s', 'inserts_redo': {'n': 3}})] + \
     [row('k_inserts', episode_id='news-s', marker=m, kind='card', path='', status='fail', note='старое', spec={}) for m in ('1', '2', '4')]
R = {'episode_id': 'news-s', 'record_id': 'news-r', 'only_markers': ['1', '2', '4'], 'after': 'Нажми «Пересобрать» — "новые" вставки встанут.'}
case('переделать вставки: до конца', REDO, HOOK(R), D + ES, reset=rs())
case('переделать вставки: сток не скачался', REDO, HOOK(dict(R, only_markers=['2'])), D + ES, reset=rs(v={'nostock': 1}))
case('фабрика: выпуска нет', K4, [{'episode_id': 'нет-такого'}], D, reset=rs())
BOOM = ["CREATE OR REPLACE FUNCTION twin_boom() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'диск полон'; END $$"]
OFF = lambda t: [f'DROP TRIGGER IF EXISTS twin_boom ON {t}']  # noqa: E731
ON = lambda t: BOOM + OFF(t) + [f'CREATE TRIGGER twin_boom BEFORE INSERT ON {t} FOR EACH ROW EXECUTE FUNCTION twin_boom()']  # noqa: E731
case('сбой личного процесса → бот Mario', 'failMario0000001', GO, D, reset=rs())
case('сбой рассылки → прямо в Telegram', 'failTelegram0001', GO, D, reset=rs())
case('сбой процесса → очередь Студии', 'failQueue0000001', GO, D, reset=rs())
case('сбой, а очередь не приняла → прямо в Telegram', 'failQueue0000001', GO, D + ON('studio_outbox'), reset=rs())
W = [row('k_episodes', id='news-w', direction_id='news', mode='rec', status='rendering', script=SI, meta={'script_id': 'news-s', 'file_name': 'запись.mov'}, drive_file_id='F1')]
FN = "SELECT oid::regprocedure FROM pg_proc WHERE proname IN ('k_montage_failed', 'k_montage_failed_off')"
MOVE = lambda a, b: [f"DO $$ DECLARE f regprocedure; BEGIN FOR f IN SELECT oid::regprocedure FROM pg_proc WHERE proname = '{a}' LOOP EXECUTE 'ALTER FUNCTION ' || f || ' RENAME TO {b}'; END LOOP; END $$"]  # noqa: E731
case('монтаж упал → функция базы', 'failMontage00001', GO, OFF('studio_outbox') + D + W, reset=rs())
case('монтаж упал, функции нет → запасной ход', 'failMontage00001', GO, D + W + MOVE('k_montage_failed', 'k_montage_failed_off'), reset=rs())
F3 = ['final.mp4', 'subs.srt', 'short_1.mp4', 'cover.jpg']
files('auto-1', F3)
IN = [{'episode_id': 'auto-1'}]
DD_ = lambda **k: [row('studio_directions', **dict(AUTO, **k))]  # noqa: E731
P = dict(KW, hits=join_uploads)
BACK = MOVE('k_montage_failed_off', 'k_montage_failed')
M1 = dict(META, shorts=[{'name': 'short_1', 'title': 'Первый'}])
def pub(name, sql, **f):
    if ONLY and ONLY not in name: return
    def go(): S.reset(); yt.reset(**f); tg.reset(); VS.clear()
    T.case(name, K6A, IN, sql, reset=go, **P)
pub('К6-А: YouTube выключен', BACK + DD_(publish_youtube='FALSE') + [ep(id='auto-1', direction_id='auto', meta=M1)])
pub('К6-А: субтитры и картинки ИИ', DD_(fx_yt_captions='TRUE', fx_ai_label='TRUE') + [ep(id='auto-1', direction_id='auto', meta=M1, edl={'inserts': [{'kind': 'ai_image'}]})])
pub('К6-А: выпуск уже вышел', DD_(fx_yt_captions='TRUE') + [ep(id='auto-1', direction_id='auto', meta=M1, youtube_id='oldmain0001')])
pub('К6-А: без шортсов', DD_() + [ep(id='auto-1', direction_id='auto', meta={'script_id': 's1'})])
pub('К6-А: YouTube не принял', DD_() + [ep(id='auto-1', direction_id='auto', meta=M1)], video='all')
pub('К6-А: выпуска нет', DD_())
V = dict(SHORT, v_seconds=170, drive_folder_id='fV', v_preset='Базовый')
case('КН3: запись не скачалась', KN3, GO, [row('studio_directions', **V)], reset=rs())
case('КН4: YouTube выключен', KN4, GO, [row('studio_directions', **dict(SHORT, publish_youtube='FALSE')), ep(id='short-1', direction_id='short_day', status='v_publish', script={'title': 'к'}, meta={'script_id': 'ss1'})], reset=rs(), hits=join_uploads)
case('доработка: нечего', DOR, [{'episode_id': 'news-1', 'stage': 'before'}], D, reset=rs())
print('итог', T.good, T.bad); T.n.stop(); os._exit(0)
