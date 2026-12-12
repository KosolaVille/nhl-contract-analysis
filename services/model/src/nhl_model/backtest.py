"""Backtest: does a projection logic predict next season's GAR better? Pure functions.

For each target season t, a projector sees only the player's GarRows from t-3..t-1 and
predicts his GAR per 60 in t. The error is the mean absolute error against the actual
GAR per 60, weighted by the player's ice time in t, over players with at least
MIN_TOI_SEC in t and at least one prior season.

A candidate logic passes when it beats the baseline in at least PASS_MIN_WINS of the
target seasons (Ville's rule, 2026-12-09: at least 5 of the 8 seasons 2018-19..2025-26).

Reliability (how well a component repeats from one season to the next) is the Pearson
correlation of its per-60 rate between consecutive seasons, per position group, over
players with MIN_TOI_SEC in both. A projection shrinks each component toward the
position mean by that much: noisy components (often defence) count for less.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from statistics import correlation, fmean

from nhl_model.features import SEASON_WEIGHTS, previous_seasons
from nhl_model.gar import COMPONENTS, GarRow, SkaterSeason

MIN_TOI_SEC = 30_000  # 500 minutes
PASS_MIN_WINS = 5
TARGET_SEASONS = [y * 10000 + y + 1 for y in range(2018, 2026)]

Projector = Callable[[list[GarRow], int], float]  # (history, target season)
GarBySeason = dict[int, list[GarRow]]


def per60(value: float, toi_sec: float) -> float:
    return value / toi_sec * 3600 if toi_sec else 0.0


def _blend(history: list[GarRow], target: int, value: Callable[[GarRow], float]) -> float:
    """Weighted per-60 rate over the prior seasons (0.5/0.3/0.2, scaled by ice time)."""
    by_season = {r.season_id: r for r in history}
    pairs = []
    for w, sid in zip(SEASON_WEIGHTS, previous_seasons(target), strict=True):
        r = by_season.get(sid)
        if r and r.toi_all_sec > 0:
            pairs.append((w * min(r.toi_all_sec / 72_000, 1.0), per60(value(r), r.toi_all_sec)))
    total = sum(w for w, _ in pairs)
    return sum(w * v for w, v in pairs) / total if total else 0.0


def naive_projector(history: list[GarRow], target: int) -> float:
    """Weighted prior GAR per 60, no shrinkage."""
    return _blend(history, target, lambda r: r.gar)


@dataclass(frozen=True)
class Reliability:
    weight: dict[tuple[str, str], float]  # (position, component) -> 0..1
    mean: dict[tuple[str, str], float]  # (position, component) -> mean per-60 rate
    replacement: dict[str, float]  # position -> mean replacement per 60


def reliability(gar: GarBySeason) -> Reliability:
    pairs: dict[tuple[str, str], list[tuple[float, float]]] = defaultdict(list)
    values: dict[tuple[str, str], list[float]] = defaultdict(list)
    repl: dict[str, list[float]] = defaultdict(list)
    index = {sid: {r.player_id: r for r in rows} for sid, rows in gar.items()}
    for sid, rows in index.items():
        nxt = index.get(sid + 10001, {})
        for pid, r in rows.items():
            if r.toi_all_sec < MIN_TOI_SEC:
                continue
            repl[r.position_group].append(per60(r.replacement, r.toi_all_sec))
            for c in COMPONENTS:
                values[(r.position_group, c)].append(per60(r.components[c], r.toi_all_sec))
            n = nxt.get(pid)
            if n and n.toi_all_sec >= MIN_TOI_SEC and n.position_group == r.position_group:
                for c in COMPONENTS:
                    pairs[(r.position_group, c)].append(
                        (
                            per60(r.components[c], r.toi_all_sec),
                            per60(n.components[c], n.toi_all_sec),
                        )
                    )
    weight = {}
    for key, xy in pairs.items():
        xs, ys = [x for x, _ in xy], [y for _, y in xy]
        try:
            weight[key] = max(0.0, min(1.0, correlation(xs, ys))) if len(xy) > 2 else 0.0
        except ValueError:  # constant input
            weight[key] = 0.0
    return Reliability(
        weight=weight,
        mean={k: fmean(v) for k, v in values.items()},
        replacement={k: fmean(v) for k, v in repl.items()},
    )


def reliability_blended(gar: GarBySeason) -> Reliability:
    """Shrinkage weights measured the way the projection uses them (candidate, 2026-12-10).

    reliability() correlates one season with the next, but a projection shrinks the
    weighted three-season rate, which repeats better. Here each weight is the regression
    slope of next season's rate on the blended prior rate (clamped to 0..1): the share of
    the blend that carries over. Means and replacement are as in reliability()."""
    base = reliability(gar)
    pairs: dict[tuple[str, str], list[tuple[float, float]]] = defaultdict(list)
    for target, rows in gar.items():
        history: dict[int, list[GarRow]] = defaultdict(list)
        for sid in reversed(previous_seasons(target)):
            for r in gar.get(sid, []):
                history[r.player_id].append(r)
        for r in rows:
            h = history.get(r.player_id)
            if r.toi_all_sec < MIN_TOI_SEC or not h:
                continue
            if h[-1].position_group != r.position_group:
                continue
            for c in COMPONENTS:
                x = _blend(h, target, lambda g, c=c: g.components[c])
                pairs[(r.position_group, c)].append((x, per60(r.components[c], r.toi_all_sec)))
    weight = {}
    for key, xy in pairs.items():
        if len(xy) < 3:
            weight[key] = 0.0
            continue
        mx = fmean(x for x, _ in xy)
        my = fmean(y for _, y in xy)
        vx = sum((x - mx) ** 2 for x, _ in xy)
        cov = sum((x - mx) * (y - my) for x, y in xy)
        weight[key] = max(0.0, min(1.0, cov / vx)) if vx > 0 else 0.0
    return Reliability(weight=weight, mean=base.mean, replacement=base.replacement)


def reliability_before(
    gar: GarBySeason, target: int, fit: Callable[[GarBySeason], Reliability] = reliability
) -> Reliability:
    """The fit as it could have been made before `target`: seasons before it only.

    Weights then come only from season pairs whose both seasons precede the target, and
    means and replacement only from seasons before it (AGENTS.md: a backtest for t may
    only use data from before t, fitted parameters included)."""
    return fit({s: rows for s, rows in gar.items() if s < target})


def shrunk_projector(rel: Reliability) -> Projector:
    """Each component's rate pulled toward the position mean by its reliability."""

    def project(history: list[GarRow], target: int) -> float:
        pos = history[-1].position_group
        total = 0.0
        for c in COMPONENTS:
            raw = _blend(history, target, lambda r, c=c: r.components[c])
            w = rel.weight.get((pos, c), 0.0)
            total += w * raw + (1 - w) * rel.mean.get((pos, c), 0.0)
        return total - _blend(history, target, lambda r: r.replacement)

    return project


