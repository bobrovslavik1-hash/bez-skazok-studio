"""Чужие каналы (11.12, «Аналитик» шаг 8): ссылка → канал, добавление и повтор, поиск по названию, снимки по дням через шлюз К13
(подменён), выброс 3× среди ровесников того же возраста, «зрелое» сравнение, шортсы отдельно, запасной ход RSS, квота и потолок,
обложка в Gemini (подменён), без ключа — ждёт, месячный блок и ключи автоотчёта, миграция переключателя. В сеть ничего не уходит.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/competitors_check.py"""
import datetime as dt, os, sys, types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from app import competitors as cp, feeds, video_review, analyst, monthpack  # noqa: E402

fails = 0


def check(cond, msg):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg)
    fails += 0 if cond else 1


cp.ensure()
for t in ('studio_comp_snaps', 'studio_comp_videos', 'studio_competitors'):
    db.x(f'DELETE FROM {t}')
db.x("DELETE FROM studio_settings WHERE key LIKE 'competitors:%%'")
db.x("DELETE FROM studio_costs WHERE node LIKE 'comp_%%'")
for did, name in (('news', 'Без сказок'), ('avtomatizaciya-i-uroki', 'Автоматизация')):
    if not db.q1('SELECT 1 FROM studio_directions WHERE id = %s', (did,)):
        db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES ('main', %s, %s)", (did, name))

# 0. миграция
db.x("UPDATE studio_directions SET fx_competitors = 'FALSE'") if db.q1("SELECT 1 FROM information_schema.columns WHERE column_name = 'fx_competitors'") else None
db.x("DELETE FROM studio_settings WHERE key = 'mig:competitors_1112'")
with db.pool.connection() as c:
    c.execute(db.MIGRATIONS)
on = {r['id']: r['fx_competitors'] for r in db.q('SELECT id, fx_competitors FROM studio_directions')}
check(on.get('news') == 'TRUE' and on.get('avtomatizaciya-i-uroki') == 'FALSE', 'миграция: вкл. только у новостей')
db.x("UPDATE studio_directions SET fx_competitors = 'FALSE' WHERE id = 'news'")
with db.pool.connection() as c:
    c.execute(db.MIGRATIONS)
check(db.q1("SELECT fx_competitors FROM studio_directions WHERE id = 'news'")['fx_competitors'] == 'FALSE', 'второй раз выключенное не включает')
db.x("UPDATE studio_directions SET fx_competitors = 'TRUE' WHERE id = 'news'")
check(cp.flag_on('news') and not cp.flag_on('avtomatizaciya-i-uroki'), 'flag_on')

# 1. ссылки
CID = 'UC' + 'a' * 22
check(cp.parse_link('https://www.youtube.com/@nakimaxim/videos') == {'handle': '@nakimaxim'}, 'ссылка @имя')
check(cp.parse_link(f'youtube.com/channel/{CID}') == {'channel_id': CID}, 'ссылка /channel/UC…')
check(cp.parse_link(CID) == {'channel_id': CID}, 'просто UC…')
check(cp.parse_link('@Portnikov') == {'handle': '@Portnikov'}, 'просто @имя')
check(cp.parse_link('Майкл Наки') == {'query': 'Майкл Наки'}, 'название — поиск')
check(cp.parse_link('https://www.youtube.com/%40%D0%BD%D0%B0%D0%BA%D0%B8') == {'handle': '@наки'}, 'кириллический @имя из адресной строки')
for bad, why in (('https://youtu.be/abc', 'видео'), ('https://www.youtube.com/watch?v=abc', 'видео'), ('https://t.me/x', 'не YouTube'), ('', 'пусто')):
    try:
        cp.parse_link(bad)
        check(False, f'«{bad}» должна не пройти')
    except ValueError as e:
        check(True, f'«{bad or "пусто"}» — понятная ошибка: {e}')

# 2. подмена шлюза К13 и времени
NOW = [dt.datetime(2026, 12, 1, 6, 0, tzinfo=dt.timezone.utc)]
cp._now = lambda: NOW[0]
CHANS = {}     # cid -> {title, handle, subs, videos: [{id, pub, views(age_h)->int, kind}]}
CALLS = []
GW = {'down': False}


