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
    assert gf.schedule_endpoint("2024-09-01") == "/schedule/2024-09-01"
    assert gf.season_window(20202021) == ("2020-09-01", "2021-10-15")
    assert gf.moneypuck_shots_url(2024).endswith("/moneypuck/downloads/shots_2024.zip")
    assert gf.moneypuck_lines_path(2024) == (
        "/moneypuck/playerData/seasonSummary/2024/regular/lines.csv"
    )


def test_schedule_week_lists_games_with_date_and_teams():
    week = gf.parse_schedule_week(load("schedule_2024-10-08.json"))
    assert week.next_start == "2025-10-20"
    first = next(g for g in week.games if g.game_id == 2024020001)
    assert (first.season_id, first.game_type, first.game_date) == (20242025, 2, "2024-10-08")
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


def test_a_truncated_stats_answer_fails_loudly():
    payload = load("shiftcharts_2024020001.json")
    payload["total"] = 700
    with pytest.raises(ValueError, match="6 rows of 700"):
        gf.parse_shifts(payload, 2024020001)


def _shift(team, period, start, player=1):
    return gf.Shift(2024020001, player, team, period, start, start + 30)


def test_shift_problem_flags_incomplete_games():
    whole = [_shift(t, p, i * 30) for t in (10, 6) for p in (1, 2, 3) for i in range(60)]
    assert gf.shift_problem(whole, (10, 6)) is None
    assert gf.shift_problem([], (10, 6)) == "no shifts"
    one_team = [s for s in whole if s.team_id == 10]
    assert gf.shift_problem(one_team, (10, 6)) == "team 6: 0 shifts"
    no_third = [s for s in whole if s.period != 3] * 2
    assert "periods covered [1, 2]" in gf.shift_problem(no_third, (10, 6))


def test_regular_season_shootout_rows_are_dropped_even_without_period_type():
    payload = {
        "plays": [
            {"eventId": 1, "periodDescriptor": {"number": 5}, "timeInPeriod": "00:00",
             "typeDescKey": "goal"},
            {"eventId": 2, "periodDescriptor": {"number": 4}, "timeInPeriod": "01:00",
             "typeDescKey": "goal"},
        ]
    }  # fmt: skip
    assert [e.event_id for e in gf.parse_pbp(payload, 2024020001).events] == [2]
    assert [e.event_id for e in gf.parse_pbp(payload, 2024030111).events] == [1, 2]


def test_moneypuck_shot_without_ids_fails_loudly():
    header = text("moneypuck_shots_2024.csv").splitlines()[0]
    row = "0,34.2,5,BOS,0,SHOT,,0,5,TOR,0,1,0,1,2024,X,1,0,TOR,45,0.04"
    with pytest.raises(ValueError, match="game_id"):
        gf.parse_moneypuck_shots(header + "\n" + row + "\n")


def test_moneypuck_lines_fail_loudly_on_a_changed_format():
    with pytest.raises(ValueError, match="lineId"):
        gf.parse_moneypuck_lines("line_id,season,team,situation,icetime\n")


class _Web:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def get(self, endpoint):
        from nhl_ingest.client import ApiResponse

        self.calls.append(endpoint)
        return ApiResponse(endpoint, 200, self.routes[endpoint])


def test_season_games_follow_the_weeks_and_keep_the_season():
    from nhl_ingest.games import season_games

    web = _Web(
        {
            "/schedule/2024-09-01": load("schedule_2024-09-01.json"),
            "/schedule/2024-10-08": load("schedule_2024-10-08.json"),
        }
    )
    games = season_games(web, 20242025)
    # the 2023-24 playoff game on the page is left out; preseason stays (run filters type)
    assert [g.game_id for g in games] == [2024010001, 2024020001, 2024020002]
    assert web.calls == ["/schedule/2024-09-01", "/schedule/2024-10-08"]  # 2025-10-20 > window
