from datetime import date, timedelta
from math import exp

import pytest
from nhl_model import game_model as gm
from nhl_model.game_forecast import Coming, RosterPlayer, forecast, load_model, pick_lineup

DAY = date(2026, 12, 1)


def side(team, goals, skaters, starter, xg=2.0, **kw):
    base = {"goalies": {starter: 3600.0}, "shot_goals": float(goals), "xg_all": 3.0}
    return gm.Side(team, goals, xg, skaters=skaters, starter=starter, **(base | kw))


def game(n, home, away, past_regulation=False):
    return gm.PlayedGame(n, 20262027, DAY + timedelta(days=n), home, away, past_regulation)


A = {p: 1000.0 for p in range(1, 19)}
B = {p: 1000.0 for p in range(101, 119)}


def test_quality_uses_only_earlier_seasons_and_shrinks():
    gar = {20252026: {1: (10.0, 40_000.0)}, 20262027: {1: (99.0, 40_000.0)}}
    q = gm.player_quality(gar, 20262027)
    # 10 goals in 40,000 s, as much prior again: half of 0.9 per hour
    assert q[1] == pytest.approx(0.45)
    assert gm.player_quality(gar, 20252026) == {}


def test_team_ice_time_is_always_the_same():
    s = gm.State(toi={1: 1200.0, 2: 600.0})
    assert sum(s.minutes([1, 2]).values()) == pytest.approx(gm.TEAM_SECONDS)
    assert s.minutes([1, 2])[1] == pytest.approx(gm.TEAM_SECONDS * 2 / 3)
    assert s.minutes([]) == {}


def test_a_better_lineup_and_goalie_raise_the_home_side():
    s = gm.State()
    s.start_season(20262027)
    s.goalies = {50: (DAY, 100.0, 80.0), 51: (DAY, 100.0, 120.0)}
    who = ("AAA", "BBB", (A, B), (50, 51))
    x = s.features(DAY, *who, {1: 1.0})
    assert x["lineup"] > 0 and x["goalie"] > 0
    y = s.features(DAY, "BBB", "AAA", (B, A), (51, 50), {1: 1.0})
    for k in ("xg", "goals", "win_pct", "lineup", "lineup_change", "goalie"):
        assert y[k] == pytest.approx(-x[k])


def test_features_do_not_see_their_own_game():
    games = [game(1, side("AAA", 5, A, 50, xg=4.0), side("BBB", 0, B, 51, xg=1.0))]
    state, rows = gm.replay(games, {20252026: {1: (5.0, 50_000.0)}})
    x = rows[0][1]
    assert x["xg"] == x["goals"] == x["win_pct"] == 0.0
    after = state.features(DAY, "AAA", "BBB", (A, B), (50, 51), {})
    assert after["xg"] > 0 and after["goals"] > 0 and after["win_pct"] > 0


def test_a_game_past_regulation_counts_as_a_tie():
    s = gm.State()
    s.start_season(20262027)
    s.update(game(1, side("AAA", 3, A, 50), side("BBB", 2, B, 51), True), {})
    assert s.team("AAA").points == s.team("BBB").points == 0.5


def test_missing_shots_leave_ratings_alone():
    s = gm.State()
    none = {"shot_goals": None, "xg_all": None}
    s.update(game(1, side("AAA", 3, A, 50, None, **none), side("BBB", 2, B, 51, None, **none)), {})
    assert s.team("AAA").off == {"xg": 0.0, "goals": 0.0}
    assert s.goalies == {}
    assert s.team("AAA").points == 1.0


def test_the_other_goalie_is_likely_on_the_second_night():
    s = gm.State()
    t = s.team("AAA")
    t.starters.extend([50, 50, 51, 50])
    t.last_day = DAY
    assert s.likely_starter("AAA", DAY + timedelta(days=2)) == 50
    assert s.likely_starter("AAA", DAY + timedelta(days=1)) == 51
    assert s.likely_starter("AAA", DAY + timedelta(days=2), [51]) == 51
    assert s.likely_starter("AAA", DAY, [99]) is None


def test_shot_totals_adjust_for_the_score_at_five_on_five_only():
    shots = [
        gm.Shot(True, 0.1, True, True, 1),
        gm.Shot(True, 0.2, False, False, 1),
        gm.Shot(False, 0.1, False, True, 1),
    ]
    home, away = gm.shot_totals(shots, {1: 0.4})
    assert home == pytest.approx((0.1 * 0.5 / 0.4, 1, 0.3))
    assert away == pytest.approx((0.1 * 0.5 / 0.6, 0, 0.1))


