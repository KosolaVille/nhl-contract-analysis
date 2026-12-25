# Paper bets

Would the model's forecasts have beaten the bookmakers? (Ville 2026-12-26.) **No real bets are
placed**, and nothing in the code can place one. Not on the site yet.

## Rules

Written down before the first bet, so that they cannot be fitted to the results.

- Three markets: winner (overtime and shootout included), puck line (±1.5) and total goals.
- Decided once, at 09:00 UTC (if that call fails, from the day's first one that works before
  15:00), from the morning's forecast and the odds of that moment, for the
  games before the next 09:00. Never changed afterwards. No odds or forecast that morning = no bets.
- The line is the one most books offer, from at least three books. The market's chance is the
  middle one of the books, each with its margin removed in proportion.
- One unit on a side whose expected return is at least 3% at the middle price. At most one bet a
  market.
- The return is counted at the middle price. The best price of that moment is kept
  beside it: it needs an account at every book.
- Every market looked at is saved in `model.paper_bet`, bet or not. Another limit than 3% can be
  tried later on the same rows, but that is then a fit and not a test.
- A game moved by more than 36 hours returns its bets.

## Reading the results

- Return per bet is mostly luck for a long time: with 250 bets near even odds its standard error
  is about 6 points, so a 5% return is not proof of anything.
- **Return by the closing odds** asks whether the price was better than the market's own estimate just
  before the game. It has far less luck in it. Above zero over a few hundred bets is the first
  real sign; below zero, a profit is probably luck. Only the games that a closing call covers
  have it (within 45 minutes of the start).
- **Log loss, model minus market**, uses every game. Below zero = the model knows more than the
  bookmakers.

`nhl-model paper-bets --season 20262027` prints all three, each with its standard error. The three
bets of one game are not independent, so do not add them up as if they were.

## Model

`services/model/src/nhl_model/bet_model.py`, fitted numbers in `bet_model.json`. The winner comes
from the [game model](model-games.md). Total goals: league scoring and both teams' form. The puck
line follows from the chance to win. Fit it again each summer after `game-fit`:
`nhl-model bet-fit --export DIR --through 20262027 --save FILE`.

Each season forecast with a model fitted only on the seasons before it, as on a game-day morning.
Log loss, lower is better.

| | Games | How often it happened before | League scoring only | Model |
|---|---|---|---|---|
| Total goals (5.5 and 6.5), 2018-19 to 2025-26 | 9,722 | 0.6905 | 0.6864 | 0.6813 |
| Puck line (both sides), 2018-19 to 2025-26 | 9,722 | 0.6063 | | 0.5859 |
| Total goals, 2026-27 | 600 | 0.6896 | 0.6851 | 0.6850 |
| Puck line, 2026-27 | 600 | 0.6023 | | 0.5721 |

- Total goals beat league scoring in every season; pooled by 0.0051 (standard error 0.0008). In
  2026-27 the difference is nil so far.
- Goalies, lineups and back-to-backs did not help the total, nor did a separate model the puck line.
  These choices were made on the same seasons; only 2026-27 is a clean test.
- This shows that the chances are sound, not that they beat a bookmaker. Past odds are not
  available for free, so that is tested only from the first call on.

## Running

`deploy/odds.sh`, called every five minutes by `auto-deploy.sh`. `nhl-ingest odds` asks once in the
morning and just before the four start times that cover the most games: 5 calls x 3 credits x 31
days = 465 of the 500 free monthly credits. A failed call counts as one of the five. Without `ODDS_API_KEY` nothing happens.
`deploy/morning.sh` settles the bets.

Player bets (shots, saves) are left for later: they are asked game by game and would use up the
free credits.
