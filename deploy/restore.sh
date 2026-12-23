#!/usr/bin/env bash
# Студия «Без сказок»: восстановление на ЧИСТОМ сервере из копий в Telegram или на Google Диске (Главный план 4.3, версия 2 от 22.12.2026).
# ⚠️ Целиком на чистом сервере ещё не проверен — это пункт 4.4: нет копии секретов (Б1) и негде было взять Docker.
# 22.12 по частям, без Docker, на настоящих копиях с Диска проверено: база (47 таблиц), Студия на ней, n8n 2.49.5 и все 43 процесса,
# Студия видит n8n, сервер монтажа запускается (docs/АВАРИЯ.md, «Что проверено»). Проверка нашла две ошибки шага 8 — исправлены.
#
# Нужны три файла из Telegram (чат с ботом конвейера) и пароль ключа копий:
#   bez-skazok-backup-key.age            — ключ копий (закреплён)
#   bez-skazok-secrets_ГГГГ-ММ-ДД.tar.gz.age — копия секретов (входы и процессы n8n, .env, studio.env, worker.env, ключ Google, compose, Caddyfile)
#   bez-skazok-db_ГГГГ-ММ-ДД.json.gz     — копия базы
#
# Запуск от root на чистой Ubuntu 24.04 (команды по одной даёт Claude):
#   git clone https://github.com/bobrovslavik1-hash/bez-skazok-studio.git /root/bz && \
#   bash /root/bz/deploy/restore.sh --key ключ.age --secrets копия.tar.gz.age --db база.json.gz [--ip НОВЫЙ_IP] [--stand]
#     --ip     новый адрес сервера (по умолчанию — первый адрес этой машины); домены станут <IP>.sslip.io, studio.<IP>…, media.<IP>…
#     --stand  пробный стенд (4.4): все процессы n8n выключены, сообщения Студии в Telegram не уходят, автообновление не ставится
#     --plain  копия секретов уже расшифрована (secrets.tar.gz) — тогда --key не нужен
#     --code ФАЙЛ  взять код не с GitHub, а из копии bez-skazok-code_ГГГГ-ММ-ДД.tar.gz (Google Диск) — если GitHub недоступен.
#              Сам restore.sh тогда тоже оттуда: tar -xzf bez-skazok-code_….tar.gz -C /root/bz
#     --dry ПАПКА  только открыть копию, сверить с manifest и разложить файлы в ПАПКУ с новым адресом (без Docker и пакетов) —
#              проверить копию на любом Linux; так же её проверяет тест restore_dry_check
# Пароль спрашивает программа age в окне сервера. В чат его не писать.
# Время каждого шага — в /opt/n8n/restore-report.txt. В конце — deploy/verify.sh.
set -uo pipefail
DIR=/opt/n8n
REPO=https://github.com/bobrovslavik1-hash/bez-skazok-studio.git
KEY="" SECRETS="" DBFILE="" NEWIP="" STAND=0 PLAIN=0 DRY="" CODE=""
while [ $# -gt 0 ]; do
  case "$1" in
    --key) KEY=$2; shift 2 ;; --secrets) SECRETS=$2; shift 2 ;; --db) DBFILE=$2; shift 2 ;; --ip) NEWIP=$2; shift 2 ;;
    --stand) STAND=1; shift ;; --plain) PLAIN=1; shift ;; --dry) DRY=$2; shift 2 ;; --code) CODE=$2; shift 2 ;;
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
[ -f "$SECRETS" ] || fail "Нет файла копии секретов (--secrets)"
[ -n "$DRY" ] || [ -f "$DBFILE" ] || fail "Нет файла копии базы (--db)"
[ "$PLAIN" = 1 ] || [ -f "$KEY" ] || fail "Нет файла ключа копий (--key)"
[ -z "$CODE" ] || [ -f "$CODE" ] || fail "Нет файла копии кода (--code)"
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
if [ -n "$DRY" ]; then
  [ "$PLAIN" = 1 ] || command -v age >/dev/null || fail "нет программы age (apt-get install age)"
else
export DEBIAN_FRONTEND=noninteractive
apt-get update -q >/dev/null && apt-get install -y -q docker.io docker-compose-v2 age git python3 curl >/dev/null || fail "apt-get не поставил пакеты"
systemctl enable --now docker >/dev/null 2>&1 || true
docker compose version >/dev/null 2>&1 || fail "нет docker compose"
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
N8N_VER=$(python3 -I -c "import json,sys;print(json.load(open(sys.argv[1])).get('n8n_version') or '')" "$W/s/manifest.json")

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
if [ "$STAND" = 1 ]; then  # стенд: Студия не пишет в Telegram
  sed -i 's/^OWNER_CHAT_ID=.*/OWNER_CHAT_ID=/' "$DIR/studio.env"
