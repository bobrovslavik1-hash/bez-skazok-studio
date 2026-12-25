"""Вторая копия на Google Диске (studio/app/gdrive.py, 18.12, Главный план 4.2, Б2) на настоящей Postgres, Диск — выдуманный.
1) Поколения 7/4/6: 200 дней подряд → 14 наборов (7 дней + 2 недели + 5 месяцев); пропуски дней; один день.
2) plan(): до 05:00 по Софии — ждём; потом набор дня: база + процессы n8n (+ секреты и ключ, когда ключ есть) + опись;
   без ключа — пометка «ключ копий не создан»; повторный plan() в тот же день — тот же набор (копия базы не делается заново).
3) file(): байты = SHA-256 из плана; чужой номер — отказ.
4) report(): Диск вернул те же размер и SHA-256 → сверено; другая сумма / нет файла / не загрузился → ошибка, ничего не убираем;
   нет SHA-256, есть MD5 — сверяем по MD5. Уборка: лишние наборы по поколениям и дубли этого дня; чужие файлы (без bsk=copy) — никогда;
   больше 60 за раз — не убираем. После сверки plan() — «уже сделано».
5) status() и hostbackup.status()['second_place']; правило алертов 16: молчит до первой сверки; нет сверенной 31 ч — сообщение.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=ci_gdrive python3 studio/tests/gdrive_check.py"""
import datetime as dt
import gzip
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import alerts, config, db, gdrive as gd, hostbackup as hb  # noqa: E402

fails = 0


def check(cond, msg):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg)
    fails += 0 if cond else 1


PG = dict(host=os.environ.get('PGHOST', '/tmp'), port=os.environ.get('PGPORT', '54329'), user=os.environ.get('PGUSER', 'postgres'),
          db=os.environ.get('PGDATABASE', 'ci_gdrive'))
config.DB_DSN = 'host=%s port=%s user=%s dbname=%s' % (PG['host'], PG['port'], PG['user'], PG['db'])
db.init()
db.x("DELETE FROM studio_settings WHERE key IN (%s, %s, %s, %s)", (gd.STATE, gd.PENDING, hb.KEY, hb.RUN))
db.x("DROP TABLE IF EXISTS studio_host_backups")
hb._READY = False
UTC = dt.timezone.utc

# 1) поколения
end = dt.date(2026, 12, 18)
days = [end - dt.timedelta(days=i) for i in range(200)]
k = gd.keep_days(days)
want = {'2026-12-%02d' % d for d in range(12, 19)} | {'2026-12-06', '2026-11-29', '2026-11-30', '2026-10-31', '2026-09-30', '2026-08-31', '2026-07-31'}
check(k == want, f'200 дней → {len(k)} наборов: 7 последних дней + недели 06.12, 29.11 + месяцы 30.11…31.07')
k = gd.keep_days(['2026-12-18', '2026-12-10', '2026-11-02', '2026-06-01', '2025-01-01'])
check(k == {'2026-12-18', '2026-12-10', '2026-11-02', '2026-06-01', '2025-01-01'}, 'мало наборов с пропусками — все остаются (7 последних)')
k = gd.keep_days([end - dt.timedelta(days=i) for i in range(10)] + [dt.date(2026, m, 15) for m in range(1, 9)])
check(k == {'2026-12-%02d' % d for d in range(12, 19)} | {'2026-08-15', '2026-07-15', '2026-06-15', '2026-05-15', '2026-04-15'},
      f'10 свежих + 15-е число января–августа → 12 наборов: 7 дней, недели и месяцы; январь–март и 09–11.12 уходят ({len(k)})')
check(gd.keep_days(['2026-12-18']) == {'2026-12-18'}, 'один набор — остаётся')

