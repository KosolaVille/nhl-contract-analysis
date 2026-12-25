"""Upcoming RFAs and UFAs (Ville, Q1-Q8, 2026-12-11): saved by the model, served by the API."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import psycopg
import pytest
from fastapi.testclient import TestClient
from nhl_model.gar import COMPONENTS, GarRow
from nhl_model.next_contract import Offer
from nhl_model.pipeline import run
from nhl_model.repository import (
    load_birth_dates,
    load_box,
    load_caps,
    load_contracts,
    load_gar,
    load_skater_facts,
    save_gar,
    save_next_contracts,
    save_values,
)
from nhl_model.skater_next import WalkForward
from nhl_model.talks import Talks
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
            facts=load_skater_facts(conn),
        )
        assert r.next_walk is None  # too few deals here: the first version stands
        save_values(conn, 20262027, r.market, r.sigma_per60, r.valued, r.breakeven)
        # Player 4 as the second version saves him (skater_next.py, 2026-12-25).
        rows = [
            replace(
                n,
                deserved=replace(n.deserved, star=3e6),
                likely=replace(
                    n.likely,
                    aav_by_term={1: 1.0e6, 2: 1.5e6},
                    low=1.2e6,
                    high=1.8e6,
                    stay=Offer(1.4e6, 3),
                    new=Offer(1.6e6, 2),
                    talks=Talks(
                        1.3e6, 2e6, 2, date(2026, 12, 1), [{"publisher": "TSN", "url": "https://x"}]
                    ),
                    model=Offer(1.1e6, 1),
                ),
            )
            if n.player_id == 4
            else n
            for n in r.next_contracts
        ]
        walk = WalkForward(422, 1.0e6, 0.86e6, 1.34e6, 0.12e6, 1.41, 0.76, 1.15)
        save_next_contracts(conn, 20262027, rows, r.next_test, walk=walk)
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


def test_likely_by_length_and_its_range(setup):
    client, url = setup
    _set_passed(url, True)
    card = client.get("/api/v1/players/4/next-contract").json()
    assert [(t["term"], float(t["aav"])) for t in card["likely_by_term"]] == [(1, 1e6), (2, 1.5e6)]
    assert float(card["deserved_star"]) == 3e6
    assert (float(card["likely_low"]), float(card["likely_high"])) == (1.2e6, 1.8e6)
    assert (float(card["likely_stay_aav"]), card["likely_stay_term"]) == (1.4e6, 3)
    assert (float(card["likely_new_aav"]), card["likely_new_term"]) == (1.6e6, 2)
    said = card["likely_reported"]
    assert (float(said["refused"]), float(said["asked"]), said["years"]) == (1.3e6, 2e6, 2)
    assert (float(said["model_aav"]), said["model_term"]) == (1.1e6, 1)
    assert said["sources"] == [{"publisher": "TSN", "url": "https://x"}]
    rows = client.get("/api/v1/next-contracts", params={"limit": 100}).json()
    assert {r["player_id"] for r in rows if r["likely_reported"]} == {4}
    assert {r["player_id"] for r in rows if r["likely_stay_aav"] is not None} == {4}
    first = client.get("/api/v1/players/10/next-contract").json()
    assert float(first["deserved_star"]) == 0
    assert first["likely_by_term"] == [] and first["likely_low"] is None
    _set_passed(url, False)
    card = client.get("/api/v1/players/4/next-contract").json()
    assert card["likely_by_term"] == [] and card["likely_low"] is None
    assert card["likely_stay_aav"] is None and card["likely_new_term"] is None
    assert card["likely_reported"] is None
    with psycopg.connect(url) as conn:
        got = conn.execute("SELECT walk_forward FROM model.next_contract_test").fetchone()[0]
    assert got["passed"] and got["n"] == 422 and got["mae"] == 1_000_000


def test_contracts_say_whether_he_stayed(setup):
    """From the approved proposal; a pending or rejected one says nothing."""
    _, url = setup
    with psycopg.connect(url, row_factory=dict_row) as conn:
        ids = [r["contract_id"] for r in load_contracts(conn)[:3]]
        for cid, status, stayed in zip(
            ids, ("approved", "approved", "rejected"), (True, False, True), strict=True
        ):
            conn.execute(
                """INSERT INTO contracts.review_item
                       (proposed, status, reviewer, reviewed_at, contract_id)
                   VALUES (jsonb_build_object('re_signed_with_own_team', %s::boolean), %s,
                           'ville', now(), %s)""",
                (stayed, status, cid),
            )
        got = {r["contract_id"]: r["stayed"] for r in load_contracts(conn)}
        assert [got[i] for i in ids] == [True, False, None]
        assert (
            len(got)
            == conn.execute(
                "SELECT count(*) AS n FROM contracts.contract WHERE status <> 'voided'"
            ).fetchone()["n"]
        )
        conn.rollback()
