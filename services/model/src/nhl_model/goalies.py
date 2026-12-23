"""Goalie valuation: goals saved above replacement, by shot danger. Pure functions.

Decisions (Ville 2026-12-09, round 3): goalies are valued on GSAx (goals saved above
expected) split by shot danger, strongly shrunk, shown in goals (GAR) with wins beside.

- GSAx per danger level (low, medium, high) = expected goals faced - goals allowed, from
  MoneyPuck's all-situations goalie rows.
- Replacement level: goalies outside each team's top two by ice time, pooled over every
  complete season, as a GSAx rate per expected goal faced for each danger level. They are
  the goalies any team can find at the league minimum. GAR = GSAx minus what such a
  goalie would have saved against the same shots.
- Projection: per danger, the rate (GSAx per expected goal faced) of the three seasons
  before, the latest weighing most and each by the shots it holds, shrunk toward the
  league rate with a prior worth K expected goals faced. K comes from the spread of
  observed rates beyond what chance explains (method of moments), times a multiplier the
  backtest picks. Workload (expected goals faced) follows the same season weights.
- Range: the save rate's error and the workload's (Ville 2026-12-22). A season's GAR is his
  rate over replacement times the shots he faces, and how much a goalie plays is hard to
  foresee: on past seasons the workload missed by about 45 expected goals (some 17 games)
  for backups and starters alike, so its error is one number for everyone. The projection
  itself, and so the value, does not depend on it.
- The backtest predicts each complete season's GSAx from the three before (on the shots
  actually faced, so it tests the rate, not the workload) against the league rate alone.
  It passes, as the skater logics do, when the model is closer in at least 5 of 8 seasons.
  Goalie values are shown only when it passes.

Not in yet: an aging curve for goalies (the projection is flat over the contract).
"""

from __future__ import annotations

from dataclasses import dataclass
from math import sqrt

from nhl_model.backtest import GarBySeason
from nhl_model.features import SEASON_WEIGHTS, previous_seasons
from nhl_model.gar import GarRow
from nhl_model.valuation import Z50, Z90, Projection

DANGERS = ("low_danger", "medium_danger", "high_danger")
TOP_GOALIES = 2  # per team; the rest are the replacement pool
# A season enters the shrinkage estimate and the backtest with at least this many
# expected goals faced at that danger level (about 15 games for a starter overall).
MIN_XG_FIT = 5.0
# Backtest grid for the prior's strength (times the method-of-moments K).
K_MULTS = (0.5, 1.0, 2.0, 4.0)
BACKTEST_SEASONS = 8
PASS_SEASONS = 5
# Shown beside GAR (Ville: goals, with wins small). A common rule of thumb in hockey
# analytics; display only.
GOALS_PER_WIN = 6.0
# A projection needs at least this much expected ice time to enter the market fit.
MIN_FIT_TOI_SEC = 18_000


@dataclass(frozen=True)
class GoalieSeason:
    player_id: int
    season_id: int
    team: str
    toi_sec: float
    games: int
    xg: dict[str, float]  # expected goals faced per danger level
    goals: dict[str, float]  # goals allowed per danger level

    def gsax(self, d: str) -> float:
        return self.xg[d] - self.goals[d]


GoalieBySeason = dict[int, list[GoalieSeason]]


@dataclass(frozen=True)
class Shrinkage:
    mean: dict[str, float]  # league GSAx per expected goal faced
    k: dict[str, float]  # prior weight, expected goals faced
    replacement: dict[str, float]  # replacement GSAx per expected goal faced


def replacement_rates(seasons: GoalieBySeason) -> dict[str, float]:
    """GSAx per expected goal faced of the goalies outside each team's top two."""
    num = dict.fromkeys(DANGERS, 0.0)
    den = dict.fromkeys(DANGERS, 0.0)
    for rows in seasons.values():
        by_team: dict[str, list[GoalieSeason]] = {}
        for r in rows:
            by_team.setdefault(r.team, []).append(r)
        for team_rows in by_team.values():
            for r in sorted(team_rows, key=lambda r: r.toi_sec, reverse=True)[TOP_GOALIES:]:
                for d in DANGERS:
                    num[d] += r.gsax(d)
                    den[d] += r.xg[d]
    return {d: num[d] / den[d] if den[d] else 0.0 for d in DANGERS}


