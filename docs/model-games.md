# Game forecasts

`/games` on the site, `GET /api/v1/game-forecasts`, table `model.game_forecast`. The idea (Ville
2026-12-25): forecast a game from the players in the lineup, show what each one adds and what he
is paid, and let the visitor swap players and goalies.

## Model

A logistic regression in `services/model/src/nhl_model/game_model.py`; its docstring lists the
inputs. Team form comes from this season's games, the players' quality from goals above
replacement in the three seasons before, as in the contract values. The fitted weights and the
teams, goalies and ice times at the end of 2025-26 are in `game_model.json`.

- `nhl-model game-forecast --season 20262027` replays the season's box scores
  (`nhl-ingest boxscores`) and shots (`nhl-ingest moneypuck-shots`) on that state and forecasts
  the next seven days. `deploy/morning.sh` runs it once the
  night's games are over. A game's row is replaced until
  the game starts and never after.
- `nhl-model game-fit --export DIR --through 20252026 --save FILE` fits it again from CSV
  exports. Do this once a summer; the forecast refuses any season but the next one. Then
  update the test numbers on the two pages.

The lineup is the one that played last, without players who have left the team, and the goalie is
a guess. The page redoes the sum in the browser (`services/frontend/src/gameForecast.ts`).

## Test

Each season forecast with a model fitted only on the seasons before it. Log loss, lower is better.
"As on the page" uses the last lineup and the guessed goalie; "real lineup" the ones that played.

| | Games | Home ice only | Team form | As on the page | Real lineup |
|---|---|---|---|---|---|
| 2018-19 to 2025-26 | 9,722 | 0.6909 | 0.6652 | 0.6634 | 0.6628 |
| 2026-27, first games | 600 | 0.6933 | 0.6629 | 0.6609 | 0.6616 |

The real lineup beat team form in seven of eight seasons, the page's version in five. The
difference on 2026-27 is within chance. The favourite won 59.6% of the 9,722 games as on the page.

The weights never saw the season they are tested on, but the choice of inputs and settings did:
they were picked by looking at 2018-19 to 2025-26, so those numbers flatter the model somewhat.
Only 2026-27 is a clean test.

Tried and left out because it did not help: travel, shift workloads, special-teams and style
matchups, stars against depth, line continuity, boosted trees, a separate overtime model.
