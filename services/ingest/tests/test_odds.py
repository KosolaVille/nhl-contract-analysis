"""The saved answer follows The Odds API's documentation (v4, read 2026-12-25)."""

import logging
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from nhl_ingest import odds
from nhl_ingest.odds import PlayerQuote, Quote


def at(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute, tzinfo=UTC)


def test_only_two_way_bets_are_read(load):
    (event,) = odds.parse_odds(load("odds_nhl.json"))  # an unknown team is left out
    assert (event.home, event.away, event.start) == ("TOR", "MTL", at(27, 0, 10))
    assert event.quotes == (
        Quote("pinnacle", "winner", 0.0, 1.68, 2.3),
        Quote("pinnacle", "total", 6.5, 1.95, 1.93),
    )


@pytest.mark.parametrize(
    "name, abbrev",
    [("St. Louis Blues", "STL"), ("St Louis Blues", "STL"), ("Columbus Blue Jackets", "CBJ"),
     ("Winnipeg Jets", "WPG"), ("Utah Hockey Club", "UTA"), ("Utah Mammoth", "UTA"),
     ("Los Angeles Kings", "LAK"), ("Vegas Golden Knights", "VGK"), ("Boston", None)],
)  # fmt: skip
def test_team_names(name, abbrev):
    assert odds.team_abbrev(name) == abbrev


def test_all_teams_have_a_name():
    assert len(set(odds.NICKNAMES.values())) == 32


def test_the_starts_that_cover_the_most_games_are_chosen():
    starts = [at(26, 18), at(27, 0), at(27, 0), at(27, 0, 30), at(27, 1), at(27, 1), at(27, 2),
              at(27, 3), at(27, 3)]  # fmt: skip
    assert odds.closing_times(starts) == [at(27, 0), at(27, 1)]
    # one game each: the earlier ones get the calls
    assert odds.closing_times([at(26, h) for h in (23, 18, 20)]) == [at(26, 18), at(26, 20)]
    assert odds.closing_times([]) == []


def test_one_call_in_the_morning_and_one_before_the_games():
    starts = [at(27, 0), at(27, 0, 30)]
    assert not odds.is_due(at(26, 8, 55), starts, {})
    assert odds.is_due(at(26, 9), starts, {})
    morning = {at(26, 9): True}
    assert not odds.is_due(at(26, 9, 5), starts, morning)
    assert not odds.is_due(at(26, 23, 45), starts, morning)
    assert odds.is_due(at(26, 23, 50), starts, morning)
    assert not odds.is_due(at(26, 23, 55), starts, morning | {at(26, 23, 50): True})
    assert not odds.is_due(at(27, 0), starts, morning)  # started
    assert not odds.is_due(at(26, 9), [], {})  # no games
    assert not odds.is_due(at(26, 16), starts, {})  # too late for the morning call


@pytest.mark.parametrize("ok, asked", [(True, 3), (False, 3)])
def test_never_more_than_three_calls_a_day(ok, asked):
    starts = [at(26, 18) + timedelta(hours=h) for h in range(10)]
    calls, now = {}, at(26, 9)
    while now < at(27, 9):
        if odds.is_due(now, starts, calls):
            calls[now] = ok
        now += timedelta(minutes=5)
    assert len(calls) == asked
    # leaves a credit for each game of the busiest month, about 240
    assert len(calls) * odds.CREDITS_PER_CALL * 31 <= 500 - 250


def test_extra_calls_by_hand_use_up_the_day():
    starts = [at(27, 0)]
    calls = {at(26, 10, m): True for m in range(2)}
    assert odds.is_due(at(26, 23, 50), starts, calls)
    assert not odds.is_due(at(26, 23, 50), starts, calls | {at(26, 11): True})


def client(handler):
    http = httpx.Client(base_url="https://odds.test", transport=httpx.MockTransport(handler))
    return odds.OddsClient("", "SECRET", http)


def test_the_calls_ask_one_region():
    asked = []

    def answer(request):
        asked.append(request.url)
        return httpx.Response(200, json=[], headers={"x-requests-remaining": "497"})

    assert client(answer).upcoming() == ([], 497)
    q = asked[0].params
    assert (q["regions"], q["markets"], q["oddsFormat"]) == ("eu", "h2h,totals", "decimal")


def test_the_player_call_asks_one_market_of_one_game():
    asked = []

    def answer(request):
        asked.append(request.url)
        return httpx.Response(200, json={}, headers={"x-requests-remaining": "400"})

    assert client(answer).player_odds("a1") == ({}, 400)
    assert asked[0].path == "/v4/sports/icehockey_nhl/events/a1/odds"
    assert (asked[0].params["regions"], asked[0].params["markets"]) == (
        "us",
        "player_shots_on_goal",
    )


def test_player_lines_keep_a_missing_side(load):
    assert odds.parse_player_odds(load("odds_nhl_players.json")) == [
        PlayerQuote("draftkings", "shots", "Auston Matthews", 3.5, 1.87, 1.91),
        PlayerQuote("draftkings", "shots", "Nick Suzuki", 2.5, 2.1, 1.71),
        PlayerQuote("fanduel", "shots", "Auston Matthews", 3.5, 1.83, None),
    ]
    assert odds.parse_player_odds({}) == []


def test_player_odds_are_asked_an_hour_before_and_again_only_if_none_came():
    start = at(27, 0)
    due = [odds.player_odds_due(start - timedelta(minutes=m), start, tries)
           for m, tries in ((61, 0), (60, 0), (55, 1), (40, 1), (35, 2), (20, 2), (5, 3), (0, 0))]  # fmt: skip
    assert due == [False, True, False, True, False, True, False, False]


def refuse(request):
    raise httpx.ConnectError("no route", request=request)


@pytest.mark.parametrize("handler", [lambda r: httpx.Response(401), refuse])
def test_the_key_is_never_logged_or_in_an_error(handler, caplog):
    caplog.set_level(logging.DEBUG)
    with pytest.raises(odds.OddsError) as e:
        client(handler).upcoming()
    assert e.value.__context__ is None and e.value.__cause__ is None
    assert "SECRET" not in str(e.value) + caplog.text
