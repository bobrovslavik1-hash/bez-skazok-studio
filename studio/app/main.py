"""«Студия» конвейера «Без сказок»: веб-панель + API + MCP-вход для Claude."""
import datetime as dt
import hmac
import json
import logging
import os
import re
import threading
import time
import urllib.parse
from contextlib import asynccontextmanager

from fastapi import Body, Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from . import ahead, alerts, analyst, apify, auth, avto, b2, backup, catalog, factory, gdrive, hostbackup, loginwatch, config, connections, content, costs, cover, cuts, db, directions, feeds, freshness, hostwatch, live, livevideo, loginhealth, logs, look, mainstats, memory, meta, montage, monthpack, n8n, n8nprune, prompter, peers, pubtexts, release, remote, say, scenedir, schedule, services, sources, speech, stats, storage, telegram, tidy, vault, versions, video_review, ytdeep, comments, tgdeep, funnel, competitors, words, voice, botstats, insfix, shorts, steps, scriptwork, claude, quickshort, outbox, whatworks
from .flow import runs as flow
from .mcp_server import mcp

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(name)s %(levelname)s %(message)s')
log = logging.getLogger('studio')
logging.getLogger('httpx').setLevel(logging.WARNING)
MCP_APP = mcp.streamable_http_app()


def scanner() -> None:
    time.sleep(15)
    while True:
        try:
            n = costs.scan_once()
            if n:
                log.info('расходы: обработано новых запусков %s', n)
            costs.check_alert()
        except Exception:  # фоновая задача не должна падать навсегда
            log.exception('ошибка фонового подсчёта расходов')
        time.sleep(config.SCAN_EVERY_SEC)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init()
    try:   # 26.12 задача 90: в Telegram — только то, где нужен Алекс; остальное база помечает тихим и оставляет в Студии
        outbox.ensure()
    except Exception as e:  # noqa — без фильтра сообщения идут, как раньше
        log.warning('тихие сообщения: %s', e)
    try:   # 18.12 задача 68: первая версия пресета кадра коротких новостей (раз; есть — ничего не делает)
        shorts.ensure()
    except Exception as e:  # noqa
        log.warning('короткие новости: пресет по умолчанию не записан: %s', e)
    threading.Thread(target=scanner, name='costs-scanner', daemon=True).start()
    threading.Thread(target=sources.loop, name='sources-collector', daemon=True).start()
    threading.Thread(target=catalog.loop, name='catalog-check', daemon=True).start()
    threading.Thread(target=hostwatch.loop, name='host-watch', daemon=True).start()
    threading.Thread(target=meta.loop, name='meta-refresh', daemon=True).start()
    threading.Thread(target=meta.queue_loop, name='meta-queue', daemon=True).start()
    threading.Thread(target=pubtexts.loop, name='pub-texts', daemon=True).start()
    threading.Thread(target=cover.loop, name='covers', daemon=True).start()
    threading.Thread(target=montage.loop, name='montage-table', daemon=True).start()
    threading.Thread(target=shorts.desk_loop, name='shorts-desk', daemon=True).start()   # стол коротких: конец пересборки (19.12)
    threading.Thread(target=schedule.loop, name='publish-schedule', daemon=True).start()
    threading.Thread(target=stats.loop, name='stats-collect', daemon=True).start()
    threading.Thread(target=versions.loop, name='versions', daemon=True).start()
    threading.Thread(target=insfix.loop, name='insert-fix', daemon=True).start()   # ремонт вставок до записи (14.12, задача 47, fx_insert_fix)
    threading.Thread(target=ahead.loop, name='ahead', daemon=True).start()   # «Перелёт» к темам — до записи (28.12, задача 96)
    threading.Thread(target=say.loop, name='say-marks', daemon=True).start()   # ударения у трудных имён в суфлёре (29.12, задача 100, fx_say_marks)
    threading.Thread(target=scenedir.loop, name='scene-director', daemon=True).start()   # живые сцены к каждому выпуску (28.12, задача 94, fx_scene_dir)
    threading.Thread(target=factory.loop, name='factory-short', daemon=True).start()   # вставки коротких 9:16 в коде (23.12, задача 79, fx_factory_py)
    threading.Thread(target=livevideo.loop, name='live-video', daemon=True).start()   # живое видео по сюжетам (23.12, задача 76, fx_live_video)
    threading.Thread(target=steps.loop, name='steps', daemon=True).start()   # шаги выпуска: сверка планов монтажа (22.12, задача 70)
    threading.Thread(target=tidy.loop, name='tidy-published', daemon=True).start()   # уборка после публикации (05.12, fx_tidy)
    threading.Thread(target=memory.loop, name='memory-passports', daemon=True).start()   # паспорта выпусков для памяти (08.12, fx_memory)
    threading.Thread(target=monthpack.loop, name='month-daybook', daemon=True).start()   # фон дня для месячной статистики (10.12, fx_month_stats)
    threading.Thread(target=alerts.loop, name='alerts', daemon=True).start()   # алерты в Telegram: только срочное (10.12, Аналитик шаги 1–2, fx_alerts)
    threading.Thread(target=analyst.loop, name='month-report', daemon=True).start()
    threading.Thread(target=whatworks.loop, name='what-works', daemon=True).start()   # 29.12: что было на экране готовых роликов — для «Что заходит»
    threading.Thread(target=comments.loop, name='comments', daemon=True).start()   # комментарии FB/Threads и тон (11.12, Аналитик шаг 6, fx_comments)
    threading.Thread(target=tgdeep.loop, name='tg-stats', daemon=True).start()
    threading.Thread(target=competitors.loop, name='competitors', daemon=True).start()   # чужие каналы раз в сутки после 05:00 (11.12, Аналитик шаг 8, fx_competitors)   # Telegram-канал подробно раз в сутки (11.12, Аналитик шаг 7, fx_tg_stats)
    threading.Thread(target=voice.loop, name='voice', daemon=True).start()   # тембр и подача голоса: /voice по готовому ролику, раз в 30 мин (11.12, Аналитик шаг 10, fx_retention_plus)
    threading.Thread(target=words.loop, name='words', daemon=True).start()   # слова и упаковка: метки раз в час, эмоция Haiku раз в сутки (11.12, Аналитик шаг 9, fx_words)
    threading.Thread(target=funnel.loop, name='funnel-bot', daemon=True).start()   # метки «Старт», заявки и вступления по ссылкам (11.12, шаг 7)
    threading.Thread(target=video_review.loop, name='video-review', daemon=True).start()   # разбор видео по смыслу: кадры горячих мест → Gemini (11.12, Аналитик шаг 5, fx_video_review)   # месячный отчёт сам 3-го числа (10.12, Аналитик шаг 3, fx_auto_report)
    threading.Thread(target=avto.loop, name='avto', daemon=True).start()   # «Автоматизация»: папка с телефона → монтаж → превью (02.01, задача 102, fx_avto)
    threading.Thread(target=b2.loop, name='b2-copy', daemon=True).start()   # копия под замком в Backblaze B2 раз в сутки (25.12, задача 84)
    threading.Thread(target=release.loop, name='release', daemon=True).start()   # подпись выкладки: ждёт зелёных тестов (25.12, задача 84)
    threading.Thread(target=n8nprune.loop, name='n8n-prune', daemon=True).start()   # пустые запуски n8n — вон через 6 часов (25.12, задача 84)
    threading.Thread(target=freshness.loop, name='freshness', daemon=True).start()   # не устарели ли закреплённые версии, раз в неделю (25.12, задача 84)
    threading.Thread(target=loginhealth.loop, name='login-health', daemon=True).start()   # входы сервисов: когда кончатся, раз в сутки (25.12, задача 84)
    try:   # движок процессов (23.12, задача 80): свои процессы вместо n8n, каждый — со своим переключателем
        flow.start()
    except Exception:  # noqa — без движка Студия работает как раньше, процессы ведёт n8n
        log.exception('движок процессов не запустился')
    async with mcp.session_manager.run():
        yield
    await run_in_threadpool(flow.shutdown)
    try:
        await run_in_threadpool(hostwatch.went_down)
    except Exception:  # noqa
        log.warning('отметка «выключилась сама» не записалась')
    db.close()


