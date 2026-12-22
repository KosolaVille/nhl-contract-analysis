"""Next contract for goalies: who, how much, how long. Pure functions, experimental.

Printed by `nhl-model goalie-study` only; nothing is saved and the site's values do not
change (Ville, 2026-12-22: no model changes without his OK).

The saved goalie projection is flat: the same level and the same workload every year. Here
both fade, by what actually happened to goalies since 2008-09:

- Workload: the share of a team's shots a goalie faces h years on, per share he was
  projected to face, by role and age. Goalies who are gone count as zero, so losing the job
  is in the number (this is where survivor bias would hide).
- Level: the slope of the actual rate h years on against the projected one. 1 = the
  projection holds in full, 0 = it says nothing any more.

Deserved: goals above replacement per year from those two, priced with the goalie price per
goal of the valuation. Term: the skaters' rule (longest deal whose last year is worth at
least 75 % of the average, ending by age 37).

Likely: least squares on the signed goalie deals (workload, level, age, RFA), tested by
leaving each player out.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from statistics import fmean

import numpy as np

from nhl_model.features import SEASON_WEIGHTS, previous_seasons
from nhl_model.goalies import (
    DANGERS,
    GoalieBySeason,
    GoalieSeason,
    Shrinkage,
    fit_shrinkage,
    shrunk_rates,
)
from nhl_model.next_contract import LAST_YEAR_SHARE, MAX_END_AGE, MAX_TERM
from nhl_model.valuation import MAX_CONTRACT_SHARE, Market, dollars

STARTER_SHARE = 0.50  # projected share of the team's expected goals faced
RET_BANDS = ((0, 27), (27, 30), (30, 33), (33, 99))
MIN_CELL = 12  # goalies projected in a role/age cell; fewer -> the role's all-age figure
MIN_SHARE = 0.10
MAX_SLOPE = 2.0  # over 1: the projection was shrunk too hard; bounded, since slopes are noisy


@dataclass(frozen=True)
class Level:
    """What the seasons before (and this one so far) say about a goalie."""

    player_id: int
    share: float  # of a team's expected goals faced in a season
    edge: float  # projected rate less the league's, shrunk (goals per expected goal)
    raw_edge: float  # the same without shrinkage
    over_repl: float  # league rate less the replacement rate, on his shot mix
    seen_xg: float  # expected goals faced in the seasons used, unweighted


def team_xg(rows: list[GoalieSeason]) -> float:
    """Expected goals an average team faced in the season."""
    teams = len({r.team for r in rows})
    return sum(sum(r.xg.values()) for r in rows) / teams if teams else 0.0


def level(
    seasons: GoalieBySeason,
    player_id: int,
    target: int,
    sh: Shrinkage,
    team: dict[int, float],
    progress: float = 0.0,
) -> Level | None:
    """progress > 0: target is under way and its rows count like a fourth season."""
    used, cur = [], None
    for w, sid in zip(SEASON_WEIGHTS, previous_seasons(target), strict=True):
        for r in seasons.get(sid, []):
            if r.player_id == player_id and r.toi_sec > 0:
                used.append((w, r))
    if progress > 0:
        cur = next((r for r in seasons.get(target, []) if r.player_id == player_id), None)
    now_w = SEASON_WEIGHTS[0] * progress if cur else 0.0
    every = used + ([(now_w, cur)] if cur else [])
    mix = {d: sum(w * r.xg[d] for w, r in every) for d in DANGERS}
    tot = sum(mix.values())
    if tot <= 0:
        return None
    # Seasons missed while in the league's reach count as no work only if he played before:
    # like the saved projection, the average runs over the seasons he has.
    share = (
        sum(w * sum(r.xg.values()) / team[r.season_id] for w, r in used) / sum(w for w, _ in used)
        if used
        else 0.0
    )
    if cur is not None:
        # team[target] holds the part-season's expected goals, so this is a share already.
        now = sum(cur.xg.values()) / team[target]
        share = now if not used else (1 - progress) * share + progress * now
    rates = shrunk_rates(used, sh, cur, now_w)
    league = sum(sh.mean[d] * mix[d] for d in DANGERS) / tot
    repl = sum(sh.replacement[d] * mix[d] for d in DANGERS) / tot
    raw = sum(w * r.gsax(d) for w, r in every for d in DANGERS) / tot
    return Level(
        player_id,
        share,
        sum(rates[d] * mix[d] for d in DANGERS) / tot - league,
        raw - league,
        league - repl,
        sum(sum(r.xg.values()) for _, r in every),
    )


@dataclass(frozen=True)
class Outcome:
    """A projection made before season `target`, and what happened h years after it."""

    target: int
    h: int
    age: float | None
    proj: Level
    share: float  # 0 when he did not play
    edge: float | None  # None when he did not play

    @property
    def gar_share(self) -> float:
        """Goals above replacement per expected goal the team faced."""
        return 0.0 if self.edge is None else self.share * (self.edge + self.proj.over_repl)


def outcomes(
    seasons: GoalieBySeason,
    age_of: Callable[[int, int], float | None],
    sh_for: Callable[[int], Shrinkage],
    targets: list[int],
    horizon: int = MAX_TERM,
) -> list[Outcome]:
    team = {sid: team_xg(rows) for sid, rows in seasons.items()}
    by = {(r.player_id, sid): r for sid, rows in seasons.items() for r in rows}
    league = {
        sid: sum(r.gsax(d) for r in rows for d in DANGERS) / sum(sum(r.xg.values()) for r in rows)
        for sid, rows in seasons.items()
    }
    last = max(seasons)
    out = []
    for t in targets:
        sh = sh_for(t)
        pids = {r.player_id for sid in previous_seasons(t) for r in seasons.get(sid, [])}
        for pid in sorted(pids):
            # Last played two or three years ago = already out; not a goalie to sign.
            if (pid, previous_seasons(t)[0]) not in by:
                continue
            p = level(seasons, pid, t, sh, team)
            if p is None or p.share < MIN_SHARE:
                continue
            for h in range(horizon):
                sid = t + h * 10001
                if sid > last:
                    break
                r = by.get((pid, sid))
                xg = sum(r.xg.values()) if r else 0.0
                edge = sum(r.gsax(d) for d in DANGERS) / xg - league[sid] if xg > 0 else None
                out.append(Outcome(t, h, age_of(pid, t), p, xg / team[sid], edge))
    return out


def _role(share: float) -> str:
    return "starter" if share >= STARTER_SHARE else "backup"


def _band(age: float | None) -> tuple[int, int] | None:
    return next((b for b in RET_BANDS if age is not None and b[0] <= age < b[1]), None)


@dataclass(frozen=True)
class Fade:
    kept: dict[tuple[str, tuple[int, int] | None, int], tuple[float, int]]  # ratio, goalies
    slope: dict[int, float]  # h -> how much of the projected edge is left

    def share_kept(self, share: float, age: float | None, h: int) -> float:
        role = _role(share)
        cell = self.kept.get((role, _band(age), h))
        if cell is None or cell[1] < MIN_CELL:
            cell = self.kept.get((role, None, h))
        return cell[0] if cell else self.share_kept(share, age, h - 1) if h > 0 else 1.0

    def gar_share(self, p: Level, age: float | None, h: int) -> float:
        slope = self.slope.get(h, min(self.slope.values(), default=0.0))
        return p.share * self.share_kept(p.share, age, h) * (slope * p.edge + p.over_repl)


def fit_fade(rows: list[Outcome]) -> Fade:
    sums: dict[tuple, list[float]] = {}
    for o in rows:
        for band in {_band(o.age), None}:
            s = sums.setdefault((_role(o.proj.share), band, o.h), [0.0, 0.0, 0])
            s[0] += o.share
            s[1] += o.proj.share
            s[2] += 1
    slope, top = {}, MAX_SLOPE
    for h in sorted({o.h for o in rows}):
        got = [(o.share, o.proj.edge, o.edge) for o in rows if o.h == h and o.edge is not None]
        sxx = sum(w * x * x for w, x, _ in got)
        b = sum(w * x * y for w, x, y in got) / sxx if sxx else 0.0
        # Knowledge about a goalie does not grow with time: never above a year sooner.
        top = min(top, max(0.0, b))
        slope[h] = top
    return Fade({k: (a / b, n) for k, (a, b, n) in sums.items() if b > 0}, slope)


@dataclass(frozen=True)
class FadeTest:
    """Walk-forward: average yearly goals above replacement over the next n years, by the
    flat projection and by the fading one. Goals, for a team facing `scale` xG."""

    years: int
    role: str
    n: int
    mae_flat: float
    mae_fade: float
    bias_flat: float  # projected less actual
    bias_fade: float
    sd: float  # of the fading projection's error


def test_fade(rows: list[Outcome], scale: float, first_target: int) -> list[FadeTest]:
    """The fade for target t is fitted only on outcomes of seasons before t."""
    by: dict[tuple[int, int], dict[int, Outcome]] = {}
    for o in rows:
        by.setdefault((o.target, o.proj.player_id), {})[o.h] = o
    fades = {
        t: fit_fade([o for o in rows if o.target + o.h * 10001 < t])
        for t in sorted({o.target for o in rows})
        if t >= first_target
    }
    out = []
    for n in range(1, 6):
        for role in ("starter", "backup"):
            errs = []
            for (t, _), hs in by.items():
                if t not in fades or any(h not in hs for h in range(n)):
                    continue
                o = hs[0]
                if _role(o.proj.share) != role:
                    continue
                actual = fmean(hs[h].gar_share for h in range(n))
                flat = o.proj.share * (o.proj.edge + o.proj.over_repl)
                fade = fmean(fades[t].gar_share(o.proj, o.age, h) for h in range(n))
                errs.append((scale * (flat - actual), scale * (fade - actual)))
            if len(errs) < 10:
                continue
            out.append(
                FadeTest(
                    n,
                    role,
                    len(errs),
                    fmean(abs(a) for a, _ in errs),
                    fmean(abs(b) for _, b in errs),
                    fmean(a for a, _ in errs),
                    fmean(b for _, b in errs),
                    float(np.std([b for _, b in errs])),
                )
            )
    return out


test_fade.__test__ = False  # not a pytest test


@dataclass(frozen=True)
class Worth:
    gar: list[float]  # per season of the new deal
    value: list[float]
    aav: dict[int, float]  # term -> average yearly value
    best_term: int


def worth(
    p: Level,
    age_now: float | None,
    fade: Fade,
    scale: float,
    path: list[tuple[int, float, float]],
    market: Market,
) -> Worth:
    """path: the seasons of the new deal, the first one year after the projection's season.

    The workload faded to that first season is relative to this season's (h = 0 holds the
    projection's own miss, already partly known in season, so ratios start from it)."""
    base = fade.share_kept(p.share, age_now, 0) or 1.0
    gar = [scale * fade.gar_share(p, age_now, h) / base for h in range(1, len(path) + 1)]
    value = [dollars(g, cap, low, market) for g, (_, cap, low) in zip(gar, path, strict=True)]
    ceiling = MAX_CONTRACT_SHARE * path[0][1]
    aav = {n: min(fmean(value[:n]), ceiling) for n in range(1, len(path) + 1)}
    shares = [v / cap for v, (_, cap, _) in zip(value, path, strict=True)]
    longest = len(path)
    if age_now is not None:
        longest = max(1, min(longest, int(MAX_END_AGE - (age_now + 1)) + 1))
    best = max(
        n for n in range(1, longest + 1) if shares[n - 1] >= LAST_YEAR_SHARE * fmean(shares[:n])
    )
    return Worth(gar, value, aav, best)


