"""Second version of the skaters' next contract (Ville, 2026-12-25)."""

from dataclasses import replace
from datetime import date
from random import Random

import numpy as np
import pytest
from nhl_model import pipeline
from nhl_model import skater_next as sn
from nhl_model.gar import COMPONENTS, GarRow
from nhl_model.next_contract import MAX_TERM, longest_term
from nhl_model.pipeline import run
from nhl_model.talks import Talks

SEASONS = [y * 10001 + 1 for y in range(2017, 2027)]
NOW = 20262027
PATH = [(20272028 + k * 10001, 113.5e6 * 1.05**k, 0.9e6) for k in range(MAX_TERM)]


def line(games=82, points=40.0, gar=8.0, toi_min=17.0, ev=14.0, pp=2.0, sh=1.0) -> sn.Line:
    m = games * 60
    return sn.Line(games, points * 0.4, points, toi_min * m, ev * m, pp * m, sh * m, gar)


def sheets(lines, progress=1.0, births=None, defence=()):
    pids = {p for p, _ in lines}
    return sn.Sheets(
        lines=lines,
        career={p: {s: x.games for (q, s), x in lines.items() if q == p} for p in pids},
        births=births or {p: date(1998, 1, 1) for p in pids},
        height_cm={},
        centres=set(),
        defence=set(defence),
        season=NOW,
        progress=progress,
    )


def league(n=160, stars=0):
    """Players whose level lasts; every third a defenceman. Pay follows points and length."""
    rnd = Random(7)
    lines, births, level = {}, {}, {}
    for pid in range(1, n + 1):
        level[pid] = rnd.uniform(0.1, 1.0) if pid > stars else 1.4 + pid / 100
        births[pid] = date(rnd.randint(1990, 2002), rnd.randint(1, 12), 1)
        for sid in SEASONS:
            v = level[pid] * rnd.uniform(0.9, 1.1)
            games = 36 if sid == NOW else 82
            lines[pid, sid] = line(
                games, 90 * v * games / 82, 30 * v * games / 82, 10 + 10 * v, 8 + 8 * v, 3 * v, 1.0
            )
    return sheets(lines, 0.44, births, [p for p in births if p % 3 == 0]), level, rnd


def signed_deals(s, level, rnd):
    out = []
    for pid, v in level.items():
        y = rnd.choice([2022, 2023, 2024, 2025, 2026])
        sid, day = y * 10001 + 1, date(y, 7 + pid % 3, 5)
        term = rnd.randint(1, 8)
        p = sn.profile(s, pid, sid)
        share = 0.01 + 0.10 * v * (0.6 + 0.4 * term / 8) * rnd.uniform(0.95, 1.05)
        out.append(sn.Signed(pid, pid, day, sid, pid % 4 == 0, term, share, 0.008, 100e6, p))
    return out


def test_profile_counts_newer_seasons_more():
    p = sn.profile(sheets({(1, 20252026): line(points=60), (1, 20242025): line(points=30)}), 1, NOW)
    assert p.points == pytest.approx(82 * (0.5 * 60 + 0.25 * 30) / (0.75 * 82))
    assert p.toi == pytest.approx(17.0)
    assert p.available == 1.0
    assert p.career == 164


def test_profile_needs_games_and_a_birth_date():
    assert sn.profile(sheets({(1, 20252026): line(games=39)}), 1, NOW) is None
    s = sheets({(1, 20252026): line()}, births={2: date(1998, 1, 1)})
    assert sn.profile(s, 1, NOW) is None


def test_a_season_under_way_is_not_read_as_missed_games():
    lines = {(1, NOW): line(games=41, points=20), (1, 20252026): line()}
    healthy = sn.profile(sheets(lines, progress=0.5), 1, 20272028)
    assert healthy.available == pytest.approx(1.0)
    hurt = sn.profile(sheets(lines | {(1, NOW): line(games=10)}, progress=0.5), 1, 20272028)
    assert hurt.available < 0.8


