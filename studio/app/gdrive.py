"""Вторая копия на Google Диске (Главный план 4.2, Б2 — решение Алекса 18.12): поколения 7 / 4 / 6 и сверка каждой копии.

Зачем. Ночные копии уходят в Telegram (база — «💾 Бэкап», процессы n8n и секреты — hostbackup.py). Telegram — одно место.
Здесь — второе: папка «Без сказок — копии сервера» на Google Диске Алекса.

Что лежит в папке. Каждую ночь — один «набор» (день по Софии), он самодостаточен:
  • bez-skazok-db_ДАТА.json.gz          — полная копия базы (backup.export_gz, та же, что ночью в Telegram);
  • bez-skazok-n8n_ДАТА.json.gz         — процессы n8n (свежая копия хоста, не старше 26 ч);
  • bez-skazok-secrets_ДАТА.tar.gz.age  — секреты сервера, зашифрованы ключом копий (есть, когда ключ создан — Б1);
  • bez-skazok-backup-key_ДАТА.age      — ключ копий (сам зашифрован паролем Алекса, без пароля бесполезен);
  • bez-skazok-code_ДАТА.tar.gz         — код студии целиком, как на GitHub в этот день (22.12, «да» Алекса): пропадёт GitHub — код у Алекса;
  • bez-skazok-copies_ДАТА.json         — опись набора: файлы, размеры, SHA-256, что делать дальше (docs/АВАРИЯ.md, 2б).
Пароля нет ни на сервере, ни на Диске: секреты на Диске открываются только паролем Алекса.

Кто что делает.
  • Студия (этот файл): plan() — собрать набор дня и сказать, что загрузить; file() — отдать байты; report() — сверить
    загруженное по ответу Диска (размер и SHA-256, которые Диск сам посчитал по сохранённым байтам) и сказать, какие старые
    файлы убрать; deleted() — отметить уборку. status() — для backup_check, Настроек и правила алертов 16.
  • n8n «💾 Копии → Google Диск (каждую ночь)» (n8n/Копии_на_Google_Диск.json): каждый час в :50 спрашивает plan();
    есть что — находит или создаёт папку, по одному файлу: сессия загрузки Диска → байты из Студии → загрузка; потом
    список папки → report() → старые наборы — в корзину Диска (30 дней можно вернуть), не насовсем.
    Ходит на Диск входом n8n «Google Sheets — bobrovslavik1» (доступ drive.file: видит и меняет только файлы, которые
    создал сам; остальной Диск Алекса ему не виден). Место — из 15 ГБ Диска Алекса; набор ≈ 20 МБ (с кодом), 17 наборов ≈ 340 МБ.

Поколения (как restic --keep-daily 7 --keep-weekly 4 --keep-monthly 6): последние 7 дней с копией; из 4 последних недель
и 6 последних месяцев — самый свежий набор каждой. Уборка — только когда набор этого дня загружен и сверен, только среди
своих файлов (appProperties bsk=copy) и не больше MAX_DELETE за раз.

Честно о защите: Google Диск не умеет «нельзя удалить». Вход n8n может удалить файлы, которые сам создал. Поэтому уборка
кладёт в корзину (30 дней), а не стирает. Защиту от удаления даёт третье место — Backblaze B2 с замком (b2.py, 25.12): набор тот же.

25.12 (задача 84): набор дня собирается заново, если секретов в нём не было, а потом они появились (ключ копий создали днём), или копию
попросили сделать сейчас, — late().
"""
import datetime as dt
import hashlib
import json
import re
from zoneinfo import ZoneInfo

from . import backup, config, db, hostbackup

