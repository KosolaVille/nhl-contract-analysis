"""Card photo rules: placeholder detection, Wikidata/Commons parsing, which photos are used."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from nhl_ingest.images import (
    CommonsPhoto,
    action_status,
    free_license,
    parse_commons,
    parse_wikidata,
    placeholder_hashes,
    rejection,
    sparql_for,
)

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text("utf-8"))


def test_shared_hashes_are_placeholders_and_known_ones_stay():
    hashes = {1: "arena-tor", 2: "arena-tor", 3: "unique", 4: None, 5: "arena-pit"}
    found = placeholder_hashes(hashes, known={"arena-pit"})
    assert found == {"arena-tor", "arena-pit"}
    assert [action_status(hashes[i], found) for i in (1, 3, 4, 5)] == [
        "placeholder",
        "real",
        "missing",
        "placeholder",
    ]


def test_sparql_asks_for_the_nhl_id_property():
    q = sparql_for([8478402, 8471214])
    assert 'VALUES ?id { "8478402" "8471214" }' in q and "wdt:P3522" in q and "wdt:P18" in q


def test_parse_wikidata_maps_ids_to_file_names():
    files = parse_wikidata(load("wikidata_p3522_images.json"))
    assert files == {
        8476458: "Ottawa Senators at Washington Capitals - January 22, 2022 - "
        "Trevor van Riemsdyk (51847727204) (1).jpg",
        8477960: "Evans 10 8 (54056250155) (cropped).jpg",  # first image wins
    }


def test_parse_commons_reads_url_credit_and_licence():
    photo = parse_commons(load("commons_imageinfo.json"))
    assert photo is not None
    assert photo.file.endswith("Trevor van Riemsdyk (51847727204) (1).jpg")
    assert photo.url.endswith("900px-Ottawa_Senators_at_Washington_Capitals.jpg")
    assert photo.page_url.startswith("https://commons.wikimedia.org/wiki/File:")
    assert photo.author == "Michael Miller from Washington, D.C."
    assert photo.license == "CC BY-SA 2.0"
    assert rejection(photo, "Trevor", "van Riemsdyk") is None
    assert parse_commons({"query": {"pages": {"-1": {"missing": ""}}}}) is None


@pytest.mark.parametrize(
    ("name", "free"),
    [
        ("CC BY-SA 2.0", True),
        ("CC BY 4.0", True),
        ("CC BY-SA 3.0 de", True),
        ("CC0", True),
        ("Public domain", True),
        ("CC BY-NC 2.0", False),
        ("CC BY-ND 4.0", False),
        ("", False),
        ("Fair use", False),
    ],
)
def test_free_licences(name, free):
    assert free_license(name) is free


def photo(file: str, description: str = "", license: str = "CC BY 2.0") -> CommonsPhoto:
    return CommonsPhoto(
        file, "https://upload/x.jpg", "https://commons/x", "A", license, description
    )


def test_photos_that_do_not_show_the_player_are_rejected():
    assert rejection(photo("Evans 10 8 (54056250155) (cropped).jpg"), "Mathieu", "Joseph")
    assert rejection(photo("Quinn Hughes 2023.jpg"), "Jack", "Hughes")  # his brother
    assert (
        rejection(
            photo("Carolina Hurricanes at Seattle Kraken - Brandon Tanev and Dylan Coghlan.jpg"),
            "Dylan",
            "Coghlan",
        )
        == "photo shows several players"
    )
    assert rejection(photo("Blake Coleman.jpg", license="CC BY-NC 2.0"), "Blake", "Coleman")


def test_accents_and_descriptions_count_as_naming_the_player():
    assert rejection(photo("Juuso Valimaki.png"), "Juuso", "Välimäki") is None
    assert rejection(photo("Zachary L'Heureux 2024.jpg"), "Zachary", "L'Heureux") is None
    assert (
        rejection(
            photo("Burakovsky during showcase.jpg", "Andre Burakovsky skates"),
            "Andre",
            "Burakovsky",
        )
        is None
    )


def test_retry_after_reads_seconds_and_http_dates():
    from datetime import UTC, datetime

    from nhl_ingest.images import retry_after

    now = datetime(2026, 12, 11, 12, 0, 0, tzinfo=UTC)
    assert retry_after("7") == 7.0
    assert retry_after("Fri, 11 Dec 2026 12:00:30 GMT", now=now) == 30.0
    assert retry_after("soon") == 0.0 and retry_after(None) == 0.0


def test_names_must_stand_together():
    from nhl_ingest.images import names_player

    assert names_player("VincentTrocheck", "Vincent", "Trocheck")
    assert names_player("Lindholm, Elias (2019)", "Elias", "Lindholm")
    assert names_player("Mats Zuccarello Aasen", "Mats", "Zuccarello")
    assert names_player("Jesper Bratt Ølstad", "Jesper", "Bratt")
    # First and last name from two different people.
    assert not names_player("Jack Eichel and Sam Hughes", "Jack", "Hughes")
    assert not names_player("Matt Boldy", "Matthew", "Boldy")  # nicknames are not matched


def test_web_source_retries_and_tells_missing_from_failed():
    import httpx
    from nhl_ingest.images import WebImageSource

    calls: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req.url.path)
        pid = req.url.path.rsplit("/", 1)[-1].split(".")[0]
        if pid == "1":
            return httpx.Response(200, headers={"content-type": "image/jpeg"}, content=b"jpg")
        if pid == "2":
            return httpx.Response(404)
        if pid == "3" and calls.count(req.url.path) == 1:
            return httpx.Response(429, headers={"Retry-After": "0.01"})
        if pid == "3":
            return httpx.Response(200, headers={"content-type": "image/jpeg"}, content=b"ok")
        return httpx.Response(503, headers={"Retry-After": "0.01"})

    src = WebImageSource(http=httpx.Client(transport=httpx.MockTransport(handler)), max_retries=2)
    assert src.action_shot(1) == b"jpg"
    assert src.action_shot(2) is None  # NHL has no image: missing
    assert src.action_shot(3) == b"ok"  # retried after the 429
    with pytest.raises(httpx.HTTPStatusError):
        src.action_shot(4)  # still failing after the retries: an error, checked again later
