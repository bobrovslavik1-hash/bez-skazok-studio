#!/usr/bin/env bash
# Студия «Без сказок»: проверка сервера после восстановления (Главный план 4.3, версия 2 от 25.12.2026, задача 84).
# Только читает: ничего не публикует, не запускает процессы n8n, не пишет в Telegram.
#   bash /opt/n8n/studio-src/deploy/verify.sh [--dir /opt/n8n] [--manifest manifest.json] [--workflows workflows.json] [--db база.json.gz] [--stand] [--tls internal|staging]
# С файлами копий сверяет числа (процессы, входы, выпуски) с тем, что было на старом сервере. Без них — только «живо ли».
# Код выхода: 0 — всё ✅, 1 — есть ❌.
set -uo pipefail
DIR=/opt/n8n MAN="" WF="" DBF="" STAND=0 TLS=""
while [ $# -gt 0 ]; do
  case "$1" in --dir) DIR=$2; shift 2 ;; --manifest) MAN=$2; shift 2 ;; --workflows) WF=$2; shift 2 ;; --db) DBF=$2; shift 2 ;;
    --stand) STAND=1; shift ;; --tls) TLS=$2; shift 2 ;; *) shift ;; esac
done
cd "$DIR" || { echo "❌ нет $DIR"; exit 1; }
# shellcheck source=/dev/null
. "$DIR/.studio-state" 2>/dev/null
: "${PG_SERVICE:=postgres}" "${PG_USER:=bot}" "${PG_DB:=bot_memory}"
BAD=0
ok() { printf '✅ %s\n' "$*"; }
no() { printf '❌ %s\n' "$*"; BAD=1; }
sql() { printf '%s\n' "$1" | docker compose exec -T "$PG_SERVICE" psql -tA -U "$PG_USER" -d "$PG_DB" 2>/dev/null | tr -d '[:space:]'; }

# 1. контейнеры
for s in $(docker compose config --services 2>/dev/null); do
  st=$(docker inspect -f '{{.State.Status}}{{if .State.Health}}/{{.State.Health.Status}}{{end}}' "$(docker compose ps -q "$s" 2>/dev/null | head -n 1)" 2>/dev/null)
  case "$st" in running|running/healthy) ok "контейнер $s: $st" ;; *) no "контейнер $s: ${st:-не запущен}" ;; esac
done

# 2. живы ли изнутри
docker compose exec -T studio python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/api/health',timeout=5)" >/dev/null 2>&1 \
  && ok "Студия отвечает" || no "Студия не отвечает (/api/health)"
docker compose exec -T n8n sh -c 'wget -qO- http://127.0.0.1:5678/healthz || node -e "fetch(\"http://127.0.0.1:5678/healthz\").then(r=>process.exit(r.ok?0:1),()=>process.exit(1))"' >/dev/null 2>&1 \
  && ok "n8n отвечает" || no "n8n не отвечает (/healthz)"
docker compose exec -T worker python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8080/health',timeout=5)" >/dev/null 2>&1 \
  && ok "сервер монтажа отвечает" || no "сервер монтажа не отвечает (/health)"
# 27.12 (задача 91): «Перелёт» и 25 сцен собираются вместе с образом; нет их — монтаж идёт с «Радаром»
docker compose exec -T worker python -c "import json,urllib.request;f=json.load(urllib.request.urlopen('http://127.0.0.1:8080/health',timeout=10)).get('features') or [];raise SystemExit(0 if 'hop' in f else 1)" >/dev/null 2>&1 \
  && ok "«Перелёт» и сцены на месте" || printf '⚠️ %s\n' "«Перелёт» не собрался — между темами будет «Радар»"
docker compose exec -T studio python -c "
import os,urllib.request
k=os.environ.get('N8N_API_KEY','')
r=urllib.request.Request(os.environ.get('N8N_API_URL','http://n8n:5678/api/v1')+'/workflows?limit=1',headers={'X-N8N-API-KEY':k})
urllib.request.urlopen(r,timeout=10)" >/dev/null 2>&1 \
  && ok "Студия видит n8n (ключ n8n API подходит)" || no "Студия не видит n8n: нужен новый ключ n8n API в studio.env (RUNBOOK.md, «Если база n8n не встала целиком»)"

# 3. база
EP=$(sql "SELECT count(*) FROM k_episodes;")
[ -n "$EP" ] && [ "$EP" -gt 0 ] 2>/dev/null && ok "база: выпусков $EP" || no "база: выпусков нет (${EP:-нет ответа})"
if [ -n "$DBF" ] && [ -f "$DBF" ]; then
  WANT=$(python3 -I -c "import gzip,json,sys;d=json.loads(gzip.open(sys.argv[1]).read());print(len(d['tables'].get('k_episodes',[])))" "$DBF" 2>/dev/null)
  [ -n "$WANT" ] && [ "${EP:-0}" -ge "$WANT" ] 2>/dev/null && ok "база: выпусков не меньше, чем в копии ($WANT)" || no "база: в копии $WANT выпусков, в базе ${EP:-?}"
fi
SET=$(sql "SELECT count(*) FROM studio_settings;")
[ "${SET:-0}" -gt 0 ] 2>/dev/null && ok "настройки Студии: $SET" || no "настроек Студии нет"

