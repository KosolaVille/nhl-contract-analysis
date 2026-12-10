"""Valuation run: from GAR history, contracts and caps to valued contracts. No I/O."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import date

from nhl_model.aging import OLD_AGE, TREND_WEIGHT, age_change, aging_curve, trend
from nhl_model.backtest import (
    GarBySeason,
    projection_rmse,
    rate_noise,
    reliability,
    shrunk_projector,
)
from nhl_model.breakeven import (
    BreakEven,
    StatSample,
    break_even,
    cap_path,
    comparables,
    fit_stat_map,
)
from nhl_model.features import age_on, previous_seasons
from nhl_model.gar import (
    GarRow,
    replacement_rates,
    role_levels,
    with_replacement_rates,
    with_role_replacement,
)
from nhl_model.valuation import (
    OLD_NOW_AGE,
    YOUTH_AGE,
    Z90,
    FutureYear,
    Market,
    MarketSample,
    Projection,
    ToDate,
    Valuation,
    WholeContract,
    contract_to_date,
    fit_market,
    prob_worth_cap_hit,
    project,
    relative_categories,
    season_projection,
    signing_season,
    to_date_valuation,
    value_contract,
    whole_contract,
)

MIN_FIT_TOI_SEC = 18_000  # 300 minutes of projected ice time to enter the market fit
# A season under way takes its replacement level from this many complete seasons before it.
REPLACEMENT_SEASONS = 3


@dataclass(frozen=True)
class Run:
    market: Market
    market_by_position: dict[str, Market]
    sigma_per60: float
    valued: list[tuple[dict, Projection, Valuation]]
    skipped: int  # contracts covering the season without NHL history to project from
    sigma_by_position: dict[str, float] = field(default_factory=dict)
    market_with_youth: Market | None = None
    breakeven: dict[int, BreakEven] = field(default_factory=dict)  # contract_id ->
    # "This season" view (Ville 2026-12-10): this season's own play only; contracts whose
    # player has not yet played enough are left out ("Too early").
    season_view: list[tuple[dict, Projection, Valuation]] = field(default_factory=list)
    # "Contract so far" view: seasons played under the contract, per season; contracts
    # with no completed season under them are left out.
    to_date_view: list[tuple[dict, ToDate, Valuation]] = field(default_factory=list)
    # "Whole contract" view (the default): played seasons + the projected rest, per season.
    contract_view: list[tuple[dict, WholeContract, Valuation]] = field(default_factory=list)
    # season_noise candidate: the sd of a one-hour GAR rate by position, when in use.
    rate_noise: dict[str, float] = field(default_factory=dict)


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
    d_price_mult: float = 1.0,
    stat_samples: list[StatSample] | None = None,
    relative_category: bool = True,
    progress: float | None = None,
) -> Run:
    """logics: accepted optional logics, from {"aging_curve", "aging_33plus", "trend",
    "old_toi_pace", "role_replacement", "season_noise", "position_base"}.

    progress: share of the target season's games played. When the season is under way
    (0 < progress < 1) its GAR rows are the season so far: they are kept out of every fit
    and backtest and used only to value the target season (Q1/Q7, 2026-12-10)."""
    birth_dates = birth_dates or {}
    current: dict[int, GarRow] = {}
    under_way = progress is not None and 0 < progress < 1 and target in gar
    gar_now = gar.get(target, []) if under_way else []
    if under_way:
        gar = {sid: rows for sid, rows in gar.items() if sid < target}
    # Levels come from the rows as built (fringe replacement), before any role rewrite.
    recent = [r for sid in sorted(gar)[-REPLACEMENT_SEASONS:] for r in gar[sid]]
    if "role_replacement" in logics:
        # Each complete season against its own role levels (Q6 candidate).
        gar = {sid: with_role_replacement(rows, role_levels(rows)) for sid, rows in gar.items()}
    if under_way:
        rows = gar_now
        if recent and "role_replacement" in logics:
            rows = with_role_replacement(gar_now, role_levels(recent), progress or 1.0)
        elif recent:
            rows = with_replacement_rates(gar_now, replacement_rates(recent))
        current = {r.player_id: r for r in rows}
    rel = reliability(gar)
    shrunk = shrunk_projector(rel)
    sigma = projection_rmse(shrunk, gar)
    # Per position: a defenceman's GAR varies less than a forward's (Q21 follow-up).
    sigma_pos = {
        pos: projection_rmse(
            shrunk, {sid: [r for r in rows if r.position_group == pos] for sid, rows in gar.items()}
        )
        for pos in ("F", "D")
    }
    full_curve = aging_curve(gar, birth_dates)
    curve = full_curve if logics & {"aging_curve", "aging_33plus"} else {}
    min_age = OLD_AGE if "aging_33plus" in logics and "aging_curve" not in logics else 0.0
    histories: dict[int, dict[int, list[GarRow]]] = {}

    def shift(h: list[GarRow], season: int) -> float:
        value = 0.0
        last = max(h, key=lambda r: r.season_id)
        born = birth_dates.get(last.player_id)
        if curve and born is not None and age_on(born, season) >= min_age:
            value += age_change(
                curve, last.position_group, age_on(born, last.season_id), age_on(born, season)
            )
        if "trend" in logics:
            value += TREND_WEIGHT * trend(h)
        return value

    def youth(player_id: int, season: int) -> float:
        born = birth_dates.get(player_id)
        return max(0.0, YOUTH_AGE - age_on(born, season)) if born else 0.0

    def projection(player_id: int, season: int) -> Projection | None:
        if season not in histories:
            histories[season] = _history(gar, season)
        h = histories[season].get(player_id)
        now = current.get(player_id) if season == target else None
        if not h and now is None:
            return None
        group = (h[0] if h else now).position_group
        sig = sigma_pos.get(group) or sigma
        born = birth_dates.get(player_id)
        old = born is not None and age_on(born, season) >= OLD_NOW_AGE
        return project(
            h or [],
            season,
            rel,
            sig,
            shift(h, season) if h else 0.0,
            now,
            progress or 0.0,
            old,
            "old_toi_pace" in logics,
        )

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
                youth(c["player_id"], s),
            )
        )
    if d_price_mult <= 0:
        raise ValueError("d_price_mult must be positive")
    # Candidate (2026-12-10): one price, but a defenceman's GAR counts d_price_mult times.
    scaled = [
        replace(s, projected_gar=s.projected_gar * d_price_mult) if s.position_group == "D" else s
        for s in samples
    ]
    market = fit_market(scaled)
    market_d = replace(market, price_pct=market.price_pct * d_price_mult)
    market_youth = fit_market(samples, with_youth=True)
    by_pos = {
        pos: fit_market(
            [s for s in samples if s.position_group == pos],
            with_base="position_base" in logics,
        )
        for pos in ("F", "D")
    }

    def _market_for(pos: str) -> Market:
        if price_by_position:
            return by_pos[pos]
        return market_d if pos == "D" else market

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
        m = _market_for(p.position_group)
        v = value_contract(p, float(c["cap_hit"]), c["signing_status"], cap, minimum, m)
        valued.append((c, p, v))

    season_view = []
    noise = rate_noise(gar) if "season_noise" in logics else {}
    if progress and 0 < progress < 1:
        for c, p, _ in valued:
            sp = season_projection(
                p,
                progress,
                sigma_pos.get(p.position_group) or sigma,
                noise.get(p.position_group) if "season_noise" in logics else None,
            )
            if sp is not None:
                m = _market_for(sp.position_group)
                v = value_contract(sp, float(c["cap_hit"]), c["signing_status"], cap, minimum, m)
                season_view.append((c, sp, v))

    def _relative(rows: list[tuple[dict, Projection, Valuation]]):
        items = []
        for c, p, v in rows:
            m = _market_for(p.position_group)
            prob = prob_worth_cap_hit(p, float(c["cap_hit"]), cap, minimum, m)
            items.append((p.position_group, prob, float(c["cap_hit"]), v))
        new = relative_categories(items)
        return [(c, p, nv) for (c, p, _), nv in zip(rows, new, strict=True)]

    rows_by_key = {(r.player_id, r.season_id): r for rows in gar.values() for r in rows}
    to_date_view = []
    # A finished target season (its rows still in gar) counts as a completed season; one
    # under way counts by its share through the projection; one not begun not at all.
    last = year + 1 if target in gar else year
    for c, p, _ in valued:
        first = c["start_season"] // 10000
        past = [
            (sid, rows_by_key.get((c["player_id"], sid)))
            for sid in (y * 10000 + y + 1 for y in range(first, last))
        ]
        t = contract_to_date(
            float(c["cap_hit"]), past, caps, _market_for(p.position_group), p, progress or 0.0
        )
        if t is not None:
            to_date_view.append((c, t, to_date_valuation(t, float(c["cap_hit"]), minimum)))

    if relative_category:
        valued = _relative(valued)
        season_view = _relative(season_view)
        # Measured, not projected: "likely" is simply whether the surplus is positive.
        pos_of = {p.player_id: p.position_group for _, p, _ in valued}
        cats = relative_categories(
            [
                (pos_of[c["player_id"]], 1.0 if v.surplus > 0 else 0.0, float(c["cap_hit"]), v)
                for c, _, v in to_date_view
            ]
        )
        to_date_view = [(c, t, nv) for (c, t, _), nv in zip(to_date_view, cats, strict=True)]

    stat_map = fit_stat_map(stat_samples or [])
    comps = comparables(gar, birth_dates)
    be = {}
    for c, p, _ in valued:
        m = _market_for(p.position_group)
        left = c["start_season"] // 10000 + c["length_years"] - year
        be[c["contract_id"]] = break_even(
            cap_hit=float(c["cap_hit"]),
            position_group=p.position_group,
            projected_gar=p.gar,
            later_gar=p.gar_full,
            toi_sec=p.toi_sec,
            remaining=cap_path(caps, target, left),
            price_pct=m.price_pct,
            base_pct=m.base_pct,
            curve=full_curve,
            birth_date=birth_dates.get(c["player_id"]),
            stat_map=stat_map,
            comps=comps,
        )
    contract_view = []
    for c, p, v in valued:
        b = be.get(c["contract_id"])
        if b is None:
            continue
        # A finished target season (its rows still in gar) counts as played, as in
        # "Contract so far"; one under way stays projected (its earned GAR is in p.gar).
        mins = {sid: m for sid, _, m in cap_path(caps, target, len(b.years))}
        hours = p.toi_sec / 3600
        sig = sigma_pos.get(p.position_group) or sigma
        future = [
            FutureYear(
                y.season_id,
                y.cap,
                mins[y.season_id],
                y.expected_gar,
                # This season: the projection's own (narrower) range; later: a full season.
                (p.gar_high - p.gar) / Z90 if y.season_id == target else sig * hours,
            )
            for y in b.years
            if not (target in gar and y.season_id == target)
        ]
        first = c["start_season"] // 10000
        done = [
            (sid, rows_by_key.get((c["player_id"], sid)))
            for sid in (y * 10000 + y + 1 for y in range(first, last))
        ]
        past = contract_to_date(float(c["cap_hit"]), done, caps, _market_for(p.position_group))
        w = whole_contract(
            float(c["cap_hit"]), past, future, _market_for(p.position_group), v.factors
        )
        if w is not None:
            contract_view.append((c, w, w.valuation))
    if relative_category:
        pos_of = {p.player_id: p.position_group for _, p, _ in valued}
        cats = relative_categories(
            [
                (pos_of[c["player_id"]], w.prob_worth, float(c["cap_hit"]), v)
                for c, w, v in contract_view
            ]
        )
        contract_view = [(c, w, nv) for (c, w, _), nv in zip(contract_view, cats, strict=True)]

    return Run(
        market,
        by_pos,
        sigma,
        valued,
        skipped,
        sigma_pos,
        market_youth,
        be,
        season_view,
        to_date_view,
        contract_view,
        noise,
    )
