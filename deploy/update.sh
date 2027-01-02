#!/usr/bin/env bash
# Студия «Без сказок»: автообновление из GitHub. Запускает таймер studio-update.timer раз в 2 минуты.
# Что делает: забирает новую версию → обновляет настройки docker compose (если изменились и прошли проверку) →
# пересобирает Студию, если менялась папка studio/ → пересобирает сервер монтажа, если менялась папка worker/ и он свободен.
# Студию обновляет осторожно: не посреди публикации в Facebook/Threads, а если новая версия не ответила — возвращает прежнюю.
# Всё пишет в /opt/n8n/studio-update.log, о результате сообщает в Telegram через очередь Студии.
set -uo pipefail
DIR=/opt/n8n
SRC=$DIR/studio-src
STATE=$DIR/.studio-state
LOG=$DIR/studio-update.log
exec 9>/tmp/studio-update.lock
flock -n 9 || exit 0
[ -f "$LOG" ] && [ "$(stat -c %s "$LOG")" -gt 1048576 ] && tail -n 2000 "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"
log() { echo "$(date '+%F %T') $*" >> "$LOG"; }
# shellcheck source=/dev/null
[ -f "$STATE" ] && . "$STATE"
: "${WORKER_FROM_GIT:=0}" "${PG_SERVICE:=postgres}" "${PG_USER:=bot}" "${PG_DB:=bot_memory}" "${COMPOSE_BASE:=docker-compose.yml}" "${OVR:=docker-compose.override.yml}"
# Код на GitHub закрыт (02.01.2027, задача 103): сервер забирает его своим ключом «только чтение» (Deploy key), сам ключ создаёт ниже, перед git fetch.
# Чужой сервер по дороге код не подменит: номер коммита подписан Студией, поэтому новый адрес github.com запоминаем без вопросов.
: "${DEPLOY_KEY:=/root/.ssh/studio_deploy}" "${REPO_GH:=bobrovslavik1-hash/bez-skazok-studio}"
export GIT_SSH_COMMAND="ssh -i $DEPLOY_KEY -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new -o BatchMode=yes -o ConnectTimeout=15"
export GIT_TERMINAL_PROMPT=0
FETCH_FAILS=$DIR/.studio-fetch-fails
RB=$DIR/.reboot-pending   # отметка «перезагружаю после обновлений» (время в секундах)

# 25.12 (задача 84): в .env — ключ шифрования n8n и пароль базы, читать их должен только root (docker compose и так работает от root)
[ -f "$DIR/.env" ] && [ "$(stat -c %a "$DIR/.env")" != 600 ] && chmod 600 "$DIR/.env" && log ".env: права 600"

# в подоболочке: не меняет текущую папку вызывающего кода
notify() (
  cd "$DIR" && printf "INSERT INTO studio_outbox (text, kind) VALUES (:'t', 'deploy');\n" |
    docker compose exec -T "$PG_SERVICE" psql -q -U "$PG_USER" -d "$PG_DB" -v t="$1" >/dev/null 2>&1 || true
)

# ---------- после ночной перезагрузки (18.12, Главный план 4.5, «да» Алекса) ----------
# Контейнеры поднимаются сами (restart: unless-stopped). Запасной ход: docker compose start для тех, что не поднялись.
# Итог — studio_settings 'host:reboot'; не поднялось что-то — сообщение в Telegram. Всё поднялось — тихо, только в журнал.
if [ -f "$RB" ]; then
  RBT=$(cat "$RB" 2>/dev/null || echo 0); RBAGE=$(( $(date +%s) - ${RBT:-0} )); UPS=$(cut -d. -f1 /proc/uptime)
  if [ "$UPS" -lt "$RBAGE" ]; then
    for _ in $(seq 1 30); do docker info >/dev/null 2>&1 && break; sleep 4; done
    sleep 30
    ( cd "$DIR" && docker compose start >>"$LOG" 2>&1 ) || true
    sleep 30
    DOWN=$(cd "$DIR" && for s in $(docker compose config --services 2>/dev/null); do
      st=$(docker inspect -f '{{.State.Status}}' "$(docker compose ps -aq "$s" 2>/dev/null | head -n 1)" 2>/dev/null)
      [ "$st" = running ] || printf '%s ' "$s"; done)
    rm -f "$RB"
    printf "INSERT INTO studio_settings (workspace_id, key, value, updated_at) VALUES ('main', 'host:reboot', jsonb_build_object('at', now(), 'boot_s', :'u'::int, 'down', :'d'), now()) ON CONFLICT (workspace_id, key) DO UPDATE SET value = EXCLUDED.value, updated_at = now();\n" |
      ( cd "$DIR" && docker compose exec -T "$PG_SERVICE" psql -q -U "$PG_USER" -d "$PG_DB" -v u="$UPS" -v d="${DOWN% }" >/dev/null 2>&1 ) || true
    if [ -n "$DOWN" ]; then
      DOWN=${DOWN% }; log "после перезагрузки не поднялись: $DOWN"
      notify "🚨 После ночной перезагрузки сервера не поднялись: $DOWN. Claude посмотрит журнал обновлений."
    else
      log "перезагрузка после обновлений прошла, всё поднялось (загрузка $UPS с)"
    fi
  elif [ "$RBAGE" -gt 3600 ]; then
    rm -f "$RB"; log "перезагрузка не случилась за час — попробую следующей ночью"
  fi
fi

# ---------- хранилище (05.12): раз в час — что занимает Docker (образы, кэш сборки, тома, логи контейнеров) → Студия ----------
# Замер: пишет studio_settings 'host:storage' (Студия → MCP storage_report).
# Уборка (05.12, «да» Алекса): кэш сборки Docker (его оставляет каждое обновление Студии и сервера монтажа).
# 12.12 (пункт 4 разбора, «исправь, почему место не чистим»): раз в сутки и старше 2 дней (было раз в 7 дней и старше 3) —
# за неделю он дорастал до 6+ ГБ. 28.12 — старше суток: в день с пятью выкладками набиралось 12 ГБ. Контейнеры и тома (база, n8n, записи) не трогаются.
BC=$DIR/.builder-prune-at
if [ ! -f "$BC" ] || [ $(( $(date +%s) - $(stat -c %Y "$BC" 2>/dev/null || echo 0) )) -ge 86400 ]; then
  touch "$BC"
  R=$(docker builder prune -f --filter until=24h 2>>"$LOG" | tail -n 1)
  log "кэш сборки Docker старше суток убран: ${R:-нечего убирать}"
  # 28.12 (задача 96, «не забывай все удалять с диска старое»): образы без контейнеров — прежние n8n, postgres и caddy после закрепления версий (2,7 ГБ).
  # Пока лежит копия прошлой n8n (неделя, deploy/stack.py) — не трогаем: откату нужен прежний образ. Образы работающих и остановленных контейнеров команда не берёт.
  if [ -z "$(find "$DIR" -maxdepth 1 -type d -name 'backup-n8n-*' 2>/dev/null | head -n 1)" ]; then
    R=$(docker image prune -af --filter until=168h 2>>"$LOG" | tail -n 1)
    log "ненужные образы Docker убраны: ${R:-нечего убирать}"
  fi