def walk_forward(
    gar: GarBySeason,
    fit: Callable[[GarBySeason], Reliability] = reliability,
    make: Callable[[Reliability], Projector] = shrunk_projector,
) -> Projector:
    """A projector that, for target t, projects with make(reliability_before(gar, t, fit)).

    Use it wherever a projection is scored against a past season (backtests, interval
    widths). The fit is computed at most once per target, as curve_before() in aging.py."""
    cache: dict[int, Projector] = {}

    def project(history: list[GarRow], target: int) -> float:
        if target not in cache:
            cache[target] = make(reliability_before(gar, target, fit))
        return cache[target](history, target)

    return project


def season_error(projector: Projector, gar: GarBySeason, target: int) -> float | None:
    actual = [r for r in gar.get(target, []) if r.toi_all_sec >= MIN_TOI_SEC]
    prior = previous_seasons(target)
    history: dict[int, list[GarRow]] = defaultdict(list)
    for sid in reversed(prior):
        for r in gar.get(sid, []):
            history[r.player_id].append(r)
    num = den = 0.0
    for r in actual:
        h = history.get(r.player_id)
        if not h:
            continue
        num += abs(projector(h, target) - r.gar_per_60) * r.toi_all_sec
        den += r.toi_all_sec
    return num / den if den else None


@dataclass(frozen=True)
class Comparison:
    seasons: dict[int, tuple[float | None, float | None]]  # target -> (baseline, candidate)
    wins: int
    passed: bool


def compare(
    baseline: Projector,
    candidate: Projector,
    gar: GarBySeason,
    targets: list[int] | None = None,
) -> Comparison:
    targets = targets or TARGET_SEASONS
    seasons = {
        t: (season_error(baseline, gar, t), season_error(candidate, gar, t)) for t in targets
    }
    wins = sum(1 for b, c in seasons.values() if b is not None and c is not None and c < b)
    return Comparison(seasons=seasons, wins=wins, passed=wins >= PASS_MIN_WINS)


