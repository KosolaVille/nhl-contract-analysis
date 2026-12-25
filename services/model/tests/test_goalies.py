import random
from datetime import date

import pytest
from nhl_model import goalies
from nhl_model.goalies import (
    DANGERS,
    GoalieSeason,
    Shrinkage,
    backtest,
    fit_shrinkage,
    fit_workload,
    gar_row,
    project_goalie,
    recent_toi,
    replacement_rates,
    season_sd,
    workload_error,
)
from nhl_model.pipeline import run_goalies
from nhl_model.valuation import Market

SEASONS = [y * 10000 + y + 1 for y in range(2014, 2026)]
CAPS = {y * 10000 + y + 1: (100e6, 1e6) for y in range(2014, 2031)}
SHARE = {"low_danger": 0.3, "medium_danger": 0.3, "high_danger": 0.4}


def season(pid, sid, team, xg_total, goals_by_danger, toi=180_000.0):
    xg = {d: xg_total * SHARE[d] for d in DANGERS}
    return GoalieSeason(pid, sid, team, toi, 50, xg, dict(goals_by_danger))


def even(pid, sid, team, xg_total, saved, toi=180_000.0):
    """Goals allowed = xG - saved, spread like the shots."""
    return season(
        pid, sid, team, xg_total, {d: xg_total * SHARE[d] - saved * SHARE[d] for d in DANGERS}, toi
    )


def simulated_league(talent_sd, seed=1):
    """32 teams x 3 goalies; each goalie's true GSAx per xG is fixed, goals are Poisson."""
    rng = random.Random(seed)
    goalies = [(t, g) for t in range(32) for g in range(3)]
    talent = {(t, g): rng.gauss(0.0, talent_sd) - (0.05 if g == 2 else 0.0) for t, g in goalies}
    out = {}
    for sid in SEASONS:
        rows = []
        for t, g in goalies:
            xg_total = (140, 80, 20)[g]
            goals = {}
            for d in DANGERS:
                mu = xg_total * SHARE[d] * (1 - talent[(t, g)])
                # Normal approximation to Poisson keeps the test fast and deterministic.
                goals[d] = max(0.0, rng.gauss(mu, mu**0.5))
            rows.append(
                season(t * 10 + g + 1, sid, f"T{t}", xg_total, goals, (3000, 1800, 500)[g] * 60.0)
            )
        out[sid] = rows
    return out


def test_gar_row_is_gsax_minus_replacement():
    s = even(1, 20242025, "AAA", 100.0, 10.0)
    r = gar_row(s, {d: -0.05 for d in DANGERS})
    assert r.position_group == "G"
    assert sum(r.components.values()) == pytest.approx(10.0)
    # A replacement goalie gives up 5 % more than expected: 5 goals on 100 xG.
    assert r.replacement == pytest.approx(-5.0)
    assert r.gar == pytest.approx(15.0)


def test_replacement_pool_is_goalies_outside_each_teams_top_two():
    rows = [
        even(1, 20242025, "AAA", 100.0, 10.0, toi=3000.0),
        even(2, 20242025, "AAA", 50.0, 0.0, toi=2000.0),
        even(3, 20242025, "AAA", 20.0, -2.0, toi=500.0),
    ]
    rates = replacement_rates({20242025: rows})
    assert all(v == pytest.approx(-0.1) for v in rates.values())


def test_projection_shrinks_toward_league_rate():
    # Season weights 0.5/0.3/0.2 make three equal seasons worth two of the heaviest one,
    # so a prior of 200 xG (split like the shots) balances them.
    k = {d: 200.0 * SHARE[d] for d in DANGERS}
    sh = Shrinkage(dict.fromkeys(DANGERS, 0.0), k, dict.fromkeys(DANGERS, 0.0))
    hist = [even(1, sid, "AAA", 100.0, 10.0) for sid in (20232024, 20242025, 20252026)]
    p = project_goalie(hist, 20262027, sh, sigma=1.0)
    # Equal evidence and prior: half of the observed 10 % survives.
    assert p.gar == pytest.approx(5.0, rel=1e-6)
    assert p.gar_low < p.gar < p.gar_high
    assert p.toi_sec == pytest.approx(180_000.0)
    assert project_goalie([], 20262027, sh, 1.0) is None


