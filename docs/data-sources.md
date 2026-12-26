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

## Trade reports (trade board)

`services/api/src/nhl_api/trade_board.json` holds what the press reports about players who may be
traded before the deadline: the team's stance, linked teams, a reported price, clauses, the date
and links to the articles. Written by hand (or by an agent) from public news pages in our own
words, updated about once a week with a PR. Cap sites are not used. They are rumours, so nothing
goes into `contracts.contract`; a player who changes team or signs an extension leaves the board
by himself. The trade chance is computed in `trade_board.py`; its base rates come from
`services/api/tests/trade_board_history.csv`, four earlier boards (Daily Faceoff 2023-01-03 and
2025-01-07, TSN 2023-12-08, The Fourth Period 2026-01-19) checked against the season's trades.

`services/api/src/nhl_api/trade_prices.csv` holds 108 trades made between mid-January and the
deadline, 2022-23 to 2025-26, one main player each: teams, rental or not, his pace and ice time
(that season, plus the one before at half weight; full-season totals, so a few weeks after the
trade are included) and what came back. Deals and returns are from Wikipedia's transaction lists
for each season, completed from general knowledge where a list was unclear; player numbers are
from our own database, and from Hockey-Reference for 21 players no longer in it. Swaps of
established players and goalie trades are left out. The grades in `prospects` (A about a 1st-round
pick, B a 2nd, C a 4th) are our own judgement. `trade_price.py` turns them into the price range
and picks the teams that could suit a player.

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
Filter: `cayenneExp=gameTypeId=2 and seasonId<=YYYYYYYY and seasonId>=YYYYYYYY`, with
`isAggregate=false`, `isGame=false` and a JSON `sort`. The API is undocumented; since about
2026-12-17 it answers 400 "Unsupported request" to the older `seasonId=YYYYYYYY` form. Rows are aggregated over all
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

## Lineups

    uv run nhl-ingest boxscores   # also the last step of `nhl-ingest run`

- `/gamecenter/{id}/boxscore` → `core.game_player`: who dressed, ice time, the starting goalie.
  Each finished regular-season and playoff game once; a game that is not final is refused.
- Shift charts and play-by-play of each team's latest 10 games go to the game feed tables
  above. In 2026-27 the NHL's charts are missing or incomplete for about 4 games in 10. The
  newest two per team are asked for again; the API falls back to the team's earlier charts.
- MoneyPuck `lines.csv` of the season → `core.moneypuck_line`: time together and xG share.

These charts land in the tables RAPM reads. `nhl-model rapm` for the current season therefore
needs a full `nhl-ingest games --retry` first: otherwise it would fit on each team's latest games
only, and skip charts the NHL published late.

A failure in any of these does not fail `run`. The lines, the best lineup and the value estimate
for players without a contract on file are worked out in `services/api/src/nhl_api/lineups.py`.

## Player card photos

    uv run nhl-ingest images            # players not checked in 30 days
    uv run nhl-ingest images --refresh  # every current player
    uv run nhl-ingest images --placeholder <sha1>  # mark an arena photo NHL sends one player

| Source | Endpoint | Table |
| --- | --- | --- |
| NHL | `assets.nhle.com/mugs/actionshots/1296x729/{id}.jpg` | `core.player_image` |
| Wikidata | SPARQL `?p wdt:P3522 "{id}" ; wdt:P18 ?img` (P3522 = NHL.com player ID) | `core.player_image` |
| Wikimedia Commons | `w/api.php?action=query&prop=imageinfo&iiprop=url\|extmetadata` | `core.player_image` |

NHL answers every id with an image. Players without an action shot get a wide photo of a
team's arena (152 of 819 current players on 2026-12-11), so a 200 does not mean a photo of
the player. A placeholder is spotted by its SHA-1: served for two or more players, or
already in `core.action_shot_placeholder`. A team's arena photo that only one player gets
looks unique; mark it with `--placeholder`. Those players get a Commons photo when Wikidata
has one, its licence is free (CC BY, CC BY-SA, CC0, public domain), its title or
description has the player's full name side by side ("Trevor van Riemsdyk",
"VincentTrocheck"; nicknames such as Matt for Matthew do not match), and its title does
not show several players ("and", "&", "vs"). Otherwise the card shows the headshot. Rejected files are
kept with the reason in `commons_rejected`. The card credits the author and licence of a
Commons photo. Commons throttles after about 100 calls, so the client waits 3 s between
calls and honours `Retry-After`. A failed lookup is due again on the next run.

## The Odds API

`nhl-ingest odds` saves bookmakers' odds of the coming games for a betting model that is still being
built. No bets are placed, nothing is shown on the site, and no model reads the odds yet. They are
collected already because past odds are not available for free.

| What | Endpoint | When | Credits | Table |
| --- | --- | --- | --- | --- |
| Winner, total goals | `/v4/sports/icehockey_nhl/odds?regions=eu&markets=h2h,totals` | 09:00 UTC and 10 minutes before the two starts that cover the most games | 2 a call, at most 186 a month | `core.odds_fetch`, `core.game_odds` |
| Players' shots on goal | `/v4/sports/icehockey_nhl/events/{id}/odds?regions=us&markets=player_shots_on_goal` | an hour before each game; again 40 and 20 minutes before if there were none | 1 a game, at most 250 a month | `core.player_odds_fetch`, `core.player_odds` |

The free plan has 500 credits a month. When they run out, calls fail and the log says so.

- The puck line is left out to save credits: it follows closely from the winner and the total.
- Player names are kept as the bookmaker writes them. Matching them to our players is left to the model.
- A deploy, or one waiting for the nightly job, holds the five-minute timer: calls due then are lost.
- Closing odds cover only the games that start within 35 minutes after the two chosen starts.

Terms (the-odds-api.com/terms-and-conditions.html, read 2026-12-25): storing the data, showing it
on a site and training models are allowed; reselling it or passing it on as an API, feed or
download is not. So the raw odds must not get an endpoint of their own in `services/api`.
The format in the code follows the documentation and has not yet been checked against a live answer.

Left out: Kalshi (its terms forbid storing the data and using it in models), odds collected from
Flashscore (forbidden), old archives without a licence, and paid services.
