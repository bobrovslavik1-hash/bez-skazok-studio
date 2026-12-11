"""Комментарии и тон (11.12, «Аналитик» шаг 6): приём YouTube от n8n, Facebook и Threads на образцах ответов Meta, свои комментарии
не считаются, тон и тема (Claude подменён), текст поменялся — тон заново, алерт 12 только записью (без Telegram), сводка, поля пакета,
темы месяца, понятные причины «нет права», миграция переключателя. В сеть ничего не уходит.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/comments_check.py"""
import datetime as dt, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from app import alerts, comments as cm, meta  # noqa: E402
from psycopg.types.json import Jsonb  # noqa: E402

fails = 0


def check(cond, msg):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg)
    fails += 0 if cond else 1


P = 'cmtest-'
cm.ensure()
alerts.ensure()
db.x('DELETE FROM studio_comments WHERE episode_id LIKE %s', (P + '%',))
db.x('DELETE FROM k_episodes WHERE id LIKE %s', (P + '%',))
db.x("DELETE FROM studio_alerts WHERE key LIKE %s", (P + '%',))
db.x("DELETE FROM studio_settings WHERE key IN ('comments:status', 'comments:tone_run', 'comments:collected_at')")
for did, name in (('news', 'Без сказок'), ('avtomatizaciya-i-uroki', 'Автоматизация')):
    if not db.q1('SELECT 1 FROM studio_directions WHERE id = %s', (did,)):
        db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES ('main', %s, %s)", (did, name))

# 0. миграция: один переключатель, вкл. у новостей и «Автоматизации», второй раз не включает выключенное
db.x("UPDATE studio_directions SET fx_comments = 'FALSE'")
db.x("DELETE FROM studio_settings WHERE key = 'mig:comments_1112'")
with db.pool.connection() as c:
    c.execute(db.MIGRATIONS)
on = {r['id']: r['fx_comments'] for r in db.q('SELECT id, fx_comments FROM studio_directions')}
check(on.get('news') == 'TRUE' and on.get('avtomatizaciya-i-uroki') == 'TRUE', 'миграция: вкл. у новостей и «Автоматизации»')
db.x("UPDATE studio_directions SET fx_comments = 'FALSE' WHERE id = 'avtomatizaciya-i-uroki'")
with db.pool.connection() as c:
    c.execute(db.MIGRATIONS)
check(db.q1("SELECT fx_comments FROM studio_directions WHERE id = 'avtomatizaciya-i-uroki'")['fx_comments'] == 'FALSE', 'второй раз выключенное не включает')
db.x("UPDATE studio_directions SET fx_comments = 'TRUE'")
check(cm.flag_on('news') and not cm.flag_on('nope'), 'flag_on')

E1, E2 = P + 'e1', P + 'e2'
for e in (E1, E2):
    db.x("INSERT INTO k_episodes (id, direction_id, mode, status, youtube_id, meta, created_at) VALUES (%s, 'news', 'rec', 'published', %s, %s, now() - interval '1 day')",
         (e, 'YT' + e[-1], Jsonb({'fb_video_id': 'FBV' + e[-1], 'threads_post_id': 'THP' + e[-1], 'threads_chain': ['THP' + e[-1], 'THC' + e[-1]],
                                  'timeline': [{'s': 'published', 'at': dt.datetime.now(dt.timezone.utc).isoformat()}]})))

# 1. приём YouTube от n8n
items = [{'id': f'y{i}', 'author': f'Зритель {i}', 'text': f'комментарий <b>{i}</b>\n\nтекст', 'at': '2026-12-10T10:00:00Z', 'likes': i, 'replies': 0} for i in range(25)]
items.append({'id': 'yown', 'author': 'Без сказок', 'own': True, 'text': 'Спасибо!', 'parent': 'y1'})
items.append({'id': 'yempty', 'text': '   '})
n = cm.ingest({'kind': 'comments', 'platform': 'youtube', 'episode_id': E1, 'video_id': 'YT1', 'items': items})
check(n == 26, 'YouTube: 26 сохранено, пустой текст пропущен')
r = db.q1("SELECT text, own, likes, direction_id FROM studio_comments WHERE id = 'y3'")
check(r['text'] == 'комментарий 3 текст' and r['likes'] == 3 and r['direction_id'] == 'news', 'текст без разметки и переносов, лайки, направление')
cm.ingest({'kind': 'comments', 'platform': 'youtube', 'episode_id': E1, 'items': [{'id': 'y3', 'text': 'комментарий 3 текст', 'likes': None}]})
check(db.q1("SELECT likes FROM studio_comments WHERE id = 'y3'")['likes'] == 3, 'повтор без лайков не затирает лайки')
cm.ingest({'kind': 'comments', 'platform': 'youtube', 'episode_id': E1, 'error': 'quotaExceeded'})
st = db.get_setting('comments:status')
check(st['youtube@news']['ok'] is False and 'quota' in st['youtube@news']['err'], 'ошибка n8n → статус площадки')
try:
    cm.save('vk', E1, [])
    check(False, 'чужая площадка — ошибка')
