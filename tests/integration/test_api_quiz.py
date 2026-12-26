"""Beat the model: which deals and which statistics the API gives."""

from __future__ import annotations

from datetime import date, timedelta

import psycopg
import pytest
from fastapi.testclient import TestClient

SEASON = 20262027
STATS = {20222023: 30, 20232024: 40, 20242025: 50}  # points a season


@pytest.fixture
def client(make_database, reader_url_for, monkeypatch):
    from nhl_core.config import get_settings

    url = make_database()
    with psycopg.connect(url) as conn:
        # 1-5 are fine; 6 is paid partly in bonuses, 7 is too cheap, 8 has no seasons.
        for pid in range(1, 9):
            conn.execute(
                "INSERT INTO core.player (player_id, first_name, last_name, position) "
                "VALUES (%s, 'Test', %s, 'C')",
                (pid, f"P{pid}"),
            )
            cap_hit = 1_000_000 if pid == 7 else 5_000_000
            # Player 1 signed during 2024-25, the others after it.
            signed = date(2024, 12, 1) if pid == 1 else date(2025, 7, 1)
            cid = conn.execute(
                """INSERT INTO contracts.contract (player_id, signing_date, start_season,
                       length_years, cap_hit, signing_status, approved_by, created_at)
                   VALUES (%s, %s, 20252026, 3, %s, 'UFA', 'test', '2026-12-09')
                   RETURNING contract_id""",
                (pid, signed, cap_hit),
            ).fetchone()[0]
            conn.execute(
                """INSERT INTO model.deal_test (season_id, contract_id, player_id, signed,
                       position_group, fa_status, term, paid, predicted, predicted_term,
                       predicted_known_term, simple_guess)
                   VALUES (%s, %s, %s, %s, 'F', 'UFA', 3, %s, 1, 1, 4500000, 1)""",
                (SEASON, cid, pid, signed, cap_hit + (500_000 if pid == 6 else 0)),
            )
            if pid == 1:
                conn.execute(
                    """INSERT INTO model.next_contract (player_id, season_id, contract_id,
                           position_group, fa_status, deserved_aav, deserved_term,
                           deserved_by_term, deserved_years)
                       VALUES (1, %s, %s, 'F', 'UFA', 1, 1, '[]', '[]')""",
                    (SEASON, cid),
                )
            for season, points in STATS.items() if pid != 8 else ():
                # Two teams in a season are added up; the junior league and the playoffs are not.
                for seq, team, league, kind in [
                    (1, "A", "NHL", 2), (2, "B", "NHL", 2), (3, "C", "OHL", 2), (4, "A", "NHL", 3),
                ]:  # fmt: skip
                    conn.execute(
                        """INSERT INTO core.skater_season_stats (player_id, season_id, game_type,
                               league, sequence, team_name, games_played, goals, assists, points,
                               toi_per_game_sec)
                           VALUES (%s, %s, %s, %s, %s, %s, 40, 0, %s, %s, 1000)""",
                        (pid, season, kind, league, seq, team, points // 2, points // 2),
                    )
    monkeypatch.setenv("READONLY_DATABASE_URL", reader_url_for(url))
    get_settings.cache_clear()
    from nhl_api.main import app

    with TestClient(app) as c:
        yield c
    get_settings.cache_clear()


def test_the_days_deals(client):
    got = client.get("/api/v1/quiz").json()
    assert got["day"] == got["today"]
    deals = {d["last_name"]: d for d in got["deals"]}
    assert sorted(deals) == ["P1", "P2", "P3", "P4", "P5"]
    p2 = deals["P2"]
    assert (float(p2["cap_hit"]), float(p2["model_guess"]), p2["term"]) == (5e6, 4.5e6, 3)
    assert [(s["season_id"], s["games_played"], s["points"]) for s in p2["seasons"]] == [
        (20242025, 80, 50), (20232024, 80, 40),
    ]  # fmt: skip
    # He signed in December: nothing of that season is told.
    assert [s["season_id"] for s in deals["P1"]["seasons"]] == [20232024, 20222023]


def test_only_days_that_have_come(client):
    today = date.fromisoformat(client.get("/api/v1/quiz").json()["today"])
    first = client.get("/api/v1/quiz?day=2026-12-26").json()
    assert first["number"] == 1 and len(first["deals"]) == 5
    assert client.get(f"/api/v1/quiz?day={today + timedelta(days=1)}").status_code == 404
    assert client.get("/api/v1/quiz?day=2026-12-25").status_code == 404
