from datetime import date

import pytest
from nhl_model.aging import (
    age_change,
    aging_curve,
    candidates,
    curve_before,
    trend,
    with_aging,
)
from nhl_model.backtest import compare, naive_projector
from nhl_model.gar import COMPONENTS, GarRow

SEASONS = [y * 10000 + y + 1 for y in range(2012, 2026)]


def row(pid, sid, rate, pos="F", toi=72_000.0):
    hours = toi / 3600
    comps = {c: 0.0 for c in COMPONENTS} | {"ev_offense": rate * hours}
    return GarRow(pid, sid, "AAA", pos, toi, comps, rate * hours, 0.0, rate * hours)


def league_growing():
    """30 players born 1990..2004; everyone improves 0.1 GAR/60 per year until 27, then -0.1."""
    births = {pid: date(1989 + pid % 15, 1, 1) for pid in range(1, 31)}
    gar = {}
    for sid in SEASONS:
        rows = []
        for pid, born in births.items():
            age = sid // 10000 - born.year
            if age < 19:
                continue
            rate = 1.0 + 0.1 * (min(age, 27) - 19) - 0.1 * max(age - 27, 0)
            rows.append(row(pid, sid, rate))
        gar[sid] = rows
    return gar, births


def test_aging_curve_finds_growth_then_decline():
    gar, births = league_growing()
    curve = aging_curve(gar, births)["F"]
    assert curve[22] == pytest.approx(0.1, abs=0.02)
    assert curve[30] == pytest.approx(-0.1, abs=0.02)


def test_age_change_sums_yearly_steps():
    curve = {"F": {20: 0.1, 21: 0.2, 22: -0.05}}
    assert age_change(curve, "F", 20.4, 23.1) == pytest.approx(0.25)
    assert age_change(curve, "D", 20, 23) == 0.0


def test_trend_is_slope_per_season():
    h = [row(1, s, r) for s, r in ((20222023, 1.0), (20232024, 1.2), (20242025, 1.4))]
    assert trend(h) == pytest.approx(0.2)
    assert trend(h[:1]) == 0.0


def test_aging_beats_naive_for_a_league_that_ages():
    gar, births = league_growing()
    result = compare(naive_projector, candidates(naive_projector, gar, births)["aging_curve"], gar)
    assert result.passed


def test_with_aging_uses_curve_of_the_target():
    births = {1: date(2000, 1, 1)}
    project = with_aging(lambda h, t: 1.0, lambda t: {"F": {23: 0.5, 24: 0.5}}, births)
    h = [row(1, 20232024, 1.0)]  # age 23 on 15 Sep 2023
    assert project(h, 20252026) == pytest.approx(2.0)


def test_curve_before_ignores_target_and_later():
    gar, births = league_growing()
    curve_for = curve_before(gar, births)
    assert curve_for(20182019) == aging_curve(
        {s: r for s, r in gar.items() if s < 20182019}, births
    )