fi
HS=$DIR/.host-storage-at
if [ ! -f "$HS" ] || [ $(( $(date +%s) - $(stat -c %Y "$HS" 2>/dev/null || echo 0) )) -ge 3600 ]; then
  touch "$HS"
  # 28.12 (задача 96): в день с шестью выкладками кэш сборки доходил до 13 ГБ и ждал суток. Сверх слоёв, что стоят в работающих образах, держим не больше 4 ГБ;
  # старое уходит первым, следующая сборка берёт apt и pip из готового образа, как раньше. Не понял ключ (другой Docker) — ничего не делаем.
  docker builder prune -f --max-used-space 4GB >/dev/null 2>&1 || true
  (
    cd "$DIR" || exit 0
    DF=$(df -B1 --output=size,used,avail / 2>/dev/null | tail -n 1 | awk '{printf "{\"total\":%s,\"used\":%s,\"free\":%s}", $1, $2, $3}')
    SYS=$(docker system df --format '{"type":"{{.Type}}","total":"{{.TotalCount}}","active":"{{.Active}}","size":"{{.Size}}","reclaimable":"{{.Reclaimable}}"}' 2>/dev/null | paste -sd, -)
    VOL=$(docker system df -v --format '{{range .Volumes}}{"name":"{{.Name}}","size":"{{.Size}}"},{{end}}' 2>/dev/null | sed 's/,$//')
    LOGS=$(docker ps -aq 2>/dev/null | xargs -r docker inspect -f '{{.Name}}|{{.LogPath}}' 2>/dev/null |
      while IFS='|' read -r n p; do printf '{"name":"%s","bytes":%s},' "${n#/}" "$(stat -c %s "$p" 2>/dev/null || echo 0)"; done | sed 's/,$//')
    DANG=$(docker images -f dangling=true -q 2>/dev/null | wc -l)
    BCA=$(date -u -d "@$(stat -c %Y "$BC" 2>/dev/null || echo 0)" +%FT%TZ 2>/dev/null)
    J=$(printf '{"at":"%s","disk":%s,"docker":[%s],"volumes":[%s],"logs":[%s],"dangling_images":%s,"builder_prune_at":"%s"}' \
      "$(date -u +%FT%TZ)" "${DF:-null}" "$SYS" "$VOL" "$LOGS" "${DANG:-0}" "$BCA")
    printf "INSERT INTO studio_settings (workspace_id, key, value, updated_at) VALUES ('main', 'host:storage', :'v'::jsonb, now()) ON CONFLICT (workspace_id, key) DO UPDATE SET value = EXCLUDED.value, updated_at = now();\n" |
      docker compose exec -T "$PG_SERVICE" psql -q -U "$PG_USER" -d "$PG_DB" -v v="$J" >/dev/null 2>>"$LOG" || log "хранилище: отчёт не записался"
  ) || true
fi
# ---------- опись сервера (18.12, Главный план 4.1): только чтение → Студия ----------
# deploy/inventory.py: контейнеры, образы, тома, папки, порты, cron и службы, имена переменных (без значений), Caddy, версии.
# На сервере ничего не меняет. Пишет studio_settings 'host:inventory' (Студия → MCP server_inventory, docs/АРХИТЕКТУРА.md).
# Раз в 6 часов и сразу, когда скрипт описи поменялся. Отдельный процесс, предел 4 минуты, без замка обновлений (9>&-):
# сбой или зависание описи обновлениям не мешает.
HI=$DIR/.host-inventory-at
if [ -f "$SRC/deploy/inventory.py" ]; then
  HIS=$(sha256sum "$SRC/deploy/inventory.py" 2>/dev/null | cut -c1-16)
  if [ "$HIS" != "$(cat "$HI" 2>/dev/null)" ] || [ $(( $(date +%s) - $(stat -c %Y "$HI" 2>/dev/null || echo 0) )) -ge 21600 ]; then
    echo "$HIS" > "$HI"
    if command -v python3 >/dev/null 2>&1; then
      cp "$SRC/deploy/inventory.py" /tmp/studio-inventory.py &&
        ( cd "$DIR" && timeout 240 python3 -I /tmp/studio-inventory.py --dir "$DIR" --pg "$PG_SERVICE" --pg-user "$PG_USER" --pg-db "$PG_DB" \
            --compose-base "$COMPOSE_BASE" --override "$OVR" >>"$LOG" 2>&1 9>&- ) || log "опись сервера: не получилась (код $?)"
    else
      log "опись сервера: на сервере нет python3"
      printf "INSERT INTO studio_settings (workspace_id, key, value, updated_at) VALUES ('main', 'host:inventory', '{\"error\": \"на сервере нет python3\"}'::jsonb, now()) ON CONFLICT (workspace_id, key) DO UPDATE SET value = EXCLUDED.value, updated_at = now();\n" |
        ( cd "$DIR" && docker compose exec -T "$PG_SERVICE" psql -q -U "$PG_USER" -d "$PG_DB" >/dev/null 2>>"$LOG" ) || true
    fi
  fi
fi
# ---------- копии секретов и процессов n8n (18.12, Главный план 4.2) ----------
# deploy/hostbackup.py: n8n export процессов и входов + архив .env, studio.env, worker.env, ключ Google, compose, Caddyfile →
# Студия (шифрует ключом копий, хранит 3 дня; в Telegram шлёт процесс n8n «💾 Копия процессов и секретов»).
# Раз в сутки в 03:00–03:59 по времени сервера и сразу, когда скрипт поменялся. Не во время монтажа или публикации.
# Отдельный процесс, предел 10 минут, без замка обновлений (9>&-): сбой копии обновлениям не мешает.
HB=$DIR/.host-backup-at
if [ -f "$SRC/deploy/hostbackup.py" ] && command -v python3 >/dev/null 2>&1; then
  HBS=$(sha256sum "$SRC/deploy/hostbackup.py" 2>/dev/null | cut -c1-16)
  HBDUE=""
  [ "$HBS" != "$(cat "$HB" 2>/dev/null)" ] && HBDUE=1
  # 26.12 (задача 90): было «прошло 20 часов» — после дневного запуска (скрипт поменялся) ночь пропускалась, и утром приходила тревога «копии нет больше 30 ч»
  [ "$(date +%H)" = 03 ] && [ $(( $(date +%s) - $(stat -c %Y "$HB" 2>/dev/null || echo 0) )) -ge 7200 ] && HBDUE=1
  # 25.12 (задача 84): «сделать копию сейчас» — Студия, когда создан ключ копий, и кнопка. Просьбу снимаем в начале: не вышло — не повторяем по кругу
  HBMAN=""
  HBW=$(printf "SELECT count(*) FROM studio_settings WHERE key = 'backup:want';\n" |
    ( cd "$DIR" && docker compose exec -T "$PG_SERVICE" psql -tA -U "$PG_USER" -d "$PG_DB" 2>/dev/null ) | tr -d '[:space:]')
  [ -n "$HBW" ] && [ "$HBW" != 0 ] && HBDUE=1 && HBMAN=--manual
  if [ -n "$HBDUE" ]; then
    HBBUSY=$(printf "SELECT count(*) FROM k_episodes WHERE status IN ('recording', 'rendering', 'publishing') AND updated_at > now() - interval '2 hours';\n" |
      ( cd "$DIR" && docker compose exec -T "$PG_SERVICE" psql -tA -U "$PG_USER" -d "$PG_DB" 2>/dev/null ) | tr -d '[:space:]')
    # Студия ещё старая (без app.hostbackup) — ждём, отметку не ставим
    if [ "${HBBUSY:-1}" = 0 ] && ( cd "$DIR" && docker compose exec -T studio python -c "import app.hostbackup, pyrage; from app.vault import dump" >/dev/null 2>&1 ); then
      echo "$HBS" > "$HB"
      [ -n "$HBMAN" ] && printf "DELETE FROM studio_settings WHERE key = 'backup:want';\n" |
        ( cd "$DIR" && docker compose exec -T "$PG_SERVICE" psql -q -U "$PG_USER" -d "$PG_DB" >/dev/null 2>>"$LOG" )
      cp "$SRC/deploy/hostbackup.py" /tmp/studio-hostbackup.py &&
        ( cd "$DIR" && timeout 600 python3 -I /tmp/studio-hostbackup.py --dir "$DIR" $HBMAN >>"$LOG" 2>&1 9>&- ) || log "копии хоста: не получились (код $?)"
    fi
  fi
