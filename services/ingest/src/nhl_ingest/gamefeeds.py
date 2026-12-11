"""Pure parsers for game-level feeds: NHL shift charts, NHL play-by-play, NHL game lists,
MoneyPuck shot data and MoneyPuck lines. They feed the RAPM model (Ville 2026-12-10).

No I/O here. Times become seconds from the start of the game:
(period - 1) * 1200 + seconds elapsed in the period. Regular-season overtime is period 4;
the shootout (period 5 in the regular season) is left out.
"""

from __future__ import annotations

import csv
import io
import zipfile
from dataclasses import dataclass
from typing import Any

PERIOD_SEC = 1200
SHIFT_TYPE_CODE = 517  # shift charts list goals too (typeCode 505); only shifts are kept


def clock_sec(mmss: str | None) -> int | None:
    """'12:34' -> 754. None or malformed -> None."""
    if not mmss or ":" not in mmss:
        return None
    m, s = mmss.split(":", 1)
    try:
        return int(m) * 60 + int(s)
    except ValueError:
        return None


def game_sec(period: int, mmss: str | None) -> int | None:
    t = clock_sec(mmss)
    return None if t is None else (period - 1) * PERIOD_SEC + t


def season_of_game(game_id: int) -> int:
    """2024020001 -> 20242025."""
    y = game_id // 1_000_000
    return y * 10000 + y + 1


