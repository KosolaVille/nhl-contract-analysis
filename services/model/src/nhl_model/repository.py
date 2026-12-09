"""Database reads and writes for the model."""

from __future__ import annotations

from collections import defaultdict

import psycopg
from psycopg.types.json import Jsonb

from nhl_model.features import (
    RATE_FEATURES,
    FeatureRow,
    SeasonRow,
    build_features,
    previous_seasons,
)


def load_history(conn: psycopg.Connection, season_id: int) -> dict[int, list[SeasonRow]]:
    """Regular-season rows for the three seasons before season_id, per player."""
    cols = ", ".join(RATE_FEATURES)
    rows = conn.execute(
        f"""
        SELECT player_id, season_id, games_played, {cols}
          FROM core.v_skater_season_rates
         WHERE season_id = ANY(%s)
        """,
        (previous_seasons(season_id),),
    ).fetchall()
    out: dict[int, list[SeasonRow]] = defaultdict(list)
    for r in rows:
        out[r["player_id"]].append(
            SeasonRow(
                season_id=r["season_id"],
                games_played=r["games_played"] or 0,
                values={k: (float(r[k]) if r[k] is not None else None) for k in RATE_FEATURES},
            )
        )
    return out


def load_players(conn: psycopg.Connection, player_ids: list[int]) -> dict[int, dict]:
    """Birth date and position: registry first, else the latest NHL season report."""
    rows = conn.execute(
        """
        SELECT s.player_id,
               p.birth_date,
               COALESCE(p.position, latest.position) AS position
          FROM unnest(%s::int[]) AS s(player_id)
          LEFT JOIN core.player p USING (player_id)
          LEFT JOIN LATERAL (
                SELECT position FROM core.nhl_skater_season n
                 WHERE n.player_id = s.player_id ORDER BY season_id DESC LIMIT 1) latest ON true
        """,
        (player_ids,),
    ).fetchall()
    return {r["player_id"]: r for r in rows}


def build_season(conn: psycopg.Connection, season_id: int) -> list[FeatureRow]:
    history = load_history(conn, season_id)
    players = load_players(conn, list(history))
    return [
        build_features(
            pid,
            season_id,
            rows,
            players.get(pid, {}).get("birth_date"),
            players.get(pid, {}).get("position"),
        )
        for pid, rows in history.items()
    ]


def save_features(conn: psycopg.Connection, rows: list[FeatureRow]) -> int:
    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO model.skater_features
                (player_id, season_id, position_group, age, seasons_used, games_prior, features)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (player_id, season_id) DO UPDATE SET
                position_group = EXCLUDED.position_group, age = EXCLUDED.age,
                seasons_used = EXCLUDED.seasons_used, games_prior = EXCLUDED.games_prior,
                features = EXCLUDED.features, built_at = now()
            """,
            [
                (
                    r.player_id,
                    r.season_id,
                    r.position_group,
                    r.age,
                    r.seasons_used,
                    r.games_prior,
                    Jsonb(r.features),
                )
                for r in rows
            ],
        )
    conn.commit()
    return len(rows)
