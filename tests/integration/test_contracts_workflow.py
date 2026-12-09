"""Contract data service against a real database: work items, review queue, audit."""

from __future__ import annotations

import copy
import json
from datetime import date
from decimal import Decimal

import psycopg
import pytest
from nhl_contracts import review, workqueue
from nhl_contracts.validation import ContractProposal
from nhl_ingest.pipeline import run_ingest
from psycopg.rows import dict_row

from .conftest import FIXTURES, FixtureSource

BLUEGER, BOBROVSKY = 8476927, 8475683


@pytest.fixture(scope="module")
def db(make_database):
    url = make_database()
    with psycopg.connect(url, row_factory=dict_row) as conn:
        assert run_ingest(conn, FixtureSource(), teams=["TOR"]).status == "success"
    return url


@pytest.fixture
def conn(db):
    with psycopg.connect(db, row_factory=dict_row) as c:
        yield c


def proposal(**kw) -> ContractProposal:
    base = dict(
        player_id=BLUEGER,
        start_season=20262027,
        length_years=2,
        cap_hit=Decimal("1800000"),
        signing_status="UFA",
        signing_date=date(2026, 7, 1),
        re_signed_with_own_team=False,
        signing_team_abbrev="TOR",
        expiry_status="UFA",
    )
    base.update(kw)
    return ContractProposal(**base)


def open_items(conn, kind=None):
    return conn.execute(
        """
        SELECT * FROM contracts.work_item
         WHERE status IN ('open', 'in_progress') AND (%s::text IS NULL OR kind = %s)
         ORDER BY work_item_id
        """,
        (kind, kind),
    ).fetchall()


def test_sync_creates_one_item_per_rostered_player_and_is_idempotent(conn):
    first = workqueue.sync_work_items(conn)
    assert first["player_without_contract"] == 2
    again = workqueue.sync_work_items(conn)
    assert again == {"player_without_contract": 0, "player_traded": 0, "contract_expiring": 0}
    assert {r["player_id"] for r in open_items(conn, "player_without_contract")} == {
        BLUEGER,
        BOBROVSKY,
    }


def test_invalid_proposal_is_queued_but_cannot_be_approved(conn):
    rid, findings = review.submit_proposal(conn, proposal(cap_hit=Decimal("500000")))
    assert {f.rule for f in findings} == {"cap_hit_min"}
    with pytest.raises(review.ReviewError, match="league minimum"):
        review.approve(conn, rid, "Ville")
    status = conn.execute(
        "SELECT status FROM contracts.review_item WHERE review_item_id = %s", (rid,)
    ).fetchone()["status"]
    assert status == "pending"
    review.reject(conn, rid, "Ville", "cap hit typo")


def test_approval_requires_a_reviewer(conn):
    rid, _ = review.submit_proposal(conn, proposal())
    with pytest.raises(review.ReviewError, match="reviewer"):
        review.approve(conn, rid, "  ")
    review.reject(conn, rid, "Ville")


def test_approve_creates_contract_with_provenance_and_audit(conn):
    item = open_items(conn, "player_without_contract")[0]
    assert item["player_id"] == BLUEGER
    source = review.SourceInput(
        kind="press_release", url="https://example.org/tor-signs-blueger", publisher="Example"
    )
    rid, findings = review.submit_proposal(
        conn, proposal(), source=source, work_item_id=item["work_item_id"]
    )
    assert findings == []
    assert open_items(conn, "player_without_contract")[0]["status"] == "in_progress"

    cid = review.approve(conn, rid, "Ville", "matches the press release")

    c = conn.execute(
        "SELECT * FROM contracts.v_contract_cap_pct WHERE contract_id = %s", (cid,)
    ).fetchone()
    assert c["approved_by"] == "Ville"
    assert c["source_id"] is not None
    assert c["cap_hit_pct"] == Decimal("1.731")  # 1.8M / 104M
    audit = conn.execute(
        "SELECT action, changed_by FROM contracts.audit_log WHERE record_id = %s", (cid,)
    ).fetchall()
    assert audit == [{"action": "INSERT", "changed_by": "Ville"}]
    assert {r["player_id"] for r in open_items(conn)} == {BOBROVSKY}
    with pytest.raises(review.ReviewError, match="already approved"):
        review.approve(conn, rid, "Ville")


def test_overlapping_proposal_is_blocked_on_approval(conn):
    rid, findings = review.submit_proposal(conn, proposal(start_season=20272028, length_years=1))
    assert {f.rule for f in findings} == {"no_overlap"}
    with pytest.raises(review.ReviewError):
        review.approve(conn, rid, "Ville")
    review.reject(conn, rid, "Ville")


def test_trade_and_expiring_contract_create_work_items(db, conn):
    landing = json.loads((FIXTURES / f"player_{BLUEGER}_landing.json").read_text("utf-8"))
    traded = copy.deepcopy(landing)
    traded["currentTeamAbbrev"] = "MTL"
    with psycopg.connect(db, row_factory=dict_row) as c2:
        run_ingest(c2, FixtureSource({f"/player/{BLUEGER}/landing": traded}), teams=["TOR"])

    created = workqueue.sync_work_items(conn)
    assert created["player_traded"] == 1
    traded_item = open_items(conn, "player_traded")[0]
    assert traded_item["details"]["from"] == "TOR" and traded_item["details"]["to"] == "MTL"
    assert workqueue.sync_work_items(conn)["player_traded"] == 0

    # Approved 2-year deal from 2026-27 is not expiring yet; a 1-year one would be.
    assert created["contract_expiring"] == 0


def test_api_lists_work_items_and_review_queue(db, conn, reader_url_for):
    from fastapi.testclient import TestClient
    from nhl_core.config import get_settings

    url = reader_url_for(db)
    mp = pytest.MonkeyPatch()
    mp.setenv("READONLY_DATABASE_URL", url)
    get_settings.cache_clear()
    from nhl_api.main import app

    rid, _ = review.submit_proposal(conn, proposal(player_id=BOBROVSKY, cap_hit=Decimal("2000000")))
    try:
        with TestClient(app) as client:
            items = client.get("/api/v1/contracts/work-items", params={"status": "open"}).json()
            assert {i["kind"] for i in items} >= {"player_without_contract", "player_traded"}
            queue = client.get("/api/v1/contracts/review-queue").json()
            assert [q["review_item_id"] for q in queue] == [rid]
            assert queue[0]["proposed"]["cap_hit"] == "2000000"
    finally:
        mp.undo()
        get_settings.cache_clear()