def test_a_deal_signed_in_mid_season_does_not_see_the_rest_of_it():
    s = sheets({(1, 20242025): line(points=80), (1, 20232024): line(points=20)})
    assert not sn.season_over(date(2025, 1, 15)) and not sn.season_over(date(2024, 7, 1))
    assert not sn.season_over(None) and sn.season_over(date(2025, 6, 1))
    assert sn.profile(s, 1, 20242025).points == pytest.approx(20)
    assert sn.profile(s, 1, 20242025, sn.season_over(date(2025, 6, 1))).points > 55


def test_a_longer_deal_costs_more_and_a_better_player_too():
    s, level, rnd = league()
    fit = sn.fit_likely(signed_deals(s, level, rnd))
    best, worst = max(level, key=level.get), min(level, key=level.get)
    p, q = (sn.profile(s, x, 20272028) for x in (best, worst))
    on = fit.newest
    assert fit.share(p, False, 7, 0.008, on) > fit.share(p, False, 2, 0.008, on)
    assert fit.share(p, False, 4, 0.008, on) > fit.share(q, False, 4, 0.008, on)
    assert 1 <= fit.years(p, False, 7) <= 7
    # The market is held at the newest deal.
    assert fit.share(p, False, 4, 0.008, date(2030, 7, 1)) == fit.share(p, False, 4, 0.008, on)


def star_priced_deals(spread_low=0.5):
    """Small deals scatter around the fit, large ones follow it."""
    s, level, rnd = league(n=300)
    deals = []
    for d in signed_deals(s, level, rnd):
        spread = 0.02 if d.share >= 0.08 else spread_low
        deals.append(replace(d, share=d.share * float(np.exp(rnd.gauss(0, spread)))))
    return deals


def test_the_stars_have_their_own_step_back_to_dollars():
    deals = star_priced_deals()
    fit = sn.fit_likely(deals)
    assert fit.star_smear < fit.smear
    common = replace(fit, star_smear=fit.smear)
    start, full = sn.STAR_PRICE
    seen = {"below": 0, "above": 0}
    for d in deals:
        args = (d.profile, d.rfa, d.term, d.floor, d.signed)
        before, after = common.share(*args), fit.share(*args)
        if before <= start:
            assert after == before
            seen["below"] += 1
        elif full <= before < sn.MAX_CONTRACT_SHARE:
            assert after == pytest.approx(before * fit.star_smear / fit.smear)
            seen["above"] += 1
    assert min(seen.values()) >= 10


def test_few_star_deals_share_the_common_factor():
    deals = [d for d in star_priced_deals() if d.share < 0.06]
    fit = sn.fit_likely(deals)
    assert fit.star_smear == fit.smear


def test_the_star_factor_only_takes_away():
    fitted, actual = np.full(20, 0.12), np.full(20, 0.15)
    assert sn._star_smear(fitted, actual, 1.03) == 1.03
    assert sn._star_smear(fitted, np.full(20, 0.11), 1.03) == pytest.approx(0.11 / 0.12)


def test_a_higher_price_stays_higher_with_the_largest_star_cut():
    deals = star_priced_deals()
    fit = sn.fit_likely(deals)
    fit = replace(fit, star_smear=sn._star_smear(np.full(20, 0.12), np.full(20, 0.05), fit.smear))
    common = replace(fit, star_smear=fit.smear)
    pairs = sorted(
        (common.share(*a), fit.share(*a))
        for a in ((d.profile, d.rfa, d.term, d.floor, d.signed) for d in deals)
    )
    after = [b for _, b in pairs]
    assert after == sorted(after)


def team_deals(discount=0.9, longer=1):
    """UFA deals in pairs of like players: one stays for less a year and for longer."""
    s, level, rnd = league()
    out = []
    for i, d in enumerate(signed_deals(s, level, rnd)):
        stays = i % 8 < 4 or d.rfa
        term = min(d.term, 6) + (longer if stays else 0)
        out.append(
            replace(d, stayed=stays, term=term, share=d.share * (discount if stays else 1.0))
        )
    return s, level, out


