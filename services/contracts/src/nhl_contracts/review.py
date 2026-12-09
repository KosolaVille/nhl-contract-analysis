"""Approval queue: proposal -> validation -> human decision -> contract.

Nothing reaches contracts.contract except through approve(), which re-validates
against the current database state and records who approved it.
"""

from __future__ import annotations

import dataclasses
import hashlib
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import psycopg
from psycopg.types.json import Jsonb

from nhl_contracts.validation import (
    ContractProposal,
    ExistingContract,
    Finding,
    SeasonCap,
    ValidationContext,
    is_approvable,
    validate,
)


class ReviewError(Exception):
    pass


@dataclass(frozen=True)
class SourceInput:
    kind: str  # manual | news_article | press_release | dataset | api
    url: str | None = None
    title: str | None = None
    publisher: str | None = None
    raw_text: str | None = None
    license_note: str | None = None


# ----------------------------------------------------------------- (de)serialization
def proposal_to_json(p: ContractProposal) -> dict:
    out = {}
    for k, v in dataclasses.asdict(p).items():
        if isinstance(v, Decimal):
            v = str(v)
        elif isinstance(v, date):
            v = v.isoformat()
        out[k] = v
    return out


def proposal_from_json(d: dict) -> ContractProposal:
    d = dict(d)
    for k in ("cap_hit", "total_value"):
        if d.get(k) is not None:
            d[k] = Decimal(str(d[k]))
    if d.get("signing_date"):
        d["signing_date"] = date.fromisoformat(d["signing_date"])
    return ContractProposal(**d)


def findings_to_json(findings: list[Finding]) -> list[dict]:
    return [dataclasses.asdict(f) for f in findings]


# ----------------------------------------------------------------- validation context
def load_context(
    conn: psycopg.Connection, p: ContractProposal, exclude_contract: int | None = None
) -> ValidationContext:
    exists = (
        conn.execute("SELECT 1 FROM core.player WHERE player_id = %s", (p.player_id,)).fetchone()
        is not None
    )
    cap_row = conn.execute(
        """
        SELECT season_id, salary_cap_upper, league_min_salary FROM core.season
         WHERE season_id = %s AND salary_cap_upper IS NOT NULL AND league_min_salary IS NOT NULL
        """,
        (p.start_season,),
    ).fetchone()
    cap = (
        SeasonCap(cap_row["season_id"], cap_row["salary_cap_upper"], cap_row["league_min_salary"])
        if cap_row
        else None
    )
    existing = [
        ExistingContract(r["contract_id"], r["start_season"], r["length_years"])
        for r in conn.execute(
            """
            SELECT contract_id, start_season, length_years FROM contracts.contract
             WHERE player_id = %s AND status <> 'voided' AND contract_id IS DISTINCT FROM %s
            """,
            (p.player_id, exclude_contract),
        )
    ]
    return ValidationContext(player_exists=exists, season_cap=cap, existing_contracts=existing)


# ----------------------------------------------------------------- queue operations
def add_source(conn: psycopg.Connection, s: SourceInput) -> int:
    sha = hashlib.sha256(s.raw_text.encode("utf-8")).hexdigest() if s.raw_text else None
    return conn.execute(
        """
        INSERT INTO contracts.source (kind, url, title, publisher, raw_text, content_sha256, license_note)
        VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING source_id
        """,
        (s.kind, s.url, s.title, s.publisher, s.raw_text, sha, s.license_note),
    ).fetchone()["source_id"]


def submit_proposal(
    conn: psycopg.Connection,
    proposal: ContractProposal,
    source: SourceInput | None = None,
    work_item_id: int | None = None,
    extraction_id: int | None = None,
    meta: dict | None = None,
) -> tuple[int, list[Finding]]:
    """Validate and queue a proposal. Invalid proposals are queued too, with their findings,
    so a reviewer can see and fix them; they just cannot be approved as they are."""
    findings = validate(proposal, load_context(conn, proposal))
    proposed = proposal_to_json(proposal)
    if source is not None:
        proposed["source_id"] = add_source(conn, source)
    if meta:
        proposed["meta"] = meta
    row = conn.execute(
        """
        INSERT INTO contracts.review_item (work_item_id, extraction_id, proposed, validation_errors)
        VALUES (%s, %s, %s, %s) RETURNING review_item_id
        """,
        (work_item_id, extraction_id, Jsonb(proposed), Jsonb(findings_to_json(findings))),
    ).fetchone()
    if work_item_id is not None:
        conn.execute(
            "UPDATE contracts.work_item SET status = 'in_progress' WHERE work_item_id = %s AND status = 'open'",
            (work_item_id,),
        )
    conn.commit()
    return row["review_item_id"], findings