def fake_yt(calls, ws=config.WORKSPACE):
    if GW['down']:
        raise cp.CompError('n8n К13 «YouTube для Студии» выключен или не создан')
    CALLS.extend(calls)
    cp._quota_add(len(calls), ws)
    out = {}
    for c in calls:
        q = c['q']
        if c['ep'] == 'channels':
            ids = q['id'].split(',') if q.get('id') else [k for k, v in CHANS.items() if v['handle'].lower() == q.get('forHandle', '').lower()]
            out[c['id']] = {'items': [{'id': i, 'snippet': {'title': CHANS[i]['title'], 'customUrl': CHANS[i]['handle'], 'thumbnails': {'default': {'url': 'https://yt3/x'}}},
                                       'statistics': {'subscriberCount': str(CHANS[i]['subs']), 'videoCount': '500'},
                                       'contentDetails': {'relatedPlaylists': {'uploads': 'UU' + i[2:]}}} for i in ids if i in CHANS]}
        elif c['ep'] == 'playlistItems':
            cid = 'UC' + q['playlistId'][2:]
            vs = sorted([v for v in CHANS[cid]['videos'] if v['pub'] <= NOW[0]], key=lambda v: v['pub'], reverse=True)
            start = int(q.get('pageToken') or 0)
            page = vs[start:start + 50]
            b = {'items': [{'contentDetails': {'videoId': v['id'], 'videoPublishedAt': v['pub'].isoformat()}} for v in page]}
            if start + 50 < len(vs):
                b['nextPageToken'] = str(start + 50)
            out[c['id']] = b
        elif c['ep'] == 'videos':
            items = []
            for vid in q['id'].split(','):
                v = next(x for ch in CHANS.values() for x in ch['videos'] if x['id'] == vid)
                age = (NOW[0] - v['pub']).total_seconds() / 3600
                items.append({'id': vid, 'snippet': {'title': 'Ролик ' + vid, 'description': 'описание', 'publishedAt': v['pub'].isoformat().replace('+00:00', 'Z'),
                                                     'channelId': v['cid'], 'thumbnails': {'high': {'url': f'https://i.ytimg.com/vi/{vid}/hq.jpg'}},
                                                     'liveBroadcastContent': 'none'},
                              'statistics': {'viewCount': str(v['views'](age)), 'likeCount': '10', 'commentCount': '3'},
                              'contentDetails': {'duration': 'PT45S' if v['kind'] == 'short' else 'PT24M10S'}})
            out[c['id']] = {'items': items}
    return out


REAL_YT = cp.yt
cp.yt = fake_yt


def mkchan(cid, title, handle, subs):
    CHANS[cid] = {'title': title, 'handle': handle, 'subs': subs, 'videos': []}


def mkvid(cid, vid, pub, views, kind='long'):
    CHANS[cid]['videos'].append({'id': vid, 'cid': cid, 'pub': pub, 'views': views, 'kind': kind})


A = 'UC' + 'A' * 22
mkchan(A, 'Майкл Наки', '@nakimaxim', 1_500_000)
base = dt.datetime(2026, 11, 1, 12, 0, tzinfo=dt.timezone.utc)
grow = lambda k: (lambda age: int(k * 1000 * min(1.0, age / 72) if age < 72 else k * 1000 * (1 + (age - 72) / 2000)))   # набирают за 3 дня, потом медленно
for i in range(40):   # по ролику в день с 1.11 по 10.12: обычные ~1000 к 3-му дню
    mkvid(A, f'a{i:02d}', base + dt.timedelta(days=i), grow(1.0 + (i % 5) * 0.05))
for i in range(6):
    mkvid(A, f's{i}', base + dt.timedelta(days=i * 5, hours=3), grow(0.3), 'short')

# 3. добавление (первый снимок в потоке — ждём его)
th = []
_T = cp.threading.Thread
cp.threading = types.SimpleNamespace(Thread=lambda **kw: th.append(_T(**kw)) or th[-1], Lock=cp.threading.Lock)
r = cp.add('https://www.youtube.com/@nakimaxim', 'news', 'война и Украина', 3, '', 'test')
check(r['channel_id'] == A and r['title'] == 'Майкл Наки' and r['subs'] == 1_500_000 and r['weight'] == 3, 'добавлен по @имени через К13: имя, подписчики, вес')
for t in th:
    t.join()
