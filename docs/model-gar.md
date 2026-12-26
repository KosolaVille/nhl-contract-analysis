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

# Step 3: price per goal, value and categories

    uv run nhl-model value --season 20262027

1. Reliability and the projection error (RMSE of GAR per 60, all backtest seasons) are
   computed from `model.skater_gar`.
2. Every approved UFA/RFA contract is paired with what the player projected to at signing
   (seasons before the signing season; seasons turn over on 1 July). Least squares, no
   intercept: `(cap hit - minimum) / cap = price x GAR + rfa x is_RFA`. A 0-GAR player is
   worth the minimum.
3. Each contract in force in the season is valued: `minimum + price x cap x projected GAR`,
   with a 90 % interval from the projection error. Category, per position: Bargain
   (surplus in the top 10 %, at least 2 M$, and at least 60 % likely to beat the cap hit), Good value
   (surplus of at least 2 M$, at least 60 % likely, outside the top 10 %), Overpay
   (bottom 10 % and at least 60 % likely below the cap hit), Dead money (at least 60 %
   likely at or below replacement, cap hit over twice the minimum), otherwise Fair.
   During a season the value is the full-season projection; GAR earned so far is kept
   as `realized_gar`. From age 35 this season counts twice its share, unshrunk except for
   finishing and penalties.
4. Results go to `model.market_fit` and `model.contract_value` (top 4 components as factors).

Skaters only; goalies are step 5. Contracts of players without NHL history are skipped.

# Step 4: aging curves and development trend

`nhl-model backtest` now also tests, against the reliability-shrunk projection:

- `aging_curve`: the expected change in GAR/60 from the player's age in his latest season
  to his age in the target season (delta method per position; the curve for a target is
  estimated from season pairs before it only).
- `aging_curve+trend`: the same plus half of the player's own GAR/60 slope over his prior
  seasons ("does his production show development").

A logic that passes (5 of 8 seasons) and that Ville approves is switched on with
`nhl-model value --with aging_curve,trend`. It shows up as the `aging` component.

Categories now use the 50 % interval (`value_low50`/`value_high50`); the 90 % interval is
kept for display.

Known bias: birth dates exist only for current players, so these curves come from survivors.
Later contract years use another curve, see "Later contract years" below.

# Defence (Q22, Q24, Q25)

`nhl-model backtest` also tests, against the reliability-shrunk projection, and reports
F and D separately:

- `toi_prior` (Q25): noisy components are pulled toward a line in ice time, fitted on
  earlier seasons, instead of one position mean: a coach's trust is information.
- `defence_merits` (Q24): GAR with three extra components (all zero unless switched on in
  `Params`): `hd_defense` (high-danger xG against counted 1.5x), `blocks` (0.02 goals per
  block above the position average) and `usage` (0.01 goals per net defensive-zone start
  above average). The test asks whether measuring these helps predict future GAR.

