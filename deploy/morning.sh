#!/usr/bin/env bash
# Once a day after the last game has ended: fetch the results and forecast the coming games.
# The nightly job runs while western games are still on, too early for this.
# auto-deploy.sh calls this every 5 minutes; it does its work on the first call after 08:00 UTC.
set -euo pipefail
cd "$(dirname "$0")/.."
STAMP_FILE=${STAMP_FILE:-/opt/nhl/morning-date}
TODAY=$(date -u +%F)
[ "$(date -u +%-H)" -ge 8 ] || exit 0
[ "$TODAY" != "$(cat "$STAMP_FILE" 2>/dev/null || true)" ] || exit 0

COMPOSE=(docker compose -f docker-compose.yml -f docker-compose.prod.yml)
SEASON=${MODEL_SEASON:-$(grep -E '^MODEL_SEASON=' .env | cut -d= -f2 || true)}
SEASON=${SEASON:-20262027}
LOG_DIR=${LOG_DIR:-/var/log/nhl}
mkdir -p "$LOG_DIR"
exec > >(tee -a "$LOG_DIR/morning.log") 2>&1
# One deploy, nightly or morning job at a time.
exec 9>/tmp/nhl-ops.lock
flock 9
# Before the work: a failure waits for tomorrow instead of asking the NHL again every 5 minutes.
echo "$TODAY" > "$STAMP_FILE"
# Time limits: a job that hangs would hold the lock and stop deploys.
echo "=== morning $(date -u +%FT%TZ), season $SEASON"
timeout 30m "${COMPOSE[@]}" run --rm -T ingest nhl-ingest run --skip-player-stats
timeout 30m "${COMPOSE[@]}" run --rm -T ingest nhl-ingest moneypuck-shots --from-season "$SEASON" --to-season "$SEASON"
timeout 30m "${COMPOSE[@]}" run --rm -T model nhl-model game-forecast --season "$SEASON"
# Settles the night's paper bets; new ones are decided in odds.sh.
timeout 10m "${COMPOSE[@]}" run --rm -T model nhl-model paper-bets --season "$SEASON"
echo "=== morning done $(date -u +%FT%TZ)"
