#!/usr/bin/env bash
# Paper bets (docs/paper-bets.md): bookmaker odds, then the bets. auto-deploy.sh calls this
# every 5 minutes; `nhl-ingest odds` asks for odds at most five times a day and exits 3
# the rest of the time. Does nothing without ODDS_API_KEY in .env.
set -euo pipefail
cd "$(dirname "$0")/.."
grep -qE '^ODDS_API_KEY=.+' .env || exit 0
# Not the shared ops lock: the nightly job holds it for hours, just when games start.
exec 8>/tmp/nhl-odds.lock
flock -n 8 || exit 0

COMPOSE=(docker compose -f docker-compose.yml -f docker-compose.prod.yml)
SEASON=${MODEL_SEASON:-$(grep -E '^MODEL_SEASON=' .env | cut -d= -f2 || true)}
SEASON=${SEASON:-20262027}
LOG_DIR=${LOG_DIR:-/var/log/nhl}
mkdir -p "$LOG_DIR"
OUT=$(mktemp)
trap 'rm -f "$OUT"' EXIT

code=0
timeout 5m "${COMPOSE[@]}" run --rm -T --no-deps ingest nhl-ingest odds > "$OUT" 2>&1 || code=$?
[ "$code" -ne 3 ] || exit 0
{
  echo "=== odds $(date -u +%FT%TZ)"
  cat "$OUT"
} >> "$LOG_DIR/odds.log"
[ "$code" -eq 0 ] || exit "$code"
timeout 10m "${COMPOSE[@]}" run --rm -T --no-deps model nhl-model paper-bets --season "$SEASON" >> "$LOG_DIR/odds.log" 2>&1
