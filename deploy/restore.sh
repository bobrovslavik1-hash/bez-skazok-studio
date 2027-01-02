#!/usr/bin/env bash
# Студия «Без сказок»: восстановление на ЧИСТОМ сервере из копий (Telegram, Google Диск или Backblaze B2). Версия 3 от 25.12.2026 (задача 84).
# Человеку — RUNBOOK.md: там всё по шагам, с временем и проверками. Здесь — что умеет скрипт.
#
# Нужны три файла из набора одного дня и пароль ключа копий:
#   bez-skazok-backup-key_ДАТА.age       — ключ копий (в Telegram закреплён как bez-skazok-backup-key.age)
#   bez-skazok-secrets_ДАТА.tar.gz.age   — секреты: .env, studio.env, worker.env, ключ Google, compose, Caddyfile, база n8n целиком, ключи Студии
#   bez-skazok-db_ДАТА.json.gz           — база студии
#
# Запуск от root на чистой Ubuntu 24.04:
#   код закрыт: сначала открыть его на время (RUNBOOK.md, раздел 2, шаг 4) или распаковать копию кода в /root/bz
#   git clone https://github.com/bobrovslavik1-hash/bez-skazok-studio.git /root/bz
#   bash /root/bz/deploy/restore.sh --key ключ.age --secrets копия.tar.gz.age --db база.json.gz [--ip НОВЫЙ_IP] [--stand]
#     --b2     три файла скачать из Backblaze B2 самому (спросит keyID и applicationKey) — тогда --key, --secrets, --db не нужны; --day 2026-12-25 — за этот день
#     --ip     адрес сервера (по умолчанию — первый адрес этой машины); домены станут <IP>.sslip.io, studio.<IP>…, media.<IP>…
#     --stand  пробный стенд: процессы n8n выключены, входы Студии не вводятся, Telegram молчит, автообновление не ставится. Можно рядом с рабочей студией
#     --code ФАЙЛ  код из копии bez-skazok-code_ДАТА.tar.gz, а не с GitHub (GitHub недоступен или ему нельзя верить)
#     --main   взять свежий main, а не тот код, что работал на старом сервере (по умолчанию — тот, что работал: он записан в копии секретов)
#     --tls staging|internal  сертификаты для репетиции: пробные Let's Encrypt или свои (браузер ругнётся), чтобы не тратить недельный лимит
#     --plain  копия секретов уже расшифрована (secrets.tar.gz) — тогда --key не нужен
#     --dry ПАПКА  только открыть копию, сверить и разложить файлы в ПАПКУ с новым адресом (без Docker) — проверить копию на любом Linux
# Пароль спрашивает программа age в окне сервера. В чат его не писать.
# Время каждого шага — в /opt/n8n/restore-report.txt. В конце — deploy/verify.sh. Репетиция на чистой машине — deploy/tests/rehearsal.sh (раз в неделю сама на GitHub).
set -uo pipefail
DIR=/opt/n8n
REPO=${RESTORE_REPO:-https://github.com/bobrovslavik1-hash/bez-skazok-studio.git}   # другой адрес — только для репетиции
KEY="" SECRETS="" DBFILE="" NEWIP="" STAND=0 PLAIN=0 DRY="" CODE="" USEMAIN=0 TLS="" B2=0 DAY=""
while [ $# -gt 0 ]; do
  case "$1" in
    --key) KEY=$2; shift 2 ;; --secrets) SECRETS=$2; shift 2 ;; --db) DBFILE=$2; shift 2 ;; --ip) NEWIP=$2; shift 2 ;;
    --stand) STAND=1; shift ;; --plain) PLAIN=1; shift ;; --dry) DRY=$2; shift 2 ;; --code) CODE=$2; shift 2 ;;
    --main) USEMAIN=1; shift ;; --tls) TLS=$2; shift 2 ;; --b2) B2=1; shift ;; --day) DAY=$2; shift 2 ;;
    *) echo "Неизвестный параметр: $1"; exit 1 ;;
  esac
