from __future__ import annotations

import psycopg
import pytest
from nhl_ingest.backfill import run_stats_backfill
from nhl_model.repository import build_season, save_features
from psycopg.rows import dict_row

from .conftest import FixtureSource
from .test_season_reports import _stats_overrides


def test_features_from_season_reports(make_database, reader_url_for):
    url = make_database()
    with psycopg.connect(url, row_factory=dict_row) as conn:
        assert (
            run_stats_backfill(conn, FixtureSource(overrides=_stats_overrides()), [20242025]).status
            == "success"
        )
        rows = build_season(conn, 20252026)
        assert {r.player_id for r in rows} == {8470600, 8470613}
        burns = next(r for r in rows if r.player_id == 8470613)
        assert burns.position_group == "D"
        assert burns.seasons_used == 1 and burns.games_prior == 82
        assert burns.features["ev_points_per_60"] == pytest.approx(26 * 3600 / 83099, abs=1e-3)
        assert save_features(conn, rows) == 2
        assert save_features(conn, rows) == 2  # idempotent
    with psycopg.connect(reader_url_for(url)) as ro:
        assert ro.execute("SELECT count(*) FROM model.skater_features").fetchone()[0] == 2
