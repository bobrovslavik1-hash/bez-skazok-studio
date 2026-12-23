"""Статистика (К8, К8-Б, К8-К, К8-Р), разбор речи (К9), чужие каналы (К13), аналитик (К10), Claude для Студии, проверка вставок, уборка, копии, алерт."""
from scen import *
import gzip, copy, datetime as dt, hashlib
K8, K8B, K8K, K8R, K9, K13, K10, CLA, CHK, K7, BK, GD, HB, AL = ('Ap1dkyGC7V8tSNRu', 'DHw51MX7j19PgNND', 'X3DrCWXchLhqqIS6', 'MZ4I9BOoHeBnYWk7', 'wJG908YW2lcOs3xl', 'I4hb4zLoQjkRPFqH', 'yj3T1Kerls8bZCoN', 'QcQa2Xfp10tmlei4',
    'Wq0KgYrpGRXs1jEJ', 'kp9CvIgXSqh4ADTH', '0aWz0CSfFBY6NWZ7', 'hGyuecmiAXxE3X3p', 'cXOMklFuRrFmW6T3', 'neIAc6S8GoHNipQs')
ONLY = sys.argv[1] if len(sys.argv) > 1 else ''
DD = json.load(gzip.open(REPO + '/n8n/tests/data_2026-12-10.json.gz'))
now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
ago = lambda **k: (now - dt.timedelta(**k)).isoformat()  # noqa: E731
PLAN = {}
GZ = gzip.compress(b'{"tables": {}}' * 50)
class Svc:
    def __init__(self): self.reset()
    def reset(self, **k): PLAN.clear(); PLAN.update(k); self.n = {}
    def cnt(self, k): self.n[k] = self.n.get(k, 0) + 1; return self.n[k]
    def __call__(self, r):
        p, b, q = r['path'], r['body'], r['query']
        J = (lambda: json.loads(b or b'{}'))
        if p == '/google/youtube/v3/videos':
            if PLAN.get('quota'): return 403, {'error': {'code': 403, 'message': 'The request cannot be completed because you have exceeded your quota.', 'errors': [{'reason': 'quotaExceeded'}]}}
            return 200, {'kind': 'youtube#videoListResponse', 'items': [{'id': v, 'snippet': {'title': 'т ' + v, 'publishedAt': ago(hours=3)}, 'statistics': {'viewCount': str(100 + len(v)), 'likeCount': '7'} if i else {'viewCount': '1234', 'likeCount': '55', 'commentCount': '9'}} for i, v in enumerate((q.get('id') or '').split(','))]}
        if p == '/google/youtube/v3/channels': return 200, {'items': [{'id': 'UC1', 'statistics': {'subscriberCount': '777', 'hiddenSubscriberCount': False}}]}
        if p == '/google/youtube/v3/playlistItems': return 404, {'error': {'code': 404, 'message': 'The playlist identified with the request cannot be found.'}}
        if p == '/google/youtube/v3/commentThreads':
            if q['videoId'] == 'yB': return 403, {'error': {'code': 403, 'message': 'The video identified by the <code>videoId</code> parameter has disabled comments.'}}
            sn = lambda t, a: {'textDisplay': t, 'textOriginal': t, 'authorDisplayName': a, 'authorChannelId': {'value': 'UC' + a}, 'likeCount': 2, 'publishedAt': ago(hours=5), 'updatedAt': ago(hours=5)}  # noqa: E731
            return 200, {'items': [{'id': 'c1', 'snippet': {'videoId': q['videoId'], 'channelId': 'UCme', 'totalReplyCount': 1, 'topLevelComment': {'id': 'c1', 'snippet': sn('Отлично <b>!</b> 😀', 'a')}}, 'replies': {'comments': [{'id': 'c1.r', 'snippet': sn('Спасибо', 'me')}]}}]}
        if p == '/yta/v2/reports':
            if PLAN.get('noan'): return 403, {'error': {'code': 403, 'message': 'YouTube Analytics API has not been used in project 1 before or it is disabled.', 'status': 'PERMISSION_DENIED'}}
            m = q['metrics'].split(','); d = q['dimensions'].split(',')
            if 'elapsedVideoTimeRatio' in d: return 200, {'columnHeaders': [{'name': x} for x in d + m], 'rows': [[k / 10] + [round(1 - k / 12, 3)] * len(m) for k in range(1, 11)]}
            if 'video' in d: return 200, {'columnHeaders': [{'name': x} for x in d + m], 'rows': [[v] + [10.5 + i] * len(m) for i, v in enumerate(q['filters'].split('==')[1].split(','))]}
            return 200, {'columnHeaders': [{'name': x} for x in d + m], 'rows': [['YT_SEARCH'] + [5] * len(m), ['SUBSCRIBER'] + [3] * len(m)]}
        if p == '/ytr/v1/jobs':
            if r['method'] == 'POST': return 200, dict(J(), id='job-new')
            if PLAN.get('norights'): return 403, {'error': {'code': 403, 'message': 'The caller does not have permission', 'status': 'PERMISSION_DENIED'}}
            return 200, ({} if PLAN.get('nojob') else {'jobs': [{'id': 'j0', 'reportTypeId': 'other'}, {'id': 'job1', 'reportTypeId': 'channel_reach_basic_a1', 'name': 'x reach'}]})
        if p == '/ytr/v1/jobs/job1/reports': return 200, {'reports': [{'id': f'r{i}', 'startTime': ago(days=9 - i), 'createTime': ago(days=8 - i), 'downloadUrl': f'{MOCK}/ytr/dl/{i}'} for i in range(4)]}
        if p.startswith('/ytr/dl/'):
            i = p[-1]
            if i == '2': return 500, 'сломано', 'text/plain'
            return 200, 'date,channel_id,video_id,video_thumbnail_impressions,video_thumbnail_impressions_ctr\n2026121%s,UC,yA,1000,%s\n2026121%s,UC,yB,50,0.02\n' % (i, '3.5' if i == '1' else '0.035', i), 'text/csv'
        if p == '/anthropic/v1/messages':
            m = J()
            if PLAN.get('claude') == 'down': return 529, {'type': 'error', 'error': {'type': 'overloaded_error', 'message': 'Overloaded'}}
            if PLAN.get('claude') == 'once' and self.cnt('cl') == 1: return 500, {'type': 'error', 'error': {'type': 'api_error', 'message': 'Internal'}}
            t = {'bad': '{"bad":[{"marker":"2","why":"заглушка cookies"}]}', 'junk': 'не вижу'}.get(PLAN.get('claude'), '{"bad":[]}')
            return 200, {'id': 'msg_1', 'model': m['model'], 'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': t}], 'usage': {'input_tokens': 10, 'output_tokens': 5}}
        if p == '/worker/insert_frames': return 200, {'frames': [{'marker': x['marker'], 't': 1, 'video': x['path'].endswith('mp4'), 'b64': 'QUJD'} for x in J()['items'][:-1]], 'missing': [J()['items'][-1]['marker']]}
        if p == '/worker/cleanup': return (500, {'detail': 'нет'}) if PLAN.get('noclean') else (200, {'ok': True, 'freed_mb': 512, 'disk_free_gb': 4.2 if PLAN.get('low') else 88})
        if p.startswith('/studio/internal/backup/'):
            if PLAN.get('nobackup'): return 500, {'detail': 'ошибка'}
            return 200, GZ, 'application/gzip', {'x-backup-tables': '61', 'x-backup-rows': '12345', 'x-backup-episodes': '40', 'x-backup-sources': '99', 'x-backup-gz-kb': '2048', 'x-backup-raw-kb': '900', 'Content-Disposition': 'attachment; filename="bez-skazok-db.json.gz"'}
        if p == '/studio/internal/gdrive/plan': return 200, {'todo': False} if PLAN.get('nodo') else {'todo': True, 'day': '2026-12-23', 'folder_name': "Копии 'студии'", 'folder_id': 'fold2', 'items': [{'id': 'db', 'name': 'db.json.gz', 'app': {'bsk': 'db', 'day': '2026-12-23'}}, {'id': 'wf', 'name': 'wf.tgz', 'app': {'bsk': 'wf'}}]}
        if p.startswith(('/studio/internal/gdrive/file/', '/studio/internal/hostbackup/file/')): return 200, GZ + p[-2:].encode(), 'application/octet-stream', {'Content-Disposition': 'attachment; filename="copy.tgz"; filename*=UTF-8\'\'%D0%BA%D0%BE%D0%BF%D0%B8%D1%8F.tgz'}
        if p == '/studio/internal/gdrive/report': return 200, {'ok': True, 'delete': ['old1', 'old2']}
        if p == '/studio/internal/hostbackup/plan': return 200, {'items': [] if PLAN.get('nodo') else [{'id': 'h1', 'caption': 'Процессы <1>'}, {'id': 'h2', 'caption': 'Ключи'}]}
        if p.startswith('/studio/internal/'): return 200, {'ok': True}
        if p == '/google/drive/v3/files' and r['method'] == 'GET': return 200, {'files': [] if PLAN.get('nofolder') and 'mimeType' in q.get('q', '') else [{'id': 'fold1', 'name': 'x'}, {'id': 'fold2', 'name': 'y'}]}
        if p == '/google/drive/v3/files': return 200, {'id': 'foldNEW', 'name': J().get('name')}
        if p == '/google/upload/drive/v3/files': return 200, b'', None, {'Location': f"{MOCK}/google/up/{1 if J()['name'].startswith('db') else 2}"}
        if p.startswith('/google/up/'): return 200, {'id': 'd' + p[-1], 'name': 'f' + p[-1], 'size': str(len(b))}
        if p.startswith('/google/drive/v3/files/'): return 200, {'id': p.split('/')[-1], 'trashed': True}
