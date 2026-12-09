"""Pure functions that turn NHL API JSON into typed records.

No I/O here, so every mapping is unit-testable against saved API responses.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any


def primary_logo(url: str | None) -> str | None:
    """Prefer a team's primary logo. Standings give Washington its secondary logo
    (WSH_secondary_light.svg); the primary one lives at the same path without it."""
    if not url:
        return None
    return url.replace("_secondary_", "_")


def text(value: Any) -> str | None:
    """The API wraps localized strings as {"default": "...", "fr": "..."}."""
    if value is None:
        return None
    if isinstance(value, dict):
        return value.get("default")
    return str(value)


def toi_to_seconds(value: str | None) -> int | None:
    """'16:31' -> 991, '960:33' -> 57633."""
    if not value:
        return None
    minutes, _, seconds = value.partition(":")
    return int(minutes) * 60 + int(seconds or 0)


def fraction(value: float | None) -> float | None:
    """Percentages as fractions (0.206). Some non-NHL rows come as percent (20.6, 100.0)."""
    if value is None:
        return None
    return value / 100 if value > 1 else value


def _date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def _ts(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value.replace("Z", "+00:00")) if value else None


@dataclass(frozen=True)
class Team:
    team_abbrev: str
    name: str
    common_name: str | None = None
    conference: str | None = None
    division: str | None = None
    logo_url: str | None = None
    nhl_team_id: int | None = None


@dataclass(frozen=True)
class Standing:
    snapshot_date: date
    team_abbrev: str
    season_id: int
    games_played: int
    wins: int
    losses: int
    ot_losses: int
    points: int
    goals_for: int
    goals_against: int


@dataclass(frozen=True)
class Player:
    player_id: int
    first_name: str
    last_name: str
    birth_date: date | None
    birth_city: str | None
    birth_country: str | None
    position: str | None
    shoots_catches: str | None
    height_cm: int | None
    weight_kg: int | None
    headshot_url: str | None
    current_team_abbrev: str | None = None
    is_active: bool | None = None


@dataclass(frozen=True)
class RosterEntry:
    season_id: int
    team_abbrev: str
    player_id: int
    sweater_number: int | None
    position: str | None


@dataclass(frozen=True)
class SkaterSeason:
    player_id: int
    season_id: int
    game_type: int
    league: str
    sequence: int
    team_name: str | None
    games_played: int | None
    goals: int | None
    assists: int | None
    points: int | None
    plus_minus: int | None
    pim: int | None
    shots: int | None
    pp_goals: int | None
    pp_points: int | None
    sh_goals: int | None
    gw_goals: int | None
    toi_per_game_sec: int | None
    faceoff_win_pct: float | None
    shooting_pct: float | None


@dataclass(frozen=True)
class GoalieSeason:
    player_id: int
    season_id: int
    game_type: int
    league: str
    sequence: int
    team_name: str | None
    games_played: int | None
    games_started: int | None
    wins: int | None
    losses: int | None
    ot_losses: int | None
    shots_against: int | None
    goals_against: int | None
    goals_against_avg: float | None
    save_pct: float | None
    shutouts: int | None
    toi_sec: int | None


@dataclass(frozen=True)
class Game:
    game_id: int
    season_id: int
    game_type: int
    game_date: date
    start_time_utc: datetime | None
    venue: str | None
    home_team: str
    away_team: str
    home_score: int | None
    away_score: int | None
    game_state: str | None
    last_period_type: str | None


# ----------------------------------------------------------------- standings
def parse_standings(payload: dict) -> tuple[list[Team], list[Standing]]:
    teams: list[Team] = []
    standings: list[Standing] = []
    for row in payload.get("standings", []):
        abbrev = text(row["teamAbbrev"])
        teams.append(
            Team(
                team_abbrev=abbrev,
                name=text(row["teamName"]),
                common_name=text(row.get("teamCommonName")),
                conference=row.get("conferenceName"),
                division=row.get("divisionName"),
                logo_url=primary_logo(row.get("teamLogo")),
            )
        )
        standings.append(
            Standing(
                snapshot_date=_date(row["date"]),
                team_abbrev=abbrev,
                season_id=row["seasonId"],
                games_played=row.get("gamesPlayed", 0),
                wins=row.get("wins", 0),
                losses=row.get("losses", 0),
                ot_losses=row.get("otLosses", 0),
                points=row.get("points", 0),
                goals_for=row.get("goalFor", 0),
                goals_against=row.get("goalAgainst", 0),
            )
        )
    return teams, standings


# ----------------------------------------------------------------- roster
def _player_from_roster(p: dict, team_abbrev: str) -> Player:
    return Player(
        player_id=p["id"],
        first_name=text(p["firstName"]),
        last_name=text(p["lastName"]),
        birth_date=_date(p.get("birthDate")),
        birth_city=text(p.get("birthCity")),
        birth_country=p.get("birthCountry"),
        position=p.get("positionCode"),
        shoots_catches=p.get("shootsCatches"),
        height_cm=p.get("heightInCentimeters"),
        weight_kg=p.get("weightInKilograms"),
        headshot_url=p.get("headshot"),
        current_team_abbrev=team_abbrev,
        is_active=True,
    )


def parse_roster(
    payload: dict, team_abbrev: str, season_id: int
) -> tuple[list[Player], list[RosterEntry]]:
    players: list[Player] = []
    entries: list[RosterEntry] = []
    for group in ("forwards", "defensemen", "goalies"):
        for p in payload.get(group, []):
            players.append(_player_from_roster(p, team_abbrev))
            entries.append(
                RosterEntry(
                    season_id=season_id,
                    team_abbrev=team_abbrev,
                    player_id=p["id"],
                    sweater_number=p.get("sweaterNumber"),
                    position=p.get("positionCode"),
                )
            )
    return players, entries


# ----------------------------------------------------------------- player landing
def parse_player_landing(
    payload: dict,
) -> tuple[Player, list[SkaterSeason], list[GoalieSeason]]:
    pid = payload["playerId"]
    player = Player(
        player_id=pid,
        first_name=text(payload["firstName"]),
        last_name=text(payload["lastName"]),
        birth_date=_date(payload.get("birthDate")),
        birth_city=text(payload.get("birthCity")),
        birth_country=payload.get("birthCountry"),
        position=payload.get("position"),
        shoots_catches=payload.get("shootsCatches"),
        height_cm=payload.get("heightInCentimeters"),
        weight_kg=payload.get("weightInKilograms"),
        headshot_url=payload.get("headshot"),
        current_team_abbrev=payload.get("currentTeamAbbrev"),
        is_active=payload.get("isActive"),
    )
    is_goalie = player.position == "G"
    skaters: list[SkaterSeason] = []
    goalies: list[GoalieSeason] = []
    for s in payload.get("seasonTotals", []):
        common = dict(
            player_id=pid,
            season_id=s["season"],
            game_type=s["gameTypeId"],
            league=s.get("leagueAbbrev", "?"),
            sequence=s.get("sequence", 1),
            team_name=text(s.get("teamName")),
            games_played=s.get("gamesPlayed"),
        )
        if is_goalie:
            goalies.append(
                GoalieSeason(
                    **common,
                    games_started=s.get("gamesStarted"),
                    wins=s.get("wins"),
                    losses=s.get("losses"),
                    ot_losses=s.get("otLosses"),
                    shots_against=s.get("shotsAgainst"),
                    goals_against=s.get("goalsAgainst"),
                    goals_against_avg=s.get("goalsAgainstAvg"),
                    save_pct=fraction(s.get("savePctg")),
                    shutouts=s.get("shutouts"),
                    toi_sec=toi_to_seconds(s.get("timeOnIce")),
                )
            )
        else:
            skaters.append(
                SkaterSeason(
                    **common,
                    goals=s.get("goals"),
                    assists=s.get("assists"),
                    points=s.get("points"),
                    plus_minus=s.get("plusMinus"),
                    pim=s.get("pim"),
                    shots=s.get("shots"),
                    pp_goals=s.get("powerPlayGoals"),
                    pp_points=s.get("powerPlayPoints"),
                    sh_goals=s.get("shorthandedGoals"),
                    gw_goals=s.get("gameWinningGoals"),
                    toi_per_game_sec=toi_to_seconds(s.get("avgToi")),
                    faceoff_win_pct=fraction(s.get("faceoffWinningPctg")),
                    shooting_pct=fraction(s.get("shootingPctg")),
                )
            )
    return player, skaters, goalies


# ----------------------------------------------------------------- schedule
def parse_schedule(payload: dict) -> tuple[list[Game], list[Team]]:
    """Games from /club-schedule-season, plus the team ids it reveals."""
    games: list[Game] = []
    teams: dict[str, Team] = {}
    for g in payload.get("games", []):
        home, away = g["homeTeam"], g["awayTeam"]
        for t in (home, away):
            teams.setdefault(
                t["abbrev"],
                Team(
                    team_abbrev=t["abbrev"],
                    name=" ".join(
                        x for x in (text(t.get("placeName")), text(t.get("commonName"))) if x
                    ),
                    common_name=text(t.get("commonName")),
                    logo_url=primary_logo(t.get("logo")),
                    nhl_team_id=t.get("id"),
                ),
            )
        games.append(
            Game(
                game_id=g["id"],
                season_id=g["season"],
                game_type=g["gameType"],
                game_date=_date(g["gameDate"]),
                start_time_utc=_ts(g.get("startTimeUTC")),
                venue=text(g.get("venue")),
                home_team=home["abbrev"],
                away_team=away["abbrev"],
                home_score=home.get("score"),
                away_score=away.get("score"),
                game_state=g.get("gameState"),
                last_period_type=(g.get("gameOutcome") or {}).get("lastPeriodType"),
            )
        )
    return games, list(teams.values())