def projection_rmse(
    projector: Projector, gar: GarBySeason, targets: list[int] | None = None
) -> float:
    """Ice-time-weighted RMSE of GAR per 60 over all target seasons (for intervals)."""
    num = den = 0.0
    for target in targets or TARGET_SEASONS:
        history: dict[int, list[GarRow]] = defaultdict(list)
        for sid in reversed(previous_seasons(target)):
            for r in gar.get(sid, []):
                history[r.player_id].append(r)
        for r in gar.get(target, []):
            h = history.get(r.player_id)
            if r.toi_all_sec < MIN_TOI_SEC or not h:
                continue
            num += (projector(h, target) - r.gar_per_60) ** 2 * r.toi_all_sec
            den += r.toi_all_sec
    return (num / den) ** 0.5 if den else 0.0


def toi_prior_projector(rel: Reliability, gar: GarBySeason) -> Projector:
    """Q25: shrink toward a prior that depends on ice time, not one position mean.

    For each (position, component) a line rate = a + b * ice-time hours is fitted on the
    seasons before the target (players with MIN_TOI_SEC); a coach's trust in a player
    (his ice time) then sets where his noisy components are pulled to.
    """
    cache: dict[int, dict[tuple[str, str], tuple[float, float]]] = {}

    def lines(target: int) -> dict[tuple[str, str], tuple[float, float]]:
        if target in cache:
            return cache[target]
        pts: dict[tuple[str, str], list[tuple[float, float]]] = defaultdict(list)
        for sid, rows in gar.items():
            if sid >= target:
                continue
            for r in rows:
                if r.toi_all_sec >= MIN_TOI_SEC:
                    for c in COMPONENTS:
                        pts[(r.position_group, c)].append(
                            (r.toi_all_sec / 3600, per60(r.components[c], r.toi_all_sec))
                        )
        out = {}
        for key, xy in pts.items():
            mx = fmean(x for x, _ in xy)
            my = fmean(y for _, y in xy)
            sxx = sum((x - mx) ** 2 for x, _ in xy)
            b = sum((x - mx) * (y - my) for x, y in xy) / sxx if sxx else 0.0
            out[key] = (my - b * mx, b)
        cache[target] = out
        return out

    def project(history: list[GarRow], target: int) -> float:
        pos = history[-1].position_group
        toi = [r.toi_all_sec for r in history if r.toi_all_sec > 0]
        hours = (sum(toi) / len(toi)) / 3600 if toi else 0.0
        fit = lines(target)
        total = 0.0
        for c in COMPONENTS:
            raw = _blend(history, target, lambda r, c=c: r.components[c])
            w = rel.weight.get((pos, c), 0.0)
            a, b = fit.get((pos, c), (rel.mean.get((pos, c), 0.0), 0.0))
            total += w * raw + (1 - w) * (a + b * hours)
        return total - _blend(history, target, lambda r: r.replacement)

    return project


def measured_with(alt: GarBySeason, base_projector_for: Callable[[GarBySeason], Projector]):
    """A projector that reads the player's history from an alternative GAR (e.g. with
    defence merits) but predicts the baseline GAR: does measuring X help foresee value?"""
    index = {sid: {r.player_id: r for r in rows} for sid, rows in alt.items()}
    inner = base_projector_for(alt)

    def project(history: list[GarRow], target: int) -> float:
        h = [
            index[r.season_id][r.player_id]
            for r in history
            if r.player_id in index.get(r.season_id, {})
        ]
        return inner(h, target) if h else 0.0

    return project


# ------------------------------------------------------------ impact backtest (2026-12-10)
# A change to what GAR measures cannot be judged by how well it predicts the old GAR: that
# target already decides the answer. This test asks instead how well a projection foresees
# what actually happened next season: the player's on-ice goal difference per 60 (real
# goals, all situations) against his team's without him. Scale-free: an ice-time-weighted
# correlation, so GAR definitions of different size compare fairly.


def season_impact(rows: list[SkaterSeason]) -> dict[int, tuple[float, float]]:
    """player -> (on-ice minus off-ice goal difference per 60, ice time in seconds)."""
    team: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0])
    for r in rows:
        t = team[r.team]
        # every on-ice goal is counted once per skater on the ice (about five)
        t[0] += r.on_gf / 5
        t[1] += r.on_ga / 5
        t[2] += r.toi_all_sec / 5
    out = {}
    for r in rows:
        gf, ga, toi = team[r.team]
        off_toi = toi - r.toi_all_sec
        if r.toi_all_sec <= 0 or off_toi <= 0:
            continue
        on = per60(r.on_gf - r.on_ga, r.toi_all_sec)
        off = per60((gf - r.on_gf) - (ga - r.on_ga), off_toi)
        out[r.player_id] = (on - off, r.toi_all_sec)
    return out


