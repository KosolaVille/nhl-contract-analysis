"""Ingest orchestration.

Order: standings (teams) -> per team: roster, schedule -> per player: landing (stats).
Each team is committed separately, so one failing team does not lose the others;
the run is then marked 'partial'.
"""

from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass, field

import psycopg

from nhl_ingest import parsers
from nhl_ingest import repository as repo
from nhl_ingest.client import NhlSource

log = logging.getLogger("nhl.ingest")


@dataclass
class IngestResult:
    run_id: int
    status: str
    stats: Counter = field(default_factory=Counter)
    errors: list[str] = field(default_factory=list)


def run_ingest(
    conn: psycopg.Connection,
    source: NhlSource,
    teams: list[str] | None = None,
    season_id: int | None = None,
    player_stats: bool = True,
    schedule: bool = True,
) -> IngestResult:
    params = {
        "teams": teams or "all",
        "season_id": season_id,
        "player_stats": player_stats,
        "schedule": schedule,
    }
    run_id = repo.start_run(conn, "nhl_daily", params)
    result = IngestResult(run_id=run_id, status="running")
    stats = result.stats

    try:
        # 1. Standings -> teams and the current season
        resp = source.get("/standings/now")
        repo.archive_response(conn, run_id, resp)
        team_rows, standing_rows = parsers.parse_standings(resp.data)
        if season_id is None:
            season_id = standing_rows[0].season_id if standing_rows else None
        if season_id is None:
            raise RuntimeError("could not determine the current season from standings")
        repo.ensure_season(conn, season_id)
        stats["teams"] += repo.upsert_teams(conn, team_rows)
        stats["standings"] += repo.upsert_standings(conn, standing_rows)
        conn.commit()

        selected = [t.team_abbrev for t in team_rows]
        if teams:
            wanted = {t.upper() for t in teams}
            selected = [t for t in selected if t in wanted]

        # 2. Per team
        player_ids: set[int] = set()
        for abbrev in selected:
            try:
                player_ids |= _ingest_team(conn, source, run_id, abbrev, season_id, schedule, stats)
                conn.commit()
            except Exception as exc:  # keep going with other teams
                conn.rollback()
                log.exception("team %s failed", abbrev)
                result.errors.append(f"{abbrev}: {exc}")

        # 3. Per player
        if player_stats:
            for pid in sorted(player_ids):
                try:
                    _ingest_player(conn, source, run_id, pid, stats)
                    conn.commit()
                except Exception as exc:
                    conn.rollback()
                    log.exception("player %s failed", pid)
                    result.errors.append(f"player {pid}: {exc}")

        result.status = "partial" if result.errors else "success"
        repo.finish_run(conn, run_id, result.status, dict(stats), "\n".join(result.errors) or None)
    except Exception as exc:
        conn.rollback()
        result.status = "failed"
        result.errors.append(str(exc))
        repo.finish_run(conn, run_id, "failed", dict(stats), str(exc))
        log.exception("ingest run %s failed", run_id)

    log.info("run %s %s: %s", run_id, result.status, dict(stats))
    return result


def _ingest_team(
    conn: psycopg.Connection,
    source: NhlSource,
    run_id: int,
    abbrev: str,
    season_id: int,
    schedule: bool,
    stats: Counter,
) -> set[int]:
    resp = source.get(f"/roster/{abbrev}/{season_id}")
    if repo.archive_response(conn, run_id, resp):
        stats["changed_payloads"] += 1
    players, entries = parsers.parse_roster(resp.data, abbrev, season_id)
    stats["players"] += repo.upsert_players(conn, run_id, players)
    stats["roster_entries"] += repo.upsert_roster_entries(conn, entries)

    if schedule:
        resp = source.get(f"/club-schedule-season/{abbrev}/{season_id}")
        if repo.archive_response(conn, run_id, resp):
            stats["changed_payloads"] += 1
        games, sched_teams = parsers.parse_schedule(resp.data)
        repo.upsert_teams(conn, sched_teams)
        stats["games"] += repo.upsert_games(conn, games)

    return {p.player_id for p in players}


def _ingest_player(
    conn: psycopg.Connection, source: NhlSource, run_id: int, player_id: int, stats: Counter
) -> None:
    resp = source.get(f"/player/{player_id}/landing")
    if not repo.archive_response(conn, run_id, resp):
        stats["unchanged_player_payloads"] += 1
        return  # nothing new since the last run
    player, skater_rows, goalie_rows = parsers.parse_player_landing(resp.data)
    repo.upsert_players(conn, run_id, [player])
    stats["skater_seasons"] += repo.upsert_skater_stats(conn, skater_rows)
    stats["goalie_seasons"] += repo.upsert_goalie_stats(conn, goalie_rows)
