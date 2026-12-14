"""Ремонт вставок до записи (studio/app/insfix.py, 14.12, задача 47) на настоящей Postgres, сервер монтажа — подставной.
Сценарий «ждёт запись» с пятью сломанными вставками, как 14.12: скрин поста t.me (fail), архивное фото Wikimedia (fail, «поиск
занят»), фото источника «не тот человек» (bad, проверка до записи), фото источника не скачалось (fail), карточка (fail — не наш
случай). Ждём: первые четыре починены (скрин ещё раз, Wikimedia по wm_query, вместо фото — скрин статьи), вид и пометка «замена»
записаны, карточка не тронута; второй проход ничего не делает; сервер упал — вставка остаётся «fail» и больше не трогается;
записанный сценарий (status used) и выключенный переключатель — мимо; в Telegram одно сообщение на сценарий.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/insfix_check.py"""
import importlib.util
import os

HERE = os.path.dirname(os.path.abspath(__file__))
spec_ = importlib.util.spec_from_file_location('live_check', os.path.join(HERE, 'live_check.py'))
lc = importlib.util.module_from_spec(spec_)
spec_.loader.exec_module(lc)   # заглушки пакетов и база через psql — как в live_check
from studio.app import config, db, insfix  # noqa: E402

psql, check = lc.psql, lc.check
config.WORKER_KEY = 'x'
CALLS, NOTES = [], []
db.notify = lambda text, kind='info', ws=None: NOTES.append(text)
fail = {'on': False}


def fake_worker(path, body, timeout=150):
    CALLS.append((path, body))
    if fail['on']:
        raise RuntimeError('сервер монтажа: 502')
    if path == '/download':
        assert body.get('wm_query') and not body.get('url')
        return {'path': '/data/media/%s/inserts/%s.jpg' % (body['episode_id'], body['name']), 'credit': 'Фото: Kremlin.ru / Wikimedia Commons, CC BY 4.0'}
    return {'path': '/data/media/%s/inserts/%s.png' % (body['episode_id'], body['name']), 'credit': 'Скриншот: ' + body['url'].split('/')[2],
            'captured_at': '2026-12-14T13:00:00+00:00'}


insfix._worker = fake_worker
psql("DELETE FROM k_inserts WHERE episode_id LIKE 'fx-%'; DELETE FROM k_episodes WHERE id LIKE 'fx-%'")
psql("INSERT INTO studio_directions (workspace_id, id, name) VALUES ('main', 'news', 'Новости') ON CONFLICT DO NOTHING")
psql("UPDATE studio_directions SET fx_insert_fix = 'TRUE' WHERE id = 'news'")
psql("""INSERT INTO k_episodes (id, direction_id, status, script, created_at) VALUES
 ('fx-s1', 'news', 'inserts_ready', '{"title": "Дрон убил учительницу"}', now() - interval '1 hour'),
 ('fx-old', 'news', 'used', '{"title": "Записанный"}', now() - interval '1 hour')""")
psql("""INSERT INTO k_inserts (episode_id, marker, kind, spec, path, status, note) VALUES
 ('fx-s1', '6', 'screenshot', '{"url": "https://t.me/hromadske_ua/92526", "query": "Украинская правда, ASTRA, hromadske.", "source": "hromadske"}', '', 'fail', '500 - таймаут'),
 ('fx-s1', '18', 'wikimedia', '{"url": "", "query": "NASAMS launcher"}', '', 'fail', '500 - нет адреса'),
 ('fx-s1', '29', 'source_media', '{"url": "https://www.ukrinform.ua/rubric-polytics/1", "query": "спикера Еврокомиссии Олоф Гилл.", "precheck": "bad"}', '/x/ins_29.jpg', 'bad', 'Проверка до записи: на кадре фон дер Ляйен'),
 ('fx-s1', '43', 'source_media', '{"url": "https://agents.media/x", "query": "Агентство, Медуза и Медиазона."}', '', 'fail', 'не скачалось'),
 ('fx-s1', '50', 'card', '{"url": ""}', '', 'fail', 'не нарисовалась'),
 ('fx-s1', '51', 'quote', '{}', '/x/ins_51.mp4', 'ok', ''),
 ('fx-old', '7', 'screenshot', '{"url": "https://example.org/a", "query": "x"}', '', 'fail', 'таймаут')""")

