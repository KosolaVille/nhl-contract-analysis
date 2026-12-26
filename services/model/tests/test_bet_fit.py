import gzip
from dataclasses import replace
from datetime import date, timedelta

import numpy as np
import pytest
from nhl_model import bet_fit
from nhl_model.game_model import PlayedGame, Side

HEAD = "game_id,period,game_sec,event,is_home,shooter_id"


def shots(tmp_path, name, rows):
    with gzip.open(tmp_path / name, "wt") as f:
        f.write("\n".join([HEAD, *rows]) + "\n")


def side(team, goals, skaters):
    return Side(
        team, goals, 2.0, float(goals), 2.5, dict.fromkeys(skaters, 900.0), {90: 3600.0}, 90
    )


def test_shots_are_read_by_game_team_and_player(tmp_path):
    shots(tmp_path, "shots.csv.gz", [
        "2025020001,3,3000,GOAL,t,7", "2025020001,1,100,SHOT,f,8", "2025020001,1,200,MISS,t,7",
        "2025020001,1,90,GOAL,f,8", "2025020001,4,3700,GOAL,t,7", "2025020001,5,0,GOAL,t,7",
        "2026020001,1,50,GOAL,t,7",
    ])  # fmt: skip
    shots(tmp_path, "shots2026.csv.gz", ["2026020001,1,60,SHOT,t,"])
    got = bet_fit.read_shots(tmp_path)
    g = got[2025020001]
    assert g.goals == [(90, False), (3000, True)]  # regulation, in order
    assert g.team == [2, 2]
    assert dict(g.player) == {7: [2, 3], 8: [2, 2]}
    assert (got[2026020001].goals, got[2026020001].team) == ([], [1, 0])  # the newer file


def test_a_forecast_never_sees_its_own_game():
    games = [
        PlayedGame(2025020001 + i, 20252026, date(2025, 10, 1 + i), side("TOR", 3, [1]),
                   side("BOS", 2, [2]), False)
        for i in range(12)
    ]  # fmt: skip
    seen = {}
    for g in games:
        s = seen[g.game_id] = bet_fit.Shots(team=[30, 25])
        s.player[1] = [2, 4]
    table, state = bet_fit.shot_table(games, seen)
    seen[games[-1].game_id].player[1] = [9, 12]
    changed, after = bet_fit.shot_table(games, seen)
    assert (table.x == changed.x).all() and (table.average == changed.average).all()
    assert (table.shots != changed.shots).sum() == 1
    assert (after.players[1] != state.players[1]).any()


def test_games_that_disagree_with_the_result_are_left_out():
    skaters = list(range(1, 19))
    games = [
        PlayedGame(2025020001 + i, 20252026, date(2025, 10, 1 + i), side("TOR", 3, skaters),
                   side("BOS", 2, skaters), late)
        for i, late in enumerate((False, False, True))
    ]  # fmt: skip
    right = [(100, True), (200, True), (300, False), (400, False)]
    seen = {
        2025020001: bet_fit.Shots(goals=[*right, (500, True)]),
        2025020002: bet_fit.Shots(goals=right),  # a goal is missing
        2025020003: bet_fit.Shots(goals=right),  # decided in overtime
    }
    rows = bet_fit.game_rows(games, {}, seen)
    assert [r.game.game_id for r in rows] == [2025020001, 2025020003]
    assert rows[1].regulation == (2, 2)


def season(first, n, seed):
    """Two teams, the home side a little better."""
    rng = np.random.default_rng(seed)
    y = first // 10_000
    skaters = list(range(1, 19))
    games, seen = [], {}
    for i in range(n):
        gid = y * 1_000_000 + 20_001 + i
        goals = sorted(
            (int(t), bool(h))
            for t, h in zip(rng.integers(1, 3600, 5), rng.random(5) < 0.55, strict=True)
        )
        h, a = sum(x for _, x in goals), 5 - sum(x for _, x in goals)
        late = i % 5 == 0
        if late:  # level after 60 minutes, decided in overtime
            goals = [(100, True), (200, False), (300, True), (400, False)]
            h, a = (3, 2) if i % 3 else (2, 3)
        games.append(PlayedGame(gid, first, date(y, 10, 1) + timedelta(days=i),
                                side("TOR", h, skaters), side("BOS", a, skaters), late))  # fmt: skip
        seen[gid] = bet_fit.Shots(goals=goals)
    return games, seen


@pytest.fixture(scope="module")
def rows():
    a, seen_a = season(20242025, 60, 1)
    b, seen_b = season(20252026, 20, 2)
    return a + b, seen_a | seen_b


def test_a_game_s_goals_do_not_enter_its_own_inputs(rows):
    games, seen = rows
    before = bet_fit.game_rows(games, {}, seen)
    last = games[-1]
    goals = [(100 * i, True) for i in range(1, 10)]
    changed = replace(last, home=replace(last.home, goals=9, shot_goals=9.0, xg=9.0),
                      away=replace(last.away, goals=0, shot_goals=0.0))  # fmt: skip
    after = bet_fit.game_rows(
        [*games[:-1], changed], {}, seen | {last.game_id: bet_fit.Shots(goals=goals)}
    )
    assert after[-1].game.home.goals == 9
    assert (after[-1].total, after[-1].x, after[-1].morning) == (
        before[-1].total, before[-1].x, before[-1].morning
    )  # fmt: skip


def test_the_model_is_scored_on_the_morning_s_inputs_and_fitted_on_the_past(rows, monkeypatch):
    got = bet_fit.game_rows(rows[0], {}, rows[1])
    train = [r for r in got if r.game.season_id == 20242025]
    test = [r for r in got if r.game.season_id == 20252026]
    base = bet_fit.check_games(train, test)
    # What is known only after the lineups are out changes nothing.
    other = [replace(r, x=dict.fromkeys(r.x, 5.0)) for r in test]
    assert all((bet_fit.check_games(train, other)[k][0] == v[0]).all() for k, v in base.items())
    # The chances behind the losses do not depend on the results they are scored on.
    chances = []
    real = bet_fit.game_sim.play
    monkeypatch.setattr(
        bet_fit.game_sim,
        "play",
        lambda *a: chances.append([g.home_win for g in real(*a)]) or real(*a),
    )
    flipped = [replace(r, goals=[(t, not h) for t, h in r.goals],
                       game=replace(r.game, home=r.game.away, away=r.game.home)) for r in test]  # fmt: skip
    bet_fit.check_games(train, test)
    bet_fit.check_games(train, flipped)
    assert chances[0] == chances[2] and chances[1] == chances[3]
    assert len(base) == 6 and all(len(a) == len(b) == len(test) for a, b in base.values())


def test_a_season_is_not_fitted_on_itself():
    n, k = 4000, len(bet_fit.player_shots.FEATURES)
    rng = np.random.default_rng(3)
    table = bet_fit.ShotTable(np.repeat([20242025, 20252026], n // 2), rng.normal(size=(n, k)),
                              rng.poisson(2.5, n).astype(float), np.full(n, 2.5), np.full(n, 18.0))  # fmt: skip
    p = [c for c, _ in bet_fit.check_shots(table, 20252026)[2]]
    later = replace(table, shots=np.where(table.season == 20252026, 0.0, table.shots))
    assert [c for c, _ in bet_fit.check_shots(later, 20252026)[2]] == p
