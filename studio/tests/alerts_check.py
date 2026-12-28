"""Алерты (10.12, «Аналитик» шаг 1): каждое правило срабатывает и не срабатывает, повтор за сутки не шлётся, ночью копится и
приходит утром одним сообщением, несрочное только пишется (вечерней сводки нет), переключатель выключен — тишина,
ошибка одного правила не мешает остальным. На выдуманных выпусках, Postgres.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/alerts_check.py"""
import datetime as dt
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from app import alerts, n8n  # noqa: E402

fails = 0


def check(cond, msg):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg)
    fails += 0 if cond else 1


UTC = dt.timezone.utc
NOON = dt.datetime(2026, 12, 10, 10, 0, tzinfo=UTC)          # 12:00 по Софии
NIGHT = dt.datetime(2026, 12, 10, 1, 0, tzinfo=UTC)          # 03:00 по Софии
P = 'atest-'


def outbox():
    return [r['text'] for r in db.q("SELECT text FROM studio_outbox WHERE kind = 'alert' ORDER BY id")]


def clean():
    db.x("DELETE FROM studio_alerts")
    db.x("DELETE FROM studio_outbox WHERE kind = 'alert'")
    db.x('DELETE FROM k_episodes WHERE id LIKE %s', (P + '%',))
    db.x('DELETE FROM studio_stats_daily WHERE episode_id LIKE %s', (P + '%',))
    db.x("DELETE FROM studio_stats_yt WHERE video_id LIKE 'AV%'")
    db.x("DELETE FROM studio_followers WHERE direction_id IN ('news', 'atest')")
    alerts._FIRST_BAD.clear()


clean()
db.x("DELETE FROM studio_directions WHERE id IN ('news', 'avtomatizaciya-i-uroki', 'atest')")
for did, name in (('news', 'Без сказок — новости'), ('avtomatizaciya-i-uroki', 'Автоматизация и уроки'), ('atest', 'Тест алертов')):
    db.x("INSERT INTO studio_directions (workspace_id, id, name) VALUES ('main', %s, %s)", (did, name))

# ---------- 1. миграция ----------
db.x("DELETE FROM studio_settings WHERE key = 'mig:alerts_early_1012'")
db.x('UPDATE studio_directions SET fx_alerts = NULL, fx_early_stats = NULL')
db.init()
fl = {r['id']: (r['fx_alerts'], r['fx_early_stats']) for r in db.q('SELECT id, fx_alerts, fx_early_stats FROM studio_directions')}
check(fl['news'] == ('TRUE', 'TRUE') and fl['avtomatizaciya-i-uroki'] == ('TRUE', 'TRUE') and fl['atest'] == ('FALSE', 'FALSE'),
      'миграция: «Алерты» и «Просмотры первых суток» включены у новостей и «Автоматизации», у остальных выключены')
db.x("UPDATE studio_directions SET fx_alerts = 'FALSE' WHERE id = 'news'")
db.init()
check(db.q1("SELECT fx_alerts FROM studio_directions WHERE id = 'news'")['fx_alerts'] == 'FALSE', 'миграция второй раз не включает выключенное руками')
db.x("UPDATE studio_directions SET fx_alerts = 'TRUE', publish_youtube = 'TRUE', publish_facebook = 'TRUE', publish_threads = 'TRUE' WHERE id = 'news'")

# ---------- 2. fire: сутки, ночь, несрочное, подсказка про пороги ----------
check(alerts.fire('t', 'k1', 'первое', True, now=NOON) == 'sent' and outbox() == ['первое'], 'срочное уходит в Telegram сразу')
check(alerts.fire('t', 'k1', 'повтор', True, now=NOON + dt.timedelta(hours=3)) == 'dup' and len(outbox()) == 1, 'повтор за сутки не шлётся')
check(alerts.fire('t', 'k1', 'завтра', True, now=NOON + dt.timedelta(days=1)) == 'sent', 'на следующий день — снова можно')
# 24.12 (Главный план 9.1): 19.12 «копия не делалась» пришло в 17:29 и ещё раз сразу после полуночи — новый день не повод повторять
EVE = NOON + dt.timedelta(days=3, hours=5, minutes=29)
check(alerts.fire('t', 'k9', 'вечером', True, now=EVE) == 'sent' and alerts.fire('t', 'k9', 'после полуночи', True, now=EVE + dt.timedelta(hours=14)) == 'dup'
      and alerts.fire('t', 'k9', 'не починили', True, now=EVE + dt.timedelta(hours=21)) == 'sent', 'та же поломка — не чаще раза в 20 часов')
