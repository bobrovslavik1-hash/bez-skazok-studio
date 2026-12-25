"""Подпись выкладки (25.12, задача 84, «да» Алекса: «защитить main и проверять подпись коммита перед деплоем»).

Было: сервер раз в 2 минуты забирал всё, что лежит в main на GitHub, и запускал от root. Кто получил вход в GitHub — через 2 минуты получал и
сервер со всеми ключами. И ещё: код уходил на сервер раньше, чем GitHub успевал прогнать тесты.

Стало: сервер берёт только подписанный коммит. Подпись — HMAC-SHA256 его номера ключом из STUDIO_SECRET (секрет есть только на сервере, в GitHub
его нет). Номер коммита — отпечаток всего кода и всей истории: поменять хоть байт и оставить номер нельзя.
  • Подписать просит Claude (MCP deploy_tool) или Алекс кнопкой (Настройки → «🚀 Выкладка»). Студия ждёт, пока тесты этого коммита на GitHub
    позеленеют, и подписывает сама. Красные — не подписывает и пишет в Telegram.
  • Проверяет подпись deploy/signed.py от root до того, как новый код попал в папку сервера; сам update.sh тоже из уже проверенного кода.
  • Правки только в документах (папки studio, worker и deploy те же до байта) проходят без подписи: запускать в них нечего.
  • Откат: подписать прошлый коммит с mode=rollback — сервер вернётся на него за пару минут, тесты не ждём (этот код уже работал).
  • В main неподписанный код дольше ALERT_MIN минут — сообщение в Telegram: это или забытая подпись, или чужой в GitHub.
  • Запасной ход, если Студия не отвечает: на сервере от root записать полный номер коммита в /opt/n8n/.deploy-allow (RUNBOOK.md)."""
import datetime as dt
import hashlib
import hmac
import logging
import re
import time

import httpx

from . import config, db

log = logging.getLogger('studio.release')
REPO = 'bobrovslavik1-hash/bez-skazok-studio'
API = f'https://api.github.com/repos/{REPO}'
PERMIT, WANT, HOST, HIST, SEEN = 'deploy:permit', 'deploy:want', 'deploy:host', 'deploy:history', 'deploy:alerted'
MUST = 'Студия, n8n, pyflakes'      # без этой проверки коммит не считается проверенным (tests.yml)
GOOD = {'success', 'skipped', 'neutral'}
ASIDE = {'Репетиция восстановления', 'Сторож снаружи', 'check'}      # не про этот код: репетиция аварии и сторож снаружи ходят по расписанию — сервер лежит, а починку не подписать
CODE = ('studio', 'worker', 'deploy')   # те же папки, что в update.sh (same_code)
WAIT_MIN = 45                       # дольше тесты не идут — сказать и снять просьбу
ALERT_MIN = 15
RX_SHA = re.compile(r'^[0-9a-f]{7,40}$')


class ReleaseError(Exception):
    pass


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _iso(x: dt.datetime) -> str:
    return x.isoformat(timespec='seconds')


def _sign(sha: str, mode: str, at: str) -> str:
    """Как в deploy/signed.py (сверяет тест release_check): v1|номер|mode|время."""
    if len(config.SECRET) < 16:
        raise ReleaseError('на сервере нет STUDIO_SECRET — подписать нечем')
    k = hashlib.sha256(b'bez-skazok-deploy:' + config.SECRET.encode()).digest()
    return hmac.new(k, f'v1|{sha}|{mode}|{at}'.encode(), hashlib.sha256).hexdigest()


# ---------- GitHub (открытый репозиторий, без ключа: до 60 запросов в час) ----------
def _gh(path: str) -> dict:
    try:
        r = httpx.get(API + path, headers={'Accept': 'application/vnd.github+json', 'User-Agent': 'bez-skazok-studio'}, timeout=20, follow_redirects=True)
    except httpx.HTTPError as e:
        raise ReleaseError(f'GitHub не отвечает ({type(e).__name__})') from e
    if r.status_code in (403, 429):
        raise ReleaseError('GitHub просит подождать (лимит запросов)')
    if r.status_code in (404, 422):
        raise ReleaseError('на GitHub нет такого коммита')
    if r.status_code != 200:
        raise ReleaseError(f'GitHub ответил {r.status_code}')
    return r.json()


def resolve(ref: str) -> dict:
    """Короткий номер, 'main' или пусто → {sha, subject, author, at}; только то, что уже в main."""
    ref = (ref or 'main').strip().lower()
    if ref != 'main' and not RX_SHA.match(ref):
        raise ReleaseError('номер коммита — 7–40 знаков 0–9 a–f')
    c = _gh(f'/commits/{ref}')
    sha = c['sha']
    if ref != 'main' and _gh(f'/compare/{sha}...main').get('status') not in ('ahead', 'identical'):
        raise ReleaseError(f'коммита {sha[:7]} нет в main — сначала push в main')
    k = c.get('commit') or {}
    return {'sha': sha, 'subject': (k.get('message') or '').splitlines()[0][:200] if k.get('message') else '',
            'author': (k.get('author') or {}).get('name') or '', 'at': (k.get('committer') or {}).get('date')}


