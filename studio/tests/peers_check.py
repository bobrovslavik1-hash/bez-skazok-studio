"""Ровесники и ранние замеры (10.12, «Аналитик» шаг 2): значение по возрасту (линейно между замерами), медиана ровесников,
z на граничных значениях, MAD = 0, база < 50 — тишина, повтор за сутки — тишина, правила 4 / 5 / 9 / 10 срочные,
6 / 11 / 13 — только запись, переключатель «Просмотры первых суток» выключен — замер не пишется. Postgres.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/peers_check.py"""
import datetime as dt
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from app import alerts, peers, stats  # noqa: E402

fails = 0


def check(cond, msg):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg)
    fails += 0 if cond else 1


UTC = dt.timezone.utc
NOW = dt.datetime.now(UTC).replace(second=0, microsecond=0)
peers._now = lambda: NOW      # минута не переключится посреди теста: 02.01.2027 на GitHub возраст вышел 101 вместо 100
# (19.12, задача 68) ночью (00–07 по Софии) алерты копятся до утра и «срочно» честно не уходит — тест краснел по времени суток.
# Тишину ночью проверяет alerts_check; здесь её выключаем (часы 0–0), правила роста и провала — как днём
db.set_setting('alerts:cfg', {**(db.get_setting('alerts:cfg', {}) or {}), 'quiet_from': 0, 'quiet_to': 0})
D = 'ptest'
P = 'ptest-'


def outbox():
    return [r['text'] for r in db.q("SELECT text FROM studio_outbox WHERE kind = 'alert' ORDER BY id")]


def clean():
    for t, c in (('k_episodes', 'id'), ('studio_stats_early', 'episode_id'), ('studio_stats', 'episode_id'), ('studio_stats_daily', 'episode_id'),
                 ('studio_costs', 'episode_id')):
        db.x(f'DELETE FROM {t} WHERE {c} LIKE %s', (P + '%',))
    db.x('DELETE FROM studio_alerts WHERE direction_id = %s', (D,))
    db.x("DELETE FROM studio_outbox WHERE kind = 'alert'")
    db.x('DELETE FROM studio_followers WHERE direction_id = %s', (D,))


clean()
db.x('DELETE FROM studio_directions WHERE id = %s', (D,))
db.x("INSERT INTO studio_directions (workspace_id, id, name, fx_alerts, fx_early_stats, publish_youtube) VALUES ('main', %s, 'Тест ровесников', 'TRUE', 'TRUE', 'TRUE')", (D,))

# ---------- 1. значение по возрасту ----------
pts = [(20, 40), (75, 130), (190, 300), (370, 500), (1200, 1000), (1500, 1200)]
check(peers.value_at(pts, 60) == round(40 + 90 * 40 / 55, 1), 'возраст 1 ч — линейно между 20 и 75 мин')
check(peers.value_at([(30, 60)], 15) == 30.0, 'до первого замера — от нуля в момент публикации')
check(peers.value_at([(10, 5), (200, 400)], 60) is None, 'соседние замеры слишком далеко (190 мин при возрасте 1 ч) — не угадываем')
check(peers.value_at(pts, 1440) == 1160.0 and peers.value_at(pts, 10080) is None, '24 ч есть (между 1200 и 1500 мин), 7 дн — нет (замеров ещё нет)')
check(peers.value_at([(370, 500), (1500, 1200)], 1440) is None, '24 ч между 370 и 1500 мин (19 ч разрыва) — не угадываем')