app = FastAPI(title='Студия «Без сказок»', lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


class McpGate:
    """Пускает в /mcp только с токеном: заголовок Authorization: Bearer …, X-Studio-Key или адрес /mcp/<токен>."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'http' and (scope['path'] == '/mcp' or scope['path'].startswith('/mcp/')):
            token, path, ok = config.MCP_TOKEN, scope['path'], False
            if token:
                headers = {k.decode('latin-1').lower(): v.decode('latin-1') for k, v in scope.get('headers', [])}
                if hmac.compare_digest(headers.get('authorization', ''), 'Bearer ' + token) or \
                        hmac.compare_digest(headers.get('x-studio-key', ''), token):
                    ok = True
                elif path == '/mcp/' + token or path.startswith('/mcp/' + token + '/'):
                    ok, path = True, '/mcp' + path[len('/mcp/' + token):]
            if not ok:
                body = json.dumps({'error': 'нужен токен Студии'}, ensure_ascii=False).encode()
                await send({'type': 'http.response.start', 'status': 401,
                            'headers': [(b'content-type', b'application/json; charset=utf-8'), (b'content-length', str(len(body)).encode())]})
                await send({'type': 'http.response.body', 'body': body})
                db.audit('mcp', 'denied', {'path': scope['path'][:12] + '…'})
                return
            if path in ('/mcp', ''):
                path = '/mcp/'
            scope = dict(scope, path=path, raw_path=path.encode())
        await self.inner(scope, receive, send)


BUILD = config.version().get('commit') or 'dev'      # version.txt лежит внутри образа: у одного запуска Студии версия одна


@app.middleware('http')
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault('X-Content-Type-Options', 'nosniff')
    resp.headers.setdefault('Referrer-Policy', 'same-origin')
    if not request.url.path.startswith('/mcp'):
        resp.headers.setdefault('X-Frame-Options', 'DENY')
        # media-src: видео выпуска и шортсы лежат на адресе сервера монтажа, а Студия — на своём поддомене
        resp.headers.setdefault('Content-Security-Policy', "default-src 'self'; img-src 'self' data: https:; media-src 'self' https:; "
                                                          "style-src 'self' 'unsafe-inline'; "
                                                          "script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'")
    if request.url.path.startswith('/api/'):
        resp.headers.setdefault('Cache-Control', 'no-store')
        resp.headers.setdefault('X-Studio-Version', BUILD)      # 01.01: открытая вкладка узнаёт, что вышел новый код, и обновляется сама (app.js, freshen)
    if config.COOKIE_SECURE:   # 18.12 (задача 62): браузер ходит в Студию только по HTTPS
        resp.headers.setdefault('Strict-Transport-Security', 'max-age=31536000')
    resp.headers.setdefault('Permissions-Policy', 'camera=(), microphone=(self), geolocation=()')
    return resp


@app.exception_handler(n8n.N8nError)
async def n8n_error(request: Request, exc: n8n.N8nError):
    return JSONResponse({'detail': str(exc)}, status_code=503)


def download(obj, name: str) -> Response:
    body = json.dumps(obj, ensure_ascii=False, indent=2, default=str)
    return Response(body, media_type='application/json; charset=utf-8',
                    headers={'Content-Disposition': f'attachment; filename="{name}"'})


def stamp() -> str:
    return dt.datetime.now().strftime('%Y%m%d-%H%M')


# ---------- без входа ----------
@app.get('/api/health')
def health():
    return {'ok': True, 'version': config.version()}


@app.post('/api/login')
async def login(request: Request):
    ip = request.headers.get('x-forwarded-for', request.client.host if request.client else '?').split(',')[0].strip()
    if auth.too_many_attempts(ip):
        raise HTTPException(429, 'Слишком много попыток. Подожди час.')
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(400, 'Неверный запрос')
    u = auth.login(str(body.get('login', '')), str(body.get('password', '')))
    if not u:
        auth.note_failure(ip)
        db.audit(str(body.get('login', ''))[:60], 'login_failed', {'ip': ip})
        if auth.too_many_attempts(ip):   # 18.12 (задача 62): упёрся в лимит — сообщение (раз в 6 ч на адрес)
            loginwatch.background(loginwatch.check_brute, ip, str(body.get('login', '')), auth.failures(ip))
        raise HTTPException(401, 'Неверный логин или пароль')
    db.audit(u['login'], 'login', {'ip': ip})
    loginwatch.background(loginwatch.check_login, u['login'], ip, request.headers.get('user-agent', '')[:300], u['workspace_id'])   # вход из нового места
    resp = JSONResponse({'ok': True, 'user': {'login': u['login'], 'name': u['name'], 'role': u['role']}})
    resp.set_cookie(auth.COOKIE, auth.make_cookie(u['id']), max_age=auth.MAX_AGE, httponly=True, secure=config.COOKIE_SECURE, samesite='lax')
    return resp


@app.post('/api/logout')
def logout():
    resp = JSONResponse({'ok': True})
    resp.delete_cookie(auth.COOKIE)
    return resp


# ---------- со входом ----------
@app.get('/api/me')
def me(user=Depends(auth.current_user)):
    return {'user': user, 'version': config.version()}


@app.get('/api/overview')
def overview(user=Depends(auth.current_user)):
    return services.overview()


@app.get('/api/appearance')
def appearance(user=Depends(auth.current_user)):
    """Обои и кот-талисман — общие для всех устройств кабинета (тема — своя на каждом устройстве)."""
    return look.get(user['workspace_id'])


@app.put('/api/appearance')
async def appearance_save(request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    b = await _body(request)
    return _src_errors(look.save, {k: b[k] for k in ('wall', 'mascot') if k in b}, user['login'], user['workspace_id'])


@app.post('/api/appearance/photo')
async def appearance_photo_save(request: Request, user=Depends(auth.current_user)):
    """Своё фото для обоев: {"data": "<base64 JPEG/PNG/WebP>"} до 3 МБ (браузер сам уменьшает и пересохраняет в JPEG)."""
    auth.require_write(request)
    b = await _body(request)
    return await run_in_threadpool(_src_errors, look.save_photo, b.get('data'), user['login'], user['workspace_id'])


@app.delete('/api/appearance/photo')
async def appearance_photo_drop(request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    return _src_errors(look.drop_photo, user['login'], user['workspace_id'])


@app.get('/api/appearance/photo')
def appearance_photo(user=Depends(auth.current_user)):
    p = look.photo(user['workspace_id'])
    if not p:
        raise HTTPException(404, 'Своего фото нет')
    # адрес с ?v=<время загрузки> — новое фото получает новый адрес, старое можно держать в кэше браузера
    return Response(p[1], media_type=p[0], headers={'Cache-Control': 'private, max-age=31536000, immutable', 'X-Content-Type-Options': 'nosniff'})


@app.get('/api/stats')
def stats_overview(user=Depends(auth.current_user)):
    """Статистика: направления с опубликованными выпусками и итогами по числам."""
    return _src_errors(stats.directions, user['workspace_id'])


@app.get('/api/whatworks')
def whatworks_page(direction: str = 'news', days: int = 60, user=Depends(auth.current_user)):
    """(29.12) «Что заходит»: признаки выпусков против результатов и что было на экране, когда уходили. Считает код, кэш 6 часов."""
    return _src_errors(whatworks.build, direction or 'news', user['workspace_id'], max(30, min(180, days)))


@app.get('/api/mainstats')
def mainstats_page(direction: str = 'news', days: int = 30, month: str = '', user=Depends(auth.current_user)):
    """(25.12, задача 85) «Главное»: восемь чисел направления за 7 или 30 дней против такого же отрезка до них, лучшие и худшие, выводы.
    month='2026-12' — те же числа за месяц (верх экрана «Месяц»). Только чтение, считает код."""
    ws = user['workspace_id']
    return _src_errors(mainstats.month, direction or 'news', month, ws) if month else _src_errors(mainstats.page, direction or 'news', days, ws)


@app.get('/api/twenty')
def twenty_page(direction: str = 'news', n: int = 0, user=Depends(auth.current_user)):
    """(29.12, задача 99) «20 выпусков»: длинные выпуски двадцатками по порядку выхода — числа и выводы. n — номер двадцатки, 0 — последняя полная."""
    from . import twenty
    return _src_errors(twenty.page, direction or 'news', n, user['workspace_id'])


@app.get('/api/stats/{did}')
def stats_direction(did: str, user=Depends(auth.current_user)):
    """Выпуски направления с числами по площадкам."""
    return _src_errors(stats.by_direction, did, user['workspace_id'])


@app.get('/api/speech')
def speech_report(direction: str = '', user=Depends(auth.current_user)):
    """Разбор речи по записям направления: три показателя, флаги цифр, обороты (считает n8n К9 кодом)."""
    return _src_errors(speech.report, direction, 30, user['workspace_id'])


@app.get('/api/ytdeep')
def ytdeep_page(direction: str = 'news', user=Depends(auth.current_user)):
    """(09.12, этап 3) «YouTube подробно»: CTR обложки, кривая удержания, откуда пришли, снимки на 1/7/30 день, метки — по выпускам
    направления; CTR по шаблонам обложки; как идёт сбор. Только чтение."""
    return _src_errors(ytdeep.page, direction or 'news', user['workspace_id'])


@app.get('/api/monthpack')
def monthpack_get(direction: str = 'news', month: str = '', fmt: str = 'brief', user=Depends(auth.current_user)):
    """(10.12, этап 4) Месячный пакет направления: brief — сводка для экрана «Месяц», json — весь пакет файлом, csv — таблица выпусков
    файлом (Excel / Google Таблицы). Только чтение: числа считает код."""
    full = fmt in ('json', 'full')
    pack = _src_errors(monthpack.build, direction or 'news', month, fmt == 'full', user['workspace_id'])
    name = f"month-{pack['direction']['id']}-{pack['month']}"
    if fmt == 'csv':
        return Response(monthpack.to_csv(pack), media_type='text/csv; charset=utf-8',
                        headers={'Content-Disposition': f'attachment; filename="{name}.csv"'})
    if full:
        return Response(json.dumps(pack, ensure_ascii=False, indent=1, default=str), media_type='application/json; charset=utf-8',
                        headers={'Content-Disposition': f'attachment; filename="{name}.json"'})
    return monthpack.brief(pack)


@app.get('/api/experiments')
def experiments_list(direction: str = '', user=Depends(auth.current_user)):
    """Журнал экспериментов направления (что меняли, с какого числа, метрика и порог, чем закончилось)."""
    return {'experiments': _src_errors(monthpack.exp_list, direction, user['workspace_id']), 'metrics': monthpack.METRICS,
            'flag_on': monthpack.flag_on(direction or 'news', user['workspace_id'])}


@app.post('/api/experiments')
async def experiments_save(request: Request, user=Depends(auth.current_user)):
    """Новый эксперимент (без id) или правка: статус, итог, даты. Выключить переключатель эксперимента — отдельно, в «Направлениях»."""
    auth.require_write(request)
    b = await request.json()
    return _src_errors(monthpack.exp_save, b if isinstance(b, dict) else {}, user.get('login') or 'studio', user['workspace_id'])


@app.post('/api/experiments/{xid}/mark')
async def experiments_mark(xid: int, request: Request, user=Depends(auth.current_user)):
    """Метка выпуска в эксперименте «по меткам»: arm test — вариант, base — база, пусто — снять."""
    auth.require_write(request)
    b = await request.json()
    return _src_errors(monthpack.exp_mark, xid, str(b.get('episode_id') or ''), str(b.get('arm') or ''), user.get('login') or 'studio', user['workspace_id'])


# ---------- (10.12, «Аналитик» шаг 3) месячный отчёт сам: analyst.py ----------
@app.get('/api/analyst')
def analyst_view(direction: str = 'news', month: str = '', user=Depends(auth.current_user)):
    """Последний месячный отчёт направления, его советы (принять / отклонить), A/B-тесты обложек месяца, переключатель."""
    return _src_errors(analyst.view, direction or 'news', month, user['workspace_id'])


@app.post('/api/analyst/run')
async def analyst_run(request: Request, user=Depends(auth.current_user)):
    """Собрать отчёт сейчас (в фоне, ~3–6 мин; Opus + Sonnet, ~$0,5). send — сразу отправить PDF в Telegram."""
    auth.require_write(request)
    _owner(user)
    b = await _body(request)
    return _src_errors(analyst.run_bg, str(b.get('direction') or 'news'), str(b.get('month') or ''), bool(b.get('send')),
                       user.get('login') or 'studio', user['workspace_id'])


@app.post('/api/analyst/send')
async def analyst_send(request: Request, user=Depends(auth.current_user)):
    """Отправить готовый отчёт в Telegram (PDF; нет PDF — коротким сообщением)."""
    auth.require_write(request)
    b = await _body(request)
    return await run_in_threadpool(_src_errors, analyst.send_report, int(b.get('id') or 0), user['workspace_id'])


@app.get('/api/analyst/file')
def analyst_file(direction: str = 'news', month: str = '', kind: str = 'pdf', id: int = 0, inline: bool = False, user=Depends(auth.current_user)):
    """Отчёт файлом: kind pdf или html (та же страница, что в PDF)."""
    data, name = _src_errors(analyst.file, direction or 'news', month, kind, id, user['workspace_id'])
    disp = 'inline' if inline else 'attachment'
    if kind == 'pdf':
        return Response(data, media_type='application/pdf', headers={'Content-Disposition': f'{disp}; filename="{name}"'})
    return Response(data, media_type='text/html; charset=utf-8', headers={'Content-Disposition': f'{disp}; filename="{name}"'})


@app.post('/internal/analyst')
async def analyst_internal(request: Request):
    """n8n (ключ сервера монтажа): action run — собрать отчёт в фоне (если за 2 ч такого не собирали), status — последний отчёт."""
    key = request.headers.get('x-worker-key', '')
    if not config.WORKER_KEY or not hmac.compare_digest(key, config.WORKER_KEY):
        raise HTTPException(403, 'Нет доступа')
    b = await _body(request)
    did, month = str(b.get('direction') or 'news'), str(b.get('month') or '')
    if b.get('action') == 'run':
        r = analyst.latest(did, monthpack.month_range(month)[0])
        if r and (dt.datetime.now(dt.timezone.utc) - r['created_at']).total_seconds() < 7200 and r['status'] != 'error':
            return {'ok': True, 'skipped': 'уже собирали за последние 2 часа', 'id': r['id'], 'status': r['status']}
        return _src_errors(analyst.run_bg, did, month, bool(b.get('send')), 'n8n', config.WORKSPACE)
    v = _src_errors(analyst.view, did, month, config.WORKSPACE)
    rp = v.get('report') or {}
    return {k: rp.get(k) for k in ('id', 'status', 'stage', 'error', 'send_error', 'retried', 'keys_n', 'has_pdf', 'sent_at')} | {'recs': len(v.get('recs') or [])}


# ---------- фабрика вставок в коде (23.12, задача 79) ----------
@app.post('/internal/factory')
def factory_internal(request: Request, b: dict = Body(default={})):
    """n8n К4 (ключ сервера монтажа): сделать вставки сценария episode_id (only_markers — только эти). Ждёт до конца, до 25 минут.
    ok: false — выключено или это делает только n8n: К4 идёт своим ходом."""
    key = request.headers.get('x-worker-key', '')
    if not config.WORKER_KEY or not hmac.compare_digest(key, config.WORKER_KEY):
        raise HTTPException(403, 'Нет доступа')
    only = b.get('only_markers') if 'only_markers' in b else None
    if isinstance(only, str):
        only = [x for x in re.split(r'[|,]', only) if x.strip()]
    if only is not None and not isinstance(only, list):
        only = []
    return factory.run(str(b.get('episode_id') or ''), only)


# ---------- сценарий в коде (23.12, задача 79) ----------
@app.post('/internal/script')
def script_internal(request: Request, b: dict = Body(default={})):
    """n8n К3 (ключ сервера монтажа): написать сценарий. start — вход К3, cfg — его «Конфиг». Ждёт до конца, обычно 3–10 минут.
    ok: false — выключено, выпуск по теме или сбой: К3 пишет сам."""
    key = request.headers.get('x-worker-key', '')
    if not config.WORKER_KEY or not hmac.compare_digest(key, config.WORKER_KEY):
        raise HTTPException(403, 'Нет доступа')
    start, cfg = b.get('start'), b.get('cfg')
    return scriptwork.run(start if isinstance(start, dict) else {}, cfg if isinstance(cfg, dict) else {})


# ---------- карточки «кто это»: репетиция (25.12, задача 85) ----------
@app.post('/internal/who')
def who_internal(request: Request, b: dict = Body(default={})):
    """Репетиция карточек «кто это» (ключ сервера монтажа): кого и какой строкой показали бы в сценарии episode_id. Выпуск не меняет, 1–3 минуты.
    То же, что live_video_tool(action='who'), — когда инструмента в чате не видно."""
    key = request.headers.get('x-worker-key', '')
    if not config.WORKER_KEY or not hmac.compare_digest(key, config.WORKER_KEY):
        raise HTTPException(403, 'Нет доступа')
    return livevideo.who_try(str(b.get('episode_id') or ''))


# ---------- полная ночная копия базы (12.12) ----------
@app.get('/internal/backup/{name}')
def backup_internal(name: str, request: Request):
    """n8n «💾 Бэкап» (ключ сервера монтажа): полная копия базы файлом .json.gz. Числа для подписи — в заголовках X-Backup-*.
    Больше лимита Telegram — ошибка 507, n8n шлёт малую копию (запасной ход)."""
    key = request.headers.get('x-worker-key', '')
    if not config.WORKER_KEY or not hmac.compare_digest(key, config.WORKER_KEY):
        raise HTTPException(403, 'Нет доступа')
    gz, info = backup.export_gz()
    if len(gz) > backup.MAX_GZ:
        raise HTTPException(507, f'копия {len(gz) // 1048576} МБ — больше лимита Telegram')
    fname = backup.file_name()
    return Response(gz, media_type='application/gzip', headers={
        'Content-Disposition': f'attachment; filename="{fname}"', 'X-Backup-File': fname,
        'X-Backup-Tables': str(len(info['tables'])), 'X-Backup-Rows': str(info['rows']),
        'X-Backup-Episodes': str(info['episodes']), 'X-Backup-Sources': str(info['sources']),
        'X-Backup-Raw-KB': str(info['raw_bytes'] // 1024), 'X-Backup-Gz-KB': str(len(gz) // 1024),
        'X-Backup-Unknown': ','.join(info['unknown'])[:300] or '-'})


@app.get('/internal/backup_check')
def backup_check_internal(request: Request):
    """n8n (ключ сервера монтажа): та же проверка, что MCP backup_check — копия → временные таблицы (откат) → строки 1:1."""
    key = request.headers.get('x-worker-key', '')
    if not config.WORKER_KEY or not hmac.compare_digest(key, config.WORKER_KEY):
        raise HTTPException(403, 'Нет доступа')
    return backup.check()


# ---------- копии секретов и процессов n8n (18.12, Главный план 4.2) ----------
def _wkey(request: Request) -> None:
    key = request.headers.get('x-worker-key', '')
    if not config.WORKER_KEY or not hmac.compare_digest(key, config.WORKER_KEY):
        raise HTTPException(403, 'Нет доступа')


@app.get('/internal/hostbackup/plan')
def hostbackup_plan(request: Request):
    """n8n «💾 Копия процессов и секретов» (ключ сервера монтажа): что отправить в Telegram — ключ (один раз) и свежие копии."""
    _wkey(request)
    return hostbackup.plan()


@app.get('/internal/hostbackup/file/{item}')
def hostbackup_file(item: str, request: Request):
    _wkey(request)
    try:
        name, body = hostbackup.file(item)
    except (hostbackup.CopyError, ValueError) as e:
        raise HTTPException(404, str(e))
    return Response(body, media_type='application/octet-stream', headers={'Content-Disposition': f'attachment; filename="{name}"'})


@app.post('/internal/hostbackup/sent')
async def hostbackup_sent(request: Request):
    _wkey(request)
    b = await _body(request)
    try:
        return hostbackup.sent(str(b.get('id') or ''), {'message_id': b.get('message_id')})
    except ValueError as e:
        raise HTTPException(400, str(e))


# ---------- вторая копия на Google Диске (18.12, Главный план 4.2, Б2) ----------
@app.get('/internal/gdrive/plan')
def gdrive_plan(request: Request):
    """n8n «💾 Копии → Google Диск» (ключ сервера монтажа): набор дня — что загрузить; todo False — уже сделано или рано."""
    _wkey(request)
    return gdrive.plan()


@app.get('/internal/gdrive/file/{item}')
def gdrive_file(item: str, request: Request):
    _wkey(request)
    try:
        name, body = gdrive.file(item)
    except (gdrive.DriveError, hostbackup.CopyError, ValueError) as e:
        raise HTTPException(404, str(e))
    return Response(body, media_type='application/octet-stream', headers={'Content-Disposition': f'attachment; filename="{name}"'})


@app.post('/internal/gdrive/report')
async def gdrive_report(request: Request):
    """После загрузки: сверка по ответу Диска (размер, SHA-256) → что убрать по поколениям 7/4/6."""
    _wkey(request)
    b = await _body(request)
    try:
        return await run_in_threadpool(gdrive.report, b)
    except gdrive.DriveError as e:
        raise HTTPException(409, str(e))


@app.post('/internal/gdrive/deleted')
async def gdrive_deleted(request: Request):
    _wkey(request)
    b = await _body(request)
    return gdrive.deleted(list(b.get('ids') or []))


@app.get('/internal/montage_data/{eid}')
def montage_data_internal(eid: str, request: Request):
    """(18.12, Главный план 5) Временная сверка монтажа в n8n (ключ сервера монтажа): слова записи и сценарий выпуска — как MCP montage_data."""
    _wkey(request)
    from . import mcp_server
    res = mcp_server._montage_data(eid)
    if res.get('error'):
        raise HTTPException(404, res['error'])
    return res


@app.get('/api/copies')
def copies_status(user=Depends(auth.current_user)):
    """Настройки → «🔐 Ключ копий»: есть ли ключ, последние копии, последний запуск на сервере."""
    return hostbackup.status(user['workspace_id'])


@app.post('/api/copies/key')
async def copies_key(request: Request, user=Depends(auth.current_user)):
    """Создать ключ копий паролем Алекса. Пароль нигде не хранится и не пишется в журнал."""
    auth.require_write(request)
    _owner(user)
    b = await _body(request)
    pw, pw2 = str(b.get('password') or ''), str(b.get('password2') or '')
    if pw != pw2:
        raise HTTPException(400, 'Пароли не совпадают')
    try:
        await run_in_threadpool(hostbackup.create_key, pw, user['login'], bool(b.get('replace')), user['workspace_id'])
    except hostbackup.CopyError as e:
        raise HTTPException(400, str(e))
    return hostbackup.status(user['workspace_id'])


@app.post('/api/copies/check')
async def copies_check(request: Request, user=Depends(auth.current_user)):
    """Проверить пароль: открывает ли он ключ и последнюю копию секретов (файлы сходятся с manifest)."""
    auth.require_write(request)
    _owner(user)
    b = await _body(request)
    try:
        res = await run_in_threadpool(hostbackup.check_password, str(b.get('password') or ''), user['workspace_id'])
    except hostbackup.CopyError as e:
        db.audit(user['login'], 'Ключ копий: пароль не подошёл', {}, user['workspace_id'])
        raise HTTPException(400, str(e))
    db.audit(user['login'], 'Ключ копий: пароль проверен', {'copy_ok': (res.get('copy') or {}).get('ok')}, user['workspace_id'])
    return res


@app.post('/api/copies/now')
async def copies_now(request: Request, user=Depends(auth.current_user)):
    """(25.12, задача 84) «Сделать копию сейчас»: сервер увидит просьбу за 2 минуты."""
    auth.require_write(request)
    _owner(user)
    return await run_in_threadpool(hostbackup.want, user['login'], user['workspace_id'])


@app.post('/api/copies/b2')
async def copies_b2(request: Request, user=Depends(auth.current_user)):
    """(25.12, задача 84) Ключ Backblaze B2: принимаем, только если замок в корзине по-настоящему держит. Пустой remove=true — забыть ключ."""
    auth.require_write(request)
    _owner(user)
    b = await _body(request)
    if b.get('remove'):
        return await run_in_threadpool(b2.disconnect, user['login'], user['workspace_id'])
    try:
        return await run_in_threadpool(b2.connect, str(b.get('key_id') or ''), str(b.get('app_key') or ''), user['login'], user['workspace_id'])
    except b2.B2Error as e:
        raise HTTPException(400, str(e))


# ---------- подпись выкладки (25.12, задача 84) ----------
@app.get('/api/release')
def release_status(user=Depends(auth.current_user)):
    return release.status(user['workspace_id'])


@app.post('/api/release/{action}')
async def release_action(action: str, request: Request, user=Depends(auth.current_user)):
    """Кнопки владельца: sign — подписать то, что в main (дождавшись тестов), rollback — вернуть прошлый код, cancel — снять просьбу."""
    auth.require_write(request)
    _owner(user)
    b = await _body(request)
    fn = {'sign': lambda: release.ask(str(b.get('sha') or 'main'), user['login'], str(b.get('note') or ''), False, user['workspace_id']),
          'rollback': lambda: release.rollback(str(b.get('sha') or ''), user['login'], str(b.get('note') or ''), user['workspace_id']),
          'cancel': lambda: release.cancel(user['login'], user['workspace_id'])}.get(action)
    if not fn:
        raise HTTPException(404, 'Нет такого действия')
    try:
        res = await run_in_threadpool(fn)
    except release.ReleaseError as e:
        raise HTTPException(400, str(e))
    return {'result': res, **release.status(user['workspace_id'])}


@app.get('/api/copies/key-file')
def copies_key_file(user=Depends(auth.current_user)):
    """Скачать ключ копий (он зашифрован паролем — без пароля бесполезен)."""
    _owner(user)
    try:
        body = hostbackup.key_file(user['workspace_id'])
    except hostbackup.CopyError as e:
        raise HTTPException(404, str(e))
    return Response(body, media_type='application/octet-stream', headers={'Content-Disposition': f'attachment; filename="{hostbackup.KEY_FILE}"'})


# ---------- статистика в боте (11.12, «Аналитик» шаг 10) ----------
@app.post('/internal/bot')
async def bot_internal(request: Request):
    """n8n К2 «Пульт» (ключ сервера монтажа): сообщение Алекса → ответ HTML. help — прежний текст помощи (если выключено или не про статистику)."""
    key = request.headers.get('x-worker-key', '')
    if not config.WORKER_KEY or not hmac.compare_digest(key, config.WORKER_KEY):
        raise HTTPException(403, 'Нет доступа')
    b = await _body(request)
    q = await run_in_threadpool(quickshort.bot, str(b.get('text') or ''))      # «news 3», «короткий» (26.12, задача 89)
    if q is not None:
        return {'text': q, 'cmd': 'short', 'by': 'code'}
    return await run_in_threadpool(botstats.answer, str(b.get('text') or ''), str(b.get('help') or ''), str(b.get('direction') or 'news'))


# ---------- комментарии и тон (11.12, «Аналитик» шаг 6) ----------
@app.get('/api/comments/{eid}')
def comments_get(eid: str, user=Depends(auth.current_user)):
    return comments.summary(eid, user['workspace_id'], with_list=True)


@app.get('/api/comments')
def comments_state(user=Depends(auth.current_user)):
    return comments.state(user['workspace_id'])


# ---------- разбор видео по смыслу (11.12, «Аналитик» шаг 5) ----------
def _vr(fn, *a, **kw):
    try:
        return _src_errors(fn, *a, **kw)
    except video_review.ReviewError as e:
        raise HTTPException(422, str(e))


@app.get('/api/video_review/{eid}')
def video_review_get(eid: str, user=Depends(auth.current_user)):
    return _vr(video_review.public, eid, user['workspace_id'])


@app.get('/api/video_review/{eid}/frame/{t_ms}')
def video_review_frame(eid: str, t_ms: int, user=Depends(auth.current_user)):
    b = video_review.frame(eid, t_ms, user['workspace_id'])
    if not b:
        raise HTTPException(404, 'Нет кадра')
    return Response(b, media_type='image/jpeg', headers={'Cache-Control': 'private, max-age=86400'})


@app.post('/api/video_review/{eid}/run')
async def video_review_run(eid: str, request: Request, user=Depends(auth.current_user)):
    """Разобрать выпуск сейчас (в фоне): кадры горячих мест → Gemini."""
    auth.require_write(request)
    ws, login = user['workspace_id'], user.get('login') or 'studio'

    def go():
        try:
            video_review.review(eid, ws, True, login)
        except Exception as e:   # noqa — причина уже в строке разбора
            log.warning('разбор видео %s: %s', eid, e)
    threading.Thread(target=go, name=f'vr-{eid}', daemon=True).start()
    return {'ok': True, 'started': True}


@app.post('/api/video_review/month')
async def video_review_month(request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    b = await _body(request)
    return await run_in_threadpool(_vr, video_review.month_compare, str(b.get('direction') or 'news'), str(b.get('month') or ''), user['workspace_id'], bool(b.get('force')))


@app.post('/internal/video_review')
async def video_review_internal(request: Request):
    """n8n / проверка (ключ сервера монтажа): action run — разобрать выпуск в фоне, иначе — разбор выпуска и состояние."""
    key = request.headers.get('x-worker-key', '')
    if not config.WORKER_KEY or not hmac.compare_digest(key, config.WORKER_KEY):
        raise HTTPException(403, 'Нет доступа')
    b = await _body(request)
    eid = str(b.get('episode_id') or '')
    if b.get('action') == 'run' and eid:
        threading.Thread(target=lambda: _safe_vr(eid), name=f'vr-{eid}', daemon=True).start()
        return {'ok': True, 'started': True}
    return {'review': _vr(video_review.public, eid) if eid else None, 'state': _vr(video_review.state)}


def _safe_vr(eid):
    try:
        video_review.review(eid, config.WORKSPACE, True, 'n8n')
    except Exception as e:   # noqa
        log.warning('разбор видео %s: %s', eid, e)


@app.post('/api/analyst/recs')
async def analyst_recs(request: Request, user=Depends(auth.current_user)):
    """Совет из отчёта: action accept (→ эксперимент «в плане» в журнале), reject, edit (title, text, change, threshold, rollback), done, not_done."""
    auth.require_write(request)
    b = await _body(request)
    return _src_errors(analyst.rec_action, int(b.get('id') or 0), str(b.get('action') or ''), b, user.get('login') or 'studio', user['workspace_id'])


@app.post('/api/analyst/ab')
async def analyst_ab(request: Request, user=Depends(auth.current_user)):
    """Итог A/B-теста обложки YouTube (через API его не получить): выпуск, варианты, итог winner / same / unclear, победитель."""
    auth.require_write(request)
    b = await _body(request)
    return _src_errors(analyst.ab_save, b, user.get('login') or 'studio', user['workspace_id'])


@app.post('/api/speech/hide')
async def speech_hide(request: Request, user=Depends(auth.current_user)):
    """Убрать фразу из списков «твои обороты» / «не писать» (и из промпта К3) или вернуть."""
    auth.require_write(request)
    b = await request.json()
    return _src_errors(speech.hide, str(b.get('direction') or ''), str(b.get('phrase') or ''), bool(b.get('on', True)),
                       user.get('login') or 'studio', user['workspace_id'])


@app.get('/api/memory')
def memory_view(direction: str = 'news', user=Depends(auth.current_user)):
    """Память выпусков: паспорта последних выпусков (что запомнил код) и темы, которые держим (/держи)."""
    return {'passports': _src_errors(memory.passports, direction or 'news', 7), 'holds': _src_errors(memory.holds, direction or 'news', user['workspace_id'])}


@app.post('/api/memory/holds')
async def memory_hold(request: Request, user=Depends(auth.current_user)):
    """Держать тему: в отборе новостей она не считается повтором (то же, что /держи в боте)."""
    auth.require_write(request)
    b = await request.json()
    return _src_errors(memory.add_hold, str(b.get('direction') or 'news'), str(b.get('words') or ''), int(b.get('days') or 3),
                       user.get('login') or 'studio', user['workspace_id'])


@app.delete('/api/memory/holds/{hid}')
def memory_release(hid: int, request: Request, user=Depends(auth.current_user)):
    """Отпустить тему (то же, что /отпусти в боте)."""
    auth.require_write(request)
    return _src_errors(memory.del_hold, hid, user.get('login') or 'studio', user['workspace_id'])


@app.get('/api/versions')
def versions_list(user=Depends(auth.current_user)):
    """Версии конвейера (новые сверху) со статистикой выпусков; что изменилось с действующей версии."""
    return _src_errors(versions.overview, user['workspace_id'])


@app.get('/api/versions/{vid}')
def versions_one(vid: int, user=Depends(auth.current_user)):
    """Одна версия: сводка, что изменилось с тех пор, процессы n8n в снимке (без графов)."""
    return _src_errors(versions.details, vid, user['workspace_id'])


@app.post('/api/versions')
async def versions_create(request: Request, user=Depends(auth.current_user)):
    """Зафиксировать текущее состояние новой версией (заметка — что меняем и зачем)."""
    auth.require_write(request)
    b = await _body(request)
    return await run_in_threadpool(_src_errors, versions.snapshot, str(b.get('note') or ''), user.get('login') or 'studio', 'manual',
                                   None, user['workspace_id'])


@app.post('/api/versions/{vid}/restore')
async def versions_restore(vid: int, request: Request, user=Depends(auth.current_user)):
    """Вернуть направления и источники версии (процессы n8n и код — через Claude). Перед возвратом текущее фиксируется."""
    auth.require_write(request)
    return await run_in_threadpool(_src_errors, versions.restore, vid, user.get('login') or 'studio', user['workspace_id'])


@app.post('/api/stats/refresh')
async def stats_refresh(request: Request, user=Depends(auth.current_user)):
    """Собрать числа Facebook и Threads сейчас (YouTube досылает n8n)."""
    auth.require_write(request)
    _owner(user)
    return await run_in_threadpool(_src_errors, stats.collect, user['workspace_id'])


@app.post('/internal/stats')
async def stats_ingest(request: Request):
    """Приём чисел от n8n (YouTube). Ключ — тот же, что у сервера монтажа."""
    key = request.headers.get('x-worker-key', '')
    if not config.WORKER_KEY or not hmac.compare_digest(key, config.WORKER_KEY):
        raise HTTPException(403, 'Нет доступа')
    b = await _body(request)
    items = b.get('items') if isinstance(b.get('items'), list) else [b]
    ok = 0
    for it in items:
        try:
            if it.get('kind') == 'early':   # (10.12, Аналитик шаг 2) n8n «К8-Б»: ранние просмотры YouTube каждые 15 мин
                peers.ingest_early(it, config.WORKSPACE)
                ok += 1
                continue
            if it.get('kind') == 'cut':   # (29.12) n8n «К8»: нарезки из длинных — раз в час, 45 дней
                cuts.ingest(it, config.WORKSPACE)
                ok += 1
                continue
            if it.get('kind') == 'comments':   # (11.12, Аналитик шаг 6) n8n «К8-К»: комментарии YouTube раз в 6 ч
                comments.ingest(it, config.WORKSPACE)
                ok += 1
                continue
            if it.get('kind') in ytdeep.KINDS:   # (08.12, этап 3) CTR обложки, удержание, трафик YouTube: {kind, video_id, day, …}
                ytdeep.ingest(it, config.WORKSPACE)
                ok += 1
                continue
            if it.get('followers') is not None and not it.get('episode_id'):  # (05.12) подписчики канала: {platform, direction_id, followers}
                stats.save_followers(str(it.get('direction_id') or 'news'), str(it.get('platform') or 'youtube'), it.get('followers'))
                ok += 1
                continue
            stats.ingest(str(it.get('episode_id') or ''), str(it.get('platform') or 'youtube'), it, config.WORKSPACE)
            ok += 1
        except (ValueError, LookupError):
            pass
    return {'ok': True, 'saved': ok}


@app.get('/api/nav')
def nav(user=Depends(auth.current_user)):
    """Счётчики для меню и «Линии» на «Обзоре»: сколько выпусков на каждой станции, сколько ошибок не разобрано, что выйдет по расписанию.
    Плюс последние выпуски для табло (как /api/episodes?limit=12)."""
    return {**services.nav_counts(), **services.nav_new(user['login']), 'upcoming': schedule.upcoming(5), 'episodes': services.episodes(limit=12)}


@app.post('/api/nav/seen')
async def nav_seen(request: Request, user=Depends(auth.current_user)):
    """Человек открыл «Выпуски» или «Суфлёр» (или один выпуск) — цифра у пункта меню гаснет."""
    auth.require_write(request)
    b = await _body(request)
    eid = str(b.get('id') or '')[:80] or None
    return await run_in_threadpool(_src_errors, services.nav_seen, user['login'], str(b.get('stage') or ''), eid)


@app.get('/api/live')
def live_now(user=Depends(auth.current_user)):
    """«Ход выпуска»: что конвейер делает прямо сейчас — этапы, проценты, оценка времени, ошибки (база + сервер монтажа)."""
    return live.snapshot()


@app.get('/api/storage')
def storage_report(user=Depends(auth.current_user)):
    """Хранилище: что и сколько лежит на сервере, кто и когда это убирает, риски (только чтение)."""
    return storage.report()


@app.post('/api/live/hide')
async def live_hide(request: Request, user=Depends(auth.current_user)):
    """Убрать готовое или сбой из «Хода выпуска» (сам выпуск не меняется)."""
    auth.require_write(request)
    b = await _body(request)
    return await run_in_threadpool(_src_errors, live.hide, str(b.get('id') or ''), user['login'])


@app.get('/api/episodes')
def episodes(kind: str | None = None, limit: int = 50, direction: str | None = None, user=Depends(auth.current_user)):
    return {'episodes': services.episodes(limit=limit, kind=kind, direction=direction or None), 'directions': services.episode_directions()}


@app.get('/api/episodes/{eid}')
def episode(eid: str, user=Depends(auth.current_user)):
    ep = services.episode(eid)
    if not ep:
        raise HTTPException(404, 'Нет такого выпуска')
    return ep


@app.get('/api/episodes/{eid}/schedule')
def episode_schedule(eid: str, user=Depends(auth.current_user)):
    return _src_errors(schedule.info, eid, user['workspace_id'])


@app.post('/api/episodes/{eid}/schedule')
async def episode_schedule_set(eid: str, request: Request, user=Depends(auth.current_user)):
    """Опубликовать по расписанию: {"at": "next"} — ближайшее окно направления, или {"at": "2026-11-28T19:00"} — своё время (по времени Студии)."""
    auth.require_write(request)
    _owner(user)
    b = await _body(request)
    return await run_in_threadpool(_src_errors, schedule.set_at, eid, b.get('at') or 'next', user['login'], user['workspace_id'])


@app.delete('/api/episodes/{eid}/schedule')
async def episode_schedule_cancel(eid: str, request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    _owner(user)
    return await run_in_threadpool(_src_errors, schedule.cancel, eid, user['login'], user['workspace_id'])


@app.post('/api/episodes/{eid}/action')
async def episode_action(eid: str, request: Request, user=Depends(auth.current_user)):
    """Опубликовать / пересобрать / отменить — те же действия, что кнопки бота под превью."""
    auth.require_write(request)
    b = await _body(request)
    return await run_in_threadpool(_src_errors, services.episode_action, eid, str(b.get('action') or ''), user['login'])


@app.post('/api/episodes/{eid}/inserts/redo')
async def episode_inserts_redo(eid: str, request: Request, user=Depends(auth.current_user)):
    """«Переделать неудавшиеся вставки»: К4 заново делает только вставки без файла, итог — в Telegram."""
    auth.require_write(request)
    return await run_in_threadpool(_src_errors, services.redo_inserts, eid, user['login'])


def _pub_errors(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except pubtexts.PubError as e:
        raise HTTPException(400, str(e))
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post('/api/episodes/{eid}/pub/generate')
async def episode_pub_generate(eid: str, request: Request, user=Depends(auth.current_user)):
    """Claude пишет тексты публикации (все или одну часть: youtube | shorts | facebook | threads). Ждём ответа — до минуты-двух."""
    auth.require_write(request)
    b = await _body(request)
    return await run_in_threadpool(_pub_errors, pubtexts.generate, eid, user['login'], b.get('part') or None, user['workspace_id'])


@app.put('/api/episodes/{eid}/pub')
async def episode_pub_save(eid: str, request: Request, user=Depends(auth.current_user)):
    """Сохранить правку текстов публикации."""
    auth.require_write(request)
    b = await _body(request)
    return await run_in_threadpool(_pub_errors, pubtexts.save, eid, b, user['login'], user['workspace_id'])


@app.post('/api/episodes/{eid}/publish_all')
async def episode_publish_all(eid: str, request: Request, user=Depends(auth.current_user)):
    """Кнопка «Опубликовать везде» под видео (04.12): YouTube, потом Facebook, Threads, Instagram, Telegram — что подключено."""
    auth.require_write(request)
    _owner(user)
    r = await run_in_threadpool(_src_errors, meta.publish_all, eid, user['workspace_id'], user['login'])
    db.audit(user['login'], 'episode_publish_all', {'id': eid, 'targets': r.get('targets')}, user['workspace_id'])
    return r


@app.post('/api/episodes/{eid}/publish/{platform}')
async def episode_publish_to(eid: str, platform: str, request: Request, user=Depends(auth.current_user)):
    """Кнопка «Опубликовать» у площадки на странице выпуска. Facebook и Threads — сразу (в фоне), YouTube — через К6."""
    auth.require_write(request)
    _owner(user)
    if platform == 'youtube' or await run_in_threadpool(services.is_vertical, eid, user['workspace_id']):   # короткий — всегда целиком, через КН4
        r = await run_in_threadpool(_src_errors, services.episode_action, eid, 'publish', user['login'])
    elif platform in meta.KINDS:
        v = await run_in_threadpool(_pub_errors, pubtexts.view, eid, user['workspace_id'])
        if not v['video_ready']:
            raise HTTPException(400, 'Сначала нужен готовый выпуск — кнопка заработает после монтажа')
        r = await run_in_threadpool(_meta_errors, meta.request_publish, eid, user['workspace_id'], [platform])
    elif platform == 'telegram':  # Telegram — сразу, ответ с ссылкой на пост: пост о выпуске или шортс ({"short": "short_1"})
        b = await _body(request)
        v = await run_in_threadpool(_pub_errors, pubtexts.view, eid, user['workspace_id'])
        if not v['video_ready']:
            raise HTTPException(400, 'Сначала нужен готовый выпуск — кнопка заработает после монтажа')
        if b.get('short'):
            r = await run_in_threadpool(_tg_errors, telegram.publish_short, eid, str(b['short']), user['workspace_id'], user['login'])
        else:
            r = await run_in_threadpool(_tg_errors, telegram.publish_post, eid, user['workspace_id'], user['login'])
    else:
        raise HTTPException(404, 'Неизвестная площадка')
    db.audit(user['login'], 'episode_publish_to', {'id': eid, 'platform': platform}, user['workspace_id'])
    return r


def _montage_errors(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except montage.MontageError as e:
        raise HTTPException(400, str(e))
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


def _montage_owner(user: dict) -> None:
    if user.get('role') != 'owner':
        raise HTTPException(403, 'Править монтаж может только владелец кабинета')


@app.get('/api/episodes/{eid}/montage')
def episode_montage(eid: str, user=Depends(auth.current_user)):
    """Монтажный стол: вставки выпуска со временем и превью, можно ли сейчас править, идёт ли пересборка."""
    return _montage_errors(montage.view, eid)


@app.get('/api/episodes/{eid}/montage/subs')
def episode_montage_subs(eid: str, q: str = '', user=Depends(auth.current_user)):
    """Монтажный стол: где в субтитрах стоит слово (шортсы и выпуск) — до замены."""
    return _montage_errors(montage.subs_find, eid, q)


@app.post('/api/episodes/{eid}/montage')
async def episode_montage_apply(eid: str, request: Request, user=Depends(auth.current_user)):
    """Применить правки (убрать, сдвинуть, длина, ведущий в углу, замена) и пересобрать выпуск."""
    auth.require_write(request)
    _montage_owner(user)
    b = await _body(request)
    return await run_in_threadpool(_montage_errors, montage.apply, eid, b, user['login'])


@app.post('/api/episodes/{eid}/montage/ok')
async def episode_montage_ok(eid: str, request: Request, user=Depends(auth.current_user)):
    """Экран сомнительных вставок: «Норм» — место посмотрел, больше не просить (ok=false — вернуть в список)."""
    auth.require_write(request)
    _montage_owner(user)
    b = await _body(request)
    return await run_in_threadpool(_montage_errors, montage.mark_ok, eid, str(b.get('marker') or ''), b.get('ok') is not False, user['login'])


@app.post('/api/episodes/{eid}/montage/revert')
async def episode_montage_revert(eid: str, request: Request, user=Depends(auth.current_user)):
    """«Вернуть как было»: пересобрать по самому первому плану монтажа."""
    auth.require_write(request)
    _montage_owner(user)
    return await run_in_threadpool(_montage_errors, montage.revert, eid, user['login'])


@app.get('/api/montage/asset')
def montage_asset(p: str = '', user=Depends(auth.current_user)):
    """Картинка или видео вставки для монтажного стола — с сервера монтажа, только чтение."""
    try:
        return FileResponse(montage.asset_path(p))
    except LookupError:
        raise HTTPException(404, 'Нет такого файла')


@app.get('/api/episodes/{eid}/file/{name}')
def episode_file(eid: str, name: str, user=Depends(auth.current_user)):
    """Скачать готовый файл выпуска (шортс для TikTok или весь выпуск) — с сервера монтажа, только чтение."""
    if not re.fullmatch(r'[A-Za-z0-9._-]{3,120}', eid) or not re.fullmatch(r'[A-Za-z0-9_-]{1,60}', name):
        raise HTTPException(404, 'Нет такого файла')
    root = os.path.realpath(config.MEDIA_DIR)
    p = os.path.realpath(os.path.join(root, eid, 'out', name + '.mp4'))
    if not p.startswith(root + os.sep) or not os.path.isfile(p):
        raise HTTPException(404, 'Файла нет на сервере (уже убран?)')
    return FileResponse(p, media_type='video/mp4', filename=f'{eid}-{name}.mp4')


@app.delete('/api/episodes/{eid}')
async def episode_delete(eid: str, request: Request, user=Depends(auth.current_user)):
    """Удалить выпуск или сценарий целиком (база, вставки, файлы на сервере). Расходы остаются в истории."""
    auth.require_write(request)
    return await run_in_threadpool(_src_errors, services.delete_episode, eid, user['login'])


# ---------- суфлёр ----------
# пульт: суфлёр у камеры сообщает состояние и забирает команды, телефон шлёт команды и смотрит состояние (remote.py)
@app.post('/api/prompter/remote/state')
async def prompter_remote_state(request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    return remote.push(user['workspace_id'], await _body(request))


@app.post('/api/prompter/remote/cmd')
async def prompter_remote_cmd(request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    b = await _body(request)
    try:
        return remote.command(user['workspace_id'], str(b.get('cmd') or ''))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get('/api/prompter/remote')
def prompter_remote_view(user=Depends(auth.current_user)):
    return remote.view(user['workspace_id'])


@app.get('/api/prompter')
def prompter_list(user=Depends(auth.current_user)):
    return prompter.listing(user['workspace_id'])


@app.get('/api/prompter/script/{eid}')
def prompter_script(eid: str, user=Depends(auth.current_user)):
    s = prompter.script(eid)
    if not s:
        raise HTTPException(404, 'Нет такого сценария')
    return s


@app.post('/api/prompter/script/{eid}/voice')
async def prompter_voice_skip(eid: str, request: Request, user=Depends(auth.current_user)):
    """Мнение голосом: убрать мнение темы из суфлёра (skip=true) или вернуть (skip=false)."""
    auth.require_write(request)
    _montage_owner(user)
    b = await _body(request)
    try:
        return await run_in_threadpool(prompter.set_voice_skip, eid, int(b.get('si')), b.get('skip') is not False)
    except (LookupError, TypeError, ValueError) as e:
        raise HTTPException(400, str(e) or 'Неверный запрос')


@app.get('/api/prompter/texts/{tid}')
def prompter_text(tid: int, user=Depends(auth.current_user)):
    t = prompter.text(tid, user['workspace_id'])
    if not t:
        raise HTTPException(404, 'Нет такого текста')
    return t


@app.post('/api/prompter/texts')
async def prompter_text_add(request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    b = await _body(request)
    return _src_errors(prompter.save_text, user['login'], b.get('title'), b.get('body'), None, user['workspace_id'])


@app.put('/api/prompter/texts/{tid}')
async def prompter_text_save(tid: int, request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    b = await _body(request)
    return _src_errors(prompter.save_text, user['login'], b.get('title'), b.get('body'), tid, user['workspace_id'])


@app.delete('/api/prompter/texts/{tid}')
async def prompter_text_delete(tid: int, request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    _src_errors(prompter.delete_text, user['login'], tid, user['workspace_id'])
    return {'ok': True}


@app.get('/api/runs')
def runs(view: str = 'important', limit: int = 50, workflow_id: str | None = None, cursor: str | None = None, user=Depends(auth.current_user)):
    if view not in ('important', 'all', 'errors'):
        view = 'important'
    out = logs.list_runs(limit=limit, view=view, workflow_id=workflow_id, cursor=cursor)
    ack = services.acked()
    for r in out.get('runs') or []:
        r['ack'] = str(r.get('id')) in ack
    return out


@app.post('/api/runs/ack')
async def runs_ack(request: Request, user=Depends(auth.current_user)):
    """«Разобрано»: ошибка больше не горит красным в меню и на «Обзоре». {ids: [...]} или {all: true} — все за неделю."""
    auth.require_write(request)
    b = await _body(request)
    ids = None if b.get('all') else [str(x) for x in (b.get('ids') or []) if x]
    if ids is not None and not ids:
        raise HTTPException(400, 'Какие ошибки отметить?')
    return await run_in_threadpool(_src_errors, services.ack_errors, ids, user['login'])


@app.post('/api/runs/{eid}/stop')
async def run_stop(eid: str, request: Request, user=Depends(auth.current_user)):
    """Остановить запуск, который ведёт Студия (запуски n8n останавливаются в n8n)."""
    auth.require_write(request)
    if not flow.is_mine(eid):
        raise HTTPException(400, 'Этот запуск ведёт n8n — останови его там')
    ok = await run_in_threadpool(flow.cancel, eid)
    db.audit(user['login'], 'flow_stop', {'id': eid, 'ok': ok})
    if not ok:
        raise HTTPException(404, 'Запуск уже закончился')
    return {'ok': True}


# ---------- процессы: кто ведёт — n8n или Студия (23.12, задача 80) ----------
@app.get('/api/flows')
def flows_view(user=Depends(auth.current_user)):
    return flow.listing()


@app.post('/api/flows/switch')
async def flows_switch(request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    b = await _body(request)
    if isinstance(b.get('ids'), list):   # «Перевести все» у части и «Вернуть всё в n8n»
        return await run_in_threadpool(flow.switch_many, [str(x) for x in b['ids']][:60], b.get('studio') is True, user['login'])
    return await run_in_threadpool(_src_errors, flow.switch, str(b.get('id') or ''), b.get('studio') is True, user['login'])


@app.post('/api/flows/logins')
async def flows_logins(request: Request, user=Depends(auth.current_user)):
    """do: want — попросить сервер перенести входы из n8n; check — проверить вход (id) вживую, только чтение."""
    auth.require_write(request)
    b = await _body(request)
    if b.get('do') == 'want':
        return await run_in_threadpool(flow.logins.want, user['login'])
    if b.get('do') == 'check':
        r = await run_in_threadpool(flow.logins.check, str(b.get('id') or ''))
        return dict(r, status=await run_in_threadpool(flow.logins.status))
    raise HTTPException(400, 'Что сделать с входами?')


@app.post('/tg/{flow_id}')
async def telegram_in(flow_id: str, request: Request):
    """Сообщения боту, которого ведёт Студия. Пускаем только с секретом, который Студия сама дала Telegram; отвечаем сразу, иначе он пришлёт повтор."""
    raw = await request.body()
    if len(raw) > 2_000_000:
        raise HTTPException(413, 'Слишком большое сообщение')
    try:
        upd = json.loads(raw)
    except ValueError:
        raise HTTPException(400, 'Не JSON')
    if not isinstance(upd, dict) or not await run_in_threadpool(flow.tg_update, flow_id, request.headers.get('x-telegram-bot-api-secret-token', ''), upd):
        raise HTTPException(404, 'Нет такого адреса')
    return {'ok': True}


@app.get('/api/runs/{eid}')
def run(eid: str, samples: bool = False, user=Depends(auth.current_user)):
    return logs.run_details(eid, samples=samples)


@app.get('/api/runs/{eid}/download')
def run_download(eid: str, user=Depends(auth.current_user)):
    d = logs.run_details(eid, samples=True)
    d = {'kind': 'bez-skazok-run', 'generated_at': dt.datetime.now(dt.timezone.utc).isoformat(), 'version': config.version(), 'run': d}
    db.audit(user['login'], 'download_run', {'id': eid})
    return download(d, f'zapusk-{eid}-{stamp()}.json')


@app.get('/api/report/download')
def report_download(hours: int = 24, user=Depends(auth.current_user)):
    hours = max(1, min(int(hours), 24 * 14))
    db.audit(user['login'], 'download_report', {'hours': hours})
    return download(services.report(hours), f'studia-otchet-{stamp()}.json')


@app.get('/api/costs')
def costs_view(days: int = 30, user=Depends(auth.current_user)):
    return costs.summary(days)


@app.post('/api/balance')
async def balance_set(request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    body = await request.json()
    try:
        amount = float(str(body.get('amount', '')).replace(',', '.').replace('$', '').strip())
    except ValueError:
        raise HTTPException(400, 'Нужна сумма числом, например 19.75')
    if not 0 <= amount <= 10000:
        raise HTTPException(400, 'Сумма вне разумных пределов')
    return costs.set_balance(amount, str(body.get('note', ''))[:200], user['login'])


@app.post('/api/balance/threshold')
async def balance_threshold(request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    body = await request.json()
    try:
        v = float(str(body.get('value', '')).replace(',', '.'))
    except ValueError:
        raise HTTPException(400, 'Нужно число')
    if not 0 <= v <= 1000:
        raise HTTPException(400, 'Порог вне разумных пределов')
    db.set_setting('balance_threshold', v)
    db.audit(user['login'], 'set_threshold', {'value': v})
    return costs.balance()


@app.post('/api/costs/scan')
def costs_scan(request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    n = costs.scan_once()
    costs.check_alert()
    return {'scanned': n, 'summary': costs.summary(30)}


# ---------- источники ----------
async def _body(request: Request) -> dict:
    try:
        b = await request.json()
    except ValueError:
        raise HTTPException(400, 'Неверный запрос')
    if not isinstance(b, dict):
        raise HTTPException(400, 'Неверный запрос')
    return b


def _src_errors(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except feeds.FeedError as e:
        raise HTTPException(422, str(e))
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


def _dir(v) -> str:
    try:
        return meta.norm_dir(v)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get('/api/connections')
def connections_list(recheck: bool = False, direction: str = '', user=Depends(auth.current_user)):
    """(04.12) Подключения одного направления: у каждого — свои YouTube, Facebook, Threads, Telegram. Без direction — новости."""
    if recheck:  # «Проверить вход» — спросить YouTube сейчас, не дожидаясь 10 минут
        connections.youtube_check(force=True)
    ws, did = user['workspace_id'], _dir(direction)
    return {**connections.overview(ws, did), 'meta': meta.status(ws, did), 'telegram': telegram.status(ws, did),
            'direction': did, 'directions': connections.directions_summary(ws),
            'n8n_credentials_url': (config.N8N_PUBLIC_URL + '/home/credentials') if config.N8N_PUBLIC_URL else ''}


@app.put('/api/connections/youtube')
async def connections_youtube(request: Request, user=Depends(auth.current_user)):
    """Какой вход YouTube (из n8n) — канал этого направления. Пусто — у направления нет своего канала."""
    auth.require_write(request)
    _owner(user)
    b = await _body(request)
    return _src_errors(connections.set_youtube, _dir(b.get('direction')), str(b.get('credential_id') or ''), user['login'], user['workspace_id'])


# ---------- Telegram-канал: бот-админ канала; токен вписывает человек, Студия хранит его зашифрованным ----------
def _tg_errors(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except telegram.TgError as e:
        raise HTTPException(400, str(e))
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.put('/api/telegram')
async def telegram_connect(request: Request, user=Depends(auth.current_user)):
    """Подключить канал: токен бота (пустой — оставить прежний) и адрес канала. Студия проверит, что бот может публиковать."""
    auth.require_write(request)
    _owner(user)
    b = await _body(request)
    return await run_in_threadpool(_tg_errors, telegram.connect, str(b.get('token') or ''), str(b.get('channel') or ''), user['login'], user['workspace_id'],
                                   _dir(b.get('direction')))


@app.post('/api/telegram/check')
async def telegram_check(request: Request, direction: str = '', user=Depends(auth.current_user)):
    auth.require_write(request)
    _owner(user)
    return await run_in_threadpool(_tg_errors, telegram.recheck, user['login'], user['workspace_id'], _dir(direction))


@app.delete('/api/telegram')
def telegram_disconnect(request: Request, direction: str = '', user=Depends(auth.current_user)):
    auth.require_write(request)
    _owner(user)
    return _tg_errors(telegram.disconnect, user['login'], user['workspace_id'], _dir(direction))


# ---------- (11.12, «Аналитик» шаг 7) Telegram-канал подробно: вход MTProto только для статистики ----------
def _tgs_errors(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except tgdeep.TgStatsError as e:
        raise HTTPException(400, str(e))
    except telegram.TgError as e:
        raise HTTPException(400, str(e))
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get('/api/tgstats')
def tgstats_page(direction: str = '', user=Depends(auth.current_user)):
    return _tgs_errors(tgdeep.page, _dir(direction), user['workspace_id'])


@app.post('/api/tgstats/code')
async def tgstats_code(request: Request, user=Depends(auth.current_user)):
    """Шаг 1 входа: api_id, api_hash, телефон → Telegram присылает код в приложение. api_hash в ответ не возвращается."""
    auth.require_write(request)
    _owner(user)
    b = await _body(request)
    return await run_in_threadpool(_tgs_errors, tgdeep.start_login, b.get('api_id'), str(b.get('api_hash') or ''), str(b.get('phone') or ''),
                                   user['login'], user['workspace_id'])


@app.post('/api/tgstats/login')
async def tgstats_login(request: Request, user=Depends(auth.current_user)):
    """Шаг 2: код из Telegram (+ облачный пароль, если включён). Пароль никуда не пишется — только Telegram."""
    auth.require_write(request)
    _owner(user)
    b = await _body(request)
    return await run_in_threadpool(_tgs_errors, tgdeep.finish_login, str(b.get('code') or ''), str(b.get('password') or ''), user['login'], user['workspace_id'])


@app.post('/api/tgstats/collect')
async def tgstats_collect(request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    _owner(user)
    return await run_in_threadpool(_tgs_errors, tgdeep.collect, user['workspace_id'])


@app.delete('/api/tgstats')
async def tgstats_disconnect(request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    _owner(user)
    return await run_in_threadpool(_tgs_errors, tgdeep.disconnect, user['login'], user['workspace_id'])


# ---------- (11.12, шаг 7) воронка: короткие ссылки /go/, метки бота, приглашения, заявки ----------
@app.get('/go/{code}')
def go_link(code: str, request: Request):
    """Открытая короткая ссылка: записать переход (без IP — только хэш на день) и сразу перенаправить."""
    ip = request.headers.get('x-forwarded-for', request.client.host if request.client else '').split(',')[0].strip()
    try:
        url = funnel.go(code, request.headers.get('user-agent', ''), ip, request.headers.get('referer', ''))
    except Exception as e:  # noqa — база упала: ссылку всё равно не ломаем, если знаем куда
        log.warning('go %s: %s', code, e)
        url = None
    if not url:
        return HTMLResponse('<!doctype html><meta charset="utf-8"><title>Нет ссылки</title><p>Такой ссылки нет.</p>', status_code=404)
    return RedirectResponse(url, status_code=302, headers={'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer-when-downgrade'})


# ---------- чужие каналы (11.12, «Аналитик» шаг 8) ----------
def _comp_errors(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except competitors.CompError as e:
        raise HTTPException(400, str(e))
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get('/api/competitors')
def comp_page(direction: str = '', user=Depends(auth.current_user)):
    return _comp_errors(competitors.page, _dir(direction), user['workspace_id'])


@app.post('/api/competitors')
async def comp_add(request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    b = await _body(request)
    return await run_in_threadpool(_comp_errors, competitors.add, str(b.get('link') or ''), _dir(b.get('direction')), str(b.get('niche') or ''),
                                   int(b.get('weight') or 2), str(b.get('note') or ''), user['login'], user['workspace_id'])


@app.patch('/api/competitors/{cid}')
async def comp_update(cid: int, request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    b = await _body(request)
    return _comp_errors(competitors.update, cid, b if isinstance(b, dict) else {}, user['login'], user['workspace_id'])


@app.delete('/api/competitors/{cid}')
def comp_remove(cid: int, request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    return _comp_errors(competitors.remove, cid, user['login'], user['workspace_id'])


# ---------- слова и упаковка (11.12, «Аналитик» шаг 9) ----------
@app.get('/api/words')
def words_page(direction: str = '', month: str = '', user=Depends(auth.current_user)):
    return _comp_errors(words.page, _dir(direction), month, user['workspace_id'])


@app.get('/api/words/state')
def words_state(user=Depends(auth.current_user)):
    return words.state(user['workspace_id'])


@app.post('/api/words/experiment')
async def words_experiment(request: Request, user=Depends(auth.current_user)):
    """Гипотеза (признак words:t_q …) → эксперимент «по меткам» в журнал, статус «в плане»."""
    auth.require_write(request)
    b = await _body(request)
    return _comp_errors(words.hypothesis_to_experiment, _dir(b.get('direction')), str(b.get('flag') or ''), str(b.get('title') or ''),
                        str(b.get('hypothesis') or ''), user['login'], user['workspace_id'])


@app.post('/api/words/run')
async def words_run(request: Request, user=Depends(auth.current_user)):
    """Разметить сейчас: метки выпусков; with_emotions — ещё эмоция Claude Haiku (доли цента)."""
    auth.require_write(request)
    b = await _body(request)
    out = {}
    if b.get('with_emotions'):
        out['emotions'] = await run_in_threadpool(words.emotions, user['workspace_id'])
    out['label'] = await run_in_threadpool(words.label_all, user['workspace_id'])
    return out


@app.get('/api/competitors/{cid}/videos')
def comp_videos(cid: int, user=Depends(auth.current_user)):
    return _comp_errors(competitors.channel_videos, cid, user['workspace_id'])


@app.post('/api/competitors/collect')
async def comp_collect(request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    def _go():
        r = competitors.collect(user['workspace_id'])
        r['analyze'] = competitors.analyze(user['workspace_id'])
        return r
    return await run_in_threadpool(_comp_errors, _go)


@app.get('/api/funnel')
def funnel_page(direction: str = '', user=Depends(auth.current_user)):
    return _tgs_errors(funnel.page, _dir(direction), user['workspace_id'])


@app.post('/api/funnel/link')
async def funnel_link(request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    b = await _body(request)
    return _tgs_errors(funnel.create_link, str(b.get('code') or ''), str(b.get('url') or ''), _dir(b.get('direction')), str(b.get('platform') or ''),
                       str(b.get('episode_id') or ''), str(b.get('label') or ''), bool(b.get('utm')), user['login'], user['workspace_id'])


@app.put('/api/funnel/link/{code}')
async def funnel_link_archive(code: str, request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    b = await _body(request)
    return _tgs_errors(funnel.archive_link, code, bool(b.get('archived', True)), user['login'], user['workspace_id'])


@app.post('/api/funnel/invite')
async def funnel_invite(request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    b = await _body(request)
    return await run_in_threadpool(_tgs_errors, funnel.create_invite, _dir(b.get('direction')), str(b.get('platform') or ''), user['login'], user['workspace_id'])


@app.post('/api/funnel/mark')
async def funnel_mark(request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    b = await _body(request)
    return _tgs_errors(funnel.mark, _dir(b.get('direction')), str(b.get('kind') or ''), str(b.get('platform') or ''), str(b.get('campaign') or ''),
                       b.get('amount'), str(b.get('note') or ''), str(b.get('contact') or ''), user['login'], user['workspace_id'])


@app.delete('/api/funnel/mark/{mid}')
def funnel_unmark(mid: int, request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    return _tgs_errors(funnel.unmark, mid, user['login'], user['workspace_id'])


@app.put('/api/funnel/welcome')
async def funnel_welcome(request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    _owner(user)
    b = await _body(request)
    return _tgs_errors(funnel.set_welcome, _dir(b.get('direction')), str(b.get('text') or ''), user['login'], user['workspace_id'])


@app.post('/internal/funnel')
async def funnel_ingest(request: Request):
    """Для ботов, которые держит n8n: переслать сюда обновление Telegram ({"update": {...}}) — Студия запишет «Старт» с меткой или заявку."""
    key = request.headers.get('x-worker-key', '')
    if not config.WORKER_KEY or not hmac.compare_digest(key, config.WORKER_KEY):
        raise HTTPException(403, 'Нет доступа')
    b = await _body(request)
    did = _dir(b.get('direction') or funnel.cfg()['lead_dir'])
    if not funnel.flag_on(did):
        return {'ok': True, 'skipped': 'переключатель выключен'}
    u = b.get('update') if isinstance(b.get('update'), dict) else {}
    r = await run_in_threadpool(funnel.handle_update, u, [did], {}, '', config.WORKSPACE)
    return {'ok': True, 'event': r}


# ---------- Facebook и Threads: вход через Meta прямо из Студии ----------
def _base(request: Request) -> str:
    """Адрес Студии для ссылок входа Meta: берём из настроек сервера, а не из запроса (заголовок Host можно подделать)."""
    if config.PUBLIC_URL:
        return config.PUBLIC_URL
    host = request.headers.get('host', '')
    return ('http://' if host.startswith(('127.0.0.1', 'localhost')) else 'https://') + host


def _meta_errors(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except meta.MetaError as e:
        raise HTTPException(400, str(e))
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.put('/api/meta/{kind}/app')
async def meta_app_save(kind: str, request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    _owner(user)
    b = await _body(request)
    return await run_in_threadpool(_meta_errors, meta.save_app, kind, str(b.get('app_id') or ''), str(b.get('secret') or ''), user['login'],
                                   user['workspace_id'], config_id=str(b.get('config_id') or ''))


@app.put('/api/meta/facebook/page')
async def meta_page(request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    _owner(user)
    b = await _body(request)
    return _meta_errors(meta.choose_page, str(b.get('page_id') or ''), user['login'], user['workspace_id'], _dir(b.get('direction')))


@app.delete('/api/meta/{kind}')
def meta_disconnect(kind: str, request: Request, direction: str = '', user=Depends(auth.current_user)):
    auth.require_write(request)
    _owner(user)
    return _meta_errors(meta.disconnect, kind, user['login'], user['workspace_id'], _dir(direction))


@app.post('/api/episodes/{eid}/social')
def episode_social(eid: str, request: Request, user=Depends(auth.current_user)):
    """Ещё раз опубликовать выпуск в Facebook и Threads (уже выложенное второй раз не пойдёт)."""
    auth.require_write(request)
    _owner(user)
    r = _meta_errors(meta.request_publish, eid, user['workspace_id'])
    db.audit(user['login'], 'episode_social', {'id': eid, 'targets': r.get('targets')}, user['workspace_id'])
    return r


@app.get('/oauth/{kind}/start')
def meta_start(kind: str, request: Request, dir: str = '', user=Depends(auth.current_user)):
    if kind not in meta.KINDS:
        raise HTTPException(404, 'Неизвестная площадка')
    _owner(user)
    did = _dir(dir)   # (04.12) вход — для этого направления: ключи лягут к нему, к другим направлениям не попадут
    try:
        return Response(status_code=302, headers={'Location': meta.login_url(kind, _base(request), user['workspace_id'], did)})
    except meta.MetaError as e:
        return Response(status_code=302, headers={'Location': f'/#/connections?dir={did}&err=' + urllib.parse.quote(str(e))})


@app.get('/oauth/{kind}/callback')
async def meta_callback(kind: str, request: Request, user=Depends(auth.current_user)):
    if kind not in meta.KINDS:
        raise HTTPException(404, 'Неизвестная площадка')
    _owner(user)
    q = request.query_params
    if q.get('error'):
        msg = 'Вход отменён' if q.get('error') in ('access_denied', 'user_denied') else 'Meta не дала доступ: ' + meta.clean((q.get('error_description') or q.get('error'))[:150])
        return Response(status_code=302, headers={'Location': f'/#/connections?dir={meta.state_dir(q.get("state", ""))}&err=' + urllib.parse.quote(msg)})
    try:
        msg = await run_in_threadpool(meta.finish, kind, q.get('code', ''), q.get('state', ''), _base(request), user['login'], user['workspace_id'])
        return Response(status_code=302, headers={'Location': f'/#/connections?dir={meta.state_dir(q.get("state", ""))}&ok=' + urllib.parse.quote(msg)})
    except meta.MetaError as e:
        return Response(status_code=302, headers={'Location': f'/#/connections?dir={meta.state_dir(q.get("state", ""))}&err=' + urllib.parse.quote(meta.clean(str(e)))})


@app.post('/oauth/{kind}/uninstall')
@app.post('/oauth/{kind}/delete')
async def meta_revoke(kind: str, request: Request):
    """Сюда Meta сама шлёт signed_request, когда приложение убрали или просят удалить данные (без входа в Студию)."""
    if kind not in meta.KINDS:
        raise HTTPException(404, 'Неизвестная площадка')
    raw = (await request.body())[:16384].decode('utf-8', 'replace')
    signed = urllib.parse.parse_qs(raw).get('signed_request', [''])[0]
    try:
        return await run_in_threadpool(meta.revoke, kind, signed, request.url.path.endswith('/delete'), _base(request))
    except meta.MetaError as e:
        raise HTTPException(400, str(e))


@app.post('/internal/meta/publish')
async def meta_publish(request: Request):
    """Вызывает К6 после YouTube: поставить выпуск в очередь на Facebook и Threads. Ключ — тот же, что у сервера монтажа."""
    key = request.headers.get('x-worker-key', '')
    if not config.WORKER_KEY or not hmac.compare_digest(key, config.WORKER_KEY):
        raise HTTPException(403, 'Нет доступа')
    b = await _body(request)
    try:  # только ставим в очередь и сразу отвечаем: длинное видео грузится минуты, К6 ждать не должен
        return await run_in_threadpool(meta.request_publish, str(b.get('episode_id') or ''))
    except LookupError as e:
        raise HTTPException(404, str(e))


@app.post('/internal/cover')
async def cover_internal(request: Request):
    """Обложка выпуска по внутреннему адресу (ключ сервера монтажа): text=true — сначала Claude пишет строки и выбирает фото,
    render — нарисовать, youtube=true — поставить на YouTube, b64=true — вернуть картинку."""
    key = request.headers.get('x-worker-key', '')
    if not config.WORKER_KEY or not hmac.compare_digest(key, config.WORKER_KEY):
        raise HTTPException(403, 'Нет доступа')
    b = await _body(request)
    eid = str(b.get('episode_id') or '')
    out = {}
    try:
        if b.get('text'):
            await run_in_threadpool(pubtexts.generate, eid, 'claude', 'cover')
        if b.get('render', True):
            out['cover'] = await run_in_threadpool(cover.render, eid, config.WORKSPACE, 'claude', b.get('shift'), bool(b.get('b64')))
        if b.get('youtube'):
            out['youtube'] = await run_in_threadpool(cover.to_youtube, eid, config.WORKSPACE, 'claude')
    except (cover.CoverError, pubtexts.PubError, ValueError) as e:
        raise HTTPException(400, str(e))
    except LookupError as e:
        raise HTTPException(404, str(e))
    return out


@app.post('/api/episodes/{eid}/cover')
async def episode_cover(eid: str, request: Request, user=Depends(auth.current_user)):
    """Обложка на странице выпуска: render — перерисовать, photos — другие фото, template — другой шаблон (ротация),
    alts — ещё 2 шаблона картинками для «Проверки и сравнения» в YouTube Studio, youtube — поставить на YouTube."""
    auth.require_write(request)
    b = await _body(request)
    act = str(b.get('action') or 'render')
    r = await run_in_threadpool(_pub_errors, cover._ep, eid)
    try:
        if act == 'youtube':
            _owner(user)
            await run_in_threadpool(cover.to_youtube, eid, user['workspace_id'], user['login'])
        elif act == 'photos':
            sh = int(((r.get('meta') or {}).get('cover') or {}).get('shift') or 0) + 1
            await run_in_threadpool(cover.render, eid, user['workspace_id'], user['login'], sh)
        elif act == 'render':
            await run_in_threadpool(cover.render, eid, user['workspace_id'], user['login'])
        elif act == 'template':
            st = int(((r.get('meta') or {}).get('cover') or {}).get('step') or 0) + 1
            await run_in_threadpool(cover.render, eid, user['workspace_id'], user['login'], None, False, st)
        elif act == 'alts':
            await run_in_threadpool(cover.alternatives, eid, user['workspace_id'], user['login'])
        else:
            raise HTTPException(400, 'Неизвестное действие')
    except cover.CoverError as e:
        raise HTTPException(400, str(e))
    return await run_in_threadpool(_pub_errors, pubtexts.view, eid, user['workspace_id'])


@app.post('/internal/meta/check')
async def meta_check(request: Request):
    """Проверка подключений Facebook и Threads: что отвечает Meta на каждом шаге (без ключей). Ключ — тот же, что у сервера монтажа."""
    key = request.headers.get('x-worker-key', '')
    if not config.WORKER_KEY or not hmac.compare_digest(key, config.WORKER_KEY):
        raise HTTPException(403, 'Нет доступа')
    return await run_in_threadpool(meta.diagnose)


@app.put('/api/connections/{cred_id}')
async def connection_save(cred_id: str, request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    b = await _body(request)
    return _src_errors(connections.save, cred_id, b, user['login'], user['workspace_id'])


@app.get('/api/directions')
def directions_list(user=Depends(auth.current_user)):
    return {'directions': directions.list_(user['workspace_id']), **directions.meta()}


@app.get('/api/directions/{did}')
def direction_get(did: str, user=Depends(auth.current_user)):
    return {'direction': _src_errors(directions.get, did, user['workspace_id']), **directions.meta()}


@app.get('/api/directions/{did}/folder')
def direction_folder(did: str, fresh: bool = False, user=Depends(auth.current_user)):
    """Папка направления на Google Диске: видит ли её монтаж, сколько видео ждут монтажа, нет ли видео в подпапках."""
    return _src_errors(directions.folder_check, did, user['workspace_id'], fresh)


@app.put('/api/directions/{did}')
async def direction_save(did: str, request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    b = await _body(request)
    return _src_errors(directions.save, did, b, user['login'], user['workspace_id'])


@app.post('/api/directions')
async def direction_create(request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    b = await _body(request)
    data = {k: v for k, v in b.items() if k not in ('id', 'copy_from')}
    return _src_errors(directions.create, str(b.get('id') or ''), data, b.get('copy_from') or None, user['login'], user['workspace_id'])


# ---------- короткие новости (вертикаль 9:16, 18.12, задача 68; docs/КОРОТКИЕ_НОВОСТИ/00_ПЛАН.md) ----------
def _preset_errors(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except shorts.PresetError as e:
        raise HTTPException(400, str(e))
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get('/api/shorts')
def shorts_overview(user=Depends(auth.current_user)):
    """Раздел «Короткие новости»: вертикальные направления, пресеты кадра с версиями, выпуски, шаги плана."""
    return shorts.overview(user['workspace_id'])


# ---------- «Автоматизация» (02.01.2027, задача 102): темы, ролики с телефона, тексты, «Хотят такую же» ----------
async def _avto(fn, *a):
    try:
        return await run_in_threadpool(fn, *a)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except (ValueError, claude.ClaudeError, meta.MetaError) as e:
        raise HTTPException(400, str(e))


@app.get('/api/avto')
async def avto_view(user=Depends(auth.current_user)):
    return await _avto(avto.view, user['workspace_id'])


@app.post('/api/avto/topic')
async def avto_topic(request: Request, user=Depends(auth.current_user)):
    """Тема: skip — пропустить, new — вернуть в список, shot — уже снято."""
    auth.require_write(request)
    b = await _body(request)
    return await _avto(avto.set_topic, str(b.get('id') or ''), str(b.get('status') or ''), user['login'], user['workspace_id'])


@app.post('/api/avto/more')
async def avto_more(request: Request, user=Depends(auth.current_user)):
    """«Придумать ещё»: новые темы со сценариями пишет Claude (≈ 5–8 центов)."""
    auth.require_write(request)
    return await _avto(avto.more, 5, user['login'], user['workspace_id'])


@app.post('/api/avto/ep/{eid}/publish')
async def avto_publish(eid: str, request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    return await _avto(avto.go, eid, user['login'], user['workspace_id'])


@app.post('/api/avto/ep/{eid}/redo')
async def avto_redo(eid: str, request: Request, user=Depends(auth.current_user)):
    """Собрать заново. one — с одного телефона (true) или с двух (false); topic — номер темы, пусто — как говорил, без сценария."""
    auth.require_write(request)
    b = await _body(request)
    return await _avto(avto.redo, eid, b.get('one') if isinstance(b.get('one'), bool) else None, str(b['topic']) if b.get('topic') is not None else None, user['login'], user['workspace_id'])


@app.post('/api/avto/ep/{eid}/cancel')
async def avto_cancel(eid: str, request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    return await _avto(avto.cancel, eid, user['login'], user['workspace_id'])


@app.get('/api/avto/ep/{eid}/texts')
async def avto_texts(eid: str, user=Depends(auth.current_user)):
    return await _avto(avto.texts, eid)


@app.put('/api/avto/ep/{eid}/texts')
async def avto_texts_save(eid: str, request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    return await _avto(avto.save_texts, eid, await _body(request), user['login'], user['workspace_id'])


@app.post('/api/avto/reply')
async def avto_reply(request: Request, user=Depends(auth.current_user)):
    """Ответить на комментарий текстом, который Алекс видит и нажал «Ответить» (Threads, Facebook)."""
    auth.require_write(request)
    b = await _body(request)
    return await _avto(avto.reply, str(b.get('key') or ''), str(b.get('text') or ''), user['login'], user['workspace_id'])


@app.post('/api/avto/hide')
async def avto_hide(request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    b = await _body(request)
    return await _avto(avto.done_with, str(b.get('key') or ''), 'hidden', user['login'], user['workspace_id'])


# ---------- короткий без длинного (26.12, задача 89) ----------
@app.get('/api/shorts/quick')
def shorts_quick(user=Depends(auth.current_user)):
    """Ход сборки короткого прямо из новостей («news 3»): шаги, ошибка, готовый сценарий."""
    return quickshort.view(user['workspace_id'])


@app.post('/api/shorts/quick')
async def shorts_quick_start(request: Request, user=Depends(auth.current_user)):
    """«Собрать короткий»: новости за сутки → сценарий и вставки, без длинного выпуска. again — собрать другой, прежний станет «Заменён новым»."""
    auth.require_write(request)
    b = await _body(request)
    try:
        return await run_in_threadpool(quickshort.start, user['login'], bool(b.get('again')), user['workspace_id'])
    except quickshort.QuickError as e:
        raise HTTPException(400, str(e))


@app.get('/api/shorts/presets/{name}')
def shorts_preset(name: str, version: int = 0, user=Depends(auth.current_user)):
    return _preset_errors(shorts.preset, name, version or None, user['workspace_id'])


@app.put('/api/shorts/presets/{name}')
async def shorts_preset_save(name: str, request: Request, user=Depends(auth.current_user)):
    """Сохранить пресет — новая версия, сразу действующая (старые остаются, «Вернуть» — любую)."""
    auth.require_write(request)
    b = await _body(request)
    return _preset_errors(shorts.save, name, b.get('data'), str(b.get('note') or ''), user['login'], user['workspace_id'])


@app.post('/api/shorts/presets/{name}/activate')
async def shorts_preset_activate(name: str, request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    b = await _body(request)
    return _preset_errors(shorts.activate, name, int(b.get('version') or 0), user['login'], user['workspace_id'])


@app.post('/api/shorts/episodes/{eid}/publish')
async def shorts_publish(eid: str, request: Request, user=Depends(auth.current_user)):
    """«Опубликовать» у превью коротких — в очередь КН4 (YouTube Shorts, Facebook, Telegram; Threads — никогда)."""
    auth.require_write(request)
    return _preset_errors(shorts.request_publish, eid, user['login'], user['workspace_id'])


@app.get('/api/shorts/episodes/{eid}/texts')
def shorts_texts(eid: str, user=Depends(auth.current_user)):
    """Тексты короткого под площадки (22.12): заголовок и описание YouTube, Facebook, Telegram, закреплённый комментарий, хэштеги."""
    return _desk_errors(shorts.texts_view, eid, user['workspace_id'])


@app.put('/api/shorts/episodes/{eid}/texts')
async def shorts_texts_save(eid: str, request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    b = await _body(request)
    return await run_in_threadpool(_desk_errors, shorts.texts_save, eid, b, user['login'], user['workspace_id'])


@app.post('/internal/shorts/publish')
async def shorts_publish_internal(request: Request):
    """КН4 после YouTube: Facebook и Telegram коротких. Ключ — тот же, что у сервера монтажа."""
    key = request.headers.get('x-worker-key', '')
    if not config.WORKER_KEY or not hmac.compare_digest(key, config.WORKER_KEY):
        raise HTTPException(403, 'Нет доступа')
    b = await _body(request)
    try:
        return await run_in_threadpool(shorts.publish_social, str(b.get('episode_id') or ''))
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


def _desk_errors(fn, *a):
    try:
        return fn(*a)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:   # shorts.DeskError — тоже ValueError
        raise HTTPException(400, str(e))
    except montage.MontageError as e:
        raise HTTPException(502, str(e))


@app.get('/api/shorts/episodes/{eid}/desk')
def shorts_desk(eid: str, user=Depends(auth.current_user)):
    """(19.12) Монтажный стол коротких: планы ролика, шаблоны, вставки, сюжеты, можно ли править."""
    return _desk_errors(shorts.desk_view, eid, user['workspace_id'])


@app.post('/api/shorts/episodes/{eid}/desk')
async def shorts_desk_apply(eid: str, request: Request, user=Depends(auth.current_user)):
    """Правки стола коротких: check_only — правила кадра без сборки; иначе пересборка (revert — «как было»)."""
    auth.require_write(request)
    b = await _body(request)
    return await run_in_threadpool(_desk_errors, shorts.desk_apply, eid, b, user['login'], user['workspace_id'])


@app.get('/api/shorts/asset')
def shorts_asset(p: str = '', user=Depends(auth.current_user)):
    try:
        return FileResponse(shorts.asset_path(p))
    except LookupError as e:
        raise HTTPException(404, str(e))


@app.get('/api/shorts/stats')
def shorts_stats(user=Depends(auth.current_user)):
    """(19.12, шаг 9) Статистика коротких: ролики по площадкам, 7-й день, % досмотра, подписки, переходы в длинный, против нарезок."""
    return shorts.stats_page(user['workspace_id'])


@app.get('/api/shorts/looks')
def shorts_looks(user=Depends(auth.current_user)):
    """(19.12) Вид коротких по дням (плашки, заставка, карточки — из действующего пресета) и последнее превью."""
    return shorts.looks_calendar(7, user['workspace_id'])


@app.post('/api/shorts/looks/preview')
async def shorts_looks_preview(request: Request, user=Depends(auth.current_user)):
    """Превью вида на фото последнего длинного выпуска — лист PNG от сервера монтажа; выпуски не меняет."""
    auth.require_write(request)
    return await run_in_threadpool(_desk_errors, shorts.looks_preview, user['workspace_id'])


@app.get('/api/shorts/compare')
def shorts_compare(days: int = 30, user=Depends(auth.current_user)):
    """(19.12) Новости: длинный и короткий выпуск того же дня рядом — реакции и комментарии на 1000 просмотров, досмотр."""
    return shorts.compare(max(7, min(120, int(days))), user['workspace_id'])


@app.post('/api/shorts/experiments')
async def shorts_experiment(request: Request, user=Depends(auth.current_user)):
    """Заготовка эксперимента коротких → журнал экспериментов (запланирован)."""
    auth.require_write(request)
    b = await _body(request)
    return _preset_errors(shorts.exp_from_template, str(b.get('key') or ''), str(b.get('direction') or 'short_day'), user['login'], user['workspace_id'])


@app.post('/api/shorts/presets/{name}/check')
async def shorts_preset_check(name: str, request: Request, user=Depends(auth.current_user)):
    """Проверка пресета без сохранения: список ошибок словами."""
    b = await _body(request)
    data = b.get('data')
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError as e:
            return {'ok': False, 'errors': [f'Это не JSON: {e}']}
    errs = shorts.validate(data)
    return {'ok': not errs, 'errors': errs}


@app.get('/api/sources')
def sources_list(src: int | None = None, user=Depends(auth.current_user)):
    return sources.overview(user['workspace_id'], src)


@app.get('/api/items/{item_id}')
def feed_item(item_id: int, user=Depends(auth.current_user)):
    it = content.item(item_id)
    if not it:
        raise HTTPException(404, 'Нет такого материала')
    return it


@app.post('/api/sources/check')
async def sources_check(request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    body = await _body(request)
    return await run_in_threadpool(_src_errors, sources.check, str(body.get('link', '')))


@app.post('/api/sources')
async def sources_add(request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    b = await _body(request)
    return await run_in_threadpool(_src_errors, sources.add, str(b.get('link', '')), b.get('name'), b.get('direction_id') or 'news',
                                   b.get('weight', 1), bool(b.get('enabled', True)), str(b.get('note') or ''), user['login'],
                                   user['workspace_id'], b.get('role'))


@app.get('/api/sources/starter')
def sources_starter(user=Depends(auth.current_user)):
    """Стартовый набор для «Добавить списком» и итог его проверки с сервера."""
    return sources.starter()


@app.post('/api/sources/autogroup')
async def sources_autogroup(request: Request, user=Depends(auth.current_user)):
    """Разложить по группам источники без группы — те, что Студия узнаёт."""
    auth.require_write(request)
    return await run_in_threadpool(_src_errors, sources.auto_group, user['login'], user['workspace_id'])


@app.post('/api/sources/enable')
async def sources_enable(request: Request, user=Depends(auth.current_user)):
    """Включить или выключить разом: все, одну группу (role) или без группы (role='none')."""
    auth.require_write(request)
    b = await _body(request)
    return await run_in_threadpool(_src_errors, sources.set_enabled, bool(b.get('enabled')), b.get('role') or 'all',
                                   user['login'], user['workspace_id'])


@app.patch('/api/sources/{sid}')
async def sources_update(sid: int, request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    b = await _body(request)
    return await run_in_threadpool(_src_errors, sources.update, sid, b, user['login'], user['workspace_id'])


@app.delete('/api/sources/{sid}')
def sources_remove(sid: int, request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    return _src_errors(sources.remove, sid, user['login'], user['workspace_id'])


@app.post('/api/sources/collect')
async def sources_collect(request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    b = await _body(request)
    sid = b.get('id')
    started = sources.collect_in_background(int(sid) if sid else None, 'manual')
    db.audit(user['login'], 'sources_collect', {'id': sid, 'started': started})
    return {'started': started, 'collector': sources.collector_state()}


@app.get('/api/settings')
def settings(user=Depends(auth.current_user)):
    return {
        'version': config.version(), 'n8n_key': n8n.enabled(), 'mcp_enabled': bool(config.MCP_TOKEN),
        'mcp_url_hint': (config.PUBLIC_URL or '') + '/mcp/<токен из установщика>',
        'public_url': config.PUBLIC_URL, 'links': {'n8n': config.N8N_PUBLIC_URL or None, 'settings_sheet': config.SETTINGS_SHEET_URL or None},
        'users': db.q('SELECT login, name, role, last_login FROM studio_users WHERE workspace_id = %s ORDER BY id', (user['workspace_id'],)),
        'audit': db.q('SELECT actor, action, at FROM studio_audit WHERE workspace_id = %s ORDER BY at DESC LIMIT 15', (user['workspace_id'],)),
        'services': _services(user['workspace_id']), 'role': user.get('role'),
    }


# ---------- сообщения в Telegram: что уходит, что остаётся здесь (26.12, задача 90) ----------
@app.get('/api/outbox')
def outbox_view(user=Depends(auth.current_user)):
    return outbox.view(ws=user['workspace_id'])


@app.post('/api/outbox')
async def outbox_set(request: Request, user=Depends(auth.current_user)):
    """all: true — присылать в Telegram всё подряд, как до 26.12; false — только важное."""
    auth.require_write(request)
    if user.get('role') != 'owner':
        raise HTTPException(403, 'Сообщения в Telegram настраивает владелец кабинета')
    b = await _body(request)
    return await run_in_threadpool(outbox.set_all, bool(b.get('all')), user['login'], user['workspace_id'])


# ---------- ключи сервисов (Apify) ----------
def _owner(user: dict) -> None:
    if user.get('role') != 'owner':
        raise HTTPException(403, 'Ключи сервисов меняет только владелец кабинета')


def _services(ws: str) -> dict:
    out = {'apify': {**vault.info('apify', ws), 'state': apify.state(ws), 'actor': apify.ACTOR.replace('~', '/')}}
    try:   # (11.12, шаг 5) Gemini — разбор видео по смыслу
        out['gemini'] = {**vault.info('gemini', ws), 'state': video_review.state(ws)}
    except Exception as e:   # noqa — карточка Apify не должна падать из-за Gemini
        log.warning('gemini state: %s', e)
        out['gemini'] = {**vault.info('gemini', ws), 'state': {}}
    out['anthropic'] = vault.info('anthropic', ws)   # 23.12 (задача 79): Студия зовёт Claude сама, без n8n
    return out


@app.post('/api/services/gemini')
async def services_gemini_set(request: Request, user=Depends(auth.current_user)):
    """Ключ Gemini: сначала проверяем у Google (список моделей), потом храним зашифрованным. В ответе — только последние 4 знака."""
    auth.require_write(request)
    _owner(user)
    b = await _body(request)
    token = str(b.get('token') or '').strip()
    if len(token) < 10 or any(ch.isspace() for ch in token):
        raise HTTPException(400, 'Ключ выглядит неполным: скопируй его целиком, без пробелов')
    try:
        chk = await run_in_threadpool(video_review.check_key, token, user['workspace_id'])
        await run_in_threadpool(vault.put, 'gemini', token, user['login'], user['workspace_id'])
    except (video_review.ReviewError, ValueError) as e:
        raise HTTPException(400, str(e))
    return {**_services(user['workspace_id'])['gemini'], 'check': chk}


@app.post('/api/services/anthropic')
async def services_claude_set(request: Request, user=Depends(auth.current_user)):
    """Ключ Claude (23.12, задача 79): сначала проверяем у Anthropic одним самым дешёвым запросом, потом храним зашифрованным. Удалить — DELETE, снова через n8n."""
    auth.require_write(request)
    _owner(user)
    b = await _body(request)
    token = str(b.get('token') or '').strip()
    if len(token) < 20 or not token.startswith('sk-ant-') or any(ch.isspace() for ch in token):
        raise HTTPException(400, 'Ключ Claude начинается с sk-ant-: скопируй его целиком, без пробелов')
    try:
        await run_in_threadpool(claude.check_key, token)
        await run_in_threadpool(vault.put, 'anthropic', token, user['login'], user['workspace_id'])
    except (claude.ClaudeError, ValueError) as e:
        raise HTTPException(400, str(e))
    return _services(user['workspace_id'])['anthropic']


@app.patch('/api/services/gemini/settings')
async def services_gemini_settings(request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    _owner(user)
    b = await _body(request)
    try:
        await run_in_threadpool(video_review.set_limit, float(b.get('max_usd_month')), user['login'], user['workspace_id'])
    except (TypeError, ValueError) as e:
        raise HTTPException(400, 'Лимит — число долларов в месяц: ' + str(e)[:80])
    return _services(user['workspace_id'])['gemini']


@app.get('/api/services')
def services_list(user=Depends(auth.current_user)):
    return _services(user['workspace_id'])


@app.post('/api/services/apify/check')
async def services_apify_check(request: Request, user=Depends(auth.current_user)):
    """Проверить подключённый ключ: чей он и сколько потрачено в этом месяце."""
    auth.require_write(request)
    try:
        acct = await run_in_threadpool(apify.account, None, user['workspace_id'], True)
    except apify.ApifyError as e:
        raise HTTPException(400, str(e))
    return {**_services(user['workspace_id'])['apify'], 'account': acct}


@app.patch('/api/services/apify/settings')
async def services_apify_settings(request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    _owner(user)
    b = await _body(request)
    try:
        apify.set_settings(b, user['login'], user['workspace_id'])
    except ValueError as e:
        raise HTTPException(400, str(e))
    return _services(user['workspace_id'])['apify']


@app.post('/api/services/{service}')
async def services_set(service: str, request: Request, user=Depends(auth.current_user)):
    """Сохранить ключ сервиса. Сначала проверяем его у самого сервиса; в ответе ключа нет — только «…последние 4 знака»."""
    auth.require_write(request)
    _owner(user)
    if service != 'apify':
        raise HTTPException(404, 'Неизвестный сервис')
    b = await _body(request)
    token = str(b.get('token') or '').strip()
    if len(token) < 10 or any(ch.isspace() for ch in token):
        raise HTTPException(400, 'Ключ выглядит неполным: скопируй его целиком, без пробелов')
    try:
        acct = await run_in_threadpool(apify.account, token, user['workspace_id'], True)
        await run_in_threadpool(vault.put, 'apify', token, user['login'], user['workspace_id'])
    except apify.ApifyError as e:
        raise HTTPException(400, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    sources.collect_in_background(None, 'apify')  # сразу попробовать расшифровки свежих видео
    return {**_services(user['workspace_id'])['apify'], 'account': acct}


@app.delete('/api/services/{service}')
def services_remove(service: str, request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    _owner(user)
    try:
        vault.remove(service, user['login'], user['workspace_id'])
    except ValueError as e:
        raise HTTPException(404, str(e))
    return _services(user['workspace_id'])[service] if service in ('apify', 'gemini', 'anthropic') else {'ok': True}


@app.post('/api/password')
async def change_password(request: Request, user=Depends(auth.current_user)):
    auth.require_write(request)
    body = await request.json()
    full = db.q1('SELECT * FROM studio_users WHERE id = %s', (user['id'],))
    if not auth.check_password(str(body.get('current', '')), full['pass_hash']):
        raise HTTPException(400, 'Текущий пароль не подходит')
    new = str(body.get('new', ''))
    if len(new) < 10:
        raise HTTPException(400, 'Новый пароль — не короче 10 символов')
    auth.set_password(full['login'], new)
    db.audit(user['login'], 'password_changed')
    return {'ok': True}


# ---------- веб-страница ----------
app.mount('/static', StaticFiles(directory=config.WEB_DIR), name='static')


@app.get('/manifest.webmanifest')
def manifest():
    return FileResponse(config.WEB_DIR / 'manifest.webmanifest', media_type='application/manifest+json')


@app.get('/sw.js')
def service_worker():
    return FileResponse(config.WEB_DIR / 'sw.js', media_type='text/javascript', headers={'Cache-Control': 'no-cache'})


@app.get('/privacy')
def privacy():
    """Открытая страница: политика конфиденциальности и удаление данных — её адрес просит Meta для приложения."""
    return FileResponse(config.WEB_DIR / 'privacy.html', media_type='text/html')


@app.get('/terms')
def terms():
    """Открытая страница: условия использования — её адрес нужен для аудита YouTube API (вместе с /privacy)."""
    return FileResponse(config.WEB_DIR / 'terms.html', media_type='text/html')


_index_html: dict = {}


@app.get('/')
def index():
    # к адресам app.js, style.css и theme.js дописывается версия кода: после автообновления браузер сразу берёт новые файлы
    v = config.version().get('commit') or 'dev'
    html = _index_html.get(v)
    if html is None:
        raw = (config.WEB_DIR / 'index.html').read_text(encoding='utf-8')
        html = raw
        for f in ('app.js', 'style.css', 'theme.js'):
            html = html.replace(f'/static/{f}"', f'/static/{f}?v={v}"')
        _index_html.clear()
        _index_html[v] = html
    return HTMLResponse(html, headers={'Cache-Control': 'no-cache'})


app.mount('/mcp', MCP_APP)
app = McpGate(app)
