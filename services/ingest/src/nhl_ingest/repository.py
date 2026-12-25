"""Database writes for the ingest. All writes are idempotent upserts."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from nhl_ingest.client import ApiResponse
from nhl_ingest.parsers import (
    Game,
    GoalieSeason,
    Player,
    RosterEntry,
    SkaterSeason,
    Standing,
    Team,
)


def payload_sha256(data: Any) -> str:
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# ----------------------------------------------------------------- runs
def start_run(conn: psycopg.Connection, job: str, params: dict) -> int:
    row = conn.execute(
        "INSERT INTO ops.ingest_run (job, params) VALUES (%s, %s) RETURNING run_id",
        (job, Jsonb(params)),
    ).fetchone()
    conn.commit()
    return row["run_id"]


def finish_run(
    conn: psycopg.Connection, run_id: int, status: str, stats: dict, error: str | None = None
) -> None:
    conn.execute(
        """
        UPDATE ops.ingest_run
           SET finished_at = now(), status = %s, stats = %s, error = %s
         WHERE run_id = %s
        """,
        (status, Jsonb(stats), error, run_id),
    )
    conn.commit()


def archive_response(conn: psycopg.Connection, run_id: int, resp: ApiResponse) -> bool:
    """Store the raw payload if it differs from the latest one. Returns True if it changed."""
    sha = payload_sha256(resp.data)
    latest = conn.execute(
        """
        SELECT payload_sha256 FROM raw.api_response
         WHERE endpoint = %s ORDER BY fetched_at DESC, response_id DESC LIMIT 1
        """,
        (resp.endpoint,),
    ).fetchone()
    if latest and latest["payload_sha256"] == sha:
        return False
    conn.execute(
        """
        INSERT INTO raw.api_response (run_id, endpoint, http_status, payload_sha256, payload)
        VALUES (%s, %s, %s, %s, %s)
        """,
        (run_id, resp.endpoint, resp.status, sha, Jsonb(resp.data)),
    )
    return True


def record_change(
    conn: psycopg.Connection,
    run_id: int,
    entity: str,
    entity_id: str,
    change_type: str,
    old: Any,
    new: Any,
) -> None:
    conn.execute(
        """
        INSERT INTO ops.change_event (run_id, entity, entity_id, change_type, old_value, new_value)
        VALUES (%s, %s, %s, %s, %s, %s)
        """,
        (run_id, entity, entity_id, change_type, Jsonb(old), Jsonb(new)),
    )


# ----------------------------------------------------------------- seasons & teams
def ensure_season(conn: psycopg.Connection, season_id: int) -> None:
    conn.execute(
        "INSERT INTO core.season (season_id) VALUES (%s) ON CONFLICT DO NOTHING", (season_id,)
    )


def upsert_teams(conn: psycopg.Connection, teams: list[Team]) -> int:
    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO core.team AS t
                (team_abbrev, nhl_team_id, name, common_name, conference, division, logo_url)
            VALUES (%(team_abbrev)s, %(nhl_team_id)s, %(name)s, %(common_name)s,
                    %(conference)s, %(division)s, %(logo_url)s)
            ON CONFLICT (team_abbrev) DO UPDATE SET
                nhl_team_id = COALESCE(EXCLUDED.nhl_team_id, t.nhl_team_id),
                name        = COALESCE(EXCLUDED.name, t.name),
                common_name = COALESCE(EXCLUDED.common_name, t.common_name),
                conference  = COALESCE(EXCLUDED.conference, t.conference),
                division    = COALESCE(EXCLUDED.division, t.division),
                logo_url    = COALESCE(EXCLUDED.logo_url, t.logo_url),
                updated_at  = now()
            """,
            [asdict(t) for t in teams],
        )
    return len(teams)


