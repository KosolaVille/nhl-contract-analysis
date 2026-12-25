"""Next contract for goalies: who, how much, how long. Pure functions, experimental.

Used for the upcoming free agents list (goalie_list.py) and printed by `nhl-model
goalie-study`. The saved contract values do not use it (Ville, 2026-12-22: goalies on the
list yes, no other model changes without his OK).

The saved goalie projection is flat: the same level and the same workload every year. Here
both fade, by what actually happened to goalies since 2008-09:

- Workload: the share of a team's shots a goalie faces h years on, per share he was
  projected to face, by role and age, and on a straight line between the two roles. Goalies who are gone count as zero, so losing the job
  is in the number (this is where survivor bias would hide).
  A better projected goalie keeps more of it than a worse one of the same age and role.
- Level: the slope of the actual rate h years on against the projected one. 1 = the
  projection holds in full, 0 = it says nothing any more.

Deserved: goals above replacement per year from those two, priced with what the signed
goalie deals paid per goal, the goals of those deals faded over their terms the same way.
Term: the longest deal whose last year is worth at least 75 % of its first (in share of the
cap), ending by age 37, and at most MAX_PROVEN_TERM years: past that the level a goalie
shows today says nothing about him. A goalie under YOUNG_AGE projected above average may get
YOUNG_TERM years, since those keep their workload longest. The term caps are judgement
calls, set after seeing the fade, not fitted.

Likely: least squares on the signed goalie deals (workload, level, age, RFA), tested by
leaving each player out. What a deal looked like when signed (level, faded goals) uses only
seasons before the signing.

The level is shrunk toward the league by the study's own measure of lasting talent (the
covariance of a goalie's consecutive seasons), on all shots together. The saved valuation
shrinks each danger level by itself, which on centred seasons left almost nothing of it.

Expected goals are first centred season by season (centred), so a season in which the xG
model ran hot or cold for the whole league does not count for or against a goalie.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from statistics import fmean

import numpy as np

from nhl_model.features import SEASON_WEIGHTS, previous_seasons
from nhl_model.goalie_study import covariance, lines, pairs, reliability
from nhl_model.goalies import (
    DANGERS,
    GoalieBySeason,
    GoalieSeason,
    Shrinkage,
    fit_shrinkage,
)
from nhl_model.next_contract import LAST_YEAR_SHARE, MAX_END_AGE, MAX_TERM
from nhl_model.valuation import MAX_CONTRACT_SHARE, Market, MarketSample, dollars, fit_market

STARTER_SHARE = 0.50  # projected share of the team's expected goals faced
RET_BANDS = ((0, 27), (27, 30), (30, 33), (33, 99))
MIN_CELL = (
    12  # projections (goalie x season) made in a role/age cell; fewer -> the role's all-age figure
)
MIN_SHARE = 0.10
MAX_PROVEN_TERM = 3
MIN_DEALS = 15  # goalies with a priced deal; fewer -> no prices shown
YOUNG_AGE = 27  # in the first season of the new deal
YOUNG_TERM = 5
MAX_SLOPE = 2.0  # over 1: the projection was shrunk too hard; bounded, since slopes are noisy


@dataclass(frozen=True)
class Prior:
    sh: Shrinkage  # league and replacement rates
    lasting: float  # variance of the talent that carries over to the next season


@dataclass(frozen=True)
class Level:
    """What the seasons before (and this one so far) say about a goalie."""

    player_id: int
    share: float  # of a team's expected goals faced in a season
    edge: float  # projected rate less the league's, shrunk (goals per expected goal)
    raw_edge: float  # the same without shrinkage
    over_repl: float  # league rate less the replacement rate, on his shot mix
    seen_xg: float  # expected goals faced in the seasons used, unweighted
    signal: float = 0.0  # the weight his own results got: edge = signal * raw_edge


def centred(seasons: GoalieBySeason) -> GoalieBySeason:
    """Goals allowed scaled so that every season's league allows exactly its expected goals,
    per danger level."""
    out: GoalieBySeason = {}
    for sid, rows in seasons.items():
        f = {}
        for d in DANGERS:
            goals = sum(r.goals[d] for r in rows)
            f[d] = sum(r.xg[d] for r in rows) / goals if goals else 1.0
        out[sid] = [replace(r, goals={d: r.goals[d] * f[d] for d in DANGERS}) for r in rows]
    return out


def team_xg(rows: list[GoalieSeason]) -> float:
    """Expected goals an average team faced in the season."""
    teams = len({r.team for r in rows})
    return sum(sum(r.xg.values()) for r in rows) / teams if teams else 0.0


def level(
    seasons: GoalieBySeason,
    player_id: int,
    target: int,
    prior: Prior,
    team: dict[int, float],
    progress: float = 0.0,
) -> Level | None:
    """progress > 0: target is under way and its rows count like a fourth season."""
    used, cur, sh = [], None, prior.sh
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
    # the average runs over the seasons he has. fit_fade then corrects the workload; the saved
    # projection does it in one step instead (goalies.Workload).
    share = (
        sum(w * sum(r.xg.values()) / team[r.season_id] for w, r in used) / sum(w for w, _ in used)
        if used
        else 0.0
    )
    if cur is not None:
        # team[target] holds the part-season's expected goals, so this is a share already.
        now = sum(cur.xg.values()) / team[target]
        share = now if not used else (1 - progress) * share + progress * now
    league = sum(sh.mean[d] * mix[d] for d in DANGERS) / tot
    repl = sum(sh.replacement[d] * mix[d] for d in DANGERS) / tot
    raw = sum(w * r.gsax(d) for w, r in every for d in DANGERS) / tot
    # Evidence in units of the heaviest season, as in goalies.shrunk_rates.
    evidence = tot / max(w for w, _ in every)
    signal = reliability(evidence, prior.lasting)
    return Level(
        player_id,
        share,
        (raw - league) * signal,
        raw - league,
        league - repl,
        sum(sum(r.xg.values()) for _, r in every),
        signal,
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
    prior_for: Callable[[int], Prior],
    targets: list[int],
    horizon: int = MAX_TERM + 1,  # the longest deal, starting a year on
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
        prior = prior_for(t)
        pids = {r.player_id for sid in previous_seasons(t) for r in seasons.get(sid, [])}
        for pid in sorted(pids):
            # Last played two or three years ago = already out; not a goalie to sign.
            if (pid, previous_seasons(t)[0]) not in by:
                continue
            p = level(seasons, pid, t, prior, team)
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
    # h -> relative workload kept per unit of edge above the cell's usual edge
    push: dict[int, float]
    usual: dict[tuple[str, tuple[int, int] | None, int], float]  # the cell's mean edge

    # the cell's mean projected share: where its ratio holds
    centre: dict[tuple[str, tuple[int, int] | None, int], float]

    def _cell(self, role: str, age: float | None, h: int):
        for key in ((role, _band(age), h), (role, None, h)):
            if key in self.kept and (self.kept[key][1] >= MIN_CELL or key[1] is None):
                return key
        return None

    def starter_weight(self, share: float, age: float | None, h: int) -> float:
        """0 = a typical backup's workload, 1 = a typical starter's, a straight line between."""
        low, high = self._cell("backup", age, h), self._cell("starter", age, h)
        if low is None or high is None:
            return 0.0 if high is None else 1.0
        lo, hi = self.centre[low], self.centre[high]
        return min(max((share - lo) / (hi - lo), 0.0), 1.0)

    def _at(self, share: float, age: float | None, h: int) -> tuple[float, float] | None:
        """Workload kept and the usual edge at this share, between the two roles. A goalie
        crossing half of his team's shots moves along the line, not over a step."""
        low, high = self._cell("backup", age, h), self._cell("starter", age, h)
        if low is None and high is None:
            return None
        w = self.starter_weight(share, age, h)
        kept = usual = 0.0
        for key, part in ((low, 1 - w), (high, w)):
            if part > 0:
                kept += part * self.kept[key][0]
                usual += part * self.usual.get(key, 0.0)
        # Young backups gain work, mostly from small shares. A busy one is not projected past
        # a goalie of his age who already has the job.
        if high is not None and share < self.centre[high]:
            kept = min(kept, self.centre[high] * self.kept[high][0] / share)
        return kept, usual

    def share_kept(self, p: Level, age: float | None, h: int) -> float:
        at = self._at(p.share, age, h)
        if at is None:
            return self.share_kept(p, age, h - 1) if h > 0 else 1.0
        kept, usual = at
        more = 1 + self.push.get(h, 0.0) * (p.edge - usual)
        return kept * min(max(more, 0.0), 2.0)

    def gar_share(self, p: Level, age: float | None, h: int) -> float:
        slope = self.slope.get(h, min(self.slope.values(), default=0.0))
        return p.share * self.share_kept(p, age, h) * (slope * p.edge + p.over_repl)


