"""Goalie valuation end to end: MoneyPuck goalie rows -> goalie model -> saved -> API."""

from __future__ import annotations

import random
import sys
from datetime import date

import psycopg
import pytest
from fastapi.testclient import TestClient
from nhl_model.goalies import DANGERS
from nhl_model.pipeline import run_goalies
from nhl_model.repository import (
    load_birth_dates,
    load_caps,
    load_contracts,
    load_goalie_players,
    load_goalie_seasons,
    save_forecast,
    save_goalie_test,
    save_next_contracts,
    save_values,
)
from nhl_model.valuation import Market
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

SHARE = {"low_danger": 0.3, "medium_danger": 0.3, "high_danger": 0.4}
YEARS = range(2016, 2026)  # complete seasons 2016-17 .. 2025-26


def _rows(rng: random.Random, starter_edge: float = 0.0):
    """32 teams x 3 goalies with a fixed talent each; goals near Poisson around xG."""
    for t in range(32):
        for g in range(3):
            pid = 100 + t * 3 + g
            talent = rng.gauss(0.0, 0.04) + (starter_edge if g == 0 else 0.0)
            for y in YEARS:
                xg = (140.0, 80.0, 20.0)[g]
                row = {"pid": pid, "season": y * 10000 + y + 1, "team": f"T{t:02d}"}
                row["toi"] = (3000, 1800, 500)[g] * 60.0
                for d in DANGERS:
                    mu = xg * SHARE[d] * (1 - talent)
                    row[f"{d}_xg"] = xg * SHARE[d]
                    row[f"{d}_goals"] = max(0, round(rng.gauss(mu, mu**0.5)))
                yield row


@pytest.fixture(scope="module")
def client(make_database, reader_url_for):
    from nhl_core.config import get_settings

    url = make_database()
    with psycopg.connect(url, row_factory=dict_row) as conn:
        conn.execute(
            "INSERT INTO core.team (team_abbrev, name, conference) VALUES ('TOR', 'Toronto', 'Eastern')"
        )
        conn.execute(
            "INSERT INTO core.player (player_id, first_name, last_name, position, "
            "current_team_abbrev) VALUES (100, 'Test', 'Starter', 'G', 'TOR'), "
            "(900, 'Test', 'Unseen', 'G', 'TOR')"
        )
        for pid in (100, 900):
            conn.execute(
                """INSERT INTO contracts.contract (player_id, signing_date, start_season,
                       length_years, cap_hit, signing_status, approved_by)
                   VALUES (%s, %s, 20252026, 3, 5000000, 'UFA', 'ville')""",
                (pid, date(2025, 7, 1)),
            )
        conn.cursor().executemany(
            """INSERT INTO core.moneypuck_goalie_season (player_id, season_id, game_type,
                   situation, team, games_played, icetime_sec, low_danger_xgoals,
                   medium_danger_xgoals, high_danger_xgoals, low_danger_goals,
                   medium_danger_goals, high_danger_goals, data)
               VALUES (%(pid)s, %(season)s, 2, 'all', %(team)s, 50, %(toi)s,
                       %(low_danger_xg)s, %(medium_danger_xg)s, %(high_danger_xg)s,
                       %(low_danger_goals)s, %(medium_danger_goals)s, %(high_danger_goals)s,
                       %(data)s)""",
            [r | {"data": Jsonb({})} for r in _rows(random.Random(7))],
        )
        seasons = load_goalie_seasons(conn)
        assert len(seasons) == len(YEARS) and len(seasons[20252026]) == 96
        g = run_goalies(
            seasons,
            load_contracts(conn),
            load_goalie_players(conn),
            load_caps(conn),
            20262027,
            Market(0.01, 0.0, 100),
        )
        assert g.test.passed
        save_goalie_test(conn, 20262027, g.test, {"n_valued": len(g.valued)})
        save_values(
            conn,
            20262027,
            g.market,
            0.0,
            g.valued,
            {},
            None,
            g.season_view,
            g.to_date_view,
            g.contract_view,
        )
        conn.commit()
        pytest.goalie_run = g

    mp = pytest.MonkeyPatch()
    mp.setenv("READONLY_DATABASE_URL", reader_url_for(url))
    get_settings.cache_clear()
    from nhl_api.main import app

    with TestClient(app) as c:
        yield c
    mp.undo()
    get_settings.cache_clear()