except ValueError:
    check(True, 'чужая площадка — ошибка')

# 2. Facebook и Threads на образцах ответов Meta
calls = []


def fake_call(method, url, params=None, data=None, **kw):
    calls.append((url, dict(params or {})))
    if url.endswith('/FBV1/comments'):
        if not (params or {}).get('after'):
            return {'data': [{'id': 'f1', 'message': 'Хороший выпуск', 'from': {'name': 'Мария', 'id': 'U1'}, 'created_time': '2026-12-10T12:00:00+0000',
                              'like_count': 2, 'comment_count': 1},
                             {'id': 'f2', 'message': 'Спасибо', 'from': {'name': 'Страница', 'id': 'PAGE'}, 'created_time': '2026-12-10T12:05:00+0000',
                              'parent': {'id': 'f1'}}], 'paging': {'cursors': {'after': 'A'}, 'next': 'x'}}
        return {'data': [{'id': 'f3', 'message': 'Где источники?', 'from': {'name': 'Олег', 'id': 'U2'}}], 'paging': {}}
    if url.endswith('/FBV2/comments'):
        raise meta.MetaError('Meta ответила ошибкой: (#10) This endpoint requires the pages_read_user_content permission')
    if url.endswith('/THP1/conversation'):
        return {'data': [{'id': 'THC1', 'text': 'продолжение выпуска', 'username': 'bez_skazok'},
                         {'id': 't1', 'text': 'Огонь', 'username': 'anna', 'timestamp': '2026-12-10T13:00:00+0000'},
                         {'id': 't2', 'text': 'ответ автора', 'username': 'Bez_Skazok', 'replied_to': {'id': 't1'}}]}
    raise meta.MetaError('Meta ответила ошибкой: unexpected')


meta._call = fake_call
rows = cm.fb_comments('FBV1', 'tok', 'PAGE')
check([x['id'] for x in rows] == ['f1', 'f2', 'f3'] and rows[1]['own'] and not rows[0]['own'] and rows[1]['parent'] == 'f1', 'Facebook: страницы, свой ответ страницы помечен')
check('access_token' in calls[0][1] and calls[0][1]['filter'] == 'stream', 'Facebook: запрос со всеми ответами (stream)')
rows = cm.th_replies('THP1', 'tok', 'bez_skazok', ['THP1', 'THC1'])
check([x['id'] for x in rows] == ['t1', 't2'] and rows[1]['own'] and not rows[0]['own'], 'Threads: свой пост цепочки убран, свой ответ помечен')
expl = cm.explain('(#10) This endpoint requires the pages_read_user_content permission', 'facebook')
check('Подключения' in expl and 'pages_read_user_content' in expl, 'Facebook «нет права» — понятно, что делать')
check('threads_read_replies' in cm.explain('Application does not have permission for this action', 'threads'), 'Threads «нет права» — понятно, что делать')

# collect целиком: нужны ключи направления — подменяем conn/unseal
from app import vault  # noqa: E402
meta.conn = lambda kind, did=None, ws='main': ({'pages': [{'id': 'PAGE', 'enc': 'x'}], 'page_id': 'PAGE'} if kind == 'facebook' else {'enc': 'y', 'username': 'bez_skazok'})
vault.unseal = lambda t: 'token-' + str(t)
done = cm.collect()
check(done['facebook'] == 3 and done['threads'] == 2, 'сбор: Facebook 3 у e1, Threads 2 у e1 (e2 — ошибки)')
st = db.get_setting('comments:status')
check(st['facebook@news']['ok'] is False and 'pages_read_user_content' in st['facebook@news']['err'], 'ошибка права Facebook у одного выпуска — в статусе площадки')
check(any('facebook ' + E2 in x for x in done['errors']), 'ошибка одного выпуска не мешает другим')

# 3. тон и тема (Claude подменён), свои — без тона
asked = []


def fake_haiku(model, lines):
    asked.append((model, len(lines)))
    return [{'n': i, 'tone': ('neg' if i % 2 else 'pos') if i <= 20 else 'spam', 'topic': 'Звук ' if i % 3 else 'похвала ведущему'} for i in range(1, len(lines) + 1)] + \
           [{'n': 999, 'tone': 'neg', 'topic': 'мусор'}, {'n': 'x', 'tone': 'pos'}, {'n': 1, 'tone': 'злой', 'topic': 'не тот тон'}]


