"""Valuation run: from GAR history, contracts and caps to valued contracts. No I/O."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from nhl_model.aging import TREND_WEIGHT, age_change, aging_curve, trend
from nhl_model.backtest import (
    GarBySeason,
    projection_rmse,
    reliability,
    shrunk_projector,
)
from nhl_model.features import age_on, previous_seasons
from nhl_model.gar import GarRow
from nhl_model.valuation import (
    Market,
    MarketSample,
    Projection,
    Valuation,
    fit_market,
    project,
    signing_season,
    value_contract,
)

MIN_FIT_TOI_SEC = 18_000  # 300 minutes of projected ice time to enter the market fit


@dataclass(frozen=True)
class Run:
    market: Market
    market_by_position: dict[str, Market]
    sigma_per60: float
    valued: list[tuple[dict, Projection, Valuation]]
    skipped: int  # contracts covering the season without NHL history to project from


def _history(gar: GarBySeason, target: int) -> dict[int, list[GarRow]]:
    out: dict[int, list[GarRow]] = defaultdict(list)
    for sid in reversed(previous_seasons(target)):
        for r in gar.get(sid, []):
            out[r.player_id].append(r)
    return out


def run(
    gar: GarBySeason,
    contracts: list[dict],
    caps: dict[int, tuple[float, float]],
    target: int,
    birth_dates: dict[int, date] | None = None,
    logics: frozenset[str] = frozenset(),
    price_by_position: bool = False,
) -> Run:
    """logics: accepted optional logics, from {"aging_curve", "trend"}."""
    birth_dates = birth_dates or {}
    rel = reliability(gar)
    sigma = projection_rmse(shrunk_projector(rel), gar)
    curve = aging_curve(gar, birth_dates) if "aging_curve" in logics else {}
    histories: dict[int, dict[int, list[GarRow]]] = {}

    def shift(h: list[GarRow], season: int) -> float:
        value = 0.0
        last = max(h, key=lambda r: r.season_id)
        born = birth_dates.get(last.player_id)
        if curve and born is not None:
            value += age_change(
                curve, last.position_group, age_on(born, last.season_id), age_on(born, season)
            )
        if "trend" in logics:
            value += TREND_WEIGHT * trend(h)
        return value

    def projection(player_id: int, season: int) -> Projection | None:
        if season not in histories:
            histories[season] = _history(gar, season)
        h = histories[season].get(player_id)
        return project(h, season, rel, sigma, shift(h, season)) if h else None

    samples = []
    for c in contracts:
        if c["signing_status"] not in ("UFA", "RFA"):
            continue
        s = signing_season(c["signing_date"], c["start_season"])
        p = projection(c["player_id"], s)
        if s not in caps or p is None or p.toi_sec < MIN_FIT_TOI_SEC:
            continue
        cap, minimum = caps[s]
        samples.append(
            MarketSample(
                p.gar,
                c["signing_status"] == "RFA",
                (float(c["cap_hit"]) - minimum) / cap,
                p.position_group,
            )
        )
    market = fit_market(samples)
    by_pos = {
        pos: fit_market([s for s in samples if s.position_group == pos]) for pos in ("F", "D")
    }

    cap, minimum = caps[target]
    year = target // 10000
    valued, skipped = [], 0
    for c in contracts:
        first = c["start_season"] // 10000
        if not first <= year < first + c["length_years"]:
            continue
        p = projection(c["player_id"], target)
        if p is None:
            skipped += 1
            continue
        m = by_pos[p.position_group] if price_by_position else market
        v = value_contract(p, float(c["cap_hit"]), c["signing_status"], cap, minimum, m)
        valued.append((c, p, v))
    return Run(market, by_pos, sigma, valued, skipped)
