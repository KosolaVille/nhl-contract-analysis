"""nhl-ingest images: real action shots, arena placeholders, credited Commons fallbacks."""

from __future__ import annotations

import psycopg
import pytest
from fastapi.testclient import TestClient
from nhl_ingest.images import CommonsPhoto, run_image_check
from psycopg.rows import dict_row

PLAYERS = [  # id, first, last
    (1, "Real", "Shot"),
    (2, "Arena", "One"),
    (3, "Arena", "Two"),
    (4, "Wrong", "Photo"),
    (5, "No", "Image"),
]


class FakeSource:
    """Players 2-5 get the same arena picture; 1 has a real shot."""

    def __init__(self, shots: dict[int, bytes | None]):
        self.shots = shots
        self.calls: list[str] = []

    def action_shot(self, player_id: int) -> bytes | None:
        self.calls.append(f"shot {player_id}")
        return self.shots.get(player_id)

    def wikidata_files(self, player_ids: list[int]) -> dict[int, str]:
        self.calls.append(f"wikidata {player_ids}")
        files = {2: "Arena One 2025.jpg", 4: "Someone Else (cropped).jpg"}
        return {i: f for i, f in files.items() if i in player_ids}

    def commons_photo(self, file: str) -> CommonsPhoto | None:
        self.calls.append(f"commons {file}")
        return CommonsPhoto(
            file,
            f"https://upload/{file}",
            f"https://commons/{file}",
            "Jane Doe",
            "CC BY-SA 4.0",
            "",
        )


@pytest.fixture(scope="module")
def db(make_database):
    url = make_database()
    with psycopg.connect(url, row_factory=dict_row) as conn:
        conn.execute(
            "INSERT INTO core.team (team_abbrev, name, conference) VALUES ('TOR', 'T', 'E')"
        )
        for pid, first, last in PLAYERS:
            conn.execute(
                "INSERT INTO core.player (player_id, first_name, last_name, position, "
                "current_team_abbrev) VALUES (%s, %s, %s, 'C', 'TOR')",
                (pid, first, last),
            )
            conn.execute(
                "INSERT INTO core.roster_entry (season_id, team_abbrev, player_id) "
                "VALUES (20262027, 'TOR', %s)",
                (pid,),
            )
        conn.commit()
    return url


def test_placeholders_fall_back_to_credited_commons_photos(db):
    arena = b"arena-jpeg"
    src = FakeSource({1: b"real-jpeg", 2: arena, 3: arena, 4: arena, 5: None})
    with psycopg.connect(db, row_factory=dict_row) as conn:
        r = run_image_check(conn, src)
        assert r.status == "success"
        rows = {
            x["player_id"]: x
            for x in conn.execute("SELECT * FROM core.player_image ORDER BY player_id")
        }
        placeholders = conn.execute(
            "SELECT count(*) AS n FROM core.action_shot_placeholder"
        ).fetchone()
    assert [rows[i]["action_status"] for i in (1, 2, 3, 4, 5)] == [
        "real",
        "placeholder",
        "placeholder",
        "placeholder",
        "missing",
    ]
    assert placeholders["n"] == 1
    assert rows[2]["commons_url"] == "https://upload/Arena One 2025.jpg"
    assert rows[2]["commons_author"] == "Jane Doe" and rows[2]["commons_license"] == "CC BY-SA 4.0"
    # A file that does not name the player is kept out, with the reason.
    assert rows[4]["commons_url"] is None
    assert rows[4]["commons_rejected"] == "file does not name the player"
    assert "wikidata [2, 3, 4, 5]" in src.calls  # the real shot is not looked up
    assert r.stats["commons"] == 1 and r.stats["commons_rejected"] == 1


def test_rerun_skips_fresh_rows_and_a_known_placeholder_catches_a_lone_player(db):
    with psycopg.connect(db, row_factory=dict_row) as conn:
        src = FakeSource({})
        run_image_check(conn, src)
        assert src.calls == []  # everything checked within 30 days
        # Player 1 later gets the known arena picture, alone: still a placeholder.
        src = FakeSource({1: b"arena-jpeg"})
        conn.execute(
            "UPDATE core.player_image SET checked_at = now() - interval '40 days' WHERE player_id = 1"
        )
        run_image_check(conn, src)
        st = conn.execute(
            "SELECT action_status FROM core.player_image WHERE player_id = 1"
        ).fetchone()
    assert st["action_status"] == "placeholder"


def test_cards_api_serves_the_chosen_photo(db, reader_url_for):
    from nhl_core.config import get_settings

    with psycopg.connect(db, row_factory=dict_row) as conn:
        conn.execute("UPDATE core.player_image SET action_status = 'real' WHERE player_id = 1")
        conn.commit()
    mp = pytest.MonkeyPatch()
    mp.setenv("READONLY_DATABASE_URL", reader_url_for(db))
    get_settings.cache_clear()
    from nhl_api.main import app

    try:
        with TestClient(app) as c:
            cards = {x["player_id"]: x for x in c.get("/api/v1/cards").json()}
    finally:
        mp.undo()
        get_settings.cache_clear()
    assert cards[1]["image_kind"] == "action"
    assert cards[1]["image_url"].endswith("/actionshots/1296x729/1.jpg")
    assert cards[1]["image_author"] is None
    assert cards[2]["image_kind"] == "commons" and cards[2]["image_license"] == "CC BY-SA 4.0"
    assert cards[2]["image_page_url"] == "https://commons/Arena One 2025.jpg"
    assert cards[3]["image_kind"] is None and cards[3]["image_url"] is None  # headshot


class FlakySource(FakeSource):
    def action_shot(self, player_id: int) -> bytes | None:
        raise RuntimeError("NHL down")

    def wikidata_files(self, player_ids: list[int]) -> dict[int, str]:
        raise RuntimeError("Wikidata down")


def test_failures_keep_earlier_results_and_are_due_again(make_database):
    url = make_database()
    with psycopg.connect(url, row_factory=dict_row) as conn:
        conn.execute(
            "INSERT INTO core.team (team_abbrev, name, conference) VALUES ('TOR', 'T', 'E')"
        )
        for pid in (1, 2):
            conn.execute(
                "INSERT INTO core.player (player_id, first_name, last_name, position, "
                "current_team_abbrev) VALUES (%s, 'A', 'B', 'C', 'TOR')",
                (pid,),
            )
        run_image_check(conn, FakeSource({1: b"real", 2: None}))
        r = run_image_check(conn, FlakySource({}), refresh=True)
        assert r.status == "partial"
        rows = {
            x["player_id"]: x
            for x in conn.execute(
                "SELECT player_id, action_status, checked_at < now() - interval '29 days' AS due "
                "FROM core.player_image"
            )
        }
    assert rows[1]["action_status"] == "real"  # an outage does not undo a real shot
    assert rows[1]["due"] and rows[2]["due"]


def test_a_hash_can_be_marked_as_a_placeholder(make_database):
    url = make_database()
    with psycopg.connect(url, row_factory=dict_row) as conn:
        conn.execute(
            "INSERT INTO core.team (team_abbrev, name, conference) VALUES ('TOR', 'T', 'E')"
        )
        conn.execute(
            "INSERT INTO core.player (player_id, first_name, last_name, position, "
            "current_team_abbrev) VALUES (1, 'A', 'B', 'C', 'TOR')"
        )
        from nhl_ingest.images import sha1

        run_image_check(
            conn, FakeSource({1: b"lone arena"}), mark_placeholders=(sha1(b"lone arena"),)
        )
        st = conn.execute("SELECT action_status FROM core.player_image").fetchone()
    assert st["action_status"] == "placeholder"
