"""Опись сервера (Главный план, пункт 4.1, 18.12): что стоит на сервере и от чего зависит студия. Только чтение, без секретов.

Источник 1 — хост: deploy/inventory.py (update.sh раз в 6 ч и сразу после смены скрипта) пишет studio_settings 'host:inventory':
контейнеры, образы, тома, папки с размерами, порты, cron и службы, имена переменных (без значений), Caddy, версии n8n / Postgres /
Caddy, файлы compose, факты безопасности (sshd, файервол, обновления).
Источник 2 — то, что видит сама Студия: входы n8n (имя и тип) и какие процессы ими пользуются, процессы n8n, ключи сервисов
Студии (только «есть / нет»), размеры томов из замера хранилища ('host:storage'), версия Студии.
Сверху — выводы: внешние сервисы, риски простыми словами и что не проверено. Для MCP server_inventory и docs/АРХИТЕКТУРА.md.
Секретов здесь нет: хост их не пишет, MCP ещё раз чистит ответ (logs.redact).
"""
import datetime as dt
import logging

from . import config, db, n8n, n8nlint, vault

log = logging.getLogger('studio.inventory')
HOST_SECTIONS = ('host', 'docker', 'compose', 'n8n', 'postgres', 'caddy', 'ports', 'schedule', 'security', 'files')
OWN_SECTIONS = ('logins', 'workflows', 'tables', 'services', 'risks', 'watch', 'fresh')   # watch — сторож сервера (18.12); fresh — не устарели ли закреплённые версии (25.12)
STALE_H = 13          # опись пишется раз в 6 ч; старше 13 ч — что-то не так с update.sh
OK_PORTS = {'80', '443'}
# что ищем в типе или имени входа n8n / в имени переменной → внешний сервис и зачем он студии
SERVICE_HINTS = [
    ('youtube', 'YouTube', 'загрузка выпусков и шортсов, статистика и CTR'),
    ('googledrive', 'Google Диск', 'исходники записей с телефона'),
    ('googlesheets', 'Google Таблицы', 'старые настройки направлений и бот Марио'),
    ('telegram', 'Telegram', 'бот конвейера: сообщения Алексу, ночные копии, публикация в канал'),
    ('anthropic', 'Claude API (Anthropic)', 'отбор новостей, сценарии, разборы'),
    ('claude', 'Claude API (Anthropic)', 'отбор новостей, сценарии, разборы'),
    ('openai', 'OpenAI', 'голосовые (Whisper), проба GPT'),
    ('whisper', 'OpenAI', 'голосовые (Whisper)'),
    ('assembly', 'AssemblyAI', 'расшифровка записи'),
    ('facebook', 'Facebook (Meta)', 'публикация на страницу'),
    ('threads', 'Threads (Meta)', 'посты новостей'),
    ('instagram', 'Instagram (Meta)', 'Reels из шортсов'),
    ('meta', 'Meta (Facebook / Threads / Instagram)', 'вход приложения Meta'),
    ('gemini', 'Gemini (Google AI)', 'разбор видео'),
    ('palm', 'Gemini (Google AI)', 'разбор видео'),
    ('apify', 'Apify', 'сбор источников'),
    ('gmail', 'Gmail', 'почта'),
    ('pixabay', 'Pixabay', 'вставки'),
    ('wikimedia', 'Wikimedia', 'вставки'),
    ('google', 'Google (прочее)', ''),
]


def _host() -> dict | None:
    return db.get_setting('host:inventory') or None


def _age_h(at) -> float | None:
    try:
        t = dt.datetime.fromisoformat(str(at).replace('Z', '+00:00'))
        return round((dt.datetime.now(dt.timezone.utc) - t).total_seconds() / 3600.0, 1)
    except (TypeError, ValueError):
        return None


def _service(text: str) -> tuple | None:
    t = (text or '').lower().replace(' ', '').replace('-', '').replace('_', '')
    for key, name, why in SERVICE_HINTS:
        if key in t:
            return name, why
    return None


