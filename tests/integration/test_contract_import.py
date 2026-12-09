"""Importing an agent-collected contract file queues proposals; it never approves them."""

from __future__ import annotations

import copy

import psycopg
import pytest
from nhl_contracts import importer, review
from nhl_ingest.pipeline import run_ingest
from psycopg.rows import dict_row

from .conftest import FixtureSource

BOBROVSKY = 8475683

DOC = {
    "team": "TOR",
    "compiled_at": "2026-12-09",
    "contracts": [
        {
            "player_id": BOBROVSKY,
            "player_name": "Sergei Bobrovsky",
            "signing_team_abbrev": "TOR",
            "signing_date": "2026-07-01",
            "start_season": 20262027,
            "length_years": 2,
            "cap_hit": 5000000,
            "total_value": 10000000,
            "signing_status": "UFA",
            "re_signed_with_own_team": False,
            "expiry_status": "UFA",
            "has_nmc": False,
            "has_ntc": False,
            "clause_notes": None,
            "confidence": "high",
            "sources": [
                {
                    "url": "https://example.org/news/1",
                    "title": "Example signing",
                    "publisher": "Example",
                    "kind": "news_article",
                }
            ],
        },
        {
            "player_id": 1,
            "player_name": "Unknown Player",
            "start_season": 20262027,
            "length_years": 1,
            "cap_hit": 900000,
            "signing_status": "UFA",
            "sources": [],
        },
    ],
    "unresolved": [{"player_id": 2, "player_name": "Someone", "reason": "no public terms"}],
}


@pytest.fixture
def conn(make_database):
    url = make_database()
    with psycopg.connect(url, row_factory=dict_row) as c:
        assert run_ingest(c, FixtureSource(), teams=["TOR"]).status == "success"
        yield c


def test_import_queues_flags_and_is_idempotent(conn):
    summary = importer.import_contracts(conn, DOC)
    assert len(summary.queued) == 2
    assert len(summary.with_errors) == 1 and "Unknown Player" in summary.with_errors[0]
    assert summary.unresolved == ["Someone: no public terms"]
    assert conn.execute("SELECT count(*) AS n FROM contracts.contract").fetchone()["n"] == 0

    item = conn.execute(
        "SELECT proposed FROM contracts.review_item WHERE review_item_id = %s",
        (summary.queued[0],),
    ).fetchone()
    assert item["proposed"]["meta"]["confidence"] == "high"
    src = conn.execute(
        "SELECT url, kind FROM contracts.source WHERE source_id = %s",
        (item["proposed"]["source_id"],),
    ).fetchone()
    assert src == {"url": "https://example.org/news/1", "kind": "news_article"}

    # Re-import refreshes pending items instead of duplicating them.
    newer = copy.deepcopy(DOC)
    newer["contracts"][0]["confidence"] = "medium"
    again = importer.import_contracts(conn, newer)
    assert again.queued == [] and sorted(again.updated) == sorted(summary.queued)
    item = conn.execute(
        "SELECT proposed FROM contracts.review_item WHERE review_item_id = %s",
        (summary.queued[0],),
    ).fetchone()
    assert item["proposed"]["meta"]["confidence"] == "medium"
    n = conn.execute("SELECT count(*) AS n FROM contracts.review_item").fetchone()["n"]
    assert n == 2


def test_reimport_skips_approved(conn):
    summary = importer.import_contracts(conn, DOC)
    review.approve(conn, summary.queued[0], reviewer="ville")
    again = importer.import_contracts(conn, DOC)
    assert again.skipped == ["Sergei Bobrovsky"]
    assert again.updated == [summary.queued[1]]


def test_imported_proposal_can_be_approved(conn):
    summary = importer.import_contracts(conn, DOC)
    contract_id = review.approve(conn, summary.queued[0], reviewer="ville")
    row = conn.execute(
        "SELECT player_id, cap_hit, approved_by, source_id FROM contracts.contract WHERE contract_id = %s",
        (contract_id,),
    ).fetchone()
    assert row["player_id"] == BOBROVSKY
    assert int(row["cap_hit"]) == 5000000
    assert row["approved_by"] == "ville"
    assert row["source_id"] is not None
