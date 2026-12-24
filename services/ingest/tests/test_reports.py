import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from nhl_ingest import reports

FIXTURES = Path(__file__).parent / "fixtures"


def load(name):
    return json.loads((FIXTURES / name).read_text("utf-8"))


def test_report_endpoint_pages_sorted_by_player():
    path = reports.report_endpoint("skater", "summary", 20152016, start=200)
    url = urlsplit(path)
    assert url.path == "/stats/rest/en/skater/summary"
    # The API refuses the request if any of these is missing or in another form.
    assert parse_qs(url.query) == {
        "isAggregate": ["false"],
        "isGame": ["false"],
        "sort": ['[{"property":"playerId","direction":"ASC"}]'],
        "start": ["200"],
        "limit": ["100"],
        "cayenneExp": ["gameTypeId=2 and seasonId<=20152016 and seasonId>=20152016"],
    }


def test_season_ids_span_inclusive():
    assert reports.season_ids(20152016, 20172018) == [20152016, 20162017, 20172018]


def test_skater_summary_maps_strength_splits():
    rows = reports.parse_skater_summary(load("stats_skater_summary_20242025.json"))
    burns = next(r for r in rows if r.player_id == 8470613)
    assert burns.full_name == "Brent Burns"
    assert burns.season_id == 20242025 and burns.game_type == 2
    assert (burns.ev_points, burns.pp_points, burns.sh_points) == (26, 3, 0)
    assert burns.shooting_pct == 0.03448
    assert burns.faceoff_win_pct is None


def test_timeonice_keeps_season_totals_in_seconds():
    rows = reports.parse_skater_timeonice(load("stats_skater_timeonice_20242025.json"))
    burns = next(r for r in rows if r.player_id == 8470613)
    assert (burns.ev_toi_sec, burns.pp_toi_sec, burns.sh_toi_sec) == (83099, 8249, 11754)
    assert burns.toi_sec == 103102


def test_summaryshooting_maps_corsi_and_fenwick():
    rows = reports.parse_skater_shooting(load("stats_skater_summaryshooting_20242025.json"))
    suter = next(r for r in rows if r.player_id == 8470600)
    assert (suter.sat_for, suter.sat_against, suter.sat_relative) == (1205, 1374, -0.028)
    assert (suter.usat_for, suter.usat_against) == (823, 967)
    assert suter.toi_5v5_per_game_sec == 1021.39


def test_goalie_summary():
    rows = reports.parse_goalie_summary(load("stats_goalie_summary_20242025.json"))
    fleury = next(r for r in rows if r.player_id == 8470594)
    assert fleury.team_abbrevs == "MIN"
    assert (fleury.shots_against, fleury.saves, fleury.goals_against) == (670, 602, 68)
    assert fleury.save_pct == 0.8985


def test_moneypuck_skaters_map_season_and_keep_full_row():
    text = (FIXTURES / "moneypuck_skaters_2024.csv").read_text("utf-8")
    rows = reports.parse_moneypuck_skaters(text)
    assert len(rows) == 3
    burns_5v5 = next(r for r in rows if r.player_id == 8470613 and r.situation == "5on5")
    assert burns_5v5.season_id == 20242025
    assert burns_5v5.on_ice_corsi_pct == 0.58
    assert burns_5v5.i_xgoals == 3.95
    assert burns_5v5.data["iceTimeRank"] == "3"


def test_moneypuck_tolerates_bom_and_missing_columns():
    text = "﻿playerId,season,situation\n8470594,2016,all\n"
    (row,) = reports.parse_moneypuck_goalies(text)
    assert row.season_id == 20162017
    assert row.xgoals is None


def test_moneypuck_path():
    assert reports.moneypuck_path(2015, "skaters") == (
        "/moneypuck/playerData/seasonSummary/2015/regular/skaters.csv"
    )