def logins(wf: dict | None = None) -> list:
    """Входы n8n по именам (без секретов): тип, сервис, какие процессы ими пользуются (включённые — первыми)."""
    try:
        creds = n8n.credentials()
        wf = wf if wf is not None else n8n.workflows(True)
    except n8n.N8nError as e:
        return [{'error': str(e)}]
    used: dict = {}
    for wid, w in wf.items():
        for node in w.get('nodes') or []:
            for c in (node.get('credentials') or {}).values():
                if isinstance(c, dict) and c.get('id'):
                    used.setdefault(str(c['id']), set()).add(('' if w.get('active') else '(выкл) ') + str(w.get('name') or wid))
    out = []
    for c in creds:
        svc = _service(c.get('type', '') + ' ' + c.get('name', ''))
        out.append({'id': c['id'], 'name': c.get('name'), 'type': c.get('type'), 'service': svc[0] if svc else None,
                    'updated_at': c.get('updated_at'), 'used_by': sorted(used.get(c['id'], set()), key=lambda s: (s.startswith('(выкл)'), s))})
    out.sort(key=lambda x: (not x['used_by'], x['service'] or 'я', x['name'] or ''))
    return out


def workflows(wf: dict | None = None) -> list:
    try:
        wf = wf if wf is not None else n8n.workflows(True)
    except n8n.N8nError as e:
        return [{'error': str(e)}]
    out = []
    for wid, w in wf.items():
        svcs = set()
        for node in w.get('nodes') or []:
            info = n8nlint.node_info(node)
            if info:
                svcs.add(info['service'])
        out.append({'id': wid, 'name': w.get('name'), 'active': bool(w.get('active')), 'nodes': len(w.get('nodes') or []),
                    'external': sorted(svcs), 'temporary': 'ВРЕМЕННО' in str(w.get('name') or '').upper()})
    out.sort(key=lambda x: (not x['active'], x['temporary'], x['name'] or ''))
    return out


def tables(h: dict | None) -> dict:
    pg = (h or {}).get('postgres') or {}
    if isinstance(pg.get('tables'), dict) and pg['tables']:
        return {'source': 'опись хоста', 'by_database': pg['tables'], 'databases': pg.get('databases')}
    rows = db.q("""SELECT c.relname AS t, pg_total_relation_size(c.oid) AS b, GREATEST(c.reltuples, 0)::bigint AS rows FROM pg_class c
                   JOIN pg_namespace s ON s.oid = c.relnamespace WHERE c.relkind = 'r' AND s.nspname = 'public' ORDER BY 2 DESC""")
    return {'source': 'база Студии (опись хоста ещё не пришла)',
            'by_database': {'(база Студии)': [{'table': r['t'], 'mb': round(float(r['b']) / 1048576, 2), 'rows': int(r['rows'])} for r in rows]}}


def services(h: dict | None, lg: list | None = None) -> list:
    """Внешние сервисы, от которых зависит студия: через какой вход n8n, ключ Студии или переменную сервера они подключены."""
    found: dict = {}

    def add(name, why, via):
        it = found.setdefault(name, {'service': name, 'purpose': why, 'via': []})
        if via not in it['via']:
            it['via'].append(via)
        if why and not it['purpose']:
            it['purpose'] = why
    for c in lg or []:
        svc = None if 'error' in c else _service(c.get('type', '') + ' ' + (c.get('name') or ''))
        if not svc or (svc[0] == 'Google (прочее)' and not c.get('used_by')):
            continue
        add(svc[0], svc[1], 'вход n8n «%s»%s' % (c.get('name'), '' if c.get('used_by') else ' (не используется)'))
    for key in vault.SERVICES:
        try:
            if vault.info(key).get('set'):
                svc = _service(key) or (vault.SERVICES[key], '')
                add(svc[0], svc[1], 'ключ в Студии «%s»' % vault.SERVICES[key])
        except Exception as e:  # нет STUDIO_SECRET или базы — просто без этой строки
            log.warning('ключ %s: %s', key, e)
    for ef in ((h or {}).get('compose') or {}).get('env_files') or []:
        for name in ef.get('names') or []:
            svc = _service(name)
            if svc and name not in (ef.get('empty') or []):
                add(svc[0], svc[1], 'переменная %s в %s' % (name, str(ef.get('path', '')).rsplit('/', 1)[-1]))
    return sorted(found.values(), key=lambda x: x['service'])


