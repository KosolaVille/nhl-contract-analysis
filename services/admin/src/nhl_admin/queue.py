"""Database reads and decisions for the admin page. Decisions go through nhl_contracts.review,
so every approval is re-validated and recorded with the reviewer's name."""

from __future__ import annotations

from dataclasses import dataclass

import psycopg
from nhl_contracts import review


@dataclass(frozen=True)
class PendingItem:
    review_item_id: int
    player_id: int
    player_name: str | None
    team: str | None
    start_season: int
    length_years: int
    cap_hit: float
    signing_status: str
    confidence: str | None
    confidence_reason: str | None
    errors: list[str]
    warnings: list[str]
    sources: list[dict]
    clause_notes: str | None

    @property
    def approvable(self) -> bool:
        return not self.errors


def pending_items(conn: psycopg.Connection, team: str | None = None) -> list[PendingItem]:
    rows = conn.execute(
        """
        SELECT r.review_item_id, r.proposed, r.validation_errors,
               p.first_name || ' ' || p.last_name AS registry_name,
               re.team_abbrev AS current_team
          FROM contracts.review_item r
          LEFT JOIN core.player p ON p.player_id = (r.proposed->>'player_id')::int
          LEFT JOIN LATERAL (
                SELECT team_abbrev FROM core.roster_entry e
                 WHERE e.player_id = p.player_id
                 ORDER BY e.season_id DESC, e.last_seen_at DESC LIMIT 1) re ON true
         WHERE r.status = 'pending'
         ORDER BY r.created_at, r.review_item_id
        """
    ).fetchall()
    items = []
    for r in rows:
        prop, meta = r["proposed"], r["proposed"].get("meta") or {}
        team_now = r["current_team"] or meta.get("file_team")
        if team and team_now != team:
            continue
        findings = r["validation_errors"] or []
        items.append(
            PendingItem(
                review_item_id=r["review_item_id"],
                player_id=int(prop["player_id"]),
                player_name=r["registry_name"] or meta.get("player_name"),
                team=team_now,
                start_season=int(prop["start_season"]),
                length_years=int(prop["length_years"]),
                cap_hit=float(prop["cap_hit"]),
                signing_status=prop["signing_status"],
                confidence=meta.get("confidence"),
                confidence_reason=meta.get("confidence_reason"),
                errors=[f["message"] for f in findings if f["severity"] == "error"],
                warnings=[f["message"] for f in findings if f["severity"] == "warning"],
                sources=meta.get("sources") or [],
                clause_notes=prop.get("clause_notes"),
            )
        )
    return items


def approve_many(
    conn: psycopg.Connection, ids: list[int], reviewer: str, note: str | None = None
) -> tuple[list[int], dict[int, str]]:
    """Approve each item on its own; one failure does not stop the rest."""
    approved, failed = [], {}
    for item_id in ids:
        try:
            approved.append(review.approve(conn, item_id, reviewer, note))
        except (review.ReviewError, psycopg.Error) as exc:
            # approve() rolls back on any error, so the next item starts clean.
            failed[item_id] = str(exc).splitlines()[0]
    return approved, failed
