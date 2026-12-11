# Data sources

## NHL web API

- Base URL: `https://api-web.nhle.com/v1`
- No key required. Unofficial and undocumented; it can change without notice.
- Community reference: <https://github.com/Zmalski/NHL-API-Reference>
- Use: personal, non-commercial portfolio project. Data belongs to the NHL.
- Client behaviour: minimum 0.3 s between requests, exponential backoff with jitter on
  429/5xx/network errors (max 5 attempts), generic User-Agent.

Endpoints used:

| Endpoint | Data |
|---|---|
| `/standings/now` | teams, standings, current season id |
| `/roster/{team}/{season}` | roster with bio data |
| `/club-schedule-season/{team}/{season}` | games, scores, NHL team ids |
| `/player/{id}/landing` | bio, current team, season totals |

## Salary cap

Upper/lower limits for 2025-26 to 2027-28 are seeded in `0001_core.sql` from NHL.com.
League minimum salary from the 2026 CBA summary on NHL.com.
Add new seasons in a new migration.

## Contracts

Contract data is not in the NHL API. Commercial cap sites are not scraped.
Records come in through the contract data service (`services/contracts`), each with a
`contracts.source` row (URL, publisher, retrieval time, content hash) and an approver.

## Historical backfill

`nhl-ingest backfill` loads four season reports from the NHL stats REST API
(`https://api.nhle.com/stats/rest/en/{skater|goalie}/{report}`) for each season:

| Report | Table | Used for |
| --- | --- | --- |
| `skater/summary` | `core.nhl_skater_season` | EV / PP / SH goals and points |
| `skater/timeonice` | `core.nhl_skater_season` | EV / PP / SH ice time (season totals, seconds) |
| `skater/summaryshooting` | `core.nhl_skater_season` | Shot attempts (SAT = Corsi, USAT = Fenwick), all situations |
| `goalie/summary` | `core.nhl_goalie_season` | Save %, shots against, games started |

Pages hold at most 100 rows; the client pages with `start=` and `sort=playerId`.
Filter: `cayenneExp=seasonId=YYYYYYYY and gameTypeId=2`. Rows are aggregated over all
teams a player played for in the season (`team_abbrevs` lists them).

## MoneyPuck

`nhl-ingest moneypuck` downloads the season-summary CSVs linked from
<https://moneypuck.com/data.htm>:
`/moneypuck/playerData/seasonSummary/{startYear}/regular/{skaters|goalies}.csv`.
One row per player, season and situation (`all`, `5on5`, `5on4`, `4on5`, `other`).
Selected columns are typed; the whole row is kept in `data` (jsonb).

Terms: free for non-commercial use, and MoneyPuck must be credited wherever the data is
shown. Only these published files are downloaded, nothing else on the site is scraped.
The test fixtures `moneypuck_*_2024.csv` use the real column names with made-up values.

`core.v_skater_season_rates` joins both sources into the model's starting features:
EV and PP points per 60, ice time per game by strength, and 5v5 Corsi / Fenwick / xGoals %.

## Game feeds for RAPM (2026-12-10)

Per game, for an isolated (RAPM) impact model, especially for defence. Loaded on Ville's
machine; the cloud environment cannot reach these hosts.

    uv run nhl-ingest games --from-season 20152016 --to-season 20262027
    uv run nhl-ingest moneypuck-shots --from-season 20152016 --to-season 20262027
    uv run nhl-ingest moneypuck-lines --from-season 20152016 --to-season 20262027

| Source | Endpoint | Table |
| --- | --- | --- |
| NHL web API | `/schedule/{date}` (week by week; the stats REST `game` list answers "Invalid filter" since 2026-12-11) | game list |
| NHL stats REST | `/stats/rest/en/shiftcharts?cayenneExp=gameId=...` | `core.nhl_shift` |
| NHL web API | `/gamecenter/{gameId}/play-by-play` | `core.nhl_pbp_event` |
| MoneyPuck | `shots_{year}.zip` (linked from moneypuck.com/data.htm) | `core.moneypuck_shot` |
| MoneyPuck | `/moneypuck/playerData/seasonSummary/{year}/regular/lines.csv` | `core.moneypuck_line` |

`games` is resumable: `core.nhl_game_feed` records each game ('ok', 'no_shifts',
'no_plays', 'failed'). Failed games are retried on every run; games with missing or
incomplete shift data (under 150 shifts for a team, or a regulation period missing) only
with `--retry`. Only games dated before today are fetched. A stats REST answer whose
`total` differs from the rows received fails the game rather than load part of it. `--limit N` loads N games per season for a test run.
A full backfill is about 15,000 games and two requests each (0.3 s apart): a few hours.
Shift-chart goal rows (typeCode 505) and broken shifts (end <= start, duplicates) are
dropped; games without shift data are skipped (no fallback to the HTML reports).
Raw payloads are not archived (about 2 per game would dwarf the database).

MoneyPuck's `game_id` lacks the year: the full NHL id is `startYear * 1e6 + game_id`.
`time` is read as seconds from the start of the game. Regular-season shootout attempts
are dropped. Same terms as above: non-commercial, credit MoneyPuck.