check(alerts.fire('t', 'k2', 'несрочное', False, now=NOON) == 'logged' and 'несрочное' not in outbox(),
      'несрочное только записано — в Telegram не идёт (вечерней сводки нет)')
clean()
check(alerts.fire('t', 'n1', 'ночь-1', True, now=NIGHT) == 'held' and alerts.fire('t', 'n2', 'ночь-2', True, now=NIGHT) == 'held' and not outbox(),
      'ночью срочное копится')
check(alerts.fire('not_published', 'n3', 'не вышло ночью', True, now=NIGHT) == 'sent', '«не опубликовалось» ночью уходит сразу')
check(alerts.flush_held(NIGHT + dt.timedelta(hours=2)) == 0, 'до 07:00 утреннего сообщения нет')
morning = NIGHT + dt.timedelta(hours=5)   # 08:00 по Софии
check(alerts.flush_held(morning) == 2 and outbox()[-1].startswith('🌅 За ночь') and 'ночь-1' in outbox()[-1] and 'ночь-2' in outbox()[-1],
      'утром накопленное — одним сообщением')
check(alerts.flush_held(morning + dt.timedelta(minutes=5)) == 0, 'второй раз утреннее не шлётся')
clean()
for i in range(4):
    alerts.fire('t', f'w{i}', f'срочное {i}', True, now=NOON)
ob = outbox()
check('подними пороги' not in ob[2] and 'подними пороги' in ob[3], '4-е срочное за день — с подсказкой поднять пороги (один раз)')
clean()

# ---------- 3. правило 1: не опубликовалось ----------
def ep(eid, status, pub_min_ago, meta_extra=None, yt='YT1', did='news'):
    t = (NOON - dt.timedelta(minutes=pub_min_ago)).isoformat()
    m = {'timeline': [{'s': 'publish_requested', 'at': t}, {'s': status, 'at': t}], 'social_targets': ['facebook', 'threads'], **(meta_extra or {})}
    db.x("INSERT INTO k_episodes (id, direction_id, mode, status, youtube_id, meta, script, created_at, updated_at) VALUES "
         "(%s, %s, 'rec', %s, %s, %s, %s, %s, %s)", (eid, did, status, yt, db.Jsonb(m), db.Jsonb({'title': 'Тест ' + eid}),
                                                    NOON - dt.timedelta(minutes=pub_min_ago + 60), NOON - dt.timedelta(minutes=pub_min_ago)))
    # триггер базы дописывает в историю статусов настоящее «сейчас» — ставим выдуманное время (правка meta триггер не зовёт)
    db.x("UPDATE k_episodes SET meta = jsonb_set(meta, '{timeline}', %s) WHERE id = %s", (db.Jsonb(m['timeline']), eid))


dirs = alerts.flag_dirs()
c = alerts.cfg()
ep(P + 'nofb', 'published', 20, {'threads_post_id': '1', 'threads_chain': ['1'], 'threads_total': 1})
ep(P + 'ok', 'published', 20, {'fb_video_id': '9', 'threads_post_id': '1', 'threads_chain': ['1'], 'threads_total': 1})
ep(P + 'young', 'published', 10)
ep(P + 'old', 'published', 3 * 1440)
ep(P + 'noyt', 'publishing', 40, {'fb_video_id': '9', 'threads_post_id': '1', 'threads_chain': ['1'], 'threads_total': 1}, yt=None)
ep(P + 'off', 'published', 20, did='atest')
n = alerts.rule_not_published(dirs, NOON, c, 'main')
txt = '\n'.join(outbox())
check(n == 2 and 'nofb' in txt and 'Facebook' in txt and 'noyt' in txt and 'YouTube' in txt,
      'не опубликовалось: нет Facebook через 20 мин и YouTube через 40 мин — срочно, с названием площадки')
