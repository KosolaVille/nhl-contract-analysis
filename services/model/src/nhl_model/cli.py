"""nhl-model features --from-season 20182019 --to-season 20262027
nhl-model gar --from-season 20152016 --to-season 20252026
nhl-model backtest"""

from __future__ import annotations

import argparse
import logging
import sys
from dataclasses import asdict

from nhl_core.config import get_settings
from nhl_core.db import connect

from nhl_model.backtest import compare, naive_projector, reliability, shrunk_projector
from nhl_model.gar import Params, season_gar
from nhl_model.repository import (
    build_season,
    load_gar,
    load_skater_seasons,
    save_backtest,
    save_features,
    save_gar,
)


def season_range(first: int, last: int) -> list[int]:
    return [y * 10000 + y + 1 for y in range(first // 10000, last // 10000 + 1)]


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(prog="nhl-model")
    sub = parser.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("features", help="Build weighted 3-season features per target season")
    f.add_argument("--from-season", type=int, default=20182019)
    f.add_argument("--to-season", type=int, required=True)
    g = sub.add_parser("gar", help="Goals Above Replacement per skater season (MoneyPuck)")
    g.add_argument("--from-season", type=int, default=20152016)
    g.add_argument("--to-season", type=int, required=True)
    sub.add_parser("backtest", help="Reliability-shrunk projection vs naive, 2018-19..2025-26")
    args = parser.parse_args(argv)

    with connect(get_settings().database_url) as conn:
        if args.cmd == "features":
            for season_id in season_range(args.from_season, args.to_season):
                n = save_features(conn, build_season(conn, season_id))
                logging.info("features %s: %d players", season_id, n)
        elif args.cmd == "gar":
            for season_id in season_range(args.from_season, args.to_season):
                n = save_gar(conn, season_gar(load_skater_seasons(conn, season_id), Params()))
                logging.info("gar %s: %d skaters", season_id, n)
        elif args.cmd == "backtest":
            gar = load_gar(conn)
            rel = reliability(gar)
            result = compare(naive_projector, shrunk_projector(rel), gar)
            for (pos, comp), w in sorted(rel.weight.items()):
                print(f"reliability {pos} {comp:<13} {w:.2f}")
            for t, (b, c) in sorted(result.seasons.items()):
                fmt = lambda v: "   -  " if v is None else f"{v:6.3f}"  # noqa: E731
                print(f"{t}  naive {fmt(b)}  shrunk {fmt(c)}")
            print(f"wins {result.wins}/{len(result.seasons)}  passed={result.passed}")
            save_backtest(conn, "reliability_shrinkage", "naive", result, asdict(Params()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
