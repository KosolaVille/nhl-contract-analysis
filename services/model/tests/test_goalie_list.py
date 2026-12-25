"""Goalies on the free agents list, from the fade file and the database's own seasons."""

from dataclasses import replace
from datetime import date

import pytest
from nhl_model import goalie_list as gl
from nhl_model import goalie_next as gn
from nhl_model.features import age_on
from test_goalie_next import LAST, _league, _sid

TARGET = _sid(LAST)
CAPS = {_sid(y): (80e6 + 3e6 * (y - 2015), 775_000.0) for y in range(2015, LAST + 3)}


def _contract(cid, pid, start, years, hit, status="UFA", signed=None):
    return {
        "contract_id": cid,
        "player_id": pid,
        "signing_date": signed or date(start, 7, 1),
        "start_season": _sid(start),
        "length_years": years,
        "cap_hit": hit,
        "signing_status": status,
        "expiry_status": None,
    }


@pytest.fixture(scope="module")
def world():
    seasons, births = _league(seed=5)

    def age_of(pid, sid):
        return age_on(births.get(pid), sid)

    complete = {s: r for s, r in seasons.items() if s < TARGET}
    study, _, _ = gl.fit_study(gn.centred(complete), age_of)
    db = {s: r for s, r in seasons.items() if s >= _sid(2015)}
    before = {r.player_id for r in seasons[_sid(LAST - 3)]}
    pids = [r.player_id for r in seasons[TARGET]]
    contracts = [
        _contract(i, pid, LAST - 2, 3, 5e6 if i % 2 == 0 else 1.5e6)
        for i, pid in enumerate(pids)
        if pid in before
    ]
    return db, births, contracts, study


def _run(world, contracts=None, study=None, db=None):
    seasons, births, base, fitted = world
    return gl.goalie_next_contracts(
        db or seasons, contracts or base, births, CAPS, TARGET, 0.4, study or fitted
    )


def test_file_round_trip_changes_no_price(world):
    study = world[3]
    back = gl.parse_study(gl.dump_study(study))
    assert back.before.keys() == study.before.keys()
    assert min(back.before) == gl.FIRST_KEPT and max(back.before) == TARGET
    a, b = _run(world), _run(world, study=back)
    assert len(a.rows) > 20
    for x, y in zip(a.rows, b.rows, strict=True):
        assert y.contract.deserved.best_term == x.contract.deserved.best_term
        assert y.contract.deserved.aav == pytest.approx(x.contract.deserved.aav, rel=0.01)
        assert y.contract.likely.aav == pytest.approx(x.contract.likely.aav, rel=0.01)


def test_rows_hold_what_the_list_needs(world):
    got = _run(world)
    assert got.test.passed  # pay follows the job in the simulation
    for g in got.rows:
        n, b = g.contract, g.basis
        assert n.position_group == "G" and n.extension is None
        assert n.deserved.years[0].season_id == _sid(LAST + 1)
        assert 1 <= n.deserved.best_term <= gn.YOUNG_TERM
        assert 1 <= n.likely.term <= gl.MAX_TERM and isinstance(n.likely.term, int)
        assert b.low <= n.deserved.aav <= b.high
        assert b.games > 0 and 0 < b.signal < 1
        assert g.level.edge == pytest.approx(b.signal * g.level.raw_edge)


def test_a_signed_deal_is_judged_by_what_was_known_then(world):
    """Spoiling every season and fit from the signing on must not move the deal."""
    db, births, contracts, study = world
    s = _sid(LAST - 2)

    def deals(seasons, st):
        every = gn.centred(seasons)
        return gl.signed_deals(
            every,
            {k: gn.team_xg(r) for k, r in every.items()},
            contracts,
            CAPS,
            lambda pid, sid: age_on(births.get(pid), sid),
            st,
            160.0,
        )

    spoilt = {
        k: [replace(r, goals={d: 3 * g for d, g in r.goals.items()}) if i % 2 else r]
        for k, rs in db.items()
        if k >= s
        for i, r in enumerate(rs)
    }
    bad = gn.Fade(
        {("starter", None, 0): (0.1, 99), ("backup", None, 0): (0.1, 99)},
        {0: 0},
        {},
        {},
        {("starter", None, 0): 0.6, ("backup", None, 0): 0.3},
    )
    late = {k: replace(v, fade=bad) if k > s else v for k, v in study.before.items()}
    assert deals(db, study) == deals({**db, **spoilt}, replace(study, before=late))
    # The same spoiling one season earlier is seen.
    early = {k: replace(v, fade=bad) for k, v in study.before.items()}
    assert deals(db, study) != deals(db, replace(study, before=early))


def test_extensions_double_contracts_and_goalies_without_games(world):
    db, births, contracts, _ = world
    first, second = contracts[0]["player_id"], contracts[1]["player_id"]
    more = [
        *contracts,
        _contract(900, first, LAST + 1, 4, 4e6, signed=date(LAST, 9, 1)),
        _contract(901, second, LAST, 1, 1e6),  # a second deal ending now: the later one counts
        _contract(902, 999_999, LAST, 1, 1e6),  # never played in the NHL
    ]
    got = _run(world, more)
    rows = {g.contract.player_id: g.contract for g in got.rows}
    assert rows[first].extension.contract_id == 900 and rows[first].extension.term == 4
    assert rows[second].contract_id == 901 and rows[second].extension is None
    assert got.unseen == [999_999]
    assert len(got.rows) == len(rows)


def test_too_few_deals_gives_no_list(world):
    got = _run(world, world[2][:5])
    assert got.rows == [] and got.test is None


def test_a_season_complete_but_not_refitted_uses_the_latest_fit(world):
    study = world[3]
    assert study.at(_sid(LAST + 2)) is study.before[TARGET]
    assert study.at(_sid(2010)) is None


def test_games_count_this_season_and_the_three_before(world):
    db, births, contracts, study = world
    pid = contracts[0]["player_id"]
    want = sum(
        r.games for s, rs in db.items() if s >= _sid(LAST - 3) for r in rs if r.player_id == pid
    )
    row = next(g for g in _run(world).rows if g.contract.player_id == pid)
    assert row.basis.games == want


def test_range_width_moves_between_the_roles(world):
    """Only the misses of the roles differ: a goalie between them gets a range between."""
    study = world[3]
    miss = {(role, n): v for role, v in (("starter", 20.0), ("backup", 5.0)) for n in range(1, 6)}
    now = study.at(TARGET)
    # The simulated goalies sit at the typical workloads; move those apart to get some between.
    wide = {k: 0.0 if k[0] == "backup" else 1.0 for k in now.fade.centre}
    fade = replace(now.fade, centre=wide)
    before = study.before | {TARGET: replace(now, fade=fade)}
    rows = _run(world, study=replace(study, before=before, miss=miss)).rows
    got = [(g.level.share, g.basis.high - g.contract.deserved.aav) for g in rows]
    assert len({round(w, 1) for w, _ in got}) > 1
    unit = got[0][1] / (5 + 15 * got[0][0])
    for share, half in got:
        assert half == pytest.approx(unit * (5 + 15 * share))


def test_the_committed_file_loads():
    study = gl.load_study()
    fade = study.before[max(study.before)].fade
    assert fade.kept.keys() == fade.centre.keys() == fade.usual.keys()
