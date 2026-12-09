from __future__ import annotations

import psycopg
import pytest
from nhl_model.backtest import compare, naive_projector
from nhl_model.gar import season_gar
from nhl_model.repository import load_gar, load_skater_seasons, save_backtest, save_gar
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

SEASON = 20242025


def _mp(conn, pid, situation, toi, xgf, xga, position="C", **data):
    conn.execute(
        """INSERT INTO core.moneypuck_skater_season
               (player_id, season_id, game_type, situation, team, position, icetime_sec,
                on_ice_xgoals_for, on_ice_xgoals_against, data)
           VALUES (%s, %s, 2, %s, 'TOR', %s, %s, %s, %s, %s)""",
        (
            pid,
            SEASON,
            situation,
            position,
            toi,
            xgf,
            xga,
            Jsonb({k: str(v) for k, v in data.items()}),
        ),
    )


def test_gar_from_moneypuck_rows_round_trips(make_database):
    url = make_database()
    with psycopg.connect(url, row_factory=dict_row) as conn:
        # Two forwards sharing the team's 5v5 time; one drives play, one does not.
        _mp(
            conn,
            1,
            "all",
            7200,
            6,
            4,
            I_F_goals=10,
            I_F_xGoals=8,
            penaltiesDrawn=5,
            penalties=2,
            I_F_takeaways=20,
            I_F_giveaways=10,
            shotsBlockedByPlayer=12,
            I_F_dZoneShiftStarts=40,
            I_F_oZoneShiftStarts=25,
        )
        _mp(conn, 1, "5on5", 3600, 4, 2, OnIce_A_highDangerxGoals=0.7)
        _mp(conn, 2, "all", 7200, 3, 4)
        _mp(conn, 2, "5on5", 3600, 1, 2)
        _mp(conn, 3, "all", 600, 0, 0, position="G")  # not a skater group -> skipped
        conn.commit()

        seasons = load_skater_seasons(conn, SEASON)
        assert {s.player_id for s in seasons} == {1, 2}
        one = next(s for s in seasons if s.player_id == 1)
        assert one.goals == 10 and one.penalties_drawn == 5 and one.giveaways == 10
        assert one.situations["5on5"].on_xgf == 4
        assert one.situations["5on5"].on_hd_xga == 0.7
        assert (one.blocks, one.dz_starts, one.oz_starts) == (12, 40, 25)

        assert save_gar(conn, season_gar(seasons)) == 2
        stored = load_gar(conn)[SEASON]
        by_id = {g.player_id: g for g in stored}
        assert by_id[1].components["finishing"] == pytest.approx(2.0)
        assert by_id[1].gar > by_id[2].gar

        run_id = save_backtest(
            conn, "test", "naive", compare(naive_projector, naive_projector, {}), {}
        )
        assert (
            conn.execute(
                "SELECT passed FROM model.backtest_run WHERE run_id = %s", (run_id,)
            ).fetchone()["passed"]
            is False
        )
