"""Pure parsers for season-level reports: NHL stats REST and MoneyPuck CSVs.

NHL stats REST (https://api.nhle.com/stats/rest/en/...) returns {"data": [...], "total": n}
with at most 100 rows per page. MoneyPuck season summaries are CSV files with one row per
player, season and situation. No I/O here.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from nhl_ingest.parsers import fraction

STATS_PAGE_SIZE = 100

SKATER_REPORTS = ("summary", "timeonice", "summaryshooting")
GOALIE_REPORTS = ("summary",)


def report_endpoint(
    kind: str, report: str, season_id: int, game_type: int = 2, start: int = 0
) -> str:
    """Path for one page of a stats REST report. Sorted by playerId so paging is stable.

    Since about 2026-12-17 the API answers 400 "Unsupported request" to anything but this
    form: game type first, the season as a range (upper bound first), a JSON sort, and
    isAggregate and isGame given."""
    exp = quote(f"gameTypeId={game_type} and seasonId<={season_id} and seasonId>={season_id}")
    sort = quote('[{"property":"playerId","direction":"ASC"}]')
    return (
        f"/stats/rest/en/{kind}/{report}?isAggregate=false&isGame=false"
        f"&sort={sort}&start={start}&limit={STATS_PAGE_SIZE}&cayenneExp={exp}"
    )


def season_ids(from_season: int, to_season: int) -> list[int]:
    """20152016..20172018 -> [20152016, 20162017, 20172018]."""
    start, end = from_season // 10000, to_season // 10000
    return [y * 10000 + y + 1 for y in range(start, end + 1)]


def _int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    return int(round(float(value)))


def _num(value: Any) -> float | None:
    if value is None or value == "":
        return None
    return float(value)


# ------------------------------------------------------------ NHL stats REST
@dataclass(frozen=True)
class SkaterSummary:
    player_id: int
    season_id: int
    game_type: int
    full_name: str | None
    position: str | None
    shoots: str | None
    team_abbrevs: str | None
    games_played: int | None
    goals: int | None
    assists: int | None
    points: int | None
    plus_minus: int | None
    pim: int | None
    shots: int | None
    shooting_pct: float | None
    ev_goals: int | None
    ev_points: int | None
    pp_goals: int | None
    pp_points: int | None
    sh_goals: int | None
    sh_points: int | None
    gw_goals: int | None
    ot_goals: int | None
    faceoff_win_pct: float | None


@dataclass(frozen=True)
class SkaterTimeOnIce:
    player_id: int
    season_id: int
    game_type: int
    full_name: str | None
    position: str | None
    team_abbrevs: str | None
    games_played: int | None
    toi_sec: int | None
    ev_toi_sec: int | None
    pp_toi_sec: int | None
    sh_toi_sec: int | None
    shifts: int | None


@dataclass(frozen=True)
class SkaterShooting:
    player_id: int
    season_id: int
    game_type: int
    full_name: str | None
    position: str | None
    team_abbrevs: str | None
    games_played: int | None
    sat_for: int | None
    sat_against: int | None
    sat_relative: float | None
    usat_for: int | None
    usat_against: int | None
    usat_relative: float | None
    toi_5v5_per_game_sec: float | None


@dataclass(frozen=True)
class GoalieSummary:
    player_id: int
    season_id: int
    game_type: int
    full_name: str | None
    catches: str | None
    team_abbrevs: str | None
    games_played: int | None
    games_started: int | None
    wins: int | None
    losses: int | None
    ot_losses: int | None
    shutouts: int | None
    shots_against: int | None
    saves: int | None
    goals_against: int | None
    save_pct: float | None
    goals_against_avg: float | None
    toi_sec: int | None


def _common(row: dict, game_type: int) -> dict:
    return {
        "player_id": int(row["playerId"]),
        "season_id": int(row["seasonId"]),
        "game_type": game_type,
        "full_name": row.get("skaterFullName") or row.get("goalieFullName"),
        "team_abbrevs": row.get("teamAbbrevs"),
        "games_played": _int(row.get("gamesPlayed")),
    }


def parse_skater_summary(payload: dict, game_type: int = 2) -> list[SkaterSummary]:
    return [
        SkaterSummary(
            **_common(r, game_type),
            position=r.get("positionCode"),
            shoots=r.get("shootsCatches"),
            goals=_int(r.get("goals")),
            assists=_int(r.get("assists")),
            points=_int(r.get("points")),
            plus_minus=_int(r.get("plusMinus")),
            pim=_int(r.get("penaltyMinutes")),
            shots=_int(r.get("shots")),
            shooting_pct=fraction(r.get("shootingPct")),
            ev_goals=_int(r.get("evGoals")),
            ev_points=_int(r.get("evPoints")),
            pp_goals=_int(r.get("ppGoals")),
            pp_points=_int(r.get("ppPoints")),
            sh_goals=_int(r.get("shGoals")),
            sh_points=_int(r.get("shPoints")),
            gw_goals=_int(r.get("gameWinningGoals")),
            ot_goals=_int(r.get("otGoals")),
            faceoff_win_pct=fraction(r.get("faceoffWinPct")),
        )
        for r in payload.get("data", [])
    ]


def parse_skater_timeonice(payload: dict, game_type: int = 2) -> list[SkaterTimeOnIce]:
    return [
        SkaterTimeOnIce(
            **_common(r, game_type),
            position=r.get("positionCode"),
            toi_sec=_int(r.get("timeOnIce")),
            ev_toi_sec=_int(r.get("evTimeOnIce")),
            pp_toi_sec=_int(r.get("ppTimeOnIce")),
            sh_toi_sec=_int(r.get("shTimeOnIce")),
            shifts=_int(r.get("shifts")),
        )
        for r in payload.get("data", [])
    ]


def parse_skater_shooting(payload: dict, game_type: int = 2) -> list[SkaterShooting]:
    return [
        SkaterShooting(
            **_common(r, game_type),
            position=r.get("positionCode"),
            sat_for=_int(r.get("satFor")),
            sat_against=_int(r.get("satAgainst")),
            sat_relative=_num(r.get("satRelative")),
            usat_for=_int(r.get("usatFor")),
            usat_against=_int(r.get("usatAgainst")),
            usat_relative=_num(r.get("usatRelative")),
            toi_5v5_per_game_sec=_num(r.get("timeOnIcePerGame5v5")),
        )
        for r in payload.get("data", [])
    ]


def parse_goalie_summary(payload: dict, game_type: int = 2) -> list[GoalieSummary]:
    return [
        GoalieSummary(
            **_common(r, game_type),
            catches=r.get("shootsCatches"),
            games_started=_int(r.get("gamesStarted")),
            wins=_int(r.get("wins")),
            losses=_int(r.get("losses")),
            ot_losses=_int(r.get("otLosses")),
            shutouts=_int(r.get("shutouts")),
            shots_against=_int(r.get("shotsAgainst")),
            saves=_int(r.get("saves")),
            goals_against=_int(r.get("goalsAgainst")),
            save_pct=fraction(r.get("savePct")),
            goals_against_avg=_num(r.get("goalsAgainstAverage")),
            toi_sec=_int(r.get("timeOnIce")),
        )
        for r in payload.get("data", [])
    ]


REPORT_PARSERS = {
    ("skater", "summary"): parse_skater_summary,
    ("skater", "timeonice"): parse_skater_timeonice,
    ("skater", "summaryshooting"): parse_skater_shooting,
    ("goalie", "summary"): parse_goalie_summary,
}


# ------------------------------------------------------------------ MoneyPuck
MONEYPUCK_CREDIT = "Advanced stats (xGoals, Corsi, Fenwick) courtesy of MoneyPuck.com"


def moneypuck_path(start_year: int, kind: str, playoffs: bool = False) -> str:
    """kind is 'skaters' or 'goalies'. 2024 means the 2024-25 season."""
    phase = "playoffs" if playoffs else "regular"
    return f"/moneypuck/playerData/seasonSummary/{start_year}/{phase}/{kind}.csv"


@dataclass(frozen=True)
class MoneyPuckSkater:
    player_id: int
    season_id: int
    game_type: int
    situation: str
    name: str | None
    team: str | None
    position: str | None
    games_played: int | None
    icetime_sec: float | None
    shifts: int | None
    game_score: float | None
    on_ice_xgoals_pct: float | None
    off_ice_xgoals_pct: float | None
    on_ice_corsi_pct: float | None
    off_ice_corsi_pct: float | None
    on_ice_fenwick_pct: float | None
    off_ice_fenwick_pct: float | None
    i_xgoals: float | None
    i_goals: int | None
    i_points: int | None
    i_primary_assists: int | None
    i_secondary_assists: int | None
    i_shots_on_goal: int | None
    on_ice_xgoals_for: float | None
    on_ice_xgoals_against: float | None
    on_ice_goals_for: int | None
    on_ice_goals_against: int | None
    data: dict


@dataclass(frozen=True)
class MoneyPuckGoalie:
    player_id: int
    season_id: int
    game_type: int
    situation: str
    name: str | None
    team: str | None
    games_played: int | None
    icetime_sec: float | None
    xgoals: float | None
    goals: int | None
    unblocked_attempts: int | None
    shots_on_goal: int | None
    low_danger_shots: int | None
    medium_danger_shots: int | None
    high_danger_shots: int | None
    low_danger_xgoals: float | None
    medium_danger_xgoals: float | None
    high_danger_xgoals: float | None
    low_danger_goals: int | None
    medium_danger_goals: int | None
    high_danger_goals: int | None
    data: dict


def _csv_rows(text: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(text.lstrip("﻿"))))


def _mp_common(r: dict[str, str], game_type: int) -> dict:
    start_year = int(r["season"])
    return {
        "player_id": int(r["playerId"]),
        "season_id": start_year * 10000 + start_year + 1,
        "game_type": game_type,
        "situation": r["situation"],
        "name": r.get("name") or None,
        "team": r.get("team") or None,
        "games_played": _int(r.get("games_played")),
        "icetime_sec": _num(r.get("icetime")),
    }


def parse_moneypuck_skaters(text: str, game_type: int = 2) -> list[MoneyPuckSkater]:
    return [
        MoneyPuckSkater(
            **_mp_common(r, game_type),
            position=r.get("position") or None,
            shifts=_int(r.get("shifts")),
            game_score=_num(r.get("gameScore")),
            on_ice_xgoals_pct=_num(r.get("onIce_xGoalsPercentage")),
            off_ice_xgoals_pct=_num(r.get("offIce_xGoalsPercentage")),
            on_ice_corsi_pct=_num(r.get("onIce_corsiPercentage")),
            off_ice_corsi_pct=_num(r.get("offIce_corsiPercentage")),
            on_ice_fenwick_pct=_num(r.get("onIce_fenwickPercentage")),
            off_ice_fenwick_pct=_num(r.get("offIce_fenwickPercentage")),
            i_xgoals=_num(r.get("I_F_xGoals")),
            i_goals=_int(r.get("I_F_goals")),
            i_points=_int(r.get("I_F_points")),
            i_primary_assists=_int(r.get("I_F_primaryAssists")),
            i_secondary_assists=_int(r.get("I_F_secondaryAssists")),
            i_shots_on_goal=_int(r.get("I_F_shotsOnGoal")),
            on_ice_xgoals_for=_num(r.get("OnIce_F_xGoals")),
            on_ice_xgoals_against=_num(r.get("OnIce_A_xGoals")),
            on_ice_goals_for=_int(r.get("OnIce_F_goals")),
            on_ice_goals_against=_int(r.get("OnIce_A_goals")),
            data=dict(r),
        )
        for r in _csv_rows(text)
    ]


def parse_moneypuck_goalies(text: str, game_type: int = 2) -> list[MoneyPuckGoalie]:
    return [
        MoneyPuckGoalie(
            **_mp_common(r, game_type),
            xgoals=_num(r.get("xGoals")),
            goals=_int(r.get("goals")),
            unblocked_attempts=_int(r.get("unblocked_shot_attempts")),
            shots_on_goal=_int(r.get("ongoal")),
            low_danger_shots=_int(r.get("lowDangerShots")),
            medium_danger_shots=_int(r.get("mediumDangerShots")),
            high_danger_shots=_int(r.get("highDangerShots")),
            low_danger_xgoals=_num(r.get("lowDangerxGoals")),
            medium_danger_xgoals=_num(r.get("mediumDangerxGoals")),
            high_danger_xgoals=_num(r.get("highDangerxGoals")),
            low_danger_goals=_int(r.get("lowDangerGoals")),
            medium_danger_goals=_int(r.get("mediumDangerGoals")),
            high_danger_goals=_int(r.get("highDangerGoals")),
            data=dict(r),
        )
        for r in _csv_rows(text)
    ]
