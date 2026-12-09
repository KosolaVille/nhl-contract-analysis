from datetime import date

import pytest
from nhl_model.features import (
    SeasonRow,
    age_on,
    build_features,
    position_group,
    previous_seasons,
    weighted_features,
)


def row(season, gp, **vals):
    return SeasonRow(season, gp, vals)


def test_previous_seasons():
    assert previous_seasons(20262027) == [20252026, 20242025, 20232024]


def test_full_seasons_use_fixed_weights():
    rows = [
        row(20252026, 82, ev_points_per_60=3.0),
        row(20242025, 82, ev_points_per_60=2.0),
        row(20232024, 82, ev_points_per_60=1.0),
    ]
    feats, used, games = weighted_features(rows, 20262027)
    assert feats["ev_points_per_60"] == pytest.approx(0.5 * 3 + 0.3 * 2 + 0.2 * 1)
    assert used == 3 and games == 246


def test_short_season_counts_less_and_missing_renormalises():
    rows = [row(20252026, 41, ev_points_per_60=4.0), row(20242025, 82, ev_points_per_60=2.0)]
    feats, used, _ = weighted_features(rows, 20262027)
    w1, w2 = 0.5 * 0.5, 0.3
    assert feats["ev_points_per_60"] == pytest.approx((w1 * 4 + w2 * 2) / (w1 + w2), abs=1e-4)
    assert used == 2


def test_missing_value_is_skipped_per_feature():
    rows = [row(20252026, 82, corsi_pct_5v5=None), row(20242025, 82, corsi_pct_5v5=0.52)]
    feats, _, _ = weighted_features(rows, 20262027)
    assert feats["corsi_pct_5v5"] == 0.52
    assert feats["xgoals_pct_5v5"] is None


def test_no_history_gives_empty_features():
    f = build_features(1, 20262027, [], None, "C")
    assert f.seasons_used == 0 and f.age is None and f.position_group == "F"
    assert all(v is None for v in f.features.values())


def test_age_and_position():
    assert age_on(date(1997, 4, 26), 20262027) == pytest.approx(29.39, abs=0.01)
    assert position_group("D") == "D" and position_group("G") is None
