from __future__ import annotations

import argparse
import logging
import sys

from nhl_core.config import get_settings
from nhl_core.db import connect

from nhl_ingest import reports
from nhl_ingest.backfill import MoneyPuckClient, run_moneypuck_import, run_stats_backfill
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

    backfill = sub.add_parser(
        "backfill", help="Load NHL stats REST season reports (skaters and goalies)."
    )
    backfill.add_argument("--from-season", type=int, default=20152016)
    backfill.add_argument("--to-season", type=int, required=True, help="e.g. 20262027")
    backfill.add_argument("--playoffs", action="store_true")

    mp = sub.add_parser("moneypuck", help="Import MoneyPuck season summaries (credit MoneyPuck).")
    mp.add_argument("--from-season", type=int, default=20152016)
    mp.add_argument("--to-season", type=int, required=True)
    mp.add_argument("--playoffs", action="store_true")

    args = parser.parse_args(argv)
    settings = get_settings()

    if args.command == "backfill":
        seasons = reports.season_ids(args.from_season, args.to_season)
        with (
            NhlApiClient(
                base_url=settings.nhl_stats_base_url,
                timeout=settings.nhl_api_timeout_seconds,
                min_interval=settings.nhl_api_min_interval_seconds,
                max_retries=settings.nhl_api_max_retries,
            ) as client,
            connect(settings.database_url) as conn,
        ):
            result = run_stats_backfill(conn, client, seasons, 3 if args.playoffs else 2)
        return 0 if result.status in ("success", "partial") else 1

    if args.command == "moneypuck":
        years = [s // 10000 for s in reports.season_ids(args.from_season, args.to_season)]
        with (
            MoneyPuckClient(
                base_url=settings.moneypuck_base_url,
                min_interval=settings.moneypuck_min_interval_seconds,
            ) as client,
            connect(settings.database_url) as conn,
        ):
            result = run_moneypuck_import(conn, client, years, playoffs=args.playoffs)
        return 0 if result.status in ("success", "partial") else 1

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