done
fail() { echo "❌ $*"; echo "❌ $*" >> "$DIR/restore-report.txt" 2>/dev/null; exit 1; }
T0=$(date +%s); TS=$T0
step() {  # step "название" — печатает, сколько занял прошлый шаг
  local now; now=$(date +%s)
  [ -n "${STEP:-}" ] && printf '%-48s %4d с\n' "$STEP" $((now - TS)) | tee -a "$DIR/restore-report.txt"
  STEP=$1; TS=$now; echo "▶ $1"
}
[ -n "$DRY" ] && DIR=$(readlink -m "$DRY")
[ -n "$DRY" ] || [ "$(id -u)" = 0 ] || fail "Запусти от root"
if [ "$B2" = 1 ]; then
  [ -e "$DIR/docker-compose.yml" ] && fail "$DIR/docker-compose.yml уже есть — это не чистый сервер. Остановился, чтобы ничего не затереть."
  echo "▶ 0. Копии из Backblaze B2"
  command -v python3 >/dev/null || { apt-get update -q >/dev/null; apt-get install -y -q python3 >/dev/null; }
  KOPII=/root/kopii; [ -n "$DRY" ] && KOPII=$DRY.kopii
  GOT=$(python3 -I "$(dirname "$(readlink -f "$0")")/b2_get.py" --out "$KOPII" ${DAY:+--day "$DAY"}) || exit 1
  got() { sed -n "s/^$1=//p" <<<"$GOT"; }
  KEY=$(got KEY); SECRETS=$(got SECRETS); DBFILE=$(got DB)
fi
[ -f "$SECRETS" ] || fail "Нет файла копии секретов (--secrets)"
[ -n "$DRY" ] || [ -f "$DBFILE" ] || fail "Нет файла копии базы (--db)"
[ "$PLAIN" = 1 ] || [ -f "$KEY" ] || fail "Нет файла ключа копий (--key)"
[ -z "$CODE" ] || [ -f "$CODE" ] || fail "Нет файла копии кода (--code)"
case "$TLS" in ""|staging|internal) ;; *) fail "--tls: staging или internal" ;; esac
[ -e "$DIR/docker-compose.yml" ] && fail "$DIR/docker-compose.yml уже есть — это не чистый сервер. Остановился, чтобы ничего не затереть."
SECRETS=$(readlink -f "$SECRETS"); [ -n "$DBFILE" ] && DBFILE=$(readlink -f "$DBFILE"); [ -n "$KEY" ] && KEY=$(readlink -f "$KEY"); [ -n "$CODE" ] && CODE=$(readlink -f "$CODE")
mkdir -p "$DIR" && cd "$DIR" || fail "нет $DIR"
echo "Восстановление $(date '+%F %T'), стенд: $STAND" > "$DIR/restore-report.txt"

# Код из копии (22.12): распаковать и сделать из него репозиторий с тем же содержимым — тогда номера папок studio/ и worker/ те же, что на
# GitHub, и автообновление подхватит main, как только GitHub снова доступен
code_from_copy() {
  mkdir -p "$DIR/studio-src" && tar -xzf "$CODE" -C "$DIR/studio-src" || fail "копия кода не распаковалась"
  [ -f "$DIR/studio-src/deploy/verify.sh" ] || fail "это не копия кода студии: нет deploy/verify.sh"
  local c; c=$(gzip -dc "$CODE" | git get-tar-commit-id 2>/dev/null | cut -c1-7)
  ( cd "$DIR/studio-src" && git init -q -b main . && git add -A -f . &&
    git -c user.name=restore -c user.email=restore@localhost commit -q -m "Код из копии: ${c:-номер неизвестен}" && git remote add origin "$REPO" ) || fail "репозиторий из копии кода не собрался"
  echo "   код из копии: коммит ${c:-?}, файлов $(git -C "$DIR/studio-src" ls-files | wc -l)"
}

