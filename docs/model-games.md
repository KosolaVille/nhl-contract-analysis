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

# Playoff chances after a trade

`/trade-simulator` on the site, `GET /api/v1/season-outlook`, tables `model.season_outlook` and
`model.playoff_chance` (one row a day and team, to compare with how the season ends). The same
`nhl-model game-forecast` run builds them.

- The game model's log-odds are additive, so a team is one number: form, usual lineup, goalies.
- The browser (`playoffOdds.ts`) plays the games left 5,000 times, with and without the trade and
  with the same luck. Each run also draws how far every team is from its number (`SPREAD`).
- Tie-breakers: regulation wins, then regulation and overtime wins, then at random.
- A new man plays if he usually gets more ice time than the last man in; a replacement-level
  call-up fills an empty place. The two goalies with the most of the last ten starts share the
  games. Picks and prospects change nothing.
- The range is 80%: the weight of lineups (30% standard error, goalies 80%, so no effect is inside it) and each moved
  player's own estimate.

## Test

`nhl-model playoff-test --export DIR`, with the exports of `game-fit`. On 25 December, 25 January
and 1 March of a past season the strengths are frozen, with a game model fitted on the seasons
before. 2018-19 and 2021-22 to 2025-26, 573 team chances; 2019-20 and 2020-21 only in the game rows.

| Brier score, lower is better | 25 Dec | 25 Jan | 1 Mar |
|---|---|---|---|
| Points so far, all teams equal from here | 0.1204 | 0.0970 | 0.0786 |
| As on the page | 0.1082 | 0.0933 | 0.0707 |

| Chance given | Teams | Average chance | Made it |
|---|---|---|---|
| under 10% | 167 | 2% | 5% |
| 10-30% | 70 | 19% | 16% |
| 30-50% | 50 | 40% | 36% |
| 50-70% | 43 | 59% | 58% |
| 70-90% | 69 | 82% | 80% |
| over 90% | 174 | 98% | 98% |

- Of 288 playoff teams 251 had a chance over 50%; 244 held a spot on that day. The model adds
  little to who makes it, more to how sure that is.
- Lineup changes after the cutoff moved results 1.17 times what the model says (standard error
  0.30) from the deadline on, 1.41 (0.24) from Christmas. These are all changes, injuries too, not
  trades alone. The page uses 1.
- Goalies: 0.64 (0.80) from the deadline, -0.34 (0.61) from Christmas. Not shown to matter over
  the rest of a season, so their range is wide.
- The three dates of a season share teams, so 573 is far fewer independent cases. `SPREAD` and the
  overtime numbers were chosen on these same seasons, as were the game model's inputs, so the
  tables flatter the model. Without `SPREAD` the 70-90% group made it only 72% of the time.
- 2020-21 began in January, so it has only the deadline.
- Past regulation the favourite keeps about 0.4 of his edge (`CHANCES`). A skater's GAR per hour
  ends up 0.3 (`SKATER_SD`) from the estimate, luck of the season taken out.