cm._haiku = fake_haiku
db.set_setting('comments:cfg', {'batch': 20, 'calls_per_day': 5})
res = cm.tone()
viewers = db.q1("SELECT count(*)::int AS n FROM studio_comments WHERE episode_id LIKE %s AND NOT own", (P + '%',))['n']
check(res['done'] == viewers and res['left'] == 0 and all(m == 'claude-haiku-5-5' for m, _ in asked), 'всё размечено пачками Haiku, мусор в ответе — мимо')
check(db.q1("SELECT count(*)::int AS n FROM studio_comments WHERE episode_id LIKE %s AND own AND tone IS NOT NULL", (P + '%',))['n'] == 0, 'свои — без тона')
check(db.q1("SELECT topic FROM studio_comments WHERE tone IS NOT NULL AND topic LIKE 'звук%' LIMIT 1")['topic'] == 'звук', 'тема — строчными, без пробелов')
cm.save('youtube', E1, [{'id': 'y5', 'text': 'новый текст после правки'}], 'news')
check(db.q1("SELECT tone FROM studio_comments WHERE id = 'y5'")['tone'] is None, 'текст поменялся — тон заново')
cm.save('youtube', E1, [{'id': 'y6', 'text': db.q1("SELECT text FROM studio_comments WHERE id = 'y6'")['text']}], 'news')
check(db.q1("SELECT tone FROM studio_comments WHERE id = 'y6'")['tone'] is not None, 'тот же текст — тон остаётся')
cm._haiku = lambda m, l: (_ for _ in ()).throw(RuntimeError('n8n К10 ответил 404'))
r = cm.tone()
check(r['done'] == 0 and '404' in r['err'] and r['left'] == 1, 'Claude не ответил — без падения, причина и остаток')
cm._haiku = fake_haiku
cm.tone()

# 4. сводка, поля пакета, темы месяца
s = cm.summary(E1, with_list=True)
check(s['n'] == 28 and s['own'] == 3 and s['by_platform'] == {'youtube': 25, 'facebook': 2, 'threads': 1}, 'сводка: зрители по площадкам, свои отдельно')
check(abs(sum(s['share'].values()) - 1) < 0.01 and s['topics'] and len(s['negative']) <= 5 and s['top'][0]['likes'] == 24, 'доли тона, темы, негатив и топ по лайкам')
pf = cm.pack_fields(E1)
check(pf['cm_n'] == 28 and pf['cm_yo_n'] == 25 and pf['cm_fa_n'] == 2 and pf['cm_neg'] is not None and pf['cm_topic'], 'поля пакета cm_*')
check(cm.pack_fields(E2) == {}, 'без комментариев — пусто')
mt = cm.month_topics([E1, E2])
check(mt['total'] == 28 and mt['platforms']['youtube']['n'] == 25 and mt['topics'][0]['n'] >= mt['topics'][-1]['n'], 'темы месяца по убыванию, тон по площадкам')

# 5. алерт 12: много негатива — только запись, без Telegram
db.set_setting('comments:cfg', {'neg_share': 0.3, 'neg_min': 20})
out0 = db.q1('SELECT count(*)::int AS n FROM studio_outbox')['n']
n = cm.rule_negative()
a = db.q1("SELECT urgent, sent_at, text FROM studio_alerts WHERE rule = 'negative_comments' AND key = %s", (E1,))
check(n == 1 and a and not a['urgent'] and a['sent_at'] is None and 'Много негатива' in a['text'], 'алерт 12 записан как несрочный')
check(db.q1('SELECT count(*)::int AS n FROM studio_outbox')['n'] == out0, 'в Telegram ничего не ушло')
check(cm.rule_negative() == 0, 'второй раз за день — не дублируется')

# 6. расписание: сбор раз в 6 ч, тон раз в сутки после 04:00
db.x("DELETE FROM studio_settings WHERE key IN ('comments:collected_at', 'comments:tone_run')")
t = dt.datetime(2026, 12, 11, 1, 0, tzinfo=dt.timezone.utc)   # 03:00 по Софии
r = cm.tick(t)
check('collect' in r and 'tone' not in r, '03:00 — сбор есть, тона ещё нет')
r = cm.tick(t + dt.timedelta(hours=2))
check('collect' not in r and 'tone' in r, '05:00 — сбор не повторяется, тон есть')
r = cm.tick(t + dt.timedelta(hours=6, minutes=5))
check('collect' in r and 'tone' not in r, 'через 6 ч — сбор снова, тон второй раз за день — нет')

db.x('DELETE FROM studio_comments WHERE episode_id LIKE %s', (P + '%',))
db.x('DELETE FROM k_episodes WHERE id LIKE %s', (P + '%',))
db.x("DELETE FROM studio_alerts WHERE key LIKE %s", (P + '%',))
db.x("DELETE FROM studio_settings WHERE key IN ('comments:status', 'comments:tone_run', 'comments:collected_at', 'comments:cfg')")
print('\nВСЁ ОК' if not fails else f'\nОШИБОК: {fails}')
sys.exit(1 if fails else 0)
