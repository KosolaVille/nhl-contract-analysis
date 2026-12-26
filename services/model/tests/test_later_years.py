from datetime import date

import pytest
from nhl_model import later_years as ly
from nhl_model.aging import AGE_RANGE, age_change
from nhl_model.gar import COMPONENTS, GarRow
from nhl_model.later_years import Later

SEASONS = [y * 10000 + y + 1 for y in range(2008, 2026)]


def row(pid, sid, rate, pos="F", toi=72_000.0):
    comps = {c: 0.0 for c in COMPONENTS} | {"ev_offense": rate * toi / 3600}
    return GarRow(pid, sid, "AAA", pos, toi, comps, rate * toi / 3600, 0.0, rate * toi / 3600)


def step(age):
    """The truth in these tests: 0.05 up at 20, 0.10 down at 30, 0.12 down a year at 35."""
    return -0.10 - 0.015 * (age - 30) if age < 30 else -0.10 - 0.004 * (age - 30)


def outcomes(pos="F", offset=0.0):
    return [
        Later(20152016, 20162017 + 10001 * k, pos, age, k, 20.0,
              offset + sum(step(age + i) for i in range(k)))
        for age in range(20, 38)
        for k in range(6)
        for _ in range(3)
    ]  # fmt: skip


def test_the_yearly_steps_are_found():
    curve = ly.fit_steps(outcomes())["F"]
    for age in (20, 27, 30, 35):
        assert curve[age] == pytest.approx(step(age), abs=1e-6)
    assert set(curve) == set(AGE_RANGE)


def test_an_error_in_the_first_year_is_not_taken_for_aging():
    assert ly.fit_steps(outcomes(offset=0.3))["F"] == pytest.approx(ly.fit_steps(outcomes())["F"])


def test_too_few_seasons_give_no_curve():
    assert ly.fit_steps(outcomes()[:50]) == {"F": {}, "D": {}}


def test_a_player_who_left_the_league_counts_as_zero():
    births = {1: date(1985, 1, 1), 2: date(1985, 1, 1)}
    full = SEASONS[5:]  # after the lockout season
    gar = {s: [row(1, s, 0.5), row(2, s, 0.5)] for s in full[:5]}
    gar[full[5]] = [row(1, full[5], 0.5)]
    rows = [r for r in ly.later_seasons(gar, births) if r.season == full[5]]
    stayed = [r.miss for r in rows if r.miss == pytest.approx(0.0, abs=1e-9)]
    left = [r.miss for r in rows if r.miss == pytest.approx(-0.5)]
    assert len(stayed) == len(left) == 3  # projected after the 3rd, 4th and 5th season
    assert len(rows) == 6


def test_a_short_season_counts_as_a_full_one():
    births = {1: date(1990, 1, 1)}
    gar = {s: [row(1, s, 0.5)] for s in SEASONS[:8]}
    short = 20122013
    gar[short] = [row(1, short, 0.5, toi=72_000 * 48 / 82)]
    for r in ly.later_seasons(gar, births):
        assert r.miss == pytest.approx(0.0, abs=1e-9)
        assert r.hours == pytest.approx(20.0)


def test_the_curve_for_a_season_never_saw_it():
    births = {p: date(1980 + p % 15, 1, 1) for p in range(60)}
    gar = {
        s: [row(p, s, 0.5 - 0.02 * (i + p % 3)) for p in range(60)] for i, s in enumerate(SEASONS)
    }
    target = 20202021
    before = ly.fit_before(ly.later_seasons(gar, births), [target])[target]
    assert before["F"]
    changed = {
        s: rows if s < target else [row(r.player_id, s, 9.0) for r in rows]
        for s, rows in gar.items()
    }
    assert ly.fit_before(ly.later_seasons(changed, births), [target])[target] == before


def test_curve_for_takes_the_newest_one_known_by_then():
    curves = {20202021: {"F": {30: -0.1}}, 20222023: {"F": {30: -0.2}}}
    assert ly.curve_for(20212022, curves) == curves[20202021]
    assert ly.curve_for(20262027, curves) == curves[20222023]
    assert ly.curve_for(20182019, curves) is None


def test_the_file_survives_a_round_trip():
    curve = ly.fit_steps(outcomes() + outcomes("D"))
    back = ly.parse_curves(ly.dump_curves({20262027: curve}))[20262027]
    for pos in ("F", "D"):
        assert back[pos] == pytest.approx(curve[pos], abs=1e-5)


def test_the_saved_file_covers_the_season_and_declines_with_age():
    curve = ly.curve_for(20262027, ly.load_curves())
    for pos in ("F", "D"):
        assert set(curve[pos]) == set(AGE_RANGE)
        assert age_change(curve, pos, 20, 24) > 0 > age_change(curve, pos, 31, 35)


def test_read_history(tmp_path):
    cols = ("playerId,name,team,position,situation,icetime,OnIce_F_xGoals,OnIce_A_xGoals,"
            "OnIce_A_highDangerxGoals,I_F_goals,I_F_xGoals,penaltiesDrawn,penalties,"
            "I_F_takeaways,I_F_giveaways,I_F_primaryAssists")  # fmt: skip
    lines = [cols]
    for pid, pos in ((1, "C"), (2, "D"), (3, "G")):
        for sit in ("all", "5on5"):
            lines.append(f"{pid},N,AAA,{pos},{sit},60000,40,40,10,10,12,5,5,20,20,10")
    (tmp_path / "mp_skaters_2010.csv").write_text("\n".join(lines), encoding="utf-8")
    (tmp_path / "players_lookup.csv").write_text(
        "playerId,name,birthDate\n1,N,1984-05-06\n2,N,\n", encoding="utf-8"
    )
    gar, births = ly.read_history(tmp_path)
    assert {(r.player_id, r.position_group) for r in gar[20102011]} == {(1, "F"), (2, "D")}
    assert births == {1: date(1984, 5, 6)}
