"""Mapping of the NHL boxscore. The fixture has the real field names with made-up values."""

import copy
import json
from pathlib import Path

import pytest
from nhl_ingest.boxscores import boxscore_endpoint, parse_boxscore

GAME = 2026020031
PAYLOAD = json.loads(
    (Path(__file__).parent / "fixtures" / f"boxscore_{GAME}.json").read_text("utf-8")
)


def test_endpoint():
    assert boxscore_endpoint(GAME) == f"/gamecenter/{GAME}/boxscore"


def test_everyone_who_dressed():
    rows = parse_boxscore(PAYLOAD, GAME)
    assert len(rows) == 40 and {r.team_abbrev for r in rows} == {"TOR", "BOS"}
    first = next(r for r in rows if r.player_id == 9000200)
    assert (first.position, first.toi_sec, first.name) == ("L", 18 * 60 + 30, "T. Player0")
    assert first.starter is False and first.shots_against is None


def test_the_starter_is_the_one_the_nhl_names_not_the_one_who_played_most():
    goalies = {r.player_id: r for r in parse_boxscore(PAYLOAD, GAME) if r.position == "G"}
    assert goalies[9000140].starter and not goalies[9000141].starter
    assert (goalies[9000141].shots_against, goalies[9000141].goals_against) == (15, 1)
    # the goalie who never left the bench is kept, with no ice time
    assert goalies[9000240].toi_sec == 0 and not goalies[9000240].starter


@pytest.mark.parametrize("state", ["LIVE", "CRIT", "FUT", None])
def test_a_game_that_is_not_final_is_refused(state):
    with pytest.raises(ValueError, match="not final"):
        parse_boxscore(PAYLOAD | {"gameState": state}, GAME)


def test_half_a_boxscore_is_refused():
    short = copy.deepcopy(PAYLOAD)
    short["playerByGameStats"]["homeTeam"]["forwards"] = []
    with pytest.raises(ValueError, match="TOR: 6 skaters"):
        parse_boxscore(short, GAME)
    no_starter = copy.deepcopy(PAYLOAD)
    no_starter["playerByGameStats"]["awayTeam"]["goalies"][0]["starter"] = False
    with pytest.raises(ValueError, match="0 starters"):
        parse_boxscore(no_starter, GAME)
