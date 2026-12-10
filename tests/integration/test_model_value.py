from __future__ import annotations

from datetime import date

import psycopg
from nhl_model.gar import COMPONENTS, GarRow
from nhl_model.pipeline import run
from nhl_model.repository import (
    load_birth_dates,
    load_caps,
    load_contracts,
    load_gar,
    load_stat_samples,
    save_gar,
    save_values,
)
from psycopg.rows import dict_row


def test_contract_values_round_trip(make_database):
    url = make_database()
    with psycopg.connect(url, row_factory=dict_row) as conn:
        conn.execute(
            "INSERT INTO core.player (player_id, first_name, last_name, position) "
            "VALUES (1, 'Test', 'Player', 'C')"
        )
        conn.execute(
            """INSERT INTO contracts.contract (player_id, signing_date, start_season, length_years,
                   cap_hit, signing_status, approved_by)
               VALUES (1, %s, 20252026, 3, 3000000, 'UFA', 'ville')""",
            (date(2025, 7, 1),),
        )
        for sid in (20222023, 20232024, 20242025, 20252026):
            comps = {c: 0.0 for c in COMPONENTS} | {"ev_offense": 10.0}
            save_gar(conn, [GarRow(1, sid, "TOR", "F", 72_000.0, comps, 10.0, 0.0, 10.0)])

        caps = load_caps(conn)
        assert caps[20262027] == (104_000_000.0, 850_000.0)
        contracts = load_contracts(conn)
        assert len(contracts) == 1

        for sid in (20222023, 20232024, 20242025, 20252026):
            conn.execute(
                """INSERT INTO core.nhl_skater_season (player_id, season_id, game_type,
                       games_played, goals, assists, points, toi_sec)
                   VALUES (1, %s, 2, 80, 20, 30, 50, 72000)""",
                (sid,),
            )
        stats = load_stat_samples(conn)
        assert len(stats) == 4 and stats[0].points == 50 and stats[0].toi_per_game_min == 15

        r = run(load_gar(conn), contracts, caps, 20262027, stat_samples=stats)
        assert save_values(conn, 20262027, r.market, r.sigma_per60, r.valued, r.breakeven) == 1
        years = conn.execute(
            "SELECT year_season, cap FROM model.contract_breakeven ORDER BY year_season"
        ).fetchall()
        assert [y["year_season"] for y in years] == [20262027, 20272028]  # 2025-26 + 3 years
        assert years[1]["cap"] == 113_500_000

        row = conn.execute(
            "SELECT category, factors, value FROM model.contract_value WHERE season_id = 20262027"
        ).fetchone()
        assert row["category"] in {"Bargain", "Good value", "Fair", "Overpay", "Dead money"}
        assert row["factors"][0][0] == "ev_offense"
        assert (
            conn.execute("SELECT n_contracts FROM model.market_fit").fetchone()["n_contracts"] == 1
        )


def test_birth_dates_load(make_database):
    url = make_database()
    with psycopg.connect(url, row_factory=dict_row) as conn:
        conn.execute(
            "INSERT INTO core.player (player_id, first_name, last_name, position, birth_date) "
            "VALUES (2, 'Young', 'Player', 'C', '2004-05-01')"
        )
        assert load_birth_dates(conn) == {2: date(2004, 5, 1)}


def test_eval_round_trip_uses_registry_position(database_url):
    """load_valued_rows -> evaluate -> save_eval -> last_eval on a real database."""
    import psycopg
    from nhl_model.evaluate import evaluate
    from nhl_model.repository import last_eval, load_valued_rows, save_eval
    from psycopg.rows import dict_row

    with psycopg.connect(database_url, row_factory=dict_row) as conn:
        rows = load_valued_rows(conn, 20262027)
        assert all(r.position_group in ("F", "D") for r in rows)
        metrics = evaluate(rows)
        save_eval(conn, 20262027, metrics, {"test": True}, None)
        assert last_eval(conn, 20262027)["eye_total"] == metrics["eye_total"]
