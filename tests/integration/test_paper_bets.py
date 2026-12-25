"""From saved odds and a forecast to a settled paper bet."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from nhl_core.db import connect
from nhl_ingest import odds
from nhl_model import paper_bets

SEASON = 20262027
MORNING = datetime(2026, 12, 26, 9, 0, tzinfo=UTC)
START = datetime(2026, 12, 27, 0, 0, tzinfo=UTC)
MIN = timedelta(minutes=1)


class FakeOdds:
    def __init__(self, total_line=6.5, home_price=2.2, books=4):
        self.calls = 0
        self.total_line, self.home_price, self.books = total_line, home_price, books

    def upcoming(self):
        self.calls += 1

        def two(key, a, b, pa=None, pb=None):
            points = ({}, {}) if pa is None else ({"point": pa}, {"point": pb})
            return {"key": key, "outcomes": [{"name": n, "price": p} | x for (n, p), x in
                                             zip((a, b), points, strict=True)]}  # fmt: skip

        tor, bos, line = "Toronto Maple Leafs", "Boston Bruins", self.total_line
        away = round(1 / (1.04 - 1 / self.home_price), 3)
        book = [
            two("h2h", (tor, self.home_price), (bos, away)),
            two("spreads", (tor, 3.1), (bos, 1.4), -1.5, 1.5),
            two("totals", ("Over", 1.91), ("Under", 1.91), line, line),
        ]
        event = {
            "home_team": tor, "away_team": bos, "commence_time": "2026-12-27T00:08:00Z",
            "bookmakers": [{"key": f"book{i}", "markets": book} for i in range(self.books)],
        }  # fmt: skip
        return [event], 400


def add_game(conn, gid, start, home_win=0.6, goals=6.4):
    conn.execute(
        """INSERT INTO core.game (game_id, season_id, game_type, game_date, start_time_utc,
               home_team, away_team, game_state) VALUES (%s, %s, 2, %s, %s, 'TOR', 'BOS', 'FUT')""",
        (gid, SEASON, start.date(), start),
    )
    conn.execute(
        """INSERT INTO model.game_forecast (game_id, season_id, built_at, home_win, detail)
           VALUES (%s, %s, %s, %s, %s)""",
        (gid, SEASON, MORNING - 30 * MIN, home_win, json.dumps({"goals": goals} if goals else {})),
    )


@pytest.fixture
def url(make_database):
    url = make_database()
    with psycopg.connect(url) as conn:
        conn.execute(
            """INSERT INTO core.team (team_abbrev, name) VALUES ('TOR', 'Toronto'), ('BOS', 'Boston')"""
        )
        add_game(conn, 2026020500, START)
        add_game(conn, 2026020600, START + timedelta(days=6))  # the same teams again
    return url


def bets(conn, gid=2026020500):
    return {
        r["market"]: r
        for r in conn.execute("SELECT * FROM model.paper_bet WHERE game_id = %s", (gid,)).fetchall()
    }


def test_a_bet_is_decided_once_and_settled(url, reader_url_for):
    with connect(url) as conn:
        source = FakeOdds()
        assert odds.run_odds(conn, source, MORNING)
        assert not odds.run_odds(conn, source, MORNING + 5 * MIN)
        assert source.calls == 1
        assert conn.execute("SELECT DISTINCT game_id FROM core.game_odds").fetchall() == [
            {"game_id": 2026020500}
        ]
        assert paper_bets.run(conn, SEASON, MORNING + MIN) == {
            "settled": 0, "markets": 3, "bets": 1 + sum(
                b["bet"] is not None for k, b in bets(conn).items() if k != "winner"),
        }  # fmt: skip
        first = bets(conn)
        model = paper_bets.load_model()
        for kind, p, line in (
            ("puck_line", model.puck_line(0.6, -1.5), -1.5),
            ("total", model.total(6.4, 6.5)[0], 6.5),
        ):
            b = first[kind]
            assert (float(b["point"]), float(b["p_model"])) == (line, pytest.approx(p, abs=1e-4))
            gain = {"a": p * float(b["price_a"]) - 1, "b": (1 - p) * float(b["price_b"]) - 1}
            best = max(gain, key=gain.get)
            assert b["bet"] == (best if gain[best] >= 0.03 else None)
        w = first["winner"]
        assert (w["bet"], float(w["price_a"]), float(w["p_model"])) == ("a", 2.2, 0.6)
        assert float(w["edge"]) == pytest.approx(0.32)

        # The forecast changes and the price falls: the bet stays, the closing odds are kept.
        conn.execute("UPDATE model.game_forecast SET home_win = 0.4")
        assert odds.run_odds(conn, FakeOdds(total_line=6.0, home_price=1.8), START - 10 * MIN)
        assert paper_bets.run(conn, SEASON, START - 9 * MIN)["markets"] == 0
        assert bets(conn) == first

        # Not settled while the game is on.
        assert paper_bets.run(conn, SEASON, START + 60 * MIN)["settled"] == 0
        conn.execute(
            """UPDATE core.game SET game_state = 'OFF', home_score = 4, away_score = 3,
                   last_period_type = 'SO' WHERE game_id = 2026020500"""
        )
        assert paper_bets.run(conn, SEASON, START + 600 * MIN)["settled"] == 3
        done = bets(conn)
        w = done["winner"]
        assert (w["outcome"], float(w["profit"])) == ("a", 1.2)
        assert float(w["p_close"]) == pytest.approx((1 / 1.8) / 1.04, abs=1e-3)
        assert done["puck_line"]["outcome"] == "b"  # by one goal
        assert done["total"]["outcome"] == "a"  # seven goals, line 6.5
        # The line moved to 6, where it was even: at 6.5 over is less likely than that.
        assert 0.3 < float(done["total"]["p_close"]) < 0.5
        assert len(paper_bets.summary(conn, SEASON)) == 3
        assert paper_bets.run(conn, SEASON, START + 700 * MIN)["settled"] == 0
    with connect(reader_url_for(url)) as conn:
        assert len(bets(conn)) == 3


def test_only_the_morning_odds_and_the_games_of_the_day(url):
    with connect(url) as conn:
        add_game(conn, 2026020700, START + timedelta(hours=17))  # the day after
        # Closing odds: no morning call, so no bets. The night call sees the next day's game too.
        for now in (START - 10 * MIN, START + timedelta(hours=2)):
            odds.run_odds(conn, FakeOdds(), now, force=True)
            assert paper_bets.run(conn, SEASON, now + MIN)["markets"] == 0
        conn.execute("DELETE FROM core.odds_fetch")
        odds.run_odds(conn, FakeOdds(), MORNING)
        conn.execute(
            """INSERT INTO core.game_odds SELECT 2026020700, fetched_at, book, market, point,
                   price_a, price_b FROM core.game_odds WHERE game_id = 2026020500"""
        )
        assert paper_bets.run(conn, SEASON, MORNING + MIN)["markets"] == 3
        assert bets(conn, 2026020700) == {}


def test_a_failed_call_counts_and_is_tried_once_more(url):
    class Broken:
        calls = 0

        def upcoming(self):
            self.calls += 1
            return [{"home_team": "Toronto Maple Leafs", "away_team": "Boston Bruins"}], 1

    source = Broken()
    with connect(url) as conn:
        for i in range(12):
            try:
                odds.run_odds(conn, source, MORNING + 5 * i * MIN)
            except KeyError:
                conn.rollback()
        assert source.calls == 2
        rows = conn.execute("SELECT ok FROM core.odds_fetch").fetchall()
        assert [r["ok"] for r in rows] == [False, False]
        # A first call that failed does not cost the day its bets.
        conn.execute("DELETE FROM core.odds_fetch WHERE fetched_at > %s", (MORNING,))
        assert odds.run_odds(conn, FakeOdds(), MORNING + 5 * MIN)
        assert paper_bets.run(conn, SEASON, MORNING + 6 * MIN)["markets"] == 3


def test_no_bets_on_old_odds_an_old_forecast_or_a_started_game(url):
    with connect(url) as conn:
        odds.run_odds(conn, FakeOdds(), MORNING)
        assert paper_bets.run(conn, SEASON, MORNING + 60 * MIN)["markets"] == 0
        conn.execute(
            "UPDATE core.game SET start_time_utc = %s WHERE game_id = 2026020500", (MORNING,)
        )
        assert paper_bets.run(conn, SEASON, MORNING + MIN)["markets"] == 0  # started
        conn.execute(
            "UPDATE core.game SET start_time_utc = %s WHERE game_id = 2026020500", (START,)
        )
        conn.execute("UPDATE model.game_forecast SET built_at = %s", (MORNING - 21 * 60 * MIN,))
        assert paper_bets.run(conn, SEASON, MORNING + MIN)["markets"] == 0
        # made before this column existed: no total, the other two as usual
        conn.execute(
            "UPDATE model.game_forecast SET detail = '{}', built_at = %s", (MORNING - MIN,)
        )
        assert paper_bets.run(conn, SEASON, MORNING + MIN)["markets"] == 2


def test_a_postponed_game_returns_the_bets(url):
    with connect(url) as conn:
        odds.run_odds(conn, FakeOdds(), MORNING)
        paper_bets.run(conn, SEASON, MORNING + MIN)
        conn.execute(
            "UPDATE core.game SET start_time_utc = %s WHERE game_id = 2026020500",
            (START + timedelta(days=40),),
        )
        assert paper_bets.run(conn, SEASON, START + 600 * MIN)["settled"] == 3
        w = bets(conn)["winner"]
        assert (w["outcome"], w["profit"], w["p_close"]) == ("void", 0, None)
        assert paper_bets.summary(conn, SEASON) == []


def test_a_late_result_leaves_the_bets_open(url):
    with connect(url) as conn:
        odds.run_odds(conn, FakeOdds(), MORNING)
        paper_bets.run(conn, SEASON, MORNING + MIN)
        assert paper_bets.run(conn, SEASON, START + timedelta(days=9))["settled"] == 0


def test_too_few_books_is_no_market(url):
    with connect(url) as conn:
        odds.run_odds(conn, FakeOdds(books=2), MORNING)
        assert paper_bets.run(conn, SEASON, MORNING + MIN)["markets"] == 0
