"""Risers and fallers of the week (Ville 2026-12-25): whose contract value moved most because
of games played. Pure functions; the /movers route feeds them.

The value history has a copy of every model run. A value also moves when the model itself is
changed, and that says nothing about the player, so the week is added up from the steps
between one run and the next, and a step counts only when both runs used the same model.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from math import inf
from zoneinfo import ZoneInfo

WEEK = timedelta(days=7)
SLACK = timedelta(hours=12)  # a nightly run does not end at the same minute every night
# Prices are fitted again on every run, and this season's signings make them drift a little with
# the games. The drift is taken out of each change (`repriced`); a larger jump means contracts
# were added or corrected, and that step is left out.
PRICE_TOLERANCE = 0.02
# A defenceman's hours of the job at most, beyond a fringe role: a change in an hour's price
# that moves nobody by more than PRICE_SHARE of the cap is no jump, however small the price.
JOB_HOURS = {"ev_pct": 800, "sh_pct": 250}
PRICE_SHARE = 0.0005
LEAGUE_MINIMUM = 850_000  # what the prices are paid on top of; close enough for a drift
# Games lift some players and lower others. When nearly everyone who moved went the same way,
# something else changed: a later season's cap, a correction to old statistics. Judged by the
# seasons left on the contracts, because a later cap does not touch those that end before it.
CLEAR_MOVE = 20_000
ONE_WAY_MIN = 30
ONE_WAY_SHARE = 0.9
MIN_CHANGE = 50_000  # dollars a season; less than this is not a move
MIN_GOALS = 0.05  # a part of his game under this explains nothing
REASONS = 2
EASTERN = ZoneInfo("America/New_York")  # the NHL's game dates

Step = tuple[Mapping, Mapping]
Rows = Mapping[int, Mapping]


def _price_held(key: str, old: float, new: float) -> bool:
    moved = abs(new - old)
    return moved <= PRICE_TOLERANCE * abs(old) or moved * JOB_HOURS.get(key, inf) <= PRICE_SHARE


def comparable(a: Mapping, b: Mapping) -> bool:
    """Were runs a and b made by the same model, at about the same prices?"""
    if any(a[k] != b[k] for k in ("season_id", "params", "cap")):
        return False  # params holds the model's fingerprint, options and fitted parameters
    if set(a["market"]) != set(b["market"]):
        return False  # a position (goalies) came in or dropped out
    return all(
        old == new or _price_held(key, old, new)
        for pos, before in a["market"].items()
        for key in ("price_pct", "ev_pct", "sh_pct")
        for old, new in [(before.get(key) or 0.0, b["market"][pos].get(key) or 0.0)]
    )


def repriced(gar: float, value: float, position: str, a: Mapping, b: Mapping) -> float:
    """How much of `value`, from run b, is there only because prices drifted since run a."""
    was, now, cap = a["market"].get(position), b["market"].get(position), float(b["cap"] or 0)
    if not was or not now:
        return 0.0
    drift = gar * cap * (now["price_pct"] - was["price_pct"])
    key = "ev_pct" if was.get("ev_pct") and now.get("ev_pct") else "sh_pct"
    if was.get(key) and now.get(key):
        job = max(0.0, value - LEAGUE_MINIMUM - gar * cap * now["price_pct"])
        drift += job * (1 - was[key] / now[key])
    return drift


def step_changes(a: Mapping, b: Mapping, before: Rows, after: Rows) -> dict[int, float]:
    """contract_id -> what the games between runs a and b did to its value, in dollars."""
    out = {}
    for cid, new in after.items():
        old = before.get(cid)
        # Another number of seasons counted: the contract's own details were corrected.
        if old is None or old["seasons"] != new["seasons"]:
            continue
        gar, value = float(new["gar"]), float(new["value"])
        change = value - float(old["value"])
        # An unchanged value sits at the minimum or the maximum pay, whatever the prices.
        out[cid] = change - repriced(gar, value, new["position_group"], a, b) if change else 0.0
    return out


def one_way(changes: Mapping[int, float], rows: Rows) -> bool:
    ups = defaultdict(list)
    for cid, change in changes.items():
        if abs(change) >= CLEAR_MOVE:
            ups[min(rows[cid]["seasons_left"], 4)].append(change > 0)
            ups["all"].append(change > 0)
    return any(
        len(up) >= ONE_WAY_MIN and not 1 - ONE_WAY_SHARE < sum(up) / len(up) < ONE_WAY_SHARE
        for up in ups.values()
    )


def add_up(
    steps: Sequence[Step], values: Mapping[int, Rows]
) -> tuple[list[Step], dict[int, float]]:
    """The steps that count after all, and each contract's change over them.
    values: run_id -> contract_id -> {value, gar, seasons, seasons_left, position_group}."""
    counted, total = [], defaultdict(float)
    for a, b in steps:
        after = values.get(b["run_id"], {})
        changes = step_changes(a, b, values.get(a["run_id"], {}), after)
        if one_way(changes, after):
            continue
        counted.append((a, b))
        for cid, change in changes.items():
            total[cid] += change
    return counted, dict(total)


def week_steps(runs: Sequence[Mapping]) -> tuple[list[Step], int]:
    """The steps of the newest run's last seven days that count, oldest first, and how many
    were left out. runs: oldest first, only those that say which model made them."""
    if not runs:
        return [], 0
    start = runs[-1]["run_at"] - WEEK - SLACK
    week = [r for r in runs if r["run_at"] >= start]
    steps = list(zip(week, week[1:], strict=False))
    counted = [s for s in steps if comparable(*s)]
    return counted, len(steps) - len(counted)


def game_days(at: datetime):
    """The run knows the games dated before this day (the nightly run starts while the
    evening's games are still on)."""
    return at.astimezone(EASTERN).date()


def reasons(change: float, parts: Mapping[str, float]) -> list[tuple[str, float]]:
    """The parts of his game, in goals, that moved most in the direction his value did.
    `replacement` (every regular's credit for playing) and a defenceman's `role` are both ice
    time to a reader, and nobody's week is explained by `aging`."""
    parts = dict(parts)
    parts.pop("aging", None)
    parts["ice_time"] = parts.pop("replacement", 0.0) + parts.pop("role", 0.0)
    same_way = [
        (k, round(g, 2)) for k, g in parts.items() if g * change > 0 and abs(g) >= MIN_GOALS
    ]
    return sorted(same_way, key=lambda kv: -abs(kv[1]))[:REASONS]
