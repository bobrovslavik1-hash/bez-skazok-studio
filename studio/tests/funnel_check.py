"""Воронка (11.12, «Аналитик» шаг 7, часть Б): короткие ссылки /go/ (запись без IP, превью ботов не считаются, UTM только для сайта,
выключенный переключатель — перенаправляет, но не считает), метки /start, заявка после «Старт» с сообщением владельцу, повторы,
вступление по пригласительной ссылке, бот с вебхуком не читается, ручные заявка/продажа, воронка за период, месячный пакет,
открытый адрес /go/ через FastAPI. Telegram подменён — в сеть ничего не уходит.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/funnel_check.py"""
import datetime as dt, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
config.SECRET = config.SECRET or 'test-secret'
config.PUBLIC_URL = 'https://studio.example'
db.init()
from app import funnel as fn, monthpack, telegram, vault  # noqa: E402

fails = 0


def check(cond, msg):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg)
    fails += 0 if cond else 1


D = 'avtomatizaciya-i-uroki'
fn.ensure()
for did, name in (('news', 'Без сказок'), (D, 'Автоматизация')):
    if not db.q1('SELECT 1 FROM studio_directions WHERE id = %s', (did,)):
        db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES ('main', %s, %s)", (did, name))
db.x("UPDATE studio_directions SET fx_tg_stats = 'TRUE'")
for t in ('studio_go_hits', 'studio_go_links', 'studio_funnel', 'studio_tg_invites'):
    db.x(f'DELETE FROM {t}')
db.x("DELETE FROM studio_outbox WHERE kind = 'lead'")
db.x("DELETE FROM studio_settings WHERE key IN ('funnel:bots', 'funnel:cfg')")
db.x("DELETE FROM k_episodes WHERE id LIKE 'fntest-%'")

# 1. короткие ссылки
r = fn.create_link('YT-urok14-opisanie', 'https://t.me/noda_bot?start=yt_urok14', D, label='урок 14, описание')
check(r['code'] == 'yt-urok14-opisanie' and r['platform'] == 'youtube' and r['short'] == 'https://studio.example/go/yt-urok14-opisanie',
      'ссылка: код в нижнем регистре, площадка по началу кода, короткий адрес')
for bad, word in ((('a', 'https://x.y'), 'Код'), (('th-x', 'javascript:alert(1)'), 'https'), (('yt-urok14-opisanie', 'https://x.y'), 'уже есть')):
    try:
        fn.create_link(*bad, D)
        check(False, 'плохая ссылка: ' + word)
    except ValueError as e:
        check(word in str(e), f'плохая ссылка — понятно: «{str(e)[:50]}»')
fn.create_link('site-kurs', 'https://example.com/kurs?x=1', D, utm=True)
UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Safari/604.1'
check(fn.go('yt-urok14-opisanie', UA, '1.2.3.4', 'https://www.youtube.com/watch?v=x') == 'https://t.me/noda_bot?start=yt_urok14', 'переход → куда вести')
fn.go('yt-urok14-opisanie', UA, '1.2.3.4', '')              # тот же человек в тот же день
fn.go('yt-urok14-opisanie', UA, '5.6.7.8', '')              # другой
fn.go('yt-urok14-opisanie', 'TelegramBot (like TwitterBot)', '9.9.9.9', '')   # превью ссылки — не переход
u = fn.go('site-kurs', UA, '1.1.1.1', '')
check('utm_source=site' in u and 'utm_campaign=site-kurs' in u and 'x=1' in u, f'UTM для сайта: {u}')
check(fn.with_utm('https://t.me/x', 'youtube', 'c') == 'https://t.me/x', 'UTM не добавляется к t.me и соцсетям')
L = {x['code']: x for x in fn.links(D)}
check(L['yt-urok14-opisanie']['clicks'] == 2 and L['yt-urok14-opisanie']['hits'] == 3, f'уникальные переходы 2, всего 3, бот не считается: {L["yt-urok14-opisanie"]}')
hits = db.q("SELECT * FROM studio_go_hits WHERE code = 'yt-urok14-opisanie'")
check(all('1.2.3.4' not in (h['visitor'] + h['ref']) and len(h['visitor']) == 16 for h in hits) and any(h['ref'] == 'www.youtube.com' for h in hits),
      'IP не хранится (только хэш), откуда — только сайт')
check(fn.go('net-takoy', UA, '', '') is None and fn.go('../../etc', UA, '', '') is None, 'нет такой ссылки — None')
db.x("UPDATE studio_directions SET fx_tg_stats = 'FALSE' WHERE id = %s", (D,))
n0 = db.q1('SELECT count(*) AS n FROM studio_go_hits')['n']
check(fn.go('yt-urok14-opisanie', UA, '7.7.7.7', '') and db.q1('SELECT count(*) AS n FROM studio_go_hits')['n'] == n0,
      'переключатель выключен — ссылка ведёт, но не считает')
