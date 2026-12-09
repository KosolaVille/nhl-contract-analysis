import pytest
from nhl_model.backtest import (
    compare,
    naive_projector,
    reliability,
    season_error,
    shrunk_projector,
)
from nhl_model.gar import COMPONENTS, GarRow

SEASONS = [y * 10000 + y + 1 for y in range(2014, 2026)]


def row(pid, sid, rate, pos="F", toi=72_000.0, comp_rate=None):
    """A player whose GAR per 60 is `rate` (all in ev_offense unless comp_rate given)."""
    hours = toi / 3600
    comps = {c: 0.0 for c in COMPONENTS}
    comps["ev_offense"] = (comp_rate if comp_rate is not None else rate) * hours
    total = sum(comps.values())
    return GarRow(pid, sid, "AAA", pos, toi, comps, total, 0.0, gar=rate * hours)


def league(rate_of):
    return {sid: [row(pid, sid, rate_of(pid, sid)) for pid in range(1, 21)] for sid in SEASONS}


def test_naive_projection_of_a_steady_player_is_exact():
    gar = league(lambda pid, sid: pid / 10)
    assert season_error(naive_projector, gar, 20202021) == pytest.approx(0.0)


def test_candidate_must_win_five_seasons():
    gar = league(lambda pid, sid: pid / 10)
    result = compare(lambda h, t: 0.0, naive_projector, gar)
    assert result.wins == 8 and result.passed
    assert not compare(naive_projector, lambda h, t: 0.0, gar).passed


def test_reliability_is_one_for_a_repeating_component_and_zero_for_noise():
    # ev_offense repeats exactly; with alternating signs the next season is anti-correlated.
    steady = reliability(league(lambda pid, sid: pid / 10))
    assert steady.weight[("F", "ev_offense")] == pytest.approx(1.0)
    flip = reliability(league(lambda pid, sid: pid / 10 * (-1) ** (sid // 10000)))
    assert flip.weight[("F", "ev_offense")] == 0.0


def test_shrunk_projection_falls_back_to_the_mean_for_noise():
    gar = league(lambda pid, sid: pid / 10 * (-1) ** (sid // 10000))
    rel = reliability(gar)
    project = shrunk_projector(rel)
    history = [r for sid in (20172018, 20182019, 20192020) for r in gar[sid] if r.player_id == 20]
    assert project(history, 20202021) == pytest.approx(rel.mean[("F", "ev_offense")])
