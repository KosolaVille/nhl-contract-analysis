"""Calibration on simulated leagues where the right answer is known."""

import random
from datetime import date

import pytest
from nhl_model.calibration import interval_coverage, price_test, report
from nhl_model.gar import COMPONENTS, GarRow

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
    assert t.seasons == SEASONS[3:]
    assert t.rate["all"].n == 200 * 8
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


def test_entry_level_deals_and_unknown_caps_are_left_out():
    gar = league()
    assert price_test(gar, deals(gar, status="ELC"), CAPS).overall is None
    assert price_test(gar, deals(gar), {}).overall is None


def test_report_shows_shares_and_dollars():
    gar = league(noise=0.5)
    text = report(interval_coverage(gar), price_test(gar, deals(gar), CAPS), 100e6)
    assert "90 % range held" in text and "M$" in text and "2025-26" in text
