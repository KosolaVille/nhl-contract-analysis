# 0001 — Backtest look-ahead audit

Base SHA `0247bfb3a1706c9c9f73a59a46609f52d01777a7` (PR 84 merge).
Head SHA `set by local Claude`.

## Findings

Line references are relative to `services/model/src/nhl_model/` at the base SHA.
The relevant cutoff for evaluating a forecast for season `t` is `season_id < t`.

- **Traced — `reliability()` leaks into the CLI backtest.** The CLI fits on
  all loaded complete seasons and reuses the fitted projector for every target
  (`cli.py:502–505`). The fit pools eligible, same-position player pairs from
  consecutive seasons across its input (`backtest.py:63–96`). A historical
  target can therefore contribute to its own weight through a pair ending in
  that target. Later seasons can contribute through additional pairs. A call
  path that refits for each target with both endpoints strictly before the
  target would overturn this verdict.
- **Traced — the component means leak through the same fit.** The means
  include every eligible row supplied to the fit, even a row with no
  consecutive partner (`backtest.py:70–77, 92–96`). The shrunk forecast reads
  them directly (`backtest.py:138–145`). `Reliability.replacement` has the
  same all-season cutoff, but the audited shrunk, TOI-prior, and valuation
  projectors subtract replacement blended from the player's own history
  (`backtest.py:145, 250`, `valuation.py:135–143, 171–172`). A per-target
  fit would overturn the component-mean finding. A forecast that consumes
  the fitted replacement mean would overturn the replacement finding.
- **Traced — `reliability_blended()` leaks when used by either CLI backtest.**
  Its regressors use prior history, but the slope pools responses from every
  season in the supplied dataset. It also inherits the means and replacement
  from `reliability()` on that dataset (`backtest.py:99–132`). Both CLI
  comparisons construct this projector once (`cli.py:523–525, 546–551`).
  A fit on rows strictly before each scoring target would overturn the verdict.
- **Traced — the TOI-prior lines use the correct cutoff.** The cached slope
  and intercept for each position and component use only rows from seasons
  before the target (`backtest.py:214–237`). The CLI still supplies the
  all-season `Reliability` for the shrinkage weights and the component-mean
  fallback (`cli.py:504, 523–525`, `backtest.py:239–250`). A target or later
  row reaching the line fit would overturn the line verdict. Supplying
  target-specific reliability would remove the inherited leak.
- **Traced — `measured_with()` inherits leakage from its factory.** The
  wrapper substitutes alternative rows using the player and season already
  present in each history row. It calls its factory once with the full
  alternative dataset (`backtest.py:255–269`). The defence-merits, impact-grid,
  role-replacement, defence-offence-floor, and RAPM callers fit reliability
  on that full input (`cli.py:349–353, 527–531, 559–563, 575–577, 604–607,
  616–619`). A factory that fits on the alternative seasons before each
  target would overturn this verdict.
- **Traced — both pipeline RMSE estimates score forecasts with an all-season
  fit.** The pipeline creates one shrunk projector and passes it to the
  pooled and position-filtered RMSE calls (`pipeline.py:163–172`). The RMSE
  helper supplies only prior player rows to the projector and uses the
  target's GAR and ice time for scoring (`backtest.py:188–204`). Thus the
  leakage is in the supplied projector for each historical RMSE target.
  The resulting sigma scales the forecast interval half-widths
  (`pipeline.py:194–215`, `valuation.py:187–202`). A projector fitted before
  each historical RMSE target would overturn the calibration verdict.
  The same all-complete-season fit is appropriate for a production forecast
  whose target is after every fitted season. The pipeline also reuses it for
  historical signing projections (`pipeline.py:194–225`), which therefore
  cannot be treated as estimates made at signing.
- **Hypothesis — the real backtest scores are flattered and the intervals
  too narrow.** The code establishes the leak. Its effect on error can go
  in either direction, as the example below shows. On the same data
  snapshot, compare pooled and position-specific RMSE, target-level MAE,
  wins, and interval coverage from all-season and walk-forward fits.
  Equal or lower walk-forward error, or adequate coverage for the existing
  intervals, would overturn the corresponding claim of optimism.
