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
