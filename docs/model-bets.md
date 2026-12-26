# Bet models

Chances for what bookmakers offer: winner, puck line, total goals, team goals, first period, a game
level after 60 minutes, and players' shots on goal. **No bets are placed, nothing is on the site and
nothing runs on the server yet.** The bookmakers' odds are collected since PR 133
([data-sources.md](data-sources.md#the-odds-api)); whether the model beats them is not known.

## One game, every bet

`services/model/src/nhl_model/game_sim.py` plays the game in half-minute steps. The scoring rate depends
on the lead and the time (`Tempo`, counted from past goals): a team one goal behind scores 1.4
to 2.3 times the average rate in the last two minutes, and the team ahead 3.6 to 6.3 times, mostly into the empty net.

The input is the winner forecast the site already shows and a mean of total goals (the league's scoring
and both teams' form). `solve` finds the two teams' strengths that give exactly those, so the bets
cannot disagree with the forecast or with each other. A bookmaker's winner and total odds can go
in instead: the result is what those two say the other markets should be worth.

## Players' shots

`player_shots.py`: a log-linear Poisson mean from the player's last 5, 20 and 80 games (half-lives;
shots, attempts, ice time), home ice and the shots the opponent allows.

## Test

`nhl-model bet-fit --export DIR --through 20252026 [--save FILE]`, with the exports of `game-fit`; about
four minutes. Each season is predicted by a fit on the seasons before it, from what was known in the
morning. Log loss, lower is better; 2018-19 to 2025-26 (9,631 games), and 2026-27 so far.

"Without the teams" is how often the bet won before. For goals it is a game of two average teams at the
league's scoring of that day, because scoring has gone up and an old frequency is too easy to beat.
For shots it is the player's own average.

| | Model | Without the teams | Better by (standard error) | 2026-27 |
|---|---|---|---|---|
| Winner | 0.6638 | 0.6911 | 0.0273 (0.0026) | 0.6613 / 0.6935 |
| Won by two or more | 0.5865 | 0.6062 | 0.0197 (0.0021) | 0.5722 / 0.6025 |
| Total goals, 5.5 and 6.5 | 0.6812 | 0.6866 | 0.0054 (0.0009) | 0.6852 / 0.6853 |
| A team's goals in regulation, 2.5 | 0.6686 | 0.6834 | 0.0148 (0.0014) | 0.6641 / 0.6822 |
| First period goals, 1.5 | 0.6886 | 0.6909 | 0.0023 (0.0005) | 0.6787 / 0.6801 |
| Level after 60 minutes | 0.5304 | 0.5302 | -0.0002 (0.0007) | 0.5347 / 0.5362 |
| Player's shots, 1.5 to 3.5 | 0.6339 | 0.6415 | 0.0076 (0.0002) | 0.6224 / 0.6321 |

- 2026-27 is not a clean test: the inputs and constants were chosen with it in sight, and so were most of
  those of the winner. Only games from here on are.
- Total goals show no gain so far in 2026-27.
- Bookmakers may count overtime in a team's goals. Check the rule before comparing with odds.
- A level game cannot be forecast: leave that bet out.
- The errors of the last row are too small: the lines of one player and the players of one game are not
  independent.
- A better log loss than an average says that the chances are sound, not that they beat a bookmaker.

Tried and left out because they did not help: referees, coaching changes, scratches, player tracking
(skating speed, zone time), pooled RAPM of the lineup, goalie saves, a star's absence, rivalry, rest,
standings, luck, start time and altitude.
