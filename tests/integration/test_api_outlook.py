"""Player season history (chart) and a team's future-seasons cap outlook."""

from __future__ import annotations

import psycopg
import pytest
from fastapi.testclient import TestClient
from nhl_model.gar import COMPONENTS, GarRow
from nhl_model.repository import save_gar
from psycopg.rows import dict_row

# id, last name, position, team
PLAYERS = [
    (1, "Star", "C", "TOR"),
    (2, "Rock", "D", "TOR"),
    (3, "Kid", "L", "TOR"),
    (4, "Wall", "G", "TOR"),
    (5, "Away", "C", "BOS"),
]
# player, start season, years, cap hit, signing status, expiry status, contract status
CONTRACTS = [
    (1, 20232024, 3, 5_000_000, "UFA", "UFA", "expired"),  # ended last season
    (1, 20262027, 8, 12_000_000, "UFA", "UFA", "active"),  # current, runs past the window
    (2, 20252026, 3, 4_000_000, "UFA", "UFA", "active"),  # ends 2027-28 -> UFA
    (3, 20252026, 2, 900_000, "ELC", "RFA", "active"),  # ends this season -> RFA
    (3, 20272028, 2, 3_000_000, "RFA", "UFA", "active"),  # extension signed
    (4, 20262027, 1, 2_000_000, "UFA", None, "active"),
    (5, 20262027, 4, 7_000_000, "UFA", "UFA", "active"),  # other team
]