def test_projection_in_season_uses_this_seasons_shots():
    sh = Shrinkage(
        dict.fromkeys(DANGERS, 0.0), dict.fromkeys(DANGERS, 1.0), dict.fromkeys(DANGERS, 0.0)
    )
    hist = [even(1, 20252026, "AAA", 100.0, 0.0)]
    now = even(1, 20262027, "AAA", 50.0, 10.0, toi=90_000.0)
    p = project_goalie(hist, 20262027, sh, 1.0, now, 0.5)
    assert p.gar > 0
    assert p.realized_gar == pytest.approx(10.0)
    full = project_goalie(hist, 20262027, sh, 1.0)
    assert (p.gar_high - p.gar) < (full.gar_high - full.gar)  # half the season is known


def test_workload_error_is_the_miss_in_expected_goals_faced():
    seasons = {
        20232024: [even(1, 20232024, "AAA", 100.0, 0.0), even(2, 20232024, "AAA", 60.0, 0.0)],
        # One faced 30 more than projected, the other 40 fewer; the third has no history and
        # the fourth is projected for under 300 minutes.
        20242025: [
            even(1, 20242025, "AAA", 130.0, 0.0),
            even(2, 20242025, "AAA", 20.0, 0.0),
            even(3, 20242025, "AAA", 90.0, 0.0),
            even(4, 20242025, "AAA", 90.0, 0.0),
        ],
    }
    seasons[20232024].append(even(4, 20232024, "AAA", 5.0, 0.0, toi=9_000.0))
    assert workload_error(seasons, [20242025]) == pytest.approx(((30**2 + 40**2) / 2) ** 0.5)
    assert workload_error(seasons, [20232024]) == 0.0


def test_the_range_widens_with_workload_error_but_the_value_does_not_move():
    sh = Shrinkage(
        dict.fromkeys(DANGERS, 0.0), dict.fromkeys(DANGERS, 1.0), dict.fromkeys(DANGERS, -0.1)
    )
    hist = [even(1, 20252026, "AAA", 100.0, 10.0)]
    a = project_goalie(hist, 20262027, sh, 1.0)
    b = project_goalie(hist, 20262027, sh, 1.0, work_sd=40.0)
    assert (b.gar, b.toi_sec, b.components) == (a.gar, a.toi_sec, a.components)
    # 40 expected goals more or fewer, each worth his rate over replacement.
    sd = (100.0 + (a.gar / 100 * 40) ** 2) ** 0.5
    assert b.gar_high - b.gar == pytest.approx(1.645 * sd, abs=0.01)
    assert b.gar_high50 - b.gar == pytest.approx(0.674 * sd, abs=0.01)
    # In season both shrink with what is left; a finished season has no range.
    assert season_sd(20, 100, 1.0, 40, left=0.5) == pytest.approx((50 + 4**2) ** 0.5)
    assert season_sd(20, 100, 1.0, 40, left=0.0) == 0.0
    # A goalie at replacement level: how much he plays does not matter.
    assert season_sd(0.0, 100, 1.0, 40) == pytest.approx(10.0)


def moving_league(short=(), seed=2, last=2025):
    """32 teams x 3 goalies whose share of the team's 200 expected goals drifts toward a third
    each season, with noise: next = 1/6 + half of now. Seasons in short last half as long."""
    rng = random.Random(seed)
    share = {t * 10 + g + 1: (0.6, 0.3, 0.1)[g] for t in range(32) for g in range(3)}
    out = {}
    for y in range(2012, last + 1):
        sid = y * 10001 + 1
        size = 0.5 if sid in short else 1.0
        out[sid] = [
            even(pid, sid, f"T{pid // 10}", 200 * s * size, 0.0, toi=300_000 * s * size)
            for pid, s in share.items()
        ]
        moved = {p: max(0.02, 1 / 6 + s / 2 + rng.gauss(0, 0.05)) for p, s in share.items()}
        for t in range(32):  # a team's shots are shared out in full
            team = [t * 10 + g + 1 for g in range(3)]
            total = sum(moved[p] for p in team)
            share |= {p: moved[p] / total for p in team}
    return out