db.x("UPDATE studio_directions SET fx_tg_stats = 'TRUE' WHERE id = %s", (D,))
fn.archive_link('site-kurs')
check('site-kurs' not in {x['code'] for x in fn.links(D)} and fn.go('site-kurs', UA, '', ''), 'убрана из списка — продолжает вести')

# 2. метки /start
check(fn.parse_start('/start yt_urok14') == {'payload': 'yt_urok14', 'platform': 'youtube', 'campaign': 'urok14'}, 'метка yt_urok14')
check(fn.parse_start('/start th-post-0312')['platform'] == 'threads' and fn.parse_start('/start th-post-0312')['campaign'] == 'post-0312', 'метка th-post-0312')
check(fn.parse_start('/start')['platform'] == 'other' and fn.parse_start('/start abc')['campaign'] == 'abc', 'без метки / непонятная метка')
check(fn.parse_start('привет') is None and fn.parse_start('/start <script>') is None, 'не /start — None')

# 3. бот: «Старт» → заявка → сообщение владельцу
sent = []
telegram._call = lambda tok, method, data=None, files=None, timeout=30: (sent.append((method, data)) or
                                                                        {'getWebhookInfo': {'url': ''}, 'getUpdates': UPD, 'sendMessage': {'message_id': 1},
                                                                         'createChatInviteLink': {'invite_link': 'https://t.me/+th1', 'name': 'Threads'}}[method])
db.set_setting('key:telegram@' + D, {'enc': vault.seal('111:tok'), 'chat': {'id': -1001234, 'username': 'karkas_systems'}, 'bot': {'username': 'noda_bot'}})
USER = {'id': 42, 'first_name': 'Иван', 'username': 'ivan'}
pm = lambda text, uid=42: {'message': {'chat': {'id': uid, 'type': 'private'}, 'from': {**USER, 'id': uid}, 'text': text}}
UPD = [dict(update_id=10, **pm('/start yt_urok14')), dict(update_id=11, **pm('/start yt_urok14')), dict(update_id=12, **pm('Хочу автоматизировать заявки с сайта')),
       dict(update_id=13, **pm('и ещё вопрос')),
       {'update_id': 14, 'chat_member': {'chat': {'id': -1001234}, 'from': {'id': 77}, 'old_chat_member': {'status': 'left'},
                                         'new_chat_member': {'status': 'member'}, 'invite_link': {'invite_link': 'https://t.me/+th1', 'name': 'Threads'}}},
       {'update_id': 15, 'message': {'chat': {'id': -100999, 'type': 'channel'}, 'text': 'пост'}}]
check(fn.create_invite(D, 'threads')['link'] == 'https://t.me/+th1', 'приглашение для Threads создано ботом')
check(fn.create_invite(D, 'threads').get('again'), 'второй раз — та же ссылка, новая не создаётся')
res = fn.poll_once()
check(res.get('111') == 4, f'обработано: старт, заявка, вступление, ещё старт-повтор отброшен ({res})')
ev = {r['kind']: r for r in db.q('SELECT * FROM studio_funnel WHERE direction_id = %s', (D,))}
check(ev['start']['platform'] == 'youtube' and ev['start']['campaign'] == 'urok14' and ev['start']['contact'] == '@ivan', 'старт с меткой и контактом')
check(db.q1("SELECT count(*) AS n FROM studio_funnel WHERE kind = 'start'")['n'] == 1, 'повторный «Старт» за сутки — не новый')
check(ev['lead']['platform'] == 'youtube' and 'заявки с сайта' in ev['lead']['text'], 'первое сообщение после старта — заявка с площадкой')
check(db.q1("SELECT count(*) AS n FROM studio_funnel WHERE kind = 'lead'")['n'] == 1, 'дальше переписка — не новая заявка')
ob = db.q("SELECT text FROM studio_outbox WHERE kind = 'lead'")
check(len(ob) == 1 and 'Заявка' in ob[0]['text'] and '@ivan' in ob[0]['text'] and 'YouTube' in ob[0]['text'], 'владельцу — одно сообщение о заявке')
check(ev['join']['platform'] == 'threads', 'вступил по ссылке Threads')
check(not any(m == 'sendMessage' for m, _ in sent), 'приветствие не задано — бот молчит')
check((db.get_setting('funnel:bots') or {})['111']['offset'] == 16, 'смещение getUpdates запомнено')
fn.set_welcome(D, 'Привет! Напиши, что хочешь автоматизировать.')
UPD = [dict(update_id=16, **pm('/start th_post1', uid=43))]
fn.poll_once()
check(any(m == 'sendMessage' and d['chat_id'] == 43 for m, d in sent), 'приветствие задано — бот отвечает на «Старт»')
# бот с вебхуком (держит n8n) — не читаем
telegram._call = lambda tok, method, data=None, files=None, timeout=30: (sent.append((method, data)) or {'getWebhookInfo': {'url': 'https://n8n/hook'}}[method])
sent.clear()
db.set_setting('funnel:bots', {})
fn.poll_once()
st = db.get_setting('funnel:bots')['111']
check(not any(m == 'getUpdates' for m, _ in sent) and 'n8n' in st['text'], 'вебхук у бота — getUpdates не трогаем, причина видна')

