"""Command line for the contract data service (until the review UI exists).

nhl-contracts sync                 create work items from detected changes
nhl-contracts queue                list pending review items
nhl-contracts import FILE          queue an agent-collected contract file for approval
nhl-contracts approve ID --reviewer NAME [--note TEXT]
nhl-contracts reject  ID --reviewer NAME [--note TEXT]
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict

from nhl_core.config import get_settings
from nhl_core.db import connect

from nhl_contracts import importer, review, workqueue


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nhl-contracts")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("sync", help="Create work items from detected changes")
    sub.add_parser("queue", help="List pending review items")
    imp = sub.add_parser("import", help="Queue a contract file (data/contracts/*.json)")
    imp.add_argument("file")
    for name in ("approve", "reject"):
        p = sub.add_parser(name)
        p.add_argument("review_item_id", type=int)
        p.add_argument("--reviewer", required=True)
        p.add_argument("--note")
    args = parser.parse_args(argv)

    with connect(get_settings().database_url) as conn:
        if args.cmd == "sync":
            print(json.dumps(workqueue.sync_work_items(conn)))
        elif args.cmd == "queue":
            rows = conn.execute(
                """
                SELECT review_item_id, proposed, validation_errors, created_at
                  FROM contracts.review_item WHERE status = 'pending' ORDER BY created_at
                """
            ).fetchall()
            print(json.dumps(rows, default=str, indent=2))
        elif args.cmd == "import":
            print(json.dumps(asdict(importer.import_file(conn, args.file)), indent=2))
        elif args.cmd == "approve":
            try:
                cid = review.approve(conn, args.review_item_id, args.reviewer, args.note)
            except review.ReviewError as exc:
                print(f"not approved: {exc}", file=sys.stderr)
                return 1
            print(f"approved, contract {cid}")
        elif args.cmd == "reject":
            try:
                review.reject(conn, args.review_item_id, args.reviewer, args.note)
            except review.ReviewError as exc:
                print(f"not rejected: {exc}", file=sys.stderr)
                return 1
            print("rejected")
    return 0


if __name__ == "__main__":
    sys.exit(main())
