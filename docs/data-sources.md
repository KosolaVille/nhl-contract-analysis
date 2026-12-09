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

To do: pick an openly licensed historical dataset and record its license here before use.