Since 2026-12-10 (Ville's choice) `nhl-model value` fits the price per goal for forwards
and defence separately (D about 1.9x F); `--shared-price` brings back the one price of
before, and `--d-price-mult` only applies with it. The run prints both prices and the
category counts by position either way.

## Defencemen's minutes in the price (Ville 2026-12-25)

`role.py`. For defencemen the market fit has two more terms, hours a season at even strength
beyond 14 minutes a game (`ev_pct`) and short-handed (`sh_pct`):
`(cap hit - minimum) / cap = price x GAR + ev x hours + sh x hours + rfa x is_RFA`.
All four views, the categories and break-even use it; `--gar-only` prices as before. GAR
itself is unchanged: the job is the factor `role`, given in goals the league pays the same for.

- Why: GAR misses most of a defenceman's defending. Measured with the export of 2026-12-25,
  a D's projected GAR even has a slightly negative correlation with next season's 5v5 RAPM
  against (r about 0.1), while short-handed time points the right way (t = 3.4).
- `nhl-model calibrate`, deals priced from earlier signing seasons only: D UFA error 1.86 % ->
  1.33 % of the cap (n=82), D RFA 1.67 % -> 1.43 % (n=51). Forwards gained little, so they
  keep GAR alone. Prior RAPM on top of the minutes added nothing (1.42 -> 1.41 M$).
- What it is not: a measure of defending. Even-strength time follows offence and the
  coach's trust, and it did not help to predict next season's RAPM once GAR is known.
- Range: the job is forecast with its own error (`job_error`). Without it the 90 % range held
  73 % of the time for D since 2020-21; with it 88 % (2019-20 on).
- Dead money: GAR and job together at or below zero.
- Later seasons: the job ages by the same delta method as GAR.
- Next contracts are not touched: Deserved has its own price with ice time, and the market
  fit that Likely must beat stays on GAR alone.
- The eval baseline has a new key (`price_job`), so the first run has nothing to compare with.

# Break-even (Q27, Q28) and two refinements

`nhl-model value` now also writes, for every valued contract and each remaining season,
`model.contract_breakeven`: the cap (official, then +5 % a year), the break-even GAR
(`(cap hit - minimum) / (price per goal x cap)`), the expected GAR (today's projection
moved along the curve of "Later contract years" below), and both as goals, assists, points and minutes per game
(a linear map from GAR fitted per position on past seasons). `model.contract_value` gets
`payback_season` (first season expected >= break-even) and `success_pct`: of players of
the same position, within a year of his age and within 2 GAR of his projection, the share
whose next seasons (up to 3) averaged at least the break-even.

The aging curve did not improve one-season projections in the backtest, so it is not in
the value itself; break-even needs one because it looks years ahead.

## Later contract years

`later_years.py`. Break-even and the whole contract move the projection along a curve fitted for
exactly that: what players did 1 to 5 years after the model's own projection, with 0
GAR for those no longer in the league. The curve is in `later_years.json` (one per target
season, from earlier seasons only), because the database has neither the seasons before 2015-16
nor the birth dates of retired players. Refit it once a year with `nhl-model aging-fit`
(docs/development.md).

- Test: base seasons 2016-17..2023-24, everything fitted on earlier seasons, error of GAR over a
  full season 1-5 years after the first projected one. Error (rmse) F 9.67 -> 8.79, D 5.44 ->
  5.17; better in 8 of 8 base seasons for both. Forwards of 31 and over, 3-5 years ahead: the
  old curve was 6.0 GAR a season too high, the new one is 1.3 too low.
- Known weaknesses: good forwards aged 27-28 come out about 3 GAR a season too low 3-5 years
  ahead, where the old curve was about right. Good players under 25 are still too low.
- The bend at 30 was chosen on the same base seasons; the coefficients were not. A more
  flexible curve, or one that depends on how good the player is, did no better.
- Not changed: this season's projection, the season view and a defenceman's job, which still
  ages by the league's season-to-season changes. Deserved uses the curve only where its second
  version (`skater_next.py`, with its own forecast) is not in use.

Refinements:
- Projection error is measured per position, so a defenceman's interval is not widened
  by forwards' noise (categories were inconsistent between F and D).
- The market fit is also run with a youth term (years under 26 at signing). Teams pay
  young RFAs for growth the projection cannot see; without the term that premium leaks
  into the RFA coefficient and makes "RFA saving" negative. The run prints both fits.

# Forecast history (Ville 2026-12-25)

`model.contract_value`, `contract_value_view` and `next_contract` hold only the newest run.
Every `nhl-model value` run therefore also adds a copy of them, never replaced:

- `model.forecast_run`: when, which model version (`git_sha`), the options, the share of the
  season played, the cap and the market fit by position.
  `params.model_version` (from 2026-12-26) is a fingerprint of the files in `services/model/src`,
  data files such as `reported_talks.json` and print-only code included. Two runs with the same
  one, the same options and the same `gar_params` used the same model, so their values differ
  because of the data; `git_sha` also changes when only the site did.
- `model.forecast_value`: GAR, value, their 90 % ranges, surplus and category per contract and
  view. `view = 'projection'` is the forecast of the season's final GAR (with later years in
  `future_gar`; goalies have none, their later years are `gar_full`, else `gar`); `season`, `contract` and `to_date` are the site's three views.
