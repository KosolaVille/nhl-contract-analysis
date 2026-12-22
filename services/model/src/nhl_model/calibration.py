"""Calibration: does the model's 90 % range hold, and does it price deals it has not seen?
Pure functions.

The site shows a 90 % range next to every value. backtest.py checks the point projection;
this module checks two other promises, with the seasons before the target only (AGENTS.md):

- interval_coverage: each past season is projected with the production code
  (valuation.project), with weights and interval width fitted on earlier seasons. A 90 %
  range should hold the actual result about 90 % of the time. Two readings:
    rate   GAR per 60, players with MIN_TOI_SEC in the target season: what the width was
           fitted on.
    total  season GAR, the scale the site prices. Ice time is a projection too, and the
           width does not include its error, so this can come out lower than `rate`.
    shown  the same in dollars: the site never shows a value under the league minimum, so
           every result at or below replacement reads as the minimum. The price per goal
           does not matter here (the maximum contract, which few reach, is left out).
- price_test: each UFA/RFA deal is priced with a market fitted only on deals signed in
  earlier seasons, then compared with what he signed for. The baseline is the median earlier
  deal of the same position and status, which knows nothing about the player.

Not tested: the in-season ranges, which narrow as the season is played (no part-season
history is stored), the "Whole contract" range over several seasons, and goalies.

Known bias: the database holds contracts still in force, so the early signing seasons are
mostly long deals; and a player who did not play at all in the target season is left out.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from statistics import fmean, median

from nhl_model.backtest import (
    MIN_TOI_SEC,
    GarBySeason,
    projection_rmse,
    reliability_before,
    walk_forward,
)
from nhl_model.features import previous_seasons
from nhl_model.gar import GarRow
from nhl_model.valuation import (
    MAX_CONTRACT_SHARE,
    MarketSample,
    Projection,
    fit_market,
    project,
    signing_season,
)

MIN_FIT_TOI_SEC = 18_000  # as in pipeline: 300 projected minutes
MIN_EARLIER_DEALS = 30  # per position, before a price is worth testing
POSITIONS = ("F", "D")


@dataclass(frozen=True)
class Coverage:
    n: int
    within50: float  # share of actual results inside the 50 % range
    within90: float
    below90: float  # share of actual results under the 90 % range; the rest missed above


@dataclass(frozen=True)
class IntervalTest:
    seasons: list[int]
    rate: dict[str, Coverage]  # "F", "D", "all"
    total: dict[str, Coverage]
    shown: dict[str, Coverage]
    by_season: dict[int, Coverage]  # total, all positions


@dataclass(frozen=True)
class PriceScore:
    n: int
    mae: float  # mean absolute error, share of the cap
    mae_baseline: float
    bias: float  # mean of (model - signed): positive = the model prices too high

    @property
    def better(self) -> bool:
        return self.mae < self.mae_baseline


@dataclass(frozen=True)
class PriceTest:
    overall: PriceScore | None  # None when no signing season has enough earlier deals
    by_group: dict[str, PriceScore]  # "F UFA", "D RFA", ...
    by_season: dict[int, PriceScore]


def _histories(gar: GarBySeason, target: int) -> dict[int, list[GarRow]]:
    out: dict[int, list[GarRow]] = defaultdict(list)
    for sid in reversed(previous_seasons(target)):
        for r in gar.get(sid, []):
            out[r.player_id].append(r)
    return out


Hit = tuple[bool, bool, bool]  # inside the 50 % range, inside the 90 %, under the 90 %


def _hit(p: Projection, actual: float, floor: float | None = None) -> Hit:
    """floor: results and range ends under it read as the floor."""
    x, lo, hi, lo50, hi50 = (
        v if floor is None else max(v, floor)
        for v in (actual, p.gar_low, p.gar_high, p.gar_low50, p.gar_high50)
    )
    return lo50 <= x <= hi50, lo <= x <= hi, x < lo


def _coverage(hits: list[Hit]) -> Coverage:
    return Coverage(len(hits), *(fmean(h[i] for h in hits) for i in range(3)))


def interval_coverage(gar: GarBySeason) -> IntervalTest:
    """Share of actual results inside the ranges the model would have shown at the time.

    The first season with a fitted reliability is the third one, and its errors are needed
    before a width exists, so testing starts from the fourth season in the data."""
    seasons = sorted(gar)
    past = walk_forward(gar)
    by_pos = {
        pos: {s: [r for r in rows if r.position_group == pos] for s, rows in gar.items()}
        for pos in POSITIONS
    }
    rate: dict[str, list[Hit]] = defaultdict(list)
    total: dict[str, list[Hit]] = defaultdict(list)
    shown: dict[str, list[Hit]] = defaultdict(list)
    by_season: dict[int, list[Hit]] = {}
    for i, target in enumerate(seasons[3:], start=3):
        width_seasons = seasons[2:i]
        sigma = {p: projection_rmse(past, by_pos[p], width_seasons) for p in POSITIONS}
        rel = reliability_before(gar, target)
        histories = _histories(gar, target)
        season_hits = []
        for r in gar[target]:
            h = histories.get(r.player_id)
            p = project(h, target, rel, sigma.get(r.position_group, 0.0)) if h else None
            # A player who changed position has a width fitted on the other group: skipped.
            if p is None or p.position_group != r.position_group or p.toi_sec < MIN_FIT_TOI_SEC:
                continue
            hit = _hit(p, r.gar)
            total[r.position_group].append(hit)
            shown[r.position_group].append(_hit(p, r.gar, floor=0.0))
            season_hits.append(hit)
            if r.toi_all_sec >= MIN_TOI_SEC:
                hours = p.toi_sec / 3600
                # His rate over the projected ice time.
                rate[r.position_group].append(_hit(p, r.gar_per_60 * hours))
        if season_hits:
            by_season[target] = season_hits

    def summary(hits: dict[str, list[Hit]]) -> dict[str, Coverage]:
        out = {pos: _coverage(hits[pos]) for pos in POSITIONS if hits.get(pos)}
        everyone = [h for pos in POSITIONS for h in hits.get(pos, [])]
        return out | ({"all": _coverage(everyone)} if everyone else {})

    return IntervalTest(
        seasons=sorted(by_season),
        rate=summary(rate),
        total=summary(total),
        shown=summary(shown),
        by_season={s: _coverage(h) for s, h in sorted(by_season.items())},
    )


def _score(rows: list[tuple[float, float, float]]) -> PriceScore:
    """rows: (model, baseline, signed), shares of the cap."""
    return PriceScore(
        n=len(rows),
        mae=fmean(abs(m - y) for m, _, y in rows),
        mae_baseline=fmean(abs(b - y) for _, b, y in rows),
        bias=fmean(m - y for m, _, y in rows),
    )


def price_test(
    gar: GarBySeason, contracts: list[dict], caps: dict[int, tuple[float, float]]
) -> PriceTest:
    """Price every UFA/RFA deal with what was known before its signing season.

    gar: complete seasons only. One price per goal for F and D each, as in production."""
    deals: dict[int, list[tuple[MarketSample, float]]] = defaultdict(list)  # with the min share
    by_signing: dict[int, list[dict]] = defaultdict(list)
    for c in contracts:
        if c["signing_status"] in ("UFA", "RFA"):
            by_signing[signing_season(c["signing_date"], c["start_season"])].append(c)
    for s, signed in by_signing.items():
        if s not in caps:
            continue
        cap, minimum = caps[s]
        rel = reliability_before(gar, s)
        histories = _histories(gar, s)
        for c in signed:
            h = histories.get(c["player_id"])
            p = project(h, s, rel, 0.0) if h else None
            if p is None or p.toi_sec < MIN_FIT_TOI_SEC:
                continue
            sample = MarketSample(
                p.gar,
                c["signing_status"] == "RFA",
                (float(c["cap_hit"]) - minimum) / cap,
                p.position_group,
            )
            deals[s].append((sample, minimum / cap))

    rows: dict[tuple[int, str], list[tuple[float, float, float]]] = defaultdict(list)
    for s in sorted(deals):
        for pos in POSITIONS:
            earlier = [d for t in deals if t < s for d, _ in deals[t] if d.position_group == pos]
            if len(earlier) < MIN_EARLIER_DEALS:
                continue
            market = fit_market(earlier)
            for d, min_share in deals[s]:
                if d.position_group != pos:
                    continue
                same = [e.cap_pct_above_min for e in earlier if e.is_rfa == d.is_rfa]
                if not same:
                    continue
                above = market.price_pct * d.projected_gar + market.rfa_discount_pct * d.is_rfa
                model = min(max(above, 0.0), MAX_CONTRACT_SHARE - min_share)
                group = f"{pos} {'RFA' if d.is_rfa else 'UFA'}"
                rows[(s, group)].append((model, median(same), d.cap_pct_above_min))

    everything = [r for rs in rows.values() for r in rs]
    groups = sorted({g for _, g in rows})
    seasons = sorted({s for s, _ in rows})
    return PriceTest(
        overall=_score(everything) if everything else None,
        by_group={
            g: _score([r for (_, k), rs in rows.items() if k == g for r in rs]) for g in groups
        },
        by_season={
            s: _score([r for (k, _), rs in rows.items() if k == s for r in rs]) for s in seasons
        },
    )


def _name(season: int) -> str:
    return f"{season // 10000}-{season % 100:02d}"


def report(intervals: IntervalTest, prices: PriceTest, cap: float | None = None) -> str:
    """Plain text for the terminal. cap: today's upper limit, to read shares as dollars."""

    def error(share: float) -> str:
        return f"{share:6.2%} of the cap" + (f" ({share * cap / 1e6:.2f} M$)" if cap else "")

    lines = ["-- ranges: share of actual results inside the range shown at the time"]
    if not intervals.seasons:
        lines.append("   not enough complete seasons (four or more needed)")
    for label, part in (
        ("GAR per 60", intervals.rate),
        ("season GAR", intervals.total),
        ("in dollars", intervals.shown),
    ):
        for pos, c in part.items():
            lines.append(
                f"   {label} {pos:<3} n={c.n:<5} 50 % range held {c.within50:6.1%}   "
                f"90 % range held {c.within90:6.1%} "
                f"(under {c.below90:.1%}, over {1 - c.within90 - c.below90:.1%})"
            )
    for s, c in intervals.by_season.items():
        lines.append(f"     {_name(s)}  n={c.n:<4} 90 % range held {c.within90:6.1%}")
    lines.append("-- prices: deals priced from earlier signing seasons only")
    if prices.overall is None:
        lines.append(f"   not enough earlier deals ({MIN_EARLIER_DEALS} per position needed)")
        return "\n".join(lines)
    o = prices.overall
    lines += [
        f"   model error    {error(o.mae)}, n={o.n}",
        f"   baseline error {error(o.mae_baseline)} (median earlier deal, same position and status)",
        f"   model bias     {o.bias:+.2%} of the cap (positive = prices too high)",
        f"   -> the model is {'closer' if o.better else 'NOT closer'} than the baseline",
    ]
    for g, x in prices.by_group.items():
        lines.append(f"     {g:<6} n={x.n:<4} model {x.mae:.2%}  baseline {x.mae_baseline:.2%}")
    for s, x in prices.by_season.items():
        lines.append(
            f"     {_name(s)}  n={x.n:<4} model {x.mae:.2%}  baseline {x.mae_baseline:.2%}"
        )
    return "\n".join(lines)