def risks(h: dict | None) -> list:
    """Риски простыми словами — только по фактам описи. Пусто — значит, по описи ничего не видно, а не «всё проверено»."""
    out = []
    if not h:
        return ['Описи хоста ещё нет: update.sh запускает deploy/inventory.py раз в 6 часов и после обновления скрипта.']
    if h.get('error'):
        return ['Опись хоста не собралась: %s' % h['error']]
    age = _age_h(h.get('at'))
    if age is not None and age > STALE_H:
        out.append('Опись хоста старая (%.0f ч): update.sh, похоже, не запускается — проверить автообновление.' % age)
    for sec, err in (h.get('errors') or {}).items():
        out.append('Раздел описи «%s» не собрался: %s' % (sec, err))
    sshd = (h.get('security') or {}).get('sshd')
    ssh_port = sshd.get('port') if isinstance(sshd, dict) else '22'
    ports = h.get('ports') or {}
    open_ports = sorted({(p.get('port'), p.get('process') or '?') for p in ports.get('listening') or []
                         if p.get('scope') == 'all' and p.get('proto') == 'tcp' and p.get('port') not in OK_PORTS | {ssh_port}})
    if open_ports:
        out.append('Открыты для всего интернета порты кроме веба и SSH: %s — проверить, нужны ли они снаружи (4.5).'
                   % ', '.join('%s (%s)' % x for x in open_ports))
    pub = [p for p in ports.get('docker_published') or [] if p.get('host_ip') in ('0.0.0.0', '::', '') and p.get('host_port') not in OK_PORTS]
    if pub:
        out.append('Docker публикует наружу: %s — такие порты Docker открывает в обход ufw.'
                   % ', '.join('%s → %s' % (p.get('host_port'), p.get('container')) for p in pub))
    if isinstance(sshd, dict):
        if sshd.get('passwordauthentication') == 'yes':
            out.append('Вход на сервер по паролю включён (SSH) — безопаснее только по ключу (4.5, только с «да» Алекса).')
        if sshd.get('permitrootlogin') == 'yes':
            out.append('root может входить по SSH и с паролем (PermitRootLogin yes).')
    sec = h.get('security') or {}
    if isinstance(sshd, dict) and sshd.get('passwordauthentication') == 'yes' and sec.get('fail2ban') not in (None, 'active'):
        out.append('Защиты от подбора пароля SSH нет (fail2ban: %s) — update.sh ставит её сам (18.12, «да» Алекса).' % sec.get('fail2ban'))
    for c in (h.get('schedule') or {}).get('cron_foreign') or []:
        out.append('Скрипт расписания не из пакетов: %s (%d байт) — проверить, что это и кто его поставил (4.5).' % (c.get('path'), c.get('bytes') or 0))
    ufw = ports.get('ufw')
    ipt = ports.get('iptables_input') or {}
    if (ufw == 'нет ufw' or (isinstance(ufw, list) and any('inactive' in str(x) for x in ufw[:2]))) and ipt.get('policy') == 'ACCEPT' and not ipt.get('rules'):
        out.append('Файервол не настроен (ufw нет или выключен, iptables пропускает всё) — снаружи видно всё, что слушает сервер.')
    up = sec.get('upgradable') or {}
    if up.get('security'):
        out.append('Не поставлено обновлений безопасности системы: %d (всего обновлений %d).' % (up['security'], up.get('total', 0)))
    if sec.get('reboot_required'):
        out.append('Система просит перезагрузку после обновлений — update.sh перезагрузит её сам ночью, 05:20–05:40 по Софии, '
                   'если не идёт монтаж или публикация (18.12, «да» Алекса).')
    if sec.get('unattended_upgrades') not in (None, 'enabled'):
        out.append('Автоматические обновления безопасности не включены (unattended-upgrades: %s).' % sec.get('unattended_upgrades'))
    nn = h.get('n8n') or {}
    if 'внутри тома' in str(nn.get('encryption_key') or ''):
        out.append('Ключ шифрования входов n8n лежит только в томе n8n на этом сервере: без него копия входов бесполезна. '
                   'Копия вне сервера — в ночном архиве секретов (4.2), когда создан ключ копий.')
    if nn.get('community_nodes'):
        out.append('В n8n стоят community-узлы (%s) — при восстановлении их нужно поставить до импорта процессов.' % ', '.join(sorted(nn['community_nodes'])))
    cons = (h.get('docker') or {}).get('containers') or []
    bad = [c['name'] for c in cons if c.get('state') != 'running' or c.get('health') in ('unhealthy',)]
    if bad:
        out.append('Контейнеры не работают или нездоровы: %s.' % ', '.join(bad))
    latest = sorted({c.get('image') for c in cons if c.get('service') not in ('studio', 'worker')      # эти два собираются из нашего кода
                     and (str(c.get('image') or '').endswith(':latest') or ':' not in str(c.get('image') or '').rsplit('/', 1)[-1])})
    if latest:
        out.append('Образы без закреплённой версии (latest): %s — при восстановлении скачается другая версия, чем сейчас.' % ', '.join(latest))
    failed = (h.get('schedule') or {}).get('units_failed') or []
    if failed:
        out.append('Службы systemd в ошибке: %s.' % ', '.join(failed[:6]))
    for d in (h.get('host') or {}).get('disks') or []:
        if d.get('mount') == '/' and d.get('free_gb') is not None and d['free_gb'] < 15:
            out.append('На диске свободно %.0f ГБ — запись 4K может не поместиться.' % d['free_gb'])
    try:   # 18.12 (4.2): копия секретов делается каждую ночь, когда создан ключ копий
        from . import hostbackup
        hk = hostbackup.key_status()
    except Exception:   # noqa — без базы (тест) считаем, что ключа нет
        hk = {}
    if not hk.get('set'):
        out.append('Копия секретов (studio.env, worker.env, входы n8n, ключ шифрования) не делается: ключ копий не создан — '
                   'Студия → Настройки → «🔐 Ключ копий» (4.2).')
    try:   # 25.12 (задача 84): копия, которую не сотрёт и взломщик
        from . import b2
        if not b2.status().get('set'):
            out.append('Копии, которую нельзя стереть, нет: Backblaze B2 не подключён — Студия → Настройки → «🧊 Копия, которую нельзя удалить».')
    except Exception:   # noqa — без базы (тест)
        pass
    return out