TZ = ZoneInfo('Europe/Sofia')
STATE = 'gdrive:copies'      # {folder_id, first_ok_at, last: {...}, history: [...]}
PENDING = 'gdrive:pending'   # набор дня: {day, items: [...], manifest, created_at}
FOLDER_NAME = 'Без сказок — копии сервера'
KEEP = {'daily': 7, 'weekly': 4, 'monthly': 6}
START_H = 5                  # ночные копии (база 03:40, хост 03:00–03:59, Telegram 04:30) — раньше 05:00 по Софии не берём
FRESH_H = 26                 # копия хоста «этой ночи»
MAX_DELETE = 60              # больше за раз — что-то не так: не убираем, пишем ошибку
KEEP_DB_ROWS = 2             # копии базы для Диска в studio_host_backups (вне копии базы)
DAY_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
MANIFEST = 'bez-skazok-copies_{d}.json'
KEY_NAME = 'bez-skazok-backup-key_{d}.age'


class DriveError(Exception):
    pass


def _now(now: dt.datetime | None = None) -> dt.datetime:
    return now or dt.datetime.now(dt.timezone.utc)


def day_of(now: dt.datetime) -> str:
    return now.astimezone(TZ).strftime('%Y-%m-%d')


_day = day_of


def _hash(b: bytes) -> tuple:
    return hashlib.sha256(b).hexdigest(), hashlib.md5(b).hexdigest()


def keep_days(days, keep: dict | None = None) -> set:
    """Какие дни-наборы оставить: последние N дней, по самому свежему из последних N недель (ISO) и N месяцев."""
    keep = keep or KEEP
    ds = sorted({d if isinstance(d, dt.date) else dt.date.fromisoformat(d) for d in days}, reverse=True)
    out = set(ds[:keep['daily']])
    for key, n in ((lambda d: tuple(d.isocalendar())[:2], keep['weekly']), (lambda d: (d.year, d.month), keep['monthly'])):
        seen = []
        for d in ds:
            b = key(d)
            if b not in seen:
                seen.append(b)
                if len(seen) > n:
                    break
                out.add(d)
    return {d.isoformat() for d in out}


def _item(kind: str, row: dict, data: bytes, day: str) -> dict:
    sha, md5 = _hash(data)
    return {'id': str(row['id']), 'item': kind, 'name': row['name'], 'bytes': len(data), 'sha256': sha, 'md5': md5,
            'made_at': row['created_at'].isoformat(), 'app': {'bsk': 'copy', 'day': day, 'item': kind}}


def _db_copy(now: dt.datetime, ws: str) -> tuple:
    """Копия базы для набора дня: сделанная сегодня (по Софии) — та же, иначе новая. → (строка, байты)."""
    hostbackup.ensure()
    r = db.q1("SELECT id, name, created_at, data FROM studio_host_backups WHERE workspace_id = %s AND kind = 'db' "
              'ORDER BY created_at DESC LIMIT 1', (ws,))
    if r and _day(r['created_at']) == _day(now):
        return r, bytes(r['data'])
    gz, info = backup.export_gz()
    sha, _ = _hash(gz)
    r = db.q1('INSERT INTO studio_host_backups (workspace_id, kind, name, created_at, bytes, sha256, encrypted, meta, data) '
              "VALUES (%s, 'db', %s, %s, %s, %s, false, %s, %s) RETURNING id, name, created_at",
              (ws, backup.file_name(now), now, len(gz), sha,
               db.Jsonb({'tables': len(info['tables']), 'rows': info['rows'], 'episodes': info['episodes'], 'unknown': info['unknown']}), gz))
    db.x("DELETE FROM studio_host_backups WHERE workspace_id = %s AND kind = 'db' AND id NOT IN "
         "(SELECT id FROM studio_host_backups WHERE workspace_id = %s AND kind = 'db' ORDER BY created_at DESC LIMIT %s)",
         (ws, ws, KEEP_DB_ROWS))
    return r, gz