def league_rates(seasons: GoalieBySeason) -> dict[str, float]:
    out = {}
    for d in DANGERS:
        xg = sum(r.xg[d] for rows in seasons.values() for r in rows)
        out[d] = sum(r.gsax(d) for rows in seasons.values() for r in rows) / xg if xg else 0.0
    return out


def moment_k(seasons: GoalieBySeason, mean: dict[str, float]) -> dict[str, float]:
    """Prior weight per danger level: chance variance over true-talent variance.

    Goals allowed are close to Poisson around the expected goals, so a rate read from X
    expected goals has chance variance about 1/X. Whatever spread the observed rates show
    beyond that is talent (tau^2); the prior is worth K = 1/tau^2 expected goals. With no
    spread beyond chance, K is effectively infinite (everyone is league average)."""
    out = {}
    for d in DANGERS:
        rows = [r for rs in seasons.values() for r in rs if r.xg[d] >= MIN_XG_FIT]
        if len(rows) < 10:
            out[d] = 1e9
            continue
        w = [r.xg[d] for r in rows]
        rates = [r.gsax(d) / r.xg[d] for r in rows]
        # Weighted by shots, so the starters' rates (the ones that matter) set the spread.
        var = sum(wi * (x - mean[d]) ** 2 for wi, x in zip(w, rates, strict=True)) / sum(w)
        chance = len(rows) / sum(w)  # weighted mean of 1/X with weights X
        tau2 = var - chance
        out[d] = 1.0 / tau2 if tau2 > 1e-9 else 1e9
    return out


def fit_shrinkage(seasons: GoalieBySeason, k_mult: float = 1.0) -> Shrinkage:
    mean = league_rates(seasons)
    k = {d: v * k_mult for d, v in moment_k(seasons, mean).items()}
    return Shrinkage(mean, k, replacement_rates(seasons))


def gar_row(s: GoalieSeason, repl: dict[str, float]) -> GarRow:
    """One goalie season as a GarRow: components are GSAx per danger level."""
    comps = {d: round(s.gsax(d), 3) for d in DANGERS}
    replacement = sum(repl[d] * s.xg[d] for d in DANGERS)
    total = sum(comps.values())
    return GarRow(
        player_id=s.player_id,
        season_id=s.season_id,
        team=s.team,
        position_group="G",
        toi_all_sec=s.toi_sec,
        components=comps,
        total=round(total, 3),
        replacement=round(replacement, 3),
        gar=round(total - replacement, 3),
    )


def gar_by_season(seasons: GoalieBySeason, repl: dict[str, float]) -> GarBySeason:
    return {sid: [gar_row(s, repl) for s in rows] for sid, rows in seasons.items()}


def _used(history: list[GoalieSeason], target: int) -> list[tuple[float, GoalieSeason]]:
    by = {r.season_id: r for r in history}
    return [
        (w, by[sid])
        for w, sid in zip(SEASON_WEIGHTS, previous_seasons(target), strict=True)
        if sid in by and by[sid].toi_sec > 0
    ]


def shrunk_rates(
    used: list[tuple[float, GoalieSeason]],
    sh: Shrinkage,
    current: GoalieSeason | None = None,
    now_weight: float = 0.0,
) -> dict[str, float]:
    """GSAx per expected goal faced, per danger: the season-weighted rate of the seasons
    used (and this season, weighing now_weight), shrunk toward the league rate. The
    evidence is the weighted expected goals faced, against the prior's K."""
    out = {}
    for d in DANGERS:
        num = sum(w * r.gsax(d) for w, r in used)
        den = sum(w * r.xg[d] for w, r in used)
        top = max((w for w, _ in used), default=0.0)
        if current is not None and now_weight > 0:
            num += now_weight * current.gsax(d)
            den += now_weight * current.xg[d]
            top = max(top, now_weight)
        if den <= 0:
            out[d] = sh.mean[d]
            continue
        # Evidence: the weighted shots in units of the heaviest season, so a season that
        # counts 0.2 adds less than a full season's worth of certainty.
        shots = den / top
        k = sh.k[d]
        out[d] = (shots * num / den + k * sh.mean[d]) / (shots + k)
    return out