# 2) план
WF = json.dumps([{'name': 'К5', 'active': True, 'nodes': [{}, {}]}, {'name': 'К3', 'active': False, 'nodes': [{}]}]).encode()
night = dt.datetime(2026, 12, 18, 1, 30, tzinfo=UTC)     # 03:30 по Софии
morning = dt.datetime(2026, 12, 18, 4, 0, tzinfo=UTC)    # 06:00 по Софии
p = gd.plan(night)
check(p['todo'] is False and '05:00' in p['why'], 'до 05:00 по Софии — ждём ночные копии')
hb.put('workflows', gzip.compress(WF))
import importlib.util  # noqa: E402
_s = importlib.util.spec_from_file_location('hosthb', os.path.join(HERE, '..', '..', 'deploy', 'hostbackup.py'))
_h = importlib.util.module_from_spec(_s)
_s.loader.exec_module(_h)
CODE = _h.code_archive(os.path.join(HERE, '..', '..'))
hb.put('code', CODE)
db.x("UPDATE studio_host_backups SET created_at = %s", (morning - dt.timedelta(hours=2),))
p = gd.plan(morning)
kinds = [i['item'] for i in p['items']]
check(p['todo'] and kinds == ['db', 'workflows', 'code', 'manifest'], f'набор без ключа: база + процессы + код + опись ({kinds})')
check(any('ключ копий не создан' in n for n in p['notes']), 'без ключа — пометка «ключ копий не создан»')
check(p['folder_name'] == gd.FOLDER_NAME and p['folder_id'] is None and all(i['app']['day'] == '2026-12-18' and i['app']['bsk'] == 'copy' for i in p['items']),
      'папка «Без сказок — копии сервера», у файлов метки bsk=copy и день набора')
n_db = db.q1("SELECT count(*) AS n FROM studio_host_backups WHERE kind = 'db'")['n']
p2 = gd.plan(morning + dt.timedelta(hours=1))
check(p2['items'] == p['items'] and n_db == 1 and db.q1("SELECT count(*) AS n FROM studio_host_backups WHERE kind = 'db'")['n'] == 1,
      'повторный план в тот же день — тот же набор, копия базы не делается заново')

# 3) файлы
PW = 'кот ест суп 2026 вечером'
hb.create_key(PW, 'test')
db.x("DELETE FROM studio_settings WHERE key = %s", (gd.PENDING,))
p = gd.plan(morning)
kinds = [i['item'] for i in p['items']]
check(kinds == ['db', 'workflows', 'code', 'key', 'manifest'], f'ключ создан — в наборе и ключ копий ({kinds})')
codename, codebody = gd.file(p['items'][2]['id'])
check(codename.startswith('bez-skazok-code_') and codename.endswith('.tar.gz') and codebody == CODE, 'код в наборе — тот же архив, что сделал сервер')
for it in p['items']:
    name, body = gd.file(it['id'])
    if hashlib.sha256(body).hexdigest() != it['sha256'] or len(body) != it['bytes'] or name != it['name']:
        check(False, f'file({it["id"]}) не сходится с планом')
check(True, 'file(): у каждого файла байты, размер и имя — как в плане')
dbname, dbbody = gd.file(p['items'][0]['id'])
check(dbname == 'bez-skazok-db_2026-12-18.json.gz' and json.loads(gzip.decompress(dbbody))['format'] == 'bez-skazok-backup', 'копия базы — настоящая (.json.gz, формат копии)')
man = json.loads(gd.file('manifest')[1])
check(man['day'] == '2026-12-18' and len(man['files']) == 4 and 'RUNBOOK' in man['how_to'], 'опись: день, 4 файла с суммами, как восстановить')
try:
    gd.file('999999')
    check(False, 'чужой номер должен быть отказом')
except gd.DriveError:
    check(True, 'чужой номер файла — отказ')


# 4) сверка и уборка
def drive_file(it, did, **over):
    return {'id': did, 'name': it['name'], 'size': str(it['bytes']), 'sha256Checksum': it['sha256'], 'md5Checksum': it['md5'] if 'md5' in it else '',
            'appProperties': dict(it['app']), **over}


pend = db.get_setting(gd.PENDING)
items = pend['items']
up = [{'item_id': it['id'], 'drive_id': 'D' + it['id']} for it in items]
listing = [drive_file(it, 'D' + it['id']) for it in items]
bad = [dict(f) for f in listing]
bad[0]['sha256Checksum'] = '0' * 64
r = gd.report({'day': '2026-12-18', 'folder_id': 'F1', 'uploaded': up, 'listing': bad}, morning)
check(not r['ok'] and r['delete'] == [] and 'SHA-256' in r['errors'][0], 'SHA-256 не сошлась — ошибка, ничего не убираем')
r = gd.report({'day': '2026-12-18', 'folder_id': 'F1', 'uploaded': up[1:], 'listing': listing}, morning)
check(not r['ok'] and 'не загрузился' in r['errors'][0], 'файл не загрузился — ошибка')
check(gd.plan(morning)['todo'], 'после неудачной сверки план снова «надо»')
nosha = [dict(f, sha256Checksum='') for f in listing]
r = gd.report({'day': '2026-12-18', 'folder_id': 'F1', 'uploaded': up, 'listing': nosha}, morning)
check(r['ok'], 'Диск не дал SHA-256 — сверка по MD5')
up_names = [{'name': it['name'], 'drive_id': 'D' + it['id']} for it in items]
r = gd.report({'day': '2026-12-18', 'folder_id': 'F1', 'uploaded': up_names, 'listing': listing}, morning)
check(r['ok'], 'загруженные по имени файла (без item_id) — тоже сверяются')
# старые наборы, дубль этого дня и чужой файл
old = []
for i in range(1, 40):
    d = (end - dt.timedelta(days=i)).isoformat()
    old.append({'id': f'O{i}', 'name': f'bez-skazok-db_{d}.json.gz', 'size': '10', 'appProperties': {'bsk': 'copy', 'day': d, 'item': 'db'}})
