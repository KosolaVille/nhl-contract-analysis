"""From box scores and shots to the saved forecast and the API."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from math import exp

import psycopg
import pytest
from fastapi.testclient import TestClient
from nhl_core.db import connect
from nhl_model import game_forecast, season_outlook

SEASON = 20262027
TODAY = date.today()


def men(first: int) -> list[tuple[int, str]]:
    return [
        *((first + i, "CLR"[i % 3]) for i in range(13)),
        *((first + 13 + i, "D") for i in range(7)),
        (first + 20, "G"),
        (first + 21, "G"),
    ]


TOR, BOS = men(100), men(200)
SCRATCHED = {112, 119, 212, 219}


@pytest.fixture(scope="module")
def url(make_database):
    url = make_database()
    with psycopg.connect(url) as conn:
        conn.execute(
            """INSERT INTO core.team (team_abbrev, name, conference, division)
               VALUES ('TOR', 'Toronto', 'Eastern', 'Atlantic'),
                      ('BOS', 'Boston', 'Eastern', 'Atlantic')"""
        )
        for team, players in (("TOR", TOR), ("BOS", BOS)):
            for pid, pos in players:
                conn.execute(
                    """INSERT INTO core.player (player_id, first_name, last_name, position,
                           current_team_abbrev, is_active) VALUES (%s, 'Test', %s, %s, %s, true)""",
                    (pid, f"P{pid}", pos, team),
                )
                conn.execute(
                    "INSERT INTO core.roster_entry (season_id, team_abbrev, player_id) "
                    "VALUES (%s, %s, %s)",
                    (SEASON, team, pid),
                )
        conn.execute(
            """INSERT INTO contracts.contract (player_id, start_season, length_years, cap_hit,
                   signing_status, expiry_status, status, approved_by)
               VALUES (100, 20262027, 3, 9000000, 'UFA', 'UFA', 'active', 'ville')"""
        )
        # Gone since the roster was last read: still on the team in core.player, but not on the roster.
        conn.execute(
            """INSERT INTO core.player (player_id, first_name, last_name, position,
                   current_team_abbrev, is_active) VALUES (150, 'Test', 'P', 'C', 'TOR', true)"""
        )
        conn.execute(
            """INSERT INTO core.roster_entry (season_id, team_abbrev, player_id, last_seen_at)
               VALUES (%s, 'TOR', 150, now() - interval '6 hours')""",
            (SEASON,),
        )
        now = datetime.now(UTC)
        for gid, days, score, state in [
            (2026020001, -3, (4, 2), "OFF"),
            (2026020002, 0, (None, None), "FUT"),  # starts in an hour
            (2026020003, 1, (None, None), "FUT"),
            (2026020004, 0, (1, 0), "LIVE"),
            (2026020005, 20, (None, None), "FUT"),  # too far ahead
        ]:
            conn.execute(
                """INSERT INTO core.game (game_id, season_id, game_type, game_date, start_time_utc,
                       home_team, away_team, home_score, away_score, game_state, last_period_type)
                   VALUES (%s, %s, 2, %s, %s, 'TOR', 'BOS', %s, %s, %s, %s)""",
                (gid, SEASON, TODAY + timedelta(days=days), now + timedelta(days=days, hours=1),
                 *score, state, "REG" if state == "OFF" else None),
            )  # fmt: skip
        for team, players in (("TOR", TOR), ("BOS", BOS)):
            for pid, pos in players:
                if pid in SCRATCHED:
                    continue
                backup = pid % 100 == 21
                conn.execute(
                    """INSERT INTO core.game_player (game_id, team_abbrev, player_id, name,
                           position, toi_sec, starter) VALUES (2026020001, %s, %s, 'x', %s, %s, %s)""",
                    (team, pid, pos, 0 if backup else 3600 if pos == "G" else 1000,
                     pos == "G" and not backup),
                )  # fmt: skip
        for i, (home, xg, event) in enumerate(
            [(True, 0.3, "GOAL"), (True, 0.1, "SHOT"), (False, 0.1, "MISS")]
        ):
            conn.execute(
                """INSERT INTO core.moneypuck_shot (season_id, game_id, shot_id, game_type, period,
                       game_sec, event, team_code, is_home, home_skaters, away_skaters, x_goal,
                       home_goals, away_goals)
                   VALUES (%s, 2026020001, %s, 2, 1, 60, %s, 'X', %s, 5, 5, %s, 0, 0)""",
                (SEASON, i, event, home, xg),
            )
    return url


def add_gar(url: str) -> None:
    with psycopg.connect(url) as conn:
        conn.execute(
            """INSERT INTO model.skater_gar (player_id, season_id, position_group, toi_sec,
                   components, total, replacement, gar)
               VALUES (100, 20252026, 'F', 80000, '{}', 20, 0, 20) ON CONFLICT DO NOTHING"""
        )


def test_forecast_from_database_to_api(url, reader_url_for, monkeypatch):
    with connect(url) as conn, pytest.raises(ValueError, match="no GAR"):
        game_forecast.run(conn, SEASON)
    add_gar(url)
    with connect(url) as conn:
        got = game_forecast.run(conn, SEASON)
        with pytest.raises(ValueError, match="fit it again"):
            game_forecast.run(conn, 20272028)
        assert got == {"played": 1, "with_lineups": 1, "forecasts": 2, "skipped": 0}
        assert game_forecast.run(conn, SEASON)["forecasts"] == 2  # replaced, not added
        goals = conn.execute(
            "SELECT (detail->>'goals')::float AS goals FROM model.game_forecast"
        ).fetchall()
        assert all(4 < r["goals"] < 9 for r in goals)  # for the paper bets

    from nhl_core.config import get_settings

    monkeypatch.setenv("READONLY_DATABASE_URL", reader_url_for(url))
    get_settings.cache_clear()
    from nhl_api.main import app

    with TestClient(app) as client:
        listing = client.get("/api/v1/game-forecasts").json()
        assert [g["game_id"] for g in listing["games"]] == [2026020002, 2026020003]
        assert listing["record"] == {"games": 0, "favourite_won": 0}
        d = client.get("/api/v1/game-forecasts/2026020002").json()
        assert 0.5 < d["home_win"] < 0.9
        home = d["home"]
        assert (home["team"], home["starter"], len(home["goalies"])) == ("TOR", 120, 2)
        assert sum(p["plays"] for p in home["skaters"]) == 18
        assert not any(p["plays"] for p in home["skaters"] if p["player_id"] in SCRATCHED)
        assert 150 not in {p["player_id"] for p in home["skaters"]}
        star = next(p for p in home["skaters"] if p["player_id"] == 100)
        assert float(star["cap_hit"]) == 9_000_000 and star["gar60"] > 0
        assert (star["group"], star["position"]) == ("F", "C")
        assert client.get("/api/v1/game-forecasts/2026020001").status_code == 404
        # The day after a game: 0003 is played on the second night by both.
        rest = client.get("/api/v1/game-forecasts/2026020003").json()["rest"]
        assert d["rest"] == 0 and rest != 0

        # A forecast is frozen once the game starts, and then counted in the record.
        with psycopg.connect(url) as conn:
            conn.execute(
                "UPDATE core.game SET game_state = 'OFF', home_score = 3, away_score = 2, "
                "last_period_type = 'OT' WHERE game_id = 2026020002"
            )
        with connect(url) as conn:
            assert game_forecast.run(conn, SEASON)["forecasts"] == 1
        again = client.get("/api/v1/game-forecasts/2026020002").json()
        assert again["built_at"] == d["built_at"] and again["home_score"] == 3
        assert client.get("/api/v1/game-forecasts").json()["record"] == {
            "games": 1,
            "favourite_won": 1,
        }
    get_settings.cache_clear()


def test_season_outlook_from_database_to_api(url, reader_url_for, monkeypatch):
    add_gar(url)
    with connect(url) as conn:
        got = season_outlook.run(conn, game_forecast.season_state(conn, SEASON), TODAY)
        again = season_outlook.run(conn, game_forecast.season_state(conn, SEASON), TODAY)
        assert got == again and got["teams"] == 2
        done = conn.execute(
            "SELECT count(*) AS n FROM core.game WHERE game_state = 'OFF'"
        ).fetchone()["n"]
        assert got["games_left"] == 5 - done  # the one being played is still to come
        chances = conn.execute("SELECT * FROM model.playoff_chance").fetchall()
        assert {(r["team_abbrev"], float(r["chance"])) for r in chances} == {("BOS", 1), ("TOR", 1)}

    from nhl_core.config import get_settings

    monkeypatch.setenv("READONLY_DATABASE_URL", reader_url_for(url))
    get_settings.cache_clear()
    from nhl_api.main import app

    with TestClient(app) as client:
        d = client.get("/api/v1/season-outlook").json()
        bos, tor = d["teams"]
        assert (tor["team"], tor["points"], tor["division"]) == ("TOR", 2 * done, "Atlantic")
        assert sum(p["plays"] for p in tor["skaters"]) == 18
        assert [g["starts"] for g in tor["goalies"]] == [1, 0]
        assert len(d["games"]) == got["games_left"] and d["games"][0][:2] == [1, 0]
        # With one lineup and one goalie so far, the same chance as the game forecast gives.
        game = client.get("/api/v1/game-forecasts/2026020003").json()
        edge = next(
            g[2] for g in d["games"] if g[2] == pytest.approx(game["ice"] + game["rest"], abs=1e-3)
        )
        logit = edge + tor["strength"] - bos["strength"]
        assert 1 / (1 + exp(-logit)) == pytest.approx(game["home_win"], abs=0.003)
    get_settings.cache_clear()

    # Nothing left to play: yesterday's outlook must not stay up.
    with connect(url) as conn:
        conn.execute("UPDATE core.game SET game_state = 'OFF', home_score = 3, away_score = 2")
        now = game_forecast.season_state(conn, SEASON)
        assert season_outlook.run(conn, now, TODAY)["teams"] == 0
        assert conn.execute("SELECT * FROM model.season_outlook").fetchall() == []
