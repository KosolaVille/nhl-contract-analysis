"""Goalie calibration: does the goalie model's 90 % range hold, and does it price deals it
has not seen? Pure functions. The skater version, and the terms used, are in calibration.py.

goalies.backtest checks that the projected save rate beats the league rate. This module
checks what the site shows around it, using seasons before the target only: the league and
replacement rates, the prior, its multiplier and the interval width are all fitted again
for each target season, with the production functions.

- interval_coverage:
    rate   goals saved on the shots he actually faced: what the width was fitted on.
           Goalies with MIN_XG_FIT expected goals faced in the target season.
    total  season GAR, the range the site is built on: save rate and workload error.
    shown  the same in dollars, where a value never goes under the league minimum.
- price_test: each UFA/RFA goalie deal is priced with a market fitted on goalie deals of
  earlier signing seasons, against the median earlier goalie deal of the same status.
  Production uses the forwards' price when there are fewer than MIN_GOALIE_MARKET goalie
  deals or the fit is not positive; those deals are left out here and counted. An RFA's
  price includes the RFA term (what he signs for); the value on the site leaves it out.

Not tested: the ranges during a season and the whole-contract range. Goalies who
averaged under 300 minutes before, and goalies who did not play at all in the target season, are left out.
The database holds contracts still in force, so old signings are mostly long deals.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, replace
from math import sqrt
from statistics import fmean, median

from nhl_model.calibration import (
    MIN_EARLIER_SEASONS,
    SHORT_SEASONS,
    Coverage,
    Hit,
    PriceScore,
    _coverage,
    _hit,
    _name,
    _score,
)
from nhl_model.goalies import (
    DANGERS,
    MIN_FIT_TOI_SEC,
    MIN_XG_FIT,
    GoalieBySeason,
    Shrinkage,
    Workload,
    _histories,
    _used,
    backtest,
    fit_shrinkage,
    fit_workload,
    gar_row,
    project_goalie,
    recent_toi,
    shrunk_rates,
)
from nhl_model.pipeline import MIN_GOALIE_MARKET
from nhl_model.valuation import (
    MAX_CONTRACT_SHARE,
    Z50,
    Z90,
    MarketSample,
    fit_market,
    signing_season,
)

STARTER_TOI_SEC = 144_000  # 40 full games
ROLES = ("starter", "backup")  # by average ice time in the seasons before (recent_toi)


@dataclass(frozen=True)
class GoalieIntervalTest:
    seasons: list[int]
    rate: dict[str, Coverage]  # "starter", "backup", "all"
    total: dict[str, Coverage]
    shown: dict[str, Coverage]
    by_season: dict[int, Coverage]  # total
    shown_by_season: dict[int, Coverage]
    shown_full: Coverage | None  # in dollars, SHORT_SEASONS left out
    half_width: dict[str, float]  # mean distance from the projection to the range end, goals
    bias: dict[str, float]  # mean of (projected - actual) season GAR
    skill: float | None  # correlation of projected and actual save rate over expected,
    # weighted by shots faced: a two-game rate is nearly all chance
    hours_bias: dict[str, float]  # mean of (projected - actual) ice time in hours, about
    # full games; SHORT_SEASONS left out, since the projection is for 82 games
    hours_miss: dict[str, float]  # mean absolute error of the same


@dataclass(frozen=True)
class GoaliePriceTest:
    overall: PriceScore | None
    by_status: dict[str, PriceScore]
    by_season: dict[int, PriceScore]
    undated: int = 0
    unprojected: int = 0  # no cap, under three earlier seasons or under 300 minutes before
    unpriced: int = 0  # no usable goalie price, or no earlier deal of the same status


def _weighted_corr(rows: list[tuple[float, float, float]]) -> float | None:
    """rows: (x, y, weight)."""
    total = sum(w for *_, w in rows)
    if len(rows) < 3 or not total:
        return None
    mx = sum(w * x for x, _, w in rows) / total
    my = sum(w * y for _, y, w in rows) / total
    sxy = sum(w * (x - mx) * (y - my) for x, y, w in rows)
    sxx = sum(w * (x - mx) ** 2 for x, _, w in rows)
    syy = sum(w * (y - my) ** 2 for _, y, w in rows)
    return sxy / sqrt(sxx * syy) if sxx and syy else None


def _fit_before(
    seasons: GoalieBySeason, target: int
) -> tuple[Shrinkage, float, float, Workload | None] | None:
    """Shrinkage, sigma, work_sd and workload as production would have fitted them before
    target."""
    before = {s: rows for s, rows in seasons.items() if s < target}
    if len(before) < MIN_EARLIER_SEASONS:
        return None
    test = backtest(before)
    if not test.n:
        return None
    return fit_shrinkage(before, test.k_mult), test.sigma, test.work_sd, fit_workload(before)


def interval_coverage(seasons: GoalieBySeason) -> GoalieIntervalTest:
    """seasons: complete seasons only."""
    rate: dict[str, list[Hit]] = defaultdict(list)
    total: dict[str, list[Hit]] = defaultdict(list)
    shown: dict[str, list[Hit]] = defaultdict(list)
    widths: dict[str, list[float]] = defaultdict(list)
    errors: dict[str, list[float]] = defaultdict(list)
    by_season: dict[int, list[Hit]] = defaultdict(list)
    shown_by_season: dict[int, list[Hit]] = defaultdict(list)
    hours: dict[str, list[float]] = defaultdict(list)
    save_rates: list[tuple[float, float, float]] = []  # (projected, actual, xG faced)
    for target in sorted(seasons):
        fit = _fit_before(seasons, target)
        if fit is None:
            continue
        sh, sigma, work_sd, work = fit
        histories = _histories(seasons, target)
        for r in seasons[target]:
            h = histories.get(r.player_id)
            p = project_goalie(h, target, sh, sigma, work_sd=work_sd, work=work) if h else None
            if p is None or (seen := recent_toi(h, target)) < MIN_FIT_TOI_SEC:
                continue
            role = "starter" if seen >= STARTER_TOI_SEC else "backup"
            if target not in SHORT_SEASONS:
                hours[role].append((p.toi_sec - r.toi_sec) / 3600)
            gar = gar_row(r, sh.replacement).gar
            hit, in_dollars = _hit(p, gar), _hit(p, gar, floor=0.0)
            total[role].append(hit)
            shown[role].append(in_dollars)
            by_season[target].append(hit)
            shown_by_season[target].append(in_dollars)
            widths[role].append(p.gar_high - p.gar)
            errors[role].append(p.gar - gar)
            faced = sum(r.xg.values())
            if faced < MIN_XG_FIT:
                continue
            rates = shrunk_rates(_used(h, target), sh)
            expected = sum((rates[d] - sh.replacement[d]) * r.xg[d] for d in DANGERS)
            sd = sigma * sqrt(faced)
            on_his_shots = replace(
                p,
                gar_low=expected - Z90 * sd,
                gar_high=expected + Z90 * sd,
                gar_low50=expected - Z50 * sd,
                gar_high50=expected + Z50 * sd,
            )
            rate[role].append(_hit(on_his_shots, gar))
            save_rates.append(
                (
                    sum(rates[d] * r.xg[d] for d in DANGERS) / faced,
                    sum(r.gsax(d) for d in DANGERS) / faced,
                    faced,
                )
            )

    def merge(by_role: dict[str, list]) -> dict[str, list]:
        out = {k: by_role[k] for k in ROLES if by_role.get(k)}
        return out | ({"all": [x for v in out.values() for x in v]} if out else {})

    def summary(hits: dict[str, list[Hit]]) -> dict[str, Coverage]:
        return {k: _coverage(v) for k, v in merge(hits).items()}

    full = [h for s, hits in shown_by_season.items() if s not in SHORT_SEASONS for h in hits]
    return GoalieIntervalTest(
        seasons=sorted(by_season),
        rate=summary(rate),
        total=summary(total),
        shown=summary(shown),
        by_season={s: _coverage(h) for s, h in by_season.items()},
        shown_by_season={s: _coverage(h) for s, h in shown_by_season.items()},
        shown_full=_coverage(full) if full else None,
        half_width={k: fmean(v) for k, v in merge(widths).items()},
        bias={k: fmean(v) for k, v in merge(errors).items()},
        skill=_weighted_corr(save_rates),
        hours_bias={k: fmean(v) for k, v in merge(hours).items()},
        hours_miss={k: fmean(abs(x) for x in v) for k, v in merge(hours).items()},
    )


def price_test(
    seasons: GoalieBySeason,
    contracts: list[dict],
    goalie_ids: set[int],
    caps: dict[int, tuple[float, float]],
) -> GoaliePriceTest:
    """Price every UFA/RFA goalie deal with what was known before its signing season."""
    by_signing: dict[int, list[dict]] = defaultdict(list)
    undated = unprojected = 0
    for c in contracts:
        if c["player_id"] not in goalie_ids or c["signing_status"] not in ("UFA", "RFA"):
            continue
        if c["signing_date"] is None:
            undated += 1
        else:
            by_signing[signing_season(c["signing_date"], c["start_season"])].append(c)

    deals: dict[int, list[tuple[MarketSample, float]]] = defaultdict(list)  # with the min share
    for s, signed in by_signing.items():
        fit = _fit_before(seasons, s) if s in caps else None
        if fit is None:
            unprojected += len(signed)
            continue
        cap, minimum = caps[s]
        histories = _histories(seasons, s)
        for c in signed:
            h = histories.get(c["player_id"])
            p = project_goalie(h, s, *fit[:2], work=fit[3]) if h else None
            if p is None or recent_toi(h, s) < MIN_FIT_TOI_SEC:
                unprojected += 1
                continue
            y = (float(c["cap_hit"]) - minimum) / cap
            deals[s].append(
                (MarketSample(p.gar, c["signing_status"] == "RFA", y, "G"), minimum / cap)
            )

    rows: dict[tuple[int, str], list[tuple[float, float, float]]] = defaultdict(list)
    unpriced = 0
    for s in sorted(deals):
        earlier = [d for t in deals if t < s for d, _ in deals[t]]
        market = fit_market(earlier) if len(earlier) >= MIN_GOALIE_MARKET else None
        for d, min_share in deals[s]:
            same = [e.cap_pct_above_min for e in earlier if e.is_rfa == d.is_rfa]
            if market is None or market.price_pct <= 0 or not same:
                unpriced += 1
                continue
            above = market.price_pct * d.projected_gar + market.rfa_discount_pct * d.is_rfa
            model = min(max(above, 0.0), MAX_CONTRACT_SHARE - min_share)
            rows[(s, "RFA" if d.is_rfa else "UFA")].append(
                (model, median(same), d.cap_pct_above_min)
            )

    def scores(key: int) -> dict:
        groups: dict = defaultdict(list)
        for k, rs in rows.items():
            groups[k[key]] += rs
        return {g: _score(rs) for g, rs in sorted(groups.items())}

    everything = [r for rs in rows.values() for r in rs]
    return GoaliePriceTest(
        overall=_score(everything) if everything else None,
        by_status=scores(1),
        by_season=scores(0),
        undated=undated,
        unprojected=unprojected,
        unpriced=unpriced,
    )


def report(intervals: GoalieIntervalTest, prices: GoaliePriceTest, cap: float | None = None) -> str:
    """Plain text for the terminal. cap: today's upper limit, to read shares as dollars."""

    def error(share: float) -> str:
        return f"{share:6.2%} of the cap" + (f" ({share * cap / 1e6:.2f} M$)" if cap else "")

    def missed(c: Coverage) -> str:
        return f"(under {c.below90:.1%}, over {1 - c.within90 - c.below90:.1%})"

    lines = ["-- goalie ranges: share of actual results inside the range shown at the time"]
    if not intervals.seasons:
        lines.append("   not enough complete goalie seasons")
    for label, part in (
        ("on shots faced", intervals.rate),
        ("season GAR", intervals.total),
        ("in dollars", intervals.shown),
    ):
        for role, c in part.items():
            lines.append(
                f"   {label:<14} {role:<7} n={c.n:<4} 50 % range held {c.within50:6.1%}   "
                f"90 % range held {c.within90:6.1%} {missed(c)}"
            )
    if intervals.shown_full:
        c = intervals.shown_full
        lines.append(
            f"   in dollars, without the shortened seasons: n={c.n} "
            f"90 % range held {c.within90:6.1%} {missed(c)}"
        )
    for s, c in intervals.by_season.items():
        lines.append(
            f"     {_name(s)}  n={c.n:<4} 90 % range held: season GAR {c.within90:6.1%}   "
            f"in dollars {intervals.shown_by_season[s].within90:6.1%}"
        )
    for role, w in intervals.half_width.items():
        lines.append(
            f"   {role:<7} 90 % range is the projection +/- {w:.1f} goals on average; "
            f"projected minus actual {intervals.bias[role]:+.1f}"
        )
        if role in intervals.hours_bias:
            lines.append(
                f"   {role:<7} workload, without the shortened seasons: projected minus actual "
                f"{intervals.hours_bias[role]:+.1f} full games, average miss "
                f"{intervals.hours_miss[role]:.1f}"
            )
    if intervals.skill is not None:
        lines.append(f"   projected vs actual save rate over expected: r = {intervals.skill:.2f}")
    lines += [
        f"   Starter = averaged {STARTER_TOI_SEC // 3600} full games or more before. Left out: goalies who",
        "   did not play at all that season (injury, lost job), so the ranges look a little better",
        "   than they are. Not tested: the ranges during a season and the whole-contract range.",
        "-- goalie prices: deals priced from earlier signing seasons only",
        "   Only contracts still in force are on file, so old signings are mostly long deals.",
        "   RFA prices include the RFA discount; the value on the site does not.",
        f"   Left out: {prices.undated} deals without a signing date, {prices.unprojected} without a",
        f"   projection, {prices.unpriced} without enough earlier goalie deals to compare with.",
    ]
    if prices.overall is None:
        lines.append("   not enough earlier goalie deals")
        return "\n".join(lines)
    o = prices.overall
    lines += [
        f"   model error    {error(o.mae)}, n={o.n}",
        f"   baseline error {error(o.mae_baseline)} (median earlier goalie deal, same status)",
        f"   model bias     {o.bias:+.2%} of the cap (positive = prices too high)",
        f"   -> the model is {'closer' if o.better else 'NOT closer'} than the baseline",
    ]
    for label, x in [
        *prices.by_status.items(),
        *((_name(s), x) for s, x in prices.by_season.items()),
    ]:
        lines.append(f"     {label:<8} n={x.n:<4} model {x.mae:.2%}  baseline {x.mae_baseline:.2%}")
    return "\n".join(lines)