- **Traced — other paths in `backtest.py`.** `season_error()`,
  `impact_correlation()`, and `_blend()` obtain projection histories from
  `previous_seasons(target)`. Target outcomes and ice time enter the
  scoring only. `compare()` and `compare_impact()` count wins after
  scoring (`backtest.py:39–53, 150–185, 313–352`, `features.py:50–52`).
  Target or later rows entering a forecast through those histories would
  overturn this finding. The CLI aging candidates fit their curves on
  earlier seasons and inherit the leaked shrunk base projector
  (`aging.py:125–149`, `cli.py:513–516`); a walk-forward base would remove
  that leak. `rate_noise()` pools consecutive pairs from its full input
  and would need an as-of cutoff if scored historically
  (`backtest.py:362–389`). In the pipeline's in-progress season path,
  the input is already sliced before the current target and the fitted
  noise is used for the current season view (`pipeline.py:145–150,
  277–286`, `valuation.py:230–251`). A target-or-later pair reaching that
  fit in this path would overturn the cutoff finding.

## Synthetic size

**Traced by arithmetic.** Take three forwards with 72,000 seconds each per
season, replacement zero, and every component except `ev_offense` zero.
Use the following `ev_offense` rates in goals per 60.

| Season | Player 1 | Player 2 | Player 3 |
| --- | ---: | ---: | ---: |
| 2021–22 | 0 | 1 | 2 |
| 2022–23 | 0 | 2 | 1 |
| 2023–24 (target) | 0 | 2 | 1 |

The forecast uses the 2021–22 and 2022–23 rows. The renormalized blend is
`(0.5 * latest + 0.3 * oldest) / 0.8`, giving `(0, 1.625, 1.375)`.
The component mean is 1 in both fits. The past-only Pearson correlation
is `1 / 2 = 0.5`. Pooling the second pair adds 2 to the centered
cross-product sum and 2 to each centered sum of squares. The all-season
weight is `3 / 4 = 0.75`.

| Fit | Forecasts (GAR per 60) | `season_error` (GAR per 60) | Target RMSE (GAR per 60) |
| --- | --- | ---: | ---: |
| Past only | 0.5, 1.3125, 1.1875 | 0.458333 | 0.502597 |
| All seasons | 0.25, 1.46875, 1.28125 | 0.354167 | 0.375867 |

All-season MAE is lower by `5 / 48`, or `0.104167 GAR per 60`. Equal ice
time makes the weighted MAE the arithmetic mean of the three absolute
errors. Replacing only the target rates with `(0.5, 1.3125, 1.1875)` reverses
the effect. Past-only MAE and RMSE are both zero, and all-season MAE and
RMSE rise to `0.058059` and `0.062219`. Running the following against the
base and obtaining different results would overturn the arithmetic.

```python
from nhl_model.backtest import projection_rmse, reliability, season_error, shrunk_projector
from nhl_model.gar import COMPONENTS, GarRow

first, second, target = 20212022, 20222023, 20232024


def rows(season, rates):
    results = []
    for player, rate in enumerate(rates, start=1):
        components = dict.fromkeys(COMPONENTS, 0.0)
        components["ev_offense"] = 20 * rate
        total = components["ev_offense"]
        results.append(GarRow(player, season, "AAA", "F", 72_000, components, total, 0, total))
    return results


past = {first: rows(first, (0, 1, 2)), second: rows(second, (0, 2, 1))}
for actual in [(0, 2, 1), (0.5, 1.3125, 1.1875)]:
    gar = {**past, target: rows(target, actual)}
    for training in [past, gar]:
        projector = shrunk_projector(reliability(training))
        print(season_error(projector, gar, target), projection_rmse(projector, gar, [target]))
```

## Out of scope

- Goalie valuation, changes to GAR definitions and thresholds, and market
  price fitting.
- Changes to interval formulas and player valuation. The effect on the
  model eval and Ville's eye-test list remains unmeasured.

## Checks and handoff

The pinned source was read through GitHub. The synthetic calculation
was cross-checked in JavaScript without a database, network call, or
NHL API. Local shell reads were blocked by sandbox policy. No Python
checks ran. Local Claude should record the output of `uv run ruff check .`,
`uv run ruff format --check .`, and `uv run pytest services/model`, and
verify the diff contains only the report and acceptance test. The next
implementation should remove the strict xfail marks and verify the
tests against the implemented functions.
