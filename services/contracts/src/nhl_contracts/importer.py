"""Bulk import of agent-collected contract files into the approval queue.

A file (see data/contracts/) lists proposals with their sources and a confidence level.
Import only queues them: every record still needs an approver (docs/decisions/0003).
Re-importing a file refreshes proposals that are still pending (new sources, confidence)
and skips players whose contract is already approved.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, fields
from pathlib import Path

import psycopg

from nhl_contracts.review import (
    SourceInput,
    proposal_from_json,
    refresh_pending,
    submit_proposal,
)
from nhl_contracts.validation import ContractProposal

PROPOSAL_FIELDS = {f.name for f in fields(ContractProposal)}


@dataclass
class ImportSummary:
    queued: list[int] = field(default_factory=list)
    updated: list[int] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    with_errors: list[str] = field(default_factory=list)
    unresolved: list[str] = field(default_factory=list)


def _existing(conn: psycopg.Connection, p: ContractProposal) -> dict | None:
    return conn.execute(
        """
        SELECT review_item_id, status FROM contracts.review_item
         WHERE status IN ('pending', 'approved')
           AND (proposed->>'player_id')::int = %s
           AND (proposed->>'start_season')::int = %s
         ORDER BY status = 'approved' DESC, review_item_id DESC
         LIMIT 1
        """,
        (p.player_id, p.start_season),
    ).fetchone()


def import_contracts(conn: psycopg.Connection, doc: dict) -> ImportSummary:
    summary = ImportSummary()
    for entry in doc.get("contracts", []):
        name = entry.get("player_name") or str(entry["player_id"])
        proposal = proposal_from_json({k: v for k, v in entry.items() if k in PROPOSAL_FIELDS})
        existing = _existing(conn, proposal)
        if existing and existing["status"] == "approved":
            summary.skipped.append(name)
            continue
        sources = entry.get("sources") or []
        first = sources[0] if sources else {}
        source = SourceInput(
            kind=first.get("kind", "news_article"),
            url=first.get("url"),
            title=first.get("title"),
            publisher=first.get("publisher"),
            raw_text=None,
            license_note="Facts from a public news report; text not stored.",
        )
        meta = {
            "player_name": name,
            "confidence": entry.get("confidence"),
            "sources": sources,
            "file_team": doc.get("team"),
            "compiled_at": doc.get("compiled_at"),
            "confidence_reason": entry.get("confidence_reason"),
        }
        if existing:
            refresh_pending(conn, existing["review_item_id"], proposal, source, meta)
            summary.updated.append(existing["review_item_id"])
            continue
        review_id, findings = submit_proposal(conn, proposal, source=source, meta=meta)
        summary.queued.append(review_id)
        if any(f.severity == "error" for f in findings):
            summary.with_errors.append(f"{name}: " + "; ".join(f.message for f in findings))
    for item in doc.get("unresolved", []):
        summary.unresolved.append(f"{item.get('player_name')}: {item.get('reason')}")
    return summary


def import_file(conn: psycopg.Connection, path: Path) -> ImportSummary:
    return import_contracts(conn, json.loads(Path(path).read_text("utf-8")))
