from datetime import date

import pytest
from nhl_model.gar import COMPONENTS, GarRow
from nhl_model.next_contract import (
    LAST_YEAR_SHARE,
    MAX_TERM,
    Deal,
    Platform,
    SeasonLine,
    deserved,
    fa_status,
    likely,
    loo_test,
    nearest,
    platform,
    scales,
    split,
    weighted_median,
)
from nhl_model.pipeline import run
from nhl_model.valuation import Market

MARKET = Market(price_pct=0.01, rfa_discount_pct=-0.01, n=100)
PATH = [(20272028 + k * 10001, 100e6, 1e6) for k in range(MAX_TERM)]


def deal(cid, pid, age, ppg, pct, term=3, status="UFA", pos="F"):
    return Deal(
        contract_id=cid,
        player_id=pid,
        position_group=pos,
        status=status,
        signing_season=20252026,
        age=age,
        cap_pct=pct,
        term=term,
        cap_hit=pct * 100e6,
        platform=Platform(200, ppg, 18.0, 0.5, 0.1),
    )


def test_split_puts_offence_and_defence_components_apart():
    off, dfn = split({"ev_offense": 2.0, "shooting": 1.0, "ev_defense": -0.5, "penalties": 9})
    assert (off, dfn) == (3.0, -0.5)


def test_platform_is_per_82_games_and_per_60_minutes():
    p = platform([SeasonLine(82, 60, 82 * 1200, 10.0, 2.0), SeasonLine(41, 20, 41 * 1200, 2.0, 0)])
    assert p.games == 123
    assert p.points_per82 == pytest.approx(82 * 80 / 123)
    assert p.toi_per_game == pytest.approx(20.0)
    assert p.off_per60 == pytest.approx(12.0 / (123 * 1200) * 3600)
    assert platform([]) is None


