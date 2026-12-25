"""Проверка надёжности процессов n8n (14.12, задача 47) — без сервера: n8nlint.audit на выдуманных процессах.
Ждём: узел Google Sheets без повторов (как К8 «Направления» до 14.12) — red; сообщение в Telegram без повтора — yellow (26.12);
сервер монтажа и база — не внешние; личный процесс (не К…/Студия) — мимо; YouTube-загрузка без повтора — с пометкой «дважды».
Запуск: python3 studio/tests/n8nlint_check.py"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from app import n8nlint  # noqa: E402

ok = True


def check(name, cond, extra=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
    ok = ok and bool(cond)


WF = {
    'a1': {'name': 'К8 · 🔌 Доработка', 'active': True, 'nodes': [
        {'name': 'Направления', 'type': 'n8n-nodes-base.googleSheets', 'parameters': {'operation': 'read'}},
        {'name': 'Сервер: доработка', 'type': 'n8n-nodes-base.httpRequest', 'parameters': {'url': 'http://worker:8080/enhance'}},
    ]},
    'a2': {'name': 'К5 · 🎬 Монтаж', 'active': True, 'nodes': [
        {'name': 'AssemblyAI: старт', 'type': 'n8n-nodes-base.httpRequest', 'retryOnFail': True, 'maxTries': 3,
         'parameters': {'url': 'https://api.assemblyai.com/v2/transcript'}},
        {'name': 'AssemblyAI: удалить', 'type': 'n8n-nodes-base.httpRequest', 'onError': 'continueRegularOutput',
         'parameters': {'url': "=https://api.assemblyai.com/v2/transcript/{{ $json.id }}"}},
        {'name': 'Принял запись', 'type': 'n8n-nodes-base.telegram', 'retryOnFail': True, 'maxTries': 3, 'onError': 'continueRegularOutput', 'parameters': {}},
        {'name': 'Сообщить: пересборка', 'type': 'n8n-nodes-base.telegram', 'onError': 'continueRegularOutput', 'parameters': {}},
        {'name': 'Монтаж занят?', 'type': 'n8n-nodes-base.postgres', 'parameters': {}},
        {'name': 'Выключенный', 'type': 'n8n-nodes-base.httpRequest', 'disabled': True, 'parameters': {'url': 'https://api.telegram.org/x'}},
        {'name': 'Адрес из выражения', 'type': 'n8n-nodes-base.httpRequest', 'parameters': {'url': '={{ $json.url }}'}},
    ]},
    'a3': {'name': 'К6 · 📤 Публикация', 'active': True, 'nodes': [
        {'name': 'YouTube: загрузка', 'type': 'n8n-nodes-base.httpRequest',
         'parameters': {'url': 'https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable'}},
    ]},
    'a4': {'name': 'КН1 · 📱 Сценарий коротких новостей', 'active': True, 'nodes': [   # 22.12: шаблон «К + цифра» короткие не видел
        {'name': 'Opus: короткие', 'type': 'n8n-nodes-base.httpRequest', 'retryOnFail': True, 'maxTries': 3,
         'onError': 'continueRegularOutput', 'parameters': {'url': 'https://api.anthropic.com/v1/messages'}},
    ]},
    'z9': {'name': 'МЕНТОР · личный', 'active': True, 'nodes': [
        {'name': 'Google', 'type': 'n8n-nodes-base.googleSheets', 'parameters': {}}]},
}
r = n8nlint.audit(wf=WF)
by = {(x['workflow'].split(' ')[0], x['node']): x for x in r['nodes']}
check('процессов конвейера 4: К…, КН… (личный — мимо)', r['workflows'] == 4, r['workflows'])
every = {(x['workflow'].split(' ')[0], x['node']): x for x in n8nlint.audit(wf=WF, only_risky=False)['nodes']}
check('короткие новости (КН1) — в проверке', every.get(('КН1', 'Opus: короткие'), {}).get('risk') == 'ok', every.get(('КН1', 'Opus: короткие')))
check('Google Sheets без повторов — red (как 14.12)', by.get(('К8', 'Направления'), {}).get('risk') == 'red', by.get(('К8', 'Направления')))
check('сервер монтажа и база — не внешние', ('К8', 'Сервер: доработка') not in by and ('К5', 'Монтаж занят?') not in by)
check('повтор + продолжать при сбое — ок: n8n 2.50 повторяет и только потом идёт дальше', ('К5', 'Принял запись') not in by and every[('К5', 'Принял запись')]['risk'] == 'ok')
check('сообщение в Telegram без повтора — yellow: пропадёт молча', by.get(('К5', 'Сообщить: пересборка'), {}).get('risk') == 'yellow', by.get(('К5', 'Сообщить: пересборка')))
check('без повтора, но идёт дальше — info', by.get(('К5', 'AssemblyAI: удалить'), {}).get('risk') == 'info')
check('с повторами — в «ок», в список не попадает', ('К5', 'AssemblyAI: старт') not in by and r['counts']['ok'] == 3, r['counts'])
check('выключенный узел и адрес целиком из выражения — мимо', ('К5', 'Выключенный') not in by and ('К5', 'Адрес из выражения') not in by)
yt = by.get(('К6', 'YouTube: загрузка'), {})
check('загрузка без повтора — red с пометкой «дважды»', yt.get('risk') == 'red' and 'дважды' in yt.get('why', ''), yt.get('why'))
check('красные — первыми', r['nodes'][0]['risk'] == 'red')
one = n8nlint.audit('К5', only_risky=False, wf=WF)
check('по имени процесса и со всеми узлами', one['workflows'] == 1 and len(one['nodes']) == 4, len(one['nodes']))
print('\nИТОГ:', 'всё ок' if ok else 'ЕСТЬ ОШИБКИ')
sys.exit(0 if ok else 1)