fi
# ---------- входы сервисов: n8n → Студия (23.12, задача 80, уход от n8n) ----------
# Только когда Алекс нажал в Студии «Процессы» → «Перенести входы из n8n» (отметка flow:logins_want). deploy/logins_move.py: n8n
# расшифровывает входы у себя в памяти → труба → Студия шифрует своим ключом. На диск и в этот журнал значения не попадают.
if [ -f "$SRC/deploy/logins_move.py" ] && command -v python3 >/dev/null 2>&1; then
  LW=$(printf "SELECT count(*) FROM studio_settings WHERE key = 'flow:logins_want';\n" |
    ( cd "$DIR" && docker compose exec -T "$PG_SERVICE" psql -tA -U "$PG_USER" -d "$PG_DB" 2>/dev/null ) | tr -d '[:space:]')
  if [ -n "$LW" ] && [ "$LW" != 0 ]; then
    cp "$SRC/deploy/logins_move.py" /tmp/studio-logins-move.py &&
      ( cd "$DIR" && timeout 600 python3 -I /tmp/studio-logins-move.py --dir "$DIR" >>"$LOG" 2>&1 9>&- ) || log "входы сервисов: не перенеслись (код $?)"
  fi
fi
# ---------- защита от подбора пароля SSH (18.12, Главный план 4.5, «да» Алекса) ----------
# fail2ban: 6 неверных паролей за 10 минут с одного адреса — бан этого адреса на 30 минут (только SSH; сайт и n8n не трогает).
# Один раз; не вышло — до 5 попыток (каждые 2 мин), потом одно сообщение. Готово — отметка .host-security-v1, опись обновляется.
SEC=$DIR/.host-security-v1
if [ ! -f "$SEC" ]; then
  SECBUSY=$(printf "SELECT count(*) FROM k_episodes WHERE status IN ('recording', 'rendering', 'publishing', 'publish_requested') AND updated_at > now() - interval '3 hours';\n" |
    ( cd "$DIR" && docker compose exec -T "$PG_SERVICE" psql -tA -U "$PG_USER" -d "$PG_DB" 2>/dev/null ) | tr -d '[:space:]')
  if systemctl is-active -q fail2ban 2>/dev/null && [ -f /etc/fail2ban/jail.d/studio-sshd.local ]; then
    touch "$SEC"
  elif [ "${SECBUSY:-1}" != 0 ]; then
    :   # идёт монтаж или публикация — ставим потом (не считается попыткой)
  else
    SECN=$(( $(cat "$DIR/.host-security-tries" 2>/dev/null || echo 0) + 1 )); echo "$SECN" > "$DIR/.host-security-tries"
    if [ "$SECN" -le 5 ]; then
      [ "$SECN" -ge 2 ] && NEEDRESTART_SUSPEND=1 DEBIAN_FRONTEND=noninteractive timeout 240 apt-get -q -o DPkg::Lock::Timeout=120 update >>"$LOG" 2>&1
      # NEEDRESTART_SUSPEND: установка не перезапускает другие службы (Docker с контейнерами остаётся как есть)
      if NEEDRESTART_SUSPEND=1 DEBIAN_FRONTEND=noninteractive timeout 300 apt-get install -y -q -o DPkg::Lock::Timeout=120 fail2ban python3-systemd >>"$LOG" 2>&1; then
        mkdir -p /etc/fail2ban/jail.d
        printf '# Студия «Без сказок» (18.12, Главный план 4.5): защита SSH от подбора пароля\n[sshd]\nenabled = true\nbackend = systemd\nmaxretry = 6\nfindtime = 10m\nbantime = 30m\nignoreip = 127.0.0.1/8 ::1\n' \
          > /etc/fail2ban/jail.d/studio-sshd.local
        systemctl enable fail2ban >>"$LOG" 2>&1; systemctl restart fail2ban >>"$LOG" 2>&1; sleep 5
        if systemctl is-active -q fail2ban && fail2ban-client status sshd >/dev/null 2>&1; then
          touch "$SEC"; rm -f "$DIR/.host-security-tries" "$DIR/.host-inventory-at"
          log "fail2ban включён: SSH — 6 неверных паролей за 10 мин, бан адреса на 30 мин"
        else
          log "fail2ban поставлен, но не запустился (попытка $SECN из 5): $(systemctl status fail2ban --no-pager 2>&1 | tail -n 3 | tr '\n' ' ')"
        fi
      else
        log "fail2ban: apt-get не прошёл (попытка $SECN из 5)"
      fi
      [ "$SECN" -eq 5 ] && [ ! -f "$SEC" ] && notify "⚠️ Не получилось включить защиту сервера от подбора пароля (fail2ban). Claude посмотрит журнал обновлений."
    fi
  fi
