"""Game feeds for RAPM (shift charts, play-by-play, MoneyPuck shots and lines) against a
real database."""

from __future__ import annotations

import io
import json
import zipfile
from datetime import date

import psycopg
import pytest
from nhl_ingest import gamefeeds as gf
from nhl_ingest.games import run_game_feeds, run_moneypuck_lines, run_moneypuck_shots
from psycopg.rows import dict_row

from .conftest import FIXTURES, FixtureSource

SEASON = 20242025
GAME = 2024020001
TODAY = date(2025, 6, 1)


def _json(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text("utf-8"))


def _sources(fail_second_game: bool = True) -> tuple[FixtureSource, FixtureSource]:
    stats = FixtureSource(
        {
            gf.games_endpoint(SEASON): _json("stats_games_20242025.json"),
            gf.shifts_endpoint(GAME): _json("shiftcharts_2024020001.json"),
        }
    )
    web = FixtureSource({gf.pbp_endpoint(GAME): _json("pbp_2024020001.json")})
    if not fail_second_game:
        stats.overrides[gf.shifts_endpoint(2024020002)] = {"data": [], "total": 0}
        web.overrides[gf.pbp_endpoint(2024020002)] = {"plays": []}
    return stats, web


class FakeMoneyPuck:
    def __init__(self, texts: dict[str, str], blobs: dict[str, bytes]):
        self.texts, self.blobs = texts, blobs

    def get_text(self, path: str) -> str:
        return self.texts[path]

    def get_bytes(self, url: str) -> bytes:
        return self.blobs[url]


@pytest.fixture
def fresh_db(make_database):
    return make_database()


def test_game_feeds_load_and_resume(fresh_db):
    with psycopg.connect(fresh_db, row_factory=dict_row) as conn:
        stats, web = _sources()
        result = run_game_feeds(conn, stats, web, [SEASON], today=TODAY)
        # game 2 has no fixture: recorded as failed, the run is partial
        assert result.status == "partial"
        assert result.stats["games_ok"] == 1 and result.stats["games_failed"] == 1
        feeds = {
            r["game_id"]: r for r in conn.execute("SELECT * FROM core.nhl_game_feed").fetchall()
        }
        assert feeds[GAME]["status"] == "ok" and feeds[GAME]["shift_rows"] == 3
        assert (feeds[GAME]["home_team_id"], feeds[GAME]["away_team_id"]) == (10, 6)
        assert feeds[2024020002]["status"] == "failed"
        n = conn.execute("SELECT count(*) AS n FROM core.nhl_pbp_event").fetchone()["n"]
        assert n == 4

        # second run: the loaded game is skipped, the failed one retried
        stats, web = _sources(fail_second_game=False)
        result = run_game_feeds(conn, stats, web, [SEASON], today=TODAY)
        assert gf.shifts_endpoint(GAME) not in stats.calls
        assert result.stats["games_no_shifts"] == 1
        n = conn.execute("SELECT count(*) AS n FROM core.nhl_shift").fetchone()["n"]
        assert n == 3


def test_game_feeds_skip_future_games(fresh_db):
    with psycopg.connect(fresh_db, row_factory=dict_row) as conn:
        stats, web = _sources()
        result = run_game_feeds(conn, stats, web, [SEASON], today=date(2024, 10, 8))
        assert result.status == "success" and sum(result.stats.values()) == 0


def test_moneypuck_shots_and_lines(fresh_db):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("shots_2024.csv", (FIXTURES / "moneypuck_shots_2024.csv").read_text("utf-8"))
    mp = FakeMoneyPuck(
        {gf.moneypuck_lines_path(2024): (FIXTURES / "moneypuck_lines_2024.csv").read_text("utf-8")},
        {gf.moneypuck_shots_url(2024): buf.getvalue()},
    )
    with psycopg.connect(fresh_db, row_factory=dict_row) as conn:
        for _ in range(2):  # idempotent
            assert run_moneypuck_shots(conn, mp, [2024]).status == "success"
        rows = conn.execute("SELECT * FROM core.moneypuck_shot ORDER BY shot_id").fetchall()
        assert [r["shot_id"] for r in rows] == [0, 1, 2]
        assert rows[1]["game_id"] == GAME and float(rows[1]["x_goal"]) == pytest.approx(0.215)

        assert run_moneypuck_lines(conn, mp, [2024]).status == "success"
        line = conn.execute(
            "SELECT * FROM core.moneypuck_line WHERE position = 'pairing'"
        ).fetchone()
        assert line["name"] == "Rielly-McCabe" and line["data"]["xGoalsFor"] == "44.0"
