"""Короткие новости: сценарий (КН1), вставки 9:16 (КН2), монтаж (КН3) — настоящий сценарий длинных 18.12 и ответ модели 18.12."""
from scen import *
import gzip, copy, datetime as dt
KN1, KN2, KN3, AL, ERR = 'Y0CwZKivyJHb7Q3m', '74cAgRYoBgtdcdnj', '76NV4wTnBHieZwh9', 'neIAc6S8GoHNipQs', 'P4dpsHFBCEFezCXj'
ONLY = sys.argv[1] if len(sys.argv) > 1 else ''
L = json.load(gzip.open(REPO + '/n8n/tests/kn1_long_1812.json.gz')); ANS = json.load(open(REPO + '/n8n/tests/kn1_answer_1812.json'))
now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
ago = lambda **k: (now - dt.timedelta(**k)).isoformat()  # noqa: E731
PLAN = {}
class Svc:
    def __init__(self): self.reset()
    def reset(self, **k): PLAN.clear(); PLAN.update(k); self.n = {}
    def cnt(self, k): self.n[k] = self.n.get(k, 0) + 1; return self.n[k]
    def __call__(self, r):
        p, b = r['path'], r['body']; J = lambda: json.loads(b or b'{}')  # noqa: E731
        if p == '/anthropic/v1/messages':
            if PLAN.get('claude') == 'down': return 529, {'type': 'error', 'error': {'type': 'overloaded_error', 'message': 'Overloaded'}}
            t = 'никак' if PLAN.get('claude') == 'junk' else (ANS if isinstance(ANS, str) else json.dumps(ANS, ensure_ascii=False))
            return 200, ANS if isinstance(ANS, dict) and 'content' in ANS else {'id': 'm', 'model': J()['model'], 'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': t}], 'usage': {'input_tokens': 1, 'output_tokens': 2}}
        if p == '/worker/vertical/inserts': return 200, {'job_id': 'k2'}
        if p == '/worker/vertical/fetch': return 200, {'job_id': 'vf'}
        if p == '/worker/vertical/auto': return 200, {'job_id': 'va'}
        if p == '/worker/drive/list': return 200, {'files': [{'id': 'V1', 'name': 'запись.mov', 'mimeType': 'video/quicktime', 'size': '90000000', 'createdTime': '2026-12-23T12:00:00Z'}]}
        if p.startswith('/worker/jobs/'):
            j = p.split('/')[-1]
            if self.cnt(j) == 1: return 200, {'status': 'running'}
            if PLAN.get('fail') == j: return 200, {'status': 'error', 'error': 'не вышло <1>'}
            if j == 'k2': return 200, {'status': 'done', 'result': {'ready': {'1': {'kind': 'image', 'path': '/a.png'}, '2': {'kind': 'card', 'path': '/b.png'}, '3': {'kind': 'image', 'map916': True, 'path': '/c.png'}, '4': {'kind': 'video', 'path': '/d.mp4'}}, 'fails': [{'marker': '5', 'why': 'файла нет'}], 'map_fails': [], 'total': 5, 'maps': 1}}
            if j == 'vf': return 200, {'status': 'done', 'result': {'audio_url': 'https://media.example/v.mp3', 'duration': 181.2}}
            return 200, {'status': 'done', 'result': {'duration': 171.4, 'len_ok': True, 'cut_s': 12.2, 'retakes': 2, 'segments': 24, 'seconds': 312.5, 'inserts_used': [1, 2, 3], 'inserts_missed': [{'marker': '9', 'why': 'x'}], 'check': {'ok': True, 'stats': {'host_share': 0.55}, 'warn': []}, 'url': 'https://media.example/v.mp4', 'final_url': 'https://media.example/v.mp4', 'ear': {'clean': 3}}}
        if p == '/aai/v2/transcript': return 200, {'id': 'tr', 'status': 'queued'}
        if p == '/aai/v2/transcript/tr':
            if r['method'] == 'DELETE': return 200, {'id': 'tr'}
            if PLAN.get('aai'): return 200, {'id': 'tr', 'status': 'error', 'error': 'no speech'}
            return 200, {'id': 'tr', 'status': 'completed', 'words': [{'text': 'Привет', 'start': 10, 'end': 300, 'confidence': 0.9}, {'text': 'мир.', 'start': 320, 'end': 600, 'confidence': 0.9}]}
