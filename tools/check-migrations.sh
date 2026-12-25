#!/usr/bin/env bash
# Fail if a migration that already exists on the base commit was edited, renamed or deleted.
# Applied migrations are checksummed, so a change must be a new db/migrations/NNNN_name.sql.
# Usage: tools/check-migrations.sh <base commit>
set -euo pipefail
base=${1:?usage: tools/check-migrations.sh <base commit>}
# --no-renames shows a rename as a delete plus an add. Assigned first so a git error stops here.
changed=$(git diff --no-renames --diff-filter=a --name-only "$base" HEAD -- db/migrations)
if [ -n "$changed" ]; then
  echo "Existing migrations were changed or removed:" >&2
  echo "$changed" >&2
  echo "Restore them and add a new db/migrations/NNNN_name.sql instead." >&2
  exit 1
fi
echo "Existing migrations are unchanged."
