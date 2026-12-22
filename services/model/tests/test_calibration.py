"""Calibration on simulated leagues where the right answer is known."""

import random
from datetime import date

import pytest
from nhl_model import calibration
from nhl_model.calibration import SHORT_SEASONS, interval_coverage, price_test, report
from nhl_model.gar import COMPONENTS, GarRow
from nhl_model.valuation import project

SEASONS = [y * 10000 + y + 1 for y in range(2015, 2026)]
CAPS = {s: (90e6, 0.8e6) for s in [*SEASONS, 20262027]}
HOURS = 20.0


def _row(player: int, season: int, gar: float, pos: str = "F", hours: float = HOURS) -> GarRow:
    comps = dict.fromkeys(COMPONENTS, 0.0) | {"ev_offense": gar}
    return GarRow(player, season, "AAA", pos, hours * 3600, comps, gar, 0.0, gar)


def league(noise: float = 2.0, late_noise: float | None = None, toi_noise: float = 0.0):
    """200 players with a steady talent plus normal noise; late_noise from 2022-23 on."""
    rng = random.Random(7)
    talent = {p: rng.gauss(6, 4) for p in range(200)}
    out = {}
    for s in SEASONS:
        sd = late_noise if late_noise and s >= 20222023 else noise
        rows = []
        for p, t in talent.items():
            hours = max(9.0, rng.gauss(HOURS, toi_noise)) if toi_noise else HOURS
            gar = rng.gauss(t, sd) * hours / HOURS
            rows.append(_row(p, s, gar, "D" if p % 3 == 0 else "F", hours))
        out[s] = rows
    return out


def deals(gar, price: float = 0.006, first: int = 2019, status: str = "UFA"):
    """Every season 60 players sign for exactly price x their last season's GAR."""
    out = []
    for i, y in enumerate(range(first, 2026)):
        s = y * 10000 + y + 1
        last = {r.player_id: r.gar for r in gar[s - 10001]}
        for p in range(i * 20, i * 20 + 60):
            pid = p % 200
            out.append(
                {
                    "contract_id": len(out),
                    "player_id": pid,
                    "signing_date": date(y, 7, 1),
                    "start_season": s,
                    "cap_hit": 0.8e6 + max(price * last[pid], 0) * 90e6,
                    "signing_status": status,
                }
            )
    return out


def test_ranges_hold_when_the_noise_is_steady():
    t = interval_coverage(league())
    # Widths come from 2018-19 on, as in production, so the first test is 2019-20.
    assert t.seasons == SEASONS[4:]
    assert t.rate["all"].n == 200 * 7
    assert t.rate["all"].within90 == pytest.approx(0.90, abs=0.03)
    assert t.rate["all"].within50 == pytest.approx(0.50, abs=0.05)
    # Same ice time every season: the total says the same as the rate.
    assert t.total["all"].within90 == pytest.approx(t.rate["all"].within90)


def test_a_range_that_is_too_narrow_is_caught():
    t = interval_coverage(league(noise=1.0, late_noise=4.0))
    assert t.by_season[20222023].within90 < 0.75
    assert t.by_season[20212022].within90 > 0.85


def test_ice_time_error_shows_in_the_total_only():
    t = interval_coverage(league(noise=0.5, toi_noise=5.0))
    assert t.total["all"].within90 < t.rate["all"].within90 - 0.05


def test_misses_are_split_into_under_and_over():
    gar = league()
    # Everyone collapses in the last season: every miss is under the range.
    gar[20252026] = [_row(r.player_id, 20252026, -50.0, r.position_group) for r in gar[20252026]]
    last = interval_coverage(gar).by_season[20252026]
    assert last.within90 == 0 and last.below90 == 1
    steady = interval_coverage(league()).total["all"]
    assert steady.below90 == pytest.approx((1 - steady.within90) / 2, abs=0.02)


def test_dollars_read_results_under_replacement_as_the_minimum():
    gar = league()
    # A bad player who turns out even worse: outside in GAR, still the minimum in dollars.
    for s in SEASONS:
        gar[s] = [_row(p, s, -5.0 if s < 20252026 else -40.0) for p in range(200)]
    t = interval_coverage(gar)
    assert t.by_season[20252026].within90 == 0
    assert t.shown["all"].within90 == 1.0


def test_coverage_of_a_season_does_not_depend_on_later_seasons():
    gar = league()
    short = {s: rows for s, rows in gar.items() if s <= 20202021}
    full, cut = interval_coverage(gar), interval_coverage(short)
    assert cut.by_season == {s: c for s, c in full.by_season.items() if s <= 20202021}