KEYS=$(docker compose exec -T studio python -m app.vault check </dev/null 2>/dev/null | tail -n 1)
case "$KEYS" in *"все открываются"*) ok "ключи и входы Студии: $KEYS" ;; *) no "ключи и входы Студии: ${KEYS:-нет ответа} — STUDIO_SECRET в studio.env не тот?" ;; esac

# 4. n8n: процессы и входы
NW=$(docker compose exec -T n8n n8n list:workflow 2>/dev/null | grep -c '|')
if [ -n "$WF" ] && [ -f "$WF" ]; then
  WANT=$(python3 -I -c "import json,sys;print(len(json.load(open(sys.argv[1]))))" "$WF")
  [ "$NW" -ge "$WANT" ] 2>/dev/null && ok "n8n: процессов $NW (в копии $WANT)" || no "n8n: процессов $NW, а в копии $WANT"
  # 25.12: включены ли те, что были включены. На стенде — наоборот, ни одного
  ON=$(docker compose exec -T n8n n8n list:workflow --active=true --onlyId </dev/null 2>/dev/null | grep -cE '^[A-Za-z0-9]{16}$')
  WANT=$(python3 -I -c "import json,sys;print(sum(1 for w in json.load(open(sys.argv[1])) if w.get('active')))" "$WF")
  if [ "$STAND" = 1 ]; then [ "$ON" = 0 ] && ok "стенд: все процессы n8n выключены" || no "стенд: включено процессов $ON — должно быть 0"
  else [ "$ON" -ge "$WANT" ] 2>/dev/null && ok "n8n: включено процессов $ON (в копии $WANT)" || no "n8n: включено процессов $ON, а в копии $WANT"; fi
else
  [ "$NW" -gt 0 ] 2>/dev/null && ok "n8n: процессов $NW" || no "n8n: процессов нет"
fi
NC=$(docker compose exec -T n8n sh -c 'n8n export:credentials --all --output=/tmp/vc.json >/dev/null 2>&1 && node -e "console.log(require(\"/tmp/vc.json\").length)"; rm -f /tmp/vc.json' 2>/dev/null | tail -n 1 | tr -d '[:space:]')
if [ -n "$MAN" ] && [ -f "$MAN" ]; then
  WANT=$(python3 -I -c "
import json,os,sys
p=os.path.join(os.path.dirname(sys.argv[1]),'n8n','credentials.json')
print(len(json.load(open(p))) if os.path.exists(p) else '')" "$MAN")
  [ -n "$WANT" ] && [ "${NC:-0}" -ge "$WANT" ] 2>/dev/null && ok "n8n: входов $NC (в копии $WANT)" || no "n8n: входов ${NC:-?}, а в копии ${WANT:-?}"
else
  [ "${NC:-0}" -gt 0 ] 2>/dev/null && ok "n8n: входов $NC" || no "n8n: входов нет"
fi
# входы расшифровываются тем же ключом (иначе ключ шифрования n8n не тот)
docker compose exec -T n8n sh -c 'umask 077; n8n export:credentials --all --decrypted --output=/dev/shm/vd.json >/dev/null 2>&1; s=$?; [ -s /dev/shm/vd.json ] || s=1; rm -f /dev/shm/vd.json; exit $s' </dev/null >/dev/null 2>&1 \
  && ok "n8n: входы открываются ключом шифрования из копии" || no "n8n: входы не расшифровываются — ключ шифрования n8n не тот"

# 5. снаружи: HTTPS через Caddy. Сертификат может появиться через 1–2 минуты — ждём
HOST=$(grep -oE '[a-z0-9.-]+\.sslip\.io' "$DIR/Caddyfile" 2>/dev/null | grep -vE '^(media|studio)\.' | head -1)
CA=(); [ "$TLS" = staging ] && CA=(-k)
if [ "$TLS" = internal ]; then R=$(mktemp); docker compose exec -T caddy cat /data/caddy/pki/authorities/local/root.crt </dev/null > "$R" 2>/dev/null; CA=(--cacert "$R"); fi
code() { curl -sS "${CA[@]}" -m 20 -o /dev/null -w '%{http_code}' "$1" 2>/dev/null; }
if [ -n "$HOST" ]; then
  for _ in $(seq 1 24); do [ "$(code "https://studio.$HOST/api/health")" = 200 ] && break; sleep 5; done
  [ "$(code "https://studio.$HOST/api/health")" = 200 ] && ok "снаружи: https://studio.$HOST" || no "снаружи не открывается https://studio.$HOST (порты 80 и 443 открыты у провайдера?)"
  [ "$(code "https://$HOST/healthz")" = 200 ] && ok "снаружи: https://$HOST (n8n)" || no "снаружи не открывается https://$HOST"
  [ "$(code "https://media.$HOST/")" = 404 ] && ok "снаружи: https://media.$HOST (чужим — 404)" || no "медиа: ждали 404, а ответ $(code "https://media.$HOST/")"
  SETUP=$(curl -sS "${CA[@]}" -m 20 "https://$HOST/rest/settings" 2>/dev/null)
  grep -q '"showSetupOnFirstLoad":false' <<<"$SETUP" && ok "n8n: владелец на месте, чужой первым не зайдёт" ||
    no "n8n ждёт, кто первым создаст вход владельца, — зайди на https://$HOST сейчас же"
fi
echo
[ "$BAD" = 0 ] && echo "ИТОГ: всё ✅" || echo "ИТОГ: есть ❌ — пришли Claude этот вывод"
exit $BAD
