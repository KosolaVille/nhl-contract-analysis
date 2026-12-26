"""Beat the model (Ville 2026-12-26): five real contracts a day, the same for everyone. Pure
functions; the /quiz route feeds them."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, date, datetime, time, timedelta
from functools import lru_cache
from hashlib import sha256
from heapq import nsmallest

FIRST_DAY = date(2026, 12, 26)
# A new day starts at 08:00 UTC: 3 am in New York in winter, and after the nightly model run,
# which may add a deal or change what the model says.
DAY_STARTS = timedelta(hours=8)
DEALS = 5
MIN_CAP_HIT = 2_000_000  # near the league minimum there is nothing to guess
MIN_GAMES = 20  # in his last full season before signing
SEASON_OVER = 5  # from May on, the season that ended in April is a full one


def today(now: datetime) -> date:
    """now: in UTC."""
    return (now - DAY_STARTS).date()


def seasons_before(signed: date) -> list[int]:
    """The two last full seasons known on the day of signing, newest first. The totals of a
    season still under way would tell what he did after he signed."""
    ended = signed.year if signed.month >= SEASON_OVER else signed.year - 1
    return [(y - 1) * 10000 + y for y in (ended, ended - 1)]


def pick(pool: Mapping[int, datetime], number: int) -> list[int]:
    """The deals of day `number` (0 = the first day), in an order that looks random. Every deal
    comes up before any comes back; a leftover too small for a day waits for the next round.

    pool: contract_id -> when the contract was saved. The days are dealt out one after another,
    each from the deals known by then, so a contract added later changes no earlier day.
    (One removed, or corrected into or out of the game, still can.)"""
    lap, used, today = 0, set(), []
    for n in range(number + 1):
        known = [c for c, saved in pool.items() if saved <= _pool_closes(n)]
        if len(known) < DEALS:
            today = []
            continue
        left = [c for c in known if c not in used]
        if len(left) < DEALS:
            lap, used, left = lap + 1, set(), known
        today = nsmallest(DEALS, left, key=lambda c, lap=lap: _shuffled(lap, c))
        used.update(today)
    return today


def _pool_closes(number: int) -> datetime:
    """A day before the day starts: a deal gets the model's guess in the next nightly run."""
    start = datetime.combine(FIRST_DAY, time(), UTC) + DAY_STARTS
    return start + timedelta(days=number - 1)


@lru_cache(maxsize=10_000)
def _shuffled(lap: int, contract_id: int) -> bytes:
    return sha256(f"{lap}:{contract_id}".encode()).digest()