@dataclass(frozen=True)
class GoalieDeal:
    player_id: int
    cap_pct: float
    term: int
    age: float
    rfa: bool
    level: Level
    market_pct: float | None = None  # the valuation's price per goal on the deal


def _x(p: Level, age: float, rfa: bool) -> list[float]:
    return [1.0, p.share, p.edge, p.share * p.edge, age - 28, 1.0 if rfa else 0.0]


@dataclass(frozen=True)
class DealFit:
    pct: np.ndarray
    term: np.ndarray

    def predict(self, p: Level, age: float, rfa: bool, floor: float) -> tuple[float, float]:
        x = np.array(_x(p, age, rfa))
        pct = min(max(float(x @ self.pct), floor), MAX_CONTRACT_SHARE)
        return pct, min(max(float(x @ self.term), 1.0), float(MAX_TERM))


def fit_deals(deals: list[GoalieDeal], ridge: float = 0.5) -> DealFit:
    """Least squares with a light ridge on standardised features (few deals)."""
    x = np.array([_x(d.level, d.age, d.rfa) for d in deals])
    sd = x.std(axis=0)
    sd[sd == 0] = 1.0
    mu = x.mean(axis=0)
    mu[0], sd[0] = 0.0, 1.0
    z = (x - mu) / sd
    pen = ridge * np.eye(z.shape[1])
    pen[0, 0] = 0.0

    def solve(y: list[float]) -> np.ndarray:
        b = np.linalg.solve(z.T @ z + pen, z.T @ np.array(y))
        out = b / sd
        out[0] = b[0] - float((b[1:] / sd[1:]) @ mu[1:])
        return out

    return DealFit(solve([d.cap_pct for d in deals]), solve([float(d.term) for d in deals]))