def test_staying_is_cheaper_and_longer():
    s, level, deals = team_deals()
    team, fit = sn.fit_team(deals), sn.fit_likely(deals)
    assert team.n == sum(not d.rfa for d in deals)
    assert -0.2 < team.price < 0 and team.years > 0
    best = max(level, key=level.get)
    p, on = sn.profile(s, best, 20272028), fit.newest
    stay, new = sn.by_team(fit, team, p, False, 0.008, on)
    assert 1 <= new.term <= 6 and new.term <= stay.term <= MAX_TERM
    # At the same length Likely lies between the two.
    (cheap, _), (dear, _) = team.move(True), team.move(False)
    assert cheap < 1 < dear and dear / cheap == pytest.approx(2.718281828**-team.price)
    assert stay.aav == pytest.approx(fit.share(p, False, stay.term, 0.008, on) * cheap)


def test_old_players_sign_short_deals():
    s, level, deals = team_deals()
    fit, team = sn.fit_likely(deals), sn.fit_team(deals)
    p = sn.profile(s, max(level, key=level.get), 20272028)
    for age, longest in ((38.0, 2), (41.0, 1)):
        old = replace(p, age=age)
        assert fit.years(old, False, MAX_TERM, 20.0) == longest
        assert all(o.term <= longest for o in sn.by_team(fit, team, old, False, 0.008, fit.newest))
    assert fit.years(p, False, MAX_TERM, 20.0) == MAX_TERM


def test_no_team_estimate_without_deals_on_both_sides():
    s, _, deals = team_deals()
    assert sn.fit_team([replace(d, stayed=True) for d in deals]) is None
    assert sn.fit_team([replace(d, stayed=None) for d in deals]) is None
    p = sn.profile(s, 1, 20272028)
    fit = sn.fit_likely(deals)
    assert sn.by_team(fit, None, p, False, 0.008, fit.newest) == (None, None)


def test_an_rfa_leaves_only_on_an_offer_sheet():
    s, level, deals = team_deals()
    fit = sn.fit_likely(deals)
    best, worst = max(level, key=level.get), min(level, key=level.get)
    good, small = (sn.profile(s, x, 20272028) for x in (best, worst))
    stay, sheet = sn.by_team(fit, None, good, True, 0.008, fit.newest)
    t = fit.years(good, True, MAX_TERM)
    assert (stay.aav, stay.term) == (fit.share(good, True, t, 0.008, fit.newest), t)
    assert sheet.term == min(t, 6) and sheet.aav <= 0.2
    normal = fit.share(good, True, sheet.term, 0.008, fit.newest)
    assert sheet.aav == pytest.approx(min(normal * sn.OFFER_FACTOR, 0.2))
    stay, sheet = sn.by_team(fit, None, small, True, 0.008, fit.newest)
    assert stay.aav < sn.OFFER_FROM and sheet is None


def test_walk_forward_uses_only_earlier_deals():
    s, level, rnd = league()
    deals = signed_deals(s, level, rnd)
    seen = []

    def first(d, past):
        seen.append(all(x.signed < d.signed.replace(day=1) for x in past))
        return 0.05

    w = sn.walk_forward(deals, first)
    assert seen and all(seen) and w.n == len(seen)
    assert w.passed and w.mae < w.mae_first
    assert w.low <= 1 <= w.high
    # The deals behind the averages, for the accuracy page.
    assert len(w.deals) == w.n and {x.deal for x in w.deals} <= set(deals)
    miss = [abs(x.predicted - x.deal.pay) * x.deal.cap for x in w.deals]
    assert sum(miss) / w.n == pytest.approx(w.mae)
    assert sn.walk_forward(deals[:20], first) is None


def test_forecast_does_not_look_at_seasons_after_the_cutoff():
    s, *_ = league()
    base = sn.fit_forecast(s, 20242025)
    spoiled = {k: line(gar=500) if k[1] >= 20242025 else x for k, x in s.lines.items()}
    again = sn.fit_forecast(sheets(spoiled, 1.0, s.births, s.defence), 20242025)
    p = sn.profile(s, 1, 20242025)
    assert sn.forecast(base, p, 7) == sn.forecast(again, p, 7)


