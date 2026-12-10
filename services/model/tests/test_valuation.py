from dataclasses import replace
from datetime import date

import pytest
from nhl_model.backtest import Reliability
from nhl_model.gar import COMPONENTS, GarRow
from nhl_model.valuation import (
    Market,
    MarketSample,
    Projection,
    category,
    dollars,
    fit_market,
    prob_below_replacement,
    project,
    signing_season,
    value_contract,
)

CAP, MIN = 100_000_000.0, 1_000_000.0


def test_signing_season_turns_over_on_july_first():
    assert signing_season(date(2025, 7, 1), 20262027) == 20252026
    assert signing_season(date(2025, 6, 30), 20262027) == 20242025
    assert signing_season(None, 20262027) == 20262027


def test_fit_market_recovers_price_and_rfa_discount():
    samples = [
        MarketSample(g, rfa, 0.004 * g - (0.01 if rfa else 0.0))
        for g in (2.0, 5.0, 8.0, 12.0)
        for rfa in (False, True)
    ]
    m = fit_market(samples)
    assert m.price_pct == pytest.approx(0.004)
    assert m.rfa_discount_pct == pytest.approx(-0.01)
    assert m.n == 8


def test_fit_market_without_rfa_deals():
    m = fit_market([MarketSample(10.0, False, 0.05)])
    assert m.price_pct == pytest.approx(0.005) and m.rfa_discount_pct == 0.0


def test_replacement_player_is_worth_the_minimum():
    m = Market(0.004, -0.01, 10)
    assert dollars(0.0, CAP, MIN, m) == MIN
    assert dollars(10.0, CAP, MIN, m) == pytest.approx(MIN + 4_000_000)
    # Never below the league minimum, never above the maximum contract (20 % of the cap).
    assert dollars(-1000.0, CAP, MIN, m) == MIN
    assert dollars(1000.0, CAP, MIN, m) == pytest.approx(0.20 * CAP)


@pytest.mark.parametrize(
    ("cap_hit", "gar", "low", "high", "expected"),
    [
        (3e6, 8.0, 4e6, 9e6, "Bargain"),
        (10e6, 8.0, 4e6, 9e6, "Overpay"),
        (6e6, 8.0, 4e6, 9e6, "Fair"),
        (5e6, -0.5, 0.0, 2e6, "Dead money"),
        (1.5e6, -0.5, 0.0, 2e6, "Fair"),  # cheap depth player is not dead money
    ],
)
def test_category(cap_hit, gar, low, high, expected):
    assert category(cap_hit, gar, low, high, MIN) == expected


def _row(sid, rate, toi=72_000.0):
    comps = {c: 0.0 for c in COMPONENTS}
    comps["ev_offense"] = rate * toi / 3600
    return GarRow(7, sid, "AAA", "F", toi, comps, comps["ev_offense"], 0.0, comps["ev_offense"])


def test_projection_shrinks_and_has_an_interval():
    rel = Reliability(
        weight={("F", "ev_offense"): 0.5},
        mean={("F", c): 0.0 for c in COMPONENTS},
        replacement={"F": 0.0},
    )
    history = [_row(s, 1.0) for s in (20232024, 20242025, 20252026)]
    p = project(history, 20262027, rel, sigma_per60=0.2)
    assert p.toi_sec == pytest.approx(72_000)
    assert p.gar == pytest.approx(10.0)  # 1.0/60 shrunk by half, times 20 h
    assert p.gar_high - p.gar == pytest.approx(1.645 * 0.2 * 20)
    assert p.gar_high50 - p.gar == pytest.approx(0.674 * 0.2 * 20)
    assert project([], 20262027, rel, 0.2) is None
    aged = project(history, 20262027, rel, 0.2, rate_shift=0.1)
    assert aged.components["aging"] == pytest.approx(2.0)
    assert aged.gar == pytest.approx(12.0)


def test_value_contract_reports_surplus_rfa_saving_and_factors():
    p = Projection(
        1,
        20262027,
        "F",
        72_000,
        {c: 0.0 for c in COMPONENTS} | {"powerplay": 3.0, "ev_offense": 6.0},
        1.0,
        8.0,
        6.0,
        10.0,
        gar_low50=6.0,
        gar_high50=9.0,
    )
    v = value_contract(p, 4_000_000, "RFA", CAP, MIN, Market(0.005, -0.01, 50))
    assert v.value == 5_000_000
    assert v.surplus == 1_000_000
    assert v.category == "Fair"  # low = 4.0M is not above the cap hit
    assert v.rfa_saving == 1_000_000
    assert v.factors[:3] == [("ev_offense", 6.0), ("powerplay", 3.0), ("replacement", -1.0)]