def summary(h: dict | None) -> dict:
    """Короткая сводка описи хоста — без больших списков."""
    if not h:
        return {'missing': True, 'note': 'Описи хоста ещё нет (update.sh → deploy/inventory.py раз в 6 ч и после обновления скрипта).'}
    if h.get('error'):
        return {'error': h['error']}
    host, dk, nn, pg, cd = (h.get(k) or {} for k in ('host', 'docker', 'n8n', 'postgres', 'caddy'))
    root = next((d for d in host.get('disks') or [] if d.get('mount') == '/'), {})
    return {
        'at': h.get('at'), 'age_h': _age_h(h.get('at')), 'took_s': (h.get('took_s') or {}).get('total'), 'errors': h.get('errors') or {},
        'server': {'os': host.get('os'), 'kernel': host.get('kernel'), 'cpus': host.get('cpus'), 'cpu': host.get('cpu_model'),
                   'mem_gb': (host.get('mem_gb') or {}).get('total'), 'swap_gb': (host.get('mem_gb') or {}).get('swap_total'),
                   'disk_gb': {k: root.get(k) for k in ('size_gb', 'used_gb', 'free_gb')}, 'machine': host.get('machine'),
                   'timezone': host.get('timezone'), 'uptime_days': host.get('uptime_days')},
        'versions': {'docker': dk.get('version'), 'compose': dk.get('compose_version'), 'n8n': nn.get('version'), 'postgres': pg.get('version'),
                     'caddy': cd.get('version'), 'studio': config.version().get('commit')},
        'containers': [{k: c.get(k) for k in ('name', 'service', 'image', 'state', 'health', 'restart_policy', 'ports')} for c in dk.get('containers') or []],
        'counts': {'images': len(dk.get('images') or []), 'dangling_images': dk.get('dangling_images'), 'volumes': len(dk.get('volumes') or []),
                   'networks': len(dk.get('networks') or [])},
        'sites': [{'address': s.get('address'), 'proxy': s.get('proxy'), 'basic_auth': s.get('basic_auth')} for s in cd.get('sites') or []],
        'listening_all': sorted({'%s/%s %s' % (p.get('port'), p.get('proto'), p.get('process') or '') for p in (h.get('ports') or {}).get('listening') or []
                                 if p.get('scope') == 'all'}),
        'n8n': {k: nn.get(k) for k in ('encryption_key', 'db_type', 'db', 'data_mount', 'data_mb', 'community_nodes')},
        'databases': pg.get('databases'),
        'custom_units': sorted(((h.get('schedule') or {}).get('custom_units') or {}).keys()),
        'root_crontab': (h.get('schedule') or {}).get('root_crontab'),
    }


