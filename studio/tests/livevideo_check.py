"""Живое видео по сюжетам (23.12, задача 76; studio/app/livevideo.py) — на Postgres; каналы Telegram, Claude и сервер монтажа — подставные.
Разметка страницы канала — настоящая (t.me/s/, снято 23.12), тексты выдуманы. Проверяем:
страница канала (альбом из трёх видео, «Media is too big», цитата в ответе — не текст поста), листание назад до нужного часа, повторы
поста в ленте и на странице, место под видео (секунды до следующей вставки), отбор Claude (уверенность, кровь, занятое место, два на сюжет),
репетиция ничего не меняет, выпуск: три видео на выпуск, фото → видео, прежняя вставка сохранена, одинаковые видео фабрики — в карточку поста,
паспорта роликов, второй раз не ищет, забраковано проверкой — фото вернулось, ремонт вставок видео не трогает, n8n выключен — вставки как были,
переключатель выключен — ничего.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/livevideo_check.py"""
import datetime as dt
import hashlib
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from app import feeds, insfix, livevideo as lv, media  # noqa: E402

config.WORKER_KEY = 'x'
fails = 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)) if extra and not cond else ''))
    fails += 0 if cond else 1


NOW = dt.datetime.now(dt.timezone.utc)
iso = lambda h: (NOW - dt.timedelta(hours=h)).strftime('%Y-%m-%dT%H:%M:%S+00:00')  # noqa: E731


