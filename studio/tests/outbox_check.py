"""В Telegram — только то, где нужен Алекс (26.12, задача 90; studio/app/outbox.py): триггер базы на studio_outbox — на Postgres.
Тексты — такие, какие приходили 13–26.12. Проверяем: мусор помечен тихим и отправщик n8n его не видит; нужное уходит; репетиции Claude — тихо, живой монтаж —
нет; «Присылать всё подряд»; сломанный разбор пропускает; API и счёт; ложная тревога про порт часов; ночная копия после дневного запуска.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/outbox_check.py"""
import importlib.util
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = pathlib.Path(HERE).parents[1]
sys.path.insert(0, os.path.join(HERE, '..'))
from app import config, db  # noqa: E402

config.DB_DSN = config.DB_DSN or 'host=%s port=%s user=%s dbname=%s' % (os.environ.get('PGHOST', '/tmp'), os.environ.get('PGPORT', '54329'),
                                                                         os.environ.get('PGUSER', 'postgres'), os.environ.get('PGDATABASE', 'studio'))
db.init()
from psycopg.types.json import Jsonb  # noqa: E402
from app import outbox, sources  # noqa: E402

fails, ws = 0, config.WORKSPACE


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)[:900]) if extra and not cond else ''))
    fails += 0 if cond else 1


db.x((ROOT / 'worker' / 'schema.sql').read_text('utf-8'))
db.x('DELETE FROM studio_outbox')
db.x("DELETE FROM studio_settings WHERE key = 'tg:all'")
outbox.ensure()
outbox.ensure()      # второй раз — без ошибки
sender = next(n for n in json.loads(next((ROOT / 'n8n' / 'живые').glob('*ebYyKz1YbyYeV4ir.json')).read_text('utf-8'))['nodes'] if n['name'] == 'Новые сообщения')['parameters']['query']


def went(kind, text) -> bool:
    """Ушло бы в Telegram? — настоящим запросом отправщика n8n."""
    db.notify(text, kind)
    return [r['text'] for r in db.q(sender)] == [text]