def upsert_standings(conn: psycopg.Connection, standings: list[Standing]) -> int:
    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO core.team_standing
                (snapshot_date, team_abbrev, season_id, games_played, wins, losses, ot_losses,
                 points, goals_for, goals_against)
            VALUES (%(snapshot_date)s, %(team_abbrev)s, %(season_id)s, %(games_played)s,
                    %(wins)s, %(losses)s, %(ot_losses)s, %(points)s, %(goals_for)s,
                    %(goals_against)s)
            ON CONFLICT (snapshot_date, team_abbrev) DO UPDATE SET
                games_played = EXCLUDED.games_played, wins = EXCLUDED.wins,
                losses = EXCLUDED.losses, ot_losses = EXCLUDED.ot_losses,
                points = EXCLUDED.points, goals_for = EXCLUDED.goals_for,
                goals_against = EXCLUDED.goals_against
            """,
            [asdict(s) for s in standings],
        )
    return len(standings)


# ----------------------------------------------------------------- players
def upsert_players(conn: psycopg.Connection, run_id: int, players: list[Player]) -> int:
    """Upsert players and record new players and team changes as change events."""
    if not players:
        return 0
    known_teams = {r["team_abbrev"] for r in conn.execute("SELECT team_abbrev FROM core.team")}
    existing = {
        r["player_id"]: r["current_team_abbrev"]
        for r in conn.execute(
            "SELECT player_id, current_team_abbrev FROM core.player WHERE player_id = ANY(%s)",
            ([p.player_id for p in players],),
        )
    }
    rows = []
    for p in players:
        row = asdict(p)
        if row["current_team_abbrev"] not in known_teams:
            row["current_team_abbrev"] = None
        rows.append(row)

        new_team = row["current_team_abbrev"]
        if p.player_id not in existing:
            record_change(
                conn, run_id, "player", str(p.player_id), "player_added", None, {"team": new_team}
            )
        elif new_team and existing[p.player_id] and existing[p.player_id].strip() != new_team:
            record_change(
                conn,
                run_id,
                "player",
                str(p.player_id),
                "player_team_changed",
                {"team": existing[p.player_id].strip()},
                {"team": new_team},
            )

    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO core.player AS p
                (player_id, first_name, last_name, birth_date, birth_city, birth_country,
                 position, shoots_catches, height_cm, weight_kg, headshot_url,
                 current_team_abbrev, is_active)
            VALUES (%(player_id)s, %(first_name)s, %(last_name)s, %(birth_date)s,
                    %(birth_city)s, %(birth_country)s, %(position)s, %(shoots_catches)s,
                    %(height_cm)s, %(weight_kg)s, %(headshot_url)s,
                    %(current_team_abbrev)s, %(is_active)s)
            ON CONFLICT (player_id) DO UPDATE SET
                first_name     = EXCLUDED.first_name,
                last_name      = EXCLUDED.last_name,
                birth_date     = COALESCE(EXCLUDED.birth_date, p.birth_date),
                birth_city     = COALESCE(EXCLUDED.birth_city, p.birth_city),
                birth_country  = COALESCE(EXCLUDED.birth_country, p.birth_country),
                position       = COALESCE(EXCLUDED.position, p.position),
                shoots_catches = COALESCE(EXCLUDED.shoots_catches, p.shoots_catches),
                height_cm      = COALESCE(EXCLUDED.height_cm, p.height_cm),
                weight_kg      = COALESCE(EXCLUDED.weight_kg, p.weight_kg),
                headshot_url   = COALESCE(EXCLUDED.headshot_url, p.headshot_url),
                current_team_abbrev = COALESCE(EXCLUDED.current_team_abbrev, p.current_team_abbrev),
                is_active      = COALESCE(EXCLUDED.is_active, p.is_active),
                updated_at     = now()
            """,
            rows,
        )
    return len(rows)