def _code(sha: str) -> tuple:
    """Отпечатки папок, из которых сервер что-то запускает: одинаковые — код тот же до байта."""
    t = {e['path']: e['sha'] for e in _gh(f'/git/trees/{sha}').get('tree') or []}
    return tuple(t.get(d) for d in CODE)


def ci_for(sha: str) -> dict:
    """ci(), а если поверх проверенного кода лежат только документы (на них GitHub тесты не гоняет) — итог того коммита, где код такой же."""
    t = ci(sha)
    if t['state'] != 'none':
        return t
    mine = _code(sha)
    for c in (_gh(f'/commits?sha={sha}&per_page=7') or [])[1:]:
        if _code(c['sha']) != mine:
            break
        x = ci(c['sha'])
        if x['state'] != 'none':
            return {**x, 'text': f"{x['text']} — в {c['sha'][:7]}, код тот же"}
    return t


def ci(sha: str) -> dict:
    """Проверки коммита на GitHub → {state: ok | wait | bad | none, text, checks}. Одна и та же проверка могла идти дважды (ветка и main) — смотрим последнюю."""
    runs = _gh(f'/commits/{sha}/check-runs?per_page=100').get('check_runs') or []
    last = {}
    for r in sorted(runs, key=lambda x: str(x.get('started_at') or '')):
        if r['name'] not in ASIDE:
            last[r['name']] = r
    if MUST not in last:
        return {'state': 'none', 'text': 'тесты ещё не начинались', 'checks': len(last)}
    busy = [n for n, r in last.items() if r.get('status') != 'completed']
    bad = [n for n, r in last.items() if r.get('status') == 'completed' and r.get('conclusion') not in GOOD]
    if bad:
        return {'state': 'bad', 'text': 'не прошли: ' + ', '.join(bad)[:200], 'checks': len(last)}
    if busy:
        return {'state': 'wait', 'text': 'идут: ' + ', '.join(busy)[:200], 'checks': len(last)}
    return {'state': 'ok', 'text': f'все зелёные ({len(last)})', 'checks': len(last)}


# ---------- подпись ----------
def _permit(sha: str, mode: str, by: str, note: str, why: str, subject: str, ws: str) -> dict:
    at = _iso(_now())
    p = {'sha': sha, 'mode': mode, 'at': at, 'sig': _sign(sha, mode, at), 'by': by, 'note': note[:200], 'ci': why, 'subject': subject[:200]}
    db.set_setting(PERMIT, p, ws)
    short = {k: p[k] for k in ('sha', 'mode', 'at', 'by', 'note', 'ci', 'subject')}
    db.set_setting(HIST, ([short] + (db.get_setting(HIST, None, ws) or []))[:20], ws)
    db.x('DELETE FROM studio_settings WHERE workspace_id = %s AND key = %s', (ws, WANT))
    db.audit(by, 'Выкладка: ' + ('откат подписан' if mode == 'rollback' else 'код подписан'), {'commit': sha[:7], 'ci': why, 'note': note[:200]}, ws)
    return short


def ask(ref: str = 'main', by: str = 'Claude', note: str = '', force: bool = False, ws: str = config.WORKSPACE) -> dict:
    """Подписать коммит из main. Тесты зелёные — сразу; ещё идут — запомнить и подписать, когда позеленеют. force — не ждать тестов (GitHub лежит)."""
    c = resolve(ref)
    if (db.get_setting(PERMIT, None, ws) or {}).get('sha') == c['sha']:
        return {'state': 'signed', 'text': f"коммит {c['sha'][:7]} уже подписан", **c}
    if force:
        p = _permit(c['sha'], 'forward', by, note, 'без тестов', c['subject'], ws)
        db.notify(f"⚠️ Код подписан без проверки тестами: {c['sha'][:7]} «{c['subject']}» ({by}{': ' + note if note else ''}).", 'deploy', ws)
        return {'state': 'signed', 'text': 'подписан без тестов — сервер возьмёт за 2–5 минут', **p}
    t = ci_for(c['sha'])
    if t['state'] == 'bad':
        raise ReleaseError(f"коммит {c['sha'][:7]} не подписан: тесты {t['text']}")
    if t['state'] == 'ok':
        return {'state': 'signed', 'text': 'подписан — сервер возьмёт за 2–5 минут', **_permit(c['sha'], 'forward', by, note, t['text'], c['subject'], ws)}
    db.set_setting(WANT, {**c, 'by': by, 'note': note[:200], 'asked_at': _iso(_now()), 'ci': t['text']}, ws)
    db.audit(by, 'Выкладка: ждём тесты', {'commit': c['sha'][:7], 'ci': t['text']}, ws)
    return {'state': 'waiting', 'text': f"подпишу сам, когда тесты позеленеют ({t['text']})", **c}


