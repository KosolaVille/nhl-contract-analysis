"""RAPM: stint building on a hand-made game, and recovery of known effects on simulated
games."""

import random

import numpy as np
import pytest
from nhl_model import rapm
from nhl_model.rapm import EventIn, GameIn, ShiftIn, ShotIn

HOME, AWAY = 10, 6
GOALIES = {1, 2}


def _line(team, players, period, start, end):
    return [ShiftIn(p, team, period, start, end) for p in players]


def _game(shifts, events=(), shots=(), game_id=2024020001):
    return GameIn(game_id, HOME, AWAY, list(shifts), list(events), list(shots))


H1, H2 = (101, 102, 103, 104, 105), (111, 112, 113, 114, 115)
A1 = (201, 202, 203, 204, 205)


def test_stints_split_on_changes_and_faceoffs_and_skip_goalies():
    shifts = (
        _line(HOME, H1, 1, 0, 40)
        + _line(HOME, H2, 1, 40, 100)
        + _line(AWAY, A1, 1, 0, 100)
        + [ShiftIn(1, HOME, 1, 0, 100), ShiftIn(2, AWAY, 1, 0, 100)]
    )
    events = [
        EventIn(0, "faceoff", AWAY, "N"),
        EventIn(70, "faceoff", AWAY, "O"),  # away won it in its offensive zone
    ]
    stints, diag = rapm.build_stints(_game(shifts, events), GOALIES)
    assert [(s.start, s.end) for s in stints] == [(0, 40), (40, 70), (70, 100)]
    assert stints[0].home == H1 and stints[1].home == H2 and stints[0].away == A1
    assert [s.home_zone for s in stints] == ["N", None, "D"]
    assert diag.stints_5v5 == 3 and diag.seconds_5v5 == 100


def test_non_5v5_time_is_left_out():
    shifts = _line(HOME, H1[:4], 1, 0, 50) + _line(AWAY, A1, 1, 0, 50)
    stints, _ = rapm.build_stints(_game(shifts), GOALIES)
    assert stints == []


def test_shots_go_to_the_stint_before_a_change_and_score_state_follows_goals():
    shifts = _line(HOME, H1, 1, 0, 40) + _line(HOME, H2, 1, 40, 100) + _line(AWAY, A1, 1, 0, 100)
    events = [EventIn(30, "goal", AWAY, "O")]
    shots = [
        ShotIn(30, False, 0.3, 5, 5, False, is_goal=True),
        ShotIn(40, True, 0.1, 5, 5, False),  # at the change: the first line's
        ShotIn(41, True, 0.2, 5, 5, False),
        ShotIn(50, True, 0.5, 5, 5, True),  # empty net: left out
        ShotIn(60, True, 0.5, 5, 4, False),  # not 5v5 to MoneyPuck: left out
    ]
    stints, diag = rapm.build_stints(_game(shifts, events, shots), GOALIES)
    first, second = stints
    assert (first.home_xg, first.away_xg) == pytest.approx((0.1, 0.3))
    assert second.home_xg == pytest.approx(0.2)
    assert first.home_diff == 0 and second.home_diff == -1
    assert (diag.shots_5v5, diag.goals, diag.goals_matched) == (3, 1, 1)


def _simulated_games(n_games, seed=7):
    """Two teams of 9 skaters (three rotating trios + three pairs), known effects."""
    rng = random.Random(seed)
    players = {HOME: list(range(300, 318)), AWAY: list(range(400, 418))}
    off = {p: rng.gauss(0, 0.5) for t in players.values() for p in t}
    dfn = {p: rng.gauss(0, 0.5) for t in players.values() for p in t}
    games = []
    for g in range(n_games):
        shifts, shots = [], []
        for period in (1, 2, 3):
            t = (period - 1) * 1200
            while t < period * 1200:
                dur = min(rng.randint(30, 50), period * 1200 - t)
                on = {
                    team: rng.sample(ps[:12], 3) + rng.sample(ps[12:], 2)
                    for team, ps in players.items()
                }
                for team, ps in on.items():
                    shifts += _line(team, ps, period, t, t + dur)
                for team, other in ((HOME, AWAY), (AWAY, HOME)):
                    rate = 2.4 + sum(off[p] for p in on[team]) + sum(dfn[p] for p in on[other])
                    xg = max(rate, 0.05) * dur / 3600
                    # spread the stint's expected xG over a few shots inside it
                    for k in range(3):
                        sec = t + 1 + (dur - 1) * (k + 1) // 4
                        shots.append(ShotIn(sec, team == HOME, xg / 3, 5, 5, False))
                t += dur
        games.append(GameIn(2024020000 + g, HOME, AWAY, shifts, [], shots))
    return games, off, dfn


def test_rapm_recovers_known_effects():
    games, off, dfn = _simulated_games(120)
    stints = []
    for g in games:
        s, _ = rapm.build_stints(g, set())
        stints += s
    d = rapm.design(stints)
    fit = rapm.fit(d, lam=50.0)
    ps = d.players
    assert np.corrcoef([off[p] for p in ps], [fit.xgf60[p] for p in ps])[0, 1] > 0.9
    assert np.corrcoef([dfn[p] for p in ps], [fit.xga60[p] for p in ps])[0, 1] > 0.9
    assert fit.toi_sec[300] > 0


def test_lambda_is_chosen_by_cross_validation():
    games, _, _ = _simulated_games(40)
    stints = [s for g in games for s in rapm.build_stints(g, set())[0]]
    d = rapm.design(stints)
    lam, errors = rapm.choose_lambda(d, grid=(10.0, 1e3, 1e7))
    assert set(errors) == {10.0, 1e3, 1e7}
    assert lam != 1e7  # a huge penalty throws the signal away


def test_overlapping_shifts_of_one_player_keep_him_on():
    shifts = (
        _line(HOME, H1, 1, 0, 100)
        + [ShiftIn(H1[0], HOME, 1, 90, 150)]  # overlaps his first shift
        + _line(HOME, H1[1:], 1, 100, 150)
        + _line(AWAY, A1, 1, 0, 150)
    )
    stints, diag = rapm.build_stints(_game(shifts), GOALIES)
    assert diag.seconds_5v5 == 150
    assert all(H1[0] in s.home for s in stints)


def test_zone_start_is_flipped_for_the_away_attack():
    stint = rapm.Stint(2024020001, 0, 30, H1, A1, "D", 1)
    d = rapm.design([stint])
    names = ["intercept", *rapm.COVARIATES]
    home_row, away_row = d.X.toarray()[:, : d.n_cov]
    on = lambda row: {n for n, v in zip(names, row, strict=True) if v}  # noqa: E731
    assert on(home_row) == {"intercept", "home", "zone_d", "lead_1"}
    assert on(away_row) == {"intercept", "zone_o", "trail_1"}
