"""Goalie study on simulated goalies whose true talent and swing are known."""

import math
import random

import pytest
from nhl_model import goalie_study as gs
from nhl_model.goalies import GoalieSeason


def _poisson(rng: random.Random, lam: float) -> int:
    return max(0, round(rng.gauss(lam, math.sqrt(lam))))


def _league(talent_sd: float, swing_sd: float, goalies: int = 400, years: int = 8, xg=150.0):
    """talent_sd: lasting talent; swing_sd: fresh noise in true level every season."""
    rng = random.Random(7)
    talent = [rng.gauss(0, talent_sd) for _ in range(goalies)]
    out = {}
    for y in range(2015, 2015 + years):
        rows = []
        for g in range(goalies):
            rate = talent[g] + rng.gauss(0, swing_sd)
            allowed = _poisson(rng, xg * (1 - rate))
            rows.append(
                GoalieSeason(
                    g,
                    y * 10000 + y + 1,
                    "TOR",
                    180000,
                    50,
                    {"low_danger": xg, "medium_danger": 0.0, "high_danger": 0.0},
                    {"low_danger": allowed, "medium_danger": 0.0, "high_danger": 0.0},
                )
            )
        out[y * 10000 + y + 1] = rows
    return out


def _age(pid, sid):
    return 25.0 + sid // 10000 - 2015


def test_rate_is_relative_to_the_league_of_that_season():
    rows = gs.lines(_league(0.05, 0.0, goalies=50), _age)
    for sid in {r.season_id for r in rows}:
        assert gs.mean_rate([r for r in rows if r.season_id == sid]) == pytest.approx(0, abs=1e-9)


def test_swing_removes_chance_and_finds_real_movement():
    steady = gs.pairs(gs.lines(_league(0.05, 0.0), _age))
    moving = gs.pairs(gs.lines(_league(0.05, 0.06), _age))
    # Chance alone makes a steady goalie look like he moves a lot.
    assert gs.raw_swing(steady) == pytest.approx(math.sqrt(2 / 150), rel=0.08)
    assert abs(gs.swing(steady)) < 0.04
    assert gs.swing(moving) == pytest.approx(0.06 * math.sqrt(2), rel=0.12)


def test_covariance_and_talent_variance_recover_talent():
    rows = gs.lines(_league(0.05, 0.0), _age)
    assert gs.covariance(gs.pairs(rows)) == pytest.approx(0.05**2, rel=0.2)
    assert gs.talent_var(rows) == pytest.approx(0.05**2, rel=0.25)


def test_no_talent_gives_no_correlation():
    ps = gs.pairs(gs.lines(_league(0.0, 0.0), _age))
    assert abs(gs.correlation(ps)) < 0.06


def test_reliability_and_xg_needed_agree():
    tau2 = 0.05**2
    assert gs.reliability(gs.xg_needed(0.7, tau2), tau2) == pytest.approx(0.7)
    assert gs.reliability(100, 0.0) == 0.0
    assert gs.xg_needed(0.5, -1.0) is None


def test_pairs_respect_the_lag_and_bands_skip_unknown_ages():
    rows = gs.lines(_league(0.05, 0.0, goalies=5), _age)
    assert {
        p.second.season_id // 10000 - p.first.season_id // 10000 for p in gs.pairs(rows, 3)
    } == {3}
    assert sum(map(len, gs.by_band(rows, lambda r: None).values())) == 0


def test_bootstrap_interval_holds_the_value():
    rows = gs.lines(_league(0.05, 0.0, goalies=40), _age)
    e = gs.bootstrap(gs.pairs(rows), lambda p: p.first.player_id, gs.mean_change)
    assert e.low <= e.value <= e.high
    assert e.goalies == 40
