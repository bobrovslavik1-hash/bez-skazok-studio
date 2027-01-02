"""Копии того, чего нет в копии базы (Главный план 4.2, 18.12): секреты сервера и процессы n8n — каждую ночь.

Зачем. Ночная копия базы (backup.py) нарочно без ключей. Умрёт сервер — без копии секретов все 18 входов n8n, ключ
шифрования n8n, studio.env, worker.env, ключ Google, compose и Caddyfile пришлось бы собирать заново руками. С 23.12 (задача 80) в архиве
секретов — и ключи самой Студии (Facebook, Threads, Instagram, Telegram-канал, Apify, Gemini, входы процессов): vault.dump().

Как устроено (пароля на сервере нет):
  • Ключ копий — пара age (X25519). Открытая часть («получатель», age1…) лежит в Студии: ею сервер каждую ночь шифрует архив.
    Закрытая часть зашифрована паролем Алекса (age scrypt) и хранится там же, в studio_settings 'backup:key' — значит, уходит
    в ночную копию базы и одним файлом в Telegram. Без пароля она бесполезна. Сервер сам расшифровать копию не может.
  • Пароль Алекс вводит один раз: Студия → Настройки → «🔐 Ключ копий» (create_key). В журнал и в ответы пароль не попадает.
  • Хост (deploy/hostbackup.py из update.sh, ночью 03:00–03:59 по времени сервера и сразу после смены скрипта) выгружает
    процессы и входы n8n (n8n export, входы остаются зашифрованы ключом n8n), собирает архив секретов с manifest.json
    (размер и sha256 каждого файла) и отдаёт сюда: `python -m app.hostbackup put workflows|secrets < файл`.
  • put() проверяет архив (разбирается, файлы сходятся с manifest, JSON процессов и входов читается), шифрует секреты
    ключом копий и хранит 3 дня в studio_host_backups (вне копии базы — она сама уходит в Telegram).
  • Процесс n8n «💾 Копия процессов и секретов — каждую ночь → Telegram» в 04:30 берёт plan() и шлёт файлы ботом конвейера
    без звука, потом отмечает sent(). Не сделалась или не ушла — правило алертов 16 (alerts.py).
  • Проверка пароля и копии: check_password() — расшифровать ключ паролем, потом последнюю копию секретов, сверить файлы
    с manifest. Так видно, что вся цепочка открывается, без чистой машины.

Как открыть копию на новом сервере — RUNBOOK.md: age -d -i ключ.age копия.tar.gz.age
(age спросит пароль) или `python -m app.hostbackup decrypt ключ.age копия.tar.gz.age > архив.tar.gz` в контейнере Студии.
Второе место хранения (Б2, решение Алекса 18.12) — Google Диск: gdrive.py, поколения 7/4/6, сверка каждой копии.
22.12 (задача 74, «да» Алекса): туда же — код студии целиком (вид code: `git archive` папки studio-src с сервера, секретов в нём нет).
В Telegram код не шлём: он и так на GitHub, а 12 МБ каждую ночь — лишний шум.
"""
import base64
import datetime as dt
import getpass
import gzip
import hashlib
import io
import json
import logging
import sys
import tarfile
from zoneinfo import ZoneInfo

from . import config, db

log = logging.getLogger('studio.hostbackup')
TZ = ZoneInfo('Europe/Sofia')
KEY = 'backup:key'            # {recipient, identity_age_b64, created_at, created_by, sent_at, previous: [...]}
RUN = 'host:backup_run'       # отчёт хоста о последнем запуске (deploy/hostbackup.py)
WANT = 'backup:want'          # «сделай копию сейчас» (25.12): ставят create_key и want(), снимает update.sh, когда начинает
KINDS = ('workflows', 'secrets')   # уходят в Telegram и на Google Диск
RUNBOOK = 'docs/Восстановление_студии.pdf'      # инструкция «сервер умер» внутри копии кода
DRIVE_KINDS = KINDS + ('code',)    # на Google Диск — ещё и код (22.12)
KEEP_CODE = 2                      # кода в базе — две последние копии (по 12 МБ), остальное — на Диске
KEEP_DAYS = 3                 # в базе держим 3 дня; навсегда — в Telegram, поколениями 7/4/6 — на Google Диске (gdrive.py)
MAX_BYTES = 45 * 1024 * 1024  # бот Telegram шлёт файлы до 50 МБ
FRESH_H = 26                  # копия «за эту ночь»
MIN_PASSWORD = 12
FORMAT = 'bez-skazok-secrets'
NAMES = {'workflows': 'bez-skazok-n8n_{d}.json.gz', 'secrets': 'bez-skazok-secrets_{d}.tar.gz.age', 'code': 'bez-skazok-code_{d}.tar.gz'}
# без этого студию из кода не поднять: Студия, сервер монтажа, таблицы базы, процессы коротких, скрипты сервера, инструкция
CODE_MUST = ('studio/app/main.py', 'studio/web/app.js', 'worker/app.py', 'worker/plan.py', 'worker/vertical.py', 'worker/schema.sql',
             'deploy/restore.sh', 'deploy/update.sh', 'RUNBOOK.md', 'CLAUDE.md')