fi
# ---------- защита сервера, версия 2 (18.12, задача 62, Алекс: «максимум защиты, бесплатно, без моих действий») ----------
# 1) fail2ban строже: 5 неверных паролей за час — бан на час, у повторщиков бан растёт вдвое до недели; «рецидив» (3 бана за сутки) —
#    бан на неделю на все порты. 2) SSH: 3 попытки за соединение, 30 с на вход, без X11, отваливание мёртвых соединений.
#    Вход по паролю и root НЕ трогаем: SSH-ключа у Алекса пока нет — иначе можно остаться без доступа (есть ещё консоль провайдера).
# Перед правкой — отметка для сторожа (.security-expected), после — проверка: sshd -t, fail2ban-client status. Не вышло — откат.
SEC2=$DIR/.host-security-v2
if [ -f "$SEC" ] && [ ! -f "$SEC2" ]; then
  printf '/etc/ssh/sshd_config.d/\n' >> "$DIR/.security-expected"
  SSHD_DROP=/etc/ssh/sshd_config.d/00-studio-hardening.conf
  printf '# Студия «Без сказок» (18.12, задача 62): защита входа по SSH. Пароль и root не трогаем (SSH-ключа у Алекса пока нет).\nMaxAuthTries 3\nLoginGraceTime 30\nMaxStartups 10:30:60\nX11Forwarding no\nPermitEmptyPasswords no\nClientAliveInterval 300\nClientAliveCountMax 2\n' > "$SSHD_DROP"
  mkdir -p /run/sshd   # Ubuntu 24.04 создаёт её, только когда кто-то подключён; без неё sshd -t падает (репетиция 25.12)
  if sshd -t >>"$LOG" 2>&1; then
    systemctl reload ssh >>"$LOG" 2>&1 || systemctl reload sshd >>"$LOG" 2>&1 || true
    log "SSH: 3 попытки на соединение, 30 с на вход, без X11 (00-studio-hardening.conf)"
  else
    rm -f "$SSHD_DROP"; log "SSH: проверка настроек не прошла — убрал свой файл, всё как было"
  fi
  F2B=/etc/fail2ban/jail.d/studio-sshd.local
  cp -a "$F2B" "$F2B.v1" 2>/dev/null
  printf '# Студия «Без сказок» (18.12, задача 62): защита SSH от подбора пароля, версия 2\n[DEFAULT]\nbantime.increment = true\nbantime.factor = 2\nbantime.maxtime = 1w\n\n[sshd]\nenabled = true\nbackend = systemd\nmaxretry = 5\nfindtime = 1h\nbantime = 1h\nignoreip = 127.0.0.1/8 ::1\n\n[recidive]\nenabled = true\nbackend = polling\nlogpath = /var/log/fail2ban.log\nbanaction = %%(banaction_allports)s\nbantime = 1w\nfindtime = 1d\nmaxretry = 3\n' > "$F2B"
  fail2ban-client reload >>"$LOG" 2>&1; sleep 3
  if fail2ban-client status sshd >/dev/null 2>&1; then
    if ! fail2ban-client status recidive >/dev/null 2>&1; then   # «рецидив» не завёлся — без него
      sed -i '/^\[recidive\]/,$d' "$F2B"; fail2ban-client reload >>"$LOG" 2>&1; sleep 2
      log "fail2ban: «рецидив» не завёлся — оставил только SSH"
    fi
    touch "$SEC2"; rm -f "$DIR/.host-inventory-at"
    log "fail2ban v2: 5 неверных за час — бан на час, у повторщиков вдвое дольше до недели; рецидив — неделя на все порты"
  else
    [ -f "$F2B.v1" ] && cp -a "$F2B.v1" "$F2B"; fail2ban-client reload >>"$LOG" 2>&1
    log "fail2ban v2 не завёлся — вернул прежние настройки"
    touch "$SEC2"
  fi
fi
# ---------- файервол ufw (18.12, задача 62) ----------
# Снаружи — только 22 (SSH), 80 и 443 (сайты). Всё остальное входящее закрыто (сейчас больше ничего и не слушает — это защита
# на будущее). Docker сам открывает свои 80/443. После включения — самопроверка: контейнеры выходят в интернет, Студия видит n8n,
# сайт открывается снаружи. Хоть что-то не так — файервол сразу выключается, сообщение в Telegram. Не во время монтажа.
FW=$DIR/.host-firewall-v1
if [ -f "$SEC2" ] && [ ! -f "$FW" ] && command -v ufw >/dev/null 2>&1; then
  FWBUSY=$(printf "SELECT count(*) FROM k_episodes WHERE status IN ('recording', 'rendering', 'publishing', 'publish_requested', 'redo') AND updated_at > now() - interval '3 hours';\n" |
    ( cd "$DIR" && docker compose exec -T "$PG_SERVICE" psql -tA -U "$PG_USER" -d "$PG_DB" 2>/dev/null ) | tr -d '[:space:]')
  if [ "${FWBUSY:-1}" = 0 ]; then
    touch "$FW"
    FWHOST=$(grep -oE '[a-z0-9.-]+\.sslip\.io' "$DIR/Caddyfile" 2>/dev/null | grep -vE '^(media|studio)\.' | head -1)
    ufw default deny incoming >>"$LOG" 2>&1; ufw default allow outgoing >>"$LOG" 2>&1
    ufw allow 22/tcp comment 'SSH' >>"$LOG" 2>&1; ufw allow 80/tcp comment 'web' >>"$LOG" 2>&1; ufw allow 443/tcp comment 'web' >>"$LOG" 2>&1
    ufw --force enable >>"$LOG" 2>&1; sleep 5
    FWOK=1; FWWHY=""
    # связь есть, если ответили хоть чем-то: у GitHub свой лимит запросов, и отказ 403 — тоже ответ (репетиция 25.12). Три попытки
    net() { ( cd "$DIR" && docker compose exec -T "$1" python -c '
import sys, urllib.error, urllib.request
for n in range(3):
    try:
        urllib.request.urlopen(sys.argv[1], timeout=15)
    except urllib.error.HTTPError:
        pass
    except OSError:
        continue
    sys.exit(0)
sys.exit(1)' "$2" ) </dev/null >/dev/null 2>&1; }
    net studio https://api.github.com || { FWOK=0; FWWHY="$FWWHY Студия не выходит в интернет;"; }
    net studio http://n8n:5678/healthz || { FWOK=0; FWWHY="$FWWHY Студия не видит n8n;"; }
    net worker https://www.googleapis.com/discovery/v1/apis || { FWOK=0; FWWHY="$FWWHY сервер монтажа не выходит в интернет;"; }
    [ -n "$FWHOST" ] && { curl -fsS -m 20 "https://studio.$FWHOST/api/health" >/dev/null 2>&1 || { FWOK=0; FWWHY="$FWWHY Студия не открывается снаружи;"; }; }
    ss -H -ltn 2>/dev/null | grep ':22 ' >/dev/null || { FWOK=0; FWWHY="$FWWHY SSH не слушает;"; }
    if [ "$FWOK" = 1 ]; then
      rm -f "$DIR/.host-inventory-at"; log "файервол ufw включён: снаружи только 22, 80, 443; самопроверка прошла"
    else
      ufw --force disable >>"$LOG" 2>&1
      FWN=$(( $(cat "$FW.failed" 2>/dev/null || echo 0) + 1 )); echo "$FWN" > "$FW.failed"
      log "файервол: самопроверка не прошла ($FWWHY) — выключил, всё как было (попытка $FWN из 3)"
      [ "$FWN" -lt 3 ] && rm -f "$FW"   # сеть могла моргнуть — попробуем ещё
      [ "$FWN" -ge 3 ] && notify "⚠️ Файервол на сервере включился, но самопроверка не прошла ($FWWHY) — сразу выключил, всё работает как раньше. Claude посмотрит."
    fi
  fi
fi
# ---------- SSH только по ключу (25.12, задача 84, «да» Алекса) ----------
# deploy/ssh_keys.py: открытые ключи из deploy/ssh/authorized_keys → root; пароль выключается сам, но только после первого удачного входа
# ключом — остаться без доступа нельзя. Нет ключей в файле — ничего не делает. Раз в 5 минут и сразу, когда файл ключей поменялся.
SK=$DIR/.ssh-keys-at; KF=$SRC/deploy/ssh/authorized_keys
if [ -f "$SRC/deploy/ssh_keys.py" ] && [ -f "$KF" ] && command -v python3 >/dev/null 2>&1; then
  SKS=$(cat "$SRC/deploy/ssh_keys.py" "$KF" | sha256sum | cut -c1-16)
  if [ "$SKS" != "$(cat "$SK" 2>/dev/null)" ] || [ $(( $(date +%s) - $(stat -c %Y "$SK" 2>/dev/null || echo 0) )) -ge 290 ]; then
    echo "$SKS" > "$SK"
    cp "$SRC/deploy/ssh_keys.py" /tmp/studio-ssh-keys.py &&
      timeout 180 python3 -I /tmp/studio-ssh-keys.py --dir "$DIR" --keys "$KF" 2>>"$LOG" 9>&- |
      while IFS= read -r L; do
        case "$L" in
          LOG:*) log "${L#LOG:}" ;;
          SAY:*) notify "$(printf '%b' "${L#SAY:}")" </dev/null ;;
          STATE:*) printf "INSERT INTO studio_settings (workspace_id, key, value, updated_at) VALUES ('main', 'host:ssh', :'v'::jsonb, now()) ON CONFLICT (workspace_id, key) DO UPDATE SET value = EXCLUDED.value, updated_at = now();\n" |
            ( cd "$DIR" && docker compose exec -T "$PG_SERVICE" psql -q -U "$PG_USER" -d "$PG_DB" -v v="${L#STATE:}" >/dev/null 2>>"$LOG" ) ;;
        esac
      done
  fi