@dataclass(frozen=True)
class DealTest:
    n: int
    mae_fit: float  # cap share
    mae_market: float  # the valuation's price per goal (fitted with the deal: flattered)
    mae_mean: float  # everyone gets the average of his status
    mae_term: float
    mae_term_mean: float


def test_deals(deals: list[GoalieDeal], floor: float) -> DealTest:
    """Leave one player out (all his deals)."""
    rows = []
    for d in deals:
        rest = [o for o in deals if o.player_id != d.player_id]
        pct, term = fit_deals(rest).predict(d.level, d.age, d.rfa, floor)
        same = [o for o in rest if o.rfa == d.rfa] or rest
        rows.append(
            (
                abs(pct - d.cap_pct),
                abs((d.market_pct if d.market_pct is not None else floor) - d.cap_pct),
                abs(fmean(o.cap_pct for o in same) - d.cap_pct),
                abs(term - d.term),
                abs(fmean(o.term for o in same) - d.term),
            )
        )
    return DealTest(len(rows), *(fmean(c) for c in zip(*rows, strict=True)))


test_deals.__test__ = False


def shrinkage_before(seasons: GoalieBySeason, k_mult: float) -> Callable[[int], Shrinkage]:
    cache: dict[int, Shrinkage] = {}

    def get(target: int) -> Shrinkage:
        if target not in cache:
            cache[target] = fit_shrinkage({s: r for s, r in seasons.items() if s < target}, k_mult)
        return cache[target]

    return get