def _val(surplus, category="Fair"):
    from nhl_model.valuation import Valuation

    return Valuation(0, 0, 0, 0, 0, surplus, category, None, [])


def test_relative_categories_rank_each_position_against_itself():
    from nhl_model.valuation import relative_categories

    # D surpluses are larger in dollars, but each position gets its own top and bottom.
    f = [("F", 0.9, 1e6, _val(s * 1e6)) for s in range(-5, 6)]  # -5 .. 5 M$
    d = [("D", 0.9, 1e6, _val(s * 2e6)) for s in range(-5, 6)]
    out = relative_categories(f + d)
    cats = [v.category for v in out]
    assert cats[10] == "Bargain" and cats[21] == "Bargain"  # best F and best D
    assert cats[5] == "Fair"
    # bottom needs the overpay to be likely: prob 0.9 of being worth it -> stays Fair
    assert cats[0] == "Fair"


def test_bargain_needs_the_good_value_floor_too():
    from nhl_model.valuation import relative_categories

    # 2026-12-10: cheap D whose best surplus is +0.9 M$ is not a Bargain.
    d = [("D", 0.9, 8e5, _val(s * 1e5)) for s in range(-9, 10)]
    assert relative_categories(d)[-1].category == "Fair"


def test_good_value_still_applies_below_the_top_share():
    from nhl_model.valuation import relative_categories

    # 20 F from -0.5 to +9 M$: the top two are Bargains, the 2-8 M$ rest Good value,
    # anything under 2 M$ Fair (or Overpay at the bottom).
    f = [("F", 0.9, 1e6, _val(s * 5e5)) for s in range(-1, 19)]
    cats = [c.category for c in relative_categories(f)]
    assert cats[-2:] == ["Bargain", "Bargain"]
    assert cats[5] == "Good value"  # +2.0 M$
    assert cats[4] == "Fair"  # +1.5 M$


def test_relative_categories_need_probability_and_keep_dead_money():
    from nhl_model.valuation import relative_categories

    items = [("F", 0.1, 1e6, _val(s)) for s in range(-5, 6)]
    items[3] = ("F", 0.1, 1e6, _val(-2, "Dead money"))
    out = relative_categories(items)
    assert out[0].category == "Overpay"  # worst surplus, only 10 % likely to be worth it
    assert out[10].category == "Fair"  # best surplus but unlikely -> not a bargain
    assert out[3].category == "Dead money"


def test_prob_worth_cap_hit_is_half_at_break_even():
    from nhl_model.valuation import Z50, Projection, prob_worth_cap_hit

    m = Market(0.004, 0.0, 10)
    p = Projection(1, 20262027, "F", 60000.0, {}, 0.0, 5.0, 0, 0, 5.0 - Z50, 5.0 + Z50)
    hit = MIN + 0.004 * CAP * 5.0
    assert prob_worth_cap_hit(p, hit, CAP, MIN, m) == pytest.approx(0.5)
    assert prob_worth_cap_hit(p, hit - 0.004 * CAP, CAP, MIN, m) == pytest.approx(0.8413, abs=1e-3)


def test_in_season_value_is_the_full_season_projection():
    rel = Reliability(
        weight={("F", "ev_offense"): 1.0},
        mean={("F", c): 0.0 for c in COMPONENTS},
        replacement={"F": 0.0},
    )
    history = [_row(s, 1.0) for s in (20232024, 20242025, 20252026)]  # 20 GAR a season
    # A collapse: 40 % of the season played at a quarter of the usual rate and less ice time.
    now = _row(20262027, 0.25, toi=0.4 * 54_000)
    p = project(history, 20262027, rel, sigma_per60=0.2, current=now, progress=0.4)
    assert p.realized_gar == pytest.approx(0.25 * 6.0)  # 0.25/60 x 6 h
    # Rates: this season weighs 40 % of the season, scaled by his 6 h of an expected 20 h.
    w = 6.0 / 20.0
    rate = (1 - w) * 1.0 + w * 0.25
    full_hours = (0.6 * 72_000 + 0.4 * 54_000) / 3600
    assert p.gar_full == pytest.approx(rate * full_hours)
    # C (2026-12-10): the value is the full-season projection; earned GAR is shown beside it.
    assert p.gar == pytest.approx(p.gar_full)
    assert p.gar < 20 * 0.8  # well below what history alone says
    # What this season shows narrows the interval as far as its rates are used.
    assert p.gar_high - p.gar == pytest.approx(1.645 * 0.2 * full_hours * (1 - w), abs=1e-2)
    # Without history (a rookie) this season alone is used.
    rookie = project([], 20262027, rel, 0.2, current=now, progress=0.4)
    assert rookie is not None and rookie.gar_full == pytest.approx(0.25 * 54_000 / 3600)


