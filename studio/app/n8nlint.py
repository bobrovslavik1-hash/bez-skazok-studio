"""Проверка надёжности процессов n8n (14.12, задача 47): где внешний сервис может уронить процесс.

Сбой 14.12: К8 читал Google-таблицу узлом без повторов, Google один раз ответил 503 — упал монтаж после 41 минуты работы.
Такие места не видно, пока не сломается. Здесь — список по всем процессам конвейера (К…, «Студия · …», «Бэкап»), без правок:
  red    — внешний сервис без повторов, и сбой останавливает процесс (так упал 14.12);
  yellow — сообщение в Telegram без повтора и с «продолжать при сбое»: связь моргнула — сообщение пропало молча (так 23.12 пропало «Вставки готовы»);
  info   — без повтора, но процесс идёт дальше (необязательный шаг; ок, если так задумано).
Повтор вместе с «продолжать при сбое» РАБОТАЕТ: узел вернул {error} — n8n повторяет, и только потом идёт дальше. Проверено 25.12 на движке
сервера (n8n-core 2.50.19: узел с двумя сбоями связи подряд прошёл с третьей попытки). До 26.12 здесь стояло обратное.
Повтор опасен там, где он делает работу дважды (загрузка на YouTube, отправка поста, старт монтажа) — это пишется в why.
Внутренние вызовы (сервер монтажа, Студия, база) не считаются внешними."""
import re
from urllib.parse import urlparse

from . import n8n

PIPE = re.compile(r'^\s*(КН?\d|Студия|Бэкап)', re.I)   # процессы конвейера, КН1–КН4 — короткие (22.12); личный помощник Mario и прочее — мимо
EXT_TYPES = {
    'n8n-nodes-base.googleSheets': 'Google Таблицы', 'n8n-nodes-base.googleDrive': 'Google Диск', 'n8n-nodes-base.youTube': 'YouTube',
    'n8n-nodes-base.telegram': 'Telegram', 'n8n-nodes-base.gmail': 'Gmail', 'n8n-nodes-base.openAi': 'OpenAI',
    'n8n-nodes-base.facebookGraphApi': 'Facebook', '@n8n/n8n-nodes-langchain.openAi': 'OpenAI', '@n8n/n8n-nodes-langchain.anthropic': 'Claude',
}
INTERNAL = ('worker', 'studio', 'localhost', '127.0.0.1', 'caddy', 'n8n', 'postgres', 'host.docker.internal')
DOUBLE = re.compile(r'upload|resumable|sendMessage|sendVideo|sendPhoto|sendDocument|/publish|/render\b|/posts?\b|media_publish|threads_publish', re.I)
SERVICE = (('assemblyai', 'AssemblyAI'), ('anthropic', 'Claude'), ('googleapis', 'Google'), ('youtube', 'YouTube'), ('telegram', 'Telegram'),
           ('wikimedia', 'Wikimedia'), ('pixabay', 'Pixabay'), ('coverr', 'Coverr'), ('openverse', 'Openverse'), ('nasa', 'NASA'),
           ('graph.facebook', 'Facebook'), ('graph.threads', 'Threads'), ('apify', 'Apify'), ('openai', 'OpenAI'), ('gemini', 'Gemini'),
           ('generativelanguage', 'Gemini'))


def _host(url: str) -> str:
    """Хост из адреса узла, в том числе из выражения «=https://api…/{{ … }}». Не понять (адрес целиком из выражения) — ''."""
    u = str(url or '').strip().lstrip('=').strip()
    m = re.search(r'https?://[^\s/\'"{}]+', u)
    if not m:
        return ''
    try:
        return (urlparse(m.group(0)).hostname or '').lower()
    except ValueError:
        return ''


def node_info(n: dict) -> dict | None:
    """Внешний вызов → {service, retry, tries, on_error, risk, why}; внутренний или не вызов — None."""
    t = str(n.get('type') or '')
    if n.get('disabled'):
        return None
    p = n.get('parameters') or {}
    svc = EXT_TYPES.get(t)
    target = ''
    if t == 'n8n-nodes-base.httpRequest':
        host = _host(p.get('url'))
        if not host or host in INTERNAL or host.split('.')[0] in INTERNAL:
            return None
        svc = next((name for key, name in SERVICE if key in host), host)
        target = str(p.get('url') or '')
    if not svc:
        return None
    retry = bool(n.get('retryOnFail'))
    tries = int(n.get('maxTries') or 3) if retry else 1
    on_err = str(n.get('onError') or ('continueRegularOutput' if n.get('continueOnFail') else 'stopWorkflow'))
    cont = on_err in ('continueRegularOutput', 'continueErrorOutput')
    double = bool(DOUBLE.search(target + ' ' + str(p.get('operation') or '') + ' ' + str(p.get('resource') or '')))
    if not retry and not cont:
        risk, why = 'red', 'нет повторов: один сбой %s останавливает процесс' % svc
    elif retry and on_err == 'continueRegularOutput':
        risk, why = 'ok', 'повторы: %d, потом процесс идёт дальше' % tries
    elif not retry and svc == 'Telegram':
        risk, why = 'yellow', 'без повтора: связь моргнёт — сообщение пропадёт молча'
    elif not retry:
        risk, why = 'info', 'без повтора, процесс идёт дальше (необязательный шаг)'
    else:
        risk, why = 'ok', 'повторы: %d' % tries
    if double and risk in ('red', 'info'):
        why += '; повтор сделает работу дважды (загрузка/отправка) — нужен с проверкой «уже сделано»'
    return {'service': svc, 'retry': retry, 'tries': tries, 'on_error': on_err, 'risk': risk, 'why': why}


def audit(workflow: str = '', only_risky: bool = True, wf: dict | None = None) -> dict:
    """Все процессы конвейера (или с workflow в имени/id): узлы с внешними вызовами и их защита от сбоев."""
    wf = wf if wf is not None else n8n.workflows(True)
    rows, n_wf, n_ext = [], 0, 0
    counts = {'red': 0, 'yellow': 0, 'info': 0, 'ok': 0}
    for wid, w in sorted(wf.items(), key=lambda kv: kv[1].get('name', '')):
        name = str(w.get('name') or '')
        if workflow and workflow.lower() not in name.lower() and workflow != wid:
            continue
        if not workflow and not PIPE.match(name):
            continue
        n_wf += 1
        for n in w.get('nodes') or []:
            info = node_info(n)
            if not info:
                continue
            n_ext += 1
            counts[info['risk']] += 1
            if only_risky and info['risk'] == 'ok':
                continue
            rows.append({'workflow': name, 'id': wid, 'active': bool(w.get('active')), 'node': n.get('name'), **info})
    order = {'red': 0, 'yellow': 1, 'info': 2, 'ok': 3}
    rows.sort(key=lambda r: (not r['active'], order[r['risk']], r['workflow'], r['node']))
    return {'workflows': n_wf, 'external_nodes': n_ext, 'counts': counts, 'nodes': rows}