def brief(h: dict | None = None) -> dict:
    """Опись коротко — для storage_report (раздел inventory): сводка, сервисы compose, файлы переменных (имена), тома, расписание,
    безопасность и риски. Целиком по разделам — server_inventory(section=…)."""
    h = h if h is not None else _host()
    out = {'summary': summary(h), 'risks': risks(h)}
    if not h or h.get('error'):
        return out
    cp = h.get('compose') or {}
    out['compose_services'] = {k: {'image': v.get('image'), 'build': v.get('build'), 'ports': v.get('ports'), 'env_files': v.get('env_files'),
                                   'volumes': [x if isinstance(x, str) else '%s → %s%s' % (x.get('source'), x.get('target'), ' (ro)' if x.get('read_only') else '')
                                               for x in v.get('volumes') or []],
                                   'env_names': v.get('env_names'), 'env_values': v.get('env_values'), 'mem_limit': v.get('mem_limit'),
                                   'restart': v.get('restart'), 'depends_on': v.get('depends_on')}
                               for k, v in (cp.get('services') or {}).items()}
    out['compose_files'] = cp.get('files')
    out['env_files'] = [{k: e.get(k) for k in ('path', 'exists', 'mode', 'mtime', 'names', 'empty')} for e in cp.get('env_files') or []]
    out['volumes'] = [{'name': v.get('name'), 'used_by': v.get('used_by')} for v in (h.get('docker') or {}).get('volumes') or []]
    sch = h.get('schedule') or {}
    out['schedule'] = {'root_crontab': sch.get('root_crontab'), 'cron_d': sch.get('cron_d'), 'custom_units': sch.get('custom_units'),
                       'timers': sch.get('timers'), 'failed': sch.get('units_failed')}
    sec = h.get('security') or {}
    out['security'] = {k: sec.get(k) for k in ('sshd', 'authorized_keys', 'login_users', 'fail2ban', 'fail2ban_sshd', 'unattended_upgrades', 'upgradable',
                                                 'reboot_required', 'deploy_key')}
    pt = h.get('ports') or {}
    out['firewall'] = {'ufw': (pt.get('ufw') or [])[:3] if isinstance(pt.get('ufw'), list) else pt.get('ufw'),
                       'iptables_input': pt.get('iptables_input'), 'docker_published': pt.get('docker_published')}
    fl = h.get('files') or {}
    out['files'] = {'dir_sizes_gb': fl.get('dir_sizes_gb'), 'secrets_dir': [x.get('name') for x in fl.get('secrets_dir') or []],
                    'backups_on_disk': fl.get('backups_on_disk'), 'repo': fl.get('repo'), 'studio_state': fl.get('studio_state')}
    return out


