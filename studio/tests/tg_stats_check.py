"""Telegram-канал подробно (11.12, «Аналитик» шаг 7, часть А): разбор графиков Telegram на образцах, сбор канала фальшивым клиентом
Telethon (посты выпусков, шортсы, дни, статистика канала, первые сутки поста, приглашения), запись в базу, месяц, пакет, причины
«нет входа / нет флага», миграция переключателя. В сеть ничего не уходит.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/tg_stats_check.py"""
import asyncio, datetime as dt, json, os, sys
from types import SimpleNamespace as NS

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
config.SECRET = config.SECRET or 'test-secret'
db.init()
from app import funnel, monthpack, stats, tgdeep as tg, vault  # noqa: E402
from psycopg.types.json import Jsonb  # noqa: E402
from telethon import functions, types  # noqa: E402

fails = 0


def check(cond, msg):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg)
    fails += 0 if cond else 1


tg.ensure()
funnel.ensure()
P = 'tgtest-'
D = 'avtomatizaciya-i-uroki'
for did, name in (('news', 'Без сказок'), (D, 'Автоматизация')):
    if not db.q1('SELECT 1 FROM studio_directions WHERE id = %s', (did,)):
        db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES ('main', %s, %s)", (did, name))
db.x('DELETE FROM studio_tg_daily')
db.x('DELETE FROM studio_tg_invites')
db.x('DELETE FROM k_episodes WHERE id LIKE %s', (P + '%',))
db.x("DELETE FROM studio_stats WHERE episode_id LIKE %s", (P + '%',))
db.x("DELETE FROM studio_stats_daily WHERE episode_id LIKE %s", (P + '%',))
db.x("DELETE FROM studio_settings WHERE key IN ('key:tgsession', 'key:tgsession_pending', 'tgdeep:status', 'tgdeep:collected_at')")

# 0. миграция: один переключатель, вкл. у новостей и «Автоматизации», второй раз не включает выключенное
db.x("UPDATE studio_directions SET fx_tg_stats = 'FALSE'")
db.x("DELETE FROM studio_settings WHERE key = 'mig:tg_stats_1112'")
with db.pool.connection() as c:
    c.execute(db.MIGRATIONS)
on = {r['id']: r['fx_tg_stats'] for r in db.q('SELECT id, fx_tg_stats FROM studio_directions')}
check(on.get('news') == 'TRUE' and on.get(D) == 'TRUE', 'миграция: вкл. у новостей и «Автоматизации»')
db.x("UPDATE studio_directions SET fx_tg_stats = 'FALSE' WHERE id = %s", (D,))
with db.pool.connection() as c:
    c.execute(db.MIGRATIONS)
check(db.q1('SELECT fx_tg_stats FROM studio_directions WHERE id = %s', (D,))['fx_tg_stats'] == 'FALSE', 'второй раз выключенное не включает')
db.x("UPDATE studio_directions SET fx_tg_stats = 'TRUE'")
check(tg.flag_on(D) and not tg.flag_on('nope'), 'flag_on')

# 1. графики Telegram (образец формата stats.getBroadcastStats)
day = lambda s: int(dt.datetime(2026, 12, s, tzinfo=dt.timezone.utc).timestamp() * 1000)
G_FOL = json.dumps({'columns': [['x', day(9), day(10), day(11)], ['y0', 5, 7, 2], ['y1', 1, 0, 3]], 'names': {'y0': 'Joined', 'y1': 'Left'}})
G_GROW = json.dumps({'columns': [['x', day(9), day(10), day(11)], ['y0', 510, 517, 516]], 'names': {'y0': 'Total followers'}})
G_INT = json.dumps({'columns': [['x', day(10), day(11)], ['y0', 900, 1200], ['y1', 12, 30]], 'names': {'y0': 'Views', 'y1': 'Shares'}})
G_SRC = json.dumps({'columns': [['x', day(10), day(11)], ['y0', 3, 1], ['y1', 4, 1], ['y2', 0, 0]], 'names': {'y0': 'URL', 'y1': 'Search', 'y2': 'Groups'}})
G_VSRC = json.dumps({'columns': [['x', day(11)], ['y0', 800], ['y1', 400]], 'names': {'y0': 'Followers', 'y1': 'Channels'}})
G_LANG = json.dumps({'columns': [['x', day(10), day(11)], ['y0', 300, 310], ['y1', 100, 106]], 'names': {'y0': 'Russian', 'y1': 'Ukrainian'}})
G_HOURS = json.dumps({'columns': [['x', 0, 3600000, 7200000], ['y0', 1, 5, 9]], 'names': {'y0': 'Views'}})
rows = tg.broadcast_rows({'followers_graph': G_FOL, 'growth_graph': G_GROW, 'interactions_graph': G_INT, 'new_followers_by_source_graph': G_SRC,
                          'views_by_source_graph': G_VSRC})