S, tg = Svc(), TG()
T = Twin([AL, ERR, KN1, KN2, KN3]); T.calm = 4
T.mock.routes += [S, tg]
def rs(tgfail=None, **k):
    def go(): S.reset(**k); tg.reset(tgfail)
    return go
NORM = [(r'\n?https?://\S+/executions/\d+', ''), (r'\n\S*/#/runs\?id=\d+', ''), (r'\bshort(_day)?-\d{8}(-\d{4})?-[a-z0-9]{2,5}\b', 'short-НОМЕР')]
V = dict(SHORT, v_seconds=170, fx_v_script='TRUE', fx_v_inserts='TRUE', fx_v_montage='TRUE', drive_folder_id='fV', v_preset='Базовый', words_per_min=165, hashtags='#новости', style_prompt='коротко')
D = [row('studio_directions', **NEWS), row('studio_directions', **V)]
LONG = row('k_episodes', id=L['id'], direction_id='news', mode='sources', status='inserts_ready', script=L['script'], meta={}, created_at=now.isoformat())
SS = {'title': 'к', 'segments': [{'heading': 'а', 'text': 'б [1] в'}], 'inserts': [{'marker': str(i), 'kind': k} for i, k in enumerate(('screenshot', 'number', 'map', 'source_media', 'quote'), 1)], 'v': {'from': L['id'], 'lay': {}}}
SHS = row('k_episodes', id='short_day-s', direction_id='short_day', mode='sources', status='script_ready', script=SS, meta={})
INS = [row('k_inserts', episode_id=L['id'], marker=str(i), kind=k, path=f'/data/media/x/{i}.png', status='ok', note='н', spec={'lat': 50.1, 'source': 'УП'}) for i, k in enumerate(('screenshot', 'number', 'map'), 1)]
KW = dict(norm=NORM, order=False, tables=['k_episodes', 'k_files', 'studio_outbox', 'studio_settings'], skip_nodes=('Ошибка в процессе', 'Монтаж упал'), ignore=r"\.ct: n8n .application/x-www-form-urlencoded. ≠ Студия ..$|kn3_exec|resume\.exec|база.studio_settings\[\d+\].*(login|key:|Студии \{)")
def case(name, *a, **k):
    if ONLY and ONLY not in name: return
    return T.case(name, *a, **dict(KW, **k))
GO = [{'timestamp': 'x'}]
case('КН1: сценарий', KN1, GO, D + [LONG], reset=rs())
case('КН1: ответ не разобрать', KN1, GO, D + [LONG], reset=rs(claude='junk'))
case('КН1: Claude лежит', KN1, GO, D + [LONG], reset=rs(claude='down'))
case('КН1: нечего', KN1, GO, D, reset=rs())
case('КН2: вставки', KN2, GO, D + [LONG, SHS] + INS, reset=rs())
case('КН2: сервер не смог', KN2, GO, D + [LONG, SHS] + INS, reset=rs(fail='k2'))
case('КН3: запись по сценарию', KN3, GO, D + [LONG, SHS] + INS, reset=rs())
case('КН3: без сценария', KN3, GO, D, reset=rs())
case('КН3: монтаж упал', KN3, GO, D + [LONG, SHS] + INS, reset=rs(fail='va'))
case('КН3: расшифровка не вышла', KN3, GO, D + [LONG, SHS] + INS, reset=rs(aai=True))
print('итог', T.good, T.bad); T.n.stop(); os._exit(0)