n1 = db.q1('SELECT count(*)::int AS n FROM studio_comp_videos')['n']
check(n1 == 36, f'первый снимок сразу после добавления: ролики до 1.12 (36), есть {n1}')
check(db.q1('SELECT booted FROM studio_competitors WHERE channel_id = %s', (A,))['booted'], 'база набрана (booted)')
try:
    cp.add(A, 'news', actor='test')
    check(False, 'повтор должен не пройти')
except ValueError as e:
    check('уже есть' in str(e), 'повтор — «уже есть»')
feeds.youtube_search_channel = lambda q: [{'id': A, 'title': 'Майкл Наки', 'handle': '@nakimaxim', 'subs': '1,5 млн'}]
ch = cp.add('Наки', 'news', actor='test')
check(ch.get('choose') and ch['choose'][0]['id'] == A, 'название — варианты на выбор')
check(cp.quota_today() >= 3, f'квота считается: {cp.quota_today()}')
kinds = {r['kind'] for r in db.q('SELECT DISTINCT kind FROM studio_comp_videos')}
check(kinds == {'long', 'short'}, 'шортсы отделены по длине')

# 4. снимки по дням: 10 дней, один ролик 5.12 «выстрелил» — к 24 ч в 4 раза больше
mkvid(A, 'boom', dt.datetime(2026, 12, 5, 9, 0, tzinfo=dt.timezone.utc), lambda age: int(4000 * min(1.0, age / 24) + age * 5))
for d in range(1, 11):
    NOW[0] = dt.datetime(2026, 12, 1, 6, 0, tzinfo=dt.timezone.utc) + dt.timedelta(days=d)
    res = cp.collect()
snaps = db.q1("SELECT count(*)::int AS n FROM studio_comp_snaps WHERE video_id = 'a35'")['n']
check(snaps >= 5, f'снимки по дням у ролика: {snaps}')
b = db.q1("SELECT * FROM studio_comp_videos WHERE video_id = 'boom'")
check(b['outlier'] and b['ratio_mode'] == 'age' and b['ratio'] >= 3, f"выброс 3× среди ровесников того же возраста: ×{b['ratio']} ({b['ratio_mode']}, {b['peers_n']} ровесников)")
norm = db.q("SELECT video_id FROM studio_comp_videos WHERE outlier AND video_id <> 'boom'")
check(not norm, 'обычные ролики — не выбросы: ' + ', '.join(x['video_id'] for x in norm))
sh = db.q1("SELECT ratio, outlier FROM studio_comp_videos WHERE video_id = 's5'")
check(not sh['outlier'], 'шортсы меряются только с шортсами')
check(res.get('mode') == 'api' and res.get('channels') == 1, 'снимок через К13')

# 5. views_at и «зрелое» сравнение
check(cp.views_at([(24, 100), (48, 200)], 36) == 150, 'между снимками — линейно')
check(cp.views_at([(500, 9000)], 24) is None, 'первый снимок поздний — ранний возраст не придумываем')
check(cp.views_at([(20, 800)], 10) == 400, 'первый снимок моложе 36 ч — от нуля')
peers = [{'video_id': f'p{i}', 'kind': 'long', 'age_h': 400, 'views': 1000 + i * 10, 'pts': [(400, 1000 + i * 10)]} for i in range(6)]
s = cp.score({'video_id': 'x', 'kind': 'long', 'age_h': 300, 'views': 5000, 'pts': [(300, 5000)]}, peers, cp.cfg())
check(s.get('mode') == 'mature' and s['ratio'] > 4, f'истории мало — «зрелое» сравнение: {s}')
s = cp.score({'video_id': 'x', 'kind': 'long', 'age_h': 30, 'views': 5000, 'pts': [(30, 5000)]}, peers, cp.cfg())
check(s == {}, 'молодой ролик без ровесников — не судим')

# 6. запасной ход RSS
GW['down'] = True
ent = [{'yt_videoid': 'rss1', 'title': 'RSS ролик', 'published': '2026-12-10T10:00:00+00:00', 'link': 'https://www.youtube.com/watch?v=rss1',
        'media_statistics': {'views': '777'}}]
feeds.load = lambda t, k: types.SimpleNamespace(entries=ent, feed={'title': 'Майкл Наки'})
NOW[0] += dt.timedelta(days=1)
res = cp.collect()
check(res.get('mode') == 'rss' and db.q1("SELECT views FROM studio_comp_videos WHERE video_id = 'rss1'")['views'] == 777, 'К13 выключен — снимок по RSS')
check(not (db.get_setting('competitors:gateway') or {}).get('ok'), 'причина К13 видна в состоянии')
GW['down'] = False

