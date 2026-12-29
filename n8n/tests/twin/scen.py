"""Заготовки: направления, выпуски, подставные ответы сервисов."""
from twin import *
import shutil
NEWS = dict(workspace_id='main', id='news', sort=1, name='Без сказок — новости', mode='sources', enabled='TRUE', sources_on='TRUE', publish_youtube='TRUE', youtube_privacy='private', drive_folder_id='folder1',
            hashtags='#БезСказок #новости #война', publish_facebook='TRUE', fx_yt_captions='TRUE', fx_ai_label='TRUE', minutes=30)
AUTO = dict(workspace_id='main', id='auto', sort=2, name='Автоматизация и уроки', mode='free', enabled='TRUE', publish_youtube='TRUE', youtube_privacy='private', drive_folder_id='folder2',
            hashtags='#автоматизация', yt_credential_id='RrI6NYu65WD1L8nw')
SHORT = dict(workspace_id='main', id='short_day', sort=3, name='Короткие новости — главное за день', mode='sources', enabled='TRUE', publish_youtube='TRUE', youtube_privacy='private', drive_folder_id='folder3',
             hashtags='#БезСказок #новости', format='vertical', fx_v_publish='TRUE', fx_v_montage='TRUE', fx_v_script='TRUE', fx_v_inserts='TRUE')
SCRIPT = {'title': 'Тест: 2 погибших в Киеве', 'yt_title': 'Очень длинный заголовок для YouTube, который не помещается в сто знаков и поэтому должен быть обрезан ровно там, где нужно, не раньше', 'yt_description': 'Описание "в кавычках" & <тегами>\nвторая строка',
          'tags': ['Украина', 'Киев', 'ракеты'], 'source_list': [{'url': 'https://a.b/c', 'title': 'Новость раз', 'source_name': 'УП'}, {'title': 'без ссылки'}, {'url': 'https://d.e', 'title': 'Х' * 120}],
          'segments': [{'heading': 'Киев', 'text': 'текст', 'opinion': ['тезис один', 'тезис два']}, {'heading': 'Свет', 'text': 'т2'}, {'heading': 'Дроны', 'text': 'т3', 'opinion': ['моё']}]}
META = {'script_id': 's1', 'final_url': 'http://x/final.mp4', 'chapters_text': '00:00 Начало\n01:10 Киев', 'credits': ['Фото: А', 'Фото: А', 'Видео: Б'], 'shorts': [{'name': 'short_1', 'title': 'Первый'}, {'name': 'short_2'}, {'name': 'short_3', 'title': 'Третий шортс с очень длинным названием, которое точно не поместится в отведённые YouTube сто знаков'}],
        'pub': {'youtube': {'title': 'Заголовок из Студии', 'description': 'Текст из Студии', 'hashtags': ['#Киев', 'дроны']}, 'shorts': {'short_1': {'title': 'Ш1', 'description': 'описание', 'hashtags': ['#Киев удар', '#БезСказок']}}}}


def ep(id='news-1', direction_id='news', status='publishing', script=SCRIPT, meta=META, mode='rec', **k):
    return row('k_episodes', id=id, direction_id=direction_id, mode=mode, status=status, script=script, meta=meta, **k)


def files(eid, names, size=700_000):
    d = f'{MEDIA}/{eid}/out'
    shutil.rmtree(f'{MEDIA}/{eid}', ignore_errors=True); os.makedirs(d)
    for i, n in enumerate(names):
        with open(f'{d}/{n}', 'wb') as f:
            f.write(bytes([i + 1]) * (size + i))
    os.system(f'chmod -R a+rX {MEDIA}')