fi
if [ -n "$DRY" ]; then
  if [ -n "$CODE" ]; then step "4. Код из копии"; code_from_copy; fi
  step "готово (сухой прогон)"
  echo "Файлы копии разложены в $DIR, адрес заменён. Docker, база и n8n не трогались."
  exit 0
fi

if [ -n "$CODE" ]; then step "4. Код из копии"; code_from_copy
else step "4. Код с GitHub"; git clone -q "$REPO" "$DIR/studio-src" || fail "git clone не вышел (GitHub недоступен — запусти с --code копия_кода.tar.gz)"; fi
# shellcheck source=/dev/null
. "$DIR/.studio-state" 2>/dev/null
: "${PG_SERVICE:=postgres}" "${PG_USER:=bot}" "${PG_DB:=bot_memory}"

step "5. n8n той же версии (${N8N_VER:-как в compose})"
if [ -n "$N8N_VER" ]; then  # compose берёт :latest — кладём под этим именем ту версию, что была на старом сервере
  docker pull -q "docker.n8n.io/n8nio/n8n:$N8N_VER" >/dev/null && docker tag "docker.n8n.io/n8nio/n8n:$N8N_VER" docker.n8n.io/n8nio/n8n:latest ||
    echo "   ⚠️ версию $N8N_VER скачать не вышло — будет последняя"
fi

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
docker compose up -d n8n >/dev/null 2>&1 || fail "n8n не запустился"
for _ in $(seq 1 60); do docker compose exec -T n8n wget -qO- http://127.0.0.1:5678/healthz >/dev/null 2>&1 && break; sleep 3; done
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
# --- процессы Студии (23.12): входы вернулись из копии ключей Студии (шаг 7); чего-то нет — берём у восстановленного n8n. На стенде не включаем
if [ "${FLOWS_ON:-0}" -gt 0 ] && [ "$STAND" != 1 ]; then
  docker compose exec -T studio python -m app.flow.logins missing </dev/null 2>/dev/null | grep -qx 0 ||
    python3 -I "$DIR/studio-src/deploy/logins_move.py" --dir "$DIR" | sed 's/^/   /'
  echo "UPDATE studio_flow_state SET on_studio = TRUE, note = NULL WHERE note = 'восстановление';" |
    docker compose exec -T "$PG_SERVICE" psql -qtA -U "$PG_USER" -d "$PG_DB" >/dev/null 2>&1
  echo "   Студия снова ведёт процессов: $FLOWS_ON"
fi
# --- конец процессов Студии
docker compose restart n8n >/dev/null 2>&1

step "9. Всё остальное: сервер монтажа, Caddy, RSSHub"
docker compose up -d >/dev/null 2>&1 || fail "docker compose up не прошёл — пришли Claude: docker compose ps"
git -C "$DIR/studio-src" rev-parse HEAD:studio > "$DIR/.studio-deployed"
git -C "$DIR/studio-src" rev-parse HEAD:worker > "$DIR/.worker-deployed"

step "10. Автообновление из GitHub"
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
bash "$DIR/studio-src/deploy/verify.sh" --dir "$DIR" --manifest "$W/s/manifest.json" --workflows "$W/s/n8n/workflows.json" --db "$DBFILE"
VR=$?
step "готово"
printf 'Всего: %d мин\n' $(( ($(date +%s) - T0) / 60 )) | tee -a "$DIR/restore-report.txt"
cat <<EOF

Руками (по очереди, шаги даёт Claude):
 1. n8n https://$NEWIP.sslip.io — создать вход владельца; Settings → n8n API → новый ключ → вписать в $DIR/studio.env (N8N_API_KEY), потом:
    cd $DIR && docker compose up -d studio
 2. Новый адрес в Google Cloud (адреса возврата входа Google) и в приложении Meta — иначе входы YouTube/Google/Meta не продлятся.
 3. Claude → коннектор Студии: новый адрес https://studio.$NEWIP.sslip.io/mcp/<токен> (токен: docker compose exec -T studio python -m app.cli mcp-url).
 4. Пароль Студии (пароли в копию не входят): cd $DIR && docker compose exec -it studio python -m app.cli set-password
Время по шагам — $DIR/restore-report.txt.
EOF
exit $VR