KEY_FILE = 'bez-skazok-backup-key.age'

SCHEMA = """
CREATE TABLE IF NOT EXISTS studio_host_backups (
  id BIGSERIAL PRIMARY KEY, workspace_id TEXT NOT NULL DEFAULT 'main', kind TEXT NOT NULL, name TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), bytes INTEGER NOT NULL, sha256 TEXT NOT NULL, encrypted BOOLEAN NOT NULL,
  meta JSONB NOT NULL DEFAULT '{}'::jsonb, data BYTEA NOT NULL, sent_at TIMESTAMPTZ, sent JSONB);
CREATE INDEX IF NOT EXISTS studio_host_backups_kind ON studio_host_backups (workspace_id, kind, created_at DESC);
"""
_READY = False


class CopyError(Exception):
    pass


def ensure() -> None:
    global _READY
    if not _READY:
        db.x(SCHEMA)
        _READY = True


def _age():
    try:
        import pyrage
        return pyrage
    except ImportError as e:   # pragma: no cover — в образе Студии pyrage есть (requirements.txt)
        raise CopyError('в Студии нет библиотеки шифрования pyrage — обнови образ') from e


# ---------- чистые функции (тест без базы: studio/tests/hostbackup_check.py) ----------
def make_key(password: str) -> dict:
    """Новая пара ключей. Закрытая часть сразу шифруется паролем; проверяем, что пароль её открывает."""
    password = str(password or '')
    if len(password) < MIN_PASSWORD:
        raise CopyError(f'Пароль короче {MIN_PASSWORD} знаков. Длиннее — надёжнее: можно 3–4 слова через пробел')
    if len(set(password)) < 5:
        raise CopyError('Пароль из одинаковых знаков — придумай другой')
    age = _age()
    ident = age.x25519.Identity.generate()
    recipient = str(ident.to_public())
    enc = age.passphrase.encrypt(str(ident).encode(), password)
    if age.passphrase.decrypt(enc, password).decode() != str(ident):   # pragma: no cover — защита от сбоя библиотеки
        raise CopyError('ключ не прошёл проверку — попробуй ещё раз')
    return {'recipient': recipient, 'identity_age_b64': base64.b64encode(enc).decode(), 'v': 1}


def open_identity(key: dict, password: str):
    age = _age()
    try:
        raw = age.passphrase.decrypt(base64.b64decode(key['identity_age_b64']), str(password or ''))
    except Exception as e:
        raise CopyError('Пароль не подходит к ключу копий') from e
    return age.x25519.Identity.from_str(raw.decode().strip())


def encrypt(raw: bytes, recipient: str) -> bytes:
    age = _age()
    return age.encrypt(raw, [age.x25519.Recipient.from_str(recipient)])


def decrypt(blob: bytes, identity) -> bytes:
    return _age().decrypt(blob, [identity])


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def check_workflows(raw: bytes) -> dict:
    """Файл процессов: gzip с JSON-списком процессов n8n (n8n export:workflow --all)."""
    try:
        data = json.loads(gzip.decompress(raw))
    except (OSError, ValueError) as e:
        raise CopyError(f'файл процессов не читается: {str(e)[:120]}') from e
    if not isinstance(data, list) or not data or not all(isinstance(w, dict) and 'nodes' in w for w in data):
        raise CopyError('в файле процессов нет списка процессов n8n')
    return {'workflows': len(data), 'active': sum(1 for w in data if w.get('active')),
            'nodes': sum(len(w.get('nodes') or []) for w in data)}


