"""Bookmaker odds from the answer to the database, and how often they are asked."""

from __future__ import annotations

import contextlib
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from nhl_core.config import Settings
from nhl_core.db import connect
from nhl_ingest import cli, odds

GAME, OTHER = 2026020500, 2026020501
MORNING = datetime(2026, 12, 26, 9, 0, tzinfo=UTC)
START = datetime(2026, 12, 27, 0, 0, tzinfo=UTC)
MIN = timedelta(minutes=1)


def event(eid, home, away):
    return {"id": eid, "home_team": home, "away_team": away,
            "commence_time": "2026-12-27T00:08:00Z", "bookmakers": [{"key": "book", "markets": [
                {"key": "h2h", "outcomes": [{"name": home, "price": 1.8}, {"name": away, "price": 2.1}]},
                {"key": "totals", "outcomes": [{"name": "Over", "price": 1.91, "point": 6.5},
                                               {"name": "Under", "price": 1.92, "point": 6.5}]}]}]}  # fmt: skip


def shots(player):
    outcomes = [{"name": "Over", "description": player, "price": 1.9, "point": 2.5}]
    market = {"key": "player_shots_on_goal", "outcomes": outcomes}
    return {"bookmakers": [{"key": "draftkings", "markets": [market]}]}


class FakeOdds:
    def __init__(self, players=None):
        self.players = players or {}
        self.games = 0
        self.asked = []

    def upcoming(self):
        self.games += 1
        return self.events(), 400

    def events(self):
        return [event("e1", "Toronto Maple Leafs", "Boston Bruins"),
                event("e2", "Montréal Canadiens", "Ottawa Senators")]  # fmt: skip

    def player_odds(self, event_id):
        self.asked.append(event_id)
        answer = self.players.get(event_id, {})
        if isinstance(answer, Exception):
            raise answer
        return answer, 399


@pytest.fixture
def url(make_database):
    url = make_database()
    with psycopg.connect(url) as conn:
        for t in ("TOR", "BOS", "MTL", "OTT"):
            conn.execute("INSERT INTO core.team (team_abbrev, name) VALUES (%s, %s)", (t, t))
        for gid, home, away, start in (
            (GAME, "TOR", "BOS", START),
            (OTHER, "MTL", "OTT", START),
            (2026020600, "TOR", "BOS", START + timedelta(days=6)),  # the same teams again
        ):
            conn.execute(
                """INSERT INTO core.game (game_id, season_id, game_type, game_date, start_time_utc,
                       home_team, away_team, game_state)
                   VALUES (%s, 20262027, 2, %s, %s, %s, %s, 'FUT')""",
                (gid, start.date(), start, home, away),
            )
    return url


def test_the_day_of_two_games(url, reader_url_for):
    source = FakeOdds({"e1": shots("Auston Matthews"), "e2": shots("Nick Suzuki")})
    with connect(url) as conn:
        now = MORNING
        while now < START + 60 * MIN:
            odds.run_odds(conn, source, now)
            now += 5 * MIN
        assert source.games == 2  # the morning and ten minutes before the start
        assert source.asked == ["e1", "e2"]
    with connect(reader_url_for(url)) as conn:
        rows = conn.execute(
            """SELECT game_id, market, point::float, price_a::float, price_b::float
                 FROM core.game_odds WHERE fetched_at = %s ORDER BY game_id, market""",
            (START - 10 * MIN,),
        ).fetchall()
        assert [tuple(r.values()) for r in rows] == [
            (g, *q) for g in (GAME, OTHER) for q in (("total", 6.5, 1.91, 1.92), ("winner", 0, 1.8, 2.1))
        ]  # fmt: skip
        rows = conn.execute(
            """SELECT p.game_id, player_name, price_over::float, price_under, fetched_at
                 FROM core.player_odds p JOIN core.player_odds_fetch USING (game_id) ORDER BY 1"""
        ).fetchall()
        assert [tuple(r.values()) for r in rows] == [
            (GAME, "Auston Matthews", 1.9, None, START - 60 * MIN),
            (OTHER, "Nick Suzuki", 1.9, None, START - 60 * MIN),
        ]