# ---------- 2. сравнение: медиана, z, MAD = 0, мало базы ----------
c = peers.cfg()
base = [100, 110, 90, 105, 95, 120, 80, 100]
cm = peers.compare(400, base, c)
check(cm['med'] == 100 and cm['ratio'] == 4.0 and cm['z'] > 3.5 and peers._is_up(cm, c), 'в 4 раза выше медианы, z > 3,5 — «взлёт»')
cm = peers.compare(170, base, c)
check(cm['ratio'] == 1.7 and not peers._is_up(cm, c), '×1,7 — ниже порога 1,8 — тишина')
cm = peers.compare(200, [100] * 8, c)
check(cm['z'] is None and peers._is_up(cm, c), 'MAD = 0 — работает только «в разах» (×2)')
check(peers.compare(400, [100, 100, 100], c) is None, 'ровесников меньше 5 — не сравниваем')
cm = peers.compare(10, [40, 45, 35, 40, 42, 38], c)
check(cm['ratio'] <= 0.55 and not peers._is_down(cm, c), 'провал при базе 40 (< 50) — тишина')
cm = peers.compare(40, [100, 110, 90, 105, 95, 100], c)
check(peers._is_down(cm, c), 'провал ×0,4 при базе 100 и z < −3,5 — «проседает»')

# ---------- 3. ранние замеры: переключатель, 8 суток, К8-Б ----------
def ep(eid, pub_min_ago, extra=None):
    t = NOW - dt.timedelta(minutes=pub_min_ago)
    m = {'timeline': [{'s': 'published', 'at': t.isoformat()}], **(extra or {})}
    db.x("INSERT INTO k_episodes (id, direction_id, mode, status, youtube_id, meta, script, created_at, updated_at) VALUES (%s, %s, 'rec', 'published', %s, %s, %s, %s, %s)",
         (eid, D, 'Y' + eid[-3:], db.Jsonb(m), db.Jsonb({'title': 'Выпуск ' + eid}), t - dt.timedelta(hours=1), t))
    db.x("UPDATE k_episodes SET meta = jsonb_set(meta, '{timeline}', %s) WHERE id = %s", (db.Jsonb(m['timeline']), eid))
    return t


t_new = ep(P + 'new', 100)
check(peers.note(P + 'new', 'youtube', 50) and db.q1('SELECT age_min FROM studio_stats_early WHERE episode_id = %s', (P + 'new',))['age_min'] == 100,
      'замер пишется с возрастом в минутах от публикации')
db.x("UPDATE studio_directions SET fx_early_stats = 'FALSE' WHERE id = %s", (D,))
check(not peers.note(P + 'new', 'youtube', 60, now=NOW + dt.timedelta(minutes=5)), '«Просмотры первых суток» выключены — замер не пишется')
db.x("UPDATE studio_directions SET fx_early_stats = 'TRUE' WHERE id = %s", (D,))
ep(P + 'old', 9 * 1440)
check(not peers.note(P + 'old', 'youtube', 60), 'выпуску больше 8 суток — замер не пишется')
stats.ingest(P + 'new', 'facebook', {'views': 77})
check(db.q1("SELECT views FROM studio_stats_early WHERE episode_id = %s AND platform = 'facebook'", (P + 'new',))['views'] == 77,
      'обычный сбор Студии (Facebook) сам кладёт ранний замер')
peers.ingest_early({'kind': 'early', 'episode_id': P + 'new', 'platform': 'youtube', 'views': 88, 'published_at': (t_new - dt.timedelta(minutes=2)).isoformat()})
peers.ingest_early({'kind': 'early', 'episode_id': P + 'new', 'platform': 'youtube_short', 'item': 's1', 'views': 300, 'published_at': t_new.isoformat()})
check(db.q1("SELECT views FROM studio_stats WHERE episode_id = %s AND platform = 'youtube'", (P + 'new',))['views'] == 88
      and db.q1("SELECT age_min FROM studio_stats_early WHERE episode_id = %s AND platform = 'youtube' AND views = 88", (P + 'new',))['age_min'] == 102
      and db.q1("SELECT views FROM studio_stats_early WHERE episode_id = %s AND platform = 'youtube_short' AND item = 's1'", (P + 'new',))['views'] == 300,
      'К8-Б: выпуск — и в обычную статистику, и в ранние (возраст по publishedAt ролика); шортс — только в ранние')
check(P + 'new' in peers.young() and P + 'old' not in peers.young(), 'young(): выпуск 100 мин — да, 9 суток — нет')
clean()