def manifest(day: str, items: list, notes: list, now: dt.datetime, folder: str = FOLDER_NAME) -> bytes:
    body = {'format': 'bez-skazok-copies', 'version': 1, 'day': day, 'made_at': now.isoformat(timespec='seconds'),
            'folder': folder, 'files': [{k: i[k] for k in ('item', 'name', 'bytes', 'sha256', 'made_at')} for i in items],
            'notes': notes,
            'how_to': 'Как открыть и восстановить — RUNBOOK.md (в репозитории bez-skazok-studio и внутри архива bez-skazok-code_ДАТА.tar.gz). '
                      'Секреты (.tar.gz.age) открываются только паролем ключа копий: age -d -i bez-skazok-backup-key_ДАТА.age файл.age'}
    return json.dumps(body, ensure_ascii=False, indent=1).encode('utf-8')


def manifest_item(day: str, man: bytes, now: dt.datetime) -> dict:
    sha, md5 = _hash(man)
    return {'id': 'manifest', 'item': 'manifest', 'name': MANIFEST.format(d=day), 'bytes': len(man), 'sha256': sha, 'md5': md5,
            'made_at': now.isoformat(timespec='seconds'), 'app': {'bsk': 'copy', 'day': day, 'item': 'manifest'}}


def late(last: dict, ws: str = config.WORKSPACE) -> dt.datetime | None:
    """Набор дня уже сверен, но после него появилась копия секретов — и в наборе её не было либо копию попросили сделать сейчас.
    → когда она появилась; None — набор в порядке."""
    hostbackup.ensure()
    r = db.q1("SELECT max(created_at) AS at FROM studio_host_backups WHERE workspace_id = %s AND kind = 'secrets'", (ws,))
    if not r or not r['at'] or not last.get('at') or r['at'] <= dt.datetime.fromisoformat(last['at']):
        return None
    had = any(f.get('item') == 'secrets' for f in last.get('files') or [])
    return r['at'] if not had or (db.get_setting(hostbackup.RUN, None, ws) or {}).get('manual') else None


def state(ws: str = config.WORKSPACE) -> dict:
    return db.get_setting(STATE, None, ws) or {}


def plan(now: dt.datetime | None = None, ws: str = config.WORKSPACE) -> dict:
    """Для n8n: что загрузить на Диск сейчас. todo False — уже сделано сегодня или ещё рано."""
    now = _now(now)
    day, st = _day(now), state(ws)
    last = st.get('last') or {}
    fresh = late(last, ws) if last.get('day') == day and last.get('ok') else None
    if last.get('day') == day and last.get('ok') and not fresh:
        return {'todo': False, 'day': day, 'why': 'набор этого дня уже на Диске и сверен'}
    if now.astimezone(TZ).hour < START_H:
        return {'todo': False, 'day': day, 'why': f'ждём ночные копии — после {START_H:02d}:00 по Софии'}
    pend = db.get_setting(PENDING, None, ws) or {}
    if pend.get('day') != day or (fresh and dt.datetime.fromisoformat(pend['created_at']) < fresh):
        pend = _build(day, now, ws)
    return {'todo': True, 'day': day, 'folder_name': FOLDER_NAME, 'folder_id': st.get('folder_id'), 'notes': pend.get('notes') or [],
            'items': [{k: i[k] for k in ('id', 'item', 'name', 'bytes', 'sha256', 'app')} for i in pend['items']]}


def items_for(day: str, now: dt.datetime, ws: str = config.WORKSPACE) -> tuple:
    """Набор дня: (файлы, заметки) — один и тот же для Google Диска и для B2. Опись — отдельно (manifest)."""
    items, notes = [], []
    r, data = _db_copy(now, ws)
    items.append(_item('db', r, data, day))
    hostbackup.ensure()
    for kind in hostbackup.DRIVE_KINDS:
        r = db.q1('SELECT id, name, created_at, data FROM studio_host_backups WHERE workspace_id = %s AND kind = %s '
                  "AND created_at > %s - %s * interval '1 hour' ORDER BY created_at DESC LIMIT 1", (ws, kind, now, FRESH_H))
        if r:
            items.append(_item(kind, r, bytes(r['data']), day))
        elif kind == 'secrets' and not hostbackup.key_status(ws).get('set'):
            notes.append('секретов нет: ключ копий не создан (Б1 — Студия → Настройки → «🔐 Ключ копий»)')
        else:
            notes.append({'workflows': 'процессов n8n', 'secrets': 'секретов', 'code': 'кода'}[kind] + f' нет: хост не сделал копию за {FRESH_H} ч')
    if hostbackup.key_status(ws).get('set'):
        kb = hostbackup.key_file(ws)
        sha, md5 = _hash(kb)
        items.append({'id': 'key', 'item': 'key', 'name': KEY_NAME.format(d=day), 'bytes': len(kb), 'sha256': sha, 'md5': md5,
                      'made_at': (db.get_setting(hostbackup.KEY, None, ws) or {}).get('created_at') or '',
                      'app': {'bsk': 'copy', 'day': day, 'item': 'key'}})
    return items, notes