def kept_after(fade: Fade, p: Level, age: float | None, years: int) -> float:
    """Workload left `years` on, against the projected season's own."""
    return fade.share_kept(p, age, years) / (fade.share_kept(p, age, 0) or 1.0)


def fit_fade(rows: list[Outcome], with_push: bool = True) -> Fade:
    sums: dict[tuple, list[float]] = {}
    for o in rows:
        for band in {_band(o.age), None}:
            s = sums.setdefault((_role(o.proj.share), band, o.h), [0.0, 0.0, 0, 0.0])
            s[0] += o.share
            s[1] += o.proj.share
            s[2] += 1
            s[3] += o.proj.share * o.proj.edge
    slope, top = {}, MAX_SLOPE
    for h in sorted({o.h for o in rows}):
        got = [(o.share, o.proj.edge, o.edge) for o in rows if o.h == h and o.edge is not None]
        sxx = sum(w * x * x for w, x, _ in got)
        b = sum(w * x * y for w, x, y in got) / sxx if sxx else 0.0
        # Knowledge about a goalie does not grow with time: never above a year sooner.
        top = min(top, max(0.0, b))
        slope[h] = top
    kept = {k: (a / b, n) for k, (a, b, n, _) in sums.items() if b > 0}
    usual = {k: e / b for k, (_, b, _, e) in sums.items() if b > 0}
    centre = {k: b / n for k, (_, b, n, _) in sums.items() if b > 0}
    plain = Fade(kept, slope, {}, usual, centre)
    if not with_push:
        return plain
    push = {}
    for h in slope:
        sxy = sxx = 0.0
        for o in rows:
            if o.h != h:
                continue
            base = o.proj.share * plain.share_kept(o.proj, o.age, h)
            x = base * (o.proj.edge - plain._at(o.proj.share, o.age, h)[1])
            sxy += x * (o.share - base)
            sxx += x * x
        push[h] = sxy / sxx if sxx > 0 else 0.0
    return Fade(kept, slope, push, usual, centre)