S, yt, tg = Svc(), YT(), TG()
def two(fid, new, first):   # процесс с двумя входами: копия, где первым идёт нужный
    g = graph(fid); g['id'] = new; g['nodes'].sort(key=lambda n: n['name'] != first); return g
import twin
_g = twin.graph
EX = {'K10pdf0000000000': two(K10, 'K10pdf0000000000', 'Студия шлёт PDF'), 'BKnight000000000': two(BK, 'BKnight000000000', 'Каждую ночь 03:40'), 'BKweek0000000000': two(BK, 'BKweek0000000000', 'Расписание: суббота 18:00')}
twin.graph = lambda f: copy.deepcopy(EX[f]) if f in EX else _g(f)
T = Twin([AL, K8, K8B, K8K, K8R, K9, K13, K10, CLA, CHK, K7, GD, HB, *EX]); T.calm = 4
T.mock.routes += [S, tg, yt]
def rs(tgfail=None, **k):
    def go(): S.reset(**k); yt.reset(); tg.reset(tgfail)
    return go
NORM = [(r'\n?https?://\S+/executions/\d+', ''), (r'\n\S*/#/runs\?id=\d+', ''), (r'20\d\d-\d\d-\d\d( |T)\d\d:\d\d:\d\d(\.\d+)?(Z|\+00:?0?0?)?', '<миг>')]
D = [row('studio_directions', **dict(NEWS, fx_early_stats='TRUE', fx_comments='TRUE', fx_yt_deep='TRUE', fx_speech_report='TRUE', fx_precheck='TRUE')), row('studio_directions', **dict(AUTO, fx_early_stats='TRUE', fx_comments='TRUE', fx_yt_deep='TRUE'))]
E = [ep(id='news-1', status='published', youtube_id='yA', created_at=ago(days=5), meta={'stats': {'total_ms': 1200000}, 'yt_shorts': [{'id': 'sA', 'name': 'short_1'}], 'published': {'youtube': {'at': ago(hours=4)}}}), ep(id='news-2', status='partial', youtube_id='yB', created_at=ago(days=3)),
     ep(id='auto-1', direction_id='avtomatizaciya-i-uroki', status='published', youtube_id='yC', created_at=ago(days=4), meta={'stats': {'total_ms': 600000}})]
