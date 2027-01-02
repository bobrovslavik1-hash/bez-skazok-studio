"""«Без сказок» — сервер монтажа (worker) для конвейера n8n.
Контракт API — в README конвейера. Тяжёлое (скачивание записи, рендер, доработка) выполняется строго по одному.
Доступ: заголовок X-Worker-Key. Внешние адреса: только http(s), внутренние/частные сети запрещены (защита от SSRF)."""
import contextlib, io, math, os, re, sys, gzip, json, time, uuid, html, shutil, socket, base64, hashlib, asyncio, datetime, tempfile, threading, ipaddress, subprocess, urllib.parse
import importlib.util
from concurrent.futures import ThreadPoolExecutor
import requests
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
import gfx
from mat import bleep_tone, mask_mat, mask_text, mat_spans, mute_expr, tight
try:  # заставка-переход «Радар» (05.12); нет модуля — монтаж без неё
    import stinger
except Exception:  # noqa
    stinger = None
try:  # 27.12 (задача 91) «Перелёт» — заставка и переход между темами; нет модуля — «Радар»
    import hop
except Exception as e:  # noqa
    print('«Перелёт»: нет модуля —', e, flush=True)
    hop = None
try:  # 27.12 (задача 92) «Умный звук»: под голосом тихо, в паузе громче; нет модуля — прежние громкости
    import mix
except Exception as e:  # noqa
    print('«Умный звук»: нет модуля —', e, flush=True)
    mix = None
try:
    import numpy as np
except Exception:  # без numpy — без звуков и наездов, остальное как было
    np = None
try:  # 06.12 NODA: ноутбук + телефон в одном ролике; нет модуля — монтаж по одной записи, как раньше
    import multicam
except Exception:  # noqa
    multicam = None
try:  # 06.12 NODA: ключи и токены на записи экрана — замазать; нет модуля — без проверки
    import keyguard
except Exception:  # noqa
    keyguard = None
try:  # 15.12 задача 50: точные слова — второй распознаватель GigaAM (onnx-asr); нет модуля — только AssemblyAI, как раньше
    import asr_local
except Exception:  # noqa
    asr_local = None
try:  # 22.12 Главный план 10.3: «Монтажный план» на Python (plan.py); нет модуля — план считает узел n8n, как раньше
    import plan as mplan
except Exception:  # noqa
    mplan = None
try:  # 22.12 Главный план 10.2: шаги выпуска — готовое не делается дважды, сбой повторяет один шаг; нет модуля — как раньше
    import steps
except Exception:  # noqa
    steps = None
try:  # 22.12 задача 71: «слух» — склейки и оговорки по звуку (ear.py); нет модуля — план без него, как раньше
    import ear as mear
except Exception:  # noqa
    mear = None
try:  # 23.12 задача 76: живое видео для вставок (live.py); нет модуля — /live/* отвечают «нет модуля», вставки как раньше
    import live as mlive
except Exception:  # noqa
    mlive = None
try:  # 23.12 задача 78: субтитры по сценарию (subfix.py); нет модуля — субтитры из расшифровки, как раньше
    import subfix
except Exception:  # noqa
    subfix = None
try:  # 18.12 задача 68: короткие новости 9:16 (vertical.py); нет модуля — длинные как раньше, /vertical/* отвечают «нет модуля»
    import vertical
except Exception:  # noqa
    vertical = None
else:
    vertical.EARS = lambda: ears_state()                  # 28.12: готовую дорожку коротких слушает та же модель, что и запись
    vertical.HOP_CACHE = lambda: cache_dir('hop', 1)      # 28.12: «Перелёт» рисуется заранее, до записи (/hop/ahead) — короткие берут его оттуда же
try:  # 02.01.2027 (задача 102) «Автоматизация»: ролики с одного-двух телефонов, вставки по теме (avto/); нет модуля — новости как раньше, /avto/* отвечают «нет модуля»
    from avto import montage as avto
except Exception as e:  # noqa
    print('«Автоматизация»: нет модуля —', e, flush=True)
    avto = None

KEY = os.environ.get('WORKER_KEY', '')
MEDIA = os.environ.get('MEDIA_DIR', '/data/media')
MAP_STYLE = os.environ.get('MAP_STYLE', 'light')   # карта-локатор: light / dark / tactical / old (прежняя)
STATE = os.environ.get('STATE_DIR', '/data/state')
PUBLIC = os.environ.get('PUBLIC_BASE', '').rstrip('/')
SA_FILE = os.environ.get('SA_FILE', '/secrets/sa.json')
FONT = os.environ.get('FONT_FILE', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf')
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36'
W, H, FPS = 1920, 1080, 30
os.makedirs(MEDIA, exist_ok=True)
os.makedirs(STATE, exist_ok=True)

app = FastAPI(title='konveyer-worker')
HEAVY = ThreadPoolExecutor(max_workers=1)   # запись, рендер, доработка — по одному
LIGHT = ThreadPoolExecutor(max_workers=3)   # вставки, кадры, звук
SHOT = asyncio.Semaphore(2)                 # одновременно не больше 2 страниц браузера
JOBS, JLOCK, JFILE = {}, threading.Lock(), os.path.join(STATE, 'jobs.json')


# ---------- задачи (job_id → статус), переживают перезапуск ----------
def save_jobs():
    with JLOCK:
        tmp = JFILE + '.tmp'
        with open(tmp, 'w') as f:
            json.dump(JOBS, f)
        os.replace(tmp, JFILE)


try:
    with open(JFILE) as f:
        JOBS.update(json.load(f))
except Exception:
    JOBS.clear()   # незаконченные задачи прошлого запуска — resume_jobs() в самом конце файла


# ---------- ход задачи для «Хода выпуска» в Студии (05.12) ----------
# Тяжёлая задача (скачивание записи, монтаж) пишет сюда, что делает сейчас (label), проценты всей задачи (pct),
# полоски (bars: скачивание с Диска, лёгкая копия), оценку «осталось» (eta, с) и предупреждения (warn) — то, что раньше
# было только в логе. Проценты ffmpeg — из его же отчёта (-progress в файл), скачивания — по байтам. Студия спрашивает
# GET /progress раз в 2 с. Ответы /jobs и /render не меняются (К5 и Студия читают их как раньше).
# Выключить: WORKER_PROGRESS=0 в окружении сервера монтажа — всё как раньше, без процентов.
PROGRESS_ON = os.environ.get('WORKER_PROGRESS', '1') != '0'
_TL = threading.local()            # какая задача идёт в этом потоке
PLOCK = threading.Lock()
EVENTS = {}                        # выпуск → лёгкие шаги (звук для расшифровки, кадры для проверки): [{'k', 'st', 'at'}]


def cur_job():
    return getattr(_TL, 'jid', None)


def prog(jid=None, bar=None, **kw):
    """Записать ход задачи. bar — одна полоска {'k', 'label', 'pct', 'eta', …}; expect + rule ('min' — части идут
    одновременно, 'avg' — друг за другом) — проценты всей задачи считаются из полосок. Ход — новый словарь каждый раз
    (запись задач в файл в это время читает старый, без гонки)."""
    jid = jid or cur_job()
    if not (PROGRESS_ON and jid and jid in JOBS):
        return
    now = time.time()
    with PLOCK:
        j = JOBS.get(jid)
        if j is None:
            return
        p = dict(j.get('progress') or {})
        if bar:
            b = dict(bar, at=round(now, 1))
            p['bars'] = sorted([x for x in (p.get('bars') or []) if x.get('k') != b.get('k')] + [b],
                               key=lambda x: 0 if x.get('k') == 'dl' else 1)
        p.update(kw)
        exp, rule = p.get('expect'), p.get('rule')
        if exp and rule in ('min', 'avg'):
            got = {x.get('k'): x for x in (p.get('bars') or [])}
            vals = [float(got[k].get('pct') or 0) if k in got else 0.0 for k in exp]
            p['pct'] = round(min(vals) if rule == 'min' else sum(vals) / len(vals), 1)
            etas = [got[k].get('eta') for k in exp if k in got and got[k].get('eta') is not None and float(got[k].get('pct') or 0) < 100]
            p['eta'] = int(max(etas)) if (rule == 'min' and etas) else None
        elif p.get('pct') is not None and 'eta' not in kw:   # оценка по скорости с начала задачи
            el, pc = now - float(j.get('started') or now), float(p['pct'])
            p['eta'] = int(el * (100 - pc) / pc) if (pc >= 3 and el >= 20) else None
        p['at'] = round(now, 1)
        j['progress'] = p


def warn(msg, jid=None):
    """Предупреждение по ходу задачи (что-то не вышло, работаем запасным ходом) — Студия покажет сразу, не только в логе."""
    jid = jid or cur_job()
    if not (PROGRESS_ON and jid and jid in JOBS):
        return
    with PLOCK:
        p = dict(JOBS[jid].get('progress') or {})
        w = [x for x in (p.get('warn') or []) if x != msg][-5:] + [str(msg)[:240]]
        p['warn'] = w
        JOBS[jid]['progress'] = p


def ev(ep, k, st):
    """Лёгкий шаг выпуска (звук для расшифровки, кадры для проверки): run / done / err — для «Хода выпуска»."""
    if not (PROGRESS_ON and ep):
        return
    e = clean(ep)
    with PLOCK:
        EVENTS[e] = (EVENTS.get(e) or [])[-15:] + [{'k': k, 'st': st, 'at': round(time.time(), 1)}]
        if len(EVENTS) > 60:  # память не растёт: старые выпуски прочь
            for old in sorted(EVENTS, key=lambda x: EVENTS[x][-1]['at'])[:len(EVENTS) - 60]:
                EVENTS.pop(old, None)


def submit(fn, *args, ep=None, kind=''):
    jid = uuid.uuid4().hex[:12]
    # все ключи — сразу: запись задач в файл не должна видеть, как словарь задачи растёт по ходу
    JOBS[jid] = {'status': 'queued', 'created': time.time(), 'ep': clean(ep) if ep else '', 'kind': kind,
                 'started': None, 'finished': None, 'progress': None}
    save_jobs()

    def wrap():
        JOBS[jid]['started'] = time.time()
        JOBS[jid]['status'] = 'running'
        save_jobs()
        _TL.jid = jid
        try:
            JOBS[jid].update(status='done', result=fn(*args))
        except Exception as e:  # noqa
            JOBS[jid].update(status='error', error=str(e)[-1500:])
        finally:
            _TL.jid = None
        JOBS[jid]['finished'] = time.time()
        save_jobs()
    HEAVY.submit(wrap)
    return {'job_id': jid}


# ---------- шаги выпуска (22.12, Главный план 10.2, задача 70; worker/steps.py) ----------
# Скачивание и сборка — задачи с сохранённым входом. Та же работа уже идёт — отдаём её номер, а не вторую такую же; уже сделана и файлы
# на месте — сразу готовый итог. Сбой — повторяем этот же шаг сами (steps.PAUSES), К5 об этом даже не узнаёт. Сервер перезапустился
# посреди шага — шаг продолжается под тем же номером задачи: скачивание с места обрыва, сборка — с готовыми кусками.
# Выключить: WORKER_STEPS=0 в worker.env — один сбой роняет задачу, как раньше.
STEPS_ON = steps is not None and os.environ.get('WORKER_STEPS', '1') != '0'
STEP_FN = {}               # вид задачи → функция(ep, args, job) → (итог, файлы итога); заполняется ниже, у самих шагов
SLOCK = threading.Lock()   # два одинаковых запроса сразу — одна задача


def submit_step(kind, ep, args, fp):
    """Поставить тяжёлый шаг в очередь. args — маленький словарь: он хранится в jobs.json и переживает перезапуск."""
    e = clean(ep)
    with SLOCK:
        for jid, j in list(JOBS.items()):
            if j.get('ep') == e and j.get('kind') == kind and j.get('fp') == fp and j.get('status') in ('queued', 'running'):
                print('шаг «%s» %s уже идёт — второй такой не ставлю' % (steps.NAMES.get(kind, kind), e), flush=True)
                return {'job_id': jid, 'same': True}
        jid, now = uuid.uuid4().hex[:12], time.time()
        job = {'status': 'queued', 'created': now, 'ep': e, 'kind': kind, 'started': None, 'finished': None, 'progress': None,
               'args': args, 'fp': fp, 'starts': 0, 'result': None, 'error': None}
        res = steps.ready(epdir(ep), kind, fp)
        if res is not None:
            print('шаг «%s» %s уже сделан — беру готовое' % (steps.NAMES.get(kind, kind), e), flush=True)
            job.update(status='done', started=now, finished=now, result=dict(res, step_reused=True), progress={'pct': 100.0, 'label': 'Уже сделано — беру готовое', 'reused': True, 'at': round(now, 1)})
        JOBS[jid] = job
    save_jobs()
    if res is None:
        HEAVY.submit(run_step, jid)
    return dict({'job_id': jid}, **({'ready': True} if res is not None else {}))


def run_step(jid):
    """Задача шага: сделать, при сбое — подождать и повторить этот же шаг, не вышло совсем — ошибка (дальше решает К5)."""
    j = JOBS[jid]
    kind, d = j['kind'], epdir(j['ep'])
    name, pauses = steps.NAMES.get(kind, kind), steps.PAUSES.get(kind, ())
    j['starts'] = int(j.get('starts') or 0) + 1
    j.update(status='running', started=time.time(), finished=None)
    _TL.jid = jid
    n = 0
    try:
        while True:
            n += 1
            steps.begin(d, kind, j.get('fp'))
            save_jobs()
            try:
                res, files = STEP_FN[kind](j['ep'], j.get('args') or {}, j)
            except Exception as e:  # noqa
                steps.fail(d, kind, e)
                if n > len(pauses) or steps.permanent(e):
                    raise
                wait = pauses[n - 1]
                print('шаг «%s» %s не вышел (%s) — повторю его через %d с' % (name, j['ep'], e, wait), flush=True)
                warn('%s: сбой (%s) — повторяю только этот шаг, попытка %d из %d' % (name, str(e)[-120:].strip(), n + 1, len(pauses) + 1), jid)
                prog(jid, label='%s: сбой, повторю этот шаг через %d с (попытка %d из %d)' % (name, wait, n + 1, len(pauses) + 1), bars=[], expect=None, rule=None)
                time.sleep(wait)
                continue
            steps.done(d, kind, res, files, note='со %d-й попытки' % n if n > 1 else '')
            j.update(status='done', result=res)
            break
    except Exception as e:  # noqa
        j.update(status='error', error=str(e)[-1500:])
    finally:
        _TL.jid = None
    j['finished'] = time.time()
    save_jobs()


def resume_jobs():
    """После перезапуска сервера: шаги, которые шли или ждали, — продолжить под теми же номерами; остальные — ошибка, как раньше."""
    for jid, j in sorted(JOBS.items(), key=lambda x: float(x[1].get('created') or 0)):
        if j.get('status') not in ('queued', 'running'):
            continue
        n = int(j.get('starts') or 0)
        if STEPS_ON and j.get('kind') in STEP_FN and isinstance(j.get('args'), dict) and os.path.isdir(os.path.join(MEDIA, clean(j.get('ep')))) and n < steps.MAX_STARTS:
            j['status'] = 'queued'
            print('сервер перезапускался — продолжаю шаг «%s» %s (запуск %d)' % (steps.NAMES.get(j['kind'], j['kind']), j['ep'], n + 1), flush=True)
            if n:   # шаг уже шёл — это видно в «Ходе выпуска»
                warn('Сервер монтажа перезапускался — продолжаю этот же шаг', jid)
            HEAVY.submit(run_step, jid)
        else:
            j.update(status='error', error='сервер монтажа перезапускался — запусти шаг ещё раз' if n < 2 else 'сервер монтажа перезапускался %d раза на этом шаге — похоже, ему не хватает памяти' % n)


async def bg(fn, *args, pool=LIGHT):
    return await asyncio.get_running_loop().run_in_executor(pool, lambda: fn(*args))


@app.middleware('http')
async def guard_key(request: Request, call_next):
    if request.url.path != '/health' and KEY and request.headers.get('x-worker-key') != KEY:
        return JSONResponse({'error': 'нет доступа'}, status_code=401)
    try:
        return await call_next(request)
    except Exception as e:  # noqa
        return JSONResponse({'error': str(e)[-1500:]}, status_code=500)


# ---------- помощники ----------
def clean(s, n=80):
    return re.sub(r'[^A-Za-z0-9_\-]', '_', str(s or ''))[:n] or 'x'


def epdir(ep, *sub):
    p = os.path.join(MEDIA, clean(ep), *sub)
    os.makedirs(p, exist_ok=True)
    return p


def pub(path):
    return (PUBLIC + '/' + os.path.relpath(path, MEDIA).replace(os.sep, '/')) if (PUBLIC and path) else ''


def _cg(*names):
    """Первый читаемый файл контроля памяти контейнера (cgroup v2, затем v1)."""
    for n in names:
        try:
            with open(os.path.join('/sys/fs/cgroup', n)) as f:
                return f.read()
        except OSError:
            continue
    return ''


def oom_kills():
    """Сколько раз система убивала процессы контейнера за нехватку памяти (−1 — не узнать)."""
    m = re.search(r'oom_kill (\d+)', _cg('memory.events', 'memory/memory.oom_control'))
    return int(m.group(1)) if m else -1


def mem_info():
    """Память сервера монтажа: лимит контейнера, сколько занято процессами (без кэша файлов — его система отдаёт сама),
    сколько раз процессы убивали за нехватку памяти (для /health и сообщений)."""
    gb = lambda v: round(int(v) / 1073741824, 2) if str(v).strip().isdigit() else None  # noqa: E731
    lim = gb(_cg('memory.max', 'memory/memory.limit_in_bytes').strip())
    st = dict(ln.split()[:2] for ln in _cg('memory.stat', 'memory/memory.stat').splitlines() if len(ln.split()) >= 2)
    used = st.get('anon') or st.get('rss')
    return {'limit_gb': lim if lim and lim < 1024 else None, 'used_gb': gb(used) if used else None,
            'with_cache_gb': gb(_cg('memory.current', 'memory/memory.usage_in_bytes').strip()), 'oom_kills': oom_kills()}


_FFPROG = []


def ff_progress_ok():
    """Умеет ли ffmpeg писать ход в файл (-progress, -stats_period) — проверяем один раз; не умеет — без процентов."""
    if not _FFPROG:
        try:
            r = subprocess.run(['ffmpeg', '-hide_banner', '-v', 'error', '-progress', os.devnull, '-stats_period', '1', '-f', 'lavfi',
                                '-i', 'anullsrc=r=8000:cl=mono', '-t', '0.05', '-f', 'null', '-'], capture_output=True, timeout=30)
            _FFPROG.append(r.returncode == 0)
        except Exception:
            _FFPROG.append(False)
    return _FFPROG[0]


def _ff_watch(path, total, cb, stop):
    """Раз в секунду: сколько секунд выхода ffmpeg уже сделал (out_time_us) и с какой скоростью (×) — в cb(доля, скорость, секунды)."""
    while not stop.wait(1.0):
        try:
            with open(path, 'rb') as f:
                f.seek(0, 2)
                f.seek(max(0, f.tell() - 2048))
                tail = f.read().decode('ascii', 'ignore')
        except OSError:
            continue
        us = re.findall(r'out_time_us=(\d+)', tail)
        if not us:
            continue
        t = int(us[-1]) / 1e6
        sp = re.findall(r'speed=\s*([0-9.]+)x', tail)
        try:
            cb(max(0.0, min(1.0, t / total)) if total and total > 0 else None, float(sp[-1]) if sp else None, t)
        except Exception:  # ход — не повод ронять монтаж
            pass


def sh(cmd, timeout=None, track=None):
    """track = (секунд на выходе, cb(доля 0..1, скорость ×, секунды)) — ход ffmpeg для «Хода выпуска» (только в задаче)."""
    if track and PROGRESS_ON and cmd and os.path.basename(str(cmd[0])) == 'ffmpeg' and cur_job() and ff_progress_ok():
        fd, pf = tempfile.mkstemp(suffix='.ffprog')
        os.close(fd)
        stop = threading.Event()
        th = threading.Thread(target=_ff_watch, args=(pf, track[0], track[1], stop), daemon=True)
        th.start()
        try:
            return _sh([cmd[0], '-progress', pf, '-stats_period', '1'] + list(cmd[1:]), timeout)
        finally:
            stop.set()
            th.join(3)
            try:
                os.remove(pf)
            except OSError:
                pass
    return _sh(cmd, timeout)


FF_SAID = {}      # {файл на выходе: на что жаловался FFmpeg}


def _sh(cmd, timeout=None):
    k0 = oom_kills()
    p = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, timeout=timeout)
    if p.returncode:
        err = (p.stderr or p.stdout or '').strip()[-1200:]
        if p.returncode < 0:  # процесс убит сигналом: сам ffmpeg ничего не успевает написать — объясняем сами
            why = 'остановлен системой (сигнал %d)' % -p.returncode
            if p.returncode == -9 or oom_kills() > k0 >= 0:
                lim = mem_info().get('limit_gb')
                why += ' — не хватило памяти сервера монтажа' + (' (лимит %g ГБ)' % lim if lim else '')
            err = why + ('; ' + err if err else '')
        raise RuntimeError(str(cmd[0]) + ': ' + (err or 'ошибка, код %d' % p.returncode))
    if p.stderr and os.path.basename(str(cmd[0])) == 'ffmpeg':      # 28.12: закончил «без ошибки», но жаловался — пригодится, если файл вышел не той длины
        if len(FF_SAID) > 60:
            FF_SAID.clear()
        FF_SAID[str(cmd[-1])] = p.stderr.strip()[-300:]
    return p.stdout


HDR_TRC = ('arib-std-b67', 'smpte2084')  # HLG (iPhone, Android) и PQ (HDR10)


def probe(path, pre=()):
    """pre — параметры перед входом (например, заголовок авторизации, когда вход — ссылка на Диск)."""
    j = json.loads(sh(['ffprobe', '-v', 'error'] + list(pre) + ['-show_streams', '-show_format', '-of', 'json', path], timeout=300))
    v = next((s for s in j['streams'] if s.get('codec_type') == 'video'), None)
    a = next((s for s in j['streams'] if s.get('codec_type') == 'audio'), None)
    rot = 0
    for sd in ((v or {}).get('side_data_list') or []):
        if sd.get('rotation') is not None:
            rot = int(float(sd['rotation']))
    return {'duration': float(j['format'].get('duration') or 0), 'width': int(v['width']) if v else 0,
            'height': int(v['height']) if v else 0, 'video': bool(v), 'audio': bool(a),
            'codec': str((v or {}).get('codec_name') or ''), 'pix_fmt': str((v or {}).get('pix_fmt') or ''),
            'transfer': str((v or {}).get('color_transfer') or ''), 'rotation': rot}


def heavy_video(p):
    """4K, HDR или 10 бит: такую запись монтаж напрямую не тянет по памяти — сначала делаем лёгкую копию."""
    w, h = p.get('width') or 0, p.get('height') or 0
    return (max(w, h) > W or min(w, h) > H or p.get('transfer') in HDR_TRC
            or bool(re.search(r'p(9|10|12|14|16)(le|be)$', str(p.get('pix_fmt') or ''))))


_ZSCALE = []


def has_zscale():
    if not _ZSCALE:
        try:
            out = subprocess.run(['ffmpeg', '-hide_banner', '-filters'], capture_output=True, text=True, timeout=30).stdout
            _ZSCALE.append(' zscale ' in out and ' tonemap ' in out)
        except Exception:
            _ZSCALE.append(False)
    return _ZSCALE[0]


# HDR → обычная картинка (SDR, BT.709). Без этого запись iPhone с HDR выходит блёклой и серой.
# Тонмаппинг — на уже уменьшенном кадре: в 4 раза дешевле, чем на 4K. Без zimg в ffmpeg — запасной ход: только перевод цветов.
TONEMAP = os.environ.get('HDR_TONEMAP', 'hable')


def sdr_chain(p, tm=None):
    """Фильтры для перевода HDR в SDR (пустая строка, если запись и так SDR). Заканчивается запятой."""
    trc = p.get('transfer')
    if trc not in HDR_TRC:
        return ''
    tm = tm or TONEMAP
    if has_zscale():
        return ('zscale=tin=%s:min=bt2020nc:pin=bt2020:rin=tv:t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,'
                'tonemap=tonemap=%s:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p,' % (trc, tm))
    return 'colorspace=all=bt709:iall=bt2020:fast=1:format=yuv420p,'


# Лёгкая копия — промежуточный файл (из него монтаж собирает ролик заново). Замер 05.12 на 4K HEVC: весь процессор занят,
# veryfast crf 18 → ultrafast crf 16 — на ~25% быстрее, похожесть на исходник (SSIM) даже выше, файл крупнее (места хватает),
# и монтажу его легче распаковывать. Вернуть как было: LIGHT_PRESET=veryfast LIGHT_CRF=18 в окружении сервера монтажа.
LIGHT_PRESET = os.environ.get('LIGHT_PRESET', 'ultrafast')
LIGHT_CRF = os.environ.get('LIGHT_CRF', '16')
# Лёгкая копия прямо во время скачивания с Диска (−~4 мин). LIGHT_STREAM=0 — как раньше: сначала скачать, потом пережать.
LIGHT_STREAM = os.environ.get('LIGHT_STREAM', '1') != '0'


# Звук в файле с телефона может начаться позже картинки (наушники, внешний микрофон) или прерваться. Без этого он сдвигался к началу, и вся
# запись шла с голосом мимо губ, а вырезы — мимо слов (24.12, задача 83; у коротких — vertical.audio_map). На этом месте — тишина.
AUDIO_FROM_0 = 'aresample=async=1:first_pts=0'


def light_cmd(inp, p, out):
    """ffmpeg: тяжёлая запись → 1080p, 30 к/с, SDR. inp — параметры входа (['-i', путь] или с заголовками для ссылки)."""
    vf = ('scale=%d:%d:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=bicubic,' % (W, H)) + sdr_chain(p) + \
         'fps=%d:start_time=0,format=yuv420p,setsar=1' % FPS      # start_time (28.12): картинка в записи началась позже звука — первый кадр с нуля, иначе ролик короче голоса
    return (['ffmpeg', '-y', '-v', 'error'] + list(inp) + ['-map', '0:v:0', '-map', '0:a:0?', '-vf', vf,
            '-c:v', 'libx264', '-preset', LIGHT_PRESET, '-crf', LIGHT_CRF, '-g', '60', '-pix_fmt', 'yuv420p',
            '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709',
            *(['-af', AUDIO_FROM_0] if p.get('audio') else []), '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', out])


def light_bar(jid, dur, label='Лёгкая копия 1080p', k='light'):
    """Ход лёгкой копии для «Хода выпуска»: доля записи, скорость (× к реальному времени), сколько осталось."""
    def cb(frac, speed, t):
        prog(jid, bar={'k': k, 'label': label, 'pct': round(frac * 100, 1) if frac is not None else None,
                       'speed_x': round(speed, 2) if speed else None,
                       'eta': int(max(0.0, dur - t) / speed) if (speed and speed > 0.01) else None})
    return cb


def make_light(ep):
    """Тяжёлую запись (4K, HDR, 10 бит) один раз пережимаем в лёгкую: 1080p, 30 к/с, SDR — она становится raw.mp4,
    с ней работают звук, кадры и монтаж. Оригинал остаётся рядом (orig.mp4): из него режутся шортсы — 9:16 из 4K резче.
    Зачем: 27 минут 4K HDR с iPhone монтаж открывал заново под каждую заставку главы — это больше 6 ГБ памяти,
    система останавливала монтаж. Не вышло пережать — оставляем оригинал, как было раньше."""
    d = epdir(ep)
    raw, orig = os.path.join(d, 'raw.mp4'), os.path.join(d, 'orig.mp4')
    if os.path.exists(orig) and os.path.exists(raw):
        return {'light': True, 'done_before': True}
    p = probe(raw)
    if not heavy_video(p):
        return {'light': False}
    tmp = raw + '.light.mp4'
    t0 = time.time()
    jid = cur_job()
    if jid:  # «Ход выпуска»: копия идёт после скачивания (или запись скачана раньше) — проценты считаем по ней
        pr = (JOBS.get(jid) or {}).get('progress') or {}
        prog(jid, label='Делаю лёгкую копию 1080p из скачанной записи', expect=['dl', 'light'] if pr.get('bars') else ['light'],
             rule='min', media_s=round(p['duration'], 1))
    try:
        sh(light_cmd(['-i', raw], p, tmp), timeout=6 * 3600, track=(p['duration'], light_bar(jid, p['duration'])))
        lp = probe(tmp)
        if not lp['video'] or abs(lp['duration'] - p['duration']) > 2.0:
            raise RuntimeError('лёгкая копия вышла другой длины: %.1f с вместо %.1f' % (lp['duration'], p['duration']))
        os.replace(raw, orig)
        os.replace(tmp, raw)
        prog(jid, bar={'k': 'light', 'label': 'Лёгкая копия 1080p', 'pct': 100.0, 'eta': 0, 'took': int(time.time() - t0)})
        print('лёгкая копия записи готова за %d с: %dx%d %s → 1080p SDR' % (time.time() - t0, p['width'], p['height'], p['transfer'] or p['pix_fmt']), flush=True)
        return {'light': True, 'seconds': int(time.time() - t0), 'from': '%dx%d %s' % (p['width'], p['height'], p['transfer'] or p['pix_fmt'])}
    except Exception as e:
        print('лёгкая копия записи не вышла, монтирую оригинал как есть:', e, flush=True)
        warn('Лёгкая копия не вышла — монтаж пойдёт по оригиналу (медленнее, нужно больше памяти)', jid)
        try:
            os.remove(tmp)
        except OSError:
            pass
        return {'light': False, 'error': str(e)[:300]}


def bad_ip(a):
    ip = ipaddress.ip_address(a)
    return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified


HOST_OK = {}


def host_ok(host):
    if host not in HOST_OK:
        try:  # имена без точки — это внутренние сервисы docker (n8n, postgres…) — нельзя
            HOST_OK[host] = ('.' in host or ':' in host) and not any(bad_ip(i[4][0]) for i in socket.getaddrinfo(host, None))
        except Exception:
            HOST_OK[host] = False
    return HOST_OK[host]


def safe_url(url):
    u = urllib.parse.urlparse(str(url or ''))
    if u.scheme not in ('http', 'https') or not u.hostname or not host_ok(u.hostname):
        raise ValueError('адрес запрещён или не http(s): ' + str(url)[:150])
    return str(url)


BOT_UA = 'BezSkazokPipeline/1.0 (bezskazokfm@proton.me)'  # Wikimedia требует «представиться» с контактом, браузерный UA с сервера режет


def _ua_for(url):
    h = (urllib.parse.urlparse(url).hostname or '').lower()
    return BOT_UA if h.endswith(('wikimedia.org', 'wikipedia.org', 'wikidata.org')) else UA


def fetch(url, dest, max_mb=400):
    hops, waits = 0, 0
    while hops < 6:  # редиректы проверяем сами — каждый адрес через safe_url
        safe_url(url)
        r = requests.get(url, stream=True, timeout=60, allow_redirects=False, headers={'User-Agent': _ua_for(url)})
        if r.status_code in (301, 302, 303, 307, 308):
            url = urllib.parse.urljoin(url, r.headers.get('location', ''))
            hops += 1
            continue
        if r.status_code == 429 and waits < 2:  # сток притормаживает — подождать и повторить, а не терять вставку
            waits += 1
            try:
                pause = min(8.0, float(r.headers.get('retry-after') or 0) or 2.5 * waits)
            except ValueError:
                pause = 2.5 * waits
            r.close()
            time.sleep(pause)
            continue
        r.raise_for_status()
        n = 0
        with open(dest + '.part', 'wb') as f:
            for ch in r.iter_content(1 << 20):
                n += len(ch)
                if n > (max_mb << 20):
                    raise ValueError('файл больше %d МБ' % max_mb)
                f.write(ch)
        os.replace(dest + '.part', dest)
        return r.headers.get('content-type', '')
    raise ValueError('слишком много перенаправлений')


def domain(url):
    return (urllib.parse.urlparse(str(url or '')).hostname or '').replace('www.', '')


# ---------- браузер (скриншоты и графика) ----------
PW = {}


async def browser():
    if 'b' not in PW or not PW['b'].is_connected():
        from playwright.async_api import async_playwright
        PW['p'] = await async_playwright().start()
        PW['b'] = await PW['p'].chromium.launch(args=['--no-sandbox', '--disable-dev-shm-usage'])
    return PW['b']


HIDE_JS = r"""() => {
  const kill = e => { try { e.remove(); } catch (x) {} };
  document.querySelectorAll('[id*="cookie" i],[class*="cookie" i],[id*="consent" i],[class*="consent" i],[class*="gdpr" i],[class*="paywall" i],[class*="popup" i],[class*="modal" i],[aria-modal="true"],[role="dialog"]')
    .forEach(e => { const s = getComputedStyle(e); if (['fixed', 'sticky', 'absolute'].includes(s.position)) kill(e); });
  document.querySelectorAll('body *').forEach(e => { const s = getComputedStyle(e); if ((s.position === 'fixed' || s.position === 'sticky') && e.getBoundingClientRect().height > 120) kill(e); });
  for (const el of [document.documentElement, document.body]) if (el) { el.style.setProperty('overflow', 'auto', 'important'); }
}"""

MARK_JS = r"""(p) => {
  const words = String(p || '').replace(/[«»"“”]/g, '').split(/\s+/).filter(Boolean);
  for (let n = Math.min(words.length, 8); n >= 3; n--) {
    for (let s = 0; s + n <= Math.min(words.length, 12); s++) {
      const q = words.slice(s, s + n).join(' ');
      window.getSelection().removeAllRanges(); window.scrollTo(0, 0);
      if (!window.find(q, false, false, true, false, false, false)) continue;
      const sel = window.getSelection(); if (!sel.rangeCount) continue;
      const r = sel.getRangeAt(0); const m = document.createElement('mark');
      m.style.cssText = 'background:#ffd60a;color:#000;padding:2px 4px;border-radius:4px;box-shadow:0 0 0 6px rgba(255,214,10,.4)';
      try { r.surroundContents(m); } catch (e) { try { m.appendChild(r.extractContents()); r.insertNode(m); } catch (e2) {} }
      sel.removeAllRanges();
      (m.isConnected ? m : (r.startContainer.parentElement || document.body)).scrollIntoView({ block: 'center' });
      return true;
    }
  }
  window.scrollTo(0, 0); return false;
}"""

BLOCKED = re.compile(r'captcha|just a moment|access denied|attention required|не робот|доступ запрещ|verify you are human', re.I)


async def route_guard(route):
    u = route.request.url
    if u.startswith(('data:', 'blob:')) or host_ok(urllib.parse.urlparse(u).hostname or ''):
        await route.continue_()
    else:
        await route.abort()


async def block_all(route):
    await (route.continue_() if route.request.url.startswith(('data:', 'about:')) else route.abort())


TG_POST = re.compile(r'^https?://(?:www\.)?t\.me/(?:s/)?([A-Za-z0-9_]{4,64})/(\d+)(?:[/?#]|$)', re.I)
CLIP_W, CLIP_H = 1280, 720   # «чистый» скрин статьи: кадр 16:9 вокруг выделенной фразы (крупнее, чем вся страница)
RECT_JS = "() => { const m = document.querySelector('mark'); if (!m) return null; const r = m.getBoundingClientRect(); return {x: r.x, y: r.y, w: r.width, h: r.height}; }"


async def shot_tg_post(ch, mid, highlight, out):
    """Пост Telegram — только сам пост: страница встраивания одного поста (?embed=1), снимок пузыря поста, без пустых полей.
    Очень длинный пост — кусок вокруг выделенной фразы (или начало), чтобы карточка не стала узкой полоской."""
    # 14.12: окно уже (440 вместо 560) и чётче (×2,5): пузырь поста уже — буквы на карточке в кадре крупнее (≈22 px против 17 на 1080p)
    ctx = await (await browser()).new_context(viewport={'width': 440, 'height': 1600}, device_scale_factor=2.5, locale='ru-RU',
                                              timezone_id='Europe/Sofia', user_agent=UA)
    try:
        page = await ctx.new_page()
        await page.route('**/*', route_guard)
        await page.goto('https://t.me/%s/%s?embed=1&mode=tme' % (ch, mid), wait_until='domcontentloaded', timeout=20000)   # 07.12: 30 → 20 с, дальше — карточка поста
        await page.wait_for_timeout(2200)
        el = await page.query_selector('.tgme_widget_message_bubble') or await page.query_selector('.tgme_widget_message')
        if not el:
            raise RuntimeError('на странице поста нет самого поста')
        found = await page.evaluate(MARK_JS, str(highlight or ''))
        await page.evaluate('() => window.scrollTo(0, 0)')
        await page.wait_for_timeout(300)
        box = await el.bounding_box()
        if not box or box['width'] < 200 or box['height'] < 80:
            raise RuntimeError('пост слишком маленький')
        x, y, w, h = box['x'], box['y'], box['width'], box['height']
        hmax = w * 1.3
        if h > hmax:
            top = y
            r = await page.evaluate(RECT_JS) if found else None
            if r:
                top = min(max(y, r['y'] + r['h'] / 2 - hmax / 2), y + h - hmax)
            y, h = top, hmax
        await page.screenshot(path=out, clip={'x': x, 'y': y, 'width': w, 'height': h}, full_page=True)
        return bool(found)
    finally:
        await ctx.close()


TG_TEXT = re.compile(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', re.S)
TG_OWNER = re.compile(r'class="tgme_widget_message_owner_name"[^>]*>(.*?)</a>', re.S)
TG_TIME = re.compile(r'<time[^>]*datetime="([^"]+)"')
NO_EMOJI = re.compile('[\U0001F000-\U0001FAFF☀-➿️‍⃣]')
RU_MON = ('января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря')


def tg_post_text(ch, mid):
    """07.12: текст поста Telegram обычным запросом, не браузером. Браузер с сервера иногда не открывает t.me (таймаут 30 с,
    скрины №9/39 05.12, №3 07.12), а обычный запрос (как у «Медиа из поста» через yt-dlp) проходит. Вернёт (канал, текст, дата);
    у поста нет текста — None."""
    last = None
    for attempt in range(2):
        try:
            r = requests.get('https://t.me/%s/%s?embed=1&mode=tme' % (ch, mid), timeout=12,
                             headers={'User-Agent': UA, 'Accept-Language': 'ru-RU,ru;q=0.9'})
            if r.status_code != 200:
                raise RuntimeError('t.me ответил %d' % r.status_code)
            h = r.text
            m = TG_TEXT.search(h)
            if not m:
                return None
            t = re.sub(r'<br\s*/?>', '\n', m.group(1))
            t = html.unescape(re.sub(r'<[^>]+>', '', t))
            t = re.sub(r'[ \t ]+', ' ', NO_EMOJI.sub('', t)).strip()
            o = TG_OWNER.search(h)
            owner = html.unescape(re.sub(r'<[^>]+>', '', o.group(1))).strip() if o else ''
            date = ''
            tm = TG_TIME.search(h)
            if tm:
                try:
                    d = datetime.datetime.fromisoformat(tm.group(1))
                    date = '%d %s %d' % (d.day, RU_MON[d.month - 1], d.year)
                except ValueError:
                    date = ''
            return (owner or ch), t, date
        except Exception as e:  # noqa
            last = e
            time.sleep(1.5)
    raise RuntimeError('текст поста не получил: %s' % last)


def tg_excerpt(txt, highlight, limit=400):
    """Длинный пост — кусок с выделенной фразой (с начала её предложения), иначе начало поста."""
    txt = re.sub(r'\s+', ' ', str(txt or '')).strip()
    if len(txt) <= limit:
        return txt
    start = 0
    hw = re.findall(r'\w+', str(highlight or '').lower())[:4]
    if hw:
        m = re.search(r'\W+'.join(re.escape(w) for w in hw), txt.lower())
        if m:
            s = max(txt.rfind('. ', 0, m.start()), txt.rfind('! ', 0, m.start()), txt.rfind('? ', 0, m.start()))
            start = s + 2 if s >= 0 else m.start()
            if len(txt) - start < limit * 0.6:   # фраза в самом конце — берём побольше перед ней
                start = max(0, len(txt) - limit)
    cut = txt[start:start + limit]
    if start + limit < len(txt):
        cut = cut[:cut.rfind(' ')] if ' ' in cut else cut
        cut = cut.rstrip(' ,;:—–-') + '…'
    return ('…' + cut.lstrip()) if start > 0 else cut


async def tg_post_card(ch, mid, highlight, out, text='', owner=''):
    """07.12: пост Telegram нашей карточкой «пост в Telegram» (та же, что вставка post): текст поста обычным запросом,
    картинка — без интернета. Текст не получили — фраза из сценария (это цитата из поста). Вернёт True, если текст из самого поста.
    14.12: text — текст поста из материалов Студии (К4 отдаёт data.post_text): тогда t.me не нужен вовсе."""
    got = None
    if len(re.sub(r'\s+', ' ', str(text or '')).strip()) >= 12:
        got = (str(owner or ch), re.sub(r'[ \t]+', ' ', NO_EMOJI.sub('', str(text))).strip(), '')
    else:
        try:
            got = await bg(tg_post_text, ch, mid)
        except Exception as e:  # noqa
            print('пост %s/%s: %s' % (ch, mid, e), flush=True)
    owner, txt, date = got if got else (ch, '', '')
    txt = tg_excerpt(txt, highlight) if txt else re.sub(r'\s+', ' ', re.sub(r'[«»"“”]', '', str(highlight or ''))).strip()
    if len(txt) < 12:
        raise RuntimeError('нет текста поста')
    htm = gfx.card('post', {'channel': owner, 'post_text': txt, 'date': date}, {}, 'dark', 1)
    async with SHOT:
        ctx = await (await browser()).new_context(viewport={'width': W, 'height': H})
        try:
            page = await ctx.new_page()
            await page.route('**/*', block_all)   # без интернета: шрифты и графика свои
            await page.set_content(htm, wait_until='load')
            await page.evaluate('() => document.fonts ? document.fonts.ready.then(() => 1) : 1')
            await page.evaluate('() => document.getAnimations().forEach(a => { try { a.finish(); } catch (e) {} })')
            await page.wait_for_timeout(150)
            await page.screenshot(path=out)
        finally:
            await ctx.close()
    return bool(got)


@app.post('/screenshot')
async def screenshot(req: Request):
    b = await req.json()
    url = safe_url(b.get('url'))
    out = os.path.join(epdir(b.get('episode_id'), 'inserts'), clean(b.get('name') or 'shot') + '.png')
    tidy = bool(b.get('tidy'))   # «Чистые скрины» у направления (03.12)
    tgm = TG_POST.match(url)
    # 14.12: пост Telegram — всегда только сам пост (страница t.me целиком в кадре нечитаема: пост мелко посередине), две попытки
    tg = tgm
    if tg:
        for attempt in range(2):
            try:
                async with SHOT:
                    found = await shot_tg_post(tg.group(1), tg.group(2), b.get('highlight'), out)
                return {'path': out, 'credit': 'Скриншот: ' + domain(url), 'highlighted': found, 'tidy': 'tg_post',
                        'captured_at': datetime.datetime.now(datetime.timezone.utc).isoformat()}
            except Exception as e:  # запасной ход — пост нашей карточкой (ниже)
                print('чистый скрин поста не вышел (%d):' % (attempt + 1), e, flush=True)
    if tgm:   # 07.12: страницу t.me целиком браузер с сервера не открывает (таймаут) — пост рисуем своей карточкой
        try:
            from_post = await tg_post_card(tgm.group(1), tgm.group(2), b.get('highlight'), out, b.get('post_text') or '', b.get('channel') or '')
            return {'path': out, 'credit': 'Пост: t.me/' + tgm.group(1), 'highlighted': False, 'tidy': 'tg_card', 'from_post': from_post,
                    'captured_at': datetime.datetime.now(datetime.timezone.utc).isoformat()}
        except Exception as e:  # совсем не вышло — страница целиком, как раньше
            print('карточка поста не вышла, снимаю страницу:', e, flush=True)
    async with SHOT:
        ctx = await (await browser()).new_context(viewport={'width': W, 'height': H}, locale='ru-RU', timezone_id='Europe/Sofia', user_agent=UA,
                                                  device_scale_factor=1.5 if tidy else 1)
        clipped = False
        try:
            page = await ctx.new_page()
            await page.route('**/*', route_guard)
            await page.goto(url, wait_until='domcontentloaded', timeout=30000)
            await page.wait_for_timeout(2500)
            title = await page.title() or ''
            text = await page.evaluate("() => (document.body && document.body.innerText || '').slice(0, 3000)")
            if BLOCKED.search(title) or (len(text) < 500 and BLOCKED.search(text)):
                raise RuntimeError('сайт не пустил автоматический браузер (защита от ботов)')
            await page.evaluate(HIDE_JS)   # убираем баннеры и окна поверх текста — ничего не «принимаем»
            found = await page.evaluate(MARK_JS, str(b.get('highlight') or ''))
            await page.wait_for_timeout(400)
            r = await page.evaluate(RECT_JS) if (tidy and found) else None
            if r and r['w'] > 0:   # кадр 16:9 вокруг выделенной фразы — текст крупнее
                cx = min(max(r['x'] + r['w'] / 2, CLIP_W / 2), W - CLIP_W / 2)
                cy = min(max(r['y'] + r['h'] / 2, CLIP_H / 2), H - CLIP_H / 2)
                await page.screenshot(path=out, clip={'x': cx - CLIP_W / 2, 'y': cy - CLIP_H / 2, 'width': CLIP_W, 'height': CLIP_H})
                clipped = True
            else:
                await page.screenshot(path=out)
        finally:
            await ctx.close()
    return {'path': out, 'credit': 'Скриншот: ' + domain(url), 'highlighted': bool(found), 'tidy': 'clip' if clipped else '',
            'captured_at': datetime.datetime.now(datetime.timezone.utc).isoformat()}


GFX_THEMES = gfx.THEMES  # темы карточек: тёмная, цвет акцента, светлая, контрастная (чёрный с жёлтым)


def theme_seed(ep):  # у каждого выпуска своя стартовая тема — соседние ролики начинаются по-разному
    return sum(str(ep or '').encode()) % len(GFX_THEMES)


async def shoot(page_html, seconds, folder, transparent=False, full=False, size=None):
    """Кадры анимации страницы, 30 к/с. full=False — только пока идёт анимация (дальше монтаж держит последний кадр).
    Время анимации выставляем на каждый кадр сами — результат одинаковый при любой загрузке сервера.
    size=(1080, 1920) — кадр 9:16 (карта коротких новостей, 19.12); без size — 1920×1080, как было."""
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder, exist_ok=True)
    vw, vh = size or (W, H)
    async with SHOT:
        ctx = await (await browser()).new_context(viewport={'width': vw, 'height': vh})
        try:
            page = await ctx.new_page()
            await page.route('**/*', block_all)   # графика собирается без интернета
            await page.set_content(page_html, wait_until='load')
            await page.evaluate('() => document.fonts ? document.fonts.ready.then(() => 1) : 1')
            end_ms = await page.evaluate("""() => { const a = document.getAnimations(); a.forEach(x => x.pause());
                return a.reduce((m, x) => { const t = x.effect.getComputedTiming().endTime; return isFinite(t) ? Math.max(m, t) : m; }, 0); }""")
            span = float(seconds) if full else min(float(seconds), float(end_ms) / 1000.0 + 0.1)
            n = max(1, int(round(span * FPS)))
            # когда ни одна анимация не идёт, кадр не меняется — копируем предыдущий вместо нового снимка (в разы быстрее)
            spans = await page.evaluate("""() => document.getAnimations().map(a => { const t = a.effect.getComputedTiming();
                const s = t.delay || 0; return [s, isFinite(t.endTime) ? t.endTime - (t.endDelay || 0) : 1e9]; })""")
            step, prev = 1000.0 / FPS, None
            for i in range(n):
                t, path = i * step, os.path.join(folder, 'f_%04d.png' % i)
                if prev and not any(a - step <= t <= b + step for a, b in spans):
                    shutil.copyfile(prev, path)
                else:
                    await page.evaluate('t => document.getAnimations().forEach(a => { a.currentTime = t; })', t)
                    await page.screenshot(path=path, omit_background=transparent)
                prev = path
        finally:
            await ctx.close()
    return n


async def shoot_png(page_html, out):
    """Запасной путь: неподвижная карточка в конечном виде."""
    async with SHOT:
        ctx = await (await browser()).new_context(viewport={'width': W, 'height': H})
        try:
            page = await ctx.new_page()
            await page.route('**/*', block_all)
            await page.set_content(page_html, wait_until='load')
            await page.evaluate('() => document.getAnimations().forEach(a => { a.pause(); a.currentTime = 60000; })')
            await page.screenshot(path=out)
        finally:
            await ctx.close()
    return out


def encode_frames(folder, n, seconds, out, transparent=False):
    """Кадры → ролик нужной длины: после анимации последний кадр держится до конца."""
    hold = max(0.0, float(seconds) - n / FPS)
    pad = ('tpad=stop_mode=clone:stop_duration=%.3f,' % hold) if hold > 0.02 else ''
    src = ['ffmpeg', '-y', '-v', 'error', '-framerate', str(FPS), '-i', os.path.join(folder, 'f_%04d.png')]
    try:
        if transparent:  # заставка главы: с прозрачностью, один формат кадров на весь ролик
            sh(src + ['-vf', pad + 'format=rgba', '-c:v', 'png', out], timeout=300)
        else:
            sh(src + ['-vf', pad + 'format=yuv420p', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '16', '-r', str(FPS), out], timeout=300)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    return out


# ---------- геокодер для карты-локатора: OpenStreetMap Nominatim (бесплатно; правила — не чаще 1 запроса в секунду, свой User-Agent) ----------
GEO_CACHE, GEO_LOCK, GEO_LAST = {}, threading.Lock(), [0.0]
GEO_NOT_PLACE = {'highway', 'amenity', 'shop', 'tourism', 'office', 'leisure', 'building', 'craft', 'club', 'historic'}
GEO_UA = 'BezSkazokStudio/1.0 (locator map; github.com/bobrovslavik1-hash/bez-skazok-studio)'


def geocode(place):
    """Место по названию → {lat, lon, name (по-русски), country, cc, type}. Не нашлось или нет сети — None (будет старая карточка)."""
    q = re.sub(r'\s+', ' ', str(place or '')).strip()[:120]
    if not q:
        return None
    if q in GEO_CACHE:
        return GEO_CACHE[q]
    res = None
    with GEO_LOCK:
        pause = 1.1 - (time.time() - GEO_LAST[0])
        if pause > 0:
            time.sleep(pause)
        try:
            import urllib.request      # 30.12: строка стояла ниже — внутри функции имя urllib становилось местным, и каждый запрос падал ещё до сети
            url = 'https://nominatim.openstreetmap.org/search?' + urllib.parse.urlencode(
                {'q': q, 'format': 'jsonv2', 'limit': 1, 'accept-language': 'ru', 'namedetails': 1, 'addressdetails': 1})
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': GEO_UA}), timeout=20) as r:
                arr = json.loads(r.read().decode('utf-8'))
            if arr and ',' not in q and float(arr[0].get('importance') or 0) < .45:      # 30.12: маленькое место без области и страны — таких названий бывает несколько; чужая точка хуже карточки
                print('геокодер: %s — место небольшое, а область не названа: остаётся карточка' % q, flush=True)
                arr = []
            if arr and arr[0].get('category') in GEO_NOT_PLACE:      # «Восточный фронт, Украина» — это улица в каком-то городе, а не место на карте
                print('геокодер: %s — нашлась улица или здание, а не место: остаётся карточка' % q, flush=True)
                arr = []
            if arr:
                a = arr[0]
                nd, ad = a.get('namedetails') or {}, a.get('address') or {}
                res = {'lat': float(a['lat']), 'lon': float(a['lon']), 'name': nd.get('name:ru') or a.get('name') or q,
                       'country': ad.get('country') or '', 'cc': str(ad.get('country_code') or '').upper(),
                       'type': a.get('addresstype') or a.get('type') or ''}
        except Exception as e:
            print('геокодер: %s — %s' % (q, e), flush=True)
        finally:
            GEO_LAST[0] = time.time()
    GEO_CACHE[q] = res
    return res


KYIV = {'lat': 50.4501, 'lon': 30.5234, 'name': 'Киев', 'from_gen': 'Киева'}


def geo_from(d, pfx=''):
    """Координаты места из данных вставки (их пишет сценарий): {lat, lon, name, region, country, cc, type} или None."""
    try:
        lat, lon = float(d.get(pfx + 'lat')), float(d.get(pfx + 'lon'))
    except (TypeError, ValueError):
        return None
    if not (-85 <= lat <= 85 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
        return None
    name = str(d.get(pfx + 'place') or (d.get('place') if not pfx else '') or '').strip()
    return {'lat': lat, 'lon': lon, 'name': name, 'region': '' if pfx else str(d.get('region') or ''),
            'country': '' if pfx else str(d.get('country') or ''), 'cc': '' if pfx else str(d.get('cc') or '').upper()[:2],
            'type': 'country' if (not pfx and str(d.get('place_type') or '') == 'country') else 'city',
            'from_gen': str(d.get('from_gen') or '') if pfx else ''}


@app.post('/pdf')
async def pdf(req: Request):
    """(10.12, «Аналитик» шаг 3) HTML-страница → PDF (A4) тем же Chrome, что рисует карточки. Без интернета: всё внутри страницы."""
    from fastapi.responses import Response
    b = await req.json()
    page_html = str(b.get('html') or '')
    if not page_html.strip():
        return JSONResponse({'error': 'нет страницы'}, status_code=400)
    if len(page_html) > 8_000_000:
        return JSONResponse({'error': 'страница слишком большая'}, status_code=400)
    async with SHOT:
        ctx = await (await browser()).new_context()
        try:
            page = await ctx.new_page()
            await page.route('**/*', block_all)
            await page.set_content(page_html, wait_until='load')
            await page.evaluate('() => document.fonts ? document.fonts.ready.then(() => 1) : 1')
            data = await page.pdf(format='A4', print_background=True, prefer_css_page_size=True)
        finally:
            await ctx.close()
    return Response(data, media_type='application/pdf')


def person_photo(url):
    """Фото для карточки «кто это» (23.12): скачать, вырезать портрет вокруг лица, вернуть data:image. Лица нет или их несколько — '' (карточка без фото:
    чужое лицо хуже пустого места)."""
    tmp = os.path.join(MEDIA, '_thumbs', uuid.uuid4().hex)
    os.makedirs(tmp, exist_ok=True)
    try:
        from PIL import Image, ImageOps
        import cv2
        import numpy as np
        src = os.path.join(tmp, 'p')
        fetch(str(url), src, max_mb=25)
        im = ImageOps.exif_transpose(Image.open(src)).convert('RGB')
        im.thumbnail((1400, 1400))
        a = np.ascontiguousarray(np.asarray(im)[:, :, ::-1])
        h, w = a.shape[:2]
        k = min(1.0, 640.0 / max(w, h))
        small = cv2.resize(a, (max(1, int(w * k)), max(1, int(h * k)))) if k < 1 else a
        det = cv2.FaceDetectorYN.create(FACE_MODEL, '', (small.shape[1], small.shape[0]), 0.7, 0.3, 50)
        _, f = det.detect(small)
        f = sorted(([float(v) / k for v in x[:4]] for x in (f if f is not None else [])), key=lambda b: -b[2] * b[3])
        if not f or f[0][3] < 60 or (len(f) > 1 and f[1][2] * f[1][3] > .35 * f[0][2] * f[0][3]):
            return ''
        x, y, fw, fh = f[0]
        ph = min(h, fh * 2.15)                         # портрет: голова и плечи, пропорции места в карточке
        pw = min(w, ph * .84)
        ph = pw / .84
        x0, y0 = min(max(0, x + fw / 2 - pw / 2), w - pw), min(max(0, y - fh * .52), max(0, h - ph))
        out = im.crop((int(x0), int(y0), int(x0 + pw), int(min(h, y0 + ph)))).resize((400, 476), Image.LANCZOS)
        b = io.BytesIO()
        out.save(b, 'JPEG', quality=88)
        return 'data:image/jpeg;base64,' + base64.b64encode(b.getvalue()).decode()
    except Exception as e:  # noqa
        print('фото для карточки не вышло:', str(url)[:120], str(e)[:160], flush=True)
        return ''
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@app.post('/graphic')
async def graphic(req: Request):
    """Карточка-вставка: анимированный ролик (mp4) на весь кадр. Тема и раскладка зависят от номера вставки —
    соседние карточки разные. kind=chapter — прозрачная заставка главы (mov), монтаж кладёт её на размытое видео."""
    b = await req.json()
    ep, kind = str(b.get('episode_id') or ''), str(b.get('kind') or 'card')
    d, brand = b.get('data') or {}, b.get('brand') or {}
    name = clean(b.get('name') or 'gfx')
    try:
        seconds = max(2.0, min(20.0, float(b.get('seconds') or 6)))
    except (TypeError, ValueError):
        seconds = 6.0
    ins_dir = epdir(ep, 'inserts')
    folder = os.path.join(ins_dir, name + '_frames')
    if kind == 'chapter':
        if not str(d.get('label') or d.get('title') or '').strip():
            return JSONResponse({'error': 'нет названия главы'}, status_code=400)
        secs = min(seconds, 3.2)
        out = os.path.join(ins_dir, name + '.mov')
        n = await shoot(gfx.chapter(d, brand, secs), secs, folder, transparent=True, full=True)
        await bg(encode_frames, folder, n, secs, out, True)
        return {'path': out, 'credit': '', 'kind': 'chapter'}
    if kind in gfx.OVERLAY_KINDS:  # надпись поверх ведущего: прозрачный ролик, монтаж кладёт его прямо на запись
        if not str(d.get('label') or d.get('title') or '').strip():
            return JSONResponse({'error': 'нет текста надписи'}, status_code=400)
        secs = min(seconds, 6.0)
        out = os.path.join(ins_dir, name + '.mov')
        d.pop('photo', None)
        if kind == 'lower' and d.get('photo_url'):   # карточка «кто это»: портрет из Викиданных
            d['photo'] = await bg(person_photo, d['photo_url'])
        page_html = gfx.lower(d, brand, secs) if kind == 'lower' else gfx.callout(d, brand, secs)
        n = await shoot(page_html, secs, folder, transparent=True, full=True)
        await bg(encode_frames, folder, n, secs, out, True)
        return dict({'path': out, 'credit': '', 'kind': kind}, **({'photo': bool(d.get('photo'))} if d.get('photo_url') else {}))
    if kind == 'icon' and not str(d.get('label') or '').strip():
        return JSONResponse({'error': 'нет подписи для карточки'}, status_code=400)
    try:
        idx = int(re.sub(r'\D', '', str(b.get('index') or '')) or 0)
    except ValueError:
        idx = 0
    th, variant = gfx.pick(theme_seed(ep), idx)
    if str(b.get('theme') or '') in GFX_THEMES:  # оформление по порядку в ролике считает фабрика вставок
        th = str(b['theme'])
    if str(b.get('variant')) in ('0', '1'):
        variant = int(b['variant'])
    page_html = ''
    if kind == 'map' and d.get('locator'):  # карта-локатор (переключатель у направления); не нашлось место — запасная карточка
        # 04.12: координаты даёт сценарий (lat/lon) — внешний геокодер не нужен; с нашего сервера он не отвечал, и вместо карты
        # выходила карточка со значком. Нет координат — как раньше, геокодер
        geo = geo_from(d) or await bg(geocode, d.get('place'))
        if geo:
            # удар/атака — карта «расстояние»: от места пуска, если сценарий его дал; иначе от Киева, но только для целей вне Украины
            in_ua = geo.get('cc') == 'UA' or 'украин' in str(geo.get('country') or '').lower()
            orig = geo_from(d, 'from_') or (dict(KYIV) if d.get('strike') and not in_ua else None)
            if d.get('strike') and d.get('route', True) and orig and gfx.km_between(orig, geo) >= 60:
                page_html = gfx.locator_route(d, geo, orig, brand, seconds)
            else:
                # 05.12: подробная карта (области, реки, города, масштаб, врезка) — стиль выбрал Алекс: светлый «газетный».
                # MAP_STYLE=old — прежняя карта; новая не нарисовалась — прежняя
                if MAP_STYLE != 'old':
                    try:
                        page_html = gfx.locator_map(d, geo, brand, seconds, style=MAP_STYLE)
                    except Exception as e:
                        print('подробная карта не нарисовалась, ставлю прежнюю:', e, flush=True)
                page_html = page_html or gfx.locator(d, geo, brand, seconds)
    page_html = page_html or gfx.card(kind, d, brand, th, variant)
    out = os.path.join(ins_dir, name + '.mp4')
    try:
        n = await shoot(page_html, seconds + 1, folder)
        await bg(encode_frames, folder, n, seconds + 1, out)
    except Exception as e:  # анимация не собралась — неподвижная карточка, монтаж «оживит» её наездом
        print('анимация карточки не собралась, делаю картинку:', e, flush=True)
        out = await shoot_png(page_html, os.path.join(ins_dir, name + '.png'))
    return {'path': out, 'credit': '', 'kind': kind, 'theme': th}


def do_thumbs(urls):
    """Миниатюры кандидатов стока для арт-директора: 512 px, JPEG, base64. Что не скачалось — пропускаем."""
    tmp = os.path.join(MEDIA, '_thumbs', uuid.uuid4().hex)
    os.makedirs(tmp, exist_ok=True)

    def one(i, u):
        try:
            src, dst = os.path.join(tmp, '%d.src' % i), os.path.join(tmp, '%d.jpg' % i)
            fetch(u, src, max_mb=12)
            sh(['ffmpeg', '-y', '-v', 'error', '-i', src, '-frames:v', '1', '-vf', 'scale=512:-2', '-q:v', '5', dst], timeout=60)
            with open(dst, 'rb') as f:
                return {'i': i, 'b64': base64.b64encode(f.read()).decode()}
        except Exception as e:
            print('миниатюра не скачалась:', u[:120], e, flush=True)
            return None
    try:
        with ThreadPoolExecutor(max_workers=6) as ex:
            res = list(ex.map(lambda a: one(*a), enumerate(urls)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return {'images': [r for r in res if r], 'failed': [i for i, r in enumerate(res) if not r]}


@app.post('/thumbs')
async def thumbs(req: Request):
    b = await req.json()
    urls = [str(u) for u in (b.get('urls') or []) if str(u or '').startswith('http')][:8]
    if not urls:
        return {'images': [], 'failed': []}
    return await bg(do_thumbs, urls)


# ---------- обложка выпуска для YouTube (1280×720 JPEG) ----------
def salient(im):
    """Где на фото самое интересное (доли 0..1): резкие перепады яркости и насыщенный цвет — лица, огонь, люди.
    Нужно, чтобы обложка обрезала фото вокруг главного, а не по центру (огонь внизу кадра не уйдёт под текст)."""
    import numpy as np
    sm = im.copy()
    sm.thumbnail((96, 96))
    a = np.asarray(sm, dtype=np.float32) / 255.0
    g = a.mean(axis=2)
    gy, gx = np.gradient(g)
    sc = np.hypot(gx, gy)
    sc = sc / (sc.max() or 1) * .6 + (a.max(axis=2) - a.min(axis=2)) * .4
    h, w = sc.shape
    yy, xx = np.mgrid[0:h, 0:w]
    sc = sc * (1 - .35 * np.hypot((xx / max(1, w - 1) - .5) * 2, (yy / max(1, h - 1) - .5) * 2) / 1.42)   # чуть ближе к центру
    thr = np.quantile(sc, .92)
    m = sc >= thr
    wsum = float(sc[m].sum()) or 1.0
    return round(float((xx[m] * sc[m]).sum() / wsum / max(1, w - 1)), 3), round(float((yy[m] * sc[m]).sum() / wsum / max(1, h - 1)), 3)


FACE_MODEL = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'models', 'face_yunet.onnx')


def face_point(im):
    """Где лицо (доли 0..1, чуть выше центра — на уровне глаз) самого крупного человека на фото, или None.
    Детектор YuNet (OpenCV, MIT) находит и мелкие лица, и в профиль; людей в новостях обложка режет по лицу."""
    f = face_info(im)
    return (f[0], f[1]) if f else None


def face_info(im):
    """Самое крупное лицо на фото: (x, y — доли кадра на уровне глаз, area — доля площади кадра) или None."""
    try:
        import cv2
        import numpy as np
        a = np.ascontiguousarray(np.asarray(im.convert('RGB'))[:, :, ::-1])
        h, w = a.shape[:2]
        k = min(1.0, 640.0 / max(w, h))
        if k < 1:
            a = cv2.resize(a, (max(1, int(w * k)), max(1, int(h * k))))
            h, w = a.shape[:2]
        det = cv2.FaceDetectorYN.create(FACE_MODEL, '', (w, h), 0.72, 0.3, 50)
        _, f = det.detect(a)
        if f is None or not len(f):
            return None
        x, y, fw, fh = max(f, key=lambda r: r[2] * r[3])[:4]
        if fw * fh < 0.0015 * w * h:   # лицо-крошка в толпе — пусть решает общий «интерес» кадра
            return None
        return round(float((x + fw / 2) / w), 3), round(float((y + fh * .42) / h), 3), round(float(fw * fh / (w * h)), 4)
    except Exception as e:
        print('лица на фото не искались:', e, flush=True)
        return None


def photo_quality(im):
    """Годится ли снимок на обложку (04.12: обложка вышла с картинкой-текстом «Медузы» и флагом — Алекс: «вчерашняя лучше»,
    там пожарные и лицо). Считаем по копии 160 px: flat — доля 6 самых частых цветов (картинка-текст ≈0,95, живое фото ≈0,5),
    smooth — доля соседних точек почти без перепада (флаг, плакат ≈0,8, живое фото 0,4–0,6), sat — насыщенность, hot — доля очень ярких
    точек (флаг ≈0,9: 04.12 флаг Литвы с облаками прошёл по smooth — ловим по яркости),
    face — площадь самого крупного лица. graphic — картинка-текст, флаг, плакат: на обложку только если живых фото нет."""
    import numpy as np
    s = im.copy()
    s.thumbnail((160, 160))
    a = np.asarray(s.convert('RGB')).astype(int) >> 5
    cnt = np.sort(np.bincount((a[..., 0] * 64 + a[..., 1] * 8 + a[..., 2]).ravel(), minlength=512))[::-1]
    flat = float(cnt[:6].sum() / max(1, cnt.sum()))
    g = np.asarray(s.convert('L')).astype(float)
    smooth = float((np.abs(np.diff(g, axis=1)) < 4).mean()) if g.shape[1] > 1 else 1.0
    hsv = np.asarray(s.convert('HSV')).astype(float) / 255
    # hot — доля светлых и очень насыщенных точек: у флага ≈0,9, у живого фото 0,15–0,25; тёмные точки не считаем (ночной пожар — не флаг)
    sat, hot = float(hsv[..., 1].mean()), float(((hsv[..., 1] > 0.55) & (hsv[..., 2] > 0.35)).mean())
    f = face_info(im)
    face = f[2] if f else 0.0
    # крупное лицо (портрет на ровном фоне) — не плакат, даже если фон гладкий
    graphic = face < 0.015 and (flat > 0.8 or smooth > 0.78 or hot > 0.6 or (sat > 0.65 and smooth > 0.65) or (sat < 0.04 and smooth > 0.6))
    score = (1.2 if face >= 0.015 else 0.5 if face > 0.004 else 0.0) + (1 - smooth) + 0.4 * min(1.0, im.width / 1200) - (3 if graphic else 0)
    return {'flat': round(flat, 3), 'smooth': round(smooth, 3), 'sat': round(sat, 3), 'hot': round(hot, 3), 'face': face, 'graphic': graphic,
            'score': round(score, 3)}


def pick_cover(chosen, pool):
    """Два фото на обложку (04.12, «Обложка: лучшие фото»). chosen — что выбрал Claude (он самих фото не видит), pool — все снимки
    выпуска по порядку (сначала из сюжетов строк обложки). Выбор Claude оставляем, если это живое фото; картинку-текст и флаг меняем
    на лучшее из pool (лицо, детали, размер; чем раньше в списке — тем ближе к теме). Нет лица ни на одном — одно меняем на фото с лицом.
    Фото с лицом — справа. Каждый элемент: {'path', 'im', 'q'}."""
    ok = [c for c in chosen if not c['q']['graphic']][:2]
    used = {c['path'] for c in ok}
    n = max(1, len(pool))
    rest = sorted((c for c in pool if c['path'] not in used and not c['q']['graphic']),
                  key=lambda c: -(c['q']['score'] + 0.6 * (1 - c['i'] / n)))
    for c in rest:
        if len(ok) >= 2:
            break
        ok.append(c)
        used.add(c['path'])
    if ok and not any(c['q']['face'] >= 0.015 for c in ok):
        face = next((c for c in rest if c['path'] not in used and c['q']['face'] >= 0.015), None)
        if face:
            if len(ok) >= 2:
                ok[min(range(len(ok)), key=lambda k: ok[k]['q']['score'])] = face
            else:
                ok.append(face)
    if not ok:   # живых фото нет — как раньше, что выбрал Claude
        ok = (chosen or pool)[:2]
    if len(ok) == 2 and ok[0]['q']['face'] > ok[1]['q']['face']:
        ok = [ok[1], ok[0]]
    return ok


def cover_images(paths, ep, pool=None, avoid=None):
    """Фото для обложки → data: URI. Берём только файлы с общего тома выпусков; видео — кадр на 1-й секунде.
    Значки и аватарки (меньше 480 px по ширине) пропускаем. Нет ни одного фото — кадр самого выпуска (out/thumb.jpg).
    pool — все снимки выпуска: тогда фото выбирает pick_cover (картинки-текст и флаги не берём, лицо — справа).
    avoid — «отпечатки» фото прошлых обложек (08.12, ротация): похожие снимки берём, только если других нет."""
    from PIL import Image, ImageOps
    root = os.path.realpath(MEDIA)
    out, tmp = [], []
    cand = [p for p in (paths or []) if isinstance(p, str)][:3]
    thumb = os.path.join(epdir(ep, 'out'), 'thumb.jpg')
    if pool:
        return cover_pick_images(cand, [p for p in pool if isinstance(p, str)][:16], ep, root, avoid)
    for p in cand + ([thumb] if not cand else []):
        rp = os.path.realpath(p)
        if not rp.startswith(root + os.sep) or not os.path.isfile(rp):
            continue
        try:
            if os.path.splitext(rp)[1].lower() in VIDEO_EXT:
                fr = os.path.join(epdir(ep, 'out'), '_cover_%d.jpg' % len(tmp))
                tmp.append(fr)
                sh(['ffmpeg', '-y', '-v', 'error', '-ss', '1', '-i', rp, '-frames:v', '1', '-q:v', '2', fr], timeout=60)
                rp = fr
            im = ImageOps.exif_transpose(Image.open(rp)).convert('RGB')
            if im.width < 480 and rp != os.path.realpath(thumb):
                continue
            im.thumbnail((1600, 1600))
            buf = io.BytesIO()
            im.save(buf, 'JPEG', quality=88)
            sx, sy = face_point(im) or salient(im)
            out.append({'src': 'data:image/jpeg;base64,' + base64.b64encode(buf.getvalue()).decode(), 'w': im.width, 'h': im.height, 'x': sx, 'y': sy,
                        'hash': dhash(im)})
        except Exception as e:
            print('фото для обложки не открылось:', p, e, flush=True)
        if len(out) == 2:
            break
    for f in tmp:
        try:
            os.remove(f)
        except OSError:
            pass
    return out


def _open_cover_photo(p, ep, root, tmp):
    """Снимок с общего тома как картинка PIL (видео — кадр на 1-й секунде), или None."""
    from PIL import Image, ImageOps
    rp = os.path.realpath(p)
    if not rp.startswith(root + os.sep) or not os.path.isfile(rp):
        return None
    try:
        if os.path.splitext(rp)[1].lower() in VIDEO_EXT:
            fr = os.path.join(epdir(ep, 'out'), '_cover_%d.jpg' % len(tmp))
            tmp.append(fr)
            sh(['ffmpeg', '-y', '-v', 'error', '-ss', '1', '-i', rp, '-frames:v', '1', '-q:v', '2', fr], timeout=60)
            rp = fr
        im = ImageOps.exif_transpose(Image.open(rp)).convert('RGB')
        return im if im.width >= 480 else None
    except Exception as e:
        print('фото для обложки не открылось:', p, e, flush=True)
        return None


def cover_pick_images(chosen, pool, ep, root, avoid=None):
    from PIL import ImageFilter
    tmp, seen, items = [], {}, []
    for i, p in enumerate(list(chosen) + [x for x in pool if x not in chosen]):
        im = _open_cover_photo(p, ep, root, tmp)
        if im is None:
            continue
        im.thumbnail((1600, 1600))
        c = {'path': p, 'im': im, 'q': photo_quality(im), 'i': pool.index(p) if p in pool else 0, 'h': dhash(im)}
        if avoid and similar_photo(c['h'], avoid):   # такое фото уже было на недавней обложке — только если других нет
            c['q'] = dict(c['q'], graphic=True, score=round(c['q']['score'] - 3, 3))
        seen[p] = c
        items.append(c)
    for f in tmp:
        try:
            os.remove(f)
        except OSError:
            pass
    picked = pick_cover([seen[p] for p in chosen if p in seen], [c for c in items if c['path'] in pool])
    print('обложка: выбор Claude %s → %s' % ([os.path.basename(p) for p in chosen],
          [(os.path.basename(c['path']), c['q']) for c in picked]), flush=True)
    out = []
    for c in picked:
        im = c['im']
        if im.width < 1000:   # маленькое фото браузер растянет — чуть добавим резкости, чтобы не было мыла
            im = im.filter(ImageFilter.UnsharpMask(radius=1.6, percent=70, threshold=2))
        buf = io.BytesIO()
        im.save(buf, 'JPEG', quality=90)
        f = face_info(im)
        sx, sy = (f[0], f[1]) if f else salient(im)
        out.append({'src': 'data:image/jpeg;base64,' + base64.b64encode(buf.getvalue()).decode(), 'w': im.width, 'h': im.height,
                    'x': sx, 'y': sy, 'path': c['path'], 'hash': c['h'], 'face': f[2] if f else 0})
    return out


# ---------- 08.12, этап 2 плана: обложки по 8 шаблонам (шаблон и цвет выбирает Студия, здесь — картинки и отрисовка) ----------
def dhash(im):
    """«Отпечаток» снимка (64 бита, hex): у похожих снимков отпечатки близки (расстояние ≤ 10 из 64).
    Нужен ротации обложек: не ставить то же фото, что было на одной из прошлых обложек."""
    from PIL import Image
    g = im.convert('L').resize((9, 8), Image.BILINEAR)
    px = list(g.getdata())
    bits = 0
    for y in range(8):
        for x in range(8):
            bits = (bits << 1) | (1 if px[y * 9 + x] > px[y * 9 + x + 1] else 0)
    return '%016x' % bits


def similar_photo(h, avoid, lim=10):
    for a in avoid or []:
        try:
            if bin(int(h, 16) ^ int(a, 16)).count('1') <= lim:
                return True
        except (TypeError, ValueError):
            continue
    return False


def _cover_dict(im, path=None, sharpen=True, h=None, point=None):
    """Картинка PIL → то, что ест gfx: data: URI, размер, точка интереса (лицо или «интересное» место), отпечаток."""
    from PIL import ImageFilter
    if sharpen and im.width < 1000:   # маленькое фото браузер растянет — чуть добавим резкости
        im = im.filter(ImageFilter.UnsharpMask(radius=1.6, percent=70, threshold=2))
    buf = io.BytesIO()
    im.save(buf, 'JPEG', quality=90)
    f = None
    if point is None:
        f = face_info(im)
        point = (f[0], f[1]) if f else salient(im)
    return {'src': 'data:image/jpeg;base64,' + base64.b64encode(buf.getvalue()).decode(), 'w': im.width, 'h': im.height,
            'x': point[0], 'y': point[1], 'path': path, 'hash': h or dhash(im), 'face': f[2] if f else 0}      # face — доля кадра под лицом (29.12, «Событие и лицо в круге»)


RING_FACE = .008   # лицо занимает не меньше этой доли снимка — тогда в круге его видно (29.12)


def cover_slots(slots, ep, avoid=None, face=None, trust=False):
    """Фото по местам шаблона (главное фото, фото к цифре или цитате, три полосы «Трёх сюжетов»): slots — для каждого места
    список снимков по порядку (первым — что выбрал Claude, дальше — снимки того же сюжета). На место идёт первый живой снимок
    (не картинка с текстом, не флаг), не похожий на фото прошлых обложек и на уже взятые; нет такого — первый, что открылся.
    Место без снимков — None (шаблон нарисует там тёмный фон со свечением).
    face — номер места, где нужно лицо (29.12, «Событие и лицо в круге»): туда идёт первый живой снимок с лицом; на остальные
    места — по возможности снимок без крупного лица (фон под строками).
    trust — снимки уже смотрел Claude (29.12, «Фото обложки — из своей новости»): дрон на ровном небе — не «картинка с текстом», берём по порядку."""
    root = os.path.realpath(MEDIA)
    tmp, cache, out, used, hs = [], {}, [], set(), list(avoid or [])

    def item(p):
        if p not in cache:
            im = _open_cover_photo(p, ep, root, tmp)
            if im is not None:
                im.thumbnail((1600, 1600))
                cache[p] = {'path': p, 'im': im, 'q': photo_quality(im), 'h': dhash(im)}
            else:
                cache[p] = None
        return cache[p]
    try:
        for n, lst in enumerate(slots):
            best = first = live = None
            for p in [x for x in (lst or []) if isinstance(x, str)][:12]:
                if p in used:
                    continue
                it = item(p)
                if not it:
                    continue
                first = first or it
                if (it['q']['graphic'] and not trust) or similar_photo(it['h'], hs):
                    continue
                if face is not None and (it['q']['face'] >= RING_FACE) != (n == face):   # в круг — с лицом, фоном — без
                    live = live or it
                    continue
                best = it
                break
            pick = best or live or first
            if pick:
                used.add(pick['path'])
                hs.append(pick['h'])
                out.append(_cover_dict(pick['im'], pick['path'], h=pick['h']))
            else:
                out.append(None)
    finally:
        for f in tmp:
            try:
                os.remove(f)
            except OSError:
                pass
    print('обложка: места %s → %s' % ([len(x or []) for x in slots], [os.path.basename(x['path']) if x else None for x in out]), flush=True)
    return out


def rank_host_frames(src, ep, n=36):
    """«Лицо ведущего»: оценка кадров записи кодом, без ИИ. n кадров по всей записи → детектор YuNet (лицо и 5 точек):
    крупное, анфас (нос между глазами, глаза на одной линии), резкое (дисперсия лапласиана), глаза открыты (контраст в области
    глаз против всего лица), рот между словами (тихо в звуке ±0,1 с — ведущий не на середине слова).
    Ответ: до 8 лучших [{t, score}]."""
    import math
    import cv2
    import numpy as np
    dur = probe(src)['duration']
    if not dur or dur < 20:
        return []
    env, speak = None, 0.0
    aud = os.path.join(epdir(ep), 'audio.mp3')
    try:
        pcm = subprocess.run(['ffmpeg', '-v', 'error', '-i', aud if os.path.isfile(aud) else src, '-vn', '-ac', '1', '-ar', '8000',
                              '-f', 's16le', '-'], capture_output=True, timeout=600).stdout
        a = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
        m = len(a) // 400
        if m:
            env = np.sqrt((a[:m * 400].reshape(m, 400) ** 2).mean(axis=1))   # громкость по 50 мс
            speak = float(np.percentile(env, 75)) or 0.0
    except Exception as e:
        print('обложка «лицо»: звук не прочитался —', e, flush=True)
    tmpd = os.path.join(epdir(ep, 'out'), '_face_frames')
    os.makedirs(tmpd, exist_ok=True)
    rows, det = [], None
    try:
        for i in range(n):
            t = dur * (0.04 + 0.9 * i / max(1, n - 1))
            fp = os.path.join(tmpd, '%02d.jpg' % i)
            try:
                sh(['ffmpeg', '-y', '-v', 'error', '-ss', '%.2f' % t, '-i', src, '-frames:v', '1', '-vf', 'scale=960:-2', '-q:v', '3', fp],
                   timeout=90)
                img = cv2.imread(fp)
            except Exception:
                continue
            if img is None:
                continue
            h, w = img.shape[:2]
            if det is None:
                det = cv2.FaceDetectorYN.create(FACE_MODEL, '', (w, h), 0.7, 0.3, 50)
            else:
                det.setInputSize((w, h))
            _, f = det.detect(img)
            if f is None or not len(f):
                continue
            r = max(f, key=lambda z: z[2] * z[3])
            x, y, fw, fh = (float(v) for v in r[:4])
            if fw * fh < 0.004 * w * h:
                continue
            rex, rey, lex, ley, nx = (float(v) for v in r[4:9])
            eye = max(1.0, math.hypot(lex - rex, ley - rey))
            g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            face = g[max(0, int(y)):min(h, int(y + fh)), max(0, int(x)):min(w, int(x + fw))]
            if face.size < 400:
                continue
            pr = max(3, int(eye * 0.22))

            def patch(cx, cy):
                p_ = g[max(0, int(cy) - pr):int(cy) + pr, max(0, int(cx) - pr):int(cx) + pr]
                return float(p_.std()) if p_.size else 0.0
            loud = 1.0
            if env is not None and speak > 0:
                j = int(t / 0.05)
                seg = env[max(0, j - 2):j + 3]
                loud = float(seg.mean()) / speak if len(seg) else 1.0
            rows.append({'t': round(t, 2), 'area': fw * fh / (w * h), 'det': float(r[14]), 'roll': abs(math.degrees(math.atan2(ley - rey, lex - rex))),
                         'yaw': abs(nx - (rex + lex) / 2) / eye, 'sharp': float(cv2.Laplacian(face, cv2.CV_64F).var()),
                         'eyes': (patch(rex, rey) + patch(lex, ley)) / 2 / (float(face.std()) + 1e-6), 'loud': loud})
    finally:
        shutil.rmtree(tmpd, ignore_errors=True)
    if not rows:
        return []
    for k in ('sharp', 'eyes', 'loud', 'area'):   # место среди кадров этой записи, 0..1 (свет и камера у всех кадров одни)
        vals = sorted(r[k] for r in rows)
        for r in rows:
            r['r_' + k] = vals.index(r[k]) / max(1, len(vals) - 1)
    for r in rows:
        r['score'] = round(r['r_sharp'] + .9 * r['r_eyes'] + .8 * (1 - r['r_loud']) + .3 * r['r_area'] + .4 * r['det']
                           - 2.5 * min(1.0, r['yaw']) - .04 * r['roll'], 3)
    rows.sort(key=lambda r: -r['score'])
    print('обложка «лицо»: %d кадров с лицом из %d, лучшие %s' % (len(rows), n, [(r['t'], r['score']) for r in rows[:3]]), flush=True)
    return [{'t': r['t'], 'score': r['score']} for r in rows[:8]]


def host_frame(ep, shift=0):
    """Кадр ведущего для обложки «Лицо ведущего». Запись — raw.mp4 (лёгкая копия 1080p SDR: у оригинала iPhone цвета HDR).
    Оценка кадров — один раз (out/cover_face.json); выбранный кадр — out/cover_face_N.jpg: после публикации уборка удаляет
    запись, а кадр для «Пересобрать» остаётся. shift — «Другие фото»: следующий из 5 лучших. Нет ни записи, ни кадра — None."""
    from PIL import Image
    out = epdir(ep, 'out')
    rk, src = os.path.join(out, 'cover_face.json'), os.path.join(epdir(ep), 'raw.mp4')
    rank = None
    if os.path.isfile(rk):
        try:
            with open(rk, encoding='utf-8') as f:
                rank = json.load(f)
        except (OSError, ValueError):
            rank = None
    if not rank and os.path.isfile(src):
        rank = rank_host_frames(src, ep)
        with open(rk, 'w', encoding='utf-8') as f:
            json.dump(rank, f)
    if not rank:
        return None
    k = int(shift or 0) % min(5, len(rank))
    jpg = os.path.join(out, 'cover_face_%d.jpg' % k)
    if not os.path.isfile(jpg):
        if os.path.isfile(src):
            sh(['ffmpeg', '-y', '-v', 'error', '-ss', '%.3f' % float(rank[k]['t']), '-i', src, '-frames:v', '1', '-q:v', '2', jpg], timeout=90)
        else:   # запись уже убрана — любой сохранённый кадр
            have = sorted(f for f in os.listdir(out) if re.fullmatch(r'cover_face_\d+\.jpg', f))
            if not have:
                return None
            jpg = os.path.join(out, have[0])
    im = Image.open(jpg).convert('RGB')
    im.thumbnail((1600, 1600))
    return _cover_dict(im, None, sharpen=False)


def map_frame(path, ep):
    """«Карта»: последний кадр карты-вставки этого выпуска (ролик mp4 держит конечный кадр; или картинка png) → картинка."""
    from PIL import Image
    root = os.path.realpath(MEDIA)
    rp = os.path.realpath(str(path or ''))
    if not rp.startswith(root + os.sep) or not os.path.isfile(rp):
        return None
    try:
        if os.path.splitext(rp)[1].lower() in VIDEO_EXT:
            fr = os.path.join(epdir(ep, 'out'), '_cover_map.jpg')
            sh(['ffmpeg', '-y', '-v', 'error', '-sseof', '-0.3', '-i', rp, '-frames:v', '1', '-q:v', '2', fr], timeout=60)
            rp = fr
        im = Image.open(rp).convert('RGB')
    except Exception as e:
        print('обложка «карта»: кадр не достался —', e, flush=True)
        return None
    return _cover_dict(im, path, sharpen=False, point=(.5, .5))


async def shoot_cover(page_html, out):
    """Снимок обложки, когда страница подобрала размер текста (data-ready). JPEG до 2 МБ — так требует YouTube."""
    async with SHOT:
        ctx = await (await browser()).new_context(viewport={'width': gfx.CW, 'height': gfx.CH})
        try:
            page = await ctx.new_page()
            await page.route('**/*', block_all)
            await page.set_content(page_html, wait_until='load')
            await page.wait_for_function("document.body.getAttribute('data-ready') === '1'", timeout=15000)
            for q in (90, 82, 72):
                await page.screenshot(path=out + '.tmp', type='jpeg', quality=q)
                if os.path.getsize(out + '.tmp') < 1900000:
                    break
            os.replace(out + '.tmp', out)
        finally:
            await ctx.close()
    return out


@app.post('/cover')
async def cover(req: Request):
    """Обложка выпуска: photos — пути к фото вставок (до 2 возьмём), lines — 1–2 строки крупного текста, quote — цитата сверху
    (можно пусто), label и date — плашка канала. Готовое — out/cover.jpg; b64=true — вернуть и саму картинку."""
    b = await req.json()
    ep = str(b.get('episode_id') or '')
    if not ep or clean(ep) != ep:
        return JSONResponse({'error': 'bad episode_id'}, status_code=400)
    # 08.12, этап 2: шаблон обложки (template) и цвет (color) выбирает Студия; без template — прежняя обложка «два фото со швом»
    tpl = str(b.get('template') or 'two_photos')
    if tpl not in gfx.COVER_TEMPLATES:
        tpl = 'two_photos'
    avoid = [str(x) for x in (b.get('avoid') or []) if re.fullmatch(r'[0-9a-f]{16}', str(x))][:20]
    if tpl == 'face':
        f = await bg(host_frame, ep, int(b.get('shift') or 0))
        if not f:
            return JSONResponse({'error': 'no_face', 'message': 'нет записи или кадра с лицом ведущего'}, status_code=409)
        imgs = [f]
    elif tpl == 'map':
        f = await bg(map_frame, b.get('map') or '', ep)
        if not f:
            return JSONResponse({'error': 'no_map', 'message': 'нет готовой карты-вставки'}, status_code=409)
        imgs = [f]
    elif tpl in ('main', 'number', 'quote', 'three', 'wide', 'circle', 'half'):
        slots = [x for x in (b.get('slots') or []) if isinstance(x, list)][:3]
        imgs = await bg(cover_slots, slots, ep, avoid, 1 if tpl == 'circle' else None, bool(b.get('seen'))) if slots else []
        if tpl == 'circle' and len([x for x in imgs if x]) > 1:      # 29.12: в круге — лицо; лицо только на первом снимке — меняем местами
            a, b2 = [x for x in imgs if x][:2]
            if a['face'] >= RING_FACE > b2['face'] and not b.get('own'):      # own — у каждой строки свой снимок (fx_cover_story): местами не меняем, пусть будет другой вид
                a, b2 = b2, a
            if b2['face'] < RING_FACE:
                return JSONResponse({'error': 'no_face', 'message': 'нет фото с лицом для круга'}, status_code=409)
            imgs = [a, b2]
        if sum(1 for x in imgs if x) < {'three': 3, 'main': 1, 'wide': 1, 'half': 1, 'circle': 2}.get(tpl, 0):
            return JSONResponse({'error': 'no_photos', 'message': 'не хватает фото для шаблона'}, status_code=409)
        if tpl != 'three':
            imgs = [x for x in imgs if x]
    elif tpl == 'post':
        imgs = []
    elif [x for x in (b.get('slots') or []) if isinstance(x, list) and x]:      # 29.12: «два фото», у каждой строки свои снимки — слева к первой, справа ко второй, без обмена
        imgs = [x for x in await bg(cover_slots, [x for x in b['slots'] if isinstance(x, list)][:2], ep, avoid, None, bool(b.get('seen'))) if x]
        imgs = imgs or await bg(cover_images, b.get('photos') or [], ep, None, avoid)
    else:
        imgs = await bg(cover_images, b.get('photos') or [], ep, b.get('pool') or None, avoid)
    pst = b.get('post') if isinstance(b.get('post'), dict) else {}
    d = {'photos': imgs, 'lines': [str(x)[:60] for x in (b.get('lines') or [])][:3 if tpl == 'three' else 2], 'quote': str(b.get('quote') or '')[:90],
         'label': str(b.get('label') or '')[:30], 'date': str(b.get('date') or '')[:20], 'template': tpl, 'color': str(b.get('color') or '')[:9],
         'number': str(b.get('number') or '')[:18], 'source': str(b.get('source') or '')[:48], 'who': str(b.get('who') or '')[:110],
         'date_short': str(b.get('date_short') or '')[:8], 'kicker': str(b.get('kicker') or '')[:32],
         'post': {'channel': str(pst.get('channel') or '')[:48], 'text': str(pst.get('text') or '')[:1500], 'highlight': str(pst.get('highlight') or '')[:240]},
         'v2': bool(b.get('v2'))}   # 18.12 «Обложка v2»: крупнее, правый нижний угол (длительность ролика) пустой
    pv = clean(b.get('preview'), 24) if b.get('preview') else ''   # превью (MCP, «Варианты»): своя картинка, обложка выпуска не меняется
    out = os.path.join(epdir(ep, 'out'), ('cover_%s.jpg' % pv) if pv else 'cover.jpg')
    await shoot_cover(gfx.cover_page(d, b.get('brand') or {}), out)
    res = {'path': out, 'bytes': os.path.getsize(out), 'photos': len([i for i in imgs if i]), 'template': tpl,
           'used': [i.get('path') for i in imgs if i and i.get('path')], 'hashes': [i.get('hash') for i in imgs if i and i.get('hash')],
           'faces': [round(float(i.get('face') or 0), 4) for i in imgs if i]}      # 29.12: есть ли на обложке лицо — метка для статистики «с лицом / без»
    if b.get('b64'):
        with open(out, 'rb') as f:
            res['b64'] = base64.b64encode(f.read()).decode()
    if b.get('small'):   # уменьшенная копия 640×360 — посмотреть обложку через MCP, не гоняя 2 МБ
        from PIL import Image
        im = Image.open(out).convert('RGB')
        im.thumbnail((640, 360))
        buf = io.BytesIO()
        im.save(buf, 'JPEG', quality=78)
        res['small'] = base64.b64encode(buf.getvalue()).decode()
    return res


def do_fb_version(ep, seconds=1.0):
    """Версия выпуска для Facebook (04.12): обложка первой секундой, дальше ролик как есть. Facebook показывает длинные видео как
    Reels, а превью берёт с первого кадра — у нас это красная или тёмная заставка. Видео ролика не пережимаем: заставка кодируется
    так же, как куски монтажа (VENC, тот же размер, частота и шкала времени), и склеивается без пережатия; звук — тишина + звук ролика.
    Готово — out/final_fb.mp4 (пересобирается, если ролик или обложка новее)."""
    out = epdir(ep, 'out')
    src, cov, dst = os.path.join(out, 'final.mp4'), os.path.join(out, 'cover.jpg'), os.path.join(out, 'final_fb.mp4')
    if not os.path.isfile(src) or not os.path.isfile(cov):
        raise RuntimeError('нет ролика или обложки')
    if os.path.isfile(dst) and os.path.getmtime(dst) > max(os.path.getmtime(src), os.path.getmtime(cov)):
        return dst
    j = json.loads(sh(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height,r_frame_rate,time_base',
                       '-of', 'json', src]))['streams'][0]
    w, h = int(j['width']), int(j['height'])
    fps = j.get('r_frame_rate') or '%d/1' % FPS
    ts = str(j.get('time_base') or '1/15360').split('/')[-1]
    s = '%.3f' % float(seconds or 1.0)
    intro, vonly, aud, lst = (os.path.join(out, x) for x in ('_fb_intro.mp4', '_fb_video.mp4', '_fb_audio.m4a', '_fb_parts.txt'))
    try:
        sh(['ffmpeg', '-y', '-v', 'error', '-loop', '1', '-framerate', fps, '-i', cov, '-t', s, '-vf',
            'scale=%d:%d:force_original_aspect_ratio=decrease,pad=%d:%d:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p' % (w, h, w, h),
            '-r', fps, '-an'] + VENC + ['-video_track_timescale', ts, intro], timeout=120)
        sh(['ffmpeg', '-y', '-v', 'error', '-i', src, '-map', '0:v:0', '-c', 'copy', vonly], timeout=900)
        sh(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-t', s, '-i', 'anullsrc=r=48000:cl=stereo', '-i', src, '-filter_complex',
            '[0:a]aformat=sample_rates=48000:channel_layouts=stereo[s];[1:a:0]aformat=sample_rates=48000:channel_layouts=stereo[m];'
            '[s][m]concat=n=2:v=0:a=1[a]', '-map', '[a]', '-c:a', 'aac', '-b:a', '160k', aud], timeout=900)
        with open(lst, 'w', encoding='utf-8') as f:
            f.write("file '_fb_intro.mp4'\nfile '_fb_video.mp4'\n")
        sh(['ffmpeg', '-y', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', lst, '-i', aud, '-map', '0:v', '-map', '1:a',
            '-c', 'copy', '-movflags', '+faststart', dst + '.tmp.mp4'], timeout=1800)
        d0, d1 = probe(src)['duration'], probe(dst + '.tmp.mp4')['duration']
        if abs(d1 - d0 - float(s)) > 1.0:
            raise RuntimeError('версия для Facebook вышла другой длины: %.1f с вместо %.1f' % (d1, d0 + float(s)))
        os.replace(dst + '.tmp.mp4', dst)
    finally:
        for x in (intro, vonly, aud, lst, dst + '.tmp.mp4'):
            if os.path.exists(x):
                os.remove(x)
    return dst


@app.post('/fb_version')
async def fb_version(req: Request):
    b = await req.json()
    ep = str(b.get('episode_id') or '')
    if not ep or clean(ep) != ep:
        return JSONResponse({'error': 'bad episode_id'}, status_code=400)
    out = await bg(do_fb_version, ep, b.get('seconds') or 1.0)
    return {'path': out, 'bytes': os.path.getsize(out)}


# ---------- вставки: скачивание, медиа из постов, сохранение ----------
EXT = {'image/jpeg': '.jpg', 'image/png': '.png', 'image/webp': '.webp', 'video/mp4': '.mp4', 'video/webm': '.webm', 'video/quicktime': '.mov'}
VIDEO_EXT = ('.mp4', '.webm', '.mov', '.mkv')


def to_clip(src, out, seconds):
    sh(['ffmpeg', '-y', '-v', 'error', '-i', src, '-t', '%.2f' % float(seconds or 12), '-an', '-vf',
        'scale=%d:%d:force_original_aspect_ratio=decrease:force_divisible_by=2' % (W, H), '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '22', '-pix_fmt', 'yuv420p', out], timeout=900)


class NotMedia(Exception):
    """По ссылке не картинка и не видео (например, страница поста)."""


def check_image(path):
    """Картинка должна открываться и быть похожей на фото: значок или логотип сайта вместо фото — ошибка,
    фабрика вставок поставит вместо неё запасную карточку."""
    try:
        pr = probe(path)
    except Exception:
        os.remove(path)
        raise ValueError('файл не открывается как картинка')
    if max(pr['width'], pr['height']) < 480:
        os.remove(path)
        raise ValueError('картинка слишком маленькая (%dx%d) — похоже на значок, а не на фото' % (pr['width'], pr['height']))


def do_download(ep, name, url, max_seconds=None, media_only=False):
    d = epdir(ep, 'inserts')
    tmp = os.path.join(d, clean(name) + '.dl')
    ct = fetch(url, tmp).split(';')[0].strip().lower()
    if media_only and not (ct.startswith('image/') or ct.startswith('video/')):
        os.remove(tmp)
        raise NotMedia(ct)
    ext = EXT.get(ct) or os.path.splitext(urllib.parse.urlparse(url).path)[1].lower() or '.bin'
    if ext in VIDEO_EXT:
        out = os.path.join(d, clean(name) + '.mp4')
        to_clip(tmp, out, max_seconds or 12)
        os.remove(tmp)
    else:
        out = os.path.join(d, clean(name) + ext)
        os.replace(tmp, out)
        check_image(out)
    return out


COMMONS_API = 'https://commons.wikimedia.org/w/api.php'
COMMONS_UA = 'BezSkazokPipeline/1.0 (bezskazokfm@proton.me)'


def _commons_pick(js):
    """Ответ поиска Commons → (адрес, запасной адрес, подпись) первого фото jpg/png — как узел К4 «Выбрать фото»."""
    pages = sorted(((js or {}).get('query') or {}).get('pages', {}).values(), key=lambda p: p.get('index') or 0)
    for p in pages:
        ii = (p.get('imageinfo') or [None])[0]
        if not ii:
            continue
        bare = lambda u: str(u or '').split('?')[0]   # noqa: E731
        url = bare(ii.get('thumburl') or ii.get('url'))
        if not re.search(r'\.(jpe?g|png)$', url, re.I):
            continue
        orig = bare(ii.get('url'))
        alt = orig if orig != url and re.search(r'\.(jpe?g|png)$', orig, re.I) else ''
        meta = ii.get('extmetadata') or {}
        strip = lambda k: re.sub(r'<[^>]+>', '', str((meta.get(k) or {}).get('value') or '')).strip()   # noqa: E731
        page = ii.get('descriptionurl') or 'https://commons.wikimedia.org/wiki/' + urllib.parse.quote(str(p.get('title') or '').replace(' ', '_'))
        lic, lic_url = strip('LicenseShortName') or 'свободная лицензия', strip('LicenseUrl')
        author = strip('Artist')[:80] or 'автор не указан'
        return url, alt, 'Фото: %s / Wikimedia Commons, %s%s — %s' % (author, lic, (' (%s)' % lic_url) if lic_url else '', page)
    return None


def commons_search(q, tries=4):
    """14.12 (задача 47): поиск фото на Wikimedia Commons с повторами. 14.12 оба архивных фото (NASAMS, Кириенко) пропали: Commons
    ответил «cirrussearch-too-busy-error» (поиск занят) кодом 200 — повтор n8n на это не срабатывает, К4 видел «ничего не нашлось».
    Здесь: до 4 попыток с паузой 3/8/15 с; со второй — без «filetype:bitmap» (лёгкий запрос), фото отбираются по расширению.
    Вернёт (адрес, запасной, подпись) или бросит ошибку с причиной."""
    q = re.sub(r'\s+', ' ', str(q or '')).strip()[:200]
    if not q:
        raise ValueError('нет запроса для Wikimedia')
    last = 'ничего не нашлось'
    for k in range(tries):
        params = {'action': 'query', 'format': 'json', 'generator': 'search', 'gsrnamespace': '6', 'gsrlimit': '8',
                  'gsrsearch': q + (' filetype:bitmap' if k == 0 else ''), 'prop': 'imageinfo', 'iiprop': 'url|extmetadata', 'iiurlwidth': '1920'}
        try:
            r = requests.get(COMMONS_API, params=params, headers={'User-Agent': COMMONS_UA}, timeout=30)
            js = r.json() if r.status_code == 200 else {'error': {'code': 'http %d' % r.status_code}}
        except Exception as e:  # noqa
            js = {'error': {'code': str(e)[:120]}}
        if js.get('error'):
            last = 'Wikimedia: %s' % ((js['error'] or {}).get('code') or 'ошибка')
        else:
            got = _commons_pick(js)
            if got:
                return got
            last = 'на Wikimedia ничего не нашлось'
            if k >= 1:   # и с фильтром, и без — пусто: дальше ждать нечего
                break
        if k < tries - 1:
            time.sleep((3, 8, 15)[min(k, 2)])
    raise RuntimeError(last)


@app.post('/download')
async def download(req: Request):
    b = await req.json()
    urls = [u for u in (b.get('url'), b.get('alt_url')) if u]   # alt_url — запасной адрес того же файла
    if not urls and b.get('wm_query'):   # 14.12: К4 не нашёл фото (Commons был занят) — ищем сами, с повторами
        url_, alt_, credit_ = await bg(commons_search, b.get('wm_query'))
        urls, b['credit'] = [u for u in (url_, alt_) if u], credit_
        print('Wikimedia со второго захода: %s → %s' % (str(b.get('wm_query'))[:60], url_[:100]), flush=True)
    if not urls:
        raise ValueError('нет адреса')
    for k, u in enumerate(urls):
        try:
            out = await bg(do_download, b.get('episode_id'), b.get('name'), safe_url(u), b.get('max_seconds'))
            return {'path': out, 'credit': b.get('credit') or ''}
        except Exception as e:
            if k == len(urls) - 1:
                raise
            print('не скачалось, пробую запасной адрес:', u[:120], e, flush=True)


def do_media(ep, name, url, max_seconds):
    if re.search(r'\.(jpe?g|png|webp|mp4|webm|mov)(\?|$)', url, re.I):
        return do_download(ep, name, url, max_seconds)
    try:  # прямая ссылка на картинку без расширения (главное фото статьи, og:image) — качаем как файл
        return do_download(ep, name, url, max_seconds, media_only=True)
    except (NotMedia, requests.RequestException):
        pass
    d = epdir(ep, 'inserts')
    base = clean(name) + '_src'
    sh(['yt-dlp', '--no-playlist', '--max-filesize', '300M', '-f', 'bv*[height<=1080]+ba/b[height<=1080]/b',
        '--download-sections', '*0-%d' % int(max_seconds or 12), '-o', os.path.join(d, base + '.%(ext)s'), url], timeout=600)
    files = sorted(f for f in os.listdir(d) if f.startswith(base))
    if not files:
        raise RuntimeError('не удалось скачать медиа из поста')
    out = os.path.join(d, clean(name) + '.mp4')
    to_clip(os.path.join(d, files[0]), out, max_seconds or 12)
    for f in files:
        os.remove(os.path.join(d, f))
    return out


# 14.12 (задача 47): было «TG_POST» — то же имя, что у шаблона скрина поста выше (с группами канал/номер). Второе определение
# затирало первое, и /screenshot падал на tgm.group(1) («no such group»): чистый скрин поста и карточка поста не делались
# ни разу — шла страница t.me целиком (пост мелко посередине) или таймаут. Своё имя у каждого шаблона.
TG_POST_URL = re.compile(r'^https://t\.me/(?:s/)?[A-Za-z0-9_]{4,}/\d+/?$')


def do_post_video(ep, name, url, max_seconds):
    """Видео из поста Telegram (04.12, «Больше живых кадров»). Лента даёт ссылку на превью-картинку поста, и раньше монтаж всегда
    брал её — видео не вставлялось ни разу. Теперь сначала yt-dlp по ссылке на сам пост; в посте только фото или не скачалось — исключение,
    дальше фото, как раньше."""
    d = epdir(ep, 'inserts')
    base = clean(name) + '_vid'
    try:
        sh(['yt-dlp', '--no-playlist', '--max-filesize', '200M', '--socket-timeout', '20', '-f', 'bv*[height<=1080]+ba/b[height<=1080]/b',
            '--download-sections', '*0-%d' % int(max_seconds or 12), '-o', os.path.join(d, base + '.%(ext)s'), url], timeout=75)
        files = sorted(f for f in os.listdir(d) if f.startswith(base) and not f.endswith('.part'))
        if not files:
            raise RuntimeError('в посте нет видео')
        out = os.path.join(d, clean(name) + '.mp4')
        to_clip(os.path.join(d, files[0]), out, max_seconds or 12)
        return out
    finally:
        for f in os.listdir(d):
            if f.startswith(base):
                os.remove(os.path.join(d, f))


@app.post('/media')
async def media(req: Request):
    b = await req.json()
    url = safe_url(b.get('url'))
    post = re.sub(r'^https://t\.me/s/', 'https://t.me/', str(b.get('post_url') or '').strip())   # yt-dlp понимает t.me/канал/номер
    # видео из поста — только если просили (переключатель «Больше живых кадров»). Лента иногда даёт само видео (…mp4?token=…),
    # но ссылка с токеном к монтажу может протухнуть — тогда видео берём со страницы поста; не вышло — фото из ленты, как раньше
    if b.get('try_video') and TG_POST_URL.match(post):
        if re.search(r'\.(mp4|webm|mov)(\?|$)', url, re.I):
            try:
                return {'path': await bg(do_media, b.get('episode_id'), b.get('name'), url, b.get('max_seconds')),
                        'credit': 'Видео: ' + post.split('/')[-2], 'video': True}
            except Exception as ex:
                print('видео из ленты не скачалось (%s): %s — пробую пост' % (url[:80], str(ex)[:200]), flush=True)
        try:
            out = await bg(do_post_video, b.get('episode_id'), b.get('name'), safe_url(post), b.get('max_seconds'))
            return {'path': out, 'credit': 'Видео: ' + post.split('/')[-2], 'video': True}
        except Exception as ex:  # запасной ход — фото из ленты
            print('видео из поста не взял (%s): %s — беру фото' % (post, str(ex)[:300]), flush=True)
    out = await bg(do_media, b.get('episode_id'), b.get('name'), url, b.get('max_seconds'))
    return {'path': out, 'credit': 'Видео/фото: ' + domain(url)}


@app.post('/save')
async def save(req: Request):
    b = await req.json()
    if not b.get('b64'):
        raise ValueError('пустая картинка')
    out = os.path.join(epdir(b.get('episode_id'), 'inserts'), clean(b.get('name') or 'img') + '.' + clean(b.get('ext') or 'png', 5))
    with open(out, 'wb') as f:
        f.write(base64.b64decode(b['b64']))
    return {'path': out, 'credit': b.get('credit') or ''}


# ---------- Google Диск ----------
def gtoken():
    if not os.path.exists(SA_FILE):
        raise RuntimeError('нет ключа Google: положи JSON сервисного аккаунта в /opt/n8n/konveyer-secrets/sa.json')
    from google.oauth2 import service_account
    from google.auth.transport.requests import Request as GReq
    c = service_account.Credentials.from_service_account_file(SA_FILE, scopes=['https://www.googleapis.com/auth/drive.readonly'])
    c.refresh(GReq())
    return c.token


def _drive_children(folder, token, fields='files(id,name,size,mimeType,createdTime)'):
    r = requests.get('https://www.googleapis.com/drive/v3/files', headers={'Authorization': 'Bearer ' + token}, timeout=60,
                     params={'q': "'%s' in parents and trashed = false" % clean(folder, 120), 'fields': fields,
                             'pageSize': 200, 'orderBy': 'createdTime', 'supportsAllDrives': 'true', 'includeItemsFromAllDrives': 'true'})
    r.raise_for_status()
    return r.json().get('files', [])


MC_WAIT_S = float(os.environ.get('MULTICAM_WAIT_S', '1800'))   # подпапка с одной записью ждёт телефон 30 минут, потом — без него
MC_SETTLE_S = 90.0                                             # новый файл в подпапке — ждём полторы минуты (вдруг докидывается ещё)


def _iso_ts(x):
    try:
        return datetime.datetime.fromisoformat(str(x).replace('Z', '+00:00')).timestamp()
    except Exception:
        return 0.0


def folder_ready(vids, now=None):
    """06.12 NODA: подпапка выпуска готова к сборке? Два и больше видео (ноутбук + телефон) — да, если полторы минуты
    ничего не добавлялось; одно видео — ждём телефон MC_WAIT_S, потом собираем без него. Вернёт (готова, почему)."""
    now = time.time() if now is None else now
    if not vids:
        return False, 'пусто'
    last = max(_iso_ts(v.get('createdTime')) for v in vids)
    if len(vids) >= 2:
        return (now - last >= MC_SETTLE_S), ('%d записи' % len(vids))
    return (now - last >= MC_WAIT_S), 'одна запись — жду телефон %d мин' % int(MC_WAIT_S // 60)


# 22.12 (задача 72, Л1) репетиция коротких: вертикальная «запись» лежит на сервере, но КН3 видит её в папке коротких как обычный файл с Диска
# (id «rehearse_…») — весь путь настоящий, кроме самого скачивания. Забрал запись — файла в списке больше нет.
def _rehearse_files(folder):
    d, out = os.path.join(MEDIA, '_rehearse'), []
    for n in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        m = _read_json(os.path.join(d, n)) if n.endswith('.json') else {}
        p = os.path.join(d, clean(m.get('id')) + '.mov')
        if m.get('folder_id') and str(m['folder_id']) == str(folder) and os.path.isfile(p):
            out.append({'id': 'rehearse_' + clean(m['id']), 'name': str(m.get('name') or 'РЕПЕТИЦИЯ.mov'), 'mimeType': 'video/quicktime',
                        'size': str(os.path.getsize(p)), 'createdTime': str(m.get('created') or '')})
    return out


# 24.12 (задача 83) перепутал папку: длинную положил в папку коротких (или наоборот). Раньше процесс той папки забирал чужой файл — час сервера
# и ролик не того формата, а переложенный потом файл уже не брал никто (k_files помнит его номер). Теперь новый файл сначала смотрим (ffprobe
# прямо с Диска, 1–3 с) и показываем тому процессу, чей он: стоя и до 15 минут — короткие, лёжа и от 10 минут — длинные. Всё, что между, — как
# лежит. Какая папка чья, говорит Студия (/drive/pair, переключатель fx_v_route у коротких). Не вышло посмотреть — тоже как лежит.
PAIR_FILE = os.path.join(STATE, 'folder_pair.json')
KINDS_FILE = os.path.join(STATE, 'file_kinds.json')
KIND_SHORT_MAX_S, KIND_LONG_MIN_S = 15 * 60, 10 * 60
KIND_FRESH_S = 2 * 86400       # старше двух суток не смотрим: они давно разобраны
KIND_LOOKS, KIND_WAIT_S = 6, 35.0   # столько файлов и секунд за один вопрос n8n (ответ он ждёт минуту)
KIND_LOCK = threading.Lock()


def file_kind(w, h, dur):
    if not (w and h and dur):
        return ''
    if h > w:
        return 'short' if dur <= KIND_SHORT_MAX_S else ''
    return 'long' if w > h and dur >= KIND_LONG_MIN_S else ''


def _drive_look(fid, token, timeout=15.0):
    """Ширина, высота (с учётом поворота) и длина видео на Диске — без скачивания."""
    url = 'https://www.googleapis.com/drive/v3/files/%s?alt=media&supportsAllDrives=true' % clean(fid, 120)
    r = subprocess.run(['ffprobe', '-v', 'error', '-headers', 'Authorization: Bearer %s\r\n' % token, '-select_streams', 'v:0', '-show_entries',
                        'format=duration:stream=width,height:stream_tags=rotate:stream_side_data=rotation', '-of', 'json', url],
                       capture_output=True, text=True, timeout=max(1.0, timeout))
    js = json.loads(r.stdout or '{}')
    st = (js.get('streams') or [{}])[0]
    w, h = int(st.get('width') or 0), int(st.get('height') or 0)
    turns = [x.get('rotation') for x in st.get('side_data_list') or []] + [(st.get('tags') or {}).get('rotate')]
    if any(abs(int(float(x))) % 180 == 90 for x in turns if x not in (None, '')):
        w, h = h, w
    return w, h, float((js.get('format') or {}).get('duration') or 0)


def _kind_of(f, token, left):
    """Чей это файл: long, short или '' (решает папка). left — сколько ещё файлов и до какого времени можно смотреть: [n, срок]."""
    if not str(f.get('mimeType') or '').startswith('video/') or time.time() - _iso_ts(f.get('createdTime')) > KIND_FRESH_S:
        return ''
    k = _read_json(KINDS_FILE).get(f['id'])
    if k is None and left[0] > 0 and time.time() < left[1]:
        left[0] -= 1
        try:
            w, h, dur = _drive_look(f['id'], token, min(15.0, left[1] - time.time()))
        except Exception as e:  # noqa — не посмотрели: решает папка
            print('перепутанная папка: %s не открылся — %s' % (f.get('name'), str(e).replace(token, '***')[:160]), flush=True)
            return ''
        if not (w and h and dur):            # Диск ответил пусто — не запоминаем: в следующий раз посмотрим снова
            return ''
        k = {'kind': file_kind(w, h, dur), 'w': w, 'h': h, 's': round(dur, 1), 'at': int(time.time())}
        with KIND_LOCK:                      # К5 и КН3 спрашивают одновременно
            known = dict(_read_json(KINDS_FILE), **{f['id']: k})
            known = dict(sorted(known.items(), key=lambda x: x[1].get('at') or 0)[-200:])
            with open(KINDS_FILE + '.tmp', 'w', encoding='utf-8') as fh:
                json.dump(known, fh)
            os.replace(KINDS_FILE + '.tmp', KINDS_FILE)
    return (k or {}).get('kind') or ''


def by_kind(folder, files, token):
    """Файлы папки без чужих + свои, лежащие в соседней папке. Пары нет или что-то сломалось — список папки как есть."""
    try:
        pair = _read_json(PAIR_FILE)
        folder = str(folder or '')
        if not pair.get('on') or not pair.get('long') or not pair.get('short') or pair['long'] == pair['short'] or folder not in (pair['long'], pair['short']):
            return files
        mine, other = ('long', pair['short']) if folder == pair['long'] else ('short', pair['long'])
        left = [KIND_LOOKS, time.time() + KIND_WAIT_S]
        out = [f for f in files if _kind_of(f, token, left) in ('', mine)]
    except Exception as e:  # noqa — разбор папок не должен держать монтаж
        print('перепутанная папка: не разобрался — %s' % str(e)[:200], flush=True)
        return files
    try:
        for f in _drive_children(other, token):
            if _kind_of(f, token, left) == mine:
                out.append(dict(f, name='%s (лежала в папке %s)' % (f.get('name') or 'запись', 'коротких' if mine == 'long' else 'длинных')))
    except Exception as e:  # noqa — соседняя папка не открылась: через две минуты спросят снова
        print('перепутанная папка: соседняя не открылась — %s' % str(e).replace(token, '***')[:200], flush=True)
    return out


@app.post('/drive/pair')
async def drive_pair(req: Request):
    b = await req.json()
    pair = {'on': bool(b.get('on')), 'long': clean(b['long'], 120) if b.get('long') else '', 'short': clean(b['short'], 120) if b.get('short') else ''}
    if _read_json(PAIR_FILE) != pair:
        with open(PAIR_FILE + '.tmp', 'w', encoding='utf-8') as f:
            json.dump(pair, f)
        os.replace(PAIR_FILE + '.tmp', PAIR_FILE)
    return dict(pair, ok=True)


MC_SEEN = {}   # 06.12: подпапки выпусков, которые видел К5 (для «Хода выпуска»: «вижу 2 записи, начну через минуту»)


def do_drive_list(folder, subfolders=False):
    token = gtoken()
    files = by_kind(folder, _drive_children(folder, token), token)
    if not subfolders:
        return {'files': files + _rehearse_files(folder)}
    # 06.12 NODA: подпапка = выпуск из нескольких записей (ноутбук + телефон). Готовая подпапка отдаётся К5 одним «видео»
    # с id «folder:<id подпапки>» — дальше К5 работает как с обычной записью. Папки на «_» (например «_тест») не берём.
    out, waiting = [f for f in files if f.get('mimeType') != 'application/vnd.google-apps.folder'], []
    for f in files:
        if f.get('mimeType') != 'application/vnd.google-apps.folder' or str(f.get('name') or '').startswith('_'):
            continue
        try:
            vids = [v for v in _drive_children(f['id'], token) if str(v.get('mimeType') or '').startswith('video/') and int(v.get('size') or 0) >= 1 << 20]
        except Exception as e:  # noqa
            print('подпапку %s не прочитал: %s' % (f.get('name'), e), flush=True)
            continue
        ok, why = folder_ready(vids)
        now_ = time.time()
        if vids:
            last = max(_iso_ts(v.get('createdTime')) for v in vids)
            wait_s = (MC_SETTLE_S if len(vids) >= 2 else MC_WAIT_S) - (now_ - last)
            MC_SEEN[f['id']] = {'name': f.get('name') or '', 'files': len(vids), 'ready': bool(ok), 'seen': now_, 'parent': clean(folder, 120),
                                'start_in_s': int(max(0, wait_s)), 'why': why}
        if ok:
            out.append({'id': 'folder:' + f['id'], 'name': f.get('name') or 'выпуск', 'mimeType': 'video/multicam',
                        'size': str(sum(int(v.get('size') or 0) for v in vids)),
                        'createdTime': max((v.get('createdTime') or '') for v in vids), 'files': len(vids)})
        elif vids:
            waiting.append({'name': f.get('name'), 'files': len(vids), 'why': why})
    return {'files': out, 'waiting': waiting}


@app.post('/drive/list')
async def drive_list(req: Request):
    b = await req.json()
    return await bg(do_drive_list, b.get('folder_id'), bool(b.get('subfolders')))


def sa_email():
    try:
        with open(SA_FILE) as f:
            return str(json.load(f).get('client_email') or '')
    except Exception:
        return ''


def do_drive_check(folder):
    """Для Студии: видит ли монтаж папку направления, сколько в ней видео и подпапок.

    Список детей папки без доступа приходит пустым и без ошибки, поэтому сначала спрашиваем саму папку: 404 — доступа нет.
    Отдаём и адрес сервисного аккаунта (это не секрет): с ним папкой надо поделиться, если доступа нет."""
    acct = sa_email()
    if not str(folder or '').strip():
        return {'ok': False, 'reason': 'no_folder', 'account': acct}
    folder = clean(folder, 120)
    h = {'Authorization': 'Bearer ' + gtoken()}
    r = requests.get('https://www.googleapis.com/drive/v3/files/' + folder, headers=h, timeout=60,
                     params={'fields': 'id,name,mimeType,trashed', 'supportsAllDrives': 'true'})
    if r.status_code in (403, 404):
        return {'ok': False, 'reason': 'no_access', 'account': acct}
    r.raise_for_status()
    meta = r.json()
    if meta.get('mimeType') != 'application/vnd.google-apps.folder' or meta.get('trashed'):
        return {'ok': False, 'reason': 'not_folder', 'account': acct, 'name': meta.get('name') or ''}
    r = requests.get('https://www.googleapis.com/drive/v3/files', headers=h, timeout=60,
                     params={'q': "'%s' in parents and trashed = false" % folder, 'fields': 'files(id,name,size,mimeType,createdTime)',
                             'pageSize': 200, 'orderBy': 'createdTime', 'supportsAllDrives': 'true', 'includeItemsFromAllDrives': 'true'})
    r.raise_for_status()
    files = r.json().get('files', [])
    videos = [{'id': x['id'], 'name': x.get('name') or '', 'size': int(x.get('size') or 0), 'created': x.get('createdTime') or ''}
              for x in files if str(x.get('mimeType') or '').startswith('video/')]
    subs = [x for x in files if x.get('mimeType') == 'application/vnd.google-apps.folder']
    return {'ok': True, 'name': meta.get('name') or '', 'account': acct, 'videos': videos, 'folders': [x.get('name') or '' for x in subs][:20],
            'folder_ids': [x['id'] for x in subs][:50], 'folders_n': len(subs)}


@app.post('/drive/check')
async def drive_check(req: Request):
    b = await req.json()
    return await bg(do_drive_check, b.get('folder_id'))


DL_TRIES = 6                  # столько обрывов подряд без единого нового байта терпим (потом — повтор всего шага, steps.PAUSES)
DL_PAUSE = (3, 5, 10, 20, 30)  # пауза перед продолжением, с


def drive_download(url, token, dest, jid=None):
    """jid — задача, в ход которой писать полоску «Скачивание с Диска» (байты, скорость, сколько осталось).
    22.12: связь оборвалась — продолжаем с того же места (Range), а не с нуля; то же после перезапуска сервера: обрывок .part того же
    файла докачиваем. Диск не умеет отдавать с середины или размер другой — начинаем сначала."""
    part, mark = dest + '.part', dest + '.part.id'
    try:
        with open(mark, encoding='utf-8') as f:
            same = f.read() == url
    except OSError:
        same = False
    done = os.path.getsize(part) if (same and os.path.isfile(part)) else 0
    with open(mark, 'w', encoding='utf-8') as f:
        f.write(url)
    t0, last, total, fails, base = time.time(), 0.0, 0, 0, done
    if done:
        print('докачиваю запись с %.2f ГБ' % (done / 1073741824.0), flush=True)
    while True:
        got = 0
        try:
            head = {'Authorization': 'Bearer ' + token}
            if done:
                head['Range'] = 'bytes=%d-' % done
            with requests.get(url, headers=head, stream=True, timeout=(20, 120)) as r:
                if done and r.status_code != 206:   # с середины не отдаёт (200) или обрывок не от этого файла (416)
                    if r.status_code not in (200, 416):
                        r.raise_for_status()
                    done = base = 0
                    if r.status_code == 416:
                        os.remove(part)
                        continue
                r.raise_for_status()
                size = int(r.headers.get('Content-Length') or 0)
                size = done + size if size else 0
                if total and size and size != total:
                    os.remove(part)   # обрывок другого файла: докачивать нельзя
                    raise RuntimeError('файл на Диске поменялся во время скачивания')
                total = size or total
                with open(part, 'ab' if done else 'wb') as f:
                    for ch in r.iter_content(4 << 20):
                        f.write(ch)
                        done += len(ch)
                        got += len(ch)
                        now = time.time()
                        if jid and now - last >= 1.0:
                            last = now
                            rate = (done - base) / max(0.5, now - t0)
                            prog(jid, bar={'k': 'dl', 'label': 'Скачивание с Диска', 'pct': round(done * 100.0 / total, 1) if total else None,
                                           'done_b': done, 'total_b': total or None, 'rate_bps': int(rate),
                                           'eta': int((total - done) / rate) if (total and rate > 0) else None})
            if total and done < total:
                raise requests.exceptions.ConnectionError('Диск закрыл связь раньше времени')
            break
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout, requests.exceptions.ChunkedEncodingError, requests.exceptions.HTTPError) as e:
            code = getattr(getattr(e, 'response', None), 'status_code', None)
            fails = 0 if got else fails + 1
            if (code and code < 500 and code not in (401, 408, 429)) or fails >= DL_TRIES:
                raise
            done = os.path.getsize(part) if os.path.isfile(part) else 0
            wait = DL_PAUSE[min(fails, len(DL_PAUSE) - 1)]
            print('скачивание оборвалось на %.2f ГБ (%s) — продолжу через %d с' % (done / 1073741824.0, str(e)[:200], wait), flush=True)
            warn('Связь с Диском оборвалась — продолжаю с того же места', jid)
            time.sleep(wait)
            try:   # ключ живёт час: за долгое скачивание мог кончиться
                token = gtoken()
            except Exception:  # noqa
                pass
    if jid:
        prog(jid, bar={'k': 'dl', 'label': 'Скачивание с Диска', 'pct': 100.0, 'done_b': done, 'total_b': done, 'eta': 0,
                       'took': int(time.time() - t0)})
    os.replace(part, dest)
    try:
        os.remove(mark)
    except OSError:
        pass


def drive_fetch_stream(ep, url, token):
    """Тяжёлая запись: файл качается на диск (оригинал для шортсов, байт в байт) и ОДНОВРЕМЕННО ffmpeg читает ту же
    ссылку и делает лёгкую копию — не ждём конца скачивания. Оглавление MOV у iPhone в конце файла: ffmpeg дочитывает
    его отдельным запросом (Диск отдаёт файл кусками). Вернёт None — запись лёгкая или не вышло, тогда как раньше."""
    d = epdir(ep)
    raw, orig = os.path.join(d, 'raw.mp4'), os.path.join(d, 'orig.mp4')
    hdr = ['-headers', 'Authorization: Bearer %s\r\n' % token]
    p = probe(url, hdr)
    if not p['video'] or not p['audio'] or not heavy_video(p):
        return None
    for f in (raw, orig, raw + '.light.mp4'):  # прошлая попытка этого выпуска
        if os.path.exists(f):
            os.remove(f)
    got = {}
    jid = cur_job()
    prog(jid, label='Скачиваю запись с Диска и сразу делаю лёгкую копию 1080p', expect=['dl', 'light'], rule='min',
         media_s=round(p['duration'], 1), src='%dx%d' % (p['width'], p['height']))

    def dl():
        try:
            drive_download(url, token, orig, jid=jid)
        except Exception as e:
            got['err'] = e
    th = threading.Thread(target=dl, daemon=True)
    th.start()
    tmp, t0, light_err = raw + '.light.mp4', time.time(), None
    net = ['-reconnect', '1', '-reconnect_streamed', '1', '-reconnect_on_network_error', '1', '-reconnect_delay_max', '30',
           '-rw_timeout', '120000000']
    try:
        sh(light_cmd(net + hdr + ['-i', url], p, tmp), timeout=6 * 3600, track=(p['duration'], light_bar(jid, p['duration'])))
        lp = probe(tmp)
        if not lp['video'] or abs(lp['duration'] - p['duration']) > 2.0:
            raise RuntimeError('лёгкая копия вышла другой длины: %.1f с вместо %.1f' % (lp['duration'], p['duration']))
        prog(jid, bar={'k': 'light', 'label': 'Лёгкая копия 1080p', 'pct': 100.0, 'eta': 0, 'took': int(time.time() - t0)})
    except Exception as e:
        light_err = e
        warn('Лёгкая копия по ссылке не вышла — сделаю её из скачанного файла (это дольше)', jid)
        prog(jid, label='Скачиваю запись с Диска (копия — после скачивания)')
    th.join()
    if got.get('err'):
        raise got['err']
    po = probe(orig)
    if not po['video'] or not po['audio']:
        raise RuntimeError('в файле нет видео или звука')
    if light_err is None:
        os.replace(tmp, raw)
        secs = int(time.time() - t0)
        print('лёгкая копия во время скачивания готова за %d с: %dx%d %s → 1080p SDR' % (secs, p['width'], p['height'], p['transfer'] or p['pix_fmt']), flush=True)
        light = {'light': True, 'seconds': secs, 'stream': True, 'preset': LIGHT_PRESET,
                 'from': '%dx%d %s' % (p['width'], p['height'], p['transfer'] or p['pix_fmt'])}
    else:  # скачалось, а копия по ссылке не вышла — пережимаем скачанный файл, как раньше
        print('лёгкая копия во время скачивания не вышла, пережимаю скачанный файл:', light_err, flush=True)
        try:
            os.remove(tmp)
        except OSError:
            pass
        os.replace(orig, raw)
        light = dict(make_light(ep), stream_error=str(light_err)[:300])
        if not light.get('light'):
            return {'path': raw, 'probe': po, 'light': light}
    return {'path': raw, 'probe': dict(probe(raw), original=po), 'light': light}


def reuse_fetched(ep, file_id, token):
    """05.12: та же запись уже скачана другим выпуском (кнопка «Пересобрать» даёт новый номер) — берём готовые
    оригинал и лёгкую копию (жёсткие ссылки, место не тратится) вместо скачивания и пережатия (~20 мин).
    Узнаём по размеру файла на Диске: оригинал (orig.mp4) — байт в байт. Не нашлось или ошибка — None, качаем как раньше."""
    try:
        r = requests.get('https://www.googleapis.com/drive/v3/files/%s?fields=size&supportsAllDrives=true' % clean(file_id, 120),
                         headers={'Authorization': 'Bearer ' + token}, timeout=30)
        r.raise_for_status()
        size = int(r.json().get('size') or 0)
        if size < 10 << 20:
            return None
        me = clean(ep)
        best = None
        for name in os.listdir(MEDIA):
            src = os.path.join(MEDIA, name)
            if name == me or name.startswith('_') or not os.path.isdir(src):
                continue
            o, rw = os.path.join(src, 'orig.mp4'), os.path.join(src, 'raw.mp4')
            if os.path.isfile(o) and os.path.isfile(rw) and os.path.getsize(o) == size:
                if best is None or os.path.getmtime(rw) > os.path.getmtime(os.path.join(best, 'raw.mp4')):
                    best = src
        if not best:
            return None
        d = epdir(ep)
        for n in ('orig.mp4', 'raw.mp4'):
            dst = os.path.join(d, n)
            if os.path.exists(dst):
                os.remove(dst)
            try:
                os.link(os.path.join(best, n), dst)
            except OSError:
                shutil.copyfile(os.path.join(best, n), dst)
        raw = os.path.join(d, 'raw.mp4')
        p = probe(raw)
        if not p['video'] or not p['audio']:
            raise RuntimeError('в готовой копии нет видео или звука')
        print('запись уже на сервере (%s) — беру готовую, без скачивания' % os.path.basename(best), flush=True)
        return {'path': raw, 'probe': dict(p, original=probe(os.path.join(d, 'orig.mp4'))),
                'light': {'light': True, 'reused': os.path.basename(best), 'seconds': 0}}
    except Exception as e:
        print('готовую запись взять не вышло, качаю:', e, flush=True)
        for n in ('orig.mp4', 'raw.mp4'):
            try:
                os.remove(os.path.join(epdir(ep), n))
            except OSError:
                pass
        return None


def do_drive_fetch(ep, file_id):
    if str(file_id or '').startswith('folder:'):
        return do_drive_fetch_multi(ep, str(file_id)[7:])
    return _drive_fetch_one(ep, file_id)


def _mc_reuse(ep, phone_id, size):
    """«Пересобрать»: телефон этого выпуска уже выровнен другим номером — берём phone.mp4 и multicam.json (жёсткая ссылка)."""
    me = clean(ep)
    for name in sorted(os.listdir(MEDIA), reverse=True):
        src = os.path.join(MEDIA, name)
        if name == me or name.startswith('_') or not os.path.isdir(src):
            continue
        j = os.path.join(src, 'multicam.json')
        try:
            m = json.load(open(j, encoding='utf-8'))
        except Exception:
            continue
        if m.get('phone_id') == phone_id and int(m.get('phone_size') or 0) == int(size) and m.get('ok') and os.path.isfile(os.path.join(src, 'phone.mp4')):
            dst = os.path.join(epdir(ep), 'phone.mp4')
            if os.path.exists(dst):
                os.remove(dst)
            try:
                os.link(os.path.join(src, 'phone.mp4'), dst)
            except OSError:
                shutil.copyfile(os.path.join(src, 'phone.mp4'), dst)
            m['reused'] = name
            return m
    return None


def do_drive_fetch_multi(ep, folder_id):
    """06.12 NODA: подпапка выпуска на Диске: запись ноутбука (16:9) — как обычная запись (raw/orig, лёгкая копия, «Пересобрать»);
    запись экрана телефона (вертикальная) — скачать, совместить по звуку, выровнять во времени ноутбука → phone.mp4 + multicam.json.
    Телефон не нашёлся / не совместился — выпуск собирается по ноутбуку, как раньше (предупреждение в «Ходе выпуска»)."""
    token = gtoken()
    prog(label='Смотрю подпапку выпуска на Диске: какие записи', pct=0)
    vids = [v for v in _drive_children(folder_id, token, 'files(id,name,size,mimeType,createdTime)')
            if str(v.get('mimeType') or '').startswith('video/') and int(v.get('size') or 0) >= 1 << 20]
    if not vids:
        raise RuntimeError('в подпапке выпуска нет видео')
    hdr = ['-headers', 'Authorization: Bearer %s\r\n' % token]
    url = lambda i: 'https://www.googleapis.com/drive/v3/files/%s?alt=media&supportsAllDrives=true' % clean(i, 120)  # noqa: E731
    files = []
    for v in vids:
        try:
            info = multicam.ffprobe(url(v['id']), hdr) if multicam else {}
        except Exception as e:  # noqa
            info = {}
            print('не прочитал %s: %s' % (v.get('name'), e), flush=True)
        files.append(dict(v, info=info))
    r = multicam.roles(files) if multicam else {'laptop': max(files, key=lambda f: int(f.get('size') or 0)), 'phone': None, 'extra': []}
    lap, ph = r['laptop'], r['phone']
    if not lap:   # горизонтальной записи нет — главной будет самая большая
        lap = max(files, key=lambda f: int(f.get('size') or 0))
        ph = ph if ph is not lap else None
    names = {'laptop': lap.get('name'), 'phone': (ph or {}).get('name'), 'extra': [x.get('name') for x in r['extra'] if x is not lap]}
    print('подпапка выпуска: ноутбук %s, телефон %s, ещё %s' % (names['laptop'], names['phone'], names['extra']), flush=True)
    res = _drive_fetch_one(ep, lap['id'])
    d = epdir(ep)
    mjson, mphone = os.path.join(d, 'multicam.json'), os.path.join(d, 'phone.mp4')
    for f_ in (mjson, mphone):
        if os.path.exists(f_):
            os.remove(f_)
    mres = {'ok': False, 'files': names, 'folder_id': folder_id}
    if names['extra']:
        warn('В подпапке есть ещё записи (%s) — пока беру только ноутбук и телефон' % ', '.join(names['extra'])[:200])
    if not ph:
        mres['why'] = 'в подпапке нет вертикальной записи телефона'
        warn('Телефон в подпапке не нашёлся — собираю по записи ноутбука')
    elif multicam is None or np is None:
        mres['why'] = 'на сервере нет модуля multicam'
        warn('Сервер не умеет ставить телефон в кадр (нет модуля) — собираю по записи ноутбука')
    else:
        try:
            mres = dict(mres, **_mc_prepare(ep, ph, token, res))
        except Exception as e:
            print('телефон не встал в выпуск:', e, flush=True)
            mres.update(ok=False, why=str(e)[:300])
            warn('Телефон не совместился с ноутбуком (%s) — собираю по записи ноутбука' % str(e)[:120])
    with open(mjson, 'w', encoding='utf-8') as f:
        json.dump(mres, f, ensure_ascii=False)
    res['multicam'] = {k: v for k, v in mres.items() if k not in ('act', 'top', 'lum')}
    return res


def _mc_prepare(ep, ph, token, res):
    """Телефон: скачать → совместить по звуку с raw.mp4 → выровненная копия → движение по секундам."""
    d = epdir(ep)
    raw, mphone = os.path.join(d, 'raw.mp4'), os.path.join(d, 'phone.mp4')
    jid = cur_job()
    size = int(ph.get('size') or 0)
    old = _mc_reuse(ep, ph['id'], size)
    if old:
        prog(jid, label='Телефон уже выровнен этим же выпуском раньше — беру готовый', pct=100.0)
        return {k: v for k, v in old.items() if k not in ('files', 'folder_id')}
    src = os.path.join(d, 'phone_src.mp4')
    prog(jid, label='Скачиваю запись телефона', expect=['dl'], rule='min', bars=[])
    drive_download('https://www.googleapis.com/drive/v3/files/%s?alt=media&supportsAllDrives=true' % clean(ph['id'], 120), token, src, jid=jid)
    try:
        prog(jid, label='Совмещаю телефон с ноутбуком по звуку', pct=None)
        s = multicam.sync(raw, src)
        lap_db, ph_db = s.get('lap_db', -99.0), s.get('ph_db', -99.0)
        if lap_db < -45:
            warn('На записи ноутбука почти нет звука (%s дБ) — проверь микрофон в OBS (дорожка 1)' % lap_db, jid)
        if not s.get('ok'):
            raise RuntimeError(s.get('why') or 'звук не совпал')
        dur = probe(raw)['duration']
        pi = multicam.ffprobe(src)
        if lap_db < -38 and ph_db > lap_db + 12:
            # 06.12: ноутбук еле слышно, а телефон слышно хорошо (петличка в телефоне) — в выпуск идёт звук телефона,
            # сдвинутый во время ноутбука; расшифровка и монтаж дальше берут его. Не вышло — остаётся звук ноутбука.
            try:
                tmp = raw + '.phonea.mp4'
                sh(multicam.audio_swap_cmd(raw, src, tmp, s['offset'], dur), timeout=3600)
                os.replace(tmp, raw)
                s['audio_from'] = 'phone'
                warn('Ноутбук слышно плохо (%s дБ), телефон — хорошо (%s дБ): в выпуск идёт звук телефона' % (lap_db, ph_db), jid)
            except Exception as e:  # noqa
                print('звук телефона подставить не вышло:', e, flush=True)
        prog(jid, label='Выравниваю запись телефона по времени ноутбука (30 к/с)', pct=None)
        sh(multicam.align_cmd(src, mphone + '.part.mp4', s['offset'], s.get('ppm') or 0.0, dur), timeout=4 * 3600,
           track=(dur, light_bar(jid, dur, 'Телефон: выровненная копия', 'phone')))
        os.replace(mphone + '.part.mp4', mphone)
        a = multicam.activity(mphone)
        sp = 1.0 + float(s.get('ppm') or 0) * 1e-6
        avail = [max(0.0, s['offset'] * sp), min(dur, (pi['duration'] + s['offset']) * sp)]
        print('телефон в выпуске: сдвиг %.3f с, дрейф %s ppm, виден %.1f–%.1f с' % (s['offset'], s.get('ppm'), avail[0], avail[1]), flush=True)
        return dict(s, ok=True, avail=[round(avail[0], 3), round(avail[1], 3)], phone_id=ph['id'], phone_size=size,
                    phone_w=pi['width'], phone_h=pi['height'], **a)
    finally:
        try:
            os.remove(src)   # исходник телефона больше не нужен: в монтаже — выровненная копия
        except OSError:
            pass


def _drive_fetch_one(ep, file_id):
    raw = os.path.join(epdir(ep), 'raw.mp4')
    url = 'https://www.googleapis.com/drive/v3/files/%s?alt=media&supportsAllDrives=true' % clean(file_id, 120)
    token = gtoken()
    prog(label='Смотрю запись на Диске', pct=0)
    if os.environ.get('REUSE_FETCHED', '1') != '0':
        res = reuse_fetched(ep, file_id, token)
        if res:
            prog(label='Запись уже была на сервере — взял готовую, без скачивания', pct=100.0, reused=True)
            return res
    if LIGHT_STREAM:
        try:
            res = drive_fetch_stream(ep, url, token)
            if res:
                return res
        except Exception as e:  # запасной ход — скачать целиком, потом пережать
            if STEPS_ON and isinstance(e, requests.exceptions.RequestException):
                raise   # 22.12: дело в связи с Диском — шаг повторится сам и докачает с места обрыва
            print('скачивание с лёгкой копией на лету не вышло, качаю как раньше:', e, flush=True)
            warn('Скачивание с копией на лету не вышло — качаю заново, копия после скачивания')
            for f in (os.path.join(epdir(ep), n) for n in ('orig.mp4', 'orig.mp4.part', 'raw.mp4.light.mp4')):
                try:
                    os.remove(f)
                except OSError:
                    pass
            token = gtoken()
    prog(label='Скачиваю запись с Диска', expect=['dl'], rule='min', bars=[])
    drive_download(url, token, raw, jid=cur_job())
    p = probe(raw)
    if not p['video'] or not p['audio']:
        raise RuntimeError('в файле нет видео или звука')
    light = make_light(ep)  # 4K / HDR → лёгкая копия 1080p для монтажа (оригинал — для шортсов)
    if light.get('light'):
        p = dict(probe(raw), original=p)
    return {'path': raw, 'probe': p, 'light': light}


def step_fetch(ep, a, _j):
    res, d = do_drive_fetch(ep, a['file_id']), epdir(ep)
    return res, [os.path.join(d, n) for n in ('raw.mp4', 'orig.mp4', 'phone.mp4', 'multicam.json')]


STEP_FN['fetch'] = step_fetch


@app.post('/drive/fetch')
async def drive_fetch(req: Request):
    b = await req.json()
    if STEPS_ON and b.get('episode_id') and b.get('file_id'):
        return submit_step('fetch', b['episode_id'], {'file_id': str(b['file_id'])}, steps.fp('f1', str(b['file_id'])))
    return submit(do_drive_fetch, b.get('episode_id'), b.get('file_id'), ep=b.get('episode_id'), kind='fetch')


@app.get('/jobs/{jid}')
async def job(jid: str):
    return JOBS.get(jid) or {'status': 'error', 'error': 'нет такой задачи'}


# ---------- звук для расшифровки ----------
def do_audio(ep, asr_reuse=False, local_asr=False, resume=False):
    """resume (22.12) — К5 продолжает этот же выпуск после сбоя: звук уже готов — берём его, слова — свои же, если успели записаться."""
    ev(ep, 'audio', 'run')
    d = epdir(ep)
    fp_ = steps.fp('a1', steps.sig(os.path.join(d, 'raw.mp4'))) if STEPS_ON else None
    res = steps.ready(d, 'audio', fp_) if STEPS_ON else None
    if res is None:
        if STEPS_ON:
            steps.begin(d, 'audio', fp_)
        try:
            res = _do_audio(ep)
        except Exception as e:
            ev(ep, 'audio', 'err')
            if STEPS_ON:
                steps.fail(d, 'audio', e)
            raise
        if STEPS_ON:
            steps.done(d, 'audio', res, [os.path.join(d, 'audio.mp3')])
    if asr_reuse or resume:
        try:
            got = (asr_from_prev(ep, original=not local_asr, dirs=[d]) if resume else None) or (asr_from_prev(ep, original=not local_asr) if asr_reuse else None)
            if got:
                res['asr_reuse'] = got
        except Exception as e:  # не взяли — К5 расшифрует заново, как раньше
            print('расшифровку прошлого номера взять не вышло:', e, flush=True)
    if local_asr and not res.get('asr_reuse'):   # 15.12: GigaAM — параллельно AssemblyAI (у «Пересобрать» слова уже сверены)
        try:
            res['local_asr'] = la_start(epdir(ep), os.path.join(epdir(ep), 'audio.mp3'))
        except Exception as e:  # noqa — не запустился: К5 возьмёт слова AssemblyAI
            res['local_asr'] = {'status': 'error', 'error': str(e)[-300:]}
    ev(ep, 'audio', 'done')
    return res


ASR_FILE = 'asr.json'
ASR_AAI_FILE = 'asr_aai.json'   # 15.12: слова AssemblyAI до сверки с GigaAM (asr.json — уже сверенные, их берёт «Пересобрать»)


def asr_save(ep, asr, note=None):
    """14.12 (задача 47): расшифровка записи рядом с записью (К5 «План для рендера» кладёт её в edl.asr). «Пересобрать» даёт новый
    номер, и раньше К5 расшифровывал запись заново: AssemblyAI каждый раз ставит слова чуть иначе → другие вырезы → кэш кусков
    не срабатывал (14.12: из 7 кусков готовым взят 1, пересборка 20 мин). С той же расшифровкой план тот же, кроме правки."""
    words = [w for w in ((asr or {}).get('words') or []) if isinstance(w, dict) and w.get('text') is not None]
    if not words:
        return False
    raw = os.path.join(epdir(ep), 'raw.mp4')
    if note is None:   # слова со сборкой приходят без отчёта сверки — прежний отчёт не теряем
        note = _read_json(os.path.join(epdir(ep), ASR_FILE)).get('local_asr')
    rec = {'v': 1, 'saved_at': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'id': str(asr.get('id') or ''),
           'language_code': asr.get('language_code'), 'audio_duration': asr.get('audio_duration'),
           'raw_size': os.path.getsize(raw) if os.path.isfile(raw) else None, 'local_asr': note,
           'words': [{'text': w.get('text'), 'start': w.get('start'), 'end': w.get('end'), 'confidence': w.get('confidence')} for w in words]}
    p = os.path.join(epdir(ep), ASR_FILE)
    with open(p + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(rec, f, ensure_ascii=False)
    os.replace(p + '.tmp', p)
    return True


def asr_from_prev(ep, original=False, dirs=None):
    """Расшифровка той же записи у прошлого номера (папки с той же raw.mp4 — жёсткая ссылка, reuse_fetched), в виде ответа
    AssemblyAI (id, status, words) — К5 «Расшифровка готова» берёт её вместо новой. Нет — None.
    15.12: original — «Точные слова» выключены: слова AssemblyAI до сверки с GigaAM (asr_aai.json), если сверка была.
    22.12: dirs — где искать; своя папка — продолжаем этот же выпуск после сбоя, расшифровка уже оплачена и лежит рядом."""
    own = epdir(ep)
    raw = os.path.join(epdir(ep), 'raw.mp4')
    size = os.path.getsize(raw) if os.path.isfile(raw) else None
    for d_ in (same_rec_dirs(ep) if dirs is None else dirs):
        p = os.path.join(d_, ASR_FILE)
        try:
            with open(p, encoding='utf-8') as f:
                rec = json.load(f)
        except (OSError, ValueError):
            continue
        if not rec.get('words') or (rec.get('raw_size') and size and rec['raw_size'] != size):
            continue
        pa = os.path.join(d_, ASR_AAI_FILE)
        try:   # и себе копию: следующий номер найдёт её, даже если старые папки уже убраны
            if d_ != own:
                take_file(p, os.path.join(own, ASR_FILE))
                if os.path.isfile(pa):
                    take_file(pa, os.path.join(own, ASR_AAI_FILE))
        except Exception:  # noqa
            pass
        if original and os.path.isfile(pa):
            try:
                with open(pa, encoding='utf-8') as f:
                    orig = json.load(f).get('words')
                if orig:
                    rec = dict(rec, words=orig)
                    print('«Точные слова» выключены — беру слова AssemblyAI без сверки', flush=True)
            except (OSError, ValueError):
                pass
        print('расшифровка — %s (%d слов), AssemblyAI не нужен' % ('этого же выпуска, до сбоя' if d_ == own else 'у прошлого номера ' + os.path.basename(d_), len(rec['words'])), flush=True)
        return {'id': 'reuse-' + (rec.get('id') or os.path.basename(d_)), 'status': 'completed', 'words': rec['words'],
                'text': ' '.join(str(w.get('text') or '') for w in rec['words']),   # 22.12: без текста план вставок «без сценария» был бы пустым
                **({'local_asr': rec['local_asr']} if (d_ == own and rec.get('local_asr') and not original) else {}),
                'language_code': rec.get('language_code'), 'audio_duration': rec.get('audio_duration'), 'reused_from': os.path.basename(d_)}
    return None


def _do_audio(ep):
    raw = os.path.join(epdir(ep), 'raw.mp4')
    out = os.path.join(epdir(ep), 'audio.mp3')
    sh(['ffmpeg', '-y', '-v', 'error', '-i', raw, '-vn', '-af', AUDIO_FROM_0, '-ac', '1', '-ar', '16000', '-b:a', '48k', out], timeout=1800)
    dur = probe(raw)['duration']
    try:  # доля ровных блоков: запись экрана > 0.25, камера < 0.08
        sc = screen_share(share_src(raw), dur) if np is not None else None
    except Exception as e:
        print('не понял, экран это или камера:', e, flush=True)
        sc = None
    try:  # 14.12: карта тишины по самому звуку — для запинок, которые расшифровка прячет внутри растянутого слова
        sil, lv = silence_map(out)
    except Exception as e:
        print('карта тишины не построилась:', e, flush=True)
        sil, lv = None, None
    res = {'url': pub(out), 'duration_ms': int(dur * 1000), 'screen_share': sc}
    if sil is not None:
        res['silences'], res['silence_levels'] = sil, lv
    return res


def silence_map(src, min_ms=300, blip_ms=100):
    """Тишина по звуку (14.12, задача 46). AssemblyAI не пишет запинку словами: растягивает одно слово на всё место
    («пригородной» 4,5 с), тишина и второй заход оказываются внутри слова — К5 «Монтажный план» находит их по этой карте.
    Громкость окнами 20 мс; шум комнаты — 10-я доля, речь — 90-я; порог — шум + 35 % разницы, но не выше шум + 12 дБ.
    Отрезки тише порога не короче min_ms; всплески короче blip_ms внутри тишины (щелчок, вдох) тишину не рвут.
    Вернёт ([[начало_мс, конец_мс], …], {'noise_db', 'speech_db', 'thr_db'}) или (None, None)."""
    if np is None:
        return None, None
    p = subprocess.run(['ffmpeg', '-v', 'error', '-i', src, '-vn', '-ac', '1', '-ar', '16000', '-f', 's16le', 'pipe:1'],
                       capture_output=True, timeout=900)
    if p.returncode != 0 or len(p.stdout) < 64000:
        return None, None
    x = np.frombuffer(p.stdout, dtype=np.int16)
    hop, step = 320, 20   # 20 мс
    n = len(x) // hop
    db = np.empty(n, dtype=np.float32)
    for k in range(0, n, 3000):   # по минуте — без лишней памяти на длинных записях
        fr = x[k * hop:min(n, k + 3000) * hop].reshape(-1, hop).astype(np.float32)
        db[k:k + len(fr)] = 10.0 * np.log10((fr * fr).mean(axis=1) / 1073741824.0 + 1e-10)
    noise, speech = float(np.percentile(db, 10)), float(np.percentile(db, 90))
    thr = min(noise + 0.35 * (speech - noise), noise + 12.0)
    q = (db < thr).astype(np.int8)
    e = np.flatnonzero(np.diff(np.concatenate(([0], q, [0]))))
    runs = [[int(a), int(b)] for a, b in zip(e[::2], e[1::2])]
    merged = []
    for a, b in runs:   # склеить тишину через короткий всплеск
        if merged and (a - merged[-1][1]) * step <= blip_ms:
            merged[-1][1] = b
        else:
            merged.append([a, b])
    out = [[a * step, b * step] for a, b in merged if (b - a) * step >= min_ms]
    return out, {'noise_db': round(noise, 1), 'speech_db': round(speech, 1), 'thr_db': round(thr, 1)}

# ---------- точные слова: второй распознаватель GigaAM (15.12, задача 50; план «Конвейер», шаг 1) ----------
# AssemblyAI на запинках растягивает слово на 4–5 с — повтор и пауза внутри пропадают (14.12: 1:56, 2:57). GigaAM (onnx-asr, int8)
# идёт отдельным процессом сразу после /audio, параллельно AssemblyAI; /asr_local ждёт его и сверяет слова (asr_local.merge).
# Сбой, нет модели, долго, мало памяти — слова AssemblyAI как есть. Выключить на сервере: LOCAL_ASR=0 в worker.env.
LOCAL_ASR_FILE = 'local_asr.json'
LOCAL_ASR_ON = asr_local is not None and os.environ.get('LOCAL_ASR', '1') != '0' and importlib.util.find_spec('onnx_asr') is not None
_LA = {'procs': {}, 'lock': threading.Lock()}


def _read_json(path):
    try:
        with open(path, encoding='utf-8') as f:
            v = json.load(f)
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return {}


def _pid_alive(pid):
    try:
        with open('/proc/%d/stat' % int(pid)) as f:
            return f.read().split(') ')[-1][:1] not in ('Z', 'X')
    except (OSError, ValueError, TypeError):
        return False


def la_start(d, audio):
    """Запустить GigaAM для звука audio, итог — d/local_asr.json. Не ждёт: распознавание идёт, пока К5 ждёт AssemblyAI."""
    if not LOCAL_ASR_ON:
        return {'status': 'off'}
    if not os.path.isfile(audio):
        return {'status': 'no_audio'}
    out = os.path.join(d, LOCAL_ASR_FILE)
    size = os.path.getsize(audio)
    with _LA['lock']:
        for k, pr in list(_LA['procs'].items()):
            if pr.poll() is not None:
                _LA['procs'].pop(k, None)
            elif k != d:
                return {'status': 'busy', 'note': 'уже распознаётся другая запись'}
        if d in _LA['procs']:
            return {'status': 'running'}
        st = _read_json(out)
        if st.get('status') == 'done' and st.get('audio_size') == size:
            return {'status': 'done', 'note': 'уже распознано'}
        m = mem_info()
        if m.get('limit_gb') and m.get('used_gb') is not None and m['limit_gb'] - m['used_gb'] < 1.2:
            return {'status': 'low_memory', 'free_gb': round(m['limit_gb'] - m['used_gb'], 2)}
        os.makedirs(d, exist_ok=True)
        with open(out + '.tmp', 'w', encoding='utf-8') as f:
            json.dump({'status': 'running', 'started': time.time(), 'audio_size': size}, f)
        os.replace(out + '.tmp', out)
        env = dict(os.environ, OMP_NUM_THREADS=str(asr_local.THREADS), HF_HOME=os.path.join(STATE, 'hf'), HF_HUB_DISABLE_TELEMETRY='1',
                   HF_HUB_DISABLE_PROGRESS_BARS='1', PYTHONUNBUFFERED='1')
        with open(os.path.join(d, 'local_asr.log'), 'ab') as log:
            pr = subprocess.Popen(['nice', '-n', '10', sys.executable, os.path.abspath(asr_local.__file__), 'run', audio, out, '--state', STATE],
                                  stdout=log, stderr=subprocess.STDOUT, env=env, cwd=d, start_new_session=True)
        _LA['procs'][d] = pr
    print('GigaAM: распознаю %s (процесс %d)' % (audio, pr.pid), flush=True)
    return {'status': 'started', 'pid': pr.pid, 'model': asr_local.MODEL + ('-' + asr_local.QUANT if asr_local.QUANT else '')}


def _la_stop(d, pid=None):
    pr = _LA['procs'].pop(d, None)
    try:
        if pr is not None and pr.poll() is None:
            pr.kill()
            pr.wait(timeout=10)
        elif pid and _pid_alive(pid):
            os.kill(int(pid), 9)
    except Exception:  # noqa
        pass


def la_wait(d, wait_s):
    """Итог GigaAM для папки d: ждёт не дольше wait_s. Нет запуска — {'status': 'off'}; не успел — процесс останавливается
    (монтажу нужны ядра), {'status': 'timeout'}."""
    out = os.path.join(d, LOCAL_ASR_FILE)
    t_end = time.time() + max(0.0, float(wait_s))
    while True:
        st = _read_json(out)
        s_ = st.get('status')
        if not st:
            return {'status': 'off'}
        if s_ in ('done', 'error'):
            _LA['procs'].pop(d, None)
            return st
        pr = _LA['procs'].get(d)
        alive = (pr.poll() is None) if pr is not None else _pid_alive(st.get('pid'))
        if not alive and time.time() - float(st.get('started') or 0) > 20:   # 20 с — процесс мог ещё не записать свой номер
            st = _read_json(out)
            if st.get('status') in ('done', 'error'):
                return st
            return {'status': 'error', 'error': 'распознавание остановилось без итога (см. local_asr.log)'}
        if time.time() >= t_end:
            _la_stop(d, st.get('pid'))
            return {'status': 'timeout', 'waited_s': round(float(wait_s))}
        time.sleep(2)


def asr_alone(ep, tr, wait_s=420):
    """AssemblyAI не ответил или не смог (28.12, задача 96): раньше монтаж на этом останавливался, теперь все слова — от своего распознавателя. Он обычно уже
    отработал рядом (/audio с local_asr); не запускали — запускаем сейчас. Вид ответа — как у AssemblyAI. Не вышло и у него — ошибка, выпуск встанет, как раньше."""
    d, t0 = epdir(ep), time.time()
    why = tr.get('error') if isinstance(tr.get('error'), str) else (tr.get('error') or {}).get('message') if isinstance(tr.get('error'), dict) else ''
    st = la_wait(d, wait_s)
    if st.get('status') != 'done':
        got = la_start(d, os.path.join(d, 'audio.mp3'))
        st = la_wait(d, wait_s) if got.get('status') in ('started', 'running', 'done') else got
    if st.get('status') != 'done' or not st.get('words'):
        raise RuntimeError('запись не расшифрована: AssemblyAI — %s; свой распознаватель — %s' % (str(why or 'нет ответа')[:200], str(st.get('error') or st.get('note') or st.get('status'))[:200]))
    try:
        sil, _ = silence_map(os.path.join(d, 'audio.mp3'))
    except Exception:  # noqa — без карты тишины: метки как есть
        sil = None
    words = asr_local.alone(st['words'], sil)
    print('AssemblyAI не ответил (%s) — слова от GigaAM: %d' % (str(why or 'нет ответа')[:200], len(words)), flush=True)
    return {'id': '', 'status': 'completed', 'language_code': 'ru', 'audio_duration': int(round(float(st.get('audio_s') or 0))), 'text': ' '.join(w['text'] for w in words), 'words': words,
            'local_asr': {'status': 'alone', 'model': st.get('model'), 'asr_s': st.get('asr_s'), 'waited_s': round(time.time() - t0, 1), 'why': str(why or 'нет ответа')[:300]}}


def asr_keep(ep, d, out):
    """22.12: слова — на диск сразу (раньше — только вместе со сборкой): сбой дальше не заставит расшифровывать заново."""
    try:
        if STEPS_ON and out.get('words') and os.path.isfile(os.path.join(d, 'raw.mp4')):      # у коротких запись другая — их слова живут в n8n
            steps.begin(d, 'asr', steps.fp('w1', steps.sig(os.path.join(d, 'raw.mp4'))))
            asr_save(ep, out, out.get('local_asr'))
            steps.done(d, 'asr', {'words': len(out['words']), 'local_asr': (out.get('local_asr') or {}).get('status')}, [os.path.join(d, ASR_FILE)])
    except Exception as e:  # noqa
        print('расшифровку сохранить сразу не вышло (сохранится со сборкой):', e, flush=True)


def do_asr_local(ep, tr, wait_s=420):
    """К5 «Точные слова (GigaAM)»: ответ AssemblyAI → тот же ответ, слова сверены с GigaAM (+ local_asr — отчёт сверки).
    Любой сбой — ответ AssemblyAI без изменений (и local_asr со статусом)."""
    tr = tr if isinstance(tr, dict) else {}
    out = dict(tr)
    t0 = time.time()
    rep = {}
    if not ep:
        out['local_asr'] = {'status': 'off', 'note': 'нет episode_id'}
        return out
    d = epdir(ep)
    if not tr.get('words'):
        out = asr_alone(ep, tr, wait_s)
        asr_keep(ep, d, out)
        return out
    try:
        st = la_wait(d, wait_s)
        rep = {k: st.get(k) for k in ('status', 'model', 'audio_s', 'load_s', 'asr_s', 'speed_x', 'chunks', 'peak_mb', 'error', 'note')
               if st.get(k) is not None}
        rep['waited_s'] = round(time.time() - t0, 1)
        words = tr.get('words') or []
        if st.get('status') == 'done' and words:
            try:
                sil, _ = silence_map(os.path.join(d, 'audio.mp3'))
            except Exception:  # noqa
                sil = None
            merged, mrep = asr_local.merge(words, st.get('words') or [], sil)
            rep.update(mrep)
            if mrep.get('suspect'):   # предохранитель сверки: слова AssemblyAI как есть
                rep['status'] = 'suspect'
            else:
                rep['status'] = 'ok'
                out['words'] = merged
                try:   # слова AssemblyAI без сверки — для «Пересобрать» с выключенными «Точными словами» (asr_from_prev original)
                    with open(os.path.join(d, ASR_AAI_FILE + '.tmp'), 'w', encoding='utf-8') as f:
                        json.dump({'v': 1, 'words': [{'text': w.get('text'), 'start': w.get('start'), 'end': w.get('end'),
                                                       'confidence': w.get('confidence')} for w in words if isinstance(w, dict)]}, f, ensure_ascii=False)
                    os.replace(os.path.join(d, ASR_AAI_FILE + '.tmp'), os.path.join(d, ASR_AAI_FILE))
                except Exception as e:  # noqa
                    print('GigaAM: слова AssemblyAI не сохранились:', e, flush=True)
            print('GigaAM: %s — %s: время поменяно у %d слов, вставлено %d (ждал %.0f с)%s' % (
                ep, rep['status'], mrep.get('retimed_n', 0), mrep.get('inserted_n', 0), rep['waited_s'],
                (' — ' + mrep['suspect']) if mrep.get('suspect') else ''), flush=True)
    except Exception as e:  # noqa — слова AssemblyAI как есть
        rep = dict(rep, status='error', error=str(e)[-500:])
    out['local_asr'] = rep
    asr_keep(ep, d, out)
    return out


def _la_check_fetch(d, file_id):
    """Проверка на старой записи (инструмент Студии local_asr_check): звук прямо с Диска, без 4K на диске сервера."""
    st_p = os.path.join(d, 'check.json')
    try:
        os.makedirs(d, exist_ok=True)
        audio = os.path.join(d, 'audio.mp3')
        if not os.path.isfile(audio):
            url = 'https://www.googleapis.com/drive/v3/files/%s?alt=media&supportsAllDrives=true' % clean(file_id, 120)
            tok = gtoken()
            t0 = time.time()
            r = subprocess.run(['ffmpeg', '-y', '-v', 'error', '-headers', 'Authorization: Bearer %s\r\n' % tok, '-i', url, '-vn', '-ac', '1',
                                '-ar', '16000', '-b:a', '48k', audio + '.part.mp3'], capture_output=True, timeout=3600)
            if r.returncode != 0:   # запасной ход — скачать файл целиком и взять звук
                raw = os.path.join(d, 'raw.mp4')
                drive_download(url, gtoken(), raw)
                try:
                    sh(['ffmpeg', '-y', '-v', 'error', '-i', raw, '-vn', '-ac', '1', '-ar', '16000', '-b:a', '48k', audio + '.part.mp3'], timeout=1800)
                finally:
                    try:
                        os.remove(raw)
                    except OSError:
                        pass
            os.replace(audio + '.part.mp3', audio)
            with open(st_p, 'w', encoding='utf-8') as f:
                json.dump({'status': 'audio', 'fetch_s': round(time.time() - t0, 1)}, f)
        res = la_start(d, audio)
        with open(st_p, 'w', encoding='utf-8') as f:
            json.dump(dict(_read_json(st_p), start=res), f, ensure_ascii=False)
    except Exception as e:  # noqa
        with open(st_p, 'w', encoding='utf-8') as f:
            json.dump({'status': 'error', 'error': str(e)[-500:]}, f, ensure_ascii=False)


def _ear_check(d, data, src, lab=None):
    """Фоновая проверка слуха. src — звук записи или готовый ролик (out/final.mp4): оригинал с Диска Алекс после публикации удаляет, а голос в
    ролике тот же. lab — лаборатория (ear_lab.py): места с известным ответом, {n, seed}. Итог — ear_check.json в папке проверки."""
    p_ = os.path.join(d, 'ear_check.json')
    try:
        t0, audio = time.time(), src
        if src.endswith('.mp4'):
            audio = os.path.join(d, 'final.mp3')
            if not os.path.isfile(audio):
                sh(['ffmpeg', '-y', '-v', 'error', '-i', src, '-vn', '-ac', '1', '-ar', '16000', '-b:a', '64k', audio + '.part.mp3'], timeout=900)
                os.replace(audio + '.part.mp3', audio)
        sil, _lv = silence_map(audio)
        data = dict(data, au={'screen_share': 0.02, 'silences': sil or []})
        res = lab_run(d, dict(data, lab=lab), audio) if lab else ear_run(d, data, audio, 600)
        res = dict(res, took_s=round(time.time() - t0, 1))
        if not lab:      # слова и тишина — чтобы прогнать новые правила на том же услышанном без сервера
            res['replay'] = {'words': [[w.get('start'), w.get('end'), w.get('text')] for w in (data.get('tr') or {}).get('words') or []], 'au': data['au']}
    except Exception as e:  # noqa
        res = {'status': 'error', 'error': str(e)[-500:]}
    with open(p_ + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(res, f, ensure_ascii=False)
    os.replace(p_ + '.tmp', p_)


def do_asr_check(b):
    """Инструмент Студии local_asr_check. action: start — звук записи с Диска и GigaAM; status — итог: время, скорость, память,
    слова GigaAM в окнах windows_ms, и сверка, если переданы слова AssemblyAI (words); clean — убрать папку проверки."""
    d = os.path.join(MEDIA, '_asrcheck', clean(b.get('episode_id') or 'x', 80))
    act = b.get('action') or 'status'
    if act == 'clean':
        _la_stop(d)
        shutil.rmtree(d, ignore_errors=True)
        return {'status': 'cleaned'}
    # 22.12 задача 71: «слух» на прошлой записи — ничего в выпуске не меняет. ear — запись, ear_final — готовый ролик (слова и время — ролика),
    # lab / lab_final — подсаженные места с известным ответом; итог — <то же>_status
    base, fin = act.replace('_status', '').replace('_final', ''), '_final' in act
    if base in ('ear', 'lab'):
        d2 = os.path.join(d, *(['final'] if fin else []), *(['lab'] if base == 'lab' else []))
        if act.endswith('_status') or '_status' in act:
            return _read_json(os.path.join(d2, 'ear_check.json')) or {'status': 'running' if os.path.isfile(os.path.join(d2, 'going')) else 'none'}
        if not EAR_ON:
            return {'status': 'off', 'note': 'нет модуля ear или EAR=0'}
        if any(j.get('status') == 'running' for j in JOBS.values()):
            return {'status': 'busy_montage', 'note': 'идёт монтаж — проверка подождёт'}
        ep_ = clean(b.get('episode_id') or 'x', 80)
        own = os.path.join(MEDIA, ep_, 'audio.mp3')
        src = os.path.join(MEDIA, ep_, 'out', 'final.mp4') if fin else own if os.path.isfile(own) else os.path.join(d, 'audio.mp3')
        if not os.path.isfile(src):
            return {'status': 'no_audio', 'note': 'готового ролика на сервере нет (живёт 7 дней)' if fin else 'звука на сервере нет — сначала action start: возьмёт его с Диска'}
        os.makedirs(d2, exist_ok=True)
        for f in ('ear_check.json',):
            if os.path.isfile(os.path.join(d2, f)):
                os.remove(os.path.join(d2, f))
        open(os.path.join(d2, 'going'), 'w').close()
        threading.Thread(target=_ear_check, args=(d2, b['data'], src, (b.get('lab') or {'n': 40}) if base == 'lab' else None), daemon=True).start()
        return {'status': 'started', 'audio': 'ролик' if fin else 'выпуск' if src == own else 'проверка'}
    if act == 'start':
        if not LOCAL_ASR_ON:
            return {'status': 'off', 'note': 'нет модуля asr_local или LOCAL_ASR=0'}
        if any(j.get('status') == 'running' for j in JOBS.values()):
            return {'status': 'busy_montage', 'note': 'идёт монтаж — проверка подождёт'}
        st = _read_json(os.path.join(d, LOCAL_ASR_FILE))
        if st.get('status') == 'running' and _pid_alive(st.get('pid')):
            return {'status': 'running'}
        if not b.get('drive_file_id') and not os.path.isfile(os.path.join(d, 'audio.mp3')):
            return {'status': 'error', 'error': 'нет drive_file_id'}
        for f in (LOCAL_ASR_FILE, 'check.json'):
            try:
                os.remove(os.path.join(d, f))
            except OSError:
                pass
        threading.Thread(target=_la_check_fetch, args=(d, b.get('drive_file_id') or ''), daemon=True).start()
        return {'status': 'fetching'}
    chk = _read_json(os.path.join(d, 'check.json'))
    st = _read_json(os.path.join(d, LOCAL_ASR_FILE))
    res = {'check': chk, 'status': st.get('status') or chk.get('status') or 'none'}
    for k in ('model', 'audio_s', 'load_s', 'asr_s', 'speed_x', 'chunks', 'peak_mb', 'error'):
        if st.get(k) is not None:
            res[k] = st[k]
    gw = st.get('words') or []
    res['g_words'] = len(gw)
    wins = b.get('windows_ms') or []
    res['windows'] = [{'from_ms': int(a), 'to_ms': int(z), 'gigaam': [[w['start'], w['end'], w['text']] for w in gw if a <= w['start'] < z]}
                      for a, z in wins[:12]]
    if st.get('status') == 'done' and b.get('words'):
        try:
            sil, _ = silence_map(os.path.join(d, 'audio.mp3'))
        except Exception:  # noqa
            sil = None
        merged, mrep = asr_local.merge(b['words'], gw, sil)
        res['merge'] = mrep
        for w_ in res['windows']:
            w_['merged'] = [[w['start'], w['end'], w['text'], w.get('src') or ''] for w in merged if w_['from_ms'] <= w['start'] < w_['to_ms']]
    return res


def _la_warm():
    """После запуска сервера: скачать модель GigaAM в том состояния (≈0,25 ГБ, один раз), чтобы первый выпуск её не ждал."""
    time.sleep(120)
    if not LOCAL_ASR_ON or os.path.isdir(asr_local.model_dir(STATE)):
        return
    try:
        env = dict(os.environ, HF_HOME=os.path.join(STATE, 'hf'), HF_HUB_DISABLE_TELEMETRY='1', HF_HUB_DISABLE_PROGRESS_BARS='1')
        os.makedirs(os.path.join(STATE, 'models'), exist_ok=True)
        with open(os.path.join(STATE, 'models', 'fetch.log'), 'ab') as log:
            subprocess.run(['nice', '-n', '15', sys.executable, os.path.abspath(asr_local.__file__), 'fetch', '--state', STATE],
                           stdout=log, stderr=subprocess.STDOUT, env=env, timeout=1800)
    except Exception as e:  # noqa
        print('GigaAM: модель не скачалась (попробую при первом выпуске):', e, flush=True)


if LOCAL_ASR_ON and os.environ.get('LOCAL_ASR_WARM', '1') != '0' and STATE.startswith('/data/'):   # только на сервере, не в тестах
    threading.Thread(target=_la_warm, daemon=True).start()


@app.post('/asr_local')
async def asr_local_ep(req: Request):
    b = await req.json()
    return await bg(do_asr_local, b.get('episode_id'), b.get('transcript') or {}, float(b.get('wait_s') or 420))


@app.post('/asr_local/check')
async def asr_local_check(req: Request):
    b = await req.json()
    return await bg(do_asr_check, b)


@app.post('/audio')
async def audio(req: Request):
    b = await req.json()
    return await bg(do_audio, b.get('episode_id'), bool(b.get('asr_reuse')), bool(b.get('local_asr')), bool(b.get('resume')))


# ---------- план монтажа на Python (22.12, Главный план 10.3, задача 70) ----------
PLAN_IN_FILE = 'plan_in.json.gz'   # всё, из чего считался план: повторить у себя — python3 worker/plan.py <файл>
PLAN_FILE = 'plan.json.gz'         # сам план


# ---------- «слух»: склейки и оговорки по звуку (22.12, Главный план 5, задача 71; worker/ear.py) ----------
# План готов — до сборки сервер прослушивает каждую склейку дубля и каждую оговорку (GigaAM, ≈ 20–40 с): чистое человеку не показывает,
# слышную оговорку вырезает, вырезанное по ошибке возвращает. Отдельным процессом: память освобождается сразу. Не вышло — план как раньше.
# Выключить на сервере: EAR=0 в worker.env; у направления — переключатель fx_ear.
EAR_ON = mear is not None and LOCAL_ASR_ON and os.environ.get('EAR', '1') != '0'
EAR_FILE = 'ear.json'
EAR_WAIT_S = 170


def ear_on(data):
    did = str((data.get('ep') or {}).get('direction_id'))
    d = next((x for x in data.get('dirs') or [] if isinstance(x, dict) and str(x.get('id')) == did), {})
    return str(d.get('fx_ear') or '').upper() == 'TRUE'


def ear_run(d, data, audio, wait_s=EAR_WAIT_S):
    """Итог ear.py для папки d или {'status': почему не вышло}. Тот же вход и тот же звук — берём прошлый итог."""
    if not EAR_ON:
        return {'status': 'off'}
    if not os.path.isfile(audio):
        return {'status': 'no_audio'}
    out, inp = os.path.join(d, EAR_FILE), os.path.join(d, 'ear_in.json.gz')
    fp_ = steps.fp(mear.VERSION, mplan.VERSION, data, steps.sig(audio)) if steps is not None else None
    old = _read_json(out)
    if fp_ and old.get('fp') == fp_ and old.get('status') == 'done':
        return dict(old, reused=True)
    m = mem_info()
    if m.get('limit_gb') and m.get('used_gb') is not None and m['limit_gb'] - m['used_gb'] < 1.2:
        return {'status': 'low_memory', 'free_gb': round(m['limit_gb'] - m['used_gb'], 2)}
    with gzip.open(inp, 'wt', encoding='utf-8', compresslevel=5) as f:
        json.dump(data, f, ensure_ascii=False)
    new = out + '.new'
    if os.path.isfile(new):
        os.remove(new)
    env = dict(os.environ, OMP_NUM_THREADS=str(asr_local.THREADS), HF_HOME=os.path.join(STATE, 'hf'), HF_HUB_DISABLE_TELEMETRY='1',
               HF_HUB_DISABLE_PROGRESS_BARS='1', PYTHONUNBUFFERED='1')
    try:
        with open(os.path.join(d, 'ear.log'), 'ab') as lg:
            subprocess.run(['nice', '-n', '5', sys.executable, os.path.abspath(mear.__file__), 'run', inp, audio, new, '--state', STATE],
                           stdout=lg, stderr=subprocess.STDOUT, env=env, cwd=d, timeout=wait_s)
    except subprocess.TimeoutExpired:
        return {'status': 'timeout', 'waited_s': wait_s}
    res = _read_json(new) or {'status': 'error', 'error': 'нет итога (см. ear.log)'}
    if res.get('status') == 'done':
        res['fp'] = fp_
        with open(new, 'w', encoding='utf-8') as f:
            json.dump(res, f, ensure_ascii=False)
        os.replace(new, out)
    return res


def lab_run(d, data, audio, wait_s=1800):
    """Лаборатория слуха (worker/ear_lab.py) отдельным процессом: сколько ложных повторов вырезано и сколько настоящих найдено."""
    if not EAR_ON:
        return {'status': 'off'}
    inp, out = os.path.join(d, 'lab_in.json.gz'), os.path.join(d, 'lab.json')
    with gzip.open(inp, 'wt', encoding='utf-8', compresslevel=5) as f:
        json.dump(data, f, ensure_ascii=False)
    if os.path.isfile(out):
        os.remove(out)
    env = dict(os.environ, OMP_NUM_THREADS=str(asr_local.THREADS), HF_HOME=os.path.join(STATE, 'hf'), HF_HUB_DISABLE_TELEMETRY='1',
               HF_HUB_DISABLE_PROGRESS_BARS='1', PYTHONUNBUFFERED='1')
    try:
        with open(os.path.join(d, 'lab.log'), 'ab') as lg:
            subprocess.run(['nice', '-n', '10', sys.executable, os.path.join(os.path.dirname(os.path.abspath(mear.__file__)), 'ear_lab.py'), 'run', inp, audio, out,
                            '--state', STATE], stdout=lg, stderr=subprocess.STDOUT, env=env, cwd=d, timeout=wait_s)
    except subprocess.TimeoutExpired:
        return {'status': 'timeout', 'waited_s': wait_s}
    return _read_json(out) or {'status': 'error', 'error': 'нет итога (см. lab.log)'}


def ear_for_plan(ep, data, audio=None):
    """tr.ear для плана: что ещё вырезать, что вернуть, какие места показать. Слух не сработал — только пометка почему (план не меняется)."""
    try:
        e = ear_run(epdir(ep), data, audio or os.path.join(epdir(ep), 'audio.mp3'))
    except Exception as x:  # noqa
        e = {'status': 'error', 'error': str(x)[-300:]}
    if e.get('status') == 'done':
        st = e.get('stats') or {}
        print('слух: %s — склеек %s, чистых %s, вырезано ещё %s, возвращено %s, мест человеку %s (%s с%s)' % (
            ep, st.get('joints'), st.get('clean'), st.get('cut'), st.get('restored'), st.get('review'), st.get('secs'), ', готовое' if e.get('reused') else ''), flush=True)
        return {k: e.get(k) for k in ('v', 'cuts', 'back', 'review', 'stats')}
    print('слух не сработал (%s) — план без него: %s' % (e.get('status'), e.get('error') or ''), flush=True)
    return {'v': mear.VERSION if mear else '', 'cuts': [], 'back': [], 'stats': {'off': str(e.get('status')), 'error': str(e.get('error') or '')[:200]}}


def do_plan(b):
    """К5 «План (Python)»: тот же план, что считает узел «Монтажный план» (plan.py — перенос один к одному). Пока у направления
    выключен «План монтажа в коде» (fx_plan_py), монтаж идёт по плану n8n, а этот — для сверки (stats.plan_py); включён — наоборот.
    b: ep {id, direction_id, script, manual_cuts}, tr {words, local_asr}, ins, dirs, au {screen_share, silences}."""
    if mplan is None:
        raise RuntimeError('на сервере нет модуля plan')
    t0 = time.time()
    data = {k: b.get(k) for k in ('ep', 'tr', 'ins', 'dirs', 'au')}
    ep = b.get('episode_id')
    st = bool(STEPS_ON and ep)
    if st:
        steps.begin(epdir(ep), 'plan', steps.fp(mplan.VERSION, data))
    try:
        p = mplan.build(**data)
    except Exception as e:
        if st:
            steps.fail(epdir(ep), 'plan', e)
        raise
    ms, ear = int((time.time() - t0) * 1000), None
    if ep and ear_on(data):
        try:
            ear = ear_for_plan(ep, data)
            data = dict(data, tr=dict(data['tr'], ear=ear))
            p = mplan.build(**data)
        except Exception as e:  # noqa — план без слуха уже есть
            print('план со слухом не вышел, беру без него:', e, flush=True)
            data['tr'].pop('ear', None)
            ear, p = None, mplan.build(**data)
    if ep:
        try:
            fn, fo = os.path.join(epdir(ep), PLAN_IN_FILE), os.path.join(epdir(ep), PLAN_FILE)
            with gzip.open(fn + '.tmp', 'wt', encoding='utf-8', compresslevel=5) as f:
                json.dump(data, f, ensure_ascii=False)
            os.replace(fn + '.tmp', fn)
            with gzip.open(fo + '.tmp', 'wt', encoding='utf-8', compresslevel=5) as f:
                json.dump(p, f, ensure_ascii=False)
            os.replace(fo + '.tmp', fo)
        except Exception as e:  # noqa — вход для разбора не сохранился: план всё равно отдаём
            print('вход плана не сохранился:', e, flush=True)
    if st:
        steps.done(epdir(ep), 'plan', {'ms': ms, 'v': mplan.VERSION, 'cuts': p['stats'].get('cuts'), 'inserts': p['stats'].get('inserts_placed')},
                   [os.path.join(epdir(ep), PLAN_FILE)])
    print('план на Python: %s — %d мс, вырезов %s, вставок %s' % (ep, ms, p['stats'].get('cuts'), p['stats'].get('inserts_placed')), flush=True)
    return {'ok': True, 'version': mplan.VERSION, 'ms': ms, 'plan': p, 'ear': ear}


@app.post('/plan')
async def plan_ep(req: Request):
    return await bg(do_plan, await req.json())


# ---------- рендер ----------
def grid(t):
    """Время — на сетку кадров 1/30 с: так звук и видео режутся синхронно. Ровно посередине между кадрами (…,05 с, …,15 с — в плане таких каждая
    десятая граница) — всегда вверх. 24.12 (задача 83): round() из-за шестнадцатого знака решал это по-разному для времени от начала записи
    (звук) и от начала куска (видео): выпуск 18.12 к концу разошёлся на 6 кадров."""
    return ((float(t) * FPS + 0.500001) // 1) / FPS


def seg(k):  # кусок плана: (начало, конец) или (начало, конец, скорость)
    return float(k[0]), float(k[1]), (int(k[2]) if len(k) > 2 and k[2] and int(k[2]) > 1 else 1)


def sel_expr(ranges):
    """Выражение отбора кадров (и кусочков звука по 1/30 с): обычный кусок — целиком, ускоренный — каждый N-й кадр.
    Границы — на полкадра раньше (24.12, задача 83; у коротких — с утра, задача 82): граница ровно на кадре после округления до 4 знаков то
    теряла кадр, то прибавляла — на 45 кусках 0,17 с, на 150 до секунды; мимо склеек вставало и смягчение щелчка (cut_bounds считает по плану)."""
    out, half = [], 0.5 / FPS
    for k in ranges:
        a, b, sp = seg(k)
        if grid(b) > grid(a):
            out.append('gte(t,%.4f)*lt(t,%.4f)' % (grid(a) - half, grid(b) - half) +
                       ('*eq(mod(round((t-%.4f)*%d),%d),0)' % (grid(a), FPS, sp) if sp > 1 else ''))
    return '+'.join(out)


def seg_len(k):
    a, b, sp = seg(k)
    return (b - a) / sp


SOFT_CUT_S = 0.015  # мягкая склейка: звук уходит и возвращается за 15 мс с каждой стороны (без щелчка и «обрыва»)


def soft_cut_chain(bounds):
    """Склейки в новом времени (секунды) → громкость с короткой «ямкой» на каждой склейке. Пусто — без изменений.
    Звук режется кусками по 1/30 с, на стыке двух кусков бывает щелчок; ямка 2×15 мс его убирает, на слух — плавный стык."""
    bs = [b for b in bounds if b > SOFT_CUT_S]
    if not bs:
        return ''
    terms = '*'.join('min(1,abs(t-%.4f)/%.3f)' % (b, SOFT_CUT_S) for b in bs)
    return "asetnsamples=n=48:p=0,volume=volume='%s':eval=frame," % terms


def cut_audio(expr, denoise=False, bounds=None):
    """Звук по плану; denoise — чистка голоса: срез гула ниже 70 Гц и шумодав (afftdn) перед выравниванием громкости.
    bounds — склейки в новом времени: на каждой мягкий переход (edl.soft_cuts).
    measured_thresh=-99 (29.12, задача 101): первые 3 секунды тише −70 LUFS (пауза перед первым словом после шумодава) — и loudnorm начинал с усиления 1
    и прибавлял по 0,5 дБ в секунду: 10, 22 и 24.12 первые полминуты голос был вдвое тише остального выпуска. С порогом −99 громкость верна сразу."""
    return ("aresample=48000:async=1:first_pts=0,asetnsamples=n=1600:p=0,aselect='%s',asetpts=N/SR/TB,%s%sloudnorm=I=-14:TP=-1.5:LRA=11:measured_thresh=-99,aresample=48000"
            % (expr, soft_cut_chain(bounds or []), 'highpass=f=70,afftdn=nr=10:nf=-40:tn=1,' if denoise else ''))


def cut_bounds(keep):
    """Где в готовом ролике стыки кусков (секунды) — ровно так, как их отбирает aselect: кадрами по 1/30 с."""
    out, t, prev_b = [], 0, None
    for k in keep:
        a, b, sp = seg(k)
        n = max(0, int(round(grid(b) * FPS)) - int(round(grid(a) * FPS)))
        if n <= 0:
            continue
        if prev_b is not None and abs(grid(a) - prev_b) > 1e-6:   # стык только там, где действительно что-то вырезано
            out.append(t / float(FPS))
        t += (n + sp - 1) // sp
        prev_b = grid(b)
    return out


def real_time(keep, gaps=()):
    """План считает время ролика подряд в миллисекундах, а режется всё по кадрам: на каждой склейке набегает до 1/30 с. 24.12 (задача 83): на
    68 склейках — 0,2 с, писк ложился мимо мата, тишина под «Радар» — мимо стыка тем. Возвращает (функция: время по плану → где это место на самом
    деле, вклейки на настоящих местах). Для всего, что ложится на звук целого ролика: писк, тишина, звуки монтажа, вклейки. Видео собирается
    кусками со своим временем от начала куска — там набегать не успевает, и готовые куски от этого не меняются."""
    P, R, K, p, r = [], [], [], 0.0, 0.0
    for k in keep:
        a, b, sp = seg(k)
        n = max(0, int(round(grid(b) * FPS)) - int(round(grid(a) * FPS)))
        P.append(p)
        R.append(r)
        K.append((a, sp))
        p += (b - a) / sp
        r += ((n + sp - 1) // sp) / float(FPS)
    P.append(p)
    R.append(r)

    def cut(h):       # время без вклеек
        i = sum(1 for x in P if x <= h + 1e-6) - 1
        if i < 0 or not K:
            return h
        if i >= len(K):
            return R[-1] + (h - P[-1])
        a, sp = K[i]
        return min(R[i + 1], R[i] + max(0.0, (a + (h - P[i]) * sp - grid(a)) / sp))

    def joint(h):     # вклейка — ровно на стык кусков, если план ставил её на стык (h округлено до кадра в gap_list)
        i = min(range(len(P)), key=lambda q: abs(P[q] - h))
        return R[i] if abs(P[i] - h) <= 0.018 else cut(h)
    G = [(h, joint(h), d) for h, d in gaps]

    def at(t):        # время готового ролика, с вклейками
        acc = 0.0
        for h, j, d in G:
            if t < h + acc:
                break
            if t < h + acc + d:
                return j + acc + (t - h - acc)
            acc += d
        return cut(t - acc) + acc
    return at, [(j, d) for _, j, d in G]


CHUNK_S = 240.0  # монтаж по кускам: секунд ролика в одном куске (edl.chunk_s = 0 — одним заходом, как раньше)


def chunk_jobs():
    """Сколько кусков длинного выпуска собирать сразу (25.12, задача 85). Граф одного куска FFmpeg считает почти в один поток: четыре ядра
    сервера работали вполсилы. CHUNK_JOBS=1 — по одному, как раньше; auto — два, если ядер от четырёх и памяти хватает (кусок берёт ~1 ГБ)."""
    v = os.environ.get('CHUNK_JOBS', 'auto').strip()
    if v.isdigit():
        return max(1, min(4, int(v)))
    if (os.cpu_count() or 1) < 4:
        return 1
    m = mem_info()
    free = m['limit_gb'] - (m['used_gb'] or 0) if m.get('limit_gb') else None
    return 2 if free is None or free >= 2.6 else 1


# Быстрая сборка (25.12): куски по два сразу, звук (сведение и громкость, ~7 минут одним ядром) — рядом с картинкой, проверка файла и нарезка
# мест — рядом с шортсами. Выключить: у направления «Быстрая сборка» (edl.par = 0) или RENDER_PAR=0 на сервере — всё по очереди, как раньше.
RENDER_PAR = os.environ.get('RENDER_PAR', '1') != '0'
VENC = ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '21', '-pix_fmt', 'yuv420p']  # куски — одинаково, чтобы склеить без пережатия
IN1 = ['-threads', '1']  # вход-вставка: декодер в один поток — держит в памяти пару кадров, а не десяток (вставок в выпуске 30–50)
ENC = ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '21', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '160k', '-movflags', '+faststart']


def ass_time(ms):
    ms = max(0, int(ms))
    return '%d:%02d:%05.2f' % (ms // 3600000, ms % 3600000 // 60000, ms % 60000 / 1000)


SUB_FONT = 'Montserrat ExtraBold'

# ---------- мат: в звуке — писк, в субтитрах — звёздочки (edl.bleep = False — не трогать): правило — в mat.py ----------


def real_srt(text, at):
    """Субтитры для YouTube: время плана → где это место в ролике на самом деле (at — из real_time)."""
    def fix(m):
        h, mi, sec, ms = map(int, m.groups())
        t = max(0, int(round(1000.0 * at(h * 3600 + mi * 60 + sec + ms / 1000.0))))
        return '%02d:%02d:%02d,%03d' % (t // 3600000, t // 60000 % 60, t // 1000 % 60, t % 1000)
    return re.sub(r'(\d\d):(\d\d):(\d\d),(\d\d\d)', fix, str(text or ''))


def word_secs(words):
    """Слова плана ([[начало, конец, слово]] или {s, e, w}, мс) → отсортированные [(начало, конец)] в секундах."""
    out = []
    for w in words or []:
        a, b = (w[0], w[1]) if isinstance(w, (list, tuple)) and len(w) >= 2 else ((w.get('s'), w.get('e')) if isinstance(w, dict) else (None, None))
        try:
            out.append((float(a) / 1000.0, float(b) / 1000.0))
        except (TypeError, ValueError):
            continue
    return sorted(out)


def quiet_spans(ins, words, intro_s=0.0, gaps=()):
    """14.12 (задача 47, edl.stinger_quiet): под «Радаром» на оставленной паузе и под заставкой в начале микрофон ведущего молчит —
    слышно только саму заставку. Раньше под ней шёл звук паузы записи: Алекс садится, двигается, шуршит. Речь не трогаем:
    отрезок — от конца прошлого слова (+0,08 с) до начала следующего (−0,1 с), а заставка — его часть. Вклейки (gap) уже тихие.
    Вернёт [[начало, конец]] в секундах ролика."""
    ws = word_secs(words)
    res = []

    def free(a, b):   # [a, b] → шире до соседних слов, но не на слова
        prev_e = max([e for s_, e in ws if s_ < a] or [0.0])
        nxt_s = min([s_ for s_, e in ws if e > b] or [b + 0.4])
        lo, hi = max(prev_e + 0.08, a - 0.6), min(nxt_s - 0.10, b + 0.4)
        if any(s_ < hi and e > lo for s_, e in ws):   # слово внутри — не глушим этот кусок
            return None
        return [round(lo, 3), round(hi, 3)] if hi - lo >= 0.25 else None
    if intro_s > 0 and ws:
        hi = min(intro_s, ws[0][0] - 0.12)
        if hi >= 0.3:
            res.append([0.0, round(hi, 3)])
    for it in ins or []:
        if str(it.get('kind') or '') != 'stinger' or it.get('gap'):
            continue
        a = float(it.get('at_ms', 0) or 0) / 1000.0
        sp = free(a, a + max(0.5, float(it.get('dur_ms', 1700) or 1700) / 1000.0))
        if sp:
            res.append(sp)
    res.sort()
    merged = []
    for a, b in res:
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return merged


def ass_color(hx, default='E53935'):  # '#RRGGBB' → цвет ASS &HBBGGRR&
    h = str(hx or '').strip().lstrip('#')
    if not re.fullmatch(r'[0-9a-fA-F]{6}', h):
        h = default
    return '&H%s%s%s&' % (h[4:6], h[2:4], h[0:2])


def ass_txt(x):
    return str(x).replace('{', '(').replace('}', ')').replace('\\', '/')


def karaoke_lines(cue, accent, upper=False, pop=108, split_at=34, digits='&H4FD5FF&'):
    """Реплика [(начало, конец, слово)] → по строке ASS на каждое слово: оно подсвечено цветом канала и чуть «подпрыгивает»,
    цифры в остальное время — жёлтые. Длинная реплика — в две строки, перенос одинаковый для всех слов (строка не прыгает)."""
    words = [ass_txt(mask_mat(w[2])).upper() if upper else ass_txt(mask_mat(w[2])) for w in cue]
    txt, br = ' '.join(words), None
    if len(txt) > split_at and len(words) > 1:
        br = min(range(1, len(words)), key=lambda i: abs(len(' '.join(words[:i])) - len(txt) / 2))
    out = []
    for j in range(len(words)):
        line = ''
        for i, w in enumerate(words):
            if i == j:
                w = '{\\1c%s\\fscx%d\\fscy%d\\t(0,140,\\fscx100\\fscy100)}%s{\\r}' % (accent, pop, pop, w)
            elif digits and re.search(r'\d', w):
                w = '{\\1c%s}%s{\\r}' % (digits, w)
            line += ('\\N' if i == br else (' ' if i else '')) + w
        out.append(line)
    return out


def karaoke_events(cues, style, accent, upper=False, pop=108, split_at=34, zones=()):
    """zones (23.12, cap_zones) — что под субтитрами: место, цвет и перенос — по кадру, на котором слово звучит (сменился кадр посреди
    слова — строка меняется вместе с ним, посередине перехода; пока кадр тот же, строка не прыгает)."""
    ev = []
    for ci, cue in enumerate(cues):
        nxt = cues[ci + 1][0][0] if ci + 1 < len(cues) else 1e12      # 23.12: строка уходит, когда началась следующая (была видна ещё до 0,2 с поверх неё)
        end = max(cue[-1][1], cue[-1][0] + 250)
        if min(end, max(nxt, cue[0][0])) - cue[0][0] < 100:      # слово без длины перед новой фразой: строка мелькнула бы на 1–3 кадра
            continue
        zs = [dict(z, a=z['a'] + CAP_FADE, b=z['b'] - CAP_FADE) for z in zones if z['a'] < end and z['b'] > cue[0][0]]
        looks = {}
        for j, w in enumerate(cue):
            a = w[0]
            b = cue[j + 1][0] if j + 1 < len(cue) else min(max(w[1], w[0] + 250), max(nxt, a))
            if b - a < 10:      # два слова в один миг: подсветится следующее. Раньше держали 40 мс поверх него — строка на кадр двоилась
                continue
            cuts = [a] + sorted({x for z in zs for x in (z['a'], z['b']) if a + 60 < x < b - 60}) + [b]
            for n, (x, y) in enumerate(zip(cuts, cuts[1:])):
                z = next((z for z in zs if z['a'] <= (x + y) / 2 < z['b']), {})
                tone, cx, sp = z.get('tone') or '', z.get('cx'), z.get('split') or split_at
                key = (tone, 100 if n else pop, sp)      # после смены кадра слово второй раз не подпрыгивает
                if key not in looks:
                    looks[key] = karaoke_lines(cue, CAP_TONES[tone][1] if tone else accent, upper, key[1], sp, **({'digits': CAP_TONES[tone][2]} if tone else {}))
                ml, mr = (max(1, 2 * cx - W), max(1, W - 2 * cx)) if cx else (0, 0)     # поля строки: середина текста — cx
                ev.append('Dialogue: 0,%s,%s,%s,,%d,%d,0,,%s' % (ass_time(x), ass_time(y), CAP_TONES[tone][0] if tone else style, ml, mr, looks[key][j]))
    return ev


# Субтитры и вставка под ними (23.12, edl.pip_look = 2). Тон: стиль ASS, цвет звучащего слова (пусто — цвет канала), цвет цифр (пусто — как текст)
CAP_TONES = {'light': ('SubL', '&H2222C6&', ''), 'red': ('SubR', '&H4FD5FF&', ''), 'map': ('SubM', '&H2222C6&', '')}
CAP_PIP_CX = 716      # середина карточки фото, когда ведущий в окошке справа (card_geom)
CAP_ONE = 58          # знаков в одной строке под фото (реплика не длиннее 38 и ещё слово)
CAP_FADE = 200        # вставка проявляется и уходит за 0,4 с — субтитры меняются посередине


def cap_tone(path, on_map=False, box=(.175, .845, .825, .978)):
    """Фон графики под субтитрами: 'light' — светлый и ровный (буквы тёмные, без обводки), 'red' — яркий фон темы (слово жёлтым), 'map' — светлая
    карта, '' — как обычно. box — где в кадре субтитры: слева, сверху, справа, снизу, доли."""
    import numpy as np
    t = 0.0
    try:
        t = float(probe(path)['duration']) * .6
    except Exception:  # noqa — картинка
        pass
    r = subprocess.run(['ffmpeg', '-v', 'error', '-ss', '%.2f' % t, '-i', path, '-frames:v', '1', '-vf', 'scale=160:90,format=rgb24', '-f', 'rawvideo', '-'],
                       capture_output=True, timeout=30).stdout
    if len(r) < 160 * 90 * 3:
        return ''
    a = np.frombuffer(r[:160 * 90 * 3], np.uint8).reshape(90, 160, 3)[int(box[1] * 90):int(box[3] * 90), int(box[0] * 160):int(box[2] * 160)].astype(float)
    y = a @ np.array([.299, .587, .114])
    if on_map:      # светлая карта: реки и границы под буквами — тёмные буквы с белым ореолом, как подписи городов
        return 'map' if y.mean() >= 170 else ''
    if y.std() > 16:
        return ''
    m = a.reshape(-1, 3).mean(0)
    return 'light' if y.mean() >= 185 else 'red' if m[0] - max(m[1], m[2]) >= 80 and m[0] >= 150 else ''


def cap_zones(ins, edl, size=None, tone=None):
    """Где субтитрам нужно другое место или цвет: ведущий в окошке справа — строка по центру карточки (у графики — короче, в две строки),
    светлая или красная карточка — свои цвета. ins — вставки плана; size(path) → (ширина, высота), tone(path) — для проверок."""
    size = size or (lambda p: (lambda pr: (pr['width'], pr['height']))(probe(p)))
    out = []
    for it in ins:
        kind, lay = str(it.get('kind') or ''), it.get('layout', 'full_pip')
        if kind in ('chapter', 'stinger') or kind in gfx.OVERLAY_KINDS:
            continue
        at, du = grid(it.get('at_ms', 0) / 1000), max(1.0, float(it.get('dur_ms', 6000)) / 1000) + float(it.get('_hold') or 0)
        z = {'a': int(at * 1000), 'b': int((at + du) * 1000)}
        try:
            if kind in gfx.CARD_KINDS:
                if lay != 'full':
                    z['split'] = 36
                tn = (tone or cap_tone)(it['path'], kind == 'map')
                if tn:
                    z['tone'] = tn
            else:
                mw, mh = size(it['path'])
                video = os.path.splitext(it['path'])[1].lower() in VIDEO_EXT
                full = video and mw / float(mh) >= 1.5      # видео на весь кадр
                if not full and lay != 'corner':
                    z['split'] = CAP_ONE            # карточка фото стоит над одной строкой: вторая легла бы на снимок
                if lay != 'full' if full else lay not in ('corner', 'full') and edl.get('pip_docs') and (kind == 'screenshot' or edl.get('pip_mix')):
                    z['cx'] = CAP_PIP_CX
        except Exception as e:  # noqa — эта вставка: субтитры как обычно
            print('субтитры под вставкой %s — как обычно: %s' % (it.get('marker'), str(e)[:120]), flush=True)
            continue
        if len(z) > 2:
            out.append(z)
    return sorted(out, key=lambda z: z['a'])


def make_ass(words, path, accent='&H3539E5&', low=520, tone=''):
    """Субтитры шортса 9:16: по 1–3 слова крупно, активное слово — цветом канала. low — отступ снизу. tone (cap_tone) — для карточки на весь экран:
    'light' — тёмные буквы без обводки, 'red' — белые, звучащее слово жёлтым."""
    ws = [(int(w['s']), int(w['e']), str(w['w'])) for w in words if str(w.get('w') or '').strip()]
    lines, buf = [], []
    for w in ws:
        buf.append(w)
        if len(buf) >= 3 or (w[1] - buf[0][0]) > 1100 or re.search(r'[.!?…,]$', w[2]):
            lines.append(buf)
            buf = []
    if buf:
        lines.append(buf)
    head = ('[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 2\n\n[V4+ Styles]\n'
            'Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, '
            'ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n'
            'Style: Main,%s,82,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,7,2,2,60,60,%d,1\n\n'
            '[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n') % (SUB_FONT, low)
    if tone in ('light', 'red'):
        look = {'light': '&H00191512,&H000000FF,&H00FFFFFF,&H64000000,0,0,0,0,100,100,0,0,1,0,0', 'red': '&H00FFFFFF,&H000000FF,&H00101018,&H64000000,0,0,0,0,100,100,0,0,1,4,1'}[tone]
        head = head.replace('&H00FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,7,2', look).replace('Style: Main,', 'Style: %s,' % CAP_TONES[tone][0])
    ev = karaoke_events(lines, 'Main', accent, upper=True, pop=112, split_at=16, zones=[{'a': -10 ** 9, 'b': 10 ** 9, 'tone': tone}] if tone in ('light', 'red') else ())
    with open(path, 'w', encoding='utf-8') as f:
        f.write(head + '\n'.join(ev) + '\n')


def wide_cues(words):
    """Слова ([[начало, конец, слово]] в мс) → реплики длинного видео (те же правила, что у SRT в монтажном плане)."""
    ws = [(int(w[0]), int(w[1]), str(w[2])) for w in (words or []) if isinstance(w, (list, tuple)) and len(w) >= 3 and str(w[2]).strip()]
    cues, buf = [], []
    for w in ws:
        if buf and w[0] - buf[-1][1] > 1200:      # 30.12: дальше пауза или слова ушли в сцену с цитатой — строка не висит до следующего слова
            cues.append(buf)
            buf = []
        buf.append(w)
        if len(' '.join(b[2] for b in buf)) > 38 or len(buf) >= 7 or re.search(r'[.!?…]$', w[2]) or (w[1] - buf[0][0]) > 3500:
            cues.append(buf)
            buf = []
    if buf:
        cues.append(buf)
    return cues


def words_to_ass_wide(words, path, accent, shift_ms=None, span_ms=None, zones=()):
    """Субтитры длинного видео по словам ([[начало, конец, слово]] в мс): реплики как в SRT, активное слово подсвечено.
    shift_ms/span_ms (10.12, куски по склейкам записи): только реплики куска — время от его начала (shift_ms), длина span_ms."""
    cues = wide_cues(words)
    if shift_ms is not None:
        cues = [[(a - shift_ms, b - shift_ms, w) for a, b, w in c] for c in cues]
        cues = [c for c in cues if max(c[-1][1], c[-1][0] + 250) > 0 and c[0][0] < span_ms]   # видна в куске хоть часть реплики
    if not cues:
        return False
    with open(path, 'w', encoding='utf-8') as f:
        if zones and shift_ms:
            zones = [dict(z, a=z['a'] - shift_ms, b=z['b'] - shift_ms) for z in zones]
        f.write((WIDE_HEAD_Z if zones else WIDE_HEAD) + '\n'.join(karaoke_events(cues, 'Sub', accent, split_at=44, zones=zones)) + '\n')
    return True


WIDE_HEAD = ('[Script Info]\nScriptType: v4.00+\nPlayResX: 1920\nPlayResY: 1080\nWrapStyle: 2\n\n[V4+ Styles]\n'
             'Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, '
             'ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n'
             'Style: Sub,%s,52,&H00FFFFFF,&H000000FF,&H00101010,&H96000000,0,0,0,0,100,100,0,0,1,4.5,1.5,2,140,140,66,1\n\n'
             '[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n') % SUB_FONT


# те же субтитры плюс стили по фону: тёмные буквы без обводки на светлой карточке, белые с мягкой обводкой на красной, тёмные с ореолом на карте
WIDE_HEAD_Z = WIDE_HEAD.replace('\n\n[Events]', ('\nStyle: SubL,%s,52,&H00191512,&H000000FF,&H00FFFFFF,&H96000000,0,0,0,0,100,100,0,0,1,0,0,2,140,140,66,1'
                                               '\nStyle: SubR,%s,52,&H00FFFFFF,&H000000FF,&H00101018,&H96000000,0,0,0,0,100,100,0,0,1,3,1,2,140,140,66,1'
                                               '\nStyle: SubM,%s,52,&H00191512,&H000000FF,&H00FFFFFF,&H96000000,0,0,0,0,100,100,0,0,1,5,0,2,140,140,66,1') % ((SUB_FONT,) * 3)
                                + '\n\n[Events]', 1)


def srt_to_ass_wide(srt, path, shift_ms=None, span_ms=None):
    """Субтитры длинного видео (16:9): SRT из нашей расшифровки → ASS, крупно и читаемо снизу по центру. True — если есть что показать.
    shift_ms/span_ms — только реплики куска, время от его начала (как у words_to_ass_wide)."""
    blocks = re.findall(r'(\d\d:\d\d:\d\d,\d\d\d)\s*-->\s*(\d\d:\d\d:\d\d,\d\d\d)\s*\n(.+?)(?:\n\n|\Z)', srt or '', re.S)
    if shift_ms is not None:
        def ms(x):
            hh, mm, rest = x.split(':'); ss, mss = rest.split(',')
            return ((int(hh) * 60 + int(mm)) * 60 + int(ss)) * 1000 + int(mss)
        def ft(v):
            v = max(0, v)
            return '%d:%02d:%02d,%03d' % (v // 3600000, v // 60000 % 60, v // 1000 % 60, v % 1000)
        blocks = [(ft(ms(a) - shift_ms), ft(ms(b) - shift_ms), txt) for a, b, txt in blocks if ms(b) - shift_ms > 0 and ms(a) - shift_ms < span_ms]
    if not blocks:
        return False
    def t(x):
        hh, mm, rest = x.split(':'); ss, ms = rest.split(',')
        return '%d:%02d:%02d.%02d' % (int(hh), int(mm), int(ss), int(ms) // 10)
    head = WIDE_HEAD
    ev = ['Dialogue: 0,%s,%s,Sub,,0,0,0,,%s' % (t(a), t(b), mask_text(' '.join(txt.strip().splitlines())).replace('{', '(').replace('}', ')'))
          for a, b, txt in blocks]
    with open(path, 'w', encoding='utf-8') as f:
        f.write(head + '\n'.join(ev) + '\n')
    return True


HOP_GAIN = .28      # «Перелёт» в тишине между темами: тише голоса
INTRO_S, OUTRO_ANIM_S, OUTRO_EXT_S = 3.6, 1.45, 5.0  # заставка поверх первых секунд; энд-карта — 5 с после конца (минимум под конечную заставку YouTube)
CTA_S = 5.0  # плашка «лайк и подписка» поверх видео
CTA_LONG_S = 150.0  # 29.12 (задача 100): в длинном выпуске плашка — на третьей минуте. Раньше вставала на 45-й секунде, а в первую минуту и так уходят 42 зрителя из 100


def bumper_html(kind, brand, theme, title=''):
    """Заставка (intro: шторка с названием канала и темой «открывается») и энд-карта (outro: шторка «закрывается»).
    Прозрачный фон: накладывается поверх видео; оформление — тема выпуска, как у карточек."""
    e = lambda s: html.escape(str(s or ''))  # noqa
    bg, ac = gfx.hexc(brand.get('brand_color'), '#111111'), gfx.hexc(brand.get('accent_color'), '#E53935')
    th = theme if theme in GFX_THEMES else 'dark'
    T = gfx.theme(th, bg, ac)
    fg = T['fg']
    half = W // 2
    css = (f"*{{box-sizing:border-box;margin:0}}html,body{{width:{W}px;height:{H}px;overflow:hidden;background:transparent}}"
           f"body{{font-family:{gfx.FONT};color:{fg};-webkit-font-smoothing:antialiased}}"
           f".p{{position:absolute;top:0;height:{H}px;width:{half + 2}px;background:{T['page']};background-size:{W}px {H}px}}"
           f".l{{left:0;background-position:0 0}}.r{{left:{half - 2}px;background-position:-{half - 2}px 0}}"
           f".bar{{width:220px;height:10px;border-radius:5px;background:{T['acc']};transform:scaleX(0)}}"
           f"@keyframes bar{{to{{transform:scaleX(1)}}}}@keyframes up{{to{{opacity:1;transform:none}}}}@keyframes up2{{to{{opacity:.82;transform:none}}}}")
    if kind == 'intro':
        # название держится ~2,5 с (раньше пропадало через полсекунды), потом шторки расходятся
        css += (".l{animation:oL .7s cubic-bezier(.7,0,.3,1) 2.86s forwards}.r{animation:oR .7s cubic-bezier(.7,0,.3,1) 2.86s forwards}"
                "@keyframes oL{to{transform:translateX(-101%)}}@keyframes oR{to{transform:translateX(101%)}}"
                ".c{position:absolute;inset:0;padding:0 170px;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;"
                "animation:cO .3s ease 2.62s forwards}@keyframes cO{to{opacity:0;transform:scale(.97)}}"
                ".z{display:flex;flex-direction:column;align-items:center;animation:zz 2.9s linear 0s both}@keyframes zz{from{transform:scale(1)}to{transform:scale(1.045)}}"
                ".bar{transform-origin:center;animation:bar .45s cubic-bezier(.2,.8,.2,1) .05s forwards}"
                ".k{font-size:92px;font-weight:900;line-height:1.05;margin-top:34px;opacity:0;transform:translateY(34px);animation:up .45s cubic-bezier(.2,.8,.2,1) .12s forwards}"
                ".t{font-size:44px;font-weight:600;line-height:1.25;margin-top:24px;max-width:1500px;opacity:0;transform:translateY(22px);animation:up2 .45s ease .3s forwards}")
        body = "<div class=c><div class=z><div class=bar></div><div class=k>%s</div>%s</div></div>" % (
            e(brand.get('channel')), ("<div class=t>%s</div>" % e(title)) if title else '')
    else:  # outro — справа оставляем место под элементы конечной заставки YouTube
        css += (".l{transform:translateX(-101%);animation:cl .6s cubic-bezier(.7,0,.3,1) forwards}"
                ".r{transform:translateX(101%);animation:cl .6s cubic-bezier(.7,0,.3,1) forwards}@keyframes cl{to{transform:translateX(0)}}"
                ".c{position:absolute;left:150px;top:0;bottom:0;width:1000px;display:flex;flex-direction:column;justify-content:center}"
                f".e{{font-size:36px;font-weight:800;letter-spacing:.05em;text-transform:uppercase;color:{T['acc']};margin-bottom:26px;opacity:0;"
                "transform:translateY(16px);animation:up .4s ease .55s forwards}"
                ".bar{transform-origin:left center;animation:bar .45s cubic-bezier(.2,.8,.2,1) .6s forwards}"
                ".k{font-size:96px;font-weight:900;line-height:1.05;margin-top:30px;opacity:0;transform:translateY(34px);animation:up .45s cubic-bezier(.2,.8,.2,1) .65s forwards}"
                ".t{font-size:46px;font-weight:600;line-height:1.25;margin-top:26px;opacity:0;transform:translateY(22px);animation:up2 .45s ease .85s forwards}")
        body = ("<div class=c><div class=e>%s</div><div class=bar></div><div class=k>Спасибо за просмотр</div>"
                "<div class=t>Подписывайся, чтобы не пропустить новое</div></div>") % e(brand.get('channel'))
    return f"<html><head><meta charset=utf-8><style>{css}</style></head><body><div class='p l'></div><div class='p r'></div>{body}</body></html>"


# только призыв к зрителю («подпишитесь», «подписывайтесь», «ставьте лайк», «колокольчик»), а не «подписаться на группу» в рассказе
CTA_WORDS = re.compile(r'подпиш(?:ись|итесь)|подписыва(?:йся|йтесь)|лайк|колокольчик|subscribe', re.I)


def srt_blocks(srt):
    """SRT → [(начало, конец, текст)] в секундах (время смонтированного ролика)."""
    def sec(x):
        hh, mm, rest = x.split(':')
        ss, ms = rest.split(',')
        return int(hh) * 3600 + int(mm) * 60 + int(ss) + int(ms) / 1000.0
    return [(sec(a), sec(b), txt) for a, b, txt in
            re.findall(r'(\d\d:\d\d:\d\d,\d\d\d)\s*-->\s*(\d\d:\d\d:\d\d,\d\d\d)\s*\n(.+?)(?:\n\n|\Z)', srt or '', re.S)]


def cta_time(srt, ins, total, intro_s):
    """Когда показать плашку «лайк и подписка»: где ведущий сам зовёт подписаться, иначе — в первую паузу между вставками
    после вступления. Плашка ложится на ведущего, не на вставку. None — ролик слишком короткий."""
    if total < 40:
        return None
    busy = [(i.get('at_ms', 0) / 1000.0 - 0.5, (i.get('at_ms', 0) + i.get('dur_ms', 0)) / 1000.0 + 0.5) for i in ins]
    lo, hi = intro_s + 4.0, total - CTA_S - 6.0
    free = lambda t: lo <= t <= hi and all(t + CTA_S <= a or t >= b for a, b in busy)  # noqa: E731
    for a, _b, txt in srt_blocks(srt):
        if CTA_WORDS.search(txt):
            for t in (a, a + 1.0, a - 1.0, a + 2.0):
                if free(t):
                    return round(t, 2)
    for start in (max(lo, CTA_LONG_S if total >= 480 else min(45.0, total * 0.22)), lo):
        t = start
        while t <= hi:
            if free(t):
                return round(t, 2)
            t += 0.5
    return None


SHORT_LOOK_V = 'v3'      # вид шортса со вставками: поменялся — готовые шортсы при пересборке не берутся
CARD_R, CARD_M = 30, 64  # карточка фото/вертикального видео: радиус скругления и поле под тень (px при 1080p)


PIP_W = 520                      # окошко ведущего в углу (ширина), отступ от края — 40
PIP_ROOM = PIP_W + 40 + 40       # с окошком карточка-документ уходит левее: справа место под окошко


PIP2_W, PIP2_H, PIP2_R, PIP2_M, PIP2_PAD = 468, 312, 24, 44, 40   # окошко 23.12 (edl.pip_look = 2): размер, скругление, поле под тень, отступ от края
SAFE_TOP, SAFE_BOT = 44, 940     # карточка вставки стоит выше строки субтитров (её верх — около 955)


def short_items(ins, rng, keep, gaps):
    """23.12 «Вставки в шортсах»: вставки длинного, которые попали в шортс, — {t, d: секунды шортса, kind, path, source, v}, и запас —
    фото и видео того же сюжета (от заставки главы до шортса), которых в шортсе нет. rng — куски записи шортса, секунды записи."""
    lo, hi = rng[0][0], rng[-1][1]

    def loc(r):
        acc = 0.0
        for a, b in rng:
            if r <= a:
                return acc
            if r <= b:
                return acc + r - a
            acc += b - a
        return acc
    out, story, seen = [], [], set()
    for it in sorted(ins, key=lambda x: float(x.get('at_ms', 0))):
        kind = str(it.get('kind') or '')
        at, du = float(it.get('at_ms', 0)) / 1000, float(it.get('dur_ms', 0)) / 1000
        r0, r1 = (out_to_raw(ungapped(x, gaps), keep) for x in (at, at + du))
        if kind == 'chapter':
            if r0 < lo + 2.0:          # начался новый сюжет: прежние картинки уже не про него
                story = []
            continue
        if kind == 'stinger' or kind in gfx.OVERLAY_KINDS or not os.path.isfile(str(it.get('path') or '')):
            continue
        x = {'kind': kind, 'path': it['path'], 'source': str(it.get('badge') or ''), 'v': it.get('v') or {}, 'marker': str(it.get('marker') or '')}
        if r1 > lo + 1.0 and r0 < hi - 1.0:
            t0, t1 = loc(max(r0, lo)), loc(min(r1, hi))
            if t1 - t0 >= 1.5 and it['path'] not in seen:
                seen.add(it['path'])
                out.append(dict(x, t=round(t0, 3), d=round(t1 - t0, 3)))
        elif r0 < lo and kind == 'source_media':
            story.append(x)
    pool = []
    for x in reversed(story):          # ближайшие к шортсу — первыми, каждая один раз
        if x['path'] not in seen:
            seen.add(x['path'])
            pool.append(x)
    return out, sorted(pool, key=lambda x: os.path.splitext(x['path'])[1].lower() not in VIDEO_EXT)


def short_card(it, folder, preset, i):
    """Цитата, цифра и пост длинного — карточкой 9:16 с тем же текстом (it['v'] — слова карточки из сценария). Нет слов — None."""
    v, k = it.get('v') or {}, it['kind']
    if k == 'quote' and v.get('quote'):
        d = {'text': v['quote'], 'author': v.get('label') or '', 'note': gfx.tr_note(v)}
    elif k == 'number' and v.get('number'):
        d = {'value': v['number'], 'label': v.get('label') or ''}
    elif k == 'post' and v.get('post_text'):
        d = {'channel': v.get('channel') or v.get('source') or 'Telegram', 'text': gfx.whole(v['post_text'], 340), 'when': gfx.nice_date(v.get('date'))}
    else:
        return None
    return vertical.card_png(os.path.join(folder, 'card_%d.png' % i), preset, k, d)


def short_vertical(name, items, pool, words, face, base, assf, out, accent=None):
    """Шортс со вставками: base — готовый кусок ведущего (широкий кадр, звук собран) → 9:16 вертикальным движком (шаблоны коротких новостей).
    Субтитры — прежние (assf). → путь ролика и что вышло."""
    work = os.path.join(out, name + '_v')
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work, exist_ok=True)
    try:
        pre = vertical._merge(vertical.load_preset(None), vertical.SHORT_LOOK)
        if re.fullmatch(r'#[0-9a-fA-F]{6}', str(accent or '')):
            pre['style']['accent'] = accent
        for i, it in enumerate(items):
            it['card'] = short_card(it, work, pre, i)
        for it in items + pool:
            pr = probe(it['path'])
            it['info'] = {'w': pr.get('width') or 0, 'h': pr.get('height') or 0, 'duration': pr.get('duration') or 0}
        ws = [[int(w['s']) / 1000.0, int(w['e']) / 1000.0, str(w['w'])] for w in words if str(w.get('w') or '').strip()]
        total = float(probe(base)['duration'])
        plan = vertical.short_plan(ws, items, total, pre, pool)
        by = {}      # 23.12: на светлой карточке — тёмные буквы, на красной — звучащее слово жёлтым
        for sg in plan['segments']:
            pc = (sg.get('insert') or {}).get('path')
            tn = cap_tone(pc, box=(.12, (vertical.SHORT_SUBS - 190) / 1920., .88, vertical.SHORT_SUBS / 1920.)) if sg.get('layout') == 'card' and pc else ''
            if tn:
                sg['tone'] = tn
                if tn not in by:
                    by[tn] = os.path.join(work, 'subs_%s.ass' % tn)
                    make_ass(words, by[tn], ass_color(accent), 1920 - vertical.SHORT_SUBS, tn)
        moved = 0
        try:
            bp = probe(base)
            moved = vertical.seg_faces(plan['segments'], base, face, plan['preset']['layouts'], (bp['width'], bp['height']))
        except Exception as e:  # noqa — кадр один на весь шортс, как раньше
            print('шортс %s: лицо по планам не посмотрелось — %s' % (name, str(e)[:200]), flush=True)
        plan.update(host_cut=base, wide=True, face=face, ass=assf, ass_by=by, audio='host')
        dst = os.path.join(out, name + '.v.mp4')
        r = vertical.render(plan, work, dst)
        return dst, {'inserts': len(plan['used']), 'segments': r['segments'], 'secs': r['seconds'], 'faces': moved, 'host_share': r['check']['stats'].get('host_share')}
    finally:
        shutil.rmtree(work, ignore_errors=True)


def host_face(raw, out):
    """Где лицо ведущего на записи — один раз на запись (out/host_face.json). Нет лица — None."""
    st = os.stat(raw)
    key, p = '%d-%d' % (st.st_size, int(st.st_mtime)), os.path.join(out, 'host_face.json')
    try:
        with open(p, encoding='utf-8') as f:
            j = json.load(f)
        if j.get('key') == key:
            return j.get('face')
    except (OSError, ValueError):
        pass
    face = vertical.detect_face(raw, 9, (960, 540))
    with open(p, 'w', encoding='utf-8') as f:
        json.dump({'key': key, 'face': face}, f)
    return face


def pip_crop(face):
    """Кусок записи для окошка (23.12): лицо крупнее и по центру, глаза — на 42 % высоты. face — vertical.detect_face(запись).
    Лица не нашли (или в кадре экран) — None: в окошке весь кадр, как раньше. → (ширина, высота, x, y) в точках кадра W×H."""
    try:
        fh = float(face['fh'])
        if not .05 <= fh <= .6:
            return None
        h = min(.86, max(.38, fh / .46))
        w = h * H * PIP2_W / float(PIP2_H) / W
        x, y = min(1 - w, max(0.0, face['cx'] - w / 2)), min(1 - h, max(0.0, face['ey'] - h * .42))
        return tuple(int(v) // 2 * 2 for v in (w * W, h * H, x * W, y * H))
    except (TypeError, KeyError, ValueError):
        return None


def pip_assets(folder):
    """Окошко ведущего 23.12: маска скругления и мягкая тень с тонкой светлой обводкой — PNG."""
    from PIL import Image, ImageDraw, ImageFilter
    w, h, m, r, ss = PIP2_W, PIP2_H, PIP2_M, PIP2_R, 4
    mask = Image.new('L', (w * ss, h * ss), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w * ss - 1, h * ss - 1], radius=r * ss, fill=255)
    mp = os.path.join(folder, 'pip_mask.png')
    mask.resize((w, h), Image.LANCZOS).save(mp)
    a = Image.new('L', (w + 2 * m, h + 2 * m), 0)
    ImageDraw.Draw(a).rounded_rectangle([m, m + 10, m + w, m + h + 10], radius=r, fill=150)
    a = a.filter(ImageFilter.GaussianBlur(18))
    fr = Image.new('RGBA', a.size, (0, 0, 0, 0))
    fr.putalpha(a)
    ring = Image.new('L', (a.width * ss, a.height * ss), 0)
    ImageDraw.Draw(ring).rounded_rectangle([(m - 3) * ss, (m - 3) * ss, (m + w + 3) * ss - 1, (m + h + 3) * ss - 1], radius=(r + 3) * ss, fill=235)
    fr.paste(Image.new('RGBA', a.size, (245, 245, 245, 255)), (0, 0), ring.resize(a.size, Image.LANCZOS))
    fp = os.path.join(folder, 'pip_frame.png')
    fr.save(fp)
    return mp, fp


JOIN_MS = 600   # между вставками меньше — ведущий только мелькнёт


def join_inserts(ins):
    """23.12 (edl.pip_look = 2): между соседними вставками план оставляет 0,3 с, и ведущий успевал мелькнуть. Теперь первая не гаснет, а держится
    (_hold, секунды), пока вторая не проявится поверх неё. Надписи, карточка в углу и «Радар» — как были; время самих вставок не меняется."""
    full = lambda it: str(it.get('kind') or '') not in gfx.OVERLAY_KINDS and it.get('kind') != 'stinger' and it.get('layout') != 'corner'  # noqa: E731
    out = list(ins)
    row = sorted((i for i, it in enumerate(ins) if full(it)), key=lambda i: float(ins[i].get('at_ms', 0)))
    for i, j in zip(row, row[1:]):
        p, q = ins[i], ins[j]
        room = float(q.get('at_ms', 0)) - float(p.get('at_ms', 0)) - max(1000.0, float(p.get('dur_ms', 6000)))
        if i < j and 0 <= room <= JOIN_MS:      # i < j: вторая рисуется поверх первой
            out[i] = dict(p, _hold=round((room + min(400.0, float(q.get('dur_ms', 6000)) / 2)) / 1000, 3))
    return out


def pip_slide(spans, base):
    """Высота окошка по времени: въезжает снизу за 0,38 с и так же уходит. Вставки вплотную — между ними окошко не дёргается."""
    t = []
    for i, (a, b) in enumerate(spans):
        far = lambda x, y: x is None or y is None or y - x >= .6  # noqa: E731
        inn = far(spans[i - 1][1] if i else None, a)
        out_ = far(b, spans[i + 1][0] if i + 1 < len(spans) else None)
        p = []
        if inn:
            p.append('pow(max(0,1-(t-%.3f)/0.38),3)' % a)
        if out_:
            p.append('pow(max(0,(t-%.3f)/0.30),2)' % (b - .30))
        if p:
            t.append('between(t,%.3f,%.3f)*(%s)' % (a, b, '+'.join(p)))
    return '%d+%d*(%s)' % (base, PIP2_H + PIP2_PAD + PIP2_M, '+'.join(t)) if t else str(base)


def card_geom(w, h, pip=False, room=0):
    """Размер и место карточки: вписываем в 80% кадра с сохранением пропорций (вертикальное видео — узкая карточка по центру).
    pip — справа внизу будет окошко ведущего: карточка вписывается в поле левее него (как «документ + ведущий» в новостях)."""
    a = (w / float(h)) if (w and h) else 16 / 9.0
    if pip:
        left = 60
        maxw, maxh = W - left - (room or PIP_ROOM), min(int(H * 0.86), SAFE_BOT - SAFE_TOP)
    else:
        maxw, maxh = int(W * 0.80), int(H * 0.80)
    cw, ch = (maxw, maxw / a) if a >= maxw / float(maxh) else (maxh * a, maxh)
    cw, ch = max(64, int(cw) // 2 * 2), max(64, int(ch) // 2 * 2)
    cy = int(min((H - ch) / 2.0, SAFE_BOT - ch)) // 2 * 2      # 23.12: высокая карточка не ложится на субтитры
    if pip:
        return cw, ch, int(left + (maxw - cw) / 2) // 2 * 2, cy
    return cw, ch, (W - cw) // 2, cy


CORNER_W, CORNER_HMAX, CORNER_PAD = 0.34, 0.50, 48   # 18.12 вставка в углу: ширина — 34 % кадра, высота — до 50 %, поле — 48 px (1080p)


def corner_geom(w, h):
    """18.12 «Ведущий крупно, вставка в углу» (fx_corner, как у Наки): карточка справа сверху — ширина ~34 % кадра (652 px при 1080p),
    высота до половины кадра; ведущий остаётся на весь кадр (без размытого фона и без окошка)."""
    a = (w / float(h)) if (w and h) else 16 / 9.0
    maxw, maxh = int(W * CORNER_W), int(H * CORNER_HMAX)
    cw, ch = (maxw, maxw / a) if a >= maxw / float(maxh) else (maxh * a, maxh)
    cw, ch = max(64, int(cw) // 2 * 2), max(64, int(ch) // 2 * 2)
    return cw, ch, (W - CORNER_PAD - cw) // 2 * 2, CORNER_PAD


def card_assets(folder, k, cw, ch):
    """Маска скругления и мягкая тень с тонкой светлой обводкой — PNG для монтажа."""
    from PIL import Image, ImageDraw, ImageFilter
    m = CARD_M
    mask = Image.new('L', (cw, ch), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, cw - 1, ch - 1], radius=CARD_R, fill=255)
    mp = os.path.join(folder, 'card_mask_%d.png' % k)
    mask.save(mp)
    a = Image.new('L', (cw + 2 * m, ch + 2 * m), 0)
    ImageDraw.Draw(a).rounded_rectangle([m, m + 18, m + cw, m + ch + 18], radius=CARD_R, fill=175)
    a = a.filter(ImageFilter.GaussianBlur(30))
    sh_img = Image.new('RGBA', a.size, (0, 0, 0, 0))
    sh_img.putalpha(a)
    ring = Image.new('L', a.size, 0)
    ImageDraw.Draw(ring).rounded_rectangle([m - 2, m - 2, m + cw + 1, m + ch + 1], radius=CARD_R + 2, outline=80, width=2)
    sh_img.paste(Image.new('RGBA', a.size, (255, 255, 255, 255)), (0, 0), ring)
    sp = os.path.join(folder, 'card_shadow_%d.png' % k)
    sh_img.save(sp)
    return mp, sp


def badge_png(folder, k, text, maxw):
    """Подпись вставки («Источник: …») плашкой канала (23.12): Montserrat, скруглённая, тёмная — вместо серого прямоугольника drawtext.
    Не помещается — сначала без слова «Источник:», потом с многоточием. Не вышло — None (будет прежняя подпись)."""
    try:
        from PIL import Image, ImageDraw
        ss, h, padx = 2, 46, 18
        f = vertical.pil_font(25 * ss, 'semi')
        dr = ImageDraw.Draw(Image.new('L', (8, 8)))
        wide = lambda t: dr.textlength(t, font=f) / ss + 2 * padx  # noqa: E731
        t = re.sub(r'\s+', ' ', str(text or '')).strip()[:90]
        if wide(t) > maxw:
            t = re.sub(r'^Источник:\s*', '', t)
        while wide(t) > maxw and len(t) > 6:
            t = t.rstrip('…')[:-1].rstrip() + '…'
        w = int(wide(t)) + 1
        im = Image.new('RGBA', (w * ss, h * ss), (0, 0, 0, 0))
        dr = ImageDraw.Draw(im)
        dr.rounded_rectangle((0, 0, w * ss - 1, h * ss - 1), radius=11 * ss, fill=(15, 17, 20, 205))
        dr.text((padx * ss, h * ss // 2 - 1), t, font=f, fill=(255, 255, 255, 240), anchor='lm')
        p = os.path.join(folder, 'badge_%d.png' % k)
        im.resize((w, h), Image.LANCZOS).save(p)
        return p, w, h
    except Exception as e:  # noqa
        print('плашка источника не нарисовалась, ставлю прежнюю подпись:', str(e)[:200], flush=True)
        return None


def card_bg(raw, rt, path, color):
    """Фон карточки: кадр записи в этот момент, сильно размытый и притемнённый (видно, что ведущий «за» карточкой)."""
    vf = ("scale=%d:%d:force_original_aspect_ratio=decrease,pad=%d:%d:(ow-iw)/2:(oh-ih)/2:color=black,"
          "scale=480:270,boxblur=10:3,scale=%d:%d,eq=brightness=-0.12:saturation=0.6,vignette=PI/4.5") % (W, H, W, H, W, H)
    try:
        sh(['ffmpeg', '-y', '-v', 'error', '-ss', '%.3f' % max(0.0, rt), '-i', raw, '-frames:v', '1', '-vf', vf, '-q:v', '3', path], timeout=120)
        if os.path.getsize(path) > 0:
            return path
    except Exception as e:
        print('фон карточки из записи не вышел, беру цвет канала:', e, flush=True)
    sh(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=%s:s=%dx%d' % (color, W, H), '-frames:v', '1', path])
    return path


def chapter_bg(raw, rt, seconds, path, color):
    """Фон заставки главы: этот кусок записи, размытый и затонированный в цвет канала, — короткий ролик 1080p."""
    vf = ("fps=%d,scale=480:270:force_original_aspect_ratio=decrease,pad=480:270:(ow-iw)/2:(oh-ih)/2:color=black,boxblur=6:2,"
          "scale=%d:%d,eq=brightness=-0.10:saturation=0.40,drawbox=x=0:y=0:w=iw:h=ih:color=%s@0.45:t=fill,vignette=PI/4.5,format=yuv420p"
          % (FPS, W, H, color))
    sh(['ffmpeg', '-y', '-v', 'error', '-ss', '%.3f' % max(0.0, rt), '-t', '%.3f' % seconds, '-i', raw, '-an', '-vf', vf,
        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-g', '30', path], timeout=300)
    if not os.path.isfile(path) or os.path.getsize(path) < 1000:
        raise RuntimeError('пустой фон')
    return path


def render_frames(jobs):
    """[(html, секунд, папка)] → прозрачные PNG-кадры 30 к/с. Время анимации ставим на каждый кадр сами — результат стабильный.
    Работает в потоке рендера (без asyncio), отдельный браузер на время сборки."""
    from playwright.sync_api import sync_playwright
    pats = []
    with sync_playwright() as p:
        br = p.chromium.launch(args=['--no-sandbox', '--disable-dev-shm-usage'])
        try:
            for page_html, seconds, folder in jobs:
                shutil.rmtree(folder, ignore_errors=True)
                os.makedirs(folder, exist_ok=True)
                pg = br.new_page(viewport={'width': W, 'height': H})
                pg.route('**/*', lambda route: route.abort())  # оформление собирается без интернета
                pg.set_content(page_html, wait_until='load')
                pg.evaluate('document.body.getBoundingClientRect(); document.getAnimations().forEach(a => a.pause())')
                for i in range(max(1, int(round(seconds * FPS)))):
                    pg.evaluate('t => document.getAnimations().forEach(a => { a.currentTime = t; })', i * 1000.0 / FPS)
                    pg.screenshot(path=os.path.join(folder, 'f_%04d.png' % i), omit_background=True)
                pg.close()
                # браузер пишет непрозрачные кадры как RGB, прозрачные — как RGBA; смену формата посреди потока ffmpeg
                # в общем графе принимает за конец заставки. Собираем кадры в один ролик с альфой единого формата.
                mov = folder + '.mov'
                sh(['ffmpeg', '-y', '-v', 'error', '-framerate', str(FPS), '-i', os.path.join(folder, 'f_%04d.png'),
                    '-vf', 'format=rgba', '-c:v', 'png', mov], timeout=600)
                shutil.rmtree(folder, ignore_errors=True)
                pats.append(mov)
        finally:
            br.close()
    return pats


def cache_dir(sub, days=3):
    """10.12: общий кэш оформления (MEDIA/_cache/<sub>): файлы, которых не трогали дольше days дней, убираются."""
    cd = os.path.join(MEDIA, '_cache', sub)
    os.makedirs(cd, exist_ok=True)
    now = time.time()
    for f in os.listdir(cd):
        try:
            if now - os.path.getmtime(os.path.join(cd, f)) > days * 86400:
                os.remove(os.path.join(cd, f))
        except OSError:
            pass
    return cd


def take_file(src, dst):
    """Жёсткая ссылка src → dst (не вышла — копия); время src обновляем, чтобы кэш его не убрал."""
    if os.path.exists(dst):
        os.remove(dst)
    try:
        os.link(src, dst)
    except OSError:
        shutil.copyfile(src, dst)
    try:
        os.utime(src)
    except OSError:
        pass


def render_frames_cached(jobs):
    """10.12 (куски по склейкам записи): как render_frames, но оформление с тем же HTML и длиной берётся готовым из кэша —
    быстрее (браузер не нужен) и байт в байт то же, поэтому куски с заставкой, плашкой и энд-картой тоже берутся готовыми."""
    cd = cache_dir('ov')
    res, todo = [None] * len(jobs), []
    for i, (page_html, seconds, folder) in enumerate(jobs):
        cp = os.path.join(cd, hashlib.sha1(('ov1|%.3f|%s' % (seconds, page_html)).encode('utf-8')).hexdigest()[:24] + '.mov')
        if os.path.isfile(cp):
            try:
                take_file(cp, folder + '.mov')
                res[i] = folder + '.mov'
                continue
            except OSError as e:
                print('оформление из кэша не взялось, рисую:', e, flush=True)
        todo.append((i, page_html, seconds, folder, cp))
    if todo:
        for (i, _, _, _, cp), mov in zip(todo, render_frames([(h, sec, f) for _, h, sec, f, _ in todo])):
            res[i] = mov
            try:
                take_file(mov, cp + '.part')
                os.replace(cp + '.part', cp)
            except OSError as e:
                print('оформление в кэш не легло:', e, flush=True)
    return res


# ---------- вклейки (05.12, «Радар» без паузы): edl.gaps = [{at_ms: где в ролике БЕЗ вклеек, dur_ms}] ----------
# В ленту на границе тем вклеивается чёрный кусок с тишиной, поверх него К5 ставит вставку «Радар» (kind stinger).
# Все времена плана (вставки, слова, субтитры) К5 уже считает с вклейками; здесь вклейки вставляются в картинку и звук.
def gap_list(edl):
    out = []
    for g in (edl.get('gaps') or []):
        try:
            h, n = grid(float(g['at_ms']) / 1000.0), int(round(float(g['dur_ms']) / 1000.0 * FPS))
        except (KeyError, TypeError, ValueError):
            continue
        if n > 0 and h >= 0:
            out.append((h, n / float(FPS)))
    return sorted(out)


def gap_ms_map(edl):
    """10.12: вклейка (время на сетке кадров, как в gap_list) → её время в плане, мс. Для кусков по склейкам записи:
    место вклейки в куске считается от мс плана — тогда сдвиг из-за правок раньше не меняет граф куска."""
    res = {}
    for g in (edl.get('gaps') or []):
        try:
            res[grid(float(g['at_ms']) / 1000.0)] = int(round(float(g['at_ms'])))
        except (KeyError, TypeError, ValueError):
            continue
    return res


def gapped(t, gaps):
    """Время ролика без вклеек → время в готовом ролике."""
    return t + sum(d for h, d in gaps if h <= t + 1e-6)


def ungapped(t, gaps):
    """Время в готовом ролике → время без вклеек (внутри вклейки — её начало)."""
    acc = 0.0
    for h, d in gaps:
        gs = h + acc
        if t < gs:
            break
        if t < gs + d:
            return h
        acc += d
    return t - acc


def gap_video(src, dst, local, fl, pre='g'):
    """Вклеить чёрные куски в видеопоток src (время от 0, кадры подряд): local = [(с какой секунды, длина)]."""
    if not local:
        fl.append('[%s]null[%s]' % (src, dst))
        return
    parts, prev = [], 0
    for h, d in local:
        hf = int(round(h * FPS))
        if hf > prev:
            parts.append(('trim', prev, hf))
        parts.append(('gap', int(round(d * FPS)), 0))
        prev = max(prev, hf)
    parts.append(('trim', prev, None))
    nt = sum(1 for p in parts if p[0] == 'trim')
    fl.append('[%s]split=%d%s' % (src, nt, ''.join('[%ss%d]' % (pre, i) for i in range(nt))) if nt > 1 else '[%s]null[%ss0]' % (src, pre))
    labels, ti = [], 0
    for i, (k, a, b) in enumerate(parts):
        lab = '%sp%d' % (pre, i)
        if k == 'trim':
            fl.append('[%ss%d]trim=start_frame=%d%s,setpts=PTS-STARTPTS[%s]' % (pre, ti, a, (':end_frame=%d' % b) if b is not None else '', lab))
            ti += 1
        else:
            fl.append('color=c=black:s=%dx%d:r=%d:d=%.4f,format=yuv420p,setsar=1[%s]' % (W, H, FPS, a / float(FPS), lab))
        labels.append(lab)
    fl.append('%sconcat=n=%d:v=1:a=0,setpts=N/%d/TB[%s]' % (''.join('[%s]' % l for l in labels), len(labels), FPS, dst))


def gap_audio(src, dst, gaps, fl, pre='ga'):
    """Вклеить тишину в звук src (48 кГц, время от 0)."""
    if not gaps:
        fl.append('[%s]anull[%s]' % (src, dst))
        return
    fl.append('[%s]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[%sf]' % (src, pre))
    parts, prev = [], 0
    for h, d in gaps:
        hs = int(round(h * 48000))
        if hs > prev:
            parts.append(('trim', prev, hs))
        parts.append(('gap', int(round(d * 48000)), 0))
        prev = max(prev, hs)
    parts.append(('trim', prev, None))
    nt = sum(1 for p in parts if p[0] == 'trim')
    fl.append('[%sf]asplit=%d%s' % (pre, nt, ''.join('[%ss%d]' % (pre, i) for i in range(nt))) if nt > 1 else '[%sf]anull[%ss0]' % (pre, pre))
    labels, ti = [], 0
    for i, (k, a, b) in enumerate(parts):
        lab = '%sp%d' % (pre, i)
        if k == 'trim':
            fl.append('[%ss%d]atrim=start_sample=%d%s,asetpts=PTS-STARTPTS[%s]' % (pre, ti, a, (':end_sample=%d' % b) if b is not None else '', lab))
            ti += 1
        else:
            fl.append('anullsrc=r=48000:cl=stereo,atrim=end_sample=%d,aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[%s]' % (a, lab))
        labels.append(lab)
    fl.append('%sconcat=n=%d:v=0:a=1[%s]' % (''.join('[%s]' % l for l in labels), len(labels), dst))


def strip_gaps(edl):
    """Запасной ход: монтаж с вклейками не собрался — убрать вклейки, а времена плана вернуть как без них."""
    gaps = gap_list(edl)
    if not gaps:
        return edl
    e = dict(edl)
    e.pop('gaps', None)
    ins = []
    for i in (edl.get('inserts') or []):
        if i.get('gap'):
            continue
        a = ungapped(float(i.get('at_ms', 0)) / 1000.0, gaps)
        ins.append(dict(i, at_ms=int(round(a * 1000))))
    e['inserts'] = ins
    e['words'] = [dict(w, s=int(round(ungapped(w['s'] / 1000.0, gaps) * 1000)), e=int(round(ungapped(w['e'] / 1000.0, gaps) * 1000)))
                  for w in (edl.get('words') or []) if isinstance(w, dict) and 's' in w and 'e' in w]

    def fix(m):
        t = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3)) + int(m.group(4)) / 1000.0
        u = ungapped(t, gaps)
        return '%02d:%02d:%02d,%03d' % (int(u // 3600), int(u % 3600 // 60), int(u % 60), int(round((u - int(u)) * 1000)) % 1000)
    e['srt'] = re.sub(r'(\d\d):(\d\d):(\d\d),(\d\d\d)', fix, str(edl.get('srt') or ''))
    if edl.get('duration_ms'):
        e['duration_ms'] = int(edl['duration_ms']) - int(round(sum(d for _, d in gaps) * 1000))
    return e


def out_to_raw(t, keep):
    """Время в смонтированном ролике → время в исходной записи (по оставленным кускам)."""
    acc = 0.0
    for k in keep:
        a, b, sp = seg(k)
        if t <= acc + (b - a) / sp:
            return a + (t - acc) * sp
        acc += (b - a) / sp
    return keep[-1][1] if keep else t


# ---------- звуки монтажа: синтез (без чужих файлов) и дорожка под весь ролик ----------
SR = 48000
_SFX = {}


def sfx_bank():
    """Короткие звуки монтажа, синтезированные кодом: «вжух» (шум с бегущим фильтром, слева направо), «поп», щелчок мыши, колокольчик."""
    if _SFX or np is None:
        return _SFX
    rng = np.random.default_rng(11)

    def lp(x, cut):  # однополюсный ФНЧ с частотой среза, меняющейся во времени
        al = np.broadcast_to(1.0 - np.exp(-2 * np.pi * np.asarray(cut, float) / SR), x.shape)
        y, acc = np.empty_like(x), 0.0
        for i in range(len(x)):
            acc += al[i] * (x[i] - acc)
            y[i] = acc
        return y
    n = int(.55 * SR)
    u = np.arange(n) / (n - 1)
    nz = rng.standard_normal(n)
    x = (lp(nz, 300 + 3600 * np.sin(np.pi * np.clip(u / .8, 0, 1)) ** 2) - lp(nz, 140)) \
        * np.where(u < .6, (u / .6) ** 2, ((1 - u) / .4) ** 1.6)
    _SFX['whoosh'] = np.stack([x * np.cos(u * np.pi / 2), x * np.sin(u * np.pi / 2)], 1)
    _SFX['whoosh_out'] = np.ascontiguousarray(_SFX['whoosh'][::-1, ::-1])   # уход вставки: тот же звук наоборот, справа налево
    t = np.arange(int(.12 * SR)) / SR
    x = np.sin(2 * np.pi * np.cumsum(380 + 900 * np.exp(-t / .018)) / SR) * np.exp(-t / .035) * np.minimum(1, t / .002)
    _SFX['pop'] = np.stack([x, x], 1)
    t = np.arange(int(.04 * SR)) / SR
    x = rng.standard_normal(len(t)) * np.exp(-t / .0015) * .6 + np.sin(2 * np.pi * 3200 * t) * np.exp(-t / .006)
    _SFX['click'] = np.stack([x, x], 1)
    t = np.arange(int(1.3 * SR)) / SR
    x = sum(a * np.sin(2 * np.pi * 1568 * r * t) * np.exp(-t / dd) for r, a, dd in ((1, 1, .55), (2.0, .35, .3), (2.76, .25, .18), (5.4, .1, .08)))
    x = x * np.minimum(1, t / .003)
    _SFX['ding'] = np.stack([x, x], 1)
    for k_, f_ in ((1, 1250.0), (2, 1500.0), (3, 1000.0)):   # «Радар» (05.12): писк луча на трёх точках
        t = np.arange(int(.5 * SR)) / SR
        x = sum(a * np.sin(2 * np.pi * f_ * r * t) for r, a in ((1, 1), (2, .25), (3.01, .1))) * np.exp(-t / .16) * np.minimum(1, t / .002)
        _SFX['ping%d' % k_] = np.stack([x, x], 1)
    for k in _SFX:
        _SFX[k] = (_SFX[k] / (np.abs(_SFX[k]).max() + 1e-9)).astype(np.float32)
    return _SFX


def write_sfx(events, length, path):
    """[(секунда, звук, громкость)] → стерео WAV длиной length секунд; пишется кусками, память не растёт с длиной ролика."""
    import wave
    bank = sfx_bank()
    ev = sorted(((max(0.0, float(t)), bank[n] if isinstance(n, str) else n, float(g)) for t, n, g in events
                 if (not isinstance(n, str) or n in bank) and 0 <= t < length), key=lambda x: x[0])
    if not ev:
        return False
    total = int(length * SR)
    with wave.open(path, 'wb') as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        for b0 in range(0, total, SR * 10):
            b1 = min(total, b0 + SR * 10)
            buf = np.zeros((b1 - b0, 2), np.float32)
            for t, smp, g in ev:
                s0 = int(t * SR)
                if s0 < b1 and s0 + len(smp) > b0:
                    a, b = max(b0, s0), min(b1, s0 + len(smp))
                    buf[a - b0:b - b0] += smp[a - s0:b - s0] * g
            wf.writeframes((np.clip(buf, -1, 1) * 32767).astype('<i2').tobytes())
    return True


# ---------- наезды: запись камеры — «смена плана» на склейках, запись экрана — приближение к месту действия ----------
def raw_to_out(t, keep):
    acc = 0.0
    for k in keep:
        a, b, sp = seg(k)
        if t < a:
            return None
        if t <= b:
            return acc + (t - a) / sp
        acc += (b - a) / sp
    return None


def gray_frames(raw, fps, w, h, ss=None, n=None, timeout=1800):
    cmd = ['ffmpeg', '-v', 'error'] + (['-ss', '%.2f' % ss] if ss is not None else []) + ['-i', raw] + (['-frames:v', str(n)] if n else [])
    cmd += ['-vf', ('fps=%g,' % fps if fps else '') + 'scale=%d:%d,format=gray' % (w, h), '-f', 'rawvideo', '-']
    a = np.frombuffer(subprocess.run(cmd, capture_output=True, timeout=timeout).stdout, np.uint8)
    k = len(a) // (w * h)
    return a[:k * w * h].reshape(k, h, w)


def share_src(raw):
    """Для «экран или камера» берём оригинал записи, если он есть: лёгкая копия 1080p глаже (сжатие съедает шум),
    и стена за ведущим в ней выглядит «ровной» — камера тогда не похожа ни на камеру, ни на экран, и наездов нет."""
    orig = os.path.join(os.path.dirname(raw), 'orig.mp4')
    return orig if os.path.isfile(orig) else raw


def screen_share(raw, dur):
    """Доля ровных блоков 8×8 в кадре: у записи экрана много ровных областей (> 0.25), у камеры — почти нет (< 0.08)."""
    vals = []
    for k in range(7):
        f = gray_frames(raw, None, 960, 540, ss=dur * (k + .5) / 7, n=1, timeout=90)
        if len(f):
            b = f[0][:536].astype(np.int16).reshape(67, 8, 120, 8).swapaxes(1, 2).reshape(-1, 64)
            vals.append(float(((b.max(1) - b.min(1)) <= 1).mean()))
    return float(np.median(vals)) if vals else None


def cut_zooms(keep, intro_s):
    """Камера: на заметных склейках план меняется (обычный ↔ крупнее на 12 %) — скачок на склейке не бросается в глаза."""
    zs, t, on = [], 0.0, False
    for k in keep:
        d = seg_len(k)
        if d >= 2.0:
            on = not on
        if on and t >= intro_s:
            if zs and abs(zs[-1][1] - t) < 1e-6:
                zs[-1][1] = t + d
            else:
                zs.append([t, t + d, 1.12, .5, .42, 0])
        t += d
    return zs


def activity_zooms(raw, keep, total, intro_s, dur):
    """Запись экрана: где на экране что-то происходит (набор текста, клики, меню) — плавно приближаемся туда, как Screen Studio.
    Постоянное движение (камера ведущего в углу, анимация) не считается; смена всего экрана — отъезд."""
    fps = 4 if dur <= 900 else (3 if dur <= 1800 else 2)
    fr = gray_frames(raw, fps, 192, 108)
    if len(fr) < fps * 10:
        return []
    act = np.zeros((len(fr) - 1, 108, 192), bool)
    for i in range(0, len(fr) - 1, 256):
        j = min(len(fr) - 1, i + 256)
        act[i:j] = np.abs(fr[i + 1:j + 1].astype(np.int16) - fr[i:j].astype(np.int16)) > 16
    # «всегда в движении»: точка шевелится больше чем в трети секунд ролика (камера ведущего в углу, анимация) — не повод для наезда
    nw = len(act) // fps
    busy = act[:nw * fps].reshape(nw, fps, 108, 192).any(1).mean(0) > .35 if nw >= 20 else np.zeros((108, 192), bool)
    m = busy.copy()
    for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0), (0, 2), (0, -2), (2, 0), (-2, 0)):
        m |= np.roll(np.roll(busy, dy, 0), dx, 1)
    wins = []
    for i in range(0, len(act) - fps + 1, fps):  # окна по секунде
        A = act[i:i + fps].any(0) & ~m
        t = raw_to_out((i + fps / 2.0) / fps, keep)
        if t is None:
            continue
        if A.sum() < 10:
            wins.append((t, 'idle', None))
            continue
        ys, xs = np.nonzero(A)
        x0, x1 = np.percentile(xs, [4, 96])
        y0, y1 = np.percentile(ys, [4, 96])
        if (x1 - x0 + 1) * (y1 - y0 + 1) / (192 * 108.0) > .3:
            wins.append((t, 'big', None))
        else:
            wins.append((t, 'spot', (x0 / 192, (x1 + 1) / 192, y0 / 108, (y1 + 1) / 108)))
    segs, cur = [], None
    for t, kind, bb in wins:
        if kind == 'spot':
            if cur and t - cur['t1'] <= 2.2:
                c = cur['bb']
                if abs((bb[0] + bb[1] - c[0] - c[1]) / 2) < .2 and abs((bb[2] + bb[3] - c[2] - c[3]) / 2) < .2:
                    cur['bb'] = (min(c[0], bb[0]), max(c[1], bb[1]), min(c[2], bb[2]), max(c[3], bb[3]))
                    cur['t1'] = t
                    continue
            if cur:
                segs.append(cur)
            cur = {'t0': t, 't1': t, 'bb': bb}
        elif kind == 'big' or (cur and t - cur['t1'] > 2.2):
            if cur:
                segs.append(cur)
            cur = None
    if cur:
        segs.append(cur)
    zs = []
    for sg in segs:
        S, E = max(sg['t0'] - .5, intro_s + .8), min(sg['t1'] + 1.0, total - 1.2)
        x0, x1, y0, y1 = sg['bb']
        z = min(1.7, 1.0 / max(x1 - x0 + .1, y1 - y0 + .1))
        if E - S < 2.5 or z < 1.25:
            continue
        z = [S, E, round(z, 3), round((x0 + x1) / 2, 4), round((y0 + y1) / 2, 4), .6]
        if zs and z[0] - zs[-1][1] < 1.4:  # между наездами — не меньше 1,4 с, похожие места — одним наездом
            pz = zs[-1]
            if abs(z[3] - pz[3]) < .15 and abs(z[4] - pz[4]) < .15:
                pz[1], pz[2] = z[1], min(pz[2], z[2])
                continue
            z[0] = pz[1] + 1.4
            if z[1] - z[0] < 2.0:
                continue
        zs.append(z)
    return zs[:40]


def keyguard_scan(ep, raw):
    """Скан ключей один раз на запись: результат лежит в keyguard.json выпуска; «Пересобрать» (та же запись — жёсткая ссылка,
    тот же inode) берёт готовый из соседнего выпуска."""
    st = os.stat(raw)
    sig = '%d:%d' % (st.st_ino, st.st_size)
    me = os.path.join(epdir(ep), 'keyguard.json')
    cands = [me] + [os.path.join(MEDIA, n, 'keyguard.json') for n in os.listdir(MEDIA) if not n.startswith('_') and n != clean(ep)]
    for c in cands:
        try:
            with open(c, encoding='utf-8') as f:
                j = json.load(f)
            if j.get('sig') == sig:
                if c != me:
                    j['reused'] = os.path.basename(os.path.dirname(c))
                    with open(me, 'w', encoding='utf-8') as f:
                        json.dump(j, f, ensure_ascii=False)
                return j
        except Exception:
            continue
    j = dict(keyguard.scan(raw, W, H), sig=sig)
    with open(me, 'w', encoding='utf-8') as f:
        json.dump(j, f, ensure_ascii=False)
    return j


# 06.12 NODA: наезд по словам. «Смотрите сюда», «вот эта вкладка», «нажимаю» — камера едет туда, где в этот момент движется
# курсор (или что-то меняется), а не в центр. Работает только для записи экрана, вместе с наездами по активности.
LOOK_RE = re.compile(r'^(смотрите|смотрим|посмотрите|посмотрим|гляньте|глядите|видите|нажимаю|нажмём|нажмем|жму|кликаю|кликнем|выбираю|открываю|вводим|ввожу|вставляю)$')
HERE_RE = re.compile(r'^(здесь|тут|сюда|туда|вот|эта|этот|эту|эти|вкладк\w*|кнопк\w*|поле|меню|строк\w*|настройк\w*|галочк\w*)$')


def _wnorm(w):
    return re.sub(r'[^\w]', '', str(w).lower().replace('ё', 'е'))


def word_zooms(raw, keep, words, zs, total, intro_s, gaps=()):
    """Наезды по словам: для каждого «смотрите / вот здесь / нажимаю» — где на экране движение за 1,5 с до слова и 1 с после
    (обычно это курсор) → наезд ×1,6 на 3 с. Там, где уже есть наезд по активности, ничего не добавляем. Вернёт новый список."""
    ws = []
    for w in words or []:
        try:
            ws.append((float(w[0]) / 1000.0, _wnorm(w[2])))
        except (TypeError, ValueError, IndexError):
            continue
    trig = []
    for i, (t, x) in enumerate(ws):
        nxt = ws[i + 1][1] if i + 1 < len(ws) else ''
        if LOOK_RE.match(x) or (x == 'вот' and HERE_RE.match(nxt) and nxt != 'вот'):
            if not trig or t - trig[-1] > 4.0:
                trig.append(t)
    out = [list(z) for z in zs]
    added = 0
    for t in trig[:60]:
        if t < intro_s + 1.0 or t > total - 3.0:
            continue
        if any(z[0] - 1.4 <= t <= z[1] + 1.4 for z in out):
            continue
        r0 = out_to_raw(ungapped(max(0.0, t - 1.5), list(gaps)), keep)
        if r0 is None:
            continue
        fr = gray_frames(raw, 8, 384, 216, ss=r0, n=20, timeout=60)
        if len(fr) < 6:
            continue
        ch = np.abs(fr[1:].astype(np.int16) - fr[:-1].astype(np.int16)) > 20
        last = ch[-10:].any(0)              # последние ~1,2 с: где курсор / что меняется
        ys, xs = np.nonzero(last)
        if len(xs) < 6:
            continue
        x0, x1 = np.percentile(xs, [10, 90])
        y0, y1 = np.percentile(ys, [10, 90])
        if (x1 - x0) > 384 * 0.35 or (y1 - y0) > 216 * 0.35:   # меняется полэкрана — это не «сюда», не едем
            continue
        cx, cy = float(np.median(xs)) / 384, float(np.median(ys)) / 216
        S, E = max(intro_s + 0.8, t - 0.4), min(total - 1.2, t + 3.0)
        if E - S < 2.0:
            continue
        nb = [z for z in out if z[1] > S - 1.4 and z[0] < E + 1.4]
        if nb:
            continue
        out.append([round(S, 3), round(E, 3), 1.6, round(min(.85, max(.15, cx)), 4), round(min(.85, max(.15, cy)), 4), .5])
        added += 1
    out.sort(key=lambda z: z[0])
    return out, added


def zoom_filter(zs, off=0):
    """Наезды [(начало, конец, крат, центр x, центр y, переход)] → один zoompan на всю запись (выражения от номера кадра).
    off — номер первого кадра куска при монтаже по кускам (zoompan считает кадры с нуля в каждом куске)."""
    def w(S, E, T):
        a, b = int(round(S * FPS)) - off, int(round(E * FPS)) - off
        if T <= 0:
            return 'gte(on,%d)*lt(on,%d)' % (a, b)
        n = max(1.0, T * FPS)
        return '(1-cos(PI*clip((on-%d)/%.1f,0,1)))*(1-cos(PI*clip((%d-on)/%.1f,0,1)))/4' % (a, n, b + n, n)
    zt = '+'.join('%.4f*%s' % (z - 1, w(S, E, T)) for S, E, z, cx, cy, T in zs)
    xt = '+'.join('%.4f*%s' % (cx - .5, w(S, E, T)) for S, E, z, cx, cy, T in zs)
    yt = '+'.join('%.4f*%s' % (cy - .5, w(S, E, T)) for S, E, z, cx, cy, T in zs)
    return ("zoompan=z='1+%s':x='clip((0.5+%s)*iw-iw/zoom/2,0,iw-iw/zoom)':y='clip((0.5+%s)*ih-ih/zoom/2,0,ih-ih/zoom)':d=1:s=%dx%d:fps=%d"
            % (zt, xt, yt, W, H, FPS))


def captions(edl):
    """Слова и файл субтитров для экрана. edl.say (тексты сценария, «Субтитры по сценарию», 23.12) — имена, названия и числа пишем как в
    сценарии; время слов, нарезка и писк — по расшифровке, как были. Не вышло — субтитры прежние."""
    c = {'words': edl.get('words'), 'srt': edl.get('srt') or '', 'shorts': {}, 'fixed': 0, 'misread': []}
    if not edl.get('say') or subfix is None:
        return c
    try:
        if c['words'] and all(isinstance(w, (list, tuple)) and len(w) >= 3 for w in c['words']):
            ws, n = subfix.fix(c['words'], edl['say'])
            if [w[2] for w in ws] != [str(w[2]) for w in c['words']]:
                c.update(words=ws, srt=subfix.srt(ws, wide_cues) if c['srt'] else '', fixed=n)
            c['misread'] = subfix.misread(ws, edl['say'])       # 25.12: число прозвучало не так, как в сценарии, — в сообщение с превью и в нарезку для проверки
        for s in edl.get('shorts') or []:
            ws, n = subfix.fix_short(s.get('words') or [], edl['say'])
            if ws is not s.get('words') and ws:
                c['shorts'][str(s.get('name') or '')] = ws
        print('субтитры по сценарию: исправлено мест %d' % c['fixed'], flush=True)
    except Exception as e:  # noqa
        print('субтитры по сценарию не вышли, ставлю прежние:', str(e)[:200], flush=True)
        c = {'words': edl.get('words'), 'srt': edl.get('srt') or '', 'shorts': {}, 'fixed': 0, 'misread': []}
    return c


# ---------- «Перелёт» (27.12, задача 91; hop.py, scenes/) ----------
# Заставка выпуска и переход между темами вместо «Радара»: переключатель fx_hop у направления. План монтажа не меняется — места переходов те же, что у
# «Радара» (вставки kind = stinger и вклейки 1,7 с), поэтому и длина ролика та же. Нет сценария, места, программы, любая ошибка — «Радар», как раньше.
def dir_flag(ep, key):
    """Включён ли переключатель направления — из входа плана (plan_in.json.gz: строка направления, как её прислал К5)."""
    try:
        with gzip.open(os.path.join(epdir(ep), PLAN_IN_FILE), 'rt', encoding='utf-8') as f:
            b = json.load(f)
        did = str((b.get('ep') or {}).get('direction_id'))
        return any(str(x.get(key) or (x.get('fx') or {}).get(key) or '').upper() == 'TRUE' for x in b.get('dirs') or [] if isinstance(x, dict) and str(x.get('id')) == did)
    except (OSError, ValueError, AttributeError):
        return False


def voice_segs(keep):
    """Куски плана для звука: [(секунда записи, секунда склейки, длина в склейке, скорость)]."""
    segs, r = [], 0.0
    for k in keep:
        a, b, sp = seg(k)
        n = max(0, int(round(grid(b) * FPS)) - int(round(grid(a) * FPS)))
        n = (n + sp - 1) // sp
        if n:
            segs.append((grid(a), r, n / float(FPS), sp))
            r += n / float(FPS)
    return segs


def tight_bleeps(ep, keep, spans, real=None, gaps_a=()):
    """Писк ровно на слове (mat.tight). Секунды плана — с вклейками «Радара»: real — в настоящее время ролика, минус вклейки до этого места —
    место в склейке — место в записи. Не вышло — писк на всё слово, как в расшифровке."""
    try:
        src = next(p for p in (os.path.join(epdir(ep), 'audio.mp3'), os.path.join(epdir(ep), 'raw.mp4')) if os.path.isfile(p))
        segs = voice_segs(keep)

        def at(t):
            t, acc = real(t) if real else t, 0.0
            for h, d in sorted(gaps_a):
                if t < h + acc:
                    break
                if t < h + acc + d:
                    return -9e9                     # внутри вклейки голоса нет
                acc += d
            x, r, _n, sp = next((s for s in reversed(segs) if s[1] <= t - acc + 1e-6), segs[0])
            return x + (t - acc - r) * sp
        return tight(spans, mix._pcm(src), mix.VSR, at)
    except Exception as e:  # noqa
        print('писк по голосу не уточнился:', str(e)[:200], flush=True)
        return spans


def smart_sound(ep, edl, keep, gaps_a, real, total, track, mute):
    """«Умный звук» (mix.py, fx_smart_sound): звуки монтажа под речью тише голоса, в паузах — громче. track — [(секунда, звук, громкость)].
    Вернёт (дорожка с готовыми громкостями, итог) — или исходную дорожку и None: выключено, нет голоса, не вышло."""
    if mix is None or np is None or not track or edl.get('smart_sound') is False or not (edl.get('smart_sound') or dir_flag(ep, 'fx_smart_sound')):
        return track, None
    try:
        t0, d = time.time(), epdir(ep)
        src = next((p for p in (os.path.join(d, 'audio.mp3'), os.path.join(d, 'raw.mp4')) if os.path.isfile(p)), '')
        segs = voice_segs(keep)
        vo = mix.Voice.cut(src, segs, gaps_a, total, words=[(real(a), real(b)) for a, b in word_secs(edl.get('words'))], mute=[(real(x[0]), real(x[1])) for x in mute])
        if vo.on.sum() < 5 * mix.HZ:
            raise RuntimeError('голоса в записи не слышно')
        bank, res = sfx_bank(), []
        for t, n, g in track:
            x = bank.get(n) if isinstance(n, str) else n
            if x is not None:
                res.append((t, vo.fit(x, real(t), cap=g if isinstance(n, str) else None), 1.0))
        info = dict(vo.info(), secs=round(time.time() - t0, 1))
        print('умный звук:', info, flush=True)
        return res, info
    except Exception as e:  # noqa — не вышло: громкости как раньше
        print('умный звук не вышел, громкости прежние:', str(e)[:300], flush=True)
        warn('Умный звук не вышел — звуки монтажа с прежней громкостью')
        return track, {'error': str(e)[:200]}


def hop_script(ep, edl):
    """(сценарий, имя направления) — если у направления включён «Перелёт»; иначе None. Сценарий и переключатели — из входа плана (plan_in.json.gz)."""
    if hop is None or np is None or not ep or edl.get('hop') is False or edl.get('_safe') or edl.get('only_shorts'):
        return None
    try:
        with gzip.open(os.path.join(epdir(ep), PLAN_IN_FILE), 'rt', encoding='utf-8') as f:
            b = json.load(f)
        e = b.get('ep') or {}
        d = next((x for x in b.get('dirs') or [] if isinstance(x, dict) and str(x.get('id')) == str(e.get('direction_id'))), {})
        if str(d.get('fx_hop') or '').upper() != 'TRUE':
            return None
        sc = e.get('script')
        sc = json.loads(sc) if isinstance(sc, str) else sc
        return (sc, str(d.get('name') or '')) if isinstance(sc, dict) and sc.get('chapters') else None
    except (OSError, ValueError):
        return None


def hop_apply(ep, edl, out, bumpers):
    """Рисует переходы и заставку, ставит их в план сборки: вставкам «Радара» — свой ролик (hop — на сколько секунд раньше места начать), заставки глав рядом
    с переходом убирает: заголовок темы уже на нём. Вернёт {'intro': (ролик, звук) | None, 'info': …} или None — тогда «Радар»."""
    q = hop_script(ep, edl)
    if q is None:
        return None
    t0, jid = time.time(), cur_job()
    try:
        prog(label='Рисую «Перелёт»: переходы между темами', pct=1)
        r = hop.long_clips(edl, q[0], q[1], ep, cache_dir('hop', 1), intro=bool(bumpers and edl.get('stinger_intro')),
                           tick=lambda i, n: prog(jid, label='Рисую «Перелёт»: %d из %d' % (i, n), pct=round(1 + 2.0 * i / n, 1)))
        extra = {id(i) for i in r['plates']}      # у темы уже был переход — старая плашка «Сюжет N» повторила бы её
        for h in r['hops']:
            p = os.path.join(out, os.path.basename(h['mov']))
            take_file(h['mov'], p)
            h['it'].update(kind='stinger', path=p, hop=h['at'] - h['t0'], hop_wav=h['wav'], hop_len=h['len'])
        near = [(h['t0'], h['len']) for h in r['hops']]
        moved = clear_lower(edl['inserts'], near)
        edl['inserts'] = [i for i in edl.get('inserts') or [] if str(i.get('kind') or '') != 'chapter' or id(i) not in extra and
                          not any(t - 1.0 <= float(i.get('at_ms') or 0) / 1000.0 <= t + n + 1.0 for t, n in near)]
        info = {'n': len(near), 'secs': int(time.time() - t0), 'places': [[h['title'][:60], h['place']] for h in r['hops']], 'intro': bool(r['intro']), 'skipped': r.get('skipped') or [], 'plates': len(extra), **({'moved': moved} if moved else {})}
        print('«Перелёт»: переходов %d, заставка %s, %d с: %s' % (info['n'], 'есть' if r['intro'] else 'нет', info['secs'], '; '.join('%s — %s' % (a, b or 'вся планета') for a, b in info['places'])), flush=True)
        return {'intro': r['intro'], 'info': info}
    except Exception as e:  # noqa
        print('«Перелёт» не вышел, ставлю «Радар»:', str(e)[:400], flush=True)
        warn('«Перелёт» между темами не нарисовался — поставил «Радар»')
        for i in edl['inserts']:
            i.pop('hop', None)
            i.pop('hop_len', None)
        return None


def clear_lower(ins, near):
    """Плашка «кто говорит» и заголовок «Перелёта» — на одном месте, слева внизу (28.12, проба на выпуске 25.12: 1,3 с друг на друге). Плашка ждёт, пока
    заголовок погаснет; если после неё сразу другая вставка — становится короче, но не меньше 2 с. → [[метка, на сколько мс позже]]"""
    out = []
    for i in ins:
        if str(i.get('kind') or '') != 'lower':
            continue
        a, d = float(i.get('at_ms') or 0) / 1000, float(i.get('dur_ms') or 4000) / 1000
        end = next((t + n + .1 for t, n in near if t + 1.0 < a + d and a < t + n + .1), None)
        if end is None or end <= a:
            continue
        nxt = min([float(x.get('at_ms') or 0) / 1000 for x in ins if x is not i and str(x.get('kind') or '') not in ('callout', 'stinger', 'chapter') and float(x.get('at_ms') or 0) / 1000 > a] or [1e9])
        d2 = min(d, nxt - .1 - end)
        if d2 >= 2.0:
            i['at_ms'], i['dur_ms'] = int(round(end * 1000)), int(round(d2 * 1000))
            out.append([i.get('marker'), int(round((end - a) * 1000))])
    return out


CORNER_FACE = .025      # карточка в углу закрывает больше этой доли головы — переносим


def corner_faces(raw, ins, keep, gaps):
    """Карточка в углу не закрывает голову (28.12, пробы на выпуске 25.12: ведущий сидит правее середины и наклоняется к камере — карточка ложилась на волосы и щёку).
    Смотрим пять кадров записи под каждой карточкой. Мешает справа — все карточки выпуска ставим слева: сторона одна на выпуск; мешает и там — обычная карточка с
    ведущим в окошке. Меняет ins; → [[метка, куда]]."""
    C, out = [it for it in ins if it.get('layout') == 'corner'], []
    if not C or not os.path.isfile(FACE_MODEL):
        return out
    import cv2
    U = (.08, .3, .5, .7, .92)

    def look(q):
        it, u = q
        t = out_to_raw(ungapped(float(it.get('at_ms') or 0) / 1000 + float(it.get('dur_ms') or 5000) / 1000 * u, gaps), keep)
        p = subprocess.run(['ffmpeg', '-v', 'error', '-ss', '%.3f' % t, '-i', raw, '-frames:v', '1', '-vf', 'scale=640:360:force_original_aspect_ratio=decrease,pad=640:360:(ow-iw)/2:(oh-ih)/2',
                            '-f', 'rawvideo', '-pix_fmt', 'bgr24', 'pipe:1'], capture_output=True, timeout=60)
        if len(p.stdout) != 640 * 360 * 3:
            return None
        _, f = cv2.FaceDetectorYN.create(FACE_MODEL, '', (640, 360), 0.7, 0.3, 50).detect(np.frombuffer(p.stdout, np.uint8).reshape(360, 640, 3))
        if f is None or not len(f):
            return None
        x, y, fw, fh = (float(v) * W / 640 for v in max(f, key=lambda r: r[2] * r[3])[:4])
        return (x - fw * .12, y - fh * .35, x + fw * 1.12, y + fh)      # с волосами
    with ThreadPoolExecutor(max_workers=max(1, min(4, os.cpu_count() or 1)), thread_name_prefix='corner') as ex:
        F = list(ex.map(look, [(it, u) for it in C for u in U]))
    R, L, ok_ = [], [], []
    for n, it in enumerate(C):
        try:
            pr = probe(it['path'])
            cw, ch, cx, cy = corner_geom(pr['width'], pr['height'])
        except Exception:  # noqa — размера нет: как раньше
            continue
        B = [b for b in F[n * len(U):(n + 1) * len(U)] if b]

        def over(x0):
            return max([max(0, min(b[2], x0 + cw) - max(b[0], x0)) * max(0, min(b[3], cy + ch) - max(b[1], cy)) / max(1, (b[2] - b[0]) * (b[3] - b[1])) for b in B] or [0])
        ok_.append(it)
        R.append(over(cx))
        L.append(over(CORNER_PAD))
    if not ok_ or max(R) <= CORNER_FACE:
        return out
    left = sum(L) < sum(R)
    for it, r, l in zip(ok_, R, L):
        if (l if left else r) > .06:
            it['layout'] = 'full_pip'
            out.append([it.get('marker'), 'с окошком'])
        elif left:
            it['corner_x'] = CORNER_PAD
            out.append([it.get('marker'), 'слева'])
    return out


def geo_fill(sc):
    """Координаты картам сценария, где их нет (сценарий пишет не всегда): тем же геокодером, что рисует карту-локатор. Не нашлось — карта остаётся карточкой."""
    for i in sc.get('inserts') or []:
        if isinstance(i, dict) and i.get('kind') == 'map' and not (i.get('lat') and i.get('lon')) and i.get('place'):
            g = geocode(', '.join(str(i.get(k)) for k in ('place', 'region', 'country') if i.get(k)))
            if g:
                i.update(lat=g['lat'], lon=g['lon'], cc=i.get('cc') or g.get('cc'))


def scenes_apply(ep, edl, out):
    """«Сцены по словам» в длинном (28.12, задача 93, fx_scenes у направления; sceny.long_put): свои карточки — карта, цифра, цитата — живой сценой на словах
    ведущего. Выключено — None; не вышло — остаются карточки."""
    if np is None or not ep or edl.get('only_shorts') or edl.get('_safe') or not dir_flag(ep, 'fx_scenes'):
        return None
    jid = cur_job()
    try:
        import sceny
        with gzip.open(os.path.join(epdir(ep), PLAN_IN_FILE), 'rt', encoding='utf-8') as f:
            sc = (json.load(f).get('ep') or {}).get('script')
        sc = json.loads(sc) if isinstance(sc, str) else sc
        if not isinstance(sc, dict) or not sc.get('segments'):
            return None
        prog(label='Рисую сцены по словам', pct=3)
        geo_fill(sc)
        r = sceny.long_put(edl, sc, out, cache_dir('scenes', 1), tick=lambda: prog(jid, label='Рисую сцены по словам', pct=3))
        print('сцены по словам:', r, flush=True)
        return r
    except Exception as e:  # noqa
        print('сцены по словам не вышли, стоят карточки:', str(e)[:400], flush=True)
        return {'n': 0, 'error': str(e)[:200]}


def do_hop_check(b):
    """Проба «Перелёта» на этом сервере (после выкладки): рисует один переход и говорит, сколько ушло секунд. Выпуски не трогает.
    b: from, to — заголовки (места найдутся сами), vertical. Ответ: secs, size_mb, places, кадр с заголовком (jpg, base64).
    scenes: true — вместо перехода все сцены (scenes/demo.py) по одному кадру на листе; bad — какие не нарисовались."""
    if hop is None or not hop.ready():
        return {'ok': False, 'error': 'нет модуля hop' if hop is None else 'нет программ сцен'}
    t0, v = time.time(), bool(b.get('vertical'))
    if b.get('scenes'):
        import demo   # scenes/ — путь добавляет hop
        im, bad = demo.sheet(v)
        f = io.BytesIO()
        im.save(f, 'JPEG', quality=72)
        return {'ok': not bad, 'secs': round(time.time() - t0, 1), 'n': len(demo.A), 'bad': bad, 'cpu': os.cpu_count(), 'jpg': base64.b64encode(f.getvalue()).decode()}
    A, B = (hop.places.find([b.get(k) or d_]) for k, d_ in (('from', 'Киев: проба'), ('to', 'Финляндия: проба')))
    with tempfile.TemporaryDirectory(prefix='hopcheck_', dir=STATE) as d:
        j = hop.Job(v)
        j.total = hop.T_LEN / j.speed
        j.topic(A), j.topic(B)
        j.shot(0, 1, 0, 1, '2 / 2', b.get('to') or 'Финляндия: проба')
        mov, _wav = hop.clip(j, d, 1)
        secs = round(time.time() - t0, 1)
        p = subprocess.run(['ffmpeg', '-v', 'error', '-ss', '%.2f' % (1.95 / j.speed), '-i', mov, '-frames:v', '1', '-vf', 'scale=%d:-2,format=yuvj420p' % (360 if v else 640), '-q:v', '5', '-f', 'image2', '-c:v', 'mjpeg', 'pipe:1'],
                           capture_output=True, timeout=60)
        return {'ok': True, 'secs': secs, 'size_mb': round(os.path.getsize(mov) / 1e6, 1), 'places': [(x or {}).get('label') for x in (A, B)], 'cpu': os.cpu_count(), 'jpg': base64.b64encode(p.stdout).decode()}


def do_scenes_check(b):
    """Проба живых сцен до записи (28.12, задача 94): b — script, markers, vertical, files {метка: файл вставки}. Координаты картам — как при сборке. → {метка: ok, сцена, секунд или почему нет}."""
    import sceny
    sc = b.get('script') or {}
    if not isinstance(sc, dict) or not sc.get('segments'):
        return {'error': 'нет сценария'}
    geo_fill(sc)
    home = os.path.realpath(MEDIA) + os.sep
    files = {str(k): str(p) for k, p in (b.get('files') or {}).items() if os.path.realpath(str(p)).startswith(home)}
    return {'ok': True, 'markers': sceny.rehearse(sc, b.get('markers') or [], bool(b.get('vertical')), files)}


@app.post('/scenes/check')
async def scenes_check(req: Request):
    b = await req.json()
    r = await bg(do_scenes_check, b)
    return JSONResponse(r, status_code=400) if r.get('error') else r


def do_hop_ahead(b):
    """«Перелёт» к темам сценария — заранее, пока записи ещё нет (Студия, ahead.py). Ролики ложатся в тот же кэш, откуда их берёт монтаж."""
    if hop is None or not hop.ready():
        raise RuntimeError('«Перелёта» на сервере монтажа нет')
    t0, jid = time.time(), cur_job()
    n = hop.ahead(b.get('script') or {}, str(b.get('name') or ''), str(b.get('episode_id') or ''), cache_dir('hop', 1), bool(b.get('vertical')),
                  tick=lambda i, k: prog(jid, label='Рисую «Перелёт» заранее: %d из %d' % (i, k), pct=round(100.0 * i / max(1, k), 1)))
    return {'ok': True, 'n': n, 'secs': int(time.time() - t0)}


@app.post('/hop/ahead')
async def hop_ahead(req: Request):
    b = await req.json()
    return submit(do_hop_ahead, b, ep=b.get('episode_id'), kind='ahead')


@app.post('/final/look')
async def final_look_ep(req: Request):
    return await bg(do_final_look, await req.json())


@app.post('/hop/check')
async def hop_check(req: Request):
    return await bg(do_hop_check, await req.json())


def do_render(ep, edl):
    d, out = epdir(ep), epdir(ep, 'out')
    edl = dict(edl, inserts=[{k: v for k, v in i.items() if k not in ('hop', 'hop_wav', 'hop_len')} for i in edl.get('inserts') or []])   # 27.12: своя копия — запасной заход начинает с исходного плана
    cap = captions(edl)
    raw = os.path.join(d, 'raw.mp4')
    if not os.path.exists(raw):
        raise RuntimeError('нет исходника raw.mp4 — запись нужно скачать заново (кнопка «Пересобрать»)')
    t_all = time.time()
    # 10.12: куски по склейкам записи (edl.chunk_by_cuts, только вместе с chunk_cache) и готовое у прошлых номеров с той же записью
    cuts = bool(edl.get('chunk_cache') and edl.get('chunk_by_cuts') and not edl.get('_safe'))
    look = same_rec_dirs(ep) if cuts else []
    make_light(ep)  # запись скачана до исправления (4K / HDR) — лёгкая копия здесь; уже сделана — сразу дальше
    prog(label='Готовлю монтаж: план, вставки, оформление', pct=1, expect=None, rule=None, bars=[])
    brand = edl.get('brand') or {}
    bgc = '0x' + str(brand.get('brand_color') or '#111111').lstrip('#')
    keep = [(k['in_ms'] / 1000, k['out_ms'] / 1000, int(k.get('speed') or 1)) for k in (edl.get('keep') or [])] or [(0, probe(raw)['duration'], 1)]
    expr = sel_expr(keep)
    total = sum(seg_len(k) for k in keep)
    gaps = [g for g in gap_list(edl) if g[0] <= total + 0.5]   # 05.12: вклейки под «Радар» между темами
    try:
        real, gaps_a = real_time(keep, gaps)      # 24.12: время плана → настоящее время звука
    except Exception as x:  # noqa — не посчиталось: звук по времени плана, как раньше
        print('шкала звука: не вышло — %s' % str(x)[:200], flush=True)
        real, gaps_a = (lambda t: t), gaps
    total += sum(d for _, d in gaps)
    speed_win, acc = [], 0.0  # где в ролике идёт ускоренное ожидание: звук глушим, в углу — «×3»
    for k in keep:
        if seg(k)[2] > 1:
            speed_win.append([gapped(acc, gaps), gapped(acc, gaps) + seg_len(k), seg(k)[2]])
        acc += seg_len(k)
    # 05.12 заставка «Радар» между темами (вставки kind = stinger из К5, переключатель fx_stinger): ролик рисуется кодом один раз
    st_speed = 1.0   # «Радар» между темами короче полного (1,8 с) — та же анимация, сжатая по времени
    bumpers = bool(edl.get('bumpers', True) and total >= 6 and not edl.get('only_shorts'))
    hop_r = hop_apply(ep, edl, out, bumpers)     # 27.12: «Перелёт» вместо «Радара»; None — «Радар»
    scene_r = scenes_apply(ep, edl, out)         # 28.12: свои карточки — сценами; выключено — None
    if scene_r and scene_r.get('nosub') and cap['words'] and isinstance(cap['words'][0], (list, tuple)):      # цитата написана в самой сцене: внизу её второй раз не пишем
        cap = dict(cap, words=[w for w in cap['words'] if not any(a <= (w[0] + w[1]) / 2 <= b for a, b in scene_r['nosub'])])
    if hop_r is None and any(str(i.get('kind') or '') == 'stinger' for i in (edl.get('inserts') or [])):
        try:
            if stinger is None:
                raise RuntimeError('нет модуля stinger')
            d_ = max(1.2, min(float(i.get('dur_ms') or 1700) for i in edl['inserts'] if str(i.get('kind') or '') == 'stinger') / 1000.0)
            st_speed = max(1.0, 1.8 / d_)
            sp_ = stinger.radar(os.path.join(MEDIA, '_brand', 'stinger.mp4'), d_, '', st_speed)
            for i in edl.get('inserts') or []:
                if str(i.get('kind') or '') == 'stinger':
                    i['path'] = sp_
        except Exception as e:  # не собралась — монтаж без неё
            print('заставка «Радар» не собралась, монтирую без неё:', e, flush=True)
            warn('Заставка «Радар» не собралась — монтирую без неё')
            edl['inserts'] = [i for i in (edl.get('inserts') or []) if str(i.get('kind') or '') != 'stinger']
    ins = [dict(i) for i in (edl.get('inserts') or []) if i.get('path') and os.path.exists(i['path'])]
    intro_s = INTRO_S if bumpers and not edl.get('no_intro') else 0.0      # 29.12 «Картинка с первой секунды»: заставки в начале нет, голос и картинка — сразу
    if intro_s:  # вставка не должна прятаться под заставкой: начало сдвигаем за неё
        for it in ins:
            a0 = it.get('at_ms', 0) / 1000.0
            if str(it.get('kind') or '') != 'chapter' and a0 < intro_s + 0.2:
                end0 = a0 + it.get('dur_ms', 6000) / 1000.0
                it['at_ms'], it['dur_ms'] = int((intro_s + 0.2) * 1000), int(max(0.0, end0 - intro_s - 0.2) * 1000)
        ins = [i for i in ins if i.get('dur_ms', 0) >= 1500]
    # плашка «лайк и подписка»: по умолчанию в каждом ролике (edl.cta = False — выключить, {'at_ms': …} — своё время)
    cta, cta_at = edl.get('cta', True), None
    if cta and not edl.get('only_shorts'):
        cta_at = (float(cta['at_ms']) / 1000.0) if isinstance(cta, dict) and cta.get('at_ms') is not None \
            else cta_time(edl.get('srt') or '', ins, total, intro_s)
    # оформление (заставка, энд-карта, плашка подписки) — прозрачные ролики из HTML, одним заходом браузера
    th_seed = ep
    if cuts:   # 10.12: тема — по записи (номер файла на диске), а не по номеру выпуска: у «Пересобрать» заставка та же
        try:
            th_seed = 'r%d' % os.stat(raw).st_ino
        except OSError:
            pass
    th = GFX_THEMES[sum(str(th_seed).encode()) % len(GFX_THEMES)]  # та же тема, что у карточек этого выпуска
    jobs = []
    if bumpers:
        jobs += ([('intro', bumper_html('intro', brand, th, str(brand.get('title') or '').strip()), INTRO_S)] if intro_s else []) + \
                [('outro', bumper_html('outro', brand, th), OUTRO_ANIM_S)]
    if cta_at is not None:
        jobs.append(('cta', gfx.subscribe(brand, CTA_S), CTA_S))
    ov = {}
    if jobs:
        prog(label='Рисую заставку, энд-карту и плашку подписки', pct=2)
        try:
            ov = dict(zip([j[0] for j in jobs], (render_frames_cached if cuts else render_frames)([(h, sec, os.path.join(out, 'ov_' + n)) for n, h, sec in jobs])))
        except Exception as e:  # оформление не собралось — монтируем без него, выпуск важнее
            print('оформление не собралось, монтирую без него:', e, flush=True)
            warn('Оформление (заставка, энд-карта, плашка подписки) не собралось — монтирую без него')
            ov = {}
    # 25.12 (задача 86): сюжет пропущен при записи — номера на заставках следующих сюжетов идут подряд (план даёт redo с новым номером)
    redo = [i for i in ins if str(i.get('kind') or '') == 'chapter' and isinstance(i.get('redo'), dict) and str(i['redo'].get('label') or '').strip()]
    if redo and not edl.get('only_shorts'):
        try:
            movs = (render_frames_cached if cuts else render_frames)([(gfx.chapter(i['redo'], brand, 3.0), 3.0, os.path.join(out, 'chap_' + clean(str(i.get('marker') or n)))) for n, i in enumerate(redo)])
            for i, m in zip(redo, movs):
                i['path'] = m
            print('номера сюжетов на заставках поправлены: %s' % ', '.join('%s → %s' % (i.get('marker'), i['redo'].get('chapter_no')) for i in redo), flush=True)
        except Exception as e:  # noqa — остались прежние заставки, выпуск важнее
            print('номера сюжетов не поправились, оставляю прежние заставки:', e, flush=True)
            warn('Номера сюжетов на заставках не поправились — остались прежние')
    # 05.12: заставка выпуска — «Радар» с названием выпуска вместо HTML-заставки (edl.stinger_intro, переключатель fx_stinger)
    radar_intro = hop_intro = False
    if 'intro' in ov and hop_r and hop_r['intro']:       # 27.12: заставка «Перелёта»
        ov['intro'] = os.path.join(out, os.path.basename(hop_r['intro'][0]))
        take_file(hop_r['intro'][0], ov['intro'])
        hop_intro = True
    elif 'intro' in ov and edl.get('stinger_intro') and stinger is not None:
        try:
            if cuts:   # 10.12: готовая заставка с тем же названием — из общего кэша (байт в байт та же — первый кусок берётся готовым)
                rp = stinger.radar(os.path.join(cache_dir('radar'), 'radar_intro.mp4'), INTRO_S, str(brand.get('title') or '').strip())
                ov['intro'] = os.path.join(out, 'radar_intro.mp4')
                take_file(rp, ov['intro'])
            else:
                ov['intro'] = stinger.radar(os.path.join(out, 'radar_intro.mp4'), INTRO_S, str(brand.get('title') or '').strip())
            radar_intro = True
        except Exception as e:  # не собралась — остаётся обычная заставка
            print('«Радар» в начале не собрался, оставляю обычную заставку:', e, flush=True)
            warn('«Радар» в начале не собрался — обычная заставка')
    end_wav = None     # 28.12 (задача 94): «Финал» — планета вместо энд-карты; там же, где «Сцены по словам»
    if scene_r is not None and 'outro' in ov and 'без сказок' in str(brand.get('channel') or '').lower():
        try:
            import sceny
            ov['outro'], end_wav = sceny.outro(out, cache_dir('scenes', 1), OUTRO_EXT_S)
        except Exception as e:  # noqa — не нарисовался: обычная энд-карта
            print('«Финал» не нарисовался, ставлю обычную энд-карту:', str(e)[:300], flush=True)
    # наезды: edl.zoom = 'auto' (по умолчанию: камера или экран — определяем по кадрам), 'cuts', 'activity', 'off'
    zmode, zs, zinfo = str(edl.get('zoom', 'auto') or 'off'), [], None
    if zmode in ('auto', 'cuts', 'activity') and np is not None and not edl.get('only_shorts'):
        prog(label='Смотрю запись: камера или экран, где наезды', pct=3)
        try:
            rdur = probe(raw)['duration']
            zinfo = screen_share(share_src(raw), rdur) if zmode == 'auto' else None
            if zmode == 'activity' or (zinfo is not None and zinfo > .25):
                zs = activity_zooms(raw, keep, total, intro_s, rdur)
                if edl.get('word_zoom', True) and edl.get('words'):   # 06.12: «смотрите сюда» — наезд туда, где курсор
                    try:
                        zs, wz = word_zooms(raw, keep, edl.get('words'), zs, total, intro_s, gaps)
                        print('наезды по словам: +%d' % wz, flush=True)
                    except Exception as e:  # noqa
                        print('наезды по словам не посчитались:', e, flush=True)
            elif zmode == 'cuts' or (zinfo is not None and zinfo < .08):
                zs = cut_zooms(keep, intro_s)
            print('наезды: режим %s, ровных блоков %s, наездов %d' % (zmode, zinfo, len(zs)), flush=True)
        except Exception as e:  # не посчитались — монтируем без них
            print('наезды не посчитались, монтирую без них:', e, flush=True)
            warn('Наезды не посчитались — монтирую без них')
            zs = []
    # 06.12 NODA: ключи и токены на записи экрана ноутбука — замазать (edl.keyguard, переключатель «Замазывать ключи»)
    kg_spans, kg_info = [], None
    if edl.get('keyguard') and keyguard is not None and np is not None and shutil.which('tesseract') and not edl.get('only_shorts'):
        prog(label='Ищу ключи и токены на экране, чтобы замазать', pct=4)
        try:
            kg = keyguard_scan(ep, raw)
            kg_spans = keyguard.to_out(kg['hits'], keep, lambda r: (lambda o: gapped(o, gaps) if o is not None else None)(raw_to_out(r, keep)))
            kg_info = {'frames': kg['frames'], 'found': len(kg['hits']), 'spans': len(kg_spans), 'kinds': sorted({h['kind'] for h in kg['hits']}),
                       'reused': kg.get('reused')}
            if kg_spans:
                warn('Замазал ключи и токены на экране: %d мест — проверь глазами в превью' % len(kg_spans))
        except Exception as e:  # не вышло — монтаж без замазывания, но с предупреждением
            print('проверка ключей не сработала:', e, flush=True)
            warn('Проверка ключей на экране не сработала — посмотри превью глазами')
            kg_info = {'error': str(e)[:200]}
    elif edl.get('keyguard'):
        warn('Проверка ключей недоступна на сервере (нет Tesseract) — посмотри превью глазами')
        kg_info = {'error': 'нет tesseract'}
    # 06.12 NODA: запись экрана телефона рядом с ноутбуком (подпапка выпуска; phone.mp4 и multicam.json сделал /drive/fetch)
    mc_lay, mc_info, mc_path, mc_ar = None, None, os.path.join(d, 'phone.mp4'), 886 / 1920.0
    if multicam is not None and np is not None and edl.get('multicam', True) is not False and os.path.isfile(mc_path) \
            and os.path.isfile(os.path.join(d, 'multicam.json')) and not edl.get('only_shorts'):
        try:
            with open(os.path.join(d, 'multicam.json'), encoding='utf-8') as f_:
                mcj = json.load(f_)
            if mcj.get('ok'):
                if mcj.get('phone_w') and mcj.get('phone_h'):   # телефон боком — окно шире и ниже
                    mc_ar = float(mcj['phone_w']) / float(mcj['phone_h'])
                prog(label='Раскладка: где телефон сбоку, где крупно', pct=4)
                mc_lay = multicam.plan(mcj, edl.get('words'), total, intro_s,
                                       lambda t: out_to_raw(ungapped(t, gaps), keep), zs, edl.get('multicam_opts'))
                if mc_lay:
                    mc_info = {'side': len(mc_lay['side']), 'focus': len(mc_lay['focus']), 'shown_s': mc_lay['shown_s'],
                               'offset': mcj.get('offset'), 'ppm': mcj.get('ppm')}
                    print('телефон в кадре: сбоку %d раз, крупно %d раз, всего %.0f с' % (len(mc_lay['side']), len(mc_lay['focus']), mc_lay['shown_s']), flush=True)
                    if not mc_lay['side'] and not mc_lay['focus']:
                        mc_lay = None
        except Exception as e:  # не посчиталось — монтаж без телефона
            print('раскладка телефона не посчиталась, монтирую без него:', e, flush=True)
            warn('Раскладка телефона не посчиталась — монтирую по записи ноутбука')
            mc_lay = None
    bleeps = mat_spans(edl.get('words')) if edl.get('bleep', True) else []  # мат — запикать
    bleeps = bleeps and tight_bleeps(ep, keep, bleeps, real, gaps_a)      # 28.12: писк — пока слышно слово, а не до конца паузы за ним
    quiet = []   # 14.12: под «Радаром» и заставкой в начале — без микрофона ведущего (edl.stinger_quiet, нет ключа — включено)
    if edl.get('stinger_quiet', True):
        try:
            quiet = quiet_spans(ins, edl.get('words'), intro_s if ('intro' in ov) else 0.0, gaps)
        except Exception as e:  # не посчиталось — звук как раньше
            print('тишина под «Радаром» не посчиталась:', e, flush=True)
            quiet = []
    has_intro = 'intro' in ov
    has_bump = 'outro' in ov and (has_intro or bool(edl.get('no_intro')))
    vtotal = total + (OUTRO_EXT_S if has_bump else 0.0)   # длина видео: с энд-картой — на 5 с дольше
    # звуки монтажа (секунда, звук, громкость) — по всем вставкам сразу: в монтаже по кускам видео собирается частями, а звук — целиком
    sfx_ev = []
    for it in ins:
        at = grid(it.get('at_ms', 0) / 1000)
        kind = str(it.get('kind') or '')
        is_video = os.path.splitext(it['path'])[1].lower() in VIDEO_EXT
        if it.get('snd') and hop is not None and os.path.isfile(str(it['snd'])):   # сцена (scenes/): её звук — своей дорожкой, громкость — «Умный звук»
            sfx_ev.append((at, hop.load(it['snd']), HOP_GAIN))
        elif it.get('hop') is not None:   # «Перелёт»: его звук — готовой дорожкой
            sfx_ev.append((max(0.0, at - it['hop']), hop.load(it['hop_wav']), HOP_GAIN))
        elif kind == 'stinger':   # «Радар»: вжух на входе, писк на каждой точке, вжух на выходе
            sfx_ev.append((at - .05, 'whoosh', .14))
            if stinger is not None:
                sfx_ev += [(at + pt, 'ping%d' % pk, .1) for pt, pk in stinger.ping_times(st_speed)]
            sfx_ev.append((at + max(.5, it.get('dur_ms', 1700) / 1000.0) - .35, 'whoosh_out', .1))
        elif kind == 'chapter' and is_video:
            sfx_ev.append((at - .28, 'whoosh', .13))
        elif kind in gfx.OVERLAY_KINDS and is_video:
            sfx_ev.append((at + .06, 'pop', .14))
        else:
            sfx_ev.append((at - .22, 'whoosh', .075))
    if edl.get('exit_fx'):  # уход вставки: тихий «вжух», только если после неё снова ведущий (следующая вставка не сразу)
        spans = sorted((grid(i.get('at_ms', 0) / 1000), max(1.0, float(i.get('dur_ms', 6000)) / 1000), str(i.get('kind') or ''))
                       for i in ins if str(i.get('kind') or '') not in gfx.OVERLAY_KINDS)
        for n_, (a_, d_, k_) in enumerate(spans):
            nxt = next((x[0] for x in spans[n_ + 1:] if x[0] > a_), None)
            if k_ not in ('chapter', 'stinger') and (nxt is None or nxt - (a_ + d_) >= 0.6):
                sfx_ev.append((a_ + d_ - .38, 'whoosh_out', .05))
    if 'cta' in ov:
        sfx_ev += [(cta_at + .08, 'pop', .14), (cta_at + .9, 'pop', .07), (cta_at + 1.48, 'click', .2), (cta_at + 2.18, 'click', .2),
                   (cta_at + 2.84, 'click', .2), (cta_at + 2.9, 'ding', .1)]
    if has_bump:
        sfx_ev += ([] if not has_intro else [(0.0, hop.load(hop_r['intro'][1]), HOP_GAIN)] if hop_intro else [(INTRO_S - 1.0, 'whoosh', .13)]) + ([(total, hop.load(end_wav), HOP_GAIN)] if end_wav and hop is not None else [(total - .1, 'whoosh', .12)])
        if radar_intro and stinger is not None:   # заставка выпуска — «Радар»: писк точек и вжух в начале
            sfx_ev += [(0.0, 'whoosh', .12)] + [(pt, 'ping%d' % pk, .1) for pt, pk in stinger.ping_times()]
    # субтитры снизу на длинном видео — из нашей же расшифровки (бесплатно)
    subs_ass = os.path.join(out, 'subs_wide.ass')
    czones = []
    if str(edl.get('pip_look') or '') == '2' and not edl.get('only_shorts') and not edl.get('_safe'):   # 23.12: строка не заходит под окошко, на светлом — тёмные буквы
        try:
            czones = cap_zones(join_inserts(ins), edl)
        except Exception as e:  # noqa
            print('субтитры по вставкам не вышли, ставлю прежние:', str(e)[:200], flush=True)
    has_subs = bool(words_to_ass_wide(cap['words'], subs_ass, ass_color(brand.get('accent_color')), zones=czones) or srt_to_ass_wide(cap['srt'], subs_ass))
    tmp_files = list(ov.values()) + [it['path'] for it in ins if it.get('hop') is not None]
    pip2 = None      # 23.12: новый вид окошка ведущего (edl.pip_look = 2); не вышло — прежнее окошко
    if str(edl.get('pip_look') or '') == '2' and not edl.get('only_shorts'):
        try:
            screen = zinfo is not None and zinfo > .25     # запись экрана: лицо в уголке не вырезаем
            face = None if (screen or vertical is None) else host_face(raw, out)
            mp_, fp_ = pip_assets(out)
            pip2 = {'crop': pip_crop(face), 'mask': mp_, 'frame': fp_}
            tmp_files += [mp_, fp_]
        except Exception as e:  # noqa
            print('новое окошко ведущего не собралось, ставлю прежнее:', str(e)[:200], flush=True)
            pip2 = None
    corner_r = []
    if np is not None and not edl.get('only_shorts') and not edl.get('_safe'):
        try:
            corner_r = corner_faces(raw, ins, keep, gaps)
            corner_r and print('карточка в углу мешала лицу:', corner_r, flush=True)
        except Exception as e:  # noqa — карточки там же, где были
            print('лицо под карточкой не проверилось:', str(e)[:200], flush=True)
    ins_j = join_inserts(ins) if pip2 and not edl.get('_safe') else ins      # только картинка: звук, субтитры и шортсы считают по плану
    cache = {}

    def once(key, fn):
        """Заготовки вставок (фоны, маски, длительности) — один раз на ролик, даже если граф собирается по кускам."""
        if key not in cache:
            try:
                cache[key] = (True, fn())
            except Exception as e:  # noqa
                cache[key] = (False, e)
        ok, v = cache[key]
        if not ok:
            raise v
        return v

    gms = gap_ms_map(edl)
    sub_acc = ass_color(brand.get('accent_color'))

    def local_view(Z, L1):
        """10.12, куски по склейкам записи: всё, что в графе куска зависит от времени, — от начала куска (Z — где он
        начинается в ролике по плану монтажа). Вставки считаются в целых мс плана: вырез раньше сдвигает и кусок,
        и его вставки на одно и то же число мс — граф куска совпадает с прошлой сборкой, кусок берётся готовым.
        Фон карточки и заставки главы — по месту в записи (_raw), а не в ролике."""
        Zms = int(round(Z * 1000))
        lo, hi = -3.0, L1 + 3.0
        ins_l = []
        for it in ins_j:
            a_ms = int(round(float(it.get('at_ms', 0))))
            ins_l.append(dict(it, at_ms=a_ms - Zms, _raw=grid(out_to_raw(ungapped(a_ms / 1000.0, gaps), keep))))
        zs_l = [(S - Z, E - Z, z_, cx, cy, T_) for S, E, z_, cx, cy, T_ in zs if S - Z < hi and E + T_ - Z > lo]
        kg_l = [dict(s_, a=round(s_['a'] - Z, 3), b=round(s_['b'] - Z, 3)) for s_ in kg_spans if s_['b'] - Z > lo and s_['a'] - Z < hi]
        lay_l = None
        if mc_lay:
            def lw(xs):
                return [(round(x[0] - Z, 3), round(x[1] - Z, 3)) + tuple(x[2:]) for x in (xs or []) if x[1] - Z > lo - 1 and x[0] - Z < hi]
            lay_l = dict(mc_lay, side=lw(mc_lay.get('side')), focus=lw(mc_lay.get('focus')))
        sw_l = [[a_ - Z, b_ - Z, sp_] for a_, b_, sp_ in speed_win if b_ - Z > lo and a_ - Z < hi]
        subs_l = ''
        if has_subs:   # свои субтитры куска: только его реплики, время от начала куска
            pth = os.path.join(out, 'subs_k%d.ass' % Zms)
            span = int((L1 + 1.0) * 1000)
            ok_ = (words_to_ass_wide(cap['words'], pth, sub_acc, Zms, span, czones) if wide_cues(cap['words'])
                   else srt_to_ass_wide(cap['srt'], pth, Zms, span))
            if ok_:
                subs_l = pth
                if pth not in tmp_files:
                    tmp_files.append(pth)
        return (ins_l, zs_l, kg_l, lay_l, sw_l, (cta_at - Z) if cta_at is not None else None, total - Z, vtotal - Z, subs_l)

    def vgraph(T0=0.0, T1=None, part=None, last=True):
        """Граф видео. Без part — весь ролик (как раньше). С part = (seek, куски записи) — окно ролика [T0, T1):
        в графе только вставки этого окна, время кадров — как в целом ролике, поэтому все тайминги остаются прежними.
        part[3] = Z (10.12, куски по склейкам записи): время в графе — от начала куска, Z — где кусок начинается в ролике
        (по плану монтажа). Тогда граф куска не зависит от того, что вырезали раньше, — и кусок берётся готовым."""
        Z = part[3] if (part and len(part) > 3) else None
        if Z is None:
            ins_v, zs_v, kg_v, lay_v, sw_v, cta_v, total_v, vtotal_v, subs_v, z0 = \
                ins_j, zs, kg_spans, mc_lay, speed_win, cta_at, total, vtotal, (subs_ass if has_subs else ''), T0
        else:
            ins_v, zs_v, kg_v, lay_v, sw_v, cta_v, total_v, vtotal_v, subs_v = local_view(Z, T1)
            z0 = Z
        use_ph = bool(lay_v) and multicam.needed(lay_v, T0, T1 if T1 is not None else vtotal_v)
        if part:
            ss, pk = part[0], part[1]
            h0 = part[2] if len(part) > 2 else 0.0
            hl = sum(seg_len(p) for p in pk)
            local = [(h - h0, d) for h, d in gaps if h0 - 1e-6 <= h < h0 + hl - 1e-6]
            if Z is not None:   # 10.12: место вклейки в куске — от мс плана (не от сетки кадров всего ролика)
                h0ms = int(round(h0 * 1000))
                local = [(max(0.0, (gms[h] - h0ms) / 1000.0) if h in gms else h - h0, d) for h, d in gaps if h0 - 1e-6 <= h < h0 + hl - 1e-6]
            args = ['ffmpeg', '-y', '-v', 'error', '-ss', '%.4f' % ss, '-t', '%.3f' % (max(p[1] for p in pk) - ss + 1.0), '-i', raw]
            if use_ph:   # телефон — вход 1, режется теми же кусками: его время уже как у ноутбука
                args += IN1 + ['-ss', '%.4f' % ss, '-t', '%.3f' % (max(p[1] for p in pk) - ss + 1.0), '-i', mc_path]
            e = sel_expr([(a - ss, b - ss, sp) for a, b, sp in pk])
        else:
            args, e, local = ['ffmpeg', '-y', '-v', 'error', '-i', raw], expr, list(gaps)
            if use_ph:
                args += IN1 + ['-i', mc_path]
        off = int(round(T0 * FPS))
        fl = ["[0:v]fps=%d:start_time=0,select='%s',setpts=N/%d/TB,scale=%d:%d:force_original_aspect_ratio=decrease,pad=%d:%d:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,format=yuv420p[bh]"
              % (FPS, e, FPS, W, H, W, H)]
        gap_video('bh', 'bg', local, fl)   # вклейки под «Радар» (пусто — как раньше)
        if kg_v:   # 06.12: ключи на экране — мозаика до наезда (наезд не раскрывает ключ)
            kl = keyguard.graph(fl, kg_v, 'bg', T0, T1 if T1 is not None else vtotal_v, W, H)
            fl.append('[%s]null[bgk]' % kl)
        fl += ['[%s]split=2[b0][pipsrc]' % ('bgk' if kg_v else 'bg'),
              ('[pipsrc]%sscale=%d:%d:force_original_aspect_ratio=increase:flags=bicubic,crop=%d:%d,setsar=1,format=yuva420p[pip]'
               % (('crop=%d:%d:%d:%d,' % pip2['crop']) if pip2['crop'] else '', PIP2_W, PIP2_H, PIP2_W, PIP2_H)) if pip2 else
              '[pipsrc]scale=520:-2,setsar=1%s[pip]' % ((',setpts=(N+%d)/%d/TB' % (off, FPS)) if off else '')]
        bl = 'b0'
        if zs_v:
            fl.append('[b0]%s,setsar=1,format=yuv420p[bz]' % zoom_filter(zs_v, off))
            bl = 'bz'
        if off:  # кусок: время кадров — как в целом ролике
            fl.append('[%s]setpts=(N+%d)/%d/TB[bt]' % (bl, off, FPS))
            bl = 'bt'
        if use_ph:   # 06.12 NODA: телефон как есть — сбоку или крупно в центре (ноутбук под ним размыт); поверх наезда, под вставками
            fl.append("[1:v]fps=%d:start_time=0,select='%s',setpts=N/%d/TB,setsar=1,format=yuv420p[ph0]" % (FPS, e, FPS))
            gap_video('ph0', 'ph1', local, fl, pre='gp')
            if off:
                fl.append('[ph1]setpts=(N+%d)/%d/TB[ph2]' % (off, FPS))
            else:
                fl.append('[ph1]null[ph2]')
            bl = multicam.graph(fl, lay_v, bl, 'ph2', T0, T1 if T1 is not None else vtotal_v, W, H, ar=mc_ar)
        if sw_v:  # пометка «×3» в правом верхнем углу, пока идёт ускоренный кусок
            fl.append("[%s]drawtext=fontfile=%s:text='×%d':fontsize=60:fontcolor=white:box=1:boxcolor=black@0.55:boxborderw=18:x=w-tw-70:y=70:enable='%s'[bs]"
                      % (bl, FONT, sw_v[0][2], '+'.join('between(t,%.3f,%.3f)' % (a, b) for a, b, _ in sw_v)))
            bl = 'bs'
        fl.append('[%s]null[base]' % bl)
        cur, pip_on, nin = 'base', [], (2 if use_ph else 1)  # nin — номер следующего входа ffmpeg (0 — исходник, 1 — телефон)
        for k, it in enumerate(ins_v, start=1):
            if it.get('hop') is not None:      # «Перелёт» — ниже: поверх вставок и окошка ведущего
                continue
            at, du = grid(it.get('at_ms', 0) / 1000), max(1.0, float(it.get('dur_ms', 6000)) / 1000)
            hold_s = float(it.get('_hold') or 0)      # следующая вставка вплотную: эта держится под ней, а не гаснет
            if T1 is not None and (at + du + hold_s < T0 - 0.5 or at > T1 + 0.5):
                continue  # вставка не в этом куске
            kind = str(it.get('kind') or '')
            is_video = os.path.splitext(it['path'])[1].lower() in VIDEO_EXT
            if kind == 'chapter' and is_video:
                # заставка главы: это же место записи размыто и затонировано в цвет канала, сверху — плашка с названием.
                # Фон готовим заранее отдельным коротким роликом: раньше каждая заставка открывала в общем графе всю запись
                # ещё раз — на 4K с 13 главами это больше 6 ГБ памяти. Не вышел фон — плашка идёт прямо поверх ведущего.
                fd = min(0.3, du / 3)
                base_k = cur
                try:
                    bgp = once(('chap', k), lambda: chapter_bg(raw, it['_raw'] if '_raw' in it else out_to_raw(ungapped(at, gaps), keep),
                                                               du + 0.5 + hold_s, os.path.join(out, 'chap_bg_%d.mp4' % k), bgc))
                    if bgp not in tmp_files:
                        tmp_files.append(bgp)
                    args += IN1 + ['-i', bgp]
                    fl.append("[%d:v]format=yuva420p,fade=t=in:st=0:d=%.2f:alpha=1%s,setpts=PTS-STARTPTS+%.3f/TB[cb%d]"
                              % (nin, fd, '' if hold_s else ',fade=t=out:st=%.3f:d=%.2f:alpha=1' % (max(0.0, du - fd), fd), at, k))
                    nin += 1
                    fl.append("[%s][cb%d]overlay=eof_action=pass:enable='between(t,%.3f,%.3f)'[cm%d]" % (cur, k, at, at + du + hold_s, k))
                    base_k = 'cm%d' % k
                except Exception as e:
                    print('фон заставки главы не вышел, ставлю плашку прямо на видео:', e, flush=True)
                args += IN1 + ['-i', it['path']]
                fl.append('[%d:v]format=rgba,setpts=PTS-STARTPTS+%.3f/TB[ct%d]' % (nin, at, k))
                nin += 1
                fl.append("[%s][ct%d]overlay=eof_action=pass:enable='between(t,%.3f,%.3f)'[v%d]" % (base_k, k, at, at + du, k))
                cur = 'v%d' % k
                continue
            if kind in gfx.OVERLAY_KINDS and is_video:
                # надпись поверх ведущего (плашка снизу, крупное слово): без «картинки в картинке», выход анимирован в самом ролике;
                # если план укоротил её — мягко гасим к концу
                args += IN1 + ['-i', it['path']]
                ti = nin
                nin += 1
                try:
                    md = once(('dur', k), lambda: float(probe(it['path'])['duration']))
                except Exception:
                    md = du
                dd = min(du, md)
                ch = '[%d:v]format=rgba' % ti
                if dd < md - .2:
                    ch += ',fade=t=out:st=%.3f:d=0.25:alpha=1' % max(0.0, dd - .25)
                fl.append(ch + ',setpts=PTS-STARTPTS+%.3f/TB[ot%d]' % (at, k))
                fl.append("[%s][ot%d]overlay=eof_action=pass:enable='between(t,%.3f,%.3f)'[v%d]" % (cur, k, at, at + dd, k))
                cur = 'v%d' % k
                continue
            fd = min(0.4, du / 2)  # плавный въезд/уезд (кроссфейд поверх ведущего)
            du += hold_s
            fout = '' if hold_s else ',fade=t=out:st=%.3f:d=%.2f:alpha=1' % (max(0.0, du - fd), fd)
            stay = 'tpad=stop_mode=clone:stop_duration=%.3f,' % (hold_s + .1) if hold_s else ''      # видео под следующей вставкой стоит на последнем кадре
            mw, mh = (0, 0)
            if kind not in gfx.CARD_KINDS:
                try:
                    mw, mh = once(('size', k), lambda: (lambda pr: (pr['width'], pr['height']))(probe(it['path'])))
                except Exception:
                    mw, mh = 0, 0
            # фото, скрин и вертикальное/квадратное видео — карточкой со скруглением и тенью поверх размытой записи (как в новостях);
            # горизонтальное видео — на весь кадр, своя графика — как есть
            as_card = kind not in gfx.CARD_KINDS and (not is_video or (mw and mh and mw / float(mh) < 1.5))
            # 18.12 «Ведущий крупно, вставка в углу» (К5 layout 'corner', fx_corner): карточка справа сверху поверх живого ведущего
            corner = as_card and it.get('layout') == 'corner'
            # документ (скрин статьи, пост) — ведущий в окошке в углу, карточка левее (переключатель «Ведущий в окошке на документах»)
            pip_doc = (not corner) and bool(edl.get('pip_docs')) and (kind == 'screenshot' or bool(edl.get('pip_mix'))) and it.get('layout', 'full_pip') != 'full'
            if as_card:
                cw, ch, cx, cy = corner_geom(mw, mh) if corner else card_geom(mw, mh, pip_doc, (PIP2_W + 2 * PIP2_PAD) if pip2 else 0)
                if corner and it.get('corner_x') is not None:
                    cx = it['corner_x']
                nf = max(1, int(round(du * FPS)))
                try:
                    if corner:   # ведущий на весь кадр — размытый фон под карточкой не нужен
                        mask_p, shadow_p, bg_p = once(('card', k), lambda: card_assets(out, k, cw, ch) + (None,))
                    else:
                        mask_p, shadow_p, bg_p = once(('card', k), lambda: card_assets(out, k, cw, ch) + (
                            card_bg(raw, it['_raw'] if '_raw' in it else out_to_raw(ungapped(at, gaps), keep), os.path.join(out, 'card_bg_%d.jpg' % k), bgc),))
                except Exception as e:  # без Pillow или без кадра — обычная вставка на весь кадр
                    print('карточка не собралась, ставлю на весь кадр:', e, flush=True)
                    as_card = corner = False
            if as_card:
                for f_ in (mask_p, shadow_p, bg_p):
                    if f_ and f_ not in tmp_files:
                        tmp_files.append(f_)
                if corner:
                    bI, sI, mI, vI = None, nin, nin + 1, nin + 2
                    nin += 3
                    args += IN1 + ['-i', shadow_p] + IN1 + ['-i', mask_p]
                else:
                    bI, sI, mI, vI = nin, nin + 1, nin + 2, nin + 3
                    nin += 4
                    args += IN1 + ['-i', bg_p] + IN1 + ['-i', shadow_p] + IN1 + ['-i', mask_p]
                if is_video:
                    args += IN1 + ['-stream_loop', '-1', '-t', '%.3f' % (du - hold_s), '-i', it['path']]
                    fl.append("[%d:v]fps=%d,%sscale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,setsar=1,format=yuva420p[km%d]"
                              % (vI, FPS, stay, cw, ch, cw, ch, k))
                elif kind == 'screenshot':  # документ (скрин статьи, пост): без наезда — текст стоит ровно, не «дрожит» (04.12)
                    args += IN1 + ['-i', it['path']]
                    fl.append("[%d:v]scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,setsar=1,loop=loop=%d:size=1:start=0,"
                              "setpts=N/%d/TB,format=yuva420p[km%d]" % (vI, cw, ch, cw, ch, nf, FPS, k))
                else:  # фото: внутри карточки медленный наезд. Запас ×4 (было ×2): zoompan ставит кадр по целым точкам — при ×2 картинка
                    # заметно «дрожала» на полпикселя (замер 04.12: ×2 — 0,47 px, ×4 — 0,24 px); ×4 дольше на ~2–3 с на фото
                    # 04.12 вечер: переменная называлась zs — как список наездов камеры выше; сборка падала «cannot access local variable 'zs'»
                    sup = 4 if cw * 4 <= 6400 else 3
                    args += IN1 + ['-i', it['path']]
                    fl.append(("[%d:v]scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,setsar=1,"
                               "zoompan=z='1+0.07*on/%d':d=%d:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=%dx%d:fps=%d,format=yuva420p[km%d]")
                              % (vI, cw * sup, ch * sup, cw * sup, ch * sup, nf, nf, cw, ch, FPS, k))
                fl.append('[%d:v]format=gray,loop=loop=%d:size=1:start=0,setpts=N/%d/TB[kk%d]' % (mI, nf, FPS, k))
                fl.append('[km%d][kk%d]alphamerge[kc%d]' % (k, k, k))
                fl.append('[%d:v]format=rgba,loop=loop=%d:size=1:start=0,setpts=N/%d/TB[ks%d]' % (sI, nf, FPS, k))
                lay = "[ks%d][kc%d]overlay=%d:%d:shortest=1,format=rgba" % (k, k, CARD_M, CARD_M)
                bd = once(('badge', k), lambda: badge_png(out, k, it['badge'], cw - 44)) if it.get('badge') else None
                if bd:       # подпись плашкой — в нижнем левом углу карточки
                    if bd[0] not in tmp_files:
                        tmp_files.append(bd[0])
                    args += IN1 + ['-i', bd[0]]
                    fl.append(lay + '[kq%d]' % k)
                    fl.append('[%d:v]format=rgba,loop=loop=%d:size=1:start=0,setpts=N/%d/TB[kd%d]' % (nin, nf, FPS, k))
                    lay = '[kq%d][kd%d]overlay=%d:%d:shortest=1,format=rgba' % (k, k, CARD_M + 22, CARD_M + ch - 22 - bd[2])
                    nin += 1
                elif it.get('badge'):  # запасной путь: подпись drawtext
                    tf = os.path.join(out, 'badge_%d.txt' % k)
                    with open(tf, 'w', encoding='utf-8') as f:  # узкая карточка (вертикальное видео) — подпись короче
                        f.write(str(it['badge'])[:max(14, min(90, int((cw - 70) / 17)))])
                    if tf not in tmp_files:
                        tmp_files.append(tf)
                    lay += (',drawtext=fontfile=%s:textfile=%s:fontsize=30:fontcolor=white:box=1:boxcolor=black@0.55:boxborderw=12:x=%d:y=%d-th'
                            % (FONT, tf, CARD_M + 26, CARD_M + ch - 26))
                fl.append(lay + '[kl%d]' % k)
                if corner:   # карточка (с тенью) сама по себе, на месте в углу; въезд — плавное появление
                    fl.append(("[kl%d]format=yuva420p,fade=t=in:st=0:d=%.2f:alpha=1%s,"
                               "setpts=PTS-STARTPTS+%.3f/TB[i%d]") % (k, fd, fout, at, k))
                    fl.append("[%s][i%d]overlay=x=%d:y=%d:eof_action=pass:enable='between(t,%.3f,%.3f)'[v%d]"
                              % (cur, k, cx - CARD_M, cy - CARD_M, at, at + du, k))
                    cur = 'v%d' % k
                    continue
                fl.append('[%d:v]loop=loop=%d:size=1:start=0,setpts=N/%d/TB,format=yuv420p[kb%d]' % (bI, nf, FPS, k))
                # уход вставки (переключатель «Уход вставки»): карточка уезжает вниз, пока гаснет
                y_out = ("+70*max(0,(t-%.3f)/%.2f)" % (max(0.0, du - fd), fd)) if edl.get('exit_fx') and not hold_s else ''
                fl.append(("[kb%d][kl%d]overlay=x=%d:y='%d+30*max(0,1-t/0.45)%s':shortest=1,format=yuva420p,"
                           "fade=t=in:st=0:d=%.2f:alpha=1%s,setpts=PTS-STARTPTS+%.3f/TB[i%d]")
                          % (k, k, cx - CARD_M, cy - CARD_M, y_out, fd, fout, at, k))
                fl.append("[%s][i%d]overlay=eof_action=pass:enable='between(t,%.3f,%.3f)'[v%d]" % (cur, k, at, at + du, k))
                cur = 'v%d' % k
                if pip_doc:
                    pip_on.append((at, at + du))
                continue
            ii = nin
            nin += 1
            if is_video and kind in gfx.CARD_KINDS:  # анимированная карточка: появляется один раз, дальше — лёгкий наезд
                args += IN1 + ['-t', '%.3f' % du, '-i', it['path']]
                try:  # план держит карточку дольше, чем длится её ролик (длинные вставки, 30.11), — последний кадр стоит до конца
                    md = once(('dur', k), lambda: float(probe(it['path'])['duration']))
                except Exception:
                    md = du
                hold = ('tpad=stop_mode=clone:stop_duration=%.3f,' % (du - md + 0.1)) if du > md + 0.05 else ''
                ch = ("[%d:v]fps=%d,%sscale=%d:%d,zoompan=z='min(1.0+%s)':d=1:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=%dx%d:fps=%d,setsar=1"
                      % (ii, FPS, hold, W * 2, H * 2, '0.00012*on,1.02' if kind == 'map' else '0.00045*on,1.05', W, H, FPS))   # у карты свой наезд, табличка — у края кадра
            elif is_video:  # горизонтальное видео — на весь кадр без полос
                args += IN1 + ['-stream_loop', '-1', '-t', '%.3f' % (du - hold_s), '-i', it['path']]
                ch = '[%d:v]fps=%d,%sscale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,setsar=1' % (ii, FPS, stay, W, H, W, H)
            else:  # картинка своей графики (запасной вариант без анимации) — на весь кадр с лёгким наездом
                args += IN1 + ['-loop', '1', '-framerate', str(FPS), '-t', '%.3f' % du, '-i', it['path']]
                ch = ("[%d:v]fps=%d,scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,"
                      "zoompan=z='min(1.0+0.00060*on,1.10)':d=1:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=%dx%d:fps=%d,setsar=1"
                      % (ii, FPS, W * 2, H * 2, W * 2, H * 2, W, H, FPS))
            ch += ',format=yuva420p,fade=t=in:st=0:d=%.2f:alpha=1%s' % (fd, fout)
            bd = once(('badge', k), lambda: badge_png(out, k, it['badge'], W - 120)) if it.get('badge') else None
            if bd:   # на весь кадр подпись — слева сверху: внизу субтитры и окошко ведущего
                if bd[0] not in tmp_files:
                    tmp_files.append(bd[0])
                args += IN1 + ['-i', bd[0]]
                fl.append(ch + ',setpts=PTS-STARTPTS[kq%d]' % k)
                fl.append('[%d:v]format=rgba,loop=loop=%d:size=1:start=0,setpts=N/%d/TB,fade=t=in:st=0:d=%.2f:alpha=1%s[kd%d]'
                          % (nin, int(round(du * FPS)) + 2, FPS, fd, fout, k))
                ch = '[kq%d][kd%d]overlay=44:40:eof_action=pass,format=yuva420p' % (k, k)
                nin += 1
            elif it.get('badge'):  # запасной путь: подпись drawtext
                tf = os.path.join(out, 'badge_%d.txt' % k)
                with open(tf, 'w', encoding='utf-8') as f:
                    f.write(str(it['badge'])[:90])
                if tf not in tmp_files:
                    tmp_files.append(tf)
                ch += ',drawtext=fontfile=%s:textfile=%s:fontsize=34:fontcolor=white:box=1:boxcolor=black@0.6:boxborderw=14:x=40:y=h-th-48' % (FONT, tf)
            fl.append(ch + ',setpts=PTS-STARTPTS+%.3f/TB[i%d]' % (at, k))
            fl.append("[%s][i%d]overlay=eof_action=pass:enable='between(t,%.3f,%.3f)'[v%d]" % (cur, k, at, at + du, k))
            cur = 'v%d' % k
            if it.get('layout', 'full_pip') != 'full':
                pip_on.append((at, at + du))
        pip_en = '+'.join('between(t,%.3f,%.3f)' % x for x in pip_on)
        if pip_on and pip2:  # 23.12: окошко со скруглением, обводкой и тенью; лицо крупнее; въезжает снизу
            args += IN1 + ['-i', pip2['frame']] + IN1 + ['-i', pip2['mask']]
            nfr = int(round(((T1 if T1 is not None else vtotal_v) - T0 + 2.0) * FPS))
            fl.append('[%d:v]format=gray,loop=loop=%d:size=1:start=0,setpts=N/%d/TB[pm]' % (nin + 1, nfr, FPS))
            fl.append('[pip][pm]alphamerge[pv]')
            fl.append('[%d:v]format=rgba,loop=loop=%d:size=1:start=0,setpts=N/%d/TB[pf]' % (nin, nfr, FPS))
            fl.append('[pf][pv]overlay=%d:%d:shortest=1,format=rgba,setpts=(N+%d)/%d/TB[pw]' % (PIP2_M, PIP2_M, off, FPS))
            nin += 2
            fl.append("[%s][pw]overlay=x=%d:y='%s':eof_action=pass:enable='%s'[vbody]"
                      % (cur, W - PIP2_PAD - PIP2_W - PIP2_M, pip_slide(sorted(pip_on), H - PIP2_PAD - PIP2_H - PIP2_M), pip_en))
        elif pip_on:  # ведущий в углу поверх вставки
            fl.append("[%s][pip]overlay=W-w-40:H-h-40:enable='%s'[vbody]" % (cur, pip_en))
        else:
            fl += ['[%s]null[vbody]' % cur, '[pip]nullsink']
        vlast = 'vbody'
        for k, it in enumerate(ins_v, start=1):   # 27.12 «Перелёт»: прозрачный ролик поверх записи, под субтитрами
            if it.get('hop') is None:
                continue
            h0, hn = grid(it.get('at_ms', 0) / 1000) - it['hop'], it.get('hop_len') or hop.T_LEN      # 28.12: длинный заголовок стоит дольше
            if T1 is not None and (h0 + hn < T0 - 0.5 or h0 > T1 + 0.5):
                continue
            args += IN1 + ['-i', it['path']]
            fl.append('[%d:v]format=yuva420p,settb=AVTB,setpts=PTS-STARTPTS+%.4f/TB[hp%d]' % (nin, h0 - hop.EARLY, k))
            nin += 1
            fl.append("[%s][hp%d]overlay=eof_action=pass:enable='between(t,%.4f,%.4f)'[vh%d]" % (vlast, k, h0 - hop.EARLY, h0 + hn - hop.EARLY, k))
            vlast = 'vh%d' % k
        if 'cta' in ov and (T1 is None or (cta_v < T1 + 0.5 and cta_v + CTA_S > T0 - 0.5)):  # плашка «лайк и подписка» — под субтитрами
            args += IN1 + ['-i', ov['cta']]
            fl.append('[%d:v]format=rgba,setpts=PTS-STARTPTS+%.3f/TB[cta]' % (nin, cta_v))
            nin += 1
            fl.append("[%s][cta]overlay=eof_action=pass:enable='between(t,%.3f,%.3f)'[vcta]" % (vlast, cta_v, cta_v + CTA_S))
            vlast = 'vcta'
        if subs_v:
            fl.append('[%s]subtitles=%s[vout]' % (vlast, subs_v))
            vlast = 'vout'
        # заставка и энд-карта в теме выпуска. Тайминги не сдвигаются: заставка — поверх первых секунд, энд-карта — после конца
        if has_bump:
            if has_intro and z0 < INTRO_S:
                args += IN1 + ['-i', ov['intro']]
                fl.append(('[%d:v]format=yuva420p,settb=AVTB,setpts=PTS-STARTPTS-' + '%.4f/TB[bi]' % hop.EARLY) % nin if hop_intro else '[%d:v]format=rgba,setpts=PTS-STARTPTS[bi]' % nin)
                nin += 1
                fl.append("[%s][bi]overlay=eof_action=pass:enable='between(t,0,%.3f)'[vbi]" % (vlast, INTRO_S))
                vlast = 'vbi'
            if last:
                # ролик продлеваем «холстом» нужной длины: сверху выпуск с удержанием последнего кадра (tpad+overlay в ffmpeg обрывает видео)
                args += IN1 + ['-i', ov['outro']]
                fl.append('color=c=black:s=%dx%d:r=%d:d=%.3f,format=yuv420p%s[cv]'
                          % (W, H, FPS, vtotal_v - off / float(FPS), (',setpts=(N+%d)/%d/TB' % (off, FPS)) if off else ''))
                fl.append('[cv][%s]overlay=eof_action=repeat[vx]' % vlast)
                fl.append('[%d:v]format=%s,setpts=PTS-STARTPTS+%.3f/TB[bo]' % (nin, 'yuva420p,settb=AVTB' if end_wav else 'rgba', total_v))
                nin += 1
                fl.append("[vx][bo]overlay=eof_action=repeat:enable='gte(t,%.3f)'[vfin]" % total_v)
                vlast = 'vfin'
        return args, fl, vlast, nin

    def agraph(args, fl, nin, mixed):
        """Звук: куски по плану, писк на мате и на «×3», тишина под энд-карту, звуки монтажа одной дорожкой."""
        fl.append('[0:a]' + cut_audio(expr, bool(edl.get('denoise', True)), cut_bounds(keep) if edl.get('soft_cuts') else None) + '[acut]')
        gap_audio('acut', 'agap', gaps_a, fl)   # вклейки под «Радар»: тишина (пусто — как раньше)
        fl.append('[agap]anull' + mute_expr([[real(w[0]), real(w[1])] for w in bleeps + quiet + [w[:2] for w in speed_win]]) + '[aout]')
        alast = 'aout'
        if has_bump:
            fl.append('[aout]apad=pad_dur=%.3f[afin]' % OUTRO_EXT_S)
            alast = 'afin'
        if mixed:
            args += ['-i', mixed]
            fl.append('[%s][%d:a]amix=inputs=2:normalize=0:duration=first:dropout_transition=0[amx]' % (alast, nin))
            nin += 1
            alast = 'amx'
        return alast

    # звуки монтажа (edl.sfx = False — без них): одна дорожка, тихо, поверх речи
    sfx_p = ''
    fx_ev, sound_info = smart_sound(ep, edl, keep, gaps_a, real, vtotal, sfx_ev if edl.get('sfx', True) and not edl.get('only_shorts') else [], quiet + speed_win)   # 27.12: под голосом тихо, в паузе громче
    track = fx_ev + ([(a, bleep_tone(b - a), .28) for a, b in bleeps] if np is not None else [])
    if np is not None and track:
        try:
            p_ = os.path.join(out, 'sfx.wav')
            if write_sfx([(real(e[0]),) + tuple(e[1:]) for e in track], vtotal, p_):
                tmp_files.append(p_)
                sfx_p = p_
        except Exception as e:
            print('звуки монтажа не собрались, монтирую без них:', e, flush=True)
            warn('Звуки монтажа не собрались — монтирую без них')
    final = os.path.join(out, 'final.mp4')
    chunk_info = None
    am_info = None   # edl.audio_master: итог второго прохода звука
    par = RENDER_PAR and str(edl.get('par', 1)).lower() not in ('0', 'false')   # 25.12 «Быстрая сборка» (fx_render_par)
    if not (edl.get('only_shorts') and os.path.isfile(final)):  # монтажный стол поправил только субтитры шортсов — выпуск не трогаем
        try:
            chunk_s = float(edl.get('chunk_s', CHUNK_S) or 0)
            done = False
            if chunk_s > 0 and total > chunk_s * 1.4:
                # монтаж по кускам (~4 минуты): в каждом куске только его вставки — память не растёт с длиной и числом вставок.
                # Не вышло — собираем одним заходом, как раньше.
                try:
                    t_prep = int(time.time() - t_all)

                    def level(track):
                        """Громкость дорожки (edl.audio_master) до склейки с картинкой: тот же audio_master, только без видео. Не вышло — звук как был."""
                        try:
                            r_ = audio_master(track, track + '.am.m4a')
                            os.replace(track + '.am.m4a', track)
                            print('звук выровнен:', r_, flush=True)
                            return r_
                        except Exception as e_:  # noqa
                            print('выравнивание звука не вышло, оставляю как было:', e_, flush=True)
                            warn('Выравнивание звука не вышло — звук как раньше')
                            if os.path.exists(track + '.am.m4a'):
                                os.remove(track + '.am.m4a')
                            return {'error': str(e_)[:300]}
                    chunk_info = render_chunked(raw, out, final + '.tmp.mp4', keep, chunk_s, vgraph, agraph, sfx_p, vtotal,
                                                cache=bool(edl.get('chunk_cache')), gaps=gaps, pr=(5.0, 86.0), cuts=cuts, look=look,
                                                master=level if edl.get('audio_master') and par else None, par=par)
                    am_info = chunk_info.pop('master', None)
                    if cuts:
                        chunk_info['secs']['prep'] = t_prep
                    done = True
                except Exception as e:
                    print('монтаж по кускам не вышел, собираю одним заходом:', e, flush=True)
                    warn('Монтаж по кускам не вышел — собираю одним заходом (дольше)')
            if not done:
                args, fl, vlast, nin = vgraph()
                alast = agraph(args, fl, nin, sfx_p)
                script = os.path.join(out, 'graph.txt')
                with open(script, 'w', encoding='utf-8') as f:
                    f.write(';\n'.join(fl))
                jid_ = cur_job()
                prog(label='Собираю ролик одним заходом', pct=5)
                sh(args + ['-filter_complex_script', script, '-map', '[%s]' % vlast, '-map', '[%s]' % alast] + ENC + [final + '.tmp.mp4'], timeout=6 * 3600,
                   track=(vtotal, lambda f_, sp_, t_: prog(jid_, pct=round(5 + 81 * (f_ or 0), 1), speed_x=round(sp_, 2) if sp_ else None)))
        finally:
            for bf in tmp_files:  # ролики оформления, маски и фоны карточек — временные
                try:
                    os.remove(bf)
                except OSError:
                    pass
        if edl.get('audio_master') and not am_info:   # 18.12: громкость −14 LUFS и потолок пиков; не вышло — ролик как был, с пометкой (25.12: обычно уже выровнен рядом с картинкой)
            prog(label='Выравниваю звук: громкость −14 LUFS, без хрипа на пиках', pct=86)
            try:
                am_info = audio_master(final + '.tmp.mp4', final + '.am.mp4')
                os.replace(final + '.am.mp4', final + '.tmp.mp4')
                print('звук выровнен:', am_info, flush=True)
            except Exception as e:
                print('выравнивание звука не вышло, оставляю как было:', e, flush=True)
                warn('Выравнивание звука не вышло — звук как раньше')
                am_info = {'error': str(e)[:300]}
                if os.path.exists(final + '.am.mp4'):
                    os.remove(final + '.am.mp4')
        os.replace(final + '.tmp.mp4', final)
    srt = os.path.join(out, 'subs.srt')
    with open(srt, 'w', encoding='utf-8') as f:
        f.write(real_srt(mask_text(cap['srt']) if edl.get('bleep', True) else cap['srt'], real))
    shorts = []
    # шортс из записи экрана: экран целиком сверху (edl.shorts_layout = 'auto' — сами понимаем, экран это или камера; 'fit'; 'crop' — как раньше)
    lay, short_fit = str(edl.get('shorts_layout') or 'auto'), False
    if edl.get('shorts') and lay in ('auto', 'fit'):
        try:
            sc = zinfo if zinfo is not None else (screen_share(share_src(raw), probe(raw)['duration']) if (np is not None and lay == 'auto') else None)
            short_fit = lay == 'fit' or (sc is not None and sc > .25)
        except Exception as e:
            print('не понял, экран это или камера — шортсы как раньше:', e, flush=True)
    orig = os.path.join(d, 'orig.mp4')  # оригинал 4K (если запись была тяжёлой): вертикальный кадр из него резче
    po = None
    if edl.get('shorts') and not short_fit and os.path.isfile(orig):
        try:
            po = probe(orig)
        except Exception as e:
            print('оригинал для шортсов не читается, режу из лёгкой копии:', e, flush=True)
    sh_all = edl.get('shorts') or []

    def check_final():
        t0 = time.time()
        r_ = file_check(final, vtotal, (), len(speed_win), bool(zinfo is not None and zinfo > .25), OUTRO_EXT_S if has_bump else 0.0)
        r_['secs'] = int(time.time() - t0)
        return r_

    def look_final():
        sp, gs = [], sorted(gaps_a)
        for a, r_, n_, x in voice_segs(keep):      # куски без ускорения; вклейка внутри куска делит его надвое
            cuts_ = [r_] + [h for h, _d in gs if r_ + 1e-6 < h < r_ + n_ - 1e-6] + [r_ + n_]
            sp += [(gapped(p, gs), a + p - r_, q - p) for p, q in zip(cuts_, cuts_[1:])] if x == 1 else []
        bz = []
        for i in ins:
            a_ = float(i.get('at_ms') or 0) / 1000 - (i.get('hop') or 0)
            n_ = float(i.get('dur_ms') or 6000) / 1000 if i.get('hop') is None else float(i.get('hop_len') or hop.T_LEN)
            bz.append((real(max(0.0, a_)) - .3, real(a_ + n_) + .3))
        bz += [(0.0, intro_s + .5)] + ([(cta_at, cta_at + CTA_S)] if cta_at is not None and 'cta' in ov else []) + [(a_, b_) for a_, b_, _x in speed_win]
        W_ = [(real(x_[0] / 1000.0), real(x_[1] / 1000.0), x_[2]) for x_ in cap['words'] or [] if isinstance(x_, (list, tuple)) and len(x_) >= 3]
        return final_look(ep, final, raw, sp, bz, [(a_, b_, mask_mat(t_)) for a_, b_, t_ in W_], [tuple(x_) for x_ in bleeps], total, os.path.join(d, 'orig.mp4'))

    def cut_review():
        return make_review_reel(final, out, list(edl.get('review') or []) + [{'at_ms': a * 1000, 'why': 'мат — запикан', 'prio': 4} for a, _b in bleeps] +
                                [{'at_ms': x['at_ms'], 'why': 'число: сказал «%s», в сценарии «%s»' % (x['said'], x['script']), 'prio': 1} for x in cap['misread']])
    # 25.12: готовый ролик уже есть — проверяем файл и режем места для проверки, пока собираются шортсы; не вышло рядом — после них, как раньше
    want_fc, want_rv = bool(edl.get('file_check')) and not edl.get('only_shorts'), bool(edl.get('review_reel') and (edl.get('review') or cap['misread'])) and not edl.get('only_shorts')
    post = {}
    want_lk = want_fc and FINAL_LOOK and np is not None and not (zinfo is not None and zinfo > .25) and not mc_lay      # запись экрана и две камеры — без губ
    if par and sh_all and (want_fc or want_rv):
        side_ = ThreadPoolExecutor(max_workers=2, thread_name_prefix='post')
        if want_fc:
            post['fc'] = side_.submit(check_final)
        if want_lk:
            post['lk'] = side_.submit(look_final)
        if want_rv:
            post['rv'] = side_.submit(cut_review)
        side_.shutdown(wait=False)      # новых работ не будет; эти две доделаются сами

    def ready(k, fn):
        if k in post:
            try:
                return post[k].result()
            except Exception as e:  # noqa
                print('рядом с шортсами не вышло (%s), делаю после них:' % k, str(e)[:300], flush=True)
        return fn()
    t_sh = time.time()
    for s_i, s in enumerate(sh_all):  # шортсы 9:16 с крупными субтитрами
        rng = [(r['in_ms'] / 1000, r['out_ms'] / 1000) for r in (s.get('ranges') or [])]
        if not rng:
            continue
        s_lo = 87 + 9.0 * s_i / len(sh_all)
        prog(label='Шортсы: %d из %d' % (s_i + 1, len(sh_all)), pct=round(s_lo, 1))
        # читаем только свой кусок записи (раньше каждый шортс декодировал всю запись целиком)
        lo = grid(max(0.0, min(a for a, _ in rng) - 1.0))
        span = max(b for _, b in rng) - lo + 0.5
        e2, name = sel_expr([(a - lo, b - lo) for a, b in rng]), clean(s.get('name') or 'short')
        s_look, s_items, s_pool = str(edl.get('short_look') or '') == '2' and not short_fit and vertical is not None, [], []
        if s_look:   # 23.12 «Вставки в шортсах» (fx_short_inserts)
            try:
                s_items, s_pool = short_items(ins, rng, keep, gaps)
            except Exception as e:  # noqa
                print('вставки шортса не посчитались, шортс как раньше:', str(e)[:200], flush=True)
                s_look = False
        assf, path = os.path.join(out, name + '.ass'), os.path.join(out, name + '.mp4')
        ssig = None
        if edl.get('chunk_cache'):  # шортс не менялся (тот же кусок записи, слова, цвета) — не собираем заново
            ssig = hashlib.sha1(json.dumps([CHUNK_CACHE_V, s, brand.get('accent_color'), edl.get('bleep', True), edl.get('denoise', True),
                                            short_fit, bool(po), os.path.getsize(raw)] + ([[SHORT_LOOK_V, s_items, s_pool, [os.path.getsize(x['path']) for x in s_items + s_pool]]]
                                                                                          if s_look else []) +
                                            ([cap['shorts'][str(s.get('name') or '')]] if cap['shorts'].get(str(s.get('name') or '')) else []), sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]
            try:
                with open(path + '.sig', encoding='utf-8') as f:
                    same_short = f.read().strip() == ssig and os.path.isfile(path)
            except OSError:
                same_short = False
            for d_ in (look if (cuts and not same_short) else []):   # 10.12: такой же шортс у прошлого номера с той же записью
                try:
                    with open(os.path.join(d_, 'out', name + '.mp4.sig'), encoding='utf-8') as f:
                        ok_ = f.read().strip() == ssig
                except OSError:
                    ok_ = False
                if ok_ and take_ready(name + '.mp4', 'out', path, [d_]):
                    with open(path + '.sig', 'w', encoding='utf-8') as f:
                        f.write(ssig)
                    same_short = True
                    break
            if same_short:
                print('шортс %s без изменений — взят готовый' % name, flush=True)
                shorts.append({'name': name, 'url': pub(path)})
                continue
        s_words = cap['shorts'].get(str(s.get('name') or '')) or s.get('words') or []
        make_ass(s_words, assf, ass_color(brand.get('accent_color')))
        sb = mat_spans(s.get('words')) if edl.get('bleep', True) else []
        if sb and len(rng) > 1:
            try:
                real_s = real_time(rng)[0]      # 24.12: слова — по времени плана, шортс режется по кадрам
                sb = [[real_s(a), real_s(b)] for a, b in sb]
            except Exception as x:  # noqa — писк по времени плана, как раньше
                print('шортс %s: шкала звука не вышла — %s' % (name, str(x)[:200]), flush=True)
        extra, bp = [], os.path.join(out, name + '_bleep.wav')
        try:
            if sb and np is not None and write_sfx([(a, bleep_tone(b - a), .28) for a, b in sb], sum(y - x for x, y in rng) + .5, bp):
                extra = ['-i', bp]
        except Exception as e:
            print('писк в шортсе не собрался:', e, flush=True)
        tries = [(orig, po)] if po else []
        tries.append((raw, None))
        if s_look:
            base, assv = os.path.join(out, name + '_base.mkv'), os.path.join(out, name + '_v.ass')
            try:
                make_ass(s_words, assv, ass_color(brand.get('accent_color')), 1920 - vertical.SHORT_SUBS)
                for k, (src, sp) in enumerate(tries):
                    g = ("[0:v]fps=%d:start_time=0,select='%s',setpts=N/%d/TB,scale=-2:%d:flags=bicubic,%ssetsar=1,format=yuv420p[v];[0:a]%s%s[a]"
                         % (FPS, e2, FPS, min(1620, int((sp or probe(src)).get('height') or 1080)) // 2 * 2, sdr_chain(sp) if sp else '',
                            cut_audio(e2, bool(edl.get('denoise', True))), mute_expr(sb)))
                    if extra:
                        g = g[:-3] + '[a0];[a0][1:a]amix=inputs=2:normalize=0:duration=first:dropout_transition=0[a]'
                    try:
                        sh(['ffmpeg', '-y', '-v', 'error', '-ss', '%.3f' % lo, '-t', '%.3f' % span, '-i', src] + extra +
                           ['-filter_complex', g, '-map', '[v]', '-map', '[a]', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '16', '-g', '15',
                            '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', base], timeout=3600)
                        break
                    except Exception:
                        if k == len(tries) - 1:
                            raise
                vp, vi = short_vertical(name, s_items, s_pool, s_words, host_face(raw, out), base, assv, out, brand.get('accent_color'))
                os.replace(vp, path)
                if ssig:
                    with open(path + '.sig', 'w', encoding='utf-8') as f:
                        f.write(ssig)
                print('шортс %s со вставками:' % name, vi, flush=True)
                shorts.append({'name': name, 'url': pub(path), 'inserts': vi['inserts'], 'faces': vi.get('faces', 0)})
                if extra and os.path.exists(bp):
                    os.remove(bp)
                continue
            except Exception as e:  # noqa — не вышло: шортс собирается как раньше
                print('шортс %s со вставками не собрался, собираю как раньше:' % name, str(e)[-400:], flush=True)
                warn('Вставки в шортс %s не встали — шортс без них, как раньше' % name)
            finally:
                for f_ in (base, assv):
                    if os.path.exists(f_):
                        os.remove(f_)
        for k, (src, sp) in enumerate(tries):
            if sp:  # 4K: сначала кадр 9:16, потом HDR → SDR уже на маленьком кадре
                vchain = 'scale=-2:1920:flags=bicubic,crop=1080:1920,' + sdr_chain(sp) + 'setsar=1,subtitles=%s,format=yuv420p' % assf
            elif short_fit:  # экран целиком (1040 px в ширину) поверх размытого и затемнённого кадра, субтитры под ним
                vchain = ('split=2[sb][sf];[sb]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=20:2,'
                          'eq=brightness=-0.22:saturation=0.8[sbg];[sf]scale=1040:-2,setsar=1[sfg];[sbg][sfg]overlay=(W-w)/2:360,setsar=1,'
                          'subtitles=%s,format=yuv420p' % assf)
            else:
                vchain = 'scale=-2:1920,crop=1080:1920,setsar=1,subtitles=%s,format=yuv420p' % assf
            g = ("[0:v]fps=%d:start_time=0,select='%s',setpts=N/%d/TB,%s[v];[0:a]%s%s[a]"
                 % (FPS, e2, FPS, vchain, cut_audio(e2, bool(edl.get('denoise', True))), mute_expr(sb)))
            if extra:
                g = g[:-3] + '[a0];[a0][1:a]amix=inputs=2:normalize=0:duration=first:dropout_transition=0[a]'
            try:
                jid_ = cur_job()
                sh(['ffmpeg', '-y', '-v', 'error', '-ss', '%.3f' % lo, '-t', '%.3f' % span, '-i', src] + extra +
                   ['-filter_complex', g, '-map', '[v]', '-map', '[a]'] + ENC + [path + '.tmp.mp4'], timeout=3600,
                   track=(sum(b - a for a, b in rng), lambda f_, sp_, t_, lo_=s_lo: prog(jid_, pct=round(lo_ + 9.0 / len(sh_all) * (f_ or 0), 1))))
                break
            except Exception as e:
                if k == len(tries) - 1:
                    raise
                print('шортс из оригинала не собрался, режу из лёгкой копии:', e, flush=True)
                warn('Шортс %s из оригинала 4K не собрался — режу из лёгкой копии' % name)
        if extra:
            try:
                os.remove(bp)
            except OSError:
                pass
        os.replace(path + '.tmp.mp4', path)  # упал на середине — прежний шортс остаётся целым
        if ssig:
            with open(path + '.sig', 'w', encoding='utf-8') as f:
                f.write(ssig)
        shorts.append({'name': name, 'url': pub(path)})
    t_sh = int(time.time() - t_sh)
    dur = probe(final)['duration']
    try:      # 29.12 (задача 97): что и когда было на экране — для статистики «Что заходит»
        vertical.screen_note(out, [(float(i['at_ms']) / 1000, (float(i['at_ms']) + float(i.get('dur_ms') or 0)) / 1000, i.get('kind'), i.get('scene'), i.get('marker')) for i in ins if i.get('at_ms') is not None], dur)
    except Exception as e:  # noqa — нет модуля или времени вставки: ролик готов и без этого
        print('что было на экране, не собралось:', str(e)[:200], flush=True)
    thumb = os.path.join(out, 'thumb.jpg')
    sh(['ffmpeg', '-y', '-v', 'error', '-ss', '%.2f' % max(0.5, dur * 0.1), '-i', final, '-frames:v', '1', '-vf', 'scale=1280:-2', thumb])
    fc = None
    if want_fc:  # проверка готового файла; не получилась сама проверка — ролик всё равно отдаём, с пометкой
        prog(label='Проверяю готовый файл: чёрные кадры, тишина, звук', pct=97)
        try:
            fc = ready('fc', check_final)
            fc['warn'] += shorts_check([{'name': x['name'], 'path': os.path.join(out, x['name'] + '.mp4')} for x in shorts])
            first_ = first_minute(edl.get('review'), bleeps, total)
            fc['warn'] += [first_] if first_ else []
            lag_ = (chunk_info or {}).get('lag_ms') or 0
            if abs(lag_) >= 100:   # 24.12: губы файл не выдаёт — ни чёрного кадра, ни тишины; считаем кадры
                fc['warn'].append('губы расходятся с голосом до %.1f с (к %s) — посмотри это место' % (abs(lag_) / 1000.0, _mmss(chunk_info.get('lag_at_s') or 0)))
            if want_lk:
                prog(label='Смотрю губы и слушаю готовый ролик', pct=98)
                try:
                    lk = ready('lk', look_final)
                    fc['stop'] += lk.pop('stop')
                    fc['warn'] += lk.pop('warn')
                    fc['look'] = lk
                except Exception as e:  # noqa — не вышло: остальная проверка в силе
                    print('готовый ролик глазами и ушами не проверился:', str(e)[:300], flush=True)
            for q in (chunk_info or {}).get('mended') or []:
                if q[4] == 'дотянут последним кадром' and q[2] - q[1] >= FPS // 2:      # собрать заново не помогло: видно, что картинка стоит
                    fc['warn'].append('кусок %d вышел короче голоса на %.1f с — в его конце стоит последний кадр' % (q[0], (q[2] - q[1]) / float(FPS)))
        except Exception as e:
            print('проверка файла не сработала:', e, flush=True)
            warn('Проверка готового файла не сработала — ролик без неё')
            fc = {'error': str(e)[:300]}
    review = None
    if want_rv:   # 14.12: нарезка мест для проверки — необязательна
        prog(label='Нарезка мест для проверки', pct=98)
        try:
            rv = ready('rv', cut_review)
            if rv:
                review = {'url': pub(rv['path']), 'n': rv['n'], 'secs': rv['secs'], 'duration_ms': int(probe(rv['path'])['duration'] * 1000)}
        except Exception as e:
            print('нарезка для проверки не собралась:', e, flush=True)
            warn('Нарезка мест для проверки не собралась — превью без неё')
    return {'final_url': pub(final), 'file_check': fc, 'review': review, 'shorts': shorts, 'srt_url': pub(srt), 'thumb_url': pub(thumb), 'duration_ms': int(dur * 1000),
            'inserts_used': len(ins), 'hop': hop_r['info'] if hop_r else None, 'scenes': scene_r, 'corner': corner_r, 'sound': sound_info, 'zooms': len(zs), 'screen_share': zinfo, 'sfx': len(sfx_ev), 'bleeps': len(bleeps),
            'sub_fixes': cap['fixed'], 'misread': cap['misread'], 'speedups': len(speed_win), 'shorts_fit': short_fit, 'chunks': chunk_info, 'cta_at_ms': int(cta_at * 1000) if (cta_at is not None and 'cta' in ov) else None,
            'multicam': mc_info, 'keyguard': kg_info, 'audio_master': am_info,
            'timing': {'all': int(time.time() - t_all), 'shorts': t_sh, 'check': (fc or {}).get('secs') if isinstance(fc, dict) else None, 'par': par}}


# ---------- нарезка для проверки (14.12, задача 47, edl.review + edl.review_reel) ----------
REVIEW_HEAD = ('[Script Info]\nScriptType: v4.00+\nPlayResX: 1280\nPlayResY: 720\nWrapStyle: 2\n\n[V4+ Styles]\n'
               'Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, '
               'ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n'
               'Style: L,%s,34,&H00FFFFFF,&H000000FF,&H00000000,&H50000000,1,0,0,0,100,100,0,0,3,10,0,7,28,28,24,1\n'
               'Style: C,%s,46,&H0000D7FF,&H000000FF,&H00000000,&H50000000,1,0,0,0,100,100,0,0,3,10,0,8,28,28,92,1\n\n'
               '[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n')


def review_spots(spots, dur, gap=4.0, limit=25):
    """Места для проверки ({at_ms, why, prio}) → отсортированные, рядом стоящие (< gap с) — одним местом с общей причиной.
    Мест больше limit — остаются самые важные (prio меньше: 1 твой вырез, 2 запинка, 3 вставка под вопросом, 4 мат, 5 дубль)."""
    res = []
    for sp in sorted((x for x in spots or [] if isinstance(x, dict)), key=lambda x: float(x.get('at_ms') or 0)):
        t = float(sp.get('at_ms') or 0) / 1000.0
        if t < 0 or t > dur:
            continue
        why = re.sub(r'\s+', ' ', str(sp.get('why') or 'проверь')).strip()[:90]
        pr = int(sp.get('prio') or 5)
        if res and t - res[-1]['t'] < gap:
            if why not in res[-1]['why']:
                res[-1]['why'] = (res[-1]['why'] + ' · ' + why)[:140]
            res[-1]['prio'] = min(res[-1]['prio'], pr)
            continue
        res.append({'t': t, 'why': why, 'prio': pr})
    if len(res) > limit:
        keep_ = sorted(range(len(res)), key=lambda i: (res[i]['prio'], res[i]['t']))[:limit]
        res = [res[i] for i in sorted(keep_)]
    return res


def make_review_reel(final, out, spots, before=3.0, after=3.5):
    """Короткий ролик из мест, где автоматика не уверена (склейки запинок и дублей, ручные вырезы, вставки «под вопросом», мат):
    по ~6 с вокруг каждого места, 720p, сверху — номер, время в ролике и причина. Алекс смотрит 1–3 минуты с телефона вместо
    всего выпуска. Вернёт {'path', 'n', 'secs'} или None (мест нет)."""
    t0 = time.time()
    dur = probe(final)['duration']
    sp = review_spots(spots, dur)
    if not sp:
        return None
    tmp = os.path.join(out, 'review_parts')
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp, exist_ok=True)
    try:
        parts = []
        for k, x in enumerate(sp):
            a = max(0.0, x['t'] - before)
            ln = min(dur, x['t'] + after) - a
            if ln < 1.0:
                continue
            ass = os.path.join(tmp, 'l%02d.ass' % k)
            with open(ass, 'w', encoding='utf-8') as f:
                f.write(REVIEW_HEAD % (SUB_FONT, SUB_FONT))
                f.write('Dialogue: 0,%s,%s,L,,0,0,0,,%s\n' % (ass_time(0), ass_time(ln * 1000), ass_txt('%d/%d · %s · %s' % (k + 1, len(sp), _mmss(x['t']), x['why']))))
                f.write('Dialogue: 0,%s,%s,C,,0,0,0,,%s\n' % (ass_time(max(0, (x['t'] - a) * 1000 - 200)), ass_time((x['t'] - a) * 1000 + 500), ass_txt('▼ здесь')))
            pp = os.path.join(tmp, 'p%02d.mp4' % k)
            sh(['ffmpeg', '-y', '-v', 'error', '-ss', '%.3f' % a, '-t', '%.3f' % ln, '-i', final, '-vf', 'scale=1280:720,setsar=1,subtitles=%s' % ass,
                '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '30', '-pix_fmt', 'yuv420p', '-r', str(FPS), '-c:a', 'aac', '-b:a', '96k', '-ar', '48000', '-ac', '2', pp],
               timeout=300)
            parts.append(pp)
        if not parts:
            return None
        lst_ = os.path.join(tmp, 'list.txt')
        with open(lst_, 'w', encoding='utf-8') as f:
            f.write(''.join("file '%s'\n" % x for x in parts))
        path = os.path.join(out, 'review.mp4')
        sh(['ffmpeg', '-y', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', lst_, '-c', 'copy', '-movflags', '+faststart', path + '.tmp.mp4'], timeout=300)
        os.replace(path + '.tmp.mp4', path)
        return {'path': path, 'n': len(parts), 'secs': int(time.time() - t0)}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------- проверка готового файла до публикации (03.12, edl.file_check, переключатель «Проверка файла» у направления) ----------
def _mmss(t):
    t = int(max(0, t))
    return '%d:%02d' % (t // 60, t % 60)


def _spans(txt, start_re, end_re):
    """Пары (начало, конец) из журнала фильтров FFmpeg: blackdetect, silencedetect, freezedetect."""
    out, st = [], None
    for line in txt.splitlines():
        m = re.search(start_re, line)
        if m:
            st = float(m.group(1))
            continue
        m = re.search(end_re, line)
        if m and st is not None:
            out.append((st, float(m.group(1))))
            st = None
    return out, st


# ---------- звук готового ролика: громкость и потолок пиков (18.12, Главный план 6.1, задача 65, edl.audio_master) ----------
MASTER_I = -14.0          # цель громкости выпуска, LUFS (YouTube −14)
MASTER_LIMIT_DB = -2.0    # потолок лимитера на 4× частоте: с запасом на AAC — истинный пик готового файла не выше −1 dBTP
MASTER_TP_MAX = -1.0      # истинный пик готового файла, dBTP: выше — ещё один заход с потолком пониже (22.12: AAC добавил 1,3 дБ, вышло −0,7)
MASTER_LIMIT_MIN = -4.0   # ниже потолок не опускаем: лучше пик −0,9, чем сдавленный голос
MASTER_GAIN_MAX = 6.0     # поправка громкости не больше ±6 дБ (больше — что-то не так с записью, не «чиним» молча)


HEAD_S, HEAD_STEP, HEAD_FROM_DB, HEAD_MAX_DB = 48.0, 6.0, 2.5, 10.0      # 29.12: ровная громкость начала — где смотрим, шаг, с какой разницы правим, сколько добавим


def _loudness(src, timeout=1800, curve=None):
    """(громкость LUFS, истинный пик dBTP) звуковой дорожки файла — ebur128, как в file_check. curve — список: сюда же, тем же проходом, громкость по 0,1 с [(секунда, LUFS)]."""
    r = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-v', 'info', '-i', src, '-map', '0:a:0', '-af', 'ebur128=peak=true' + (
                        ':metadata=1,ametadata=mode=print:key=lavfi.r128.M:file=-' if curve is not None else ''),
                        '-f', 'null', '-'], capture_output=True, text=True, timeout=timeout)
    if curve is not None:
        curve += [(float(t), float(m)) for t, m in re.findall(r'pts_time:([\d.]+)\s+lavfi\.r128\.M=(-?[\d.]+)', r.stdout or '')]
    log = r.stderr or ''
    if r.returncode:
        raise RuntimeError('ffmpeg: ' + log.strip()[-300:])
    m_i = re.findall(r'^\s*I:\s*(-?[\d.]+|-inf)\s*LUFS', log, re.M)
    m_p = re.findall(r'^\s*Peak:\s*(-?[\d.]+|-inf)\s*dBFS', log, re.M)
    i = float(m_i[-1]) if m_i and m_i[-1] != '-inf' else None
    tp = float(m_p[-1]) if m_p and m_p[-1] != '-inf' else None
    return i, tp


def head_level(curve):
    """Начало ролика тише остального? → (на сколько дБ тише первые 30 с, [(секунда, сколько дБ добавить)] — или пусто: ровно).
    Меряем только речь (паузы не в счёт) кусками по 6 секунд против следующих пяти минут. Правим только с самого начала и подряд: тихая фраза посреди минуты — это подача, её не трогаем."""
    def lev(a, b):
        v = [10 ** (m / 10) for t, m in curve if a <= t < b and m > -45]
        return 10 * math.log10(sum(v) / len(v)) if len(v) >= 10 else None
    body, head = lev(HEAD_S + 12, HEAD_S + 312), lev(0, 30)
    if body is None or head is None:
        return None, []
    env = []
    for k in range(int(HEAD_S / HEAD_STEP)):
        x = lev(k * HEAD_STEP, (k + 1) * HEAD_STEP)
        d = body - x if x is not None else (env[-1][1] if env else 0.0)
        if d < (HEAD_FROM_DB if not env else 1.0):
            break
        env.append(((k + .5) * HEAD_STEP, round(min(HEAD_MAX_DB, d), 2)))
    return round(body - head, 1), env


def head_filter(env):
    """Плавная прибавка по точкам env: до первой — как в первой, после последней — за один шаг к нулю."""
    if not env:
        return ''
    p = [(0.0, env[0][1])] + list(env) + [(env[-1][0] + HEAD_STEP, 0.0)]
    parts = ['between(t,%.2f,%.2f)*(%.3f+(%.3f)*(t-%.2f)/%.2f)' % (a, b - 1e-3, x, y - x, a, max(.01, b - a)) for (a, x), (b, y) in zip(p, p[1:])]
    return "asetnsamples=n=480:p=0,volume=eval=frame:volume='pow(10,(%s)/20)'," % '+'.join(parts)


def master_filter(gain_db, limit_db=MASTER_LIMIT_DB):
    """Одно усиление до цели + лимитер с 4× передискретизацией (ловит межвыборочные пики, из-за которых AAC «хрипит»)."""
    return ('volume=%.2fdB,aresample=192000,alimiter=limit=%.4f:attack=1:release=60:level=0,aresample=48000'
            % (gain_db, 10 ** (limit_db / 20.0)))


def audio_master(src, dst, target_i=MASTER_I, limit_db=MASTER_LIMIT_DB):
    """Второй проход звука готового ролика: замер всего ролика (голос + звуки монтажа + «Радар»), одно усиление до −14 LUFS
    и лимитер. Лимитер на громких местах немного снижает громкость — тогда ещё один заход с поправкой (только звук, секунды).
    То же с пиком (22.12): сжатие в AAC само поднимает пики, поэтому мерим уже сжатый звук и, если вышло громче −1 dBTP, опускаем потолок.
    Видео не пережимается (копия). Пики 16–18.12 были +0,2…+0,6 dBFS («может хрипеть»): первый проход loudnorm идёт по кускам
    голоса, а звуки монтажа ложатся сверху уже после него. Ошибка — исключение: вызывающий оставляет ролик как был."""
    t0, cur = time.time(), []
    i_in, tp_in = _loudness(src, curve=cur)
    try:      # 29.12: начало тише остального — поднимаем его тем же проходом
        head_db, env = head_level(cur)
    except Exception as x:  # noqa — не посчиталось: громкость как раньше
        print('громкость начала не посчиталась:', str(x)[:200], flush=True)
        head_db, env = None, []
    if env:
        print('начало тише остального на %s дБ — поднимаю: %s' % (head_db, env), flush=True)
    if i_in is None or i_in < -45:
        raise RuntimeError('звука почти нет — громкость не трогаю')
    aud = dst + '.a.m4a'
    clamp = lambda g: max(-MASTER_GAIN_MAX, min(MASTER_GAIN_MAX, g))
    gain, i_out, tp_out, tries = clamp(target_i - i_in), None, None, 0
    nxt = (gain, limit_db)
    try:
        for tries in (1, 2, 3):
            gain, limit_db = nxt
            sh(['ffmpeg', '-y', '-v', 'error', '-i', src, '-map', '0:a:0', '-vn', '-af', head_filter(env) + master_filter(gain, limit_db),
                '-c:a', 'aac', '-b:a', '160k', aud], timeout=1800)
            i_out, tp_out = _loudness(aud)
            nxt = (gain if i_out is None or abs(target_i - i_out) <= 0.5 else clamp(gain + target_i - i_out),   # лимитер «съел» часть громкости
                   limit_db if tp_out is None or tp_out <= MASTER_TP_MAX else max(MASTER_LIMIT_MIN, limit_db - (tp_out - MASTER_TP_MAX) - 0.2))
            if nxt == (gain, limit_db):
                break
        sh(['ffmpeg', '-y', '-v', 'error', '-i', src, '-i', aud, '-map', '0:v?', '-map', '1:a:0', '-c', 'copy',
            '-movflags', '+faststart', dst], timeout=1800)
    finally:
        if os.path.exists(aud):
            os.remove(aud)
    d0, d1 = probe(src)['duration'], probe(dst)['duration']
    if abs(d1 - d0) > 0.5:
        raise RuntimeError('после выравнивания звука длина %.1f с вместо %.1f' % (d1, d0))
    rnd = lambda v: None if v is None else round(v, 1)
    return {'i_in': rnd(i_in), 'tp_in': rnd(tp_in), 'gain_db': round(gain, 2), 'i_out': rnd(i_out), 'tp_out': rnd(tp_out),
            'tries': tries, 'limit_db': round(limit_db, 2), 'secs': int(time.time() - t0), 'head_db': head_db, **({'head_up': env} if env else {})}


def file_check(final, expect_s, shorts=(), speedups=0, screen=False, tail_s=0.0):
    """Готовый ролик глазами FFmpeg, без Claude: потоки и длина (ffprobe), чёрный кадр, замёрзший кадр, тишина, громкость (ebur128).
    Один проход по ролику на маленькой картинке (5 кадров в секунду) — 1–3 минуты процессора на 30 минут видео.
    stop — серьёзное (ролик битый: нет звука или картинки, другая длина, долгая чернота или тишина) — публиковать нельзя, пока не посмотришь;
    warn — «проверь» (короткая чернота, долгая тишина или стоп-кадр, громкость мимо −14 LUFS)."""
    stop, warn, info = [], [], {}
    p = probe(final)
    dur = p['duration']
    info.update(duration_s=round(dur, 1), width=p['width'], height=p['height'])
    if not p['video']:
        stop.append('в файле нет картинки')
    if not p['audio']:
        stop.append('в файле нет звука')
    if expect_s and abs(dur - expect_s) > max(2.0, expect_s * 0.01):
        stop.append('длина %s вместо %s по плану' % (_mmss(dur), _mmss(expect_s)))
    if p['video'] and p['audio'] and dur > 1:
        g = ('[0:v]fps=5,scale=320:-2,blackdetect=d=1.5:pix_th=0.10,freezedetect=n=0.003:d=20[v];'
             '[0:a]silencedetect=n=-45dB:d=4,ebur128=peak=true:framelog=verbose[a]')
        # 28.12 (задача 96): смотрим 5 кадров в секунду — кадры, которые никому из соседей не нужны, и сглаживание блоков не распаковываем: вдвое дешевле
        r = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-v', 'info', '-skip_frame', 'noref', '-skip_loop_filter', 'all', '-i', final, '-filter_complex', g,
                            '-map', '[v]', '-map', '[a]', '-f', 'null', '-'], capture_output=True, text=True, timeout=1800)
        log = r.stderr or ''
        if r.returncode:
            raise RuntimeError('ffmpeg: ' + log.strip()[-300:])
        black = [(float(a), float(b)) for a, b in re.findall(r'black_start:\s*([\d.]+)\s+black_end:\s*([\d.]+)', log)]
        sil, sil_open = _spans(log, r'silence_start:\s*(-?[\d.]+)', r'silence_end:\s*([\d.]+)')
        if sil_open is not None:
            sil.append((sil_open, dur))
        frz, frz_open = _spans(log, r'freeze_start:\s*([\d.]+)', r'freeze_end:\s*([\d.]+)')
        if frz_open is not None:
            frz.append((frz_open, dur))
        m_i = re.findall(r'^\s*I:\s*(-?[\d.]+|-inf)\s*LUFS', log, re.M)
        m_p = re.findall(r'^\s*Peak:\s*(-?[\d.]+|-inf)\s*dBFS', log, re.M)
        lufs = float(m_i[-1]) if m_i and m_i[-1] != '-inf' else -99.0
        peak = float(m_p[-1]) if m_p and m_p[-1] != '-inf' else -99.0
        tb = sum(b - a for a, b in black)
        ts = sum(b - a for a, b in sil)
        tf = sum(b - a for a, b in frz)
        info.update(lufs=round(lufs, 1), peak_db=round(peak, 1), black_s=round(tb, 1), silence_s=round(ts, 1), freeze_s=round(tf, 1))
        lst = lambda xs: ', '.join('%s–%s' % (_mmss(a), _mmss(b)) for a, b in xs[:5]) + (' и ещё %d' % (len(xs) - 5) if len(xs) > 5 else '')
        # картинка
        long_black = [x for x in black if x[1] - x[0] >= 10]
        if long_black or tb >= dur * 0.2:
            stop.append('чёрный кадр: ' + lst(long_black or black))
        elif black:
            warn.append('чёрный кадр: ' + lst(black))
        if not screen and (tf >= dur * 0.4 or any(b - a >= 60 for a, b in frz)):   # запись экрана может долго стоять — там только «проверь»
            stop.append('картинка стоит (стоп-кадр): ' + lst(frz))
        elif frz:
            warn.append('стоп-кадр дольше 20 с: ' + lst(frz))
        # звук
        if lufs < -45:
            stop.append('звука почти нет (громкость %s LUFS)' % ('−∞' if lufs <= -99 else '%.0f' % lufs))
        elif ts >= dur * 0.5:
            stop.append('тишина больше половины ролика')
        else:
            lim = 9 if speedups else 4   # ускорение ×3 идёт без звука — до 8 с тишины там нормально
            # 14.12: энд-карта в конце (tail_s, 5 с) тихая по задумке — тишина, что начинается в ней, не «проверь» (каждый день была
            # строка «тишина дольше 4 с: 21:33–21:37» в самом конце, а такие ложные строки приучают не читать настоящие)
            long_sil = [x for x in sil if x[1] - x[0] >= lim and not (tail_s and x[0] >= dur - tail_s - 1.0)]
            if long_sil:
                warn.append('тишина дольше %d с: %s' % (lim, lst(long_sil)))
            if lufs > -99 and not (-17 <= lufs <= -11):
                warn.append('громкость %.1f LUFS (норма около −14)' % lufs)
            if peak > -0.1:
                warn.append('пики звука до %.1f dBFS — может хрипеть' % peak)
    return {'stop': stop, 'warn': warn + shorts_check(shorts), 'info': info}


# ---------- готовый ролик — глазами и ушами (28.12, задача 96; lips.py) ----------
FINAL_LOOK = os.environ.get('FINAL_LOOK', '1') != '0'      # worker.env: FINAL_LOOK=0 — без этой проверки


def ears_state():
    """Папка состояния, если GigaAM здесь есть и памяти хватит; иначе '' — ролик не слушаем."""
    if not LOCAL_ASR_ON or not os.path.isdir(asr_local.model_dir(STATE)):
        return ''
    m = mem_info()
    return '' if m.get('limit_gb') and m.get('used_gb') is not None and m['limit_gb'] - m['used_gb'] < 1.2 else STATE


def final_look(ep, final, rec, spans, busy, words, beeps, total, orig=''):
    """Длинный: губы в девяти местах, где ведущий один в кадре, — против записи; дорожка — в двенадцати местах и у каждого писка — против субтитров.
    spans — [(секунда ролика, секунда записи, длина)], busy — где поверх ведущего что-то стоит. rec — лёгкая копия, orig — сама запись (если копию делали):
    сдвиг губ мог появиться и в копии. → {'stop', 'warn', 'lips', 'ears', 'secs'}; что-то не вышло — без этой части, ролик как был."""
    import lips
    t0, res = time.time(), {'stop': [], 'warn': []}
    # всё, из чего считалось: повторить проверку позже — /final/look (пробы порогов на настоящих выпусках)
    with contextlib.suppress(OSError, TypeError, ValueError), open(os.path.join(epdir(ep, 'out'), 'look_in.json'), 'w', encoding='utf-8') as f:
        json.dump({'spans': spans, 'busy': busy, 'words': words, 'beeps': beeps, 'total': total}, f, ensure_ascii=False, default=float)
    try:
        size = lambda x: (lambda q: lips.small(q['width'], q['height']))(probe(x))      # noqa: E731
        amap = lambda x: tuple(vertical.audio_map(x)[:2]) if vertical is not None else ()      # noqa: E731
        sr, copy = size(rec), None
        if orig and os.path.isfile(orig):
            Q = lips.choose([(t, t, n) for _T, t, n in spans], 3)
            copy = lips.copy_lag(rec, orig, (sr, size(orig)), 0, amap(orig) or ('-map', '0:a:0'), spots=Q)
        P = lips.lips(final, rec, lips.choose(lips.subtract(spans, list(busy) + list(beeps)), 9), (size(final), sr), amap=amap(rec) or ('-map', '0:a:0'))
        v = lips.verdict(P, (copy or {}).get('lag') or 0)
        res['stop'] += v.pop('stop')
        res['warn'] += v.pop('warn')
        res['lips'] = dict(v, copy=copy, spots=P)
    except Exception as e:  # noqa
        print('губы не сверились:', str(e)[:300], flush=True)
        res['lips'] = {'error': str(e)[-200:]}
    st = ears_state()
    if st and words:
        try:
            work = tempfile.mkdtemp(prefix='ears_', dir=epdir(ep))
            try:
                e = lips.ears(final, words, total, work, st, beeps)
            finally:
                shutil.rmtree(work, ignore_errors=True)
            res['stop'] += e.pop('stop', [])
            res['warn'] += e.pop('warn', [])
            res['ears'] = e
        except Exception as e:  # noqa
            print('готовый ролик не послушался:', str(e)[:300], flush=True)
            res['ears'] = {'error': str(e)[-200:]}
    print('готовый ролик глазами и ушами: %s' % json.dumps({k: res[k] for k in ('stop', 'warn')}, ensure_ascii=False), flush=True)
    return dict(res, secs=int(time.time() - t0))


def do_final_look(b):
    """/final/look {episode_id, final?, …}: та же проверка ещё раз — по готовому ролику на диске, без Claude и без пересборки; короткий — по итогу его сборки."""
    ep, d = b.get('episode_id'), epdir(b.get('episode_id'))
    q = _read_json(os.path.join(d, 'out', 'look_in.json'))
    q.update({k: b[k] for k in ('spans', 'busy', 'words', 'beeps', 'total') if b.get(k) is not None})
    final = os.path.join(d, 'out', os.path.basename(str(b.get('final') or 'final.mp4')))
    rec = os.path.join(d, 'raw.mp4')
    if not os.path.isfile(final) or not os.path.isfile(rec) or not q.get('spans'):
        raise RuntimeError('нет готового ролика, записи или кусков плана')
    return final_look(ep, final, rec, q['spans'], q.get('busy') or [], q.get('words') or [], q.get('beeps') or [], float(q.get('total') or probe(final)['duration']),
                      os.path.join(d, 'orig.mp4'))


def first_minute(review, bleeps, total):
    """29.12 (задача 100): первую минуту длинного слышат почти все, кто нажал, — о писке и о месте речи, в котором сервер не уверен (повтор, склейка дубля),
    говорим отдельно и до публикации. Вставки под вопросом и свои вырезы сюда не идут. → строка для «Проверь файл» или ''."""
    if total < 480:
        return ''
    P = [(float(b[0]), 'писк') for b in bleeps or () if float(b[0]) < 60]
    for x in review or ():
        w, t = str(x.get('why') or ''), float(x.get('at_ms') or 0) / 1000.0
        if w and t < 60 and not w.startswith(('вставка', 'твой вырез')):
            P.append((t, 'запинка или склейка'))
    if not P:
        return ''
    P = [q for i, q in enumerate(sorted(P)) if not i or int(q[0]) != int(sorted(P)[i - 1][0]) or q[1] != sorted(P)[i - 1][1]]
    return 'в первой минуте %s — послушай до публикации: начало слышат почти все' % ', '.join('%s (%s)' % (w, _mmss(t)) for t, w in P[:4])


def shorts_check(shorts):
    """Шортсы читаются, со звуком и картинкой — строки для «проверь»."""
    warn = []
    for sh_ in shorts or ():
        try:
            q = probe(sh_['path'])
            if not (q['video'] and q['audio']) or q['duration'] < 3:
                warn.append('шортс %s: %s' % (sh_['name'], 'нет звука' if not q['audio'] else 'нет картинки' if not q['video'] else 'короче 3 с'))
        except Exception as e:
            warn.append('шортс %s не читается: %s' % (sh_['name'], str(e)[:80]))
    return warn


def chunk_frames(pk, gaps, h0):
    """Сколько кадров должно выйти в куске ролика: по этим же границам режется звук (cut_audio, gap_audio). h0 — где кусок начинается, с, без вклеек."""
    n = 0
    for p in pk:
        a, b, sp = seg(p)
        n += (max(0, int(round(grid(b) * FPS)) - int(round(grid(a) * FPS))) + sp - 1) // sp
    h1 = h0 + sum(seg_len(p) for p in pk)
    return n + sum(int(round(d * FPS)) for h, d in (gaps or []) if h0 - 1e-6 <= h < h1 - 1e-6)


def plan_chunks(keep, chunk_s):
    """Куски записи для монтажа по частям: подряд идущие куски плана, примерно по chunk_s секунд ролика.
    Длинный обычный кусок режем по сетке кадров; ускоренный («×3») не режем."""
    pieces = []
    for k in keep:
        a, b, sp = seg(k)
        if sp == 1 and (b - a) > chunk_s * 1.5:
            n = int((b - a) // chunk_s) + 1
            cuts = [a] + [grid(a + (b - a) * i / n) for i in range(1, n)] + [b]
            pieces += [(cuts[i], cuts[i + 1], 1) for i in range(n)]
        else:
            pieces.append((a, b, sp))
    chunks, cur, acc = [], [], 0.0
    for p in pieces:
        cur.append(p)
        acc += seg_len(p)
        if acc >= chunk_s:
            chunks.append(cur)
            cur, acc = [], 0.0
    if cur:
        if chunks and acc < chunk_s * 0.3:  # короткий хвост — к прошлому куску
            chunks[-1] += cur
        else:
            chunks.append(cur)
    return chunks


def plan_chunks_cuts(keep, chunk_s, min_s=20.0):
    """10.12 (edl.chunk_by_cuts, переключатель «Куски по склейкам записи»): куски — по месту в ЗАПИСИ, а не в готовом ролике.
    Кусок j — все куски плана, которые начинаются в записи на отрезке [j·chunk_s, (j+1)·chunk_s); граница куска — всегда склейка.
    Длинный кусок без склеек режем на отметках записи k·chunk_s. Вырез или правка в одном месте записи не двигает границы
    остальных кусков (раньше куски копились по 4 минуты готового ролика — вырез 8 с в начале сдвигал все границы).
    Кусок короче min_s секунд ролика — к соседнему (решение только по нему самому и соседу)."""
    R = float(chunk_s)
    pieces = []
    for k in keep:
        a, b, sp = seg(k)
        if sp == 1:
            cuts = [a] + [m * R for m in range(int(a // R) + 1, int(b // R) + 1) if a + 5.0 < m * R < b - 5.0] + [b]
            pieces += [(cuts[i], cuts[i + 1], 1) for i in range(len(cuts) - 1)]
        else:
            pieces.append((a, b, sp))
    chunks, cur, cur_j = [], [], None
    for p in pieces:
        j = int(p[0] // R)
        if cur and j != cur_j:
            chunks.append(cur)
            cur = []
        cur.append(p)
        cur_j = j
    if cur:
        chunks.append(cur)
    out = []
    for c in chunks:   # короткий кусок — к прошлому (первый — к следующему)
        if out and sum(seg_len(p) for p in c) < min_s:
            out[-1] = out[-1] + c
        else:
            out.append(c)
    if len(out) > 1 and sum(seg_len(p) for p in out[0]) < min_s:
        out[1] = out[0] + out[1]
        out = out[1:]
    return out


def same_rec_dirs(ep):
    """10.12: папки других выпусков с той же записью (кнопка «Пересобрать» даёт новый номер, запись там — жёсткая ссылка
    на ту же, reuse_fetched). Новые сверху. Оттуда берём готовые куски и шортсы."""
    try:
        st = os.stat(os.path.join(epdir(ep), 'raw.mp4'))
    except OSError:
        return []
    me, res = clean(ep), []
    for name in os.listdir(MEDIA):
        if name == me or name.startswith('_'):
            continue
        try:
            s2 = os.stat(os.path.join(MEDIA, name, 'raw.mp4'))
        except OSError:
            continue
        if (s2.st_ino, s2.st_dev) == (st.st_ino, st.st_dev):
            od = os.path.join(MEDIA, name, 'out')
            res.append((os.path.getmtime(od) if os.path.isdir(od) else 0, os.path.join(MEDIA, name)))
    return [p for _, p in sorted(res, reverse=True)]


def take_ready(name, sub, dst, look):
    """Готовый файл name из папки sub другого выпуска с той же записью → dst (жёсткая ссылка, место не тратится). True — взяли."""
    for d_ in look or []:
        src = os.path.join(d_, sub, name)
        if os.path.isfile(src):
            try:
                if os.path.exists(dst):
                    os.remove(dst)
                try:
                    os.link(src, dst)
                except OSError:
                    shutil.copyfile(src, dst)
                return True
            except OSError as e:
                print('готовый файл из %s взять не вышло:' % os.path.basename(d_), e, flush=True)
    return False


def nb_frames(path):
    return int(sh(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-count_packets', '-show_entries', 'stream=nb_read_packets',
                   '-of', 'csv=p=0', path]).strip().split()[0])


CHUNK_CACHE_V = 'c2'  # меняется, если меняется способ сборки куска, — старые готовые куски тогда не подходят (c2 — 24.12: склейки кадр в кадр, писк точно на мате)
CHUNK_CUTS_V = 'k1'   # то же для кусков по склейкам записи (своё время куска, отпечаток файлов без пути)


_PATH_RE = re.compile(r"/[^\s:,;'\"\[\]=]+")
_LABEL_RE = re.compile(r'\[([A-Za-z_]\w*)\]')


def _fp(path, out, memo, portable=False):
    """Отпечаток входного файла: файлы этой сборки (фоны заставок, подписи, маски — пересоздаются каждый раз) — по содержимому,
    остальные (запись, вставки, шрифты) — по размеру и времени изменения.
    portable (10.12, куски по склейкам записи): без пути к файлу — имя, размер, время и номер файла на диске. Запись нового номера
    выпуска («Пересобрать») — жёсткая ссылка на ту же: отпечаток тот же, и готовые куски прошлого номера подходят."""
    if path in memo:
        return memo[path]
    st = os.stat(path)
    if os.path.realpath(path).startswith(os.path.realpath(out) + os.sep) and st.st_size < 300 * 1048576:
        h = hashlib.sha1()
        with open(path, 'rb') as f:
            for blk in iter(lambda: f.read(1 << 20), b''):
                h.update(blk)
        v = 'c:' + h.hexdigest()
    elif portable:
        v = 'p:%s:%d:%d:%d' % (os.path.basename(path), st.st_size, int(st.st_mtime), st.st_ino)
    else:
        v = 'f:%s:%d:%d' % (path, st.st_size, int(st.st_mtime))
    memo[path] = v
    return v


def chunk_sig(args, graph, out, portable=False):
    """Отпечаток куска: команда FFmpeg и граф, где пути к файлам заменены их отпечатками, а имена меток — порядковыми
    (номер вставки в метке сдвигается, если убрали вставку раньше, а сам кусок от этого не меняется).
    Совпал — кусок такой же, как в прошлой сборке. portable — куски по склейкам записи (см. _fp)."""
    memo = {}
    def sub_paths(t):
        return _PATH_RE.sub(lambda m: _fp(m.group(0), out, memo, portable) if os.path.isfile(m.group(0)) else m.group(0), t)
    names = {}
    g = _LABEL_RE.sub(lambda m: '[L%d]' % names.setdefault(m.group(1), len(names)), graph)
    h = hashlib.sha1()
    h.update(((CHUNK_CUTS_V if portable else CHUNK_CACHE_V) + '|' + ' '.join(VENC) + '|' + '\x00'.join(sub_paths(str(x)) for x in args) + '|' + sub_paths(g)).encode('utf-8', 'replace'))
    return h.hexdigest()[:16]


def pieces(n):
    """1 кусок, 2 куска, 5 кусков, 21 кусок."""
    n10, n100 = n % 10, n % 100
    w = 'кусок' if (n10 == 1 and n100 != 11) else 'куска' if (2 <= n10 <= 4 and not 12 <= n100 <= 14) else 'кусков'
    return '%d %s' % (n, w)


def redo_label(i, total, todo, hit, spans):
    """15.12: ход пересборки, когда часть кусков готова: что меняю, где это в ролике и сколько беру готовыми.
    i — кусок сейчас (с 0), todo — номера кусков, которые собираются заново, spans — (с, по) секунды ролика у каждого куска."""
    ready = total - len(todo)
    tail = ('остальные %d беру готовыми' % ready) if ready > 1 else 'ещё один беру готовым'
    def where(k):
        sp = spans[k] if 0 <= k < len(spans) else None
        return ' (%s–%s)' % (_mmss(sp[0]), _mmss(sp[1])) if sp else ''
    if not todo:
        return 'Все %s без изменений — беру готовыми' % pieces(total)
    if hit:   # готовый кусок проходит за секунду — показываем сводку
        places = ', '.join(where(k).strip(' ()') for k in todo) if len(todo) <= 3 else ''
        return 'Меняю %s из %d%s, %s' % (pieces(len(todo)), total, (' (%s)' % places) if places else '', tail)
    if len(todo) == 1:
        return 'Меняю кусок %d из %d%s — там правка; %s' % (i + 1, total, where(i), tail)
    return 'Меняю %s из %d: сейчас кусок %d%s; %s' % (pieces(len(todo)), total, i + 1, where(i), tail)


def render_chunked(raw, out, dst, keep, chunk_s, vgraph, agraph, sfx_p, vtotal, cache=False, gaps=None, pr=None, cuts=False, look=None, master=None, par=True):
    """Монтаж по кускам: видео — кусками по ~4 минуты (в графе только вставки куска, время кадров — как в целом ролике),
    звук — одним заходом на весь ролик, потом склейка без пережатия. Память не растёт с длиной ролика и числом вставок:
    одним заходом 26 минут с 43 вставками набирали больше 4 ГБ, кусок — около 1 ГБ.
    cache (03.12, edl.chunk_cache, переключатель «Пересборка по кускам» у направления): готовые куски лежат в out/chunks
    с отпечатком (chunk_sig); при пересборке (убрали вставку после проверки кадров, правка с монтажного стола) кусок
    с тем же отпечатком берётся готовым — заново собираются только изменённые. Выключен — как раньше, всё заново.
    cuts (10.12, edl.chunk_by_cuts, переключатель «Куски по склейкам записи»; только вместе с cache): границы кусков — по месту
    в записи (plan_chunks_cuts), время в графе куска — от его начала (vgraph получает Z — где кусок начинается в ролике),
    поэтому вырез 8 с в начале меняет только первый кусок. Готовые куски ищутся и в папках прошлых номеров выпуска
    с той же записью (look) — «Пересобрать» тоже собирает только изменённое.
    pr = (от, до) — какие проценты задачи занимает монтаж по кускам («Ход выпуска»): видео — до 92% отрезка, звук и склейка — остальное.
    25.12: куски, которые не зависят от прошлых (cuts), собираются по два сразу (chunk_jobs), а звук — рядом с картинкой в своём потоке.
    Команды FFmpeg те же, поэтому и ролик тот же. Кусок рядом не собрался — собираем его один, как раньше; звук — после картинки.
    par=False — всё по очереди, как раньше.
    master(файл) — выравнивание громкости готовой дорожки (audio_master), тоже в потоке звука; итог — в ответе, ключ master."""
    cuts = bool(cuts and cache)
    chunks = plan_chunks_cuts(keep, chunk_s) if cuts else plan_chunks(keep, chunk_s)
    jid = cur_job()
    p0, p1 = pr or (0.0, 100.0)
    pv = p0 + (p1 - p0) * 0.92
    cdir = os.path.join(out, 'chunks')
    used, reused, from_prev = set(), 0, 0
    tv = time.time()
    if cache:
        os.makedirs(cdir, exist_ok=True)
    if len(chunks) < 2:
        raise RuntimeError('ролик короткий — по кускам не нужно')
    parts, temp, off, h0 = [], [], 0, 0.0
    want, lag, lag_at = 0, 0, 0.0   # 24.12: сколько кадров должно быть по звуку — картинка и голос не должны разойтись
    redo = []   # 15.12: куски, собранные заново: [номер, с какой по какую секунду ролика]
    audio = os.path.join(out, 'audio.m4a')
    temp.append(audio)
    snd = {'mix': 0, 'master_s': 0, 'master': None}      # сколько шёл звук и чем кончилось выравнивание
    pool = side = None

    def mix_audio(show):
        """Звук всего ролика: голос, звуки монтажа, писк; потом громкость. show — показывать ход (когда идёт один, без картинки)."""
        t_ = time.time()
        args_, fl_ = ['ffmpeg', '-y', '-v', 'error', '-i', raw], []
        alast_ = agraph(args_, fl_, 1, sfx_p)
        pa_ = pv + (p1 - pv) * 0.7
        sh(args_ + ['-filter_complex', ';'.join(fl_), '-map', '[%s]' % alast_, '-vn', '-c:a', 'aac', '-b:a', '160k', audio], timeout=3600,
           track=(vtotal, lambda f_, sp_, t_: prog(jid, pct=round(pv + (pa_ - pv) * (f_ or 0), 1))) if show else None)
        snd['mix'], t_ = int(time.time() - t_), time.time()
        if master:
            snd['master'] = master(audio)
            snd['master_s'] = int(time.time() - t_)

    def build(i, pk, h0_, T0_):
        """Граф куска i (команда FFmpeg, файл графа) и, с кэшем, имя готового куска по отпечатку."""
        last_ = i == len(chunks) - 1
        hl_ = sum(seg_len(p) for p in pk)
        gl_ = sum(d for h, d in (gaps or []) if h0_ - 1e-6 <= h < h0_ + hl_ - 1e-6)   # вклейки в этом куске
        ss_ = max(0.0, grid(pk[0][0] - 1.0))
        Z_ = None
        if cuts:   # время куска — от его начала; Z — где он начинается в ролике (план монтажа, мс)
            Z_ = h0_ + sum(d for h, d in (gaps or []) if h < h0_ - 1e-6)
            args_, fl_, vlast_, _ = vgraph(0.0, (vtotal - Z_) if last_ else (hl_ + gl_), (ss_, pk, h0_, Z_), last_)
        else:
            args_, fl_, vlast_, _ = vgraph(T0_, vtotal if last_ else T0_ + hl_ + gl_, (ss_, pk, h0_), last_)
        fl_.append('[%s]setpts=PTS-STARTPTS[vc]' % vlast_)
        script_ = os.path.join(out, 'graph_%02d.txt' % i)
        with open(script_, 'w', encoding='utf-8') as f:
            f.write(';\n'.join(fl_))
        if script_ not in temp:
            temp.append(script_)
        part_ = None
        if cache:
            if cuts:
                part_ = os.path.join(cdir, 'k_%s.mp4' % chunk_sig(args_, ';\n'.join(fl_), out, portable=True))
            else:
                part_ = os.path.join(cdir, 'part_%02d_%s.mp4' % (i, chunk_sig(args_, ';\n'.join(fl_), out)))
        return {'args': args_, 'script': script_, 'part': part_, 'hl': hl_, 'gl': gl_, 'last': last_,
                'span': (Z_, vtotal if last_ else Z_ + hl_ + gl_) if Z_ is not None else None}

    try:
        # 15.12: куски по склейкам — граф куска не зависит от прошлых, поэтому заранее видно, какие готовы (отпечаток тот же).
        # Тогда ход пересборки честный: «Меняю 1 кусок из 6 (9:02–12:31), остальные 5 беру готовыми», проценты — по тому,
        # что собирается заново. Не вышло посчитать заранее — идём по кускам как раньше.
        pre = []
        if cuts:
            prog(jid, label='Смотрю, какие куски поменялись', pct=round(p0, 1))
            try:
                hh = 0.0
                for i, pk in enumerate(chunks):
                    b_ = build(i, pk, hh, 0.0)
                    hh += b_['hl']
                    nm = os.path.basename(b_['part'])
                    b_['ready'] = os.path.isfile(b_['part']) or any(os.path.isfile(os.path.join(d_, 'out', 'chunks', nm)) for d_ in (look or []))
                    pre.append(b_)
            except Exception as e:
                print('заранее посчитать готовые куски не вышло, иду по кускам как раньше:', e, flush=True)
                pre = []
        todo = [i for i, b_ in enumerate(pre) if not b_['ready']]
        edit = bool(pre) and len(todo) < len(chunks)   # пересборка: часть кусков уже собрана
        spans = [b_['span'] for b_ in pre]
        todo_s = sum(max(0.1, spans[i][1] - spans[i][0]) for i in todo) if edit else 0.0
        acc = 0.0   # сколько секунд ролика из изменённых кусков уже собрано заново
        # 25.12: звук — сразу, рядом с картинкой
        side = ThreadPoolExecutor(max_workers=1, thread_name_prefix='sound') if par else None
        if side:
            def mix_side():
                _TL.jid = jid
                mix_audio(False)
            snd['fut'] = side.submit(mix_side)
        # 25.12: независимые куски — по два сразу
        jobs = max(1, min(chunk_jobs(), len(todo))) if par and pre and cache else 1
        fut, got = {}, {}
        if jobs > 1:
            pool = ThreadPoolExecutor(max_workers=jobs, thread_name_prefix='chunk')
            need_s = max(1.0, sum(max(0.1, spans[i][1] - spans[i][0]) for i in todo))

            def cook(i):
                """Собрать кусок i рядом с другим. Ход — общий на все куски."""
                _TL.jid = jid
                b_, t_, sl = pre[i], time.time(), max(0.1, spans[i][1] - spans[i][0])

                def tick(f_, sp_, _t):
                    got[i] = (sl * (f_ or 0), sp_ or 0)
                    n_ = sum(1 for x in fut.values() if x.done())
                    prog(jid, label='Собираю видео: готово %d из %d %s, по %d сразу' % (n_, len(todo), 'куска' if len(todo) % 10 == 1 and len(todo) % 100 != 11 else 'кусков', jobs),
                         chunk=[min(len(todo), n_ + 1), len(todo)],
                         pct=round(p0 + (pv - p0) * min(1.0, sum(x[0] for x in list(got.values())) / need_s), 1),
                         speed_x=round(sum(x[1] for k, x in list(got.items()) if k in fut and not fut[k].done()), 2) or None)
                sh(b_['args'] + ['-filter_complex_script', b_['script'], '-map', '[vc]', '-an'] + VENC + [b_['part'] + '.tmp.mp4'], timeout=3 * 3600, track=(sl, tick))
                os.replace(b_['part'] + '.tmp.mp4', b_['part'])
                got[i] = (sl, 0)
                return time.time() - t_
            for i in todo:
                fut[i] = pool.submit(cook, i)
        solo, mended = False, []      # solo: кусок рядом с другим не собрался — остальные по одному, как раньше

        def mend(i, b_, part, n, need):
            """28.12: кусок вышел не той длины, что его звук. FFmpeg закончил раньше и ошибки не сказал (первый кусок выпуска 28.12 — на 60 кадров короче), и губы шли на 2 с впереди голоса
            до конца ролика. Собираем кусок ещё раз — один и с запасом записи; снова мало — стоит последний кадр, лишнее — отрезаем: дальше губы с голосом. → (кадров, как починили)."""
            said, tmp_, a2 = FF_SAID.pop(part + '.tmp.mp4', '') or FF_SAID.pop(part, ''), part + '.mend.mp4', [str(x) for x in b_['args']]
            print('кусок %d: кадров %d вместо %d — собираю ещё раз%s' % (i + 1, n, need, '; FFmpeg говорил: ' + said if said else ''), flush=True)
            if '-t' in a2:
                k = a2.index('-t') + 1
                a2[k] = '%.3f' % (float(a2[k]) + 6)
            was, how = n, 'не вышло'
            for step in ('собран ещё раз', 'дотянут последним кадром'):
                try:
                    if step == 'собран ещё раз':
                        prog(jid, label='Кусок %d вышел короче голоса — собираю ещё раз' % (i + 1))
                        sh(a2 + ['-filter_complex_script', b_['script'], '-map', '[vc]', '-an'] + VENC + [tmp_], timeout=3 * 3600)
                    else:
                        sh(['ffmpeg', '-y', '-v', 'error', '-i', part, '-vf', 'tpad=stop_mode=clone:stop_duration=%.3f' % (max(0, need - n) / float(FPS) + 1), '-frames:v', str(need), '-an'] + VENC + [tmp_], timeout=3600)
                    m = nb_frames(tmp_)
                except Exception as e:  # noqa — остаётся как есть, разойдётся — скажет проверка файла
                    print('кусок %d: %s — не вышло: %s' % (i + 1, step, str(e)[:300]), flush=True)
                    continue
                if abs(m - need) < abs(n - need):
                    os.replace(tmp_, part)
                    n, how = m, step
                elif os.path.exists(tmp_):
                    os.remove(tmp_)
                if abs(n - need) < 2:
                    break
            mended.append([i + 1, was, need, n, how, said[:160]])
            print('кусок %d: %s, кадров %d из %d' % (i + 1, how, n, need), flush=True)
            return n
        for i, pk in enumerate(chunks):
            T0 = off / float(FPS)
            b_ = pre[i] if pre else build(i, pk, h0, T0)
            need_n = chunk_frames(pk, gaps, h0)
            want += need_n
            h0 += b_['hl']
            args, script, part = b_['args'], b_['script'], b_['part']
            T1 = vtotal if b_['last'] else T0 + b_['hl'] + b_['gl']
            t0 = time.time()
            hit, cooked = False, None
            if i in fut and not solo:
                try:
                    cooked = fut[i].result()
                except Exception as e:
                    solo = True
                    print('кусок %d рядом с другим не собрался, дальше — по одному: %s' % (i + 1, str(e)[:300]), flush=True)
                    pool.shutdown(wait=True, cancel_futures=True)
            if i in fut and solo and fut[i].done() and not fut[i].cancelled() and fut[i].exception() is None:
                cooked = fut[i].result()      # успел собраться до остановки
            if cache and cooked is not None:
                used.add(os.path.basename(part))
            elif cache:
                used.add(os.path.basename(part))
                hit, prev = os.path.isfile(part), False
                if not hit and cuts and take_ready(os.path.basename(part), os.path.join('out', 'chunks'), part, look):
                    hit = prev = True   # такой кусок уже собран прошлым номером этого выпуска
                if hit:
                    try:
                        n = nb_frames(part)
                        from_prev += 1 if prev else 0
                    except Exception:
                        hit = False
            done_s = off / float(FPS)
            if cooked is not None or (fut and not solo):
                d0 = 0.0      # ход показывают сами куски
            elif edit:
                d0 = acc
                prog(jid, label=redo_label(i, len(chunks), todo, hit, spans), chunk=[i + 1, len(chunks)],
                     pct=round(p0 + (pv - p0) * min(1.0, acc / max(1.0, todo_s)), 1))
            else:
                d0 = done_s
                prog(jid, label='Собираю видео: кусок %d из %d%s' % (i + 1, len(chunks), ' (без изменений — беру готовый)' if hit else ''),
                     pct=round(p0 + (pv - p0) * min(1.0, done_s / max(1.0, vtotal)), 1), chunk=[i + 1, len(chunks)])
            if cooked is not None:
                n = nb_frames(part)
                acc += max(0.1, T1 - T0)
                redo.append([i + 1, round(T0, 1), round(T0 + n / float(FPS), 1)])
            elif not hit:
                if not part:
                    part = os.path.join(out, 'part_%02d.mp4' % i)
                    temp.append(part)
                tmp_part = part + '.tmp.mp4' if cache else part
                seg_s = max(0.1, T1 - T0)
                base_s = todo_s if edit else vtotal
                sh(args + ['-filter_complex_script', script, '-map', '[vc]', '-an'] + VENC + [tmp_part], timeout=3 * 3600,
                   track=(seg_s, lambda f_, sp_, t_, d0=d0, sl=seg_s, bs=base_s: prog(jid, pct=round(p0 + (pv - p0) * min(1.0, (d0 + sl * (f_ or 0)) / max(1.0, bs)), 1),
                                                                                       speed_x=round(sp_, 2) if sp_ else None)))
                if cache:
                    os.replace(tmp_part, part)
                n = nb_frames(part)
                acc += seg_s
                redo.append([i + 1, round(T0, 1), round(T0 + n / float(FPS), 1)])
            else:
                reused += 1
            if b_['last'] and b_.get('span'):      # в последнем — ещё энд-карта: она может быть чуть короче, речь — нет
                need_n = max(need_n, int(round((b_['span'][1] - b_['span'][0]) * FPS)) - 15)
            if n < need_n - 1 or n > need_n + 1 and not b_['last']:
                n = mend(i, b_, part, n, need_n)
                if hit:
                    reused -= 1
                    redo.append([i + 1, round(T0, 1), round(T0 + n / float(FPS), 1)])
            print('кусок %d/%d: %.0f–%.0f с ролика, %d кадров, %d с%s' % (i + 1, len(chunks), T0, T0 + n / float(FPS), n, cooked if cooked is not None else time.time() - t0,
                                                               ' (без изменений — взят готовый)' if hit else ' (рядом с другим)' if cooked is not None else ''), flush=True)
            parts.append(part)
            off += n
            if not b_['last'] and abs(off - want) > abs(lag):   # в последнем куске ещё энд-карта
                lag, lag_at = off - want, off / float(FPS)
        if lag:
            print('картинка и голос разошлись: %+d кадров к %s' % (lag, _mmss(lag_at)), flush=True)
        tv, ta = time.time() - tv, time.time()
        pa = pv + (p1 - pv) * 0.7
        if not (side and snd['fut'].done()):      # звук, собранный рядом с картинкой, уже готов — показывать нечего
            prog(jid, label='Свожу звук: голос, звуки монтажа, писк' + (' — на весь ролик' if edit else ''), pct=round(pv, 1), chunk=None)
        ok_ = False
        if side:
            try:
                snd['fut'].result()
                ok_ = True
            except Exception as e:  # noqa — рядом с картинкой звук не вышел: сводим сейчас, как раньше
                print('звук рядом с картинкой не собрался, свожу после неё:', str(e)[:300], flush=True)
        if not ok_:
            mix_audio(True)
        ta, tc = time.time() - ta, time.time()
        prog(jid, label='Склеиваю куски в один ролик' + (' (без пережатия)' if edit else ''), pct=round(pa, 1))
        lst = os.path.join(out, 'parts.txt')
        temp.append(lst)
        with open(lst, 'w', encoding='utf-8') as f:
            f.write(''.join("file '%s'\n" % os.path.relpath(p, out) for p in parts))
        sh(['ffmpeg', '-y', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', lst, '-i', audio, '-map', '0:v', '-map', '1:a',
            '-c', 'copy', '-movflags', '+faststart', dst], timeout=3600)
        vd = probe(dst)['duration']
        if abs(vd - vtotal) > 1.5:
            raise RuntimeError('склейка кусков вышла другой длины: %.1f с вместо %.1f' % (vd, vtotal))
        if cache:  # куски прошлых сборок, которые уже не нужны, — убираем
            for f in os.listdir(cdir):
                if f not in used:
                    try:
                        os.remove(os.path.join(cdir, f))
                    except OSError:
                        pass
            print('пересборка по кускам: готовыми взято %d из %d%s' % (reused, len(chunks), (' (у прошлого номера — %d)' % from_prev) if from_prev else ''), flush=True)
        res = {'chunks': len(chunks), 'reused': reused, 'redo': redo, 'lag_ms': int(round(1000.0 * lag / FPS)), 'lag_at_s': round(lag_at, 1)}
        if mended:
            res['mended'] = mended
        if cuts:   # 10.12: сколько взято у прошлого номера выпуска и сколько шло видео / звук / склейка
            res.update(mode='cuts', from_prev=from_prev, secs={'video': int(tv), 'audio': snd['mix'], 'concat': int(time.time() - tc)})
        if side or jobs > 1:      # 25.12: по сколько кусков сразу, звук рядом, сколько его ещё ждали после картинки
            res.update(jobs=1 if solo else jobs, sound='рядом' if ok_ and side else 'после', wait_audio_s=int(ta))
        if master:
            res['master'], res['master_s'] = snd['master'], snd['master_s']
        return res
    finally:
        for x in (pool, side):      # ошибка посреди сборки: не оставлять FFmpeg работать в фоне над тем, что уже не нужно
            if x is not None:
                x.shutdown(wait=True, cancel_futures=True)
        for f in temp:
            try:
                os.remove(f)
            except OSError:
                pass


def do_render_safe(ep, edl):
    """Монтаж с эффектами; если не собрался — второй заход в безопасном режиме: без наездов, звуков, писка,
    чистки голоса и новой раскладки шортсов (ролик важнее эффектов). В ответе — safe_mode с причиной."""
    try:
        return do_render(ep, edl)
    except Exception as e:
        if edl.get('multicam', True) is not False and os.path.isfile(os.path.join(epdir(ep), 'phone.mp4')) and 'raw.mp4' not in str(e):
            # 06.12 NODA: с телефоном в кадре не собралось — сначала собираем по записи ноутбука, со всеми остальными эффектами
            print('монтаж с телефоном не собрался, собираю по записи ноутбука:', e, flush=True)
            warn('С телефоном в кадре монтаж не собрался — собираю по записи ноутбука')
            try:
                r = do_render(ep, dict(edl, multicam=False))
                r['multicam_dropped'] = str(e)[:300]
                return r
            except Exception as e2:
                e = e2
                edl = dict(edl, multicam=False)
        if 'raw.mp4' not in str(e) and hop_script(ep, edl) is not None:   # 27.12: с «Перелётом» не собралось — с «Радаром», всё остальное как было
            print('монтаж с «Перелётом» не собрался, собираю с «Радаром»:', e, flush=True)
            warn('С «Перелётом» монтаж не собрался — собираю с «Радаром»')
            try:
                r = do_render(ep, dict(json.loads(json.dumps(edl)), hop=False))
                r['hop_dropped'] = str(e)[:300]
                return r
            except Exception as e2:
                e = e2
                edl = dict(edl, hop=False)
        if edl.get('gaps') and 'raw.mp4' not in str(e):   # 05.12: с вклейками под «Радар» не собралось — без них, времена как раньше
            print('монтаж с вклейками не собрался, собираю без них:', e, flush=True)
            warn('Монтаж с вклейками «Радара» не собрался — собираю заново без них')
            try:
                r = do_render(ep, strip_gaps(edl))
                r['gaps_dropped'] = str(e)[:300]
                return r
            except Exception as e2:
                e = e2
                edl = strip_gaps(edl)
        if edl.get('_safe') or 'raw.mp4' in str(e):
            raise
        print('монтаж с эффектами не собрался, собираю в безопасном режиме:', e, flush=True)
        warn('Монтаж с эффектами не собрался — собираю заново без наездов, звуков и чистки голоса')
        r = do_render(ep, dict(edl, zoom='off', sfx=False, bleep=False, denoise=False, shorts_layout='crop', _safe=True))
        r['safe_mode'] = str(e)[:300]
        return r


RENDER_CODE = steps.code_sig(os.path.dirname(os.path.abspath(__file__))) if STEPS_ON else ''   # код поменялся — собранное раньше не «готово»


def step_render(ep, a, j):
    """Сборка как шаг: план — из файла (задача переживает перезапуск), сделанные куски берутся готовыми."""
    d = epdir(ep)
    with gzip.open(os.path.join(d, a['edl_file']), 'rt', encoding='utf-8') as f:
        edl = json.load(f)
    if int(j.get('starts') or 0) >= steps.MAX_STARTS and not edl.get('_safe'):
        warn('Сервер дважды перезапускался на этой сборке — собираю без наездов, звуков и чистки голоса, чтобы хватило памяти')
        edl = dict(edl, zoom='off', sfx=False, bleep=False, denoise=False, shorts_layout='crop', _safe=True)
    res = do_render_safe(ep, edl)
    need = {a['edl_file']} | {(x.get('args') or {}).get('edl_file') for x in list(JOBS.values()) if x.get('status') in ('queued', 'running')}
    for f in os.listdir(d):   # планы прошлых сборок этого выпуска больше не нужны
        if f.startswith('render_') and f.endswith('.json.gz') and f not in need:
            os.remove(os.path.join(d, f))
    out = os.path.join(d, 'out')
    return res, [os.path.join(out, 'final.mp4'), os.path.join(out, 'subs.srt')] + [os.path.join(out, clean(x.get('name')) + '.mp4') for x in res.get('shorts') or []]


STEP_FN['render'] = step_render


@app.post('/render')
async def render(req: Request):
    b = await req.json()
    edl = b.get('edl') or {}
    asr = edl.pop('asr', None) if isinstance(edl, dict) else None   # 14.12: расшифровка — в файл рядом с записью, в монтаж не идёт
    if isinstance(asr, dict):
        try:
            asr_save(b.get('episode_id'), asr)
        except Exception as e:  # не сохранилась — «Пересобрать» расшифрует заново, как раньше
            print('расшифровку сохранить не вышло:', e, flush=True)
    ep = b.get('episode_id')
    if STEPS_ON and ep:   # тот же план, та же запись и те же файлы вставок — та же сборка («Радар» рисуется каждый раз сам — не в счёт)
        d = epdir(ep)
        fp_ = steps.fp('r1', RENDER_CODE, edl, hop_script(ep, edl) is not None, steps.sig(os.path.join(d, 'raw.mp4')),
                       [[i.get('path'), steps.sig(i['path'])] for i in edl.get('inserts') or [] if i.get('path') and i.get('kind') != 'stinger'])
        name = 'render_%s.json.gz' % fp_
        with gzip.open(os.path.join(d, name + '.tmp'), 'wt', encoding='utf-8', compresslevel=5) as f:
            json.dump(edl, f, ensure_ascii=False)
        os.replace(os.path.join(d, name + '.tmp'), os.path.join(d, name))
        return submit_step('render', ep, {'edl_file': name}, fp_)
    return submit(do_render_safe, ep, edl, ep=ep, kind='render')


# ---------- кадры для проверки глазами ----------
def do_frames(ep, items, width, file=''):
    name = file if re.fullmatch(r'short_\d+\.mp4', str(file or '')) else 'final.mp4'  # кадры из шортса — по имени файла
    final = os.path.join(epdir(ep, 'out'), name)

    def grab(it):
        t = max(0.0, float(it.get('t_ms', 0)) / 1000)
        p = subprocess.run(['ffmpeg', '-v', 'error', '-ss', '%.3f' % t, '-i', final, '-frames:v', '1', '-vf', 'scale=%d:-2' % width,
                            '-q:v', '5', '-f', 'image2', '-c:v', 'mjpeg', 'pipe:1'], capture_output=True, timeout=60)
        if p.returncode == 0 and p.stdout:
            return {'marker': str(it.get('marker')), 't_ms': int(t * 1000), 'b64': base64.b64encode(p.stdout).decode()}
        return None
    # 25.12: кадр — это распаковка нескольких секунд ролика до него; по одному 60 кадров шли 40 с, по четыре — в разы быстрее. Порядок прежний
    with ThreadPoolExecutor(max_workers=max(1, min(4, os.cpu_count() or 1)), thread_name_prefix='frame') as ex:
        res = [x for x in ex.map(grab, (items or [])[:120]) if x]
    return {'frames': res}


VIDEO_EXT = ('.mp4', '.mov', '.webm', '.mkv', '.m4v')


def do_insert_frames(items, box):
    """Проверка вставок ДО записи (К4 «Проверка вставок до записи», 05.12): кадры из самих файлов вставок.
    Картинка — один кадр, видео — два (начало и середина). Только файлы внутри папки медиа."""
    root = os.path.realpath(MEDIA)
    res, missing = [], []
    for it in (items or [])[:80]:
        marker, path = str(it.get('marker') or ''), os.path.realpath(str(it.get('path') or ''))
        if not path.startswith(root + os.sep) or not os.path.isfile(path):
            missing.append(marker)
            continue
        video = path.lower().endswith(VIDEO_EXT)
        times = [None]
        if video:
            try:
                dur = probe(path)['duration'] or 0
            except Exception:
                dur = 0
            times = [min(1.5, dur / 3), dur / 2] if dur > 1 else [0.0]
        for t in times:
            cmd = ['ffmpeg', '-v', 'error'] + (['-ss', '%.2f' % t] if t is not None else []) + \
                  ['-i', path, '-frames:v', '1', '-vf', 'scale=%d:%d:force_original_aspect_ratio=decrease' % (box, box),
                   '-q:v', '5', '-f', 'image2', '-c:v', 'mjpeg', 'pipe:1']
            p = subprocess.run(cmd, capture_output=True, timeout=60)
            if p.returncode == 0 and p.stdout:
                res.append({'marker': marker, 'video': video, 't': None if t is None else round(t, 2),
                            'b64': base64.b64encode(p.stdout).decode()})
            elif t is times[0]:
                missing.append(marker)
    return {'frames': res, 'missing': missing}


@app.post('/insert_frames')
async def insert_frames(req: Request):
    b = await req.json()
    return await bg(do_insert_frames, b.get('items'), max(256, min(1024, int(b.get('box') or 640))))


# ---------- живое видео по сюжетам (23.12, задача 76): скачать, разобрать, вырезать — worker/live.py; что и куда ставить, решает Студия (livevideo.py) ----------
def do_live_probe(b):
    """Один ролик-кандидат: скачать целиком, склейки, кадры для просмотра. Не подошёл — {ok: false, why}: это не сбой, Студия возьмёт другой."""
    d, cid = epdir(b.get('episode_id'), 'live'), clean(b.get('id'))
    max_s = max(20, min(300, int(b.get('max_s') or mlive.MAX_S)))
    try:
        p = mlive.grab(d, cid, str(b.get('media_url') or ''), str(b.get('post_url') or ''), fetch, sh, safe_url, max_mb=max(5, min(200, int(b.get('max_mb') or 60))), max_s=max_s)
        return dict(mlive.scan(p, probe, n=max(1, min(10, int(b.get('n') or 6))), box=max(256, min(768, int(b.get('box') or 448))), max_s=max_s), ok=True, id=cid)
    except Exception as e:  # noqa
        try:
            os.remove(os.path.join(d, cid + '.mp4'))
        except OSError:
            pass
        return {'ok': False, 'id': cid, 'why': str(e).strip()[-300:]}


def do_live_cut(b):
    """Кусок ролика → вставка выпуска (dry — в папку live: репетиция, выпуск не трогаем)."""
    ep, cid = b.get('episode_id'), clean(b.get('id'))
    src = os.path.join(epdir(ep, 'live'), cid + '.mp4')
    if not os.path.isfile(src):
        raise ValueError('ролик %s не скачан' % cid)
    pr = probe(src)
    a, z = mlive.tidy_window(b.get('scenes') or [], b.get('a') or 0, b.get('b') or 0, pr['duration'], want=float(b.get('want') or 10), max_len=float(b.get('max_len') or 25))
    out = os.path.join(epdir(ep, 'live' if b.get('dry') else 'inserts'), clean(b.get('name') or cid) + '.mp4')
    mlive.cut(src, a, z, out, sh)
    q = probe(out)
    return {'path': out, 'ms': int(round(q['duration'] * 1000)), 'a': a, 'b': z, 'w': q['width'], 'h': q['height'], 'url': pub(out)}


def do_live_reel(b):
    root, items = os.path.realpath(MEDIA), []
    for it in (b.get('items') or [])[:40]:
        p = os.path.realpath(str(it.get('path') or ''))
        if p.startswith(root + os.sep) and os.path.isfile(p):
            items.append({'path': p, 'label': it.get('label')})
    if not items:
        raise ValueError('нечего собирать')
    out = mlive.reel(items, os.path.join(epdir(b.get('episode_id'), 'live'), 'reel.mp4'), sh, FONT, each=max(2.0, min(12.0, float(b.get('each') or 6))))
    return {'path': out, 'url': pub(out), 'n': len(items), 's': round(probe(out)['duration'], 1)}


def do_live_clean(b):
    """Убрать ролики-кандидаты; keep_reel — после репетиции: остаётся только нарезка, её уберёт обычная уборка."""
    d, n = os.path.join(MEDIA, clean(b.get('episode_id')), 'live'), 0
    for f in os.listdir(d) if os.path.isdir(d) else []:
        if not (b.get('keep_reel') and f == 'reel.mp4'):
            n += os.path.getsize(os.path.join(d, f))
            os.remove(os.path.join(d, f))
    if os.path.isdir(d) and not os.listdir(d):
        os.rmdir(d)
    return {'ok': True, 'freed_mb': round(n / 1e6, 1)}


LIBRARY = '_library'      # медиатека (23.12, задача 77): копии фото, стоявших в выпусках; обычная уборка их не трогает


def _in_media(path):
    p, root = os.path.realpath(str(path or '')), os.path.realpath(MEDIA)
    return p if p.startswith(root + os.sep) and os.path.isfile(p) else ''


def do_live_photos(b):
    """Паспорт фото: отпечаток (тот же снимок узнаётся в другом размере и сжатии), размеры, кадр 512 px для просмотра. Не открылось — пропускаем."""
    import numpy as np
    from PIL import Image, ImageOps
    out = []
    for it in (b.get('items') or [])[:80]:
        p = _in_media(it.get('path'))
        if not p:
            continue
        try:
            im = ImageOps.exif_transpose(Image.open(p)).convert('RGB')
            w, h = im.size
            sig = mlive.dhash(np.asarray(im.convert('L').resize((mlive.GW, mlive.GH), Image.BILINEAR)))
            im.thumbnail((512, 512))
            f = io.BytesIO()
            im.save(f, 'JPEG', quality=80)
            out.append({'id': str(it.get('id')), 'sig': sig, 'w': w, 'h': h, 'b64': base64.b64encode(f.getvalue()).decode()})
        except Exception as e:  # noqa
            print('паспорт фото не вышел:', p, str(e)[:120], flush=True)
    return {'photos': out}


def do_live_keep(b):
    """Копия фото выпуска в медиатеку (_library/<отпечаток>.jpg): длинная сторона до 1920, уже лежит — не переписываем."""
    from PIL import Image, ImageOps
    d, out = os.path.join(MEDIA, LIBRARY), []
    os.makedirs(d, exist_ok=True)
    for it in (b.get('items') or [])[:80]:
        p, name = _in_media(it.get('path')), clean(it.get('name'))
        if not p or not name:
            continue
        dst = os.path.join(d, name + '.jpg')
        try:
            if not os.path.isfile(dst):
                im = ImageOps.exif_transpose(Image.open(p)).convert('RGB')
                im.thumbnail((1920, 1920))
                im.save(dst + '.tmp', 'JPEG', quality=88)
                os.replace(dst + '.tmp', dst)
            out.append({'id': str(it.get('id')), 'file': dst})
        except Exception as e:  # noqa
            print('фото в медиатеку не легло:', p, str(e)[:120], flush=True)
    return {'files': out}


LIVE_FN = {'probe': do_live_probe, 'cut': do_live_cut, 'reel': do_live_reel, 'clean': do_live_clean, 'photos': do_live_photos, 'keep': do_live_keep}


@app.post('/live/{what}')
async def live_video(what: str, req: Request):
    if mlive is None or what not in LIVE_FN:
        return JSONResponse({'error': 'нет модуля live' if mlive is None else 'нет такого действия'}, status_code=501 if mlive is None else 404)
    return await bg(LIVE_FN[what], await req.json())


@app.post('/frames')
async def frames(req: Request):
    b = await req.json()
    ep = b.get('episode_id')
    ev(ep, 'frames', 'run')   # «Ход выпуска»: К5 взял кадры на проверку Claude
    d = epdir(ep) if (STEPS_ON and ep and not b.get('file')) else None   # 22.12: шаг «кадры» — сразу после сборки (потом кадры спрашивает и Студия)
    if d and time.time() - float((steps.read(d).get('render') or {}).get('end') or 0) > 1800:
        d = None
    if d:
        steps.begin(d, 'frames')
    try:
        res = await bg(do_frames, ep, b.get('items'), int(b.get('width') or 640), str(b.get('file') or ''))
    except Exception as e:
        ev(ep, 'frames', 'err')
        if d:
            steps.fail(d, 'frames', e)
        raise
    ev(ep, 'frames', 'done')
    if d:
        steps.done(d, 'frames', {'n': len(res.get('frames') or [])})
    return res


# ---------- ключевые кадры для разбора видео по смыслу (11.12, «Аналитик» шаг 5; Студия video_review.py) ----------
KF_MAX = 80


def scene_times(path, limit=40, thr=0.3):
    """Запасной путь, когда нет плана: где меняется картинка (фильтр смены сцен ffmpeg), секунды готового ролика."""
    p = subprocess.run(['ffmpeg', '-v', 'info', '-i', path, '-an', '-sn', '-vf', "select='gt(scene,%g)',showinfo" % thr, '-f', 'null', '-'],
                       capture_output=True, text=True, timeout=1800)
    out = []
    for m in re.finditer(r'pts_time:([0-9.]+)', p.stderr or ''):
        t = float(m.group(1))
        if not out or t - out[-1] >= 2.0:
            out.append(t)
    if len(out) > limit:   # равномерно по ролику
        step = len(out) / float(limit)
        out = [out[int(i * step)] for i in range(limit)]
    return out


def do_keyframes(ep, items, width, save, scenes):
    """Маленькие JPEG из готового ролика (out/final.mp4 = время YouTube). items — [{t_ms, marker}] (Студия берёт их из
    монтажного плана: начало вставок, раз в 60 с в кусках с ведущим, окна вокруг горячих мест). Нет items и scenes — кадры по смене
    сцен. save — сложить в out/keyframes/ (k_<мс>.jpg). Нет готового ролика (уборка К7) — пустой ответ с причиной."""
    final = os.path.join(MEDIA, clean(ep), 'out', 'final.mp4')
    if not os.path.isfile(final):
        return {'frames': [], 'missing': 'final', 'error': 'готового ролика на сервере уже нет (уборка через 7 дней)'}
    try:
        dur = float(probe(final).get('duration') or 0)
    except Exception:  # noqa
        dur = 0
    its = [i for i in (items or []) if isinstance(i, dict) and i.get('t_ms') is not None][:KF_MAX]
    if not its and scenes:
        its = [{'t_ms': int(t * 1000), 'marker': 'scene'} for t in scene_times(final)]
    kd = os.path.join(MEDIA, clean(ep), 'out', 'keyframes') if save else ''
    if kd:
        os.makedirs(kd, exist_ok=True)
    res, seen = [], set()
    for it in its:
        t = max(0.0, float(it.get('t_ms') or 0) / 1000)
        if dur:
            t = min(t, max(0.0, dur - 0.08))
        ms = int(round(t * 1000))
        if ms in seen:
            continue
        seen.add(ms)
        fp = os.path.join(kd, 'k_%08d.jpg' % ms) if kd else ''
        data = None
        if fp and os.path.isfile(fp) and os.path.getsize(fp) > 0:
            with open(fp, 'rb') as f:
                data = f.read()
        else:
            p = subprocess.run(['ffmpeg', '-v', 'error', '-ss', '%.3f' % t, '-i', final, '-frames:v', '1',
                                '-vf', 'scale=%d:%d:force_original_aspect_ratio=decrease' % (width, width),
                                '-q:v', '6', '-f', 'image2', '-c:v', 'mjpeg', 'pipe:1'], capture_output=True, timeout=60)
            if p.returncode == 0 and p.stdout:
                data = p.stdout
                if fp:
                    with open(fp, 'wb') as f:
                        f.write(data)
                    try:   # время файла — как у готового ролика: ночная уборка К7 смотрит на свежесть, кадры не должны продлевать жизнь папке
                        st = os.stat(final)
                        os.utime(fp, (st.st_atime, st.st_mtime))
                    except OSError:
                        pass
        if data:
            res.append({'marker': str(it.get('marker') or ''), 't_ms': ms, 'b64': base64.b64encode(data).decode()})
    return {'frames': res, 'duration': round(dur, 2)}


@app.post('/keyframes')
async def keyframes(req: Request):
    b = await req.json()
    ep = str(b.get('episode_id') or '')
    if not ep or clean(ep) != ep:
        return JSONResponse({'error': 'bad episode_id'}, status_code=400)
    return await bg(do_keyframes, ep, b.get('items'), max(160, min(640, int(b.get('width') or 512))), bool(b.get('save', True)),
                    bool(b.get('scenes')))


# ---------- тембр и подача голоса (11.12, «Аналитик» шаг 10, часть 0): кодом, без ИИ ----------
VOICE_SR, VOICE_WIN, VOICE_HOP = 16000, 640, 320          # окно 40 мс, шаг 20 мс
VOICE_FMIN, VOICE_FMAX = 70.0, 400.0                       # мужской и женский голос
VOICE_MAX_S = 3 * 3600


def voice_frames(x):
    """Моно float32 16 кГц → по окнам 40 мс (шаг 20 мс): громкость дБ (от полной шкалы) и высота голоса Гц (0 — не голос).
    Высота — автокорреляция окна (через FFT) в пределах 70–400 Гц, сила пика ≥ 0,45, окно не тише громкой речи на 30 дБ."""
    n = (len(x) - VOICE_WIN) // VOICE_HOP + 1
    if n <= 0:
        return np.zeros(0, np.float32), np.zeros(0, np.float32)
    lo, hi = int(VOICE_SR / VOICE_FMAX), int(VOICE_SR / VOICE_FMIN)
    win = np.hanning(VOICE_WIN).astype(np.float32)
    db_all, f0_all = np.empty(n, np.float32), np.zeros(n, np.float32)
    for s0 in range(0, n, 4000):
        k = min(n, s0 + 4000) - s0
        idx = (np.arange(k) + s0)[:, None] * VOICE_HOP + np.arange(VOICE_WIN)[None, :]
        fr = x[idx]
        fr = fr - fr.mean(axis=1, keepdims=True)
        rms = np.sqrt((fr ** 2).mean(axis=1)) + 1e-9
        db_all[s0:s0 + k] = 20 * np.log10(rms)
        sp = np.fft.rfft(fr * win, 2048, axis=1)
        ac = np.fft.irfft(np.abs(sp) ** 2, axis=1)[:, :hi + 2]
        ac = ac / (ac[:, :1] + 1e-12)
        seg = ac[:, lo:hi + 1]
        j = seg.argmax(axis=1)
        pk = seg[np.arange(k), j]
        lag = (j + lo).astype(np.float32)
        jj = np.clip(j + lo, 1, hi)   # уточнение пика параболой
        a, b, c = ac[np.arange(k), jj - 1], ac[np.arange(k), jj], ac[np.arange(k), jj + 1]
        den = a - 2 * b + c
        off = np.where(np.abs(den) > 1e-9, 0.5 * (a - c) / np.where(np.abs(den) > 1e-9, den, 1), 0)
        f0 = VOICE_SR / (lag + np.clip(off, -1, 1))
        f0_all[s0:s0 + k] = np.where(pk >= 0.45, f0, 0)
    floor = max(-60.0, float(np.percentile(db_all, 95)) - 30)   # тише громкой речи на 30 дБ (или тише −60 дБ) — не голос
    f0_all[db_all < floor] = 0
    return db_all, f0_all


def voice_analyze(x):
    """Ряд по секундам [высота Гц (медиана голосовых окон, 0 — нет голоса), громкость дБ (голосовых окон), доля голоса]
    + сводка: медиана высоты, разброс в полутонах (насколько живо), громкость и её перепады, по минутам."""
    db, f0 = voice_frames(x)
    n = len(db)
    v = f0 > 0
    if v.sum() > 50:   # грубые ошибки (октава вверх/вниз) — дальше ±10 полутонов от медианы — не голос
        med = float(np.median(f0[v]))
        st = 12 * np.log2(np.where(v, f0, med) / med)
        v = v & (np.abs(st) <= 10)
        f0 = np.where(v, f0, 0)
        if v.sum() > 50:   # сглаживание медианой по 5 окнам (дрожь автокорреляции)
            pad = np.pad(f0, 2)
            sm = np.median(np.stack([pad[i:i + n] for i in range(5)]), axis=0)
            f0 = np.where(v & (sm > 0), sm, f0)
    per = int(round(1.0 / (VOICE_HOP / VOICE_SR)))   # окон в секунде
    secs = []
    for s0 in range(0, n, per):
        fv, dv, vv = f0[s0:s0 + per], db[s0:s0 + per], v[s0:s0 + per]
        share = float(vv.mean()) if len(vv) else 0.0
        secs.append([round(float(np.median(fv[vv])), 1) if vv.sum() >= 3 else 0,
                     round(float(np.mean(dv[vv])), 1) if vv.sum() >= 3 else round(float(np.mean(dv)), 1) if len(dv) else -90.0,
                     round(share, 2)])
    out = {'v': 1, 'sr': VOICE_SR, 'step_s': 1, 'seconds': secs, 'duration': round(len(x) / VOICE_SR, 2)}
    out.update(voice_summary(secs, f0[v] if v.any() else None, db[v] if v.any() else None))
    return out


def voice_summary(secs, f0v=None, dbv=None):
    """Сводка по ряду секунд (или по голосовым окнам, если даны). Пустой голос — {}."""
    vs = [s for s in secs if s[0] and s[2] >= 0.3]
    if len(vs) < 10:
        return {'speech_s': len(vs)}
    f = np.asarray(f0v if f0v is not None and len(f0v) > 50 else [s[0] for s in vs], np.float64)
    med = float(np.median(f))
    st = 12 * np.log2(f / med)
    ld = np.asarray([s[1] for s in vs], np.float64)
    o = {'speech_s': len(vs), 'pitch_hz': round(med, 1), 'pitch_st': round(float(np.std(st)), 2),
         'pitch_range_st': round(float(np.percentile(st, 95) - np.percentile(st, 5)), 1),
         'loud_db': round(float(np.median(dbv if dbv is not None and len(dbv) > 50 else ld)), 1),
         'loud_range_db': round(float(np.percentile(ld, 90) - np.percentile(ld, 10)), 1)}
    mins = []
    for m in range(0, (len(secs) + 59) // 60):
        part = [s for s in secs[m * 60:(m + 1) * 60] if s[0] and s[2] >= 0.3]
        if len(part) < 10:
            mins.append({'m': m, 'speech_s': len(part)})
            continue
        pf = np.asarray([s[0] for s in part], np.float64)
        pst = 12 * np.log2(pf / med)
        mins.append({'m': m, 'speech_s': len(part), 'pitch_hz': round(float(np.median(pf)), 1), 'pitch_st': round(float(np.std(pst)), 2),
                     'loud_db': round(float(np.median([s[1] for s in part])), 1)})
    o['minutes'] = mins
    return o


def do_voice(ep):
    """Звук готового ролика (out/final.mp4 = время YouTube) → тембр и подача по секундам. Нет готового ролика — с причиной."""
    if np is None:
        return {'error': 'нет numpy на сервере монтажа'}
    final = os.path.join(MEDIA, clean(ep), 'out', 'final.mp4')
    if not os.path.isfile(final):
        return {'missing': 'final', 'error': 'готового ролика на сервере уже нет (уборка через 7 дней)'}
    p = subprocess.run(['ffmpeg', '-v', 'error', '-t', str(VOICE_MAX_S), '-i', final, '-vn', '-ac', '1', '-ar', str(VOICE_SR),
                        '-af', 'highpass=f=60', '-f', 's16le', 'pipe:1'], capture_output=True, timeout=900)
    if p.returncode != 0 or not p.stdout:
        return {'error': 'ffmpeg не прочитал звук: ' + p.stderr.decode('utf-8', 'replace')[-300:]}
    x = np.frombuffer(p.stdout, dtype=np.int16).astype(np.float32) / 32768.0
    return voice_analyze(x)


@app.post('/voice')
async def voice(req: Request):
    b = await req.json()
    ep = str(b.get('episode_id') or '')
    if not ep or clean(ep) != ep:
        return JSONResponse({'error': 'bad episode_id'}, status_code=400)
    return await bg(do_voice, ep)


# ---------- как запись выглядит после перевода HDR → SDR (для подбора тонмаппинга глазами) ----------
def do_look(ep, t):
    d = epdir(ep)
    src = next((f for f in (os.path.join(d, 'orig.mp4'), os.path.join(d, 'raw.mp4')) if os.path.isfile(f)), '')
    if not src:
        return {'error': 'нет записи'}
    p = probe(src)
    variants = [('как есть', '')]
    if p.get('transfer') in HDR_TRC:
        variants += [(tm, sdr_chain(p, tm)) for tm in ('hable', 'mobius', 'reinhard')]
        variants.append(('colorspace', 'colorspace=all=bt709:iall=bt2020:fast=1:format=yuv420p,'))
    res = []
    for name, chain in variants:
        r = subprocess.run(['ffmpeg', '-v', 'error', '-ss', '%.2f' % max(0.0, float(t)), '-i', src, '-frames:v', '1',
                            '-vf', 'scale=960:-2,' + chain + 'format=yuvj420p', '-q:v', '4', '-f', 'image2', '-c:v', 'mjpeg', 'pipe:1'],
                           capture_output=True, timeout=180)
        res.append({'name': name, 'b64': base64.b64encode(r.stdout).decode() if r.returncode == 0 else '',
                    'error': '' if r.returncode == 0 else r.stderr.decode(errors='ignore')[-300:]})
    return {'file': os.path.basename(src), 'probe': p, 'looks': res}


@app.post('/look')
async def look(req: Request):
    b = await req.json()
    return await bg(do_look, b.get('episode_id'), float(b.get('t') or 60))


# ---------- доработка (розетки К8) ----------
def do_enhance(ep, stage, step):
    if stage == 'before':
        src = os.path.join(epdir(ep), 'raw.mp4')
        af = {'loudnorm': 'loudnorm=I=-16:TP=-1.5:LRA=11', 'denoise': 'afftdn=nf=-25'}.get(step)
        if not af:
            return {'ok': False, 'step': step, 'note': 'этот шаг не делается до сборки'}
        cmd = ['ffmpeg', '-y', '-v', 'error', '-i', src, '-map', '0:v:0', '-map', '0:a:0', '-c:v', 'copy', '-af', af, '-c:a', 'aac', '-b:a', '192k']
    else:
        src = os.path.join(epdir(ep, 'out'), 'final.mp4')
        vf = {'sharpen': 'unsharp=5:5:0.6', 'color': 'eq=contrast=1.05:saturation=1.08', 'deband': 'deband'}.get(step)
        if not vf:
            return {'ok': False, 'step': step, 'note': 'этот шаг не делается после сборки'}
        cmd = ['ffmpeg', '-y', '-v', 'error', '-i', src, '-vf', vf, '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '21', '-pix_fmt', 'yuv420p', '-c:a', 'copy', '-movflags', '+faststart']
    tmp = src + '.enh.mp4'
    sh(cmd + [tmp], timeout=4 * 3600)
    os.replace(tmp, src)
    return {'ok': True, 'step': step, 'note': ''}


@app.post('/enhance')
async def enhance(req: Request):
    b = await req.json()
    return await bg(do_enhance, b.get('episode_id'), b.get('stage'), str(b.get('step') or ''), pool=HEAVY)


# ---------- место на диске ----------
def size_of(p):
    return sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(p) for f in fs)


@app.post('/trim')
async def trim(req: Request):
    b = await req.json()
    freed = 0
    ep = str(b.get('episode_id') or '')
    if b.get('delete_all'):  # кнопка «Удалить» в Студии: папка выпуска целиком (запись, вставки, готовое видео)
        p = os.path.join(MEDIA, clean(ep))
        if not ep or clean(ep) != ep or os.path.realpath(p) == os.path.realpath(MEDIA):
            return JSONResponse({'ok': False, 'error': 'bad episode_id'}, status_code=400)
        if os.path.isdir(p):
            freed = size_of(p)
            await asyncio.to_thread(shutil.rmtree, p, True)
        return {'ok': True, 'freed_mb': round(freed / 1048576), 'deleted': not os.path.exists(p)}
    if b.get('delete_raw'):
        for f in ('raw.mp4', 'orig.mp4', 'audio.mp3', 'phone.mp4', 'v_raw.mp4', os.path.join('v', 'proxy.mp4'), os.path.join('v', 'takes.mov'), os.path.join('v', 'takes.mp3')):   # 06.12: выровненный телефон NODA — тоже запись; 19.12: короткие — запись 4K и лёгкая копия
            fp = os.path.join(epdir(b.get('episode_id')), f)
            if os.path.exists(fp):
                freed += os.path.getsize(fp)
                os.remove(fp)
        vw = os.path.join(MEDIA, clean(ep), 'v_work') if ep and clean(ep) == ep else ''
        if vw and os.path.isdir(vw):   # 19.12: короткие — промежуточные куски сборки (план v_plan.json остаётся)
            for r_, _, fs in os.walk(vw):
                for f in fs:
                    if os.path.splitext(f)[1].lower() in ('.mp4', '.mkv', '.m4a', '.wav'):
                        fp = os.path.join(r_, f)
                        freed += os.path.getsize(fp)
                        os.remove(fp)
    if b.get('delete_fb'):  # 12.12, уборка после публикации: версия для Facebook (обложка первой секундой) после выхода в Facebook не нужна
        if not ep or clean(ep) != ep:
            return JSONResponse({'ok': False, 'error': 'bad episode_id'}, status_code=400)
        fp = os.path.join(MEDIA, ep, 'out', 'final_fb.mp4')
        if os.path.exists(fp):
            freed += os.path.getsize(fp)
            os.remove(fp)
    if b.get('delete_chunks'):  # 05.12, уборка после публикации: куски для быстрой пересборки опубликованному выпуску не нужны
        if not ep or clean(ep) != ep:
            return JSONResponse({'ok': False, 'error': 'bad episode_id'}, status_code=400)
        cd = os.path.join(MEDIA, ep, 'out', 'chunks')
        if os.path.isdir(cd):
            freed += size_of(cd)
            await asyncio.to_thread(shutil.rmtree, cd, True)
    return {'ok': True, 'freed_mb': round(freed / 1048576)}


# ---------- что лежит на диске (05.12): «Хранилище» в Студии — проверка уборки без входа на сервер ----------
def _store_cat(rel):
    f = os.path.basename(rel)
    if f == 'orig.mp4':
        return 'orig'
    if rel in ('v_raw.mp4', os.path.join('v', 'proxy.mp4'), os.path.join('v', 'takes.mov'), os.path.join('v', 'takes.mp3')):   # 19.12: короткие — запись 4K и лёгкая копия; 24.12 takes — она же, собранная по порядку
        return 'raw'
    if rel.startswith('v_work' + os.sep) and os.path.splitext(f)[1].lower() in ('.mp4', '.mkv', '.m4a', '.wav'):
        return 'chunks'
    if rel.startswith('v_inserts' + os.sep):
        return 'inserts'
    if f in ('raw.mp4', 'raw.mp4.light.mp4', 'phone.mp4', 'phone_src.mp4') or f.endswith('.part') or f.endswith('.part.mp4'):
        return 'raw'
    if f == 'audio.mp3':
        return 'audio'
    if rel.startswith('out' + os.sep + 'chunks' + os.sep):
        return 'chunks'
    if rel == os.path.join('out', 'final.mp4'):
        return 'final'
    if rel.startswith('out' + os.sep):
        return 'shorts' if f.startswith('short') else 'out_other'
    if rel.startswith(('inserts' + os.sep, 'live' + os.sep)):   # live — ролики-кандидаты живого видео (23.12), уходят после подбора
        return 'inserts'
    return 'other'


def do_storage():
    """Папки выпусков по видам файлов (запись 4K, лёгкая копия, звук, готовое видео, куски пересборки, шортсы, вставки).
    Жёсткие ссылки («Пересобрать» берёт ту же запись без скачивания) считаются один раз — у самой старой папки (own),
    в остальных видно, сколько у них общего с ней (shared). Только чтение."""
    seen, eps, tot = set(), [], {}
    for name in sorted(os.listdir(MEDIA)):
        p = os.path.join(MEDIA, name)
        if not os.path.isdir(p):
            continue
        row = {'id': name, 'files': 0, 'bytes': 0, 'own': 0, 'cat': {}, 'mtime': 0.0}
        for r, _, fs in os.walk(p):
            for f in fs:
                fp = os.path.join(r, f)
                try:
                    st = os.lstat(fp)
                except OSError:
                    continue
                c = _store_cat(os.path.relpath(fp, p))
                row['files'] += 1
                row['bytes'] += st.st_size
                row['cat'][c] = row['cat'].get(c, 0) + st.st_size
                row['mtime'] = max(row['mtime'], st.st_mtime)
                if (st.st_dev, st.st_ino) not in seen:
                    seen.add((st.st_dev, st.st_ino))
                    row['own'] += st.st_size
                    tot[c] = tot.get(c, 0) + st.st_size
        row['shared'] = row['bytes'] - row['own']
        eps.append(row)
    du = shutil.disk_usage(MEDIA)
    tmp = 0
    try:
        tmp = sum(os.path.getsize(os.path.join(tempfile.gettempdir(), f)) for f in os.listdir(tempfile.gettempdir())
                  if os.path.isfile(os.path.join(tempfile.gettempdir(), f)))
    except OSError:
        pass
    return {'now': time.time(), 'disk': {'total': du.total, 'used': du.used, 'free': du.free}, 'media_bytes': sum(tot.values()),
            'by_cat': tot, 'episodes': eps, 'state_bytes': size_of(STATE), 'tmp_bytes': tmp, 'jobs': len(JOBS)}


@app.get('/storage')
async def storage():
    return await bg(do_storage)


def do_cleanup(days, raw_days):
    now, freed = time.time(), 0
    for name in os.listdir(MEDIA):
        p = os.path.join(MEDIA, name)
        if not os.path.isdir(p) or name in (LIBRARY, AVTO_CLIPS):      # свои клипы «Автоматизации» (02.01) лежат, пока Алекс их не уберёт
            continue
        times = [os.path.getmtime(os.path.join(r, f)) for r, _, fs in os.walk(p) for f in fs] or [os.path.getmtime(p)]
        if now - max(times) > days * 86400:
            freed += size_of(p)
            shutil.rmtree(p, ignore_errors=True)
            continue
        for f in ('raw.mp4', 'orig.mp4', 'audio.mp3', 'v_raw.mp4'):   # 19.12: v_raw — запись коротких 4K (стол работает с лёгкой копией v/proxy.mp4)
            fp = os.path.join(p, f)
            if os.path.exists(fp) and now - os.path.getmtime(fp) > raw_days * 86400:
                freed += os.path.getsize(fp)
                os.remove(fp)
        cd = os.path.join(p, 'out', 'chunks')  # готовые куски для быстрой пересборки — столько же, сколько запись
        if os.path.isdir(cd) and now - os.path.getmtime(cd) > raw_days * 86400:
            freed += size_of(cd)
            shutil.rmtree(cd, ignore_errors=True)
    for jid in [j for j, v in list(JOBS.items()) if now - v.get('created', now) > 7 * 86400]:
        JOBS.pop(jid, None)
    save_jobs()
    du = shutil.disk_usage(MEDIA)
    return {'freed_mb': round(freed / 1048576), 'disk_free_gb': round(du.free / 1073741824, 1)}


@app.post('/cleanup')
async def cleanup(req: Request):
    b = await req.json()
    return await bg(do_cleanup, float(b.get('days') or 7), float(b.get('raw_days') or 2), pool=HEAVY)


AVTO_CLIPS = 'avto_clips'


# ---------- короткие новости 9:16 (18.12, задача 68; docs/КОРОТКИЕ_НОВОСТИ/00_ПЛАН.md, шаги 3–4) ----------
# Монтаж коротких — vertical.py (компилятор пресетов, 6 шаблонов, субтитры 9:16, плашки, растворения, звук −14 LUFS).
# Здесь — только входы: файлы плана — внутри папки выпуска (или MEDIA), чужие адреса не принимаем.
def _vpath(ep, x):
    """Путь из плана → файл на сервере: относительный — в папке выпуска, абсолютный — только внутри MEDIA."""
    x = str(x or '')
    if not x:
        return x
    p = os.path.realpath(x if os.path.isabs(x) else os.path.join(epdir(ep), x))
    if not p.startswith(os.path.realpath(MEDIA) + os.sep):
        raise ValueError('путь вне папки монтажа: ' + x[:80])
    return p


def _vplan(ep, plan):
    plan = json.loads(json.dumps(plan or {}))
    for k in ('host', 'host_cut'):
        if plan.get(k):
            plan[k] = _vpath(ep, plan[k])
    for sgm in plan.get('segments') or []:
        ins = sgm.get('insert')
        if isinstance(ins, dict) and ins.get('path'):
            ins['path'] = _vpath(ep, ins['path'])
    prep = plan.get('prepared')
    if isinstance(prep, dict) and prep.get('proxy'):
        prep['proxy'] = _vpath(ep, prep['proxy'])
    return plan


def vertical_stream(ep, url, token, jid=None):
    """Запись короткого качается — и тут же, по той же ссылке, делается лёгкая копия 1440×2560 (28.12, задача 96; как у длинных): не ждём конца
    скачивания. Вернёт путь готовой копии или None — тогда её сделает vertical.prepare из скачанного файла, как раньше."""
    raw, out = os.path.join(epdir(ep), 'v_raw.mp4'), os.path.join(epdir(ep, 'v'), 'proxy_stream.mp4')
    hdr, got, made = ['-headers', 'Authorization: Bearer %s\r\n' % token], {}, None

    def dl():
        try:
            drive_download(url, token, raw, jid=jid)
        except Exception as e:  # noqa
            got['err'] = e
    th = threading.Thread(target=dl, daemon=True)
    th.start()
    try:
        p = probe(url, hdr)
        w, h = (p['height'], p['width']) if abs(int(p.get('rotation') or 0)) % 180 == 90 else (p['width'], p['height'])
        if not p['video'] or not p['audio'] or w * 16 > h * 9 * 1.02:        # лежал набок: кадр режется по лицу — для этого нужен весь файл
            raise RuntimeError('кадр не 9:16 — копия после скачивания')
        net = ['-reconnect', '1', '-reconnect_streamed', '1', '-reconnect_on_network_error', '1', '-reconnect_delay_max', '30', '-rw_timeout', '120000000'] + hdr
        inp, v = net + ['-i', url], vertical.probe(url, hdr)
        prog(jid, label='Скачиваю запись и сразу делаю лёгкую копию', expect=['dl', 'light'], rule='min', media_s=round(p['duration'], 1), src='%dx%d' % (w, h))
        skip = vertical.spare_frames(inp, v.get('fps'), v.get('duration'))
        t0 = time.time()
        for sk in ([skip, ()] if skip else [()]):
            try:
                sh(vertical.proxy_cmd(inp, v, vertical.audio_map(url, hdr), out, sdr_chain(p), None, sk), timeout=6 * 3600, track=(p['duration'], light_bar(jid, p['duration'], 'Лёгкая копия 1440×2560')))
                break
            except Exception:  # noqa — без пропуска кадров ещё раз
                if not sk:
                    raise
        if abs(probe(out)['duration'] - p['duration']) > 1.0:
            raise RuntimeError('копия вышла другой длины')
        prog(jid, bar={'k': 'light', 'label': 'Лёгкая копия 1440×2560', 'pct': 100.0, 'eta': 0, 'took': int(time.time() - t0)})
        print('лёгкая копия короткого во время скачивания: %d с%s' % (time.time() - t0, ', лишние кадры 60 к/с пропущены' if skip else ''), flush=True)
        made = out
    except Exception as e:  # noqa
        print('лёгкая копия короткого по ссылке не вышла, сделаю из файла:', str(e)[:300], flush=True)
        prog(jid, label='Скачиваю вертикальную запись с Диска', expect=['dl'], rule='min')
    th.join()
    if got.get('err'):
        raise got['err']
    return made


def do_vertical_fetch(ep, file_id):
    """Вертикальная запись с Диска целиком (без лёгкой копии 1080p длинных) → лёгкая копия 1440×2560 и где лицо."""
    if vertical is None:
        raise RuntimeError('на сервере монтажа нет модуля vertical')
    raw = os.path.join(epdir(ep), 'v_raw.mp4')
    url = 'https://www.googleapis.com/drive/v3/files/%s?alt=media&supportsAllDrives=true' % clean(file_id, 120)
    prog(label='Скачиваю вертикальную запись с Диска', expect=['dl'], rule='min', bars=[])
    made, t0 = None, time.time()
    if str(file_id or '').startswith('rehearse_'):      # репетиция: файл уже здесь — забираем, из списка папки он пропадает
        base = os.path.join(MEDIA, '_rehearse', clean(str(file_id)[len('rehearse_'):]))
        os.replace(base + '.mov', raw)
        if os.path.isfile(base + '.json'):
            os.remove(base + '.json')
    elif LIGHT_STREAM:
        made = vertical_stream(ep, url, gtoken(), cur_job())
    else:
        drive_download(url, gtoken(), raw, jid=cur_job())
    p = probe(raw)
    if not p['video'] or not p['audio']:
        raise RuntimeError('в файле нет видео или звука')
    t1 = time.time()
    # звук для расшифровки — сразу (AssemblyAI начнёт, пока сервер делает лёгкую копию; как /audio у длинных)
    mp3 = os.path.join(epdir(ep), 'audio.mp3')
    sh(['ffmpeg', '-y', '-v', 'error', '-i', raw] + vertical.audio_map(raw) + ['-vn', '-ac', '1', '-ar', '16000', '-b:a', '48k', mp3], timeout=1800)
    try:      # 28.12 (задача 96): свои слова (GigaAM) — рядом с AssemblyAI, как у длинных: сверить время слов, а не ответит он — расшифровать самим
        la_start(epdir(ep), mp3)
    except Exception as e:  # noqa
        print('GigaAM у короткого не запустился:', str(e)[:200], flush=True)
    prog(label='Лёгкая копия 1440×2560 и поиск лица', pct=60)
    res = vertical.prepare(raw, epdir(ep, 'v'), sdr_chain(p), made)
    res.update({'raw': raw, 'audio_url': pub(mp3), 'duration_ms': int(p['duration'] * 1000), 'secs': {'load': int(t1 - t0), 'copy': int(time.time() - t1)}})
    with open(os.path.join(epdir(ep, 'v'), 'prep.json'), 'w', encoding='utf-8') as f:   # /vertical/auto найдёт сам
        json.dump(res, f, ensure_ascii=False)
    if vertical.LOOK:      # губы в копии сверяем сейчас: расшифровка думает 20–60 с, сервер свободен
        threading.Thread(target=vertical.copy_look, args=(raw, res['proxy'], res['source']), daemon=True).start()
    return res


def do_vertical_render(ep, plan):
    if vertical is None:
        raise RuntimeError('на сервере монтажа нет модуля vertical')
    plan = _vplan(ep, plan)
    out = os.path.join(epdir(ep, 'out'), 'final.mp4')
    work = epdir(ep, 'v_work')
    hp = plan.get('host') and not plan.get('host_cut') and not plan.get('prepared')
    vf = sdr_chain(probe(plan['host'])) if hp else ''

    def step(i, n):
        prog(label=f'Короткие: кадр {i} из {n}', pct=round(100.0 * i / max(1, n), 1))
    res = vertical.render(plan, work, out, vf, progress=step)
    res['url'] = pub(out)
    return res


def do_vertical_auto(ep, job):
    """КН3 одним вызовом (шаг 7): слова записи (AssemblyAI) + сценарий коротких + вставки длинных → паузы и дубли → план → ролик.
    Запись уже скачана /vertical/fetch (v/prep.json). Пути вставок длинных — их папки на этом сервере (k_inserts.path)."""
    if vertical is None:
        raise RuntimeError('на сервере монтажа нет модуля vertical')
    job = json.loads(json.dumps(job or {}))
    pj = os.path.join(epdir(ep, 'v'), 'prep.json')
    if not job.get('prepared'):
        if not os.path.isfile(pj):
            raise RuntimeError('запись не подготовлена: сначала /vertical/fetch')
        with open(pj, encoding='utf-8') as f:
            job['prepared'] = json.load(f)
    job['prepared']['proxy'] = _vpath(ep, job['prepared'].get('proxy'))
    v = (job.get('script') or {}).get('v') or {}
    if isinstance(v.get('ready'), dict):   # (19.12) готовое от КН2 — только файлы внутри папки монтажа
        good = {}
        for mk, r in v['ready'].items():
            try:
                good[str(mk)] = dict(r, path=_vpath(ep, r.get('path'))) if isinstance(r, dict) and r.get('path') else None
            except ValueError:
                good[str(mk)] = None
        v['ready'] = {k: x for k, x in good.items() if x}
    rows = []
    for r in job.get('long_inserts') or []:   # чужие пути — мимо (вставка уйдёт в fails, на её месте ведущий)
        try:
            rows.append(dict(r, path=_vpath(ep, r.get('path')) if r.get('path') else ''))
        except ValueError:
            rows.append(dict(r, path='', status='error', note='путь вне папки монтажа'))
    job['long_inserts'] = rows
    out = os.path.join(epdir(ep, 'out'), 'final.mp4')

    def step(i, n):
        prog(label=f'Короткие: кадр {i} из {n}', pct=round(100.0 * i / max(1, n), 1))
    prog(label='Короткие: паузы, дубли и монтажный план', pct=1)
    # 24.12 (задача 83): прочитал весь текст дважды или перечитал кусок в конце — сначала запись по порядку сценария, дальше всё как обычно
    job = vertical.retell(job, epdir(ep, 'v'), lambda i, n: prog(label=f'Короткие: ставлю перечитанное на место — кусок {i} из {n}', pct=1))
    # 22.12 (задача 72): «слух» у коротких — тот же ear.py, что у длинных (переключатель fx_ear направления); не вышло — монтаж по словам
    if EAR_ON and str((job.get('direction') or {}).get('fx_ear') or '').upper() == 'TRUE' and (job.get('script') or {}).get('segments'):
        ws = vertical.aai_words(job.get('words') or job.get('transcript') or [])
        job['ear'] = ear_for_plan(ep, vertical.plan_data(ws, job['script'], **vertical.edit_args(job)), (job.get('takes') or {}).get('audio'))
    res = vertical.auto(job, epdir(ep, 'v_work'), out, '', progress=step)
    res['url'] = pub(out)
    res['final_url'] = res['url']
    return res


def _map916(loop, ep, marker, spec):
    """Карта-локатор сразу 9:16 (КН2): та же подробная карта, что у длинных, кадр 1080×1920, карточка под точкой."""
    geo = geo_from(spec) or geocode(spec.get('place'))
    if not geo:
        raise RuntimeError('место не нашлось: ' + str(spec.get('place') or '')[:60])
    secs = 8.0
    page_html = gfx.locator_map(spec, geo, {'accent_color': spec.get('accent_color') or '#E53935'}, secs,
                                style=MAP_STYLE if MAP_STYLE != 'old' else 'light', canvas=(1080, 1920))
    folder = os.path.join(epdir(ep, 'v_inserts'), '_f_map_' + clean(marker, 20))
    out = os.path.join(epdir(ep, 'v_inserts'), 'map916_' + clean(marker, 20) + '.mp4')
    n = asyncio.run_coroutine_threadsafe(shoot(page_html, secs, folder, size=(1080, 1920)), loop).result(timeout=600)
    encode_frames(folder, n, secs, out)
    return out


def do_vertical_inserts(ep, job, loop):
    """КН2 (шаг 5): вставки коротких до записи — файлы длинных, карточки 9:16 и карта 9:16 в папку сценария коротких."""
    if vertical is None:
        raise RuntimeError('на сервере монтажа нет модуля vertical')
    rows = []
    for r in (job or {}).get('long_inserts') or []:
        try:
            rows.append(dict(r, path=_vpath(ep, r.get('path')) if r.get('path') else ''))
        except ValueError:
            rows.append(dict(r, path='', status='error', note='путь вне папки монтажа'))
    prog(label='Короткие: вставки 9:16', pct=5)
    res = vertical.prepare_inserts((job or {}).get('script') or {}, rows, epdir(ep, 'v_inserts'), (job or {}).get('preset'),
                                   (lambda mk, spec: _map916(loop, ep, mk, spec)) if (job or {}).get('maps', True) else None)
    res['ready_n'] = len(res['ready'])
    res['urls'] = {mk: pub(r['path']) for mk, r in res['ready'].items()}
    return res


def do_rehearse_plan(ep, b):
    """Репетиция коротких (22.12, задача 72, Л1; worker/rehearse.py): слова длинной записи (asr.json её папки) и сценарий → сценарий коротких и
    куски записи, из которых получится вертикальная «запись». Ничего не меняет."""
    import rehearse
    a = _read_json(os.path.join(MEDIA, clean(ep), ASR_FILE))
    words = [[w.get('start'), w.get('end'), w.get('text')] for w in a.get('words') or [] if w.get('text') is not None]
    if not words:
        raise ValueError('слов записи нет на сервере (папка выпуска живёт 7 дней)')
    r = rehearse.fit(words, b.get('script') or {}, target_s=float(b.get('seconds') or 170), long_id=str(b.get('long_id') or ''))
    return {k: r[k] for k in ('script', 'pieces', 'raw_s', 'total_s', 'stories')}


def do_vertical_rehearse(rid, b):
    """Куски длинной записи прямо с Диска → вертикальный файл «как с iPhone» (4K, HEVC, повёрнут меткой) → КН3 увидит его в папке коротких."""
    import rehearse
    rid = clean(rid, 60)
    pieces = [[int(x[0]), int(x[1])] for x in (b.get('pieces') or [])]
    if not pieces or len(pieces) > 20 or any(y <= x or x < 0 for x, y in pieces) or sum(y - x for x, y in pieces) > 420000:
        raise ValueError('куски записи: от 1 до 20, вместе до 7 минут')
    if not b.get('folder_id'):
        raise ValueError('нет папки коротких')
    url = 'https://www.googleapis.com/drive/v3/files/%s?alt=media&supportsAllDrives=true' % clean(b.get('file_id'), 120)
    d = os.path.join(MEDIA, '_rehearse')
    os.makedirs(d, exist_ok=True)
    t0, tmp = time.time(), os.path.join(d, rid + '.part.mov')
    prog(label='Репетиция коротких: собираю вертикальную запись', pct=1)
    dur = rehearse.cut_vertical(url, pieces, tmp, headers='Authorization: Bearer %s\r\n' % gtoken(),
                                step=lambda i, n: prog(label=f'Репетиция коротких: кусок {i} из {n}', pct=round(98.0 * i / n, 1)))
    os.replace(tmp, os.path.join(d, rid + '.mov'))
    meta = {'id': rid, 'name': 'РЕПЕТИЦИЯ ' + rid + '.mov', 'folder_id': str(b['folder_id']),
            'created': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')}
    with open(os.path.join(d, rid + '.json'), 'w', encoding='utf-8') as f:
        json.dump(meta, f, ensure_ascii=False)
    return dict(meta, duration=dur, bytes=os.path.getsize(os.path.join(d, rid + '.mov')), seconds=round(time.time() - t0, 1))


def do_vertical_mockups(ep, host_png=''):
    if vertical is None:
        raise RuntimeError('на сервере монтажа нет модуля vertical')
    d = epdir(ep, 'mockups')
    res = vertical.mockups(d, _vpath(ep, host_png) if host_png else None)
    return {k: pub(v) for k, v in res.items()}


# ---------- «Автоматизация» (02.01.2027, задача 102; avto/montage.py — как собирается ролик, studio/app/avto.py — кто это зовёт) ----------
def _avto_words(ep, src):
    """Слова записи — свой распознаватель (GigaAM, бесплатно); второй раз ту же запись не слушаем: avto_words.json."""
    d, keep = epdir(ep), os.path.join(epdir(ep), 'avto_words.json')
    was, size = _read_json(keep), os.path.getsize(src)
    if was.get('size') == size and was.get('words'):
        return was['words']
    mp3 = os.path.join(d, 'audio.mp3')
    sh(['ffmpeg', '-y', '-v', 'error', '-i', src] + vertical.audio_map(src) + ['-vn', '-ac', '1', '-ar', '16000', '-b:a', '64k', mp3], timeout=1800)
    got = {}
    for _ in range(45):       # распознаватель один на сервер: занят другой записью или памяти мало — ждём до 15 минут
        got = la_start(d, mp3)
        if got.get('status') not in ('busy', 'low_memory'):
            break
        time.sleep(20)
    st = la_wait(d, 900) if got.get('status') in ('started', 'running', 'done') else got
    if st.get('status') != 'done':
        raise RuntimeError('речь не распозналась: %s' % str(st.get('error') or st.get('note') or st.get('status'))[:200])
    try:
        sil, _ = silence_map(mp3)
    except Exception:  # noqa — без карты тишины: метки как есть
        sil = None
    words = asr_local.alone(st.get('words') or [], sil)
    with open(keep + '.tmp', 'w', encoding='utf-8') as f:
        json.dump({'size': size, 'words': words}, f, ensure_ascii=False)
    os.replace(keep + '.tmp', keep)
    return words


def do_avto_take(ep, b):
    """Файлы из папки «Автоматизации» → съёмки: скачать, понять, где один телефон, где два, где клип без голоса, и что сказано.
    ids — номера выпусков наготове (в папке может лежать несколько съёмок); near — съёмки, которые ещё не вышли: второй ракурс иногда приходит позже."""
    if avto is None:
        raise RuntimeError('на сервере монтажа нет модуля avto')
    src, fl, got = epdir(ep, 'src'), [f for f in b.get('files') or [] if f.get('id')], []
    for i, f in enumerate(fl):
        ext = os.path.splitext(str(f.get('name') or ''))[1].lower()
        p = os.path.join(src, clean(f['id'], 120) + (ext if re.fullmatch(r'\.\w{2,4}', ext) else '.mov'))
        if not os.path.isfile(p):
            prog(label='Скачиваю с Диска: %d из %d' % (i + 1, len(fl)), expect=['dl'], rule='min', bars=[])
            drive_download('https://www.googleapis.com/drive/v3/files/%s?alt=media&supportsAllDrives=true' % clean(f['id'], 120), gtoken(), p, jid=cur_job())
        q = probe(p)
        if not q['video']:
            raise RuntimeError('«%s» — не видео' % str(f.get('name') or f['id'])[:80])
        got.append({'id': str(f['id']), 'name': str(f.get('name') or ''), 'path': p})
    prog(label='Слушаю: один телефон или два', pct=70, bars=[], expect=None, rule=None)
    takes, clips = avto.group(got, log=lambda x: print(x, flush=True))
    join = []
    for n in b.get('near') or []:
        try:
            first = _vpath(n['ep'], n.get('path'))
            t = next((t for t in takes if len(t) == 1 and os.path.isfile(first)), None)
            s = avto.sync(first, t[0]['path']) if t else {}
            if s.get('ok'):
                to = os.path.join(epdir(n['ep'], 'src'), os.path.basename(t[0]['path']))
                os.replace(t[0]['path'], to)
                join.append({'ep': n['ep'], 'file': dict(t[0], path=to, sync=s)})
                takes.remove(t)
        except Exception as e:  # noqa — не сверилось: это новая съёмка
            print('второй ракурс к %s не сверился: %s' % (n.get('ep'), str(e)[:200]), flush=True)
    out, ids = [], [ep] + [clean(x) for x in b.get('ids') or []]
    for i, t in enumerate(takes):
        if i >= len(ids):
            break
        e = ids[i]
        for f in t:
            to = os.path.join(epdir(e, 'src'), os.path.basename(f['path']))
            if to != f['path']:
                os.replace(f['path'], to)
                f['path'] = to
        prog(label='Слушаю запись %d из %d: что сказано' % (i + 1, len(takes)), pct=round(75 + 20.0 * i / len(takes)))
        try:
            ws, err = _avto_words(e, t[0]['path']), ''
        except Exception as x:  # noqa — одна съёмка без слов не мешает остальным
            ws, err = [], str(x)[-300:]
        out.append({'ep': e, 'files': t, 'words': len(ws), 'text': ' '.join(str(w.get('text') or '') for w in ws)[:20000], 'error': err})
    keep = epdir(AVTO_CLIPS) if clips else ''
    for c in clips:
        to = os.path.join(keep, clean(c['id'], 120) + os.path.splitext(c['path'])[1])
        os.replace(c['path'], to)
        c['path'] = to
    return {'takes': out, 'clips': clips, 'join': join}


def do_avto_build(ep, b, loop):
    """Одна съёмка → готовый ролик: out/final.mp4, cover.jpg, subs.srt, final_tg.mp4."""
    if avto is None:
        raise RuntimeError('на сервере монтажа нет модуля avto')
    job = json.loads(json.dumps(b.get('job') or {}))
    job['files'] = [dict(f, path=_vpath(ep, f.get('path'))) for f in job.get('files') or []]
    job['clips'] = [dict(c, path=q) for c in job.get('clips') or [] for q in [_vpath(ep, c.get('path'))] if os.path.isfile(q)]
    if not job['files'] or not os.path.isfile(job['files'][0]['path']):
        raise RuntimeError('записи уже нет на сервере — положи её в папку ещё раз')
    was = _read_json(os.path.join(epdir(ep), 'avto_words.json'))
    if was.get('size') == os.path.getsize(job['files'][0]['path']):
        job['words'] = was.get('words')

    def run(fn):
        async def go():
            async with SHOT:
                return await fn(await browser())
        return asyncio.run_coroutine_threadsafe(go(), loop).result(timeout=900)
    out = os.path.join(epdir(ep, 'out'), 'final.mp4')
    res = avto.build(job, epdir(ep, 'avto'), out, run, lambda p: _avto_words(ep, p), lambda p: sdr_chain(probe(p)), lambda pct, label: prog(label=label, pct=round(float(pct), 1)))
    try:
        vertical.tg_version(out, os.path.join(epdir(ep, 'out'), 'final_tg.mp4'))
    except Exception as e:  # noqa — Telegram получит обычный файл, если влезет
        res['notes'].append('версия для Telegram не вышла: ' + str(e)[:120])
    shutil.rmtree(os.path.join(epdir(ep, 'avto'), 'ins'), ignore_errors=True)
    res.update(url=pub(out), cover_url=pub(os.path.join(epdir(ep, 'out'), 'cover.jpg')), at=int(time.time()))
    return res


def do_avto_tidy(ep):
    """Вышло или не понадобится: записи и рабочие файлы — вон, готовый ролик остаётся."""
    was = sum(size_of(os.path.join(epdir(ep), d)) for d in ('src', 'avto') if os.path.isdir(os.path.join(epdir(ep), d)))
    for d in ('src', 'avto'):
        shutil.rmtree(os.path.join(epdir(ep), d), ignore_errors=True)
    return {'ok': True, 'freed_mb': round(was / 1048576)}


@app.post('/avto/take')
async def avto_take(req: Request):
    b = await req.json()
    return submit(do_avto_take, b.get('episode_id'), b, ep=b.get('episode_id'), kind='atake')


@app.post('/avto/build')
async def avto_build(req: Request):
    b = await req.json()
    return submit(do_avto_build, b.get('episode_id'), b, asyncio.get_running_loop(), ep=b.get('episode_id'), kind='abuild')


@app.post('/avto/tidy')
async def avto_tidy(req: Request):
    b = await req.json()
    return await bg(do_avto_tidy, b.get('episode_id'))


@app.post('/avto/still')
async def avto_still(req: Request):
    """Кадр вставки — посмотреть, что она рисуется на этом сервере: {scene, d, s, at, wide} → {jpg, warn}. Ничего не хранит."""
    if avto is None:
        return JSONResponse({'error': 'нет модуля avto'}, status_code=501)
    b = await req.json()
    got, wide = [], bool(b.get('wide'))
    try:
        sp = {'scene': str(b.get('scene') or ''), 'd': avto.screens(b.get('d') or {}, wide), 'b': b.get('b') or [], 's': float(b.get('s') or 3.5), 'w': 1920 if wide else 1080, 'h': 1080 if wide else 1920}
        async with SHOT:
            r = await avto.shoot.frames(await browser(), sp, got.append, still=float(b['at']) if b.get('at') is not None else sp['s'] * .97)
    except Exception as e:  # noqa
        return JSONResponse({'error': str(e)[-300:]}, status_code=400)
    return {'ok': True, 'warn': r['warn'], 'jpg': base64.b64encode(got[0]).decode()}


@app.post('/vertical/fetch')
async def vertical_fetch(req: Request):
    b = await req.json()
    return submit(do_vertical_fetch, b.get('episode_id'), b.get('file_id'), ep=b.get('episode_id'), kind='vfetch')


@app.post('/vertical/rehearse_plan')
async def vertical_rehearse_plan(req: Request):
    """Репетиция коротких, шаг 1: {episode_id — длинная запись, script — её сценарий} → {script — сценарий коротких, pieces — куски записи, мс}."""
    b = await req.json()
    try:
        return await bg(do_rehearse_plan, b.get('episode_id'), b)
    except Exception as e:  # noqa — причина словами
        return JSONResponse({'error': str(e)[-300:]}, status_code=400)


@app.post('/vertical/rehearse')
async def vertical_rehearse(req: Request):
    """Репетиция коротких, шаг 2 (задача): {id — номер сценария репетиции, file_id — длинная запись на Диске, pieces, folder_id — папка коротких}."""
    b = await req.json()
    return submit(do_vertical_rehearse, b.get('id'), b, ep='_rehearse', kind='vrehearse')


@app.post('/vertical/render')
async def vertical_render(req: Request):
    b = await req.json()
    return submit(do_vertical_render, b.get('episode_id'), b.get('plan') or {}, ep=b.get('episode_id'), kind='vrender')


@app.post('/vertical/auto')
async def vertical_auto(req: Request):
    b = await req.json()
    return submit(do_vertical_auto, b.get('episode_id'), b, ep=b.get('episode_id'), kind='vauto')


@app.post('/vertical/inserts')
async def vertical_inserts(req: Request):
    """КН2: вставки коротких до записи (episode_id — сценарий коротких). Итог — ready для script.v.ready, что не встало и почему."""
    b = await req.json()
    return submit(do_vertical_inserts, b.get('episode_id'), b, asyncio.get_running_loop(), ep=b.get('episode_id'), kind='vinserts')


@app.post('/vertical/check')
async def vertical_check(req: Request):
    """Монтажный план против правил кадра — сразу, без сборки (ошибки и предупреждения словами)."""
    if vertical is None:
        return JSONResponse({'error': 'нет модуля vertical'}, status_code=501)
    b = await req.json()
    return vertical.check_plan(b.get('plan') or {}, b.get('preset'))


@app.post('/vertical/mockups')
async def vertical_mockups(req: Request):
    """Макеты шести шаблонов (шаг 2): кадры PNG и лист «все рядом». host_png — кадр ведущего в папке выпуска (эталонная запись)."""
    b = await req.json()
    ep = b.get('episode_id') or ('vmock-' + datetime.datetime.now().strftime('%Y%m%d-%H%M'))
    return submit(do_vertical_mockups, ep, b.get('host_png') or '', ep=ep, kind='vmockups')


@app.post('/vertical/card')
async def vertical_card(req: Request):
    """Карточка сразу 9:16 (quote / number / post / text) в папку выпуска — для КН2 и монтажного стола."""
    if vertical is None:
        return JSONResponse({'error': 'нет модуля vertical'}, status_code=501)
    b = await req.json()
    ep = b.get('episode_id')
    name = clean(b.get('name') or ('card_' + uuid.uuid4().hex[:6]), 60) + '.png'
    out = os.path.join(epdir(ep, 'v_inserts'), name)
    await bg(vertical.card_png, out, vertical.load_preset(b.get('preset')), str(b.get('kind') or 'text'), b.get('data') or {})
    return {'path': out, 'url': pub(out)}


@app.post('/vertical/looks')
async def vertical_looks(req: Request):
    """(19.12) Вид коротких на фото выпуска для Студии («🎨 Вид»): обе заставки и три стиля плашки — лист PNG в MEDIA/vlooks/v_inserts.
    Выпуски не трогает. photo — фото или видео вставки (только внутри MEDIA)."""
    if vertical is None:
        return JSONResponse({'error': 'нет модуля vertical'}, status_code=501)
    b = await req.json()
    try:
        photo = _vpath('vlooks', b.get('photo')) if b.get('photo') else ''
    except ValueError as e:
        return JSONResponse({'error': str(e)}, status_code=400)
    if photo and not os.path.isfile(photo):
        photo = ''
    try:
        r = await bg(vertical.looks, epdir('vlooks', 'v_inserts'), b.get('preset'), photo or None, [str(x) for x in (b.get('lines') or [])][:2],
                     str(b.get('date') or ''), str(b.get('title') or '')[:80])
    except Exception as e:  # noqa — превью не собралось: причина словами
        return JSONResponse({'error': 'превью вида не собралось: ' + str(e)[-200:]}, status_code=500)
    return {'sheet': r['sheet'], 'url': pub(r['sheet']), 'photo': r['has_photo'], 'files': {k: v for k, v in r.items() if isinstance(v, str)}}


@app.post('/vertical/tg_version')
async def vertical_tg_version(req: Request):
    """Версия ролика коротких для Telegram (бот отправляет до 50 МБ): out/final_tg.mp4 ≤ 48 МБ (КН4, шаг 8)."""
    if vertical is None:
        return JSONResponse({'error': 'нет модуля vertical'}, status_code=501)
    b = await req.json()
    ep = b.get('episode_id')
    src = os.path.join(epdir(ep, 'out'), 'final.mp4')
    if not os.path.isfile(src):
        return JSONResponse({'error': 'нет out/final.mp4'}, status_code=404)
    try:
        r = await bg(vertical.tg_version, src, os.path.join(epdir(ep, 'out'), 'final_tg.mp4'), float(b.get('max_mb') or 48))
    except Exception as e:  # noqa — Telegram просто пропустит, остальное опубликуется
        return {'ok': False, 'error': str(e)[-300:]}
    return dict(r, ok=True, url=pub(r['path']))


@app.get('/vertical/preset')
async def vertical_preset():
    return vertical.default_preset() if vertical is not None else JSONResponse({'error': 'нет модуля vertical'}, status_code=501)


# что умеет этот сервер монтажа — по /health видно, обновился ли он после правок (К5 может ждать нужную возможность)
FEATURES = ('chunked', 'tg_card', 'card_hold', 'cover', 'cover_templates', 'cover_v2', 'cover_mix', 'cover_story', 'corner_cards', 'tidy_shots', 'pip_docs', 'pip_look', 'who_card', 'short_inserts', 'sub_fix', 'skip_story', 'media_photos', 'exit_fx', 'locator_map', 'post_card', 'file_check', 'chunk_cache', 'chunk_cuts', 'pdf',
            'light_stream', 'insert_frames', 'gaps', 'reuse_fetched', 'map3') + (('stinger',) if stinger is not None else ('stinger_missing',)) + \
           (('hop',) if (hop is not None and hop.ready()) else ('hop_missing',)) + (('smart_sound',) if mix is not None and np is not None else ()) + \
           (('progress',) if PROGRESS_ON else ()) + ('storage', 'trim_chunks', 'trim_fb', 'keyframes', 'voice') + (('multicam',) if multicam is not None else ('multicam_missing',)) + ('word_zoom',) + \
           (('keyguard',) if (keyguard is not None and shutil.which('tesseract')) else ('keyguard_missing',)) + \
           ('tg_post_only', 'stinger_quiet', 'asr_reuse', 'wm_retry', 'review_reel', 'audio_master') + \
           (('local_asr',) if LOCAL_ASR_ON else ('local_asr_missing',)) + ('redo_note',) + \
           (('plan_py',) if mplan is not None else ('plan_py_missing',)) + (('steps',) if STEPS_ON else ('steps_off',)) + \
           (('ear',) if EAR_ON else ('ear_off',)) + \
           (('vertical', 'vertical_kn2', 'map916', 'v_intro_cover', 'v_tidy', 'v_look3', 'v_script_cuts', 'v_rehearse', 'v_sync', 'v_takes', 'v_route') if vertical is not None else ('vertical_missing',)) + \
           (('avto',) if avto is not None else ('avto_missing',)) + \
           (('live_video',) if mlive is not None else ('live_video_missing',))   # 18.12 задача 68: короткие новости 9:16   # 14.12 задача 47, 15.12 задачи 50, 52 — видно в studio_overview, что выложено


def features():
    """FEATURES + то, что меняется на ходу: local_asr_model — модель GigaAM уже скачана (15.12)."""
    try:
        extra = ('local_asr_model',) if (LOCAL_ASR_ON and os.path.isdir(asr_local.model_dir(STATE))) else ()
    except Exception:  # noqa
        extra = ()
    return list(FEATURES) + list(extra)


# ---------- «Ход выпуска» в Студии (05.12): что сервер делает с выпусками прямо сейчас ----------
BRIEF = {'fetch': ('light',), 'render': ('safe_mode', 'gaps_dropped', 'hop_dropped', 'file_check', 'chunks', 'duration_ms', 'inserts_used')}


@app.get('/progress')
async def progress(episode_id: str = ''):
    """Задачи выпусков (скачивание, монтаж) с этапом и процентами, лёгкие шаги (звук, кадры) и чем занят сервер.
    episode_id — номера выпусков через запятую (до 20). Только чтение, без тяжёлой работы — Студия спрашивает раз в 2 с."""
    eps = {clean(x) for x in str(episode_id or '').split(',')[:20] if x.strip()}
    now = time.time()
    out, busy, queued = [], None, 0
    for jid, j in list(JOBS.items()):
        st = j.get('status')
        if st == 'running' and busy is None:
            busy = {'jid': jid, 'ep': j.get('ep') or '', 'kind': j.get('kind') or '', 'started': j.get('started'), 'progress': j.get('progress')}
        elif st == 'queued':
            queued += 1
        if not j.get('ep') or j.get('ep') not in eps or now - float(j.get('created') or 0) > 2 * 86400:
            continue
        res = j.get('result') if isinstance(j.get('result'), dict) else {}
        brief = {k: res[k] for k in BRIEF.get(j.get('kind'), ()) if k in res}
        if j.get('kind') == 'fetch' and isinstance(res.get('probe'), dict):
            brief['media_s'] = round(float(res['probe'].get('duration') or 0), 1)
        out.append({'jid': jid, 'ep': j.get('ep'), 'kind': j.get('kind') or '', 'status': st, 'created': j.get('created'),
                    'started': j.get('started'), 'finished': j.get('finished'), 'error': (j.get('error') or '')[-500:] or None,
                    'progress': j.get('progress'), 'result': brief or None})
    out.sort(key=lambda x: float(x.get('created') or 0))
    # 06.12 NODA: подпапки выпусков на Диске, которые ещё не взяты в монтаж (К5 смотрит раз в 2 минуты)
    waiting = [dict(v, id=k, start_at=v['seen'] + v['start_in_s']) for k, v in list(MC_SEEN.items())
               if now - v['seen'] < 300 and not v.get('ready')]
    for k, v in list(MC_SEEN.items()):
        if now - v['seen'] > 1800:
            MC_SEEN.pop(k, None)
    return {'now': now, 'on': PROGRESS_ON, 'jobs': out[-40:], 'events': {e: EVENTS.get(e) or [] for e in eps},
            'steps': step_brief(eps), 'busy': busy, 'queued': queued, 'waiting': waiting}


def step_brief(eps=None):
    """Шаги выпусков (22.12): что сделано, сколько длилось, с какой попытки. Папок не создаёт. None — все выпуски, что лежат на сервере."""
    if not STEPS_ON:
        return {}
    if eps is None:
        eps = sorted(e for e in os.listdir(MEDIA) if os.path.isfile(os.path.join(MEDIA, e, steps.FILE)))[-200:]
    return {e: steps.brief(os.path.join(MEDIA, e)) for e in eps if os.path.isdir(os.path.join(MEDIA, e))}


@app.get('/steps')
async def steps_ep(episode_id: str = ''):
    """Отметки шагов: episode_id — через запятую; пусто — все выпуски на сервере (Студия копирует их в базу, k_steps)."""
    return {'on': STEPS_ON, 'steps': step_brief({clean(x) for x in str(episode_id or '').split(',')[:40] if x.strip()} or None)}


@app.get('/health')
async def health():
    return {'ok': True, 'jobs_running': sum(1 for j in JOBS.values() if j.get('status') == 'running'), 'google_key': os.path.exists(SA_FILE),
            'mem': mem_info(), 'features': features()}


resume_jobs()   # 22.12: в самом конце — все шаги уже описаны выше
