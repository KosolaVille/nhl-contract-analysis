"""Integration tests run against a real PostgreSQL.

Set TEST_DATABASE_URL to a superuser/owner connection (CI uses a service container).
Each test session creates and drops its own throwaway database.
"""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path

import psycopg
import pytest
from nhl_core.migrate import ensure_readonly_login, migrate
from nhl_ingest.client import ApiResponse
from psycopg.conninfo import conninfo_to_dict, make_conninfo

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "services" / "ingest" / "tests" / "fixtures"
MIGRATIONS = ROOT / "db" / "migrations"

FIXTURE_ROUTES = {
    "/standings/now": "standings_now.json",
    "/roster/TOR/20262027": "roster_TOR_20262027.json",
    "/club-schedule-season/TOR/20262027": "club_schedule_TOR_20262027.json",
    "/player/8476927/landing": "player_8476927_landing.json",
    "/player/8475683/landing": "player_8475683_landing.json",
}


class FixtureSource:
    """Serves saved API responses instead of calling the NHL API."""

    def __init__(self, overrides: dict[str, dict] | None = None):
        self.calls: list[str] = []
        self.overrides = overrides or {}

    def get(self, endpoint: str) -> ApiResponse:
        self.calls.append(endpoint)
        if endpoint in self.overrides:
            return ApiResponse(endpoint, 200, self.overrides[endpoint])
        name = FIXTURE_ROUTES.get(endpoint)
        if name is None:
            raise LookupError(f"no fixture for {endpoint}")
        return ApiResponse(endpoint, 200, json.loads((FIXTURES / name).read_text("utf-8")))


@pytest.fixture(scope="session")
def admin_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL not set; skipping integration tests")
    return url


@pytest.fixture(scope="session")
def make_database(admin_url: str):
    """Factory for throwaway, migrated databases. All are dropped at session end."""
    created: list[str] = []

    def _make() -> str:
        name = f"nhl_test_{uuid.uuid4().hex[:8]}"
        with psycopg.connect(admin_url, autocommit=True) as conn:
            conn.execute(f'CREATE DATABASE "{name}"')
        created.append(name)
        url = make_conninfo(admin_url, dbname=name)
        migrate(url, MIGRATIONS)
        return url

    yield _make
    with psycopg.connect(admin_url, autocommit=True) as conn:
        for name in created:
            conn.execute(f'DROP DATABASE "{name}" WITH (FORCE)')


@pytest.fixture(scope="session")
def database_url(make_database) -> str:
    return make_database()


@pytest.fixture(scope="session")
def reader_url_for():
    """Read-only login URL for a given test database."""

    def _for(database_url: str) -> str:
        with psycopg.connect(database_url, autocommit=True) as conn:
            ensure_readonly_login(conn, "nhl_test_reader", "test-reader")
        params = conninfo_to_dict(database_url)
        params.update(user="nhl_test_reader", password="test-reader")
        return make_conninfo(**params)

    return _for


@pytest.fixture(scope="session")
def reader_url(database_url: str, reader_url_for) -> str:
    return reader_url_for(database_url)
