"""Goalie study: peak age, season-to-season swing, and how much data a verdict needs.

Pure functions, descriptive only: nothing here feeds the valuation (Ville, 2026-12-22).

Every rate is goals saved above expected (GSAx) per expected goal faced, minus the league
rate of the same season, so 0.05 means 5 % fewer goals than an average goalie would allow
on the same shots. Goals allowed are close to Poisson around the expected goals, so a rate
read from X expected goals has chance variance of about 1/X (as in goalies.moment_k).

- Level by age: shot-weighted mean rate. Survivors only: a goalie who lost his job is not
  in the older groups, so they read better than an average goalie would at that age.
- Change by age: the same goalie, one season to the next, weighted by the harmonic mean of
  the two workloads. It compares a goalie with himself, but still misses those who dropped
  out after a bad season.
- Swing by age: spread of those changes, less what chance alone gives. What is left is real
  movement (form, health, the team in front, model error).
- Lag: correlation between seasons 1..n years apart, i.e. how long a verdict stays valid.
- Data needed: talent variance tau2 against chance variance 1/X. The share of an observed
  difference that is real is X / (X + 1/tau2).

Confidence intervals resample goalies, not seasons, since one goalie's seasons go together.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass
from math import sqrt

from nhl_model.goalies import DANGERS, GoalieBySeason

AGE_BANDS = ((0, 24), (24, 27), (27, 30), (30, 33), (33, 36), (36, 99))
MIN_XG = 40.0  # about 15 games: enough for a season to say anything
N_BOOT = 2000
Z90 = 1.645


@dataclass(frozen=True)
class Line:
    """One goalie season."""

    player_id: int
    season_id: int
    age: float | None
    xg: float  # expected goals faced
    rate: float  # GSAx per expected goal faced, less the league rate that season


@dataclass(frozen=True)
class Pair:
    """The same goalie in two seasons, `lag` years apart."""

    first: Line
    second: Line

    @property
    def change(self) -> float:
        return self.second.rate - self.first.rate

    @property
    def chance_var(self) -> float:
        return 1 / self.first.xg + 1 / self.second.xg

    @property
    def weight(self) -> float:
        return 1 / self.chance_var


@dataclass(frozen=True)
class Estimate:
    value: float
    low: float  # 90 % interval, goalies resampled
    high: float
    n: int
    goalies: int


def lines(
    seasons: GoalieBySeason, age_of: Callable[[int, int], float | None], min_xg: float = MIN_XG
) -> list[Line]:
    out = []
    for sid, rows in seasons.items():
        xg_all = sum(r.xg[d] for r in rows for d in DANGERS)
        if xg_all <= 0:
            continue
        league = sum(r.gsax(d) for r in rows for d in DANGERS) / xg_all
        for r in rows:
            xg = sum(r.xg.values())
            if xg >= min_xg:
                rate = sum(r.gsax(d) for d in DANGERS) / xg - league
                out.append(Line(r.player_id, sid, age_of(r.player_id, sid), xg, rate))
    return out


def pairs(rows: list[Line], lag: int = 1) -> list[Pair]:
    by = {(r.player_id, r.season_id // 10000): r for r in rows}
    return [
        Pair(r, by[(r.player_id, r.season_id // 10000 + lag)])
        for r in rows
        if (r.player_id, r.season_id // 10000 + lag) in by
    ]


def bootstrap(
    items: list, player: Callable, stat: Callable[[list], float | None], seed: int = 1
) -> Estimate | None:
    """stat(items) with a 90 % interval from resampling goalies."""
    value = stat(items) if items else None
    if value is None:
        return None
    groups: dict[int, list] = {}
    for x in items:
        groups.setdefault(player(x), []).append(x)
    ids = sorted(groups)
    rng = random.Random(seed)
    draws = []
    for _ in range(N_BOOT):
        s = stat([x for i in rng.choices(ids, k=len(ids)) for x in groups[i]])
        if s is not None:
            draws.append(s)
    draws.sort()
    if not draws:
        return None
    return Estimate(
        value,
        draws[int(0.05 * (len(draws) - 1))],
        draws[int(0.95 * (len(draws) - 1))],
        len(items),
        len(ids),
    )


def mean_rate(rows: list[Line]) -> float | None:
    w = sum(r.xg for r in rows)
    return sum(r.xg * r.rate for r in rows) / w if w else None


def mean_change(ps: list[Pair]) -> float | None:
    w = sum(p.weight for p in ps)
    return sum(p.weight * p.change for p in ps) / w if w else None


def swing(ps: list[Pair]) -> float | None:
    """Typical (sd) real change between two seasons: observed spread less chance.

    Signed: a negative number means the changes were smaller than chance alone gives."""
    if len(ps) < 3:
        return None
    m = mean_change(ps)
    w = sum(p.weight for p in ps)
    var = sum(p.weight * ((p.change - m) ** 2 - p.chance_var) for p in ps) / w
    return sqrt(var) if var >= 0 else -sqrt(-var)


def raw_swing(ps: list[Pair]) -> float | None:
    """The spread one sees, chance included."""
    if len(ps) < 3:
        return None
    m = mean_change(ps)
    return sqrt(sum(p.weight * (p.change - m) ** 2 for p in ps) / sum(p.weight for p in ps))


def correlation(ps: list[Pair]) -> float | None:
    if len(ps) < 5:
        return None
    w = sum(p.weight for p in ps)
    a = sum(p.weight * p.first.rate for p in ps) / w
    b = sum(p.weight * p.second.rate for p in ps) / w
    cov = sum(p.weight * (p.first.rate - a) * (p.second.rate - b) for p in ps)
    va = sum(p.weight * (p.first.rate - a) ** 2 for p in ps)
    vb = sum(p.weight * (p.second.rate - b) ** 2 for p in ps)
    return cov / sqrt(va * vb) if va > 0 and vb > 0 else None


def covariance(ps: list[Pair]) -> float | None:
    """Shared variance of two seasons. Chance is independent between seasons, so this is the
    part of talent that lasts from one to the other, with no chance term to subtract."""
    if len(ps) < 5:
        return None
    w = sum(p.weight for p in ps)
    return sum(p.weight * p.first.rate * p.second.rate for p in ps) / w


def talent_var(rows: list[Line]) -> float | None:
    """Between-goalie variance of a single season's rate, chance removed."""
    if len(rows) < 10:
        return None
    w = sum(r.xg for r in rows)
    m = sum(r.xg * r.rate for r in rows) / w
    return sum(r.xg * (r.rate - m) ** 2 for r in rows) / w - len(rows) / w