step "1. Пакеты: Docker, age, git, python3"
# Docker — из репозитория самого Docker, как на рабочем сервере (в Ubuntu свой docker.io старее). Версию не закрепляем: на новый сервер — свежая.
install_docker() {
  install -m 0755 -d /etc/apt/keyrings && curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc && chmod a+r /etc/apt/keyrings/docker.asc || return 1
  printf 'Types: deb\nURIs: https://download.docker.com/linux/ubuntu\nSuites: %s\nComponents: stable\nArchitectures: %s\nSigned-By: /etc/apt/keyrings/docker.asc\n' \
    "$(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}")" "$(dpkg --print-architecture)" > /etc/apt/sources.list.d/docker.sources
  apt-get update -q >/dev/null && apt-get install -y -q docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin >/dev/null
}
if [ -n "$DRY" ]; then
  [ "$PLAIN" = 1 ] || command -v age >/dev/null || fail "нет программы age (apt-get install age)"
else
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_SUSPEND=1
apt-get update -q >/dev/null && apt-get install -y -q ca-certificates curl age git python3 cron ufw unattended-upgrades sqlite3 >/dev/null || fail "apt-get не поставил пакеты"
docker compose version >/dev/null 2>&1 || install_docker || { echo "   репозиторий Docker не ответил — беру из Ubuntu"; apt-get install -y -q docker.io docker-compose-v2 >/dev/null; }
systemctl enable --now docker >/dev/null 2>&1 || true
docker compose version >/dev/null 2>&1 && docker info >/dev/null 2>&1 || fail "Docker не запустился"
echo "   Docker $(docker version --format '{{.Server.Version}}'), compose $(docker compose version --short)"
# подкачка: монтаж длинного выпуска берёт до 3–4 ГБ, на старом сервере было 4 ГБ подкачки
if [ "$(awk '/SwapTotal/{print int($2/1024)}' /proc/meminfo)" -lt 1000 ] && [ "$(df --output=avail -BG / | tail -1 | tr -dc 0-9)" -ge 20 ]; then
  fallocate -l 4G /swapfile && chmod 600 /swapfile && mkswap -q /swapfile && swapon /swapfile && echo '/swapfile none swap sw 0 0' >> /etc/fstab && echo "   подкачка 4 ГБ"
fi
fi

step "2. Открыть копию секретов (age спросит пароль)"
W=$(mktemp -d "${TMPDIR:-/tmp}/restore.XXXXXX"); chmod 700 "$W"; trap 'rm -rf "$W"' EXIT
if [ "$PLAIN" = 1 ]; then cp "$SECRETS" "$W/s.tar.gz"
else age -d -i "$KEY" -o "$W/s.tar.gz" "$SECRETS" || fail "копия не открылась: пароль не тот или файл другого ключа"; fi
mkdir "$W/s" && tar -xzf "$W/s.tar.gz" -C "$W/s" || fail "архив не распаковался"
python3 -I - "$W/s" <<'PY' || fail "файлы копии не сходятся с manifest.json"
import hashlib, json, os, sys
d = sys.argv[1]; m = json.load(open(os.path.join(d, 'manifest.json')))
bad = [f['path'] for f in m['files'] if hashlib.sha256(open(os.path.join(d, f['path']), 'rb').read()).hexdigest() != f['sha256']]
print('   копия от', m.get('created_at'), '· n8n', m.get('n8n_version'), '· файлов', len(m['files']), '· нет на старом сервере:', m.get('missing') or '—')
sys.exit(1 if bad else 0)
PY
man() { python3 -I -c "import json,sys;print(json.load(open(sys.argv[1])).get(sys.argv[2]) or '')" "$W/s/manifest.json" "$1"; }
N8N_VER=$(man n8n_version) REPO_HEAD=$(man repo_head) OLDTZ=$(man timezone)

step "3. Файлы сервера по местам, новый адрес"
( cd "$W/s" && find . -type f ! -path './n8n/*' ! -path './host/*' ! -name manifest.json -print0 | while IFS= read -r -d '' f; do
    install -D -m 600 "$f" "$DIR/${f#./}"; done )
