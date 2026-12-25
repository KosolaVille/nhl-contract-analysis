"""Goalie next contract on a simulated league: fading workload and level, terms, deals."""

import math
import random
from datetime import date

import pytest
from nhl_model import goalie_next as gn
from nhl_model import goalie_study
from nhl_model.goalie_report import report
from nhl_model.goalies import GoalieSeason, fit_shrinkage
from nhl_model.pipeline import run_goalies
from nhl_model.valuation import Market

LAST = 2025


def _sid(y):
    return y * 10000 + y + 1


def _league(first=2008, retire=True, seed=3):
    """32 teams with a starter (110 xG) and a backup (50 xG); jobs are lost after 33."""
    rng = random.Random(seed)
    births, talent, seasons, nxt = {}, {}, {}, 1
    slots = {}
    for y in range(first, LAST + 1):
        rows = []
        for team in range(32):
            for job, xg in (("starter", 110.0), ("backup", 50.0)):
                pid = slots.get((team, job))
                old = pid is not None and y - births[pid].year >= 33
                if pid is None or (retire and old and rng.random() < 0.4):
                    pid, nxt = nxt, nxt + 1
                    births[pid] = date(y - rng.randint(22, 31), 5, 1)
                    talent[pid] = rng.gauss(0.06 if job == "starter" else 0.0, 0.05)
                    slots[(team, job)] = pid
                mix = {"low_danger": xg / 4, "medium_danger": xg / 4, "high_danger": xg / 2}
                lam = {d: x * (1 - talent[pid]) for d, x in mix.items()}
                goals = {d: max(0.0, rng.gauss(v, math.sqrt(v))) for d, v in lam.items()}
                rows.append(
                    GoalieSeason(
                        pid,
                        _sid(y),
                        f"T{team}",
                        xg * 1200,
                        int(xg / 2.8),
                        mix,
                        goals,
                    )
                )
        seasons[_sid(y)] = rows
    return seasons, births


@pytest.fixture(scope="module")
def league():
    return _league()


def _age(births):
    return lambda pid, sid: sid // 10000 - births[pid].year


@pytest.fixture(scope="module")
def rows(league):
    seasons, births = league
    return gn.outcomes(seasons, _age(births), gn.prior_before(seasons), sorted(seasons)[3:])


def test_gone_goalies_count_as_zero_workload(rows):
    fade = gn.fit_fade(rows)
    young, old = (0, 27), (33, 99)
    assert fade.kept[("starter", young, 0)][0] == pytest.approx(1.0, abs=0.02)
    # From 33 on, 40 % a year lose the job: about 0.6 left after one season, 0.6^3 after 3.
    assert fade.kept[("starter", old, 0)][0] == pytest.approx(0.6, abs=0.12)
    assert fade.kept[("starter", old, 2)][0] == pytest.approx(0.6**3, abs=0.1)


def test_slopes_never_rise(rows):
    s = gn.fit_fade(rows).slope
    assert all(s[h + 1] <= s[h] for h in range(len(s) - 1))
    assert s[0] > 0.5  # lasting talent in the simulation


def test_fade_beats_flat_when_old_goalies_lose_the_job(rows):
    tests = {(t.role, t.years): t for t in gn.test_fade(rows, 160.0, _sid(2014))}
    t = tests[("starter", 4)]
    assert t.mae_fade < t.mae_flat
    assert abs(t.bias_fade) < 1.0  # goals a year, on about 110 faced


def test_fade_test_uses_no_later_outcomes(rows):
    """Spoiling the outcomes from 2020 on must not move a test that ends before 2020."""
    from dataclasses import replace

    def spoil(o):
        late = o.target + o.h * 10001 >= _sid(2020)
        return replace(o, share=5.0, edge=-3.0) if late else o

    def season_errors(rs):
        # Only targets whose fade is fitted before 2020 and only outcomes before 2020.
        keep = [o for o in rs if o.target < _sid(2019) or o.target + o.h * 10001 >= _sid(2020)]
        return gn.test_fade(keep, 160.0, _sid(2014), last_outcome=_sid(2019))

    assert season_errors(rows) == season_errors([spoil(o) for o in rows])