# ---------- 4. алерты 4 / 5 / 9 / 10 на 8 прошлых выпусках ----------
YT = [(30, 30), (60, 60), (120, 110), (180, 160), (360, 260), (720, 400), (1440, 600)]
for i in range(8):
    eid = f'{P}p{i}'
    t = ep(eid, (i + 2) * 1440)
    k = 1 + (i % 3 - 1) * 0.1   # 0,9 / 1,0 / 1,1 — ровесники не одинаковые
    for a, v in YT:
        peers.note(eid, 'youtube', int(v * k), now=t + dt.timedelta(minutes=a))
        peers.note(eid, 'facebook', int(v * k * 2), now=t + dt.timedelta(minutes=a))
        peers.note(eid, 'youtube_short', int(v * k), item='s1', now=t + dt.timedelta(minutes=a))
dirs = {D}
# взлёт: через 1 ч 250 просмотров (×4)
t = ep(P + 'rise', 65)
for a, v in ((15, 50), (30, 120), (45, 190), (62, 250)):
    peers.note(P + 'rise', 'youtube', v, now=t + dt.timedelta(minutes=a))
n = peers.rule_rise_fall(dirs, NOW, {}, 'main')
ob = outbox()
check(n == 1 and any('взлетает' in x and P + 'rise' in x for x in ob), 'взлёт через 1 ч (×4 к ровесникам) — срочно, с советом закрепить и сделать шортс')
check(peers.rule_rise_fall(dirs, NOW + dt.timedelta(minutes=5), {}, 'main') == 0, 'повтор за сутки — тишина')
# провал: через 3 ч 40 просмотров при медиане 160
t = ep(P + 'fall', 190)
for a, v in ((30, 10), (60, 18), (120, 28), (185, 40)):
    peers.note(P + 'fall', 'youtube', v, now=t + dt.timedelta(minutes=a))
peers.rule_rise_fall(dirs, NOW, {}, 'main')
check(any('проседает' in x and P + 'fall' in x for x in outbox()), 'провал через 3 ч (×0,25 при базе 160) — срочно, «сменить обложку»')
# обычный выпуск — тишина
t = ep(P + 'norm', 70)
for a, v in ((30, 31), (65, 62)):
    peers.note(P + 'norm', 'youtube', v, now=t + dt.timedelta(minutes=a))
peers.rule_rise_fall(dirs, NOW, {}, 'main')
check(not any(P + 'norm' in x for x in outbox()), 'обычный выпуск (×1) — тишина')
# всплеск Facebook и шортс ×5 через 3 ч
t = ep(P + 'fb', 200)
for a, v in ((60, 600), (120, 1100), (175, 1550), (185, 1600)):
    peers.note(P + 'fb', 'facebook', v, now=t + dt.timedelta(minutes=a))
    peers.note(P + 'fb', 'youtube_short', int(v * 0.55), item='s2', now=t + dt.timedelta(minutes=a))
check(peers.rule_social_spike(dirs, NOW, {}, 'main') == 1 and 'Всплеск в Facebook' in outbox()[-1], 'всплеск Facebook (×5) — срочно, «отвечай в комментариях»')
check(peers.rule_short_hit(dirs, NOW, {}, 'main') == 1 and 'Шортс выстрелил' in outbox()[-1] and 's2' in outbox()[-1], 'шортс ×5 к обычному (через 3 ч) — срочно')
check('Видео по теме' in outbox()[-1] and 'комментарий со ссылкой' not in outbox()[-1], '22.12: совет — «Видео по теме» (ссылки в комментариях Shorts не нажимаются)')
# 18.12: после полуночи по Софии (новый день) то же событие выпуска не приходит второй раз
n_ob = len(outbox())
db.x("UPDATE studio_alerts SET day = day - 1 WHERE rule IN ('short_hit', 'social_spike', 'yt_rise') AND key LIKE %s", (P + '%',))
check(peers.rule_short_hit(dirs, NOW, {}, 'main') == 0 and peers.rule_social_spike(dirs, NOW, {}, 'main') == 0
      and peers.rule_rise_fall(dirs, NOW, {}, 'main') == 0 and len(outbox()) == n_ob,
      'шортс, всплеск и взлёт на следующий день не повторяются (одно сообщение на событие выпуска)')
