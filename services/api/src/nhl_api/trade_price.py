"""What a player on the trade board could fetch, and which teams he could suit (Ville, 2026-12-25).

Price: 108 deadline-season trades (mid-January to the deadline, 2022-23 to 2025-26) are in
trade_prices.csv with what came back. Picks and prospects are put on one scale (ASSETS, a
judgement: a 1st-round pick = 100), and a ridge regression on the log of that total uses four
things: points pace, ice time, position and whether he is a rental. The pace is from full seasons,
so a few games after the trade are in it, and the check below is a little too kind.
Conditional picks count as the lesser pick, as agreed on the day. The
tests refit the coefficients from the file and check each season against a fit without it.
Established players who came back in a trade (often to make the money work) count as nothing.
Contract years left and pay against what the player's points and minutes usually earn were tried as
inputs too (2026-12-25), on these trades and on 108 summer trades: neither made the estimate better.

Goalies: 27 trades since July 2022 (trade_prices_goalies.csv) of a goalie with 20 weighted games who
was the main piece going one way. Two inputs: how many games he plays and how his save percentage
compares with the league's, over the season of the trade (the one before for summer and autumn
trades) and half of the season before; the 56-game 2020-21 is scaled to 82. For trades during a
season the whole season is used, as above. What the seller had to add counts against the return.

Fit: how often past buyers were playoff teams comes from the same trades. Positional need and cap
room are judgement: in a one-time check of the playoff-team buyers (59 forwards, 29 defencemen),
their strength at the position was at the 51st and 46th percentile of the season's playoff teams,
so need only separates teams that are otherwise alike.
"""

from __future__ import annotations

import csv
from decimal import Decimal
from functools import lru_cache
from math import exp, sinh
from pathlib import Path

PRICES_FILE = Path(__file__).with_name("trade_prices.csv")
GOALIE_PRICES_FILE = Path(__file__).with_name("trade_prices_goalies.csv")

PICKS = {1: 100, 2: 35, 3: 15, 4: 8, 5: 5, 6: 3, 7: 2}
# A: about as good as a 1st-round pick, B: a 2nd, C: a 4th.
PROSPECTS = {"A": 100, "B": 35, "C": 8}

# Ridge regression (penalty 3 on standardised inputs) on the log of the total.
INTERCEPT = 0.173
POINTS_82 = 0.0133
TOI_MIN = 0.2101
DEFENCE = -0.5402
RENTAL = -0.7792
# Six trades in ten fell between these multiples of the estimate when their season was left out,
# and eight in ten within the whole LADDER steps that are shown.
LOW, HIGH = 0.5, 2.2
# Goalies: ridge as above, on asinh(net return / GOALIE_UNIT), which unlike a log allows trades where
# the seller paid. Refitted by the tests.
GOALIE_UNIT = 15
GOALIE_INTERCEPT = -0.7618
GOALIE_GAMES = 0.0517
GOALIE_SAVES = 0.0513
GOALIE_MIN_GAMES = 20
GOALIE_FLOOR = 2.0  # a 7th-round pick, the least the scale shows
# League-average games added to a goalie's own, so that a short hot streak counts for little.
GOALIE_PRIOR_GAMES = 30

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

# Buyers in the 108 trades: 64 of 74 rentals and 24 of 34 others went to playoff teams, and half
# the league makes the playoffs, so a playoff team is this many times likelier to be the buyer.
PLAYOFF_PULL = {True: 64 / 10, False: 24 / 10}
NEED_PULL = 1.0  # judgement: the weakest team at the position counts twice the strongest
# A team in the league's top quarter at the position is not suggested (judgement).
STRONG_SHARE = 0.25
# Nor is a rental suggested to a team this far from the playoffs (judgement).
RENTAL_MIN_SHARE = 0.25
ROOM_PULL = {
    "full": 1.0,
    "unknown": 0.7,
    "retained": 0.7,
}  # judgement; without room a team is not suggested
# A contract (not a rental) that costs this much more than he is worth pulls the return down. The past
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


