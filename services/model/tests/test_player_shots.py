import json

import numpy as np
import pytest
from nhl_model import player_shots as ps
from nhl_model.loglinear import LogLinear, fit_poisson
from nhl_model.player_shots import Night, ShotState


def played(n, shots=3, minutes=18.0):
    s = ShotState()
    s.start_season(20252026)
    for _ in range(n):
        s.update("TOR", "BOS", {1: Night(minutes, shots, 2 * shots)}, 36)
    return s


def by_name(x):
    return dict(zip(ps.FEATURES, x, strict=True))


def test_a_player_seen_too_little_has_no_forecast():
    assert ShotState().features(1, True, "BOS") is None
    assert played(3).features(1, True, "BOS") is None
    assert played(8).features(1, True, "BOS") is not None


def test_recent_games_move_the_short_average_more():
    s = played(60, shots=2)
    before = by_name(s.features(1, True, "BOS"))
    for _ in range(3):
        s.update("TOR", "BOS", {1: Night(18.0, 7, 9)}, 36)
    after = by_name(s.features(1, False, "BOS"))
    assert after["shots5"] - before["shots5"] > after["shots80"] - before["shots80"] > 0
    assert (before["home"], after["home"]) == (1.0, 0.0)
    assert after["opponent"] > by_name(s.features(1, True, "MTL"))["opponent"]  # Boston allows 36


def test_the_summer_pulls_teams_toward_the_league():
    s = played(40)
    was = s.allowed["BOS"]
    s.start_season(20252026)
    assert s.allowed["BOS"] == was
    s.start_season(20262027)
    assert s.league < s.allowed["BOS"] < was


def test_saved_state_gives_the_same_forecast():
    s = played(30)
    s.update("TOR", "BOS", {2: Night(10.0, 1, 1)}, 30)
    back = ShotState.load(json.loads(json.dumps(s.dump(keep=[1]))))
    assert list(back.players) == [1]
    assert back.features(1, True, "BOS") == pytest.approx(s.features(1, True, "BOS"), abs=1e-2)


def test_chance_of_more_than_a_line():
    p = [float(ps.over(2.8, line)) for line in (1.5, 2.5, 3.5)]
    assert p == sorted(p, reverse=True)
    assert ps.over(2.8, 0.5) == pytest.approx(1 - (20 / 22.8) ** 20)
    assert ps.over(np.array([1.0, 4.0]), 2.5)[1] > 0.5
    with pytest.raises(ValueError):
        ps.over(2.8, 3.0)


def test_the_regression_finds_what_made_the_counts():
    rng = np.random.default_rng(1)
    X = rng.normal(size=(20_000, 2))
    y = rng.poisson(np.exp(0.7 + 0.3 * X[:, 0]))
    m = fit_poisson(X, y, ("a", "b"))
    assert m.intercept == pytest.approx(0.7, abs=0.02)
    assert m.coef == pytest.approx({"a": 0.3, "b": 0.0}, abs=0.02)
    assert LogLinear.load(m.dump()).mean({"a": 1.0, "b": 0.0}) == pytest.approx(
        np.exp(1.0), rel=0.05
    )
