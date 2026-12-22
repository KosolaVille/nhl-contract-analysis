# Contract files

Agent-collected contract records, one file per team and season (`MIN_20262027.json`).
Each record is a proposal: `nhl-contracts import <file>` puts it in the approval queue,
and only an approver turns it into a contract (docs/decisions/0003).

`EXT_<season>.json` holds extensions already signed that start in that season, for all teams.
A player can then have two records: the contract in force and the extension after it.

## How they are collected

- Sources: team press releases (NHL.com team sites), NHL.com, and news outlets
  (ESPN, TSN, Daily Faceoff, Pro Hockey Rumors and similar). Every record lists its URLs.
- Commercial salary cap sites (PuckPedia, CapWages, Spotrac) are not used or scraped.
- Only facts (term, cap hit, dates) are recorded. Article text is not stored.
- Agents never read or compare against PuckPedia or other cap sites (their terms forbid
  automated access and compiling their data). The approver may check a record by hand
  in a browser before approving.
- Re-importing a file refreshes proposals that are still pending; approved ones are skipped.

## Format

| Field | Notes |
| --- | --- |
| `player_id` | NHL player id |
| `signing_team_abbrev` | Team that signed the contract (may differ from the current team after a trade) |
| `start_season`, `length_years` | e.g. `20262027`, `6` |
| `cap_hit`, `total_value` | US dollars |
| `signing_status` | `ELC`, `RFA` or `UFA` at signing |
| `confidence` | `high` = term and value confirmed by at least two different publishers (a headline stating both counts) and no inferred detail; otherwise `medium` with `confidence_reason` |
| `clause_notes` | Retained salary, two-way terms, unverified clauses |
| `sources` | `url`, `title`, `publisher`, `kind` |

`unresolved` lists players on the roster whose current contract could not be confirmed
from public sources.

## Known gap

Retained salary is not modelled yet. A traded contract keeps its original cap hit, and
the retention is in `clause_notes` (e.g. Blake Coleman, 50% retained by Calgary).
