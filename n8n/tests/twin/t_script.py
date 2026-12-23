"""К2 (бот), К3 (сценарий), К4 (вставки): настоящие материалы 8.12 и настоящий сценарий 18.12, подставные Claude, сайты, сток и сервер монтажа."""
from scen import *
import gzip, copy, datetime as dt, hashlib
K2, K3, K4, K6, K6A, AL, REDO = 'Cg95IoXRHtX0gl9w', '3EI9DdyKU9o7XyfK', '5x8UJwEEGoi4E19a', 'C8kXFSVvCkAlO0lt', '84jjGV8HeP78q1di', 'neIAc6S8GoHNipQs', 'XhQQcJs1SrIxr3cD'
ONLY = sys.argv[1] if len(sys.argv) > 1 else ''
FX = json.load(gzip.open(REPO + '/n8n/tests/memory_0812.json.gz')); LONG = json.load(gzip.open(REPO + '/n8n/tests/kn1_long_1812.json.gz'))['script']
now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
shift = now - dt.datetime.fromisoformat(FX['now'].replace('Z', '+00:00'))
SQL, sid = [], {}
for i in FX['items']:
    k = (i['source_name'], i.get('source_role') or '')
    if k not in sid:
        sid[k] = len(sid) + 1
        SQL.append(row('studio_sources', id=sid[k], workspace_id='main', direction_id='news', type=i['source_type'], url=f'https://t.example/{sid[k]}', name=i['source_name'], role=k[1] or None, enabled=True))
    at = (dt.datetime.fromisoformat(i['published_at'].replace('Z', '+00:00')) + shift).isoformat()
    SQL.append(row('k_items', id=int(i['id']), direction_id='news', source_id=sid[k], source_name=i['source_name'], source_type=i['source_type'], url=re.sub(r'^https?://', MOCK + '/site/', i['url'] or ''), title=i['title'], summary=i['summary'],
                   published_at=at, collected_at=at, weight=i['weight'], content=i['content'], content_kind=i['content_kind']))
for p in FX['passports']:
    d = copy.deepcopy(p); at = dt.datetime.fromisoformat(d['script_at'].replace('Z', '+00:00')) + shift
    d['script_at'], d['date'] = at.isoformat(), at.date().isoformat()
    SQL.append(row('studio_passports', script_id=d['script'], workspace_id='main', direction_id='news', episode_id=d['episode'], status='aired', aired_at=at.isoformat(), script_at=at.isoformat(), data=d))
N = dict(NEWS, inserts='screenshot,source_media,quote,card,number,map,post,stock,diagram', fx_memory='TRUE', fx_echelon='TRUE', fx_smart_sources='TRUE', fx_own_opinion='TRUE', fx_smart_inserts='TRUE', fx_live_media='TRUE', fx_cold_open='TRUE', fx_day_thought='TRUE',
         fx_clean_shots='TRUE', fx_locator_map='TRUE', fx_map_route='TRUE', fx_voice_opinion='TRUE', stock_sources='pixabay,coverr,wikimedia,openverse,nasa')
