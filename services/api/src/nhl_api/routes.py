from datetime import date
from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query

from nhl_api import schemas
from nhl_api.db import get_conn

router = APIRouter(prefix="/api/v1")
Conn = Annotated[psycopg.Connection, Depends(get_conn)]

PLAYER_SUMMARY_COLS = """
    p.player_id, p.first_name, p.last_name, p.position, trim(p.current_team_abbrev) AS current_team_abbrev,
    p.birth_date, p.headshot_url
"""


@router.get("/teams", response_model=list[schemas.Team], tags=["teams"])
def list_teams(conn: Conn):
    return conn.execute(
        """
        SELECT trim(team_abbrev) AS team_abbrev, nhl_team_id, name, common_name,
               conference, division, logo_url
          FROM core.team WHERE conference IS NOT NULL ORDER BY name
        """
    ).fetchall()


@router.get("/teams/{abbrev}/roster", response_model=list[schemas.RosterPlayer], tags=["teams"])
def team_roster(conn: Conn, abbrev: str, season_id: int | None = None):
    season_id = season_id or _current_season(conn)
    return conn.execute(
        f"""
        SELECT {PLAYER_SUMMARY_COLS}, r.sweater_number, r.last_seen_at
          FROM core.roster_entry r
          JOIN core.player p USING (player_id)
         WHERE r.team_abbrev = %s AND r.season_id = %s
           AND r.last_seen_at >= (SELECT max(last_seen_at) - interval '1 day'
                                    FROM core.roster_entry
                                   WHERE team_abbrev = %s AND season_id = %s)
         ORDER BY p.position, p.last_name
        """,
        (abbrev.upper(), season_id, abbrev.upper(), season_id),
    ).fetchall()


@router.get("/standings", response_model=list[schemas.Standing], tags=["teams"])
def standings(conn: Conn):
    return conn.execute(
        """
        SELECT s.snapshot_date, trim(s.team_abbrev) AS team_abbrev, t.name, t.conference,
               t.division, s.games_played, s.wins, s.losses, s.ot_losses, s.points,
               s.goals_for, s.goals_against
          FROM core.team_standing s
          JOIN core.team t USING (team_abbrev)
         WHERE s.snapshot_date = (SELECT max(snapshot_date) FROM core.team_standing)
         ORDER BY s.points DESC, s.games_played ASC
        """
    ).fetchall()