def check_secrets(raw: bytes) -> dict:
    """Архив секретов (до шифрования): tar.gz с manifest.json; каждый файл сходится с manifest по размеру и sha256;
    процессы и входы n8n разбираются как JSON."""
    try:
        tf = tarfile.open(fileobj=io.BytesIO(raw), mode='r:gz')
        members = {(m.name[2:] if m.name.startswith('./') else m.name): m for m in tf.getmembers() if m.isfile()}
    except (tarfile.TarError, OSError, EOFError) as e:
        raise CopyError(f'архив секретов не читается: {str(e)[:120]}') from e
    if 'manifest.json' not in members:
        raise CopyError('в архиве нет manifest.json')
    man = json.loads(tf.extractfile(members['manifest.json']).read())
    if man.get('format') != FORMAT:
        raise CopyError('manifest.json не того формата')
    bad, files = [], man.get('files') or []
    for f in files:
        m = members.get(f['path'])
        body = tf.extractfile(m).read() if m else None
        if body is None or len(body) != f['bytes'] or sha(body) != f['sha256']:
            bad.append(f['path'])
    if bad:
        raise CopyError('файлы архива не сходятся с manifest: ' + ', '.join(bad[:5]))
    counts = {}
    for path, k in (('n8n/workflows.json', 'workflows'), ('n8n/credentials.json', 'credentials')):
        if path in members:
            try:
                counts[k] = len(json.loads(tf.extractfile(members[path]).read()))
            except ValueError as e:
                raise CopyError(f'{path} не разбирается: {str(e)[:80]}') from e
    if 'host/studio-keys.json' in members:   # 23.12: ключи и входы самой Студии
        try:
            counts['studio_keys'] = len(json.loads(tf.extractfile(members['host/studio-keys.json']).read())['rows'])
        except (ValueError, KeyError, TypeError) as e:
            raise CopyError('host/studio-keys.json не разбирается') from e
    counts['caddy'] = 'host/caddy-data.tar' in members   # 25.12: сертификаты
    return {'files': len(files), 'paths': [f['path'] for f in files], 'missing': man.get('missing') or [],
            'n8n_version': man.get('n8n_version'), 'host': man.get('host'), 'created_at': man.get('created_at'), **counts}


def check_code(raw: bytes) -> dict:
    """Архив кода (git archive --format=tar.gz): читается до конца, главное на месте; commit — из заголовка архива."""
    try:
        with tarfile.open(fileobj=io.BytesIO(raw), mode='r:gz') as tf:
            names = {m.name for m in tf.getmembers() if m.isfile()}
            commit = str(tf.pax_headers.get('comment') or '')
    except (tarfile.TarError, OSError, EOFError) as e:
        raise CopyError(f'архив кода не читается: {str(e)[:120]}') from e
    lost = [x for x in CODE_MUST if x not in names]
    if lost:
        raise CopyError('в архиве кода нет: ' + ', '.join(lost[:5]))
    return {'files': len(names), 'commit': commit[:12]}


def file_name(kind: str, at: dt.datetime | None = None) -> str:
    at = at or dt.datetime.now(dt.timezone.utc)
    return NAMES[kind].format(d=at.astimezone(TZ).strftime('%Y-%m-%d'))


def _size(n: int) -> str:
    return f'{n / 1048576:.1f} МБ'.replace('.', ',') if n >= 1048576 else f'{max(1, n // 1024)} КБ'


def caption(kind: str, row: dict) -> str:
    m, d = row.get('meta') or {}, row['created_at'].astimezone(TZ).strftime('%d.%m.%Y')
    if kind == 'workflows':
        return (f"🧩 Копия процессов n8n · {d} · процессов {m.get('workflows', '?')} (включено {m.get('active', '?')}) · "
                f"{_size(row['bytes'])}\nВходов и ключей внутри нет. Как восстановить — RUNBOOK.md.")
    if kind == 'secrets':
        return (f"🔐 Копия секретов · {d} · {_size(row['bytes'])}\nЗашифрована ключом копий: открывается только твоим паролем. "
                f"Внутри: входы n8n ({m.get('credentials', '?')}), ключи и входы Студии ({m.get('studio_keys', 'нет')}), процессы ({m.get('workflows', '?')}), файлов {m.get('files', '?')} — "
                f".env, studio.env, worker.env, ключ Google, compose, Caddyfile.\nКонтрольная сумма …{row['sha256'][-8:]}. "
                "Как открыть — RUNBOOK.md.")
    return ''