def test_workload_learns_how_busy_goalies_lose_work_and_others_gain_it():
    seasons = moving_league()
    work = fit_workload(seasons)
    assert work.coef[0] == pytest.approx(1 / 6, abs=0.04)
    assert work.coef[1] == pytest.approx(0.5, abs=0.08)
    sh = Shrinkage(*(dict.fromkeys(DANGERS, v) for v in (0.0, 1.0, -0.1)))
    for share, moves in ((0.7, -1), (0.1, 1)):
        hist = [even(999, s, "T1", 200 * share, 0.0, toi=300_000 * share) for s in sorted(seasons)]
        plain = project_goalie(hist, 20262027, sh, 1.0)
        p = project_goalie(hist, 20262027, sh, 1.0, work=work)
        assert (p.toi_sec - plain.toi_sec) * moves > 0
        assert (p.gar - plain.gar) * moves > 0
        # The same rate over replacement on more or fewer shots.
        assert p.gar / p.toi_sec == pytest.approx(plain.gar / plain.toi_sec, rel=1e-3)


def test_one_relief_appearance_does_not_make_a_backup():
    work = fit_workload(moving_league())
    sh = Shrinkage(*(dict.fromkeys(DANGERS, v) for v in (0.0, 1.0, -0.1)))

    def games(minutes):
        toi = minutes * 60.0
        h = [even(999, 20252026, "T1", toi / 1500, 0.0, toi=toi)]
        return project_goalie(h, 20262027, sh, 1.0, work=work).toi_sec / 3600

    assert games(10) < 1
    # No jump where the fit takes over in full (300 minutes).
    assert games(299) == pytest.approx(games(301), rel=0.02)
    assert games(10) < games(100) < games(299)
    empty = [even(999, 20252026, "T1", 0.0, 0.0, toi=30.0)]
    assert project_goalie(empty, 20262027, sh, 1.0, work=work).toi_sec == 30


def test_run_goalies_values_and_prices_on_the_fitted_workload():
    seasons = moving_league()
    for sid, rows in seasons.items():
        rows.append(even(999, sid, "T1", 4.0, 0.0, toi=9_000.0))  # hardly plays
        # Goalies outside the top two concede more, so work is worth something.
        seasons[sid] = [
            r
            if r.toi_sec > 60_000
            else even(r.player_id, sid, r.team, x := sum(r.xg.values()), -0.2 * x, r.toi_sec)
            for r in rows
        ]
    ids = {r.player_id for r in seasons[20252026]}
    # Pay follows last season's work, so a goalie price can be fitted.
    paid = {r.player_id: 1e6 + 5 * r.toi_sec for r in seasons[20242025]}
    contracts = [contract(pid, paid[pid]) for pid in sorted(ids)]
    r = run_goalies(seasons, contracts, ids, CAPS, 20262027, Market(0.01, 0.0, 100))
    assert r.workload == fit_workload(seasons)
    # He is valued but not in the price fit: too little ice time behind him, whatever is
    # projected.
    assert r.market_source == "goalies"
    assert (len(r.valued), r.market.n) == (97, 96)
    for c, p, _ in r.valued:
        hist = [x for rows in seasons.values() for x in rows if x.player_id == c["player_id"]]
        used = goalies._used(hist, 20262027)
        assert p.toi_sec == pytest.approx(r.workload.project(used, 20262027)[1], abs=0.1)


def test_a_shortened_season_is_not_read_as_less_work():
    short = 20242025
    whole, cut = fit_workload(moving_league()), fit_workload(moving_league(short={short}))
    assert cut.coef == pytest.approx(whole.coef, abs=1e-6)
    used = [(0.5, even(1, short, "T0", 50.0, 0.0))]  # half of a 100-xG team
    assert cut.share(used, 20252026) == pytest.approx(cut.coef[0] + cut.coef[1] / 2)
    # He is projected for a full season although the last one was short.
    assert cut.full_season(20252026) == pytest.approx((200, 300_000), rel=1e-6)


def test_workload_needs_the_three_seasons_before_and_enough_goalies():
    seasons = moving_league()
    first = dict(sorted(seasons.items())[:3])
    assert fit_workload(first) is None and fit_workload({}) is None
    few = {s: [r for r in rows if r.player_id < 20] for s, rows in seasons.items() if s < 20182019}
    assert fit_workload(few) is None


def test_goalies_who_did_not_play_do_not_pull_the_workload_down():
    seasons = moving_league()
    gone = {s: [r for r in rows if s < 20252026 or r.player_id > 20] for s, rows in seasons.items()}
    assert fit_workload(gone).coef == pytest.approx(fit_workload(seasons).coef, abs=0.03)


