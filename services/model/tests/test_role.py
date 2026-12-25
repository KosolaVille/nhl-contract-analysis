"""Defencemen's minutes in the price (role.py, 2026-12-25)."""

from dataclasses import replace

import pytest
from nhl_model.pipeline import run
from nhl_model.role import Role, job_error, jobs_of, project_role, role_of
from nhl_model.skater_next import Line, SkaterFacts
from nhl_model.valuation import (
    Z50,
    Z90,
    Market,
    MarketSample,
    Projection,
    contract_to_date,
    dollars,
    fit_market,
    prob_below_replacement,
    prob_worth_cap_hit,
    to_date_valuation,
    top_factors,
    value_contract,
)
from test_pipeline import CAPS, contract, league

CAP, MIN = 100_000_000.0, 1_000_000.0
SEASONS = [y * 10000 + y + 1 for y in range(2014, 2026)]
MARKET = Market(0.004, 0.0, 10, ev_pct=0.01, sh_pct=0.005)


def proj(gar: float, sd: float) -> Projection:
    return Projection(
        1,
        20262027,
        "D",
        72_000,
        {"ev_offense": gar},
        0.0,
        gar,
        gar - Z90 * sd,
        gar + Z90 * sd,
        gar - Z50 * sd,
        gar + Z50 * sd,
    )


def test_only_time_beyond_a_fringe_role_counts():
    r = role_of(games=80, ev_toi_sec=80 * 17 * 60, sh_toi_sec=80 * 3 * 60)
    assert r.ev == pytest.approx(80 * 3 / 60)
    assert r.sh == pytest.approx(80 * 3 / 60)
    assert role_of(80, 80 * 13 * 60, 0) == Role(0.0, 0.0)


def test_expected_job_follows_the_season_weights_and_this_seasons_pace():
    seasons = {20252026: Role(5.0, 2.0), 20242025: Role(1.0, 0.0)}
    past = project_role(seasons, 20262027)
    assert past.ev == pytest.approx((0.5 * 5 + 0.3 * 1) / 0.8)
    # 40 % played, on pace for 10 h
    now = project_role(seasons, 20262027, Role(4.0, 0.0), 0.4)
    assert now.ev == pytest.approx(0.6 * past.ev + 0.4 * 10)
    assert project_role({}, 20262027, Role(4.0, 0.0), 0.4).ev == pytest.approx(10)
    assert project_role({}, 20262027) == Role()


def test_fit_recovers_the_price_of_minutes_and_never_charges_for_them():
    def deals(ev, sh):
        return [
            MarketSample(g, False, 0.004 * g + ev * a + sh * b, "D", role=Role(a, b))
            for g, a, b in [(1, 0, 1), (2, 5, 0), (3, 1, 3), (8, 2, 2), (5, 4, 4), (0, 3, 1)]
        ]

    m = fit_market(deals(0.01, 0.005), with_role=True)
    assert (m.price_pct, m.ev_pct, m.sh_pct) == pytest.approx((0.004, 0.01, 0.005))
    assert fit_market(deals(0.01, 0.005)).ev_pct == 0
    m = fit_market(deals(0.01, -0.005), with_role=True)
    assert m.sh_pct == 0 and m.ev_pct > 0


def test_a_trusted_defenceman_without_goals_is_not_dead_money():
    p = proj(-1.0, 2.0)
    alone = value_contract(p, 5e6, "UFA", CAP, MIN, MARKET)
    m = MARKET.for_role(Role(4.0, 2.0))  # 5 % of the cap
    v = value_contract(p, 5e6, "UFA", CAP, MIN, m)
    assert alone.category == "Dead money" and alone.value == MIN
    assert v.category != "Dead money"
    assert v.value == pytest.approx(MIN + (0.05 - 0.004) * CAP, abs=1)
    assert ("role", 12.5) in v.factors  # 5 % of the cap / 0.4 % a goal


def test_the_jobs_own_error_widens_the_range():
    p = proj(5.0, 2.0)
    role = Role(2.0, 0.0)
    sure = value_contract(p, 5e6, "UFA", CAP, MIN, MARKET.for_role(role))
    m = MARKET.for_role(role, 0.01)
    wide = value_contract(p, 5e6, "UFA", CAP, MIN, m)
    assert wide.value == sure.value
    assert wide.value_high > sure.value_high and wide.value_low < sure.value_low
    sd = ((p.gar_high50 - p.gar) / Z50 * 0.004) ** 2 + 0.01**2
    assert wide.value_high - wide.value == pytest.approx(Z90 * sd**0.5 * CAP, rel=1e-3)
    # Less certain both ways: closer to even odds.
    unsure = prob_worth_cap_hit(p, 3e6, CAP, MIN, m)
    assert 0.5 < unsure < prob_worth_cap_hit(p, 3e6, CAP, MIN, MARKET.for_role(role))
    assert prob_below_replacement(p, m) > prob_below_replacement(p, MARKET.for_role(role))


