#!/usr/bin/env bash
# Студия «Без сказок»: проверка сервера после восстановления (Главный план 4.3, версия 1 от 18.12.2026; проверка на чистой машине — 4.4).
# Только читает: ничего не публикует, не запускает процессы n8n, не пишет в Telegram.
#   bash /opt/n8n/studio-src/deploy/verify.sh [--dir /opt/n8n] [--manifest manifest.json] [--workflows workflows.json] [--db база.json.gz]
# С файлами копий сверяет числа (процессы, входы, выпуски) с тем, что было на старом сервере. Без них — только «живо ли».
# Код выхода: 0 — всё ✅, 1 — есть ❌.
set -uo pipefail
DIR=/opt/n8n MAN="" WF="" DBF=""
while [ $# -gt 0 ]; do
  case "$1" in --dir) DIR=$2; shift 2 ;; --manifest) MAN=$2; shift 2 ;; --workflows) WF=$2; shift 2 ;; --db) DBF=$2; shift 2 ;; *) shift ;; esac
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
docker compose exec -T studio python -c "
import os,urllib.request
k=os.environ.get('N8N_API_KEY','')
r=urllib.request.Request(os.environ.get('N8N_API_URL','http://n8n:5678/api/v1')+'/workflows?limit=1',headers={'X-N8N-API-KEY':k})
urllib.request.urlopen(r,timeout=10)" >/dev/null 2>&1 \
  && ok "Студия видит n8n (ключ n8n API подходит)" || no "Студия не видит n8n: нужен новый ключ n8n API в studio.env (после восстановления — всегда)"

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
docker compose exec -T n8n sh -c 'n8n export:credentials --all --decrypted --output=/tmp/vd.json >/dev/null 2>&1; s=$?; rm -f /tmp/vd.json; exit $s' >/dev/null 2>&1 \
  && ok "n8n: входы открываются ключом шифрования из копии" || no "n8n: входы не расшифровываются — ключ шифрования n8n не тот"

# 5. снаружи (HTTPS, сертификат Caddy может появиться через 1–2 минуты)
HOST=$(grep -oE '[a-z0-9.-]+\.sslip\.io' "$DIR/Caddyfile" 2>/dev/null | grep -vE '^(media|studio)\.' | head -1)
if [ -n "$HOST" ]; then
  curl -fsS -m 20 "https://studio.$HOST/api/health" >/dev/null 2>&1 && ok "снаружи: https://studio.$HOST" || no "снаружи не открывается https://studio.$HOST (подожди 2 минуты и запусти проверку ещё раз)"
  curl -fsS -m 20 -o /dev/null "https://$HOST/healthz" 2>/dev/null && ok "снаружи: https://$HOST (n8n)" || no "снаружи не открывается https://$HOST"
fi
echo
[ "$BAD" = 0 ] && echo "ИТОГ: всё ✅" || echo "ИТОГ: есть ❌ — пришли Claude этот вывод"
exit $BAD