def projected_workload(used: list[tuple[float, GoalieSeason]]) -> dict[str, float]:
    """Expected goals he will face in a full season, per danger: the season-weighted mean."""
    wsum = sum(w for w, _ in used)
    return {d: sum(w * r.xg[d] for w, r in used) / wsum if used else 0.0 for d in DANGERS}


def season_sd(gar: float, xg: float, sigma: float, work_sd: float, left: float = 1.0) -> float:
    """Standard error of a season's GAR projected as gar on xg expected goals faced.

    sigma: sd of GSAx per sqrt(expected goal faced). work_sd: sd of the expected goals faced
    around the projection; each one is worth gar / xg, his rate over replacement.
    left: share of the season still to play. The chance in the shots to come scales as its
    root; the workload to come can miss in proportion to the games left."""
    if xg <= 0:
        return 0.0
    return sqrt(sigma**2 * xg * left + (gar / xg * work_sd * left) ** 2)


def project_goalie(
    history: list[GoalieSeason],
    target: int,
    sh: Shrinkage,
    sigma: float,
    current: GoalieSeason | None = None,
    progress: float = 0.0,
    work_sd: float = 0.0,
) -> Projection | None:
    """Full-season projection for target. sigma and work_sd: the save rate's and the
    workload's error, from the backtest (see season_sd).

    In season, this season's shots count in the rate like a fourth season, weighing as
    the latest (SEASON_WEIGHTS[0]) times the share played; the workload moves toward this
    season's pace by the share of the season played, like a skater's ice time."""
    used = _used(history, target)
    a = min(max(progress, 0.0), 1.0) if current is not None and current.toi_sec > 0 else 0.0
    if not used and a == 0.0:
        return None
    wsum = sum(w for w, _ in used)
    xg = projected_workload(used)
    toi = sum(w * r.toi_sec for w, r in used) / wsum if used else 0.0
    if a > 0.0:
        for d in DANGERS:
            pace = current.xg[d] / a
            xg[d] = pace if not used else (1 - a) * xg[d] + a * pace
        pace_toi = current.toi_sec / a
        toi = pace_toi if not used else (1 - a) * toi + a * pace_toi
    rates = shrunk_rates(used, sh, current if a > 0.0 else None, SEASON_WEIGHTS[0] * a)
    comps = {d: rates[d] * xg[d] for d in DANGERS}
    repl = sum(sh.replacement[d] * xg[d] for d in DANGERS)
    gar = sum(comps.values()) - repl
    spread = season_sd(gar, sum(xg.values()), sigma, work_sd, 1 - a)
    realized = realized_comps = None
    if a > 0.0:
        row = gar_row(current, sh.replacement)
        realized = row.gar
        realized_comps = dict(row.components) | {"replacement": -row.replacement}
    return Projection(
        player_id=(used[0][1] if used else current).player_id,
        target=target,
        position_group="G",
        toi_sec=round(toi, 1),
        components={d: round(v, 3) for d, v in comps.items()},
        replacement=round(repl, 3),
        gar=round(gar, 3),
        gar_low=round(gar - Z90 * spread, 3),
        gar_high=round(gar + Z90 * spread, 3),
        gar_low50=round(gar - Z50 * spread, 3),
        gar_high50=round(gar + Z50 * spread, 3),
        realized_gar=realized,
        realized_toi_sec=round(current.toi_sec, 1) if a > 0.0 else None,
        gar_full=round(gar, 3),
        realized_components=realized_comps,
    )


@dataclass(frozen=True)
class GoalieTest:
    k_mult: float
    seasons: list[tuple[int, int, float, float]]  # (season, n, sse_model, sse_league)
    better: int  # seasons where the model was closer
    passed: bool
    sigma: float  # sd of GSAx per sqrt(expected goal faced), model residuals
    grid: dict[float, int]  # k_mult -> seasons better
    work_sd: float = 0.0  # sd of the expected goals faced around the projected workload

    @property
    def n(self) -> int:
        return sum(n for _, n, _, _ in self.seasons)