chmod 644 "$DIR/docker-compose.yml" "$DIR/docker-compose.override.yml" "$DIR/Caddyfile" 2>/dev/null
chmod 755 "$DIR/konveyer-worker" 2>/dev/null; chmod 700 "$DIR/konveyer-secrets" 2>/dev/null; chmod 644 "$DIR/konveyer-secrets/"* 2>/dev/null
OLDHOST=$(grep -oE '[a-z0-9.-]+\.sslip\.io' "$DIR/Caddyfile" | grep -vE '^(media|studio)\.' | head -1)
[ -n "$OLDHOST" ] || fail "не нашёл старый домен в Caddyfile"
OLDIP=${OLDHOST%.sslip.io}
[ -n "$NEWIP" ] || NEWIP=$(hostname -I | awk '{print $1}')
echo "$NEWIP" | grep -qE '^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$' || fail "новый адрес «$NEWIP» не похож на IP — укажи --ip"
if [ "$OLDIP" != "$NEWIP" ]; then
  for f in .env Caddyfile studio.env konveyer-worker/worker.env docker-compose.yml docker-compose.override.yml; do
    [ -f "$DIR/$f" ] && sed -i "s/$(printf '%s' "$OLDIP" | sed 's/\./\\./g')/$NEWIP/g" "$DIR/$f"
  done
fi
echo "   адрес: $OLDHOST → $NEWIP.sslip.io"
if [ -n "$TLS" ]; then  # только для репетиций: настройка — первым блоком Caddyfile
  { if [ "$TLS" = internal ]; then printf '{\n\tlocal_certs\n}\n'; else printf '{\n\tacme_ca https://acme-staging-v02.api.letsencrypt.org/directory\n}\n'; fi; cat "$DIR/Caddyfile"; } > "$W/cf" && cat "$W/cf" > "$DIR/Caddyfile"
  echo "   сертификаты: $TLS (репетиция)"
fi
if [ "$STAND" = 1 ]; then  # стенд: Студия не пишет в Telegram
  sed -i 's/^OWNER_CHAT_ID=.*/OWNER_CHAT_ID=/' "$DIR/studio.env"
fi
if [ -n "$DRY" ]; then
  if [ -n "$CODE" ]; then step "4. Код из копии"; code_from_copy; fi
  step "готово (сухой прогон)"
  echo "Файлы копии разложены в $DIR, адрес заменён. Docker, база и n8n не трогались."
  exit 0
fi

[ -n "$OLDTZ" ] && timedatectl set-timezone "$OLDTZ" 2>/dev/null   # ночные работы сервера идут по его часам
# ключ старого сервера к закрытому коду (02.01.2027, задача 103): только чтение. На стенде берём на один раз, на новом сервере — остаётся: им живёт автообновление
DK="$W/s/host/studio_deploy"
if [ -s "$DK" ] && [ "$STAND" != 1 ] && [ ! -e /root/.ssh/studio_deploy ]; then
  install -d -m 700 /root/.ssh && install -m 600 "$DK" /root/.ssh/studio_deploy && install -m 644 "$DK.pub" /root/.ssh/studio_deploy.pub 2>/dev/null
fi
clone_by_key() {  # по ключу из копии: порт 22, не вышло — 443
  local u
  [ -s "$DK" ] && [ -z "${RESTORE_REPO:-}" ] || return 1
  for u in "git@github.com:bobrovslavik1-hash/bez-skazok-studio.git" "ssh://git@ssh.github.com:443/bobrovslavik1-hash/bez-skazok-studio.git"; do
    rm -rf "$DIR/studio-src"
    GIT_SSH_COMMAND="ssh -i $DK -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new -o BatchMode=yes -o ConnectTimeout=15" git clone -q "$u" "$DIR/studio-src" 2>/dev/null &&
      git -C "$DIR/studio-src" remote set-url origin "$REPO" && return 0
  done
  return 1
}
if [ -n "$CODE" ]; then step "4. Код из копии"; code_from_copy
else
  step "4. Код с GitHub"
  clone_by_key || { rm -rf "$DIR/studio-src"; GIT_TERMINAL_PROMPT=0 git clone -q "$REPO" "$DIR/studio-src"; } ||
    fail "код с GitHub не забрался: он закрыт, а ключа в копии нет или GitHub его не принял. Открой код на время (RUNBOOK.md, раздел 2, шаг 4) или запусти с --code копия_кода.tar.gz"
  if [ "$USEMAIN" = 1 ] || [ -z "$REPO_HEAD" ]; then echo "   код: свежий main, $(git -C "$DIR/studio-src" log -1 --format='%h %s' | cut -c1-90)"
  elif git -C "$DIR/studio-src" merge-base --is-ancestor "$REPO_HEAD" origin/main 2>/dev/null; then
    git -C "$DIR/studio-src" reset -q --hard "$REPO_HEAD"
    echo "   код: тот, что работал на старом сервере, $(git -C "$DIR/studio-src" log -1 --format='%h %s' | cut -c1-90)"
  else fail "в main на GitHub нет кода, который работал (${REPO_HEAD:0:7}): историю переписали. Возьми код из копии: --code bez-skazok-code_ДАТА.tar.gz"; fi