def test_forecast_keeps_falling_past_the_seasons_it_was_fitted_on():
    s, *_ = league()
    f = sn.fit_forecast(s, NOW)
    p = sn.profile(s, 1, 20272028)
    old = sn.Profile(**{**p.__dict__, "age": 36.0})
    got = sn.forecast(f, old, 7)
    assert len(got) == 7
    assert got[5] - got[6] == pytest.approx(1.3)


def _worth(gar, p, per_goal=0.004):
    fits = [sn.Ridge(sn.np.zeros(9), sn.np.ones(9), sn.np.zeros(9), g) for g in gar]
    f = {0.0: fits, 1.0: fits}
    return sn.deserved(p, f, sn.Worth(per_goal, 0.0, 0.0, -0.01), PATH)


def test_deserved_length_by_size_age_and_replacement_level():
    s, *_ = league()
    young = sn.Profile(**{**sn.profile(s, 1, 20272028).__dict__, "age": 26.0})
    old = sn.Profile(**{**young.__dict__, "age": 36.0})
    star = _worth([25] * 5, young)
    assert star.best_term == MAX_TERM
    assert star.years[0].value == pytest.approx(0.9e6 + 0.004 * 25 * 113.5e6)
    assert _worth([25] * 5, old).best_term == 2  # ends by the season he plays at 37
    assert _worth([1.5] * 5, young).best_term == 2  # a 1.4 % deal
    assert _worth([-3] * 5, young).best_term == 1  # was "1.0 M$ x 7"
    assert _worth([25, 5, 5, 5, 5], young).best_term == 1
    assert max(_worth([90] * 5, young).aav_by_term.values()) == pytest.approx(0.2 * 113.5e6)


def star_league():
    """300 ordinary forwards and 12 free agents far above them, paid 3 % of the cap more."""
    base = sn.profile(league()[0], 1, 20272028)
    fits = [sn.Ridge(sn.np.zeros(9), sn.np.ones(9), sn.np.eye(9)[0], 0.0)] * 5
    ahead = {0.0: fits, 1.0: []}
    worth = {0.0: sn.Worth(0.003, 0.0, 0.0, 0.0)}

    def player(gar, age=27.0):
        return sn.Profile(**{**base.__dict__, "gar60": gar / base.toi / 82 * 60, "age": age})

    ordinary = [player(5 + 4 * (i % 11 - 5) / 5) for i in range(300)]
    stars = [player(20 + i / 4) for i in range(12)]
    people = ordinary + stars
    lg = sn.League(people, [sn.fmean(sn.forecast(ahead, p, 3)) for p in people])

    def deal(i, p, extra, **kw):
        share = 0.008 + 0.003 * sn.fmean(sn.forecast(ahead, p, 3)) + extra
        d = sn.Signed(i, i, date(2026, 7, 1), 20262027, False, 7, share, 0.008, 100e6, p)
        return replace(d, **kw)

    deals = [deal(i, p, 0.03 if i >= 300 else 0.0) for i, p in enumerate(people)]
    return ahead, worth, lg, deals, player, deal


def test_star_premium_is_for_stars_only():
    ahead, worth, lg, deals, player, _ = star_league()
    star = sn.fit_star(deals, ahead, worth, {20262027: lg})
    assert star.n == 12 and star.per_sd > 0

    def extra(p):
        z = sn.standing(p, sn.fmean(sn.forecast(ahead, p, 3)), lg, worth)
        return star.share(z, p.age)

    assert extra(player(5)) == extra(player(9)) == 0
    assert 0 < extra(player(20)) < extra(player(22.75))
    assert extra(player(60)) == extra(player(22.75))  # not beyond the best star signed
    assert extra(player(22, age=33)) == pytest.approx(extra(player(22)) / 2)
    assert extra(player(22, age=34)) == 0
    # Nobody without a premium moves at all.
    p = player(9)
    plain = sn.deserved(p, ahead, worth[0.0], PATH)
    assert sn.deserved(p, ahead, worth[0.0], PATH, extra(p)) == plain and plain.star == 0
    p = player(22)
    got, plain = (sn.deserved(p, ahead, worth[0.0], PATH, x) for x in (extra(p), 0.0))
    assert got.star == pytest.approx(got.aav - plain.aav_by_term[got.best_term])
    assert got.star == pytest.approx(extra(p) * 113.5e6)