def test_fit_finds_the_direction_and_the_base_rate():
    rows = [{"x": v} for v in (-1.0, 1.0) for _ in range(5000)]
    won = [1] * 2000 + [0] * 3000 + [1] * 3500 + [0] * 1500
    f = gm.fit(rows, won, ["x"])
    assert f.coef["x"] > 0
    assert f.probability({"x": -1.0}) == pytest.approx(0.4, abs=0.02)
    assert f.probability({"x": 1.0}) == pytest.approx(0.7, abs=0.02)


def test_model_file_loads_and_survives_a_round_trip():
    m = load_model()
    assert set(m.fit.coef) == set(gm.FEATURES)
    assert len(m.state.teams) == 33  # Arizona, before Utah, is in the history too
    assert m.state.season_id == 20252026  # the season at hand is replayed on top
    again = gm.GameModel.loads(m.dumps())
    assert again.fit == m.fit and again.state.dump() == m.state.dump()


def test_pick_lineup_replaces_players_who_left():
    roster = [RosterPlayer(p, "F") for p in range(2, 15)] + [
        RosterPlayer(p, "D") for p in range(20, 27)
    ]
    last = [*range(1, 13), *range(20, 26)]  # 1 was traded
    got = pick_lineup(last, roster, {14: 900.0, 13: 500.0, 26: 2000.0})
    assert 1 not in got and 14 in got and 13 not in got and 26 not in got
    assert len(got) == 18


def test_pick_lineup_never_dresses_nineteen():
    roster = [RosterPlayer(p, "F") for p in range(1, 15)] + [
        RosterPlayer(p, "D") for p in range(20, 27)
    ]
    last = [*range(1, 14), *range(20, 25)]
    assert sorted(pick_lineup(last, roster, {})) == sorted(last)


def test_pick_lineup_keeps_eleven_and_seven():
    roster = [RosterPlayer(p, "F") for p in range(1, 14)] + [
        RosterPlayer(p, "D") for p in range(20, 28)
    ]
    last = [*range(1, 12), *range(20, 27)]
    assert sorted(pick_lineup(last, roster, {})) == sorted(last)


def test_saved_detail_adds_up_to_the_probability():
    """The page redoes this sum in the browser (gameForecast.ts), so it must be complete."""
    m = load_model()
    s = m.state
    s.start_season(20262027)
    quality = {1: 0.5, 2: -0.2, 101: 0.3}
    s.goalies |= {50: (DAY, 100.0, 90.0), 51: (DAY, 80.0, 85.0)}
    s.update(game(1, side("TOR", 4, A, 50), side("BOS", 2, B, 51)), quality)

    def men(first, goalie):
        return (
            [RosterPlayer(p, "F") for p in range(first, first + 12)]
            + [RosterPlayer(p, "D") for p in range(first + 12, first + 19)]
            + [RosterPlayer(goalie, "G")]
        )

    coming = Coming(9, 20262027, DAY + timedelta(days=3), "TOR", "BOS", (False, True))
    p, d = forecast(m, s, coming, quality, {"TOR": men(1, 50), "BOS": men(101, 51)})
    logit = d["ice"] + d["form"] + d["rest"]
    for sign, who in ((1, "home"), (-1, "away")):
        t = d[who]
        playing = [x for x in t["skaters"] if x["plays"]]
        assert len(playing) == 18 and len(t["skaters"]) == 19
        total = sum(x["seconds"] for x in playing)
        value = sum(x["seconds"] / total * 5 * x["gar60"] for x in playing)
        rate = next(g["rate"] for g in t["goalies"] if g["player_id"] == t["starter"])
        c = d["coef"]
        logit += sign * (
            c["lineup"] * value + c["lineup_change"] * (value - t["base"]) + c["goalie"] * rate
        )
    assert 1 / (1 + exp(-logit)) == pytest.approx(p, abs=5e-4)


def test_no_forecast_without_a_lineup():
    m = load_model()
    coming = Coming(9, 20262027, DAY, "TOR", "BOS", (False, False))
    assert forecast(m, m.state, coming, {}, {}) is None