def game_type_of(game_id: int) -> int:
    """2024020001 -> 2 (regular season); 2024030111 -> 3 (playoffs)."""
    return (game_id // 10_000) % 100


# ---------------------------------------------------------------- game list
# The stats REST game list (/stats/rest/en/game) answers "Invalid filter" since
# 2026-12-11, so games come from the web API's weekly schedule: /schedule/{date} returns
# the week from that date (gameWeek) and nextStartDate.
def schedule_endpoint(day: str) -> str:
    return f"/schedule/{day}"


def season_window(season_id: int) -> tuple[str, str]:
    """Dates that hold every game of a season (COVID seasons ran into the summer)."""
    y = season_id // 10000
    return f"{y}-09-01", f"{y + 1}-10-15"


@dataclass(frozen=True)
class GameRef:
    game_id: int
    season_id: int
    game_type: int
    game_date: str | None
    home_team_id: int | None
    away_team_id: int | None


@dataclass(frozen=True)
class ScheduleWeek:
    games: list[GameRef]
    next_start: str | None


def parse_schedule_week(payload: dict[str, Any]) -> ScheduleWeek:
    games = []
    for day in payload.get("gameWeek", []):
        for g in day.get("games", []):
            gid = int(g["id"])
            games.append(
                GameRef(
                    game_id=gid,
                    season_id=int(g.get("season") or season_of_game(gid)),
                    game_type=int(g.get("gameType") or game_type_of(gid)),
                    game_date=day.get("date"),
                    home_team_id=(g.get("homeTeam") or {}).get("id"),
                    away_team_id=(g.get("awayTeam") or {}).get("id"),
                )
            )
    return ScheduleWeek(games, payload.get("nextStartDate"))


# ------------------------------------------------------------- shift charts
def shifts_endpoint(game_id: int) -> str:
    return f"/stats/rest/en/shiftcharts?cayenneExp=gameId={game_id}"


@dataclass(frozen=True)
class Shift:
    game_id: int
    player_id: int
    team_id: int
    period: int
    start_sec: int
    end_sec: int


def parse_shifts(payload: dict[str, Any], game_id: int) -> list[Shift]:
    """Shifts only. Rows without a usable start/end or with end <= start are dropped,
    as are duplicates (the feed sometimes repeats a shift) and regular-season shootouts."""
    regular = game_type_of(game_id) == 2
    seen: set[tuple[int, int, int]] = set()
    out = []
    for r in stats_rows(payload, f"shifts {game_id}"):
        type_code = r.get("typeCode")
        if type_code is not None and int(type_code) != SHIFT_TYPE_CODE:
            continue
        if type_code is None and r.get("eventDescription"):
            continue
        period = r.get("period")
        if r.get("playerId") is None or r.get("teamId") is None or not period:
            continue
        period = int(period)
        if regular and period > 4:
            continue
        start = game_sec(period, r.get("startTime"))
        end = game_sec(period, r.get("endTime"))
        if start is None or end is None or end <= start:
            continue
        key = (int(r["playerId"]), period, start)
        if key in seen:
            continue
        seen.add(key)
        out.append(Shift(game_id, int(r["playerId"]), int(r["teamId"]), period, start, end))
    return out


MIN_SHIFTS_PER_TEAM = 150  # a full game has ~350 per team; far fewer means a broken feed


def shift_problem(shifts: list[Shift], team_ids: tuple[int | None, int | None]) -> str | None:
    """Why a game's shifts look incomplete, or None if they look whole: both teams present
    with enough shifts, and all three regulation periods covered."""
    if not shifts:
        return "no shifts"
    per_team: dict[int, int] = {}
    for s in shifts:
        per_team[s.team_id] = per_team.get(s.team_id, 0) + 1
    for tid in team_ids:
        if tid is not None and per_team.get(tid, 0) < MIN_SHIFTS_PER_TEAM:
            return f"team {tid}: {per_team.get(tid, 0)} shifts"
    if len(per_team) < 2:
        return f"shifts for {len(per_team)} team(s)"
    periods = {s.period for s in shifts}
    if not {1, 2, 3} <= periods:
        return f"periods covered {sorted(periods)}"
    return None


def stats_rows(payload: dict[str, Any], endpoint: str) -> list[dict[str, Any]]:
    """The rows of a stats REST answer, refusing a silently truncated one."""
    data = payload.get("data", [])
    total = payload.get("total")
    if total is not None and int(total) != len(data):
        raise ValueError(f"{endpoint}: got {len(data)} rows of {total}")
    return data


# -------------------------------------------------------------- play-by-play
def pbp_endpoint(game_id: int) -> str:
    return f"/gamecenter/{game_id}/play-by-play"


@dataclass(frozen=True)
class PbpEvent:
    game_id: int
    event_id: int
    sort_order: int | None
    period: int
    game_sec: int
    type_key: str
    owner_team_id: int | None
    zone_code: str | None
    situation_code: str | None
    home_score: int | None
    away_score: int | None


@dataclass(frozen=True)
class PbpGame:
    game_id: int
    season_id: int
    game_type: int
    home_team_id: int | None
    away_team_id: int | None
    events: list[PbpEvent]


def parse_pbp(payload: dict[str, Any], game_id: int) -> PbpGame:
    regular = game_type_of(game_id) == 2
    events = []
    for p in payload.get("plays", []):
        pd = p.get("periodDescriptor") or {}
        period = pd.get("number")
        if (pd.get("periodType") or "").upper() == "SO" or (regular and (period or 0) > 4):
            continue
        sec = game_sec(int(period), p.get("timeInPeriod")) if period else None
        if sec is None or p.get("eventId") is None:
            continue
        d = p.get("details") or {}
        zone = d.get("zoneCode")
        events.append(
            PbpEvent(
                game_id=game_id,
                event_id=int(p["eventId"]),
                sort_order=p.get("sortOrder"),
                period=int(period),
                game_sec=sec,
                type_key=p.get("typeDescKey") or str(p.get("typeCode", "")),
                owner_team_id=d.get("eventOwnerTeamId"),
                zone_code=zone if zone in ("O", "D", "N") else None,
                situation_code=p.get("situationCode"),
                home_score=d.get("homeScore"),
                away_score=d.get("awayScore"),
            )
        )
    home = payload.get("homeTeam") or {}
    away = payload.get("awayTeam") or {}
    return PbpGame(
        game_id=game_id,
        season_id=int(payload.get("season") or season_of_game(game_id)),
        game_type=int(payload.get("gameType") or game_type_of(game_id)),
        home_team_id=home.get("id"),
        away_team_id=away.get("id"),
        events=events,
    )


# ------------------------------------------------------------ MoneyPuck shots
MONEYPUCK_DOWNLOADS = "https://peter-tanner.com/moneypuck/downloads"


def moneypuck_shots_url(start_year: int) -> str:
    """The per-season zip linked from moneypuck.com/data.htm. 2024 means 2024-25."""
    return f"{MONEYPUCK_DOWNLOADS}/shots_{start_year}.zip"


def moneypuck_lines_path(start_year: int, playoffs: bool = False) -> str:
    phase = "playoffs" if playoffs else "regular"
    return f"/moneypuck/playerData/seasonSummary/{start_year}/{phase}/lines.csv"


def csv_from_zip(blob: bytes) -> str:
    """The single CSV inside a MoneyPuck zip."""
    with zipfile.ZipFile(io.BytesIO(blob)) as zf:
        names = [n for n in zf.namelist() if n.lower().endswith(".csv")]
        if len(names) != 1:
            raise ValueError(f"expected one CSV in the zip, found {names}")
        return zf.read(names[0]).decode("utf-8-sig")


@dataclass(frozen=True)
class MoneyPuckShot:
    season_id: int
    game_id: int
    shot_id: int
    game_type: int
    period: int
    game_sec: int
    event: str
    team_code: str
    is_home: bool
    home_skaters: int | None
    away_skaters: int | None
    x_goal: float
    shooter_id: int | None
    empty_net: bool
    home_goals: int | None
    away_goals: int | None


SHOT_REQUIRED = ("season", "game_id", "shotID", "period", "time", "event", "teamCode",
                 "isHomeTeam", "xGoal")  # fmt: skip


def _i(v: Any) -> int | None:
    if v is None or v == "":
        return None
    return int(round(float(v)))


def parse_moneypuck_shots(text: str, regular_only: bool = True) -> list[MoneyPuckShot]:
    """One row per unblocked shot attempt (MoneyPuck has no blocked shots). MoneyPuck's
    game_id is the NHL id without the year (20001); the full id is year * 1e6 + it."""
    reader = csv.DictReader(io.StringIO(text))
    missing = [c for c in SHOT_REQUIRED if c not in (reader.fieldnames or [])]
    if missing:
        raise ValueError(f"MoneyPuck shots CSV lacks columns {missing}")
    out = []
    for r in reader:
        year = _i(r["season"])
        playoff = _i(r.get("isPlayoffGame")) == 1
        if regular_only and playoff:
            continue
        period = _i(r["period"])
        sec = _i(r["time"])
        if year is None or period is None or sec is None:
            raise ValueError(f"MoneyPuck shot without season/period/time: {dict(r)}")
        if period > 4 and not playoff:
            continue  # regular-season shootout attempts
        mp_game, shot_id = _i(r["game_id"]), _i(r["shotID"])
        if not mp_game or shot_id is None:
            raise ValueError(f"MoneyPuck shot without game_id/shotID: {dict(r)}")
        out.append(
            MoneyPuckShot(
                season_id=year * 10000 + year + 1,
                game_id=year * 1_000_000 + mp_game,
                shot_id=shot_id,
                game_type=3 if playoff else 2,
                period=period,
                game_sec=sec,
                event=r["event"],
                team_code=r["teamCode"],
                is_home=_i(r["isHomeTeam"]) == 1,
                home_skaters=_i(r.get("homeSkatersOnIce")),
                away_skaters=_i(r.get("awaySkatersOnIce")),
                x_goal=float(r["xGoal"]),
                shooter_id=_i(r.get("shooterPlayerId")) or None,
                empty_net=_i(r.get("shotOnEmptyNet")) == 1,
                home_goals=_i(r.get("homeTeamGoals")),
                away_goals=_i(r.get("awayTeamGoals")),
            )
        )
    return out


# ------------------------------------------------------------ MoneyPuck lines
@dataclass(frozen=True)
class MoneyPuckLine:
    season_id: int
    game_type: int
    team: str
    line_id: str
    situation: str
    position: str | None
    name: str | None
    games_played: int | None
    icetime_sec: float | None
    xgoals_pct: float | None
    data: dict[str, Any]


LINE_REQUIRED = ("lineId", "season", "team", "situation", "icetime")


def parse_moneypuck_lines(text: str, game_type: int = 2) -> list[MoneyPuckLine]:
    reader = csv.DictReader(io.StringIO(text))
    missing = [c for c in LINE_REQUIRED if c not in (reader.fieldnames or [])]
    if missing:
        raise ValueError(f"MoneyPuck lines CSV lacks columns {missing}")
    out = []
    for r in reader:
        year = _i(r.get("season"))
        if year is None or not r.get("lineId") or not r.get("team"):
            continue
        out.append(
            MoneyPuckLine(
                season_id=year * 10000 + year + 1,
                game_type=game_type,
                team=r["team"],
                line_id=r["lineId"],
                situation=r.get("situation") or "all",
                position=r.get("position") or None,
                name=r.get("name") or None,
                games_played=_i(r.get("games_played")),
                icetime_sec=float(r["icetime"]) if r.get("icetime") else None,
                xgoals_pct=float(r["xGoalsPercentage"]) if r.get("xGoalsPercentage") else None,
                data=dict(r),
            )
        )
    return out