D = [row('studio_directions', **N), row('studio_directions', **AUTO), row('studio_directions', **dict(SHORT, enabled='FALSE')), row('studio_directions', workspace_id='main', id='topic', sort=5, name='Наука', mode='topic', enabled='TRUE', inserts='stock,card,number,wikimedia,ai_image', ai_images='TRUE', minutes=10)]
ids = [int(m['id']) for m in FX['items'] if m.get('source_role') not in ('propaganda', 'signal')]
Zp = next((m for m in FX['items'] if m.get('source_role') == 'propaganda' and len((m['content'] or m['summary'] or '').split()) > 12), None)
PLAN = {}
h = lambda s: int(hashlib.md5(str(s).encode()).hexdigest(), 16)  # noqa: E731
class Svc:
    def reset(self, **k):
        PLAN.clear(); PLAN.update(k); self.sel = 0; self.lock = threading.Lock()
    def claude(self, text, model='claude-opus-5-5', stop='end_turn'):
        return 200, {'id': 'msg_' + str(h(text) % 10**8), 'type': 'message', 'model': model, 'stop_reason': stop, 'content': [{'type': 'thinking', 'thinking': '…', 'signature': 'x'}, {'type': 'text', 'text': text}], 'usage': {'input_tokens': 1200, 'output_tokens': 345, 'cache_read_input_tokens': 7}}
    def __call__(self, r):
        p, b = r['path'], r['body']
        if p.startswith('/site/'):
            k = h(p) % 6
            if k == 0: return 403, 'Forbidden', 'text/html'
            if k == 1: return 302, b'', None, {'Location': MOCK + '/moved' + p}
            return 200, f'<html><head><meta property="og:description" content="Описание {k}"><meta property="og:image" content="https://x.example/{k}.jpg"></head><body><p>{"Подробности события, длинная строка для проверки. " * 6}</p><script>1</script></body></html>', 'text/html; charset=utf-8'
        if p.startswith('/moved'): return 200, '<p>' + 'Страница переехала, вот её новый текст целиком. ' * 5 + '</p>', 'text/html; charset=utf-8'
        if p == '/anthropic/v1/messages':
            q = json.loads(b); t = '\n'.join(x if isinstance(x, str) else x.get('text', '') for m in q['messages'] for x in ([m['content']] if isinstance(m['content'], str) else m['content']))
            if 'Отбери варианты' in t:
                n = t.count('Вариант ')
                return self.claude(json.dumps({'best': [n % 3 + 1, 1, 2], 'rank': [n % 3 + 1, 1, 2]}), q['model'])
            if 'Ответь одной цифрой: 0' in t: return self.claude('0', q['model'])
            if '"stories"' in t and 'segments' not in t:
                with self.lock: self.sel += 1; n = self.sel
                if PLAN.get('down'): return 529, {'type': 'error', 'error': {'type': 'overloaded_error', 'message': 'Overloaded'}}
                k = 1 if PLAN.get('few') and n == 1 else 10
                ids = [int(x) for x in re.findall(r'#(\d+) \| ', t)]
                return self.claude('```json\n' + json.dumps({'stories': [{'title': f'Сюжет {i + 1}', 'why': 'важно', 'ids': ids[i * 3:i * 3 + 3]} for i in range(k)], 'z': [{'id': int(Zp['id']), 'quote': ' '.join((Zp['content'] or Zp['summary']).split()[:8])}] if Zp else [], 'resonance': 0, 'promise': None, 'fake': None}, ensure_ascii=False) + '\n```', q['model'])
            if PLAN.get('cut') and 'opus' in q['model']: return self.claude(json.dumps({'title': 'обрыв ' + 'слово ' * 60}, ensure_ascii=False), q['model'], 'max_tokens')
            if PLAN.get('opus') == 'down' and 'opus' in q['model']: return 500, {'type': 'error', 'error': {'type': 'api_error', 'message': 'Internal server error'}}
            s = {k: copy.deepcopy(LONG.get(k)) for k in ('title', 'yt_title', 'yt_description', 'tags', 'segments', 'inserts', 'claims', 'shorts', 'chapters', 'cold_open_end') if LONG.get(k) is not None}
            if PLAN.get('stock'):
                for i, x in enumerate(s['inserts']):
                    if i % 4 == 0: x.update(kind='stock', query='city night traffic', queries=['city night traffic', 'city lights', 'urban road'])
                    if i % 9 == 1: x.update(kind='wikimedia', query='Kyiv bridge')
                    if i % 11 == 2: x.update(kind='ai_image', query='robot reading news')
            return self.claude('```json\n' + json.dumps(s, ensure_ascii=False) + '\n```', q['model'])
        if p == '/tavily/search':
            return 200, {'results': [] if PLAN.get('empty') else [{'url': f'https://www.site{i}.com/a', 'title': f'Статья {i}', 'content': 'коротко', 'raw_content': 'Полный текст статьи ' * 40, 'published_date': '2026-12-20'} for i in range(5)]}
        if p.startswith('/worker/'):
            q = json.loads(b or b'{}'); w = p.split('/')[-1]; path = f"/data/media/{q.get('episode_id')}/{q.get('name')}"
            if w == 'screenshot':
                if h(q.get('url')) % 5 == 0: return 500, {'detail': 'страница не открылась'}
                return 200, {'path': path + '.png', 'captured_at': '23.12 15:00', 'credit': ''}
            if w == 'media':
                if h(q.get('url')) % 3 == 0: return 404, {'detail': 'медиа нет'}
                return 200, {'path': path + '.jpg', 'credit': 'Источник: канал', 'kind': 'source_media'}
            if w == 'graphic':
                if q.get('kind') == 'map' and h(q.get('name')) % 2: return 503, 'занят', 'text/plain'
                return 200, {'path': path + '.png', 'kind': 'icon'} if q.get('kind') == 'icon' else {'path': path + '.png'}
            if w == 'download':
                if h(q.get('name')) % 4 == 0: return 502, {'detail': 'не скачалось'}
                return 200, {'path': path + '.mp4', 'credit': q.get('credit')}
            if w == 'save': return 200, {'path': path + '.png', 'credit': q.get('credit')}
            if w == 'thumbs': return 200, {'images': [{'i': i, 'b64': 'QUJD' + str(i)} for i in range(len(q.get('urls') or []))]}
            if w == 'trim': return 200, {'ok': True}
        if p == '/pixabay/api/videos/':
            q = r['query'].get('q', '')
            return 200, {'total': 9, 'hits': [{'id': 100 + i + len(q), 'pageURL': f'https://pixabay.com/videos/{i}', 'type': 'film', 'tags': f'city, night, traffic, {q}', 'duration': 5 + i * 3, 'user': 'u', 'videos': {s: {'url': f'https://cdn.pixabay.com/{s}/{i}-{len(q)}.mp4', 'width': 1920, 'height': 1080, 'size': 10**6 * (i + 1), 'thumbnail': f'https://cdn.pixabay.com/{s}/{i}.jpg'} for s in ('large', 'medium', 'small', 'tiny')}} for i in range(5)]}
        if p == '/pixabay/api/':
            return 200, {'hits': [{'id': 900 + i, 'pageURL': f'https://pixabay.com/photos/{i}', 'type': 'photo', 'tags': 'road, city, light', 'webformatURL': f'https://cdn.pixabay.com/w{i}.jpg', 'largeImageURL': f'https://cdn.pixabay.com/l{i}.jpg', 'imageWidth': 4000, 'imageHeight': 2500, 'user': 'z'} for i in range(4)]}
        if p == '/coverr/videos':
            if PLAN.get('coverr'): return 429, {'message': 'Too many requests'}
            return 200, {'hits': [{'id': f'c{i}', 'title': 'Night city road', 'description': 'cars', 'tags': ['city', 'night'], 'duration': 9.5 + i, 'max_width': 1920, 'max_height': 1080, 'is_vertical': False, 'thumbnail': f'https://cdn.coverr.co/{i}.jpg', 'urls': {'mp4': f'https://cdn.coverr.co/{i}.mp4', 'mp4_download': f'https://cdn.coverr.co/d{i}.mp4', 'mp4_preview': f'https://cdn.coverr.co/p{i}.mp4'}} for i in range(3)]}
        if p == '/wiki/w/api.php':
            if 'video' in r['query'].get('gsrsearch', ''): return 200, {'batchcomplete': ''}
            return 200, {'query': {'pages': {'7': {'pageid': 7, 'index': 2, 'title': 'File:Kyiv.jpg', 'imageinfo': [{'url': 'https://upload.wikimedia.org/Kyiv.jpg?utm_source=x', 'thumburl': 'https://thumb.wikimedia.org/Kyiv-1920.jpg?utm=1', 'descriptionurl': 'https://commons.wikimedia.org/wiki/File:Kyiv.jpg', 'extmetadata': {'Artist': {'value': '<a>Автор</a>'}, 'LicenseShortName': {'value': 'CC BY 4.0'}, 'LicenseUrl': {'value': 'https://cc'}}}]}}}}
        if p == '/openverse/v1/images/': return 200, {'results': [{'id': 'o1', 'title': 'City road', 'url': 'https://live.staticflickr.com/1.jpg', 'thumbnail': 'https://api.openverse.org/t1', 'width': 3000, 'height': 1700, 'license': 'by', 'license_version': '2.0', 'license_url': 'https://cc', 'creator': 'Кто-то', 'foreign_landing_url': 'https://flickr.com/1', 'tags': [{'name': 'city'}]}]}
        if p == '/nasa/search': return 200, {'collection': {'items': [{'data': [{'title': 'Earth at night', 'nasa_id': 'n1', 'keywords': ['city'], 'photographer': 'NASA'}], 'links': [{'href': 'https://images-assets.nasa.gov/n1~thumb.jpg'}]}]}}
        if p == '/openai/v1/images/generations': return 200, {'data': [{'b64_json': 'QUJDREVG'}]}
        if p == '/openai/v1/audio/transcriptions':
            if PLAN.get('whisper'): return 429, {'error': {'message': 'You exceeded your current quota', 'type': 'insufficient_quota'}}
            return 200, {'text': 'Ну, короче,  я думаю, что это важно. Э-э, правда.', 'usage': {'type': 'duration', 'seconds': 7}}
        if p == '/studio/internal/bot':
            if PLAN.get('bot'): return 500, {'detail': 'сломалось'}
            q = json.loads(b); return 200, {'text': 'Вчера: 450 просмотров <b>и</b> ' + q['text']}
        if p == '/studio/internal/meta/publish': return 200, {'ok': True}
