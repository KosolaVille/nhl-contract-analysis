#!/usr/bin/env bash
# Nightly job on the server: back up, fetch new games, rebuild the model.
# Started by the nhl-nightly systemd timer (deploy/systemd/). Stops at the first error.
set -euo pipefail
cd "$(dirname "$0")/.."
COMPOSE=(docker compose -f docker-compose.yml -f docker-compose.prod.yml)
SEASON=${MODEL_SEASON:-$(grep -E '^MODEL_SEASON=' .env | cut -d= -f2 || true)}
SEASON=${SEASON:-20262027}
LOG_DIR=${LOG_DIR:-/var/log/nhl}
mkdir -p "$LOG_DIR"
exec > >(tee -a "$LOG_DIR/nightly.log") 2>&1
# One deploy or nightly job at a time.
exec 9>/tmp/nhl-ops.lock
flock 9
echo "=== nightly $(date -u +%FT%TZ), season $SEASON"

deploy/backup.sh
"${COMPOSE[@]}" run --rm ingest nhl-ingest run
"${COMPOSE[@]}" run --rm ingest nhl-ingest images
# The model reads the season reports and MoneyPuck, not the player pages that `run` fetches.
# If any part of either source fails (--strict) the script stops here: the site keeps
# yesterday's values rather than showing values built from inputs of different ages.
"${COMPOSE[@]}" run --rm ingest nhl-ingest backfill --from-season "$SEASON" --to-season "$SEASON" --strict
"${COMPOSE[@]}" run --rm ingest nhl-ingest moneypuck --from-season "$SEASON" --to-season "$SEASON" --strict
"${COMPOSE[@]}" run --rm model nhl-model gar --to-season "$SEASON"
"${COMPOSE[@]}" run --rm model nhl-model value --season "$SEASON"
# Last, so a problem here never holds back the contract values.
"${COMPOSE[@]}" run --rm ingest nhl-ingest moneypuck-shots --from-season "$SEASON" --to-season "$SEASON"
"${COMPOSE[@]}" run --rm model nhl-model game-forecast --season "$SEASON"
echo "=== nightly done $(date -u +%FT%TZ)"
