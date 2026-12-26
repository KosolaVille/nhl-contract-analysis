"""Valuation run: from GAR history, contracts and caps to valued contracts. No I/O."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import date
from math import sqrt
from statistics import fmean

from nhl_model import skater_next
from nhl_model.aging import OLD_AGE, TREND_WEIGHT, Curve, age_change, aging_curve, trend
from nhl_model.backtest import (
    GarBySeason,
    projection_rmse,
    rate_noise,
    reliability,
    walk_forward,
)
from nhl_model.breakeven import (
    BreakEven,
    StatSample,
    break_even,
    cap_path,
    comparables,
    fit_stat_map,
    next_season,
)
from nhl_model.features import age_on, previous_seasons
from nhl_model.gar import (
    GarRow,
    replacement_rates,
    role_levels,
    with_replacement_rates,
    with_role_replacement,
)
from nhl_model.goalies import MIN_FIT_TOI_SEC as GOALIE_MIN_FIT_TOI_SEC
from nhl_model.goalies import (
    GoalieBySeason,
    GoalieTest,
    Shrinkage,
    Workload,
    fit_workload,
    project_goalie,
    recent_toi,
    season_sd,
)
from nhl_model.goalies import backtest as goalie_backtest
from nhl_model.goalies import fit_shrinkage as fit_goalie_shrinkage
from nhl_model.goalies import gar_by_season as goalie_gar_rows
from nhl_model.next_contract import (
    MAX_TERM,
    MIN_PLATFORM_GP,
    TERM_AGE_WEIGHT,
    Deal,
    Extension,
    Likely,
    LooTest,
    NextContract,
    Offer,
    SeasonLine,
    deserved,
    fa_status,
    likely,
    loo_test,
    nearest,
    platform,
    scales,
    split,
)
from nhl_model.role import Role, job_error, jobs_of, project_role
from nhl_model.skater_next import (
    Sheets,
    Signed,
    SkaterFacts,
    WalkForward,
    season_over,
)
from nhl_model.talks import Talks, load_talks, within
from nhl_model.valuation import (
    MAX_CONTRACT_SHARE,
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
    # Upcoming RFAs and UFAs (Ville 2026-12-11): deserved and likely next contract, and
    # the leave-one-out test of the comparables against the market fit (Q7).
    next_contracts: list[NextContract] = field(default_factory=list)
    next_test: LooTest | None = None
    # The second version's test (skater_next.py); in use only when it passed.
    next_walk: WalkForward | None = None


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
    box: dict[tuple[int, int], tuple[int, float, float]] | None = None,
    facts: SkaterFacts | None = None,
    price_job: bool = True,
    later_curve: Curve | None = None,
) -> Run:
    """logics: accepted optional logics, from {"aging_curve", "aging_33plus", "trend",
    "old_toi_pace", "role_replacement", "season_noise", "position_base"}.

    progress: share of the target season's games played. When the season is under way
    (0 < progress < 1) its GAR rows are the season so far: they are kept out of every fit
    and backtest and used only to value the target season (Q1/Q7, 2026-12-10).

    box: (player_id, season_id) -> (games, points, toi_sec) from the regular season box
    score. With it, the run also predicts the next contract of every skater whose
    contract ends after the target season (next_contracts, next_test).

    facts: with them the next contracts come from the second version (skater_next.py), if
    it predicts signed deals better than the first (next_walk).

    price_job: with facts and a price per position, a defenceman's minutes are priced
    beside his GAR (role.py). The next contracts do not use this price: Deserved has its
    own, and the test that decides whether Likely is shown stays on GAR alone.

    later_curve: how a projection ages after the target season (later_years.py), for
    break-even, the whole contract and the first version of Deserved (the second has its
    own forecast). Without it they use the league's season-to-season changes, as the
    optional logics do."""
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
    # Interval width: the error of past projections, each fitted only on the seasons before
    # its target (walk-forward, card 0001). An all-season fit would have seen the answers.
    past = walk_forward(gar)
    sigma = projection_rmse(past, gar)
    # Per position: a defenceman's GAR varies less than a forward's (Q21 follow-up).
    sigma_pos = {
        pos: projection_rmse(
            past, {sid: [r for r in rows if r.position_group == pos] for sid, rows in gar.items()}
        )
        for pos in ("F", "D")
    }
    full_curve = aging_curve(gar, birth_dates)
    curve = full_curve if logics & {"aging_curve", "aging_33plus"} else {}
    later = later_curve or full_curve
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

    # Defencemen's jobs by player and season; the season under way as played so far.
    use_job = facts is not None and price_job and price_by_position
    jobs = jobs_of(facts.box) if use_job else {}

    def job(player_id: int, position_group: str, season: int) -> Role:
        if position_group != "D" or player_id not in jobs:
            return Role()
        now = jobs[player_id].get(season) if season == target and under_way else None
        return project_role(jobs[player_id], season, now, progress or 0.0)

    samples = []
    sample_ids: list[int] = []  # contract_id of each market sample
    sample_players: list[int] = []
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
                job(c["player_id"], p.position_group, s),
            )
        )
        sample_ids.append(c["contract_id"])
        sample_players.append(c["player_id"])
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
    gar_only = dict(by_pos)
    if jobs:
        by_pos["D"] = fit_market(
            [s for s in samples if s.position_group == "D"],
            with_base="position_base" in logics,
            with_role=True,
        )

    def _market_for(pos: str) -> Market:
        if price_by_position:
            return by_pos[pos]
        return market_d if pos == "D" else market

    job_market = _market_for("D")
    job_sd = job_error(gar, jobs, lambda r: job_market.for_role(r).role_pct) if jobs else 0.0
    played = min(max(progress or 0.0, 0.0), 1.0) if under_way else 0.0

    def _market_of(p: Projection) -> Market:
        """His position's market with his own expected job this season in it."""
        m = _market_for(p.position_group)
        if p.position_group != "D":
            return m
        return m.for_role(job(p.player_id, "D", target), job_sd * (1 - played))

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
        m = _market_of(p)
        v = value_contract(p, float(c["cap_hit"]), c["signing_status"], cap, minimum, m)
        valued.append((c, p, v))

    def _played(p: Projection) -> dict[int, Role] | None:
        """His job by season, this one as played so far. If the box score lags the GAR rows
        this season's is the expected one, not none."""
        if p.position_group != "D" or not jobs:
            return None
        his = dict(jobs.get(p.player_id, {}))
        if played and p.realized_gar is not None:
            his.setdefault(target, job(p.player_id, "D", target).times(played))
        return his

    def _season_market(p: Projection) -> Market:
        """The same with this season's own job, at its pace."""
        m = _market_for(p.position_group)
        so_far = (_played(p) or {}).get(target)
        if so_far is None or not played:
            return m
        # As wide as season_projection makes GAR: read from the played share alone.
        return m.for_role(so_far.times(1 / played), job_sd * (1 - played) / sqrt(played))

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
                m = _season_market(sp)
                v = value_contract(sp, float(c["cap_hit"]), c["signing_status"], cap, minimum, m)
                season_view.append((c, sp, v))

    def _relative(rows: list[tuple[dict, Projection, Valuation]], market_of):
        items = []
        for c, p, v in rows:
            m = market_of(p)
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
            float(c["cap_hit"]),
            past,
            caps,
            _market_for(p.position_group),
            p,
            progress or 0.0,
            _played(p),
        )
        if t is not None:
            to_date_view.append((c, t, to_date_valuation(t, float(c["cap_hit"]), minimum)))

    if relative_category:
        valued = _relative(valued, _market_of)
        season_view = _relative(season_view, _season_market)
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
    # The job ages by the league's season-to-season changes in what a job is worth.
    job_curve = (
        aging_curve(
            {
                sid: [
                    replace(r, gar=job_market.for_role(jobs[r.player_id].get(sid)).role_pct)
                    for r in rows
                    if r.position_group == "D" and r.player_id in jobs
                ]
                for sid, rows in gar.items()
            },
            birth_dates,
        )
        if jobs
        else {}
    )

    def _later_job(p: Projection, season: int) -> Role:
        his = job(p.player_id, p.position_group, target)
        born = birth_dates.get(p.player_id)
        worth = job_market.for_role(his).role_pct
        if born is None or worth <= 0 or season == target:
            return his
        step = age_change(job_curve, "D", age_on(born, target), age_on(born, season))
        return his.times(max(1 + step * p.toi_sec / 3600 / worth, 0.0))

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
            role_pct={
                sid: m.for_role(_later_job(p, sid)).role_pct
                for sid, _, _ in cap_path(caps, target, left)
            },
            curve=later,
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
                _later_job(p, y.season_id) if p.position_group == "D" else None,
                0.0
                if p.position_group != "D"
                else job_sd * (1 - played if y.season_id == target else 1),
            )
            for y in b.years
            if not (target in gar and y.season_id == target)
        ]
        first = c["start_season"] // 10000
        done = [
            (sid, rows_by_key.get((c["player_id"], sid)))
            for sid in (y * 10000 + y + 1 for y in range(first, last))
        ]
        past = contract_to_date(
            float(c["cap_hit"]),
            done,
            caps,
            _market_for(p.position_group),
            roles=_played(p),
        )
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

    next_contracts: list[NextContract] = []
    next_test = None
    next_walk = None
    if box is not None:
        next_contracts, next_test, next_walk = _next_contracts(
            gar_all=gar,
            current=current,
            box=box,
            contracts=contracts,
            valued=valued,
            caps=caps,
            target=target,
            birth_dates=birth_dates,
            samples=samples,
            sample_ids=sample_ids,
            sample_players=sample_players,
            curve=later,
            market_for=gar_only.__getitem__ if price_by_position else _market_for,
            with_base="position_base" in logics,
            facts=facts,
            progress=progress,
        )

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
        next_contracts,
        next_test,
        next_walk,
    )


