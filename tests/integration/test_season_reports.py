"""Backfill of NHL stats REST reports and MoneyPuck CSVs against a real database."""

from __future__ import annotations

import json

import psycopg
import pytest
from nhl_ingest import reports
from nhl_ingest.backfill import run_moneypuck_import, run_stats_backfill
from psycopg.rows import dict_row

from .conftest import FIXTURES, FixtureSource

SEASON = 20242025


def _stats_overrides(total_override: int | None = None) -> dict[str, dict]:
    """Serve each report's fixture as page 1. Optionally split it into two pages."""
    out = {}
    for kind, report in [
        ("skater", "summary"),
        ("skater", "timeonice"),
        ("skater", "summaryshooting"),
        ("goalie", "summary"),
    ]:
        payload = json.loads((FIXTURES / f"stats_{kind}_{report}_{SEASON}.json").read_text("utf-8"))
        if total_override is None:
            out[reports.report_endpoint(kind, report, SEASON)] = payload
        else:
            first, second = payload["data"][:1], payload["data"][1:]
            out[reports.report_endpoint(kind, report, SEASON, start=0)] = {
                "data": first,
                "total": total_override,
            }
            out[reports.report_endpoint(kind, report, SEASON, start=1)] = {
                "data": second,
                "total": total_override,
            }
    return out


class FakeMoneyPuck:
    def __init__(self, files: dict[str, str]):
        self.files = files
        self.calls: list[str] = []

    def get_text(self, path: str) -> str:
        self.calls.append(path)
        if path not in self.files:
            raise LookupError(f"404 {path}")
        return self.files[path]


@pytest.fixture
def fresh_db(make_database):
    return make_database()


def test_stats_backfill_merges_reports_into_one_row(fresh_db):
    source = FixtureSource(overrides=_stats_overrides(total_override=2))
    with psycopg.connect(fresh_db, row_factory=dict_row) as conn:
        result = run_stats_backfill(conn, source, [SEASON])
        assert result.status == "success", result.errors
        # Two pages per report, four reports.
        assert len(source.calls) == 8

        burns = conn.execute(
            "SELECT * FROM core.nhl_skater_season WHERE player_id = 8470613"
        ).fetchone()
        assert burns["full_name"] == "Brent Burns"
        assert burns["ev_points"] == 26  # summary
        assert burns["pp_toi_sec"] == 8249  # timeonice
        assert burns["sat_for"] == 1574  # summaryshooting

        rates = conn.execute(
            "SELECT * FROM core.v_skater_season_rates WHERE player_id = 8470613"
        ).fetchone()
        assert float(rates["ev_points_per_60"]) == pytest.approx(26 * 3600 / 83099, abs=1e-3)

        goalies = conn.execute("SELECT count(*) AS n FROM core.nhl_goalie_season").fetchone()
        assert goalies["n"] == 2

        # Rerun is idempotent.
        again = run_stats_backfill(conn, FixtureSource(overrides=_stats_overrides()), [SEASON])
        assert again.status == "success"
        n = conn.execute("SELECT count(*) AS n FROM core.nhl_skater_season").fetchone()["n"]
        assert n == 2


def test_stats_backfill_missing_season_is_partial(fresh_db):
    source = FixtureSource(overrides=_stats_overrides())
    with psycopg.connect(fresh_db, row_factory=dict_row) as conn:
        result = run_stats_backfill(conn, source, [SEASON, 20252026])
        assert result.status == "partial"
        assert len(result.errors) == 4
        run = conn.execute(
            "SELECT status FROM ops.ingest_run WHERE run_id = %s", (result.run_id,)
        ).fetchone()
        assert run["status"] == "partial"


def test_moneypuck_import_and_rates_view(fresh_db):
    files = {
        reports.moneypuck_path(2024, "skaters"): (
            FIXTURES / "moneypuck_skaters_2024.csv"
        ).read_text("utf-8"),
        reports.moneypuck_path(2024, "goalies"): (
            FIXTURES / "moneypuck_goalies_2024.csv"
        ).read_text("utf-8"),
    }
    with psycopg.connect(fresh_db, row_factory=dict_row) as conn:
        run_stats_backfill(conn, FixtureSource(overrides=_stats_overrides()), [SEASON])
        result = run_moneypuck_import(conn, FakeMoneyPuck(files), [2024])
        assert result.status == "success", result.errors
        assert result.stats["moneypuck_skaters_rows"] == 3
        assert result.stats["moneypuck_goalies_rows"] == 2

        row = conn.execute(
            """SELECT data->>'iceTimeRank' AS rank FROM core.moneypuck_skater_season
               WHERE player_id = 8470613 AND situation = 'all'"""
        ).fetchone()
        assert row["rank"] == "3"

        rates = conn.execute(
            "SELECT corsi_pct_5v5 FROM core.v_skater_season_rates WHERE player_id = 8470613"
        ).fetchone()
        assert float(rates["corsi_pct_5v5"]) == 0.58


def test_readonly_user_can_read_season_reports(fresh_db, reader_url_for):
    url = reader_url_for(fresh_db)
    with psycopg.connect(url) as conn:
        conn.execute("SELECT count(*) FROM core.v_skater_season_rates").fetchone()
        conn.execute("SELECT count(*) FROM core.moneypuck_goalie_season").fetchone()
