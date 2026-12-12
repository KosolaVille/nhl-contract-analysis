#!/usr/bin/env bash
# Dumps the database to $BACKUP_DIR and keeps the newest $KEEP dumps.
# Run from the repository root (the nightly timer does this). Restore: docs/deploy.md.
set -euo pipefail
cd "$(dirname "$0")/.."
BACKUP_DIR=${BACKUP_DIR:-/var/backups/nhl}
KEEP=${KEEP:-14}
COMPOSE=(docker compose -f docker-compose.yml -f docker-compose.prod.yml)
umask 077
mkdir -p "$BACKUP_DIR"
out="$BACKUP_DIR/nhl-$(date -u +%Y%m%d-%H%M).dump"
trap 'rm -f "$out.part"' EXIT
# shellcheck disable=SC2016  # expanded inside the db container
"${COMPOSE[@]}" exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$out.part"
mv "$out.part" "$out"
echo "backup: $out ($(du -h "$out" | cut -f1))"
# shellcheck disable=SC2012  # our own file names, no spaces
ls -1t "$BACKUP_DIR"/nhl-*.dump | tail -n +$((KEEP + 1)) | xargs -r rm --