# ---------- ключ копий ----------
def key_status(ws: str = config.WORKSPACE) -> dict:
    k = db.get_setting(KEY, None, ws) or {}
    if not k.get('recipient'):
        return {'set': False}
    return {'set': True, 'recipient_tail': k['recipient'][-8:], 'created_at': k.get('created_at'), 'created_by': k.get('created_by'),
            'sent_at': k.get('sent_at'), 'replaced': len(k.get('previous') or [])}


def create_key(password: str, actor: str = 'owner', replace: bool = False, ws: str = config.WORKSPACE) -> dict:
    old = db.get_setting(KEY, None, ws) or {}
    if old.get('recipient') and not replace:
        raise CopyError('Ключ копий уже есть. Новый — только если старый пароль потерян: старые копии останутся под старым паролем')
    k = make_key(password)
    k |= {'created_at': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'), 'created_by': actor, 'sent_at': None,
          'previous': ([{x: old.get(x) for x in ('recipient', 'identity_age_b64', 'created_at')}] + (old.get('previous') or []))
          if old.get('recipient') else []}
    db.set_setting(KEY, k, ws)
    db.audit(actor, 'Ключ копий: ' + ('заменён' if old.get('recipient') else 'создан'), {'recipient_tail': k['recipient'][-8:]}, ws)
    want(actor, ws)      # первая копия секретов — сразу, а не ночью
    return key_status(ws)