fi
# shellcheck source=/dev/null
. "$DIR/.studio-state" 2>/dev/null
: "${PG_SERVICE:=postgres}" "${PG_USER:=bot}" "${PG_DB:=bot_memory}"

step "5. Образы тех же версий"
# Те, что работали на старом сервере: имя и отпечаток — из копии. В настройках написана другая версия (не успела встать или не поднялась) — ставим
# ту, что работала; до написанной потом доведёт автообновление (deploy/stack.py) — с копией базы и проверкой.
docker compose config --format json 2>/dev/null > "$W/config.json"
python3 -I - "$W/s/manifest.json" "$W/config.json" <<'PY' > "$W/images"
import json, sys
have = json.load(open(sys.argv[1])).get('images') or {}
try:
    want = json.load(open(sys.argv[2])).get('services') or {}
except ValueError:
    want = {}
for svc, x in have.items():
    if x.get('image') and svc not in ('studio', 'worker') and (want.get(svc) or {}).get('image'):
        print(want[svc]['image'], x['image'], x.get('digest') or '-')
PY
while read -r NOW NAME DIGEST; do
  if [ "$NOW" != "$NAME" ]; then
    sed -i "s|image: *$(sed 's/[.[\*^$|]/\\&/g' <<<"$NOW") *\(#.*\)\?$|image: $NAME|" docker-compose.yml docker-compose.override.yml && echo "   $NAME — работала она, в настройках была $NOW"
  fi
  case "$NAME $DIGEST" in *@*" "*|*" -") ;; *) docker pull -q "$DIGEST" </dev/null >/dev/null 2>&1 && docker tag "$DIGEST" "$NAME" && echo "   $NAME — по отпечатку" ;; esac
done < "$W/images"
WANT_IMG=$(docker compose config --images 2>/dev/null)
case "$WANT_IMG" in *n8nio/n8n:latest*) [ -n "$N8N_VER" ] && ! grep -q 'n8nio/n8n:latest docker' "$W/images" &&
  { docker pull -q "docker.n8n.io/n8nio/n8n:$N8N_VER" </dev/null >/dev/null && docker tag "docker.n8n.io/n8nio/n8n:$N8N_VER" docker.n8n.io/n8nio/n8n:latest ||
    echo "   ⚠️ n8n $N8N_VER скачать не вышло — будет последняя"; } ;; esac
docker compose pull -q --ignore-buildable --policy missing </dev/null >/dev/null 2>&1 || true

step "6. База: Postgres, таблицы конвейера"
docker compose up -d "$PG_SERVICE" >/dev/null 2>&1 || fail "Postgres не запустился"
for _ in $(seq 1 60); do docker compose exec -T "$PG_SERVICE" pg_isready -U "$PG_USER" >/dev/null 2>&1 && break; sleep 2; done
docker compose exec -T "$PG_SERVICE" psql -q -U "$PG_USER" -d "$PG_DB" < "$DIR/studio-src/worker/schema.sql" >/dev/null || fail "таблицы конвейера не создались"

