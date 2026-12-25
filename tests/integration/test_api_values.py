"""The public API serves model valuations (values list, player value card, model info)."""

from __future__ import annotations

from datetime import date

import psycopg
import pytest
from fastapi.testclient import TestClient
from nhl_model.gar import COMPONENTS, GarRow
from nhl_model.pipeline import run
from nhl_model.repository import (
    load_caps,
    load_contracts,
    load_gar,
    save_gar,
    save_values,
    season_progress,
)
from psycopg.rows import dict_row

PLAYERS = [  # id, name, position, cap hit, GAR per season
    (1, "Cheap", "C", 1_000_000, 12.0),
    (2, "Fair", "D", 3_000_000, 4.0),
    (3, "Pricey", "L", 9_000_000, 1.0),
    (4, "Goalie", "G", 5_000_000, None),
    (5, "Rookie", "R", 900_000, None),  # contract but no NHL history
]


@pytest.fixture(scope="module")
def client(make_database, reader_url_for):
    from nhl_core.config import get_settings

    url = make_database()
    with psycopg.connect(url, row_factory=dict_row) as conn:
        conn.execute(
            "INSERT INTO core.team (team_abbrev, name, conference) VALUES "
            "('TOR', 'Toronto', 'Eastern'), ('BOS', 'Boston', 'Eastern')"
        )
        for g in range(10):  # 2026-27 under way: 4 of 10 games played
            conn.execute(
                """INSERT INTO core.game (game_id, season_id, game_type, game_date, home_team,
                       away_team, game_state) VALUES (%s, 20262027, 2, '2026-11-01', 'TOR', 'BOS', %s)""",
                (g, "OFF" if g < 4 else "FUT"),
            )
        for pid, name, pos, hit, gar in PLAYERS:
            conn.execute(
                "INSERT INTO core.player (player_id, first_name, last_name, position, "
                "current_team_abbrev) VALUES (%s, 'Test', %s, %s, 'TOR')",
                (pid, name, pos),
            )
            conn.execute(
                """INSERT INTO contracts.contract (player_id, signing_date, start_season,
                       length_years, cap_hit, signing_status, approved_by)
                   VALUES (%s, %s, 20252026, 3, %s, 'UFA', 'ville')""",
                (pid, date(2025, 7, 1), hit),
            )
            if gar is None:
                continue
            for sid in (20222023, 20232024, 20242025, 20252026):
                comps = {c: 0.0 for c in COMPONENTS} | {"ev_offense": gar}
                group = "D" if pos == "D" else "F"
                save_gar(conn, [GarRow(pid, sid, "TOR", group, 72_000.0, comps, gar, 0.0, gar)])
        # Player 1 so far this season: 2 GAR in 0.4 of a season, 30 games.
        comps = {c: 0.0 for c in COMPONENTS} | {"ev_offense": 2.0}
        save_gar(conn, [GarRow(1, 20262027, "TOR", "F", 28_800.0, comps, 2.0, 0.0, 2.0)])
        conn.execute(
            """INSERT INTO core.nhl_skater_season (player_id, season_id, game_type, games_played,
                   goals, assists, points, toi_sec) VALUES (1, 20262027, 2, 30, 5, 5, 10, 28800)"""
        )
        # Card data: roster numbers and per-stint NHL stats (player 1 was traded mid-2025-26).
        for pid, num in ((1, 91), (2, 44), (4, 35)):
            conn.execute(
                """INSERT INTO core.roster_entry (season_id, team_abbrev, player_id,
                       sweater_number) VALUES (20262027, 'TOR', %s, %s)""",
                (pid, num),
            )
        conn.cursor().executemany(
            """INSERT INTO core.skater_season_stats (player_id, season_id, game_type, league,
                   sequence, games_played, goals, assists, points, plus_minus, toi_per_game_sec)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            [
                (1, 20252026, 2, "NHL", 1, 40, 10, 20, 30, 5, 1200),
                (1, 20252026, 2, "NHL", 2, 40, 10, 10, 20, -1, 1200),
                (1, 20252026, 3, "NHL", 3, 10, 5, 5, 10, 2, 1200),  # playoffs: left out
                (1, 20262027, 2, "NHL", 1, 30, 5, 5, 10, 3, 960),
                (1, 20242025, 2, "AHL", 1, 70, 40, 40, 80, 0, None),  # minors: left out
                (2, 20262027, 2, "NHL", 1, 10, 2, 3, 5, 0, 1200),
                (2, 20262027, 2, "NHL", 2, 10, 1, 4, 5, 0, None),  # stint without TOI
            ],
        )
        conn.execute(
            """INSERT INTO core.goalie_season_stats (player_id, season_id, game_type, league,
                   sequence, games_played, wins, shutouts, shots_against, goals_against, toi_sec)
               VALUES (4, 20262027, 2, 'NHL', 1, 10, 6, 1, 300, 24, 36000),
                      (4, 20252026, 2, 'NHL', 1, 10, 4, 0, NULL, 30, 36000)"""
        )
        conn.execute(  # Fair has signed an extension from 2028-29
            """INSERT INTO contracts.contract (player_id, start_season, length_years, cap_hit,
                   signing_status, expiry_status, approved_by)
               VALUES (2, 20282029, 4, 6500000, 'UFA', 'UFA', 'ville')"""
        )
        conn.execute(  # Cheap's later deal was voided: it is not an extension
            """INSERT INTO contracts.contract (player_id, start_season, length_years, cap_hit,
                   signing_status, status, approved_by)
               VALUES (1, 20282029, 2, 9000000, 'UFA', 'voided', 'ville')"""
        )
        progress = season_progress(conn, 20262027)
        assert progress == pytest.approx(0.4)
        r = run(load_gar(conn), load_contracts(conn), load_caps(conn), 20262027, progress=progress)
        save_values(
            conn,
            20262027,
            r.market,
            r.sigma_per60,
            r.valued,
            r.breakeven,
            progress,
            r.season_view,
            r.to_date_view,
            r.contract_view,
        )
        conn.commit()

    mp = pytest.MonkeyPatch()
    mp.setenv("READONLY_DATABASE_URL", reader_url_for(url))
    get_settings.cache_clear()
    from nhl_api.main import app

    with TestClient(app) as c:
        yield c
    mp.undo()
    get_settings.cache_clear()


def test_values_list_orders_by_surplus(client):
    best = client.get("/api/v1/values").json()
    assert [v["last_name"] for v in best] == ["Cheap", "Fair", "Pricey"]
    worst = client.get("/api/v1/values", params={"order": "worst"}).json()
    assert worst[0]["last_name"] == "Pricey"
    d = client.get("/api/v1/values", params={"position": "D"}).json()
    assert [v["position_group"] for v in d] == ["D"]
    assert client.get("/api/v1/values", params={"team": "BOS"}).json() == []
    assert client.get("/api/v1/values", params={"category": "Nope"}).status_code == 422


def test_player_value_card_and_reasons(client):
    v = client.get("/api/v1/players/1/value").json()
    assert v["status"] == "valued" and v["season_id"] == 20262027
    assert float(v["surplus"]) > 0 and v["factors"][0][0] == "ev_offense"
    assert float(v["market_estimate"]) == float(v["value"])  # UFA: no RFA saving
    assert [y["season_id"] for y in v["breakeven"]] == [20262027, 20272028]
    assert client.get("/api/v1/players/4/value").json()["status"] == "goalie"
    assert client.get("/api/v1/players/5/value").json()["status"] == "no_history"
    assert client.get("/api/v1/players/999/value").status_code == 404


def test_model_info(client):
    info = client.get("/api/v1/model").json()
    assert info["season_id"] == 20262027 and info["n_valued"] == 3


def test_player_value_shows_the_season_so_far(client):
    v = client.get("/api/v1/players/1/value").json()
    assert float(v["realized_gar"]) == pytest.approx(2.0)
    # The raw season GAR (as in the season chart) is served beside the luck-evened one.
    assert float(v["realized_gar_raw"]) == pytest.approx(2.0)
    assert v["games_played"] == 30 and float(v["season_progress"]) == pytest.approx(0.4)
    v2 = client.get("/api/v1/players/2/value").json()
    assert v2["realized_gar"] is None and v2["realized_gar_raw"] is None


def test_team_values_and_grades(client):
    rows = client.get("/api/v1/teams/TOR/values").json()
    assert {r["last_name"] for r in rows} == {"Cheap", "Fair", "Pricey"}
    grades = client.get("/api/v1/teams/grades").json()
    assert len(grades) == 1  # BOS has no valued contracts
    tor = grades[0]
    assert tor["team_abbrev"] == "TOR" and tor["rank"] == 1 and tor["grade"] == "A"
    assert tor["n_valued"] == 3 and tor["n_unvalued"] == 2  # goalie + rookie
    assert tor["best_name"] == "Test Cheap" and tor["worst_name"] == "Test Pricey"


def test_grade_cuts():
    from nhl_api.routes import grade_for

    assert [grade_for(r, 32) for r in (1, 6, 7, 12, 13, 20, 21, 26, 27, 32)] == list("AABBCCDDFF")


def test_season_view_is_this_seasons_play_and_left_out_while_too_early(client):
    # Player 1 has 2 GAR in 0.4 of the season: 5 GAR at this pace, no history.
    v = client.get("/api/v1/players/1/value").json()
    season = v["views"]["season"]
    assert float(season["gar"]) == pytest.approx(5.0)
    assert float(season["seasons"]) == 1
    assert season["category"] in {"Bargain", "Good value", "Fair", "Overpay", "Dead money"}
    # The others have not played this season: no season view ("Too early").
    assert "season" not in client.get("/api/v1/players/2/value").json()["views"]
    rows = client.get("/api/v1/values", params={"view": "season"}).json()
    assert [r["player_id"] for r in rows] == [1]
    assert float(rows[0]["projected_gar"]) == pytest.approx(5.0)
    assert client.get("/api/v1/values", params={"view": "nope"}).status_code == 422
    assert len(client.get("/api/v1/values", params={"limit": 100}).json()) == 3


def test_contract_so_far_view_covers_the_seasons_under_the_contract(client):
    # Contracts began in 2025-26: one completed season, plus 0.4 of this one for player 1.
    t = client.get("/api/v1/players/1/value").json()["views"]["to_date"]
    assert float(t["seasons"]) == pytest.approx(1.4)
    assert float(t["gar"]) == pytest.approx((PLAYERS[0][4] + 2.0) / 1.4, abs=1e-3)
    assert float(t["value_low"]) == float(t["value"]) == float(t["value_high"])
    other = client.get("/api/v1/players/2/value").json()["views"]["to_date"]
    assert float(other["seasons"]) == pytest.approx(1.0)
    rows = client.get("/api/v1/values", params={"view": "to_date"}).json()
    assert len(rows) == 3
    assert [float(r["surplus"]) for r in rows] == sorted(
        (float(r["surplus"]) for r in rows), reverse=True
    )


def test_whole_contract_view_covers_played_and_remaining_seasons(client):
    # 3-year deals from 2025-26: one season played + 2026-27 and 2027-28 projected.
    w = client.get("/api/v1/players/2/value").json()["views"]["contract"]
    assert float(w["seasons"]) == 3
    assert float(w["value_low"]) <= float(w["value"]) <= float(w["value_high"])
    rows = client.get("/api/v1/values", params={"view": "contract"}).json()
    assert [r["last_name"] for r in rows][0] == "Cheap"
    assert len(rows) == 3


def test_player_cards_combine_stats_contract_and_value(client):
    cards = {c["last_name"]: c for c in client.get("/api/v1/cards").json()}
    assert set(cards) == {"Cheap", "Fair", "Pricey", "Goalie", "Rookie"}
    cheap = cards["Cheap"]
    assert cheap["sweater_number"] == 91 and cheap["season_id"] == 20262027
    assert cheap["season"]["points"] == 10 and cheap["season"]["games_played"] == 30
    assert float(cheap["season"]["toi_per_game_sec"]) == 960
    assert float(cheap["season"]["points_per_60"]) == pytest.approx(
        10 * 3600 / (30 * 960), abs=1e-3
    )
    # Career = regular-season NHL stints summed: 2025-26 (two teams) + 2026-27.
    assert cheap["career"]["games_played"] == 110 and cheap["career"]["points"] == 60
    assert cheap["career"]["plus_minus"] == 7
    assert float(cheap["cap_hit"]) == 1_000_000 and cheap["end_season"] == 20272028
    assert cheap["category"] is not None and float(cheap["surplus"]) > 0
    goalie = cards["Goalie"]
    assert goalie["season"]["wins"] == 6 and goalie["season"]["points"] is None
    assert float(goalie["season"]["save_pct"]) == pytest.approx(0.92)
    assert float(goalie["season"]["goals_against_avg"]) == pytest.approx(2.4)
    assert goalie["category"] is None  # goalies are not valued yet
    # Save % only over stints with shots against; GAA over stints with time on ice.
    assert float(goalie["career"]["save_pct"]) == pytest.approx(0.92)
    assert float(goalie["career"]["goals_against_avg"]) == pytest.approx(2.7)
    # A stint without TOI counts in the totals but not in the rates.
    fair = cards["Fair"]["season"]
    assert fair["games_played"] == 20 and fair["points"] == 10
    assert float(fair["toi_per_game_sec"]) == 1200
    assert float(fair["points_per_60"]) == pytest.approx(1.5)
    assert cards["Rookie"]["season"]["games_played"] is None


def test_cards_and_value_lists_carry_a_signed_extension(client):
    cards = {c["last_name"]: c for c in client.get("/api/v1/cards").json()}
    assert cards["Cheap"]["extension"] is None
    fair = cards["Fair"]
    assert float(fair["cap_hit"]) == 3_000_000 and fair["end_season"] == 20272028
    assert fair["extension"] == {
        "start_season": 20282029,
        "length_years": 4,
        "end_season": 20312032,
        "cap_hit": fair["extension"]["cap_hit"],
        "expiry_status": "UFA",
    }
    assert float(fair["extension"]["cap_hit"]) == 6_500_000
    for view in ("projection", "contract"):
        rows = client.get("/api/v1/values", params={"view": view}).json()
        assert {r["last_name"]: r["extension"] for r in rows}["Fair"] == fair["extension"]


def test_player_cards_filters(client):
    names = [c["last_name"] for c in client.get("/api/v1/cards").json()]
    assert names[0] == "Cheap"  # most points first
    ids = client.get("/api/v1/cards", params={"ids": "2,4"}).json()
    assert {c["player_id"] for c in ids} == {2, 4}
    assert [
        c["last_name"] for c in client.get("/api/v1/cards", params={"position": "G"}).json()
    ] == ["Goalie"]
    assert client.get("/api/v1/cards", params={"team": "BOS"}).json() == []
    assert client.get("/api/v1/cards", params={"ids": "1,2,3,4,5"}).status_code == 422