def test_deserved_flat_player_takes_the_longest_term():
    d = deserved(
        gar=10.0,
        toi_sec=72_000,
        position_group="F",
        age_now=25,
        path=PATH,
        market=MARKET,
        curve={},
        age_at=lambda s: 25 + (s // 10000 - 2026),
    )
    # 1 M$ minimum + 1 % of 100 M$ per goal x 10 goals = 11 M$ every year.
    assert d.years[0].value == pytest.approx(11e6)
    assert d.best_term == MAX_TERM == 7
    assert d.aav == pytest.approx(11e6)


def test_deserved_declining_player_stops_before_the_dead_years():
    # Loses 0.25 GAR per 60 a year: with 20 hours that is 5 goals a year.
    curve = {"F": {a: -0.25 for a in range(18, 45)}}
    d = deserved(
        gar=10.0,
        toi_sec=72_000,
        position_group="F",
        age_now=32,
        path=PATH,
        market=MARKET,
        curve=curve,
        age_at=lambda s: 32 + (s // 10000 - 2026),
    )
    assert d.years[0].gar == pytest.approx(5.0)
    assert d.years[1].gar == pytest.approx(0.0)
    assert d.best_term < MAX_TERM
    last = d.years[d.best_term - 1].value
    assert last >= LAST_YEAR_SHARE * d.aav_by_term[d.best_term]
    nxt = d.best_term + 1
    assert d.years[nxt - 1].value < LAST_YEAR_SHARE * d.aav_by_term[nxt]


def test_nearest_keeps_position_status_and_skips_the_player_himself():
    deals = [
        deal(1, 1, 27, 60, 0.08),
        deal(2, 2, 27, 61, 0.09),
        deal(3, 3, 27, 60, 0.05, status="RFA"),
        deal(4, 4, 27, 60, 0.07, pos="D"),
        deal(5, 9, 27, 60, 0.20),  # the player himself
    ]
    sc = scales(deals)
    nb = nearest(deals, "F", "UFA", 27, Platform(200, 60, 18.0, 0.5, 0.1), sc, exclude_player=9)
    assert [n.deal.contract_id for n in nb] == [1, 2]
    assert nb[0].weight > nb[1].weight


def test_likely_weights_nearer_deals_more_and_scales_to_the_new_cap():
    deals = [deal(1, 1, 27, 60, 0.10, term=5), deal(2, 2, 33, 30, 0.02, term=1)]
    sc = scales(deals)
    nb = nearest(deals, "F", "UFA", 27, Platform(200, 60, 18.0, 0.5, 0.1), sc)
    lk = likely(nb, 113.5e6)
    assert 0.06 < lk.cap_pct < 0.10
    assert lk.aav == pytest.approx(lk.cap_pct * 113.5e6)
    assert lk.term == 5
    assert likely([], 1.0) is None


def test_likely_term_is_held_to_the_current_cba_limit():
    # Comparables signed for 8 years under the old rules.
    deals = [deal(i, i, 27, 60, 0.10, term=8) for i in (1, 2, 3)]
    nb = nearest(deals, "F", "UFA", 27, Platform(200, 60, 18.0, 0.5, 0.1), scales(deals))
    assert likely(nb, 113.5e6).term == 8
    assert likely(nb, 113.5e6, max_term=MAX_TERM).term == 7


def test_weighted_median():
    assert weighted_median([1, 5, 8], [1, 1, 5]) == 8
    assert weighted_median([1, 5, 8], [3, 1, 1]) == 1


def test_fa_status_uses_stored_status_then_age():
    assert fa_status("UFA", 22) == "UFA"
    assert fa_status(None, 27.1) == "UFA"
    assert fa_status(None, 24) == "RFA"


def test_loo_comparables_win_when_the_market_pays_points():
    # Cap share follows points; the market fit's guess is off by a fixed 2 % of the cap.
    deals = [deal(i, i, 27 + i % 5, 20 + 3 * i, 0.01 + 0.003 * i) for i in range(1, 25)]
    pred = {d.contract_id: d.cap_pct + 0.02 for d in deals}
    t = loo_test(deals, pred)
    assert t.n == 24
    assert t.mae_market == pytest.approx(0.02)
    assert t.passed
    assert loo_test(deals, {}).passed is False


def _league():
    out = {}
    for y in range(2018, 2027):
        sid = y * 10000 + y + 1
        rows = []
        for pid in range(1, 31):
            comps = {c: 0.0 for c in COMPONENTS}
            comps["ev_offense"] = pid / 2
            rows.append(GarRow(pid, sid, "AAA", "F", 72_000.0, comps, pid / 2, 0.0, pid / 2))
        out[sid] = rows
    return out


def test_run_predicts_next_contracts_for_expiring_deals():
    gar = _league()
    caps = {y * 10000 + y + 1: (100e6, 1e6) for y in range(2017, 2028)}
    caps[20272028] = (113.5e6, 1e6)
    births = {pid: date(1995, 1, 1) for pid in range(1, 31)}
    contracts = []
    for pid in range(1, 31):
        ends_now = pid % 3 == 0
        contracts.append(
            {
                "contract_id": pid,
                "player_id": pid,
                "signing_date": date(2024, 7, 1),
                "start_season": 20242025 if ends_now else 20252026,
                "length_years": 3 if ends_now else 4,
                "cap_hit": 1e6 + 0.001 * 100e6 * pid,
                "signing_status": "UFA",
                "expiry_status": "UFA",
            }
        )
    contracts.append(  # player 3 has already extended
        {
            "contract_id": 103,
            "player_id": 3,
            "signing_date": date(2026, 10, 1),
            "start_season": 20272028,
            "length_years": 2,
            "cap_hit": 2e6,
            "signing_status": "UFA",
            "expiry_status": "UFA",
        }
    )
    box = {
        (pid, y * 10000 + y + 1): (82, float(pid * 2), 72_000.0)
        for pid in range(1, 31)
        for y in range(2018, 2027)
    }
    r = run(gar, contracts, caps, 20262027, births, box=box, relative_category=False)
    ids = sorted(n.player_id for n in r.next_contracts)
    assert ids == [3, 6, 9, 12, 15, 18, 21, 24, 27, 30]
    n9 = next(n for n in r.next_contracts if n.player_id == 9)
    assert n9.status == "UFA"
    assert n9.deserved.years[0].season_id == 20272028
    assert n9.likely is not None and n9.likely.term in (3, 4)
    assert all(nb.deal.player_id != 9 for nb in n9.likely.neighbours)
    n3 = next(n for n in r.next_contracts if n.player_id == 3)
    assert n3.extension is not None and n3.extension.cap_hit == 2e6
    assert r.next_test is not None and r.next_test.n > 0
    assert run(gar, contracts, caps, 20262027, births, relative_category=False).next_contracts == []


def test_deserved_aav_never_exceeds_the_max_contract_of_the_first_season():
    growing = [(20272028 + k * 10001, 100e6 * 1.05**k, 1e6) for k in range(MAX_TERM)]
    d = deserved(
        gar=40.0,
        toi_sec=72_000,
        position_group="D",
        age_now=27,
        path=growing,
        market=MARKET,
        curve={},
        age_at=lambda s: 27 + (s // 10000 - 2026),
    )
    assert max(d.aav_by_term.values()) == pytest.approx(20e6)


def test_deserved_term_ends_by_the_max_end_age():
    def flat(age):
        return deserved(
            gar=10.0,
            toi_sec=72_000,
            position_group="F",
            age_now=age,
            path=PATH,
            market=MARKET,
            curve={},
            age_at=lambda s: age + (s // 10000 - 2026),
        )

    assert flat(33).best_term == 4  # ages 34, 35, 36, 37
    assert flat(38).best_term == 1  # a one-year deal is always possible
    assert flat(25).best_term == MAX_TERM


def test_loo_prefers_the_age_weighted_term_when_term_follows_age():
    # Term falls with age; points vary a lot and say nothing about the term.
    deals = []
    for i in range(1, 41):
        age = 22 + (i % 13)
        deals.append(
            Deal(
                contract_id=i,
                player_id=i,
                position_group="F",
                status="UFA",
                signing_season=20252026,
                age=age,
                cap_pct=0.05,
                term=max(1, 8 - max(0, age - 27)),
                cap_hit=5e6,
                platform=Platform(200, float((i * 37) % 90), 18.0, 0.5, 0.1),
            )
        )
    t = loo_test(deals, {d.contract_id: 0.05 for d in deals})
    assert t.mae_term_age < t.mae_term
    assert t.term_by_age
