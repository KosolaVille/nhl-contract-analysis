# 0001 — Codex: audit the backtest look-ahead hypothesis, then write acceptance tests

- **Model:** OpenAI GPT-6.2-Sol via Codex CLI (reasoning effort high)
- **Base:** the main commit that merged PR 84 (which adds this card). The local Claude records
  the exact SHA in its report. Code under audit is unchanged from `6d8e5b3`.
- **Branch:** `codex/0001-reliability-leak`
- **Allowed paths (write):**
  - `services/model/tests/acceptance/**` (new folder; add an empty `__init__.py` only if pytest
    needs it)
  - `docs/agent-tasks/reports/0001-codex.md`
- **Read-only:** everything else. Do not commit or push; the local Claude does. Do not change `services/model/src/**`.
- **Checks:** `uv run ruff check . && uv run ruff format --check .` and `uv run pytest services/model`

## Background

The backtest (`services/model/src/nhl_model/backtest.py`) asks whether a projection of a
player's GAR per 60 in season t, made from seasons t-3..t-1, beats a baseline. Gemini raised a
hypothesis (not verified): `reliability()` fits its shrinkage weights, position means and
replacement means from **all** seasons, and `cli.py backtest` passes that one fit to every
target season. If so, the projection for 2018-19 is shrunk with weights that were measured
partly on 2019-20..2025-26 data, which is look-ahead and flatters the shrunk projector.

Production use in `pipeline.py` (projecting the future from all complete seasons) is not
look-ahead by itself. But `pipeline.py` also takes the interval width from
`projection_rmse(shrunk, gar)` with the same all-season fit, which may make the intervals too
narrow. Include that in the audit.

## Part A — audit (report only)

Write `docs/agent-tasks/reports/0001-codex.md`:

1. Verdict on the hypothesis for `reliability()`, labelled reproduced / traced / hypothesis,
   with file:line references and what would overturn it.
2. The same check for every other fitted quantity a backtest or interval uses:
   `reliability_blended()`, `toi_prior_projector()` (its fitted lines), `measured_with()`,
   `projection_rmse()` as called from `pipeline.py`, and the means in `Reliability`.
3. Size, if you can show it without a database: on a small synthetic `GarBySeason` (built in
   the report or a test), the difference in `season_error` between an all-season fit and a
   past-only fit. No database, no network, no NHL API.
4. Anything else in `backtest.py` that leaks future data, labelled the same way. Ideas outside
   look-ahead go in a short "not in scope" list.

## Part B — acceptance tests for the fix (write from this spec, not from any implementation)

The cloud Claude will implement, in `nhl_model.backtest`:

- `reliability_before(gar: GarBySeason, target: int, fit=reliability) -> Reliability`
  returns `fit({s: rows for s, rows in gar.items() if s < target})`. So weights come only from
  season pairs (s, s+1) where both seasons are before `target`, and means and replacement
  only from seasons before `target`.
- `walk_forward(gar: GarBySeason, fit=reliability, make=shrunk_projector) -> Projector`
  returns a projector that, for target t, projects with `make(reliability_before(gar, t, fit))`.
  The fit is computed at most once per target. Same pattern as `curve_before()` in
  `nhl_model/aging.py`.

Write tests in `services/model/tests/acceptance/test_0001_walk_forward.py` that pin:

1. **No future data:** changing, adding or deleting any rows in seasons >= t does not change
   `reliability_before(gar, t)` or the projection `walk_forward(gar)(history, t)`.
2. **Past data matters:** changing a row in a season < t that is in a counted pair does change
   the weight.
3. **Equivalence:** `reliability_before(gar, t)` equals `reliability()` on the truncated dict.
4. **Hand-computed case:** a tiny `GarBySeason` (3 to 4 seasons, a few players, one position)
   where you compute the expected weight, mean and replacement **by hand from the spec and the
   module docstring** and write the numbers in the test. Do not get expected values by running
   code.
5. **Backtest wiring:** `compare(naive_projector, walk_forward(gar), gar)` gives, for each target,
   the same error as projecting that target with a fit on the truncated dict.
6. **Edge cases:** no season before t (the fit is `reliability({})`: empty weights, means and
   replacement, so `shrunk_projector` returns 0 minus the blended replacement of the player's
   own history; pin that, or document what you expect instead and why), and a target with only one prior season.

Because the functions do not exist yet, mark every test
`@pytest.mark.xfail(strict=True, raises=ImportError, reason="card 0001: not implemented")`
and import the new names inside each test body (never at module level). CI then stays green, a wrong implementation fails
loudly, and the implementation PR must remove the marks.

Use only synthetic `GarRow` data built in the test (see `services/model/tests/test_backtest.py`
for how existing tests build rows). Keep the file under ~250 lines; no fixtures from disk.

## Acceptance criteria

- Only allowed paths changed; checks above pass (xfail counts as pass).
- Report has a labelled verdict for each item in Part A.
- Every test in Part B maps to one numbered spec item above (name or comment says which).
- Hand-computed numbers show the arithmetic in a comment.

## Handoff

Head SHA, check output, the verdict in one line, and anything in the spec you think is wrong.