def video(ch, n, dur, file=True):
    f = '<video src="https://cdn4.telesco.pe/file/%s%d.mp4?token=T" class="tgme_widget_message_video js-message_video" width="100%%"></video>' % (ch, n) if file else ''
    big = '' if file else '<div class="message_media_not_supported_label">Media is too big</div>'
    return ('<a class="tgme_widget_message_video_player grouped_media_wrap blured %sjs-message_video_player" href="https://t.me/%s/%d?single"> <i class="tgme_widget_message_video_thumb"></i> '
            '<div class="tgme_widget_message_video_wrap js-message_video_wrap"> %s </div> <time class="message_video_duration js-message_video_duration">%d:%02d</time> %s</a>'
            % ('' if file else 'not_supported ', ch, n, f, dur // 60, dur % 60, big))


def post(ch, n, h, text, vids='', reply=''):
    rep = '<a class="tgme_widget_message_reply"><div class="tgme_widget_message_text js-message_reply_text" dir="auto">%s</div></a>' % reply if reply else ''
    return ('<div class="tgme_widget_message text_not_supported_wrap js-widget_message" data-post="%s/%d"><div class="tgme_widget_message_bubble">%s%s'
            '<div class="tgme_widget_message_text js-message_text" dir="auto"><b>%s</b><br><br>Второй абзац.</div>'
            '<a class="tgme_widget_message_date" href="https://t.me/%s/%d"><time datetime="%s" class="time">07:29</time></a></div></div>'
            % (ch, n, rep, vids, text, ch, n, iso(h)))


# ---------- страница канала
page = '<html><body>' + post('kanal_a', 90, 3, 'Мост в Заречном разбит', video('kanal_a', 90, 23) + video('kanal_a', 91, 64) + video('kanal_a', 92, 13), 'Чужая цитата') + \
    post('kanal_a', 95, 2, 'Большое интервью', video('kanal_a', 95, 73, False)) + post('kanal_a', 97, 1, 'Просто текст') + '</body></html>'
vids, first, first_at = media.parse_page(page.encode(), 'Канал А')
check([v['post'] for v in vids] == ['https://t.me/kanal_a/%d' % n for n in (90, 91, 92, 95)] and [v['dur'] for v in vids] == [23, 64, 13, 73], 'страница канала: альбом — три видео со своими ссылками и длиной', vids)
check(vids[0]['file'].startswith('https://cdn4.telesco.pe/file/') and vids[3]['file'] == '', '«Media is too big» — файла нет')
check(vids[0]['text'] == 'Мост в Заречном разбит Второй абзац.', 'текст поста без цитаты из ответа, абзацы не слиплись', vids[0]['text'])
check(first == 90 and abs((NOW - first_at).total_seconds() - 3 * 3600) < 5, 'самый ранний пост страницы и его время')
check(media.tg_key('https://t.me/s/Kanal_A/90?single') == media.tg_key('t.me/kanal_a/90') == 't.me/kanal_a/90' or media.tg_key('https://t.me/s/Kanal_A/90?single') == 't.me/kanal_a/90', 'адрес поста одним видом')

# ---------- каналы и лента: листание, повторы, слишком большое
OLD = ''.join(post('kanal_a', n, 30 + (60 - n) * 0.5, 'Старое %d' % n, video('kanal_a', n, 15)) for n in (40, 50, 60))
PAGES = {'https://t.me/s/kanal_a': page, 'https://t.me/s/kanal_a?before=90': '<html>' + OLD + '</html>',
         'https://t.me/s/kanal_b': '<html>' + post('kanal_b', 7, 4, 'Тот же мост, тот же ролик', video('kanal_b', 7, 23)) + post('kanal_b', 8, 4, 'Кровь на улице', video('kanal_b', 8, 20))
         + post('kanal_b', 9, 5, 'Поздравляем с праздником', video('kanal_b', 9, 300)) + post('kanal_b', 10, 0.5, 'Глава области говорит о мосте', video('kanal_b', 10, 40)) + '</html>'}
PAGES['https://t.me/s/kanal_b?before=7'] = '<html><body></body></html>'   # дальше в канале пусто
FETCHED = []


def fake_fetch(url, accept='', timeout=0):
    FETCHED.append(url)
    if url not in PAGES:
        raise feeds.FeedError('Страница не найдена (404)')
    return url, PAGES[url].encode(), 'text/html'


feeds.fetch = fake_fetch
db.x("INSERT INTO studio_directions (id, name) VALUES ('news', 'Новости') ON CONFLICT DO NOTHING")
check(db.q1("SELECT fx_live_video FROM studio_directions WHERE id = 'news'")['fx_live_video'] == 'FALSE' and not lv.flag_on('news'), 'переключатель по умолчанию выключен')
src = {r: db.q1("INSERT INTO studio_sources (type, url, name, role) VALUES ('telegram', %s, %s, %s) RETURNING id", ('https://t.me/s/' + r, r, r))['id'] for r in ('official', 'propaganda')}
for url, title, media, sid, h in (('https://t.me/kanal_a/95', '🎬 Большое интервью', '', src['official'], 2), ('https://t.me/kanal_a/90', '🎬 Мост', '', src['official'], 3),
                                  ('https://t.me/lenta/5', '🎬 Спасатели на мосту', '', src['official'], 5), ('https://t.me/zlo/6', '🎬 Наши победили', '', src['propaganda'], 5),
                                  ('https://site.org/a', 'Видео на сайте', 'https://site.org/v/clip.mp4?x=1', None, 6), ('https://site.org/b', '🎬 Видео без файла на сайте', '', None, 6),
                                  ('https://t.me/lenta/9', 'Просто пост', 'https://x.org/p.jpg', src['official'], 5)):
    db.x("INSERT INTO k_items (direction_id, source_name, url, title, media_url, source_id, published_at) VALUES ('news', 'Лента', %s, %s, %s, %s, %s)", (url, title, media, sid, NOW - dt.timedelta(hours=h)))
c = lv.set_cfg({'channels': [['kanal_a', 'Канал А', 3], ['kanal_b', 'Канал Б', 1], ['net_takogo', 'Нет', 1]], 'hours': 36, 'per_story': 7})
assert c['total'] == 3 and c['max_s'] == 15
got, errs = lv.collect('news', c, NOW - dt.timedelta(hours=36), NOW)
posts = [v['post'].split('/', 3)[-1] for v in got]
check('kanal_a/60' in posts and 'https://t.me/s/kanal_a?before=90' in FETCHED, 'листает канал назад, пока не дойдёт до нужного часа', posts)
check('kanal_a/95' not in posts, 'слишком большой ролик не берём, даже если он есть в ленте')
check(posts.count('kanal_a/90') == 1 and 'lenta/5' in posts and 'a' in posts, 'лента добавляет свои посты без повторов', posts)
check(not {'zlo/6', 'b', 'lenta/9', 'kanal_b/9'} & set(posts), 'пропаганда, пост без видео, сайт без файла, 5 минут — мимо', posts)
check(errs == ['net_takogo: Страница не найдена (404)'], 'канал не открылся — не сбой, причина в отчёте', errs)
check([v['id'] for v in got] == ['v%d' % i for i in range(1, len(got) + 1)] and got[0]['at'] >= got[-1]['at'], 'свежие сверху')
till = lv.collect('news', c, NOW - dt.timedelta(hours=36), NOW - dt.timedelta(hours=2.5))[0]
check(all(v['at'] <= NOW - dt.timedelta(hours=2.5) for v in till) and len(till) < len(got), 'репетиция прошлого выпуска: ролики, вышедшие позже, не видны')
try:
    lv.set_cfg({'total': 'много'})
    check(False, 'неверная настройка отвергнута')
except lv.LiveError:
    check(lv.cfg()['total'] == lv.CFG['total'], 'неверная настройка отвергнута')

# ---------- сюжеты и места
w = lambda n: ' '.join(['слово'] * n)  # noqa: E731
SCRIPT = {'yt_title': 'Мосты', 'segments': [
    {'heading': 'Мост в Заречном', 'text': f'{w(8)} мост разбит полностью. [1] {w(30)} три пролёта. [2] {w(4)} цитата главы. [3] {w(40)} две опоры. [4] {w(20)}', 'opinion': ''},
    {'heading': 'Бюджет', 'text': f'{w(10)} бюджет принят. [5] {w(30)} дефицит вырос. [6] {w(10)}'},
    {'heading': 'Пуск ракеты', 'text': f'{w(5)} пуск ракеты. [7] {w(25)} видео пуска. [8] {w(30)}'},
    {'heading': 'Только графика', 'text': f'{w(5)} сумма. [9] {w(25)}'},
    {'heading': 'Коротко', 'text': f'{w(5)} ещё пуск. [10] {w(20)} другое видео. [11] {w(20)}'}],
    'inserts': [{'marker': str(m), 'kind': k, 'anchor': a, 'source_url': u} for m, k, a, u in (
        (1, 'source_media', 'мост разбит полностью.', 'https://t.me/s/kanal_a/91'), (2, 'wikimedia', 'три пролёта.', ''), (3, 'quote', 'цитата главы.', ''),
        (4, 'source_media', 'две опоры.', 'https://site.org/most'), (5, 'card', 'бюджет принят.', 'https://site.org/b'), (6, 'number', 'дефицит вырос.', ''),
        (7, 'source_media', 'пуск ракеты.', 'https://site.org/r'), (8, 'source_media', 'видео пуска.', 'https://t.me/kanal_a/60'), (9, 'number', 'сумма.', ''),
        (10, 'source_media', 'ещё пуск.', 'https://t.me/kanal_a/60'), (11, 'source_media', 'другое видео.', 'https://t.me/drugoy/5'))]}
KIND = {str(i['marker']): i for i in SCRIPT['inserts']}


def seed(eid, status='inserts_ready', hours=1):
    db.x("DELETE FROM k_inserts WHERE episode_id = %s", (eid,))
    db.x("DELETE FROM k_episodes WHERE id = %s", (eid,))
    db.x("INSERT INTO k_episodes (id, direction_id, mode, status, script, meta, created_at, updated_at) VALUES (%s, 'news', 'sources', %s, %s, '{}', now() - %s * interval '1 hour', now())",
         (eid, status, db.Jsonb(SCRIPT), hours))
    for m, i in KIND.items():
        ext = 'mp4' if m in ('3', '5', '6', '8', '9', '10', '11') else 'jpg'
        db.x("INSERT INTO k_inserts (episode_id, marker, kind, spec, path, status, note) VALUES (%s, %s, %s, %s, %s, 'ok', 'как было')",
             (eid, m, i['kind'], db.Jsonb({'url': i['source_url'], 'query': i['anchor'], 'source': 'Сайт', 'credit': 'Фото: сайт', 'badge': 'Источник: сайт', 'precheck': 'ok', 'precheck_path': f'/m/{eid}/ins_{m}.{ext}'}),
              f'/m/{eid}/ins_{m}.{ext}'))


def ins(eid):
    return {r['marker']: r for r in db.q('SELECT marker, kind, path, status, note, spec FROM k_inserts WHERE episode_id = %s', (eid,))}


seed('lv-1')
st = lv.stories(SCRIPT, lv._rows('lv-1'))
m1 = {m['marker']: m for m in st[0]['marks']}
check([[m['marker'] for m in s['marks']] for s in st] == [['1', '2', '4'], ['5'], ['7', '8'], [], ['10', '11']], 'места: фото и архив; карточка — только когда другого нет; графика — нет', [[m['marker'] for m in s['marks']] for s in st])
check(abs(m1['1']['room'] - (3 + 30 + 2 + 4) / lv.WPS) < 0.2 and abs(m1['2']['room'] - (2 + 4) / lv.WPS) < 0.2 and abs(m1['4']['room'] - 22 / lv.WPS) < 0.2,
      'свободные секунды — до следующей вставки, которую видео не заменит, или до конца фактов', m1)
check(m1['1']['post'] == 't.me/kanal_a/91' and not m1['1']['vid'] and {m['marker']: m['vid'] for m in st[2]['marks']} == {'7': False, '8': True}, 'пост-источник и «уже видео» у места')

# ---------- Claude и сервер монтажа — подставные
ASKS, WORK, NOTES = [], [], []
ANSWER = {}
MODE = {'ask': '', 'cut_fail': set()}
db.notify = lambda text, kind='info', ws=None: NOTES.append(text)


def fake_ask(purpose, eid, model, system, content, effort=''):
    ASKS.append((purpose, model, effort, content))
    if MODE['ask']:
        raise lv.LiveError(MODE['ask'])
    txt = '\n'.join(x.get('text', '') for x in content)
    ids = {p: v for v, p in re.findall(r'(v\d+) \|[^\n]*?\| ([^|\n]{4,40})', txt)}
    if purpose == 'live_match':
        by = lambda s: [v for v, t in re.findall(r'^(v\d+) \| (.*)$', txt, re.M) if s in t]  # noqa: E731
        ANSWER['ids'] = {'bridge': by('Мост в Заречном'), 'same': by('Тот же мост'), 'blood': by('Кровь'), 'head': by('Глава области'), 'crew': by('Спасатели'), 'rocket': by('Старое 60'), 'site': by('Видео на сайте')}
        i = ANSWER['ids']
        return {'stories': [{'n': 1, 'videos': i['same'] + i['bridge'] + i['blood'] + i['head'] + i['crew'] + ['v999']}, {'n': 2, 'videos': i['bridge'][:1] + i['site']}, {'n': 4, 'videos': i['head']}, {'n': 'x'}]}
    i = ANSWER['ids']
    long_ = i['long']
    return {'picks': [{'story': 1, 'video': long_, 'marker': '2', 'from': 5, 'to': 60, 'conf': 0.95}, {'story': 2, 'video': i['site'][0], 'marker': '5', 'from': 0, 'to': 9, 'conf': 0.4},
                      {'story': 1, 'video': i['blood'][0], 'marker': '4', 'from': 0, 'to': 20, 'conf': 0.9}, {'story': 9, 'video': 'v1', 'marker': '1', 'conf': 1},
                      {'story': 3, 'video': i['rocket'][0], 'marker': '7', 'from': 1, 'to': 14, 'conf': 0.9}, {'story': 1, 'video': i['head'][0], 'marker': '[4]', 'from': 0, 'to': 12, 'conf': 0.8},
                      {'story': 1, 'video': i['crew'][0], 'marker': '4', 'from': 0, 'to': 12, 'conf': 0.75}],
            'clips': [{'video': long_, 'what': 'разбитый пролёт моста', 'place': 'Заречное', 'people': [], 'graphic': False}, {'video': i['blood'][0], 'what': 'улица после удара', 'graphic': True, 'people': []},
                      {'video': i['head'][0], 'what': 'глава области говорит', 'people': ['Иван Мостовой'], 'graphic': False}, {'video': i['rocket'][0], 'what': 'пуск ракеты', 'graphic': False, 'people': 'никого'},
                      {'video': i['site'][0], 'what': 'зал заседаний', 'why_not': 'другое событие', 'graphic': False}]}


def fake_worker(path, body, timeout=300):
    WORK.append((path, body))
    if path == '/live/probe':
        if 'kanal_a90' in body['media_url']:
            return {'ok': False, 'why': 'стоп-кадр: картинка, а не видео'}
        n = int(re.sub(r'\D', '', body['post_url'] or '777') or 777)
        dur = {91: 64, 92: 13, 8: 20, 10: 40, 5: 30, 60: 15}.get(n, 9)
        if n == 91:
            ANSWER['ids']['long'] = body['id']
        return {'ok': True, 'dur': dur, 'w': 1280, 'h': 720, 'scenes': [{'a': 0, 'b': dur, 'dark': False, 'flat': False}], 'frames': [{'t': 1.0, 'b64': 'AAAA'}, {'t': dur / 2, 'b64': 'AAAA'}],
                'sig': [hashlib.md5(b'%d' % n).hexdigest()[:16]]}
    if path == '/live/cut':
        if body['name'] in MODE['cut_fail']:
            raise lv.LiveError('ffmpeg упал')
        s = min(body['b'] - body['a'], body['max_len'])
        return {'path': '/m/%s/%s/%s.mp4' % (body['episode_id'], 'live' if body['dry'] else 'inserts', body['name']), 'ms': int(s * 1000), 'a': body['a'], 'b': body['a'] + s, 'w': 1280, 'h': 720, 'url': 'x'}
    if path == '/screenshot':
        return {'path': '/m/%s/inserts/%s.png' % (body['episode_id'], body['name']), 'credit': 'Скриншот: t.me', 'captured_at': 'сейчас'}
    if path == '/live/reel':
        return {'url': 'https://media.example/reel.mp4', 's': 21.0, 'n': len(body['items'])}
    return {'ok': True}


lv.ask, lv._worker = fake_ask, fake_worker

# ---------- репетиция: выпуск не тронут
before = ins('lv-1')
r = lv.run('lv-1', dry=True)
check(r['state'] == 'done' and ins('lv-1') == before and not db.q1("SELECT meta ? 'live_video' AS x FROM k_episodes WHERE id = 'lv-1'")['x'], 'репетиция: вставки и выпуск не изменились', r.get('why'))
check(r['reel_url'] and 'Репетиция' in NOTES[-1] and 'https://media.example/reel.mp4' in NOTES[-1] and all(b.get('dry') for p, b in WORK if p == '/live/cut') and all(b['episode_id'] == 'lv-1-lv' for _, b in WORK),
      'репетиция: своя папка на сервере и ссылка на нарезку')
check(WORK[-1] == ('/live/clean', {'episode_id': 'lv-1-lv', 'keep_reel': True}), 'после репетиции на сервере остаётся только нарезка', WORK[-1])
check(lv.state()['rehearsal']['placed'] == r['placed'] and lv.state()['media']['used'] == 0, 'итог репетиции сохранён, ролики в медиатеке как «не стоявшие»')
check({x['marker']: x['why'] for x in r['extra']} == {'10': 'тот же ролик уже стоит', '11': 'видео в выпуске хватает'}, 'репетиция говорит, какие видео фабрики лишние', r['extra'])
a_match, a_look = [a for a in ASKS if a[0] == 'live_match'][0], [a for a in ASKS if a[0] == 'live_look'][0]
check(a_match[1] == 'claude-haiku-5-5' and a_look[1] == 'claude-sonnet-5-6' and a_look[2] == 'medium' and any(x['type'] == 'image' for x in a_look[3]), 'тексты — Haiku, кадры — Sonnet')
probed = [b['post_url'] for p, b in WORK if p == '/live/probe']
check(probed and probed[0] == 'https://t.me/kanal_a/91', 'ролик из поста-источника — первым в очереди', probed)
check('https://t.me/kanal_b/7' not in probed, 'тот же ролик в другом канале (та же длина) второй раз не качаем', probed)

# ---------- выпуск
WORK.clear(); NOTES.clear()
check(lv.tick() == [], 'переключатель выключен — цикл ничего не делает')
db.x("UPDATE studio_directions SET fx_live_video = 'TRUE' WHERE id = 'news'")
db.x("INSERT INTO k_episodes (id, direction_id, status, updated_at) VALUES ('lv-busy', 'news', 'rendering', now())")
check(lv.tick() == [] and not WORK, 'идёт монтаж — подождём')
db.x("DELETE FROM k_episodes WHERE id = 'lv-busy'")
seed('lv-old', hours=20)
seed('lv-used', status='used')
done = lv.tick()
n1 = ins('lv-1')
live = {m for m, x in n1.items() if (x['spec'] or {}).get('live')}
check(done == [('lv-1', 'done', 3)] and live == {'1', '4', '8'}, 'поставлено три видео', (done, live))
check(n1['1']['kind'] == 'source_media' and n1['1']['path'].endswith('/inserts/ins_1_live.mp4') and n1['1']['status'] == 'ok' and n1['1']['spec']['badge'] == 'Источник: Канал А'
      and n1['1']['spec']['query'] == 'мост разбит полностью.', 'фото №1 → видео: файл, подпись источника, фраза на месте', n1['1'])
check(n1['1']['spec']['live']['ms'] == 15000, 'места до цитаты много — но не дольше 15 с', n1['1']['spec']['live'])
check(n1['1']['spec']['live']['was']['path'].endswith('ins_1.jpg') and n1['1']['spec']['live']['was']['spec']['badge'] == 'Источник: сайт', 'прежнее фото сохранено')
check(n1['1']['spec']['precheck_path'] != n1['1']['path'], '«Проверка вставок до записи» посмотрит новую вставку сама')
check('4' in live and n1['4']['spec']['live']['what'] == 'глава области говорит' and len(live) == 3, 'три видео на выпуск, кровь не поставлена', live)
check(n1['10']['kind'] == 'screenshot' and n1['10']['path'].endswith('ins_10_post.png') and n1['10']['spec']['live_dup']['why'] == 'тот же ролик уже стоит', 'тот же ролик второй раз → карточка поста', n1['10'])
check(n1['11']['kind'] == 'screenshot' and n1['11']['spec']['badge'] == 'Скриншот · Сайт', 'четвёртое видео → карточка поста', n1['11'])
check(sum(x['kind'] == 'source_media' and x['path'].endswith('.mp4') for x in n1.values()) == 3, 'всего видео в выпуске — ровно три')
check('8' in live and n1['7']['path'].endswith('ins_7.jpg'), 'ролик уже стоял в сюжете коротким куском — заменён он, а не поставлен второй раз', live)
check(n1['5']['spec'].get('live') is None and n1['3'] == before['3'], 'неуверенный выбор — остаётся карточка; графика не тронута')
res = db.q1("SELECT meta->'live_video' AS v FROM k_episodes WHERE id = 'lv-1'")['v']
whys = ' | '.join(x['why'] for x in res['skip'])
check(res['tries'] == 1 and len(res['placed']) == 3 and all(s in whys for s in ('жёсткие кадры', 'уверенность 0.40', 'в выпуске хватает', 'стоп-кадр', 'нет такого сюжета')), 'в отчёте выпуска — что поставлено и почему нет', whys)
check(WORK[-1][0] == '/live/clean' and WORK[-1][1]['episode_id'] == 'lv-1', 'скачанные ролики убраны')
check(len(NOTES) == 1 and '«Мосты»: 3\n' in NOTES[0] and 'разбитый пролёт моста (Канал А)' in NOTES[0] and 'лишних видео убрал: 2' in NOTES[0], 'одно сообщение в бот', NOTES)
med = {r['url']: r for r in db.q("SELECT * FROM studio_media")}
check(len(med) >= 5 and med['https://t.me/kanal_a/91']['used'][0]['ep'] == 'lv-1' and len(med['https://t.me/kanal_a/91']['used']) == 1 and med['https://t.me/kanal_a/91']['place'] == 'Заречное', 'паспорт ролика: что видно, где, в каком выпуске', list(med))
check(med['https://t.me/kanal_b/8']['graphic'] is True and med['https://t.me/kanal_b/8']['used'] == [] and med['https://t.me/kanal_b/10']['people'] == ['Иван Мостовой'], 'паспорт и у тех, кого не поставили')
n = len(WORK)
check(lv.tick() == [] and len(WORK) == n, 'второй раз в тот же сценарий не лезет; старый и записанный — мимо')

# ---------- другой выпуск: те же ролики уже показаны
db.x("UPDATE k_episodes SET status = 'superseded' WHERE id = 'lv-1'")
seed('lv-0')
lv.tick()
check(any(p['post'] == 'https://t.me/kanal_a/91' for p in db.q1("SELECT meta->'live_video' AS v FROM k_episodes WHERE id = 'lv-0'")['v']['placed']), 'сценарий не записали — его ролики свободны')
db.x("UPDATE k_episodes SET status = CASE id WHEN 'lv-1' THEN 'used' ELSE 'superseded' END WHERE id IN ('lv-0', 'lv-1')")
seed('lv-2')
WORK.clear()
lv.tick()
s2 = db.q1("SELECT meta->'live_video' AS v FROM k_episodes WHERE id = 'lv-2'")['v']
check('уже стоял в прошлом выпуске' in str(s2['skip']) and not any(p['post'] == 'https://t.me/kanal_a/91' for p in s2['placed']), 'показанное вчера второй раз не ставим', s2)

# ---------- проверка до записи забраковала → фото вернулось; ремонт вставок видео не трогает
CALLS = []
insfix._worker = lambda *a, **k: CALLS.append(a) or {'path': '/m/x.png'}
db.notify = lambda text, kind='info', ws=None: NOTES.append(text)
db.x("UPDATE k_inserts SET status = 'bad', note = 'Проверка до записи: чужой мост', spec = spec || '{\"precheck\": \"bad\"}' WHERE episode_id = 'lv-1' AND marker = '1'")
insfix.run_once()
check(not CALLS and ins('lv-1')['1']['status'] == 'bad', 'ремонт вставок забракованное видео не чинит скрином')
NOTES.clear()
out = lv.tick()
b = ins('lv-1')['1']
check(out == [('lv-1', 'back', ['1'])] and b['kind'] == 'source_media' and b['path'].endswith('ins_1.jpg') and b['status'] == 'ok' and b['spec']['badge'] == 'Источник: сайт'
      and 'live' not in b['spec'] and 'чужой мост' in b['spec']['live_back']['why'] and 'вернул прежние фото' in NOTES[0], 'забраковано — прежнее фото вернулось само', b)
check(sorted(lv.restore('lv-1')) == ['10', '11', '4', '8'] and {m: x['path'] for m, x in ins('lv-1').items()} == {m: x['path'] for m, x in before.items()}, 'отмена: все прежние вставки на месте')

# ---------- место успели тронуть, кусок не вырезался
seed('lv-3')
db.x("DELETE FROM studio_media")
MODE['cut_fail'] = {'ins_4_live'}
real_put = lv.put_insert


def late(eid, p, v, cut):
    if p['marker'] == '1':
        db.x("UPDATE k_inserts SET path = '/m/lv-3/ins_1_fix.png' WHERE episode_id = 'lv-3' AND marker = '1'")   # ремонт вставок успел раньше
    return real_put(eid, p, v, cut)


p1 = {'marker': '1', 'what': '', 'conf': 1}
old_q1 = db.q1
db.q1 = lambda sql, params=None: (dict(old_q1(sql, params), path='/m/lv-3/ins_1.jpg') if sql.startswith('SELECT kind, path') else old_q1(sql, params))
check(late('lv-3', p1, {'post': 'x', 'name': 'y'}, {'ms': 1, 'a': 0, 'b': 1, 'path': '/z.mp4'}) is False and ins('lv-3')['1']['path'].endswith('ins_1_fix.png'), 'вставку успели переделать — не перетираем')
db.q1 = old_q1
r3 = lv.run('lv-3')
check(r3['state'] == 'done' and '4' not in {p['marker'] for p in r3['placed']} and 'ffmpeg упал' in str(r3['skip']) and len(r3['placed']) == 2 and [x['marker'] for x in r3['extra']] == ['10'],
      'один кусок не вырезался — остальные стоят, прежнее видео осталось третьим', r3)
MODE['cut_fail'] = set()

# ---------- n8n выключен: вставки как были, две попытки и одно сообщение
seed('lv-4')
b4 = ins('lv-4')
MODE['ask'] = 'ключа Claude в Студии нет: «Процессы» → «Перенести входы из n8n»'
NOTES.clear()
lv.tick(); lv.tick(); lv.tick()
v4 = db.q1("SELECT meta->'live_video' AS v FROM k_episodes WHERE id = 'lv-4'")['v']
check(ins('lv-4') == b4 and v4['state'] == 'error' and v4['tries'] == 2 and len(NOTES) == 1 and 'остались как были' in NOTES[0], 'n8n не ответил — выпуск цел, две попытки, одно сообщение', (v4, NOTES))
MODE['ask'] = ''

# ---------- мелочи
check(lv._json('Вот ответ: {"a": 1}\n```json\n{"picks": [{"story": 1}]}\n```') == {'picks': [{'story': 1}]}, 'последний целый JSON из ответа')
check(lv.same_clip(['0f0f0f0f0f0f0f0f', 'ffff0000ffff0000'], ['0f0f0f0f0f0f0f0e', '1234123412341234', 'ffff0000ffff0001']) and not lv.same_clip(['0f0f0f0f0f0f0f0f'], ['f0f0f0f0f0f0f0f0']) and not lv.same_clip([], ['00']),
      'тот же ролик в другом сжатии узнаётся по отпечаткам')
byid = {'a': {'dur': 13, 'name': 'x', 'rank': 1}, 'b': {'dur': 13, 'name': 'y', 'rank': 3}, 'c': {'dur': 22, 'name': 'z', 'rank': 1}, 'd': {'dur': 22, 'name': 'w', 'rank': 3}, 'e': {'dur': 5, 'name': 'x', 'rank': 1}, 'f': {'dur': 5, 'name': 'x', 'rank': 1}}
check(lv.thin_out(['a', 'b', 'c', 'd', 'e', 'f'], byid, 9) == ['a', 'd', 'e', 'f'], 'один ролик в пяти каналах — один раз, у источника повыше; альбом одного канала — целиком', lv.thin_out(['a', 'b', 'c', 'd', 'e', 'f'], byid, 9))
check('error' in lv.run_bg('нет-такого'), 'репетиция несуществующего сценария — понятный ответ')
db.close()
print('\nИТОГ:', 'всё в порядке' if not fails else f'ошибок {fails}')
sys.exit(1 if fails else 0)