def test_goalie_value_card(client):
    v = client.get("/api/v1/players/100/value").json()
    assert v["status"] == "valued" and v["position_group"] == "G"
    assert {k for k, _ in v["factors"]} <= set(DANGERS) | {"replacement"}
    assert v["breakeven"] == []
    assert {"contract", "to_date"} <= set(v["views"])
    # A goalie with a contract but no MoneyPuck season is still "goalie" (not valued).
    assert client.get("/api/v1/players/900/value").json()["status"] == "goalie"


def test_goalie_values_list(client):
    rows = client.get("/api/v1/values", params={"position": "G"}).json()
    assert [r["player_id"] for r in rows] == [100]
    assert rows[0]["position_group"] == "G"
    assert client.get("/api/v1/values", params={"position": "F"}).json() == []
    assert pytest.goalie_run.skipped == 1


def _goalie_database(make_database) -> str:
    """96 goalies with ten seasons; 31 of them on deals that end after 2026-27."""
    url = make_database()
    with psycopg.connect(url) as conn:
        conn.execute(
            "INSERT INTO core.team (team_abbrev, name, conference) VALUES ('TOR', 'Toronto', 'Eastern')"
        )
        conn.execute(
            "INSERT INTO core.player (player_id, first_name, last_name, position, birth_date, "
            "current_team_abbrev) SELECT i, 'Test', 'G' || i, 'G', "
            "date '1990-01-01' + (i % 12) * 365, 'TOR' FROM generate_series(100, 195) i"
        )
        conn.execute(
            """INSERT INTO contracts.contract (player_id, signing_date, start_season,
                   length_years, cap_hit, signing_status, approved_by)
               SELECT i, date '2024-07-01', 20242025, 3, (ARRAY[1000000, 6000000, 3000000])[i % 3 + 1],
                      'UFA', 'ville' FROM generate_series(100, 130) i"""
        )
        conn.cursor().executemany(
            """INSERT INTO core.moneypuck_goalie_season (player_id, season_id, game_type,
                   situation, team, games_played, icetime_sec, low_danger_xgoals,
                   medium_danger_xgoals, high_danger_xgoals, low_danger_goals,
                   medium_danger_goals, high_danger_goals, data)
               VALUES (%(pid)s, %(season)s, 2, 'all', %(team)s, 50, %(toi)s,
                       %(low_danger_xg)s, %(medium_danger_xg)s, %(high_danger_xg)s,
                       %(low_danger_goals)s, %(medium_danger_goals)s, %(high_danger_goals)s,
                       '{}')""",
            list(_rows(random.Random(7), 0.08)),
        )
    return url


def test_goalie_study_reads_only(make_database, monkeypatch, capsys, tmp_path):
    """The command prints the study from the database plus files, and writes nothing."""
    from nhl_core.config import get_settings
    from nhl_model import cli, goalie_list, goalie_study

    monkeypatch.setattr(goalie_study, "N_BOOT", 50)
    url = _goalie_database(make_database)
    head = "playerId,season,name,team,situation,games_played,icetime," + ",".join(
        f"{d}Danger{k}" for k in ("xGoals", "Goals") for d in ("low", "medium", "high")
    )
    old = [head, "7,2014,Old Goalie,TOR,all,60,200000,40,40,60,35,40,58"]
    old.append("7,2014,Old Goalie,TOR,5on5,60,150000,30,30,45,25,30,48")
    (tmp_path / "mp_goalies_2014.csv").write_text("\n".join(old))
    (tmp_path / "births.csv").write_text("player_id,name,birth_date\n7,Old Goalie,1980-02-03\n")

    monkeypatch.setenv("DATABASE_URL", url)
    get_settings.cache_clear()
    monkeypatch.setattr(sys, "argv", ["nhl-model"])
    fade = tmp_path / "fade.json"
    cli.main(["goalie-study", "--history", str(tmp_path), "--save-fade", str(fade)])
    get_settings.cache_clear()
    out = capsys.readouterr().out
    assert "20142015..20252026, 65 goalies, age unknown 0" in out
    assert "contract ends after 20262027 (31)" in out
    assert max(goalie_list.load_study(fade).before) == 20262027
    with psycopg.connect(url) as conn:
        assert conn.execute("SELECT count(*) FROM model.goalie_test").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM model.contract_value").fetchone()[0] == 0


