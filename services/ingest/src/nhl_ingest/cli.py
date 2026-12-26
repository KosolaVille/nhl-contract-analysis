from __future__ import annotations

import argparse
import logging
import sys
from datetime import timedelta

from nhl_core.config import Settings, get_settings
from nhl_core.db import connect

from nhl_ingest import boxscores, games, images, odds, reports, repository
from nhl_ingest.backfill import MoneyPuckClient, run_moneypuck_import, run_stats_backfill
from nhl_ingest.client import NhlApiClient
from nhl_ingest.pipeline import run_ingest

log = logging.getLogger("nhl.ingest.cli")

ODDS_NOT_NOW = 3  # deploy/odds.sh: nothing to log


def exit_code(status: str, strict: bool = False) -> int:
    """0 for a usable run. A partial run is usable unless the caller asked for strict."""
    return 0 if status == "success" or (status == "partial" and not strict) else 1


def load_lineups(settings: Settings, season_id: int | None) -> str:
    """Boxscores, then the latest shift charts, then MoneyPuck's lines. Returns the status of
    the boxscores: without shifts or lines the site still shows who played."""

    def nhl(base_url: str) -> NhlApiClient:
        return NhlApiClient(
            base_url=base_url,
            timeout=settings.nhl_api_timeout_seconds,
            min_interval=settings.nhl_api_min_interval_seconds,
            max_retries=settings.nhl_api_max_retries,
        )

    with (
        nhl(settings.nhl_api_base_url) as web,
        nhl(settings.nhl_stats_base_url) as stats,
        MoneyPuckClient(
            base_url=settings.moneypuck_base_url,
            min_interval=settings.moneypuck_min_interval_seconds,
        ) as moneypuck,
        connect(settings.database_url) as conn,
    ):
        season_id = season_id or repository.latest_game_season(conn)
        status = boxscores.run_boxscores(conn, web, season_id).status
        boxscores.run_lineup_feeds(conn, stats, web, season_id)
        games.run_moneypuck_lines(conn, moneypuck, [season_id // 10000])
    return status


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
    backfill.add_argument("--strict", action="store_true", help="Exit 1 also on a partial run")

    mp = sub.add_parser("moneypuck", help="Import MoneyPuck season summaries (credit MoneyPuck).")
    mp.add_argument("--from-season", type=int, default=20152016)
    mp.add_argument("--to-season", type=int, required=True)
    mp.add_argument("--playoffs", action="store_true")
    mp.add_argument("--strict", action="store_true", help="Exit 1 also on a partial run")

    gm = sub.add_parser(
        "games", help="Load NHL shift charts and play-by-play per game (for RAPM; resumable)."
    )
    gm.add_argument("--from-season", type=int, default=20152016)
    gm.add_argument("--to-season", type=int, required=True)
    gm.add_argument("--playoffs", action="store_true")
    gm.add_argument("--limit", type=int, help="At most this many games per season (test run)")
    gm.add_argument("--retry", action="store_true", help="Fetch again games with missing data")

    shots = sub.add_parser(
        "moneypuck-shots", help="Import MoneyPuck shot data, shots_YYYY.zip (credit MoneyPuck)."
    )
    shots.add_argument("--from-season", type=int, default=20152016)
    shots.add_argument("--to-season", type=int, required=True)
    shots.add_argument("--playoffs", action="store_true", help="Keep playoff shots too")

    lines = sub.add_parser("moneypuck-lines", help="Import MoneyPuck lines.csv (credit MoneyPuck).")
    lines.add_argument("--from-season", type=int, default=20152016)
    lines.add_argument("--to-season", type=int, required=True)
    lines.add_argument("--playoffs", action="store_true")

    box = sub.add_parser(
        "boxscores",
        help="Load who played in each finished game, and what the lines need (also part of run).",
    )
    box.add_argument("--season", type=int, help="Season id (default: the latest with games)")

    img = sub.add_parser(
        "images",
        help="Check player-card photos: NHL action shots, else Wikimedia Commons (credited).",
    )
    img.add_argument("--refresh", action="store_true", help="Check every current player again")
    img.add_argument("--max-age-days", type=int, default=30)
    img.add_argument(
        "--placeholder",
        action="append",
        default=[],
        metavar="SHA1",
        help="Mark an action-shot hash as an arena placeholder (repeatable)",
    )

    od = sub.add_parser(
        "odds",
        help="Bookmaker odds of the coming games, when it is time to ask (exit 3 = not now).",
    )
    od.add_argument(
        "--force",
        action="store_true",
        help="Ask for the game odds now; costs 2 of 500 monthly credits",
    )

    args = parser.parse_args(argv)
    settings = get_settings()

    if args.command == "odds":
        if not settings.odds_api_key:
            print("odds: ODDS_API_KEY is not set")
            return ODDS_NOT_NOW
        with (
            odds.OddsClient(settings.odds_api_base_url, settings.odds_api_key) as client,
            connect(settings.database_url) as conn,
        ):
            return 0 if odds.run_odds(conn, client, force=args.force) else ODDS_NOT_NOW

    if args.command == "images":
        with images.WebImageSource() as source, connect(settings.database_url) as conn:
            result = images.run_image_check(
                conn,
                source,
                refresh=args.refresh,
                max_age=timedelta(days=args.max_age_days),
                mark_placeholders=tuple(args.placeholder),
            )
        return 0 if result.status in ("success", "partial") else 1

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
        return exit_code(result.status, strict=args.strict)

    if args.command == "games":
        seasons = reports.season_ids(args.from_season, args.to_season)
        with (
            NhlApiClient(
                base_url=settings.nhl_stats_base_url,
                timeout=settings.nhl_api_timeout_seconds,
                min_interval=settings.nhl_api_min_interval_seconds,
                max_retries=settings.nhl_api_max_retries,
            ) as stats,
            NhlApiClient(
                base_url=settings.nhl_api_base_url,
                timeout=settings.nhl_api_timeout_seconds,
                min_interval=settings.nhl_api_min_interval_seconds,
                max_retries=settings.nhl_api_max_retries,
            ) as web,
            connect(settings.database_url) as conn,
        ):
            result = games.run_game_feeds(
                conn,
                stats,
                web,
                seasons,
                3 if args.playoffs else 2,
                limit=args.limit,
                retry=args.retry,
            )
        return 0 if result.status in ("success", "partial") else 1

    if args.command in ("moneypuck-shots", "moneypuck-lines"):
        years = [s // 10000 for s in reports.season_ids(args.from_season, args.to_season)]
        run = (
            games.run_moneypuck_shots
            if args.command == "moneypuck-shots"
            else (games.run_moneypuck_lines)
        )
        with (
            MoneyPuckClient(
                base_url=settings.moneypuck_base_url,
                timeout=180.0,
                min_interval=settings.moneypuck_min_interval_seconds,
            ) as client,
            connect(settings.database_url) as conn,
        ):
            result = run(conn, client, years, playoffs=args.playoffs)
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
        return exit_code(result.status, strict=args.strict)

    if args.command == "boxscores":
        return exit_code(load_lineups(settings, args.season))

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
    # Lineups are extra: a problem there must not stop the nightly job, which rebuilds the
    # values after this command. Failed games are tried again on the next run.
    if result.status != "failed" and not teams and not args.skip_schedule:
        try:
            load_lineups(settings, args.season)
        except Exception:  # noqa: BLE001
            log.exception("lineups were not loaded")
    return 0 if result.status in ("success", "partial") else 1


if __name__ == "__main__":
    sys.exit(main())