QUIET = [
    ('source', '📡 Источник «Медведев» молчит больше 3 суток. Проверь его в Студии → Источники или выключи.'),
    ('source', '📡 Источник «Politico Europe» не открывается уже 153 раз подряд: Сайт не пускает (403). Проверь его в Студии → Источники или выключи.'),
    ('deploy', '✅ Студия обновлена: Монтаж: конец прошлой фразы — не дубль'), ('deploy', '✅ Сервер монтажа обновлён: Слух'), ('deploy', '✅ Docker на сервере обновлён: 29.10.0 → 29.10.2, всё поднялось.'),
    ('deploy', '⛔ Новый код abc1234 на сервер не пошёл: тесты красные. Работает прежний. Claude посмотрит.'),
    ('precheck', '✅ Вставки к записи проверены: 28 из 28 в порядке.\n«Выпуск» — можно записывать.'), ('precheck', '⚠️ Проверка вставок до записи: убрал 2 из 19\n«Выпуск»\n• №13 — не тот человек'),
    ('episode', '🔧 Починил вставки до записи «Выпуск»: 2 из 2\n• №13 — фото не подошло — скрин статьи'), ('episode', '🗂 Фото-повторы: №4 уже стояли в прошлых выпусках — вместо них скрины статей.'),
    ('episode', '📱 КОРОТКИЙ · вставки готовы не все · short-20261225-1359-l3z\n🖼 15 из 16'), ('episode', '📱 Короткие новости: вставки 9:16 готовы до записи · short-20261222-1439-y5x\n🖼 16 из 16'),
    ('episode', '🎛 Из Студии: «Выпуск» — отправил на публикацию, начнётся в течение минуты.'), ('episode', '🔁 Из Студии: пересоберу «Выпуск» — запись заново пройдёт монтаж в течение 2 минут.'),
    ('episode', '🎛 Монтажный стол: пересобираю «Выпуск» с правками.'), ('episode', '🗓 «Выпуск» выйдет на YouTube 27.12 18:00 (по времени Студии). Отменить — на странице выпуска.'),
    ('episode', '🔁 Монтаж споткнулся о временный сбой внешнего сервиса (запись тут ни при чём): news-20261225-1500-ri2q\nПересобираю сам.'), ('episode', '🔎 План монтажа: код и n8n посчитали по-разному — news-1.'),
    ('episode', '✅ «Без сказок — новости»: план монтажа теперь считает код сервера, а не n8n — 5 записей подряд.'), ('episode', '🎬 Живое видео «Выпуск»: не вышло — нет роликов. Вставки остались как были.'),
    ('security', '🛡 Неделя на сервере: попыток подобрать пароль SSH — 3251 с 340 адресов.'),
    ('alert', '⚡ Шортс выстрелил: «Выпуск», шортс short_2 — 390 просмотров за 1 ч.'), ('alert', '🔥 Всплеск в Threads: «Выпуск» — 1404 просмотров за 1 ч.'), ('alert', '📣 «Выпуск»\n\n⚡ Шортс выстрелил\n\n🔥 Всплеск в Facebook'),
    ('n8n_error', '🚨 Сбой: К8 · 📊 Статистика YouTube (каждый час) · узел «YouTube»\nОшибка: 503'), ('n8n_error', '🚨 Сбой: Студия · 🔑 Проверка входа YouTube · узел «X»\nОшибка: DNS'),
    ('n8n_error', '🚨 Сбой: К4 · ✅ Проверка вставок до записи · узел «Claude смотрит»\nОшибка: 529'),
]
LOUD = [
    ('episode', '📱 КОРОТКИЙ · снимай вертикально · 3 минуты\nСценарий готов: «Выпуск»'), ('episode', '📱 Короткие: запись получена — IMG_1.mov\nМонтирую, превью пришлю (обычно 6–15 мин).'),
    ('episode', '📱 Короткие новости: превью готово · short_day-20261226-1500-abcd\n⏱ 2:50'), ('episode', '⚠️ Длина мимо 2:50 ± 5 с — проверь перед публикацией\n📱 Короткие новости: превью готово · short_day-20261226-1500-abcd'),
    ('episode', '⚠️ Короткие: монтаж упал — IMG_1.mov\nОшибка: монтаж'), ('episode', '⚠️ Монтаж упал: news-20261225-1500-ri2q\nВыпуск помечен «Ошибка»'), ('episode', '✅ Короткие опубликованы · «Выпуск»'),
    ('episode', '✅ Монтажный стол: «Выпуск» пересобран с правками (3).'), ('episode', '⚠️ Монтажный стол: «Выпуск» не пересобрался — ошибка.'), ('episode', '🔁 Вставки переделаны: получилось 3 из 3.'),
    ('episode', '🗓 «Выпуск» не вышел по расписанию: выпуск сейчас «Отменён». Расписание снято.'), ('episode', '⛔ «Выпуск» не вышел по расписанию: проверка файла — нет звука.'),
    ('meta', '🚀 Выпуск\n📘 Facebook: опубликовано'), ('telegram', '✈️ Telegram: Выпуск\nопубликовано'), ('lead', '📩 Заявка · Без сказок · YouTube\nАнна +380'), ('report', '📊 Отчёт за декабрь'),
    ('balance', '⚠️ На балансе Claude осталось около $4.90 (порог $5).'), ('cover', '🖼 Обложка на YouTube не встала: без ответа.'), ('server', '⚠️ На сервере мало места'),
    ('alert', '⏰ 17:00 — выпуск не опубликован: превью «Выпуск» готово с 16:16.'), ('alert', '🔒 Шортсы ещё закрыты: 1 из 3 у «Выпуск».'), ('alert', '📣 «Выпуск»\n\n🔒 Закрыты шортсы: 1 из 3.\n\n🔥 Всплеск в Threads'),
    ('alert', '🔑 Скоро понадобится вход заново:\n• YouTube'), ('alert', '⚠️ Копия процессов n8n не делалась больше 30 ч.'),
    ('security', '🔐 Вход на сервер по SSH: root с 1.2.3.4'), ('security', '⚠️ На сервере открылся новый порт для интернета: tcp/4444 sh.'),
    ('deploy', '⏸ На GitHub новый код без подписи: abc1234 «x» (кто-то).'), ('deploy', '↩️ Возвращаю прошлый код: abc1234'),
    ('n8n_error', '🚨 Сбой: К3 · 📝 Сценарий (под-процесс) · узел «Opus: сценарий»\nОшибка: 529'), ('n8n_error', '🚨 Сбой: КН3 · 📱 Монтаж коротких новостей (папка → превью) · узел «X»\nОшибка: y'),
    (None, 'Просто сообщение'),
]
bad = [t[:60] for k, t in QUIET if went(k, t)]
check(not bad, f'мусор не уходит ({len(QUIET)} видов)', bad)
bad = [t[:60] for k, t in LOUD if not went(k, t)]
check(not bad, f'нужное уходит ({len(LOUD)} видов)', bad)
n = db.q1('SELECT count(*) FILTER (WHERE quiet)::int AS q, count(*) FILTER (WHERE sent_at IS NULL)::int AS w, count(*)::int AS n FROM studio_outbox')
check(n == {'q': len(QUIET), 'w': 0, 'n': len(QUIET) + len(LOUD)}, 'тихие записаны и помечены, очередь пуста', n)
v = outbox.view(200, ws)
check(len(v['items']) == len(QUIET) and all(x['what'] and x['what'] != 'репетиция Claude' for x in v['items']) and v['week'] == {'quiet': len(QUIET), 'sent': len(LOUD)} and not v['all'],
      'в Студии видно каждое тихое и почему', [x for x in v['items'] if not x['what'] or x['what'] == 'репетиция Claude'])

