from __future__ import annotations

import copy
import json

import psycopg
import pytest
from fastapi.testclient import TestClient
from nhl_ingest.pipeline import run_ingest
from psycopg.rows import dict_row

from .conftest import FIXTURES, FixtureSource


@pytest.fixture(scope="module")
def ingested(database_url):
    with psycopg.connect(database_url, row_factory=dict_row) as conn:
        result = run_ingest(conn, FixtureSource(), teams=["TOR"])
    assert result.status == "success", result.errors
    return result


def test_migrations_are_recorded(database_url):
    with psycopg.connect(database_url, row_factory=dict_row) as conn:
        versions = [
            r["version"]
            for r in conn.execute("SELECT version FROM ops.schema_migration ORDER BY 1")
        ]
    assert versions == [
        "0001_core",
        "0002_contracts",
        "0003_readonly_role",
        "0004_stats_sequence_integer",
        "0005_audit_user_fix",
        "0006_percentage_scale",
        "0007_season_reports",
        "0008_model_features",
        "0009_salary_cap_history",
        "0010_model_gar",
        "0011_model_contract_value",
        "0012_contract_value_interval50",
        "0013_contract_breakeven",
        "0014_defunct_teams",
        "0015_contract_value_season_so_far",
        "0016_good_value_category",
        "0017_model_eval",
        "0018_contract_value_view",
        "0019_gar_build",
        "0020_game_feeds",
        "0021_skater_rapm",
        "0022_next_contract",
        "0023_player_images",
        "0024_goalie_test",
        "0025_goalie_next_contract",
        "0026_forecast_history",
        "0027_next_contract_v2",
        "0028_accuracy",
        "0029_game_player",
        "0030_game_forecast",
        "0031_season_outlook",
        "0032_bookmaker_odds",
    ]


def test_ingest_loads_core_tables(ingested, database_url):
    with psycopg.connect(database_url, row_factory=dict_row) as conn:
        count = lambda t: conn.execute(f"SELECT count(*) AS n FROM {t}").fetchone()["n"]  # noqa: E731
        # 3 from standings + DAL from the schedule + defunct ARI (migration 0014)
        assert count("core.team") == 5
        assert count("core.player") == 2
        assert count("core.game") == 2
        assert count("core.skater_season_stats") == 3  # incl. a junior row with a huge sequence
        assert count("core.goalie_season_stats") == 2
        rates = conn.execute(
            "SELECT points_per_60 FROM core.v_skater_rates WHERE player_id = 8476927 AND season_id = 20262027"
        ).fetchone()
        assert float(rates["points_per_60"]) == pytest.approx(7 * 3600 / (31 * 794), abs=1e-3)
        added = conn.execute(
            "SELECT count(*) AS n FROM ops.change_event WHERE change_type = 'player_added'"
        ).fetchone()["n"]
        assert added == 2


def test_rerun_is_idempotent_and_skips_unchanged_payloads(ingested, database_url):
    with psycopg.connect(database_url, row_factory=dict_row) as conn:
        before = conn.execute("SELECT count(*) AS n FROM raw.api_response").fetchone()["n"]
        result = run_ingest(conn, FixtureSource(), teams=["TOR"])
        after = conn.execute("SELECT count(*) AS n FROM raw.api_response").fetchone()["n"]
        players = conn.execute("SELECT count(*) AS n FROM core.player").fetchone()["n"]
    assert result.status == "success"
    assert after == before
    assert result.stats["unchanged_player_payloads"] == 2
    assert players == 2


def test_trade_is_detected_as_change_event(ingested, database_url):
    landing = json.loads((FIXTURES / "player_8476927_landing.json").read_text("utf-8"))
    traded = copy.deepcopy(landing)
    traded["currentTeamAbbrev"] = "MTL"
    with psycopg.connect(database_url, row_factory=dict_row) as conn:
        run_ingest(conn, FixtureSource({"/player/8476927/landing": traded}), teams=["TOR"])
        ev = conn.execute(
            """
            SELECT old_value, new_value FROM ops.change_event
             WHERE change_type = 'player_team_changed' AND entity_id = '8476927'
            """
        ).fetchone()
    assert ev == {"old_value": {"team": "TOR"}, "new_value": {"team": "MTL"}}