def test_injured_player_is_judged_on_the_full_season_not_the_games_missed():
    rel = Reliability(
        weight={("F", "ev_offense"): 1.0},
        mean={("F", c): 0.0 for c in COMPONENTS},
        replacement={"F": 0.0},
    )
    history = [_row(s, 1.0) for s in (20232024, 20242025, 20252026)]
    # Back from injury: 2 h at his usual rate when 40 % of the season is played.
    now = _row(20262027, 1.0, toi=2 * 3600)
    p = project(history, 20262027, rel, sigma_per60=0.2, current=now, progress=0.4)
    assert p.realized_gar == pytest.approx(2.0)
    assert p.gar == pytest.approx(p.gar_full)
    assert p.gar > 10  # not the 2 goals earned so far plus the rest


def test_old_player_this_season_counts_double_and_unshrunk():
    rel = Reliability(
        weight={("F", "ev_offense"): 1.0, ("F", "finishing"): 0.2},
        mean={("F", c): 0.0 for c in COMPONENTS},
        replacement={"F": 0.0},
    )
    history = [_row(s, 1.0) for s in (20232024, 20242025, 20252026)]  # 1 GAR/60
    now = _row(20262027, 0.0, toi=0.3 * 72_000)  # 6 h, nothing from play
    now.components["finishing"] = -3.0  # three goals below expected
    young = project(history, 20262027, rel, 0.2, current=now, progress=0.3)
    old = project(history, 20262027, rel, 0.2, current=now, progress=0.3, old=True)
    assert old.gar < young.gar
    # Old: this season weighs 2 x 0.3 = 0.6; its finishing (-0.5 per 60) is still shrunk
    # by the finishing reliability 0.2.
    hours = old.toi_sec / 3600
    expected = (0.4 * 1.0 + 0.6 * 0.0) + 0.6 * (0.2 * -3.0 / 6.0)
    assert old.gar == pytest.approx(expected * hours, rel=1e-3)
    # Late in the season the weight can reach 1, but the unplayed part stays uncertain.
    late = project(
        history,
        20262027,
        rel,
        0.2,
        current=_row(20262027, 0.0, toi=0.6 * 72_000),
        progress=0.6,
        old=True,
    )
    assert late.gar_high > late.gar


def test_lucky_goals_this_season_count_only_as_much_as_finishing_is_reliable():
    rel = Reliability(
        weight={("F", "ev_offense"): 1.0, ("F", "finishing"): 0.2},
        mean={**{("F", c): 0.0 for c in COMPONENTS}, ("F", "finishing"): 0.1},
        replacement={"F": 0.0},
    )
    history = [_row(s, 1.0) for s in (20232024, 20242025, 20252026)]
    now = _row(20262027, 1.0, toi=0.4 * 72_000)  # 8 h, 8 GAR from play
    now.components["finishing"] = 5.0  # five goals above expected
    p = project(history, 20262027, rel, sigma_per60=0.2, current=now, progress=0.4)
    # 20 % of the five lucky goals, plus the league's 0.1 per 60 for the other 80 %.
    assert p.realized_gar == pytest.approx(8.0 + 0.2 * 5.0 + 0.8 * 0.1 * 8)
    assert p.components["finishing"] < 5.0  # earned share plus the shrunk rest of the season


