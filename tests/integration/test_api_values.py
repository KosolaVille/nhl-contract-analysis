"""The public API serves model valuations (values list, player value card, model info)."""

from __future__ import annotations

from datetime import date

import psycopg
import pytest
from fastapi.testclient import TestClient
from nhl_model.gar import COMPONENTS, GarRow
from nhl_model.pipeline import run
from nhl_model.repository import load_caps, load_contracts, load_gar, save_gar, save_values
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
        conn.execute("INSERT INTO core.team (team_abbrev, name) VALUES ('TOR', 'Toronto')")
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
        r = run(load_gar(conn), load_contracts(conn), load_caps(conn), 20262027)
        save_values(conn, 20262027, r.market, r.sigma_per60, r.valued, r.breakeven)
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
