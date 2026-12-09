from datetime import date

import pytest
from nhl_model.breakeven import (
    Comparable,
    StatSample,
    as_stats,
    break_even,
    breakeven_gar,
    cap_path,
    fit_stat_map,
    success_share,
)
from nhl_model.valuation import MarketSample, fit_market

CAPS = {20262027: (104e6, 850_000.0), 20272028: (113.5e6, 900_000.0)}


def test_cap_path_uses_official_then_five_percent():
    path = cap_path(CAPS, 20262027, 4)
    assert [s for s, _, _ in path] == [20262027, 20272028, 20282029, 20292030]
    assert path[1][1] == 113.5e6
    assert path[2][1] == pytest.approx(113.5e6 * 1.05)
    assert path[3][1] == pytest.approx(113.5e6 * 1.05**2)
    assert [m for _, _, m in path] == [850_000, 900_000, 950_000, 1_000_000]


def test_breakeven_gar():
    # 0.01 of the cap per goal: a 10.85M contract on a 100M cap needs 10 goals.
    assert breakeven_gar(10.85e6, 100e6, 850_000, 0.01) == pytest.approx(10.0)
    assert breakeven_gar(1e6, 100e6, 850_000, 0.0) == float("inf")


def test_stat_map_is_linear_in_gar():
    samples = [StatSample("F", g, 5 + g, 10 + 2 * g, 15 + 3 * g, 14 + 0.2 * g) for g in range(10)]
    m = fit_stat_map(samples)
    assert as_stats(m, "F", 20) == {
        "goals": 25.0,
        "assists": 50.0,
        "points": 75.0,
        "toi_per_game_min": 18.0,
    }
    assert as_stats(m, "D", 20) == {}


def test_success_share_needs_comparables():
    comps = [Comparable("F", 21.0, 5.0, [6.0, 7.0, 8.0]) for _ in range(6)]
    comps += [Comparable("F", 21.5, 4.0, [3.0, 3.0, 3.0]) for _ in range(4)]
    pct, n = success_share(comps, "F", 21.2, 5.0, [6.0, 6.0, 6.0])
    assert (pct, n) == (60.0, 10)
    assert success_share(comps[:5], "F", 21.2, 5.0, [6.0]) == (None, 5)


def test_break_even_path_for_a_young_player():
    stat_map = fit_stat_map(
        [StatSample("F", g, g, g, 2 * g, 15 + 0.1 * g) for g in range(0, 30, 3)]
    )
    curve = {"F": {20: 0.1, 21: 0.1, 22: 0.1}}  # +0.1 GAR/60 a year
    b = break_even(
        cap_hit=18e6,
        position_group="F",
        projected_gar=8.0,
        toi_sec=72_000,  # 20 h: +2 GAR a year from aging
        remaining=cap_path(CAPS, 20262027, 3),
        price_pct=0.01,
        curve=curve,
        birth_date=date(2006, 1, 1),  # 20 on 15 Sep 2026
        stat_map=stat_map,
        comps=[],
    )
    assert [y.expected_gar for y in b.years] == [8.0, 10.0, 12.0]
    need = [y.breakeven_gar for y in b.years]
    assert need[0] == pytest.approx((18e6 - 850_000) / 1.04e6, abs=0.01)
    assert b.payback_season is None  # needs 16.5, 15.1, 14.3: never reached
    assert b.years[0].required["points"] == pytest.approx(2 * need[0], abs=0.1)


def test_youth_term_separates_growth_from_rfa_status():
    # The market pays 0.005 per goal and 0.004 per year under 26; RFA status itself is free.
    samples = [
        MarketSample(g, rfa, 0.005 * g + 0.004 * y, "F", y)
        for g in (2.0, 5.0, 9.0)
        for rfa, y in ((False, 0.0), (True, 4.0), (True, 1.0), (False, 2.0))
    ]
    plain = fit_market(samples)
    young = fit_market(samples, with_youth=True)
    assert plain.rfa_discount_pct > 0  # youth premium leaks into the RFA term
    assert young.youth_pct == pytest.approx(0.004)
    assert young.rfa_discount_pct == pytest.approx(0.0, abs=1e-12)
    assert young.price_pct == pytest.approx(0.005)