# 22.12 (задача 69): шортсы, которые забыли открыть (0–2 просмотра), — не «ровесники», и о них одно напоминание со ссылками
check(peers.looks_closed([(60, 0), (190, 1), (400, 1)]) and not peers.looks_closed([(60, 0), (120, 0)]) and not peers.looks_closed([(60, 40), (190, 900)]),
      'закрытый шортс: после 3 ч не больше 2 просмотров; раньше 3 ч — не судим')
for i in range(8):
    for a in (60, 200, 400):
        peers.note(f'{P}p{i}', 'youtube_short', 1, item='s3', now=NOW - dt.timedelta(minutes=(i + 2) * 1440) + dt.timedelta(minutes=a))
pv = peers.peers_at(D, 'youtube_short', 180, NOW, '', 'main', peers.cfg())
check(bool(pv) and min(pv) > 100, 'закрытые шортсы не тянут медиану к 1')
t = ep(P + 'shut', 150, {'yt_shorts': {'s1': 'OpenId', 's2': 'ShutId'}, 'shorts': [{'name': 's2', 'title': 'Мост закрыт'}]})
for a, v1, v2 in ((60, 300, 0), (140, 700, 1)):
    peers.note(P + 'shut', 'youtube_short', v1, item='s1', now=t + dt.timedelta(minutes=a))
    peers.note(P + 'shut', 'youtube_short', v2, item='s2', now=t + dt.timedelta(minutes=a))
n = peers.rule_short_closed(dirs, NOW, {}, 'main')
last = outbox()[-1]
check(n == 1 and 'Шортсы ещё закрыты: 1 из 2' in last and 'Мост закрыт' in last and 'studio.youtube.com/video/ShutId/edit' in last and 'OpenId' not in last,
      'через 2 ч: какие шортсы ещё закрыты и ссылка, где открыть')
check('около' in last, 'сколько обычно набирает открытый — из своих чисел')
check(peers.rule_short_closed(dirs, NOW, {}, 'main') == 0, 'напоминание — одно на выпуск')
# 24.12 (Главный план 9.1): события одного выпуска — одним сообщением и не раньше 2 часов, а не тремя за час (22 и 23.12)
def early(eid, plat, pts, item=''):
    for a_, v_ in pts:
        peers.note(eid, plat, v_, item=item, now=T0 + dt.timedelta(minutes=a_))


def about(eid, since=0):
    return [x for x in outbox()[since:] if eid in x]


T0 = ep(P + 'wave', 90, {'yt_shorts': {'s1': 'WaveOk', 's2': 'WaveShut'}, 'shorts': [{'name': 's2', 'title': 'Почему бьют по Киеву'}]})
early(P + 'wave', 'facebook', ((60, 860), (85, 1200)))
early(P + 'wave', 'youtube_short', ((60, 390), (85, 600)), 's1')
early(P + 'wave', 'youtube_short', ((60, 0), (85, 0)), 's2')
peers.rule_wave(dirs, NOW, {}, 'main')   # заодно уходит то, что осталось от выпусков выше
check(not about(P + 'wave'), 'до 2 часов — тишина, даже если уже есть всплеск')
early(P + 'wave', 'youtube_short', ((118, 1),), 's2')
LATER = NOW + dt.timedelta(minutes=32)
peers.rule_wave(dirs, LATER, {}, 'main')
one = (about(P + 'wave') or [''])[0]
check(len(about(P + 'wave')) == 1 and one.startswith('📣') and 'Закрыты шортсы: 1 из 2' in one and 'Почему бьют по Киеву' in one and 'WaveShut/edit' in one
      and 'Facebook: 860 просмотров' in one and one.index('Закрыты') < one.index('Facebook'), 'через 2 часа — одно сообщение: закрытый шортс со ссылкой, потом всплеск')
check('выстрелил' not in one, 'шортс на первом часу не судим: 390 просмотров (×6 к обычному) — ещё не «выстрелил»')
rows = db.q("SELECT rule, urgent FROM studio_alerts WHERE key LIKE %s ORDER BY rule", (P + 'wave%',))
check([(r['rule'], r['urgent']) for r in rows] == [('short_closed', False), ('social_spike', False), ('wave', True)],
      'срочное одно; каждое событие записано отдельно — для месячного отчёта и чтобы не повторилось')