check(rows['2026-12-10'] == {'joined': 7, 'left_n': 0, 'followers': 517, 'views': 900, 'shares': 12, 'sources': {'URL': 3, 'Search': 4}},
      f'графики → строки дня (10.12): {rows["2026-12-10"]}')
check(rows['2026-12-11']['view_sources'] == {'Followers': 800, 'Channels': 400}, 'источники просмотров')
check(tg.parse_graph('не json') == {} and tg.parse_graph({'columns': []}) == {}, 'битый график — пусто, без падения')
h = json.dumps({'columns': [['x'] + [i * 3600000 for i in range(30)], ['y0'] + [10] * 30], 'names': {'y0': 'Views'}})
check(tg.first_day_views(h) == 240, 'кривая поста по часам → просмотры первых суток (24 точки)')
check(tg.first_day_views(G_GROW) is None, 'дневной график — не «первые сутки»')
check(tg._share({'a': 3, 'b': 1}) == {'a': 0.75, 'b': 0.25}, 'доли')

# 2. сбор канала фальшивым клиентом Telethon
now = dt.datetime.now(dt.timezone.utc)
E1, E2, E3 = P + 'e1', P + 'e2', P + 'e3'
for e, pid, sh, age in ((E1, 101, [102, 103], 1), (E2, 120, [], 3), (E3, 5, [], 60)):
    db.x("INSERT INTO k_episodes (id, direction_id, mode, status, meta, created_at) VALUES (%s, %s, 'rec', 'published', %s, now() - make_interval(days => %s))",
         (e, D, Jsonb({'tg_post': {'message_id': pid, 'url': f'https://t.me/karkas_systems/{pid}'},
                       'tg_shorts': {f'short_{k}': {'message_id': s} for k, s in enumerate(sh, 1)},
                       'timeline': [{'s': 'published', 'at': now.isoformat()}]}), age))


def msg(i, views, fwd, reac, days_ago, replies=None):
    return NS(id=i, views=views, forwards=fwd, date=now - dt.timedelta(days=days_ago, hours=1),
              reactions=NS(results=[NS(count=reac - 1), NS(count=1)]) if reac else None, replies=NS(replies=replies) if replies is not None else None)


MSGS = {101: msg(101, 500, 7, 12, 1, 4), 102: msg(102, 300, 2, 3, 1), 103: msg(103, 200, 1, 0, 1), 120: msg(120, 800, 9, 20, 3), 130: msg(130, 50, 0, 1, 2),
        5: msg(5, 70, 1, 2, 60)}
HOURS = json.dumps({'columns': [['x'] + [i * 3600000 for i in range(48)], ['y0'] + [5] * 48], 'names': {'y0': 'Views'}})


class Fake:
    def __init__(self, can_stats=True):
        self.can, self.calls = can_stats, []

    async def get_entity(self, u):
        return NS(id=777, title='NODA', username=u)

    async def get_input_entity(self, u):
        return NS(user=u)

    async def iter_messages(self, ent, limit=100):
        for i in sorted(MSGS, reverse=True):
            yield MSGS[i]

    async def get_messages(self, ent, ids):
        self.calls.append(('ids', tuple(ids)))
        return [MSGS.get(i) for i in ids]

    async def __call__(self, req):
        self.calls.append(type(req).__name__)
        if isinstance(req, functions.channels.GetFullChannelRequest):
            return NS(full_chat=NS(participants_count=516, can_view_stats=self.can, stats_dc=2))
        if isinstance(req, functions.stats.GetBroadcastStatsRequest):
            g = lambda s: types.StatsGraph(json=types.DataJSON(data=s))
            return NS(growth_graph=g(G_GROW), followers_graph=g(G_FOL), mute_graph=None, interactions_graph=types.StatsGraphAsync(token='tok1'),
                      views_by_source_graph=g(G_VSRC), new_followers_by_source_graph=g(G_SRC), languages_graph=g(G_LANG), top_hours_graph=g(G_HOURS),
                      reactions_by_emotion_graph=types.StatsGraphError(error='нет'), enabled_notifications=NS(part=40, total=100),
                      views_per_post=NS(current=410.0), shares_per_post=NS(current=4.0), reactions_per_post=NS(current=9.0))
        if isinstance(req, functions.stats.LoadAsyncGraphRequest):
            return types.StatsGraph(json=types.DataJSON(data=G_INT))
        if isinstance(req, functions.stats.GetMessageStatsRequest):
            return NS(views_graph=types.StatsGraph(json=types.DataJSON(data=HOURS)))
        if isinstance(req, functions.messages.GetExportedChatInvitesRequest):
            return NS(invites=[types.ChatInviteExported(link='https://t.me/+yt', date=now, admin_id=1, usage=9, revoked=False, permanent=False,
                                                         request_needed=False, title='YouTube')])
        raise AssertionError(type(req).__name__)