- `model.forecast_next_contract`: deserved and likely contract. Leave out `extended` rows
  when scoring: the new deal was already known.

A candidate run (`--with ...`) is kept too; filter on `forecast_run.params`. A day can have
several runs; use the last one of each day. Leave out runs with `season_progress = 1`: a
finished season is not a forecast.

## Risers and fallers of the week (Ville 2026-12-25)

`/api/v1/movers` and the site's `/movers` page add up the changes in the whole-contract value
between consecutive runs of the last seven days (`services/api/src/nhl_api/movers.py`). A step
counts only when both runs have the same `model_version`, options, `gar_params` and cap and no
price moved more than 2 %; the drift below that is taken out of the change. A step where nearly
everyone who moved went the same way is left out too (a later season's cap, corrected old
statistics, `gar` rebuilt after `value` with new code), and so is a contract whose length was
corrected. The page says how many steps were left out. The reasons are the changes in the
projection's components; ice time is the replacement credit plus, for defencemen, the minutes
(the part of the value that GAR does not explain). Not recognised: a correction to a few players'
old statistics, which would show as their move.

# Next contract, second version (Ville 2026-12-25)

`skater_next.py` replaces the first version (ten nearest signed deals) for skaters when it
wins the walk-forward test, which `nhl-model value` runs and prints every time: each deal
signed since 2024-07 is predicted from deals signed in earlier months only. The result is in
`model.next_contract_test.walk_forward`. With under 150 signed deals, or a lost test, the
first version is used. Goalies are not affected.

- Likely: ridge regression for the length, then for log(cap hit / cap of the first season)
  given the length. `likely_low`/`likely_high` are the middle half of actual/predicted.
  The step from the log back to dollars has its own, never higher, factor for deals priced at
  8% of the cap or more (in full from 10%) when 15 such deals are signed. The price is Likely's
  own, before the same/new team and offer sheet factors. A Likely price below 8% does not move.
- Same team / new team (`likely_stay_*`, `likely_new_*`): Likely's regressions plus a 0/1 for
  "signed with his own team" (`re_signed_with_own_team` of the approved proposal), UFA deals
  only. Its two effects, price at the same length and years, move Likely to both sides. Likely
  itself does not use it: knowing the team did not lower the walk-forward error (1.05 against
  1.04 M$, 2026-12-25). Lengths end at 7 and 6 years. Under 30 deals on a side: no estimate.
- RFA with a new team = offer sheet: Likely at up to 6 years times `OFFER_FACTOR`, a judgement
  on three offer sheets. Look at it again when new ones are signed. The other way out is a
  trade: 60 of 240 RFA deals were signed with a team he had joined since the last season
  began, 4% (standard error 3%) dearer at the same length than the rest, so it has no number.
- Reported talks (`talks.py`, `reported_talks.json`, `likely_reported`): an offer a player has
  turned down is a floor and his ask (or the maximum contract) a ceiling; Likely is the mean of
  the model's lognormal (sd 0.2, from the walk-forward test) between them. The length is used
  only when both sides have named the same one. Rumours, so never in `contracts.contract`, and
  never in the walk-forward test. Update the file by pull request when news change; entries of
  players who have signed do nothing. Only named reports of offers and asks, no projections.
- Tried for stars and leverage on 2026-12-25 and left out, since none lowered the walk-forward
  error (1.04 M$): a premium for stars over 31, a jump in RFA prices after the Carlsson offer
  sheet of July 2026 (removes a bias of 0.4 M$ but not the error, and would lift Snuggerud
  and Quinn past what is reported), RFAs a year from free agency, a steeper top end.