def test_one_game_without_player_odds_does_not_stop_the_other(url):
    source = FakeOdds({"e1": odds.OddsError("HTTP 500"), "e2": shots("Nick Suzuki")})
    failed = []
    with connect(url) as conn:
        for m in range(75, -10, -5):
            try:
                assert odds.run_player_odds(conn, source, START - m * MIN) == 0
            except odds.OddsError:
                failed.append(m)
        assert failed == [60, 40, 20]
        assert source.asked == ["e1", "e2", "e1", "e1"]
        rows = conn.execute(
            "SELECT tries, answered FROM core.player_odds_fetch ORDER BY game_id"
        ).fetchall()
        assert [tuple(r.values()) for r in rows] == [(3, False), (1, True)]


def test_a_failed_game_call_counts_and_does_not_cost_the_player_odds(url):
    class Broken(FakeOdds):
        def upcoming(self):
            self.games += 1
            return [{"home_team": "Toronto Maple Leafs", "away_team": "Boston Bruins"}], 1

    source = Broken({"e1": shots("Auston Matthews")})
    with connect(url) as conn:
        for i in range(12):
            with contextlib.suppress(KeyError):
                odds.run_odds(conn, source, MORNING + 5 * i * MIN)
        assert source.games == 2
        rows = conn.execute("SELECT ok FROM core.odds_fetch").fetchall()
        assert [r["ok"] for r in rows] == [False, False]
        conn.execute("DELETE FROM core.odds_fetch")
        with pytest.raises(KeyError):
            odds.run_odds(conn, source, START - 10 * MIN)
        assert "e1" in source.asked


UNREADABLE = {"bookmakers": [{"key": "x", "markets": [{"key": "player_shots_on_goal", "outcomes": [
    {"name": "Yes", "price": 1.9}]}]}]}  # fmt: skip
TOO_BIG = shots("Auston Matthews")
TOO_BIG["bookmakers"][0]["markets"][0]["outcomes"][0]["point"] = 1000


@pytest.mark.parametrize("bad", [UNREADABLE, TOO_BIG])
def test_a_paid_answer_is_never_bought_twice(url, bad, caplog):
    source = FakeOdds({"e1": bad, "e2": shots("Nick Suzuki")})
    with connect(url) as conn:
        for m in range(60, 0, -5):
            if m == 60:  # the script has to see it
                with pytest.raises(odds.OddsError):
                    odds.run_player_odds(conn, source, START - m * MIN)
            else:
                odds.run_player_odds(conn, source, START - m * MIN)
        assert source.asked == ["e1", "e2"]
        rows = conn.execute("SELECT DISTINCT game_id FROM core.player_odds").fetchall()
        assert [r["game_id"] for r in rows] == [OTHER]
    assert str(GAME) in caplog.text


def test_a_moved_playoff_game_is_asked_again(url):
    source = FakeOdds({"e1": shots("Auston Matthews")})
    with connect(url) as conn:
        conn.execute("UPDATE core.game SET game_type = 3")
        assert odds.run_odds(conn, source, START - 60 * MIN)
        assert odds.run_game_odds(conn, source, START - 10 * MIN)
        later = START + timedelta(hours=20)
        conn.execute("UPDATE core.game SET start_time_utc = %s WHERE game_id = %s", (later, GAME))
        source.events = lambda: [
            event("e9", "Toronto Maple Leafs", "Boston Bruins")
            | {"commence_time": later.isoformat()}
        ]
        source.players["e9"] = shots("William Nylander")
        odds.run_player_odds(conn, source, later - 60 * MIN)
        rows = conn.execute("SELECT player_name FROM core.player_odds").fetchall()
        assert [r["player_name"] for r in rows] == ["William Nylander"]


def test_exit_codes_for_the_script(url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setattr(cli, "get_settings", Settings)
    monkeypatch.setenv("ODDS_API_KEY", "")
    assert cli.main(["odds"]) == 3
    monkeypatch.setenv("ODDS_API_KEY", "x")
    for did, code in ((True, 0), (False, 3)):
        monkeypatch.setattr(odds, "run_odds", lambda *a, _did=did, **k: _did)
        assert cli.main(["odds"]) == code