def test_failing_team_marks_run_partial(ingested, database_url):
    with psycopg.connect(database_url, row_factory=dict_row) as conn:
        result = run_ingest(conn, FixtureSource(), teams=["TOR", "CAR"])  # no CAR fixtures
    assert result.status == "partial"
    assert any(e.startswith("CAR") for e in result.errors)


def test_readonly_user_cannot_write(ingested, reader_url):
    with psycopg.connect(reader_url) as conn, pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        conn.execute("DELETE FROM core.player")


def test_contract_overlap_is_rejected_by_database(ingested, database_url):
    insert = """
        INSERT INTO contracts.contract
            (player_id, start_season, length_years, cap_hit, signing_status, approved_by)
        VALUES (8476927, %s, %s, 1800000, 'UFA', 'test')
    """
    with psycopg.connect(database_url) as conn:
        conn.execute(insert, (20252026, 2))
        with pytest.raises(psycopg.errors.ExclusionViolation):
            conn.execute(insert, (20262027, 3))
        conn.rollback()


@pytest.fixture(scope="module")
def client(ingested, reader_url, monkeypatch_module):
    from nhl_core.config import get_settings

    monkeypatch_module.setenv("READONLY_DATABASE_URL", reader_url)
    get_settings.cache_clear()
    from nhl_api.main import app

    with TestClient(app) as c:
        yield c
    get_settings.cache_clear()


@pytest.fixture(scope="module")
def monkeypatch_module():
    mp = pytest.MonkeyPatch()
    yield mp
    mp.undo()


def test_api_health(client):
    body = client.get("/health").json()
    assert body["status"] == "ok" and body["database"] is True


def test_api_roster_and_player(client):
    roster = client.get("/api/v1/teams/TOR/roster").json()
    assert {p["last_name"] for p in roster} == {"Blueger", "Bobrovsky"}

    stats = client.get("/api/v1/players/8476927/stats").json()
    assert [s["season_id"] for s in stats["skater"]] == [20252026, 20262027]

    assert client.get("/api/v1/players/1").status_code == 404
    hits = client.get("/api/v1/players", params={"q": "bobro"}).json()
    assert hits[0]["player_id"] == 8475683


def test_api_standings_and_games(client):
    standings = client.get("/api/v1/standings").json()
    assert standings[0]["team_abbrev"] == "CAR"
    games = client.get("/api/v1/games", params={"team": "TOR"}).json()
    assert len(games) == 2


def test_api_ingest_runs(client):
    runs = client.get("/api/v1/ingest/runs").json()
    assert runs and runs[0]["status"] in {"success", "partial"}
    assert "error" not in runs[0]  # raw error text stays in the logs and the admin app


def test_api_team_cap_and_league_contracts(client, database_url):
    with psycopg.connect(database_url) as conn:
        conn.execute(
            """INSERT INTO contracts.contract
                   (player_id, start_season, length_years, cap_hit, signing_status, approved_by)
               VALUES (8476927, 20252026, 2, 1800000, 'UFA', 'test'),
                      (8476927, 20272028, 3, 2500000, 'UFA', 'test')"""
        )
    cap = client.get("/api/v1/teams/TOR/cap").json()
    assert cap["season_id"] == 20262027
    assert [c["last_name"] for c in cap["contracts"]] == ["Blueger"]
    blueger = cap["contracts"][0]
    assert blueger["end_season"] == 20262027
    ext = blueger["extension"]  # signed already; the current deal stays the row's contract
    assert (ext["start_season"], ext["end_season"]) == (20272028, 20292030)
    assert float(ext["cap_hit"]) == 2500000 and ext["length_years"] == 3
    assert float(cap["committed"]) == 1800000
    assert float(cap["space"]) == 104000000 - 1800000
    assert float(blueger["cap_hit_pct_now"]) == pytest.approx(1800000 / 104000000 * 100, abs=1e-3)

    league = client.get("/api/v1/contracts", params={"position": "F"}).json()
    assert [c["player_id"] for c in league] == [8476927]
    assert league[0]["extension"] == ext
    later = client.get("/api/v1/teams/TOR/cap", params={"season_id": 20272028}).json()
    assert later["contracts"][0]["extension"] is None  # by then it is the current deal
    assert client.get("/api/v1/contracts", params={"position": "D"}).json() == []
    assert client.get("/api/v1/contracts", params={"position": "X"}).status_code == 422


def test_api_season_rates_empty_without_reports(client):
    assert client.get("/api/v1/players/8476927/season-rates").json() == []
