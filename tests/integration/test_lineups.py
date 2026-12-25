"""Boxscores into core.game_player, and the team lineup the API builds from them."""

from __future__ import annotations

import json

import psycopg
import pytest
from fastapi.testclient import TestClient
from nhl_ingest import boxscores
from nhl_ingest import gamefeeds as gf
from nhl_ingest import repository as repo
from psycopg.rows import dict_row

from .conftest import FIXTURES, FixtureSource

GAME = 2026020031
SEASON = 20262027
BOX = json.loads((FIXTURES / f"boxscore_{GAME}.json").read_text("utf-8"))
MIN_SALARY = 850_000


def _seed(conn) -> None:
    conn.execute(
        "INSERT INTO core.season (season_id, league_min_salary) VALUES (%s, %s)"
        " ON CONFLICT (season_id) DO UPDATE SET league_min_salary = EXCLUDED.league_min_salary",
        (SEASON, MIN_SALARY),
    )
    conn.execute(
        "INSERT INTO core.team (team_abbrev, nhl_team_id, name, conference) VALUES"
        " ('TOR', 10, 'Toronto', 'Eastern'), ('BOS', 6, 'Boston', 'Eastern'),"
        " ('MTL', 8, 'Montreal', 'Eastern')"
    )
    conn.cursor().executemany(
        "INSERT INTO core.game (game_id, season_id, game_type, game_date, home_team, away_team,"
        " home_score, away_score, game_state) VALUES (%s, %s, %s, %s, %s, %s, 4, 2, %s)",
        [
            (GAME, SEASON, 2, "2026-10-05", "TOR", "BOS", "OFF"),
            (GAME + 1, SEASON, 2, "2026-10-07", "TOR", "BOS", "LIVE"),
            (2026010001, SEASON, 1, "2026-09-20", "TOR", "BOS", "FINAL"),  # preseason
        ],
    )


@pytest.fixture(scope="module")
def db(make_database):
    url = make_database()
    with psycopg.connect(url, row_factory=dict_row) as conn:
        _seed(conn)
        conn.commit()
    return url


def test_boxscores_load_finished_games_once(db):
    with psycopg.connect(db, row_factory=dict_row) as conn:
        web = FixtureSource({boxscores.boxscore_endpoint(GAME): BOX})
        result = boxscores.run_boxscores(conn, web)
        assert result.status == "success", result.errors
        assert web.calls == [boxscores.boxscore_endpoint(GAME)]  # not the live one or preseason
        n = conn.execute("SELECT count(*) AS n FROM core.game_player").fetchone()["n"]
        assert n == result.stats["player_rows"] == 40
        boxscores.run_boxscores(conn, web)
        assert len(web.calls) == 1


def test_a_failed_boxscore_leaves_nothing_and_is_tried_again(make_database):
    with psycopg.connect(make_database(), row_factory=dict_row) as conn:
        _seed(conn)
        conn.commit()
        half = BOX | {"gameState": "LIVE"}
        result = boxscores.run_boxscores(
            conn, FixtureSource({boxscores.boxscore_endpoint(GAME): half})
        )
        assert result.status == "failed"
        assert conn.execute("SELECT count(*) AS n FROM core.game_player").fetchone()["n"] == 0
        assert repo.games_without_players(conn, SEASON, boxscores.FINISHED) == [GAME]


def test_missing_shift_charts_are_asked_again_only_for_the_newest_games(db):
    with psycopg.connect(db, row_factory=dict_row) as conn:
        assert [g["game_id"] for g in repo.games_for_lines(conn, SEASON, 10, 2)] == [GAME]
        stats = FixtureSource({gf.shifts_endpoint(GAME): {"data": [], "total": 0}})
        web = FixtureSource({gf.pbp_endpoint(GAME): {"plays": []}})
        result = boxscores.run_lineup_feeds(conn, stats, web)
        assert result.stats["games_no_shifts"] == 1
        assert len(repo.games_for_lines(conn, SEASON, 10, 2)) == 1
        assert repo.games_for_lines(conn, SEASON, 10, 0) == []


# ---------------------------------------------------------------- the API
def _forward(i: int) -> int:
    return 9000200 + i