def test_star_premium_needs_free_agent_stars():
    ahead, worth, lg, deals, *_ = star_league()
    fit = lambda ds: sn.fit_star(ds, ahead, worth, {20262027: lg})  # noqa: E731
    assert fit([replace(d, rfa=True) for d in deals]) is None
    assert fit([replace(d, term=2) for d in deals]) is None
    assert fit(deals[:307]) is None
    # Stars paid below the line do not turn into a penalty.
    assert fit([replace(d, share=0.01) for d in deals]).per_sd == 0


def test_longest_term():
    assert longest_term(0.008, 0.008, 25, 7) == 1
    assert longest_term(0.05, 0.008, None, 7) == 6
    assert longest_term(0.12, 0.008, 40, 7) == 1


def _setup(stars=0):
    """Inputs of the pipeline for the made-up league; its stars are paid extra."""
    s, level, rnd = league(240, stars)
    deals = signed_deals(s, level, rnd)
    contracts = [
        {
            "contract_id": d.contract_id,
            "player_id": d.player_id,
            "signing_date": d.signed,
            "start_season": d.signed.year * 10001 + 1,
            "length_years": NOW // 10000 - d.signed.year + 1
            if d.player_id % 2
            else (max(d.term, 5) if d.player_id <= stars else d.term),
            "cap_hit": d.share * 100e6 + (6e6 if d.player_id <= stars else 0),
            "signing_status": "RFA" if d.rfa and d.player_id > stars else "UFA",
            "expiry_status": "UFA",
            "stayed": d.player_id % 5 < 3,
        }
        for d in deals
    ]
    gar = {
        sid: [
            GarRow(
                p,
                sid,
                "AAA",
                "D" if p in s.defence else "F",
                x.toi,
                {c: 0.0 for c in COMPONENTS} | {"ev_offense": x.gar},
                x.gar,
                0.0,
                x.gar,
            )
            for (p, q), x in s.lines.items()
            if q == sid
        ]
        for sid in SEASONS
    }
    caps = {y * 10001 + 1: (100e6, 0.8e6) for y in range(2017, 2027)} | {20272028: (113.5e6, 0.9e6)}
    box = {k: (x.games, x.points, x.toi) for k, x in s.lines.items()}
    facts = sn.SkaterFacts(s.lines, s.career, {}, set())
    args = (gar, contracts, caps, NOW, s.births)
    kw = {"progress": 0.44, "box": box, "relative_category": False}
    return args, kw, facts


def _run():
    args, kw, facts = _setup()
    return run(*args, facts=facts, **kw), run(*args, **kw)


def test_pipeline_uses_the_second_version_when_it_wins():
    new, old = _run()
    assert new.next_walk.passed and old.next_walk is None
    assert [n.player_id for n in new.next_contracts] == [n.player_id for n in old.next_contracts]
    n = new.next_contracts[0]
    assert set(n.likely.aav_by_term) == set(range(1, MAX_TERM + 1))
    assert n.likely.aav == pytest.approx(n.likely.aav_by_term[n.likely.term])
    assert n.likely.low <= n.likely.aav <= n.likely.high
    assert n.likely.neighbours == old.next_contracts[0].likely.neighbours
    ufa = next(x for x in new.next_contracts if x.status == "UFA")
    assert ufa.likely.stay.aav >= 0.9e6 and 1 <= ufa.likely.new.term <= 6
    assert all(x.likely.stay is None and x.likely.new is None for x in old.next_contracts)


def test_bonuses_count_as_pay_in_likely_only():
    s, level, rnd = league(240)
    deals = signed_deals(s, level, rnd)
    paid = [replace(d, bonus=d.share) for d in deals]
    assert paid[0].pay == pytest.approx(paid[0].share * (1 + sn.BONUS_SHARE))
    a, b = sn.fit_likely(deals), sn.fit_likely(paid)
    p = deals[0].profile
    on = deals[0].signed
    plain, more = (f.share(p, False, 3, 0.0, on) for f in (a, b))
    assert more == pytest.approx(min(plain * (1 + sn.BONUS_SHARE), 0.2))


