"""Goalie calibration on simulated leagues where the right answer is known."""

import random
from datetime import date

import pytest
from nhl_model import goalie_calibration
from nhl_model.goalie_calibration import interval_coverage, price_test, report
from nhl_model.goalies import DANGERS, GoalieSeason, project_goalie

SEASONS = [y * 10000 + y + 1 for y in range(2012, 2026)]
CAPS = {s: (90e6, 0.8e6) for s in [*SEASONS, 20262027]}
SHARE = {"low_danger": 0.3, "medium_danger": 0.3, "high_danger": 0.4}
STARTERS = [t * 10 + 1 for t in range(32)]


def row(pid, sid, xg, saved_rate, toi=None):
    """saved_rate: goals saved per expected goal faced, one for all dangers or one for each."""
    rates = saved_rate if isinstance(saved_rate, dict) else dict.fromkeys(DANGERS, saved_rate)
    faced = {d: xg * SHARE[d] for d in DANGERS}
    goals = {d: x * (1 - rates[d]) for d, x in faced.items()}
    return GoalieSeason(pid, sid, f"T{pid // 10}", toi or xg * 1300.0, 50, faced, goals)


def league(noise=1.0, late_noise=None, work_sd=0.0, talent_sd=0.06, seed=5):
    """32 teams x 3 goalies with a fixed talent. A season's goals saved have sd
    noise * sqrt(expected goals faced), 1 being chance alone; late_noise from 2022-23 on; work_sd moves the workload."""
    rng = random.Random(seed)
    talent = {t * 10 + g: rng.gauss(0, talent_sd) for t in range(32) for g in (1, 2, 3)}
    out = {}
    for s in SEASONS:
        sd = late_noise if late_noise and s >= 20222023 else noise
        out[s] = []
        for pid, t in talent.items():
            xg = {1: 140, 2: 80, 3: 25}[pid % 10] * max(0.2, rng.gauss(1, work_sd))
            out[s].append(
                row(pid, s, xg, {d: rng.gauss(t, sd / (xg * SHARE[d]) ** 0.5) for d in DANGERS})
            )
    return out