done = insfix.run_once()
rows = {r['marker']: r for r in db.q("SELECT marker, kind, status, path, note, spec FROM k_inserts WHERE episode_id = 'fx-s1'")}
check(len(done) == 4 and all(x['ok'] for x in done), 'починено 4 из 4 наших случаев: %s' % [x['marker'] for x in done])
check(rows['6']['status'] == 'ok' and rows['6']['kind'] == 'screenshot' and rows['6']['path'].endswith('ins_6_fix.png'), 'скрин поста — со второго захода')
check(rows['18']['status'] == 'ok' and rows['18']['kind'] == 'wikimedia' and 'Kremlin.ru' in rows['18']['note'], 'Wikimedia — фото и подпись')
check(rows['29']['status'] == 'ok' and rows['29']['kind'] == 'screenshot' and rows['29']['spec']['fix']['from'] == 'source_media'
      and rows['29']['spec']['fix']['status_was'] == 'bad' and 'не подошло' in rows['29']['spec']['fix']['what'], '«не то» фото → скрин статьи, отметка замены')
check(rows['43']['status'] == 'ok' and rows['43']['kind'] == 'screenshot', 'фото не скачалось → скрин статьи')
check(rows['50']['status'] == 'fail' and 'fix' not in (rows['50']['spec'] or {}), 'карточка — не наш случай, не тронута')
check(rows['51']['status'] == 'ok' and rows['51']['path'] == '/x/ins_51.mp4', 'целая вставка не тронута')
old = db.q1("SELECT status FROM k_inserts WHERE episode_id = 'fx-old' AND marker = '7'")
check(old['status'] == 'fail' and not any(b.get('episode_id') == 'fx-old' for _, b in CALLS), 'записанный сценарий — мимо')
check(len(NOTES) == 1 and 'Починил вставки до записи' in NOTES[0] and '4 из 4' in NOTES[0], 'одно сообщение в Telegram: ' + (NOTES[0].split('\n')[0] if NOTES else '—'))
n = len(CALLS)
check(insfix.run_once() == [] and len(CALLS) == n, 'второй проход ничего не делает')
# сервер упал: вставка остаётся fail, попытка записана, больше не трогаем
psql("""INSERT INTO k_inserts (episode_id, marker, kind, spec, path, status, note) VALUES
 ('fx-s1', '60', 'screenshot', '{"url": "https://pravda.com.ua/x", "query": "фраза"}', '', 'fail', 'таймаут')""")
fail['on'] = True
out = insfix.run_once()
r60 = db.q1("SELECT status, spec FROM k_inserts WHERE episode_id = 'fx-s1' AND marker = '60'")
check(out and not out[0]['ok'] and r60['status'] == 'fail' and r60['spec']['fix']['ok'] is False, 'сервер упал — остаётся fail, попытка записана')
fail['on'] = False
n = len(CALLS)
check(insfix.run_once() == [] and len(CALLS) == n, 'неудачную попытку не повторяем')
# выключен переключатель — мимо
psql("""INSERT INTO k_inserts (episode_id, marker, kind, spec, path, status, note) VALUES
 ('fx-s1', '61', 'wikimedia', '{"query": "Kremlin"}', '', 'fail', 'нет адреса')""")
psql("UPDATE studio_directions SET fx_insert_fix = 'FALSE' WHERE id = 'news'")
check(insfix.run_once() == [], 'переключатель выключен — ничего не чиним')
psql("UPDATE studio_directions SET fx_insert_fix = 'TRUE' WHERE id = 'news'")
psql("DELETE FROM k_inserts WHERE episode_id LIKE 'fx-%'; DELETE FROM k_episodes WHERE id LIKE 'fx-%'")
print("всё в порядке")