def report(section: str = '') -> dict:
    """MCP server_inventory: без section — сводка, риски и список разделов; section — один раздел целиком."""
    h = _host()
    section = (section or '').strip().lower()
    if section in HOST_SECTIONS:
        if not h:
            return {'section': section, 'missing': True, 'note': summary(None)['note']}
        more = {'prune': db.get_setting('n8n:prune', None)} if section == 'n8n' else {}      # уборка пустых запусков (n8nprune.py, 25.12)
        return {'section': section, 'at': h.get('at'), 'data': h.get(section), 'error': (h.get('errors') or {}).get(section), **more}
    if section in ('logins', 'workflows', 'services'):
        try:
            wf = n8n.workflows(True)
        except n8n.N8nError as e:
            return {'section': section, 'error': str(e)}
        lg = logins(wf)
        if section == 'logins':
            return {'section': section, 'n8n_url': (config.N8N_PUBLIC_URL + '/home/credentials') if config.N8N_PUBLIC_URL else '', 'data': lg}
        if section == 'workflows':
            return {'section': section, 'data': workflows(wf)}
        return {'section': section, 'data': services(h, lg)}
    if section == 'tables':
        return {'section': section, 'data': tables(h)}
    if section == 'risks':
        return {'section': section, 'data': risks(h)}
    if section == 'watch':   # 18.12 (задача 62): сторож сервера deploy/security_watch.py — входы SSH, атакующие с странами, fail2ban, целостность
        w = db.get_setting('host:security_watch', None) or {}
        return {'section': section, 'at': w.get('at'), 'data': w or None,
                'studio_logins': db.get_setting('sec:login_seen', None), 'note': '' if w else 'сторож ещё не запускался (update.sh раз в 5 минут)'}
    if section == 'fresh':   # 25.12 (задача 84): что вышло нового и есть ли дыры в закреплённых библиотеках; проверка раз в неделю
        from . import freshness
        f = db.get_setting(freshness.STATE, None) or {}
        return {'section': section, 'at': f.get('at'), 'data': f or None, 'stack': db.get_setting('host:stack', None), 'note': '' if f else 'проверки ещё не было (понедельник после 11:00)'}
    if section:
        return {'error': 'нет раздела «%s»' % section, 'sections': list(HOST_SECTIONS + OWN_SECTIONS)}
    out = {'at': dt.datetime.now(dt.timezone.utc).isoformat(), 'host': summary(h), 'risks': risks(h),
           'sections': list(HOST_SECTIONS + OWN_SECTIONS),
           'note': 'Опись только читает сервер; секретов в ней нет. Подробно — server_inventory(section=…).'}
    try:
        wf = n8n.workflows(True)
        lg = logins(wf)
        out['n8n_logins'] = {'total': len([x for x in lg if 'error' not in x]), 'unused': sum(1 for x in lg if not x.get('used_by') and 'error' not in x)}
        wl = workflows(wf)
        out['n8n_workflows'] = {'total': len(wl), 'active': sum(1 for x in wl if x.get('active')), 'temporary': sum(1 for x in wl if x.get('temporary'))}
    except n8n.N8nError as e:
        out['n8n_error'] = str(e)
    return out