fi
# ---------- сторож сервера (18.12, задача 62): раз в 5 минут, только чтение; в Telegram — только важное ----------
SW=$DIR/.security-watch-at
if [ -f "$SRC/deploy/security_watch.py" ] && command -v python3 >/dev/null 2>&1; then
  SWS=$(sha256sum "$SRC/deploy/security_watch.py" 2>/dev/null | cut -c1-16)
  if [ "$SWS" != "$(cat "$SW" 2>/dev/null)" ] || [ $(( $(date +%s) - $(stat -c %Y "$SW" 2>/dev/null || echo 0) )) -ge 290 ]; then
    echo "$SWS" > "$SW"
    cp "$SRC/deploy/security_watch.py" /tmp/studio-security-watch.py &&
      ( cd "$DIR" && timeout 120 python3 -I /tmp/studio-security-watch.py --dir "$DIR" --pg "$PG_SERVICE" --pg-user "$PG_USER" --pg-db "$PG_DB" >>"$LOG" 2>&1 9>&- ) ||
      log "сторож: не отработал (код $?)"
  fi
fi
# ---------- перезагрузка после обновлений (18.12, Главный план 4.5, «да» Алекса) ----------
# Система просит перезагрузку (новое ядро) → ночью 04:20–04:39 по времени сервера (05:20–05:39 по Софии), только если
# не идёт монтаж, публикация или запись и сервер монтажа свободен. Простой 2–3 минуты. Проверка после — в начале этого файла.
# Не чаще раза в сутки (.reboot-last) — защита от перезагрузок по кругу.
if [ -f /var/run/reboot-required ] && [ ! -f "$RB" ] && [ "$(date +%-H)" = 4 ] && [ "$(date +%-M)" -ge 20 ] && [ "$(date +%-M)" -lt 40 ] &&
   [ $(( $(date +%s) - $(stat -c %Y "$DIR/.reboot-last" 2>/dev/null || echo 0) )) -ge 72000 ]; then
  RBBUSY=$(printf "SELECT count(*) FROM k_episodes WHERE status IN ('recording', 'rendering', 'publishing', 'publish_requested', 'redo') AND updated_at > now() - interval '3 hours';\n" |
    ( cd "$DIR" && docker compose exec -T "$PG_SERVICE" psql -tA -U "$PG_USER" -d "$PG_DB" 2>/dev/null ) | tr -d '[:space:]')
  RBJOBS=$( cd "$DIR" && docker compose exec -T worker python -c "import json,urllib.request;print(json.load(urllib.request.urlopen('http://127.0.0.1:8080/health',timeout=5)).get('jobs_running',0))" 2>/dev/null | tr -d '[:space:]')
  if [ "${RBBUSY:-1}" = 0 ] && [ "${RBJOBS:-1}" = 0 ]; then
    date +%s > "$RB"; touch "$DIR/.reboot-last"
    log "перезагрузка после обновлений: $(cat /var/run/reboot-required.pkgs 2>/dev/null | tr '\n' ' ' | head -c 200)"
    sync; systemctl reboot; exit 0
  else
    log "перезагрузка отложена: идёт монтаж или публикация (выпусков в работе ${RBBUSY:-?}, задач монтажа ${RBJOBS:-?})"
  fi
fi
# ---------- код с GitHub по своему ключу (02.01.2027, задача 103, Алекс: «закрой код, чтобы никто не видел») ----------
# Ключ «только чтение» сервер создаёт сам; открытую половину видно в Студии (Настройки → «🚀 Выкладка») и в deploy_tool — её Алекс один раз вставляет
# в GitHub: Settings → Deploy keys. Пока GitHub ключ не принял, код берётся как раньше, без ключа. Принял — дальше только по ключу, и код можно
# закрывать. Три пути по очереди: ssh — github.com:22, ssh443 — тот же ключ через порт 443 (22-й закрыт у провайдера), open — без ключа.
# Заодно забираем метки проверок refs/ci/* (их кладут tests.yml и worker.yml): у закрытого кода Студия не может спросить GitHub без ключа доступа.
if [ ! -s "$DEPLOY_KEY" ] && command -v ssh-keygen >/dev/null 2>&1; then
  mkdir -p "$(dirname "$DEPLOY_KEY")" && chmod 700 "$(dirname "$DEPLOY_KEY")" &&
    ssh-keygen -q -t ed25519 -N '' -C bez-skazok-server -f "$DEPLOY_KEY" </dev/null >>"$LOG" 2>&1 && log "создан ключ сервера к коду на GitHub (только чтение)"
