import pytest
from nhl_model.backtest import (
    GarBySeason,
    Projector,
    Reliability,
    compare,
    naive_projector,
    reliability,
    season_error,
    shrunk_projector,
)
from nhl_model.gar import COMPONENTS, GarRow

FIRST = 20212022
SECOND = 20222023
TARGET = 20232024
FUTURE = 20242025
OFFENSE = ("F", "ev_offense")


def _row(player: int, season: int, component_rate: float, replacement_rate: float) -> GarRow:
    hours = 20
    components = dict.fromkeys(COMPONENTS, 0.0)
    total = component_rate * hours
    components["ev_offense"] = total
    replacement = replacement_rate * hours
    return GarRow(
        player,
        season,
        "AAA",
        "F",
        hours * 3600,
        components,
        total,
        replacement,
        gar=total - replacement,
    )


def _league() -> GarBySeason:
    return {
        FIRST: [_row(1, FIRST, 0, 0), _row(2, FIRST, 1, 0.5), _row(3, FIRST, 2, 1)],
        SECOND: [_row(1, SECOND, 0, 1), _row(2, SECOND, 2, 1.5), _row(3, SECOND, 1, 2)],
        TARGET: [_row(1, TARGET, 0, 1), _row(2, TARGET, 2, 1), _row(3, TARGET, 1, 1)],
        FUTURE: [_row(1, FUTURE, 1, 1), _row(2, FUTURE, 0, 1), _row(3, FUTURE, 3, 1)],
    }


@pytest.mark.xfail(strict=True, raises=ImportError, reason="card 0001: not implemented")
@pytest.mark.parametrize("season", [TARGET, FUTURE])
@pytest.mark.parametrize("operation", ["change", "add", "delete"])
def test_01_target_and_later_rows_do_not_change_fit_or_projection(season, operation):
    from nhl_model.backtest import reliability_before, walk_forward

    gar = _league()
    rows = gar[season]
    if operation == "change":
        modified = [_row(1, season, 20, 7), *rows[1:]]
    elif operation == "add":
        modified = [*rows, _row(4, season, 20, 7)]
    else:
        modified = rows[1:]
    changed = {**gar, season: modified}
    history = [gar[FIRST][0], gar[SECOND][0]]
    expected = walk_forward(gar)(history, TARGET)

    assert reliability_before(changed, TARGET) == reliability_before(gar, TARGET)
    assert walk_forward(changed)(history, TARGET) == pytest.approx(expected)


@pytest.mark.xfail(strict=True, raises=ImportError, reason="card 0001: not implemented")
def test_02_changing_a_counted_prior_pair_changes_the_weight():
    from nhl_model.backtest import reliability_before

    gar = _league()
    changed = {**gar, SECOND: [*gar[SECOND][:2], _row(3, SECOND, 4, 2)]}
    original_weight = reliability_before(gar, TARGET).weight[OFFENSE]
    assert reliability_before(changed, TARGET).weight[OFFENSE] != pytest.approx(original_weight)


@pytest.mark.xfail(strict=True, raises=ImportError, reason="card 0001: not implemented")
def test_03_fit_equals_reliability_on_truncated_seasons():
    from nhl_model.backtest import reliability_before

    gar = _league()
    assert reliability_before(gar, TARGET) == reliability({FIRST: gar[FIRST], SECOND: gar[SECOND]})


@pytest.mark.xfail(strict=True, raises=ImportError, reason="card 0001: not implemented")
def test_04_weight_mean_and_replacement_match_hand_calculation():
    from nhl_model.backtest import reliability_before

    fit = reliability_before(_league(), TARGET)

    # The sole prior pair gives x=(0, 1, 2) and y=(0, 2, 1), each with mean 1.
    # Pearson r = [(-1)(-1) + (0)(1) + (1)(0)] / sqrt(2 * 2) = 0.5.
    # Component mean = (0 + 1 + 2 + 0 + 2 + 1) / 6 = 1.
    # Replacement mean = (0 + 0.5 + 1 + 1 + 1.5 + 2) / 6 = 1.
    assert fit.weight[OFFENSE] == pytest.approx(0.5)
    assert fit.mean[OFFENSE] == pytest.approx(1.0)
    assert fit.replacement["F"] == pytest.approx(1.0)


@pytest.mark.xfail(strict=True, raises=ImportError, reason="card 0001: not implemented")
def test_05_compare_matches_explicit_target_by_target_fits():
    from nhl_model.backtest import walk_forward

    gar = _league()
    targets = [SECOND, TARGET, FUTURE]
    result = compare(naive_projector, walk_forward(gar), gar, targets=targets)

    assert set(result.seasons) == set(targets)
    for target in targets:
        past = {season: rows for season, rows in gar.items() if season < target}
        expected = season_error(shrunk_projector(reliability(past)), gar, target)
        assert expected is not None
        assert result.seasons[target][1] == pytest.approx(expected)


@pytest.mark.xfail(strict=True, raises=ImportError, reason="card 0001: not implemented")
def test_05_walk_forward_uses_custom_projector_and_caches_fits():
    from nhl_model.backtest import walk_forward

    gar = _league()
    fit_inputs: list[tuple[int, ...]] = []

    def fit(past: GarBySeason) -> Reliability:
        fit_inputs.append(tuple(sorted(past)))
        return reliability(past)

    def make(rel: Reliability) -> Projector:
        return lambda _history, _target: rel.replacement["F"]

    project = walk_forward(gar, fit=fit, make=make)
    assert project([gar[FIRST][0]], SECOND) == pytest.approx(0.5)
    assert project([gar[FIRST][0], gar[SECOND][0]], TARGET) == pytest.approx(1.0)
    assert project([gar[FIRST][1]], SECOND) == pytest.approx(0.5)
    assert fit_inputs == [(FIRST,), (FIRST, SECOND)]


@pytest.mark.xfail(strict=True, raises=ImportError, reason="card 0001: not implemented")
def test_06_empty_fit_uses_only_the_replacement_blend_from_supplied_history():
    from nhl_model.backtest import reliability_before, walk_forward

    gar = _league()
    # The caller supplies prior player history independently of the fit dataset.
    history = [_row(1, 20192020, 4, 1), _row(1, 20202021, 8, 3)]

    assert reliability_before(gar, FIRST) == Reliability(weight={}, mean={}, replacement={})
    # With all weights and component means missing, the sum is zero.
    # The two replacement rates blend to (0.5 * 3 + 0.3 * 1) / 0.8 = 2.25.
    assert walk_forward(gar)(history, FIRST) == pytest.approx(-2.25)


@pytest.mark.xfail(strict=True, raises=ImportError, reason="card 0001: not implemented")
def test_06_one_prior_season_supplies_means_but_no_pair_weights():
    from nhl_model.backtest import reliability_before, walk_forward

    gar = _league()
    fit = reliability_before(gar, SECOND)

    assert fit.weight == {}
    assert fit.mean[OFFENSE] == pytest.approx(1.0)
    assert fit.replacement["F"] == pytest.approx(0.5)
    # The player's own replacement rate is zero, so the projection is the component mean.
    assert walk_forward(gar)([gar[FIRST][0]], SECOND) == pytest.approx(1.0)