@lru_cache(maxsize=1)
def past_goalie_trades() -> list[dict]:
    with GOALIE_PRICES_FILE.open(encoding="utf-8", newline="") as f:
        return [
            r
            | {
                "games": float(r["games"]),
                "saves_above": float(r["saves_above"]),
                "net": sum(PICKS[int(p)] for p in r["picks"].split())
                + sum(PROSPECTS[g] for g in r["prospects"].split())
                - sum(PICKS[int(p)] for p in r["sent"].split()),
            }
            for r in csv.DictReader(f)
        ]


def goalie_blend(
    now: tuple[int, float] | None, last: tuple[int, float] | None, season_share: float
) -> tuple[float, float] | None:
    """(games per 82-game season, saves above the league's per 1,000 shots) from (games, save
    percentage less the league's) this season and last, last season at half weight.

    season_share: how much of this season has been played, 0-1. At 0 last season stands alone, so
    a goalie who took over the net last season counts as a full starter until games are played."""
    parts = [(s, w) for s, w in ((now, 1.0), (last, 0.5)) if s and s[0]]
    games = sum(s[0] * w for s, w in parts)
    # Weighted games as if this season were complete, which is how the past trades are measured.
    full = games * 1.5 / (season_share + 0.5)
    if full < GOALIE_MIN_GAMES:
        return None
    rate = sum(s[0] * s[1] * w for s, w in parts) / games
    return full / 1.5, 1000 * rate * full / (full + GOALIE_PRIOR_GAMES)


def goalie_estimate(games: float, saves_above: float) -> float:
    y = GOALIE_INTERCEPT + GOALIE_GAMES * games + GOALIE_SAVES * saves_above
    return max(GOALIE_FLOOR, GOALIE_UNIT * sinh(y))


def scale() -> list[dict]:
    """The LADDER for the simulator, with one number per step: its middle on the log scale."""
    out, low = [], 2.0
    for top, label in LADDER:
        high = top if top != float("inf") else low * 1.5
        out.append(
            {
                "label": label,
                "points": round((low * high) ** 0.5),
                "below": top if top != float("inf") else None,
            }
        )
        low = high
    return out


def step(total: float) -> int:
    return next(i for i, (top, _) in enumerate(LADDER) if total < top)


def similar(
    points_82: float, toi_min: float, defence: bool, rental: bool, name: str = "", n: int = 2
) -> list[dict]:
    """The past trades of the most similar players: same position group, rentals with rentals.
    His own earlier trade (name) is left out."""

    def distance(t: dict) -> float:
        return abs(t["points_82"] - points_82) / 20 + abs(t["toi_min"] - toi_min) / 3

    pool = [
        t
        for t in past_trades()
        if (t["position"] == "D") == defence and t["rental"] == rental and t["player"] != name
    ]
    nearest: dict[str, dict] = {}
    for t in sorted(pool, key=distance):  # one trade per player
        nearest.setdefault(t["player"], t)
    return list(nearest.values())[:n]


def dear_contract(rental: bool, surplus: Decimal | None) -> bool:
    return not rental and surplus is not None and surplus <= DEAR_CONTRACT


def price(
    points_82: float,
    toi_min: float,
    defence: bool,
    rental: bool,
    surplus: Decimal | None = None,
    name: str = "",
) -> dict:
    mid = estimate(points_82, toi_min, defence, rental)
    return {
        "low": LADDER[step(mid * LOW)][1],
        "high": LADDER[step(mid * HIGH)][1],
        "dear_contract": dear_contract(rental, surplus),
        "similar": [
            {
                "player": t["player"],
                "season": t["season"],
                "to_team": t["to_team"],
                "received": t["received"],
            }
            for t in similar(points_82, toi_min, defence, rental, name)
        ],
    }


def room(space: Decimal | None, cap_hit: Decimal | None) -> str | None:
    """Does the salary fit: in full, with half of it kept by the seller, or not at all (None)?"""
    if space is None or cap_hit is None:
        return "unknown"
    if space >= cap_hit:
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
        if rental and share < RENTAL_MIN_SHARE:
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
