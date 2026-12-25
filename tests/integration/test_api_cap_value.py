"""/cap-value: what each player costs and is worth, with estimates where no contract is on file."""

from __future__ import annotations

import psycopg
import pytest
from fastapi.testclient import TestClient

SEASON = 20262027
LAST = 20252026
# id, position, team, cap hit (None = no contract on file), signing status, value
PLAYERS = [
    (1, "C", "SJS", 8_000_000, "UFA", 9_000_000),
    (2, "D", "SJS", 950_000, "ELC", 4_000_000),
    (3, "L", "SJS", None, None, None),  # plays, so he gets a rough value
    (4, "G", "SJS", None, None, None),  # goalie: no rough value, worth what he costs
    (5, "C", "SJS", 1_000_000, "UFA", None),  # contract without a model value, no play either
    (6, "R", "SJS", None, None, None),  # left the roster: not counted
    (7, "R", "BOS", 3_000_000, "UFA", 7_500_000),
    (8, "R", None, 3_000_000, "UFA", 2_000_000),  # no team
]


@pytest.fixture(scope="module")
def client(make_database, reader_url_for):
    from nhl_core.config import get_settings

    url = make_database()
    with psycopg.connect(url) as conn:
        conn.execute(
            "INSERT INTO core.season (season_id, league_min_salary) VALUES (%s, 850000)"
            " ON CONFLICT (season_id) DO UPDATE SET league_min_salary = 850000",
            (SEASON,),
        )
        conn.execute(
            "INSERT INTO core.team (team_abbrev, name, conference) VALUES"
            " ('SJS', 'San Jose', 'Western'), ('BOS', 'Boston', 'Eastern')"
        )
        for pid, pos, team, hit, status, value in PLAYERS:
            conn.execute(
                "INSERT INTO core.player (player_id, first_name, last_name, position,"
                " current_team_abbrev) VALUES (%s, 'Test', %s, %s, %s)",
                (pid, f"P{pid}", pos, team),
            )
            if team:
                conn.execute(
                    "INSERT INTO core.roster_entry (season_id, team_abbrev, player_id, last_seen_at)"
                    " VALUES (%s, %s, %s, now() - %s * interval '1 day')",
                    (SEASON, team, pid, 9 if pid == 6 else 0),
                )
            if hit is None:
                continue
            cid = conn.execute(
                "INSERT INTO contracts.contract (player_id, start_season, length_years, cap_hit,"
                " signing_status, status, approved_by)"
                " VALUES (%s, %s, 2, %s, %s, 'active', 'ville') RETURNING contract_id",
                (pid, SEASON, hit, status),
            ).fetchone()[0]
            if value is None:
                continue
            conn.execute(
                "INSERT INTO model.contract_value (contract_id, season_id, player_id, cap_hit,"
                " projected_gar, gar_low, gar_high, value, value_low, value_high, surplus,"
                " category, factors, components) VALUES (%(c)s, %(s)s, %(p)s, %(h)s, 5, 1, 9,"
                " %(v)s, %(v)s - 1000000, %(v)s + 2000000, %(v)s - %(h)s, 'Fair', '[]', '{}')",
                {"c": cid, "s": SEASON, "p": pid, "h": hit, "v": value},
            )
        conn.execute(
            "INSERT INTO model.skater_gar (player_id, season_id, toi_sec, components, total,"
            " replacement, gar) VALUES (3, %s, 60000, '{}', 9, 0, 9)",
            (LAST,),
        )
        conn.execute(
            "INSERT INTO core.skater_season_stats (player_id, season_id, game_type, league,"
            " sequence, games_played, toi_per_game_sec) VALUES (3, %s, 2, 'NHL', 1, 60, 1000)",
            (LAST,),
        )
        conn.commit()

    mp = pytest.MonkeyPatch()
    mp.setenv("READONLY_DATABASE_URL", reader_url_for(url))
    get_settings.cache_clear()
    from nhl_api.main import app

    with TestClient(app) as c:
        yield c
    mp.undo()
    get_settings.cache_clear()


@pytest.fixture(scope="module")
def players(client):
    data = client.get("/api/v1/cap-value").json()
    assert data["season_id"] == SEASON
    return {p["player_id"]: p for p in data["players"]}


def test_counts_contracts_and_the_current_roster(players):
    assert sorted(players) == [1, 2, 3, 4, 5, 7]


def test_contracts_on_file_use_the_model(players):
    p = players[1]
    assert (float(p["cap_hit"]), float(p["value"])) == (8_000_000, 9_000_000)
    assert float(p["value_margin"]) == 1_500_000
    assert not p["estimated"] and not p["entry_level"]
    assert players[2]["entry_level"] and players[2]["position_group"] == "D"


def test_grades_count_players_without_a_contract_on_file(client):
    sjs, bos = client.get("/api/v1/teams/grades").json()
    assert (sjs["team_abbrev"], sjs["n_valued"], sjs["n_estimated"]) == ("SJS", 2, 2)
    # +1.0 and +3.05 on file, less than Boston's +4.5; +6.6 from the rough value of player 3 puts
    # San Jose first, and the goalie adds nothing
    assert float(sjs["total_surplus"]) == 1_000_000 + 3_050_000 + 6_600_000
    assert (sjs["rank"], bos["rank"]) == (1, 2)
    assert sjs["best_name"] == "Test P2"  # best and worst contract: only those on file
    assert (bos["n_estimated"], float(bos["total_surplus"])) == (0, 4_500_000)


def test_missing_contracts_are_estimated_and_marked(players):
    assert all(players[i]["estimated"] for i in (3, 4, 5))
    assert [players[i]["on_file"] for i in (1, 3, 4, 5)] == [True, False, False, True]
    assert float(players[3]["value_margin"]) == 3_100_000
    # The rough value comes from the valued forwards, here the median of players 1, 7 and 8.
    assert (float(players[3]["cap_hit"]), float(players[3]["value"])) == (900_000, 7_500_000)
    assert float(players[4]["value"]) == float(players[4]["cap_hit"]) == 900_000
    assert float(players[5]["value"]) == float(players[5]["cap_hit"]) == 1_000_000