def _weighted_corr(xs: list[float], ys: list[float], ws: list[float]) -> float | None:
    sw = sum(ws)
    if sw <= 0 or len(xs) < 3:
        return None
    mx = sum(w * x for x, w in zip(xs, ws, strict=True)) / sw
    my = sum(w * y for y, w in zip(ys, ws, strict=True)) / sw
    cov = sum(w * (x - mx) * (y - my) for x, y, w in zip(xs, ys, ws, strict=True))
    vx = sum(w * (x - mx) ** 2 for x, w in zip(xs, ws, strict=True))
    vy = sum(w * (y - my) ** 2 for y, w in zip(ys, ws, strict=True))
    return cov / (vx * vy) ** 0.5 if vx > 0 and vy > 0 else None


def impact_correlation(
    projector: Projector,
    gar: GarBySeason,
    impact: dict[int, dict[int, tuple[float, float]]],
    target: int,
) -> float | None:
    """Correlation of projected GAR per 60 with next season's actual on-ice impact."""
    history: dict[int, list[GarRow]] = defaultdict(list)
    for sid in reversed(previous_seasons(target)):
        for r in gar.get(sid, []):
            history[r.player_id].append(r)
    xs, ys, ws = [], [], []
    for pid, (y, toi) in impact.get(target, {}).items():
        h = history.get(pid)
        if toi < MIN_TOI_SEC or not h:
            continue
        xs.append(projector(h, target))
        ys.append(y)
        ws.append(toi)
    return _weighted_corr(xs, ys, ws)


def compare_impact(
    baseline: Projector,
    candidate: Projector,
    gar: GarBySeason,
    impact: dict[int, dict[int, tuple[float, float]]],
    targets: list[int] | None = None,
) -> Comparison:
    """Seasons hold correlations (higher is better); a win = the candidate's is higher."""
    targets = targets or TARGET_SEASONS
    seasons = {
        t: (
            impact_correlation(baseline, gar, impact, t),
            impact_correlation(candidate, gar, impact, t),
        )
        for t in targets
    }
    wins = sum(1 for b, c in seasons.values() if b is not None and c is not None and c > b)
    return Comparison(seasons=seasons, wins=wins, passed=wins >= PASS_MIN_WINS)


# ------------------------------------------------ sample noise of GAR per 60 (Q3, 2026-12-10)
# How much of a GAR rate is luck of the sample: a player's per-60 GAR in two seasons in a
# row differs by sample noise in each (variance k^2 / hours) plus a real change. Fitting
# d^2 = k^2 * (1/h1 + 1/h2) + c over consecutive seasons gives k per position, the noise of
# one hour's rate. It calibrates the This season view, whose rate rests on part of a season.


def rate_noise(gar: GarBySeason, min_toi_sec: float = MIN_TOI_SEC / 4) -> dict[str, float]:
    """Per position: k, the sd of GAR per 60 measured over one hour (sd over h hours is
    k / sqrt(h)). Pairs of consecutive seasons with at least min_toi_sec each."""
    by_player: dict[int, dict[int, GarRow]] = defaultdict(dict)
    for sid, rows in gar.items():
        for r in rows:
            if r.toi_all_sec >= min_toi_sec:
                by_player[r.player_id][sid] = r
    pts: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for seasons in by_player.values():
        for sid, a in seasons.items():
            b = seasons.get(sid + 10001)  # the next season id
            if b is None:
                continue
            x = 3600 / a.toi_all_sec + 3600 / b.toi_all_sec  # 1/h1 + 1/h2, in hours
            d = a.gar_per_60 - b.gar_per_60
            pts[a.position_group].append((x, d * d))
    out = {}
    for pos, xy in pts.items():
        if len(xy) < 10:
            continue
        mx = fmean(x for x, _ in xy)
        my = fmean(y for _, y in xy)
        sxx = sum((x - mx) ** 2 for x, _ in xy)
        slope = sum((x - mx) * (y - my) for x, y in xy) / sxx if sxx else 0.0
        if slope > 0:  # no positive fit: leave the position out (old interval applies)
            out[pos] = slope**0.5
    return out
