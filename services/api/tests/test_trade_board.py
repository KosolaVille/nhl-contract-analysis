import csv
import re
from datetime import date
from math import exp
from pathlib import Path

import pytest
from nhl_api import trade_board as tb

HISTORY = Path(__file__).with_name("trade_board_history.csv")


def history() -> list[tuple[int, int, int]]:
    with HISTORY.open(encoding="utf-8", newline="") as f:
        return [
            (int(r["pending_ufa"]), int(r["playoff_team"]), int(r["traded"]))
            for r in csv.DictReader(f)
        ]


def fit(rows, ridge=0.5):
    b = [0.0, 0.0, 0.0]
    for _ in range(3000):
        g = [0.0, -ridge * b[1], -ridge * b[2]]
        for ufa, playoff, traded in rows:
            x = (1, ufa, playoff)
            miss = traded - 1 / (1 + exp(-sum(c * v for c, v in zip(b, x, strict=True))))
            g = [gi + miss * v for gi, v in zip(g, x, strict=True)]
        b = [c + 0.02 * gi for c, gi in zip(b, g, strict=True)]
    return b


def test_coefficients_come_from_the_old_boards():
    assert fit(history()) == pytest.approx([tb.BASE, tb.PENDING_UFA, tb.PLAYOFF_TEAM], abs=0.01)


def test_rental_on_a_losing_team_is_the_likeliest():
    rental_out = tb.likelihood("listening", True, 0)
    assert rental_out == pytest.approx(0.65, abs=0.01)
    assert rental_out > tb.likelihood("listening", True, 1)
    assert rental_out > tb.likelihood("listening", False, 0)
    order = [tb.likelihood(s, True, 0) for s in ("shopping", "listening", "mentioned", "resisting")]
    assert order == sorted(order, reverse=True)


def test_rounded_to_five_percent():
    assert tb.rounded_pct(0.654) == 65
    assert tb.rounded_pct(0.01) == 5


def league(points: dict[str, tuple[str, int]]) -> list[dict]:
    return [
        {"team_abbrev": t, "conference": "East", "division": d, "games_played": 41, "points": p}
        for t, (d, p) in points.items()
    ]


def test_playoff_share_follows_the_wild_card_format():
    share = tb.playoff_share(
        league(
            {
                "A1": ("A", 60),
                "A2": ("A", 55),
                "A3": ("A", 50),
                "A4": ("A", 48),  # wild card
                "A5": ("A", 46),  # wild card, last in
                "A6": ("A", 45),  # first out
                "A7": ("A", 30),
                "B1": ("B", 52),
                "B2": ("B", 47),
                "B3": ("B", 40),  # third in a weak division: in, with fewer points than A6
                "B4": ("B", 39),  # one point behind B3, far from a wild card
            }
        )
    )
    assert share["A1"] == 1
    assert share["A7"] == 0
    assert 0.5 < share["A5"] < 0.7
    assert 0.3 < share["A6"] < 0.5
    assert share["B3"] == 0.5
    assert share["B4"] == pytest.approx(0.4)


def test_playoff_share_without_a_full_league():
    assert tb.playoff_share(league({"A1": ("A", 60), "A2": ("A", 40)})) == {"A1": 0.5, "A2": 0.5}


def test_board_file():
    board = tb.load_board()
    updated = date.fromisoformat(board["updated"])
    assert updated < date.fromisoformat(board["deadline"])
    ids = [e["player_id"] for e in board["players"]]
    assert len(ids) == len(set(ids))
    for e in board["players"]:
        assert e["stance"] in tb.STANCE, e["name"]
        assert date.fromisoformat(e["as_of"]) <= updated, e["name"]
        assert e["note"] and e["sources"], e["name"]
        assert all(s["publisher"] and s["url"].startswith("https://") for s in e["sources"])
        assert all(re.fullmatch("[A-Z]{3}", t) for t in [e["team"], *e["linked"]]), e["name"]
        assert e["team"] not in e["linked"], e["name"]
        # Cap sites are not used as sources (docs/data-sources.md).
        assert not any(
            site in s["url"] for s in e["sources"] for site in ("puckpedia", "capwages", "spotrac")
        )
