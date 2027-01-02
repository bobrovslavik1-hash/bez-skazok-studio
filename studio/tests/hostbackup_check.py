"""Копии секретов и процессов n8n (studio/app/hostbackup.py, 18.12, Главный план 4.2) на настоящей Postgres.
1) Ключ копий: короткий пароль не принимается; ключ создаётся, повторно — только с replace; в базе нет ни пароля, ни
   закрытого ключа открытым текстом; файл ключа открывается паролем и не открывается чужим.
2) Хост: deploy/hostbackup.py --selftest; архив секретов собирается на выдуманной папке сервера (build_archive) →
   put('secrets') без ключа — отказ «ключ не создан» → с ключом — шифрует; в базе нет открытого текста секретов;
   испорченный архив и файлы, не сходящиеся с manifest, не принимаются; put('workflows') считает процессы.
3) plan(): ключ (один раз) + свежие копии; sent() убирает из плана; file() отдаёт байты; status() для MCP.
4) check_password(): пароль → ключ → последняя копия → файлы сходятся; неверный пароль — ошибка.
5) Расшифровка как на новой машине: main(['decrypt', ключ, копия]) с паролем → тот же архив.
6) Правило алертов 16: молчит без запуска хоста; копии нет 30 ч — сообщение; есть, но не ушла 6 ч — сообщение.
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=ci_hostbackup python3 studio/tests/hostbackup_check.py"""
import datetime as dt
import gzip
import importlib.util
import io
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import alerts, config, db, hostbackup as hb  # noqa: E402

fails = 0


def check(cond, msg):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg)
    fails += 0 if cond else 1


def raises(fn, text=''):
    try:
        fn()
    except hb.CopyError as e:
        return text in str(e)
    return False


PG = dict(host=os.environ.get('PGHOST', '/tmp'), port=os.environ.get('PGPORT', '54329'), user=os.environ.get('PGUSER', 'postgres'),
          db=os.environ.get('PGDATABASE', 'ci_hostbackup'))
config.DB_DSN = 'host=%s port=%s user=%s dbname=%s' % (PG['host'], PG['port'], PG['user'], PG['db'])
db.init()
db.x("CREATE TABLE IF NOT EXISTS studio_settings (workspace_id TEXT NOT NULL, key TEXT NOT NULL, value JSONB, updated_at TIMESTAMPTZ, "
     "PRIMARY KEY (workspace_id, key))")
db.x("CREATE TABLE IF NOT EXISTS studio_audit (id BIGSERIAL PRIMARY KEY, workspace_id TEXT, actor TEXT, action TEXT, detail JSONB, "
     "at TIMESTAMPTZ DEFAULT now())")
db.x("CREATE TABLE IF NOT EXISTS studio_outbox (id BIGSERIAL PRIMARY KEY, workspace_id TEXT, chat_id TEXT, text TEXT, kind TEXT, "
     "created_at TIMESTAMPTZ DEFAULT now(), sent_at TIMESTAMPTZ)")
db.x("DELETE FROM studio_settings WHERE key IN (%s, %s)", (hb.KEY, hb.RUN))
db.x("DROP TABLE IF EXISTS studio_host_backups")
hb._READY = False
PW = 'кот ест суп 2026 вечером'

# 1) ключ
check(raises(lambda: hb.create_key('короткий'), 'короче'), 'пароль короче 12 знаков не принят')
check(raises(lambda: hb.create_key('aaaaaaaaaaaaaaaa'), 'одинаковых'), 'пароль из одинаковых знаков не принят')
check(not hb.key_status()['set'], 'до создания ключа — «не создан»')
st = hb.create_key(PW, 'test')
check(st['set'] and st['recipient_tail'], 'ключ создан')
raw_setting = json.dumps(db.get_setting(hb.KEY), ensure_ascii=False)
check(PW not in raw_setting and 'AGE-SECRET-KEY' not in raw_setting, 'в базе нет пароля и закрытого ключа открытым текстом')
audit = json.dumps(db.q('SELECT action, detail FROM studio_audit'), ensure_ascii=False, default=str)
check(PW not in audit and 'создан' in audit, 'в журнале действий «ключ создан», пароля нет')
check(raises(lambda: hb.create_key(PW, 'test'), 'уже есть'), 'второй ключ без replace не создаётся')
check(raises(lambda: hb.open_identity(db.get_setting(hb.KEY), 'чужой пароль 12345'), 'не подходит'), 'чужой пароль ключ не открывает')
ident = hb.open_identity(db.get_setting(hb.KEY), PW)
check(str(ident.to_public()) == db.get_setting(hb.KEY)['recipient'], 'пароль открывает ключ, открытая часть совпадает')

