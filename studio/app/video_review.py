"""Разбор видео по смыслу (11.12, «Аналитик», шаг 5; задание — docs/АНАЛИТИК/05_РАЗБОР_ВИДЕО.md). Переключатель направления
«Разбор видео по смыслу» (fx_video_review).

Видео целиком не смотрим: расшифровка с секундами, вставки, главы и кривая уже есть (шаг 4). Не хватает картинки в моменты ухода.
1. На 2-й день после публикации K8-Р приносит кривую → ytdeep.detail даёт горячие места (резкие уходы, пересмотры, где бросают,
   куда перематывают). Для каждого места: 3 кадра до и 3 после (+ начало вставок и раз в 60 с ведущего в окне) из готового ролика
   на сервере монтажа (/keyframes, out/final.mp4 — время YouTube), расшифровка ±30 с, вставки в окне, глава и речь.
2. Один запрос Gemini Flash-Lite на выпуск (обычное разрешение кадров): «что тут случилось» — причина из списка, уверенность,
   что видно на кадрах. Ответ JSON по схеме. Результат — на «YouTube подробно» («Где уходили и что было на экране») и в месячный пакет.
3. Раз в месяц (перед автоотчётом 3-го числа) — лучшие и худшие выпуски по удержанию целиком в Gemini Flash по ссылке YouTube
   (низкое разрешение); ролик закрыт или ссылка не прошла — сравнение по расшифровкам, признакам и разбору мест. Раздел месячного отчёта.

Ключ Gemini — в Студии «Настройки → Ключи сервисов» (vault 'gemini'), наружу не отдаётся. Модели, цены, лимит денег в месяц —
studio_settings 'video_review:cfg'. Расходы — в studio_costs (model gemini-*; в баланс Claude не входят).
Выключен переключатель или нет ключа — ничего не отправляется. Ошибка Gemini → у выпуска «разбор не вышел», остальное работает."""
import base64
import datetime as dt
import json
import logging
import re
import threading
import time
import uuid
from zoneinfo import ZoneInfo

import httpx

from . import config, db, vault

log = logging.getLogger('studio.video_review')
TZ = ZoneInfo('Europe/Sofia')
CFG = {
    'model': 'gemini-3.1-flash-lite', 'deep_model': 'gemini-3.5-flash',
    'prices': {'gemini-3.1-flash-lite': [0.25, 1.50], 'gemini-3.5-flash': [1.50, 9.00], 'gemini': [1.50, 9.00]},   # $ за 1 млн токенов: вход, выход
    'max_usd_month': 3.0,          # потолок на разбор видео в месяц (все направления)
    'width': 448,                  # кадр для Gemini и для страницы, px по длинной стороне
    'media_resolution': 'MEDIA_RESOLUTION_MEDIUM', 'deep_resolution': 'MEDIA_RESOLUTION_LOW', 'thinking': 'low',
    'image_tokens': 560,           # оценка токенов на кадр (для лимита до запроса)
    'video_tokens_s': 100,         # оценка токенов на секунду ролика при низком разрешении
    'max_spots': 8, 'tries': 3, 'retry_h': 3, 'every_s': 1800, 'per_pass': 2, 'deep_n': 4, 'keep_frames_days': 120,
    'api': 'https://generativelanguage.googleapis.com/v1beta',
}
CAUSES = {'topic_change': 'смена темы', 'monologue': 'длинный монолог без вставок', 'repeat': 'повтор', 'tech': 'технический сбой',
          'boring_insert': 'скучная вставка', 'strong_moment': 'сильный момент', 'other': 'другое'}
KIND_RU = {'drop': 'резкий уход', 'rise': 'пересматривают', 'stopped': 'тут бросают', 'started': 'сюда перематывают'}
SCHEMA = """
CREATE TABLE IF NOT EXISTS studio_video_review (
  id BIGSERIAL PRIMARY KEY, workspace_id TEXT NOT NULL DEFAULT 'main', direction_id TEXT NOT NULL DEFAULT '', kind TEXT NOT NULL DEFAULT 'spots',
  episode_id TEXT NOT NULL DEFAULT '', month TEXT NOT NULL DEFAULT '', video_id TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'running',
  model TEXT NOT NULL DEFAULT '', result JSONB NOT NULL DEFAULT '{}'::jsonb, error TEXT NOT NULL DEFAULT '', usd NUMERIC(10,5) NOT NULL DEFAULT 0,
  tries INT NOT NULL DEFAULT 0, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE UNIQUE INDEX IF NOT EXISTS studio_video_review_key ON studio_video_review (workspace_id, kind, episode_id, month);
CREATE TABLE IF NOT EXISTS studio_review_frames (
  workspace_id TEXT NOT NULL DEFAULT 'main', episode_id TEXT NOT NULL, t_ms INT NOT NULL, jpeg BYTEA NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY (workspace_id, episode_id, t_ms));
"""
_READY = False
_LOCK = threading.Lock()
_running: set = set()


class ReviewError(RuntimeError):
    pass


def ensure() -> None:
    global _READY
    if not _READY:
        if not (db.table_exists('studio_video_review') and db.table_exists('studio_review_frames')):
            db.x(SCHEMA)
        _READY = True


