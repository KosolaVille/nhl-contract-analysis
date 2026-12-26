#!/usr/bin/env bash
# Bookmaker odds (docs/data-sources.md). auto-deploy.sh calls this every 5 minutes;
# `nhl-ingest odds` decides if it is time to ask and exits 3 when it is not.
# Does nothing without ODDS_API_KEY in .env.
set -euo pipefail
cd "$(dirname "$0")/.."
grep -qE '^ODDS_API_KEY=.+' .env || exit 0
# Not the shared ops lock: the nightly job holds it for hours, just when games start.
exec 8>/tmp/nhl-odds.lock
flock -n 8 || exit 0

COMPOSE=(docker compose -f docker-compose.yml -f docker-compose.prod.yml)
LOG_DIR=${LOG_DIR:-/var/log/nhl}
mkdir -p "$LOG_DIR"
OUT=$(mktemp)
trap 'rm -f "$OUT"' EXIT

code=0
timeout -k 30s 5m "${COMPOSE[@]}" run --rm -T --no-deps ingest nhl-ingest odds > "$OUT" 2>&1 || code=$?
[ "$code" -ne 3 ] || exit 0
{
  echo "=== odds $(date -u +%FT%TZ)"
  cat "$OUT"
} >> "$LOG_DIR/odds.log"
exit "$code"
