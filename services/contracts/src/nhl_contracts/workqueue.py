"""Turn detected changes into contract work items.

Three kinds of work:
- player_without_contract: on a current roster, no valid contract covering the season
- player_traded: a 'player_team_changed' change event from the ingest
- contract_expiring: a valid contract whose last season is the current one

Idempotent: the partial unique index on (kind, player_id) allows one open item per
player and kind, so re-running adds nothing new.
"""

from __future__ import annotations

import psycopg

ON_CONFLICT = "ON CONFLICT (kind, player_id) WHERE status IN ('open', 'in_progress') DO NOTHING"


def current_season(conn: psycopg.Connection) -> int | None:
    row = conn.execute("SELECT max(season_id) AS s FROM core.roster_entry").fetchone()
    return row["s"] if row else None


def sync_work_items(conn: psycopg.Connection) -> dict[str, int]:
    season = current_season(conn)
    if season is None:
        return {"player_without_contract": 0, "player_traded": 0, "contract_expiring": 0}
    start_year = season // 10000
    created: dict[str, int] = {}

    # Players seen on the latest roster pull of their team, without a covering contract.
    created["player_without_contract"] = conn.execute(
        f"""
        WITH latest AS (
            SELECT team_abbrev, max(last_seen_at) AS seen
              FROM core.roster_entry WHERE season_id = %(season)s GROUP BY team_abbrev
        )
        INSERT INTO contracts.work_item (kind, player_id, team_abbrev, details)
        SELECT 'player_without_contract', r.player_id, r.team_abbrev,
               jsonb_build_object('season_id', r.season_id)
          FROM core.roster_entry r
          JOIN latest l ON l.team_abbrev = r.team_abbrev
                       AND r.last_seen_at >= l.seen - interval '1 day'
         WHERE r.season_id = %(season)s
           AND NOT EXISTS (
                SELECT 1 FROM contracts.contract c
                 WHERE c.player_id = r.player_id AND c.status <> 'voided'
                   AND c.years @> %(year)s::int)
        {ON_CONFLICT}
        """,
        {"season": season, "year": start_year},
    ).rowcount

    # Trades / team changes not yet turned into a work item.
    created["player_traded"] = conn.execute(
        f"""
        INSERT INTO contracts.work_item (kind, player_id, team_abbrev, details, change_event_id)
        SELECT DISTINCT ON (e.entity_id)
               'player_traded', e.entity_id::int, e.new_value->>'team',
               jsonb_build_object('from', e.old_value->>'team', 'to', e.new_value->>'team',
                                  'detected_at', e.detected_at),
               e.event_id
          FROM ops.change_event e
         WHERE e.change_type = 'player_team_changed'
           AND NOT EXISTS (SELECT 1 FROM contracts.work_item w WHERE w.change_event_id = e.event_id)
         ORDER BY e.entity_id, e.detected_at DESC
        {ON_CONFLICT}
        """
    ).rowcount

    # Contracts ending after the current season.
    created["contract_expiring"] = conn.execute(
        f"""
        INSERT INTO contracts.work_item (kind, player_id, team_abbrev, details)
        SELECT 'contract_expiring', c.player_id, p.current_team_abbrev,
               jsonb_build_object('contract_id', c.contract_id,
                                  'expiry_status', c.expiry_status,
                                  'last_season_start_year', upper(c.years) - 1)
          FROM contracts.contract c
          JOIN core.player p USING (player_id)
         WHERE c.status = 'active' AND upper(c.years) - 1 = %(year)s::int
        {ON_CONFLICT}
        """,
        {"year": start_year},
    ).rowcount

    conn.commit()
    return created