def upsert_roster_entries(conn: psycopg.Connection, entries: list[RosterEntry]) -> int:
    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO core.roster_entry
                (season_id, team_abbrev, player_id, sweater_number, position)
            VALUES (%(season_id)s, %(team_abbrev)s, %(player_id)s, %(sweater_number)s,
                    %(position)s)
            ON CONFLICT (season_id, team_abbrev, player_id) DO UPDATE SET
                sweater_number = EXCLUDED.sweater_number,
                position       = EXCLUDED.position,
                last_seen_at   = now()
            """,
            [asdict(e) for e in entries],
        )
    return len(entries)


def upsert_skater_stats(conn: psycopg.Connection, rows: list[SkaterSeason]) -> int:
    if not rows:
        return 0
    cols = list(asdict(rows[0]).keys())
    keys = {"player_id", "season_id", "game_type", "league", "sequence"}
    _upsert(conn, "core.skater_season_stats", cols, keys, [asdict(r) for r in rows])
    return len(rows)


def upsert_goalie_stats(conn: psycopg.Connection, rows: list[GoalieSeason]) -> int:
    if not rows:
        return 0
    cols = list(asdict(rows[0]).keys())
    keys = {"player_id", "season_id", "game_type", "league", "sequence"}
    _upsert(conn, "core.goalie_season_stats", cols, keys, [asdict(r) for r in rows])
    return len(rows)


def upsert_games(conn: psycopg.Connection, games: list[Game]) -> int:
    if not games:
        return 0
    cols = list(asdict(games[0]).keys())
    _upsert(conn, "core.game", cols, {"game_id"}, [asdict(g) for g in games])
    return len(games)


def _upsert(
    conn: psycopg.Connection, table: str, cols: list[str], keys: set[str], rows: list[dict]
) -> None:
    # Column and table names come from our own dataclasses, never from user input.
    col_list = ", ".join(cols)
    values = ", ".join(f"%({c})s" for c in cols)
    updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c not in keys)
    conflict = ", ".join(c for c in cols if c in keys)
    query = (
        f"INSERT INTO {table} ({col_list}) VALUES ({values}) "
        f"ON CONFLICT ({conflict}) DO UPDATE SET {updates}, updated_at = now()"
    )
    with conn.cursor() as cur:
        cur.executemany(query, rows)


# ------------------------------------------------------- season reports
SEASON_REPORT_TABLES = {
    "SkaterSummary": ("core.nhl_skater_season", {"player_id", "season_id", "game_type"}),
    "SkaterTimeOnIce": ("core.nhl_skater_season", {"player_id", "season_id", "game_type"}),
    "SkaterShooting": ("core.nhl_skater_season", {"player_id", "season_id", "game_type"}),
    "GoalieSummary": ("core.nhl_goalie_season", {"player_id", "season_id", "game_type"}),
    "MoneyPuckSkater": (
        "core.moneypuck_skater_season",
        {"player_id", "season_id", "game_type", "situation"},
    ),
    "MoneyPuckGoalie": (
        "core.moneypuck_goalie_season",
        {"player_id", "season_id", "game_type", "situation"},
    ),
    "MoneyPuckLine": (
        "core.moneypuck_line",
        {"season_id", "game_type", "team", "line_id", "situation"},
    ),
}


def upsert_report_rows(conn: psycopg.Connection, rows: list) -> int:
    """Upsert parsed report rows. Each report fills only its own columns of the shared row."""
    if not rows:
        return 0
    table, keys = SEASON_REPORT_TABLES[type(rows[0]).__name__]
    dicts = []
    for r in rows:
        d = asdict(r)
        if "data" in d:
            d["data"] = Jsonb(d["data"])
        dicts.append(d)
    _upsert(conn, table, list(dicts[0].keys()), keys, dicts)
    return len(rows)


# ---------------------------------------------------------- game feeds (RAPM)
def loaded_game_ids(
    conn: psycopg.Connection, season_id: int, game_type: int, include_missing: bool = True
) -> set[int]:
    """Games not to fetch again: 'ok', and with include_missing also games whose feed was
    missing or incomplete (they are fetched again only on request)."""
    statuses = ["ok", "no_shifts", "no_plays"] if include_missing else ["ok"]
    rows = conn.execute(
        "SELECT game_id FROM core.nhl_game_feed"
        " WHERE season_id = %s AND game_type = %s AND status = ANY(%s)",
        (season_id, game_type, statuses),
    ).fetchall()
    return {r["game_id"] for r in rows}


def replace_game_feed(
    conn: psycopg.Connection,
    game_id: int,
    season_id: int,
    game_type: int,
    home_team_id: int | None,
    away_team_id: int | None,
    shifts: list,
    events: list,
    status: str,
    note: str | None = None,
) -> None:
    """Replace one game's shifts and events and record the load. Caller commits."""
    conn.execute("DELETE FROM core.nhl_shift WHERE game_id = %s", (game_id,))
    conn.execute("DELETE FROM core.nhl_pbp_event WHERE game_id = %s", (game_id,))
    with conn.cursor() as cur:
        with cur.copy(
            "COPY core.nhl_shift (game_id, player_id, team_id, period, start_sec, end_sec)"
            " FROM STDIN"
        ) as cp:
            for s in shifts:
                cp.write_row((s.game_id, s.player_id, s.team_id, s.period, s.start_sec, s.end_sec))
        with cur.copy(
            "COPY core.nhl_pbp_event (game_id, event_id, sort_order, period, game_sec, type_key,"
            " owner_team_id, zone_code, situation_code, home_score, away_score) FROM STDIN"
        ) as cp:
            for e in events:
                cp.write_row(
                    (e.game_id, e.event_id, e.sort_order, e.period, e.game_sec, e.type_key,
                     e.owner_team_id, e.zone_code, e.situation_code, e.home_score, e.away_score)
                )  # fmt: skip
    mark_game_feed(
        conn, game_id, season_id, game_type, home_team_id, away_team_id, status,
        len(shifts), len(events), note,
    )  # fmt: skip


