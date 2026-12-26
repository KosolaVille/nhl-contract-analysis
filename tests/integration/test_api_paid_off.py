"""Paid off: from the forecast history to the API."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

SEASON = 20262027
FIRST = datetime(2027, 1, 2, 2, 5, tzinfo=UTC)  # the evening of Jan 1 in New York


def save_run(conn, night: float, progress: float, pace: dict[int, float], **params) -> None:
    """pace: player -> value of a full season like this one, in millions."""
    run_id = conn.execute(
        """INSERT INTO model.forecast_run (season_id, run_at, params, season_progress, cap, market)
           VALUES (%s, %s, %s, %s, 104000000, %s) RETURNING run_id""",
        (
            SEASON,
            FIRST + timedelta(days=night),
            Jsonb({"logics": [], "model_version": "a"} | params),
            progress,
            Jsonb({"F": {"price_pct": 0.02}}),
        ),
    ).fetchone()[0]
    for pid, value in pace.items():
        for view, times in (("season", 1), ("contract", 9)):  # only "season" may count
            conn.execute(
                """INSERT INTO model.forecast_value (run_id, contract_id, view, player_id, cap_hit,
                       gar, gar_low, gar_high, value, value_low, value_high, surplus, category)
                   SELECT %s, contract_id, %s, player_id, cap_hit, 1, 0, 2, %s, 0, 0, 0, 'Fair'
                     FROM contracts.contract WHERE player_id = %s""",
                (run_id, view, value * times * 1_000_000, pid),
            )


@pytest.fixture
def db(make_database):
    url = make_database()
    with psycopg.connect(url) as conn:
        conn.execute(
            "INSERT INTO core.team (team_abbrev, name, conference) VALUES "
            "('TOR', 'Toronto', 'Eastern'), ('BOS', 'Boston', 'Eastern')"
        )
        for pid, kind in [(1, "UFA"), (2, "RFA"), (3, "UFA"), (4, "ELC")]:
            conn.execute(
                "INSERT INTO core.player (player_id, first_name, last_name, position, "
                "current_team_abbrev) VALUES (%s, 'Test', %s, 'C', 'TOR')",
                (pid, f"P{pid}"),
            )
            cid = conn.execute(
                """INSERT INTO contracts.contract (player_id, start_season, length_years, cap_hit,
                       signing_status, status, approved_by)
                   VALUES (%s, 20252026, 4, 4000000, %s, 'active', 'ville') RETURNING contract_id""",
                (pid, kind),
            ).fetchone()[0]
            conn.execute(
                """INSERT INTO model.contract_value (contract_id, season_id, player_id, cap_hit,
                       projected_gar, gar_low, gar_high, value, value_low, value_high, surplus,
                       category, factors, components)
                   VALUES (%s, %s, %s, 4000000, 1, 0, 2, 1, 1, 1, 1, 'Fair', '[]', '{}')""",
                (cid, SEASON, pid),
            )
        # Ten games a team.
        for i in range(10):
            home, away = ("TOR", "BOS") if i % 2 else ("BOS", "TOR")
            conn.execute(
                """INSERT INTO core.game (game_id, season_id, game_type, game_date, home_team,
                       away_team, game_state) VALUES (%s, %s, 2, '2027-01-01', %s, %s, 'FUT')""",
                (i, SEASON, home, away),
            )
    return url


@pytest.fixture
def client(db, reader_url_for, monkeypatch):
    from nhl_core.config import get_settings

    monkeypatch.setenv("READONLY_DATABASE_URL", reader_url_for(db))
    get_settings.cache_clear()
    from nhl_api.main import app

    with TestClient(app) as c:
        yield c
    get_settings.cache_clear()


def get(client, **params) -> dict:
    res = client.get("/api/v1/paid-off", params=params)
    assert res.status_code == 200, res.text
    return res.json()


def test_no_runs_yet(client):
    got = get(client)
    assert got["players"] == [] and got["as_of"] is None


def test_paid_next_and_never(client, db):
    with psycopg.connect(db) as conn:
        # P1 goes from 3.8 to 4.2 M$ earned; P2 needs 8 of 10 games; P3 will not get there.
        save_run(conn, 0, 0.4, {1: 9.5, 2: 5.0, 3: 3.0, 4: 20.0})
        save_run(conn, 1, 0.5, {1: 8.4, 2: 5.0, 3: 3.0, 4: 20.0})
        # A trial run was never on the site.
        save_run(conn, 0.5, 0.5, {1: 20.0, 2: 20.0, 3: 20.0}, logics=["trend"])
    got = get(client)
    assert (got["as_of"], got["tracked_since"]) == ("2027-01-01", "2026-12-31")
    rows = {p["last_name"]: p for p in got["players"]}
    assert [p["last_name"] for p in got["players"]] == ["P1", "P2", "P3"]  # no entry-level P4
    assert rows["P1"]["paid"] and rows["P1"]["paid_on"] == "2027-01-01"
    assert float(rows["P1"]["earned"]) == 4_200_000 and rows["P1"]["games_to_go"] is None
    assert not rows["P2"]["paid"] and rows["P2"]["games_to_go"] == 3
    assert not rows["P3"]["paid"] and rows["P3"]["games_to_go"] is None
    assert [p["last_name"] for p in get(client, player_id=2)["players"]] == ["P2"]
    # The front page: one of each, with the counts of the whole list.
    short = get(client, top=1)
    assert [p["last_name"] for p in short["players"]] == ["P1", "P2"]
    assert (short["n_players"], short["n_paid"]) == (3, 1)


def test_a_new_run_is_seen_at_once(client, db):
    with psycopg.connect(db) as conn:
        save_run(conn, 0, 0.4, {1: 9.5})
    assert get(client)["n_paid"] == 0
    with psycopg.connect(db) as conn:
        save_run(conn, 1, 0.5, {1: 9.5})
    assert get(client)["n_paid"] == 1


def test_the_last_season_figures_stay_after_the_season(client, db):
    with psycopg.connect(db) as conn:
        save_run(conn, 0, 0.9, {1: 4.0, 2: 4.01})
        save_run(conn, 1, 0.99, {1: 5.0, 2: 4.01})
        save_run(conn, 2, 1.0, {})  # the model has no season view any more
    got = get(client)
    assert [p["paid_on"] for p in got["players"]] == ["2027-01-01", None]
    assert got["players"][1]["games_to_go"] == 1
    with psycopg.connect(db) as conn:
        conn.execute("UPDATE core.game SET game_state = 'OFF'")
    assert get(client, player_id=2)["players"][0]["games_to_go"] is None  # no games left
    assert got["as_of"] == "2027-01-01"


def test_a_pass_on_the_night_the_model_changed_has_no_day(client, db):
    with psycopg.connect(db) as conn:
        save_run(conn, 0, 0.4, {1: 9.5})
        save_run(conn, 1, 0.5, {1: 9.5}, model_version="b")
    p1 = get(client)["players"][0]
    assert p1["paid"] and p1["paid_on"] is None


def test_a_player_first_valued_midway_and_an_ended_contract(client, db):
    with psycopg.connect(db) as conn:
        save_run(conn, 0, 0.4, {1: 9.5})
        save_run(conn, 1, 0.5, {1: 9.5, 2: 9.5})
        conn.execute("UPDATE contracts.contract SET status = 'bought_out' WHERE player_id = 1")
    p2 = get(client)["players"][0]
    # He may have passed any day before the model had enough of him to judge.
    assert (p2["last_name"], p2["paid"], p2["paid_on"]) == ("P2", True, None)


def test_no_value_in_the_newest_run_means_no_row(client, db):
    with psycopg.connect(db) as conn:
        save_run(conn, 0, 0.4, {1: 20.0, 2: 5.0})
        save_run(conn, 1, 0.5, {2: 5.0})
    assert [p["last_name"] for p in get(client)["players"]] == ["P2"]
