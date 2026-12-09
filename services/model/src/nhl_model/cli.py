"""nhl-model features --from-season 20182019 --to-season 20262027"""

from __future__ import annotations

import argparse
import logging
import sys

from nhl_core.config import get_settings
from nhl_core.db import connect

from nhl_model.repository import build_season, save_features


def season_range(first: int, last: int) -> list[int]:
    return [y * 10000 + y + 1 for y in range(first // 10000, last // 10000 + 1)]


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(prog="nhl-model")
    sub = parser.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("features", help="Build weighted 3-season features per target season")
    f.add_argument("--from-season", type=int, default=20182019)
    f.add_argument("--to-season", type=int, required=True)
    args = parser.parse_args(argv)

    with connect(get_settings().database_url) as conn:
        for season_id in season_range(args.from_season, args.to_season):
            n = save_features(conn, build_season(conn, season_id))
            logging.info("features %s: %d players", season_id, n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