# 7. потолок квоты
db.set_setting('competitors:cfg', {'quota_day': cp.quota_today() + 1})
try:
    REAL_YT([{'id': 'a', 'ep': 'videos', 'q': {}}, {'id': 'b', 'ep': 'videos', 'q': {}}])
    check(False, 'потолок квоты должен остановить')
except cp.CompError as e:
    check('потолок' in str(e), 'дневной потолок квоты — стоп до сети')
db.x("DELETE FROM studio_settings WHERE key = 'competitors:cfg'")

# 8. Gemini: без ключа — ждёт; с ключом (подменён) — обложка разобрана, расход записан
video_review.has_key = lambda ws=config.WORKSPACE: False
check(cp.analyze().get('skipped', '').startswith('ждёт ключ'), 'без ключа Gemini обложки ждут')
video_review.has_key = lambda ws=config.WORKSPACE: True
video_review.gemini = lambda model, system, parts, schema, c, res='', ws='': ({'face': True, 'face_who': 'Путин', 'emotion': 'тревога', 'text': 'ЭТО КОНЕЦ?',
                                                                          'number': False, 'colors': ['красный', 'чёрный'], 'hook': 'лицо + вопрос'}, 1300, 120)


class R:
    status_code, content, headers = 200, b'\xff\xd8jpeg', {'content-type': 'image/jpeg'}

    def raise_for_status(self):
        pass


cp.httpx = types.SimpleNamespace(get=lambda *a, **k: R(), HTTPError=Exception, post=None)
NOW[0] += dt.timedelta(days=3)
out = cp.analyze()
b = db.q1("SELECT cover, deep, deep_error FROM studio_comp_videos WHERE video_id = 'boom'")
check(out['covers'] >= 1 and b['cover']['emotion'] == 'тревога', f'обложка выброса разобрана: {out}')
check(out['deep'] >= 1 and b['deep'] is not None, 'ролик-выброс разобран «по смыслу» по ссылке')
check(db.q1("SELECT count(*)::int AS n FROM studio_costs WHERE node IN ('comp_cover', 'comp_video')")['n'] >= 2, 'расход Gemini записан')
check(video_review.spent_month() > 0, 'лимит Gemini общий с «Разбором видео»')

# 9. экран, месяц, ключи автоотчёта
pg = cp.page('news')
check(pg['channels'][0]['videos_30d'] > 0 and any(o['video_id'] == 'boom' for o in pg['outliers']), 'экран: каналы и выбросы')
m = cp.month('news', dt.date(2026, 12, 1), dt.date(2026, 12, 31))
check(m['outliers'] and m['outliers'][0]['video_id'] == 'boom' and m['cover_features']['face'] == 1.0, 'месячный блок: выбросы и признаки обложек')
K = analyst.keyed({'competitors': m, 'episodes': [], 'completeness': {}})
check('comp.out1.x' in K and 'comp.ch1.outliers' in K and 'comp.covers.face' in K, 'ключи автоотчёта comp.*')
try:
    p = monthpack.build('news', '2026-12')
    check('competitors' in p and (p['competitors'] or {}).get('outliers') is not None, 'месячный пакет: блок «competitors»')
except Exception as e:   # noqa
    check(False, f'monthpack.build упал: {e}')
cv = cp.channel_videos(pg['channels'][0]['id'])
check(len(cv['videos']) > 10, 'ролики канала')

# 10. правка, выключение, удаление
cid = pg['channels'][0]['id']
r = cp.update(cid, {'enabled': False, 'weight': 9, 'niche': 'геополитика'})
check(r['enabled'] is False and r['weight'] == 3 and r['niche'] == 'геополитика', 'правка: выключен, вес ≤ 3, ниша')
NOW[0] += dt.timedelta(days=1)
check(cp.collect().get('channels') == 0, 'выключенный канал не снимается')
cp.remove(cid)
check(not db.q1('SELECT 1 FROM studio_comp_videos') and not db.q1('SELECT 1 FROM studio_competitors'), 'удаление убирает канал и его снимки')

print('\nВСЁ ОК' if not fails else f'\nОШИБОК: {fails}')
sys.exit(1 if fails else 0)
