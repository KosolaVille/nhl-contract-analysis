from datetime import UTC, date, datetime, timedelta

from nhl_api.paid_off import games_to_go, headliners, paid_status, stretches

FIRST = datetime(2027, 1, 2, 2, 5, tzinfo=UTC)  # the evening of Jan 1 in New York


def make_runs(versions: str) -> list[dict]:
    """One night a letter; '-' is a run that does not say which model made it."""
    return [
        {
            "run_id": i,
            "run_at": FIRST + timedelta(days=i),
            "season_id": 20262027,
            "params": {} if v == "-" else {"model_version": v},
            "cap": 104_000_000,
            "market": {"F": {"price_pct": 0.02}},
        }
        for i, v in enumerate(versions)
    ]


def status(versions: str, line: str) -> tuple[bool, date | None]:
    """line: a night's side of the cap hit, '+' at or over it."""
    runs = make_runs(versions)
    turns = [
        {"run_id": i, "before": i - 1 if i else None, "earned": side == "+"}
        for i, side in enumerate(line)
        if i == 0 or side != line[i - 1]
    ]
    return paid_status(turns, line[-1] == "+", stretches(runs), {r["run_id"]: r for r in runs})


def test_runs_of_one_model_are_one_stretch():
    assert list(stretches(make_runs("aabb")).values()) == [1, 1, 2, 2]
    # Two runs that do not name their model may be two models.
    assert list(stretches(make_runs("--a")).values()) == [1, 2, 3]


def test_a_pass_by_games_gets_the_day_of_the_games():
    # The second night's run knows the games of Jan 1.
    assert status("aaa", "-++") == (True, date(2027, 1, 1))
    assert status("aaa", "---") == (False, None)


def test_a_pass_before_tracking_or_by_a_new_model_has_no_day():
    assert status("aa", "++") == (True, None)
    assert status("ab", "-+") == (True, None)


def test_a_poor_week_does_not_take_it_back():
    assert status("aaaa", "-+--") == (True, date(2027, 1, 1))
    assert status("aaaa", "-+-+") == (True, date(2027, 1, 1))
    assert status("aa", "+-") == (True, None)


def test_a_new_model_that_disagrees_does():
    assert status("aab", "-+-") == (False, None)
    assert status("aabb", "-+-+") == (True, date(2027, 1, 3))
    # Under the line when the model changed, and still there after it.
    assert status("aaabb", "-+---") == (False, None)


def test_the_day_survives_a_new_model_that_agrees():
    assert status("aabb", "-+++") == (True, date(2027, 1, 1))
    assert status("aabbb", "-++--") == (True, date(2027, 1, 1))


def test_games_to_go():
    # Half of an 84-game season gone; 6 of 8 M$ takes three quarters of it.
    assert games_to_go(6e6, 8e6, 0.5, 84) == 21
    assert games_to_go(6e6, 6e6, 0.5, 84) == 42
    assert games_to_go(6e6, 5.9e6, 0.5, 84) is None
    assert games_to_go(4.01e6, 8e6, 0.5, 84) == 1


def test_headliners_keep_the_order_of_ties():
    def player(cid: int, on: date | None, to_go: int | None) -> dict:
        return {
            "contract_id": cid,
            "cap_hit": 4_000_000,
            "paid": on is not None,
            "paid_on": on,
            "games_to_go": to_go,
        }

    day = date(2027, 1, 5)
    players = [player(4, day, None), player(3, day, None), player(2, None, 6), player(1, None, 6)]
    assert [p["contract_id"] for p in headliners(players, 1)] == [4, 2]