def want(actor: str = 'owner', ws: str = config.WORKSPACE) -> dict:
    """Попросить сервер сделать копии сейчас: update.sh увидит просьбу за 2 минуты (во время монтажа — после него). Дальше сами: Telegram — в :15,
    Google Диск — в :50, B2 — в течение 5 минут."""
    db.set_setting(WANT, {'at': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'), 'by': actor}, ws)
    db.audit(actor, 'Копии: сделать сейчас', {}, ws)
    return {'ok': True, 'wait_min': 2}


def key_file(ws: str = config.WORKSPACE) -> bytes:
    k = db.get_setting(KEY, None, ws) or {}
    if not k.get('recipient'):
        raise CopyError('ключ копий ещё не создан')
    return base64.b64decode(k['identity_age_b64'])


def check_password(password: str, ws: str = config.WORKSPACE) -> dict:
    """Пароль → ключ → последняя копия секретов → файлы сходятся с manifest. Ничего не пишет, кроме журнала действий."""
    k = db.get_setting(KEY, None, ws) or {}
    if not k.get('recipient'):
        raise CopyError('Ключ копий ещё не создан')
    ident = open_identity(k, password)
    out = {'password_ok': True, 'copy': None}
    ensure()
    row = db.q1("SELECT id, name, created_at, data FROM studio_host_backups WHERE workspace_id = %s AND kind = 'secrets' "
                'ORDER BY created_at DESC LIMIT 1', (ws,))
    if row:
        try:
            info = check_secrets(decrypt(bytes(row['data']), ident))
        except Exception as e:   # копия под прежним ключом или испорчена
            out['copy'] = {'name': row['name'], 'ok': False, 'error': str(e)[:200]}
        else:
            out['copy'] = {'name': row['name'], 'ok': True, 'at': row['created_at'].isoformat(),
                           **{x: info.get(x) for x in ('files', 'workflows', 'credentials', 'studio_keys', 'missing')}}
    return out


# ---------- копии ----------
def put(kind: str, raw: bytes, meta: dict | None = None, ws: str = config.WORKSPACE) -> dict:
    if kind not in DRIVE_KINDS:
        raise CopyError('неизвестный вид копии')
    if not raw:
        raise CopyError('пустой файл')
    info = {'workflows': check_workflows, 'secrets': check_secrets, 'code': check_code}[kind](raw)
    blob, enc = raw, False
    if kind == 'secrets':
        k = db.get_setting(KEY, None, ws) or {}
        if not k.get('recipient'):
            raise CopyError('ключ копий не создан — секреты не копируются (Студия → Настройки → «🔐 Ключ копий»)')
        blob, enc = encrypt(raw, k['recipient']), True
        info['key_tail'] = k['recipient'][-8:]
        info.pop('paths', None)
    if len(blob) > MAX_BYTES:
        raise CopyError(f'копия {_size(len(blob))} — больше лимита Telegram')
    ensure()
    now = dt.datetime.now(dt.timezone.utc)
    row = db.q1('INSERT INTO studio_host_backups (workspace_id, kind, name, created_at, bytes, sha256, encrypted, meta, data) '
                'VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id, kind, name, created_at, bytes, sha256',
                (ws, kind, file_name(kind, now), now, len(blob), sha(blob), enc, db.Jsonb({**(meta or {}), **info}), blob))
    # 3 дня в базе; две последние каждого вида — всегда
    db.x('DELETE FROM studio_host_backups WHERE workspace_id = %s AND kind = %s AND created_at < now() - %s * interval \'1 day\' '
         'AND id NOT IN (SELECT id FROM studio_host_backups WHERE workspace_id = %s AND kind = %s ORDER BY created_at DESC LIMIT 2)',
         (ws, kind, KEEP_DAYS, ws, kind))
    if kind == 'code':
        db.x('DELETE FROM studio_host_backups WHERE workspace_id = %s AND kind = %s AND id NOT IN '
             '(SELECT id FROM studio_host_backups WHERE workspace_id = %s AND kind = %s ORDER BY created_at DESC LIMIT %s)', (ws, kind, ws, kind, KEEP_CODE))
    return {**row, 'created_at': row['created_at'].isoformat(), **{x: info.get(x) for x in ('workflows', 'credentials', 'studio_keys', 'files', 'missing', 'commit') if x != 'commit' or kind == 'code'}}


def plan(ws: str = config.WORKSPACE) -> dict:
    """Что процессу n8n отправить в Telegram сейчас: ключ (один раз) и свежие неотправленные копии."""
    ensure()
    items = []
    k = db.get_setting(KEY, None, ws) or {}
    if k.get('recipient') and not k.get('sent_at'):
        d = dt.datetime.fromisoformat(k['created_at']).astimezone(TZ).strftime('%d.%m.%Y')
        items.append({'id': 'key', 'kind': 'key', 'name': KEY_FILE, 'caption':
                      f'🔑 Ключ копий от {d}. Он зашифрован твоим паролем: без пароля бесполезен, с паролем открывает копии секретов. '
                      'Закрепи это сообщение и не удаляй. Пароль храни в менеджере паролей и на бумаге — без него копии не открыть.'})
    for kind in KINDS:
        r = db.q1('SELECT id, name, created_at, bytes, sha256, meta FROM studio_host_backups WHERE workspace_id = %s AND kind = %s '
                  'AND sent_at IS NULL AND created_at > now() - %s * interval \'1 hour\' ORDER BY created_at DESC LIMIT 1', (ws, kind, FRESH_H))
        if r:
            items.append({'id': str(r['id']), 'kind': kind, 'name': r['name'], 'caption': caption(kind, r)})
    return {'items': items}


def file(item: str, ws: str = config.WORKSPACE) -> tuple:
    if item == 'key':
        return KEY_FILE, key_file(ws)
    ensure()
    if item in ('code', 'runbook'):      # 02.01.2027: код на GitHub закрыт — субботняя копия в Марио берёт код и инструкцию отсюда, из свежей копии кода
        r = db.q1("SELECT name, data FROM studio_host_backups WHERE workspace_id = %s AND kind = 'code' ORDER BY created_at DESC LIMIT 1", (ws,))
        if not r:
            raise CopyError('копии кода ещё нет')
        if item == 'code':
            return r['name'], bytes(r['data'])
        with tarfile.open(fileobj=io.BytesIO(bytes(r['data'])), mode='r:gz') as tf:
            return 'runbook.pdf', tf.extractfile(RUNBOOK).read()
    r = db.q1('SELECT name, data FROM studio_host_backups WHERE workspace_id = %s AND id = %s', (ws, int(item)))
    if not r:
        raise CopyError('копии нет')
    return r['name'], bytes(r['data'])


def sent(item: str, info: dict | None = None, ws: str = config.WORKSPACE) -> dict:
    now = dt.datetime.now(dt.timezone.utc)
    if item == 'key':
        k = db.get_setting(KEY, None, ws) or {}
        if k.get('recipient'):
            db.set_setting(KEY, {**k, 'sent_at': now.isoformat(timespec='seconds'), 'sent': info or {}}, ws)
        return {'ok': True}
    ensure()
    n = db.x('UPDATE studio_host_backups SET sent_at = %s, sent = %s WHERE workspace_id = %s AND id = %s',
             (now, db.Jsonb(info or {}), ws, int(item)))
    return {'ok': bool(n)}


def report(run: dict, ws: str = config.WORKSPACE) -> None:
    db.set_setting(RUN, {**run, 'reported_at': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')}, ws)


def status(ws: str = config.WORKSPACE) -> dict:
    """Для MCP backup_check, Настроек и алертов: ключ, последние копии каждого вида, последний запуск хоста."""
    ensure()
    rows = db.q('SELECT DISTINCT ON (kind) id, kind, name, created_at, bytes, sha256, encrypted, meta, sent_at FROM studio_host_backups '
                'WHERE workspace_id = %s ORDER BY kind, created_at DESC', (ws,))
    last = {}
    for r in rows:
        m = r['meta'] or {}
        last[r['kind']] = {'name': r['name'], 'at': r['created_at'].isoformat(), 'bytes': r['bytes'], 'sha256_tail': r['sha256'][-8:],
                           'encrypted': r['encrypted'], 'sent_at': r['sent_at'].isoformat() if r['sent_at'] else None,
                           **{x: m.get(x) for x in ('workflows', 'active', 'credentials', 'studio_keys', 'files', 'missing', 'n8n_version', 'commit') if x in m}}
    from . import b2, gdrive   # второе место (Б2, 18.12): Google Диск; третье (25.12) — Backblaze B2 под замком
    return {'key': key_status(ws), 'last': last, 'host_run': db.get_setting(RUN, None, ws), 'asked': db.get_setting(WANT, None, ws),
            'kept_days': KEEP_DAYS, 'second_place': gdrive.status(ws), 'third_place': b2.status(ws)}


# ---------- командная строка (хост и восстановление) ----------
USAGE = """python -m app.hostbackup put workflows|secrets|code [--meta '{json}'] < файл   — принять копию от хоста
python -m app.hostbackup report < отчёт.json                                   — отчёт хоста о запуске
python -m app.hostbackup status                                                — что есть
python -m app.hostbackup decrypt ключ.age копия.tar.gz.age > архив.tar.gz      — открыть копию (спросит пароль; база не нужна)"""


def main(argv: list) -> int:
    cmd = argv[1] if len(argv) > 1 else ''
    if cmd == 'decrypt' and len(argv) == 4:   # без базы: на новой машине
        ident = open_identity({'identity_age_b64': base64.b64encode(open(argv[2], 'rb').read()).decode()},
                              getpass.getpass('Пароль ключа копий: '))
        sys.stdout.buffer.write(decrypt(open(argv[3], 'rb').read(), ident))
        return 0
    if cmd not in ('put', 'report', 'status'):
        print(USAGE)
        return 1
    db.init()
    try:
        if cmd == 'status':
            print(json.dumps(status(), ensure_ascii=False, indent=1, default=str))
            return 0
        raw = sys.stdin.buffer.read()
        if cmd == 'report':
            report(json.loads(raw or b'{}'))
            return 0
        meta = json.loads(argv[argv.index('--meta') + 1]) if '--meta' in argv else {}
        try:
            print(json.dumps(put(argv[2] if len(argv) > 2 else '', raw, meta), ensure_ascii=False, default=str))
        except CopyError as e:
            print(json.dumps({'error': str(e)}, ensure_ascii=False))
            return 3
        return 0
    finally:
        db.close()


if __name__ == '__main__':
    sys.exit(main(sys.argv))