- Performance bonuses (`performance_bonuses.json`, `BONUS_SHARE`): the cap hit of a one-year deal at
  35+ leaves them out (Zuccarello 1.0 M$ and up to 5.5 in bonuses), so Likely is fitted to cap hit
  + 3/4 of the maximum. Leaving out one player at a time, the error for stars of 36+ (60 points,
  n=7) fell from 2.22 to 1.29 M$; for players under 36 the
  walk-forward error stayed at 1.01 M$. Longer deals at 35+ (n=17) got better too, 1.42 to 1.15 M$. Deserved and the first
  version still use the cap hit. Rumours no, reported contract terms yes; add new deals there.
- Likely's length: at most two years from 37.5 and one from 39.5 (`OLD_AGE_TERM`).
- Deserved: GAR forecast directly for each season ahead, priced with ice time (even strength
  above a fringe role, and short-handed) by position. Ice time does not improve the GAR
  forecast; it is in the price because GAR misses most of a defenceman's defending.
- Star premium: a second step after the price, so nobody below the line moves. Standing = the
  smaller of GAR against the position and price against all skaters, in standard deviations.
  Fitted on UFA deals of 3+ years signed by age 32 above 1.5; capped at the best standing in
  them; fades out at 34. Without 8 such deals there is none. `deserved_star` is its size.
- Length limits by size, age 37 and one year at the minimum: `next_contract.longest_term`.
- Test new ideas with the walk-forward test, never leave-one-out: the latter hides that the
  first version cannot follow a rising market. The version was picked on the same deals the
  test uses, so expect a slightly larger error on new ones.

# Accuracy page (Ville 2026-12-25)

`/accuracy` on the site, `GET /api/v1/accuracy`. Every `nhl-model value` run replaces two tables:

- `model.deal_test`: the walk-forward test above, deal by deal. `paid` and `predicted` include
  the counted share of performance bonuses; `simple_guess` is the first version's prediction.
- `model.range_test`: `calibrate`'s coverage in dollars per past season, skaters and goalies.

The page also lists forecasts from `forecast_next_contract` against contracts signed later: the
newest baseline run before the signing day whose number the site showed
(`forecast_run.likely_shown`), reported talks included. Deals without a signing date are left out. Rows need a new contract
record with its signing date, so a prediction shows up once the contract is approved.

# 5v5 RAPM (Ville 2026-12-10)

    uv run nhl-model rapm --from-season 20152016 --to-season 20262027
    uv run nhl-model backtest-impact          # prints rapm_ev for all, F and D

Built from the game feeds (`nhl-ingest games`, `nhl-ingest moneypuck-shots`, see
data-sources.md). Method in `nhl_model/rapm.py`: 5v5 stints cut at every line change and
faceoff, MoneyPuck xG per shot, two weighted rows per stint (each team attacking), ridge
on players with lambda by five-fold cross-validation over games; home ice, zone start
(O/D/N faceoff or on the fly) and score state (-2..+2) as unpenalized covariates.
Results: `model.skater_rapm` (xgf60, xga60 per player and season) and `model.rapm_build`
(lambda, covariates, data checks).

The run prints two checks on the join of MoneyPuck shots to NHL shifts, and warns if
either fails: MoneyPuck goals found in the play-by-play at the same second (expect over
90 %) and MoneyPuck 5v5 shots that fall in a 5v5 stint (expect over 90 %).

Candidate `rapm_ev` (off by default): ev_offense = xgf60 x 5v5 hours, ev_defense =
-xga60 x 5v5 hours, in place of the on/off share; players without RAPM keep on/off.
`backtest-impact` judges it against the next season's actual on-ice impact. To test it
in the eval gate as well: `nhl-model gar --rapm-ev ...`, then `nhl-model value`.
It goes public only if it passes and Ville approves.
