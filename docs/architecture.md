# Architecture

## Data flow

1. **Ingest** (`services/ingest`) runs nightly on the server (`deploy/nightly.sh`,
   a systemd timer), followed by the model rebuild.
   - `/standings/now` → teams, standings snapshot, current season
   - per team: `/roster/{team}/{season}` → players, roster entries;
     `/club-schedule-season/{team}/{season}` → games
   - per player: `/player/{id}/landing` → season totals (skaters, goalies)
2. Each response is stored in `raw.api_response` with its SHA-256. If the payload is
   identical to the previous one for that endpoint, nothing else happens for it.
3. Parsed records are upserted into `core.*`. Player inserts and team changes are written
   to `ops.change_event`.
4. Each run is logged in `ops.ingest_run` (`success`, `partial` when some teams failed,
   `failed`). One failing team does not roll back the others.

## Schemas

| Schema | Purpose | Readable by API/agent |
|---|---|---|
| `raw` | Archive of API responses | no |
| `core` | Normalized NHL data | yes |
| `ops` | Ingest runs, change events, migrations | yes |
| `contracts` | Contracts, sources, extractions, review queue, audit log | yes |

Key tables:

- `core.player`, `core.team`, `core.season` (incl. cap upper/lower limit, league minimum)
- `core.roster_entry` with `first_seen_at` / `last_seen_at`
- `core.skater_season_stats`, `core.goalie_season_stats`
- `core.game`, `core.team_standing`
- `core.v_skater_rates`: points/60 and goals/60 per NHL regular season (model features)
- `contracts.contract` with an exclusion constraint: no overlapping valid contracts per player
- `contracts.v_contract_cap_pct`: cap hit as % of the upper limit
- `contracts.audit_log` filled by trigger

## Services

| Service | Package | Entry point |
|---|---|---|
| migrations | `nhl-core` | `nhl-migrate` |
| ingest | `nhl-ingest` | `nhl-ingest run` |
| API | `nhl-api` | `uvicorn nhl_api.main:app` |
| model | `nhl-model` | `nhl-model gar`, `nhl-model value`, ... |
| contracts | `nhl-contracts` | `nhl-contracts import` |
| admin | `nhl-admin` | Streamlit review and approval |
| site | `services/frontend` | React, served by nginx |

## Security

- Owner role: migrations and ingest only.
- `nhl_readonly` group role: `SELECT` on `core`, `ops`, `contracts`.
- Login role for API/agent (`READONLY_DB_USER`) is created by `nhl-migrate` from env vars,
  with `default_transaction_read_only = on` and `statement_timeout = 5s`.