def test_the_committed_bonuses():
    got = sn.load_bonuses()
    assert got[(8475692, 20262027)] == 5_500_000
    assert all(0 < v < 10e6 for v in got.values())


def test_reported_talks_move_only_his_likely_deal(monkeypatch):
    plain, _ = _run()
    free = [n for n in plain.next_contracts if n.status == "UFA" and n.extension is None]
    n = free[0]
    refused = n.likely.aav * 1.1
    said = Talks(refused, None, 6, date(2026, 12, 1), [])
    monkeypatch.setattr(pipeline, "load_talks", lambda season: {n.player_id: said})
    new, _ = _run()
    assert new.next_walk == plain.next_walk  # the test knows nothing of rumours
    for a, b in zip(plain.next_contracts, new.next_contracts, strict=True):
        if a.player_id != n.player_id:
            assert a == b
            continue
        assert a.deserved == b.deserved
        lk = b.likely
        assert lk.term == lk.stay.term == lk.new.term == 6
        assert refused < lk.low < lk.aav < lk.high
        assert min(lk.stay.aav, lk.new.aav, *lk.aav_by_term.values()) > refused
        assert (lk.model.aav, lk.model.term) == (a.likely.aav, a.likely.term)


def test_a_signed_extension_does_not_price_itself():
    """Q8: the extension's size must not move the player's own numbers."""

    def one(cap_hit):
        base = _setup()
        pid = next(c["player_id"] for c in base[0][1] if c["player_id"] % 2)
        deal = {
            "contract_id": 9999,
            "player_id": pid,
            "signing_date": date(2026, 10, 1),
            "start_season": 20272028,
            "length_years": 7,
            "cap_hit": cap_hit,
            "signing_status": "UFA",
            "expiry_status": "UFA",
            "stayed": True,
        }
        args, kw, facts = base
        r = run(args[0], [*args[1], deal], *args[2:], facts=facts, **kw)
        assert r.next_walk.passed
        return next(n for n in r.next_contracts if n.player_id == pid)

    small, large = one(1e6), one(20e6)
    assert small.extension.cap_hit != large.extension.cap_hit
    assert small.deserved.aav == pytest.approx(large.deserved.aav)
    assert small.likely.aav_by_term == pytest.approx(large.likely.aav_by_term)
    assert (small.likely.stay, small.likely.new) == (large.likely.stay, large.likely.new)


def test_star_premium_in_the_pipeline(monkeypatch):
    args, kw, facts = _setup(stars=24)
    with_star = {n.player_id: n for n in run(*args, facts=facts, **kw).next_contracts}
    monkeypatch.setattr(sn, "fit_star", lambda *a: None)
    without = {n.player_id: n for n in run(*args, facts=facts, **kw).next_contracts}
    paid = {pid for pid, n in with_star.items() if n.deserved.star > 0}
    assert paid and max(paid) <= 24
    for pid, n in with_star.items():
        if pid in paid:
            assert n.deserved.aav > without[pid].deserved.aav
            assert n.likely == without[pid].likely
        elif pid > 24:  # a star may already be at the maximum contract
            assert n == without[pid]


def test_a_deal_after_the_season_is_compared_with_the_same_season(monkeypatch):
    args, kw, facts = _setup()
    contracts = [
        {**c, "signing_date": date(2026, 5, 10), "start_season": 20262027}
        if c["contract_id"] == 1
        else c
        for c in args[1]
    ]
    seen = {}
    monkeypatch.setattr(
        sn, "fit_star", lambda ds, *a: seen.update({d.contract_id: d.league for d in ds})
    )
    run(args[0], contracts, *args[2:], facts=facts, **kw)
    assert seen[1] == 20262027  # signed in 2025-26, whose totals are in his profile
    summer = next(c for c in args[1] if c["contract_id"] == 2)
    assert seen[2] == summer["signing_date"].year * 10001 + 1


def test_pipeline_keeps_the_first_version_when_the_second_loses(monkeypatch):
    monkeypatch.setattr(sn.WalkForward, "passed", property(lambda self: False))
    new, old = _run()
    assert new.next_walk is not None
    assert new.next_contracts == old.next_contracts