# 2) хост
spec = importlib.util.spec_from_file_location('hosthb', os.path.join(HERE, '..', '..', 'deploy', 'hostbackup.py'))
host = importlib.util.module_from_spec(spec)
spec.loader.exec_module(host)
check(host.selftest() == 0, 'deploy/hostbackup.py --selftest')
srv = tempfile.mkdtemp(prefix='hb-srv-')
for rel, body in (('.env', 'N8N_ENCRYPTION_KEY=очень-секретно-123\n'), ('studio.env', 'STUDIO_SECRET=s3cr3t-studio\n'),
                  ('docker-compose.yml', 'services: {}\n'), ('Caddyfile', 'x.sslip.io {}\n'), ('konveyer-secrets/sa.json', '{"private_key": "PK-XYZ"}'),
                  ('konveyer-worker/worker.env', 'WORKER_KEY=wk-777\n')):
    os.makedirs(os.path.dirname(os.path.join(srv, rel)) or srv, exist_ok=True)
    with open(os.path.join(srv, rel), 'w') as f:
        f.write(body)
WF = json.dumps([{'name': 'К5', 'active': True, 'nodes': [{}, {}]}, {'name': 'К3', 'active': False, 'nodes': [{}]}]).encode()
CR = json.dumps([{'id': 'a', 'name': 'Telegram', 'data': 'U2FsdGVk...'}] * 3).encode()
arch, man = host.build_archive(srv, {'n8n/workflows.json': WF, 'n8n/credentials.json': CR}, {'created_at': 'now', 'host': 'test'})
host.verify_archive(arch, man)
info = hb.check_secrets(arch)
check(info['files'] == 8 and info['workflows'] == 2 and info['credentials'] == 3, f'архив читается: файлов {info["files"]}, процессы 2, входы 3')
check('install_konveyer.sh' in info['missing'], 'отсутствующие файлы видны в manifest (missing)')
check(raises(lambda: hb.put('secrets', arch[:len(arch) // 2]), 'не читается'), 'обрезанный архив не принят')
man_bad = dict(man, files=[dict(man['files'][0], sha256='0' * 64)] + man['files'][1:])
arch_bad, _ = host.build_archive(srv, {'n8n/workflows.json': WF, 'n8n/credentials.json': CR}, {'created_at': 'now'})
import tarfile  # noqa: E402
buf = io.BytesIO()
with tarfile.open(fileobj=io.BytesIO(arch_bad), mode='r:gz') as src, tarfile.open(fileobj=buf, mode='w:gz') as dst:
    for m in src.getmembers():
        body = src.extractfile(m).read()
        if m.name == 'manifest.json':
            body = json.dumps(man_bad).encode()
            m.size = len(body)
        dst.addfile(m, io.BytesIO(body))
check(raises(lambda: hb.put('secrets', buf.getvalue()), 'не сходятся'), 'файл, не сходящийся с manifest, не принят')

saved = db.get_setting(hb.KEY)
db.x('DELETE FROM studio_settings WHERE key = %s', (hb.KEY,))
check(raises(lambda: hb.put('secrets', arch), 'ключ копий не создан'), 'без ключа секреты не копируются (понятная причина)')
db.set_setting(hb.KEY, saved)
r = hb.put('secrets', arch, {'host': 'test'})
check(r['files'] == 8 and r['credentials'] == 3, 'копия секретов принята')
row = db.q1("SELECT data, encrypted, bytes, sha256 FROM studio_host_backups WHERE kind = 'secrets'")
blob = bytes(row['data'])
check(row['encrypted'] and blob.startswith(b'age-encryption.org/v1'), 'копия секретов зашифрована (age)')
check(all(s not in blob for s in (b'N8N_ENCRYPTION_KEY', b's3cr3t-studio', b'PK-XYZ', b'wk-777')), 'в базе нет ни одного секрета открытым текстом')
check(hb.sha(blob) == row['sha256'] and len(blob) == row['bytes'], 'контрольная сумма и размер записаны верно')
check(hb.check_secrets(hb.decrypt(blob, ident)) ['files'] == 8, 'ключ открывает копию, файлы сходятся')
check(raises(lambda: hb.put('workflows', b'not gzip'), 'не читается'), 'испорченный файл процессов не принят')
w = hb.put('workflows', gzip.compress(WF))
check(w['workflows'] == 2, 'копия процессов принята: 2 процесса')
# код (22.12, задача 74): архив репозитория, как его делает сервер ночью
ROOT = os.path.join(HERE, '..', '..')
code = host.code_archive(ROOT)
cc = [hb.put('code', code, {'host': 'test'}) for _ in range(3)][-1]
check(cc['files'] > 300 and len(cc['commit']) == 12, f"копия кода принята: файлов {cc['files']}, коммит {cc['commit']}")
check(db.q1("SELECT count(*) AS n FROM studio_host_backups WHERE kind = 'code'")['n'] == hb.KEEP_CODE, 'кода в базе — только две последние копии')
n_, body = hb.file('code')
pdf = hb.file('runbook')[1]
check(n_.startswith('bez-skazok-code_') and body == code and pdf.startswith(b'%PDF') and pdf == open(os.path.join(ROOT, 'docs', 'Восстановление_студии.pdf'), 'rb').read(), 'код и инструкция для субботней копии — из Студии: GitHub закрыт')
check(raises(lambda: hb.put('code', arch), 'нет:') and raises(lambda: hb.put('code', code[:len(code) // 2]), 'не читается'), 'чужой или обрезанный архив вместо кода не принят')

# 3) план, отправка, файлы
p = hb.plan()['items']
check([i['kind'] for i in p] == ['key', 'workflows', 'secrets'], f'план: ключ + процессы + секреты, кода в Telegram нет ({[i["kind"] for i in p]})')
check('процессов 2' in p[1]['caption'] and 'входы n8n (3)' in p[2]['caption'] and 'Закрепи' in p[0]['caption'], 'подписи файлов понятные')
name, body = hb.file('key')
check(name == hb.KEY_FILE and body.startswith(b'age-encryption.org/v1') and b'scrypt' in body[:200], 'файл ключа — age с паролем (scrypt)')
name, body = hb.file(p[2]['id'])
check(name.startswith('bez-skazok-secrets_') and name.endswith('.tar.gz.age') and body == blob, 'файл копии секретов отдаётся целиком')
for i in p:
    hb.sent(i['id'], {'message_id': 1})
check(hb.plan()['items'] == [], 'после отправки план пуст (ключ шлётся один раз)')
s = hb.status()
check(s['key']['set'] and s['last']['secrets']['sent_at'] and s['last']['workflows']['workflows'] == 2, 'status: ключ, последние копии, отправлены')

# 4) проверка пароля
res = hb.check_password(PW)
check(res['password_ok'] and res['copy']['ok'] and res['copy']['files'] == 8, 'проверка пароля открывает последнюю копию')
check(raises(lambda: hb.check_password('неправильный пароль 1'), 'не подходит'), 'неверный пароль — ошибка')

# 5) как на новой машине
d = tempfile.mkdtemp(prefix='hb-new-')
open(os.path.join(d, 'k.age'), 'wb').write(hb.key_file())
open(os.path.join(d, 'c.age'), 'wb').write(blob)
hb.getpass.getpass = lambda prompt='': PW
out, real = io.BytesIO(), sys.stdout
tw = io.TextIOWrapper(out)
sys.stdout = tw
rc = hb.main(['x', 'decrypt', os.path.join(d, 'k.age'), os.path.join(d, 'c.age')])
tw.flush()
sys.stdout = real
got = out.getvalue()
tw.detach()
check(rc == 0 and got == arch, 'decrypt без базы (новая машина): тот же архив')
db.init()   # main(decrypt) базу не трогает, но на всякий случай

# 6) правило 16
now = dt.datetime.now(dt.timezone.utc)
c = alerts.cfg()
db.x("DELETE FROM studio_alerts") if db.table_exists('studio_alerts') else None
db.x('DELETE FROM studio_settings WHERE key = %s', (hb.RUN,))
check(alerts.rule_copies({'news'}, now, c, config.WORKSPACE) == 0, 'правило 16 молчит, пока хост ни разу не запускал копию')
hb.report({'started_at': now.isoformat(), 'errors': []})
check(alerts.rule_copies({'news'}, now, c, config.WORKSPACE) == 0, 'свежие копии отправлены — правило молчит')
later = now + dt.timedelta(hours=31)
k = db.get_setting(hb.KEY)
db.set_setting(hb.KEY, {**k, 'created_at': (now - dt.timedelta(days=2)).isoformat()})
alerts.rule_copies({'news'}, later, c, config.WORKSPACE)   # ночью — копится до утра, но запись есть
texts = [r['text'] for r in db.q("SELECT text FROM studio_alerts WHERE rule = 'copies'")]
check(len(texts) == 2 and all('не делалась' in t for t in texts), f'копий нет 31 ч — два сообщения (процессы и секреты): {len(texts)}')
db.x('UPDATE studio_host_backups SET sent_at = NULL, created_at = now() - interval \'7 hours\'')   # у кода sent_at пуст всегда — о нём алерта быть не должно
db.x("DELETE FROM studio_alerts")
alerts.rule_copies({'news'}, now.replace(hour=12) if now.hour < 7 else now, c, config.WORKSPACE)
texts = [r['text'] for r in db.q("SELECT text FROM studio_alerts WHERE rule = 'copies'")]
check(len(texts) == 2 and all('не ушла в Telegram' in t for t in texts), 'копия есть, но не ушла 7 ч — сообщение')

db.close()
print('Итог:', 'всё в порядке' if not fails else f'ошибок {fails}')
sys.exit(1 if fails else 0)
