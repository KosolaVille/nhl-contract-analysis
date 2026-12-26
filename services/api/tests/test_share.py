import json
from decimal import Decimal
from io import BytesIO
from pathlib import Path

import pytest
from nhl_api import share
from PIL import Image

ROOT = Path(__file__).parents[3]
MCDAVID = share.Share(8478402, "Connor", "McDavid", "EDM", "C", 12_500_000, 21_750_000, 9_250_000)


def test_team_colours_are_the_sites():
    teams = json.loads((ROOT / "services/frontend/src/data/teams.json").read_text())
    assert {k: [v["primary"], v["secondary"]] for k, v in teams.items()} == share.TEAM_COLORS


@pytest.mark.parametrize("team", [*share.TEAM_COLORS, None, "XXX"])
def test_text_reads_on_every_team_colour(team):
    assert share.contrast(*share.paint(team)) >= 4.5


@pytest.mark.parametrize(
    ("amount", "text"),
    [
        (0, "$0"),
        (775_000, "$775K"),
        (999_600, "$1M"),
        (7_000_000, "$7M"),
        (-9_250_000, "$9.3M"),
        (1_150_000, "$1.1M"),  # as toFixed(1) in the browser
        (21_750_000, "$21.8M"),
    ],
)
def test_money_as_on_the_page(amount, text):
    assert share.money(amount) == text


@pytest.mark.parametrize(
    ("amount", "text"),
    [
        (775_000, "$775K"),
        (10_000_000, "$10M"),
        (8_250_000, "$8.25M"),
        (21_750_000, "$21.75M"),
        (9_802_553, "$9.803M"),
    ],
)
def test_cap_hit_and_value_as_on_the_page(amount, text):
    assert share.exact(amount) == text


def test_verdict_as_on_the_page():
    assert share.verdict(9_250_000) == "Paid $9.3M less than he is worth"
    assert share.verdict(-500_000) == "Paid $500K more than he is worth"
    assert share.verdict(499_999) == "Paid about what he is worth"


def test_nothing_to_show_without_a_contract_or_a_value():
    row = {
        "player_id": 1,
        "first_name": "A",
        "last_name": "B",
        "current_team_abbrev": "BOS",
        "position": "D",
        "cap_hit": Decimal(1_000_000),
        "value": Decimal("2500000.4"),
        "surplus": Decimal("1500000.4"),
    }
    assert share.from_card(row) == share.Share(1, "A", "B", "BOS", "D", 1000000, 2500000, 1500000)
    for key in ("cap_hit", "value", "surplus"):
        assert share.from_card({**row, key: None}) is None


@pytest.mark.parametrize(
    "s",
    [
        MCDAVID,
        MCDAVID._replace(last_name="Slafkovský-Ekman-Larsson-Nugent-Hopkins", team=None),
        MCDAVID._replace(worth=0, paid=0, surplus=0, position="G"),
    ],
)
def test_picture_is_a_link_preview(s):
    img = Image.open(BytesIO(share.picture(s)))
    assert (img.format, img.size) == ("PNG", (1200, 630))


def test_tags_point_to_the_picture_and_change_with_it():
    tags = share.tags(MCDAVID)
    assert 'content="Connor McDavid: paid $9.3M less than he is worth"' in tags
    assert 'content="https://fairpuck.com/players/8478402"' in tags
    assert "https://fairpuck.com/api/v1/share/players/8478402.png?v=" in tags
    assert share.tags(MCDAVID._replace(worth=20_000_000)) != tags


def test_names_cannot_break_out_of_the_tags():
    tags = share.tags(MCDAVID._replace(last_name="O'Brien\"><script>"))
    assert "<script>" not in tags
    assert "O&#x27;Brien&quot;&gt;&lt;script&gt;" in tags


def test_the_page_asks_for_the_tags_where_nginx_serves_them():
    page = (ROOT / "services/frontend/index.html").read_text()
    nginx = (ROOT / "services/frontend/nginx.conf").read_text()
    assert '<!--# include virtual="/share-tags/$player" stub="site" -->' in page
    assert page.index('<!--# block name="site" -->') < page.index("og:title")
    assert page.index("og:url") < page.index("<!--# endblock -->") < page.index("<!--# include")
    assert "(?<player>" in nginx
    assert "/api/v1/share/players/$1/tags" in nginx