db.x("INSERT INTO studio_tg_invites (workspace_id, link, direction_id, platform, name, usage) VALUES ('main', 'https://t.me/+yt', %s, 'youtube', 'YouTube', 0)", (D,))
chat = {'id': -1001234, 'username': 'karkas_systems', 'title': 'NODA'}
targets = []
db.set_setting('key:telegram@' + D, {'enc': vault.seal('1:x' * 3), 'chat': chat, 'bot': {'username': 'noda_bot'}})
targets = tg._targets(config.WORKSPACE)
mine = [t for t in targets if t[0] == D]
check(mine and sorted(p[1] for p in mine[0][3]) == [5, 101, 120] and next(p for p in mine[0][3] if p[1] == 101)[2] == [102, 103],
      'цели сбора: посты выпусков и шортсы направления')
fk = Fake()
res, rows, ep = asyncio.run(tg._collect_channel(fk, D, chat, 'noda_bot', mine[0][3], config.WORKSPACE, tg.cfg()))
check(res['followers'] == 516 and res['can_view_stats'] and res['graphs'] and res['episodes'] == 3, f'итог канала: {res}')
check(('ids', (5,)) in fk.calls, 'старый пост выпуска (старше месяца) — отдельным запросом')
check(ep[E1]['views'] == 500 and ep[E1]['extra']['shares'] == 7 and ep[E1]['extra']['reactions'] == 12 and ep[E1]['extra']['replies'] == 4,
      f'пост выпуска: просмотры, пересылки, реакции, ответы: {ep[E1]}')
check(ep[E1]['extra']['shorts_views'] == 500 and ep[E1]['extra']['shorts_posts'] == 2, 'шортсы выпуска')
check(ep[E1]['extra'].get('views_24h') == 120 and 'views_24h' not in ep[E3]['extra'], 'первые сутки — только у свежих постов (getMessageStats)')
d1 = (now - dt.timedelta(days=1, hours=1)).astimezone(tg.TZ).date().isoformat()
check(rows[d1]['posts'] == 3 and rows[d1]['post_views'] == 1000, f'посты по дню выхода: {rows[d1]}')
check(rows['2026-12-10'].get('joined') == 7 and rows['2026-12-10'].get('views') == 900, 'графики канала (в т.ч. отложенный) в строках')
td = dt.datetime.now(tg.TZ).date().isoformat()
check(rows[td]['followers'] == 516 and rows[td]['extra']['notif_on_pct'] == 40.0 and rows[td]['extra']['languages']['Russian'] > 0.7,
      'сегодня: подписчики из канала, звук, языки')
check(res['invites'] == 1 and funnel.invites(D)[0]['usage'] == 9, 'приглашение площадки: вступило 9')
fk2 = Fake(can_stats=False)
res2, rows2, ep2 = asyncio.run(tg._collect_channel(fk2, D, chat, 'noda_bot', mine[0][3], config.WORKSPACE, tg.cfg()))
check(not res2['graphs'] and 'GetBroadcastStatsRequest' not in fk2.calls and ep2[E1]['views'] == 500 and 'views_24h' not in ep2[E1]['extra'],
      'нет флага can_view_stats — без графиков, посты всё равно')