def reliability(xg: float, tau2: float) -> float:
    """Share of an observed difference from average that is real, after xg expected goals."""
    return tau2 / (tau2 + 1 / xg) if tau2 > 0 else 0.0


def xg_needed(share: float, tau2: float) -> float | None:
    return share / (1 - share) / tau2 if tau2 > 0 else None


def by_band(rows: list, age: Callable, bands=AGE_BANDS) -> dict[tuple[int, int], list]:
    out: dict[tuple[int, int], list] = {b: [] for b in bands}
    for r in rows:
        a = age(r)
        if a is None:
            continue
        for lo, hi in bands:
            if lo <= a < hi:
                out[(lo, hi)].append(r)
    return out


# ------------------------------------------------------------------ streaks and dropout


@dataclass(frozen=True)
class Repeat:
    """How often a top season is followed by another one."""

    n: int  # top seasons with a next season to look at
    again: int  # next season in the top group too
    above: int  # next season better than the league
    absent: int  # next season not played, or too few games to count
    chance: float  # share of the eligible goalies in the top group: luck alone


def top_repeat(rows: list[Line], top: int = 10, streak: int = 1, min_xg: float = 80.0) -> Repeat:
    """Goalies in the top `top` by rate `streak` seasons running (min_xg each): what came
    next. Absent goalies are counted apart, so the reader sees who lost the job."""
    by_season: dict[int, list[Line]] = {}
    for r in rows:
        if r.xg >= min_xg:
            by_season.setdefault(r.season_id // 10000, []).append(r)
    best = {
        y: {r.player_id for r in sorted(rs, key=lambda r: -r.rate)[:top]}
        for y, rs in by_season.items()
    }
    rate = {y: {r.player_id: r.rate for r in rs} for y, rs in by_season.items()}
    n = again = above = absent = 0
    shares = []
    for y in sorted(best):
        if y + 1 not in best or any(y - k not in best for k in range(streak)):
            continue
        shares.append(top / len(by_season[y + 1]))
        for pid in best[y]:
            if any(pid not in best[y - k] for k in range(streak)):
                continue
            n += 1
            nxt = rate[y + 1].get(pid)
            absent += nxt is None
            again += pid in best[y + 1]
            above += nxt is not None and nxt > 0
    return Repeat(n, again, above, absent, sum(shares) / len(shares) if shares else 0.0)


def flip_share(rows: list[Line]) -> float | None:
    """Of three seasons running, how often good-bad-good or bad-good-bad (good = better than
    the league). Pure coin flips give 25 %."""
    by = {(r.player_id, r.season_id // 10000): r.rate for r in rows}
    runs = [
        (by[(p, y - 1)] > 0, v > 0, by[(p, y + 1)] > 0)
        for (p, y), v in by.items()
        if (p, y - 1) in by and (p, y + 1) in by
    ]
    if not runs:
        return None
    return sum(1 for a, b, c in runs if a != b and b != c) / len(runs)