def _season_errors(seasons: GoalieBySeason, sh: Shrinkage, target: int):
    """(n, sse_model, sse_league, sum of e^2/xg) for one held-out season."""
    history: dict[int, list[GoalieSeason]] = {}
    for sid in previous_seasons(target):
        for r in seasons.get(sid, []):
            history.setdefault(r.player_id, []).append(r)
    n = 0
    sse_m = sse_b = scaled = 0.0
    for r in seasons.get(target, []):
        xg_total = sum(r.xg.values())
        h = history.get(r.player_id)
        if not h or xg_total < MIN_XG_FIT:
            continue
        rates = shrunk_rates(_used(h, target), sh)
        actual = sum(r.gsax(d) for d in DANGERS)
        pred = sum(rates[d] * r.xg[d] for d in DANGERS)
        base = sum(sh.mean[d] * r.xg[d] for d in DANGERS)
        sse_m += (actual - pred) ** 2
        sse_b += (actual - base) ** 2
        scaled += (actual - pred) ** 2 / xg_total
        n += 1
    return n, sse_m, sse_b, scaled


def workload_error(seasons: GoalieBySeason, targets: list[int]) -> float:
    """Root mean square of (expected goals faced - projected), over the goalies of the target
    seasons projected for MIN_FIT_TOI_SEC or more. A goalie who did not play at all is not
    in it."""
    sq = []
    for target in targets:
        history: dict[int, list[GoalieSeason]] = {}
        for sid in previous_seasons(target):
            for r in seasons.get(sid, []):
                history.setdefault(r.player_id, []).append(r)
        for r in seasons.get(target, []):
            used = _used(history.get(r.player_id, []), target)
            if not used:
                continue
            toi = sum(w * x.toi_sec for w, x in used) / sum(w for w, _ in used)
            if toi >= MIN_FIT_TOI_SEC:
                sq.append((sum(r.xg.values()) - sum(projected_workload(used).values())) ** 2)
    return sqrt(sum(sq) / len(sq)) if sq else 0.0


def backtest(seasons: GoalieBySeason) -> GoalieTest:
    """The last BACKTEST_SEASONS complete seasons, each predicted from the three before.

    No look-ahead: for each held-out season the league rate and the prior are fitted on
    the seasons before it only, so the baseline is not scored on data it was fitted on.
    The prior's multiplier is picked on the first half of the seasons tested (least total
    error) and the gate counts all of them with that multiplier, so picking the best of
    the grid does not by itself pass the gate."""
    targets = [s for s in sorted(seasons) if any(p in seasons for p in previous_seasons(s))]
    targets = targets[-BACKTEST_SEASONS:]

    def results(mult: float):
        rows, scaled_sum, n_sum = [], 0.0, 0
        for t in targets:
            before = {sid: rows_ for sid, rows_ in seasons.items() if sid < t}
            n, sse_m, sse_b, scaled = _season_errors(seasons, fit_shrinkage(before, mult), t)
            if n:
                rows.append((t, n, round(sse_m, 3), round(sse_b, 3)))
                scaled_sum += scaled
                n_sum += n
        return rows, (sqrt(scaled_sum / n_sum) if n_sum else 1.0)

    by_mult = {m: results(m) for m in K_MULTS}
    grid = {m: sum(1 for _, _, a, b in rows if a < b) for m, (rows, _) in by_mult.items()}
    half = max(1, len(targets) // 2)

    def early_error(m: float) -> float:
        return sum(a for _, _, a, _ in by_mult[m][0][:half])

    # Ties go to the stronger shrinkage.
    best = min(K_MULTS, key=lambda m: (early_error(m), -m))
    rows, sigma = by_mult[best]
    better = grid[best]
    work_sd = round(workload_error(seasons, targets), 2)
    return GoalieTest(best, rows, better, better >= PASS_SEASONS, round(sigma, 4), grid, work_sd)
