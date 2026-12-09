# Valuation model, step 2: GAR and the backtest

Decisions behind this (Ville, 2026-12-09): the headline value is on-ice impact in goals,
converted to dollars at what the league pays per goal (step 3). Value is measured above
replacement level. Components are weighted by how well they repeat season to season.
A new logic is accepted only if it beats the baseline in at least 5 of the 8 seasons
2018-19..2025-26, and Ville approves it.

## Commands

    uv run nhl-model gar --from-season 20152016 --to-season 20252026
    uv run nhl-model backtest

`gar` reads `core.moneypuck_skater_season` (regular season; situations all, 5on5, 5on4,
4on5) and writes `model.skater_gar`. `backtest` reads `model.skater_gar`, prints each
component's reliability and the per-season error of the naive and the reliability-shrunk
projection, and records the run in `model.backtest_run`.

## Components (goals)

| component | how |
|---|---|
| ev_offense | 5v5 on-ice xGF/60 minus the team's rate without him, times his 5v5 hours |
| ev_defense | the same for xGA (fewer against is positive) |
| finishing | goals minus xG on his own shots |
| powerplay | 5v4 on-ice xGF/60 vs the team's 5v4 rate without him |
| penalty_kill | 4v5 on-ice xGA/60 vs the team's 4v5 rate without him |
| penalties | (drawn - taken) x 0.17 goals |
| puck | (takeaways - giveaways) above the position average for his ice time, x 0.01 goals |

The on/off components are divided by the skaters on the ice (5, or 4 on the penalty kill):
the on-ice difference belongs to all of them. Without this the first run (2026-12-09)
gave top players 50-70 GAR, with up to 30 from the power play alone.

Replacement level: the per-60 total of players outside each team's top 12 F / 6 D by 5v5
time. The two per-event values are starting points for the backtest to check.

Known approximations: a traded player is compared with his last team only; MoneyPuck
column names for penalties, takeaways and giveaways are read from the stored CSV row
(`penaltiesDrawn`, `penalties`, `I_F_takeaways`, `I_F_giveaways`) and count as zero if absent.