step "7. Студия: сборка, запуск, копия базы"
echo "$(git -C "$DIR/studio-src" rev-parse --short HEAD) $(date '+%d.%m.%Y %H:%M')" > "$DIR/studio-src/studio/app/version.txt"
docker compose build -q studio >/dev/null && docker compose up -d studio >/dev/null 2>&1 || fail "Студия не собралась"
for _ in $(seq 1 60); do [ "$(docker inspect -f '{{.State.Health.Status}}' "$(docker compose ps -q studio)" 2>/dev/null)" = healthy ] && break; sleep 3; done
docker compose exec -T studio python -m app.backup restore < "$DBFILE" | tail -n 5 || fail "копия базы не залилась"
# --- ключи и входы самой Студии (23.12, задача 80): Facebook, Threads, Instagram, Telegram-канал, Apify, Gemini, входы процессов. В копии базы
# их нет. На стенде только проверяем, что открываются: с настоящими ключами две Студии сразу сбили бы входы рабочей
KEYS="$W/s/host/studio-keys.json"
if [ -f "$KEYS" ]; then
  DRYKEYS=""; [ "$STAND" = 1 ] && DRYKEYS=--dry
  docker compose exec -T studio python -m app.vault import $DRYKEYS < "$KEYS" | sed 's/^/   /' || echo "   ⚠️ часть входов подключить заново: Студия → «Подключения» и «Общие»"
else
  echo "   ⚠️ в этой копии нет ключей Студии (старая): Facebook, Threads, Telegram-канал и Apify подключить заново в Студии"
fi
# --- конец ключей Студии
# процессы, которые вела сама Студия (23.12, задача 80): пауза; включим в шаге 8, когда проверим её входы
FLOWS_ON=$(echo "UPDATE studio_flow_state SET on_studio = FALSE, note = 'восстановление' WHERE on_studio RETURNING flow_id;" |
  docker compose exec -T "$PG_SERVICE" psql -qtA -U "$PG_USER" -d "$PG_DB" 2>/dev/null | grep -c . || true)

