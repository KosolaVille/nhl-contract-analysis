"""Every `nhl-model value` run is kept in the forecast history, next to the replaced tables."""

from __future__ import annotations

from decimal import Decimal

import psycopg
import pytest
from nhl_model import cli
from nhl_model.gar import COMPONENTS, GarRow
from nhl_model.repository import save_forecast, save_gar
from nhl_model.version import model_version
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
        # Player 3 has already signed his next deal.
        conn.execute(
            """INSERT INTO contracts.contract (player_id, signing_date, start_season,
                   length_years, cap_hit, signing_status, expiry_status, approved_by)
               VALUES (3, '2026-10-01', 20272028, 5, 4000000, 'UFA', 'UFA', 'test')"""
        )
        # Half of this season is played.
        conn.execute(
            "INSERT INTO core.team (team_abbrev, name) VALUES ('TOR', 'Toronto'), ('MTL', 'Montreal')"
        )
        conn.execute(
            """INSERT INTO core.game (game_id, season_id, game_type, game_date, home_team,
                   away_team, game_state)
               SELECT 2026020000 + i, 20262027, 2, '2026-12-01', 'TOR', 'MTL',
                      CASE WHEN i <= 5 THEN 'OFF' ELSE 'FUT' END FROM generate_series(1, 10) i"""
        )
        _save_gar(conn, 1.0)
        conn.commit()
    monkeypatch.setattr(cli, "get_settings", lambda: type("S", (), {"database_url": url})())
    monkeypatch.setenv("GIT_SHA", "abc1234")
    return url


def _save_gar(conn, scale: float) -> None:
    for sid in (20232024, 20242025, 20252026, SEASON):
        part = 0.5 if sid == SEASON else 1.0
        rows = []
        for p in range(1, 61):
            gar = part * (scale * p / 5 + (sid // 10000 * p % 7 - 3) / 2)
            comps = {c: 0.0 for c in COMPONENTS} | {"ev_offense": gar}
            rows.append(GarRow(p, sid, "TOR", "F", 72_000.0 * part, comps, gar, 0.0, gar))
        save_gar(conn, rows)


# (columns of the replaced table, columns of the history), in the same order
PROJECTION = (
    "contract_id, player_id, cap_hit, projected_gar, gar_low, gar_high, value, value_low, "
    "value_high, value_low50, value_high50, surplus, category, realized_gar, gar_full, components",
    "contract_id, player_id, cap_hit, gar, gar_low, gar_high, value, value_low, "
    "value_high, value_low50, value_high50, surplus, category, realized_gar, gar_full, components",
)
VIEWS = (
    "contract_id, view, player_id, cap_hit, gar, gar_low, gar_high, value, value_low, "
    "value_high, surplus, category, seasons"
)
NEXT = (
    "player_id, contract_id, position_group, fa_status, deserved_aav, deserved_term, "
    "deserved_by_term, deserved_years, likely_aav, likely_term, likely_cap_pct, goalie_basis"
)


def _site(conn) -> list[list[tuple]]:
    """The tables the site reads."""
    return [
        conn.execute(q).fetchall()
        for q in (
            f"SELECT {PROJECTION[0]} FROM model.contract_value ORDER BY contract_id",
            f"SELECT {VIEWS} FROM model.contract_value_view ORDER BY contract_id, view",
            f"SELECT {NEXT}, extension IS NOT NULL FROM model.next_contract ORDER BY player_id",
        )
    ]


def _kept(conn, run_id: int) -> list[list[tuple]]:
    return [
        conn.execute(q, (run_id,)).fetchall()
        for q in (
            f"""SELECT {PROJECTION[1]} FROM model.forecast_value
                 WHERE run_id = %s AND view = 'projection' ORDER BY contract_id""",
            f"""SELECT {VIEWS} FROM model.forecast_value
                 WHERE run_id = %s AND view <> 'projection' ORDER BY contract_id, view""",
            f"""SELECT {NEXT}, extended FROM model.forecast_next_contract
                 WHERE run_id = %s ORDER BY player_id""",
        )
    ]


def test_each_run_is_kept(url, reader_url_for):
    assert cli.main(["value", "--season", str(SEASON)]) == 0
    with psycopg.connect(url) as conn:
        first = _site(conn)
    with psycopg.connect(url, row_factory=dict_row) as conn:
        _save_gar(conn, 0.5)  # the players' numbers change before the next night
    assert cli.main(["value", "--season", str(SEASON), "--interval-category"]) == 0

    # Read as the API's role: both runs are there, column for column what the site had.
    with psycopg.connect(reader_url_for(url)) as conn:
        second = _site(conn)
        ids = [r[0] for r in conn.execute("SELECT run_id FROM model.forecast_run ORDER BY 1")]
        assert len(ids) == 2
        assert len(first[0]) == 60 and len(first[1]) >= 120 and len(first[2]) == 20
        assert first[0] != second[0]
        assert _kept(conn, ids[0]) == first
        assert _kept(conn, ids[1]) == second
        # The season so far is in it, and the deal that was already signed is marked.
        assert any(r[13] is not None for r in first[0])
        assert [r[0] for r in first[2] if r[-1]] == [3]

    with psycopg.connect(url, row_factory=dict_row) as conn:
        runs = conn.execute("SELECT * FROM model.forecast_run ORDER BY run_id").fetchall()
        assert runs[0]["season_id"] == SEASON and runs[0]["git_sha"] == "abc1234"
        assert runs[0]["cap"] == 104_000_000 and runs[0]["market"]["F"]["price_pct"] > 0
        assert runs[0]["season_progress"] == Decimal("0.5")
        assert [r["params"]["interval_category"] for r in runs] == [False, True]
        assert {r["params"]["model_version"] for r in runs} == {model_version()}
        future = {
            r["length_years"]: r["future_gar"]
            for r in conn.execute(
                """SELECT c.length_years, f.future_gar FROM model.forecast_value f
                     JOIN contracts.contract c USING (contract_id)
                    WHERE f.run_id = %s AND f.view = 'projection'""",
                (ids[0],),
            )
        }
        assert future[2] is None and set(future[4]) == {"20272028", "20282029"}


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
