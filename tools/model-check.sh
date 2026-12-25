#!/usr/bin/env bash
# Compare a model change with main before it is merged. Each version runs on its own copy of
# the local database, in a separate Compose project (nhl-check) with its own Postgres and
# images, so the real local stack is only read (pg_dump).
# Usage, from the main clone with the local db running: tools/model-check.sh <branch>
# shellcheck disable=SC2016  # $POSTGRES_* expand inside the container, not here
set -euo pipefail
cd "$(dirname "$0")/.."
branch=${1:?usage: tools/model-check.sh <branch>}
season=${MODEL_SEASON:-20262027}
work=../worktrees/model-check
volume=nhl-check_pgdata
export DB_PORT=55432

# Compose command for one side: check base ..., check candidate ...
check() {
  local side=$1
  shift
  docker compose -p nhl-check --env-file .env --project-directory "$work-$side" \
    -f "$work-$side/docker-compose.yml" --profile tools "$@"
}
# Shell command in the check's db container; $1 inside it is the second argument.
in_db() { check base exec -T db sh -c "$1" sh "${2:-}"; }

if [ -e "$work-base" ] || [ -e "$work-candidate" ] || docker volume inspect "$volume" >/dev/null 2>&1; then
  echo "Leftovers of an earlier check: $work-base, $work-candidate or volume $volume." >&2
  exit 1
fi

cleanup() {
  # Names are spelled out: never `down -v`, which could reach the real database volume.
  if [ -e "$work-base" ]; then check base down --remove-orphans || true; fi
  docker volume rm "$volume" >/dev/null || true
  git worktree remove --force "$work-base" || true
  git worktree remove --force "$work-candidate" || true
}

git fetch --quiet origin main "$branch"
# Otherwise main's newer changes would show up, reversed, as changes of this branch.
if ! git merge-base --is-ancestor origin/main "origin/$branch"; then
  echo "$branch does not contain the newest main. Merge main into it first." >&2
  exit 1
fi
trap cleanup EXIT
git worktree add --quiet --detach "$work-base" origin/main
git worktree add --quiet --detach "$work-candidate" "origin/$branch"

echo "== copy the local database"
check base up -d --wait db
# During its first start Postgres runs a temporary server that only listens on the socket.
for _ in $(seq 30); do
  if in_db 'pg_isready -q -h 127.0.0.1'; then break; fi
  sleep 1
done
in_db 'psql -q -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "CREATE ROLE nhl_readonly NOLOGIN"'
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' |
  in_db 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --exit-on-error'

for side in base candidate; do
  sha=$(git -C "$work-$side" rev-parse --short HEAD)
  echo "== $side $sha"
  # A fresh copy each, so the candidate never reads rows that the base run wrote.
  in_db 'createdb -U "$POSTGRES_USER" -T "$POSTGRES_DB" "$1"' "nhl_$side"
  GIT_SHA=$sha check "$side" build --quiet migrate model
  POSTGRES_DB=nhl_$side check "$side" run --rm --no-deps -T migrate
  POSTGRES_DB=nhl_$side check "$side" run --rm --no-deps -T model nhl-model gar --to-season "$season"
  POSTGRES_DB=nhl_$side check "$side" run --rm --no-deps -T model nhl-model value --season "$season"
done

echo "== base against candidate"
# Only gar and value run here. These parts of a change are not measured.
git diff --name-only origin/main "origin/$branch" -- data/contracts services/ingest \
  services/contracts services/model/src/nhl_model/rapm.py | sed 's/^/NOT MEASURED: /'
psql_in='psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$1"'
in_db "$psql_in" nhl_base <<'SQL'
CREATE TABLE public.cmp_value (side text, contract_id bigint, player_id int, value numeric, category text);
CREATE TABLE public.cmp_eval (side text, metrics jsonb);
SQL
for side in base candidate; do
  in_db "$psql_in" "nhl_$side" <<SQL | in_db "$psql_in -c 'COPY public.cmp_value FROM STDIN'" nhl_base
COPY (SELECT '$side', contract_id, player_id, value, category FROM model.forecast_value
      WHERE view = 'projection' AND run_id = (SELECT max(run_id) FROM model.forecast_run)) TO STDOUT;
SQL
  in_db "$psql_in" "nhl_$side" <<SQL | in_db "$psql_in -c 'COPY public.cmp_eval FROM STDIN'" nhl_base
COPY (SELECT '$side', metrics FROM model.eval_run ORDER BY run_id DESC LIMIT 1) TO STDOUT;
SQL
done
in_db "$psql_in" nhl_base <<'SQL'
\echo Contracts in the snapshot
SELECT count(*) FROM contracts.contract;
\echo Eval metrics. Use these, not the WORSE lines above, which may compare with an older run.
SELECT key, b.value AS base, c.value AS candidate
FROM (SELECT e.* FROM public.cmp_eval, jsonb_each(metrics) e WHERE side = 'base' AND key <> 'eye') b
FULL JOIN (SELECT e.* FROM public.cmp_eval, jsonb_each(metrics) e WHERE side = 'candidate' AND key <> 'eye') c USING (key)
ORDER BY key;
\echo Contracts per category
SELECT category, count(*) FILTER (WHERE side = 'base') AS base,
       count(*) FILTER (WHERE side = 'candidate') AS candidate
FROM public.cmp_value GROUP BY category ORDER BY category;
\echo Ten largest changes in value
SELECT p.first_name || ' ' || p.last_name AS player, b.value AS base, c.value AS candidate,
       b.category AS base_category, c.category AS candidate_category
FROM public.cmp_value b
JOIN public.cmp_value c USING (contract_id)
JOIN core.player p ON p.player_id = b.player_id
WHERE b.side = 'base' AND c.side = 'candidate' AND b.value <> c.value
ORDER BY abs(c.value - b.value) DESC LIMIT 10;
SQL
echo "== done"