KW = dict(norm=NORM, order=False, skip_nodes=('Ошибка в процессе',), ignore=r"\.ct: n8n .application/x-www-form-urlencoded. ≠ Студия ..$|document\.len: n8n 11|\]\.bytes: ")
def case(name, *a, **k):
    if ONLY and ONLY not in name: return
    return T.case(name, *a, **dict(KW, **k))
GO = [{'timestamp': 'x'}]
HOOK = lambda body: [{'headers': {}, 'params': {}, 'query': {}, 'body': body}]  # noqa: E731
case('К8: два канала', K8, GO, D + E, reset=rs())
case('К8: аналитика не включена, квота', K8, GO, D + E, reset=rs(noan=True, quota=True))
case('К8: выпусков нет', K8, GO, D, reset=rs())
ST = [f"UPDATE k_episodes SET meta = meta || jsonb_build_object('pub', 1) WHERE FALSE"]
case('К8-Б: первые сутки', K8B, GO, D + E, reset=rs())
case('К8-Б: квота', K8B, GO, D + E, reset=rs(quota=True))
case('К8-К: комментарии', K8K, GO, D + E, reset=rs())
def STAT(en, es, a, b):
    x = json.loads(psql('lab_n8n', f"SELECT coalesce(\"staticData\"::text, '{{}}') FROM workflow_entity WHERE id = '{K8R}'").strip() or '{}').get('global')
    y = T.store.stat_get(K8R).get('global')
    print('      память процесса совпала:', re.sub(r'\d{13}', 'N', json.dumps(x, sort_keys=True)) == re.sub(r'\d{13}', 'N', json.dumps(y, sort_keys=True)), '')
