import gzip
from datetime import date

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