def test_workload_error_never_sees_the_season_it_judges(monkeypatch):
    seen = []
    real = goalies.fit_workload
    monkeypatch.setattr(goalies, "fit_workload", lambda s: seen.append(max(s)) or real(s))
    err = workload_error(moving_league(), [20232024, 20242025])
    assert seen == [20222023, 20232024]
    assert 5 < err < 15  # a share noise of 0.05 on 200 expected goals


def test_recent_toi_is_what_he_played_not_what_is_projected():
    hist = [even(1, 20252026, "T0", 5.0, 0.0, toi=9_000.0)]
    assert recent_toi(hist, 20262027) == 9_000
    now = even(1, 20262027, "T0", 5.0, 0.0, toi=9_000.0)
    assert recent_toi(hist, 20262027, now, 0.5) == pytest.approx(13_500)
    assert recent_toi([], 20262027, now, 0.5) == 18_000
    assert recent_toi([], 20262027) == 0


def test_backtest_passes_with_real_talent_and_fails_without():
    assert backtest(simulated_league(0.04)).passed
    flat = backtest(simulated_league(0.0))
    assert not flat.passed or flat.k_mult == max(flat.grid)


def test_fit_shrinkage_finds_little_talent_in_noise():
    noisy = fit_shrinkage(simulated_league(0.0, seed=3))
    real = fit_shrinkage(simulated_league(0.05, seed=3))
    for d in DANGERS:
        assert real.k[d] < noisy.k[d]


def contract(pid, cap_hit, status="UFA", start=20252026, length=3, signed=date(2025, 7, 1)):
    return {
        "contract_id": pid,
        "player_id": pid,
        "signing_date": signed,
        "start_season": start,
        "length_years": length,
        "cap_hit": cap_hit,
        "signing_status": status,
    }


def test_run_goalies_values_contracts_and_falls_back_to_forward_price():
    seasons = simulated_league(0.04)
    starters = [t * 10 + 1 for t in range(32)]
    contracts = [contract(pid, 5e6) for pid in starters[:5]]
    contracts.append(contract(999, 2e6))  # a goalie with no seasons: skipped
    fallback = Market(0.01, 0.0, 100)
    r = run_goalies(seasons, contracts, set(starters) | {999}, CAPS, 20262027, fallback)
    assert r.market_source == "forwards"  # 5 deals are too few for a goalie price
    assert r.skipped == 1
    assert len(r.valued) == 5
    c, p, v = r.valued[0]
    assert p.position_group == "G"
    assert set(p.components) == set(DANGERS)
    assert v.value == pytest.approx(max(1e6, 1e6 + 0.01 * 100e6 * p.gar), abs=1)
    assert v.category in {"Bargain", "Good value", "Fair", "Overpay", "Dead money"}
    # Whole contract: 2025-26 played, 2026-27 and 2027-28 projected.
    assert len(r.contract_view) == 5
    assert all(w.seasons == 3 for _, w, _ in r.contract_view)
    # Contract so far: 2025-26 was played under it.
    assert len(r.to_date_view) == 5


def test_run_goalies_widens_every_projected_range_with_workload_error(monkeypatch):
    seasons = simulated_league(0.04)
    starters = [t * 10 + 1 for t in range(32)]
    # Signed from 2026-27 for three years, so this season and later ones are projected.
    contracts = [contract(pid, 5e6, start=20262027) for pid in starters]

    def run(work_sd):
        monkeypatch.setattr(goalies, "workload_error", lambda *_: work_sd)
        return run_goalies(seasons, contracts, set(starters), CAPS, 20262027, Market(0.01, 0, 100))

    narrow, wide = run(0.0), run(60.0)
    assert [v.value for *_, v in wide.valued] == [v.value for *_, v in narrow.valued]
    assert [w.valuation.value for _, w, _ in wide.contract_view] == [
        w.valuation.value for _, w, _ in narrow.contract_view
    ]
    a, b = (
        max(r.valued, key=lambda x: abs(x[1].gar))[1] for r in (narrow, wide)
    )  # far from replacement, where workload matters most
    this_year = [((p.gar_high - p.gar) / 1.645) for p in (a, b)]
    assert this_year[1] > 1.02 * this_year[0]
    later = []
    for r in (narrow, wide):
        w = next(w for c, w, _ in r.contract_view if c["player_id"] == a.player_id)
        sd = next(
            (p.gar_high - p.gar) / 1.645 for _, p, _ in r.valued if p.player_id == a.player_id
        )
        later.append(3 * w.gar_sd - sd)  # the two seasons after this one
    assert later[1] > 1.02 * later[0]
