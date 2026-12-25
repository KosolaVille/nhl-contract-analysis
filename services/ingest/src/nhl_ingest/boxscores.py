"""Who played in each finished game, and what the lines need: shift charts of each team's
latest games and MoneyPuck's season totals per line (Ville 2026-12-25).

`run_boxscores` is resumable: a game is loaded once, whole, when the NHL says it is final.
`run_lineup_feeds` keeps the shift charts of the latest games. The NHL leaves many of them
out or incomplete (about 4 in 10 games in 2026-27), so the newest ones are asked for again.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import psycopg

from nhl_ingest import gamefeeds as gf
from nhl_ingest import repository as repo
from nhl_ingest.client import NhlSource
from nhl_ingest.games import MAX_CONSECUTIVE_FAILURES, _finish_games, _load_game
from nhl_ingest.pipeline import IngestResult

log = logging.getLogger("nhl.ingest.boxscores")

FINISHED = ("OFF", "FINAL")
MIN_SKATERS = 15  # a team dresses 18; far fewer means a boxscore still being filled
SHIFT_GAMES = 10  # per team: enough to know who plays with whom when the last chart is missing
RETRY_GAMES = 2  # per team: charts can appear late, but old gaps stay gaps


@dataclass(frozen=True)
class GamePlayer:
    game_id: int
    team_abbrev: str
    player_id: int
    name: str
    sweater_number: int | None
    position: str
    toi_sec: int
    starter: bool = False
    shots_against: int | None = None
    goals_against: int | None = None


def boxscore_endpoint(game_id: int) -> str:
    return f"/gamecenter/{game_id}/boxscore"


def parse_boxscore(payload: dict[str, Any], game_id: int) -> list[GamePlayer]:
    """Everyone who dressed, both teams. Raises unless the game is final and both teams are
    whole, so half a game is never stored as a finished one."""
    if payload.get("gameState") not in FINISHED:
        raise ValueError(f"game {game_id} is not final: {payload.get('gameState')}")
    stats = payload.get("playerByGameStats") or {}
    out: list[GamePlayer] = []
    for side in ("homeTeam", "awayTeam"):
        abbrev = payload[side]["abbrev"]
        groups = stats.get(side) or {}
        rows = [
            _player(p, game_id, abbrev)
            for group in ("forwards", "defense", "goalies")
            for p in groups.get(group, [])
        ]
        skaters = sum(r.position != "G" for r in rows)
        starters = sum(r.starter for r in rows)
        if skaters < MIN_SKATERS or starters != 1:
            raise ValueError(f"game {game_id} {abbrev}: {skaters} skaters, {starters} starters")
        out += rows
    return out


def _player(p: dict[str, Any], game_id: int, abbrev: str) -> GamePlayer:
    goalie = p["position"] == "G"
    return GamePlayer(
        game_id=game_id,
        team_abbrev=abbrev,
        player_id=int(p["playerId"]),
        name=(p.get("name") or {}).get("default") or str(p["playerId"]),
        sweater_number=p.get("sweaterNumber"),
        position=p["position"],
        toi_sec=gf.clock_sec(p.get("toi")) or 0,
        starter=goalie and bool(p.get("starter")),
        shots_against=p.get("shotsAgainst") if goalie else None,
        goals_against=p.get("goalsAgainst") if goalie else None,
    )


def run_boxscores(
    conn: psycopg.Connection, web: NhlSource, season_id: int | None = None
) -> IngestResult:
    """Load every finished regular-season and playoff game of the season not loaded yet."""
    season_id = season_id or repo.latest_game_season(conn)
    run_id = repo.start_run(conn, "boxscores", {"season_id": season_id})
    result = IngestResult(run_id=run_id, status="running")
    failures = 0
    for game_id in repo.games_without_players(conn, season_id, FINISHED):
        try:
            rows = parse_boxscore(web.get(boxscore_endpoint(game_id)).data, game_id)
            repo.replace_game_players(conn, game_id, rows)
            conn.commit()
            result.stats["games_ok"] += 1
            result.stats["player_rows"] += len(rows)
            failures = 0
        except Exception as exc:  # noqa: BLE001 - tried again on the next run
            conn.rollback()
            result.stats["games_failed"] += 1
            result.errors.append(f"game {game_id}: {exc}")
            log.warning("boxscore %s failed: %s", game_id, exc)
            failures += 1
            if failures >= MAX_CONSECUTIVE_FAILURES:
                result.errors.append(f"{failures} failures in a row, stopped")
                break
    return _finish_games(conn, result)


def run_lineup_feeds(
    conn: psycopg.Connection, stats: NhlSource, web: NhlSource, season_id: int | None = None
) -> IngestResult:
    """Shift charts of each team's latest games, for working out the lines."""
    season_id = season_id or repo.latest_game_season(conn)
    run_id = repo.start_run(conn, "lineup_feeds", {"season_id": season_id})
    result = IngestResult(run_id=run_id, status="running")
    failures = 0
    for g in repo.games_for_lines(conn, season_id, SHIFT_GAMES, RETRY_GAMES):
        ref = gf.GameRef(
            g["game_id"], season_id, g["game_type"], None, g["home_team_id"], g["away_team_id"]
        )
        failures = failures + 1 if _load_game(conn, stats, web, ref, result) == "failed" else 0
        if failures >= MAX_CONSECUTIVE_FAILURES:
            result.errors.append(f"{failures} failures in a row, stopped")
            break
    return _finish_games(conn, result)
