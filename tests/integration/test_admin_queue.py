from __future__ import annotations

import psycopg
import pytest
from nhl_admin.queue import approve_many, pending_items
from nhl_contracts import importer
from nhl_ingest.pipeline import run_ingest
from psycopg.rows import dict_row

from .conftest import FixtureSource
from .test_contract_import import DOC


@pytest.fixture
def conn(make_database):
    url = make_database()
    with psycopg.connect(url, row_factory=dict_row) as c:
        assert run_ingest(c, FixtureSource(), teams=["TOR"]).status == "success"
        importer.import_contracts(c, DOC)
        yield c


def test_pending_items_show_confidence_errors_and_team(conn):
    items = pending_items(conn)
    assert len(items) == 2
    bob = next(i for i in items if i.player_name == "Sergei Bobrovsky")
    assert bob.confidence == "high" and bob.approvable and bob.team == "TOR"
    unknown = next(i for i in items if i.player_id == 1)
    assert not unknown.approvable
    # A player missing from the registry falls back to the file's team.
    assert unknown.team == "TOR"
    assert len(pending_items(conn, team="TOR")) == 2
    assert pending_items(conn, team="MIN") == []


def test_approve_many_keeps_going_after_a_failure(conn):
    ids = [i.review_item_id for i in pending_items(conn)]
    approved, failed = approve_many(conn, ids, "ville")
    assert len(approved) == 1 and len(failed) == 1
    assert len(pending_items(conn)) == 1