# ---------- репетиции Claude ----------
db.x("DELETE FROM k_episodes WHERE id LIKE 'q90%%' OR id LIKE 'short_day-20261224-18%%'")
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, script) VALUES ('q90-reh', 'short_day', 'sources', 'cancelled', %s)", (Jsonb({'v': {'rehearsal': {'from': 'x'}}}),))
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, meta) VALUES ('short_day-20261224-1819-vclp', 'short_day', 'vrec', 'cancelled', %s)", (Jsonb({'script_id': 'q90-reh'}),))
check(not went('episode', '📱 Короткие: запись получена — РЕПЕТИЦИЯ short-20261224-1609-reh.mov\nМонтирую') and not went('episode', '⚠️ Длина мимо 2:50 ± 5 с — проверь перед публикацией\n📱 Короткие новости: превью готово · short_day-20261224-1819-vclp\n⏱ 3:06'),
      'репетиция Claude — ни «запись получена», ни «превью готово»')
check(outbox.view(1, ws)['items'][0]['what'] == 'репетиция Claude', 'в Студии — «репетиция Claude»', outbox.view(1, ws))
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, script) VALUES ('q90-try', 'short_day', 'sources', 'cancelled', %s)", (Jsonb({'v': {'rehearsal': True, 'try': ['fx_scenes']}}),))
db.x("INSERT INTO k_episodes (id, direction_id, mode, status, meta) VALUES ('short_day-20261224-1830-abcd', 'short_day', 'vrec', 'cancelled', %s)", (Jsonb({'script_id': 'q90-try'}),))
check(went('episode', '📱 Короткие новости: превью готово · short_day-20261224-1830-abcd\n⏱ 2:50') and not went('episode', '📱 Короткие: запись получена · short_day-20261224-1830-abcd'),
      'проба нового («with_») — Алекс получает превью, и только его')

# ---------- источники: настоящая тревога сбора ----------
db.x("DELETE FROM studio_sources WHERE url = 'q90'")
sid = db.q1("INSERT INTO studio_sources (workspace_id, direction_id, type, url, name, enabled, fails, last_error, created_at) VALUES (%s, 'news', 'telegram', 'q90', 'Проба', TRUE, 50, 'закрыт', now() - interval '9 days') RETURNING id", (ws,))['id']
sources._alerts([sid])
r = db.q1('SELECT text, quiet FROM studio_outbox ORDER BY id DESC LIMIT 1')
check('Проба' in r['text'] and r['quiet'] and not db.q(sender), 'сбор ленты: тревога записана, в Telegram не идёт', r)
db.x('DELETE FROM studio_sources WHERE id = %s', (sid,))

