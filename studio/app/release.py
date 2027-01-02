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
  • Запасной ход, если Студия не отвечает: на сервере от root записать полный номер коммита в /opt/n8n/.deploy-allow (RUNBOOK.md).

02.01.2027 (задача 103, Алекс: «закрой код, чтобы никто не видел»). Репозиторий закрыт, спросить GitHub без ключа доступа нельзя, а лишний секрет не
нужен: что лежит в main и чем кончились проверки, раз в 2 минуты приносит сервер (deploy/repo_state.py → deploy:repo и deploy:seen) — он забирает код
своим ключом «только чтение». GitHub напрямую спрашиваем, только если сервер молчит, — так работало, пока код был открыт.
У закрытого кода проверки на GitHub платные сверх 2000 минут в месяц, поэтому тесты сервера монтажа (час машинного времени) он сам не гоняет: менялась
папка worker — их гоняет Claude в чате и передаёт итог (tests='монтаж 62/62'). Кончились минуты — так же можно передать и «Студия 120/120»."""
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
REPO_ST, REPO_AT = 'deploy:repo', 'deploy:seen'      # что сервер видит на GitHub и когда смотрел (deploy/repo_state.py)
FRESH_MIN = 15                      # сервер смотрит раз в 2 минуты; молчит дольше — спрашиваем GitHub сами
MUST = 'Студия, n8n, pyflakes'      # без этой проверки коммит не считается проверенным (tests.yml)
GOOD = {'success', 'skipped', 'neutral'}
ASIDE = {'Репетиция восстановления', 'Сторож снаружи', 'check'}      # не про этот код: репетиция аварии и сторож снаружи ходят по расписанию — сервер лежит, а починку не подписать
CODE = ('studio', 'worker', 'deploy')   # те же папки, что в update.sh (same_code)
WAIT_MIN = 45                       # дольше тесты не идут — сказать и снять просьбу
ALERT_MIN = 15
RX_SHA = re.compile(r'^[0-9a-f]{7,40}$')
RX_TESTS = re.compile(r'(студия|монтаж)[^\d/]{0,20}(\d{1,4})\s*/\s*(\d{1,4})', re.I)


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


# ---------- что видит сервер (закрытый код, 02.01.2027) ----------
def repo(ws: str = config.WORKSPACE) -> dict | None:
    """{at, way, open, key, key_ok, head, commits} — или None: сервер ещё старый или давно молчит."""
    at = (db.get_setting(REPO_AT, None, ws) or {}).get('at')      # сначала время, потом список: он может оказаться только свежее
    r = db.get_setting(REPO_ST, None, ws)
    try:
        return {**r, 'at': at} if r and r.get('commits') and _now() - dt.datetime.fromisoformat(at) < dt.timedelta(minutes=FRESH_MIN) else None
    except (TypeError, ValueError):
        return None


def _find(r: dict, ref: str) -> dict | None:
    return r['commits'][0] if ref == 'main' else next((c for c in r['commits'] if c['sha'].startswith(ref)), None)


def _card(c: dict) -> dict:
    return {k: c.get(k) for k in ('sha', 'subject', 'author', 'at')}


def said(tests: str) -> dict:
    """«Студия 120/120, монтаж 62/62» → {'студия': '120/120', 'монтаж': '62/62'}. Прошло не всё — ошибка: такой код не подписываем."""
    out = {}
    for name, a, b in RX_TESTS.findall(tests or ''):
        if a != b or a == '0':
            raise ReleaseError(f'тесты в чате прошли не все: {name.lower()} {a}/{b}')
        out[name.lower()] = f'{a}/{b}'
    return out


def judge(c: dict, r: dict, tests: str = '') -> dict:
    """Проверен ли коммит → {state: ok | wait | bad, text}. Студия и n8n — метка GitHub у него или у прошлого коммита с тем же кодом (поверх могли лечь
    только документы); сервер монтажа — только если его папка не та, что уже работает. Итог из чата (tests) закрывает то, чего GitHub не проверял."""
    told, parts, wait = said(tests), [], []
    i, mark, where = r['commits'].index(c), c.get('ci'), ''
    for x in r['commits'][i + 1:] if not mark else []:
        if x['code'] != c['code']:
            break
        if x.get('ci'):
            mark, where = x['ci'], f" в {x['sha'][:7]}, код тот же"
            break
    if mark == 'bad':
        return {'state': 'bad', 'text': 'не прошли: Студия и n8n' + where}
    if mark == 'ok':
        parts.append('Студия и n8n — GitHub' + where)
    elif 'студия' in told:
        parts.append(f"Студия и n8n — {told['студия']} в чате")
    else:
        wait.append('Студия и n8n')
    worker = c['code'][CODE.index('worker')]
    if worker != (r.get('head') or {}).get('code', [None] * 3)[CODE.index('worker')]:
        if c.get('worker') == 'bad':
            return {'state': 'bad', 'text': 'не прошли: сервер монтажа'}
        if c.get('worker') == 'ok':
            parts.append('монтаж — GitHub')
        elif 'монтаж' in told:
            parts.append(f"монтаж — {told['монтаж']} в чате")
        else:
            wait.append('сервер монтажа' + ('' if r.get('open') else ' (у закрытого кода GitHub его сам не проверяет: прогони в чате и передай tests)'))
    if wait:
        return {'state': 'wait', 'text': 'ждём: ' + ', '.join(wait)}
    return {'state': 'ok', 'text': ', '.join(parts)}


# ---------- GitHub напрямую (пока код открыт, без ключа: до 60 запросов в час) ----------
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


def _ref(ref: str) -> str:
    ref = (ref or 'main').strip().lower()
    if ref != 'main' and not RX_SHA.match(ref):
        raise ReleaseError('номер коммита — 7–40 знаков 0–9 a–f')
    return ref


def resolve(ref: str) -> dict:
    """Короткий номер, 'main' или пусто → {sha, subject, author, at}; только то, что уже в main."""
    ref = _ref(ref)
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


def _hold(w: dict, ws: str) -> dict:
    """Запомнить просьбу подписать; подпишет tick()."""
    db.set_setting(WANT, w, ws)
    db.audit(w['by'], 'Выкладка: ждём тесты', {'commit': (w.get('sha') or w['ref'])[:7], 'ci': w['ci']}, ws)
    return {'state': 'waiting', 'text': f"подпишу сам, когда тесты позеленеют ({w['ci']})", **{k: w.get(k) for k in ('sha', 'subject', 'author', 'at')}}


def ask(ref: str = 'main', by: str = 'Claude', note: str = '', force: bool = False, ws: str = config.WORKSPACE, tests: str = '') -> dict:
    """Подписать коммит из main. Тесты зелёные — сразу; ещё идут — запомнить и подписать, когда позеленеют. force — не ждать тестов (GitHub лежит).
    tests — итог полного прогона в чате («Студия 120/120, монтаж 62/62») для того, что GitHub не проверял."""
    ref, r = _ref(ref), repo(ws)
    tests = tests if said(tests) else note if said(note) else ''      # чат, открытый до 02.01, параметра tests не видит — берём из заметки
    c = _find(r, ref) if r else resolve(ref)
    if r and not force and (ref == 'main' or c is None):
        # сервер смотрит на GitHub раз в 2 минуты: только что выложенного он ещё не видел, а «main» без номера — это то, что лежит там сейчас
        return _hold({'ref': ref, 'sha': '', 'by': by, 'note': note[:200], 'tests': tests, 'asked_at': _iso(_now()), 'ci': 'сервер увидит новый код за 2 минуты'}, ws)
    if c is None:
        raise ReleaseError(f'коммита {ref[:7]} нет среди последних {len(r["commits"])} в main')
    c, full = (_card(c), c) if r else (c, None)
    if (db.get_setting(PERMIT, None, ws) or {}).get('sha') == c['sha']:
        return {'state': 'signed', 'text': f"коммит {c['sha'][:7]} уже подписан", **c}
    if force:
        p = _permit(c['sha'], 'forward', by, note, 'без тестов', c['subject'], ws)
        db.notify(f"⚠️ Код подписан без проверки тестами: {c['sha'][:7]} «{c['subject']}» ({by}{': ' + note if note else ''}).", 'deploy', ws)
        return {'state': 'signed', 'text': 'подписан без тестов — сервер возьмёт за 2–5 минут', **p}
    t = judge(full, r, tests) if r else ci_for(c['sha'])
    if t['state'] == 'bad':
        raise ReleaseError(f"коммит {c['sha'][:7]} не подписан: тесты {t['text']}")
    if t['state'] == 'ok':
        return {'state': 'signed', 'text': 'подписан — сервер возьмёт за 2–5 минут', **_permit(c['sha'], 'forward', by, note, t['text'], c['subject'], ws)}
    return _hold({**c, 'ref': ref, 'by': by, 'note': note[:200], 'tests': tests, 'asked_at': _iso(_now()), 'ci': t['text']}, ws)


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
        r, age = repo(ws), (now - dt.datetime.fromisoformat(w['asked_at'])).total_seconds() / 60
        t, name = None, (w.get('sha') or w.get('ref') or 'main')[:7]
        if r:
            c = _find(r, w['sha']) if w.get('sha') else _find(r, w.get('ref') or 'main') if (w.get('ref') or 'main') != 'main' or dt.datetime.fromisoformat(r['at']) > dt.datetime.fromisoformat(w['asked_at']) else None
            if c and not w.get('sha'):      # сервер дошёл до того, что просили: дальше ждём именно этот коммит
                w = {**w, **_card(c)}
                db.set_setting(WANT, w, ws)
                name = c['sha'][:7]
                if (db.get_setting(PERMIT, None, ws) or {}).get('sha') == c['sha']:
                    db.x('DELETE FROM studio_settings WHERE workspace_id = %s AND key = %s', (ws, WANT))
                    return 'already'
            t = judge(c, r, w.get('tests') or '') if c else {'state': 'wait' if age < 10 else 'bad', 'text': w['ci'] if age < 10 else 'такого коммита нет в main'}
        elif w.get('sha'):
            t = ci_for(w['sha'])
        else:
            t = {'state': 'wait', 'text': 'сервер давно не смотрел на GitHub'}
        if t['state'] == 'ok':
            _permit(w['sha'], 'forward', w['by'], w.get('note') or '', t['text'], w.get('subject') or '', ws)
            return 'signed'
        if t['state'] == 'bad' or age > WAIT_MIN:
            db.x('DELETE FROM studio_settings WHERE workspace_id = %s AND key = %s', (ws, WANT))
            db.audit('Студия', 'Выкладка: не подписал', {'commit': name, 'ci': t['text']}, ws)
            db.notify(f"⛔ Новый код {name} на сервер не пошёл: " + (t['text'] if t['state'] == 'bad' else f"тесты не закончились за {WAIT_MIN} минут ({t['text']})")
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
    h, p, w, r = db.get_setting(HOST, None, ws) or {}, db.get_setting(PERMIT, None, ws) or {}, db.get_setting(WANT, None, ws), repo(ws)
    return {'running': config.version(), 'host': h or None, 'waiting': unsigned(ws),
            'repo': {k: r.get(k) for k in ('at', 'way', 'open', 'key', 'key_ok')} if r else None,      # открыт ли код всем и принял ли GitHub ключ сервера (открытая половина — не секрет)
            'stack': db.get_setting('host:stack', None, ws),      # закреплённые версии: что ждёт, что обновили, что не вышло (deploy/stack.py)
            'permit': {k: p.get(k) for k in ('sha', 'mode', 'at', 'by', 'note', 'ci', 'subject')} if p else None,
            'asked': {k: w.get(k) for k in ('sha', 'subject', 'by', 'asked_at', 'ci')} if w else None, 'history': db.get_setting(HIST, None, ws) or []}
