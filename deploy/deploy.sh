#!/usr/bin/env bash
# Deploys a commit of main on the server and rolls back if the site does not answer.
# Run on the server from the repository checkout (GitHub Actions does this after CI):
#   deploy/deploy.sh <commit sha>
set -euo pipefail
cd "$(dirname "$0")/.."

TARGET=${1:?usage: deploy/deploy.sh <commit sha>}
COMPOSE=(docker compose -f docker-compose.yml -f docker-compose.prod.yml)
LOG_DIR=${LOG_DIR:-/var/log/nhl}
mkdir -p "$LOG_DIR"
exec > >(tee -a "$LOG_DIR/deploy.log") 2>&1
echo "=== deploy $TARGET at $(date -u +%FT%TZ)"

deploy/check-env.sh

# The last commit that deployed cleanly; the checkout may already be on TARGET.
STATE_FILE=${STATE_FILE:-/opt/nhl/deployed-sha}
PREV=$(cat "$STATE_FILE" 2>/dev/null || git rev-parse HEAD)
git fetch --quiet origin main
git checkout --quiet --detach "$TARGET"

start() {
  export GIT_SHA
  GIT_SHA=$(git rev-parse --short HEAD)
  "${COMPOSE[@]}" build --pull migrate api frontend admin
  "${COMPOSE[@]}" --profile tools build ingest model contracts
  # `up` runs pending migrations first (migrate must finish before api and admin start).
  "${COMPOSE[@]}" up -d --remove-orphans
}

smoke() {
  for _ in $(seq 1 30); do
    if "${COMPOSE[@]}" exec -T frontend wget -qO- http://127.0.0.1/ | grep -q 'id="root"' \
      && "${COMPOSE[@]}" exec -T frontend wget -qO- 'http://127.0.0.1/api/v1/teams' | grep -q '"team_abbrev"'; then
      return 0
    fi
    sleep 2
  done
  return 1
}

if start && smoke; then
  git rev-parse HEAD > "$STATE_FILE"
  echo "=== deployed $(git rev-parse --short HEAD)"
  docker image prune -f >/dev/null
  exit 0
fi

echo "=== deploy failed, rolling back to ${PREV:0:7}" >&2
git checkout --quiet --detach "$PREV"
# Migrations are not undone: they only add things, so the previous code still runs.
start && smoke && echo "=== rolled back to ${PREV:0:7}" >&2
exit 1