class YT:
    """Подставной YouTube: загрузка кусками, субтитры, статус, обложка. fail — что сломать."""
    def __init__(self):
        self.reset()

    def reset(self, **fail):
        self.n, self.got, self.fail, self.asked = 0, {}, fail, 0

    def __call__(self, r):
        p = r['path']
        if p == '/gtoken':
            return 200, {'access_token': 'gtoken', 'expires_in': 3599, 'token_type': 'Bearer'}
        if p == '/google/upload/youtube/v3/videos':
            self.n += 1
            if self.fail.get('video') == self.n or self.fail.get('video') == 'all':
                return 403, {'error': {'code': 403, 'message': 'The request cannot be completed because you have exceeded your quota.', 'errors': [{'reason': 'quotaExceeded'}]}}
            return 200, b'', 'application/json', {'Location': f'{MOCK}/google/session/{self.n}'}
        if p.startswith('/google/session/'):
            k = p.rsplit('/', 1)[1]; m = re.match(r'bytes (\d+)-(\d+)/(\d+)', r['headers'].get('content-range', ''))
            self.got[k] = self.got.get(k, 0) + len(r['body'])
            if m and int(m.group(2)) + 1 < int(m.group(3)):
                return 308, b'', None, {'Range': f'bytes=0-{m.group(2)}'}
            return 200, {'kind': 'youtube#video', 'id': f'video{int(k):06d}', 'status': {'privacyStatus': 'private'}}
        if p == '/google/upload/youtube/v3/captions':
            if self.fail.get('captions'):
                return 403, {'error': {'code': 403, 'message': 'Субтитры нельзя'}}
            return 200, {}, None, {'Location': f'{MOCK}/google/capsession/1'}
        if p == '/google/capsession/1':
            return 200, {'kind': 'youtube#caption', 'id': 'cap1'}
        if p == '/google/youtube/v3/videos' and r['method'] == 'GET' and 'processingDetails' in str(r['query'].get('part')):   # 29.12: обработан ли выпуск
            self.asked += 1
            if self.fail.get('state') == 'error':
                return 500, {'error': {'code': 500, 'message': 'backendError'}}
            ok = self.asked > int(self.fail.get('slow') or 0)
            return 200, {'items': [{'id': r['query'].get('id'), 'status': {'uploadStatus': 'processed' if ok else 'uploaded', 'privacyStatus': 'private'}, 'processingDetails': {'processingStatus': 'succeeded' if ok else 'processing'}}]}
        if p == '/google/youtube/v3/videos' and r['method'] == 'PUT' and self.fail.get('open') and json.loads(r['body'])['status'].get('privacyStatus') == 'public':
            if self.fail['open'] == 'kept':
                return 200, {'id': json.loads(r['body'])['id'], 'status': {'privacyStatus': 'private'}}
            return 403, {'error': {'code': 403, 'message': 'The request cannot be <b>completed</b> because you have exceeded your quota.'}}
        if p == '/google/youtube/v3/videos' and r['method'] == 'PUT':
            return 200, {'id': json.loads(r['body'])['id'], 'status': json.loads(r['body'])['status']}
        if p == '/google/youtube/v3/channels':
            if self.fail.get('login') == 401:
                return 401, {'error': {'code': 401, 'message': 'Request had invalid authentication credentials. Expected OAuth 2 access token', 'status': 'UNAUTHENTICATED'}}
            return 200, {'kind': 'youtube#channelListResponse', 'items': [] if self.fail.get('login') == 'none' else [{'id': 'UC1', 'snippet': {'title': 'Без сказок', 'customUrl': '@bez'}}]}
        if p == '/google/upload/youtube/v3/thumbnails/set':
            if self.fail.get('thumb'):
                return 403, {'error': {'code': 403, 'message': "The thumbnail can't be set for the specified video. The request might not be properly authorized."}}
            return 200, {'kind': 'youtube#thumbnailSetResponse', 'items': [{}]}


class TG:
    def __init__(self):
        self.reset()

    def reset(self, fail=None):
        self.n, self.fail = 100, fail

    def __call__(self, r):
        p = r['path']
        if p.startswith('/tg/file/bot'):
            return 200, b'OggS' * 500, 'audio/ogg'
        if p.startswith('/tg/bot'):
            m = p.rsplit('/', 1)[1]
            if self.fail and m == self.fail:
                return 400, {'ok': False, 'error_code': 400, 'description': "Bad Request: can't parse entities: Unsupported start tag"}
            self.n += 1
            if m == 'getFile':
                return 200, {'ok': True, 'result': {'file_id': 'f1', 'file_unique_id': 'u', 'file_size': 2000, 'file_path': 'voice/file_12.oga'}}
            if m == 'answerCallbackQuery':
                return 200, {'ok': True, 'result': True}
            return 200, {'ok': True, 'result': {'message_id': self.n, 'chat': {'id': 6293812767}, 'text': 'x'}}


def join_uploads(hits):
    """Куски загрузки → один запрос с общим размером: n8n шлёт по 256 КБ, движок — по 32 МБ, на YouTube приходит одно и то же."""
    out, seen = [], {}
    for h in hits:
        if h['path'].startswith('/google/session/'):
            k = h['path']
            if k in seen:
                seen[k]['b'] += len(h['body'])
                continue
            seen[k] = {'b': len(h['body']), 'path': k}
            out.append(seen[k])
        else:
            out.append(h)
    res = []
    for h in out:
        if 'b' in h:
            res.append({'method': 'PUT', 'path': h['path'], 'query': {}, 'headers': {}, 'body': b'%d' % h['b']})
        else:
            res.append(h)
    return res