case('К8-Р: удержание, трафик, отчёты CTR', K8R, GO, D + E, reset=rs(), after=STAT)
case('К8-Р: задания ещё нет', K8R, GO, D + E, reset=rs(nojob=True, noan=True))
case('К8-Р: нет права на отчёты', K8R, GO, D + E, reset=rs(norights=True))
REC = ep(id='news-r', mode='rec', status='preview_ready', script=DD['script'], created_at=ago(days=1), meta={'script_id': 'news-s', 'stats': {'total_ms': 1423000, 'cut_ms': 90000, 'opinion': [{'seg': 3, 'from_ms': 200000, 'to_ms': 260000}], 'retakes': [{'at_ms': 5000, 'text': 'а б в'}]}})
REC = REC.replace("INSERT INTO k_episodes (", "INSERT INTO k_episodes (edl, ").replace("VALUES (", "VALUES (" + lits({'words': [[s, e, t] for s, e, t in DD['words']], 'keep': []}) + ", ", 1)
case('К9: разбор речи', K9, GO, D + [REC, ep(id='news-r2', mode='rec', status='published', script={'segments': []}, created_at=ago(days=2)).replace("INSERT INTO k_episodes (", "INSERT INTO k_episodes (edl, ").replace("VALUES (", "VALUES ('{}', ", 1)], tables=['studio_speech', 'studio_speech_lists'], reset=rs())
case('К13: три запроса, один чужой', K13, HOOK({'calls': [{'id': 'a', 'ep': 'channels', 'q': {'part': 'snippet,statistics', 'forHandle': '@x'}}, {'id': 'b', 'ep': 'playlistItems', 'q': {'part': 'contentDetails', 'playlistId': 'UUx', 'maxResults': 90}}, {'id': 'c', 'ep': 'search', 'q': {'q': 'x'}}, {'id': 'd', 'ep': 'videos', 'q': {'part': 'statistics', 'id': 'v1,v2'}}]}), D, reset=rs())
case('К10: отчёт', K10, HOOK({'purpose': 'report', 'body': {'model': 'claude-opus-5-5', 'max_tokens': 99999, 'system': 'ты аналитик', 'messages': [{'role': 'user', 'content': 'пакет «ё»'}], 'tools': [{'name': 'report', 'input_schema': {'type': 'object'}}]}}), D, reset=rs(claude='once'))
case('К10: Claude лежит', K10, HOOK({'body': {'model': 'x', 'system': 's', 'messages': [{'role': 'user', 'content': 'q'}]}}), D, reset=rs(claude='down'))
case('К10: PDF', 'K10pdf0000000000', HOOK({'pdf_b64': 'JVBERi0xLjQKJcOkw7zDtsOf', 'caption': 'Отчёт <за> ноябрь', 'file_name': 'Отчёт: 11/2026'}), D, reset=rs())
case('К10: PDF пустой', 'K10pdf0000000000', HOOK({'caption': 'x'}), D, reset=rs())
case('Claude для Студии', CLA, HOOK({'episode_id': 'news-1', 'purpose': 'titles', 'body': {'system': 'пиши', 'messages': [{'role': 'user', 'content': 'тексты'}, {'role': 'assistant', 'content': ''}], 'max_tokens': 500}}), D, reset=rs())
case('Claude для Студии: пусто', CLA, HOOK({'body': {}}), D, reset=rs())
INS = [ep(id='news-c', status='inserts_ready', mode='sources')] + [row('k_inserts', episode_id='news-c', marker=str(i), kind=k, path=f'/data/media/news-c/{i}.{x}', status='ok', note='', spec={'query': 'фраза ' + str(i), 'source': 'УП'}) for i, (k, x) in enumerate((('screenshot', 'png'), ('source_media', 'mp4'), ('stock', 'mp4'), ('card', 'png'), ('screenshot', 'png')), 1)]
for nm, how in (('брак и нет кадра', 'bad'), ('ответ не разобрать', 'junk'), ('Claude лежит', 'down'), ('всё хорошо', 'ok')):
    case('Проверка вставок: ' + nm, CHK, GO, D + INS, tables=['k_inserts', 'studio_outbox'], reset=rs(claude=how))
