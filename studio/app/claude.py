"""Один вход Студии в Claude (23.12, задача 79) — чтобы уйти от n8n, когда Алекс вставит ключ сам.

Ключ Anthropic вставлен в Студии (Настройки → Ключи сервисов, хранится зашифрованным) — зовём Claude напрямую и сами пишем расход в studio_costs.
Ключа нет — как раньше: через n8n, процесс «Студия · 🎬 Claude смотрит видео» (ключ там, расход Студия читает из запусков n8n).
Модели и потолки одни и те же в обоих случаях: `MODELS` и узел «Запрос» процесса сверяет тест n8n/tests/live_video_check.js."""
import logging
import time

import httpx

from . import config, costs, db, vault

log = logging.getLogger('studio.claude')
URL = 'https://api.anthropic.com/v1/messages'
WEBHOOK = '/webhook/studio-live-video'
MODELS = ('claude-haiku-5-5', 'claude-sonnet-5-6', 'claude-sonnet-5-5')
SCRIPT_MODELS = ('claude-opus-5-5', 'claude-opus-5-6', 'claude-sonnet-5-5', 'claude-sonnet-5-6', 'claude-haiku-5-5')   # purpose «script-…»: сценарий и отбор


class ClaudeError(Exception):
    """Понятная человеку причина, почему Claude не ответил."""


def _n8n_base() -> str:
    return config.N8N_API_URL.rsplit('/api/', 1)[0]


def _key(ws: str = config.WORKSPACE) -> str | None:
    """Ключ Claude: вставлен в Настройках или перенесён из n8n вместе с остальными входами («Процессы» → «Перенести входы», 23.12, задача 80)."""
    try:
        k = vault.get('anthropic', ws)
        if k:
            return k
        from .flow import logins
        for cid, r in logins.have().items():
            if r.get('type') == 'anthropicApi' and r.get('state') != 'error':
                return logins.get(cid, 'anthropicApi').get('apiKey') or None
    except Exception:   # noqa — нет STUDIO_SECRET или базы: идём через n8n
        pass
    return None


def direct(ws: str = config.WORKSPACE) -> bool:
    """Ключ есть в Студии — n8n для Claude не нужен."""
    return bool(_key(ws))


def _error(j) -> str:
    e = j.get('error') if isinstance(j, dict) else None
    return str(e.get('message') if isinstance(e, dict) else e or '')[:300]


def _record(eid: str, purpose: str, j: dict, ws: str) -> None:
    """Расход прямого вызова — в ту же таблицу, что и запуски n8n: вкладка «Расходы» и цена выпуска считаются как раньше."""
    u = j.get('usage') or {}
    if not u or not j.get('model'):
        return
    n = {k: int(u.get(v) or 0) for k, v in (('inp', 'input_tokens'), ('outp', 'output_tokens'), ('cw', 'cache_creation_input_tokens'), ('cr', 'cache_read_input_tokens'))}
    try:
        db.x('INSERT INTO studio_costs (execution_id, node, run_index, workflow_id, workflow_name, episode_id, model, input_tokens, output_tokens, '
             'cache_write_tokens, cache_read_tokens, usd, at) VALUES (%s,%s,0,%s,%s,%s,%s,%s,%s,%s,%s,%s,now()) ON CONFLICT DO NOTHING',
             ('studio-' + str(j.get('id') or time.time_ns()), purpose or 'claude', 'studio', 'Студия (сама)', eid or None, j['model'],
              n['inp'], n['outp'], n['cw'], n['cr'], costs.usd(j['model'], n['inp'], n['outp'], n['cw'], n['cr'])))
    except Exception as e:   # noqa — учёт не роняет работу
        log.warning('расход Claude не записан: %s', e)


def call(body: dict, purpose: str, eid: str = '', timeout: float = 600, ws: str = config.WORKSPACE, tries: int = 1, wait: float = 5) -> dict:
    """Запрос к Claude (`body` — как у Anthropic: model, max_tokens, system, messages…) → ответ целиком. Сбой сети и 5xx/429 — ещё попытка."""
    key, last = (_key(ws) if direct(ws) else None), ''
    for i in range(max(1, tries)):
        if i:
            time.sleep(wait)
        try:
            if key:
                r = httpx.post(URL, headers={'x-api-key': key, 'anthropic-version': '2023-06-01'}, json=body, timeout=timeout)
            else:
                r = httpx.post(_n8n_base() + WEBHOOK, headers={'X-Worker-Key': config.WORKER_KEY}, json={'episode_id': eid, 'purpose': purpose, 'body': body}, timeout=timeout)
        except httpx.HTTPError as e:
            last = 'нет ответа (' + type(e).__name__ + ')'
            continue
        if not key and r.status_code == 404:
            raise ClaudeError('ключа Claude в Студии нет: «Процессы» → «Перенести входы из n8n»')
        try:
            j = r.json()
        except ValueError:
            j = {}
        j = (j[0] if j else {}) if isinstance(j, list) else j
        if r.status_code == 200 and isinstance(j, dict) and not j.get('error') and j.get('content') is not None:
            if key:
                _record(eid, purpose, j, ws)
            return j
        last = _error(j) or ('Claude' if key else 'n8n') + f' ответил {r.status_code}'
        if key and r.status_code in (400, 401, 403, 404, 413):   # повтор не поможет
            break
    raise ClaudeError('Claude: ' + last)


def text(j: dict) -> str:
    """Текст ответа: у моделей 5.x первым идёт блок размышлений — берём текстовые."""
    return '\n'.join(b.get('text') or '' for b in j.get('content') or [] if isinstance(b, dict) and b.get('type') == 'text')


def check_key(key: str) -> dict:
    """Проверить ключ у Anthropic до сохранения: самый дешёвый запрос (одно слово, Haiku) — доли цента."""
    try:
        r = httpx.post(URL, headers={'x-api-key': key, 'anthropic-version': '2023-06-01'}, timeout=30,
                       json={'model': MODELS[0], 'max_tokens': 8, 'messages': [{'role': 'user', 'content': 'ок'}]})
        j = r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise ClaudeError('Anthropic не ответил (' + type(e).__name__ + ')')
    if r.status_code in (401, 403):
        raise ClaudeError('Anthropic не принял ключ: скопируй его целиком (начинается с sk-ant-)')
    if r.status_code != 200:
        raise ClaudeError('Anthropic: ' + (_error(j) or str(r.status_code)))
    return {'model': j.get('model')}