def test_dead_money_needs_the_value_to_be_likely_below_replacement():
    rel = Reliability(
        weight={("F", "ev_offense"): 1.0},
        mean={("F", c): 0.0 for c in COMPONENTS},
        replacement={"F": 0.0},
    )
    history = [_row(s, -0.01) for s in (20232024, 20242025, 20252026)]  # -0.2 GAR a season
    noisy = project(history, 20262027, rel, sigma_per60=0.2)
    sure = project(history, 20262027, rel, sigma_per60=0.001)
    assert noisy.gar < 0 and sure.gar < 0
    assert 0.5 < prob_below_replacement(noisy) < 0.6  # barely below zero, wide spread
    assert prob_below_replacement(sure) > 0.99
    assert category(5e6, noisy.gar, 0, 2e6, MIN, prob_below_replacement(noisy)) == "Overpay"
    assert category(5e6, sure.gar, 0, 2e6, MIN, prob_below_replacement(sure)) == "Dead money"


def test_a_few_minutes_this_season_barely_move_the_rates():
    rel = Reliability(
        weight={("F", "ev_offense"): 1.0},
        mean={("F", c): 0.0 for c in COMPONENTS},
        replacement={"F": 0.0},
    )
    history = [_row(s, 1.0) for s in (20232024, 20242025, 20252026)]  # 20 h a season
    back_from_injury = _row(20262027, -2.0, toi=0.5 * 3600)  # half an hour, awful
    p = project(history, 20262027, rel, sigma_per60=0.2, current=back_from_injury, progress=0.4)
    # Rate weight = 0.5 h of an expected 20 h, not the league's 40 %; ice time keeps 40 %.
    w = 0.5 / 20
    rate = (1 - w) * 1.0 + w * -2.0
    assert p.gar_full == pytest.approx(rate * (0.6 * 20 + 0.4 * 0.5 / 0.4), abs=1e-2)
    assert p.gar > 5  # with the league's 40 % his rate would be -0.2 per 60 and the season negative


def test_a_bad_penalty_run_this_season_is_shrunk_too():
    rel = Reliability(
        weight={("D", "ev_offense"): 1.0, ("D", "penalties"): 0.3},
        mean={**{("D", c): 0.0 for c in COMPONENTS}, ("D", "penalties"): -0.05},
        replacement={"D": 0.0},
    )
    history = [replace(_row(s, 0.2), position_group="D") for s in (20232024, 20242025, 20252026)]
    now = replace(_row(20262027, 0.2, toi=0.4 * 72_000), position_group="D")  # 8 h
    now.components["penalties"] = -2.4  # -0.3 per 60, six times the usual
    p = project(history, 20262027, rel, sigma_per60=0.2, current=now, progress=0.4)
    assert p.realized_gar == pytest.approx(1.6 + 0.3 * -2.4 + 0.7 * -0.05 * 8)


def test_old_toi_pace_lets_an_old_players_shrinking_role_count_like_his_rates():
    rel = Reliability(
        weight={("F", "ev_offense"): 1.0},
        mean={("F", c): 0.0 for c in COMPONENTS},
        replacement={"F": 0.0},
    )
    history = [_row(s, 1.0) for s in (20232024, 20242025, 20252026)]  # 20 h a season
    # 30 % of the season played on a 14 h pace (4.2 h so far).
    now = _row(20262027, 1.0, toi=0.3 * 14 * 3600)
    base = project(history, 20262027, rel, 0.2, current=now, progress=0.3, old=True)
    pace = project(
        history, 20262027, rel, 0.2, current=now, progress=0.3, old=True, old_toi_pace=True
    )
    # Ice time: the plain share of the season (0.3) vs the old player's weight. His
    # weight is min(0.3, 4.2 h / 20 h) = 0.21, doubled to 0.42.
    assert base.toi_sec == pytest.approx((0.7 * 20 + 0.3 * 14) * 3600)
    assert pace.toi_sec == pytest.approx((0.58 * 20 + 0.42 * 14) * 3600)
    assert pace.gar < base.gar
    # Younger players are untouched.
    young = project(history, 20262027, rel, 0.2, current=now, progress=0.3, old_toi_pace=True)
    young_base = project(history, 20262027, rel, 0.2, current=now, progress=0.3)
    assert young.toi_sec == young_base.toi_sec


