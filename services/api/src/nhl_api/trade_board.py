"""Trade board (Ville, 2026-12-25): who may be traded before the deadline, and how likely.

Two parts of the estimate come from data: how often players on four earlier mid-season trade
boards (101 names, 2022-23 to 2025-26) were traded by the deadline, by whether the contract was
about to end in free agency and whether the team made the playoffs. The coefficients below are
refitted from tests/trade_board_history.csv in the tests. The old boards are marked by who made
the playoffs in the end; today only the standings are known, so the effect is a little too strong. The third part, what the reports say
of the team's stance, is a judgement: the old boards do not record it in a comparable way.

The reports live in trade_board.json. They are rumours, not contract records.
"""

from __future__ import annotations

import json
from collections import defaultdict
from functools import lru_cache
from math import exp
from pathlib import Path

BOARD_FILE = Path(__file__).with_name("trade_board.json")

# Logistic regression on the old boards (ridge 0.5 on the two effects).
BASE = -0.485
PENDING_UFA = 1.125
PLAYOFF_TEAM = -1.011
# Judgement, in log odds. "listening" is the ordinary name on a trade board.
STANCE = {"shopping": 0.4, "listening": 0.0, "mentioned": -0.5, "resisting": -2.2}

# A team this many points (82-game pace) clear of the playoff line counts as fully in or out.
CLEAR_MARGIN = 10


@lru_cache(maxsize=1)
def load_board(path: Path = BOARD_FILE) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def playoff_share(standings: list[dict]) -> dict[str, float]:
    """team -> 0 (well out of the playoffs) to 1 (well in), from the standings now.

    The line is between the last team in (top three of each division, then two wild cards per
    conference) and the first team out, by points pace."""
    pace: dict[str, float] = {}
    conferences: dict[str, list[dict]] = defaultdict(list)
    for s in standings:
        if s["games_played"] and s["conference"]:
            pace[s["team_abbrev"]] = s["points"] / s["games_played"] * 82
            conferences[s["conference"]].append(s)
    share: dict[str, float] = {}
    for teams in conferences.values():
        ranked = sorted((s["team_abbrev"] for s in teams), key=lambda t: -pace[t])
        division = {s["team_abbrev"]: s["division"] for s in teams}
        spots: dict[str, int] = defaultdict(int)
        qualified, rest = [], []
        for t in ranked:
            spots[division[t]] += 1
            (qualified if spots[division[t]] <= 3 else rest).append(t)
        wild, out = rest[:2], rest[2:]
        if not wild or not out:  # not a full league (tests, broken snapshot): no line to draw
            share |= dict.fromkeys(ranked, 0.5)
            continue
        last_in, first_out = pace[wild[-1]], pace[out[0]]
        # The last team in from each division (qualified is in points order).
        third = {division[t]: pace[t] for t in qualified}
        for t in ranked:
            if t in out:  # the nearer way in: a wild card or his division's third place
                margin = pace[t] - min(last_in, third[division[t]])
            else:  # a weak division's third team can trail the first team out; it is in anyway
                margin = max(pace[t] - first_out, 0)
            share[t] = min(1.0, max(0.0, 0.5 + margin / (2 * CLEAR_MARGIN)))
    return share


def likelihood(stance: str, pending_ufa: bool, playoff: float) -> float:
    """Chance of a trade by the deadline, 0-1."""
    z = BASE + PENDING_UFA * pending_ufa + PLAYOFF_TEAM * playoff + STANCE[stance]
    return 1 / (1 + exp(-z))


def rounded_pct(p: float) -> int:
    """To the nearest 5%: the estimate is no finer than that."""
    return max(5, round(p * 20) * 5)