step "8. n8n: процессы и входы"
n8n_up() { for _ in $(seq 1 80); do docker compose exec -T n8n wget -qO- http://127.0.0.1:5678/healthz </dev/null >/dev/null 2>&1 && return 0; sleep 3; done; return 1; }
N8N_WHOLE=0
# старый адрес есть и внутри узлов (ссылки на Студию в сообщениях бота) — меняем на новый
[ "$OLDIP" = "$NEWIP" ] || sed -i "s/$(sed 's/\./\\./g' <<<"$OLDIP")/$NEWIP/g" "$W/s/n8n/workflows.json"
new_address() { [ "$OLDIP" = "$NEWIP" ] || python3 -I - "$1" "$OLDIP" "$NEWIP" <<'PY'
import sqlite3, sys
con, n = sqlite3.connect(sys.argv[1]), 0
for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE 'workflow%'").fetchall():
    for c in [x[1] for x in con.execute(f'PRAGMA table_info("{t}")')]:
        n += con.execute(f'UPDATE "{t}" SET "{c}" = replace("{c}", ?, ?) WHERE typeof("{c}") = \'text\' AND instr("{c}", ?)', (sys.argv[2], sys.argv[3], sys.argv[2])).rowcount
con.commit()
print(f'   адрес внутри процессов: поправлен в {n} местах')
PY
}
if [ -s "$W/s/n8n/database.sqlite.gz" ]; then
  # 25.12: база n8n целиком (без истории запусков) — владелец со своим паролем, ключ API, входы и включённые процессы встают как были.
  gzip -dc "$W/s/n8n/database.sqlite.gz" > "$W/n8n.sqlite" && new_address "$W/n8n.sqlite" && docker compose run --rm -T --no-deps --user root --entrypoint sh n8n -c \
    'cat > /home/node/.n8n/database.sqlite && chown -R node:node /home/node/.n8n && chmod 600 /home/node/.n8n/database.sqlite' < "$W/n8n.sqlite" >/dev/null 2>&1 &&
    { [ "$STAND" != 1 ] || docker compose run --rm -T --no-deps n8n unpublish:workflow --all </dev/null >/dev/null 2>&1; } &&
    docker compose up -d n8n >/dev/null 2>&1 && n8n_up && N8N_WHOLE=1
  if [ "$N8N_WHOLE" = 1 ]; then echo "   база n8n встала целиком: владелец, ключ API, входы и процессы — как на старом сервере"
  else  # не встала — начисто и старым путём
    echo "   ⚠️ база n8n целиком не встала — заливаю процессы и входы по отдельности"
    docker compose rm -sf n8n >/dev/null 2>&1; docker compose run --rm -T --no-deps --user root --entrypoint sh n8n -c 'rm -f /home/node/.n8n/database.sqlite*' </dev/null >/dev/null 2>&1
  fi
fi
if [ "$N8N_WHOLE" = 0 ]; then
docker compose up -d n8n >/dev/null 2>&1 || fail "n8n не запустился"
n8n_up
# сначала входы, потом процессы: n8n не включает процесс, вход которого «не существует»
docker compose cp "$W/s/n8n/credentials.json" n8n:/tmp/restore-c.json >/dev/null &&
  docker compose exec -T n8n n8n import:credentials --input=/tmp/restore-c.json </dev/null | tail -n 2 || echo "   ⚠️ входы не залились — смотри вывод выше"
docker compose cp "$W/s/n8n/workflows.json" n8n:/tmp/restore-w.json >/dev/null &&
  docker compose exec -T n8n n8n import:workflow --input=/tmp/restore-w.json </dev/null | tail -n 1 || echo "   ⚠️ процессы не залились — смотри вывод выше"
docker compose exec -T n8n rm -f /tmp/restore-c.json /tmp/restore-w.json </dev/null
# n8n 2.x после импорта выключает ВСЕ процессы. Проверено 22.12 на 2.49.5: включает только publish:workflow по одному (update:workflow больше нет,
# --activeState=fromJson в обычном режиме не работает), и процесс включится, лишь когда включены те, кого он вызывает (К5 → К8, К2 → К6 → К6-А), —
# поэтому несколько кругов. Код выхода у команды всегда 0 — смотрим на текст. </dev/null — иначе docker съест список и включится только первый.
# Ответ — сначала в переменную: «n8n … | grep -q» закрывал трубу на первой строке, n8n зависал и съедал 4 ГБ памяти (прогон 22.12).
if [ "$STAND" = 1 ]; then
  docker compose exec -T n8n n8n unpublish:workflow --all </dev/null >/dev/null 2>&1 || true
  echo "   стенд: все процессы выключены"
else
  TODO=$(python3 -I -c "import json,sys;print(' '.join(w['id'] for w in json.load(open(sys.argv[1])) if w.get('active')))" "$W/s/n8n/workflows.json")
  WANT=$(echo $TODO | wc -w)
  for _ in 1 2 3 4; do
    LEFT=""
    for id in $TODO; do
      OUT=$(docker compose exec -T n8n timeout 120 n8n publish:workflow --id="$id" </dev/null 2>&1)
      grep -qiE 'failed|cannot publish|not found|no longer exists' <<<"$OUT" && LEFT="$LEFT $id"
    done
    [ -z "$LEFT" ] || [ "$LEFT" = "$TODO" ] && { TODO=$LEFT; break; }
    TODO=$LEFT
  done
  echo "   включено процессов: $((WANT - $(echo $TODO | wc -w))) из $WANT${TODO:+ · не включились: $TODO (в Студии: n8n_set_active, или включи руками в n8n)}"
fi
fi
# --- процессы Студии (23.12): входы вернулись из копии ключей Студии (шаг 7); чего-то нет — берём у восстановленного n8n. На стенде не включаем
if [ "${FLOWS_ON:-0}" -gt 0 ] && [ "$STAND" != 1 ]; then
  docker compose exec -T studio python -m app.flow.logins missing </dev/null 2>/dev/null | grep -qx 0 ||
    python3 -I "$DIR/studio-src/deploy/logins_move.py" --dir "$DIR" | sed 's/^/   /'
  echo "UPDATE studio_flow_state SET on_studio = TRUE, note = NULL WHERE note = 'восстановление';" |
    docker compose exec -T "$PG_SERVICE" psql -qtA -U "$PG_USER" -d "$PG_DB" >/dev/null 2>&1
  echo "   Студия снова ведёт процессов: $FLOWS_ON"
fi
# --- конец процессов Студии
[ "$N8N_WHOLE" = 1 ] || docker compose restart n8n >/dev/null 2>&1

step "9. Всё остальное: сервер монтажа, Caddy, RSSHub"
if [ "$OLDIP" = "$NEWIP" ] && [ -z "$TLS" ] && [ -s "$W/s/host/caddy-data.tar" ]; then
  docker compose run --rm -T --no-deps --entrypoint tar caddy -C /data -xf - < "$W/s/host/caddy-data.tar" >/dev/null 2>&1 && echo "   адрес прежний — сертификаты вернулись из копии"
fi
docker compose up -d >/dev/null 2>&1 || fail "docker compose up не прошёл — пришли Claude: docker compose ps"
git -C "$DIR/studio-src" rev-parse HEAD:studio > "$DIR/.studio-deployed"
git -C "$DIR/studio-src" rev-parse HEAD:worker > "$DIR/.worker-deployed"

step "10. Автообновление из GitHub"
exec 8>/tmp/studio-update.lock; flock -w 5 8 || true   # начнёт работать, когда этот скрипт закончит: иначе полезет обновляться посреди проверки
if [ "$STAND" = 1 ]; then echo "   стенд: не ставлю"
else
  cat > /usr/local/bin/studio-update <<'EOF'
#!/usr/bin/env bash
cp /opt/n8n/studio-src/deploy/update.sh /tmp/studio-update.sh && exec bash /tmp/studio-update.sh
EOF
  chmod 755 /usr/local/bin/studio-update
  printf '[Unit]\nDescription=Студия «Без сказок»: обновление из GitHub\n[Service]\nType=oneshot\nExecStart=/usr/local/bin/studio-update\n' > /etc/systemd/system/studio-update.service
  printf '[Unit]\nDescription=Студия «Без сказок»: проверка обновлений каждые 2 минуты\n[Timer]\nOnBootSec=2min\nOnUnitActiveSec=2min\n[Install]\nWantedBy=timers.target\n' > /etc/systemd/system/studio-update.timer
  systemctl daemon-reload && systemctl enable --now studio-update.timer >/dev/null 2>&1
  [ -f "$W/s/host/crontab-root.txt" ] && crontab "$W/s/host/crontab-root.txt" 2>/dev/null || true
fi

step "11. Проверка (deploy/verify.sh)"
bash "$DIR/studio-src/deploy/verify.sh" --dir "$DIR" --manifest "$W/s/manifest.json" --workflows "$W/s/n8n/workflows.json" --db "$DBFILE" $([ "$STAND" = 1 ] && echo --stand) ${TLS:+--tls "$TLS"}
VR=$?
step "готово"
printf 'Всего: %d мин\n' $(( ($(date +%s) - T0) / 60 )) | tee -a "$DIR/restore-report.txt"
cat <<EOF

Осталось руками (по порядку, подробно — RUNBOOK.md, раздел «После скрипта»):
$(N=1; if [ "$N8N_WHOLE" != 1 ]; then echo " $N. n8n https://$NEWIP.sslip.io — СРАЗУ создать вход владельца; Settings → n8n API → новый ключ → в $DIR/studio.env (N8N_API_KEY) → docker compose up -d studio"; N=$((N+1)); fi
if [ "$OLDIP" != "$NEWIP" ]; then
echo " $N. Google Cloud (оба проекта) и приложение Meta: добавить новый адрес возврата — иначе заново войти в YouTube, Google и Meta не выйдет. Старые входы работают и так."; N=$((N+1))
echo " $N. Claude → коннектор Студии: новый адрес. Показать: cd $DIR && docker compose exec -T studio python -m app.cli mcp-url"; N=$((N+1)); fi
echo " $N. Старый сервер, если он ещё жив, — выключить: две студии сразу опубликуют выпуск дважды.")
Время по шагам — $DIR/restore-report.txt.
EOF
exit $VR