# 4. ручные отметки и воронка
fn.mark(D, 'sale', campaign='yt-urok14', amount='150', note='настройка бота')
i = fn.mark(D, 'lead', platform='facebook', note='написал в личку')['id']
fn.mark(D, 'lead', platform='facebook', note='ошибка')
fn.unmark(fn.recent(D)[0]['id'])
try:
    fn.unmark(ev['lead']['id'])
    check(False, 'заявку бота убрать кнопкой нельзя')
except LookupError:
    check(True, 'заявку бота убрать кнопкой нельзя')
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, created_at) VALUES ('fntest-1', %s, 'rec', 'published', now())", (D,))
db.x("INSERT INTO studio_stats (workspace_id, episode_id, platform, views) VALUES ('main', 'fntest-1', 'youtube', 2000) "
     "ON CONFLICT (workspace_id, episode_id, platform) DO UPDATE SET views = 2000")
t = dt.datetime.now(fn.TZ).date()
rep = fn.report(D, t - dt.timedelta(days=30), t)
y = rep['platforms']['youtube']
check(y['views'] == 2000 and y['clicks'] == 2 and y['starts'] == 1 and y['leads'] == 1 and y['sales'] == 1 and y['amount'] == 150.0,
      f'воронка YouTube: просмотры → переходы → старт → заявка → продажа: {y}')
check(y['leads_per_1000_views'] == 0.5 and y['click_rate_pct'] == 0.1, 'заявок на 1000 просмотров, переходов на 100')
check(rep['platforms']['facebook']['leads'] == 1 and rep['platforms']['threads']['joins'] == 1 and rep['total']['leads'] == 2, 'ручная заявка, вступление, итог')
check(any(c.get('code') == 'yt-urok14-opisanie' and c['clicks'] == 2 for c in rep['campaigns']) and any(c['label'] == 'urok14' and c['leads'] == 1 for c in rep['campaigns']),
      'по меткам и ссылкам')
pk = monthpack.build(D, t.strftime('%Y-%m'))
check((pk.get('funnel') or {}).get('total', {}).get('leads') == 2 and 'funnel' in monthpack.brief(pk), 'месячный пакет: воронка')
from app import analyst  # noqa: E402
K = analyst.keyed(pk)
check(K.get('funnel.youtube.leads', {}).get('v') == 1 and 'funnel.all.leads_per_1000_views' in K, 'ключи автоотчёта funnel.*')
check(fn.page(D)['links'] and fn.page(D)['bot'] == 'noda_bot', 'страница воронки')

# 5. открытый адрес /go/ через приложение (без входа)
try:
    from fastapi.testclient import TestClient
    from app import main
    app = main.app.inner if hasattr(main.app, 'inner') else main.app
    c = TestClient(app)
    r = c.get('/go/yt-urok14-opisanie', headers={'user-agent': UA, 'x-forwarded-for': '8.8.8.8'}, follow_redirects=False)
    check(r.status_code == 302 and r.headers['location'] == 'https://t.me/noda_bot?start=yt_urok14', '/go/ без входа → 302')
    check(c.get('/go/net-takoy', follow_redirects=False).status_code == 404, '/go/ неизвестный код → 404')
    check(c.get('/api/funnel?direction=' + D).status_code in (401, 403), '/api/funnel — только со входом')
except ImportError as e:
    print('пропуск проверки через приложение:', e)

db.x("DELETE FROM k_episodes WHERE id LIKE 'fntest-%'")
db.x("DELETE FROM studio_settings WHERE key IN ('key:telegram@" + D + "', 'funnel:bots', 'funnel:cfg')")
print('\nИТОГ:', 'всё хорошо' if not fails else f'ошибок {fails}')
db.close()
sys.exit(1 if fails else 0)
