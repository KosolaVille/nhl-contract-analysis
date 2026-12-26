from dataclasses import replace
from datetime import date

import pytest
from nhl_model.gar import COMPONENTS, GarRow
from nhl_model.pipeline import run
from nhl_model.valuation import dollars

CAPS = {y * 10000 + y + 1: (100e6, 1e6) for y in range(2014, 2027)}


def league(seasons):
    """20 forwards whose GAR per 60 is steady at pid/20 (only ev_offense)."""
    out = {}
    for sid in seasons:
        rows = []
        for pid in range(1, 21):
            comps = {c: 0.0 for c in COMPONENTS}
            comps["ev_offense"] = pid / 20 * 20  # 20 hours
            rows.append(
                GarRow(
                    pid,
                    sid,
                    "AAA",
                    "F",
                    72_000.0,
                    comps,
                    comps["ev_offense"],
                    0.0,
                    comps["ev_offense"],
                )
            )
        out[sid] = rows
    return out


def contract(pid, status, cap_hit, start=20252026, length=3, signed=date(2025, 7, 1)):
    return {
        "contract_id": pid,
        "player_id": pid,
        "signing_date": signed,
        "start_season": start,
        "length_years": length,
        "cap_hit": cap_hit,
        "signing_status": status,
    }


def test_run_prices_goals_and_values_contracts_in_force():
    gar = league([y * 10000 + y + 1 for y in range(2014, 2026)])
    # The market pays 0.2 % of the cap per goal over the minimum (steady players project exactly).
    contracts = [contract(pid, "UFA", 1e6 + 0.002 * 100e6 * pid) for pid in range(1, 21)]
    contracts.append(contract(99, "UFA", 5e6))  # no NHL history: skipped
    contracts.append(contract(50, "UFA", 5e6, start=20202021, length=2))  # expired: ignored
    r = run(gar, contracts, CAPS, 20262027, relative_category=False)
    assert r.market.price_pct == pytest.approx(0.002, rel=1e-6)
    assert r.skipped == 1
    assert len(r.valued) == 20
    c, p, v = next(x for x in r.valued if x[0]["player_id"] == 10)
    assert p.gar == pytest.approx(10.0, rel=1e-6)
    assert v.value == pytest.approx(3e6, rel=1e-6)
    assert v.category == "Fair"


def test_price_by_position_fits_forwards_and_defence_apart():
    gar = league([y * 10000 + y + 1 for y in range(2014, 2026)])
    for rows in gar.values():
        for i, r in enumerate(rows):
            if r.player_id > 10:
                rows[i] = r.__class__(**{**r.__dict__, "position_group": "D"})
    # Defence is paid twice as much per goal.
    contracts = [
        contract(pid, "UFA", 1e6 + (0.004 if pid > 10 else 0.002) * 100e6 * pid)
        for pid in range(1, 21)
    ]
    r = run(gar, contracts, CAPS, 20262027, price_by_position=True)
    assert r.market_by_position["F"].price_pct == pytest.approx(0.002, rel=1e-6)
    assert r.market_by_position["D"].price_pct == pytest.approx(0.004, rel=1e-6)
    c, p, v = next(x for x in r.valued if x[0]["player_id"] == 15)
    assert v.value == pytest.approx(1e6 + 0.004 * 100e6 * 15, rel=1e-6)


def test_relative_category_flags_the_clear_bargain_in_its_position():
    gar = league([y * 10000 + y + 1 for y in range(2014, 2026)])
    contracts = [contract(pid, "UFA", 1e6 + 0.002 * 100e6 * pid) for pid in range(1, 21)]
    contracts[19] = contract(20, "UFA", 1e6)  # a 20-GAR player at the minimum
    r = run(gar, contracts, CAPS, 20262027, relative_category=True)
    cats = {c["player_id"]: v.category for c, _, v in r.valued}
    assert cats[20] == "Bargain"
    assert cats[10] == "Fair"