@pytest.fixture(scope="module")
def client(db, reader_url_for):
    """Toronto played with forwards 0-11 and defence 20-25. Forward 0 is not on file, forward 1
    has no contract on file, and star 300 and goalie 340 did not dress."""
    from nhl_core.config import get_settings

    with psycopg.connect(db, row_factory=dict_row) as conn:
        boxscores.run_boxscores(conn, FixtureSource({boxscores.boxscore_endpoint(GAME): BOX}))
        people = [(_forward(i), "LCR"[i % 3]) for i in range(1, 12)]
        people += [(_forward(20 + i), "D") for i in range(6)]
        people += [(9000300, "C"), (9000340, "G"), (9000240, "G"), (9000241, "G")]
        for n, (pid, pos) in enumerate(people):
            conn.execute(
                "INSERT INTO core.player (player_id, first_name, last_name, position,"
                " shoots_catches, current_team_abbrev) VALUES (%s, 'Test', %s, %s, %s, 'TOR')",
                (pid, f"P{pid}", pos, "LR"[n % 2]),
            )
            conn.execute(
                "INSERT INTO core.roster_entry (season_id, team_abbrev, player_id)"
                " VALUES (%s, 'TOR', %s)",
                (SEASON, pid),
            )
            if pid == _forward(1):
                continue
            value = {9000300: 15_000_000, 9000340: 9_000_000}.get(pid, 2_000_000)
            cid = conn.execute(
                "INSERT INTO contracts.contract (player_id, start_season, length_years, cap_hit,"
                " signing_status, status, approved_by)"
                " VALUES (%s, %s, 2, 1000000, 'UFA', 'active', 'ville') RETURNING contract_id",
                (pid, SEASON),
            ).fetchone()["contract_id"]
            conn.execute(
                "INSERT INTO model.contract_value (contract_id, season_id, player_id, cap_hit,"
                " projected_gar, gar_low, gar_high, value, value_low, value_high, surplus,"
                " category, factors, components) VALUES (%(c)s, %(s)s, %(p)s, 1000000, 2, 1, 3,"
                " %(v)s, %(v)s, %(v)s, 1000000, 'Fair', '[]', '{}')",
                {"c": cid, "s": SEASON, "p": pid, "v": value},
            )
        conn.execute(
            "INSERT INTO model.skater_gar (player_id, season_id, toi_sec, components, total,"
            " replacement, gar) VALUES (%s, %s, 30000, '{}', 3, 0, 3)",
            (_forward(1), SEASON),
        )
        conn.execute(
            "INSERT INTO core.skater_season_stats (player_id, season_id, game_type, league,"
            " sequence, games_played, toi_per_game_sec) VALUES (%s, %s, 2, 'NHL', 1, 30, 1000)",
            (_forward(1), SEASON),
        )
        ids = "".join(str(_forward(i)) for i in (1, 2, 3))
        conn.execute(
            "INSERT INTO core.moneypuck_line (season_id, game_type, team, line_id, situation,"
            " games_played, icetime_sec, xgoals_pct, data)"
            " VALUES (%s, 2, 'TOR', %s, '5on5', 9, 5400, 0.561, '{}')",
            (SEASON, ids),
        )
        # A whole shift chart in which forwards 1-3, 4-6, 7-9 and 10, 11, 0 play together.
        trios = [(1, 2, 3), (4, 5, 6), (7, 8, 9), (10, 11, 0)]
        shifts = []
        for turn in range(120):
            t = turn * 30
            skaters = [_forward(i) for i in trios[turn % 4]]
            skaters += [_forward(20 + 2 * (turn % 3)), _forward(21 + 2 * (turn % 3))]
            other = [p - 100 for p in skaters]
            for team, ids_ in ((10, [*skaters, 9000241]), (6, [*other, 9000140])):
                shifts += [
                    gf.Shift(GAME, p, team, t // 1200 + 1, t, t + 30) for p in ids_
                ]  # fmt: skip
        repo.replace_game_feed(conn, GAME, SEASON, 2, 10, 6, shifts, [], "ok")
        conn.commit()

    mp = pytest.MonkeyPatch()
    mp.setenv("READONLY_DATABASE_URL", reader_url_for(db))
    get_settings.cache_clear()
    from nhl_api.main import app

    with TestClient(app) as c:
        yield c
    mp.undo()
    get_settings.cache_clear()


def _ids(unit: dict) -> set[int]:
    return {p["player_id"] - 9000200 for p in unit["players"]}


def test_latest_lineup_has_the_lines_of_the_shift_chart(client):
    latest = client.get("/api/v1/teams/tor/lineup").json()["latest"]
    assert latest["lines_from"] == "shifts"
    assert (latest["game"]["game_id"], latest["game"]["away_team"]) == (GAME, "BOS")
    lines = [_ids(u) for u in latest["forwards"]]
    assert sorted(map(sorted, lines)) == [[0, 10, 11], [1, 2, 3], [4, 5, 6], [7, 8, 9]]
    assert [_ids(u) for u in latest["defence"]] == [{20, 21}, {22, 23}, {24, 25}]
    assert [p["player_id"] for p in latest["goalies"]] == [9000241, 9000240]
    first = next(u for u in latest["forwards"] if _ids(u) == {1, 2, 3})
    assert (first["games_together"], float(first["xgoals_pct"])) == (9, 0.561)
    assert [p["slot"] for p in first["players"]] == ["LW", "C", "RW"]


def test_players_without_a_contract_or_a_page_are_shown_honestly(client):
    latest = client.get("/api/v1/teams/TOR/lineup").json()["latest"]
    people = {p["player_id"] - 9000200: p for u in latest["forwards"] for p in u["players"]}
    assert people[1]["value_estimated"] and float(people[1]["value"]) == 2_000_000
    assert not people[0]["has_page"] and people[1]["has_page"]
    assert people[0]["value"] is None and people[0]["last_name"] == "Player0"
    assert latest["unvalued"] == 1
    assert float(latest["skater_value"]) == 17 * 2_000_000 + MIN_SALARY


def test_best_lineup_brings_in_the_star_and_the_better_goalie(client):
    data = client.get("/api/v1/teams/TOR/lineup").json()
    best = data["best"]
    assert "9000300" in {str(p["player_id"]) for p in best["forwards"][0]["players"]}
    assert best["goalies"][0]["player_id"] == 9000340
    assert [p["player_id"] for p in data["missing"]] == [9000300, 9000340]
    # the star takes the place of the player without a page
    assert float(data["best_gain"]) == 15_000_000 - MIN_SALARY


def test_team_without_games_and_unknown_team(client):
    empty = client.get("/api/v1/teams/MTL/lineup").json()
    assert empty["latest"] is None and empty["best"] is None and empty["missing"] == []
    assert client.get("/api/v1/teams/XXX/lineup").status_code == 404
