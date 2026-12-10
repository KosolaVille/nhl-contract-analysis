"""Mappings of the game-level feeds. Fixtures use the real field names with made-up values."""

import io
import json
import zipfile
from pathlib import Path

import pytest
from nhl_ingest import gamefeeds as gf

FIXTURES = Path(__file__).parent / "fixtures"


def load(name):
    return json.loads((FIXTURES / name).read_text("utf-8"))


def text(name):
    return (FIXTURES / name).read_text("utf-8")


def test_game_seconds_count_from_the_start_of_the_game():
    assert gf.game_sec(1, "00:00") == 0
    assert gf.game_sec(2, "02:20") == 1340
    assert gf.game_sec(4, "01:10") == 3670
    assert gf.game_sec(1, None) is None
    assert gf.game_sec(1, "bad") is None


def test_game_id_decodes_season_and_type():
    assert gf.season_of_game(2024020001) == 20242025
    assert gf.game_type_of(2024020001) == 2
    assert gf.game_type_of(2024030111) == 3


def test_endpoints():
    assert gf.shifts_endpoint(2024020001) == (
        "/stats/rest/en/shiftcharts?cayenneExp=gameId=2024020001"
    )
    assert gf.pbp_endpoint(2024020001) == "/gamecenter/2024020001/play-by-play"
    assert gf.games_endpoint(20242025) == (
        "/stats/rest/en/game?cayenneExp=season=20242025%20and%20gameType=2"
    )
    assert gf.moneypuck_shots_url(2024).endswith("/moneypuck/downloads/shots_2024.zip")
    assert gf.moneypuck_lines_path(2024) == (
        "/moneypuck/playerData/seasonSummary/2024/regular/lines.csv"
    )


def test_game_list_is_sorted_with_home_and_away():
    games = gf.parse_games(load("stats_games_20242025.json"))
    assert [g.game_id for g in games] == [2024020001, 2024020002]
    first = games[0]
    assert (first.season_id, first.game_type) == (20242025, 2)
    assert (first.home_team_id, first.away_team_id) == (10, 6)


def test_shifts_keep_only_real_shifts_once():
    shifts = gf.parse_shifts(load("shiftcharts_2024020001.json"), 2024020001)
    # duplicate Rielly row, the goal row (typeCode 505) and the zero-length row are dropped
    assert len(shifts) == 3
    rielly, marchand, matthews = shifts
    assert (rielly.player_id, rielly.team_id, rielly.start_sec, rielly.end_sec) == (
        8476853, 10, 0, 45,
    )  # fmt: skip
    assert (marchand.period, marchand.start_sec, marchand.end_sec) == (2, 1340, 1392)
    assert (matthews.period, matthews.start_sec, matthews.end_sec) == (4, 3630, 3670)


def test_pbp_events_carry_zone_score_and_skip_the_shootout():
    game = gf.parse_pbp(load("pbp_2024020001.json"), 2024020001)
    assert (game.season_id, game.game_type, game.home_team_id, game.away_team_id) == (
        20242025, 2, 10, 6,
    )  # fmt: skip
    assert [e.event_id for e in game.events] == [51, 102, 209, 260]
    faceoff = game.events[2]
    assert (faceoff.type_key, faceoff.game_sec, faceoff.owner_team_id) == ("faceoff", 1340, 10)
    assert faceoff.zone_code == "D"
    goal = game.events[3]
    assert (goal.home_score, goal.away_score, goal.situation_code) == (0, 1, "1551")
    assert game.events[0].zone_code is None


def test_moneypuck_shots_regular_season_without_shootout():
    shots = gf.parse_moneypuck_shots(text("moneypuck_shots_2024.csv"))
    assert [s.shot_id for s in shots] == [0, 1, 2]
    goal = shots[1]
    assert goal.game_id == 2024020001 and goal.season_id == 20242025
    assert (goal.period, goal.game_sec, goal.event, goal.team_code) == (2, 1375, "GOAL", "BOS")
    assert goal.is_home is False
    assert goal.x_goal == pytest.approx(0.215)
    assert (goal.home_skaters, goal.away_skaters, goal.shooter_id) == (5, 5, 8473419)
    assert shots[2].away_skaters == 4


def test_moneypuck_shots_can_keep_playoffs():
    shots = gf.parse_moneypuck_shots(text("moneypuck_shots_2024.csv"), regular_only=False)
    playoff = [s for s in shots if s.game_type == 3]
    assert [s.game_id for s in playoff] == [2024030111]


def test_moneypuck_shots_fail_loudly_on_a_changed_format():
    with pytest.raises(ValueError, match="xGoal"):
        gf.parse_moneypuck_shots("shotID,season,game_id,period,time,event,teamCode,isHomeTeam\n")


def test_csv_from_zip_reads_the_single_csv():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("shots_2024.csv", "a,b\n1,2\n")
    assert gf.csv_from_zip(buf.getvalue()) == "a,b\n1,2\n"


def test_moneypuck_lines():
    lines = gf.parse_moneypuck_lines(text("moneypuck_lines_2024.csv"))
    assert len(lines) == 2
    pair = lines[1]
    assert (pair.season_id, pair.team, pair.position, pair.situation) == (
        20242025, "TOR", "pairing", "5on5",
    )  # fmt: skip
    assert pair.icetime_sec == 61200 and pair.xgoals_pct == pytest.approx(0.512)
    assert pair.data["name"] == "Rielly-McCabe"