def test_centred_seasons_have_an_average_league(league):
    seasons, _ = league
    for rs in gn.centred(seasons).values():
        assert sum(r.gsax("high_danger") for r in rs) == pytest.approx(0, abs=1e-6)


def test_worthless_goalie_gets_one_year(rows):
    path = [(_sid(2027 + i), 113.5e6, 850_000.0) for i in range(8)]
    w = gn.worth(_level(edge=-0.2), 25.0, gn.fit_fade(rows), 160.0, path, Market(0.004, 0, 50))
    assert w.gar[0] < 0 and w.best_term == 1


def _level(share=0.65, edge=0.05):
    return gn.Level(1, share, edge, edge * 3, 0.03, 300.0)


def test_older_goalie_gets_a_shorter_deal_worth_less(rows):
    fade = gn.fit_fade(rows)
    path = [(_sid(2027 + i), 113.5e6 * 1.05**i, 850_000.0) for i in range(8)]
    m = Market(0.004, 0.0, 50)
    young = gn.worth(_level(), 25.0, fade, 160.0, path, m)
    old = gn.worth(_level(), 34.0, fade, 160.0, path, m)
    assert old.best_term < young.best_term
    assert old.best_term <= 3  # ends by the season he is 37
    assert old.aav[4] < young.aav[4]
    assert min(old.value) >= 850_000


def test_better_goalies_keep_more_work_when_jobs_follow_talent():
    rng = random.Random(2)
    obs = []
    for i in range(600):
        edge = rng.gauss(0, 0.03)
        kept = max(0.0, 1 + 10 * edge + rng.gauss(0, 0.2))
        lv = gn.Level(i, 0.6, edge, edge, 0.03, 200.0)
        obs.append(gn.Outcome(_sid(2015), 0, 28.0, lv, 0.6 * kept, edge))
    fade = gn.fit_fade(obs)
    assert fade.push[0] == pytest.approx(10, abs=1.5)
    good, bad = (fade.share_kept(gn.Level(1, 0.6, e, e, 0.03, 1), 28.0, 0) for e in (0.03, -0.03))
    assert good > 1.2 and bad < 0.8


def test_term_caps(rows):
    fade = gn.fit_fade(rows)
    path = [(_sid(2027 + i), 113.5e6, 850_000.0) for i in range(8)]
    m = Market(0.004, 0.0, 50)
    assert gn.worth(_level(), 28.0, fade, 160.0, path, m).best_term <= gn.MAX_PROVEN_TERM
    assert gn.worth(_level(), 23.0, fade, 160.0, path, m).best_term <= gn.YOUNG_TERM
    assert gn.worth(_level(edge=-0.01), 23.0, fade, 160.0, path, m).best_term <= 3


def test_deal_fit_learns_workload_and_leaves_the_player_out():
    rng = random.Random(1)
    deals = []
    for i in range(60):
        share = rng.uniform(0.2, 0.8)
        lv = gn.Level(i, share, rng.gauss(0, 0.02), 0.0, 0.03, 200.0)
        deals.append(gn.GoalieDeal(i, 0.01 + 0.08 * share, 1 + round(5 * share), 29.0, False, lv))
    t = gn.test_deals(deals, 0.008)
    assert t.mae_fit < 0.25 * t.mae_mean
    pct, term = gn.fit_deals(deals).predict(_level(0.7, 0.0), 29.0, False, 0.008)
    assert pct == pytest.approx(0.066, abs=0.004)
    assert 1 <= term <= 8