# ---------- «Присылать всё подряд» и сломанный разбор ----------
check(outbox.set_all(True, 'alex', ws)['all'] and went('source', '📡 Источник «A» молчит больше 3 суток.'), '«Присылать всё подряд» — как раньше')
check(not outbox.set_all(False, 'alex', ws)['all'] and not went('source', '📡 Источник «B» молчит больше 3 суток.'), 'выключил — снова только важное')
db.x('ALTER TABLE studio_settings RENAME TO studio_settings_x')
try:
    check(went('source', '📡 Источник «C» молчит больше 3 суток.'), 'разбор сломался — сообщение не пропало, пришло')
finally:
    db.x('ALTER TABLE studio_settings_x RENAME TO studio_settings')
check(all(re.compile(p) and re.compile(x) for _, p, x, _ in outbox.QUIET) and len({(k, p) for k, p, _, _ in outbox.QUIET}) == len(outbox.QUIET), 'правила разбираются, повторов нет')

# ---------- API ----------
from fastapi.testclient import TestClient  # noqa: E402
from app import auth, main  # noqa: E402
api = main.app.inner
api.dependency_overrides[auth.current_user] = lambda: {'login': 'alex', 'workspace_id': ws, 'role': 'owner'}
cl = TestClient(api)
check(cl.get('/api/outbox').json()['week']['quiet'] >= len(QUIET) and cl.post('/api/outbox', json={'all': True}, headers={'x-studio': '1'}).json()['all'] is True
      and cl.post('/api/outbox', json={'all': False}, headers={'x-studio': '1'}).json()['all'] is False and cl.post('/api/outbox', json={'all': True}).status_code == 403, 'кнопка в «Общих настройках»')
api.dependency_overrides[auth.current_user] = lambda: {'login': 'x', 'workspace_id': ws, 'role': 'editor'}
check(cl.post('/api/outbox', json={'all': True}, headers={'x-studio': '1'}).status_code == 403, 'не владелец — не меняет')

# ---------- причины ложных тревог ----------
sp = importlib.util.spec_from_file_location('sw', ROOT / 'deploy' / 'security_watch.py')
sw = importlib.util.module_from_spec(sp)
sp.loader.exec_module(sw)
check(sw.own_client('udp/52027 systemd-timesyn') and sw.own_client('udp/68 systemd-network') and not sw.own_client('tcp/52027 systemd-timesyn') and not sw.own_client('udp/4444 sh') and not sw.own_client('udp/53 ?'),
      'часы сервера — не «новый порт», чужая программа — по-прежнему тревога')
line = next(s for s in (ROOT / 'deploy' / 'update.sh').read_text('utf-8').split('\n') if '= 03 ]' in s and 'HBDUE' in s)
with tempfile.TemporaryDirectory() as tmp:
    mark = os.path.join(tmp, 'hb')

    def due(hour, ago_h):
        open(mark, 'w').close()
        os.utime(mark, (time.time() - ago_h * 3600,) * 2)
        sh = 'HBDUE=""; HB=%s; date() { if [ "$1" = "+%%H" ]; then echo %s; else command date "$@"; fi; }\n%s\necho "[$HBDUE]"' % (mark, hour, line)
        return subprocess.run(['bash', '-c', sh], capture_output=True, text=True).stdout.strip() == '[1]'
    check(due('03', 24) and due('03', 16) and not due('03', 0.1) and not due('10', 30), 'ночная копия — каждую ночь, даже если днём была внеочередная; второй раз за час — нет',
          [due('03', 24), due('03', 16), due('03', 0.1), due('10', 30)])

print('\nИтог:', 'всё в порядке' if not fails else f'ошибок {fails}')
sys.exit(1 if fails else 0)
