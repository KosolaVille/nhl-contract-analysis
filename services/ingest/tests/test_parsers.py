from datetime import date

import pytest
from nhl_ingest import parsers


def test_toi_to_seconds():
    assert parsers.toi_to_seconds("16:31") == 991
    assert parsers.toi_to_seconds("960:33") == 57633
    assert parsers.toi_to_seconds(None) is None


def test_localized_text():
    assert parsers.text({"default": "Riga", "fi": "Riika"}) == "Riga"
    assert parsers.text("plain") == "plain"
    assert parsers.text(None) is None


def test_parse_standings(load):
    teams, standings = parsers.parse_standings(load("standings_now.json"))
    assert [t.team_abbrev for t in teams] == ["CAR", "TOR", "MTL"]
    car = standings[0]
    assert car.season_id == 20262027
    assert car.points == 49
    assert car.snapshot_date == date(2026, 12, 8)
    assert teams[0].division == "Metropolitan"


def test_parse_roster(load):
    players, entries = parsers.parse_roster(load("roster_TOR_20262027.json"), "TOR", 20262027)
    assert {p.player_id for p in players} == {8476927, 8475683}
    blueger = next(p for p in players if p.player_id == 8476927)
    assert blueger.first_name == "Teddy"
    assert blueger.birth_city == "Riga"
    assert blueger.height_cm == 183
    assert blueger.current_team_abbrev == "TOR"
    assert {e.position for e in entries} == {"C", "G"}


def test_parse_skater_landing(load):
    player, skaters, goalies = parsers.parse_player_landing(load("player_8476927_landing.json"))
    assert player.position == "C"
    assert goalies == []
    latest = skaters[-1]
    assert latest.season_id == 20262027
    assert latest.points == 7
    assert latest.toi_per_game_sec == 13 * 60 + 14
    assert latest.team_name == "Toronto Maple Leafs"


def test_parse_goalie_landing(load):
    player, skaters, goalies = parsers.parse_player_landing(load("player_8475683_landing.json"))
    assert player.position == "G"
    assert skaters == []
    assert goalies[-1].save_pct == 0.880597
    assert goalies[-1].toi_sec == 960 * 60 + 33


def test_parse_schedule(load):
    games, teams = parsers.parse_schedule(load("club_schedule_TOR_20262027.json"))
    played, upcoming = games
    assert played.home_team == "TOR" and played.away_team == "MTL"
    assert (played.home_score, played.away_score) == (2, 3)
    assert played.last_period_type == "REG"
    assert upcoming.game_state == "FUT" and upcoming.home_score is None
    ids = {t.team_abbrev: t.nhl_team_id for t in teams}
    assert ids == {"TOR": 10, "MTL": 8, "DAL": 25}
    assert next(t for t in teams if t.team_abbrev == "MTL").name == "Montréal Canadiens"


def test_non_nhl_rows_keep_large_sequence(load):
    _, skaters, _ = parsers.parse_player_landing(load("player_8476927_landing.json"))
    junior = skaters[0]
    assert junior.league == "OHF"
    assert junior.sequence == 10155234


def test_fraction_normalizes_percent_scale():
    assert parsers.fraction(0.206) == 0.206
    assert parsers.fraction(20.6) == pytest.approx(0.206)
    assert parsers.fraction(100.0) == 1.0
    assert parsers.fraction(1.0) == 1.0
    assert parsers.fraction(None) is None


def test_percent_scale_rows_are_stored_as_fractions(load):
    _, skaters, _ = parsers.parse_player_landing(load("player_8476927_landing.json"))
    assert skaters[0].shooting_pct == 1.0
    assert skaters[0].faceoff_win_pct == pytest.approx(0.55)
    _, _, goalies = parsers.parse_player_landing(load("player_8475683_landing.json"))
    assert goalies[0].save_pct == pytest.approx(0.915)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (
            "https://assets.nhle.com/logos/nhl/svg/WSH_secondary_light.svg",
            "https://assets.nhle.com/logos/nhl/svg/WSH_light.svg",
        ),
        (
            "https://assets.nhle.com/logos/nhl/svg/MIN_light.svg",
            "https://assets.nhle.com/logos/nhl/svg/MIN_light.svg",
        ),
        (None, None),
        ("", None),
    ],
)
def test_primary_logo(url, expected):
    assert parsers.primary_logo(url) == expected