peers.rule_wave(dirs, LATER + dt.timedelta(minutes=5), {}, 'main')
check(len(about(P + 'wave')) == 1, 'через 5 минут — тишина')
# одно событие — обычный текст; 0 в настройках возвращает прежнее поведение
T0 = ep(P + 'solo', 130)
early(P + 'solo', 'facebook', ((60, 900), (125, 1500)))
peers.rule_wave(dirs, NOW, {}, 'main')
check(len(about(P + 'solo')) == 1 and about(P + 'solo')[0].startswith('🔥 Всплеск в Facebook'), 'одно событие — его обычное сообщение')
T0 = ep(P + 'apart', 70)
early(P + 'apart', 'facebook', ((60, 900), (68, 1000)))
db.set_setting('alerts:peers', {'wave_after': 0})
peers.rule_wave(dirs, NOW, {}, 'main')
check(len(about(P + 'apart')) == 1, "'wave_after': 0 в настройках — порознь и сразу, как раньше")
db.set_setting('alerts:peers', {})
# порог Threads и Facebook: 220 просмотров (17.12, за сутки вышло 380) — не всплеск, 461 (22.12, за сутки 11 тысяч) — всплеск
for i in range(8):
    T0 = NOW - dt.timedelta(minutes=(i + 2) * 1440)
    early(f'{P}p{i}', 'threads', ((60, 12), (180, 33), (360, 34)))
for name, v60 in (('weak', 220), ('good', 461)):
    T0 = ep(P + name, 130)
    early(P + name, 'threads', ((60, v60), (125, int(v60 * 1.2))))
peers.rule_wave(dirs, NOW, {}, 'main')
check(len(about(P + 'good')) == 1 and not about(P + 'weak'), 'всплеск — от 400 просмотров: 461 да, 220 нет')
# 22.12: первые часы обычные, а за сутки ×44 и шортс ×3,6 — раньше обо всём этом молчали
T0 = ep(P + 'boom24', 1450, {'yt_shorts': {'s1': 'BoomShort'}, 'shorts': [{'name': 's1', 'title': 'Мост и ракета'}]})
early(P + 'boom24', 'youtube', ((60, 58), (180, 150), (360, 300), (1440, 3247)))
early(P + 'boom24', 'youtube_short', ((60, 200), (180, 190), (360, 290), (1440, 3000)), 's1')
peers.rule_rise_fall(dirs, NOW, {}, 'main')
check(not about(P + 'boom24'), 'правило первых часов через сутки молчит — совет «сейчас самое время» опоздал бы')
peers.rule_wave(dirs, NOW, {}, 'main')
one = (about(P + 'boom24') or [''])[0]
check(len(about(P + 'boom24')) == 1 and 'Выпуск взлетел: 3247 просмотров за сутки' in one and 'Шортс «Мост и ракета» выстрелил: 3000 просмотров за 24 ч' in one
      and 'BoomShort/edit' in one, 'через сутки: взлёт выпуска и шортс (с названием и ссылкой) — одним сообщением')
peers.rule_wave(dirs, NOW + dt.timedelta(minutes=5), {}, 'main')
check(len(about(P + 'boom24')) == 1, 'и один раз')
T0 = ep(P + 'calm24', 1450)
early(P + 'calm24', 'youtube', ((60, 70), (180, 170), (360, 280), (1440, 1200)))
peers.rule_wave(dirs, NOW, {}, 'main')
check(not about(P + 'calm24'), '×2 за сутки — не взлёт, тишина')
# ошибка в одном правиле: найденное другими уходит, а ошибка видна в общем отчёте
T0 = ep(P + 'err', 130)
early(P + 'err', 'facebook', ((60, 900), (125, 1500)))
keep, peers.rule_day_rise = peers.rule_day_rise, lambda *a, **k: 1 / 0
try:
    peers.rule_wave(dirs, NOW, {}, 'main')
    seen = ''
