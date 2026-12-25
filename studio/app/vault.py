"""Ключи внешних сервисов (Apify и др.).

Ключ вводит сам человек в Студии → Настройки → Ключи сервисов. Храним его зашифрованным (ключ шифра выводится из
STUDIO_SECRET сервера), наружу — ни в API, ни в MCP, ни в журнал — не отдаём: только «подключён, …последние 4 знака».

В копию базы строки key:* не входят (файл можно хранить где угодно). 23.12 (задача 80): до этого дня их не было ни в одной копии —
после смерти сервера Facebook, Threads, Instagram, Telegram-канал, Apify, Gemini пришлось бы подключать заново. Теперь они лежат в ночной копии
СЕКРЕТОВ (deploy/hostbackup.py → dump()) — так, как в базе: зашифрованными. Открывает их STUDIO_SECRET из studio.env, который в том же архиве,
а сам архив — только пароль Алекса. Обратно — load() из deploy/restore.sh.
"""
import base64
import datetime as dt
import hashlib
import json
import sys

from cryptography.fernet import Fernet, InvalidToken

from . import config, db

SERVICES = {'apify': 'Apify', 'meta_app_secret': 'Meta (Facebook) — секрет приложения', 'threads_app_secret': 'Threads — секрет приложения',
            'instagram_app_secret': 'Instagram — секрет приложения', 'gemini': 'Gemini (Google AI Studio)', 'anthropic': 'Claude (Anthropic)'}


def _fernet() -> Fernet:
    if not config.SECRET:
        raise RuntimeError('На сервере нет STUDIO_SECRET — ключи сервисов хранить нечем')
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b'bez-skazok-vault:' + config.SECRET.encode()).digest()))


def seal(value: str) -> str:
    """Зашифровать произвольный секрет (доступ к странице Facebook, к Threads) тем же ключом, что и ключи сервисов."""
    return _fernet().encrypt(value.encode()).decode()


def unseal(token: str) -> str | None:
    try:
        return _fernet().decrypt(str(token or '').encode()).decode()
    except (InvalidToken, ValueError):
        return None


def _check(service: str) -> str:
    if service not in SERVICES:
        raise ValueError('Неизвестный сервис')
    return service


def put(service: str, value: str, actor: str = '?', ws: str = config.WORKSPACE) -> dict:
    service, value = _check(service), (value or '').strip()
    if len(value) < 10 or len(value) > 500 or any(ch.isspace() for ch in value):
        raise ValueError('Ключ выглядит неполным: скопируй его целиком, без пробелов')
    db.set_setting('key:' + service, {'enc': _fernet().encrypt(value.encode()).decode(), 'last4': value[-4:],
                                      'set_at': dt.datetime.now(dt.timezone.utc).isoformat(), 'set_by': actor}, ws)
    db.audit(actor, 'service_key_set', {'service': service}, ws)  # сам ключ в журнал не пишем
    return info(service, ws)


def get(service: str, ws: str = config.WORKSPACE) -> str | None:
    rec = db.get_setting('key:' + _check(service), None, ws)
    if not rec or not rec.get('enc'):
        return None
    try:
        return _fernet().decrypt(rec['enc'].encode()).decode()
    except (InvalidToken, ValueError):
        return None


def info(service: str, ws: str = config.WORKSPACE) -> dict:
    rec = db.get_setting('key:' + _check(service), None, ws) or {}
    return {'service': service, 'name': SERVICES[service], 'set': bool(rec.get('enc')), 'last4': rec.get('last4'),
            'set_at': rec.get('set_at'), 'set_by': rec.get('set_by')}


def remove(service: str, actor: str = '?', ws: str = config.WORKSPACE) -> dict:
    db.x('DELETE FROM studio_settings WHERE workspace_id = %s AND key = %s', (ws, 'key:' + _check(service)))
    db.audit(actor, 'service_key_removed', {'service': service}, ws)
    return info(service, ws)


# ---------- ключи и входы в копию секретов и обратно (23.12, задача 80) ----------
FORMAT = 'bez-skazok-studio-keys'
SKIP = ('key:tgsession_pending',)      # недоделанный вход в Telegram: код из сообщения живёт минуты
NAMES = {'meta_fb': 'Facebook', 'meta_threads': 'Threads', 'meta_instagram': 'Instagram', 'telegram': 'Telegram-канал', 'tgsession': 'статистика Telegram-канала', 'b2': 'Backblaze B2 (копия под замком)',
         **SERVICES}


def _title(key: str, value) -> str:
    """Имя строки key:* для человека — без значений."""
    k, _, did = key[4:].partition('@')
    if k.startswith('login:'):
        return str((value or {}).get('name') or k)
    return NAMES.get(k, k) + (f' ({did})' if did else '')