def test_contract_so_far_prices_each_seasons_own_job():
    rows = league([20242025, 20252026])
    past = [(s, next(r for r in rows[s] if r.player_id == 3)) for s in rows]
    jobs = {20242025: Role(4.0, 0.0), 20252026: Role(1.0, 0.0)}
    t = contract_to_date(3e6, past, CAPS, MARKET, roles=jobs)
    want = sum(dollars(r.gar, *CAPS[s], MARKET.for_role(jobs[s])) for s, r in past)
    assert t.value == pytest.approx(want)
    assert t.role == pytest.approx((0.04 + 0.01) / 0.004)
    assert ("role", round(t.role, 2)) in to_date_valuation(t, 3e6, MIN, 20).factors


def _defence_league():
    """Half are defencemen; the odd half of them play 20 minutes at even strength."""
    gar = league(SEASONS)
    gar = {
        s: [replace(r, position_group="D") if r.player_id % 2 else r for r in rows]
        for s, rows in gar.items()
    }
    box = {
        (r.player_id, s): Line(
            80, 0, 0, 80 * 1300, 80 * 60 * (20 if r.player_id % 4 == 1 else 14), 0, 0, 0
        )
        for s, rows in gar.items()
        for r in rows
    }
    contracts = [
        contract(pid, "UFA", 1e6 + 0.002 * 100e6 * pid + (3e6 if pid % 4 == 1 else 0))
        for pid in range(1, 21)
    ]
    facts = SkaterFacts(box=box, career={}, height_cm={}, centres=set())
    return gar, contracts, facts


def test_run_prices_minutes_for_defencemen_only():
    gar, contracts, facts = _defence_league()
    kw = {"price_by_position": True, "relative_category": False, "facts": facts}
    old = run(gar, contracts, CAPS, 20262027, price_job=False, **kw)
    new = run(gar, contracts, CAPS, 20262027, **kw)
    values = lambda r, pos: {  # noqa: E731
        c["player_id"]: v.value for c, p, v in r.valued if p.position_group == pos
    }
    assert values(old, "F") == values(new, "F")
    miss = lambda r: sum(  # noqa: E731
        abs(v.surplus) for _, p, v in r.valued if p.position_group == "D"
    )
    assert new.market_by_position["D"].ev_pct > 0
    assert miss(new) < 0.5 * miss(old)
    assert new.market_by_position["F"].ev_pct == 0
    # GAR itself does not change, only what it takes to earn the contract.
    assert [p for _, p, _ in new.valued] == [p for _, p, _ in old.valued]
    trusted = next(c["contract_id"] for c in contracts if c["player_id"] == 17)
    assert len(new.breakeven[trusted].years) == len(old.breakeven[trusted].years)


def test_job_error_is_zero_for_a_steady_role_and_positive_for_a_changing_one():
    gar, _, facts = _defence_league()
    jobs = jobs_of(facts.box)
    assert job_error(gar, jobs, lambda r: r.ev) == pytest.approx(0.0)
    jobs[1][20252026] = Role()
    assert job_error(gar, jobs, lambda r: r.ev) > 0


def test_in_season_job_is_read_at_its_pace_and_falls_back_to_the_expected_one():
    gar, contracts, facts = _defence_league()
    a = 0.4
    share = lambda r: replace(  # noqa: E731
        r,
        season_id=20262027,
        toi_all_sec=r.toi_all_sec * a,
        components={c: v * a for c, v in r.components.items()},
        total=r.total * a,
        replacement=r.replacement * a,
        gar=r.gar * a,
    )
    gar[20262027] = [share(r) for r in gar[20252026]]
    on_pace = {
        (pid, 20262027): replace(b, games=32, ev_toi=b.ev_toi * a, sh_toi=b.sh_toi * a)
        for (pid, s), b in facts.box.items()
        if s == 20252026
    }
    kw = {"price_by_position": True, "relative_category": False, "progress": a}
    lagging = run(gar, contracts, CAPS, 20262027, facts=facts, **kw)
    live = run(gar, contracts, CAPS, 20262027, facts=replace(facts, box=facts.box | on_pace), **kw)
    pick = lambda rows: {c["player_id"]: v.value for c, _, v in rows}  # noqa: E731
    # A steady player: the season view, contract so far and the projection agree, and a box
    # score that lags the GAR rows changes nothing.
    for r in (live, lagging):
        for pid in (1, 5, 9):
            want = pick(r.valued)[pid]
            assert pick(r.season_view)[pid] == pytest.approx(want, rel=1e-3)
            assert pick(r.to_date_view)[pid] == pytest.approx(want, rel=0.05)
    assert pick(live.season_view)[1] == pytest.approx(pick(lagging.season_view)[1], rel=1e-3)
    # A player whose minutes were cut is worth less this season.
    cut = on_pace | {(1, 20262027): replace(on_pace[1, 20262027], ev_toi=32 * 60 * 14)}
    less = run(gar, contracts, CAPS, 20262027, facts=replace(facts, box=facts.box | cut), **kw)
    assert pick(less.season_view)[1] < pick(less.valued)[1] < pick(live.valued)[1]


def test_the_job_is_always_among_the_factors():
    parts = {"a": 5.0, "b": -4.0, "c": 3.0, "role": 0.5}
    assert top_factors(parts, 3) == [("a", 5.0), ("b", -4.0), ("role", 0.5)]