def mark_game_feed(
    conn: psycopg.Connection,
    game_id: int,
    season_id: int,
    game_type: int,
    home_team_id: int | None,
    away_team_id: int | None,
    status: str,
    shift_rows: int = 0,
    event_rows: int = 0,
    note: str | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO core.nhl_game_feed (game_id, season_id, game_type, home_team_id,
                                        away_team_id, status, shift_rows, event_rows, note)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (game_id) DO UPDATE SET
            season_id = EXCLUDED.season_id, game_type = EXCLUDED.game_type,
            home_team_id = EXCLUDED.home_team_id, away_team_id = EXCLUDED.away_team_id,
            status = EXCLUDED.status, shift_rows = EXCLUDED.shift_rows,
            event_rows = EXCLUDED.event_rows, note = EXCLUDED.note, updated_at = now()
        """,
        (game_id, season_id, game_type, home_team_id, away_team_id, status,
         shift_rows, event_rows, note),
    )  # fmt: skip


def replace_moneypuck_shots(
    conn: psycopg.Connection, season_id: int, game_types: set[int], shots: list
) -> int:
    """Replace a season's MoneyPuck shots of the given game types. Caller commits."""
    conn.execute(
        "DELETE FROM core.moneypuck_shot WHERE season_id = %s AND game_type = ANY(%s)",
        (season_id, sorted(game_types)),
    )
    return _copy_shots(conn, shots)


def _copy_shots(conn: psycopg.Connection, shots: list) -> int:
    cols = (
        "season_id, game_id, shot_id, game_type, period, game_sec, event, team_code, is_home,"
        " home_skaters, away_skaters, x_goal, shooter_id, empty_net, home_goals, away_goals"
    )
    with conn.cursor() as cur, cur.copy(f"COPY core.moneypuck_shot ({cols}) FROM STDIN") as cp:
        for s in shots:
            cp.write_row(
                (s.season_id, s.game_id, s.shot_id, s.game_type, s.period, s.game_sec, s.event,
                 s.team_code, s.is_home, s.home_skaters, s.away_skaters, s.x_goal, s.shooter_id,
                 s.empty_net, s.home_goals, s.away_goals)
            )  # fmt: skip
    return len(shots)


# ------------------------------------------------------------- lineups (2026-12-25)
def latest_game_season(conn: psycopg.Connection) -> int:
    row = conn.execute("SELECT max(season_id) AS s FROM core.game").fetchone()
    if row is None or row["s"] is None:
        raise RuntimeError("no games yet; run `nhl-ingest run` first")
    return row["s"]


def games_without_players(
    conn: psycopg.Connection, season_id: int, finished: tuple[str, ...]
) -> list[int]:
    """Finished regular-season and playoff games whose players are not loaded, oldest first."""
    rows = conn.execute(
        """SELECT g.game_id FROM core.game g
            WHERE g.season_id = %s AND g.game_type IN (2, 3) AND g.game_state = ANY(%s)
              AND NOT EXISTS (SELECT 1 FROM core.game_player p WHERE p.game_id = g.game_id)
            ORDER BY g.game_date, g.game_id""",
        (season_id, list(finished)),
    ).fetchall()
    return [r["game_id"] for r in rows]


def replace_game_players(conn: psycopg.Connection, game_id: int, rows: list) -> None:
    """Replace one game's players. Caller commits."""
    conn.execute("DELETE FROM core.game_player WHERE game_id = %s", (game_id,))
    cols = list(asdict(rows[0]))
    with conn.cursor() as cur:
        cur.executemany(
            f"INSERT INTO core.game_player ({', '.join(cols)})"
            f" VALUES ({', '.join(f'%({c})s' for c in cols)})",
            [asdict(r) for r in rows],
        )


def games_for_lines(
    conn: psycopg.Connection, season_id: int, per_team: int, retry: int
) -> list[dict]:
    """Each team's latest games with players loaded whose shift chart was never asked for or
    failed, plus the newest `retry` games whose chart was missing or incomplete."""
    return conn.execute(
        """
        WITH recent AS (
            SELECT p.game_id, min(p.n) AS n
              FROM (SELECT t.game_id, row_number() OVER (
                               PARTITION BY t.team_abbrev ORDER BY g.game_date DESC, g.game_id DESC
                           ) AS n
                      FROM (SELECT DISTINCT game_id, team_abbrev FROM core.game_player) t
                      JOIN core.game g USING (game_id)
                     WHERE g.season_id = %(season)s) p
             WHERE p.n <= %(per_team)s
             GROUP BY p.game_id
        )
        SELECT g.game_id, g.game_type, h.nhl_team_id AS home_team_id,
               a.nhl_team_id AS away_team_id
          FROM recent r
          JOIN core.game g USING (game_id)
          JOIN core.team h ON h.team_abbrev = g.home_team
          JOIN core.team a ON a.team_abbrev = g.away_team
          LEFT JOIN core.nhl_game_feed f ON f.game_id = g.game_id
         WHERE f.game_id IS NULL OR f.status = 'failed'
            OR (f.status = 'no_shifts' AND r.n <= %(retry)s)
         ORDER BY g.game_date, g.game_id
        """,
        {"season": season_id, "per_team": per_team, "retry": retry},
    ).fetchall()