def test_season_under_way_counts_what_was_earned():
    gar = league([y * 10000 + y + 1 for y in range(2014, 2026)])
    # Season 2026-27 so far: 40 % played, player 20 has collapsed to almost nothing.
    now = []
    for r in league([20262027])[20262027]:
        comps = {c: v * 0.4 for c, v in r.components.items()}
        if r.player_id == 20:
            comps["ev_offense"] = 0.5
        g = comps["ev_offense"]
        now.append(GarRow(r.player_id, 20262027, "AAA", "F", 0.4 * 72_000, comps, g, 0.0, g))
    gar[20262027] = now
    contracts = [contract(pid, "UFA", 1e6 + 0.002 * 100e6 * pid) for pid in range(1, 21)]
    base = run(gar, contracts, CAPS, 20262027, relative_category=False)  # no progress given
    live = run(gar, contracts, CAPS, 20262027, relative_category=False, progress=0.4)
    p_live = next(p for c, p, _ in live.valued if c["player_id"] == 20)
    assert p_live.realized_gar == pytest.approx(0.5)
    # Full-season projection: 60 % history (1 GAR/h) + 40 % this season (0.5 in 8 h), 20 h.
    assert p_live.gar == pytest.approx(20 * (0.6 * 1.0 + 0.4 * 0.5 / 8), rel=1e-3)
    steady = next(p for c, p, _ in live.valued if c["player_id"] == 10)
    assert steady.gar == pytest.approx(10.0, rel=1e-3)  # on pace: same as before
    assert live.market.price_pct == pytest.approx(base.market.price_pct, rel=1e-3)


def test_season_under_way_uses_the_replacement_level_of_complete_seasons():
    # Complete seasons: replacement at -0.1 GAR per 60 (20 h -> -2 goals).
    gar = {
        sid: [replace(r, replacement=-2.0, gar=r.total + 2.0) for r in rows]
        for sid, rows in league([y * 10000 + y + 1 for y in range(2014, 2026)]).items()
    }
    # The season so far: 8 h each, but its own thin pool puts replacement at -0.03 per 60.
    hours = 8
    gar[20262027] = [
        replace(
            r,
            season_id=20262027,
            toi_all_sec=hours * 3600.0,
            components={c: v * 0.4 for c, v in r.components.items()},
            total=r.total * 0.4,
            replacement=-0.03 * hours,
            gar=r.total * 0.4 + 0.03 * hours,
        )
        for r in league([20262027])[20262027]
    ]
    contracts = [contract(pid, "UFA", 1e6 + 0.002 * 100e6 * pid) for pid in range(1, 21)]
    live = run(gar, contracts, CAPS, 20262027, relative_category=False, progress=0.4)
    p = next(p for c, p, _ in live.valued if c["player_id"] == 10)
    # Earned: total 4.0 minus the settled level (-0.1 * 8 h), not the season's own (-0.24).
    assert p.realized_gar == pytest.approx(4.0 + 0.8, abs=1e-3)


def test_defence_price_multiplier_raises_defencemen_only():
    gar = league([y * 10000 + y + 1 for y in range(2014, 2027)])
    for sid, rows in gar.items():  # half the league are defencemen
        gar[sid] = [replace(r, position_group="D") if r.player_id % 2 else r for r in rows]
    contracts = [contract(pid, "UFA", 1e6 + 0.002 * 100e6 * pid) for pid in range(1, 21)]
    base = run(gar, contracts, CAPS, 20262027, relative_category=False)
    same = run(gar, contracts, CAPS, 20262027, relative_category=False, d_price_mult=1.0)
    assert [v.value for _, _, v in base.valued] == [v.value for _, _, v in same.valued]
    up = run(gar, contracts, CAPS, 20262027, relative_category=False, d_price_mult=1.5)
    cap, minimum = CAPS[20262027]
    for _, p, v in up.valued:
        price = up.market.price_pct * (1.5 if p.position_group == "D" else 1.0)
        assert v.value == pytest.approx(
            dollars(p.gar, cap, minimum, replace(up.market, price_pct=price)), abs=1
        )
    d_up = [v.value for _, p, v in up.valued if p.position_group == "D" and p.gar > 0]
    d_base = [v.value for _, p, v in base.valued if p.position_group == "D" and p.gar > 0]
    assert d_up and sum(d_up) > sum(d_base)
    with pytest.raises(ValueError):
        run(gar, contracts, CAPS, 20262027, d_price_mult=0.0)


def role_league(seasons, hours_of=lambda pid: 10.0):
    """14 forwards, one team: total 0 for the top 6, -0.1 per hour for ranks 7-12 (depth),
    -0.5 per hour for the two fringe players, whose rate is the replacement level."""
    out = {}
    for sid in seasons:
        rows = []
        for pid in range(1, 15):
            h = hours_of(pid) if pid <= 6 else (10.0 if pid <= 12 else 2.0)
            rate = 0.2 if pid <= 6 else (-0.1 if pid <= 12 else -0.5)
            comps = {c: 0.0 for c in COMPONENTS}
            comps["ev_offense"] = rate * h
            repl = -0.5 * h
            rows.append(
                GarRow(pid, sid, "AAA", "F", h * 3600, comps, rate * h, repl, rate * h - repl)
            )
        out[sid] = rows
    return out


