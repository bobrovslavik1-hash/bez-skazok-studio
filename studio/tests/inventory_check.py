"""Опись сервера (18.12, Главный план 4.1) — без сервера и без базы.
1) deploy/inventory.py --selftest: секреты (пароли, ключи, токены, хэши, токен медиа) → <скрыто>, у переменных — только имена,
   Caddyfile — адреса и куда ведут, ss — порты; обычные пути и id процессов не трогаются.
2) app/inventory.py на выдуманной описи: риски по фактам (порт n8n открыт всем, Docker публикует Postgres наружу, SSH по паролю,
   ключ шифрования n8n только в томе, образы latest) и без лишних рисков на чистой описи; входы n8n — где используются;
   server_inventory: сводка, раздел, неизвестный раздел.
Запуск: python3 studio/tests/inventory_check.py"""
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from app import inventory, n8n  # noqa: E402

ok = True


def check(name, cond, extra=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
    ok = ok and bool(cond)


spec = importlib.util.spec_from_file_location('host_inventory', os.path.join(HERE, '..', '..', 'deploy', 'inventory.py'))
host = importlib.util.module_from_spec(spec)
spec.loader.exec_module(host)
check('deploy/inventory.py selftest', host.selftest() == 0)

RISKY = {
    'at': '2099-01-01T00:00:00Z', 'errors': {}, 'took_s': {'total': 12.3},
    'host': {'os': 'Ubuntu 24.04.1 LTS', 'cpus': 4, 'mem_gb': {'total': 7.6}, 'disks': [{'mount': '/', 'size_gb': 150, 'used_gb': 140, 'free_gb': 10}]},
    'docker': {'version': '27.3.1', 'containers': [
        {'name': 'n8n-n8n-1', 'service': 'n8n', 'image': 'docker.n8n.io/n8nio/n8n', 'state': 'running', 'health': None},
        {'name': 'n8n-rsshub-1', 'service': 'rsshub', 'image': 'diygod/rsshub:latest', 'state': 'running'},
        {'name': 'n8n-postgres-1', 'service': 'postgres', 'image': 'postgres:16', 'state': 'running', 'health': 'healthy'},
        {'name': 'n8n-worker-1', 'service': 'worker', 'image': 'n8n-worker', 'state': 'exited'}]},
    'n8n': {'version': '1.99.0', 'encryption_key': 'файл /home/node/.n8n/config внутри тома n8n', 'community_nodes': {'n8n-nodes-mcp': '0.1.0'}},
    'ports': {'listening': [{'proto': 'tcp', 'port': '22', 'scope': 'all', 'process': 'sshd'},
                            {'proto': 'tcp', 'port': '443', 'scope': 'all', 'process': 'docker-proxy'},
                            {'proto': 'tcp', 'port': '5678', 'scope': 'all', 'process': 'docker-proxy'},
                            {'proto': 'tcp', 'port': '5432', 'scope': 'local', 'process': 'docker-proxy'}],
              'docker_published': [{'container': 'n8n-n8n-1', 'port': '5678/tcp', 'host_ip': '0.0.0.0', 'host_port': '5678'},
                                   {'container': 'n8n-caddy-1', 'port': '443/tcp', 'host_ip': '0.0.0.0', 'host_port': '443'}],
              'ufw': 'нет ufw', 'iptables_input': {'policy': 'ACCEPT', 'rules': 0}},
    'security': {'sshd': {'port': '22', 'passwordauthentication': 'yes', 'permitrootlogin': 'yes'}, 'upgradable': {'total': 40, 'security': 12},
                 'reboot_required': True, 'unattended_upgrades': 'disabled'},
    'schedule': {'units_failed': ['certbot.service']},
}
r = inventory.risks(RISKY)
txt = '\n'.join(r)
check('риск: порт 5678 открыт всем', '5678 (docker-proxy)' in txt and '443 (' not in txt and '22 (' not in txt, r[:2])
check('риск: Docker публикует 5678 в обход ufw', '5678 → n8n-n8n-1' in txt)
check('риск: SSH по паролю и root', 'по паролю включён' in txt and 'PermitRootLogin yes' in txt)
check('риск: файервол', 'Файервол не настроен' in txt)
check('риск: обновления безопасности', 'обновлений безопасности системы: 12' in txt and 'перезагрузку' in txt and 'unattended-upgrades: disabled' in txt)
check('риск: ключ шифрования n8n в томе', 'Ключ шифрования входов n8n' in txt)
check('риск: community-узлы', 'n8n-nodes-mcp' in txt)
check('риск: контейнер не работает', 'n8n-worker-1' in txt)
check('риск: latest без версии', 'diygod/rsshub:latest' in txt and 'docker.n8n.io/n8nio/n8n' in txt and 'postgres:16' not in txt)
check('риск: диск', 'свободно 10 ГБ' in txt)
check('риск: служба в ошибке', 'certbot.service' in txt)

CLEAN = {
    'at': '2099-01-01T00:00:00Z', 'errors': {},
    'docker': {'containers': [{'name': 'n8n-postgres-1', 'image': 'postgres:16.4', 'state': 'running', 'health': 'healthy'}]},
    'n8n': {'encryption_key': 'переменная окружения N8N_ENCRYPTION_KEY'},
    'ports': {'listening': [{'proto': 'tcp', 'port': '2222', 'scope': 'all', 'process': 'sshd'}, {'proto': 'tcp', 'port': '80', 'scope': 'all'},
                            {'proto': 'udp', 'port': '68', 'scope': 'all', 'process': 'systemd-networkd'}],
              'docker_published': [{'container': 'caddy', 'host_ip': '0.0.0.0', 'host_port': '443'}],
              'ufw': ['Status: active'], 'iptables_input': {'policy': 'DROP', 'rules': 9}},
    'security': {'sshd': {'port': '2222', 'passwordauthentication': 'no', 'permitrootlogin': 'prohibit-password'},
                 'upgradable': {'total': 3, 'security': 0}, 'unattended_upgrades': 'enabled'},
    'host': {'disks': [{'mount': '/', 'free_gb': 80}]},
}
rc = inventory.risks(CLEAN)
check('чистая опись: только копии — ключа нет (без базы про Backblaze молчит)', 1 <= len(rc) <= 2 and '4.2' in rc[0] and all('Копи' in x for x in rc), rc)
check('нет описи — понятная строка', 'ещё нет' in inventory.risks(None)[0])
check('ошибка описи — одной строкой', inventory.risks({'error': 'на сервере нет python3'}) == ['Опись хоста не собралась: на сервере нет python3'])
check('старая опись', any('старая' in x for x in inventory.risks(dict(CLEAN, at='2000-01-01T00:00:00Z'))))

WF = {
    'w1': {'name': 'К5 · 🎬 Монтаж', 'active': True, 'nodes': [
        {'name': 'AssemblyAI', 'type': 'n8n-nodes-base.httpRequest', 'parameters': {'url': 'https://api.assemblyai.com/v2/transcript'},
         'credentials': {'httpHeaderAuth': {'id': 'c1', 'name': 'AssemblyAI'}}},
        {'name': 'Telegram', 'type': 'n8n-nodes-base.telegram', 'credentials': {'telegramApi': {'id': 'c2', 'name': 'Бот конвейера'}}}]},
    'w2': {'name': 'ВРЕМЕННО · проба', 'active': False, 'nodes': [
        {'name': 'Telegram', 'type': 'n8n-nodes-base.telegram', 'credentials': {'telegramApi': {'id': 'c2', 'name': 'Бот конвейера'}}}]},
}
CREDS = [{'id': 'c1', 'name': 'AssemblyAI', 'type': 'httpHeaderAuth'}, {'id': 'c2', 'name': 'Бот конвейера', 'type': 'telegramApi'},
         {'id': 'c3', 'name': 'YouTube — Без сказок', 'type': 'youTubeOAuth2Api'}]
n8n.credentials = lambda: CREDS
n8n.workflows = lambda force=False: WF
lg = inventory.logins(WF)
byid = {x['id']: x for x in lg}
check('входы: где используются (выключенные — с пометкой, в конце)', byid['c2']['used_by'] == ['К5 · 🎬 Монтаж', '(выкл) ВРЕМЕННО · проба'], byid['c2'])
check('входы: сервис по типу и имени', byid['c1']['service'] == 'AssemblyAI' and byid['c2']['service'] == 'Telegram' and byid['c3']['service'] == 'YouTube')
check('входы: неиспользуемый — в конце', lg[-1]['id'] == 'c3' and lg[-1]['used_by'] == [])
wl = inventory.workflows(WF)
check('процессы: временный и внешние сервисы', wl[0]['external'] == ['AssemblyAI', 'Telegram'] and wl[1]['temporary'])
sv = inventory.services({'compose': {'env_files': [{'path': '/opt/n8n/konveyer-worker/worker.env', 'names': ['ASSEMBLYAI_API_KEY', 'WORKER_KEY'], 'empty': []}]}}, lg)
names = {x['service']: x for x in sv}
check('сервисы: вход n8n и переменная сервера', 'AssemblyAI' in names and any('worker.env' in v for v in names['AssemblyAI']['via'])
      and any('вход n8n' in v for v in names['AssemblyAI']['via']) and 'YouTube' in names, sv)

inventory._host = lambda: RISKY
rep = inventory.report('')
check('server_inventory: сводка', rep['host']['versions']['n8n'] == '1.99.0' and rep['n8n_logins'] == {'total': 3, 'unused': 1}
      and rep['n8n_workflows'] == {'total': 2, 'active': 1, 'temporary': 1} and rep['risks'], json.dumps(rep, ensure_ascii=False)[:300])
check('server_inventory: раздел ports', inventory.report('ports')['data'] == RISKY['ports'])
check('server_inventory: logins', inventory.report('logins')['data'][0]['id'] in ('c1', 'c2'))
check('server_inventory: неизвестный раздел', 'нет раздела' in inventory.report('xyz')['error'])
b = inventory.brief(dict(RISKY, compose={'services': {'n8n': {'image': 'n8nio/n8n', 'volumes': [{'source': 'n8n_data', 'target': '/home/node/.n8n'}],
                                                         'env_names': ['N8N_ENCRYPTION_KEY']}},
                                         'env_files': [{'path': '/opt/n8n/studio.env', 'exists': True, 'names': ['PGPASSWORD'], 'empty': []}]}))
check('brief для storage_report: сервисы, тома, риски', b['compose_services']['n8n']['volumes'] == ['n8n_data → /home/node/.n8n']
      and b['env_files'][0]['names'] == ['PGPASSWORD'] and b['risks'] and b['summary']['versions']['n8n'] == '1.99.0')
check('brief без описи', inventory.brief({}).get('summary', {}).get('missing') is True)

print('\n' + ('ВСЁ ОК' if ok else 'ЕСТЬ ОШИБКИ'))
sys.exit(0 if ok else 1)