S = Svc(); yt, tg = YT(), TG()
T = Twin([K6A, K6, K4, K3, REDO, AL, K2]); T.calm = 5
T.mock.routes += [yt, tg, S]
def rs(tgfail=None, **k):
    def go(): S.reset(**k); yt.reset(); tg.reset(tgfail)
    return go
NORM = [(r'\b(news|topic|auto|short_day)-\d{8}-\d{4}-[a-z0-9]{2,5}\b', r'\1-НОМЕР'), (r'(ДЛИННЫЙ|КОРОТКИЙ)?_?суфл[её]р[^"\s]*?\.(txt|md|html)', 'СУФЛЕР'), (r'"fetched_at": ?"[^"]+"', ''), (r'\d\d\.\d\d\.\d{4},? \d\d:\d\d', '<время>'), (r'\d\d:\d\d(:\d\d)?(?= по | \(|$)', '<чч:мм>'), (r'20\d\d-\d\d-\d\dT\d\d:\d\d:\d\d\.\d+Z', '<миг>')]
TB = ['k_episodes', 'k_inserts', 'studio_outbox', 'studio_memory_holds', 'k_files']
KW = dict(tables=TB, norm=NORM + [(r'\n?https?://\S+/executions/\d+', ''), (r'\n\S*/#/runs\?id=\d+', '')], order=False, skip_nodes=('Ошибка в процессе',), ignore=r'\.theme: |\.variant: |openai-organization|\.ct: n8n .application/x-www-form-urlencoded. ≠ Студия .. *$')
def case(name, *a, **k):
    if ONLY and ONLY not in name: return
    T.case(name, *a, **dict(KW, **k))
