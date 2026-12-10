import pytest
from nhl_model.gar import (
    Params,
    SituationRow,
    SkaterSeason,
    _on_off,
    _TeamTotals,
    components,
    replacement_pool,
    season_gar,
    with_rapm,
)

S = 20242025


def skater(pid, team="AAA", pos="F", toi5=3600.0, xgf=2.0, xga=2.0, **kw):
    return SkaterSeason(
        player_id=pid,
        season_id=S,
        team=team,
        position_group=pos,
        toi_all_sec=toi5,
        situations={"5on5": SituationRow(toi5, xgf, xga)},
        **kw,
    )


def test_on_off_compares_with_team_time_without_him():
    # 1 h on ice with 3 xGF; the team had 2 h and 4 xGF -> 1 xGF in the hour without him.
    f, a = _on_off(SituationRow(3600, 3.0, 1.0), _TeamTotals(7200, 4.0, 3.0))
    assert f == pytest.approx(2.0)  # (3 - 1) per hour * 1 h
    assert a == pytest.approx(1.0)  # off-ice 2 against vs on-ice 1


def test_on_off_without_off_ice_time_is_zero():
    assert _on_off(SituationRow(3600, 3.0, 1.0), _TeamTotals(3600, 3.0, 1.0)) == (0.0, 0.0)


def test_penalties_and_puck_use_params():
    r = skater(1, penalties_drawn=10, penalties_taken=4, takeaways=30, giveaways=20)
    c = components(r, {}, Params(goals_per_penalty=0.2, goals_per_puck_event=0.05))
    assert c["penalties"] == pytest.approx(1.2)
    assert c["puck"] == pytest.approx(0.5)
    assert c["ev_offense"] == 0.0  # no team totals -> no on/off effect


def test_finishing_is_goals_minus_expected():
    c = components(skater(1, goals=12, xgoals=9.5), {}, Params())
    assert c["finishing"] == pytest.approx(2.5)


def test_replacement_pool_is_beyond_top_12_forwards_and_6_defence():
    rows = [skater(i, toi5=1000.0 * i) for i in range(1, 15)]  # 14 F
    rows += [skater(100 + i, pos="D", toi5=1000.0 * i) for i in range(1, 8)]  # 7 D
    assert replacement_pool(rows) == {1, 2, 101}


def test_gar_subtracts_replacement_level():
    # 13 forwards: 12 regulars at even on/off, one weak depth player.
    rows = [skater(i, toi5=36000.0, xgf=10.0, xga=10.0) for i in range(1, 13)]
    rows.append(skater(99, toi5=3600.0, xgf=0.5, xga=2.0))
    out = {g.player_id: g for g in season_gar(rows)}
    assert out[99].gar == pytest.approx(0.0, abs=1e-9)  # replacement by definition
    assert out[99].total < 0
    assert all(out[i].gar > 0 for i in range(1, 13))
    assert out[1].gar_per_60 == pytest.approx(out[1].gar / 10)


def test_on_off_effect_is_shared_by_the_skaters_on_the_ice():
    team = {
        ("AAA", "5on5"): _TeamTotals(7200, 4.0, 3.0),
        ("AAA", "4on5"): _TeamTotals(7200, 4.0, 3.0),
    }
    r = SkaterSeason(
        1,
        S,
        "AAA",
        "F",
        3600.0,
        {"5on5": SituationRow(3600, 3.0, 1.0), "4on5": SituationRow(3600, 3.0, 1.0)},
    )
    c = components(r, team, Params())
    assert c["ev_offense"] == pytest.approx(2.0 / 5)
    assert c["penalty_kill"] == pytest.approx(1.0 / 4)


def test_puck_is_measured_against_the_position_average():
    rows = [
        skater(1, takeaways=10, giveaways=40),  # average carrier: -30 per hour
        skater(2, takeaways=20, giveaways=40),  # better than average
        skater(3, takeaways=0, giveaways=40),
    ]
    out = {g.player_id: g for g in season_gar(rows, Params(goals_per_puck_event=0.1))}
    assert out[1].components["puck"] == pytest.approx(0.0)
    assert out[2].components["puck"] == pytest.approx(1.0)
    assert out[3].components["puck"] == pytest.approx(-1.0)


def test_defence_merits_are_off_by_default():
    rows = [skater(1, blocks=50, dz_starts=300), skater(2, blocks=10, oz_starts=300)]
    out = {g.player_id: g for g in season_gar(rows)}
    assert all(out[i].components[c] == 0.0 for i in (1, 2) for c in ("blocks", "usage"))


def test_blocks_and_hard_minutes_above_position_average():
    rows = [
        skater(1, pos="D", blocks=50, dz_starts=300, oz_starts=100),
        skater(2, pos="D", blocks=10, dz_starts=100, oz_starts=300),
    ]
    p = Params(goals_per_block=0.02, goals_per_dz_start=0.01)
    out = {g.player_id: g for g in season_gar(rows, p)}
    assert out[1].components["blocks"] == pytest.approx(20 * 0.02)  # avg 30 per hour
    assert out[2].components["blocks"] == pytest.approx(-20 * 0.02)
    assert out[1].components["usage"] == pytest.approx(200 * 0.01)  # avg net 0
    assert out[2].components["usage"] == pytest.approx(-200 * 0.01)


