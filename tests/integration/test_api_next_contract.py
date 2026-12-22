"""Upcoming RFAs and UFAs (Ville, Q1-Q8, 2026-12-11): saved by the model, served by the API."""

from __future__ import annotations

from datetime import date

import psycopg
import pytest
from fastapi.testclient import TestClient
from nhl_model.gar import COMPONENTS, GarRow
from nhl_model.pipeline import run
from nhl_model.repository import (
    load_birth_dates,
    load_box,
    load_caps,
    load_contracts,
    load_gar,
    save_gar,
    save_next_contracts,
    save_values,
)
from psycopg.rows import dict_row

SEASONS = (20212022, 20222023, 20232024, 20242025, 20252026)


@pytest.fixture(scope="module")
def setup(make_database, reader_url_for):
    from nhl_core.config import get_settings

    url = make_database()
    with psycopg.connect(url, row_factory=dict_row) as conn:
        conn.execute(
            "INSERT INTO core.team (team_abbrev, name, conference) VALUES "
            "('TOR', 'Toronto', 'Eastern')"
        )
        for pid in range(1, 25):
            pos = "D" if pid > 16 else "C"
            conn.execute(
                "INSERT INTO core.player (player_id, first_name, last_name, position, "
                "current_team_abbrev, birth_date) VALUES (%s, 'Test', %s, %s, 'TOR', %s)",
                (pid, f"P{pid}", pos, date(1990 + pid % 8, 3, 1)),
            )
            ends_now = pid % 2 == 0
            conn.execute(
                """INSERT INTO contracts.contract (player_id, signing_date, start_season,
                       length_years, cap_hit, signing_status, expiry_status, approved_by)
                   VALUES (%s, %s, %s, 3, %s, 'UFA', 'UFA', 'ville')""",
                (
                    pid,
                    date(2024, 7, 1) if ends_now else date(2025, 7, 1),
                    20242025 if ends_now else 20252026,
                    1_000_000 + 250_000 * pid,
                ),
            )
            g = pid / 2
            for sid in SEASONS:
                comps = {c: 0.0 for c in COMPONENTS} | {"ev_offense": g}
                group = "D" if pos == "D" else "F"
                save_gar(conn, [GarRow(pid, sid, "TOR", group, 72_000.0, comps, g, 0.0, g)])
                conn.execute(
                    """INSERT INTO core.nhl_skater_season (player_id, season_id, game_type,
                           games_played, goals, assists, points, toi_sec)
                       VALUES (%s, %s, 2, 82, 0, 0, %s, 72000)""",
                    (pid, sid, 2 * pid),
                )
        conn.execute(  # player 2 already extended
            """INSERT INTO contracts.contract (player_id, signing_date, start_season,
                   length_years, cap_hit, signing_status, expiry_status, approved_by)
               VALUES (2, '2026-10-01', 20272028, 4, 4000000, 'UFA', 'UFA', 'ville')"""
        )
        r = run(
            load_gar(conn),
            load_contracts(conn),
            load_caps(conn),
            20262027,
            load_birth_dates(conn),
            box=load_box(conn),
        )
        save_values(conn, 20262027, r.market, r.sigma_per60, r.valued, r.breakeven)
        save_next_contracts(conn, 20262027, r.next_contracts, r.next_test)
        conn.commit()

    mp = pytest.MonkeyPatch()
    mp.setenv("READONLY_DATABASE_URL", reader_url_for(url))
    get_settings.cache_clear()
    from nhl_api.main import app

    with TestClient(app) as c:
        yield c, url
    mp.undo()
    get_settings.cache_clear()


def _set_passed(url: str, passed: bool) -> None:
    with psycopg.connect(url) as conn:
        conn.execute("UPDATE model.next_contract_test SET passed = %s", (passed,))
        conn.commit()


def test_list_leaves_out_extended_and_hides_likely_until_tested(setup):
    client, url = setup
    _set_passed(url, False)
    rows = client.get("/api/v1/next-contracts", params={"limit": 100}).json()
    ids = [r["player_id"] for r in rows]
    assert 2 not in ids and len(ids) == 11
    assert all(r["fa_status"] == "UFA" for r in rows)
    assert all(r["likely_aav"] is None and r["gap"] is None for r in rows)
    aavs = [float(r["deserved_aav"]) for r in rows]
    assert aavs == sorted(aavs, reverse=True)
    d = client.get("/api/v1/next-contracts", params={"position": "D"}).json()
    assert {r["position_group"] for r in d} == {"D"}
    exp = client.get("/api/v1/next-contracts", params={"experimental": True}).json()
    assert any(r["likely_aav"] is not None for r in exp)
    test = client.get("/api/v1/next-contracts/test").json()
    assert test["n_deals"] > 0


def test_player_card_after_the_test_passes(setup):
    client, url = setup
    _set_passed(url, True)
    card = client.get("/api/v1/players/10/next-contract").json()
    assert card["likely_status"] == "public"
    assert card["likely_aav"] is not None and card["likely_term"] is not None
    assert len(card["deserved_by_term"]) == 7  # the longest term the CBA allows
    assert card["deserved_years"][0]["season_id"] == 20272028
    assert 0 < len(card["comparables"]) <= 5
    assert all(c["player_id"] != 10 for c in card["comparables"])
    assert card["rfa_discount"] is None  # UFA
    ext = client.get("/api/v1/players/2/next-contract").json()
    assert ext["extended"] and float(ext["extension"]["cap_hit"]) == 4_000_000
    assert client.get("/api/v1/players/1/next-contract").json() is None
    assert client.get("/api/v1/players/999/next-contract").status_code == 404
    rows = client.get("/api/v1/next-contracts", params={"order": "gap"}).json()
    gaps = [float(r["gap"]) for r in rows]
    assert gaps == sorted(gaps, reverse=True)