case('Проверка вставок: нечего', CHK, GO, D, reset=rs())
OLD = [ep(id='news-h', status='rendering', updated_at=ago(hours=9)), ep(id='news-f', status='rendering'), row('k_items', direction_id='news', source_name='a', url='u1', title='t', collected_at=ago(days=40)), row('k_items', direction_id='news', source_name='a', url='u2', title='t', collected_at=ago(days=4))]
case('К7: мало места', K7, GO, D + OLD, tables=['k_episodes', 'k_items'], reset=rs(low=True))
case('К7: сервер не ответил', K7, GO, D + OLD, tables=['k_episodes', 'k_items'], reset=rs(noclean=True))
case('Копия базы: полная', 'BKnight000000000', GO, D + E, reset=rs())
case('Копия базы: Студия не дала — малая', 'BKnight000000000', GO, D + E, reset=rs(nobackup=True))
case('Копия базы: Telegram не принял полную', 'BKnight000000000', GO, D + E, reset=rs(tgfail='sendDocument'))
case('Диск: папка есть', GD, GO, D, reset=rs())
case('Диск: папки нет', GD, GO, D, reset=rs(nofolder=True))
case('Диск: нечего', GD, GO, D, reset=rs(nodo=True))
case('Копия процессов', HB, GO, D, reset=rs())
case('Копия процессов: нечего', HB, GO, D, reset=rs(nodo=True))
WF = [{'id': 'w1', 'name': 'К1 «тест»', 'active': True, 'nodes': [{'name': 'Узел', 'type': 'x.code', 'parameters': {'jsCode': 'a < b && "c"'}}], 'connections': {}, 'settings': {}}, {'id': 'w2', 'name': 'WF-2', 'active': False, 'nodes': [], 'connections': {}, 'settings': {}}]
from app import config
config.N8N_API_URL, config.N8N_API_KEY = MOCK + '/n8napi', 'x'
T.mock.routes.insert(0, lambda r: None if not r['path'].startswith('/n8napi/workflows') else (200, {'data': WF, 'nextCursor': None}) if r['path'].endswith('/workflows') else (200, next(w for w in WF if r['path'].endswith(w['id']))))
case('Копия процессов по субботам', 'BKweek0000000000', GO, D, reset=rs(), hits=lambda h: [x for x in h if not x['path'].startswith('/n8napi')])
print('итог', T.good, T.bad); T.n.stop(); os._exit(0)