@pytest.fixture(scope="module")
def client(make_database, reader_url_for):
    from nhl_core.config import get_settings

    url = make_database()
    with psycopg.connect(url, row_factory=dict_row) as conn:
        conn.execute(
            "INSERT INTO core.team (team_abbrev, name, conference) VALUES "
            "('TOR', 'Toronto', 'Eastern'), ('BOS', 'Boston', 'Eastern')"
        )
        for pid, name, pos, team in PLAYERS:
            conn.execute(
                "INSERT INTO core.player (player_id, first_name, last_name, position, "
                "current_team_abbrev) VALUES (%s, 'Test', %s, %s, %s)",
                (pid, name, pos, team),
            )
            conn.execute(
                "INSERT INTO core.roster_entry (season_id, team_abbrev, player_id) "
                "VALUES (20262027, %s, %s)",
                (team, pid),
            )
        for pid, start, years, hit, signing, expiry, status in CONTRACTS:
            conn.execute(
                """INSERT INTO contracts.contract (player_id, start_season, length_years,
                       cap_hit, signing_status, expiry_status, status, approved_by)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, 'ville')""",
                (pid, start, years, hit, signing, expiry, status),
            )
        conn.cursor().executemany(
            """INSERT INTO core.skater_season_stats (player_id, season_id, game_type, league,
                   sequence, team_name, games_played, goals, assists, points,
                   toi_per_game_sec)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            [
                (1, 20242025, 2, "NHL", 1, "Toronto", 82, 30, 40, 70, 1200),
                (1, 20252026, 2, "NHL", 1, "Boston", 40, 10, 20, 30, 1200),
                (1, 20252026, 2, "NHL", 2, "Anaheim", 40, 10, 10, 20, 1100),  # traded
                (1, 20252026, 3, "NHL", 3, "Toronto", 10, 5, 5, 10, 1200),  # playoffs
                (1, 20232024, 2, "AHL", 1, "Marlies", 70, 40, 40, 80, None),  # minors
                (1, 20262027, 2, "NHL", 1, "Toronto", 30, 5, 5, 10, 960),
            ],
        )
        comps = {c: 0.0 for c in COMPONENTS}
        save_gar(
            conn,
            [
                GarRow(1, 20242025, "TOR", "F", 98_400.0, comps, 14.0, 2.0, 12.0),
                GarRow(1, 20252026, "TOR", "F", 92_000.0, comps, 9.5, 2.0, 7.5),
                GarRow(1, 20262027, "TOR", "F", 28_800.0, comps, 3.0, 1.0, 2.0),
            ],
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


def test_player_seasons_merge_stints_and_add_gar_and_cap_hit(client):
    rows = client.get("/api/v1/players/1/seasons").json()
    assert [r["season_id"] for r in rows] == [20242025, 20252026, 20262027]
    traded = rows[1]
    assert traded["games_played"] == 80 and traded["points"] == 50 and traded["goals"] == 20
    assert traded["teams"] == "Boston, Anaheim"  # in the order played
    assert float(traded["gar"]) == pytest.approx(7.5)
    assert float(traded["cap_hit"]) == 5_000_000  # the expired deal still counts
    assert float(rows[2]["cap_hit"]) == 12_000_000
    assert [r["in_progress"] for r in rows] == [False, False, True]
    assert float(rows[0]["toi_per_game_sec"]) == 1200


def test_player_seasons_empty_and_missing(client):
    assert client.get("/api/v1/players/4/seasons").json() == []
    assert client.get("/api/v1/players/999/seasons").status_code == 404


def test_cap_outlook_seasons_caps_and_totals(client):
    o = client.get("/api/v1/teams/TOR/cap-outlook").json()
    seasons = o["seasons"]
    assert [s["season_id"] for s in seasons] == [
        20262027,
        20272028,
        20282029,
        20292030,
        20302031,
    ]
    assert [s["cap_projected"] for s in seasons] == [False, False, True, True, True]
    assert float(seasons[1]["salary_cap_upper"]) == 113_500_000
    assert float(seasons[2]["salary_cap_upper"]) == pytest.approx(113_500_000 * 1.05, abs=1)
    # 2026-27: Star 12 + Rock 4 + Kid 0.9 + Wall 2
    assert float(seasons[0]["committed"]) == 18_900_000
    assert float(seasons[0]["space"]) == 104_000_000 - 18_900_000
    assert seasons[0]["n_contracts"] == 4
    # 2027-28: Star 12 + Rock 4 + Kid's extension 3
    assert float(seasons[1]["committed"]) == 19_000_000
    assert float(seasons[2]["committed"]) == 15_000_000  # Star + Kid
    assert o["cap_growth"] == pytest.approx(0.05)


def test_cap_outlook_rows_join_extensions_and_mark_expiry(client):
    o = client.get("/api/v1/teams/TOR/cap-outlook").json()
    rows = {r["last_name"]: r for r in o["players"]}
    assert set(rows) == {"Star", "Rock", "Kid", "Wall"}
    kid = rows["Kid"]
    assert [None if h is None else float(h) for h in kid["cap_hits"]] == [
        900_000,
        3_000_000,
        3_000_000,
        None,
        None,
    ]
    assert kid["end_season"] == 20282029 and kid["expiry_status"] == "UFA"
    assert rows["Rock"]["end_season"] == 20272028 and rows["Rock"]["expiry_status"] == "UFA"
    assert rows["Wall"]["expiry_status"] is None
    assert rows["Star"]["end_season"] == 20332034
    assert all(float(h) == 12_000_000 for h in rows["Star"]["cap_hits"])
    # Ordered by this season's cap hit, biggest first.
    assert [r["last_name"] for r in o["players"]] == ["Star", "Rock", "Wall", "Kid"]
    # Expiring: Kid's ELC is not (extension signed); Wall's status is unknown, so neither.
    exp = {s["season_id"]: (s["expiring_ufa"], s["expiring_rfa"]) for s in o["seasons"]}
    assert exp[20262027] == (0, 0)
    assert exp[20272028] == (1, 0)  # Rock


def test_cap_outlook_years_param_and_unknown_team(client):
    o = client.get("/api/v1/teams/TOR/cap-outlook", params={"years": 2}).json()
    assert len(o["seasons"]) == 2 and all(len(r["cap_hits"]) == 2 for r in o["players"])
    assert client.get("/api/v1/teams/TOR/cap-outlook", params={"years": 9}).status_code == 422
    assert client.get("/api/v1/teams/XXX/cap-outlook").status_code == 404
