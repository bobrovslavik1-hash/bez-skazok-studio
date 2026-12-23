"""К5 (монтаж), сбой монтажа, доработка К8: настоящая запись 10.12 (3100 слов) и её сценарий; Диск, расшифровка, Claude и сервер монтажа — подставные, план на Python — настоящий."""
from scen import *
import gzip, copy, datetime as dt, hashlib
sys.path.append(REPO + '/worker')
import plan as mplan
K5, ERR, K8D, K4, AL = 'AZq1S2T4y61hvIFi', 'P4dpsHFBCEFezCXj', 'HP3PRZIcV21so7bH', '5x8UJwEEGoi4E19a', 'neIAc6S8GoHNipQs'
ONLY = sys.argv[1] if len(sys.argv) > 1 else ''
DD = json.load(gzip.open(REPO + '/n8n/tests/data_2026-12-10.json.gz'))
WORDS = [{'text': t, 'start': s, 'end': e, 'confidence': 0.97} for s, e, t in DD['words']]
SHORT_W = [w for w in WORDS if w['end'] < 190000]
PLAN = {}
class Svc:
    def __init__(self): self.lock = threading.Lock(); self.reset()
    def reset(self, **k):
        PLAN.clear(); PLAN.update(k); self.n = {}
    def cnt(self, k):
        with self.lock:
            self.n[k] = self.n.get(k, 0) + 1
            return self.n[k]
    def claude(self, text, model='claude-opus-5-5', stop='end_turn'):
        return 200, {'id': 'msg_1', 'type': 'message', 'model': model, 'stop_reason': stop, 'content': [{'type': 'thinking', 'thinking': '…', 'signature': 'x'}, {'type': 'text', 'text': text}], 'usage': {'input_tokens': 1200, 'output_tokens': 345}}
    def __call__(self, r):
        p, b = r['path'], r['body']
        if p.startswith('/worker/'):
            q = json.loads(b or b'{}') if b else {}; w = p[len('/worker/'):]; ep_ = q.get('episode_id'); path = f"/data/media/{ep_}/{q.get('name')}"
            if w == 'drive/list':
                if q['folder_id'] == 'fA': return 500, {'detail': 'Диск не отвечает'}
                if PLAN.get('nofiles'): return 200, {'files': []}
                return 200, {'files': [{'id': 'F2', 'name': 'вторая.mov', 'mimeType': 'video/quicktime', 'size': '900000000', 'createdTime': '2026-12-23T12:00:00Z'}, {'id': 'F1', 'name': 'запись 1.mov', 'mimeType': 'video/quicktime', 'size': '700000000', 'createdTime': '2026-12-23T11:00:00Z'},
                                       {'id': 'P', 'name': 'x.png', 'mimeType': 'image/png', 'size': '5000000'}, {'id': 'S', 'name': 'мелкий.mp4', 'mimeType': 'video/mp4', 'size': '500'}]}
            if w == 'drive/fetch':
                if PLAN.get('fetch503') and self.cnt('fetch') <= PLAN['fetch503']: return 503, {'detail': 'занят'}
                return 200, {'job_id': 'dl1', 'status': 'queued'}
            if w.startswith('jobs/'):
                k = self.cnt(w)
                if k == 1: return 200, {'status': 'running', 'progress': 10}
                if w.endswith('dl1'): return 200, ({'status': 'error', 'error': 'файл не скачался: 404'} if PLAN.get('dlfail') else {'status': 'done', 'result': {'path': 'rec.mov', 'size': 700000000}})
                if PLAN.get('renderfail'): return 200, {'status': 'error', 'error': PLAN['renderfail']}
                return 200, {'status': 'done', 'result': {'final_url': f'https://media.example/{w}/final.mp4', 'duration_ms': 1300000, 'size_mb': 512, 'shorts': [{'name': 'short_1', 'url': 'https://media.example/s1.mp4'}], 'file_check': {'ok': True, 'lufs': -14.1}, 'review': {'ok': True, 'items': []}, 'parts': {'reused': 3, 'total': 22}}}
            if w == 'audio':
                a = {'url': 'https://media.example/a.mp3', 'duration_ms': 1424000, 'silences': [[1000, 1900], [20000, 21500]], 'screen_share': 0.08, 'loudness': -20.5}
                if PLAN.get('reuse'): a['asr_reuse'] = {'id': 'old', 'status': 'completed', 'language_code': 'ru', 'audio_duration': 1424, 'words': WORDS}
                return 200, a
            if w == 'asr_local':
                if PLAN.get('noasr'): return 500, {'detail': 'модель не загрузилась'}
                t = q['transcript']; t['local_asr'] = {'status': 'ok', 'model': 'gigaam', 'asr_s': 120.5, 'waited_s': 3, 'speed_x': 11.2, 'retimed_n': 4, 'inserted_n': 0, 'inserted': [], 'suspect': None}
                return 200, t
            if w == 'plan':
                if PLAN.get('noplan'): return 500, {'detail': 'план не вышел'}
                try:
                    x = mplan.build(q['ep'], q['tr'], q['ins'], q['dirs'], q.get('au'))
                    return 200, {'ok': True, 'version': 'p1', 'ms': 1500, 'plan': json.loads(json.dumps(x, default=str))}
                except Exception as e:  # noqa
                    return 500, {'detail': f'план: {e.__class__.__name__}: {e}'}
            if w == 'render': return 200, {'job_id': 'r%d' % self.cnt('render'), 'status': 'queued'}
            if w == 'enhance': return (500, {'detail': 'ffmpeg'}) if q['step'] == 'denoise' else (200, {'ok': True, 'step': q['step']})
            if w == 'frames': return 200, {'frames': [] if PLAN.get('noframes') else [{'marker': x['marker'], 't_ms': x['t_ms'], 'b64': 'QUJD'} for x in q['items'][:40]]}
            if w == 'graphic': return 200, {'path': path + '.png'}
            if w in ('download', 'save'): return 200, {'path': path + '.mp4', 'credit': q.get('credit')}
            if w == 'thumbs': return 200, {'images': []}
        if p == '/aai/v2/transcript': return 200, {'id': 'tr-1', 'status': 'queued'}
        if p == '/aai/v2/transcript/tr-1':
            if r['method'] == 'DELETE': return 200, {'id': 'tr-1', 'status': 'completed', 'text': 'Deleted'}
            if PLAN.get('aaifail'): return 200, {'id': 'tr-1', 'status': 'error', 'error': 'no speech'}
            return 200, ({'id': 'tr-1', 'status': 'processing'} if self.cnt('tr') == 1 else {'id': 'tr-1', 'status': 'completed', 'language_code': 'ru', 'audio_duration': 1424, 'text': 'Чернигов.', 'words': SHORT_W if PLAN.get('short') else WORDS, 'utterances': None})
        if p == '/anthropic/v1/messages':
            q = json.loads(b); t = '\n'.join(x if isinstance(x, str) else x.get('text', '') for m in q['messages'] for x in ([m['content']] if isinstance(m['content'], str) else m['content']))
            if '"bad"' in t:
                if PLAN.get('qcfail'): return 200, self.claude('не могу посмотреть кадры', q['model'])[1]
                return self.claude('Смотрю. {"bad":[]} Уточнение: ' + json.dumps({'bad': [{'marker': re.findall(r'вставк\w* (\d+)', t)[0], 'why': 'пустой кадр'}] if PLAN.get('bad') and self.cnt('qc') == 1 else []}, ensure_ascii=False), q['model'])
            if PLAN.get('planbad'): return 529, {'type': 'error', 'error': {'type': 'overloaded_error', 'message': 'Overloaded'}}
            s = {'title': 'Ролик без сценария', 'yt_title': 'Ролик', 'yt_description': 'о', 'tags': ['а'], 'inserts': [{'marker': '1', 'kind': 'number', 'label': '25', 'sub': 'дронов', 'phrase': 'Удар по', 'anchor': 'Чернигов. Удар по', 'number': '25', 'seconds': 5}, {'marker': '2', 'kind': 'icon', 'label': 'Город', 'icon': 'city', 'anchor': ' '.join(w['text'] for w in SHORT_W[60:66]), 'seconds': 5}],
                 'chapters': [{'title': 'Начало', 'anchor': 'Чернигов. Удар'}, {'title': 'Дальше', 'anchor': ' '.join(w['text'] for w in SHORT_W[150:156])}], 'shorts': [{'title': 'Ш1', 'from': ' '.join(w['text'] for w in SHORT_W[20:26]), 'to': ' '.join(w['text'] for w in SHORT_W[90:96])}]}
            return self.claude('```json\n' + json.dumps(s, ensure_ascii=False)[:-1] + ',}\n```', q['model'])
        if p.startswith(('/pixabay', '/coverr', '/wiki', '/openverse', '/nasa')): return 200, {'hits': []}