def test_the_width_for_a_season_does_not_see_its_results(monkeypatch):
    def widths(gar):
        seen = {}

        def spy(h, target, rel, sigma, *a, **k):
            seen[target, h[-1].position_group] = sigma
            return project(h, target, rel, sigma, *a, **k)

        monkeypatch.setattr(calibration, "project", spy)
        interval_coverage(gar)
        return seen

    gar = league()
    wild = gar | {
        20232024: [_row(r.player_id, 20232024, r.gar * 9, r.position_group) for r in gar[20232024]]
    }
    a, b = widths(gar), widths(wild)
    assert {k: v for k, v in a.items() if k[0] <= 20232024} == {
        k: v for k, v in b.items() if k[0] <= 20232024
    }
    assert a[20242025, "F"] != b[20242025, "F"]


def test_shortened_seasons_are_left_out_of_the_full_season_figure():
    t = interval_coverage(league())
    n = sum(c.n for s, c in t.shown_by_season.items() if s not in SHORT_SEASONS)
    assert t.shown_full.n == n == t.shown["all"].n - 400


def test_too_few_seasons_gives_an_empty_test_and_a_readable_report():
    gar = {s: rows for s, rows in league().items() if s <= 20172018}
    t = interval_coverage(gar)
    assert t.seasons == [] and t.rate == {} and t.total == {}
    text = report(t, price_test(gar, [], CAPS))
    assert "not enough complete seasons" in text and "not enough earlier deals" in text


def test_prices_beat_the_baseline_when_pay_follows_play():
    gar = league(noise=0.5)
    t = price_test(gar, deals(gar), CAPS)
    assert t.overall.better and t.overall.mae < 0.5 * t.overall.mae_baseline
    assert set(t.by_group) == {"F UFA", "D UFA"}
    # The first signing seasons only build up the earlier deals.
    assert min(t.by_season) > 20192020


def test_prices_do_not_beat_the_baseline_when_pay_is_random():
    gar = league()
    rng = random.Random(3)
    contracts = [c | {"cap_hit": rng.uniform(1e6, 9e6)} for c in deals(gar)]
    assert not price_test(gar, contracts, CAPS).overall.better


def test_a_deal_is_priced_from_earlier_signings_only():
    gar = league()
    contracts = deals(gar)
    before = price_test(gar, contracts, CAPS)
    # Doubling the last season's pay must not move the earlier seasons' scores.
    changed = [
        c | {"cap_hit": c["cap_hit"] * 2} if c["start_season"] == 20252026 else c for c in contracts
    ]
    after = price_test(gar, changed, CAPS)
    drop = lambda t: {s: x for s, x in t.by_season.items() if s != 20252026}  # noqa: E731
    assert drop(before) == drop(after)
    assert before.by_season[20252026] != after.by_season[20252026]


def test_prices_do_not_see_play_from_the_signing_season_on():
    gar = league()
    contracts = deals(gar)  # pay is fixed here, only later play changes below
    s = 20242025
    later = {
        t: [_row(r.player_id, t, -r.gar * 5, r.position_group) for r in rows] if t >= s else rows
        for t, rows in gar.items()
    }
    a, b = price_test(gar, contracts, CAPS), price_test(later, contracts, CAPS)
    assert {t: x for t, x in a.by_season.items() if t <= s} == {
        t: x for t, x in b.by_season.items() if t <= s
    }
    assert a.by_season[20252026] != b.by_season[20252026]


def test_the_model_price_includes_what_rfas_sign_for_less():
    gar = league(noise=0.1)
    contracts = [
        c | {"signing_status": "RFA", "cap_hit": c["cap_hit"] - 0.02 * 90e6} if i % 2 else c
        for i, c in enumerate(deals(gar, price=0.01))
        if c["cap_hit"] > 0.8e6 + 0.021 * 90e6
    ]
    t = price_test(gar, contracts, CAPS)
    assert t.by_group["F RFA"].mae < 0.005 and t.by_group["F UFA"].mae < 0.005


def test_the_baseline_compares_rfas_with_rfas():
    gar = league()
    contracts = [
        c | ({"signing_status": "RFA", "cap_hit": 2e6} if i % 2 else {"cap_hit": 5e6})
        for i, c in enumerate(deals(gar))
    ]
    t = price_test(gar, contracts, CAPS)
    assert {"F RFA", "F UFA", "D RFA", "D UFA"} == set(t.by_group)
    assert all(x.mae_baseline == pytest.approx(0) for x in t.by_group.values())


def test_undated_deals_are_left_out_and_counted():
    gar = league()
    contracts = deals(gar)
    undated = [c | {"signing_date": None} for c in contracts[:5]]
    assert price_test(gar, undated + contracts[5:], CAPS).undated == 5
    assert price_test(gar, contracts + undated, CAPS).overall == (
        price_test(gar, contracts, CAPS).overall
    )


def test_entry_level_deals_and_unknown_caps_are_left_out():
    gar = league()
    assert price_test(gar, deals(gar, status="ELC"), CAPS).overall is None
    assert price_test(gar, deals(gar), {}).overall is None


def test_report_shows_shares_and_dollars():
    gar = league(noise=0.5)
    text = report(interval_coverage(gar), price_test(gar, deals(gar), CAPS), 100e6)
    assert "90 % range held" in text and "M$" in text and "2025-26" in text
