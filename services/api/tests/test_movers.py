from datetime import UTC, datetime, timedelta

import pytest
from nhl_api.movers import add_up, comparable, game_days, reasons, step_changes, week_steps

NOW = datetime(2027, 1, 2, 2, 5, tzinfo=UTC)


def run(days_ago: float, version: str = "a", price: float = 0.02, **kw) -> dict:
    return {
        "run_at": NOW - timedelta(days=days_ago),
        "season_id": 20262027,
        "params": {"model_version": version, "logics": []},
        "cap": 104_000_000,
        "market": {"F": {"price_pct": price, "ev_pct": 0.0}, "D": {"price_pct": 0.03}},
    } | kw


def test_a_new_model_is_not_a_players_doing():
    assert comparable(run(1), run(0))
    assert not comparable(run(1), run(0, version="b"))
    assert not comparable(run(1), run(0, cap=113_500_000))
    assert not comparable(run(1), run(0, params={"model_version": "a", "logics": ["trend"]}))


def test_a_jump_in_prices_or_a_new_position_is_not_either():
    assert comparable(run(1), run(0, price=0.0203))
    assert not comparable(run(1), run(0, price=0.021))
    goalies = run(0)["market"] | {"G": {"price_pct": 0.01}}
    assert not comparable(run(1), run(0, market=goalies))


def test_a_tiny_price_of_an_hour_may_move_a_lot():
    def job(sh: float) -> dict:
        return run(0, market={"D": {"price_pct": 0.03, "sh_pct": sh}})

    assert comparable(job(0.0), job(0.000001))
    assert not comparable(job(0.0), job(0.0001))


def row(value: float, gar: float = 4.0, seasons: float = 3, pos: str = "F", left: int = 1) -> dict:
    return {
        "seasons_left": left,
        "value": value,
        "gar": gar,
        "seasons": seasons,
        "position_group": pos,
    }


def test_drifting_prices_are_taken_out():
    a, b = run(1), run(0, price=0.0202)
    # 4 goals at 0.02 % of the cap more a goal: 83 200 of the 100 000 is the price.
    got = step_changes(a, b, {1: row(9_170_000), 2: row(20_800_000)}, {1: row(9_270_000), 2: row(20_800_000)})  # fmt: skip
    assert got == {1: pytest.approx(16_800), 2: 0.0}
    # A defenceman's minutes have a price of their own: 2 % of the 4 M$ they are worth.
    a = run(1, market={"D": {"price_pct": 0.02, "ev_pct": 0.0001}})
    b = run(0, market={"D": {"price_pct": 0.02, "ev_pct": 0.000102}})
    before, after = {1: row(4_770_000, 0, pos="D")}, {1: row(4_850_000, 0, pos="D")}
    assert step_changes(a, b, before, after)[1] == pytest.approx(80_000 - 4e6 * (1 - 1 / 1.02))


def test_a_corrected_contract_is_no_move():
    assert step_changes(run(1), run(0), {1: row(5e6)}, {1: row(6e6, seasons=5)}) == {}


def test_a_night_when_everyone_goes_the_same_way_is_left_out():
    runs = [run(d) | {"run_id": 2 - d} for d in (2, 1, 0)]
    steps, _ = week_steps(runs)
    start = {i: row(5e6) for i in range(100)}
    games = {i: row(5e6 + (100_000 if i % 2 else -100_000)) for i in range(100)}
    later_cap = {i: row(float(r["value"]) + 300_000) for i, r in games.items()}
    counted, total = add_up(steps, {0: start, 1: games, 2: later_cap})
    assert counted == steps[:1]
    assert total[1] == 100_000 and total[2] == -100_000


def test_a_later_cap_is_seen_though_short_deals_do_not_move_with_it():
    steps, _ = week_steps([run(1) | {"run_id": 0}, run(0) | {"run_id": 1}])
    start = {i: row(5e6, left=1 if i < 60 else 5) for i in range(150)}
    after = {
        i: row(
            5e6 + (300_000 if i >= 60 else 100_000 if i % 2 else -100_000), left=1 if i < 60 else 5
        )
        for i in range(150)
    }
    assert add_up(steps, {0: start, 1: after}) == ([], {})


def test_the_week_goes_on_after_the_model_changed():
    runs = [run(d, version="a" if d > 3 else "b") for d in range(6, -1, -1)]
    steps, left_out = week_steps(runs)
    assert len(steps) == 5 and left_out == 1
    assert all(a["params"] == b["params"] for a, b in steps)


def test_only_seven_days_whatever_the_minute_of_the_run():
    steps, _ = week_steps([run(d + 0.01 * d) for d in range(10, -1, -1)])
    assert len(steps) == 7
    assert week_steps([]) == ([], 0)
    assert week_steps([run(0)]) == ([], 0)


def test_the_night_run_knows_the_games_before_the_evening_under_way():
    assert game_days(NOW).isoformat() == "2027-01-01"  # 9 pm in New York


def test_reasons_go_the_way_the_value_went():
    parts = {"ev_offense": 0.8, "powerplay": 0.3, "finishing": -0.9, "blocks": 0.01, "puck": 0.1}
    assert reasons(400_000, parts) == [("ev_offense", 0.8), ("powerplay", 0.3)]
    assert reasons(-400_000, parts) == [("finishing", -0.9)]


def test_ice_time_is_one_reason_and_age_is_none():
    parts = {"replacement": -0.6, "role": -0.3, "aging": -2.0, "powerplay": -0.2}
    assert reasons(-1, parts) == [("ice_time", -0.9), ("powerplay", -0.2)]