def test_role_replacement_lowers_heavy_minutes_only():
    seasons = [y * 10000 + y + 1 for y in range(2014, 2026)]
    gar = role_league(seasons, lambda pid: 20.0)  # top six play 20 h, depth 10 h
    contracts = [contract(pid, "UFA", 2e6) for pid in range(1, 13)]
    base = run(gar, contracts, CAPS, 20262027, relative_category=False)
    role = run(
        gar,
        contracts,
        CAPS,
        20262027,
        relative_category=False,
        logics=frozenset({"role_replacement"}),
    )
    gar_of = lambda r: {c["player_id"]: p.gar for c, p, _ in r.valued}  # noqa: E731
    b, g = gar_of(base), gar_of(role)
    # Top six: 10 h over the depth hours now cost -0.1 instead of -0.5 per hour: 4 GAR less.
    assert g[1] == pytest.approx(b[1] - 4.0, abs=0.05)
    assert g[8] == pytest.approx(b[8], abs=0.05)  # a depth forward is unchanged


def test_role_replacement_in_season_uses_fringe_levels_of_complete_seasons():
    seasons = [y * 10000 + y + 1 for y in range(2014, 2026)]
    gar = role_league(seasons, lambda pid: 20.0)
    # Half the season played: top six 10 h so far, depth 5 h.
    now = role_league([20262027], lambda pid: 10.0)[20262027]
    gar[20262027] = [
        replace(r, toi_all_sec=r.toi_all_sec / 2, components={}, total=r.total / 2)
        if r.player_id > 6
        else r
        for r in now
    ]
    contracts = [contract(1, "UFA", 2e6)]
    role = run(
        gar,
        contracts,
        CAPS,
        20262027,
        relative_category=False,
        progress=0.5,
        logics=frozenset({"role_replacement"}),
    )
    (p,) = [p for c, p, _ in role.valued]
    # 10 h earned 2.0; depth hours halved to 5: 5 h at -0.5 and 5 h at -0.1 -> repl -3.
    assert p.realized_gar == pytest.approx(2.0 + 3.0, abs=1e-3)


def test_position_base_fits_an_intercept_per_position():
    gar = league([y * 10000 + y + 1 for y in range(2014, 2026)])
    # Contracts pay 5 % of the cap for the role plus 0.1 % per goal.
    contracts = [contract(pid, "UFA", 1e6 + 5e6 + 0.001 * 100e6 * pid) for pid in range(1, 21)]
    r = run(
        gar,
        contracts,
        CAPS,
        20262027,
        relative_category=False,
        price_by_position=True,
        logics=frozenset({"position_base"}),
    )
    m = r.market_by_position["F"]
    assert m.base_pct == pytest.approx(0.05, abs=1e-6)
    assert m.price_pct == pytest.approx(0.001, abs=1e-6)
    _, p, v = next(x for x in r.valued if x[0]["player_id"] == 10)
    assert v.value == pytest.approx(1e6 + 5e6 + 0.001 * 100e6 * 10, rel=1e-6)
    assert (
        run(gar, contracts, CAPS, 20262027, price_by_position=True).market_by_position["F"].base_pct
        == 0.0
    )  # off by default


def test_later_curve_moves_only_the_later_years():
    gar = league([y * 10000 + y + 1 for y in range(2014, 2026)])
    contracts = [contract(pid, "UFA", 1e6 + 0.002 * 100e6 * pid) for pid in range(1, 21)]
    births = {pid: date(1995, 1, 1) for pid in range(1, 21)}
    curve = {"F": {31: -0.1}, "D": {}}  # he is 31 in 2026-27, 32 in 2027-28
    old = run(gar, contracts, CAPS, 20262027, births)
    new = run(gar, contracts, CAPS, 20262027, births, later_curve=curve)
    assert new.valued == old.valued
    assert new.season_view == old.season_view
    this, following = new.breakeven[10].years
    assert this == old.breakeven[10].years[0]
    assert following.expected_gar == pytest.approx(this.expected_gar - 2.0)  # 20 hours
    value = {c["contract_id"]: v.value for c, _, v in new.contract_view}
    before = {c["contract_id"]: v.value for c, _, v in old.contract_view}
    assert value[10] < before[10]