def cfg(ws: str = config.WORKSPACE) -> dict:
    c = db.get_setting('video_review:cfg', None, ws)
    out = {**CFG, **(c if isinstance(c, dict) else {})}
    out['prices'] = {**CFG['prices'], **(out.get('prices') if isinstance(out.get('prices'), dict) else {})}
    return out


def flag_on(did: str, ws: str = config.WORKSPACE) -> bool:
    try:
        r = db.q1('SELECT fx_video_review FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, did or 'news')) or {}
    except Exception:   # noqa — старая база без колонки
        return False
    return str(r.get('fx_video_review') or 'FALSE').upper() == 'TRUE'


def has_key(ws: str = config.WORKSPACE) -> bool:
    try:
        return bool(vault.get('gemini', ws))
    except Exception:   # noqa
        return False


def mmss(sec) -> str:
    s = int(round(float(sec or 0)))
    return f'{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}' if s >= 3600 else f'{s // 60}:{s % 60:02d}'


# ---------- деньги ----------
def price(model: str, c: dict) -> tuple:
    m, pr = (model or '').lower(), c['prices']
    key = max((k for k in pr if m.startswith(k.lower())), key=len, default='gemini')
    a, b = pr.get(key) or pr['gemini']
    return float(a), float(b)


def cost(model: str, inp: int, outp: int, c: dict) -> float:
    a, b = price(model, c)
    return round((inp * a + outp * b) / 1e6, 5)


def month_start(now: dt.datetime | None = None) -> dt.datetime:
    n = (now or dt.datetime.now(dt.timezone.utc)).astimezone(TZ)
    return n.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def spent_month(ws: str = config.WORKSPACE, now: dt.datetime | None = None) -> float:
    r = db.q1("SELECT coalesce(sum(usd), 0) AS s FROM studio_costs WHERE workspace_id = %s AND node IN ('video_review', 'video_compare', 'comp_cover', 'comp_video') AND at >= %s",   # comp_* — конкуренты (шаг 8), лимит Gemini общий
              (ws, month_start(now)))
    return round(float(r['s'] if r else 0), 5)


def _book(ws, eid, node, model, inp, outp, usd) -> None:
    db.x('INSERT INTO studio_costs (execution_id, node, run_index, workspace_id, workflow_id, workflow_name, episode_id, model, input_tokens, output_tokens, usd, at) '
         'VALUES (%s, %s, 0, %s, %s, %s, %s, %s, %s, %s, %s, now())',
         ('gemini-' + uuid.uuid4().hex[:16], node, ws, 'studio', 'Студия · Разбор видео (Gemini)', eid or None, model, int(inp), int(outp), usd))


# ---------- Gemini ----------
def _post(url, key, body):
    return httpx.post(url, headers={'x-goog-api-key': key, 'content-type': 'application/json'}, json=body, timeout=600)


def gemini(model: str, system: str, parts: list, schema: dict, c: dict, resolution: str = '', ws: str = config.WORKSPACE) -> tuple:
    """Один запрос generateContent с ответом JSON по схеме → (ответ, токены входа, токены выхода). Не принял разрешение кадров
    или уровень размышлений — повтор без них."""
    key = vault.get('gemini', ws)
    if not key:
        raise ReviewError('нет ключа Gemini (Настройки → Ключи сервисов)')
    gen = {'responseMimeType': 'application/json', 'responseSchema': schema, 'temperature': 0.2, 'maxOutputTokens': 8192}
    extra = {}
    if resolution:
        extra['mediaResolution'] = resolution
    if c.get('thinking'):
        extra['thinkingConfig'] = {'thinkingLevel': c['thinking']}
    body = {'systemInstruction': {'parts': [{'text': system}]}, 'contents': [{'role': 'user', 'parts': parts}], 'generationConfig': {**gen, **extra}}
    url = f"{c['api'].rstrip('/')}/models/{model}:generateContent"
    try:
        r = _post(url, key, body)
        if r.status_code == 400 and extra and re.search(r'mediaResolution|media_resolution|thinking', r.text or '', re.I):
            body['generationConfig'] = gen
            r = _post(url, key, body)
    except httpx.HTTPError as e:
        raise ReviewError(f'Gemini не ответил: {e.__class__.__name__}')
    try:
        j = r.json()
    except ValueError:
        raise ReviewError(f'Gemini ответил {r.status_code} не JSON')
    if r.status_code != 200:
        msg = ((j.get('error') or {}).get('message') if isinstance(j, dict) else '') or str(r.status_code)
        raise ReviewError('Gemini: ' + str(msg)[:300])
    um = j.get('usageMetadata') or {}
    inp = int(um.get('promptTokenCount') or 0)
    outp = int(um.get('candidatesTokenCount') or 0) + int(um.get('thoughtsTokenCount') or 0)
    cand = (j.get('candidates') or [{}])[0]
    txt = ''.join(p.get('text') or '' for p in ((cand.get('content') or {}).get('parts') or []) if not p.get('thought'))
    return parse_json(txt, cand.get('finishReason')), inp, outp


def parse_json(txt: str, finish: str | None = None) -> dict:
    t = re.sub(r'^```(?:json)?\s*|\s*```$', '', str(txt or '').strip())
    try:
        x = json.loads(t)
    except ValueError:
        m = re.search(r'\{[\s\S]*\}', t)
        try:
            x = json.loads(m.group(0)) if m else None
        except ValueError:
            x = None
    if not isinstance(x, dict):
        raise ReviewError('Gemini вернул не JSON' + (' (кончились токены)' if finish == 'MAX_TOKENS' else '') + (f' ({finish})' if finish and finish not in ('STOP', 'MAX_TOKENS') else ''))
    return x


SPOT_SCHEMA = {'type': 'OBJECT', 'properties': {'spots': {'type': 'ARRAY', 'items': {'type': 'OBJECT', 'properties': {
    'id': {'type': 'STRING'}, 'cause': {'type': 'STRING', 'enum': list(CAUSES)}, 'confidence': {'type': 'NUMBER'},
    'seen': {'type': 'STRING'}, 'why': {'type': 'STRING'}}, 'required': ['id', 'cause', 'confidence', 'seen', 'why']}}}, 'required': ['spots']}

SPOT_SYSTEM = """Ты разбираешь выпуск русскоязычного новостного YouTube-канала (ведущий в кадре читает новости, между ним — вставки: фото, видео, скрины, карты, карточки с цифрами).
YouTube показал места, где зрители резко уходят, пересматривают, бросают или куда перематывают. Для каждого места даны кадры до и после, расшифровка речи вокруг, список вставок и глава.
Для каждого места ответь: что произошло?
- cause — одно из: topic_change (смена темы/сюжета), monologue (длинный монолог ведущего без вставок), repeat (повтор уже сказанного), tech (технический сбой: чёрный кадр, зависание, рассинхрон, обрыв), boring_insert (скучная или непонятная вставка), strong_moment (сильный момент — для мест, где пересматривают или куда перематывают), other (другое);
- confidence — от 0 до 1, насколько уверен;
- seen — коротко, что видно на кадрах (по-русски, до 200 знаков);
- why — одной-двумя фразами, почему, по-твоему, зрители так себя повели (по-русски, до 300 знаков).
Опирайся только на кадры и текст. Не уверен — так и пиши и ставь низкую уверенность. Отвечай JSON по схеме."""


# ---------- что берём из выпуска ----------
def _episode(eid: str) -> dict:
    r = db.q1('SELECT id, direction_id, status, edl, meta, youtube_id FROM k_episodes WHERE id = %s', (eid,)) if db.table_exists('k_episodes') else None
    return r or {}


def window_times(h: dict, inserts: list, step: float) -> list:
    """Кадры места: 3 до и 3 после середины отрезка между точками кривой + начало вставок и раз в 60 с ведущего в окне ±15 с."""
    a, s = float(h.get('from_sec') or 0), float(h.get('sec') or 0)
    span = max(6.0, s - a, step or 0)
    m = (a + s) / 2.0
    ts = [('до', m - span * k) for k in (0.75, 0.45, 0.15)] + [('после', m + span * k) for k in (0.15, 0.45, 0.75)]
    lo, hi = m - span - 15, m + span + 15
    ins = [x for x in inserts if lo <= x[0] <= hi][:3]
    ts += [('вставка', x[0] + 0.4) for x in ins]
    host_from = lo
    for x in sorted(inserts):   # ведущий без вставок дольше 60 с в окне — кадр раз в 60 с
        if x[0] > host_from + 60:
            t = host_from + 60
            while t < min(x[0], hi):
                ts.append(('ведущий', t))
                t += 60
        host_from = max(host_from, x[1])
    out, seen = [], set()
    for lab, t in ts:
        ms = int(round(max(0.0, t) * 10)) * 100
        if ms not in seen:
            seen.add(ms)
            out.append({'t_ms': ms, 'marker': lab})
    return sorted(out, key=lambda x: x['t_ms'])


def text_window(words: list, sec: float, half: float = 30.0, limit: int = 900) -> str:
    w = [t for s, e, t in words if sec - half <= s <= sec + half]
    return ' '.join(w)[:limit]


def build_spots(eid: str, detail: dict, c: dict) -> list:
    """Горячие места выпуска (уходы — первыми, потом остальное по силе) с окнами кадров и контекстом."""
    from . import retplus
    e = _episode(eid)
    edl = e.get('edl') if isinstance(e.get('edl'), dict) else {}
    tl = retplus.Timeline(edl)
    inserts = retplus._inserts(edl, tl)
    words = retplus._words(edl)
    hs = detail.get('hotspots') or {}
    order = [(k, h) for k in ('drops', 'rises', 'stopped', 'started') for h in hs.get(k) or []]
    picked, taken = [], []
    for k, h in order:
        if h.get('sec') is None or any(abs(float(h['sec']) - t) < 10 for t in taken):
            continue
        taken.append(float(h['sec']))
        picked.append(h)
        if len(picked) >= int(c['max_spots']):
            break
    step = float(detail.get('step_s') or 0)
    out = []
    for i, h in enumerate(sorted(picked, key=lambda x: x['sec']), 1):
        m = (float(h.get('from_sec') or 0) + float(h['sec'])) / 2.0
        win = [x for x in inserts if m - 30 <= x[0] <= m + 30]
        out.append({'id': f'S{i}', 'kind': h.get('kind'), 'sec': h.get('sec'), 'from_sec': h.get('from_sec'), 't': h.get('t'), 'from_t': h.get('from_t'),
                    'value': h.get('value'), 'excess': h.get('excess'), 'r': h.get('r'), 'chapter': h.get('chapter'), 'insert': h.get('insert'),
                    'phrase': h.get('phrase'), 'speech': h.get('speech') or {},
                    'text': text_window(words, m), 'inserts': [{'t': mmss(x[0]), 'len_s': round(x[1] - x[0], 1), 'kind': x[2], 'label': x[3]} for x in win],
                    'frames': window_times(h, inserts, step)})
    return out


def _pct(v) -> str:
    return '—' if v is None else (f'{float(v) * 100:.1f}'.replace('.', ',') + '%')


def spot_prompt(sp: dict) -> str:
    kind = KIND_RU.get(sp.get('kind'), sp.get('kind') or '')
    val = sp.get('value')
    line = f"Место {sp['id']}: {sp.get('from_t')}–{sp.get('t')}, {kind}"
    if val is not None:
        line += f" ({'−' if sp.get('kind') == 'drop' else ''}{_pct(val)} зрителей)" if sp.get('kind') in ('drop', 'rise') else f' (доля {_pct(val)})'
    if sp.get('chapter'):
        line += f". Глава: «{sp['chapter']}»"
    s = sp.get('speech') or {}
    said = ', '.join(x for x in (f"паразитов {s['fillers']}" if s.get('fillers') else '', f"запинок {s['stumbles']}" if s.get('stumbles') else '',
                                 f"пауза {s['pause_s']} с" if s.get('pause_s') else '') if x)
    if said:
        line += f'. Речь: {said}'
    ins = '; '.join(f"{x['t']} {x['kind']} {x['len_s']} с" + (f" «{x['label']}»" if x['label'] else '') for x in sp.get('inserts') or [])
    return (line + '.\nВставки рядом: ' + (ins or 'нет — только ведущий') + '.\nРасшифровка ±30 с: «' + (sp.get('text') or '—') + '»')


# ---------- кадры ----------
def fetch_frames(eid: str, items: list, width: int) -> dict:
    r = httpx.post(config.WORKER_URL + '/keyframes', json={'episode_id': eid, 'items': items, 'width': width, 'save': True},
                   headers={'X-Worker-Key': config.WORKER_KEY}, timeout=600)
    if r.status_code == 404:
        raise ReviewError('сервер монтажа ещё не умеет /keyframes (не обновился)')
    if r.status_code != 200:
        raise ReviewError(f'сервер монтажа ответил {r.status_code}')
    return r.json()


def save_frames(ws: str, eid: str, frames: list) -> None:
    for f in frames:
        db.x('INSERT INTO studio_review_frames (workspace_id, episode_id, t_ms, jpeg) VALUES (%s, %s, %s, %s) '
             'ON CONFLICT (workspace_id, episode_id, t_ms) DO UPDATE SET jpeg = EXCLUDED.jpeg, created_at = now()',
             (ws, eid, int(f['t_ms']), base64.b64decode(f['b64'])))


def frame(eid: str, t_ms: int, ws: str = config.WORKSPACE) -> bytes | None:
    ensure()
    r = db.q1('SELECT jpeg FROM studio_review_frames WHERE workspace_id = %s AND episode_id = %s AND t_ms = %s', (ws, eid, int(t_ms)))
    return bytes(r['jpeg']) if r else None


# ---------- разбор выпуска ----------
def _row(ws, kind, eid='', month='') -> dict | None:
    return db.q1('SELECT * FROM studio_video_review WHERE workspace_id = %s AND kind = %s AND episode_id = %s AND month = %s', (ws, kind, eid, month))


def _upsert(ws, kind, did, eid, month, **f) -> None:
    cols = list(f)
    db.x(f"""INSERT INTO studio_video_review (workspace_id, kind, direction_id, episode_id, month, {', '.join(cols)})
        VALUES (%s, %s, %s, %s, %s, {', '.join(['%s'] * len(cols))})
        ON CONFLICT (workspace_id, kind, episode_id, month) DO UPDATE SET {', '.join(f'{k} = EXCLUDED.{k}' for k in cols)}, updated_at = now()""",
         (ws, kind, did, eid, month, *[json.dumps(v, ensure_ascii=False, default=str) if isinstance(v, (dict, list)) else v for v in f.values()]))


def merge(spots: list, answer: dict) -> list:
    """Ответ Gemini → к каждому месту: причина (код и по-русски), уверенность, что видно, почему. Чужие id и мусор — мимо."""
    got = {str(a.get('id') or '').strip().upper(): a for a in (answer.get('spots') or []) if isinstance(a, dict)}
    out = []
    for sp in spots:
        a = got.get(sp['id']) or {}
        cause = a.get('cause') if a.get('cause') in CAUSES else ('other' if a else None)
        try:
            conf = max(0.0, min(1.0, float(a.get('confidence'))))
        except (TypeError, ValueError):
            conf = None
        o = {k: v for k, v in sp.items() if k != 'frames'}
        o['frames'] = [{'t_ms': f['t_ms'], 'marker': f['marker']} for f in sp.get('frames') or []]
        o.update(cause=cause, cause_ru=CAUSES.get(cause) if cause else None, confidence=conf,
                 seen=str(a.get('seen') or '')[:300], why=str(a.get('why') or '')[:400])
        out.append(o)
    return out


def review(eid: str, ws: str = config.WORKSPACE, force: bool = False, actor: str = 'auto') -> dict:
    """Весь путь по выпуску: горячие места → кадры → Gemini → строка studio_video_review (kind spots)."""
    from . import ytdeep
    ensure()
    e = _episode(eid)
    if not e:
        raise LookupError('Нет такого выпуска')
    did = e.get('direction_id') or 'news'
    with _LOCK:
        if eid in _running:
            raise ValueError('Разбор уже идёт')
        _running.add(eid)
    try:
        c = cfg(ws)
        old = _row(ws, 'spots', eid)
        tries = int((old or {}).get('tries') or 0) + 1
        if not flag_on(did, ws) and not force:
            raise ReviewError('переключатель «Разбор видео по смыслу» выключен')
        detail = ytdeep.detail(eid, ws, main_video=e.get('youtube_id') or '') or {}
        spots = build_spots(eid, detail, c) if detail else []
        if not spots:
            _upsert(ws, 'spots', did, eid, '', status='skipped', error='нет горячих мест (кривая ещё не пришла или ровная)', tries=tries, result={})
            return public(eid, ws)
        if not has_key(ws):
            _upsert(ws, 'spots', did, eid, '', status='nokey', error='нет ключа Gemini (Настройки → Ключи сервисов)', tries=tries - 1, result={'spots': merge(spots, {})})
            return public(eid, ws)
        _upsert(ws, 'spots', did, eid, '', status='running', error='', tries=tries, model=c['model'])
        items = [f for sp in spots for f in sp['frames']]
        fr = fetch_frames(eid, items, int(c['width']))
        if fr.get('missing') == 'final':
            _upsert(ws, 'spots', did, eid, '', status='skipped', error=fr.get('error') or 'готового ролика на сервере уже нет', result={'spots': merge(spots, {})})
            return public(eid, ws)
        got = {int(f['t_ms']): f for f in fr.get('frames') or []}
        save_frames(ws, eid, list(got.values()))
        parts, n_img = [], 0
        for sp in spots:
            parts.append({'text': spot_prompt(sp)})
            for f in sp['frames']:
                g = got.get(int(f['t_ms']))
                if g:
                    parts.append({'text': f"[{sp['id']} · {f['marker']} · {mmss(f['t_ms'] / 1000)}]"})
                    parts.append({'inline_data': {'mime_type': 'image/jpeg', 'data': g['b64']}})
                    n_img += 1
        est = cost(c['model'], n_img * int(c['image_tokens']) + sum(len(p.get('text') or '') for p in parts) // 3 + 600, 1500, c)
        spent = spent_month(ws)
        if spent + est > float(c['max_usd_month']):
            _upsert(ws, 'spots', did, eid, '', status='limit', error=f'лимит ${c["max_usd_month"]} в месяц: потрачено ${spent:.2f}', tries=tries - 1,
                    result={'spots': merge(spots, {})})
            return public(eid, ws)
        try:
            ans, inp, outp = gemini(c['model'], SPOT_SYSTEM, parts, SPOT_SCHEMA, c, c.get('media_resolution') or '', ws)
        except ReviewError as err:
            _upsert(ws, 'spots', did, eid, '', status='error', error=str(err)[:400], result={'spots': merge(spots, {})})
            raise
        usd = cost(c['model'], inp, outp, c)
        _book(ws, eid, 'video_review', c['model'], inp, outp, usd)
        res = {'spots': merge(spots, ans), 'frames_n': n_img, 'tokens': {'in': inp, 'out': outp}, 'by': actor,
               'video_s': (detail or {}).get('duration'), 'curve_day': (detail or {}).get('day')}
        _upsert(ws, 'spots', did, eid, '', status='ready', error='', result=res, usd=usd, model=c['model'])
        db.audit(actor, 'video_review', {'episode': eid, 'spots': len(spots), 'usd': usd}, ws)
        return public(eid, ws)
    except ReviewError as err:
        cur = _row(ws, 'spots', eid)
        if not cur or cur['status'] == 'running':
            _upsert(ws, 'spots', e.get('direction_id') or 'news', eid, '', status='error', error=str(err)[:400])
        raise
    finally:
        with _LOCK:
            _running.discard(eid)


def public(eid: str, ws: str = config.WORKSPACE) -> dict:
    """Для страницы и пакета: статус, причина, места с причинами и кадрами (только моменты; сами картинки — /api/.../frame)."""
    ensure()
    r = _row(ws, 'spots', eid)
    if not r:
        return {'status': 'none'}
    res = r.get('result') or {}
    return {'status': r['status'], 'error': r.get('error') or '', 'model': r.get('model') or '', 'usd': float(r.get('usd') or 0),
            'at': r['updated_at'].isoformat() if r.get('updated_at') else None, 'spots': res.get('spots') or [], 'frames_n': res.get('frames_n')}


def brief(eid: str, ws: str = config.WORKSPACE) -> dict:
    """Месячный пакет: по выпуску — места с причиной (без кадров и текста) и самая частая причина у уходов."""
    p = public(eid, ws)
    if p.get('status') != 'ready':
        return {'status': p.get('status')}
    sp = [{k: s.get(k) for k in ('kind', 't', 'from_t', 'value', 'chapter', 'cause', 'cause_ru', 'confidence', 'seen', 'why')} for s in p['spots']]
    cnt = {}
    for s in sp:
        if s['kind'] in ('drop', 'stopped') and s.get('cause'):
            cnt[s['cause']] = cnt.get(s['cause'], 0) + 1
    top = max(cnt, key=cnt.get) if cnt else None
    return {'status': 'ready', 'spots': sp, 'drop_causes': cnt, 'top_cause': CAUSES.get(top) if top else None}


# ---------- что разбирать ----------
def due(ws: str = config.WORKSPACE, now: dt.datetime | None = None) -> list:
    """Выпуски с кривой удержания, у направления включён разбор, ещё не разобраны (или упали меньше N раз и давно)."""
    ensure()
    if not (db.table_exists('studio_stats_yt') and db.table_exists('k_episodes')):
        return []
    c = cfg(ws)
    now = now or dt.datetime.now(dt.timezone.utc)
    rows = db.q("""SELECT e.id, e.direction_id, max(y.day) AS day FROM studio_stats_yt y JOIN k_episodes e ON e.id = y.episode_id
        JOIN studio_directions d ON d.workspace_id = y.workspace_id AND d.id = e.direction_id
        WHERE y.workspace_id = %s AND y.kind = 'retention' AND upper(coalesce(d.fx_video_review, 'FALSE')) = 'TRUE'
          AND e.status NOT IN ('deleted', 'superseded') AND y.day > (now() - interval '20 days')::date
        GROUP BY 1, 2 ORDER BY max(y.day) DESC LIMIT 40""", (ws,))
    have = {r['episode_id']: r for r in db.q("SELECT episode_id, status, tries, updated_at FROM studio_video_review WHERE workspace_id = %s AND kind = 'spots'", (ws,))}
    out = []
    for r in rows:
        h = have.get(r['id'])
        if h:
            age_h = (now - h['updated_at']).total_seconds() / 3600
            if h['status'] in ('ready', 'running') or (h['status'] == 'skipped' and age_h < 24):
                continue
            if h['status'] == 'nokey':   # ключ появился — сразу
                if has_key(ws):
                    out.append(r['id'])
                continue
            if h['status'] in ('error', 'limit') and (int(h['tries'] or 0) >= int(c['tries']) or age_h < float(c['retry_h'])):
                continue
            if h['status'] == 'limit' and month_start(h['updated_at']) == month_start(now):
                continue
        out.append(r['id'])
    return out


def tick(ws: str = config.WORKSPACE) -> list:
    done = []
    if not has_key(ws):
        return done
    c = cfg(ws)
    for eid in due(ws)[:int(c['per_pass'])]:
        try:
            review(eid, ws)
            done.append(eid)
        except Exception as e:   # noqa — разбор не должен ронять Студию; причина уже в строке выпуска
            log.warning('разбор видео %s: %s', eid, e)
    try:
        db.x('DELETE FROM studio_review_frames WHERE workspace_id = %s AND created_at < now() - make_interval(days => %s)', (ws, int(c['keep_frames_days'])))
    except Exception as e:   # noqa
        log.warning('уборка кадров разбора: %s', e)
    return done


def loop() -> None:
    time.sleep(240)
    while True:
        try:
            ensure()
            tick()
        except Exception as e:   # noqa
            log.warning('разбор видео: %s', e)
        time.sleep(int(cfg().get('every_s') or 1800))


# ---------- раз в месяц: лучшие против худших ----------
DEEP_SCHEMA = {'type': 'OBJECT', 'properties': {
    'summary': {'type': 'STRING'},
    'differences': {'type': 'ARRAY', 'items': {'type': 'OBJECT', 'properties': {
        'aspect': {'type': 'STRING', 'enum': ['крючок', 'темп', 'длина сюжетов', 'голые куски', 'порядок сюжетов', 'вставки', 'речь', 'другое']},
        'best': {'type': 'STRING'}, 'worst': {'type': 'STRING'}, 'takeaway': {'type': 'STRING'}}, 'required': ['aspect', 'best', 'worst', 'takeaway']}},
    'advice': {'type': 'ARRAY', 'items': {'type': 'STRING'}}}, 'required': ['summary', 'differences', 'advice']}
DEEP_SYSTEM = """Ты сравниваешь выпуски русскоязычного новостного YouTube-канала: какие держали зрителя лучше всего и какие хуже всего за месяц.
Цифры удержания и признаки посчитаны кодом — им верь, новых чисел не придумывай. Сравни по: крючок (первые ~50 с), темп, длина сюжетов,
«голые» куски (ведущий без вставок), порядок сюжетов, вставки, речь. Для каждого отличия — как в лучших, как в худших и вывод одной фразой.
Советов — не больше 3, конкретных (что сделать в следующем выпуске). Пиши по-русски, просто, без канцелярита. Отвечай JSON по схеме."""
FEAT_RU = (('ret_avg', 'средний досмотр', 'pct'), ('ret_hook3', 'крючок (доля на точке 3)', 'pct'), ('ret_rel', 'против похожих (0,5 — середина)', ''),
           ('minutes', 'длина, мин', ''), ('f_first_insert_s', 'первая вставка, с', ''), ('f_inserts_per_min', 'вставок в минуту', ''),
           ('f_host_share', 'ведущий во весь кадр', 'pct'), ('f_story_med_s', 'сюжет, медиана, с', ''), ('f_bare_s', 'голые куски, с', ''),
           ('f_wpm', 'слов в минуту', ''), ('hook_kind', 'в крючке', ''))


def pick_extremes(eps: list, n: int) -> tuple:
    """Лучшие и худшие по среднему досмотру (у кого он есть); поровну, не больше n всего, минимум по одному с каждой стороны."""
    xs = sorted((e for e in eps if e.get('ret_avg') is not None), key=lambda e: -float(e['ret_avg']))
    if len(xs) < 2:
        return [], []
    k = max(1, min(n // 2, len(xs) // 2))
    return xs[:k], xs[-k:][::-1]


def _feat_line(e: dict) -> str:
    out = []
    for k, lab, kind in FEAT_RU:
        v = e.get(k)
        if v is None or v == []:
            continue
        v = ', '.join(v) if isinstance(v, list) else (_pct(v) if kind == 'pct' else str(v).replace('.', ','))
        out.append(f'{lab}: {v}')
    return '; '.join(out)


def _ep_text(eid: str, limit: int = 6000) -> str:
    from . import retplus
    e = _episode(eid)
    edl = e.get('edl') if isinstance(e.get('edl'), dict) else {}
    return ' '.join(t for _, _, t in retplus._words(edl))[:limit]


def month_compare(did: str, month: str, ws: str = config.WORKSPACE, force: bool = False) -> dict:
    """Раздел месячного отчёта: лучшие и худшие выпуски месяца целиком (ссылка YouTube) в Gemini Flash. Уже есть — не повторяем."""
    from . import monthpack, ytdeep
    ensure()
    month = monthpack.month_range(month)[0]
    old = _row(ws, 'month', '', f'{did}:{month}')
    if old and old['status'] == 'ready' and not force:
        return month_result(did, month, ws)
    if not flag_on(did, ws):
        return {'status': 'off'}
    if not has_key(ws):
        return {'status': 'nokey'}
    c = cfg(ws)
    pack = monthpack.build(did, month, False, ws)
    best, worst = pick_extremes(pack.get('episodes') or [], int(c['deep_n']))
    key = f'{did}:{month}'
    if not best:
        _upsert(ws, 'month', did, '', key, status='skipped', error='меньше двух выпусков с кривой удержания', result={})
        return month_result(did, month, ws)
    items = [('лучший', e) for e in best] + [('худший', e) for e in worst]
    dur = 0.0
    for _, e in items:
        e['_vid'] = (ytdeep.summary(e['id'], ws) or {}).get('video_id') or ''
        dur += float(e.get('minutes') or 20) * 60

    def prompt_parts(with_video: bool) -> list:
        parts = [{'text': 'Ниже выпуски месяца. Для каждого: группа (лучший/худший по удержанию), признаки кодом, разбор горячих мест.'}]
        for g, e in items:
            b = brief(e['id'], ws)
            spots = '; '.join(f"{s['from_t']}–{s['t']} {KIND_RU.get(s['kind'], s['kind'])}: {s.get('cause_ru') or '?'}" + (f" ({s['why']})" if s.get('why') else '')
                              for s in (b.get('spots') or [])[:6])
            parts.append({'text': f"\n=== {g.upper()}: {e.get('published') or ''} «{e.get('title') or ''}»\nПризнаки: {_feat_line(e)}\n"
                                  f"Горячие места: {spots or 'не разобраны'}" + ('' if with_video and e['_vid'] else f"\nРасшифровка (начало): «{_ep_text(e['id'])}»")})
            if with_video and e['_vid']:
                parts.append({'file_data': {'file_uri': f"https://www.youtube.com/watch?v={e['_vid']}", 'mime_type': 'video/*'}})
        return parts
    with_video = any(e['_vid'] for _, e in items)
    est = cost(c['deep_model'], int(dur * float(c['video_tokens_s'])) + 8000, 3000, c) if with_video else cost(c['deep_model'], 40000, 3000, c)
    spent = spent_month(ws)
    if spent + est > float(c['max_usd_month']):
        if with_video and spent + cost(c['deep_model'], 40000, 3000, c) <= float(c['max_usd_month']):
            with_video = False
        else:
            _upsert(ws, 'month', did, '', key, status='limit', error=f'лимит ${c["max_usd_month"]} в месяц: потрачено ${spent:.2f}', result={})
            return month_result(did, month, ws)
    _upsert(ws, 'month', did, '', key, status='running', error='', model=c['deep_model'])
    mode, note = ('video' if with_video else 'text'), ''
    try:
        try:
            ans, inp, outp = gemini(c['deep_model'], DEEP_SYSTEM, prompt_parts(with_video), DEEP_SCHEMA, c, c.get('deep_resolution') or '', ws)
        except ReviewError as err:
            if not with_video:
                raise
            note = f'по ссылкам YouTube не вышло ({err}); сравнение по расшифровкам и признакам'
            mode = 'text'
            ans, inp, outp = gemini(c['deep_model'], DEEP_SYSTEM, prompt_parts(False), DEEP_SCHEMA, c, '', ws)
    except ReviewError as err:
        _upsert(ws, 'month', did, '', key, status='error', error=str(err)[:400])
        return month_result(did, month, ws)
    usd = cost(c['deep_model'], inp, outp, c)
    _book(ws, None, 'video_compare', c['deep_model'], inp, outp, usd)
    res = {'summary': str(ans.get('summary') or '')[:1500],
           'differences': [{k: str(d.get(k) or '')[:500] for k in ('aspect', 'best', 'worst', 'takeaway')} for d in (ans.get('differences') or [])[:10] if isinstance(d, dict)],
           'advice': [str(a)[:400] for a in (ans.get('advice') or [])[:3]], 'mode': mode, 'note': note,
           'best': [{'id': e['id'], 'day': e.get('published'), 'title': e.get('title'), 'ret_avg': e.get('ret_avg')} for e in best],
           'worst': [{'id': e['id'], 'day': e.get('published'), 'title': e.get('title'), 'ret_avg': e.get('ret_avg')} for e in worst],
           'tokens': {'in': inp, 'out': outp}}
    _upsert(ws, 'month', did, '', key, status='ready', error='', result=res, usd=usd, model=c['deep_model'])
    return month_result(did, month, ws)


def month_result(did: str, month: str, ws: str = config.WORKSPACE) -> dict:
    ensure()
    r = _row(ws, 'month', '', f'{did}:{month}')
    if not r:
        return {'status': 'none'}
    return {'status': r['status'], 'error': r.get('error') or '', 'model': r.get('model') or '', 'usd': float(r.get('usd') or 0), **(r.get('result') or {})}


def state(ws: str = config.WORKSPACE) -> dict:
    """Для настроек: ключ, потрачено в этом месяце, лимит, сколько разобрано."""
    ensure()
    c = cfg(ws)
    n = db.q1("SELECT count(*) FILTER (WHERE status = 'ready') AS ready, count(*) FILTER (WHERE status = 'error') AS err, max(updated_at) AS last "
              "FROM studio_video_review WHERE workspace_id = %s AND kind = 'spots'", (ws,)) or {}
    last_err = db.q1("SELECT episode_id, error, updated_at FROM studio_video_review WHERE workspace_id = %s AND status = 'error' ORDER BY updated_at DESC LIMIT 1", (ws,))
    return {'model': c['model'], 'deep_model': c['deep_model'], 'max_usd_month': c['max_usd_month'], 'spent_month': spent_month(ws),
            'ready': int(n.get('ready') or 0), 'errors': int(n.get('err') or 0), 'last_at': n['last'].isoformat() if n.get('last') else None,
            'last_error': (last_err or {}).get('error') or ''}


def set_limit(usd: float, actor: str = 'owner', ws: str = config.WORKSPACE) -> dict:
    v = round(max(0.0, min(50.0, float(usd))), 2)
    cur = db.get_setting('video_review:cfg', None, ws)
    db.set_setting('video_review:cfg', {**(cur if isinstance(cur, dict) else {}), 'max_usd_month': v}, ws)
    db.audit(actor, 'video_review_limit', {'usd': v}, ws)
    return state(ws)


def check_key(key: str, ws: str = config.WORKSPACE) -> dict:
    """Проверка ключа до сохранения: список моделей Gemini (бесплатный запрос). Есть ли нужные модели."""
    c = cfg(ws)
    try:
        r = httpx.get(f"{c['api'].rstrip('/')}/models", headers={'x-goog-api-key': key}, params={'pageSize': 200}, timeout=30)
    except httpx.HTTPError as e:
        raise ReviewError(f'Google не ответил: {e.__class__.__name__}')
    if r.status_code != 200:
        try:
            msg = (r.json().get('error') or {}).get('message')
        except ValueError:
            msg = ''
        raise ReviewError('Ключ не принят: ' + (msg or str(r.status_code))[:200])
    names = [str(m.get('name') or '').split('/')[-1] for m in (r.json().get('models') or [])]
    return {'ok': True, 'models': len(names), 'has_model': c['model'] in names, 'has_deep': c['deep_model'] in names}