def _july_1_age(born: date | None, season: int) -> float | None:
    if born is None:
        return None
    return round((date(season // 10000, 7, 1) - born).days / 365.25, 2)


def _next_contracts(
    *,
    gar_all: GarBySeason,
    current: dict[int, GarRow],
    box: dict[tuple[int, int], tuple[int, float, float]],
    contracts: list[dict],
    valued: list[tuple[dict, Projection, Valuation]],
    caps: dict[int, tuple[float, float]],
    target: int,
    birth_dates: dict[int, date],
    samples: list[MarketSample],
    sample_ids: list[int],
    sample_players: list[int],
    curve,
    market_for,
    with_base: bool,
    facts: SkaterFacts | None,
    progress: float | None,
) -> tuple[list[NextContract], LooTest, WalkForward | None]:
    """Deserved and likely next contract for skaters whose contract ends after target."""
    split_by_key = {
        (r.player_id, r.season_id): split(r.components) for rows in gar_all.values() for r in rows
    }
    split_by_key |= {(pid, target): split(r.components) for pid, r in current.items()}

    def lines(player_id: int, season: int) -> list[SeasonLine]:
        out = []
        for sid in previous_seasons(season):
            b = box.get((player_id, sid))
            g = split_by_key.get((player_id, sid))
            if b is None or g is None:
                continue
            out.append(SeasonLine(b[0], b[1], b[2], g[0], g[1]))
        return out

    pos_of = {p.player_id: p.position_group for _, p, _ in valued}
    for rows in gar_all.values():
        for r in rows:
            pos_of.setdefault(r.player_id, r.position_group)

    deals = []
    for c in contracts:
        if c["signing_status"] not in ("UFA", "RFA"):
            continue
        s = signing_season(c["signing_date"], c["start_season"])
        born = birth_dates.get(c["player_id"])
        pos = pos_of.get(c["player_id"])
        if s not in caps or born is None or pos is None:
            continue
        plat = platform(lines(c["player_id"], s))
        if plat is None or plat.games < MIN_PLATFORM_GP:
            continue
        deals.append(
            Deal(
                contract_id=c["contract_id"],
                player_id=c["player_id"],
                position_group=pos,
                status=c["signing_status"],
                signing_season=s,
                age=age_on(born, s),
                cap_pct=float(c["cap_hit"]) / caps[s][0],
                term=c["length_years"],
                cap_hit=float(c["cap_hit"]),
                platform=plat,
            )
        )

    # Q7: the market fit's guess for each deal, refitted without it.
    signed = {c["contract_id"]: c for c in contracts}
    market_pred: dict[int, float] = {}
    for i, (cid, smp) in enumerate(zip(sample_ids, samples, strict=True)):
        others = [
            o for j, o in enumerate(samples) if j != i and o.position_group == smp.position_group
        ]
        m = fit_market(others, with_base=with_base)
        c = signed[cid]
        s = signing_season(c["signing_date"], c["start_season"])
        cap, minimum = caps[s]
        raw = (
            minimum / cap
            + m.base_pct
            + m.price_pct * smp.projected_gar
            + (m.rfa_discount_pct if smp.is_rfa else 0.0)
        )
        market_pred[cid] = min(max(raw, minimum / cap), MAX_CONTRACT_SHARE)
    test = loo_test(deals, market_pred)

    year = target // 10000
    first_new = next_season(target)
    path = cap_path(caps, first_new, MAX_TERM)
    new_cap = path[0][1]
    extended = {
        c["player_id"]: c
        for c in contracts
        if c["start_season"] == first_new and c["signing_status"] != "ELC"
    }
    sc = scales(deals)
    # One prediction per player: if two of his contracts end now, the later-starting one.
    expiring: dict[int, tuple[dict, Projection]] = {}
    for c, p, _ in valued:
        if c["start_season"] // 10000 + c["length_years"] - 1 != year:
            continue
        seen = expiring.get(c["player_id"])
        if seen is None or c["start_season"] > seen[0]["start_season"]:
            expiring[c["player_id"]] = (c, p)
    out = []
    for c, p in expiring.values():
        pid = c["player_id"]
        born = birth_dates.get(pid)
        pos = p.position_group
        status = fa_status(c.get("expiry_status"), _july_1_age(born, first_new))
        d = deserved(
            gar=p.gar_full if p.gar_full is not None else p.gar,
            toi_sec=p.toi_sec,
            position_group=pos,
            age_now=age_on(born, target),
            path=path,
            market=market_for(pos),
            curve=curve,
            age_at=lambda season, born=born: age_on(born, season),
        )
        lk = None
        plat = platform(lines(pid, first_new))
        age_new = age_on(born, first_new)
        if plat is not None and plat.games >= MIN_PLATFORM_GP and age_new is not None:
            nb = nearest(deals, pos, status, age_new, plat, sc, exclude_player=pid)
            by_age = (
                nearest(
                    deals,
                    pos,
                    status,
                    age_new,
                    plat,
                    sc,
                    exclude_player=pid,
                    age_weight=TERM_AGE_WEIGHT,
                )
                if test.term_by_age
                else None
            )
            lk = likely(nb, new_cap, by_age, max_term=MAX_TERM)
        ext = extended.get(pid)
        out.append(
            NextContract(
                player_id=pid,
                contract_id=c["contract_id"],
                position_group=pos,
                status=status,
                age=age_new,
                deserved=d,
                likely=lk,
                extension=Extension(
                    ext["contract_id"],
                    float(ext["cap_hit"]),
                    ext["length_years"],
                    float(ext["cap_hit"]) / new_cap,
                )
                if ext
                else None,
            )
        )
    walk = None
    if facts is not None:
        rows = {(r.player_id, sid): r for sid, rs in gar_all.items() for r in rs}
        rows |= {(pid, target): r for pid, r in current.items()}
        sheets = Sheets(
            lines={k: replace(b, gar=rows[k].gar) for k, b in facts.box.items() if k in rows},
            career=facts.career,
            births=birth_dates,
            height_cm=facts.height_cm,
            centres=facts.centres,
            defence={r.player_id for r in rows.values() if r.position_group == "D"},
            season=target,
            progress=progress if progress and current else 1.0,
        )
        last_full = max((sid for sid in gar_all if sid <= target), default=target)
        out, walk = _second_version(out, deals, contracts, caps, path, sheets, last_full)
    return out, test, walk


def _second_version(
    first: list[NextContract],
    deals: list[Deal],
    contracts: list[dict],
    caps: dict[int, tuple[float, float]],
    path: list[tuple[int, float, float]],
    sheets: Sheets,
    last_full: int,
) -> tuple[list[NextContract], WalkForward | None]:
    """The first version's predictions with Deserved and Likely from skater_next.py, for
    everyone with enough games; unchanged if it does not beat the first version."""
    by_id = {d.contract_id: d for d in deals}
    bonuses = skater_next.load_bonuses()
    signed = []
    for c in contracts:
        if c["contract_id"] not in by_id:
            continue
        s = signing_season(c["signing_date"], c["start_season"])
        over = season_over(c["signing_date"])
        p = skater_next.profile(sheets, c["player_id"], s, over)
        if p is None:
            continue
        cap = caps.get(c["start_season"], caps[s])[0]
        signed.append(
            Signed(
                contract_id=c["contract_id"],
                player_id=c["player_id"],
                signed=c["signing_date"] or date(s // 10000, 7, 1),
                league=next_season(s) if over else s,
                rfa=c["signing_status"] == "RFA",
                term=c["length_years"],
                share=float(c["cap_hit"]) / cap,
                floor=caps[s][1] / caps[s][0],
                cap=cap,
                profile=p,
                stayed=c.get("stayed"),
                bonus=bonuses.get((c["player_id"], c["start_season"]), 0.0) / cap,
                dated=c["signing_date"] is not None,
            )
        )
    if len(signed) < skater_next.MIN_FIT_DEALS:
        return first, None

    def nearest_deals(d: Signed, past: list[Signed]) -> float | None:
        pool, me = [by_id[x.contract_id] for x in past], by_id[d.contract_id]
        got = likely(
            nearest(
                pool,
                me.position_group,
                me.status,
                me.age,
                me.platform,
                scales(pool),
                exclude_player=me.player_id,
            ),
            1.0,
        )
        return got.cap_pct if got else None

    walk = skater_next.walk_forward(signed, nearest_deals)
    if walk is None or not walk.passed:
        return first, walk
    ahead = skater_next.fit_forecast(sheets, next_season(last_full))

    def price(on: list[Signed]) -> tuple[dict[float, skater_next.Worth], skater_next.Star | None]:
        """Each position's price and the star premium."""
        got = {
            pos: skater_next.fit_worth([d for d in on if d.profile.defence == pos], ahead)
            for pos, fits in ahead.items()
            if fits
        }
        worth = {pos: w for pos, w in got.items() if w is not None}
        return worth, skater_next.fit_star(on, ahead, worth, leagues)

    first_new, new_cap, minimum = path[0]
    reported = load_talks(first_new)
    seasons = {d.league for d in signed} | {first_new}
    leagues = {sid: skater_next.league(sheets, ahead, sid) for sid in seasons}
    prices = price(signed)
    fit, team = skater_next.fit_likely(signed), skater_next.fit_team(signed)
    out = []
    for n in first:
        p = skater_next.profile(sheets, n.player_id, first_new)
        if p is None:
            out.append(n)
            continue
        # His own signed extension must not help to predict itself (Q8).
        own, side, (worth, star) = fit, team, prices
        if n.extension:
            others = [d for d in signed if d.player_id != n.player_id]
            own, side = skater_next.fit_likely(others), skater_next.fit_team(others)
            worth, star = price(others)
        rfa = n.status == "RFA"
        shares = {
            t: own.share(p, rfa, t, minimum / new_cap, own.newest) for t in range(1, len(path) + 1)
        }
        term = own.years(p, rfa, len(path))
        aav = shares[term] * new_cap
        # A signed deal is compared with what the model said, not with the rumours.
        talks = None if n.extension else reported.get(n.player_id)
        limits = (minimum, MAX_CONTRACT_SHARE * new_cap)
        stay, new = (
            Offer(o.aav * new_cap, o.term) if o else None
            for o in skater_next.by_team(
                own, side, p, rfa, minimum / new_cap, own.newest, talks.years if talks else None
            )
        )
        lk = Likely(
            cap_pct=shares[term],
            aav=aav,
            term=term,
            neighbours=n.likely.neighbours if n.likely else [],
            aav_by_term={t: s * new_cap for t, s in shares.items()},
            low=min(max(aav * walk.low, limits[0]), aav),
            high=max(min(aav * walk.high, limits[1]), aav),
            stay=stay,
            new=new,
        )
        if talks:
            lk = _with_talks(lk, talks, new_cap)
        d = n.deserved
        if p.defence in worth:
            extra = 0.0
            if star:
                level = fmean(skater_next.forecast(ahead, p, skater_next.STAR_YEARS))
                z = skater_next.standing(p, level, leagues[first_new], worth)
                extra = star.share(z, p.age)
            d = skater_next.deserved(p, ahead, worth[p.defence], path, extra)
        out.append(replace(n, deserved=d, likely=lk))
    return out, walk


def _with_talks(lk: Likely, talks: Talks, cap: float) -> Likely:
    """Every likely price given what the press has reported of his talks."""
    ceiling = MAX_CONTRACT_SHARE * cap
    term = min(talks.years, MAX_TERM) if talks.years else lk.term
    prices = lk.aav_by_term or {lk.term: lk.aav}
    got = {t: within(aav, talks, ceiling) for t, aav in prices.items()}

    def offer(o: Offer | None) -> Offer | None:
        return Offer(within(o.aav, talks, ceiling).mean, o.term) if o else None

    return replace(
        lk,
        cap_pct=got[term].mean / cap,
        aav=got[term].mean,
        term=term,
        aav_by_term={t: r.mean for t, r in got.items()},
        low=got[term].low,
        high=got[term].high,
        stay=offer(lk.stay),
        new=offer(lk.new),
        talks=talks,
        model=Offer(lk.aav, lk.term),
    )


@dataclass(frozen=True)
class GoalieRun:
    test: GoalieTest
    shrinkage: Shrinkage
    market: Market
    market_source: str  # "goalies" or "forwards" (fallback when too few goalie deals)
    valued: list[tuple[dict, Projection, Valuation]]
    season_view: list[tuple[dict, Projection, Valuation]]
    to_date_view: list[tuple[dict, ToDate, Valuation]]
    contract_view: list[tuple[dict, WholeContract, Valuation]]
    skipped: int  # goalie contracts in force without a MoneyPuck season to project from
    workload: Workload | None = None  # None: too few seasons to fit it on


# The goalie price per goal needs this many UFA/RFA goalie deals; below it, or if the fit
# is not positive, the forwards' price is used and the report says so.
MIN_GOALIE_MARKET = 15


def run_goalies(
    seasons: GoalieBySeason,
    contracts: list[dict],
    goalie_ids: set[int],
    caps: dict[int, tuple[float, float]],
    target: int,
    fallback_market: Market,
    progress: float | None = None,
    relative_category: bool = True,
) -> GoalieRun:
    """Goalie contracts in force in target, valued like skaters' on goalie GAR.

    A season under way (0 < progress < 1) stays out of the shrinkage, the replacement
    level and the backtest, and is used only for the target season, as for skaters."""
    under_way = progress is not None and 0 < progress < 1 and target in seasons
    now_rows = {r.player_id: r for r in seasons.get(target, [])} if under_way else {}
    # Nothing after target, and a season under way only for the target season itself.
    complete = {
        sid: rows
        for sid, rows in seasons.items()
        if sid < target or (sid == target and not under_way)
    }
    test = goalie_backtest(complete)
    sh = fit_goalie_shrinkage(complete, test.k_mult)
    a = progress or 0.0

    work = fit_workload(complete)

    def known(player_id: int, season: int):
        hist = [
            r
            for sid in previous_seasons(season)
            for r in complete.get(sid, [])
            if r.player_id == player_id
        ]
        now = now_rows.get(player_id) if season == target else None
        return hist, now, a if now else 0.0

    def projection(player_id: int, season: int) -> Projection | None:
        hist, now, played = known(player_id, season)
        return project_goalie(
            hist, season, sh, test.sigma, now, played, work_sd=test.work_sd, work=work
        )

    mine = [c for c in contracts if c["player_id"] in goalie_ids]
    samples = []
    for c in mine:
        if c["signing_status"] not in ("UFA", "RFA"):
            continue
        s = signing_season(c["signing_date"], c["start_season"])
        p = projection(c["player_id"], s)
        hist, now, played = known(c["player_id"], s)
        if s not in caps or p is None or recent_toi(hist, s, now, played) < GOALIE_MIN_FIT_TOI_SEC:
            continue
        cap_s, min_s = caps[s]
        samples.append(
            MarketSample(
                p.gar, c["signing_status"] == "RFA", (float(c["cap_hit"]) - min_s) / cap_s, "G"
            )
        )
    market, source = fit_market(samples), "goalies"
    if market.n < MIN_GOALIE_MARKET or market.price_pct <= 0:
        market, source = fallback_market, "forwards"

    cap, minimum = caps[target]
    year = target // 10000
    valued, skipped = [], 0
    for c in mine:
        first = c["start_season"] // 10000
        if not first <= year < first + c["length_years"]:
            continue
        p = projection(c["player_id"], target)
        if p is None:
            skipped += 1
            continue
        valued.append(
            (
                c,
                p,
                value_contract(p, float(c["cap_hit"]), c["signing_status"], cap, minimum, market),
            )
        )

    xg_per_hour = _xg_per_hour(complete)
    season_view = []
    if 0 < a < 1:
        for c, p, _ in valued:
            # sd of a season's GSAx over h hours is sigma * sqrt(xG per hour * h).
            sp = season_projection(p, a, 0.0, test.sigma * sqrt(xg_per_hour))
            if sp is not None:
                v = value_contract(
                    sp, float(c["cap_hit"]), c["signing_status"], cap, minimum, market
                )
                season_view.append((c, sp, v))

    gar_rows = goalie_gar_rows(complete, sh.replacement)
    rows_by_key = {(r.player_id, r.season_id): r for rows in gar_rows.values() for r in rows}
    last = year + 1 if target in complete else year
    to_date_view, contract_view = [], []
    for c, p, v in valued:
        first = c["start_season"] // 10000
        done = [
            (sid, rows_by_key.get((c["player_id"], sid)))
            for sid in (y * 10000 + y + 1 for y in range(first, last))
        ]
        t = contract_to_date(float(c["cap_hit"]), done, caps, market, p, a)
        if t is not None:
            to_date_view.append((c, t, to_date_valuation(t, float(c["cap_hit"]), minimum)))
        left = first + c["length_years"] - year
        # A full later season.
        full_sd = season_sd(
            p.gar_full or p.gar, xg_per_hour * p.toi_sec / 3600, test.sigma, test.work_sd
        )
        future = []
        for sid, cap_y, min_y in cap_path(caps, target, left):
            if target in complete and sid == target:
                continue
            sd = (p.gar_high - p.gar) / Z90 if sid == target else full_sd
            future.append(FutureYear(sid, cap_y, min_y, p.gar_full or p.gar, sd))
        past = contract_to_date(float(c["cap_hit"]), done, caps, market)
        w = whole_contract(float(c["cap_hit"]), past, future, market, v.factors)
        if w is not None:
            contract_view.append((c, w, w.valuation))

    if relative_category:

        def rel(rows):
            items = [
                (
                    "G",
                    prob_worth_cap_hit(p, float(c["cap_hit"]), cap, minimum, market),
                    float(c["cap_hit"]),
                    v,
                )
                for c, p, v in rows
            ]
            new = relative_categories(items)
            return [(c, p, nv) for (c, p, _), nv in zip(rows, new, strict=True)]

        valued = rel(valued)
        season_view = rel(season_view)
        cats = relative_categories(
            [
                ("G", 1.0 if v.surplus > 0 else 0.0, float(c["cap_hit"]), v)
                for c, _, v in to_date_view
            ]
        )
        to_date_view = [(c, t, nv) for (c, t, _), nv in zip(to_date_view, cats, strict=True)]
        cats = relative_categories(
            [("G", w.prob_worth, float(c["cap_hit"]), v) for c, w, v in contract_view]
        )
        contract_view = [(c, w, nv) for (c, w, _), nv in zip(contract_view, cats, strict=True)]

    return GoalieRun(
        test, sh, market, source, valued, season_view, to_date_view, contract_view, skipped, work
    )


def _xg_per_hour(seasons: GoalieBySeason) -> float:
    xg = sum(sum(r.xg.values()) for rows in seasons.values() for r in rows)
    hours = sum(r.toi_sec for rows in seasons.values() for r in rows) / 3600
    return xg / hours if hours else 2.5
