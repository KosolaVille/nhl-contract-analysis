#!/usr/bin/env bash
# Deploys the tip of main on the server and rolls back if the site does not answer.
# Run on the server from the repository checkout (GitHub Actions does this after CI):
#   deploy/deploy.sh
# It always deploys origin/main, so deploy runs that arrive out of order are harmless.
set -euo pipefail
cd "$(dirname "$0")/.."

COMPOSE=(docker compose -f docker-compose.yml -f docker-compose.prod.yml)
LOG_DIR=${LOG_DIR:-/var/log/nhl}
STATE_FILE=${STATE_FILE:-/opt/nhl/deployed-sha}
mkdir -p "$LOG_DIR"
exec > >(tee -a "$LOG_DIR/deploy.log") 2>&1
# One deploy or nightly job at a time.
exec 9>/tmp/nhl-ops.lock
flock 9
echo "=== deploy at $(date -u +%FT%TZ)"

deploy/check-env.sh

# The last commit that deployed cleanly (none on the first deploy).
PREV=$(cat "$STATE_FILE" 2>/dev/null || true)
git fetch --quiet origin main
git checkout --quiet --detach origin/main
TARGET=$(git rev-parse HEAD)
echo "=== target ${TARGET:0:7}, previous ${PREV:0:7}"

start() {
  GIT_SHA=$(git rev-parse --short HEAD) || return 1
  export GIT_SHA
  "${COMPOSE[@]}" build --pull migrate api frontend admin || return 1
  "${COMPOSE[@]}" --profile tools build ingest model contracts || return 1
  # `up` runs pending migrations first (migrate must finish before api and admin start).
  "${COMPOSE[@]}" up -d --remove-orphans || return 1
}

smoke() {
  for _ in $(seq 1 30); do
    if "${COMPOSE[@]}" exec -T frontend wget -qO- http://127.0.0.1/ | grep -q 'id="root"' \
      && "${COMPOSE[@]}" exec -T frontend wget -qO- http://127.0.0.1/players/1 | grep -q 'id="root"' \
      && "${COMPOSE[@]}" exec -T frontend wget -qO- 'http://127.0.0.1/api/v1/teams' | grep -q '"team_abbrev"'; then
      return 0
    fi
    sleep 2
  done
  return 1
}

if start && smoke; then
  echo "$TARGET" > "$STATE_FILE"
  echo "=== deployed ${TARGET:0:7}"
  docker image prune -f >/dev/null
  exit 0
fi

if [ -z "$PREV" ] || [ "$PREV" = "$TARGET" ]; then
  echo "=== deploy of ${TARGET:0:7} failed; no earlier good version to roll back to" >&2
  exit 1
fi
echo "=== deploy of ${TARGET:0:7} failed, rolling back to ${PREV:0:7}" >&2
git checkout --quiet --detach "$PREV"
# Migrations are not undone: they only add things, so the previous code still runs.
if start && smoke; then
  echo "=== rolled back to ${PREV:0:7}" >&2
else
  echo "=== rollback to ${PREV:0:7} failed too" >&2
fi
exit 1