@router.get("/players", response_model=list[schemas.PlayerSummary], tags=["players"])
def search_players(
    conn: Conn,
    q: Annotated[str | None, Query(description="Name search")] = None,
    team: str | None = None,
    position: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    return conn.execute(
        f"""
        SELECT {PLAYER_SUMMARY_COLS}
          FROM core.player p
         WHERE (%(q)s::text IS NULL
                OR (p.first_name || ' ' || p.last_name) ILIKE '%%' || %(q)s || '%%')
           AND (%(team)s::text IS NULL OR p.current_team_abbrev = %(team)s)
           AND (%(pos)s::text IS NULL OR p.position = %(pos)s)
         ORDER BY p.last_name, p.first_name
         LIMIT %(limit)s OFFSET %(offset)s
        """,
        {
            "q": q,
            "team": team.upper() if team else None,
            "pos": position.upper() if position else None,
            "limit": limit,
            "offset": offset,
        },
    ).fetchall()


@router.get("/players/{player_id}", response_model=schemas.Player, tags=["players"])
def get_player(conn: Conn, player_id: int):
    row = conn.execute(
        f"""
        SELECT {PLAYER_SUMMARY_COLS}, p.birth_city, p.birth_country, p.shoots_catches,
               p.height_cm, p.weight_kg, p.is_active, p.updated_at
          FROM core.player p WHERE p.player_id = %s
        """,
        (player_id,),
    ).fetchone()
    if not row:
        raise HTTPException(404, "player not found")
    return row


@router.get("/players/{player_id}/stats", response_model=schemas.PlayerStats, tags=["players"])
def player_stats(conn: Conn, player_id: int, nhl_only: bool = True):
    league_filter = "AND league = 'NHL'" if nhl_only else ""
    skater = conn.execute(
        f"""
        SELECT season_id, game_type, league, team_name, games_played, goals, assists, points,
               plus_minus, shots, toi_per_game_sec,
               round(points::numeric * 3600 / nullif(games_played * toi_per_game_sec, 0), 3)
                   AS points_per_60
          FROM core.skater_season_stats
         WHERE player_id = %s {league_filter}
         ORDER BY season_id, game_type, sequence
        """,
        (player_id,),
    ).fetchall()
    goalie = conn.execute(
        f"""
        SELECT season_id, game_type, league, team_name, games_played, wins, losses, ot_losses,
               goals_against_avg, save_pct, shutouts
          FROM core.goalie_season_stats
         WHERE player_id = %s {league_filter}
         ORDER BY season_id, game_type, sequence
        """,
        (player_id,),
    ).fetchall()
    if not skater and not goalie and not _player_exists(conn, player_id):
        raise HTTPException(404, "player not found")
    return {"player_id": player_id, "skater": skater, "goalie": goalie}


@router.get(
    "/players/{player_id}/contracts", response_model=list[schemas.Contract], tags=["contracts"]
)
def player_contracts(conn: Conn, player_id: int):
    return conn.execute(
        """
        SELECT contract_id, player_id, trim(signing_team_abbrev) AS signing_team_abbrev,
               start_season, length_years, cap_hit, cap_hit_pct, signing_status, expiry_status,
               has_nmc, has_ntc, status, approved_by, approved_at
          FROM contracts.v_contract_cap_pct
         WHERE player_id = %s
         ORDER BY start_season
        """,
        (player_id,),
    ).fetchall()


@router.get("/contracts/work-items", response_model=list[schemas.WorkItem], tags=["contracts"])
def contract_work_items(
    conn: Conn,
    status: Annotated[
        str | None, Query(description="open, in_progress, resolved, dismissed")
    ] = "open",
    kind: str | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
):
    return conn.execute(
        """
        SELECT w.work_item_id, w.kind, w.player_id, p.first_name, p.last_name,
               trim(w.team_abbrev) AS team_abbrev, w.details, w.status, w.created_at
          FROM contracts.work_item w
          JOIN core.player p USING (player_id)
         WHERE (%(status)s::text IS NULL OR w.status = %(status)s)
           AND (%(kind)s::text IS NULL OR w.kind = %(kind)s)
         ORDER BY w.created_at, w.work_item_id
         LIMIT %(limit)s
        """,
        {"status": status, "kind": kind, "limit": limit},
    ).fetchall()


@router.get("/contracts/review-queue", response_model=list[schemas.ReviewItem], tags=["contracts"])
def contract_review_queue(
    conn: Conn,
    status: str | None = "pending",
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
):
    return conn.execute(
        """
        SELECT review_item_id, work_item_id, extraction_id, proposed, validation_errors,
               status, reviewer, reviewed_at, decision_note, contract_id, created_at
          FROM contracts.review_item
         WHERE (%(status)s::text IS NULL OR status = %(status)s)
         ORDER BY created_at, review_item_id
         LIMIT %(limit)s
        """,
        {"status": status, "limit": limit},
    ).fetchall()


@router.get("/games", response_model=list[schemas.Game], tags=["games"])
def list_games(
    conn: Conn,
    team: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
):
    return conn.execute(
        """
        SELECT game_id, season_id, game_type, game_date, start_time_utc,
               trim(home_team) AS home_team, trim(away_team) AS away_team,
               home_score, away_score, game_state, last_period_type
          FROM core.game
         WHERE (%(team)s::text IS NULL OR home_team = %(team)s OR away_team = %(team)s)
           AND (%(from)s::date IS NULL OR game_date >= %(from)s)
           AND (%(to)s::date IS NULL OR game_date <= %(to)s)
         ORDER BY game_date, start_time_utc
         LIMIT %(limit)s
        """,
        {"team": team.upper() if team else None, "from": date_from, "to": date_to, "limit": limit},
    ).fetchall()


@router.get("/ingest/runs", response_model=list[schemas.IngestRun], tags=["ops"])
def ingest_runs(conn: Conn, limit: Annotated[int, Query(ge=1, le=100)] = 20):
    return conn.execute(
        """
        SELECT run_id, job, started_at, finished_at, status, stats, error
          FROM ops.ingest_run ORDER BY run_id DESC LIMIT %s
        """,
        (limit,),
    ).fetchall()


def _current_season(conn: psycopg.Connection) -> int:
    row = conn.execute("SELECT max(season_id) AS s FROM core.roster_entry").fetchone()
    if not row or row["s"] is None:
        raise HTTPException(404, "no roster data yet; run the ingest first")
    return row["s"]


def _player_exists(conn: psycopg.Connection, player_id: int) -> bool:
    return (
        conn.execute("SELECT 1 FROM core.player WHERE player_id = %s", (player_id,)).fetchone()
        is not None
    )
