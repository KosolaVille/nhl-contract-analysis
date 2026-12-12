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