S, tg = Svc(), TG()
T = Twin([K8D, K4, K5, ERR, AL]); T.calm = 5
T.mock.routes += [tg, S]
def rs(tgfail=None, **k):
    def go(): S.reset(**k); tg.reset(tgfail)
    return go
NORM = [(r'\b(news|topic|auto|short_day)-\d{8}-\d{4}-r?[a-z0-9]{2,6}\b', r'\1-НОМЕР'), (r'\n?https?://\S+/executions/\d+', ''), (r'\n\S*/#/runs\?id=\d+', ''), (r'\b\d\d:\d\d:\d\d\b(?!,)', '<чч:мм:сс>')]
N = dict(NEWS, inserts='screenshot,source_media,quote,card,number,map,post,stock,diagram', cut_pauses='TRUE', cut_retakes='TRUE', fx_script_align='TRUE', fx_align='TRUE', fx_stinger='TRUE', fx_smart_inserts='TRUE', fx_smart_anchors='TRUE', fx_zoom='TRUE', fx_sfx='TRUE',
         fx_live_media='TRUE', fx_cold_open='TRUE', fx_shorts_fit='TRUE', fx_local_asr='TRUE', fx_read_time='TRUE', fx_exit='TRUE', fx_pip_docs='TRUE', enhance_before='loudnorm,denoise', enhance_after='sharpen,topaz', drive_folder_id='fN')
