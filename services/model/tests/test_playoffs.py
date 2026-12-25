import json
from dataclasses import replace
from datetime import date
from pathlib import Path

import numpy as np
import pytest
from nhl_model import game_model as gm
from nhl_model.playoff_test import Later, held_key, offset_fit, spread
from nhl_model.playoffs import (
    Chances,
    Fixture,
    Record,
    goalie_rate,
    qualified,
    record_after,
    simulate,
)

SEASON = Path(__file__).resolve().parents[2] / "frontend" / "src" / "testdata" / "season.json"
HOW = Chances(past_regulation=0.23, overtime_slope=0.5, shootout=0.35)


def test_the_ways_a_game_ends_add_up():
    for p in (0.2, 0.5, 0.8):
        b = [float(x) for x in HOW.bounds(np.array(p))]
        assert b == sorted(b)
        assert b[2] == pytest.approx(p)  # home wins, one way or another
        assert b[4] - b[0] == pytest.approx(0.23)


def test_points_and_tie_breakers_of_a_finished_game():
    def side(team, goals):
        return gm.Side(team, goals, None, None, None, {}, {}, None)

    records: dict[str, Record] = {}
    day = date(2026, 12, 1)
    ot = gm.PlayedGame(1, 20262027, day, side("AAA", 3), side("BBB", 2), True)
    record_after(records, replace(ot, shootout=True))
    assert records == {"AAA": Record(2, 0, 0), "BBB": Record(1, 0, 0)}
    record_after(records, ot)
    assert records["AAA"] == Record(4, 0, 1)
    record_after(records, gm.PlayedGame(2, 20262027, day, side("AAA", 0), side("BBB", 2), False))
    assert records == {"AAA": Record(4, 0, 1), "BBB": Record(4, 1, 1)}


def test_two_goalies_share_the_games():
    rates = {1: 0.05, 2: -0.03, 3: 0.2}
    assert goalie_rate(rates, {1: 5, 2: 3, 3: 2}) == pytest.approx((5 * 0.05 - 3 * 0.03) / 8)
    assert goalie_rate({}, {}) < 0


def test_every_game_gives_two_or_three_points():
    teams, points, _ = simulate(
        {"AAA": Record(10, 4, 5), "BBB": Record(8, 4, 4)}, [Fixture("AAA", "BBB", 0.1)] * 5,
        {"AAA": 0.0, "BBB": 0.0}, 0.2, HOW, 2000,
    )  # fmt: skip
    total = points.sum(axis=1) - 18
    assert teams == ["AAA", "BBB"]
    assert total.min() >= 10 and total.max() <= 15
    assert total.mean() == pytest.approx(5 * 2.23, abs=0.1)


def test_three_from_each_division_and_two_wild_cards():
    teams = [f"{c}{d}{i}" for c in "EW" for d in "AB" for i in range(6)]
    groups = {t: (t[0], t[:2]) for t in teams}
    # Division EA has the five best teams of its conference.
    points = {t: 100 - i for i, t in enumerate(teams)}
    key = np.array([[float(points[t]) for t in teams]])
    made = {t for t, m in zip(teams, qualified(teams, key, groups)[0], strict=True) if m}
    assert {t for t in made if t[0] == "E"} == {
        "EA0", "EA1", "EA2", "EA3", "EA4", "EB0", "EB1", "EB2",
    }  # fmt: skip
    assert len(made) == 16


def test_the_season_the_browser_is_tested_on():
    """The same numbers as in services/frontend/src/playoffOdds.test.ts."""
    d = json.loads(SEASON.read_text("utf-8"))
    names = [t["team"] for t in d["teams"]]
    order, _, key = simulate(
        {t["team"]: Record(t["points"], t["reg_wins"], t["row"]) for t in d["teams"]},
        [Fixture(names[h], names[a], edge) for h, a, edge in d["games"]],
        {t["team"]: t["strength"] for t in d["teams"]}, d["spread"], Chances(**d["chances"]),
        20_000, seed=7,
    )  # fmt: skip
    assert order == names
    groups = {t["team"]: (t["conference"], t["division"]) for t in d["teams"]}
    chance = qualified(order, key, groups).mean(axis=0)
    assert np.abs(chance - np.array(d["expected"])).max() < 0.02


def test_a_day_of_the_season_is_ordered_by_pace_then_regulation_wins():
    assert held_key(Record(40, 10, 15), 30) > held_key(Record(41, 20, 20), 32)
    assert held_key(Record(40, 12, 14), 30) > held_key(Record(40, 11, 20), 30)


def test_offset_fit_finds_the_slope():
    rng = np.random.default_rng(1)
    x = rng.standard_normal(20_000)
    y = (rng.random(20_000) < 1 / (1 + np.exp(-(0.2 + 0.5 * x)))).astype(float)
    b, se, _ = offset_fit(np.full(20_000, 0.2), x[:, None], y)
    assert b[0] == pytest.approx(0.5, abs=4 * se[0]) and se[0] < 0.03


def test_spread_finds_how_far_teams_are_from_their_strength():
    rng = np.random.default_rng(2)
    games = []
    for season in range(300):
        off = rng.normal(0, 0.3, 8)
        for _ in range(160):
            h, a = rng.choice(8, 2, replace=False)
            won = int(rng.random() < 1 / (1 + np.exp(-(off[h] - off[a]))))
            games.append(Later(season, "03-01", 1, 0.0, 0.0, 0.0, 0.0, 0.0, won, str(h), str(a)))
    assert spread(games) == pytest.approx(0.3, abs=0.05)
