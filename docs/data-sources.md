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
