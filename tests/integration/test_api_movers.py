"""Risers and fallers of the week, from the forecast history to the API."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

SEASON = 20262027
FIRST = datetime(2027, 1, 1, 2, 5, tzinfo=UTC)
CAP = 100_000_000
PRICE = 0.02  # one goal = 2 M$

# (version, {player: (whole-contract value, projected value, ev_offense, powerplay)}) a night.
# On the third night the model changes and everyone's value doubles.
NIGHTS = [
    ("a", {1: (5.0, 5.0, 2.0, 0.5), 2: (8.0, 8.0, 3.0, 1.0), 3: (4.0, 4.0, 1.0, 0.0), 4: (2.0, 2.0, 1.0, 0.0)}),
    ("a", {1: (5.4, 5.6, 2.3, 0.5), 2: (7.7, 7.5, 3.0, 0.8), 3: (4.0, 4.0, 1.0, 0.0), 4: (2.02, 2.0, 1.0, 0.0)}),
    ("b", {1: (10.0, 10.0, 5.0, 1.0), 2: (15.0, 15.0, 6.0, 2.0), 3: (8.0, 8.0, 2.0, 0.0), 4: (4.0, 4.0, 2.0, 0.0)}),
    ("b", {1: (10.5, 10.4, 5.1, 1.1), 2: (14.5, 14.4, 6.0, 1.7), 3: (8.6, 9.0, 2.0, 0.0), 4: (4.0, 4.0, 2.0, 0.0)}),
]  # fmt: skip


def save_run(
    conn,
    i: int,
    version: str | None,
    players: dict,
    price: float = PRICE,
    hour: float = 0.01,
    **params,
) -> None:
    params = {"logics": []} | params | ({"model_version": version} if version else {})
    run_id = conn.execute(
        """INSERT INTO model.forecast_run (season_id, run_at, params, season_progress, cap, market)
           VALUES (%s, %s, %s, 0.5, %s, %s) RETURNING run_id""",
        (
            SEASON,
            FIRST + timedelta(days=i),
            Jsonb(params),
            CAP,
            Jsonb({"F": {"price_pct": price}, "D": {"price_pct": price, "ev_pct": hour}}),
        ),
    ).fetchone()[0]
    for pid, (contract, projection, offense, powerplay) in players.items():
        for view, value in (("contract", contract), ("projection", projection)):
            parts = {"ev_offense": offense, "powerplay": powerplay, "aging": -offense}
            conn.execute(
                """INSERT INTO model.forecast_value (run_id, contract_id, view, player_id, cap_hit,
                       gar, gar_low, gar_high, value, value_low, value_high, surplus, category,
                       components, seasons)
                   SELECT %(run)s, contract_id, %(view)s, player_id, cap_hit, %(gar)s, 0, 0,
                          %(value)s, 0, 0, %(value)s - cap_hit, 'Fair', %(parts)s, 4
                     FROM contracts.contract WHERE player_id = %(pid)s""",
                {
                    "run": run_id,
                    "view": view,
                    "pid": pid,
                    "value": value * 1_000_000,
                    "gar": offense + powerplay,
                    "parts": Jsonb(parts) if view == "projection" else None,
                },
            )


@pytest.fixture
def db(make_database):
    url = make_database()
    with psycopg.connect(url) as conn:
        conn.execute(
            "INSERT INTO core.team (team_abbrev, name, conference) VALUES "
            "('TOR', 'Toronto', 'Eastern'), ('BOS', 'Boston', 'Eastern')"
        )
        for pid, pos, team in [(1, "C", "TOR"), (2, "L", "BOS"), (3, "D", "TOR"), (4, "R", "TOR")]:
            conn.execute(
                "INSERT INTO core.player (player_id, first_name, last_name, position, "
                "current_team_abbrev) VALUES (%s, 'Test', %s, %s, %s)",
                (pid, f"P{pid}", pos, team),
            )
            row = conn.execute(
                """INSERT INTO contracts.contract (player_id, start_season, length_years,
                       cap_hit, signing_status, expiry_status, status, approved_by)
                   VALUES (%s, 20252026, 4, 3000000, 'UFA', 'UFA', 'active', 'ville')
                   RETURNING contract_id""",
                (pid,),
            ).fetchone()
            # The model season is read from the values the site shows.
            conn.execute(
                """INSERT INTO model.contract_value (contract_id, season_id, player_id, cap_hit,
                       projected_gar, gar_low, gar_high, value, value_low, value_high, surplus,
                       category, factors, components)
                   VALUES (%s, %s, %s, 3000000, 1, 0, 2, 1, 1, 1, 1, 'Fair', '[]', '{}')""",
                (row[0], SEASON, pid),
            )
        # Night runs know the games before their own New York day: Dec 31 is in the first step,
        # Jan 1 falls on the night the model changed, Jan 2 is in the last step.
        for gid, day, state in [
            (1, "2026-12-30", "OFF"), (2, "2026-12-31", "OFF"), (3, "2027-01-01", "OFF"),
            (4, "2027-01-02", "OFF"), (5, "2027-01-03", "OFF"),
        ]:  # fmt: skip
            conn.execute(
                """INSERT INTO core.game (game_id, season_id, game_type, game_date, home_team,
                       away_team, game_state) VALUES (%s, %s, 2, %s, 'TOR', 'BOS', %s)""",
                (gid, SEASON, day, state),
            )
            for pid, team in [(1, "TOR"), (3, "TOR")]:
                conn.execute(
                    """INSERT INTO core.game_player (game_id, team_abbrev, player_id, name,
                           position, toi_sec) VALUES (%s, %s, %s, 'x', 'C', %s)""",
                    (gid, team, pid, 1000 + 100 * gid),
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
    res = client.get("/api/v1/movers", params=params)
    assert res.status_code == 200, res.text
    return res.json()


def test_nothing_to_compare_before_two_runs_of_a_known_model(client, db):
    with psycopg.connect(db) as conn:
        save_run(conn, -1, None, NIGHTS[0][1])  # saved before runs told their model
        save_run(conn, 0, *NIGHTS[1])
    got = get(client)
    assert got["since"] is None and got["risers"] == [] and got["left_out"] == 0


def test_the_night_the_model_changed_is_left_out(client, db):
    with psycopg.connect(db) as conn:
        for i, night in enumerate(NIGHTS):
            save_run(conn, i, *night)
        # A trial run was never on the site.
        save_run(conn, 2.5, "b", {1: (1.0, 1.0, 0.0, 0.0)}, logics=["trend"])
    got = get(client)
    assert (got["nights"], got["left_out"]) == (2, 1)
    assert got["since"].startswith("2027-01-01") and got["until"].startswith("2027-01-04")
    # 0.4 + 0.5 and 0 + 0.6: the doubling in between is no one's rise. P4 moved too little.
    assert [(r["last_name"], float(r["change"])) for r in got["risers"]] == [
        ("P1", 900_000), ("P3", 600_000),
    ]  # fmt: skip
    assert [(r["last_name"], float(r["change"])) for r in got["fallers"]] == [("P2", -800_000)]

    p1, p3 = got["risers"]
    assert float(p1["value"]) == 10_500_000 and float(p1["surplus"]) == 7_500_000
    assert p1["reasons"] == [["ev_offense", 0.4], ["powerplay", 0.1]]
    # The defenceman's goals did not move; his minutes did: 1 M$ at 2 M$ a goal.
    assert p3["reasons"] == [["ice_time", 0.5]]
    # Games 2 and 4 are on the days counted.
    assert (p1["games"], p1["team_games"], p1["toi_per_game_sec"]) == (2, 2, 1300)
    p2 = got["fallers"][0]
    assert p2["reasons"] == [["powerplay", -0.5]]
    assert (p2["games"], p2["team_games"], p2["toi_per_game_sec"]) == (0, 2, None)


def test_a_drift_in_prices_is_neither_a_move_nor_a_reason(client, db):
    # 4 goals at 1.9 % more a goal is 152 000 of the 252 000; the rest is his power play.
    with psycopg.connect(db) as conn:
        save_run(conn, 0, "a", {3: (9.0, 9.0, 4.0, 0.0)})
        save_run(conn, 1, "a", {3: (9.254, 9.254, 4.0, 0.05)}, price=PRICE * 1.019)
    p3 = get(client)["risers"][0]
    assert float(p3["change"]) == pytest.approx(100_000, abs=2_000)
    assert p3["reasons"] == [["powerplay", 0.05]]


def test_a_dearer_hour_is_not_more_ice_time(client, db):
    # 4 M$ of minutes at 1.9 % more an hour is 76 000; the other 100 000 is his power play.
    with psycopg.connect(db) as conn:
        save_run(conn, 0, "a", {3: (4.85, 4.85, 0.0, 0.0)})
        save_run(conn, 1, "a", {3: (5.026, 5.026, 0.0, 0.05)}, hour=0.01019)
    p3 = get(client)["risers"][0]
    assert float(p3["change"]) == pytest.approx(100_000, abs=3_000)
    assert p3["reasons"] == [["powerplay", 0.05]]


def test_filters(client, db):
    with psycopg.connect(db) as conn:
        for i, night in enumerate(NIGHTS):
            save_run(conn, i, *night)
    got = get(client, position="D")
    assert [r["last_name"] for r in got["risers"]] == ["P3"] and got["fallers"] == []
    assert [r["last_name"] for r in get(client, limit=1)["risers"]] == ["P1"]
    assert client.get("/api/v1/movers?position=X").status_code == 422
