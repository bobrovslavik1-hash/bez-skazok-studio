#!/usr/bin/env bash
# Итог проверки — меткой в самом репозитории (02.01.2027, задача 103: код закрыт). Зовут tests.yml и worker.yml в конце.
#   ci/mark.sh ok|bad <коммит>                     — Студия и n8n
#   ci/mark.sh montazh-ok|montazh-bad <отпечаток папки worker>   — сервер монтажа
# Метку refs/ci/<итог>/<что> забирает сервер (deploy/update.sh) вместе с кодом, читает deploy/repo_state.py, по ней Студия подписывает выкладку.
# Противоположную прошлую убираем (перезапустили — позеленело). Метки коммитов старше 20 дней — прочь, чтобы не копились.
set -uo pipefail
KIND=${1:?итог} WHAT=${2:?что проверяли}
case "$KIND" in ok) ANTI=bad ;; bad) ANTI=ok ;; montazh-ok) ANTI=montazh-bad ;; montazh-bad) ANTI=montazh-ok ;; *) echo "не знаю итога «$KIND»"; exit 2 ;; esac
git push -q -f origin "HEAD:refs/ci/$KIND/$WHAT" || { echo "::error::метка не легла — Студия не узнает, что тесты прошли"; exit 1; }
HAVE=$(git ls-remote origin 'refs/ci/*' | awk '{print $2}')
DROP=()
grep -qx "refs/ci/$ANTI/$WHAT" <<<"$HAVE" && DROP+=(":refs/ci/$ANTI/$WHAT")
OLD=$(( $(date +%s) - 20 * 86400 ))
while read -r REF; do
  SHA=${REF##*/}; AT=$(git log -1 --format=%ct "$SHA" 2>/dev/null) || continue      # метки по отпечатку папки — не коммиты, их не трогаем: их единицы
  [ -n "$AT" ] && [ "$AT" -lt "$OLD" ] && DROP+=(":$REF")
done < <(grep -E '^refs/ci/(ok|bad)/' <<<"$HAVE")
[ ${#DROP[@]} -eq 0 ] || git push -q origin "${DROP[@]}" || echo "старые метки убрать не вышло — не страшно"
echo "метка: $KIND/${WHAT:0:12}, убрано старых: ${#DROP[@]}"