except RuntimeError as ex:
    seen = str(ex)
peers.rule_day_rise = keep
check('division by zero' in seen and len(about(P + 'err')) == 1, 'сломалось одно правило — остальные сработали, ошибка названа')
# 18.12: «×912 к обычному шортсу» при медиане 1 — вместо кратности честное «обычно около N»
check(peers.vs_usual({'x': 912, 'med': 1.0, 'ratio': 912.0}, 'шортс', 'шортсу') == 'а обычно шортс к этому времени набирает около 1'
      and peers.vs_usual({'x': 330, 'med': 60.0, 'ratio': 5.5}, 'шортс', 'шортсу') == '×5,5 к обычному шортсу' and peers.vs_usual({'x': 3247, 'med': 75.0, 'ratio': 43.29}) == '×43 к обычному',
      'кратность только при медиане ≥ 10, иначе «а обычно … около N»')

# ---------- 5. «только запись»: итог суток, отписки, стоимость ----------
before = len(outbox())
t = ep(P + 'day', 1500)
for a, v in ((360, 2600), (1440, 6000), (1490, 6100)):
    peers.note(P + 'day', 'youtube', v, now=t + dt.timedelta(minutes=a))
peers.rule_day_total(dirs, NOW, {}, 'main')
today = NOW.astimezone(alerts.TZ).date()
db.x("INSERT INTO studio_followers (workspace_id, day, direction_id, platform, followers) VALUES ('main', %s, %s, 'youtube', 50), ('main', %s, %s, 'youtube', 47)",
     (today - dt.timedelta(days=1), D, today, D))
peers.rule_unsubs(dirs, NOW, {}, 'main')
for i in range(8):
    db.x("INSERT INTO studio_costs (execution_id, node, run_index, episode_id, usd, at) VALUES (%s, 'n', 0, %s, 0.8, now())", (f'x{i}', f'{P}p{i}'))
db.x("INSERT INTO studio_costs (execution_id, node, run_index, episode_id, usd, at) VALUES ('xd', 'n', 0, %s, 2.5, now())", (P + 'day',))
peers.rule_cost(dirs, NOW, {}, 'main')
rules = {r['rule'] for r in db.q('SELECT rule FROM studio_alerts WHERE direction_id = %s AND NOT urgent', (D,))}
check({'day_total', 'unsubs', 'cost_high'} <= rules and len(outbox()) == before,
      'итог суток (×10), отписки (50 → 47), стоимость ($2,5 против $0,8) — записаны, в Telegram не пошли')
db.x("DELETE FROM studio_costs WHERE episode_id LIKE %s", (P + '%',))

# ---------- 6. страница выпуска и месячный пакет ----------
v = peers.vs_peers(P + 'rise')
yt = (v or {}).get('platforms', {}).get('youtube', {}).get('ages', {})
check(yt.get('h1', {}).get('ratio') and yt['h1']['ratio'] >= 3.5 and yt['h1']['n'] >= 8 and 'h3' not in yt,
      f"«Против ровесников»: 1 ч ×{yt.get('h1', {}).get('ratio')} из {yt.get('h1', {}).get('n')}; 3 ч ещё не наступило")
pf = peers.pack_fields(P + 'day')
check(pf.get('yt_h24_views') == 6000 and pf.get('yt_h24_x') and pf['yt_h24_x'] > 9, f"в месячный пакет: yt_h24_views {pf.get('yt_h24_views')}, ×{pf.get('yt_h24_x')}")
check(peers.vs_peers(P + 'nothing') is None, 'нет замеров — None (страница выпуска без строки)')
res = alerts.run_once(NOW + dt.timedelta(minutes=10))
check(all(not str(v).startswith('ошибка') for v in res.values()) and '4/5 взлёт и провал' in res, 'run_once: правила шага 2 в общем цикле, без ошибок')

clean()
db.x('DELETE FROM studio_directions WHERE id = %s', (D,))
print('\nИТОГ:', 'всё ОК' if not fails else f'ошибок {fails}')
sys.exit(1 if fails else 0)