def _build(day: str, now: dt.datetime, ws: str) -> dict:
    items, notes = items_for(day, now, ws)
    man = manifest(day, items, notes, now)
    items.append(manifest_item(day, man, now))
    pend = {'day': day, 'items': items, 'notes': notes, 'manifest': man.decode('utf-8'), 'created_at': now.isoformat(timespec='seconds')}
    db.set_setting(PENDING, pend, ws)
    return pend


def item_bytes(it: dict, ws: str = config.WORKSPACE) -> bytes:
    """Байты файла набора (кроме описи) — те самые, что были при сборке: SHA-256 сходится."""
    if it['id'] == 'key':
        data = hostbackup.key_file(ws)
    else:
        hostbackup.ensure()
        r = db.q1('SELECT data FROM studio_host_backups WHERE workspace_id = %s AND id = %s', (ws, int(it['id'])))
        if not r:
            raise DriveError('копии уже нет в базе')
        data = bytes(r['data'])
    if _hash(data)[0] != it['sha256']:
        raise DriveError('файл изменился после плана — набор соберётся заново')
    return data


def file(item_id: str, ws: str = config.WORKSPACE) -> tuple:
    """Байты файла из набора дня (только то, что в нём есть)."""
    pend = db.get_setting(PENDING, None, ws) or {}
    it = next((i for i in pend.get('items') or [] if i['id'] == item_id), None)
    if not it:
        raise DriveError('такого файла в наборе дня нет')
    return it['name'], pend['manifest'].encode('utf-8') if item_id == 'manifest' else item_bytes(it, ws)


def _ok_file(it: dict, f: dict | None) -> str:
    """'' — файл на Диске тот же, что отдала Студия; иначе — что не так."""
    if not f:
        return 'нет на Диске'
    if f.get('trashed'):
        return 'в корзине'
    if str(f.get('size', '')) != str(it['bytes']):
        return f"размер {f.get('size')} вместо {it['bytes']}"
    if f.get('sha256Checksum'):
        return '' if f['sha256Checksum'].lower() == it['sha256'] else 'SHA-256 не сходится'
    if f.get('md5Checksum'):
        return '' if f['md5Checksum'].lower() == it['md5'] else 'MD5 не сходится'
    return 'Диск не дал контрольную сумму'