check(not any(x in txt for x in ('Тест atest-ok', 'Тест atest-young', 'Тест atest-old', 'Тест atest-off')),
      'всё вышло / прошло меньше 15 мин / старше 48 ч / у направления выключено — тишина')
alerts.rule_not_published(dirs, NOON + dt.timedelta(minutes=5), c, 'main')
ob = outbox()
check(sum('nofb' in x for x in ob) == 1 and sum('noyt' in x for x in ob) == 1 and any('young' in x for x in ob),
      'через 5 мин: повтор не шлётся, а выпуск, которому стало 15 мин, — шлётся')
db.x("UPDATE k_episodes SET meta = meta || '{\"social_pending\": true}'::jsonb || jsonb_build_object('social_requested_at', %s::text) "
     "WHERE id = %s", ((NOON - dt.timedelta(minutes=10)).isoformat(), P + 'ok'))
db.x("UPDATE k_episodes SET meta = meta - 'fb_video_id' WHERE id = %s", (P + 'ok',))
check(alerts.rule_not_published(dirs, NOON, c, 'main') == 0, 'очередь соцсетей ещё работает (10 мин) — ждём')
clean()

# ---------- 4. правило 2: сбор сломан ----------
runs = {'Ap1dkyGC7V8tSNRu': ['error', 'error'], 'MZ4I9BOoHeBnYWk7': ['error', 'success']}
n8n.executions = lambda limit=50, status=None, workflow_id=None, cursor=None: {'data': [{'status': s} for s in runs.get(workflow_id, [])]}
n8n.workflow_name = lambda wid: {'Ap1dkyGC7V8tSNRu': 'К8 · 📊 Статистика YouTube'}.get(wid, wid)
n = alerts.rule_collect_broken(dirs, NOON, c, 'main')
check(n == 1 and 'К8' in outbox()[-1] and '2 раза подряд' in outbox()[-1], 'К8 упал 2 раза подряд — срочно; К8-Р (ошибка, потом успех) — нет')
runs.clear()
clean()
ep(P + 'pub', 'published', 3 * 1440, {'fb_video_id': '9'})
db.x("INSERT INTO studio_stats_daily (workspace_id, day, episode_id, platform, views, at) VALUES ('main', %s, %s, 'youtube', 5, %s)",
     ((NOON - dt.timedelta(hours=30)).date(), P + 'pub', NOON - dt.timedelta(hours=30)))
db.x("DELETE FROM studio_stats_daily WHERE at > %s", (NOON - dt.timedelta(hours=29),))
check(alerts.rule_collect_broken(dirs, NOON, c, 'main') == 1 and 'не обновлялась 30 ч' in outbox()[-1], 'нет свежих чисел 26+ ч — срочно')
db.x("INSERT INTO studio_stats_daily (workspace_id, day, episode_id, platform, views, at) VALUES ('main', %s, %s, 'facebook', 5, %s)",
     (NOON.date(), P + 'pub', NOON - dt.timedelta(hours=1)))
clean()
ep(P + 'pub', 'published', 3 * 1440, {'fb_video_id': '9'})
db.x("INSERT INTO studio_stats_daily (workspace_id, day, episode_id, platform, views, at) VALUES ('main', %s, %s, 'facebook', 5, %s)",
     (NOON.date(), P + 'pub', NOON - dt.timedelta(hours=1)))
db.x("INSERT INTO studio_stats_yt (workspace_id, video_id, kind, day, episode_id, data, at) VALUES ('main', 'AV1', 'reach', %s, %s, '{}'::jsonb, %s)",
     (NOON.date() - dt.timedelta(days=5), P + 'pub', NOON - dt.timedelta(hours=80)))
