"""What a player on the trade board could fetch, and which teams he could suit (Ville, 2026-12-25).

Price: 108 deadline-season trades (mid-January to the deadline, 2022-23 to 2025-26) are in
trade_prices.csv with what came back. Picks and prospects are put on one scale (ASSETS, a
judgement: a 1st-round pick = 100), and a ridge regression on the log of that total uses four
things known before the trade: points pace, ice time, position and whether he is a rental. The
tests refit the coefficients from the file and check each season against a fit without it.
Established players who came back in a trade (often to make the money work) count as nothing.

Fit: how often past buyers were playoff teams comes from the same trades. Positional need and cap
room are judgement: past buyers were hardly weaker at the position than other playoff teams, so
need only separates teams that are otherwise alike.
"""

from __future__ import annotations

import csv
from decimal import Decimal
from functools import lru_cache
from math import exp
from pathlib import Path

PRICES_FILE = Path(__file__).with_name("trade_prices.csv")

PICKS = {1: 100, 2: 35, 3: 15, 4: 8, 5: 5, 6: 3, 7: 2}
# A: about as good as a 1st-round pick, B: a 2nd, C: a 4th.
PROSPECTS = {"A": 100, "B": 35, "C": 8}

# Ridge regression (penalty 3 on standardised inputs) on the log of the total.
INTERCEPT = 0.1235
POINTS_82 = 0.0146
TOI_MIN = 0.2105
DEFENCE = -0.5352
RENTAL = -0.7746
# Six trades in ten fell between these multiples of the estimate when their season was left out.
LOW, HIGH = 0.5, 2.2
# Fewer games than this (last season counts half) say too little.
MIN_GAMES = 30

LADDER = [
    (6, "a late-round pick"),
    (11, "a 4th-round pick"),
    (25, "a 3rd-round pick"),
    (50, "a 2nd-round pick"),
    (80, "a 2nd-round pick plus a prospect"),
    (130, "a 1st-round pick"),
    (190, "a 1st-round pick plus a prospect"),
    (270, "a 1st-round pick plus a top prospect"),
    (float("inf"), "two 1st-round picks plus a top prospect"),
]

# Buyers in the 108 trades: 65 of 75 rentals and 23 of 33 others went to playoff teams, and half
# the league makes the playoffs, so a playoff team is this many times likelier to be the buyer.
PLAYOFF_PULL = {True: 65 / 10, False: 23 / 10}
NEED_PULL = 1.0  # judgement: the weakest team at the position counts twice the strongest
# A team in the league's top quarter at the position is not suggested (judgement).
STRONG_SHARE = 0.25
ROOM_PULL = {"full": 1.0, "retained": 0.7}  # judgement; without room a team is not suggested
# A longer contract that costs this much more than he is worth pulls the return down. The past
# trades do not record cap hits, so it is only said, not counted.
DEAR_CONTRACT = Decimal(-1_500_000)
MAX_RETAINED = Decimal("0.5")


@lru_cache(maxsize=1)
def past_trades() -> list[dict]:
    with PRICES_FILE.open(encoding="utf-8", newline="") as f:
        return [
            r
            | {
                "rental": r["rental"] == "1",
                "points_82": float(r["points_82"]),
                "toi_min": float(r["toi_min"]),
                "total": sum(PICKS[int(p)] for p in r["picks"].split())
                + sum(PROSPECTS[g] for g in r["prospects"].split()),
            }
            for r in csv.DictReader(f)
        ]


def blend(
    now: tuple[int, int, float] | None, last: tuple[int, int, float] | None
) -> tuple[float, float] | None:
    """(points per 82 games, minutes per game) from (games, points, minutes per game) this season
    and last, last season at half weight."""
    parts = [(s, w) for s, w in ((now, 1.0), (last, 0.5)) if s and s[0]]
    games = sum(s[0] * w for s, w in parts)
    if games < MIN_GAMES:
        return None
    return (
        82 * sum(s[1] * w for s, w in parts) / games,
        sum(s[0] * s[2] * w for s, w in parts) / games,
    )


def estimate(points_82: float, toi_min: float, defence: bool, rental: bool) -> float:
    return exp(
        INTERCEPT + POINTS_82 * points_82 + TOI_MIN * toi_min + DEFENCE * defence + RENTAL * rental
    )


def step(total: float) -> int:
    return next(i for i, (top, _) in enumerate(LADDER) if total < top)


def similar(points_82: float, toi_min: float, defence: bool, rental: bool, n: int = 2):
    """The past trades of the most similar players: same position group, rentals with rentals."""

    def distance(t: dict) -> float:
        return abs(t["points_82"] - points_82) / 20 + abs(t["toi_min"] - toi_min) / 3

    pool = [t for t in past_trades() if (t["position"] == "D") == defence and t["rental"] == rental]
    nearest: dict[str, dict] = {}
    for t in sorted(pool, key=distance):  # one trade per player
        nearest.setdefault(t["player"], t)
    return list(nearest.values())[:n]


def price(
    points_82: float,
    toi_min: float,
    defence: bool,
    rental: bool,
    surplus: Decimal | None = None,
) -> dict:
    mid = estimate(points_82, toi_min, defence, rental)
    return {
        "low": LADDER[step(mid * LOW)][1],
        "high": LADDER[step(mid * HIGH)][1],
        "dear_contract": not rental and surplus is not None and surplus <= DEAR_CONTRACT,
        "similar": [
            {
                "player": t["player"],
                "season": t["season"],
                "to_team": t["to_team"],
                "received": t["received"],
            }
            for t in similar(points_82, toi_min, defence, rental)
        ],
    }


def room(space: Decimal | None, cap_hit: Decimal | None) -> str | None:
    """Does the salary fit: in full, with half of it kept by the seller, or not at all (None)?"""
    if space is None or cap_hit is None or space >= cap_hit:
        return "full"
    return "retained" if space >= cap_hit * (1 - MAX_RETAINED) else None


def fits(
    team: str,
    cap_hit: Decimal | None,
    rental: bool,
    playoff: dict[str, float],
    spaces: dict[str, Decimal | None],
    ranks: dict[str, int],
    skip: list[str],
    n: int = 3,
) -> list[dict]:
    """The teams that suit him best by our own numbers, without the reported ones (skip).

    ranks: team -> league rank at his position, 1 = strongest."""
    out = []
    for t, share in playoff.items():
        if t == team or t in skip or t not in ranks:
            continue
        if len(ranks) >= 8 and ranks[t] <= len(ranks) * STRONG_SHARE:
            continue
        r = room(spaces.get(t), cap_hit)
        if r is None:
            continue
        weakness = (ranks[t] - 1) / max(len(ranks) - 1, 1)
        score = (1 + (PLAYOFF_PULL[rental] - 1) * share) * (1 + NEED_PULL * weakness)
        out.append(
            {
                "team_abbrev": t,
                "score": score * ROOM_PULL[r],
                "room": r,
                "rank": ranks[t],
                "playoff_share": round(share, 2),
            }
        )
    return sorted(out, key=lambda x: (-x["score"], x["team_abbrev"]))[:n]