START = lambda **k: [dict({'action': 'script', 'mode': 'sources', 'direction_id': 'news', 'minutes': 30, 'topic': '', 'chat_id': '6293812767'}, **k)]  # noqa: E731
OLD = [row('k_episodes', id='news-old', direction_id='news', mode='sources', status='script_ready', script={'title': 'старый'}, meta={})]
case('К3: выпуск из источников, один повтор отбора, Opus оборвался → Sonnet', K3, START(), D + SQL + OLD, reset=rs(few=True, cut=True))
case('К3: всё с первого раза, сток во вставках', K3, START(), D + SQL, reset=rs(stock=True, coverr=True))
case('К3: проба отбора', K3, START(dry_run=True), D + SQL, reset=rs())
case('К3: источники пусты', K3, START(), D, reset=rs())
case('К3: отбор не ответил', K3, START(), D + SQL, reset=rs(down=True))
case('К3: Opus лежит → Sonnet', K3, START(), D + SQL, reset=rs(opus='down'))
case('К3: тема', K3, START(mode='topic', direction_id='topic', topic='Что такое тревожность', minutes=10), D, reset=rs(stock=True))
case('К3: тема, поиск пуст', K3, START(mode='topic', direction_id='topic', topic='Нет такого', minutes=10), D, reset=rs(empty=True))
case('К3: нет направления', K3, START(direction_id='zzz'), D, reset=rs())
case('К3: файл в Telegram не ушёл', K3, START(), D + SQL, reset=rs(tgfail='sendDocument'))
SCR = {'title': 'x', 'segments': [{'heading': 'а', 'text': 'т'}], 'inserts': [{'marker': '1', 'kind': 'stock', 'query': 'cat', 'queries': ['cat', 'dog'], 'label': 'Кот'}, {'marker': '2', 'kind': 'wikimedia', 'query': 'Kyiv'}, {'marker': '3', 'kind': 'ai_image', 'query': 'robot'}, {'marker': '4', 'kind': 'number', 'label': '25', 'sub': 'дронов'}, {'marker': '5', 'kind': 'screenshot', 'source_id': 'S1'}], 'sources': {'S1': {'url': 'https://a.b/1', 'source_name': 'УП', 'title': 'т'}}}
E1 = row('k_episodes', id='topic-x', direction_id='topic', mode='topic', status='script_ready', script=SCR, meta={})
case('К4: тема, все виды', K4, [{'episode_id': 'topic-x'}], D + [E1], reset=rs())
case('К4: сценарий без вставок', K4, [{'episode_id': 'topic-x'}], D + [row('k_episodes', id='topic-x', direction_id='topic', mode='topic', status='script_ready', script={'title': 'x', 'segments': []}, meta={})], reset=rs())
case('переделать вставки', REDO, [{'headers': {}, 'params': {}, 'query': {}, 'body': {'episode_id': 'topic-x', 'markers': ['1', '4']}}], D + [E1, row('k_inserts', episode_id='topic-x', marker='1', kind='stock', path='', status='fail', note='', spec={})], reset=rs())
U = lambda text=None, chat=6293812767, **k: [{'update_id': 1, 'message': dict({'message_id': 55, 'from': {'id': chat}, 'chat': {'id': chat, 'type': 'private'}, 'date': 1}, **({'text': text} if text is not None else {}), **k)}]  # noqa: E731
CB = lambda data: [{'update_id': 2, 'callback_query': {'id': '777', 'from': {'id': 6293812767}, 'message': {'message_id': 9, 'chat': {'id': 6293812767}}, 'data': data}}]  # noqa: E731
P1 = ep(id='news-1', status='preview_ready', drive_file_id='f77'); files('news-1', ['final.mp4', 'subs.srt', 'short_1.mp4', 'short_2.mp4', 'short_3.mp4'])
case('бот: /news 30', K2, U('/news 30'), D + SQL, reset=rs())
for t in ('/status', '/dirs', '/help', '/topic', '/держи', '/держи Саров 7', '/вчера', 'как вчерашний выпуск?', '/проба', 'привет'):
    case('бот: ' + t, K2, U(t), D + SQL + [P1], reset=rs())
