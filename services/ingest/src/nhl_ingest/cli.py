from __future__ import annotations

import argparse
import logging
import sys

from nhl_core.config import get_settings
from nhl_core.db import connect

from nhl_ingest.client import NhlApiClient
from nhl_ingest.pipeline import run_ingest


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    parser = argparse.ArgumentParser(
        prog="nhl-ingest", description="Load NHL data into PostgreSQL."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="Run one ingest pass.")
    run.add_argument("--teams", help="Comma-separated team abbreviations, e.g. TOR,BOS")
    run.add_argument("--season", type=int, help="Season id, e.g. 20262027 (default: current)")
    run.add_argument("--skip-player-stats", action="store_true")
    run.add_argument("--skip-schedule", action="store_true")
    args = parser.parse_args(argv)

    settings = get_settings()
    teams = (
        [t.strip().upper() for t in args.teams.split(",") if t.strip()]
        if args.teams
        else settings.ingest_team_list
    )
    with (
        NhlApiClient(
            base_url=settings.nhl_api_base_url,
            timeout=settings.nhl_api_timeout_seconds,
            min_interval=settings.nhl_api_min_interval_seconds,
            max_retries=settings.nhl_api_max_retries,
        ) as client,
        connect(settings.database_url) as conn,
    ):
        result = run_ingest(
            conn,
            client,
            teams=teams or None,
            season_id=args.season,
            player_stats=not args.skip_player_stats,
            schedule=not args.skip_schedule,
        )
    return 0 if result.status in ("success", "partial") else 1


if __name__ == "__main__":
    sys.exit(main())