fi
cd "$SRC" || exit 0
WAYF=$DIR/.git-way; WAY=$(cat "$WAYF" 2>/dev/null || echo open); KT=$DIR/.git-key-try; AT=$(date -u +%FT%T+00:00); ERR=/tmp/studio-git-fetch.err
way_url() { case "$1" in ssh) echo "git@github.com:$REPO_GH.git" ;; ssh443) echo "ssh://git@ssh.github.com:443/$REPO_GH.git" ;; *) git remote get-url origin ;; esac; }
take() { timeout 180 git fetch -q --prune "$(way_url "$1")" '+refs/heads/main:refs/remotes/origin/main' '+refs/ci/*:refs/ci/*' 2>"$ERR"; }
TRY=open
if [ -s "$DEPLOY_KEY" ] && command -v ssh >/dev/null 2>&1; then
  if [ "$WAY" != open ]; then TRY="$WAY ssh ssh443 open"
  elif [ $(( $(date +%s) - $(stat -c %Y "$KT" 2>/dev/null || echo 0) )) -ge 230 ]; then touch "$KT"; TRY="ssh ssh443 open"; fi   # ключ ещё не вставили — спрашиваем раз в 4 минуты
fi
GOT=""
for w in $TRY; do take "$w" && { GOT=$w; break; }; done
if [ -z "$GOT" ]; then
  n=$(( $(cat "$FETCH_FAILS" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$FETCH_FAILS"
  log "git fetch: не получилось ($n подряд): $(tail -n 1 "$ERR" 2>/dev/null | cut -c1-200)"
  # 15 неудач подряд ≈ 30 минут: один раз сообщаем, дальше молчим до восстановления
  [ "$n" -eq 15 ] && notify "⚠️ Студия: уже 30 минут не получается забрать обновления с GitHub. Работает прежняя версия, выпускам это не мешает. Напиши Claude «сервер не берёт код с GitHub»."
  exit 0
fi
if [ -f "$FETCH_FAILS" ]; then
  [ "$(cat "$FETCH_FAILS" 2>/dev/null || echo 0)" -ge 15 ] && notify "✅ Студия: связь с GitHub восстановлена, обновления снова приходят."
  rm -f "$FETCH_FAILS"
fi
if [ "$GOT" != "$WAY" ]; then
  echo "$GOT" > "$WAYF"; log "код с GitHub: путь $WAY → $GOT"
  [ "$WAY" = open ] && notify "🔑 GitHub принял ключ сервера: обновления теперь приходят по нему. Код можно закрывать."
  WAY=$GOT
fi
# Открыт ли код всем: спрашиваем без ключа. Пока открыт — каждый раз (закрыли — сразу видно), закрыт — раз в час (вдруг снова открыли).
OPF=$DIR/.git-open; OP=$(cat "$OPF" 2>/dev/null)
if [ "$OP" != 0 ] || [ $(( $(date +%s) - $(stat -c %Y "$OPF" 2>/dev/null || echo 0) )) -ge 3600 ]; then
  if [ "$WAY" = open ] || timeout 30 git ls-remote -q "$(way_url open)" HEAD >/dev/null 2>"$ERR"; then N=1
  elif grep -qiE 'not found|username|authentication|does not appear|доступ|не найден|не является' "$ERR" 2>/dev/null; then N=0; else N=$OP; fi   # сеть моргнула — не вывод
  [ "$OP" = 1 ] && [ "$N" = 0 ] && log "код на GitHub закрыт" && notify "🔒 Код Студии на GitHub закрыт: без твоего входа его больше никто не откроет. Сервер обновляется по своему ключу."
  [ "$OP" = 0 ] && [ "$N" = 1 ] && log "код на GitHub снова открыт" && notify "⚠️ Код Студии на GitHub снова открыт всем. Если открывал не ты — смени пароль GitHub и напиши Claude «чужой в GitHub»."
  echo "$N" > "$OPF"; OP=$N
fi
# что в main и чем кончились проверки — Студии: сам список только когда поменялся, время — каждый раз
RJ=$(python3 -I "$SRC/deploy/repo_state.py" --src "$SRC" --way "$WAY" --open "$OP" --key "$DEPLOY_KEY.pub" 2>>"$LOG")
if [ -n "$RJ" ]; then
  RH=$(printf %s "$RJ" | sha256sum | cut -c1-16)
  if [ "$RH" = "$(cat "$DIR/.git-repo-state" 2>/dev/null)" ] ||
    { printf "INSERT INTO studio_settings (workspace_id, key, value, updated_at) VALUES ('main', 'deploy:repo', :'v'::jsonb, now()) ON CONFLICT (workspace_id, key) DO UPDATE SET value = EXCLUDED.value, updated_at = now();\n" |
      ( cd "$DIR" && docker compose exec -T "$PG_SERVICE" psql -q -U "$PG_USER" -d "$PG_DB" -v ON_ERROR_STOP=1 -v v="$RJ" >/dev/null 2>>"$LOG" ) && echo "$RH" > "$DIR/.git-repo-state"; }; then
    printf "INSERT INTO studio_settings (workspace_id, key, value, updated_at) VALUES ('main', 'deploy:seen', jsonb_build_object('at', :'v'), now()) ON CONFLICT (workspace_id, key) DO UPDATE SET value = EXCLUDED.value, updated_at = now();\n" |
      ( cd "$DIR" && docker compose exec -T "$PG_SERVICE" psql -q -U "$PG_USER" -d "$PG_DB" -v v="$AT" >/dev/null 2>>"$LOG" ) || true
  fi
fi
# ---------- подпись (25.12, задача 84, «да» Алекса): сервер берёт с GitHub только подписанный код ----------
# Подпись ставит Студия (studio/app/release.py) на номер коммита, когда его тесты зелёные; проверяет deploy/signed.py — из кода, который уже
# работает, а не из нового. Папки studio, worker и deploy те же до байта (правка документов) — подпись не нужна: запускать в них нечего.
# Подписан не последний коммит — берём подписанный. Подписан откат — стоим на нём, пока не подпишут новый код. Студия лежит, а выложить надо —
# полный номер коммита в /opt/n8n/.deploy-allow (от root): он главнее подписи, которая была до него.
# Включается сама с первой настоящей подписи (.deploy-signed): до неё сервер берёт main, как раньше, — иначе неудачная первая выкладка заперла бы дверь.
DW=$DIR/.deploy-waiting; SG=$DIR/.deploy-signed
NOW_C=$(git rev-parse HEAD); MAIN_C=$(git rev-parse origin/main); TARGET=""; HOW=""
same_code() { local t; for t in studio worker deploy; do [ "$(git rev-parse -q --verify "$1:$t")" = "$(git rev-parse -q --verify "HEAD:$t")" ] || return 1; done; }
in_main() { [ -n "$1" ] && git merge-base --is-ancestor "$1" origin/main 2>/dev/null; }
PMT=$(printf "SELECT coalesce((SELECT value::text FROM studio_settings WHERE workspace_id = 'main' AND key = 'deploy:permit'), '-');\n" |
  ( cd "$DIR" && docker compose exec -T "$PG_SERVICE" psql -tA -U "$PG_USER" -d "$PG_DB" 2>/dev/null ))
SIGNED=$(python3 -I "$SRC/deploy/signed.py" check --env "$DIR/studio.env" 2>/dev/null <<<"$PMT")
[ -n "$SIGNED" ] && [ ! -f "$SG" ] && touch "$SG" && log "подпись работает — дальше сервер берёт с GitHub только подписанный код"
[ -n "$SIGNED" ] && [ "$SIGNED" = "$(cat "$DIR/.deploy-skip" 2>/dev/null)" ] && SIGNED=""
P=""; MODE=""; read -r P MODE _ <<<"$SIGNED"
if [ "$MODE" = rollback ] && in_main "$P"; then
  [ "$P" != "$NOW_C" ] && TARGET=$P && HOW="откат, подписан"
elif [ "$NOW_C" != "$MAIN_C" ]; then
  if git merge-base --is-ancestor HEAD origin/main && same_code origin/main; then TARGET=$MAIN_C; HOW="только документы"
  elif [ "$P" != "$NOW_C" ] && in_main "$P" && { git merge-base --is-ancestor HEAD "$P" || ! in_main "$NOW_C"; }; then TARGET=$P; HOW="подписан"   # второе — код был из копии
  elif [ "$PMT" = - ] && [ ! -f "$SG" ]; then TARGET=$MAIN_C; HOW="подпись ещё ни разу не ставили"; fi   # база не ответила — это не «-»
fi
A=$(tr -d '[:space:]' < "$DIR/.deploy-allow" 2>/dev/null)
if [ -n "$A" ]; then
  if in_main "$A"; then TARGET=$A; HOW="разрешён на сервере (.deploy-allow)"; echo "$SIGNED" > "$DIR/.deploy-skip"
  else log ".deploy-allow: коммита «${A:0:12}» нет в main — не взял"; fi
  rm -f "$DIR/.deploy-allow"
fi
if [ -n "$TARGET" ] && [ "$TARGET" != "$NOW_C" ]; then
  git reset -q --hard "$TARGET" && log "код обновлён до $(git rev-parse --short HEAD) ($HOW)"
fi
# что ждёт подписи — Студии (Настройки → «🚀 Выкладка», MCP): только когда поменялось
WAITS=0; [ "$(git rev-parse HEAD)" != "$MAIN_C" ] && WAITS=1
DR="$(git rev-parse HEAD) $MAIN_C $WAITS"
if [ "$DR" != "$(cat "$DW" 2>/dev/null)" ]; then
  echo "$DR" > "$DW"
  [ "$WAITS" = 1 ] && log "работает $(git rev-parse --short HEAD), в main — $(git rev-parse --short origin/main): $([ "$MODE" = rollback ] && echo "откат" || echo "жду подписи")"
  DJ=$(python3 -I -c 'import json, sys; k = ("head", "main", "waiting", "since", "subject", "author", "committed_at"); v = sys.argv[1:]; v[2] = v[2] == "1"; print(json.dumps(dict(zip(k, v)), ensure_ascii=False))' \
    "$(git rev-parse HEAD)" "$MAIN_C" "$WAITS" "$(date -u +%FT%T+00:00)" "$(git log -1 --pretty=%s origin/main | cut -c1-200)" "$(git log -1 --pretty=%an origin/main | cut -c1-80)" "$(git log -1 --pretty=%cI origin/main)")
  printf "INSERT INTO studio_settings (workspace_id, key, value, updated_at) VALUES ('main', 'deploy:host', :'v'::jsonb, now()) ON CONFLICT (workspace_id, key) DO UPDATE SET value = EXCLUDED.value, updated_at = now();\n" |
    ( cd "$DIR" && docker compose exec -T "$PG_SERVICE" psql -q -U "$PG_USER" -d "$PG_DB" -v v="$DJ" >/dev/null 2>>"$LOG" ) || rm -f "$DW"
fi
# обрезка по байтам может разрезать русскую букву — iconv убирает обломок (и при этом сам завершается с ошибкой)
SUBJ=$(git log -1 --pretty=%s | head -c 200 | { iconv -f UTF-8 -t UTF-8 -c 2>/dev/null || true; })
[ -n "$SUBJ" ] || SUBJ=$(git log -1 --pretty=%s | head -c 200)
cd "$DIR" || exit 0

# ---------- настройки docker compose ----------
CTX=./konveyer-worker
[ "$WORKER_FROM_GIT" = 1 ] && CTX=./studio-src/worker
sed "s#__WORKER_CTX__#$CTX#" "$SRC/deploy/docker-compose.override.tmpl" > /tmp/studio-ovr.yml
COMPOSE_CHANGED=""
if ! cmp -s /tmp/studio-ovr.yml "$DIR/$OVR"; then
  if docker compose -f "$DIR/$COMPOSE_BASE" -f /tmp/studio-ovr.yml config -q 2>>"$LOG"; then
    cp -a "$DIR/$OVR" "$DIR/$OVR.bak" && cp /tmp/studio-ovr.yml "$DIR/$OVR" && COMPOSE_CHANGED=1 && log "настройки docker compose обновлены"
  else
    log "новые настройки compose не прошли проверку — оставил старые"
    notify "⚠️ Студия: новые настройки сервера не прошли проверку, оставил старые."
  fi
fi

# ---------- Студия ----------
# Обновляем осторожно: перед сборкой запоминаем образ, на котором Студия работает сейчас.
# Не собралась — работает прежняя. Собралась, но не отвечает 90 секунд — возвращаем прежний образ и сообщаем.
# Пока Студия публикует в Facebook/Threads (длинное видео грузится минуты), её не перезапускаем — обновим после.
studio_health() {  # ждёт до 90 с; печатает healthy / unhealthy / starting / пусто
  local st="" cid
  for _ in $(seq 1 30); do
    cid=$(docker compose ps -a -q studio 2>/dev/null | head -n 1)
    st=$(docker inspect -f '{{.State.Health.Status}}' "$cid" 2>/dev/null)
    [ "$st" = healthy ] && break
    sleep 3
  done
  echo "$st"
}
[ -f "$DIR/.studio-compose-pending" ] && COMPOSE_CHANGED=1  # новые настройки compose ждали конца публикации
STREE=$(git -C "$SRC" rev-parse HEAD:studio)
if { [ "$STREE" != "$(cat "$DIR/.studio-deployed" 2>/dev/null)" ] && [ "$STREE" != "$(cat "$DIR/.studio-deployed.failed" 2>/dev/null)" ]; } || [ -n "$COMPOSE_CHANGED" ]; then
  # 23.12 (задача 80): и пока движок процессов ждёт ответ Claude (иначе заплатим второй раз) или грузит ролик на YouTube — отметка
  # flow:hold, свежая каждые 10 с. Остальные шаги прерывать можно: процесс продолжится с того же шага.
  SOCIAL=$(printf "SELECT (SELECT count(*) FROM k_episodes WHERE meta->>'social_pending' = 'true' AND (meta->>'social_requested_at')::timestamptz > now() - interval '2 hours') + (SELECT count(*) FROM studio_settings WHERE key = 'flow:hold' AND (value->>'at')::timestamptz > now() - interval '40 seconds');\n" |
    docker compose exec -T "$PG_SERVICE" psql -tA -U "$PG_USER" -d "$PG_DB" 2>/dev/null | tr -d '[:space:]')
  if [ -n "$SOCIAL" ] && [ "$SOCIAL" != 0 ]; then
    [ -n "$COMPOSE_CHANGED" ] && touch "$DIR/.studio-compose-pending"
    [ -f "$DIR/.studio-wait-social" ] || log "идёт публикация или ответ Claude — обновлю Студию, когда закончится"
    touch "$DIR/.studio-wait-social"
  else
    rm -f "$DIR/.studio-wait-social" "$DIR/.studio-compose-pending"
    CID=$(docker compose ps -a -q studio 2>/dev/null | head -n 1)
    OLD_IMG=""; IMG_NAME=""
    if [ -n "$CID" ]; then
      OLD_IMG=$(docker inspect -f '{{.Image}}' "$CID" 2>/dev/null)
      IMG_NAME=$(docker inspect -f '{{.Config.Image}}' "$CID" 2>/dev/null)
    fi
    echo "$(git -C "$SRC" rev-parse --short HEAD) $(date '+%d.%m.%Y %H:%M')" > "$SRC/studio/app/version.txt"
    if ! docker compose build -q studio >>"$LOG" 2>&1; then
      echo "$STREE" > "$DIR/.studio-deployed.failed"
      log "сборка Студии не удалась — работает прежняя версия"
      notify "⚠️ Студия: новая версия не собралась, работает прежняя."
    else
      docker compose up -d studio >>"$LOG" 2>&1
      st=$(studio_health)
      if [ "$st" = healthy ]; then
        echo "$STREE" > "$DIR/.studio-deployed"
        log "Студия обновлена ($SUBJ)"; notify "✅ Студия обновлена: $SUBJ"
      else
        echo "$STREE" > "$DIR/.studio-deployed.failed"
        if [ -n "$OLD_IMG" ] && [ -n "$IMG_NAME" ] && docker tag "$OLD_IMG" "$IMG_NAME" >>"$LOG" 2>&1 &&
           docker compose up -d --no-build studio >>"$LOG" 2>&1 && [ "$(studio_health)" = healthy ]; then
          log "Студия не ответила после обновления (${st:-нет ответа}) — вернул прежнюю версию"
          notify "⚠️ Студия: новая версия не ответила, вернул прежнюю — всё работает. Claude посмотрит журнал обновлений."
        else
          log "Студия не отвечает после обновления (${st:-нет ответа}), вернуть прежнюю версию не вышло"
          notify "🚨 Студия не отвечает после обновления, вернуть прежнюю версию не вышло. Claude посмотрит журнал обновлений."
        fi
      fi
    fi
  fi
fi

# ---------- сервер монтажа (если он уже берётся из GitHub) ----------
if [ "$WORKER_FROM_GIT" = 1 ]; then
  WTREE=$(git -C "$SRC" rev-parse HEAD:worker)
  if [ "$WTREE" != "$(cat "$DIR/.worker-deployed" 2>/dev/null)" ] && [ "$WTREE" != "$(cat "$DIR/.worker-deployed.failed" 2>/dev/null)" ]; then
    BUSY=$(printf "SELECT count(*) FROM k_episodes WHERE status IN ('recording', 'rendering', 'publishing') AND updated_at > now() - interval '2 hours';\n" |
      docker compose exec -T "$PG_SERVICE" psql -tA -U "$PG_USER" -d "$PG_DB" 2>/dev/null | tr -d '[:space:]')
    JOBS=$(docker compose exec -T worker python -c "import json,urllib.request;print(json.load(urllib.request.urlopen('http://127.0.0.1:8080/health',timeout=5)).get('jobs_running',0))" 2>/dev/null | tr -d '[:space:]')
    if [ "${BUSY:-1}" = 0 ] && [ "${JOBS:-1}" = 0 ]; then
      if docker compose build -q worker >>"$LOG" 2>&1 && docker compose up -d worker >>"$LOG" 2>&1; then
        echo "$WTREE" > "$DIR/.worker-deployed"; log "сервер монтажа обновлён ($SUBJ)"; notify "✅ Сервер монтажа обновлён: $SUBJ"
      else
        echo "$WTREE" > "$DIR/.worker-deployed.failed"; log "сборка сервера монтажа не удалась"
        notify "⚠️ Сервер монтажа: новая версия не собралась, работает прежняя."
      fi
    else
      log "сервер монтажа занят — обновлю, когда освободится"
    fi
  fi
fi
# ---------- закреплённые версии (25.12, задача 84, «да» Алекса) ----------
# Какой образ у n8n, Caddy, Postgres и RSSHub и какой Docker — написано в deploy/docker-compose.override.tmpl и deploy/docker-engine.txt, то есть
# меняется только подписанным кодом. deploy/stack.py переводит по одному, когда сервер свободен: копия базы n8n → новая версия → проверка →
# не прошла — всё назад. Зовём, когда список поменялся, и раз в сутки — убрать копии старше недели.
SO=$DIR/.stack-ok; ENGINE=$(grep -m1 -oE '^[0-9]+(\.[0-9]+)+' "$SRC/deploy/docker-engine.txt" 2>/dev/null)
if [ -f "$SRC/deploy/stack.py" ] && command -v python3 >/dev/null 2>&1; then
  KS=$(cat "$DIR/$COMPOSE_BASE" "$DIR/$OVR" "$SRC/deploy/docker-engine.txt" "$SRC/deploy/stack.py" 2>/dev/null | sha256sum | cut -c1-16)
  if [ "$KS" != "$(cat "$SO" 2>/dev/null)" ] || [ $(( $(date +%s) - $(stat -c %Y "$SO" 2>/dev/null || echo 0) )) -ge 86400 ]; then
    cp "$SRC/deploy/stack.py" /tmp/studio-stack.py &&
      timeout 5400 python3 -I /tmp/studio-stack.py --dir "$DIR" --pg "$PG_SERVICE" --pg-user "$PG_USER" --pg-db "$PG_DB" --engine "$ENGINE" --stamp "$KS" 2>>"$LOG" 9>&- |
      while IFS= read -r L; do
        case "$L" in
          LOG:*) log "${L#LOG:}" ;;
          SAY:*) notify "$(printf '%b' "${L#SAY:}")" </dev/null ;;
          STATE:*) printf "INSERT INTO studio_settings (workspace_id, key, value, updated_at) VALUES ('main', 'host:stack', :'v'::jsonb, now()) ON CONFLICT (workspace_id, key) DO UPDATE SET value = EXCLUDED.value, updated_at = now();\n" |
            ( cd "$DIR" && docker compose exec -T "$PG_SERVICE" psql -q -U "$PG_USER" -d "$PG_DB" -v v="${L#STATE:}" >/dev/null 2>>"$LOG" ) ;;
        esac
      done
  fi
fi
exit 0