HOLD = row('studio_memory_holds', workspace_id='main', direction_id='news', words='Саров', until=(now + dt.timedelta(days=2)).isoformat(), created_by='bot')
case('бот: /отпусти Саров', K2, U('/отпусти Саров'), D + [HOLD], reset=rs())
case('бот: чужой', K2, U('/news 30', chat=5), D, reset=rs())
case('бот: кнопка «Опубликовать»', K2, CB('pub:news-1'), D + [P1], reset=rs())
case('бот: «Опубликовать» второй раз', K2, CB('pub:news-1'), D + [ep(id='news-1', status='published')], reset=rs())
case('бот: «Пересобрать»', K2, CB('redo:news-1'), D + [P1, row('k_files', drive_file_id='f77', direction_id='news', name='a.mov', episode_id='news-1')], reset=rs())
case('бот: «Отменить», кнопка устарела', K2, CB('del:news-1'), D + [P1], reset=rs(tgfail='answerCallbackQuery'))
V = dict(voice={'file_id': 'f1', 'duration': 7, 'mime_type': 'audio/ogg'})
WAITS = ep(id='news-s', mode='sources', status='inserts_ready', meta={})
case('бот: голосовое — мнение', K2, U(**V), D + [WAITS], reset=rs())
case('бот: голосовое без сценария', K2, U(**V), D, reset=rs())
case('бот: Whisper не ответил', K2, U(**V), D + [WAITS], reset=rs(whisper=True))
case('бот: голосовое — замена', K2, U(reply_to_message={'message_id': 40}, **V), D + [ep(id='news-s', mode='sources', status='inserts_ready', meta={'voice_op': {'2': {'text': 'старое', 'msg': 40}}})], reset=rs())
case('бот: Студия не ответила', K2, U('/вчера'), D, reset=rs(bot=True))
BOOM = ["CREATE OR REPLACE FUNCTION twin_boom() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'диск полон'; END $$", 'DROP TRIGGER IF EXISTS twin_boom ON k_episodes', 'CREATE TRIGGER twin_boom BEFORE INSERT ON k_episodes FOR EACH ROW EXECUTE FUNCTION twin_boom()']
case('К3: база не приняла сценарий', K3, START(), D + SQL + BOOM, reset=rs())      # последним: ломает таблицу
print('итог', T.good, T.bad); T.n.stop(); os._exit(0)
