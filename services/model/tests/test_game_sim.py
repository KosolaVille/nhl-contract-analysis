import numpy as np
import pytest
from nhl_model import game_sim as gs
from nhl_model.game_sim import MAX_LEAD, Tempo

BANDS = len(gs.BOUNDS) - 1
FLAT = Tempo(np.ones((2 * MAX_LEAD + 1, BANDS)), (0.0, 1.0))


def one(home, away, tempo=FLAT):
    return gs.play(np.array([home]), np.array([away]), tempo)[0]


def test_even_scoring_gives_poisson_goals():
    g = one(3.0, 3.0)
    assert g.regulation.sum() == pytest.approx(1.0)
    assert g.home_win == pytest.approx(0.5)
    # half-minute steps with one goal at most: close to Poisson, not equal
    assert g.team_over(2.5)[0] == pytest.approx(0.5768, abs=0.005)
    assert g.level == pytest.approx(0.1668, abs=0.005)
    assert g.first_period_over(1.5) == pytest.approx(0.594, abs=0.008)


def test_the_markets_of_one_game_agree():
    g = one(3.4, 2.6)
    assert g.away_margin(2) < 1 - g.home_win < 0.5 < g.home_win
    assert g.margin(1) == pytest.approx(g.home_win + g.level * (1 - g.home_overtime))
    assert g.margin(2) < g.home_win
    # a level game gets one more goal, so a whole line is hit by both kinds of game
    over, push = g.over(6.0)
    assert push > 0.1 and over * (1 - push) == pytest.approx(g.over(6.5)[0])
    with pytest.raises(ValueError):
        g.away_margin(1)


def test_solve_gives_back_the_chance_and_the_goals():
    late = FLAT.factor.copy()
    late[MAX_LEAD - 1, -2:] = 1.6
    late[MAX_LEAD + 1, -2:] = 4.0  # into an empty net
    tempo = Tempo(late, (-0.01, 0.6))
    p, goals = np.array([0.25, 0.5, 0.78]), np.array([5.2, 6.1, 7.4])
    for g, want_p, want_goals in zip(
        gs.play(*gs.solve(p, goals, tempo), tempo), p, goals, strict=True
    ):
        assert g.home_win == pytest.approx(want_p, abs=1e-6)
        assert g.goals == pytest.approx(want_goals, abs=1e-5)


def test_goals_past_the_last_row_are_kept():
    assert one(9.0, 9.0).regulation.sum() == pytest.approx(1.0)


def test_tempo_sees_the_team_that_trails():
    # The home team scores early, the away team always levels in the last minute.
    games = [[(600, True), (3570, False)]] * 400
    f = gs.count_tempo(games)
    band = BANDS - 1
    assert f[MAX_LEAD - 1, band] > 10 > 1 > f[MAX_LEAD + 1, band]
    assert f[MAX_LEAD, 0] > 1
    assert f[0, 0] == 1.0  # never seen: the average


def test_a_goal_at_a_boundary_belongs_to_the_time_before_it():
    f = gs.count_tempo([[(1200, True)]], prior=1.0)
    assert f[MAX_LEAD, 0] > f[MAX_LEAD, 1] == 1.0