D = ['ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS enhance_before text, ADD COLUMN IF NOT EXISTS enhance_after text', row('studio_directions', **N), row('studio_directions', **dict(AUTO, drive_folder_id='fA')), row('studio_directions', **dict(SHORT, enabled='FALSE'))]
SCR = [row('k_episodes', id='news-s1', direction_id='news', mode='sources', status='inserts_ready', script=DD['script'], meta={})] + \
      [row('k_inserts', episode_id='news-s1', marker=str(i['marker']), kind=i['kind'], path=f"/data/media/news-s1/ins_{i['marker']}.jpg", status='ok' if n % 13 else 'fail', note='n' + str(i['marker']), spec={}) for n, i in enumerate(DD['script']['inserts'])]
TB = ['k_episodes', 'k_inserts', 'k_files', 'studio_outbox']
KW = dict(tables=TB, norm=NORM, order=False, skip_nodes=('Ошибка в процессе', 'Монтаж упал'), ignore=r"\.theme: |\.variant: |openai-organization|\.ct: n8n .application/x-www-form-urlencoded. ≠ Студия ..$|k5_exec|resume\.exec|\.ms: ")
def case(name, *a, **k):
    if ONLY and ONLY not in name: return
    T.case(name, *a, **dict(KW, **k))
GO = [{'timestamp': 'x'}]
case('К5: выпуск по сценарию, план на Python, брак → вторая сборка', K5, GO, D + SCR, reset=rs(bad=True))
case('К5: сервер плана не ответил, точных слов нет, проверка кадров не разобрана', K5, GO, D + SCR, reset=rs(noplan=True, noasr=True, qcfail=True))
case('К5: расшифровка прошлого номера', K5, GO, D + SCR, reset=rs(reuse=True, noframes=True))
case('К5: запись не по сценарию', K5, GO, D + [row('k_episodes', id='news-s1', direction_id='news', mode='sources', status='inserts_ready', script=dict(SCRIPT, segments=[{'heading': 'x', 'text': 'Совсем другой текст про погоду, море и урожай арбузов. ' * 9}]), meta={})], reset=rs(short=True))
case('К5: сценария нет', K5, GO, D, reset=rs(short=True, noframes=True))
case('К5: новых записей нет', K5, GO, D, reset=rs(nofiles=True))
case('К5: монтаж занят', K5, GO, D + [ep(id='news-z', mode='rec', status='rendering')], reset=rs())
case('К5: сервер занят 2 раза на скачивании', K5, GO, D + SCR, reset=rs(fetch503=2, noframes=True))
case('К5: запись не скачалась', K5, GO, D + SCR, reset=rs(dlfail=True))
case('К5: сборка упала по-настоящему', K5, GO, D + SCR, reset=rs(renderfail='кадр битый'))
case('К5: сборка упала на время (503)', K5, GO, D + SCR, reset=rs(renderfail='HTTP 503 Service Unavailable'))
case('К5: расшифровка не вышла', K5, GO, D + SCR, reset=rs(aaifail=True))
case('К5: Claude не ответил на план вставок', K5, GO, D, reset=rs(short=True, planbad=True))
W1 = [row('k_episodes', id='news-r1', direction_id='news', mode='rec', status='recording', drive_file_id='F1', script=DD['script'], meta={'script_id': 'news-s1', 'file_name': 'запись 1.mov', 'resume': {'state': 'wait', 'n': 1, 'step': 'Рендер', 'why': 'Рендер: 503'}})]
case('К5: продолжение после сбоя', K5, GO, D + SCR + W1, reset=rs(noframes=True))
print('итог', T.good, T.bad); T.n.stop(); os._exit(0)