def test_season_view_is_this_seasons_play_at_its_pace_and_waits_for_enough_ice_time():
    from nhl_model.valuation import MIN_SEASON_SHARE, season_projection

    rel = Reliability(
        weight={("F", "ev_offense"): 1.0},
        mean={("F", c): 0.0 for c in COMPONENTS},
        replacement={"F": 0.0},
    )
    history = [_row(s, 1.0) for s in (20232024, 20242025, 20252026)]  # 20 GAR a season
    # A collapse: 40 % of the season played, 6 h at a quarter of the usual rate.
    now = _row(20262027, 0.25, toi=6 * 3600)
    p = project(history, 20262027, rel, sigma_per60=0.2, current=now, progress=0.4)
    s = season_projection(p, 0.4, sigma_per60=0.2)
    # No history: 1.5 GAR so far / 0.4 of the season = 3.75 GAR on a 15 h pace.
    assert s.gar == pytest.approx(1.5 / 0.4)
    assert s.toi_sec == pytest.approx(15 * 3600)
    assert s.gar < p.gar  # the projection still leans on his 20-GAR past
    assert s.components["ev_offense"] == pytest.approx(1.5 / 0.4)
    # The unplayed 60 %, with a rate read from 40 % of a season: wider by 1/sqrt(0.4).
    assert s.gar_high - s.gar == pytest.approx(1.645 * 0.2 * 15 * 0.6 / 0.4**0.5, abs=1e-2)
    # Too early: 2 h played, under a quarter of his expected 0.6 x 20 h + 0.4 x 5 h = 14 h.
    few = _row(20262027, 1.0, toi=2 * 3600)
    early = project(history, 20262027, rel, sigma_per60=0.2, current=few, progress=0.4)
    assert few.toi_all_sec < MIN_SEASON_SHARE * early.toi_sec
    assert season_projection(early, 0.4, 0.2) is None
    # Before the season (no current row) there is no season view.
    assert season_projection(project(history, 20262027, rel, 0.2), 0.4, 0.2) is None


def test_contract_so_far_is_the_seasons_played_under_it_per_season():
    from nhl_model.valuation import contract_to_date, to_date_valuation

    m = Market(0.004, 0.0, 10)  # $400K per GAR at a $100M cap
    caps = {20242025: (CAP, MIN), 20252026: (CAP, MIN), 20262027: (CAP, MIN)}
    hit = 5_000_000.0
    # 12 GAR, then a season out injured: left out, value and cap hit alike.
    past = [(20242025, _row(20242025, 0.6)), (20252026, None)]
    rel = Reliability(
        weight={("F", "ev_offense"): 1.0},
        mean={("F", c): 0.0 for c in COMPONENTS},
        replacement={"F": 0.0},
    )
    now = project(
        [_row(20252026, 0.6)],
        20262027,
        rel,
        0.2,
        current=_row(20262027, 0.6, toi=8 * 3600),  # 4.8 GAR in 40 % of the season
        progress=0.4,
    )
    t = contract_to_date(hit, past, caps, m, now, 0.4)
    assert t.seasons == pytest.approx(1.4)
    assert t.gar == pytest.approx(12 + 4.8)
    # Value: 1M + 0.4M x 12, then 0.4 x (1M + 0.4M x 12) for this season so far.
    value = (MIN + 4_800_000) + 0.4 * (MIN + 0.004 * CAP * 12)
    assert t.value == pytest.approx(value)
    assert t.cap_paid == pytest.approx(1.4 * hit)
    v = to_date_valuation(t, hit, MIN)
    assert v.value == round(value / 1.4) and v.surplus == round((value - 1.4 * hit) / 1.4)
    assert v.category == "Fair" and v.value_low == v.value_high == v.value
    # A contract that began this season has no completed season: no view.
    assert contract_to_date(hit, [], caps, m, now, 0.4) is None
    # Only seasons out injured: nothing to judge yet.
    assert contract_to_date(hit, [(20242025, None), (20252026, None)], caps, m) is None
    # Paid well over the minimum for below-replacement play: Dead money.
    poor = [(20242025, _row(20242025, -0.1)), (20252026, _row(20252026, -0.1))]
    assert to_date_valuation(contract_to_date(hit, poor, caps, m), hit, MIN).category == (
        "Dead money"
    )
    # Just under replacement (-0.4 GAR a season) is not a clear deficit: Fair.
    near = [(20242025, _row(20242025, -0.02)), (20252026, _row(20252026, -0.02))]
    assert to_date_valuation(contract_to_date(hit, near, caps, m), hit, MIN).category == "Fair"