n = alerts.rule_collect_broken(dirs, NOON, c, 'main')
check(n == 1 and 'CTR обложки не приходит 80 ч' in outbox()[-1], 'CTR раньше приходил, а теперь нет 72+ ч — срочно; свежие числа есть — про них тишина')
db.x("UPDATE studio_stats_yt SET at = %s WHERE video_id = 'AV1'", (NOON - dt.timedelta(hours=20),))
clean()
check(alerts.rule_collect_broken(dirs, NOON, c, 'main') == 0, 'CTR пришёл 20 ч назад — тишина')
db.x("INSERT INTO studio_followers (workspace_id, day, direction_id, platform, followers, err) VALUES ('main', %s, 'news', 'threads', NULL, 'token expired')",
     (NOON.astimezone(alerts.TZ).date(),))
check(alerts.rule_collect_broken(dirs, NOON, c, 'main') == 0, 'ошибка токена Threads только что — ещё не шлём (может быть разовой)')
check(alerts.rule_collect_broken(dirs, NOON + dt.timedelta(hours=2, minutes=5), c, 'main') == 1 and 'Threads' in outbox()[-1]
      and 'Подключения' in outbox()[-1], 'ошибка токена держится 2 ч — срочно, с подсказкой переподключить')
clean()

# ---------- 5. правило 3: квота YouTube ----------
sh = {'yt_shorts': {'s1': 'A', 's2': 'B', 's3': 'C'}}
ep(P + 'q1', 'published', 60, sh)
check(alerts.rule_quota(dirs, NOON, c, 'main') == 0, 'один выпуск + 3 шортса — тишина')
ep(P + 'q2', 'published', 30, sh)
est = alerts.quota_estimate(NOON, c)
check(alerts.rule_quota(dirs, NOON, c, 'main') == 0 and est['news']['uploads'] == 8 and est['news']['units'] < 1500,
      f"два выпуска с шортсами: {est['news']['uploads']} загрузок из 100 — тишина (28.12 было ложное «8800 из 10 000»)")
ep(P + 'q3', 'published', 20, {'yt_shorts': {f's{i}': 'V' for i in range(80)}})
n = alerts.rule_quota(dirs, NOON, c, 'main')
check(n == 1 and 'Квота YouTube' in outbox()[-1] and 'роликов из 100' in outbox()[-1], 'больше 80 загрузок за сутки — срочно')
clean()

# ---------- 6. правило 14: брак монтажа ----------
def rv(eid, total, placed):
    db.x("INSERT INTO k_episodes (id, direction_id, mode, status, meta, script, created_at, updated_at) VALUES (%s, 'news', 'rec', 'preview_ready', %s, %s, %s, %s)",
         (eid, db.Jsonb({'insert_log': {'at': '2026-12-10T09:00:00Z', 'total': total, 'placed': placed, 'low_conf': 9}}), db.Jsonb({'title': 'Т ' + eid}),
          NOON - dt.timedelta(hours=1), NOON - dt.timedelta(hours=1)))


rv(P + 'bad', 20, 15)
rv(P + 'good', 20, 18)
rv(P + 'tiny', 3, 1)
n = alerts.rule_montage_bad(dirs, NOON, c, 'main')
check(n == 1 and 'не встали 5 из 20' in outbox()[-1] and P + 'good' not in outbox()[-1],
      'брак монтажа: 25 % не встало — срочно; 10 % — тишина; меньше 5 вставок — тишина; 9 сомнительных сами по себе — тишина')
clean()

# ---------- 7. переключатель и защита ----------
db.x("UPDATE studio_directions SET fx_alerts = 'FALSE'")
check(alerts.run_once(NOON) == {'off': True}, 'выключено у всех — ничего не проверяется')
db.x("UPDATE studio_directions SET fx_alerts = 'TRUE' WHERE id = 'news'")
saved = alerts.RULES


def boom(*a):
    raise RuntimeError('сломалось')


alerts.RULES = [('сломанное', boom)] + saved
res = alerts.run_once(NOON)
check(str(res.get('сломанное', '')).startswith('ошибка') and '14 брак монтажа' in res, 'ошибка одного правила — остальные работают')
alerts.RULES = saved
check(len(alerts.recent(30)) >= 0, 'recent() отвечает')

clean()
db.x("DELETE FROM studio_directions WHERE id = 'atest'")
print('\nИТОГ:', 'всё ОК' if not fails else f'ошибок {fails}')
sys.exit(1 if fails else 0)