def report(body: dict, now: dt.datetime | None = None, ws: str = config.WORKSPACE) -> dict:
    """n8n после загрузки: body = {day, folder_id, uploaded: [{item_id или name, drive_id}], listing: [файлы папки от Диска]}.
    Сверяем каждый файл набора по ответу Диска; всё сошлось — говорим, что убрать (дубли этого дня и лишние наборы)."""
    now = _now(now)
    pend = db.get_setting(PENDING, None, ws) or {}
    day = str(body.get('day') or '')
    if not pend or pend.get('day') != day:
        raise DriveError('набора этого дня нет — план устарел')
    listing = [f for f in body.get('listing') or [] if isinstance(f, dict) and f.get('id')]
    byid = {f['id']: f for f in listing}
    by_name = {i['name']: i['id'] for i in pend['items']}
    up = {}
    for u in body.get('uploaded') or []:   # n8n шлёт item_id или имя файла (имена в наборе разные)
        if isinstance(u, dict) and u.get('drive_id'):
            iid = str(u.get('item_id') or by_name.get(str(u.get('name') or '')) or '')
            if iid:
                up[iid] = str(u['drive_id'])
    files, errors, mine = [], [], set()
    for it in pend['items']:
        did = up.get(it['id'], '')
        why = _ok_file(it, byid.get(did)) if did else 'не загрузился'
        files.append({'item': it['item'], 'name': it['name'], 'bytes': it['bytes'], 'sha_tail': it['sha256'][-8:], 'drive_id': did or None,
                      'ok': not why, **({'why': why} if why else {})})
        if why:
            errors.append(f"{it['name']}: {why}")
        else:
            mine.add(did)
    ok = not errors
    delete, kept = [], []
    ours = [f for f in listing if (f.get('appProperties') or {}).get('bsk') == 'copy'
            and DAY_RE.match(str((f.get('appProperties') or {}).get('day') or ''))]
    if ok:
        kept = sorted(keep_days({f['appProperties']['day'] for f in ours} | {day}), reverse=True)
        items_today = {i['item'] for i in pend['items']}
        for f in ours:
            a = f['appProperties']
            if a['day'] not in kept:
                delete.append(f['id'])
            elif a['day'] == day and a.get('item') in items_today and f['id'] not in mine:
                delete.append(f['id'])   # дубль этого дня от прошлой неудачной попытки
        if len(delete) > MAX_DELETE:
            errors.append(f'убрать нужно {len(delete)} файлов — больше {MAX_DELETE} за раз, не убираю: посмотри папку')
            delete = []
    st = state(ws)
    folder = str(body.get('folder_id') or '') or st.get('folder_id')
    last = {'day': day, 'at': now.isoformat(timespec='seconds'), 'ok': ok, 'files': files, 'errors': errors, 'notes': pend.get('notes') or [],
            'to_delete': len(delete), 'kept_days': kept, 'sets_on_drive': len({f['appProperties']['day'] for f in ours} | {day})}
    st = {**st, 'folder_id': folder, 'last': last,
          'history': ([{k: last[k] for k in ('day', 'at', 'ok', 'errors', 'to_delete')}] + (st.get('history') or []))[:14]}
    if ok:
        st['last_ok'] = {'day': day, 'at': last['at'], 'files': len(files), 'bytes': sum(f['bytes'] for f in files)}
        st.setdefault('first_ok_at', last['at'])
    db.set_setting(STATE, st, ws)
    if ok:
        db.audit('n8n', 'Копия на Google Диск сверена', {'day': day, 'files': len(files), 'to_delete': len(delete)}, ws)
    return {'ok': ok, 'errors': errors, 'delete': delete, 'kept_days': kept}


def deleted(ids: list, now: dt.datetime | None = None, ws: str = config.WORKSPACE) -> dict:
    st = state(ws)
    last = st.get('last') or {}
    last['deleted'] = len([i for i in ids or [] if i])
    last['deleted_at'] = _now(now).isoformat(timespec='seconds')
    db.set_setting(STATE, {**st, 'last': last}, ws)
    return {'ok': True, 'deleted': last['deleted']}


def status(ws: str = config.WORKSPACE) -> dict:
    """Коротко для backup_check / Настроек / алертов: где папка, последний набор и сверка, что держим."""
    st = state(ws)
    last = st.get('last') or {}
    return {'place': 'Google Диск', 'folder_name': FOLDER_NAME, 'folder_id': st.get('folder_id'),
            'folder_url': f"https://drive.google.com/drive/folders/{st['folder_id']}" if st.get('folder_id') else None,
            'keep': KEEP, 'first_ok_at': st.get('first_ok_at'), 'last_ok': st.get('last_ok'),
            'last': {k: last.get(k) for k in ('day', 'at', 'ok', 'errors', 'notes', 'files', 'to_delete', 'deleted', 'kept_days', 'sets_on_drive')}
            if last else None}