def test_high_danger_against_gets_extra_weight():
    team = {("AAA", "5on5"): _TeamTotals(7200, 4.0, 3.0, 2.0)}
    r = SkaterSeason(1, S, "AAA", "D", 3600.0, {"5on5": SituationRow(3600, 2.0, 1.0, 0.5)})
    c = components(r, team, Params(hd_extra=0.5))
    # off-ice high danger 1.5 per hour vs 0.5 on -> 1.0 goal, shared by 5, times 0.5
    assert c["hd_defense"] == pytest.approx(0.1)


def test_individual_offence_counts_above_position_average():
    rows = [skater(1, xgoals=12.0, primary_assists=20), skater(2, xgoals=4.0, primary_assists=6)]
    default = {g.player_id: g for g in season_gar(rows)}
    assert default[1].components["shooting"] == pytest.approx(4.0 * 0.8)
    assert default[1].components["playmaking"] == pytest.approx(7 * 0.5)
    off = {
        g.player_id: g
        for g in season_gar(rows, Params(credit_per_ixg=0, goals_per_primary_assist=0))
    }
    assert off[1].components["shooting"] == 0.0 and off[1].components["playmaking"] == 0.0
    p = Params(credit_per_ixg=0.5, goals_per_primary_assist=0.25)
    on = {g.player_id: g for g in season_gar(rows, p)}
    # Position average for an hour each: 8 ixG, 13 primary assists.
    assert on[1].components["shooting"] == pytest.approx(4 * 0.5)
    assert on[2].components["shooting"] == pytest.approx(-4 * 0.5)
    assert on[1].components["playmaking"] == pytest.approx(7 * 0.25)


def _grow(pid, team, hours, total, pos="F", repl_rate=-0.5, sid=S):
    from nhl_model.gar import GarRow

    toi = hours * 3600
    repl = repl_rate * hours
    return GarRow(pid, sid, team, pos, toi, {}, total, repl, total - repl)


def test_role_levels_use_depth_regulars_by_team():
    from nhl_model.gar import role_levels

    # One team, 14 F: ranks 7-12 play 10 h and total -1 each (-0.1 per hour).
    rows = [_grow(i, "AAA", 20 - i, 0.0) for i in range(6)]
    rows += [_grow(10 + i, "AAA", 10, -1.0) for i in range(6)]
    rows += [_grow(20 + i, "AAA", 2, -1.0) for i in range(2)]
    lv = role_levels(rows)["F"]
    assert lv.fringe == pytest.approx(-0.5)
    assert lv.depth == pytest.approx(-0.1)
    assert lv.depth_hours == pytest.approx(10)


def test_role_replacement_charges_the_depth_rate_beyond_depth_hours():
    from nhl_model.gar import RoleLevel, with_role_replacement

    lv = {"F": RoleLevel(fringe=-0.5, depth=-0.1, depth_hours=10)}
    top, depth = with_role_replacement([_grow(1, "AAA", 20, 0.0), _grow(2, "AAA", 8, 0.0)], lv)
    # 10 h at -0.5 and 10 h at -0.1: replacement -6, GAR 6 (was 10 at the fringe rate).
    assert top.replacement == pytest.approx(-6.0)
    assert top.gar == pytest.approx(6.0)
    assert depth.gar == pytest.approx(4.0)  # all inside depth hours: unchanged
    # A season half played halves the depth hours.
    (half,) = with_role_replacement([_grow(1, "AAA", 10, 0.0)], lv, share=0.5)
    assert half.gar == pytest.approx(5 * 0.5 + 5 * 0.1)


def test_role_replacement_never_lowers_the_bar():
    from nhl_model.gar import RoleLevel, with_role_replacement

    lv = {"F": RoleLevel(fringe=-0.5, depth=-0.9, depth_hours=10)}
    (r,) = with_role_replacement([_grow(1, "AAA", 20, 0.0)], lv)
    assert r.gar == pytest.approx(10.0)


def test_d_offence_floor_only_lifts_defencemen():
    # Two D and two F; the low shooter of each position sits below his position average.
    rows = [
        skater(1, pos="D", xgoals=1.0, primary_assists=1.0),
        skater(2, pos="D", xgoals=5.0, primary_assists=5.0),
        skater(3, pos="F", xgoals=1.0, primary_assists=1.0),
        skater(4, pos="F", xgoals=5.0, primary_assists=5.0),
    ]
    base = {r.player_id: r.components for r in season_gar(rows)}
    floor = {r.player_id: r.components for r in season_gar(rows, Params(d_offence_floor=True))}
    assert base[1]["shooting"] < 0 and base[1]["playmaking"] < 0
    assert floor[1]["shooting"] == 0 and floor[1]["playmaking"] == 0
    assert floor[2]["shooting"] == base[2]["shooting"] > 0  # above average: unchanged
    assert floor[3] == base[3]  # forwards untouched


def test_rapm_ev_replaces_on_off_with_rapm_times_5v5_hours():
    rows = with_rapm([skater(1, toi5=7200.0), skater(2)], {1: (0.3, -0.2)})
    assert rows[1].rapm_xgf60 is None
    c = components(rows[0], {}, Params(rapm_ev=True))
    assert c["ev_offense"] == pytest.approx(0.6)  # 0.3 per 60 x 2 h
    assert c["ev_defense"] == pytest.approx(0.4)  # 0.2 fewer against per 60 x 2 h
    off = components(rows[0], {}, Params())
    assert off["ev_offense"] == 0.0  # the candidate is off by default
