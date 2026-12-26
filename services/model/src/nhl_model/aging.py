"""Aging curves and development trend (valuation step 4). Pure functions.

Aging curve (delta method): for every player with MIN_TOI_SEC in two consecutive seasons,
the change in GAR per 60 is recorded at his age in the first season. Changes are averaged
per age with the harmonic mean of the two seasons' ice time as weight, ages with fewer
than MIN_PAIRS players borrow from their neighbours (3-age moving average), and the
result is the expected change from age a to a + 1, per position group.

Known bias: birth dates come from the player registry, which holds current players only,
so the curve is estimated from players who are still in the league (survivors). That
flatters the decline at older ages. Later contract years therefore use the curve in
later_years.py; this one serves the backtest candidates and a defenceman's job (role.py).

Development trend (Ville, 2026-12-09: "does his production show development"): the
slope of the player's GAR per 60 over his prior seasons, ice-time weighted. It enters the
projection scaled by TREND_WEIGHT on top of the aging curve, and only passes into the
model if the backtest says it helps.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from datetime import date

from nhl_model.backtest import MIN_TOI_SEC, GarBySeason, Projector
from nhl_model.features import age_on
from nhl_model.gar import GarRow

MIN_PAIRS = 20
AGE_RANGE = range(18, 42)
OLD_AGE = 33  # aging_33plus: the curve applies from this age (Q2, 2026-12-10)
TREND_WEIGHT = 0.5

Curve = dict[str, dict[int, float]]  # position -> age -> expected change in GAR/60


def aging_curve(gar: GarBySeason, birth_dates: dict[int, date]) -> Curve:
    sums: dict[tuple[str, int], list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0])
    index = {sid: {r.player_id: r for r in rows} for sid, rows in gar.items()}
    for sid, rows in index.items():
        nxt = index.get(sid + 10001, {})
        for pid, r in rows.items():
            n = nxt.get(pid)
            born = birth_dates.get(pid)
            if not n or born is None or n.position_group != r.position_group:
                continue
            if r.toi_all_sec < MIN_TOI_SEC or n.toi_all_sec < MIN_TOI_SEC:
                continue
            age = int(age_on(born, sid))
            w = 2 / (1 / r.toi_all_sec + 1 / n.toi_all_sec)
            s = sums[(r.position_group, age)]
            s[0] += w * (n.gar_per_60 - r.gar_per_60)
            s[1] += w
            s[2] += 1
    curve: Curve = {}
    for pos in ("F", "D"):
        raw = {
            a: (sums[(pos, a)][0] / sums[(pos, a)][1], sums[(pos, a)][2])
            for a in AGE_RANGE
            if sums[(pos, a)][1] > 0
        }
        smooth = {}
        for a in AGE_RANGE:
            window = [raw[b] for b in (a - 1, a, a + 1) if b in raw]
            if not window:
                continue
            count = sum(n for _, n in window)
            if raw.get(a, (0, 0))[1] >= MIN_PAIRS:
                smooth[a] = raw[a][0]
            elif count >= MIN_PAIRS:
                smooth[a] = sum(d * n for d, n in window) / count
        curve[pos] = smooth
    return curve


def age_change(curve: Curve, pos: str, from_age: float, to_age: float) -> float:
    """Expected change in GAR per 60 between two ages (sum of yearly steps)."""
    steps = curve.get(pos, {})
    total, a = 0.0, int(from_age)
    while a < int(to_age):
        total += steps.get(a, 0.0)
        a += 1
    return total


def trend(history: list[GarRow]) -> float:
    """Ice-time-weighted slope of GAR per 60 per season over the prior seasons."""
    pts = [(r.season_id // 10000, r.gar_per_60, r.toi_all_sec) for r in history if r.toi_all_sec]
    if len(pts) < 2:
        return 0.0
    wsum = sum(w for _, _, w in pts)
    mx = sum(x * w for x, _, w in pts) / wsum
    my = sum(y * w for _, y, w in pts) / wsum
    sxx = sum(w * (x - mx) ** 2 for x, _, w in pts)
    return sum(w * (x - mx) * (y - my) for x, y, w in pts) / sxx if sxx else 0.0


def with_aging(
    base: Projector,
    curve_for: Callable[[int], Curve],
    birth_dates: dict[int, date],
    trend_weight: float = 0.0,
    min_age: float = 0.0,
) -> Projector:
    """Wrap a projector: add the aging step(s) from the latest prior season to the target,
    and optionally a share of the player's own trend. curve_for(target) gives the curve to
    use, so a backtest can estimate it from seasons before the target only."""

    def project(history: list[GarRow], target: int) -> float:
        value = base(history, target)
        curve = curve_for(target)
        last = max(history, key=lambda r: r.season_id)
        born = birth_dates.get(last.player_id)
        if born is not None and age_on(born, target) >= min_age:
            value += age_change(
                curve, last.position_group, age_on(born, last.season_id), age_on(born, target)
            )
        if trend_weight:
            value += trend_weight * trend(history)
        return value

    return project


def curve_before(gar: GarBySeason, birth_dates: dict[int, date]) -> Callable[[int], Curve]:
    """curve_for(target): the aging curve from season pairs that end before the target."""
    cache: dict[int, Curve] = {}

    def curve_for(target: int) -> Curve:
        if target not in cache:
            cache[target] = aging_curve(
                {s: rows for s, rows in gar.items() if s < target}, birth_dates
            )
        return cache[target]

    return curve_for


def candidates(
    base: Projector, gar: GarBySeason, birth_dates: dict[int, date]
) -> dict[str, Projector]:
    """Logics to backtest against `base`; curves never see the target season."""
    curve_for = curve_before(gar, birth_dates)
    return {
        "aging_curve": with_aging(base, curve_for, birth_dates),
        "aging_curve+trend": with_aging(base, curve_for, birth_dates, TREND_WEIGHT),
        # Q2 (2026-12-10): the curve only where decline is clearest.
        "aging_33plus": with_aging(base, curve_for, birth_dates, min_age=OLD_AGE),
    }