def rollback(ref: str = '', by: str = 'Claude', note: str = '', ws: str = config.WORKSPACE) -> dict:
    """Вернуть сервер на прошлый подписанный код. ref — номер из истории подписей; пусто — тот, что был перед нынешним."""
    hist = db.get_setting(HIST, None, ws) or []
    now = (db.get_setting(PERMIT, None, ws) or {}).get('sha')
    known = [h for h in hist if h['sha'] != now]
    if ref:
        known = [h for h in known if h['sha'].startswith(ref.strip().lower())] if RX_SHA.match(ref.strip().lower()) else []
    if not known:
        raise ReleaseError('такого кода нет среди подписанных раньше' if ref else 'возвращаться не к чему: прошлых подписей нет')
    h = known[0]
    p = _permit(h['sha'], 'rollback', by, note, 'этот код уже работал', h.get('subject') or '', ws)
    db.notify(f"↩️ Возвращаю прошлый код: {h['sha'][:7]} «{h.get('subject') or ''}». Сервер возьмёт за 2–5 минут.", 'deploy', ws)
    return {'state': 'signed', 'text': 'откат подписан — сервер возьмёт за 2–5 минут', **p}


def cancel(by: str = 'Claude', ws: str = config.WORKSPACE) -> dict:
    n = db.x('DELETE FROM studio_settings WHERE workspace_id = %s AND key = %s', (ws, WANT))
    if n:
        db.audit(by, 'Выкладка: просьба снята', {}, ws)
    return {'state': 'cancelled' if n else 'nothing'}


def unsigned(ws: str = config.WORKSPACE) -> bool:
    """В main лежит код, который никто не подписывал (после отката main новее сервера, но подписан — это не он)."""
    h = db.get_setting(HOST, None, ws) or {}
    known = {x.get('sha') for x in (db.get_setting(HIST, None, ws) or [])} | {(db.get_setting(PERMIT, None, ws) or {}).get('sha')}
    return bool(h.get('waiting')) and bool(h.get('main')) and h['main'] not in known


# ---------- фон ----------
def tick(ws: str = config.WORKSPACE, now: dt.datetime | None = None) -> str | None:
    """Просьба подписать → тесты позеленели? Неподписанный код в main слишком долго → сказать. → что сделал."""
    now = now or _now()
    w = db.get_setting(WANT, None, ws)
    if w:
        t = ci_for(w['sha'])
        age = (now - dt.datetime.fromisoformat(w['asked_at'])).total_seconds() / 60
        if t['state'] == 'ok':
            _permit(w['sha'], 'forward', w['by'], w.get('note') or '', t['text'], w.get('subject') or '', ws)
            return 'signed'
        if t['state'] == 'bad' or age > WAIT_MIN:
            db.x('DELETE FROM studio_settings WHERE workspace_id = %s AND key = %s', (ws, WANT))
            db.audit('Студия', 'Выкладка: не подписал', {'commit': w['sha'][:7], 'ci': t['text']}, ws)
            db.notify(f"⛔ Новый код {w['sha'][:7]} на сервер не пошёл: " + (t['text'] if t['state'] == 'bad' else f'тесты не закончились за {WAIT_MIN} минут')
                      + '. Работает прежний. Claude посмотрит.', 'deploy', ws)
            return 'refused'
        if t['text'] != w.get('ci'):
            db.set_setting(WANT, {**w, 'ci': t['text']}, ws)
        return 'waiting'
    h = db.get_setting(HOST, None, ws) or {}
    if unsigned(ws) and h.get('since') and now - dt.datetime.fromisoformat(h['since']) > dt.timedelta(minutes=ALERT_MIN) and db.get_setting(SEEN, None, ws) != h['main']:
        db.set_setting(SEEN, h['main'], ws)
        db.notify(f"⏸ На GitHub новый код без подписи: {h['main'][:7]} «{h.get('subject') or ''}» ({h.get('author') or '?'}). Сервер его не взял, работает прежний.\n"
                  'Выкладывал Claude — напиши ему «подпиши выкладку». Никто ничего не выкладывал — в GitHub чужой: смени пароль GitHub и напиши Claude «чужой в GitHub».', 'deploy', ws)
        return 'alerted'
    return None


def loop() -> None:
    time.sleep(30)
    while True:
        pause = 60
        try:
            r = tick()
            pause = 45 if r == 'waiting' else 60
        except ReleaseError as e:
            log.info('подпись выкладки: %s', e)
            pause = 180
        except Exception:   # фоновая задача не должна падать навсегда
            log.exception('подпись выкладки: ошибка')
        time.sleep(pause)


def status(ws: str = config.WORKSPACE) -> dict:
    """Для Настроек, MCP и сводки: что работает, что в main, что подписано, чего ждём."""
    h, p, w = db.get_setting(HOST, None, ws) or {}, db.get_setting(PERMIT, None, ws) or {}, db.get_setting(WANT, None, ws)
    return {'running': config.version(), 'host': h or None, 'waiting': unsigned(ws),
            'stack': db.get_setting('host:stack', None, ws),      # закреплённые версии: что ждёт, что обновили, что не вышло (deploy/stack.py)
            'permit': {k: p.get(k) for k in ('sha', 'mode', 'at', 'by', 'note', 'ci', 'subject')} if p else None,
            'asked': {k: w.get(k) for k in ('sha', 'subject', 'by', 'asked_at', 'ci')} if w else None, 'history': db.get_setting(HIST, None, ws) or []}
