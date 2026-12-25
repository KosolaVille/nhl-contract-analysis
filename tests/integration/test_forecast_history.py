"""Every `nhl-model value` run is kept in the forecast history, next to the replaced tables."""

from __future__ import annotations

import psycopg
import pytest
from nhl_model import cli
from nhl_model.gar import COMPONENTS, GarRow
from nhl_model.repository import save_forecast, save_gar
from psycopg.rows import dict_row

SEASON = 20262027


@pytest.fixture
def url(make_database, monkeypatch) -> str:
    """60 forwards with three past seasons; every third deal ends after 2026-27."""
    url = make_database()
    with psycopg.connect(url, row_factory=dict_row) as conn:
        for p in range(1, 61):
            conn.execute(
                "INSERT INTO core.player (player_id, first_name, last_name, position, birth_date) "
                "VALUES (%s, 'Test', 'Player', 'C', '1996-01-01')",
                (p,),
            )
            conn.execute(
                """INSERT INTO contracts.contract (player_id, signing_date, start_season,
                       length_years, cap_hit, signing_status, expiry_status, approved_by)
                   VALUES (%s, '2025-07-01', 20252026, %s, %s, 'UFA', 'UFA', 'test')""",
                (p, 2 if p % 3 == 0 else 4, 1_000_000 + p * 100_000),
            )
        _save_gar(conn, 1.0)
        conn.commit()
    monkeypatch.setattr(cli, "get_settings", lambda: type("S", (), {"database_url": url})())
    monkeypatch.setenv("GIT_SHA", "abc1234")
    return url


def _save_gar(conn, scale: float) -> None:
    for sid in (20232024, 20242025, 20252026):
        rows = []
        for p in range(1, 61):
            gar = scale * p / 5 + (sid // 10000 * p % 7 - 3) / 2
            comps = {c: 0.0 for c in COMPONENTS} | {"ev_offense": gar}
            rows.append(GarRow(p, sid, "TOR", "F", 72_000.0, comps, gar, 0.0, gar))
        save_gar(conn, rows)


def test_each_run_is_kept(url, reader_url_for):
    assert cli.main(["value", "--season", str(SEASON)]) == 0
    with psycopg.connect(url, row_factory=dict_row) as conn:
        site = """SELECT contract_id, value, surplus, category FROM model.contract_value
                   ORDER BY contract_id"""
        kept = """SELECT contract_id, value, surplus, category FROM model.forecast_value
                   WHERE run_id = %s AND view = 'projection' ORDER BY contract_id"""
        first = conn.execute(site).fetchall()
        _save_gar(conn, 0.5)  # the players' numbers change before the next night
        assert cli.main(["value", "--season", str(SEASON)]) == 0
        second = conn.execute(site).fetchall()
        assert len(first) == 60 and first != second

        runs = conn.execute("SELECT * FROM model.forecast_run ORDER BY run_id").fetchall()
        assert len(runs) == 2
        assert runs[0]["season_id"] == SEASON and runs[0]["git_sha"] == "abc1234"
        assert runs[0]["cap"] == 104_000_000 and runs[0]["price_pct"]["F"] > 0
        assert runs[0]["params"]["logics"] == []
        assert conn.execute(kept, (runs[0]["run_id"],)).fetchall() == first
        assert conn.execute(kept, (runs[1]["run_id"],)).fetchall() == second

    # Read as the API's role: the history is readable, with the other views, later years
    # and next contracts.
    with psycopg.connect(reader_url_for(url), row_factory=dict_row) as conn:
        run = (runs[1]["run_id"],)
        mirrored = conn.execute(
            """SELECT count(*) AS n,
                      count(*) FILTER (WHERE f.value = v.value AND f.category = v.category) AS same
                 FROM model.contract_value_view v
                 LEFT JOIN model.forecast_value f
                   ON f.contract_id = v.contract_id AND f.view = v.view AND f.run_id = %s""",
            run,
        ).fetchone()
        assert mirrored["n"] >= 60 and mirrored["same"] == mirrored["n"]
        future = {
            r["length_years"]: r["future_gar"]
            for r in conn.execute(
                """SELECT c.length_years, f.future_gar FROM model.forecast_value f
                     JOIN contracts.contract c USING (contract_id)
                    WHERE f.run_id = %s AND f.view = 'projection'""",
                run,
            )
        }
        assert future[2] is None and set(future[4]) == {"20272028", "20282029"}
        nxt = conn.execute(
            "SELECT * FROM model.forecast_next_contract WHERE run_id = %s", run
        ).fetchall()
        assert len(nxt) == 20
        assert all(r["deserved_aav"] > 0 and not r["extended"] for r in nxt)


def test_history_outlives_a_removed_contract(url):
    assert cli.main(["value", "--season", str(SEASON)]) == 0
    with psycopg.connect(url, row_factory=dict_row) as conn:
        cid = conn.execute("SELECT min(contract_id) AS c FROM contracts.contract").fetchone()["c"]
        conn.execute("DELETE FROM contracts.contract WHERE contract_id = %s", (cid,))
        for table, left in (("contract_value", 0), ("forecast_value", 1)):
            n = conn.execute(
                f"SELECT count(*) AS n FROM model.{table} WHERE contract_id = %s"
                + (" AND view = 'projection'" if left else ""),
                (cid,),
            ).fetchone()["n"]
            assert n == left


def test_a_failed_copy_leaves_no_half_run(url):
    assert cli.main(["value", "--season", str(SEASON)]) == 0
    with psycopg.connect(url, row_factory=dict_row) as conn:
        conn.execute(
            "ALTER TABLE model.forecast_next_contract ADD CHECK (deserved_aav < 0) NOT VALID"
        )
        conn.commit()
        with pytest.raises(psycopg.errors.CheckViolation):
            save_forecast(conn, SEASON, {})
        assert conn.execute("SELECT count(*) AS n FROM model.forecast_run").fetchone()["n"] == 1