def test_report_runs_with_a_season_under_way(monkeypatch):
    monkeypatch.setattr(goalie_study, "N_BOOT", 50)  # the intervals are tested on their own
    seasons, births = _league(seed=5)
    target = _sid(LAST)
    pids = [r.player_id for r in seasons[target]]
    db = {s: r for s, r in seasons.items() if s >= _sid(2015)}
    old = {s: r for s, r in seasons.items() if s < _sid(2015)}
    caps = {_sid(y): (80e6 + 3e6 * (y - 2015), 775_000.0) for y in range(2015, LAST + 3)}
    contracts = [
        {
            "contract_id": i,
            "player_id": pid,
            "signing_date": date(LAST - 2, 7, 1),
            "start_season": _sid(LAST - 2),
            "length_years": 3,
            "cap_hit": 5e6 if i % 2 == 0 else 1.5e6,
            "signing_status": "UFA",
            "expiry_status": None,
        }
        for i, pid in enumerate(pids)
    ]
    ids = set(pids)
    run = run_goalies(db, contracts, ids, caps, target, Market(0.004, 0, 50), 0.4)
    out = []
    report(db, (old, births, {}), births, {}, run, contracts, ids, caps, target, 0.4, out.append)
    text = "\n".join(out)
    assert "age unknown 0" in text
    assert f"contract ends after {target} ({len(pids)})" in text
    assert "nan" not in text
    assert fit_shrinkage(db).k  # the run's inputs were not changed


def test_only_the_played_part_of_the_season_lifts_the_workload(rows):
    fade = gn.fit_fade(rows)
    path = [(_sid(2027 + i), 113.5e6, 850_000.0) for i in range(7)]
    p, m = _level(), Market(0.004, 0.0, 50)
    gar = [gn.worth(p, 34.0, fade, 160.0, path, m, 1, a).gar[0] for a in (0.0, 0.5, 1.0)]
    plain = 160.0 * fade.gar_share(p, 34.0, 1)
    assert gar[0] == pytest.approx(plain)
    assert gar[2] == pytest.approx(plain / fade.share_kept(p, 34.0, 0))
    assert gar[0] < gar[1] < gar[2]


def _two_roles(backup, starter):
    kept = {("backup", None, h): (backup, 50) for h in range(3)}
    kept |= {("starter", None, h): (starter, 50) for h in range(3)}
    centre = {k: 0.25 if k[0] == "backup" else 0.6 for k in kept}
    return gn.Fade(kept, {0: 1.0}, {}, {}, centre)


def test_less_work_now_never_means_more_work_later():
    fade = _two_roles(1.5, 0.9)
    shares = [k / 100 for k in range(10, 80)]
    later = [s * fade.share_kept(_level(share=s), 24.0, 1) for s in shares]
    assert later == sorted(later)
    assert later[shares.index(0.2)] == pytest.approx(0.3)  # a small share still grows in full
    assert max(s for s in later if s) < 0.9 * 0.8


@pytest.mark.parametrize(("backup", "starter"), [(1.5, 0.96), (0.54, 0.73)])
def test_crossing_half_of_the_shots_is_no_step(backup, starter):
    fade = _two_roles(backup, starter)
    lv = [_level(share=s) for s in (0.495, 0.505)]
    a, b = (p.share * fade.share_kept(p, 34.0, 1) for p in lv)
    assert a <= b == pytest.approx(a, rel=0.05)
    # Typical goalies of a role keep that role's own ratio.
    assert fade.share_kept(_level(share=0.25), 34.0, 1) == pytest.approx(backup)
    assert fade.share_kept(_level(share=0.6), 34.0, 1) == pytest.approx(starter)


def test_no_step_in_a_fitted_fade(rows):
    fade = gn.fit_fade(rows)
    for age in (24.0, 28.0, 31.0, 34.0):
        for h in range(4):
            work = [s * fade.share_kept(_level(share=s), age, h) for s in (0.49, 0.5, 0.51)]
            assert max(work) - min(work) < 0.04