@dataclass(frozen=True)
class FadeTest:
    """Walk-forward: average yearly goals above replacement over the next n years, by the
    flat projection and by the fading one. Goals, for a team facing `scale` xG."""

    years: int
    role: str
    n: int
    mae_flat: float
    mae_plain: float  # the fade without the edge's effect on workload
    mae_fade: float
    bias_flat: float  # projected less actual
    bias_fade: float
    sd: float  # of the fading projection's error
    sd_next: float | None  # the same for years 2..n+1: a deal that starts next season


def test_fade(
    rows: list[Outcome], scale: float, first_target: int, last_outcome: int = 99999999
) -> list[FadeTest]:
    """The fade for target t is fitted only on outcomes of seasons before t. Windows are
    scored on outcomes up to last_outcome."""
    by: dict[tuple[int, int], dict[int, Outcome]] = {}
    for o in rows:
        if o.target + o.h * 10001 <= last_outcome:
            by.setdefault((o.target, o.proj.player_id), {})[o.h] = o
    fades = {
        t: [
            fit_fade([o for o in rows if o.target + o.h * 10001 < t], push)
            for push in (False, True)
        ]
        for t in sorted({o.target for o in rows})
        if t >= first_target
    }
    out = []
    for n in range(1, 6):
        for role in ("starter", "backup"):
            errs, later = [], []
            for (t, _), hs in by.items():
                # Years nobody had been followed for before t are not tested.
                if t not in fades or any(
                    h not in hs or h not in fades[t][1].slope for h in range(n)
                ):
                    continue
                o = hs[0]
                if _role(o.proj.share) != role:
                    continue
                actual = fmean(hs[h].gar_share for h in range(n))
                flat = o.proj.share * (o.proj.edge + o.proj.over_repl)
                plain, fade = (
                    fmean(f.gar_share(o.proj, o.age, h) for h in range(n)) for f in fades[t]
                )
                errs.append([scale * (x - actual) for x in (flat, plain, fade)])
                nxt = range(1, n + 1)
                if all(h in hs and h in fades[t][1].slope for h in nxt):
                    guess = fmean(fades[t][1].gar_share(o.proj, o.age, h) for h in nxt)
                    later.append(scale * (guess - fmean(hs[h].gar_share for h in nxt)))
            if len(errs) < 10:
                continue
            out.append(
                FadeTest(
                    n,
                    role,
                    len(errs),
                    *(fmean(abs(e[i]) for e in errs) for i in range(3)),
                    fmean(e[0] for e in errs),
                    fmean(e[2] for e in errs),
                    float(np.std([e[2] for e in errs])),
                    float(np.std(later)) if len(later) >= 10 else None,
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
    start: int = 1,
    progress: float = 0.0,
) -> Worth:
    """path: the seasons of the new deal. age_now: in the season the projection is for.

    start = 1: that season is under way and the deal begins the year after. The fade counts
    from a projection made before the season. The part already played (progress) needs no
    fading for this season's own miss (h = 0), so that much of it is taken back out.
    start = 0: the deal begins in the projected season itself."""
    first_miss = (fade.share_kept(p, age_now, 0) or 1.0) if start else 1.0
    known = (1 - progress) + progress / first_miss
    gar = [scale * fade.gar_share(p, age_now, h + start) * known for h in range(len(path))]
    value = [dollars(g, cap, low, market) for g, (_, cap, low) in zip(gar, path, strict=True)]
    ceiling = MAX_CONTRACT_SHARE * path[0][1]
    aav = {n: min(fmean(value[:n]), ceiling) for n in range(1, len(path) + 1)}
    shares = [v / cap for v, (_, cap, _) in zip(value, path, strict=True)]
    first_age = None if age_now is None else age_now + start
    young = first_age is not None and first_age < YOUNG_AGE and p.edge > 0
    longest = min(len(path), YOUNG_TERM if young else MAX_PROVEN_TERM)
    if first_age is not None:
        longest = max(1, min(longest, int(MAX_END_AGE - first_age) + 1))
    best = 1  # nothing above replacement: one year at most
    while gar[0] > 0 and best < longest and shares[best] >= LAST_YEAR_SHARE * shares[0]:
        best += 1
    return Worth(gar, value, aav, best)


@dataclass(frozen=True)
class GoalieDeal:
    player_id: int
    cap_pct: float
    term: int
    age: float
    rfa: bool
    level: Level
    goals: float = 0.0  # faded goals above replacement per year over the deal's seasons
    min_pct: float = 0.0  # league minimum as a share of the cap when signed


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


def goal_price(deals: list[GoalieDeal]) -> Market:
    return fit_market([MarketSample(d.goals, d.rfa, d.cap_pct - d.min_pct, "G") for d in deals])


@dataclass(frozen=True)
class DealTest:
    n: int
    mae_fit: float  # cap share
    mae_price: float  # the price per faded goal, given the deal's real term
    mae_mean: float  # everyone gets the average of his status
    mae_term: float
    mae_term_mean: float

    @property
    def passed(self) -> bool:
        """The market guess is worth showing: closer than both simpler guesses."""
        return self.mae_fit < min(self.mae_price, self.mae_mean)


def test_deals(deals: list[GoalieDeal], floor: float) -> DealTest | None:
    """Leave one player out (all his deals)."""
    if len({d.player_id for d in deals}) < MIN_DEALS:
        return None
    rows = []
    for d in deals:
        rest = [o for o in deals if o.player_id != d.player_id]
        pct, term = fit_deals(rest).predict(d.level, d.age, d.rfa, floor)
        price = goal_price(rest)
        by_goal = d.min_pct + price.price_pct * d.goals + price.rfa_discount_pct * d.rfa
        same = [o for o in rest if o.rfa == d.rfa] or rest
        rows.append(
            (
                abs(pct - d.cap_pct),
                abs(min(max(by_goal, floor), MAX_CONTRACT_SHARE) - d.cap_pct),
                abs(fmean(o.cap_pct for o in same) - d.cap_pct),
                abs(term - d.term),
                abs(fmean(o.term for o in same) - d.term),
            )
        )
    return DealTest(len(rows), *(fmean(c) for c in zip(*rows, strict=True)))


test_deals.__test__ = False


def make_prior(seasons: GoalieBySeason) -> Prior:
    pairs_ = pairs(lines(seasons, lambda pid, sid: None))
    return Prior(fit_shrinkage(seasons), max(covariance(pairs_) or 0.0, 0.0))


def prior_before(seasons: GoalieBySeason) -> Callable[[int], Prior]:
    """The prior as it stood before a season: fitted on earlier seasons only."""
    cache: dict[int, Prior] = {}

    def get(target: int) -> Prior:
        if target not in cache:
            cache[target] = make_prior({s: r for s, r in seasons.items() if s < target})
        return cache[target]

    return get