def _tokens(v):
    """Все зашифрованные значения внутри строки (Fernet всегда начинается одинаково)."""
    if isinstance(v, str):
        if v.startswith('gAAAA'):
            yield v
    elif isinstance(v, (dict, list)):
        for x in (v.values() if isinstance(v, dict) else v):
            yield from _tokens(x)


def _dead(rows: list) -> list:
    """Строки, которые этой Студии не открыть (зашифрованы другим STUDIO_SECRET)."""
    return [_title(r['key'], r['value']) for r in rows if any(unseal(t) is None for t in _tokens(r['value']))]


def _rows() -> list:
    return db.q("SELECT workspace_id, key, value FROM studio_settings WHERE left(key, 4) = 'key:' AND NOT key = ANY(%s) ORDER BY workspace_id, key", (list(SKIP),))


def dump() -> dict:
    """Все ключи и входы Студии для копии секретов — как лежат в базе, зашифрованными. probe — чтобы при возврате сразу узнать свой STUDIO_SECRET.
    users (25.12) — кто входит в Студию: отпечаток пароля (scrypt), не сам пароль. После восстановления вход прежний."""
    return {'format': FORMAT, 'v': 1, 'at': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'), 'probe': seal('ok'), 'rows': _rows(),
            'users': db.q('SELECT workspace_id, login, name, pass_hash, role FROM studio_users ORDER BY id')}


def load(d: dict, dry: bool = False) -> dict:
    """Вернуть ключи и входы из копии. Что в базе уже есть — не трогаем. dry — только проверить, что открываются."""
    if not isinstance(d, dict) or d.get('format') != FORMAT:
        raise ValueError('это не копия ключей Студии')
    if unseal(d.get('probe')) != 'ok':
        raise ValueError('STUDIO_SECRET в studio.env другой — этими ключами Студия не откроет то, что в копии')
    rows = [r for r in d.get('rows') or [] if str(r.get('key') or '').startswith('key:')]
    done, kept = [], []
    for r in rows:
        n = 0 if dry else db.x('INSERT INTO studio_settings (workspace_id, key, value, updated_at) VALUES (%s, %s, %s, now()) ON CONFLICT DO NOTHING',
                               (r['workspace_id'], r['key'], db.Jsonb(r['value'])))
        (done if n else kept).append(_title(r['key'], r['value']))
    users = [u for u in d.get('users') or [] if u.get('login') and str(u.get('pass_hash') or '').startswith('scrypt$')]
    if not dry:
        for u in users:
            db.x('INSERT INTO studio_users (workspace_id, login, name, pass_hash, role) VALUES (%s, %s, %s, %s, %s) ON CONFLICT (login) DO NOTHING',
                 (u['workspace_id'], u['login'], u.get('name'), u['pass_hash'], u.get('role') or 'owner'))
    if done:
        db.audit('восстановление', 'keys_restored', {'keys': len(done), 'users': len(users)})
    return {'total': len(rows), 'added': done, 'kept': [] if dry else kept, 'dead': _dead(rows), 'users': [u['login'] for u in users]}


def main(argv: list) -> int:
    """Для сервера: python -m app.vault export | import [--dry] < копия | check. Наружу значения выходят только зашифрованными, а import и check печатают имена."""
    cmd = argv[0] if argv else ''
    if cmd not in ('export', 'import', 'check'):
        return 2
    db.init()
    try:
        if cmd == 'export':
            print(json.dumps(dump(), ensure_ascii=False))
        elif cmd == 'check':
            rows = _rows()
            dead = _dead(rows)
            print(f'{len(rows)} шт.' + (f", не открываются: {', '.join(dead)}" if dead else ', все открываются'))
            return 1 if dead else 0
        else:
            dry = '--dry' in argv
            try:
                r = load(json.loads(sys.stdin.buffer.read()), dry)
            except ValueError as e:
                print(f'ключи и входы Студии не вернулись: {e if e.__class__ is ValueError else "файл не читается"}')
                return 1
            print(f"ключи и входы Студии: в копии {r['total']}" + (', открываются' if dry and not r['dead'] else '' if dry else f", вернулись {len(r['added'])}" + (f" ({', '.join(r['added'])})" if r['added'] else ''))
                  + (f", уже были {len(r['kept'])}" if r['kept'] else '') + (f", НЕ открываются: {', '.join(r['dead'])}" if r['dead'] else '')
                  + (f"\nвход в Студию прежний: {', '.join(r['users'])} — тот же пароль" if r['users'] and not dry else ''))
            return 1 if r['dead'] else 0
    finally:
        db.close()
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
