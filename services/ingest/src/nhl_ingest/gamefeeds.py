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
from urllib.parse import quote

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
def games_endpoint(season_id: int, game_type: int = 2) -> str:
    exp = quote(f"season={season_id} and gameType={game_type}", safe="=")
    return f"/stats/rest/en/game?cayenneExp={exp}"


@dataclass(frozen=True)
class GameRef:
    game_id: int
    season_id: int
    game_type: int
    game_date: str | None
    home_team_id: int | None
    away_team_id: int | None


def parse_games(payload: dict[str, Any]) -> list[GameRef]:
    out = []
    for g in payload.get("data", []):
        gid = int(g["id"])
        out.append(
            GameRef(
                game_id=gid,
                season_id=int(g.get("season") or season_of_game(gid)),
                game_type=int(g.get("gameType") or game_type_of(gid)),
                game_date=g.get("gameDate"),
                home_team_id=g.get("homeTeamId"),
                away_team_id=g.get("visitingTeamId"),
            )
        )
    return sorted(out, key=lambda g: g.game_id)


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
    as are duplicates (the feed sometimes repeats a shift)."""
    seen: set[tuple[int, int, int]] = set()
    out = []
    for r in payload.get("data", []):
        type_code = r.get("typeCode")
        if type_code is not None and int(type_code) != SHIFT_TYPE_CODE:
            continue
        if type_code is None and r.get("eventDescription"):
            continue
        period = r.get("period")
        if r.get("playerId") is None or r.get("teamId") is None or not period:
            continue
        period = int(period)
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
    events = []
    for p in payload.get("plays", []):
        pd = p.get("periodDescriptor") or {}
        if (pd.get("periodType") or "").upper() == "SO":
            continue
        period = pd.get("number")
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
        if year is None or period is None or sec is None or period > 4 and not playoff:
            continue  # regular-season shootout attempts
        mp_game = _i(r["game_id"]) or 0
        out.append(
            MoneyPuckShot(
                season_id=year * 10000 + year + 1,
                game_id=year * 1_000_000 + mp_game,
                shot_id=_i(r["shotID"]) or 0,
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


def parse_moneypuck_lines(text: str, game_type: int = 2) -> list[MoneyPuckLine]:
    out = []
    for r in csv.DictReader(io.StringIO(text)):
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
