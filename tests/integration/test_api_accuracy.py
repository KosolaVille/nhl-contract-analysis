"""The accuracy page (Ville, 2026-12-25): saved by the model, served by the API."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import psycopg
import pytest
from fastapi.testclient import TestClient
from nhl_model.calibration import Coverage
from nhl_model.repository import save_accuracy
from nhl_model.skater_next import PredictedDeal, Profile, Signed, WalkForward
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

SEASON = 20262027


def _contract(conn, player: int, signed: str, start: int, cap_hit: int, status: str = "UFA") -> int:
    return conn.execute(
        """INSERT INTO contracts.contract (player_id, signing_date, start_season, length_years,
               cap_hit, signing_status, expiry_status, approved_by)
           VALUES (%s, %s, %s, 2, %s, %s, 'UFA', 'test') RETURNING contract_id""",
        (player, signed, start, cap_hit, status),
    ).fetchone()["contract_id"]


def _walk(contract_id: int, player: int) -> WalkForward:
    p = Profile(28, 1.0, 0.0, 185, 30, 5, 20, 17, 1, 2, 0.1, 1.0, 400)
    d = Signed(
        contract_id, player, date(2025, 7, 1), SEASON, False, 2, 0.04, 0.008, 100e6, p, bonus=0.02
    )
    return WalkForward(
        1, 1e6, 1e6, 2e6, 0.0, 1.0, 0.8, 1.2, (PredictedDeal(d, 0.05, 3, 0.045, 0.02),)
    )


def _forecast(conn, at: str, player: int, contract_id: int, likely: int, **kw) -> None:
    run = conn.execute(
        "INSERT INTO model.forecast_run (season_id, run_at, params, likely_shown) "
        "VALUES (%s, %s, %s, %s) RETURNING run_id",
        (SEASON, at, Jsonb({"logics": kw.get("logics", [])}), kw.get("shown")),
    ).fetchone()["run_id"]
    conn.execute(
        """INSERT INTO model.forecast_next_contract
               (run_id, player_id, contract_id, position_group, fa_status, deserved_aav,
                deserved_term, deserved_by_term, deserved_years, likely_aav, likely_term, extended)
           VALUES (%s, %s, %s, 'F', 'UFA', 1, 1, '[]', '[]', %s, 3, %s)""",
        (run, player, contract_id, likely, kw.get("extended", False)),
    )


@pytest.fixture
def setup(make_database, reader_url_for, monkeypatch):
    from nhl_core.config import get_settings

    url = make_database()
    with psycopg.connect(url, row_factory=dict_row) as conn:
        for p in (1, 2):
            conn.execute(
                "INSERT INTO core.player (player_id, first_name, last_name, position) "
                "VALUES (%s, 'Test', %s, 'D')",
                (p, f"P{p}"),
            )
        ids = {p: _contract(conn, p, "2025-07-01", 20252026, 4_000_000) for p in (1, 2)}
        conn.commit()
        monkeypatch.setenv("READONLY_DATABASE_URL", reader_url_for(url))
        get_settings.cache_clear()
        from nhl_api.main import app

        with TestClient(app) as client:
            yield client, conn, ids
    get_settings.cache_clear()


def _add_next(conn, contract_id: int, passed: bool = True) -> None:
    conn.execute(
        """INSERT INTO model.next_contract (player_id, season_id, contract_id, position_group,
               fa_status, deserved_aav, deserved_term, deserved_by_term, deserved_years)
           VALUES (1, %s, %s, 'D', 'UFA', 1, 1, '[]', '[]')""",
        (SEASON, contract_id),
    )
    conn.execute(
        """INSERT INTO model.next_contract_test
               (season_id, n_deals, mae_comparables, mae_market, passed, by_group, walk_forward)
           VALUES (%s, 1, 0.01, 0.02, true, '{}', %s)""",
        (SEASON, Jsonb({"passed": passed})),
    )


def test_nothing_before_the_first_run(setup):
    client, *_ = setup
    got = client.get("/api/v1/accuracy")
    assert got.status_code == 200 and got.json() is None


def test_tested_deals_and_ranges(setup):
    client, conn, ids = setup
    _add_next(conn, ids[1])
    ranges = {"skater": {20242025: Coverage(500, 0.5, 0.9, 0.02)}}
    save_accuracy(conn, SEASON, _walk(ids[1], 1), {"skater": {20232024: Coverage(9, 0, 0, 1)}})
    assert save_accuracy(conn, SEASON, _walk(ids[1], 1), ranges) == 1  # replaces the first
    got = client.get("/api/v1/accuracy").json()
    assert got["in_use"] and got["goalies"] is None and got["published"] == []
    (d,) = got["deals"]
    assert (d["position_group"], d["fa_status"], d["term"]) == ("D", "UFA", 2)
    assert float(d["cap_hit"]) == 4e6
    assert float(d["paid"]) == 5.5e6  # three quarters of the bonuses count
    assert (float(d["predicted"]), d["predicted_term"]) == (5e6, 3)
    assert (float(d["predicted_known_term"]), float(d["simple_guess"])) == (4.5e6, 2e6)
    (r,) = got["ranges"]
    assert (r["tested_season"], r["n"], r["within90"]) == (20242025, 500, 0.9)
    undated = replace(_walk(ids[1], 1).deals[0].deal, dated=False)
    walk = replace(_walk(ids[1], 1), deals=(PredictedDeal(undated, 0.05, 3, 0.045, 0.02),))
    assert save_accuracy(conn, SEASON, walk, ranges) == 0
    save_accuracy(conn, SEASON, None, {})
    assert client.get("/api/v1/accuracy").json()["deals"] == []


def test_published_forecasts_count_only_what_was_said_before_signing(setup):
    client, conn, ids = setup
    _add_next(conn, ids[1], passed=False)
    _forecast(conn, "2026-12-25 02:00+00", 1, ids[1], 5_000_000)
    _forecast(conn, "2027-01-05 02:00+00", 1, ids[1], 6_000_000, shown=["F", "D"])
    _forecast(conn, "2027-01-06 02:00+00", 1, ids[1], 9_000_000, logics=["trend"])  # a candidate
    _forecast(conn, "2027-01-07 02:00+00", 1, ids[1], 8_000_000, shown=["G"])  # hidden
    _forecast(conn, "2027-01-10 02:00+00", 1, ids[1], 7_000_000)  # the day he signed
    _forecast(conn, "2027-01-05 02:00+00", 2, ids[2], 3_000_000, extended=True)
    new = _contract(conn, 1, "2027-01-10", 20272028, 6_500_000)
    _contract(conn, 2, "2027-01-10", 20272028, 3_000_000)
    conn.commit()
    got = client.get("/api/v1/accuracy").json()
    assert not got["in_use"]
    assert got["published_since"] == "2026-12-25"
    (p,) = got["published"]
    assert (p["player_id"], p["forecast_on"], p["signed"]) == (1, "2027-01-05", "2027-01-10")
    assert (float(p["likely_aav"]), float(p["paid"])) == (6e6, 6.5e6)
    assert not p["reported"]
    save_accuracy(conn, SEASON, _walk(new, 1), {})  # now with its bonuses
    (p,) = client.get("/api/v1/accuracy").json()["published"]
    assert (float(p["cap_hit"]), float(p["paid"])) == (6.5e6, 5.5e6)
