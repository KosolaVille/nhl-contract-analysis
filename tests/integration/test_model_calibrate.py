"""nhl-model calibrate against a real database: it runs, reads and writes nothing."""

from __future__ import annotations

import psycopg
from nhl_model import cli
from nhl_model.gar import COMPONENTS, GarRow
from nhl_model.repository import save_gar
from psycopg.rows import dict_row

SEASONS = [y * 10000 + y + 1 for y in range(2019, 2027)]


def _counts(conn) -> dict[str, int]:
    tables = conn.execute(
        """SELECT format('%I.%I', schemaname, tablename) AS t FROM pg_tables
            WHERE schemaname IN ('core', 'contracts', 'model', 'ops')"""
    ).fetchall()
    return {
        r["t"]: conn.execute(f"SELECT count(*) AS n FROM {r['t']}").fetchone()["n"] for r in tables
    }


def test_calibrate_reads_only_and_uses_the_current_cap(make_database, monkeypatch, capsys):
    url = make_database()
    with psycopg.connect(url, row_factory=dict_row) as conn:
        for p in range(1, 121):
            conn.execute(
                "INSERT INTO core.player (player_id, first_name, last_name, position) "
                "VALUES (%s, 'Test', 'Player', 'C')",
                (p,),
            )
            for year in (2023, 2024, 2025):
                if p % 3 == year % 3:
                    conn.execute(
                        """INSERT INTO contracts.contract (player_id, signing_date, start_season,
                               length_years, cap_hit, signing_status, approved_by)
                           VALUES (%s, %s, %s, 4, %s, 'UFA', 'test')""",
                        (p, f"{year}-07-01", year * 10001 + 1, 1_000_000 + p * 50_000),
                    )
        for sid in SEASONS:
            rows = []
            for p in range(1, 121):
                gar = p / 10 + (sid // 10000 * p % 7 - 3) / 2
                comps = {c: 0.0 for c in COMPONENTS} | {"ev_offense": gar}
                rows.append(GarRow(p, sid, "TOR", "F", 72_000.0, comps, gar, 0.0, gar))
            save_gar(conn, rows)
        conn.commit()
        before = _counts(conn)

    seen = []
    real = cli.load_gar
    monkeypatch.setattr(cli, "load_gar", lambda conn: seen.append(conn.read_only) or real(conn))
    monkeypatch.setattr(cli, "get_settings", lambda: type("S", (), {"database_url": url})())
    assert cli.main(["calibrate"]) == 0
    out = capsys.readouterr().out

    assert seen == [True]
    with psycopg.connect(url, row_factory=dict_row) as conn:
        assert _counts(conn) == before
    assert "90 % range held" in out
    assert "not enough complete goalie seasons" in out  # the goalie part runs too
    # 2026-27 is the newest season with rows: its cap, not the published 2027-28 one.
    line = next(x for x in out.splitlines() if "model error" in x)
    share, dollars = float(line.split("%")[0].split()[-1]), float(line.split("(")[1].split()[0])
    assert abs(dollars - share / 100 * 104.0) < 0.02
