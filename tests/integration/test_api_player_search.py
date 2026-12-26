"""/players?q=: finding a player however his name is typed."""

from __future__ import annotations

import psycopg
import pytest
from fastapi.testclient import TestClient
from nhl_api.routes import name_words

NAMES = [
    (1, "Tim", "Stützle"),
    (2, "Ryan", "O'Reilly"),
    (3, "Ryan", "Nugent-Hopkins"),
    (4, "T.J.", "Hughes"),
    (5, "Quinn", "Hughes"),
    (6, "Lars", "Ødegård"),
    (7, "Juraj", "Slafkovský"),
]


@pytest.fixture(scope="module")
def client(make_database, reader_url_for):
    from nhl_core.config import get_settings

    url = make_database()
    with psycopg.connect(url) as conn:
        for row in NAMES:
            conn.execute(
                "INSERT INTO core.player (player_id, first_name, last_name) VALUES (%s, %s, %s)",
                row,
            )
        conn.commit()
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("READONLY_DATABASE_URL", reader_url_for(url))
        get_settings.cache_clear()
        from nhl_api.main import app

        with TestClient(app) as c:
            yield c
    get_settings.cache_clear()


@pytest.mark.parametrize(
    ("typed", "found"),
    [
        ("stutzle", [1]),
        ("Stützle", [1]),
        ("STÜTZLE", [1]),
        ("slafkovsky", [7]),
        ("odegard", [6]),
        ("oreilly", [2]),
        ("O'Reilly", [2]),
        ("O’Reilly", [2]),
        ("nugent hopkins", [3]),
        ("Nugent-Hop", [3]),
        ("hughes quinn", [5]),
        ("tj hughes", [4]),
        ("hughes", [5, 4]),
        ("quinn stutzle", []),
        ("%%", []),
        ("__", []),
    ],
)
def test_search(client, typed, found):
    hits = client.get("/api/v1/players", params={"q": typed}).json()
    assert [h["player_id"] for h in hits] == found


def test_an_empty_search_lists_everyone(client):
    assert len(client.get("/api/v1/players", params={"q": ""}).json()) == len(NAMES)
    assert len(client.get("/api/v1/players").json()) == len(NAMES)


def test_name_words():
    assert name_words(" O'Reilly  Ryan ") == ["oreilly", "ryan"]
    assert name_words("Pierre-Luc") == ["pierre", "luc"]
    assert name_words("?!") == []