dup = drive_file(items[0], 'DUP')
alien = {'id': 'ALIEN', 'name': 'что-то своё.pdf', 'size': '5', 'appProperties': {}}
folder = {'id': 'FOLD', 'name': gd.FOLDER_NAME, 'appProperties': {'bsk': 'folder'}}
r = gd.report({'day': '2026-12-18', 'folder_id': 'F1', 'uploaded': up, 'listing': listing + old + [dup, alien, folder]}, morning)
keep = gd.keep_days([end - dt.timedelta(days=i) for i in range(40)])
should = {f['id'] for f in old if f['appProperties']['day'] not in keep} | {'DUP'}
check(r['ok'] and set(r['delete']) == should, f'уборка: лишние наборы по 7/4/6 ({len(should) - 1}) + дубль этого дня')
check('ALIEN' not in r['delete'] and 'FOLD' not in r['delete'] and not any(x.startswith('D') and x != 'DUP' for x in r['delete']),
      'чужие файлы, папка и свежий набор не убираются')
many = [{'id': f'M{i}', 'name': 'x', 'size': '1', 'appProperties': {'bsk': 'copy', 'day': (end - dt.timedelta(days=400 + i)).isoformat(), 'item': 'db'}}
        for i in range(70)]
db.x("DELETE FROM studio_settings WHERE key = %s", (gd.STATE,))
r = gd.report({'day': '2026-12-18', 'folder_id': 'F1', 'uploaded': up, 'listing': listing + many}, morning)
check(r['delete'] == [] and any('больше 60' in e for e in r['errors']), 'убрать больше 60 за раз — не убираем, ошибка')
r = gd.report({'day': '2026-12-18', 'folder_id': 'F1', 'uploaded': up, 'listing': listing + old}, morning)
check(r['ok'] and gd.plan(morning + dt.timedelta(hours=2))['todo'] is False, 'сверено — до завтра план «уже сделано»')
gd.deleted(r['delete'], morning)
s = gd.status()
check(s['folder_id'] == 'F1' and 'drive.google.com/drive/folders/F1' in s['folder_url'] and s['last']['ok'] and s['last']['deleted'] == len(r['delete'])
      and s['last_ok']['files'] == 5, 'status: папка, ссылка, последний набор сверен, сколько убрано')
check((hb.status()['second_place'] or {}).get('folder_id') == 'F1', 'backup_check → host_copies.second_place = Google Диск')
check(gd.plan(dt.datetime(2026, 12, 19, 4, 0, tzinfo=UTC))['todo'], 'на следующий день — новый набор')

# 5) правило алертов 16
c = alerts.cfg()
db.x("DELETE FROM studio_alerts") if db.table_exists('studio_alerts') else None
st = db.get_setting(gd.STATE)
db.x("DELETE FROM studio_settings WHERE key = %s", (gd.STATE,))
check(alerts.rule_copies({'news'}, morning + dt.timedelta(hours=40), c, config.WORKSPACE) == 0, 'правило 16 молчит, пока на Диске ни разу не сверилось')
db.set_setting(gd.STATE, st)
alerts.rule_copies({'news'}, morning + dt.timedelta(hours=6), c, config.WORKSPACE)
check(not db.q("SELECT 1 FROM studio_alerts WHERE key = 'stale:gdrive'"), 'сверено 6 ч назад — молчит')
alerts.rule_copies({'news'}, morning + dt.timedelta(hours=31), c, config.WORKSPACE)
t = db.q("SELECT text FROM studio_alerts WHERE key = 'stale:gdrive'")
check(len(t) == 1 and 'Google Диск' in t[0]['text'], 'нет сверенной копии на Диске 31 ч — сообщение')

print('\nВсё ОК' if not fails else f'\nОшибок: {fails}')
sys.exit(1 if fails else 0)
