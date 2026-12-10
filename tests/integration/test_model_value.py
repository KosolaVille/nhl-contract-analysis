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


def test_eval_round_trip_uses_registry_then_season_report_position(make_database):
    """load_valued_rows -> evaluate -> save_eval -> last_eval, with seeded rows: the
    position comes from the registry, else the latest season report; a row with no
    skater position is left out (it used to count as a forward)."""
    from nhl_model.evaluate import evaluate
    from nhl_model.repository import last_eval, load_valued_rows, save_eval
    from psycopg.types.json import Jsonb

    url = make_database()
    with psycopg.connect(url, row_factory=dict_row) as conn:
        conn.execute(
            "INSERT INTO core.player (player_id, first_name, last_name, position) VALUES "
            "(1, 'Reg', 'Center', 'C'), (2, 'Report', 'Defence', NULL), "
            "(3, 'No', 'Position', NULL)"
        )
        conn.execute(
            "INSERT INTO core.nhl_skater_season (player_id, season_id, game_type, position) "
            "VALUES (2, 20252026, 2, 'D')"
        )
        for pid in (1, 2, 3):
            cid = conn.execute(
                """INSERT INTO contracts.contract (player_id, signing_date, start_season,
                       length_years, cap_hit, signing_status, approved_by)
                   VALUES (%s, %s, 20252026, 3, 3000000, 'UFA', 'ville')
                   RETURNING contract_id""",
                (pid, date(2025, 7, 1)),
            ).fetchone()["contract_id"]
            conn.execute(
                """INSERT INTO model.contract_value (contract_id, season_id, player_id, cap_hit,
                       projected_gar, gar_low, gar_high, value, value_low, value_high, surplus,
                       category, factors, components)
                   VALUES (%s, 20262027, %s, 3000000, 5, 1, 9, 4000000, 2000000, 6000000,
                           1000000, 'Fair', %s, %s)""",
                (cid, pid, Jsonb([]), Jsonb({})),
            )
            if pid == 1:  # only the centre has played enough for a "This season" view
                conn.execute(
                    """INSERT INTO model.contract_value_view (contract_id, season_id, view,
                           player_id, cap_hit, gar, gar_low, gar_high, value, value_low,
                           value_high, surplus, category, factors, components)
                       VALUES (%s, 20262027, 'season', 1, 3000000, -2, -6, 2, 775000,
                               775000, 1500000, -2225000, 'Dead money', %s, %s)""",
                    (cid, Jsonb([]), Jsonb({})),
                )
        rows = {r.name: r.position_group for r in load_valued_rows(conn, 20262027)}
        assert rows == {"Reg Center": "F", "Report Defence": "D"}
        season = load_valued_rows(conn, 20262027, view="season")
        assert [(r.name, r.category) for r in season] == [("Reg Center", "Dead money")]
        eye = evaluate(list(load_valued_rows(conn, 20262027)), {"Reg Center": "Dead money"}, season)
        assert eye["eye_hits"] == 1 and eye["eye_view"] == "season"

        metrics = evaluate(list(load_valued_rows(conn, 20262027)))
        assert metrics["categories_D"] == {"Fair": 1}
        save_eval(conn, 20262027, metrics, {"test": True}, "abc1234")
        saved = last_eval(conn, 20262027)
        assert saved["eye_total"] == metrics["eye_total"]
        assert saved["categories_F"] == {"Fair": 1}
        assert (
            conn.execute(
                "SELECT git_sha FROM model.eval_run ORDER BY run_id DESC LIMIT 1"
            ).fetchone()["git_sha"]
            == "abc1234"
        )

        # The baseline is the newest run of the model as shipped, not a later candidate.
        assert last_eval(conn, 20262027, baseline=True) is None
        base = {"logics": [], "price_by_position": True, "d_price_mult": 1.0}
        save_eval(conn, 20262027, {**metrics, "eye_hits": 6}, base, "b1")
        cand = {"logics": ["aging_curve"], "price_by_position": True, "d_price_mult": 1.0}
        save_eval(conn, 20262027, {**metrics, "eye_hits": 5}, cand, "c1")
        assert last_eval(conn, 20262027)["eye_hits"] == 5
        assert last_eval(conn, 20262027, baseline=True)["eye_hits"] == 6
        # The shared price of before 2026-12-10 is no longer the baseline.
        shared = {**base, "price_by_position": False}
        save_eval(conn, 20262027, {**metrics, "eye_hits": 4}, shared, "s1")
        assert last_eval(conn, 20262027, baseline=True)["eye_hits"] == 6
        # The run above has no gar_params (saved before it existed) and counts as the
        # baseline; a run that records the default GAR ({}) does too.
        save_eval(conn, 20262027, {**metrics, "eye_hits": 7}, {**base, "gar_params": {}}, "b2")
        assert last_eval(conn, 20262027, baseline=True)["eye_hits"] == 7
        # A candidate GAR build is not the baseline either.
        gar_cand = {**base, "gar_params": {"d_offence_floor": True}}
        save_eval(conn, 20262027, {**metrics, "eye_hits": 9}, gar_cand, "g1")
        assert last_eval(conn, 20262027, baseline=True)["eye_hits"] == 7

        # The GAR build record: re-running with defaults resets a season to {}.
        from nhl_model.repository import load_gar_params, save_gar_build

        save_gar_build(conn, 20252026, {"d_offence_floor": True})
        assert load_gar_params(conn) == {"d_offence_floor": True}
        save_gar_build(conn, 20252026, {})
        assert load_gar_params(conn) == {}