# 3. запись: дни, выпуски, месяц
tg.save_days(D, rows)
GD = '2026-12-11'   # день из образцов графиков (516 подписчиков, Search 1) — не «сегодня», иначе тест зависит от даты запуска
tg.save_days(D, {GD: {'followers': None, 'sources': {'PM': 1}}})
r = db.q1('SELECT * FROM studio_tg_daily WHERE direction_id = %s AND day = %s', (D, GD))
check(r['followers'] == 516 and r['sources'].get('PM') == 1 and r['sources'].get('Search') == 1, 'пустое поле не затирает, источники дописываются')
for eid, data in ep.items():
    stats.ingest(eid, 'telegram', data, early=False)
s = db.q1("SELECT views, extra FROM studio_stats WHERE episode_id = %s AND platform = 'telegram'", (E1,))
check(s['views'] == 500 and s['extra']['shares'] == 7 and s['extra']['reactions'] == 12, 'выпуск: числа Telegram в статистике')
m = tg.month(D, dt.date(2026, 12, 1), dt.date.today())
check(m['have'] and m['joined'] >= 14 and m['left'] >= 4 and m['followers_end'] == 516 and m['sources_new_followers'].get('Search', 0) > 0,
      f'месяц: пришли/ушли/подписчики/источники ({m["joined"]}, {m["left"]}, {m["followers_end"]})')
check(tg.month('news', dt.date(2026, 12, 1), dt.date.today())['have'] is False, 'нет данных — понятная причина')
check('нет входа' in tg.month('news', dt.date(2026, 12, 1), dt.date.today())['why'], 'причина: нет входа Telegram')

# 4. collect без входа и с мёртвой сессией; статус без секретов
check(tg.collect().get('skipped', '').startswith('нет входа'), 'без входа — пропуск')
db.set_setting('key:tgsession', {'api_id': 1, 'hash': vault.seal('0' * 32), 'session': vault.seal('s'), 'user': {'name': 'Алекс'}, 'phone_last4': '1234'})
st = tg.status()
check(st['connected'] and 'session' not in json.dumps(st) and 'hash' not in st, 'статус: подключено, без секретов')
orig = tg._run


def boom(coro):
    coro.close()
    raise tg._Dead('вход Telegram для статистики слетел — войди снова в «Подключениях»')
tg._run = boom
out = tg.collect()
tg._run = orig
check('слетел' in out.get('error', '') and tg.status()['dead'] and not tg.status()['connected'], 'сессия слетела — отмечено, в «Подключениях» видно')
check(tg.collect().get('skipped'), 'мёртвая сессия — больше не стучимся')

# 5. вход: проверка полей без сети
db.x("DELETE FROM studio_settings WHERE key = 'key:tgsession'")
for args, word in (((None, '0' * 32, '+359888'), 'api_id'), ((123, 'short', '+359888111'), 'api_hash'), ((123, 'a' * 32, '12'), 'Номер')):
    try:
        tg.start_login(*args)
        check(False, 'вход: ' + word)
    except ValueError as e:
        check(word in str(e), f'вход: понятная ошибка «{str(e)[:50]}»')
try:
    tg.finish_login('12345')
    check(False, 'код без «Прислать код»')
except ValueError as e:
    check('Прислать код' in str(e), 'код без первого шага — понятная ошибка')

# 6. пакет: блок telegram и ключи tg_d7_*
db.x("INSERT INTO studio_stats_daily (workspace_id, day, episode_id, platform, views, extra) VALUES ('main', %s, %s, 'telegram', 900, %s) "
     "ON CONFLICT DO NOTHING", ((now - dt.timedelta(days=0)).date(), E3, Jsonb({'shares': 5, 'reactions': 8})))
pk = monthpack.build(D, '2026-12')      # (01.01) месяц образцов графиков, а не «сегодняшний»: с 1 января тест краснел сам по себе
check(isinstance(pk.get('telegram'), dict) and pk['telegram'].get('have'), 'месячный пакет: блок telegram')
check('telegram' in monthpack.brief(pk), 'сводка «Месяц»: telegram')
from app import analyst  # noqa: E402
K = analyst.keyed(pk)
check('tg.followers_end' in K and 'tg.joined' in K, 'ключи автоотчёта tg.*')

db.x('DELETE FROM k_episodes WHERE id LIKE %s', (P + '%',))
db.x("DELETE FROM studio_settings WHERE key IN ('key:tgsession', 'tgdeep:status', 'key:telegram@" + D + "')")
print('\nИТОГ:', 'всё хорошо' if not fails else f'ошибок {fails}')
db.close()
sys.exit(1 if fails else 0)