def test_whole_contract_is_played_seasons_plus_the_projected_rest_per_season():
    from nhl_model.valuation import FutureYear, ToDate, whole_contract

    m = Market(0.004, 0.0, 10)  # $400K per GAR at a $100M cap
    hit = 5_000_000.0
    past = ToDate(gar=10.0, value=5_000_000.0, cap_paid=hit, seasons=1.0, components={})
    future = [
        FutureYear(20262027, CAP, MIN, 10.0, 2.0),  # 1M + 4M = 5M
        FutureYear(20272028, CAP, MIN, 5.0, 3.0),  # 1M + 2M = 3M
    ]
    w = whole_contract(hit, past, future, m, [("ev_offense", 3.0)])
    assert w.seasons == 3
    assert w.valuation.value == round((5e6 + 5e6 + 3e6) / 3)
    assert w.valuation.surplus == round((13e6 - 3 * hit) / 3)
    assert w.gar_per_season == pytest.approx(25 / 3, abs=1e-3)
    # Seasons of one player move together: their sds add, then per season.
    assert w.gar_sd == pytest.approx(5 / 3, abs=1e-3)
    sd = 0.004 * CAP * 5 / 3
    assert w.valuation.value_high - w.valuation.value == pytest.approx(1.645 * sd, abs=2)
    assert 0 < w.prob_worth < 0.5  # a little under the cap hit per season
    # Nothing left to project: no view. A new contract has no past.
    assert whole_contract(hit, past, [], m, []) is None
    assert whole_contract(hit, None, future, m, []).seasons == 2
    # Projected at replacement level for big money: Dead money.
    idle = [FutureYear(20262027, CAP, MIN, -1.0, 0.5), FutureYear(20272028, CAP, MIN, -1.0, 0.5)]
    assert whole_contract(hit, None, idle, m, []).valuation.category == "Dead money"


def test_season_projection_with_rate_noise():
    from nhl_model.valuation import Z90, Projection, season_projection

    p = Projection(1, 20262027, "D", 72_000.0, {}, 0.0, 2.0, 0, 0, 0, 0)
    p = replace(p, realized_gar=-1.0, realized_toi_sec=36_000.0, realized_components={})
    sp = season_projection(p, 0.5, 1.0, noise_k=2.0)
    # 20 h full season, half played: sd = 2 * sqrt(20 * 0.5 / 0.5) = 2 * sqrt(20).
    assert sp.gar == pytest.approx(-2.0)
    assert sp.gar_high - sp.gar == pytest.approx(Z90 * 2.0 * 20**0.5, abs=1e-3)
    # Without a fitted noise (None or 0) the old interval: sigma * H * (1 - p) / sqrt(p).
    for k in (None, 0.0):
        old = season_projection(p, 0.5, 1.0, noise_k=k)
        assert old.gar_high - old.gar == pytest.approx(Z90 * 20 * 0.5 / 0.5**0.5, abs=1e-3)


def test_fit_market_with_base_recovers_the_intercept():
    from nhl_model.valuation import Market, dollars, fit_market

    # Market pays 2 % of the cap for the role plus 0.2 % per goal; RFAs 1 % less.
    samples = [
        MarketSample(g, rfa, 0.02 + 0.002 * g - (0.01 if rfa else 0.0), "D")
        for g in (0.0, 2.0, 5.0, 10.0, 15.0)
        for rfa in (False, True)
    ]
    m = fit_market(samples, with_base=True)
    assert m.base_pct == pytest.approx(0.02)
    assert m.price_pct == pytest.approx(0.002)
    # Without the intercept the line through the minimum is steeper.
    assert fit_market(samples).price_pct > 0.002
    # The base is paid whatever the GAR.
    v = dollars(10.0, CAP, MIN, Market(0.002, 0.0, 1, 0.0, 0.02))
    assert v == pytest.approx(MIN + 0.02 * CAP + 0.002 * CAP * 10)


def test_breakeven_and_probability_net_out_the_base():
    from nhl_model.breakeven import breakeven_gar
    from nhl_model.valuation import Z50, Market, Projection, prob_worth_cap_hit

    hit = MIN + 0.02 * CAP + 0.002 * CAP * 5
    assert breakeven_gar(hit, CAP, MIN, 0.002, 0.02) == pytest.approx(5.0)
    p = Projection(1, 20262027, "D", 72_000.0, {}, 0.0, 5.0, 0, 0, 5.0 - Z50, 5.0 + Z50)
    assert prob_worth_cap_hit(p, hit, CAP, MIN, Market(0.002, 0.0, 1, 0.0, 0.02)) == (
        pytest.approx(0.5)
    )