def refresh_pending(
    conn: psycopg.Connection,
    review_item_id: int,
    proposal: ContractProposal,
    source: SourceInput | None = None,
    meta: dict | None = None,
) -> list[Finding]:
    """Replace a pending proposal with a newer version of it (e.g. more sources)."""
    try:
        _pending(conn, review_item_id)
        findings = validate(proposal, load_context(conn, proposal))
        proposed = proposal_to_json(proposal)
        if source is not None:
            proposed["source_id"] = add_source(conn, source)
        if meta:
            proposed["meta"] = meta
        conn.execute(
            """
            UPDATE contracts.review_item SET proposed = %s, validation_errors = %s
             WHERE review_item_id = %s
            """,
            (Jsonb(proposed), Jsonb(findings_to_json(findings)), review_item_id),
        )
        conn.commit()
        return findings
    except Exception:
        conn.rollback()
        raise


def _pending(conn: psycopg.Connection, review_item_id: int) -> dict:
    row = conn.execute(
        "SELECT * FROM contracts.review_item WHERE review_item_id = %s FOR UPDATE",
        (review_item_id,),
    ).fetchone()
    if row is None:
        raise ReviewError(f"review item {review_item_id} not found")
    if row["status"] != "pending":
        raise ReviewError(f"review item {review_item_id} is already {row['status']}")
    return row


def approve(
    conn: psycopg.Connection, review_item_id: int, reviewer: str, note: str | None = None
) -> int:
    """Approve a pending proposal and create the contract. Returns the contract id."""
    if not reviewer or not reviewer.strip():
        raise ReviewError("a reviewer name is required")
    try:
        item = _pending(conn, review_item_id)
        proposed = dict(item["proposed"])
        source_id = proposed.pop("source_id", None)
        proposed.pop("meta", None)
        proposal = proposal_from_json(proposed)

        findings = validate(proposal, load_context(conn, proposal))
        if not is_approvable(findings):
            conn.execute(
                "UPDATE contracts.review_item SET validation_errors = %s WHERE review_item_id = %s",
                (Jsonb(findings_to_json(findings)), review_item_id),
            )
            conn.commit()
            raise ReviewError(
                "proposal does not pass validation: " + "; ".join(f.message for f in findings)
            )

        # Recorded by the audit trigger as changed_by.
        conn.execute("SELECT set_config('app.user', %s, true)", (reviewer,))
        contract_id = conn.execute(
            """
            INSERT INTO contracts.contract
                (player_id, signing_team_abbrev, signing_date, start_season, length_years,
                 cap_hit, total_value, signing_status, expiry_status, has_nmc, has_ntc,
                 clause_notes, source_id, approved_by)
            VALUES (%(player_id)s, %(signing_team_abbrev)s, %(signing_date)s, %(start_season)s,
                    %(length_years)s, %(cap_hit)s, %(total_value)s, %(signing_status)s,
                    %(expiry_status)s, %(has_nmc)s, %(has_ntc)s, %(clause_notes)s,
                    %(source_id)s, %(approved_by)s)
            RETURNING contract_id
            """,
            {**dataclasses.asdict(proposal), "source_id": source_id, "approved_by": reviewer},
        ).fetchone()["contract_id"]

        conn.execute(
            """
            UPDATE contracts.review_item
               SET status = 'approved', reviewer = %s, reviewed_at = now(),
                   decision_note = %s, contract_id = %s, validation_errors = %s
             WHERE review_item_id = %s
            """,
            (reviewer, note, contract_id, Jsonb(findings_to_json(findings)), review_item_id),
        )
        # A covering contract now exists: close the player's open contract work.
        conn.execute(
            """
            UPDATE contracts.work_item SET status = 'resolved', resolved_at = now()
             WHERE player_id = %s AND status IN ('open', 'in_progress')
               AND (work_item_id = %s OR kind = 'player_without_contract')
            """,
            (proposal.player_id, item["work_item_id"]),
        )
        conn.commit()
        return contract_id
    except Exception:
        conn.rollback()
        raise


def reject(
    conn: psycopg.Connection, review_item_id: int, reviewer: str, note: str | None = None
) -> None:
    if not reviewer or not reviewer.strip():
        raise ReviewError("a reviewer name is required")
    try:
        item = _pending(conn, review_item_id)
        conn.execute(
            """
            UPDATE contracts.review_item
               SET status = 'rejected', reviewer = %s, reviewed_at = now(), decision_note = %s
             WHERE review_item_id = %s
            """,
            (reviewer, note, review_item_id),
        )
        if item["work_item_id"] is not None:
            conn.execute(
                "UPDATE contracts.work_item SET status = 'open' WHERE work_item_id = %s AND status = 'in_progress'",
                (item["work_item_id"],),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