def test_goalies_on_the_free_agents_list(make_database, reader_url_for, monkeypatch, tmp_path):
    """The model's goalie rows are saved with the skaters' and served by the API."""
    from nhl_core.config import get_settings
    from nhl_model import cli, goalie_list, goalie_next
    from nhl_model.features import age_on

    url = _goalie_database(make_database)
    with psycopg.connect(url, row_factory=dict_row) as conn:
        conn.execute(
            """INSERT INTO contracts.contract (player_id, signing_date, start_season,
                   length_years, cap_hit, signing_status, approved_by)
               VALUES (103, '2026-10-01', 20272028, 4, 4000000, 'UFA', 'ville')"""
        )
        births = load_birth_dates(conn)
        study, _, _ = goalie_list.fit_study(
            goalie_next.centred(load_goalie_seasons(conn)),
            lambda pid, sid: age_on(births.get(pid), sid),
        )
        path = tmp_path / "fade.json"
        path.write_text(goalie_list.dump_study(study))
        saved = goalie_list.load_study(path)
        monkeypatch.setattr(goalie_list, "load_study", lambda: saved)
        got = cli._goalie_next(conn, 20262027, load_caps(conn), None)
        assert got.test.passed
        assert save_next_contracts(conn, 20262027, [], None, got) == 31
        # The forecast history keeps the goalies' ranges too.
        run_id, _, kept = save_forecast(conn, 20262027, {})
        same = conn.execute(
            """SELECT count(*) AS n FROM model.forecast_next_contract f
                 JOIN model.next_contract n USING (player_id, goalie_basis)
                WHERE f.run_id = %s""",
            (run_id,),
        ).fetchone()
        assert kept == same["n"] == 31

    monkeypatch.setenv("READONLY_DATABASE_URL", reader_url_for(url))
    get_settings.cache_clear()
    from nhl_api.main import app

    with TestClient(app) as c:

        def rows(**params):
            return c.get("/api/v1/next-contracts", params={"limit": 100, **params}).json()

        goalies = rows(position="G", order="likely")
        assert len(goalies) == 30 and 103 not in {r["player_id"] for r in goalies}
        assert all(r["position"] == "G" and r["nhl_games"] == 150 for r in goalies)
        likely = [float(r["likely_aav"]) for r in goalies]
        assert likely == sorted(likely, reverse=True)
        assert rows(position="F") == []

        card = c.get("/api/v1/players/100/next-contract").json()
        assert card["likely_status"] == "public" and card["comparables"] == []
        b = card["goalie_basis"]
        assert float(b["low"]) <= float(card["deserved_aav"]) <= float(b["high"])
        assert c.get("/api/v1/players/103/next-contract").json()["extended"]

        # A failed test hides the market guess, and only that.
        with psycopg.connect(url) as conn:
            conn.execute("UPDATE model.next_contract_goalie_test SET passed = false")
        hidden = rows(position="G", order="gap")
        assert len(hidden) == 30 and all(r["likely_aav"] is None for r in hidden)
        assert rows(position="G", experimental=True)[0]["likely_aav"] is not None

        # A run without goalies takes them, and their test, off the list.
        with psycopg.connect(url, row_factory=dict_row) as conn:
            save_next_contracts(conn, 20262027, [], None)
            gone = conn.execute("SELECT count(*) AS n FROM model.next_contract_goalie_test")
            assert gone.fetchone()["n"] == 0
        assert rows() == []
    get_settings.cache_clear()
