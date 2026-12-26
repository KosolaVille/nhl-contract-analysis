"""What a player has to produce for his contract to be fair (Q27, Q28). Pure functions.

For every remaining season of a contract:
- the cap follows the official figures, then grows CAP_GROWTH a year (Official + 5 %);
- the league minimum follows the CBA schedule, then holds;
- break-even GAR = (cap hit - minimum) / (price per goal x cap): the GAR at which the
  on-ice value equals the cap hit;
- the expected GAR is today's projection moved along the position's aging curve (later_years.py);
- both are also shown as goals, assists, points and minutes per game, using a linear map
  fitted per position on past player seasons (what GAR typically comes with).

The success share (Q28) looks at history: players of the same position, within a year of
his age, whose GAR in a season was within COMPARABLE_GAR of his projection. It is the
share of them whose average GAR over the next seasons (as many as the contract has left,
at most 3) reached the average break-even over the same years.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from statistics import fmean

from nhl_model.aging import Curve, age_change
from nhl_model.backtest import MIN_TOI_SEC, GarBySeason
from nhl_model.features import age_on

CAP_GROWTH = 0.05
# CBA minimum salary schedule beyond the seasons stored in core.season.
MINIMUM_SCHEDULE = {20282029: 950_000.0, 20292030: 1_000_000.0}
COMPARABLE_GAR = 2.0
MIN_COMPARABLES = 10
HORIZON = 3
STATS = ("goals", "assists", "points", "toi_per_game_min")


def next_season(season_id: int) -> int:
    return season_id + 10001


def cap_path(
    caps: dict[int, tuple[float, float]], first: int, years: int
) -> list[tuple[int, float, float]]:
    """[(season, cap, minimum)] for `years` seasons from `first`."""
    out = []
    season, cap, minimum = first, *caps[first]
    for _ in range(years):
        if season in caps:
            cap, minimum = caps[season]
        else:
            cap *= 1 + CAP_GROWTH
            minimum = MINIMUM_SCHEDULE.get(season, minimum)
        out.append((season, cap, minimum))
        season = next_season(season)
    return out


def breakeven_gar(
    cap_hit: float, cap: float, minimum: float, price_pct: float, base_pct: float = 0.0
) -> float:
    if price_pct <= 0:
        return float("inf")
    return (cap_hit - minimum - base_pct * cap) / (price_pct * cap)


@dataclass(frozen=True)
class StatSample:
    position_group: str
    gar: float
    goals: float
    assists: float
    points: float
    toi_per_game_min: float


StatMap = dict[str, dict[str, tuple[float, float]]]  # position -> stat -> (a, b)


def fit_stat_map(samples: list[StatSample]) -> StatMap:
    """stat = a + b * GAR per position, least squares."""
    out: StatMap = {}
    for pos in ("F", "D"):
        group = [s for s in samples if s.position_group == pos]
        if len(group) < 2:
            continue
        mx = fmean(s.gar for s in group)
        sxx = sum((s.gar - mx) ** 2 for s in group)
        out[pos] = {}
        for stat in STATS:
            my = fmean(getattr(s, stat) for s in group)
            b = sum((s.gar - mx) * (getattr(s, stat) - my) for s in group) / sxx if sxx else 0.0
            out[pos][stat] = (my - b * mx, b)
    return out


def as_stats(stat_map: StatMap, pos: str, gar: float) -> dict[str, float]:
    return {k: round(a + b * gar, 1) for k, (a, b) in stat_map.get(pos, {}).items()}


@dataclass(frozen=True)
class Year:
    season_id: int
    cap: float
    breakeven_gar: float
    expected_gar: float
    required: dict[str, float]  # stats that come with the break-even GAR
    expected: dict[str, float]  # stats that come with the expected GAR


@dataclass(frozen=True)
class BreakEven:
    years: list[Year]
    payback_season: int | None  # first season expected >= break-even
    success_pct: float | None
    n_comparables: int


@dataclass(frozen=True)
class Comparable:
    position_group: str
    age: float
    gar: float
    future: list[float]  # GAR in the following seasons, in order


def comparables(gar: GarBySeason, birth_dates: dict[int, date]) -> list[Comparable]:
    index = {sid: {r.player_id: r for r in rows} for sid, rows in gar.items()}
    out = []
    for sid, rows in index.items():
        for pid, r in rows.items():
            born = birth_dates.get(pid)
            if born is None or r.toi_all_sec < MIN_TOI_SEC:
                continue
            future, s = [], sid
            for _ in range(HORIZON):
                s = next_season(s)
                nxt = index.get(s, {}).get(pid)
                if nxt is None:
                    break
                future.append(nxt.gar)
            out.append(Comparable(r.position_group, age_on(born, sid), r.gar, future))
    return out


def success_share(
    comps: list[Comparable], pos: str, age: float, gar: float, needed: list[float]
) -> tuple[float | None, int]:
    k = min(len(needed), HORIZON)
    if k == 0:
        return None, 0
    target = fmean(needed[:k])
    pool = [
        c
        for c in comps
        if c.position_group == pos
        and abs(c.age - age) <= 1
        and abs(c.gar - gar) <= COMPARABLE_GAR
        and len(c.future) >= k
    ]
    if len(pool) < MIN_COMPARABLES:
        return None, len(pool)
    hits = sum(1 for c in pool if fmean(c.future[:k]) >= target)
    return round(100 * hits / len(pool), 1), len(pool)


def break_even(
    *,
    cap_hit: float,
    position_group: str,
    projected_gar: float,
    toi_sec: float,
    remaining: list[tuple[int, float, float]],
    price_pct: float,
    curve: Curve,
    base_pct: float = 0.0,
    birth_date: date | None,
    stat_map: StatMap,
    comps: list[Comparable],
    later_gar: float | None = None,
    role_pct: dict[int, float] | None = None,
) -> BreakEven:
    """role_pct: season -> share of the cap a defenceman's job is worth (role.py); it lowers
    the GAR he needs. later_gar: full-season projection for the years after the first, when the first
    year's projected_gar mixes in GAR already earned this season."""
    hours = toi_sec / 3600
    first = remaining[0][0]
    years = []
    for season, cap, minimum in remaining:
        shift = 0.0
        if birth_date is not None:
            shift = age_change(
                curve, position_group, age_on(birth_date, first), age_on(birth_date, season)
            )
        base = projected_gar if season == first or later_gar is None else later_gar
        expected = base + shift * hours
        need = breakeven_gar(
            cap_hit, cap, minimum, price_pct, base_pct + (role_pct or {}).get(season, 0.0)
        )
        years.append(
            Year(
                season_id=season,
                cap=round(cap),
                breakeven_gar=round(need, 2),
                expected_gar=round(expected, 2),
                required=as_stats(stat_map, position_group, need),
                expected=as_stats(stat_map, position_group, expected),
            )
        )
    payback = next((y.season_id for y in years if y.expected_gar >= y.breakeven_gar), None)
    pct, n = (None, 0)
    if birth_date is not None:
        pct, n = success_share(
            comps,
            position_group,
            age_on(birth_date, first),
            projected_gar,
            [y.breakeven_gar for y in years],
        )
    return BreakEven(years, payback, pct, n)
