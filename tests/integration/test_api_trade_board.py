"""The trade board: press reports joined with our contracts, values and standings."""

from __future__ import annotations

import psycopg
import pytest
from fastapi.testclient import TestClient
from nhl_api import trade_board

SOURCE = [{"publisher": "TSN", "url": "https://www.tsn.ca/x"}]


def entry(pid: int, **kw) -> dict:
    return {
        "player_id": pid,
        "name": "x",
        "team": "TOR",
        "stance": "listening",
        "linked": [],
        "note": "Teams have called.",
        "asking_price": None,
        "clause": None,
        "as_of": "2026-12-20",
        "sources": SOURCE,
    } | kw


BOARD = {
    "deadline": "2027-03-01",
    "updated": "2026-12-25",
    "players": [
        entry(1, linked=["BOS"], asking_price="A 1st-round pick"),
        entry(2, stance="resisting"),
        entry(3),  # now in Boston
        entry(4),  # extended
        entry(5),  # goalie, no contract on file
        entry(99),  # not in the database
    ],
}


@pytest.fixture(scope="module")
def client(make_database, reader_url_for):
    from nhl_core.config import get_settings

    url = make_database()
    with psycopg.connect(url) as conn:
        conn.execute(
            "INSERT INTO core.team (team_abbrev, name, conference) VALUES "
            "('TOR', 'Toronto', 'Eastern'), ('BOS', 'Boston', 'Eastern')"
        )
        for pid, pos, team in [
            (1, "C", "TOR"), (2, "D", "TOR"), (3, "L", "BOS"), (4, "R", "TOR"), (5, "G", "TOR"),
        ]:  # fmt: skip
            conn.execute(
                "INSERT INTO core.player (player_id, first_name, last_name, position, "
                "current_team_abbrev) VALUES (%s, 'Test', %s, %s, %s)",
                (pid, f"P{pid}", pos, team),
            )
            conn.execute(
                "INSERT INTO core.roster_entry (season_id, team_abbrev, player_id) "
                "VALUES (20262027, %s, %s)",
                (team, pid),
            )
        for pid, start, years, hit in [
            (1, 20252026, 2, 5_000_000),
            (2, 20252026, 5, 7_000_000),
            (3, 20262027, 1, 2_000_000),
            (4, 20262027, 1, 3_000_000),
            (4, 20272028, 4, 6_000_000),
        ]:
            conn.execute(
                """INSERT INTO contracts.contract (player_id, start_season, length_years,
                       cap_hit, signing_status, expiry_status, status, approved_by)
                   VALUES (%s, %s, %s, %s, 'UFA', 'UFA', 'active', 'ville')""",
                (pid, start, years, hit),
            )
        conn.cursor().executemany(
            """INSERT INTO core.skater_season_stats (player_id, season_id, game_type, league,
                   sequence, team_name, games_played, goals, assists, points)
               VALUES (1, 20262027, 2, %s, %s, 'T', %s, 5, 5, %s)""",
            [("NHL", 1, 20, 12), ("NHL", 2, 10, 3), ("AHL", 3, 5, 9)],
        )
        conn.execute(
            """INSERT INTO core.goalie_season_stats (player_id, season_id, game_type, league,
                   sequence, team_name, games_played, shots_against, goals_against)
               VALUES (5, 20262027, 2, 'NHL', 1, 'T', 10, 300, 30)"""
        )
    mp = pytest.MonkeyPatch()
    mp.setenv("READONLY_DATABASE_URL", reader_url_for(url))
    mp.setattr(trade_board, "load_board", lambda: BOARD)
    get_settings.cache_clear()
    from nhl_api.main import app

    with TestClient(app) as c:
        yield c
    mp.undo()
    get_settings.cache_clear()


def test_trade_board(client):
    r = client.get("/api/v1/trade-board")
    assert r.status_code == 200
    data = r.json()
    assert data["deadline"] == "2027-03-01"
    by_id = {p["player_id"]: p for p in data["players"]}
    assert set(by_id) == {1, 2, 5}
    rental = by_id[1]
    assert rental["pending_ufa"] is True
    assert (rental["games_played"], rental["points"]) == (30, 15)  # NHL stints only, summed
    assert rental["linked"] == ["BOS"]
    assert rental["cap_hit"] == "5000000"
    assert rental["sources"] == SOURCE
    # Most likely first; no standings here, so every team is halfway.
    assert [p["player_id"] for p in data["players"]] == [1, 5, 2]
    assert rental["likelihood"] > by_id[2]["likelihood"]
    assert by_id[5]["cap_hit"] is None and by_id[5]["pending_ufa"] is False
    assert (by_id[5]["games_played"], float(by_id[5]["save_pct"])) == (10, 0.9)


def test_traded_and_extended_players_leave_the_board(client):
    settled = {p["player_id"]: p for p in client.get("/api/v1/trade-board").json()["settled"]}
    assert settled[3]["outcome"] == "traded" and settled[3]["current_team_abbrev"] == "BOS"
    assert settled[4]["outcome"] == "extended" and settled[4]["extension"]["cap_hit"] == "6000000"
