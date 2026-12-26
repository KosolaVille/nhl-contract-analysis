"""/share: the preview picture and tags of a player's page."""

from __future__ import annotations

import psycopg
import pytest
from fastapi.testclient import TestClient

SEASON = 20262027


@pytest.fixture(scope="module")
def client(make_database, reader_url_for):
    from nhl_core.config import get_settings

    url = make_database()
    with psycopg.connect(url) as conn:
        conn.execute(
            "INSERT INTO core.season (season_id) VALUES (%s) ON CONFLICT DO NOTHING", (SEASON,)
        )
        conn.execute(
            "INSERT INTO core.team (team_abbrev, name, conference)"
            " VALUES ('SJS', 'San Jose', 'Western')"
        )
        for pid in (1, 2):  # the second has no contract
            conn.execute(
                "INSERT INTO core.player (player_id, first_name, last_name, position,"
                " current_team_abbrev) VALUES (%s, 'Test', %s, 'C', 'SJS')",
                (pid, f"P{pid}"),
            )
            conn.execute(
                "INSERT INTO core.roster_entry (season_id, team_abbrev, player_id, last_seen_at)"
                " VALUES (%s, 'SJS', %s, now())",
                (SEASON, pid),
            )
        cid = conn.execute(
            "INSERT INTO contracts.contract (player_id, start_season, length_years, cap_hit,"
            " signing_status, status, approved_by)"
            " VALUES (1, %s, 2, 8000000, 'UFA', 'active', 'ville') RETURNING contract_id",
            (SEASON,),
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO model.contract_value (contract_id, season_id, player_id, cap_hit,"
            " projected_gar, gar_low, gar_high, value, value_low, value_high, surplus,"
            " category, factors, components) VALUES (%s, %s, 1, 8000000, 5, 1, 9,"
            " 9000000, 8000000, 11000000, 1000000, 'Fair', '[]', '{}')",
            (cid, SEASON),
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


def test_a_valued_player_has_a_picture_and_tags(client):
    r = client.get("/api/v1/share/players/1.png")
    assert (r.status_code, r.headers["content-type"]) == (200, "image/png")
    assert r.headers["cache-control"] == "public, max-age=3600"
    assert client.head("/api/v1/share/players/1.png").status_code == 200
    tags = client.get("/api/v1/share/players/1/tags")
    assert "Test P1: paid $1M less than he is worth" in tags.text
    assert "Cap hit $8M, worth $9M a season by our model." in tags.text


@pytest.mark.parametrize("player", [2, 999])
def test_others_keep_the_sites_own(client, player):
    assert client.get(f"/api/v1/share/players/{player}.png").status_code == 404
    tags = client.get(f"/api/v1/share/players/{player}/tags")
    assert (tags.status_code, tags.text) == (200, "")


def test_only_player_numbers_are_accepted(client):
    assert client.get("/api/v1/share/players/x.png").status_code == 422
    assert client.get("/api/v1/share/players/0/tags").status_code == 422
