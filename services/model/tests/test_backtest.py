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


def _noise(pid, sid):
    import random

    return random.Random(pid * 100_000 + sid).uniform(-3, 3)


def test_toi_prior_pulls_toward_the_line_for_ice_time():
    from nhl_model.backtest import toi_prior_projector

    # Players with more ice time are better; ev_offense is pure noise season to season.
    gar = {
        sid: [
            row(pid, sid, pid / 10 + _noise(pid, sid), toi=36_000.0 + 3600 * pid)
            for pid in range(1, 21)
        ]
        for sid in SEASONS
    }
    rel = reliability(gar)
    plain, prior = shrunk_projector(rel), toi_prior_projector(rel, gar)
    assert compare(plain, prior, gar).passed


def test_measured_with_reads_the_alternative_history():
    from nhl_model.backtest import measured_with

    base = league(lambda pid, sid: 1.0)
    alt = league(lambda pid, sid: 2.0)
    project = measured_with(alt, lambda g: naive_projector)
    history = [r for sid in (20172018, 20182019, 20192020) for r in base[sid] if r.player_id == 1]
    assert project(history, 20202021) == pytest.approx(2.0)


def test_impact_is_on_ice_goal_difference_against_the_team_without_him():
    from nhl_model.backtest import season_impact
    from nhl_model.gar import SkaterSeason

    def sk(pid, gf, ga):
        return SkaterSeason(pid, 20242025, "AAA", "F", 3600.0, {}, on_gf=gf, on_ga=ga)

    # Ten skaters, one hour each -> the team played 2 h; player 1 was +3, the rest even.
    rows = [sk(1, 4, 1)] + [sk(i, 2, 2) for i in range(2, 11)]
    imp = season_impact(rows)
    team_gf, team_ga = (4 + 18) / 5, (1 + 18) / 5
    off = ((team_gf - 4) - (team_ga - 1)) / 1.0  # 1 h without him
    assert imp[1][0] == pytest.approx(3 - off)


def test_impact_comparison_prefers_the_projection_that_foresees_real_goals():
    from nhl_model.backtest import compare_impact

    gar = {}
    impact = {}
    for t in range(2015, 2027):
        sid = t * 10000 + t + 1
        gar[sid] = [row(pid, sid, rate=pid / 10) for pid in range(1, 11)]
        impact[sid] = {pid: (pid / 10, 36_000.0) for pid in range(1, 11)}
    good = lambda h, t: h[-1].gar_per_60  # noqa: E731
    bad = lambda h, t: -h[-1].gar_per_60  # noqa: E731
    res = compare_impact(bad, good, gar, impact)
    assert res.passed and res.wins == 8


def test_blended_reliability_trusts_a_steady_three_season_rate_more():
    import random

    from nhl_model.backtest import reliability_blended

    rng = random.Random(7)
    true = {pid: rng.gauss(0, 0.1) for pid in range(1, 81)}
    gar = {
        sid: [row(pid, sid, true[pid] + rng.gauss(0, 0.1)) for pid in true]
        for sid in [y * 10000 + y + 1 for y in range(2012, 2026)]
    }
    one = reliability(gar).weight[("F", "ev_offense")]
    three = reliability_blended(gar).weight[("F", "ev_offense")]
    assert 0.3 < one < 0.7  # half the season-to-season spread is noise
    assert three > one  # the three-season blend carries over better


def test_rate_noise_recovers_the_sample_noise():
    import random

    from nhl_model.backtest import rate_noise
    from nhl_model.gar import GarRow

    # True rate 0.5 per 60 for everyone; each season's rate has noise k/sqrt(hours), k=2.
    rnd = random.Random(7)
    gar = {}
    for y in range(2015, 2025):
        sid = y * 10000 + y + 1
        rows = []
        for pid in range(400):
            hours = rnd.choice([5.0, 10.0, 20.0])
            rate = 0.5 + rnd.gauss(0, 2.0 / hours**0.5)
            g = rate * hours
            rows.append(GarRow(pid, sid, "AAA", "D", hours * 3600, {}, g, 0.0, g))
        gar[sid] = rows
    assert rate_noise(gar)["D"] == pytest.approx(2.0, rel=0.1)


def test_rate_noise_leaves_out_thin_or_flat_positions():
    from nhl_model.backtest import rate_noise
    from nhl_model.gar import GarRow

    def row(pid, sid, hours, rate, pos):
        return GarRow(pid, sid, "AAA", pos, hours * 3600, {}, rate * hours, 0.0, rate * hours)

    a, b, c = 20232024, 20242025, 20252026
    # F: 20 steady players (no noise -> slope 0); D: 3 players (too few pairs).
    gar = {
        a: [row(i, a, 5 + i, 1.0, "F") for i in range(20)] + [row(99, a, 10, 1.0, "D")],
        b: [row(i, b, 10 + i, 1.0, "F") for i in range(20)] + [row(99, b, 10, 3.0, "D")],
        # A gap (no 2024-25 row) pairs nothing for player 50.
        c: [row(50, c, 10, 9.0, "F")],
    }
    gar[a].append(row(50, a, 10, 0.0, "F"))
    assert rate_noise(gar) == {}