def deals(seasons, pay, status="UFA"):
    """Every signing season from 2017 the same 32 starters sign for pay(player, season)."""
    return [
        {
            "contract_id": pid * 100 + s % 100,
            "player_id": pid,
            "signing_date": date(s // 10000, 7, 1),
            "start_season": s,
            "cap_hit": pay(pid, s),
            "signing_status": status,
        }
        for s in SEASONS[5:]
        for pid in STARTERS
    ]


def paid_for_play(seasons):
    last = {(r.player_id, s): r for s, rows in seasons.items() for r in rows}

    def pay(pid, s):
        r = last[pid, s - 10001]
        return 3e6 + 25e6 * max(0.0, sum(r.gsax(d) for d in DANGERS) / sum(r.xg.values()))

    return pay


def test_ranges_hold_when_the_noise_is_steady():
    t = interval_coverage(league())
    assert t.seasons == SEASONS[3:]  # three seasons before the first one tested
    assert t.rate["all"].n == t.rate["starter"].n + t.rate["backup"].n
    assert t.rate["all"].within90 == pytest.approx(0.90, abs=0.03)
    assert t.rate["all"].within50 == pytest.approx(0.50, abs=0.05)
    # The same workload every season: the total says the same as the rate.
    assert t.total["all"].within90 == pytest.approx(t.rate["all"].within90, abs=0.01)


def test_a_range_that_is_too_narrow_is_caught():
    t = interval_coverage(league(late_noise=4.0))
    assert t.by_season[20222023].within90 < 0.75
    assert t.by_season[20212022].within90 > 0.8


def test_workload_error_shows_in_the_total_only():
    # Good goalies against a poor replacement level: more shots mean more GAR.
    seasons = league(noise=0.3, work_sd=0.5)
    for s in seasons:
        seasons[s] = [
            row(r.player_id, s, sum(r.xg.values()), -0.5) if r.player_id % 10 == 3 else r
            for r in seasons[s]
        ]
    t = interval_coverage(seasons)
    assert t.total["starter"].within90 < t.rate["starter"].within90 - 0.1


def test_misses_are_split_into_under_and_over():
    seasons = league()
    s = SEASONS[-1]
    seasons[s] = [row(r.player_id, s, sum(r.xg.values()), -3.0) for r in seasons[s]]
    t = interval_coverage(seasons)
    assert t.by_season[s].within90 == 0 and t.by_season[s].below90 == 1
    assert t.bias["all"] > 0


def test_a_season_is_judged_without_seeing_it_or_later_ones(monkeypatch):
    def fits(seasons):
        seen = {}

        def spy(h, target, sh, sigma):
            seen[target] = (sh, sigma)
            return project_goalie(h, target, sh, sigma)

        monkeypatch.setattr(goalie_calibration, "project_goalie", spy)
        return interval_coverage(seasons), seen

    seasons = league()
    s = 20222023
    wild = seasons | {
        s: [row(r.player_id, s, sum(r.xg.values()), r.player_id % 7 - 3) for r in seasons[s]]
    }
    (a, fit_a), (b, fit_b) = fits(seasons), fits(wild)
    assert {t: f for t, f in fit_a.items() if t <= s} == {t: f for t, f in fit_b.items() if t <= s}
    assert fit_a[20232024] != fit_b[20232024]
    assert {t: c for t, c in a.by_season.items() if t < s} == {
        t: c for t, c in b.by_season.items() if t < s
    }


def test_skill_is_high_with_real_talent_and_absent_without():
    assert interval_coverage(league(talent_sd=0.3)).skill > 0.8
    assert abs(interval_coverage(league(talent_sd=0.0)).skill) < 0.15


def test_dollars_read_results_under_replacement_as_the_minimum():
    seasons = league()
    s = SEASONS[-1]
    seasons[s] = [row(r.player_id, s, sum(r.xg.values()), -3.0) for r in seasons[s]]
    t = interval_coverage(seasons)
    # A projection whose range reaches the minimum still holds a collapse in dollars.
    assert t.shown_by_season[s].within90 > t.by_season[s].within90 == 0


def test_prices_beat_the_baseline_when_pay_follows_play():
    seasons = league(talent_sd=0.3)
    t = price_test(seasons, deals(seasons, paid_for_play(seasons)), set(STARTERS), CAPS)
    assert t.overall.better
    assert t.unpriced == 32  # the first signing season has no earlier deals


def test_prices_do_not_beat_the_baseline_when_pay_is_random():
    seasons = league()
    rng = random.Random(3)
    contracts = deals(seasons, lambda pid, s: rng.uniform(1e6, 9e6))
    assert not price_test(seasons, contracts, set(STARTERS), CAPS).overall.better


def test_a_deal_is_priced_from_earlier_signings_and_seasons_only():
    seasons = league()
    contracts = deals(seasons, paid_for_play(seasons))
    s = 20222023
    later_play = {
        t: [row(r.player_id, t, sum(r.xg.values()), 0.5) for r in rows] if t >= s else rows
        for t, rows in seasons.items()
    }
    later_pay = [
        c | {"cap_hit": 2 * c["cap_hit"]} if c["start_season"] > s else c for c in contracts
    ]
    a = price_test(seasons, contracts, set(STARTERS), CAPS).by_season
    for play, pay in ((later_play, contracts), (seasons, later_pay)):
        b = price_test(play, pay, set(STARTERS), CAPS).by_season
        assert {t: x for t, x in a.items() if t <= s} == {t: x for t, x in b.items() if t <= s}
        assert a[20242025] != b[20242025]


def test_only_dated_goalie_deals_are_priced():
    seasons = league()
    contracts = deals(seasons, paid_for_play(seasons))
    goalies = set(STARTERS)
    base = price_test(seasons, contracts, goalies, CAPS)
    skater = contracts[0] | {"player_id": 5000}
    undated = contracts[0] | {"signing_date": None}
    elc = contracts[0] | {"signing_status": "ELC"}
    t = price_test(seasons, [*contracts, skater, undated, elc], goalies, CAPS)
    assert t.overall == base.overall and t.undated == 1


def test_too_little_data_gives_a_readable_report():
    text = report(interval_coverage({}), price_test({}, [], set(), CAPS))
    assert "not enough complete goalie seasons" in text
    assert "not enough earlier goalie deals" in text


def test_report_shows_shares_and_dollars():
    seasons = league()
    prices = price_test(seasons, deals(seasons, paid_for_play(seasons)), set(STARTERS), CAPS)
    text = report(interval_coverage(seasons), prices, 100e6)
    assert "90 % range held" in text and "M$" in text and "2025-26" in text
