#!/usr/bin/env bash
# Пробное восстановление без Docker и без сервера (22.12, задача 74, часть Главного плана 4.4): настоящий deploy/restore.sh от начала до конца
# на НАСТОЯЩИХ копиях, а вместо Docker — подставная команда docker: контейнер postgres = локальный Postgres, studio = код Студии из этой папки,
# n8n = настоящий n8n той же версии из npm. Рабочий сервер не трогает, наружу ничего не шлёт: процессы n8n не запускаются, только включаются в базе стенда.
#
#   deploy/tests/restore_stand.sh --db база.json.gz --workflows n8n.json.gz --n8n ПАПКА_n8n --venv ВЕНВ_СТУДИИ [--stand]
#
# Нужно: root в одноразовой машине (скрипт создаёт /opt/n8n — если папка есть, остановится), Postgres на /tmp:54329, `npm i node@24 n8n@<версия>`
# в ПАПКЕ_n8n, venv с studio/requirements.txt. Копии секретов нет (или не хочется вводить пароль) — берутся выдуманные файлы и входы-пустышки
# с настоящими именами: проверяется порядок шагов и включение процессов, а не сами ключи.
set -uo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd); DB="" WF="" N8N="" VENV="" EXTRA=""
while [ $# -gt 0 ]; do case "$1" in --db) DB=$(readlink -f "$2"); shift 2 ;; --workflows) WF=$(readlink -f "$2"); shift 2 ;;
  --n8n) N8N=$(readlink -f "$2"); shift 2 ;; --venv) VENV=$(readlink -f "$2"); shift 2 ;; --stand) EXTRA=--stand; shift ;; *) echo "? $1"; exit 1 ;; esac; done
[ -f "$DB" ] && [ -f "$WF" ] && [ -d "$N8N/node_modules" ] && [ -x "$VENV/bin/python" ] || { sed -n 2,14p "$0"; exit 1; }
[ -e /opt/n8n ] && { echo "есть /opt/n8n — это не одноразовая машина, не трогаю"; exit 1; }
W=$(mktemp -d /tmp/rstand.XXXXXX); mkdir "$W/bin"; PSQL="psql -h /tmp -p 54329 -U postgres"
$PSQL -qc 'DROP DATABASE IF EXISTS rstand WITH (FORCE)' -c 'CREATE DATABASE rstand' 2>/dev/null
cat > "$W/bin/docker" <<SH
#!/usr/bin/env bash
export N8N_USER_FOLDER=$W/n8nhome N8N_ENCRYPTION_KEY=$(python3 -c 'import secrets;print(secrets.token_hex(16))') N8N_DIAGNOSTICS_ENABLED=false N8N_RUNNERS_ENABLED=true
export STUDIO_DB_DSN='host=/tmp port=54329 user=postgres dbname=rstand' STUDIO_SECRET=$(python3 -c 'import secrets;print(secrets.token_hex(24))') WORKER_KEY=x MEDIA_DIR=$W/media
echo "docker \$*" >> $W/docker.log
[ "\$1" = compose ] || { case "\$1" in inspect) case "\$*" in *Health.Status*Status*|*State.Status*) echo running/healthy ;; *) echo healthy ;; esac ;; pull) exit 1 ;; esac; exit 0; }
shift
case "\$1" in
  config) printf 'postgres\nn8n\nstudio\nworker\ncaddy\nrsshub\n' ;;
  ps) echo c1 ;;
  cp) cp "\$2" "\${3#*:}" ;;
  exec) shift; [ "\$1" = -T ] && shift; s=\$1; shift
    case "\$s:\$1" in
      postgres:pg_isready) exit 0 ;;
      postgres:psql) shift; a=(); while [ \$# -gt 0 ]; do case "\$1" in -U|-d) shift 2 ;; *) a+=("\$1"); shift ;; esac; done; exec $PSQL -d rstand "\${a[@]}" ;;
      studio:python) shift; cd $ROOT/studio; case "\$1" in -m) exec $VENV/bin/python "\$@" ;; *) exit 0 ;; esac ;;
      n8n:timeout) shift 2; exec "\$0" compose exec -T n8n "\$@" ;;
      n8n:n8n) shift; PATH=$N8N/node_modules/node/bin:$N8N/node_modules/.bin:\$PATH exec n8n "\$@" ;;
      n8n:sh) shift; PATH=$N8N/node_modules/node/bin:$N8N/node_modules/.bin:\$PATH exec sh "\$@" ;;
      n8n:rm) exec "\$@" ;;
      *) exit 0 ;;
    esac ;;
  *) exit 0 ;;
esac
SH
for c in apt-get systemctl crontab; do printf '#!/bin/sh\nexit 0\n' > "$W/bin/$c"; done
chmod +x "$W/bin/"*; mkdir -p "$W/n8nhome" "$W/media"
"$VENV/bin/python" - "$ROOT" "$WF" "$W" <<'PY'
import gzip, importlib.util, json, os, sys
root, wf, w = sys.argv[1:]
raw = gzip.open(wf).read(); creds = {}
for x in json.loads(raw):
    for n in x['nodes']:
        for t, v in (n.get('credentials') or {}).items():
            if v.get('id'):
                creds[v['id']] = {'id': v['id'], 'name': v.get('name') or 'вход', 'type': t, 'data': {'stand': '1'}}
d = os.path.join(w, 'old')
files = {'.env': 'DOMAIN=1.2.3.4.sslip.io\n', 'Caddyfile': '1.2.3.4.sslip.io {\n}\nstudio.1.2.3.4.sslip.io {}\n', 'studio.env': 'OWNER_CHAT_ID=1\n',
         'konveyer-worker/worker.env': 'PUBLIC_BASE=https://media.1.2.3.4.sslip.io\n', 'docker-compose.yml': 'services: {}\n',
         'docker-compose.override.yml': 'services: {}\n', '.studio-state': 'PG_SERVICE=postgres\nPG_USER=bot\nPG_DB=bot_memory\n', 'konveyer-secrets/sa.json': '{}'}
for k, v in files.items():
    os.makedirs(os.path.dirname(os.path.join(d, k)) or d, exist_ok=True)
    open(os.path.join(d, k), 'w').write(v)
s = importlib.util.spec_from_file_location('h', os.path.join(root, 'deploy', 'hostbackup.py')); h = importlib.util.module_from_spec(s); s.loader.exec_module(h)
arch, _ = h.build_archive(d, {'n8n/workflows.json': raw, 'n8n/credentials.json': json.dumps(list(creds.values())).encode()}, {'created_at': 'стенд', 'n8n_version': '2.49.5'})
open(os.path.join(w, 'secrets.tar.gz'), 'wb').write(arch)
open(os.path.join(w, 'code.tar.gz'), 'wb').write(h.code_archive(root))
PY
PATH="$W/bin:$PATH" bash "$ROOT/deploy/restore.sh" --plain --secrets "$W/secrets.tar.gz" --db "$DB" --code "$W/code.tar.gz" --ip 10.20.30.40 $EXTRA; RC=$?
echo; echo "== код выхода $RC · время по шагам:"; cat /opt/n8n/restore-report.txt; echo "журнал подставного docker: $W/docker.log"
exit $RC
