"""The trade board: press reports joined with our contracts, values and standings."""

from __future__ import annotations

import psycopg
import pytest
from fastapi.testclient import TestClient
from nhl_api import trade_board, trade_price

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
            "('TOR', 'Toronto', 'Eastern'), ('BOS', 'Boston', 'Eastern'), "
            "('MTL', 'Montréal', 'Eastern')"
        )
        for pid, pos, team in [
            (1, "C", "TOR"), (2, "D", "TOR"), (3, "L", "BOS"), (8, "D", "MTL"), (4, "R", "TOR"), (5, "G", "TOR"),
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
            (8, 20262027, 2, 100_000_000),
        ]:
            conn.execute(
                """INSERT INTO contracts.contract (player_id, start_season, length_years,
                       cap_hit, signing_status, expiry_status, status, approved_by)
                   VALUES (%s, %s, %s, %s, 'UFA', 'UFA', 'active', 'ville')""",
                (pid, start, years, hit),
            )
        conn.cursor().executemany(
            """INSERT INTO core.skater_season_stats (player_id, season_id, game_type, league,
                   sequence, team_name, games_played, goals, assists, points, toi_per_game_sec)
               VALUES (1, 20262027, 2, %s, %s, 'T', %s, 5, 5, %s, 1020)""",
            [("NHL", 1, 20, 12), ("NHL", 2, 10, 3), ("AHL", 3, 5, 9)],
        )
        conn.execute(
            """INSERT INTO core.player (player_id, first_name, last_name, position,
                   current_team_abbrev) VALUES (9, 'Test', 'P9', 'C', 'TOR')"""
        )
        conn.execute(
            """INSERT INTO core.roster_entry (season_id, team_abbrev, player_id, last_seen_at)
               VALUES (20262027, 'TOR', 9, now() - interval '7 days')"""
        )
        # Boston is a playoff team without a centre as good as Toronto's.
        conn.execute(
            """INSERT INTO core.player (player_id, first_name, last_name, position,
                   current_team_abbrev)
               VALUES (6, 'Test', 'P6', 'C', 'BOS'), (7, 'Test', 'P7', 'C', 'MTL')"""
        )
        conn.execute(
            """INSERT INTO model.skater_gar (player_id, season_id, position_group, toi_sec,
                   components, total, replacement, gar)
               SELECT id, 20262027, 'F', 1, '{}', gar, 0, gar
                 FROM (VALUES (1, 9), (6, 3), (7, 5)) v (id, gar)"""
        )
        conn.cursor().executemany(
            """INSERT INTO core.team_standing (snapshot_date, team_abbrev, season_id, games_played, wins,
                   losses, ot_losses, points, goals_for, goals_against)
               VALUES ('2026-12-24', %s, 20262027, 40, 20, 20, 0, 40, 100, 100)""",
            [("TOR",), ("BOS",), ("MTL",)],
        )
        conn.execute(
            """INSERT INTO core.goalie_season_stats (player_id, season_id, game_type, league,
                   sequence, team_name, games_played, shots_against, goals_against)
               VALUES (5, 20262027, 2, 'NHL', 1, 'T', 10, 300, 30)"""
        )
        # Montréal's starter: 30 of 40 games, .920 against the .915 of all shots here.
        conn.execute(
            """INSERT INTO core.player (player_id, first_name, last_name, position,
                   current_team_abbrev) VALUES (10, 'Test', 'P10', 'G', 'MTL')"""
        )
        conn.execute(
            """INSERT INTO contracts.contract (player_id, start_season, length_years,
                   cap_hit, signing_status, expiry_status, status, approved_by)
               VALUES (10, 20262027, 3, 1000000, 'UFA', 'UFA', 'active', 'ville')"""
        )
        conn.execute(
            """INSERT INTO core.goalie_season_stats (player_id, season_id, game_type, league,
                   sequence, team_name, games_played, shots_against, goals_against)
               VALUES (10, 20262027, 2, 'NHL', 1, 'T', 20, 600, 48),
                      (10, 20262027, 2, 'NHL', 2, 'T', 10, 300, 24),
                      (10, 20262027, 2, 'AHL', 3, 'T', 9, 100, 50)"""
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


@pytest.fixture
def reader_conn(client):
    from nhl_core.config import get_settings

    with psycopg.connect(get_settings().readonly_database_url) as conn:
        yield conn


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


def test_price_and_fitting_teams(client):
    by_id = {p["player_id"]: p for p in client.get("/api/v1/trade-board").json()["players"]}
    # 15 points in 30 games at 17 minutes, a rental.
    price = by_id[1]["price"]
    assert (price["low"], price["high"]) == ("a 3rd-round pick", "a 2nd-round pick plus a prospect")
    assert len(price["similar"]) == 2 and price["similar"][0]["received"]
    # Boston is linked in the reports, so only Montréal is ours to suggest.
    assert [f["team_abbrev"] for f in by_id[1]["fits"]] == ["MTL"]
    assert by_id[1]["fits"][0]["rank"] == 2
    assert by_id[1]["fits"][0]["room"] == "retained"  # 3M of space, a 5M cap hit
    assert by_id[2]["price"] is None  # no games
    assert by_id[5]["price"] is None  # goalie


def test_trade_assets(client):
    data = client.get("/api/v1/trade-assets").json()
    players = {p["player_id"]: p for p in data["players"]}
    rental = players[1]
    assert rental["pending_ufa"] is True and rental["cap_hit"] == "5000000"
    assert 15 < rental["market"] < 40
    # His contract ends this season, but he has signed an extension: not a rental.
    assert players[4]["extended"] is True and players[4]["pending_ufa"] is False
    assert 9 not in players  # left the roster last week, no contract on file
    assert players[8]["dear_contract"] is False and players[8]["has_nmc"] is False
    assert players[2]["market"] is None and players[2]["end_season"] == 20292030  # no games
    assert players[5]["market"] is None and players[5]["cap_hit"] is None  # goalie, no contract
    # The league rate is his own shots and the other goalie's together: 102 goals on 1,200.
    pace = 30 / (40 / 82 + 0.5)
    above = 1000 * (102 / 1200 - 72 / 900) * 1.5 * pace / (1.5 * pace + 30)
    assert players[10]["market"] == pytest.approx(trade_price.goalie_estimate(pace, above), abs=0.1)
    space = {t["team_abbrev"]: float(t["space"]) for t in data["teams"]}
    assert space["MTL"] == 3_000_000
    # Two contracts and extension aside, the goalie without a contract counts at 0.9M.
    assert space["TOR"] == 104_000_000 - 5_000_000 - 7_000_000 - 3_000_000 - 900_000
    assert data["picks"]["1"] == 100 and len(data["scale"]) == 9


def test_goalie_form_before_the_season_starts(client, reader_conn):
    """No standings yet: nothing of the season has been played."""
    from nhl_api.routes import SEASON_SHARE_SQL

    def share(season_id):
        return reader_conn.execute(SEASON_SHARE_SQL, {"season_id": season_id}).fetchone()[0]

    assert share(20272028) == 0
    assert share(20262027) == pytest.approx(40 / 82)
